"""
Context Pipeline — enriches raw events with screen context.

For every event that has screen coordinates, three tiers are tried in order:

  Tier 1 — Accessibility tree (element at the click point)
  Tier 2 — Desktop & application context (monitor, window bounds)
  Tier 3 — URL detection (browser address bar)

Platform-specific work is delegated to platform_win or platform_mac.
On Windows, this module must run on a COM-initialized thread.
"""

import sys
import time

from config import APP_CACHE_TTL_S, URL_CACHE_TTL_S

# ---------------------------------------------------------------------------
# Import the correct platform backend
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    import platform_win as plat
elif sys.platform == "darwin":
    import platform_mac as plat
else:
    raise RuntimeError(f"Unsupported platform: {sys.platform}")


# ---------------------------------------------------------------------------
# Monitor helper (shared)
# ---------------------------------------------------------------------------

def _monitor_at(monitors, x, y):
    """Return (1-based index, monitor_dict) for the monitor containing (x, y)."""
    for i, m in enumerate(monitors):
        if (m["left"] <= x < m["left"] + m["width"] and
                m["top"] <= y < m["top"] + m["height"]):
            return i + 1, m
    if monitors:
        return 1, monitors[0]
    return None, None


# ---------------------------------------------------------------------------
# Context Pipeline
# ---------------------------------------------------------------------------

class ContextPipeline:
    """
    Enriches events with screen context. On Windows, must be used from a
    COM-initialized thread. Call enrich(event) for each event.

    Adds to the event dict:
        monitor_id, monitor_dimensions, app_name, window_size,
        element_name, element_type, element_help, hierarchy,
        url, site, page_label, label_source
    """

    def __init__(self):
        self._uia, self._uia_ok = plat.init_uia()
        self._monitors = plat.enumerate_monitors()

        # Caches
        self._app_cache = ("", "", 0.0)       # (name, raw, timestamp)
        self._url_cache = (None, None, None, 0.0)  # (url, site, label, timestamp)

    def enrich(self, event):
        """Add context fields to an event dict in-place and return it."""
        x, y = event.get("x"), event.get("y")

        # Defaults
        event.update({
            "monitor_id":         None,
            "monitor_dimensions": None,
            "app_name":           None,
            "window_size":        None,
            "element_name":       None,
            "element_type":       None,
            "element_help":       None,
            "hierarchy":          [],
            "url":                None,
            "site":               None,
            "page_label":         None,
            "label_source":       "?",
        })

        if x is None or y is None:
            return event

        # --- Tier 2: Monitor & window context ---
        idx, mon = _monitor_at(self._monitors, x, y)
        if mon:
            event["monitor_id"]         = idx
            event["monitor_dimensions"] = f"{mon['width']}x{mon['height']}"

        # App name (cached)
        now = time.time()
        if now - self._app_cache[2] > APP_CACHE_TTL_S:
            name, raw = plat.app_name_from_point(x, y)
            self._app_cache = (name, raw, now)
        else:
            name, raw = self._app_cache[0], self._app_cache[1]
        event["app_name"] = name

        # Window size
        ww, wh = plat.window_size_from_point(x, y)
        event["window_size"] = f"{ww}x{wh}px" if ww else None

        # --- Tier 1: Accessibility tree ---
        monitor_label = (
            f"Desktop {idx} - {mon['width']}x{mon['height']}px"
            if mon else None
        )

        if self._uia_ok and self._uia:
            try:
                el = plat.element_at_point(self._uia, x, y)
                if el is not None:
                    t, n, h = plat.element_label(el)
                    event["element_type"] = t
                    event["element_name"] = n
                    event["element_help"] = h
                    event["label_source"] = "A"

                    event["hierarchy"] = plat.build_hierarchy(
                        el, self._uia, name, monitor_label,
                        event["window_size"], x=x, y=y,
                    )
            except Exception:
                pass

        # --- Tier 3: URL detection ---
        is_click = event["type"] in ("CLICK", "DOUBLE_CLICK")
        url_fresh = (now - self._url_cache[3]) < URL_CACHE_TTL_S

        if is_click or not url_fresh:
            url, site, page_label = plat.read_browser_url(self._uia, x, y)
            self._url_cache = (url, site, page_label, now)
        else:
            url, site, page_label = (
                self._url_cache[0], self._url_cache[1], self._url_cache[2]
            )

        event["url"]        = url
        event["site"]       = site
        event["page_label"] = page_label

        return event
