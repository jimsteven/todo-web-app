#!/bin/bash
# Plan C: Health check - restart server if not responding

URL="http://localhost:8787/api/todos"
TIMEOUT=5

if ! curl -sf --max-time $TIMEOUT "$URL" > /dev/null 2>&1; then
    echo "$(date): Server not responding, restarting..."
    pkill -f "uvicorn main:app.*8787" 2>/dev/null
    sleep 2
    cd /Users/task_tamer/Projects/todo-web-app/backend
    nohup /Users/task_tamer/.pyenv/versions/3.11.10/bin/python3.11 -m uvicorn main:app --host 0.0.0.0 --port 8787 > /tmp/tasknojutsu-backend.log 2>&1 &
    echo "$(date): Server restarted with PID $!"
else
    echo "$(date): Server healthy"
fi
