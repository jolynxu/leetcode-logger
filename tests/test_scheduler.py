from datetime import date, timedelta

import pytest

from lctool.scheduler import (
    ALONE, HINTS, WATCHED, ReviewState, is_due, next_state, replay, validate_intervals,
)

D0 = date(2026, 1, 1)


def d(n: int) -> date:
    return D0 + timedelta(days=n)


class TestFirstAttempt:
    def test_solved_alone_is_not_queued(self):
        assert next_state(None, ALONE, D0) is None

    @pytest.mark.parametrize("outcome", [HINTS, WATCHED])
    def test_needed_help_enters_queue_at_step_0(self, outcome):
        assert next_state(None, outcome, D0) == ReviewState(step=0, due=d(2), lapses=0)

    def test_first_interval_is_configurable(self):
        assert next_state(None, WATCHED, D0, intervals=[1, 7]).due == d(1)
        assert next_state(None, WATCHED, D0, intervals=[3, 7]).due == d(3)


class TestReSolve:
    def test_cold_solve_on_due_date_advances_to_7_days(self):
        s = next_state(None, WATCHED, D0)
        s = next_state(s, ALONE, d(2))
        assert s == ReviewState(step=1, due=d(9), lapses=0)

    def test_cold_solve_late_advances_from_actual_date(self):
        s = next_state(None, WATCHED, D0)
        s = next_state(s, ALONE, d(5))
        assert s.due == d(12)

    def test_cold_solve_after_last_step_goes_to_pool(self):
        s = replay([(D0, WATCHED), (d(2), ALONE), (d(9), ALONE)])
        assert s.in_pool and s.due is None and s.step is None

    def test_pool_success_stays_in_pool(self):
        s = replay([(D0, WATCHED), (d(2), ALONE), (d(9), ALONE), (d(30), ALONE)])
        assert s.in_pool

    @pytest.mark.parametrize("outcome", [HINTS, WATCHED])
    def test_fail_resets_to_start_and_counts_lapse(self, outcome):
        s = replay([(D0, WATCHED), (d(2), ALONE), (d(9), outcome)])
        assert s == ReviewState(step=0, due=d(11), lapses=1)

    def test_fail_from_pool_resets(self):
        s = replay([(D0, WATCHED), (d(2), ALONE), (d(9), ALONE), (d(40), HINTS)])
        assert s == ReviewState(step=0, due=d(42), lapses=1)

    def test_early_fail_still_resets(self):
        s = replay([(D0, WATCHED), (d(2), ALONE), (d(4), WATCHED)])  # due d(9)
        assert s == ReviewState(step=0, due=d(6), lapses=1)

    def test_early_cold_solve_does_not_skip_a_step(self):
        s1 = next_state(None, WATCHED, D0)          # due d(2)
        assert next_state(s1, ALONE, d(1)) == s1    # unchanged

    def test_solved_alone_first_then_failed_later_enters_queue(self):
        # e.g. solved in Phase 1, failed a Phase 2 warm-up
        s = replay([(D0, ALONE), (d(20), HINTS)])
        assert s == ReviewState(step=0, due=d(22), lapses=0)

    def test_lapses_accumulate(self):
        s = replay([(D0, WATCHED), (d(2), HINTS), (d(4), WATCHED)])
        assert s.lapses == 2 and s.due == d(6)


class TestIntervals:
    def test_three_step_schedule(self):
        ivs = [1, 3, 7]
        s = replay([(D0, WATCHED), (d(1), ALONE), (d(4), ALONE)], ivs)
        assert s == ReviewState(step=2, due=d(11))
        assert replay([(D0, WATCHED), (d(1), ALONE), (d(4), ALONE), (d(11), ALONE)], ivs).in_pool

    def test_changing_intervals_recomputes_from_history(self):
        hist = [(D0, WATCHED), (d(3), ALONE)]
        assert replay(hist, [2, 7]).due == d(10)
        assert replay(hist, [3, 14]).due == d(17)

    @pytest.mark.parametrize("bad", [[], [0, 7], [2, -1], [2.5], ["2"], [True]])
    def test_invalid_intervals_rejected(self, bad):
        with pytest.raises(ValueError):
            validate_intervals(bad)


def test_unknown_outcome_rejected():
    with pytest.raises(ValueError):
        next_state(None, "gave-up", D0)


def test_is_due():
    s = next_state(None, WATCHED, D0)
    assert not is_due(s, d(1))
    assert is_due(s, d(2))
    assert is_due(s, d(10))
    assert not is_due(None, d(10))
    assert not is_due(ReviewState(step=None, due=None), d(10))
