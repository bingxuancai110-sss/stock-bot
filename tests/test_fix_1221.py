"""12/21 數字與用語修正的守護測試：只測純函式與 shadow fund UI，不連網。"""
import math
from datetime import date, timedelta

from main_function_loader import functions_tree
from shadow_fund import FUNDS
from shadow_fund_ui import render_lab


def _ns(names, **extra):
    scope = {"math": math, "date": date, "timedelta": timedelta, **extra}
    exec(compile(functions_tree(set(names)), "main.py", "exec"), scope)
    return scope


def test_trading_days_since_skips_weekends():
    ns = _ns({"trading_days_since"}, is_twse_trading_day=lambda d: d.weekday() < 5,
             taiwan_today=lambda: date(2026, 12, 21))
    # 週四推薦 → 週五、週一各算一個交易日，週末不算
    assert ns["trading_days_since"](date(2026, 12, 17), date(2026, 12, 21)) == 2
    assert ns["trading_days_since"](date(2026, 12, 21), date(2026, 12, 21)) == 0


def test_chain_rows_keep_market_line_when_a_day_lacks_taiex():
    ns = _ns({"_portfolio_chain_rows"})
    rows = [
        {"date": date(2026, 12, 1), "port": 0.0, "taiex": 100, "segment": 0, "session": 0},
        {"date": date(2026, 12, 2), "port": 1.0, "taiex": None, "segment": 0, "session": 1},
        {"date": date(2026, 12, 3), "port": 2.0, "taiex": 110, "segment": 0, "session": 2},
    ]
    out = ns["_portfolio_chain_rows"](rows)
    assert out[1][2] is None and out[2][2] == 10.0


def test_chain_rows_join_verified_segments_into_one_return():
    ns = _ns({"_portfolio_chain_rows"})
    rows = [
        {"date": date(2026, 12, 1), "port": 0.0, "taiex": 100, "segment": 0, "session": 0},
        {"date": date(2026, 12, 2), "port": 10.0, "taiex": 100, "segment": 0, "session": 1},
        {"date": date(2026, 12, 3), "port": 0.0, "taiex": 100, "segment": 1, "session": 2},
        {"date": date(2026, 12, 4), "port": 10.0, "taiex": 100, "segment": 1, "session": 3},
    ]
    # 兩段各 +10% 要串成 +21%，不能只取最後一段的 +10%
    assert round(ns["_portfolio_chain_rows"](rows)[-1][1], 1) == 21.0


def _funds(cash_weight, cumulative=0.0):
    return {code: {"cumulative": cumulative, "cash_weight": cash_weight, "assets": 1_000_000} for code in FUNDS}


def test_shadow_fund_without_holdings_gets_no_rank():
    html = render_lab({"latest": _funds(1.0)})
    assert html.count("還沒買</strong>") == 5 and "+0.00%" not in html


def test_shadow_fund_batch_panel_hides_backend_wording():
    html = render_lab({"batch": {"day": "2026-12-16", "status": "waiting", "time": "19:15",
                                 "coverage": {"slot": "retry", "expected": 27, "comparable": 15}}})
    for word in ("門檻", "覆蓋", "排程", "warm", "cron"):
        assert word not in html


def test_market_return_is_the_real_index_move_even_across_portfolio_breaks():
    ns = _ns({"_portfolio_chain_rows"})
    rows = [
        {"date": date(2026, 12, 1), "port": 0.0, "taiex": 100, "segment": 0, "session": 0},
        {"date": date(2026, 12, 2), "port": 1.0, "taiex": 100, "segment": 0, "session": 1},
        # 組合在這裡斷開，當天大盤跌 10% 仍然要算進去
        {"date": date(2026, 12, 3), "port": 0.0, "taiex": 90, "segment": 1, "session": 2},
        {"date": date(2026, 12, 4), "port": 1.0, "taiex": 90, "segment": 1, "session": 3},
    ]
    assert ns["_portfolio_chain_rows"](rows)[-1][2] == -10.0


def test_snapshots_are_read_with_full_precision():
    # 6 位有效數字會把賣出日的成本差幾毛誤判成對不起來（2026-11-20 那天整天被跳過）
    source = functions_tree({"get_portfolio_snapshots"})
    import ast
    assert "total_cost::double precision" in ast.unparse(source)
