# CN-Project---Congestion-Detection-and-Traffic-Rerouting

# SDN-Based Congestion Detection and Dynamic Traffic Rerouting

## 1. Project Overview

This project implements a Software-Defined Networking (SDN) system that detects network congestion and dynamically reroutes UDP traffic through an alternative path.

The system uses an SDN controller to monitor network traffic, calculate link utilization and switch traffic between primary and backup paths when congestion is detected. A Streamlit dashboard provides real-time visualization of network performance and controller decisions.

## 2. Objectives

- Detect congestion using network traffic and OpenFlow statistics.
- Dynamically reroute traffic through a less-loaded path.
- Monitor throughput, packet loss, latency and recovery time.
- Evaluate network performance under normal and high traffic conditions.
- Visualize network activity through a real-time dashboard.

## 3. Technologies Used

| Component | Technology |
|---|---|
| Network emulator | Mininet |
| Virtual switches | Open vSwitch |
| SDN controller | OS-Ken |
| Communication protocol | OpenFlow 1.3 |
| Traffic generation | Python UDP sender |
| Traffic measurement | Python UDP receiver |
| Dashboard | Streamlit |
| Graphs | Plotly |
| Programming language | Python |

## 4. Network Topology

The network consists of four hosts and four OpenFlow switches.

- H1 and H2 act as traffic sources.
- H3 and H4 act as traffic destinations.
- S1, S2, S3 and S4 form the network infrastructure.

**Primary path:**

H1/H2 → S1 → S2 → S4 → H3/H4

**Backup path:**

H1/H2 → S1 → S3 → S4 → H3/H4

The primary path uses 2 Mbps links, while the backup path uses 10 Mbps links.

## 5. Congestion Detection and Rerouting

The OS-Ken controller monitors switch port statistics and estimates link utilization.

The implemented congestion threshold is 70%.

When congestion is detected on the primary path:

1. The controller identifies the congested path.
2. It installs the required OpenFlow rules.
3. Traffic is redirected through the backup path via S3.
4. The controller monitors the backup path.
5. When utilization becomes stable, traffic can return to the primary path.

This enables dynamic traffic management without manually changing the network topology.

## 6. UDP Traffic Generation and Measurement

Four UDP traffic flows are generated:

- H1 → H3
- H1 → H4
- H2 → H3
- H2 → H4

The UDP sender generates traffic at configurable rates and durations.

The UDP receiver collects packet sequence information and measures:

- Packets sent and received
- Packet loss
- Throughput
- Mean one-way latency

Receiver metrics are continuously written to JSON files for dashboard visualization.

## 7. Dashboard Features

The Streamlit dashboard provides a live view of the SDN network.

Its features include:

- Network topology visualization.
- Active and standby path representation.
- Current throughput.
- Packet loss percentage.
- Mean end-to-end latency.
- Recovery time after rerouting.
- Live performance graphs.
- Primary and backup path link utilization.
- Congestion threshold visualization.
- Controller event log and route transition history.

The dashboard refreshes automatically every 1.5 seconds.

## 8. Experiments

Two traffic scenarios are used to evaluate the system.

### Experiment 1: Normal Traffic

- Four UDP flows.
- 0.2 Mbps per flow.
- Aggregate offered traffic: 0.8 Mbps.
- Duration: 90 seconds.

This experiment evaluates network performance under normal traffic conditions.

### Experiment 2: High Traffic

- Four UDP flows.
- 1.5 Mbps per flow.
- Aggregate offered traffic: 6 Mbps.
- Duration: 90 seconds.

This experiment evaluates congestion detection, dynamic rerouting and network recovery under higher traffic load.

The dashboard and experiment result files provide performance measurements for both scenarios.

## 9. Project Structure

```text
CN-Project---Congestion-Detection-and-Traffic-Rerouting/
│
├── application/
│   ├── udp_sender.py
│   └── udp_receiver.py
│
├── controller/
│   └── controller.py
│
├── dashboard/
│   ├── app.py
│   ├── requirements.txt
│   └── README.md
│
├── mininet/
│   └── topology.py
│
├── results/
│   ├── experiment_1_normal_latest/
│   └── experiment_2_high_traffic_latest/
│
├── sdn_demo.py
├── start_sdn.sh
├── stop_sdn.sh
├── requirements.txt
└── README.md
```

## 10. Installation and Execution

### Prerequisites

- Ubuntu Linux
- Python 3
- Mininet
- Open vSwitch
- Git

### Step 1: Clone the repository

```bash
git clone https://github.com/fire-1607/CN-Project---Congestion-Detection-and-Traffic-Rerouting.git
cd CN-Project---Congestion-Detection-and-Traffic-Rerouting
```

### Step 2: Create and activate a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Step 3: Install Python dependencies

```bash
pip install -r requirements.txt
```

Mininet and Open vSwitch must also be installed and configured on Ubuntu.

### Step 4: Start the demonstration

```bash
chmod +x start_sdn.sh stop_sdn.sh
./start_sdn.sh
```

Select a traffic mode:

- `1` – Normal traffic (0.2 Mbps per flow).
- `2` – High traffic (1.5 Mbps per flow).

### Step 5: Open the dashboard

Open the following URL in your browser:

```text
http://localhost:8501
```

### Step 6: Stop the demonstration

```bash
./stop_sdn.sh
```

## 11. Results and Conclusion

The implementation demonstrates how SDN can be used to monitor network conditions and dynamically reroute traffic when congestion occurs.

The experiments demonstrate:
- Real-time monitoring of network utilization.
- Detection of congestion on the primary path.
- Dynamic switching to the backup path.
- Verification of route recovery.
- Measurement and visualization of network performance.

The project provides a practical demonstration of SDN-based traffic management using Mininet, Open vSwitch and OS-Ken.

## 12. Future Enhancements

- Improve congestion prediction using machine learning.
- Explore adaptive congestion thresholds.
- Evaluate performance with larger network topologies.
- Investigate load balancing and flow-table resource management.
- Extend the dashboard with additional network analytics.
