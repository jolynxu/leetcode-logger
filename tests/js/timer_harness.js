// Fake DOM + fake clock to exercise lctool/static/timer.js in JavaScriptCore (see tests/test_timer_js.py).
let T = 1_800_000_000_000;
Date.now = () => T;
const els = {}, posts = [], store = {};
function el(id) {
  return els[id] || (els[id] = {
    id, hidden: false, textContent: "", value: "", checked: false, style: {}, listeners: {},
    classList: { s: new Set(), toggle(c, on) { on ? this.s.add(c) : this.s.delete(c); }, add(c) { this.s.add(c); }, contains(c) { return this.s.has(c); } },
    addEventListener(t, f) { (this.listeners[t] ||= []).push(f); },
    click() { (this.listeners.click || []).forEach((f) => f({})); },
    scrollIntoView() {}, focus() {},
  });
}
const MODE = arguments[1] || "flow";
const cfg = { pid: "two-sum", minutes: { understand: 5, attempt: 25, recode: 15 }, native: true,
  alarmUrl: "/api/alarm", alarmCancelUrl: "/api/alarm/cancel", videoLinks: [], title: "Two Sum",
  requireGuess: MODE === "guess" };
el("guess-hint").hidden = true;
el("session-config").textContent = JSON.stringify(cfg);
const byName = { understand_min: el("in-understand"), attempt_min: el("in-attempt"), video_min: el("in-video"),
  recode_min: el("in-recode"), started_at: el("in-started") };
const radios = { alone: el("r-alone"), hints: el("r-hints"), watched: el("r-watched") };
var document = {
  title: "Two Sum · lctool",
  getElementById: el,
  querySelector(sel) {
    let m = sel.match(/^\[name="(\w+)"\]$/); if (m) return byName[m[1]] || null;
    m = sel.match(/value="(\w+)"/); if (m) return radios[m[1]];
    return null;
  },
  addEventListener() {},
};
var window = {};
var localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } };
var fetch = (url, opts) => { posts.push([url, JSON.parse(opts.body)]); return { catch() {} }; };
var confirm = () => true;
var setTimeout = (f) => f();
let ticker = null;
var setInterval = (f) => { ticker = f; };
const adv = (ms) => { T += ms; ticker(); };
const MIN = 60000;
let fails = 0;
const eq = (name, got, want) => { if (got !== want) { fails++; print(`FAIL ${name}: got ${JSON.stringify(got)} want ${JSON.stringify(want)}`); } else print(`ok   ${name}`); };

load(arguments[0]);

if (MODE === "guess") {
  // Mixed session: Start is refused until a pattern is chosen.
  el("btn-start").click();
  eq("start refused without a guess", el("session-live").hidden, true);
  eq("hint shown", el("guess-hint").hidden, false);
  el("pattern-guess").value = "Sliding Window";
  el("btn-start").click();
  eq("starts once guessed", el("session-live").hidden, false);
  eq("guess shown while coding", el("guess-shown").textContent, "Sliding Window");
  eq("guess saved with the session", JSON.parse(store["lctool.session.two-sum"]).guess, "Sliding Window");
  el("pattern-guess").value = "";          // e.g. the page was refreshed
  adv(1000);
  eq("guess restored after refresh", el("pattern-guess").value, "Sliding Window");
  print(fails ? `\n${fails} FAILED` : "\nall timer checks passed");
  throw new Error(fails ? "failed" : "done");  // stop here; the flow checks below are for the default mode
}

eq("idle shown", el("session-idle").hidden, false);
el("btn-start").click();
eq("live shown", el("session-live").hidden, false);
eq("step 1 label", el("step-label").textContent, "Step 1 of 5 · Understand");
eq("clock 5:00", el("clock").textContent, "5:00");
eq("alarm set for understand end", posts.at(-1)[1].at_ms, T + 5 * MIN);
adv(2 * MIN);
eq("counts down", el("clock").textContent, "3:00");
el("btn-pause").click();
eq("pause cancels alarm", posts.at(-1)[0], "/api/alarm/cancel");
adv(10 * MIN);
eq("paused holds", el("clock").textContent, "3:00");
eq("pause label", el("btn-pause").textContent, "Resume");
el("btn-pause").click();
eq("resume re-arms alarm", posts.at(-1)[1].at_ms, T + 3 * MIN);
adv(3 * MIN + 1000);
eq("overtime shown", el("clock").textContent, "+0:01");
eq("over class", el("clock").classList.contains("over"), true);
eq("time's up banner", el("timeup").hidden, false);
el("btn-understood").click();
eq("step 2", el("step-label").textContent, "Step 2 of 5 · Attempt");
eq("attempt 25:00", el("clock").textContent, "25:00");
eq("solved/stuck buttons", [el("btn-solved").hidden, el("btn-stuck").hidden].join(), "false,false");
el("btn-extend").click();
eq("+5 min", el("clock").textContent, "30:00");
eq("extend re-arms", posts.at(-1)[1].at_ms, T + 30 * MIN);
// refresh mid-session: state survives in localStorage
const saved = JSON.parse(store["lctool.session.two-sum"]);
eq("persisted step", saved.step, "attempt");
adv(31 * MIN);
eq("attempt overtime", el("clock").textContent, "+1:00");
eq("video links on time-up", el("video-links").hidden, false);
el("btn-stuck").click();
eq("step 3", el("step-label").textContent, "Step 3 of 5 · Watch the solution");
eq("stopwatch starts 0:00", el("clock").textContent, "0:00");
eq("no +5 on stopwatch", el("btn-extend").hidden, true);
adv(10 * MIN);
eq("stopwatch counts up", el("clock").textContent, "10:00");
el("btn-watched").click();
eq("step 4", el("step-label").textContent, "Step 4 of 5 · Re-code from scratch");
eq("recode 15:00", el("clock").textContent, "15:00");
adv(9 * MIN);
el("btn-recoded").click();
eq("step 5", el("step-label").textContent, "Step 5 of 5 · Write your note");
eq("note cancels alarm", posts.at(-1)[0], "/api/alarm/cancel");
eq("understand min", byName.understand_min.value, "5.0");   // 5:01 actual
eq("attempt min", byName.attempt_min.value, "31.0");
eq("video min", byName.video_min.value, "10.0");
eq("recode min", byName.recode_min.value, "9.0");
eq("outcome preselected", radios.watched.checked, true);
eq("started_at filled", byName.started_at.value.length > 10, true);
eq("form highlighted", el("log-form").classList.contains("highlight"), true);
adv(5 * MIN);
eq("note step: times frozen", byName.attempt_min.value, "31.0");
(el("log-form").listeners.submit || []).forEach((f) => f({}));
eq("submit clears session", "lctool.session.two-sum" in store, false);
eq("idle again", el("session-idle").hidden, false);

// Submitting mid-session keeps hand-typed minutes, fills the empty ones
el("btn-start").click(); adv(4 * MIN); el("btn-understood").click(); adv(12 * MIN);
byName.understand_min.value = "6"; byName.attempt_min.value = "";
(el("log-form").listeners.submit || []).forEach((f) => f({}));
eq("typed minutes kept", byName.understand_min.value, "6");
eq("empty filled from timer", byName.attempt_min.value, "12.0");
print(fails ? `\n${fails} FAILED` : "\nall timer checks passed");
