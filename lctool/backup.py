"""Backups, export and restore of your history (attempts, mixed sessions, settings).

A backup is two files with the same name in the backups folder:
  lctool-YYYY-MM-DD-HHMMSS.json   portable export (readable, also used for import)
  lctool-YYYY-MM-DD-HHMMSS.db     a copy of the SQLite database
Either one can be restored. Restoring replaces everything in the database, after
first saving a "before-restore-..." backup, so a restore can itself be undone.

When the app starts it also saves auto-YYYY-MM-DD.db once a day and keeps the
newest AUTO_KEEP of those. Manual backups are never deleted.

Folder: <project>/backups, or $LCTOOL_BACKUPS. If LCTOOL_DB points at another
database, its backups go in a "backups" folder next to it.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from . import db
from .scheduler import OUTCOMES

FORMAT = "lctool-backup"
VERSION = 1
AUTO_KEEP = 14
DEFAULT_BACKUP_DIR = db.DEFAULT_DB_PATH.parent.parent / "backups"
SQLITE_MAGIC = b"SQLite format 3\x00"

ATTEMPT_FIELDS = ("id", "problem_id", "practice_date", "started_at", "finished_at", "source", "outcome",
                  "understand_sec", "attempt_sec", "video_sec", "recode_sec", "note", "time_complexity",
                  "space_complexity", "mixed_session_id", "predicted_pattern", "pattern_correct")
NAME_RE = re.compile(r"^(lctool|auto|before-restore)-[0-9-]+\.(json|db)$")


class BackupError(ValueError):
    pass


def backup_dir(db_path: Path | str | None = None) -> Path:
    if os.environ.get("LCTOOL_BACKUPS"):
        return Path(os.environ["LCTOOL_BACKUPS"])
    path = Path(db_path) if db_path else db.db_path()
    if path.resolve() == db.DEFAULT_DB_PATH.resolve():
        return DEFAULT_BACKUP_DIR
    return path.parent / "backups"


# ---- export -----------------------------------------------------------------

def export_data(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, Any]:
    attempts = [{k: r[k] for k in ATTEMPT_FIELDS}
                for r in conn.execute("SELECT * FROM attempts ORDER BY id")]
    for a in attempts:
        if a["pattern_correct"] is not None:
            a["pattern_correct"] = bool(a["pattern_correct"])
    sessions = [{"id": r["id"], "created_on": r["created_on"], "problem_ids": json.loads(r["problem_ids"]),
                 "closed": bool(r["closed"])}
                for r in conn.execute("SELECT * FROM mixed_sessions ORDER BY id")]
    return {
        "format": FORMAT,
        "version": VERSION,
        "schema_version": db.schema_version(conn),
        "exported_at": (now or datetime.now()).isoformat(timespec="seconds"),
        "attempts": attempts,
        "mixed_sessions": sessions,
        "settings": db.all_settings(conn),
    }


def export_json(conn: sqlite3.Connection, now: datetime | None = None) -> str:
    return json.dumps(export_data(conn, now), indent=1, ensure_ascii=False) + "\n"


# ---- import -----------------------------------------------------------------

def _check(data: Any) -> list[str]:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return ["This isn't an lctool backup (no \"format\": \"lctool-backup\")."]
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        return [f"Backup version {data.get('version')!r} is newer than this app understands ({VERSION})."]
    errors = []
    for key, kind in (("attempts", list), ("mixed_sessions", list), ("settings", dict)):
        if not isinstance(data.get(key, kind()), kind):
            errors.append(f"\"{key}\" should be a {kind.__name__}.")
    if errors:
        return errors
    ids = set()
    for i, a in enumerate(data.get("attempts", [])):
        where = f"attempt #{i + 1}"
        if not isinstance(a, dict):
            errors.append(f"{where}: not an object")
            continue
        if not isinstance(a.get("problem_id"), str) or not a["problem_id"]:
            errors.append(f"{where}: missing problem_id")
        try:
            date.fromisoformat(str(a.get("practice_date")))
        except ValueError:
            errors.append(f"{where}: bad practice_date {a.get('practice_date')!r}")
        if a.get("source") not in db.SOURCES:
            errors.append(f"{where}: unknown source {a.get('source')!r}")
        if a.get("outcome") not in OUTCOMES:
            errors.append(f"{where}: unknown outcome {a.get('outcome')!r}")
        if "id" in a:
            if not isinstance(a["id"], int) or a["id"] in ids:
                errors.append(f"{where}: bad or duplicate id {a['id']!r}")
            ids.add(a["id"])
    sids = set()
    for i, s in enumerate(data.get("mixed_sessions", [])):
        where = f"mixed session #{i + 1}"
        if not isinstance(s, dict) or not isinstance(s.get("id"), int) or s["id"] in sids:
            errors.append(f"{where}: bad or duplicate id")
            continue
        sids.add(s["id"])
        try:
            date.fromisoformat(str(s.get("created_on")))
        except ValueError:
            errors.append(f"{where}: bad created_on")
        if not isinstance(s.get("problem_ids"), list):
            errors.append(f"{where}: problem_ids should be a list")
    return errors[:20]


def import_data(conn: sqlite3.Connection, data: Any) -> dict[str, int]:
    """Replace attempts, mixed sessions and settings with the backup's. All or nothing."""
    errors = _check(data)
    if errors:
        raise BackupError("; ".join(errors))
    attempts = data.get("attempts", [])
    sessions = data.get("mixed_sessions", [])
    settings = data.get("settings", {})
    with conn:
        conn.execute("DELETE FROM attempts")
        conn.execute("DELETE FROM mixed_sessions")
        conn.execute("DELETE FROM settings")
        for s in sessions:
            conn.execute("INSERT INTO mixed_sessions (id, created_on, problem_ids, closed) VALUES (?,?,?,?)",
                         (s["id"], s["created_on"], json.dumps(s["problem_ids"]), int(bool(s.get("closed")))))
        for a in attempts:
            row = {k: a.get(k) for k in ATTEMPT_FIELDS}
            for k in ("note", "time_complexity", "space_complexity"):
                row[k] = row[k] or ""
            if row["pattern_correct"] is not None:
                row["pattern_correct"] = int(bool(row["pattern_correct"]))
            cols = [k for k in ATTEMPT_FIELDS if k != "id" or row["id"] is not None]
            conn.execute(f"INSERT INTO attempts ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                         [row[k] for k in cols])
        for k, v in settings.items():
            conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (str(k), json.dumps(v)))
    return {"attempts": len(attempts), "mixed_sessions": len(sessions), "settings": len(settings)}


def read_backup(raw: bytes) -> dict[str, Any]:
    """Parse a backup file's bytes: a .json export or a .db copy."""
    if raw.startswith(SQLITE_MAGIC):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "restore.db"
            path.write_bytes(raw)
            try:
                src = db.connect(path)  # migrates an older copy up to the current schema
                try:
                    return export_data(src)
                finally:
                    src.close()
            except sqlite3.DatabaseError as e:
                raise BackupError(f"Couldn't read that database file: {e}") from e
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise BackupError(f"Not a valid backup file (expected .json or .db): {e}") from e


# ---- backup files -----------------------------------------------------------

def _copy_db(conn: sqlite3.Connection, dest: Path) -> None:
    tmp = dest.with_suffix(".db.tmp")
    out = sqlite3.connect(tmp)
    try:
        conn.backup(out)
    finally:
        out.close()
    tmp.replace(dest)


def make_backup(conn: sqlite3.Connection, dest_dir: Path, prefix: str = "lctool",
                now: datetime | None = None, with_json: bool = True) -> list[Path]:
    now = now or datetime.now()
    dest_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{prefix}-{now.strftime('%Y-%m-%d-%H%M%S')}"
    n = 1
    while (dest_dir / f"{stem}.db").exists():  # two backups in the same second
        n += 1
        stem = f"{prefix}-{now.strftime('%Y-%m-%d-%H%M%S')}-{n}"
    paths = [dest_dir / f"{stem}.db"]
    _copy_db(conn, paths[0])
    if with_json:
        paths.append(dest_dir / f"{stem}.json")
        paths[1].write_text(export_json(conn, now), encoding="utf-8")
    return paths


def auto_backup(conn: sqlite3.Connection, dest_dir: Path, today: date, keep: int = AUTO_KEEP) -> Path | None:
    """Once a day: copy the database to auto-YYYY-MM-DD.db and prune old auto copies.

    Skipped while the database has no attempts yet.
    """
    if conn.execute("SELECT 1 FROM attempts LIMIT 1").fetchone() is None:
        return None
    dest = dest_dir / f"auto-{today.isoformat()}.db"
    made = None
    if not dest.exists():
        dest_dir.mkdir(parents=True, exist_ok=True)
        _copy_db(conn, dest)
        made = dest
    autos = sorted(dest_dir.glob("auto-*.db"))
    for old in autos[:-keep] if keep > 0 else []:
        old.unlink()
    return made


@dataclass(frozen=True)
class BackupFile:
    name: str
    path: Path
    size: int
    modified: datetime
    kind: str   # "manual" | "auto" | "before-restore"


def list_backups(dest_dir: Path) -> list[BackupFile]:
    """Backup files in the folder, newest first."""
    if not dest_dir.is_dir():
        return []
    out = []
    for p in dest_dir.iterdir():
        if p.is_file() and NAME_RE.match(p.name):
            st = p.stat()
            kind = "manual" if p.name.startswith("lctool-") else p.name.split("-")[0]
            if kind == "before":
                kind = "before-restore"
            out.append(BackupFile(p.name, p, st.st_size, datetime.fromtimestamp(st.st_mtime), kind))
    return sorted(out, key=lambda b: (b.modified, b.name), reverse=True)


def startup_backup() -> Path | None:
    """Daily automatic copy when the app starts. Never stops the app from starting."""
    import sys
    try:
        conn = db.connect()
        try:
            return auto_backup(conn, backup_dir(), date.today())
        finally:
            conn.close()
    except Exception as e:  # noqa: BLE001 - a failed backup must not block practice
        print(f"warning: automatic backup failed: {e}", file=sys.stderr)
        return None


def restore(conn: sqlite3.Connection, raw: bytes, dest_dir: Path) -> tuple[dict[str, int], Path]:
    """Save a before-restore backup, then replace the database contents with `raw`'s."""
    data = read_backup(raw)
    errors = _check(data)
    if errors:
        raise BackupError("; ".join(errors))
    safety = make_backup(conn, dest_dir, prefix="before-restore", with_json=False)[0]
    return import_data(conn, data), safety
