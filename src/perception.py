"""
Perception Loop — summarizes recent activity using a local LLM.

Accumulates enriched events in a rolling buffer, flushes every 5-10 seconds
to the LLM for a one-sentence activity summary. The interval adapts: shorter
when events are dense, longer during idle periods.

Summaries are stored in perception.db alongside event ID ranges.
"""

import os
import time
import json
import sqlite3
import threading
from datetime import datetime

from config import DEBUG, PERCEPTION_MIN_FLUSH_S, PERCEPTION_MAX_FLUSH_S, PERCEPTION_BUSY_THRESHOLD

# ---------------------------------------------------------------------------
# Perception database (same memory/ folder as timeline.db)
# ---------------------------------------------------------------------------

_MEMORY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory")
os.makedirs(_MEMORY_DIR, exist_ok=True)
PERCEPTION_DB_PATH = os.path.join(_MEMORY_DIR, "perception.db")

PERCEPTION_SCHEMA = """
CREATE TABLE IF NOT EXISTS perceptions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       REAL    NOT NULL,
    event_count     INTEGER NOT NULL,
    event_id_start  INTEGER,
    event_id_end    INTEGER,
    time_start      REAL    NOT NULL,
    time_end        REAL    NOT NULL,
    summary         TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_perceptions_timestamp ON perceptions (timestamp);
"""

# ---------------------------------------------------------------------------
# Tuning (imported from config)
# ---------------------------------------------------------------------------

MIN_FLUSH_S   = PERCEPTION_MIN_FLUSH_S
MAX_FLUSH_S   = PERCEPTION_MAX_FLUSH_S
BUSY_THRESHOLD = PERCEPTION_BUSY_THRESHOLD

SYSTEM_PROMPT = (
    "You are an activity observer. Given a sequence of user interface events, "
    "describe in ONE concise sentence what the user is doing. "
    "Be specific about the app, file, or page. No filler words."
)


# ---------------------------------------------------------------------------
# Event → plain text formatting
# ---------------------------------------------------------------------------

def _format_event(event):
    """Convert one enriched event dict to a readable log line for the LLM."""
    ts = datetime.fromtimestamp(event["timestamp"]).strftime("%H:%M:%S")
    etype = event.get("type", "?")
    detail = event.get("detail", "")
    app = event.get("app_name", "")
    element = event.get("element_name", "")

    parts = [f"[{ts}]", etype]
    if detail:
        parts.append(detail)
    if element:
        parts.append(f"on '{element}'")
    if app:
        parts.append(f"— {app}")

    page = event.get("page_label")
    if page:
        parts.append(f"— {page}")

    return " ".join(parts)


def _build_prompt(events):
    """Build the LLM prompt from a list of enriched events."""
    duration = events[-1]["timestamp"] - events[0]["timestamp"]
    lines = [_format_event(e) for e in events]
    return (
        f"Here are the last {duration:.0f} seconds of user activity.\n"
        f"Describe in one sentence what the user is doing:\n\n"
        + "\n".join(lines)
    )


# ---------------------------------------------------------------------------
# Perception Store
# ---------------------------------------------------------------------------

class PerceptionStore:
    """Writes LLM perception summaries to perception.db."""

    def __init__(self, db_path=PERCEPTION_DB_PATH):
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(PERCEPTION_SCHEMA)
        self._conn.commit()

    def save(self, event_count, event_id_start, event_id_end,
             time_start, time_end, summary):
        """Persist one perception summary."""
        try:
            self._conn.execute(
                """INSERT INTO perceptions
                   (timestamp, event_count, event_id_start, event_id_end,
                    time_start, time_end, summary)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (time.time(), event_count, event_id_start, event_id_end,
                 time_start, time_end, summary),
            )
            self._conn.commit()
        except Exception as e:
            print(f"  [PerceptionDB] write error: {e}")

    def count(self):
        row = self._conn.execute("SELECT COUNT(*) FROM perceptions").fetchone()
        return row[0] if row else 0

    def close(self):
        self._conn.close()


# ---------------------------------------------------------------------------
# Perception Loop
# ---------------------------------------------------------------------------

class PerceptionLoop:
    """
    Background thread that accumulates events and periodically asks the LLM
    to summarize what the user is doing.

    Usage:
        loop = PerceptionLoop(event_store)
        loop.start()
        loop.push(enriched_event)   # call from main thread after enrich()
        ...
        loop.stop()
    """

    def __init__(self, event_store):
        self._event_store = event_store   # to read event IDs
        self._perception_store = PerceptionStore()
        self._buffer = []
        self._buffer_lock = threading.Lock()
        self._running = False
        self._thread = None

        # Current inferred activity — injected into future LLM calls
        self.current_activity = None

    def start(self):
        """Start the background perception thread."""
        self._running = True
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="perception-loop"
        )
        self._thread.start()

    def stop(self):
        """Stop the loop and close the DB."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        self._perception_store.close()

    def push(self, event):
        """Add an enriched event to the buffer. Called from main thread."""
        if event.get("type") == "HOVER":
            return
        with self._buffer_lock:
            self._buffer.append(event)

    def _run(self):
        """Main loop: sleep adaptively, flush buffer to LLM."""
        while self._running:
            # Adaptive sleep: shorter when busy, longer when idle
            with self._buffer_lock:
                n = len(self._buffer)
            if n >= BUSY_THRESHOLD:
                interval = MIN_FLUSH_S
            elif n == 0:
                interval = MAX_FLUSH_S
            else:
                # Linear interpolation between min and max
                ratio = n / BUSY_THRESHOLD
                interval = MAX_FLUSH_S - ratio * (MAX_FLUSH_S - MIN_FLUSH_S)

            time.sleep(interval)

            # Grab buffer snapshot
            with self._buffer_lock:
                if not self._buffer:
                    continue
                events = list(self._buffer)
                self._buffer.clear()

            self._flush(events)

    def _flush(self, events):
        """Send accumulated events to LLM and store the perception."""
        # Import here to avoid circular imports and allow lazy loading
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from llm import llm_call

        prompt = _build_prompt(events)
        llm_start = time.time()
        summary = llm_call(prompt, system=SYSTEM_PROMPT)
        llm_elapsed = time.time() - llm_start

        if not summary:
            if DEBUG:
                print(f"  [Perception] LLM returned no response for {len(events)} events")
            return

        # Get event ID range from the timeline DB
        event_id_end = self._event_store.count()
        event_id_start = max(1, event_id_end - len(events) + 1)

        time_start = events[0]["timestamp"]
        time_end = events[-1]["timestamp"]

        self._perception_store.save(
            event_count=len(events),
            event_id_start=event_id_start,
            event_id_end=event_id_end,
            time_start=time_start,
            time_end=time_end,
            summary=summary,
        )

        self.current_activity = summary

        if DEBUG:
            print(
                f"\n\033[38;5;141m  [Perception] ({len(events)} events, "
                f"{time_end - time_start:.1f}s span, LLM {llm_elapsed:.2f}s)\033[0m"
            )
            print(f"\033[38;5;141m  → {summary}\033[0m\n")
