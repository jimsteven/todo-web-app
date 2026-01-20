"""Database connection utilities for notifications.db and todos_data.json."""

import sqlite3
import json
from pathlib import Path
from contextlib import contextmanager
from typing import Generator, Any

DB_PATH = Path.home() / ".config" / "notification_logger" / "notifications.db"
TODOS_PATH = Path.home() / ".todos_data.json"
GOALS_PATH = Path.home() / ".goals_data.json"


@contextmanager
def get_conn() -> Generator[sqlite3.Connection, None, None]:
    """Get a database connection with Row factory for dict-like access."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get_db():
    """FastAPI dependency for database connections."""
    with get_conn() as conn:
        yield conn


def load_todos() -> list[dict[str, Any]]:
    """Load todos from JSON file."""
    if not TODOS_PATH.exists():
        return []
    try:
        with open(TODOS_PATH, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return []


def save_todos(todos: list[dict[str, Any]]) -> None:
    """Save todos to JSON file."""
    with open(TODOS_PATH, 'w') as f:
        json.dump(todos, f, indent=2)


def load_goals() -> dict[str, Any]:
    """Load goals from JSON file."""
    if not GOALS_PATH.exists():
        return {"goals": [], "projects": [], "goalTasks": [], "goalNextId": 100}
    try:
        with open(GOALS_PATH, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {"goals": [], "projects": [], "goalTasks": [], "goalNextId": 100}


def save_goals(goals_data: dict[str, Any]) -> None:
    """Save goals to JSON file."""
    with open(GOALS_PATH, 'w') as f:
        json.dump(goals_data, f, indent=2)
