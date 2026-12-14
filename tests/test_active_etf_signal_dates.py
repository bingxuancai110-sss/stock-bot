from datetime import date, timedelta

import pytest

from active_etf_signals import render_signals, signal_dates


def weekday_before(day):
    value = date.fromisoformat(day) - timedelta(days=1)
    while value.weekday() >= 5:
        value -= timedelta(days=1)
    return value.isoformat()


def test_signal_date_range_includes_predecessor_for_first_day():
    selected, count, earliest = signal_dates("2026-12-14", weekday_before, "2026-12-11", "2026-12-14")
    assert selected == ["2026-12-14", "2026-12-11", "2026-12-10"]
    assert count == 2
    assert signal_dates("2026-12-14", weekday_before, "2026-12-11")[:2] == (["2026-12-11", "2026-12-10"], 1)
    assert signal_dates("2026-12-14", weekday_before, earliest, "2026-12-14")[1] == 60


def test_signal_date_input_rejects_invalid_ranges_and_keeps_weekends_empty():
    for start, end in [("2026-12-14", "2026-12-11"), ("2026-12-14", "2026-12-15"),
                       (None, "2026-12-14"), ("20261211", "2026-12-14")]:
        with pytest.raises(ValueError):
            signal_dates("2026-12-14", weekday_before, start, end)
    selected, count, _ = signal_dates("2026-12-14", weekday_before, "2026-12-12", "2026-12-13")
    assert (selected, count) == ([], 0)


def test_signal_chart_and_filters_follow_selected_dates():
    target = "2026-12-14"
    start = "2026-12-11"
    snapshots, count, earliest = signal_dates(target, weekday_before, start, target)
    empty = render_signals({}, {}, snapshots, {}, filters={"start": start, "end": target},
                           target=target, earliest=earliest, count=count)
    assert "自訂日期" in empty and "data-etf-signal-span" not in empty
    assert '<p>2026-12-11 ～ 2026-12-14' in empty
    assert 'type="hidden" name="start" value="2026-12-11"' in empty
    trend = empty.split('data-etf-signal-trend="', 1)[1].split('"', 1)[0]
    assert "2026-12-11" in trend and "2026-12-14" in trend
    assert "2026-12-10" not in trend
