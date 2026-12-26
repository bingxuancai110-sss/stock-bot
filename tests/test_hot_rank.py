"""全市場每日收盤：只用官方收盤資料，且只讀最近一個交易日。"""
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


def test_board_counts_and_turnover_order():
    board = hot_rank.build_board(date(2026, 12, 18), {
        "1101": _day(110, 10, 3_000_000, 3e8),
        "1102": _day(90, -10, 500_000, 4.5e7),
        "1103": _day(20, 0, 50_000, 1e6),
        "0050": _day(200, 1, 9_000_000, 1.8e9),      # ETF 不列也不算家數
    })
    assert [i["code"] for i in board["value"]] == ["1101", "1102", "1103"]
    assert (board["up"], board["down"], board["count"], board["day"]) == (1, 1, 3, "2026-12-18")
    assert board["value"][0]["pct"] == 10


def test_board_reads_only_the_latest_trading_day(monkeypatch):
    monkeypatch.setattr(hot_rank, "_day_cache", {})
    monkeypatch.setattr(hot_rank, "_empty_day_at", {})
    monkeypatch.setattr(hot_rank, "_board_cache", {"at": 0.0, "key": None, "data": None})

    class Store:
        asked = []

        def load(self, key):
            self.asked.append(key)
            return {"1101": _day(110, 10, 3_000_000, 3e8)}

    assert hot_rank.get_board(datetime(2026, 12, 18, 15, 0), None, store=Store())["day"] == "2026-12-18"
    assert Store.asked == ["20261218"]


def test_latest_day_waits_for_post_close():
    assert hot_rank._first_candidate(datetime(2026, 12, 18, 10, 0)) == date(2026, 12, 17)
    assert hot_rank._first_candidate(datetime(2026, 12, 18, 15, 0)) == date(2026, 12, 18)
