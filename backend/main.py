"""
Task no Jutsu Backend API

FastAPI backend that connects the web app to the same SQLite database
used by notification_logger.py, plus the todos JSON file.

Run with: uvicorn main:app --reload --port 8787
"""

import asyncio
import json
import time
import uuid
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional, Any

from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import sqlite3

from db import get_db, get_conn, load_todos, save_todos, load_goals, save_goals, DB_PATH, TODOS_PATH, GOALS_PATH
from models import (
    NotificationRead, NotificationUpdate, BulkAction, BulkNotificationUpdate,
    EmailState, EmailStateUpdate,
    TodoRead, TodoCreate, TodoUpdate, TaskifyRequest,
    TimezoneConfig, UNSET,
)
from notification_poller import (
    notification_poll_loop, get_poller_status, stop_poller
)
from email_poller import (
    email_poll_loop, get_poller_status as get_email_poller_status,
    init_email_tables
)

app = FastAPI(title="Task no Jutsu API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

connected_clients: set[WebSocket] = set()
last_db_check = {"notifications": 0, "todos": 0}

# File watcher state
last_todos_hash = ""
last_db_mtime = 0
file_watcher_running = False

# Notification poller state
notification_poller_task = None
email_poller_task = None


@app.on_event("startup")
async def startup_event():
    """Start background tasks on server startup."""
    global notification_poller_task, email_poller_task
    print("[Startup] Starting notification poller...")
    notification_poller_task = asyncio.create_task(notification_poll_loop(broadcast, poll_interval=0.5))
    print("[Startup] Starting email poller...")
    init_email_tables()
    email_poller_task = asyncio.create_task(email_poll_loop(broadcast, poll_interval=30.0))


@app.on_event("shutdown")
async def shutdown_event():
    """Clean up on server shutdown."""
    global notification_poller_task, email_poller_task
    print("[Shutdown] Stopping pollers...")
    stop_poller()
    if notification_poller_task:
        notification_poller_task.cancel()
        try:
            await notification_poller_task
        except asyncio.CancelledError:
            pass
    if email_poller_task:
        email_poller_task.cancel()
        try:
            await email_poller_task
        except asyncio.CancelledError:
            pass


async def broadcast(event_type: str, data: dict):
    """Broadcast an event to all connected WebSocket clients."""
    message = json.dumps({"type": event_type, "data": data, "timestamp": time.time()})
    disconnected = set()
    for ws in connected_clients:
        try:
            await ws.send_text(message)
        except Exception:
            disconnected.add(ws)
    connected_clients.difference_update(disconnected)


def get_file_hash(path: Path) -> str:
    """Get MD5 hash of file contents."""
    if not path.exists():
        return ""
    try:
        return hashlib.md5(path.read_bytes()).hexdigest()
    except Exception:
        return ""


async def file_watcher():
    """Watch todos JSON and notifications DB for external changes."""
    global last_todos_hash, last_db_mtime, file_watcher_running
    
    if file_watcher_running:
        return
    file_watcher_running = True
    
    # Initialize hashes
    last_todos_hash = get_file_hash(TODOS_PATH)
    last_db_mtime = DB_PATH.stat().st_mtime if DB_PATH.exists() else 0
    
    while file_watcher_running and connected_clients:
        try:
            await asyncio.sleep(1)  # Check every second
            
            # Check todos file
            current_todos_hash = get_file_hash(TODOS_PATH)
            if current_todos_hash != last_todos_hash:
                last_todos_hash = current_todos_hash
                await broadcast("todos.changed", {"source": "external"})
            
            # Check notifications DB
            if DB_PATH.exists():
                current_db_mtime = DB_PATH.stat().st_mtime
                if current_db_mtime != last_db_mtime:
                    last_db_mtime = current_db_mtime
                    await broadcast("notifications.changed", {"source": "external"})
        except Exception as e:
            print(f"File watcher error: {e}")
            await asyncio.sleep(5)
    
    file_watcher_running = False


# ==================== NOTIFICATIONS ====================

@app.get("/api/notifications")
def list_notifications(
    app_filter: Optional[str] = Query(None, alias="app"),
    unread: Optional[bool] = None,
    starred: Optional[bool] = None,
    trashed: bool = False,
    limit: int = 100,
    offset: int = 0,
    conn: sqlite3.Connection = Depends(get_db),
):
    """List notifications with optional filters."""
    cursor = conn.cursor()
    
    starred_ids = {row[0] for row in cursor.execute("SELECT rec_id FROM starred_notifications").fetchall()}
    opened_ids = {row[0] for row in cursor.execute("SELECT rec_id FROM opened_notifications").fetchall()}
    
    query = "SELECT * FROM notifications WHERE 1=1"
    params = []
    
    if trashed:
        query += " AND trashed_at IS NOT NULL"
    else:
        query += " AND (trashed_at IS NULL OR trashed_at = '')"
    
    if app_filter:
        query += " AND app = ?"
        params.append(app_filter)
    
    query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    
    rows = cursor.execute(query, params).fetchall()
    
    results = []
    for row in rows:
        rec_id = row["rec_id"]
        is_starred = rec_id in starred_ids
        is_opened = rec_id in opened_ids
        
        if starred is not None and is_starred != starred:
            continue
        if unread is not None and is_opened == unread:
            continue
        
        results.append({
            "id": row["id"],
            "rec_id": rec_id,
            "timestamp": row["timestamp"],
            "app": row["app"],
            "title": row["title"],
            "body": row["body"],
            "created_at": row["created_at"],
            "trashed_at": row["trashed_at"],
            "is_starred": is_starred,
            "is_opened": is_opened,
            "is_trashed": bool(row["trashed_at"]),
        })
    
    return {"items": results, "total": len(results)}


@app.get("/api/notifications/{rec_id}")
def get_notification(rec_id: int, conn: sqlite3.Connection = Depends(get_db)):
    """Get a single notification by rec_id."""
    cursor = conn.cursor()
    row = cursor.execute("SELECT * FROM notifications WHERE rec_id = ?", (rec_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Notification not found")
    
    is_starred = cursor.execute(
        "SELECT 1 FROM starred_notifications WHERE rec_id = ?", (rec_id,)
    ).fetchone() is not None
    
    is_opened = cursor.execute(
        "SELECT 1 FROM opened_notifications WHERE rec_id = ?", (rec_id,)
    ).fetchone() is not None
    
    return {
        "id": row["id"],
        "rec_id": row["rec_id"],
        "timestamp": row["timestamp"],
        "app": row["app"],
        "title": row["title"],
        "body": row["body"],
        "created_at": row["created_at"],
        "trashed_at": row["trashed_at"],
        "is_starred": is_starred,
        "is_opened": is_opened,
        "is_trashed": bool(row["trashed_at"]),
    }


@app.patch("/api/notifications/{rec_id}")
async def update_notification(
    rec_id: int,
    update: NotificationUpdate,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Update notification state (star, read, trash)."""
    cursor = conn.cursor()
    
    row = cursor.execute("SELECT * FROM notifications WHERE rec_id = ?", (rec_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Notification not found")
    
    if update.is_starred is not None:
        if update.is_starred:
            cursor.execute(
                "INSERT OR REPLACE INTO starred_notifications (rec_id, starred_at) VALUES (?, ?)",
                (rec_id, datetime.now().isoformat())
            )
        else:
            cursor.execute("DELETE FROM starred_notifications WHERE rec_id = ?", (rec_id,))
    
    if update.is_opened is not None:
        if update.is_opened:
            cursor.execute(
                "INSERT OR REPLACE INTO opened_notifications (rec_id, opened_at) VALUES (?, ?)",
                (rec_id, datetime.now().isoformat())
            )
        else:
            cursor.execute("DELETE FROM opened_notifications WHERE rec_id = ?", (rec_id,))
    
    if update.is_trashed is not None:
        if update.is_trashed:
            cursor.execute(
                "UPDATE notifications SET trashed_at = ? WHERE rec_id = ?",
                (datetime.now().isoformat(), rec_id)
            )
        else:
            cursor.execute("UPDATE notifications SET trashed_at = NULL WHERE rec_id = ?", (rec_id,))
    
    conn.commit()
    
    result = get_notification(rec_id, conn)
    await broadcast("notification.updated", result)
    return result


@app.post("/api/notifications/bulk")
async def bulk_notification_action(
    action: BulkAction,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Perform bulk action on multiple notifications."""
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    
    for rec_id in action.ids:
        if action.action == "mark_read":
            cursor.execute(
                "INSERT OR REPLACE INTO opened_notifications (rec_id, opened_at) VALUES (?, ?)",
                (rec_id, now)
            )
        elif action.action == "star":
            cursor.execute(
                "INSERT OR REPLACE INTO starred_notifications (rec_id, starred_at) VALUES (?, ?)",
                (rec_id, now)
            )
        elif action.action == "unstar":
            cursor.execute("DELETE FROM starred_notifications WHERE rec_id = ?", (rec_id,))
        elif action.action == "trash":
            cursor.execute("UPDATE notifications SET trashed_at = ? WHERE rec_id = ?", (now, rec_id))
    
    conn.commit()
    await broadcast("notifications.bulk_updated", {"ids": action.ids, "action": action.action})
    return {"success": True, "count": len(action.ids)}


@app.post("/api/notifications/bulk-update")
async def bulk_notification_update(
    bulk: BulkNotificationUpdate,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Bulk update multiple notifications with the same state changes."""
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    update = bulk.set
    
    for rec_id in bulk.rec_ids:
        if update.is_starred is not None:
            if update.is_starred:
                cursor.execute(
                    "INSERT OR REPLACE INTO starred_notifications (rec_id, starred_at) VALUES (?, ?)",
                    (rec_id, now)
                )
            else:
                cursor.execute("DELETE FROM starred_notifications WHERE rec_id = ?", (rec_id,))
        
        if update.is_opened is not None:
            if update.is_opened:
                cursor.execute(
                    "INSERT OR REPLACE INTO opened_notifications (rec_id, opened_at) VALUES (?, ?)",
                    (rec_id, now)
                )
            else:
                cursor.execute("DELETE FROM opened_notifications WHERE rec_id = ?", (rec_id,))
        
        if update.is_trashed is not None:
            if update.is_trashed:
                cursor.execute(
                    "UPDATE notifications SET trashed_at = ? WHERE rec_id = ?",
                    (now, rec_id)
                )
            else:
                cursor.execute("UPDATE notifications SET trashed_at = NULL WHERE rec_id = ?", (rec_id,))
    
    conn.commit()
    await broadcast("notifications.bulk_updated", {"rec_ids": bulk.rec_ids})
    return {"success": True, "count": len(bulk.rec_ids)}


@app.post("/api/notifications/{rec_id}/taskify")
async def taskify_notification(
    rec_id: int,
    request: TaskifyRequest,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Create a todo from a notification."""
    cursor = conn.cursor()
    row = cursor.execute("SELECT * FROM notifications WHERE rec_id = ?", (rec_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Notification not found")
    
    todos = load_todos()
    
    todo_id = datetime.now().strftime("%Y%m%d%H%M%S") + str(int(time.time() * 1000) % 1000000)
    
    # Detect source type from notification app
    app_name = (row["app"] or "").lower()
    if "slack" in app_name:
        source = "slack"
    elif "mail" in app_name or "gmail" in app_name or "outlook" in app_name:
        source = "email"
    elif "calendar" in app_name:
        source = "calendar"
    else:
        source = "notification"
    
    # Get deep link URL if available (for Slack, etc.)
    durl = row["durl"] if "durl" in row.keys() else ""
    
    # For Slack: construct a search URL as fallback if no deep link
    slack_link = ""
    if source == "slack":
        if durl:
            slack_link = durl
        else:
            # Extract sender from body (format: "sender: message")
            body = row["body"] or ""
            channel = row["title"] or ""
            sender = ""
            if ": " in body:
                sender = body.split(": ", 1)[0]
            # Build search query: "in:#channel from:@sender"
            search_parts = []
            if channel:
                search_parts.append(f"in:#{channel}")
            if sender:
                search_parts.append(f"from:@{sender}")
            if search_parts:
                import urllib.parse
                query = urllib.parse.quote(" ".join(search_parts))
                slack_link = f"slack://search?query={query}"
    
    new_todo = {
        "id": todo_id,
        "title": request.title,
        "status": "pending",
        "date": datetime.now().strftime("%b %d, %Y %I:%M %p"),
        "dateISO": datetime.now().strftime("%Y-%m-%d"),
        "timeISO": datetime.now().strftime("%H:%M"),
        "source": source,
        "notification_rec_id": rec_id,
        "notification_app": row["app"],
        "notification_title": row["title"],
        "notification_body": row["body"] or "",
        "slackLink": slack_link,
        "notes": "",
        "priority": request.priority,
        "timer": {"isRunning": False, "totalDuration": 0},
        "time_log": [],
        "labels": [],
    }
    
    todos.insert(0, new_todo)
    save_todos(todos)
    
    await broadcast("todo.created", new_todo)
    await broadcast("notification.taskified", {"rec_id": rec_id, "todo_id": todo_id})
    
    return {"success": True, "todo": new_todo}


# ==================== EMAILS ====================

@app.get("/api/emails")
def list_emails(
    section: Optional[str] = None,
    needs_reply: Optional[bool] = None,
    limit: int = 200,
    offset: int = 0,
    dedupe: bool = True,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Get emails from Mail.app with state overlays.
    
    Args:
        dedupe: If True (default), only return the most recent email from each thread
                (grouped by normalized_subject).
    """
    cursor = conn.cursor()
    
    # Build base conditions
    conditions = ["1=1"]
    params = []
    
    if section:
        conditions.append("section = ?")
        params.append(section)
    
    if needs_reply is not None:
        conditions.append("needs_reply = ?")
        params.append(1 if needs_reply else 0)
    
    where_clause = " AND ".join(conditions)
    
    if dedupe:
        # Use window function to get only the most recent email per thread
        query = f"""
            SELECT * FROM (
                SELECT *, 
                       ROW_NUMBER() OVER (
                           PARTITION BY normalized_subject 
                           ORDER BY date_received DESC
                       ) as rn
                FROM emails
                WHERE {where_clause}
            ) WHERE rn = 1
            ORDER BY date_received DESC
            LIMIT ? OFFSET ?
        """
    else:
        query = f"SELECT * FROM emails WHERE {where_clause} ORDER BY date_received DESC LIMIT ? OFFSET ?"
    
    params.extend([limit, offset])
    
    try:
        rows = cursor.execute(query, params).fetchall()
    except sqlite3.OperationalError:
        # Table might not exist yet
        return {"items": [], "total": 0}
    
    # Get state overlays
    starred = {row[0] for row in cursor.execute("SELECT msg_id FROM starred_emails").fetchall()}
    opened = {row[0] for row in cursor.execute("SELECT msg_id FROM opened_emails").fetchall()}
    
    items = []
    for row in rows:
        email = dict(row)
        # Remove the rn column if present (from deduplication query)
        email.pop("rn", None)
        email["is_starred"] = email["msg_id"] in starred
        email["is_opened"] = email["msg_id"] in opened
        email["is_new"] = email["msg_id"] not in opened
        items.append(email)
    
    # Get total count (of unique threads if dedupe)
    if dedupe:
        count_query = f"SELECT COUNT(DISTINCT normalized_subject) FROM emails WHERE {where_clause}"
    else:
        count_query = f"SELECT COUNT(*) FROM emails WHERE {where_clause}"
    count_params = []
    if section:
        count_params.append(section)
    if needs_reply is not None:
        count_params.append(1 if needs_reply else 0)
    
    total = cursor.execute(count_query, count_params).fetchone()[0]
    
    return {"items": items, "total": total}


@app.get("/api/emails/state")
def list_email_states(conn: sqlite3.Connection = Depends(get_db)):
    """Get state for all tracked emails."""
    cursor = conn.cursor()
    
    starred = {row[0] for row in cursor.execute("SELECT msg_id FROM starred_emails").fetchall()}
    opened = {row[0] for row in cursor.execute("SELECT msg_id FROM opened_emails").fetchall()}
    dismissed = {row[0] for row in cursor.execute("SELECT normalized_subject FROM dismissed_reply_threads").fetchall()}
    
    all_ids = starred | opened
    
    return {
        "items": [
            {
                "msg_id": msg_id,
                "is_starred": msg_id in starred,
                "is_opened": msg_id in opened,
            }
            for msg_id in all_ids
        ],
        "dismissed_threads": list(dismissed),
    }


@app.patch("/api/emails/{msg_id}")
async def update_email_state(
    msg_id: str,
    update: EmailStateUpdate,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Update email state (star, read, dismiss reply)."""
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    
    if update.is_starred is not None:
        if update.is_starred:
            cursor.execute(
                "INSERT OR REPLACE INTO starred_emails (msg_id, starred_at) VALUES (?, ?)",
                (msg_id, now)
            )
        else:
            cursor.execute("DELETE FROM starred_emails WHERE msg_id = ?", (msg_id,))
    
    if update.is_opened is not None:
        if update.is_opened:
            cursor.execute(
                "INSERT OR REPLACE INTO opened_emails (msg_id, opened_at) VALUES (?, ?)",
                (msg_id, now)
            )
        else:
            cursor.execute("DELETE FROM opened_emails WHERE msg_id = ?", (msg_id,))
    
    conn.commit()
    await broadcast("email.updated", {"msg_id": msg_id, **update.model_dump(exclude_none=True)})
    return {"success": True}


@app.post("/api/emails/{msg_id}/dismiss-reply")
async def dismiss_reply_thread(
    msg_id: str,
    normalized_subject: str,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Dismiss 'needs reply' indicator for an email thread."""
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO dismissed_reply_threads (normalized_subject, dismissed_at) VALUES (?, ?)",
        (normalized_subject, datetime.now().isoformat())
    )
    conn.commit()
    await broadcast("email.reply_dismissed", {"msg_id": msg_id, "normalized_subject": normalized_subject})
    return {"success": True}


@app.post("/api/emails/{msg_id}/open")
async def open_email_in_mail(
    msg_id: str,
    conn: sqlite3.Connection = Depends(get_db),
):
    """Open email in Mail.app and mark as opened."""
    import urllib.parse
    
    # Mark as opened
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO opened_emails (msg_id, opened_at) VALUES (?, ?)",
        (msg_id, datetime.now().isoformat())
    )
    conn.commit()
    
    # Escape the message ID for AppleScript (escape backslashes and quotes)
    escaped_id = msg_id.replace('\\', '\\\\').replace('"', '\\"')
    
    # Open in Mail.app using AppleScript to find and open the message
    script = f'''
    tell application "Mail"
        activate
        set targetId to "{escaped_id}"
        set foundMsg to missing value
        
        -- Search in inbox first (most common)
        repeat with acc in accounts
            try
                set inboxMbox to inbox of acc
                set msgs to (messages of inboxMbox whose message id is targetId)
                if (count of msgs) > 0 then
                    set foundMsg to item 1 of msgs
                    exit repeat
                end if
            end try
        end repeat
        
        -- If not found in inbox, search all mailboxes
        if foundMsg is missing value then
            repeat with acc in accounts
                repeat with mbox in mailboxes of acc
                    try
                        set msgs to (messages of mbox whose message id is targetId)
                        if (count of msgs) > 0 then
                            set foundMsg to item 1 of msgs
                            exit repeat
                        end if
                    end try
                end repeat
                if foundMsg is not missing value then exit repeat
            end repeat
        end if
        
        if foundMsg is not missing value then
            open foundMsg
        else
            display notification "Email not found in Mail.app" with title "Email Open"
        end if
    end tell
    '''
    result = subprocess.run(['osascript', '-e', script], capture_output=True, text=True)
    if result.returncode != 0:
        print(f"AppleScript error: {result.stderr}")
    
    await broadcast("email.updated", {"msg_id": msg_id, "is_opened": True})
    return {"success": True}


@app.post("/api/emails/{msg_id}/taskify")
async def taskify_email(
    msg_id: str,
    request: TaskifyRequest,
    normalized_subject: Optional[str] = None,
    sender: Optional[str] = None,
    section: Optional[str] = None,
):
    """Create a todo from an email."""
    todos = load_todos()
    
    todo_id = datetime.now().strftime("%Y%m%d%H%M%S") + str(int(time.time() * 1000) % 1000000)
    
    new_todo = {
        "id": todo_id,
        "title": request.title,
        "status": "pending",
        "date": datetime.now().strftime("%b %d, %Y %I:%M %p"),
        "dateISO": datetime.now().strftime("%Y-%m-%d"),
        "timeISO": datetime.now().strftime("%H:%M"),
        "source": "email",
        "email_msg_id": msg_id,
        "email_normalized_subject": normalized_subject,
        "email_sender": sender,
        "email_section": section,
        "notes": request.notes or f"From: {sender or 'Unknown'}",
        "priority": request.priority,
        "timer": {"isRunning": False, "totalDuration": 0},
        "time_log": [],
        "labels": [],
    }
    
    todos.insert(0, new_todo)
    save_todos(todos)
    
    await broadcast("todo.created", new_todo)
    await broadcast("email.taskified", {"msg_id": msg_id, "todo_id": todo_id})
    
    return {"success": True, "todo": new_todo}


# ==================== TODOS ====================

@app.get("/api/todos")
def list_todos(
    status: Optional[str] = None,
    source: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
):
    """List todos with optional filters."""
    todos = load_todos()
    
    if status:
        todos = [t for t in todos if t.get("status") == status]
    if source:
        todos = [t for t in todos if t.get("source") == source]
    
    return {"items": todos[offset:offset + limit], "total": len(todos)}


@app.get("/api/todos/{todo_id}")
def get_todo(todo_id: str):
    """Get a single todo by ID."""
    todos = load_todos()
    for todo in todos:
        if todo.get("id") == todo_id:
            return todo
    raise HTTPException(status_code=404, detail="Todo not found")


@app.post("/api/todos")
async def create_todo(todo: TodoCreate):
    """Create a new todo."""
    todos = load_todos()
    
    todo_id = datetime.now().strftime("%Y%m%d%H%M%S") + str(int(time.time() * 1000) % 1000000)
    
    new_todo = {
        "id": todo_id,
        "title": todo.title,
        "status": todo.status,
        "date": datetime.now().strftime("%b %d, %Y %I:%M %p"),
        "dateISO": datetime.now().strftime("%Y-%m-%d"),
        "timeISO": datetime.now().strftime("%H:%M"),
        "source": todo.source or "manual",
        "category": todo.category,
        "notes": todo.notes,
        "priority": todo.priority,
        "timer": {"isRunning": False, "totalDuration": 0},
        "time_log": [],
        "labels": [],
        "email_msg_id": todo.email_msg_id,
        "email_normalized_subject": todo.email_normalized_subject,
        "notification_rec_id": todo.notification_rec_id,
        "slackLink": todo.slackLink,
        "parent_id": todo.parent_id,
    }
    
    todos.insert(0, new_todo)
    save_todos(todos)
    
    await broadcast("todo.created", new_todo)
    return new_todo


@app.patch("/api/todos/{todo_id}")
async def update_todo(todo_id: str, update: TodoUpdate):
    """Update a todo."""
    todos = load_todos()
    
    for i, todo in enumerate(todos):
        if todo.get("id") == todo_id:
            if update.title is not None:
                todo["title"] = update.title
            if update.status is not None:
                todo["status"] = update.status
            if update.category is not None:
                todo["category"] = update.category
            if update.notes is not None:
                todo["notes"] = update.notes
            if update.priority is not None:
                todo["priority"] = update.priority
            if update.importance is not None:
                todo["importance"] = update.importance
            if update.due_date is not None:
                todo["due_date"] = update.due_date
            if update.dueDate is not None:
                todo["due_date"] = update.dueDate  # map alias to canonical field
            if update.lastTouchedAt is not None:
                todo["lastTouchedAt"] = update.lastTouchedAt
            if update.snoozedUntil is not None:
                todo["snoozedUntil"] = update.snoozedUntil
            if update.labels is not None:
                todo["labels"] = update.labels
            if update.timer is not None:
                todo["timer"] = update.timer
            if update.parent_id is not UNSET:
                todo["parent_id"] = update.parent_id
            
            todos[i] = todo
            save_todos(todos)
            
            await broadcast("todo.updated", todo)
            return todo
    
    raise HTTPException(status_code=404, detail="Todo not found")


@app.delete("/api/todos/{todo_id}")
async def delete_todo(todo_id: str):
    """Delete a todo."""
    todos = load_todos()
    
    for i, todo in enumerate(todos):
        if todo.get("id") == todo_id:
            deleted = todos.pop(i)
            save_todos(todos)
            await broadcast("todo.deleted", {"id": todo_id})
            return {"success": True, "deleted": deleted}
    
    raise HTTPException(status_code=404, detail="Todo not found")


@app.delete("/api/todos/by-notification/{rec_id}")
async def delete_todo_by_notification(rec_id: int):
    """Delete todo(s) linked to a notification. Idempotent - returns success even if none found."""
    todos = load_todos()
    before_count = len(todos)
    
    # Filter out todos with matching notification_rec_id
    remaining = [t for t in todos if t.get("notification_rec_id") != rec_id]
    deleted_count = before_count - len(remaining)
    
    if deleted_count > 0:
        save_todos(remaining)
        await broadcast("todos.changed", {"source": "api", "reason": "untaskify", "rec_id": rec_id})
    
    return {"success": True, "deleted": deleted_count}


@app.post("/api/todos/{todo_id}/timer/start")
async def start_timer(todo_id: str):
    """Start timer for a todo."""
    todos = load_todos()
    
    for i, todo in enumerate(todos):
        if todo.get("id") == todo_id:
            timer = todo.get("timer", {"isRunning": False, "totalDuration": 0})
            if not timer.get("isRunning"):
                now = time.time() * 1000
                timer["isRunning"] = True
                timer["runningSince"] = now
                timer["startTime"] = now
                todo["timer"] = timer
                todos[i] = todo
                save_todos(todos)
            
            await broadcast("todo.timer_started", {"id": todo_id, "timer": timer})
            return {"success": True, "timer": timer}
    
    raise HTTPException(status_code=404, detail="Todo not found")


@app.post("/api/todos/{todo_id}/timer/stop")
async def stop_timer(todo_id: str):
    """Stop timer for a todo."""
    todos = load_todos()
    
    for i, todo in enumerate(todos):
        if todo.get("id") == todo_id:
            timer = todo.get("timer", {"isRunning": False, "totalDuration": 0})
            if timer.get("isRunning"):
                now = time.time() * 1000
                elapsed = now - timer.get("runningSince", now)
                timer["isRunning"] = False
                timer["endTime"] = now
                timer["totalDuration"] = timer.get("totalDuration", 0) + elapsed
                timer["runningSince"] = None
                
                time_log = todo.get("time_log", [])
                time_log.append({
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "start": timer.get("startTime"),
                    "end": now,
                    "duration": elapsed,
                })
                todo["time_log"] = time_log
                todo["timer"] = timer
                todos[i] = todo
                save_todos(todos)
            
            await broadcast("todo.timer_stopped", {"id": todo_id, "timer": timer})
            return {"success": True, "timer": timer}
    
    raise HTTPException(status_code=404, detail="Todo not found")


# ==================== TASKIFIED TRACKING ====================

@app.get("/api/taskified")
def get_taskified_items():
    """Get all taskified notifications and emails (items linked to todos)."""
    todos = load_todos()
    
    taskified_notifications = []
    taskified_emails = []
    
    for todo in todos:
        rec_id = todo.get("notification_rec_id")
        if rec_id:
            taskified_notifications.append({
                "notification_rec_id": rec_id,
                "todo_id": todo["id"],
                "todo_status": todo.get("status"),
                "is_done": todo.get("status") == "done",
            })
        
        msg_id = todo.get("email_msg_id")
        if msg_id:
            taskified_emails.append({
                "email_msg_id": msg_id,
                "normalized_subject": todo.get("email_normalized_subject"),
                "todo_id": todo["id"],
                "todo_status": todo.get("status"),
                "is_done": todo.get("status") == "done",
            })
    
    return {
        "notifications": taskified_notifications,
        "emails": taskified_emails,
    }


# ==================== TIMEZONES ====================

@app.get("/api/timezones")
def list_timezones(conn: sqlite3.Connection = Depends(get_db)):
    """List custom timezones."""
    cursor = conn.cursor()
    rows = cursor.execute(
        "SELECT label, tz_name, position FROM custom_timezones ORDER BY position"
    ).fetchall()
    return {"items": [dict(row) for row in rows]}


@app.post("/api/timezones")
async def add_timezone(tz: TimezoneConfig, conn: sqlite3.Connection = Depends(get_db)):
    """Add a custom timezone."""
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO custom_timezones (label, tz_name, position, added_at) VALUES (?, ?, ?, ?)",
        (tz.label, tz.tz_name, tz.position, datetime.now().isoformat())
    )
    conn.commit()
    await broadcast("timezone.added", tz.model_dump())
    return {"success": True}


@app.delete("/api/timezones/{label}")
async def remove_timezone(label: str, conn: sqlite3.Connection = Depends(get_db)):
    """Remove a custom timezone."""
    cursor = conn.cursor()
    cursor.execute("DELETE FROM custom_timezones WHERE label = ?", (label,))
    conn.commit()
    await broadcast("timezone.removed", {"label": label})
    return {"success": True}


# ==================== MUTED APPS/KEYWORDS ====================

@app.get("/api/muted")
def list_muted(conn: sqlite3.Connection = Depends(get_db)):
    """List muted apps and keywords."""
    cursor = conn.cursor()
    apps = [row[0] for row in cursor.execute("SELECT app FROM muted_apps").fetchall()]
    keywords = [row[0] for row in cursor.execute("SELECT keyword FROM muted_keywords").fetchall()]
    return {"apps": apps, "keywords": keywords}


@app.post("/api/muted/apps/{app}")
async def mute_app(app: str, conn: sqlite3.Connection = Depends(get_db)):
    """Mute an app."""
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO muted_apps (app, muted_at) VALUES (?, ?)",
        (app, datetime.now().isoformat())
    )
    conn.commit()
    await broadcast("app.muted", {"app": app})
    return {"success": True}


@app.delete("/api/muted/apps/{app}")
async def unmute_app(app: str, conn: sqlite3.Connection = Depends(get_db)):
    """Unmute an app."""
    cursor = conn.cursor()
    cursor.execute("DELETE FROM muted_apps WHERE app = ?", (app,))
    conn.commit()
    await broadcast("app.unmuted", {"app": app})
    return {"success": True}


# ==================== GOALS ====================

@app.get("/api/goals")
def get_goals():
    """Get all goals, projects, and goal tasks."""
    return load_goals()


@app.post("/api/goals")
async def save_goals_endpoint(goals_data: dict):
    """Save goals, projects, and goal tasks."""
    save_goals(goals_data)
    await broadcast("goals.changed", {"source": "api"})
    return {"success": True}


# ==================== WEBSOCKET ====================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates."""
    await websocket.accept()
    connected_clients.add(websocket)
    
    # Start file watcher if not running
    if not file_watcher_running:
        asyncio.create_task(file_watcher())
    
    try:
        await websocket.send_json({"type": "connected", "timestamp": time.time()})
        
        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_json(), timeout=30)
                
                if data.get("type") == "ping":
                    await websocket.send_json({"type": "pong", "timestamp": time.time()})
                elif data.get("type") == "subscribe":
                    await websocket.send_json({
                        "type": "subscribed",
                        "channels": data.get("channels", []),
                        "timestamp": time.time()
                    })
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping", "timestamp": time.time()})
    except WebSocketDisconnect:
        pass
    finally:
        connected_clients.discard(websocket)


# ==================== HEALTH CHECK ====================

@app.get("/api/health")
def health_check():
    """Health check endpoint."""
    poller_status = get_poller_status()
    return {
        "status": "ok",
        "db_path": str(DB_PATH),
        "db_exists": DB_PATH.exists(),
        "todos_path": str(TODOS_PATH),
        "todos_exists": TODOS_PATH.exists(),
        "connected_clients": len(connected_clients),
        "notification_poller": poller_status,
        "timestamp": datetime.now().isoformat(),
    }


# ==================== BLUETOOTH BATTERIES ====================

import subprocess
import platform

_bt_cache = {"ts": 0.0, "data": []}
_BT_TTL = 60  # Cache for 60 seconds

def _to_percent(val) -> int | None:
    if val is None:
        return None
    s = str(val).strip()
    if s.endswith("%"):
        s = s[:-1]
    try:
        return max(0, min(100, int(round(float(s)))))
    except ValueError:
        return None

def _parse_bluetooth_batteries(sp_json: dict) -> list[dict]:
    results = []
    items = sp_json.get("SPBluetoothDataType", [])
    if not items:
        return results
    
    for item in items:
        # Handle device_connected list (newer macOS format)
        device_connected = item.get("device_connected", [])
        if isinstance(device_connected, list):
            for entry in device_connected:
                # Each entry is {device_name: {props...}}
                if isinstance(entry, dict):
                    for name, props in entry.items():
                        if isinstance(props, dict):
                            result = _parse_device(name, props, is_connected=True)
                            if result:
                                results.append(result)
        
        # Handle older devices_list format
        devices_list = item.get("devices_list", {})
        if isinstance(devices_list, dict):
            for name, entries in devices_list.items():
                if not entries:
                    continue
                dev = entries[0] if isinstance(entries, list) else entries
                result = _parse_device(name, dev, is_connected=False)
                if result:
                    results.append(result)
    
    return results

def _parse_device(name: str, dev: dict, is_connected: bool = False) -> dict | None:
    # Check if connected (either from device_connected list or explicit flag)
    if not is_connected:
        connected = str(dev.get("device_isconnected", dev.get("device_connected", ""))).lower()
        if connected not in ("yes", "attrib_yes", "true", "1"):
            return None
    
    minor = (dev.get("device_minorType") or dev.get("device_minor_class_string") or "").lower()
    components = []
    
    # AirPods-style multi-part batteries
    left = dev.get("device_batteryLevelLeft") or dev.get("device_productID_left_battery")
    right = dev.get("device_batteryLevelRight") or dev.get("device_productID_right_battery")
    case = dev.get("device_batteryLevelCase") or dev.get("device_productID_case_battery")
    
    # Single battery level
    level = dev.get("device_batteryLevel") or dev.get("device_batteryPercent") or dev.get("device_batteryLevelMain")
    
    if any([left, right, case]):
        if left:
            components.append({"label": "L", "percent": _to_percent(left)})
        if right:
            components.append({"label": "R", "percent": _to_percent(right)})
        if case:
            components.append({"label": "C", "percent": _to_percent(case)})
    elif level:
        components.append({"label": None, "percent": _to_percent(level)})
    else:
        # Still return device info even without battery (for tracking connected devices)
        components.append({"label": None, "percent": None})
    
    return {
        "name": name,
        "type": minor,
        "components": components,
    }

def get_bluetooth_batteries() -> list[dict]:
    if platform.system() != "Darwin":
        return []
    
    now = time.time()
    if now - _bt_cache["ts"] < _BT_TTL:
        return _bt_cache["data"]
    
    try:
        proc = subprocess.run(
            ["system_profiler", "SPBluetoothDataType", "-json"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode != 0:
            return _bt_cache["data"]
        
        sp_json = json.loads(proc.stdout)
        data = _parse_bluetooth_batteries(sp_json)
        _bt_cache.update({"ts": now, "data": data})
        return data
    except Exception as e:
        print(f"Bluetooth battery error: {e}")
        return _bt_cache["data"]


@app.get("/api/bluetooth/batteries")
def bluetooth_batteries():
    """Get connected Bluetooth devices with battery information."""
    devices = get_bluetooth_batteries()
    return {
        "devices": devices,
        "platform": platform.system(),
        "updated_at": datetime.now().isoformat(),
    }


# Serve static files from parent directory (HTML, icons, manifest, sw.js)
FRONTEND_DIR = Path(__file__).parent.parent
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

@app.get("/")
async def serve_app():
    """Serve the main app HTML."""
    return FileResponse(FRONTEND_DIR / "task-no-jutsu.html")

@app.get("/task-no-jutsu.html")
async def serve_app_html():
    """Serve the main app HTML."""
    return FileResponse(FRONTEND_DIR / "task-no-jutsu.html")

@app.get("/manifest.webmanifest")
async def serve_manifest():
    """Serve PWA manifest."""
    return FileResponse(FRONTEND_DIR / "manifest.webmanifest", media_type="application/manifest+json")

@app.get("/sw.js")
async def serve_sw():
    """Serve service worker."""
    return FileResponse(FRONTEND_DIR / "sw.js", media_type="application/javascript")

@app.get("/icon-192.png")
async def serve_icon_192():
    """Serve 192x192 icon."""
    return FileResponse(FRONTEND_DIR / "icon-192.png", media_type="image/png")

@app.get("/icon-512.png")
async def serve_icon_512():
    """Serve 512x512 icon."""
    return FileResponse(FRONTEND_DIR / "icon-512.png", media_type="image/png")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8787)
