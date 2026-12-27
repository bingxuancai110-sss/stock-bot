"""12/28 第三次檢查修正的守護測試：不連網。"""
from datetime import date
from types import SimpleNamespace

import medals
import price_levels
import stock_page
import swing_list
import trade_journal
from main_function_loader import functions_tree
from shadow_fund_ui import render_leader

REVIEW = {"build_monthly_review_payload", "_month_review_bounds", "_position_change_journal_status",
          "enrich_position_change_logs", "_filter_position_change_logs", "_filter_voided_same_day_logs",
          "_same_day_voided_log_ids", "_position_change_date", "_portfolio_chain_rows"}


def _review(logs, positions, rows):
    import calendar
    from datetime import datetime
    scope = {"calendar": calendar, "date": date, "datetime": datetime, "REVIEW_CALC": 2,
             "portfolio_return_curve": lambda *a, **k: [], "_portfolio_raw_rows": lambda *a: rows}
    exec(compile(functions_tree(REVIEW), "main.py", "exec"), scope)
    snaps = [{"date": r["date"], "value": 100, "cost": 100, "taiex": r["taiex"]} for r in rows]
    return scope["build_monthly_review_payload"]("u", "2026-12", logs=logs, realized_trades=[], snapshots=snaps,
                                                 today=date(2026, 12, 24), current_positions=positions)


def test_month_review_splits_new_add_reduce_delete_and_starts_at_first_close():
    def log(n, code, delta, day):
        return {"id": n, "code": code, "action": "add" if delta > 0 else "reduce", "shares_delta": delta,
                "trade_price": 10.0, "trade_date": date(2026, 12, day)}
    logs = [log(1, "1", 5, 1), log(2, "1", 3, 2), log(3, "2", -4, 3), log(4, "2", -6, 4)]
    rows = [{"date": date(2026, 11, 27), "port": 0.0, "taiex": 100, "segment": 0, "session": 0},
            {"date": date(2026, 12, 1), "port": 10.0, "taiex": 110, "segment": 0, "session": 1},
            {"date": date(2026, 12, 24), "port": -1.0, "taiex": 99, "segment": 0, "session": 2}]
    out = _review(logs, [{"code": "1", "shares": 8}], rows)
    assert [(a["label"], a["count"], a["shares"]) for a in out["actions"]] == [
        ("新增", 1, 5), ("加碼", 1, 3), ("減碼", 1, 4), ("刪除", 1, 6)]
    assert round(out["portfolio_pct"], 2) == -10.0 and round(out["market_pct"], 2) == -10.0


def test_levels_are_prices_you_can_actually_order_at():
    assert price_levels.on_tick(7223.3, 6000) == 7225 and price_levels.on_tick(93.25) == 93.2
    # 進位後不能跑到現價的另一邊
    assert price_levels.on_tick(1001, 1000) == 1005 and price_levels.on_tick(999.9, 1000) == 999
    assert price_levels.text(19.5) == "19.50" and price_levels.text(7225) == "7,225" and price_levels.text(136.5) == "136.5"


def test_exright_record_hides_the_admin_note():
    note = "歷史除權補正（管理員核對券商股數）｜1→3 股｜倍率 2.982790"
    assert trade_journal.shown(note) == "除權配股，總成本不變" and trade_journal.is_system(note)
    assert trade_journal.shown("看好 / " + note) == "看好 / 除權配股，總成本不變"
    assert trade_journal.shown("看好") == "看好" and not trade_journal.is_system("看好") and not trade_journal.is_system(None)


def test_conference_row_writes_the_date_once():
    event = {"kind": "conference", "day": "2026-12-07", "time": "14:30", "title": "法說會 12/7 14:30", "detail": ""}
    out = stock_page._events_row("2330", [("法說會", event)], False)
    assert "12/7 法說會 14:30" in out and "法說會12/7" not in out


def test_paper_medal_shortfall_matches_the_positions_page():
    snaps = [{"date": date(2026, 12, 24), "value": 128372, "cost": 154310, "taiex": 1}]
    out = medals.evaluate(date(2026, 12, 24), snaps, [], [], [], [], str, unrealized=-26343)
    assert "126,343" in out["paper"]["left"]


def test_partial_first_month_says_when_it_started():
    book = {"curve": [("20261222", 100, 100), ("20261224", 101, 98)], "done": []}
    assert "12/22 起" in swing_list._month_card(book)
    assert "2026 年只算到 12/21" in swing_list._backtest(3)


def test_etf_lead_card_without_events_says_it_is_collecting():
    empty = render_leader({"metrics": {"00981A": {"samples": 0}}}, etf="00981A")
    assert "資料累積中" in empty and "樣本不足" not in empty
    assert "領先布局指數" in render_leader({"metrics": {"00981A": {"samples": 3, "score": 50}}}, etf="00981A")


def test_leaderboard_chart_marks_my_line_and_market_start():
    import html
    import json
    scope = {"html": html, "json": json, "date": date, "safe_html_text": html.escape,
             "leaderboard_verified_long_return": SimpleNamespace}
    exec(compile(functions_tree({"render_leaderboard_chart"}), "main.py", "exec"), scope)
    days = [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)]
    line = [(d, float(i)) for i, d in enumerate(days)]
    out = scope["render_leaderboard_chart"]({"me": {"nickname": "我自己", "curve": line}, "b": {"nickname": "別人", "curve": line}},
                                            line[1:], ["b", "me"], highlight_key="me", start_date=days[0])
    assert "你</b> 我自己" in out and "大盤（12/1 起）" in out
    assert out.index('data-series-key="b" d=') < out.index('data-series-key="me" d=')   # 自己最後畫，疊在最上面
