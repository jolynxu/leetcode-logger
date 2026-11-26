// Per-problem session: Understand → Attempt → (Watch solution → Re-code) → Note.
//
// Time is measured from timestamps, not by counting ticks, so it stays right
// when the tab sleeps. State is saved in localStorage, so a refresh or closing
// the window doesn't lose a session. When a countdown ends, the server shows a
// macOS notification (see alarms.py); without that, the browser plays a beep and
// shows a browser notification. Overtime keeps counting, so the actual time
// spent is recorded.
(() => {
  "use strict";
  const cfgEl = document.getElementById("session-config");
  if (!cfgEl) return;
  const CFG = JSON.parse(cfgEl.textContent);
  const KEY = "lctool.session." + CFG.pid;
  const MIN = 60000;
  const EXTEND_MIN = 5;
  const TIMED = ["understand", "attempt", "video", "recode"];
  const STEP = {
    understand: { n: 1, label: "Understand", countdown: true,
      hint: "Read the problem, work the examples by hand, list the edge cases.",
      upTitle: "Understand: time's up", upBody: "Start the attempt: brute force first, then optimize." },
    attempt: { n: 2, label: "Attempt", countdown: true,
      hint: "Brute force first, then optimize.",
      upTitle: "Attempt: time's up", upBody: "Stuck? Watch the solution, then re-code it from scratch." },
    video: { n: 3, label: "Watch the solution", countdown: false,
      hint: "Watch until you understand the idea, then close the video." },
    recode: { n: 4, label: "Re-code from scratch", countdown: true,
      hint: "Video closed. Write it again from a blank editor.",
      upTitle: "Re-code: time's up", upBody: "Wrap up and write your one-line note." },
    note: { n: 5, label: "Write your note", countdown: false,
      hint: "One line: pattern + key insight. Check the outcome and minutes, then save." },
  };

  const $ = (id) => document.getElementById(id);
  const now = () => Date.now();
  let S = load();
  let audio = null;
  const baseTitle = document.title;

  // ---- state ----------------------------------------------------------------
  function fresh() {
    const steps = {};
    for (const k of TIMED) {
      steps[k] = { elapsed: 0, since: null, used: false, alerted: false,
                   planned: STEP[k].countdown ? (Number(CFG.minutes[k]) || 0) * MIN : null };
    }
    return { v: 1, startedAt: new Date().toISOString(), step: "understand", watched: false, steps };
  }
  function load() {
    try {
      const s = JSON.parse(localStorage.getItem(KEY));
      return s && s.v === 1 ? s : null;
    } catch { return null; }
  }
  function save() {
    if (S) localStorage.setItem(KEY, JSON.stringify(S));
    else localStorage.removeItem(KEY);
  }
  const cur = () => (S && S.steps[S.step]) || null;
  const elapsed = (st) => st.elapsed + (st.since ? now() - st.since : 0);
  const remaining = (st) => st.planned - elapsed(st);
  function run(st) { if (st && !st.since) { st.since = now(); st.used = true; } }
  function stop(st) { if (st && st.since) { st.elapsed += now() - st.since; st.since = null; } }

  // ---- alarms (server-side notification) -----------------------------------
  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(body) }).catch(() => {});
  }
  function syncAlarm() {
    if (!CFG.native) return;
    const st = cur();
    if (st && st.planned && st.since && remaining(st) > 0) {
      const info = STEP[S.step];
      post(CFG.alarmUrl, { key: CFG.pid, at_ms: now() + remaining(st),
                           title: `${info.upTitle} · ${CFG.title}`, body: info.upBody });
    } else {
      post(CFG.alarmCancelUrl, { key: CFG.pid });
    }
  }

  // ---- in-page alerts --------------------------------------------------------
  function unlockAudio() {
    try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); audio.resume(); }
    catch { audio = null; }
  }
  function beep() {
    if (!audio) return;
    audio.resume();
    [0, 0.35, 0.7].forEach((t) => {
      const o = audio.createOscillator(), g = audio.createGain();
      o.frequency.value = 880; o.type = "sine";
      g.gain.setValueAtTime(0.0001, audio.currentTime + t);
      g.gain.exponentialRampToValueAtTime(0.3, audio.currentTime + t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + t + 0.25);
      o.connect(g).connect(audio.destination);
      o.start(audio.currentTime + t); o.stop(audio.currentTime + t + 0.3);
    });
  }
  function timeUp(step) {
    const info = STEP[step];
    if (!CFG.native) {
      beep();
      if ("Notification" in window && Notification.permission === "granted") {
        try { new Notification(info.upTitle, { body: info.upBody }); } catch {}
      }
    }
  }

  // ---- actions ---------------------------------------------------------------
  const guessEl = () => document.getElementById("pattern-guess");
  function start() {
    if (CFG.requireGuess) {
      const g = guessEl();
      if (g && !g.value) {
        const hint = $("guess-hint");
        if (hint) hint.hidden = false;
        g.focus();
        return;
      }
    }
    unlockAudio();
    if (!CFG.native && "Notification" in window && Notification.permission === "default") {
      Notification.requestPermission();
    }
    S = fresh();
    if (CFG.requireGuess && guessEl()) S.guess = guessEl().value;
    run(S.steps.understand);
    commit();
  }
  function go(step) {
    stop(cur());
    S.step = step;
    if (step === "video") S.watched = true;
    run(cur());
    commit();
    if (step === "note") toNote(true);
  }
  function togglePause() {
    const st = cur();
    if (!st) return;
    st.since ? stop(st) : run(st);
    commit();
  }
  function extend() {
    const st = cur();
    if (!st || !st.planned) return;
    st.planned += EXTEND_MIN * MIN;
    if (remaining(st) > 0) st.alerted = false;
    commit();
  }
  function reset() {
    if (S && !confirm("Reset this session? The timers for this attempt are discarded.")) return;
    S = null;
    commit();
    document.title = baseTitle;
  }
  function commit() { save(); syncAlarm(); render(); }

  // Copy the timer minutes into the log form (you can still edit them there).
  function toNote(focus, onlyEmpty = false) {
    if (!S) return;
    for (const k of TIMED) {
      const st = S.steps[k], input = document.querySelector(`[name="${k}_min"]`);
      if (input && st.used && !(onlyEmpty && input.value)) input.value = (elapsed(st) / MIN).toFixed(1);
    }
    const started = document.querySelector('[name="started_at"]');
    if (started) started.value = S.startedAt;
    if (S.watched) {
      const r = document.querySelector('input[name="outcome"][value="watched"]');
      if (r) r.checked = true;
    }
    if (focus) {
      const form = $("log-form");
      form.classList.add("highlight");
      form.scrollIntoView({ behavior: "smooth", block: "start" });
      setTimeout(() => $("note").focus({ preventScroll: true }), 300);
    }
  }

  // ---- rendering -------------------------------------------------------------
  const fmt = (ms) => {
    const s = Math.floor(Math.abs(ms) / 1000);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  };
  const show = (id, on) => { const el = $(id); if (el) el.hidden = !on; };

  function render() {
    show("session-idle", !S);
    show("session-live", !!S);
    if (!S) return;
    const info = STEP[S.step], st = cur();
    if (S.guess) {
      const g = guessEl(), shown = $("guess-shown");
      if (g && !g.value) g.value = S.guess;   // restore after a refresh
      if (shown) shown.textContent = S.guess;
    }
    $("step-label").textContent = `Step ${info.n} of 5 · ${info.label}`;
    $("step-hint").textContent = info.hint;

    let over = false, paused = false;
    if (st) {
      paused = !st.since;
      if (st.planned) {
        const rem = remaining(st);
        over = rem < 0;
        $("clock").textContent = (over ? "+" : "") + fmt(rem);
        $("bar").style.width = Math.min(100, (100 * elapsed(st)) / st.planned) + "%";
      } else {
        $("clock").textContent = fmt(elapsed(st));
        $("bar").style.width = "0%";
      }
    }
    $("clock").classList.toggle("over", over);
    $("clock").classList.toggle("paused", paused);
    show("clock-wrap", !!st);
    show("paused-tag", paused && !!st);
    $("btn-pause").textContent = paused ? "Resume" : "Pause";
    show("btn-pause", !!st);
    show("btn-extend", !!(st && st.planned));
    show("btn-understood", S.step === "understand");
    show("btn-solved", S.step === "attempt");
    show("btn-stuck", S.step === "attempt");
    show("btn-watched", S.step === "video");
    show("btn-recoded", S.step === "recode");
    show("video-links", S.step === "video" || (S.step === "attempt" && over));
    show("timeup", over);
    if (over) $("timeup").textContent = S.step === "attempt"
      ? "Time's up. If you're stuck, watch the solution (links below), then re-code it from scratch."
      : `Time's up. ${info.upBody || ""}`;

    const summary = TIMED.filter((k) => S.steps[k].used)
      .map((k) => `${STEP[k].label} ${fmt(elapsed(S.steps[k]))}`).join(" · ");
    $("summary").textContent = summary;
    document.title = st ? `${over ? "+" : ""}${fmt(st.planned ? remaining(st) : elapsed(st))} ${info.label} · ${CFG.title}` : baseTitle;
  }

  function tick() {
    const st = cur();
    if (st && st.planned && st.since && !st.alerted && remaining(st) <= 0) {
      st.alerted = true;
      save();
      timeUp(S.step);
    }
    render();
  }

  // ---- wire up ---------------------------------------------------------------
  const on = (id, fn) => { const el = $(id); if (el) el.addEventListener("click", fn); };
  on("btn-start", start);
  on("btn-pause", togglePause);
  on("btn-extend", extend);
  on("btn-understood", () => go("attempt"));
  on("btn-solved", () => go("note"));
  on("btn-stuck", () => go("video"));
  on("btn-watched", () => go("recode"));
  on("btn-recoded", () => go("note"));
  on("btn-reset", reset);

  $("log-form").addEventListener("submit", () => {
    if (S) {
      if (S.step !== "note") { stop(cur()); toNote(false, true); }
      S = null;
      commit();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea, select") || !S || !cur()) return;
    if (e.code === "Space") { e.preventDefault(); togglePause(); }
  });

  if (S) { syncAlarm(); if (S.step === "note") toNote(false); }
  render();
  setInterval(tick, 250);
})();
