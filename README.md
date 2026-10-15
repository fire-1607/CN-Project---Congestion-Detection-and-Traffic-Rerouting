# Congestion Detection and Traffic Rerouting using SDN

## 1. Overview

This project implements Software-Defined Networking (SDN) based congestion
detection and dynamic traffic rerouting using Mininet, Open vSwitch, and OS-Ken.

The controller monitors OpenFlow port statistics, estimates link utilization,
and switches traffic from a congested primary route to an alternative route.

## 2. Objectives

- Create a multi-path network topology using Mininet.
- Implement an SDN controller using OS-Ken and OpenFlow 1.3.
- Detect congestion using link-utilization thresholds.
- Reroute traffic dynamically through an alternate path.
- Generate UDP traffic using custom Python socket applications.
- Compare static routing against dynamic rerouting using measured metrics.

## 3. Architecture

The network contains two hosts and four OpenFlow switches.

Primary route:
h1 -> s1 -> s2 -> s4 -> h2

Backup route:
h1 -> s1 -> s3 -> s4 -> h2

Host addresses:
- h1: 10.0.0.1/24
- h2: 10.0.0.2/24

Configured link capacities:
- Primary links: 2 Mbps
- Backup links: 10 Mbps

The controller uses a 70% utilization threshold for congestion detection.
For static-baseline experiments, the threshold is set to 5.0 (500%),
so congestion does not trigger a route change under the tested conditions.

## 4. Repository Structure

- controller/controller.py: SDN controller and congestion-monitoring logic.
- mininet/topology.py: Mininet network topology.
- application/udp_sender.py: UDP traffic generator.
- application/udp_receiver.py: UDP receiver and measurement collector.
- experiments/run_experiments.py: Repeated static and dynamic experiments.
- analysis/compare_results.py: CSV summary and graph generation.
- results/: Experiment logs, measurements, and graphs.
- tests/: Automated project checks.

## 5. Requirements

Tested in an Ubuntu ARM64 virtual machine.

Required components:
- Python 3
- Mininet
- Open vSwitch
- iproute2 and traffic-control support
- OS-Ken 3.1.1
- Matplotlib

Install the system packages:

    sudo apt update
    sudo apt install -y mininet openvswitch-switch iproute2 python3-venv python3-pip

Create the project Python environment:

    python3 -m venv .venv
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt

The Eventlet DNS workaround used in this environment is
EVENTLET_NO_GREENDNS=yes.

## 6. Run a Manual Experiment

The automated experiment runner starts and stops its own controller and
Mininet network. Stop other controller and Mininet instances first.

Run three trials per routing mode:

    sudo env PYTHONDONTWRITEBYTECODE=1 TRIALS=3 DURATION=25 RATE=5 \
      /usr/bin/python3 experiments/run_experiments.py

Environment variables:
- TRIALS: number of runs per routing mode.
- DURATION: UDP sending duration in seconds.
- RATE: UDP target sending rate in Mbps.

The script records static and dynamic results in:
- results/repeated_runs.csv
- results/controller_<mode>_run<trial>.log
- results/udp_<mode>_run<trial>_receiver.log
- results/udp_<mode>_run<trial>_sender.log

## 7. Analyze Results

Generate a summary and comparison graphs:

    .venv/bin/python analysis/compare_results.py

Outputs:
- results/summary.csv
- results/graphs/throughput.png
- results/graphs/packet_loss.png
- results/graphs/latency.png
- results/graphs/recovery_time.png

The summary includes means and sample standard deviations for the available
trials.

## 8. Final Experimental Results

Three static-routing and three dynamic-rerouting trials were performed
using a 5 Mbps UDP traffic source for 25 seconds.

| Metric | Static routing | Dynamic rerouting |
|---|---:|---:|
| Mean receiver throughput | 1.914 Mbps | 5.000 Mbps |
| Mean packet loss | 54.044% | 0.000% |
| Mean measured one-way delay | 4342.165 ms | 234.496 ms |
| Backup route activated | 0/3 trials | 3/3 trials |
| Mean recovery time | N/A | 1.001 seconds |

Recovery time is the controller-observed interval from congestion detection
until a subsequent flow-statistics reply confirms packets on the backup path.
It depends on polling and is not an exact packet-level interruption time.

One-way delay is calculated from sender and receiver timestamps. It includes
queueing and application-scheduling effects and is not pure propagation delay.

These results describe the tested Mininet and virtual-machine configuration
and should not be assumed to generalize to other network environments.

## 9. Limitations

- Results depend on the VM, CPU scheduling, Mininet, and configured link rates.
- The current evaluation uses a small topology and UDP traffic.
- Additional repetitions and scenarios are useful to assess robustness.
- The controller uses threshold-based decisions rather than a predictive model.
- The static baseline is implemented by setting the congestion threshold above
  the expected utilization range; controller and monitoring overhead remain.

## 10. Reproducibility

Use the commands in the Requirements, Run a Manual Experiment, and Analyze
Results sections. Preserve the generated CSV files and controller logs when
reporting results. Do not replace measured results with expected values.
