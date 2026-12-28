"""支撐壓力提醒：什麼時候講、講什麼；不連網、不碰資料庫。"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import cost_basis
import push_layout
import zone_alerts as za
from notification_center import render_center
from tests.main_function_loader import functions_tree

MON, TUE, WED = date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)
AHEAD = {"state": "ahead", "high": 176.0, "stop": 160.0, "line": None}


def alert(**changes):
    return {"user_id": "U1", "code": "3231", "name": "緯創", "state": "watch", "low": 176.0, "high": 176.0, "stop": 160.0,
            "level_day": MON, "touched_on": None, "checked_on": None, "resolved_on": None, "trail": False, **changes}


def test_adding_keeps_the_prices_on_the_card():
    first = za.first_state(AHEAD, MON)
    assert (first["state"], first["high"], first["stop"]) == ("watch", 176, 160)
    inside = za.first_state({**AHEAD, "state": "inside"}, MON)
    assert inside["state"] == "touched" and inside["touched_on"] == MON
    empty = za.first_state(None, MON)
    assert empty["state"] == "watch" and empty["high"] is None and empty["stop"] is None


def test_outcome_follows_the_close():
    assert za.outcome(alert(), 176, 0) == "broke"
    assert za.outcome(alert(), 159, 0) == "failed"
    assert za.outcome(alert(), 160, 1) is None
    assert za.outcome(alert(), 170, za.HOLD_DAYS) == "expired"
    assert za.outcome(alert(high=None), 999, 0) is None and za.outcome(alert(stop=None), 1, 0) is None


def test_every_message_fits_the_lock_screen():
    base = {"code": "3231", "name": "世芯-KY", "price": 1234.5, "high": 1250.0, "stop": 1111.0}
    for kind in za.SIDE:
        for title, body, codes, got in za.messages([{**base, "kind": kind}]) + za.messages([{**base, "kind": kind}, {**base, "code": "2", "name": "緯創", "kind": kind}]):
            assert push_layout.width(title) <= push_layout.TITLE and got == kind
            assert all(push_layout.width(line) <= push_layout.LINE + 2 for line in body.split("\n")), body
            assert body.count("\n") < push_layout.ROWS
    assert za.describe({**base, "kind": "failed"}) == ("世芯-KY 跌破停損價", "收盤 1,234.5，跌破 1,111\n停損價到了")
    assert za.describe({**base, "kind": "touch", "stop": None})[1] == "股價 1,234.5，先看收盤\n站上 1,250 續抱"


def test_button_shows_the_right_side_and_says_when_phone_is_off():
    off, on = za.button("3231", "<緯創>", None, True), za.button("3231", "緯創", alert(), False)
    assert 'data-on="0"' in off and "&lt;緯創&gt;" in off and "加入通知" in off
    assert 'data-on="1"' in on and "手機通知還沒開" in on and "收盤站上 176 續抱，跌破 160 停損" in on
    assert "手機通知還沒開" not in za.button("3231", "緯創", alert(), True)
    assert "{" not in off.split("</style>")[1].replace("(function(m){m.add(b)})", "").replace("(function(m){m.remove(b)})", "")


def test_center_lists_what_is_waiting_and_hides_it_from_others():
    page = render_center("all", {}, zones=[alert(), alert(code="2345", name="智邦", state="touched")])
    assert 'class="nz"' in page and 'data-nz-low="160" data-nz-high="176"' in page and "收盤站上 176" in page and "收盤跌破 160" in page and page.count("<em>碰到壓力了</em>") == 1
    assert "tab=cost" in page
    assert 'class="nz"' not in render_center("all", {})
    event = za.notice({"code": "3231", "name": "緯創", "kind": "failed", "price": 169, "high": 195, "stop": 171, "at": "2026-12-22T06:40:00+00:00"})
    page = render_center("zone", {"zone": [("2026-12-22", event)]})
    assert "緯創 跌破停損價" in page and "停損價到了" in page and "tab=cost" in page and "14:40" in page


# ───────── 排程走一遍 ─────────
class Desk:
    """假的資料庫、行情和手機，讓 _push_zone_alerts 照日期走。"""

    def __init__(self, *rows):
        self.rows, self.events, self.pushed = list(rows), [], []
        self.line, self.close, self.block, self.exdiv, self.quiet = {}, {}, AHEAD, [], False

    def set(self, row, **changes):
        row.update(changes)
        return True

    def sql(self, _sql, args=(), fetch=False):
        self.events.append(args)

    def said(self, day):
        return {(args[0], args[1], za.SIDE[args[3]]) for args in self.events if args[4] == day}

    def tick(self, day, hour=10):
        scope = dict(
            taiwan_today=lambda: day, taiwan_now=lambda: datetime(day.year, day.month, day.day, hour, 0), timedelta=timedelta,
            is_twse_trading_day=lambda d: d.weekday() < 5, _is_taiwan_intraday_window=lambda: hour < 14, _ZONE_REFRESH=6,
            _zone_alert_rows=lambda: self.rows, _exdiv_schedule=lambda saved_first: self.exdiv,
            _alert_lines=lambda codes, ttl, d: {c: l for c, l in self.line.items() if c in codes}, _official_closes=lambda d: self.close,
            _zone_set=self.set, _zone_said_today=self.said, _zone_sql=self.sql, _cost_card=lambda code: ("", self.block, ""), is_user_quiet_hours=lambda uid: self.quiet,
            _line_alert=lambda uid, title, *rest, **more: title, _push_line_with_retry=lambda uid, title: self.pushed.append(title))
        exec(compile(functions_tree({"_push_zone_alerts"}), "main.py", "exec"), scope)
        return scope["_push_zone_alerts"]()


def line(prev, *prices):
    return {"3231": {"prev": prev, "p": [[i * 5, p] for i, p in enumerate(prices)]}}


def test_touch_then_fail_is_two_messages():
    desk = Desk(alert())
    desk.line = line(170, 172, 175)
    desk.tick(MON)
    assert desk.pushed == []
    desk.line = line(170, 172, 177, 174)      # 盤中碰到又回來也算碰到
    desk.tick(MON); desk.tick(MON)
    assert desk.pushed == ["緯創 碰到壓力"] and desk.rows[0]["touched_on"] == MON
    desk.close = {"3231": 174}
    desk.tick(MON, 15)
    assert len(desk.pushed) == 1 and desk.rows[0]["checked_on"] == MON
    desk.close = {}
    desk.tick(TUE, 15)                        # 收盤價還沒公布，先不講
    assert len(desk.pushed) == 1 and desk.rows[0]["checked_on"] == MON
    desk.close = {"3231": 159}
    desk.tick(TUE, 15); desk.tick(TUE, 16)
    assert desk.pushed == ["緯創 碰到壓力", "緯創 跌破停損價"]
    assert desk.rows[0]["state"] == "rest" and desk.rows[0]["resolved_on"] == TUE


def test_intraday_dip_is_told_once_a_day_and_the_close_still_decides():
    desk = Desk(alert())
    desk.line = line(170, 165, 158, 161)      # 跌破又站回去，不講
    desk.tick(MON)
    assert desk.pushed == []
    desk.line = line(170, 161, 158)
    desk.tick(MON); desk.tick(MON)
    assert desk.pushed == ["緯創 盤中破停損價"] and desk.rows[0]["state"] == "watch"
    desk.close = {"3231": 162}                # 收盤站回去，明天再跌破再講
    desk.tick(MON, 15)
    assert len(desk.pushed) == 1
    desk.line = line(162, 157)
    desk.tick(TUE)
    desk.close = {"3231": 158}
    desk.tick(TUE, 15)
    assert desk.pushed[1:] == ["緯創 盤中破停損價", "緯創 跌破停損價"] and desk.rows[0]["state"] == "rest"
    desk.tick(WED)
    assert len(desk.pushed) == 3


def test_support_break_is_told_without_touching_the_pressure_first():
    desk = Desk(alert())
    desk.close = {"3231": 158}
    desk.tick(MON, 15)
    assert desk.pushed == ["緯創 跌破停損價"]
    desk.line = line(158, 180)                # 剛講完賣出，先休息
    desk.tick(TUE)
    assert len(desk.pushed) == 1 and desk.rows[0]["state"] == "rest"
    desk.tick(MON + timedelta(days=21))       # 休息完重新找價位，已經在壓力上面就算碰到
    assert desk.rows[0]["high"] == 176 and desk.rows[0]["level_day"] == MON + timedelta(days=21)


def test_after_a_breakout_new_prices_are_found_the_next_day():
    desk = Desk(alert(state="touched", touched_on=MON, checked_on=MON))
    desk.close = {"3231": 178}
    desk.tick(TUE, 15)
    assert desk.pushed == ["緯創 站上壓力"] and desk.rows[0]["high"] is None
    desk.block, desk.line = {**AHEAD, "high": 185.0, "stop": 172.0}, line(178, 186)
    desk.tick(WED)
    assert desk.rows[0]["high"] == 185 and len(desk.pushed) == 1     # 兩週內不再講碰到
    desk.close = {"3231": 171}
    desk.tick(WED, 15)
    assert desk.pushed[-1] == "緯創 跌破停損價"                          # 但該賣還是要講


def test_trailing_stop_follows_new_highs_only():
    first = za.first_state({**AHEAD, "high": None, "stop": 100.0, "trail": 160.0}, MON)
    assert first["stop"] == 160 and first["trail"] is True and za.first_state(AHEAD, MON)["trail"] is False
    desk = Desk(alert(high=None, trail=True))
    desk.close = {"3231": 220}
    desk.tick(MON, 15)
    assert desk.rows[0]["stop"] == 176 and desk.pushed == []
    desk.close = {"3231": 180}
    desk.tick(TUE, 15)
    assert desk.rows[0]["stop"] == 176
    desk.close = {"3231": 175}
    desk.tick(WED, 15)
    assert desk.pushed == ["緯創 跌破停損價"]


def test_missed_close_is_caught_up_next_morning_but_not_before_it_was_added():
    desk = Desk(alert(state="touched", touched_on=MON, checked_on=MON))
    desk.line = line(198, 199)
    desk.tick(WED)
    assert desk.pushed == ["緯創 站上壓力"]
    desk = Desk(alert(level_day=WED))
    desk.line = line(150, 170)
    desk.tick(WED)
    assert desk.pushed == []


def test_dividend_day_is_not_a_fake_break():
    desk = Desk(alert(checked_on=TUE))
    desk.exdiv = [{"code": "3231", "ex_date": WED.isoformat(), "cash": 5.0}]
    desk.line, desk.close = line(161, 157), {"3231": 157}
    desk.tick(WED); desk.tick(WED); desk.tick(WED, 15)
    assert desk.pushed == [] and desk.rows[0]["stop"] == 155


def test_prices_stay_fixed_and_quiet_hours_only_skip_the_phone():
    desk = Desk(alert())
    desk.line, desk.block = line(170, 172), {**AHEAD, "stop": 169.0}
    desk.tick(TUE)
    assert desk.rows[0]["stop"] == 160
    desk = Desk(alert())
    desk.line, desk.quiet = line(170, 180), True
    desk.tick(TUE)
    assert desk.pushed == [] and len(desk.events) == 1 and desk.rows[0]["state"] == "touched"
    desk = Desk(alert(low=None, high=None, stop=None))
    desk.line, desk.block = line(170, 172), None
    desk.tick(TUE)
    assert desk.rows[0]["high"] is None and desk.rows[0]["level_day"] == TUE and not desk.events


def test_card_has_one_slot_for_the_button():
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(90)]
    stock = {"close_dates": days, "closes": [100 + i for i in range(90)], "highs": [101 + i for i in range(90)], "lows": [99 + i for i in range(90)], "volumes": [10] * 90}
    assert cost_basis.render("1111", "測試", cost_basis.compute(stock, 1000)).count(cost_basis.BUTTON_SLOT) == 1


def test_resend_repeats_the_last_notice_word_for_word():
    asked = {}
    row = ("8996", "高力", "dip", 1155.0, 1347.38, 1165.0)
    scope = {"timedelta": timedelta, "taiwan_today": lambda: TUE,
             "_zone_sql": lambda sql, args=(), fetch=False: asked.update(args=args) or [row]}
    exec(compile(functions_tree({"last_zone_push"}), "main.py", "exec"), scope)
    title, body, url, tag = scope["last_zone_push"]("U1")
    assert (title, body) == za.describe(dict(zip(("code", "name", "kind", "price", "high", "stop"), row)))
    assert url == za.link("8996") and tag == "zone-8996-dip" and asked["args"][0] == "U1"
    scope["_zone_sql"] = lambda *a, **k: []
    assert scope["last_zone_push"]("U1") is None


def test_resend_only_reaches_the_person_who_pressed_it():
    sent = []

    class Now:
        def __init__(self, wait, call, args):
            self.go = lambda: sent.append((wait, args))

        def start(self):
            self.go()

    state = {"subs": [1], "last": ("高力 盤中破停損價", "股價", "/web/x", "zone-8996-dip")}
    scope = {"threading": SimpleNamespace(Timer=Now), "send_web_push": None, "taiwan_now": lambda: datetime(2026, 12, 28, 10, 55, 1),
             "_same_origin_json_post": lambda: True, "_web_push_subscriptions": lambda uid: state["subs"], "_push_json": lambda data, status=200: data}
    import sys
    saved, sys.modules["zone_notices"] = sys.modules.get("zone_notices"), SimpleNamespace(last_zone_push=lambda uid: state["last"])
    try:
        exec(compile(functions_tree({"web_push_resend"}), "main.py", "exec"), scope)
        assert scope["web_push_resend"]("U1") == {"ok": True, "title": "高力 盤中破停損價"}
        assert sent == [(10, ("U1", "高力 盤中破停損價", "股價", "/web/x", "zone-8996-dip-again-105501"))]
        state["last"] = None
        assert scope["web_push_resend"]("U1")["reason"] == "none"
        state["subs"] = []
        assert scope["web_push_resend"]("U1")["reason"] == "off" and len(sent) == 1
    finally:
        if saved is None:
            del sys.modules["zone_notices"]
        else:
            sys.modules["zone_notices"] = saved
