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
    assert body == "現價 96，你還賺 20%。同時也跌破月線。\n站不回 99 的話，下一個支撐在 90，再跌 6% 會到。"


def test_turning_from_gain_to_loss():
    hit = sa.crossing(levels(), [96, 96], 98)
    title, body, _codes = sa.build({"1111": hit}, {})[0]
    assert title == "1111 從賺變賠，跌破成本 98" and "你目前賠 2%" in body and "沒有支撐" in body


def test_resistance_needs_room_above():
    assert sa.crossing(levels(resistance=102, ma60=105), [104, 104], 90) is None  # 上面馬上又是壓力
    hit = sa.crossing(levels(resistance=102, ma60=120), [104, 104], 90)
    assert sa.build({"1111": hit}, {})[0][1] == "現價 104，你目前賺 16%。\n守住 102 的話，下一個壓力在 120，再漲 15% 會到。"


def test_several_holdings_become_one_message():
    down = {str(code): sa.crossing(levels(support=99, ma60=90), [96, 96], 80) for code in range(1001, 1009)}
    down["2001"] = sa.crossing(levels(resistance=102), [104, 104], None)
    out = sa.build(down, {})
    assert [title for title, _body, _codes in out] == ["8 檔持股跌破關鍵價位", "2001 站上壓力 102"]
    rows = out[0][1].split("\n")
    assert rows[0] == "1001 跌破支撐 99，你還賺 20%，下一個支撐 90" and rows[-1] == "還有 2 檔" and len(out[0][2]) == 8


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
