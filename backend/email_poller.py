"""
Mail.app Email Poller

Fetches emails directly from Mail.app using AppleScript and stores them
in the SQLite database. Includes thread tracking and reply detection.

Based on notification_logger.py email handling logic.

Requires:
- Mail.app configured with accounts
- Automation permission for Python to control Mail
"""

import sqlite3
import subprocess
import asyncio
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Set, Dict, Callable

from db import DB_PATH, get_conn

# Configuration
EMAIL_ACCOUNTS = [
    {"name": "Amp", "email": "jim@ampcode.com"},
    {"name": "jim.espelico@sourcegraph.com", "email": "jim.espelico@sourcegraph.com"},
]
INTERNAL_DOMAINS = ["@ampcode.com", "@sourcegraph.com"]
USER_EMAILS = ["jim@ampcode.com", "jim.espelico@sourcegraph.com"]

# Cache for thread tracking
thread_last_sender: Dict[str, bool] = {}  # normalized_subject -> True if I was last sender
thread_cache_time: float = 0
THREAD_CACHE_TTL = 300  # 5 minutes

# State
poll_running: bool = False
last_poll_time: float = 0


def init_email_tables():
    """Initialize email-related tables if they don't exist."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Emails table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS emails (
            msg_id TEXT PRIMARY KEY,
            account TEXT,
            sender TEXT,
            subject TEXT,
            normalized_subject TEXT,
            date_received TEXT,
            section TEXT DEFAULT 'email_response',
            needs_reply INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Dismissed reply threads
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS dismissed_reply_threads (
            normalized_subject TEXT PRIMARY KEY,
            dismissed_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Starred emails (may already exist)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS starred_emails (
            msg_id TEXT PRIMARY KEY,
            starred_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Opened emails (may already exist)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS opened_emails (
            msg_id TEXT PRIMARY KEY,
            opened_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()


def normalize_subject(subj: str) -> str:
    """Normalize subject by removing Re:, Fwd:, [EXTERNAL], etc. prefixes."""
    if not subj:
        return ""
    normalized = subj.lower().strip()
    # Remove Re:, Fwd:, Fw: prefixes (repeatedly)
    while normalized.startswith(('re:', 'fwd:', 'fw:', 're[', 'fwd[')):
        if ':' in normalized:
            normalized = normalized.split(':', 1)[1].strip()
        elif ']' in normalized:
            normalized = normalized.split(']', 1)[1].strip()
        else:
            break
    # Remove [EXTERNAL], [EXT], and similar bracketed tags
    normalized = re.sub(r'\[external\]\s*', '', normalized)
    normalized = re.sub(r'\[ext\]\s*', '', normalized)
    return normalized.strip()


def is_calendar_email(subject: str, sender: str) -> bool:
    """Check if an email is calendar-related."""
    subject_lower = subject.lower() if subject else ""
    sender_lower = sender.lower() if sender else ""
    
    calendar_keywords = [
        'invitation:', 'accepted:', 'declined:', 'tentative:',
        'updated:', 'canceled:', 'cancelled:', 'meeting',
        'calendar', 'event', 'rsvp'
    ]
    calendar_senders = ['calendar-notification', 'calendar@', 'noreply@calendar']
    
    for keyword in calendar_keywords:
        if keyword in subject_lower:
            return True
    for sender_pattern in calendar_senders:
        if sender_pattern in sender_lower:
            return True
    return False


def is_internal_sender(sender: str) -> bool:
    """Check if sender is from an internal domain."""
    if not sender:
        return False
    sender_lower = sender.lower()
    return any(domain in sender_lower for domain in INTERNAL_DOMAINS)


def is_from_me(sender: str) -> bool:
    """Check if the sender is one of my email addresses."""
    if not sender:
        return False
    sender_lower = sender.lower()
    return any(email in sender_lower for email in USER_EMAILS)


def get_emails_from_mail() -> str:
    """Fetch emails from Mail.app using AppleScript (last 3 months, max 200 per account)."""
    script = '''
    tell application "Mail"
        set output to ""
        set seenIds to {}
        
        -- Calculate date 3 months ago
        set cutoffDate to (current date) - (90 * days)
        
        -- Amp account - All Mail folder
        try
            set acct to account "Amp"
            repeat with mb in mailboxes of acct
                if name of mb is "All Mail" then
                    set allMsgs to messages of mb
                    set msgCount to 0
                    set maxMsgs to 200
                    repeat with msg in allMsgs
                        set msgCount to msgCount + 1
                        if msgCount > maxMsgs then exit repeat
                        set dt to date received of msg
                        if dt < cutoffDate then exit repeat
                        set sndr to sender of msg
                        if sndr contains "@ampcode.com" or sndr contains "@sourcegraph.com" then
                            set msgId to message id of msg
                            if msgId is not in seenIds then
                                set end of seenIds to msgId
                                set subj to subject of msg
                                set output to output & "Amp|" & msgId & "|" & sndr & "|" & subj & "|" & (dt as string) & linefeed
                            end if
                        end if
                    end repeat
                    exit repeat
                end if
            end repeat
        end try
        
        -- Sourcegraph account - All Mail folder
        try
            set acct to account "jim.espelico@sourcegraph.com"
            repeat with mb in mailboxes of acct
                if name of mb is "All Mail" then
                    set allMsgs to messages of mb
                    set msgCount to 0
                    set maxMsgs to 200
                    repeat with msg in allMsgs
                        set msgCount to msgCount + 1
                        if msgCount > maxMsgs then exit repeat
                        set dt to date received of msg
                        if dt < cutoffDate then exit repeat
                        set sndr to sender of msg
                        if sndr contains "@ampcode.com" or sndr contains "@sourcegraph.com" then
                            set msgId to message id of msg
                            if msgId is not in seenIds then
                                set end of seenIds to msgId
                                set subj to subject of msg
                                set output to output & "Sourcegraph|" & msgId & "|" & sndr & "|" & subj & "|" & (dt as string) & linefeed
                            end if
                        end if
                    end repeat
                    exit repeat
                end if
            end repeat
        end try
        
        return output
    end tell
    '''
    
    try:
        result = subprocess.run(['osascript', '-e', script], 
                               capture_output=True, text=True, timeout=60)
        return result.stdout.strip()
    except Exception as e:
        print(f"[EmailPoller] Error fetching emails: {e}")
        return ""


def get_thread_info() -> str:
    """Fetch ALL emails from All Mail and Sent to determine thread last sender."""
    script = '''
    tell application "Mail"
        set output to ""
        
        -- Calculate date 3 months ago
        set cutoffDate to (current date) - (90 * days)
        set maxMsgs to 300
        
        -- Amp account - All Mail for ALL received emails (no sender filter)
        try
            set acct to account "Amp"
            repeat with mb in mailboxes of acct
                if name of mb is "All Mail" then
                    set allMsgs to messages of mb
                    set msgCount to 0
                    repeat with msg in allMsgs
                        set msgCount to msgCount + 1
                        if msgCount > maxMsgs then exit repeat
                        set dt to date received of msg
                        if dt < cutoffDate then exit repeat
                        set sndr to sender of msg
                        set subj to subject of msg
                        set output to output & "IN|" & subj & "|" & sndr & "|" & (dt as string) & linefeed
                    end repeat
                    exit repeat
                end if
            end repeat
        end try
        
        -- Amp sent
        try
            set acct to account "Amp"
            repeat with mb in mailboxes of acct
                if name of mb contains "Sent" then
                    set allMsgs to messages of mb
                    set msgCount to 0
                    repeat with msg in allMsgs
                        set msgCount to msgCount + 1
                        if msgCount > maxMsgs then exit repeat
                        set dt to date sent of msg
                        if dt < cutoffDate then exit repeat
                        set subj to subject of msg
                        set output to output & "SENT|" & subj & "|jim@ampcode.com|" & (dt as string) & linefeed
                    end repeat
                    exit repeat
                end if
            end repeat
        end try
        
        -- Sourcegraph account - All Mail
        try
            set acct to account "jim.espelico@sourcegraph.com"
            repeat with mb in mailboxes of acct
                if name of mb is "All Mail" then
                    set allMsgs to messages of mb
                    set msgCount to 0
                    repeat with msg in allMsgs
                        set msgCount to msgCount + 1
                        if msgCount > maxMsgs then exit repeat
                        set dt to date received of msg
                        if dt < cutoffDate then exit repeat
                        set sndr to sender of msg
                        set subj to subject of msg
                        set output to output & "IN|" & subj & "|" & sndr & "|" & (dt as string) & linefeed
                    end repeat
                    exit repeat
                end if
            end repeat
        end try
        
        -- Sourcegraph sent
        try
            set acct to account "jim.espelico@sourcegraph.com"
            repeat with mb in mailboxes of acct
                if name of mb contains "Sent" then
                    set allMsgs to messages of mb
                    set msgCount to 0
                    repeat with msg in allMsgs
                        set msgCount to msgCount + 1
                        if msgCount > maxMsgs then exit repeat
                        set dt to date sent of msg
                        if dt < cutoffDate then exit repeat
                        set subj to subject of msg
                        set output to output & "SENT|" & subj & "|jim.espelico@sourcegraph.com|" & (dt as string) & linefeed
                    end repeat
                    exit repeat
                end if
            end repeat
        end try
        
        return output
    end tell
    '''
    
    try:
        result = subprocess.run(['osascript', '-e', script], 
                               capture_output=True, text=True, timeout=60)
        return result.stdout.strip()
    except Exception as e:
        print(f"[EmailPoller] Error fetching thread info: {e}")
        return ""


def parse_thread_info(raw_output: str):
    """Parse thread info and update thread_last_sender cache."""
    global thread_last_sender, thread_cache_time
    
    if not raw_output:
        return
    
    # Collect all messages grouped by normalized subject
    threads: Dict[str, list] = {}  # normalized_subject -> [(type, sender, date_str), ...]
    
    for line in raw_output.split('\n'):
        if not line.strip():
            continue
        parts = line.split('|')
        if len(parts) < 4:
            continue
        
        msg_type = parts[0]  # IN or SENT
        subject = parts[1]
        sender = parts[2]
        date_str = parts[3]
        
        norm = normalize_subject(subject)
        if not norm:
            continue
        
        if norm not in threads:
            threads[norm] = []
        threads[norm].append((msg_type, sender, date_str))
    
    # For each thread, determine if I was the last sender
    new_cache: Dict[str, bool] = {}
    for norm, messages in threads.items():
        # Messages are in reverse chronological order (newest first)
        if messages:
            msg_type, sender, _ = messages[0]  # Most recent
            if msg_type == "SENT":
                new_cache[norm] = True  # I was last sender
            elif is_from_me(sender):
                new_cache[norm] = True  # My sent appearing in All Mail
            else:
                new_cache[norm] = False  # Someone else was last
    
    thread_last_sender = new_cache
    thread_cache_time = time.time()


def needs_reply(subject: str) -> bool:
    """Check if an email needs a reply (last email in thread was not from me)."""
    if not subject:
        return False
    
    normalized = normalize_subject(subject)
    if not normalized:
        return False
    
    # Check if user manually dismissed this thread's "needs reply" indicator
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT 1 FROM dismissed_reply_threads WHERE normalized_subject = ?', (normalized,))
    if cursor.fetchone():
        conn.close()
        return False
    conn.close()
    
    # If we have thread info, check if I was the last sender
    if normalized in thread_last_sender:
        return not thread_last_sender[normalized]  # Needs reply if I was NOT last sender
    
    # If no thread info, assume needs reply (conservative)
    return True


def parse_and_store_emails(raw_output: str) -> int:
    """Parse raw AppleScript output and store emails in database. Returns count of new/updated."""
    if not raw_output:
        return 0
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    count = 0
    for line in raw_output.split('\n'):
        if not line.strip():
            continue
        
        parts = line.split('|')
        if len(parts) < 5:
            continue
        
        account = parts[0]
        msg_id = parts[1]
        sender = parts[2]
        
        # Find date_str by looking for AppleScript date format at the end
        date_str = parts[-1]
        days = ('Monday,', 'Tuesday,', 'Wednesday,', 'Thursday,', 'Friday,', 'Saturday,', 'Sunday,')
        
        if not any(date_str.strip().startswith(d) for d in days):
            for i in range(len(parts) - 1, 2, -1):
                if any(parts[i].strip().startswith(d) for d in days):
                    date_str = parts[i]
                    break
        
        # Subject is everything between sender and date
        subject_parts = parts[3:-1] if len(parts) > 5 else [parts[3]]
        subject = '|'.join(subject_parts).strip()
        
        normalized = normalize_subject(subject)
        section = 'email_calendar' if is_calendar_email(subject, sender) else 'email_response'
        reply_needed = 1 if (section == 'email_response' and needs_reply(subject)) else 0
        
        # Insert or update
        cursor.execute('''
            INSERT INTO emails (msg_id, account, sender, subject, normalized_subject, 
                               date_received, section, needs_reply, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(msg_id) DO UPDATE SET
                sender = excluded.sender,
                subject = excluded.subject,
                normalized_subject = excluded.normalized_subject,
                date_received = excluded.date_received,
                section = excluded.section,
                needs_reply = excluded.needs_reply,
                updated_at = CURRENT_TIMESTAMP
        ''', (msg_id, account, sender, subject, normalized, date_str, section, reply_needed))
        
        if cursor.rowcount > 0:
            count += 1
    
    conn.commit()
    conn.close()
    return count


async def poll_emails(broadcast: Optional[Callable] = None) -> int:
    """Poll emails from Mail.app and update database. Returns count of changes."""
    global thread_cache_time
    
    # Refresh thread cache if stale
    if time.time() - thread_cache_time > THREAD_CACHE_TTL:
        thread_raw = await asyncio.to_thread(get_thread_info)
        parse_thread_info(thread_raw)
    
    # Fetch and store emails
    raw = await asyncio.to_thread(get_emails_from_mail)
    count = await asyncio.to_thread(parse_and_store_emails, raw)
    
    if count > 0 and broadcast:
        await broadcast({"type": "emails.changed", "count": count})
    
    return count


async def email_poll_loop(broadcast: Optional[Callable] = None, poll_interval: float = 30.0):
    """Background loop that polls emails periodically."""
    global poll_running, last_poll_time
    
    init_email_tables()
    poll_running = True
    
    print(f"[EmailPoller] Starting email poll loop (interval: {poll_interval}s)")
    
    while poll_running:
        try:
            count = await poll_emails(broadcast)
            last_poll_time = time.time()
            if count > 0:
                print(f"[EmailPoller] Updated {count} emails")
        except Exception as e:
            print(f"[EmailPoller] Poll error: {e}")
        
        await asyncio.sleep(poll_interval)


def get_poller_status() -> dict:
    """Get current poller status."""
    return {
        "running": poll_running,
        "last_poll": datetime.fromtimestamp(last_poll_time).isoformat() if last_poll_time else None,
        "thread_cache_age": int(time.time() - thread_cache_time) if thread_cache_time else None,
        "thread_cache_size": len(thread_last_sender)
    }
