"""手機上的持股事件通知：除權息與股數調整。"""
import ast
from datetime import date
from pathlib import Path

import pytest

import company_events as ce
import exright_auto
import split_auto
from main_function_loader import source as main_source

TODAY = date(2026, 12, 22)


def ev(kind, title, **extra):
    return {"id": title, "kind": kind, "code": "1111", "name": "測試", "day": "2026-12-23", "time": "14:30", "title": title, **extra}


def test_dividend_says_how_much_the_holder_gets():
    assert ce.push_text(ev("exdiv", "12/23 除息", cash=4.95238), 2000, TODAY) == ("測試 明天除息", "每股配 4.95 元，約領 9,905 元")
    assert ce.push_text(ev("exdiv", "12/28 除權", stock=0.1, day="2026-12-28"), 0, TODAY) == ("測試 12/28 除權", "每千股配 100 股")
    assert ce.push_text(ev("exdiv", "12/23 除權｜現金增資除權（無配息配股）"), 0, TODAY) == ("測試 明天除權", "公司現金增資，可以認購新股")


def test_share_adjustments_are_one_line():
    assert exright_auto.push_text({"code": "1111", "name": "測試", "stock": 0.05}, 1000, 1050) == ("測試 配股，股數已更新", "1,000 股變 1,050 股\n總成本不變")
    assert split_auto.push_text({"code": "1111", "name": "測試", "kind": "分割", "ratio": 4}, 1000, 4000) == ("測試 分割，股數已更新", "1,000 股變 4,000 股\n總成本不變")


def _main(*names, **env):
    tree = ast.parse(main_source())
    nodes = [n for n in tree.body if getattr(n, "name", None) in names
             or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in names)]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), env)
    return env


def test_only_holders_with_the_switch_on_are_notified():
    sent, off = [], set()
    env = _main("_push_holding_events", taiwan_today=lambda: TODAY,
                _holding_event_users=lambda codes: {"1111": {"holder": 1000}}, _web_push_subscriptions=lambda u: [1],
                is_user_quiet_hours=lambda u: False, _web_push_event_prefs=lambda u: {"evExdiv": u not in off},
                send_web_push=lambda u, t, b, url, tag=None: sent.append((u, t, b, url)) or 1)
    paid = ev("exdiv", "12/23 除息", cash=5)
    env["_push_holding_events"]([ev("material", "舊快照裡的公告")])
    env["_push_holding_events"]([paid])
    off.add("holder")
    env["_push_holding_events"]([paid])
    assert sent == [("holder", "測試 明天除息", "每股配 5 元，約領 5,000 元", "/web/stock-analysis?code=1111")]


def test_failed_read_is_not_mistaken_for_the_first_build():
    class Cur:
        def execute(self, *_a): pass
        def fetchone(self): return (1,)
        def close(self): pass
    conn = type("C", (), {"cursor": lambda self: Cur(), "rollback": lambda self: None})()
    env = _main("_company_event_store", _load_shared_data_snapshot=lambda *_a, **_k: None,
                get_db_connection=lambda: conn, release_db_connection=lambda _c: None)
    assert env["_company_event_store"]() == {}
    with pytest.raises(RuntimeError):
        env["_company_event_store"](strict=True)


def test_leaderboard_text():
    env = _main("_leaderboard_app_push")
    assert env["_leaderboard_app_push"]([("month", "2026-12", ""), ("season", "2026Q4", "")])["title"] == "12 月、第 4 季排行榜結算了"
