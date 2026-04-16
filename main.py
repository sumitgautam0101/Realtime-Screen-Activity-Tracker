"""
Phase 1 — Eyes
Entry point that wires: EventTracker → ContextPipeline → EventDisplay

Architecture:
    Thread 1 (pynput)  : captures raw input, assembles semantic events, pushes to queue
    Thread 2 (main)    : pulls events from queue, enriches with context, displays them

pynput requires its own OS thread. On Windows the context pipeline uses COM (UIA)
and must run on a COM-initialized thread — we use the main thread for that.
On macOS the Accessibility API has no such requirement.
"""

import sys
import os
import queue
import threading

# Ensure imports resolve from this directory and the src/ subdirectory
_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _root)
sys.path.insert(0, os.path.join(_root, "src"))

# Import the correct platform backend
if sys.platform == "win32":
    import platform_win as plat
elif sys.platform == "darwin":
    import platform_mac as plat
else:
    raise RuntimeError(f"Unsupported platform: {sys.platform}")

from tracker import EventTracker
from context import ContextPipeline
from display import EventDisplay
from storage import EventStore
from perception import PerceptionLoop
from config import DEBUG, LLM_PERCEPTION_ENABLED


def main():
    # Platform-specific init (DPI + COM on Windows, no-op on macOS)
    plat.platform_init()

    print("\033[1m Phase 1 — Eyes \033[0m")
    print(" Listening for all input events. Press Ctrl+C to stop.\n")

    # Shared event queue: tracker produces, main thread consumes
    eq = queue.Queue()

    # Start input tracker on its own thread (pynput requirement)
    tracker = EventTracker(eq)
    tracker_thread = threading.Thread(target=tracker.start, daemon=True, name="input-tracker")
    tracker_thread.start()

    pipeline   = ContextPipeline()
    display    = EventDisplay()
    store      = EventStore()
    perception = PerceptionLoop(store) if LLM_PERCEPTION_ENABLED else None

    if DEBUG:
        print(f" Monitors: {len(pipeline._monitors)}")
        for i, m in enumerate(pipeline._monitors):
            tag = " (primary)" if m["is_primary"] else ""
            print(f"   {i+1}. {m['width']}x{m['height']}{tag}")
        print(f" UIA: {'available' if pipeline._uia_ok else 'unavailable'}")
        print(f" DB:  {store.count()} existing events")
        if perception:
            print(f" Perceptions: {perception._perception_store.count()} existing")
        else:
            print(f" Perception: DISABLED")
        print()

    if perception:
        perception.start()

    try:
        while True:
            try:
                event = eq.get(timeout=0.5)
            except queue.Empty:
                continue

            # Enrich with screen context, save to DB, feed perception, display
            pipeline.enrich(event)
            store.save(event)
            if perception:
                perception.push(event)
            display.show(event)

    except KeyboardInterrupt:
        print(f"\n\033[2m Stopped. {store.count()} events in DB.\033[0m")
    finally:
        if perception:
            perception.stop()
        store.close()
        plat.platform_teardown()


if __name__ == "__main__":
    main()
