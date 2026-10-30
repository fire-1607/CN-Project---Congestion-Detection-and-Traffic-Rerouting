import argparse
import json
import socket
import struct
import time
from collections import defaultdict, deque
from pathlib import Path

HEADER = struct.Struct('!IQ')


def main():
    parser = argparse.ArgumentParser(description='Persistent multi-sender UDP measurement receiver')
    parser.add_argument('--bind', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--metrics-file', required=True)
    parser.add_argument('--expected-senders', type=int, default=2)
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((args.bind, args.port))
    sock.settimeout(0.25)

    # Per-source sequence tracking means simultaneous h1/h2 senders do not collide.
    received_sequences = defaultdict(set)
    highest_sequence = defaultdict(lambda: -1)
    expected_by_sender = {}
    latency_window = deque(maxlen=5000)
    total_payload_bytes = 0
    interval_payload_bytes = 0
    history = []
    last_publish = time.monotonic()
    started_at = time.time()
    first_packet_mono = None
    finished_at_mono = None
    metrics_path = Path(args.metrics_file)

    def publish(force=False):
        nonlocal interval_payload_bytes, last_publish, finished_at_mono
        now_mono = time.monotonic()

        senders_seen = set(received_sequences) | set(expected_by_sender)
        received = sum(len(v) for v in received_sequences.values())
        inferred_sent = sum(max(highest_sequence[ip] + 1, expected_by_sender.get(ip, 0)) for ip in senders_seen)
        sent = max(received, inferred_sent)
        lost = max(0, sent - received)
        loss_pct = 100.0 * lost / sent if sent else 0.0
        latency = sum(latency_window) / len(latency_window) if latency_window else 0.0
        finished = len(expected_by_sender) >= args.expected_senders

        if finished and first_packet_mono is not None:
            if finished_at_mono is None:
                finished_at_mono = now_mono
            elapsed = max(0.001, finished_at_mono - first_packet_mono)
            throughput = total_payload_bytes * 8 / elapsed / 1_000_000
        else:
            interval = max(0.001, now_mono - last_publish)
            throughput = interval_payload_bytes * 8 / interval / 1_000_000

        interval_payload_bytes = 0
        last_publish = now_mono
        snapshot = {
            'timestamp': time.time(),
            'started_at': started_at,
            'receiver_ip': args.bind,
            'receiver_port': args.port,
            'senders_seen': sorted(senders_seen),
            'senders_finished': len(expected_by_sender),
            'expected_senders': args.expected_senders,
            'receiver_online': True,
            'traffic_active': bool(senders_seen) and not finished,
            'run_complete': finished,
            'packets_sent': sent,
            'packets_received': received,
            'packets_lost': lost,
            'packet_loss_percent': round(loss_pct, 3),
            'throughput_mbps': round(throughput, 3),
            'mean_one_way_delay_ms': round(latency, 3),
            'payload_bytes_received': total_payload_bytes,
            'history': history[-180:],
        }
        history.append({
            'time': time.strftime('%H:%M:%S'),
            'timestamp': snapshot['timestamp'],
            'throughput_mbps': snapshot['throughput_mbps'],
            'mean_one_way_delay_ms': snapshot['mean_one_way_delay_ms'],
            'packet_loss_percent': snapshot['packet_loss_percent'],
            'packets_received': snapshot['packets_received'],
        })
        snapshot['history'] = history[-180:]
        try:
            metrics_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = metrics_path.with_suffix('.tmp')
            temp_path.write_text(json.dumps(snapshot))
            temp_path.replace(metrics_path)
        except OSError as exc:
            print(f'Could not write metrics: {exc}', flush=True)

    print(f'Listening on {args.bind}:{args.port}; expecting {args.expected_senders} senders', flush=True)
    try:
        while True:
            try:
                data, peer = sock.recvfrom(65535)
            except socket.timeout:
                if time.monotonic() - last_publish >= 1.0:
                    publish()
                continue

            source_ip = peer[0]
            if data.startswith(b'END') and len(data) >= 7:
                sent_count = struct.unpack('!I', data[3:7])[0]
                expected_by_sender[source_ip] = sent_count
                print(f'END received from {source_ip}: {sent_count} packets', flush=True)
                publish(force=True)
                continue

            if len(data) < HEADER.size:
                continue
            seq, sent_ns = HEADER.unpack(data[:HEADER.size])
            if seq not in received_sequences[source_ip]:
                if first_packet_mono is None:
                    first_packet_mono = time.monotonic()
                received_sequences[source_ip].add(seq)
                highest_sequence[source_ip] = max(highest_sequence[source_ip], seq)
                payload_len = len(data) - HEADER.size
                total_payload_bytes += payload_len
                interval_payload_bytes += payload_len
                latency_window.append(max(0.0, (time.monotonic_ns() - sent_ns) / 1_000_000))

            if time.monotonic() - last_publish >= 1.0:
                publish()
    except KeyboardInterrupt:
        print('\nReceiver stopping; publishing final snapshot.', flush=True)
        publish(force=True)
    finally:
        sock.close()


if __name__ == '__main__':
    main()
