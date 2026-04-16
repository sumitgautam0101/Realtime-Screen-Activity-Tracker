"""
Timeline Database — SQLite storage for all enriched events.

Uses WAL mode so concurrent reads never block writes.
Hover events are excluded (too noisy, no useful context).
"""

import os
import json
import sqlite3

# DB lives in a 'memory' subfolder next to this script
_MEMORY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory")
os.makedirs(_MEMORY_DIR, exist_ok=True)
DB_PATH = os.path.join(_MEMORY_DIR, "timeline.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp          REAL    NOT NULL,
    event_type         TEXT    NOT NULL,
    x                  INTEGER,
    y                  INTEGER,
    button             TEXT,
    detail             TEXT,
    monitor_id         INTEGER,
    monitor_dimensions TEXT,
    app_name           TEXT,
    window_size        TEXT,
    element_type       TEXT,
    element_name       TEXT,
    element_help       TEXT,
    hierarchy          TEXT,
    url                TEXT,
    site               TEXT,
    page_label         TEXT,
    label_source       TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_timestamp  ON events (timestamp);
CREATE INDEX IF NOT EXISTS idx_events_type       ON events (event_type);
CREATE INDEX IF NOT EXISTS idx_events_app        ON events (app_name);
"""


class EventStore:
    """Writes enriched events to a local SQLite database."""

    def __init__(self, db_path=DB_PATH):
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def save(self, event):
        """Persist one enriched event dict. Skips hovers. Never raises."""
        if event.get("type") == "HOVER":
            return
        try:
            self._conn.execute(
                """INSERT INTO events (
                    timestamp, event_type, x, y, button, detail,
                    monitor_id, monitor_dimensions, app_name, window_size,
                    element_type, element_name, element_help, hierarchy,
                    url, site, page_label, label_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.get("timestamp"),
                    event.get("type"),
                    event.get("x"),
                    event.get("y"),
                    event.get("button"),
                    event.get("detail"),
                    event.get("monitor_id"),
                    event.get("monitor_dimensions"),
                    event.get("app_name"),
                    event.get("window_size"),
                    event.get("element_type"),
                    event.get("element_name"),
                    event.get("element_help"),
                    json.dumps(event.get("hierarchy", []), ensure_ascii=False),
                    event.get("url"),
                    event.get("site"),
                    event.get("page_label"),
                    event.get("label_source"),
                ),
            )
            self._conn.commit()
        except Exception as e:
            print(f"  [DB] write error: {e}")

    def count(self):
        """Return total number of stored events."""
        row = self._conn.execute("SELECT COUNT(*) FROM events").fetchone()
        return row[0] if row else 0

    def close(self):
        self._conn.close()
