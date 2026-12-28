"""手機通知的訂閱與設定。"""
import app_installs
import line_link as _line_link
import re
import threading
import web_push as _web_push
from db_core import get_db_connection, release_db_connection
from flask import abort, jsonify, make_response, request
from push_service import (
    _web_push_endpoint_allowed, _web_push_forget, _web_push_line_too, _web_push_private_key,
    _web_push_subscriptions, send_web_push,
)
from tw_calendar import taiwan_now
from user_accounts import _line_chat_id, get_quiet_hours, is_admin, is_user_quiet_hours, set_push_flags
from web_app import app, web_login_required



def _same_origin_json_post():
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return False
    return request.is_json


def _push_json(data, status=200):
    resp = make_response(jsonify(data), status)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/web/api/app-install", methods=["GET", "POST"])
@web_login_required
def web_app_install(uid):
    """GET：這個帳號真的加入主畫面了嗎。POST：從主畫面打開，或 Android 安裝完成時回報。"""
    event = ""
    if request.method == "POST":
        if not _same_origin_json_post():
            abort(403)
        event = str((request.get_json(silent=True) or {}).get("event") or "")
        if event not in app_installs.EVENTS:
            abort(400)
    conn = get_db_connection()
    try:
        if event:
            app_installs.record(conn, uid, event, app_installs.platform_of(request.user_agent.string))
            return _push_json({"ok": True, "installed": True})
        return _push_json({"ok": True, "installed": app_installs.is_installed(conn, uid)})
    except Exception as exc:
        conn.rollback()
        print(f"加入主畫面狀態存取失敗：{type(exc).__name__}", flush=True)
        return _push_json({"ok": False}, 500)
    finally:
        release_db_connection(conn)


def _admin_app_installs():
    """讀取失敗回 None，畫面要寫「讀不到」而不是當成沒人安裝。"""
    conn = get_db_connection()
    try:
        return app_installs.all_installs(conn)
    except Exception as exc:
        conn.rollback()
        print(f"加入主畫面名單讀取失敗：{type(exc).__name__}", flush=True)
        return None
    finally:
        release_db_connection(conn)


@app.route("/web/api/push/config")
@web_login_required
def web_push_config(uid):
    try:
        public_key = _web_push.vapid_public_key_b64(_web_push_private_key())
    except Exception as exc:
        print(f"⚠️ App 推播金鑰讀取失敗：{type(exc).__name__}", flush=True)
        return _push_json({"ok": False}, 503)
    admin = bool(is_admin(uid))
    daily, anomaly = _web_push_type_prefs(uid)
    quiet_on, quiet_start, quiet_end = get_quiet_hours(uid)
    return _push_json({"ok": True, "publicKey": public_key,
                       "devices": len(_web_push_subscriptions(uid)), "chosen": _web_push_prefs_saved(uid),
                       "daily": daily, "anomaly": anomaly, "swing": str(uid) in _swing_push_users([uid]),
                       "monthly": str(uid) in _swing_push_users([uid], "monthly"),
                       "trim": str(uid) in _swing_push_users([uid], "trim"), **_web_push_event_prefs(uid),
                       "quiet": bool(quiet_on), "quietStart": int(quiet_start), "quietEnd": int(quiet_end),
                       "canChooseLine": admin,
                       "lineToo": _web_push_line_too(uid) if admin else False,
                       **_notify_channel_state(uid)})


@app.route("/web/api/push/invite")
@web_login_required
def web_push_invite(uid):
    """詢問卡片要的東西。登入後要馬上跳出來，所以只查一次，不像設定頁的 config 查十幾次。"""
    kinds = {"anomaly": "anomaly", "swing": "swing", "monthly": "monthly", "trim": "trim", **_EV_PUSH_COLUMNS}
    conn = None
    try:
        public_key = _web_push.vapid_public_key_b64(_web_push_private_key())
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT (SELECT COUNT(*) FROM web_push_subscriptions WHERE user_id = %s), p.user_id IS NOT NULL, "
                    + ", ".join(f"p.{column}" for column in kinds.values())
                    + " FROM (SELECT 1) one LEFT JOIN web_push_prefs p ON p.user_id = %s", (str(uid), str(uid)))
        devices, chosen, *ticks = cur.fetchone()
        cur.close()
        installed = app_installs.is_installed(conn, uid)
    except Exception as exc:
        print(f"⚠️ 通知詢問卡片讀取失敗：{type(exc).__name__}", flush=True)
        return _push_json({"ok": False}, 503)
    finally:
        if conn is not None:
            conn.rollback()
            release_db_connection(conn)
    prefs = dict(zip(kinds, ticks))
    # 沒選過波段這三種的，只有管理員算開著（和 _swing_push_users 一樣）。
    return _push_json({"ok": True, "publicKey": public_key, "devices": int(devices), "chosen": bool(chosen), "installed": bool(installed),
                       **{kind: is_admin(uid) if on is None and kind in ("swing", "monthly", "trim") else bool(on) for kind, on in prefs.items()}})


def _notify_channel_state(uid):
    """設定頁「通知」區要標每種提醒走 App 還是 LINE：LINE 有沒有連上、LINE 端的開關。"""
    state = {"lineLinked": bool(_line_chat_id(uid)), "lineNative": _line_link.is_line_native(uid),
             "lineDaily": False, "lineRequested": False, "lineAnomaly": False,
             "taiexApproved": False, "taiex": False}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COALESCE(notify,FALSE), COALESCE(requested,FALSE), COALESCE(anomaly_notify,FALSE) "
                    "FROM users WHERE user_id = %s", (str(uid),))
        row = cur.fetchone()
        if row:
            state.update(lineDaily=bool(row[0]), lineRequested=bool(row[1]), lineAnomaly=bool(row[2]))
        conn.rollback()
        try:
            cur.execute("SELECT enabled, approved FROM taiex_reduction_subscriptions WHERE user_id = %s", (str(uid),))
            row = cur.fetchone()
            if row and row[1]:
                state.update(taiexApproved=True, taiex=bool(row[0]))
        except Exception:
            pass  # 還沒建過月線提醒的表＝沒有權限
        conn.rollback()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 讀取通知管道失敗：{type(exc).__name__}", flush=True)
    finally:
        release_db_connection(conn)
    return state

_EV_PUSH_COLUMNS = {"evExdiv": "ev_exdiv", "evMaterial": "ev_material",
                    "evConference": "ev_conference", "evInsider": "ev_insider"}


def _web_push_event_prefs(user_id):
    """持股事件四個推播開關；沒設定過時都是開。"""
    defaults = {key: True for key in _EV_PUSH_COLUMNS}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT ev_exdiv, ev_material, ev_conference, ev_insider FROM web_push_prefs WHERE user_id = %s",
                    (str(user_id),))
        row = cur.fetchone()
        conn.rollback()
        cur.close()
        return dict(zip(_EV_PUSH_COLUMNS, map(bool, row))) if row else defaults
    except Exception:
        conn.rollback()
        return defaults
    finally:
        release_db_connection(conn)


def _swing_push_users(only=None, column="swing"):
    """開著波段買賣（column="monthly" 是每月換）通知的人；沒選過的只算管理員。only 有給就只看這幾位，沒給就看所有開了 App 通知的人。"""
    if column not in ("swing", "monthly", "trim"):
        raise ValueError(column)
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT u.user_id, p.{column} FROM (SELECT unnest(%s::text[]) AS user_id) u "
                    "LEFT JOIN web_push_prefs p ON p.user_id = u.user_id" if only else
                    f"SELECT u.user_id, p.{column} FROM (SELECT DISTINCT user_id FROM web_push_subscriptions) u "
                    "LEFT JOIN web_push_prefs p ON p.user_id = u.user_id", ([str(u) for u in only],) if only else None)
        rows = cur.fetchall()
        conn.rollback()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 讀取波段通知開關失敗：{type(exc).__name__}", flush=True)
        return []
    finally:
        release_db_connection(conn)
    return [user for user, on in rows if (is_admin(user) if on is None else on)]


def _push_swing_news(news):
    """波段出現買賣訊號或大盤轉強轉弱，推到手機；通知台那一份已經存在清單裡。"""
    import swing_list
    if not news:
        return 0
    title, body = swing_list.push_text(news)
    sent = 0
    for user in _swing_push_users():
        try:
            if not is_user_quiet_hours(user):
                sent += send_web_push(user, title, body, "/web/workbench?tab=波段", tag="swing-" + news[0]["day"], urgency="high")
        except Exception as exc:
            print(f"⚠️ 波段通知失敗：{type(exc).__name__}", flush=True)
    print(f"🔔 波段通知 {len(news)} 則，送到 {sent} 台裝置", flush=True)
    return sent


def _push_monthly_news(news, morning=False):
    """每月換選好股：當天晚上推一次，隔天開盤前再提醒一次。"""
    import monthly_list
    if not news:
        return 0
    title, body = monthly_list.push_text(news, morning)
    sent = 0
    for user in _swing_push_users(column="monthly"):
        try:
            if not is_user_quiet_hours(user):
                sent += send_web_push(user, title, body, "/web/workbench?tab=波段&mode=month",
                                      tag=f'monthly-{news[0]["day"]}{"-am" if morning else ""}', urgency="high")
        except Exception as exc:
            print(f"⚠️ 每月換通知失敗：{type(exc).__name__}", flush=True)
    print(f"🔔 每月換通知 {len(news)} 則，送到 {sent} 台裝置", flush=True)
    return sent


def _web_push_prefs_saved(user_id):
    """這個帳號選過要收哪些通知了嗎；沒選過的，詢問卡片用建議的勾選。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM web_push_prefs WHERE user_id = %s", (str(user_id),))
        saved = cur.fetchone() is not None
        cur.close()
        return saved
    except Exception:
        return False
    finally:
        conn.rollback()
        release_db_connection(conn)


def _web_push_type_prefs(user_id):
    """(每日簡報, 持股異常) 兩個 App 通知開關；沒有設定過時都是關。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT daily, anomaly FROM web_push_prefs WHERE user_id = %s", (str(user_id),))
        row = cur.fetchone()
        conn.rollback()
        cur.close()
        return (bool(row[0]), bool(row[1])) if row else (False, False)
    except Exception:
        conn.rollback()
        return (False, False)
    finally:
        release_db_connection(conn)


@app.route("/web/api/push/check", methods=["POST"])
@web_login_required
def web_push_check(uid):
    """App 打開時問：這台的登記伺服器還有沒有。known=有、missing=沒有、other=登記在別的帳號。"""
    if not _same_origin_json_post():
        abort(403)
    data = request.get_json(silent=True)
    endpoint = str((data if isinstance(data, dict) else {}).get("endpoint") or "")
    state = "missing"
    try:
        public_key = _web_push.vapid_public_key_b64(_web_push_private_key())
        if endpoint:
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute("SELECT user_id FROM web_push_subscriptions WHERE endpoint = %s", (endpoint,))
                row = cur.fetchone()
                cur.close()
            finally:
                conn.rollback()
                release_db_connection(conn)
            if row:
                state = "known" if str(row[0]) == str(uid) else "other"
    except Exception as exc:
        print(f"⚠️ App 推播登記檢查失敗：{type(exc).__name__}", flush=True)
        return _push_json({"ok": False}, 503)
    return _push_json({"ok": True, "state": state, "publicKey": public_key})


@app.route("/web/api/push/subscribe", methods=["POST"])
@web_login_required
def web_push_subscribe(uid):
    if not _same_origin_json_post():
        abort(403)
    data = request.get_json(silent=True) or {}
    sub = data.get("subscription") or {}
    replaces = str(data.get("replaces") or "")  # 同一台手機的舊登記，換新時一起刪掉
    endpoint = str(sub.get("endpoint") or "")
    keys = sub.get("keys") or {}
    p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
    if not _web_push_endpoint_allowed(endpoint):
        return _push_json({"ok": False, "error": "不支援的推播服務"}, 400)
    try:
        if len(_web_push.b64url_decode(p256dh)) != 65 or len(_web_push.b64url_decode(auth)) < 16:
            raise ValueError
    except Exception:
        return _push_json({"ok": False, "error": "訂閱資料不完整"}, 400)
    device = str(request.headers.get("User-Agent") or "")[:160]
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO web_push_subscriptions (endpoint, user_id, p256dh, auth, device)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (endpoint) DO UPDATE
              SET user_id = EXCLUDED.user_id, p256dh = EXCLUDED.p256dh,
                  auth = EXCLUDED.auth, device = EXCLUDED.device
        """, (endpoint, uid, p256dh, auth, device))
        if replaces and replaces != endpoint:
            cur.execute("DELETE FROM web_push_subscriptions WHERE endpoint = %s AND user_id = %s", (replaces, uid))
        # 第一次開啟推播時，每日簡報與持股異常預設打開；之後尊重使用者自己的選擇。
        cur.execute("""
            INSERT INTO web_push_prefs (user_id, daily, anomaly) VALUES (%s, TRUE, TRUE)
            ON CONFLICT (user_id) DO NOTHING
        """, (uid,))
        conn.commit()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ App 推播訂閱失敗：{type(exc).__name__}", flush=True)
        return _push_json({"ok": False}, 500)
    finally:
        release_db_connection(conn)
    if data.get("renewed") is True:
        print("🔁 App 推播登記失效，已自動補上", flush=True)
    _web_push_forget(uid)
    return _push_json({"ok": True, "devices": len(_web_push_subscriptions(uid))})


@app.route("/web/api/push/unsubscribe", methods=["POST"])
@web_login_required
def web_push_unsubscribe(uid):
    if not _same_origin_json_post():
        abort(403)
    endpoint = str((request.get_json(silent=True) or {}).get("endpoint") or "")
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM web_push_subscriptions WHERE endpoint = %s AND user_id = %s",
                    (endpoint, uid))
        conn.commit()
        cur.close()
    except Exception:
        conn.rollback()
        return _push_json({"ok": False}, 500)
    finally:
        release_db_connection(conn)
    _web_push_forget(uid)
    return _push_json({"ok": True, "devices": len(_web_push_subscriptions(uid))})


@app.route("/web/api/push/prefs", methods=["POST"])
@web_login_required
def web_push_prefs(uid):
    """App 通知開關：每日簡報、持股異常、靜音時段人人可改；LINE 是否同時發送只有管理員能改。"""
    if not _same_origin_json_post():
        abort(403)
    data = request.get_json(silent=True) or {}
    if "lineToo" in data and not is_admin(uid):
        abort(403)
    columns = {"daily": "daily", "anomaly": "anomaly", "swing": "swing", "monthly": "monthly", "trim": "trim", "lineToo": "line_too", **_EV_PUSH_COLUMNS}
    updates = {col: bool(data[key]) for key, col in columns.items() if key in data}
    if updates:
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            names = list(updates)
            cur.execute(
                f"INSERT INTO web_push_prefs (user_id, {', '.join(names)}) "
                f"VALUES (%s, {', '.join(['%s'] * len(names))}) "
                f"ON CONFLICT (user_id) DO UPDATE SET "
                + ", ".join(f"{n} = EXCLUDED.{n}" for n in names),
                [uid] + [updates[n] for n in names])
            conn.commit()
            cur.close()
        except Exception:
            conn.rollback()
            return _push_json({"ok": False}, 500)
        finally:
            release_db_connection(conn)
        _web_push_forget(uid)
    if "quiet" in data:
        set_push_flags(uid, quiet_hours_enabled=bool(data["quiet"]))
    hours = {}
    for key, field in (("quietStart", "quiet_start"), ("quietEnd", "quiet_end")):
        if key in data:
            try:
                value = int(data[key])
            except (TypeError, ValueError):
                abort(400)
            if not 0 <= value <= 23:
                abort(400)
            hours[field] = value
    if hours:
        set_push_flags(uid, **hours)
    # 關掉就是真的不收：LINE 那一半（每日推播、異常提醒）一起關。打開只開 App 那一半，
    # LINE 每日推播仍是管理員開通制（LINE 每月額度有限）。
    if data.get("daily") is False:
        set_push_flags(uid, notify=False, requested=False)
    if data.get("anomaly") is False:
        set_push_flags(uid, anomaly_notify=False)
    if "taiex" in data:
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("UPDATE taiex_reduction_subscriptions SET enabled=%s, updated_at=NOW() "
                        "WHERE user_id=%s AND approved=TRUE", (bool(data["taiex"]), uid))
            conn.commit()
            cur.close()
        except Exception:
            conn.rollback()
            return _push_json({"ok": False}, 500)
        finally:
            release_db_connection(conn)
    return _push_json({"ok": True})


@app.route("/web/api/push/test", methods=["POST"])
@web_login_required
def web_push_test(uid):
    if not _same_origin_json_post():
        abort(403)
    now = taiwan_now().strftime("%H:%M:%S")
    sent = send_web_push(uid, "手機通知已開啟",
                         f"{now} 測試\n現在鎖上手機，一分鐘後會再來一則", "/web/notifications", "push-test")
    if sent:
        # 真正的通知多半在手機鎖著時送到，所以一分鐘後再送一則，讓使用者鎖上手機試
        timer = threading.Timer(60, send_web_push, args=(uid, "鎖定測試成功", "鎖著手機也收得到通知",
                                                         "/web/notifications", "push-test-locked"))
        timer.daemon = True
        timer.start()
    return _push_json({"ok": sent > 0, "sent": sent})


@app.route("/web/api/push/resend", methods=["POST"])
@web_login_required
def web_push_resend(uid):
    """把最近一則支撐壓力通知原樣再送一次，用來確認正式通知手機跳不跳得出來。"""
    from zone_notices import last_zone_push
    if not _same_origin_json_post():
        abort(403)
    if not _web_push_subscriptions(uid):
        return _push_json({"ok": False, "reason": "off"})
    last = last_zone_push(uid)
    if not last:
        return _push_json({"ok": False, "reason": "none"})
    title, body, url, tag = last
    # 換一個標籤，才不會被當成更新手機上原本那則而不出聲；晚十秒送，讓使用者來得及鎖上手機
    timer = threading.Timer(10, send_web_push, args=(uid, title, body, url, f"{tag}-again-{taiwan_now():%H%M%S}"))
    timer.daemon = True
    timer.start()
    return _push_json({"ok": True, "title": title})


@app.route("/web/api/push/receipt", methods=["POST"])
@web_login_required
def web_push_receipt(uid):
    """手機收到推播後的回條，只寫日誌：蘋果收下但手機沒跳出來時，用這行判斷卡在哪。"""
    if not _same_origin_json_post():
        abort(403)
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    tag = re.sub(r"[^\w-]", "", str(data.get("tag") or ""))[:64]
    permission = data.get("permission") if data.get("permission") in ("granted", "denied", "default") else "不明"
    print(f"📬 App 推播回條 {tag or '-'}：{'已顯示' if data.get('shown') is True else '顯示失敗'}，權限 {permission}", flush=True)
    return _push_json({"ok": True})
