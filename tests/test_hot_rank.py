"""熱門排行：只用官方收盤資料排序，不改其他計算。"""
from datetime import date, datetime

import hot_rank


def _twse(day, rows):
    return {"stat": "OK", "date": day, "tables": [{
        "fields": ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價",
                   "收盤價", "漲跌(+/-)", "漲跌價差"],
        "data": [[c, n, f"{v:,}", "1", f"{val:,}", "", "", "", str(close), sign, str(abs(diff))]
                 for c, n, v, val, close, sign, diff in rows]}]}


def _tpex(day, rows):
    return {"date": day, "tables": [{
        "fields": ["代號", "名稱", "收盤 ", "漲跌", "成交股數  ", " 成交金額(元)"],
        "data": [[c, n, str(close), diff, f"{v:,}", f"{val:,}"] for c, n, close, diff, v, val in rows]}]}


def test_parsers_handle_signs_and_spaced_headers():
    twse = hot_rank._parse_twse(_twse("20261218", [
        ("2330", "台積電", 50_000_000, 5e10, 1000, "<p style= color:green>-</p>", 10)]), "20261218")
    assert twse["2330"]["change"] == -10 and twse["2330"]["market"] == "上市"
    tpex = hot_rank._parse_tpex(_tpex("20261218", [("6488", "環球晶", 500, "+5.00", 2_000_000, 1e9)]), "20261218")
    assert tpex["6488"]["change"] == 5 and tpex["6488"]["value"] == 1e9
    assert hot_rank._parse_twse(_twse("20261217", []), "20261218") == {}


def _day(close, change, volume, value, name="A"):
    return {"name": name, "close": close, "change": change, "volume": volume, "value": value, "market": "上市"}


def test_board_tabs_filters_and_surge_ratio():
    latest = {
        "1101": _day(110, 10, 3_000_000, 3e8),       # 漲 10%、量是平常 3 倍
        "1102": _day(90, -10, 500_000, 4.5e7),       # 跌 10%
        "1103": _day(20, 2, 50_000, 1e6),            # 只有 50 張，不進漲幅榜
        "0050": _day(200, 1, 9_000_000, 1.8e9),      # ETF 預設不列
    }
    history = [{"1101": _day(100, 0, 1_000_000, 1e8), "1102": _day(100, 0, 500_000, 5e7)} for _ in range(5)]
    days = [(date(2026, 12, 18), latest)] + [(date(2026, 12, 17 - i), h) for i, h in enumerate(history)]
    board = hot_rank.build_board(days)
    assert [i["code"] for i in board["gain"]] == ["1101"]
    assert [i["code"] for i in board["loss"]] == ["1102"]
    assert [i["code"] for i in board["value"]] == ["1101", "1102", "1103"]
    assert [i["code"] for i in board["surge"]] == ["1101"]
    assert round(board["surge"][0]["ratio"], 2) == 3.0
    with_etf = hot_rank.build_board(days, include_etf=True)
    assert with_etf["value"][0]["code"] == "0050"


def test_latest_day_waits_for_post_close():
    assert hot_rank._first_candidate(datetime(2026, 12, 18, 10, 0)) == date(2026, 12, 17)
    assert hot_rank._first_candidate(datetime(2026, 12, 18, 15, 0)) == date(2026, 12, 18)


def test_page_body_marks_up_down_with_colour_only():
    days = [(date(2026, 12, 18), {"1101": _day(110, 10, 3_000_000, 3e8, "台泥")})]
    page = hot_rank.render_page_body(hot_rank.build_board(days), "gain")
    assert "▲10.00%" in page and "/web/stock-analysis?code=1101" in page
    assert "12/18 收盤" in page
    empty_surge = hot_rank.render_page_body(hot_rank.build_board(days), "surge")
    assert "暫時算不出爆量" in empty_surge
