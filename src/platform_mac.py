"""
macOS platform backend — Quartz + Accessibility API implementations.

Provides: monitor enumeration, app/window lookup from screen point,
accessibility element inspection, and browser URL extraction.

Requires: pyobjc-framework-Cocoa, pyobjc-framework-Quartz,
          pyobjc-framework-ApplicationServices
"""

import subprocess
from urllib.parse import urlparse

import psutil

try:
    import Quartz
    from AppKit import NSWorkspace, NSScreen, NSRunningApplication
    from ApplicationServices import (
        AXUIElementCreateSystemWide,
        AXUIElementCreateApplication,
        AXUIElementCopyElementAtPosition,
        AXUIElementCopyAttributeValue,
        AXUIElementCopyAttributeNames,
    )
    _HAS_PYOBJC = True
except ImportError:
    _HAS_PYOBJC = False

from constants import APP_NAME_MAP, BROWSER_PROCESSES


# ---------------------------------------------------------------------------
# Accessibility constants
# ---------------------------------------------------------------------------

# AXError success
AX_OK = 0


# ---------------------------------------------------------------------------
# Platform init / teardown
# ---------------------------------------------------------------------------

def platform_init():
    """macOS needs no special init (no COM, DPI is native)."""
    if not _HAS_PYOBJC:
        print("  WARNING: pyobjc not installed. Run:")
        print("    pip install pyobjc-framework-Cocoa pyobjc-framework-Quartz pyobjc-framework-ApplicationServices")
        print("  Accessibility features will be unavailable.\n")


def platform_teardown():
    """Nothing to clean up on macOS."""
    pass


# ---------------------------------------------------------------------------
# UIA-equivalent init (Accessibility)
# ---------------------------------------------------------------------------

def init_uia():
    """
    Create the system-wide accessibility element (macOS equivalent of UIA).
    Returns (ax_system_wide, available).
    """
    if not _HAS_PYOBJC:
        return None, False
    try:
        system_wide = AXUIElementCreateSystemWide()
        return system_wide, True
    except Exception:
        return None, False


# ---------------------------------------------------------------------------
# Monitor enumeration
# ---------------------------------------------------------------------------

def enumerate_monitors():
    """Return list of monitor dicts (primary first, then left-to-right)."""
    monitors = []

    if not _HAS_PYOBJC:
        return monitors

    try:
        for i, screen in enumerate(NSScreen.screens()):
            frame = screen.frame()
            is_primary = (i == 0)  # NSScreen.screens()[0] is always the primary
            monitors.append({
                "handle":     i,
                "left":       int(frame.origin.x),
                "top":        int(frame.origin.y),
                "width":      int(frame.size.width),
                "height":     int(frame.size.height),
                "is_primary": is_primary,
            })
    except Exception:
        pass

    monitors.sort(key=lambda m: (0 if m["is_primary"] else 1, m["left"], m["top"]))
    return monitors


# ---------------------------------------------------------------------------
# App name from point
# ---------------------------------------------------------------------------

def _window_info_at_point(x, y):
    """Return the CGWindowList entry dict for the window under (x, y), or None."""
    if not _HAS_PYOBJC:
        return None
    try:
        window_list = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        )
        for win in window_list:
            bounds = win.get("kCGWindowBounds", {})
            wx = bounds.get("X", 0)
            wy = bounds.get("Y", 0)
            ww = bounds.get("Width", 0)
            wh = bounds.get("Height", 0)
            if wx <= x < wx + ww and wy <= y < wy + wh:
                return win
    except Exception:
        pass
    return None


def app_name_from_point(x, y):
    """Resolve the app under screen point (x, y). Returns (friendly_name, raw_process)."""
    win = _window_info_at_point(x, y)
    if not win:
        return "", ""
    pid = win.get("kCGWindowOwnerPID", 0)
    owner = win.get("kCGWindowOwnerName", "")
    if pid:
        return _resolve_app_name(pid, owner)
    return "", ""


def window_title_from_point(x, y):
    """Return the window title (kCGWindowName) for the window under (x, y)."""
    win = _window_info_at_point(x, y)
    if win:
        return win.get("kCGWindowName", "") or ""
    return ""


def _resolve_app_name(pid, owner_name=""):
    """Map a PID to a friendly app name."""
    try:
        proc = psutil.Process(pid)
        raw = proc.name().lower()
        # Strip common macOS suffixes
        for suffix in (".app", " helper", " (renderer)"):
            raw = raw.replace(suffix, "")

        for key, label in APP_NAME_MAP.items():
            if key in raw:
                return label, raw
        # Use the owner name from CGWindowList as it's often cleaner on macOS
        if owner_name:
            return owner_name, raw
        return raw.title(), raw
    except Exception:
        return owner_name or "", ""


# ---------------------------------------------------------------------------
# Window size from point
# ---------------------------------------------------------------------------

def window_size_from_point(x, y):
    """Return (width, height) of the window under (x, y)."""
    if not _HAS_PYOBJC:
        return None, None

    try:
        window_list = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        )

        for win in window_list:
            bounds = win.get("kCGWindowBounds", {})
            wx = bounds.get("X", 0)
            wy = bounds.get("Y", 0)
            ww = bounds.get("Width", 0)
            wh = bounds.get("Height", 0)

            if wx <= x < wx + ww and wy <= y < wy + wh:
                return (int(ww), int(wh)) if ww > 0 and wh > 0 else (None, None)

        return None, None
    except Exception:
        return None, None


# ---------------------------------------------------------------------------
# Accessibility helpers
# ---------------------------------------------------------------------------

def _ax_get(element, attribute):
    """Get a single AX attribute value. Returns value or None."""
    try:
        err, value = AXUIElementCopyAttributeValue(element, attribute, None)
        if err == AX_OK:
            return value
    except Exception:
        pass
    return None


def _ax_get_str(element, attribute):
    """Get a string AX attribute, return empty string on failure."""
    val = _ax_get(element, attribute)
    if val is None:
        return ""
    try:
        return str(val).strip()
    except Exception:
        return ""


def element_at_point(uia, x, y):
    """Return an AX element at (x, y), or None.
    Falls back to the focused element of the frontmost app if hit-test fails
    or returns an element with no useful name."""
    if not _HAS_PYOBJC or uia is None:
        return None

    element = None
    try:
        err, element = AXUIElementCopyElementAtPosition(uia, float(x), float(y), None)
        if err != AX_OK:
            element = None
    except Exception:
        element = None

    # Check if the element has a useful name
    if element is not None:
        _, name, _ = element_label(element)
        if name:
            return element

    # Fallback: get focused element from the app owning the window at (x, y)
    fallback = _focused_element_at_point(x, y)
    return fallback if fallback is not None else element


def _focused_element_at_point(x, y):
    """Get the focused UI element from the app under (x, y)."""
    try:
        win = _window_info_at_point(x, y)
        if not win:
            return None
        pid = win.get("kCGWindowOwnerPID", 0)
        if not pid:
            return None
        app_ref = AXUIElementCreateApplication(pid)
        focused = _ax_get(app_ref, "AXFocusedUIElement")
        return focused
    except Exception:
        return None


def element_label(el):
    """Return (type_str, name_str, help_str) for one AX element."""
    # AXRole → type (e.g., "AXButton" → "Button")
    type_str = _ax_get_str(el, "AXRole")
    if type_str.startswith("AX"):
        type_str = type_str[2:]  # "AXButton" → "Button"

    # AXSubrole gives more detail (e.g., "AXCloseButton", "AXSearchField")
    subrole = _ax_get_str(el, "AXSubrole")
    if subrole:
        if subrole.startswith("AX"):
            subrole = subrole[2:]
        type_str = subrole

    # AXRoleDescription is most human-friendly when available
    role_desc = _ax_get_str(el, "AXRoleDescription")
    if role_desc:
        type_str = role_desc.capitalize()

    # Name: try multiple attributes in priority order
    name_str = _ax_get_str(el, "AXTitle")
    if not name_str:
        name_str = _ax_get_str(el, "AXDescription")
    if not name_str:
        name_str = _ax_get_str(el, "AXLabel")
    if not name_str:
        name_str = _ax_get_str(el, "AXIdentifier")

    # For text fields / inputs, try AXValue
    if not name_str or name_str.endswith("..."):
        val = _ax_get_str(el, "AXValue")
        if val and len(val) > len(name_str):
            name_str = val

    # Help text
    help_str = _ax_get_str(el, "AXHelp")
    if not help_str:
        help_str = _ax_get_str(el, "AXPlaceholderValue")

    return type_str, name_str, help_str


def build_hierarchy(el, uia, app_name, monitor_label, window_size, x=None, y=None):
    """Walk from el up to root via AXParent. Returns list of dicts (outermost first)."""
    MAX_LEVELS = 10
    chain = []
    seen = set()

    if monitor_label:
        chain.append({"type": "Pane", "name": monitor_label, "help": ""})
        seen.add(monitor_label)

    if app_name:
        app_label = f"{app_name} ({window_size})" if window_size else app_name
        chain.append({"type": "Application", "name": app_label, "help": ""})
        seen.add(app_label)

    # Add window title from CGWindowList — this has the document/tab name
    if x is not None and y is not None:
        win_title = window_title_from_point(x, y)
        if win_title and win_title not in seen:
            seen.add(win_title)
            chain.append({"type": "Window", "name": win_title, "help": ""})

    # Walk up the AX tree from the element
    ax_chain = []
    current = el
    for _ in range(MAX_LEVELS):
        if current is None:
            break
        try:
            type_str, name_str, help_str = element_label(current)
            label_text = name_str or help_str

            # Skip internal URIs
            is_internal_uri = name_str and any(
                name_str.startswith(p)
                for p in ("vscode-webview://", "chrome-extension://", "moz-extension://")
            )
            if label_text and label_text not in seen and not is_internal_uri:
                seen.add(label_text)
                ax_chain.append({"type": type_str, "name": name_str, "help": help_str})

            # Walk up
            parent = _ax_get(current, "AXParent")
            if parent is None:
                break
            current = parent
        except Exception:
            break

    ax_chain.reverse()
    chain.extend(ax_chain)
    return chain


# ---------------------------------------------------------------------------
# URL detection
# ---------------------------------------------------------------------------

def read_browser_url(uia, x, y):
    """Read address bar from browser at (x, y). Returns (url, site, page_label) or Nones."""
    if not _HAS_PYOBJC:
        return None, None, None

    try:
        # Find which app owns the window at this point
        window_list = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        )

        target_pid = None
        window_title = ""
        proc_name = ""

        for win in window_list:
            bounds = win.get("kCGWindowBounds", {})
            wx = bounds.get("X", 0)
            wy = bounds.get("Y", 0)
            ww = bounds.get("Width", 0)
            wh = bounds.get("Height", 0)

            if wx <= x < wx + ww and wy <= y < wy + wh:
                target_pid = win.get("kCGWindowOwnerPID", 0)
                window_title = win.get("kCGWindowName", "") or ""
                break

        if not target_pid:
            return None, None, None

        # Check if this is a browser
        try:
            proc_name = psutil.Process(target_pid).name().lower()
            for suffix in (".app", " helper"):
                proc_name = proc_name.replace(suffix, "")
        except Exception:
            return None, None, None

        is_browser = any(b in proc_name for b in BROWSER_PROCESSES)
        if not is_browser:
            return None, None, None

        # Use Accessibility API to find the address bar
        app_ref = AXUIElementCreateApplication(target_pid)
        url = _find_browser_url_ax(app_ref)

        if url:
            site = _extract_domain(url)
            page_label = _page_label_from_title(window_title, proc_name)
            return url, site, page_label

        return None, None, _page_label_from_title(window_title, proc_name)

    except Exception:
        return None, None, None


def _find_browser_url_ax(app_ref):
    """
    Search the accessibility tree of a browser app for the address bar value.
    Browsers typically expose the URL in an AXTextField with AXRoleDescription
    containing 'address' or as AXValue on a toolbar text field.
    """
    try:
        # Get the focused window
        window = _ax_get(app_ref, "AXFocusedWindow")
        if window is None:
            # Try first window
            windows = _ax_get(app_ref, "AXWindows")
            if windows and len(windows) > 0:
                window = windows[0]
            else:
                return None

        # Search for a text field that looks like an address bar
        return _search_for_url_field(window, depth=0)
    except Exception:
        return None


def _search_for_url_field(element, depth=0):
    """Recursively search for a URL-like text field (max depth 8)."""
    if depth > 8:
        return None

    try:
        role = _ax_get_str(element, "AXRole")
        role_desc = _ax_get_str(element, "AXRoleDescription").lower()
        identifier = _ax_get_str(element, "AXIdentifier").lower()

        # Check if this looks like an address bar
        is_address = (
            "address" in role_desc or
            "address" in identifier or
            "url" in identifier or
            "location" in identifier
        )

        if is_address and role in ("AXTextField", "AXComboBox", "AXTextArea"):
            val = _ax_get_str(element, "AXValue")
            if val and ("." in val or "/" in val):
                return val if val.startswith("http") else f"https://{val}"

        # Also check AXToolbar text fields as a fallback
        if role == "AXToolbar":
            children = _ax_get(element, "AXChildren") or []
            for child in children:
                child_role = _ax_get_str(child, "AXRole")
                if child_role in ("AXTextField", "AXComboBox"):
                    val = _ax_get_str(child, "AXValue")
                    if val and ("." in val or "/" in val):
                        return val if val.startswith("http") else f"https://{val}"

        # Recurse into children
        children = _ax_get(element, "AXChildren")
        if children:
            for child in children:
                result = _search_for_url_field(child, depth + 1)
                if result:
                    return result

    except Exception:
        pass

    return None


def _extract_domain(url):
    try:
        return urlparse(url).netloc or None
    except Exception:
        return None


def _page_label_from_title(title, proc_name):
    if not title:
        return None
    suffixes = [
        " - Google Chrome", " - Mozilla Firefox", " - Microsoft Edge",
        " - Brave", " - Opera", " - Arc", " - Vivaldi", " - Safari",
        " – Google Chrome", " – Mozilla Firefox", " – Microsoft Edge",
        " — Safari", " – Safari",
    ]
    label = title
    for s in suffixes:
        if label.endswith(s):
            label = label[: -len(s)]
            break
    return label.strip() or None
