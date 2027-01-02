import datetime as D

import pytest

import caution
import monthly_list as M
import revenue_feed as F
import swing_list

HEAD = "出表日期,資料年月,公司代號,公司名稱,產業別,營業收入-當月營收,營業收入-上月營收,營業收入-去年當月營收"
WEEKDAY = swing_list._weekday


class Store(dict):
    def load(self, key):
        return self.get(key)

    def save(self, key, payload):
        self[key] = payload

    def delete(self, key):
        self.pop(key, None)


class Reply:
    def __init__(self, text, status=200):
        self.content, self.status_code = text.encode("utf-8" if text[:1] in "{<" else "utf-8-sig"), status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise ConnectionError(self.status_code)


class Mops:
    """假的公開資訊觀測站；rows 是 {市場: {代號: (當月, 去年)}}，blocked 裡的市場會被擋。"""
    def __init__(self, rows, period="115/12"):
        self.rows, self.period, self.blocked, self.asked = rows, period, set(), []
        self.singles, self.filed, self.single_blocked = [], set(), False

    def post(self, url, data=None, json=None, **_):
        if json:                        # 單一公司查詢
            self.singles.append(json["companyId"])
            if self.single_blocked:
                return Reply("<html>FOR SECURITY REASONS</html>")
            if json["companyId"] not in self.filed:
                return Reply('{"code":406,"message":"查無相符資料","result":null}')
            return Reply('{"code":200,"result":{"yymm":"11512","data":[["本月","1,234"],["去年同期","1,000"],["增減金額","234"]]}}')
        market = data["filePath"].strip("/").split("/")[1]
        self.asked.append(data["fileName"])
        if market in self.blocked:
            return Reply("FOR SECURITY REASONS, THIS PAGE CAN NOT BE ACCESSED.", 307)
        return Reply("\n".join([HEAD] + [f'"116/01/11","{self.period}","{c}","名{c}","業","{a}","1","{b}"'
                                        for c, (a, b) in self.rows[market].items()]))


def web(otc=True):
    return Mops({"sii": {"2330": (200, 100), "1590": (50, 40)}, "otc": {"6488": (30, 20)} if otc else {}})


def test_one_request_per_market_reads_both_years():
    site = web()
    assert F.fetch("202612", site) == ({"2330": 200, "1590": 50, "6488": 30}, {"2330": 100, "1590": 40, "6488": 20})
    assert site.asked == ["t21sc03_115_12.csv"] * 2


def test_blocked_or_wrong_month_is_never_taken_as_data():
    site = web()
    site.blocked = {"otc"}
    with pytest.raises(F.Blocked):
        F.fetch("202612", site)
    with pytest.raises(ValueError):
        F.fetch("202612", web(otc=False))
    with pytest.raises(Exception):
        F.fetch_market("202612", "sii", Mops({"sii": {"2330": (1, 1)}}, period="115/11"))


def test_deadline_moves_when_the_10th_is_a_holiday():
    assert F.deadline("202612", WEEKDAY) == D.date(2027, 1, 11)     # 1/10 是星期日
    assert F.deadline("202702", WEEKDAY) == D.date(2027, 3, 10)


def test_refresh_keeps_what_it_has_when_one_market_is_blocked():
    site, store = web(), Store()
    at = lambda *t: D.datetime(2027, 1, 11, *t)
    site.blocked = {"otc"}
    saved = F.refresh("202612", store, site, at(20, 30), pause=0)
    assert set(saved["now"]) == {"2330", "1590"} and saved["ok"] == ""
    site.blocked = set()
    assert F.refresh("202612", store, site, at(20, 32), pause=0)["ok"] == "" and len(site.asked) == 2   # 太快，不抓
    saved = F.refresh("202612", store, site, at(20, 35), pause=0)
    assert set(saved["now"]) == {"2330", "1590", "6488"} and saved["ok"] == "20270111 20:35"


def test_survey_checks_every_traded_stock_except_depositary_receipts():
    rows = {"2330": [0, 1, 9, "台積電"], "6488": [0, 1, 5, "環球晶"], "1590": [0, 1, 7, "亞德客"], "9136": [0, 1, 8, "巨騰-DR"]}
    got = F.survey({"month": "202612", "at": "", "ok": "", "now": {"2330": 1, "9999": 1}}, rows)
    assert got["total"] == 3 and got["n"] == 2 and got["missing"] == [["1590", "亞德客"], ["6488", "環球晶"]]


def test_half_filled_month_is_fetched_again_later(monkeypatch):
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    store = Store({swing_list.rev_key("202612"): {"1": 1}, swing_list.rev_key("202611"): {"1": 1, "2": 1, "3": 1}})
    site = Mops({"sii": {"0001": (5, 1)}, "otc": {"0002": (6, 1)}})
    tables = swing_list.revenue_tables(["202612", "202611"], store, site)
    assert set(tables[0]) == {"1", "0001", "0002"} and store[swing_list.rev_key("202612")] == tables[0]


def test_pick_stage():
    stage = lambda *t: M.pick_stage("20270111", D.datetime(2027, 1, *t))
    assert [stage(11, 23, 59), stage(12, 3), stage(12, 8), stage(12, 8, 15), stage(12, 8, 50), stage(12, 14), stage(13, 8)] == \
        ["wait", "quiet", "wait", "final", "closed", "closed", "closed"]
    friday = lambda *t: M.pick_stage("20270910", D.datetime(2027, 9, *t))
    assert [friday(11, 10), friday(13, 8, 20)] == ["wait", "final"]         # 中間隔週末，最後一次是星期一早上


# ── 選股日整段走一次 ──

CODES = [str(2000 + n) for n in range(40)]


def pick(n):
    return {"code": CODES[n - 1], "name": f"公司{n}", "close": 50.0, "today": 0.0, "place": n, "p": [0.5] * 5,
            "y3": 0.1, "yp": 0.1, "off": 1.0, "pe": 10.0, "ps": 1.0, "sales": [1.0] * 13}


@pytest.fixture
def world(monkeypatch):
    days, store = ["20270108", "20270111"], Store()
    store[swing_list.STATE_KEY] = {"days": list(days)}
    for d in days:
        store[swing_list.day_key(d)] = {"i": 100.0, "r": {c: [0.0, 50.0, 30.0, f"公司{c}", 50.0] for c in CODES}}
    store[caution.STATE_KEY] = {"last": "20270111", "level": {}}
    months = M._months_back("20270111", M.REV_MONTHS)
    store[M.REV_KEY] = {"own": months[1:M.REV_PAGES + 1], "m": {m: {c: 1 for c in CODES} for m in months[1:]}}
    monkeypatch.setattr(M, "fill_prices", lambda state, d, *a, **k: state.update(back=[]) or d)
    for name, value in (("_price_facts", {}), ("_quarter_facts", {}), ("fetch_total_return", {}), ("fetch_shares", {})):
        monkeypatch.setattr(M, name, lambda *a, value=value: value)
    seen = []
    monkeypatch.setattr(M, "score", lambda p, h, revenue, months, *a: seen.append(len(revenue[months[0]])) or [pick(n) for n in range(1, 31)])
    state = {"book": {**M.new_book("20270108", 100.0), "signal_day": "20261224"}, "watch": []}
    site = Mops({"sii": {c: (5, 1) for c in CODES[:20]}, "otc": {c: (5, 1) for c in CODES[20:]}})
    return store, state, site, seen


def run(world, state, *at):
    store, _, site, _ = world
    return M.update(state, D.datetime(2027, 1, *at), store, site, pause=0)


def drop(site, *codes):
    return {code: site.rows["otc"].pop(code) for code in codes}


def test_everyone_published_picks_the_same_evening(world):
    state, done, _ = run(world, world[1], 11, 20, 35)
    assert done and world[3] == [40] and state["short"] is None and not any(n["event_key"] == "short" for n in state["news"])


def test_waits_for_late_companies_and_picks_when_they_arrive(world):
    state, site = world[1], world[2]
    late = drop(site, CODES[-1])
    state, done, note = run(world, state, 11, 23, 30)           # 以前過了 23 點就直接選
    assert not done and "還缺 1 家" in note and not world[3]
    state, done, _ = run(world, state, 12, 0, 5)
    assert not done
    site.rows["otc"].update(late)
    state, done, _ = run(world, state, 12, 6, 30)
    assert not done and not world[3]                           # 收齊了，但不在半夜通知
    state, done, _ = run(world, state, 12, 8, 1)
    assert done and world[3] == [40] and state["short"] is None and state["book"]["signal_day"] == "20270111"


def test_last_call_picks_and_says_who_is_missing(world):
    state = world[1]
    del world[2].rows["sii"][CODES[0]]               # 排第一名，但沒公布
    state, done, _ = run(world, state, 12, 8, 10)
    assert not done
    state, done, _ = run(world, state, 12, 8, 16)
    assert done and state["short"]["n"] == 1
    extra = next(n for n in state["news"] if n["event_key"] == "short")
    assert CODES[0] not in [p["code"] for p in state["book"]["buy"]] and len(M.to_buy(state["book"])) == 10
    assert "1 家沒公布12 月營收" in extra["title"].replace(" 12", "12") and CODES[0] in extra["detail"]
    title, body = M.push_text(state["news"], True)
    assert title == "9 點開盤換股" and "有 1 家沒公布" in body
    page = M.render_panel(state, D.date(2027, 1, 12))
    assert "選股時還有 1 家沒公布" in page and CODES[0] in page


def test_company_dropped_by_the_table_is_found_by_asking_directly(world):
    """總表漏了但公司其實交了：單家查得到就補上，照常參加排名。"""
    state, site = world[1], world[2]
    del site.rows["sii"][CODES[0]]
    site.filed = {CODES[0]}
    run(world, state, 11, 23, 0)
    assert not site.singles                                     # 期限還沒過，不用問
    state, done, _ = run(world, state, 12, 8, 1)
    assert done and state["short"] is None and world[0][F.KEY]["now"][CODES[0]] == 1234
    assert world[0][M.REV_KEY]["m"]["202612"][CODES[0]] == 1234 and CODES[0] in [p["code"] for p in state["book"]["buy"]]


def test_no_answer_is_not_the_same_as_not_filed(world):
    state, site = world[1], world[2]
    del site.rows["sii"][CODES[0]]
    site.single_blocked = True
    state, done, note = run(world, state, 12, 8, 20)
    assert not done and "沒確認" in note
    site.single_blocked = False
    late = dict(state)
    state, done, _ = run(world, state, 12, 8, 26)
    assert done and "確定沒交" in state["news"][-1]["detail"] and state["short"]["unsure"] == 0
    assert late is not state


def test_held_company_that_is_late_is_not_sold_for_the_missing_number():
    book = M.new_book("20270210", 100.0)
    for n in (1, 25, 26):
        book["holdings"][CODES[n - 1]] = {**pick(n), "value": 0.1, "growth": 1.0, "day": "20270112"}
    M.rebalance(book, "20270211", [pick(n) for n in range(1, 31)], {}, {CODES[24]})
    assert list(book["sell"]) == [CODES[25]]


def test_too_many_missing_or_site_down_postpones_instead_of_picking(world):
    state, site = world[1], world[2]
    site.blocked = {"sii", "otc"}
    state, done, _ = run(world, state, 12, 8, 20)
    assert not done
    site.blocked = set()
    drop(site, *CODES[-4:])
    state, done, _ = run(world, state, 12, 8, 30)
    assert not done and not world[3]
    state, done, _ = run(world, state, 12, 8, 55)
    assert not done and [n["event_key"] for n in state["news"]] == ["late"]
    assert M.push_text(state["news"], True) == ("每月換 今天先不換股", "12 月營收還缺 4 家\n收盤後晚上再選")
    state, *_ = run(world, state, 12, 9, 0)
    assert len(state["news"]) == 1                              # 只說一次
    assert M.schedule(state, D.date(2027, 1, 12))[0] == ("下次選股", "等營收收齊")
    # 當天收盤後晚上補選，買進順延一天
    store = world[0]
    store[swing_list.STATE_KEY]["days"].append("20270112")
    store[swing_list.day_key("20270112")] = store[swing_list.day_key("20270111")]
    store[caution.STATE_KEY]["last"] = "20270112"
    site.rows["otc"].update({c: (5, 1) for c in CODES[20:]})
    state, done, _ = run(world, state, 12, 20, 35)
    assert done and state["book"]["signal_day"] == "20270112"


def test_card_shows_progress_before_the_pick(world):
    status = {"month": "202612", "at": "20270108 18:00", "ok": "20270108 18:00", "total": 1944, "n": 2, "missing": [["2330", "台積電"], ["6488", "<b>"]]}
    page = M._revenue_card(world[1], status, D.date(2027, 1, 8), WEEKDAY)
    assert "已公布 1,942／1,944 家，最晚 1/11（一）" in page and "台積電 2330" in page and "<b>" not in page
    assert M._revenue_card(world[1], status, D.date(2027, 2, 1), WEEKDAY) == "" and M._revenue_card(world[1], None, D.date(2027, 1, 8), WEEKDAY) == ""


def test_new_listing_gets_its_older_months_back():
    """上市前存的月份沒有這家公司，要回補一次；官方也沒有的不再重抓。"""
    months = M._months_back("20270111", M.REV_MONTHS)
    table = {"own": months[:M.REV_PAGES], "m": {m: {"2330": 7} for m in months}}

    class Site(Mops):
        def post(self, url, data, **_):
            year, month = data["fileName"][8:-4].split("_")
            self.period = f"{year}/{month}"
            return super().post(url, data)
    site = Site({"sii": {"2330": (9, 1)}, "otc": {"6599": (30, 20)}})
    rounds = 0
    while M.refill(table, months, ["2330", "6599", "3718"], site, pause=0):
        rounds += 1
    assert rounds == 12 and table["m"][months[1]] == {"2330": 7, "6599": 30} and table["none"][months[1]] == ["3718"]
    assert table["m"][months[-1]] == {"2330": 7, "6599": 20}
    asked = len(site.asked)
    site.blocked = {"sii"}
    assert M.refill(table, months, ["2330", "6599", "3718"], site, pause=0) == 0 and len(site.asked) == asked
    with pytest.raises(F.Blocked):
        M.refill(table, months, ["2330", "7777"], site, pause=0)
    assert "7777" not in str(table["none"])    # 被擋，下次再試
