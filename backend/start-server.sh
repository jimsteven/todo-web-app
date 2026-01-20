#!/bin/bash
# Plan A: Always start with --host 0.0.0.0 so all devices can connect

cd "$(dirname "$0")"

# Kill any existing server on port 8787
pkill -f "uvicorn main:app.*8787" 2>/dev/null
sleep 1

# Start server accessible from all devices
echo "Starting Task no Jutsu backend on http://0.0.0.0:8787..."
exec uvicorn main:app --reload --host 0.0.0.0 --port 8787
