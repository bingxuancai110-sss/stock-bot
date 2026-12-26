"""行事曆 (LINE 卡片和網頁同一份資料) 和 LINE 波段卡。"""
import json
import re
from datetime import date, timedelta

import calendar_page
import line_cards
import swing_list
from main_function_loader import functions_tree, source
from test_swing_list import history, ranked, snap

TODAY = date(2026, 12, 26)


def load(names, **scope):
    exec(compile(functions_tree(names), "main.py", "exec"), scope)
    return scope


def events_2027():
    scope = dict(date=date, timedelta=timedelta)
    start = source().index("_INTERNATIONAL_EVENTS = [")
    exec(source()[start:source().index("\n]", start) + 2], scope)
    exec(compile(functions_tree({"_us_release_tw_time", "_international_calendar_events"}), "main.py", "exec"), scope)
    return scope


def test_every_month_of_2027_has_jobs_cpi_and_ppi():
    ns = events_2027()
    for month in range(1, 13):
        kinds = {event["source"] for event in ns["_international_calendar_events"](2027, month)}
        assert {"BLS", "BEA"} <= kinds, month
    decisions = [event["date"] for month in range(1, 13) for event in ns["_international_calendar_events"](2027, month) if "FOMC" in event["title"]]
    assert len(decisions) == 7 and "2027-10-28" not in decisions  # 十月那次不宣布利率


def test_release_time_follows_us_daylight_saving():
    ns = events_2027()
    times = {event["date"]: event["display_time"] for month in (3, 4, 11) for event in ns["_international_calendar_events"](2027, month) if event["source"] == "BLS"}
    assert "21:30" in times["2027-03-10"] and "20:30" in times["2027-04-02"] and "20:30" in times["2027-11-05"] and "21:30" in times["2027-11-10"]


def test_month_page_escapes_names_and_stays_in_range():
    assert calendar_page.parse_month("2027-01", TODAY) == date(2027, 1, 1)
    for bad in ("", "abc", "2026-11", "2028-01", "2027-13"):
        assert calendar_page.parse_month(bad, TODAY) == date(2026, 12, 1)
    events = [{"day": date(2026, 12, 4), "time": "21:30", "title": "過了", "kind": "data"}, {"day": date(2026, 12, 30), "time": "", "title": "<b>除息", "kind": "mine"}]
    page = calendar_page.render(date(2026, 12, 1), events, TODAY, lambda day: day.weekday() < 5)
    assert "&lt;b&gt;除息" in page and "<b><b>" not in page
    listed = page[page.index("cal-list"):]
    assert "除息" in listed and "過了" not in listed          # 過完的不用往下滑才看到接下來的
    assert "m=2027-01" in page and "m=2026-11" not in page
    assert "這個月沒有大事" in calendar_page.render(date(2027, 2, 1), [], TODAY, lambda day: True)


def swing_card(book):
    ns = load({"build_line_swing_message", "_line_short_day", "_iso_day"}, re=re, date=date, timedelta=timedelta, line_cards=line_cards,
              _SwingStore=lambda: type("Store", (), {"load": lambda self, key: {"books": {str(swing_list.SIZES[0]): book}} if book else None})(),
              short_company_name=lambda name: name, is_twse_trading_day=lambda day: day.weekday() < 5,
              _line_feature_web_url=lambda *args: "https://bot.test/swing", _line_card=lambda alt, card: (alt, json.dumps(card, ensure_ascii=False)))
    return ns["build_line_swing_message"]("u")


def test_swing_card_shows_what_to_buy_sell_and_hold():
    book = swing_list.new_book("20261201", history(), swing_list.SIZES[0])
    swing_list.rebalance(book, "20261201", ranked())
    alt, card = swing_card(book)
    assert "準備買" in card and "12/2" in card and "停損" in card and "股1" in alt
    swing_list.step(book, "20261202", snap())
    assert "手上的" in swing_card(book)[1] and "準備買" not in swing_card(book)[1]
    swing_list.step(book, "20261203", snap(index=100))
    assert "準備賣" in swing_card(book)[1] and "12/4" in swing_card(book)[1]
    assert "名單還在整理" in swing_card(None)[1]
