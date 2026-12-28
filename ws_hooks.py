"""Optional test hooks for controlled WS race (no effect in production)."""
from __future__ import annotations
import threading
from typing import Optional

# Thread-safe events so TestClient threads can coordinate with the test runner.
entered_before_connect: Optional[threading.Event] = None
pause_before_connect: Optional[threading.Event] = None
entered_after_connect: Optional[threading.Event] = None
pause_after_connect: Optional[threading.Event] = None


def reset() -> None:
    global entered_before_connect, pause_before_connect, entered_after_connect, pause_after_connect
    entered_before_connect = None
    pause_before_connect = None
    entered_after_connect = None
    pause_after_connect = None
