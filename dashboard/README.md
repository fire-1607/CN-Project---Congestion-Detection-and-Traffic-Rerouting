# Live multi-host SDN dashboard

This dashboard uses **measured telemetry**, not generated sample values. It shows the four project KPIs (throughput, packet loss, latency and controller-verified recovery time), a four-host topology, active/standby paths, the OpenFlow controller role, event history and supplementary link utilization.

## 1. Topology and traffic model

- Sources: `h1 (10.0.0.1)` and `h2 (10.0.0.2)`
- Destinations: `h3 (10.0.0.3)` and `h4 (10.0.0.4)`
- Primary: `s1 → s2 → s4` at 2 Mbps
- Backup: `s1 → s3 → s4` at 10 Mbps
- Four UDP flows: h1→h3, h1→h4, h2→h3, h2→h4
- Each receiver aggregates the two source streams addressed to it.

The topology link order is intentional because the controller uses the resulting OpenFlow port numbers. Do not reorder links in `mininet/topology.py` without updating the port map in `controller/controller.py`.

## 2. Install dependencies

From the project root:

```bash
source .venv/bin/activate
pip install -r requirements.txt
pip install -r dashboard/requirements.txt
```

## 3. Start the demo (four terminals)

First stop old demo instances. In an existing Mininet CLI type `exit`; stop old controller/dashboard processes with Ctrl+C. Then run `sudo mn -c`.

**Terminal 1 — controller** (from the project root):

```bash
sudo env EVENTLET_NO_GREENDNS=yes SDN_CONTROLLER_METRICS="$PWD/results/live_controller.json" "$PWD/.venv/bin/osken-manager" controller/controller.py
```

**Terminal 2 — Mininet** (from the project root):

```bash
sudo mn --custom mininet/topology.py --topo congestion --controller remote,ip=127.0.0.1,port=6653 --switch ovs,protocols=OpenFlow13 --link tc
```

Wait for `mininet>` and check `pingall`. The expected result is `0% dropped (12/12 received)` because there are four hosts.

**Terminal 3 — dashboard** (from the project root, normal user):

```bash
source .venv/bin/activate
streamlit run dashboard/app.py
```

Open `http://localhost:8501` in the Ubuntu browser.

**Inside the Mininet CLI — start receiver on h3:**

```text
h3 python3 -u application/udp_receiver.py --bind 10.0.0.3 --port 5001 --metrics-file results/live_udp_h3.json --expected-senders 2 &
```

**Inside the Mininet CLI — start receiver on h4:**

```text
h4 python3 -u application/udp_receiver.py --bind 10.0.0.4 --port 5002 --metrics-file results/live_udp_h4.json --expected-senders 2 &
```

**Inside the Mininet CLI — start four concurrent UDP flows:**

```text
h1 python3 -u application/udp_sender.py --dest 10.0.0.3 --port 5001 --rate-mbps 1.5 --duration 90 &
h1 python3 -u application/udp_sender.py --dest 10.0.0.4 --port 5002 --rate-mbps 1.5 --duration 90 &
h2 python3 -u application/udp_sender.py --dest 10.0.0.3 --port 5001 --rate-mbps 1.5 --duration 90 &
h2 python3 -u application/udp_sender.py --dest 10.0.0.4 --port 5002 --rate-mbps 1.5 --duration 90 &
```

The aggregate offered load is 6 Mbps toward a 2 Mbps primary path, so it should create pressure on Path A and prompt the controller to install Path B flows when the measured primary utilization crosses the configured 70% threshold. Actual results depend on VM scheduling and Mininet/OVS behavior; do not treat a route switch as guaranteed until it appears in the controller log and dashboard.

The receivers remain alive after the senders finish so the dashboard continues to show their final telemetry. Stop receivers with `h3 pkill -f udp_receiver.py` and `h4 pkill -f udp_receiver.py` from Mininet only if needed, or stop the Mininet network with `exit`.

## 4. Metrics definitions

- **Throughput:** aggregate UDP payload receive rate, summed across h3 and h4, refreshed approximately once per second.
- **Packet loss:** sequence-number based aggregate loss. During transmission it is an estimate from sequence gaps; after each sender's END marker it uses the sender's reported packet count.
- **Latency:** mean one-way sender/receiver monotonic-clock delta. Both endpoints run in the same VM clock domain; it includes queueing and scheduling effects and is not pure propagation delay.
- **Recovery time:** controller-measured interval from congestion detection until OpenFlow flow statistics confirm packets on the backup transit switch. It is event-based and appears after a successful reroute.

Link utilization is supplementary controller telemetry; it is not a replacement for the four performance metrics.

## 5. Stop and reset

Type `exit` in Mininet, press Ctrl+C in controller and Streamlit terminals, then run:

```bash
sudo mn -c
```

If the controller was run with sudo and the dashboard cannot read/write result files, from the project root run:

```bash
sudo chown -R "$USER":"$USER" results
```
