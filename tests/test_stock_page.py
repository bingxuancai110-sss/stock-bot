"""個股頁（六個問題點開展開）與個股清單（表格）。"""
from types import SimpleNamespace
import datetime as dt
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import stock_page as sp  # noqa: E402
import wb_flow  # noqa: E402
import wb_kline  # noqa: E402
import wb_value  # noqa: E402
from main_function_loader import source as main_source

LAST = dt.date(2026, 12, 21)
DAYS = [LAST - dt.timedelta(days=79 - i) for i in range(80)]
CLOSES = [100.0 + i for i in range(80)]
REV = [("11509", 110000.0, 10.0, 8.0), ("11510", 120000.0, 20.0, 9.0), ("11511", 130000.0, 30.0, 10.0)]
QUARTERS = [(114 + i // 4, i % 4 + 1, [1000.0, 300.0, 200.0, 100.0, 1.0 + i]) for i in range(7)]
MARKET = {"1111": {"pe": 10.0, "pb": 2.0, "yield": 3.0}, **{f"20{i:02d}": {"pe": 20.0, "pb": 2.0, "yield": 3.0} for i in range(6)}}
INST = [(day.isoformat(), 100, 0, 0, 100) for day in DAYS[-30:]]


def _value(rev=REV, quarters=QUARTERS):
    return wb_value.build("1111", list(zip(DAYS, CLOSES)), MARKET, LAST, {c: "27" for c in MARKET}, "通信網路業", rev, quarters)


def _chips(inst=INST):
    return wb_flow.build_chips(inst, [(d, c, 1_000_000) for d, c in zip(DAYS, CLOSES)], [], [], [], 1e8)


def _kline():
    stock = {"close_dates": [d.isoformat() for d in DAYS], "opens": CLOSES, "highs": [c + 1 for c in CLOSES], "lows": [c - 1 for c in CLOSES],
             "closes": CLOSES, "volumes": [1_000_000] * 80}
    return wb_kline.build_payload(stock, [(r[0], r[4]) for r in INST], "stock")


def _questions(page):
    return re.findall(r'data-q="(\w+)"', page)


def test_all_questions_in_order_and_closed():
    page = sp.render_answers("1111", _value(), _chips(), _kline())
    assert _questions(page) == ["trend", "chips", "cost", "revenue", "profit", "value", "news"]
    assert "<details open" not in page and "公告" not in page
    assert _value()["verdict"] in page
    assert page.count("<div") == page.count("</div>") and page.count("<section") == page.count("</section>") == 1


def test_questions_without_data_are_left_out():
    # ETF 沒有估值、營收、獲利
    page = sp.render_answers("0050", None, _chips(), _kline())
    assert _questions(page) == ["trend", "chips", "cost", "news"]
    assert _questions(sp.render_answers("1111", _value(rev=[], quarters=[]), None, None)) == ["cost", "value", "news"]


def test_news_links_are_safe():
    news = sp.render_news([("<script>x</script>", "來源", "https://a.tw/1"), ("壞連結", "來源", "javascript:alert(1)")])
    assert 'href="https://a.tw/1"' in news and "javascript:" not in news and "壞連結" in news and "<script>" not in news
    assert "沒有相關新聞" in sp.render_news([])


def test_head_shows_holding_only_when_owned():
    owned = sp.head("台積電", "2330", "半導體業", 2125.0, 1.67, "12/18 收盤", (2000, 18.4))
    assert "持有 2,000 股" in owned and "+18.4%" in owned and "▲1.67%" in owned and "半導體業 · <span data-live-cap>12/18 收盤</span>" in owned
    assert "持有" not in sp.head("台積電", "2330", "半導體業", 2125.0, -1.0, "")


def test_score_parts_merge_five_factors_into_four():
    factors = [{"name": n, "value": v} for n, v in
               (("產業動能", 20), ("營收成長", 15), ("估值", 10), ("法人連續性", 8), ("籌碼／技術", 7))]
    assert sp.score_parts(factors) == [("動能", 20), ("營收", 15), ("估值", 10), ("籌碼", 15)]
    assert sp.score_parts([{"name": "溢價", "value": 9}]) == [("溢價", 9.0)]
    assert sp.score_line(None, factors) == ""


@pytest.mark.parametrize("totals,word", [([100] * 30, "買進"), ([-100] * 30, "賣出"), ([100, -99] * 15, "拉鋸")])
def test_list_and_page_use_the_same_word_for_institutions(totals, word):
    chips = _chips([(d.isoformat(), v, 0, 0, v) for d, v in zip(DAYS[-30:], totals)])
    assert sp.price_marks(None, chips)["f"][0] == word
    assert word in sp.render_answers("1111", None, chips, None, None)


def test_list_rows_and_missing_marks():
    revenue, profit = sp.trend_marks(REV, QUARTERS)
    data = _value()
    assert revenue == wb_value.TREND.get(data["revenue"]["state"], wb_value.NONE)
    assert profit == wb_value.TREND.get(data["profit"]["state"], wb_value.NONE)
    assert sp.trend_marks([], []) == (wb_value.NONE, wb_value.NONE)
    row = sp.list_row("1111", "測試", 88.0, None, revenue, profit)
    page = sp.render_list([("持股", "mine", [row], ""), ("自選", "watch", [], "還沒有自選股")], "<x>", "找不到")
    assert "持股 1" in page and "自選 0" in page and "還沒有自選股" in page and "&lt;x&gt;" in page and "88.00" in page


def test_main_wires_the_page_and_drops_the_old_endpoints():
    source = main_source()
    for route in ("/web/api/stock-page", "/web/api/stock-news", "/web/api/stocks/marks"):
        assert source.count(f'@app.get("{route}")') == 1
    for gone in ("/web/api/stock-fund", "/web/api/stock-industry", "/web/api/company-events"):
        assert gone not in source


def test_holding_marks_wait_until_ready_and_skip_etf():
    waiting = sp.holding_marks("1111", False)
    assert 'data-marks="1111"' in waiting and re.findall(r'data-mark="(\w)"', waiting) == ["v", "r", "p", "f"]
    marks = sp.price_marks(_value(), _chips())
    ready = sp.holding_marks("1111", False, marks)
    assert "data-mark=" not in ready and all(word in ready for word, _tone in marks.values())
    assert (tuple(marks["r"]), tuple(marks["p"])) == sp.trend_marks(REV, QUARTERS)
    assert "data-marks" not in sp.holding_marks("0050", True)


def test_positions_page_shows_allocation_above_holdings():
    source = main_source()
    body = source[source.index('<link rel="stylesheet" href="/static/portfolio-v2.css'):]
    assert body.index("{totals}") < body.index("{allocation_html}") < body.index('<section class="p2-holdings"') < body.index("{stock_page.MARKS_SCRIPT")


def test_risk_line_adds_what_the_verdict_leaves_out():
    kline = {"gap20": 28.4, "trend": ("偏強", "up"), "readings": [{"chart": "ATR", "tone": "warn", "value": "6.9%"}]}
    assert sp.risk_text(kline, None) == "比月線高 28%，短線漲太急；平均一天震盪 6.9%"
    assert sp.risk_text({"gap20": 3.0, "trend": ("偏強", "up"), "readings": []}, None) == ""
    selling = _chips([(day.isoformat(), -400, 0, 0, -400) for day in DAYS[-30:]])
    assert "法人 10 天賣了 4,000 張" in sp.risk_text(kline, selling)


def test_short_titles_and_trimmed_valuation():
    page = sp.render_answers("1111", _value(), _chips(), _kline())
    assert [title for title in sp.TITLES.values() if f"<b>{title}</b>" in page] == [title for key, title in sp.TITLES.items() if key not in ("etf", "caution")]
    assert "本益成長比" not in page and "本益比" in page
    # 工作台內頁維持原本的問句
    assert "現在貴不貴？" in sp.value_rows(_value())


def test_watch_button_states():
    assert sp.watch_button("1111", None, "x") == "" and "加入自選" in sp.watch_button("1111", False, "x")
    assert 'aria-pressed="true"' in sp.watch_button("1111", True, "x")


def _route(name, scope):
    """只取 main.py 裡的一個函式來跑，不載入整個主程式。"""
    source = main_source()
    body = source[source.index(f"def {name}("):]
    exec(body[:re.search(r"\n\n\n", body).start()], scope)
    return scope[name]


def test_watch_route_needs_csrf_and_saves_or_removes():
    calls, scope = [], {
        "normalize_code": str, "_STOCK_CODE": re.compile(r"\d{4}"), "jsonify": lambda **data: data,
        "add_watchlist_db": lambda uid, code: calls.append(("add", code)) or True,
        "remove_watchlist_db": lambda uid, code: calls.append(("remove", code)) or True}
    route = _route("web_stock_watch", scope)
    for allowed in (False, True):
        scope["valid_web_csrf"] = lambda uid: allowed
        for save in ("1", "0"):
            scope["request"] = SimpleNamespace(form={"code": "1111", "save": save})
            assert route("u")[1] == (200 if allowed else 403)
    assert calls == [("add", "1111"), ("remove", "1111")]


def test_list_price_shows_which_day_until_todays_price_arrives():
    mark = ("成長", "up")
    old = sp.list_row("1111", "測試", 88.0, 1.0, mark, mark, dated="12/22")
    assert "<u data-live-old hidden>12/22</u>" in old and 'data-live="1111"' in old
    assert old.index("</small>") < old.index("<u ")      # 日期在漲跌停色塊外面，不會撐寬蓋到右邊
    assert "<u" not in sp.list_row("1111", "測試", 88.0, 1.0, mark, mark)
    cell = sp.quote_cell("2308", 993.0, -6.32)
    assert "993.00" in cell["html"] and "6.32%" in cell["html"] and cell["lim"] == ""
    page = sp.render_list([("持股", "mine", [old], "")], cap="12/22 收盤")
    assert "data-live-cap>12/22 收盤<" in page and "window.sbLive" in page


def test_head_price_can_be_replaced_by_the_live_quote():
    head = sp.head("光寶科", "2301", "電腦及週邊設備業", 229.0, 6.26, "12/29 盤中")
    for hook in ('data-live="2301"', "data-live-box", "data-live-price", 'data-live-pct="mark"', "<span data-live-cap>12/29 盤中</span>"):
        assert hook in head
    assert "sbLive(document.getElementById(\"sp-detail\"))" in sp.page("2301", 1, head, "")


def test_inst_days_shows_the_latest_day_first_and_sums_the_rest():
    rows = [(f"2026-12-{day}", day, -1, 0, day - 1) for day in range(11, 23)]
    page = sp.inst_days("1111", rows)
    assert page.count("checked") == 1 + sp.INST_DAYS_CSS.count("checked")
    panels = page.split('<div class="idv-p">')[1:]
    assert "12/22 當天" in panels[0] and "+22" in panels[0] and "+21" in panels[0]
    assert "12/20 到 12/22，3 天合計" in panels[1] and "+63" in panels[1] and "-3" in panels[1]
    assert page.index("<span>12/22</span>") < page.index("<span>12/13</span>") and "<span>12/12</span>" not in page
    assert "還沒有" in sp.inst_days("1111", [])


def test_stock_page_says_today_first():
    page = sp.render_answers("1111", None, _chips(), None)
    assert "12/21 買</em>" in page and "10 天共買進 1,000 張" in page and page.count('class="idv"') == 1


def test_long_tag_lists_fold_into_one_line():
    themes = [(f"t{i}", f"題材{i}") for i in range(5)]
    html = sp.class_rows("2330", [("a", "CPO－封裝"), ("b", "晶圓製造")], themes)
    assert "<details" in html and "全部 7 個" in html and "<span>晶圓製造・題材0</span>" in html
    assert html.count("<a ") == 7 and "<details open" not in html
    assert "<details" not in sp.class_rows("1111", [("b", "晶圓製造")], themes[:1]) and sp.class_rows("1111", [], []) == ""


def test_chips_row_says_which_days_each_word_covers():
    # 十天合計買，但最近一天賣：兩邊都要標明是哪一段，顏色跟著右邊那一天
    page = sp._chips_row(_chips([(d.isoformat(), v, 0, 0, v) for d, v in zip(DAYS[-30:], [500] * 29 + [-300])]), [], "1111")
    assert "10 天共買進 4,200 張" in page and '<em class="wbv-down">12/21 賣</em>' in page


def test_cost_row_shows_the_same_levels_as_the_chart():
    assert sp._cost_line({"levels": {"support": 1965.0, "resistance": 2420.0}}) == "支撐 1,965・壓力 2,420"
    assert sp._cost_line({"levels": {"support": 1965.0, "resistance": None}}) == "支撐 1,965"
    assert "買在哪" in sp._cost_line(None)


def test_switch_sheet_lists_my_stocks_safely():
    html = sp.switch_list([("我的持股", [("2317", "<b>鴻海")]), ("自選股", [])])
    assert "code=2317" in html and "&lt;b&gt;鴻海" in html and "自選股" not in html
    assert "還沒有其他持股" in sp.switch_list([("我的持股", [])])
    page = sp.page("2330", 1, "", "")
    assert "data-sp-switch" in page and page.count('class="sk-search"') == 1
