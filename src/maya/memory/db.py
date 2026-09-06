"""
SQLite connection helpers for Memory.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from maya.config import get_memory_db_path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_records (
    record_id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    stored_at TEXT NOT NULL,
    user_prompt TEXT NOT NULL,
    storage_mode TEXT NOT NULL,
    summary TEXT NOT NULL,
    research_report_json TEXT,
    results_report_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_memory_thread_stored
    ON memory_records (thread_id, stored_at DESC);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create tables and indexes if missing."""

    conn.executescript(_SCHEMA)
    conn.commit()


def init_db(path: Path | None = None) -> Path:
    """
    Ensure the database file exists and schema is applied.

    Returns:
        Resolved path to the SQLite file.
    """

    db_path = path if path is not None else get_memory_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        ensure_schema(conn)
    return db_path


@contextmanager
def memory_connection(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """
    Open a connection with schema ensured.

    Yields:
        SQLite connection (row factory: sqlite3.Row).
    """

    db_path = init_db(path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_schema(conn)
        yield conn
    finally:
        conn.close()
