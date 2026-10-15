import csv
import json
import re
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mininet"))

from topology import CongestionTopo
from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController
from mininet.link import TCLink

TRIALS = int(os.environ.get("TRIALS", "3"))
DURATION = float(os.environ.get("DURATION", "25"))
RATE = float(os.environ.get("RATE", "5"))

OSKEN = ROOT / ".venv" / "bin" / "osken-manager"
PYTHON = sys.executable
RESULTS = ROOT / "results"

def wait_for_controller(proc, log_path, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(
                f"Controller exited. Check {log_path}"
            )
        try:
            with socket.create_connection(
                ("127.0.0.1", 6653), timeout=0.3
            ):
                return
        except OSError:
            time.sleep(0.25)
    raise RuntimeError(f"Controller did not listen. Check {log_path}")

def read_json_log(path):
    text = path.read_text()
    pos = text.find("{")
    if pos < 0:
        raise RuntimeError(f"No JSON measurements in {path}")
    data, _ = json.JSONDecoder().raw_decode(text[pos:])
    return data

def run_trial(mode, trial, writer):
    threshold = "5.0" if mode == "static" else "0.70"
    tag = f"{mode}_run{trial}"

    rx_path = RESULTS / f"udp_{tag}_receiver.log"
    tx_path = RESULTS / f"udp_{tag}_sender.log"
    ctl_path = RESULTS / f"controller_{tag}.log"
    flow_path = RESULTS / f"flows_{tag}.log"

    controller = None
    controller_file = None
    net = None
    receiver = None
    sender = None
    rx_file = None
    tx_file = None

    print(f"\n--- {mode.upper()} trial {trial}/{TRIALS} ---")

    try:
        subprocess.run(["mn", "-c"], check=False,
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)

        # Do not accidentally attach to a controller from another run.
        try:
            with socket.create_connection(
                ("127.0.0.1", 6653), timeout=0.2
            ):
                raise RuntimeError(
                    "Port 6653 is already in use. Stop the old "
                    "OS-Ken controller with Ctrl+C, then retry."
                )
        except ConnectionRefusedError:
            pass
        except TimeoutError:
            pass
        except OSError:
            pass

        env = os.environ.copy()
        env["EVENTLET_NO_GREENDNS"] = "yes"
        env["CONGESTION_THRESHOLD"] = threshold

        controller_file = open(ctl_path, "w")
        controller = subprocess.Popen(
            [str(OSKEN), str(ROOT / "controller" / "controller.py")],
            cwd=ROOT,
            env=env,
            stdout=controller_file,
            stderr=subprocess.STDOUT,
        )
        wait_for_controller(controller, ctl_path)

        net = Mininet(
            topo=CongestionTopo(),
            switch=OVSSwitch,
            controller=None,
            link=TCLink,
            autoStaticArp=True,
            build=True,
        )
        net.addController(
            "c0",
            controller=RemoteController,
            ip="127.0.0.1",
            port=6653,
        )
        net.start()

        time.sleep(3)
        loss = net.pingAll()
        print(f"Ping loss: {loss}%")
        if loss != 0:
            raise RuntimeError("Basic connectivity test failed.")

        h1 = net.get("h1")
        h2 = net.get("h2")

        rx_file = open(rx_path, "w")
        tx_file = open(tx_path, "w")

        receiver = h2.popen(
            [
                PYTHON, "-u", str(ROOT / "application" / "udp_receiver.py"),
                "--bind", "10.0.0.2", "--port", "5001",
            ],
            stdout=rx_file,
            stderr=subprocess.STDOUT,
        )

        time.sleep(1)

        sender = h1.popen(
            [
                PYTHON, str(ROOT / "application" / "udp_sender.py"),
                "--dest", "10.0.0.2",
                "--port", "5001",
                "--rate-mbps", str(RATE),
                "--duration", str(DURATION),
            ],
            stdout=tx_file,
            stderr=subprocess.STDOUT,
        )

        sender.wait(timeout=DURATION + 20)
        receiver.wait(timeout=DURATION + 50)
        rx_file.flush()
        tx_file.flush()

        for sw in ("s1", "s2", "s3", "s4"):
            result = subprocess.run(
                ["ovs-ofctl", "-O", "OpenFlow13",
                 "dump-flows", sw],
                capture_output=True,
                text=True,
                check=False,
            )
            with open(flow_path, "a") as f:
                f.write(f"\n### {sw} ###\n{result.stdout}")

        result = read_json_log(rx_path)
        controller_file.flush()
        controller_text = ctl_path.read_text()
        backup = "ROUTE CHANGE: BACKUP via s3" in controller_text
        recovery_match = re.search(
            r"RECOVERY_TIME_SECONDS:\s*([0-9.eE+-]+)",
            controller_text,
        )
        recovery_time = (
            float(recovery_match.group(1))
            if recovery_match else None
        )

        row = {
            "mode": mode,
            "trial": trial,
            "threshold": float(threshold),
            "packets_sent": result.get("packets_sent"),
            "packets_received": result.get("packets_received"),
            "packets_lost": result.get("packets_lost"),
            "packet_loss_percent": result.get("packet_loss_percent"),
            "throughput_mbps": result.get("throughput_mbps"),
            "elapsed_seconds": result.get("elapsed_seconds"),
            "mean_one_way_delay_ms": result.get(
                "mean_one_way_delay_ms"
            ),
            "recovery_time_seconds": recovery_time,
            "backup_route_activated": backup,
        }
        writer.writerow(row)
        print(json.dumps(row, indent=2))

        if mode == "dynamic" and not backup:
            print(
                "WARNING: The dynamic run did not record a backup "
                "route change. Inspect the controller log."
            )

    finally:
        if sender is not None and sender.poll() is None:
            sender.terminate()
        if receiver is not None and receiver.poll() is None:
            receiver.terminate()
        if net is not None:
            net.stop()
        if controller is not None:
            controller.terminate()
            try:
                controller.wait(timeout=5)
            except subprocess.TimeoutExpired:
                controller.kill()
                controller.wait()
        for f in (rx_file, tx_file, controller_file):
            if f is not None:
                f.close()
        subprocess.run(["mn", "-c"], check=False,
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)

def main():
    if os.geteuid() != 0:
        raise SystemExit(
            "Run as root: sudo env TRIALS=1 python3 "
            "experiments/run_experiments.py"
        )
    if not OSKEN.exists():
        raise SystemExit(f"OS-Ken not found at {OSKEN}")

    RESULTS.mkdir(parents=True, exist_ok=True)
    csv_path = RESULTS / "repeated_runs.csv"
    fields = [
        "mode", "trial", "threshold", "packets_sent",
        "packets_received", "packets_lost", "packet_loss_percent",
        "throughput_mbps", "elapsed_seconds",
        "mean_one_way_delay_ms", "recovery_time_seconds",
        "backup_route_activated",
    ]

    with csv_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for mode in ("static", "dynamic"):
            for trial in range(1, TRIALS + 1):
                run_trial(mode, trial, writer)
                f.flush()

    print(f"\nSaved measurements to {csv_path}")

if __name__ == "__main__":
    main()
