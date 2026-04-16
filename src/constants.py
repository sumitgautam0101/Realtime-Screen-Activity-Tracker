"""
Phase 1 constants — shortcut labels, browser list, app name map.

On macOS, Cmd is the primary modifier. The tracker emits "cmd" for the Cmd key
on Mac and "ctrl" for Ctrl, so both sets of shortcuts are included here.
"""

import sys

# ---------------------------------------------------------------------------
# Shortcut → human-readable label
# ---------------------------------------------------------------------------

# Windows / Linux shortcuts (ctrl-based)
_SHORTCUTS_WIN = {
    # Clipboard
    "ctrl+c":       "Copied text",
    "ctrl+x":       "Cut text",
    "ctrl+v":       "Pasted text",

    # Undo / redo
    "ctrl+z":       "Undo",
    "ctrl+y":       "Redo",
    "ctrl+shift+z": "Redo",

    # File operations
    "ctrl+s":       "Saved file",
    "ctrl+shift+s": "Save As",
    "ctrl+o":       "Opened file",
    "ctrl+n":       "New file / window",
    "ctrl+w":       "Closed tab",
    "ctrl+shift+t": "Reopened closed tab",

    # Navigation
    "ctrl+t":       "New tab",
    "ctrl+tab":     "Next tab",
    "ctrl+shift+tab": "Previous tab",
    "alt+tab":      "Switched app",
    "alt+f4":       "Closed window",
    "ctrl+l":       "Focused address bar",
    "ctrl+r":       "Refreshed page",
    "ctrl+f":       "Find / search",
    "ctrl+h":       "Find & replace",
    "ctrl+g":       "Go to line",

    # Selection
    "ctrl+a":       "Selected all",
    "ctrl+d":       "Selected word / duplicate line",
    "ctrl+shift+k": "Deleted line",

    # View
    "ctrl++":       "Zoomed in",
    "ctrl+-":       "Zoomed out",
    "ctrl+0":       "Reset zoom",
    "f11":          "Toggled fullscreen",

    # System
    "win+d":        "Show desktop",
    "win+e":        "Opened File Explorer",
    "win+l":        "Locked screen",
    "win+tab":      "Task view",
    "ctrl+shift+esc": "Opened Task Manager",
    "alt+enter":    "Properties / fullscreen toggle",
    "ctrl+shift+p": "Command palette",
    "ctrl+`":       "Toggle terminal",

    # Print / misc
    "ctrl+p":       "Print",
    "ctrl+shift+i": "Developer tools",
    "ctrl+shift+j": "Console",
}

# macOS shortcuts (cmd-based)
_SHORTCUTS_MAC = {
    # Clipboard
    "cmd+c":        "Copied text",
    "cmd+x":        "Cut text",
    "cmd+v":        "Pasted text",

    # Undo / redo
    "cmd+z":        "Undo",
    "cmd+shift+z":  "Redo",

    # File operations
    "cmd+s":        "Saved file",
    "cmd+shift+s":  "Save As",
    "cmd+o":        "Opened file",
    "cmd+n":        "New file / window",
    "cmd+w":        "Closed tab",
    "cmd+shift+t":  "Reopened closed tab",
    "cmd+q":        "Quit application",

    # Navigation
    "cmd+t":        "New tab",
    "ctrl+tab":     "Next tab",
    "ctrl+shift+tab": "Previous tab",
    "cmd+tab":      "Switched app",
    "cmd+l":        "Focused address bar",
    "cmd+r":        "Refreshed page",
    "cmd+f":        "Find / search",
    "cmd+alt+f":    "Find & replace",
    "cmd+g":        "Find next",

    # Selection
    "cmd+a":        "Selected all",
    "cmd+d":        "Selected word / duplicate line",
    "cmd+shift+k":  "Deleted line",

    # View
    "cmd++":        "Zoomed in",
    "cmd+-":        "Zoomed out",
    "cmd+0":        "Reset zoom",
    "ctrl+cmd+f":   "Toggled fullscreen",

    # System
    "cmd+shift+3":  "Screenshot (full)",
    "cmd+shift+4":  "Screenshot (selection)",
    "cmd+shift+5":  "Screenshot / screen record",
    "cmd+space":    "Spotlight",
    "ctrl+cmd+q":   "Locked screen",
    "cmd+alt+esc":  "Force Quit menu",
    "cmd+shift+p":  "Command palette",
    "cmd+`":        "Toggle terminal",

    # Print / misc
    "cmd+p":        "Print",
    "cmd+alt+i":    "Developer tools",
    "cmd+alt+j":    "Console",
}

SHORTCUT_LABELS = _SHORTCUTS_MAC if sys.platform == "darwin" else _SHORTCUTS_WIN

# ---------------------------------------------------------------------------
# Known browsers (lowercase process names without .exe / .app)
# ---------------------------------------------------------------------------
BROWSER_PROCESSES = {
    "chrome", "firefox", "msedge", "brave", "safari",
    "opera", "arc", "vivaldi", "chromium",
    # macOS bundle names
    "google chrome", "mozilla firefox", "microsoft edge",
}

# ---------------------------------------------------------------------------
# App name display map (process stem → friendly name)
# ---------------------------------------------------------------------------
APP_NAME_MAP = {
    "chrome":          "Chrome",
    "google chrome":   "Chrome",
    "firefox":         "Firefox",
    "mozilla firefox": "Firefox",
    "msedge":          "Edge",
    "microsoft edge":  "Edge",
    "brave":           "Brave",
    "safari":          "Safari",
    "opera":           "Opera",
    "arc":             "Arc",
    "code":            "VS Code",
    "visual studio code": "VS Code",
    "cursor":          "Cursor",
    "slack":           "Slack",
    "discord":         "Discord",
    "notion":          "Notion",
    "zoom":            "Zoom",
    "zoom.us":         "Zoom",
    "wt":              "Windows Terminal",
    "windowsterminal": "Windows Terminal",
    "terminal":        "Terminal",
    "iterm2":          "iTerm2",
    "iterm":           "iTerm2",
    "explorer":        "File Explorer",
    "finder":          "Finder",
    "figma":           "Figma",
    "spotify":         "Spotify",
    "obsidian":        "Obsidian",
    "postman":         "Postman",
    "powershell":      "PowerShell",
    "notepad":         "Notepad",
    "textedit":        "TextEdit",
    "winword":         "Word",
    "excel":           "Excel",
    "powerpnt":        "PowerPoint",
    "outlook":         "Outlook",
    "teams":           "Teams",
    "messages":        "Messages",
    "mail":            "Mail",
    "preview":         "Preview",
    "notes":           "Notes",
    "pages":           "Pages",
    "numbers":         "Numbers",
    "keynote":         "Keynote",
    "xcode":           "Xcode",
    "activity monitor": "Activity Monitor",
}
