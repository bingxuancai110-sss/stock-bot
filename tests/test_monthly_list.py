import datetime as D
import re

import pytest

import caution
import monthly_list as M
import notification_center
import swing_list


class Store(dict):
    def load(self, key):
        return self.get(key)

    def save(self, key, payload):
        self[key] = payload

    def delete(self, key):
        self.pop(key, None)


def pick(number, **more):
    code, place = f"{2000 + number}", number
    return {"code": code, "name": f"股{number}", "close": 100.0, "today": 0.01, "place": place, "p": [0.9, 0.8, 0.7, 0.6, 0.5],
            "y3": 0.4, "yp": 0.2, "off": 0.97, "pe": 15.0, "ps": 1.2, "sales": [1.0] * 13, **more}


def day(moves=None, index=100.0, opens=None, count=40):
    """每檔收 100；moves 是當天漲跌，opens 是開盤價。"""
    rows = {}
    for n in range(1, count + 1):
        code = f"{2000 + n}"
        rows[code] = [(moves or {}).get(code, 0.0), 100.0, 50.0, f"股{n}", (opens or {}).get(code, 100.0)]
    return {"i": index, "r": rows}


def bought():
    book = M.new_book("20270111", 100.0)
    M.rebalance(book, "20270111", [pick(n) for n in range(1, 31)])
    M.step(book, "20270112", day())
    return book


def test_first_buy_is_ten_equal_positions_with_all_the_money():
    book = bought()
    assert list(book["holdings"]) == [f"{2000 + n}" for n in range(1, 11)]
    values = {round(h["value"], 6) for h in book["holdings"].values()}
    assert len(values) == 1 and book["cash"] == 0
    assert M.equity(book) == pytest.approx(1 - swing_list.BUY_COST)


def test_limit_up_open_is_replaced_by_the_next_place():
    book = M.new_book("20270111", 100.0)
    M.rebalance(book, "20270111", [pick(n) for n in range(1, 31)])
    M.step(book, "20270112", day({"2003": 0.1}))
    assert "2003" not in book["holdings"] and "2011" in book["holdings"] and len(book["holdings"]) == 10
    assert "股11" in book["swap"]["buy"] and "股3" not in book["swap"]["buy"]


def test_top_twenty_stays_untouched_and_sold_money_goes_to_the_new_ones():
    book = bought()
    before = {code: h["value"] for code, h in book["holdings"].items()}
    # 第 1 檔掉到 21 名、第 2 檔不再過關；第 3 檔掉到 20 名仍續抱
    ranked = [pick(n) for n in range(4, 24)]
    ranked = [dict(p, place=n) for n, p in enumerate(ranked, 1)]
    ranked[19] = pick(3, place=20)
    ranked.append(pick(1, place=21))
    M.rebalance(book, "20270211", ranked, {"2002": "跌破均線"})
    assert set(book["sell"]) == {"2001", "2002"}
    assert book["sell"]["2001"] == "掉到第 21 名" and book["sell"]["2002"] == "跌破均線"
    assert [p["code"] for p in M.to_buy(book)] == ["2011", "2012"]
    M.step(book, "20270212", day())
    assert {"2011", "2012", "2003"} <= set(book["holdings"]) and len(book["holdings"]) == 10
    assert book["holdings"]["2005"]["value"] == pytest.approx(before["2005"])
    freed = (before["2001"] + before["2002"]) * (1 - swing_list.SELL_COST) / 2 * (1 - swing_list.BUY_COST)
    assert book["holdings"]["2011"]["value"] == pytest.approx(freed)
    assert len(book["done"]) == 2 and all(r < 0 for r in book["done"])


def test_a_stock_that_cannot_be_sold_waits_and_its_replacement_too():
    book = bought()
    ranked = [dict(pick(n), place=n - 1) for n in range(2, 31)]
    M.rebalance(book, "20270211", ranked)
    M.step(book, "20270212", day({"2001": -0.1}))
    assert set(book["sell"]) == {"2001"} and len(book["holdings"]) == 10
    M.step(book, "20270215", day())
    assert "2001" not in book["holdings"] and "2011" in book["holdings"] and not book["sell"] and not book["buy"]


def test_curve_uses_total_return_index_when_available():
    book = bought()
    M.step(book, "20270113", day({f"{2000 + n}": 0.02 for n in range(1, 41)}, index=101.0, opens=None), market=0.03)
    assert book["curve"][-1][2] == pytest.approx(1.03)
    M.step(book, "20270114", day(index=102.01))
    assert book["curve"][-1][2] == pytest.approx(1.03 * 1.01, abs=1e-4)


def test_signal_day_is_first_open_day_from_the_11th():
    assert M.next_signal(D.date(2026, 12, 25)) == D.date(2027, 1, 11)
    assert M.next_signal(D.date(2027, 1, 11)) == D.date(2027, 2, 11)
    assert M.next_signal(D.date(2027, 7, 1)) == D.date(2027, 7, 12)      # 7/11 是週日
    closed = lambda d: d.weekday() < 5 and d != D.date(2027, 1, 11)
    assert M.next_signal(D.date(2027, 1, 5), closed) == D.date(2027, 1, 12)


def test_selection_waits_for_the_evening_and_runs_once_a_month():
    book = M.new_book("20270108", 100.0)
    book["signal_day"] = "20261225"
    at = lambda *a: D.datetime(2027, 1, *a)
    assert not M.signal_due(book, "20270108", at(8, 21))
    assert not M.signal_due(book, "20270111", at(11, 16))
    assert M.signal_due(book, "20270111", at(11, 20, 30))
    assert M.signal_due(book, "20270111", at(12, 8))            # 前一晚沒跑到，隔天早上補選
    book["signal_day"] = "20270111"
    assert not M.signal_due(book, "20270112", at(12, 21))


def revenue(latest):
    months = M._months_back("20270111", M.REV_MONTHS)
    table = {}
    for n, month in enumerate(months):
        table[month] = {}
        for k in range(1, 201):
            base = 1000.0 + k + (n * 7 + k) % 13 * 5
            table[month][str(2000 + k)] = base * (1 + latest.get(str(2000 + k), k / 1000) if n < 3 else 1)
    return months, table


def prices(**more):
    out = {str(2000 + k): {"name": f"股{k}", "close": 50.0, "today": 0.0, "traded": 120, "value": 100.0, "above": True} for k in range(1, 201)}
    for code, change in more.items():
        out[code[1:]].update(change)
    return out


def test_score_applies_every_filter():
    months, table = revenue({"2150": 0.9})
    highs = {str(2000 + k): 0.5 + k / 400 for k in range(1, 201)}
    highs["2150"] = 0.99
    quarters = {str(2000 + k): (4.0, 0) for k in range(1, 201)}
    quarters["2199"] = (4.0, 3)
    shares = {str(2000 + k): 1e6 for k in range(1, 201)}
    failed = {}
    ranked = M.score(prices(_2198={"above": False}, _2197={"close": 9.0}, _2196={"value": 19.0}, _2195={"traded": 99}),
                     highs, table, months, quarters, shares, failed)
    assert failed["2198"] == "跌破均線" and failed["2199"] == "近八季虧損太多" and failed["2110"] == "離高點超過 10%"
    codes = [p["code"] for p in ranked]
    assert codes[0] == "2150" and [p["place"] for p in ranked] == list(range(1, len(ranked) + 1))
    assert not {"2199", "2198", "2197", "2196", "2195"} & set(codes)
    assert all(highs[c] >= 0.9 for c in codes)
    top = ranked[0]
    assert top["pe"] == 12.5 and top["y3"] == pytest.approx(0.9, abs=0.05) and len(top["sales"]) == 13


def test_missing_numbers_get_a_low_place_instead_of_dropping_out():
    months, table = revenue({})
    highs = {str(2000 + k): 0.95 for k in range(1, 201)}
    ranked = M.score(prices(), highs, table, months, {}, {})
    assert ranked and all(p["p"][3] == p["p"][4] == M.MISSING and p["pe"] is None and p["ps"] is None for p in ranked)
    assert M._why(ranked[0], months[0]).count("—") == 2


class Page:
    status_code = 200

    def __init__(self, rows):
        self.content = "".join(f"<tr align=right><td align=center>{c}</td><td>名</td><td>{a:,}</td><td>1</td><td>{b:,}</td></tr>" for c, a, b in rows).encode("big5")

    def raise_for_status(self):
        pass


class Pages:
    def __init__(self):
        self.asked = []

    def get(self, url, **_):
        self.asked.append(re.search(r"_(\d+_\d+)_\d\.html", url)[1])
        return Page([("2330", 200, 100)])


def test_revenue_pages_fill_37_months_from_25_pages():
    web, months, table = Pages(), M._months_back("20270111", M.REV_MONTHS), {}
    rounds = 0
    while not M.fill_revenue(table, months, web, 4, pause=0):
        rounds += 1
    assert rounds == 6 and len(web.asked) == 100
    assert set(table["m"]) == set(months) and table["m"][months[0]]["2330"] == 200 and table["m"][months[-1]]["2330"] == 100
    M.fill_revenue(table, months, web, 4, pause=0)
    assert len(web.asked) == 100
    M.fill_revenue(table, months, web, 4, fresh=True, pause=0)       # 選股時最新一個月重抓
    assert len(web.asked) == 104


def test_prices_are_filled_back_to_120_days_and_removed_when_not_needed(monkeypatch):
    monkeypatch.setattr(swing_list, "fetch_day", lambda d, http: {"i": 1, "r": {}} if d != D.date(2026, 9, 28) else {"closed": True})
    store, state = Store(), {}
    days, cursor = [], D.date(2026, 12, 24)
    while len(days) < 80:
        if cursor.weekday() < 5:
            days.append(cursor.strftime("%Y%m%d"))
        cursor -= D.timedelta(days=1)
    days.sort()
    span = []
    for _ in range(12):
        span = M.fill_prices(state, days, store, None, 4)
        if span:
            break
    assert len(span) == 120 and span == sorted(span) and span[-80:] == days
    assert len(state["back"]) == 40
    longer = sorted(state["back"])[-39:] + days
    M.fill_prices(state, longer, store, None, 4)
    assert len(state["back"]) == 1


def started_state():
    book = bought()
    return {"book": book, "month": "202612", "news": []}


def test_news_push_and_notice_center():
    book = M.new_book("20270111", 100.0)
    M.rebalance(book, "20270111", [pick(n) for n in range(1, 31)])
    news = M.news_for(book, "20270111")
    assert len(news) == 10
    title, body = M.push_text(news)
    assert title == "每月換 下個開盤日換股" and body.split("\n")[0] == "買 10 檔：股1、股2、股3、股4…"
    assert M.push_text(news, True) == ("9 點開盤換股", "買 10 檔：股1、股2、股3、股4…")
    state = {"book": book}
    assert M.pending_news(state) == news
    M.step(book, "20270112", day())
    assert M.pending_news(state) == []
    M.rebalance(book, "20270211", [pick(n) for n in range(1, 31)])
    assert M.push_text(M.news_for(book, "20270211"))[0] == "每月換 這個月不用換"

    class Cursor:
        def execute(self, sql, *_):
            assert "monthly_list:state" in sql

        def fetchall(self):
            return [([dict(news[0], mode=None)],), ([news[0]],), (None,)]
    found = notification_center.read_events(Cursor(), "swing", "u", D.date(2027, 1, 12))
    assert [event["event_key"] for _, event in found] == ["buy:2001", "month:buy:2001"]


def test_page_before_the_first_selection():
    empty = M.render_panel(None, D.date(2026, 12, 25))
    assert "第一次要整理資料" in empty and "1/11（一）" in empty and "1/12（二） 開盤" in empty
    state = {"book": dict(M.new_book("20261225", 100.0), signal_day="20261225"), "watch": [pick(n) for n in range(1, 11)], "watch_day": "20261225", "month": "202611"}
    page = M.render_panel(state, D.date(2026, 12, 25))
    assert "先不買" in page and page.count('class="sw-k"') == 10 and "還沒開始買" in page


def test_page_after_buying_and_switch():
    page = M.render_panel(started_state(), D.date(2027, 1, 13))
    assert "現在抱的 10 檔" in page and "這次換股" in page and "2/11（四）" in page
    for words in ("近八季虧損不到 3 季", "年增變快：比三個月前快多少（算兩倍）", "買幾檔比較好", "每年都贏大盤"):
        assert words in page
    assert all(mine > market for _, mine, market in M.YEARS)
    whole = swing_list.render_page_body({}, (), page, M.CSS)
    assert whole.count('name="sw-mode"') == 2 and whole.count('id="swing-list"') == 1
    assert "sw-mode-week" not in swing_list.render_page_body({}).split("</style>")[1]


def test_update_goes_from_collecting_to_preview_to_first_selection(monkeypatch):
    store = Store()
    days = ["20261224", "20261225"]
    store[swing_list.STATE_KEY] = {"days": days}
    for d in days:
        store[swing_list.day_key(d)] = day()
    monkeypatch.setattr(M, "fill_prices", lambda state, d, *a, **k: state.update(back=[]) or d)
    monkeypatch.setattr(M, "fill_revenue", lambda table, months, *a, **k: table.update(own=months[:25], m={m: {"2001": 1} for m in months}) or True)
    monkeypatch.setattr(M, "_price_facts", lambda *a: {})
    monkeypatch.setattr(M, "_quarter_facts", lambda *a: {})
    monkeypatch.setattr(M, "fetch_shares", lambda http: {})
    monkeypatch.setattr(M, "fetch_total_return", lambda month, http: {})
    monkeypatch.setattr(M, "fetch_etf", lambda month, http: {"20270112": [0.0, 100.0, 101.0]})
    monkeypatch.setattr(M, "score", lambda *a: [pick(n) for n in range(1, 31)])
    run = lambda state, *at: M.update(state, D.datetime(*at), store, None, pause=0)

    state, done, note = run({}, 2026, 12, 25, 17, 0)
    assert not done and "避雷" in note and "book" not in state
    store[caution.STATE_KEY] = {"last": "20261225", "level": {}}
    state, done, _ = run(state, 2026, 12, 25, 17, 10)
    assert done and len(state["watch"]) == 10 and not state["book"]["buy"]

    store[swing_list.STATE_KEY]["days"] = days + ["20270111"]
    store[swing_list.day_key("20270111")] = day()
    store[caution.STATE_KEY]["last"] = "20270111"
    state, done, note = run(state, 2027, 1, 11, 17, 0)
    assert not done and "等晚上" in note
    state, done, _ = run(state, 2027, 1, 11, 20, 40)
    assert done and "watch" not in state and len(state["news"]) == 10 and state["book"]["curve"] == [["20270111", 1.0, 1.0]]

    store[swing_list.STATE_KEY]["days"].append("20270112")
    store[swing_list.day_key("20270112")] = day()
    state, done, note = run(state, 2027, 1, 12, 17, 0)
    assert done and len(state["book"]["holdings"]) == 10 and len(state["news"]) == 10


def test_gate_card_says_what_is_missing():
    closes = [140.0 - n for n in range(60)]
    book = {"index": closes, "curve": [["20261224", 1, closes[-1]]]}
    card = swing_list._gate_card(book)
    assert "先不要買，過了 0 關" in card and card.count("還差") == 2 and "還差 9" in card
    book["index"] = closes[::-1]
    assert "可以進場" in swing_list._gate_card(book)
    book["index"] = closes[::-1][:59]
    assert swing_list._gate_card(book) == ""


def test_blocked_revenue_page_is_not_mistaken_for_an_empty_month():
    class Blocked(Pages):
        def get(self, url, **_):
            page = super().get(url)
            if url.endswith("_1.html"):
                page.content = b"<html>FOR SECURITY REASONS, THIS PAGE CAN NOT BE ACCESSED</html>"
            return page
    with pytest.raises(ValueError):
        M.fetch_revenue("202611", Blocked())


class Reply:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_0050_counts_the_dividend_on_the_ex_day():
    class Http:
        def get(self, url, **_):
            if url == M.ETF_URL:
                row = lambda d, o, c, move: [d, "", "", o, "", "", c, move, "", ""]
                return Reply({"data": [row("115/07/20", "100.20", "99.20", "-0.95"), row("115/07/21", "100.00", "102.50", "X0.00")]})
            return Reply({"stat": "OK", "data": [["115年07月21日", "0050", "元大台灣50", "99.20", "98.60"]]})
    rows = M.fetch_etf("202607", Http())
    assert rows["20260720"][0] == pytest.approx(99.2 / 100.15 - 1, abs=1e-6)
    assert rows["20260721"] == [pytest.approx(102.5 / 98.6 - 1, abs=1e-6), 100.0, 102.5]


def test_real_record_buys_0050_at_the_same_open_and_stops_at_a_missing_day():
    book = bought()
    M.step(book, "20270113", day({f"{2000 + n}": 0.02 for n in range(1, 41)}))
    M.step(book, "20270114", day())
    assert M.record(book, {}) == []
    real = M.record(book, {"20270112": [0.5, 100.0, 101.0], "20270113": [0.01, 101.0, 102.0]})
    assert [p[0] for p in real] == ["20270112", "20270112", "20270113"]      # 14 日還沒有 0050
    assert real[1][2] == pytest.approx((1 - swing_list.BUY_COST) * 1.01, abs=1e-5)
    assert real[1][1] == pytest.approx(1 - swing_list.BUY_COST, abs=1e-5)
    assert real[2][2] == pytest.approx(real[1][2] * 1.01, abs=1e-5)


def test_page_compares_the_real_record_with_0050():
    book = bought()
    state = {"book": book, "month": "202612", "etf": {"20270112": [0.0, 100.0, 101.0]}}
    page = M.render_panel(state, D.date(2027, 1, 12))
    assert "真實成績・1/12 開盤到 1/12 收盤" in page and "0050 含息" in page and "輸 0050 1.0%" in page
    assert "各放 10 萬元" in page and "0050 賺" in page and "每個月的成績" in page
    waiting = M.new_book("20270111", 100.0)
    M.rebalance(waiting, "20270111", [pick(n) for n in range(1, 31)])
    assert "1/12（二）開盤買進起算" in M.render_panel({"book": waiting, "month": "202612"}, D.date(2027, 1, 11))
    before = {"book": M.new_book("20261225", 100.0), "watch": [pick(1)], "watch_day": "20261225", "month": "202611"}
    assert "1/12（二）開盤買進起算" in M.render_panel(before, D.date(2027, 1, 2))
