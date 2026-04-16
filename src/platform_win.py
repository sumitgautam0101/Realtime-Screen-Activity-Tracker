"""
Windows platform backend — Win32 + UIA implementations.

Provides: monitor enumeration, app/window lookup from screen point,
accessibility element inspection, and browser URL extraction.
"""

import ctypes
import ctypes.wintypes
from urllib.parse import urlparse

import psutil
import comtypes
import comtypes.client

from constants import APP_NAME_MAP, BROWSER_PROCESSES

# ---------------------------------------------------------------------------
# Win32 handles
# ---------------------------------------------------------------------------
user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi

DWMWA_EXTENDED_FRAME_BOUNDS = 9
GA_ROOT = 2


# ---------------------------------------------------------------------------
# Win32 structs
# ---------------------------------------------------------------------------

class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize",    ctypes.c_uint),
        ("rcMonitor", ctypes.wintypes.RECT),
        ("rcWork",    ctypes.wintypes.RECT),
        ("dwFlags",   ctypes.c_uint),
    ]


# ---------------------------------------------------------------------------
# UIA bootstrap
# ---------------------------------------------------------------------------

def init_uia():
    """Create the UIA COM object. Returns (uia, available)."""
    try:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import IUIAutomation, CUIAutomation
        uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
        return uia, True
    except Exception:
        return None, False


# ---------------------------------------------------------------------------
# Platform init / teardown (called from main.py)
# ---------------------------------------------------------------------------

def platform_init():
    """DPI awareness + COM init on the main thread."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    # Widen console buffer
    try:
        import shutil
        cols = max(shutil.get_terminal_size().columns, 200)
        ctypes.windll.kernel32.SetConsoleScreenBufferSize(
            ctypes.windll.kernel32.GetStdHandle(-11),
            ctypes.c_uint32(cols | (9999 << 16)),
        )
    except Exception:
        pass

    # Enable ANSI escape sequences
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        kernel32.GetConsoleMode(handle, ctypes.byref(mode))
        kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass

    comtypes.CoInitialize()


def platform_teardown():
    """Release COM."""
    comtypes.CoUninitialize()


# ---------------------------------------------------------------------------
# Monitor enumeration
# ---------------------------------------------------------------------------

def enumerate_monitors():
    """Return list of monitor dicts (primary first, then left-to-right)."""
    handles = []

    def _cb(hmon, hdc, lprect, lparam):
        handles.append(hmon)
        return 1

    CB_TYPE = ctypes.WINFUNCTYPE(
        ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.POINTER(ctypes.wintypes.RECT), ctypes.c_void_p,
    )
    user32.EnumDisplayMonitors(None, None, CB_TYPE(_cb), 0)

    monitors = []
    for hmon in handles:
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            continue
        r = mi.rcMonitor
        is_primary = bool(mi.dwFlags & 1)
        monitors.append({
            "handle":     hmon,
            "left":       r.left,
            "top":        r.top,
            "width":      r.right - r.left,
            "height":     r.bottom - r.top,
            "is_primary": is_primary,
        })

    monitors.sort(key=lambda m: (0 if m["is_primary"] else 1, m["left"], m["top"]))
    return monitors


# ---------------------------------------------------------------------------
# App name from point
# ---------------------------------------------------------------------------

def app_name_from_point(x, y):
    """Resolve the app under screen point (x, y). Returns (friendly_name, raw_process)."""
    pt = ctypes.wintypes.POINT(x, y)
    hwnd = user32.WindowFromPoint(pt)
    if not hwnd:
        return "", ""
    return _app_name_from_hwnd(hwnd)


def _app_name_from_hwnd(hwnd):
    try:
        root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
        pid = ctypes.c_uint(0)
        user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
        if not pid.value:
            return "", ""
        proc = psutil.Process(pid.value)
        raw = proc.name().lower().replace(".exe", "")
        for key, label in APP_NAME_MAP.items():
            if key in raw:
                return label, raw
        return raw.title(), raw
    except Exception:
        return "", ""


# ---------------------------------------------------------------------------
# Window size from point
# ---------------------------------------------------------------------------

def window_size_from_point(x, y):
    """Return (width, height) of the top-level window under (x, y)."""
    pt = ctypes.wintypes.POINT(x, y)
    hwnd = user32.WindowFromPoint(pt)
    if not hwnd:
        return None, None
    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    rect = ctypes.wintypes.RECT()
    try:
        dwmapi.DwmGetWindowAttribute(
            root, DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect), ctypes.sizeof(rect),
        )
    except Exception:
        user32.GetWindowRect(root, ctypes.byref(rect))
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    return (w, h) if w > 0 and h > 0 else (None, None)


# ---------------------------------------------------------------------------
# UIA helpers
# ---------------------------------------------------------------------------

def _uia_str(val):
    if val is None:
        return ""
    try:
        return str(val).strip()
    except Exception:
        return ""


def element_at_point(uia, x, y):
    """Return a UIA element at (x, y), or None."""
    try:
        return uia.ElementFromPoint(ctypes.wintypes.POINT(x, y))
    except Exception:
        return None


def element_label(el):
    """Return (type_str, name_str, help_str) for one UIA element."""
    type_str = ""
    try:
        type_str = _uia_str(el.CurrentLocalizedControlType).capitalize()
    except Exception:
        pass

    name_str = ""
    try:
        name_str = _uia_str(el.CurrentName)
    except Exception:
        pass

    # Try full window text via Win32 handle
    try:
        hwnd = el.CurrentNativeWindowHandle
        if hwnd and hwnd != 0:
            buf = ctypes.create_unicode_buffer(1024)
            user32.GetWindowTextW(hwnd, buf, 1024)
            full = buf.value.strip()
            if full and len(full) >= len(name_str):
                name_str = full
    except Exception:
        pass

    # Try ValuePattern for truncated names
    if not name_str or name_str.endswith("…") or name_str.endswith("..."):
        try:
            vp = el.GetCurrentPattern(10002)  # UIA_ValuePatternId
            if vp:
                from comtypes.gen.UIAutomationClient import IUIAutomationValuePattern
                vp2 = vp.QueryInterface(IUIAutomationValuePattern)
                val = _uia_str(vp2.CurrentValue)
                if val and len(val) > len(name_str):
                    name_str = val
        except Exception:
            pass

    help_str = ""
    for attr in ("CurrentHelpText", "CurrentItemStatus"):
        try:
            v = _uia_str(getattr(el, attr))
            if v and v != name_str:
                help_str = v
                break
        except Exception:
            pass

    return type_str, name_str, help_str


def build_hierarchy(el, uia, app_name, monitor_label, window_size, x=None, y=None):
    """Walk from el up to root, collecting labels. Returns list of dicts (outermost first)."""
    MAX_UIA = 6
    chain = []
    seen = set()

    if monitor_label:
        chain.append({"type": "Pane", "name": monitor_label, "help": ""})
        seen.add(monitor_label)

    if app_name:
        app_label = f"{app_name} - {window_size}" if window_size else app_name
        chain.append({"type": "Application", "name": app_label, "help": ""})
        seen.add(app_label)

    uia_chain = []
    current = el
    while current is not None and len(uia_chain) < MAX_UIA:
        try:
            type_str, name_str, help_str = element_label(current)
            label_text = name_str or help_str
            is_desktop = type_str.lower() == "pane" and name_str.startswith("Desktop ")
            is_internal_uri = any(
                name_str.startswith(p)
                for p in ("vscode-webview://", "chrome-extension://", "moz-extension://")
            )
            if label_text and label_text not in seen and not is_desktop and not is_internal_uri:
                seen.add(label_text)
                uia_chain.append({"type": type_str, "name": name_str, "help": help_str})

            parent = uia.ControlViewWalker.GetParentElement(current)
            if parent is None:
                break
            rid = list(parent.GetRuntimeId())
            if len(rid) <= 1:
                break
            current = parent
        except Exception:
            break

    uia_chain.reverse()
    chain.extend(uia_chain)
    return chain


# ---------------------------------------------------------------------------
# URL detection
# ---------------------------------------------------------------------------

def read_browser_url(uia, x, y):
    """Read address bar from browser at (x, y). Returns (url, site, page_label) or Nones."""
    try:
        pt = ctypes.wintypes.POINT(x, y)
        hwnd = user32.WindowFromPoint(pt)
        if not hwnd:
            return None, None, None
        root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd

        pid = ctypes.c_uint(0)
        user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
        if not pid.value:
            return None, None, None
        proc_name = psutil.Process(pid.value).name().lower().replace(".exe", "")
        is_browser = any(b in proc_name for b in BROWSER_PROCESSES)
        if not is_browser:
            return None, None, None

        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(root, buf, 512)
        window_title = buf.value.strip()

        root_el = uia.ElementFromHandle(root)
        if root_el is None:
            return None, None, _page_label_from_title(window_title, proc_name)

        cond = uia.CreatePropertyCondition(30003, 50004)
        edit_el = root_el.FindFirst(4, cond)

        url = None
        if edit_el is not None:
            try:
                vp = edit_el.GetCurrentPattern(10002)
                if vp:
                    from comtypes.gen.UIAutomationClient import IUIAutomationValuePattern
                    vp2 = vp.QueryInterface(IUIAutomationValuePattern)
                    val = _uia_str(vp2.CurrentValue)
                    if val and ("." in val or "/" in val):
                        url = val if val.startswith("http") else f"https://{val}"
            except Exception:
                pass
            if not url:
                try:
                    name = _uia_str(edit_el.CurrentName)
                    if name and ("." in name or "/" in name):
                        url = name if name.startswith("http") else f"https://{name}"
                except Exception:
                    pass

        if url:
            site = _extract_domain(url)
            page_label = _page_label_from_title(window_title, proc_name)
            return url, site, page_label

        return None, None, _page_label_from_title(window_title, proc_name)

    except Exception:
        return None, None, None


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
    ]
    label = title
    for s in suffixes:
        if label.endswith(s):
            label = label[: -len(s)]
            break
    return label.strip() or None
