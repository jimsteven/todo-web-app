# Task no Jutsu 🥷

A Naruto-themed productivity dashboard with notifications hub, todo management, and time tracking.

## Features

- **Notifications Hub**: Real-time notifications from macOS Notification Center
- **Todo Management**: Create, edit, prioritize, and track tasks
- **Time Tracking**: Built-in timer for tracking work sessions
- **Star → Todo**: Starring a notification automatically creates a high-priority todo
- **Multi-device Access**: Access from your phone on the same WiFi

## Quick Start

### Launch the App

**Option 1: Raycast/Spotlight**
- Search "Task no Jutsu" and press Enter
- The backend starts automatically

**Option 2: Terminal**
```bash
TasknoJutsu
# or
tasknojutsu
```

**Option 3: Direct script**
```bash
~/scripts/task-no-jutsu.sh
```

### Access from Phone

1. Make sure your phone is on the same WiFi as your Mac
2. Open: **http://Jims-MacBook-Air.local:8787/**
3. Bookmark this URL for quick access

## Architecture

```
Projects/todo-web-app/
├── task-no-jutsu.html      # Single-file frontend (HTML/CSS/JS)
├── backend/
│   ├── main.py             # FastAPI backend server
│   ├── db.py               # SQLite database helpers
│   ├── models.py           # Pydantic models
│   └── notification_poller.py  # Polls macOS Notification Center
├── manifest.webmanifest    # PWA manifest
├── sw.js                   # Service worker for PWA
├── icon-192.png            # App icon (192x192)
└── icon-512.png            # App icon (512x512)
```

## Backend

The FastAPI backend runs on port 8787 and provides:

- **REST API** for notifications, todos, emails, timezones
- **WebSocket** for real-time updates
- **Notification Poller** that reads macOS Notification Center every 0.5s

### Start Backend Manually

```bash
cd ~/Projects/todo-web-app/backend
uvicorn main:app --host 0.0.0.0 --port 8787
```

### API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /api/notifications` | List notifications |
| `PATCH /api/notifications/{id}` | Update notification (star, read, trash) |
| `POST /api/notifications/{id}/taskify` | Create todo from notification |
| `GET /api/todos` | List todos |
| `POST /api/todos` | Create todo |
| `PATCH /api/todos/{id}` | Update todo |
| `GET /api/health` | Health check + poller status |
| `WS /ws` | WebSocket for real-time events |

## Keyboard Shortcuts

### Notifications

| Key | Action |
|-----|--------|
| `j` / `↓` | Next notification |
| `k` / `↑` | Previous notification |
| `8` | Toggle star (creates todo if starring) |
| `T` | Taskify selected notification |
| `r` | Mark as read |
| `#` | Trash notification |
| `x` | Toggle multi-select |

### Todos

| Key | Action |
|-----|--------|
| `n` | New todo |
| `Enter` | Edit selected todo |
| `Space` | Toggle timer |
| `1-3` | Set priority (1=high, 2=medium, 3=low) |

## Requirements

- macOS (for Notification Center access)
- Python 3.10+
- Full Disk Access granted to Python/Terminal (for reading notification database)

### Python Dependencies

```bash
pip install fastapi uvicorn pydantic
```

## Files & Data

| Path | Description |
|------|-------------|
| `~/.todos_data.json` | Todo items |
| `~/.config/notification_logger/notifications.db` | Notifications SQLite database |
| `/tmp/tasknojutsu.log` | Backend logs |

## Troubleshooting

### Backend won't start
```bash
# Check if port is in use
lsof -i:8787

# Kill existing process
lsof -ti:8787 | xargs kill -9
```

### Notifications not appearing
1. Ensure Full Disk Access is granted to Terminal/Python
2. Check backend logs: `tail -f /tmp/tasknojutsu.log`
3. Verify poller status: `curl http://localhost:8787/api/health`

### Brand-mark indicator
- **Green glow**: Backend connected
- **Red pulsing**: Backend disconnected

## Development

### Run with hot-reload
```bash
cd ~/Projects/todo-web-app/backend
uvicorn main:app --reload --host 0.0.0.0 --port 8787
```

### Frontend
The frontend is a single HTML file with embedded CSS and JavaScript. Just edit `task-no-jutsu.html` and refresh the browser.

## License

MIT
