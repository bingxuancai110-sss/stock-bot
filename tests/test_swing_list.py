import datetime as D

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
    assert swing_list.market_above_ma20(history())
    assert not swing_list.market_above_ma20(history(index_step=-1.0))


def test_performance_starts_after_the_next_close_and_charges_only_new_names():
    periods = [{"signal_day": "1", "picks": [{"code": "1111"}], "market_ok": True}]
    swing_list.advance(periods, "2", {"i": 100, "r": {"1111": [0.5, 1, 1, ""]}})   # 進場日不算漲幅
    swing_list.advance(periods, "3", {"i": 110, "r": {"1111": [0.1, 1, 1, ""]}})
    (_, ret, index), = swing_list.performance(periods)
    assert round(ret, 5) == round((0.1 - swing_list.COST) / 10, 5)
    assert round(index, 5) == 0.1

    periods.append({"signal_day": "3", "picks": [{"code": "1111"}], "market_ok": True})
    swing_list.advance(periods, "4", {"i": 121, "r": {"1111": [0.1, 1, 1, ""]}})
    assert periods[0]["closed"] and periods[0]["last_day"] == "4"
    assert periods[1]["entry_day"] == "4"
    second = swing_list.performance(periods)[1]
    assert second[1] == 0.0          # 續抱不重複扣成本


def test_update_backfills_in_small_steps_then_publishes(monkeypatch):
    snapshots = iter(history(200))
    monkeypatch.setattr(swing_list, "fetch_day", lambda day, http: next(snapshots))
    monkeypatch.setattr(swing_list, "fetch_revenue",
                        lambda month, http: revenues()[0 if month == "202611" else 1])
    store, state = Store(), None
    now = D.datetime(2026, 12, 22, 16, 0)
    for _ in range(40):
        state = swing_list.update(state, now, store, None)
        if state.get("periods"):
            break
    assert state["collected"] == swing_list.WINDOW
    assert state["periods"][0]["signal_day"] == "20261222"
    assert "資料準備中" not in swing_list.render_page_body(state)
    assert "本期名單" in swing_list.render_page_body(state)


def test_one_failed_day_does_not_block_others(monkeypatch):
    def fetch(day, http):
        if day.day == 22:
            raise ConnectionError
        return history(1)[0]

    monkeypatch.setattr(swing_list, "fetch_day", fetch)
    state = swing_list.update(None, D.datetime(2026, 12, 22, 16, 0), Store(), None)
    assert state["days"] and "20261222" not in state["days"]
    assert not state.get("periods")


def test_empty_page_and_cash_period():
    assert "資料準備中" in swing_list.render_page_body(None)
    state = {"days": ["20261222"], "periods": [{"signal_day": "20261222", "market_ok": False, "picks": []}]}
    assert "空手" in swing_list.render_page_body(state)


def test_cash_period_still_lists_ranking_but_does_not_count_it():
    state = {"days": ["20261222"], "periods": [{
        "signal_day": "20261222", "market_ok": False, "picks": [],
        "watch": [{"code": "1111", "name": "甲", "close": 50.0, "ret60": 0.3, "rev": 1.0}]}]}
    page = swing_list.render_page_body(state)
    assert "不算成績" in page and "甲" in page


def test_plan_marks_keep_buy_and_sell_with_reasons():
    ranked = [{"code": str(n), "name": "股%d" % n, "close": 50.0, "place": n, "ret60": 0.1,
               "rev": 1.0, "p": [0.9, 0.8, 1.0]} for n in range(1, 16)]
    previous = {"picks": [{"code": "1", "name": "股1"}, {"code": "12", "name": "股12"}, {"code": "99", "name": "舊"}]}
    picks, watch, sells = swing_list.plan(previous, ranked, True, {"99": [0.0, 1200.0, 500.0, "舊"]})
    assert [p["action"] for p in picks[:2]] == ["keep", "buy"] and watch == []
    assert {s["code"]: s["reason"][:4] for s in sells} == {"12": "排名掉到", "99": "股價超出"}
    state = {"days": ["20261222"], "periods": [{"signal_day": "20261222", "market_ok": True,
                                               "picks": picks, "watch": watch, "sells": sells}]}
    page = swing_list.render_page_body(state)
    assert page.index(">賣出<") < page.index(">買進<") < page.index(">續抱<")

    picks, watch, sells = swing_list.plan(previous, ranked, False)
    assert picks == [] and len(watch) == 10 and len(sells) == 3
    assert all("大盤" in s["reason"] for s in sells)
