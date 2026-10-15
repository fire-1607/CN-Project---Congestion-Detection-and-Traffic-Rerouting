#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

OSKEN_MANAGER="$HOME/congestion-rerouting/.venv/bin/osken-manager"
PYTHON="$HOME/congestion-rerouting/.venv/bin/python"

TRIALS="${TRIALS:-3}"
DURATION="${DURATION:-25}"
RATE="${RATE:-5}"

if [[ ! -x "$OSKEN_MANAGER" || ! -x "$PYTHON" ]]; then
    echo "OS-Ken or Python executable not found in the previous venv."
    exit 1
fi

mkdir -p results/graphs
CSV="$ROOT/results/repeated_runs.csv"

printf 'mode,trial,threshold,packets_sent,packets_received,packets_lost,packet_loss_percent,throughput_mbps,elapsed_seconds,mean_one_way_delay_ms,backup_route_activated\n' > "$CSV"

sudo -v

CONTROLLER_PID=""

cleanup() {
    if [[ -n "$CONTROLLER_PID" ]]; then
        kill "$CONTROLLER_PID" 2>/dev/null || true
        wait "$CONTROLLER_PID" 2>/dev/null || true
        CONTROLLER_PID=""
    fi
}
trap cleanup EXIT INT TERM

for mode in static dynamic; do
    if [[ "$mode" == "static" ]]; then
        THRESHOLD="5.0"
    else
        THRESHOLD="0.70"
    fi

    for trial in $(seq 1 "$TRIALS"); do
        echo
        echo "=========================================="
        echo "Mode: $mode | Trial: $trial/$TRIALS"
        echo "Rate: ${RATE} Mbps | Duration: ${DURATION}s"
        echo "=========================================="

        RECEIVER="$ROOT/results/udp_${mode}_run${trial}_receiver.log"
        SENDER="$ROOT/results/udp_${mode}_run${trial}_sender.log"
        CONTROLLER_LOG="$ROOT/results/controller_${mode}_run${trial}.log"
        MININET_LOG="$ROOT/results/mininet_${mode}_run${trial}.log"
        FLOW_LOG="$ROOT/results/flows_${mode}_run${trial}.log"
        COMMANDS="$(mktemp)"

        sudo mn -c >/dev/null 2>&1

        export EVENTLET_NO_GREENDNS=yes
        export CONGESTION_THRESHOLD="$THRESHOLD"

        "$OSKEN_MANAGER" "$ROOT/controller/controller.py" \
            > "$CONTROLLER_LOG" 2>&1 &
        CONTROLLER_PID=$!

        READY=0
        for attempt in $(seq 1 40); do
            if ! kill -0 "$CONTROLLER_PID" 2>/dev/null; then
                echo "Controller exited. Log:"
                cat "$CONTROLLER_LOG"
                rm -f "$COMMANDS"
                exit 1
            fi

            if ss -ltn 2>/dev/null | grep -q ':6653[[:space:]]'; then
                READY=1
                break
            fi
            sleep 0.5
        done

        if [[ "$READY" != "1" ]]; then
            echo "Controller did not listen on port 6653."
            cat "$CONTROLLER_LOG"
            rm -f "$COMMANDS"
            exit 1
        fi

        cat > /tmp/run_udp_receiver.sh <<EOF
#!/bin/sh
exec python3 -u "$ROOT/application/udp_receiver.py" --bind 10.0.0.2 --port 5001
EOF

        cat > /tmp/run_udp_sender.sh <<EOF
#!/bin/sh
exec python3 "$ROOT/application/udp_sender.py" --dest 10.0.0.2 --port 5001 --rate-mbps "$RATE" --duration "$DURATION"
EOF

        chmod +x /tmp/run_udp_receiver.sh /tmp/run_udp_sender.sh
        rm -f /tmp/udp_receiver.log /tmp/udp_sender.log

        cat > "$COMMANDS" <<EOF
pingall
h2 sh /tmp/run_udp_receiver.sh > /tmp/udp_receiver.log 2>&1 &
sh sleep 1
h1 sh /tmp/run_udp_sender.sh > /tmp/udp_sender.log 2>&1 &
sh sleep $((DURATION + 5))
sh ovs-ofctl -O OpenFlow13 dump-flows s1 > "$FLOW_LOG"
sh ovs-ofctl -O OpenFlow13 dump-flows s3 >> "$FLOW_LOG"
exit
EOF

        if ! sudo mn \
            --custom "$ROOT/mininet/topology.py" \
            --topo congestion \
            --controller=remote,ip=127.0.0.1,port=6653 \
            --switch ovs,protocols=OpenFlow13 \
            --link=tc --arp \
            < "$COMMANDS" > "$MININET_LOG" 2>&1; then
            echo "Mininet failed. Log:"
            cat "$MININET_LOG"
            rm -f "$COMMANDS"
            exit 1
        fi

        rm -f "$COMMANDS"

        cp /tmp/udp_receiver.log "$RECEIVER" 2>/dev/null || true
        cp /tmp/udp_sender.log "$SENDER" 2>/dev/null || true

        cleanup

        if ! grep -q '"packets_received"' "$RECEIVER"; then
            echo "Receiver results missing. Receiver log:"
            cat "$RECEIVER" 2>/dev/null || true
            echo "Mininet log:"
            cat "$MININET_LOG"
            exit 1
        fi

        if grep -q 'ROUTE CHANGE: BACKUP via s3' "$CONTROLLER_LOG"; then
            BACKUP=true
        else
            BACKUP=false
        fi

        "$PYTHON" - "$RECEIVER" "$mode" "$trial" \
            "$THRESHOLD" "$BACKUP" "$CSV" <<'PY'
import csv
import json
import sys
from pathlib import Path

receiver, mode, trial, threshold, backup, csv_path = sys.argv[1:]
text = Path(receiver).read_text()
start = text.find("{")
if start < 0:
    raise SystemExit(f"No JSON measurements found in {receiver}")

result, _ = json.JSONDecoder().raw_decode(text[start:])

row = {
    "mode": mode,
    "trial": int(trial),
    "threshold": float(threshold),
    "packets_sent": result.get("packets_sent"),
    "packets_received": result.get("packets_received"),
    "packets_lost": result.get("packets_lost"),
    "packet_loss_percent": result.get("packet_loss_percent"),
    "throughput_mbps": result.get("throughput_mbps"),
    "elapsed_seconds": result.get("elapsed_seconds"),
    "mean_one_way_delay_ms": result.get("mean_one_way_delay_ms"),
    "backup_route_activated": backup.lower() == "true",
}

with open(csv_path, "a", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=row.keys())
    writer.writerow(row)

print(json.dumps(row, indent=2))
PY

        echo "Controller log: $CONTROLLER_LOG"
        echo "Mininet log:    $MININET_LOG"
        echo "Flow tables:    $FLOW_LOG"
    done
done

echo
echo "All requested trials completed."
echo "Combined measurements: $CSV"
