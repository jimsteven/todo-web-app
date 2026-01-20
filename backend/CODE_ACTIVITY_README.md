# Code Activity Tracker

Tracks coding time based on terminal activity for the "Code" timer in Task no Jutsu.

## What Counts as "Active"

| Activity | Tracked? |
|----------|----------|
| Running shell commands (`git`, `npm`, etc.) | ✅ Yes |
| Amp executing commands | ✅ Yes |
| Chatting with Amp (Amp process active) | ✅ Yes |
| Terminal open but idle | ❌ No (stops after 60s) |
| Sleeping with terminal/Amp open | ❌ No |

**Idle threshold**: Timer runs for 60s after last activity, then pauses.

## Setup

### 1. Start the Activity Server

```bash
cd ~/Projects/todo-web-app/backend
python3 code_activity_server.py
```

Or use the startup script:
```bash
./start_code_activity.sh
```

### 2. Add Shell Hook to ~/.zshrc

Add this line to your `~/.zshrc`:

```bash
source ~/Projects/todo-web-app/backend/code_activity_shell_hook.sh
```

Then reload:
```bash
source ~/.zshrc
```

### 3. (Optional) Start Amp Activity Hook

If you want Amp usage to count as coding time, run in a separate terminal:

```bash
python3 ~/Projects/todo-web-app/backend/amp_activity_hook.py &
```

## Components

- **code_activity_server.py** - WebSocket server that receives heartbeats and broadcasts to the web app
- **code_activity_shell_hook.sh** - Shell hook for zsh/bash that sends heartbeats on command execution  
- **amp_activity_hook.py** - Monitors Amp CPU activity and sends heartbeats

## Testing

```bash
# Start server
python3 code_activity_server.py &

# Check status
curl http://127.0.0.1:8765/status

# Send manual heartbeat
curl -X POST http://127.0.0.1:8765/heartbeat

# Check status again (should show isActive: true)
curl http://127.0.0.1:8765/status
```

## Resetting the Timer

Click on the "Code" timer in the web app to reset it to 0.
