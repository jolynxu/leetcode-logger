"""Streak, plan overrides from Settings, settings form parsing, backup/restore."""
import json
from datetime import date, datetime, timedelta

import pytest

from lctool import backup, db, settings
from lctool.plan import hard_pool, phase_problems, topic_order, with_overrides
from lctool.stats import streak
from lctool.today import build_today

D0 = date(2026, 3, 10)


def d(n):
    return D0 + timedelta(days=n)


# ---- streak -------------------------------------------------------------------

def test_streak_counts_consecutive_days_ending_today():
    s = streak([d(-2), d(-1), d(0), d(0)], D0)
    assert (s.current, s.longest, s.today_done, s.days) == (3, 3, True, 3)


def test_streak_survives_until_today_is_over():
    s = streak([d(-2), d(-1)], D0)
    assert s.current == 2 and not s.today_done


def test_streak_broken_by_a_missed_day():
    s = streak([d(-6), d(-5), d(-4), d(-3), d(-1), d(0)], D0)
    assert s.current == 2 and s.longest == 4
    assert streak([d(-3), d(-2)], D0).current == 0


def test_streak_empty_and_future_dates():
    assert streak([], D0).current == 0 and streak([], D0).longest == 0
    assert streak([d(0), d(3)], D0) == streak([d(0)], D0)


# ---- plan overrides -----------------------------------------------------------

def test_topic_order_override(small_catalog):
    plan = with_overrides(small_catalog.plans["p"], topic_order=["T2", "T1"])
    assert topic_order(plan, small_catalog) == ["T2", "T1", "T3"]
    q = build_today(small_catalog, plan, {}, {**settings.DEFAULTS, "daily_new_goal": 1}, D0)
    assert q.topic == "T2"


def test_hards_include_and_off(small_catalog):
    base = small_catalog.plans["p"]
    inc = with_overrides(base, hards="include")
    assert "t1-hard" in [p.id for p in phase_problems(inc, inc.phases[0], small_catalog)]
    assert hard_pool(inc, small_catalog, ()) == []
    off = with_overrides(base, hards="off")
    assert off.hards == "defer" and not any(ph.offer_hards for ph in off.phases)
    assert with_overrides(base) == base


def test_hards_off_hides_try_a_hard(small_catalog):
    atts = {pid: [type("A", (), {"practice_date": d(-5), "outcome": "alone", "source": "today"})()]
            for pid in ["t1-easy", "t1-med", "t2-easy"]}
    cfg = dict(settings.DEFAULTS)
    on = build_today(small_catalog, small_catalog.plans["p"], atts, cfg, D0)
    off = build_today(small_catalog, with_overrides(small_catalog.plans["p"], hards="off"), atts, cfg, D0)
    assert on.hard_offer is not None and off.hard_offer is None


# ---- settings form ------------------------------------------------------------

def form(**over):
    f = {"daily_new_goal": "2", "resolve_cap": "4", "intervals_days": "1, 5, 14",
         "timer_understand": "5", "timer_attempt": "20", "timer_recode": "15",
         "mixed_start_week": "3", "mixed_problem_count": "2", "active_plan": "p",
         "forced_phase": "", "hards": "", "topic_order": json.dumps(["T1", "T2", "T3"])}
    f.update(over)
    return f


def test_settings_form_parses(small_catalog):
    vals, errors = settings.from_form(form(), small_catalog.plans, small_catalog.topics())
    assert errors == []
    assert vals["daily_new_goal"] == 2 and vals["intervals_days"] == [1, 5, 14]
    assert vals["timer_minutes"] == {"understand": 5, "attempt": 20, "recode": 15}
    assert vals["forced_phase"] is None and vals["hards"] is None
    assert vals["topic_order"] is None   # same as the plan's: no override


def test_settings_form_errors(small_catalog):
    _, errors = settings.from_form(form(daily_new_goal="0", intervals_days="2, x", timer_attempt="abc",
                                        active_plan="nope"), small_catalog.plans, small_catalog.topics())
    assert len(errors) == 4


def test_settings_form_topic_order_and_phase(small_catalog):
    vals, errors = settings.from_form(form(topic_order=json.dumps(["T3", "T1", "bogus"]), forced_phase="ph2",
                                           hards="off"), small_catalog.plans, small_catalog.topics())
    assert errors == [] and vals["topic_order"] == ["T3", "T1", "T2"]
    assert vals["forced_phase"] == "ph2" and vals["hards"] == "off"
    vals, _ = settings.from_form(form(forced_phase="other-plans-phase"), small_catalog.plans, small_catalog.topics())
    assert vals["forced_phase"] is None
    vals, _ = settings.from_form(form(topic_order_reset="1", topic_order='["T3"]'),
                                 small_catalog.plans, small_catalog.topics())
    assert vals["topic_order"] is None


def test_saving_a_default_removes_the_override(tmp_path):
    conn = db.connect(tmp_path / "s.db")
    settings.save(conn, "daily_new_goal", 2)
    assert db.all_settings(conn) == {"daily_new_goal": 2}
    settings.save(conn, "daily_new_goal", 3)
    assert db.all_settings(conn) == {}
    settings.save(conn, "focus_topic", "T1")
    settings.save(conn, "resolve_cap", 9)
    settings.reset(conn)
    assert db.all_settings(conn) == {"focus_topic": "T1"}


# ---- backup / restore ---------------------------------------------------------

def seeded(path):
    conn = db.connect(path)
    sid = db.create_mixed_session(conn, D0, ["a", "b"])
    db.add_attempt(conn, problem_id="a", practice_date=D0, source="mixed", outcome="watched", note="n1",
                   mixed_session_id=sid, predicted_pattern="T1", pattern_correct=True, attempt_sec=600)
    db.add_attempt(conn, problem_id="c", practice_date=d(1), source="today", outcome="alone", note="n2")
    settings.save(conn, "daily_new_goal", 2)
    return conn


def snapshot(conn):
    data = backup.export_data(conn, now=datetime(2026, 1, 1))
    return {k: data[k] for k in ("attempts", "mixed_sessions", "settings")}


def test_export_import_round_trip(tmp_path):
    src = seeded(tmp_path / "a.db")
    data = json.loads(backup.export_json(src))
    assert data["format"] == "lctool-backup" and len(data["attempts"]) == 2
    dst = db.connect(tmp_path / "b.db")
    db.add_attempt(dst, problem_id="zzz", practice_date=D0, source="today", outcome="alone")
    counts = backup.import_data(dst, data)
    assert counts == {"attempts": 2, "mixed_sessions": 1, "settings": 1}
    assert snapshot(dst) == snapshot(src)
    a = db.attempts_by_problem(dst)["a"][0]
    assert a.pattern_correct is True and a.mixed_session_id == 1 and a.attempt_sec == 600


def test_bad_import_changes_nothing(tmp_path):
    conn = seeded(tmp_path / "a.db")
    before = snapshot(conn)
    bad = backup.export_data(conn)
    bad["attempts"][1]["outcome"] = "nailed it"
    with pytest.raises(backup.BackupError, match="unknown outcome"):
        backup.import_data(conn, bad)
    with pytest.raises(backup.BackupError, match="isn't an lctool backup"):
        backup.import_data(conn, {"attempts": []})
    assert snapshot(conn) == before


def test_db_file_backup_restores(tmp_path):
    conn = seeded(tmp_path / "a.db")
    want = snapshot(conn)
    files = backup.make_backup(conn, tmp_path / "bk", now=datetime(2026, 3, 10, 9, 30, 0))
    assert [p.name for p in files] == ["lctool-2026-03-10-093000.db", "lctool-2026-03-10-093000.json"]
    with conn:
        conn.execute("DELETE FROM attempts")
    for f in files:
        counts, safety = backup.restore(conn, f.read_bytes(), tmp_path / "bk")
        assert counts["attempts"] == 2 and snapshot(conn) == want
        assert safety.name.startswith("before-restore-")
    names = [b.name for b in backup.list_backups(tmp_path / "bk")]
    assert len(names) == 4 and sum(n.startswith("before-restore") for n in names) == 2


def test_garbage_file_is_rejected(tmp_path):
    conn = seeded(tmp_path / "a.db")
    with pytest.raises(backup.BackupError):
        backup.restore(conn, b"hello", tmp_path / "bk")
    assert not (tmp_path / "bk").exists()   # no safety copy made for a file that can't be restored


def test_auto_backup_once_a_day_and_pruned(tmp_path):
    empty = db.connect(tmp_path / "e.db")
    assert backup.auto_backup(empty, tmp_path / "bk", D0) is None   # nothing to back up yet
    conn = seeded(tmp_path / "a.db")
    for i in range(5):
        assert backup.auto_backup(conn, tmp_path / "bk", d(i), keep=3) is not None
    assert backup.auto_backup(conn, tmp_path / "bk", d(4), keep=3) is None   # already done today
    assert sorted(p.name for p in (tmp_path / "bk").iterdir()) == [
        f"auto-{d(i).isoformat()}.db" for i in (2, 3, 4)]


def test_backup_dir_follows_custom_db(tmp_path, monkeypatch):
    monkeypatch.delenv("LCTOOL_BACKUPS", raising=False)
    assert backup.backup_dir(tmp_path / "x.db") == tmp_path / "backups"
    assert backup.backup_dir(db.DEFAULT_DB_PATH) == backup.DEFAULT_BACKUP_DIR
    monkeypatch.setenv("LCTOOL_BACKUPS", str(tmp_path / "elsewhere"))
    assert backup.backup_dir(tmp_path / "x.db") == tmp_path / "elsewhere"
