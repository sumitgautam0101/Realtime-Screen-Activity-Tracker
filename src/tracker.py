"""
Event Tracker — pynput listener that assembles raw input into semantic events.

Runs pynput on its own OS thread (required by pynput). Raw key/mouse callbacks
are turned into high-level events: CLICK, DOUBLE_CLICK, DRAG, SCROLL, HOVER,
TYPE, KEY, SHORTCUT.  Each event is pushed to a queue for the context pipeline.

This module never blocks and never does any UI-automation queries.
"""

import sys
import time
import threading
import queue
from pynput import mouse, keyboard

from config import (
    DOUBLE_CLICK_MS, DOUBLE_CLICK_PX, DRAG_THRESHOLD_PX,
    HOVER_THRESHOLD_PX, TYPING_FLUSH_S, SCROLL_GROUP_S,
    KEY_REPEAT_GROUP_S,
)
from constants import SHORTCUT_LABELS

IS_MAC = sys.platform == "darwin"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _pixel_dist(a, b):
    """Manhattan distance between two (x, y) tuples."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _modifier_name(key):
    """Return a canonical modifier string, or None if key is not a modifier."""
    try:
        if key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            return "ctrl"
        if key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
            return "shift"
        if key in (keyboard.Key.alt_l, keyboard.Key.alt_r, keyboard.Key.alt_gr):
            return "alt"
        if key in (keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r):
            # On macOS Cmd is the primary modifier (equivalent to Ctrl on Windows).
            # We map it to "cmd" so shortcut labels can use "cmd+c" etc.
            return "cmd" if IS_MAC else "win"
    except Exception:
        pass
    return None


def _key_label(key):
    """Return a printable string for any pynput key."""
    try:
        # Regular character key
        if hasattr(key, "char") and key.char is not None:
            return key.char
        # Special / named key
        return key.name
    except AttributeError:
        return str(key)


# ---------------------------------------------------------------------------
# Event Tracker
# ---------------------------------------------------------------------------

class EventTracker:
    """
    Listens for all keyboard and mouse input via pynput and emits semantic
    events to an output queue.

    Each event is a dict:
        {
            "type":      str,   # CLICK | DOUBLE_CLICK | DRAG | SCROLL | HOVER
                                # TYPE | KEY | SHORTCUT
            "timestamp": float, # time.time()
            "x":         int,   # screen x  (None for keyboard-only events)
            "y":         int,   # screen y
            "detail":    str,   # human-readable detail
            "button":    str,   # "left" / "right" / "middle" (mouse events)
        }
    """

    def __init__(self, event_queue: queue.Queue):
        self._q = event_queue

        # --- mouse state ---
        self._pressed_btn    = None       # which button is currently held
        self._press_pos      = (0, 0)     # where button was pressed
        self._press_time     = 0.0
        self._dragging       = False
        self._last_click_pos = (0, 0)     # for double-click detection
        self._last_click_time = 0.0

        # --- hover state ---
        self._last_hover_pos = (0, 0)

        # --- scroll grouping state ---
        self._scroll_count   = 0          # accumulated ticks in current group
        self._scroll_dir     = None       # "up" or "down"
        self._scroll_pos     = (0, 0)     # position of first scroll in group
        self._scroll_timer   = None       # threading.Timer for flush
        self._scroll_lock    = threading.Lock()

        # --- keyboard state ---
        self._active_mods    = set()      # currently held modifier names
        self._type_buf       = []         # characters waiting to be flushed
        self._type_timer     = None       # threading.Timer for flush
        self._type_lock      = threading.Lock()

        # --- key/shortcut repeat grouping state ---
        self._repeat_type    = None       # "KEY" or "SHORTCUT"
        self._repeat_detail  = None       # detail string of the repeated event
        self._repeat_count   = 0
        self._repeat_pos     = (0, 0)
        self._repeat_timer   = None
        self._repeat_lock    = threading.Lock()

        # --- cursor position (updated on every mouse move) ---
        self._cursor_x = 0
        self._cursor_y = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self):
        """Start the pynput listeners (blocks their thread internally)."""
        mouse_listener = mouse.Listener(
            on_click=self._on_mouse_click,
            on_scroll=self._on_mouse_scroll,
            on_move=self._on_mouse_move,
        )
        key_listener = keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
        )
        mouse_listener.start()
        key_listener.start()
        # Keep this thread alive while listeners run as daemons
        mouse_listener.join()

    # ------------------------------------------------------------------
    # Mouse callbacks
    # ------------------------------------------------------------------

    def _on_mouse_move(self, x, y):
        self._cursor_x, self._cursor_y = x, y

        # Drag detection: button held and moved past threshold
        if self._pressed_btn is not None and not self._dragging:
            if _pixel_dist((x, y), self._press_pos) > DRAG_THRESHOLD_PX:
                self._dragging = True

        # Hover detection: only log when moved far enough
        if self._pressed_btn is None:
            if _pixel_dist((x, y), self._last_hover_pos) > HOVER_THRESHOLD_PX:
                self._last_hover_pos = (x, y)
                self._emit("HOVER", x=x, y=y, detail="Moved cursor")

    def _on_mouse_click(self, x, y, button, pressed):
        btn_name = button.name  # "left", "right", "middle"

        if pressed:
            # Record press state
            self._pressed_btn = btn_name
            self._press_pos   = (x, y)
            self._press_time  = time.time()
            self._dragging    = False
        else:
            # Release
            if self._dragging:
                # Drag ended
                dx = x - self._press_pos[0]
                dy = y - self._press_pos[1]
                self._emit(
                    "DRAG", x=x, y=y, button=btn_name,
                    detail=f"Dragged {btn_name} ({int(dx):+d}, {int(dy):+d})",
                )
            else:
                # Was it a double-click?
                now = time.time()
                gap_ms = (now - self._last_click_time) * 1000
                near = _pixel_dist((x, y), self._last_click_pos) <= DOUBLE_CLICK_PX

                if gap_ms <= DOUBLE_CLICK_MS and near:
                    self._emit(
                        "DOUBLE_CLICK", x=x, y=y, button=btn_name,
                        detail=f"Double-clicked {btn_name}",
                    )
                    # Reset so a third click starts fresh
                    self._last_click_time = 0.0
                else:
                    self._emit(
                        "CLICK", x=x, y=y, button=btn_name,
                        detail=f"Clicked {btn_name}",
                    )
                    self._last_click_pos  = (x, y)
                    self._last_click_time = now

            self._pressed_btn = None
            self._dragging    = False

    def _on_mouse_scroll(self, x, y, dx, dy):
        direction = "up" if dy > 0 else "down"
        self._accumulate_scroll(x, y, direction, abs(dy))

    # ------------------------------------------------------------------
    # Scroll grouping
    # ------------------------------------------------------------------

    def _accumulate_scroll(self, x, y, direction, ticks):
        """Accumulate scroll ticks; flush as one event after SCROLL_GROUP_S idle."""
        with self._scroll_lock:
            # Direction changed → flush previous group first
            if self._scroll_dir is not None and direction != self._scroll_dir:
                self._flush_scroll_locked()

            if self._scroll_count == 0:
                self._scroll_pos = (x, y)
            self._scroll_dir    = direction
            self._scroll_count += ticks

            if self._scroll_timer is not None:
                self._scroll_timer.cancel()
            self._scroll_timer = threading.Timer(SCROLL_GROUP_S, self._flush_scroll)
            self._scroll_timer.daemon = True
            self._scroll_timer.start()

    def _flush_scroll(self):
        with self._scroll_lock:
            self._flush_scroll_locked()

    def _flush_scroll_locked(self):
        """Emit one grouped SCROLL event. Must be called with _scroll_lock held."""
        if self._scroll_count == 0:
            return
        count = self._scroll_count
        direction = self._scroll_dir
        x, y = self._scroll_pos
        self._scroll_count = 0
        self._scroll_dir   = None
        if self._scroll_timer is not None:
            self._scroll_timer.cancel()
            self._scroll_timer = None

        self._emit(
            "SCROLL", x=x, y=y,
            detail=f"Scrolled {count}x {direction}",
        )

    # ------------------------------------------------------------------
    # Keyboard callbacks
    # ------------------------------------------------------------------

    def _on_key_press(self, key):
        mod = _modifier_name(key)
        if mod:
            self._active_mods.add(mod)
            return

        label = _key_label(key)

        # Check for shortcut (modifier + key)
        if self._active_mods:
            combo = "+".join(sorted(self._active_mods)) + "+" + label.lower()
            semantic = SHORTCUT_LABELS.get(combo, combo)
            self._flush_typing()
            self._accumulate_repeat("SHORTCUT", semantic)
            return

        # Special keys (non-printable, non-modifier)
        if hasattr(key, "name"):
            self._flush_typing()
            self._accumulate_repeat("KEY", f"Pressed {key.name}")
            return

        # Regular character → accumulate into typing buffer
        if hasattr(key, "char") and key.char is not None:
            self._accumulate_char(key.char)

    def _on_key_release(self, key):
        mod = _modifier_name(key)
        if mod:
            self._active_mods.discard(mod)

    # ------------------------------------------------------------------
    # Typing assembly
    # ------------------------------------------------------------------

    def _accumulate_char(self, ch):
        """Add a character to the typing buffer and reset the flush timer."""
        with self._type_lock:
            self._type_buf.append(ch)
            if self._type_timer is not None:
                self._type_timer.cancel()
            self._type_timer = threading.Timer(TYPING_FLUSH_S, self._flush_typing)
            self._type_timer.daemon = True
            self._type_timer.start()

    def _flush_typing(self):
        """Emit a single TYPE event for accumulated characters."""
        with self._type_lock:
            if not self._type_buf:
                return
            text = "".join(self._type_buf)
            self._type_buf.clear()
            if self._type_timer is not None:
                self._type_timer.cancel()
                self._type_timer = None

        self._emit(
            "TYPE",
            x=self._cursor_x, y=self._cursor_y,
            detail=f'Typed "{text}"',
        )

    # ------------------------------------------------------------------
    # Key / shortcut repeat grouping
    # ------------------------------------------------------------------

    def _accumulate_repeat(self, event_type, detail):
        """Accumulate repeated key/shortcut presses; flush after KEY_REPEAT_GROUP_S idle."""
        with self._repeat_lock:
            # Different key/shortcut → flush previous group first
            if self._repeat_detail is not None and (
                event_type != self._repeat_type or detail != self._repeat_detail
            ):
                self._flush_repeat_locked()

            if self._repeat_count == 0:
                self._repeat_pos = (self._cursor_x, self._cursor_y)
            self._repeat_type    = event_type
            self._repeat_detail  = detail
            self._repeat_count  += 1

            if self._repeat_timer is not None:
                self._repeat_timer.cancel()
            self._repeat_timer = threading.Timer(KEY_REPEAT_GROUP_S, self._flush_repeat)
            self._repeat_timer.daemon = True
            self._repeat_timer.start()

    def _flush_repeat(self):
        with self._repeat_lock:
            self._flush_repeat_locked()

    def _flush_repeat_locked(self):
        """Emit one grouped KEY/SHORTCUT event. Must be called with _repeat_lock held."""
        if self._repeat_count == 0:
            return
        count = self._repeat_count
        etype = self._repeat_type
        detail = self._repeat_detail
        x, y = self._repeat_pos
        self._repeat_count  = 0
        self._repeat_type   = None
        self._repeat_detail = None
        if self._repeat_timer is not None:
            self._repeat_timer.cancel()
            self._repeat_timer = None

        if count > 1:
            detail = f"{detail} x{count}"
        self._emit(etype, x=x, y=y, detail=detail)

    # ------------------------------------------------------------------
    # Emit
    # ------------------------------------------------------------------

    def _emit(self, event_type, x=None, y=None, button=None, detail=""):
        event = {
            "type":      event_type,
            "timestamp": time.time(),
            "x":         x,
            "y":         y,
            "button":    button,
            "detail":    detail,
        }
        self._q.put(event)
