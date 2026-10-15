import os
import time

from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import (
    CONFIG_DISPATCHER,
    MAIN_DISPATCHER,
    set_ev_cls,
)
from os_ken.ofproto import ofproto_v1_3
from os_ken.lib import hub
from os_ken.lib.packet import packet, ethernet, ether_types


class CongestionController(app_manager.OSKenApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    PRIMARY_BW = 2_000_000
    BACKUP_BW = 10_000_000

    CONGESTION_THRESHOLD = float(
        os.environ.get("CONGESTION_THRESHOLD", "0.70")
    )
    RETURN_THRESHOLD = 0.30

    POLL_INTERVAL = 1
    HOLD_DOWN = 6
    RETURN_STABLE_SECONDS = 10
    FLOW_LOG_INTERVAL = 5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.datapaths = {}
        self.port_bytes = {}
        self.link_utilization = {}
        self.flow_packet_counts = {}
        self.flow_byte_counts = {}

        self.backup_active = False
        self.route_initialized = False
        self.last_switch = 0.0
        self.backup_low_since = None
        self.last_stats_log = 0.0
        self.last_flow_log = 0.0

        self.congestion_detected_at = None
        self.backup_flow_baseline = 0
        self.pending_recovery = False

        self.monitor_thread = hub.spawn(self._monitor)

    def _monitor(self):
        while True:
            for dp in list(self.datapaths.values()):
                parser = dp.ofproto_parser
                ofp = dp.ofproto

                dp.send_msg(parser.OFPPortStatsRequest(dp, 0))
                dp.send_msg(
                    parser.OFPFlowStatsRequest(
                        dp,
                        flags=0,
                        table_id=ofp.OFPTT_ALL,
                        out_port=ofp.OFPP_ANY,
                        out_group=ofp.OFPG_ANY,
                        cookie=0,
                        cookie_mask=0,
                        match=parser.OFPMatch(),
                    )
                )

            hub.sleep(self.POLL_INTERVAL)

    def _add_flow(self, dp, src, dst, out_port):
        parser = dp.ofproto_parser
        ofp = dp.ofproto

        match = parser.OFPMatch(
            eth_type=0x0800,
            ipv4_src=src,
            ipv4_dst=dst,
        )
        actions = [parser.OFPActionOutput(out_port)]
        instructions = [
            parser.OFPInstructionActions(
                ofp.OFPIT_APPLY_ACTIONS, actions
            )
        ]

        dp.send_msg(parser.OFPFlowMod(
            datapath=dp,
            priority=100,
            match=match,
            instructions=instructions,
        ))

    def _install_route(self, use_backup):
        if use_backup:
            # h1 -> s1 -> s3 -> s4 -> h2
            forward = {1: 3, 3: 2, 4: 3}
            reverse = {4: 2, 3: 1, 1: 1}
        else:
            # h1 -> s1 -> s2 -> s4 -> h2
            forward = {1: 2, 2: 2, 4: 3}
            reverse = {4: 1, 2: 1, 1: 1}

        for dpid, out_port in forward.items():
            dp = self.datapaths.get(dpid)
            if dp is not None:
                self._add_flow(dp, "10.0.0.1", "10.0.0.2", out_port)

        for dpid, out_port in reverse.items():
            dp = self.datapaths.get(dpid)
            if dp is not None:
                self._add_flow(dp, "10.0.0.2", "10.0.0.1", out_port)

        if use_backup:
            self.backup_flow_baseline = self.flow_packet_counts.get(
                (3, "10.0.0.1", "10.0.0.2"), 0
            )
            self.pending_recovery = (
                self.congestion_detected_at is not None
            )
        else:
            self.pending_recovery = False
            self.congestion_detected_at = None
            self.backup_low_since = None

        self.backup_active = use_backup
        self.last_switch = time.monotonic()

        route_name = (
            "BACKUP via s3" if use_backup else "PRIMARY via s2"
        )
        self.logger.warning("ROUTE CHANGE: %s", route_name)

    @set_ev_cls(
        ofp_event.EventOFPSwitchFeatures,
        CONFIG_DISPATCHER,
    )
    def switch_features_handler(self, ev):
        dp = ev.msg.datapath
        self.datapaths[dp.id] = dp

        parser = dp.ofproto_parser
        ofp = dp.ofproto
        actions = [
            parser.OFPActionOutput(
                ofp.OFPP_CONTROLLER,
                ofp.OFPCML_NO_BUFFER,
            )
        ]
        instructions = [
            parser.OFPInstructionActions(
                ofp.OFPIT_APPLY_ACTIONS, actions
            )
        ]

        dp.send_msg(parser.OFPFlowMod(
            datapath=dp,
            priority=0,
            match=parser.OFPMatch(),
            instructions=instructions,
        ))
        self.logger.info("Switch %s connected", dp.id)

        if len(self.datapaths) == 4 and not self.route_initialized:
            self.route_initialized = True
            self._install_route(use_backup=False)

    @set_ev_cls(
        ofp_event.EventOFPPortStatsReply,
        MAIN_DISPATCHER,
    )
    def port_stats_reply_handler(self, ev):
        dp = ev.msg.datapath
        now = time.monotonic()

        capacities = {
            (1, 2): self.PRIMARY_BW,
            (2, 2): self.PRIMARY_BW,
            (1, 3): self.BACKUP_BW,
            (3, 2): self.BACKUP_BW,
        }

        for stat in ev.msg.body:
            key = (dp.id, stat.port_no)
            current_bytes = stat.tx_bytes
            previous = self.port_bytes.get(key)
            self.port_bytes[key] = (current_bytes, now)

            if previous is None or key not in capacities:
                continue

            old_bytes, old_time = previous
            elapsed = now - old_time
            if elapsed <= 0:
                continue

            rate_bps = max(
                0, current_bytes - old_bytes
            ) * 8 / elapsed

            self.link_utilization[key] = (
                rate_bps / capacities[key]
            )

        if dp.id != 1:
            return

        primary_util = max(
            self.link_utilization.get((1, 2), 0.0),
            self.link_utilization.get((2, 2), 0.0),
        )
        backup_util = max(
            self.link_utilization.get((1, 3), 0.0),
            self.link_utilization.get((3, 2), 0.0),
        )

        if now - self.last_stats_log >= 5:
            self.logger.info(
                "LINK_UTILIZATION: primary=%.1f%% backup=%.1f%%",
                primary_util * 100,
                backup_util * 100,
            )
            self.last_stats_log = now

        if now - self.last_switch < self.HOLD_DOWN:
            return

        if not self.backup_active:
            if primary_util >= self.CONGESTION_THRESHOLD:
                self.congestion_detected_at = time.monotonic()
                self.logger.warning(
                    "CONGESTION DETECTED: switching to backup"
                )
                self._install_route(use_backup=True)
        else:
            if backup_util < self.RETURN_THRESHOLD:
                if self.backup_low_since is None:
                    self.backup_low_since = now
                elif (
                    now - self.backup_low_since
                    >= self.RETURN_STABLE_SECONDS
                ):
                    self.logger.info(
                        "Backup utilization low; returning to primary"
                    )
                    self._install_route(use_backup=False)
            else:
                self.backup_low_since = None

    @set_ev_cls(
        ofp_event.EventOFPFlowStatsReply,
        MAIN_DISPATCHER,
    )
    def flow_stats_reply_handler(self, ev):
        dp = ev.msg.datapath
        now = time.monotonic()

        active_transit_switch = 3 if self.backup_active else 2

        for stat in ev.msg.body:
            src = stat.match.get("ipv4_src")
            dst = stat.match.get("ipv4_dst")

            if src is None or dst is None:
                continue

            key = (dp.id, src, dst)
            self.flow_packet_counts[key] = stat.packet_count
            self.flow_byte_counts[key] = stat.byte_count

            if (
                self.backup_active
                and self.pending_recovery
                and dp.id == 3
                and src == "10.0.0.1"
                and dst == "10.0.0.2"
                and stat.packet_count > self.backup_flow_baseline
                and self.congestion_detected_at is not None
            ):
                recovery_seconds = (
                    time.monotonic() - self.congestion_detected_at
                )
                self.logger.warning(
                    "RECOVERY_TIME_SECONDS: %.6f",
                    recovery_seconds,
                )
                self.pending_recovery = False

            if (
                dp.id == active_transit_switch
                and src == "10.0.0.1"
                and dst == "10.0.0.2"
                and now - self.last_flow_log >= self.FLOW_LOG_INTERVAL
            ):
                route = "backup" if self.backup_active else "primary"
                self.logger.info(
                    "FLOW_STATS: route=%s switch=%s packets=%s bytes=%s",
                    route,
                    dp.id,
                    stat.packet_count,
                    stat.byte_count,
                )
                self.last_flow_log = now

    @set_ev_cls(
        ofp_event.EventOFPPacketIn,
        MAIN_DISPATCHER,
    )
    def packet_in_handler(self, ev):
        msg = ev.msg
        dp = msg.datapath
        parser = dp.ofproto_parser
        ofp = dp.ofproto
        in_port = msg.match["in_port"]

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)

        if eth is None or eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        # Static ARP is configured in the experiment topology.
        # Flood ARP only if one nevertheless reaches the controller.
        if eth.ethertype == ether_types.ETH_TYPE_ARP:
            actions = [parser.OFPActionOutput(ofp.OFPP_FLOOD)]
            dp.send_msg(parser.OFPPacketOut(
                datapath=dp,
                buffer_id=msg.buffer_id,
                in_port=in_port,
                actions=actions,
                data=(
                    msg.data
                    if msg.buffer_id == ofp.OFP_NO_BUFFER
                    else None
                ),
            ))
