"""
Phase 1 configuration — all tuneable parameters in one place.
"""

import os

# ---------------------------------------------------------------------------
# Debug / display
# ---------------------------------------------------------------------------
DEBUG = True          # True = print events to terminal
STATS_INTERVAL = 30   # seconds between stats lines

# ---------------------------------------------------------------------------
# Event detection thresholds
# ---------------------------------------------------------------------------
DOUBLE_CLICK_MS   = 300    # max gap between two clicks to count as double-click
DOUBLE_CLICK_PX   = 10     # max pixel drift between the two clicks
DRAG_THRESHOLD_PX = 20     # movement while button held to switch from click → drag
HOVER_THRESHOLD_PX = 80    # min movement before logging a new hover event
TYPING_FLUSH_S    = 3.0    # seconds of silence before flushing the typing buffer
SCROLL_GROUP_S    = 0.5    # seconds to accumulate scroll ticks into one event
KEY_REPEAT_GROUP_S = 0.5   # seconds to accumulate repeated key/shortcut presses

# ---------------------------------------------------------------------------
# Caching
# ---------------------------------------------------------------------------
APP_CACHE_TTL_S = 0.5      # seconds to cache app name lookups
URL_CACHE_TTL_S = 0.5      # seconds to skip re-reading URL on scroll/keyboard

# ---------------------------------------------------------------------------
# Perception system
# ---------------------------------------------------------------------------
LLM_PERCEPTION_ENABLED = True        # True = run LLM-based perception loop
                                     # False = skip perception, only collect raw events
PERCEPTION_MIN_FLUSH_S = 5.0         # shortest flush interval (busy activity)
PERCEPTION_MAX_FLUSH_S = 10.0        # longest flush interval (idle / few events)
PERCEPTION_BUSY_THRESHOLD = 8        # events per interval to count as "busy"

# ---------------------------------------------------------------------------
# LLM — active provider & provider definitions
# ---------------------------------------------------------------------------
ACTIVE_PROVIDER = "ollama"

PROVIDERS = {
    "ollama": {
        "model": "ollama/gemma3:1b",
        "api_base": "http://localhost:11434",
        "api_key": None,
    },
    "lmstudio": {
        "model": "openai/gemma-3-4b",
        "api_base": "http://localhost:1234/v1",
        "api_key": "sk-lm-lWEtpTKm:HJYIHrJOj33M0wrgRqgF",
    },
    "openai": {
        "model": "gpt-4o-mini",
        "api_base": None,
        "api_key": os.environ.get("OPENAI_API_KEY"),
    },
    "anthropic": {
        "model": "claude-sonnet-4-20250514",
        "api_base": None,
        "api_key": os.environ.get("ANTHROPIC_API_KEY"),
    },
}

# ---------------------------------------------------------------------------
# LLM defaults
# ---------------------------------------------------------------------------
LLM_MAX_TOKENS = 64
LLM_TEMPERATURE = 1
