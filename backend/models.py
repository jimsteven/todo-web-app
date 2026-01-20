"""Pydantic models for API request/response schemas."""

from pydantic import BaseModel
from typing import Optional, Any
from datetime import datetime


class NotificationBase(BaseModel):
    """Base notification fields."""
    rec_id: int
    timestamp: Optional[str] = None
    app: Optional[str] = None
    title: Optional[str] = None
    body: Optional[str] = None
    created_at: Optional[str] = None
    trashed_at: Optional[str] = None


class NotificationRead(NotificationBase):
    """Notification with computed state fields."""
    id: int
    is_starred: bool = False
    is_opened: bool = False
    is_trashed: bool = False


class NotificationUpdate(BaseModel):
    """Fields that can be updated on a notification."""
    is_starred: Optional[bool] = None
    is_opened: Optional[bool] = None
    is_trashed: Optional[bool] = None


class EmailState(BaseModel):
    """Email state (stored in DB)."""
    msg_id: str
    is_starred: bool = False
    is_opened: bool = False
    reply_dismissed: bool = False


class EmailStateUpdate(BaseModel):
    """Fields that can be updated on email state."""
    is_starred: Optional[bool] = None
    is_opened: Optional[bool] = None
    reply_dismissed: Optional[bool] = None


class TodoTimer(BaseModel):
    """Timer state for a todo."""
    isRunning: bool = False
    runningSince: Optional[float] = None
    endTime: Optional[float] = None
    totalDuration: float = 0
    startTime: Optional[float] = None


class TodoBase(BaseModel):
    """Base todo fields."""
    title: str
    status: str = "pending"
    source: Optional[str] = None
    category: Optional[str] = None
    notes: Optional[str] = None
    priority: Optional[str] = None
    importance: Optional[str] = None
    due_date: Optional[str] = None
    dueDate: Optional[str] = None  # alias for frontend compatibility
    lastTouchedAt: Optional[str] = None
    snoozedUntil: Optional[str] = None
    labels: list[str] = []


class TodoRead(TodoBase):
    """Todo with all fields for reading."""
    id: str
    date: Optional[str] = None
    dateISO: Optional[str] = None
    timeISO: Optional[str] = None
    timer: Optional[dict[str, Any]] = None
    time_log: Optional[list[dict[str, Any]]] = None
    labels: list[str] = []
    email_msg_id: Optional[str] = None
    email_normalized_subject: Optional[str] = None
    notification_rec_id: Optional[int] = None
    slackLink: Optional[str] = None
    parent_id: Optional[str] = None


class TodoCreate(TodoBase):
    """Fields for creating a todo."""
    email_msg_id: Optional[str] = None
    email_normalized_subject: Optional[str] = None
    notification_rec_id: Optional[int] = None
    slackLink: Optional[str] = None
    parent_id: Optional[str] = None


UNSET = object()

class TodoUpdate(BaseModel):
    """Fields that can be updated on a todo."""
    title: Optional[str] = None
    status: Optional[str] = None
    category: Optional[str] = None
    notes: Optional[str] = None
    priority: Optional[str] = None
    importance: Optional[str] = None
    due_date: Optional[str] = None
    dueDate: Optional[str] = None  # alias for frontend compatibility
    lastTouchedAt: Optional[str] = None
    snoozedUntil: Optional[str] = None
    labels: Optional[list[str]] = None
    timer: Optional[dict[str, Any]] = None
    parent_id: Optional[str] = UNSET  # task ID, null for top-level, or UNSET if not provided
    
    class Config:
        arbitrary_types_allowed = True


class BulkAction(BaseModel):
    """Bulk action request."""
    ids: list[int]
    action: str  # "mark_read", "star", "unstar", "trash"


class BulkNotificationUpdate(BaseModel):
    """Bulk update request for notifications."""
    rec_ids: list[int]
    set: NotificationUpdate


class TimezoneConfig(BaseModel):
    """Custom timezone configuration."""
    label: str
    tz_name: str
    position: int


class TaskifyRequest(BaseModel):
    """Request to create a todo from notification/email."""
    title: str
    priority: Optional[str] = None
    notes: Optional[str] = None
