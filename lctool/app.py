"""Flask web app. Thin layer: routes gather data and call the pure modules.

The data files are re-read on every request, so edits to data/*.json show up
on refresh without restarting.
"""
from __future__ import annotations

import os
import random
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote_plus

from flask import Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, url_for

from . import alarms as alarms_mod, backup, db, settings
from .catalog import DEFAULT_DATA_DIR, DIFFICULTIES, add_custom_problem, load_catalog, slug_from_leetcode_url
from . import mixed, stats
from .plan import phase_problems, plan_problems, sort_key, topic_order, with_overrides
from .scheduler import ALONE, HINTS, WATCHED, is_resolve, next_state
from .today import STATUSES, build_today, problem_status, review_states

OUTCOME_LABELS = {ALONE: "Solved alone", HINTS: "Solved with hints", WATCHED: "Watched solution"}
STATUS_LABELS = {"new": "New", "due": "Re-solve due", "scheduled": "Re-solve scheduled",
                 "pool": "Interview pool", "solved": "Solved alone"}
PHASE_FIELDS = ("understand", "attempt", "video", "recode")


def current_date() -> date:
    """Today's local date. Set LCTOOL_TODAY=YYYY-MM-DD to pretend it's another day (for testing)."""
    override = os.environ.get("LCTOOL_TODAY")
    return date.fromisoformat(override) if override else date.today()


def create_app(
    data_dir: Path | str | None = None,
    db_path: Path | str | None = None,
    today_fn=current_date,
    alarms: alarms_mod.Alarms | None = None,
    native_notify: bool | None = None,
    backup_dir: Path | str | None = None,
) -> Flask:
    app = Flask(__name__)
    alarms = alarms or alarms_mod.Alarms()
    native = alarms_mod.native_supported() if native_notify is None else native_notify
    app.config.update(
        SECRET_KEY="local-only",  # used only to sign flash messages; app binds to 127.0.0.1
        DATA_DIR=Path(data_dir or DEFAULT_DATA_DIR),
        DB_PATH=db_path,
        BACKUP_DIR=Path(backup_dir) if backup_dir else backup.backup_dir(db_path),
        MAX_CONTENT_LENGTH=64 * 1024 * 1024,  # restore uploads
    )

    # ---- per-request helpers ---------------------------------------------
    def conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
        return g.conn

    @app.teardown_appcontext
    def _close(_exc):
        c = g.pop("conn", None)
        if c is not None:
            c.close()

    def catalog():
        if "catalog" not in g:
            g.catalog = load_catalog(app.config["DATA_DIR"])
        return g.catalog

    def cfg():
        if "cfg" not in g:
            g.cfg = settings.load(conn())
        return g.cfg

    def raw_plan():
        """The active plan as written in data/plans.json."""
        cat = catalog()
        return cat.plans.get(cfg()["active_plan"]) or next(iter(cat.plans.values()))

    def active_plan():
        """The active plan with the topic order and Hards settings applied."""
        if "plan" not in g:
            g.plan = with_overrides(raw_plan(), cfg().get("topic_order"), cfg().get("hards"))
        return g.plan

    @app.before_request
    def _same_origin_posts_only():
        """Block cross-site POSTs, so a web page you visit can't log attempts or fire alarms here."""
        if request.method != "POST":
            return None
        if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            abort(403)
        origin = request.headers.get("Origin")
        if origin and origin != "null" and origin.rstrip("/") != request.host_url.rstrip("/"):
            abort(403)
        return None

    @app.before_request
    def _check_data():
        if request.endpoint in ("static", "healthz") or request.path.startswith("/api/"):
            return None
        cat = catalog()
        if cat.errors:
            return render_template("data_errors.html", errors=cat.errors), 500
        return None

    @app.context_processor
    def _globals():
        return {
            "OUTCOME_LABELS": OUTCOME_LABELS,
            "STATUS_LABELS": STATUS_LABELS,
            "today": today_fn(),
        }

    @app.template_filter("video_links")
    def video_links(p):
        """Solution video: video_url if set, else the NeetCode page (has the video) + a YouTube search."""
        links = []
        if p.video_url:
            links.append(("Solution video", p.video_url))
        if p.neetcode_url:
            links.append(("NeetCode page (video)", p.neetcode_url))
        links.append(("YouTube search", "https://www.youtube.com/results?search_query=" + quote_plus(f"neetcode {p.title}")))
        return links

    @app.template_filter("nice_date")
    def nice_date(d):
        if d is None:
            return ""
        delta = (d - today_fn()).days
        rel = {0: "today", 1: "tomorrow", -1: "yesterday"}.get(delta)
        if rel is None:
            rel = f"in {delta} days" if delta > 0 else f"{-delta} days ago"
        return f"{d.strftime('%a %b')} {d.day} ({rel})"

    @app.template_filter("pct")
    def pct(x):
        return "–" if x is None else f"{round(100 * x)}%"

    @app.template_filter("mins")
    def mins(sec):
        return "" if sec is None else f"{round(sec / 60)}m"

    # ---- pages -------------------------------------------------------------
    def mixed_context(attempts, phase_index):
        cat, plan, today = catalog(), active_plan(), today_fn()
        done_ids = {pid for pid, a in attempts.items() if a}
        covered = mixed.covered_topics(plan, cat, done_ids, phase_index)
        cands = mixed.candidates(plan, cat, done_ids, covered)
        st = mixed.status(db.all_mixed_sessions(conn()), attempts, today,
                          int(cfg()["mixed_start_week"]), len(cands))
        return st, cands

    @app.get("/")
    def today_view():
        cat, plan = catalog(), active_plan()
        attempts = db.attempts_by_problem(conn())
        q = build_today(cat, plan, attempts, cfg(), today_fn())
        ms, _ = mixed_context(attempts, q.phase.index)
        st = stats.streak(stats.attempt_days(attempts), today_fn())
        return render_template("today.html", q=q, plan=plan, cfg=cfg(), ms=ms, streak=st)

    @app.post("/focus")
    def set_focus():
        topic = request.form.get("topic", "").strip() or None
        settings.save(conn(), "focus_topic", topic)
        flash(f"Next topic: {topic}." if topic else "Back to the plan's topic order.", "ok")
        return redirect(url_for("today_view"))

    # ---- weekly mixed sessions ---------------------------------------------
    @app.post("/mixed/new")
    def mixed_new():
        attempts = db.attempts_by_problem(conn())
        q = build_today(catalog(), active_plan(), attempts, cfg(), today_fn())
        st, cands = mixed_context(attempts, q.phase.index)
        if st.state == mixed.IN_PROGRESS:
            return redirect(url_for("mixed_view", sid=st.session.id))
        chosen = mixed.pick(cands, int(cfg()["mixed_problem_count"]), random.Random())
        if not chosen:
            flash("No unsolved problems in the topics you've covered yet.", "error")
            return redirect(url_for("today_view"))
        sid = db.create_mixed_session(conn(), today_fn(), [p.id for p in chosen])
        return redirect(url_for("mixed_view", sid=sid))

    @app.get("/mixed/<int:sid>")
    def mixed_view(sid):
        cat = catalog()
        session = db.get_mixed_session(conn(), sid) or abort(404)
        attempts = db.attempts_by_problem(conn())
        items = []
        for i, pid in enumerate(session.problem_ids, start=1):
            p = cat.problems.get(pid)
            if p is None:
                continue
            mine = [a for a in attempts.get(pid, []) if a.mixed_session_id == sid]
            items.append({"n": i, "p": p, "a": mine[-1] if mine else None})
        graded = [it["a"] for it in items if it["a"] and it["a"].pattern_correct is not None]
        return render_template("mixed.html", session=session, items=items,
                               complete=mixed.is_complete(session, attempts),
                               right=sum(a.pattern_correct for a in graded), graded=len(graded))

    @app.post("/mixed/<int:sid>/skip")
    def mixed_skip(sid):
        db.get_mixed_session(conn(), sid) or abort(404)
        db.close_mixed_session(conn(), sid)
        flash("Mixed session closed. The skipped problems stay in your plan.", "ok")
        return redirect(url_for("today_view"))

    @app.post("/mixed/<int:sid>/grade/<int:aid>")
    def mixed_grade(sid, aid):
        db.set_pattern_correct(conn(), aid, request.form.get("correct") == "1")
        return redirect(url_for("mixed_view", sid=sid))

    @app.get("/browse")
    def browse():
        cat, plan, today = catalog(), active_plan(), today_fn()
        attempts = db.attempts_by_problem(conn())
        states = review_states(attempts, cfg()["intervals_days"])
        f = {k: request.args.get(k, "").strip() for k in ("q", "topic", "difficulty", "list", "status")}

        rows = []
        for p in sorted(cat.problems.values(), key=sort_key(plan, cat)):
            atts = attempts.get(p.id, [])
            status = problem_status(states.get(p.id), bool(atts), today)
            if f["q"] and f["q"].lower() not in p.title.lower() and f["q"].lower() not in p.id:
                continue
            if f["topic"] and p.topic != f["topic"]:
                continue
            if f["difficulty"] and p.difficulty != f["difficulty"]:
                continue
            if f["list"] and f["list"] not in p.lists:
                continue
            if f["status"] and status != f["status"]:
                continue
            rows.append({"p": p, "status": status, "state": states.get(p.id),
                         "last": atts[-1] if atts else None, "n": len(atts)})
        counts = Counter(r["status"] for r in rows)
        return render_template(
            "browse.html", rows=rows, f=f, counts=counts,
            topics=topic_order(plan, cat), difficulties=DIFFICULTIES,
            lists=list(cat.lists.values()), statuses=STATUSES,
        )

    @app.get("/problem/<pid>")
    def problem(pid):
        cat = catalog()
        p = cat.problems.get(pid) or abort(404)
        atts = db.attempts_by_problem(conn()).get(pid, [])
        state = review_states({pid: atts}, cfg()["intervals_days"]).get(pid) if atts else None
        source = request.args.get("source", "browse")
        if source not in db.SOURCES:
            source = "browse"
        mixed_id, hide_topic = None, False
        if source == "mixed":
            session = db.get_mixed_session(conn(), request.args.get("mixed", type=int) or 0)
            if session and pid in session.problem_ids:
                mixed_id = session.id
                hide_topic = not any(a.mixed_session_id == mixed_id for a in atts)
            else:
                source = "browse"
        if is_resolve(state) and source in ("browse", "today"):
            source = "resolve"
        minutes = {**settings.DEFAULTS["timer_minutes"], **(cfg().get("timer_minutes") or {})}
        timer_cfg = {
            "pid": p.id,
            "minutes": minutes,
            "native": native,
            "alarmUrl": url_for("api_alarm"),
            "alarmCancelUrl": url_for("api_alarm_cancel"),
            "videoLinks": [{"label": label, "url": url} for label, url in video_links(p)],
            "title": p.title,
            "requireGuess": hide_topic,
        }
        return render_template(
            "problem.html", p=p, atts=list(reversed(atts)), state=state, timer_cfg=timer_cfg,
            mixed_id=mixed_id, hide_topic=hide_topic, guess_options=topic_order(active_plan(), cat),
            status=problem_status(state, bool(atts), today_fn()),
            source=source, list_names={l.id: l.name for l in cat.lists.values()},
        )

    @app.get("/progress")
    def progress():
        cat, plan, today = catalog(), active_plan(), today_fn()
        attempts = db.attempts_by_problem(conn())
        intervals = cfg()["intervals_days"]
        states = review_states(attempts, intervals)
        done_ids = {pid for pid, a in attempts.items() if a}

        scope = request.args.get("scope", "plan")
        if scope.startswith("list:") and scope[5:] in cat.lists:
            scope_problems, scope_label = cat.in_list(scope[5:]), "in " + cat.lists[scope[5:]].name
        elif scope == "all":
            scope_problems, scope_label = list(cat.problems.values()), "problems in total"
        else:
            scope, scope_problems, scope_label = "plan", plan_problems(plan, cat), "in your plan"

        return render_template(
            "progress.html", plan=plan, scope=scope, scope_label=scope_label,
            lists=list(cat.lists.values()),
            head=stats.headline(scope_problems, attempts),
            rows=stats.topic_rows(scope_problems, topic_order(plan, cat), attempts, states, today),
            phases=stats.phase_meters(plan, cat, done_ids),
            list_meters=stats.list_meters(cat, done_ids),
            rs=stats.resolve_stats(attempts, intervals, today),
            ps=stats.pattern_stats(attempts),
            streak=stats.streak(stats.attempt_days(attempts), today),
        )

    @app.get("/notes")
    def notes():
        cat, plan = catalog(), active_plan()
        groups = stats.notes_by_topic(cat, plan, db.attempts_by_problem(conn()))
        return render_template("notes.html", groups=groups, total=sum(len(es) for _, es in groups))

    @app.post("/problem/<pid>/attempt")
    def log_attempt(pid):
        cat = catalog()
        p = cat.problems.get(pid) or abort(404)
        form = request.form
        outcome = form.get("outcome", "")
        note = form.get("note", "").strip()
        errors = []
        if outcome not in OUTCOME_LABELS:
            errors.append("Pick an outcome.")
        if not note:
            errors.append("Write the one-line note: pattern + key insight.")
        secs = {}
        for k in PHASE_FIELDS:
            raw = form.get(f"{k}_min", "").strip()
            if raw:
                try:
                    secs[k] = max(0, round(float(raw) * 60))
                except ValueError:
                    errors.append(f"{k.title()} minutes must be a number.")
        source = form.get("source", "browse")
        source = source if source in db.SOURCES else "browse"
        mixed_id = guess = correct = None
        if source == "mixed":
            session = db.get_mixed_session(conn(), form.get("mixed_session_id", type=int) or 0)
            if not session or pid not in session.problem_ids:
                source = "browse"
            else:
                mixed_id = session.id
                guess = form.get("predicted_pattern", "").strip()
                if not guess:
                    errors.append("Name the pattern you think applies (before you start coding).")
                correct = guess == p.topic
        if errors:
            for e in errors:
                flash(e, "error")
            return redirect(url_for("problem", pid=pid, source=source, mixed=mixed_id))

        today = today_fn()
        intervals = cfg()["intervals_days"]
        prior = db.attempts_by_problem(conn()).get(pid, [])
        before = review_states({pid: prior}, intervals).get(pid) if prior else None
        db.add_attempt(
            conn(), problem_id=pid, practice_date=today, source=source, outcome=outcome,
            understand_sec=secs.get("understand"), attempt_sec=secs.get("attempt"),
            video_sec=secs.get("video"), recode_sec=secs.get("recode"),
            note=note, time_complexity=form.get("time_complexity", ""),
            space_complexity=form.get("space_complexity", ""),
            started_at=form.get("started_at") or None,
            finished_at=datetime.now().isoformat(timespec="seconds"),
            mixed_session_id=mixed_id, predicted_pattern=guess, pattern_correct=correct,
        )
        after = next_state(before, outcome, today, intervals)
        flash(f"Logged {p.title}: {OUTCOME_LABELS[outcome].lower()}. " + _schedule_message(before, after, nice_date), "ok")
        if mixed_id:
            verdict = "you got it" if correct else f"you said {guess}"
            flash(f"Pattern: filed under {p.topic}, {verdict}.", "ok" if correct else "error")
            return redirect(url_for("mixed_view", sid=mixed_id))
        return redirect(url_for("today_view"))

    @app.route("/problems/new", methods=["GET", "POST"])
    def new_problem():
        cat, plan = catalog(), active_plan()
        form = request.form
        if request.method == "POST":
            lc = form.get("leetcode_url", "").strip()
            pid = form.get("id", "").strip().lower() or slug_from_leetcode_url(lc)
            topic = form.get("new_topic", "").strip() or form.get("topic", "")
            raw = {
                "id": pid, "title": form.get("title", "").strip(), "topic": topic,
                "difficulty": form.get("difficulty", ""), "leetcode_url": lc,
                "neetcode_url": form.get("neetcode_url", "").strip(),
                "video_url": form.get("video_url", "").strip(),
                "lists": form.getlist("lists"),
            }
            if not pid:
                errors = ["Give a LeetCode URL like https://leetcode.com/problems/two-sum/ (or an id)."]
            else:
                errors = add_custom_problem(app.config["DATA_DIR"], raw)
            if not errors:
                flash(f"Added {raw['title']}.", "ok")
                return redirect(url_for("problem", pid=pid))
            for e in errors:
                flash(e, "error")
        return render_template(
            "new_problem.html", form=form, topics=topic_order(plan, cat),
            difficulties=DIFFICULTIES, lists=list(cat.lists.values()),
        )

    # ---- settings, backup and restore -------------------------------------
    @app.get("/settings")
    def settings_view():
        cat, plan = catalog(), raw_plan()
        current = cfg()
        order = topic_order(active_plan(), cat)
        return render_template(
            "settings.html", c=current, plans=list(cat.plans.values()), plan=plan,
            order=order, custom_order=current.get("topic_order") is not None,
            minutes={**settings.DEFAULTS["timer_minutes"], **(current.get("timer_minutes") or {})},
            lists={l.id: l.name for l in cat.lists.values()},
            phase_sizes={ph.id: len(phase_problems(active_plan(), ph, cat)) for ph in plan.phases},
            backups=backup.list_backups(app.config["BACKUP_DIR"])[:12],
            backup_dir=app.config["BACKUP_DIR"], db_file=Path(app.config["DB_PATH"] or db.db_path()),
            D=settings.DEFAULTS,
        )

    @app.post("/settings")
    def settings_save():
        cat = catalog()
        values, errors = settings.from_form(request.form, cat.plans, cat.topics())
        if errors:
            for e in errors:
                flash(e, "error")
            return redirect(url_for("settings_view"))
        for k, v in values.items():
            settings.save(conn(), k, v)
        if values.get("active_plan") != cfg()["active_plan"]:
            settings.save(conn(), "focus_topic", None)
        flash("Settings saved.", "ok")
        return redirect(url_for("settings_view"))

    @app.post("/settings/reset")
    def settings_reset():
        settings.reset(conn())
        flash("Settings are back to the defaults.", "ok")
        return redirect(url_for("settings_view"))

    @app.post("/backup")
    def backup_now():
        paths = backup.make_backup(conn(), app.config["BACKUP_DIR"])
        flash(f"Backed up to {paths[0].parent}: {', '.join(p.name for p in paths)}.", "ok")
        return redirect(url_for("settings_view") + "#backup")

    @app.get("/export.json")
    def export_download():
        name = f"lctool-export-{today_fn().isoformat()}.json"
        return Response(backup.export_json(conn()), mimetype="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/restore")
    def restore_view():
        bdir = app.config["BACKUP_DIR"]
        name = request.form.get("name", "")
        upload = request.files.get("file")
        if name:
            match = [b for b in backup.list_backups(bdir) if b.name == name]
            if not match:
                abort(404)
            raw = match[0].path.read_bytes()
        elif upload and upload.filename:
            raw = upload.read()
        else:
            flash("Choose a backup file to restore.", "error")
            return redirect(url_for("settings_view") + "#backup")
        try:
            counts, safety = backup.restore(conn(), raw, bdir)
        except backup.BackupError as e:
            flash(f"Nothing was changed. {e}", "error")
            return redirect(url_for("settings_view") + "#backup")
        flash(f"Restored {counts['attempts']} attempts, {counts['mixed_sessions']} mixed sessions and "
              f"{counts['settings']} settings. Your data from before is saved as {safety.name}.", "ok")
        return redirect(url_for("today_view"))

    @app.post("/backups/open")
    def backups_open():
        bdir = app.config["BACKUP_DIR"]
        bdir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "darwin" and not app.config.get("TESTING"):
            import subprocess
            subprocess.Popen(["open", str(bdir)])
        return redirect(url_for("settings_view") + "#backup")

    @app.get("/healthz")
    def healthz():
        return "ok"

    @app.after_request
    def _tag(resp):
        resp.headers["X-App"] = "lctool"
        return resp

    # ---- timer alarms (JSON) --------------------------------------------------
    @app.post("/api/alarm")
    def api_alarm():
        body = request.get_json(silent=True) or {}
        key, at_ms = str(body.get("key", ""))[:100], body.get("at_ms")
        if not key or not isinstance(at_ms, (int, float)):
            return jsonify(ok=False, error="need key and at_ms"), 400
        if not native:
            return jsonify(ok=False, native=False)
        ok = alarms.set(key, at_ms / 1000, str(body.get("title", "Time's up")), str(body.get("body", "")))
        return jsonify(ok=ok, native=True)

    @app.post("/api/alarm/cancel")
    def api_alarm_cancel():
        body = request.get_json(silent=True) or {}
        alarms.cancel(str(body.get("key", ""))[:100])
        return jsonify(ok=True)

    app.extensions["lctool_alarms"] = alarms
    return app


def _schedule_message(before, after, fmt) -> str:
    if after is None:
        return "Not queued for re-solve." if before is None else ""
    if after.in_pool:
        return "Moved to the before-interviews pool." if not (before and before.in_pool) else "Still in the interview pool."
    if before is not None and after == before:
        return f"Solved before it was due, so the schedule is unchanged (still due {fmt(after.due)})."
    if before is not None and after.step == 0 and after.lapses > before.lapses:
        return f"Re-solve reset to the start: due {fmt(after.due)}."
    return f"Re-solve due {fmt(after.due)}."


def serve(port: int = 5050, open_browser: bool = True) -> None:
    backup.startup_backup()
    app = create_app()
    url = f"http://127.0.0.1:{port}/"
    if open_browser and not os.environ.get("WERKZEUG_RUN_MAIN"):
        import threading
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    print(f"lctool running at {url}  (Ctrl+C to stop)")
    app.run(host="127.0.0.1", port=port, debug=False)
