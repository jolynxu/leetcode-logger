"""Settings: defaults in code, overrides saved in SQLite (the settings table).

There's a Settings page in build phase 6. Until then, change a value with:
    ./run.sh set daily_new_goal 2
"""
from __future__ import annotations

import sqlite3
from typing import Any

from . import db
from .scheduler import DEFAULT_INTERVALS

DEFAULTS: dict[str, Any] = {
    "active_plan": "blind75-then-neetcode150",
    "forced_phase": None,          # phase id to stay in, or None to advance automatically
    "focus_topic": None,           # topic picked from "weakest topics", or None
    "daily_new_goal": 3,           # new problems per day
    "resolve_cap": 3,              # max re-solves shown per day; the rest roll over
    "intervals_days": list(DEFAULT_INTERVALS),
    "timer_minutes": {"understand": 5, "attempt": 25, "recode": 15},
    "mixed_start_week": 3,         # weekly mixed sessions start from this week
    "mixed_problem_count": 3,
}


def load(conn: sqlite3.Connection) -> dict[str, Any]:
    out = dict(DEFAULTS)
    for row in conn.execute("SELECT key FROM settings"):
        if row["key"] in DEFAULTS:
            out[row["key"]] = db.get_setting(conn, row["key"])
    return out


def save(conn: sqlite3.Connection, key: str, value: Any) -> None:
    if key not in DEFAULTS:
        raise KeyError(f"unknown setting {key!r}; known: {', '.join(DEFAULTS)}")
    db.set_setting(conn, key, value)
