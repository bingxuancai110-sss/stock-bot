"""自訂價格提醒：使用者在個股頁 K 線上拖一條線，股價到了講一次。

沒買的股票也能設。到價就結束，不會重複響；要再等就再設一條。
判斷和文案在前半，後面的 Service 管存取和盤中檢查，連網、推播、資料庫都由 main.py 交進來。
"""
from datetime import datetime, time as clock, timedelta, timezone
from html import escape
from math import isfinite
import threading
import time
from urllib.parse import urlencode

import push_layout
from price_levels import text as money

PER_STOCK = 3       # 一檔最多幾條，圖上再多就看不清楚
LIMIT = 30          # 一個人最多同時等幾條
EVERY = 240         # 盤中幾秒看一次（站內計時器五分鐘叫一次）
RETRIES = 6         # 收盤後同一檔最多問幾次
TAIPEI = timezone(timedelta(hours=8))
COLUMNS = ("id", "user_id", "code", "name", "price", "side", "base", "armed_at")
CREATE_SQL = ("""
CREATE TABLE IF NOT EXISTS price_alerts (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    price DOUBLE PRECISION NOT NULL,
    side TEXT NOT NULL,
    base DOUBLE PRECISION NOT NULL,
    armed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    hit_at TIMESTAMPTZ, hit_price DOUBLE PRECISION, hit_how TEXT
)""", "CREATE UNIQUE INDEX IF NOT EXISTS idx_price_alerts_waiting ON price_alerts (user_id, code, price) WHERE hit_at IS NULL",
    "CREATE INDEX IF NOT EXISTS idx_price_alerts_hit ON price_alerts (user_id, hit_at DESC) WHERE hit_at IS NOT NULL",
    "ALTER TABLE price_alerts ENABLE ROW LEVEL SECURITY")     # 不讓 Supabase 對外 API 讀到


# ───────── 判斷 ─────────
def side_of(price, now):
    """目標在現價上面是漲到、下面是跌到；一樣就不用等了。"""
    return "up" if price > now else "down" if price < now else ""


def problem(price, now):
    """這個價格不能設的原因；可以設回空字串。"""
    if not isfinite(price) or price <= 0:
        return "請輸入正確的價格。"
    if not side_of(price, now):
        return f"現在就是 {money(now)}，換一個價格。"
    return "離現在的股價太遠，請再確認一次。" if not now / 5 <= price <= now * 5 else ""


def reached(alert, points, high=None, low=None):
    """到價了沒：(時間, 價格, 怎麼到的)，還沒到回 None。

    points 是今天的 [(時間, 價格)]，設定之前的不算。high、low 是整天的最高最低，只有開盤前就設好的才拿來比。
    """
    up, target = alert["side"] == "up", alert["price"]
    for at, price in sorted(points):
        if at >= alert["armed_at"] and (price >= target if up else price <= target):
            return at, price, "now"
    if points and (edge := high if up else low) and (edge >= target if up else edge <= target):
        day = max(at for at, _price in points)
        if alert["armed_at"] <= day.replace(hour=9, minute=0, second=0, microsecond=0):
            return day, edge, "day"        # 盤中一下子碰到又回來，五分線看不到
    return None


# ───────── 文案 ─────────
WORD = {"up": "漲到", "down": "跌到"}


def goal(alert):
    return f'{WORD[alert["side"]]} {money(alert["price"])}'


def describe(hit):
    """一則：(標題, 內文)。股價來源會慢，所以把成交時間寫出來。"""
    what = (f'今天{"最高" if hit["side"] == "up" else "最低"} {money(hit["hit_price"])}' if hit["hit_how"] == "day"
            else f'{hit["hit_at"].astimezone(TAIPEI):%H:%M} 股價 {money(hit["hit_price"])}')
    title = f'{hit["name"]} {goal(hit)}'
    if push_layout.width(title) > push_layout.TITLE:
        title = f'{hit["name"]} 到價了'
    return title, "\n".join(filter(None, [what, "今天除權息，本來就會低一點" if hit.get("exdiv") else "你設的價格到了"]))


def messages(hits):
    """[(標題, 內文, 網址, tag)]；同一次好幾檔就合成一則，一檔一行。"""
    if len(hits) == 1:
        title, body = describe(hits[0])
        return title, body, link(hits[0]["code"]), f'price-{hits[0]["id"]}'
    names = [hit["name"] for hit in hits]
    return (push_layout.who(names, "到價了"), push_layout.rows([f'{hit["name"]} {goal(hit)}' for hit in hits], "個"),
            "/web/notifications?kind=price", f'price-{hits[0]["id"]}')


def link(code, alert_id=None):
    return "/web/stock-analysis?" + urlencode({"code": code, "tab": "tech", **({"alert": alert_id} if alert_id else {})})


def notice(hit):
    """通知台的一則。"""
    title, body = describe(hit)
    return {"title": title, "detail": "，".join(body.split("\n")), "event_key": f'price:{hit["id"]}',
            "observed_at": hit["hit_at"].isoformat(), "code": hit["code"], "name": hit["name"]}


def read_hits(cur, uid, since):
    """最近到價的，給通知台。"""
    if uid is None:
        return []
    cur.execute("""SELECT id, code, name, price, side, hit_at, hit_price, hit_how FROM price_alerts
                   WHERE user_id = %s AND hit_at >= %s ORDER BY hit_at DESC LIMIT 120""", (str(uid), since))
    keys = ("id", "code", "name", "price", "side", "hit_at", "hit_price", "hit_how")
    hits = [dict(zip(keys, row)) for row in cur.fetchall()]
    return [(hit["hit_at"].astimezone(TAIPEI).date().isoformat(), notice(hit)) for hit in hits]


def waiting(alerts):
    """通知台最上面：正在等的價格。點進去就在 K 線上改，右邊直接取消；現價由 notification-center.js 補。"""
    if not alerts:
        return ""
    rows = "".join(
        f'<div class="nz-row" data-code="{escape(alert["code"], quote=True)}" data-pa-id="{alert["id"]}">'
        f'<a data-app-nav="1" href="{escape(link(alert["code"], alert["id"]), quote=True)}">'
        f'<span class="nz-name"><b>{escape(alert["name"])}</b><i class="nz-goal" data-side="{alert["side"]}">{goal(alert)}</i><span data-nz-now></span></span>'
        f'<span class="nz-run" data-side="{alert["side"]}" data-nz-goal="{alert["price"]:g}" data-nz-base="{alert["base"]:g}"><i></i></span></a>'
        f'<button type="button" aria-label="取消 {escape(alert["name"], quote=True)} {goal(alert)} 的提醒" '
        f'''onclick="var b=this;import('/static/price-alert.js?v=1').then(function(m){{m.drop(b)}})">取消</button></div>''' for alert in alerts)
    return (f'<style>{LIST_CSS}</style><details class="nz nz-price"><summary><span>正在等 <span data-nz-count>{len(alerts)}</span> 個價格'
            f'<small data-nz-near></small></span></summary><div class="notice-list">{rows}</div></details>')


LIST_CSS = """.nz-goal{font-style:normal;font-size:.84rem;font-weight:700;color:var(--st-up,#D12C2F)}.nz-goal[data-side=down]{color:var(--st-down,#0F9D63)}
.nz-run{position:relative;display:block;height:4px;margin:9px 0 5px;border-radius:4px;overflow:hidden;background:var(--ui-line,#d3dee5)}
.nz-run i{position:absolute;inset:0;border-radius:4px;background:var(--st-up,#D12C2F);transform:scaleX(var(--at,0));transform-origin:0 50%;transition:transform .42s cubic-bezier(.22,.8,.26,1)}.nz-run[data-side=down] i{background:var(--st-down,#0F9D63)}"""


# ───────── 存取與盤中檢查 ─────────
class Service:
    """host 由 main.py 交進來，每一項都是函式：

    sql(語法, 參數, fetch)、now()、trading_day(日期)、live(uid)、quotes(uid, 代號們, now)、lines(代號們, 日期)、
    detail(代號)、close(代號)、exdiv(日期)、quiet(uid)、push(uid, 標題, 內文, 網址, tag)
    """

    def __init__(self, **host):
        self.__dict__.update(host)
        self._lock, self._ran, self._tries, self._day = threading.Lock(), 0.0, {}, None

    def rows(self, uid=None, code=None):
        where, args = "", ()
        if uid is not None:
            where, args = " AND user_id = %s", (str(uid),)
        if code is not None:
            where, args = where + " AND code = %s", (*args, code)
        found = self.sql(f"SELECT {', '.join(COLUMNS)} FROM price_alerts WHERE hit_at IS NULL{where} ORDER BY id DESC", args, fetch=True)
        return [dict(zip(COLUMNS, row)) for row in found]

    def waiting_of(self, uid):
        """通知台最上面那塊；讀不到就先不顯示，不影響其他通知。"""
        try:
            return self.rows(uid)
        except Exception as exc:
            print(f"⚠️ 價格提醒清單讀取失敗：{type(exc).__name__}", flush=True)
            return []

    def price_now(self, uid, code):
        """現在的股價：有即時價用即時價，沒有就用 K 線那份日線的最後一根。"""
        row = self.quotes(uid, [code], self.now()).get(code)
        return float(row["price"]) if row else self.close(code)

    def save(self, uid, code, name, price, alert_id=None):
        """新增或改價；回 (錯誤訊息, 那一筆的編號)。"""
        price, now = round(price, 2), self.price_now(uid, code)
        if not now:
            return "暫時拿不到股價，請稍後再試。", None
        if error := problem(price, now):
            return error, None
        mine = self.rows(uid)
        same = [row for row in mine if row["code"] == code]
        twin = next((row for row in same if row["price"] == price), None)
        if twin and twin["id"] != alert_id:
            return ("這個價格已經設過了。", None) if alert_id else ("", twin["id"])
        values = (price, side_of(price, now), now)
        if alert_id:
            done = self.sql("UPDATE price_alerts SET price = %s, side = %s, base = %s, armed_at = NOW() WHERE id = %s AND user_id = %s AND code = %s AND hit_at IS NULL RETURNING id",
                            (*values, alert_id, str(uid), code), fetch=True)
            return ("", alert_id) if done else ("這個提醒已經到價或取消了。", None)
        if len(same) >= PER_STOCK:
            return f"一檔最多設 {PER_STOCK} 個，先刪掉一個。", None
        if len(mine) >= LIMIT:
            return f"最多同時等 {LIMIT} 個，先到通知台取消幾個。", None
        done = self.sql("INSERT INTO price_alerts (user_id, code, name, price, side, base) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id",
                        (str(uid), code, name, *values), fetch=True)
        return "", done[0][0] if done else None

    def remove(self, uid, alert_id):
        self.sql("DELETE FROM price_alerts WHERE id = %s AND user_id = %s AND hit_at IS NULL", (alert_id, str(uid)))

    def queue(self, now):
        """站內計時器每五分鐘叫一次：盤中看有沒有到價，14 點後再用整天的最高最低補看一次。"""
        if not (9, 0) <= (now.hour, now.minute) < (22, 0) or time.time() - self._ran < EVERY or not self.trading_day(now.date()):
            return
        self._ran = time.time()

        def run():
            try:
                print(self.check(), flush=True)
            except Exception as exc:
                print(f"⚠️ 價格提醒檢查失敗：{type(exc).__name__}: {exc}", flush=True)

        threading.Thread(target=run, name="price-alerts", daemon=True).start()

    def check(self):
        if not self._lock.acquire(blocking=False):
            return "價格提醒：上一輪還沒跑完"
        try:
            return self._check()
        finally:
            self._lock.release()

    def _today(self, codes, now):
        """{代號: ([(時間, 價格)], 最高, 最低)}"""
        opening = datetime.combine(now.date(), clock(9), TAIPEI)
        stamp = lambda points: [(opening + timedelta(minutes=minute), price) for minute, price in points]
        if now.hour < 14:
            return {code: (stamp(line["p"]), None, None) for code, line in self.lines(codes, now.date()).items()}
        # 收盤後：行情都到齊了，一檔看一次就好
        if self._day != now.date():
            self._day, self._tries = now.date(), {}
        found = {}
        for code in sorted(codes):
            if self._tries.get(code, 0) >= RETRIES:
                continue
            self._tries[code] = self._tries.get(code, 0) + 1
            line = self.detail(code)
            if line and line["day"] == now.date().isoformat():
                self._tries[code] = RETRIES
                found[code] = (stamp(line["p"]), line.get("high"), line.get("low"))
        return found

    def _check(self):
        now = self.now()
        alerts = self.rows()
        if not alerts:
            return "價格提醒：沒有人在等"
        codes = {alert["code"] for alert in alerts}
        today, hits = self._today(codes, now), {}
        if now.hour < 14:      # 有即時價的帳號再補最新一筆，不必等慢 20 分鐘的行情
            for uid in {alert["user_id"] for alert in alerts if self.live(alert["user_id"])}:
                rows = self.quotes(uid, [alert["code"] for alert in alerts if alert["user_id"] == uid], now)
                fresh = {code: (datetime.fromtimestamp(row["time"] / 1_000_000, TAIPEI), float(row["price"])) for code, row in rows.items()}
                for alert in alerts:
                    if alert["user_id"] == uid and alert["code"] in fresh:
                        alert["fresh"] = [fresh[alert["code"]]]
        exdiv = None
        for alert in alerts:
            points, high, low = today.get(alert["code"], ([], None, None))
            hit = reached(alert, [*points, *alert.get("fresh", [])], high, low)
            # 使用者剛好取消、改價，或別的程序已經講過時，這裡不會改到東西
            if not hit or not self.sql("UPDATE price_alerts SET hit_at = %s, hit_price = %s, hit_how = %s WHERE id = %s AND hit_at IS NULL AND price = %s RETURNING id",
                                       (*hit, alert["id"], alert["price"]), fetch=True):
                continue
            if exdiv is None:
                exdiv = self.exdiv(now.date())
            hits.setdefault(alert["user_id"], []).append(
                {**alert, "hit_at": hit[0], "hit_price": hit[1], "hit_how": hit[2], "exdiv": alert["side"] == "down" and alert["code"] in exdiv})
        sent = 0
        for uid, mine in hits.items():
            if self.quiet(uid):        # 靜音時段只留在通知台
                continue
            try:
                self.push(uid, *messages(mine))
                sent += 1
            except Exception as exc:
                print(f"❌ 價格提醒送出失敗：{type(exc).__name__}", flush=True)
        return f"價格提醒：看了 {len(codes)} 檔，{sum(map(len, hits.values()))} 個到價，送出 {sent} 則"


def create_blueprint(service, *, login, same_origin, reply, normalize, name_of, reach):
    """K 線上那塊用的一個網址：GET 讀這檔的提醒，POST 新增、改價、刪除。"""
    from flask import Blueprint, abort, request
    blueprint = Blueprint("price_alerts", __name__)

    def listed(uid, code, **more):
        rows = [{key: row[key] for key in ("id", "price", "side")} for row in service.rows(uid, code)]
        return reply({"ok": True, "items": rows, "live": bool(service.live(uid)), "reach": bool(reach(uid)), **more})

    @blueprint.route("/web/api/price-alerts", methods=["GET", "POST"])
    @login
    def price_alerts(uid):
        data = request.args
        if request.method == "POST":
            if not same_origin():
                abort(403)
            data = request.get_json(silent=True)
            data = data if isinstance(data, dict) else {}
        try:
            alert_id = int(data.get("id") or 0)
        except (TypeError, ValueError):
            alert_id = 0
        if request.method == "POST" and data.get("remove"):
            service.remove(uid, alert_id)
            return reply({"ok": True})
        code = normalize(str(data.get("code") or ""))
        if not code:
            return reply({"ok": False, "error": "股票代號不正確。"}, 400)
        if request.method == "GET":
            return listed(uid, code)
        try:
            price = float(data.get("price"))
        except (TypeError, ValueError):
            price = 0.0
        try:
            error, saved = service.save(uid, code, name_of(code), price, alert_id or None)
        except Exception as exc:
            print(f"⚠️ 價格提醒存檔失敗 {code}: {type(exc).__name__}", flush=True)
            error, saved = "沒有存成功，請再按一次。", None
        return reply({"ok": False, "error": error}, 409) if error else listed(uid, code, saved=saved, name=name_of(code))

    return blueprint
