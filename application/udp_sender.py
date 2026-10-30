import argparse
import json
import socket
import struct
import time

HEADER = struct.Struct("!IQ")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", default="10.0.0.2")
    parser.add_argument("--port", type=int, default=5001)
    parser.add_argument("--rate-mbps", type=float, default=5.0)
    parser.add_argument("--duration", type=float, default=25)
    parser.add_argument("--payload-size", type=int, default=1200)
    args = parser.parse_args()

    if args.rate_mbps <= 0 or args.duration <= 0:
        parser.error("Rate and duration must be positive")

    if args.payload_size <= 0 or args.payload_size > 60000:
        parser.error("Payload size must be between 1 and 60000")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    destination = (args.dest, args.port)
    payload = b"x" * args.payload_size

    interval = (
        args.payload_size * 8
        / (args.rate_mbps * 1_000_000)
    )

    start = time.monotonic()
    next_send = start
    sequence = 0

    while time.monotonic() - start < args.duration:
        now = time.monotonic()

        if now < next_send:
            time.sleep(next_send - now)

        sent_ns = time.monotonic_ns()
        packet = HEADER.pack(sequence, sent_ns) + payload
        sock.sendto(packet, destination)

        sequence += 1
        next_send += interval

    # Allow queued data packets to arrive before the end marker.
    time.sleep(0.5)
    sock.sendto(b"END" + struct.pack("!I", sequence), destination)

    print(json.dumps({
        "destination": f"{args.dest}:{args.port}",
        "target_rate_mbps": args.rate_mbps,
        "duration_seconds": args.duration,
        "payload_size_bytes": args.payload_size,
        "packets_sent": sequence,
    }, indent=2))

    sock.close()


if __name__ == "__main__":
    main()
