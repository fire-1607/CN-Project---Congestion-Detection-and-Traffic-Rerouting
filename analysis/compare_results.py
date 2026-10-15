import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
GRAPHS = RESULTS / "graphs"

RUNS = {
    "Static routing": RESULTS / "udp_static_receiver.log",
    "Dynamic rerouting": RESULTS / "udp_run1_receiver.log",
}

METRICS = [
    ("throughput_mbps", "Receiver throughput (Mbps)", "throughput.png"),
    ("packet_loss_percent", "Packet loss (%)", "packet_loss.png"),
    ("mean_one_way_delay_ms", "Mean measured one-way delay (ms)", "latency.png"),
]

def read_result(path):
    if not path.exists():
        raise FileNotFoundError(f"Missing results file: {path}")

    content = path.read_text()
    start = content.find("{")
    if start < 0:
        raise ValueError(f"No JSON measurement found in {path}")

    data, _ = json.JSONDecoder().raw_decode(content[start:])
    return data

def main():
    GRAPHS.mkdir(parents=True, exist_ok=True)
    rows = []

    for mode, path in RUNS.items():
        result = read_result(path)
        rows.append({"mode": mode, **result})

    columns = [
        "mode",
        "packets_sent",
        "packets_received",
        "packets_lost",
        "packet_loss_percent",
        "payload_bytes_received",
        "elapsed_seconds",
        "throughput_mbps",
        "mean_one_way_delay_ms",
    ]

    csv_path = RESULTS / "comparison.csv"
    with csv_path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in columns})

    labels = [row["mode"] for row in rows]

    for key, ylabel, filename in METRICS:
        values = [row.get(key) for row in rows]
        if any(value is None for value in values):
            print(f"Skipping {filename}: a measurement is missing")
            continue

        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.bar(labels, values)
        ax.set_ylabel(ylabel)
        ax.set_title(ylabel + ": static vs dynamic")
        ax.grid(axis="y", alpha=0.3)
        ax.set_axisbelow(True)

        for index, value in enumerate(values):
            ax.text(index, value, f"{value:.2f}",
                    ha="center", va="bottom")

        fig.tight_layout()
        output = GRAPHS / filename
        fig.savefig(output, dpi=160)
        plt.close(fig)
        print(f"Created {output.relative_to(ROOT)}")

    print(f"Created {csv_path.relative_to(ROOT)}")
    print("\nResults from the saved runs:")
    for row in rows:
        print(
            f"{row['mode']}: "
            f"throughput={row.get('throughput_mbps')} Mbps, "
            f"loss={row.get('packet_loss_percent')}%, "
            f"delay={row.get('mean_one_way_delay_ms')} ms"
        )

if __name__ == "__main__":
    main()
