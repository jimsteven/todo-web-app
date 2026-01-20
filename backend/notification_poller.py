"""
macOS Notification Center Poller

Polls the macOS Notification Center database and inserts new notifications
into the app's SQLite database. This allows the web app to work independently
without requiring notification_logger.py to be running.

Requires Full Disk Access for the Python process to read:
~/Library/Group Containers/group.com.apple.usernoted/db2/db
"""

import sqlite3
import plistlib
import asyncio
import time
from pathlib import Path
from typing import Optional, Set
from datetime import datetime

# macOS Notification Center database
MACOS_NOTIF_DB = Path.home() / "Library/Group Containers/group.com.apple.usernoted/db2/db"

# App database
from db import DB_PATH, get_conn

# Track seen notifications to avoid duplicates
seen_ids: Set[str] = set()
last_poll_time: float = 0
poll_running: bool = False


def parse_notification_data(data: bytes) -> dict:
    """Parse notification plist data and extract useful fields."""
    result = {
        'title': '',
        'body': '',
        'durl': '',
        'iden': '',
        'cate': '',
        'thre': ''
    }
    
    if not data:
        return result
    
    try:
        parsed = plistlib.loads(data)
        req = parsed.get('req', {})
        result['title'] = req.get('titl', '') or req.get('title', '') or ''
        result['body'] = req.get('body', '') or req.get('subt', '') or ''
        result['durl'] = req.get('durl', '') or ''
        result['iden'] = req.get('iden', '') or ''
        result['cate'] = req.get('cate', '') or ''
        result['thre'] = req.get('thre', '') or ''
        return result
    except:
        pass
    
    try:
        import json
        parsed = json.loads(data)
        req = parsed.get('req', {})
        result['title'] = req.get('titl', '') or req.get('title', '') or ''
        result['body'] = req.get('body', '') or req.get('subt', '') or ''
        result['durl'] = req.get('durl', '') or ''
        result['iden'] = req.get('iden', '') or ''
        result['cate'] = req.get('cate', '') or ''
        result['thre'] = req.get('thre', '') or ''
        return result
    except:
        pass
    
    return result


def get_notifications_from_macos(hours_back: int = 1) -> list:
    """Get notifications from macOS Notification Center database.
    
    Args:
        hours_back: How many hours back to query (default 1 for polling, use 24 for initial load)
    """
    if not MACOS_NOTIF_DB.exists():
        return []
    
    try:
        # Open in read-only mode
        conn = sqlite3.connect(f"file:{MACOS_NOTIF_DB}?mode=ro", uri=True)
        cursor = conn.cursor()
        
        seconds_back = hours_back * 3600
        query = f"""
            SELECT 
                r.rec_id,
                datetime(r.delivered_date + 978307200, 'unixepoch', 'localtime') as time,
                a.identifier as app,
                r.data
            FROM record r
            JOIN app a ON r.app_id = a.app_id
            WHERE r.delivered_date > (strftime('%s', 'now') - 978307200 - {seconds_back})
            ORDER BY r.delivered_date DESC
            LIMIT 200
        """
        
        cursor.execute(query)
        rows = cursor.fetchall()
        conn.close()
        
        results = []
        for rec_id, time_str, app, data in rows:
            parsed = parse_notification_data(data)
            results.append({
                'rec_id': rec_id,
                'time': time_str,
                'app': app,
                'title': parsed['title'],
                'body': parsed['body'],
                'durl': parsed['durl'],
                'iden': parsed['iden'],
                'cate': parsed['cate'],
                'thre': parsed['thre']
            })
        return results
    except Exception as e:
        print(f"[NotifPoller] Error reading macOS DB: {e}")
        return []


def store_notification(rec_id: int, timestamp: str, app: str, title: str, body: str,
                       durl: str = '', iden: str = '', cate: str = '', thre: str = '') -> bool:
    """Store a notification in the app database. Returns True if inserted/updated.
    
    Uses INSERT OR REPLACE to handle macOS reusing rec_ids for new notifications.
    Preserves starred/opened/trashed state by checking existing records first.
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Check if this rec_id exists with different content (macOS reused the ID)
        cursor.execute('SELECT timestamp, title, body FROM notifications WHERE rec_id = ?', (rec_id,))
        existing = cursor.fetchone()
        
        if existing:
            old_ts, old_title, old_body = existing
            # If content is the same, skip (true duplicate)
            if old_ts == timestamp and old_title == title and old_body == body:
                conn.close()
                return False
            # Content differs - macOS reused the rec_id, update the record
            cursor.execute('''
                UPDATE notifications 
                SET timestamp = ?, app = ?, title = ?, body = ?, durl = ?, iden = ?, cate = ?, thre = ?,
                    trashed_at = NULL, created_at = datetime('now')
                WHERE rec_id = ?
            ''', (timestamp, app, title, body, durl, iden, cate, thre, rec_id))
            # Clear opened/starred state since this is a NEW notification with recycled rec_id
            cursor.execute('DELETE FROM opened_notifications WHERE rec_id = ?', (rec_id,))
            cursor.execute('DELETE FROM starred_notifications WHERE rec_id = ?', (rec_id,))
            updated = cursor.rowcount > 0
            conn.commit()
            conn.close()
            if updated:
                print(f"[NotifPoller] Updated rec_id {rec_id} (macOS reused ID) - cleared opened/starred state")
            return updated
        
        # New rec_id - insert
        cursor.execute('''
            INSERT INTO notifications (rec_id, timestamp, app, title, body, durl, iden, cate, thre)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (rec_id, timestamp, app, title, body, durl, iden, cate, thre))
        inserted = cursor.rowcount > 0
        conn.commit()
        conn.close()
        return inserted
    except Exception as e:
        print(f"[NotifPoller] Error storing notification: {e}")
        return False


def get_trashed_rec_ids() -> Set[int]:
    """Get set of trashed notification rec_ids."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('SELECT rec_id FROM notifications WHERE trashed_at IS NOT NULL')
        ids = {row[0] for row in cursor.fetchall()}
        conn.close()
        return ids
    except:
        return set()


def load_seen_ids():
    """Load already-seen notification IDs from the app database."""
    global seen_ids
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute('SELECT rec_id, title, body FROM notifications')
        for rec_id, title, body in cursor.fetchall():
            content_key = f"{rec_id}:{title}:{body}"
            seen_ids.add(content_key)
            seen_ids.add(str(rec_id))
        conn.close()
        print(f"[NotifPoller] Loaded {len(seen_ids)} seen notification keys")
    except Exception as e:
        print(f"[NotifPoller] Error loading seen IDs: {e}")


def poll_once(hours_back: int = 1) -> int:
    """Poll for new notifications once. Returns count of new notifications."""
    global seen_ids, last_poll_time
    
    notifications = get_notifications_from_macos(hours_back)
    trashed_ids = get_trashed_rec_ids()
    new_count = 0
    
    for notif in reversed(notifications):
        rec_id = notif['rec_id']
        content_key = f"{rec_id}:{notif['title']}:{notif['body']}"
        
        # Skip if trashed
        if rec_id in trashed_ids:
            continue
        
        # Skip if already seen
        if content_key in seen_ids:
            continue
        
        # Store in app database
        if store_notification(
            rec_id, notif['time'], notif['app'],
            notif['title'], notif['body'],
            notif.get('durl', ''), notif.get('iden', ''),
            notif.get('cate', ''), notif.get('thre', '')
        ):
            seen_ids.add(content_key)
            seen_ids.add(str(rec_id))
            new_count += 1
    
    last_poll_time = time.time()
    return new_count


async def notification_poll_loop(broadcast_func, poll_interval: float = 2.0):
    """Background polling loop for notifications.
    
    Args:
        broadcast_func: Async function to broadcast WebSocket events
        poll_interval: Seconds between polls (default 2.0)
    """
    global poll_running
    
    if poll_running:
        print("[NotifPoller] Already running, skipping")
        return
    
    poll_running = True
    print(f"[NotifPoller] Starting notification poller (interval: {poll_interval}s)")
    
    # Check if macOS DB is accessible
    if not MACOS_NOTIF_DB.exists():
        print(f"[NotifPoller] WARNING: macOS Notification DB not found at {MACOS_NOTIF_DB}")
        print("[NotifPoller] Make sure Full Disk Access is granted to the Python process")
        poll_running = False
        return
    
    # Load existing notifications to avoid duplicates
    await asyncio.to_thread(load_seen_ids)
    
    # Initial catch-up: load last 24 hours
    print("[NotifPoller] Initial load: fetching last 24 hours...")
    new_count = await asyncio.to_thread(poll_once, 24)
    if new_count > 0:
        print(f"[NotifPoller] Initial load: {new_count} new notifications")
        await broadcast_func("notifications.changed", {"source": "poller", "count": new_count})
    
    # Continuous polling
    while poll_running:
        try:
            await asyncio.sleep(poll_interval)
            
            new_count = await asyncio.to_thread(poll_once, 1)
            
            if new_count > 0:
                print(f"[NotifPoller] Found {new_count} new notification(s)")
                await broadcast_func("notifications.changed", {"source": "poller", "count": new_count})
                
        except asyncio.CancelledError:
            print("[NotifPoller] Stopping...")
            break
        except Exception as e:
            print(f"[NotifPoller] Error in poll loop: {e}")
            await asyncio.sleep(5)  # Back off on error
    
    poll_running = False
    print("[NotifPoller] Stopped")


def stop_poller():
    """Stop the notification poller."""
    global poll_running
    poll_running = False


def get_poller_status() -> dict:
    """Get current poller status."""
    return {
        "running": poll_running,
        "last_poll_time": last_poll_time,
        "seen_count": len(seen_ids),
        "macos_db_exists": MACOS_NOTIF_DB.exists(),
        "macos_db_path": str(MACOS_NOTIF_DB)
    }
