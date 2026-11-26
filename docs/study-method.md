# My study method (the tool enforces this)

**Default study plan: two phases**
- Phase 1: the Blind 75, in topic dependency order, to cover every important topic quickly.
- Phase 2: the rest of the NeetCode 150 (the ~75 problems not in the Blind 75). Start each topic with 1–2 warm-up re-solves of Blind 75 problems from that topic, then do the new ones. Let me prioritize my weakest topics, based on how often I needed help on them.

**Default topic order** (configurable, not hard-coded):
Arrays & Hashing → Two Pointers → Stack → Sliding Window → Binary Search → Linked List → Trees → Heap / Priority Queue → Intervals → Greedy → Backtracking → Graphs → 1-D DP → Tries → 2-D DP → Advanced Graphs → Bit Manipulation → Math & Geometry.
Within a topic: Easies first, then Mediums. Hards are deferred by default. In Phase 2, offer Hards from the most common interview topics (Sliding Window, Trees, Graphs, Two Pointers) first.

**Per-problem loop, with timers:**
1. Understand phase, about 5 min: read, work examples by hand, list edge cases
2. Attempt phase, 20–25 min: brute force first, then optimize
3. If stuck when the timer ends, prompt me to watch the solution video (link to it)
4. Re-code from scratch with the video closed
5. Write a one-line note: pattern + key insight (e.g. "Two Sum: hashmap of seen values, check complement before inserting")

Timers should show a countdown, alert me when a phase ends, and let me pause, extend or end a phase early. Record the actual time spent in each phase. Phase lengths should be configurable.

**Logging each attempt:** outcome (solved alone / solved with hints / watched solution), time per phase, my one-line note, and optionally time and space complexity.

**Spaced repetition:**
- Any problem I didn't solve alone goes into the re-solve queue
- Re-solve schedule: 1–3 days later, then about 7 days later, then a final "before interviews" review pool
- If I fail a re-solve, reset that problem to the start of the schedule
- If I solve it cold, advance it to the next interval
- Keep the scheduling logic in one small, well-tested module so I can tweak the intervals later

**Daily session:**
- "Today" view: due re-solves first, then 2–3 new problems from the next unfinished topic in the active plan
- Daily goal is configurable (default 2–3 new problems)
- Track a streak of days practiced
- Let me browse and search all problems (by title, topic, difficulty, list or status) and start any problem directly, outside the daily queue. Attempts started this way are logged and scheduled for re-solves the same as queued ones.

**Weekly mixed session:**
- Starting about week 3 (configurable), once a week suggest a mixed session: 2–3 unsolved problems from topics I've already covered, in random order, with the topic hidden until I've finished the attempt. Before I start coding, ask me to name the pattern I think applies, and record whether I got it right.

**Progress views:**
- Per topic: problems done / total, how many solved alone vs. with help
- Per list and per phase: overall progress
- Re-solve stats: how many due, success rate on re-solves
- Pattern recognition accuracy from mixed sessions
- A searchable list of all my one-line notes, grouped by topic, to use as a review sheet

