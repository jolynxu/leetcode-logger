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


# ---- Phase 5 ------------------------------------------------------------------

def test_mixed_session_full_flow(env):
    client, clock, _ = env
    log(client, "t1-easy", "alone", note="n")
    log(client, "t1-med", "alone", note="n")          # T1 covered in phase 1
    assert "start in week 3. This is week 1" in client.get("/").get_data(as_text=True)

    clock.d = D0 + timedelta(days=14)                 # week 3
    assert "Start mixed session" in client.get("/").get_data(as_text=True)
    r = client.post("/mixed/new")
    assert r.status_code == 302 and "/mixed/1" in r.headers["Location"]
    page = client.get("/mixed/1").get_data(as_text=True)
    assert "Topic hidden" in page and "T1-B-Only" in page and "T1-Hard" in page

    prob = client.get("/problem/t1-b-only?source=mixed&mixed=1").get_data(as_text=True)
    assert "topic hidden" in prob and "which pattern do you think applies" in prob
    assert 'name="mixed_session_id" value="1"' in prob and '"requireGuess": true' in prob

    # a guess is required
    r = log(client, "t1-b-only", "hints", source="mixed", mixed_session_id="1")
    assert "Name the pattern" in r.get_data(as_text=True)
    r = log(client, "t1-b-only", "hints", source="mixed", mixed_session_id="1", predicted_pattern="T1")
    html = r.get_data(as_text=True)
    assert "Filed under <strong>T1</strong>" in html and "✓ right" in html
    # once attempted, the problem page shows the topic again
    assert "topic hidden" not in client.get("/problem/t1-b-only?source=mixed&mixed=1").get_data(as_text=True)

    # Today offers to continue, not a second session
    assert "Continue" in client.get("/").get_data(as_text=True)
    assert "/mixed/1" in client.post("/mixed/new").headers["Location"]

    # wrong guess + self-grading toggle
    r = log(client, "t1-hard", "watched", source="mixed", mixed_session_id="1", predicted_pattern="T2")
    html = r.get_data(as_text=True)
    assert "✗ not quite" in html and "Session complete" in html and "right on 1 of 2" in html
    from lctool import db
    aid = db.all_attempts(db.connect(client.application.config["DB_PATH"]))[-1].id
    html = client.post(f"/mixed/1/grade/{aid}", data={"correct": "1"}, follow_redirects=True).get_data(as_text=True)
    assert "right on 2 of 2" in html
    assert "2 of 2 named right in mixed sessions" in client.get("/progress").get_data(as_text=True)

    # mixed problems don't count toward the daily new goal; one session per week
    today = client.get("/").get_data(as_text=True)
    assert "0 / 3 today" in today and "Start mixed session" not in today


def test_mixed_skip_closes_session(env):
    client, clock, _ = env
    log(client, "t1-easy", "alone", note="n")
    log(client, "t1-med", "alone", note="n")
    clock.d = D0 + timedelta(days=14)
    client.post("/mixed/new")
    html = client.post("/mixed/1/skip", follow_redirects=True).get_data(as_text=True)
    assert "Mixed session closed" in html and "Continue" not in html
    clock.d = D0 + timedelta(days=21)                 # next week: offered again
    assert "Start mixed session" in client.get("/").get_data(as_text=True)


def test_mixed_source_without_valid_session_falls_back(env):
    client, _, _ = env
    html = client.get("/problem/t1-easy?source=mixed&mixed=99").get_data(as_text=True)
    assert "topic hidden" not in html and 'value="browse"' in html


def test_focus_topic_and_warmups_on_today(env):
    client, clock, _ = env
    for pid in ["t1-easy", "t1-med", "t2-easy"]:
        log(client, pid, "alone", note="n")
    clock.d = D0 + timedelta(days=1)
    html = client.get("/").get_data(as_text=True)
    assert "Warm-ups" in html and "source=warmup" in html
    html = client.post("/focus", data={"topic": "T2"}, follow_redirects=True).get_data(as_text=True)
    assert "Next topic: T2" in html and "focus: T2" in html
    html = client.post("/focus", data={"topic": ""}, follow_redirects=True).get_data(as_text=True)
    assert "focus:" not in html


# ---- Phase 6: settings page, streak, backup / restore ---------------------------

SETTINGS_FORM = {"daily_new_goal": "1", "resolve_cap": "2", "intervals_days": "1, 5",
                 "timer_understand": "4", "timer_attempt": "20", "timer_recode": "10",
                 "mixed_start_week": "2", "mixed_problem_count": "2", "active_plan": "p",
                 "forced_phase": "", "hards": "", "topic_order": '["T2", "T1", "T3"]'}


def test_settings_page_saves_and_applies(env):
    client, _, _ = env
    html = client.get("/settings").get_data(as_text=True)
    assert "Save settings" in html and "Back up now" in html and 'data-topic="T1"' in html
    r = client.post("/settings", data=SETTINGS_FORM, follow_redirects=True)
    assert "Settings saved." in r.get_data(as_text=True)
    today = client.get("/").get_data(as_text=True)
    assert "0 / 1 today" in today and "T2-Easy" in today and "T1-Easy" not in today   # T2 first now
    assert '"attempt": 20' in client.get("/problem/t1-easy").get_data(as_text=True)
    assert "custom" in client.get("/settings").get_data(as_text=True)


def test_settings_errors_save_nothing(env):
    client, _, _ = env
    r = client.post("/settings", data={**SETTINGS_FORM, "intervals_days": "soon"}, follow_redirects=True)
    assert "Re-solve intervals must be" in r.get_data(as_text=True)
    assert "0 / 3 today" in client.get("/").get_data(as_text=True)


def test_settings_reset(env):
    client, _, _ = env
    client.post("/settings", data=SETTINGS_FORM)
    client.post("/settings/reset")
    assert "0 / 3 today" in client.get("/").get_data(as_text=True)


def test_streak_on_today_and_progress(env):
    client, clock, _ = env
    log(client, "t1-easy", "alone")
    clock.d = D0 + timedelta(days=1)
    html = client.get("/").get_data(as_text=True)
    assert "1 day" in html and "log one today to keep it" in html
    log(client, "t1-med", "alone")
    assert "2 days" in client.get("/").get_data(as_text=True)
    assert "Practice streak" in client.get("/progress").get_data(as_text=True)


def test_backup_export_and_restore(env, tmp_path):
    client, _, _ = env
    log(client, "t1-easy", "watched", note="first note")
    r = client.post("/backup", follow_redirects=True)
    assert "Backed up to" in r.get_data(as_text=True)
    bdir = tmp_path / "backups"
    names = sorted(p.name for p in bdir.iterdir())
    assert len(names) == 2 and names[0].endswith(".db") and names[1].endswith(".json")

    export = client.get("/export.json")
    assert export.headers["Content-Disposition"].startswith("attachment")
    assert json.loads(export.data)["attempts"][0]["note"] == "first note"

    log(client, "t1-med", "alone", note="second")
    r = client.post("/restore", data={"name": names[1]}, follow_redirects=True)
    assert "Restored 1 attempts" in r.get_data(as_text=True)
    notes = client.get("/notes").get_data(as_text=True)
    assert "first note" in notes and "second" not in notes
    assert any(p.name.startswith("before-restore-") for p in bdir.iterdir())


def test_restore_upload_and_bad_file(env):
    import io
    client, _, _ = env
    log(client, "t1-easy", "alone", note="keep me")
    data = client.get("/export.json").data
    r = client.post("/restore", data={"file": (io.BytesIO(b"not a backup"), "x.json")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert "Nothing was changed" in r.get_data(as_text=True)
    r = client.post("/restore", data={"file": (io.BytesIO(data), "x.json")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert "Restored 1 attempts" in r.get_data(as_text=True)
    assert client.post("/restore", data={"name": "../p.db"}).status_code == 404
