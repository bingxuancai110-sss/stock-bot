"""持股關鍵價位通知：什麼時候才講、怎麼講；不連網。"""
import re
from pathlib import Path

import price_levels
import stock_alerts as sa


def levels(prev=100.0, **lines):
    return {"bars": [("2026-12-21", prev, prev, prev)] * 5, "prev": prev, "ma20": None, "ma60": None, "support": None, "resistance": None, **lines}


def test_moving_a_lot_without_crossing_a_line_is_silent():
    assert sa.crossing(levels(support=80), [91, 91], 70) is None
    assert sa.crossing(levels(resistance=120), [109, 109], 70) is None


def test_must_clear_the_line_and_hold_ten_minutes():
    line = levels(support=99)
    assert sa.crossing(line, [98.5, 98.4], None) is None          # 只差一點點
    assert sa.crossing(line, [97, 99.2], None) is None             # 十分鐘前還沒跌破
    assert sa.crossing(line, [], None) is None                     # 剛開盤
    assert sa.crossing(line, [97, 97.5], None)["side"] == "down"
    assert sa.steady_prices([[0, 100], [5, 99], [12, 97]]) == [97, 100] and sa.steady_prices([[0, 100], [5, 99]]) == []


def test_already_below_yesterday_is_old_news():
    assert sa.crossing(levels(ma20=105), [95, 95], 110) is None


def test_message_says_where_i_stand_and_what_to_watch_next():
    hit = sa.crossing(levels(support=99, ma20=98.5, ma60=90), [96, 96], 80)
    [(title, body, codes)] = sa.build({"1111": hit}, {"1111": "甲公司"})
    assert title == "甲公司 跌破支撐 99" and codes == ["1111"]
    assert body == "股價 96，賺 20%\n下個支撐 90（再跌 6%）"


def test_turning_from_gain_to_loss():
    hit = sa.crossing(levels(), [96, 96], 98)
    title, body, _codes = sa.build({"1111": hit}, {})[0]
    assert title == "1111 跌破成本 98" and body.endswith("賠 2%\n下面沒有支撐了")


def test_resistance_needs_room_above():
    assert sa.crossing(levels(resistance=102, ma60=105), [104, 104], 90) is None  # 上面馬上又是壓力
    hit = sa.crossing(levels(resistance=102, ma60=120), [104, 104], 90)
    assert sa.build({"1111": hit}, {})[0][1] .endswith("賺 16%\n下個壓力 120（再漲 15%）")


def test_several_holdings_become_one_message():
    down = {str(code): sa.crossing(levels(support=99, ma60=90), [96, 96], 80) for code in range(1001, 1009)}
    down["2001"] = sa.crossing(levels(resistance=102), [104, 104], None)
    out = sa.build(down, {})
    assert [title for title, _body, _codes in out] == ["1001、1002等 8 檔跌破支撐", "2001 站上壓力 102"]
    rows = out[0][1].split("\n")
    assert rows[0] == "1001 賺 20%，下個支撐 90" and rows[-1] == "還有 5 檔" and len(rows) == 4 and len(out[0][2]) == 8


def test_structure_levels_group_nearby_turning_points():
    closes = [100, 97, 94, 97, 100, 103, 106, 103, 100, 97, 94.5, 97, 100]
    bars = [(str(i), c, c + 1, c - 1) for i, c in enumerate(closes)]
    support, strength = price_levels.structure_level(bars, 100, "support")
    assert support == 93.25 and strength == 4.5
    assert price_levels.structure_level(bars, 100, "resistance")[0] == 107
    assert price_levels.structure_level(bars, 90, "support") == (None, 0.0)
    assert sa.daily_levels(bars) is None  # 上市太短不猜


def test_wiring():
    src = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    cron = re.search(r"(?ms)^def cron_radar_live\(.*?(?=^def |^@)", src)[0]
    assert cron.index("_key_level_tick") < cron.index("_background_work_memory_safe")  # 雷達暫緩時照樣會看
    push = re.search(r"(?ms)^def _push_key_level_alerts\(.*?(?=^def |^@|^# ──)", src)[0]
    assert "is_twse_trading_day(day)" in push and "is_user_quiet_hours" in push and "_exdiv_schedule" in push
    assert "盤後精華" not in src and "price_levels.structure_level(hist, close" in src


def test_yesterdays_bar_missing_the_closing_auction_uses_the_official_close():
    # 12/24 的 00981A：五分線補的 18.71 和正式收盤 18.65 差 0.32%，整天被當成對不上而沒看
    assert sa.settle_close(("2026-12-23", 18.71, 19.99, 18.70), 18.65) == ("2026-12-23", 18.65, 19.99, 18.65)
    split = ("2026-12-23", 100.0, 101.0, 99.0)
    assert sa.settle_close(split, 25.0) == split  # 差太多是除權息或舊資料，不能硬改


def test_alert_levels_no_longer_skip_that_etf():
    from datetime import date
    src = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    code = re.search(r"(?ms)^def _alert_levels\(.*?(?=^def )", src)[0]
    days = [f"2026-11-{d:02d}" for d in range(2, 28)] + ["2026-12-22", "2026-12-23"]
    closes = [20.0] * 27 + [18.71]
    stock = {"close_dates": days, "closes": closes, "highs": closes, "lows": closes}
    env = {"_ALERT_LEVELS": {"day": None, "levels": {}}, "_daily_bars": lambda: {"00981A": stock, "0050": stock},
           "is_twse_trading_day": lambda day: day.weekday() < 5}
    exec(code, env)
    assert env["_alert_levels"]("00981A", 18.65, date(2026, 12, 24))["prev"] == 18.65
    assert env["_alert_levels"]("0050", 9.3, date(2026, 12, 24)) is None  # 分割或舊資料還是不看


def test_a_lower_support_breaks_the_quiet_period():
    from datetime import date
    today, said = date(2026, 12, 28), date(2026, 12, 23)
    bars = [("2026-12-22", 1260, 1370, 1050), ("2026-12-23", 1135, 1280, 1135), ("2026-12-24", 1215, 1230, 1110)]
    broke = lambda *reasons: {"side": "down", "reasons": list(reasons)}
    assert sa.worth_saying(broke(("跌破支撐", 1095)), bars, None, today)
    assert sa.worth_saying(broke(("跌破支撐", 1095)), bars, said, today)            # 上次之後沒碰過，是新的一層
    assert not sa.worth_saying(broke(("跌破支撐", 1120)), bars, said, today)        # 12/24 已經跌到過，來回穿越
    assert not sa.worth_saying(broke(("跌破月線", 1000)), bars, said, today)        # 只有支撐例外
    assert not sa.worth_saying(broke(("跌破支撐", 1095)), bars, today, today)       # 一天最多一次
    assert not sa.worth_saying({"side": "up", "reasons": [("站上壓力", 1300)]}, bars, said, today)
