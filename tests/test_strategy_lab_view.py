"""策略研究頁的畫面資料：名單、走勢、每月營收，以及存快照的時機。"""
import ast
from pathlib import Path

import strategy_lab_view as slv

SOURCE = Path(__file__).resolve().parents[1].joinpath("main.py").read_text(encoding="utf-8")


def payload():
    return {"built_at": "2026-12-24T07:00:00+00:00", "strategy_data": {
        "四因子複合": [{"code": "2330", "name": "台積電", "industry": "半導體業", "roe": 30.5,
                    "factor_pass": {"公司獲利能力": True, "股價趨勢": True, "營收成長": True},
                    "detail_metrics": [["60D報酬", "+12.5%"], ["波動率", "2.10%"], ["全體波動中位數", "3.53%"],
                                       ["累計營收YoY", "+25.0%"]]}],
        "價格動能": [{"code": "2330", "metric": 12.5, "metric_label": "60日報酬率"},
                 {"code": "4174", "metric": 446.0, "metric_label": "120日報酬率"}],
        "低波動": [{"code": "2633", "metric": 0.9}],
        "價值": [{"code": "1312", "pe": None, "pb": 0.45, "yield": None, "detail_metrics": [["本益比 PE", "待確認"]]}],
        "籌碼": [{"code": "9999"}],
    }}


def test_only_the_six_lists_are_shown_without_duplicates():
    assert slv.listed_codes(payload()) == ["2330", "4174", "2633", "1312"]
    assert slv.listed_codes({}) == [] and slv.listed_codes(None) == []


def test_facts_keep_missing_numbers_missing_and_name_the_window():
    view = slv.build_view(payload(), names={"4174": "浩鼎"})
    tsmc, value = view["stocks"]["2330"], view["stocks"]["1312"]
    assert (tsmc["roe"], tsmc["ret"], tsmc["win"], tsmc["vol"], tsmc["rev"]) == (30.5, 12.5, "三個月", 2.1, 25.0)
    assert view["stocks"]["4174"]["name"] == "浩鼎" and view["stocks"]["4174"]["win"] == "半年"
    assert view["passed"]["2330"] == [True, True, False, True] and view["median"] == 3.53
    assert value["pb"] == 0.45 and "pe" not in value and "dy" not in value and "px" not in value


def test_line_keeps_the_latest_close_and_daily_moves_only_for_steady_list():
    closes = [100 + i for i in range(130)]
    stocks = slv.build_view(payload(), closes={"2330": closes, "2633": closes, "4174": closes[:10]})["stocks"]
    assert len(stocks["2330"]["px"]) == 61 and stocks["2330"]["px"][0] == 109 and stocks["2330"]["px"][-1] == 229
    assert "day" not in stocks["2330"] and len(stocks["2633"]["day"]) == 60
    assert "px" not in stocks["4174"], "太短的走勢不畫"


def test_last_year_revenue_is_derived_only_when_the_growth_rate_allows():
    rows = [("11509", None, 5), ("11510", 200000, 100.0), ("11511", 100000, None), ("11512", 100000, -100.0)]
    months = slv.build_view(payload(), revenue={"2330": rows})["stocks"]["2330"]["rv"]
    assert months == [["11510", 2.0, 1.0, 100.0], ["11511", 1.0, None, None], ["11512", 1.0, None, -100.0]]


def load(quotes):
    """只取出 main.py 裡的那個函式，外部資料換成假的。"""
    node = next(n for n in ast.parse(SOURCE).body if isinstance(n, ast.FunctionDef) and n.name == "_strategy_lab_view")

    class Cursor:
        def execute(self, sql, params): self.params = params
        def fetchall(self): return [("2330", "11511", 100000, 25.0)]
        def close(self): pass

    class Conn:
        def cursor(self): return Cursor()
        def rollback(self): pass

    def fetch(codes, **options):
        if quotes is None:
            raise OSError("offline")
        return {code: {"closes": quotes} for code in codes}

    scope = {"strategy_lab_view": slv, "_fetch_yahoo_spark_bulk": fetch, "get_market_map": dict,
             "get_db_connection": Conn, "release_db_connection": lambda conn: None, "get_name_map": dict}
    exec(compile(ast.Module([node], []), "main.py", "exec"), scope)
    return scope["_strategy_lab_view"]


def test_view_is_stored_only_after_prices_were_read():
    offline = payload()
    view = load(None)(offline)
    assert view["lists"]["低波動"] == ["2633"] and view["stocks"]["2330"]["rv"]
    assert "view" not in offline, "沒有走勢的畫面不能被存起來一整天"
    ready = payload()
    build = load([100 + i for i in range(130)])
    assert build(ready) is ready["view"] and build(ready) is ready["view"]


def test_page_uses_the_module_and_offers_no_buy_wording():
    script = Path(__file__).resolve().parents[1].joinpath("static/strategy-lab.js").read_text(encoding="utf-8")
    assert '/static/strategy-lab.js?v=' in SOURCE and "StockBotStrategyLab.mount(" in SOURCE
    assert all(key in script for key in slv.KEYS)
    assert "不是買進訊號" in script
