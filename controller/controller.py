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


class CongestionController(app_manager.OSKenApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    PRIMARY_BW = 2_000_000
    BACKUP_BW = 10_000_000

    CONGESTION_THRESHOLD = float(os.environ.get("CONGESTION_THRESHOLD", "0.70"))
    RETURN_THRESHOLD = 0.30

    POLL_INTERVAL = 2
    HOLD_DOWN = 6
    RETURN_STABLE_SECONDS = 10

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.datapaths = {}
        self.port_bytes = {}
        self.link_utilization = {}

        self.backup_active = False
        self.route_initialized = False
        self.last_switch = 0
        self.backup_low_since = None
        self.last_stats_log = 0

        self.monitor_thread = hub.spawn(self._monitor)

    def _monitor(self):
        while True:
            for dp in list(self.datapaths.values()):
                request = dp.ofproto_parser.OFPPortStatsRequest(
                    dp, 0
                )
                dp.send_msg(request)

            hub.sleep(self.POLL_INTERVAL)

    def _add_flow(self, dp, src, dst, out_port):
        parser = dp.ofproto_parser
        ofp = dp.ofproto

        match = parser.OFPMatch(
            eth_type=0x0800,
            ipv4_src=src,
            ipv4_dst=dst
        )

        actions = [parser.OFPActionOutput(out_port)]
        instructions = [
            parser.OFPInstructionActions(
                ofp.OFPIT_APPLY_ACTIONS,
                actions
            )
        ]

        dp.send_msg(parser.OFPFlowMod(
            datapath=dp,
            priority=100,
            match=match,
            instructions=instructions
        ))

    def _install_route(self, use_backup):
        # Forward direction: h1 -> h2
        if use_backup:
            forward = {
                1: 3,   # s1 -> s3
                3: 2,   # s3 -> s4
                4: 3    # s4 -> h2
            }
            reverse = {
                4: 2,   # s4 -> s3
                3: 1,   # s3 -> s1
                1: 1    # s1 -> h1
            }
        else:
            forward = {
                1: 2,   # s1 -> s2
                2: 2,   # s2 -> s4
                4: 3    # s4 -> h2
            }
            reverse = {
                4: 1,   # s4 -> s2
                2: 1,   # s2 -> s1
                1: 1    # s1 -> h1
            }

        for dpid, out_port in forward.items():
            dp = self.datapaths.get(dpid)
            if dp is not None:
                self._add_flow(
                    dp, '10.0.0.1', '10.0.0.2', out_port
                )

        for dpid, out_port in reverse.items():
            dp = self.datapaths.get(dpid)
            if dp is not None:
                self._add_flow(
                    dp, '10.0.0.2', '10.0.0.1', out_port
                )

        self.backup_active = use_backup
        self.last_switch = time.time()
        self.backup_low_since = None

        route_name = 'BACKUP via s3' if use_backup else 'PRIMARY via s2'
        self.logger.warning('ROUTE CHANGE: %s', route_name)

    @set_ev_cls(
        ofp_event.EventOFPSwitchFeatures,
        CONFIG_DISPATCHER
    )
    def switch_features_handler(self, ev):
        dp = ev.msg.datapath
        self.datapaths[dp.id] = dp

        parser = dp.ofproto_parser
        ofp = dp.ofproto

        actions = [
            parser.OFPActionOutput(
                ofp.OFPP_CONTROLLER,
                ofp.OFPCML_NO_BUFFER
            )
        ]

        instructions = [
            parser.OFPInstructionActions(
                ofp.OFPIT_APPLY_ACTIONS,
                actions
            )
        ]

        dp.send_msg(parser.OFPFlowMod(
            datapath=dp,
            priority=0,
            match=parser.OFPMatch(),
            instructions=instructions
        ))

        self.logger.info('Switch %s connected', dp.id)

        if len(self.datapaths) == 4 and not self.route_initialized:
            self.route_initialized = True
            self._install_route(use_backup=False)

    @set_ev_cls(
        ofp_event.EventOFPPortStatsReply,
        MAIN_DISPATCHER
    )
    def port_stats_reply_handler(self, ev):
        dp = ev.msg.datapath
        now = time.time()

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

        # Evaluate once per response from s1.
        if dp.id != 1:
            return

        primary_util = self.link_utilization.get((1, 2), 0.0)
        backup_util = self.link_utilization.get((1, 3), 0.0)

        if now - self.last_stats_log >= 5:
            self.logger.info(
                'Link utilization: primary=%.1f%%, backup=%.1f%%',
                primary_util * 100,
                backup_util * 100
            )
            self.last_stats_log = now

        if now - self.last_switch < self.HOLD_DOWN:
            return

        if not self.backup_active:
            if primary_util >= self.CONGESTION_THRESHOLD:
                self.logger.warning(
                    'CONGESTION DETECTED: switching to backup'
                )
                self._install_route(use_backup=True)

        else:
            if backup_util < self.RETURN_THRESHOLD:
                if self.backup_low_since is None:
                    self.backup_low_since = now
                elif now - self.backup_low_since >= self.RETURN_STABLE_SECONDS:
                    self.logger.info(
                        'Backup traffic is low; returning to primary'
                    )
                    self._install_route(use_backup=False)
            else:
                self.backup_low_since = None
