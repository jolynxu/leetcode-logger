"""Spaced-repetition scheduler for re-solves. All the re-solve rules live here.

Rules (from docs/study-method.md, "Spaced repetition"):
  * A problem you didn't solve alone goes into the re-solve queue at step 0.
  * Each step has an interval in days. Default: [2, 7], meaning first re-solve
    2 days later, then 7 days after that.
  * Re-solve it cold (outcome "alone") on or after its due date: move to the
    next step. After the last step it goes to the "before interviews" POOL,
    which has no due date.
  * Fail a re-solve (any outcome other than "alone"): reset to step 0, due
    intervals[0] days later, whether it was due yet or not, even from the pool.
  * Solve it cold before its due date (e.g. from Browse): nothing changes, so
    an early lucky solve can't skip a step.
  * Solved alone on the first-ever attempt: never queued.

The state is never stored. It's recomputed by replaying a problem's attempts
in order (see `replay`). So if you change the intervals, every problem's
schedule follows the new values right away.

To change the intervals, edit DEFAULT_INTERVALS below or set
"intervals_days" in Settings. Then run the tests: pytest tests/test_scheduler.py
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Sequence

DEFAULT_INTERVALS: tuple[int, ...] = (2, 7)

ALONE = "alone"      # solved without help
HINTS = "hints"      # solved, but needed hints
WATCHED = "watched"  # watched the solution video
OUTCOMES = (ALONE, HINTS, WATCHED)


@dataclass(frozen=True)
class ReviewState:
    """Where a problem is in the re-solve schedule.

    step: index into the intervals, or None when it's in the interview pool.
    due:  date it's due again, or None when it's in the pool.
    lapses: how many re-solves failed.
    """
    step: int | None
    due: date | None
    lapses: int = 0

    @property
    def in_pool(self) -> bool:
        return self.step is None


def validate_intervals(intervals: Sequence[int]) -> tuple[int, ...]:
    ivs = tuple(intervals)
    if not ivs or not all(isinstance(d, int) and not isinstance(d, bool) and d >= 1 for d in ivs):
        raise ValueError(f"intervals must be a non-empty list of whole days >= 1, got {intervals!r}")
    return ivs


def next_state(
    state: ReviewState | None,
    outcome: str,
    on: date,
    intervals: Sequence[int] = DEFAULT_INTERVALS,
) -> ReviewState | None:
    """Return the review state after an attempt with `outcome` on date `on`.

    `state` is None when the problem has never been queued. Returns None while
    it stays out of the queue.
    """
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}; expected one of {OUTCOMES}")
    ivs = validate_intervals(intervals)
    solved_cold = outcome == ALONE

    if state is None:
        if solved_cold:
            return None
        return ReviewState(step=0, due=on + timedelta(days=ivs[0]), lapses=0)

    if not solved_cold:
        return ReviewState(step=0, due=on + timedelta(days=ivs[0]), lapses=state.lapses + 1)

    if state.in_pool:
        return state
    if state.due is not None and on < state.due:
        return state  # early cold solve: keep the schedule unchanged
    nxt = state.step + 1
    if nxt >= len(ivs):
        return ReviewState(step=None, due=None, lapses=state.lapses)
    return ReviewState(step=nxt, due=on + timedelta(days=ivs[nxt]), lapses=state.lapses)


def replay(
    attempts: Iterable[tuple[date, str]],
    intervals: Sequence[int] = DEFAULT_INTERVALS,
) -> ReviewState | None:
    """Fold a problem's attempts (date, outcome), oldest first, into its current state."""
    state = None
    for on, outcome in attempts:
        state = next_state(state, outcome, on, intervals)
    return state


def is_due(state: ReviewState | None, today: date) -> bool:
    return state is not None and state.due is not None and state.due <= today


def is_resolve(state: ReviewState | None) -> bool:
    """True if an attempt now would count as a re-solve (problem is queued or pooled)."""
    return state is not None
