"""Run lctool in its own macOS window (pywebview, the same WebKit engine Safari uses).

    ./run.sh desktop     open the window (the server runs inside this process)
    ./run.sh make-app    build ~/Applications/lctool.app so you can double-click it

Closing the window stops everything. The server always uses the same port
(5050), so the window's saved state (an in-progress timer session) carries
over between launches. If `./run.sh` is already serving on that port, the
window connects to it instead of starting a second server.
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import urllib.request
from pathlib import Path

from werkzeug.serving import make_server

from .app import create_app

PORT = int(os.environ.get("LCTOOL_PORT", 5050))
STORAGE_DIR = Path.home() / "Library" / "Application Support" / "lctool" / "webview"


def _already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1) as r:
            return r.headers.get("X-App") == "lctool"
    except Exception:
        return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _alert(message: str) -> None:
    print(message, file=sys.stderr)
    if sys.platform == "darwin":
        import subprocess
        subprocess.call(["osascript", "-e", "on run argv", "-e",
                         'display alert "lctool" message (item 1 of argv)', "-e", "end run", message])


def _brand_process(name: str, icon: Path | None) -> None:
    """Show 'lctool' instead of 'Python' in the menu bar and Dock."""
    try:
        from AppKit import NSApplication, NSImage
        from Foundation import NSBundle
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info["CFBundleName"] = name
        if icon and icon.exists():
            NSApplication.sharedApplication().setApplicationIconImage_(
                NSImage.alloc().initWithContentsOfFile_(str(icon)))
    except Exception:
        pass  # cosmetic only


def run(port: int = PORT) -> int:
    try:
        import webview
    except ImportError:
        print("pywebview isn't installed. Run ./run.sh once to install dependencies.", file=sys.stderr)
        return 1

    server = None
    if not _already_running(port):
        if not _port_free(port):
            _alert(f"Port {port} is already in use, maybe by an older lctool still running in a terminal "
                   f"(press Ctrl+C there), or by another program.")
            return 1
        from .backup import startup_backup
        startup_backup()
        server = make_server("127.0.0.1", port, create_app(), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()

    _brand_process("lctool", Path(__file__).resolve().parent.parent / "assets" / "icon.png")
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    webview.settings["ALLOW_DOWNLOADS"] = True  # "Download export" on the Settings page
    webview.create_window("lctool", f"http://127.0.0.1:{port}/", width=1180, height=860, min_size=(720, 560))
    webview.start(private_mode=False, storage_path=str(STORAGE_DIR))  # blocks until the window closes
    if server:
        server.shutdown()
    return 0
