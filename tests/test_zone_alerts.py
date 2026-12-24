"""套牢區提醒：什麼時候講、講什麼；不連網、不碰資料庫。"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import cost_basis
import push_layout
import zone_alerts as za
from notification_center import render_center
from tests.main_function_loader import functions_tree

MON, TUE, WED = date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)
AHEAD = {"state": "ahead", "low": 176.0, "high": 195.0, "stop": 171.0, "share": .35}


def alert(**changes):
    return {"user_id": "U1", "code": "3231", "name": "緯創", "state": "watch", "low": 176.0, "high": 195.0, "stop": 171.0,
            "level_day": MON, "touched_on": None, "checked_on": None, "resolved_on": None, **changes}


def test_adding_inside_the_zone_fixes_the_prices_at_once():
    assert za.first_state(AHEAD, MON)["state"] == "watch"
    inside = za.first_state({**AHEAD, "state": "inside"}, MON)
    assert inside["state"] == "touched" and inside["touched_on"] == MON and inside["stop"] == 171
    for block in (None, {**AHEAD, "state": "failed"}, {**AHEAD, "state": "broke"}):
        first = za.first_state(block, MON)
        assert first["state"] == "watch" and first["high"] is None


def test_outcome_follows_the_close():
    row = alert(state="touched", touched_on=MON)
    assert za.outcome(row, 195, MON, 0) == "broke"
    assert za.outcome(row, 170, MON, 0) is None         # 碰到當天收低不算跌破，和回測同一條規則
    assert za.outcome(row, 170, TUE, 1) == "failed"
    assert za.outcome(row, 171, TUE, 1) is None
    assert za.outcome(row, 180, TUE, za.HOLD_DAYS) == "expired"


def test_a_finished_zone_is_not_announced_again_right_away():
    inside = {**AHEAD, "state": "inside"}
    assert za.reached(alert(), inside, WED)
    assert not za.reached(alert(resolved_on=MON), inside, WED)
    assert za.reached(alert(resolved_on=MON - timedelta(days=60)), inside, WED)
    assert not za.reached(alert(), AHEAD, WED) and not za.reached(alert(), None, WED)


def test_every_message_fits_the_lock_screen():
    base = {"code": "3231", "name": "世芯-KY", "price": 1234.5, "high": 1250.0, "stop": 1111.0}
    for kind in za.SIDE:
        for title, body, codes, got in za.messages([{**base, "kind": kind}]) + za.messages([{**base, "kind": kind}, {**base, "code": "2", "name": "緯創", "kind": kind}]):
            assert push_layout.width(title) <= push_layout.TITLE and got == kind
            assert all(push_layout.width(line) <= push_layout.LINE + 2 for line in body.split("\n")), body
            assert body.count("\n") < push_layout.ROWS
    assert za.describe({**base, "kind": "failed"}) == ("世芯-KY 沒過套牢區", "收盤 1,234，跌破 1,111\n賣出訊號")


def test_button_shows_the_right_side_and_says_when_phone_is_off():
    off, on = za.button("3231", "<緯創>", False, True), za.button("3231", "緯創", True, False)
    assert 'data-on="0"' in off and "&lt;緯創&gt;" in off and "加入通知" in off
    assert 'data-on="1"' in on and "手機通知還沒開" in on
    assert "手機通知還沒開" not in za.button("3231", "緯創", True, True)
    assert "{" not in off.split("</style>")[1].replace("(function(m){m.add(b)})", "").replace("(function(m){m.remove(b)})", "")


def test_center_lists_what_is_waiting_and_hides_the_tab_from_others():
    page = render_center("all", {}, zones=[alert(), alert(code="2345", name="智邦", state="touched")])
    assert 'data-notice-tab="zone"' in page and "等股價到 176" in page and "已經碰到，站上 195 續抱" in page
    assert "tab=cost" in page
    assert 'data-notice-tab="zone"' not in render_center("all", {})
    event = za.notice({"code": "3231", "name": "緯創", "kind": "failed", "price": 169, "high": 195, "stop": 171, "at": "2026-12-22T06:40:00+00:00"})
    page = render_center("zone", {"zone": [("2026-12-22", event)]})
    assert "緯創 沒過套牢區" in page and "賣出訊號" in page and "看這檔的成本圖" in page and "14:40" in page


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

    def tick(self, day, hour=10):
        scope = dict(
            taiwan_today=lambda: day, taiwan_now=lambda: datetime(day.year, day.month, day.day, hour, 0), timedelta=timedelta,
            is_twse_trading_day=lambda d: d.weekday() < 5, _is_taiwan_intraday_window=lambda: hour < 14, _ZONE_REFRESH=6,
            _zone_alert_rows=lambda: self.rows, _exdiv_schedule=lambda saved_first: self.exdiv,
            _alert_lines=lambda codes, ttl, d: {c: l for c, l in self.line.items() if c in codes}, _official_closes=lambda d: self.close,
            _zone_set=self.set, _zone_sql=self.sql, _cost_card=lambda code: ("", self.block, ""), is_user_quiet_hours=lambda uid: self.quiet,
            TextSendMessage=lambda text: SimpleNamespace(text=text), _push_line_with_retry=lambda uid, m: self.pushed.append(m._app_push["title"]))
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
    assert desk.pushed == ["緯創 碰到套牢區"] and desk.rows[0]["touched_on"] == MON
    desk.close = {"3231": 174}
    desk.tick(MON, 15)
    assert len(desk.pushed) == 1 and desk.rows[0]["checked_on"] == MON
    desk.close = {}
    desk.tick(TUE, 15)                        # 收盤價還沒公布，先不講
    assert len(desk.pushed) == 1 and desk.rows[0]["checked_on"] == MON
    desk.close = {"3231": 169}
    desk.tick(TUE, 15); desk.tick(TUE, 16)
    assert desk.pushed == ["緯創 碰到套牢區", "緯創 沒過套牢區"]
    assert desk.rows[0]["state"] == "watch" and desk.rows[0]["resolved_on"] == TUE


def test_missed_close_is_caught_up_next_morning():
    desk = Desk(alert(state="touched", touched_on=MON, checked_on=MON))
    desk.line = line(198, 199)
    desk.tick(WED)
    assert desk.pushed == ["緯創 站上套牢區"]


def test_dividend_day_is_not_a_fake_break():
    desk = Desk(alert(state="touched", touched_on=MON, checked_on=TUE))
    desk.exdiv = [{"code": "3231", "ex_date": WED.isoformat(), "cash": 5.0}]
    desk.line, desk.close = line(173, 168), {"3231": 168}
    desk.tick(WED); desk.tick(WED); desk.tick(WED, 15)
    assert desk.pushed == [] and desk.rows[0]["stop"] == 166


def test_new_day_recalculates_and_quiet_hours_only_skip_the_phone():
    desk = Desk(alert(low=None, high=None, stop=None))
    desk.line, desk.block, desk.quiet = line(170, 180), {**AHEAD, "state": "inside"}, True
    desk.tick(TUE)
    assert desk.pushed == [] and len(desk.events) == 1 and desk.rows[0]["state"] == "touched"
    desk = Desk(alert())
    desk.line, desk.block = line(170, 172), None
    desk.tick(TUE)
    assert desk.rows[0]["high"] is None and desk.rows[0]["level_day"] == TUE and not desk.events


def test_card_has_one_slot_for_the_button():
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(90)]
    stock = {"close_dates": days, "closes": [100 + i for i in range(90)], "highs": [101 + i for i in range(90)], "lows": [99 + i for i in range(90)], "volumes": [10] * 90}
    assert cost_basis.render("1111", "測試", cost_basis.compute(stock, 1000)).count(cost_basis.BUTTON_SLOT) == 1
