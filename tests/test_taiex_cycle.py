import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

from taiex_cycle import change_event, walk
from taiex_line_cards import alert_card
from taiex_reduction import ReductionAlerts, evaluate


def next_day(day):
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def history(tail):
    day = date(2026, 6, 1)
    rows = []
    for close in [100] * 70 + list(tail):
        rows.append((day, float(close)))
        day = next_day(day)
    return rows


def states(tail):
    """Daily rows for the tail closes (after 70 flat sessions at 100)."""
    return walk(history(tail))[-len(tail):]


def test_halves_exit_together_and_return_by_their_own_rules():
    rows = states([91, 90, 94.5, 95])
    assert [r["target_pct"] for r in rows] == [0, 0, 50, 100]
    # A rebuys at exactly 5% off the 90 low; B needs strictly more than that.
    assert rows[2]["a_in"] and not rows[2]["b_in"]
    assert rows[1]["a_price"] == 90 * 1.05 and rows[1]["b_price"] == 90 * 1.05


def test_b_half_needs_both_the_line_and_the_rebound():
    rows = states([90, 93, 94.6])
    assert not rows[1]["b_in"]  # Above the 92 line but only 2% off the low.
    assert rows[2]["b_in"] and rows[2]["target_pct"] == 100


def test_a_half_trails_the_highest_close_since_rebuying():
    rows = states([91, 90, 95, 120, 110.5, 110])
    assert rows[4]["a_in"] and not rows[5]["a_in"]  # 120 * 0.92 = 110.4


def test_change_events_name_the_half_and_direction():
    rows = states([99, 91, 90, 94.5])
    assert change_event(rows[1], rows[2], "x") is None
    sell = change_event(rows[0], rows[1], "2026-10-01")
    assert sell["kind"] == "reduce" and sell["from_pct"] == 100 and sell["target_pct"] == 0
    assert len(sell["reasons"]) == 2 and sell["next_day"] == "2026-10-01"
    buy = change_event(rows[2], rows[3], "2026-10-02")
    assert buy["kind"] == "refill" and buy["target_pct"] == 50 and buy["reasons"][0].startswith("A 半買回")
    assert alert_card(buy, date(2026, 10, 2))["type"] == "flex"
    assert len({sell["level"], buy["level"]} & {2, 3, 10, 30, 45}) == 0


def call_persisted_helper(tail, saved_state, activation):
    rows = history(tail)
    result = evaluate(rows, rows[-1][0], lambda d: d.weekday() < 5)
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    cursor.fetchone.return_value = (saved_state, activation)
    conn = MagicMock()
    conn.cursor.return_value = cursor
    service = ReductionAlerts(connect=None, release=None, load=None, save=None, history=None,
        official=None, calendar=lambda d: d.weekday() < 5,
        now=lambda: datetime.combine(rows[-1][0], datetime.min.time(), timezone(timedelta(hours=8))).replace(hour=14),
        send=None, quiet=None, enabled=None)
    emitted = service._user_events(conn, "user", result)
    write = next(c for c in cursor.execute.call_args_list if "INSERT INTO taiex_reduction_user_state" in c.args[0])
    return emitted, json.loads(write.args[1][1])


def at(tail, hour):
    return datetime.combine(history(tail)[-1][0], datetime.min.time(),
                            timezone(timedelta(hours=8))).replace(hour=hour)


def test_enabled_before_close_gets_todays_change_but_not_after_close():
    emitted, state = call_persisted_helper([91], None, at([91], 9))
    assert [e["target_pct"] for e in emitted] == [0] and state["row"]["target_pct"] == 0
    emitted, state = call_persisted_helper([91], None, at([91], 15))
    assert emitted == [] and state["row"]["target_pct"] == 0


def test_late_subscription_does_not_replay_an_old_exit():
    emitted, state = call_persisted_helper([91, 90], None, at([91, 90], 9))
    assert emitted == [] and state["row"]["target_pct"] == 0


def test_restart_keeps_current_events_for_safe_delivery_retry():
    emitted, state = call_persisted_helper([91], None, at([91], 9))
    retried, _ = call_persisted_helper([91], json.dumps(state), at([91], 9))
    assert retried == emitted


def test_missed_run_reports_the_net_change_since_the_saved_state():
    _, state = call_persisted_helper([99], None, at([99], 9))
    emitted, _ = call_persisted_helper([99, 91, 90], state, at([99], 9))
    assert [(e["from_pct"], e["target_pct"]) for e in emitted] == [(100, 0)]


def test_old_rule_state_and_long_gap_compare_with_the_previous_session_only():
    old = {"as_of": "2026-09-01", "streak": 3, "cycle": {"fake-old": True}, "events": [{"level": 3}]}
    for saved in (old, {"rule": "ab1", "as_of": "2026-01-01", "row": {"target_pct": 50}, "events": []}):
        emitted, state = call_persisted_helper([91, 90], saved, at([99], 9))
        assert emitted == [] and state["row"]["target_pct"] == 0 and state["rule"] == "ab1"
