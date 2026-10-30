#!/bin/bash

ROOT="$(cd "$(dirname "$0")" && pwd)"
PID_DIR="$ROOT/.run"

echo "Stopping SDN demonstration..."

# Stop Mininet runner
if [ -f "$PID_DIR/mininet.pid" ]; then
    sudo kill "$(cat "$PID_DIR/mininet.pid")" 2>/dev/null || true
    rm -f "$PID_DIR/mininet.pid"
fi

# Stop controller
if [ -f "$PID_DIR/controller.pid" ]; then
    kill "$(cat "$PID_DIR/controller.pid")" 2>/dev/null || true
    rm -f "$PID_DIR/controller.pid"
fi

# Stop dashboard
if [ -f "$PID_DIR/dashboard.pid" ]; then
    kill "$(cat "$PID_DIR/dashboard.pid")" 2>/dev/null || true
    rm -f "$PID_DIR/dashboard.pid"
fi

# Clean up Mininet and OVS state
sudo mn -c

echo "SDN demonstration stopped."
