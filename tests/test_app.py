"""End-to-end-ish checks through Flask's test client (no browser)."""
import json
from datetime import date, timedelta

import pytest
from conftest import SMALL, write_data

from lctool.app import create_app

D0 = date(2026, 3, 2)


class Clock:
    def __init__(self, d):
        self.d = d

    def __call__(self):
        return self.d


class FakeAlarms:
    def __init__(self):
        self.set_calls, self.cancelled = [], []

    def set(self, key, at, title, body):
        self.set_calls.append((key, at, title, body))
        return True

    def cancel(self, key):
        self.cancelled.append(key)


@pytest.fixture
def env(tmp_path):
    (tmp_path / "data").mkdir()
    data = write_data(tmp_path / "data", SMALL)
    clock = Clock(D0)
    app = create_app(data_dir=data, db_path=tmp_path / "p.db", today_fn=clock,
                     alarms=FakeAlarms(), native_notify=True)
    app.config["TESTING"] = True
    return app.test_client(), clock, data


def log(client, pid, outcome, note="pattern: insight", source="today", **extra):
    return client.post(f"/problem/{pid}/attempt",
                       data={"outcome": outcome, "note": note, "source": source, **extra},
                       follow_redirects=True)


def test_today_shows_first_new_problems(env):
    client, _, _ = env
    html = client.get("/").get_data(as_text=True)
    assert "Phase 1" in html and "T1-Easy" in html and "T1-Med" in html
    assert "No re-solves due" in html


def test_watched_attempt_is_due_two_days_later(env):
    client, clock, _ = env
    html = log(client, "t1-easy", "watched", understand_min="5", attempt_min="25").get_data(as_text=True)
    assert "Re-solve due" in html and "Done today" in html
    clock.d = D0 + timedelta(days=1)
    assert "No re-solves due" in client.get("/").get_data(as_text=True)
    clock.d = D0 + timedelta(days=2)
    html = client.get("/").get_data(as_text=True)
    assert "Re-solves due <span class=\"count\">1" in html
    # Opening it from Today marks it as a re-solve
    assert "counts as a re-solve" in client.get("/problem/t1-easy?source=resolve").get_data(as_text=True)


def test_failed_resolve_resets(env):
    client, clock, _ = env
    log(client, "t1-easy", "watched")
    clock.d = D0 + timedelta(days=2)
    html = log(client, "t1-easy", "hints", source="resolve").get_data(as_text=True)
    assert "reset to the start" in html


def test_minutes_are_stored_as_seconds(env):
    client, _, _ = env
    log(client, "t1-easy", "alone", understand_min="4.5", attempt_min="20", recode_min="8")
    html = client.get("/problem/t1-easy").get_data(as_text=True)
    assert "Solved alone" in html and ">4m<" in html and ">20m<" in html and ">8m<" in html


def test_note_and_outcome_required(env):
    client, _, _ = env
    html = log(client, "t1-easy", "alone", note="  ").get_data(as_text=True)
    assert "one-line note" in html
    html = log(client, "t1-easy", "nope").get_data(as_text=True)
    assert "Pick an outcome" in html
    assert "No attempts yet" in client.get("/problem/t1-easy").get_data(as_text=True)


def test_browse_filters(env):
    client, _, _ = env
    log(client, "t1-easy", "watched")
    page = lambda q: client.get("/browse?" + q).get_data(as_text=True)
    assert "T1-Easy" in page("q=easy") and "T1-Med" not in page("q=easy")
    assert "T1-Med" not in page("topic=T2")
    assert "T1-Hard" in page("difficulty=Hard") and "T1-Easy" not in page("difficulty=Hard")
    assert "T1-B-Only" in page("list=b") and "T1-B-Only" not in page("list=a")
    scheduled = page("status=scheduled")
    assert "T1-Easy" in scheduled and "T1-Med" not in scheduled


def test_browse_started_attempt_is_scheduled(env):
    client, clock, _ = env
    log(client, "t2-b-only", "hints", source="browse")
    clock.d = D0 + timedelta(days=2)
    assert "T2-B-Only" in client.get("/").get_data(as_text=True)


def test_add_custom_problem(env):
    client, _, data = env
    r = client.post("/problems/new", data={
        "title": "Jump Game VII", "leetcode_url": "https://leetcode.com/problems/jump-game-vii/description/",
        "topic": "T1", "difficulty": "Medium", "lists": ["a"],
    }, follow_redirects=True)
    assert "Added Jump Game VII" in r.get_data(as_text=True)
    saved = json.loads((data / "problems.custom.json").read_text())["problems"]
    assert saved[0]["id"] == "jump-game-vii" and saved[0]["lists"] == ["a"]
    # duplicate is refused
    r = client.post("/problems/new", data={
        "title": "Again", "leetcode_url": "https://leetcode.com/problems/jump-game-vii/",
        "topic": "T1", "difficulty": "Medium"}, follow_redirects=True)
    assert "already exists" in r.get_data(as_text=True)


def test_data_errors_page(env):
    client, _, data = env
    (data / "problems.json").write_text("{ broken")
    r = client.get("/")
    assert r.status_code == 500 and "invalid JSON" in r.get_data(as_text=True)


def test_unknown_problem_404(env):
    client, _, _ = env
    assert client.get("/problem/nope").status_code == 404


def test_problem_page_has_timer_config(env):
    client, _, _ = env
    html = client.get("/problem/t1-easy").get_data(as_text=True)
    assert 'id="session-config"' in html and '"understand": 5' in html and '"attempt": 25' in html
    assert "timer.js" in html and "Start session" in html


def test_timer_minutes_setting_is_used(env, tmp_path):
    client, _, _ = env
    from lctool import db, settings
    conn = db.connect(tmp_path / "p.db")
    settings.save(conn, "timer_minutes", {"attempt": 20})
    conn.close()
    html = client.get("/problem/t1-easy").get_data(as_text=True)
    assert '"attempt": 20' in html and '"understand": 5' in html  # partial override keeps defaults


def test_alarm_endpoints(env):
    client, _, _ = env
    alarms = client.application.extensions["lctool_alarms"]
    r = client.post("/api/alarm", json={"key": "t1-easy", "at_ms": 1_900_000_000_000, "title": "T", "body": "B"})
    assert r.get_json() == {"ok": True, "native": True}
    assert alarms.set_calls == [("t1-easy", 1_900_000_000, "T", "B")]
    assert client.post("/api/alarm", json={"key": "x"}).status_code == 400
    client.post("/api/alarm/cancel", json={"key": "t1-easy"})
    assert alarms.cancelled == ["t1-easy"]


def test_timer_seconds_saved_from_decimal_minutes(env):
    client, _, _ = env
    log(client, "t1-easy", "watched", understand_min="5.3", attempt_min="25.0", video_min="12.4",
        recode_min="9.8", started_at="2026-03-02T10:00:00")
    from lctool import db
    a = db.all_attempts(db.connect(client.application.config["DB_PATH"]))[0]
    assert (a.understand_sec, a.attempt_sec, a.video_sec, a.recode_sec) == (318, 1500, 744, 588)
    assert a.started_at == "2026-03-02T10:00:00"


def test_cross_site_posts_blocked(env):
    client, _, _ = env
    r = client.post("/problem/t1-easy/attempt", data={"outcome": "alone", "note": "x"},
                    headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/alarm", json={"key": "k", "at_ms": 1}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    # same-origin still works
    r = client.post("/problem/t1-easy/attempt", data={"outcome": "alone", "note": "x", "source": "today"},
                    headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 302


def test_progress_page(env):
    client, clock, _ = env
    log(client, "t1-easy", "alone", note="hashmap")
    log(client, "t1-med", "watched", note="prefix sums")
    clock.d = D0 + timedelta(days=2)
    log(client, "t1-med", "alone", note="prefix sums again", source="resolve")
    html = client.get("/progress").get_data(as_text=True)
    assert "Problems done" in html and "Re-solve success" in html
    assert "1 of 1 re-solved cold" in html
    assert "Phase 1" in html and "Hard pool" in html and "List A" in html
    assert 'aria-label="T1: 1 solved alone, 1 needed help on first try"' in html
    # scope switch
    html = client.get("/progress?scope=list:b").get_data(as_text=True)
    assert "of 8 in List B" in html
    assert client.get("/progress?scope=bogus").status_code == 200


def test_notes_page(env):
    client, clock, _ = env
    assert "No notes yet" in client.get("/notes").get_data(as_text=True)
    log(client, "t1-med", "watched", note="first idea", time_complexity="O(n)")
    clock.d = D0 + timedelta(days=2)
    log(client, "t1-med", "alone", note="sharper idea", source="resolve")
    html = client.get("/notes").get_data(as_text=True)
    assert "sharper idea" in html and "Earlier notes (1)" in html and "first idea" in html
    assert "Time O(n)" in html and 'data-help="1"' in html
