#!/bin/bash

set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

VENV="$ROOT/.venv"
PYTHON="/usr/bin/python3"
OSKEN="$VENV/bin/osken-manager"
STREAMLIT="$VENV/bin/streamlit"

PID_DIR="$ROOT/.run"
mkdir -p "$PID_DIR" "$ROOT/results"

# Check for an existing session
if [ -f "$PID_DIR/mininet.pid" ] && sudo kill -0 "$(cat "$PID_DIR/mininet.pid")" 2>/dev/null; then
    echo "SDN system appears to be running. Run ./stop_sdn.sh first."
    exit 1
fi

echo "======================================"
echo "       SDN PROJECT DEMONSTRATION"
echo "======================================"
echo "1. Normal traffic (0.2 Mbps per flow)"
echo "2. High traffic (1.5 Mbps per flow)"
echo

read -r -p "Choose traffic mode (1 or 2): " choice

case "$choice" in
    1) RATE=0.2 ;;
    2) RATE=1.5 ;;
    *) echo "Invalid choice."; exit 1 ;;
esac

echo
echo "Starting OS-Ken controller..."

SDN_CONTROLLER_METRICS="$ROOT/results/live_controller.json" \
"$OSKEN" --ofp-tcp-listen-port 6653 \
"$ROOT/controller/controller.py" \
> "$ROOT/results/controller_demo.log" 2>&1 &

echo $! > "$PID_DIR/controller.pid"

sleep 3

echo "Starting Streamlit dashboard..."

"$STREAMLIT" run "$ROOT/dashboard/app.py" \
--server.port 8501 \
--server.headless true \
> "$ROOT/results/dashboard_demo.log" 2>&1 &

echo $! > "$PID_DIR/dashboard.pid"

echo "Starting Mininet and UDP traffic..."

sudo bash -c '
    echo $$ > "'"$PID_DIR"'/mininet.pid"
    exec "'"$PYTHON"'" "'"$ROOT"'/sdn_demo.py" \
    --rate "'"$RATE"'" --duration 300
' > "$ROOT/results/mininet_demo.log" 2>&1 &

echo
echo "Waiting for Mininet to start..."
sleep 10

echo
echo "======================================"
echo "       SDN DEMO STARTED"
echo "======================================"
echo "Traffic rate: $RATE Mbps per flow"
echo "Dashboard: http://localhost:8501"
echo
echo "To stop everything, run: ./stop_sdn.sh"

if command -v xdg-open >/dev/null 2>&1; then
    xdg-open http://localhost:8501 >/dev/null 2>&1 &
fi
