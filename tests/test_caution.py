"""避雷：四個警訊、一年高點分批補、畫面只在中兩項以上出現。"""
import datetime as D
import re

import caution
import quarterly_financials
import stock_page
import swing_list
from test_swing_list import Store


def weekdays(end, count):
    out, day = [], D.datetime.strptime(end, "%Y%m%d").date()
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day.strftime("%Y%m%d"))
        day -= D.timedelta(days=1)
    return out[::-1]


def closes_for(day, first="20251201"):
    """1111 在 2026/3 有過高點、之後腰斬；2222 一路小漲。"""
    n = (D.datetime.strptime(day, "%Y%m%d") - D.datetime.strptime(first, "%Y%m%d")).days
    return {"1111": 100.0 if day <= "20260331" else 50.0, "2222": 100.0 + n * 0.1}


def snapshot(day):
    before = (D.datetime.strptime(day, "%Y%m%d").date() - D.timedelta(days=1))
    while before.weekday() > 4:
        before -= D.timedelta(days=1)
    old, new = closes_for(before.strftime("%Y%m%d")), closes_for(day)
    return {"i": 1, "r": {c: [new[c] / old[c] - 1, new[c], 500.0, c, new[c]] for c in new}}


def filled_store(days):
    store = Store()
    for day in days:
        store.save(swing_list.day_key(day), snapshot(day))
    return store


def fill(monkeypatch, days, closed=(), broken=()):
    broken, asked = list(broken), []

    def fetch(day, http):
        text = day.strftime("%Y%m%d")
        asked.append(text)
        if text in broken:
            broken.remove(text)
            raise ConnectionError
        return {"closed": True} if text in closed else snapshot(text)

    monkeypatch.setattr(swing_list, "fetch_day", fetch)
    store, state, done, rounds = filled_store(days), {}, False, 0
    while not done:
        state, done = caution.update_highs(state, days, store, None)
        rounds += 1
        assert rounds < 100
    return store, state, asked


def ratio(store, state, code):
    top = max((store.load(caution.high_key(caution._shift(state["last"][:6], -back))) or {}).get(code, 0) for back in range(12))
    return state["level"][code] / top


def test_one_year_high_is_rebuilt_backwards(monkeypatch):
    days = weekdays("20261224", 61)
    store, state, asked = fill(monkeypatch, days)
    assert abs(ratio(store, state, "1111") - 0.5) < 0.001
    assert abs(ratio(store, state, "2222") - 1) < 0.001
    assert min(asked) == "20260101" and len(asked) == len(set(asked))
    assert not set(asked) & set(days)


def test_backfill_survives_closed_days_and_failed_requests(monkeypatch):
    days = weekdays("20261224", 61)
    holiday = weekdays("20260220", 8)        # 比一輪能抓的天數還多，不能卡住
    store, state, asked = fill(monkeypatch, days, closed=holiday, broken=["20260601"])
    assert abs(ratio(store, state, "1111") - 0.5) < 0.001
    assert asked.count("20260601") == 2 and all(asked.count(d) == 1 for d in holiday)


def test_new_day_only_adds_that_day(monkeypatch):
    days = weekdays("20261224", 61)
    store, state, asked = fill(monkeypatch, days)
    known = len(asked)
    store.save(swing_list.day_key("20261228"), snapshot("20261228"))
    state, done = caution.update_highs(state, days[1:] + ["20261228"], store, None)
    assert done and state["last"] == "20261228" and len(asked) == known


def test_year_window_drops_the_oldest_month(monkeypatch):
    days = weekdays("20261224", 61)
    store, state, _ = fill(monkeypatch, days)
    assert store.load(caution.high_key("202601"))
    store.save(swing_list.day_key("20270104"), snapshot("20270104"))
    state, done = caution.update_highs(state, days[1:] + ["20270104"], store, None)
    assert done and store.load(caution.high_key("202601")) is None


def market(count=200):
    """第 0 檔最差、最後一檔最好。"""
    codes = [str(1000 + n) for n in range(count)]
    return codes, {c: 50.0 for c in codes}, {c: (n + 1) / count for n, c in enumerate(codes)}


def test_judge_flags_the_worst_fifth_and_loss_quarters():
    codes, closes, highs = market()
    revenues = [{c: 100.0 + n for n, c in enumerate(codes)}] + [{c: 300.0 for c in codes}] * 11
    yoy = [{c: float(n - 50) for n, c in enumerate(codes)}] * 3
    rows = caution.judge(closes, highs, revenues, yoy, {codes[0]: 5, codes[199]: 3, codes[100]: 2})
    assert rows[codes[0]][4] == caution.REVENUE | caution.PEAK | caution.LOSS | caution.HIGH
    assert rows[codes[199]][4] == caution.LOSS
    assert rows[codes[100]] == [50, 67, 2, 50, 0]
    marked = [c for c in codes if rows[c][4] & caution.HIGH]
    assert marked == codes[:len(marked)] and 38 <= len(marked) <= 41


def test_judge_skips_financials_and_missing_data():
    codes, closes, highs = market()
    rows = caution.judge(closes, highs, [{}] * 12, [{}] * 3, {}, skip={codes[0]})
    assert codes[0] not in rows
    assert rows[codes[1]][:3] == [None, None, None] and rows[codes[1]][4] == caution.HIGH


def test_cheap_stocks_do_not_set_the_bar():
    codes, closes, highs = market()
    for code in codes[:100]:
        closes[code] = 5.0
    rows = caution.judge(closes, highs, [{}] * 12, [{}] * 3, {})
    assert rows[codes[110]][4] == caution.HIGH       # 只跟 10 元以上的比


def test_count_losses_needs_eight_quarters():
    periods = quarterly_financials.periods_back(D.date(2026, 12, 24))
    eps = {1: -1.0, 2: -2.0, 3: -1.0, 4: 1.0}        # 累計；單季是 -1、-1、+1、+2
    reports = {(y, q): {"1111": eps[q]} for y, q in periods}
    assert caution.count_losses(reports) == {"1111": 4}
    reports.pop(periods[0])
    assert caution.count_losses(reports) == {}


def test_only_two_or_more_are_shown():
    one, two = [30, 80, 0, 40, caution.HIGH], [-20, 60, 4, 40, caution.REVENUE | caution.PEAK | caution.LOSS | caution.HIGH]
    assert caution.line(one) == caution.line(None) == "" and caution.detail(one) is None and caution.list_field(one) is None
    assert "營收變差、常虧損、離高點遠" in caution.line(two)
    text, picture, word, body = caution.detail(two)
    assert word == "中 4 項" and picture.count('class="on"') == 4 and "-20%" in body and "4 季" in body
    assert caution.reasons([3, 90, 0, 40, caution.REVENUE | caution.HIGH]) == ["營收成長慢", "離高點遠"]


def test_old_results_are_not_shown():
    saved = {"day": "20261201", "rows": {"1111": [1, 2, 3, 4, 15]}}
    assert caution.fresh_rows(saved, D.date(2026, 12, 10)) == saved["rows"]
    assert caution.fresh_rows(saved, D.date(2026, 12, 24)) == {} == caution.fresh_rows(None, D.date(2026, 12, 24))


def test_stock_page_and_compare_show_it():
    row = [-20, 60, 4, 40, 15]
    page = stock_page.render_answers("1111", None, None, None, [], warned=row)
    assert re.search(r'data-q="caution"><summary><span class="sp-t"><b>避雷</b>', page)
    assert 'data-q="caution"' not in stock_page.render_answers("1111", None, None, None, [])
    card = caution.compare_card([{"name": "甲", "caution": row}, {"name": "乙", "caution": [1, 90, 0, 90, 0]}, {"name": "某金", "caution": None}])
    assert "營收變差、常虧損、離高點遠" in card and "沒有" in card and "不適用" in card
    assert caution.compare_card([{"name": "0050"}]) == ""
