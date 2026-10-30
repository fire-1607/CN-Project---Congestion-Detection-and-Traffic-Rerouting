import sys
import argparse
import signal
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "mininet"))

from mininet.net import Mininet
from mininet.node import RemoteController, OVSSwitch

from topology import CongestionTopo

ROOT = Path(__file__).resolve().parent
APP = ROOT / "application"
RESULTS = ROOT / "results"

running = True


def stop_handler(signum, frame):
    global running
    running = False


def main():
    global running

    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", type=float, default=0.2)
    parser.add_argument("--duration", type=int, default=300)
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)

    RESULTS.mkdir(exist_ok=True)

    net = Mininet(
        topo=CongestionTopo(),
        controller=None,
        switch=OVSSwitch,
        autoSetMacs=False,
        waitConnected=False
    )

    try:
        print("Starting SDN topology...", flush=True)

        net.addController(
            "c0",
            controller=RemoteController,
            ip="127.0.0.1",
            port=6653
        )

        net.start()

        print("Waiting for switches to connect...", flush=True)
        time.sleep(5)

        h1, h2, h3, h4 = (
            net.get("h1"),
            net.get("h2"),
            net.get("h3"),
            net.get("h4")
        )

        print("Starting UDP receivers...", flush=True)

        h3.cmd(
            f"python3 -u {APP}/udp_receiver.py "
            f"--bind 10.0.0.3 --port 5001 "
            f"--metrics-file {RESULTS}/live_udp_h3.json "
            f"--expected-senders 2 > /tmp/udp_h3.log 2>&1 &"
        )

        h4.cmd(
            f"python3 -u {APP}/udp_receiver.py "
            f"--bind 10.0.0.4 --port 5002 "
            f"--metrics-file {RESULTS}/live_udp_h4.json "
            f"--expected-senders 2 > /tmp/udp_h4.log 2>&1 &"
        )

        time.sleep(2)

        print(f"Starting four UDP flows at {args.rate} Mbps each...", flush=True)

        senders = [
            (h1, "10.0.0.3", 5001),
            (h1, "10.0.0.4", 5002),
            (h2, "10.0.0.3", 5001),
            (h2, "10.0.0.4", 5002),
        ]

        for index, (host, destination, port) in enumerate(senders, 1):
            host.cmd(
                f"python3 -u {APP}/udp_sender.py "
                f"--dest {destination} --port {port} "
                f"--rate-mbps {args.rate} "
                f"--duration {args.duration} "
                f"> /tmp/udp_sender_{index}.log 2>&1 &"
            )

        print("SDN network and UDP traffic are running.", flush=True)

        while running:
            time.sleep(1)

    finally:
        print("Stopping Mininet network...", flush=True)
        net.stop()
        print("Mininet stopped.", flush=True)


if __name__ == "__main__":
    main()
