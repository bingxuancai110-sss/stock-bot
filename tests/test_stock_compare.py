"""個股概況的「跟別檔比」，和拿掉的頁面轉去哪裡。"""
import re
from datetime import date

import stock_compare as sc


def stock(close, support=None, pct=1.0):
    return {"close": close, "pct": pct, "closes": [close / 1.1] * 20 + [close], "support": support}


def two():
    inst = [(date(2026, 12, 1 + i), 0, 0, 0, 100) for i in range(10)]
    return [sc.item("2330", "台積電", stock(1000, 950), 20.0, [("2026-10", 1, 30.0, 25.0), ("2026-11", 1, 40.0, 26.0)], inst),
            sc.item("2317", "鴻海", stock(200), 12.0, [], [])]


def test_codes_are_unique_and_at_most_four():
    norm = lambda text: text.upper()
    assert sc.parse_codes(["2330, 2317 2330", "abc、0050+00981a,2454"], norm) == ["2330", "2317", "0050", "00981A"]


def test_item_numbers():
    first, second = two()
    assert round(first["month_pct"], 1) == 10.0 and first["yoy"] == 40.0
    assert first["lots"] == 1000 and first["amount"] == 10.0 and first["gap"] == 5.0
    assert second["amount"] is None and second["gap"] is None and second["yoy"] is None


def test_table_has_five_rows_and_marks_the_better_one():
    page = sc.table(two())
    assert re.findall(r'scope="row">([^<]+)<', page) == ["漲跌", "本益比", "營收成長", "法人買賣", "離支撐"]
    assert page.count("class=best") == 1          # 只有本益比兩檔都有資料，低的那檔
    assert re.search(r"class=best><b>12.0</b>", page)
    assert "11 月" in page and "950" in page


def test_ties_and_missing_values_are_not_marked():
    assert sc._best([1, None], max) is None and sc._best([2, 2], max) is None and sc._best([3, None, 2], min) == 2


def test_card_escapes_names_and_stops_at_four():
    page = sc.card(two()[:1], [("1101", "<台泥>")])
    assert "<table" not in page and "&lt;台泥&gt;" in page and 'data-vs-with=""' in page
    full = sc.card(two() * 2, [("1101", "台泥")])
    assert "data-vs-add" not in full and "data-vs-form" not in full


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
