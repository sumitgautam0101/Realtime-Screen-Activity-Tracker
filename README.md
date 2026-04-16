# Realtime Screen Activity Tracker

A lightweight, privacy-first tool that watches your keyboard and mouse input in real time, enriches each event with screen context (active app, UI element, URL), and uses a local or cloud LLM to produce a running one-sentence summary of what you are doing — all stored locally in SQLite.

---

## What it does

| Layer | What happens |
|---|---|
| **Input capture** | `pynput` listens to every mouse and keyboard event and assembles them into semantic events: `CLICK`, `DOUBLE_CLICK`, `DRAG`, `SCROLL`, `HOVER`, `TYPE`, `KEY`, `SHORTCUT` |
| **Context enrichment** | Each event is tagged with the active app, window, UI element (via the Accessibility / UIA tree), and — for browsers — the current URL and page title |
| **Storage** | Every enriched event is written to `src/memory/timeline.db` (SQLite, WAL mode) |
| **Perception** | A background thread batches recent events and sends them to an LLM every 5–10 seconds, asking for a one-sentence summary of what you are doing. Summaries are stored in `src/memory/perception.db` |

---

## How it works — architecture

```
Thread 1 (pynput)          Thread 2 (main / COM)       Thread 3 (perception)
──────────────────         ─────────────────────        ─────────────────────
EventTracker               ContextPipeline              PerceptionLoop
  keyboard listener   →      enrich(event)        →      buffer events
  mouse listener      queue  EventStore.save()           every 5-10 s:
                             EventDisplay.show()           → LLM call
                                                           → PerceptionStore.save()
```

- **Thread 1** is required by `pynput` — it owns the OS input hooks.
- **Thread 2** is the main thread. On Windows it initialises COM (needed for UIA / Accessibility queries) and pulls events from the queue.
- **Thread 3** is a daemon that adapts its flush rate to activity density: busier = shorter interval (down to 5 s), idle = longer interval (up to 10 s).

---

## Requirements

- Python 3.10+
- Windows 10/11 or macOS (Linux is not supported — UIA / Accessibility APIs are OS-specific)

---

## Getting started

### 1. Clone the repo

```bash
git clone https://github.com/your-username/realtime-screen-activity-tracker.git
cd realtime-screen-activity-tracker
```

### 2. Create and activate a virtual environment

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# macOS
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure an LLM provider (see section below)

### 5. Run

```bash
python main.py
```

Press `Ctrl+C` to stop. A summary of stored events is printed on exit.

---

## Configuring LLM providers

All LLM settings live in [config.py](config.py). Set `ACTIVE_PROVIDER` to one of the keys in the `PROVIDERS` dict.

### Ollama (default — fully local, no API key)

1. Install [Ollama](https://ollama.com) and pull a model:

   ```bash
   ollama pull gemma3:1b
   ```

2. Make sure the Ollama server is running (it starts automatically on most installs).

3. In `config.py`:

   ```python
   ACTIVE_PROVIDER = "ollama"

   PROVIDERS = {
       "ollama": {
           "model": "ollama/gemma3:1b",   # change to any model you have pulled
           "api_base": "http://localhost:11434",
           "api_key": None,
       },
       ...
   }
   ```

### LM Studio (fully local, OpenAI-compatible)

1. Download [LM Studio](https://lmstudio.ai), load a model, and start the local server.

2. In `config.py`:

   ```python
   ACTIVE_PROVIDER = "lmstudio"

   PROVIDERS = {
       ...
       "lmstudio": {
           "model": "openai/YOUR-MODEL-NAME",   # must match the model name shown in LM Studio
           "api_base": "http://localhost:1234/v1",
           "api_key": "any-string",             # LM Studio ignores the key but requires one
       },
       ...
   }
   ```

### OpenAI

1. Set your API key as an environment variable:

   ```bash
   # Windows
   set OPENAI_API_KEY=sk-...

   # macOS / Linux
   export OPENAI_API_KEY=sk-...
   ```

2. In `config.py`:

   ```python
   ACTIVE_PROVIDER = "openai"

   PROVIDERS = {
       ...
       "openai": {
           "model": "gpt-4o-mini",   # or gpt-4o, gpt-3.5-turbo, etc.
           "api_base": None,
           "api_key": os.environ.get("OPENAI_API_KEY"),
       },
       ...
   }
   ```

### Anthropic (Claude)

1. Set your API key:

   ```bash
   # Windows
   set ANTHROPIC_API_KEY=sk-ant-...

   # macOS / Linux
   export ANTHROPIC_API_KEY=sk-ant-...
   ```

2. In `config.py`:

   ```python
   ACTIVE_PROVIDER = "anthropic"

   PROVIDERS = {
       ...
       "anthropic": {
           "model": "claude-haiku-4-5-20251001",   # fast and cheap; or claude-sonnet-4-6
           "api_base": None,
           "api_key": os.environ.get("ANTHROPIC_API_KEY"),
       },
       ...
   }
   ```

### Adding any other provider

The perception layer uses [LiteLLM](https://github.com/BerriAI/litellm), which supports 100+ providers (Groq, Mistral, Azure, Cohere, etc.). Add an entry to `PROVIDERS` following the same shape and set `ACTIVE_PROVIDER` to its key.

---

## Disabling the LLM

If you only want raw event capture without the perception loop, set this in `config.py`:

```python
LLM_PERCEPTION_ENABLED = False
```

Events are still captured and stored; no LLM calls are made.

---

## Key configuration options

| Setting | Default | Description |
|---|---|---|
| `DEBUG` | `True` | Print events to the terminal as they happen |
| `LLM_PERCEPTION_ENABLED` | `True` | Enable/disable the LLM perception loop |
| `ACTIVE_PROVIDER` | `"ollama"` | Which LLM provider to use |
| `LLM_MAX_TOKENS` | `64` | Maximum tokens in each LLM response |
| `PERCEPTION_MIN_FLUSH_S` | `5.0` | Fastest LLM query rate (busy periods) |
| `PERCEPTION_MAX_FLUSH_S` | `10.0` | Slowest LLM query rate (idle periods) |
| `TYPING_FLUSH_S` | `3.0` | Seconds of silence before a TYPE event is emitted |
| `DOUBLE_CLICK_MS` | `300` | Maximum gap between clicks to count as a double-click |

---

## Data storage

All data is stored locally on your machine.

| File | Contents |
|---|---|
| `src/memory/timeline.db` | Every enriched input event (SQLite) |
| `src/memory/perception.db` | LLM activity summaries with event ID ranges (SQLite) |

No data is sent anywhere except to whichever LLM API you configure.

---

## Platform notes

| Platform | Status | Notes |
|---|---|---|
| Windows 10/11 | Supported | Uses UI Automation (UIA) via `comtypes` for element context |
| macOS | Supported | Uses the Accessibility API via `pyobjc`; grant Accessibility permission in System Settings |
| Linux | Not supported | No UIA / Accessibility backend implemented |

---

## Project structure

```
.
├── main.py            # Entry point — wires all threads together
├── config.py          # All tuneable parameters
├── requirements.txt
└── src/
    ├── tracker.py     # Input capture (pynput) → semantic events
    ├── context.py     # Context enrichment pipeline
    ├── platform_win.py  # Windows UIA / COM backend
    ├── platform_mac.py  # macOS Accessibility backend
    ├── storage.py     # SQLite timeline store
    ├── display.py     # Terminal output
    ├── perception.py  # LLM perception loop
    ├── llm.py         # LiteLLM wrapper
    └── constants.py   # Shortcut label map
```

---

## Contributing

Pull requests are welcome. Please open an issue first for anything beyond small bug fixes.

## License

MIT
