"""每日排程：持股快照、預熱、市場監看。"""
import os
import requests
import threading
import time
from active_etf_pages import (
    ACTIVE_ETF_SYNC_JOB, _arm_shadow_schedule, _queue_active_etf_market_sync,
    _queue_etf_report_notice_seed, _queue_etf_research_bootstrap, _refresh_active_etf_after_close,
)
from admin_pages import RETENTION_DAYS, get_db_stats
from background_jobs import (
    JOB_RECOVERY_MINUTES, JOB_STALE_MINUTES, _BACKGROUND_JOB_QUEUED, _BACKGROUND_JOB_SUBMISSION_LOCK,
    _background_work_memory_safe, _current_process_rss_bytes, _job_owner_gone, run_in_background,
)
from concurrent.futures import ThreadPoolExecutor
from corporate_actions import _queue_company_events
from datetime import date, datetime
from db_core import get_db_connection, release_db_connection
from etf_info import _load_etf_product_ranking_snapshot, fetch_twse_etf_distribution_history
from etf_rankings import build_etf_product_rankings, fetch_twse_etf_product_metrics
from flask import abort, jsonify, request
from futures_snapshot import _FUTURES_SNAPSHOT_KEY
from home_cards import _refresh_home_chips, _refresh_market_pulse
from industry_data import get_industry_momentum, save_industry_momentum
from industry_pages import (
    _queue_industry_close_retry, _record_industry_market_close, _warm_industry_map_in_background,
)
from institutional_flows import (
    _leaderboard_date, _otc_institutional_rows, _queue_otc_fill, _queue_t86_revision,
    _refresh_chips_if_behind, _refresh_in_thread, _t86_cache, build_chips_payload,
    build_turning_observation, check_data_integrity, fetch_institutional_data, get_consecutive_days,
)
from leaderboard_data import (
    _leaderboard_cache, _leaderboard_cache_lock, _load_persisted_leaderboard_page,
    _maybe_refresh_leaderboard_background, build_leaderboard, get_all_position_user_ids,
    get_all_watchlist_user_ids, get_missing_portfolio_snapshot_user_ids, save_leaderboard_rank_snapshots,
    save_portfolio_snapshot,
)
from line_messages import _save_line_holdings_quote_snapshot
from market_index import (
    CLOSE_RECONNECT_SECONDS, _fetch_official_daily_close_quotes, _market_date_matches,
    _official_close_reconnect_wait, fetch_taiex_summary,
)
from monthly_revenue import _revenue_cache, fetch_monthly_revenue
from page_shell import plain_text_page
from pick_records import (
    LIGHT_STAGE_RESERVE_MB, RADAR_SCHEDULED_DEEP_SCAN_LIMIT, _DEFERRED_SNAPSHOT,
    _load_persisted_screener_snapshot, _queue_today_picks, _radar_rule_picks, _ranked_picks,
    _record_closing_picks, save_industry_recent_performance, save_picks, save_turning_picks,
)
from position_history import archive_monthly_reviews_if_due
from positions_store import get_positions, merge_positions
from premarket_changes import (
    _current_market, _get_previous_snapshot, _normalise_pick_rows, _save_events, _save_snapshot,
    _sort_events, _watchlist_events, build_global_events, refresh_us_indices,
)
from price_alert_service import _price_alerts
from price_history import next_taiwan_trading_day
from push_jobs import _key_level_tick, _run_taiex_reduction_alerts
from push_service import DEFAULT_WEB_BASE_URL
from review_store import (
    _WORKBENCH_REVIEW_CACHE_SECONDS, _workbench_review_snapshot_complete, build_workbench_review_payload,
    review_refresh_state,
)
from screener_engine import (
    RADAR_LIGHT_SCAN_RESERVE_MB, RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS,
    RADAR_LIVE_SNAPSHOT_REFRESH_DUE_SECONDS, _SCREENER_REFRESH_ERRORS, _SCREENER_REFRESH_LOCK,
    _SCREENER_REFRESH_RUNNING, _blackhorse_snapshot_due, _do_scheduled_radar_live_snapshot,
    _load_recent_live_radar_snapshot, _maybe_start_scheduled_blackhorse_refresh, _screener_recent_snapshot,
    _screener_snapshot_valid_for_today, _screener_source_date, _start_screener_background_refresh,
    compute_screener_rows,
)
from shared_snapshots import _save_shared_data_snapshot
from stock_news import fetch_stock_news
from stock_quotes import (
    _fetch_twse_mis_quotes, _load_stock_info_file_cache, _market_cache, get_industry_map, get_name_map,
    get_realtime_stocks_bulk,
)
from stock_valuation import _valuation_cache, fetch_valuation
from swing_jobs import _queue_caution, _queue_monthly_list, _queue_monthly_reminder, _queue_swing_list
from trades_page import _queue_trim_signal
from tw_calendar import (
    _is_taiwan_intraday_window, _taiwan_post_close, as_taiwan_datetime, is_twse_trading_day, taiwan_now,
    taiwan_today,
)
from user_accounts import _admin_format_time, _is_web_preload, get_notify_users, get_user_watchlist
from watchlist_scores import compute_watchlist_scores, save_watchlist_scores
from web_app import _stockbot_background_jobs_enabled, app
from zone_notices import _queue_zone_close



def collect_daily_snapshot(snapshot_date=None):
    snapshot_date = snapshot_date or taiwan_today()
    blackhorse_rows, _, _ = compute_screener_rows("blackhorse")
    radar_rows, _, _ = compute_screener_rows("radar")
    blackhorse = _normalise_pick_rows(sorted(blackhorse_rows or [], key=lambda x: x.get("score") if x.get("score") is not None else -1, reverse=True), "blackhorse")[:20]
    radar = _normalise_pick_rows(radar_rows, "radar")[:50]
    market = _current_market()
    news = fetch_stock_news("台股 OR 台積電 OR 聯準會", max_items=20, within_hours=36) or []
    institutional = {}
    raw_inst = fetch_institutional_data() or {}
    relevant = {x["code"] for x in blackhorse + radar}
    for code in relevant:
        if code in raw_inst:
            item = dict(raw_inst[code])
            item["streak"] = max(get_consecutive_days(code, "buy"), get_consecutive_days(code, "sell"))
            institutional[code] = item
    previous = _get_previous_snapshot(snapshot_date)
    prev_date = previous["snapshot_date"] if previous else None
    snapshot = {"snapshot_date": snapshot_date, "briefing_date": next_taiwan_trading_day(snapshot_date),
                "previous_trade_date": prev_date, "blackhorse": blackhorse, "radar": radar, "market": market,
                "news": news, "institutional": institutional}
    _save_snapshot(snapshot)
    return snapshot, previous


def run_daily_change_detection(snapshot_date=None):
    snapshot, previous = collect_daily_snapshot(snapshot_date)
    events = build_global_events(snapshot, previous)
    snapshot_date = snapshot["snapshot_date"]
    briefing_date = snapshot.get("briefing_date") or next_taiwan_trading_day(snapshot_date)
    previous_date = snapshot.get("previous_trade_date")
    user_ids = set(get_notify_users() or [])
    user_ids.update(get_all_watchlist_user_ids() or [])
    for uid in user_ids:
        try:
            user_events = events + _watchlist_events(uid, snapshot_date, previous_date)
            user_events = _sort_events(user_events)
            _save_events(snapshot_date, uid, user_events, briefing_date)
        except Exception as exc:
            print(f"❌ 盤前變化偵測：使用者 {uid} 失敗：{exc}")
    _save_events(snapshot_date, None, _sort_events(events), briefing_date)
    if snapshot_date == taiwan_today() and is_twse_trading_day(snapshot_date):
        _key_level_tick()
    return (f"盤前變化偵測完成：{len(events)} 個全市場事件、"
            f"資料日 {snapshot_date}、顯示日 {briefing_date}")

# Short-term carries a resumable, serialized stock queue and quote history. Keep
# substantially more headroom than the lightweight Radar cache refresh so its
# deep-history batches cannot push the 512 MiB web instance into an OOM restart.
SHORT_TERM_SCAN_ENABLED = False


def _queue_deferred_snapshot(now):
    """每日快照後段（產業、自選評分）因記憶體不足暫緩時，晚一點有餘裕再接著做。"""
    job = _DEFERRED_SNAPSHOT
    if (not (17, 0) <= (now.hour, now.minute) <= (23, 30) or time.time() - job["at"] < 1200
            or not is_twse_trading_day(now.date())):
        return
    job["at"] = time.time()
    progress = _job_get_progress("每日快照") or {}
    if progress.get("stage") not in ("industry", "watchlist", "picks") or not _background_work_memory_safe(
            reserve_mb=LIGHT_STAGE_RESERVE_MB, label="每日快照接續"):
        return
    print("♻️ 每日快照接續未完成的部分：%s" % progress["stage"], flush=True)
    run_in_background("每日快照", _do_daily_snapshot)


@app.route("/cron/detect-premarket-changes", methods=["POST", "GET"])
def cron_detect_premarket_changes():
    """執行盤前變化偵測；可由管理者指定一個平日資料日做安全補抓。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    requested_raw = (request.args.get("date") or "").strip()
    today = taiwan_today()
    if requested_raw:
        try:
            requested_date = date.fromisoformat(requested_raw)
        except ValueError:
            return "date 必須使用 YYYY-MM-DD 格式。", 400
        if not is_twse_trading_day(requested_date):
            return "指定資料日不是台股交易日，TWSE 休市日不執行台股資料 Job。", 400
        if requested_date > today:
            return "指定資料日不能晚於台灣今天。", 400
        # 測試只允許補抓近期資料，避免把過舊日期誤當成日常盤後批次。
        if (today - requested_date).days > 14:
            return "指定資料日距離今天超過 14 天，請確認日期後再試。", 400
        job_name = f"盤前變化測試 {requested_date.isoformat()}"
        result = run_in_background(
            job_name,
            lambda d=requested_date: run_daily_change_detection(d))
        return f"已排入指定資料日測試：{requested_date.isoformat()}（不會觸發 LINE 推播）\n{result}", 200

    # 正式排程若在週末被手動觸發，直接拒絕，不建立週末快照。
    if not is_twse_trading_day(today):
        return "今天不是台股交易日，未啟動盤前變化偵測；休市日不建立盤前資料，也不發異常 LINE。", 400
    return run_in_background("盤前變化偵測", run_daily_change_detection), 200


@app.route("/cron/fetch-t86", methods=["POST", "GET"])
def cron_fetch_t86():
    """每個交易日收盤後自動抓一次 T86 並存進歷史表，不依賴使用者操作。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    return run_in_background("抓法人資料", _do_fetch_t86), 200


def _store_foreign_futures():
    """收盤後把外資台指期（含近 60 日走勢）存進資料庫；期交所約 15:00 公布。
    首頁讀不到期交所時改用這份，重開機也不會遺失。回傳說明文字。"""
    import market_pulse
    try:
        data = market_pulse.fetch_foreign_futures(requests, taiwan_now().date())
    except Exception as exc:
        return "外資期貨讀取失敗：%s" % type(exc).__name__
    if not data:
        return "外資期貨尚無資料"
    _save_shared_data_snapshot(_FUTURES_SNAPSHOT_KEY, data, data_date=None,
                               source_meta={"source": "TAIFEX 三大法人期貨", "day": str(data.get("day"))})
    market_pulse._cache["futures"] = (time.time(), data)
    _refresh_in_thread(_refresh_market_pulse)
    return "外資期貨 %s 淨部位 %s 已存檔" % (data.get("day"), data.get("net"))


def _do_fetch_t86():
    # 清掉快取強制重抓，確保拿到今天最新公布的資料
    _t86_cache["cache_date"] = None
    fut_note = _store_foreign_futures()
    print("📈 " + fut_note, flush=True)
    data = fetch_institutional_data()
    if not data:
        return "無資料（非交易日或尚未公布）"
    n_days, missing, newest = check_data_integrity(30)
    warn = ""
    if missing:
        warn = f"　⚠️ 近30天疑似缺 {'、'.join(d.strftime('%m/%d') for d in missing[:5])}"
    markets = "上市＋上櫃"
    try:
        listed, otc = _otc_institutional_rows(datetime.strptime(str(_t86_cache.get("data_date")), "%Y%m%d").date())
        markets = f"上市 {listed}、上櫃 {otc}" + ("" if otc >= 300 else "，⚠️ 上櫃還沒到，稍後自動補抓")
    except Exception as exc:
        markets = f"市場別待確認：{type(exc).__name__}"
    return (f"日期 {_t86_cache.get('data_date')}、{len(data)} 檔（{markets}）、"
            f"近30天已存 {n_days} 個交易日{warn}")


def _job_get_progress(name):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT run_id, COALESCE(progress_stage, 'industry'),
                   COALESCE(progress_index, 0), progress_total
            FROM job_runs WHERE name=%s
        """, (name,))
        row = cur.fetchone()
        cur.close()
        if not row:
            return None
        return {"run_id": row[0], "stage": row[1],
                "index": row[2] or 0, "total": row[3]}
    except Exception as e:
        print(f"⚠️ 讀取工作進度失敗: {e}")
        return None
    finally:
        release_db_connection(conn)


def _job_mark_progress(name, stage, index=0, total=None):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            UPDATE job_runs
            SET progress_stage=%s, progress_index=%s, progress_total=%s
            WHERE name=%s AND running=TRUE
        """, (str(stage), int(index), total, name))
        conn.commit()
        cur.close()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ 記錄工作進度失敗: {e}")
    finally:
        release_db_connection(conn)

# Render 部署會直接終止 daemon thread，但 job_runs 的 running 狀態存在資料庫，
# 因此重啟後可能永遠停在舊版「每日快照 picks 0/2」，而 cron 當天只觸發一次。
# 首次收到請求時自動辨識這個明確的舊 checkpoint，重新啟動同日核心快照；
# _job_mark_start 使用資料庫條件更新，避免多個請求重複啟動。
_daily_snapshot_recovery_lock = threading.Lock()

_daily_snapshot_recovery_last_check = 0.0

_daily_snapshot_retry_pending = False


def _schedule_daily_snapshot_recovery():
    """Retry interrupted closing snapshots even if nobody opens the site."""
    global _daily_snapshot_retry_pending
    now = taiwan_now()
    if now.weekday() >= 5 or not ((13, 45) <= (now.hour, now.minute) < (17, 0)):
        return
    with _daily_snapshot_recovery_lock:
        if _daily_snapshot_retry_pending:
            return
        _daily_snapshot_retry_pending = True

    def recheck():
        global _daily_snapshot_retry_pending
        verified = False
        try:
            verified = _recover_interrupted_daily_snapshot()
        except Exception as exc:
            print(f"⚠️ 每日核心快照自動恢復暫緩：{type(exc).__name__}", flush=True)
        finally:
            with _daily_snapshot_recovery_lock:
                _daily_snapshot_retry_pending = False
        if not verified:
            _schedule_daily_snapshot_recovery()

    # 官方收盤多在 13:50–14:10 之間公布，這段檢查得密一點。
    near_publish = (13, 45) <= (now.hour, now.minute) < (14, 30)
    timer = threading.Timer(45 if near_publish else 120, recheck)
    timer.daemon = True
    timer.start()


def _recover_interrupted_daily_snapshot():
    """收盤後自動補跑未完成的組合報酬／排行榜核心快照。

    不只處理舊版 picks 0/2：若快照工作因部署中斷、官方行情暫時失敗，或
    排行榜重算逾時而結束，下一次請求也會檢查資料庫中的核心快照是否真的齊全。
    """
    global _daily_snapshot_recovery_last_check
    now_mono = time.monotonic()
    with _daily_snapshot_recovery_lock:
        if now_mono - _daily_snapshot_recovery_last_check < 30:
            return
        _daily_snapshot_recovery_last_check = now_mono

    now_tw = taiwan_now()
    today = now_tw.date()
    if ((now_tw.hour, now_tw.minute) < (13, 45) or not is_twse_trading_day(today)):
        return True
    with _BACKGROUND_JOB_SUBMISSION_LOCK:
        if "每日快照" in _BACKGROUND_JOB_QUEUED:
            return

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT running, started_at, finished_at, result, boot_id
            FROM job_runs WHERE name='每日快照' LIMIT 1
        """)
        row = cur.fetchone()
        cur.close()
    except Exception as exc:
        print(f"⚠️ 檢查中斷的每日組合／排行榜快照失敗：{exc}")
        return
    finally:
        release_db_connection(conn)

    if not row:
        run_in_background("每日快照", lambda: _do_daily_snapshot(core_only_recovery=True))
        return
    running, started_at, finished_at, result, boot_id = row
    if running:
        started_tw = as_taiwan_datetime(started_at)
        age_seconds = ((now_tw - started_tw).total_seconds() if started_tw else 0)
        if (started_tw and age_seconds < JOB_RECOVERY_MINUTES["每日快照"] * 60
                and not _job_owner_gone(boot_id)):
            return
    else:
        # 避免剛結束就連續重跑；但失敗／未完成的核心快照會在下次檢查時自動重試。
        finished_tw = as_taiwan_datetime(finished_at)
        finished_age = ((now_tw - finished_tw).total_seconds()
                        if finished_tw else 10**9)
        if finished_age < 30:
            return

        missing_users = get_missing_portfolio_snapshot_user_ids(today)
        portfolio_ready = missing_users is not None and len(missing_users) == 0
        rank_rows_today = 0
        member_count = 0
        try:
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM leaderboard_rank_snapshots WHERE snapshot_date=%s", (today,))
                rank_rows_today = int((cur.fetchone() or [0])[0] or 0)
                cur.execute("SELECT COUNT(*) FROM leaderboard_members")
                member_count = int((cur.fetchone() or [0])[0] or 0)
                cur.close()
            finally:
                release_db_connection(conn)
            persisted = _load_persisted_leaderboard_page(allow_stale=True)
            page_date = _leaderboard_date(persisted.get("data_date")) if persisted else None
            boards = (persisted.get("value") or ({}, ({}, [])))[0] if persisted else {}
            expected = sum(len(boards.get(name) or [])
                           for name in ("short", "long", "season", "month"))
            rank_ready = (member_count == 0 or
                          (page_date == today and (expected == 0 or rank_rows_today >= expected)))
        except Exception as exc:
            print(f"⚠️ 驗證每日排行榜快照完整性失敗：{type(exc).__name__}")
            rank_ready = False
        if portfolio_ready and rank_ready:
            return True
        print("♻️ 每日核心快照尚未完整，準備自動補跑：portfolio_ready=%s missing_users=%s rank_ready=%s rank_rows=%s result=%s" % (
            portfolio_ready, (len(missing_users) if missing_users is not None else "unknown"),
            rank_ready, rank_rows_today, str(result or "")[:100]), flush=True)

    print("♻️ 偵測到中斷／未完成的每日組合與排行榜快照，啟動核心補建")
    # A normal page request must never resume the optional all-market screener
    # scans from a stale daily job. Those scans are large enough to evict this
    # single 512 MiB web instance; their existing scheduled warm-up owns them.
    run_in_background("每日快照", lambda: _do_daily_snapshot(core_only_recovery=True))


@app.before_request
def _recover_daily_snapshot_after_restart():
    # Only a real top-level page navigation may recover a missed daily snapshot.
    # Render/cron health probes and LINE/API/static requests must stay side-effect
    # free: a /health ping used to start this heavy recovery job after a restart.
    if not _stockbot_background_jobs_enabled() or _is_web_preload():
        return None
    path = (request.path or "").strip("/")
    if path == "web/positions" and request.args.get("preview") == "1" and request.args.get("fast") == "1" and request.args.get("fragment") == "1":
        return None
    is_page_navigation = (
        request.method == "GET" and
        (not path or (path.startswith("web/") and len(path.split("/")) == 2))
    )
    if not is_page_navigation:
        return None
    # The check itself is 4-5 database round trips (~3 s with the remote
    # database); it used to run here, before the page, every 30 s after 13:45.
    # Pages now only hand it to a background thread and never wait for it.
    _check_daily_snapshot_in_background()
    if path != "web/industry-map":
        _warm_industry_map_in_background()
    return None

_DAILY_SNAPSHOT_CHECK_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="snapshot-check")

_daily_snapshot_check_lock = threading.Lock()

_daily_snapshot_verified_until = 0.0

_DAILY_SNAPSHOT_VERIFIED_SECONDS = 600.0


def _check_daily_snapshot_in_background():
    if time.monotonic() < _daily_snapshot_verified_until:
        return False
    if not _daily_snapshot_check_lock.acquire(blocking=False):
        return False

    def run():
        global _daily_snapshot_verified_until
        try:
            now = taiwan_now()
            verified = _recover_interrupted_daily_snapshot()
            # Before 13:45 the function also returns True ("nothing to check yet");
            # only a real "core snapshot complete" result may pause the checks.
            if verified is True and (now.hour, now.minute) >= (13, 45):
                _daily_snapshot_verified_until = time.monotonic() + _DAILY_SNAPSHOT_VERIFIED_SECONDS
        except Exception as exc:
            print(f"⚠️ 每日核心快照檢查暫緩：{type(exc).__name__}", flush=True)
        finally:
            _daily_snapshot_check_lock.release()

    try:
        _DAILY_SNAPSHOT_CHECK_EXECUTOR.submit(run)
    except Exception:
        _daily_snapshot_check_lock.release()
        return False
    return True


@app.route("/job-status", methods=["POST", "GET"])
def job_status():
    """查背景工作的執行結果。用法：/job-status?token=..."""
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT name, running, started_at, finished_at, seconds, result,
                   run_id, progress_stage, progress_index, progress_total
            FROM job_runs ORDER BY COALESCE(finished_at, started_at) DESC
            """)
        rows = cur.fetchall()
        cur.close()
    except Exception as e:
        return plain_text_page([f"查詢失敗：{e}"]), 500
    finally:
        release_db_connection(conn)

    if not rows:
        return plain_text_page([
            "還沒有任何背景工作執行過。", "",
            "先觸發一次，例如：",
            "　/cron/snapshot-portfolio?token=...",
            "　/cron/fetch-t86?token=...",
            "　/cron/warmup?token=...",
            "", "跑完後再回來這一頁就會看到結果。"]), 200

    now_srv = taiwan_now()
    tw = taiwan_now()
    lines = ["背景工作狀態", "=" * 58, "",
             f"伺服器現在時間　{now_srv.strftime('%m/%d %H:%M')}",
             f"台灣現在時間　　{tw.strftime('%m/%d %H:%M')}",
             ("（兩者相同，時間可直接對照）" if abs(now_srv.hour - tw.hour) == 0
              else f"（相差 {(tw.hour - now_srv.hour) % 24} 小時，"
                   f"下方時間為伺服器時區）"),
             ""]
    monitor_names = {"short_term": "短線", "leaderboard": "排行榜"}
    with _market_monitor_lock:
        monitor_status = dict(_market_monitor_reported)
    for target, (trade_date, state, _) in monitor_status.items():
        if trade_date == tw.date().isoformat() and state in {"stalled", "unavailable"}:
            label = "更新停滯" if state == "stalled" else "暫時無法驗證"
            lines.append(f"⚠️ {monitor_names[target]}：{label}，背景會繼續檢查及補跑。")
    if len(monitor_status):
        lines.append("")
    now_tw = taiwan_now()
    for (name, running, started, finished, secs, result,
         run_id, progress_stage, progress_index, progress_total) in rows:
        if running:
            started_tw = as_taiwan_datetime(started)
            mins = ((now_tw - started_tw).total_seconds() / 60
                    if started_tw else 0)
            stale = "　⚠️ 疑似當掉" if mins > JOB_RECOVERY_MINUTES.get(name, JOB_STALE_MINUTES) else ""
            progress = (f"｜{progress_stage} {progress_index}"
                        + (f"/{progress_total}" if progress_total is not None else ""))
            lines.append(f"[執行中] {name}"
                         f"（已 {mins:.0f} 分鐘）{progress}{stale}")
        else:
            when = _admin_format_time(finished) if finished else "?"
            progress = (f"｜批次 {run_id}｜{progress_stage}"
                        if run_id or progress_stage else "")
            lines.append(f"[完成] {name}　{when}　耗時 {secs or 0:.1f} 秒{progress}")
        if result:
            for chunk in str(result).split("、"):
                lines.append(f"    {chunk}")
        lines.append("")
    return plain_text_page(lines), 200


@app.route("/cron/snapshot-portfolio", methods=["POST", "GET"])
def cron_snapshot_portfolio():
    """
    每個交易日收盤後存快照：組合市值、自選股評分、產業動能排名、選股名單。

    這幾樣的共同點是「當下都算得出來，但過去算不出來」——
    沒有每天存，就永遠只能顯示靜態數字，看不出任何變化趨勢。

    實際工作丟到背景執行：要逐一處理每個使用者的持股並逐檔抓報價，
    一定超過 cron-job.org 的 30 秒上限。排程的意義是準時觸發，
    不是等它做完，所以立刻回應即可。
    建議跟 /cron/fetch-t86 排在附近時段（收盤後），一天跑一次。
    """
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)
    _schedule_daily_snapshot_recovery()
    return run_in_background("每日快照", _do_daily_snapshot), 200


def _do_daily_snapshot(core_only_recovery=False):
    """先完成今日組合報酬與排行榜快照，再處理耗時的選股／自選／產業快照。

    舊流程先掃黑馬股與雷達，兩個全市場計算可能耗時數分鐘，導致每日工作長期停在
    picks 0/2，根本還沒寫 portfolio_snapshots／leaderboard_rank_snapshots。
    這裡將兩項核心快照提到最前面，並且只接受同日官方收盤行情。
    """
    job_name = "每日快照"
    today = taiwan_today()
    today_key = today.strftime("%Y%m%d")
    progress = _job_get_progress(job_name) or {
        "stage": "portfolio", "index": 0, "total": None}
    current_stage = str(progress.get("stage") or "portfolio")
    stage_order = {"portfolio": 0, "rank": 1, "industry": 2,
                   "watchlist": 3, "picks": 4, "done": 5}
    user_ids = get_all_position_user_ids()
    original_stage = current_stage

    def portfolio_status():
        missing = get_missing_portfolio_snapshot_user_ids(today)
        if missing is None:
            return False, None
        return len(missing) == 0, missing

    def leaderboard_status():
        """排名頁必須是今日資料日；若有可排名的榜單，名次表也需完成寫入。"""
        rank_rows_today = 0
        member_count = 0
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*) FROM leaderboard_rank_snapshots WHERE snapshot_date=%s",
                (today,))
            rank_rows_today = int((cur.fetchone() or [0])[0] or 0)
            cur.execute("SELECT COUNT(*) FROM leaderboard_members")
            member_count = int((cur.fetchone() or [0])[0] or 0)
            cur.close()
        except Exception as exc:
            print(f"⚠️ 檢查今日排行榜快照失敗：{exc}")
            return False, rank_rows_today, member_count
        finally:
            release_db_connection(conn)

        if member_count == 0:
            return True, rank_rows_today, member_count
        try:
            persisted = _load_persisted_leaderboard_page(allow_stale=True)
            page_date = _leaderboard_date(persisted.get("data_date")) if persisted else None
            boards = (persisted.get("value") or ({}, ({}, [])))[0] if persisted else {}
            expected = sum(len(boards.get(name) or [])
                           for name in ("short", "long", "season", "month"))
            ready = bool(page_date == today and (expected == 0 or rank_rows_today >= expected))
            return ready, rank_rows_today, member_count
        except Exception as exc:
            print(f"⚠️ 讀取今日排行榜完整頁狀態失敗：{exc}")
            return False, rank_rows_today, member_count

    # 快照只代表交易日正式收盤；休市日／收盤前不能把上一日價格存成今天。
    if today.weekday() >= 5 or not is_twse_trading_day(today):
        return f"{today} 不是台股交易日，未建立每日組合／排行榜資料。"
    if not _taiwan_post_close():
        _job_mark_progress(job_name, current_stage, 0, progress.get("total"))
        return f"{today} 尚未到 13:30 正式收盤時間，暫不建立每日組合／排行榜資料。"

    # Save both official market closes independently of the heavier optional stages.
    try:
        _record_industry_market_close()
    except Exception as exc:
        print("產業地圖盤後更新暫緩：" + type(exc).__name__, flush=True)

    # Check signals before optional, expensive snapshot stages.
    print(_run_taiex_reduction_alerts(), flush=True)

    portfolio_ready, missing_users = portfolio_status()
    rank_ready, rank_rows_today, member_count = leaderboard_status()

    if core_only_recovery:
        # If the durable core outputs are already complete, do not repeat the
        # old optional industry/watchlist/screener stages just because the
        # process restarted while a previous full job was in one of them.
        if portfolio_ready and rank_ready:
            return (f"{today} 的持股與排行榜核心資料已完整；網頁自動恢復略過高記憶體選股掃描。"
                    "選股資料由既有 warm-up／排程更新。")
        # Resume only the first missing core stage. A stale checkpoint can be
        # anywhere in the optional stages even when an earlier core output is
        # incomplete, so reset the in-memory stage before using reached().
        if not portfolio_ready:
            current_stage = "portfolio"
        elif not rank_ready:
            current_stage = "rank"

    # 舊版會在選股階段顯示 picks 0/2（實際有 3 個 mode），但該版本的 portfolio
    # 與排行榜階段根本還沒跑到。遇到這種舊 checkpoint，必須回到核心快照重新補齊。
    legacy_stuck_picks = (current_stage == "picks" and
                          int(progress.get("total") or 0) == 2)
    # 舊版預設 stage=industry；若今日排行榜未建立，代表核心階段尚未完成，先刷新組合快照。
    force_portfolio_refresh = legacy_stuck_picks or (current_stage == "industry" and not rank_ready)

    if current_stage == "done" and portfolio_ready and rank_ready:
        monthly_status = archive_monthly_reviews_if_due(today)
        return (f"{today} 的每日紀錄已完成；組合紀錄完整 {len(user_ids)}/{len(user_ids)}、"
                f"排行榜名次 {rank_rows_today} 筆；{monthly_status}。")

    if force_portfolio_refresh or not portfolio_ready:
        current_stage = "portfolio"
        progress = {"stage": "portfolio", "index": 0, "total": len(user_ids)}
        _job_mark_progress(job_name, "portfolio", 0, len(user_ids))
    elif not rank_ready and stage_order.get(current_stage, 0) > stage_order["rank"]:
        current_stage = "rank"
        progress = {"stage": "rank", "index": 0, "total": 1}
        _job_mark_progress(job_name, "rank", 0, 1)

    def reached(stage):
        return stage_order.get(current_stage, 0) > stage_order[stage]

    taiex_close = None
    portfolio_saved = len(user_ids) if portfolio_ready else 0
    portfolio_skipped = 0
    portfolio_missing_codes = {}
    rank_saved = rank_rows_today if rank_ready else 0
    if not reached("portfolio"):
        # 本次若重新建組合快照，統計從零計起；完整性以實際寫入結果為準。
        portfolio_saved = 0
        portfolio_skipped = 0
        # 先取得同日正式加權指數收盤，確保組合報酬與大盤曲線使用同一資料日。
        try:
            taiex = fetch_taiex_summary()
            if (not taiex or not taiex.get("close") or
                    not _market_date_matches(taiex.get("date"), today) or
                    not taiex.get("close_is_final")):
                raise ValueError("尚未取得同日 TWSE MIS 正式收盤加權指數")
            taiex_close = float(str(taiex["close"]).replace(",", ""))
            if taiex_close <= 0:
                raise ValueError("加權指數收盤值無效")
        except Exception as exc:
            _job_mark_progress(job_name, "portfolio", 0, len(user_ids))
            print(f"⚠️ 每日組合快照等待同日正式大盤收盤：{exc}")
            return f"{today} 尚未取得同日正式加權指數收盤，未寫入不完整的組合／排行榜資料；請稍後重試。"

        # 同一次批次取得全部使用者的持股，再一次抓齊跨使用者的股票代號；
        # 不讓每位使用者分別打行情 API，也不讓 Yahoo 舊日 K 補成今日收盤。
        positions_by_user = {}
        all_codes = []
        for uid in user_ids:
            try:
                positions = merge_positions(get_positions(uid))
            except Exception as exc:
                print(f"⚠️ 讀取每日快照持股失敗 {uid}: {exc}")
                positions = []
            positions_by_user[str(uid).strip()] = positions
            all_codes.extend(str(p.get("code") or "").strip() for p in positions
                             if p.get("code"))
        all_codes = list(dict.fromkeys(code for code in all_codes if code))

        # 用股票主檔決定上市／上櫃市場別；未知代號才讓 MIS 同時查兩種市場。
        try:
            _load_stock_info_file_cache()
        except Exception:
            pass
        raw_market_map = _market_cache.get("map") or {}
        suffix_map = {}
        for code in all_codes:
            market = str(raw_market_map.get(code) or "").strip().lower()
            if market in ("上市", "twse", "listed", "tw", "tse"):
                suffix_map[code] = ".TW"
            elif market in ("上櫃", "上柜", "tpex", "otc", "two"):
                suffix_map[code] = ".TWO"

        def valid_close_quote(q):
            if not isinstance(q, dict):
                return False
            try:
                close = float(q.get("close") or 0)
            except (TypeError, ValueError):
                return False
            quote_date = str(q.get("close_date") or "").replace("-", "")[:8]
            source = str(q.get("source") or "")
            return (close > 0 and quote_date == today_key and
                    bool(q.get("close_is_final")) and
                    source.startswith(("TWSE MIS", "TWSE MI_INDEX", "TPEx 官方日收盤")))

        quotes = {}
        if all_codes:
            try:
                quotes = {code: quote for code, quote in
                          _fetch_official_daily_close_quotes(all_codes, market_suffix=suffix_map).items()
                          if valid_close_quote(quote)}
                print(f"⚡ 每日組合優先官方盤後收盤：{len(quotes)}/{len(all_codes)} 檔", flush=True)
            except Exception as exc:
                print(f"⚠️ 每日組合官方盤後優先讀取失敗：{type(exc).__name__}")
            missing_codes = [code for code in all_codes if not valid_close_quote(quotes.get(code))]
            if missing_codes:
                try:
                    mis_quotes = _fetch_twse_mis_quotes(
                        missing_codes, market_suffix=suffix_map,
                        force_refresh=True, cache_result=False, quick_mode=True)
                    quotes.update({code: quote for code, quote in mis_quotes.items()
                                   if valid_close_quote(quote)})
                except Exception as exc:
                    print(f"⚠️ 每日組合官方行情批次失敗：{exc}")

            # MIS 缺漏只針對缺少的代號補抓兩輪；所有請求仍只用官方當日資料。
            for retry_round in range(1, 3):
                missing_codes = [code for code in all_codes
                                 if not valid_close_quote(quotes.get(code))]
                if not missing_codes:
                    break
                print(f"⚠️ 每日組合行情補抓第 {retry_round}/2 輪：缺 {len(missing_codes)} 檔")
                try:
                    retry_quotes = _fetch_twse_mis_quotes(
                        missing_codes,
                        market_suffix={c: suffix_map[c] for c in missing_codes if c in suffix_map},
                        force_refresh=True, cache_result=False, quick_mode=True)
                    for code, quote in retry_quotes.items():
                        if valid_close_quote(quote):
                            quotes[code] = quote
                except Exception as exc:
                    print(f"⚠️ 每日組合行情補抓第 {retry_round} 輪失敗：{exc}")

            # 交易所連線失敗時馬上再試（最多三次），不必等下一輪整份重跑。
            for attempt in range(1 + len(CLOSE_RECONNECT_SECONDS)):
                missing_official = [code for code in all_codes if not valid_close_quote(quotes.get(code))]
                if not missing_official:
                    break
                if attempt:
                    wait = _official_close_reconnect_wait()
                    if wait is None:
                        break
                    print("⏳ 官方收盤連線失敗，%.0f 秒後重試 %d/%d（缺 %d 檔）" % (
                        wait, attempt, len(CLOSE_RECONNECT_SECONDS), len(missing_official)), flush=True)
                    time.sleep(wait + 0.1)
                try:
                    official_quotes = _fetch_official_daily_close_quotes(
                        missing_official,
                        market_suffix={code: suffix_map[code] for code in missing_official
                                       if code in suffix_map})
                    quotes.update({code: quote for code, quote in official_quotes.items()
                                   if valid_close_quote(quote)})
                    if official_quotes:
                        print("⚡ 每日組合快照由 TWSE/TPEx 官方盤後資料補齊 %s/%s 檔" % (
                            sum(1 for code in all_codes if valid_close_quote(quotes.get(code))), len(all_codes)), flush=True)
                except Exception as exc:
                    print("⚠️ 每日組合官方盤後備援失敗：%s" % type(exc).__name__, flush=True)

        # Only replace a user's snapshot after all same-day official closes are
        # validated. save_portfolio_snapshot uses UPSERT; never delete valid
        # users' snapshots merely because another user's quote is unavailable.
        _job_mark_progress(job_name, "portfolio", 0, len(user_ids))
        for idx, uid in enumerate(user_ids):
            uid_key = str(uid).strip()
            positions = positions_by_user.get(uid_key) or []
            if not positions:
                portfolio_skipped += 1
                _job_mark_progress(job_name, "portfolio", idx + 1, len(user_ids))
                continue
            missing_codes = [str(p.get("code") or "").strip() for p in positions
                             if not valid_close_quote(quotes.get(str(p.get("code") or "").strip()))]
            if missing_codes:
                portfolio_missing_codes[uid_key] = missing_codes
                portfolio_skipped += 1
                print(f"⚠️ 組合收盤快照未保存 {uid_key}：官方同日收盤行情缺 {','.join(missing_codes[:12])}")
                _job_mark_progress(job_name, "portfolio", idx + 1, len(user_ids))
                continue

            total_value = 0.0
            total_cost = 0.0
            for position in positions:
                code = str(position.get("code") or "").strip()
                quote = quotes[code]
                total_value += float(quote["close"]) * float(position.get("shares") or 0)
                total_cost += float(position.get("cost") or 0) * float(position.get("shares") or 0)
            if total_value <= 0 or not save_portfolio_snapshot(
                    uid, total_value, total_cost, taiex_close):
                portfolio_skipped += 1
            else:
                portfolio_saved += 1
            _job_mark_progress(job_name, "portfolio", idx + 1, len(user_ids))

        portfolio_ready, missing_users = portfolio_status()
        if not portfolio_ready:
            _job_mark_progress(job_name, "portfolio", len(user_ids), len(user_ids))
            missing_text = ",".join(str(uid) for uid in (missing_users or [])[:8])
            codes_text = "; ".join(
                f"{uid}:{','.join(codes[:8])}" for uid, codes in list(portfolio_missing_codes.items())[:5])
            return (f"今日組合紀錄尚未完整：成功 {portfolio_saved} 位、略過 {portfolio_skipped} 位；"
                    f"缺少使用者 {missing_text or '待確認'}；缺價代號 {codes_text or '待確認'}。"
                    "已暫緩排行榜資料，避免使用不完整的組合報酬計算排名。")

        # 排行榜 stage 自己會清理快取並只啟動一次強制重算；這裡不能呼叫
        # clear_leaderboard_cache()，它會額外啟動一個背景重算，反而拖慢今日快照。
        _job_mark_progress(job_name, "rank", 0, 1)
        current_stage = "rank"

    if not reached("rank"):
        rank_saved = save_leaderboard_rank_snapshots(snapshot_date=today)
        rank_ready, rank_rows_today, member_count = leaderboard_status()
        if not rank_ready:
            print(f"⚠️ 今日排行榜快照尚未完整：保存名次 {rank_saved} 筆，頁面／名次列仍未確認完成")
            _job_mark_progress(job_name, "rank", 0, 1)
            return (f"今日組合報酬資料已完成；排行榜資料尚未確認完成（本次名次 {rank_saved} 筆），"
                    "保留 rank checkpoint，請稍後重試。")
        # 核心排名已保存，立刻將 checkpoint 往下推；較慢的產業快照不能讓每日排名
        # 一直顯示 rank 0/1，也不能逼下一次重跑重新計算排行榜。
        _job_mark_progress(job_name, "industry", 0, 1)
        current_stage = "industry"
    else:
        ind_perf_saved = 0

    if core_only_recovery:
        # The web-triggered recovery exists to restore the daily portfolio and
        # leaderboard essentials. Keep full-market selection work on its
        # scheduled warm-up path, where the memory guard is already applied.
        return (f"{today} 的持股與排行榜核心資料已完成；網頁自動恢復略過產業、自選及全市場選股掃描，"
                "等待既有 warm-up／排程更新選股資料。")

    if taiwan_now().hour >= 14:
        service = _short_term_service
        if service is not None:
            try:
                service.trigger = "每日收盤排程"
                service.payload(schedule=True, quote_only=True)
            except Exception as exc:
                print("⚠️ 短線收盤排程未啟動：%s" % type(exc).__name__, flush=True)

    def optional_stage_ready(stage, reserve_mb=LIGHT_STAGE_RESERVE_MB):
        # Check the container budget before each expensive unit of work. Leave
        # the last durable checkpoint intact so deferred work is not marked done.
        rss_mb = _current_process_rss_bytes() / (1024 * 1024)
        safe = _background_work_memory_safe(reserve_mb=reserve_mb, label=f"每日快照 {stage}")
        print(f"🧠 每日快照階段 {stage} RSS={rss_mb:.1f}MiB "
              f"reserve={reserve_mb}MiB admitted={safe}", flush=True)
        return safe

    def deferred(stage):
        return (f"{today} 的持股與排行榜核心資料已完成；記憶體餘裕不足，"
                f"暫緩 {stage}，保留進度與上次完整資料，未標記全部完成。")

    # 月度回顧很輕，先存；放在最後的話，後面任何一段因記憶體暫緩，月底那天就會漏存。
    try:
        monthly_status = archive_monthly_reviews_if_due(today)
    except Exception as exc:
        print("⚠️ 月度回顧封存失敗：%s" % type(exc).__name__, flush=True)
        monthly_status = "月度回顧暫未封存"
    ind_saved = 0
    if not reached("industry"):
        if not optional_stage_ready("industry"):
            return deferred("industry")
        try:
            stats = get_industry_momentum(fetch_monthly_revenue() or {},
                                          get_industry_map() or {})
            save_industry_momentum(stats)
            ind_saved = len(stats)
        except Exception as exc:
            print(f"❌ 產業動能快照失敗: {exc}")
            # 核心組合／排行榜快照已完成，非核心產業資料失敗不阻斷每日工作。
        if not optional_stage_ready("industry-performance"):
            return deferred("industry")
        try:
            ind_perf_saved = save_industry_recent_performance()
        except Exception as exc:
            print(f"❌ 產業近期表現快照失敗: {exc}")
            ind_perf_saved = 0
        _job_mark_progress(job_name, "watchlist", 0, 0)
        progress = {"stage": "watchlist", "index": 0, "total": 0}
        current_stage = "watchlist"

    wl_users = get_all_watchlist_user_ids()
    wl_saved = 0
    if not reached("watchlist"):
        _job_mark_progress(job_name, "watchlist", 0, len(wl_users))
        for idx, uid in enumerate(wl_users):
            if not optional_stage_ready("watchlist"):
                return deferred("watchlist")
            codes = get_user_watchlist(uid)
            if codes:
                try:
                    scores = compute_watchlist_scores(codes)
                    if scores:
                        save_watchlist_scores(uid, scores)
                        wl_saved += 1
                except Exception as exc:
                    print(f"❌ 自選股評分快照失敗 {uid}: {exc}")
            _job_mark_progress(job_name, "watchlist", idx + 1, len(wl_users))
        _job_mark_progress(job_name, "picks", 0, 3)
        progress = {"stage": "picks", "index": 0, "total": 3}
        current_stage = "picks"

    picks_saved = 0
    pick_failures = []
    if not reached("picks"):
        modes = ("blackhorse", "radar", "turning")
        start = (int(progress.get("index") or 0)
                 if original_stage == "picks" and
                 int(progress.get("total") or 0) == len(modes) and
                 not legacy_stuck_picks else 0)
        _job_mark_progress(job_name, "picks", start, len(modes))
        for idx, mode in enumerate(modes):
            if idx < start:
                continue
            if mode != "turning" and _record_closing_picks(mode):
                picks_saved += 5
                _job_mark_progress(job_name, "picks", idx + 1, len(modes))
                continue
            if not optional_stage_ready(
                    f"picks-{mode}", reserve_mb=LIGHT_STAGE_RESERVE_MB if mode == "turning" else 120):
                return deferred("picks")
            try:
                if mode == "turning":
                    picks_saved += save_turning_picks()
                else:
                    rows, _skipped, _mom = compute_screener_rows(mode)
                    picks_saved += save_picks(mode, _radar_rule_picks(rows) if mode == "radar" else _ranked_picks(rows))
            except Exception as exc:
                print(f"❌ {mode} 選股名單快照失敗，繼續後續階段: {exc}")
                pick_failures.append(mode)
            _job_mark_progress(job_name, "picks", idx + 1, len(modes))
        _job_mark_progress(job_name, "done", 1, 1)
        current_stage = "done"

    if taiex_close is None and portfolio_ready:
        try:
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute("SELECT MAX(taiex_close) FROM portfolio_snapshots WHERE snapshot_date=%s", (today,))
                taiex_close = (cur.fetchone() or [None])[0]
                cur.close()
            finally:
                release_db_connection(conn)
        except Exception as exc:
            print(f"⚠️ 讀取今日組合快照所用大盤收盤值失敗：{exc}")

    missing_after = get_missing_portfolio_snapshot_user_ids(today)
    if missing_after is None:
        portfolio_status_text = "；組合紀錄完整性待確認"
    elif missing_after:
        portfolio_status_text = (f"；組合紀錄尚缺 {len(missing_after)} 位："
                                 f"{','.join(str(uid) for uid in missing_after[:5])}")
    else:
        portfolio_status_text = f"；組合紀錄完整 {len(user_ids)}/{len(user_ids)}"
    pick_status = (f"；選股失敗但未阻斷核心資料：{','.join(pick_failures)}"
                   if pick_failures else "")
    return (f"組合報酬資料 {portfolio_saved}/{len(user_ids)}（略過 {portfolio_skipped}）、"
            f"排行榜名次紀錄 {rank_saved} 筆、今日排行榜資料日已驗證、"
            f"自選評分資料 {wl_saved}/{len(wl_users)}、產業動能 {ind_saved}、"
            f"選股名單 {picks_saved}、產業近期表現 {ind_perf_saved}、大盤收盤 {taiex_close}"
            f"{portfolio_status_text}{pick_status}；{monthly_status}")


@app.route("/db-stats", methods=["POST", "GET"])
def db_stats():
    """資料庫用量診斷。用法：/db-stats?token=..."""
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)

    rows, total = get_db_stats()
    if not rows:
        return "查詢失敗，請看 Render Logs。", 200

    def mb(b):
        return f"{b / 1024 / 1024:.1f} MB"

    lines = [f"資料庫總用量：{mb(total)}　（Supabase 免費方案上限 500 MB）",
             "（含 Supabase 內建的 auth 等系統 schema；下表只列你自己的資料表）",
             "=" * 58, "",
             f"{'資料表':26}{'筆數':>11}{'大小':>11}   保留期限",
             "-" * 58]
    own = 0
    for name, n, size in rows:
        keep = RETENTION_DAYS.get(name)
        policy = f"保留 {keep[1]} 天" if keep and keep[1] else (
            "過期即刪" if keep else "不刪")
        own += size or 0
        lines.append(f"{name:26}{n or 0:>10,} 筆{mb(size):>11}   {policy}")

    pct = total / (500 * 1024 * 1024) * 100
    lines += ["-" * 58,
              f"自己的資料表合計：{mb(own)}",
              f"整個資料庫：{mb(total)}　已使用約 {pct:.1f}%"]
    if pct > 70:
        lines.append("⚠️ 超過七成，建議清理舊資料或縮短保留期限")
    else:
        lines.append("用量正常，暫時不需要處理")
    return plain_text_page(lines), 200


@app.route("/cron/cleanup", methods=["POST", "GET"])
def cron_cleanup():
    """
    依保留期限清掉舊資料。建議每週跑一次（例如週日凌晨）。

    只刪超過期限的，不動近期資料；每張表分開執行，
    某一張刪失敗不影響其他張——清理是維運工作，
    不該因為一個錯誤就整批停擺。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)

    results = []
    for table, (col, days) in RETENTION_DAYS.items():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            if days:
                cursor.execute(
                    f"DELETE FROM {table} WHERE {col} < CURRENT_DATE - %s", (days,))
            else:
                # web_sessions／oauth_login_states 存的是到期時間，過期就沒有保留價值
                cursor.execute(f"DELETE FROM {table} WHERE {col} < NOW()")
            deleted = cursor.rowcount
            conn.commit()
            cursor.close()
            results.append(f"{table}: 刪除 {deleted:,} 筆")
        except Exception as e:
            conn.rollback()
            print(f"❌ 清理 {table} 失敗: {e}")
            results.append(f"{table}: 失敗（{e}）")
        finally:
            release_db_connection(conn)

    _rows, total = get_db_stats()
    return ("清理完成\n" + "\n".join(results)
            + f"\n\n目前總用量：{total / 1024 / 1024:.1f} MB"), 200


@app.route("/cron/warmup", methods=["POST", "GET"])
def cron_warmup():
    """
    預熱當天的中繼資料快取（法人、月營收、估值、產業別、名稱對照）。

    這些資料一天只需抓一次，但快取是「當天第一次呼叫時」才填的——
    代表每天第一個使用者要獨自承擔全部的抓取時間（可能數十秒），
    後面的人才享受得到快取。把這件事交給機器人自己在開盤前做完，
    使用者任何時候進來都是熱的。

    建議排在交易日早上 08:00 之前跑一次，收盤抓完 T86 之後再跑一次。
    """
    secret = request.args.get("token")
    expected_secret = os.environ.get("CRON_SECRET")
    if not expected_secret or secret != expected_secret:
        abort(403)

    now = taiwan_now()
    if now.weekday() < 5 and now.hour >= 15:
        _refresh_in_thread(_store_foreign_futures)
    _refresh_in_thread(_warm_home_cards)
    return run_in_background("預熱快取", _do_warmup), 200


def _warm_current_position_quotes():
    """預熱目前持股主頁需要的 1d 真實行情，直接填入既有歷史日線快取。"""
    if taiwan_today().weekday() >= 5:
        return 0, 0, 0, "週末略過"
    user_ids = get_all_position_user_ids()
    codes = set()
    user_codes = {}
    for uid in user_ids:
        try:
            positions = merge_positions(get_positions(uid))
            user_codes[str(uid).strip()] = sorted({
                str(position.get("code") or "").strip()
                for position in positions if position.get("code")})
            for position in positions:
                code = str(position.get("code") or "").strip()
                if code:
                    codes.add(code)
        except Exception as exc:
            print(f"⚠️ 預熱使用者 {uid} 持股失敗: {exc}")
    if not codes:
        return len(user_ids), 0, 0, "沒有持股"
    # 主頁的即時價格、今日損益與權重只需要 1d；較重的一年走勢改成
    # 使用者展開個別持股時才載入，避免每次打開頁面都下載不必要的歷史資料。
    prices = get_realtime_stocks_bulk(sorted(codes), workers=12, rng="1d")
    valid = sum(1 for value in prices.values() if value)
    saved_users = 0
    for uid, user_code_list in user_codes.items():
        if _save_line_holdings_quote_snapshot(uid, user_code_list, prices or {}):
            saved_users += 1
    print("⚡ LINE 持股行情快照預熱完成 %s/%s 位使用者" % (
        saved_users, len(user_codes)), flush=True)
    return len(user_ids), len(codes), valid, "完成"


def _guarded_background_stage(label, fn, reserve_mb=LIGHT_STAGE_RESERVE_MB):
    """Admit each expensive stage against the container budget, not just the job."""
    rss = _current_process_rss_bytes() / (1024 * 1024)
    safe = _background_work_memory_safe(reserve_mb=reserve_mb, label=label)
    print(f"🧠 背景階段 {label} RSS={rss:.1f}MiB reserve={reserve_mb}MiB admitted={safe}",
          flush=True)
    if not safe:
        raise RuntimeError(f"{label} 暫緩：保留網站記憶體與上次完整快照")
    try:
        return fn()
    finally:
        after = _current_process_rss_bytes() / (1024 * 1024)
        print(f"🧠 背景階段結束 {label} RSS={after:.1f}MiB（增加 {after - rss:+.1f}）", flush=True)


def _warm_home_cards():
    """首頁大盤多空與籌碼專區：先在伺服器備好，使用者進首頁時直接是完整內容。"""
    try:
        _refresh_market_pulse()
        _refresh_home_chips()
    except Exception as exc:
        print("⚠️ 首頁卡片預熱失敗：%s" % type(exc).__name__, flush=True)


def _do_warmup():
    warmup_started_at = taiwan_now()
    done = [_run_taiex_reduction_alerts()]
    shared_data = {}
    for label, fn in [
        # 預熱必須取得全市場法人資料，不能引用只存在於首頁請求中的 position_codes。
        # 不帶 codes 時會走完整上市／上櫃資料流程並更新共享快取與資料庫。
        ("法人", fetch_institutional_data),
        # Warm-up 是每日固定的背景入口；月營收不能走 homepage=True，
        # 因為 homepage 模式刻意只讀快照、不問官方。這裡強制重新確認
        # 「每一市場目前真正已公告的最新月份」，已公告就切新月份，
        # 尚未公告就沿用資料庫最新已公告月份。
        ("月營收", lambda: fetch_monthly_revenue(force_refresh=True, homepage=False)),
        ("估值", fetch_valuation),
        ("產業別", get_industry_map),
        ("名稱對照", get_name_map),
    ]:
        try:
            data = _guarded_background_stage(label, fn, reserve_mb=LIGHT_STAGE_RESERVE_MB)
            shared_data[label] = data or {}
            done.append(f"{label} {len(data) if data else 0}")
        except Exception as e:
            print(f"❌ 預熱 {label} 失敗: {e}")
            shared_data[label] = {}
            done.append(f"{label} 失敗")

    # warmup 明確把共享資料保存一次，跨 Render worker／重啟可直接讀取。
    # 各 loader 本身也有保存與資料庫 fallback；這裡的再次保存只在有完整資料時執行，
    # 失敗不得讓既有 warmup 或網站功能中斷。
    snapshot_jobs = [
        ("monthly_revenue", shared_data.get("月營收"),
         _revenue_cache.get("source"), _revenue_cache.get("source_date"),
         {"period": str(_revenue_cache.get("period") or ""), "filled": True}),
        ("valuation", shared_data.get("估值"),
         _valuation_cache.get("source"), _valuation_cache.get("source_date"),
         {}),
    ]
    for snapshot_key, payload, source_kind, source_date, meta in snapshot_jobs:
        if not isinstance(payload, dict) or not payload:
            done.append(f"{snapshot_key} 資料略過")
            continue
        # shared/history 是既有資料的 fallback，不刷新 computed_at，避免來源中斷時
        # 每次 warmup 都讓舊資料永久延命；external/file 才代表本次可確認的新資料。
        if source_kind not in ("external", "file"):
            done.append(f"{snapshot_key} 資料保留原來源（{source_kind or '未知'}）")
            continue
        try:
            saved = _save_shared_data_snapshot(
                snapshot_key, payload, data_date=source_date or taiwan_today(),
                source_meta={"source": f"warmup:{source_kind}", **{
                    k: v for k, v in meta.items() if v}},
            )
            done.append(f"{snapshot_key} 資料{'已保存' if saved else '未保存'}")
        except Exception as e:
            print(f"⚠️ 預熱保存共享快照 {snapshot_key} 失敗: {e}")
            done.append(f"{snapshot_key} 資料失敗")

    names = shared_data.get("名稱對照") or {}
    industries = shared_data.get("產業別") or {}
    markets = shared_data.get("市場") or {}
    if names or industries or markets:
        try:
            saved = _save_shared_data_snapshot(
                "stock_info_map", {"names": names, "industries": industries,
                                    "markets": markets},
                data_date=taiwan_today(),
                source_meta={"source": "warmup", "name_count": len(names),
                             "industry_count": len(industries),
                             "market_count": len(markets)},
            )
            done.append(f"stock_info 資料{'已保存' if saved else '未保存'}")
        except Exception as e:
            print(f"⚠️ 預熱保存 stock_info 快照失敗: {e}")
            done.append("stock_info 資料失敗")
    else:
        done.append("stock_info 資料略過")

    # 籌碼超人與 LINE／網頁共用同一份近十日法人整理。17:00／20:00
    # 收盤後 warmup 強制刷新；其他時段只讀有效快照，避免重複做五組分類查詢。
    try:
        chips_result = _guarded_background_stage("籌碼超人", lambda: build_chips_payload(
            force_refresh=taiwan_now().hour >= 16, persist=True),
            reserve_mb=RADAR_LIGHT_SCAN_RESERVE_MB)
        # 16:00 前只讀舊快照；若它落後最新法人交易日，趁沒人看時先補算好。
        _refresh_chips_if_behind(chips_result)
        chips_payload = chips_result.get("payload") or {}
        chips_state = ("資料日 " + str(chips_result.get("data_date"))
                       if chips_result.get("data_date") else "資料不足")
        done.append(f"籌碼超人 {chips_state}（{chips_result.get('source') or '未知來源'}）")
    except Exception as e:
        print(f"❌ 預熱籌碼超人失敗: {e}")
        done.append("籌碼超人 失敗")

    # ETF 商品指標先批次抓取並跨 worker 保存；不可讓每張商品卡片各自打 TWSE。
    # 這些欄位包含官方資產規模、官方收盤價、年初至今均成交與受益人次。
    try:
        metrics_payload = _guarded_background_stage("ETF商品指標", lambda: fetch_twse_etf_product_metrics(
            force_reload=taiwan_now().hour >= 16))
        done.append("ETF官方商品指標 %s 檔" % len(metrics_payload or {}))
    except Exception as e:
        print(f"❌ 預熱 ETF 官方商品指標失敗: {e}")
        done.append("ETF官方商品指標 失敗")

    # ETF 配息資料先批次抓取並跨 worker 保存；不可讓每張商品卡片各自打 TWSE。
    # 若官方頁暫時不可用，保留既有快取／unknown，不把失敗當作零配息。
    try:
        distribution_payload = _guarded_background_stage("ETF配息", lambda: fetch_twse_etf_distribution_history(
            force_reload=taiwan_now().hour >= 16))
        done.append("ETF官方配息 %s 檔有已發生紀錄" % len(distribution_payload or {}))
    except Exception as e:
        print(f"❌ 預熱 ETF 官方配息失敗: {e}")
        done.append("ETF官方配息 失敗")

    # ETF 商品排名使用真實日收盤序列，在固定 warmup 建立，避免查 ETF 時
    # 才同步抓取全市場商品；排名快照另存共享資料，跨 Render worker 可直接使用。
    if taiwan_now().hour >= 16:
        try:
            _existing_ranking, ranking_fresh, _ranking_source = _load_etf_product_ranking_snapshot()
            ranking_payload = _guarded_background_stage("ETF排名", lambda: build_etf_product_rankings(
                force_refresh=not ranking_fresh), reserve_mb=LIGHT_STAGE_RESERVE_MB)
            done.append("ETF排名 %s（資料日 %s）" % (
                "已整合" if ranking_payload.get("categories") else "資料不足",
                ranking_payload.get("market_data_date") or "未標日期"))
        except Exception as e:
            print(f"❌ 預熱 ETF 商品排名失敗: {e}")
            done.append("ETF排名 失敗")

    # 轉折觀察與籌碼超人共用 T86 與行情來源；在 warmup 先建立共享結果，
    # 避免第一位使用者進頁面時才並行抓取數十檔 3mo 行情。
    try:
        turning_result = _guarded_background_stage("轉折觀察", lambda: build_turning_observation(
            limit=60, prior_days=5, force_refresh=False), reserve_mb=100)
        turning_date = turning_result.get("data_date") or "資料不足"
        done.append(f"轉折觀察 {len(turning_result.get('items') or [])} 檔（資料日 {turning_date}）")
    except Exception as e:
        print(f"❌ 預熱轉折觀察失敗: {e}")
        done.append("轉折觀察 失敗")

    # 今日完整首頁最慢的外部資料是持股即時行情；交易日先預熱到既有
    # 分時段記憶體快取，官方報價可覆寫最新價格。週末不把最新收盤誤當成今日行情。
    try:
        user_count, code_count, valid_count, state = _guarded_background_stage(
            "持股行情", _warm_current_position_quotes, reserve_mb=LIGHT_STAGE_RESERVE_MB)
        done.append(f"持股行情 {valid_count}/{code_count} 檔（{user_count} 人，{state}）")
    except Exception as e:
        print(f"❌ 預熱持股行情失敗: {e}")
        done.append("持股行情 失敗")

    # 順便把雷達的候選池也算好，使用者進來就是快取命中；
    # 黑馬不在這裡掃：全市場掃描佔用最多，黑馬名單由選股頁和收盤快照更新。
    # compute_screener_rows 會在完整計算後保存 rows，若已命中持久化快照則不重掃 Yahoo。
    for mode in ("radar",):
        # Warmup has already prepared the critical shared datasets above. Full-market
        # scanners are optional; on a small single web instance, preserve page and
        # trade availability when memory headroom is low.
        if not _background_work_memory_safe(reserve_mb=RADAR_LIGHT_SCAN_RESERVE_MB, label=f"預熱 {mode}"):
            done.append(f"{mode} 略過（保留網站記憶體；沿用最近資料）")
            continue
        stage_started = time.perf_counter()
        try:
            rows, _s, _m = compute_screener_rows(
                mode,
                # 預熱和盤中 producer 使用相同候選覆蓋率；由引擎分批補抓歷史。
                radar_deep_limit=(RADAR_SCHEDULED_DEEP_SCAN_LIMIT
                                  if mode == "radar" else None),
                price_workers=2 if mode == "radar" else 4,
            )
            persisted = _load_persisted_screener_snapshot(mode)
            elapsed = time.perf_counter() - stage_started
            if persisted and _screener_snapshot_valid_for_today(persisted):
                done.append(f"{mode} {len(rows)} 檔（資料 {persisted.get('source_date') or '未標日期'}；{elapsed:.1f}s）")
            else:
                source_date = (persisted or {}).get("source_date") or "未標日期"
                latest_date = _screener_source_date() or "未知"
                print(f"⚠️ 預熱 {mode} 快照未命中：快照資料日={source_date}，最新法人資料日={latest_date}，耗時={elapsed:.1f}s")
                done.append(f"{mode} {len(rows)} 檔（資料未命中；{elapsed:.1f}s）")
        except Exception as e:
            elapsed = time.perf_counter() - stage_started
            print(f"❌ 預熱 {mode} 失敗（{elapsed:.1f}s）: {e}")
            done.append(f"{mode} 失敗（{elapsed:.1f}s）")

    # 排行榜在正式收盤後整合；台股 13:30 收盤，不必等到 16:00。
    # 週末則使用最近一個交易日的已保存快照。
    if taiwan_today().weekday() >= 5 or _taiwan_post_close():
        try:
            # 若持久化頁面的曲線最新日還不是今天，收盤 warmup 必須重建一次；
            # 不能因快照仍在有效期限內就把前一交易日排名當成今日排名。
            if not _background_work_memory_safe(reserve_mb=LIGHT_STAGE_RESERVE_MB, label="預熱排行榜"):
                raise RuntimeError("排行榜暫緩：保留上次完整快照")
            persisted_rank = _load_persisted_leaderboard_page()
            persisted_date = (_leaderboard_date(persisted_rank.get("data_date"))
                              if persisted_rank else None)
            # force_rebuild refreshes the persisted page itself; cache clearing
            # would start a second rebuild outside this serialized job.
            _guarded_background_stage("排行榜", lambda: build_leaderboard(
                top_n=100, days=365, force_rebuild=True), reserve_mb=LIGHT_STAGE_RESERVE_MB)
            persisted_after = _load_persisted_leaderboard_page(allow_stale=True)
            with _leaderboard_cache_lock:
                rank_meta = dict(_leaderboard_cache.get((100, 365)) or {})
            if persisted_after:
                rank_date = persisted_after.get("data_date") or rank_meta.get("data_date")
                done.append("排行榜 資料已寫入（資料日 %s）" %
                            (rank_date or "未標日期"))
            else:
                done.append("排行榜 計算完成但資料未寫入（請查看後台記錄）")
        except Exception as e:
            print(f"❌ 預熱排行榜失敗: {e}")
            done.append("排行榜 失敗")
    else:
        done.append("排行榜 資料略過（等待收盤）")

    # 美股指數單獨更新一次。首頁讀的盤前快照是前一晚 18:xx 建立的，
    # 那時抓到的美股是「再前一晚」收盤；warmup 在 07:50 跑，
    # 美股已於約 04:00 收盤，這時抓到的才是最新一盤。
    try:
        us_count = _guarded_background_stage("美股指數", refresh_us_indices, reserve_mb=LIGHT_STAGE_RESERVE_MB)
        done.append(f"美股指數 {us_count}")
    except Exception as e:
        print(f"❌ 預熱美股指數失敗: {e}")
        done.append("美股指數 失敗")

    return "、".join(done)


@app.route("/cron/blackhorse-refresh", methods=["POST", "GET"])
def cron_blackhorse_refresh():
    from taiex_cron_auth import authorized, REPOSITORY
    audience = DEFAULT_WEB_BASE_URL.rstrip("/") + "/cron/blackhorse-refresh"
    workflow = REPOSITORY + "/.github/workflows/blackhorse-refresh.yml@refs/heads/main"
    if not authorized(request.headers, request.args.get("token"), os.environ.get("CRON_SECRET"),
                      audience=audience, workflow=workflow):abort(403)
    snap, _source = _screener_recent_snapshot("blackhorse")
    due, _age = _blackhorse_snapshot_due(snap)
    started = False
    if request.method == "POST" and due:
        started = _start_screener_background_refresh("blackhorse", intraday=False, price_workers=2)
    with _SCREENER_REFRESH_LOCK:
        running = bool(started or _SCREENER_REFRESH_RUNNING.get("blackhorse"))
    return jsonify(ok=True, state="building" if running else "stale" if due else "fresh",
        building=running, stale=due, count=len((snap or {}).get("rows") or []),
        institution_date=str((snap or {}).get("source_date") or ""),
        quote_date=((snap or {}).get("source_meta") or {}).get("quote_date"),
        computed_at=str((snap or {}).get("computed_at") or ""))


@app.route("/cron/review-refresh", methods=["POST", "GET"])
def cron_review_refresh():
    from taiex_cron_auth import authorized, REPOSITORY
    audience = DEFAULT_WEB_BASE_URL.rstrip("/") + "/cron/review-refresh"
    workflow = REPOSITORY + "/.github/workflows/review-refresh.yml@refs/heads/main"
    if not authorized(request.headers, request.args.get("token"), os.environ.get("CRON_SECRET"),
                      audience=audience, workflow=workflow):abort(403)
    if request.method == "POST":
        build_workbench_review_payload()
        etf_now = taiwan_now()
        if etf_now.hour >= 19 and etf_now.weekday() < 5:
            run_in_background(ACTIVE_ETF_SYNC_JOB, _refresh_active_etf_after_close)
    cached, building = review_refresh_state()
    fresh = _workbench_review_snapshot_complete(cached) and time.time()-float(cached.get("at") or 0)<_WORKBENCH_REVIEW_CACHE_SECONDS
    return jsonify(ok=True,state="building" if building else "fresh" if fresh else "deferred",
        building=building,computed_at=cached.get("computed_at"),
        missing_quotes=cached.get("missing_quotes",0),
        factors={key:{"samples":(value or {}).get("n",0),"groups":len((value or {}).get("groups") or [])}
                 for key,value in (cached.get("factor_data") or {}).items()},
        modes={key:{"recommendations":(value or {}).get("total_picks",0),
                    "samples":sum(v.get("n",0) for v in ((value or {}).get("horizons") or {}).values())}
               for key,value in (cached.get("evaluations") or {}).items()})

_market_monitor_lock = threading.Lock()

_market_monitor_reported = {}


def _check_market_freshness(now):
    """Observe saved data and request recovery through existing memory guards."""
    today = now.date()
    clock = now.hour, now.minute
    intraday = (9, 0) <= clock < (13, 35)
    closing = (13, 45) <= clock < (17, 0)
    if not (intraday or closing) or not is_twse_trading_day(today):
        return {"state": "outside_session"}
    if intraday:
        if not SHORT_TERM_SCAN_ENABLED:
            return {"state": "paused", "target": "short_term", "date": today.isoformat()}
        status = _short_term_service.monitor_intraday()
        return dict(status, target="short_term", date=today.isoformat())
    if closing:
        _schedule_daily_snapshot_recovery()
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = 5000")
                # Inspect the committed page and matching rank rows without decoding the graph in Python.
                cur.execute("""
                    SELECT NOT EXISTS (SELECT 1 FROM leaderboard_members), (
                        SELECT s.computed_at FROM shared_data_snapshots AS s
                        WHERE s.snapshot_key = 'leaderboard_page' AND s.data_date = %s
                          AND s.source_meta->>'schema_version' = '10'
                          AND jsonb_typeof(s.payload->'boards') = 'object'
                          AND jsonb_typeof(s.payload->'graph') = 'object'
                          AND NOT EXISTS (
                              SELECT 1 FROM unnest(ARRAY['short', 'long', 'season', 'month']) AS b(board)
                              WHERE jsonb_array_length(COALESCE(s.payload->'boards'->b.board, '[]'::jsonb)) > (
                                  SELECT COUNT(*) FROM leaderboard_rank_snapshots r
                                  WHERE r.snapshot_date = s.data_date AND r.board = b.board)))
                """, (today,))
                no_members, saved_at = cur.fetchone()
        finally:
            release_db_connection(conn)
        ready = no_members or saved_at is not None
        state = "fresh" if ready else "stalled" if clock >= (14, 5) else "warming_up"
        return {"state": state, "target": "leaderboard", "date": today.isoformat(),
                "saved_at": saved_at.isoformat() if saved_at else None,
                "stale": [] if ready else ["saved_leaderboard"]}
    return {"state": "outside_session"}


def _run_market_monitor():
    now = taiwan_now()
    try:
        status = _check_market_freshness(now)
    except Exception as exc:
        target = "short_term" if now.hour < 13 or (now.hour == 13 and now.minute < 35) else "leaderboard"
        status = {"state": "unavailable", "target": target, "date": now.date().isoformat(),
                  "stale": [type(exc).__name__]}
    target = status.get("target")
    state = status["state"]
    if target and state != "warming_up":
        key = status["date"], state, tuple(status.get("stale", []))
        with _market_monitor_lock:
            previous = _market_monitor_reported.get(target)
            if previous != key:
                _market_monitor_reported[target] = key
        if previous != key:
            level = "ERROR" if state in {"stalled", "unavailable"} else "INFO"
            print(f"{level} 行情更新監控 {target} {status}", flush=True)
    return status

_leaderboard_performance_checked = False


def _check_leaderboard_performance_refresh():
    global _leaderboard_performance_checked
    if _leaderboard_performance_checked:
        return
    if _load_persisted_leaderboard_page(allow_stale=True):
        _leaderboard_performance_checked = True
    elif _background_work_memory_safe(reserve_mb=100, label="排行榜頁更新"):
        _maybe_refresh_leaderboard_background()


def _market_monitor_tick():
    interval = 300
    try:
        now = taiwan_now()
        _check_leaderboard_performance_refresh()
        _queue_industry_close_retry(now)
        try:
            _queue_company_events(now)
        except Exception as exc:
            print(f"公司動態排程暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_t86_revision(now)
            _queue_otc_fill(now)
        except Exception as exc:
            print(f"法人資料更正暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_zone_close(now)
        except Exception as exc:
            print(f"支撐壓力收盤檢查暫緩：{type(exc).__name__}", flush=True)
        try:
            _price_alerts.queue(now)
        except Exception as exc:
            print(f"價格提醒檢查暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_today_picks(now)
            _queue_deferred_snapshot(now)
        except Exception as exc:
            print(f"選股紀錄補存暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_trim_signal(now)
        except Exception as exc:
            print(f"加減碼訊號暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_swing_list(now)
        except Exception as exc:
            print(f"波段清單暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_caution()
        except Exception as exc:
            print(f"避雷暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_monthly_list(now)
            _queue_monthly_reminder(now)
        except Exception as exc:
            print(f"每月換暫緩：{type(exc).__name__}", flush=True)
        try:
            _queue_active_etf_market_sync(now)
            _queue_etf_research_bootstrap(now)
            _queue_etf_report_notice_seed(now)
            _arm_shadow_schedule(now)
        except Exception as exc:
            print(f"主動 ETF 自動同步暫緩：{type(exc).__name__}", flush=True)
        status = _run_market_monitor()
        if SHORT_TERM_SCAN_ENABLED and (now.hour >= 17 or ((now.hour, now.minute) >= (14, 20) and status.get("target") == "leaderboard"
                                and status["state"] == "fresh")) and is_twse_trading_day(now.date()):
            interval = 120
            _short_term_service.trigger = "收盤自動續掃"
            _short_term_service.payload(schedule=True, quote_only=True)
    except Exception as exc:
        print(f"⚠️ 收盤短線續掃暫緩：{type(exc).__name__}", flush=True)
    finally:
        timer = threading.Timer(interval, _market_monitor_tick)
        timer.daemon = True
        timer.start()


@app.route("/cron/short-term-live", methods=["POST", "GET"])
def cron_short_term_live():
    """Independent, staggered short-term scheduler; no dependency on Radar success."""
    from taiex_cron_auth import authorized, REPOSITORY
    audience = DEFAULT_WEB_BASE_URL.rstrip("/") + "/cron/short-term-live"
    workflow = REPOSITORY + "/.github/workflows/short-term-intraday.yml@refs/heads/main"
    if not authorized(request.headers, request.args.get("token"), os.environ.get("CRON_SECRET"),
                      audience=audience, workflow=workflow):
        abort(403)
    if request.method == "POST" and request.headers.get("X-Stockbot-Monitor") == "1":
        status = _run_market_monitor()
        if status["state"] != "outside_session" or taiwan_now().hour < 14:
            if SHORT_TERM_SCAN_ENABLED and status.get("target") == "leaderboard" and status["state"] == "fresh" and taiwan_now().hour >= 14:
                _short_term_service.payload(schedule=True, quote_only=True)
            return jsonify(ok=status["state"] not in {"stalled", "unavailable"}, monitor=status)
    if not SHORT_TERM_SCAN_ENABLED:
        return jsonify(ok=True, state="paused", building=False, complete=False, note="短線掃描暫停")
    service = _short_term_service
    if service is None:
        return jsonify(ok=False, state="unavailable"), 503
    intraday = _is_taiwan_intraday_window()
    now = taiwan_now()
    manual_close = request.headers.get("X-Stockbot-Manual-Close") == "1"
    allowed = intraday or (is_twse_trading_day(now.date()) and 14 <= now.hour < (24 if manual_close else 21))
    if request.method == "POST" and not allowed:
        return jsonify(ok=True, state="outside_session", note="目前非盤中或收盤更新時段，保留最近結果")
    if request.method == "POST":
        service.trigger = "獨立盤中排程" if intraday else "獨立收盤排程"
    result = service.payload(schedule=request.method == "POST")
    meta = result["meta"]
    building = bool(meta.get("building"))
    complete = bool(meta.get("scan_complete") and meta.get("signals_current"))
    state = "queued" if building else "fresh" if complete else "deferred"
    scope = meta.get("scope") or {}
    progress = meta.get("progress", 0) if building else meta.get("scanned", 0)
    total = scope.get("deep_total") or meta.get("progress_total", 0)
    counts = meta.get("position_counts") or {}
    if request.method == "POST":
        print("短線獨立排程：%s；進度 %s/%s；%s" % (
            state, progress, total, meta.get("error") or ""), flush=True)
    return jsonify(ok=True, state=state, building=building, complete=complete,
                   progress=progress, total=total, date=meta.get("date"),
                   memory_retry_at=meta.get("memory_retry_at"),
                   generated_at=meta.get("generated_at"), direction_counts=meta.get("direction_counts", {}),
                   confirmed=meta.get("total", 0)-counts.get("unknown", 0),
                   pending=counts.get("unknown", 0), failed=meta.get("failed", 0),
                   note=meta.get("error") or ("已確認保存全市場掃描結果" if complete else "背景接續中；排隊不代表掃描完成")), (202 if building else 200)


@app.route("/cron/radar-live", methods=["POST", "GET"])
def cron_radar_live():
    """既有盤中排程會檢查雷達與短線快照。"""
    secret = request.args.get("token")
    expected_secret = os.environ.get("CRON_SECRET")
    if not expected_secret or secret != expected_secret:
        abort(403)
    if not _is_taiwan_intraday_window():
        return "目前非台股一般盤中時段，未啟動盤中雷達資料。", 200
    # 只抓一批報價，很輕；放在記憶體檢查前面，雷達暫緩時通知照樣會送。
    threading.Thread(target=_key_level_tick, name="key-level-alerts", daemon=True).start()
    short_term_service = _short_term_service
    if short_term_service and short_term_service.intraday():
        run_in_background("短線盤中更新檢查", lambda: short_term_service.payload(schedule=True, quote_only=True))
    if not _background_work_memory_safe(reserve_mb=RADAR_LIGHT_SCAN_RESERVE_MB, label="盤中雷達"):
        with _SCREENER_REFRESH_LOCK:
            _SCREENER_REFRESH_ERRORS["radar"] = time.monotonic()
        print("⚠️ 雷達盤中排程暫緩：回收快取後仍無足夠記憶體，未完成更新", flush=True)
        return "目前網站記憶體負載較高，已保留最近雷達快照並略過本輪掃描。", 200
    # If Radar is already fresh, use this idle cron tick to refresh Blackhorse if due.
    # If Radar needs a full scan, Blackhorse is queued from the Radar completion path,
    # after the global screener compute lock has been released.
    if _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_REFRESH_DUE_SECONDS):
        _maybe_start_scheduled_blackhorse_refresh()
        return (f"最近 {RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS // 60} 分鐘已有盤中雷達資料；已檢查黑馬更新，本次雷達略過。", 200)
    with _SCREENER_REFRESH_LOCK:
        radar_scan_running = bool(_SCREENER_REFRESH_RUNNING.get("radar"))
    if radar_scan_running:
        return "已有雷達背景掃描正在執行，本次排程略過。", 200
    return run_in_background("盤中雷達快照", _do_scheduled_radar_live_snapshot), 200

_short_term_service = None
