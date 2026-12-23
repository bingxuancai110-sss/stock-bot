"""持股體檢：敏感度、同步程度、分割換算、上市不久與沒有股價的處理。"""
from datetime import date, timedelta
import math

import pytest

import risk_check as rc

DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(121)]


def path(moves, start=100.0):
    out = [start]
    for move in moves:
        out.append(out[-1] * (1 + move))
    return list(zip(DAYS, out))


WAVE = [math.sin(i * 1.7) / 50 for i in range(120)]
OTHER = [math.cos(i * 2.9 + 1) / 60 for i in range(120)]
MARKET = path(WAVE, 20000)


def item(code, shares=1):
    return {"code": code, "name": "股" + code, "group": "測試", "shares": shares}


def test_beta_sync_and_order_follow_the_prices():
    closes = {"1": path([2 * m for m in WAVE]), "2": path(WAVE), "3": path([-m for m in WAVE])}
    data = rc.analyze([item("1"), item("2", 10), item("3", 3)], closes, MARKET)
    assert data["code"] == ["2", "3", "1"]
    assert data["b"] == pytest.approx([1, -1, 2], abs=0.001)
    assert data["c"][0] == [100, -100, 100]
    assert data["hist"][-1] == data["m"][-1] == 1
    assert len(data["hist"]) == len(data["d"]) == 121 and len(data["r"][0]) == 120


def test_split_is_not_a_crash():
    rows = path(OTHER)
    split = [(d, c if i < 60 else c / 4) for i, (d, c) in enumerate(rows)]
    fixed = rc.smooth_splits(split)
    assert fixed[-1] == split[-1]
    returns = [b / a - 1 for (_, a), (_, b) in zip(fixed, fixed[1:])]
    assert max(map(abs, returns)) < 0.05
    assert rc.smooth_splits(rows) == rows


def test_new_listing_keeps_its_loss_but_not_the_year():
    closes = {"1": path(WAVE), "2": path(OTHER)[-60:], "3": path(OTHER)[-10:]}
    data = rc.analyze([item(c) for c in closes], closes, MARKET)
    at = {code: i for i, code in enumerate(data["code"])}
    assert data["r"][at["1"]] and data["r"][at["2"]] is None and data["sd"][at["3"]] is None
    assert data["short"] == ["股" + data["code"][i] for i in range(3) if data["code"][i] != "1"]
    assert data["guess"] == ["股3"] and data["b"][at["3"]] == 1
    assert data["hist"][0] == pytest.approx(data["m"][0], abs=1e-4)


def test_missing_prices_are_named_and_all_missing_is_none():
    data = rc.analyze([item("1"), item("9")], {"1": path(WAVE)}, MARKET)
    assert data["skipped"] == ["股9"] and data["code"] == ["1"]
    assert rc.analyze([item("9")], {}, MARKET) is None
    assert rc.analyze([item("1")], {"1": path(WAVE)}, []) is None


def test_untraded_day_keeps_the_last_price():
    rows = path(WAVE)
    data = rc.analyze([item("1")], {"1": rows[:50] + rows[51:]}, MARKET)
    assert data["r"][0][49] == 0.0


def test_holdings_run_past_a_late_market():
    data = rc.analyze([item("1")], {"1": path([2 * m for m in WAVE])}, MARKET[:-2])
    assert data["late"] == 2 and data["d"][-1] == DAYS[-1].isoformat()
    assert data["b"] == [2.0] and data["m"][-3:] == [1, 1, 1] and data["hist"][-1] == 1


def test_etf_groups():
    assert [rc.etf_group(c) for c in ("2330", "0050", "00981A", "00679B", "00631L")] == [
        None, "ETF", "主動式 ETF", "債券 ETF", "槓桿 ETF"]


def test_store_refetches_only_what_is_missing_and_keeps_old_on_failure():
    store, asked = rc.CloseStore(limit=2), []

    def fetch(codes):
        asked.append(list(codes))
        return {c: [(DAYS[0], 1.0)] for c in codes}

    assert store.get(["1"], fetch, "a", 60) == {"1": [(DAYS[0], 1.0)]}
    store.get(["1", "2"], fetch, "a", 60)
    assert asked == [["1"], ["2"]]
    assert store.get(["1"], lambda codes: {}, "b", 60) == {"1": [(DAYS[0], 1.0)]}
    store.get(["3"], fetch, "a", 60)
    assert len(store._saved) == 2
