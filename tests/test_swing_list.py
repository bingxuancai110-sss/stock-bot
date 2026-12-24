import datetime as D
import html
import json
import re

import pytest

import swing_list


class Store(dict):
    def load(self, key):
        return self.get(key)

    def save(self, key, payload):
        self[key] = payload

    def delete(self, key):
        self.pop(key, None)


def history(days=61, index_step=1.0):
    """A 一路漲且震盪大、B 緩漲、C 下跌、D 成交太小。"""
    out = []
    for n in range(days):
        a = 0.03 if n % 2 else -0.01
        out.append({"i": 100 + n * index_step, "r": {
            "1111": [a, 50.0, 500.0, "甲"], "2222": [0.002, 50.0, 500.0, "乙"],
            "3333": [-0.003, 50.0, 500.0, "丙"], "4444": [0.05, 50.0, 5.0, "丁"]}})
    return out


def revenues():
    """新到舊。甲本月創高；乙是高點一半、丙更低。"""
    latest = {"1111": 200, "2222": 100, "3333": 20, "4444": 200}
    return [latest] + [{"1111": 100, "2222": 200, "3333": 100, "4444": 100}] * 11


def test_rank_orders_by_three_factors_and_drops_thin_stocks():
    picks = swing_list.rank(history(), revenues())
    assert [p["code"] for p in picks] == ["1111", "2222", "3333"]
    assert picks[0]["rev"] == 1.0 and picks[1]["rev"] == 0.5


def test_rank_needs_full_history_and_revenue():
    assert swing_list.rank(history(60), revenues()) == []
    assert swing_list.rank(history(), revenues()[:11]) == []


def test_revenue_month_counts_from_the_11th():
    assert swing_list.revenue_months("20261210")[0] == "202610"
    assert swing_list.revenue_months("20261211")[0] == "202611"
    assert swing_list.revenue_months("20260111")[:2] == ["202512", "202511"]


def test_market_filter():
    assert swing_list.market_strong([d["i"] for d in history()])
    assert not swing_list.market_strong([d["i"] for d in history(index_step=-1.0)])


def ranked(count=40):
    return [{"code": str(1000 + n), "name": "股%d" % n, "close": 50.0, "place": n, "ret60": 0.5,
             "rev": 1.0, "turnover": 500.0, "p": [0.9, 0.8, 1.0]} for n in range(1, count + 1)]


def snap(index=200, **returns):
    rows = {p["code"]: [0.0, 50.0, 500.0, p["name"]] for p in ranked()}
    rows.update({code[1:]: [r, 50.0, 500.0, ""] for code, r in returns.items()})
    return {"i": index, "r": rows}


def started():
    """第一天公布、第二天買滿 10 檔。"""
    book = swing_list.new_book("20261201", history(), 10)
    swing_list.rebalance(book, "20261201", ranked())
    assert len(book["buy"]) == 10 and not book["holdings"]
    swing_list.step(book, "20261202", snap())
    assert len(book["holdings"]) == 10 and not book["sell"]
    return book


def test_costs_are_charged_and_equity_follows_holdings():
    book = started()
    assert round(swing_list.equity(book), 4) == round(1 - swing_list.BUY_COST * swing_list.FIRST, 4)
    swing_list.step(book, "20261203", snap(_1001=0.09))
    assert book["holdings"]["1001"]["growth"] == 1.09


def test_stop_waits_while_the_stock_is_locked_limit_down():
    book = started()
    swing_list.step(book, "20261203", snap(_1001=-0.1))
    assert not book["sell"]
    swing_list.step(book, "20261204", snap(_1001=-0.1))
    assert "停損" in book["sell"]["1001"]
    swing_list.step(book, "20261207", snap(_1001=-0.1))        # 還在跌停，賣不掉
    assert "1001" in book["holdings"] and "1001" in book["sell"]
    assert "賣不掉" in swing_list.render_page_body({"days": [], "books": {"10": book}})
    swing_list.step(book, "20261208", snap(_1001=-0.02))
    assert "1001" not in book["holdings"] and not book["sell"]
    assert round(book["log"][-1]["ret"], 4) == round(0.9 ** 3 * 0.98 - 1, 4)


def test_rebalance_keeps_strong_names_and_replaces_the_rest():
    book = started()
    order = ranked()
    order[0]["place"], order[1]["place"] = 30, 31              # 1001 剛好留下、1002 掉出去
    swing_list.rebalance(book, "20261216", order)
    assert set(book["sell"]) == {"1002"} and "31" in book["sell"]["1002"]
    assert [p["code"] for p in book["buy"]] == ["1011"]


def test_market_break_sells_everything_and_no_buying_until_it_recovers():
    book = started()
    swing_list.step(book, "20261203", snap(index=100))
    assert len(book["sell"]) == 10
    swing_list.step(book, "20261204", snap(index=100))
    assert not book["holdings"]
    swing_list.rebalance(book, "20261204", ranked())
    assert not book["buy"] and len(book["watch"]) == 10
    page = swing_list.render_page_body({"days": [], "books": {"10": book}})
    assert "現在空手" in page and "不用動" in page


def test_limit_up_names_are_not_chased():
    book = swing_list.new_book("20261201", history(), 10)
    swing_list.rebalance(book, "20261201", ranked())
    swing_list.step(book, "20261202", snap(_1001=0.1))
    assert "1001" not in book["holdings"] and len(book["holdings"]) == 9


def test_update_backfills_in_small_steps_then_publishes(monkeypatch):
    snapshots = iter(history(200))
    monkeypatch.setattr(swing_list, "fetch_day", lambda day, http: next(snapshots))
    monkeypatch.setattr(swing_list, "fetch_revenue",
                        lambda month, http: revenues()[0 if month == "202611" else 1])
    store, state = Store(), None
    now = D.datetime(2026, 12, 22, 16, 0)
    for _ in range(40):
        state = swing_list.update(state, now, store, None)
        if state.get("books"):
            break
    assert state["collected"] == swing_list.WINDOW
    assert state["books"]["3"]["signal_day"] == state["applied"] == "20261222"
    again = swing_list.update(state, now, store, None)
    assert again["books"]["3"]["curve"] == state["books"]["3"]["curve"]     # 同一天重跑不會重複記
    state = swing_list.update(state, now + D.timedelta(days=1), store, None)
    assert state["applied"] == "20261223" and all(len(b["curve"]) == 2 for b in state["books"].values())


def test_institutional_chart_shows_who_bought():
    card = swing_list.flow_card([("202612%02d" % day, 100, -20, 0) for day in range(1, 11)])
    assert "近 5 天買 400 張" in card and "賣 100 張" in card
    assert "還沒有法人買賣資料" in swing_list.flow_card([])


def test_rows_are_collapsed_and_load_on_open():
    page = swing_list.render_page_body({"days": [], "books": {"10": started()}})
    assert page.count('<details class="sw-k"') == 10 and "sw-k\" open" not in page
    assert page.count("<div data-flow>") == 10 and "sw-flow-h\"" not in page


def test_one_failed_day_does_not_block_others(monkeypatch):
    def fetch(day, http):
        if day.day == 22:
            raise ConnectionError
        return history(1)[0]

    monkeypatch.setattr(swing_list, "fetch_day", fetch)
    state = swing_list.update(None, D.datetime(2026, 12, 22, 16, 0), Store(), None)
    assert state["days"] and "20261222" not in state["days"]
    assert not state.get("books")


def test_page_before_data_is_ready():
    assert "資料準備中" in swing_list.render_page_body(None)


def test_default_is_three_equal_positions():
    book = swing_list.new_book("20261201", history())
    swing_list.rebalance(book, "20261201", ranked())
    assert [p["code"] for p in book["buy"]] == ["1001", "1002", "1003"]
    swing_list.step(book, "20261202", snap())
    values = [h["value"] for h in book["holdings"].values()]
    assert len(values) == 3 and max(values) - min(values) < 0.01 and round(book["cash"], 2) == 0.3
    page = swing_list.render_page_body({"days": [], "books": {"3": book}})
    assert 'id="sw-size-3" checked' in page and page.count(" checked>") == 1


def test_overextended_names_are_not_bought_but_stay_if_held():
    book = swing_list.new_book("20261201", history())
    order = ranked()
    order[0]["ret60"] = 1.6
    swing_list.rebalance(book, "20261201", order)
    assert [p["code"] for p in book["buy"]] == ["1002", "1003", "1004"]
    swing_list.step(book, "20261202", snap())
    order[1]["ret60"] = 1.6
    swing_list.rebalance(book, "20261216", order)
    assert not book["sell"] and "1002" in book["holdings"]


def test_add_once_then_trailing_exit():
    book = started()
    swing_list.step(book, "20261203", snap(_1001=0.04))
    assert not book["add"]
    swing_list.step(book, "20261204", snap(_1001=0.04))
    assert book["add"] == ["1001"]
    page = swing_list.render_page_body({"days": [], "books": {"10": book}})
    assert "加碼" in page and 'data-code="1001"' in page
    cash = book["cash"]
    swing_list.step(book, "20261207", snap())
    held = book["holdings"]["1001"]
    assert held["added"] == "20261207" and book["cash"] < cash and not book["add"]
    assert 1 < held["base"] < held["growth"]
    at = swing_list.levels(held)
    assert at["add"] is None and at["exit"] == max(at["cost"] * 0.85, at["peak"] * 0.75)
    for day in ("20261208", "20261209", "20261210", "20261211", "20261214", "20261214"):
        swing_list.step(book, day, snap(_1001=0.08))
    assert held["peak"] > 1.5 and not book["sell"]
    at = swing_list.levels(held)
    assert at["exit"] > at["cost"] and swing_list.exit_word(at) == "停利"
    for day in ("20261215", "20261216"):
        swing_list.step(book, day, snap(_1001=-0.08))
    assert "停利" in book["sell"]["1001"]


def test_trail_tightens_after_thirty_percent():
    held = dict(close=120.0, growth=1.2, base=1.0, peak=1.29, added="20261207")
    assert swing_list.levels(held)["exit"] == pytest.approx(96.75)      # 還沒漲過 30%：回落 25%
    held["peak"] = 1.3
    assert swing_list.levels(held)["exit"] == pytest.approx(110.5)      # 漲過 30%：回落 15%
    held.update(base=1.1, locked=True)
    assert swing_list.levels(held)["exit"] == pytest.approx(110.5)      # 加碼墊高成本也不放寬

    book = started()
    for day in ("20261203", "20261204", "20261207", "20261208", "20261209", "20261210"):
        swing_list.step(book, day, snap(_1001=0.08))
    assert book["holdings"]["1001"]["locked"] and not book["sell"]
    for day in ("20261211", "20261214"):
        swing_list.step(book, day, snap(_1001=-0.08))
    assert "回落超過 15%，停利" in book["sell"]["1001"]


def test_limit_up_postpones_the_add():
    book = started()
    swing_list.step(book, "20261203", snap(_1001=0.1))
    swing_list.step(book, "20261204", snap(_1001=0.1))
    assert not book["holdings"]["1001"]["added"] and book["add"] == ["1001"]


def test_market_needs_month_line_above_quarter_line():
    falling = [200 - n for n in range(55)]
    assert not swing_list.market_strong(falling + [150, 155, 160, 165, 170])    # 站上月線，但月線還在季線下
    assert not swing_list.market_strong([1.0 + n for n in range(59)])           # 天數不夠


def test_thin_names_are_ranked_but_not_bought():
    book = swing_list.new_book("20261201", history())
    order = ranked()
    order[0]["turnover"] = 200.0
    swing_list.rebalance(book, "20261201", order)
    assert [p["code"] for p in book["buy"]] == ["1002", "1003", "1004"]


def test_scoreboard_compares_with_the_market_by_month():
    book = started()
    assert "開始記" in swing_list._hero(swing_list.new_book("20261201", history()))
    book["curve"] = [["20261130", 1.0, 100], ["20261201", 1.1, 100], ["20261231", 1.2, 110], ["20270104", 1.08, 110]]
    book["done"] = [0.2, -0.1, 0.4]
    score = swing_list.scoreboard(book)
    assert [m[0] for m in score["months"]] == ["202612", "202701"]
    assert round(score["mine"], 4) == 0.08 and round(score["market"], 4) == 0.1
    assert round(score["drop"], 4) == -0.1 and (score["count"], score["wins"]) == (3, 2)
    card = swing_list._hero(book) + swing_list._month_card(book)
    assert "輸大盤 2.0%" in card and "2 個月裡贏 1 個月" in card and "現在 3 筆" in card


def test_finished_trades_are_counted():
    book = started()
    swing_list.step(book, "20261203", snap(_1001=-0.09))
    swing_list.step(book, "20261204", snap(_1001=-0.09))
    swing_list.step(book, "20261207", snap())
    assert len(book["done"]) == 1 and book["done"][0] < -0.15


def test_stock_under_its_quarter_line_is_not_bought():
    days = history()
    for day, move in zip(days[-10:], [-0.09] * 10):
        day["r"]["1111"][0] = move
    revenue = {code: 100 for code in days[-1]["r"]}
    picks = {p["code"]: p["above"] for p in swing_list.rank_all(days, [revenue] * 12)}
    assert picks["1111"] is False and picks["2222"] is True
    book = swing_list.new_book("20261201", days, 3)
    swing_list.rebalance(book, "20261201", [dict(p, above=p["place"] != 1) for p in ranked()])
    assert ranked()[0]["code"] not in [p["code"] for p in book["buy"]] and len(book["buy"]) == 3


def test_watch_list_numbers_have_no_gaps():
    book = swing_list.new_book("20261201", history(), 3)
    book["market_ok"] = False
    swing_list.rebalance(book, "20261201", [dict(p, above=p["place"] != 2) for p in ranked()])
    page = swing_list.render_page_body({"days": [], "books": {"3": book}})
    assert [p["place"] for p in book["watch"]] == [1, 3, 4]
    assert re.findall(r'class="sw-no">(\d+)</i>', page) == ["1", "2", "3"]


def test_news_tells_what_to_do_next():
    book = started()
    book["market_ok"], code = True, next(iter(book["holdings"]))
    book["signal_day"] = book["curve"][-1][0]
    book["sell"], book["add"], book["buy"] = {code: "停損"}, [], [dict(ranked()[-1], close=100)]
    news = swing_list.news_for(book, "20261223", was_strong=False)
    assert [n["event_key"].split(":")[0] for n in news] == ["strong", "sell", "buy"]
    assert news[0]["day"] == "2026-12-23" and "12/25（五）收盤選股" in news[0]["detail"]
    assert "先買七成" in news[2]["detail"] and "85.0" in news[2]["detail"]
    title, body = swing_list.push_text(news)
    assert title == "波段 大盤轉強，賣 1 檔、買 1 檔" and body.startswith("賣 ") and "停損" in body.split("\n")[1]
    assert not any("<" in n["detail"] for n in news)      # 這段文字直接進手機和通知台，不能帶網頁標記
    book["market_ok"], book["sell"], book["buy"] = False, {}, []
    assert [n["title"] for n in swing_list.news_for(book, "20261223", True)] == ["大盤轉弱"]
    assert swing_list.news_for(book, "20261223", False) == []


def test_update_keeps_news_once(monkeypatch):
    days = history(200)
    snapshots = iter(days)
    monkeypatch.setattr(swing_list, "fetch_day", lambda day, http: next(snapshots))
    monkeypatch.setattr(swing_list, "fetch_revenue", lambda month, http: revenues()[0 if month == "202611" else 1])
    store, state, now = Store(), None, D.datetime(2026, 12, 22, 16, 0)
    while not (state or {}).get("books"):
        state = swing_list.update(state, now, store, None)
    assert not state.get("news")                       # 第一次建立不通知
    for book in state["books"].values():
        book["market_ok"] = not swing_list.market_strong(book["index"][1:] + [book["index"][-1]])
    state = swing_list.update(state, now + D.timedelta(days=1), store, None)
    keys = [(n["day"], n["event_key"]) for n in state["news"]]
    assert ("2026-12-23", "strong") in keys or ("2026-12-23", "weak") in keys
    state = swing_list.update(state, now + D.timedelta(days=1), store, None)
    assert [(n["day"], n["event_key"]) for n in state["news"]] == keys
    stamp = state["updated"]
    assert stamp.endswith(" 16:00") and swing_list.update(state, D.datetime(2026, 12, 24, 9, 0), store, None)["updated"] == stamp


def test_listed_prices_follow_the_latest_close():
    book = swing_list.new_book("20261201", history())
    book["watch"] = [{"code": "1001", "close": 100.0}, {"code": "9999", "close": 50.0}]
    days = [{"r": {"1001": [0.0, 80.0, 500]}}] + [{"r": {"1001": [0.25, 100.0, 500]}}] + [{"r": {"1001": [0.0, 100.0, 500]}}] * 17
    swing_list.refresh_quotes({"3": book}, days + [{"r": {"1001": [0.02, 102.0, 500]}}])
    pick = book["watch"][0]
    assert (pick["close"], pick["today"], len(pick["back"]), pick["back"][-1]) == (102.0, 0.02, 20, 1.0)
    assert pick["back"][0] * 102 == pytest.approx(80, abs=0.01)
    at = swing_list._fresh_levels(dict(pick, back=[0.95] * 19 + [1.0]))
    assert at["support"] and at["exit"] == pytest.approx(96.9)          # 支撐比跌 15% 高，用支撐
    assert swing_list._fresh_levels(pick)["exit"] == pytest.approx(86.7)    # 支撐太遠，用跌 15%
    drawn = lambda a: json.loads(html.unescape(re.search(r'data-plan="([^"]*)"', swing_list._row(dict(pick, name="甲"), "1001", "", body="x", at=a))[1]))["exit"]
    assert drawn(swing_list._fresh_levels(pick)) == {"price": 86.7, "name": "停損"}    # 圖上畫的就是會賣的價位
    assert drawn(at) == {"price": 96.9, "name": "支撐"}
    assert "跌 15% 就賣" in swing_list._levels_grid(swing_list._fresh_levels(pick), False)
    assert book["watch"][1] == {"code": "9999", "close": 50.0}    # 當天沒成交就留著舊的


def test_closing_below_the_20_day_low_sells():
    book = swing_list.new_book("20261201", history(), 3)
    book["buy"] = [dict(ranked()[0], back=[0.96] * 19 + [1.0])]
    code = book["buy"][0]["code"]
    swing_list.step(book, "20261202", snap())
    swing_list.step(book, "20261203", snap(**{"_" + code: -0.04}))      # 剛好收在支撐，不算跌破
    assert len(book["holdings"][code]["path"]) == 22 and not book["sell"]
    swing_list.step(book, "20261204", snap(**{"_" + code: -0.01}))
    assert book["sell"][code] == "收盤跌破前 20 天最低收盤，停損"


def test_limit_up_and_down_are_marked():
    row = lambda close, today: swing_list._row({"name": "甲", "close": close, "today": today}, "3105", "")
    assert 'data-lim="down"' in row(518, -0.09913) and "跌停 " in row(518, -0.09913)
    assert 'data-lim="up"' in row(81.6, 0.09973) and "漲停 " in row(81.6, 0.09973)
    assert 'data-lim=""' in row(396, 0.056)


HOLIDAYS = {D.date(2026, 12, 25), D.date(2027, 1, 1), *(D.date(2027, 2, n) for n in range(2, 11))}


def trading(day):
    return day.weekday() < 5 and day not in HOLIDAYS


def test_pick_day_is_the_last_trading_day_of_the_week():
    after = lambda text: swing_list.next_pick(text, trading).strftime("%Y%m%d")
    assert after("20261214") == "20261218" and after("20261217") == "20261218"
    assert after("20261218") == "20261224"          # 12/25 週五休市，提前到週四
    assert after("20261224") == "20261231" and after("20270104") == "20270108"
    assert after("20270129") == "20270201"          # 春節那週只有週一開盤
    assert after("20270201") == "20270212"

    due = lambda days, signal, closed=(), calendar=trading: swing_list.pick_due(days, signal, closed, calendar)
    assert not due(["20261221", "20261222", "20261223"], "20261222")
    assert due(["20261222", "20261223", "20261224"], "20261222")
    assert not due(["20261223", "20261224"], "20261224") and not due(["20261224", "20261228"], "20261224")
    assert due(["20261224", "20261228"], "20261222")          # 那天沒跑到，下一次補
    weekday = lambda day: day.weekday() < 5
    assert not due(["20261224"], "20261218", calendar=weekday)
    assert due(["20261224"], "20261218", {"20261225"}, weekday)      # 臨時停市：確定沒開盤後就算收完


def test_orders_fill_at_the_open():
    bar = lambda ret, opening, close: {"i": 200, "r": {"1001": [ret, close, 500.0, "股1", opening]}}
    book = swing_list.new_book("20261201", history(), 3)
    swing_list.rebalance(book, "20261201", ranked(1))
    book["buy"][0]["back"] = [1.0] * 20
    swing_list.step(book, "20261202", bar(0.08, 52.0, 54.0))            # 前收 50，開 52，收 54
    held = book["holdings"]["1001"]
    assert held["growth"] == pytest.approx(54 / 52) and held["close"] == 54 and held["today"] == 0.08
    assert swing_list.levels(held)["cost"] == pytest.approx(52)
    assert held["path"][0] == pytest.approx(50 / 52, abs=1e-3) and len(held["path"]) == 21
    book["add"] = []
    book["sell"] = {"1001": "停損"}
    swing_list.step(book, "20261203", bar(-0.1, 48.6, 48.6))            # 開盤就跌停
    assert "1001" in book["holdings"]
    swing_list.step(book, "20261204", bar(-0.05, 47.0, 46.17))
    assert book["log"][-1]["ret"] == pytest.approx(47 / 52 - 1, abs=1e-3)

    book = swing_list.new_book("20261201", history(), 3)
    swing_list.rebalance(book, "20261201", ranked(1))
    swing_list.step(book, "20261202", bar(0.02, 55.0, 51.0))            # 開盤漲停，後來打開也不追
    assert not book["holdings"]


def test_day_snapshot_keeps_the_opening_price():
    import hot_rank
    fields = ["證券代號", "證券名稱", "成交股數", "成交金額", "開盤價", "收盤價", "漲跌(+/-)", "漲跌價差"]
    rows = hot_rank._parse_twse({"stat": "OK", "date": "20261224", "tables": [
        {"fields": fields, "data": [["2330", "台積電", "1,000", "1,000,000", "990.00", "1,000.00", "<p>+</p>", "20.00"]]}]}, "20261224")
    assert rows["2330"]["open"] == 990.0


def test_card_tells_when_the_list_updates():
    state = {"applied": "20261223", "books": {"3": dict(swing_list.new_book("20261222", history()), signal_day="20261222")}}
    say = lambda state, *at: dict(swing_list.schedule(state, D.datetime(2026, 12, *at), trading)[0])
    assert say(state, 24, 13, 44) == {"下次選股": "今天 12/24（四）約 15:30 後更新", "上次更新": "12/23 收盤後"}
    assert "還在等今天 12/24（四）的收盤資料" in say(state, 24, 15, 30)["選股"]
    rows, until = swing_list.schedule(state, D.datetime(2026, 12, 24, 13, 44), trading)
    assert until == D.datetime(2026, 12, 24, 15, 30)
    page = swing_list.render_page_body(state, rows)
    assert "<dt>下次選股</dt><dd>今天 12/24（四）約 15:30 後更新</dd>" in page

    state.update(applied="20261224", updated="20261224 15:36")
    assert "名單還在整理" in say(state, 24, 15, 40)["選股"]
    state["books"]["3"]["signal_day"] = "20261224"
    assert say(state, 24, 15, 40) == {"下次更新": "12/28（一）約 15:30 後", "下次選股": "12/31（四）約 15:30 後", "上次更新": "12/24 15:36"}
    assert say(state, 27, 9, 0)["下次更新"].startswith("明天 12/28")
    state["closed"] = ["20261228"]          # 臨時停市
    assert say(state, 29, 9, 0)["下次更新"].startswith("今天 12/29")
