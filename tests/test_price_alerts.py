"""自訂價格提醒：什麼時候算到價、講什麼、存取有沒有擋好；不連網、不碰資料庫。"""
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path
import re

from flask import Flask, jsonify
import pytest

import notification_center
import price_alerts as pa
import push_layout

ROOT = Path(__file__).resolve().parent.parent
DAY = date(2026, 12, 28)


def at(hour, minute=0, day=DAY):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=pa.TAIPEI)


def alert(**changes):
    return {"id": 1, "user_id": "U1", "code": "2330", "name": "台積電", "price": 1100.0, "side": "up", "base": 1050.0,
            "armed_at": at(20, day=DAY - timedelta(days=3)), **changes}


# ───────── 判斷 ─────────
def test_side_and_prices_that_make_no_sense():
    assert (pa.side_of(110, 100), pa.side_of(90, 100), pa.side_of(100, 100)) == ("up", "down", "")
    assert pa.problem(105, 100) == "" and "現在就是 100" in pa.problem(100, 100)
    assert pa.problem(0, 100) and pa.problem(float("nan"), 100) and pa.problem(float("inf"), 100)
    assert "太遠" in pa.problem(1050, 100) and "太遠" in pa.problem(10, 100)


def test_reached_from_below_and_above():
    points = [(at(9), 1080), (at(9, 5), 1100), (at(9, 10), 1090)]
    assert pa.reached(alert(), points) == (at(9, 5), 1100, "now")
    assert pa.reached(alert(price=1101), points) is None
    assert pa.reached(alert(price=1085, side="down"), points) == (at(9), 1080, "now")
    assert pa.reached(alert(price=1070, side="down"), points) is None and pa.reached(alert(), []) is None


def test_prices_before_it_was_set_do_not_count():
    points = [(at(9, 5), 1120), (at(11), 1060)]
    late = alert(armed_at=at(10))
    assert pa.reached(late, points) is None
    assert pa.reached(late, points, high=1120, low=1050) is None       # 今天的最高發生在設定之前
    assert pa.reached(late, [*points, (at(11, 5), 1101)])[1] == 1101


def test_a_spike_between_points_is_found_from_the_days_high():
    points = [(at(9), 1080), (at(13, 25), 1085)]
    assert pa.reached(alert(), points, high=1102, low=1070) == (at(13, 25), 1102, "day")
    assert pa.reached(alert(price=1070, side="down"), points, high=1102, low=1070) == (at(13, 25), 1070, "day")


# ───────── 文案 ─────────
def hit(**changes):
    return {**alert(), "hit_at": at(10, 35), "hit_price": 1105.0, "hit_how": "now", "exdiv": False, **changes}


def test_every_message_fits_the_lock_screen():
    assert pa.describe(hit()) == ("台積電 漲到 1,100", "10:35 股價 1,105\n你設的價格到了")
    assert pa.describe(hit(hit_how="day"))[1].startswith("今天最高 1,105")
    assert "除權息" in pa.describe(hit(side="down", exdiv=True))[1]
    many = [hit(id=n, name=name, price=1234.5) for n, name in enumerate(("世芯-KY", "緯創", "聯發科", "台達電", "廣達", "鴻海"))]
    for group in ([hit(name="世芯-KY", price=1234.5)], many[:2], many):
        title, body, _url, _tag = pa.messages(group)
        assert push_layout.width(title) <= push_layout.TITLE
        assert body.count("\n") < push_layout.ROWS and all(push_layout.width(line) <= push_layout.LINE for line in body.split("\n"))
    assert pa.messages([hit()])[2] == "/web/stock-analysis?code=2330&tab=tech"


def test_center_lists_waiting_prices_and_hits():
    page = notification_center.render_center("all", {}, prices=[alert(name="<台積電>")])
    assert "正在等 <span data-nz-count>1</span> 個價格" in page and "&lt;台積電&gt;" in page and "alert=1" in page
    assert 'data-nz-goal="1100" data-nz-base="1050"' in page
    assert "nz-price" not in notification_center.render_center("all", {})
    page = notification_center.render_center("price", {"price": [("2026-12-28", pa.notice(hit()))]}, today=DAY)
    assert "台積電 漲到 1,100" in page and "10:35" in page and "tab=tech" in page


def test_hits_are_personal_and_never_shared():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert '"price"' in re.search(r"_NOTICE_USER_JOBS = frozenset\((.*?)\)", main)[1]
    assert pa.read_hits(None, None, DAY) == []


# ───────── 存取與排程 ─────────
class Desk:
    """假的資料庫、行情和手機。"""

    def __init__(self, *rows, now=at(10, 40)):
        self.store, self.clock, self.pushed, self.asked = list(rows), now, [], []
        self.points, self.day, self.fresh, self.is_quiet, self.price = {}, {}, {}, False, 1050.0
        self.service = pa.Service(
            sql=self.sql, now=lambda: self.clock, trading_day=lambda day: day.weekday() < 5, live=lambda uid: uid in self.fresh,
            quotes=lambda uid, codes, now: {code: row for code, row in self.fresh.get(uid, {}).items() if code in codes},
            lines=lambda codes, day: {code: {"p": points} for code, points in self.points.items() if code in codes},
            detail=lambda code: self.asked.append(code) or self.day.get(code), close=lambda code: self.price,
            exdiv=lambda day: set(), quiet=lambda uid: self.is_quiet, push=lambda uid, *message: self.pushed.append((uid, *message)))

    def sql(self, sql, args=(), fetch=False):
        waiting = [row for row in self.store if not row.get("hit_at")]
        if sql.startswith("SELECT"):
            if "user_id" in sql.split("WHERE")[1]:
                waiting = [row for row in waiting if row["user_id"] == args[0] and (len(args) < 2 or row["code"] == args[1])]
            return [tuple(row[key] for key in pa.COLUMNS) for row in waiting]
        if "SET hit_at" in sql:
            found = [row for row in waiting if row["id"] == args[3] and row["price"] == args[4]]
            for row in found:
                row.update(hit_at=args[0], hit_price=args[1], hit_how=args[2])
            return [(row["id"],) for row in found]
        if sql.startswith("UPDATE"):
            found = [row for row in waiting if (row["id"], row["user_id"], row["code"]) == args[3:]]
            for row in found:
                row.update(price=args[0], side=args[1], base=args[2], armed_at=self.clock)
            return [(row["id"],) for row in found]
        if sql.startswith("DELETE"):
            self.store = [row for row in self.store if (row["id"], row["user_id"]) != args]
            return None
        number = max([row["id"] for row in self.store], default=0) + 1
        self.store.append({"id": number, "armed_at": self.clock, **dict(zip(("user_id", "code", "name", "price", "side", "base"), args))})
        return [(number,)]


def test_told_once_and_only_when_it_gets_there():
    desk = Desk(alert(), alert(id=2, price=1000.0, side="down"))
    desk.points = {"2330": [[0, 1080], [60, 1099]]}
    desk.service.check()
    assert desk.pushed == []
    desk.points["2330"].append([95, 1105])
    assert "1 個到價，送出 1 則" in desk.service.check()
    desk.service.check()
    assert desk.pushed == [("U1", "台積電 漲到 1,100", "10:35 股價 1,105\n你設的價格到了", "/web/stock-analysis?code=2330&tab=tech", "price-1")]
    assert [row["id"] for row in desk.service.rows("U1")] == [2]


def test_live_price_is_used_only_for_its_owner():
    desk = Desk(alert(), alert(id=2, user_id="U2"))
    desk.fresh = {"U1": {"2330": {"price": 1101, "time": int(at(10, 39).timestamp() * 1_000_000)}}}
    desk.service.check()
    assert [message[0] for message in desk.pushed] == ["U1"] and "10:39 股價 1,101" in desk.pushed[0][2]


def test_after_the_close_each_stock_is_asked_once_with_the_days_high():
    desk = Desk(alert(), now=at(14, 5))
    desk.service.check(); desk.service.check()
    assert desk.asked == ["2330", "2330"]                 # 還沒拿到就下一輪再問
    desk.day = {"2330": {"day": "2026-12-28", "p": [[0, 1080], [265, 1085]], "high": 1099, "low": 1070}}
    desk.service.check(); desk.service.check()
    assert len(desk.asked) == 3 and desk.pushed == []
    desk.clock += timedelta(days=1)
    desk.day["2330"].update(day="2026-12-29", high=1100)
    desk.service.check()
    assert desk.pushed[0][2].startswith("今天最高 1,100")


def test_quiet_hours_keep_it_in_the_center_only():
    desk = Desk(alert())
    desk.points, desk.is_quiet = {"2330": [[0, 1200]]}, True
    desk.service.check()
    assert desk.pushed == [] and desk.store[0]["hit_at"]


def test_queue_runs_only_while_prices_move():
    desk, ran = Desk(), []
    desk.service.check = lambda: ran.append(1) or "ok"
    for moment in (at(8, 55), at(22), at(10, day=date(2026, 12, 27))):
        desk.service.queue(moment)
    assert not ran and desk.service._ran == 0
    desk.service.queue(at(10)); desk.service.queue(at(10, 1))
    assert desk.service._ran > 0


@pytest.fixture
def web():
    desk = Desk()
    who = {"uid": "U1"}

    def login(view):
        return wraps(view)(lambda: view(who["uid"]))
    app = Flask(__name__)
    app.register_blueprint(pa.create_blueprint(
        desk.service, login=login, same_origin=lambda: who.get("same", True), reply=lambda data, status=200: (jsonify(data), status),
        normalize=lambda code: code if code.isalnum() else "", name_of=lambda code: "台積電", reach=lambda uid: False))
    client = app.test_client()
    return desk, who, lambda **data: client.post("/web/api/price-alerts", json=data), lambda code="2330": client.get("/web/api/price-alerts?code=" + code)


def test_add_change_and_remove(web):
    desk, _who, post, get = web
    first = post(code="2330", price=1100).get_json()
    assert first["ok"] and first["items"] == [{"id": 1, "price": 1100.0, "side": "up"}] and first["saved"] == 1 and first["reach"] is False
    assert post(code="2330", price=1100).get_json()["saved"] == 1 and len(desk.store) == 1      # 連按兩下不會變兩條
    changed = post(code="2330", price=990, id=1).get_json()
    assert changed["items"] == [{"id": 1, "price": 990.0, "side": "down"}]
    assert post(id=1, remove=True).get_json()["ok"] and get().get_json()["items"] == []
    assert post(code="2330", price=980, id=1).status_code == 409                               # 已經刪掉的不能改


def test_bad_requests_say_why(web):
    desk, who, post, _get = web
    assert "現在就是" in post(code="2330", price=1050).get_json()["error"]
    for bad in ("", None, "abc", "nan", -5):
        assert post(code="2330", price=bad).status_code == 409
    assert post(code="??", price=1).status_code == 400
    for price in (1100, 1110, 1120):
        assert post(code="2330", price=price).status_code == 200
    assert "最多設 3 個" in post(code="2330", price=1130).get_json()["error"]
    assert "已經設過" in post(code="2330", price=1110, id=1).get_json()["error"]
    desk.price = None
    assert "拿不到股價" in post(code="2330", price=1130, id=1).get_json()["error"]
    who["same"] = False
    assert post(code="2330", price=1).status_code == 403


def test_other_people_cannot_touch_mine(web):
    desk, who, post, get = web
    post(code="2330", price=1100)
    who["uid"] = "U2"
    assert get().get_json()["items"] == []
    assert post(code="2330", price=1200, id=1).status_code == 409
    post(id=1, remove=True)
    assert [row["price"] for row in desk.store] == [1100]


# ───────── 前端接點 ─────────
def test_scripts_point_at_the_same_version():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    kline = (ROOT / "static" / "workbench-kline.js").read_text(encoding="utf-8")
    script = (ROOT / "static" / "price-alert.js").read_text(encoding="utf-8")
    version = re.search(r"const VERSION = (\d+);", kline)[1]
    assert f"workbench-kline.js?v={version}" in main and f"WBK_V={version};" in main
    used = set(re.findall(r"price-alert\.js\?v=(\d+)", kline + pa.waiting([alert()])))
    assert len(used) == 1
    assert "touch-action:none" in script and "notice-fly.js?v=2" in script
