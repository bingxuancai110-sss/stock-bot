"""主動 ETF 與影子基金：頁面、更新與通知。"""
import db_core
import etf_holdings_cache
import hashlib
import hmac
import html
import json
import os
import psycopg2
import re
import snapshot_cache
import threading
import time
import zlib
from background_jobs import _background_work_memory_safe, run_in_background
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from db_core import (
    _DB_CONN_CHECKOUT, _discard_idle_db_connections, connection_pool, get_db_connection,
    release_db_connection,
)
from etf_info import ETF_DISTRIBUTION_SHARED_MAX_AGE, ETF_DISTRIBUTION_SNAPSHOT_KEY, _etf_distribution_cache
from etf_rankings import _history_from_quote
from flask import abort, jsonify, make_response, redirect, request
from home_prices import _homepage_global_history_cache
from industry_pages import _industry_expected_close, _queue_industry_close_retry
from page_shell import render_loading_shell, respond_page, wants_fragment
from price_history import _etf_lookup_market
from shared_snapshots import (
    _load_shared_data_snapshot, _load_shared_data_snapshots_bulk, _save_shared_data_snapshot,
)
from stock_quotes import get_industry_map, industry_name
from tw_calendar import is_twse_trading_day, taiwan_now, taiwan_today
from urllib.parse import urlencode
from user_accounts import (
    add_watchlist_db, current_web_csrf_token, get_user_watchlist, inject_csrf_inputs, preserve_web_token,
    remove_watchlist_db, valid_web_csrf,
)
from web_app import app, web_login_required


ACTIVE_ETF_SYNC_JOB = "主動 ETF 盤後揭露"

ACTIVE_ETF_SYNC_STATUS = "active_etf_holdings_sync_status"

ACTIVE_ETF_HOLDINGS_MAX_AGE = 90 * 86400


def _load_active_etf_holdings(key):
    return _load_shared_data_snapshot(key, max_age_seconds=ACTIVE_ETF_HOLDINGS_MAX_AGE)


def _active_etf_target_day(now):
    day = now.date()
    if now.hour < 17:
        day -= timedelta(days=1)
    while not is_twse_trading_day(day):
        day -= timedelta(days=1)
    return day.isoformat()


def _active_etf_previous_day(target):
    day = date.fromisoformat(target) - timedelta(days=1)
    while not is_twse_trading_day(day):
        day -= timedelta(days=1)
    return day.isoformat()


def _active_etf_disclosure_audit(codes, target, previous, *, include_positions=False):
    """Read compact evidence for each product directly from the persisted holdings."""
    prefix = "active_etf_holdings:"
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                WITH periods AS (
                    SELECT snapshot_key, item->>'day' AS day, item->>'source' AS source,
                           COALESCE(item->>'unit', 'shares') AS unit, item->'rows' AS positions
                    FROM shared_data_snapshots
                    CROSS JOIN LATERAL jsonb_array_elements(payload->'history') AS h(item)
                    WHERE snapshot_key = ANY(%s)
                      AND computed_at >= NOW() - INTERVAL '90 days'
                      AND (item ? 'unit' OR snapshot_key = ANY(%s))
                      AND jsonb_typeof(item->'rows') = 'object'
                      AND item->'rows' <> '{}'::jsonb
                      AND NULLIF(item->>'source', '') IS NOT NULL
                      AND NULLIF(item->>'day', '') IS NOT NULL
                ), selected AS (
                    SELECT DISTINCT ON (snapshot_key, day) *
                    FROM periods
                    ORDER BY snapshot_key, day
                ), latest AS (
                    SELECT DISTINCT ON (snapshot_key) *
                    FROM selected
                    ORDER BY snapshot_key, day DESC
                )
                SELECT l.snapshot_key,
                       l.day, l.source, (SELECT count(*) FROM jsonb_object_keys(l.positions)),
                       c.day, c.source, (SELECT count(*) FROM jsonb_object_keys(c.positions)),
                       p.day, p.source, (SELECT count(*) FROM jsonb_object_keys(p.positions)),
                       CASE WHEN c.day IS NOT NULL AND p.day IS NOT NULL AND c.unit = p.unit THEN (
                           SELECT count(*) FROM jsonb_each(c.positions) AS a(symbol, holding)
                           FULL JOIN jsonb_each(p.positions) AS b(symbol, holding) USING (symbol)
                           WHERE COALESCE(a.holding->'shares', '0'::jsonb)
                                 <> COALESCE(b.holding->'shares', '0'::jsonb)
                       ) END,
                       CASE WHEN %s AND c.unit = p.unit THEN c.positions END,
                       CASE WHEN %s AND c.unit = p.unit THEN p.positions END, c.unit
                FROM latest l
                LEFT JOIN selected c ON c.snapshot_key = l.snapshot_key AND c.day = %s
                LEFT JOIN selected p ON p.snapshot_key = l.snapshot_key AND p.day = %s
            """, ([prefix + code for code in codes], [prefix + "00981A", prefix + "00403A"],
                  include_positions, include_positions, target, previous))
            def evidence(day, source, count):
                return {"day": day, "source": source, "count": count} if day else None

            return {key.removeprefix(prefix): {
                "latest": evidence(latest, ls, ln), "current": evidence(current, cs, cn),
                "previous": evidence(prior, ps, pn), "changes": changes,
                "current_rows": current_rows, "prior_rows": prior_rows, "unit": unit,
            } for key, latest, ls, ln, current, cs, cn, prior, ps, pn, changes,
                  current_rows, prior_rows, unit in cur.fetchall()}
    finally:
        release_db_connection(conn)


def _active_etf_saved_dates(codes):
    prefix = "active_etf_holdings:"
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT snapshot_key, data_date
                FROM shared_data_snapshots
                WHERE snapshot_key = ANY(%s) AND data_date IS NOT NULL
                  AND computed_at >= NOW() - INTERVAL '90 days'
                  AND (snapshot_key = ANY(%s) OR (payload->'history'-> -1) ? 'unit')
            """, ([prefix + code for code in codes], [prefix + "00981A", prefix + "00403A"]))
            return {key.removeprefix(prefix): str(day) for key, day in cur.fetchall()}
    finally:
        release_db_connection(conn)


ACTIVE_ETF_STALE_ALERT = "active_etf_stale_alert"


def _alert_stale_etf_holdings(products, dates, target_day):
    """新出現落後的 ETF 才推播給管理員一次；追上後再落後會重新提醒。"""
    from active_etf_tracker import stale_holdings
    from push_service import send_web_push

    stale = stale_holdings(products, dates, target_day, _active_etf_previous_day(target_day))
    saved = (_load_shared_data_snapshot(ACTIVE_ETF_STALE_ALERT, max_age_seconds=ACTIVE_ETF_HOLDINGS_MAX_AGE)
             or {}).get("payload") or {}
    known = set(saved.get("codes") or [])
    fresh = [code for code in stale if code not in known]
    text = "、".join(f"{code}（{'停在 ' + day[5:] if day else '沒有資料'}）" for code, day in stale.items())
    if stale:
        print(f"主動 ETF 持股落後：{text}", flush=True)
    if fresh:
        admins = [uid.strip() for uid in os.environ.get("ADMIN_USER_ID", "").split(",") if uid.strip()]
        sent = sum(send_web_push(uid, "主動 ETF 持股沒抓到", text, "/web/active-etf", tag="etf-stale")
                   for uid in admins)
        if not sent:  # 沒送到就下一輪再試
            return
    if set(stale) != known:
        _save_shared_data_snapshot(ACTIVE_ETF_STALE_ALERT, {"codes": sorted(stale)}, data_date=target_day)


def _refresh_active_etf_after_close(target_day=None, *, missing_only=False):
    from active_etf_tracker import dashboard, fetch_holdings, get_source, union_links, holdings_due
    from etf_issuer_holdings import has_reader, issuer_for

    now = taiwan_now()
    target_day = target_day or _active_etf_target_day(now)
    data = dashboard(now, _load_shared_data_snapshot, _save_shared_data_snapshot,
                     refresh=True, target_day=target_day)
    products = data.get("products") or {}
    if not products:
        return "尚未取得官方 ETF 名單"

    saved_dates = _active_etf_saved_dates(products)
    dates = {code: saved_dates.get(code) for code in products}
    candidates = {}
    unsupported = []
    for code, fund in products.items():
        name = fund.get("name") or ""
        basis = dates[code]
        if not has_reader(name):
            unsupported.append(code)
        elif (not basis or (not missing_only and basis < target_day)) and holdings_due(code):
            candidates[code] = name

    snapshots = _load_shared_data_snapshots_bulk(
        [f"active_etf_holdings:{code}" for code in candidates],
        max_age_seconds=ACTIVE_ETF_HOLDINGS_MAX_AGE)
    links = (get_source(union_links, {}, "統一投信商品清單")
             if any(issuer_for(name) == "統一" for name in candidates.values()) else {})
    deadline = time.monotonic() + 360

    def refresh_product(product):
        code, name = product
        if time.monotonic() >= deadline:
            return code, dates[code]
        cached = snapshots.get(f"active_etf_holdings:{code}")
        if dates[code] and not cached:
            return code, dates[code]
        history = fetch_holdings(code, now, snapshots.get, _save_shared_data_snapshot,
                                 refresh=True, links=links, name=name, target_day=target_day)
        return code, history[-1]["day"] if history else dates[code]

    if candidates:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="etf-issuer") as pool:
            dates.update(pool.map(refresh_product, candidates.items()))

    previous = _active_etf_previous_day(target_day)
    audit = _active_etf_disclosure_audit(products, target_day, previous)
    dates = {code: (audit.get(code, {}).get("latest") or {}).get("day") for code in products}
    missing = sorted(code for code, basis in dates.items() if not basis and code not in unsupported)
    lagging = {code: day for code, day in sorted(dates.items())
               if day and day < target_day and code not in unsupported}
    current = sum(bool(item.get("current")) for item in audit.values())
    comparable = sum(item.get("changes") is not None for item in audit.values())
    status = {"target_day": target_day, "previous_day": previous, "quote_day": data.get("close_day"),
              "catalog_checked": data.get("catalog_checked"),
              "comparable": comparable,
              "total": len(products), "current": current,
              "with_holdings": sum(bool(day) for day in dates.values()),
              "pending": missing, "earlier_disclosures": lagging, "unsupported": sorted(unsupported),
              "updated_at": taiwan_now().isoformat()}
    try:
        _save_etf_lookup_alerts(products, target_day, previous)
    except Exception as exc:
        print(f"ETF 自選通知更新失敗：{type(exc).__name__}", flush=True)
    if not _save_shared_data_snapshot(ACTIVE_ETF_SYNC_STATUS, status, data_date=target_day):
        return "主動 ETF 狀態保存失敗"
    try:
        _alert_stale_etf_holdings(products, dates, target_day)
    except Exception as exc:
        print(f"ETF 落後提醒失敗：{type(exc).__name__}", flush=True)
    try:
        _save_etf_report_notice(products, target_day, audit)
    except Exception as exc:
        print(f"ETF 操作日報通知更新失敗：{type(exc).__name__}", flush=True)
    if _background_work_memory_safe(reserve_mb=120, label="ETF 研究快照"):
        run_in_background("ETF 研究快照", lambda: _refresh_etf_intelligence(data, target_day, now))
    if _background_work_memory_safe(reserve_mb=120, label=ETF_FLOWS_VIEW_JOB):
        run_in_background(ETF_FLOWS_VIEW_JOB, _warm_etf_flows_view)
    return (f"主動 ETF {target_day}：當期 {current}/{len(products)}，"
            f"可比對上一交易日 {comparable} 檔，"
            f"已取得 {status['with_holdings']}，待更新 {len(missing) + len(lagging)}，"
            f"尚無來源 {len(unsupported)}")


def _save_etf_report_notice(products, day, audit):
    from active_etf_tracker import report_entries
    from notification_center import ETF_REPORT_PREFIX

    reports = report_entries(products, audit)
    key = ETF_REPORT_PREFIX + day
    payload = {
        "title": f"{len(reports)} 檔主動 ETF 操作日報已更新",
        "event_key": "daily",
        "fund_count": len(reports), "total": len(products),
        "comparable": sum(item.get("changes") is not None for item in audit.values()),
        "disclosed": sum(bool(item.get("current")) for item in audit.values()),
        "funds": [{"code": code, "name": products[code]["name"], "changes": count}
                  for code, count in reports[:3]],
    } if reports else {"empty": True}
    if ((_load_shared_data_snapshot(key) or {}).get("payload") or {}) == payload:
        return "ETF 操作日報通知已同步"
    return ("ETF 操作日報通知已保存" if _save_shared_data_snapshot(key, payload, data_date=day)
            else "ETF 操作日報通知保存失敗")

_etf_report_notice_checked_at = -3600.0


def _queue_etf_report_notice_seed(now):
    from active_etf_tracker import KEY
    from notification_center import ETF_REPORT_PREFIX

    global _etf_report_notice_checked_at
    tick = time.monotonic()
    if tick - _etf_report_notice_checked_at < 600:
        return
    _etf_report_notice_checked_at = tick
    status = (_load_shared_data_snapshot(ACTIVE_ETF_SYNC_STATUS, max_age_seconds=14 * 86400) or {}).get("payload") or {}
    day = status.get("target_day")
    if not day or not status.get("comparable") or _load_shared_data_snapshot(ETF_REPORT_PREFIX + day):
        return
    products = ((_load_shared_data_snapshot(KEY) or {}).get("payload") or {}).get("products") or {}
    if products:
        run_in_background("ETF 操作日報通知", lambda: _save_etf_report_notice(
            products, day, _active_etf_disclosure_audit(products, day, _active_etf_previous_day(day))))


def _refresh_etf_intelligence(data, target, now):
    from active_etf_intelligence import (ARCHIVE_AGE, HISTORY_BACKFILL_VERSION, PREFIX, divergence,
                                         full_disclosures, lifecycle, pack, recover_disclosure_gaps,
                                         refresh_fund, study_returns)
    from active_etf_tracker import get_source, read_tpex_quotes, read_twse_dated_quotes
    from etf_issuer_holdings import DATED_ISSUERS, issuer_for
    from industry_map_store import IndustryStore
    from notification_center import ETF_ANOMALY_PREFIX

    index_key = PREFIX + "index"
    index_snapshot = _load_shared_data_snapshot(index_key, max_age_seconds=ARCHIVE_AGE)
    previous_meta = (index_snapshot or {}).get("source_meta") or {}
    if (index_snapshot and previous_meta.get("history_backfill_version") == HISTORY_BACKFILL_VERSION
            and (now.astimezone(timezone.utc) - index_snapshot["computed_at"]).total_seconds() < 1800):
        return "研究資料已更新，等候下次批次"
    universe = data.get("products") or {}
    raw = _load_shared_data_snapshots_bulk([f"active_etf_holdings:{code}" for code in universe],
                                           max_age_seconds=ARCHIVE_AGE)
    def load(key):
        snap = _load_shared_data_snapshot(key, max_age_seconds=ARCHIVE_AGE)
        return IndustryStore.unpack(snap["payload"]) if snap else {}

    live = {}
    archived = {}
    for code, fund in universe.items():
        payload = ((raw.get(f"active_etf_holdings:{code}") or {}).get("payload")) or {}
        live[code] = full_disclosures(code, payload.get("history") or [])
        if fund.get("kind") == "台股" and issuer_for(fund.get("name") or "") in DATED_ISSUERS:
            archived[code] = load(PREFIX + f"input:{code}")
    recent_sessions = [target]
    for _ in range(10):
        recent_sessions.append(_active_etf_previous_day(recent_sessions[-1]))
    histories = {code: {**{day: entries[-1]["snapshot"] for day, entries in
                           archived.get(code, {}).get("disclosures", {}).items()}, **days}
                 for code, days in live.items()}
    recovered, checked = recover_disclosure_gaps(universe, histories, recent_sessions,
                                                  previous_meta.get("history_checked") or {}, target)
    relevant, symbols_by_day = set(), {}
    for code in universe:
        disclosures = {**histories[code], **recovered.get(code, {})}
        relevant.update(disclosures)
        if universe[code].get("kind") == "台股":
            for day, period in disclosures.items():
                symbols_by_day.setdefault(day, set()).update(period["rows"])
                symbols_by_day.setdefault(_active_etf_previous_day(day), set()).update(period["rows"])
    symbols = set().union(*symbols_by_day.values())
    dates = sorted(relevant | {_active_etf_previous_day(day) for day in relevant})
    sessions = [target]
    while dates and sessions[-1] > dates[0]:
        sessions.append(_active_etf_previous_day(sessions[-1]))
    dates = sorted(set(dates) | set(sessions))
    prices = {}
    benchmark = {}
    for start in range(0, len(dates), 7):
        market = _etf_lookup_market(dates[start:start + 7], symbols, archive_max_age=ARCHIVE_AGE, benchmark=benchmark)
        for symbol, points in market.items():
            if points:
                prices.setdefault(symbol, {}).update(points)

    missing_counts = []
    fallback_quotes = {}
    for day in recent_sessions:
        missing = {code for code in symbols_by_day.get(day, ()) if day not in prices.get(code, {})}
        if missing:
            missing_counts.append((day, missing))
    for day, missing in missing_counts[:3]:
        for reader in (read_twse_dated_quotes, read_tpex_quotes):
            if not missing:
                break
            quotes = get_source(lambda: reader(day, symbols=missing), {}, f"歷史行情 {day}")
            for code, row in quotes.items():
                if row["pct"] is not None:
                    fallback_quotes.setdefault(code, {})[day] = [row["pct"], row["close"], row["volume"], row["turnover"]]
                    missing.discard(code)

    def get_quotes(calendar, wanted):
        days = set(calendar)
        return {symbol: {day: quote for day, quote in prices.get(symbol, {}).items() if day in days}
                for symbol in wanted}

    summary, positions = {}, {}
    phase_changes = []
    failures = []
    for code, fund in universe.items():
        payload = ((raw.get(f"active_etf_holdings:{code}") or {}).get("payload")) or {}
        input_key, result_key = PREFIX + f"input:{code}", PREFIX + f"fund:{code}"
        before = archived.pop(code) if code in archived else load(input_key)
        latest = load(result_key)
        points = list((data.get("history") or {}).get(code, []))
        published = (data.get("published_nav") or {}).get(code)
        if published:
            points.append(published)
        price_reader = get_quotes if fund.get("kind") == "台股" else lambda days, wanted: {}
        inputs, entry = refresh_fund(code, fund, payload, before, now.isoformat(), price_reader,
                                     _active_etf_previous_day, points, latest, recovered=recovered.get(code),
                                     fallback_quotes=fallback_quotes if fund.get("kind") == "台股" else None)
        if not entry:
            continue
        if inputs != before and not _save_shared_data_snapshot(input_key, pack(inputs), data_date=entry["basis"]):
            failures.append(code)
            continue
        if entry != latest and not _save_shared_data_snapshot(result_key, pack(entry), data_date=entry["basis"]):
            failures.append(code)
            continue
        metadata = {key: value for key, value in entry.items() if key not in {"ledgers", "features"}}
        current_positions = [ledger["current"] for ledger in entry["ledgers"].values() if ledger["current"]["shares"] > 0]
        metadata["available"] = len(current_positions)
        metadata["priced"] = sum(item["tracked"] > 0 for item in current_positions)
        summary[code] = metadata
        if fund.get("kind") == "台股":
            for symbol, ledger in entry["ledgers"].items():
                recent = [row for row in ledger["timeline"][-65:] if row["adjusted"] or row["raw"]]
                if recent or ledger["current"]["shares"]:
                    positions.setdefault(symbol, {})[code] = {"current": ledger["current"], "timeline": recent}
                stage = lifecycle(ledger["timeline"])["transitions"]
                if stage and stage[-1]["day"] == target and stage[-1]["phase"] != "資料不足":
                    phase_changes.append({"fund": code, "symbol": symbol, **stage[-1]})
    if failures:
        return f"ETF 研究資料未保存 {len(failures)} 檔，下次批次重試"
    latest_divergence = []
    studies = {}
    for symbol, ledgers in positions.items():
        events = divergence(ledgers)
        if events and events[0]["day"] == target:
            latest_divergence.append({"symbol": symbol, "basis": events[0]["basis"],
                                      "up": len(events[0]["up"]), "down": len(events[0]["down"])})
        returns = study_returns(events, list(reversed(sessions)), prices.get(symbol, {}), benchmark)
        if returns:
            studies[symbol] = returns
    index = {"funds": summary, "positions": positions, "study": studies, "day": target,
             "divergence": latest_divergence, "phases": phase_changes}
    alerts = {}
    for code, fund in summary.items():
        for event in fund["anomalies"]["events"]:
            if event["day"] == target:
                alerts[code] = {"title": f'{fund["name"]}｜{event["level"]}',
                                "detail": f'{event["reason"]}。比較 {event["sample"]} 個有效交易日。'}
    alert_key = ETF_ANOMALY_PREFIX + target
    if (alerts or _load_shared_data_snapshot(alert_key)) and not _save_shared_data_snapshot(
            alert_key, alerts, data_date=target):
        return "ETF 異常通知保存失敗，下次批次重試"
    source_meta = {"history_backfill_version": HISTORY_BACKFILL_VERSION, "history_checked": checked}
    if _save_shared_data_snapshot(index_key, pack(index), data_date=target, source_meta=source_meta):
        recovered_count = sum(len(days) for days in recovered.values())
        return f"ETF 研究資料 {target} 完成 {len(summary)}/{len(universe)} 檔，補齊 {recovered_count} 份投信資料"
    return "ETF 研究索引保存失敗，下次批次重試"


def _active_etf_sync_current(status, target):
    from active_etf_tracker import catalog_is_current

    return bool(status and status.get("target_day") == target
                and catalog_is_current(status.get("catalog_checked"), target)
                and (status.get("quote_day") or "") >= target
                and not status.get("pending") and not status.get("earlier_disclosures"))

_etf_research_bootstrap_checked_at = -3600.0


def _queue_etf_research_bootstrap(now):
    """Enable the first backfill from persisted inputs even outside the after-close window."""
    from active_etf_intelligence import ARCHIVE_AGE, HISTORY_BACKFILL_VERSION, PREFIX
    from active_etf_tracker import KEY

    global _etf_research_bootstrap_checked_at
    tick = time.monotonic()
    if tick - _etf_research_bootstrap_checked_at < 600:
        return
    _etf_research_bootstrap_checked_at = tick
    index = _load_shared_data_snapshot(PREFIX + "index", max_age_seconds=ARCHIVE_AGE) or {}
    if (index.get("source_meta") or {}).get("history_backfill_version") == HISTORY_BACKFILL_VERSION:
        return
    status = (_load_shared_data_snapshot(ACTIVE_ETF_SYNC_STATUS, max_age_seconds=7 * 86400) or {}).get("payload") or {}
    data = (_load_shared_data_snapshot(KEY, max_age_seconds=7 * 86400) or {}).get("payload") or {}
    target = status.get("target_day")
    if target and status.get("with_holdings") and data.get("products") and _background_work_memory_safe(
            reserve_mb=120, label="ETF 研究快照"):
        run_in_background("ETF 研究快照", lambda: _refresh_etf_intelligence(data, target, now))


def _queue_active_etf_market_sync(now):
    if not (9 <= now.hour < 17 and is_twse_trading_day(now.date())):
        _queue_active_etf_close_retry(now)
        return

    from active_etf_tracker import KEY, catalog_check_due, catalog_is_current, refresh_catalog

    if not catalog_check_due():
        return
    catalog = (_load_shared_data_snapshot(KEY) or {}).get("payload") or {}
    if (not catalog_is_current(catalog.get("catalog_checked"), now.date().isoformat())
            and _background_work_memory_safe(reserve_mb=80, label=ACTIVE_ETF_SYNC_JOB)):
        run_in_background(ACTIVE_ETF_SYNC_JOB, lambda: refresh_catalog(
            taiwan_now(), _load_shared_data_snapshot, _save_shared_data_snapshot))


def _queue_active_etf_close_retry(now):
    if not (17 <= now.hour < 22 and is_twse_trading_day(now.date())):
        return
    from active_etf_tracker import ISSUER_RETRY_SECONDS
    saved = _load_shared_data_snapshot(ACTIVE_ETF_SYNC_STATUS, max_age_seconds=86400)
    status = (saved or {}).get("payload")
    target = now.date().isoformat()
    if _active_etf_sync_current(status, target):
        return
    if status and status.get("target_day") == target:
        last = datetime.fromisoformat(status["updated_at"])
        if (now - last).total_seconds() < ISSUER_RETRY_SECONDS:
            return
    if _background_work_memory_safe(reserve_mb=80, label=ACTIVE_ETF_SYNC_JOB):
        run_in_background(ACTIVE_ETF_SYNC_JOB, lambda: _refresh_active_etf_after_close(target))


@app.route("/cron/active-etf-holdings", methods=["GET", "POST"])
def cron_active_etf_holdings():
    secret = os.environ.get("CRON_SECRET")
    supplied = request.headers.get("X-Cron-Secret", "")
    if not secret or not hmac.compare_digest(secret.encode(), supplied.encode()):
        abort(403)
    now = taiwan_now()
    target = _active_etf_target_day(now)
    status = (_load_shared_data_snapshot(ACTIVE_ETF_SYNC_STATUS, max_age_seconds=604800) or {}).get("payload")
    # The existing cron-job.org schedule sends an authenticated GET.
    # Use status=1 for read-only checks.
    if request.args.get("status") == "1":
        from active_etf_tracker import ACTIVE_CODE, KEY
        code = str(request.args.get("code") or "").strip().upper()
        if code and not ACTIVE_CODE.fullmatch(code):
            abort(400)
        previous = _active_etf_previous_day(target)
        products = ((_load_shared_data_snapshot(KEY) or {}).get("payload") or {}).get("products") or {}
        codes = [code] if code else products
        audit = _active_etf_disclosure_audit(codes, target, previous)
        return jsonify(ok=True, target_day=target, previous_day=previous, last_run=status,
                       disclosures={key: audit.get(key) for key in codes})
    _queue_industry_close_retry(now)
    if request.args.get("catch_up") != "1" and (now.hour < 17 or not is_twse_trading_day(now.date())):
        return jsonify(ok=True, state="outside_session", target_day=target)
    if _active_etf_sync_current(status, target):
        return jsonify(ok=True, state="current", **status)

    message = run_in_background(ACTIVE_ETF_SYNC_JOB, lambda: _refresh_active_etf_after_close(target))
    accepted = "已排入" in message or "本次略過" in message
    return jsonify(ok=accepted, state="accepted" if accepted else "unavailable",
                   target_day=target, message=message), 202 if accepted else 503

ETF_FLOWS_VIEW_PREFIX = "active_etf_flows_view:"

ETF_FLOWS_VIEW_JOB = "今日訊號快照"

_ETF_FLOWS_FILTERS = ("period", "start", "end", "sort", "all", "fund", "issuer")

_ETF_FLOWS_LOCK = threading.Lock()


def _etf_flows_version():
    """版面程式改了就不沿用舊版算好的內容。"""
    digest = hashlib.sha1()
    for name in ("active_etf_signals.py", "active_etf_intelligence_ui.py", "shadow_fund_ui.py"):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), "rb") as handle:
            digest.update(handle.read())
    return digest.hexdigest()[:12]


def _etf_flows_stamp(holdings_day):
    """只看畫面用到的資料有沒有變（不下載內容）；同步狀態每 10 分鐘重存一次，不能拿來當依據。"""
    from active_etf_intelligence import PREFIX
    from active_etf_tracker import KEY
    from industry_map import ARCHIVE_PREFIX
    from shadow_fund_store import enabled

    holdings, index = "active_etf_holdings:", PREFIX + "index"
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # 研究索引內容沒變也會定時重存，所以比對內容而不是時間。
            cur.execute("""SELECT CASE WHEN starts_with(snapshot_key, %s) THEN 'holdings'
                                       WHEN starts_with(snapshot_key, %s) THEN 'closes'
                                       ELSE snapshot_key END AS source,
                                  COUNT(*),
                                  COALESCE(MAX(MD5(payload::text)), MAX(computed_at)::text)
                           FROM (SELECT snapshot_key, computed_at,
                                        CASE WHEN snapshot_key = %s THEN payload END AS payload
                                 FROM shared_data_snapshots
                                 WHERE starts_with(snapshot_key, %s) OR starts_with(snapshot_key, %s)
                                    OR snapshot_key = ANY(%s)) used
                           GROUP BY source ORDER BY source""",
                        (holdings, ARCHIVE_PREFIX, index, holdings, ARCHIVE_PREFIX, [KEY, index]))
            saved = [f"{source}={count}@{version}" for source, count, version in cur.fetchall()]
    finally:
        release_db_connection(conn)
    leader = ""
    if enabled("active_etf_leader_v1"):
        leader = str(_shadow_read(_etf_flows_leader_day) or "on")
    return "|".join([_etf_flows_version(), holdings_day, leader, *saved])


def _etf_flows_leader_day(cursor):
    cursor.execute("SELECT max(day) FROM shadow_signal_day")
    return cursor.fetchone()[0]


def _etf_flows_saved_stamp(key):
    """只讀存好那份的版本，不下載整頁內容。"""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT payload->>'stamp' FROM shared_data_snapshots WHERE snapshot_key = %s", (key,))
            return (cur.fetchone() or [None])[0]
    finally:
        release_db_connection(conn)


def _etf_flows_body(data, holdings_day, args, read_snapshot=None, *, warm=False):
    """今日訊號：來源資料沒變就直接用上次算好的內容，有新資料才重算並存起來。

    warm 是排程預先算好用的，不需要內容，存好的那份還能用就不下載。
    """
    filters = {key: args.get(key) for key in _ETF_FLOWS_FILTERS if args.get(key)}
    # 個股搜尋的字串千變萬化，不存。
    if str(args.get("q") or "").strip():
        return _build_etf_flows_body(data, holdings_day, args, read_snapshot)
    key = ETF_FLOWS_VIEW_PREFIX + hashlib.sha1(
        json.dumps(filters, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    # 同一頁同時被要兩次（預載＋點開）時只算一次。
    with _ETF_FLOWS_LOCK:
        try:
            stamp = _etf_flows_stamp(holdings_day)
        except Exception as exc:
            print(f"⚠️ 今日訊號版本讀取失敗：{type(exc).__name__}", flush=True)
            return _build_etf_flows_body(data, holdings_day, filters, read_snapshot)
        if warm:
            if _etf_flows_saved_stamp(key) == stamp:
                return ""
        else:
            saved = (_load_shared_data_snapshot(key, max_age_seconds=14 * 86400) or {}).get("payload") or {}
            if saved.get("stamp") == stamp and saved.get("body"):
                return saved["body"]
        body = _build_etf_flows_body(data, holdings_day, filters, read_snapshot)
        # 持股還沒讀到時不存，免得把空白頁留到下次排程。
        if data.get("products"):
            _save_shared_data_snapshot(key, {"stamp": stamp, "body": body}, data_date=holdings_day)
        return body


def _warm_etf_flows_view():
    """排程抓到新持股後先算好預設畫面，使用者打開時直接讀。"""
    from active_etf_tracker import dashboard

    now = taiwan_now()
    data = dashboard(now, _load_shared_data_snapshot, _save_shared_data_snapshot,
                     target_day=_industry_expected_close(now))
    _etf_flows_body(data, _active_etf_target_day(now), {}, warm=True)
    return "今日訊號已算好"


def _build_etf_flows_body(data, holdings_day, filters, read_snapshot=None):
    from active_etf_signals import TREND_SPANS, render_signals, signal_calendar, signal_dates, signal_preset_start
    from active_etf_intelligence import ARCHIVE_AGE, PREFIX
    from active_etf_intelligence_ui import signal_research
    from industry_map_store import IndustryStore
    from shadow_fund_store import enabled, read_leaders
    from shadow_fund_ui import render_leader

    read_snapshot = read_snapshot or _load_shared_data_snapshot
    products = {symbol: item for symbol, item in (data.get("products") or {}).items()
                if item.get("kind") == "台股"}
    preset_start = signal_preset_start(holdings_day, filters.get("period"))
    try:
        days, count, available = signal_dates(holdings_day, _active_etf_previous_day,
                                              preset_start or filters.get("start"),
                                              holdings_day if preset_start else filters.get("end"))
    except ValueError:
        abort(400)
    trend_days = signal_calendar(days[0], _active_etf_previous_day, TREND_SPANS[-1] + 1) if days else []
    histories, quotes, market = _active_etf_signal_data(products, trend_days, read_snapshot)
    body = render_signals(products, histories, trend_days, quotes, filters=filters, market=market,
                          nav=data.get("history"), target=holdings_day, available=available, count=count)
    current_signals = not preset_start and filters.get("start") in (None, holdings_day)
    source = read_snapshot(PREFIX + "index", ARCHIVE_AGE) if current_signals else None
    if source:
        try:
            extra = signal_research(IndustryStore.unpack(source["payload"]))
            body = body.removesuffix("</section>") + extra + "</section>"
        except (ValueError, KeyError, TypeError, zlib.error):
            pass
    if current_signals and enabled("active_etf_leader_v1"):
        leader = _shadow_read(read_leaders, signals=True)
        body = body.removesuffix("</section>") + render_leader(leader, signals=True) + "</section>"
    return body


def _active_etf_signal_data(products, days, read_snapshot=None):
    from active_etf_tracker import day_text, number
    from industry_map import ARCHIVE_PREFIX
    from industry_map_store import IndustryStore

    read_snapshot = read_snapshot or _load_shared_data_snapshot
    if not days:
        return {}, {}, {}
    markets = ("twse", "tpex")
    quotes = {day: {} for day in days}
    market_quotes = {day: {} for day in days}
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            histories = etf_holdings_cache.CACHE.read(cur, products, days)
            symbols_by_day = defaultdict(set)
            for day, previous in zip(days, days[1:]):
                for holdings in histories.values():
                    if day in holdings and previous in holdings:
                        symbols_by_day[day].update(holdings[day], holdings[previous])
                        symbols_by_day[previous].update(holdings[day], holdings[previous])
            archives = {f"{ARCHIVE_PREFIX}{market}:{day}": day for day in symbols_by_day for market in markets}
            archive_keys = list(archives)
            for offset in range(0, len(archive_keys), 12):
                saved = snapshot_cache.CACHE.read(cur, archive_keys[offset:offset + 12])
                for key, (saved_date, _, raw, _) in saved.items():
                    day = archives[key]
                    if str(saved_date) != day:
                        continue
                    payload = IndustryStore.unpack(raw)
                    if payload.get("day") != day:
                        continue
                    for symbol, row in payload["quotes"].items():
                        if symbol not in symbols_by_day[day]:
                            continue
                        market_quotes[day][symbol] = row
                        pct, _, volume, turnover, *_ = row
                        quotes[day][symbol] = (turnover / volume if turnover and volume and turnover > 0 and volume > 0 else None, pct)
    finally:
        release_db_connection(conn)
    for market in markets:
        snapshot = read_snapshot(f"official_daily_close_quotes:{market}") or {}
        payload = snapshot.get("payload") or {}
        quote_day = day_text(payload.get("day"))
        if quote_day not in quotes:
            continue
        for symbol, row in (payload.get("quotes") or {}).items():
            if row.get("close_is_final") is not True or day_text(row.get("close_date")) != quote_day:
                continue
            volume, turnover = number(row.get("volume")), number(row.get("turnover"))
            close, pct = number(row.get("close")), number(row.get("pct"))
            if close and close > 0 and pct is not None:
                market_quotes[quote_day][symbol] = [pct, close, volume, turnover, number(row.get("issued_shares"))]
            if turnover and volume and turnover > 0 and volume > 0:
                quotes[quote_day][symbol] = (turnover / volume, number(row.get("pct")))
    return histories, quotes, market_quotes


def _active_etf_lookup_disclosures(products, target, days, symbols):
    """Read the selected positions and disclosure evidence without loading full portfolios."""
    prefix = "active_etf_holdings:"
    keys = [prefix + code for code in products]
    if not keys:
        return {}
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                WITH recent AS (
                    SELECT DISTINCT ON (snapshot_key, item->>'day')
                           snapshot_key, item->>'day' AS day, item->'rows' AS positions
                    FROM shared_data_snapshots
                    CROSS JOIN LATERAL jsonb_array_elements(payload->'history') WITH ORDINALITY AS history(item, ord)
                    WHERE snapshot_key = ANY(%s)
                      AND item->>'day' BETWEEN %s AND %s
                      AND (item->>'unit' = 'shares' OR
                           (NOT (item ? 'unit') AND snapshot_key = ANY(%s)))
                      AND jsonb_typeof(item->'rows') = 'object'
                      AND item->'rows' <> '{}'::jsonb
                      AND NULLIF(item->>'source', '') IS NOT NULL
                    ORDER BY snapshot_key, item->>'day', ord DESC
                ), ranked AS (
                    SELECT *, row_number() OVER (PARTITION BY snapshot_key ORDER BY day DESC) AS recency
                    FROM recent
                )
                SELECT snapshot_key, day, COALESCE((
                    SELECT jsonb_object_agg(symbol, positions->symbol)
                    FROM unnest(%s::text[]) AS wanted(symbol)
                    WHERE positions ? symbol
                ), '{}'::jsonb)
                FROM ranked
                WHERE recency = 1 OR day = ANY(%s)
            """, (keys, min(days), target, [prefix + "00981A", prefix + "00403A"], symbols, days))
            histories = {}
            for key, day, positions in cur.fetchall():
                histories.setdefault(key.removeprefix(prefix), {})[day] = positions
            return histories
    finally:
        release_db_connection(conn)


def _save_etf_lookup_alerts(products, day, previous):
    from active_etf_cost_ledger import comparable_quote, compare_positions
    from notification_center import ETF_LOOKUP_PREFIX

    products = {code: fund for code, fund in products.items() if fund.get("kind") == "台股"}
    names = _etf_lookup_names()
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT code FROM watchlists")
            symbols = {code for (code,) in cur.fetchall() if code in names}
    finally:
        release_db_connection(conn)
    if not symbols:
        return
    days = [day, previous]
    histories = _active_etf_lookup_disclosures(products, day, days, sorted(symbols))
    market = _etf_lookup_market(days, symbols)
    payload = {}
    for code, quotes in market.items():
        if not comparable_quote(quotes.get(previous), quotes.get(day)):
            continue
        up, down = 0, 0
        for history in histories.values():
            delta = compare_positions(history.get(previous), history.get(day), code, True)
            if delta:
                up += delta > 0
                down += delta < 0
        if up or down:
            payload[code] = {
                "title": f"{names[code]} {code}｜主動 ETF 持股異動",
                "detail": f"{up} 檔增持 · {down} 檔減持。依可比投信揭露股數計算。",
                "up": up, "down": down,
            }
    _save_shared_data_snapshot(ETF_LOOKUP_PREFIX + day, payload, data_date=day)


def _etf_lookup_names():
    from industry_map import base_catalogue

    names = {code: row[0] for code, row in base_catalogue().stocks.items() if row[1] in ("上市", "上櫃")}
    catalogue = (_load_shared_data_snapshot("stock_info_map") or {}).get("payload") or {}
    markets = catalogue.get("markets") or {}
    names.update({code: name for code, name in (catalogue.get("names") or {}).items()
                  if code in names or markets.get(code) in ("上市", "上櫃", ".TW", ".TWO")})
    return {code: name for code, name in names.items()
            if re.fullmatch(r"[1-9][0-9]{3}[A-Z]?", code) and name}


@app.route("/web/active-etf/lookup-suggestions")
@web_login_required
def web_active_etf_lookup_suggestions(uid):
    from active_etf_lookup import lookup_matches

    return jsonify(lookup_matches(_etf_lookup_names(), str(request.args.get("q") or "").strip()[:40]))


@app.route("/web/active-etf/research-notification", methods=["POST"])
@web_login_required
def web_active_etf_research_notification(uid):
    from active_etf_intelligence_ui import link
    from active_etf_tracker import ACTIVE_CODE, KEY
    from notification_center import ETF_ANOMALY_PREF_PREFIX, notification_scope

    if not valid_web_csrf(uid):
        abort(403)
    code = request.form.get("fund", "").strip().upper()
    enabled = request.form.get("enabled")
    snapshot = (_load_shared_data_snapshot(KEY) or {}).get("payload") or {}
    if not ACTIVE_CODE.fullmatch(code) or code not in (snapshot.get("products") or {}) or enabled not in ("0", "1"):
        abort(400)
    key = ETF_ANOMALY_PREF_PREFIX + notification_scope(uid) + ":" + code
    if not _save_shared_data_snapshot(key, {"enabled": enabled == "1"}, data_date=taiwan_today().isoformat()):
        abort(503)
    token = request.args.get("t")
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(enabled=enabled == "1")
    return redirect(link("anomaly", code, **({"t": token} if token else {})), code=303)


@app.route("/web/active-etf/lookup-favorite", methods=["POST"])
@web_login_required
def web_active_etf_lookup_favorite(uid):
    from active_etf_lookup import lookup_url

    if not valid_web_csrf(uid):
        abort(403)
    code = str(request.form.get("code") or "").strip()
    save = request.form.get("save")
    if code not in _etf_lookup_names() or save not in ("0", "1"):
        abort(400)
    changed = add_watchlist_db(uid, code) if save == "1" else remove_watchlist_db(uid, code)
    if not changed:
        abort(503)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"saved": save == "1"})
    target = lookup_url(code)
    if request.args.get("t"):
        target += "&" + urlencode({"t": request.args["t"]})
    return redirect(target)


def _shadow_read(reader, **options):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            return reader(cursor, **options)
    except psycopg2.errors.UndefinedTable:
        return {}
    finally:
        release_db_connection(conn)


def _shadow_params():
    from shadow_fund import FUNDS
    from shadow_fund_ui import TABS

    fund = request.args.get("fund") or None
    tab = request.args.get("lab_tab", "overview")
    day = request.args.get("lab_day")
    symbol = request.args.get("lab_symbol")
    page = min(10000, max(1, request.args.get("lab_page", 1, type=int)))
    span = request.args.get("lab_span", "all")
    if ((fund and fund not in FUNDS) or tab not in TABS or (not fund and tab != "overview")
            or (symbol and not re.fullmatch(r"[0-9]{4}", symbol))
            or span not in {"1m", "3m", "6m", "all"}):
        abort(404)
    if day:
        try:
            if date.fromisoformat(day).isoformat() != day:
                abort(400)
        except ValueError:
            abort(400)
    return dict(fund=fund, tab=tab, day=day, symbol=symbol, page=page), span


def _shadow_lab_payload():
    from shadow_fund import DISCLAIMER
    from shadow_fund_store import read_funds

    options, span = _shadow_params()
    limit = {"1m": 23, "3m": 66, "6m": 130, "all": 400}[span]
    return _shadow_read(read_funds, **options, span=limit) or {"disclaimer": DISCLAIMER}, options, span


def _shadow_fund_tabs(options, span):
    """Read the model of every tab of one fund over a single connection."""
    from shadow_fund import DISCLAIMER
    from shadow_fund_store import read_funds
    from shadow_fund_ui import TABS

    limit = {"1m": 23, "3m": 66, "6m": 130, "all": 400}[span]

    def reader(cursor):
        models = {}
        for key in TABS:
            extra = ({k: options[k] for k in ("day", "symbol", "page")} if key == options["tab"]
                     else {})
            models[key] = read_funds(cursor, fund=options["fund"], tab=key, span=limit, **extra)
        return models

    models = _shadow_read(reader) or {}
    return {key: models.get(key) or {"disclaimer": DISCLAIMER} for key in TABS}


@app.get("/web/active-etf/shadow-funds.json")
@web_login_required
def web_shadow_funds_api(uid):
    from shadow_fund_store import enabled

    if not enabled("shadow_funds_v1"):
        abort(404)
    model, _, _ = _shadow_lab_payload()
    return jsonify(model), 200, {"Cache-Control": "private, no-store"}


@app.get("/web/active-etf/leader.json")
@web_login_required
def web_etf_leader_api(uid):
    from active_etf_tracker import ACTIVE_CODE
    from shadow_fund_store import enabled, read_leaders

    if not enabled("active_etf_leader_v1"):
        abort(404)
    etf, symbol = request.args.get("etf"), request.args.get("symbol")
    window = request.args.get("window", 90, type=int)
    page = min(10000,max(1,request.args.get("page",1,type=int)))
    if ((etf and not ACTIVE_CODE.fullmatch(etf)) or (symbol and not re.fullmatch(r"[0-9]{4}", symbol))
            or window not in (90,180) or (etf and symbol)):
        abort(400)
    model = _shadow_read(read_leaders, etf=etf, symbol=symbol, window=window, page=page,
                         signals=request.args.get("signals") == "1")
    return jsonify(model), 200, {"Cache-Control": "private, no-store"}

_SHADOW_DB_RETRY_DELAY_SECONDS = 5


def _is_db_connection_failure(exc):
    if isinstance(exc, (psycopg2.OperationalError, psycopg2.InterfaceError)):
        return True
    return isinstance(exc, RuntimeError) and "無法取得資料庫連線" in str(exc)


def _run_shadow_batch_with_retry(run, *, slot, sleep=time.sleep):
    """借連線跑一次盤後批次；遇到資料庫連線失敗時，換新連線再試一次。

    process_batch 有 advisory lock，且同一 slot 已寫入就直接返回，重跑是冪等的。
    最後一輪（19:30）兩次都失敗時，盡量寫下 incomplete 結案與原因，
    讓影子基金頁顯示真正原因，而不是停在「尚無結案紀錄」。
    """
    from shadow_fund_store import record_skipped_close

    last_error = None
    for attempt in range(2):
        conn = None
        try:
            conn = get_db_connection()
            return run(conn)
        except Exception as exc:
            if not _is_db_connection_failure(exc):
                raise
            last_error = exc
            print(f"⚠️ 影子基金批次資料庫連線失敗（第 {attempt + 1}/2 次）：{exc}", flush=True)
            if conn is not None:
                with db_core._DB_CONN_LOCK:  # fork 後會換一把，要當下去拿
                    _DB_CONN_CHECKOUT.pop(id(conn), None)
                try:
                    connection_pool.putconn(conn, close=True)
                except Exception:
                    pass
                conn = None
            if attempt == 0:
                _discard_idle_db_connections()
                sleep(_SHADOW_DB_RETRY_DELAY_SECONDS)
        finally:
            if conn is not None:
                release_db_connection(conn)
    if slot == "final":
        try:
            conn = get_db_connection()
            try:
                record_skipped_close(conn, taiwan_now(), "最後一輪批次無法連上資料庫，重試後仍失敗")
            finally:
                release_db_connection(conn)
        except Exception as exc:
            print(f"⚠️ 影子基金最後一輪無法寫入結案原因：{exc}", flush=True)
    raise last_error


def _queue_shadow_funds(now):
    from shadow_fund_actions import SOURCE_PREFIX, get_reports
    from shadow_fund_store import clock_slot, enabled, process_batch, record_skipped_close

    leader = enabled("active_etf_leader_v1")
    funds = enabled("shadow_funds_v1")
    slot = clock_slot(now)
    if not (leader or funds) or not slot or not is_twse_trading_day(now.date()):
        return False
    if not _background_work_memory_safe(reserve_mb=80, label="影子基金"):
        if slot == "final":
            conn = get_db_connection()
            try:
                record_skipped_close(conn, now, "服務記憶體保護觸發，已跳過最後一輪")
            finally:
                release_db_connection(conn)
        return False

    def process():
        # Evaluate wall time inside the worker so a queued job cannot fill after cutoff.
        started = taiwan_now()
        if not clock_slot(started):
            return "超出影子基金營運時段"
        day = started.date().isoformat()
        action_key = SOURCE_PREFIX + day
        saved = (_load_shared_data_snapshot(action_key) or {}).get("payload") or {}
        if not saved.get("coverage") or not all(saved["coverage"].values()):
            from shadow_fund_store import read_open_symbols
            priority = _shadow_read(read_open_symbols)
            reports = get_reports(started.date(), priority=priority)
            _save_shared_data_snapshot(action_key, reports, data_date=day)
        try:
            from active_etf_tracker import refresh_missing_nav
            refresh_missing_nav(taiwan_now(), _load_shared_data_snapshot, _save_shared_data_snapshot, day)
        except Exception as exc:
            print(f"影子基金淨值補抓暫緩：{type(exc).__name__}", flush=True)
        mapping = {symbol: industry_name(value) for symbol, value in get_industry_map().items()}
        return _run_shadow_batch_with_retry(
            lambda conn: process_batch(conn, taiwan_now(), previous=_active_etf_previous_day,
                                       is_open=is_twse_trading_day, industry=mapping, leader_on=leader,
                                       funds_on=funds, clock=taiwan_now),
            slot=clock_slot(started))

    run_in_background("影子基金與領先者盤後批次", process)
    return True

_shadow_schedule_lock = threading.Lock()

_shadow_scheduled_day = None


def _arm_shadow_schedule(now):
    """Arm the four local clock slots without increasing the market monitor cadence."""
    from shadow_fund_store import clock_slot, enabled

    if not (enabled("shadow_funds_v1") or enabled("active_etf_leader_v1")):
        return
    if not is_twse_trading_day(now.date()) or (now.hour, now.minute) > (19,30):
        return
    global _shadow_scheduled_day
    with _shadow_schedule_lock:
        if _shadow_scheduled_day == now.date():
            return
        _shadow_scheduled_day = now.date()

    def run_slot():
        try:
            _queue_shadow_funds(taiwan_now())
        except Exception as exc:
            print(f"影子基金排程暫緩：{type(exc).__name__}", flush=True)

    if clock_slot(now):
        run_slot()
    for hour, minute in ((18,50),(19,0),(19,15),(19,30)):
        target = now.replace(hour=hour, minute=minute, second=5, microsecond=0)
        wait = (target-now).total_seconds()
        if wait > 0 and clock_slot(now) != clock_slot(target):
            timer = threading.Timer(wait, run_slot)
            timer.daemon = True
            timer.start()


@app.post("/cron/shadow-funds")
def cron_shadow_funds():
    secret = os.environ.get("CRON_SECRET")
    supplied = request.headers.get("X-Cron-Secret", "")
    if not secret or not hmac.compare_digest(secret.encode(), supplied.encode()):
        abort(403)
    queued = _queue_shadow_funds(taiwan_now())
    return jsonify(queued=queued), 202 if queued else 200


@app.route("/web/active-etf")
@web_login_required
def web_active_etf(uid):
    from active_etf_tracker import ACTIVE_CODE, dashboard, fetch_holdings, holdings_due, render_detail, render_holding_history, render_list, render_reports
    from notification_center import ETF_NOTICE_URL
    from asset_versions import ACTIVE_ETF_CSS_VERSION
    from shadow_fund_store import enabled, read_leaders
    from shadow_fund_ui import render_lab, render_leader
    code = str(request.args.get("code") or "").strip().upper()
    reports_view = request.args.get("view") == "reports" and not code
    flows_view = request.args.get("view") == "flows" and not code
    lookup_view = request.args.get("view") == "lookup" and not code
    research_view = request.args.get("view") == "research" and not code
    leader_on = enabled("active_etf_leader_v1")
    leader_window = request.args.get("leader_window", 90, type=int)
    leader_window = 180 if leader_window == 180 else 90
    leader_page = min(10000,max(1,request.args.get("lab_page",1,type=int)))
    if request.args.get("view") == "shadow" and not code:
        if not enabled("shadow_funds_v1"):
            abort(404)
        title = "影子基金"
        if not wants_fragment():
            return render_loading_shell(title, "active_etf", ["正在讀取影子基金帳本…"], staged=False)
        # The previous tab may still be using an older shell after deployment.
        body = ('<link rel="stylesheet" href="/static/shadow-fund.css?v=12">'
                # A home-screen app keeps the shell it opened with; ship the tab script with the
                # content so tabs switch in place even before that shell reloads.
                '<script defer src="/static/shadow-fund.js?v=2"></script>'
                # 切頁時外框依網址路徑把標題設成「主動式 ETF」；內容腳本在那之後才跑，這裡改回來。
                '<script>(function(){var t=document.querySelector(".app-header h1");'
                'if(t)t.textContent="影子基金";document.title="影子基金｜台股 BOT";})();</script>')
        options, span = _shadow_params()
        if options["fund"]:
            # Every tab in one response, so switching tabs needs no request.
            from shadow_fund_ui import render_fund
            body += render_fund(_shadow_fund_tabs(options, span), **options, span=span,
                                names=_etf_lookup_names())
        else:
            model, options, span = _shadow_lab_payload()
            body += render_lab(model, **options, span=span,
                               names=_etf_lookup_names() if model.get("today") else None)
        response = make_response(respond_page(title, body, "active_etf"))
        response.headers["Cache-Control"] = "private, no-store"
        return response
    title = ("經理人情報" if research_view else "個股反查" if lookup_view else
             "今日訊號" if flows_view else "ETF 操作日報" if reports_view else "主動式 ETF")
    if code and not ACTIVE_CODE.fullmatch(code):
        abort(404)
    if not wants_fragment():
        return render_loading_shell(title, "active_etf", ["正在讀取官方 ETF 資料…"], staged=False)
    now = taiwan_now()
    expected_day = _industry_expected_close(now)
    holdings_day = _active_etf_target_day(now)
    previous_day = _active_etf_previous_day(holdings_day)
    daily_view = bool(code and request.args.get("tab") == "daily")
    requested_report = request.args.get("date")
    if requested_report and (daily_view or reports_view):
        try:
            report_date = date.fromisoformat(requested_report)
        except ValueError:
            abort(400)
        if not now.date() - timedelta(days=13) <= report_date <= date.fromisoformat(holdings_day):
            abort(400)
        holdings_day = report_date.isoformat()
        previous_day = _active_etf_previous_day(holdings_day)
    preload_view = request.headers.get("X-StockBot-Preload") == "1"
    snapshot_refresh = request.args.get("snapshot") == "1" and not preload_view
    research_fragments = {}

    def read_etf_snapshot(key, max_age_seconds=None):
        return _load_shared_data_snapshot(key, max_age_seconds=max_age_seconds, bypass_memory=snapshot_refresh)

    holding_symbol = str(request.args.get("holding") or "").strip().upper()
    if holding_symbol and not re.fullmatch(r"[0-9A-Z][0-9A-Z._:-]{0,31}", holding_symbol):
        abort(404)
    data = dashboard(now, read_etf_snapshot, _save_shared_data_snapshot,
                     refresh=request.args.get("refresh") == "1" and not preload_view,
                     target_day=expected_day, reload_saved=snapshot_refresh)
    sync = read_etf_snapshot(ACTIVE_ETF_SYNC_STATUS, max_age_seconds=ACTIVE_ETF_HOLDINGS_MAX_AGE)
    if research_view:
        from active_etf_intelligence import ARCHIVE_AGE, PREFIX
        from active_etf_intelligence_ui import VIEWS, link as research_link, render_research
        from industry_map_store import IndustryStore
        from notification_center import ETF_ANOMALY_PREF_PREFIX, notification_scope

        products = {key: item for key, item in (data.get("products") or {}).items() if item.get("kind") != "債券"}
        fund = request.args.get("fund", "").strip().upper()
        symbol = request.args.get("symbol", "").strip().upper()[:32]
        if not re.fullmatch(r"[0-9A-Z][0-9A-Z._: -]{0,31}", symbol):
            symbol = ""
        requested_symbol = symbol
        if fund not in products:
            fund = next(iter(products), "")

        def research_snapshot(key):
            record = read_etf_snapshot(PREFIX + key, ARCHIVE_AGE)
            try:
                return IndustryStore.unpack(record["payload"]) if record else {}
            except (ValueError, KeyError, TypeError, zlib.error):
                return {}

        index = research_snapshot("index")
        snapshot = research_snapshot(f"fund:{fund}") if fund else {}
        if not symbol:
            ledgers = snapshot.get("ledgers", {})
            symbol = max(ledgers, key=lambda key: (ledgers[key]["current"]["weight"] or 0, key), default="")
        window = request.args.get("window", 60, type=int)
        window = window if window in (0, 20, 60, 120) else 60
        back = request.args.get("back")
        default_back = "/web/active-etf?" + urlencode({"code": fund}) if fund else "/web/active-etf"
        if back == "/web/active-etf?view=flows":
            back_url = back
        elif back == ETF_NOTICE_URL:
            back_url = back
        elif back == "lookup" and symbol:
            back_url = "/web/active-etf?" + urlencode({"view": "lookup", "q": symbol})
        elif back == "holdings" and fund:
            back_url = "/web/active-etf?" + urlencode({"code": fund, "tab": "holdings"})
        elif back == "holding" and fund and symbol:
            back_url = "/web/active-etf?" + urlencode({"code": fund, "tab": "holdings", "holding": symbol})
        else:
            back_url = default_back
        alerts = None
        csrf = ""
        batch_research = preload_view and request.args.get("research_batch") == "1"
        selected_view = request.args.get("research")
        if fund and (selected_view == "anomaly" or batch_research):
            preference = read_etf_snapshot(ETF_ANOMALY_PREF_PREFIX + notification_scope(uid) + ":" + fund, ARCHIVE_AGE)
            alerts = bool(((preference or {}).get("payload") or {}).get("enabled"))
            csrf = current_web_csrf_token()
        names = _etf_lookup_names()

        def research_body(view):
            return render_research(view, fund, symbol, products, snapshot, index,
                                   names=names, target=holdings_day, window=window, back=back_url,
                                   alerts=alerts, csrf=csrf, token=request.args.get("t"))

        if batch_research:
            for view in VIEWS:
                fragment = research_body(view)
                urls = [research_link(view, fund, lookup_symbol, back=back or "", window=window)
                        for lookup_symbol in dict.fromkeys((requested_symbol, symbol))]
                research_fragments[view] = (urls, fragment)
            body = research_fragments[selected_view if selected_view in VIEWS else "cost"][1]
        else:
            body = research_body(selected_view)
    elif lookup_view:
        from active_etf_lookup import lookup_matches, render_lookup

        products = {symbol: item for symbol, item in (data.get("products") or {}).items()
                    if item.get("kind") == "台股"}
        names = _etf_lookup_names()
        query = str(request.args.get("q") or "").strip()[:40]
        matches = lookup_matches(names, query)
        exact = [row for row in matches if query.casefold() in (row[0].casefold(), row[1].casefold())]
        selected = exact or matches
        days = [holdings_day]
        histories, quotes = {}, {}
        if len(selected) == 1:
            symbol = selected[0][0]
            for _ in range(60):
                days.append(_active_etf_previous_day(days[-1]))
            histories = _active_etf_lookup_disclosures(products, holdings_day, days, [symbol])
            quotes = _etf_lookup_market(days, {symbol}, read_etf_snapshot)[symbol]
        body = render_lookup(products, histories, days, query, names=names, quotes=quotes,
                             nav=data.get("history"), favorites=get_user_watchlist(uid), token=request.args.get("t"))
        if leader_on and len(selected) == 1:
            leader = _shadow_read(read_leaders, symbol=symbol, page=leader_page)
            body = body.removesuffix("</section>") + render_leader(leader, symbol=symbol, page=leader_page) + "</section>"
    elif flows_view:
        body = _etf_flows_body(data, holdings_day, request.args, read_etf_snapshot)
    elif reports_view:
        products = data.get("products") or {}
        audit = _active_etf_disclosure_audit(products, holdings_day, previous_day, include_positions=True) if products else {}
        body = render_reports(data, audit, holdings_day, previous_day)
    elif not data.get("products") or (code and code not in data["products"]):
        body = ('<section class="active-etf"><p>目前找不到這份官方資料。</p>'
                '<a data-app-nav="1" href="/web/active-etf?refresh=1">重新讀取商品清單 ›</a></section>')
    elif code and holding_symbol:
        from industry_map import ARCHIVE_PREFIX
        from industry_map_store import IndustryStore

        holdings = fetch_holdings(code, now, lambda key: read_etf_snapshot(key, ACTIVE_ETF_HOLDINGS_MAX_AGE),
                                  _save_shared_data_snapshot)
        predecessors = {snapshot["day"]: _active_etf_previous_day(snapshot["day"]) for snapshot in holdings}
        stock_closes = {}
        if data["products"][code].get("kind") == "台股" and any(holding_symbol in snapshot["rows"] for snapshot in holdings):
            cached_quote = _homepage_global_history_cache([holding_symbol]).get(holding_symbol, {})
            stock_closes = {day.isoformat(): close for day, close in _history_from_quote(cached_quote)
                            if day < now.date()}
            keys = [f"{ARCHIVE_PREFIX}{market}:{basis}" for basis in predecessors for market in ("twse", "tpex")]
            archives = _load_shared_data_snapshots_bulk(keys, max_age_seconds=ACTIVE_ETF_HOLDINGS_MAX_AGE)
            for key, snapshot in archives.items():
                basis = key.rsplit(":", 1)[-1]
                if not snapshot or str(snapshot.get("data_date"))[:10] != basis:
                    continue
                payload = IndustryStore.unpack(snapshot["payload"])
                quote = payload["quotes"].get(holding_symbol)
                if payload.get("day") == basis and quote:
                    stock_closes[basis] = quote[1]
            for market in ("twse", "tpex"):
                snapshot = (_load_shared_data_snapshot(f"official_daily_close_quotes:{market}") or {}).get("payload") or {}
                quote = (snapshot.get("quotes") or {}).get(holding_symbol) or {}
                if quote.get("close_is_final") is True and quote.get("close"):
                    stock_closes[str(quote.get("close_date"))[:10]] = quote["close"]
        body = render_holding_history(code, holding_symbol, holdings, predecessors, stock_closes,
                                      fund_name=data["products"][code]["name"],
                                      show_cost=data["products"][code].get("kind") == "台股")
    elif code:
        fund = data["products"][code]
        from etf_issuer_holdings import has_reader
        from active_etf_intelligence import ARCHIVE_AGE, PREFIX
        from industry_map_store import IndustryStore

        name = fund.get("name") or ""
        holdings = fetch_holdings(code, now, lambda key: read_etf_snapshot(key, ACTIVE_ETF_HOLDINGS_MAX_AGE),
                                  _save_shared_data_snapshot)
        if request.args.get("refresh") == "1" and not daily_view and has_reader(name) and holdings_due(code):
            def update_holdings():
                history = fetch_holdings(code, now, _load_active_etf_holdings, _save_shared_data_snapshot,
                                         refresh=True, name=name)
                return history[-1]["day"] if history else "投信持股待更新"

            run_in_background(f"ETF持股:{code}", update_holdings)
        distribution_snapshot = _load_shared_data_snapshot(
            ETF_DISTRIBUTION_SNAPSHOT_KEY, max_age_seconds=ETF_DISTRIBUTION_SHARED_MAX_AGE)
        distribution = (((distribution_snapshot or {}).get("payload") or
                         _etf_distribution_cache.get("data") or {}).get(code))
        industries = get_industry_map() if holdings and data["products"][code].get("kind") == "台股" else {}
        report_day = holdings_day
        if holdings and holdings[-1]["day"] < holdings_day and not (daily_view and requested_report):
            report_day = holdings[-1]["day"]
        report_previous = previous_day if report_day == holdings_day else _active_etf_previous_day(report_day)
        audit = _active_etf_disclosure_audit([code], report_day, report_previous)
        research = None
        if fund.get("kind") != "債券":
            saved_research = read_etf_snapshot(PREFIX + f"fund:{code}", ARCHIVE_AGE)
            if saved_research:
                try:
                    research = IndustryStore.unpack(saved_research["payload"])
                except (ValueError, KeyError, TypeError, zlib.error):
                    pass
        leader_html = ""
        if leader_on and fund.get("kind") == "台股":
            leader = _shadow_read(read_leaders, etf=code, window=leader_window, page=leader_page)
            leader_html = render_leader(leader, etf=code, window=leader_window, page=leader_page)
        body = render_detail(code, data, holdings, distribution, now.date(),
                             industry=lambda symbol: industry_name(industries[symbol]) if symbol in industries else None,
                             holdings_day=report_day, previous_day=report_previous, audit=audit.get(code),
                             initial_tab=request.args.get("tab", "overview"), research=research, leader_html=leader_html)
    else:
        if snapshot_refresh:
            _queue_active_etf_close_retry(now)
        if not sync and not preload_view and not snapshot_refresh:
            run_in_background(ACTIVE_ETF_SYNC_JOB, lambda: _refresh_active_etf_after_close(missing_only=True))
        audit = _active_etf_disclosure_audit(data["products"], holdings_day, previous_day)
        performance_days = {}
        basis = data.get("close_day")
        if basis:
            for index in range(1, 61):
                basis = _active_etf_previous_day(basis)
                if index in (5, 20, 60):
                    performance_days[index] = basis
        body = render_list(data, expected_day=expected_day, disclosures=audit, holdings_day=holdings_day,
                           previous_day=previous_day, performance_days=performance_days, favorites=get_user_watchlist(uid))
    stamp = (sync or {}).get("computed_at")
    clock = stamp.astimezone(now.tzinfo).strftime("%m/%d %H:%M") if stamp else "待同步"
    refresh_params = {key: request.args[key] for key in ("view", "code", "tab", "holding", "q", "start", "end", "fund", "issuer",
                                                        "sort", "all", "research", "symbol", "window", "back", "date")
                      if request.args.get(key)}
    refresh_href = "/web/active-etf?" + urlencode({**refresh_params, "snapshot": "1"})
    refreshed = f"已讀取資料 {now:%H:%M}" if snapshot_refresh else ""
    # 同步狀態：綠點＝已同步，黃色標籤＝待同步；右邊兩顆小圓鈕（通知台、刷新快照），文字留給讀屏。
    toolbar = (f'<div class="etf-snapshot-strip{" is-synced" if stamp else " is-pending"}" data-etf-snapshot-stamp="{html.escape(stamp.isoformat() if stamp else "")}">'
               f'<span><i class="etf-sync-dot" aria-hidden="true"></i>持股同步 <b>{html.escape(clock)}</b><small data-etf-refresh-feedback role="status">{refreshed}</small></span>'
               '<div class="etf-snapshot-actions">'
               f'<a data-app-nav="1" class="etf-strip-bell" href="{ETF_NOTICE_URL}" aria-label="通知台" title="通知台">'
               '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9a6 6 0 1 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9"/><path d="M10 20a2 2 0 0 0 4 0"/></svg><span>通知台</span></a>'
               f'<a data-app-nav="1" class="etf-strip-refresh" data-etf-snapshot-refresh href="{html.escape(refresh_href)}" aria-label="重新整理" title="重新整理">'
               '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5"/></svg><span>重新整理</span></a></div></div>')
    layout_guard = """<script data-etf-layout-version>
(() => {
  const sheet = document.querySelector('link[href*="/static/active-etf.css?"]');
  if (!sheet || new URL(sheet.href).searchParams.get('v') === '""" + ACTIVE_ETF_CSS_VERSION + """') return;
  const target = new URL(location.href);
  if (target.pathname !== '/web/active-etf' || target.searchParams.get('etf_ui') === '35') return;
  target.searchParams.delete('fragment');
  target.searchParams.set('etf_ui', '35');
  location.replace(target.href);
})();
</script>"""

    def with_toolbar(fragment, controls):
        opening = fragment.index(">") + 1
        return fragment[:opening] + controls + fragment[opening:] + layout_guard

    if research_fragments:
        packet = []
        for urls, fragment in research_fragments.values():
            bundle_refresh = urls[0] + "&snapshot=1"
            controls = toolbar.replace(html.escape(refresh_href), html.escape(bundle_refresh))
            packet.append({"urls": urls, "html": preserve_web_token(inject_csrf_inputs(with_toolbar(fragment, controls)))})
        response = jsonify(fragments=packet)
    else:
        response = make_response(respond_page(title, with_toolbar(body, toolbar), "active_etf"))
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/web/etf")
@web_login_required
def web_etf(uid):
    """ETF 專區已移除；舊連結帶回「更多」。"""
    return redirect("/web/more")
