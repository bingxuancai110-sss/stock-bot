"""套牢區通知。"""
import requests
import threading
import time
from company_stores import _exdiv_schedule
from datetime import timedelta
from db_core import get_db_connection, release_db_connection
from flask import abort, request
from institutional_flows import _HotRankDayStore
from line_links import _line_alert
from push_pages import _push_json, _same_origin_json_post
from push_service import _push_line_with_retry, _web_push_subscriptions
from stock_quotes import normalize_code
from trade_charts import _cost_card
from tw_calendar import _is_taiwan_intraday_window, is_twse_trading_day, taiwan_now, taiwan_today
from user_accounts import _alert_lines, _line_chat_id, is_user_quiet_hours
from web_app import app, web_login_required



@app.route("/web/api/chip-bins")
@web_login_required
def web_chip_bins(uid):
    """「大家的成本在哪」：點開才算，要抓那一檔十年日線。算法見 cost_basis.py。"""
    import cost_basis
    import zone_alerts
    code = normalize_code(request.args.get("code", ""))
    if not code:
        return '<div class="sub">股票代號不正確。</div>'
    try:
        body, _block, name = _cost_card(code)
    except Exception as exc:
        print(f"❌ 成本分布失敗 {code}: {exc}")
        return '<div class="sub">成本分布暫時無法計算，請稍後再試。</div>'
    try:
        mine = next((alert for alert in _zone_alert_rows(uid) if alert["code"] == code), None)
        button = zone_alerts.button(code, name, mine, _zone_reach(uid))
    except Exception as exc:
        print(f"⚠️ 支撐壓力提醒狀態讀取失敗：{type(exc).__name__}", flush=True)
        button = ""
    return body.replace(cost_basis.BUTTON_SLOT, button)

# ───────── 支撐壓力提醒（判斷和文案在 zone_alerts.py） ─────────
_ZONE_COLUMNS = ("user_id", "code", "name", "state", "low", "high", "stop", "level_day", "touched_on", "checked_on", "resolved_on", "trail")

_ZONE_LOCK = threading.Lock()

_ZONE_REFRESH = 6   # 一輪最多重找幾檔價位：每檔要抓十年日線，分幾輪做完


def _zone_sql(sql, args=(), fetch=False):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(sql, args)
        rows = cur.fetchall() if fetch else cur.rowcount
        conn.commit()
        cur.close()
        return rows
    except Exception:
        conn.rollback()
        raise
    finally:
        release_db_connection(conn)


def _zone_alert_rows(uid=None):
    where = " WHERE user_id = %s" if uid is not None else ""
    rows = _zone_sql(f"SELECT {', '.join(_ZONE_COLUMNS)} FROM zone_alerts{where} ORDER BY created_at DESC",
                     (str(uid),) if uid is not None else (), fetch=True)
    return [dict(zip(_ZONE_COLUMNS, row)) for row in rows]


def _zone_alerts_of(uid):
    """通知台最上面那塊；讀不到就先不顯示，不影響其他通知。"""
    try:
        return _zone_alert_rows(uid)
    except Exception as exc:
        print(f"⚠️ 支撐壓力提醒清單讀取失敗：{type(exc).__name__}", flush=True)
        return []


def _zone_reach(uid):
    """手機收不收得到：有開 App 通知，或帳號連著 LINE。"""
    return bool(_web_push_subscriptions(uid) or _line_chat_id(uid))


def last_zone_push(uid):
    """最近七天最後一則支撐壓力通知的 (標題, 內文, 網址, 標籤)，和當時送到手機的一樣；沒有就回 None。"""
    import zone_alerts
    rows = _zone_sql("SELECT code, name, kind, price, high, stop FROM zone_alert_events WHERE user_id = %s AND day >= %s "
                     "ORDER BY id DESC LIMIT 1", (str(uid), taiwan_today() - timedelta(days=7)), fetch=True)
    if not rows:
        return None
    event = dict(zip(("code", "name", "kind", "price", "high", "stop"), rows[0]))
    title, body, codes, kind = zone_alerts.messages([event])[0]
    return title, body, zone_alerts.link(codes[0]), f"zone-{codes[0]}-{kind}"


def _zone_said_today(day):
    """今天已經講過支撐壓力的 {(使用者, 代號, 方向)}。"""
    import zone_alerts
    try:
        rows = _zone_sql("SELECT user_id, code, kind FROM zone_alert_events WHERE day = %s", (day,), fetch=True)
    except Exception:
        return set()
    return {(str(uid), code, zone_alerts.SIDE[kind]) for uid, code, kind in rows}


def _zone_set(alert, **changes):
    """改一筆提醒；使用者剛好取消時不會改到東西，回 False。"""
    alert.update(changes)
    return bool(_zone_sql(f"UPDATE zone_alerts SET {', '.join(key + ' = %s' for key in changes)} WHERE user_id = %s AND code = %s",
                          (*changes.values(), alert["user_id"], alert["code"])))


@app.route("/web/api/zone-alert", methods=["POST"])
@web_login_required
def web_zone_alert(uid):
    """把一檔加入或移出支撐壓力提醒。"""
    import zone_alerts
    if not _same_origin_json_post():
        abort(403)
    data = request.get_json(silent=True) or {}
    code = normalize_code(str(data.get("code") or ""))
    if not code:
        return _push_json({"ok": False, "error": "股票代號不正確。"}, 400)
    if not data.get("on"):
        _zone_sql("DELETE FROM zone_alerts WHERE user_id = %s AND code = %s", (str(uid), code))
        return _push_json({"ok": True, "on": False, "note": zone_alerts.note(None, True)})
    mine = _zone_alert_rows(uid)
    if len(mine) >= zone_alerts.LIMIT and all(alert["code"] != code for alert in mine):
        return _push_json({"ok": False, "error": f"最多同時等 {zone_alerts.LIMIT} 檔，先到通知台取消幾檔。"}, 409)
    try:
        # 剛剛才看過這張卡片，用同一份，存的價位和畫面上一樣。
        _body, block, name = _cost_card(code, max_age=1800)
    except Exception as exc:
        print(f"⚠️ 支撐壓力提醒加入失敗 {code}: {type(exc).__name__}", flush=True)
        block = False
    if block is False:
        return _push_json({"ok": False, "error": "暫時算不出這檔的支撐壓力，請稍後再試。"}, 503)
    first = zone_alerts.first_state(block, taiwan_today())
    _zone_sql(f"""INSERT INTO zone_alerts (user_id, code, name, {', '.join(first)}) VALUES (%s, %s, %s, {', '.join(['%s'] * len(first))})
                  ON CONFLICT (user_id, code) DO NOTHING""", (str(uid), code, str(name), *first.values()))
    saved = next((alert for alert in mine if alert["code"] == code), first)
    return _push_json({"ok": True, "on": True, "note": zone_alerts.note(saved, _zone_reach(uid))})


def _official_closes(day):
    """官方收盤價 {代號: 收盤}；上市上櫃都公布了才有，還沒公布回空的，下一輪再看。"""
    import hot_rank
    try:
        rows = hot_rank._get_day(day, requests, _HotRankDayStore())
    except Exception as exc:
        print(f"支撐壓力提醒：收盤價還沒齊（{type(exc).__name__}）", flush=True)
        return {}
    return {code: row["close"] for code, row in rows.items()}


def push_zone_alerts():
    """支撐壓力提醒：盤中看有沒有碰到壓力或跌破停損，收盤後看站上還是跌破。"""
    if not _ZONE_LOCK.acquire(blocking=False):
        return "支撐壓力提醒：上一輪還沒跑完"
    try:
        return _push_zone_alerts()
    finally:
        _ZONE_LOCK.release()

_ZONE_CLOSE = {"at": 0.0}


def _queue_zone_close(now):
    """收盤後 14:00 起每 10 分鐘看一次，官方收盤價一公布就知道有沒有結果；看完的不會重講。"""
    if not 14 <= now.hour < 22 or time.time() - _ZONE_CLOSE["at"] < 600 or not is_twse_trading_day(now.date()):
        return
    _ZONE_CLOSE["at"] = time.time()

    def run():
        try:
            print(push_zone_alerts(), flush=True)
        except Exception as exc:
            print(f"⚠️ 支撐壓力收盤檢查失敗：{type(exc).__name__}: {exc}", flush=True)

    threading.Thread(target=run, name="zone-close", daemon=True).start()


def _push_zone_alerts():
    import zone_alerts
    from exdividend import previous_trading_day
    day, now = taiwan_today(), taiwan_now()
    if not is_twse_trading_day(day):
        return "支撐壓力提醒：今天休市"
    alerts = _zone_alert_rows()
    if not alerts:
        return "支撐壓力提醒：沒有人在等"
    intraday, events = _is_taiwan_intraday_window(), []
    if not intraday and now.hour < 14:
        return "支撐壓力提醒：等收盤價"
    codes = {alert["code"] for alert in alerts}
    exdiv = {item["code"]: item for item in _exdiv_schedule(saved_first=True) if item.get("ex_date") == day.isoformat()}
    lines = _alert_lines(codes, 60, day) if intraday else {}
    priced = lambda alert: alert["state"] != "rest" and (alert["high"] is not None or alert["stop"] is not None)
    waiting_close = any(priced(alert) and alert["checked_on"] != day for alert in alerts)
    closes = _official_closes(day) if not intraday and waiting_close else {}
    yesterday = previous_trading_day(day, is_twse_trading_day)

    def happened(alert, kind, price, on):
        events.append({**{key: alert[key] for key in ("user_id", "code", "name", "high", "stop")}, "kind": kind, "price": price, "day": on})

    def waited(since, until):
        return sum(is_twse_trading_day(since + timedelta(days=n)) for n in range(1, (until - since).days + 1))

    # 一、有價位的：看收盤。盤中順便補看昨天，免得昨天收盤後的排程沒跑到。
    for alert in alerts:
        if not priced(alert):
            continue
        line = lines.get(alert["code"])
        on, price = (yesterday, line and line["prev"]) if intraday else (day, closes.get(alert["code"]))
        if price and alert["level_day"] <= on and (alert["checked_on"] is None or alert["checked_on"] < on) and not (intraday and alert["code"] in exdiv):
            result = zone_alerts.outcome(alert, price, waited(alert["level_day"], on))
            shown = dict(alert)
            if not result:
                _zone_set(alert, checked_on=on, stop=zone_alerts.raised(alert, price))
            elif _zone_set(alert, state="rest" if result == "failed" else "watch", low=None, high=None, stop=None, level_day=None, touched_on=None,
                           checked_on=None, resolved_on=alert["resolved_on"] if result == "expired" else on):
                if result != "expired":
                    happened(shown, result, price, on)
        # 除息當天股價會往下調同樣的金額，固定住的價位跟著調，才不會變成假的跌破。
        cash = (exdiv.get(alert["code"]) or {}).get("cash")
        if intraday and cash and priced(alert) and alert["level_day"] != day:
            _zone_set(alert, level_day=day, **{key: alert[key] and alert[key] - cash for key in ("low", "high", "stop")})

    # 二、還在等的：盤中看有沒有碰到壓力。沒有價位的（剛有結果、休息完）先重新找，一天找一次。
    if intraday:
        for alert in alerts:
            if alert["state"] == "rest" and zone_alerts.rested(alert, day):
                _zone_set(alert, state="watch", level_day=None)
        empty = [alert for alert in alerts if alert["state"] == "watch" and not priced(alert) and alert["level_day"] != day and alert["resolved_on"] != day]
        blocks = {}
        for code in sorted({alert["code"] for alert in empty})[:_ZONE_REFRESH]:
            try:
                blocks[code] = _cost_card(code)[1]
            except Exception as exc:
                print(f"⚠️ 支撐壓力重算失敗 {code}: {type(exc).__name__}", flush=True)
        for alert in empty:
            block = blocks.get(alert["code"], False)
            if block is not False:
                _zone_set(alert, **{**zone_alerts.first_state(block, day), "state": "watch", "touched_on": None})
        for alert in alerts:
            line = lines.get(alert["code"])
            if alert["state"] != "watch" or not line or alert["high"] is None or not zone_alerts.rested(alert, day):
                continue
            if max(point[1] for point in line["p"]) >= alert["high"] and _zone_set(alert, state="touched", touched_on=day):
                happened(alert, "touch", line["p"][-1][1], day)
        # 停損要看收盤才算數，盤中先提醒；已經站回去的不講，一天最多一次。
        said = _zone_said_today(day)
        for alert in alerts:
            line = lines.get(alert["code"])
            if (line and priced(alert) and alert["stop"] is not None and line["p"][-1][1] < alert["stop"]
                    and (str(alert["user_id"]), alert["code"], "down") not in said):
                happened(alert, "dip", line["p"][-1][1], day)

    # 三、先寫進通知台，再送手機。
    per_user = {}
    for event in events:
        _zone_sql("INSERT INTO zone_alert_events (user_id, code, name, kind, day, price, high, stop) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                  tuple(event[key] for key in ("user_id", "code", "name", "kind", "day", "price", "high", "stop")))
        per_user.setdefault(event["user_id"], []).append(event)
    sent = 0
    for uid, mine in per_user.items():
        if is_user_quiet_hours(uid):
            continue
        for title, body, hit, kind in zone_alerts.messages(mine):
            try:
                message = _line_alert(uid, title, body, zone_alerts.link(hit[0]) if len(hit) == 1 else "/web/notifications?kind=zone",
                                      f"zone-{hit[0]}-{kind}", "打開看 K 線" if len(hit) == 1 else "看每一檔")
                _push_line_with_retry(uid, message)
                sent += 1
            except Exception as exc:
                print(f"❌ 支撐壓力提醒送出失敗：{type(exc).__name__}", flush=True)
    return f"支撐壓力提醒：看了 {len(codes)} 檔，{len(events)} 件，送出 {sent} 則"
