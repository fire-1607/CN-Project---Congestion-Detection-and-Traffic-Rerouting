import csv
import statistics
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
GRAPHS = RESULTS / "graphs"
INPUT = RESULTS / "repeated_runs.csv"

METRICS = [
    ("throughput_mbps", "Mean receiver throughput (Mbps)",
     "throughput.png"),
    ("packet_loss_percent", "Mean packet loss (%)",
     "packet_loss.png"),
    ("mean_one_way_delay_ms", "Mean measured one-way delay (ms)",
     "latency.png"),
]

def main():
    if not INPUT.exists():
        raise SystemExit(f"Missing {INPUT}")

    with INPUT.open(newline="") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        raise SystemExit("No experiment rows found.")

    modes = ["static", "dynamic"]
    grouped = {mode: [] for mode in modes}

    for row in rows:
        mode = row["mode"]
        if mode not in grouped:
            continue
        grouped[mode].append(row)

    if any(not grouped[mode] for mode in modes):
        raise SystemExit("Need both static and dynamic results.")

    def nums(mode, field):
        return [float(r[field]) for r in grouped[mode]
                if r.get(field, "") != ""]

    def mean(mode, field):
        values = nums(mode, field)
        return statistics.mean(values) if values else None

    def sd(mode, field):
        values = nums(mode, field)
        return statistics.stdev(values) if len(values) >= 2 else 0.0

    summary_path = RESULTS / "summary.csv"
    summary_fields = [
        "mode", "trials", "backup_activated_trials",
        "mean_throughput_mbps", "sd_throughput_mbps",
        "mean_packet_loss_percent", "sd_packet_loss_percent",
        "mean_one_way_delay_ms", "sd_one_way_delay_ms",
    ]

    with summary_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=summary_fields)
        writer.writeheader()

        for mode in modes:
            backup_count = sum(
                r["backup_route_activated"].lower() == "true"
                for r in grouped[mode]
            )
            writer.writerow({
                "mode": mode,
                "trials": len(grouped[mode]),
                "backup_activated_trials": backup_count,
                "mean_throughput_mbps": round(
                    mean(mode, "throughput_mbps"), 4
                ),
                "sd_throughput_mbps": round(
                    sd(mode, "throughput_mbps"), 4
                ),
                "mean_packet_loss_percent": round(
                    mean(mode, "packet_loss_percent"), 4
                ),
                "sd_packet_loss_percent": round(
                    sd(mode, "packet_loss_percent"), 4
                ),
                "mean_one_way_delay_ms": round(
                    mean(mode, "mean_one_way_delay_ms"), 3
                ),
                "sd_one_way_delay_ms": round(
                    sd(mode, "mean_one_way_delay_ms"), 3
                ),
            })

    GRAPHS.mkdir(parents=True, exist_ok=True)
    labels = ["Static routing", "Dynamic rerouting"]

    for field, ylabel, filename in METRICS:
        values = [mean(mode, field) for mode in modes]
        errors = [sd(mode, field) for mode in modes]

        fig, ax = plt.subplots(figsize=(7, 4.5))
        bars = ax.bar(
            labels, values, yerr=errors, capsize=5
        )
        ax.set_ylabel(ylabel)
        ax.set_title(f"{ylabel}: static vs dynamic")
        ax.grid(axis="y", alpha=0.3)
        ax.set_axisbelow(True)

        for bar, value in zip(bars, values):
            ax.annotate(
                f"{value:.3f}",
                (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                xytext=(0, 5), textcoords="offset points",
                ha="center", va="bottom",
            )

        fig.tight_layout()
        fig.savefig(GRAPHS / filename, dpi=160)
        plt.close(fig)
        print(f"Created {GRAPHS / filename}")

    print(f"Created {summary_path}")
    with summary_path.open() as f:
        print(f.read())

if __name__ == "__main__":
    main()
