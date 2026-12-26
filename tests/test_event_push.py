"""手機上的持股事件通知：只推要做決定的事，一則一行看完。"""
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


@pytest.mark.parametrize("title", [
    "公告本公司受邀參加統一證券舉辦之線上法人說明會", "代子公司百威登控股有限公司公告減資退還股款事宜",
    "富邦金控代富邦期貨公告現金增資認股基準日", "公告本公司董事會決議註銷限制員工權利新股之減資基準日",
    "公告本公司副總經理退休", "公告處分有價證券", "公告更正115年度現金增資公開說明書",
    "國內第三次無擔保轉換公司債轉換普通股\n之增資基準日",
])
def test_routine_notices_stay_out_of_the_phone(title):
    assert ce.push_text(ev("material", title)) is None


def test_notices_worth_a_decision_say_what_happened_in_one_line():
    chairman = ev("material", "公告本公司董事長異動", detail="2.人員別（請輸入董事長或總經理）:董事長\n3.舊任者姓名:王大明\n5.新任者姓名:不適用")
    assert ce.push_text(chairman) == ("測試 董事長換人", "王大明 卸任，接任者還沒公布")
    spend = ev("material", "公告本公司董事會通過新增資本支出預算案", detail="3.預計投資金額:約新台幣146.5億元。")
    assert ce.push_text(spend) == ("測試 要擴大投資", "預計投入 146.5億元")
    swap = ev("material", "本公司董事會決議通過與甲公司進行股份交換案")
    assert ce.push_text(swap) == ("測試 有併購或換股", "與甲公司進行股份交換案")


def test_buyback_only_when_decided_not_progress_reports():
    detail = "6.預定買回之數量(股):6,000,000\n7.買回區間價格(元):222.60~416.90，公司股價低於區間價格下限，將繼續買回"
    assert ce.push_text(ev("buyback", "公告本公司董事會決議買回庫藏股", detail=detail)) == ("測試 要買回庫藏股", "最多 6,000 張\n222.6 到 416.9 元")
    assert ce.push_text(ev("buyback", "公告本公司庫藏股買回達一定標準申報", detail=detail)) is None


def test_insiders_only_when_they_sell_on_the_market():
    span = "轉讓期間 2026-12-24 ～ 2027-01-23"
    assert ce.push_text(ev("insider", "董事本人某某 申報一般交易(每日得轉讓股數限制) 100 張", shares=100000, detail=span)) == (
        "測試 董事要賣 100 張", "12/24 到 1/23 之間賣出")
    for method in ("贈與", "信託", "洽特定人"):
        assert ce.push_text(ev("insider", f"董事本人某某 申報{method} 100 張", shares=100000, detail=span)) is None


def test_dividend_says_how_much_the_holder_gets():
    assert ce.push_text(ev("exdiv", "12/23 除息", cash=4.95238), 2000, TODAY) == ("測試 明天除息", "每股配 4.95 元，約領 9,905 元")
    assert ce.push_text(ev("exdiv", "12/28 除權", stock=0.1, day="2026-12-28"), 0, TODAY) == ("測試 12/28 除權", "每千股配 100 股")
    assert ce.push_text(ev("exdiv", "12/23 除權｜現金增資除權（無配息配股）"), 0, TODAY) == ("測試 明天除權", "公司現金增資，可以認購新股")


def test_conference_is_reminded_once_the_evening_before():
    store = {"events": {"a": ev("conference", "法說會 12/23"), "b": ev("conference", "法說會 12/30", day="2026-12-30")}}
    due = ce.conferences_due(store, TODAY)
    assert [ce.push_text(e, today=TODAY) for e in due] == [("測試 明天開法說會", "14:30 開始")]
    assert ce.conferences_due(store, TODAY) == []
    monday = {"events": {"a": ev("conference", "法說會", day="2026-12-28")}}
    assert len(ce.conferences_due(monday, date(2026, 12, 25))) == 1  # 週五晚上提醒週一的


def test_one_dead_source_does_not_lose_the_others():
    class Http:
        def get(self, url, **_kw):
            if "twse" in url:
                raise ConnectionError
            rows = [{"公司代號": "1111", "公司名稱": "測試", "主旨": "公告減資", "發言日期": "1151221", "發言時間": "150000"}] if "t187ap04" in url else []
            return type("R", (), {"raise_for_status": lambda self: None, "json": lambda self: rows})()
    assert [e["title"] for e in ce.fetch_daily(Http())] == ["公告減資"]

    class Dead:
        def get(self, *_a, **_kw):
            raise ConnectionError
    with pytest.raises(ConnectionError):
        ce.fetch_daily(Dead())


def test_share_adjustments_are_one_line():
    assert exright_auto.push_text({"code": "1111", "name": "測試", "stock": 0.05}, 1000, 1050) == ("測試 配股，股數已更新", "1,000 股變 1,050 股\n總成本不變")
    assert split_auto.push_text({"code": "1111", "name": "測試", "kind": "分割", "ratio": 4}, 1000, 4000) == ("測試 分割，股數已更新", "1,000 股變 4,000 股\n總成本不變")


def _main(*names, **env):
    tree = ast.parse(main_source())
    nodes = [n for n in tree.body if getattr(n, "name", None) in names
             or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in names)]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), env)
    return env


def test_only_holders_are_notified_and_several_events_become_one():
    sent = []
    env = _main("_push_holding_events", "_EV_KIND_PREF", taiwan_today=lambda: TODAY,
                _holding_event_users=lambda codes: {"1111": {"holder": 1000}}, _web_push_subscriptions=lambda u: [1],
                is_user_quiet_hours=lambda u: False, _web_push_event_prefs=lambda u: {"evInsider": False},
                send_web_push=lambda u, t, b, url, tag=None: sent.append((u, t, b, url)) or 1)
    cut, paid = ev("material", "公告本公司減資案"), ev("exdiv", "12/23 除息", cash=5)
    env["_push_holding_events"]([cut, dict(cut, code="2222")])
    env["_push_holding_events"]([cut, paid])
    assert sent == [("holder", "測試 要減資", "點開看公告內容", "/web/stock-analysis?code=1111"),
                    ("holder", "測試 有 2 則消息", "測試 要減資\n測試 明天除息，約領 5,000 元", "/web/notifications?kind=holding_events")]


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


def test_leaderboard_and_morning_texts():
    env = _main("_leaderboard_app_push")
    assert env["_leaderboard_app_push"]([("month", "2026-12", ""), ("season", "2026Q4", "")])["title"] == "12 月、第 4 季排行榜結算了"
    rows = [{"group": "美股指數", "label": label, "pct": pct} for label, pct in (("S&P 500", .21), ("那斯達克", -.5), ("費城半導體", 1.3))]
    env = _main("_morning_app_push", "_push_move", _morning_bubble_visible=lambda: True, _morning_macro_data=lambda: rows)
    push = env["_morning_app_push"]("u")
    assert (push["title"], push["body"]) == ("昨夜費半 ▲1.3%", "標普 ▲0.2%　那斯達克 ▼0.5%")
