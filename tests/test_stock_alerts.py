"""盤中急漲急跌、收盤重點的內容；不連網。"""
import re
from pathlib import Path

import position_intraday
import stock_alerts as sa

NAMES = {"1111": "甲公司", "2222": "乙公司", "3333": "丙公司"}


def line(*prices, prev=100.0, day="2026-12-22"):
    return {"day": day, "prev": prev, "p": [[i * 10, price] for i, price in enumerate(prices)]}


def test_calm_market_sends_nothing():
    lines = {sa.INDEX: line(100, 100.4, 100.2), "1111": line(100, 104.9)}
    assert sa.intraday(lines, ["1111"], [], NAMES, set()) is None


def test_each_threshold_is_told_once():
    lines = {"1111": line(100, 94), "2222": line(100, 101)}
    title, body, keys = sa.intraday(lines, ["1111", "2222"], [], NAMES, set())
    assert title == "甲公司 今天跌 6.0%" and "甲公司 跌 6.0%，現價 94" in body and "乙公司" not in body
    assert keys == ["intraday_1111_down_5"]
    assert sa.intraday(lines, ["1111"], [], NAMES, set(keys)) is None
    # 再跌到跌停附近是新的一級
    title, body, more = sa.intraday({"1111": line(100, 90.2)}, ["1111"], [], NAMES, set(keys))
    assert "接近跌停" in body and "intraday_1111_down_9.5" in more
    # 收斂回 5% 時不會再講一次
    assert sa.intraday(lines, ["1111"], [], NAMES, set(keys + more)) is None


def test_holdings_come_before_watchlist_and_extra_ones_are_counted():
    lines = {str(code): line(100, 94 - i) for i, code in enumerate(range(1001, 1007))}
    title, body, keys = sa.intraday(lines, ["1001"], [str(c) for c in range(1002, 1007)], {}, set())
    rows = body.split("\n")
    assert title == "1001 今天跌 6.0%，另有 5 檔" and rows[0].startswith("1001") and rows[1].endswith("（自選）")
    assert "另外 2 檔也有大動作" in body and len({key.split("_")[1] for key in keys}) == 6


def test_market_moves_by_day_and_within_half_an_hour():
    title, body, keys = sa.intraday({sa.INDEX: line(100, 100, 100, 98.8, prev=100)}, [], [], {}, set())
    assert title == "大盤半小時急跌 1.2%" and keys == ["intraday_index_fast_down"]
    title, _body, keys = sa.intraday({sa.INDEX: line(98.4, 98.3)}, [], [], {}, set())
    assert title == "大盤今天跌 1.7%" and keys == ["intraday_index_down_1.5"]
    assert _body.endswith("09:10 的價格，可能稍有延遲")


def test_yesterdays_prices_are_not_used():
    lines = {"1111": line(100, 90, day="2026-12-21"), "2222": line(100)}
    assert list(sa.today_lines(lines, "2026-12-22")) == ["2222"]


def test_closing_is_about_my_own_stocks():
    lines = {sa.INDEX: line(97.8), "1111": line(90.3), "2222": line(100.9)}
    title, body = sa.closing(lines, ["1111", "2222", "3333"], [], NAMES, -4.4, {"1111": -1827, "2222": 330}, ["黑馬新進：某公司"])
    assert title == "今天收盤：大盤跌 2.2%"
    assert body.split("\n") == ["你的持股跌 4.4%，比大盤差", "跌最多：甲公司 9.7%", "漲最多：乙公司 0.9%",
                                "法人賣你的持股：甲公司 1,827 張", "法人買你的持股：乙公司 330 張"]


def test_closing_for_watchlist_only_and_for_empty_accounts():
    lines = {sa.INDEX: line(101), "1111": line(103)}
    assert "法人買你的自選：甲公司 5 張" in sa.closing(lines, [], ["1111"], NAMES, None, {"1111": 5})[1]
    assert sa.closing(lines, [], [], {}, None, {}, ["黑馬新進：某公司"]) == ("今天收盤：大盤漲 1.0%", "黑馬新進：某公司")
    assert sa.closing({}, [], [], {}) is None


def test_index_symbol_has_no_market_suffix():
    assert position_intraday._suffixes(sa.INDEX, None) == ("",) and position_intraday.CODE.fullmatch(sa.INDEX)


def test_wiring():
    src = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    cron = re.search(r"(?ms)^def cron_radar_live\(.*?(?=^def |^@)", src)[0]
    # 雷達因記憶體暫緩時，通知還是要送
    assert cron.index("push_intraday_alerts()") < cron.index("_background_work_memory_safe")
    push = re.search(r"(?ms)^def push_intraday_alerts\(.*?(?=^def |^@)", src)[0]
    assert "send_web_push" in push and "_push_line_with_retry" not in push  # 不占 LINE 額度
    # 盤中通知不能用掉收盤那一則的額度
    assert "LEFT(event_key, 9) <> 'intraday_'" in src
    assert 'data-push-pref="intraday"' in src and '"intraday": "intraday"' in src
