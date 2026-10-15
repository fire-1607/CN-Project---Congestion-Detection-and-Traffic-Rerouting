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

MODES = ["static", "dynamic"]

METRICS = [
    ("throughput_mbps", "Mean receiver throughput (Mbps)",
     "throughput.png"),
    ("packet_loss_percent", "Mean packet loss (%)",
     "packet_loss.png"),
    ("mean_one_way_delay_ms", "Mean measured one-way delay (ms)",
     "latency.png"),
]


def values_for(rows, field):
    return [
        float(row[field])
        for row in rows
        if row.get(field) not in ("", None)
    ]


def mean_value(rows, field):
    values = values_for(rows, field)
    return statistics.mean(values) if values else None


def stdev_value(rows, field):
    values = values_for(rows, field)
    return statistics.stdev(values) if len(values) >= 2 else 0.0


def main():
    if not INPUT.exists():
        raise SystemExit(f"Missing experiment data: {INPUT}")

    with INPUT.open(newline="") as f:
        all_rows = list(csv.DictReader(f))

    if not all_rows:
        raise SystemExit("The experiment CSV has no data rows.")

    grouped = {
        mode: [row for row in all_rows if row["mode"] == mode]
        for mode in MODES
    }

    if any(not grouped[mode] for mode in MODES):
        raise SystemExit("Both static and dynamic runs are required.")

    GRAPHS.mkdir(parents=True, exist_ok=True)

    summary_fields = [
        "mode", "trials", "backup_activated_trials",
        "mean_throughput_mbps", "sd_throughput_mbps",
        "mean_packet_loss_percent", "sd_packet_loss_percent",
        "mean_one_way_delay_ms", "sd_one_way_delay_ms",
        "mean_recovery_time_seconds", "sd_recovery_time_seconds",
    ]

    summary_rows = []

    for mode in MODES:
        rows = grouped[mode]
        backup_count = sum(
            row.get("backup_route_activated", "").lower() == "true"
            for row in rows
        )

        summary_rows.append({
            "mode": mode,
            "trials": len(rows),
            "backup_activated_trials": backup_count,
            "mean_throughput_mbps": mean_value(rows, "throughput_mbps"),
            "sd_throughput_mbps": stdev_value(rows, "throughput_mbps"),
            "mean_packet_loss_percent": mean_value(
                rows, "packet_loss_percent"
            ),
            "sd_packet_loss_percent": stdev_value(
                rows, "packet_loss_percent"
            ),
            "mean_one_way_delay_ms": mean_value(
                rows, "mean_one_way_delay_ms"
            ),
            "sd_one_way_delay_ms": stdev_value(
                rows, "mean_one_way_delay_ms"
            ),
            "mean_recovery_time_seconds": mean_value(
                rows, "recovery_time_seconds"
            ),
            "sd_recovery_time_seconds": stdev_value(
                rows, "recovery_time_seconds"
            ),
        })

    def write_summary(path):
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=summary_fields)
            writer.writeheader()
            writer.writerows(summary_rows)

    write_summary(RESULTS / "summary.csv")
    write_summary(RESULTS / "comparison.csv")

    labels = ["Static routing", "Dynamic rerouting"]

    for field, ylabel, filename in METRICS:
        means = [
            mean_value(grouped[mode], field)
            for mode in MODES
        ]
        errors = [
            stdev_value(grouped[mode], field)
            for mode in MODES
        ]

        fig, ax = plt.subplots(figsize=(7, 4.5))
        bars = ax.bar(labels, means, yerr=errors, capsize=5)
        ax.set_ylabel(ylabel)
        ax.set_title(f"{ylabel}: static vs dynamic")
        ax.grid(axis="y", alpha=0.3)
        ax.set_axisbelow(True)

        for bar, value in zip(bars, means):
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

    recovery_rows = [
        row for row in grouped["dynamic"]
        if row.get("recovery_time_seconds") not in ("", None)
    ]

    if recovery_rows:
        trial_labels = [
            f"Trial {row['trial']}" for row in recovery_rows
        ]
        recovery_values = [
            float(row["recovery_time_seconds"])
            for row in recovery_rows
        ]

        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.bar(trial_labels, recovery_values)
        average = statistics.mean(recovery_values)
        ax.axhline(
            average, linestyle="--",
            label=f"Mean: {average:.3f} s",
        )
        ax.set_ylabel("Controller-observed recovery time (seconds)")
        ax.set_title("Congestion detection to first observed backup flow")
        ax.legend()
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(GRAPHS / "recovery_time.png", dpi=160)
        plt.close(fig)
        print(f"Created {GRAPHS / 'recovery_time.png'}")
    else:
        print(
            "No recovery timings were recorded. "
            "Inspect the dynamic controller logs."
        )

    print(f"Created {RESULTS / 'summary.csv'}")
    with (RESULTS / "summary.csv").open() as f:
        print(f.read())


if __name__ == "__main__":
    main()
