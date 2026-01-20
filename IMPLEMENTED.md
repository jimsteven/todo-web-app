# Task no Jutsu - Implementation Status

## Overview
Web-based application replicating the terminal-based `notification_logger.py` functionality.

**Source**: `task-no-jutsu.html`  
**Python counterpart**: `~/.config/notification_logger/notification_logger.py`  
**Database**: `~/.config/notification_logger/notifications.db` (SQLite)

---

## Implemented Features

### State Management
- Comprehensive JavaScript state system mirroring Python app's global state
- Reactive updates with `renderAll()` consolidation

### Layout (3-Pane Conceptual)
- **Top**: Todolist with tabs (TODOS, CALENDAR, GRANOLA)
- **Middle**: World clock (UTC, MNL, PT, JST)
- **Bottom**: Notifications/Emails

### Todo Focus Mode
| Key | Action |
|-----|--------|
| `j/k` or `↑/↓` | Navigate items |
| `p` | Play/pause timer |
| `P` | Set custom timer duration |
| `s` | Cycle status (pending → in_progress → blocked → done) |
| `< / >` or `, / .` | Reorder items |
| `d` | Delete selected item |
| `g` | Generate action item (AI) |
| `h` | Toggle hide done items |
| `a` | Add new task |
| `Esc` | Exit focus mode |

### Inbox Section
| Feature | Description |
|---------|-------------|
| `[NEW]` badge | Green indicator for unread items |
| `★` star | Yellow star toggle (persists) |
| `✓T` marker | Taskified indicator |
| `j/k` | Navigation |
| `Space` | Multi-select toggle |
| `8` | Toggle star |
| `T` | Taskify (create todo from notification) |
| `r` | Mark as read |
| `v` | Toggle view (unified ↔ sectioned) |
| `Z` | Force re-sort |

### Taskify Feature
- Creates todos from notifications
- Preserves Slack metadata (channel, user, timestamp)
- Starred items get high priority
- Visual indicator `✓T` shows taskified status

### Sorting Logic
Priority order: **starred → taskified → new → read → by time**

### Additional Features
- System stats display (CPU, MEM, DISK, BAT)
- Multi-timezone world clock
- Pinned timer for active task
- Collapsible panels
- Help overlay (`?` key)

---

## Backend API (Implemented)

### FastAPI Backend
- **Location**: `backend/` directory
- **Start**: `cd backend && uvicorn main:app --reload --port 8787`
- **Database**: `~/.config/notification_logger/notifications.db` (SQLite)
- **Todos**: `~/.todos_data.json`

### REST Endpoints
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/notifications` | GET | List notifications |
| `/api/notifications/{rec_id}` | GET/PATCH | Get/update notification |
| `/api/notifications/{rec_id}/taskify` | POST | Create todo from notification |
| `/api/emails/state` | GET | Get email states |
| `/api/emails/{msg_id}` | PATCH | Update email state |
| `/api/todos` | GET/POST | List/create todos |
| `/api/todos/{id}` | GET/PATCH/DELETE | CRUD todo |
| `/api/todos/{id}/timer/start` | POST | Start timer |
| `/api/todos/{id}/timer/stop` | POST | Stop timer |
| `/api/taskified` | GET | Get taskified items |
| `/api/timezones` | GET/POST | Manage timezones |
| `/api/health` | GET | Health check |

### WebSocket
- **Endpoint**: `ws://localhost:8787/ws`
- **Events**: `notification.updated`, `todo.created`, `todo.updated`, etc.
- Auto-reconnect with exponential backoff

### Frontend Integration
- `api` object with methods for all endpoints
- `syncAll()` loads all data from backend
- WebSocket handler updates UI in real-time
- Graceful fallback to local state if backend offline

---

## Planned: Goal Hierarchy System

See [HIERARCHY_DESIGN.md](./HIERARCHY_DESIGN.md) for full design spec.

### Goals Section (Approach C + Scorecards)

| Feature | Status | Description |
|---------|--------|-------------|
| Goals data model | ⬜ | `goals[]` array with id, title, status, collapsed |
| Projects data model | ⬜ | `projects[]` with goalId, title, status |
| Task extensions | ⬜ | Add `goalId`, `projectId`, `focusDate` to todos |
| Collapsible groups | ⬜ | Expand/collapse goals and projects |
| Quick add goal | ⬜ | Input at top of Goals section |
| Inline add buttons | ⬜ | +Proj, +Task buttons on hover |
| Editable titles | ⬜ | Click to edit goal/project/task names inline |
| Today's Focus | ⬜ | `focusDate` field + swimlane + 🎯 toggle |
| Goal scorecards | ⬜ | Progress bars + momentum + next action |
| Persistence | ⬜ | Save goals/projects to localStorage/backend |

### Interactive Prototype
- **Location**: [mockup.html](./mockup.html)
- **Status**: ✅ Functional prototype with all interactions

---

## Not Yet Implemented

### Email Integration
- Mail.app AppleScript integration (macOS only)
- Reply detection logic
- Thread tracking

### Notification Polling
- macOS Notification Center integration (requires backend)
- Real-time updates via WebSocket

### Data Sync
- Todo persistence (currently uses localStorage mock)
- Star/read state sync with database
- Taskified tracking sync

---

## Architecture Notes

### Python App Data Flow
```
macOS Notification Center → AppleScript → SQLite → Terminal UI
Mail.app → AppleScript → SQLite → Terminal UI
```

### Web App Target Architecture
```
macOS Notification Center ─┐
                           ├→ Python Backend → REST API → Web App
Mail.app ─────────────────┘
SQLite ←──────────────────────────────┘
```

### Database Schema (from notification_logger.py)
- `notifications` table: stores notification data with `rec_id`, app, title, body, timestamp
- Starred/opened state tracked in sets, persisted to SQLite
- Email state tracked separately

---

## Files

| File | Purpose |
|------|---------|
| `task-no-jutsu.html` | Main web application |
| `IMPLEMENTED.md` | This document |
| `mockup*.html` | Earlier design iterations |
