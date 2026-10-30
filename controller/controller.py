import json
import os
import time
from pathlib import Path

from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from os_ken.ofproto import ofproto_v1_3
from os_ken.lib import hub
from os_ken.lib.packet import packet, ethernet, ether_types


class CongestionController(app_manager.OSKenApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]
    PRIMARY_BW = 2_000_000
    BACKUP_BW = 10_000_000
    CONGESTION_THRESHOLD = float(os.environ.get('CONGESTION_THRESHOLD', '0.70'))
    RETURN_THRESHOLD = 0.30
    POLL_INTERVAL = 1
    HOLD_DOWN = 6
    RETURN_STABLE_SECONDS = 10
    FLOW_LOG_INTERVAL = 5

    LEFT_HOSTS = {'10.0.0.1': 1, '10.0.0.2': 2}  # IP -> s1 access port
    RIGHT_HOSTS = {'10.0.0.3': 3, '10.0.0.4': 4} # IP -> s4 access port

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
        self.recovery_time_seconds = None
        self.recovery_history = []
        self.live_events = []
        self.route_history = []
        self.live_metrics_path = Path(os.environ.get(
            'SDN_CONTROLLER_METRICS',
            str(Path(__file__).resolve().parents[1] / 'results' / 'live_controller.json')))
        self.live_history = []
        self.monitor_thread = hub.spawn(self._monitor)

    def _record_event(self, message, level='info'):
        event = {'time': time.strftime('%H:%M:%S'), 'timestamp': time.time(),
                 'event': message, 'level': level}
        self.live_events.insert(0, event)
        self.live_events = self.live_events[:40]

    def _write_live_metrics(self, primary_util=None, backup_util=None):
        primary_util = (max(self.link_utilization.get((1, 3), 0.0),
                            self.link_utilization.get((2, 2), 0.0))
                        if primary_util is None else primary_util)
        backup_util = (max(self.link_utilization.get((1, 4), 0.0),
                           self.link_utilization.get((3, 2), 0.0))
                       if backup_util is None else backup_util)
        now = time.time()
        snapshot = {
            'timestamp': now,
            'connected_switches': sorted(self.datapaths.keys()),
            'connected_switch_count': len(self.datapaths),
            'active_route': 'backup' if self.backup_active else 'primary',
            'congestion': bool(not self.backup_active and primary_util >= self.CONGESTION_THRESHOLD),
            'primary_utilization': round(primary_util * 100, 2),
            'backup_utilization': round(backup_util * 100, 2),
            'primary_capacity_mbps': 2.0,
            'backup_capacity_mbps': 10.0,
            'congestion_threshold_percent': self.CONGESTION_THRESHOLD * 100,
            'recovery_time_seconds': self.recovery_time_seconds,
            'recovery_history': self.recovery_history[-30:],
            'route_history': self.route_history[-30:],
            'events': self.live_events,
            'history': self.live_history[-180:],
            'controller_role': 'OpenFlow 1.3 control plane: collects port/flow statistics, detects congestion, installs route flows and verifies recovery.',
        }
        self.live_history.append({'time': time.strftime('%H:%M:%S'), 'timestamp': now,
                                  'primary_utilization': snapshot['primary_utilization'],
                                  'backup_utilization': snapshot['backup_utilization']})
        snapshot['history'] = self.live_history[-180:]
        try:
            self.live_metrics_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.live_metrics_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(snapshot))
            os.replace(tmp, self.live_metrics_path)
        except OSError as exc:
            self.logger.warning('Could not write dashboard telemetry: %s', exc)

    def _monitor(self):
        while True:
            for dp in list(self.datapaths.values()):
                parser, ofp = dp.ofproto_parser, dp.ofproto
                dp.send_msg(parser.OFPPortStatsRequest(dp, 0))
                dp.send_msg(parser.OFPFlowStatsRequest(
                    dp, flags=0, table_id=ofp.OFPTT_ALL, out_port=ofp.OFPP_ANY,
                    out_group=ofp.OFPG_ANY, cookie=0, cookie_mask=0,
                    match=parser.OFPMatch()))
            hub.sleep(self.POLL_INTERVAL)

    def _add_flow(self, dp, src, dst, out_port):
        parser, ofp = dp.ofproto_parser, dp.ofproto
        match = parser.OFPMatch(eth_type=0x0800, ipv4_src=src, ipv4_dst=dst)
        actions = [parser.OFPActionOutput(out_port)]
        instructions = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
        dp.send_msg(parser.OFPFlowMod(datapath=dp, priority=200, match=match, instructions=instructions))

    def _install_one_direction(self, src, dst, use_backup):
        if src in self.LEFT_HOSTS and dst in self.RIGHT_HOSTS:
            branch = 4 if use_backup else 3
            transit = 3 if use_backup else 2
            self._add_flow(self.datapaths.get(1), src, dst, branch)
            self._add_flow(self.datapaths.get(3 if use_backup else 2), src, dst, 2)
            self._add_flow(self.datapaths.get(4), src, dst, self.RIGHT_HOSTS[dst])
        elif src in self.RIGHT_HOSTS and dst in self.LEFT_HOSTS:
            branch = 2 if use_backup else 1
            transit = 3 if use_backup else 2
            self._add_flow(self.datapaths.get(4), src, dst, branch)
            self._add_flow(self.datapaths.get(3 if use_backup else 2), src, dst, 1)
            self._add_flow(self.datapaths.get(1), src, dst, self.LEFT_HOSTS[dst])

    def _backup_packets(self):
        return sum(value for (dpid, src, dst), value in self.flow_packet_counts.items()
                   if dpid == 3 and src in self.LEFT_HOSTS and dst in self.RIGHT_HOSTS)

    def _install_route(self, use_backup):
        for src in self.LEFT_HOSTS:
            for dst in self.RIGHT_HOSTS:
                self._install_one_direction(src, dst, use_backup)
                self._install_one_direction(dst, src, use_backup)
        # Same-side traffic stays local to the access switch (needed by pingall).
        for hosts, switch_id in ((self.LEFT_HOSTS, 1), (self.RIGHT_HOSTS, 4)):
            for src in hosts:
                for dst, out_port in hosts.items():
                    if src != dst:
                        self._add_flow(self.datapaths.get(switch_id), src, dst, out_port)
        if use_backup:
            self.backup_flow_baseline = self._backup_packets()
            self.pending_recovery = self.congestion_detected_at is not None
        else:
            self.pending_recovery = False
            self.congestion_detected_at = None
            self.backup_low_since = None
        self.backup_active = use_backup
        self.last_switch = time.monotonic()
        route = 'backup' if use_backup else 'primary'
        label = 'BACKUP via s3' if use_backup else 'PRIMARY via s2'
        event = {'time': time.strftime('%H:%M:%S'), 'timestamp': time.time(), 'route': route,
                 'label': label, 'reason': 'Congestion threshold crossed' if use_backup else 'Stable low utilization'}
        self.route_history.append(event)
        self.logger.warning('ROUTE CHANGE: %s', label)
        self._record_event('SDN controller installed flows: traffic moved to ' + label, 'success')
        self._write_live_metrics()

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        dp = ev.msg.datapath
        self.datapaths[dp.id] = dp
        parser, ofp = dp.ofproto_parser, dp.ofproto
        actions = [parser.OFPActionOutput(ofp.OFPP_CONTROLLER, ofp.OFPCML_NO_BUFFER)]
        instructions = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
        dp.send_msg(parser.OFPFlowMod(datapath=dp, priority=0, match=parser.OFPMatch(), instructions=instructions))
        self.logger.info('Switch %s connected', dp.id)
        self._record_event(f'OpenFlow switch S{dp.id} connected to controller', 'info')
        if len(self.datapaths) == 4 and not self.route_initialized:
            self.route_initialized = True
            self._install_route(False)
        self._write_live_metrics()

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def port_stats_reply_handler(self, ev):
        dp, now = ev.msg.datapath, time.monotonic()
        capacities = {(1, 3): self.PRIMARY_BW, (2, 2): self.PRIMARY_BW,
                      (1, 4): self.BACKUP_BW, (3, 2): self.BACKUP_BW}
        for stat in ev.msg.body:
            key = (dp.id, stat.port_no)
            current = stat.tx_bytes
            previous = self.port_bytes.get(key)
            self.port_bytes[key] = (current, now)
            if previous is None or key not in capacities:
                continue
            old_bytes, old_time = previous
            elapsed = now - old_time
            if elapsed > 0:
                rate = max(0, current - old_bytes) * 8 / elapsed
                self.link_utilization[key] = rate / capacities[key]
        if dp.id != 1:
            return
        primary = max(self.link_utilization.get((1, 3), 0.0), self.link_utilization.get((2, 2), 0.0))
        backup = max(self.link_utilization.get((1, 4), 0.0), self.link_utilization.get((3, 2), 0.0))
        self._write_live_metrics(primary, backup)
        if now - self.last_stats_log >= 5:
            self.logger.info('LINK_UTILIZATION: primary=%.1f%% backup=%.1f%%', primary * 100, backup * 100)
            self.last_stats_log = now
        if now - self.last_switch < self.HOLD_DOWN:
            return
        if not self.backup_active and primary >= self.CONGESTION_THRESHOLD:
            self.congestion_detected_at = time.monotonic()
            self.logger.warning('CONGESTION DETECTED: switching to backup')
            self._record_event('Congestion detected on primary path; controller is rerouting flows', 'error')
            self._install_route(True)
        elif self.backup_active:
            if backup < self.RETURN_THRESHOLD:
                if self.backup_low_since is None:
                    self.backup_low_since = now
                elif now - self.backup_low_since >= self.RETURN_STABLE_SECONDS:
                    self.logger.info('Backup utilization low; returning to primary')
                    self._install_route(False)
            else:
                self.backup_low_since = None

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply_handler(self, ev):
        dp, now = ev.msg.datapath, time.monotonic()
        active_transit = 3 if self.backup_active else 2
        for stat in ev.msg.body:
            src, dst = stat.match.get('ipv4_src'), stat.match.get('ipv4_dst')
            if not src or not dst:
                continue
            key = (dp.id, src, dst)
            self.flow_packet_counts[key] = stat.packet_count
            self.flow_byte_counts[key] = stat.byte_count
            if self.backup_active and self.pending_recovery and dp.id == 3 and src in self.LEFT_HOSTS and dst in self.RIGHT_HOSTS and self._backup_packets() > self.backup_flow_baseline and self.congestion_detected_at is not None:
                self.recovery_time_seconds = round(time.monotonic() - self.congestion_detected_at, 4)
                self.recovery_history.append({'time': time.strftime('%H:%M:%S'), 'timestamp': time.time(),
                                              'recovery_time_seconds': self.recovery_time_seconds})
                self.logger.warning('RECOVERY_TIME_SECONDS: %.6f', self.recovery_time_seconds)
                self._record_event(f'Backup path verified by flow stats; recovery {self.recovery_time_seconds:.3f} s', 'success')
                self.pending_recovery = False
                self._write_live_metrics()
            if dp.id == active_transit and src in self.LEFT_HOSTS and dst in self.RIGHT_HOSTS and now - self.last_flow_log >= self.FLOW_LOG_INTERVAL:
                self.logger.info('FLOW_STATS: route=%s switch=%s src=%s dst=%s packets=%s bytes=%s',
                                 'backup' if self.backup_active else 'primary', dp.id, src, dst,
                                 stat.packet_count, stat.byte_count)
                self.last_flow_log = now

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        msg, dp = ev.msg, ev.msg.datapath
        parser, ofp = dp.ofproto_parser, dp.ofproto
        in_port = msg.match['in_port']
        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)
        if eth is None or eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return
        if eth.ethertype == ether_types.ETH_TYPE_ARP:
            actions = [parser.OFPActionOutput(ofp.OFPP_FLOOD)]
            dp.send_msg(parser.OFPPacketOut(datapath=dp, buffer_id=msg.buffer_id, in_port=in_port,
                                            actions=actions, data=msg.data if msg.buffer_id == ofp.OFP_NO_BUFFER else None))
