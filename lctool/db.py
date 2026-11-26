"""SQLite storage for your own history: attempts, notes and settings.

Everything is keyed by problem id. Re-solve schedules aren't stored; they're
recomputed from attempts by scheduler.replay().

Default location: <project>/userdata/progress.db. Set LCTOOL_DB to override it.
"""
from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .scheduler import OUTCOMES

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "userdata" / "progress.db"

SOURCES = ("today", "browse", "resolve", "warmup", "hard", "mixed")

# Each entry upgrades the schema by one version. Only ever append to this list.
MIGRATIONS: list[str] = [
    f"""
    CREATE TABLE attempts (
        id               INTEGER PRIMARY KEY,
        problem_id       TEXT    NOT NULL,
        practice_date    TEXT    NOT NULL,          -- YYYY-MM-DD, local date
        started_at       TEXT,                      -- ISO datetime
        finished_at      TEXT,
        source           TEXT    NOT NULL CHECK (source IN {SOURCES}),
        outcome          TEXT    NOT NULL CHECK (outcome IN {OUTCOMES}),
        understand_sec   INTEGER,
        attempt_sec      INTEGER,
        video_sec        INTEGER,
        recode_sec       INTEGER,
        note             TEXT    NOT NULL DEFAULT '',
        time_complexity  TEXT    NOT NULL DEFAULT '',
        space_complexity TEXT    NOT NULL DEFAULT '',
        mixed_session_id INTEGER,
        predicted_pattern TEXT,
        pattern_correct  INTEGER
    );
    CREATE INDEX attempts_problem ON attempts(problem_id, practice_date, id);
    CREATE INDEX attempts_date ON attempts(practice_date);
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL                          -- JSON
    );
    """,
    """
    CREATE TABLE mixed_sessions (
        id          INTEGER PRIMARY KEY,
        created_on  TEXT    NOT NULL,                -- YYYY-MM-DD
        problem_ids TEXT    NOT NULL,                -- JSON list, in the (random) order shown
        closed      INTEGER NOT NULL DEFAULT 0       -- 1 = skipped the rest
    );
    """,
]


def db_path() -> Path:
    return Path(os.environ.get("LCTOOL_DB") or DEFAULT_DB_PATH)


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open the database (creating it and running migrations if needed)."""
    path = Path(path) if path else db_path()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for i, sql in enumerate(MIGRATIONS[version:], start=version + 1):
        with conn:
            conn.executescript(sql)
            conn.execute(f"PRAGMA user_version = {i}")


@dataclass(frozen=True)
class Attempt:
    id: int
    problem_id: str
    practice_date: date
    source: str
    outcome: str
    understand_sec: int | None
    attempt_sec: int | None
    video_sec: int | None
    recode_sec: int | None
    note: str
    time_complexity: str
    space_complexity: str
    started_at: str | None = None
    finished_at: str | None = None
    mixed_session_id: int | None = None
    predicted_pattern: str | None = None
    pattern_correct: bool | None = None


def _row_to_attempt(r: sqlite3.Row) -> Attempt:
    d = dict(r)
    d["practice_date"] = date.fromisoformat(d["practice_date"])
    if d["pattern_correct"] is not None:
        d["pattern_correct"] = bool(d["pattern_correct"])
    return Attempt(**d)


def add_attempt(
    conn: sqlite3.Connection,
    *,
    problem_id: str,
    practice_date: date,
    source: str,
    outcome: str,
    understand_sec: int | None = None,
    attempt_sec: int | None = None,
    video_sec: int | None = None,
    recode_sec: int | None = None,
    note: str = "",
    time_complexity: str = "",
    space_complexity: str = "",
    started_at: str | None = None,
    finished_at: str | None = None,
    mixed_session_id: int | None = None,
    predicted_pattern: str | None = None,
    pattern_correct: bool | None = None,
) -> int:
    with conn:
        cur = conn.execute(
            """INSERT INTO attempts (problem_id, practice_date, started_at, finished_at, source, outcome,
                   understand_sec, attempt_sec, video_sec, recode_sec, note, time_complexity,
                   space_complexity, mixed_session_id, predicted_pattern, pattern_correct)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (problem_id, practice_date.isoformat(), started_at, finished_at, source, outcome,
             understand_sec, attempt_sec, video_sec, recode_sec, note.strip(), time_complexity.strip(),
             space_complexity.strip(), mixed_session_id, predicted_pattern,
             None if pattern_correct is None else int(pattern_correct)),
        )
        return cur.lastrowid


def all_attempts(conn: sqlite3.Connection) -> list[Attempt]:
    """Every attempt, oldest first (by practice date, then insertion order)."""
    rows = conn.execute("SELECT * FROM attempts ORDER BY practice_date, id").fetchall()
    return [_row_to_attempt(r) for r in rows]


def attempts_by_problem(conn: sqlite3.Connection) -> dict[str, list[Attempt]]:
    out: dict[str, list[Attempt]] = {}
    for a in all_attempts(conn):
        out.setdefault(a.problem_id, []).append(a)
    return out


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    with conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )


def delete_setting(conn: sqlite3.Connection, key: str) -> None:
    with conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))


def all_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    return {r["key"]: json.loads(r["value"]) for r in conn.execute("SELECT key, value FROM settings ORDER BY key")}


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


# ---- mixed sessions ----------------------------------------------------------

@dataclass(frozen=True)
class MixedSession:
    id: int
    created_on: date
    problem_ids: tuple[str, ...]
    closed: bool = False


def _row_to_mixed(r: sqlite3.Row) -> MixedSession:
    return MixedSession(r["id"], date.fromisoformat(r["created_on"]), tuple(json.loads(r["problem_ids"])), bool(r["closed"]))


def create_mixed_session(conn: sqlite3.Connection, created_on: date, problem_ids: list[str]) -> int:
    with conn:
        cur = conn.execute("INSERT INTO mixed_sessions (created_on, problem_ids) VALUES (?, ?)",
                           (created_on.isoformat(), json.dumps(problem_ids)))
        return cur.lastrowid


def get_mixed_session(conn: sqlite3.Connection, session_id: int) -> MixedSession | None:
    r = conn.execute("SELECT * FROM mixed_sessions WHERE id = ?", (session_id,)).fetchone()
    return _row_to_mixed(r) if r else None


def all_mixed_sessions(conn: sqlite3.Connection) -> list[MixedSession]:
    return [_row_to_mixed(r) for r in conn.execute("SELECT * FROM mixed_sessions ORDER BY id")]


def close_mixed_session(conn: sqlite3.Connection, session_id: int) -> None:
    with conn:
        conn.execute("UPDATE mixed_sessions SET closed = 1 WHERE id = ?", (session_id,))


def set_pattern_correct(conn: sqlite3.Connection, attempt_id: int, correct: bool) -> None:
    with conn:
        conn.execute("UPDATE attempts SET pattern_correct = ? WHERE id = ? AND mixed_session_id IS NOT NULL",
                     (int(correct), attempt_id))
