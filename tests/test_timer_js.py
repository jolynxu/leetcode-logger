"""Runs tests/js/timer_harness.js (a fake DOM plus a fake clock) against static/timer.js.

It uses macOS's built-in JavaScriptCore shell, so it needs no Node and no browser.
Skipped where jsc isn't available.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JSC_CANDIDATES = [
    "/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc",
    shutil.which("jsc") or "",
]
JSC = next((p for p in JSC_CANDIDATES if p and Path(p).exists()), None)


@pytest.mark.skipif(JSC is None, reason="JavaScriptCore shell (jsc) not available")
def test_timer_session_flow():
    out = subprocess.run(
        [JSC, str(ROOT / "tests/js/timer_harness.js"), "--", str(ROOT / "lctool/static/timer.js")],
        capture_output=True, text=True, timeout=30,
    )
    assert out.returncode == 0, out.stderr
    assert "all timer checks passed" in out.stdout, out.stdout
