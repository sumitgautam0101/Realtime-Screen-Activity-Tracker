"""
Terminal Display — colored ANSI output for events.

Each event prints as one formatted line:
    [HH:MM:SS.mmm] [EVENT_TYPE] detail  @(x, y)  ● [A]

App switches print a visual separator. Hover events are suppressed from
terminal (they'd be too noisy) but still pass through for future DB storage.
Stats are printed every STATS_INTERVAL seconds.
"""

import sys
import time
from datetime import datetime

from config import DEBUG, STATS_INTERVAL

# Force UTF-8 output on Windows to avoid cp1252 encoding errors
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _truncate(text, max_len=60):
    """Shorten a string, cutting at max_len with ellipsis."""
    if not text or len(text) <= max_len:
        return text
    return text[:max_len - 1] + "…"

# ---------------------------------------------------------------------------
# ANSI color codes
# ---------------------------------------------------------------------------
RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
ITALIC = "\033[3m"

# Event type → (badge color, display name)
EVENT_COLORS = {
    "CLICK":        ("\033[38;5;39m",  "CLICK"),        # blue
    "DOUBLE_CLICK": ("\033[38;5;33m",  "DBL-CLICK"),    # darker blue
    "DRAG":         ("\033[38;5;208m", "DRAG"),          # orange
    "SCROLL":       ("\033[38;5;244m", "SCROLL"),        # gray
    "HOVER":        ("\033[38;5;240m", "HOVER"),         # dark gray
    "TYPE":         ("\033[38;5;114m", "TYPE"),           # green
    "KEY":          ("\033[38;5;180m", "KEY"),            # yellow
    "SHORTCUT":     ("\033[38;5;212m", "SHORTCUT"),      # pink
}

# Label source badges
SOURCE_BADGES = {
    "A": "\033[38;5;46m[A]\033[0m",    # green — accessibility
    "M": "\033[38;5;226m[M]\033[0m",   # yellow — memory (future)
    "O": "\033[38;5;208m[O]\033[0m",   # orange — OCR (future)
    "?": "\033[38;5;196m[?]\033[0m",   # red — unknown
}

# Confidence dot (based on label source)
CONFIDENCE_DOTS = {
    "A": "\033[38;5;46m●\033[0m",      # green
    "M": "\033[38;5;226m●\033[0m",     # yellow
    "O": "\033[38;5;208m●\033[0m",     # orange
    "?": "\033[38;5;196m●\033[0m",     # red
}


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

class EventDisplay:
    """Formats and prints enriched events to the terminal."""

    def __init__(self):
        self._last_app    = None
        self._event_count = 0
        self._type_counts = {}
        self._start_time  = time.time()
        self._last_stats  = time.time()

    def show(self, event):
        """Print one enriched event to terminal. Suppresses HOVER events."""
        if not DEBUG:
            return

        etype = event["type"]

        # Count all events (including hover) for stats
        self._event_count += 1
        self._type_counts[etype] = self._type_counts.get(etype, 0) + 1

        # Suppress hover from terminal output
        if etype == "HOVER":
            self._maybe_print_stats()
            return

        # App switch separator
        app = event.get("app_name")
        if app and app != self._last_app:
            self._last_app = app
            print(f"\n{DIM}{'─' * 60}{RESET}")
            url_line = ""
            if event.get("page_label"):
                url_line += f"  {event['page_label']}"
            if event.get("url"):
                url_line += f"  {DIM}({event['url']}){RESET}"
            if url_line:
                print(f"{DIM}{url_line}{RESET}")
            print(f"{DIM}{'─' * 60}{RESET}")

        # --- Line 1: timestamp [EVENT_TYPE] detail  @(x,y)  ● [A] ---
        ts = datetime.fromtimestamp(event["timestamp"])
        time_str = ts.strftime("%H:%M:%S") + f".{ts.microsecond // 1000:03d}"

        color, badge = EVENT_COLORS.get(etype, (RESET, etype))
        badge_str = f"{color}{BOLD}[{badge}]{RESET}"

        detail = event.get("detail", "")

        x, y = event.get("x"), event.get("y")
        coord_str = f"{DIM}@({x},{y}){RESET}" if x is not None else ""

        src = event.get("label_source", "?")
        dot = CONFIDENCE_DOTS.get(src, CONFIDENCE_DOTS["?"])
        src_badge = SOURCE_BADGES.get(src, SOURCE_BADGES["?"])

        parts = [f"{DIM}{time_str}{RESET}", badge_str, detail, coord_str, dot, src_badge]
        print("  ".join(p for p in parts if p))

        # --- Line 2: Desktop (size) - Application (size) ---
        mon_dim = event.get("monitor_dimensions")
        mon_id  = event.get("monitor_id")
        win_sz  = event.get("window_size")
        desktop_str = f"Desktop {mon_id} ({mon_dim})" if mon_id else ""
        app_str     = f"{app} ({win_sz})" if app and win_sz else (app or "")

        if desktop_str or app_str:
            line2 = " - ".join(p for p in [desktop_str, app_str] if p)
            print(f"    {DIM}{line2}{RESET}")

        # --- Line 3+: remaining hierarchy levels (element path) ---
        hier = event.get("hierarchy", [])
        # Skip the Desktop/Application anchors we already printed on line 2
        inner = [
            e for e in hier
            if e.get("type") not in ("Pane", "Application") and e.get("name")
        ]
        if inner:
            path = " › ".join(_truncate(e["name"], 60) for e in inner)
            print(f"        {DIM}{ITALIC}{path}{RESET}")

        self._maybe_print_stats()

    def _maybe_print_stats(self):
        """Print a stats summary every STATS_INTERVAL seconds."""
        now = time.time()
        if now - self._last_stats < STATS_INTERVAL:
            return
        self._last_stats = now
        elapsed = int(now - self._start_time)
        mins, secs = divmod(elapsed, 60)

        counts = "  ".join(f"{k}:{v}" for k, v in sorted(self._type_counts.items()))
        print(
            f"\n{DIM}── stats ({mins}m{secs}s) ── "
            f"total: {self._event_count}  {counts}{RESET}\n"
        )
