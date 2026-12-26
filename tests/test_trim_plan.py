"""持股頁「加減碼」：K 線資料、兩份規則的現況、每檔股數。"""
from datetime import date, timedelta
from pathlib import Path

import trim_plan
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]


def bars(closes):
    start = date(2026, 1, 1)
    return [(start + timedelta(days=i), c, c + 10, c - 10, c) for i, c in enumerate(closes)]


def test_market_reports_state_prices_and_the_day_it_sold():
    data = trim_plan.market(bars([100.0] * 70 + [90.0]))
    assert (data["previous_pct"], data["target_pct"]) == (100, 0)
    assert [h["held"] for h in data["halves"]] == [False, False]
    assert all(h["changed"] for h in data["halves"])
    assert data["halves"][0]["price"] == 94.5  # 第一份：從最低收盤彈 5% 買回
    assert {(e["half"], e["buy"]) for e in data["events"]} == {("a", False), ("b", False)}
    assert data["bars"][-1] == [data["as_of"], 90.0, 100.0, 80.0, 90.0]
    assert trim_plan.market(bars([100.0] * 60)) is None


def holding(name, shares, price, monthly=False):
    return {"code": name, "name": name, "shares": shares, "price": price, "monthly": monthly}


def test_plan_splits_the_gap_across_holdings_and_leaves_monthly_alone():
    plan = trim_plan.plan([holding("甲", 100, 600), holding("乙", 200, 100), holding("月", 10, 999, True),
                           holding("缺", 5, 0)], cash=20000, target_pct=50)
    assert (plan["action"], plan["amount"], plan["now_pct"]) == ("sell", 30000, 80)
    assert [(r["name"], r["shares"]) for r in plan["rows"]] == [("甲", 38), ("乙", 75)]
    assert plan["monthly"] == ["月"] and plan["unpriced"] == ["缺"]


def test_plan_buys_back_or_stays_still():
    held = [holding("甲", 100, 500)]
    buy = trim_plan.plan(held, cash=50000, target_pct=100)
    assert (buy["action"], buy["rows"][0]["shares"]) == ("buy", 100)
    assert trim_plan.plan(held, cash=50000, target_pct=50)["action"] == "none"
    assert trim_plan.plan([], cash=0, target_pct=50)["action"] == "none"


def month_payload(month, days):
    return {"stat": "OK", "fields": ["日期", "開盤指數", "最高指數", "最低指數", "收盤指數"],
            "data": [[f"{month.year - 1911}/{month.month:02d}/{d:02d}", "1,000.00", "1,010.00", "990.00", "1,005.00"]
                     for d in days]}


def test_saved_current_month_never_claims_a_day_it_does_not_have():
    saved, asked, reads = {}, [], []

    class Reply:
        def __init__(self, raw): self.raw = raw
        def raise_for_status(self): pass
        def json(self): return self.raw

    def get(url, params, **kwargs):
        month = date(int(params["date"][:4]), int(params["date"][4:6]), 1)
        asked.append(month)
        return Reply(month_payload(month, [2, 3]))

    def save(key, payload, **kwargs):
        saved[key] = payload
        return True

    def load(keys, **kwargs):
        reads.append(len(keys))
        return {key: {"payload": saved[key]} for key in keys if key in saved}

    out = trim_plan.load_bars(date(2026, 12, 4), load, save, get, sleep=lambda s: None)
    assert out[-1] == (date(2026, 12, 3), 1000.0, 1010.0, 990.0, 1005.0)
    # 提醒工作用 fetched_on 判斷要不要重抓：本月只能記到實際有的那一天
    assert saved["taiex_official_month_202612"]["fetched_on"] == "2026-12-03"
    assert saved["taiex_official_month_202611"]["fetched_on"] == "2026-11-30"
    asked.clear()
    trim_plan.load_bars(date(2026, 12, 4), load, save, get, sleep=lambda s: None)
    assert asked == [date(2026, 12, 1)]
    assert reads == [18, 18]   # 每次只查一次資料庫
    # 休市日：已有最近一次收盤就不去證交所，內容一樣
    asked.clear()
    assert trim_plan.load_bars(date(2026, 12, 6), load, save, get, closed_through=date(2026, 12, 3)) == out
    assert asked == []
    # 新的月份還沒有交易日收過盤：只用到上個月
    later = trim_plan.load_bars(date(2027, 1, 2), load, save, get, closed_through=date(2026, 12, 3))
    assert later[-1] == out[-1] and date(2027, 1, 1) not in asked


def test_tab_is_on_the_positions_page_and_old_address_redirects():
    main = main_source()
    assert 'data-p2-view="trim">加減碼</button>' in main
    assert 'redirect("/web/positions?view=trim"' in main
    assert not (ROOT / "trim_planner.html").exists()


def test_signal_only_when_the_suggested_position_changes():
    info = trim_plan.market(bars([100.0] * 70 + [90.0]))
    item = trim_plan.news(info, None)
    assert (item["target_pct"], item["buy"], item["title"]) == (0, False, "大盤賣出訊號：建議持股 0%")
    assert "100% 改成 0%" in item["detail"] and item["day"] == info["as_of"]
    assert trim_plan.news(info, info["as_of"]) is None          # 看過了
    quiet = trim_plan.market(bars([100.0] * 70 + [90.0, 90.0]))
    assert trim_plan.news(quiet, None) is None                  # 第一次只看當天
    assert trim_plan.news(quiet, info["bars"][-2][0])["target_pct"] == 0   # 漏看一天會補

    held = [holding("甲", 1000, 600)]
    body = trim_plan.push_body(item, trim_plan.plan(held, cash=0, target_pct=0))
    assert body.splitlines()[1] == "照你的持股約要賣 60.0 萬元"
    assert trim_plan.push_body(item, None) == item["detail"]


def test_signal_shows_up_in_the_notice_center():
    import notification_center as nc
    item = trim_plan.news(trim_plan.market(bars([100.0] * 70 + [90.0])), None)
    page = nc.render_center("all", {"trim": [(item["day"], item)]}, today=date.fromisoformat(item["day"]))
    assert "大盤賣出訊號：建議持股 0%" in page and 'href="/web/positions?view=trim"' in page
    assert "trim" in nc.MINE
