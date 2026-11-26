# lctool

A local, single-user practice tracker for LeetCode / NeetCode. It enforces the study method in [docs/study-method.md](docs/study-method.md):
- the Blind 75, then the rest of the NeetCode 150
- a timed loop for each problem
- spaced re-solves
- weekly mixed sessions

It has no accounts and needs no cloud. Python 3.11+ is the only requirement.


## Run it

**As a Mac app (recommended):**
1. Run `./run.sh make-app` once. It builds `~/Applications/lctool.app`.
2. Open it from Spotlight, or drag it to the Dock. It opens in its own window; closing the window quits it.
3. If you move the project folder, run `make-app` again. Launch errors go to `~/Library/Logs/lctool.log`.

**In a browser / from the terminal:**

```bash
./run.sh           # start the app at http://127.0.0.1:5050 and open your browser (Ctrl+C stops it)
./run.sh desktop   # same app in its own window, started from the terminal
./run.sh check     # validate the data files and print counts per list / topic / phase
./run.sh test      # run the unit tests
./run.sh backup    # save a backup (.db + .json) to backups/
./run.sh restore backups/lctool-2026-11-26-093000.json   # replace your history with a backup
./run.sh set daily_new_goal 2    # change a setting from the terminal (value is JSON)
```

The first run creates `.venv/` and installs Flask and pytest. Options: `./run.sh serve --port 8000 --no-browser`.

The app only listens on 127.0.0.1, so it can't be reached from other machines.

## Using it

- **Today**:
  - Your streak: days in a row with at least one logged attempt. It stays alive until today is over, with a reminder if you haven't logged anything yet.
  - Re-solves that are due, oldest first. At most `resolve_cap` (default 3) a day; the rest roll over.
  - Then your new problems for the day (`daily_new_goal`, default 3). They come from the next unfinished topic in the active phase, Easy before Medium.
  - In Phase 2:
    - **Warm-ups**: before a topic's new problems, re-solves of Blind 75 problems from that topic, the ones you needed help on most first. The current topic gets 2; any other topic today's new problems spill into gets 1.
    - **Weakest topics**: the three with the highest help rate that still have problems left. **Focus next** moves a topic's problems to the front; nothing reorders until you pick.
    - An optional **Try a Hard**.
  - **Weekly mixed session**, from week 3 (counted from your first attempt; `mixed_start_week`):
    - 2–3 problems you haven't attempted (`mixed_problem_count`, default 3), from topics you've finished in the current phase, in random order, with the topic hidden.
    - Before you start the timer, pick the pattern you think applies. It's graded against the problem's topic and revealed after you log the attempt.
    - Patterns overlap, so you can mark your own guess right or wrong. Accuracy shows on Progress.
    - One session per calendar week. An unfinished session is offered again until you finish it or skip the rest.
    - Mixed problems don't count toward the daily new goal, but their re-solves are scheduled as usual.
- **Problem page**: press **Start session** to run the loop with timers:
  1. Understand (5 min)
  2. Attempt (25 min). Then either "Solved it", or "Stuck: watch solution", which opens the video links.
  3. Watch the solution (stopwatch)
  4. Re-code from scratch (15 min)
  5. Note

  Each countdown can be paused (or press Space), extended (+5 min) or ended early. When it runs out you get a macOS notification, even if the window is in the background, and the clock keeps counting overtime, so the real time is recorded. At the end, the minutes are filled into the log form, where you can still edit them. Add:
  - outcome
  - the one-line note (required)
  - complexity (optional)

  Saving tells you when the re-solve is due. A session survives a refresh or closing the window.

  Change step lengths on the Settings page.
  Notifications come from macOS's Script Editor; if you don't see them, allow it under System Settings → Notifications.
- **Browse**: search by title and filter by topic, difficulty, list or status. You can start any problem from here. Those attempts are scheduled the same way as queued ones, and a new problem started here counts toward the day's goal.
- **Progress**:
  - Headline numbers: problems done, solved alone on first try, re-solves due, re-solve success rate, and pattern-recognition accuracy from mixed sessions.
  - Progress bars for each phase (plus the Hard pool) and each list.
  - A per-topic table: done / total; solved alone vs needed help on the first try; help rate (share of all attempts, re-solves included, not solved alone); and re-solves due. Switch it between your plan, any list, or all problems.
  - Re-solve success by stage.
- **Notes**: your latest one-line note per problem, grouped by topic in study order, with complexity and earlier notes.
  - Search filters as you type.
  - "Only problems I needed help on" narrows it to your weak spots.
  - **Print** gives a clean sheet.
- **Add problem**: saves to `data/problems.custom.json` and adds it to the lists you tick.
- **Settings**:
  - Daily load: new problems per day, re-solve cap, re-solve intervals.
  - Timer lengths, and when mixed sessions start and how many problems they have.
  - Study plan: active plan, automatic phase or stay in one, Hards (plan default / separate pool / in the daily queue / off), and topic order (move topics up and down).
  - Backup and restore (below).

**Trying out future dates:** `LCTOOL_TODAY=2026-12-01 LCTOOL_DB=/tmp/try.db ./run.sh` runs the app as if it were that day, against a scratch database.

## Where data lives

| What | Where | Edit by hand? |
|---|---|---|
| Problems (NeetCode 150 seed) | `data/problems.json` | yes |
| Your own custom problems | `data/problems.custom.json` (optional, same format) | yes |
| Lists (Blind 75, NeetCode 150, yours) | `data/lists.json` | yes |
| Study plans (phases, topic order, Hards) | `data/plans.json` | yes |
| Your history (attempts, notes, settings) | `userdata/progress.db` (SQLite, gitignored) | no, use the app |
| Backups | `backups/` (gitignored) | no |

Set `LCTOOL_DB=/path/to/file.db` to keep the database somewhere else. Its backups then go to a `backups` folder next to it, or to `LCTOOL_BACKUPS` if you set that.

### Backups
- **Automatic:** when the app starts, it copies the database to `backups/auto-YYYY-MM-DD.db`, once a day. The newest 14 are kept.
- **Manual:** **Back up now** on the Settings page (or `./run.sh backup`) saves `lctool-<date-time>.db` and a readable `lctool-<date-time>.json`. Manual backups are never deleted. **Download export** saves the same JSON wherever you like.
- **Restore:** pick a backup from the list on the Settings page, upload a `.json` or `.db` file, or run `./run.sh restore FILE`. Restoring replaces all attempts, notes, mixed sessions and settings. Your current data is saved first as `before-restore-<date-time>.db`, so a restore can be undone the same way.
- Backups live in the project folder. To survive losing it, copy them somewhere else now and then.

Your progress is stored **per problem** (keyed by its LeetCode slug), never per list or plan. Switching plans or editing lists never loses attempts, notes or re-solve schedules. A problem you've done counts as done in every list that includes it.

After editing any data file, run `./run.sh check`.

## Common changes

**Re-solve intervals.** The default is 2 days, then 7 days, then the "before interviews" pool. Change it on the Settings page (e.g. `1, 7` or `2, 7, 21`), or change the default in `DEFAULT_INTERVALS` in `lctool/scheduler.py`. Re-solve schedules are recomputed from your attempt history, so the change applies to every problem right away. The rules themselves are documented at the top of `lctool/scheduler.py`.

**Topic order.** Move topics up and down on the Settings page. That overrides the plan; **Use the plan's order again** removes the override. To change a plan's own order, edit `topic_order` in `data/plans.json`. Topics missing from it still appear, after the listed ones.

**Hards.** The Settings page can override this for your active plan, including turning Hards off. In `data/plans.json`, set `"hards": "defer"` to put Hards in a separate pool, offered in phases with `"offer_hards": true` (topics in `hard_priority_topics` first). Set `"hards": "include"` to queue Hards after each topic's Mediums.

**Add a list** (e.g. NeetCode 250 or your own):
1. Add `{"id": "my-list", "name": "My list"}` to `data/lists.json`.
2. Add problems to it in one of two ways:
   - Add `"my-list"` to a problem's `lists` in `problems.json`.
   - Give the list entry a `"problems": ["two-sum", "3sum"]` array.
3. For problems that aren't in the seed data, add them to `data/problems.custom.json`:
   ```json
   {"problems": [
     {"id": "jump-game-vii", "title": "Jump Game VII", "topic": "1-D DP", "difficulty": "Medium",
      "leetcode_url": "https://leetcode.com/problems/jump-game-vii/", "lists": ["my-list"]}
   ]}
   ```

**Add or change a plan.** A plan is a list of phases. Each phase takes the problems that are in any of its `include_lists` and in none of its `exclude_lists`. See the `_notes` in `data/plans.json`.

## Seed data accuracy
`data/problems.json` was compiled by hand, not scraped from neetcode.io. `data/UNSURE.md` lists the entries to check against neetcode.io, mostly NeetCode URL slugs.

## Project layout
```
lctool/catalog.py    load + validate data files
lctool/scheduler.py  re-solve rules (pure, tested)
lctool/plan.py       phases, ordering, Hard pool (pure, tested)
lctool/today.py      the Today queue + problem status (pure, tested)
lctool/stats.py      progress numbers, streak, notes review sheet (pure, tested)
lctool/mixed.py      weekly mixed sessions: when, which problems (pure, tested)
lctool/app.py        Flask routes; templates/ and static/ next to it
lctool/static/timer.js  the session timers (tested via tests/js/ in macOS's JavaScriptCore)
lctool/alarms.py     server-side alarms that show macOS notifications when a step ends
lctool/desktop.py    the Mac app window (pywebview); scripts/make-mac-app.sh builds lctool.app
lctool/db.py         SQLite schema + access
lctool/settings.py   setting defaults + Settings form checks
lctool/backup.py     backups, export, restore
tests/               pytest
```
