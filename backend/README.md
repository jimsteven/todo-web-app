# Task no Jutsu Backend

FastAPI backend that connects the web app to the same database used by `notification_logger.py`.

## Quick Start

```bash
cd backend

# Create virtual environment (optional but recommended)
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run the server (accessible from all devices)
./start-server.sh
# Or manually:
uvicorn main:app --reload --host 0.0.0.0 --port 8787
```

The API will be available at `http://jims-macbook-air.local:8787` from any device on your network.

## Auto-Start on Boot (Plan B)

```bash
# Load the launchd service
launchctl load ~/Library/LaunchAgents/com.tasknojutsu.backend.plist

# Check status
launchctl list | grep tasknojutsu

# Unload if needed
launchctl unload ~/Library/LaunchAgents/com.tasknojutsu.backend.plist
```

## Health Check (Plan C)

Add to crontab for automatic recovery:
```bash
# Run every 5 minutes
*/5 * * * * /Users/task_tamer/Projects/todo-web-app/backend/health-check.sh >> /tmp/tasknojutsu-health.log 2>&1
```

## API Documentation

Once running, visit:
- **Swagger UI**: http://localhost:8787/docs
- **ReDoc**: http://localhost:8787/redoc

## Endpoints

### Notifications
- `GET /api/notifications` - List notifications
- `GET /api/notifications/{rec_id}` - Get notification
- `PATCH /api/notifications/{rec_id}` - Update state (star, read, trash)
- `POST /api/notifications/bulk` - Bulk actions
- `POST /api/notifications/{rec_id}/taskify` - Create todo from notification

### Emails
- `GET /api/emails/state` - Get email states (starred, opened)
- `PATCH /api/emails/{msg_id}` - Update email state
- `POST /api/emails/{msg_id}/dismiss-reply` - Dismiss "needs reply" indicator
- `POST /api/emails/{msg_id}/taskify` - Create todo from email

### Todos
- `GET /api/todos` - List todos
- `GET /api/todos/{todo_id}` - Get todo
- `POST /api/todos` - Create todo
- `PATCH /api/todos/{todo_id}` - Update todo
- `DELETE /api/todos/{todo_id}` - Delete todo
- `POST /api/todos/{todo_id}/timer/start` - Start timer
- `POST /api/todos/{todo_id}/timer/stop` - Stop timer

### Taskified Tracking
- `GET /api/taskified` - Get items linked to todos

### Timezones
- `GET /api/timezones` - List custom timezones
- `POST /api/timezones` - Add timezone
- `DELETE /api/timezones/{label}` - Remove timezone

### Muted Items
- `GET /api/muted` - List muted apps/keywords
- `POST /api/muted/apps/{app}` - Mute app
- `DELETE /api/muted/apps/{app}` - Unmute app

### WebSocket
- `WS /ws` - Real-time updates

## Data Sources

- **SQLite Database**: `~/.config/notification_logger/notifications.db`
- **Todos JSON**: `~/.todos_data.json`

Both are shared with `notification_logger.py`, allowing simultaneous use of terminal and web apps.

## WebSocket Events

Connect to `/ws` to receive real-time updates:

```javascript
const ws = new WebSocket('ws://localhost:8787/ws');

ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    console.log(data.type, data.data);
};

// Events:
// - notification.updated
// - notification.taskified
// - email.updated
// - email.taskified
// - todo.created
// - todo.updated
// - todo.deleted
// - todo.timer_started
// - todo.timer_stopped
```
