"""Step-timer alarms that fire macOS notifications from the server.

Browsers (and app windows) slow down JavaScript timers when a tab is in the
background, so a step could end minutes before the page noticed. Instead the
page tells the server when the current step will end. The server holds one
pending alarm per problem and shows a native notification at that moment.
Pausing, extending or moving to another step reschedules or cancels it.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time
from typing import Callable

MAX_DELAY_S = 6 * 3600
MAX_TEXT = 200

# Title and body are passed as argv, never pasted into the script text, so they can't inject AppleScript.
_APPLESCRIPT = [
    "-e", "on run argv",
    "-e", 'display notification (item 2 of argv) with title (item 1 of argv) sound name "Glass"',
    "-e", "end run",
]


def native_supported() -> bool:
    return sys.platform == "darwin" and shutil.which("osascript") is not None


def mac_notify(title: str, body: str) -> None:
    subprocess.Popen(["osascript", *_APPLESCRIPT, title[:MAX_TEXT], body[:MAX_TEXT]],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Alarms:
    def __init__(self, notify: Callable[[str, str], None] = mac_notify, clock: Callable[[], float] = time.time):
        self._notify = notify
        self._clock = clock
        self._timers: dict[str, threading.Timer] = {}
        self._lock = threading.Lock()

    def set(self, key: str, at_epoch_s: float, title: str, body: str) -> bool:
        """Schedule (or replace) the alarm for `key`. Returns False if `at` is out of range."""
        delay = at_epoch_s - self._clock()
        if not (0 <= delay <= MAX_DELAY_S):
            self.cancel(key)
            return False
        t = threading.Timer(delay, self._fire, (key, title[:MAX_TEXT], body[:MAX_TEXT]))
        t.daemon = True
        with self._lock:
            old = self._timers.pop(key, None)
            if old:
                old.cancel()
            self._timers[key] = t
        t.start()
        return True

    def cancel(self, key: str) -> None:
        with self._lock:
            t = self._timers.pop(key, None)
        if t:
            t.cancel()

    def pending(self) -> list[str]:
        with self._lock:
            return list(self._timers)

    def _fire(self, key: str, title: str, body: str) -> None:
        with self._lock:
            t = self._timers.get(key)
            if t is None or t is not threading.current_thread():
                return  # cancelled or replaced
            del self._timers[key]
        try:
            self._notify(title, body)
        except Exception:
            pass  # a missed notification must never break the app
