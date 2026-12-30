"""除權息提醒、配股與分割自動調整。"""
import demo_mode
import requests
import threading
import time
from company_stores import _company_event_store, _exdiv_schedule
from datetime import date, timedelta
from db_core import get_db_connection, release_db_connection
from flask import make_response
from leaderboard_data import clear_leaderboard_cache
from push_pages import _web_push_event_prefs
from push_service import _web_push_subscriptions, send_web_push
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from tw_calendar import is_twse_trading_day, taiwan_now, taiwan_today
from user_accounts import is_user_quiet_hours
from web_app import app, web_login_required


_COMPANY_EVENTS_JOB = {"at": 0.0, "running": False}


@app.get("/web/api/exdiv-upcoming")
@web_login_required
def web_exdiv_upcoming(uid):
    """持股頁「即將除權息」卡：只列自己的持股；沒有就回空白。"""
    import exdividend
    body = ""
    try:
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT code, SUM(shares) FROM positions WHERE user_id = %s GROUP BY code HAVING SUM(shares) > 0",
                        (str(uid),))
            holdings = {str(code): int(shares) for code, shares in cur.fetchall()}
            if uid == demo_mode.UID:
                holdings = {row["code"]: row["shares"] for row in demo_mode.positions()}
            conn.rollback()
            cur.close()
        finally:
            release_db_connection(conn)
        if holdings:
            today = taiwan_today()
            body = exdividend.render_card(exdividend.upcoming_for_positions(_exdiv_schedule(saved_first=True), holdings, today), today)
    except Exception as exc:
        print("⚠️ 即將除權息讀取失敗：%s" % type(exc).__name__, flush=True)
    response = make_response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _holding_event_users(codes):
    """{代號: {使用者: 股數}}：只算真的持有的人；自選股的事件留在通知中心，不推播。"""
    if not codes:
        return {}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT code, user_id, SUM(shares) FROM positions WHERE code = ANY(%s) AND shares > 0 GROUP BY code, user_id",
                    (list(codes),))
        rows = cur.fetchall()
        conn.rollback()
        cur.close()
    finally:
        release_db_connection(conn)
    out = {}
    for code, user, shares in rows:
        out.setdefault(str(code), {})[str(user)] = int(shares)
    return out

def _push_holding_events(events):
    """把持股的除權息提醒推給有開開關的人；同一次有好幾則就合成一則。"""
    import company_events
    today = taiwan_today()
    worth = [e for e in events if e.get("kind") == "exdiv"]
    if not worth:
        return 0
    holders = _holding_event_users({e["code"] for e in worth})
    per_user = {}
    for ev in worth:
        for user, shares in holders.get(ev["code"], {}).items():
            per_user.setdefault(user, []).append((ev, shares))
    sent = 0
    for user, items in per_user.items():
        try:
            if not _web_push_subscriptions(user) or is_user_quiet_hours(user):
                continue
            if not _web_push_event_prefs(user)["evExdiv"]:
                continue
            texts, names, first = {}, {}, None
            for ev, shares in items:
                first = first or ev
                title, body = company_events.push_text(ev, shares, today)
                texts.setdefault(title, body)
                names[title] = ev.get("name") or ev["code"]
            if len(texts) == 1:
                title, body = next(iter(texts.items()))
                sent += send_web_push(user, title, body, f"/web/stock-analysis?code={first['code']}", tag="ev-" + first["id"])
            elif texts:
                title, body = company_events.push_group([(names[t], t, b) for t, b in texts.items()])
                sent += send_web_push(user, title, body, "/web/notifications?kind=holding_events", tag="holding-events")
        except Exception as exc:
            print("⚠️ 持股事件推播失敗：%s" % type(exc).__name__, flush=True)
    return sent


def _refresh_company_events(extra_events=None):
    """晚上把明天要除權息的收進事件庫，並推播新的。第一次建庫只存不推。"""
    import company_events
    now = taiwan_now()
    today = now.date()
    events = list(extra_events or [])
    if extra_events is None and now.hour >= 18:
        try:
            import exdividend
            events += exdividend.reminder_events(_exdiv_schedule(), today, is_twse_trading_day)
        except Exception as exc:
            print("⚠️ 除權息提醒整理失敗：%s" % type(exc).__name__, flush=True)
    if not events:
        return 0
    store = _company_event_store(strict=True)
    first_build = "events" not in store  # 空的事件庫不算第一次，不然那天的提醒會漏掉
    store, added = company_events.merge(store, events, today, seen_at=now.isoformat(timespec="minutes"))
    if not added:
        return 0
    _save_shared_data_snapshot(company_events.STORE_KEY, store, data_date=today,
                               source_meta={"source": "TWSE/TPEx 除權除息預告表"})
    if first_build:
        print("✅ 持股事件庫建立：%s 筆（第一次不推播）" % len(added), flush=True)
        return 0
    return _push_holding_events(added)


def apply_official_exright(user_id, code, ex_date, ratio, label="除權", desc=None, allow_reverse=False):
    """依官方除權公告調整一位使用者的一檔持股；同一除權日只做一次，整段在同一個交易裡。

    回傳 (before, after)；沒做任何事回 None。已手動套用過（近 20 天有除權調整紀錄）、
    管理員補正過、或已自動套用過的都跳過，避免重複加股。
    """
    import exright_auto
    user_id, code = str(user_id).strip(), str(code).strip()
    exday = date.fromisoformat(str(ex_date)[:10])
    rate = round(float(ratio), 6)
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM exright_auto_applied WHERE user_id=%s AND code=%s AND ex_date=%s LIMIT 1",
                    (user_id, code, exday))
        if cur.fetchone():
            conn.rollback(); cur.close()
            return None
        cur.execute("SELECT 1 FROM exright_manual_adjustments WHERE user_id=%s AND code=%s AND ex_date=%s LIMIT 1",
                    (user_id, code, exday))
        if cur.fetchone():
            conn.rollback(); cur.close()
            return None
        cur.execute("""SELECT 1 FROM position_change_logs WHERE user_id=%s AND code=%s AND source='exright'
                       AND trade_date >= %s LIMIT 1""", (user_id, code, exday - timedelta(days=20)))
        if cur.fetchone():
            conn.rollback(); cur.close()
            return None
        cur.execute("""SELECT id, shares, cost, bought_on FROM positions
                       WHERE user_id=%s AND code=%s AND COALESCE(shares,0) > 0 ORDER BY id FOR UPDATE""",
                    (user_id, code))
        plan, before, after = exright_auto.plan_lots(cur.fetchall(), exday, rate, allow_reverse=allow_reverse)
        if not plan:
            conn.rollback(); cur.close()
            return None
        for lot_id, shares, cost, new_shares, new_cost in plan:
            cur.execute("UPDATE positions SET shares=%s, cost=%s, "
                        "note = COALESCE(note || ' / ', '') || %s WHERE id=%s",
                        (new_shares, new_cost,
                         f"{label}自動調整 {shares}股@{cost:.2f}→{new_shares}股@{new_cost:.2f}", lot_id))
        cur.execute("""INSERT INTO position_change_logs
                         (user_id, code, action, shares_delta, trade_price, trade_date, note, source)
                       VALUES (%s, %s, 'add', %s, NULL, %s, %s, 'exright')""",
                    (user_id, code, after - before, exday,
                     f"{label}自動調整（官方公告）：{desc or '1 股變 %.4f 股' % rate}（{before:,} → {after:,} 股，畸零股捨去，總成本不變）"))
        cur.execute("INSERT INTO exright_auto_applied (user_id, code, ex_date, ratio) VALUES (%s,%s,%s,%s) "
                    "ON CONFLICT DO NOTHING", (user_id, code, exday, round(rate, 4)))
        conn.commit()
        cur.close()
        return before, after
    except Exception:
        conn.rollback()
        raise
    finally:
        release_db_connection(conn)


def _run_official_exrights(schedule=None):
    """記下官方配股公告；除權日到了就幫除權前買進的持股自動調股數，並推播通知本人。"""
    import exright_auto
    now = taiwan_now()
    today = now.date()
    snap = _load_shared_data_snapshot(exright_auto.STORE_KEY)
    store = (snap or {}).get("payload") if isinstance(snap, dict) else None
    store = store if isinstance(store, dict) else {}
    if schedule is None:
        schedule = _exdiv_schedule()
    store, changed = exright_auto.remember(store, schedule, now.isoformat(timespec="minutes"))
    pruned = exright_auto.prune(store, today)
    if changed or len(pruned.get("events", {})) != len(store.get("events", {})):
        _save_shared_data_snapshot(exright_auto.STORE_KEY, pruned, data_date=today,
                                   source_meta={"source": "TWSE TWT48U / TPEx 除權預告"})
    applied = []
    for ev in exright_auto.due(pruned, today):
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT user_id FROM positions WHERE code=%s AND shares > 0", (ev["code"],))
            users = [str(r[0]) for r in cur.fetchall()]
            conn.rollback()
            cur.close()
        finally:
            release_db_connection(conn)
        for user in users:
            try:
                result = apply_official_exright(user, ev["code"], ev["ex_date"], exright_auto.ratio_of(ev))
            except Exception as exc:
                print("⚠️ 除權自動調整失敗 %s：%s" % (ev["code"], type(exc).__name__), flush=True)
                continue
            if not result:
                continue
            applied.append((user, ev, result))
            print("✅ 除權自動調整 %s %s→%s 股" % (ev["code"], result[0], result[1]), flush=True)
            try:
                if _web_push_subscriptions(user) and _web_push_event_prefs(user).get("evExdiv", True):
                    title, body = exright_auto.push_text(ev, *result)
                    send_web_push(user, title, body, "/web/positions", tag="exright-%s-%s" % (ev["code"], ev["ex_date"]))
            except Exception as exc:
                print("⚠️ 除權調整推播失敗：%s" % type(exc).__name__, flush=True)
    if applied:
        clear_leaderboard_cache(refresh=False)
    return applied


def _run_official_splits(events=None):
    """官方「ETF 分割／反分割」「變更面額」預告：恢復買賣日到了，幫之前買進的持股自動調股數並通知本人。"""
    import split_auto
    now = taiwan_now()
    today = now.date()
    snap = _load_shared_data_snapshot(split_auto.STORE_KEY)
    store = (snap or {}).get("payload") if isinstance(snap, dict) else None
    store = store if isinstance(store, dict) else {}
    if events is None:
        events = split_auto.fetch_upcoming(requests)
    store, changed = split_auto.remember(store, events, now.isoformat(timespec="minutes"))
    pruned = split_auto.prune(store, today)
    if changed or len(pruned.get("events", {})) != len(store.get("events", {})):
        _save_shared_data_snapshot(split_auto.STORE_KEY, pruned, data_date=today,
                                   source_meta={"source": "TWSE 分割／變更面額預告表"})
    applied = []
    for ev in split_auto.due(pruned, today):
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT user_id FROM positions WHERE code=%s AND shares > 0", (ev["code"],))
            users = [str(r[0]) for r in cur.fetchall()]
            conn.rollback()
            cur.close()
        finally:
            release_db_connection(conn)
        for user in users:
            try:
                result = apply_official_exright(user, ev["code"], ev["ex_date"], ev["ratio"],
                                                label=ev.get("kind") or "分割",
                                                desc=split_auto.ratio_text(float(ev["ratio"])),
                                                allow_reverse=True)
            except Exception as exc:
                print("⚠️ 分割自動調整失敗 %s：%s" % (ev["code"], type(exc).__name__), flush=True)
                continue
            if not result:
                continue
            applied.append((user, ev, result))
            print("✅ %s自動調整 %s %s→%s 股" % (ev.get("kind"), ev["code"], result[0], result[1]), flush=True)
            try:
                if _web_push_subscriptions(user) and _web_push_event_prefs(user).get("evExdiv", True):
                    title, body = split_auto.push_text(ev, *result)
                    send_web_push(user, title, body, "/web/positions", tag="split-%s-%s" % (ev["code"], ev["ex_date"]))
            except Exception as exc:
                print("⚠️ 分割調整推播失敗：%s" % type(exc).__name__, flush=True)
    if applied:
        clear_leaderboard_cache(refresh=False)
    return applied


def _queue_company_events(now):
    if not (7 <= now.hour < 23) or _COMPANY_EVENTS_JOB["running"]:
        return
    if time.time() - _COMPANY_EVENTS_JOB["at"] < 20 * 60:
        return
    _COMPANY_EVENTS_JOB.update(at=time.time(), running=True)

    def run():
        try:
            _refresh_company_events()
        except Exception as exc:
            print("⚠️ 除權息提醒更新失敗：%s" % type(exc).__name__, flush=True)
        try:
            _run_official_exrights()
        except Exception as exc:
            print("⚠️ 除權自動調整檢查失敗：%s" % type(exc).__name__, flush=True)
        try:
            _run_official_splits()
        except Exception as exc:
            print("⚠️ 分割自動調整檢查失敗：%s" % type(exc).__name__, flush=True)
        finally:
            _COMPANY_EVENTS_JOB["running"] = False

    threading.Thread(target=run, name="company-events", daemon=True).start()
