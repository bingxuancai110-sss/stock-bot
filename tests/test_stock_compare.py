"""個股概況的「跟別檔比」，和拿掉的頁面轉去哪裡。"""
import re
from datetime import date

import stock_compare as sc


def stock(close, support=None, moves=(1, -1)):
    """61 天日線，最後一天是 close；moves 是輪流的漲跌幅 %。"""
    closes = [close]
    for i in range(60):
        closes.append(closes[-1] / (1 + moves[i % len(moves)] / 100))
    closes.reverse()
    days = [f"2026-{10 + i // 28}-{i % 28 + 1:02d}" for i in range(61)]
    return {"close": close, "pct": 1.0, "closes": closes, "close_dates": days, "support": support}


def inst(lots):
    return [(date(2026, 12, 1 + i), 0, 0, 0, lots) for i in range(10)]


def quarters(*rates):
    periods = [(114, 3), (114, 4), (115, 1), (115, 2), (115, 3)][-len(rates):]
    return [(y, s, [100.0, rate, 0, 0, 1.0]) for (y, s), rate in zip(periods, rates)]


def three():
    months = [("2026-10", 1, 30.0, 25.0), ("2026-11", 1, 40.0, 26.0)]
    return [sc.item("2330", "台積電", stock(1000, 950), 20.0, months, inst(100), quarters(50, 52, 54, 55, 60), [("20261218", [70.0, 1, 1]), ("20261231", [71.5, 1, 1])]),
            sc.item("2317", "鴻海", stock(200, None, (3, -3)), 12.0, [("2026-11", 1, -5.0, 0)], inst(-100), quarters(6, 7), []),
            sc.item("2454", "聯發科", stock(1400, 1300), None, [], [], [], [])]


def test_codes_are_unique_and_at_most_four():
    norm = lambda text: text.upper()
    assert sc.parse_codes(["2330, 2317 2330", "abc、0050+00981a,2454"], norm) == ["2330", "2317", "0050", "00981A"]


def test_groups_prefer_a_useful_size_and_peers_are_the_busiest():
    sizes = {"a": 3, "b": 50, "c": 9, "d": 2, "e": 6}
    members = lambda key: {str(i): None for i in range(sizes[key])}
    picked = sc.pick_groups([(key, f"電子－{key}") for key in sizes], members)
    assert picked == [("e", "電子 e"), ("c", "電子 c"), ("a", "電子 a"), ("b", "電子 b")]
    rows = {"1": {"value": 5}, "2": {"value": 9}, "3": {"value": 7}, "me": {"value": 99}, "4": {"value": 0}}
    assert sc.busiest(["me", "1", "2", "3", "4", "x"], rows, "me", limit=2) == ["2", "3"]


def test_item_numbers():
    first, second, third = three()
    assert first["yoy"] == 40.0 and first["amount"] == 10.0 and first["gap"] == 5.0 and first["big"] == 1.5 and first["weeks"] == 1
    assert first["gross"] == 60 and first["gross_before"] == 50 and round(first["jump"], 2) == 1.0
    assert second["gap"] is None and second["big"] is None and second["gross_before"] is None and round(second["jump"], 2) == 3.0
    assert third["pe"] is None and third["gross"] is None and third["amount"] is None and third["inst"] == []


def test_standing_is_the_share_of_peers_beaten():
    pool = three()
    a, b, c = pool
    assert sc.standing(b, pool, "jump", False) == 0
    tied = [{"code": str(i), "jump": value} for i, value in enumerate((1, 1, 3))]
    assert sc.standing(tied[0], tied, "jump", False) == .75                                              # 一樣的算一半
    assert sc.standing(b, pool, "pe", False) == 1 and sc.standing(c, pool, "pe", False) is None
    assert sc.standing(a, pool, "big", True) is None                                                    # 沒有別檔可比


def test_verdict_says_sold_less_when_the_winner_is_negative():
    pool = three()
    assert sc.verdict(pool[0], pool[1], pool).startswith("台積電贏在") and "鴻海贏在比較便宜" in sc.verdict(pool[0], pool[1], pool)
    less = dict(pool[0], amount=-1.0, pe=None, yoy=None, gross=None, jump=None, month=None)
    more = dict(pool[1], amount=-9.0, pe=None, yoy=None, gross=None, jump=None, month=None)
    assert sc.verdict(less, more, [less, more]) == "台積電贏在法人賣得少。"


def test_card_has_eight_rows_each_with_a_chart():
    pool = three()
    page = sc.card(pool[0], pool[1], pool, [("g", "晶圓")], "g", [("2317", "鴻海"), ("2454", "聯發科")])
    assert re.findall(r"<span>([^<]+)<small>", page) == ["漲跌", "本益比", "營收成長", "毛利率", "法人買賣", "大戶持股", "離支撐", "平常一天跳"]
    assert page.count("data-vs-chart=") == page.count("<section") == 8 and page.count("<dialog") == page.count("</dialog>") == 1
    assert 'class="up">+10.0 億' in page and 'class="down">-2.0 億' in page and "聯發科沒有本益比" in page
    assert "nan" not in page and "None" not in page
    radar = sc.radar(pool[0], pool[1], pool)
    assert "大戶買" not in radar and radar.count("<circle") == 2 * radar.count("vr-name")


def test_missing_everything_still_renders():
    empty = [sc.item(code, code, {"close": 10.0}, None, [], [], [], []) for code in ("1101", "1102")]
    page = sc.card(empty[0], empty[1], empty, [], "", [("1102", "1102")])
    assert sc.radar(*empty, empty) == "" and page.count("目前沒有資料") >= 8 and "vs-say" not in page


def test_lines_share_periods_and_keep_a_single_point():
    svg = sc._lines([("Q3", 58.0)], [("Q1", 20.0), ("Q2", 25.0), ("Q3", 30.0)], 5, list, str)
    assert "58.0" in svg and svg.count("<circle") == 4
    late = sc._lines([("Q1", 1.0), ("Q2", 2.0)], [("Q2", 1.0), ("Q3", 2.0)], 5, list, str)
    first, second = (re.findall(r'cx="([\d.]+)"', part) for part in late.split("</g>")[:2])
    assert first[0] == second[1]                    # 先畫 b，b 的第一點和 a 的第二點都是 Q2


def test_quarters_before_a_gap_are_dropped():
    rows = [(113, 4, [100.0, 31.0, 0, 0, 1.0])] + quarters(54, 55, 60)
    assert [q[:2] for q in sc.item("1", "1", stock(10), None, [], [], rows)["quarters"]] == [(115, 1), (115, 2), (115, 3)]


def test_card_without_an_opponent_escapes_names_and_offers_a_search():
    page = sc.card(three()[0], None, three()[:1], [], "", [("1101", "<台泥>")])
    assert "<dialog" not in page and "&lt;台泥&gt;" in page and 'data-vs-with=""' in page and "data-vs-form data-no-inplace" in page   # 少了它，外框會把送出當成換頁


def test_removed_pages_redirect_and_keep_page_switch_args():
    from flask import Flask, redirect, request
    from urllib.parse import urlencode
    from tests.main_function_loader import functions_tree
    app = Flask(__name__)
    scope = {"app": app, "web_login_required": lambda f: (lambda: f("u")), "request": request, "redirect": redirect,
             "urlencode": urlencode, "normalize_code": lambda text: text.upper()}
    tree = functions_tree({"_moved_page", "web_compare", "web_watchlist_dashboard", "web_hot_rank"})
    for node in tree.body:
        node.decorator_list = []
    exec(compile(tree, "<moved>", "exec"), scope)
    for name, query, target in (
            ("web_compare", "?codes=2330&codes=2317&codes=2454&fragment=1", "/web/stock-analysis?code=2330&compare=2317%2C2454&fragment=1"),
            ("web_compare", "?codes=2330", "/web/stock-analysis?code=2330"), ("web_compare", "", "/web/stocks"),
            ("web_watchlist_dashboard", "?codes=2330&fragment=1", "/web/stocks?fragment=1"),
            ("web_hot_rank", "?tab=loss", "/web/workbench")):
        with app.test_request_context("/x" + query):
            assert scope[name]("u").location == target


def test_rows_say_which_side_is_which():
    """往下捲到數字時，能力圖上的股名已經不在畫面裡，列表自己要寫，而且會停在上面。"""
    blank = {**{m[0]: None for m in sc.METRICS}, "inst": [], "weeks": 0, "months": [], "quarters": []}
    html = sc.rows({**blank, "name": "台達電"}, {**blank, "name": "<華城>"})
    assert html.index("台達電") < html.index("&lt;華城&gt;") < html.index('data-vs-chart="0"')
    assert ".vs-top{position:sticky" in sc.CSS
