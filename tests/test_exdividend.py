"""即將除權息卡與前一天提醒：只顯示、不改持股或損益。"""
from datetime import date

import exdividend as ex


def test_parse_both_markets():
    twse = ex.parse_twse([{"Date": "1151221", "Code": "1817", "Name": "凱撒衛", "Exdividend": "息",
                           "CashDividend": "1.800000", "StockDividendRatio": ""}])
    tpex = ex.parse_tpex([{"ExRrightsExDividendDate": "1151223", "SecuritiesCompanyCode": "6596",
                           "CompanyName": "寬宏藝術", "ExRrightsExDividend": "除權", "StockDividendRatio": "0.05",
                           "CashDividend": "0.0"}])
    assert twse == [{"code": "1817", "name": "凱撒衛", "ex_date": "2026-12-21", "kind": "息", "cash": 1.8, "stock": 0.0}]
    assert tpex[0]["stock"] == 0.05 and ex.label(tpex[0]) == "除權"
    assert ex.describe(tpex[0]) == "每千股配股 50.00 股"


def test_upcoming_only_own_positions_inside_window():
    schedule = [{"code": "1817", "name": "凱撒衛", "ex_date": "2026-12-21", "cash": 1.8, "stock": 0},
                {"code": "2454", "name": "聯發科", "ex_date": "2027-02-01", "cash": 24.5, "stock": 0},
                {"code": "2330", "name": "台積電", "ex_date": "2026-12-22", "cash": 5, "stock": 0}]
    rows = ex.upcoming_for_positions(schedule, {"1817": 3000, "2454": 200}, date(2026, 12, 19))
    assert [r["code"] for r in rows] == ["1817"] and rows[0]["est_cash"] == 5400
    page = ex.render_card(rows, date(2026, 12, 19))
    assert "約 5,400 元" in page and "即將除權息" in page
    assert ex.render_card([], date(2026, 12, 19)) == ""


def test_reminder_fires_on_previous_trading_day_only():
    schedule = [{"code": "1817", "name": "凱撒衛", "ex_date": "2026-12-21", "cash": 1.8, "stock": 0}]
    assert ex.reminder_events(schedule, date(2026, 12, 17)) == []
    events = ex.reminder_events(schedule, date(2026, 12, 18))   # 週五 → 週一除息
    assert len(events) == 1 and events[0]["kind"] == "exdiv" and events[0]["title"].startswith("12/21 除息")
    holiday = lambda d: d != date(2026, 12, 18)
    assert ex.reminder_events(schedule, date(2026, 12, 17), holiday)[0]["code"] == "1817"
