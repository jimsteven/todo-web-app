#!/bin/bash
# Start Code Activity Server

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

echo "Starting Code Activity Server..."
python3 code_activity_server.py
