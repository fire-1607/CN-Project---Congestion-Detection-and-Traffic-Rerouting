import argparse
import json
import socket
import struct
import time

HEADER = struct.Struct("!IQ")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", default="10.0.0.2")
    parser.add_argument("--port", type=int, default=5001)
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.bind, args.port))

    print(f"Listening on {args.bind}:{args.port}", flush=True)

    received_sequences = set()
    payload_bytes = 0
    first_packet_time = None
    last_packet_time = None
    latencies_ms = []

    while True:
        data, _ = sock.recvfrom(65535)
        arrival = time.monotonic()

        if data.startswith(b"END") and len(data) >= 7:
            total_sent = struct.unpack("!I", data[3:7])[0]
            break

        if len(data) < HEADER.size:
            continue

        seq, sent_ns = HEADER.unpack(data[:HEADER.size])

        received_sequences.add(seq)
        payload_bytes += len(data) - HEADER.size

        if first_packet_time is None:
            first_packet_time = arrival

        last_packet_time = arrival
        latency_ms = (
            time.monotonic_ns() - sent_ns
        ) / 1_000_000
        latencies_ms.append(latency_ms)

    elapsed = max(
        0.000001,
        (last_packet_time or time.monotonic())
        - (first_packet_time or time.monotonic())
    )

    received = len(received_sequences)
    lost = max(0, total_sent - received)

    result = {
        "packets_sent": total_sent,
        "packets_received": received,
        "packets_lost": lost,
        "packet_loss_percent": round(
            100 * lost / total_sent, 3
        ) if total_sent else 0,
        "payload_bytes_received": payload_bytes,
        "elapsed_seconds": round(elapsed, 3),
        "throughput_mbps": round(
            payload_bytes * 8 / elapsed / 1_000_000, 3
        ),
        "mean_one_way_delay_ms": round(
            sum(latencies_ms) / len(latencies_ms), 3
        ) if latencies_ms else None,
    }

    print(json.dumps(result, indent=2))
    sock.close()


if __name__ == "__main__":
    main()
