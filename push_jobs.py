"""推播：早報、關鍵價位、排行榜結算、月線提醒。"""
import html
import line_cards
import os
import requests
import threading
from admin_pages import _leaderboard_admin_members, _leaderboard_periods_for_admin
from background_jobs import run_in_background
from company_stores import _exdiv_schedule
from datetime import date
from db_core import get_db_connection, release_db_connection
from flask import abort, jsonify, make_response, redirect, request
from futures_snapshot import _taiex_reduction_connect, _taiex_reduction_store
from institutional_flows import check_data_integrity
from leaderboard_data import build_leaderboard, clear_leaderboard_cache, save_leaderboard_rank_snapshots
from leaderboard_page import _leaderboard_settlement_periods
from line_links import _line_alert, _line_card, _line_page_url, _uses_app_push_only
from line_messages import (
    PUSH_MAX_USERS, PUSH_MONTHLY_QUOTA, _apply_line_push_quota, _leaderboard_result, _line_feature_web_url,
    build_morning_push_message, push_to_users,
)
from linebot.models import TextSendMessage
from market_index import fetch_taiex_official_close
from page_shell import render_page
from price_history import _daily_bars, _fetch_taiex_history
from push_service import DEFAULT_WEB_BASE_URL, _push_line_with_retry, line_bot_api
from review_pages import _line_try
from site_switches import _admin_feature_enabled
from taiex_reduction import (
    ReductionAlerts, push_text as push_reduction_text, render_admin as render_reduction_admin,
)
from tw_calendar import is_twse_trading_day, taiwan_now, taiwan_today
from urllib.parse import quote
from user_accounts import (
    _ALERT_LEVELS, _ALERT_LOCK, _admin_user_rows, _alert_history, _alert_holdings, _alert_lines,
    _line_chat_id, _mark_alert, _stock_name_for_digest, csrf_hidden_input, current_web_csrf_token,
    get_anomaly_notify_users, get_anomaly_user_settings, get_notify_users, is_admin, is_user_quiet_hours,
    list_users, valid_web_csrf,
)
from web_app import app, web_login_required
from zone_notices import _zone_said_today, push_zone_alerts



def add_user_to_db(user_id):
    """
    記錄使用者。順便抓 LINE 顯示名稱存起來——沒有名字的話，
    後台看到的只有一串亂碼 user_id，無法判斷要開通誰的推播。
    抓名字失敗不影響主要流程。
    """
    uid = str(user_id).strip()
    name = None
    chat_id = _line_chat_id(uid)
    try:
        # 綁了 LINE 的 Google 帳號不覆蓋原本的名稱（Email），只有 LINE 建立的帳號抓 LINE 名稱。
        if chat_id == uid:
            name = line_bot_api.get_profile(uid).display_name
    except Exception as e:
        print(f"⚠️ 取得使用者名稱失敗 {uid}: {e}")

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO users (user_id, display_name, last_seen)
            VALUES (%s, %s, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                display_name = COALESCE(EXCLUDED.display_name, users.display_name),
                last_seen = NOW()
            """,
            (uid, name)
        )
        conn.commit()
        cursor.close()
    except Exception as e:
        conn.rollback()
        print(f"❌ 新增使用者錯誤: {e}")
    finally:
        release_db_connection(conn)


def send_line_test_notification(user_id):
    """實際走 LINE push API 發送測試訊息；不計入異常額度與異常冷卻。"""
    uid = str(user_id).strip()
    if not uid:
        return False, "無效的 LINE 使用者。"
    try:
        msg = _line_card("測試通知，收到就代表正常", line_cards.message("測試通知", "通知正常", [f"{taiwan_now().strftime('%m/%d %H:%M')} 送出"]))
        _push_line_with_retry(uid, msg, reply=True)
        return True, "測試通知已發送。請確認 LINE 是否收到。"
    except Exception as exc:
        print(f"❌ LINE 測試通知失敗 {uid}: {exc}")
        return False, "測試通知發送失敗，請檢查 LINE Channel Access Token 與使用者是否仍可接收訊息。"


def build_line_notification_settings(user_id, notice=""):
    """LINE 通知設定卡；notice 是剛剛改了什麼。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT COALESCE(notify,FALSE), COALESCE(anomaly_notify,FALSE),
                             COALESCE(anomaly_daily_limit,5), COALESCE(anomaly_cooldown_minutes,60),
                             COALESCE(anomaly_s_bypass_limit,TRUE), COALESCE(quiet_hours_enabled,FALSE),
                             COALESCE(quiet_start,23), COALESCE(quiet_end,7)
                      FROM users WHERE user_id=%s""", (str(user_id),))
        row = cur.fetchone()
        cur.close()
    except Exception as exc:
        print(f"⚠️ 讀取 LINE 設定失敗 {user_id}: {exc}")
        row = None
    finally:
        release_db_connection(conn)
    if not row:
        return TextSendMessage(text="設定暫時讀不到，請稍後再試。")
    notify, anomaly, limit, cooldown, bypass, quiet, start, end = row
    rows = [("早上盤前", "開" if notify else "關", notify), ("持股提醒", "開" if anomaly else "關", anomaly),
            ("靜音時段", f"{int(start):02d}:00 到 {int(end):02d}:00" if quiet else "關", quiet)]
    # 異常額度／冷卻／S級突破屬管理者控制項；一般使用者不在設定頁暴露。
    if is_admin(user_id):
        rows += [("每日提醒上限", f"{limit} 則", True), ("提醒間隔", f"{cooldown} 分鐘", True), ("重大提醒不受上限", "是" if bypass else "否", bypass)]
    return _line_card(notice or "LINE 通知設定", line_cards.settings(
        rows, _line_page_url(user_id, "/web/settings?s=notify"), notice or "靜音 23 07、靜音關"))


def build_user_list_report():
    rows = list_users()
    if not rows:
        return "目前沒有任何使用者紀錄。"

    on = sum(1 for r in rows if r[2])
    lines = [f"👥 使用者名單（共 {len(rows)} 人，已開通 {on} 人）", "─" * 14]
    for i, (uid, name, notify, requested, anomaly_notify, anomaly_limit, anomaly_cooldown, anomaly_bypass) in enumerate(rows, start=1):
        mark = "🔔" if notify else ("📮" if requested else "　")
        anomaly = "⚡" if anomaly_notify else "▫️"
        lines.append(f"{i:>2}. {mark} {anomaly} {name}｜異常 {anomaly_limit}/日｜冷卻 {anomaly_cooldown}分｜S級{'突破' if anomaly_bypass else '不突破'}")
    lines += [
        "─" * 14,
        "🔔 已開通　📮 申請中　⚡ 異常提醒已開",
        "",
        "每日推播：開通 3／停用 3",
        "異常提醒：異常開 3／異常關 3",
    ]
    # 額度上限直接算給管理者看，不要讓他自己去記「大概九個人」
    if on > PUSH_MAX_USERS:
        lines.append(f"⚠️ 已開通 {on} 人，超過上限 {PUSH_MAX_USERS} 人")
        lines.append(f"　推播時只有前 {PUSH_MAX_USERS} 位會收到，請停用部分名額")
    else:
        lines.append(f"（免費方案每月 {PUSH_MONTHLY_QUOTA} 則，"
                     f"每人每交易日 1 則 → 上限 {PUSH_MAX_USERS} 人，"
                     f"還可開通 {PUSH_MAX_USERS - on} 人）")

    # 資料完整性：缺交易日不會報錯，統計照樣算得出來也看起來合理，
    # 只有跟券商對帳才會發現。放在這裡是因為管理者本來就會看名單，
    # 不必特地去翻 cron 紀錄才知道資料有沒有漏。
    n_days, missing, newest = check_data_integrity(30)
    lines += ["", "─" * 14, "📊 法人資料完整性（近30天）"]
    if not n_days:
        lines.append("⚠️ 完全沒有法人資料（收盤後會自動補，也可到後台手動更新）")
    else:
        lines.append(f"　已存 {n_days} 個交易日，最新 {newest}")
        if missing:
            shown = "、".join(d.strftime("%m/%d") for d in missing[:6])
            more = f" 等 {len(missing)} 天" if len(missing) > 6 else ""
            lines.append(f"　⚠️ 疑似缺 {shown}{more}")
            lines.append("　（可能是國定假日；若否，用 /backfill 回補）")
        else:
            lines.append("　✅ 區間內無缺漏")

    return "\n".join(lines)


def _alert_levels(code, prev, day):
    """這檔今天要看的價位，一天只算一次；日線和昨收對不上 (備份太舊、除權息) 就先不用。"""
    import stock_alerts
    from exdividend import previous_trading_day
    if _ALERT_LEVELS["day"] != day:
        _ALERT_LEVELS.update(day=day, levels={})
    if code not in _ALERT_LEVELS["levels"]:
        stock = _daily_bars().get(code) or {}
        rows = zip(stock.get("close_dates") or [], stock.get("closes") or [], stock.get("highs") or [], stock.get("lows") or [])
        rows = [row for row in rows if str(row[0])[:10] < day.isoformat() and all(row[1:])]
        yesterday = previous_trading_day(day, is_twse_trading_day)
        if rows and str(rows[-1][0])[:10] == previous_trading_day(yesterday, is_twse_trading_day).isoformat():
            rows.append((yesterday, prev, prev, prev))  # Yahoo 有時少給最後一天，用昨收補上
        elif rows and str(rows[-1][0])[:10] == yesterday.isoformat():
            rows[-1] = stock_alerts.settle_close(rows[-1], prev)
        levels = stock_alerts.daily_levels(rows)
        if not levels or abs(levels["prev"] / prev - 1) > .003:
            return None
        _ALERT_LEVELS["levels"][code] = levels
    return _ALERT_LEVELS["levels"][code]


def push_key_level_alerts(users=None, base_url=None):
    """持股到了該做決定的價位才通知；盤中每十分鐘看一次，收盤後再看一次收盤價。"""
    if not _ALERT_LOCK.acquire(blocking=False):
        return "持股關鍵價位：上一輪還沒跑完"
    try:
        return _push_key_level_alerts(users, base_url)
    finally:
        _ALERT_LOCK.release()


def _push_key_level_alerts(users, base_url):
    import stock_alerts
    day = taiwan_today()
    if not is_twse_trading_day(day):
        return "持股關鍵價位：今天休市"
    if not _admin_feature_enabled('line_anomaly'):
        return "持股關鍵價位：目前已由管理員關閉"
    users = [str(uid) for uid in (users if users is not None else get_anomaly_notify_users()) if not is_user_quiet_hours(uid)]
    holdings = {uid: held for uid, held in _alert_holdings(users).items() if held}
    if not holdings:
        return "持股關鍵價位：沒有要看的持股"
    # 除權息當天股價本來就會往下調，不是跌破
    adjusted = {item["code"] for item in _exdiv_schedule(saved_first=True) if item.get("ex_date") == day.isoformat()}
    lines = _alert_lines({code for held in holdings.values() for code in held} - adjusted, 60, day)
    levels = {code: found for code, line in lines.items() if (found := _alert_levels(code, line["prev"], day))}
    skipped = sorted({code for held in holdings.values() for code in held} - set(levels))
    history, sent, zone_said = _alert_history(day), 0, _zone_said_today(day)
    for uid, held in holdings.items():
        said, count = history.get(uid, ({}, 0))
        if count >= get_anomaly_user_settings(uid)[0]:
            continue
        hits = {}
        for code, cost in held.items():
            hit = levels.get(code) and stock_alerts.crossing(levels[code], stock_alerts.steady_prices(lines[code]["p"]), cost)
            if hit and (uid, code, hit["side"]) not in zone_said and stock_alerts.worth_saying(hit, levels[code]["bars"], said.get(f'level_{code}_{hit["side"]}'), day):
                hits[code] = hit
        for title, body, codes in stock_alerts.build(hits, {code: _stock_name_for_digest(code) for code in hits}):
            single = hits[codes[0]] if len(codes) == 1 else None
            facts = [(label, value, tone) for label, value, tone in (
                ("我的賺賠", line_cards.move(single["gain"], 1) if single["gain"] is not None else "", line_cards.tone(single["gain"])),
                ("下個支撐" if single["side"] == "down" else "下個壓力", stock_alerts.money(single["next"]) if single["next"] else "沒有了", line_cards.INK)) if value] if single else ()
            try:
                message = _line_alert(uid, title, body, f"/web/stock-analysis?code={codes[0]}" if single else "/web/positions",
                                      f"level-{codes[0]}-{hits[codes[0]]['side']}", "打開看 K 線" if single else "打開持股頁", facts=facts,
                                      card_body=f"現在 {stock_alerts.money(single['price'])}" if single else None)
                _push_line_with_retry(uid, message)
                _mark_alert(day, uid, [f'level_{code}_{hits[code]["side"]}' for code in codes])
                sent += 1
            except Exception as exc:
                print(f"❌ 持股關鍵價位通知失敗 {uid}: {type(exc).__name__}", flush=True)
    return f"持股關鍵價位：看了 {len(levels)} 檔，送出 {sent} 則" + (f"；沒看 {'、'.join(skipped)}" if skipped else "")


def _ensure_leaderboard_settlement_push_table():
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS leaderboard_settlement_push_sent (
                settlement_date DATE NOT NULL,
                user_id TEXT NOT NULL,
                periods TEXT NOT NULL DEFAULT '',
                sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (settlement_date, user_id)
            )
        """)
        conn.commit()
        cur.close()
        return True
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"❌ 建立排行榜結算推播紀錄表失敗：{exc}")
        return False
    finally:
        release_db_connection(conn)


def _leaderboard_settlement_targets(today):
    """只通知已加入排行榜且已開啟 LINE 每日推播的使用者。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT m.user_id
            FROM leaderboard_members m
            JOIN users u ON u.user_id = m.user_id
            WHERE COALESCE(u.notify, FALSE) = TRUE
            ORDER BY m.user_id
        """)
        rows = [str(r[0]).strip() for r in cur.fetchall() if r and r[0]]
        cur.close()
        return rows
    except Exception as exc:
        print(f"❌ 讀取排行榜結算推播名單失敗：{exc}")
        return []
    finally:
        release_db_connection(conn)


def _leaderboard_settlement_already_sent(today, user_id):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT 1 FROM leaderboard_settlement_push_sent
            WHERE settlement_date=%s AND user_id=%s LIMIT 1
        """, (today, str(user_id)))
        found = cur.fetchone() is not None
        cur.close()
        return found
    except Exception as exc:
        print(f"⚠️ 查詢排行榜結算推播狀態失敗 {user_id}: {exc}")
        return False
    finally:
        release_db_connection(conn)


def _mark_leaderboard_settlement_sent(today, user_id, periods):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO leaderboard_settlement_push_sent
                (settlement_date, user_id, periods)
            VALUES (%s, %s, %s)
            ON CONFLICT (settlement_date, user_id) DO UPDATE
            SET periods=EXCLUDED.periods, sent_at=NOW()
        """, (today, str(user_id), ",".join(periods)))
        conn.commit()
        cur.close()
        return True
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"❌ 寫入排行榜結算推播紀錄失敗 {user_id}: {exc}")
        return False
    finally:
        release_db_connection(conn)


def build_leaderboard_settlement_push(user_id, periods, base_url=None):
    """排行榜結算提醒：名次、報酬、第一名和大盤；月末和季末同一天合成一則。"""
    if not periods:
        return None
    push = _leaderboard_app_push(periods)
    result = _line_try("排行榜名次", lambda: _leaderboard_result(user_id, "month" if any(period[0] == "month" for period in periods) else "season"))
    place, facts = result or (None, [])
    return _line_card(f"{push['title']}\n{f'你第 {place} 名' if place else push['body']}", line_cards.alert(
        push["title"], f"你第 {place} 名" if place else "", _line_feature_web_url(user_id, "leaderboard", base_url), "看成績單", "排行榜", facts=facts))


def _leaderboard_app_push(periods):
    names = [f"{int(period_id[-2:])} 月" if kind == "month" else f"第 {period_id[-1]} 季" for kind, period_id, _label in periods]
    return {"title": "、".join(names) + "排行榜結算了", "body": "點開看你的名次", "url": "/web/leaderboard", "tag": "leaderboard"}


def push_leaderboard_settlement_notifications(today=None):
    """結算完成後只推一次；月末／季末同日合併為一則 LINE。"""
    today = today or taiwan_today()
    periods = _leaderboard_settlement_periods(today)
    if not periods:
        return "今天不是月末／季末最後交易日，未發排行榜結算提醒。"
    if taiwan_now().hour < 15:
        return "尚未到台股收盤後時段，未發排行榜結算提醒。"
    if not _admin_feature_enabled('line_daily'):
        return "LINE 每日推播目前已由管理員關閉，未發排行榜結算提醒。"
    if not _ensure_leaderboard_settlement_push_table():
        return "排行榜結算推播紀錄表無法建立，未發提醒。"

    # 先保存當日排名快照，再重建排行榜，確保使用者點開看到的是剛結算的版本。
    try:
        save_leaderboard_rank_snapshots(snapshot_date=today)
    except Exception as exc:
        print(f"⚠️ 結算提醒前保存排行榜快照失敗：{exc}")
    try:
        clear_leaderboard_cache()
        build_leaderboard(top_n=100, days=365, force_rebuild=True)
    except Exception as exc:
        print(f"❌ 結算提醒前排行榜更新失敗：{exc}")
        return f"排行榜結算資料更新失敗，未發提醒：{exc}"

    targets = _leaderboard_settlement_targets(today)
    sent = failed = skipped = 0
    period_ids = [p[1] for p in periods]
    quota_targets, over = _apply_line_push_quota(targets)
    for uid in quota_targets:
        if _leaderboard_settlement_already_sent(today, uid):
            skipped += 1
            continue
        if is_user_quiet_hours(uid):
            skipped += 1
            continue
        msg = build_leaderboard_settlement_push(uid, periods)
        if not msg:
            skipped += 1
            continue
        msg._app_push = _leaderboard_app_push(periods)
        try:
            _push_line_with_retry(uid, msg)
            if _mark_leaderboard_settlement_sent(today, uid, period_ids):
                sent += 1
        except Exception as exc:
            print(f"❌ 排行榜結算提醒推播失敗 {uid}: {exc}")
            failed += 1
    result = f"排行榜結算提醒完成：sent={sent}, failed={failed}, skipped={skipped}"
    if over:
        result += f"；通知名單 {len(targets)} 人超過目前推播上限 {PUSH_MAX_USERS} 人"
    return result


@app.route("/cron/push-leaderboard-settlement", methods=["POST", "GET"])
def cron_push_leaderboard_settlement():
    """月末／季末收盤後提醒排行榜使用者查看結算成績單。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)
    return "排行榜結算通知已改為管理員手動發送，請至管理員後台 → 排行榜結算通知。", 410


def _taiex_reduction_service():
    from taiex_market_data import official_history
    store = _taiex_reduction_store()
    return ReductionAlerts(
        connect=_taiex_reduction_connect, release=lambda conn: conn.close(),
        load=store.load, save=store.save,
        history=lambda: _fetch_taiex_history("2y"),
        official=fetch_taiex_official_close, calendar=is_twse_trading_day,
        now=taiwan_now, quiet=lambda uid: store.quiet(uid, taiwan_now()),
        enabled=store.feature_enabled,
        official_history=lambda: official_history(taiwan_today(), store.load, store.save, requests.get),
        send=lambda uid, text, key: push_reduction_text(
            os.environ.get("LINE_CHANNEL_ACCESS_TOKEN") or "", _line_chat_id(uid) or uid, text, key,
            post=requests.post))


def _run_taiex_reduction_alerts():
    # A reminder failure must not fail portfolio snapshots or existing warm-up.
    try:
        return _taiex_reduction_service().run()
    except Exception as exc:
        print("大盤加減碼提醒等待重試：%s: %s" % (type(exc).__name__, exc), flush=True)
        return "大盤加減碼提醒未完成：" + type(exc).__name__

_TAIEX_REMINDER_JOBS = None

_TAIEX_REMINDER_JOBS_LOCK = threading.Lock()


def _taiex_reminder_jobs():
    global _TAIEX_REMINDER_JOBS
    with _TAIEX_REMINDER_JOBS_LOCK:
        if _TAIEX_REMINDER_JOBS is None:
            from taiex_jobs import ReminderJobs
            _TAIEX_REMINDER_JOBS = ReminderJobs(_taiex_reduction_store(),
                lambda: _taiex_reduction_service().run(), now=taiwan_now)
        return _TAIEX_REMINDER_JOBS


def _require_taiex_cron_auth():
    from taiex_cron_auth import authorized
    if not authorized(request.headers, request.args.get("token"), os.environ.get("CRON_SECRET")):
        abort(403)


@app.route("/cron/taiex-reduction", methods=["POST"])
def cron_taiex_reduction():
    _require_taiex_cron_auth()
    try:
        run_id = _taiex_reminder_jobs().submit()
        return jsonify({"id": run_id, "state": "queued"}), 202
    except Exception as exc:
        print("月線檢查未排入：" + type(exc).__name__, flush=True)
        return jsonify({"state": "error", "error": type(exc).__name__}), 503


@app.route("/cron/taiex-reduction/status", methods=["GET"])
def cron_taiex_reduction_status():
    _require_taiex_cron_auth()
    try:
        status = _taiex_reminder_jobs().status(str(request.args.get("id") or ""))
        return (jsonify(status), 200) if status else (jsonify({"state": "unknown"}), 404)
    except ValueError:
        abort(400)
    except Exception as exc:
        return jsonify({"state": "error", "error": type(exc).__name__}), 503


def _morning_line_message(user_id):
    """LINE 盤前卡；標記成不轉送 App（管理員開著「LINE 也同時發送」時，App 也不會再收到）。"""
    message = build_morning_push_message(user_id)
    if message is not None:
        message._app_push = False
    return message


@app.route("/cron/push-watchlist", methods=["POST", "GET"])
def cron_push_watchlist():
    """早上的 LINE 盤前卡，只給管理員開通的 LINE 名單；App 的盤前簡報 12/28 已拿掉。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)
    if not _admin_feature_enabled('line_daily'):
        return "LINE 每日推播目前已由管理員關閉。", 200
    return run_in_background(
        "盤前推播",
        lambda: push_to_users([u for u in get_notify_users() if not _uses_app_push_only(u)], _morning_line_message, "盤前推播")), 200


def _send_manual_leaderboard_settlement(target_ids, periods):
    sent = failed = 0
    for target_uid in target_ids:
        try:
            msg = build_leaderboard_settlement_push(target_uid, periods)
            if msg:
                msg._app_push = _leaderboard_app_push(periods)
                _push_line_with_retry(target_uid, msg); sent += 1
        except Exception as exc:
            failed += 1; print(f"❌ 管理員手動發送排行榜結算通知失敗 {target_uid}: {exc}")
    return sent, failed


@app.route('/web/admin/leaderboard-settlement', methods=['GET','POST'])
@web_login_required
def web_admin_leaderboard_settlement(uid):
    if not is_admin(uid): return make_response('Forbidden',403)
    # 管理頁 GET 不能因為排行榜成員資料暫時讀取失敗而整頁 500；
    # 發送前再做必要的資料驗證。
    try:
        members = _leaderboard_admin_members()
    except Exception as exc:
        print(f"❌ 排行榜結算通知頁讀取成員失敗：{exc}")
        members = []
    if request.method == 'POST':
        if not valid_web_csrf(): return make_response('CSRF validation failed',403)
        try: settlement_date = date.fromisoformat(str(request.form.get('settlement_date') or taiwan_today().isoformat()).strip())
        except Exception: return make_response('結算日期格式錯誤',400)
        kinds = request.form.getlist('period_kind'); periods = [p for p in _leaderboard_periods_for_admin(settlement_date) if p[0] in kinds]
        if not periods: return make_response('請至少選擇本月或本季',400)
        target_mode = str(request.form.get('target_mode') or 'all')
        if target_mode == 'selected':
            selected = {str(x).strip() for x in request.form.getlist('target_user_id') if str(x).strip()}; target_ids = [member_uid for member_uid,_ in members if member_uid in selected]
        else: target_ids = [member_uid for member_uid,_ in members]
        if not target_ids: return redirect('/web/admin/leaderboard-settlement?status=' + quote('沒有可發送的排行榜成員'))
        # 不在 HTTP request 裡重建整個排行榜。
        # 原本這裡先跑 save_leaderboard_rank_snapshots() + force_rebuild=True，
        # 會重新抓大量行情，導致手機瀏覽器的按鈕長時間停在「處理中…」，
        # 甚至還沒走到 LINE push 就超時。排行榜本身已經在頁面上完成更新，
        # 手動通知只負責「發 LINE」，所以把發送工作放到背景。
        def _send_job():
            sent, failed = _send_manual_leaderboard_settlement(target_ids, periods)
            print(f"📤 管理員手動排行榜結算通知完成：sent={sent}, failed={failed}, periods={periods}")
            return f"已發送 {sent} 人，失敗 {failed} 人"
        try:
            result = run_in_background("管理員排行榜結算通知", _send_job)
        except Exception as exc:
            print(f"❌ 啟動管理員排行榜結算通知失敗：{exc}")
            return make_response('通知啟動失敗：' + html.escape(str(exc)), 500)
        return redirect('/web/admin/leaderboard-settlement?status=' + quote('已開始發送 LINE 通知｜' + str(result)))
    status = request.args.get('status',''); default_date = taiwan_today().isoformat()
    options = ''.join(f'<label style="display:flex;gap:8px;align-items:center;padding:8px 0"><input type="checkbox" name="target_user_id" value="{html.escape(member_uid)}">{html.escape(nickname)}</label>' for member_uid,nickname in members)
    if not options:
        options = '<span class="more-note">目前沒有可發送的排行榜成員；若剛新增成員，請先重新整理排行榜資料。</span>'
    body = f"""<div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>🏆 排行榜結算通知</h1><p>只在管理員按下發送後才會透過 LINE 通知，不會自動推播。</p></div>
    <div class="admin-panel"><h3>📅 結算內容</h3><form method="post" action="/web/admin/leaderboard-settlement" data-form-purpose="leaderboard-settlement"><input type="hidden" name="csrf_token" value="{html.escape(current_web_csrf_token())}"><label>結算日期<br><input name="settlement_date" type="date" value="{default_date}"></label><div style="margin-top:12px"><label><input type="checkbox" name="period_kind" value="month" checked> 📅 本月結算</label><br><label><input type="checkbox" name="period_kind" value="season" checked> 🏆 本季結算</label></div><h3 style="margin-top:18px">📱 發送對象</h3><label><input type="radio" name="target_mode" value="all" checked onchange="document.getElementById('targets').style.opacity='.55'"> 全部排行榜成員</label><label style="display:block;margin-top:8px"><input type="radio" name="target_mode" value="selected" onchange="document.getElementById('targets').style.opacity='1'"> 指定成員</label><div id="targets" style="margin-top:8px;max-height:260px;overflow:auto;opacity:.55;border:1px solid #eee;border-radius:12px;padding:10px">{options or '<span>目前沒有排行榜成員</span>'}</div><button type="submit" style="margin-top:16px;padding:12px 18px;border:0;border-radius:12px;background:#6E5228;color:#fff;font-weight:800">📤 開始發送 LINE 結算通知</button></form></div>
    <div class="admin-panel"><h3>預覽內容</h3><p>🏁 排行榜已完成結算<br><br>📅 月榜／🏆 賽季榜<br><br>本期排行榜資料已更新完成，成績單已產生。<br>前往排行榜查看你的最終排名、報酬與結算成績。</p><p class="more-note">使用者收到訊息後，按鈕會直接進入排行榜。</p></div><div class="admin-panel"><a href="/web/admin">← 返回管理員後台</a></div>{('<div class="admin-panel" style="color:#176b3a"><b>'+html.escape(status)+'</b></div>') if status else ''}"""
    return render_page('排行榜結算通知', body, 'more')


@app.route('/web/admin/taiex-reduction', methods=['GET', 'POST'])
@web_login_required
def web_admin_taiex_reduction(uid):
    if not is_admin(uid):
        return make_response('Forbidden', 403)
    users = _admin_user_rows(status='all', limit=500, offset=0)
    service = _taiex_reduction_service()
    if request.method == 'POST':
        if not valid_web_csrf():
            return make_response('CSRF validation failed', 403)
        action = request.form.get('action')
        try:
            if action == 'settings':
                target = str(request.form.get('target') or '').strip()
                mode = str(request.form.get('mode') or '')
                if target not in {str(row[0]).strip() for row in users} or mode not in {'on', 'allowed', 'off'}:
                    return make_response('使用者或設定無效', 400)
                service.admin_settings(uid, target=target, mode=mode)
                message = '權限已儲存。'
                if mode == 'on':
                    run_in_background('大盤加減碼提醒', _run_taiex_reduction_alerts)
            elif action == 'test':
                # The recipient is the verified session user, never a form field.
                message = service.send_test(uid)
            else:
                return make_response('無效操作', 400)
        except Exception as exc:
            print('管理月線提醒未確認：' + type(exc).__name__, flush=True)
            message = '結果尚未確認，請重新查看設定；測試重試會沿用同一筆紀錄，避免重複推播。'
        return redirect('/web/admin/taiex-reduction?status=' + quote(message, safe=''))
    settings = service.admin_settings(uid)
    body = render_reduction_admin(users, settings, csrf_hidden_input(), str(request.args.get('status') or ''))
    return render_page('大盤加減碼提醒管理', body, 'more')


def _key_level_tick():
    # 自己加入的先看：同一檔同方向已經講過，關鍵價位就不再重複一則。
    try:
        print(push_zone_alerts(), flush=True)
    except Exception as exc:
        print(f"⚠️ 支撐壓力提醒檢查失敗：{type(exc).__name__}: {exc}", flush=True)
    try:
        print(push_key_level_alerts(base_url=DEFAULT_WEB_BASE_URL), flush=True)
    except Exception as exc:
        print(f"⚠️ 持股關鍵價位檢查失敗：{type(exc).__name__}: {exc}", flush=True)
