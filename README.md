# lctool

A local, single-user practice tracker for LeetCode / NeetCode. It enforces the study method in [docs/study-method.md](docs/study-method.md):
- the Blind 75, then the rest of the NeetCode 150
- a timed loop for each problem
- spaced re-solves
- weekly mixed sessions

It has no accounts and needs no cloud. Python 3.11+ is the only requirement.

> **Status: build phase 1 of 6** (data model, seed data, scheduler, tests). The web app comes in phase 2.

## Run it

```bash
./run.sh check     # validate the data files and print counts per list / topic / phase
./run.sh test      # run the unit tests
./run.sh set daily_new_goal 2    # change a setting (value is JSON)
```

The first run creates `.venv/` and installs Flask and pytest.

## Where data lives

| What | Where | Edit by hand? |
|---|---|---|
| Problems (NeetCode 150 seed) | `data/problems.json` | yes |
| Your own custom problems | `data/problems.custom.json` (optional, same format) | yes |
| Lists (Blind 75, NeetCode 150, yours) | `data/lists.json` | yes |
| Study plans (phases, topic order, Hards) | `data/plans.json` | yes |
| Your history (attempts, notes, settings) | `userdata/progress.db` (SQLite, gitignored) | no, use the app |

Set `LCTOOL_DB=/path/to/file.db` to keep the database somewhere else.

Your progress is stored **per problem** (keyed by its LeetCode slug), never per list or plan. Switching plans or editing lists never loses attempts, notes or re-solve schedules. A problem you've done counts as done in every list that includes it.

After editing any data file, run `./run.sh check`.

## Common changes

**Re-solve intervals.** The default is 2 days, then 7 days, then the "before interviews" pool. Change it with `./run.sh set intervals_days "[1, 7]"`, or edit `DEFAULT_INTERVALS` in `lctool/scheduler.py`. Re-solve schedules are recomputed from your attempt history, so the change applies to every problem right away. The rules themselves are documented at the top of `lctool/scheduler.py`.

**Topic order.** Edit `topic_order` in `data/plans.json`. Topics missing from it still appear, after the listed ones.

**Hards.** In `data/plans.json`, set `"hards": "defer"` to put Hards in a separate pool, offered in phases with `"offer_hards": true` (topics in `hard_priority_topics` first). Set `"hards": "include"` to queue Hards after each topic's Mediums.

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
lctool/db.py         SQLite schema + access
lctool/settings.py   setting defaults
tests/               pytest
```
