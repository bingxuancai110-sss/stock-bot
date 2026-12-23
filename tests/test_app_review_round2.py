"""12/23 第二輪檢視修掉的事：休市日、月度回顧補存、ETF 排名省記憶體、綁定表權限。"""
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import line_link
from main_function_loader import functions_tree

ROOT = Path(__file__).resolve().parents[1]


def load_functions(*names, **space):
    space.update(date=date, datetime=datetime, timedelta=timedelta)
    exec(compile(functions_tree(names), "<main>", "exec"), space)
    return space


def _calendar():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    start = source.index("_TWSE_MARKET_CALENDAR = {")
    space = {}
    exec(source[start:source.index("def _twse_calendar_day_info", start)], space)
    return space["_TWSE_MARKET_CALENDAR"]


def _is_open(day):
    return day.weekday() < 5 and day.isoformat() not in _calendar().get(day.year, {})


@pytest.mark.parametrize("day,is_open", [
    (date(2027, 1, 1), False), (date(2027, 1, 4), True),
    (date(2027, 2, 1), True), (date(2027, 2, 2), False), (date(2027, 2, 10), False), (date(2027, 2, 11), True),
    (date(2027, 4, 6), False), (date(2027, 4, 30), False), (date(2027, 12, 24), False), (date(2027, 12, 31), False),
])
def test_2027_market_holidays(day, is_open):
    assert _is_open(day) is is_open


@pytest.mark.parametrize("now,data_date,current", [
    (datetime(2027, 1, 4, 9, 0), "2026-12-30", False),
    (datetime(2027, 1, 4, 9, 0), "2026-12-31", True),     # 元旦連假後、開盤前
    (datetime(2027, 1, 4, 16, 0), "2026-12-31", False),   # 收盤後就要當天的
    (datetime(2027, 1, 4, 16, 0), "2027-01-04", True),
])
def test_etf_ranking_is_current_until_the_next_close(now, data_date, current):
    ns = load_functions("_etf_ranking_snapshot_is_current", taiwan_now=lambda: now,
                        is_twse_trading_day=_is_open, ETF_PRODUCT_RANKING_SCHEMA_VERSION=1,
                        _parse_history_date=lambda value: date.fromisoformat(value) if value else None)
    assert ns["_etf_ranking_snapshot_is_current"]({"schema_version": 1, "data_date": data_date, "market_data_date": data_date}) is current


def test_etf_history_keeps_only_dates_and_closes():
    calls = []

    def bulk(codes, **kwargs):
        calls.append(kwargs)
        return {code: {"close_dates": ["2026-12-23"], "closes": [10.0], "volumes": [1] * 500} for code in codes}
    ns = load_functions("_guarded_history_quotes", get_realtime_stocks_bulk=bulk, LIGHT_STAGE_RESERVE_MB=100,
                        _background_work_memory_safe=lambda reserve_mb, label: reserve_mb == 100)
    out = ns["_guarded_history_quotes"](["0050", "0056", "00878", "00919", "006208"], "1y")
    assert set(out) == {"0050", "0056", "00878", "00919", "006208"} and len(calls) == 2
    assert all(set(row) == {"close_dates", "closes"} for row in out.values())
    assert all(call["cache_result"] is False for call in calls)


def _archive(today, stored):
    saved = []
    ns = load_functions(
        "archive_monthly_reviews_if_due", "_is_last_calendar_day", taiwan_today=lambda: today,
        get_monthly_review_user_ids=lambda: ["a", "b"], _month_review_key=lambda uid, month: (uid, month),
        _load_shared_data_snapshot=lambda key, max_age_seconds: stored.get(key),
        save_monthly_review_snapshot=lambda uid, month, today: saved.append((uid, month, today)) or True)
    return ns["archive_monthly_reviews_if_due"](today), saved


def test_missed_month_end_is_saved_later():
    text, saved = _archive(date(2027, 1, 4), {("a", "2026-12"): {"payload": {}}})
    assert saved == [("b", "2026-12", date(2026, 12, 31))] and "2026-12" in text


def test_month_end_saves_everyone_and_complete_month_is_left_alone():
    assert [row[0] for row in _archive(date(2026, 12, 31), {})[1]] == ["a", "b"]
    full = {("a", "2026-12"): {"x": 1}, ("b", "2026-12"): {"x": 1}}
    assert _archive(date(2027, 1, 5), full)[1] == []


def test_line_link_tables_enable_row_level_security():
    seen = []
    line_link.ensure_tables(SimpleNamespace(execute=lambda sql, *_: seen.append(sql)))
    for table in ("line_links", "line_link_codes"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in seen


def test_etf_zone_is_gone_and_old_links_go_somewhere():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "etf_zone" not in source and 'href="/web/etf"' not in source
    ns = load_functions("web_etf", "web_line_etf_detail", redirect=lambda url: url, normalize_code=lambda code: code,
                        is_etf=lambda code: False, request=SimpleNamespace(args={}))
    assert ns["web_etf"]("u") == "/web/more" and ns["web_line_etf_detail"]("u") == "/web/stocks"
