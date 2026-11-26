import json
from datetime import date

from conftest import SMALL, prob, write_data

from lctool import db, settings
from lctool.catalog import load_catalog


def test_real_seed_data_is_valid():
    cat = load_catalog()
    assert cat.errors == []
    assert len(cat.in_list("neetcode150")) == 150
    assert len(cat.in_list("blind75")) == 75
    assert all("neetcode150" in p.lists for p in cat.in_list("blind75"))
    assert len(cat.topics()) == 18


def test_custom_problems_are_merged(tmp_path):
    cat = load_catalog(write_data(tmp_path, SMALL, custom=[prob("my-own", "T1", lists=["a"])]))
    assert cat.errors == []
    assert cat.problems["my-own"].custom
    assert "my-own" in {p.id for p in cat.in_list("a")}


def test_reports_errors_without_crashing(tmp_path):
    bad = [
        prob("dup", "T1"), prob("dup", "T1"),
        {**prob("x", "T1"), "difficulty": "Insane"},
        {**prob("y", "T1"), "lists": ["nope"]},
        {"id": "z"},
    ]
    cat = load_catalog(write_data(tmp_path, bad))
    text = "\n".join(cat.errors)
    assert "duplicate problem id 'dup'" in text
    assert "difficulty" in text
    assert "unknown list 'nope'" in text
    assert "missing" in text


def test_invalid_json_reported(tmp_path):
    write_data(tmp_path, SMALL)
    (tmp_path / "problems.json").write_text("{ oops")
    assert any("invalid JSON" in e for e in load_catalog(tmp_path).errors)


def test_list_side_membership_unknown_problem(tmp_path):
    lists = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}, {"id": "c", "name": "C", "problems": ["ghost"]}]
    assert any("ghost" in e for e in load_catalog(write_data(tmp_path, SMALL, lists=lists)).errors)


def test_db_roundtrip_and_settings(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.add_attempt(conn, problem_id="two-sum", practice_date=date(2026, 1, 2), source="today",
                   outcome="hints", attempt_sec=900, note="  hashmap of complements ")
    db.add_attempt(conn, problem_id="two-sum", practice_date=date(2026, 1, 1), source="browse", outcome="watched")
    got = db.attempts_by_problem(conn)["two-sum"]
    assert [a.practice_date.day for a in got] == [1, 2]  # oldest first
    assert got[1].note == "hashmap of complements"

    assert settings.load(conn)["daily_new_goal"] == 3
    settings.save(conn, "daily_new_goal", 2)
    assert settings.load(conn)["daily_new_goal"] == 2
    conn.close()
    # reopening runs no migrations twice and keeps data
    conn = db.connect(tmp_path / "t.db")
    assert len(db.all_attempts(conn)) == 2


def test_db_rejects_bad_outcome(tmp_path):
    import sqlite3
    import pytest
    conn = db.connect(tmp_path / "t.db")
    with pytest.raises(sqlite3.IntegrityError):
        db.add_attempt(conn, problem_id="x", practice_date=date(2026, 1, 1), source="today", outcome="meh")
