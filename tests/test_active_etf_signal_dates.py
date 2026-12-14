from datetime import date, timedelta
from html import unescape
import json

import pytest

from active_etf_signals import TREND_SPANS, render_signals, signal_calendar, signal_dates, trend_series


def weekday_before(day):
    value = date.fromisoformat(day) - timedelta(days=1)
    while value.weekday() >= 5:
        value -= timedelta(days=1)
    return value.isoformat()


def test_signal_date_range_includes_predecessor_for_first_day():
    selected, count, available = signal_dates("2026-12-14", weekday_before, "2026-12-11", "2026-12-14")
    assert selected == ["2026-12-14", "2026-12-11", "2026-12-10"]
    assert count == 2
    assert signal_dates("2026-12-14", weekday_before, "2026-12-11")[:2] == (["2026-12-11", "2026-12-10"], 1)
    assert signal_dates("2026-12-14", weekday_before, available[-1], "2026-12-14")[1] == 60


def test_signal_date_input_rejects_invalid_ranges_and_keeps_weekends_empty():
    for start, end in [("2026-12-14", "2026-12-11"), ("2026-12-14", "2026-12-15"),
                       (None, "2026-12-14"), ("20261211", "2026-12-14")]:
        with pytest.raises(ValueError):
            signal_dates("2026-12-14", weekday_before, start, end)
    selected, count, _ = signal_dates("2026-12-14", weekday_before, "2026-12-12", "2026-12-13")
    assert (selected, count) == ([], 0)


def test_signal_native_picker_and_independent_chart_window():
    target = "2026-12-14"
    start = "2026-12-11"
    _, count, available = signal_dates(target, weekday_before, start)
    snapshots = signal_calendar(start, weekday_before, TREND_SPANS[-1] + 1)
    empty = render_signals({}, {}, snapshots, {}, filters={"start": start},
                           target=target, available=available, count=count)
    assert "data-etf-signal-day" in empty and "data-etf-signal-span" in empty
    assert 'type="date"' not in empty and '套用日期' not in empty
    assert '<p>2026-12-11 ·' in empty
    assert '<option value="2026-12-11" selected>12月11日 週五</option>' in empty
    assert 'type="hidden" name="start" value="2026-12-11"' in empty
    trend = json.loads(unescape(empty.split('data-etf-signal-trend="', 1)[1].split('"', 1)[0]))
    assert [row["day"] for row in trend] == snapshots[:-1]


def test_trend_distinguishes_missing_day_from_no_changes_and_applies_fund_filter():
    days = [("2026-12-14", {"A": [], "B": [{"delta": 1, "code": "2330", "rawAmount": 100}]}),
            ("2026-12-11", {"A": [{"excluded": True}]}), ("2026-12-10", {})]
    assert [item["value"] for item in trend_series(days, {}, {"A", "B"})] == [100, None, None]
    assert [item["value"] for item in trend_series(days, {}, {"A"})] == [0, None, None]
