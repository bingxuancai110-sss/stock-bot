"""雷達「強勢排行」：線型門檻、名次、在榜天數、只補缺的收盤、畫面。"""
import datetime as dt
import re
from pathlib import Path

import pytest

import monthly_list
import strength_list as S
import swing_list

DAYS = [(dt.date(2026, 1, 1) + dt.timedelta(days=n)).strftime("%Y%m%d") for n in range(140)]


class Store(dict):
    def __init__(self, *args):
        super().__init__(*args)
        self.reads = []

    def load(self, key):
        self.reads.append(key)
        return self.get(key)


def drift(up, wobble=60):
    """每天固定漲一點，加上規律的上下震，單位萬分之一。"""
    return [up + (wobble if n % 2 else -wobble) for n in range(S.DAYS)]


def today(**rows):
    base = {"value": 500.0, "close": 100.0, "gain": 0.01}
    return {code[1:]: [{**base, **row}["gain"], {**base, **row}["close"], {**base, **row}["value"], f"股{code[1:]}", 100.0] for code, row in rows.items()}


def test_only_rising_lines_near_the_high_with_enough_trading_are_ranked():
    returns = {"1111": drift(30), "2222": drift(-30), "3333": drift(30)[:-10] + [-300] * 10, "4444": drift(30), "5555": drift(30),
               "6666": [None] * 30 + drift(30)[30:], "7777": [0] * S.DAYS}
    rows = S.rank(returns, today(c1111={}, c2222={}, c3333={}, c4444={"value": 99.0}, c5555={"close": 9.9}, c6666={}, c7777={}), {})
    assert [row["code"] for row in rows] == ["1111"]


def test_big_gains_and_limit_up_are_not_removed():
    returns = {"1111": drift(20), "2222": drift(20)[:-1] + [1000]}
    rows = S.rank(returns, today(c1111={}, c2222={"gain": 0.1}), {"1111": 0.5, "2222": 0.5})
    assert {row["code"] for row in rows} == {"1111", "2222"}


def test_same_gain_with_less_wobble_ranks_higher_and_revenue_counts_a_third():
    returns = {"1111": drift(20, 30), "2222": drift(20, 120)}
    rows = today(c1111={}, c2222={})
    assert [r["code"] for r in S.rank(returns, rows, {})] == ["1111", "2222"]
    # 漲勢名次差 1.0 對 0.5，佔三分之二；營收差到 1.0 以上才翻得過來
    first, second = S.rank(returns, rows, {"1111": 0.4, "2222": 0.9})
    assert (first["code"], first["score"]) == ("1111", round(1 * 2 / 3 + 0.4 / 3, 4)) and second["score"] == round(0.5 * 2 / 3 + 0.9 / 3, 4)
    assert [r["code"] for r in S.rank(returns, rows, {"1111": 0.0, "2222": 1.01})] == ["2222", "1111"]


def test_revenue_rank_prefers_growth_and_needs_a_full_year():
    months = [f"m{n}" for n in range(37)]
    table = {month: {"1111": 200.0 if n < 3 else 100.0, "2222": 100.0 if n else 60.0} for n, month in enumerate(months)}
    table["m0"]["3333"] = 5.0
    ranks = S.revenue_ranks(table, months)
    assert ranks["1111"] > ranks["2222"] and "3333" not in ranks


def test_revenue_waits_until_the_new_month_is_complete(monkeypatch):
    months = S._months_back("20270111", 37)
    old = {"month": "202611", "p": {"1111": 0.9}}
    state, store = {"rev": old}, Store({S.REV_KEY: {"own": months[1:], "m": {}}})
    S.fill_revenue(state, "20270111", store)
    assert state["rev"] is old
    store[S.REV_KEY] = {"own": months[:S.REV_PAGES], "m": {month: {"1111": 100.0} for month in months}}
    S.fill_revenue(state, "20270111", store)
    assert state["rev"]["month"] == months[0] and set(state["rev"]["p"]) == {"1111"}
    store.reads.clear()
    S.fill_revenue(state, "20270112", store)
    assert not store.reads          # 同一個月不再讀整張營收表


def rows(*codes):
    return [{"code": code, "name": f"股{code}", "place": n} for n, code in enumerate(codes, 1)]


def test_board_counts_days_moves_and_who_came_and_left():
    first = S.next_board(None, "20261224", rows("1", "2", "3"))
    assert first["in"] == [] and first["news"] == [] and [r["move"] for r in first["rows"]] == [None] * 3
    second = S.next_board(first, "20261228", rows("2", "1", "4"))
    assert [(r["code"], r["move"], r["days"]) for r in second["rows"]] == [("2", 1, 2), ("1", -1, 2), ("4", None, 1)]
    assert second["in"] == ["股4"] and second["out"] == ["股3"]
    assert second["news"][0]["day"] == "2026-12-28" and second["news"][0]["stocks"] == [{"code": "4", "name": "股4"}]
    assert S.board_date(second) == dt.date(2026, 12, 28)


def market(days):
    store = Store()
    for n, day in enumerate(days):
        store[swing_list.day_key(day)] = {"i": 100.0 + n, "r": {
            "1111": [(0.006 if n % 2 else 0.0), 100.0, 500.0, "甲", 99.0], "2222": [(0.009 if n % 2 else -0.004), 50.0, 300.0, "乙", 49.0]}}
    return store


def test_first_run_looks_back_and_later_runs_only_read_the_new_day():
    store = market(DAYS)
    state, board, note = S.update(None, None, DAYS[:119], store, lambda code: "半導體業")
    assert board is None and "119/120" in note
    late = market(DAYS)
    for day in DAYS[:110]:
        late[swing_list.day_key(day)]["r"]["2222"][0] = -0.02       # 還沒站上均線，之後才進榜
    for day in DAYS[110:120]:
        late[swing_list.day_key(day)]["r"]["2222"][0] = 0.09
    entered = S.update(None, None, DAYS[:120], late, lambda code: "")[1]
    assert [row["days"] < S.SEED for row in entered["rows"] if row["code"] == "2222"] in ([True], []) and entered["news"] == []
    state, board, _ = S.update(None, None, DAYS[:120], store, lambda code: "半導體業")
    assert board["day"] == DAYS[119] and {row["code"] for row in board["rows"]} == {"1111", "2222"}
    assert all(row["days"] == S.SEED and row["more"] for row in board["rows"])
    assert board["market"] == pytest.approx(219 / 199 - 1, abs=1e-4) and board["rows"][0]["industry"] == "半導體業"
    store.reads.clear()
    state, board, _ = S.update(state, board, DAYS[:121], store, lambda code: "半導體業")
    assert {key for key in store.reads if key.startswith("swing_list:day:")} == {swing_list.day_key(DAYS[120])}
    assert board["day"] == DAYS[120] and board["rows"][0]["days"] == S.SEED + 1
    assert state["days"] == DAYS[1:121] and all(len(v) == S.DAYS for v in state["r"].values()) and len(state["index"]) == S.DAYS


def test_rerun_on_the_same_day_keeps_days_and_moves():
    store = market(DAYS)
    state, board, _ = S.update(None, None, DAYS[:120], store, lambda code: "")
    state, board, _ = S.update(state, board, DAYS[:121], store, lambda code: "")
    _, again, _ = S.update(state, board, DAYS[:121], store, lambda code: "")
    assert again == board


def test_a_missing_day_stops_without_a_board():
    store = market(DAYS)
    del store[swing_list.day_key(DAYS[60])]
    assert S.update(None, None, DAYS[:120], store, lambda code: "")[1] is None


def test_page_shows_ranks_not_trades():
    store = market(DAYS)
    _, board, _ = S.update(None, None, DAYS[:120], store, lambda code: "半導體業")
    page = S.render(board, {"1111": "營收離高點太遠"})
    assert 'data-panel="雷達"' in page and page.count("<details class=\"sw-k\"") == 2 and page.count('data-live="') == 2
    assert "現在最強 2 檔" in page and "半導體" in page and "⚠ 營收離高點太遠" in page
    assert "不是買賣建議" in page and "停損" not in page
    empty = S.render({**board, "rows": []})
    assert "現在沒有夠強的" in empty and "sw-k\"" not in empty.split("</style>")[1]
    assert "正在整理" in S.render(None)


def test_names_are_escaped():
    store = market(DAYS)
    store[swing_list.day_key(DAYS[119])]["r"]["1111"][3] = "<b>壞"
    _, board, _ = S.update(None, None, DAYS[:120], store, lambda code: "")
    assert "<b>壞" not in S.render(board)


def test_radar_no_longer_scans_during_the_day():
    root = Path(__file__).parents[1]
    jobs = (root / "daily_jobs.py").read_text(encoding="utf-8")
    assert 'compute_screener_rows("radar")' not in jobs and "_queue_strength_list()" in jobs
    page = (root / "workbench_pages.py").read_text(encoding="utf-8")
    assert "'雷達':{url:'/web/api/workbench/strength'" in page and "漲不到 3%" not in page
    assert re.search(r"def build_line_screener_message.*?load_strength_board\(\)", (root / "line_messages.py").read_text(encoding="utf-8"), re.S)


def security_catalogue():
    """只有一個「資安」分類的小名冊，測試不跟著每次重抓的分類資料變動。"""
    from industry_map import Catalogue
    codes = ["3029", "6690", "7765", "6245", "6416", "2207"]
    return Catalogue({"version": "t", "stocks": [[code, code, "上市", "資訊服務"] for code in codes],
                      "memberships": [[code, "t_111111111111", "資安", "熱門題材", "來源", "", ""]
                                      for code in codes if code != "2207"]})


def test_concepts_skip_singles():
    catalogue = security_catalogue()
    names = {"3029": "零壹", "6690": "安碁資訊", "7765": "中華資安", "6245": "立端", "6416": "瑞祺電通", "2207": "和泰車"}
    board = {"rows": [{"code": code, "name": name} for code, name in names.items()], "history": [["d", list(names)]]}
    groups = S.concept_groups(board, catalogue)
    assert (groups[0]["name"], groups[0]["stocks"], groups[0]["new"], groups[0]["next"]) == ("資安", list(names.values())[:5], False, None)
    assert all(len(item["stocks"]) >= 2 and "和泰車" not in item["stocks"] for item in groups)


def test_new_group_needs_a_quiet_month_before_and_the_tag_expires():
    codes, quiet, busy = {"1", "2", "3", "4"}, ["1"], ["1", "2", "3"]
    days = lambda *lists: [["d", names] for names in lists]
    assert S._is_new(days(*[quiet] * 20, busy), codes)
    assert not S._is_new(days(*[["1", "2"]] * 20, busy), codes)          # 之前就有兩檔，不算新
    assert not S._is_new(days(*[quiet] * 19, busy), codes)               # 前面不到 20 天，不亂標
    assert not S._is_new(days(*[quiet] * 20, busy, quiet), codes)        # 今天已經散掉
    tags = [S._is_new(days(*[quiet] * 20, *[busy] * n)[-S.NEW_LOOK - S.NEW_DAYS:], codes) for n in range(1, 9)]
    assert tags[:5] == [True] * 5 and tags[-1] is False


def test_groups_offer_a_stock_still_low_and_never_repeat_one():
    low = lambda code, name, ago: {"code": code, "name": name, "close": 98.0, "today": 0.012, "ago": ago, "average": 100.72, "low": 0.08, "rev": 0.9}
    on = ("3029", "6690", "7765")
    board = {"rows": [{"code": code, "name": code, "industry": "資訊服務業"} for code in on], "history": [["d", []]] * 20 + [["d", list(on)]],
             "turning": [low("2330", "台積電", 0), low("6690", "已在榜", 0), low("6245", "立端", 2), low("6416", "瑞祺電通", None)]}
    groups = S.concept_groups(board, security_catalogue())
    assert groups[0]["name"] == "資安" and groups[0]["new"] and groups[0]["next"]["code"] == "6245"
    picked = [item["next"]["code"] for item in groups if item["next"]]
    assert len(picked) == len(set(picked)) and "6690" not in picked
    page = S._groups_html(board["rows"], groups[:1]) + S._low_card(groups[:1], [], {"6245": "營收離高點太遠"})
    assert "新族群" in page and "底部轉強" in page and "資安・跌破 101 算失敗" in page and "⚠ 營收離高點太遠" in page
    assert page.count('<details class="sw-k" data-live="6245"') == 1 and 'data-wbk="chart"' in page and "data-flow" in page and "data-live-price>98" in page
    assert 'data-st-pick="3029 6690 7765" data-name="資安"' in page and 'data-name="資訊服務"' in page       # 點產業就只看那幾檔
    assert "資安・站上 101 才算" in S._next_html(low("6416", "瑞祺電通", None), "資安")
    assert "現在沒有" in S._low_card([], [], {})


def test_turning_wants_low_stocks_that_just_crossed_the_month_line():
    fall = [-60] * 100
    returns = {"1111": fall + [0] * 17 + [150, 100, 50],        # 跌深後兩天前站回月線
               "2222": fall + [0] * 20,                         # 還貼在月線下
               "3333": drift(30),                               # 一路漲上來的，不算底部
               "4444": fall + [-60] * 20,                       # 還在跌，離月線太遠
               "5555": fall + [0] * 17 + [150, 100, 50]}
    returns["2222"][-1] = -100
    found = S.turning(returns, today(c1111={}, c2222={}, c3333={}, c4444={}, c5555={"value": 29.0}), {"1111": 0.2, "2222": 0.9})
    assert [(row["code"], row["ago"]) for row in found] == [("1111", 2), ("2222", None)]      # 站回的先，再看營收
    assert found[1]["average"] > 100 and found[0]["low"] > 0


def test_a_listed_turn_that_falls_back_under_the_month_line_is_called_a_failure():
    days, flat = DAYS[:120], [0] * 118
    item = {"code": "1111", "name": "甲", "listed": days[-2], "ago": 0, "failed": None}
    prices = today(c1111={"close": 95.0, "gain": -0.05})
    failed = S.follow([item], days, {"1111": flat + [100, -500]}, prices)
    assert (failed[0]["failed"], failed[0]["since"], failed[0]["close"]) == (days[-1], -0.05, 95.0)
    assert S.follow(failed, days, {"1111": flat + [100, -500]}, prices) == failed                    # 同一天重跑不變
    assert S.follow([item], days, {"1111": flat + [100, 50]}, prices)[0]["failed"] is None
    assert S.follow([{**item, "listed": days[-1]}], days, {"1111": flat + [100, -500]}, prices) == []   # 今天列的，今天不判
    back = S.follow(failed, DAYS[1:121], {"1111": flat[1:] + [100, -500, 900]}, prices)
    assert back[0]["failed"] == days[-1]                                                          # 失敗過就是失敗，不會改口
    keep = lambda n, field: S.follow([{**item, "listed": days[-1 - n] if field == "listed" else days[-9], "failed": days[-1 - n] if field == "failed" else None}],
                                     days, {"1111": flat + [100, 50]}, prices)
    assert keep(10, "listed") and not keep(11, "listed") and keep(4, "failed") and not keep(5, "failed")
    page = S._low_card([], failed, {})
    assert page.index("現在沒有") < page.index("最近失敗 1 檔") < page.index('data-code="1111"') and '<details class="st-fold st-old"><summary>' in page   # 失敗的不算備選，預設收合
    assert "轉強失敗" in page and "4/30 失敗・列入後" in page and "-5.0%" in page and 'data-wbk="chart"' in page
    assert "現在沒有" in S._low_card([], [item], {})


def test_failed_stock_is_not_offered_again_until_it_crosses_back():
    from industry_map import base_catalogue
    on = ("3029", "6690", "7765")
    low = lambda ago: {"code": "6245", "name": "立端", "close": 98.0, "today": 0.0, "ago": ago, "average": 100.0, "low": 0.08, "rev": 0.9}
    board = {"rows": [{"code": code, "name": code} for code in on], "history": [], "turns": [{"code": "6245", "failed": DAYS[0]}]}
    offered = lambda ago: [item["next"] for item in S.concept_groups({**board, "turning": [low(ago)]}, security_catalogue()) if item["next"]]
    assert offered(None) == [] and offered(0)


def test_update_follows_turns_day_by_day_and_reruns_the_same():
    store = market(DAYS)
    for n, day in enumerate(DAYS):
        rows = store[swing_list.day_key(day)]["r"]
        rows["3029"] = rows["1111"][:3] + ["零壹", 99.0]
        rows["6690"] = rows["1111"][:3] + ["安碁資訊", 99.0]
        rows["6245"] = [-0.006 if n < 100 else 0.03 if n == 116 else -0.04 if n == 119 else 0.0, 50.0, 300.0, "立端", 50.0]
    run = lambda state, board, until: S.update(state, board, DAYS[:until], store, lambda code: "", security_catalogue())[:2]
    state, board = run(None, None, 120)
    assert [(item["code"], item["listed"], item["failed"]) for item in board["turns"]] == [("6245", DAYS[116], DAYS[119])]
    assert run(state, board, 120)[1] == board
    state, board = run(state, {key: value for key, value in board.items() if not key.startswith("turns")}, 120)     # 舊名單沒有追蹤紀錄，也補得回來
    assert board["turns"][0]["failed"] == DAYS[119] and "轉強失敗" in S.render(board)
    _, later = run(state, board, 125)
    assert "6245" not in [item["code"] for item in later["turns"] if item["failed"] == DAYS[119]]
