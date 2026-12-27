

def _line_external_browser_url(url):
    """LINE URI action: force normal external browser instead of LINE in-app browser."""
    if not url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}openExternalBrowser=1"


import app_installs
import os
import re
import daily_gaps
import db_usage
import inst_store
import snapshot_cache
import price_levels
import price_limits
import live_quotes
import calendar
import html
import base64
import csv
import io
import ssl
import socket
import time
import uuid
import threading
from market_quotes import quote_freshness, prefer_quote
from web_process import on_web_process_start
from taiex_reduction import ReductionAlerts, push_text as push_reduction_text, render_admin as render_reduction_admin
from taiex_line_cards import admin_action as taiex_line_admin_action
import demo_mode
import line_cards
from welcome_pages import (render_about_page, render_privacy_page,
                           render_terms_page, render_welcome_page,
                           render_not_found_page)
from leaderboard_view import render_member_holdings, render_strategy_details
import math
import caution
import trade_journal
import struct
import zlib
import gzip
import statistics
import resource
import requests
from requests.adapters import HTTPAdapter
import psycopg2
from psycopg2 import pool
import psycopg2.extensions
from psycopg2.extras import execute_values
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlsplit
from html.parser import HTMLParser
from flask import Flask, abort, has_request_context, request, jsonify
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import (MessageEvent, TextMessage, TextSendMessage,
                            FlexSendMessage, FollowEvent, PostbackEvent,
                            QuickReply, QuickReplyButton, MessageAction)
from datetime import datetime, timedelta, timezone, date
from concurrent.futures import ThreadPoolExecutor

# glibc gives every thread its own malloc arena; with gunicorn threads plus background
# jobs the freed-but-unreturned memory in each arena added tens of MiB on a 512 MiB
# instance. Two arenas is plenty for this workload (no effect on non-glibc systems).
try:
    import ctypes as _ctypes_arena
    _ctypes_arena.CDLL(None).mallopt(-8, 2)  # M_ARENA_MAX
except Exception:
    pass

from tw_calendar import (
    TW_TZ, _TWSE_MARKET_CALENDAR, _is_taiwan_intraday_window, _taiwan_post_close, _twse_calendar_day_info,
    as_taiwan_datetime, is_twse_trading_day, taiwan_now, taiwan_today,
)
APP_BUILD = "V292_HOME_LIGHT"
from page_shell import (
    UI_BUILD, WORKBENCH_ROUTE_CSS, fmt_pct, plain_text_page, render_loading_shell, render_page,
    respond_page, wants_fragment,
)
from daily_home_context import (
    _HOMEPAGE_CACHE_LOCK, _HOMEPAGE_SHARED_CACHE, _HOMEPAGE_SHARED_CACHE_BY_KEY, _change_event_identity,
    _get_daily_home_context, _premarket_json_value, _premarket_record_list, _premarket_record_map,
    _schedule_homepage_shared_data_refresh,
)
from home_page import _db_diag_set
from positions_page import _HOMEPAGE_JOURNAL_CACHE, _journal_changed, _year_closes
from home_prices import (
    _get_homepage_prices_cached, _get_homepage_render_prices, _homepage_global_history_cache,
    _homepage_quote_for, _same_day_home_quote_map, _schedule_homepage_taiex_refresh,
)
# V261: history is slow-changing data. Keep useful in-process series and refresh it
# in the background, rather than making every 4-minute cache miss read a large JSONB
# snapshot or synchronously redownload 3 months of Yahoo data.
_HOMEPAGE_QUOTE_MAP_MEMORY_TTL = max(3600.0, float(os.environ.get("HOMEPAGE_QUOTE_MAP_MEMORY_TTL_SECONDS", "21600")))
from background_jobs import (
    JOB_RECOVERY_MINUTES, JOB_STALE_MINUTES, RENDER_MEMORY_LIMIT_MB, _BACKGROUND_JOB_EXECUTOR,
    _BACKGROUND_JOB_QUEUED, _BACKGROUND_JOB_SUBMISSION_LOCK, _DAILY_SNAPSHOT_DOWNLOAD_CONTEXT,
    _background_work_memory_safe, _current_process_rss_bytes, _job_owner_gone, mark_job_boot,
    run_in_background,
)
from etf_rankings import (
    ETF_CATEGORY_SCORE_WEIGHTS, _etf_recent_distribution_records, _history_from_quote,
    _market_return_for_window, build_etf_product_rankings, fetch_twse_etf_product_metrics,
)
from trade_charts import (
    PROFILE_FIELDS, _cost_card, _positions_fee_settings, net_profit, portfolio_trend_series_cached,
    render_stock_sparkline, render_trade_habits, render_trade_habits_after, update_profile,
)
from page_caches import (
    _FUGLE_BG_VIEW_CACHE, _PORTFOLIO_TREND_HTML_CACHE, _PORTFOLIO_TREND_HTML_CACHE_LOCK,
    _PORTFOLIO_TREND_SERIES_CACHE, _WEB_FRAGMENT_CACHE_LOCK, _clear_portfolio_trend_html_cache,
    _web_fragment_cache_clear, _web_fragment_cache_get, _web_fragment_cache_put,
)
from fugle_quotes import _apply_fugle_browser_quotes, _fugle_background_service, _fugle_background_view


from price_history import (
    _cached_mis_quotes, _daily_bars, _demo_portfolio_history, _etf_lookup_market, _fetch_taiex_history,
    _workbench_number, last_closed_session, next_taiwan_trading_day, saved_after_last_close,
    trading_days_since,
)


import random
import math
import json
from collections import defaultdict

# ===== 每日盤前變化偵測（內嵌版） =====
CHANGE_LEVEL = {"S": 4, "A": 3, "B": 2, "C": 1}
LEVEL_LABEL = {"S": "重大變化", "A": "明顯變化", "B": "一般變化", "C": "無明顯變化"}


def configure_daily_change_detector(**dependencies):
    """把既有單檔 bot 的函式注入本模組，避免複製資料抓取與評分邏輯。"""
    globals().update(dependencies)


def _require_dependencies():
    required = ("get_db_connection", "release_db_connection", "compute_screener_rows",
                "fetch_taiex_summary", "fetch_quotes_bulk", "fetch_stock_news",
                "get_user_watchlist", "compute_watchlist_scores", "get_notify_users", "get_anomaly_notify_users",
                "get_all_watchlist_user_ids", "stock_display_name")
    missing = [name for name in required if name not in globals()]
    if missing:
        raise RuntimeError("每日盤前變化偵測尚未注入既有 bot 函式：" + ", ".join(missing))



def init_premarket_change_tables():
    _require_dependencies()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS premarket_snapshots (
            snapshot_date DATE PRIMARY KEY,
            previous_trade_date DATE,
            blackhorse JSONB NOT NULL DEFAULT '[]'::jsonb,
            radar JSONB NOT NULL DEFAULT '[]'::jsonb,
            market JSONB NOT NULL DEFAULT '{}'::jsonb,
            news JSONB NOT NULL DEFAULT '[]'::jsonb,
            institutional JSONB NOT NULL DEFAULT '{}'::jsonb,
            briefing_date DATE,
            created_at TIMESTAMP DEFAULT NOW()
        )
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS premarket_events (
            id BIGSERIAL PRIMARY KEY,
            snapshot_date DATE NOT NULL,
            user_id TEXT,
            severity CHAR(1) NOT NULL CHECK (severity IN ('S','A','B','C')),
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL,
            evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
            event_key TEXT NOT NULL,
            briefing_date DATE,
            created_at TIMESTAMP DEFAULT NOW(),
            UNIQUE(snapshot_date, user_id, event_key)
        )
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS intraday_market_samples (
            id BIGSERIAL PRIMARY KEY,
            sample_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            index_name TEXT NOT NULL DEFAULT 'TAIEX',
            index_value NUMERIC NOT NULL,
            previous_close NUMERIC NOT NULL,
            pct NUMERIC NOT NULL
        )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_intraday_market_samples_time ON intraday_market_samples(index_name, sample_at DESC)")
        cur.execute("ALTER TABLE premarket_snapshots ADD COLUMN IF NOT EXISTS institutional JSONB NOT NULL DEFAULT '{}'::jsonb")
        cur.execute("ALTER TABLE premarket_snapshots ADD COLUMN IF NOT EXISTS briefing_date DATE")
        cur.execute("ALTER TABLE premarket_events ADD COLUMN IF NOT EXISTS briefing_date DATE")
        # 舊資料以平日規則補上顯示日；新資料由程式明確寫入下一交易日。
        cur.execute("""
            UPDATE premarket_snapshots
            SET briefing_date = CASE EXTRACT(ISODOW FROM snapshot_date)
                WHEN 5 THEN snapshot_date + 3
                WHEN 6 THEN snapshot_date + 2
                ELSE snapshot_date + 1
            END
            WHERE briefing_date IS NULL
        """)
        cur.execute("""
            UPDATE premarket_events
            SET briefing_date = CASE EXTRACT(ISODOW FROM snapshot_date)
                WHEN 5 THEN snapshot_date + 3
                WHEN 6 THEN snapshot_date + 2
                ELSE snapshot_date + 1
            END
            WHERE briefing_date IS NULL
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_premarket_events_date ON premarket_events(snapshot_date, severity)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_premarket_events_briefing ON premarket_events(briefing_date, severity)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_premarket_events_home_user_key ON premarket_events(briefing_date, user_id, event_key)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_premarket_events_home_sort ON premarket_events(briefing_date, user_id, severity, id DESC)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_premarket_snapshots_briefing ON premarket_snapshots(briefing_date)")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        release_db_connection(conn)


from today_changes import (
    US_INDEX_SNAPSHOT_KEY, _daily_signal_state, _format_level_price, _jsonable, _level_score_label,
    _premarket_display_date, get_us_indices_override,
)


def _trade_date(rows):
    dates = []
    for row in rows or []:
        for key in ("trade_date", "date", "data_date"):
            if row.get(key):
                try:
                    dates.append(date.fromisoformat(str(row[key])[:10]))
                except ValueError:
                    pass
    return max(dates) if dates else None


def _normalise_pick_rows(rows, mode):
    from notification_center import BLACKHORSE_FACTORS, radar_stock_evidence

    result = []
    for rank, row in enumerate(rows or [], 1):
        code = str(row.get("code") or "").strip()
        if not code:
            continue
        result.append({
            "code": code,
            "name": row.get("name") or stock_display_name(code, fallback=code),
            "rank": int(row.get("rank") or rank),
            "score": row.get("score"),
            "breakout": row.get("breakout") or "",
            "vol_ratio": row.get("vol_ratio"),
            "streak": row.get("streak"),
            "pct": row.get("pct"),
            "mode": mode,
        })
        if mode == "blackhorse":
            result[-1]["factors"] = {key: row[key] for key in BLACKHORSE_FACTORS if row.get(key) is not None}
        elif mode == "radar":
            result[-1]["notice_stock"] = radar_stock_evidence(row, result[-1]["name"])
    return result


def _get_previous_snapshot(snapshot_date):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT snapshot_date, previous_trade_date, blackhorse, radar, market, news, institutional
            FROM premarket_snapshots
            WHERE snapshot_date < %s ORDER BY snapshot_date DESC LIMIT 1
        """, (snapshot_date,))
        row = cur.fetchone()
        if not row:
            return None
        return {"snapshot_date": row[0], "previous_trade_date": row[1],
                "blackhorse": row[2] or [], "radar": row[3] or [],
                "market": row[4] or {}, "news": row[5] or [],
                "institutional": row[6] or {}}
    finally:
        release_db_connection(conn)


def _save_snapshot(snapshot):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO premarket_snapshots
                (snapshot_date, previous_trade_date, blackhorse, radar, market, news, institutional, briefing_date)
            VALUES (%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s)
            ON CONFLICT (snapshot_date) DO UPDATE SET
                previous_trade_date=EXCLUDED.previous_trade_date,
                blackhorse=EXCLUDED.blackhorse, radar=EXCLUDED.radar,
                market=EXCLUDED.market, news=EXCLUDED.news,
                institutional=EXCLUDED.institutional,
                briefing_date=EXCLUDED.briefing_date, created_at=NOW()
        """, (snapshot["snapshot_date"], snapshot.get("previous_trade_date"),
              json.dumps(_jsonable(snapshot["blackhorse"]), ensure_ascii=False),
              json.dumps(_jsonable(snapshot["radar"]), ensure_ascii=False),
              json.dumps(_jsonable(snapshot["market"]), ensure_ascii=False),
              json.dumps(_jsonable(snapshot["news"]), ensure_ascii=False),
              json.dumps(_jsonable(snapshot.get("institutional", {})), ensure_ascii=False),
              snapshot.get("briefing_date")))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        release_db_connection(conn)


def _save_events(snapshot_date, user_id, events, briefing_date=None):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM premarket_events WHERE snapshot_date=%s AND user_id IS NOT DISTINCT FROM %s",
                    (snapshot_date, user_id))
        for event in events:
            cur.execute("""
                INSERT INTO premarket_events
                  (snapshot_date,user_id,severity,category,title,detail,evidence,event_key,briefing_date)
                VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s)
                ON CONFLICT (snapshot_date,user_id,event_key) DO UPDATE SET
                  severity=EXCLUDED.severity, category=EXCLUDED.category,
                  title=EXCLUDED.title, detail=EXCLUDED.detail,
                  evidence=EXCLUDED.evidence, briefing_date=EXCLUDED.briefing_date
            """, (snapshot_date, user_id, event["severity"], event["category"],
                  event["title"], event["detail"],
                  json.dumps(_jsonable(event.get("evidence", {})), ensure_ascii=False),
                  event["event_key"], briefing_date))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        release_db_connection(conn)


def _event(level, category, title, detail, key, evidence=None):
    return {"severity": level, "category": category, "title": title,
            "detail": detail, "event_key": key, "evidence": evidence or {}}


def _numeric_value_changed(old_value, new_value, tolerance=0.005):
    """比較兩個可能為 None 的數值；未知值不等於 0，也不誤判為變化。"""
    if old_value is None or new_value is None:
        return old_value != new_value
    try:
        return abs(float(new_value) - float(old_value)) > tolerance
    except (TypeError, ValueError):
        return str(old_value) != str(new_value)


def _format_watchlist_level_change_detail(evidence):
    """把自選股位階事件轉成人可讀的支撐／壓力前後比較。"""
    evidence = evidence if isinstance(evidence, dict) else {}
    old = evidence.get("old") or {}
    new = evidence.get("new") or {}
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    parts = []
    old_support, new_support = old.get("support"), new.get("support")
    old_resistance, new_resistance = old.get("resistance"), new.get("resistance")
    if old_support is not None or new_support is not None:
        if old_support is not None and new_support is not None:
            parts.append(f"支撐 {_format_level_price(old_support)} → {_format_level_price(new_support)}")
        elif new_support is not None:
            parts.append(f"支撐：前一日未保存 → 今日 {_format_level_price(new_support)}（自今日起開始記錄）")
        else:
            parts.append(f"支撐：前一日 {_format_level_price(old_support)} → 今日無有效參考")
    if old_resistance is not None or new_resistance is not None:
        if old_resistance is not None and new_resistance is not None:
            parts.append(f"壓力 {_format_level_price(old_resistance)} → {_format_level_price(new_resistance)}")
        elif new_resistance is not None:
            parts.append(f"壓力：前一日未保存 → 今日 {_format_level_price(new_resistance)}（自今日起開始記錄）")
        else:
            parts.append(f"壓力：前一日 {_format_level_price(old_resistance)} → 今日無有效參考")
    old_pos, new_pos = old.get("position"), new.get("position")
    if old_pos is not None and new_pos is not None and old_pos != new_pos:
        parts.append(f"位階 {_level_score_label(old_pos)} → {_level_score_label(new_pos)}（分數 {old_pos} → {new_pos}）")
    old_close, new_close = old.get("close"), new.get("close")
    if old_close is not None and new_close is not None:
        parts.append(f"收盤 { _format_level_price(old_close) } → { _format_level_price(new_close) }")
    return "；".join(parts) or "支撐／壓力有效參考不足，請以當日個股詳情核對。"


def _format_premarket_event_evidence(event):
    """顯示人話比較依據；保留資料可追溯性，但不把原始 JSON 直接丟給使用者。"""
    event = event if isinstance(event, dict) else {}
    category = event.get("category")
    evidence = event.get("evidence") if isinstance(event.get("evidence"), dict) else {}
    if category == "watchlist_position":
        return _format_watchlist_level_change_detail(evidence)
    if category == "watchlist":
        old = evidence.get("old") if isinstance(evidence.get("old"), dict) else {}
        new = evidence.get("new") if isinstance(evidence.get("new"), dict) else {}
        if old.get("total") is not None or new.get("total") is not None:
            return f"自選股綜合分數 {old.get('total', '待確認')} → {new.get('total', '待確認')}"
    if category == "market":
        old = evidence.get("old") if isinstance(evidence.get("old"), dict) else {}
        new = evidence.get("new") if isinstance(evidence.get("new"), dict) else {}
        return f"前一交易日：{old.get('pct', '待確認')}；今日：{new.get('pct', '待確認')}"
    detail = str(event.get("detail") or "")
    return detail or "依事件明細中的既有資料比較。"


def _pick_events(today, yesterday):
    old = {x["code"]: x for x in yesterday or []}
    new = {x["code"]: x for x in today or []}
    events = []
    old_top = (yesterday or [])[:5]
    new_top = (today or [])[:5]
    old1 = old_top[0] if old_top else None
    new1 = new_top[0] if new_top else None
    if old1 and new1 and old1["code"] != new1["code"]:
        events.append(_event("S", "blackhorse", f"黑馬 #1 換人：{new1['name']}",
            f"{old1['name']} 今日由 #1 變為 #{old1.get('rank','?')}，{new1['name']} 上升至 #1。",
            "blackhorse_no1_changed", {"old": old1, "new": new1}))
    for code in sorted(set(new) & set(old)):
        delta_rank = (old[code].get("rank") or 0) - (new[code].get("rank") or 0)
        old_score, new_score = old[code].get("score"), new[code].get("score")
        if old_score is not None and new_score is not None:
            delta_score = new_score - old_score
            evidence = {"code": code, "old": old_score, "new": new_score,
                        "old_factors": old[code].get("factors", {}),
                        "new_factors": new[code].get("factors", {})}
            if abs(delta_score) >= 15:
                events.append(_event("S", "blackhorse", f"{new[code]['name']} 黑馬分數 {old_score} → {new_score}",
                    "黑馬分數單日變化達 15 分以上。", f"blackhorse_score_{code}", evidence))
            elif abs(delta_score) >= 8:
                events.append(_event("A", "blackhorse", f"{new[code]['name']} 黑馬分數 {old_score} → {new_score}",
                    "黑馬分數出現明顯變化。", f"blackhorse_score_{code}", evidence))
            elif abs(delta_score) >= 3:
                events.append(_event("B", "blackhorse", f"{new[code]['name']} 黑馬分數 {old_score} → {new_score}",
                    "黑馬分數相較前一交易日有一般變化。", f"blackhorse_score_{code}", evidence))
        if abs(delta_rank) >= 1:
            level = "A" if abs(delta_rank) >= 3 else "B"
            events.append(_event(level, "blackhorse", f"{new[code]['name']} 黑馬排名上升 {delta_rank} 名" if delta_rank > 0 else f"{new[code]['name']} 黑馬排名下降 {abs(delta_rank)} 名",
                "排名相較前一交易日有變化。", f"blackhorse_rank_{code}", {"code": code, "old": old[code].get("rank"), "new": new[code].get("rank")}))
    entered = sorted(set(new) - set(old), key=lambda c: new[c].get("rank") or 999)
    exited = sorted(set(old) - set(new), key=lambda c: old[c].get("rank") or 999)
    if entered:
        level = "S" if len(entered) >= 3 else "A"
        names = "、".join(new[c]["name"] for c in entered[:3])
        events.append(_event(level, "blackhorse", f"今日新增 {len(entered)} 檔黑馬", names, "blackhorse_entered", {"codes": entered}))
    if exited:
        level = "S" if len(exited) >= 3 else "A"
        names = "、".join(old[c]["name"] for c in exited[:3])
        events.append(_event(level, "blackhorse", f"今日掉出 {len(exited)} 檔黑馬", names, "blackhorse_exited", {"codes": exited}))
    return events


def _radar_events(today, yesterday):
    old = {x["code"]: x for x in yesterday or []}
    new = {x["code"]: x for x in today or []}
    events = []
    entered = sorted(set(new) - set(old))
    if entered:
        names = "、".join(new[c]["name"] for c in entered[:4])
        stocks = [new[c].get("notice_stock") or {"code": c, "name": new[c]["name"]} for c in entered]
        events.append(_event("A" if len(entered) < 3 else "S", "radar", f"雷達新增 {len(entered)} 檔訊號", names, "radar_entered", {"codes": entered, "stocks": stocks}))
    for code in sorted(set(new) & set(old)):
        before, after = old[code].get("breakout"), new[code].get("breakout")
        if before != after and after:
            events.append(_event("S" if "跌破" in after else "A", "breakout", f"{new[code]['name']} 出現{after}",
                "今日雷達型態狀態與前一交易日不同。", f"breakout_{code}", {"code": code, "old": before, "new": after}))
    return events


def _institutional_events(current, previous):
    events = []
    old = previous or {}
    for code in sorted(set(current) & set(old)):
        before, after = old[code], current[code]
        old_dir = (before.get("total_net_lots") or 0) > 0
        new_dir = (after.get("total_net_lots") or 0) > 0
        if (before.get("total_net_lots") or 0) != 0 and (after.get("total_net_lots") or 0) != 0 and old_dir != new_dir:
            direction = "買超轉賣超" if old_dir else "賣超轉買超"
            events.append(_event("S", "institutional", f"{after.get('name', code)} 法人方向：{direction}",
                "三大法人合計方向相較前一交易日反轉。", f"institutional_direction_{code}", {"code": code, "old": before, "new": after}))
        old_streak = before.get("streak")
        new_streak = after.get("streak")
        if old_streak is not None and new_streak is not None and abs(new_streak - old_streak) >= 1:
            side = "買超" if (after.get("total_net_lots") or 0) > 0 else "賣超"
            events.append(_event("A", "institutional", f"{after.get('name', code)} 法人連續{side} {old_streak} → {new_streak} 日",
                "連續買超／賣超天數相較前一交易日有變化。", f"institutional_streak_{code}", {"code": code, "old": old_streak, "new": new_streak}))
    return events


def _market_events(market, old_market):
    events = []
    for label, key in (("台股大盤", "taiex_pct"), ("道瓊", "^DJI_pct"), ("那斯達克", "^IXIC_pct"), ("S&P 500", "^GSPC_pct"), ("費城半導體", "^SOX_pct")):
        cur, old = market.get(key), (old_market or {}).get(key)
        if cur is None or old is None:
            continue
        delta = cur - old
        if abs(delta) >= 2:
            events.append(_event("S", "market", f"{label} 變化 {old:+.2f}% → {cur:+.2f}%", "大盤或美股主要指數出現重大日間變化。", f"market_{key}", {"old": old, "new": cur}))
        elif abs(delta) >= 1:
            events.append(_event("A", "market", f"{label} 變化 {old:+.2f}% → {cur:+.2f}%", "指數方向相較前一交易日明顯改變。", f"market_{key}", {"old": old, "new": cur}))
        elif abs(delta) >= 0.5:
            events.append(_event("B", "market", f"{label} 變化 {old:+.2f}% → {cur:+.2f}%", "指數相較前一交易日有一般變化。", f"market_{key}", {"old": old, "new": cur}))
    return events


def _news_events(news, old_news):
    events = []
    count_delta = len(news or []) - len(old_news or [])
    if count_delta >= 3:
        events.append(_event("A", "news", f"相關新聞增加 {count_delta} 則", "僅統計現有新聞來源回傳的標題數量。", "news_count", {"old": len(old_news or []), "new": len(news or [])}))
    important_words = ("台積電", "聯準會", "CPI", "非農", "關稅", "制裁", "併購", "財報", "法說", "停牌", "重大", "警示")
    matched = [n.get("title", "") for n in news or [] if any(w.lower() in n.get("title", "").lower() for w in important_words)]
    if matched:
        events.append(_event("S", "news", "出現重大相關新聞標題", "以下僅列現有來源回傳的標題，不自行生成解讀。", "news_important", {"titles": matched[:5]}))
    elif count_delta:
        events.append(_event("B", "news", f"相關新聞數量 {len(old_news or [])} → {len(news or [])}", "新聞數量有變化，但未命中規則式重大關鍵字。", "news_count_minor", {"old": len(old_news or []), "new": len(news or [])}))
    return events


def refresh_us_indices():
    """
    單獨更新美股四大指數，存進共享快照。

    為什麼要分開存：首頁讀的是「前一交易日收盤後」建立的盤前快照，
    那份快照在台灣時間 18:xx 建立，當時抓到的是那天凌晨收盤的美股。
    等到隔天早上使用者打開首頁，美股又收了一盤，
    但畫面還是顯示前一晚的數字——看起來就是「前天的」。

    改由 warmup（交易日 07:50）另外更新一次：那時美股已經收盤（約 04:00），
    抓到的就是最新一盤。首頁只讀快照不抓網路，載入速度不受影響。
    """
    symbols = [sym for _label, sym in BRIEF_INDICES]
    quotes = fetch_quotes_bulk(symbols) or {}
    payload = {}
    for symbol in symbols:
        quote = quotes.get(symbol)
        if not quote:
            continue
        close, pct, diff = quote
        for suffix, value in (("close", close), ("pct", pct), ("diff", diff)):
            if value is None:
                continue
            try:
                payload[f"{symbol}_{suffix}"] = float(value)
            except (TypeError, ValueError):
                pass
        if _QUOTE_DATES.get(symbol):
            payload[f"{symbol}_date"] = _QUOTE_DATES[symbol]
        if _QUOTE_OBSERVED_AT.get(symbol):
            payload[f"{symbol}_observed_at"] = _QUOTE_OBSERVED_AT[symbol]
    if not payload:
        return 0
    payload["captured_at"] = taiwan_now().strftime("%Y-%m-%d %H:%M")
    _save_shared_data_snapshot(US_INDEX_SNAPSHOT_KEY, payload,
                               data_date=taiwan_today())
    return len([k for k in payload if k.endswith("_pct")])


def _current_market():
    """保存盤前頁需要的真實收盤資料；事件偵測仍只讀 *_pct 欄位。"""
    market = {}
    taiex = fetch_taiex_summary() or {}
    if taiex:
        for key in ("pct", "change_pct", "percent"):
            if taiex.get(key) is not None:
                try:
                    market["taiex_pct"] = float(taiex[key])
                except (TypeError, ValueError):
                    pass
                break
        for source_key, target_key in (("close", "taiex_close"),
                                       ("pts", "taiex_diff"),
                                       ("date", "taiex_date")):
            value = taiex.get(source_key)
            if value not in (None, ""):
                if target_key.endswith("_date"):
                    market[target_key] = str(value)
                else:
                    try:
                        numeric = float(str(value).replace(",", ""))
                        if source_key == "pts" and str(taiex.get("sign") or "") == "-":
                            numeric = -abs(numeric)
                        market[target_key] = numeric
                    except (TypeError, ValueError):
                        pass
    # 台指期夜盤是台股大盤下方的獨立市場資料，不加入原本市場事件偵測範圍。
    taiex_night = fetch_taifex_night_summary() or {}
    for source_key, target_key in (("close", "taiex_night_close"),
                                   ("diff", "taiex_night_diff"),
                                   ("pct", "taiex_night_pct"),
                                   ("date", "taiex_night_date"),
                                   ("contract", "taiex_night_contract")):
        value = taiex_night.get(source_key)
        if value not in (None, ""):
            if source_key in ("date", "contract"):
                market[target_key] = str(value)
            else:
                try:
                    market[target_key] = float(value)
                except (TypeError, ValueError):
                    pass

    # MU 與 LITE 是盤前頁要直接看的個股，不改變原本的指數事件偵測範圍。
    symbols = ["^DJI", "^IXIC", "^GSPC", "^SOX", "MU", "LITE"]
    quotes = fetch_quotes_bulk(symbols) or {}
    for symbol in symbols:
        q = quotes.get(symbol)
        if isinstance(q, dict):
            close, pct, diff = q.get("close"), q.get("pct"), q.get("diff")
        elif isinstance(q, (tuple, list)) and len(q) >= 3:
            # fetch_quotes_bulk() 的既有格式是 (close, pct, diff)。
            close, pct, diff = q[0], q[1], q[2]
        else:
            close = pct = diff = None
        for suffix, value in (("close", close), ("pct", pct), ("diff", diff)):
            if value is None:
                continue
            try:
                market[f"{symbol}_{suffix}"] = float(value)
            except (TypeError, ValueError):
                pass
        # 資料日一起存。美股跟台股的交易日不同步，遇到美股休市時
        # 快照裡會是前一個交易日的數字，沒有日期就看不出來。
        if _QUOTE_DATES.get(symbol):
            market[f"{symbol}_date"] = _QUOTE_DATES[symbol]
        if _QUOTE_OBSERVED_AT.get(symbol):
            market[f"{symbol}_observed_at"] = _QUOTE_OBSERVED_AT[symbol]
    return market


def collect_daily_snapshot(snapshot_date=None):
    _require_dependencies()
    snapshot_date = snapshot_date or taiwan_today()
    blackhorse_rows, _, _ = compute_screener_rows("blackhorse")
    radar_rows, _, _ = compute_screener_rows("radar")
    blackhorse = _normalise_pick_rows(sorted(blackhorse_rows or [], key=lambda x: x.get("score") if x.get("score") is not None else -1, reverse=True), "blackhorse")[:20]
    radar = _normalise_pick_rows(radar_rows, "radar")[:50]
    market = _current_market()
    news = fetch_stock_news("台股 OR 台積電 OR 聯準會", max_items=20, within_hours=36) or []
    institutional = {}
    if "fetch_institutional_data" in globals():
        raw_inst = fetch_institutional_data() or {}
        relevant = {x["code"] for x in blackhorse + radar}
        for code in relevant:
            if code in raw_inst:
                item = dict(raw_inst[code])
                if "get_consecutive_days" in globals():
                    item["streak"] = max(get_consecutive_days(code, "buy"), get_consecutive_days(code, "sell"))
                institutional[code] = item
    previous = _get_previous_snapshot(snapshot_date)
    prev_date = previous["snapshot_date"] if previous else None
    snapshot = {"snapshot_date": snapshot_date, "briefing_date": next_taiwan_trading_day(snapshot_date),
                "previous_trade_date": prev_date, "blackhorse": blackhorse, "radar": radar, "market": market,
                "news": news, "institutional": institutional}
    _save_snapshot(snapshot)
    return snapshot, previous


def build_global_events(snapshot, previous):
    if not previous:
        return []
    events = []
    events += _pick_events(snapshot["blackhorse"], previous.get("blackhorse"))
    events += _radar_events(snapshot["radar"], previous.get("radar"))
    events += _market_events(snapshot["market"], previous.get("market"))
    events += _institutional_events(snapshot.get("institutional", {}), previous.get("institutional", {}))
    events += _news_events(snapshot["news"], previous.get("news"))
    return events


def _watchlist_events(user_id, snapshot_date, previous_date):
    _require_dependencies()
    codes = get_user_watchlist(user_id) or []
    if not codes or not previous_date:
        return []
    current = compute_watchlist_scores(codes) or {}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
          SELECT code,total,position,close,support,resistance FROM watchlist_scores
          WHERE user_id=%s AND snapshot_date=%s
        """, (str(user_id), previous_date))
        old = {r[0]: {"total": r[1], "position": r[2], "close": r[3],
                      "support": r[4], "resistance": r[5]} for r in cur.fetchall()}
    finally:
        release_db_connection(conn)
    events = []
    for code, row in current.items():
        if code not in old:
            continue
        before, after = old[code], row
        delta = (after.get("total") or 0) - (before.get("total") or 0)
        name = row.get("stock", {}).get("name") or stock_display_name(code, fallback=code)
        if abs(delta) >= 10:
            events.append(_event("S", "watchlist", f"你的{name}分數 {before['total']} → {after['total']}", "自選股綜合分數出現重大變化。", f"watch_score_{code}", {"code": code, "old": before, "new": after}))
        elif abs(delta) >= 5:
            events.append(_event("A", "watchlist", f"你的{name}分數 {before['total']} → {after['total']}", "自選股綜合分數出現明顯變化。", f"watch_score_{code}", {"code": code, "old": before, "new": after}))
        # 支撐／壓力只使用既有即時報價中的實際近期高低點與均線參考；
        # 舊快照若尚未保存價位，不把缺值猜成 0，也不製造「由多少變多少」。
        stock = row.get("stock") or {}
        price = stock.get("close")
        old_price = before.get("close")
        old_pos, new_pos = before.get("position"), after.get("position")
        old_support, new_support = before.get("support"), stock.get("support")
        old_resistance, new_resistance = before.get("resistance"), stock.get("resistance")
        support_changed = _numeric_value_changed(old_support, new_support)
        resistance_changed = _numeric_value_changed(old_resistance, new_resistance)
        position_changed = (old_pos is not None and new_pos is not None and old_pos != new_pos)
        if price is not None and old_price is not None and (support_changed or resistance_changed):
            evidence = {"code": code,
                        "old": {"close": old_price, "position": old_pos,
                                "support": old_support, "resistance": old_resistance},
                        "new": {"close": price, "position": new_pos,
                                "support": new_support, "resistance": new_resistance}}
            events.append(_event("A", "watchlist_position", f"你的{name}支撐／壓力參考變化",
                                 _format_watchlist_level_change_detail(evidence),
                                 f"watch_position_{code}", evidence))
        elif price is not None and old_price is not None and position_changed:
            evidence = {"code": code,
                        "old": {"close": old_price, "position": old_pos},
                        "new": {"close": price, "position": new_pos}}
            events.append(_event("A", "watchlist_position", f"你的{name}位階評分變化",
                                 f"位階分數 {old_pos} → {new_pos}；前一交易日尚未保存完整支撐／壓力價位，暫不虛構價位變化。",
                                 f"watch_position_{code}", evidence))
    return events


def _sort_events(events):
    """依優先級排序，兼容舊快照缺少 event_key 或 severity 型別不完整。"""
    def sort_key(event):
        event = event if isinstance(event, dict) else {}
        severity = str(event.get("severity") or "C").strip().upper()
        return (-CHANGE_LEVEL.get(severity, CHANGE_LEVEL["C"]),
                str(event.get("category") or ""),
                str(event.get("event_key") or event.get("title") or ""))
    return sorted(events or [], key=sort_key)


def run_daily_change_detection(snapshot_date=None):
    snapshot, previous = collect_daily_snapshot(snapshot_date)
    events = build_global_events(snapshot, previous)
    snapshot_date = snapshot["snapshot_date"]
    briefing_date = snapshot.get("briefing_date") or next_taiwan_trading_day(snapshot_date)
    previous_date = snapshot.get("previous_trade_date")
    user_ids = set(get_notify_users() or [])
    if "get_all_watchlist_user_ids" in globals():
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


def _premarket_source_date(display_date):
    """由盤前顯示日找到收盤後產生這批事件的資料日。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT snapshot_date FROM premarket_snapshots
            WHERE briefing_date=%s ORDER BY snapshot_date DESC LIMIT 1
        """, (display_date,))
        row = cur.fetchone()
        if not row:
            cur.execute("""
                SELECT snapshot_date FROM premarket_events
                WHERE briefing_date=%s ORDER BY snapshot_date DESC LIMIT 1
            """, (display_date,))
            row = cur.fetchone()
        # 舊部署或手動補資料時，保留同日查詢作為相容 fallback。
        return row[0] if row else display_date
    finally:
        release_db_connection(conn)


def get_today_change_events(user_id=None, snapshot_date=None, limit=None):
    display_date = _premarket_display_date(snapshot_date or taiwan_today())
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        sql = """
          SELECT severity,category,title,detail,evidence,event_key
          FROM premarket_events
          WHERE briefing_date=%s AND user_id IS NOT DISTINCT FROM %s
          ORDER BY CASE severity WHEN 'S' THEN 4 WHEN 'A' THEN 3 WHEN 'B' THEN 2 ELSE 1 END DESC, id ASC
        """
        params = [display_date, user_id]
        if limit:
            sql += " LIMIT %s"; params.append(limit)
        cur.execute(sql, params)
        return [{"severity": r[0], "category": r[1], "title": r[2], "detail": r[3], "evidence": r[4], "event_key": r[5]} for r in cur.fetchall()]
    finally:
        release_db_connection(conn)


def merge_change_events(user_id=None, snapshot_date=None, limit=None):
    """合併全域市場事件與使用者事件，再依優先級排序。

    目前資料庫為了讓每位使用者都能取得同一批市場事件，個人列有時已包含
    全域事件；這裡仍明確合併並以 event_key 去重，兼容舊資料與未來改成只存
    個人事件的寫入方式。全域事件先放入，保留市場事件的原始內容。
    """
    global_events = get_today_change_events(None, snapshot_date)
    scoped_events = get_today_change_events(user_id, snapshot_date) if user_id else []
    merged, seen = [], set()
    for event in (global_events or []) + (scoped_events or []):
        key = _change_event_identity(event)
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(dict(event))
    merged = _sort_events(merged)
    return merged[:limit] if limit else merged


def build_today_attention_push(user_id):
    events = merge_change_events(user_id, limit=3)
    lines = ["🔥 今日值得注意"]
    if not events:
        return "😴 今日市場訊號偏少"
    for idx, event in enumerate(events, 1):
        lines.append(f"{['①','②','③'][idx-1]} {event['title']}")
    return "\n".join(lines)


def get_today_change_snapshot(snapshot_date=None):
    requested = snapshot_date or taiwan_today()
    display_date = _premarket_display_date(requested)
    source_date = _premarket_source_date(display_date)
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT snapshot_date, briefing_date, previous_trade_date,
                   blackhorse, radar, market, news, institutional
            FROM premarket_snapshots WHERE snapshot_date=%s
        """, (source_date,))
        row = cur.fetchone()
        # 舊資料可能只有 snapshot_date、沒有 briefing_date；週末仍應顯示
        # 最近一筆不超過今天的真實快照，而不是把 None 變成空字典。
        if not row and requested.weekday() >= 5:
            cur.execute("""
                SELECT snapshot_date, briefing_date, previous_trade_date,
                       blackhorse, radar, market, news, institutional
                FROM premarket_snapshots
                WHERE snapshot_date <= %s
                ORDER BY snapshot_date DESC
                LIMIT 1
            """, (requested,))
            row = cur.fetchone()
        if not row:
            return None
        return {"snapshot_date": row[0].isoformat(),
                "source_date": row[0].isoformat(),
                "briefing_date": row[1].isoformat() if row[1] else display_date.isoformat(),
                "previous_trade_date": row[2].isoformat() if row[2] else None,
                "blackhorse": _premarket_record_list(row[3]),
                "radar": _premarket_record_list(row[4]),
                "market": _premarket_json_value(row[5], "dict"),
                "news": _premarket_record_list(row[6]),
                "institutional": _premarket_record_map(row[7])}
    finally:
        release_db_connection(conn)


def get_today_signal_state(user_id=None, snapshot_date=None):
    """首頁用的真實資料狀態；不把尚未更新誤報成市場安靜。"""
    snapshot_date = _premarket_display_date(snapshot_date or taiwan_today())
    snapshot = get_today_change_snapshot(snapshot_date)
    events = merge_change_events(user_id, snapshot_date)
    if not snapshot:
        return {"kind": "not_updated", "title": "今天的盤前整理還沒出來",
                "detail": "還在整理，晚一點再回來看就可以。", "events": events}
    if not snapshot.get("previous_trade_date"):
        return {"kind": "baseline", "title": "已建立今日基準資料",
                "detail": "從下一個有效交易日開始顯示排名、分數與法人方向變化。", "events": events}
    if not events:
        return {"kind": "quiet", "title": "今日市場訊號偏少",
                "detail": "已完成前一交易日比較，目前沒有達到事件規則的變化。", "events": events}
    return {"kind": "events", "title": "今日有新的市場變化",
            "detail": f"已偵測 {len(events)} 個變化，首頁顯示優先級最高的 3 個。", "events": events}


def get_today_event_timeline(user_id=None, snapshot_date=None, snapshot=None):
    """把今日與前一有效交易日事件比對成回訪時間線，不產生不存在的事件。"""
    snapshot_date = _premarket_display_date(snapshot_date or taiwan_today())
    snapshot = (get_today_change_snapshot(snapshot_date)
                if snapshot is None else snapshot)
    if not snapshot or not snapshot.get("previous_trade_date"):
        return {"new": [], "ongoing": [], "resolved": [],
                "previous_date": None, "current": [], "previous": []}

    current = merge_change_events(user_id, snapshot_date)
    # 目前顯示日的事件來自 source_date；上一批事件的顯示日就是目前 source_date。
    previous_display_date = date.fromisoformat(snapshot["source_date"])
    previous = merge_change_events(user_id, previous_display_date)

    def key(event):
        return event.get("event_key") or f"{event.get('category','')}:{event.get('title','')}"

    old_keys = {key(event) for event in previous}
    current_keys = {key(event) for event in current}
    return {
        "new": [event for event in current if key(event) not in old_keys],
        "ongoing": [event for event in current if key(event) in old_keys],
        "resolved": [event for event in previous if key(event) not in current_keys],
        "previous_date": snapshot["previous_trade_date"],
        "current": current,
        "previous": previous,
    }


def build_today_change_web_data(user_id):
    """網頁顯示最近可用盤前日的完整快照與事件；LINE 只取前三項摘要。"""
    requested_date = taiwan_today()
    display_date = _premarket_display_date(requested_date)
    global_events = get_today_change_events(None, display_date)
    user_events = get_today_change_events(user_id, display_date)
    merged_events = merge_change_events(user_id, display_date)
    state = get_today_signal_state(user_id, display_date)
    current_snapshot = get_today_change_snapshot(display_date)
    return {"date": display_date.isoformat(),
            "requested_date": requested_date.isoformat(),
            "is_weekend": requested_date.weekday() >= 5,
            "levels": LEVEL_LABEL, "snapshot": current_snapshot,
            "events": merged_events,
            "global_events": global_events, "all_events": user_events,
            "state": state}


from web_app import (
    _retired_link_page, _stockbot_background_jobs_enabled, _web_login_handoff_hash,
    _web_session_cookie_kwargs, app, web_login_required,
)


from push_service import (
    DEFAULT_WEB_BASE_URL, _CANONICAL_BASE_URL, _push_line_with_retry, _web_push_endpoint_allowed,
    _web_push_forget, _web_push_line_too, _web_push_private_key, _web_push_subscriptions, line_bot_api,
    send_web_push,
)


import login_pages  # noqa: F401 載入時登記網址


handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET"))

from stock_quotes import (
    REALTIME_CACHE_SECONDS, STOCK_NAME_MAP, _TWSE_MIS_CACHE, _fetch_twse_mis_quotes,
    _fetch_yahoo_intraday_backup_quotes, _fetch_yahoo_spark_bulk, _load_stock_info_file_cache,
    _market_cache, _note_yahoo_refusal, _realtime_cache, _realtime_cache_lock, _realtime_cache_period,
    _skips_trading_day, _store_realtime_cache, _suffix_cache, _yahoo_reported_previous, get_industry_map,
    get_market_map, get_name_map, get_realtime_stock, get_realtime_stocks_bulk, industry_name,
    is_financial, normalize_code, short_company_name, stock_display_name,
)

from etf_info import (
    ETF_DISTRIBUTION_SHARED_MAX_AGE, ETF_DISTRIBUTION_SNAPSHOT_KEY, ETF_PRODUCT_RANKING_CACHE_SECONDS,
    ETF_PRODUCT_RANKING_PERIODS, ETF_PRODUCT_RANKING_SCHEMA_VERSION, ETF_PRODUCT_RANKING_SNAPSHOT_KEY,
    _compute_etf_watchlist_scores, _etf_distribution_cache, _etf_product_ranking_cache,
    _etf_watchlist_rank_rows, _load_etf_product_ranking_snapshot, _parse_history_date,
    fetch_twse_etf_catalog, fetch_twse_etf_distribution_history, get_etf_metadata,
)

import public_pages  # noqa: F401 載入時登記網址


import db_core
from db_core import (
    DB_DIAG_ENABLED, DB_POOL_MAX, _DB_CONN_CHECKOUT, _DB_DIAG_LOCAL, _TimedConnection,
    _discard_idle_db_connections, _ipv4_addr, _url, connection_pool, get_db_connection,
    release_db_connection,
)


from db_schema import init_db


init_db()


from user_accounts import (
    TAG_ICONS, WEB_SESSION_DAYS, WEB_UI_THEMES, _ALERT_LEVELS, _ALERT_LOCK, _LINE_LINK_FAILS,
    _WEB_SESSION_CACHE, _WEB_SESSION_CACHE_LOCK, _account_for_line, _activity_feature_label,
    _admin_format_time, _admin_system_data_status_report, _admin_user_rows, _alert_history,
    _alert_holdings, _alert_lines, _hash_legacy_web_sessions, _is_retired_link, _is_web_preload,
    _line_chat_id, _line_map_forget, _mark_alert, _revoke_web_token, _stock_name_for_digest,
    _theme_preferences_store, _web_csrf_user_signature, _web_preload_lock, add_watchlist_db,
    build_admin_churn_report, build_admin_dashboard_report, build_admin_user_list_report, create_web_token,
    csrf_hidden_input, current_web_csrf_token, current_web_user, get_anomaly_notify_users,
    get_anomaly_user_settings, get_notify_users, get_portfolio_cash, get_portfolio_target_weights,
    get_quiet_hours, get_user_watchlist, get_web_ui_theme, infer_line_feature, inject_csrf_inputs,
    is_admin, is_user_quiet_hours, list_users, normalize_tag, preserve_web_token, record_activity,
    record_activity_in_background, remove_watchlist_db, resolve_web_token, safe_html_text,
    save_portfolio_cash, save_portfolio_target_weights, save_web_ui_theme, set_push_flags, set_requested,
    set_watchlist_tag, valid_web_csrf,
)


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


# ── 帳號 ↔ LINE 對照 ──
import account_delete as _account_delete
import admin_console as _admin_console
import line_link as _line_link


# ── 主畫面 App 推播（Web Push）──
import web_push as _web_push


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


from admin_pages import (
    RETENTION_DAYS, _international_calendar_events, _leaderboard_admin_members,
    _leaderboard_periods_for_admin, build_usage_stats_report, get_db_stats,
)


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


# ============================================================
# 網頁版：登入權杖、持股、問卷設定
# ============================================================
import secrets
import hmac
import hashlib
from functools import wraps
from flask import make_response, redirect, send_from_directory, url_for
from flask import g as flask_g


from positions_store import PositionsDataUnavailable, get_positions, merge_positions


from position_ledger import (
    SELL_REASONS, _exright_cache_key, add_position, apply_exright_adjustment, delete_position,
    delete_position_exact_id, detect_exright_adjustments, get_exright_ignored, get_trade_filters,
    render_exright_cards, sell_position, sell_position_all, set_exright_ignored, summarize_trade_habits,
)


from position_records import (
    _filter_position_change_logs, _filter_voided_same_day_logs, _position_change_date,
    enrich_position_change_logs, get_position_change_logs, get_realized_trades, summarize_trades,
)


from pick_records import (
    LIGHT_STAGE_RESERVE_MB, RADAR_SCAN_POLICY_VERSION, RADAR_SCHEDULED_DEEP_SCAN_LIMIT, _DEFERRED_SNAPSHOT,
    _load_persisted_screener_snapshot, _queue_today_picks, _radar_rule_picks,
    _radar_snapshot_matches_policy, _ranked_picks, _record_closing_picks, _review_price_map,
    _score_validation, _screener_empty_result_has_scan_evidence,
    _sync_today_pick_factors_from_screener_snapshot, analyze_pick_factors, evaluate_picks, get_picks_since,
    save_industry_recent_performance, save_picks, save_turning_picks,
)


from home_quotes import (
    _build_daily_pretrade_exposure, _build_home_intraday_payload, _calculate_home_quote_payload,
    _fugle_market_quote, _home_market_suffix_map, _invalidate_home_intraday_payload_cache,
    _mis_quote_is_current_for_contribution, _sticky_home_quotes, _today_realized_by_code,
)


from position_history import (
    _position_change_journal_status, archive_monthly_reviews_if_due, render_monthly_review,
    render_position_change_history, render_position_change_journal,
)


from leaderboard_data import (
    BOT_INITIAL_CAPITAL, BOT_STOP_LOSS_PCT, LEADERBOARD_MIN_SNAPSHOTS, PORTFOLIO_ONE_MONTH_DAYS,
    _build_current_month_board, _curve_volatility_and_stability, _leaderboard_cache,
    _leaderboard_cache_lock, _leaderboard_data_date, _load_persisted_leaderboard_page,
    _maybe_refresh_leaderboard_background, _portfolio_chain_rows, _portfolio_official_closes,
    _portfolio_performance_actions, _portfolio_raw_rows, _rank_status_from_previous, _rebase_period_curve,
    build_leaderboard, clear_leaderboard_cache, compute_twr, get_all_position_user_ids,
    get_all_watchlist_user_ids, get_fast_rank_summary, get_leaderboard_member,
    get_missing_portfolio_snapshot_user_ids, get_my_rank_summary, get_portfolio_snapshots,
    get_rank_status_map, get_realized_by_date, join_leaderboard, leaderboard_season_info,
    leaderboard_verified_long_return, leave_leaderboard, max_drawdown, portfolio_return_curve,
    save_leaderboard_rank_snapshots, save_portfolio_snapshot, taiex_series,
)


from institutional_flows import (
    _HotRankDayStore, _INST_STORE, _fetch_t86_for_date, _get_turning_web_snapshot, _institutional_gap_note,
    _leaderboard_date, _official_turnover_billion, _otc_institutional_rows, _queue_otc_fill,
    _queue_t86_revision, _refresh_chips_if_behind, _refresh_in_thread, _start_chips_background_refresh,
    _start_turning_background_refresh, _t86_cache, _t86_refresh_due, build_chips_payload,
    build_turning_observation, check_data_integrity, describe_investor_breakdown, fetch_institutional_data,
    get_consecutive_days, get_consecutive_days_batch, get_cumulative_net_buy,
    get_cumulative_net_buy_for_codes, get_history_days_count, get_investor_breakdown, save_t86_history,
)


RADAR_DEEP_SCAN_LIMIT = 240
RADAR_PRICE_BATCH_SIZE = 4
RADAR_LIGHT_SCAN_RESERVE_MB = 40  # bounded single-process scans; rechecked between small batches
# Short-term carries a resumable, serialized stock queue and quote history. Keep
# substantially more headroom than the lightweight Radar cache refresh so its
# deep-history batches cannot push the 512 MiB web instance into an OOM restart.
SHORT_TERM_SCAN_ENABLED = False


from industry_data import (
    TPEX_BASE, TWSE_BASE, _get_json, _industry_group, _pick, _session, fetch_and_save_industry,
    fetch_json_bulk, get_industry_momentum, save_industry_momentum,
)


from shared_snapshots import (
    _SHARED_SNAPSHOT_MAX_AGE, _SHARED_SNAPSHOT_MEMORY_CACHE, _SHARED_SNAPSHOT_MEMORY_LOCK,
    _delete_shared_data_snapshot, _load_shared_data_snapshot, _load_shared_data_snapshots_bulk,
    _save_shared_data_snapshot,
)


from monthly_revenue import (
    _fetch_mops_revenue_fallback, _normalize_revenue_period, _revenue_cache, fetch_monthly_revenue,
    save_revenue_history,
)


from stock_valuation import _valuation_cache, fetch_valuation, score_from_valuation


from stock_scores import (
    _breakout_label, _build_factor_details, _turning_reason_details, build_position_desc,
    calc_turnover_billion, fmt_resistance, fmt_support, golden_cross_state, macd_cross_state,
    score_from_cum_revenue_growth, score_stock_by_category, stock_category,
)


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


def build_holdings_text(uid, limit=4800):
    """
    把持股整理成純文字，供使用者複製後貼給其他 AI 檢視。

    為什麼是純文字而不是 Flex 卡片：卡片是圖形介面，複製不了內容。
    這個功能的用途就是「拿出去給別人／別的工具讀」，格式必須可複製。

    欄位用空白分隔而不是 CSV 的逗號——股價本來就有千分位逗號，
    兩者混在一起 AI 反而容易切錯欄。

    刻意不放黑馬／雷達分數與套牢籌碼比例：
    那是本專案自己的評分邏輯與估算值，外部 AI 無從判斷怎麼解讀，
    放進去只會被當成客觀指標，反而誤導。
    """
    positions = merge_positions(get_positions(uid))
    if not positions:
        return "目前沒有持股資料。到網頁的持股頁新增之後再試一次。"

    codes = [p["code"] for p in positions]
    prices = get_realtime_stocks_bulk(codes, workers=12, rng="3mo") or {}
    inst = fetch_institutional_data() or {}
    rev = fetch_monthly_revenue() or {}
    val = fetch_valuation() or {}
    ind_map = get_industry_map() or {}
    cum_map = {}
    try:
        cum_map = {c: (cl, bd) for c, _n, cl, bd
                   in (get_cumulative_net_buy(days=10, top_n=len(codes) * 3,
                                              codes=codes) or [])}
    except Exception as exc:
        print(f"⚠️ 持股匯出取法人資料失敗: {exc}")

    # 最近一次操作：從操作日誌取每檔最新一筆
    last_action = {}
    try:
        for log in (get_position_change_logs(uid, limit=2000) or []):
            code = str(log.get("code") or "").strip()
            d = log.get("trade_date")
            if not code or not d:
                continue
            cur = last_action.get(code)
            if cur is None or d > cur[0]:
                label, _cls = _position_change_journal_status(log)
                last_action[code] = (d, label, int(log.get("shares_delta") or 0))
    except Exception as exc:
        print(f"⚠️ 持股匯出取操作日誌失敗: {exc}")

    total_value = 0.0
    total_cost = 0.0
    enriched = []
    for p in positions:
        code = p["code"]
        q = prices.get(code) or {}
        px = q.get("close")
        sh = int(p["shares"])
        cost = float(p["cost"])
        value = (px * sh) if px else None
        if value:
            total_value += value
        total_cost += cost * sh
        enriched.append((p, q, px, sh, cost, value))

    total_pl = total_value - total_cost if total_value else None
    lines = [f"台股持股　{taiwan_today().strftime('%Y/%m/%d')}"]
    if total_value:
        pct = (total_pl / total_cost * 100) if total_cost else 0
        lines.append(f"總市值 {total_value:,.0f}　成本 {total_cost:,.0f}　"
                     f"未實現 {total_pl:+,.0f}（{pct:+.2f}%）　{len(positions)} 檔")
    lines.append("")

    enriched.sort(key=lambda x: -(x[5] or 0))
    for p, q, px, sh, cost, value in enriched:
        code = p["code"]
        name = stock_display_name(code, inst)
        # get_industry_map 回的是產業「代碼」（例如 27、28），要轉成中文。
        # 專案其他地方都是這樣做的（長度 ≤3 才轉，否則已經是名稱），
        # 這裡先前直接印代碼，輸出就變成「光聖｜27」。
        raw_ind = ind_map.get(code)
        industry = (industry_name(raw_ind) if raw_ind and len(str(raw_ind)) <= 3
                    else (str(raw_ind) if raw_ind else "產業未分類"))
        lines.append(f"{code} {name}｜{industry}")
        if px:
            pl = (px - cost) * sh
            pl_pct = (px / cost - 1) * 100 if cost else 0
            weight = (value / total_value * 100) if total_value else 0
            lines.append(f"  {sh:,}股 成本{cost:,.2f} 現價{px:,.2f}")
            lines.append(f"  損益 {pl:+,.0f}（{pl_pct:+.1f}%）"
                         f" 權重 {weight:.1f}%"
                         + (f" 持有 {(taiwan_today() - p['bought_on']).days}天"
                            if p.get("bought_on") else ""))
        else:
            lines.append(f"  {sh:,}股 成本{cost:,.2f} 現價查無資料")

        # 基本面與籌碼：缺值就整段不寫，不要填 0 或「無」造成誤讀
        facts = []
        pe = (val.get(code) or {}).get("pe")
        if pe:
            facts.append(f"PE {pe:.1f}")
        yoy = (rev.get(code) or {}).get("yoy_pct")
        if yoy is not None:
            facts.append(f"營收年增 {yoy:+.1f}%")
        cl, _bd = cum_map.get(code, (None, None))
        if cl is not None:
            facts.append(f"法人十日 {int(cl):+,}張")
        if facts:
            lines.append("  " + " ".join(facts))

        pos60 = q.get("pos_vs_60d_high")
        if pos60 is not None:
            lines.append(f"  距60日高 {pos60:+.1f}%")

        # 除權提醒：股價已因配股下跌、但股數還沒更新時，損益會顯示成大幅虧損。
        # 不標的話，貼給其他 AI 分析會被當成真的虧了六成
        # （實例：緯穎成本 6,178、現價 2,340，比值 2.64，是 1 股配股後的結果）。
        if px and cost and cost / px >= 1.4:
            lines.append("  ⚠ 成本約為現價的 %.1f 倍，可能是除權配股後股數尚未更新，"
                         "此處損益不代表實際虧損" % (cost / px))

        act = last_action.get(code)
        if act:
            d, label, delta = act
            lines.append(f"  最近 {d.strftime('%m/%d')} {label} {abs(delta):,}股")
        lines.append("")

    lines.append("以上為個人輸入之持股整理，不構成投資建議。")
    out = "\n".join(lines).rstrip()

    # LINE 單則訊息上限 5000 字。超過會被整則拒收（不是截斷），
    # 所以這裡自己截，並明確告訴使用者少了幾檔——
    # 悄悄少掉幾檔比講出來危險，貼給別人分析時會漏掉部位。網頁複製沒有這個上限 (limit=None)。
    if limit and len(out) > limit:
        keep, used = [], 0
        for block in out.split("\n\n"):
            if used + len(block) > limit - 200:
                break
            keep.append(block)
            used += len(block) + 2
        shown = max(0, len(keep) - 1)
        out = ("\n\n".join(keep)
               + f"\n\n（訊息長度上限，僅列出前 {shown} 檔，共 {len(positions)} 檔。"
                 f"完整清單請到網頁的持股頁查看。）")
    return out


from line_links import (
    _LINE_CHAT, _line_alert, _line_card, _line_full_web_url, _line_page_url, _uses_app_push_only,
    public_web_base_url,
)


def _line_feature_web_url(user_id, feature, base_url=None, code=None):
    routes={
        "positions":("/web/stocks",{}),
        "positions_export":("/web/positions",{}),
        "quote":("/web/stock",{"code":normalize_code(code or "")}),
        "etf":("/web/stock-analysis",{"code":normalize_code(code or "")}),
        "news":("/web/stocks",{}),
        "premarket":("/web/premarket",{}),
        "debrief":("/web/portfolio",{}),
        "chips":("/web/workbench",{"tab":"籌碼"}),
        "swing":("/web/workbench",{"tab":"波段"}),
        "radar":("/web/workbench",{"tab":"雷達"}),
        "home":("/web/portfolio",{}),
        "leaderboard":("/web/leaderboard",{}),
    }
    target,params=routes.get(str(feature or ""),("/web/portfolio",{}))
    params={k:v for k,v in params.items() if v not in (None,"")}
    return _line_full_web_url(user_id,base_url,target,params)


from review_pages import _calendar_events_between, _line_dividend_text, _line_try, _my_calendar_events


def _line_quote_day(quote):
    """報價是哪一天的 (YYYYMMDD)；沒有日期或日期在未來都回空字串，不猜。"""
    day = re.sub(r"\D", "", str((quote or {}).get("close_date") or ""))[:8]
    return day if len(day) == 8 and day <= taiwan_today().strftime("%Y%m%d") else ""


def _line_short_day(day):
    """20261225 或 2026-12-25 → 12/25；看不懂就空白。"""
    digits = re.sub(r"\D", "", str(day or ""))[:8]
    return f"{int(digits[4:6])}/{int(digits[6:])}" if len(digits) == 8 else ""


def _line_day_label(day):
    """卡片右上角的日期：盤中寫時間，其他時候寫哪一天收盤，不把舊價說成今天。"""
    label = _line_short_day(day)
    if not label:
        return ""
    if day == taiwan_today().strftime("%Y%m%d") and _is_taiwan_intraday_window():
        return f"{label} {taiwan_now().strftime('%H:%M')}"
    return label + " 收盤"


def _line_moves(codes, prices):
    """每檔的 (代號, 現價, 漲跌%)，和整批最新是哪一天；不是那一天的報價不寫漲跌。"""
    days = {code: _line_quote_day(prices.get(code)) for code in codes}
    newest = max(days.values(), default="")
    rows = []
    for code in codes:
        quote = prices.get(code) or {}
        try:
            now, pct = float(quote.get("close") or quote.get("price") or 0) or None, quote.get("pct")
            pct = float(pct) if pct is not None and newest and days[code] == newest else None
        except (TypeError, ValueError):
            now, pct = None, None
        rows.append((code, now, pct))
    return rows, newest


def _line_previous(now, pct):
    """用現價和漲跌幅反推昨收。"""
    return None if now is None or pct is None or pct <= -100 else now / (1 + pct / 100)


def _line_stock_name(code, quote=None):
    return short_company_name(stock_display_name(code, None, (quote or {}).get("name")))


def _line_market_history():
    """加權指數近一年收盤，算「大盤同期」用；收盤後 Yahoo 還沒補上今天時，用官方收盤補。"""
    import market_pulse
    history = list(market_pulse._cached("line_taiex_year", 1800, lambda: _fetch_taiex_history("1y") or None) or [])
    today = _line_try("大盤", fetch_taiex_summary) or {}
    day, close = _parse_history_date(_iso_day(today.get("date"))), _line_number(today.get("close"))
    if history and day and close and day > history[-1][0]:
        history.append((day, close))
    return history


def _iso_day(value):
    digits = re.sub(r"\D", "", str(value or ""))[:8]
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}" if len(digits) == 8 else ""


def _line_number(value):
    try:
        return float(str(value).replace(",", "").replace("+", "").replace("%", ""))
    except (TypeError, ValueError):
        return None


def _line_trend(stock, now, day):
    """近一週、一個月、三個月、一年的漲跌，和同一段日子的大盤；日線不夠長的那格不放。"""
    today = _parse_history_date(_iso_day(day))
    rows = [row for row in _history_from_quote(stock) if today and row[0] < today]
    if not rows or not now:
        return []
    market, out = _line_market_history(), []
    for label, back in (("1 週", 5), ("1 個月", 20), ("3 個月", 60), ("1 年", 238)):
        if len(rows) >= back:
            start, close = rows[-back]
            same = _market_return_for_window(market, start, today) if market and market[-1][0] >= today else None
            out.append((label, (now / close - 1) * 100, same))
    return out


def _line_price_levels(code):
    """支撐和壓力，和今日頁、個股頁是同一組數字；算不出來就不畫。"""
    import home_watch

    def work():
        stock = _daily_bars().get(code) or {}
        rows = zip(*(stock.get(field) or [] for field in ("close_dates", "closes", "highs", "lows")))
        return home_watch.levels([row for row in rows if all(row[1:])])
    return _line_try(f"支撐壓力 {code}", work) or {}


def _line_many_levels(codes):
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(codes, pool.map(_line_price_levels, codes)))


def _line_streak(rows, column):
    import home_watch
    return home_watch.streak([row[column] for row in rows or []])


def _line_flow_note(rows):
    """一檔最值得講的法人動向：外資或投信連續比較多天的那個；只有一天不算。"""
    runs = [(who, _line_streak(rows, column)) for who, column in (("外資", 1), ("投信", 2))]
    who, run = max(runs, key=lambda item: abs(item[1]))
    return f"{who}連{'買' if run > 0 else '賣'} {abs(run)} 天" if abs(run) >= 2 else ""


def _line_quote_cells(stock, now, pct):
    try:
        volume = float(stock.get("volume") or 0) / 1000
    except (TypeError, ValueError):
        volume = 0
    return {"open": (stock.get("opens") or [None])[-1], "high": stock.get("high"), "low": stock.get("low"), "prev": _line_previous(now, pct),
            "volume": volume, "ratio": stock.get("vol_ratio"), "ma20": stock.get("ma20"), "ma60": stock.get("ma60")}


def _line_holding(user_id, code, now):
    """我有沒有這一檔：股數、成本、扣掉費用後的賺賠，和持股頁同一種算法。"""
    held = next((row for row in merge_positions([p for p in get_positions(user_id) if str(p.get("code")) == code])), None) if user_id else None
    if not held or not now:
        return None
    profit, percent, _fee = net_profit(code, held["shares"], held["cost"], now, held.get("lots"), *_positions_fee_settings(user_id))
    return None if profit is None else {"shares": held["shares"], "cost": held["cost"], "profit": profit, "profit_pct": percent}


def _line_basics(code, stock):
    """基本面九格：月營收、EPS、估值、股利、三率；沒資料的格子不留。"""
    import wb_value
    out, ink = [], line_cards.INK
    move, tone = line_cards.move, line_cards.tone
    revenue = _line_try("月營收", lambda: wb_value._revenue(_revenue_history_rows([code]).get(code)))
    if revenue:
        month, run = revenue["months"][-1], revenue["streak"]
        out.append((f"{month['label']}營收", _line_billion(month["now"]), ink,
                    f"連 {run} 個月{'增' if revenue['growing'] else '減'}" if run >= 2 else ""))
        if month["yoy"] is not None:
            out.append(("比去年同月", move(month["yoy"], 1), tone(month["yoy"])))
    profit = _line_try("季報", lambda: wb_value._profit(_financial_store().quarters(code)))
    if profit and profit["eps4"] is not None:
        out.append(("近四季 EPS", f"{profit['eps4']:.2f} 元"))

    def value():
        day = (_load_shared_data_snapshot("valuation") or {}).get("data_date")
        return wb_value.to_latest((fetch_valuation() or {}).get(code) or {}, [bar[:2] for bar in _bar_rows(stock)], date.fromisoformat(str(day)[:10]) if day else None)
    pe, _pb, dividend = _line_try("估值", value) or (None, None, None)
    out += [("本益比", f"{pe:.1f} 倍" if pe else ""), ("殖利率", f"{dividend:.2f}%" if dividend else "")]
    ex = _line_next_dividend(code)
    if ex:
        out.append((f"下次{ex['label']}", ex["day"], ink, ex["text"]))
    if profit:
        last, before = profit["last"], profit["rows"][-2] if len(profit["rows"]) > 1 else {}
        for label, key in (("毛利率", "gross"), ("營益率", "op"), ("淨利率", "net")):
            if last.get(key) is not None:
                out.append((label, f"{last[key]:.1f}%", ink, move(last[key] - before[key], 1, "") if before.get(key) is not None else ""))
    return out


def _line_billion(value):
    """幾億；小公司留小數。"""
    return f"{value:,.0f} 億" if abs(value) >= 100 else f"{value:,.1f} 億" if abs(value) >= 1 else f"{value:,.2f} 億"


def _line_next_dividend(code):
    import exdividend
    today = taiwan_today().isoformat()
    item = next(iter(sorted((row for row in _line_try("除權息", lambda: _exdiv_schedule(saved_first=True), []) if row["code"] == code and row["ex_date"] >= today),
                            key=lambda row: row["ex_date"])), None)
    return item and {"label": exdividend.label(item), "day": _line_short_day(item["ex_date"]), "text": _line_dividend_text(item)}


def _line_big_holders(code):
    """籌碼三格：千張大戶、融資、券資比。"""
    out, ink = [], line_cards.INK
    store = _line_try("籌碼", _chip_store)
    if not store:
        return out
    weeks = _line_try("千張大戶", lambda: store.tdcc_series(code)) or []
    if weeks:
        share = weeks[-1][1][0]
        out.append(("千張大戶", f"{share:.1f}%", ink, "比上週 " + line_cards.move(share - weeks[-2][1][0]) if len(weeks) > 1 else ""))
    margin = _line_try("融資券", lambda: store.series("margin", code)) or []
    if margin:
        loan, change, short, _short_change = margin[-1][1]
        out.append(("融資", f"{loan:,} 張", ink, f"{change:+,}" if change else ""))
        if loan:
            out.append(("券資比", f"{short / loan * 100:.2f}%"))
    return out


def _line_etf_payouts(meta, now):
    """ETF 的配息：多久配一次、近一年配息率；紀錄不滿一年就不算配息率。"""
    records = _etf_recent_distribution_records(meta, limit=40)
    start = (taiwan_today() - timedelta(days=365)).isoformat()
    year = [row for row in records if row["ex_date"] > start]
    facts = []
    if meta.get("distribution_policy") == "non_distributing":
        return [("配息", "不配息")], []
    if records and records[-1]["ex_date"] <= start and year:
        often = {12: "每月", 4: "每季", 2: "每半年", 1: "每年"}.get(len(year))
        facts = [("配息", often)] if often else []
        if now:
            facts.append(("近一年配息率", f"{sum(row['amount'] for row in year) / now * 100:.2f}%"))
    return facts, [(row["ex_date"].replace("-", "/"), f"{row['amount']:g} 元") for row in records[:2]]


def _line_portfolio_quotes(user_id, positions):
    """持股報價：先用存好的和富果，盤中只補缺的，收盤後才補最近一天收盤。"""
    codes = list(dict.fromkeys(str(x.get("code") or "").strip() for x in positions if x.get("code")))
    if not codes:
        return {}
    # Use the recent per-user quote snapshot first. During market hours only,
    # refresh from the official MIS batch endpoint; do not make LINE wait for
    # a per-symbol Yahoo history fan-out after a cold start.
    prices = _load_line_holdings_quote_snapshot(user_id, codes)
    fugle_quotes = _line_fugle_holdings_quotes(user_id, codes)
    missing_live = [code for code in codes if code not in fugle_quotes]
    if missing_live and _is_taiwan_intraday_window():
        try:
            fresh = _fetch_twse_mis_quotes(
                missing_live, market_suffix=_home_market_suffix_map(missing_live),
                force_refresh=True, cache_result=False, quick_mode=True)
            prices.update(fresh or {})
        except Exception as quote_exc:
            print("⚠️ LINE 官方盤中行情刷新失敗：%s" % type(quote_exc).__name__, flush=True)
    # A fallback cannot overwrite a fresh, owner-scoped Fugle observation.
    prices.update(fugle_quotes)
    if _is_taiwan_intraday_window():
        return prices

    def _has_close(quote):
        try:
            return isinstance(quote, dict) and float(quote.get("close") or quote.get("price") or 0) > 0
        except (TypeError, ValueError):
            return False

    # 休市或開盤前沒有官方盤中報價時，補抓最近日 K 收盤；週末快取週期
    # 已固定指向上週五的 postclose key，因此不會把週五資料標成今日行情。
    try:
        # 只抓一天沒有前一天可以比，漲跌會變成 0.00%。
        fallback = get_realtime_stocks_bulk(
            codes, workers=3, rng="5d", skip_mis=True, request_timeout=5) or {}
    except Exception as quote_exc:
        print("⚠️ LINE 最近收盤回退失敗：%s" % type(quote_exc).__name__, flush=True)
        return prices
    for code, quote in fallback.items():
        if _has_close(quote):
            existing = prices.get(code) or {}
            old_day, new_day = _line_quote_day(existing), _line_quote_day(quote)
            if (not _has_close(existing) or not old_day or new_day > old_day or
                    (new_day == old_day and not existing.get("close_is_final"))):
                prices[code] = quote
    return prices


def _line_position_notes(user_id, positions):
    """持股要留意的幾個字：[(股名, 離支撐 3.2%)]；和今日頁「要注意」同一份，再加一週內的除權息。"""
    import exdividend
    today = taiwan_today()
    notes = [(short_company_name(item["name"]), item["text"].split("，")[0]) for item in (_line_try("要注意", lambda: _home_watch_payload(user_id, positions)) or {}).get("notes") or []]
    coming = exdividend.upcoming_for_positions(_line_try("除權息", lambda: _exdiv_schedule(saved_first=True), []), {str(p["code"]): p["shares"] for p in positions}, today, 7)
    dividends = [(short_company_name(item["name"]), f"{_line_short_day(item['ex_date'])} {exdividend.label(item)} {_line_dividend_text(item)}".strip()) for item in coming]
    return (notes[:2] if dividends else notes) + dividends + (notes[2:] if dividends else [])


def _line_market_pct(day):
    """大盤同一天的漲跌%；大盤還停在別天就不比。"""
    taiex = _line_try("大盤", fetch_taiex_summary) or {}
    if not day or re.sub(r"\D", "", str(taiex.get("date") or ""))[:8] != day:
        return None
    pct = _line_number(taiex.get("pct"))
    return None if pct is None else abs(pct) * (-1 if taiex.get("sign") == "-" else 1)


def build_line_holdings_message(user_id, base_url=None):
    """LINE 持股：總市值、今天賺賠、每一檔；算法和持股頁一樣（賺賠扣掉手續費和稅）。"""
    url = _line_feature_web_url(user_id, "positions_export", base_url)
    positions = merge_positions(get_positions(user_id))
    if not positions:
        return _line_card("還沒有持股", line_cards.message("我的持股", "還沒有持股", ["到網頁加進來"], [url and line_cards.link("到網頁加", url)]))
    prices = _line_portfolio_quotes(user_id, positions)
    moves, day = _line_moves([str(position["code"]) for position in positions], prices)
    fees = _positions_fee_settings(user_id)
    rows, value, cost, today, profit = [], 0.0, 0.0, 0.0, 0.0
    for position, (code, now, pct) in zip(positions, moves):
        paid, before = position["cost"] * position["shares"], _line_previous(now, pct)
        gain, gain_pct = None, None
        if now:
            gain, gain_pct, fee = net_profit(code, position["shares"], position["cost"], now, position.get("lots"), *fees)
            value, cost, profit = value + now * position["shares"], cost + paid, profit + now * position["shares"] - paid - fee
            today += (now - before) * position["shares"] if before else 0
        rows.append({"name": _line_stock_name(code, prices.get(code)), "code": code, "pct": pct, "shares": position["shares"], "cost": position["cost"],
                     "now": now, "profit": gain, "profit_pct": gain_pct, "worth": (now or 0) * position["shares"]})
    rows.sort(key=lambda row: row["worth"], reverse=True)
    # 少一檔報價，加總就會少算，寧可不寫。
    whole, moved = all(row["now"] for row in rows), all(row["pct"] is not None for row in rows)
    day_pct = today / (value - today) * 100 if whole and moved and value > today else None
    market = _line_market_pct(day)
    gap = None if day_pct is None or market is None else day_pct - market
    summary = {"value": value if whole else None, "day_profit": today if whole and moved else None, "day_pct": day_pct,
               "profit": profit if whole else None, "profit_pct": profit / cost * 100 if whole and cost else None,
               "cash": get_portfolio_cash(user_id) or None, "market_pct": market, "day_word": "今天" if day == taiwan_today().strftime("%Y%m%d") else _line_short_day(day),
               "up": sum((row["pct"] or 0) > 0 for row in rows), "down": sum((row["pct"] or 0) < 0 for row in rows),
               "notes": _line_try("要留意", lambda: _line_position_notes(user_id, positions), [])}
    # 通知列不寫金額，免得旁邊的人看到。
    return _line_card(f"我的持股　{summary['up']} 漲 {summary['down']} 跌", line_cards.holdings(
        summary, rows, len(rows), url, _line_day_label(day), lead="" if gap is None or abs(gap) < .005 else f"{'贏' if gap > 0 else '輸'}大盤 {abs(gap):.2f}%"))


def _line_public_portfolio(owner, url=None):
    """公開持股：占比最大的幾檔、現金、最近一天的操作；沒有股數、成本和金額。"""
    positions = merge_positions(get_positions(owner))
    prices = _line_portfolio_quotes(owner, positions) if positions else {}
    moves, day = _line_moves([str(position["code"]) for position in positions], prices)
    cash = get_portfolio_cash(owner)
    worth = {code: now * float(position.get("shares") or 0) if now else None for (code, now, _), position in zip(moves, positions)}
    held = sum(value or 0 for value in worth.values())
    total = (cash or 0) + held
    # 少一檔報價或沒填現金，占比就會算錯，整張都不寫占比。
    known = cash is not None and total > 0 and all(value is not None for value in worth.values())
    rows = [(_line_stock_name(code, prices.get(code)), code, worth[code] / total * 100 if known else None, pct) for code, _, pct in moves]
    rows.sort(key=lambda row: row[2] or 0, reverse=True)
    before = sum(worth[code] / (1 + pct / 100) for code, _, pct in moves if pct is not None and worth[code]) if known and all(row[2] is not None for row in moves) else 0
    return _line_card("秉軒的持股　" + "　".join(f"{row[0]} {line_cards.move(row[3])}" for row in rows[:3]), line_cards.shared_portfolio(
        "秉軒", rows, cash / total * 100 if known else None, _line_latest_operations(owner, worth if known else {}, total), url, _line_day_label(day),
        lead=f"股票 {line_cards.move((held / before - 1) * 100)}" if before else ""))


def _line_latest_operations(user_id, worth=None, total=0):
    """最近一個有操作的交易日：[(12/25 加碼, 智邦 9% 到 14%)]；同一檔多筆合起來算，占比用現在的價格回推。"""
    dated = []
    for item in _filter_voided_same_day_logs(get_position_change_logs(user_id, limit=100) or []):
        day, delta = _position_change_date(item.get("trade_date")), int(float(item.get("shares_delta") or 0))
        if day and delta and item.get("action") in ("add", "reduce"):
            dated.append((day, delta, item))
    if not dated:
        return []
    latest, merged = max(row[0] for row in dated), {}
    for _, delta, item in sorted((row for row in dated if row[0] == latest), key=lambda row: int(row[2].get("id") or 0)):
        whole = merged.setdefault(str(item.get("code")), {"delta": 0, "shares_before": item.get("shares_before")})
        whole.update(delta=whole["delta"] + delta, shares_after=item.get("shares_after"))
    out = []
    for code, whole in merged.items():
        if not whole["delta"]:
            continue
        label, _ = _position_change_journal_status({**whole, "action": "add" if whole["delta"] > 0 else "reduce"})
        text, after, before = _line_stock_name(code), int(whole["shares_after"] or 0), int(whole["shares_before"] or 0)
        if (worth or {}).get(code) and total and after:
            now = worth[code] / total * 100
            text += f" {now * before / after:.0f}% 到 {now:.0f}%" if before else f" {now:.0f}%"
        out.append((f"{latest.month}/{latest.day} {({'刪除': '賣光', '新增': '新買'}).get(label, label)}", text))
    return out


def _line_market_flows(day):
    """三大法人買賣超 [(外資, 億, 連買 3 天)]；day 那天還沒公布就回空的。"""
    import home_watch
    totals = []
    current = date.fromisoformat(_iso_day(day))
    for back in range(12):
        when = current - timedelta(days=back)
        if not is_twse_trading_day(when):
            continue
        # 每天只跟證交所要一次，抓過的存起來；最多往回看六個交易日。
        found = _institutional_total_on(when)
        if not found:
            break
        totals.append(found)
        if len(totals) == 6:
            break
    if not totals:
        return []
    out = []
    for label in ("外資", "投信", "自營商"):
        # 「外資自營商」算外資；自營商分自行買賣和避險兩列，合起來講。
        values = [sum(value for name, value in total.items() if name.startswith(label)) / 1e8 for total in reversed(totals)]
        run = home_watch.streak(values)
        many = "以上" if abs(run) == len(values) else ""  # 往回只看到這裡，可能更久
        out.append((label, values[-1], f"連{'買' if run > 0 else '賣'} {abs(run)} 天{many}" if abs(run) >= 2 else ""))
    return out


def _institutional_total_on(day):
    """某一天三大法人的買賣金額 {單位: 元}；證交所還沒公布就回 None，不拿別天的代替。"""
    key = f"institutional_total:{day.isoformat()}"
    saved = (_load_shared_data_snapshot(key, 40 * 86400) or {}).get("payload")
    if saved:
        return saved
    found = fetch_institutional_total(day)
    if not found or found.get("date") != day.strftime("%Y%m%d"):
        return None
    _save_shared_data_snapshot(key, found["breakdown"], data_date=day)
    return found["breakdown"]


def _line_us_stocks():
    """盤前卡的三檔美股；和盤前頁同一個來源，十分鐘內共用。"""
    import market_pulse
    wanted = (("台積電 ADR", "TSM"), ("輝達", "NVDA"), ("美光", "MU"))
    quotes = market_pulse._cached("line_us_stocks", 600, lambda: fetch_quotes_bulk([symbol for _, symbol in wanted]) or None) or {}
    return [(name, f"{quotes[symbol][0]:,.2f}", quotes[symbol][1]) for name, symbol in wanted if quotes.get(symbol)]


def _line_today_events(user_id):
    """今天留意：我的持股要注意的、今天公布的美國數據；一件一行、幾個字。"""
    positions = merge_positions(get_positions(user_id))
    lines = [f"{name}　{what}" for name, what in (_line_position_notes(user_id, positions) if positions else [])[:3]]
    today = taiwan_today()
    return lines + [f"{event['time']}　{event['title']}".strip("　") for event in _calendar_events_between(today, today)][:2]


def build_line_swing_message(user_id, base_url=None):
    """LINE 波段：準備買賣的和手上的；和波段頁預設的 3 檔同一份。"""
    import swing_list
    state = _SwingStore().load(swing_list.STATE_KEY) or {}
    book = (state.get("books") or {}).get(str(swing_list.SIZES[0])) or {}
    held, price = book.get("holdings") or {}, line_cards.price
    buying, selling, keeping, gains = [], [], [], []
    for pick in book.get("buy") or []:
        buying.append((short_company_name(pick["name"]), pick["code"], f"停損 {price(swing_list._fresh_levels(pick)['exit'])}", line_cards.INK, "", price(pick["close"])))
    for code, stock in held.items():
        gain, at = swing_list._gain(stock) * 100, swing_list.levels(stock)
        gains.append(gain)
        row = (short_company_name(stock["name"]), code, line_cards.move(gain), line_cards.tone(gain), f"成本 {price(at['cost'])}　跌破 {price(at['exit'])} 賣", price(stock["close"]))
        (selling if code in (book.get("sell") or {}) else keeping).append(row)
    day = re.sub(r"\D", "", str((book.get("curve") or [[""]])[-1][0]))[:8]
    coming = ""
    if len(day) == 8:
        following = date.fromisoformat(_iso_day(day)) + timedelta(days=1)
        while not is_twse_trading_day(following):
            following += timedelta(days=1)
        coming = f"{following.month}/{following.day}"
    empty = "名單還在整理" if not book else "大盤偏弱，先不買" if not book.get("market_ok") else "手上沒有股票"
    names = [row[0] for row in buying + selling + keeping]
    return _line_card("波段：" + ("、".join(names[:3]) or empty), line_cards.picks(
        "波段名單", [("準備買", coming, buying), ("準備賣", coming, selling), ("手上的", "買進後", keeping)], url=_line_feature_web_url(user_id, "swing", base_url),
        label="看完整波段", when=f"{_line_short_day(day)} 收盤" if day else "", empty=empty, lead=f"平均 {line_cards.move(sum(gains) / len(gains), 1)}" if gains else ""))


def build_line_industry_message(user_id, text, base_url=None):
    """產業地圖、產業轉強／轉弱、概念股、#題材：一張卡，按鈕進產業地圖。"""
    import industry_map_ui
    catalogue, days, _, _, _ = _industry_map_store.snapshot()
    return _line_card(*industry_map_ui.line_card(catalogue, days, text, lambda path: _line_page_url(user_id, path, base_url), short_company_name))


def _leaderboard_result(user_id, kind):
    """這一期我的名次和報酬、第一名、大盤；沒有我的成績就回 None。"""
    boards, (series, market) = build_leaderboard(top_n=100, days=365)
    if kind == "month":
        rows, mine, same = _build_current_month_board(boards, series, market)[0], "month_ret", "month_mkt_ret"
    else:
        rows, mine, same = boards.get("season") or [], "season_ret", "season_mkt_ret"
    place = next((number for number, row in enumerate(rows, 1) if str(row.get("user_id")) == str(user_id) and row.get(mine) is not None), None)
    if not place:
        return None
    row, move, tone = rows[place - 1], line_cards.move, line_cards.tone
    return place, [(label, move(value), tone(value)) for label, value in (("你的報酬", row[mine]), ("第 1 名", rows[0].get(mine)), ("大盤", row.get(same))) if value is not None]


# 選單卡：小標、[(按鈕字, 送出的指令, static/line-icons 的圖示)]
LINE_MENU = (
    ("我的", (("持股", "持股", "positions"), ("自選", "自選", "watch"), ("新聞", "新聞", "news"), ("行事曆", "行事曆", "calendar"))),
    ("市場", (("盤前", "盤前", "premarket"), ("解盤", "解盤", "close"), ("產業地圖", "產業地圖", "map"), ("概念股", "概念股", "concept"))),
    ("選股", (("雷達", "雷達", "radar"), ("籌碼", "籌碼", "chips"), ("波段", "波段", "swing"))),
    ("其他", (("通知設定", "設定", "bell"), ("安裝教學", "安裝教學", "install"), ("匯出持股", "匯出持股", "copy"))),
)


def build_line_web_message(user_id, base_url=None):
    """「網頁」：一顆按鈕用手機瀏覽器打開；想自己選瀏覽器可以拿網址。"""
    url = _line_full_web_url(user_id, base_url, "/web/login")
    if not url:
        return TextSendMessage(text="登入連結暫時做不出來，請稍後再試。")
    return _line_card("打開台股 BOT 網頁版", line_cards.message(
        "網頁版", "打開台股 BOT", ["不用再登入"],
        [line_cards.link("打開網頁", _line_external_browser_url(url)), line_cards.say("給我網址，我自己貼", "產生登入網址"),
         line_cards.say("加到手機主畫面", "安裝教學")]))


def build_line_install_message(user_id, base_url=None):
    url = _line_full_web_url(user_id, base_url, "/web/install")
    return _line_card("把台股 BOT 加到手機主畫面", line_cards.message(
        "安裝教學", "加到手機主畫面", ["iPhone：Safari → 分享 → 加入主畫面", "Android：Chrome → ⋮ → 加到主畫面"], [url and line_cards.link("看圖文教學", url)]))


def build_line_chips_message(user_id, base_url=None):
    """LINE 籌碼：和網頁籌碼同一份名單，一起買的三檔，其他各兩檔。"""
    result = build_chips_payload()
    payload = result.get("payload") or {}
    url = _line_feature_web_url(user_id, "chips", base_url)
    if not payload.get("available"):
        return _line_card("籌碼資料整理中", line_cards.message("選股", "籌碼還在整理", ["等一下再打一次「籌碼」"], [url and line_cards.link("先到網頁看", url)]))
    lists = payload.get("groups") or {}

    def row(item, side, under):
        close = item.get("snapshot_price")
        return (short_company_name(item.get("name") or item["code"]), item["code"], f"{'買' if side > 0 else '賣'} {_line_billion(abs(item['amount_billion']))}",
                line_cards.tone(side), under, line_cards.price(close) if close else "")

    def top(key, count):
        return sorted(lists.get(key) or [], key=lambda item: -abs(item.get("amount_billion") or 0))[:count]

    def worth(item, who):
        return _line_billion(item[f"{who}_lots"] * item["snapshot_price"] / 1e5) if item.get("snapshot_price") else f"{item[f'{who}_lots']:,} 張"

    both = [row(item, 1, f"外資 {worth(item, 'foreign')}　投信 {worth(item, 'trust')}") for item in top("both_buy", 3)]
    fans = [row(item, 1, f"{item['total_days']} 天買 {item['hit_days']} 天") for item in top("trust_buy", 2)]
    left = [row(item, -1, f"{item['total_days']} 天賣 {item['hit_days']} 天") for item in top("trust_sell", 2)]
    turned = [item for item in payload.get("institutional_shifts") or [] if item.get("event_type") in ("賣轉買", "買轉賣")][:2]
    shifts = [(short_company_name(item["name"]), item["code"], item["event_type"], line_cards.tone(item["current_total_lots"]),
               f"{'買' if item['current_total_lots'] > 0 else '賣'} {abs(item['current_total_lots']):,} 張", "") for item in turned]
    day = _line_short_day(result.get("data_date") or payload.get("data_date"))
    groups = [("外資投信同買", "", both), ("投信認養", "", fans), ("突變", _line_short_day(turned[0].get("data_date")) if turned else "", shifts), ("投信調節", "", left)]
    return _line_card("法人買賣：" + ("、".join(item[0] for item in (both or fans)[:3]) or "目前沒有"), line_cards.picks(
        "法人買賣", groups, url=url, label="看完整籌碼", when="，".join(bit for bit in (f"近 {payload['actual_days']} 天" if payload.get("actual_days") else "", day and f"到 {day}") if bit)))


def render_chips_web_body(result):
    """網頁籌碼超人完整版：完整五區、資料日期與換算說明。"""
    payload = result.get("payload") or {}
    if payload.get("building"):
        return '''<section class="card"><div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
<b>籌碼超人正在整理</b><div class="screener-fast-note">目前沒有可使用的完整資料，本頁已立即回應；法人資料整理完成後重新整理即可查看。</div>
<p><a class="btn" href="/web/chips">重新整理查看結果</a></p>
</div></div></section>'''
    if not payload.get("available"):
        return '<section class="card"><div class="empty">法人歷史資料還不夠，暫時無法建立近十日籌碼整理。</div></section>'
    esc = html.escape
    group_info = [
        ("trust_buy", "🏦 投信認養", "國內基金持續站在買方，至少 6／10 天才列入認養。"),
        ("foreign_buy", "🌐 外資認養", "外資近十日持續買超；外資也可能包含指數或 ETF 被動調整。"),
        ("both_buy", "🔥 外資投信同買", "外資與投信同時站買方，顯示兩類資金方向一致。"),
        ("trust_sell", "📉 投信調節", "投信近十日持續賣超，作為籌碼面的撤退訊號觀察。"),
        ("both_sell", "❄️ 外資投信同賣", "外資與投信同時站賣方，顯示兩類資金方向一致轉弱。"),
    ]
    sections = []
    shift_items = payload.get("institutional_shifts") or []
    shift_prior_days = int(payload.get("shift_prior_days") or 5)
    shift_rows = []
    for item in shift_items:
        changes = "、".join(item.get("investor_changes") or []) or "三大法人合計方向變化"
        current_total = int(item.get("current_total_lots") or 0)
        ratio = float(item.get("magnitude_ratio") or 0)
        ratio_text = f"；約前{shift_prior_days}日平均絕對值 {ratio:.1f} 倍" if ratio >= 2.5 else ""
        detail = (f"{item.get('event_type')}・{changes}・今日三大法人 {current_total:+,} 張"
                  f"・{item.get('consensus')}{ratio_text}")
        shift_rows.append(
            f'<div class="chips-row chips-row-rich"><div><b>{esc(str(item.get("name") or item.get("code")))}</b>'
            f'<small>（{esc(str(item.get("code") or ""))}）・{esc(detail)}</small>'
            f'<details class="chips-inline-chart" data-chips-code="{esc(str(item.get("code") or ""))}"><summary>查看近20日法人圖</summary><div class="chips-inline-chart-body"><span>點開後載入，不影響整頁速度。</span></div></details></div>'
            f'<strong>{esc(str(item.get("event_type") or "方向變化"))}</strong></div>')
    if not shift_rows:
        shift_rows.append('<div class="chips-empty">目前沒有符合「方向反轉或異常放大」條件的標的</div>')
    shift_section = (
        '<section class="chips-section chips-shift-section">'
        '<h2>⚡ 法人籌碼突變</h2>'
        f'<p>比較最新 T86 與前 {shift_prior_days} 個交易日平均方向；只列出方向反轉或異常放大的標的。</p>'
        f'{"".join(shift_rows)}</section>')
    for key, title, note in group_info:
        rows = []
        for item in ((payload.get("groups") or {}).get(key) or []):
            if key in ("trust_buy", "trust_sell"):
                detail = (f"投信 {int(item.get('lots') or 0):+,} 張・"
                          f"{item.get('hit_days', 0)}/{item.get('total_days', 0)} 天同方向")
            elif key == "foreign_buy":
                detail = f"外資 {int(item.get('lots') or 0):+,} 張"
            else:
                detail = (f"外資 {int(item.get('foreign_lots') or 0):+,} 張・"
                          f"投信 {int(item.get('trust_lots') or 0):+,} 張")
            rows.append(
                f'<div class="chips-row chips-row-rich"><div><b>{esc(str(item.get("name") or item.get("code")))}</b>'
                f'<small>（{esc(str(item.get("code") or ""))}）・{esc(detail)}</small>'
                f'<details class="chips-inline-chart" data-chips-code="{esc(str(item.get("code") or ""))}"><summary>查看近20日法人圖</summary><div class="chips-inline-chart-body"><span>點開後載入，不影響整頁速度。</span></div></details></div>'
                f'<strong>{float(item.get("amount_billion") or 0):,.0f} 億</strong></div>')
        if not rows:
            rows.append('<div class="chips-empty">近期無符合標的</div>')
        sections.append(
            f'<section class="chips-section"><h2>{esc(title)}</h2>'
            f'<p>{esc(note)}</p>{"".join(rows)}</section>')
    data_date = result.get("data_date") or payload.get("data_date") or "未標日期"
    source = result.get("source") or "未標來源"
    return f'''<div class="tabs">\n  <a href="/web/screener?mode=blackhorse&view=list">黑馬</a>\n  <a href="/web/screener?mode=radar&view=list">雷達</a>\n  <a href="/web/chips" class="on">籌碼超人</a>\n  <a href="/web/screener?mode=review">成效</a>\n  <a href="/web/screener?mode=turning">轉折觀察</a>\n</div>\n<div class="chips-meta">資料來源：<b>{esc(str(source))}</b>　資料日：<b>{esc(str(data_date))}</b>　近 <b>{int(payload.get("actual_days") or 0)}</b> 個交易日</div>
<div class="callout">億＝以整理當下可取得的真實股價，將法人近十日累計張數換算為億元；天數＝近十日站同方向的天數。這裡只看法人籌碼，不含基本面與估值。</div>
{shift_section}
{"".join(sections)}
<div class="callout">認養需至少 6／10 天持續同向；單日爆量隔天就跑的不算。法人買不代表便宜，法人賣不代表公司變壞。以上為公開資料整理，不構成投資建議。</div>'''


from world_quotes import (
    BRIEF_INDICES, BRIEF_MACRO, BRIEF_STOCKS, _QUOTE_DATES, _QUOTE_OBSERVED_AT, fetch_quotes_bulk,
)


def generate_morning_brief():
    """
    盤前總經簡報：美股指數、殖利率與波動率、台廠相關重要個股、總經新聞標題。
    數據全部來自實際報價；CPI／非農這類發布結果與解讀不自行生成，
    改列新聞標題與連結，由你自己判讀。
    """
    lines = [f"☀️ 盤前總經簡報　{taiwan_now().strftime('%m/%d')}", "═" * 13]

    # 十幾個代號一次並行抓完，取代原本一個一個等的做法
    all_syms = ([s for _l, s in BRIEF_INDICES] + [s for _l, s in BRIEF_MACRO]
                + [s for _l, s in BRIEF_STOCKS] + ["^TNX"])
    quotes = fetch_quotes_bulk(all_syms)

    def fmt_rows(title, targets, as_yield=False):
        block = [f"\n【{title}】"]
        got = False
        for label, sym in targets:
            q = quotes.get(sym)
            if not q:
                continue
            got = True
            close, pct, diff = q
            arrow = "⚪" if abs(pct) < 0.005 else ("🔴" if pct > 0 else "🟢")
            if as_yield:
                # 殖利率用「基點」表達比百分比變化直觀（升息循環常用語言）
                block.append(f"{arrow} {label}：{close:.3f}%（{diff*100:+.1f} bps）")
            else:
                block.append(f"{arrow} {label}：{close:,.2f}（{pct:+.2f}%）")
        return block if got else [f"\n【{title}】\n資料暫缺"]

    lines += fmt_rows("美股指數", BRIEF_INDICES)

    # 殖利率與 VIX 分開處理：^TNX 是殖利率本身，用 bps 表示變化才有意義
    lines.append("\n【債市與風險指標】")
    tnx = quotes.get("^TNX")
    if tnx:
        close, pct, diff = tnx
        arrow = "⚪" if abs(diff) < 0.0005 else ("🔴" if diff > 0 else "🟢")
        lines.append(f"{arrow} 美10年債殖利率：{close:.3f}%（{diff*100:+.1f} bps）")
    for label, sym in BRIEF_MACRO[1:]:
        q = quotes.get(sym)
        if not q:
            continue
        close, pct, _diff = q
        arrow = "⚪" if abs(pct) < 0.005 else ("🔴" if pct > 0 else "🟢")
        lines.append(f"{arrow} {label}：{close:,.2f}（{pct:+.2f}%）")

    lines += fmt_rows("重點個股", BRIEF_STOCKS)

    # 總經新聞：只給標題與連結，不生成解讀
    news = fetch_stock_news("CPI OR 非農 OR 聯準會 OR 美債殖利率", max_items=3, within_hours=36)
    if news:
        lines.append("\n【總經焦點】")
        for n in news:
            src = f"（{n['source']}）" if n["source"] else ""
            lines.append(f"・{n['title']}{src}")
            if n["link"]:
                lines.append(f"　{n['link']}")

    lines.append("\n═" * 1)
    lines.append("※ 為前一交易日收盤數據")
    brief = "\n".join(lines)
    return brief[:4750] + "\n…（已截斷）" if len(brief) > 4800 else brief


from market_index import (
    CLOSE_RECONNECT_SECONDS, TAIEX_INTRADAY_MAX_AGE_SECONDS, _fetch_official_daily_close_market,
    _fetch_official_daily_close_quotes, _latest_taifex_night_data_date, _market_date_matches,
    _official_close_reconnect_wait, _parse_official_close_trade_date, _taiex_intraday_cache,
    fetch_institutional_total, fetch_taiex_intraday, fetch_taiex_official_close, fetch_taiex_summary,
    fetch_taifex_night_summary, set_industry_close_store,
)


# --- 盤後解盤：使用者手動輸入關鍵字才觸發，不自動推播 ---
def _taiex_turnover(day):
    """集中市場成交金額 (當天, 前一個交易日)，單位元；當天還沒公布就回 None。"""
    def load():
        rows = {}
        for month in (day.replace(day=1) - timedelta(days=1), day):  # 月初第一天要拿上個月最後一天來比
            data = requests.get("https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK", params={"response": "json", "date": month.strftime("%Y%m%d")},
                                timeout=10, headers={"User-Agent": "Mozilla/5.0"}).json()
            for row in data.get("data") or []:
                year, rest = str(row[0]).split("/", 1)
                rows[f"{int(year) + 1911}-{rest.replace('/', '-')}"] = _line_number(row[2])
        return rows
    rows = _company_cached(f"taiex_turnover:{day.isoformat()}", 600, load) or {}
    before = max((key for key in rows if key < day.isoformat()), default=None)
    return (rows[day.isoformat()], rows.get(before)) if rows.get(day.isoformat()) else None


def build_market_recap_line_message(user_id, base_url=None):
    """LINE 解盤：指數、成交金額、漲跌家數、三大法人、拉抬拖累、買賣超前三。"""
    import hot_rank
    import market_pulse
    url = _line_feature_web_url(user_id, "debrief", base_url)
    taiex = fetch_taiex_summary() or {}
    close, points, pct = (_line_number(taiex.get(key)) for key in ("close", "pts", "pct"))
    day = re.sub(r"\D", "", str(taiex.get("date") or ""))[:8]
    if close is None or len(day) != 8:
        return _line_card("大盤資料還沒到", line_cards.message("收盤", "大盤資料還沒到", ["晚一點再打一次「解盤」"], [url and line_cards.link("打開網頁", url)]))
    sign = -1 if taiex.get("sign") == "-" else 1
    points, pct = (value if value is None else abs(value) * sign for value in (points, pct))
    today, now = date.fromisoformat(_iso_day(day)), taiwan_now()
    with ThreadPoolExecutor(max_workers=3) as pool:
        flows = pool.submit(_line_try, "三大法人", lambda: _line_market_flows(day), [])
        futures = pool.submit(_line_try, "外資期貨", lambda: market_pulse._cached("futures", 300 if 14 <= now.hour < 17 else 1800, lambda: _futures_live_or_snapshot(now.date())))
        fx = pool.submit(_line_try, "匯率", lambda: market_pulse._cached("fx", 300, lambda: market_pulse.fetch_usd_twd(requests)))
        days = _line_try("收盤行情", lambda: hot_rank.collect_days(now.replace(tzinfo=None), requests, _HotRankDayStore(), need=1), []) or []
        flows, futures, fx = flows.result(), futures.result(), fx.result()
    # 每個來源公布的時間不一樣；不是同一天的就不放，不混在一起說。
    rows = days[0][1] if days and days[0][0] == today else {}
    quote, traded = [], _line_try("成交金額", lambda: _taiex_turnover(today))
    if traded:
        quote.append(("成交金額", f"{traded[0] / 1e8:,.0f} 億", line_cards.INK, line_cards.move((traded[0] / traded[1] - 1) * 100, 0) if traded[1] else ""))
    history = _line_try("大盤月線", _line_market_history, [])
    closes = [value for when, value in history if when <= today][-20:]
    if len(closes) == 20 and history[-1][0] >= today:
        average = sum(closes) / 20
        quote.append(("月線", f"{average:,.0f}", line_cards.INK, line_cards.move((close / average - 1) * 100, 1)))
    if fx:
        quote.append(("美元兌台幣", f"{fx['rate']:.2f}"))
    board = hot_rank.build_board(*days[0]) if rows else None
    breadth = (board["up"], board["count"] - board["up"] - board["down"], board["down"]) if board else None
    others = []
    if futures and re.sub(r"\D", "", str(futures.get("day") or ""))[:8] == day:
        net, change = futures["net"], futures.get("change")
        more = "" if not change else f"{'多' if (change > 0) == (net > 0) else '少'} {abs(change):,} 口"
        others.append(("外資台指期", f"{'多單' if net > 0 else '空單'} {abs(net) / 10000:.1f} 萬口", line_cards.tone(net), more))
    pulls = _line_try("拉抬拖累", lambda: market_pulse.index_contributions(rows, _issued_shares(), _line_number(taiex.get("previous_close"))), []) if rows else []
    pulls = sorted(((short_company_name(name), value) for _code, name, value in pulls or []), key=lambda item: -item[1])
    pulls = [item for item in pulls[:3] if item[1] > 0] + [item for item in pulls[::-1][:3] if item[1] < 0]
    bought = _line_try("買賣超", lambda: fetch_institutional_data(wait=False), {}) or {}
    ranked = []
    if re.sub(r"\D", "", str(_t86_cache.get("data_date") or ""))[:8] == day:
        ranked = sorted(((short_company_name(info["name"]), info["total_net_lots"]) for code, info in bought.items()
                         if len(code) == 4 and code.isdigit() and not code.startswith("00")), key=lambda item: -item[1])
    remark = "" if flows or others else "三大法人下午三點後公布"
    return _line_card(f"加權指數 {close:,.0f} {line_cards.move(pct)}", line_cards.recap(
        close, points, pct, quote=quote, flows=flows, remark=remark, breadth=breadth, others=others, pulls=pulls,
        buys=[item for item in ranked[:3] if item[1] > 0], sells=[item for item in ranked[::-1][:3] if item[1] < 0], url=url, when=_line_day_label(day)))


from watchlist_scores import (
    _compute_stock_watchlist_scores, build_web_factor_observation, compute_watchlist_scores,
    save_watchlist_scores,
)


from cum_revenue_repair import _repair_missing_cumulative_revenue


@app.route("/web/admin/revenue-debug")
@web_login_required
def web_admin_revenue_debug(uid):
    """ADMIN ONLY：追蹤單一股票累計營收 YoY 從來源到五大因子的完整資料鏈。"""
    if not is_admin(uid):
        return make_response("Forbidden", 403)
    code = normalize_code(request.args.get("code") or "2308")
    if not re.fullmatch(r"\d{4,6}[A-Za-z]?", code or ""):
        return _workbench_json_response({"ok": False, "error": "股票代號格式錯誤"}, 400)

    trace = []
    out = {"ok": True, "code": code, "checked_at": datetime.now().isoformat()}
    try:
        raw = fetch_monthly_revenue() or {}
        out["cache"] = {"period": _revenue_cache.get("period"), "source": _revenue_cache.get("source"), "updated_at": str(_revenue_cache.get("updated_at")), "code_present": code in raw}
        out["fetch_monthly_revenue"] = raw.get(code) or next((v for k,v in raw.items() if str(k).strip()==code), None)
        try:
            market_map = get_market_map() or {}
            out["market"] = market_map.get(code)
        except Exception as exc:
            out["market_error"] = f"{type(exc).__name__}: {exc}"

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT code, period, month_revenue, cum_yoy_pct FROM revenue_history WHERE code=%s ORDER BY period DESC LIMIT 24", (code,))
            rows = cur.fetchall()
            out["db_history"] = [{"code":r[0],"period":r[1],"month_revenue":r[2],"cum_yoy_pct":r[3]} for r in rows]
            cur.close()
        finally:
            release_db_connection(conn)

        latest_key = _normalize_revenue_period(_revenue_cache.get("period"))
        if latest_key:
            try:
                market = out.get("market")
                fetched, fetched_period = _fetch_mops_revenue_fallback(latest_key, target_code=code, market=market)
                item = next((v for k,v in (fetched or {}).items() if str(k).strip()==code), None)
                out["mops_direct"] = {"period": fetched_period, "item": item, "found": bool(item), "keys": list((fetched or {}).keys())[:20]}
            except Exception as exc:
                out["mops_direct"] = {"error": f"{type(exc).__name__}: {exc}"}

        # 這一步與正式評分完全相同，並保留每個分支的 trace。
        repaired = _repair_missing_cumulative_revenue([code], {code: dict(out["fetch_monthly_revenue"] or {})}, trace=trace)
        out["after_repair"] = repaired.get(code)
        try:
            scored = _compute_stock_watchlist_scores([code]) or {}
            item = scored.get(code) or {}
            out["final_score_path"] = {"cum_yoy": item.get("cum_yoy"), "revenue": item.get("revenue"), "valuation": item.get("valuation"), "total": item.get("total"), "pe": item.get("pe")}
        except Exception as exc:
            out["final_score_path_error"] = f"{type(exc).__name__}: {exc}"
        out["trace"] = trace
        return _workbench_json_response(out)
    except Exception as exc:
        out["ok"] = False
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["trace"] = trace
        return _workbench_json_response(out, 500)


from stock_pages import (
    _STOCK_CODE, _financial_store, _inst_history_rows_many, _resolve_stock_query, _revenue_history_rows,
    _stock_detail_css,
)


def build_single_stock_report(code, user_id=None, base_url=None):
    """LINE 打代號：左右滑兩張。第一張行情、支撐壓力、我的部位，第二張法人、基本面、籌碼、新聞。"""
    stock = get_realtime_stock(code, request_timeout=5)
    if not stock:
        return f"找不到 {code}，請確認代號。"
    [(_, now, pct)], day = _line_moves([code], {code: stock})
    if pct == 0 and not stock.get("volume") and day != taiwan_today().strftime("%Y%m%d"):
        pct = None  # 舊日線缺漲跌時來源會補 0，不能當成平盤
    name = _line_stock_name(code, stock)
    year = _line_try("日線", lambda: _daily_bars().get(code)) or stock
    with ThreadPoolExecutor(max_workers=4) as pool:
        trend = pool.submit(_line_try, "近期表現", lambda: _line_trend(year, now, day), [])
        flows = pool.submit(_line_try, "法人", lambda: _inst_history_rows_many([code], 30).get(code), [])
        basics = pool.submit(_line_try, "基本面", lambda: _line_basics(code, year), [])
        chips = pool.submit(_line_try, "籌碼", lambda: _line_big_holders(code), [])
        news = pool.submit(_line_try, "新聞", lambda: fetch_stock_news(name, max_items=2, within_hours=96, subject_name=name, known_names=_news_company_names([name])), [])
        levels = _line_price_levels(code)
        held = _line_try("持股", lambda: _line_holding(user_id, code, now))
        flows = flows.result() or []
        parties = [(who, flows[-1][column], sum(row[column] or 0 for row in flows[-10:]), _line_streak(flows, column))
                   for column, who in enumerate(("外資", "投信", "自營商"), 1)] if flows else []
        run = _line_streak(flows, 4)
        flow_day = re.sub(r"\D", "", flows[-1][0])[:8] if flows else ""
        group = _line_try("產業", lambda: (get_industry_map() or {}).get(code))
        cards = line_cards.stock(
            name, code, now, None if _line_previous(now, pct) is None else now - _line_previous(now, pct), pct,
            quote=_line_quote_cells(stock, now, pct), support=levels.get("support"), resistance=levels.get("resistance"), trend=trend.result(),
            parties=parties, flow_day="今天" if flow_day == taiwan_today().strftime("%Y%m%d") else _line_short_day(flow_day),
            basics=basics.result(), chips=chips.result(), held=held,
            news_rows=[(item["title"], _valid_news_uri(item.get("link")), item.get("source") or "") for item in news.result()],
            url=user_id and _line_feature_web_url(user_id, "quote", base_url, code), when=_line_day_label(day),
            watched=bool(user_id and code in get_user_watchlist(user_id)), industry=industry_name(group) if group else "",
            lead=f"法人連{'買' if run > 0 else '賣'} {abs(run)} 天" if abs(run) >= 2 else "")
    return _line_card(f"{name} {code}　{line_cards.price(now)} {line_cards.move(pct)}", line_cards.deck(cards))

def build_single_etf_report(code, user_id=None, base_url=None):
    """LINE 打 ETF 代號：行情、近期表現、追蹤什麼、配息。"""
    code = str(code).strip()
    stock = get_realtime_stock(code, request_timeout=5)
    if not stock:
        return f"找不到 {code}，請確認代號。"
    meta = _line_try("ETF 資料", lambda: get_etf_metadata(code)) or {}
    [(_, now, pct)], day = _line_moves([code], {code: stock})
    year = _line_try("日線", lambda: _daily_bars().get(code)) or stock
    payout, dividends = _line_etf_payouts(meta, now)
    target = str(meta.get("benchmark") or "").strip()
    facts = ([("追蹤", target)] if target else [("類型", meta["category"])] if meta.get("category") not in (None, "", "待分類") else []) + payout
    name = short_company_name(meta.get("name") if meta.get("name") not in (None, "", code) else stock_display_name(code, None, stock.get("name")))
    return _line_card(f"{name} {code}　{line_cards.price(now)} {line_cards.move(pct)}", line_cards.etf(
        name, code, now, None if _line_previous(now, pct) is None else now - _line_previous(now, pct), pct,
        quote=_line_quote_cells(stock, now, pct), trend=_line_try("近期表現", lambda: _line_trend(year, now, day), []), facts=facts, dividends=dividends,
        held=_line_try("持股", lambda: _line_holding(user_id, code, now)), url=user_id and _line_feature_web_url(user_id, "etf", base_url, code),
        when=_line_day_label(day), watched=bool(user_id and code in get_user_watchlist(user_id))))


def build_line_watchlist_message(user_id, base_url=None):
    """LINE 自選股：漲跌最大的 8 檔，附法人動向和支撐壓力。"""
    url = _line_feature_web_url(user_id, "positions", base_url)
    codes = get_user_watchlist(user_id)
    if not codes:
        return _line_card("還沒有自選股", line_cards.message("自選股", "還沒有自選股", ["打「加 2330」加進來"], [url and line_cards.link("到網頁加", url)]))
    prices = get_realtime_stocks_bulk(codes, workers=3, rng="5d", request_timeout=5) or {}
    moves, day = _line_moves(codes, prices)
    moves.sort(key=lambda row: -1 if row[2] is None else abs(row[2]), reverse=True)
    shown = [row[0] for row in moves[:line_cards.MAX_ROWS]]
    levels, flows = _line_many_levels(shown), _line_try("法人", lambda: _inst_history_rows_many(shown, 30), {})
    rows = [(_line_stock_name(code, prices.get(code)), code, now, pct, _line_flow_note(flows.get(code)), levels[code].get("support"), levels[code].get("resistance"))
            for code, now, pct in moves[:line_cards.MAX_ROWS]]
    return _line_card("自選股　" + "　".join(f"{row[0]} {line_cards.move(row[3])}" for row in rows[:3]),
                      line_cards.watchlist(rows, len(codes), url, _line_day_label(day), sum((row[2] or 0) > 0 for row in moves), sum((row[2] or 0) < 0 for row in moves)))

from stock_news import (
    _morning_macro_cache, _morning_macro_cache_lock, _morning_macro_news, _news_company_names,
    _valid_news_uri, fetch_stock_news,
)


def build_news_digest(user_id, base_url=None):
    """自選股新聞：每檔先輪一則，最多八則，點標題看原文。沒有自選股回 None。"""
    codes = get_user_watchlist(user_id)
    if not codes:
        return None

    # 名稱不必先重新抓整份法人行情，避免新聞指令被不必要的外部查詢拖慢。
    names = {code: stock_display_name(code) for code in codes}
    all_company_names = _news_company_names(names.values())

    def fetch_one(code):
        try:
            return fetch_stock_news(
                names[code], max_items=2, within_hours=36,
                subject_name=names[code], known_names=all_company_names)
        except Exception as e:
            print(f"⚠️ 並行抓新聞失敗 {code}: {e}")
            return []

    with ThreadPoolExecutor(max_workers=min(4, len(codes))) as ex:
        news_map = dict(zip(codes, ex.map(fetch_one, codes)))

    records, seen = [], set()
    for turn in range(2):
        for code in codes:
            for item in (news_map.get(code) or [])[turn:turn + 1]:
                title = str(item.get("title") or "").strip()
                if title and title.casefold() not in seen:
                    seen.add(title.casefold())
                    records.append((code, title, _valid_news_uri(item.get("link")), item.get("ago") or ""))

    url = _line_feature_web_url(user_id, "news", base_url)
    if not records:
        return _line_card("自選股沒有新聞", line_cards.message("新聞", "自選股沒有新聞", ["近一天半"], [url and line_cards.link("看每檔的公告", url)]))
    shown = records[:line_cards.MAX_ROWS]
    asked = list(dict.fromkeys(row[0] for row in shown))
    moves, _day = _line_moves(asked, _line_try("報價", lambda: get_realtime_stocks_bulk(asked, workers=3, rng="5d", request_timeout=5), {}) or {})
    moved = {code: pct for code, _now, pct in moves}
    rows = [(short_company_name(names[code]), title, link, ago, moved.get(code)) for code, title, link, ago in shown]
    now = taiwan_now()
    return _line_card("自選股新聞\n" + "\n".join(f"{row[0]}｜{row[1]}" for row in rows[:3]), line_cards.news(rows, len(records), url, f"{now.month}/{now.day}"))


# ── 推播額度保護 ──
# LINE 免費方案每月 200 則「主動推播」（回覆訊息不計入）。
# 以每人每個交易日 1 則計算，一個月約 20 個交易日 → 最多約 9 人。
#
# 沒有這道保護的話，開通人數一多，額度會在月中某天突然用完，
# 而且是「前面幾個人收到、後面的人沒收到」這種難以察覺的失敗——
# 使用者不會來抱怨，只會覺得這個服務時好時壞。
# 寧可一開始就明確擋下，並在回應裡講清楚超出多少。
PUSH_MONTHLY_QUOTA = 200
PUSH_TRADING_DAYS = 21          # 一個月的交易日數，抓保守值
PUSH_MAX_USERS = PUSH_MONTHLY_QUOTA // PUSH_TRADING_DAYS   # ≈ 9 人


def _apply_line_push_quota(users):
    """LINE 額度上限只套用在真的要走 LINE 的人；只走 App 的人全部照送。

    回傳 (要推播的名單, 因 LINE 上限被略過的人數)，名單維持原本順序。"""
    users = list(users or [])
    targets, line_count, over = [], 0, 0
    for uid in users:
        if _uses_app_push_only(uid):
            targets.append(uid)
        elif line_count < PUSH_MAX_USERS:
            targets.append(uid)
            line_count += 1
        else:
            over += 1
    return targets, over


def push_to_users(users, build_fn, label):
    """
    對名單推播，並在超過額度上限時只送前 N 位。

    名單順序來自資料庫（依 user_id 固定排序），所以「前 N 位」每次都一樣，
    不會今天這幾個收到、明天換另幾個——後者更糟，因為每個人都只收到一半。
    回傳統計字串。
    """
    targets, over = _apply_line_push_quota(users)

    sent, failed, empty = 0, 0, 0
    for uid in targets:
        if is_user_quiet_hours(uid):
            print(f"🔕 {label}跳過靜音時段 {uid}")
            continue
        msg = build_fn(uid)
        if not msg:
            empty += 1
            continue
        try:
            outbound = (msg if isinstance(msg, (TextSendMessage, FlexSendMessage))
                        else TextSendMessage(text=str(msg)))
            _push_line_with_retry(uid, outbound)
            sent += 1
        except Exception as e:
            print(f"❌ {label}推播失敗 {uid}: {e}")
            failed += 1

    result = f"{label} done. sent={sent}, failed={failed}, empty={empty}"
    if over:
        warn = (f"⚠️ LINE 推播名單超過免費方案可負擔的 {PUSH_MAX_USERS} 人，"
                f"本次略過 {over} 位 LINE 使用者（App 推播使用者不受影響）。"
                f"請用「停用 N」減少開通人數。")
        print(warn)
        result += f" | {warn}"
    return result


@app.route("/cron/push-news", methods=["POST", "GET"])
def cron_push_news():
    """盤後推播自選股新聞。建議每個交易日 15:00 跑一次，一天一則。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)
    return run_in_background(
        "新聞推播",
        lambda: push_to_users(get_notify_users(), build_news_digest, "新聞推播")), 200


# --- 排程推播訊息建構與 Cron 端點 ---
def build_digest(user_id):
    codes = get_user_watchlist(user_id)
    if not codes:
        return None
    inst_data = fetch_institutional_data()
    price_map = get_realtime_stocks_bulk(codes)   # 並行抓，取代逐檔序列請求
    lines = [f"☀️ 【每日自選股摘要】", "─" * 14]
    for code in codes:
        data = price_map.get(code)
        if data:
            name = stock_display_name(code, inst_data, data["name"])
            light = "🔴" if data['pct'] >= 0 else "🟢"
            lines.append(
                f"\n{light} {name} {code}｜{data['close']:.2f}（{data['pct']:+.2f}%）\n"
                f"🛡️ 支撐：{fmt_support(data)} | 🚧 壓力：{fmt_resistance(data['resistance'])}"
            )
        else:
            lines.append(f"\n⚪ {code} 查無行情")
    return "\n".join(lines)

def build_morning_push(user_id):
    """保留純文字版本，供沒有網頁入口時的相容 fallback 使用。"""
    return build_today_attention_push(user_id)


def _morning_macro_data():
    """取得盤前 LINE 的美股與總經資料；同一天共用一次結果。"""
    today = taiwan_today()
    with _morning_macro_cache_lock:
        if (_morning_macro_cache.get("date") == today
                and _morning_macro_cache.get("data") is not None):
            return list(_morning_macro_cache["data"])

    symbols = ([s for _label, s in BRIEF_INDICES]
               + [s for _label, s in BRIEF_MACRO])
    quotes = fetch_quotes_bulk(symbols)
    data = []
    for group, targets in (("美股指數", BRIEF_INDICES),
                           ("風險指標", BRIEF_MACRO)):
        for label, symbol in targets:
            q = quotes.get(symbol)
            if q:
                close, pct, diff = q
                data.append({"group": group, "label": label, "symbol": symbol,
                             "close": close, "pct": pct, "diff": diff})
            else:
                data.append({"group": group, "label": label, "symbol": symbol,
                             "close": None, "pct": None, "diff": None})
    with _morning_macro_cache_lock:
        _morning_macro_cache["date"] = today
        _morning_macro_cache["data"] = list(data)
    return data


def _morning_ma20_brief(user_id):
    from taiex_morning import read_brief, unavailable
    try:
        return read_brief(_taiex_reduction_connect, lambda conn: conn.close(),
                          user_id, taiwan_today(), is_twse_trading_day)
    except Exception as exc:
        print("盤前月線警示摘要未確認：" + type(exc).__name__, flush=True)
        return unavailable()


def _premarket_ma20_html(user_id):
    from taiex_morning import html as render_ma20_html
    return render_ma20_html(_morning_ma20_brief(user_id))


def _push_move(pct):
    """通知不能上色，用 ▲▼ 代替正負號，和 App 裡的寫法一致。"""
    return "平盤" if abs(pct) < .05 else f"{'▲' if pct > 0 else '▼'}{abs(pct):.1f}%"


def _morning_app_push(user_id):
    """App 手機通知版的盤前訊息：只有昨夜美股指數，點開回首頁。"""
    if not _morning_bubble_visible():
        return None
    parts = []
    for item in _morning_macro_data():
        if item.get("group") == "美股指數" and item.get("pct") is not None and item.get("label") in ("費城半導體", "那斯達克", "S&P 500"):
            parts.append((item["label"], f"{item['label'].replace('費城半導體', '費半').replace('S&P 500', '標普')} {_push_move(item['pct'])}"))
    if not parts:
        return None
    parts = [text for _label, text in sorted(parts, key=lambda p: p[0] != "費城半導體")]
    return {"title": f"昨夜{parts[0]}", "body": "　".join(parts[1:]) or "美股收盤",
            "url": "/web/portfolio", "tag": "morning-brief"}


def _morning_message_with_app_push(user_id):
    """排程用：盤前 LINE 訊息，並附上給 App 通知用的內容（只有 App 訂閱者會用到）。"""
    message = build_morning_push_message(user_id)
    try:
        app_push = _morning_app_push(user_id)
        if message is not None and app_push:
            message._app_push = app_push
    except Exception as exc:
        print("⚠️ 早報 App 通知內容整理失敗：%s" % type(exc).__name__, flush=True)
    return message


def build_morning_push_message(user_id, base_url=None):
    """盤前卡：昨夜美股、台指期夜盤、利率油價、今天留意、大盤加減碼。"""
    data = {item.get("label"): item for item in _morning_macro_data() if item.get("pct") is not None and item.get("close") is not None}

    def pick(pairs, form):
        return [(show, form(show, data[label]["close"]), data[label]["pct"]) for label, show in pairs if label in data]

    indexes = pick((("費城半導體", "費城半導體"), ("那斯達克", "那斯達克"), ("S&P 500", "標普 500"), ("道瓊", "道瓊")), lambda _show, value: f"{value:,.2f}")
    risks = pick((("美10年債殖利率", "美國 10 年債"), ("VIX 恐慌指數", "恐慌指數"), ("布蘭特原油", "布蘭特原油")), lambda show, value: f"{value:.2f}{'%' if '債' in show else ''}")
    night = _line_try("夜盤", fetch_taifex_night_summary) or {}
    brief, plan = _morning_ma20_brief(user_id), []
    if brief and brief.get("target_pct") is None:
        plan = [brief["title"]]
    elif brief:
        plan = [{"reduce": "減碼到", "refill": "加碼到"}.get(brief["kind"], "股票配置") + f" {brief['target_pct']}%", brief.get("prices") or ""]
    events = _line_try("今天留意", lambda: _line_today_events(user_id), []) or []
    now = taiwan_now()
    alt = ["昨夜美股　" + ("　".join(f"{label} {line_cards.move(pct, 1)}" for label, _, pct in indexes[:3]) or "資料還沒到齊")]
    alt += events[:1] + plan[:1]
    return _line_card("\n".join(alt), line_cards.morning(
        indexes, _line_try("美股個股", _line_us_stocks, []), risks, (f"{_line_number(night['close']):,.0f}", _line_number(night.get("pct"))) if _line_number(night.get("close")) else None,
        events, [text for text in plan if text], (), _line_feature_web_url(user_id, "premarket", base_url), f"{now.month}/{now.day}"))


def build_line_added_message(user_id, code, tag="", base_url=None):
    """加自選的回覆：現價和漲跌，按鈕看這一檔。"""
    quote = _line_try("報價", lambda: get_realtime_stock(code, request_timeout=3)) or {}
    [(_, now, pct)], _day = _line_moves([code], {code: quote})
    name, url = _line_stock_name(code, quote), _line_feature_web_url(user_id, "etf" if is_etf(code) else "quote", base_url, code)
    lines = [f"{line_cards.price(now)}　{line_cards.move(pct)}"] if now else []
    return _line_card(f"已加入自選：{name} {code}", line_cards.message(
        "自選股", f"已加入 {name} {code}", lines + ([f"分類：{tag}"] if tag else []), [url and line_cards.link("看這檔", url), line_cards.say("看自選股", "自選")]))


def build_push_request_message(user_id, base_url=None):
    """申請每日推播的回覆。"""
    url = _line_feature_web_url(user_id, "premarket", base_url)
    return _line_card("已收到每日推播的申請", line_cards.message(
        "盤前推播", "申請收到了", ["開通後每天早上自動送", "現在打「盤前」也看得到"], [url and line_cards.link("看今天的盤前", url)]))


def _radar_live_cache_is_fresh(snapshot, max_age_seconds=None):
    """檢查記憶體內盤中快取的完成時間，避免把過期即時資料當新資料。"""
    if not isinstance(snapshot, dict) or not snapshot.get("radar_live"):
        return True
    finished = snapshot.get("scan_finished_at")
    if not finished:
        return False
    try:
        text = str(finished).replace("Z", "+00:00")
        computed_at = datetime.fromisoformat(text)
        if computed_at.tzinfo is None:
            computed_at = computed_at.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - computed_at).total_seconds()
        limit = float(max_age_seconds or RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
        return 0 <= age <= limit
    except (TypeError, ValueError, OverflowError):
        return False


def _line_screener_snapshot(mode, intraday=False):
    """LINE 只讀已完成結果；盤中優先使用最近的 radar_live 快照。"""
    now = time.time()
    if intraday and mode == "radar" and "_load_recent_live_radar_snapshot" in globals():
        live = _load_recent_live_radar_snapshot()
        if live and isinstance(live.get("rows"), list):
            live_meta = live.get("source_meta") or {}
            live_cache = {
                "at": now, "rows": live.get("rows") or [],
                "radar_live": True,
                "skipped": live.get("skipped", 0),
                "momentum": live.get("momentum") or {},
                "source_date": live.get("source_date"),
                "scan_universe_count": live.get("scan_universe_count") or live_meta.get("scan_universe_count"),
                "scan_finished_at": live.get("scan_finished_at") or live_meta.get("scan_finished_at"),
                "radar_diagnostics": live.get("radar_diagnostics") or live_meta.get("radar_diagnostics") or {},
            }
            _screener_cache[mode] = live_cache
            return live_cache, "盤中跨 worker 即時資料", True
    cached = _screener_cache.get(mode)
    if cached and isinstance(cached.get("rows"), list):
        age = now - float(cached.get("at") or 0)
        if (intraday and age <= SCREENER_CACHE_SECONDS and
                _radar_live_cache_is_fresh(cached)):
            return cached, "盤中記憶體快取（5分鐘內）", True
        if not intraday and _screener_snapshot_is_recent(cached, 3):
            return cached, "最近完整資料", False

    persisted = _load_persisted_screener_snapshot(mode)
    if persisted and _screener_snapshot_is_recent(persisted, 3):
        if not intraday:
            return persisted, "共享完整資料", False
        # 盤中可先顯示最近收盤結果，但不可把它稱為即時行情。
        return persisted, "最近收盤紀錄（盤中更新中）", False
    return None, "尚無可用資料", False


def _build_line_radar_pending_message(user_id, base_url=None,
                                      already_running=False):
    """盤中第一次查雷達的立即回覆；掃完另外送結果。"""
    url = _line_feature_web_url(user_id, "radar", base_url)
    return _line_card("雷達正在掃描", line_cards.message(
        "選股", "雷達正在掃描", ["等一下再打一次「雷達」" if already_running else "掃完會自動傳給你"], [url and line_cards.link("先到網頁看", url)]))


def build_line_screener_message(user_id, base_url=None, _completed_live_scan=False):
    """LINE 雷達：挑法和網頁雷達同一套；只讀算好的結果，盤中還沒掃過才啟動一次掃描。"""
    intraday = _is_taiwan_intraday_window()
    if intraday and not _completed_live_scan:
        # 正常點擊只讀最近 10 分鐘定時快照；不因同一使用者再次輸入而重掃。
        live = _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
        if live and isinstance(live.get("rows"), list):
            return build_line_screener_message(user_id, base_url, _completed_live_scan=True)
        # 尚未有定時快照時只允許一次冷啟動；之後由排程接手每 10 分鐘更新。
        started = _start_screener_background_refresh(
            "radar", intraday=True, radar_deep_limit=48,
            on_complete=lambda: _push_line_with_retry(
                user_id, build_line_screener_message(user_id, base_url, _completed_live_scan=True), reply=True),
            on_failure=lambda _exc: _push_line_with_retry(
                user_id, TextSendMessage(text="雷達這次沒有掃完，請稍後再打一次「雷達」。"), reply=True))
        return _build_line_radar_pending_message(user_id, base_url, already_running=not started)

    snapshot, _source, is_live = _line_screener_snapshot("radar", intraday=intraday)
    source_day = re.sub(r"\D", "", str((snapshot or {}).get("source_date") or ""))[:8]
    is_live = bool(intraday and snapshot and (is_live or _completed_live_scan))
    if not is_live and (intraday or source_day != taiwan_today().strftime("%Y%m%d")):
        _start_screener_background_refresh("radar", intraday=intraday)

    found = _radar_rule_picks((snapshot or {}).get("rows"))
    shown = found[:5]
    levels = _line_many_levels([str(row["code"]) for row in shown]) if shown else {}

    def under(row):
        run, support = int(row.get("streak") or 0), levels[str(row["code"])].get("support")
        return "　".join(bit for bit in ("60 天新高" if row["breakout"] == "季線新高" else "20 天新高", f"法人連買 {run} 天" if run > 1 else "", f"支撐 {line_cards.price(support)}" if support else "") if bit)

    rows = [(short_company_name(row.get("name") or row["code"]), str(row["code"]), line_cards.move(row.get("pct")), line_cards.tone(row.get("pct")), under(row),
             line_cards.price(row.get("close")) if row.get("close") else "") for row in shown]
    when = f"{_line_short_day(source_day)} 收盤" if len(source_day) == 8 else ""
    if is_live:
        try:
            scanned = datetime.fromisoformat(str(snapshot.get("scan_finished_at") or "").replace("Z", "+00:00"))
            when = f"{(scanned.astimezone(taiwan_now().tzinfo) if scanned.tzinfo else scanned):%H:%M} 掃描"
        except ValueError:
            when = "盤中"
    return _line_card("雷達：" + ("、".join(row[0] for row in rows) or "目前沒有"), line_cards.picks(
        f"雷達 {len(found)} 檔" if found else "雷達", [("", "", rows)], url=_line_feature_web_url(user_id, "radar", base_url), when=when,
        empty="目前沒有符合的股票" if snapshot is not None else "還在整理，等一下再打一次「雷達」", others=[("籌碼", "籌碼"), ("波段", "波段")]))


from leaderboard_page import _leaderboard_settlement_periods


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


from futures_snapshot import (
    _FUTURES_SNAPSHOT_KEY, _futures_live_or_snapshot, _taiex_reduction_connect, _taiex_reduction_store,
)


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


@app.route("/cron/push-watchlist", methods=["POST", "GET"])
def cron_push_watchlist():
    """早上推播盤前簡報＋自選股摘要。受 PUSH_MAX_USERS 額度保護。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)
    if not _admin_feature_enabled('line_daily'):
        return "LINE 每日推播目前已由管理員關閉。", 200
    return run_in_background(
        "盤前推播",
        lambda: push_to_users(get_notify_users(), _morning_message_with_app_push, "盤前推播")), 200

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
        service = globals().get("_short_term_service")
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


def _line_holdings_quote_snapshot_key(uid):
    """LINE 持股查詢只讀該使用者的行情快照，不保存任何持股數或成本。"""
    return "line_holdings_quotes:" + str(uid).strip()


def _save_line_holdings_quote_snapshot(uid, codes, prices):
    """預熱時保存精簡行情；LINE 冷啟動不必為每檔持股重新打行情 API。"""
    quote_fields = (
        "close", "price", "pct", "previous_close", "high", "low", "volume",
        "updated_at", "fetched_at", "quote_updated_at", "trade_at", "source",
        "close_date", "close_time", "close_is_final", "has_live_trade_price",
        "limit_up", "limit_down", "limit_known",
    )
    clean = {}
    for code in codes or []:
        quote = (prices or {}).get(str(code))
        if not isinstance(quote, dict):
            continue
        try:
            close = float(quote.get("close") or quote.get("price") or 0)
        except (TypeError, ValueError):
            continue
        if close <= 0:
            continue
        clean[str(code)] = {key: quote.get(key) for key in quote_fields
                            if quote.get(key) is not None}
    if not clean:
        return False
    return _save_shared_data_snapshot(
        _line_holdings_quote_snapshot_key(uid),
        {"quotes": clean, "saved_at": time.time()},
        data_date=taiwan_today(),
        source_meta={"source": "LINE holdings quote warmup", "count": len(clean)},
    )


def _load_line_holdings_quote_snapshot(uid, codes, max_age_seconds=18 * 3600):
    """讀取近期預熱快照，只回傳使用者目前仍持有的代號。"""
    try:
        saved = _load_shared_data_snapshot(
            _line_holdings_quote_snapshot_key(uid),
            max_age_seconds=max_age_seconds)
    except Exception as exc:
        print("⚠️ LINE 持股行情快照讀取失敗：%s" % type(exc).__name__, flush=True)
        return {}
    payload = (saved or {}).get("payload") or {}
    quotes = payload.get("quotes") if isinstance(payload, dict) else None
    if not isinstance(quotes, dict):
        return {}
    current_codes = {str(code).strip() for code in (codes or []) if str(code).strip()}
    result = {}
    for code in current_codes:
        quote = quotes.get(code)
        if not isinstance(quote, dict):
            continue
        try:
            if float(quote.get("close") or quote.get("price") or 0) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        result[code] = dict(quote)
    return result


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


@app.route("/sync-industry", methods=["POST", "GET"])
def sync_industry():
    """抓取並儲存上市公司產業別。一次性作業，之後想更新再打一次。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    count, sample = fetch_and_save_industry()
    if not count:
        return "抓取失敗或無資料，請看 Render Logs。", 200

    get_industry_map(force_reload=True)
    get_name_map(force_reload=True)
    return (
        f"公司基本資料同步完成\n"
        f"共存入：{count} 檔（上市＋上櫃＋興櫃）\n\n"
        + "\n".join(sample)
    ), 200


@app.route("/check-pool", methods=["POST", "GET"])
def check_pool():
    """
    診斷選股台候選池。用法：/check-pool?token=...&cat=傳產
    逐層顯示每個階段剩下幾檔，一眼看出是卡在分類、買超查詢還是流動性門檻。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    cat = request.args.get("cat", "傳產")

    ind_map = get_industry_map() or {}
    lines = [f"類股：{cat}", "=" * 30, f"stock_info 有產業別的代號數：{len(ind_map)}"]

    counts = {}
    for c in ind_map:
        k = stock_category(c, ind_map)
        counts[k] = counts.get(k, 0) + 1
    lines.append(f"各類股數量：{counts}")

    cat_codes = [c for c in ind_map if stock_category(c, ind_map) == cat]
    lines.append(f"本類股代號數：{len(cat_codes)}")
    lines.append(f"前 10 個：{cat_codes[:10]}")

    cum = get_cumulative_net_buy(days=10, top_n=120, codes=cat_codes)
    lines.append(f"近10日累計買超查詢結果：{len(cum)} 檔")
    if cum:
        lines.append("前 5 名：" + "、".join(
            f"{n}({c}) {cl:,}張/{bd}天" for c, n, cl, bd in cum[:5]))
    else:
        lines.append("⚠️ 查詢回傳空清單——看 Render Logs 是否有『查詢累計買超失敗』")

    hist_days = get_history_days_count()
    lines.append(f"inst_history 累積交易日數：{hist_days}")

    min_close = 10 if cat == "電子" else 8
    min_turnover = 1.0 if cat == "電子" else 0.3
    lines.append(f"流動性門檻：股價≥{min_close}、成交金額≥{min_turnover}億")

    ok = noprice = lowprice = lowturn = 0
    pool_prices = get_realtime_stocks_bulk([c for c, _n, _cl, _bd in cum[:30]])
    for c, _n, _cl, _bd in cum[:30]:
        pr = pool_prices.get(c)
        if not pr:
            noprice += 1
            continue
        if pr["close"] < min_close:
            lowprice += 1
            continue
        if calc_turnover_billion(pr["close"], pr["volume"]) < min_turnover:
            lowturn += 1
            continue
        ok += 1
    lines.append(f"前30名逐檔檢查：通過 {ok}、查無行情 {noprice}、"
                 f"股價過低 {lowprice}、成交金額不足 {lowturn}")
    return plain_text_page(lines), 200


@app.route("/check-source", methods=["POST", "GET"])
def check_source():
    """
    診斷單一代號在各資料源的狀況。
    用法：/check-source?token=...&code=7781
    會顯示資料庫裡存了什麼，以及各來源的原始欄位名稱——
    欄位名稱各市場不一致，抓不到時多半是名稱對不上而不是沒資料。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    code = normalize_code(request.args.get("code", "")) or "7781"
    lines = [f"診斷代號：{code}", "=" * 30, ""]

    # 資料庫
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT code, name, industry, market FROM stock_info WHERE code = %s",
                    (code,))
        row = cur.fetchone()
        cur.execute("SELECT COUNT(*), COUNT(name) FROM stock_info")
        total, named = cur.fetchone()
        cur.execute("SELECT market, COUNT(*) FROM stock_info GROUP BY market")
        by_market = cur.fetchall()
        cur.close()
        lines.append(f"[stock_info] 總筆數 {total}，有名稱 {named}")
        lines.append(f"  各市場：{dict(by_market)}")
        lines.append(f"  本代號：{row if row else '不存在'}")
    except Exception as e:
        lines.append(f"[stock_info] 查詢失敗：{e}")
    finally:
        release_db_connection(conn)

    lines.append("")
    sources = [
        ("上市基本資料", f"{TWSE_BASE}/opendata/t187ap03_L", ("公司代號",)),
        ("上櫃基本資料", f"{TPEX_BASE}/mopsfin_t187ap03_O", ("公司代號", "SecuritiesCompanyCode")),
        ("興櫃基本資料", f"{TPEX_BASE}/mopsfin_t187ap03_R", ("公司代號", "SecuritiesCompanyCode")),
    ]
    for label, url, keys in sources:
        rows = _get_json(url)
        if not rows:
            lines.append(f"[{label}] 抓取失敗或無資料")
            lines.append("")
            continue
        lines.append(f"[{label}] 共 {len(rows)} 筆")
        lines.append(f"  欄位：{list(rows[0].keys())[:12]}")
        hit = None
        for r in rows:
            for k in keys:
                if str(r.get(k, "")).strip() == code:
                    hit = r
                    break
            if hit:
                break
        lines.append(f"  找到本代號：{hit if hit else '否'}")
        lines.append("")

    return plain_text_page(lines), 200


@app.route("/check-js", methods=["GET"])
def check_js():
    """
    最小測試頁：確認這個環境裡哪一種 JS 寫法會執行。

    為什麼需要：目前的判斷是矛盾的——
      籌碼分布（殼層函式 + onclick）可以用
      操作習慣（片段內的 script 標籤）不能用
      持股輪詢（也是片段內的 script）不能用
    照理說程式裡有 executeFragmentScripts 會重建 script 標籤並執行，
    片段腳本應該要能跑。兩者必有一個判斷是錯的。

    這頁刻意不碰任何正式邏輯，只放四種寫法各一個，
    打開就知道哪些會變成「✅ 有執行」。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)

    body = """
<div class="callout">
  <b>JS 執行測試</b><br>
  下面四項，有執行的會變成綠色「✅ 有執行」。
  請把畫面截圖回報，這決定盤中輪詢該用哪一種寫法。
</div>

<div class="card" style="margin-top:12px">
  <div class="jsrow"><b>1. 片段內的 script 標籤</b>
    <span id="t1" class="jsbad">❌ 沒執行</span></div>
  <div class="sub">最常見的寫法。持股輪詢、操作習慣都是這一種。</div>
</div>
<script>
  var e1 = document.getElementById('t1');
  if (e1) { e1.textContent = '✅ 有執行'; e1.className = 'jsok'; }
</script>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>2. 片段內的 script（延遲 1 秒）</b>
    <span id="t2" class="jsbad">❌ 沒執行</span></div>
  <div class="sub">若第 1 項失敗但這項成功，代表是執行時機問題，不是不執行。</div>
</div>
<script>
  window.setTimeout(function () {
    var e2 = document.getElementById('t2');
    if (e2) { e2.textContent = '✅ 有執行'; e2.className = 'jsok'; }
  }, 1000);
</script>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>3. 內嵌 onclick 屬性</b>
    <span id="t3" class="jsbad">❌ 沒執行</span></div>
  <div class="sub">籌碼分布用的就是這種。
    <button type="button" class="jsbtn"
            onclick="var e=document.getElementById('t3');e.textContent='✅ 有執行';e.className='jsok';">
      點我測試
    </button></div>
</div>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>4. 殼層函式是否存在</b>
    <span id="t4" class="jsbad">❌ 找不到</span></div>
  <div class="sub">檢查 window.loadPositionChips（殼層定義的函式）在不在。
    <button type="button" class="jsbtn"
            onclick="var e=document.getElementById('t4');var ok=(typeof window.loadPositionChips==='function');e.textContent=ok?'✅ 存在':'❌ 不存在';e.className=ok?'jsok':'jsbad';">
      點我檢查
    </button></div>
</div>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>5. fetch 能不能打自家 API</b>
    <span id="t5" class="jsbad">尚未測試</span></div>
  <div class="sub">輪詢要靠 fetch。這裡打操作習慣那個端點——它先前疑似不回應，正好一起確認。
    <button type="button" class="jsbtn"
            onclick="var e=document.getElementById('t5');e.textContent='請求中…';fetch('/web/api/trade-habits?after=0',{credentials:'same-origin'}).then(function(r){e.textContent='✅ HTTP '+r.status;e.className='jsok';}).catch(function(x){e.textContent='❌ '+x;e.className='jsbad';});">
      點我測試
    </button></div>
</div>

<style>
  .jsrow{display:flex;justify-content:space-between;align-items:center;
    margin-bottom:4px}
  .jsok{color:#197653;font-weight:700}
  .jsbad{color:#C0443C;font-weight:700}
  .jsbtn{margin-left:8px;padding:5px 12px;border:1px solid var(--rule);
    background:var(--card);border-radius:6px;font-size:12px}
</style>
"""
    return respond_page("JS 測試", body, "more")


@app.route("/check-revenue", methods=["POST", "GET"])
def check_revenue():
    """
    診斷月營收：直接顯示證交所／櫃買回的最新月份，以及快照存的月份。

    使用者回報「營收沒更新」時，光看程式碼分不出是：
      (a) 官方還沒公布　(b) 抓到了但沒存　(c) 存了但畫面讀舊快照
    這三種。把三邊的月份並排列出來就一目了然。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    lines = [f"月營收診斷　{taiwan_now().strftime('%Y-%m-%d %H:%M:%S')}", "=" * 56, ""]

    snap = _load_shared_data_snapshot("monthly_revenue")
    if snap:
        lines.append("【Supabase 資料】")
        lines.append(f"  月份　{(snap.get('source_meta') or {}).get('period')}")
        lines.append(f"  資料日　{snap.get('data_date')}")
        lines.append(f"  筆數　{len(snap.get('payload') or {})}")
    else:
        lines.append("【Supabase 資料】無或已過期")
    lines.append("")

    lines.append("【記憶體快取】")
    lines.append(f"  月份　{_revenue_cache.get('period')}")
    lines.append(f"  來源　{_revenue_cache.get('source')}")
    lines.append(f"  筆數　{len(_revenue_cache.get('data') or {})}")
    lines.append("")

    lines.append("【官方端點目前回的最新月份】")
    # 網址必須跟 fetch_monthly_revenue 用的完全一致，
    # 否則診斷測的是另一組端點，結果不代表實際抓取的狀況。
    # 先前診斷把興櫃寫成 mopsfin_t187ap05_R（正式用的是 t187ap05_R），
    # 又用 requests.get 而不是 _session，才會出現「上櫃查詢失敗」的假警報。
    endpoints = [(f"{TWSE_BASE}/opendata/t187ap05_L", "上市"),
                 (f"{TPEX_BASE}/mopsfin_t187ap05_O", "上櫃"),
                 (f"{TPEX_BASE}/t187ap05_R", "興櫃")]
    for url, label in endpoints:
        try:
            # 一定要用 _session：櫃買中心的憑證缺少 Subject Key Identifier，
            # 直接 requests.get 會被新版 OpenSSL 拒絕。
            # 正式抓取本來就走 _session，診斷用 requests.get 只會產生
            # 「上櫃查詢失敗」的假警報——先前就是這樣誤判成真的抓不到。
            r = _session.get(url, timeout=12)
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, list) or not data:
                lines.append(f"  {label}：回傳空資料")
                continue
            # 欄位名要跟 fetch_monthly_revenue 用的一致：
            # 月份在「資料年月」（民國格式，例如 11507 ＝ 115 年 7 月），
            # 不是「年度」「月份」——先前用錯鍵，所以一直顯示「無法解析」。
            periods = {}
            sample = None
            for row in data:
                per = str(row.get("資料年月") or row.get("Period") or "").strip()
                if per:
                    periods[per] = periods.get(per, 0) + 1
                code = str(row.get("公司代號") or row.get("SecuritiesCompanyCode")
                           or row.get("Code") or "").strip()
                if sample is None and code == "8996":
                    sample = row
            if periods:
                shown = "、".join(f"{p}（{n} 筆）" for p, n
                                  in sorted(periods.items(), reverse=True)[:3])
                lines.append(f"  {label}：{shown}")
            else:
                keys = list(data[0].keys())[:8] if data else []
                lines.append(f"  {label}：無法解析月份，欄位有 {keys}")
            if sample:
                lines.append(f"    高力 8996：資料年月 "
                             f"{sample.get('資料年月')}　"
                             f"當月營收 {sample.get('營業收入-當月營收')}　"
                             f"年增 {sample.get('營業收入-去年同月增減(%)')}%")
            elif label == "上市":
                lines.append("    （這批資料裡沒有 8996）")
        except Exception as exc:
            lines.append(f"  {label}：查詢失敗 {type(exc).__name__}: {exc}")

    def roc_to_ad(p):
        """11507 → 2026-07。民國年直接看不出是哪一年，換算後才好比對。"""
        t = str(p or "").strip()
        if len(t) == 5 and t.isdigit():
            return f"{int(t[:3]) + 1911}-{t[3:]}"
        return t

    lines.append("")
    lines.append("【換算成西元】")
    lines.append(f"  記憶體　{roc_to_ad(_revenue_cache.get('period'))}")
    if snap:
        lines.append(f"  資料　　{roc_to_ad((snap.get('source_meta') or {}).get('period'))}")

    lines += ["", "-" * 56, "判讀：",
              "・官方月份＝資料月份＝記憶體月份 → 官方本來就還沒公布新的",
              "・官方比資料新 → 抓取或寫入有問題",
              "・資料比記憶體新 → 該重啟或等快取過期"]
    return plain_text_page(lines), 200


@app.route("/check-mis", methods=["POST", "GET"])
def check_mis():
    """
    診斷 TWSE MIS 盤中報價。用法：/check-mis?token=...&codes=6488,3532,2308

    為什麼需要：實測發現同一時間有些持股拿得到盤中價、有些停在昨收，
    而且不是流動性問題（成交量很大的也會）。程式端只知道「MIS 沒回可用值」，
    看不出是沒回、回了但欄位是 '-'、還是日期對不上。
    這裡直接把原始回應攤開，才有辦法判斷。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)

    raw = request.args.get("codes", "")
    codes = [c for c in re.findall(r"\d{4,6}[A-Za-z]?", raw)][:20]
    if not codes:
        return plain_text_page(["請帶 codes 參數，例如：",
                                "/check-mis?token=...&codes=6488,3532,2308"]), 200

    lines = [f"TWSE MIS 原始回應診斷　{taiwan_now().strftime('%Y-%m-%d %H:%M:%S')}",
             f"盤中時段：{_is_taiwan_intraday_window()}　"
             f"收盤後：{_taiwan_post_close()}",
             "=" * 62, ""]

    symbols = []
    for code in codes:
        symbols.extend((f"tse_{code}.tw", f"otc_{code}.tw"))

    today_key = taiwan_today().strftime("%Y%m%d")
    got = {}
    try:
        response = requests.get(
            "https://mis.twse.com.tw/stock/api/getStockInfo.jsp",
            params={"ex_ch": "|".join(symbols), "json": "1", "delay": "0",
                    "_": int(time.time() * 1000)},
            headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        payload = response.json()
        lines.append(f"HTTP {response.status_code}　rtcode={payload.get('rtcode')}　"
                     f"msgArray {len(payload.get('msgArray') or [])} 筆")
        lines.append("")
        for item in payload.get("msgArray") or []:
            if not isinstance(item, dict):
                continue
            code = str(item.get("c") or "").strip()
            got.setdefault(code, []).append(item)
    except Exception as exc:
        lines.append(f"❌ 查詢失敗：{type(exc).__name__}: {exc}")
        return plain_text_page(lines), 200

    lines.append("代號    市場  日期      時間      z(成交)   y(昨收)  v(量)  判定")
    lines.append("-" * 62)
    for code in codes:
        items = got.get(code)
        if not items:
            lines.append(f"{code:<7} —     MIS 完全沒有回這個代號")
            continue
        for item in items:
            ch = str(item.get("ch") or "")
            market = "上市" if ch.startswith("tse") or "tse" in ch else "上櫃"
            d = str(item.get("d") or "-")
            t = str(item.get("t") or "-")
            z = str(item.get("z") or "-")
            y = str(item.get("y") or "-")
            v = str(item.get("v") or "-")
            # 重現程式的判定條件，看它為什麼被略過
            why = "採用"
            if d != today_key:
                why = f"略過：日期非今日（{d}）"
            elif z in ("", "-", "--"):
                pz = str(item.get("pz") or "-")
                why = ("採用 pz 備援" if pz not in ("", "-", "--")
                       else "略過：z 與 pz 都無值")
            elif y in ("", "-", "--"):
                why = "略過：無昨收 y"
            lines.append(f"{code:<7} {market}  {d:<9} {t:<9} {z:<9} {y:<8} {v:<6} {why}")

    lines += ["", "-" * 62,
              "判讀：",
              "・「MIS 完全沒有回這個代號」→ 市場別可能查錯（上市查成上櫃或反之）",
              "・「日期非今日」→ MIS 給的是上一個交易日，通常是開盤前",
              "・「z 與 pz 都無值」→ 該檔當下真的沒有成交價",
              "・「採用」卻在畫面看到昨收 → 問題在快取或前端，不在抓取"]
    return plain_text_page(lines), 200


@app.route("/check-inst", methods=["POST", "GET"])
def check_inst():
    """
    診斷單一代號的法人歷史。用法：/check-inst?token=...&code=6669

    把資料庫裡實際存的每日數字逐列印出來，並標出「近10日」查詢實際
    用到哪幾天——數字對不上時，多半不是加總錯，而是取到的日期範圍
    跟你以為的不一樣（例如某些日期只有上櫃資料、或回補漏了某天）。

    每個查詢各自借連線、各自處理錯誤：把三個查詢包在同一個 try 裡的話，
    任何一步出錯都會讓整頁只剩一行錯誤訊息，而且錯誤還可能被包裝成
    看似無關的樣子（例如連線在前一個錯誤後進入異常狀態，
    下一個查詢就報 SSL 錯誤），完全看不出真正壞在哪一步。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    code = normalize_code(request.args.get("code", "")) or "2330"
    try:
        days = max(1, min(60, int(request.args.get("days") or 15)))
    except ValueError:
        days = 15

    def q(sql, params, label):
        """跑一個查詢，回傳 (結果, 錯誤訊息)。錯誤不往外拋，讓其他步驟照跑。"""
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            rows = cur.fetchall()
            cur.close()
            return rows, None
        except Exception as e:
            print(f"❌ check-inst [{label}] 失敗: {e}")
            return [], f"{type(e).__name__}: {e}"
        finally:
            release_db_connection(conn)

    lines = [f"代號 {code} 的法人歷史", "=" * 58, ""]
    errors = []

    all_rows, err = q(
        "SELECT DISTINCT trade_date FROM inst_history "
        "ORDER BY trade_date DESC LIMIT %s", (days,), "交易日清單")
    if err:
        errors.append(f"[交易日清單] {err}")
    all_dates = [r[0] for r in all_rows]

    rows, err = q(
        "SELECT trade_date, foreign_net_lots, trust_net_lots, "
        "dealer_net_lots, total_net_lots FROM inst_history "
        "WHERE code = %s ORDER BY trade_date DESC LIMIT %s",
        (code, days), "個股明細")
    if err:
        errors.append(f"[個股明細] {err}")

    counts = {}
    if all_dates:
        cnt_rows, err = q(
            "SELECT trade_date, COUNT(*) FROM inst_history "
            "WHERE trade_date >= %s GROUP BY trade_date",
            (all_dates[-1],), "每日檔數")
        if err:
            errors.append(f"[每日檔數] {err}")
        counts = dict(cnt_rows)

    if errors:
        lines.append("⚠️ 部分查詢失敗：")
        lines += [f"　{e}" for e in errors]
        lines.append("")

    if not all_dates:
        lines.append("資料庫裡還沒有任何法人歷史，收盤後會自動補上，也可到後台手動更新。")
        return plain_text_page(lines), 200

    lines.append(f"資料庫最近 {len(all_dates)} 個交易日："
                 f"{all_dates[0]} ~ {all_dates[-1]}")
    lines.append("")
    lines.append("日期          外資    投信    自營    合計   全市場  10日窗")
    lines.append("-" * 58)

    win10 = set(all_dates[:10])
    have = {r[0] for r in rows}
    sums = [0, 0, 0, 0]
    for d, f, t, dl, tot in rows:
        f, t, dl, tot = (f or 0), (t or 0), (dl or 0), (tot or 0)
        n = counts.get(d, 0)
        thin = " <少" if 0 < n < 1500 else ""
        if d in win10:
            sums[0] += f; sums[1] += t; sums[2] += dl; sums[3] += tot
        lines.append(f"{d}  {f:>7,} {t:>7,} {dl:>7,} {tot:>7,}  {n:>6,}{thin}"
                     f"   {'Y' if d in win10 else ''}")

    lines += ["-" * 58,
              f"10日窗加總　外資 {sums[0]:+,}　投信 {sums[1]:+,}　"
              f"自營 {sums[2]:+,}　合計 {sums[3]:+,}",
              ""]

    missing = [d for d in all_dates[:10] if d not in have]
    if missing:
        lines.append(f"⚠️ 窗內有 {len(missing)} 天缺這檔的紀錄："
                     + "、".join(str(d) for d in missing))
    else:
        lines.append("窗內每一天都有這檔的紀錄")

    # 交易日連續性檢查：資料庫少了某一天時，10 日窗會悄悄往前多抓一天，
    # 數字照樣算得出來也看起來合理，只有跟外部資料對帳才會發現。
    gaps = []
    for i in range(len(all_dates) - 1):
        delta = (all_dates[i] - all_dates[i + 1]).days
        if delta > 4:      # 跨週末最多 3 天，超過代表中間漏了交易日
            gaps.append(f"{all_dates[i + 1]} → {all_dates[i]}（相隔 {delta} 天）")
    if gaps:
        lines += ["", "⚠️ 日期序列有異常間隔，可能漏抓了交易日："]
        lines += [f"　{g}" for g in gaps]
        lines.append("　用 /backfill?days=5&offset=N 回補")

    thin_days = [d for d in all_dates[:10] if 0 < counts.get(d, 0) < 1500]
    if thin_days:
        lines += ["", "⚠️ 以下日期全市場檔數偏少，可能只存到單一市場："]
        lines += [f"　{d}　{counts.get(d, 0):,} 檔" for d in thin_days]

    return plain_text_page(lines), 200


@app.route("/check-industry", methods=["POST", "GET"])
def check_industry():
    """列出每個產業別代碼＋對照名稱＋3家範例公司，用來人工確認對照表正確。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT code, name, industry FROM stock_info ORDER BY industry, code")
        rows = cursor.fetchall()
        cursor.close()
    except Exception as e:
        return f"查詢失敗: {e}", 500
    finally:
        release_db_connection(conn)

    grouped = {}
    for code, name, ind in rows:
        grouped.setdefault(ind, []).append(f"{name}({code})")

    lines = []
    for ind in sorted(grouped):
        samples = "、".join(grouped[ind][:3])
        lines.append(f"{ind} = {industry_name(ind)}　共{len(grouped[ind])}檔　例：{samples}")

    return "產業別對照確認\n\n" + "\n".join(lines), 200


@app.route("/backfill", methods=["POST", "GET"])
def backfill_t86():
    """
    回補過去的 T86 歷史資料。
    用法：/backfill?token=你的CRON_SECRET&days=10&offset=0
      days   一次回補幾天（預設 10，上限 15，避免 Render timeout）
      offset 從幾天前開始往回算（第一次 0，第二次 10，第三次 20...）
    重複回補同一天不會產生重複資料。
    """
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    try:
        days = min(int(request.args.get("days", 5)), 15)
        offset = int(request.args.get("offset", 0))
    except ValueError:
        return "參數錯誤：days 與 offset 必須是數字", 400

    saved, skipped = [], []
    for i in range(offset, offset + days):
        query_date = (taiwan_now() - timedelta(days=i)).strftime("%Y%m%d")
        data = _fetch_t86_for_date(query_date)
        if data:
            save_t86_history(query_date, data)
            saved.append(f"{query_date}({len(data)})")
        else:
            skipped.append(query_date)
        time.sleep(1.2)  # 禮貌等待，避免被 TWSE 擋

    total_days = get_history_days_count()
    return (
        f"回補完成\n"
        f"成功：{len(saved)} 天 → {', '.join(saved) if saved else '無'}\n"
        f"無資料（假日或未公布）：{len(skipped)} 天 → {', '.join(skipped) if skipped else '無'}\n"
        f"目前資料庫累積：{total_days} 個交易日\n"
        f"下一批請用 offset={offset + days}"
    ), 200


# 會跑比較久的指令，送出後先叫載入動畫
SLOW_COMMANDS = {
    "籌碼", "籌碼超人", "認養",
    "自選", "WATCHLIST", "健檢", "自選健檢",
    "盤前", "早安", "解盤", "盤後解盤", "盤後", "新聞", "自選新聞",
}


def start_loading_animation(user_id, seconds=60, max_attempts=3, timeout=(2.0, 5.0)):
    """可靠啟動 LINE 官方原生 Loading。

    V91 修正：V90 只有一次 1.5 秒請求，API 若瞬時網路延遲就會
    靜默失敗，使用者便完全看不到動畫。這裡改成短重試 + 明確記錄。
    LINE 官方允許 5~60 秒，且重複呼叫會延長目前 Loading 的剩餘時間。
    """
    token = (os.environ.get("LINE_CHANNEL_ACCESS_TOKEN") or "").strip()
    chat_id = _line_chat_id(user_id) or ""
    if not token:
        print("❌ LINE Loading 無法啟動：LINE_CHANNEL_ACCESS_TOKEN 未設定")
        return False
    if not chat_id:
        print("❌ LINE Loading 無法啟動：chatId 為空")
        return False

    loading_seconds = min(60, max(5, int(seconds) // 5 * 5))
    url = "https://api.line.me/v2/bot/chat/loading/start"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {"chatId": chat_id, "loadingSeconds": loading_seconds}

    try:
        attempts = max(1, min(3, int(max_attempts)))
    except (TypeError, ValueError):
        attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if r.status_code in (200, 202):
                print(f"✅ LINE Loading 已啟動 {chat_id[-6:]} ({loading_seconds}s, attempt={attempt})")
                return True
            print(f"⚠️ LINE Loading 回應 {r.status_code} attempt={attempt}: {r.text[:500]}")
        except Exception as e:
            print(f"⚠️ LINE Loading 連線失敗 attempt={attempt} {chat_id[-6:]}: {type(e).__name__}: {e}")
        if attempt < attempts:
            time.sleep(0.35 * attempt)
    return False


def build_quick_reply():
    """輸入框上方的快捷列，跟著最新一則訊息；和選單卡同一組，不必往回捲。"""
    return QuickReply(items=[
        QuickReplyButton(action=MessageAction(label=label, text=label))
        for label in ("持股", "自選", "雷達", "籌碼", "波段", "盤前", "解盤", "新聞", "行事曆", "網頁", "選單")
    ])


def build_anomaly_limit_quick_reply(user_index):
    """管理員查看某位使用者額度後，提供常用額度按鈕，避免只能手打指令。"""
    values = [0, 3, 5, 10, 20, 30, 50]
    return QuickReply(items=[
        QuickReplyButton(action=MessageAction(
            label=f"{v}則", text=f"異常上限 {user_index} {v}"))
        for v in values
    ])


def build_admin_quick_reply():
    items = [
        ("使用者名單", "使用者名單"),
        ("⚡ 異常額度", "異常額度"),
        ("🔕 靜音管理", "靜音管理"),
        ("今日活躍", "今日活躍"),
        ("沉睡使用者", "沉睡使用者"),
        ("功能統計", "功能統計"),
        ("可能流失", "流失"),
        ("回管理中心", "管理"),
    ]
    return QuickReply(items=[
        QuickReplyButton(action=MessageAction(label=label, text=text))
        for label, text in items
    ])


def build_menu_flex(user_id, base_url=None):
    """選單卡：一格一個指令，按了就查；最下面進網頁。"""
    root = public_web_base_url(base_url)
    return _line_card("台股 BOT 選單", line_cards.menu(
        LINE_MENU, lambda name: f"{root}/static/line-icons/{name}.png", _line_full_web_url(user_id, base_url, "/web/portfolio"),
        _line_full_web_url(user_id, base_url, "/web/admin") if is_admin(user_id) else None))


from shell_styles import (
    BASE_CSS, GLOBAL_VISUAL_CSS, STOCKBOT_V2_TEMPLATE_CSS, USER_UI_THEME_CSS, VISUAL_ONLY_POLISH_CSS,
    WORKBENCH_COMPACT_CSS, WORKBENCH_CSS, WORKBENCH_TOUCH_CSS,
)

from static_pages import NEED_LOGIN_HTML, PUSH_SETTINGS_CARD_HTML, RETIRED_LINK_HTML, WEB_OFFLINE_HTML


# ── 濫用防護 ──
# 開放給不特定人使用後，沒有任何限制的話，一個人寫腳本狂打「黑馬」
# 就能把 Render 的運算額度與 Yahoo 的請求配額吃光，其他人全部受影響。
#
# 用記憶體計數而非資料庫：這只是擋住明顯的濫用，不需要跨重啟精準持久化，
# 而且每次請求都去查一次資料庫本身就是額外負擔。
# Render 重啟後計數歸零是可接受的——重啟不是常態。
_rate_buckets = {}
RATE_LIMITS = {
    # 動作類型: (時間窗秒數, 該窗內最多幾次)
    "heavy": (60, 6),     # 黑馬、雷達、選股台這類要掃上百檔的
    "normal": (60, 20),   # 一般查詢
}


def rate_limit_ok(key, kind="normal"):
    """
    回傳是否放行。超過就擋下，並回傳還要等幾秒。
    回傳 (是否放行, 還需等待秒數)
    """
    window, limit = RATE_LIMITS.get(kind, RATE_LIMITS["normal"])
    now = time.time()
    bucket = _rate_buckets.setdefault((key, kind), [])

    # 清掉時間窗外的紀錄。順便控制記憶體：只留窗內的時間戳
    bucket[:] = [t for t in bucket if now - t < window]
    if len(bucket) >= limit:
        return False, int(window - (now - bucket[0])) + 1
    bucket.append(now)

    # 定期清掉完全沒有活動的 key，避免長期累積
    if len(_rate_buckets) > 5000:
        for k in [k for k, v in _rate_buckets.items() if not v]:
            _rate_buckets.pop(k, None)
    return True, 0


HEAVY_COMMANDS = {"黑馬", "選股", "轉折", "雷達", "籌碼", "籌碼超人", "認養", "盤前", "早安"}


from asset_versions import ACTIVE_ETF_CSS_VERSION


@app.route("/assets/workbench-route.css")
def workbench_route_css():
    response = make_response(WORKBENCH_ROUTE_CSS)
    response.headers["Content-Type"] = "text/css; charset=utf-8"
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


from push_pages import (
    _admin_app_installs, _push_json, _push_monthly_news, _push_swing_news, _same_origin_json_post,
    _swing_push_users, _web_push_event_prefs,
)


from site_switches import (
    _admin_feature_block, _admin_feature_enabled, _admin_feature_flags, _maintenance_state,
    _parse_admin_datetime, _set_admin_feature_flag, _set_maintenance,
)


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


def _line_big_calendar_flex(user_id=None, base_url=None):
    """行事曆卡：從這週一開始兩週，加上接下來的大事；整個月在網頁。"""
    today = taiwan_today()
    events = _my_calendar_events(user_id, today, today + timedelta(days=45))
    busy, monday = {event["day"] for event in events}, today - timedelta(days=today.weekday())
    days = [monday + timedelta(days=n) for n in range(14)]
    strip = [(day.day, _twse_calendar_day_info(day)["open"], day in busy, day == today) for day in days]
    rows = [(f"{event['day'].month}/{event['day'].day}", event["time"], event["title"]) for event in events[:6]]
    return _line_card("接下來的大事：" + ("、".join(f"{day} {title}" for day, _, title in rows[:3]) or "最近沒有"), line_cards.calendar(
        strip, rows, user_id and _line_full_web_url(user_id, base_url, "/web/calendar")))

import install_images
install_images.register(app)


@app.before_request
def _enforce_web_maintenance():
    path=request.path or ""
    if not path.startswith("/web") or path in ("/web/login","/web/maintenance"): return None
    uid=current_web_user()
    if uid and is_admin(uid): return None
    state=_maintenance_state()
    if not state.get("active"): return None
    if path.startswith("/web/api/") or request.args.get("fragment")=="1":
        return make_response(json.dumps({"maintenance":True,"state":state},ensure_ascii=False),503,{"Content-Type":"application/json; charset=utf-8","Retry-After":"60"})
    return redirect("/web/maintenance")


@app.route("/web")
@web_login_required
def web_home(uid):
    # 網頁預設入口固定進入「今日」；沒有持股時，今日頁仍會提供新增持股入口。
    return redirect("/web/portfolio")


@app.route("/web/premarket")
@web_login_required
def web_premarket(uid):
    """顯示最近可用盤前批次的完整資料；沒有快照時清楚呈現資料狀態。"""
    try:
        data = build_today_change_web_data(uid)
    except Exception as exc:
        # 完整變化頁不能因單一使用者快照、舊資料庫欄位或外部資料
        # 暫時失敗而回 500；保留可讀狀態頁，並把真正例外留在 Render Logs。
        print(f"❌ 盤前完整變化頁載入失敗（uid={uid}）：{exc}")
        requested_date = taiwan_today()
        data = {
            "date": requested_date.isoformat(),
            "requested_date": requested_date.isoformat(),
            "is_weekend": requested_date.weekday() >= 5,
            "snapshot": None,
            "events": [],
            "state": {
                "title": "盤前資料暫時無法載入",
                "detail": "完整資料整理遇到暫時性問題，請稍後重新整理；目前不顯示推測訊號。",
            },
            "load_error": True,
        }
    if not isinstance(data, dict):
        print(f"❌ 盤前完整變化頁資料型別異常（uid={uid}）：{type(data).__name__}")
        requested_date = taiwan_today()
        data = {
            "date": requested_date.isoformat(),
            "requested_date": requested_date.isoformat(),
            "is_weekend": requested_date.weekday() >= 5,
            "snapshot": None,
            "events": [],
            "state": {"title": "盤前資料暫時無法載入",
                      "detail": "完整資料格式暫時無法辨識，請稍後重新整理；目前不顯示推測訊號。"},
            "load_error": True,
        }
    snapshot = data.get("snapshot") if isinstance(data.get("snapshot"), dict) else None
    if snapshot:
        snapshot = dict(snapshot)
        snapshot["blackhorse"] = _premarket_record_list(snapshot.get("blackhorse"))
        snapshot["radar"] = _premarket_record_list(snapshot.get("radar"))
        snapshot["market"] = _premarket_json_value(snapshot.get("market"), "dict")
        snapshot["news"] = _premarket_record_list(snapshot.get("news"))
        snapshot["institutional"] = _premarket_record_map(snapshot.get("institutional"))
        market_view = snapshot["market"]
        try:
            live_night = fetch_taifex_night_summary()
            expected_night = _latest_taifex_night_data_date(taiwan_today())
            live_date = None
            if isinstance(live_night, dict) and live_night.get("date"):
                live_date = date.fromisoformat(str(live_night["date"]).replace("/", "-")[:10])
            # 先移除舊夜盤欄位；若官方尚未更新，卡片會明示暫缺，絕不繼續顯示過期數字。
            for key in ("taiex_night_close", "taiex_night_diff", "taiex_night_pct", "taiex_night_date", "taiex_night_contract"):
                market_view.pop(key, None)
            if live_date == expected_night:
                for source_key, target_key in (("close", "taiex_night_close"), ("diff", "taiex_night_diff"),
                                               ("pct", "taiex_night_pct"), ("date", "taiex_night_date"),
                                               ("contract", "taiex_night_contract")):
                    value = live_night.get(source_key)
                    if value not in (None, ""):
                        market_view[target_key] = value
        except Exception as exc:
            print(f"⚠️ 盤前頁夜盤即時核對失敗，已隱藏舊夜盤值：{exc}")
            for key in ("taiex_night_close", "taiex_night_diff", "taiex_night_pct", "taiex_night_date", "taiex_night_contract"):
                market_view.pop(key, None)
    state = data.get("state") if isinstance(data.get("state"), dict) else {}
    event_source = data.get("events")
    events = [event for event in event_source
              if isinstance(event, dict)] if isinstance(event_source, (list, tuple)) else []
    esc = html.escape

    category_labels = {
        "blackhorse": "黑馬", "radar": "雷達", "breakout": "突破／跌破",
        "institutional": "法人", "market": "大盤／美股", "news": "新聞",
        "watchlist": "自選股", "watchlist_position": "自選股位階"
    }

    def text(value, fallback="尚無資料"):
        return esc(str(value)) if value not in (None, "", []) else fallback

    def pct_text(value):
        if value is None:
            return "尚無資料"
        try:
            number = float(value)
            color = "#B52F2F" if number > 0 else ("#087A4B" if number < 0 else "#767D85")
            return f'<span style="color:{color};font-weight:700">{number:+.2f}%</span>'
        except (TypeError, ValueError):
            return text(value)

    all_rows = []
    market_cards = []
    market_items = []
    for event in events:
        severity = str(event.get("severity") or "C").strip().upper()
        severity = severity if severity in CHANGE_LEVEL else "C"
        severity_label = LEVEL_LABEL.get(severity, "一般變化")
        category = category_labels.get(event.get("category"), event.get("category") or "其他")
        evidence_text = _format_premarket_event_evidence(event)
        all_rows.append(
            f'<article class="premarket-event-card severity-{severity}">'
            f'<div class="premarket-event-head">'
            f'<span class="premarket-event-severity">{text(severity)}・{esc(severity_label)}</span>'
            f'<span class="premarket-event-category">{text(category)}</span></div>'
            f'<h3>{text(event.get("title"))}</h3>'
            f'<p>{text(event.get("detail"))}</p>'
            f'<details><summary>查看比較依據</summary>'
            f'<div class="premarket-evidence">{text(evidence_text)}</div></details>'
            f'</article>'
        )
    if not all_rows:
        empty_events = ("目前尚未建立盤前事件資料。" if not snapshot else
                        (state.get("title") or "今日沒有符合條件的新事件。"))
        all_rows.append(f'<div class="premarket-events-empty">{text(empty_events)}</div>')
    rows = all_rows[:3]
    extra_rows = all_rows[3:]
    event_list_html = ''.join(rows)
    if extra_rows:
        event_list_html += (
            f'<details class="premarket-more-events">'
            f'<summary>查看其餘 {len(extra_rows)} 個變化</summary>'
            f'<div class="premarket-event-list premarket-event-list-extra">'
            f'{"".join(extra_rows)}</div></details>'
        )

    display_date = data.get("date")
    requested_date = data.get("requested_date")
    state_title = state.get("title") or ("盤前資料已載入" if snapshot else "盤前資料尚未建立")
    state_detail = state.get("detail") or ("以下內容來自最近可用的真實盤前資料。" if snapshot else
                                             "完成盤後資料更新與變化偵測後，這裡會顯示完整內容。")
    if data.get("is_weekend") and snapshot:
        state_detail = f"目前是週末，以下顯示最近可用的盤前批次；{state_detail}"
    status_color = "#9A3A30" if data.get("load_error") else ("#6E5228" if snapshot else "#767D85")

    meta = (f'<div class="premarket-meta">盤前顯示日：<b>{text(display_date)}</b>'
            f'　資料來源日：<b>{text(snapshot.get("source_date") if snapshot else None)}</b>'
            f'　前一交易日：<b>{text(snapshot.get("previous_trade_date") if snapshot else None)}</b></div>')

    if snapshot:
        blackhorse = snapshot.get("blackhorse") or []
        blackhorse_items = []
        for item in blackhorse[:5]:
            score = item.get("score")
            score_text = f"分數 {score}" if score is not None else "分數尚無資料"
            extra = item.get("breakout") or ""
            blackhorse_items.append(
                f'<div class="premarket-row"><b>#{text(item.get("rank"))} {text(item.get("name"))} '
                f'<small>({text(item.get("code"))})</small></b><span>{esc(score_text)}'
                f'{"　" + esc(str(extra)) if extra else ""}</span></div>')
        radar = snapshot.get("radar") or []
        radar_items = []
        for item in radar[:8]:
            extra = item.get("breakout") or "雷達訊號"
            radar_items.append(
                f'<div class="premarket-row"><b>{text(item.get("name"))} '
                f'<small>({text(item.get("code"))})</small></b><span>{text(extra)}</span></div>')
        market_definitions = [
            ("taiex", "台股大盤", "TAIEX", "taiex_close", "taiex_diff", "taiex_pct", "收盤"),
            ("taiex_night", "台指期夜盤", "TX 近月", "taiex_night_close", "taiex_night_diff", "taiex_night_pct", "盤後"),
            ("^DJI", "道瓊", "^DJI", "^DJI_close", "^DJI_diff", "^DJI_pct", "收盤"),
            ("^IXIC", "那斯達克", "^IXIC", "^IXIC_close", "^IXIC_diff", "^IXIC_pct", "收盤"),
            ("^GSPC", "S&P 500", "^GSPC", "^GSPC_close", "^GSPC_diff", "^GSPC_pct", "收盤"),
            ("^SOX", "費城半導體", "^SOX", "^SOX_close", "^SOX_diff", "^SOX_pct", "收盤"),
            ("MU", "美光 MU", "MU", "MU_close", "MU_diff", "MU_pct", "收盤"),
            ("LITE", "Lumentum LITE", "LITE", "LITE_close", "LITE_diff", "LITE_pct", "收盤"),
        ]
        market_data = snapshot.get("market") or {}
        night_date_text = market_data.get("taiex_night_date")
        night_fresh = False
        if night_date_text:
            try:
                night_date = date.fromisoformat(str(night_date_text).replace("/", "-")[:10])
                today = taiwan_today()
                night_fresh = night_date == _latest_taifex_night_data_date(today)
            except (TypeError, ValueError):
                night_fresh = False
        for _key, label, symbol, close_key, diff_key, pct_key, period_label in market_definitions:
            close = market_data.get(close_key)
            diff = market_data.get(diff_key)
            pct = market_data.get(pct_key)
            if _key == "taiex_night" and not night_fresh:
                close = diff = pct = None
            # 夜盤是使用者指定的固定市場欄位；即使官方資料暫時未更新，
            # 也要保留卡片並明確顯示資料不足，不能讓使用者誤以為功能消失。
            if close is None and diff is None and pct is None and _key != "taiex_night":
                continue
            try:
                close_text = f"{float(close):,.2f}" if close is not None else "收盤點位尚無資料"
            except (TypeError, ValueError):
                close_text = esc(str(close)) if close not in (None, "") else "收盤點位尚無資料"
            if diff is not None:
                try:
                    diff_num = float(diff)
                    diff_color = "#B52F2F" if diff_num > 0 else ("#087A4B" if diff_num < 0 else "#767D85")
                    diff_text = f'<span style="color:{diff_color};font-weight:700">{diff_num:+,.2f}</span>'
                except (TypeError, ValueError):
                    diff_text = esc(str(diff))
            else:
                diff_text = "—"
            pct_html = pct_text(pct) if pct is not None else '<span style="color:#767D85">尚無漲跌幅</span>'
            movement = f'{diff_text}　{pct_html}'
            display_symbol = symbol
            display_period_label = period_label
            if _key == "taiex_night":
                if night_fresh:
                    display_symbol = str(market_data.get("taiex_night_contract") or "TX 近月")
                    display_period_label = f"盤後資料日 {night_date_text}"
                else:
                    display_symbol = "TX 近月"
                    display_period_label = "官方資料暫缺"
            market_cards.append(
                f'<div class="premarket-market-quote"><div class="premarket-market-label">'
                f'<b>{esc(label)}</b><small>{esc(display_symbol)}　{esc(display_period_label)}</small></div>'
                f'<div class="premarket-market-value"><strong>{close_text}</strong>'
                f'<span>{movement}</span></div></div>')
            market_items.append(
                f'<div class="premarket-metric"><span>{esc(label)}<small>（{esc(display_symbol)} {esc(display_period_label)}）</small></span>'
                f'<b>{close_text}<br>{movement}</b></div>')
        news_items = []
        for item in (snapshot.get("news") or [])[:5]:
            title = text(item.get("title"))
            source = f' <small>（{text(item.get("source"), "") }）</small>' if item.get("source") else ""
            uri = _valid_news_uri(item.get("link"))
            if uri:
                news_items.append(f'<div class="premarket-news"><a href="{esc(uri, quote=True)}" target="_blank" rel="noopener">{title}</a>{source}</div>')
            else:
                news_items.append(f'<div class="premarket-news">{title}{source}</div>')
        inst_items = []
        for code, item in list((snapshot.get("institutional") or {}).items())[:8]:
            name = item.get("name") or stock_display_name(code, fallback=code)
            net = item.get("total_net_lots")
            streak = item.get("streak")
            suffix = []
            if net is not None:
                suffix.append(              f"法人合計 {net:+,} 張")

            if streak is not None:
                suffix.append(f"連續 {streak} 日")
            inst_items.append(f'<div class="premarket-row"><b>{text(name)} '
                              f'<small>({text(code)})</small></b><span>{esc("　".join(suffix) or "已有法人資料")}</span></div>')

        def section(title, content, empty="尚無資料"):
            inner = content or f'<div class="premarket-empty">{esc(empty)}</div>'
            return f'<div class="premarket-section"><h3>{esc(title)}</h3>{inner}</div>'

        snapshot_sections = (
            section("🔥 黑馬前 5", "".join(blackhorse_items), "目前資料沒有黑馬資料") +
            section("🚨 雷達訊號", "".join(radar_items), "目前資料沒有雷達資料") +
            section("📰 相關新聞", "".join(news_items), "目前資料沒有新聞資料") +
            section("🏦 法人資料", "".join(inst_items), "目前資料沒有法人資料")
        )
    else:
        market_cards = []
        market_items = []
        meta = snapshot_sections = ""
        event_list_html = ""

    other_section = (f'<section class="card"><h2>其他盤前資料</h2>{snapshot_sections}</section>' if snapshot else "")
    body = f"""
    <style>
      .premarket-meta {{ color:#767D85; font-size:.92rem; line-height:1.8; margin:.5rem 0 1rem; }}
      .premarket-status {{ border-left:4px solid {status_color}; background:#F9F9FB; padding:14px 16px; margin:14px 0 18px; border-radius:10px; }}
      .premarket-status b {{ color:{status_color}; font-size:1.05rem; }}
      .premarket-status p {{ margin:.35rem 0 0; color:#5B6066; }}
      .premarket-section {{ margin:14px 0; padding:13px 14px; background:#FFFFFF; border:1px solid #E5E5EA; border-radius:11px; }}
      .premarket-section h3 {{ margin:0 0 9px; color:#6E5228; font-size:1rem; }}
      .premarket-row, .premarket-metric {{ display:flex; justify-content:space-between; gap:14px; padding:8px 0; border-top:1px solid #E5E5EA; line-height:1.55; }}
      .premarket-row:first-of-type, .premarket-metric:first-of-type {{ border-top:0; }}
      .premarket-row span, .premarket-metric span {{ color:#626970; text-align:right; }}
      .premarket-event-list {{ display:grid; gap:12px; margin-top:12px; }}
      .premarket-event-card {{ padding:14px 15px; border:1px solid #E5E5EA; border-left:4px solid #9A9A91; border-radius:12px; background:#FFF; overflow-wrap:anywhere; }}
      .premarket-event-card.severity-S {{ border-left-color:#9A3A30; background:#FFF9F7; }}
      .premarket-event-card.severity-A {{ border-left-color:#A6782C; background:#FFFCF5; }}
      .premarket-event-card.severity-B {{ border-left-color:#58735F; }}
      .premarket-event-card.severity-C {{ border-left-color:#9A9A91; }}
      .premarket-event-head {{ display:flex; align-items:center; justify-content:space-between; gap:10px; margin-bottom:7px; flex-wrap:wrap; }}
      .premarket-event-severity {{ font-weight:800; color:#6E5228; }}
      .premarket-event-category {{ color:#767D85; font-size:.9rem; }}
      .premarket-event-card h3 {{ margin:0; font-size:1.05rem; line-height:1.45; color:#252A2F; }}
      .premarket-event-card p {{ margin:7px 0 0; color:#545B61; line-height:1.65; }}
      .premarket-event-card details {{ margin-top:10px; border-top:1px solid #E5E5EA; padding-top:8px; }}
      .premarket-event-card summary {{ color:#6E5228; cursor:pointer; font-weight:700; }}
      .premarket-evidence {{ margin-top:8px; padding:9px 10px; border-radius:8px; background:#F9F9FB; color:#4F565C; line-height:1.65; white-space:pre-line; }}
      .premarket-events-empty {{ padding:15px; color:#767D85; line-height:1.7; background:#F9F9FB; border-radius:10px; }}
      .premarket-more-events {{ margin-top:12px; border-top:1px solid #E5E5EA; padding-top:10px; }}
      .premarket-more-events > summary {{ color:#6E5228; cursor:pointer; font-weight:800; padding:5px 0; }}
      .premarket-event-list-extra {{ margin-top:10px; }}
      .premarket-metric small {{ color:#8A8F94; font-weight:400; font-size:.78em; }}
      .premarket-row small {{ color:#8A8F94; font-weight:400; }}
      .premarket-market-grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:9px; margin-top:10px; }}
      .premarket-market-quote {{ display:flex; flex-direction:column; justify-content:space-between; gap:8px; padding:12px 11px; background:#FFFFFF; border:1px solid #E5E5EA; border-radius:10px; min-width:0; }}
      .premarket-market-label b {{ display:block; color:#30353A; font-size:.98rem; }}
      .premarket-market-label small {{ display:block; color:#8A8F94; font-size:.75rem; margin-top:2px; }}
      .premarket-market-value strong {{ display:block; color:#20252A; font-size:1.15rem; letter-spacing:.01em; white-space:nowrap; }}
      .premarket-market-value span {{ display:block; margin-top:4px; font-size:.82rem; white-space:nowrap; }}
      .premarket-market-empty {{ padding:12px 0; color:#767D85; line-height:1.7; }}
      @media(max-width:420px) {{ .premarket-market-grid {{ grid-template-columns:1fr; }} }}
      .premarket-news {{ padding:8px 0; border-top:1px solid #E5E5EA; line-height:1.6; }}
      .premarket-news:first-of-type {{ border-top:0; }}
      .premarket-news a {{ color:#4A5F7A; text-decoration:underline; }}
      .premarket-empty, .premarket-empty-state {{ color:#767D85; line-height:1.7; }}
      .premarket-market-note {{ color:#767D85; font-size:.84rem; line-height:1.6; margin:4px 0 0; }}
      .premarket-empty-state {{ padding:18px; background:#F9F9FB; border-radius:11px; }}
      .premarket-empty-state b {{ color:#6E5228; font-size:1.05rem; }}
      .premarket-empty-state p {{ margin:.55rem 0 0; }}
      .premarket-raw {{ margin-top:14px; }}
      /* V267：盤前頁不在第一張卡片前額外留白；LINE WebView 與 Safari 共用。 */
      .app-page-content:has(.premarket-market-card) {{ margin-top:0!important; padding-top:0!important; }}
      .app-page-content:has(.premarket-market-card) > .premarket-market-card {{ margin-top:0!important; }}
      .app-page-content:has(.premarket-market-card) > .premarket-market-card:first-child {{ transform:none!important; }}
      /* LINE WebView／iPhone：避免盤前長文字把欄位擠出畫面。 */
      .premarket-market-card,.premarket-section,.premarket-status,.premarket-event-card{{min-width:0;max-width:100%;}}
      .premarket-row,.premarket-metric{{min-width:0;align-items:flex-start;}}
      .premarket-row>b,.premarket-row>span,.premarket-metric>span,.premarket-metric>b{{min-width:0;overflow-wrap:anywhere;word-break:break-word;}}
      .premarket-event-card h3,.premarket-event-card p,.premarket-evidence,.premarket-news a{{overflow-wrap:anywhere;word-break:break-word;}}
      .premarket-market-grid{{grid-template-columns:repeat(2,minmax(0,1fr));}}
      @media(max-width:520px){{
        .premarket-market-grid{{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;}}
        .premarket-market-quote{{padding:10px 9px;gap:6px;}}
        .premarket-market-value strong{{font-size:clamp(1rem,4.2vw,1.15rem);white-space:normal;overflow-wrap:anywhere;}}
        .premarket-market-value span{{white-space:normal;overflow-wrap:anywhere;}}
        .premarket-row,.premarket-metric{{display:grid;grid-template-columns:minmax(0,1fr);gap:4px;}}
        .premarket-row span,.premarket-metric span{{text-align:left;}}
        .premarket-section{{padding:12px 11px;}}
        .premarket-event-card{{padding:12px;}}
      }}
      @media(max-width:360px){{.premarket-market-grid{{grid-template-columns:minmax(0,1fr)}}.premarket-market-quote{{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center}}.premarket-market-value{{text-align:right}}.premarket-market-value strong{{font-size:1rem}}
    </style>
    <section class="card premarket-market-card">
      <h2>📈 大盤／美股收盤</h2>
      <p class="premarket-market-note">先看最近可取得的真實收盤數字；紅色代表上漲，綠色代表下跌。</p>
      <div class="premarket-market-grid">{"".join(market_cards) if market_cards else '<div class="premarket-market-empty">目前沒有可顯示的大盤或美股收盤資料。</div>'}</div>
    </section>
    <section class="card">
      <h1>🔥 今日值得注意</h1>
      {meta}
      <div class="premarket-status"><b>{text(state_title)}</b><p>{text(state_detail)}</p></div>
      <div class="premarket-event-list">{event_list_html}</div>
    </section>
    {other_section}
    """
    try:
        body = _premarket_ma20_html(uid) + body
        return respond_page("盤前變化", body, "premarket")
    except Exception as exc:
        # route 的資料 fallback 之後仍可能遇到極舊快照或模板資料型別；
        # 不讓使用者看到 Flask 原生 500，並保留不含 token／資料內容的錯誤類型供 Logs 定位。
        print(f"❌ 盤前完整變化頁渲染失敗（uid={uid}，{type(exc).__name__}）：{exc}")
        if request.args.get("fragment") == "1":
            return make_response("PREMARKET_TEMPORARILY_UNAVAILABLE", 503,
                                 {"X-StockBot-Error": "premarket-render"})
        safe_body = ('<section class="card"><h1>盤前資料暫時無法顯示</h1>'
                     '<p>頁面整理遇到暫時性問題，資料沒有被推測或補造；請稍後重新整理。</p>'
                     '</section>')
        try:
            return render_page("盤前變化", safe_body, nav_active="premarket"), 503
        except Exception as fallback_exc:
            print(f"❌ 盤前安全頁渲染失敗（{type(fallback_exc).__name__}）：{fallback_exc}")
            return make_response(
                '<!doctype html><meta charset="utf-8"><title>盤前資料暫時無法顯示</title>'
                "<main><h1>盤前資料暫時無法顯示</h1>"
                "<p>請稍後重新整理；系統沒有自行補造市場資料。</p></main>", 503)



trade_journal.register(
    app, request=request, login_required=web_login_required, connect=lambda: get_db_connection(),
    release=lambda conn: release_db_connection(conn), today=taiwan_today, csrf_ok=valid_web_csrf,
    reply=lambda payload, status=200: _workbench_json_response(payload, status),
    name_of=lambda code: stock_display_name(code), bars=lambda code: _daily_bars().get(code), changed=_journal_changed)


from home_cards import (
    _HOME_WATCH_CACHE, _bar_rows, _fetch_recent_closes, _home_chips_placeholder, _home_watch_payload,
    _market_pulse_placeholder, _morning_bubble_placeholder, _morning_bubble_visible, _refresh_home_chips,
    _refresh_market_pulse,
)


from company_stores import (
    _COMPANY_EVENTS_CACHE, _STOCK_MARK_CACHE, _WB_KLINE_LOCK, _cached_stock_marks, _chip_store,
    _company_cached, _company_event_store, _exdiv_placeholder, _exdiv_schedule, _inst_rows, _issued_shares,
    _latest_close_day, _latest_close_rows, _recent_exright_codes,
)


from trade_fees import (
    DEFAULT_FEE_DISCOUNT, DEFAULT_MIN_FEE, TAX_RATE_ETF, TAX_RATE_STOCK, broker_fee, get_fee_settings,
    get_profile, is_etf,
)


from review_store import (
    _WORKBENCH_REVIEW_CACHE_SECONDS, _workbench_json_response, _workbench_review_snapshot_complete,
    build_workbench_review_payload, review_refresh_state,
)


from zone_notices import (
    _queue_zone_close, _zone_alerts_of, _zone_reach, _zone_said_today, _zone_sql, push_zone_alerts,
)


from trades_page import _queue_trim_signal


from account_pages import _moved_page, _purge_deleted_accounts


@app.route("/web/market", methods=["GET", "POST"])
@web_login_required
def web_market(uid):
    """看盤頁已由個股概況取代；舊書籤和舊通知裡的連結照樣能用。"""
    code = normalize_code(str(request.values.get("code") or request.values.get("q") or ""))
    args = {key: request.args[key] for key in ("t", "fragment") if request.args.get(key)}
    if _STOCK_CODE.fullmatch(code or ""):
        return redirect("/web/stock-analysis?" + urlencode({"code": code, **args}))
    return redirect("/web/stocks" + ("?" + urlencode(args) if args else ""))


@app.route("/web/chips")
@web_login_required
def web_chips(uid):
    """籌碼超人完整網頁版；LINE 按鈕與選股模式列都進這裡。"""
    if request.args.get("legacy") != "1":
        # 直接進入時由 web_login_required 統一顯示 Loader；fragment 則直接回
        # 工作台的「籌碼」內容，避免 fetch 跟著 redirect 後拿到整份 HTML。
        if wants_fragment():
            return preserve_web_token(inject_csrf_inputs(render_workbench_page("籌碼")))
        return redirect("/web/workbench?tab=籌碼")
    if not wants_fragment():
        return render_loading_shell(
            "籌碼超人", "screener",
            ["正在讀取法人資料…", "正在整理近十日資金方向…", "正在組裝完整籌碼分析…"],
            note="LINE 顯示快速摘要；網頁版提供完整五區法人資料與資料日期。",
            staged=False)
    result = build_chips_payload(allow_compute=False)
    if (result.get("payload") or {}).get("building"):
        _start_chips_background_refresh()
    # 籌碼超人是選股分析區的一員；從 LINE 進入也應亮「選股」，不亮「更多」。
    return respond_page("籌碼超人", render_chips_web_body(result), "screener")


from active_etf_pages import (
    ACTIVE_ETF_SYNC_JOB, _arm_shadow_schedule, _queue_active_etf_market_sync,
    _queue_etf_report_notice_seed, _queue_etf_research_bootstrap, _refresh_active_etf_after_close,
)


@app.route("/web/api/holdings-text")
@web_login_required
def web_holdings_text(uid):
    """持股頁「複製持股」要放進剪貼簿的文字。"""
    return build_holdings_text(uid, limit=None), 200, {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store"}


@app.route("/web/more")
@web_login_required
def web_more(uid):
    """一般使用者的工具、設定與說明：每列一個去處，不重複底部分頁已有的入口。"""
    def row(href, icon, title, hint, extra="", tint=""):
        return (f'<a class="mp-row{" mp-" + tint if tint else ""}" href="{href}"{extra}>'
                f'<svg class="mp-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="{icon}"/></svg>'
                f'<span class="mp-text"><b>{title}</b><small>{hint}</small></span>'
                '<svg class="mp-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></a>')

    def group(title, rows):
        return f'<div class="mp-group" role="group" aria-label="{title}"><h2>{title}</h2><div class="mp-list">{"".join(rows)}</div></div>'

    nav = ' data-app-nav="1"'
    theme_label = html.escape(WEB_UI_THEMES.get(get_web_ui_theme(uid), {}).get("label", ""))
    account = ('<a class="mp-account" href="/web/settings" data-app-nav="1">'
               '<span class="mp-avatar" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20a7.5 7.5 0 0 1 15 0"/></svg></span>'
               '<span class="mp-text"><b>我的帳號與設定</b>'
               f'<small>帳號、通知、外觀・目前風格 {theme_label or "預設"}</small></span>'
               '<svg class="mp-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></a>')
    # 底部只剩五格：排行榜、產業地圖放在最上面的「常用」。
    frequent = group("常用", [
        row("/web/leaderboard", "M4 19V9h4v10m4 0V4h4v15m4 0v-7h-4M2 21h20", "排行榜", "自己加入才列名，用暱稱比成績", nav, "amber"),
        row("/web/industry-map", "M3 4h7v7H3zm10 0h8v4h-8zm0 7h8v9h-8zM3 14h7v6H3z", "產業地圖", "哪些族群在漲、資金往哪去", nav, "teal"),
    ])
    tools = group("工具", [
        row("/web/trades", "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6", "交易紀錄", "買賣明細與已實現損益", nav, "slate"),
        row("/web/calendar", "M4 6h16v14H4zM4 10h16M8 3v4m8-4v4", "行事曆", "美國數據、休市日和你的除權息", nav, "rose"),
    ])
    help_rows = group("說明", [
        row("/web/install", "M7 2h10v20H7zM11 18h2", "加入主畫面", "像 App 一樣從桌面打開", ' data-mp-install="1"', "slate"),
        row("/web/portfolio?tour=1", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM15.5 8.5l-2 5-5 2 2-5z", "新手導覽", "一步一步認識各分頁", ' data-sb-tour-start="1"'),
        row("/web/leaderboard/history", "M8 4h8v5a4 4 0 0 1-8 0zM8 6H5a3 3 0 0 0 3 4m8-4h3a3 3 0 0 1-3 4M12 13v4m-4 4h8m-6-4h4", "排行榜歷史與規則", "月榜、賽季與計分方式"),
        row("/web/portfolio#sources", "M12 8c4.4 0 8-1.3 8-3s-3.6-3-8-3-8 1.3-8 3 3.6 3 8 3zM4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3", "資料來源", "行情、法人與 ETF 資料從哪來"),
    ])
    body = '<div class="mp-page">' + account + frequent + tools + help_rows
    import medals
    body = body.replace(account, account + medals.more_card(uid), 1)
    if is_admin(uid):
        body += group("管理員", [row("/web/admin", "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z", "管理員後台", "使用者、排程與資料狀態")])
    body += '</div><link rel="stylesheet" href="/static/more-page.css?v=4">'
    return respond_page("更多", body, nav_active="more")


@app.route("/web/watchlist")
@web_login_required
def web_watchlist_dashboard(uid):
    """名單儀表板拿掉了；自選股在個股概況。"""
    return _moved_page("/web/stocks")


def render_portfolio_fast_summary(uid):
    """今日首頁第一段：先顯示既有快照、事件與排名，並明確提示完整分析仍在整合。"""
    fast_started = time.monotonic()
    snapshot_date = _premarket_display_date(taiwan_today())
    context = _get_daily_home_context(uid, snapshot_date, position_codes)
    context_done = time.monotonic()
    snapshot = context.get("snapshot") or {}
    timeline = context.get("timeline") or {}
    events = (timeline.get("new", []) + timeline.get("ongoing", []))[:3]
    signal_state = _daily_signal_state(snapshot, timeline)

    if events:
        event_html = "".join(
            f'''<div class="daily-fast-event">
              <span class="daily-fast-number">{idx}</span>
              <div><b>{html.escape(str(event.get("title", "")))}</b>
              <div class="daily-fast-detail">{html.escape(str(event.get("detail", "")))}</div></div>
            </div>'''
            for idx, event in enumerate(events, 1)
        )
    else:
        icon = "🕘" if signal_state["kind"] == "not_updated" else (
            "📌" if signal_state["kind"] == "baseline" else "😴")
        event_html = (f'<div class="daily-fast-empty"><b>{icon} '
                      f'{html.escape(signal_state["title"])}</b><br>'
                      f'<span>{html.escape(signal_state["detail"])}</span></div>')

    market = snapshot.get("market") or {}
    intraday_window = _is_taiwan_intraday_window()
    # 完整首頁允許等待官方即時指數，避免首屏先顯示舊快照或「資料尚未更新」。
    intraday_taiex = (fetch_taiex_intraday(force_refresh=True, stale_while_revalidate=False)
                      if intraday_window else None)
    if _taiwan_post_close():
        # 先行摘要不能因為每日快照較早用 Yahoo 日K 擷取，而在收盤後顯示
        # 盤中最後一筆；完整首頁與先行摘要均以同一個官方正式收盤口徑重取。
        close_taiex = fetch_taiex_summary() or {}
        if _market_date_matches(close_taiex.get("date"), snapshot_date):
            try:
                taiex_pct = float(close_taiex.get("pct"))
            except (TypeError, ValueError):
                taiex_pct = None
            taiex_note = (f"{close_taiex.get('source')}・更新 {close_taiex.get('updated_at')}"
                          if close_taiex.get("updated_at") else
                          f"{close_taiex.get('source') or '正式收盤資料'} {close_taiex.get('date')}")
        else:
            taiex_pct = None
            taiex_note = "大盤正式收盤資料尚未確認，未使用資料"
    elif intraday_window:
        taiex_pct = intraday_taiex.get("pct") if intraday_taiex else None
        taiex_note = (f"即時 TAIEX・更新 {intraday_taiex.get('updated_at')}"
                      if intraday_taiex else "即時 TAIEX 暫時無法取得；未使用日K資料")
    else:
        taiex_pct = (market.get("taiex_pct")
                     if _market_date_matches(market.get("taiex_date"), snapshot_date) else None)
        taiex_note = (f"收盤日K {market.get('taiex_date')}"
                      if taiex_pct is not None else "收盤大盤資料尚未更新")
    # 美股指數優先用單獨更新的那份：盤前快照是前一晚 18:xx 建立的，
    # 裡面的美股其實是「再前一晚」收盤，早上打開首頁就會看到前天的數字。
    us_override = get_us_indices_override()

    def us_value(symbol):
        v = us_override.get(f"{symbol}_pct")
        return v if v is not None else market.get(f"{symbol}_pct")

    def us_note(symbol):
        """美股指數的資料日。標不出來時明說，不要用「既有收盤資料」含混帶過。"""
        day = us_override.get(f"{symbol}_date") or market.get(f"{symbol}_date")
        return f"美股收盤 {day}" if day else "既有收盤資料（日期未標示）"

    # 除權提示：使用者打開就是首頁，提示放這裡才看得到；
    # 但套用要在持股頁做，那裡才有完整的股數與成本可以對照。
    exright_banner = ""
    try:
        ignored = get_exright_ignored(uid)
        # fast 摘要刻意不抓報價（那是它快的原因），所以這裡用持股頁
        # 最近一次偵測的結果。沒有結果就不提示——寧可晚一步提醒，
        # 也不要為了首頁的一行字讓整頁多等好幾秒。
        cached = _load_shared_data_snapshot(_exright_cache_key(uid)) or {}
        payload = cached.get("payload") if isinstance(cached, dict) else None
        pending = [x for x in (payload or {}).get("items", [])
                   if abs((ignored.get(x.get("code")) or 0)
                          - float(x.get("ratio") or 0)) > 0.001]
        if pending:
            names = "、".join(
                f"{html.escape(str(x['name']))}（{html.escape(str(x['code']))}）"
                for x in pending[:3])
            more = f" 等 {len(pending)} 檔" if len(pending) > 3 else ""
            exright_banner = f"""
<div class="home-exright">
  <b>⚠️ 偵測到 {names}{more} 可能已除權</b>
  <p>股價已下跌但股數尚未更新，目前損益會顯示成大幅虧損。
     到持股頁對照券商數字後即可修正。</p>
  <a class="home-exright-go" href="/web/positions">去處理</a>
</div>"""
    except Exception as exc:
        print(f"⚠️ 首頁除權提示失敗: {exc}")

    market_items = [("大盤", taiex_pct, taiex_note),
                    ("道瓊", us_value("^DJI"), us_note("^DJI")),
                    ("那斯達克", us_value("^IXIC"), us_note("^IXIC")),
                    ("費城半導體", us_value("^SOX"), us_note("^SOX"))]
    market_html = "".join(
        f'<span>{label}<b>{fmt_pct(value) if value is not None else "資料尚未更新"}</b><small>{html.escape(note)}</small></span>'
        for label, value, note in market_items
    )

    fast_quote_text = html.escape(_homepage_quote_for(snapshot_date))
    rank_status = get_fast_rank_summary(uid)
    print("⏱️ 今日首頁 fast：快照＋事件 %.0fms、排名 %.0fms、合計 %.0fms" % (
        (context_done - fast_started) * 1000,
        (time.monotonic() - context_done) * 1000,
        (time.monotonic() - fast_started) * 1000))
    rank_html = []
    for board in ("short", "long"):
        status = rank_status[board]
        if status.get("rank") is None:
            value = "尚未上榜"
            note = "累積有效紀錄後開始顯示"
        elif status.get("delta") is None:
            value = f'#{status["rank"]}'
            note = "等待前一日排名紀錄"
        elif status.get("direction") == "up":
            value = f'#{status["rank"]}　<span class="up">↑ {status["delta"]} 名</span>'
            note = f'昨日 #{status["previous"]}'
        elif status.get("direction") == "down":
            value = f'#{status["rank"]}　<span class="down">↓ {abs(status["delta"])} 名</span>'
            note = f'昨日 #{status["previous"]}'
        else:
            value = f'#{status["rank"]}　<span class="flat">— 無變化</span>'
            note = f'昨日 #{status["previous"]}'
        rank_html.append(
            f'<div class="daily-fast-rank"><small>{html.escape(str(status["label"]))}</small>'
            f'<b>{value}</b><span>{note}</span></div>')

    return f'''<style>
.daily-fast-sync{{display:flex;gap:11px;align-items:flex-start;background:#F2F2F7;border:1px solid #D9C9A7;border-left:4px solid var(--brass);border-radius:12px;padding:14px 15px;margin:-4px 0 14px;box-shadow:0 3px 12px rgba(35,39,35,.05)}}.daily-fast-sync-dot{{width:10px;height:10px;margin-top:5px;border-radius:50%;background:var(--brass);box-shadow:0 0 0 4px rgba(139,105,52,.12);flex:none}}.daily-fast-sync b{{display:block;color:var(--ink);font-size:15px;line-height:1.35}}.daily-fast-sync-copy span{{display:block;margin-top:4px;color:var(--ink-soft);font-size:12px;line-height:1.65}}.daily-fast-hero{{background:linear-gradient(135deg,#F9F9FB,#e7ece8);padding:22px 18px 18px;margin:-8px -2px 14px;border-bottom:1px solid #d7d4ca}}.daily-fast-hero .eyebrow{{letter-spacing:.14em;color:var(--brass);font-size:11px}}.daily-fast-hero h1{{font-size:26px;line-height:1.25;margin:8px 0 14px}}.daily-fast-market{{display:flex;gap:8px;flex-wrap:wrap}}.daily-fast-market span{{background:rgba(255,255,255,.72);padding:8px 10px;border-radius:8px;font-size:12px}}.daily-fast-market b{{display:block;font-size:16px;margin-top:3px}}.daily-fast-market small{{display:block;margin-top:3px;color:var(--ink-soft);font-size:9px;line-height:1.35}}.daily-fast-card{{background:#fff;border:1px solid #E5E5EA;border-radius:12px;padding:15px;margin:12px 0;box-shadow:0 3px 14px rgba(35,39,35,.05)}}.daily-fast-title{{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:7px}}.daily-fast-title h2{{margin:0;font-size:19px}}.daily-fast-event{{display:flex;gap:10px;padding:11px 0;border-top:1px solid #eee}}.daily-fast-number{{background:var(--brass);color:#fff;border-radius:50%;width:22px;height:22px;text-align:center;line-height:22px;flex:none;font-size:12px}}.daily-fast-detail{{font-size:12.5px;color:var(--ink-soft);margin-top:3px}}.daily-fast-empty{{padding:11px 0;color:var(--ink-soft);font-size:13px}}.daily-fast-empty span{{font-size:12px}}.daily-fast-ranks{{display:grid;grid-template-columns:1fr;gap:0}}.daily-fast-rank{{background:transparent;border-bottom:1px solid #E5E5EA;border-radius:0;padding:9px 0}}.daily-fast-rank:last-child{{border-bottom:0}}.daily-fast-rank small,.daily-fast-rank>span{{display:block;color:var(--ink-soft);font-size:11px}}.daily-fast-rank b{{display:block;font-size:18px;margin:4px 0}}.daily-fast-panels{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:11px}}.daily-fast-panel{{min-width:0;padding:11px 10px;border:1px solid rgba(139,105,52,.24);border-radius:9px;background:rgba(255,255,255,.58)}}.daily-fast-panel-title{{display:flex;justify-content:space-between;align-items:center;gap:4px;padding-bottom:7px;border-bottom:1px solid rgba(139,105,52,.16)}}.daily-fast-panel-title b{{font-size:12px}}.daily-fast-panel-title a,.daily-fast-panel-title span{{font-size:8px;color:var(--brass);white-space:nowrap}}.daily-fast-index-row{{display:flex;justify-content:space-between;align-items:center;gap:4px;padding:8px 0;border-bottom:1px solid #E5E5EA}}.daily-fast-index-row:last-child{{border-bottom:0}}.daily-fast-index-row b{{font-size:10px}}.daily-fast-index-row span{{font-size:9px;text-align:right;white-space:nowrap}}.daily-fast-index-row strong{{display:block;font-size:10px;color:var(--ink)}}.daily-fast-index-row em{{font-style:normal;font-size:9px}}@media (max-width:640px){{.daily-fast-panels{{grid-template-columns:1fr}}}}.daily-fast-summary-stack{{display:block;margin-top:11px}}.daily-fast-rank-panel{{padding:10px 13px}}.daily-fast-rank-panel .daily-fast-panel-title{{padding-bottom:6px}}.daily-fast-rank-panel .daily-fast-ranks{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}}.daily-fast-rank-panel .daily-fast-rank{{border:0;padding:8px 0}}.daily-fast-rank-panel .daily-fast-rank b{{font-size:16px;margin:3px 0}}.daily-fast-quote{{display:flex;align-items:center;justify-content:center;gap:12px;margin-top:8px;padding:12px 13px;border:1px solid rgba(139,105,52,.22);border-radius:9px;background:#F9F9FB}}.daily-fast-quote strong{{color:var(--ink);font-family:"Kaiti TC","BiauKai","DFKai-SB","STKaiti","Noto Serif CJK TC","Noto Serif TC",serif;font-size:16px;font-weight:700;letter-spacing:.12em;line-height:1.5;text-align:center;white-space:nowrap}}@media (max-width:640px){{.daily-fast-rank-panel .daily-fast-ranks{{gap:6px}}.daily-fast-quote{{align-items:center;display:flex}}.daily-fast-quote strong{{display:block;margin-top:0;text-align:center;font-size:17px}}}}
.home-exright{{border:1px solid #D9C9A7;border-left:4px solid var(--brass);background:#FFFFFF;border-radius:10px;padding:13px 15px;margin:0 0 12px}}.home-exright b{{display:block;font-size:14.5px;line-height:1.4}}.home-exright p{{margin:5px 0 9px;color:var(--ink-soft);font-size:12px;line-height:1.6}}.home-exright-go{{display:inline-block;padding:7px 16px;background:var(--brass);color:#fff;border-radius:6px;font-size:13px;text-decoration:none}}
/* v14 首頁儀表板：建立「今天 → 市場 → 我的排名 → 事件」閱讀順序 */
.daily-fast-sync{background:#EEF5FB;border:1px solid #D6E5F2;border-left:3px solid #1769B0;border-radius:14px;padding:11px 14px;margin:-2px 0 12px;box-shadow:none}
.daily-fast-sync-dot{width:8px;height:8px;background:#1769B0;box-shadow:0 0 0 4px rgba(23,105,176,.10)}
.daily-fast-sync b{font-size:13px}.daily-fast-sync-copy span{font-size:11.5px}
.daily-fast-hero{position:relative;background:linear-gradient(145deg,#10243E 0%,#183A5D 62%,#1D4B73 100%);color:#fff;padding:25px 18px 18px;margin:-6px 0 13px;border:0;border-radius:18px;box-shadow:0 12px 28px rgba(16,36,62,.16);overflow:hidden}
.daily-fast-hero:after{content:"";position:absolute;width:180px;height:180px;right:-70px;top:-90px;border:1px solid rgba(255,255,255,.10);border-radius:50%;box-shadow:0 0 0 26px rgba(255,255,255,.025),0 0 0 52px rgba(255,255,255,.018)}
.daily-fast-hero .eyebrow{color:#AFC7DD;font-size:10px;letter-spacing:.18em}
.daily-fast-hero h1{position:relative;font-size:27px;letter-spacing:-.025em;margin:6px 0 4px;color:#fff;z-index:1}
.daily-fast-hero:before{content:"MARKET DASHBOARD";position:absolute;right:17px;top:17px;color:rgba(255,255,255,.38);font-size:8px;letter-spacing:.18em;z-index:1}
.daily-fast-market{position:relative;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;z-index:1}
.daily-fast-market span{background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.10);padding:9px 9px;border-radius:10px;font-size:10px;color:#BFD0DF;backdrop-filter:blur(5px)}
.daily-fast-market b{font-size:15px;color:#fff;margin-top:3px}.daily-fast-market small{color:#91A9BF;font-size:8px}
.daily-fast-card{border:1px solid #E0E7EE;border-radius:14px;padding:15px;margin:11px 0;box-shadow:var(--shadow-soft)}
.daily-fast-title{margin-bottom:8px}.daily-fast-title h2{font-size:17px;font-weight:750}
.daily-fast-event{padding:12px 0;border-top:1px solid #EDF1F5}.daily-fast-number{background:#1769B0}
.daily-fast-summary-stack{gap:10px}.daily-fast-panel{border:1px solid #E0E7EE!important;border-radius:14px!important;background:#fff!important;box-shadow:var(--shadow-soft)}
.daily-fast-rank-panel .daily-fast-panel-title{padding-bottom:8px}.daily-fast-rank-panel .daily-fast-ranks{gap:0}
.daily-fast-rank{padding:11px 4px!important;border-bottom:1px solid #EDF1F5!important}
.daily-fast-rank b{font-size:19px}.daily-fast-rank small{font-weight:650;color:#68798B}
.daily-fast-quote{border:1px solid #E0E7EE;background:#F8FAFC;box-shadow:none;border-radius:12px;padding:13px}
.daily-fast-quote strong{font-size:15px;letter-spacing:.08em}
.home-exright{border-color:#E2D5B9;border-left-color:#C79A45;background:#FFFCF5}
@media(max-width:640px){{.daily-fast-market{{grid-template-columns:repeat(2,minmax(0,1fr))}}.daily-fast-hero{{padding-top:23px}}.daily-fast-hero:before{{display:none}}.daily-fast-hero h1{{font-size:25px}}}}

/* V42: this is the ACTUAL first-screen hero. Use the supplied Taipei 101 photo directly. */
.daily-fast-hero{{position:relative!important;overflow:hidden!important;min-height:0!important;height:auto!important;padding:0!important;margin:0 -16px 14px!important;border-radius:0 0 22px 22px!important;background:#142B45!important;box-shadow:0 10px 28px rgba(20,39,58,.18)!important;color:#fff!important}}
.daily-fast-hero-photo{{display:block!important;width:100%!important;height:auto!important;aspect-ratio:1000 / 578!important;object-fit:cover!important;object-position:center center!important;background:#142B45!important}}
.daily-fast-hero-copy{{position:absolute!important;left:0!important;right:0!important;bottom:0!important;padding:76px 18px 16px!important;z-index:3!important;background:linear-gradient(180deg,rgba(9,25,43,0) 0%,rgba(9,25,43,.12) 20%,rgba(9,25,43,.82) 100%)!important}}
.daily-fast-hero-copy .eyebrow{{color:#DCEAF6!important;font-size:10px!important;letter-spacing:.18em!important}}
.daily-fast-hero-copy h1{{margin:5px 0 5px!important;font-size:27px!important;line-height:1.18!important;color:#fff!important;text-shadow:0 2px 10px rgba(0,0,0,.28)!important}}
.daily-fast-hero-copy .daily-fast-market{{margin-top:10px!important;grid-template-columns:repeat(4,minmax(0,1fr))!important}}
.daily-fast-hero-copy .daily-fast-market span{{background:rgba(255,255,255,.92)!important;color:#183450!important;backdrop-filter:blur(4px)!important}}
.daily-fast-hero-copy .daily-fast-market b{{color:#183450!important}}
.daily-fast-hero-copy .daily-fast-market small{{color:#65788B!important}}
.daily-fast-hero:before,.daily-fast-hero:after{{display:none!important}}
@media(max-width:640px){{.daily-fast-hero{{margin:0 -16px 12px!important;border-radius:0 0 18px 18px!important}}.daily-fast-hero-copy{{padding:70px 14px 13px!important}}.daily-fast-hero-copy h1{{font-size:25px!important}}.daily-fast-hero-copy .daily-fast-market{{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:6px!important}}.daily-fast-hero-copy .daily-fast-market span{{padding:7px 8px!important}}.daily-fast-hero-copy .daily-fast-market b{{font-size:14px!important}}}}
/* The full renderer used to append a second Hero after the detailed sections. */
.daily-home > .daily-hero{{display:none!important}}
</style>{exright_banner}<section class="daily-fast-sync" aria-live="polite">
  <span class="daily-fast-sync-dot" aria-hidden="true"></span>
  <div class="daily-fast-sync-copy"><b>系統正在跑・正在整合完整首頁</b>
    <span>這是先行摘要，不是完整首頁；即時持股、損益、貢獻／拖累與今日判讀完成後會自動補上。</span>
  </div>
</section>
<section class="daily-fast-hero" aria-label="台北 101 城市主視覺">
  <div class="daily-fast-finance-visual" aria-hidden="true">
    <div class="finance-grid"></div>
    <div class="finance-chart"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
    <div class="finance-line"></div>
    <div class="finance-watermark">TAIWAN MARKET</div>
  </div>
  <div class="daily-fast-hero-copy">
    <div class="eyebrow">TODAY · {snapshot_date.strftime('%Y / %m / %d')}</div>
    <h1>今天市場發生什麼？</h1>
    <div class="daily-fast-market">{market_html}</div>
  </div>
</section>
<div class="daily-fast-summary-stack"><section class="daily-fast-panel daily-fast-rank-panel"><div class="daily-fast-panel-title"><b>🏆 我的排名</b><a href="/web/leaderboard">查看完整榜單 →</a></div><div class="daily-fast-ranks">{"".join(rank_html)}</div></section><section class="daily-fast-quote"><strong>{fast_quote_text}</strong></section></div>'''


# ===== V291 首頁 v2：看盤軟體版型（無卡片、分隔線＋表格） =====

from home_assets import (
    _HOME_FEEDBACK_STYLE, _HOME_IMPACT_STYLE, _HV2_CSS, _HV2_CTRL_CSS, _HV2_JS, _HV2_NAV_CSS,
    _HV2_TREND_CSS,
)


CATEGORY_NOTE = {
    "電子": "成長型評分：營收年增 25＋估值(PEG) 25＋產業動能 20＋法人連續性 20＋籌碼技術 10。　",
    "傳產": "循環型評分：成長門檻放低(≥25% 即滿分)，估值改看股價淨值比與殖利率——"
            "景氣循環股在獲利高點時本益比最低，用 PE 判斷便宜容易買在最危險的位置。　",
    "金融": "不評分：金融股該看的 ROE、利差、逾放比在免費資料中沒有，"
            "硬給分數會讓人誤以為那個數字有意義，因此只列事實供判讀。　",
}


def _load_today_screener_score_changes(mode):
    """讀取今日同一標的最新一次分數變化；只供詳細頁顯示，不參與評分。"""
    if str(mode).strip() not in ("blackhorse", "radar"):
        return {}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT code, changed_at, old_score, new_score, old_factors, new_factors
            FROM screener_score_change_history
            WHERE mode = %s AND snapshot_date = %s
            ORDER BY changed_at DESC, change_id DESC
        """, (str(mode).strip(), taiwan_today()))
        rows = cur.fetchall()
        cur.close()
    except Exception as exc:
        print(f"⚠️ 讀取今日選股分數變化失敗 {mode}: {exc}")
        rows = []
    finally:
        release_db_connection(conn)
    out = {}
    for code, changed_at, old_score, new_score, old_factors, new_factors in rows:
        key = str(code or '').strip()
        if not key or key in out:
            continue
        out[key] = {
            "changed_at": str(changed_at or ""),
            "old_score": _workbench_number(old_score),
            "new_score": _workbench_number(new_score),
            "old_factors": old_factors if isinstance(old_factors, dict) else {},
            "new_factors": new_factors if isinstance(new_factors, dict) else {},
        }
    return out


RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS = 10 * 60
# Consumers may use a live snapshot for up to 10 minutes, but the 10-minute cron
# should consider it due after 7 minutes to absorb cron jitter and avoid every-other-run skips.
RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS = RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS
RADAR_LIVE_SNAPSHOT_REFRESH_DUE_SECONDS = 7 * 60
# Blackhorse uses slower-moving fundamentals/institutional aggregates; refresh at most
# every 30 minutes during market hours rather than rescanning the full candidate pool
# on every 10-minute radar tick.
BLACKHORSE_INTRADAY_REFRESH_INTERVAL_SECONDS = 30 * 60


def _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS):
    """讀取獨立盤中雷達快照；不把它混進收盤 radar 快照。"""
    snapshot = _load_persisted_screener_snapshot("radar_live")
    if not snapshot:
        return None
    computed_at = snapshot.get("computed_at")
    if computed_at:
        try:
            if computed_at.tzinfo is None:
                computed_at = computed_at.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - computed_at).total_seconds()
            if age < 0 or age > float(max_age_seconds):
                return None
        except (AttributeError, TypeError, ValueError):
            return None
    meta = snapshot.get("source_meta") or {}
    if isinstance(meta, dict):
        snapshot["scan_universe_count"] = meta.get("scan_universe_count")
        snapshot["scan_finished_at"] = meta.get("scan_finished_at")
        snapshot["radar_diagnostics"] = meta.get("radar_diagnostics") or {}
    return snapshot


def _save_persisted_screener_snapshot(mode, rows, skipped, momentum,
                                      source_date=None, source_meta=None):
    """保存完整選股結果。來源日不明時仍跨 worker 保存，但絕不將計算日冒充行情日。"""
    mode = str(mode).strip()
    if mode not in ("blackhorse", "radar", "radar_live") or rows is None:
        return False
    confirmed_source_date = source_date or _screener_source_date()
    computed_at_local = taiwan_now()
    # snapshot_date 在舊 schema 中是必要索引欄位；若來源日未知，以計算日作 DB 索引，
    # 並用 source_meta 明確標記「行情來源日期未確認」。讀取端會還原 source_date=None。
    storage_date = confirmed_source_date or computed_at_local.date()
    if not confirmed_source_date:
        print(f"⚠️ 選股快照 {mode} 行情來源日未確認；仍保存計算結果供其他 worker 讀取，UI 必須標示未標日期", flush=True)
    # New Blackhorse observations belong to the time we computed them, not
    # yesterday's institution data date (which would backdate today's prices).
    if mode == "blackhorse" and (source_meta or {}).get("blackhorse_policy") == 1:
        storage_date = computed_at_local.date()
    effective_date = storage_date
    old_rows = []
    conn = get_db_connection()
    try:
        old_cur = conn.cursor()
        old_cur.execute("SELECT snapshot_date, rows_json FROM screener_result_snapshots WHERE mode = %s", (mode,))
        old_rec = old_cur.fetchone()
        old_snapshot_date = old_rec[0] if old_rec else None
        old_cur.close()
        # 來源逾時時偶爾會產生空清單。沒有可信的完整雷達診斷，就不能覆蓋上一份有效資料。
        if not rows:
            empty_candidate = {
                "rows": rows,
                "source_meta": source_meta if isinstance(source_meta, dict) else {},
                "radar_diagnostics": ((source_meta or {}).get("radar_diagnostics")
                                      if isinstance(source_meta, dict) else {}),
                "scan_finished_at": ((source_meta or {}).get("scan_finished_at")
                                     if isinstance(source_meta, dict) else None),
            }
            empty_is_valid = _screener_empty_result_has_scan_evidence(mode, empty_candidate)
            if not empty_is_valid:
                old_count = len(old_rec[1]) if old_rec and len(old_rec) > 1 and isinstance(old_rec[1], list) else 0
                print(f"⚠️ 選股快照 {mode} 本次結果為無效空清單；保留既有 {old_count} 檔快照，不覆蓋")
                release_db_connection(conn)
                return False
        # 只有同一天的前一份快照，才算「今日分數變化」。跨日不誤判。
        if old_rec and len(old_rec) > 1 and isinstance(old_rec[1], list):
            old_rows = old_rec[1]
    except Exception as exc:
        print(f"⚠️ 讀取舊選股快照供分數差異比較失敗 {mode}: {exc}")
        old_rows = []
    try:
        old_by_code = {str(x.get("code") or ""): x for x in old_rows if isinstance(x, dict)}
        same_day_previous = bool((confirmed_source_date or (mode == "blackhorse" and (source_meta or {}).get("blackhorse_policy") == 1)) and old_snapshot_date and str(old_snapshot_date) == str(storage_date))
        for new_row in rows if isinstance(rows, list) else []:
            if not same_day_previous:
                break
            if not isinstance(new_row, dict):
                continue
            code = str(new_row.get("code") or "").strip()
            if not code or code not in old_by_code:
                continue
            old_row = old_by_code.get(code) or {}
            keys = ("rev", "val", "mom", "streak_score", "chip")
            old_f = {k: old_row.get(k) for k in keys}
            new_f = {k: new_row.get(k) for k in keys}
            old_score = old_row.get("score")
            new_score = new_row.get("score")
            changed = (old_score != new_score or any(old_f[k] != new_f[k] for k in keys))
            if not changed:
                continue
            cur2 = conn.cursor()
            cur2.execute("""
                INSERT INTO screener_score_change_history
                    (mode, code, snapshot_date, old_score, new_score, old_factors, new_factors)
                VALUES (%s, %s, %s, %s, %s, CAST(%s AS JSONB), CAST(%s AS JSONB))
            """, (mode, code, effective_date, old_score, new_score,
                    json.dumps(_jsonable(old_f), ensure_ascii=False),
                    json.dumps(_jsonable(new_f), ensure_ascii=False)))
            cur2.close()
        # Commit score changes together with the replacement snapshot below.
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 保存選股分數變化歷史失敗 {mode}: {exc}")
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO screener_result_snapshots
                (mode, snapshot_date, computed_at, rows_json,
                 skipped_liquidity, momentum_json, source_meta)
            VALUES (%s, %s, NOW(), CAST(%s AS JSONB), %s,
                    CAST(%s AS JSONB), CAST(%s AS JSONB))
            ON CONFLICT (mode) DO UPDATE SET
                snapshot_date = EXCLUDED.snapshot_date,
                computed_at = EXCLUDED.computed_at,
                rows_json = EXCLUDED.rows_json,
                skipped_liquidity = EXCLUDED.skipped_liquidity,
                momentum_json = EXCLUDED.momentum_json,
                source_meta = EXCLUDED.source_meta
            """,
            (mode, storage_date,
             json.dumps(_jsonable(rows), ensure_ascii=False,
                        separators=(",", ":")), int(skipped or 0),
             json.dumps(_jsonable(momentum if isinstance(momentum, dict) else {}),
                        ensure_ascii=False, separators=(",", ":")),
            json.dumps({"source": "warmup_or_screener", "mode": mode,
                         "row_count": len(rows), **(source_meta or {}),
                         "source_date_confirmed": bool(confirmed_source_date),
                         "source_data_date": (str(confirmed_source_date) if confirmed_source_date else None),
                         "computed_at": computed_at_local.isoformat()},
                       ensure_ascii=False, separators=(",", ":"))),
        )
        conn.commit()
        cur.close()
        return True
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 保存選股持久化快照失敗 {mode}: {exc}")
        return False
    finally:
        release_db_connection(conn)


# 選股結果快取。每個 mode 一份，存的是「還沒套使用者篩選條件」的完整清單。
# 這一頁真正花時間的是抓上百檔報價與評分，而那份結果對所有使用者、
# 所有篩選條件都是同一份——排序、筆數、產業、類股全是在既有清單上做取捨。
# 沒有快取的話，使用者每動一次下拉選單就要重跑一次全部流程（數十秒），
# 那才是最勸退的地方：第一次慢還能接受，每調一個條件都慢就不會有人用了。
_screener_cache = {}
SCREENER_CACHE_SECONDS = 300   # 盤中五分鐘內的報價差異對選股結論沒有影響
_screener_compute_lock = threading.Lock()


def _screener_source_date():
    """以法人實際資料日作為選股快照來源日；無法判斷時才退回台灣今日。"""
    raw = _t86_cache.get("data_date") if isinstance(_t86_cache, dict) else None
    if isinstance(raw, date):
        return raw
    text = str(raw or "").strip()
    if len(text) == 8 and text.isdigit():
        try:
            return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        except ValueError:
            pass
    return None


def _screener_snapshot_valid_for_today(snapshot):
    """判斷選股快照是否仍對應最近可確認的市場資料日。

    台股遇到國定假日／補假時，最近交易日可能距離今天超過 3 個日曆日。
    盤前、盤後與休市日可沿用「目前已確認的最新法人資料日」快照；盤中則
    不可用前一交易日快照冒充當日資料。來源日期仍會在 UI 明確顯示。
    """
    source_date = snapshot.get("source_date") if snapshot else None
    if not isinstance(source_date, (date, datetime, str)) or not source_date:
        # 來源日期未確認的快照只允許在非盤中作為「來源日未標示」的暫用結果；
        # 以 computed_at 限制保存時間，不把它當行情日期，也不在盤中遮住即時資料。
        if _is_taiwan_intraday_window():
            return False
        computed_at = snapshot.get("computed_at") if isinstance(snapshot, dict) else None
        try:
            if isinstance(computed_at, str):
                computed_at = datetime.fromisoformat(computed_at.replace("Z", "+00:00"))
            if not isinstance(computed_at, datetime):
                return False
            if computed_at.tzinfo is None:
                computed_at = computed_at.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - computed_at.astimezone(timezone.utc)).total_seconds()
            return 0 <= age <= 7 * 86400 and bool(snapshot.get("rows"))
        except (TypeError, ValueError, OverflowError):
            return False
    if isinstance(source_date, datetime):
        source_date = source_date.date()
    if isinstance(source_date, str):
        try:
            source_date = date.fromisoformat(source_date[:10])
        except ValueError:
            return False
    if not isinstance(source_date, date):
        return False

    today = taiwan_today()
    if source_date == today:
        return True
    if source_date > today:
        return False

    # 交易時段內必須是今天的資料，避免舊快照遮住盤中更新。
    now = taiwan_now()
    if _is_taiwan_intraday_window(now):
        return False

    # 假日、補假與盤前／盤後：只接受目前法人快取已確認的最新資料日。
    # 例如國慶補假後的星期一早上，最近交易日仍可能是上星期四。
    latest_confirmed = _screener_source_date()
    if latest_confirmed and source_date == latest_confirmed:
        return True

    # 沒有法人來源日可比較時，保留週末的短期回退，但不擴大一般工作日範圍。
    return (today.weekday() >= 5 and
            (today - source_date).days <= SCREENER_STALE_SNAPSHOT_MAX_AGE_SECONDS // 86400)


def _radar_equity_universe(ind_map, inst):
    """個股候選池不包含 ETF；不能只用四位數判斷個股。"""
    return sorted({str(code).strip() for code in set(ind_map) | set(inst)
                   if re.fullmatch(r"\d{4}", str(code).strip())
                   and not is_etf(str(code).strip())})


def _iter_screener_pool_prices(pool, mode, workers, market_map, force_refresh):
    """Bound in-flight history responses, not the total radar candidate coverage."""
    batch_size = RADAR_PRICE_BATCH_SIZE  # bounded for Radar AND Blackhorse
    radar_quotes = None
    deadline = time.monotonic() + 180 if mode == "blackhorse" else None
    for offset in range(0, len(pool), batch_size):
        if deadline and time.monotonic() >= deadline:
            raise RuntimeError("黑馬行情逾時，保留原快照並等待下一輪重試")
        if not _background_work_memory_safe(reserve_mb=RADAR_LIGHT_SCAN_RESERVE_MB, label=f"選股分批掃描 {mode}"):
            # Do not publish a partial ranking over the previous saved snapshot.
            raise RuntimeError("選股分批掃描暫停：記憶體餘裕不足，保留原快照")
        batch = pool[offset:offset + batch_size]
        options = {}
        if mode in ("radar", "blackhorse"):
            if radar_quotes is None:
                try:
                    radar_quotes = _fetch_twse_mis_quotes(
                        [code for code, _info in pool], market_suffix=market_map,
                        force_refresh=force_refresh, quick_mode=True)
                except Exception as exc:
                    print(f"⚠️ 選股整批官方即時行情暫缺：{type(exc).__name__}", flush=True)
                    radar_quotes = {}
                print(f"選股整批官方行情 {len(radar_quotes)}/{len(pool)}；缺漏保留實際 Yahoo 來源標示", flush=True)
            options = {"skip_mis": True,
                       "quote_overrides": {code: radar_quotes[code] for code, _info in batch if code in radar_quotes}}
        if mode == "blackhorse":options["request_timeout"] = 5
        prices = get_realtime_stocks_bulk(
            [code for code, _info in batch],
            workers=min(2, workers),
            rng="3mo", market_suffix=market_map or None,
            force_refresh=force_refresh or mode == "radar",
            cache_result=False, **options)
        for code, info in batch:
            yield code, info, prices.get(code)
        del prices
        if mode == "radar":
            print("雷達候選進度 %s/%s" % (min(offset + batch_size, len(pool)), len(pool)), flush=True)


def compute_screener_rows(mode, inst=None, revenue=None, valuation=None,
                          ind_map=None, persist=True, force_refresh=False,
                          radar_deep_limit=None, persist_live=False,
                          price_workers=None):
    """
    算出某個模式的完整候選清單。回傳 (rows, 因流動性被排除的檔數, 產業動能)。
    結果快取 5 分鐘，讓調整篩選條件變成瞬間反應。

    路由若已經先取過共享資料，可以直接傳入，避免同一個請求
    在 route 與計算函式之間重複呼叫法人／產業資料。
    """
    now = time.time()
    cache_ttl = 60 if force_refresh else SCREENER_CACHE_SECONDS
    hit = _screener_cache.get(mode)
    if hit and not force_refresh and now - hit["at"] < cache_ttl:
        return hit["rows"], hit["skipped"], hit["momentum"]

    # Render 重啟或切到另一個 worker 時，先讀 warmup 的持久化完整結果。
    # 只有呼叫端沒有明確帶入共享資料時才命中，避免傳入最新法人資料卻被舊快照攔截。
    can_use_persisted = (not force_refresh and all(value is None for value in
                            (inst, revenue, valuation, ind_map)))
    persisted = (_load_persisted_screener_snapshot(mode)
                 if can_use_persisted else None)
    if persisted is not None and _screener_snapshot_valid_for_today(persisted):
        _screener_cache[mode] = {
            "at": now, "rows": persisted["rows"],
            "skipped": persisted["skipped"], "momentum": persisted["momentum"],
            "source_date": persisted.get("source_date"),
            "radar_diagnostics": (persisted.get("source_meta") or {}).get(
                "radar_diagnostics", {}),
        }
        print("⚡ %s 改讀 Supabase 完整快照（來源日 %s），共 %s 檔" %
              (mode, persisted.get("source_date") or "未標日期",
               len(persisted["rows"])))
        return persisted["rows"], persisted["skipped"], persisted["momentum"]

    # 快取失效時只允許一個 worker 進行全量選股；其他請求等候後重新命中快取，
    # 避免朋友同時開啟選股台時重複打 Yahoo／資料庫並放大延遲。
    with _screener_compute_lock:
        now = time.time()
        hit = _screener_cache.get(mode)
        if hit and not force_refresh and now - hit["at"] < cache_ttl:
            return hit["rows"], hit["skipped"], hit["momentum"]

        # 另一個請求可能在等待鎖期間剛好保存了持久化快照，再檢查一次。
        persisted = (_load_persisted_screener_snapshot(mode)
                     if can_use_persisted else None)
        if persisted is not None and _screener_snapshot_valid_for_today(persisted):
            _screener_cache[mode] = {
                "at": now, "rows": persisted["rows"],
                "skipped": persisted["skipped"], "momentum": persisted["momentum"],
                "source_date": persisted.get("source_date"),
                "radar_diagnostics": (persisted.get("source_meta") or {}).get(
                    "radar_diagnostics", {}),
            }
            print("⚡ %s 鎖內改讀 Supabase 完整快照（來源日 %s），共 %s 檔" %
                  (mode, persisted.get("source_date") or "未標日期",
                   len(persisted["rows"])))
            return persisted["rows"], persisted["skipped"], persisted["momentum"]

        inst = fetch_institutional_data() or {} if inst is None else inst
        ind_map = get_industry_map() or {} if ind_map is None else ind_map
        market_map = {}
        if "get_market_map" in globals():
            market_map = get_market_map() or {}
        radar_universe_count = 0
        radar_diagnostics = {
            "universe_count": 0,
            "institution_buy_count": 0,
            "quote_missing_count": 0,
            "spark_pct_missing_count": 0,
            "spark_pct_below_threshold_count": 0,
            "spark_qualified_count": 0,
            "deep_candidate_count": 0,
            "price_missing_count": 0,
            "daily_limit_rejected_count": 0,
            "liquidity_rejected_count": 0,
            "final_count": 0,
        }
        if mode == "radar":
            # 實驗版多訊號候選池：不再先用「法人買超 > 0」及「當日漲幅 >= 1.5%」雙重門檻排除股票。
            # 原版會天然偏向「今天已經大漲、且法人也買」的樣本，深度技術分析反而變成事後確認。
            # 這次只改候選池，不改評分權重與技術指標分數。
            revenue = {} if revenue is None else revenue
            valuation = {} if valuation is None else valuation
            momentum = {}
            universe_codes = _radar_equity_universe(ind_map, inst)
            radar_universe_count = len(universe_codes)
            radar_diagnostics["universe_count"] = radar_universe_count
            # 即時初篩只需最新價與前一收盤；取 5 日即可，避免為全市場
            # 數千檔下載三個月歷史序列（此處不會使用歷史收盤序列）。
            spark_quotes = _fetch_yahoo_spark_bulk(
                universe_codes, rng="5d", force_refresh=force_refresh,
                market_map=market_map, include_history=False)
            candidates = []
            for code in universe_codes:
                quote = spark_quotes.get(code) or {}
                if not quote:
                    radar_diagnostics["quote_missing_count"] += 1
                    continue
                pct = quote.get("pct")
                if pct is None:
                    radar_diagnostics["spark_pct_missing_count"] += 1
                    continue
                pct = float(pct)
                investor = inst.get(code) or {}
                raw_lots = investor.get("total_net_lots")
                try:
                    total_lots = int(float(raw_lots or 0))
                except Exception:
                    total_lots = 0
                turnover = calc_turnover_billion(quote.get("close"), quote.get("volume"))
                candidates.append((code, {
                    "name": investor.get("name") or stock_display_name(code, inst_data=inst, fallback=code),
                    "total_net_lots": total_lots,
                    "cum_lots": total_lots, "buy_days": 1,
                    "spark_pct": pct, "spark_turnover": turnover,
                }))
            radar_diagnostics["spark_qualified_count"] = len(candidates)
            radar_diagnostics["institution_buy_count"] = sum(
                1 for _c, info in candidates if info.get("total_net_lots", 0) > 0)
            radar_diagnostics["spark_pct_below_threshold_count"] = sum(
                1 for _c, info in candidates if info.get("spark_pct", 0) < 1.5)
            deep_limit = (int(radar_deep_limit) if radar_deep_limit else RADAR_DEEP_SCAN_LIMIT)
            deep_limit = max(4, min(deep_limit, RADAR_DEEP_SCAN_LIMIT))
            by_code = {c: info for c, info in candidates}
            # Price/turnover/category coverage choose research slots; institution
            # buying is an annotation and cannot buy a deep-analysis slot.
            from selection_logic import radar_candidates
            pool = radar_candidates(candidates, deep_limit,
                {c: stock_category(c, ind_map) for c, _ in candidates})
            radar_diagnostics["deep_candidate_count"] = len(pool)
            radar_diagnostics["deep_candidate_limit"] = deep_limit
            radar_diagnostics["scan_policy_version"] = RADAR_SCAN_POLICY_VERSION
            if pool:
                try:
                    cum_map = {c: (cl, bd) for c, _nm, cl, bd in get_cumulative_net_buy(
                        days=10, top_n=len(pool) * 3, codes=[c for c, _ in pool])}
                    for code, info in pool:
                        cl, bd = cum_map.get(code, (None, None))
                        if cl is not None:
                            info["cum_lots"] = int(cl)
                        if bd is not None:
                            info["buy_days"] = int(bd)
                except Exception as exc:
                    print(f"⚠️ 補查近十日買超天數失敗: {exc}")
                    for _code, info in pool:
                        info["buy_days"] = None
        else:
            revenue = fetch_monthly_revenue() or {} if revenue is None else revenue
            valuation = fetch_valuation() or {} if valuation is None else valuation
            momentum = get_industry_momentum(revenue, ind_map)
            # 候選池＝三類各自取前 N 名後合併成一份排行。
            # 不用單一全市場排行：電子股的買超量級遠大於傳產與金融，
            # 混在一起排名時非電子類會被整批擠掉；
            # 但也不該讓使用者自己切類別，切到空頁面同樣沒有意義。
            # 各類取完再合併，既保證每類都有代表，又只需要看一份清單。
            quota = {"電子": 90, "傳產": 60, "金融": 30}
            pool = []
            for cat, n_take in quota.items():
                cat_codes = [c for c in ind_map if stock_category(c, ind_map) == cat]
                if not cat_codes:
                    continue
                for c, nm, cl, bd in get_cumulative_net_buy(
                        days=10, top_n=n_take, codes=cat_codes):
                    pool.append((c, {
                        "name": nm,
                        "total_net_lots": inst.get(c, {}).get("total_net_lots", 0),
                        "cum_lots": cl, "buy_days": bd}))

        streaks = get_consecutive_days_batch([c for c, _ in pool])

        # 流動性門檻依「個股所屬類別」判斷：
        # 傳產與金融的成交金額天生低於電子股，用同一組門檻會整批被濾掉。
        LIQUIDITY = {"電子": (10, 1.0), "傳產": (8, 0.3), "金融": (8, 0.3)}

        from screener_freshness import quote_date as observed_quote_date
        rows, skipped_liquidity = [], 0
        quote_failures = 0
        # 選股台的候選池動輒上百檔，序列請求是這一頁最大的延遲來源。
        # 這裡開比較多執行緒——一次把整池抓完，總時間才不會隨檔數線性增加。
        default_price_workers = 4 if mode == "radar" else 16
        effective_price_workers = max(1, int(price_workers or default_price_workers))
        for code, info, price in _iter_screener_pool_prices(
                pool, mode, effective_price_workers, market_map, force_refresh):
            if not price:
                quote_failures += 1
                if mode == "radar":
                    radar_diagnostics["price_missing_count"] += 1
                continue
            if abs(price["pct"]) > 10.5:
                if mode == "radar":
                    radar_diagnostics["daily_limit_rejected_count"] += 1
                continue
            min_close, min_turnover = LIQUIDITY.get(
                stock_category(code, ind_map), (8, 0.3))
            if price["close"] < min_close:
                skipped_liquidity += 1
                if mode == "radar":
                    radar_diagnostics["liquidity_rejected_count"] += 1
                continue
            turnover = calc_turnover_billion(price["close"], price["volume"])
            if turnover < min_turnover:
                skipped_liquidity += 1
                if mode == "radar":
                    radar_diagnostics["liquidity_rejected_count"] += 1
                continue
            # 不再用「當日漲幅至少 1.5%」硬切候選股；由突破、量能、位置與過熱扣分排序。

            revenue_snapshot = revenue.get(code) or {}
            cum_yoy = revenue_snapshot.get("cum_yoy_pct")
            streak = streaks.get(code, 0)
            ind_code = ind_map.get(code)
            ind_txt = industry_name(ind_code) if ind_code else "未分類"
            industry_stats = momentum.get(ind_code) if ind_code else None
            if mode == "radar" and ind_code:
                # 雷達只需確認產業對照存在，不必為完整度再抓產業動能統計。
                industry_stats = {"industry_code": ind_code}

            sc = score_stock_by_category(
                code, ind_map, price, cum_yoy, valuation.get(code, {}),
                streak, info["cum_lots"], turnover, momentum)
            pe, pb, dy = sc["pe"], sc["pb"], sc["yield"]
            peg = sc.get("peg")
            total = sc["total"]
            rev_score = sc.get("rev", 0); val_score = sc.get("val", 0)
            mom_score = sc.get("mom", 0); streak_score = sc.get("streak_score", 0)
            chip_tech = sc.get("chip", 0); caps = sc.get("caps", ("", "", "", "", ""))

            radar_score = score_radar_breakout(price) if mode == "radar" else None
            if radar_score:
                total = radar_score["total"]

            breakout = ""
            if price.get("high_60d") and price["close"] >= price["high_60d"]:
                breakout = "季線新高"
            elif price.get("high_20d") and price["close"] >= price["high_20d"]:
                breakout = "破月高"

            rows.append({
                "code": code, "name": info["name"], "industry": ind_txt,
                "close": price["close"], "pct": price["pct"], "score": total,
                "quote_date": observed_quote_date(price),
                "rev": rev_score, "val": val_score, "mom": mom_score,
                "streak": streak, "streak_score": streak_score, "chip": chip_tech,
                "cum_yoy": cum_yoy, "revenue_yoy": revenue_snapshot.get("yoy_pct"),
                "revenue_period": revenue_snapshot.get("period"),
                "pe": pe, "pb": pb, "yield": dy,
                "peg": peg, "turnover": turnover, "caps": caps,
                "category": sc["category"],
                "cum_lots": info["cum_lots"], "buy_days": info["buy_days"],
                "breakout": breakout, "vol_ratio": price.get("vol_ratio"),
                "radar_score_detail": radar_score if mode == "radar" else None,
                "radar_penalty": radar_score.get("penalty", 0) if mode == "radar" and radar_score else 0,
                "radar_penalty_reason": radar_score.get("penalty_reason", "") if mode == "radar" and radar_score else "",
                "breakout_type": radar_score.get("breakout_type", "") if mode == "radar" and radar_score else "",
                # 20 日／60 日均線交叉。只標示不加分——
                # 交接文件明訂不可因畫面需求自行改分數或排序，
                # 所以雷達的篩選與名次完全不受影響，這只是多一個看得到的事實。
                "ma_cross": golden_cross_state(price),
                # MACD 交叉。同樣只標示不加分——
                # 單看 MACD 在強勢股上太常見，跟 20/60 均線一起看才有分量。
                "macd_cross": macd_cross_state(price),
                "pos": price.get("pos_vs_60d_high"),
                "ma20": price.get("ma20"),
                "ma60": price.get("ma60"),
                "volume_shares": price.get("volume"),
                "up_streak": price.get("up_streak", 0),
                "data_quality": build_screener_data_quality(
                    cum_yoy, valuation.get(code, {}), industry_stats,
                    info.get("cum_lots"), price, mode=mode),
                "radar_state": classify_radar_state(price),
            })

        if pool and quote_failures == len(pool):
            raise RuntimeError("候選行情全部讀取失敗，保留原快照")
        source_date = _screener_source_date()
        # 關鍵修正：法人來源日可能在週末／來源暫缺時為 None。
        # 舊版記憶體快取沒有 computed_at，_screener_snapshot_is_recent() 因而
        # 把剛算完的 rows 當成過期資料，工作台每次輪詢都看不到剛完成的結果。
        # computed_at 只表示計算完成時間，不冒充行情來源日；UI 仍保留「未標日期」。
        computed_at = taiwan_now().isoformat()
        cache_item = {"at": now, "rows": rows,
                      "skipped": skipped_liquidity, "momentum": momentum,
                      "source_date": source_date,
                      "computed_at": computed_at}
        if mode == "blackhorse":
            days=[r.get("quote_date") for r in rows]
            cache_item["source_meta"] = {"blackhorse_policy": 1,
                "quote_date": max(d for d in days if d) if any(days) else None,
                "quote_date_min": min(d for d in days if d) if any(days) else None,
                "unknown_quote_count": sum(not d for d in days),
                "quote_date_max": max(d for d in days if d) if any(days) else None,
                "price_missing_count": quote_failures, "deep_candidate_count": len(pool)}
        if mode == "radar":
            radar_diagnostics["final_count"] = len(rows)
            cache_item["scan_universe_count"] = radar_universe_count
            cache_item["scan_finished_at"] = taiwan_now().isoformat()
            cache_item["radar_diagnostics"] = radar_diagnostics
        if persist or (mode == "radar" and persist_live):
            persisted_meta = dict(cache_item.get("source_meta") or {})
            persisted_mode = mode
            if mode == "radar":
                persisted_meta["radar_diagnostics"] = radar_diagnostics
                persisted_meta["scan_universe_count"] = radar_universe_count
                persisted_meta["scan_finished_at"] = cache_item.get("scan_finished_at")
                if persist_live and not persist:
                    persisted_mode = "radar_live"
            prior_live = None
            if persisted_mode == "radar_live":
                try:
                    prior_live = _load_recent_live_radar_snapshot(max_age_seconds=1800)
                except Exception as exc:
                    print(f"雷達通知基準讀取失敗：{type(exc).__name__}", flush=True)
            saved = _save_persisted_screener_snapshot(
                persisted_mode, rows, skipped_liquidity, momentum,
                source_date=source_date, source_meta=persisted_meta,
            )
            if saved is False:
                raise RuntimeError("選股快照未確認保存，請稍後重試")
            if prior_live and prior_live.get("rows"):
                try:
                    _archive_live_radar_changes(prior_live, rows)
                except Exception as exc:
                    print(f"雷達通知保存失敗：{type(exc).__name__}", flush=True)
        _screener_cache[mode] = cache_item
        return rows, skipped_liquidity, momentum


_SCREENER_REFRESH_LOCK = threading.Lock()


def _archive_live_radar_changes(previous, rows):
    from notification_center import RADAR_PREFIX, radar_event_identity, save_events
    from screener_freshness import date_text
    now = taiwan_now()
    before = previous.get("computed_at")
    if not before or not _is_taiwan_intraday_window(now):
        return
    local_before = before.replace(tzinfo=timezone.utc) if before.tzinfo is None else before
    if local_before.astimezone(now.tzinfo).date() != now.date():
        return
    day = now.date().isoformat()
    previous_rows = previous["rows"][:50]
    prior_dated = {str(row.get("code") or "").strip() for row in previous_rows
                   if date_text(row.get("quote_date")) == day}
    old = _normalise_pick_rows(previous_rows, "radar")
    new = _normalise_pick_rows([row for row in rows[:50]
                               if date_text(row.get("quote_date")) == day], "radar")
    if not old or not new:
        return
    by_code = {row["code"]: row["notice_stock"] for row in new}
    stamp = now.isoformat()
    events = {}
    for item in _radar_events(new, old):
        evidence = {key: value for key, value in item["evidence"].items() if key != "stocks"}
        codes = evidence.get("codes") or [evidence.get("code")]
        stocks = [by_code[code] for code in codes if code in by_code]
        if item["event_key"] == "radar_entered":
            detail = "相較上一批盤中雷達資料新增。"
        else:
            if evidence.get("code") not in prior_dated:
                continue
            detail = f'上一批 {evidence.get("old") or "無型態"} → 本批 {evidence.get("new") or "無型態"}'
        events[radar_event_identity(item)] = dict(
            title=item["title"], detail=detail, observed_at=stamp,
            evidence=evidence, event_key=item["event_key"], stocks=stocks)
    save_events(lambda: _taiex_reduction_connect(connect_timeout=4), RADAR_PREFIX, now.date(), events)
_SCREENER_REFRESH_RUNNING = {"blackhorse": False, "radar": False}
_SCREENER_REFRESH_ERRORS = {}
SCREENER_STALE_SNAPSHOT_MAX_AGE_SECONDS = 3 * 86400


def _screener_snapshot_is_recent(snapshot, max_days=3):
    """檢查快照是否可作為明示來源日期的暫時畫面。

    休市日若資料供應端沒有回傳 source_date，不能因此直接丟棄一份
    剛完成、且有實際股票列的快照；可用 computed_at 回推快照建立日期。
    UI 必須顯示該日期，絕不把舊資料標成今日即時資料。
    """
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("rows"), list):
        return False
    source_date = snapshot.get("source_date")
    if isinstance(source_date, datetime):
        source_date = source_date.date()
    if isinstance(source_date, str):
        try:
            source_date = date.fromisoformat(source_date[:10])
        except ValueError:
            source_date = None
    if not isinstance(source_date, date):
        computed_at = snapshot.get("computed_at") or snapshot.get("scan_finished_at")
        try:
            if isinstance(computed_at, str):
                computed_at = datetime.fromisoformat(computed_at.replace("Z", "+00:00"))
            if isinstance(computed_at, datetime):
                if computed_at.tzinfo is None:
                    computed_at = computed_at.replace(tzinfo=timezone.utc)
                source_date = computed_at.astimezone(TW_TZ).date()
        except (TypeError, ValueError, OverflowError):
            source_date = None
    if not isinstance(source_date, date):
        return False
    today = taiwan_today()
    return source_date <= today and (today - source_date).days <= int(max_days)


def _screener_recent_snapshot(mode):
    """優先取 process 記憶體，再取共享快照；休市日按交易日曆允許保留最近 7 日資料。"""
    mode = str(mode or "").strip()
    # 休市日可能連續數個日曆日沒有新報價（例如週末接國定假日）；
    # 仍可顯示最後有效快照，但 UI 必須保留來源日期，不冒充今日即時資料。
    # 休市日直接沿用最近一份有效收盤快照；資料來源日期可能因上游缺欄位
    # 而為空，此時 _screener_snapshot_is_recent 會使用 computed_at 判斷新鮮度。
    max_days = 3 if (is_twse_trading_day(taiwan_today()) and _is_taiwan_intraday_window()) else 7
    cached = _screener_cache.get(mode)
    cached_rows = cached.get("rows") if isinstance(cached, dict) else None
    cached_usable = bool(cached and isinstance(cached_rows, list)
                         and (cached_rows or _screener_empty_result_has_scan_evidence(mode, cached)))
    if mode == "radar" and not _radar_snapshot_matches_policy(cached):
        cached_usable = False
    if (cached_usable and _screener_snapshot_is_recent(cached, max_days) and
            _radar_live_cache_is_fresh(cached)):
        return cached, "記憶體資料"
    persisted = _load_persisted_screener_snapshot(mode)
    if persisted and _screener_snapshot_is_recent(persisted, max_days):
        # 來源日未確認時，保留 None；computed_at 只用來判斷快照保存多久，
        # 不可把計算日顯示成行情來源日。
        persisted_source_date = persisted.get("source_date")
        _screener_cache[mode] = {
            "at": time.time(), "rows": persisted["rows"],
            "skipped": persisted.get("skipped", 0),
            "momentum": persisted.get("momentum", {}),
            "source_date": persisted_source_date,
            "computed_at": persisted.get("computed_at"),
            "source_meta": persisted.get("source_meta") or {},
            "scan_finished_at": (persisted.get("source_meta") or {}).get("scan_finished_at"),
            "radar_diagnostics": (persisted.get("source_meta") or {}).get("radar_diagnostics", {}),
        }
        return _screener_cache[mode], "共享資料"
    return None, "尚未建立可用資料"


def _screener_refresh_status(mode, started=False):
    with _SCREENER_REFRESH_LOCK:
        running = bool(_SCREENER_REFRESH_RUNNING.get(mode))
        failure = _SCREENER_REFRESH_ERRORS.get(mode)
    building = bool(started or running)
    note = ("已排入背景候選掃描；完成後自動更新。" if started else
            "背景候選掃描已排程或執行中；完成後自動更新。" if running else
            "最近一次候選掃描失敗；請稍後按重新整理重試。" if failure else
            "資料稍後更新，請晚點再按重新整理。")
    return {"building":building, "deferred":not building, "note":note}


def _start_screener_background_refresh(mode, intraday=False,
                                      radar_deep_limit=None, on_complete=None,
                                      on_failure=None, price_workers=None):
    """每個 process 每個模式只允許一個全量刷新，盤中結果不覆蓋收盤快照。

    `on_complete` 僅在計算成功後執行，供 LINE 在 webhook 已立即回覆後
    推送完成的真實結果；回呼失敗不能影響快照寫入或背景 worker 收尾。
    """
    mode = str(mode or "").strip()
    if mode not in ("blackhorse", "radar"):
        return False
    # Scan work is optional; never let a cold-start/manual refresh evict the web
    # process while it is serving positions, trades, or other pages. A later
    # request/poll can start it when the existing snapshot is no longer busy.
    # Use the original candidate coverage on weekdays and weekends alike.
    # Radar history requests are bounded in batches, not by shrinking the universe.
    if mode == "radar":
        requested_limit = RADAR_SCHEDULED_DEEP_SCAN_LIMIT if radar_deep_limit is None else int(radar_deep_limit)
        radar_deep_limit = max(4, min(requested_limit, RADAR_DEEP_SCAN_LIMIT))
    light_radar = mode == "radar"
    reserve_mb = RADAR_LIGHT_SCAN_RESERVE_MB
    with _SCREENER_REFRESH_LOCK:
        failure = _SCREENER_REFRESH_ERRORS.get(mode)
        if failure and time.monotonic() - failure < 60:
            return False
    if not _background_work_memory_safe(reserve_mb=reserve_mb, label=f"選股刷新 {mode}"):
        print("⚠️ 選股背景刷新延後 %s：保留持股與一般網頁請求的記憶體" % mode,
              flush=True)
        return False
    with _SCREENER_REFRESH_LOCK:
        if _SCREENER_REFRESH_RUNNING.get(mode):
            return False
        _SCREENER_REFRESH_RUNNING[mode] = True
        _SCREENER_REFRESH_ERRORS.pop(mode, None)

    def worker():
        completed = False
        failure = None
        try:
            # Recheck after queueing: another completed job may have consumed RAM.
            if not _background_work_memory_safe(reserve_mb=reserve_mb, label=f"選股刷新 {mode}"):
                raise RuntimeError("背景掃描暫緩：可用記憶體不足")
            kwargs = {"persist": not intraday, "force_refresh": True,
                      "persist_live": bool(intraday and mode == "radar")}
            if radar_deep_limit is not None and mode == "radar":
                kwargs["radar_deep_limit"] = radar_deep_limit
            # Background scans share the single web process with portfolio writes.
            # Limit quote fan-out for both modes; synchronous/manual calculations
            # keep their existing worker count and ranking logic.
            kwargs["price_workers"] = (min(2, max(1, int(price_workers or 2))) if light_radar
                                       else min(2, max(1, int(price_workers or 2))))
            compute_screener_rows(mode, **kwargs)
            if mode == "radar":
                snapshot = _screener_cache.get(mode)
                if (not isinstance(snapshot, dict) or
                        not isinstance(snapshot.get("rows"), list) or
                        (not snapshot["rows"] and not _screener_empty_result_has_scan_evidence(mode, snapshot))):
                    raise RuntimeError("行情資料不足，尚未建立可信雷達快照")
            completed = True
            print("✅ 選股背景刷新完成 %s%s" %
                  (mode, "（盤中不寫入收盤快照）" if intraday else ""))
        except Exception as exc:
            failure = exc
            print("⚠️ 選股背景刷新失敗 %s: %s" % (mode, exc))
        finally:
            with _SCREENER_REFRESH_LOCK:
                _SCREENER_REFRESH_RUNNING[mode] = False
                if failure is not None:
                    _SCREENER_REFRESH_ERRORS[mode] = time.monotonic()
            if completed and callable(on_complete):
                try:
                    on_complete()
                except Exception as exc:
                    print("⚠️ 選股背景完成回呼失敗 %s: %s" % (mode, exc))
            elif failure is not None and callable(on_failure):
                try:
                    on_failure(failure)
                except Exception as exc:
                    print("⚠️ 選股背景失敗回呼失敗 %s: %s" % (mode, exc))

    # Keep manual/automatic screener refreshes in the same single-worker queue as
    # warm-up and daily snapshots; otherwise they can still overlap those jobs.
    try:
        _BACKGROUND_JOB_EXECUTOR.submit(worker)
    except Exception as exc:
        with _SCREENER_REFRESH_LOCK:
            _SCREENER_REFRESH_RUNNING[mode] = False
        print("⚠️ 選股背景刷新無法排入序列佇列 %s: %s" %
              (mode, type(exc).__name__), flush=True)
        return False
    return True


def _blackhorse_snapshot_due(snapshot):
    from screener_freshness import blackhorse_due
    return blackhorse_due(snapshot, taiwan_now(), _is_taiwan_intraday_window(),
                          is_twse_trading_day, _screener_source_date())


def _blackhorse_intraday_refresh_due():
    try:
        return _blackhorse_snapshot_due(_load_persisted_screener_snapshot("blackhorse"))
    except Exception as exc:
        print("⚠️ 黑馬更新狀態暫缺：%s" % type(exc).__name__, flush=True)
        return False,None


def _maybe_start_scheduled_blackhorse_refresh():
    due, age = _blackhorse_intraday_refresh_due()
    if not due:return False
    return _start_screener_background_refresh("blackhorse", intraday=False, price_workers=2)


def _do_scheduled_radar_live_snapshot():
    """排程用盤中雷達 producer；結果只寫 radar_live，不覆蓋收盤 radar。"""
    if not _is_taiwan_intraday_window():
        return "目前非台股一般盤中時段，未抓取盤中雷達資料"
    with _SCREENER_REFRESH_LOCK:
        if _SCREENER_REFRESH_RUNNING.get("radar"):
            return "已有雷達背景掃描正在執行，本次略過"
        _SCREENER_REFRESH_RUNNING["radar"] = True
    try:
        rows, skipped, _momentum = compute_screener_rows(
            "radar", persist=False, force_refresh=True,
            radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT, persist_live=True,
            price_workers=2)
        result = (f"已完成盤中雷達資料：掃描 {len(rows) + int(skipped or 0)} 檔候選、"
                  f"輸出 {len(rows)} 檔；有效期 {RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS // 60} 分鐘")
        # Short-term has its own staggered authenticated schedule. Radar failures
        # must not gate it, and successful Radar jobs must not double-trigger it.
        # Keep the 10-minute Radar producer isolated from Blackhorse. The next
        # idle cron tick may refresh Blackhorse if RSS has returned to a safe level.
        return result
    finally:
        with _SCREENER_REFRESH_LOCK:
            _SCREENER_REFRESH_RUNNING["radar"] = False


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
    service = globals().get("_short_term_service")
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
    short_term_service = globals().get("_short_term_service")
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


def _screener_building_fragment(mode, source_date=None):
    """無快照時的立即回應；只報告狀態與資料入口，不假造股票數字。"""
    label = "雷達" if mode == "radar" else "黑馬"
    date_text = str(source_date or "尚無")
    return f'''<section class="screener-fast-card" data-screener-pending="1">
  <div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
    <b>{label}完整分析正在整理</b>
    <div class="screener-fast-note">目前沒有可使用的完整資料（最近資料日：{html.escape(date_text)}）。本頁已立即回應，系統每 5 秒自動檢查背景結果；完成後會自動載入真實排名。</div>
  </div></div>
  <div class="screener-fast-note">畫面會自動更新，稍等幾秒即可。</div>
  <p><a class="btn" href="?mode={html.escape(str(mode))}">重新整理查看結果</a></p>
</section>'''


def _render_radar_empty_state(diagnostics=None, skipped_liquidity=0,
                              filtered_out_count=0):
    """雷達零結果時顯示真實掃描漏斗，不用一句「沒有符合」帶過。"""
    d = diagnostics if isinstance(diagnostics, dict) else {}
    universe = int(d.get("universe_count") or 0)
    buy_count = int(d.get("institution_buy_count") or 0)
    quote_missing = int(d.get("quote_missing_count") or 0)
    pct_missing = int(d.get("spark_pct_missing_count") or 0)
    pct_below = int(d.get("spark_pct_below_threshold_count") or 0)
    spark_qualified = int(d.get("spark_qualified_count") or 0)
    deep_count = int(d.get("deep_candidate_count") or 0)
    price_missing = int(d.get("price_missing_count") or 0)
    daily_limit = int(d.get("daily_limit_rejected_count") or 0)
    liquidity = int(d.get("liquidity_rejected_count") or skipped_liquidity or 0)
    final_count = int(d.get("final_count") or 0)

    if filtered_out_count > 0:
        reason = (f"即時掃描原本有 {filtered_out_count} 檔，"
                  "但目前的突破／量能／連買或類股篩選把它們全部排除。")
    elif universe <= 0:
        reason = "目前沒有可用的四位數股票代號 universe，無法形成雷達候選。"
    elif buy_count <= 0:
        reason = (f"已掃 {universe} 檔，但法人資料中沒有買超標的；"
                  "雷達基本條件是法人買超且當日漲幅至少 1.5%。")
    elif spark_qualified <= 0:
        reason = (f"法人買超 {buy_count} 檔，但沒有標的同時達到即時漲幅至少 1.5%；"
                  f"{pct_below} 檔低於門檻，{pct_missing + quote_missing} 檔缺少即時漲幅／行情。")
    elif deep_count <= 0:
        reason = (f"有 {spark_qualified} 檔達到即時漲幅門檻，"
                  "但沒有進入技術資料補抓候選。")
    elif final_count <= 0:
        reason = (f"已取得 {deep_count} 檔候選的技術行情；"
                  f"{price_missing} 檔缺價格、{daily_limit} 檔超過單日漲跌幅範圍、"
                  f"{liquidity} 檔未過流動性門檻，因此沒有可列入結果。")
    else:
        reason = "目前篩選後沒有可列入雷達的標的。"

    stats = (f"全市場掃描 {universe} 檔 · 法人買超 {buy_count} 檔 · "
             f"即時漲幅≥1.5% {spark_qualified} 檔 · 技術候選 {deep_count} 檔 · "
             f"最終結果 {final_count} 檔")
    return f'''<div class="empty radar-empty-state">
  <b>本次即時掃描沒有可列入雷達的標的</b>
  <div class="radar-empty-funnel">{html.escape(stats)}</div>
  <p>{html.escape(reason)}</p>
  <span style="font-size:12.5px">雷達條件：法人買超、當日漲幅至少 1.5%，再檢查價格位階、量能與流動性；目前沒有把舊資料當成即時結果。</span>
</div>'''


def build_screener_data_quality(cum_yoy, valuation, industry_stats,
                                 cum_lots, price, mode=None):
    """只用現有資料標示選股資料完整度，不用缺資料猜測分數。"""
    if mode == "radar":
        checks = [
            ("行情", bool(price and price.get("close") is not None)),
            ("量能", bool(price and price.get("vol_ratio") is not None)),
            ("位階", bool(price and any(price.get(k) is not None
                                        for k in ("high_20d", "high_60d", "ma20")))),
            ("法人", cum_lots is not None),
            ("產業", industry_stats is not None),
        ]
    else:
        checks = [
            ("營收", cum_yoy is not None),
            ("估值", any((valuation or {}).get(k) is not None
                          for k in ("pe", "pb", "yield"))),
            ("產業", industry_stats is not None),
            ("法人", cum_lots is not None),
            ("行情", bool(price and price.get("close") is not None)),
        ]
    missing = [label for label, ok in checks if not ok]
    valid = sum(1 for _, ok in checks if ok)
    return {
        "valid": valid,
        "total": len(checks),
        "missing": missing,
        "complete": valid == len(checks),
    }


def score_radar_breakout(price, market_pct=None):
    """雷達專用 100 分制：突破品質 30、趨勢 25、量能 20、進場位置 15、相對強度 10。
    過度乖離會扣分；權重屬待歷史回測驗證的研究版，非已證實最佳值。
    """
    price = price or {}
    close = price.get("close")
    ma20, ma20_prev = price.get("ma20"), price.get("ma20_prev")
    ma60, ma60_prev = price.get("ma60"), price.get("ma60_prev")
    high20, high60 = price.get("high_20d"), price.get("high_60d")
    vol_ratio = float(price.get("vol_ratio") or 0)
    pct = float(price.get("pct") or 0)

    def pct_diff(a, b):
        try:
            return (float(a) - float(b)) / float(b) * 100 if a is not None and b not in (None, 0) else None
        except (TypeError, ValueError, ZeroDivisionError):
            return None

    dist20 = pct_diff(close, ma20)
    is_60d = bool(high60 and close is not None and close >= high60)
    is_20d = bool(high20 and close is not None and close >= high20)
    breakout_score = 30 if is_60d else (23 if is_20d else 0)
    if not is_60d and not is_20d and ma20 and close is not None and close >= ma20:
        breakout_score = 6  # 站上均線不等於真正突破

    trend_score = 0
    if ma20 and close is not None and close >= ma20: trend_score += 10
    if ma20 and ma20_prev and ma20 > ma20_prev: trend_score += 8
    if ma60 and close is not None and close >= ma60: trend_score += 4
    if ma60 and ma60_prev and ma60 > ma60_prev: trend_score += 3

    if vol_ratio >= 2.0: volume_score = 20
    elif vol_ratio >= 1.5: volume_score = 16
    elif vol_ratio >= 1.2: volume_score = 11
    elif vol_ratio >= 1.0: volume_score = 6
    else: volume_score = 0

    if dist20 is None: entry_score = 5
    elif 0 <= dist20 <= 5: entry_score = 15
    elif 5 < dist20 <= 8: entry_score = 11
    elif 8 < dist20 <= 12: entry_score = 7
    elif -3 <= dist20 < 0: entry_score = 6
    else: entry_score = 2

    rel = None
    try:
        if market_pct is not None: rel = pct - float(market_pct)
    except (TypeError, ValueError):
        rel = None
    if rel is None:
        rel_score = 7 if pct >= 0 else (4 if pct > -2 else 1)
    else:
        rel_score = 10 if rel >= 2 else (8 if rel >= 1 else (6 if rel >= 0 else (3 if rel > -2 else 0)))

    raw_score = breakout_score + trend_score + volume_score + entry_score + rel_score
    penalty, reasons = 0, []
    if dist20 is not None:
        if dist20 > 20: penalty += 15; reasons.append("距20日均線超過20%")
        elif dist20 > 15: penalty += 10; reasons.append("距20日均線超過15%")
        elif dist20 > 10: penalty += 5; reasons.append("距20日均線超過10%")
    # 不因單日漲幅直接扣分；追高風險改看月線／季線乖離。
    dist60 = pct_diff(close, ma60)
    if dist60 is not None:
        if dist60 > 30: penalty += 5; reasons.append("距季線超過30%")
        elif dist60 > 20: penalty += 3; reasons.append("距季線超過20%")
    penalty = min(20, penalty)
    total = max(0, min(100, raw_score - penalty))
    return {"total": total, "breakout_score": breakout_score, "trend_score": trend_score,
            "volume_score": volume_score, "entry_score": entry_score, "relative_score": rel_score,
            "penalty": penalty, "penalty_reason": "、".join(reasons) if reasons else "無過熱扣分",
            "dist20_pct": round(dist20, 2) if dist20 is not None else None,
            "breakout_type": "60日新高" if is_60d else ("20日新高" if is_20d else "未確認突破")}

def classify_radar_state(price):
    """Classify price direction and volume without inventing bullish evidence."""
    from selection_logic import radar_state
    return radar_state(price)


# ── 每日盤前變化偵測初始化 ──
# 放在 compute_screener_rows 定義之後，避免單檔主程式啟動時先引用尚未建立的名稱。
configure_daily_change_detector(
    get_db_connection=get_db_connection,
    release_db_connection=release_db_connection,
    compute_screener_rows=compute_screener_rows,
    fetch_taiex_summary=fetch_taiex_summary,
    fetch_quotes_bulk=fetch_quotes_bulk,
    fetch_stock_news=fetch_stock_news,
    fetch_institutional_data=fetch_institutional_data,
    get_consecutive_days=get_consecutive_days,
    get_user_watchlist=get_user_watchlist,
    compute_watchlist_scores=compute_watchlist_scores,
    get_notify_users=get_notify_users,
    get_all_watchlist_user_ids=get_all_watchlist_user_ids,
    stock_display_name=stock_display_name,
)
init_premarket_change_tables()


def build_review_body():
    """
    選股成效頁：把過去推薦過的名單拿現價回頭比對。

    刻意把「不利的數字」擺在跟有利的一樣顯眼的位置：勝率不到五成就顯示不到五成，
    輸給大盤就明講輸多少。一個不敢驗證自己的選股工具，跟隨便給建議沒有差別。
    """
    blocks = []
    for mode, label, note in [
        ("blackhorse", "黑馬",
         "長線評分：營收成長＋估值＋產業動能＋法人連續性"),
        ("radar", "雷達",
         "短線型態：帶量突破、法人買超"),
        ("turning", "轉折",
         "法人方向轉變且已達確認門檻的標的"),
    ]:
        ev = evaluate_picks(mode)
        if not ev:
            blocks.append(f"""
<div class="section-head"><h2>{label}</h2>
  <span class="section-note">{note}</span></div>
<div class="empty">還沒有累積推薦紀錄。<br><br>
<span style="font-size:12.5px">每個交易日收盤後會存下當天的前 5 名，
最快 5 個交易日後就能看到第一組成效數字。</span></div>""")
            continue

        hz = ev["horizons"]
        if not hz:
            blocks.append(f"""
<div class="section-head"><h2>{label}</h2>
  <span class="section-note">{note}</span></div>
<div class="callout">已累積 {ev['total_picks']} 筆推薦，
但都還不滿 5 個交易日，尚無法計算報酬。<br>
<span style="font-size:12.5px;color:var(--ink-faint)">
只統計已經走完該天期的樣本——推薦才兩天就算進「5 日報酬」，
等於把還沒走完的區間混進來，數字會失真。</span></div>""")
            continue

        cards, rows_html = [], []
        for period in ("5–19 日", "20–59 日", "60 日以上"):
            s = hz.get(period)
            if not s:
                continue
            cls = "up" if s["avg"] >= 0 else "down"
            vs = ""
            if s["market"] is not None:
                diff = s["avg"] - s["market"]
                vs = (f'<div class="total-sub" style="color:var(--ink-faint)">'
                      f'大盤 {s["market"]:+.1f}%・'
                      f'{"贏" if diff >= 0 else "輸"} {abs(diff):.1f}%</div>')
            cards.append(f"""
  <div><div class="total-label">推薦後 {period}</div>
       <div class="total-value num {cls}">{s['avg']:+.1f}%</div>
       <div class="total-sub" style="color:var(--ink-faint)">
         中位 {s['median']:+.1f}%・勝率 {s['win_rate']:.0f}%・{s['n']} 筆</div>
       {vs}</div>""")

            b, bp = s["best"]
            w, wp = s["worst"]
            rows_html.append(f"""
<div class="row">
  <div><span class="name">{period}</span>
       <span class="code">最好 / 最差</span></div>
  <div class="price num">{s['n']} 筆</div>
  <div class="meta">
    <span><em>最好</em> {bp['name']}（{bp['code']}）
      <span class="num up">{b:+.1f}%</span></span>
    <span><em>最差</em> {wp['name']}（{wp['code']}）
      <span class="num down">{w:+.1f}%</span></span>
  </div>
</div>""")

            sample_rows = []
            for sample in s.get("samples") or []:
                sample_date = sample.get("date")
                if hasattr(sample_date, "strftime"):
                    sample_date = sample_date.strftime("%m/%d")
                else:
                    sample_date = str(sample_date or "—")
                sample_name = html.escape(str(sample.get("name") or sample.get("code") or "未知"))
                sample_code = html.escape(str(sample.get("code") or "—"))
                sample_rank = sample.get("rank")
                rank_text = f"推薦 #{sample_rank}" if sample_rank else ""
                sample_ret = sample.get("ret")
                sample_market = sample.get("market")
                sample_excess = sample.get("excess")
                ret_text = f"{float(sample_ret):+.1f}%" if sample_ret is not None else "—"
                market_text = f"{float(sample_market):+.1f}%" if sample_market is not None else "無大盤資料"
                excess_text = f"{float(sample_excess):+.1f}%" if sample_excess is not None else "無法比較"
                ret_cls = "up" if sample_ret is not None and sample_ret >= 0 else "down" if sample_ret is not None else "flat"
                market_cls = "up" if sample_market is not None and sample_market >= 0 else "down" if sample_market is not None else "flat"
                excess_cls = "up" if sample_excess is not None and sample_excess >= 0 else "down" if sample_excess is not None else "flat"
                sample_rows.append(f"""
<div class="review-sample">
  <div class="review-sample-title"><b>{html.escape(str(sample_date))}　{sample_name}（{sample_code}）</b>
    <small>{rank_text}</small></div>
  <div class="review-sample-metrics">
    <span>個股 <b class="num {ret_cls}">{ret_text}</b></span>
    <span>大盤 <b class="num {market_cls}">{market_text}</b></span>
    <span>超額 <b class="num {excess_cls}">{excess_text}</b></span>
  </div>
</div>""")
            if sample_rows:
                rows_html.append(f"""
<details class="review-details">
  <summary>查看全部 {len(sample_rows)} 筆樣本（含大盤比較）</summary>
  <div class="review-samples">{"".join(sample_rows)}</div>
</details>""")

        pending = (f"　另有 {ev['pending']} 筆推薦未滿 5 日，尚未計入"
                   if ev["pending"] else "")
        blocks.append(f"""
<div class="section-head"><h2>{label}</h2>
  <span class="section-note">{note}</span></div>
<div class="dist"><span class="dist-item">累計推薦
  <b>{ev['total_picks']}</b> 筆</span>
  <span class="dist-note">{pending}</span></div>
<div class="totals">{''.join(cards)}</div>
<div class="rows">{''.join(rows_html)}</div>""")

    return f"""
<div class="tabs">
  <a href="/web/screener?mode=blackhorse">黑馬</a>
  <a href="/web/screener?mode=radar">雷達</a>
  <a href="/web/chips">籌碼超人</a>
  <a href="/web/screener?mode=review" class="on">成效</a>
  <a href="/web/screener?mode=turning">轉折觀察</a>
</div>
<div class="mode-note">
  把過去推薦過的名單拿現價回頭比對，看這套評分實際上有沒有用。
  只統計已走完該天期的樣本，並附上同期大盤報酬做對照——
  多頭時什麼都在漲，沒有對照組的話「平均 +5%」看不出是選股有效還是市場好。
</div>
{''.join(blocks)}
<div class="callout" style="margin-top:24px">
  <b>怎麼看這些數字</b><br>
  <span style="font-size:12.5px;color:var(--ink-faint)">
  ・樣本數少於 30 筆時，平均值很容易被一兩檔極端值帶著跑，參考價值有限。<br>
  ・中位數比平均值抗極端值，兩者差距大就代表少數幾檔主導了整體結果。<br>
  ・真正該看的是「贏過大盤多少」，而不是絕對報酬。<br>
  ・這是回頭檢視，不是預測；過去有效不保證未來有效。</span>
</div>"""


def _latest_pick_history_rows(mode, limit=5):
    """選股冷啟動時只讀最近成功快照，明確標示資料日，不冒充即時結果。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT pick_date, code, name, rank, score, price
            FROM pick_history
            WHERE mode = %s
            ORDER BY pick_date DESC, rank ASC
            LIMIT %s
            """,
            (str(mode).strip(), int(limit)),
        )
        rows = cur.fetchall()
        cur.close()
        return rows
    except Exception as exc:
        print(f"⚠️ 讀取最近選股快照失敗 {mode}: {exc}")
        return []
    finally:
        release_db_connection(conn)


def render_screener_fast_summary(mode):
    """選股台首屏：清楚標示這是前五名預覽，完整清單仍會自動載入。"""
    label = "雷達" if mode == "radar" else "黑馬"
    cached = _screener_cache.get(mode)
    cached_rows = []
    persisted = None
    radar_snapshot = None
    if mode == "radar":
        radar_snapshot = _load_recent_live_radar_snapshot(
            max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
    if radar_snapshot:
        # 盤中快照即使 rows 為空也代表掃描已完成；不能因零結果回退舊歷史。
        persisted = radar_snapshot
    radar_live_preview = mode == "radar" and not radar_snapshot
    if radar_snapshot:
        cached_rows = list(radar_snapshot.get("rows") or [])[:5]
    elif not radar_live_preview:
        if cached and time.time() - cached.get("at", 0) < SCREENER_CACHE_SECONDS:
            cached_rows = list(cached.get("rows") or [])[:5]
        if not cached_rows:
            candidate = _load_persisted_screener_snapshot(mode)
            if candidate and _screener_snapshot_is_recent(candidate, 3):
                persisted = candidate
                cached_rows = list(candidate.get("rows") or [])[:5]

    rows = []
    if radar_live_preview:
        source_label = "即時全市場掃描啟動中"
        source_date = f"行情請求時間 {taiwan_now().strftime('%Y-%m-%d %H:%M:%S')}"
    elif cached_rows or persisted is not None:
        source_label = ("盤中定時快照" if radar_snapshot else
                        ("目前快取結果" if not persisted else
                         "最近一次完整資料"))
        source_date = (str(radar_snapshot.get("scan_finished_at") or
                           radar_snapshot.get("source_date") or "未標日期")
                       if radar_snapshot else
                       (str(cached.get("source_date") or "未標日期")
                        if not persisted else
                        str(persisted.get("source_date") or "未標日期")))
        for i, row in enumerate(cached_rows):
            rank = int(row.get("rank") or i + 1)
            name = html.escape(str(row.get("name") or row.get("code") or ""))
            code = html.escape(str(row.get("code") or ""))
            if mode != "radar":
                detail = f"分數 {row.get('score')}"
            else:
                detail = str(row.get("breakout") or "雷達訊號")
            rows.append(
                '<div class="position-fast-row"><div><b>#' + str(rank) + ' ' + name
                + ' <span class="code">' + code + '</span></b><small>'
                + html.escape(detail) + '</small></div></div>')
    elif not radar_live_preview:
        history = _latest_pick_history_rows(mode, limit=5)
        source_label = "最近成功資料"
        source_date = str(history[0][0]) if history else "尚無歷史資料"
        for i, (pick_date, code, name, rank, score, price) in enumerate(history):
            display_rank = int(rank or i + 1)
            display_name = html.escape(str(name or code or ""))
            display_code = html.escape(str(code or ""))
            detail = (f"分數 {score}" if score is not None and mode != "radar"
                      else "最近成功結果")
            rows.append(
                '<div class="position-fast-row"><div><b>#' + str(display_rank)
                + ' ' + display_name + ' <span class="code">' + display_code
                + '</span></b><small>' + html.escape(detail)
                + '</small></div></div>')

    if not rows:
        rows = ['<div class="position-fast-empty">目前沒有可先顯示的資料；完整選股分析仍在建立中。</div>']

    if radar_snapshot:
        state_title = "已顯示最近一次盤中雷達資料"
        state_note = (f"每 {RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS // 60} 分鐘自動更新；"
                      "本次點擊直接讀資料，不重新掃描全市場。")
        preview_title = "盤中資料前 5 名"
        preview_note = "下一輪排程完成後自動更新"
    elif radar_live_preview:
        state_title = "即時雷達全市場掃描中"
        state_note = "正在重新取得全市場最新行情與雷達訊號；完成後才列出本次結果。"
        preview_title = "即時掃描完成後顯示結果"
        preview_note = "不展示舊報酬率"
    else:
        state_title = f"完整{label}分析載入中"
        state_note = "目前先顯示前 5 名預覽；系統正在補上完整清單、評分、型態、篩選、排序與產業分布。"
        preview_title = "前 5 名預覽"
        preview_note = "不是完整選股結果"

    style = """<style>
.screener-fast-card{background:#fff;border:1px solid #E5E5EA;border-radius:12px;padding:16px;margin:12px 0;box-shadow:0 3px 14px rgba(35,39,35,.05)}
.screener-fast-card h2{margin:0 0 5px;font-size:20px}
.screener-fast-card .position-fast-row{display:flex;gap:10px;padding:11px 0;border-top:1px solid #eee}
.screener-fast-card .position-fast-row:first-of-type{border-top:0}
.screener-fast-card .position-fast-row b{display:block;font-size:15px}
.screener-fast-card .position-fast-row small{color:var(--ink-soft);font-size:12px}
.screener-fast-note{color:var(--ink-soft);font-size:12px;line-height:1.6}
.screener-fast-state{display:flex;gap:10px;align-items:flex-start;margin:14px 0;padding:12px;border-radius:9px;background:#F2F2F7;border-left:3px solid var(--brass)}
.screener-fast-state-mark{width:9px;height:9px;margin-top:5px;border-radius:50%;background:var(--brass);box-shadow:0 0 0 4px rgba(139,105,52,.12)}
.screener-fast-state b{display:block;color:var(--ink);font-size:14px}
.screener-fast-state span{display:block;margin-top:3px;color:var(--ink-soft);font-size:12px;line-height:1.6}
.screener-fast-preview{margin-top:16px;padding-top:12px;border-top:1px solid #E5E5EA}
.screener-fast-preview-title{display:flex;justify-content:space-between;gap:10px;align-items:baseline;margin-bottom:3px}
.screener-fast-preview-title b{font-size:14px;color:var(--ink)}
.screener-fast-preview-title span{font-size:11px;color:var(--ink-faint)}
.screener-fast-features{margin-top:14px;padding:11px 12px;background:#FFFFFF;border:1px dashed #d9d6ca;border-radius:8px;color:var(--ink-soft);font-size:12px;line-height:1.7}
.screener-fast-features b{display:block;color:var(--ink);font-size:12.5px;margin-bottom:3px}
.screener-fast-skeleton{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.screener-fast-skeleton span{height:20px;width:70px;border-radius:999px;background:#EFEFF4}
.screener-fast-empty{padding:10px 0;color:var(--ink-soft);line-height:1.6}

/* V268: mobile leaderboard/robot detail hardening based on iPhone screenshots. */
#app-page-content .rank-rows,
#app-page-content .rank-rows * {
  box-sizing:border-box !important;
  min-width:0 !important;
}
#app-page-content .rank-rows .rank-card,
#app-page-content .rank-rows .rank-card > *,
#app-page-content .rank-rows .rank-card .rank-detail,
#app-page-content .rank-rows .rank-card .rank-detail-body,
#app-page-content .rank-rows .rank-card .bot-hold-list,
#app-page-content .rank-rows .rank-card .bot-history-list {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold {
  grid-template-columns:minmax(0,1fr) minmax(0,4.5rem) !important;
  grid-template-rows:auto auto auto auto !important;
  gap:4px 8px !important;
  padding:10px 0 !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-name {
  grid-column:1 !important; grid-row:1 !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-wt {
  grid-column:1 !important; grid-row:2 !important;
  text-align:left !important; white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-pct {
  grid-column:2 !important; grid-row:1 / span 2 !important;
  justify-self:stretch !important; align-self:center !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  padding:5px 4px !important; text-align:center !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
  font-size:clamp(11px,3.1vw,14px) !important; line-height:1.2 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-bar { grid-column:1 / -1 !important; grid-row:3 !important; }
#app-page-content .rank-rows .rank-card .bot-hold-meta { grid-column:1 / -1 !important; grid-row:4 !important; white-space:normal !important; overflow-wrap:anywhere !important; }
#app-page-content .rank-rows .rank-card .bot-cash-row {
  grid-template-columns:minmax(0,1fr) minmax(0,4rem) !important;
}
#app-page-content .rank-rows .rank-card .bot-cash-wt { grid-column:2 !important; white-space:normal !important; }
#app-page-content .rank-rows .rank-card .bot-cash-note { grid-column:1 / -1 !important; }
#app-page-content .rank-rows .rank-card .bot-history-row {
  display:grid !important; grid-template-columns:minmax(0,1fr) !important;
  gap:5px !important; width:100% !important; max-width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline-item {
  grid-template-columns:38px minmax(0,1fr) !important; column-gap:6px !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline:before { left:39px !important; }
#app-page-content .rank-rows .rank-card .bot-history-dot { left:35px !important; }
#app-page-content .rank-rows .rank-card .bot-history-left,
#app-page-content .rank-rows .rank-card .bot-history-content { min-width:0 !important; max-width:100% !important; }
#app-page-content .rank-situation-grid { grid-template-columns:repeat(2,minmax(0,1fr)) !important; }
#app-page-content .rank-situation-item,
#app-page-content .rank-situation-item small,
#app-page-content .rank-situation-item b,
#app-page-content .rank-situation-item .rank-situation-sub {
  min-width:0 !important; max-width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}
@media(max-width:480px) {
  #app-page-content .rank-rows .rank-card { padding-left:10px !important; padding-right:10px !important; }
  #app-page-content .rank-rows .rank-card .bot-virtual-card { padding:10px !important; }
  #app-page-content .rank-situation-item b { font-size:clamp(17px,5vw,24px) !important; }
}
</style>"""
    return style + f"""<section class="screener-fast-card" aria-live="polite">
  <h2>{label}選股分析</h2>
  <div class="screener-fast-note">{source_label}・資料日：{html.escape(source_date)}</div>
  <div class="screener-fast-state">
    <span class="screener-fast-state-mark" aria-hidden="true"></span>
    <div><b>{state_title}</b>
      <span>{state_note}</span>
    </div>
  </div>
  <div class="screener-fast-preview">
    <div class="screener-fast-preview-title"><b>{preview_title}</b><span>{preview_note}</span></div>
    {''.join(rows)}
  </div>
  <div class="screener-fast-features">
    <b>完整選股頁稍後會顯示</b>
    完整清單 ・ 分數與資料完整度 ・ 黑馬／雷達條件 ・ 篩選與排序 ・ 產業分布
    <div class="screener-fast-skeleton" aria-hidden="true"><span></span><span></span><span></span><span></span></div>
  </div>
</section>"""


def render_turning_observation_web_body(result, status_note=None):
    """轉折觀察完整網頁：三狀態清單與每檔觸發依據。"""
    items = result.get("items") or []
    data_date = result.get("data_date") or "未標日期"
    prior_days = int(result.get("prior_days") or 5)
    esc = html.escape
    # 突破組：法人已轉向、而且價格同步站上新高。
    # 兩個獨立訊號同時出現，比單一訊號有意義，所以獨立列在最前面。
    # 挑出來的標的會從原本的狀態區移走，不重複顯示——
    # 同一檔出現兩次會讓人第二次看到時愣一下，而突破區的標題已經帶了狀態資訊。
    # 已失效的不納入：那是條件已被破壞的標的，就算價格突破也不該擺在最上面。
    breakout_items = [x for x in items
                      if str(x.get("breakout") or "").startswith("突破")
                      and x.get("state") in ("confirmed", "observing")]
    breakout_codes = {str(x.get("code")) for x in breakout_items}

    state_defs = (("confirmed", "✅ 已確認", "價格、量能與法人方向已有多項同步"),
                  ("observing", "👀 觀察中", "已出現部分改變，尚未達確認門檻"),
                  ("invalid", "⚠️ 已失效", "原本轉折條件被目前價格結構破壞"))
    sections = []
    for state, label, note in state_defs:
        state_items = [x for x in items
                       if x.get("state") == state
                       and str(x.get("code")) not in breakout_codes]

        def render_turning_row(item, rank):
            close = item.get("close")
            pct = item.get("pct")
            close_text = f"{float(close):,.2f}" if close is not None else "—"
            pct_text = f"{float(pct):+.2f}%" if pct is not None else "漲跌資料不足"
            state = str(item.get("state") or "observing")
            direction = str(item.get("direction") or "neutral")
            flow_key = str(item.get("direction_flow") or "")
            flow_label = str(item.get("direction_flow_label") or "")
            if flow_key not in {"sell_to_buy", "buy_to_sell", "buying_strength", "selling_strength"}:
                legacy_label = str(item.get("direction_label") or "")
                event_type_fallback = str(item.get("event_type") or "")
                if legacy_label == "賣轉買" or event_type_fallback == "賣轉買" or "轉買" in event_type_fallback:
                    flow_key, flow_label = "sell_to_buy", "賣轉買"
                elif legacy_label == "買轉賣" or event_type_fallback == "買轉賣" or "轉賣" in event_type_fallback:
                    flow_key, flow_label = "buy_to_sell", "買轉賣"
                elif direction == "up":
                    flow_key, flow_label = "buying_strength", "買方增強"
                elif direction == "down":
                    flow_key, flow_label = "selling_strength", "賣方增強"
                else:
                    flow_key, flow_label = "unknown", "方向不明"
            if state == "invalid":
                state_text = "已失效"
                conclusion_label = "為何失效"
                conclusion = f"{flow_label}；{item.get('state_reason') or '失效原因資料不足'}"
            else:
                state_text = "已確認" if state == "confirmed" else "觀察中"
                conclusion_label = "目前判讀"
                event = str(item.get("event_type") or "法人方向變化")
                score = int(item.get("score") or 0)
                conclusion = (f"{flow_label}；{event}；目前符合 {score}/5 個轉折條件，"
                              f"{'已達確認門檻' if state == 'confirmed' else '尚未達確認門檻'}")
            details = [str(value) for value in
                       (item.get("reason_details") or item.get("reasons") or [])
                       if str(value).strip()]

            def first_fact(prefixes, fallback=None):
                for value in details:
                    if any(value.startswith(prefix) for prefix in prefixes):
                        return value
                return fallback or "資料不足"

            institutional = first_fact(("三大法人今日",),
                                       f"法人今日{('買超' if direction == 'up' else '賣超')} "
                                       f"{int(item.get('current_total_lots') or 0):+,} 張")
            price_fact = first_fact(("收盤",),
                                    f"收盤 {close_text}，20日均線資料不足")
            volume_fact = first_fact(("成交量",), "成交量資料不足")
            streak_fact = first_fact(("連續上漲", "連續下跌", "今日為近期", "今日翻黑"), None)
            support = str(item.get("support") or "資料不足")
            raw_resistance = item.get("resistance")
            # 「無壓力位」會讓人以為頭上淨空，但那只代表近 60 日內沒有更高價，
            # 更早的套牢區這個窗口看不到（實例：良維 270，6 月高點 375）。
            resistance = ("近60日創高" if raw_resistance in (None, "", "資料不足", "—", "-")
                          else str(raw_resistance))
            # 價格突破狀態。轉折判斷只看法人方向，價格有沒有同步突破是另一回事；
            # 標出來才分得出「法人轉買且價格站上新高」與「法人轉買但價格沒動」。
            breakout = str(item.get("breakout") or "")
            breakout_html = (f'　<span>價位</span> {esc(breakout)}'
                             if breakout else "")
            return f'''<div class="turning-row turning-state-{esc(state)}">
  <div class="turning-row-head"><b>#{rank} {esc(str(item.get("name") or item.get("code")))}</b>
    <span>{esc(str(item.get("code") or ""))}・<b class="turning-flow turning-flow-{esc(flow_key)}">{esc(flow_label)}</b>・<strong>{esc(state_text)}</strong></span></div>
  <div class="turning-price">{close_text} <span>{pct_text}</span></div>
  <div class="turning-conclusion"><b>{esc(conclusion_label)}</b><span>{esc(conclusion)}</span></div>
  <div class="turning-facts">
    <div class="turning-fact"><b>法人</b><span>{esc(institutional)}</span></div>
    <div class="turning-fact"><b>價格</b><span>{esc(price_fact)}</span></div>
    <div class="turning-fact"><b>量能</b><span>{esc(volume_fact)}</span></div>
    {f'<div class="turning-fact"><b>連續</b><span>{esc(streak_fact)}</span></div>' if streak_fact else ''}
  </div>
  <div class="turning-levels"><span>支撐</span> {esc(support)}　<span>壓力</span> {esc(resistance)}{breakout_html}</div>
</div>'''

        visible_rows = [render_turning_row(item, rank)
                        for rank, item in enumerate(state_items[:3], 1)]
        hidden_items = state_items[3:]
        if hidden_items:
            hidden_rows = [render_turning_row(item, rank)
                           for rank, item in enumerate(hidden_items, 4)]
            visible_rows.append(
                f'<details class="turning-more"><summary>查看其餘 {len(hidden_items)} 檔</summary>'
                f'{"".join(hidden_rows)}</details>')
        content = "".join(visible_rows) or '<div class="turning-empty">目前沒有符合此狀態的標的。</div>'
        sections.append(f'<section class="turning-section"><h2>{label}</h2><p>{note}</p>{content}</section>')

    # 突破區組完後插到最前面。與狀態區一樣前三檔直接顯示、其餘收合。
    def render_breakout_section():
        if not breakout_items:
            return ('<section class="turning-section turning-breakout">'
                    '<h2>🚀 突破</h2>'
                    '<p>法人已轉向，且價格同步站上近 60 日新高</p>'
                    '<div class="turning-empty">今日沒有同時符合的標的。'
                    '兩個條件要同時發生本來就不常見，空白是正常的。</div>'
                    '</section>')
        rows = [render_turning_row(item, rank)
                for rank, item in enumerate(breakout_items[:3], 1)]
        rest = breakout_items[3:]
        if rest:
            hidden = [render_turning_row(item, rank)
                      for rank, item in enumerate(rest, 4)]
            rows.append(
                f'<details class="turning-more"><summary>查看其餘 {len(rest)} 檔</summary>'
                f'{"".join(hidden)}</details>')
        return ('<section class="turning-section turning-breakout">'
                '<h2>🚀 突破</h2>'
                '<p>法人已轉向，且價格同步站上近 60 日新高'
                f'（{len(breakout_items)} 檔，已從下方狀態區移入）</p>'
                f'{"".join(rows)}</section>')

    sections.insert(0, render_breakout_section())
    return f'''<div class="tabs">
  <a href="/web/screener?mode=blackhorse">黑馬</a>
  <a href="/web/screener?mode=radar">雷達</a>
  <a href="/web/chips">籌碼超人</a>
  <a href="/web/screener?mode=review">成效</a>
  <a href="/web/screener?mode=turning" class="on">轉折觀察</a>
</div>
<div class="turning-meta">法人資料日：<b>{esc(str(data_date))}</b>　前 <b>{prior_days}</b> 個交易日平均作為方向比較</div>
{f'<div class="turning-refresh-note">{esc(str(status_note))}</div>' if status_note else ''}
<div class="mode-note">轉折觀察不預測未來，只整理現有真實價格、均線、量能與 T86 法人方向是否出現改變。第一次出現時可能只是觀察中；條件被破壞時標示為已失效。</div>
<style>
.turning-section{{background:#fff;border:1px solid #E5E5EA;border-radius:14px;padding:14px;margin:12px 0;box-shadow:0 3px 14px rgba(35,39,35,.05)}}
.turning-section h2{{margin:0 0 4px;font-size:20px;line-height:1.3}}
/* 突破區排在最前面，用黃銅左框與淡底跟其他狀態區區隔，
   但不放大字體或加重色塊——它只是把交集挑出來，不是更強的訊號。 */
.turning-breakout{{border-left:3px solid var(--brass);background:#FFFFFF}}
.turning-section>p{{margin:0 0 4px;color:var(--ink-soft);font-size:12px;line-height:1.5}}
.turning-row{{padding:13px 0;border-top:1px solid #eee;line-height:1.5}}
.turning-row-head{{display:flex;justify-content:space-between;gap:8px;align-items:baseline}}
.turning-flow{{font-size:13px;font-weight:800;white-space:nowrap}}
.turning-flow-sell_to_buy{{color:#A82A20}}
.turning-flow-buy_to_sell{{color:#155C42}}
.turning-flow-buying_strength{{color:#A82A20}}
.turning-flow-selling_strength{{color:#155C42}}
.turning-row-head b{{font-size:17px;overflow-wrap:anywhere}}
.turning-row-head span{{color:var(--ink-soft);font-size:12px;white-space:nowrap}}
.turning-row-head strong{{color:var(--brass)}}
.turning-price{{font-size:20px;font-weight:700;margin-top:3px}}
.turning-price span{{font-size:14px;color:var(--red);margin-left:5px}}
.turning-conclusion{{display:flex;gap:8px;align-items:flex-start;padding:9px 10px;margin-top:8px;background:#F9F9FB;border-left:3px solid var(--brass);border-radius:8px;font-size:12.5px;line-height:1.55}}
.turning-conclusion b{{flex:none;color:var(--brass)}}
.turning-conclusion span{{color:var(--ink);overflow-wrap:anywhere}}
.turning-facts{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;margin-top:9px}}
.turning-fact{{display:flex;gap:6px;align-items:flex-start;padding:8px 9px;background:#F9F9FB;border:1px solid #EFEFF4;border-radius:8px;font-size:12px;line-height:1.45;min-width:0}}
.turning-fact b{{color:var(--brass);flex:none;font-size:11px}}
.turning-fact span{{color:var(--ink-soft);overflow-wrap:anywhere}}
.turning-levels{{margin-top:8px;color:var(--ink-soft);font-size:12px;overflow-wrap:anywhere}}
.turning-levels span{{color:var(--brass);font-weight:700}}
.turning-more{{margin-top:8px;border-top:1px solid #eee;padding-top:8px}}
.turning-more summary{{cursor:pointer;color:var(--brass);font-weight:700;font-size:13px;padding:4px 0}}
.turning-more .turning-row:first-child{{border-top:1px solid #eee}}
.turning-empty{{color:var(--ink-soft);padding:8px 0}}
.turning-meta{{font-size:12px;color:var(--ink-soft);padding:8px 0;line-height:1.5}}
.turning-refresh-note{{padding:9px 11px;background:#F9F9FB;border-left:3px solid var(--brass);border-radius:8px;color:var(--ink-soft);font-size:12.5px;line-height:1.6}}
@media (max-width:480px){{.turning-facts{{grid-template-columns:1fr}}.turning-row-head b{{font-size:16px}}}}

/* V35 FINAL: Hero uses an embedded real Taipei 101 photo; +/- contribution follows the reference card/table layout. */
.daily-home{{max-width:760px!important;margin:0 auto!important;padding:0 0 96px!important;background:#F4F7FA!important;color:#172B43!important;overflow:visible!important}}
.daily-hero{{position:relative!important;min-height:0!important;height:auto!important;margin:0!important;padding:0!important;border-radius:0 0 26px 26px!important;overflow:hidden!important;color:#fff!important;background:#102B45!important;box-shadow:0 12px 30px rgba(20,39,58,.20)!important}}
.hero-101-photo{{position:relative!important;inset:auto!important;width:100%!important;height:auto!important;aspect-ratio:1000 / 578!important;object-fit:cover!important;object-position:center center!important;display:block!important;z-index:1!important;opacity:1!important;transform:none!important;background:#102B45!important}}
.daily-hero>.hero-101-photo{{z-index:1!important}}
.daily-hero:before{{content:""!important;position:absolute!important;inset:0!important;z-index:2!important;pointer-events:none!important;background:linear-gradient(90deg,rgba(7,25,43,.72) 0%,rgba(7,25,43,.42) 34%,rgba(7,25,43,.04) 68%),linear-gradient(180deg,rgba(7,25,43,0) 45%,rgba(7,25,43,.66) 100%)!important}}
.daily-hero:after{{content:none!important}}
.daily-hero>*{{position:relative!important;z-index:2!important}}
.daily-hero h1{{font-size:31px!important;font-weight:800!important;letter-spacing:-.03em!important;text-shadow:0 2px 14px rgba(0,0,0,.30)!important}}
.daily-hero>p{{font-size:14px!important;color:#F2F7FB!important;text-shadow:0 1px 8px rgba(0,0,0,.28)!important}}
.market-strip>span{{background:rgba(255,255,255,.95)!important;border:1px solid rgba(255,255,255,.8)!important;box-shadow:0 6px 18px rgba(0,0,0,.14)!important}}
.hero-summary-panel,.hero-quote-panel{{background:rgba(8,29,48,.56)!important;border-color:rgba(255,255,255,.22)!important;backdrop-filter:blur(9px)!important}}
.portfolio-highlights{{display:none!important}}

/* +/- 貢獻：只改這一區；兩張主卡固定並排，下方才是明細。 */
.contribution-card{{margin:0!important;padding:0 0 4px!important;background:#fff!important;border:0!important;border-radius:0!important;box-shadow:none!important;overflow:hidden!important}}
.contribution-card .contribution-basis-notice,.contribution-card .impact-stale{{display:none!important}}
.impact-leads{{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(0,1fr)!important;gap:9px!important;margin:0 0 6px!important}}
.impact-leads>div{{min-width:0!important}}
.impact-lead{{box-sizing:border-box!important;min-width:0!important;height:160px!important;padding:15px 14px 13px!important;border-radius:14px!important;border:1px solid transparent!important;display:flex!important;flex-direction:column!important;justify-content:flex-start!important;background:#fff!important}}
.impact-lead.impact-up{{background:#FFF3F1!important;border-color:#F2D4CF!important}}
.impact-lead.impact-down{{background:#F1F9F5!important;border-color:#D4E9DE!important}}
.impact-lead small{{display:block!important;margin:0 0 8px!important;color:#788797!important;font-size:11px!important;line-height:1.25!important;font-weight:700!important}}
.impact-lead h3{{margin:0 0 8px!important;color:#1B2F45!important;font-size:21px!important;line-height:1.2!important;font-weight:800!important;letter-spacing:-.035em!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}}
.impact-lead p{{margin:0!important;color:#7B8793!important;font-size:10.5px!important;line-height:1.55!important}}
.impact-lead>strong{{display:block!important;margin-top:auto!important;padding-top:10px!important;color:inherit!important;font-size:11px!important;line-height:1.2!important;font-weight:700!important}}
.impact-lead>strong span{{display:block!important;font-size:11px!important;font-weight:700!important}}
.impact-lead>strong b{{display:block!important;margin-top:3px!important;font-size:27px!important;line-height:1!important;font-weight:850!important;letter-spacing:-.04em!important}}
.impact-lead.impact-up>strong,.impact-up>strong b{{color:#D74B43!important}}
.impact-lead.impact-down>strong,.impact-down>strong b{{color:#159B68!important}}
.impact-details{{margin:0!important;border-top:1px solid #E8EDF2!important}}
.impact-details summary{{list-style:none!important;cursor:pointer!important;padding:14px 4px!important;color:#526B82!important;font-size:13px!important;font-weight:800!important;line-height:1.25!important}}
.impact-details summary::-webkit-details-marker{{display:none!important}}
.impact-details summary:before{{content:'⌄';display:inline-block;margin-right:6px;color:#7C8FA2!important;transform:translateY(-1px)!important}}
.impact-details[open] summary:before{{content:'⌃'!important}}
.impact-detail-row{{display:grid!important;grid-template-columns:28px minmax(0,1fr) auto!important;gap:9px!important;align-items:center!important;padding:11px 4px!important;border-top:1px solid #EDF1F4!important;min-height:62px!important;background:#fff!important}}
.impact-rank{{width:26px!important;height:26px!important;display:flex!important;align-items:center!important;justify-content:center!important;border-radius:50%!important;background:#F1F3F5!important;color:#8291A0!important;font-size:11px!important;font-weight:700!important}}
.impact-detail-name{{min-width:0!important}}
.impact-detail-name b{{display:block!important;color:#25384C!important;font-size:16px!important;line-height:1.25!important;font-weight:750!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}}
.impact-detail-name small{{display:block!important;margin-top:4px!important;color:#8A98A7!important;font-size:10.5px!important;line-height:1.45!important}}
.impact-detail-row>strong{{white-space:nowrap!important;text-align:right!important;font-size:13px!important;font-weight:800!important}}
.impact-detail-row>strong.up{{color:#D74B43!important}}.impact-detail-row>strong.down{{color:#159B68!important}}
.impact-realized{{display:none!important}}
.contribution-footnote{{display:none!important}}
@media(max-width:640px){{
 .daily-hero{{min-height:0!important;height:auto!important;padding:0!important}}
 .hero-101-photo{{width:100%!important;height:auto!important;aspect-ratio:1000 / 633!important;object-fit:contain!important;object-position:center!important}}
 .daily-hero h1{{font-size:27px!important}}
 .impact-leads{{grid-template-columns:1fr 1fr!important;gap:10px!important}}
 .impact-lead{{height:160px!important;padding:14px 12px 12px!important;border-radius:14px!important}}
 .impact-lead small{{font-size:10px!important;margin-bottom:7px!important}}
 .impact-lead h3{{font-size:18px!important;margin-bottom:7px!important}}
 .impact-lead p{{font-size:9.5px!important;line-height:1.5!important}}
 .impact-lead>strong{{font-size:10px!important;padding-top:8px!important}}
 .impact-lead>strong span{{font-size:10px!important}}
 .impact-lead>strong b{{font-size:21px!important}}
 .impact-details summary{{padding:13px 3px!important;font-size:13px!important}}
 .impact-detail-row{{grid-template-columns:26px minmax(0,1fr) auto!important;gap:7px!important;padding:11px 2px!important}}
 .impact-detail-name b{{font-size:15px!important}}
 .impact-detail-name small{{font-size:10px!important}}
 .impact-detail-row>strong{{font-size:12px!important}}
}}

/* V48 UI upgrade: one authoritative contribution geometry + first-layer MACD. */
.impact-leads{{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;align-items:stretch!important;gap:10px!important}}
.impact-leads>div{{display:flex!important;min-width:0!important;height:184px!important}}
.impact-lead{{width:100%!important;height:184px!important;min-height:184px!important;max-height:184px!important;box-sizing:border-box!important;display:flex!important;flex-direction:column!important}}
.impact-lead>strong{{margin-top:auto!important}}
.wb-macd{{display:inline-flex;align-items:center;margin:5px 5px 0 0;padding:3px 7px;border-radius:999px;font-size:10px;font-weight:900;line-height:1.2;letter-spacing:.01em}}
.wb-macd.up{{background:#FDEBE9;color:#C9362E;border:1px solid #F3C8C4}}
.wb-macd.down{{background:#E9F6EF;color:#08784D;border:1px solid #C8E6D7}}
.wb-macd.flat{{background:#EEF2F5;color:#687888;border:1px solid #DDE4EA}}
@media(max-width:640px){{
 .impact-leads{{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:8px!important}}
 .impact-leads>div{{height:168px!important}}
 .impact-lead{{height:168px!important;min-height:168px!important;max-height:168px!important;padding:13px 11px 11px!important}}
 .impact-lead h3{{font-size:18px!important}}
 .impact-lead p{{font-size:10px!important;line-height:1.45!important}}
 .impact-lead>strong{{padding-top:7px!important}}
 .impact-lead>strong b{{font-size:20px!important}}
 .wb-macd{{font-size:9px;padding:3px 6px}}
}}

/* V45 RESPONSIVE: 同一份首頁同時適配手機與電腦，不再把桌面版縮成手機窄欄。 */
.daily-home{{width:100%!important;max-width:1180px!important;margin:0 auto!important;box-sizing:border-box!important;padding:0 18px 96px!important;background:#F4F7FA!important;overflow-x:hidden!important}}
.daily-home *{{box-sizing:border-box}}
.daily-hero{{width:100%!important}}
.hero-101-photo{{width:100%!important;display:block!important}}
.home-portfolio-card,.daily-card,.position-journal,.home-detail-collapse{{width:100%!important}}
.home-portfolio-grid{{display:grid!important;grid-template-columns:repeat(4,minmax(0,1fr))!important;gap:10px!important}}
.impact-leads{{width:100%!important}}
.impact-details{{width:100%!important}}
.position-journal-table{{width:100%!important;overflow-x:auto!important}}
@media(min-width:900px){{
 .daily-home{{padding-left:24px!important;padding-right:24px!important}}
 .daily-hero{{border-radius:0 0 28px 28px!important}}
 .hero-101-photo{{aspect-ratio:16/7!important;object-fit:cover!important;object-position:center 52%!important}}
 .daily-hero h1{{font-size:clamp(30px,3vw,40px)!important}}
 .market-strip{{grid-template-columns:repeat(3,minmax(0,1fr))!important;gap:10px!important}}
 .market-strip>span{{padding:13px 15px!important}}
 .market-strip b{{font-size:21px!important}}
 .home-portfolio-card{{padding:20px!important;border-radius:16px!important}}
 .home-portfolio-grid{{gap:12px!important}}
 .impact-leads{{gap:12px!important}}
 .impact-lead{{min-height:176px!important;height:auto!important;padding:18px!important}}
 .impact-lead h3{{font-size:24px!important}}
 .impact-lead p{{font-size:12px!important}}
 .impact-lead>strong b{{font-size:27px!important}}
 .impact-detail-row{{min-height:68px!important;padding:12px 8px!important}}
 .impact-detail-name b{{font-size:17px!important}}
 .impact-detail-name small{{font-size:11.5px!important}}
 .daily-card{{padding:18px!important;border-radius:16px!important}}
 .daily-section-title h2{{font-size:20px!important}}
 .position-journal-head{{padding:17px 20px!important}}
}}
@media(min-width:1280px){{
 .daily-home{{max-width:1240px!important;padding-left:30px!important;padding-right:30px!important}}
 .daily-hero{{display:grid!important;grid-template-columns:minmax(0,1.35fr) minmax(360px,.65fr)!important;align-items:end!important}}
 .hero-101-photo{{grid-column:1/-1;grid-row:1;aspect-ratio:16/6!important}}
 .daily-hero:before{{z-index:2!important}}
 .daily-hero>*:not(.hero-101-photo){{position:relative!important;z-index:3!important}}
 .daily-hero .market-strip{{max-width:620px!important}}
}}
@media(max-width:899px){{
 .daily-home{{max-width:760px!important;padding-left:12px!important;padding-right:12px!important}}
}}
@media(max-width:640px){{
 .daily-home{{width:100%!important;max-width:100%!important;padding-left:0!important;padding-right:0!important;padding-bottom:82px!important}}
 .daily-hero{{width:100%!important;border-radius:0 0 18px 18px!important}}
 .hero-101-photo{{width:100%!important;aspect-ratio:1000/633!important;object-fit:cover!important;object-position:center 48%!important}}
 .home-portfolio-card,.daily-card{{border-radius:12px!important;margin-left:0!important;margin-right:0!important}}
 .home-portfolio-grid{{grid-template-columns:repeat(2,minmax(0,1fr))!important}}
 .home-metric-main{{grid-column:span 2!important}}
 .impact-leads{{grid-template-columns:1fr 1fr!important;gap:9px!important}}
 .impact-lead{{height:160px!important;min-height:160px!important;padding:14px 11px 12px!important}}
 .impact-lead h3{{font-size:18px!important}}
 .impact-lead p{{font-size:9.5px!important}}
 .impact-detail-row{{grid-template-columns:26px minmax(0,1fr) auto!important;gap:7px!important}}
}}
/* V46: financial-market visual, no photography. */
.daily-fast-hero{{position:relative!important;overflow:hidden!important;background:linear-gradient(135deg,#07192D 0%,#0B3150 52%,#0E4A6E 100%)!important;color:#fff!important;box-shadow:0 12px 30px rgba(5,25,45,.20)!important}}
.daily-fast-finance-visual{{position:absolute!important;inset:0!important;overflow:hidden!important;pointer-events:none!important;background:radial-gradient(circle at 78% 20%,rgba(51,167,225,.18),transparent 32%),linear-gradient(135deg,rgba(255,255,255,.025),transparent 55%)!important}}
.finance-grid{{position:absolute!important;inset:0!important;opacity:.28!important;background-image:linear-gradient(rgba(151,197,224,.14) 1px,transparent 1px),linear-gradient(90deg,rgba(151,197,224,.14) 1px,transparent 1px)!important;background-size:42px 42px!important;mask-image:linear-gradient(90deg,transparent 0%,#000 30%,#000 100%)!important}}
.finance-chart{{position:absolute!important;right:5%!important;bottom:13%!important;width:46%!important;height:55%!important;display:flex!important;align-items:flex-end!important;justify-content:space-between!important;gap:9px!important;opacity:.9!important}}
.finance-chart i{{position:relative!important;display:block!important;width:9%!important;min-width:8px!important;border-radius:2px!important;background:linear-gradient(180deg,#58D7A6,#16966D)!important}}
.finance-chart i:before{{content:""!important;position:absolute!important;left:50%!important;top:-15px!important;bottom:-11px!important;width:1px!important;transform:translateX(-50%)!important;background:rgba(128,226,192,.75)!important}}
.finance-chart i:nth-child(1){{height:24%!important}}.finance-chart i:nth-child(2){{height:37%!important}}.finance-chart i:nth-child(3){{height:30%!important;background:linear-gradient(180deg,#F16B72,#C43F4B)!important}}.finance-chart i:nth-child(4){{height:47%!important}}.finance-chart i:nth-child(5){{height:42%!important;background:linear-gradient(180deg,#F16B72,#C43F4B)!important}}.finance-chart i:nth-child(6){{height:60%!important}}.finance-chart i:nth-child(7){{height:75%!important}}.finance-chart i:nth-child(8){{height:92%!important}}
.finance-line{{position:absolute!important;right:3%!important;bottom:17%!important;width:50%!important;height:48%!important;border-top:2px solid rgba(106,220,178,.8)!important;transform:skewY(-12deg) rotate(-3deg)!important;filter:drop-shadow(0 0 7px rgba(106,220,178,.18))!important}}
.finance-line:after{{content:""!important;position:absolute!important;right:0!important;top:-6px!important;width:10px!important;height:10px!important;border-radius:50%!important;background:#74E3BC!important;box-shadow:0 0 0 5px rgba(116,227,188,.10)!important}}
.finance-watermark{{position:absolute!important;right:5%!important;top:12%!important;font-size:9px!important;letter-spacing:.24em!important;color:rgba(194,221,238,.30)!important;font-weight:800!important}}
.daily-fast-hero-copy{{position:relative!important;z-index:4!important;background:linear-gradient(90deg,rgba(5,21,37,.92) 0%,rgba(5,21,37,.64) 48%,rgba(5,21,37,.10) 100%)!important}}
.daily-fast-hero-copy .daily-fast-market span{{background:rgba(255,255,255,.94)!important}}
.hero-finance-visual{{display:none!important}}

/* V47: financial hero stays; contribution cards are truly equal-height at every breakpoint. */
.impact-leads{{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;grid-auto-rows:1fr!important;align-items:stretch!important;gap:12px!important;width:100%!important}}
.impact-leads>div{{min-width:0!important;width:100%!important;height:100%!important;display:flex!important;align-items:stretch!important;align-self:stretch!important}}
.impact-lead{{width:100%!important;height:100%!important;min-height:176px!important;box-sizing:border-box!important;overflow:hidden!important;display:flex!important;flex-direction:column!important}}
.impact-lead>strong{{margin-top:auto!important}}
@media(max-width:760px){{
 .daily-fast-hero{{border-radius:0 0 18px 18px!important}}
 .daily-fast-hero-copy{{padding:70px 14px 13px!important}}
 .daily-fast-hero-copy h1{{font-size:25px!important}}
 .daily-fast-hero-copy .daily-fast-market{{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:6px!important}}
 .finance-chart{{right:2%!important;width:58%!important;height:48%!important;bottom:15%!important;gap:6px!important;opacity:.66!important}}
 .finance-watermark{{right:4%!important;top:9%!important;font-size:7px!important}}
 .impact-leads{{grid-template-columns:repeat(2,minmax(0,1fr))!important;grid-auto-rows:1fr!important;gap:9px!important}}
 .impact-leads>div{{height:100%!important}}
 .impact-lead{{height:100%!important;min-height:176px!important;padding:14px 11px 12px!important}}
}}
</style>
{"".join(sections)}
<div class="callout"><b>資料限制</b><br><span style="font-size:12.5px;color:var(--ink-faint)">法人資料需等 T86 更新；資料不足時不建立訊號。轉折狀態是規則式觀察，不構成投資建議。</span></div>'''


def _workbench_text(value, fallback="未標示"):
    text = str(value or "").strip()
    return text if text else fallback


def _workbench_chase_warning(close, ma20, ma60):
    """回傳卡片上的最高均線乖離風險與明確追高警戒線。"""
    candidates = []
    try:
        if close is None:
            return ""
        close = float(close)
        if ma20 not in (None, 0):
            dist = (close - float(ma20)) / float(ma20) * 100
            if dist >= 10:
                candidates.append((dist / 10.0, dist, "月線", 10.0))
        if ma60 not in (None, 0):
            dist = (close - float(ma60)) / float(ma60) * 100
            if dist >= 20:
                candidates.append((dist / 20.0, dist, "季線", 20.0))
    except (TypeError, ValueError, ZeroDivisionError):
        return ""
    if not candidates:
        return ""
    _, actual, line_name, threshold = max(candidates, key=lambda item: item[0])
    return f"⚠️ 注意追高｜{line_name}乖離 +{actual:.1f}%（追高警戒線 +{threshold:.0f}%）"


def _workbench_display_name(raw, code):
    """工作台名稱回填：沿用正式名稱表；測試或名稱表未載入時安全退回代號。"""
    candidate = raw.get("name") or raw.get("stock_name") or raw.get("display_name")
    if candidate:
        return _workbench_text(candidate, code)
    try:
        fallback = stock_display_name(code, fallback=code)
    except Exception:
        fallback = code
    return _workbench_text(fallback, code)


def _workbench_screener_rows(mode, snapshot=None):
    """把黑馬／雷達已保存列轉為前端工作台資料，不呼叫完整選股計算。"""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    rows = snapshot.get("rows") if isinstance(snapshot.get("rows"), list) else []
    if mode == "radar":
        rows = _radar_rule_picks(rows)
    normalized = []
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not re.fullmatch(r"\d{4}", code) or is_etf(code):
            continue
        quality_detail = raw.get("data_quality") if isinstance(raw.get("data_quality"), dict) else {}
        quality = (quality_detail.get("valid") if quality_detail else raw.get("data_quality"))
        quality_num = _workbench_number(quality, 0)
        source_label = "黑馬" if mode == "blackhorse" else "雷達"
        raw_radar_state = _workbench_text(raw.get("radar_state"), "")
        raw_breakout = _workbench_text(raw.get("breakout"), "")
        # 使用者只需要可行動的突破／帶量型態；「價格強、量能普通」不佔用狀態欄。
        display_radar_state = ("" if raw_radar_state == "價格強、量能普通" and not raw_breakout
                               else raw_radar_state)
        signal = (display_radar_state if mode == "radar" else raw_breakout)
        # 技術面標籤接在訊號後面。只標真正少見的：
        # 20/60 均線的黃金／死亡交叉，以及 MACD 金叉／死叉。
        # 「站上季線」不標——多頭時大半標的都符合，標了等於沒標。
        #
        # 兩個同時出現時會併排顯示（例如「黃金交叉・MACD 金叉」），
        # 那是兩個獨立指標同步，比單一訊號有分量。
        tech_tags = []
        ma_cross = str(raw.get("ma_cross") or "")
        if ma_cross in ("黃金交叉", "死亡交叉"):
            tech_tags.append(ma_cross)
        macd_cross = str(raw.get("macd_cross") or "")
        if macd_cross in ("MACD 金叉", "MACD 死叉"):
            tech_tags.append(macd_cross)
        if tech_tags:
            joined = "・".join(tech_tags)
            signal = f"{signal}・{joined}" if signal else joined
        normalized.append({
            "source": source_label,
            "code": code,
            "name": _workbench_display_name(raw, code),
            "industry": _workbench_text(raw.get("industry"), "未分類"),
            "score": (None if mode == "radar" else _workbench_number(raw.get("score"))),
            "legacy_score": _workbench_number(raw.get("score")),
            "price": _workbench_number(raw.get("close")),
            "quote_date": raw.get("quote_date"),
            "quote_stale": bool(mode == "blackhorse" and (snapshot.get("source_meta") or {}).get("quote_date") and raw.get("quote_date") != (snapshot.get("source_meta") or {}).get("quote_date")),
            "change_pct": _workbench_number(raw.get("pct")),
            "metric_label": "當日漲跌",
            "institutional_lots": _workbench_number(raw.get("cum_lots")),
            "institutional_amount": _workbench_number(raw.get("institutional_amount") or raw.get("cum_amount") or raw.get("institution_amount")),
            "foreign_lots": _workbench_number(raw.get("foreign_lots") or raw.get("foreign_cum_lots")),
            "trust_lots": _workbench_number(raw.get("trust_lots") or raw.get("investment_trust_lots")),
            "signal": _workbench_text(signal, ""),
            "macd_cross": macd_cross if macd_cross in ("MACD 金叉", "MACD 死叉") else "",
            "ma_cross": ma_cross if ma_cross in ("黃金交叉", "死亡交叉") else "",
            "quality": quality_num,
            "rev": _workbench_number(raw.get("rev")),
            "val": _workbench_number(raw.get("val")),
            "mom": _workbench_number(raw.get("mom")),
            "streak_score": _workbench_number(raw.get("streak_score")),
            "chip": _workbench_number(raw.get("chip")),
            "caps": list(raw.get("caps")) if isinstance(raw.get("caps"), (list, tuple)) else None,
            "val_desc": _workbench_text(raw.get("val_desc"), ""),
            "mom_desc": _workbench_text(raw.get("mom_desc"), ""),
            "radar_state": display_radar_state,
            "turnover": (_official_turnover_billion(
                code, raw.get("quote_date") or snapshot.get("source_date"))
                or _workbench_number(raw.get("turnover"))),
            "pe": _workbench_number(raw.get("pe")),
            "peg": _workbench_number(raw.get("peg")),
            "yield": _workbench_number(raw.get("yield")),
            "pb": _workbench_number(raw.get("pb")),
            "pos": _workbench_number(raw.get("pos")),
            "ma20": _workbench_number(raw.get("ma20")),
            "ma60": _workbench_number(raw.get("ma60")),
            # 顯示最需要注意的均線乖離：月線警戒線 10%，季線警戒線 20%。
            # 卡片同時寫出實際乖離與警戒門檻，避免只顯示籠統的「最高風險」。
            "chase_risk": _workbench_chase_warning(
                _workbench_number(raw.get("close")),
                _workbench_number(raw.get("ma20")),
                _workbench_number(raw.get("ma60")),
            ),
            "category": _workbench_text(raw.get("category"), "未分類"),
            "score_policy": ("金融股不評分，僅列事實供判讀"
                             if raw.get("category") == "金融" and raw.get("score") is None else ""),
            "buy_days": _workbench_number(raw.get("buy_days"), 0),
            "up_streak": _workbench_number(raw.get("up_streak"), 0),
            "cum_yoy": _workbench_number(raw.get("cum_yoy")),
            "detail": {
                "radar_score": (raw.get("radar_score_detail") if mode == "radar" and isinstance(raw.get("radar_score_detail"), dict) else None),
                "source_date": str(snapshot.get("source_date") or "未標日期"),
                "breakout": _workbench_text(raw.get("breakout"), ""),
                "high_status": _workbench_text(raw.get("high_status") or raw.get("position_status"), ""),
                "radar_state": display_radar_state,
                "raw_radar_state": raw_radar_state,
                "category": _workbench_text(raw.get("category"), ""),
                "score_policy": ("金融股不評分，僅列事實供判讀"
                                 if raw.get("category") == "金融" and raw.get("score") is None else ""),
                "caps": list(raw.get("caps")) if isinstance(raw.get("caps"), (list, tuple)) else None,
                "val_desc": _workbench_text(raw.get("val_desc"), ""),
                "mom_desc": _workbench_text(raw.get("mom_desc"), ""),
                "streak": _workbench_number(raw.get("streak") or raw.get("up_streak")),
                "buy_days": _workbench_number(raw.get("buy_days"), 0),
                "revenue_yoy": _workbench_number(raw.get("revenue_yoy")),
                "revenue_period": _workbench_text(raw.get("revenue_period"), ""),
                "volume_shares": _workbench_number(raw.get("volume_shares"), 0),
                "vol_ratio": _workbench_number(raw.get("vol_ratio")),
                "support": _workbench_number(raw.get("support")),
                "resistance": _workbench_number(raw.get("resistance")),
                "institutional_amount": _workbench_number(raw.get("institutional_amount") or raw.get("cum_amount") or raw.get("institution_amount")),
                "foreign_lots": _workbench_number(raw.get("foreign_lots") or raw.get("foreign_cum_lots")),
                "trust_lots": _workbench_number(raw.get("trust_lots") or raw.get("investment_trust_lots")),
                "pe": _workbench_number(raw.get("pe")),
                "peg": _workbench_number(raw.get("peg")),
                "turnover": _workbench_number(raw.get("turnover")),
                "score_breakdown": "營收／估值／產業／連續性／籌碼技術" if any(raw.get(k) is not None for k in ("rev", "val", "mom", "streak_score", "chip")) else "",
                "data_quality": quality_detail,
            },
        })
    if mode == "radar":
        for rank, item in enumerate(normalized, 1):
            item["radar_rank"] = rank
    return normalized


def _workbench_turning_rows(snapshot):
    """轉折觀察只讀共享快照；保留方向與確認狀態，不把規則訊號改寫成買賣建議。"""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    rows = []
    for raw in snapshot.get("items") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not re.fullmatch(r"\d{4}", code):
            continue
        state = str(raw.get("state") or "").strip()
        direction = str(raw.get("direction") or "").strip()
        flow_key = str(raw.get("direction_flow") or "").strip()
        flow = str(raw.get("direction_flow_label") or "").strip()
        # 舊轉折快照尚未一定有 direction_flow；與既有轉折頁使用同一套
        # event_type／方向相容規則，不能把「轉強／轉弱」泛稱成唯一可見資訊。
        if flow_key not in {"sell_to_buy", "buy_to_sell", "buying_strength", "selling_strength"}:
            legacy_label = str(raw.get("direction_label") or "")
            event_type = str(raw.get("event_type") or "")
            if legacy_label == "賣轉買" or event_type == "賣轉買" or "轉買" in event_type:
                flow_key, flow = "sell_to_buy", "賣轉買"
            elif legacy_label == "買轉賣" or event_type == "買轉賣" or "轉賣" in event_type:
                flow_key, flow = "buy_to_sell", "買轉賣"
            elif direction == "up":
                flow_key, flow = "buying_strength", "買方增強"
            elif direction == "down":
                flow_key, flow = "selling_strength", "賣方增強"
            else:
                flow_key, flow = "unknown", "方向待確認"
        state_label = str(raw.get("state_label") or {
            "confirmed": "已確認", "observing": "觀察中", "invalid": "已失效"}.get(state, "狀態待確認"))
        details = raw.get("reason_details") if isinstance(raw.get("reason_details"), list) else []
        rows.append({
            "source": "轉折",
            "code": code,
            "name": _workbench_display_name(raw, code),
            "industry": _workbench_text(raw.get("industry"), "轉折觀察"),
            "score": None,
            "turning_score": _workbench_number(raw.get("score"), 0),
            "price": _workbench_number(raw.get("close") or raw.get("current_close") or raw.get("price")),
            "change_pct": _workbench_number(raw.get("pct") or raw.get("change_pct")),
            "metric_label": "當日漲跌",
            "institutional_lots": _workbench_number(raw.get("current_total_lots")),
            "signal": (f"{flow}／{state_label}"
                       + (f"・{raw.get('breakout')}" if raw.get("breakout") else "")),
            "quality": _workbench_number(raw.get("score")),
            "detail": {
                "source_date": str(snapshot.get("data_date") or "未標日期"),
                # 價格突破狀態。轉折只判斷法人方向，價格是否同步突破是另一回事，
                # 標出來才分得出「法人轉買且價格站上新高」與「法人轉買但價格沒動」。
                "breakout": str(raw.get("breakout") or "—"),
                "state": state or "未標示",
                "state_label": state_label,
                "flow": flow,
                "flow_key": flow_key,
                "event_type": _workbench_text(raw.get("event_type"), ""),
                "consensus": _workbench_text(raw.get("consensus"), ""),
                "state_reason": _workbench_text(raw.get("state_reason"), ""),
                "reasons": [str(item) for item in details if str(item).strip()],
                "invalid_reasons": [str(item) for item in (raw.get("invalid_reasons") or []) if str(item).strip()],
                "turning_score": _workbench_number(raw.get("score"), 0),
                "current": raw.get("current") if isinstance(raw.get("current"), dict) else {},
                "prior_avg": raw.get("prior_avg") if isinstance(raw.get("prior_avg"), dict) else {},
                "price_date": str(raw.get("price_date") or ""),
                "investor_changes": [str(x) for x in (raw.get("investor_changes") or [])],
                "current_total_lots": _workbench_number(raw.get("current_total_lots")),
                "magnitude_ratio": _workbench_number(raw.get("magnitude_ratio")),
                "support": _workbench_number(raw.get("support")),
                "resistance": _workbench_number(raw.get("resistance")),
                "vol_ratio": _workbench_number(raw.get("vol_ratio")),
            },
        })
    return rows


def _etf_breakdown_text(raw):
    """
    把 ETF 的分數細項壓成一行，例如
    「超額 24.0/30・報酬 14.2/20・配息 9.1/15・回撤 12.0/15・波動 待確認/10」。

    口徑與網頁 ETF 頁一致：某個因子的原始數據缺失時標「待確認」，
    不寫成 0——那會讓資料不全的標的看起來像表現差。
    """
    breakdown = (raw or {}).get("score_breakdown") or {}
    category = str((raw or {}).get("category") or "")
    weights = ETF_CATEGORY_SCORE_WEIGHTS.get(category) or {}
    if not weights:
        return ""
    available = {
        "同期超額報酬": raw.get("excess_pct") is not None,
        "絕對價格報酬": raw.get("return_pct") is not None,
        "配息殖利率": raw.get("distribution_score_yield_pct") is not None,
        "回撤控制": raw.get("max_drawdown_pct") is not None,
        "波動控制": raw.get("volatility_pct") is not None,
        "資料完整度": raw.get("observations") is not None,
    }
    short = {"同期超額報酬": "超額", "絕對價格報酬": "報酬", "配息殖利率": "配息",
             "回撤控制": "回撤", "波動控制": "波動", "資料完整度": "完整度"}
    parts = []
    for label, weight in weights.items():
        name = short.get(label, label)
        if not available.get(label, True):
            parts.append(f"{name} 待確認/{int(weight)}")
            continue
        try:
            parts.append(f"{name} {float(breakdown.get(label)):.1f}/{int(weight)}")
        except (TypeError, ValueError):
            parts.append(f"{name} 待確認/{int(weight)}")
    return "・".join(parts)


def _workbench_etf_rows(payload):
    """ETF 工作台只讀既有商品排名快照；短期／長期指標都保留原始口徑標籤。"""
    payload = payload if isinstance(payload, dict) else {}
    categories = payload.get("categories") if isinstance(payload.get("categories"), dict) else {}
    periods = payload.get("periods") if isinstance(payload.get("periods"), dict) else {}
    rows, seen = [], set()
    for period_key, period_rows in categories.items():
        if not isinstance(period_rows, dict):
            continue
        period_label = ((periods.get(period_key) or {}).get("label") or
                        ("短期價格報酬" if period_key == "short" else "長期價格報酬"))
        for category_key, values in period_rows.items():
            if not isinstance(values, list):
                continue
            for raw in values:
                if not isinstance(raw, dict):
                    continue
                code = str(raw.get("code") or "").strip()
                unique_key = (period_key, category_key, code)
                if not re.fullmatch(r"\d{4,6}|\d{4,5}[A-Za-z]", code) or unique_key in seen:
                    continue
                seen.add(unique_key)
                category = _workbench_text(raw.get("category"), category_key)
                detail = {
                    "source_date": str(payload.get("market_data_date") or payload.get("data_date") or "未標日期"),
                    "period_key": period_key,
                    "period_label": period_label,
                    "category": category,
                    "return_pct": _workbench_number(raw.get("return_pct")),
                    "market_return_pct": _workbench_number(raw.get("market_return_pct")),
                    "excess_pct": _workbench_number(raw.get("excess_pct")),
                    "max_drawdown_pct": _workbench_number(raw.get("max_drawdown_pct")),
                    "volatility_pct": _workbench_number(raw.get("volatility_pct")),
                    "annualized_yield_pct": _workbench_number(raw.get("distribution_annualized_yield_pct")),
                    # 年化殖利率要官方除息紀錄涵蓋約 11 個月以上才給值，不然是 None。
                    # 實際觀察到的配息率其實有算，只是沒帶出來，
                    # 畫面就整欄空白，看起來像所有 ETF 都不配息。
                    "observed_yield_pct": _workbench_number(
                        raw.get("distribution_observed_yield_pct")),
                    "yield_coverage_days": _workbench_number(
                        raw.get("distribution_coverage_days"), 0),
                    "yield_status": _workbench_text(raw.get("distribution_status"), ""),
                    # 分數細項。網頁 ETF 頁本來就有，工作台卻沒有，
                    # 於是看到「超額報酬較低的主動式反而分數高」時，
                    # 無從得知高在哪一項。
                    "score_breakdown": _etf_breakdown_text(raw),
                    "distribution_status": _workbench_text(raw.get("distribution_status"), ""),
                    "distribution_stability_status": _workbench_text(raw.get("distribution_stability_status"), ""),
                    "distribution_recent_records": raw.get("distribution_recent_records") or [],
                    "asset_size_billion": _workbench_number(raw.get("asset_size_billion")),
                    "holders": _workbench_number(raw.get("holders")),
                    "ytd_avg_turnover_million": _workbench_number(raw.get("ytd_avg_turnover_million")),
                    "observations": _workbench_number(raw.get("observations")),
                    "start_date": _workbench_text(raw.get("start_date"), ""),
                    "end_date": _workbench_text(raw.get("end_date"), ""),
                    "comment": _workbench_text(raw.get("comment"), ""),
                }
                rows.append({
                    "source": "ETF",
                    "row_key": f"ETF:{period_key}:{category_key}:{code}",
                    "code": code,
                    "name": _workbench_display_name(raw, code),
                    "industry": category,
                    "score": _workbench_number(raw.get("score")),
                    "price": _workbench_number(raw.get("official_close") or raw.get("close") or raw.get("price")),
                    "change_pct": _workbench_number(raw.get("return_pct")),
                    "metric_label": period_label,
                    "institutional_lots": None,
                    "signal": _workbench_text(raw.get("comment"), "商品排名"),
                    "quality": _workbench_number(raw.get("observations"), 0),
                    "return_pct": _workbench_number(raw.get("return_pct")),
                    "excess_pct": _workbench_number(raw.get("excess_pct")),
                    "annualized_yield_pct": _workbench_number(raw.get("distribution_annualized_yield_pct")),
                    "detail": detail,
                })
    return rows


def _workbench_chips_rows(result):
    """把籌碼超人已保存快照轉為工作台列，不取得即時法人資料也不觸發重算。"""
    result = result if isinstance(result, dict) else {}
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    if not payload.get("available"):
        return []
    data_date = str(result.get("data_date") or payload.get("data_date") or "未標日期")
    group_labels = {
        "trust_buy": "投信認養", "foreign_buy": "外資認養",
        "both_buy": "外資投信同買", "trust_sell": "投信調節",
        "both_sell": "外資投信同賣",
    }
    group_notes = {
        "投信認養": "國內基金持續站在買方，至少 6／10 天才列入認養。",
        "外資認養": "外資近十日持續買超；外資也可能包含指數或 ETF 被動調整。",
        "外資投信同買": "外資與投信同時站買方，顯示兩類資金方向一致。",
        "投信調節": "投信近十日持續賣超，作為籌碼面的撤退訊號觀察。",
        "外資投信同賣": "外資與投信同時站賣方，顯示兩類資金方向一致轉弱。",
    }
    rows = []
    for group_key, label in group_labels.items():
        for raw in (payload.get("groups") or {}).get(group_key) or []:
            if not isinstance(raw, dict):
                continue
            code = str(raw.get("code") or "").strip()
            if not re.fullmatch(r"\d{4}", code):
                continue
            lots = _workbench_number(raw.get("lots"), 0)
            trust_lots = _workbench_number(raw.get("trust_lots"))
            foreign_lots = _workbench_number(raw.get("foreign_lots"))
            if group_key in {"trust_buy", "trust_sell"} and trust_lots is None:
                trust_lots = lots
            if group_key == "foreign_buy" and foreign_lots is None:
                foreign_lots = lots
            group_lots = lots if group_key in {"both_buy", "both_sell"} else None
            detail = {
                "source_date": data_date,
                "group": label,
                "institutional_lots": lots,
                "amount_billion": _workbench_number(raw.get("amount_billion")),
                "hit_days": _workbench_number(raw.get("hit_days")),
                "total_days": _workbench_number(raw.get("total_days")),
                "foreign_lots": foreign_lots,
                "trust_lots": trust_lots,
                "group_lots": group_lots,
                "plain_note": group_notes.get(label, "依已保存法人資料整理，未補入推測訊號。"),
                "snapshot_price": _workbench_number(raw.get("snapshot_price")),
                "direction_change": label,
            }
            rows.append({
                "source": "籌碼", "code": code,
                "name": _workbench_display_name(raw, code),
                "industry": "法人籌碼", "score": None,
                "price": _workbench_number(raw.get("snapshot_price")), "change_pct": _workbench_number(raw.get("change_pct")),
                "metric_label": "近十日金額",
                "institutional_lots": lots,
                "institutional_amount": _workbench_number(raw.get("amount_billion")),
                "turnover": _workbench_number(raw.get("amount_billion")),
                "signal": label,
                "quality": _workbench_number(raw.get("hit_days")), "detail": detail,
            })
    for raw in payload.get("institutional_shifts") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not re.fullmatch(r"\d{4}", code):
            continue
        lots = _workbench_number(raw.get("current_total_lots"), 0)
        current = raw.get("current") if isinstance(raw.get("current"), dict) else {}
        foreign_lots = _workbench_number(current.get("foreign"))
        trust_lots = _workbench_number(current.get("trust"))
        dealer_lots = _workbench_number(current.get("dealer"))
        split_available = any(value is not None for value in (foreign_lots, trust_lots, dealer_lots))
        rows.append({
            "source": "籌碼", "code": code,
            "name": _workbench_display_name(raw, code),
            "industry": "法人籌碼", "score": None,
            "price": _workbench_number(raw.get("snapshot_price")), "change_pct": _workbench_number(raw.get("change_pct")),
            "metric_label": "法人方向變化",
            "institutional_lots": lots,
            "institutional_amount": _workbench_number(raw.get("amount_billion")),
            "signal": _workbench_text(raw.get("event_type"), "法人方向變化"),
            "quality": _workbench_number(raw.get("magnitude_ratio")),
            "detail": {
                "source_date": data_date,
                "event_type": _workbench_text(raw.get("event_type"), "法人方向變化"),
                "investor_changes": raw.get("investor_changes") or [],
                "consensus": _workbench_text(raw.get("consensus"), "法人分歧"),
                "institutional_lots": lots,
                "foreign_lots": foreign_lots,
                "trust_lots": trust_lots,
                "dealer_lots": dealer_lots,
                "split_available": split_available,
                "magnitude_ratio": _workbench_number(raw.get("magnitude_ratio")),
                "plain_note": "依投資人方向變化與已保存強度資料整理；不是即時預測。",
                "direction_change": _workbench_text(raw.get("event_type"), "法人方向變化"),
                "snapshot_price": _workbench_number(raw.get("snapshot_price")),
            },
        })
    return rows


_WORKBENCH_SNAPSHOT_CACHE_SECONDS = 30
_workbench_snapshot_cache = {}
_workbench_snapshot_cache_lock = threading.Lock()


def build_workbench_snapshot_payload(uid=None):
    """組合互動選股台所需的已保存資料。只讀快照；任何單一來源失敗都不得拖垮整個選股台。"""
    cache_key = str(uid or "anonymous")
    now = time.time()
    with _workbench_snapshot_cache_lock:
        cached = _workbench_snapshot_cache.get(cache_key)
        if cached and now - cached.get("at", 0) < _WORKBENCH_SNAPSHOT_CACHE_SECONDS:
            return cached.get("value")
    sources, rows = {}, []
    # 分數變化已從工作台首屏移除；不要在首屏查第二次快照，避免拖慢入口。
    # 後端相關 helper 保留，之後若需要可改成點開個股時再 lazy load。
    score_changes = []
    def safe(label, fn, fallback=None):
        try:
            return fn()
        except Exception as exc:
            print(f"⚠️ 工作台來源 {label} 失敗：{exc}")
            sources.setdefault(label, {"available": False, "note": "此來源暫時無法載入，其他分頁仍可使用。"})
            return fallback
    blackhorse = safe("黑馬", lambda: _load_persisted_screener_snapshot("blackhorse"))
    if blackhorse:
        bh_rows = _workbench_screener_rows("blackhorse", blackhorse)
        # 首屏只讀黑馬正式快照；分數變化不再阻塞入口。
        rows.extend(bh_rows)
        sources["黑馬"] = {"date": str(blackhorse.get("source_date") or "未標日期"),
                         "computed_at": str(blackhorse.get("computed_at") or "")}

    radar_live = safe("雷達盤中", lambda: _load_recent_live_radar_snapshot()) if _is_taiwan_intraday_window() else None
    # 盤中 live radar 還沒產生／暫時過期時，仍須保留已保存 radar；不能把入口整個移除。
    radar = radar_live or safe("雷達", lambda: _load_persisted_screener_snapshot("radar"))
    if radar:
        rows.extend(_workbench_screener_rows("radar", radar))
        sources["雷達"] = {"date": str(radar.get("source_date") or "未標日期"),
                         "computed_at": str(radar.get("scan_finished_at") or radar.get("computed_at") or ""),
                         "intraday": bool(radar_live and radar.get("scan_finished_at")),
                         "source": "盤中雷達快照" if radar_live else "最近已保存雷達資料"}
    else:
        # 來源分頁必須固定存在；資料尚未可用時只顯示事實性的空狀態。
        sources["雷達"] = {"date": "未標日期", "available": False,
                         "note": "目前尚無可用雷達資料，入口保留並等待既有掃描完成。"}

    turning, turning_fresh, turning_source = safe("轉折", _get_turning_web_snapshot, (None, False, "尚未建立資料"))
    if not turning_fresh:
        # 工作台只讀已存資料；落後時順手在背景重算（同時只會跑一個），下次進來就是最新。
        _start_turning_background_refresh()
    if turning:
        rows.extend(_workbench_turning_rows(turning))
        sources["轉折"] = {"date": str(turning.get("data_date") or "未標日期"),
                         "fresh": bool(turning_fresh), "source": turning_source,
                         "gap": _institutional_gap_note()}

    etf_payload, etf_fresh, etf_source = safe("ETF", _load_etf_product_ranking_snapshot, (None, False, "尚未建立資料"))
    if etf_payload:
        rows.extend(_workbench_etf_rows(etf_payload))
        sources["ETF"] = {"date": str(etf_payload.get("market_data_date") or etf_payload.get("data_date") or "未標日期"),
                         "fresh": bool(etf_fresh), "source": etf_source}

    chips = safe("籌碼", lambda: build_chips_payload(allow_compute=False), {"payload": {"available": False, "building": True}})
    chips_payload = chips.get("payload") if isinstance(chips, dict) else {}
    _refresh_chips_if_behind(chips)
    if isinstance(chips_payload, dict) and chips_payload.get("available"):
        rows.extend(_workbench_chips_rows(chips))
        sources["籌碼"] = {
            "date": str(chips.get("data_date") or chips_payload.get("data_date") or "未標日期"),
            "computed_at": str(chips.get("computed_at") or ""),
            "source": chips.get("source") or "已保存籌碼資料",
            "gap": _institutional_gap_note(),
            "available": True,
        }
    else:
        sources["籌碼"] = {"date": "未標日期", "available": False,
                         "note": "籌碼資料正在整理，完成後會自動納入此分頁。"}

    personal = {"positions": [], "rank_summary": {}}
    if uid:
        # 只讀取目前登入者的庫存與既有排行榜快照；不讀取其他使用者持股，也不重算排行榜。
        positions = []
        for position in merge_positions(get_positions(uid)):
            code = str(position.get("code") or "").strip()
            if not re.fullmatch(r"\d{4,6}", code):
                continue
            positions.append(position)

        # 持股詳細頁原本把 score 固定成 None，所以點進去永遠顯示「未評分」。
        # 這裡只讀取該使用者自己已保存的自選股評分快照，不在工作台重新計算。
        # 若今天沒有快照，取最近一筆已保存資料並標示評分日期；完全沒有快照則維持未評分。
        holding_scores = {}
        if positions:
            codes = [str(x.get("code") or "").strip() for x in positions]
            conn = None
            try:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("""
                    SELECT DISTINCT ON (code)
                           code, snapshot_date, total, chip, position, revenue, valuation,
                           close, support, resistance, asset_type
                    FROM watchlist_scores
                    WHERE user_id = %s
                      AND code = ANY(%s)
                    ORDER BY code, snapshot_date DESC
                """, (str(uid), codes))
                for rr in cur.fetchall():
                    holding_scores[str(rr[0])] = {
                        "source_date": str(rr[1] or ""), "total": rr[2], "chip": rr[3],
                        "position": rr[4], "revenue": rr[5], "valuation": rr[6],
                        "close": rr[7], "support": rr[8], "resistance": rr[9],
                        "asset_type": rr[10],
                    }
            except Exception as e:
                print(f"⚠️ 工作台讀取持股評分快照失敗：{e}")
            finally:
                if conn is not None:
                    try:
                        release_db_connection(conn)
                    except Exception:
                        pass

        for position in positions:
            code = str(position.get("code") or "").strip()
            shares = _workbench_number(position.get("shares"), 0)
            cost = _workbench_number(position.get("cost"))
            saved = holding_scores.get(code) or {}
            score = _workbench_number(saved.get("total")) if saved.get("total") is not None else None
            saved_close = _workbench_number(saved.get("close")) if saved.get("close") is not None else None
            score_date = str(saved.get("source_date") or "")
            personal["positions"].append({"code": code, "shares": shares, "cost": cost})
            rows.append({
                "source": "持股",
                "code": code,
                "name": _workbench_display_name(position, code),
                "industry": "個人庫存",
                "score": score,
                "price": saved_close,
                "change_pct": None,
                "metric_label": "資料價格",
                "institutional_lots": None,
                "signal": f"持有 {int(shares or 0):,} 股",
                "quality": "已有自選股評分資料" if score is not None else None,
                "analysis_available": score is not None,
                "detail": {
                    "average_cost": cost,
                    "position_shares": shares,
                    "bought_on": str(position.get("bought_on") or ""),
                    "analysis_available": score is not None,
                    "analysis_note": (f"自選股評分資料：{score_date}" if score is not None else "此庫存尚未有已保存的自選股評分資料"),
                    "source_date": score_date,
                    "score": score,
                    "chip": saved.get("chip"),
                    "position": saved.get("position"),
                    "revenue": saved.get("revenue"),
                    "valuation": saved.get("valuation"),
                    "snapshot_price": saved_close,
                    "support": saved.get("support"),
                    "resistance": saved.get("resistance"),
                    "asset_type": saved.get("asset_type"),
                },
            })
        personal["rank_summary"] = get_fast_rank_summary(uid) or {}

    seen, deduped = set(), []
    for row in rows:
        key = row.get("row_key") or (row.get("source"), row.get("code"))
        if key not in seen:
            seen.add(key)
            deduped.append(row)
    workbench_server_time = taiwan_now().isoformat()
    for metadata in sources.values():
        if isinstance(metadata, dict):
            metadata.setdefault("server_time", workbench_server_time)
    value = {
        "ok": True,
        "rows": deduped,
        "sources": sources,
        "personal": personal,
        "score_changes": score_changes,
        "market_open": bool(_is_taiwan_intraday_window()),
        "server_time": workbench_server_time,
        "note": ("開盤期間只更新目前可見標的的行情；黑馬、雷達、轉折與 ETF 排名仍依既有資料更新。"
                 if _is_taiwan_intraday_window() else
                 "目前顯示最近有效紀錄；收盤後固定採用既有正式收盤校正。"),
    }
    with _workbench_snapshot_cache_lock:
        _workbench_snapshot_cache[cache_key] = {"at": time.time(), "value": value}
    return value


def render_workbench_body(initial_tab=""):
    """正式工作台只回傳前端殼；真實資料由同源、權杖保護的快照 API 局部載入。"""
    initial_tab = str(initial_tab or "").strip()
    initial_tab = "波段" if initial_tab == "換股" else initial_tab      # 舊網址
    initial_tab = "籌碼" if initial_tab == "轉折" else initial_tab      # 轉折併進籌碼
    initial_tab = "雷達" if initial_tab == "黑馬" else initial_tab      # 黑馬分頁已拿掉
    initial_tab = "波段" if initial_tab == "策略研究" else initial_tab  # 策略研究換成波段裡的「每月換」
    if initial_tab not in {"雷達", "籌碼", "波段", "成效", "我的排行", "ETF"}:
        initial_tab = ""
    body = price_limits.JS + live_quotes.JS + '<script src="/static/watch-groups.js?v=6" defer></script>' + r'''
<section class="wb-shell" id="stockbot-workbench" data-workbench="snapshot-first-v1" data-initial-tab="__INITIAL_TAB__">
  <div class="wb-intro"><div class="wb-status" id="wb-status" role="status">讀取資料…</div></div>
  <div class="wb-tabs" id="wb-tabs" aria-label="選股資料來源"></div>
  <div class="wb-tools"><label><span aria-hidden="true">⌕</span><input id="wb-search" placeholder="搜尋股票" aria-label="搜尋代號、名稱或產業" autocomplete="off"></label><button type="button" id="wb-filter">篩選</button><button type="button" id="wb-refresh">重新整理</button></div>
  <div class="wb-filter-panel" id="wb-filter-panel" hidden><div><b>當日漲跌</b><button type="button" data-dir="all" class="on">不限</button><button type="button" data-dir="up">上漲</button><button type="button" data-dir="down">下跌</button></div></div><div class="wb-mobile-sort" id="wb-mobile-sort" aria-label="排序方式"><span>排序</span><button type="button" data-sort="score" class="on">分數</button><button type="button" data-sort="change_pct">漲跌</button><button type="button" data-sort="institutional_lots">法人</button><button type="button" data-sort="radar_rank" hidden>成交額</button></div>
  <div class="wb-meta"><span id="wb-count">正在讀取…</span><span id="wb-note"></span></div>
  <button type="button" id="wb-radar-arrivals" hidden></button>
  <div class="wb-table" id="wb-table" aria-live="polite"><div class="wb-head"><span>標的</span><button type="button" data-sort="score">綜合分數</button><button type="button" data-sort="change_pct">報酬／漲跌</button><button type="button" data-sort="institutional_lots">法人方向</button><span>訊號</span><span></span></div><div id="wb-rows"><div class="wb-skeleton"></div><div class="wb-skeleton"></div><div class="wb-skeleton"></div></div></div>
<style>
.wb-d-lazy-chart{margin-top:12px;padding:12px;border:1px solid #e6edf4;border-radius:14px;background:#fbfdff}.wb-d-lazy-chart button{border:1px solid #cbd9e6;background:#fff;color:#315b82;border-radius:10px;padding:9px 12px;font-weight:800;cursor:pointer}.wb-d-chart-status{margin-top:8px;color:#718096;font-size:12px}
.wb-d-progress{padding:14px 15px;border:1px solid #dfe8f1;border-radius:14px;background:linear-gradient(180deg,#f9fbfd,#f3f7fb);margin-top:10px}.wb-d-progress-top{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:9px}.wb-d-progress-top b{font-size:13px;color:#2b4e73}.wb-d-progress-top strong{font-size:18px;color:#274c77}.wb-d-progress-track{height:9px;border-radius:99px;background:#e4ebf2;overflow:hidden}.wb-d-progress-bar{height:100%;width:0;border-radius:99px;background:linear-gradient(90deg,#6d95bb,#274c77);transition:width .42s cubic-bezier(.22,.8,.26,1)}.wb-d-progress-note{display:block;margin-top:7px;font-size:11px;color:#7a8998}
.wb-d-price-svg .price-grid{stroke:#e7edf3;stroke-width:1}.wb-d-price-svg .price-line{stroke:#2f6fd6;stroke-width:4;fill:none;stroke-linecap:round;stroke-linejoin:round;filter:drop-shadow(0 2px 3px rgba(47,111,214,.18))}.wb-d-price-svg .price-dot{fill:#2f6fd6;stroke:#fff;stroke-width:2}.wb-d-price-chart{min-height:225px}.wb-d-chart-loading{display:flex;align-items:center;gap:9px;padding:10px 4px;color:#5d7184;font-size:12px;font-weight:800}.wb-d-spinner{width:18px;height:18px;border:3px solid #dce7f1;border-top-color:#2f6fd6;border-radius:50%;animation:wbSpin .75s linear infinite;flex:0 0 auto}@keyframes wbSpin{to{transform:rotate(360deg)}}.wb-d-inline-spinner{width:15px;height:15px;border:2.5px solid rgba(255,255,255,.42);border-top-color:#fff;border-radius:50%;display:inline-block;vertical-align:-3px;margin-left:7px;animation:wbSpin .65s linear infinite}.wb-d-chart-loading-live{min-height:48px;justify-content:center;background:linear-gradient(90deg,#f7fbff,#eef6ff,#f7fbff);background-size:220% 100%;animation:wbLoadingSweep 1.2s ease-in-out infinite;border-radius:10px}@keyframes wbLoadingSweep{0%,100%{background-position:0 0}50%{background-position:100% 0}}.wb-d-lazy-chart button.wb-loading{opacity:.94;pointer-events:none}.wb-d-loading-dots{display:inline-block;min-width:18px;margin-left:2px}
.wb-d-lazy-chart button.wb-loading{position:relative;cursor:wait;transform:translateY(0);box-shadow:0 0 0 3px rgba(47,111,214,.08);animation:wbPulse 1.15s ease-in-out infinite}.wb-d-lazy-chart button.wb-loading:after{content:'';width:13px;height:13px;border:2px solid rgba(255,255,255,.45);border-top-color:#fff;border-radius:50%;display:inline-block;vertical-align:-2px;margin-left:8px;animation:wbSpin .7s linear infinite}@keyframes wbPulse{50%{filter:brightness(1.06)}}
.wb-d-chart-title{margin-top:10px;margin-bottom:4px}.wb-d-chart-title b{display:block;color:#294d69;font-size:14px}.wb-d-chart-title small{display:block;margin-top:3px;color:#718394;font-size:10px}.wb-d-chart-wrap{margin-top:10px;overflow:hidden}.wb-d-chart-wrap svg{width:100%;height:220px;display:block}.wb-d-chart-legend{display:flex;gap:12px;flex-wrap:wrap;font-size:11px;color:#64748b;margin-top:5px}.wb-d-chart-legend i{display:inline-block;width:9px;height:9px;border-radius:50%;background:#4f78a6;margin-right:4px}.wb-d-chart-legend i.alt{background:#a8b7c7}.wb-d-chart-legend i.mom{background:#86a7c3}.wb-d-chart-legend i.dealer{background:#a65a5a}.wb-d-chart-note{font-size:11px;color:#7a8796;line-height:1.5;margin-top:6px}
.wb-d-tv-title{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.wb-d-tv-title>strong{font-size:15px;white-space:nowrap}.wb-d-tv-tabs{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}.wb-d-tv-tab{border:1px solid #d7e2ec;background:#fff;color:#64788a;border-radius:9px;padding:7px 11px;font-weight:800;font-size:11px;cursor:pointer}.wb-d-tv-tab.active{background:#2f6fd6;border-color:#2f6fd6;color:#fff}.wb-d-tv-chart{background:#fbfdff;border:1px solid #e5ebf2;border-radius:12px;padding:8px}.wb-d-tv-svg{width:100%;height:260px;display:block}.wb-d-tv-svg .grid{stroke:#e6edf3;stroke-width:1}.wb-d-tv-svg .zero{stroke:#9eb0bf;stroke-width:1.2;stroke-dasharray:5 4}.wb-d-tv-svg .tick{fill:#8192a0;font-size:10px}.wb-d-tv-svg .date{fill:#7c8c99;font-size:9px}.wb-d-tv-svg .axis-label{fill:#536b7e;font-size:10px;font-weight:800}.wb-d-tv-svg .axis-label.sell{fill:#4f9b78}.wb-d-tv-svg .axis-label.orange{fill:#df7a22}.wb-d-tv-svg .buy{fill:#e45757}.wb-d-tv-svg .sell{fill:#45a879}.wb-d-tv-svg .flat{fill:#b8c5d0}.wb-d-tv-svg .value{font-size:9px;font-weight:800}.wb-d-tv-svg .value.buy{fill:#d94848}.wb-d-tv-svg .value.sell{fill:#328b63}.wb-d-tv-svg .revenue-bar{fill:#4f78a6}.wb-d-tv-svg .yoy-line{stroke:#e47b27;stroke-width:3.5;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .yoy-dot{fill:#e47b27;stroke:#fff;stroke-width:2}.wb-d-tv-svg .growth-line.blue{stroke:#2f6fd6;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .growth-line.orange{stroke:#e47b27;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .growth-line.green{stroke:#2f9b73;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .growth-dot.blue{fill:#2f6fd6;stroke:#fff;stroke-width:2}.wb-d-tv-svg .growth-dot.orange{fill:#e47b27;stroke:#fff;stroke-width:2}.wb-d-tv-svg .growth-dot.green{fill:#2f9b73;stroke:#fff;stroke-width:2}.wb-d-tv-svg .bar-value{fill:#365a7a;font-size:10px;font-weight:900}.wb-d-tv-svg .yoy-value{fill:#d56f20;font-size:10px;font-weight:900}.wb-d-tv-svg .growth-value{font-size:9px;font-weight:900}.wb-d-tv-svg .growth-value.blue{fill:#2f6fd6}.wb-d-tv-svg .growth-value.orange{fill:#d97823}.wb-d-tv-svg .growth-value.green{fill:#2f9b73}.wb-d-tv-chart{padding:4px 4px 0;background:#fff}.wb-d-tv-title small{max-width:520px;line-height:1.45}.wb-d-chart-summary>div{min-height:54px}.wb-d-revenue-latest b{font-variant-numeric:tabular-nums}.wb-d-chart-note{padding:9px 11px;border:1px solid #e5ebf0;border-radius:10px;background:#fafcfd}.wb-d-tv-svg .revenue-bar{opacity:.94}.wb-d-chart-legend{padding:0 3px}.wb-d-chart-legend span{font-weight:700}.wb-d-chart-legend i.tv-orange{background:#e47b27}{background:#e47b27}.wb-d-chart-legend i.tv-green{background:#2f9b73}.wb-d-chart-legend{align-items:center}.wb-d-revenue-latest{margin-top:8px}.wb-d-chart-summary{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.wb-d-chart-summary>div{padding:9px 10px;border:1px solid #e3eaf1;border-radius:10px;background:#fff}.wb-d-chart-summary small{display:block;color:#81909e;font-size:10px}.wb-d-chart-summary b{display:block;margin-top:3px;color:#294e6b;font-size:14px}.wb-d-chart-summary em{display:block;margin-top:4px;color:#98a5af;font-size:9px;font-style:normal;line-height:1.35}.wb-d-chart-note b{color:#294e6b;margin-right:4px}.wb-up{color:#D93025!important}.wb-down{color:#0B8F55!important}.wb-d-tv-svg .growth-bar-pos{fill:#4f78a6}.wb-d-tv-svg .growth-bar-neg{fill:#c85b55}.wb-d-tv-svg .growth-yoy{fill:#4f78a6}.wb-d-tv-svg .growth-cum{fill:#e47b27}.wb-d-tv-svg .growth-mom{fill:#45a879}@media(max-width:620px){.wb-d-tv-svg{height:225px}.wb-d-tv-title{gap:8px}.wb-d-tv-title>b,.wb-d-tv-title strong{font-size:13px}.wb-d-chart-summary{grid-template-columns:1fr 1fr}.wb-d-chart-summary>div:last-child{grid-column:1/-1}.wb-d-tv-tab{padding:6px 9px;font-size:10px}}.wb-d-tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}.wb-d-chip{display:inline-flex;padding:4px 8px;border-radius:999px;background:#eef4fa;color:#4f6f8e;font-size:11px;font-weight:700}
.wb-d-factor-list{display:flex;flex-direction:column;gap:7px;margin-top:12px}.wb-d-factor-row{display:flex;justify-content:space-between;gap:12px;padding:9px 11px;border-radius:10px;background:#f6f9fc;border:1px solid #e8eef4;color:#4f6174}.wb-d-factor-row b{color:#274c77}
#wb-detail .wb-d-factor-section .wb-d-factor-track{height:10px;background:#e8eef2}
#wb-detail .wb-d-factor-section .wb-d-factor-track>i{background:linear-gradient(90deg,#6ea4bc,#2d6887);transform-origin:left center}
@media(prefers-reduced-motion:no-preference){#wb-detail .wb-factors-awaiting .wb-d-factor-track>i{transform:scaleX(0)}}
#wb-detail .wb-d-factor-section .wb-d-factor>div:first-child>b{font-variant-numeric:tabular-nums}
.wb-d-score-note{font-size:12px;color:#718096;margin-top:10px}
</style>
<p class="wb-disclaimer">選股台專注市場選股與訊號；個人持股請到「持股」頁查看完整組合分析。進入選股台先顯示波段名單；其他分頁點到哪裡才讀哪一份已保存資料／推薦紀錄，不因切換分頁重新掃描市場。資料缺漏維持待確認，不以推測數字補足。</p>
</section>
<aside class="wb-drawer" id="wb-drawer" aria-hidden="true"><div class="wb-drawer-actions"><button type="button" id="wb-back" data-haptic>‹ 回到選股清單</button><button type="button" id="wb-close" aria-label="關閉" data-haptic>×</button></div><div id="wb-detail"></div></aside><div class="wb-mask" id="wb-mask" hidden></div>



<script>
(function(){
  var root=document.getElementById('stockbot-workbench'); if(!root) return;
  var initialTab=(root.dataset.initialTab||new URLSearchParams(location.search).get('tab')||'').trim();if(initialTab==='轉折')initialTab='籌碼';if(initialTab==='黑馬')initialTab='雷達';
  var state={rows:[],sources:{},personal:{},scoreChanges:[],scoreChangeSort:'score_desc',source:'波段',query:'',kind:'all',dir:'all',sort:'score',desc:true,filterOpen:false,marketOpen:false,timer:null,screenerRefreshTimer:null,review:null,reviewLoading:false,quoteLoading:false,quoteUpdatedAt:'',returnScroll:0,loadedSources:{},loadingSource:'',closingDrawer:false};
  var tabs=document.getElementById('wb-tabs'), scoreChangePanel=document.getElementById('wb-score-change-panel'), rowsEl=document.getElementById('wb-rows'), note=document.getElementById('wb-note'), count=document.getElementById('wb-count'), status=document.getElementById('wb-status'), drawer=document.getElementById('wb-drawer'), mask=document.getElementById('wb-mask');
  var wbLoadStartedAt=performance.now(), wbLoadClock=null, wbLoadFinished=false;
  var wbElapsed=document.createElement('span'); wbElapsed.className='wb-load-elapsed'; wbElapsed.textContent='載入 0.0 秒';
  if(status){status.insertAdjacentElement('afterend',wbElapsed);}
  function finishWorkbenchLoad(label){
    if(wbLoadFinished)return;wbLoadFinished=true;
    if(wbLoadClock)window.clearInterval(wbLoadClock);
    if(window.finishPageNavLoader)window.finishPageNavLoader();
    var sec=Math.max(0,(performance.now()-wbLoadStartedAt)/1000);
    if(wbElapsed)wbElapsed.textContent='實際耗時 '+sec.toFixed(2)+' 秒';
    if(label)console.info('[台股 BOT] 選股工作台首屏 '+label+'，耗時 '+sec.toFixed(2)+' 秒');
  }
  wbLoadClock=window.setInterval(function(){if(!wbLoadFinished&&wbElapsed)wbElapsed.textContent='載入 '+Math.max(0,(performance.now()-wbLoadStartedAt)/1000).toFixed(1)+' 秒';},100);
  function token(){try{return new URLSearchParams(location.search).get('t')||localStorage.getItem('stockbot_web_token')||''}catch(e){return ''}}
  function api(path){return path+(path.indexOf('?')>-1?'&':'?')+'fragment=1'+(token()?'&t='+encodeURIComponent(token()):'')}
  function esc(v){return String(v==null?'—':v).replace(/[&<>'"]/g,function(c){return({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'})[c]})}
  function pct(v){if(v==null||isNaN(v))return '<span class="wb-flat">—</span>';return '<span class="'+(v>0?'wb-up':v<0?'wb-down':'wb-flat')+'">'+(v>0?'+':'')+Number(v).toFixed(2)+'%</span>'}
  function money(v){return v==null?'—':Number(v).toLocaleString('zh-TW',{minimumFractionDigits:2,maximumFractionDigits:2})}
  function latestSourceDate(data){var sourceDates=Object.keys((data&&data.sources)||{}).map(function(k){var s=data.sources[k]||{};return s.date||s.computed_at||'';}).filter(Boolean);return sourceDates.length?sourceDates.sort().slice(-1)[0]:'未標日期';}
  function workbenchStatusText(data, marketOpen){return '最近資料：'+latestSourceDate(data)+'｜'+(marketOpen?'只更新目前可見標的，每 15 秒一次；排名仍依資料':'價格不再輪詢，固定使用已確認的正式收盤校正');}
  function isEtf(row){return row&&row.source==='ETF';}
  function sources(){var order=['波段','雷達','籌碼','成效','我的排行'];return order.filter(function(s){if(s==='成效')return true;if(s==='我的排行')return !!(state.personal&&Object.keys(state.personal.rank_summary||{}).length);return true;});}
  function renderTabs(){var list=sources();if(list.indexOf(state.source)<0)state.source=list[0]||'';tabs.innerHTML=list.map(function(s){var loaded=!!state.loadedSources[s];var n=s==='波段'?' <small>Beta</small>':s==='成效'||s==='我的排行'?'':(loaded?' <small>'+state.rows.filter(function(r){return r.source===s}).length+'</small>':'');return '<button type="button" class="'+(state.source===s?'on':'')+'" data-source="'+esc(s)+'">'+esc(s)+n+'</button>'}).join('');}
  function filtered(){var q=state.query.trim().toLowerCase();return state.rows.filter(function(r){var etf=r.source==='ETF';return (state.source==='全部'||r.source===state.source)&&(!q||[r.code,r.name,r.industry].join(' ').toLowerCase().indexOf(q)>-1)&&(state.kind==='all'||(state.kind==='etf'?etf:!etf))&&(state.dir==='all'||(state.dir==='up'&&Number(r.change_pct)>0)||(state.dir==='down'&&Number(r.change_pct)<0));}).sort(function(a,b){var av=sortValue(a),bv=sortValue(b);if(av==null||bv==null)return (av==null)-(bv==null);return state.desc?bv-av:av-bv;});}
  /* 排序要和畫面上看到的數字一致：雷達圓圈顯示的是 legacy_score，不是空的 score。沒有數字的一律排最後。 */
  function sortValue(r){
    var v=r.source==='雷達'&&state.sort==='score'?r.legacy_score:r[state.sort];
    if(v==null||v===''||!isFinite(Number(v)))return null;
    return state.sort==='radar_rank'?-Number(v):Number(v);
  }
  function syncSort(){
    var radar=state.source==='雷達',black=state.source==='黑馬';
    /* 黑馬、雷達不再用分數排：換分頁時回到各自的預設順序。 */
    if(state.sortSource!==state.source){state.sortSource=state.source;state.sort=radar?'radar_rank':black?'institutional_lots':'score';state.desc=true;}
    document.querySelectorAll('#wb-mobile-sort [data-sort]').forEach(function(b){
      var on=b.dataset.sort===state.sort;
      b.dataset.label=b.dataset.label||b.textContent;
      b.textContent=b.dataset.label+(on?(state.desc?' ↓':' ↑'):'');
      b.classList.toggle('on',on);
      if(b.dataset.sort==='radar_rank')b.hidden=!radar;
      if(b.dataset.sort==='score')b.hidden=radar||black;
    });
    /* 成效、我的排行沒有可排序的清單，不要留著沒作用的按鈕；外框樣式有 !important，只設 hidden 蓋不過 */
    var bar=document.getElementById('wb-mobile-sort');
    if(state.source==='成效'||state.source==='我的排行')bar.style.setProperty('display','none','important');else bar.style.removeProperty('display');
  }
  // 展開中、看得到的那幾檔才讀 K 線；點位由伺服器算好放在 data-plan。
  function swingCharts(){
    rowsEl.querySelectorAll('.sw-k[open]').forEach(function(box){
      if(box.dataset.mounted||!box.offsetParent)return;
      box.dataset.mounted='1';
      wbkMount(box,{url:api('/web/api/workbench/kline?code='+encodeURIComponent(box.dataset.code)+'&mode=stock'),mode:'swing',plan:JSON.parse(box.dataset.plan)});
      var flow=box.querySelector('[data-flow]');
      fetch(api('/web/api/workbench/swing-flow?code='+encodeURIComponent(box.dataset.code)),{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();}).then(function(data){flow.innerHTML=data.html;}).catch(function(){flow.innerHTML='<small>法人買賣暫時讀不到，重開這頁再試一次。</small>';});
    });
  }
  rowsEl.addEventListener('toggle',function(e){if(e.target.classList.contains('sw-k'))swingCharts();},true);
  rowsEl.addEventListener('change',function(e){
    if(!e.target.classList.contains('sw-pick'))return;
    if(e.target.name==='sw-mode'){try{localStorage.setItem('stockbot_swing_mode',e.target.id);}catch(x){}}
    swingCharts();
  });
  // 「每月換」過去 14 年：點哪一年，下面就換那一年的數字
  function pickYear(e){
    var year=e.target.closest('[data-gm-year]');
    if(!year||e.type==='keydown'&&e.key!=='Enter'&&e.key!==' ')return;
    e.preventDefault();
    var card=year.closest('.sw-card');
    card.querySelectorAll('[data-gm-year]').forEach(function(x){x.classList.toggle('pk',x===year);});
    card.querySelector('[data-gm-at]').textContent=year.dataset.gmYear;
    card.querySelector('[data-gm-mine]').textContent=year.dataset.mine;
    card.querySelector('[data-gm-market]').textContent=year.dataset.market;
  }
  rowsEl.addEventListener('click',pickYear);rowsEl.addEventListener('keydown',pickYear);
  function showSwing(html){
    var picked=[].map.call(rowsEl.querySelectorAll('.sw-pick:checked'),function(x){return x.id;}),mode=new URLSearchParams(location.search).get('mode');
    if(!picked.length){try{picked=[mode?'sw-mode-'+mode:localStorage.getItem('stockbot_swing_mode')];}catch(e){}}
    rowsEl.innerHTML=html;
    picked.forEach(function(id){var x=id&&document.getElementById(id);if(x)x.checked=true;});
    swingCharts();window.sbLive(rowsEl,api);
  }
  // 頁面一直開著：過了更新時間就自己換新名單；正在看某一檔時不打斷
  function swingTick(){
    if(state.source==='波段'&&!document.hidden&&state.swingHtml&&Date.now()>=state.swingUntil&&!rowsEl.querySelector('.sw-k[open]'))renderSwing();
  }
  setInterval(swingTick,30000);document.addEventListener('visibilitychange',swingTick);
  document.addEventListener('stockbot:watch-imported',function(){state.swingHtml='';state.swingUntil=0;});
  function renderSwing(){
    count.textContent='';note.textContent='';status.textContent='波段清單';
    if(state.swingHtml&&!rowsEl.querySelector('#swing-list')){showSwing(state.swingHtml);}
    if(state.swingHtml&&Date.now()<state.swingUntil)return;
    if(!state.swingHtml)rowsEl.innerHTML='<div class="wb-empty" role="status">正在讀取波段清單…</div>';
    if(state.swingLoading)return;
    state.swingLoading=true;
    fetch(api('/web/api/workbench/swing'),{credentials:'same-origin',cache:'no-store'}).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();}).then(function(data){
      state.swingLoading=false;state.swingUntil=Date.now()+data.fresh_seconds*1000;if(data.html===state.swingHtml&&rowsEl.querySelector('#swing-list'))return;state.swingHtml=data.html;if(state.source==='波段')showSwing(data.html);
    }).catch(function(){state.swingLoading=false;state.swingUntil=Date.now()+120000;if(state.source==='波段'&&!state.swingHtml)rowsEl.innerHTML='<div class="wb-empty">波段清單暫時讀不到，稍後再點一次。</div>';});
  }
  function reviewPct(v){return v==null?'待確認':(Number(v)>0?'+':'')+Number(v).toFixed(1)+'%';}
  function reviewRate(v){return v==null?'待確認':Number(v).toFixed(0)+'%';}
  function valueText(v,suffix){return v==null?'待確認':esc(v)+(suffix||'');}
  // 清單列的籌碼收合區塊。
  // 放在 <button> 外面而不是裡面——button 內不能放 details，
  // 放進去點擊會被 button 吃掉，而且是不合法的 HTML。
  function chipBlock(code){
    if(!code)return '';
    return '<details class="wb-chip-inline" data-chip-code="'+esc(code)+'">'
      +'<summary>套牢籌碼分布　<small>點開後載入</small></summary>'
      +'<div class="wb-chip-inline-body"><span class="wb-chip-dist-hint">'
      +'展開才估算大家的成本。</span></div></details>';
  }
  // toggle 事件不會冒泡，所以用捕獲階段委派；
  // 這樣清單重新渲染後也不必重新綁定每一列。
  if(rowsEl&&!rowsEl.dataset.chipBound){
    rowsEl.dataset.chipBound='1';
    rowsEl.addEventListener('toggle',function(e){
      var box=e.target;
      if(!box||!box.classList||!box.classList.contains('wb-chip-inline'))return;
      if(!box.open||box.dataset.loaded)return;
      box.dataset.loaded='1';
      var code=box.getAttribute('data-chip-code');
      var body=box.querySelector('.wb-chip-inline-body');
      body.textContent='計算中…';
      fetch(api('/web/api/chip-bins?code='+encodeURIComponent(code)),{credentials:'same-origin'})
        .then(function(r){if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.text();})
        .then(function(html){body.innerHTML=html;})
        .catch(function(err){box.dataset.loaded='';
          body.textContent='籌碼分布載入失敗：'+(err&&err.message?err.message:err);});
    },true);
  }
  window.__wbOpenWorkbenchDetail=function(b){
    try{
      if(!b)return false;
      var row=b.dataset.rowKey?state.rows.find(function(x){return x.row_key===b.dataset.rowKey}):state.rows.find(function(x){return String(x.code)===String(b.dataset.code)&&String(x.source)===String(b.dataset.source)});
      if(!row)return false;
      showDetail(row);
      return false;
    }catch(err){
      console.error('workbench detail open error',err);
      var dr=document.getElementById('wb-drawer'),mk=document.getElementById('wb-mask'),hs=document.getElementById('wb-detail');
      if(dr){dr.classList.add('open');dr.setAttribute('aria-hidden','false');}
      if(mk)mk.hidden=false;
      if(hs)hs.innerHTML='<div class=\"wb-d-error\"><b>詳細資料開啟失敗</b><small>'+esc(err&&err.message?err.message:String(err))+'</small></div>';
      return false;
    }
  };
  function renderRichRow(r){
    var d=r.detail||{},highStatus=d.high_status&&d.high_status!=='待確認'?'<span class="wb-high-status">'+esc(d.high_status)+'</span>':'',breakout=d.breakout&&d.breakout!=='未建立突破標示'?'<span class="wb-breakout">'+esc(d.breakout)+'</span>':'';
    var amount=r.institutional_amount==null?null:Number(r.institutional_amount),inst=r.institutional_lots==null?'—':(r.institutional_lots>0?'+':'')+Number(r.institutional_lots).toLocaleString('zh-TW')+' 張';
    var legacyCaps=Array.isArray(r.caps)?r.caps:(r.category==='電子'?['25','25','20','20','10']:r.category==='傳產'?['20','25','25','20','10']:null),scoreParts=[];
    [['營收',r.rev,legacyCaps&&legacyCaps[0]],['估值',r.val,legacyCaps&&legacyCaps[1]],['產業',r.mom,legacyCaps&&legacyCaps[2]],['連續性',r.streak_score,legacyCaps&&legacyCaps[3]],['籌碼技術',r.chip,legacyCaps&&legacyCaps[4]]].forEach(function(x){if(x[1]!=null)scoreParts.push(x[0]+esc(x[1])+(x[2]?'/'+x[2]:''));});
    var basics=r.source==='雷達'?('法人近十日 '+valueText(r.institutional_lots,' 張')+(r.radar_state?'　'+esc(r.radar_state):'')):('營收年增 '+valueText(r.cum_yoy,'%')+'　PE '+valueText(r.pe)+'　PEG '+valueText(r.peg)+'　殖利率 '+valueText(r.yield,'%')+'　PB '+valueText(r.pb));
    var turnover=r.turnover==null?null:Number(r.turnover),trend=r.source==='雷達'?('連買 '+valueText(d.streak||r.up_streak,' 日')+'　量能 '+valueText(d.vol_ratio,' 倍')+'　成交金額 '+(turnover==null?'—':turnover.toFixed(1)+' 億')):('法人近十日 '+valueText(r.institutional_lots,' 張')+'　連買 '+valueText(r.buy_days||d.streak,' 日')+'　成交金額 '+(turnover==null?'—':turnover.toFixed(1)+' 億'));
    var quoteAge=r.quote_stale?'<span class="wb-quote-age">行情 '+esc(r.quote_date||'未確認')+'</span>':'';
    var flow=r.source==='轉折'?'<small class="wb-turning-flow '+esc(d.flow_key||'unknown')+'">'+esc(r.signal)+'</small>':quoteAge,radarRank=r.source==='雷達'?'<span class="wb-radar-rank">雷達第 '+esc(r.radar_rank||'—')+' 名</span>':'';
    var scoreHtml=r.source==='雷達'?'<b class="wb-radar-rule">排序依據</b><small class="wb-score-parts">突破／量能／法人連買／當日漲幅</small>':(r.category==='金融'&&r.score==null?'<b class="wb-score">金融股不評分</b><small class="wb-score-parts">舊版僅列事實供判讀</small>':(r.score==null?'<b class="wb-score">—</b><small class="wb-score-parts">舊版未提供評分拆解</small>':'<b class="wb-score">'+esc(r.score)+'<small>/100 分</small></b><small class="wb-score-parts">'+esc(r.score_policy||d.score_policy||(scoreParts.length?scoreParts.join(' · '):'舊版未提供評分拆解'))+'</small>'));
    var radarCriteria=r.source==='雷達'?'<small class="wb-radar-criteria">依突破、量能、法人連買與當日漲幅排序</small>':'';
    var macdLabel=(r.macd_cross||'');
    var macdClass=macdLabel==='MACD 金叉'?'up':(macdLabel==='MACD 死叉'?'down':'flat');
    var cleanSignal=String(r.signal||'').replace(/(?:・)?MACD (?:金叉|死叉)/g,'').replace(/^・|・$/g,'').trim();
    var signalBlock=cleanSignal?'<span class="wb-signal"><b>'+esc(cleanSignal)+'</b><small>'+valueText(r.turnover,' 成交額')+'</small></span>':'<span class="wb-signal"></span>';
    var macdTag=macdLabel?'<span class="wb-macd '+macdClass+'">'+esc(macdLabel)+'</span>':'';
    var chaseTag=r.chase_risk?'<span class="wb-chase-warning">'+esc(r.chase_risk)+'</span>':'';
    var arrived=arrivalsBySource.get(r.source)?.has(String(r.code));
    var reasons=Array.from(new Set([d.breakout==='未建立突破標示'?'':d.breakout, d.high_status==='待確認'?'':d.high_status, macdLabel, cleanSignal].filter(Boolean)));
    var arrival=arrived?'<small class="wb-radar-reason">新入榜 · '+esc(reasons.join(' · ')||r.radar_state||'這批資料未附入榜原因')+'</small>':'';
    return '<div class="wb-row-wrap"><button type="button" class="wb-row wb-rich-row" onclick="return false"'+(arrived?' data-wb-new'+(r.source==='雷達'?' data-radar-new':''):'')+' data-code="'+esc(r.code)+'" data-source="'+esc(r.source)+'" data-row-key="'+esc(r.row_key||'')+'"><span class="wb-row-main"><span class="wb-tag '+esc(r.source)+'">'+esc(r.source)+'</span>'+radarRank+'<b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b>'+highStatus+breakout+macdTag+chaseTag+arrival+'<small class="wb-industry">'+esc(r.industry)+'</small>'+flow+radarCriteria+'<small class="wb-fact-line">'+basics+'</small><small class="wb-fact-line">'+trend+'</small></span><span class="wb-score-block">'+scoreHtml+'</span><span class="wb-price-block"><b class="wb-num">'+money(r.price)+'</b><small>'+pct(r.change_pct)+'</small></span><span class="wb-institutional wb-num"><b>'+esc(inst)+'</b><small>法人近十日</small></span>'+signalBlock+'<span>›</span></button>'+chipBlock(r.code)+'</div>'
  }
  function renderTurningRow(r){
    var d=r.detail||{},state=d.state||'observing',stateLabel=state==='invalid'?'失敗':(state==='confirmed'?'已確認':'觀察中'),invalidReasons=Array.isArray(d.invalid_reasons)?d.invalid_reasons.filter(Boolean):[],reasons=(state==='invalid'&&invalidReasons.length?invalidReasons:(Array.isArray(d.reasons)?d.reasons:[])),reason=(state==='invalid'?(invalidReasons[0]||d.state_reason||'原始資料尚未提供具體失敗原因'):(d.state_reason||'轉折細節資料不足'));
    var flow=d.flow||r.signal||'方向不明',flowClass=state==='invalid'?'invalid':(d.flow_key||'unknown'),lots=r.institutional_lots==null?'法人張數未提供':(Number(r.institutional_lots)>0?'買超 ':'賣超 ')+(Number(r.institutional_lots)>0?'+':'')+Number(r.institutional_lots).toLocaleString('zh-TW')+' 張';
    var support=d.support==null?'未建立':money(d.support),resistance=d.resistance==null?'近60日創高':money(d.resistance),volume=d.vol_ratio==null?'資料未提供':Number(d.vol_ratio).toFixed(1)+' 倍',reasonList=reasons.slice(0,3).map(function(x){return '<li>'+esc(x)+'</li>';}).join('');
    function colourBuySell(value){var safe=esc(String(value||''));return safe.replace(/(買超\s*[+\-]?[\d,]+(?:\.\d+)?\s*張)/g,'<em class="wb-inst-buy">$1</em>').replace(/(賣超\s*[+\-]?[\d,]+(?:\.\d+)?\s*張)/g,'<em class="wb-inst-sell">$1</em>');}
    function factFor(label){var found=(Array.isArray(d.reasons)?d.reasons:[]).find(function(item){return String(item||'').indexOf(label+'由前')===0;});return found?String(found):'';}
    function institutionLine(label){var raw=factFor(label);if(!raw)return '';return '<div class="wb-turning-inst-line"><strong>'+esc(label)+'</strong><span>'+colourBuySell(raw.slice(label.length))+'</span></div>';}
    var individualLines=['外資','投信','自營商'].map(institutionLine).filter(Boolean).join('');
    var totalFact=(Array.isArray(d.reasons)?d.reasons:[]).find(function(item){return String(item||'').indexOf('三大法人今日')===0;});
    var judgement='';
    if(state==='invalid'){
      judgement='<section class="wb-turning-reason wb-turning-failure-reason"><b>具體失敗原因</b><span>'+esc(reason)+'</span></section>';
    }else if(individualLines||totalFact){
      judgement='<section class="wb-turning-reason wb-turning-judgement"><b>目前判讀</b><div class="wb-turning-inst-lines">'+individualLines+(totalFact?'<div class="wb-turning-inst-total"><strong>三大法人</strong><span>'+colourBuySell(String(totalFact).slice('三大法人'.length)).replace(/；/g,' <i>｜</i> ')+'</span></div>':'')+'</div></section>';
    }else{
      judgement='<section class="wb-turning-reason"><b>目前判讀</b><span>'+esc(reason)+'</span></section>';
    }
    return '<div class="wb-row-wrap"><button type="button" class="wb-row wb-turning-row" onclick="return false" data-code="'+esc(r.code)+'" data-source="轉折"><span class="wb-turning-card"><span class="wb-turning-top"><span class="wb-turning-title"><span class="wb-tag 轉折">轉折</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><span class="wb-turning-flow '+esc(flowClass)+'">'+esc(state==='invalid'?'失敗／'+flow:flow+'／'+stateLabel)+'</span></span><span class="wb-turning-price"><b>'+money(r.price)+'</b><small>'+pct(r.change_pct)+'</small></span></span><span class="wb-turning-facts"><span><small>法人淨額</small><b>'+esc(lots)+'</b></span><span><small>法人共識</small><b>'+esc(d.consensus||'未提供')+'</b></span><span><small>量能</small><b>'+esc(volume)+'</b></span><span><small>支撐／壓力</small><b>'+esc(support)+' ／ '+esc(resistance)+'</b></span></span>'+judgement+(reasonList?'<ul class="wb-turning-reasons"><li class="wb-turning-reasons-title">'+(state==='invalid'?'失效條件明細':'條件明細')+'</li>'+reasonList+'</ul>':'')+'</span><span class="wb-row-chevron">›</span></button>'+chipBlock(r.code)+'</div>';
  }
  function renderChipRow(r){
    var d=r.detail||{},split=[];
    if(d.trust_lots!=null) split.push('投信 '+(Number(d.trust_lots)>0?'+':'')+Number(d.trust_lots).toLocaleString('zh-TW')+' 張');
    if(d.foreign_lots!=null) split.push('外資 '+(Number(d.foreign_lots)>0?'+':'')+Number(d.foreign_lots).toLocaleString('zh-TW')+' 張');
    if(d.group_lots!=null) split.push('同向法人 '+(Number(d.group_lots)>0?'+':'')+Number(d.group_lots).toLocaleString('zh-TW')+' 張');
    var days=d.hit_days!=null&&d.total_days!=null?('近 '+esc(d.hit_days)+'／'+esc(d.total_days)+' 日同向'):'',amount=d.amount_billion!=null?Number(d.amount_billion).toFixed(2)+' 億':'',sourceNote=split.length?'':'舊資料正在重建法人拆分';
    var signal=String(r.signal||''),directionClass=signal==='買轉賣'?'chip-buy-to-sell':signal==='賣轉買'?'chip-sell-to-buy':'chip-neutral';
    return '<div class="wb-chip-card"><button type="button" class="wb-row wb-chip-row" data-code="'+esc(r.code)+'" data-source="籌碼"><span class="wb-row-main"><span class="wb-tag 籌碼">籌碼</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><small class="wb-chip-direction '+directionClass+'">方向變化：'+esc(signal||'籌碼異動')+'</small><small class="wb-chip-note">'+esc(d.plain_note||'依已保存法人資料整理')+'</small><small class="wb-chip-split">'+esc(split.join('　')||sourceNote)+'</small></span><span class="wb-chip-amount"><b>'+(r.price==null?'資料價格 —':money(r.price))+'</b><small>最新資料價格</small></span><span class="wb-chip-meta"><b>'+(r.score==null?'綜合分數：不評分':esc(r.score))+'</b><small>'+esc(days||'已保存資料')+'　'+esc(amount||'金額未提供')+'</small></span><span>›</span></button><div class="wb-chip-chart"><button type="button" class="wb-chip-chart-btn" data-chip-chart="institutional" data-code="'+esc(r.code)+'">📊 查看近20日法人圖表</button><div class="wb-chip-chart-host" hidden></div></div></div>';
  }
  function institutionalHistoryUrl(code){
    return api('/web/api/workbench/strategy-detail?code='+encodeURIComponent(code)+'&kind=institutional');
  }
  function bindChipCharts(){
    rowsEl.querySelectorAll('[data-chip-chart]').forEach(function(btn){
      btn.addEventListener('click',function(ev){
        ev.preventDefault();ev.stopPropagation();
        var wrap=btn.parentElement,host=wrap.querySelector('.wb-chip-chart-host');
        if(!host)return;
        if(!host.hidden){host.hidden=true;btn.textContent='查看近20日法人圖表';return;}
        host.hidden=false;
        btn.textContent='隱藏近20日法人圖表';
        var code=btn.dataset.code;
        window.StockBotInstitutionalChart.load(host,code,institutionalHistoryUrl(code));
      });
    });
  }
  function renderEtfRow(r){
    var d=r.detail||{},score=r.score==null?null:Number(r.score),period=d.period_label||r.metric_label||'既有比較期間',returnPct=d.return_pct!=null?Number(d.return_pct):Number(r.return_pct),excess=d.excess_pct!=null?Number(d.excess_pct):Number(r.excess_pct),yieldPct=d.annualized_yield_pct==null?null:Number(d.annualized_yield_pct);
    function signed(v,suffix){return v==null||isNaN(v)?'尚無資料':(v>0?'+':'')+Number(v).toFixed(1)+(suffix||'%');}
    // 年化殖利率要官方除息紀錄涵蓋約 11 個月以上才給值，
    // 原本 null 就整格不顯示，畫面一片空白，看起來像所有 ETF 都不配息。
    // 改成退一步顯示實際觀察到的配息率，並標明涵蓋期間不足以年化。
    function yieldCell(){
      var obs=d.observed_yield_pct==null?null:Number(d.observed_yield_pct);
      var days=d.yield_coverage_days==null?null:Number(d.yield_coverage_days);
      var st=String(d.yield_status||'');
      if(yieldPct!=null&&!isNaN(yieldPct)){
        return '<span class="wb-etf-metric"><small>年化配息殖利率</small><b>'+esc(signed(yieldPct,'%'))+'</b></span>';
      }
      if(st==='non_distributing'){
        return '<span class="wb-etf-metric"><small>配息</small><b>不配息</b></span>';
      }
      if(obs!=null&&!isNaN(obs)){
        var months=days?Math.max(1,Math.round(days/30)):null;
        return '<span class="wb-etf-metric"><small>近期配息率'+(months?('（僅'+months+'個月）'):'')+'</small><b>'+esc(signed(obs,'%'))+'</b></span>';
      }
      return '<span class="wb-etf-metric"><small>年化配息殖利率</small><b>官方紀錄不足</b></span>';
    }
    var metrics='<span class="wb-etf-metric"><small>價格報酬</small><b class="'+(returnPct>0?'wb-up':returnPct<0?'wb-down':'wb-flat')+'">'+esc(signed(returnPct,'%'))+'</b></span>'+'<span class="wb-etf-metric"><small>相對同期大盤</small><b class="'+(excess>0?'wb-up':excess<0?'wb-down':'wb-flat')+'">'+esc(signed(excess,' 個百分點'))+'</b></span>'+yieldCell();
    var comment=d.comment||r.signal||'尚無原始評論',range=(d.start_date||d.end_date)?('比較區間：'+(d.start_date||'—')+' 至 '+(d.end_date||'—')):period;
    return '<button type="button" class="wb-row wb-etf-row" data-code="'+esc(r.code)+'" data-source="ETF" data-row-key="'+esc(r.row_key||'')+'"><small class="wb-etf-period-title">'+esc(period)+'</small><span class="wb-etf-top"><span class="wb-etf-title"><span class="wb-tag ETF">ETF</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><small class="wb-industry">'+esc(r.industry)+'</small></span><span class="wb-etf-score"><small>排名分數</small><b>'+(score==null?'尚無資料':esc(score.toFixed(1)))+(score==null?'':'<em> 分</em>')+'</b></span></span>'+(d.score_breakdown?('<small class="wb-etf-breakdown">'+esc(d.score_breakdown)+'</small>'):'')+'<span class="wb-etf-metrics">'+metrics+'</span><p class="wb-etf-comment"><small>原始評論</small>'+esc(comment)+'</p><small class="wb-etf-period-note">'+esc(range)+'</small></button>';
  }
  function renderHoldingRow(r){var d=r.detail||{},shares=Number(d.position_shares||0),score=r.score!=null?Number(r.score):null,scoreText=score==null?'未評分':'綜合 '+score.toFixed(0)+' 分',scoreClass=score==null?'wb-flat':'wb-score',weight=r.weight!=null?Number(r.weight):null,wd=r.weight_delta!=null?Number(r.weight_delta):null,wdText=wd==null?'':(wd>0?'↑ '+wd.toFixed(2)+'%':wd<0?'↓ '+Math.abs(wd).toFixed(2)+'%':'→ 0.00%'),wdClass=wd==null?'wb-flat':wd>0?'wb-up':wd<0?'wb-down':'wb-flat',price=r.price!=null?money(r.price):'—',today=r.change_pct!=null?pct(r.change_pct):'—';return '<button type="button" class="wb-row wb-holding-row" data-code="'+esc(r.code)+'" data-source="'+esc(r.source)+'"><span class="wb-row-main"><span class="wb-tag 持股">持股</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><small class="wb-industry">個人庫存</small><small class="wb-fact-line">持有 '+shares.toLocaleString('zh-TW')+' 股　今日 '+esc(today)+'</small></span><span class="wb-holding-weight"><b>'+(weight==null?'—':weight.toFixed(1)+'%')+'</b><small>目前權重</small><em class="'+wdClass+'">'+esc(wdText)+'</em></span><span class="wb-holding-price"><b>'+esc(price)+'</b><small>'+esc(scoreText)+'</small></span><span>›</span></button>';}function wbxLots(v){var n=Number(v);if(v==null||!isFinite(n))return '—';var a=Math.abs(Math.round(n)).toLocaleString('zh-TW');return n>0?'+'+a:n<0?'−'+a:'0';}
  function wbxTone(v){var n=Number(v);return n>0?'wbx-up':n<0?'wbx-down':'wbx-flat';}
  function wbxChg(v){var n=Number(v);if(v==null||!isFinite(n))return '';return '<small class="'+wbxTone(n)+'">'+(n>0?'▲':n<0?'▼':'')+Math.abs(n).toFixed(2)+'%</small>';}
  function wbxMd(t){var m=String(t||'').match(/(\d{4})[-\/]?(\d{2})[-\/]?(\d{2})/);return m?Number(m[2])+'/'+Number(m[3]):(t?String(t):'');}
  function wbxMatch(r){var q=String(state.query||'').trim().toLowerCase();return !q||[r.code,r.name,r.industry].join(' ').toLowerCase().indexOf(q)>-1;}
  function wbxBind(){
    if(rowsEl.dataset.wbxBound)return;
    rowsEl.dataset.wbxBound='1';
    rowsEl.addEventListener('click',function(e){
      var act=e.target.closest&&e.target.closest('[data-wbx]');
      if(act){
        e.preventDefault();
        var k=act.getAttribute('data-wbx'),v=act.getAttribute('data-v');
        if(k==='turn-state')state.wbxTurnState=v;
        else if(k==='chip-group')state.wbxChipGroup=v;
        else if(k==='chip-view')state.wbxChipView=v;
        else if(k==='more')state['wbxMore'+v]=true;
        render();
        return;
      }
      var card=e.target.closest&&e.target.closest('.wbx-card');
      if(!card)return;
      var row=card.dataset.rowKey?state.rows.find(function(x){return x.row_key===card.dataset.rowKey;}):state.rows.find(function(x){return String(x.code)===card.dataset.code&&x.source===card.dataset.source;});
      if(row){e.preventDefault();showDetail(row);}
    });
  }
  function wbxTurnRow(r,maxAbs){
    var d=r.detail||{},total=Number(r.institutional_lots)||0,state=d.state||'observing',score=Math.max(0,Math.min(5,Math.round(Number(r.turning_score)||0)));
    var facts=[],reasons=Array.isArray(d.reasons)?d.reasons:[];
    if(String(d.breakout||'').indexOf('突破')===0)facts.push('價格創新高');
    reasons.forEach(function(t){
      t=String(t||'');
      if(t.indexOf('收盤')===0&&t.indexOf('站回')>0)facts.push('站回月線');
      else if(t.indexOf('收盤')===0&&t.indexOf('跌破20日均線')>0)facts.push('跌破月線');
      else if(t.indexOf('連續上漲')===0)facts.push(t.replace('連續上漲 ','連漲 '));
      else if(t.indexOf('連續下跌')===0)facts.push(t.replace('連續下跌 ','連跌 '));
      else if(t.indexOf('成交量約為')===0){var m=t.match(/([0-9.]+) 倍/);if(m&&Number(m[1])>=1.3)facts.push('量 '+m[1]+'×');}
    });
    var tag=state==='invalid'?((d.invalid_reasons&&d.invalid_reasons[0])||d.state_reason||'已失效'):(facts.slice(0,3).join(' · ')||String(d.flow||''));
    var w=Math.max(6,Math.round(Math.sqrt(Math.abs(total)/(maxAbs||1))*100));
    var ring=state==='invalid'?'<span class="wbx-ring wbx-ring-off"><i>失效</i></span>':'<span class="wbx-ring" style="--p:'+(score*20)+'"><i>'+score+'</i></span>';
    return '<button type="button" class="wbx-card wbx-row wbx-'+state+'" data-code="'+esc(r.code)+'" data-source="轉折" data-row-key="'+esc(r.row_key||'')+'">'
      +ring
      +'<span class="wbx-main"><span class="wbx-nm"><b>'+esc(r.name)+'</b><small>'+esc(r.code)+'</small></span><span class="wbx-tg">'+esc(tag)+'</span></span>'
      +'<span class="wbx-flowb"><em class="'+wbxTone(total)+'">'+wbxLots(total)+' 張</em><span class="wbx-bar"><i class="'+(total>0?'wbx-bar-up':'wbx-bar-down')+'" style="width:'+w+'%"></i></span></span>'
      +'<span class="wbx-px"><span class="wbx-lim" data-lim="'+(window.sbLimit?window.sbLimit(r.price,r.change_pct,r.code):'')+'"><b>'+(Number(r.price)>=1000?Number(r.price).toLocaleString('zh-TW',{maximumFractionDigits:0}):money(r.price))+'</b>'+wbxChg(r.change_pct)+'</span></span>'
      +'</button>';
  }
  function renderTurningGrouped(){
    wbxBind();
    var all=state.rows.filter(function(r){return r.source==='轉折';});
    var meta=state.sources['轉折']||{};
    if(!all.length){
      rowsEl.innerHTML='<div class="wbx-empty"><b>目前沒有轉折資料</b><small>收盤後法人資料整理完成就會出現；剛收盤的話，過幾分鐘再重新整理。</small></div>';
      count.textContent='';return;
    }
    var counts={confirmed:0,observing:0,invalid:0};
    all.forEach(function(r){var k=(r.detail||{}).state||'observing';if(counts[k]!=null)counts[k]++;});
    var st=state.wbxTurnState;
    if(!st||!counts[st])st=counts.confirmed?'confirmed':counts.observing?'observing':'invalid';
    var inSt=all.filter(function(r){return ((r.detail||{}).state||'observing')===st&&wbxMatch(r);});
    var order=function(a,b){return Number(b.turning_score||0)-Number(a.turning_score||0)||Math.abs(Number(b.institutional_lots||0))-Math.abs(Number(a.institutional_lots||0));};
    var ups=inSt.filter(function(r){return Number(r.institutional_lots)>0;}).sort(order);
    var downs=inSt.filter(function(r){return Number(r.institutional_lots)<0;}).sort(order);
    var maxAbs=1;inSt.forEach(function(r){maxAbs=Math.max(maxAbs,Math.abs(Number(r.institutional_lots)||0));});
    var instDate=wbxMd(meta.date||(all[0].detail||{}).source_date);
    var pDates={};all.forEach(function(r){var p=(r.detail||{}).price_date;if(p)pDates[p]=1;});
    var pList=Object.keys(pDates).sort(),pTxt=pList.length?wbxMd(pList[pList.length-1]):'';
    var oldPrice=pList.length&&instDate&&wbxMd(pList[0])!==instDate;
    var stLabels={confirmed:'已確認',observing:'觀察中',invalid:'已失效'};
    var stHelp={confirmed:'法人、價格、量能多項同時轉向。圓圈是符合幾項轉折條件（滿分 5）；長條是三大法人今天買賣超的大小。',observing:'已有部分改變，還沒到確認門檻。圓圈是符合幾項條件（滿分 5）。',invalid:'原本的轉折被目前價格走勢否定，僅供參考。'};
    var tabs=['confirmed','observing','invalid'].map(function(k){return '<button type="button" data-wbx="turn-state" data-v="'+k+'" class="wbx-tab'+(k===st?' wbx-cur':'')+'">'+stLabels[k]+'<b>'+counts[k]+'</b></button>';}).join('');
    var cap=state.wbxMoreTurn?9999:10;
    function section(label,cls,xs){
      if(!xs.length)return '';
      var shown=xs.slice(0,cap);
      return '<div class="wbx-sec"><b class="'+cls+'">'+label+'</b><span>'+xs.length+' 檔</span></div><div class="wbx-list">'+shown.map(function(r){return wbxTurnRow(r,maxAbs);}).join('')+'</div>';
    }
    var body=section('法人買超','wbx-up',ups)+section('法人賣超','wbx-down',downs);
    if(!body)body='<div class="wbx-empty"><b>這一類目前沒有標的</b><small>換上面的分頁看看。</small></div>';
    var rest=(ups.length>cap?ups.length-cap:0)+(downs.length>cap?downs.length-cap:0);
    var more=(!state.wbxMoreTurn&&rest>0)?'<button type="button" class="wbx-more" data-wbx="more" data-v="Turn">顯示其餘 '+rest+' 檔</button>':'';
    rowsEl.innerHTML='<section class="wbx-panel">'
      +'<header class="wbx-hd"><h3>轉折觀察</h3><p>法人資料 <b>'+esc(instDate||'—')+'</b> · 收盤價 <b>'+esc(pTxt||'—')+'</b>'+(oldPrice?' <span class="wbx-warn">部分價格較舊</span>':'')+'<br>法人買賣方向和前 5 日平均不同，再對照價格與量能。'+(meta.gap?'<br><span class="wbx-warn">'+esc(meta.gap)+'</span>':'')+'</p></header>'
      +'<div class="wbx-tabs">'+tabs+'</div>'
      +'<p class="wbx-help">'+stHelp[st]+'</p>'
      +body+more
      +'</section>';
    count.textContent='';
  }
  var WBX_CHIP_GROUPS=[['外資投信同買','同買'],['投信認養','投信買'],['外資認養','外資買'],['突變','換方向'],['投信調節','投信賣'],['外資投信同賣','同賣']];
  /* 避雷：中兩個以上警訊才有字，內容由 caution.py 算好。 */
  function wbxCaution(r){return r.caution?'<span class="wbx-cau"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 2.8 20h18.4z"/><path d="M12 10.5v4M12 17.4v.1"/></svg>'+esc(r.caution.text)+'</span>':'';}
  /* 規則卡片：放在名單下面，一步一句話，條件做成小標籤。 */
  function wbxRules(steps){
    return '<section class="wbx-rules"><h4>規則</h4>'+steps.map(function(s){
      return '<div class="wbx-step"><i>'+s.key+'</i><div><b>'+s.title+'</b>'+(s.text?'<p>'+s.text+'</p>':'')
        +(s.boxes?'<div class="wbx-fac">'+s.boxes.map(function(x){return '<div><b>'+x[0]+'</b><small>'+x[1]+'</small></div>';}).join('')+'</div>':'')
        +(s.chips?'<div class="wbx-chips">'+s.chips.map(function(x){return '<span>'+x+'</span>';}).join('')+'</div>':'')+'</div></div>';}).join('')+'</section>';
  }
  var WBX_CAUTION_STEP={key:'雷',title:'有警訊會標出來',text:'中兩項以上才標。過去這種股票平均每月比一般股票少賺 0.6% 到 0.9%，只是提醒，不會從名單拿掉。',chips:['近三個月營收年增排最後 20%','營收離一年高點最遠的 20%','近八季有三季以上虧損','股價離一年高點最遠的 20%']};
  var WBX_RADAR_RULES=[
    {key:'找',title:'先從全市場找 240 檔',text:'成交金額大、漲幅前面的先挑出來，再一檔一檔檢查。',chips:['電子股成交 1 億以上','其他股票 3 千萬以上']},
    {key:'選',title:'三個都符合才列',boxes:[['創新高','超過前 20 或 60 天最高'],['沒漲太多','當天漲不到 3%'],['沒爆量','不到平均量的 1.5 倍']]},
    {key:'問',title:'漲超過 3% 為什麼不列？',text:'回測裡當天漲越多、量越大的，之後表現越差。3% 是看過過去資料後畫的線，不是超過就一定跌。'},
    {key:'排',title:'成交金額大的排前面',text:'盤中的量還沒走完，名單會變，看收盤後的比較準。',chips:['通常一天 2 檔左右','有時一檔都沒有']},
    {key:'比',title:'比亂買好，但沒贏大盤',text:'過去五年每檔抱 60 天，平均一年約 14%，同期大盤含息約 19%。'},
    WBX_CAUTION_STEP];
  var WBX_CHIP_RULES=[
    {key:'買',title:'誰在持續買',boxes:[['同買','外資和投信都在買'],['投信買','10 天裡至少買 6 天'],['外資買','近 10 天持續買']],text:'回測裡「同買」最好，但多半是因為裡面大型股多。外資也可能是跟著指數或 ETF 調整。'},
    {key:'變',title:'今天突然換方向',text:'最新一天的買賣和前 5 天平均相反，或突然放大。看不出接下來會漲或跌。'},
    {key:'賣',title:'誰在持續賣',text:'回測裡這些股票後來沒有比較差，不用看到就急著賣。'},
    {key:'排',title:'金額大的排前面',text:'長條越長，買賣的金額越大。'},
    WBX_CAUTION_STEP];
  function wbxChipRow(r,group,i,maxAmt){
    var d=r.detail||{},sell=group==='投信調節'||group==='外資投信同賣';
    var nm='<span class="wbx-nm"><b>'+esc(r.name)+'</b><small>'+esc(r.code)+'</small></span>';
    if(group==='突變'){
      var ev=String(d.event_type||r.signal||'方向變化'),tone=wbxTone(r.institutional_lots);
      var ratio=Number(d.magnitude_ratio),note=ratio>=20?'量遠高於前 5 日平均':ratio>=2.5?'量約前 5 日平均的 '+ratio.toFixed(1)+' 倍':'';
      var inv='外資 '+wbxLots(d.foreign_lots)+' · 投信 '+wbxLots(d.trust_lots)+' · 自營 '+wbxLots(d.dealer_lots);
      return '<button type="button" class="wbx-card wbx-crow wbx-shiftrow" data-code="'+esc(r.code)+'" data-source="籌碼">'
        +'<span class="wbx-rk"><i class="'+tone+'"></i></span>'
        +'<span class="wbx-main">'+nm+'<span class="wbx-tg">'+esc(inv)+'</span>'+(note?'<span class="wbx-tg">'+esc(note)+'</span>':'')+wbxCaution(r)+'</span>'
        +'<span class="wbx-amt"><b class="'+tone+'">'+esc(ev)+'</b><small>今日合計 '+wbxLots(r.institutional_lots)+' 張</small></span>'
        +'</button>';
    }
    var total=Number(d.total_days)||10,hit=Math.max(0,Math.min(total,Number(d.hit_days)||0)),sq='';
    if(d.hit_days!=null){for(var k=0;k<total;k++)sq+='<s class="'+(k<hit?(sell?'dn':'up'):'')+'"></s>';}
    var amt=d.amount_billion==null?null:Math.abs(Number(d.amount_billion));
    var w=amt==null?0:Math.max(4,Math.round(amt/(maxAmt||1)*100));
    var lotsTxt='';
    if(group==='外資投信同買'||group==='外資投信同賣')lotsTxt='外資 '+wbxLots(d.foreign_lots)+' · 投信 '+wbxLots(d.trust_lots)+' 張';
    else if(group==='投信認養'||group==='投信調節')lotsTxt='投信 '+wbxLots(d.trust_lots!=null?d.trust_lots:r.institutional_lots)+' 張';
    else lotsTxt='外資 '+wbxLots(d.foreign_lots!=null?d.foreign_lots:r.institutional_lots)+' 張';
    return '<button type="button" class="wbx-card wbx-crow" data-code="'+esc(r.code)+'" data-source="籌碼">'
      +'<span class="wbx-rk'+(i<3?' top':'')+'">'+(i+1)+'</span>'
      +'<span class="wbx-main">'+nm
      +'<span class="wbx-cbar"><i class="'+(sell?'wbx-bar-down':'wbx-bar-up')+'" style="width:'+w+'%"></i></span>'
      +'<span class="wbx-dots">'+sq+(d.hit_days!=null?'<em>'+hit+'/'+total+' 天</em>':'')+'</span>'
      +'<span class="wbx-tg">'+esc(lotsTxt)+'</span>'+wbxCaution(r)+'</span>'
      +'<span class="wbx-amt">'+(amt==null?'':'<b class="'+(sell?'wbx-down':'wbx-up')+'">'+amt.toFixed(amt>=100?0:1)+'<u> 億</u></b>')+'<small>近 10 日淨'+(sell?'賣':'買')+'</small></span>'
      +'</button>';
  }
  function wbxSign(v){var n=Number(v);if(v==null||!isFinite(n))return '—';return (n>0?'+':n<0?'−':'')+Math.abs(Math.round(n))+'%';}
  function wbxSparkSvg(c){
    var w=64,h=24,lo=Math.min.apply(null,c),hi=Math.max.apply(null,c),rg=(hi-lo)||1;
    var pts=c.map(function(v,i){return (i*(w-2)/(c.length-1)+1).toFixed(1)+','+(h-3-(v-lo)/rg*(h-6)).toFixed(1);}).join(' ');
    return '<svg width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'"><polyline points="'+pts+'" fill="none" stroke="'+(c[c.length-1]>=c[0]?'var(--wbx-up)':'var(--wbx-down)')+'" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></svg>';
  }
  /* 評分用的月線不含當天；列表顯示改用「含當天」的月線，才會和內頁 K 線一致。評分不受影響。 */
  function wbxGapFix(h,c){
    if(!c||c.length!==20)return;
    var card=h.closest('.wbx-rich'),cell=card&&card.querySelector('[data-wbx-gap]');if(!cell)return;
    var avg=c.reduce(function(a,b){return a+Number(b);},0)/20,gap=(Number(c[19])/avg-1)*100;
    if(isFinite(gap))cell.textContent=(gap>0?'+':'')+gap.toFixed(1)+'%';
  }
  function wbxSparkLoad(){
    var cache=state.wbxSpark=state.wbxSpark||{},asked=state.wbxSparkAsked=state.wbxSparkAsked||{};
    function paint(){[].slice.call(rowsEl.querySelectorAll('.wbx-spk')).forEach(function(h){var c=cache[h.getAttribute('data-code')];if(c&&c.length>=5)h.innerHTML=wbxSparkSvg(c);wbxGapFix(h,c);});}
    paint();
    var need=[];[].slice.call(rowsEl.querySelectorAll('.wbx-spk')).forEach(function(h){var c=h.getAttribute('data-code');if(!(c in cache)&&!asked[c]&&need.indexOf(c)<0)need.push(c);});
    need=need.slice(0,40);
    if(!need.length)return;
    need.forEach(function(c){asked[c]=1;});
    fetch(api('/web/api/workbench/sparklines?codes='+encodeURIComponent(need.join(','))),{credentials:'same-origin',headers:{Accept:'application/json'}})
      .then(function(r){return r.json();})
      .then(function(j){var s=(j&&j.series)||{};need.forEach(function(c){cache[c]=s[c]||[];});paint();})
      .catch(function(){need.forEach(function(c){delete asked[c];});});
  }
  function wbxRichRow(r){
    var d=r.detail||{},isBh=r.source==='黑馬',cells,tags=[],rs=null;
    function cell(a,b){return '<span><em>'+a+'</em><b>'+b+'</b></span>';}
    if(isBh){
      var ry=d.revenue_yoy!=null?d.revenue_yoy:r.cum_yoy;
      cells=cell('營收年增',wbxSign(ry))+cell('殖利率',r.yield==null?'—':Number(r.yield).toFixed(1)+'%')+cell('本益比',r.pe==null?'—':Number(r.pe).toFixed(1));
      if(d.breakout)tags.push('<span class="gold">'+esc(d.breakout)+'</span>');
      var st=d.raw_radar_state||r.radar_state;if(st)tags.push('<span>'+esc(st)+'</span>');
    }else{
      rs=d.radar_score||null;
      var dist=rs&&rs.dist20_pct!=null?Number(rs.dist20_pct):null;
      cells=cell('量能',d.vol_ratio==null?'—':Number(d.vol_ratio).toFixed(1)+'×')+'<span><em>離月線</em><b data-wbx-gap>'+(dist==null?'—':(dist>0?'+':'')+dist.toFixed(1)+'%')+'</b></span>'+cell('連漲',r.up_streak==null?'—':esc(r.up_streak)+' 日');
      if(rs&&rs.breakout_type&&rs.breakout_type!=='未確認突破')tags.push('<span class="gold">'+esc(rs.breakout_type)+'</span>');
      if(r.radar_state)tags.push('<span>'+esc(r.radar_state)+'</span>');
      if(r.macd_cross)tags.push('<span>'+esc(r.macd_cross)+'</span>');
    }
    var arrived=arrivalsBySource.get(r.source)&&arrivalsBySource.get(r.source).has(String(r.code));
    if(arrived)tags.unshift('<span class="gold">新入榜</span>');
    var bd=r.buy_days==null?null:Math.max(0,Math.min(10,Math.round(Number(r.buy_days)))),dots='';
    if(bd!=null){for(var k=0;k<10;k++)dots+='<s class="'+(k<bd?'on':'')+'"></s>';dots='<span class="wbx-dots2">'+dots+'<em>法人買 '+bd+'/10 天</em></span>';}
    var tv=r.turnover==null?'':'<small class="wbx-tv">成交 '+Number(r.turnover).toFixed(1)+' 億</small>';
    return '<div class="wbx-item"><button type="button" class="wbx-card wbx-rich" data-code="'+esc(r.code)+'" data-source="'+esc(r.source)+'" data-row-key="'+esc(r.row_key||'')+'"'+(arrived?' data-wb-new'+(r.source==='雷達'?' data-radar-new':''):'')+'>'
      +'<span class="wbx-main"><span class="wbx-nm"><b>'+esc(r.name)+'</b><small>'+esc(r.code)+' · '+esc(r.industry||'')+'</small></span>'
      +'<span class="wbx-cells">'+cells+'</span>'+dots+(tags.length?'<span class="wbx-tags">'+tags.join('')+'</span>':'')+wbxCaution(r)+'</span>'
      +'<span class="wbx-px"><span class="wbx-lim" data-lim="'+(window.sbLimit?window.sbLimit(r.price,r.change_pct,r.code):'')+'"><b>'+(Number(r.price)>=1000?Number(r.price).toLocaleString('zh-TW',{maximumFractionDigits:0}):money(r.price))+'</b>'+wbxChg(r.change_pct)+'</span><span class="wbx-spk" data-code="'+esc(r.code)+'"></span>'+tv+'</span>'
      +'</button></div>';
  }
  function wbxRichList(list){
    wbxBind();
    var vis=list.slice(0,20),more=list.slice(20);
    return '<div class="wbx-panel"><div class="wbx-list">'+vis.map(wbxRichRow).join('')+'</div>'
      +(more.length?'<details class="wbx-moredet"><summary>其餘 '+more.length+' 檔</summary><div class="wbx-list">'+more.map(wbxRichRow).join('')+'</div></details>':'')+wbxRules(WBX_RADAR_RULES)+'</div>';
  }
  /* 籌碼的四個看法：買賣榜是這裡自己的名單，另外三個是全市場排行 (home_chips.py)。 */
  var WBX_CHIP_VIEWS=[['list','買賣榜'],['1','連買鎖碼'],['2','大戶增加'],['3','融資減少']];
  function wbxChipViews(view){
    return '<div class="wbx-tabs wbx-views">'+WBX_CHIP_VIEWS.map(function(x){return '<button type="button" data-wbx="chip-view" data-v="'+x[0]+'" class="wbx-tab'+(x[0]===view?' wbx-cur':'')+'" aria-current="'+(x[0]===view)+'">'+x[1]+'</button>';}).join('')+'</div>';
  }
  function renderChipsBoard(view){
    var saved=state.wbxBoards,box=rowsEl.querySelector('.wbx-boards');
    count.textContent='';
    if(!box||box.dataset.done!==String(!!saved)){
      rowsEl.innerHTML='<section class="wbx-panel wbx-boards" data-done="'+!!saved+'"><div data-wbx-views></div>'+(saved||'<div class="wb-skeleton" role="status" aria-label="正在讀取排行"></div>')+'</section>';
      box=rowsEl.querySelector('.wbx-boards');
    }
    box.dataset.view=view;
    box.querySelector('[data-wbx-views]').innerHTML=wbxChipViews(view);
    if(saved||state.wbxBoardsLoading)return;
    state.wbxBoardsLoading=true;
    fetch('/web/api/home-chips',{credentials:'same-origin',cache:'no-store'}).then(function(r){if(!r.ok)throw 0;return r.text();}).then(function(html){
      if(html.indexOf('hc-z-1')<0)throw 0;state.wbxBoards=html;state.wbxBoardsLoading=false;
      if(root.isConnected&&state.source==='籌碼')render();
    }).catch(function(){
      state.wbxBoardsLoading=false;
      var wait=root.isConnected&&rowsEl.querySelector('.wbx-boards .wb-skeleton');
      if(wait)wait.outerHTML='<div class="wbx-empty"><b>排行暫時讀不到</b><small>點上面的分頁再試一次。</small></div>';
    });
  }
  function renderChipsGrouped(list){
    wbxBind();
    var view=state.wbxChipView||'list';
    if(view!=='list'){renderChipsBoard(view);return;}
    var labels=WBX_CHIP_GROUPS.map(function(g){return g[0];});
    var by={};labels.forEach(function(k){by[k]=[];});
    list.filter(wbxMatch).forEach(function(r){var k=labels.indexOf(r.signal)>=0&&r.signal!=='突變'?r.signal:'突變';by[k].push(r);});
    var meta=state.sources['籌碼']||{};
    var first=labels.filter(function(k){return by[k].length;})[0]||labels[0];
    var g=state.wbxChipGroup;
    if(!g||!by[g]||!by[g].length)g=first;
    var amtOf=function(r){return Math.abs(Number((r.detail||{}).amount_billion||r.institutional_amount||0));};
    var cur=by[g].slice().sort(function(a,b){return amtOf(b)-amtOf(a)||Math.abs(Number(b.institutional_lots||0))-Math.abs(Number(a.institutional_lots||0));});
    var maxAmt=1;cur.forEach(function(r){maxAmt=Math.max(maxAmt,amtOf(r));});
    var tabs=WBX_CHIP_GROUPS.map(function(x){var k=x[0];return '<button type="button" data-wbx="chip-group" data-v="'+esc(k)+'" class="wbx-sel'+(k===g?' on':'')+'">'+x[1]+'<b>'+by[k].length+'</b></button>';}).join('');
    var shown=state.wbxMoreChip?cur:cur.slice(0,10);
    var body=shown.map(function(r,i){return wbxChipRow(r,g,i,maxAmt);}).join('');
    body=body?'<div class="wbx-list">'+body+'</div>':'<div class="wbx-empty"><b>這一類目前沒有標的</b><small>換上面的分類看看。</small></div>';
    var more=(!state.wbxMoreChip&&cur.length>10)?'<button type="button" class="wbx-more" data-wbx="more" data-v="Chip">顯示其餘 '+(cur.length-10)+' 檔</button>':'';
    rowsEl.innerHTML='<section class="wbx-panel">'+wbxChipViews(view)
      +'<header class="wbx-hd"><h3>籌碼</h3><p>法人資料 <b>'+esc(wbxMd(meta.date)||'—')+'</b> · 近 10 個交易日'+(meta.gap?'<br><span class="wbx-warn">'+esc(meta.gap)+'</span>':'')+'</p></header>'
      +'<div class="wbx-selrow">'+tabs+'</div>'
      +body+more+wbxRules(WBX_CHIP_RULES)
      +'</section>';
    count.textContent='';
  }
  function renderEtfGrouped(list){var periods=[['short','短期'],['long','長期']],categories=['主動式','高股息','市值型','主題型'];var html=periods.map(function(p){var periodRows=list.filter(function(r){return (r.detail||{}).period_key===p[0];});if(!periodRows.length)return '';var label=(periodRows[0].detail||{}).period_label||p[1]+'價格報酬';var blocks=categories.map(function(category){var xs=periodRows.filter(function(r){return r.industry===category;});if(!xs.length)return '';var visible=xs.slice(0,3).map(renderEtfRow).join(''),more=xs.slice(3).map(renderEtfRow).join('');return '<section class="wb-etf-category"><h4>'+esc(category)+' <small>'+xs.length+' 檔</small></h4>'+visible+(more?'<details class="wb-result-more"><summary>其餘 '+(xs.length-3)+' 檔</summary>'+more+'</details>':'')+'</section>';}).join('');return '<section class="wb-etf-period"><h3><strong>'+esc(p[1])+'排名</strong><small>'+esc(label)+'</small></h3>'+blocks+'</section>';}).join('');rowsEl.innerHTML=html||'<div class="wb-empty">目前沒有已保存的 ETF 短期／長期排名資料。</div>';count.textContent='ETF 依舊版短期／長期及四種類別分組；每類先顯示 3 檔';}   function reviewCacheKey(){return 'stockbot_workbench_review_v4';}function restoreReviewCache(){if(state.review)return;try{var saved=JSON.parse(sessionStorage.getItem(reviewCacheKey())||'null');if(saved&&saved.at&&Date.now()-saved.at<300000&&saved.data&&Array.isArray(saved.data.modes)&&!saved.data.statistics_building)state.review=saved.data;}catch(e){}}function scheduleReviewRead(){
    if(state.reviewDisposed||!root.isConnected||state.source!=='成效'||document.hidden||state.reviewPollTimer)return;
    if((state.reviewPollCount||0)>=120){note.textContent='統計更新時間較長，可按重新整理再確認；上次結果保留。';return;}
    state.reviewPollCount=(state.reviewPollCount||0)+1;
    state.reviewPollTimer=window.setTimeout(function(){state.reviewPollTimer=null;if(!state.reviewDisposed&&root.isConnected&&state.source==='成效'&&!document.hidden)requestReview(true);},15000);
  }
  function resumeReviewReads(){if(document.hidden||state.reviewDisposed||!root.isConnected||state.source!=='成效')return;requestReview(true);var factors=rowsEl.querySelector('#wbFactors');if(factors&&factors.open)factors.dispatchEvent(new Event('stockbot:factorrefresh'));}
  document.addEventListener('visibilitychange',resumeReviewReads);
  function stopReviewReads(){state.reviewDisposed=true;document.removeEventListener('visibilitychange',resumeReviewReads);if(state.factorTimer)clearTimeout(state.factorTimer);state.factorTimer=null;if(state.factorController)state.factorController.abort();if(state.reviewPollTimer)clearTimeout(state.reviewPollTimer);state.reviewPollTimer=null;if(state.reviewController)state.reviewController.abort();document.removeEventListener('stockbot:pageleaving',stopReviewReads);window.removeEventListener('pagehide',stopReviewReads);}
  document.addEventListener('stockbot:pageleaving',stopReviewReads);window.addEventListener('pagehide',stopReviewReads);
  function requestReview(force){
    if(state.reviewDisposed||!root.isConnected||state.reviewLoading)return;
    restoreReviewCache();
    if(!force&&state.review){if(state.source==='成效')render();if(state.review.statistics_building||state.review.statistics_deferred)scheduleReviewRead();return;}
    state.reviewLoading=true;
    var controller=window.AbortController?new AbortController():null;state.reviewController=controller;
    var timeout=window.setTimeout(function(){if(controller)controller.abort();},15000);
    fetch(api('/web/api/workbench/review'),{credentials:'same-origin',signal:controller?controller.signal:undefined}).then(function(r){
      if(r.status===401)throw new Error('AUTH');if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json();
    }).then(function(data){
      if(state.reviewDisposed||!root.isConnected)return;if(!data.ok)throw new Error('DATA');
      state.review=data;state.reviewLoading=false;
      if(!data.statistics_building&&!data.statistics_deferred){if(state.reviewPollTimer){clearTimeout(state.reviewPollTimer);state.reviewPollTimer=null;}try{sessionStorage.setItem(reviewCacheKey(),JSON.stringify({at:Date.now(),data:data}));}catch(e){}}
      if(state.source==='成效')render();
      if(data.statistics_building||data.statistics_deferred)scheduleReviewRead();
    }).catch(function(e){
      state.reviewLoading=false;if(state.reviewDisposed||!root.isConnected)return;
      if(e.message==='AUTH'){location.reload();return;}
      if(state.source==='成效'){
        if(state.review){render();note.textContent='更新暫時失敗，保留上次統計；稍後自動重試。';}
        else rowsEl.innerHTML='<div class="wb-empty">成效暫時無法讀取，稍後自動重試；也可按上方重新整理。</div>';
      }
      scheduleReviewRead();
    }).finally(function(){window.clearTimeout(timeout);});
  }
  function reviewMetric(label,value,kind,sub){var cls=value==null?'wb-flat':Number(value)>0?'wb-up':Number(value)<0?'wb-down':'wb-flat',text=value==null?'未提供':reviewPct(value);return '<span class="wb-review-metric"><small>'+esc(label)+'</small><b class="'+cls+'">'+esc(text)+'</b>'+(sub?'<em>'+esc(sub)+'</em>':'')+'</span>';}function renderReview(){
  count.textContent='成效依原始推薦價格逐檔對照同期大盤；成熟樣本才顯示報酬';
  restoreReviewCache();
  note.textContent=state.review&&state.review.computed_at?'統計更新 '+String(state.review.computed_at).slice(0,19).replace('T',' ')+(state.review.statistics_building?' · 更新中':state.review.statistics_deferred?' · 更新暫緩':''):'正在建立成效統計';
  if(state.review&&(state.review.statistics_building||state.review.statistics_deferred))scheduleReviewRead();
  if(!state.review){
    rowsEl.innerHTML='<div class="wb-review-loading"><b>正在讀取已保存推薦紀錄</b><span>成熟樣本會逐檔列出個股報酬、同期大盤與超額報酬；近期未成熟推薦不推估。</span></div><div class="wb-skeleton"></div>';
    requestReview(); return;
  }
  function tone(v){return v==null?'wb-flat':Number(v)>0?'wb-up':Number(v)<0?'wb-down':'wb-flat';}
  function sampleRow(s){
    var rank=s.rank==null?'—':'第 '+esc(s.rank)+' 名';
    return '<div class="wb-review-sample"><div><b>'+esc(s.name)+' '+esc(s.code)+'</b><small>'+esc(s.date)+'・'+rank+'</small></div><span><small>個股</small><b class="'+tone(s.stock_pct)+'">'+esc(reviewPct(s.stock_pct))+'</b></span><span><small>同期大盤</small><b class="'+tone(s.market_pct)+'">'+esc(s.market_pct==null?'未提供':reviewPct(s.market_pct))+'</b></span><span><small>超額</small><b class="'+tone(s.excess_pct)+'">'+esc(s.excess_pct==null?'未提供':reviewPct(s.excess_pct))+'</b></span></div>';
  }
  function extreme(label,s){
    return '<div class="wb-review-extreme '+(label==='最佳報酬'?'best':'worst')+'"><small>'+label+'</small><b>'+esc(s.name)+' '+esc(s.code)+'</b><strong class="'+tone(s.stock_pct)+'">'+esc(reviewPct(s.stock_pct))+'</strong></div>';
  }
  var modes=(state.review.modes||[]).filter(function(m){return m.label!=='轉折';});
  var factorNode=rowsEl.querySelector('#wbFactors'),scoreNodes=Array.from(rowsEl.querySelectorAll('[data-score-mode]'));
  rowsEl.innerHTML='<div class="wb-review-grid">'+modes.map(function(m){
    var mature=[];
    (m.horizons||[]).forEach(function(h){(h.sample_rows||[]).forEach(function(s){if(s&&s.stock_pct!=null)mature.push(s);});});
    var bestWorst='';
    if(mature.length){
      var best=mature.slice().sort(function(a,b){return Number(b.stock_pct)-Number(a.stock_pct);})[0];
      var worst=mature.slice().sort(function(a,b){return Number(a.stock_pct)-Number(b.stock_pct);})[0];
      bestWorst='<div class="wb-review-extremes"><b>成熟樣本最佳／最差報酬</b><div>'+extreme('最佳報酬',best)+extreme('最差報酬',worst)+'</div></div>';
    }
    var rows=(m.horizons||[]).map(function(h){
      var sampleMeta=esc(h.samples)+' 筆・勝率 '+esc(reviewRate(h.win_rate));
      // 標示有多少筆用了還原權值。除權息當天股價機械性下跌，用未還原價
      // 會把配息記成虧損；Yahoo 沒提供 adjclose 時會退回未還原價，
      // 這個數字讓人看得出這批統計到底有沒有被除權息汙染。
      if(h.adjusted_n!=null&&h.samples){
        sampleMeta+=h.adjusted_n>0
          ?'・'+esc(h.adjusted_n)+'/'+esc(h.samples)+' 筆已還原權值'
          :'・未取得還原權值（除權息可能低估報酬）';
      }
      var allSamples=h.sample_rows||[], visible=allSamples.slice(0,5).map(sampleRow).join(''), more=allSamples.slice(5).map(sampleRow).join('');
      var samples=allSamples.length?'<div class="wb-review-samples"><b>逐檔對照 <small>先顯示 5 檔</small></b>'+visible+(more?'<details class="wb-review-more"><summary>其餘 '+(allSamples.length-5)+' 檔</summary>'+more+'</details>':'')+'</div>':'';
      return '<section class="wb-review-horizon"><header><b>'+esc(h.period)+'</b><small>'+sampleMeta+'</small></header><div class="wb-review-metrics">'+reviewMetric('個股平均報酬',h.average_pct,'stock','中位 '+reviewPct(h.median_pct))+reviewMetric('同期大盤報酬',h.market_pct,'market',h.market_pct==null?'同期大盤資料未提供':'')+reviewMetric('超額報酬',h.excess_pct,'excess',h.excess_pct==null?'無同期大盤基準':'')+'</div>'+samples+'</section>';
    }).join('');
    var recent=(m.recent||[]).filter(function(p){return p.elapsed_days==null||p.elapsed_days<5;}).map(function(p){return '<li><b>'+esc(p.name)+' '+esc(p.code)+'</b><span>'+esc(p.date)+'・第 '+esc(p.rank==null?'—':p.rank)+' 名・'+(p.elapsed_days==null?'天期未確認':esc(p.elapsed_days)+' 日')+'</span></li>';}).join('');
    var result=rows||(state.review.statistics_deferred?'<p>完整統計稍後更新；既有推薦保留在下方，晚點重新開啟即可。</p>':state.review.statistics_building?'<p>成熟樣本統計已排隊或正在更新；完成後會依原始公式逐檔列出個股、同期大盤與超額報酬。</p>':'<p>目前尚無走完期間的樣本；近期推薦仍會保留在下方。</p>');
    return '<section class="wb-review-card"><h3>'+esc(m.label)+'</h3><p>'+esc(m.note||'尚無資料')+'</p>'+bestWorst+result+(recent?'<div class="wb-review-recent"><b>未滿 5 日推薦</b><ul>'+recent+'</ul></div>':'')+'</section>';
  }).join('')+'</div>'
    // 因子分析放在成效卡片之後，收合、展開才載入。
    // 它要抓所有推薦過標的的報價，比成效頁本身更重，
    // 不該讓每個開成效頁的人都先等它算完。
    +[['blackhorse','黑馬'],['radar','雷達']].map(function(x){return '<details class="wb-score-validation" style="margin:10px 14px" data-score-mode="'+x[0]+'"><summary><span><b>'+x[1]+'分數準不準？</b><small>分數高低對照推薦後的漲跌</small></span><em>展開</em></summary><div class="wb-score-validation-body"></div></details>';}).join('')
    +'<details class="wb-factors" id="wbFactors">'
    +'<summary>因子分析　<small>分組成效</small></summary>'
    +'<div id="wbFactorsBox" class="wb-empty">展開查看已保存的因子分析。</div>'
    +'</details>';
  if(factorNode){var slot=rowsEl.querySelector('#wbFactors');if(slot)slot.replaceWith(factorNode);}
  scoreNodes.forEach(function(node){var slot=rowsEl.querySelector('[data-score-mode="'+node.dataset.scoreMode+'"]');if(slot)slot.replaceWith(node);});
  rowsEl.querySelectorAll('[data-score-mode]').forEach(function(box){bindScoreValidation(box.dataset.scoreMode,null,box);});
  bindFactors();
  var currentFactors=rowsEl.querySelector('#wbFactors');
  if(currentFactors&&currentFactors.open&&state.review.computed_at&&currentFactors.dataset.updated!==state.review.computed_at){currentFactors.dataset.loaded='';currentFactors.dispatchEvent(new Event('stockbot:factorrefresh'));}
}
function bindFactors(){
  var d=document.getElementById('wbFactors'),box=document.getElementById('wbFactorsBox');
  if(!d||!box||d.dataset.bound)return;d.dataset.bound='1';
  function active(){return !document.hidden&&root.isConnected&&!state.reviewDisposed&&d.isConnected&&state.source==='成效';}
  function schedule(){
    if(!active()||!d.open||document.hidden||state.factorTimer)return;
    if(Number(d.dataset.reads||0)>=120){return;}
    state.factorTimer=window.setTimeout(function(){state.factorTimer=null;if(active()&&d.open)read();},15000);
  }
  function read(){
    if(!active()||d.dataset.loading==='1'||d.dataset.loaded==='1')return;
    d.dataset.loading='1';d.dataset.reads=String(Number(d.dataset.reads||0)+1);
    if(d.dataset.hasData!=='1'&&Number(d.dataset.reads)===1)box.textContent='正在讀取已保存分析…';
    var controller=window.AbortController?new AbortController():null;state.factorController=controller;
    var timeout=window.setTimeout(function(){if(controller)controller.abort();},15000);
    fetch(api('/web/api/pick-factors'),{credentials:'same-origin',cache:'no-store',signal:controller?controller.signal:undefined}).then(function(r){
      if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
      var status=r.headers.get('X-Factors-Status')||'fresh',available=r.headers.get('X-Factors-Available');var updated=r.headers.get('X-Factors-Updated-At')||'';
      return r.text().then(function(html){return {html:html,status:status,available:available,updated:updated};});
    }).then(function(result){
      if(!active())return;
      if(result.available!=='0'||d.dataset.hasData!=='1'){box.innerHTML=result.html;d.dataset.hasData=result.available==='1'||result.status==='fresh'?'1':'';}d.dataset.updated=result.updated;
      d.dataset.loaded=result.status==='fresh'?'1':'';
      if(!d.dataset.loaded)schedule();
      if(d.dataset.loaded&&result.updated&&state.review&&state.review.computed_at!==result.updated)requestReview(true);
    }).catch(function(e){
      if(!active())return;d.dataset.loaded='';
      var old=box.querySelector('.wb-factor-retry');if(old)old.remove();
      if(d.dataset.hasData!=='1')box.textContent='因子分析暫時無法讀取，稍後自動重試。';
      var retry=document.createElement('button');retry.type='button';retry.className='wb-factor-retry';retry.textContent='重新讀取因子分析';
      retry.onclick=function(){d.dataset.reads='0';read();};box.appendChild(retry);schedule();
    }).finally(function(){
      window.clearTimeout(timeout);d.dataset.loading='';if(state.factorController===controller)state.factorController=null;
    });
  }
  d.addEventListener('stockbot:factorrefresh',read);
  d.addEventListener('toggle',function(){
    if(!d.open){if(state.factorTimer)clearTimeout(state.factorTimer);state.factorTimer=null;return;}
    read();
  });
}
  function render(){syncSort();radarBanner.hidden=true;arrivalObserver?.disconnect();renderTabs();var tools=document.querySelector('.wb-tools'),fp=document.getElementById('wb-filter-panel'),ms=document.getElementById('wb-mobile-sort'),meta=document.querySelector('.wb-meta');if(ms)ms.hidden=false;[tools,meta].forEach(function(el){if(!el)return;if(state.source==='波段')el.style.setProperty('display','none','important');else el.style.removeProperty('display');});var wbxOwn=state.source==='轉折'||state.source==='籌碼'||state.source==='波段';root.classList.toggle('wbx-own',wbxOwn);root.classList.toggle('wbx-review',state.source==='成效');if(ms&&wbxOwn)ms.hidden=true;if(fp)fp.hidden=wbxOwn||!state.filterOpen;var filterButton=document.getElementById('wb-filter');if(filterButton)filterButton.hidden=wbxOwn;if(filterButton)filterButton.setAttribute('aria-expanded',String(!!state.filterOpen));document.querySelector('.wb-head').hidden=['波段','成效','轉折','籌碼','ETF','我的排行'].indexOf(state.source)>=0;if(state.source==='波段'){renderSwing();return;}if(state.source==='成效'){renderReview();return;}if(state.source!=='黑馬'&&state.source!=='雷達'&&state.source!=='成效'&&state.source!=='我的排行'&&!state.loadedSources[state.source]){rowsEl.innerHTML='<div class="wb-empty">正在準備 '+esc(state.source)+'…</div>';return;}var list=filtered();if(state.source==='轉折'){renderTurningGrouped();return;}if(state.source==='籌碼'){renderChipsGrouped(list);return;}if(state.source==='ETF'){renderEtfGrouped(list);return;}document.querySelectorAll('.wb-head button').forEach(function(b){b.classList.toggle('on',b.dataset.sort===state.sort)});if(state.source==='我的排行'){var rank=state.personal&&state.personal.rank_summary||{};var rankHtml=['short','long'].map(function(k){var r=rank[k]||{},delta=r.delta==null?'尚無前次比較':(r.delta>0?'↑ '+r.delta:'↓ '+Math.abs(r.delta))+' 名';return '<div class="wb-rank-card"><small>'+esc(r.label||k)+'</small><b>'+(r.rank==null?'尚無名次':'第 '+esc(r.rank)+' 名')+'</b><span class="'+(r.direction==='up'?'wb-up':r.direction==='down'?'wb-down':'wb-flat')+'">'+esc(delta)+'</span><em>'+esc(r.snapshot_date||'尚無已保存排名')+'</em></div>';}).join('');count.textContent='只顯示你的已保存排行榜名次';rowsEl.innerHTML='<div class="wb-rank-grid">'+(rankHtml||'<div class="wb-rank-card">目前尚無已保存排名。</div>')+'</div>';return;}var sourceTotal=(state.source==='黑馬'||state.source==='雷達')?state.rows.filter(function(r){return r.source===state.source;}).length:list.length;var sourceMeta=state.sources[state.source]||{};if(state.source==='雷達'||state.source==='黑馬'){var stamp=sourceMeta.computed_at?new Date(String(sourceMeta.computed_at).replace(' ','T')).toLocaleString('zh-TW',{timeZone:'Asia/Taipei',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'未標時間';note.textContent='更新 '+stamp+(sourceMeta.stale?(sourceMeta.building?' · 更新中':' · 更新暫緩'):'');}if((state.source==='黑馬'||state.source==='雷達')&&sourceMeta.building&&!sourceTotal){count.textContent='資料更新中';rowsEl.innerHTML='<div class="wb-empty"><b>'+esc(state.source)+'資料正在重新整理</b><small>'+esc(sourceMeta.note||'目前沒有可用資料，系統正在背景掃描；完成後會自動載入。')+'</small></div>';return;}count.innerHTML='符合條件 <b>'+list.length+'</b> 檔';if(state.source==='黑馬'||state.source==='雷達'){if(!list.length){var emptyMessage=sourceTotal?'目前的搜尋或篩選條件沒有符合資料。':(sourceMeta.no_candidates?'完整掃描已完成，但目前沒有符合雷達條件的標的。':'目前沒有可用的'+state.source+'結果。');var emptyNote=sourceTotal?'請清除搜尋文字或放寬篩選條件。':(sourceMeta.note||('資料日期：'+(sourceMeta.date||'未標日期')+'；可稍後重新整理。'));rowsEl.innerHTML='<div class="wb-empty"><b>'+esc(emptyMessage)+'</b><small>'+esc(emptyNote)+'</small></div>'+(state.source==='雷達'?'<div class="wbx-panel">'+wbxRules(WBX_RADAR_RULES)+'</div>':'');renderRadarArrivals();return;}rowsEl.innerHTML=wbxRichList(list);wbxSparkLoad();renderRadarArrivals();return;}rowsEl.innerHTML=list.length?list.map(renderRichRow).join(''):'<div class="wb-skeleton" style="animation:none;background:#fff;color:#746d61;padding:18px">目前沒有符合條件的已保存資料。</div>';}   var detailMotionCleanups=[];
  function clearDetailMotion(){
    detailMotionCleanups.splice(0).forEach(function(stop){stop();});
  }
  function animateDetailScoreChange(host,drawer){
    var summary=host.querySelector('.wb-d-change-summary');
    if(!summary?.animate||matchMedia('(prefers-reduced-motion: reduce)').matches||document.hidden)return;
    var targets=Array.from(host.querySelectorAll('.wb-d-change-summary > span:is(.wb-up,.wb-down), .wb-d-change-row > em:is(.up,.down)'));
    if(!targets.length)return;
    var watcher, animations=[];
    function play(target){
      if(!target.isConnected||!drawer.classList.contains('open')||document.hidden)return;
      var tint=target.matches('.up,.wb-up')?'rgba(193,46,48,.22)':'rgba(20,123,94,.22)';
      animations.push(target.animate([
        {backgroundColor:'transparent',boxShadow:'0 0 0 0 transparent'},
        {backgroundColor:tint,boxShadow:'0 0 0 4px '+tint,offset:.35},
        {backgroundColor:'transparent',boxShadow:'0 0 0 0 transparent'}
      ],{duration:420,easing:'cubic-bezier(.22,.8,.26,1)'}));
    }
    detailMotionCleanups.push(function(){
      watcher?.disconnect();
      animations.forEach(function(animation){animation.cancel();});
    });
    if('IntersectionObserver' in window){
      watcher=new IntersectionObserver(function(entries){
        entries.forEach(function(entry){
          if(!entry.isIntersecting||entry.intersectionRatio<.6)return;
          watcher.unobserve(entry.target);
          play(entry.target);
        });
      },{root:drawer,rootMargin:'-52px 0px -8px',threshold:.6});
      targets.forEach(function(target){watcher.observe(target);});
    }else{
      targets.forEach(play);
    }
  }
  function animateDetailFactors(host,drawer){
    var chart=host.querySelector('.wb-d-factor-section');
    if(!chart||matchMedia('(prefers-reduced-motion: reduce)').matches||document.hidden)return;
    var fills=Array.from(chart.querySelectorAll('.wb-d-factor-track > i'))
      .filter(function(fill){return fill.animate&&parseFloat(fill.style.width)>0;});
    if(!fills.length)return;
    var watcher, animations=[];
    function play(){
      watcher?.disconnect();
      chart.classList.remove('wb-factors-awaiting');
      if(!chart.isConnected||!drawer.classList.contains('open')||document.hidden)return;
      fills.forEach(function(fill,index){
        animations.push(fill.animate([
          {transform:'scaleX(0)',transformOrigin:'left center'},
          {transform:'scaleX(1)',transformOrigin:'left center'}
        ],{duration:420,delay:index*35,easing:'cubic-bezier(.22,.8,.26,1)',fill:'backwards'}));
      });
    }
    detailMotionCleanups.push(function(){
      watcher?.disconnect();
      chart.classList.remove('wb-factors-awaiting');
      animations.forEach(function(animation){animation.cancel();});
    });
    if('IntersectionObserver' in window){
      watcher=new IntersectionObserver(function(entries){
        if(entries.some(function(entry){return entry.isIntersecting&&entry.intersectionRatio>=.5;}))play();
      },{root:drawer,rootMargin:'-52px 0px -8px',threshold:.5});
      // The first track is the reading anchor and works even if the full section is taller than the drawer.
      chart.classList.add('wb-factors-awaiting');
      watcher.observe(chart.querySelector('.wb-d-factor-track'));
    }else{
      play();
    }
  }
  document.addEventListener('stockbot:pageleaving',clearDetailMotion,{once:true});
  /* asRows：四種選股內頁用收合列，只要各段內容；其他（ETF、持股）仍是分頁。 */
  function detailAnalysis(row,d,validationHtml,asRows){
    var source=row.source, isEtf=source==='ETF', isChips=source==='籌碼';
    function filled(v){return v!=null&&v!==''&&v!=='—'&&v!=='未標日期';}
    function value(key){return filled(d[key])?d[key]:row[key];}
    function numeric(v){
      return filled(v)&&['number','string'].includes(typeof v)&&String(v).trim()&&Number.isFinite(Number(v))?Number(v):null;
    }
    function format(v,unit,digits,signed){
      var n=numeric(v);
      if(n===null)return filled(v)?String(v):null;
      var text=n.toLocaleString('zh-TW',{maximumFractionDigits:digits??2});
      return (signed&&n>0?'+':'')+text+(unit||'');
    }
    function tone(v){var n=numeric(v);return n>0?'up':n<0?'down':'flat';}
    function heading(title,aside){
      return '<div class="wb-analysis-heading"><h5>'+esc(title)+'</h5>'+(aside?'<small>'+esc(aside)+'</small>':'')+'</div>';
    }
    function empty(text){return '<p class="wb-analysis-empty">'+esc(text)+'</p>';}
    function metrics(rows){
      var items=rows.filter(function(row){return filled(row[1]);});
      return items.length?'<dl class="wb-analysis-metrics">'+items.map(function(row){
        return '<div><dt>'+esc(row[0])+'</dt><dd class="'+(row[2]||'')+'" data-tone="'+(row[2]||'flat')+'">'+esc(String(row[1]))+'</dd></div>';
      }).join('')+'</dl>':'';
    }
    function section(title,body,aside){
      return body?'<section class="wb-analysis-block">'+heading(title,aside)+body+'</section>':'';
    }
    function diverging(rows,unit,digits){
      var items=rows.filter(function(row){return numeric(row[1])!==null;});
      if(!items.length)return '';
      var max=Math.max(1,...items.map(function(row){return Math.abs(numeric(row[1]));}));
      return '<dl class="wb-analysis-diverging">'+items.map(function(row){
        var n=numeric(row[1]), width=50*Math.abs(n)/max;
        return '<div data-tone="'+tone(n)+'"><dt>'+esc(row[0])+'</dt><dd class="'+tone(n)+'">'+esc(format(n,unit,digits,true))+'</dd>'+
          '<span class="wb-analysis-axis" aria-hidden="true"><i data-sign="'+(n<0?'negative':'positive')+'" style="--bar-width:'+width.toFixed(2)+'%"></i></span></div>';
      }).join('')+'</dl>';
    }
    function metric(label,key,unit,digits,signed){
      var raw=value(key);
      return [label,format(raw,unit,digits,signed),signed?tone(raw):'flat'];
    }

    var fundamentals;
    if(isEtf){
      fundamentals=section('區間表現',metrics([
        metric('區間報酬','return_pct','%',2,true),metric('大盤報酬','market_return_pct','%',2,true),
        metric('相對大盤','excess_pct',' 百分點',2,true),metric('最大回撤','max_drawdown_pct','%',2,true),
        metric('波動率','volatility_pct','%'),metric('樣本數','observations','',0)
      ]),d.period_label)+section('配息與規模',metrics([
        metric('年化配息率','annualized_yield_pct','%'),metric('實際觀察配息率','observed_yield_pct','%'),
        metric('配息觀察天數','yield_coverage_days',' 天',0),metric('資產規模','asset_size_billion',' 億'),
        metric('配息狀態','distribution_status'),metric('配息穩定度','distribution_stability_status')
      ]));
    }else if(source==='持股'){
      fundamentals=section('持股與評分',metrics([
        metric('持有股數','position_shares',' 股',0),metric('平均成本','average_cost'),metric('自選股綜合分數','score',' 分'),
        metric('營收評分','revenue',' 分'),metric('估值評分','valuation',' 分'),
        metric('位階評分','position',' 分'),metric('籌碼評分','chip',' 分')
      ]),filled(d.source_date)?String(d.source_date):'');
    }else{
      fundamentals=section('營收年增',diverging([
        ['最新單月',value('revenue_yoy')],['今年累計',value('cum_yoy')]
      ],'%',2),filled(d.revenue_period)?String(d.revenue_period):'')+section('估值',metrics([
        metric('本益比','pe',' 倍'),metric('股價淨值比','pb',' 倍'),
        metric('本益成長比','peg'),metric('殖利率','yield','%')
      ]));
    }
    fundamentals=fundamentals||empty(isEtf?'這份資料未保存 ETF 表現資料。':'這份資料未保存營收或估值。');

    var chart=/^\d{4,6}$/.test(String(row.code||''))&&!isEtf
      ? '<div class="wb-analysis-institutional-chart" data-analysis-institutional></div>' : '';
    var chips=chart+
      section('籌碼明細',metrics([
        metric('法人金額','institutional_amount',isChips?' 億':'',2,true),
        ['方向變化',d.direction_change||d.event_type||d.flow],['法人共識',d.consensus],
        metric('法人買超天數','buy_days',' 天',0),metric('籌碼資料價','snapshot_price')
      ]));
    chips=chips||empty('目前沒有法人買賣資料。');

    var range='', price=numeric(row.price??d.price), floor=numeric(d.support), ceiling=numeric(d.resistance);
    if(price!==null&&floor!==null&&ceiling!==null&&floor<ceiling){
      var position=100*(price-floor)/(ceiling-floor);
      var status=position<0?'低於支撐':position>100?'高於壓力':'位於支撐和壓力之間';
      range='<figure class="wb-analysis-range"><figcaption><span>股價位階</span><strong>'+status+'</strong></figcaption>'+
        '<div class="wb-analysis-range-track" aria-hidden="true"><i style="--range-position:'+Math.max(0,Math.min(100,position)).toFixed(2)+'%"></i></div>'+
        '<div class="wb-analysis-range-labels"><span>支撐 '+esc(format(floor))+'</span><span>壓力 '+esc(format(ceiling))+'</span></div></figure>';
    }
    var change=row.change_pct??d.change_pct;
    var trading=section('股價與成交',range+metrics([
      ['目前價格',format(price)], [isEtf?(d.period_label||'區間漲跌'):'當日漲跌',format(change,'%',2,true),tone(change)],
      ...(range?[]:[metric('支撐','support'),metric('壓力','resistance')]),
      metric('距近期高點','high_distance_pct','%',2,true),
      ...(!filled(value('high_distance_pct'))?[metric('距 60 日高點','pos','%',2,true)]:[]),
      ...(source==='黑馬'||source==='雷達'?[]:[metric('月線','ma20'),metric('季線','ma60')]),
      metric('量能倍率','vol_ratio',' 倍'),
      filled(value('volume_shares'))?metric('成交量','volume_shares',' 股',0):metric('成交量','volume'),
      ...(!isChips?[metric('成交金額','turnover',' 億')]:[])
    ]),filled(row.quote_date)?String(row.quote_date):'')||empty('這份資料未保存量價資料。');

    var reasons=[d.signal,row.signal,d.state_reason,d.score_policy,d.plain_note,d.val_desc,d.mom_desc];
    if(Array.isArray(d.reasons))reasons.push(...d.reasons);
    if(Array.isArray(row.reasons))reasons.push(...row.reasons);
    if(Array.isArray(d.invalid_reasons))reasons.push(...d.invalid_reasons);
    reasons=Array.from(new Set(reasons.filter(function(item){return filled(item)&&typeof item==='string';}))).slice(0,12);
    var reasonList=reasons.length?'<ul class="wb-analysis-reasons">'+reasons.map(function(reason){
      return '<li>'+esc(reason)+'</li>';
    }).join('')+'</ul>':empty('這份資料未保存入選原因。');
    var quality=d.data_quality||{};
    var coverage=numeric(quality.valid)!==null&&numeric(quality.total)>0
      ? quality.valid+' / '+quality.total+' 項' : null;
    var sourceInfo=metrics([
      ['資料日期',d.source_date],['分數組成',d.score_breakdown],['資料完整度',coverage],
      ['缺少資料',Array.isArray(quality.missing)?quality.missing.join('、'):null]
    ]);
    if(asRows)return {fundamentals:fundamentals,chips:chips,trading:trading,reasons:reasons,
      evidence:section('入選依據',reasonList)+(sourceInfo?section('資料與評分口徑',sourceInfo):'')};
    var evidence=section('入選依據',reasonList)+validationHtml+
      (sourceInfo?'<details class="wb-analysis-disclosure"><summary>資料與評分口徑</summary>'+sourceInfo+'</details>':'');

    var tabs=[
      ['fundamental',isEtf?'ETF 表現':source==='持股'?'持股評分':'基本面',fundamentals],
      ['institutional','法人籌碼',chips],
      ['trading','量價',trading],
      ['evidence','入選依據',evidence]
    ];
    if(source==='雷達')tabs=[tabs[2],tabs[1],tabs[0],tabs[3]];
    var initial=isChips?'institutional':source==='轉折'?'evidence':source==='雷達'?'trading':'fundamental';
    return '<div class="wb-analysis"><h4>個股分析</h4><div class="wb-analysis-tabs" role="tablist" aria-label="個股分析">'+
      tabs.map(function(tab){
        var selected=tab[0]===initial;
        return '<button type="button" role="tab" id="wb-analysis-tab-'+tab[0]+'" aria-controls="wb-analysis-'+tab[0]+
          '" aria-selected="'+selected+'" tabindex="'+(selected?'0':'-1')+'">'+tab[1]+'</button>';
      }).join('')+'</div>'+tabs.map(function(tab){
        return '<div role="tabpanel" id="wb-analysis-'+tab[0]+'" aria-labelledby="wb-analysis-tab-'+tab[0]+
          '" tabindex="0"'+(tab[0]===initial?'':' hidden')+'>'+tab[2]+'</div>';
      }).join('')+'</div>';
  }
  function bindDetailAnalysis(host,drawer,row){
    var sheet=host.querySelector('.wb-analysis');
    if(!sheet)return;
    var tabs=Array.from(sheet.querySelectorAll('[role=tab]'));
    var chart=sheet.querySelector('[data-analysis-institutional]');
    function loadInstitutional(selected){
      if(chart&&selected?.id==='wb-analysis-tab-institutional')
        window.StockBotInstitutionalChart.load(chart,row.code,institutionalHistoryUrl(row.code));
    }
    function select(selected){
      tabs.forEach(function(tab){
        var active=tab===selected;
        tab.setAttribute('aria-selected',String(active));
        tab.tabIndex=active?0:-1;
        sheet.querySelector('#'+tab.getAttribute('aria-controls')).hidden=!active;
      });
      loadInstitutional(selected);
    }
    tabs.forEach(function(tab,index){
      tab.addEventListener('click',function(){select(tab);});
      tab.addEventListener('keydown',function(event){
        var next={'ArrowLeft':(index+tabs.length-1)%tabs.length,'ArrowRight':(index+1)%tabs.length,Home:0,End:tabs.length-1}[event.key];
        if(next==null)return;
        event.preventDefault();
        select(tabs[next]);
        tabs[next].focus({preventScroll:true});
      });
    });
    loadInstitutional(tabs.find(function(tab){return tab.getAttribute('aria-selected')==='true';}));
    if(!('IntersectionObserver' in window)||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    var animations=[];
    var watcher=new IntersectionObserver(function(entries){
      entries.forEach(function(entry){
        var bar=entry.target.querySelector('i');
        if(!entry.isIntersecting||entry.intersectionRatio<.65||!bar?.animate||document.hidden)return;
        watcher.unobserve(entry.target);
        animations.push(bar.animate([{transform:'scaleX(.12)'},{transform:'scaleX(1)'}],
          {duration:420,easing:'cubic-bezier(.22,.8,.26,1)'}));
      });
    },{root:drawer,rootMargin:'-35px 0px -8px',threshold:.65});
    sheet.querySelectorAll('.wb-analysis-axis').forEach(function(bar){watcher.observe(bar);});
    detailMotionCleanups.push(function(){
      watcher.disconnect();
      animations.forEach(function(animation){animation.cancel();});
    });
  }
  /* 內頁共用：版頭放股價、結論和分數，下面每個問題一列，收著只看結論，點開才看細節。
     列的長相和個股概況同一種（stock_page.py 的 _row）。 */
  function wbkHead(row,d){
    var ch=row.change_pct==null?null:Number(row.change_pct),day=String(row.quote_date||d.source_date||'').match(/(\d{1,2})-(\d{1,2})$/);
    var flow=row.source==='轉折'||row.source==='籌碼';  /* 這兩頁列表沒有真的產業別，等伺服器給 */
    var sub=[flow?'':row.industry,row.source==='雷達'&&row.radar_rank?'雷達第 '+row.radar_rank+' 名':'',day?'資料\u00a0'+Number(day[1])+'/'+Number(day[2]):''].filter(Boolean).map(function(x){return '<span style="white-space:nowrap">'+esc(x)+'</span>';}).join(' · ');
    return '<section class="wbk-card wbk-main"><div class="wbk-head"><div><h3>'+esc(row.name||row.code)+'<small>'+esc(row.code)+'</small></h3><p data-wbf="sub">'+sub+'</p></div>'
      +'<div class="wbk-price" data-wbf="price" data-lim="'+(window.sbLimit?window.sbLimit(row.price,ch,row.code):'')+'"><b>'+(row.price==null?'—':money(row.price))+'</b><span class="'+(ch>0?'up':ch<0?'down':'')+'">'+(ch==null||!isFinite(ch)?'—':(ch>0?'▲':ch<0?'▼':'')+Math.abs(ch).toFixed(2)+'%')+'</span></div></div>'
      +(flow||row.source==='黑馬'?'<div data-wbv="top"></div>':'<div class="wbk-verdict" data-wbk="verdict"></div>')+'</section>';
  }
  function spRow(key,title,line,word,tone,body,attr){
    return '<details class="sp-q" data-q="'+key+'"'+(attr||'')+'><summary><span class="sp-t"><b>'+title+'</b><small>'+esc(line||'')+'</small></span><i></i><em class="wbv-'+(tone||'soft')+'">'+esc(word||'')+'</em></summary><div class="sp-body wbv-card">'+body+'</div></details>';
  }
  /* 四種內頁各有幾列、怎麼排。伺服器給的列先放標題佔位，資料到了再換上去；
     data-wbk-row 的列由 workbench-kline.js 補上一句話、小圖和結論。 */
  function wbkRows(row,d){
    var radar=row.source==='雷達',value=row.source==='黑馬',live=' data-wbk-row',parts=radar||value?detailAnalysis(row,d,'',true):null;
    var waiting={'黑馬':[['value','現在貴不貴？'],['revenue','營收有沒有成長？'],['profit','有沒有賺錢？']],'轉折':[['confirm','轉折確認了嗎？'],['who','誰在轉？'],['next','接下來看哪裡？']],
      '籌碼':[['chips','誰在買、誰在賣？'],['much','買得多不多？'],['price','法人買在多少？'],['crowd','散戶和大戶呢？']]}[row.source]||[];
    function analysis(html){return '<div class="wb-analysis">'+html+'</div>';}
    var out='<div data-wbv="cards">'+waiting.map(function(x){return spRow(x[0],x[1],'讀取中…','','','<p class="wbv-line">資料還在路上，等一下就會出現。</p>');}).join('')+'</div>';
    if(row.caution)out=spRow('caution','有沒有踩到雷？',row.caution.text,row.caution.word,'warn',row.caution.body).replace('<i></i>',row.caution.picture)+out;
    out+=spRow('trend','股價/技術面','讀取中…','','',(radar?'':'<div class="wbk-verdict" data-wbk="verdict"></div>')+'<div data-wbk="chart"></div>',live);
    if(radar)out+=spRow('chase','現在追，位置好嗎？','讀取中…','','','<div data-wbk="meter"></div>',live)
      +spRow('checks','轉強條件到齊了嗎？','讀取中…','','','<div data-wbk="checks"></div>',live);
    if(parts){
      out+=spRow('chips','法人在買還是賣？','讀取中…','','',analysis(parts.chips),live)+spRow('volume','成交量有沒有放大？','讀取中…','','',analysis(parts.trading),live);
      if(radar){
        var yoy=d.revenue_yoy==null||d.revenue_yoy===''?NaN:Number(d.revenue_yoy),pe=Number(d.pe),bits=[];
        if(isFinite(yoy))bits.push('單月年增 '+(yoy>0?'+':'')+yoy.toFixed(0)+'%');
        if(pe>0)bits.push('本益比 '+pe.toFixed(1));
        out+=spRow('fund','營收和估值怎麼樣？',bits.join('、')||'這份資料沒有營收或估值',!isFinite(yoy)?'—':yoy>=5?'成長':yoy<=-5?'衰退':'持平',yoy>=5?'up':yoy<=-5?'down':'soft',analysis(parts.fundamentals));
      }
      out+=spRow('why','為什麼選進來？',parts.reasons[0]||'這份資料沒有保存原因',parts.reasons.length?parts.reasons.length+' 個原因':'—','soft',analysis(parts.evidence));
    }
    out+=spRow('cost','大家的成本在哪？','估算現在的股東買在哪','看分布','soft','<div class="wb-chip-dist"><div class="wb-chip-dist-body"></div></div>');
    return '<section class="wbk-card sp-qa">'+out+'</section>';
  }
  /* 收合列點開才需要的內容：法人每日圖、套牢籌碼分布。 */
  function bindRows(host,row){
    var chart=host.querySelector('[data-analysis-institutional]'),cost=host.querySelector('.sp-q[data-q="cost"]');
    if(chart)chart.closest('.sp-q').addEventListener('toggle',function(event){
      if(!event.target.open||chart.dataset.ready)return;
      chart.dataset.ready='1';window.StockBotInstitutionalChart.load(chart,row.code,institutionalHistoryUrl(row.code));
    });
    if(cost)bindChipDist(cost,row);
  }
  function wbvMount(root,path,what,done){
    var top=root.querySelector('[data-wbv="top"]'),cards=root.querySelector('[data-wbv="cards"]'),dead=false;
    function fail(){
      top.innerHTML='<div class="wbv-wait off">'+what+'暫時讀不到<button type="button">再試一次</button></div>';
      top.querySelector('button').addEventListener('click',load);
      wait('暫時讀不到');
    }
    function wait(text){cards.querySelectorAll('.sp-t small').forEach(function(line){line.textContent=text;});}
    function load(){
      wait('讀取中…');
      top.innerHTML='<div class="wbv-wait" role="status">正在整理'+what+'…</div>';
      fetch(api(path),{credentials:'same-origin',headers:{Accept:'application/json'}})
        .then(function(r){return r.json();}).then(function(body){
          if(dead)return;
          if(!body||!body.ok)return fail();
          var opened=Array.from(cards.querySelectorAll('.sp-q[open]'),function(q){return q.dataset.q;});
          top.innerHTML=body.top;cards.innerHTML=body.cards;
          cards.querySelectorAll('.sp-q').forEach(function(q){q.open=opened.indexOf(q.dataset.q)>=0;});
          if(done)done(body);
        }).catch(function(){if(!dead)fail();});
    }
    load();
    return function(){dead=true;};
  }
  /* 產業別、籌碼的漲跌幅列表沒有，讀到後補在標題列。 */
  function wbfHead(root,body){
    var sub=root.querySelector('[data-wbf="sub"]'),box=root.querySelector('[data-wbf="price"]'),ch=body.change,day=String(body.price_day||'').split('-');
    if(body.price!=null){
      box.dataset.lim=window.sbLimit?window.sbLimit(body.price,ch,body.code):'';
      box.innerHTML='<b>'+money(body.price)+'</b><span class="'+(ch>0?'up':ch<0?'down':'')+'">'+(ch==null?'—':(ch>0?'▲':ch<0?'▼':'')+Math.abs(ch).toFixed(2)+'%')+'</span>';
      if(day.length===3)sub.textContent='資料\u00a0'+Number(day[1])+'/'+Number(day[2]);
    }
    if(body.industry)sub.textContent=[body.industry,sub.textContent].filter(Boolean).join(' · ');
  }
  /* App 換頁只換內容、不重載程式：部署新版後，手機裡留著的還是舊的 K 線程式。
     版本對不上就在這裡補載新版。WBK_V 要和 workbench-kline.js 的 VERSION 一致。 */
  var WBK_V=18;
  function wbkMount(root,opts){
    var lib=window.StockBotWorkbenchKline,stop=null,dead=false;
    if(lib&&lib.version===WBK_V)return lib.mount(root,opts);
    var chart=root.querySelector('[data-wbk="chart"]'),tag=document.createElement('script');
    chart.innerHTML='<div class="wbk-loading" role="status"><b>K 線正在載入中…</b></div>';
    function start(){
      tag.remove();if(dead)return;
      lib=window.StockBotWorkbenchKline;
      if(lib)stop=lib.mount(root,opts);
      else chart.innerHTML='<div class="wbk-loading" role="status"><b>K 線暫時載入不了</b><small>關掉再點開一次試試</small></div>';
    }
    tag.src='/static/workbench-kline.js?v='+WBK_V;tag.onload=tag.onerror=start;document.head.appendChild(tag);
    return function(){dead=true;if(stop)stop();};
  }
  function showDetail(row){
    clearDetailMotion();
    state.detailOpen=true;
    var host=document.getElementById('wb-detail'), dr=document.getElementById('wb-drawer'), mk=document.getElementById('wb-mask');
    if(!host||!dr)return;
    var y=window.scrollY||window.pageYOffset||0;
    state.returnScroll=y;
    dr.classList.add('open');dr.setAttribute('aria-hidden','false');if(mk)mk.hidden=false;
    /* 每次開啟新的詳細頁，抽屜本身都從最頂端開始；
       底層選股台／頁面位置則由 body fixed + returnScroll 保留。 */
    dr.scrollTop=0;
    host.scrollTop=0;
    if(window.requestAnimationFrame){
      window.requestAnimationFrame(function(){dr.scrollTop=0;host.scrollTop=0;});
    }
    host.innerHTML='<div class="wb-d-container"><div class="wb-d-loading"><div class="wb-d-loading-dot"></div><b>正在整理詳細資料…</b><small>正在讀取已保存資料</small></div></div>';
    try{
      row=row||{};var d=(row.detail&&typeof row.detail==='object')?row.detail:{};
      function txt(v){if(v==null||v==='')return '—';if(typeof v==='object'){try{return JSON.stringify(v)}catch(e){return String(v)}}return String(v)}
      function escv(v){return esc(txt(v))}
      function num(v){return v==null||v===''||isNaN(Number(v))?null:Number(v)}
      function pct(v){var n=num(v);return n==null?'—':(n>0?'+':'')+n.toFixed(1)+'%'}
      function section(title,sub,body,cls){return '<section class="wb-d-section '+(cls||'')+'"><div class="wb-d-section-head"><h4>'+esc(title)+'</h4>'+(sub?'<small>'+esc(sub)+'</small>':'')+'</div>'+body+'</section>'}
      var src=txt(row.source||'選股'),name=txt(row.name||row.code||'標的'),code=txt(row.code||'—');
      var score=num(row.score!=null?row.score:d.score),price=num(row.price!=null?row.price:d.price),ch=num(row.change_pct!=null?row.change_pct:d.change_pct);
      var isRadar=src==='雷達';
      var radarSignal=txt(row.signal||d.signal||row.radar_state||d.radar_state||row.breakout||d.breakout||'型態資料不足');
      var titleScore=isRadar?radarSignal:(score==null?'尚無保存分數':score.toFixed(0)+' 分');
      var scoreChange=d.score_change||null,oldScore=scoreChange?num(scoreChange.old_score):null,newScore=scoreChange?num(scoreChange.new_score):score;
      var delta=oldScore!=null&&newScore!=null?newScore-oldScore:null;
      var scoreBadge=scoreChange&&delta!=null?'<span class="wb-d-hero-delta '+(delta>0?'up':delta<0?'down':'flat')+'">'+(delta>0?'+':'')+delta.toFixed(0)+' 分</span>':'';

      /* 1. Hero */
      var hero='<div class="wb-d-hero wb-d-hero-premium"><div class="wb-d-hero-top"><div><span class="wb-d-label">'+esc(src)+'</span><h3>'+esc(name)+' <small>'+esc(code)+'</small></h3><p>'+esc(txt(row.industry||d.industry||''))+'</p><div class="wb-d-hero-meta"><span>資料日期 '+esc(txt(d.source_date||'未標日期'))+'</span>'+(row.radar_rank?' <span>雷達 #'+escv(row.radar_rank)+'</span>':'')+'</div></div><div class="wb-d-score"><span>'+(isRadar?'型態訊號':'綜合分數')+'</span><b>'+esc(titleScore)+'</b>'+(isRadar?'<small class="wb-d-score-note">雷達依型態與位階判讀，不套用黑馬綜合分數。</small>':scoreBadge)+'</div></div><div class="wb-d-price"><b>'+esc(price==null?'—':price)+'</b><span class="'+(ch!=null&&ch>0?'wb-up':ch!=null&&ch<0?'wb-down':'wb-flat')+'">'+esc(pct(ch))+'</span></div></div>';

      /* 2. Today's score change */
      var changeHtml='';
      if(src==='黑馬'){
        if(scoreChange){
          var of=scoreChange.old_factors||{},nf=scoreChange.new_factors||{},items=[];
          [['營收','rev',20],['估值','val',25],['產業動能','mom',30],['連續性','streak_score',5],['籌碼／技術','chip',20]].forEach(function(x){var ov=num(of[x[1]]),nv=num(nf[x[1]]);if(ov==null&&nv==null)return;var dd=(ov!=null&&nv!=null)?nv-ov:null;items.push('<div class="wb-d-change-row"><span>'+esc(x[0])+'</span><b>'+esc(ov==null?'—':ov.toFixed(0))+'</b><i>→</i><b>'+esc(nv==null?'—':nv.toFixed(0))+'</b><em class="'+(dd>0?'up':dd<0?'down':'flat')+'">'+(dd==null?'—':(dd>0?'+':'')+dd.toFixed(0))+'</em></div>')});
          changeHtml=section('今日分數變化','上次資料 → 最新資料','<div class="wb-d-change-summary"><b>'+esc(oldScore==null?'—':oldScore.toFixed(0))+' → '+esc(newScore==null?'—':newScore.toFixed(0))+' 分</b><span class="'+(delta>0?'wb-up':delta<0?'wb-down':'wb-flat')+'">'+esc(delta==null?'—':(delta>0?'+':'')+delta.toFixed(0)+' 分')+'</span></div>'+(items.length?'<div class="wb-d-change-list">'+items.join('')+'</div>':'<p class="wb-d-note">總分有變化，但五項分項沒有可辨識差異。</p>')+'<small class="wb-d-change-time">紀錄時間：'+escv(scoreChange.changed_at||'今日')+'</small>','wb-d-score-change');
        }else{
          changeHtml=section('今日分數變化','目前沒有第二次可比較資料','<div class="wb-d-empty-mini">今天目前沒有偵測到這檔黑馬的分數變化。第一次資料不會被當成變化。</div>','wb-d-score-change wb-d-score-change-none');
        }
      }

      /* 3. Factor chart */
      var factors=[],factorBars='';
      [['營收','score_rev','rev',20],['估值','score_val','val',25],['產業動能','score_mom','mom',30],['連續性','score_streak','streak_score',5],['籌碼／技術','score_chip','chip',20]].forEach(function(x){var v=num(d[x[1]]!=null?d[x[1]]:row[x[2]]);if(v==null)return;factors.push({name:x[0],v:v,max:x[3]});var w=Math.max(0,Math.min(100,v/x[3]*100));factorBars+='<div class="wb-d-factor"><div><span>'+esc(x[0])+'</span><b>'+v.toFixed(0)+' / '+x[3]+'</b></div><div class="wb-d-factor-track"><i style="width:'+w.toFixed(1)+'%"></i></div></div>';});
      var factorHtml=factors.length?section('五大因子評分','資料分數',factorBars,'wb-d-factor-section'):'';

      var kind={'黑馬':'blackhorse','雷達':'radar','轉折':'turning','籌碼':'chips'}[src],kline=!!kind&&/^\d{4}$/.test(code);
      var flow=kind==='turning'||kind==='chips';
      host.innerHTML='<div class="wb-d-container'+(kline?' wbk':'')+'">'+(kline?wbkHead(row,d)+wbkRows(row,d):hero+changeHtml+factorHtml+detailAnalysis(row,d,''))+'</div>';
      if(kline&&!isRadar){
        var page=host.querySelector('.wbk'),query='code='+encodeURIComponent(code);
        detailMotionCleanups.push(flow?wbvMount(page,'/web/api/workbench/flow?'+query+'&kind='+kind,'法人買賣',function(body){wbfHead(page,body);}):wbvMount(page,'/web/api/workbench/value?'+query,'估值與營收'));
      }
      if(kline)detailMotionCleanups.push(wbkMount(host.querySelector('.wbk'),{
        url:api('/web/api/workbench/kline?code='+encodeURIComponent(code)+'&mode='+kind),
        mode:kind,penalty:isRadar&&d.radar_score?d.radar_score.penalty:0}));
      if(kline)bindRows(host,row);
      else{appendChipSection(row,host.querySelector('#wb-analysis-institutional'));bindDetailAnalysis(host,dr,row);}
      /* 內容完成後再保證詳細頁仍在頂端。 */
      dr.scrollTop=0;
      host.scrollTop=0;
      animateDetailScoreChange(host,dr);
      animateDetailFactors(host,dr);
    }catch(err){
      console.error('showDetail error',err);
      host.innerHTML='<div class="wb-d-container"><div class="wb-d-error"><b>詳細資料整理失敗</b><small>'+esc(err&&err.message?err.message:String(err))+'</small></div></div>';
    }
  }
  function bindScoreValidation(mode,row,box){
    if(!box||box.dataset.bound)return;
    box.dataset.bound='1';
    box.addEventListener('toggle',function(){
      if(!box.open||box.dataset.loaded)return;
      box.dataset.loaded='1';
      var body=box.querySelector('.wb-score-validation-body');
      body.innerHTML='<div class="wb-sv-loading">正在計算歷史推薦的 5／10／20 個交易日報酬…</div>';
      var url=api('/web/api/score-validation?mode='+encodeURIComponent(mode)+(row&&row.code?'&code='+encodeURIComponent(row.code):''));
      fetch(url,{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json();}).then(function(data){
        if(data.error)throw new Error(data.error);
        var m=data.mature||{};
        function f(v){if(v==null||isNaN(Number(v)))return '—';var n=Number(v);return (n>0?'+':'')+n.toFixed(1)+'%';}
        function n(v){return v==null?'—':String(v);}
        function verdict(x){
          if(!x||x.corr==null||x.gap==null)return '<span class="wb-sv-neutral">樣本不足，暫不判斷</span>';
          if(x.high_n<10||x.low_n<10)return '<span class="wb-sv-neutral">兩組未各滿 10 筆</span>';
          if(x.gap>=3&&x.corr>0.15)return '<span class="wb-sv-good">有初步正向關聯</span>';
          if(x.gap<=-3&&x.corr<-0.15)return '<span class="wb-sv-bad">可能為反向訊號</span>';
          return '<span class="wb-sv-neutral">關聯偏弱</span>';
        }
        var selectedH=5;
        function chartFor(h){
          var x=m[String(h)]||{}, pts=x.points||[];
          if(!pts.length)return '<div class="wb-sv-chart-empty">目前沒有足夠的成熟樣本可以畫圖。<br>隨著推薦紀錄累積，這裡會逐點出現。</div>';
          var xs=pts.map(function(p){return Number(p.score)}), ys=pts.map(function(p){return Number(p.return)});
          var xmin=Math.min.apply(null,xs), xmax=Math.max.apply(null,xs), ymin=Math.min.apply(null,ys), ymax=Math.max.apply(null,ys);
          if(xmin===xmax){xmin-=1;xmax+=1;} if(ymin===ymax){ymin-=1;ymax+=1;}
          var padX=Math.max((xmax-xmin)*.12,1), padY=Math.max((ymax-ymin)*.15,1); xmin-=padX;xmax+=padX;ymin-=padY;ymax+=padY;
          var W=680,H=330,L=58,R=20,T=34,B=48;
          function px(v){return L+(v-xmin)/(xmax-xmin)*(W-L-R)}
          function py(v){return T+(ymax-v)/(ymax-ymin)*(H-T-B)}
          var zero=py(0), grid='';
          [0,.25,.5,.75,1].forEach(function(t){var yy=T+t*(H-T-B), val=ymax-t*(ymax-ymin);grid+='<line x1="'+L+'" y1="'+yy+'" x2="'+(W-R)+'" y2="'+yy+'" stroke="#e7edf2" stroke-width="1"/><text x="'+(L-10)+'" y="'+(yy+4)+'" text-anchor="end" fill="#7c8c99" font-size="10">'+val.toFixed(1)+'%</text>';});
          var line='<line x1="'+L+'" y1="'+zero+'" x2="'+(W-R)+'" y2="'+zero+'" stroke="#aebdca" stroke-width="1.5" stroke-dasharray="5 4"/>';
          var meanX=xs.reduce(function(a,b){return a+b},0)/xs.length, meanY=ys.reduce(function(a,b){return a+b},0)/ys.length;
          var den=xs.reduce(function(a,v){return a+(v-meanX)*(v-meanX)},0), slope=den?xs.reduce(function(a,v,i){return a+(v-meanX)*(ys[i]-meanY)},0)/den:0, intercept=meanY-slope*meanX;
          var y1=slope*xmin+intercept,y2=slope*xmax+intercept;
          line+='<line x1="'+px(xmin)+'" y1="'+py(y1)+'" x2="'+px(xmax)+'" y2="'+py(y2)+'" stroke="#5d7890" stroke-width="2" opacity=".65"/>';
          var dots=pts.map(function(p){var yy=Number(p.return);var fill=yy>=0?'#12a150':'#e53935';return '<circle cx="'+px(Number(p.score))+'" cy="'+py(yy)+'" r="6" fill="'+fill+'" opacity=".95" stroke="#fff" stroke-width="2"><title>'+esc(p.date||'')+'　'+esc(p.name||p.code||'')+'　分數 '+Number(p.score).toFixed(1)+'　'+(yy>0?'+':'')+yy.toFixed(1)+'%</title></circle>';}).join('');
          var xt=[xmin,xmin+(xmax-xmin)/2,xmax].map(function(v){return '<text x="'+px(v)+'" y="'+(H-27)+'" text-anchor="middle" fill="#7c8c99" font-size="10">'+v.toFixed(0)+'</text>';}).join('');
          var svg='<svg viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" role="img" aria-label="分數與後續報酬散點圖">'+
            '<rect x="'+L+'" y="'+T+'" width="'+(W-L-R)+'" height="'+(H-T-B)+'" rx="6" fill="#ffffff" stroke="#e3e9ee"/>'+grid+line+dots+xt+
            '<text x="'+(L-1)+'" y="18" text-anchor="start" fill="#536b7e" font-size="10" font-weight="700">後續價格報酬</text>'+ 
            '<text x="'+(W/2)+'" y="'+(H-7)+'" text-anchor="middle" fill="#536b7e" font-size="10" font-weight="700">推薦當下分數</text>'+ 
            '</svg>';
          return '<div class="wb-sv-chart-wrap">'+svg+'<div class="wb-sv-chart-legend"><span><i class="pos"></i><b>正報酬</b></span><span><i class="neg"></i><b>負報酬</b></span><span>虛線＝0%</span><span>斜線＝線性趨勢</span><b>樣本 '+pts.length+' 筆</b></div></div>';
        }
        function renderCards(){
          var cards=[5,10,20].map(function(h){var x=m[String(h)]||{};return '<div class="wb-sv-card"><div class="wb-sv-card-head"><b>'+h+' 日</b>'+verdict(x)+'</div><div class="wb-sv-grid"><div><small>成熟樣本</small><b>'+n(x.n)+'</b></div><div><small>推薦日</small><b>'+n(x.days)+'</b></div><div><small>平均報酬</small><b>'+f(x.avg)+'</b></div><div><small>中位數</small><b>'+f(x.median)+'</b></div><div><small>勝率</small><b>'+((x.win==null)?'—':Number(x.win).toFixed(0)+'%')+'</b></div><div><small>分數相關 r</small><b>'+((x.corr==null)?'—':Number(x.corr).toFixed(2))+'</b></div></div>'+(x.gap!=null?'<div class="wb-sv-gap">高分組 '+f(x.high_avg)+'　vs　低分組 '+f(x.low_avg)+'　差 '+f(x.gap)+'</div>':'')+'</div>';}).join('');
          return '<div class="wb-sv-tabs">'+[5,10,20].map(function(h){return '<button type="button" class="wb-sv-tab '+(selectedH===h?'active':'')+'" data-h="'+h+'">'+h+'日</button>';}).join('')+'</div>'+cards+'<div class="wb-sv-chart-title">分數 × 後續價格報酬</div><div id="wbSvChart">'+chartFor(selectedH)+'</div>';
        }
        var hist=(data.history||[]).slice().sort(function(a,b){return String(a.date).localeCompare(String(b.date));});
        var histHtml='';
        if(hist.length){
          histHtml='<div class="wb-sv-history"><div class="wb-sv-history-title">這一檔的歷史推薦</div>'+hist.slice(-12).map(function(r){return '<div class="wb-sv-history-row"><span>'+esc(r.date||'—')+'</span><b>分數 '+(r.score==null?'—':esc(r.score))+'</b><i>第 '+esc(r.rank==null?'—':r.rank)+' 名</i><em>5日 '+f(r.r5)+'</em><em>10日 '+f(r.r10)+'</em><em>20日 '+f(r.r20)+'</em></div>';}).join('')+'</div>';
        }else if(row&&row.code){histHtml='<div class="wb-sv-note">這檔目前沒有足夠的歷史推薦紀錄；整體驗證仍可參考上面的成熟樣本。</div>';}
        body.innerHTML='<div class="wb-sv-note">只用推薦當下已保存的分數，觀察推薦後第 5／10／20 個交易日的價格報酬。尚未走滿天期的推薦不會硬算。這是回測驗證，不會自動改權重。</div>'+renderCards()+histHtml+'<div class="wb-sv-foot">目前樣本只有幾週時，10／20 日不足很正常；先累積資料，不硬湊樣本。判讀權重前仍要求高低分組各至少 10 筆，且涵蓋多個推薦日。</div>';
        body.querySelectorAll('.wb-sv-tab').forEach(function(btn){btn.addEventListener('click',function(){selectedH=Number(btn.dataset.h);body.querySelectorAll('.wb-sv-tab').forEach(function(b){b.classList.toggle('active',b===btn)});var c=body.querySelector('#wbSvChart');if(c)c.innerHTML=chartFor(selectedH);});});
      }).catch(function(e){box.dataset.loaded='';body.innerHTML='<div class="wb-sv-note">分數驗證載入失敗：'+esc(e&&e.message?e.message:e)+'</div>';});
    });
  }
  function appendChipSection(row,host){
    if(!row||!row.code||row.source==='ETF'||!host)return;
    var box=document.createElement('details');
    box.className='wb-chip-dist';
    box.innerHTML='<summary>套牢籌碼分布 <small>估算</small></summary><div class="wb-chip-dist-body"></div>';
    host.appendChild(box);
    bindChipDist(box,row);
  }
  function bindChipDist(box,row){
    box.addEventListener('toggle',function(){
      if(!box.open||box.dataset.loaded)return;
      box.dataset.loaded='1';
      var body=box.querySelector('.wb-chip-dist-body');
      body.textContent='計算中…';
      fetch(api('/web/api/chip-bins?code='+encodeURIComponent(row.code)),{credentials:'same-origin'})
        .then(function(r){if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.text();})
        .then(function(html){body.innerHTML=html;})
        .catch(function(e){box.dataset.loaded='';body.textContent='籌碼分布載入失敗：'+(e&&e.message?e.message:e);});
    });
  }
  function ensureWorkbenchRankingRefresh(){
    if(!state.marketOpen){if(state.screenerRefreshTimer){clearInterval(state.screenerRefreshTimer);state.screenerRefreshTimer=null;}return;}
    if(state.screenerRefreshTimer)return;
    // Quote polling only changes prices; this separate timer reloads ranked rows.
    // Fetch only the visible Blackhorse/Radar tab every 2 minutes during market hours.
    state.screenerRefreshTimer=window.setInterval(function(){
      if(!state.marketOpen||document.hidden||state.detailOpen||state.closingDrawer)return;
      var source=state.source;
      if(source!=='黑馬'&&source!=='雷達')return;
      if(state.loadingSources[source])return;
      fetchWorkbenchSource(source,true).then(function(data){
        if(data&&state.source===source&&!state.detailOpen&&!state.closingDrawer){
          render();
          status.textContent=source+'排名已自動重新讀取 '+new Date().toLocaleTimeString('zh-TW',{hour12:false});
        }
      }).catch(function(err){console.warn('[台股 BOT] '+source+'排名自動更新失敗',err);});
    },120000);
  }
  function updateQuotes(){if(!state.marketOpen||document.hidden||state.quoteLoading)return;var epoch=state.viewEpoch||0;var codes=filtered().slice(0,30).map(function(r){return r.code}).join(',');if(!codes)return;state.quoteLoading=true;fetch(api('/web/api/workbench/quotes?codes='+encodeURIComponent(codes)),{credentials:'same-origin'}).then(function(r){if(r.status===401)throw new Error('AUTH');if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json()}).then(function(data){(data.updates||[]).forEach(function(q){state.rows.forEach(function(r){if(r.code===q.code&&q.price!=null){r.price=q.price;r.change_pct=q.change_pct;r.metric_label='當日漲跌';}});});state.quoteUpdatedAt=data.fetched_at||'';if(data.note)note.textContent=data.note+(state.quoteUpdatedAt?' 最後取得 '+state.quoteUpdatedAt+'。':'');status.textContent=state.quoteUpdatedAt?'盤中行情已更新 '+state.quoteUpdatedAt:'盤中行情局部更新中';if(epoch===(state.viewEpoch||0)&&!state.detailOpen&&!state.closingDrawer)render();}).catch(function(e){if(e.message==='AUTH')location.reload();}).finally(function(){state.quoteLoading=false;});}
  document.addEventListener('visibilitychange',function(){
    if(document.hidden||!state.marketOpen)return;
    updateQuotes();
    ensureWorkbenchRankingRefresh();
    if((state.source==='黑馬'||state.source==='雷達')&&!state.detailOpen&&!state.closingDrawer&&!state.loadingSources[state.source]){
      fetchWorkbenchSource(state.source,true).then(function(data){
        if(data&&state.source&&!state.detailOpen&&!state.closingDrawer)render();
      }).catch(function(err){console.warn('[台股 BOT] 回到前景時重新讀取排名失敗',err);});
    }
  });
  // 選股台採「一次並行載入」：目前分頁先顯示，其他資料同時在背景載入，
  // 不採用「點哪頁才載哪頁」，避免使用者切頁時才開始等待。
  state.viewEpoch = state.viewEpoch || 0;
  state.detailOpen = !!state.detailOpen;
  state.closingDrawer = !!state.closingDrawer;
  state.loadingSources = state.loadingSources || {};
  state.snapshotRetryCounts = state.snapshotRetryCounts || {};
  var workbenchSources = ['雷達','籌碼'];

  // 選股台限制背景預載併發：目前可見來源優先，其他資料一次載一個，
  // 避免 5 個來源加成效 API 同時打到只有 4 個 Gunicorn threads 的服務而互相排隊。
  function preloadWorkbenchSourcesSequential(sourceList){
    var queue=(sourceList||[]).slice();
    function next(){
      var source=queue.shift();
      if(!source)return;
      fetchWorkbenchSource(source).then(function(){
        if(state.source===source && !state.detailOpen && !state.closingDrawer)render();
      }).catch(function(){}).finally(next);
    }
    next();
  }

  var batchesBySource = new Map(), arrivalsBySource = new Map();
  var animatedBySource = new Map(), radarAcknowledged = false, arrivalObserver;
  var radarBanner = root.querySelector('#wb-radar-arrivals');
  var radarMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function radarTimestamp(value){
    var stamp=String(value||'').trim().replace(' ','T');
    if (/^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?$/.test(stamp)) stamp+='+08:00';
    return Date.parse(stamp);
  }
  function acceptRankingBatch(source, rows, meta){
    if(!meta||meta.stale||meta.building||meta.deferred||meta.available===false) return false;
    var stamp=radarTimestamp(meta.computed_at), previous=batchesBySource.get(source);
    if(!Number.isFinite(stamp)||(previous&&stamp<=previous.stamp)) return false;
    var codes=new Set(rows.filter(row=>row.source===source&&row.code).map(row=>String(row.code)));
    var arrivals=new Set(previous ? Array.from(codes).filter(code=>!previous.codes.has(code)) : []);
    batchesBySource.set(source,{stamp:stamp,codes:codes});
    arrivalsBySource.set(source,arrivals);
    animatedBySource.set(source,new Set());
    if(source==='雷達') radarAcknowledged=false;
    return true;
  }
  function radarAnchor(){
    if(state.source!=='雷達'||window.scrollY<100) return null;
    var row=Array.from(rowsEl.querySelectorAll('.wb-row[data-code]')).find(function(item){
      if(!item.getClientRects().length) return false;
      var bounds=item.getBoundingClientRect();
      return bounds.bottom>115&&bounds.top<window.innerHeight-90;
    });
    return row?{code:row.dataset.code,top:row.getBoundingClientRect().top}:null;
  }
  function keepRadarAnchor(anchor){
    if(!anchor) return;
    var row=rowsEl.querySelector('.wb-row[data-code="'+CSS.escape(anchor.code)+'"]');
    if(row&&row.getClientRects().length) window.scrollBy({top:row.getBoundingClientRect().top-anchor.top,behavior:'instant'});
  }
  function animateWorkbenchArrival(row){
    var played=animatedBySource.get(row.dataset.source);
    if(!played||played.has(row.dataset.code)) return;
    if(window.StockBotDashboardMotion?.signal(row.querySelector('.wb-radar-reason'))) {
      played.add(row.dataset.code);
    }
  }
  function renderRadarArrivals(){
    var arrivals=arrivalsBySource.get('雷達');
    radarBanner.hidden=state.source!=='雷達'||!arrivals?.size||radarAcknowledged;
    if(!radarBanner.hidden){
      radarBanner.textContent='雷達新增 '+arrivals.size+' 檔 · 查看';
      var header=document.querySelector('.app-header');
      if(header) radarBanner.style.top=Math.max(16,header.getBoundingClientRect().bottom+8)+'px';
    }
    arrivalObserver?.disconnect();
    if(radarMotion.matches||!('IntersectionObserver' in window)) return;
    arrivalObserver=new IntersectionObserver((entries, observer)=>{
      entries.forEach(entry=>{
        if(!entry.isIntersecting||entry.intersectionRatio<.65) return;
        observer.unobserve(entry.target);
        var row=entry.target.closest('.wb-row[data-wb-new]');
        if(row?.isConnected) animateWorkbenchArrival(row);
      });
    },{threshold:.65,rootMargin:'-95px 0px -85px'});
    rowsEl.querySelectorAll('.wb-row[data-wb-new] .wb-radar-reason').forEach(label=>{
      var row=label.closest('.wb-row');
      if(!animatedBySource.get(row.dataset.source)?.has(row.dataset.code)) arrivalObserver.observe(label);
    });
  }
  document.addEventListener('stockbot:pageleaving',()=>arrivalObserver?.disconnect(),{once:true});
  radarBanner.addEventListener('click',function(){
    var row=rowsEl.querySelector('.wb-row[data-radar-new]');
    if(!row){
      state.query='';state.dir='all';state.kind='all';
      root.querySelector('#wb-search').value='';
      root.querySelectorAll('#wb-filter-panel [data-dir]').forEach(function(button){
        button.classList.toggle('on',button.dataset.dir==='all');
      });
      render();
      row=rowsEl.querySelector('.wb-row[data-radar-new]');
    }
    if(!row) return;
    var more=row.closest('.wb-result-more');
    if(more) more.open=true;
    row.focus({preventScroll:true});
    row.scrollIntoView({block:'center',behavior:radarMotion.matches?'instant':'smooth'});
    radarAcknowledged=true;
    radarBanner.hidden=true;
  });

  function fetchWorkbenchSource(source, forceRefresh){
    if(!source || source==='成效' || source==='我的排行') return Promise.resolve(null);
    // forceRefresh 只重新讀取後端已保存資料，不觸發全市場重掃；避免分頁永遠沿用初次進入時的舊資料。
    if(state.loadingSources[source]) return state.loadingSources[source];
    if(state.loadedSources[source]&&!forceRefresh) return Promise.resolve({source:source,loaded:true});
    var hasPrevious=state.loadedSources[source]&&state.rows.some(function(row){return row.source===source;});

    // 選股台入口不能因為單一資料 API 卡住而永遠停在「正在載入」。
    // Render／資料庫偶發延遲時，12 秒後放棄該來源，讓頁面仍可進入並顯示其他資料。
    var controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timeoutId = null;
    if(controller) timeoutId = window.setTimeout(function(){try{controller.abort();}catch(e){}},12000);
    var fetchOptions={credentials:'same-origin',cache:'no-store'};
    if(controller) fetchOptions.signal=controller.signal;
    var sourceViewEpoch=state.viewEpoch||0;
    var sourceStartedAt=performance.now();
    if(status)status.setAttribute('data-loading-source',source);
    var sourceUrl='/web/api/workbench/source?source='+encodeURIComponent(source)+(forceRefresh?'&refresh=1':'');
    var readSource = !forceRefresh && window.stockBotFetchPreloaded ? window.stockBotFetchPreloaded : fetch;
    var promise = readSource(api(sourceUrl),fetchOptions)
      .finally(function(){if(timeoutId)window.clearTimeout(timeoutId);})
      .then(function(r){
        if(r.status===401)throw new Error('AUTH');
        return r.text().then(function(raw){
          var data=null;
          try{data=raw?JSON.parse(raw):{};}catch(parseErr){
            if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理')+'（回傳非 JSON；可能是登入跳轉或伺服器錯誤頁）');
            throw new Error('回傳資料不是有效 JSON');
          }
          if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理')+(data&&data.error?'：'+data.error:''));
          return data;
        });
      })
      .then(function(data){
        if(!data.ok)throw new Error(data.error||'載入失敗');
        var returnedRows=Array.isArray(data.rows)?data.rows:[];
        var rankingUpdated=(source==='雷達'||source==='黑馬')&&acceptRankingBatch(source,returnedRows,data.meta);
        var anchor=rankingUpdated?radarAnchor():null;
        var building=!!(data.meta&&data.meta.building);
        var keepPrevious=hasPrevious&&!returnedRows.length&&
          (building||(data.meta&&(data.meta.available===false||data.meta.deferred)));
        if(!keepPrevious)state.rows=state.rows.filter(function(r){return r.source!==source;}).concat(returnedRows);
        if(source==='黑馬') state.scoreChanges=Array.isArray(data.score_changes)?data.score_changes:state.scoreChanges;
        if(source==='持股') note.textContent='持股已載入：優先使用最近已保存的自選股評分資料。';
        var previous=state.sources[source]||{};
        state.sources[source]=keepPrevious?Object.assign({},previous,{stale:true,building:building,note:'保留上次資料，等候新資料'}):
          Object.assign({},previous,{stale:false,building:false,error:null},data.meta||{available:true});
        if(data.meta && typeof data.meta.market_open === 'boolean' &&
           (source==='黑馬'||source==='雷達')){
          state.marketOpen=data.meta.market_open;
          ensureWorkbenchRankingRefresh();
          if(state.marketOpen && !state.timer){updateQuotes();state.timer=window.setInterval(updateQuotes,15000);}
          if(!state.marketOpen && state.timer){clearInterval(state.timer);state.timer=null;}
        }
        if(building){
          if(!keepPrevious)delete state.loadedSources[source];
          state.snapshotRetryCounts[source]=(state.snapshotRetryCounts[source]||0)+1;
        }else{
          state.loadedSources[source]=true;
          state.snapshotRetryCounts[source]=0;
        }
        delete state.loadingSources[source];
        if(source===state.source){
          status.removeAttribute('data-loading-source');
          status.textContent=source+(building?'資料更新中':data.meta&&data.meta.stale?'舊資料待更新':data.meta&&data.meta.available===false?'暫緩':'已載入');
        }
        var sourceElapsed=Math.max(0,(performance.now()-sourceStartedAt)/1000);
        console.info('[台股 BOT] 選股資料 '+source+' API 耗時 '+sourceElapsed.toFixed(2)+' 秒'+(building?'（更新中）':''));
        if(source===state.source){
          finishWorkbenchLoad(building?'資料更新中':data.meta&&data.meta.available===false?'暫緩':'完成');
        }
        renderTabs();
        if(state.source===source && sourceViewEpoch===(state.viewEpoch||0) && !state.detailOpen && !state.closingDrawer) {
          render();
          keepRadarAnchor(anchor);
        }
        if(building){
          var attempts=state.snapshotRetryCounts[source]||0;
          if(attempts<=60){
            window.setTimeout(function(){
              if(root.isConnected&&!document.hidden&&state.source===source&&!state.loadingSources[source])fetchWorkbenchSource(source,keepPrevious);
            },8000);
          }else{
            state.sources[source].building=false;
            state.sources[source].note='資料還在更新，稍後切換分頁或重新整理再看一次。';
            if(state.source===source&&!state.detailOpen&&!state.closingDrawer)render();
          }
        }
        return data;
      })
      .catch(function(e){
        delete state.loadingSources[source];
        if(e&&e.message==='AUTH'){location.reload();return null;}
        console.warn('工作台資料 '+source+' 載入失敗',e);
        var em=String(e&&e.name==='AbortError'?'逾時（12 秒）':(e&&e.message||e));
        var sourceElapsed=Math.max(0,(performance.now()-sourceStartedAt)/1000);
        console.error('[台股 BOT] 選股資料 '+source+' 失敗，耗時 '+sourceElapsed.toFixed(2)+' 秒：'+em);
        state.sources[source]=Object.assign({},state.sources[source]||{},hasPrevious?
          {stale:true,error:em}:{available:false,error:em});
        if(source===state.source){
          status.removeAttribute('data-loading-source');
          status.textContent=hasPrevious?source+' 暫時無法更新，保留上次資料':source+'載入失敗';
        }
        if(source===state.source)finishWorkbenchLoad('失敗');
        renderTabs();
        var retryCount=state.snapshotRetryCounts[source]||0;
        if(hasPrevious)return null;
        if(retryCount<3 && (!e || e.name==='AbortError' || /HTTP 5\d\d|非 JSON|有效 JSON|Failed to fetch|NetworkError|逾時/.test(em))){
          state.snapshotRetryCounts[source]=retryCount+1;
          if(source===state.source){status.textContent=source+' 載入失敗，正在重試 '+(retryCount+1)+'/3…';rowsEl.innerHTML='<div class="wb-empty"><b>暫時無法取得資料</b><small>'+esc(em)+'；系統正在自動重試。</small></div>';}
          window.setTimeout(function(){if(root.isConnected&&!document.hidden&&state.source===source&&!state.loadedSources[source]&&!state.loadingSources[source])fetchWorkbenchSource(source);},2000*(retryCount+1));
        }else if(source===state.source){status.textContent=source+' 資料載入失敗（'+sourceElapsed.toFixed(2)+' 秒）';rowsEl.innerHTML='<div class="wb-empty wb-load-error"><b>'+esc(source)+' 資料載入失敗</b><small>'+esc(em)+'；可按「重新整理」重試，其他分頁仍可使用。</small></div>';}
        return null;
      });
    state.loadingSources[source]=promise;
    return promise;
  }

  function loadSource(source, forceRefresh){
    if(!source||source==='波段'||source==='成效'||source==='我的排行')return;
    state.source=source;
    // Explicit navigation may finish during drawer dismissal. viewEpoch still rejects older responses.
    state.closingDrawer=false;
    render();
    if(state.loadedSources[source]&&!forceRefresh){
      status.removeAttribute('data-loading-source');
      status.textContent=source+((state.sources[source]||{}).stale?' · 舊資料待更新':'已載入');
      return;
    }
    state.snapshotRetryCounts[source]=0;
    status.textContent='正在載入 '+source+' 資料…';
    if(!state.loadedSources[source]){
      count.textContent='正在讀取 '+source;
      note.textContent='';
      rowsEl.innerHTML='<div class="wb-empty" role="status">正在讀取已保存資料…</div>';
    }
    fetchWorkbenchSource(source, !!forceRefresh);
  }

  function preloadSource(source){ return fetchWorkbenchSource(source); }

  function preloadAllWorkbench(){
    // V253：不要在入口背景預載其他 4 個來源與成效 API。Render 日誌顯示這些
    // 背景請求會在使用者離開選股台後仍與首頁／持股／排行榜爭用 4 個 Gunicorn threads
    // 及 DB pool。只有使用者點選分頁時才呼叫 loadSource()/requestReview()。
    return Promise.resolve();
  }

  function load(){
    var target=initialTab;
    initialTab='';
    if(workbenchSources.indexOf(target)<0){
      state.source=(target==='成效'||target==='我的排行')?target:'波段';render();
      finishWorkbenchLoad('已開啟');
      if(window.stockBotFinishPageLoading)window.stockBotFinishPageLoading();
      return;
    }
    loadSource(target,false);
  }
  tabs.addEventListener('click',function(e){
    var button=e.target.closest('button[data-source]');
    if(!button)return;
    var source=button.dataset.source;
    if(source==='波段'||source==='成效'||source==='我的排行'){
      state.source=source;
      render();
      return;
    }
    loadSource(source,source==='雷達');
  });
  document.getElementById('wb-search').addEventListener('input',function(e){
    state.query=e.target.value;
    render();
  });
  document.getElementById('wb-filter').onclick=function(){
    state.filterOpen=!state.filterOpen;
    document.getElementById('wb-filter-panel').hidden=!state.filterOpen;
    this.setAttribute('aria-expanded',String(state.filterOpen));
  };
  document.getElementById('wb-refresh').onclick=function(){
    if(state.source==='波段'){state.swingHtml=null;render();}
    else if(state.source==='成效'){state.reviewPollCount=0;requestReview(true);}
    else loadSource(state.source||'雷達',true);
  };
  document.getElementById('wb-filter-panel').addEventListener('click',function(e){
    var button=e.target.closest('button');
    if(!button)return;
    ['kind','dir'].forEach(function(key){
      if(!button.dataset[key])return;
      state[key]=button.dataset[key];
      root.querySelectorAll('[data-'+key+']').forEach(function(option){
        option.classList.toggle('on',option===button);
      });
    });
    render();
  });
  function setSort(button){
    if(!button)return;
    state.desc=state.sort===button.dataset.sort?!state.desc:true;
    state.sort=button.dataset.sort;
    root.querySelectorAll('[data-sort]').forEach(function(option){
      option.classList.toggle('on',option.dataset.sort===state.sort);
    });
    render();
  }
  root.querySelector('.wb-head').onclick=function(e){setSort(e.target.closest('button[data-sort]'));};
  document.getElementById('wb-mobile-sort').onclick=function(e){setSort(e.target.closest('button[data-sort]'));};
  // 點擊保險：即使 rowsEl 被其他重新渲染／事件處理影響，仍由捕獲階段直接開啟詳情。
  document.addEventListener('click',function(e){
    var b=e.target&&e.target.closest?e.target.closest('#wb-rows .wb-row'):null;
    if(!b||!rowsEl.contains(b))return;
    var row=b.dataset.rowKey?state.rows.find(function(x){return x.row_key===b.dataset.rowKey}):state.rows.find(function(x){return x.code===b.dataset.code&&x.source===b.dataset.source});
    if(!row)return;
    e.preventDefault();
    e.stopPropagation();
    showDetail(row);
  },true);function restoreWorkbenchScroll(){var y=Number(document.body.dataset.wbScroll||state.returnScroll||0);document.body.style.position='';document.body.style.top='';document.body.style.left='';document.body.style.right='';document.body.style.width='';delete document.body.dataset.wbScroll;window.scrollTo(0,y);}
  function closeDrawer(e){
    /* 換頁回來後舊的選股台腳本仍掛在 document 上：舊實例不得攔下事件，交給目前頁面的實例。 */
    if(!root.isConnected)return false;
    if(e){e.preventDefault();e.stopPropagation();if(e.stopImmediatePropagation)e.stopImmediatePropagation();}
    if(!drawer.classList.contains('open'))return false;
    clearDetailMotion();
    /* v194：關閉詳細頁只改現有 DOM；任何關閉前已發出的 async callback 都不得再 render 清單。 */
    state.closingDrawer=true;
    state.detailOpen=false;
    state.viewEpoch=(state.viewEpoch||0)+1;
    if(state.timer){clearInterval(state.timer);state.timer=null;}
    drawer.classList.remove('open');drawer.setAttribute('aria-hidden','true');if(mask)mask.hidden=true;
    var detail=document.getElementById('wb-detail');if(detail)detail.innerHTML='';
    /* v198：底層選股台沒有被 fixed 化，因此關閉 Drawer 不需要 window.scrollTo；原 scroll 直接保留。 */
    window.setTimeout(function(){
      state.closingDrawer=false;
      if(state.marketOpen && !document.hidden && !state.timer) state.timer=setInterval(updateQuotes,15000);
      ensureWorkbenchRankingRefresh();
    },700);
    return false;
  }
  document.getElementById('wb-close').onclick=function(e){return closeDrawer(e);};
  document.getElementById('wb-back').onclick=function(e){return closeDrawer(e);};
  mask.onclick=function(e){return closeDrawer(e);};
  if(mask){mask.addEventListener('touchmove',function(e){e.preventDefault();e.stopPropagation();},{passive:false});}
  document.addEventListener('click',function(e){
    if(!root.isConnected)return;
    var b=e.target&&e.target.closest?e.target.closest('#wb-close,#wb-back'):null;
    if(!b)return;
    /* iPhone 觸覺回饋：按鈕上蓋著透明開關，讓開關先震、再由它把點擊轉給按鈕。 */
    if(e.target.classList&&e.target.classList.contains('hx-cover'))return;
    e.preventDefault();e.stopPropagation();if(e.stopImmediatePropagation)e.stopImmediatePropagation();
    if(!state.closingDrawer)closeDrawer(e);
  },true);
  /* iPhone：詳情頁頂端的「回到選股清單」與 × 有時收不到 click（被觸覺開關或捲動手勢吃掉）。
     手指放開時直接關閉；手指有移動（在捲動）就不算。 */
  (function(){
    var start=null;
    document.addEventListener('touchstart',function(e){
      if(!root.isConnected){start=null;return;}
      var b=e.target&&e.target.closest?e.target.closest('#wb-close,#wb-back'):null;
      var t=e.touches&&e.touches[0];
      start=b&&t?{x:t.clientX,y:t.clientY,at:Date.now()}:null;
    },{capture:true,passive:true});
    document.addEventListener('touchend',function(e){
      if(!root.isConnected)return;
      if(e.target.classList&&e.target.classList.contains('hx-cover'))return;
      var b=e.target&&e.target.closest?e.target.closest('#wb-close,#wb-back'):null;
      var t=e.changedTouches&&e.changedTouches[0],s=start;start=null;
      if(!b||!s||!t)return;
      if(Math.abs(t.clientX-s.x)>12||Math.abs(t.clientY-s.y)>12||Date.now()-s.at>800)return;
      if(state.closingDrawer)return;
      closeDrawer(e);
    },{capture:true,passive:false});
  })();
  /* v193：關閉詳細頁不得觸發重新抓價／render；盤中更新只由既有 timer 負責。 */
  document.addEventListener('visibilitychange',function(){});
  try {
    load();
  } catch (error) {
    finishWorkbenchLoad('開啟失敗');
    status.textContent='選股台暫時無法開啟';
    rowsEl.innerHTML='<div class="wb-empty">請按「重新整理」重試。</div>';
    console.error('[台股 BOT] 選股台初始化失敗', error);
  }
})();
</script>'''
    body += ''''''

    # ETF 原始資料仍依短期／長期及四類分組；只在結果渲染完成後加入橫向類別選擇器。
    # 這樣不會改變既有分組、排名、前三檔與其餘收合的資料邏輯。
    body += '''<script>
(function(){
  var rows=document.getElementById('wb-rows');
  if(!rows)return;
  function arrange(period){
    if(!period||period.dataset.etfTabsReady==='1')return;
    var categories=Array.prototype.slice.call(period.querySelectorAll('.wb-etf-category'));
    if(!categories.length)return;
    period.dataset.etfTabsReady='1';
    var tabs=document.createElement('div');tabs.className='wb-etf-category-tabs';tabs.setAttribute('aria-label','ETF 類別');
    categories.forEach(function(category,index){
      var heading=category.querySelector('h4'),label=(heading&&heading.childNodes[0]&&heading.childNodes[0].textContent||'ETF 類別').trim();
      var button=document.createElement('button');button.type='button';button.className='wb-etf-category-tab'+(index===0?' active':'');button.textContent=label;button.dataset.etfCategory=String(index);button.setAttribute('aria-selected',index===0?'true':'false');
      button.onclick=function(){categories.forEach(function(item,itemIndex){var active=itemIndex===index;item.hidden=!active;tabs.children[itemIndex].classList.toggle('active',active);tabs.children[itemIndex].setAttribute('aria-selected',active?'true':'false');});};
      tabs.appendChild(button);if(index>0)category.hidden=true;
    });
    period.insertBefore(tabs,categories[0]);
  }
  function arrangeAll(){Array.prototype.slice.call(rows.querySelectorAll('.wb-etf-period')).forEach(arrange);}
  new MutationObserver(arrangeAll).observe(rows,{childList:true});
  arrangeAll();
})();
</script>'''
    return body.replace("__INITIAL_TAB__", html.escape(initial_tab, quote=True)) + "<style>" + WORKBENCH_TOUCH_CSS + "</style>"


def _workbench_score_changes_and_rows(snapshot, mode):
    rows = _workbench_screener_rows(mode, snapshot) if snapshot else []
    changes = []
    if mode != "blackhorse":
        return rows, changes
    change_map = _load_today_screener_score_changes(mode)
    labels = (("rev", "營收"), ("val", "估值"), ("mom", "產業動能"),
              ("streak_score", "連續性"), ("chip", "籌碼／技術"))
    for item in rows:
        chg = change_map.get(str(item.get("code") or ""))
        if not chg:
            continue
        item.setdefault("detail", {})["score_change"] = chg
        of, nf = chg.get("old_factors") or {}, chg.get("new_factors") or {}
        fc=[]
        for fk,label in labels:
            ov,nv=of.get(fk),nf.get(fk)
            if ov != nv:
                fc.append({"key":fk,"label":label,"old":ov,"new":nv})
        old_score,new_score=chg.get("old_score"),chg.get("new_score")
        delta=None
        try:
            if old_score is not None and new_score is not None:
                delta=float(new_score)-float(old_score)
        except Exception: pass
        changes.append({"code":str(item.get("code") or ""),"name":str(item.get("name") or item.get("code") or ""),
                        "old_score":old_score,"new_score":new_score,"delta":delta,
                        "changed_at":chg.get("changed_at"),"factors":fc})
    changes.sort(key=lambda x:str(x.get("changed_at") or ""), reverse=True)
    return rows, changes


def _workbench_holding_rows(uid):
    """只讀本人持股與已保存 watchlist_scores，供選股台 lazy tab 使用。"""
    positions=[]
    try:
        for position in merge_positions(get_positions(uid)):
            code=str(position.get("code") or "").strip()
            if re.fullmatch(r"\d{4,6}", code):
                positions.append(position)
    except Exception as exc:
        print(f"⚠️ 工作台讀取持股失敗：{exc}")
    if not positions:
        return [], {"available": True, "date": "未標日期"}
    codes=[str(x.get("code") or "").strip() for x in positions]
    holding_scores={}
    conn=None
    try:
        conn=get_db_connection();cur=conn.cursor()
        cur.execute("""
            SELECT DISTINCT ON (code) code, snapshot_date, total, chip, position, revenue, valuation,
                   close, support, resistance, asset_type, category, factor_revenue, factor_valuation,
                   factor_momentum, factor_streak, factor_chip_tech, factor_caps
            FROM watchlist_scores
            WHERE user_id=%s AND code=ANY(%s)
            ORDER BY code, snapshot_date DESC
        """,(str(uid),codes))
        for rr in cur.fetchall():
            holding_scores[str(rr[0])] = {"source_date":str(rr[1] or ""),"total":rr[2],"chip":rr[3],
                "position":rr[4],"revenue":rr[5],"valuation":rr[6],"close":rr[7],
                "support":rr[8],"resistance":rr[9],"asset_type":rr[10],"category":rr[11],
                "factor_revenue":rr[12],"factor_valuation":rr[13],"factor_momentum":rr[14],
                "factor_streak":rr[15],"factor_chip_tech":rr[16],"factor_caps":rr[17]}
        cur.close()
    except Exception as exc:
        print(f"⚠️ 工作台讀取持股評分快照失敗：{exc}")
    finally:
        if conn: release_db_connection(conn)
    # 持股頁第一層直接顯示目前權重。權重變化採「今日價格變動造成的估算」，
    # 不把缺資料猜成 0；此分頁本身是 lazy load，不阻塞選股台首屏。
    quote_map = {}
    try:
        live_quotes = fetch_quotes_bulk(codes)
        quote_map = {str(code): (q or {}) for code, q in live_quotes.items()}
    except Exception as exc:
        print(f"⚠️ 工作台持股即時報價略過：{exc}")
    value_rows=[]
    for position in positions:
        code=str(position.get("code") or "").strip();saved=holding_scores.get(code) or {}
        score=_workbench_number(saved.get("total"));score_date=str(saved.get("source_date") or "")
        shares=_workbench_number(position.get("shares"),0);cost=_workbench_number(position.get("cost"))
        saved_close=_workbench_number(saved.get("close"));q=quote_map.get(code) or {}
        live_close=_workbench_number(q.get("close")) or saved_close;live_pct=_workbench_number(q.get("pct"))
        market_value=(float(live_close)*float(shares) if live_close is not None and shares else None)
        value_rows.append({"position":position,"code":code,"score":score,"score_date":score_date,"shares":shares,"cost":cost,"saved_close":saved_close,"live_close":live_close,"live_pct":live_pct,"market_value":market_value})
    total_market_value=sum(float(x["market_value"] or 0) for x in value_rows)
    prior_values=[]
    for x in value_rows:
        v=float(x["market_value"] or 0);pct0=x["live_pct"]
        try:
            prior=v/(1+float(pct0)/100) if v>0 and pct0 is not None and (1+float(pct0)/100)>0 else None
        except (TypeError,ValueError,ZeroDivisionError): prior=None
        x["prior_value"]=prior; x["current_weight"]=(v/total_market_value*100) if total_market_value>0 else None; prior_values.append(prior)
    prior_total=sum(v for v in prior_values if v is not None)
    for x in value_rows:
        x["prior_weight"]=(x["prior_value"]/prior_total*100) if x["prior_value"] is not None and prior_total>0 else None
        x["weight_delta"]=(x["current_weight"]-x["prior_weight"]) if x["current_weight"] is not None and x["prior_weight"] is not None else None
    rows=[]
    for x in value_rows:
        position=x["position"];code=x["code"];score=x["score"];score_date=x["score_date"];shares=x["shares"];cost=x["cost"];saved_close=x["saved_close"];live_close=x["live_close"];live_pct=x["live_pct"]
        rows.append({"source":"持股","code":code,"name":_workbench_display_name(position,code),"industry":"個人庫存","score":score,"price":live_close,"change_pct":live_pct,"metric_label":"今日漲跌","institutional_lots":None,"signal":f"持有 {int(shares or 0):,} 股","quality":"已有自選股評分資料" if score is not None else None,"analysis_available":score is not None,"weight":x["current_weight"],"weight_delta":x["weight_delta"],"detail":{"average_cost":cost,"position_shares":shares,"bought_on":str(position.get("bought_on") or ""),"analysis_available":score is not None,"analysis_note":(f"自選股評分資料：{score_date}" if score is not None else "此庫存尚未有已保存的自選股評分資料"),"source_date":score_date,"score":score,"chip":saved.get("chip"),"position":saved.get("position"),"revenue":saved.get("revenue"),"valuation":saved.get("valuation"),"category":saved.get("category"),"factor_revenue":saved.get("factor_revenue"),"factor_valuation":saved.get("factor_valuation"),"factor_momentum":saved.get("factor_momentum"),"factor_streak":saved.get("factor_streak"),"factor_chip_tech":saved.get("factor_chip_tech"),"factor_caps":saved.get("factor_caps"),"snapshot_price":saved_close,"support":saved.get("support"),"resistance":saved.get("resistance"),"asset_type":saved.get("asset_type"),"live_price":live_close,"live_change_pct":live_pct,"weight":x["current_weight"],"weight_delta":x["weight_delta"]}})
    return rows,{"available":True,"date":max((r["detail"]["source_date"] for r in rows if r["detail"]["source_date"]),default="未標日期")}


def _build_workbench_core_payload(uid):
    """選股台首屏只讀兩份已保存快照；禁止在 HTTP 首屏做任何重掃描或額外排行查詢。

    黑馬：正式 screener 快照。
    雷達：盤中先讀最近 radar_live 快照，沒有才讀正式 radar 快照。
    成效、轉折、籌碼、ETF、持股與個人排行全部延後，不阻塞入口。
    """
    cache_key = "core:" + str(uid or "anonymous")
    now = time.time()
    with _workbench_snapshot_cache_lock:
        cached = _workbench_snapshot_cache.get(cache_key)
        if cached and now - cached.get("at", 0) < 60:
            return cached.get("value")

    sources = {
        "黑馬": {"available": False, "lazy": False},
        "雷達": {"available": False, "lazy": False},
        "轉折": {"available": True, "lazy": True, "note": "點開分頁後才載入最近有效轉折資料。"},
        "籌碼": {"available": True, "lazy": True, "note": "點開分頁後才載入最近有效籌碼資料。"},
        "ETF": {"available": True, "lazy": True, "note": "點開分頁後才載入最近有效 ETF 排名。"},
        "持股": {"available": True, "lazy": True, "note": "我的持股與已保存自選股評分；點開即可查看目前評分。"},
        "成效": {"available": True, "lazy": True, "note": "點開成效後才載入實驗資料。"},
    }
    rows=[]

    # 只做兩次極輕量快照讀取；任何一份失敗都不能阻塞另一份。
    try:
        snap = _load_persisted_screener_snapshot("blackhorse")
        if snap:
            rows.extend(_workbench_screener_rows("blackhorse", snap))
            sources["黑馬"].update({"available": True,
                "date": str(snap.get("source_date") or "未標日期"),
                "computed_at": str(snap.get("computed_at") or "")})
        else:
            started = _start_screener_background_refresh("blackhorse")
            sources["黑馬"].update(_screener_refresh_status("blackhorse", started))
            print("⚠️ 工作台首屏黑馬快照不可用，背景重建%s" % ("已啟動" if started else "已在執行"))
    except Exception as exc:
        print(f"⚠️ 工作台黑馬快照讀取失敗：{exc}")
        sources["黑馬"]["note"]="黑馬資料暫時無法載入，其他來源不受影響。"

    try:
        radar = None
        if _is_taiwan_intraday_window():
            try:
                radar = _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
            except Exception as exc:
                print(f"⚠️ 工作台盤中雷達快照略過：{exc}")
        if radar:
            sources["雷達"].update({"available": True,
                "date": str(radar.get("source_date") or "未標日期"),
                "computed_at": str(radar.get("scan_finished_at") or ""),
                "intraday": True, "source": "盤中雷達快照"})
        else:
            radar = _load_persisted_screener_snapshot("radar")
            if radar:
                sources["雷達"].update({"available": True,
                    "date": str(radar.get("source_date") or "未標日期"),
                    "computed_at": str(radar.get("computed_at") or ""),
                    "intraday": False, "source": "最近已保存雷達資料"})
        if radar:
            radar_rows = _workbench_screener_rows("radar", radar)
            rows.extend(radar_rows)
            if not radar_rows:
                sources["雷達"].update({"no_candidates": True,
                    "note": "完整掃描已完成，但目前沒有通過雷達條件的標的。"})
        else:
            started = _start_screener_background_refresh(
                "radar", intraday=_is_taiwan_intraday_window(),
                radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT if _is_taiwan_intraday_window() else None)
            sources["雷達"].update(_screener_refresh_status("radar", started))
            print("⚠️ 工作台首屏雷達快照不可用，背景重建%s" % ("已啟動" if started else "已在執行"))
    except Exception as exc:
        print(f"⚠️ 工作台雷達快照讀取失敗：{exc}")
        sources["雷達"]["note"]="雷達資料暫時無法載入，其他來源不受影響。"

    # 分數變化不再阻塞首屏；點開黑馬／成效時再讀取。
    server_time=taiwan_now().isoformat()
    for meta in sources.values():
        if isinstance(meta,dict): meta.setdefault("server_time",server_time)
    seen=set();deduped=[]
    for row in rows:
        key=row.get("row_key") or (row.get("source"),row.get("code"))
        if key not in seen:
            seen.add(key);deduped.append(row)
    value={"ok":True,"rows":deduped,"sources":sources,
           "personal":{"positions":[],"rank_summary":{}},
           "score_changes":[],
           "market_open":bool(_is_taiwan_intraday_window()),
           "server_time":server_time,
           "note":"首屏只讀已保存的黑馬／雷達資料；分數變化、成效、轉折、籌碼、ETF、持股與排行均延後載入。"}
    with _workbench_snapshot_cache_lock:
        _workbench_snapshot_cache[cache_key]={"at":time.time(),"value":value}
    return value

def _mark_caution(rows):
    """中兩個以上警訊的股票，名單和內頁都標出來。"""
    flags = _caution_flags()
    for row in rows:
        found = caution.list_field(flags.get(row["code"]))
        if found:
            row["caution"] = found
    return rows


def _workbench_source_payload(uid, source):
    source=str(source or "").strip()
    if source in ("黑馬","雷達"):
        mode="blackhorse" if source=="黑馬" else "radar"
        snap = None
        snap_source = ""
        # 選股台必須先吃既有的程序內快照；只有沒有記憶體快取時才落到 Supabase。
        # 這是入口效能的關鍵：warmup 已經算好的結果不應再次建立 DB 讀取瓶頸。
        if mode == "radar" and _is_taiwan_intraday_window():
            try:
                snap = _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
                if snap:
                    snap_source = "盤中雷達快照"
            except Exception as exc:
                print(f"⚠️ 工作台讀取盤中雷達快照失敗：{exc}")
        if not snap:
            try:
                snap, snap_source = _screener_recent_snapshot(mode)
            except Exception as exc:
                print(f"⚠️ 工作台讀取{source}最近快照失敗：{exc}")
                snap = None
        rows=_mark_caution(_workbench_screener_rows(mode, snap)) if snap else []
        # 快照缺失／過期／無效空清單不能被偽裝成「已載入 0 檔」；啟動背景重建並讓前端輪詢。
        if not snap:
            in_market = (mode == "radar" and _is_taiwan_intraday_window())
            started = _start_screener_background_refresh(
                mode, intraday=in_market,
                radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT if in_market else None)
            refresh_status = _screener_refresh_status(mode, started)
            return {"ok":True,"source":source,"rows":[],"score_changes":[],
                    "meta":{"available":False,**refresh_status,
                            "date":"尚無可用資料",
                            "source":"背景重新掃描",
                            "intraday": bool(_is_taiwan_intraday_window()),
                            "market_open": bool(_is_taiwan_intraday_window()),
                            "note": refresh_status["note"]}}
        # 黑馬首屏只讀快照；今日分數變化需要額外資料庫比對，不能阻塞首屏。
        changes=[]
        stale = bool(not _screener_snapshot_valid_for_today(snap)) if mode == "radar" else _blackhorse_snapshot_due(snap)[0]
        refresh_status = {}
        if stale:
            started = _start_screener_background_refresh(mode, intraday=_is_taiwan_intraday_window())
            refresh_status = _screener_refresh_status(mode, started)
        empty_radar = (mode == "radar" and not rows)
        diagnostics = ((snap or {}).get("radar_diagnostics") or
                       ((snap or {}).get("source_meta") or {}).get("radar_diagnostics") or {})
        deep_count = int(diagnostics.get("deep_candidate_count") or 0)
        qualified_count = int(diagnostics.get("spark_qualified_count") or 0)
        scan_limited = bool(mode == "radar" and deep_count and qualified_count > deep_count)
        market_open = bool(_is_taiwan_intraday_window())
        return {"ok":True,"source":source,"rows":rows,"score_changes":changes,
                "meta":{"available":True,
                        "building":bool(refresh_status.get("building")),
                        "stale":stale, "deferred":bool(refresh_status.get("deferred")),
                        "no_candidates":empty_radar,
                        "scan_limited":scan_limited,"deep_scanned":deep_count,
                        "intraday": market_open,
                        "market_open": market_open,
                        "computed_at": str((snap or {}).get("computed_at") or ""),
                        "quote_date": ((snap or {}).get("source_meta") or {}).get("quote_date"),
                        "quote_date_min": ((snap or {}).get("source_meta") or {}).get("quote_date_min"),
                        "unknown_quote_count": ((snap or {}).get("source_meta") or {}).get("unknown_quote_count", 0),
                        "refresh_interval_seconds": 1800 if mode == "blackhorse" else 600,
                        "note": (refresh_status.get("note", "") if stale else "完整掃描已完成，但目前沒有通過雷達條件的標的。" if empty_radar else ""),
                        "date":str((snap or {}).get("source_date") or "未標日期"),
                        "source":snap_source or "最近已保存資料"}}
    if source=="持股":
        rows,meta=_workbench_holding_rows(uid);return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":meta}
    if source=="籌碼":
        result=build_chips_payload(allow_compute=False);rows=_mark_caution(_workbench_chips_rows(result))
        _refresh_chips_if_behind(result)
        return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":{"available":bool(rows),"date":str(result.get("data_date") or "未標日期"),"note":result.get("source"),"gap":_institutional_gap_note()}}
    if source=="轉折":
        turning,fresh,src=_get_turning_web_snapshot()
        if not fresh:_start_turning_background_refresh()
        rows=_workbench_turning_rows(turning) if turning else []
        return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":{"available":bool(rows),"date":str((turning or {}).get("data_date") or "未標日期"),"source":src,"fresh":fresh,"gap":_institutional_gap_note()}}
    if source=="ETF":
        payload,fresh,src=_load_etf_product_ranking_snapshot();rows=_workbench_etf_rows(payload) if payload else []
        return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":{"available":bool(rows),"date":str((payload or {}).get("market_data_date") or (payload or {}).get("data_date") or "未標日期"),"source":src,"fresh":fresh}}
    return {"ok":False,"error":"不支援的工作台來源。"}


from workbench_styles import WORKBENCH_V2_CSS


def render_workbench_page(tab=""):
    """工作台內容連同它的樣式；直接開籌碼網址也要用這份，不然版面會散掉。"""
    import home_chips
    import stock_page
    return (render_workbench_body(tab) + WORKBENCH_COMPACT_CSS + WORKBENCH_V2_CSS
            + f'<style>{home_chips.scoped_css("#wb-rows")}</style>'
            + "<style>" + (stock_page.ROW_CSS + caution.DETAIL_CSS).replace("#sp-detail", "#wb-detail") + stock_page.PANEL_CSS + "</style>")


@app.route("/web/workbench")
@web_login_required
def web_workbench(uid):
    """正式互動選股工作台：完整導覽使用 Loader；fragment 只回內容。"""
    body = render_workbench_page(request.args.get("tab"))
    if wants_fragment():
        return preserve_web_token(inject_csrf_inputs(body))
    return render_page("選股", body, nav_active="screener")



@app.route("/web/api/workbench/strategy-detail")
@web_login_required
def web_workbench_strategy_detail(uid):
    """按需載入單檔近 20 日法人買賣；首屏不呼叫。"""
    code = str(request.args.get("code") or "").strip()
    kind = str(request.args.get("kind") or "").strip()
    if not re.fullmatch(r"\d{4,6}", code) or kind != "institutional":
        return _workbench_json_response({"ok": False, "error": "參數不正確。"}, 400)
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("""
            SELECT trade_date, foreign_net_lots, trust_net_lots, dealer_net_lots, total_net_lots
            FROM inst_history WHERE code=%s
            ORDER BY trade_date DESC LIMIT 20
        """, (code,))
        rows=list(reversed(cur.fetchall())); cur.close(); release_db_connection(conn)
        data = [
            {"day": str(day), "foreign": _workbench_number(foreign),
             "trust": _workbench_number(trust), "dealer": _workbench_number(dealer),
             "net": _workbench_number(total)}
            for day, foreign, trust, dealer, total in rows
        ]
        return _workbench_json_response({"ok":True,"kind":kind,"code":code,"data":data,"note":"使用已保存法人歷史資料；點開才查詢，不影響研究室首屏。"})
    except Exception as exc:
        try: release_db_connection(conn)
        except Exception: pass
        print(f"⚠️ 研究圖表按需資料失敗（{kind}/{code}）：{exc}")
        return _workbench_json_response({"ok":False,"error":"詳細圖表資料暫時無法取得。"},503)

@app.route("/web/api/workbench/snapshot")
@web_login_required
def web_workbench_snapshot(uid):
    try:
        return _workbench_json_response(_build_workbench_core_payload(uid))
    except Exception as exc:
        print(f"❌ 工作台首屏快照 API 失敗（uid={uid}）：{exc}")
        return _workbench_json_response({"ok": False,"error": "工作台首屏暫時無法載入；沒有顯示推測資料。"}, 503)


_WORKBENCH_SOURCE_PAYLOAD_CACHE = {}
_WORKBENCH_SOURCE_PAYLOAD_CACHE_LOCK = threading.RLock()
_WORKBENCH_SOURCE_PAYLOAD_CACHE_MAX = 80


@app.route("/web/api/workbench/source")
@web_login_required
def web_workbench_source(uid):
    source = str(request.args.get("source") or "").strip()
    force_refresh = str(request.args.get("refresh") or "").strip().lower() in ("1", "true", "yes")
    # 來源快照更新頻率遠低於使用者切頁頻率；短暫快取避免重複搶 DB 連線。
    # 使用者主動／定時刷新時略過這層 25 秒回應快取，讀取最新持久化快照。
    ttl = 10 if source == "持股" else 25
    cache_key = (str(uid), source)
    now = time.monotonic()
    with _WORKBENCH_SOURCE_PAYLOAD_CACHE_LOCK:
        cached = _WORKBENCH_SOURCE_PAYLOAD_CACHE.get(cache_key)
        if not force_refresh and cached and now - cached[0] < ttl:
            print("⚡ 工作台來源命中短快取：%s" % source, flush=True)
            return _workbench_json_response(cached[1])
    try:
        payload = _workbench_source_payload(uid, source)
        if (isinstance(payload, dict) and payload.get("ok")
                and not ((payload.get("meta") or {}).get("building"))):
            with _WORKBENCH_SOURCE_PAYLOAD_CACHE_LOCK:
                if len(_WORKBENCH_SOURCE_PAYLOAD_CACHE) >= _WORKBENCH_SOURCE_PAYLOAD_CACHE_MAX:
                    oldest = min(_WORKBENCH_SOURCE_PAYLOAD_CACHE, key=lambda k: _WORKBENCH_SOURCE_PAYLOAD_CACHE[k][0])
                    _WORKBENCH_SOURCE_PAYLOAD_CACHE.pop(oldest, None)
                _WORKBENCH_SOURCE_PAYLOAD_CACHE[cache_key] = (time.monotonic(), payload)
        return _workbench_json_response(payload)
    except Exception as exc:
        import traceback
        print(f"❌ 工作台分頁 API 失敗（uid={uid}, source={source!r}）：{type(exc).__name__}: {exc}", flush=True)
        traceback.print_exc()
        # 回傳可辨識的錯誤類型，前端會顯示 HTTP 狀態與錯誤摘要；不暴露完整堆疊給使用者。
        return _workbench_json_response({"ok":False,"error":f"{type(exc).__name__}: {str(exc)[:240]}"},503)


@app.route("/web/api/workbench/quotes")
@web_login_required
def web_workbench_quotes(uid):
    if not _is_taiwan_intraday_window():
        return _workbench_json_response({"ok": True, "updates": [],
                                         "market_open": False,
                                         "note": "目前非一般盤中時段；維持既有正式收盤紀錄。"})
    requested = [code for code in str(request.args.get("codes") or "").split(",")
                 if re.fullmatch(r"\d{4,6}", code.strip())]
    requested = list(dict.fromkeys(code.strip() for code in requested))[:30]
    if not requested:
        return _workbench_json_response({"ok": True, "updates": [], "market_open": True})
    # 限制只能查工作台目前已有的快照標的，不讓權杖變成任意行情查詢 API。
    core = _build_workbench_core_payload(uid)
    allowed = {str(row.get("code")) for row in core.get("rows") or []}
    try:
        allowed.update(str(p.get("code")) for p in merge_positions(get_positions(uid)) if p.get("code"))
    except Exception:
        pass
    codes = [code for code in requested if code in allowed]
    if not codes:
        return _workbench_json_response({"ok": True, "updates": [], "market_open": True})
    try:
        official_quotes = _fetch_twse_mis_quotes(
            codes, force_refresh=False, quick_mode=True)
        updates = []
        for code in codes:
            # This endpoint is polled by the workbench UI. Never turn a missed
            # intraday quote into a forced 3-month history download: that path
            # can block a Gunicorn worker for minutes when MIS is unavailable.
            # The browser keeps its last valid value until the next MIS poll.
            quote_data = official_quotes.get(code)
            if not isinstance(quote_data, dict):
                continue
            price = _workbench_number(quote_data.get("close"))
            pct = _workbench_number(quote_data.get("pct"))
            if price is not None:
                updates.append({"code": code, "price": price, "change_pct": pct,
                                "updated_at": quote_data.get("updated_at") or quote_data.get("close_time"),
                                "source": quote_data.get("source") or "既有批次行情"})
        fetched_at = taiwan_now().strftime("%Y-%m-%d %H:%M:%S")
        return _workbench_json_response({"ok": True, "updates": updates, "market_open": True,
                                         "fetched_at": fetched_at,
                                         "note": "僅更新成功取得的官方盤中行情；暫缺標的保留畫面最後有效值，選股判斷維持最近完成資料。"})
    except Exception as exc:
        print(f"⚠️ 工作台盤中行情更新失敗（uid={uid}）：{exc}")
        return _workbench_json_response({"ok": False, "updates": [], "market_open": True,
                                         "note": "盤中行情暫時無法更新；保留最近有效紀錄。"}, 503)



@app.route("/web/screener")
@web_login_required
def web_screener(uid):
    mode = request.args.get("mode", "blackhorse")
    if mode == "review" and request.args.get("legacy") != "1":
        return redirect("/web/workbench?tab=成效")
    detail_request = request.args.get("detail") == "1"
    if mode == "turning":
        if not wants_fragment():
            return render_loading_shell(
                "轉折觀察", "screener",
                ["正在讀取最近一次轉折資料…", "若需更新，正在整理法人與行情…"],
                note="先顯示最近可用的真實資料；完整刷新不阻塞頁面。",
                staged=False)
        snapshot, fresh, source = _get_turning_web_snapshot()
        if snapshot is None:
            _start_turning_background_refresh()
            snapshot = {"data_date": None, "prior_days": 5, "items": []}
            note = "轉折資料正在準備，稍後重新整理即可看到結果。"
        elif fresh:
            note = None
        else:
            _start_turning_background_refresh()
            note = (f"目前先顯示{source}的最近結果（資料日 {snapshot.get('data_date') or '未標日期'}）；"
                    "最新法人與行情正在背景更新，不會阻塞本頁。")
        return respond_page("轉折觀察", render_turning_observation_web_body(
            snapshot, status_note=note), "screener")
    if not wants_fragment():
        # 選股台是全站最重的一頁（候選池上百檔），先秒回骨架再慢慢填
        return render_loading_shell(
            "選股台", "screener",
            (["正在讀取歷史推薦名單…", "正在抓現價比對…", "正在計算報酬與勝率…"]
             if mode == "review" else
             ["正在抓三大法人買賣超…", "正在抓月營收與估值…",
              "正在挑選候選池…",
              ("正在逐檔抓報價（上百檔）…" if mode != "radar"
               else "正在抓當日強勢股報價…"),
              "正在評分與排序…"]),
            note=("回頭比對過去推薦過的名單，需要抓這些股票的現價。"
                  if mode == "review" else
                  "先顯示最近成功資料，再補上最新選股結果。"),
            staged=(mode != "review"))

    if request.method == "GET" and wants_fragment() and request.args.get("fast") == "1" and mode != "review":
        return respond_page("選股台", render_screener_fast_summary(mode), "screener")

    # 完整片段（包含黑馬／雷達預覽後的 detail=1）一律先讀快照，
    # 不可因為使用者再次點擊或前端輪詢，又在 HTTP request 內同步掃描全市場。
    # 雷達盤中優先讀最近 10 分鐘定時 radar_live；只有完全沒有任何快照時，
    # 才做一次冷啟動背景工作，之後由 Render Cron 固定更新。
    snapshot_rows = None
    snapshot_skipped = 0
    snapshot_momentum = {}
    snapshot_source = None
    radar_diagnostics = {}
    live_radar_request = (mode == "radar" and detail_request)
    if (request.method == "GET" and wants_fragment()
            and mode in ("blackhorse", "radar")):
        if mode == "radar":
            live_snapshot = _load_recent_live_radar_snapshot(
                max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
            if live_snapshot:
                live_meta = live_snapshot.get("source_meta") or {}
                live_cache = {
                    "at": time.time(),
                    "rows": live_snapshot.get("rows") or [],
                    "radar_live": True,
                    "skipped": live_snapshot.get("skipped", 0),
                    "momentum": live_snapshot.get("momentum") or {},
                    "source_date": live_snapshot.get("source_date"),
                    "scan_universe_count": live_snapshot.get("scan_universe_count") or live_meta.get("scan_universe_count"),
                    "scan_finished_at": live_snapshot.get("scan_finished_at") or live_meta.get("scan_finished_at"),
                    "radar_diagnostics": live_snapshot.get("radar_diagnostics") or live_meta.get("radar_diagnostics") or {},
                }
                _screener_cache["radar"] = live_cache
                snapshot_source = "盤中定時快照"
                snapshot_rows = list(live_cache.get("rows") or [])
                snapshot_skipped = live_cache.get("skipped", 0)
                snapshot_momentum = live_cache.get("momentum") or {}
                radar_diagnostics = live_cache.get("radar_diagnostics") or {}
            else:
                # 定時快照尚未到下一輪時，先顯示最近收盤結果，但明示不是盤中即時資料。
                recent, snapshot_source = _screener_recent_snapshot("radar")
                if recent is not None:
                    recent_cache = {
                        "at": time.time(),
                        "rows": recent.get("rows") or [],
                        "skipped": recent.get("skipped", 0),
                        "momentum": recent.get("momentum") or {},
                        "source_date": recent.get("source_date"),
                        "radar_diagnostics": recent.get("radar_diagnostics") or {},
                    }
                    _screener_cache["radar"] = recent_cache
                    snapshot_rows = list(recent_cache.get("rows") or [])
                    snapshot_skipped = recent_cache.get("skipped", 0)
                    snapshot_momentum = recent_cache.get("momentum") or {}
                    radar_diagnostics = recent_cache.get("radar_diagnostics") or {}
                else:
                    started = _start_screener_background_refresh(
                        "radar", intraday=True,
                        radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT)
                    state = ("已啟動一次冷啟動背景掃描；完成後本頁會自動顯示結果。"
                             if started else "已有背景掃描正在處理；完成後本頁會自動顯示結果。")
                    return respond_page("選股台", f'''<section class="screener-fast-card" data-screener-pending="1">
  <div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
    <b>等待盤中雷達定時資料</b>
    <div class="screener-fast-note">{html.escape(state)}之後由每 10 分鐘排程更新；不在網頁請求中等待全市場掃描。</div>
  </div></div>
  <div class="screener-fast-note">資料源失敗時會保留真實錯誤狀態，不用空白或虛構數字代替。</div>
</section>''', "screener")
        else:
            recent, snapshot_source = _screener_recent_snapshot(mode)
            if recent is None:
                _start_screener_background_refresh(mode)
                return respond_page("選股台", _screener_building_fragment(mode), "screener")
            snapshot_rows = list(recent.get("rows") or [])
            snapshot_skipped = recent.get("skipped", 0)
            snapshot_momentum = recent.get("momentum") or {}
            radar_diagnostics = recent.get("radar_diagnostics") or {}

    limit = request.args.get("limit", "20")
    limit = int(limit) if limit.isdigit() and int(limit) in (10, 20, 50) else 20
    sort_key = request.args.get("sort", "score")
    min_score = request.args.get("min_score", "")
    max_pe = request.args.get("max_pe", "")
    industry_filter = request.args.get("industry", "")
    cat_filter = request.args.get("cat", "")   # 空=全部；僅作顯示篩選，不影響候選池
    view = request.args.get("view", "list")         # list=總排行, sector=依產業

    if mode == "review":
        return respond_page("選股台", build_review_body(), "screener")

    # 選股台每次要掃上百檔，是全站最耗資源的一頁。
    # 快取命中時很便宜，但快取過期後的重算不該讓人連續觸發。
    allowed, wait = rate_limit_ok(uid, "heavy")
    if not allowed:
        return respond_page("選股台", f"""
<div class="empty">查詢太頻繁了，請稍等 {wait} 秒再重新整理。<br><br>
<span style="font-size:12.5px">選股台每次要掃描上百檔股票並逐檔取得報價，
短時間內重複查詢會影響其他使用者。</span></div>""", "screener")

    # 先嘗試跨 worker 的完整快照；命中時不再先抓法人或逐檔 Yahoo 行情。
    # 若快照不存在、過期或來源日不合規，才走原本完整掃描流程。
    inst = None
    ind_map = {}
    if snapshot_rows is not None:
        rows = snapshot_rows
        skipped_liquidity = snapshot_skipped
        momentum = snapshot_momentum
        current_cache = _screener_cache.get(mode) or {}
        source_date = current_cache.get("source_date")
        if mode == "radar" and snapshot_source == "盤中定時快照":
            finished_at = current_cache.get("scan_finished_at") or "未標時間"
            source_note = (f'資料來源：盤中資料（每 {RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS // 60} 分鐘更新）；'
                           f'掃描完成 {str(finished_at).replace("T", " ")[:19]}；'
                           f'法人資料日 {source_date or "未標日期"}')
        else:
            source_note = (f'資料來源：{snapshot_source or "最近完整資料"}，資料日 '
                           f'{source_date or "未標日期"}；有新資料時會自動更新')
    else:
        if live_radar_request:
            # 盤中 detail 不能把全市場行情與深度技術計算放在 HTTP request 內；
            # 否則 Render 會先等到 request timeout，前端再也拿不到完成結果。
            # 由單例背景 worker 直接更新記憶體快取，前端以 detail 輪詢取得。
            radar_cache = _screener_cache.get("radar") or {}
            if "_load_recent_live_radar_snapshot" in globals():
                live_snapshot = _load_recent_live_radar_snapshot(
                    max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
                if live_snapshot:
                    live_meta = live_snapshot.get("source_meta") or {}
                    radar_cache = {
                        "at": time.time(),
                        "rows": live_snapshot.get("rows") or [],
                        "radar_live": True,
                        "skipped": live_snapshot.get("skipped", 0),
                        "momentum": live_snapshot.get("momentum") or {},
                        "source_date": live_snapshot.get("source_date"),
                        "scan_universe_count": live_snapshot.get("scan_universe_count") or live_meta.get("scan_universe_count"),
                        "scan_finished_at": live_snapshot.get("scan_finished_at") or live_meta.get("scan_finished_at"),
                        "radar_diagnostics": live_snapshot.get("radar_diagnostics") or live_meta.get("radar_diagnostics") or {},
                    }
                    _screener_cache["radar"] = radar_cache
            finished_at = radar_cache.get("scan_finished_at")
            scan_is_recent = False
            if finished_at:
                try:
                    finished_dt = datetime.fromisoformat(str(finished_at).replace("Z", "+00:00"))
                    if finished_dt.tzinfo is None:
                        finished_dt = finished_dt.replace(tzinfo=TW_TZ)
                    scan_is_recent = (taiwan_now() - finished_dt.astimezone(TW_TZ)).total_seconds() <= RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS
                except (TypeError, ValueError):
                    scan_is_recent = False
            if not scan_is_recent:
                _start_screener_background_refresh(
                    "radar", intraday=True,
                    radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT)
                return respond_page("選股台", f'''<section class="screener-fast-card" data-screener-pending="1">
  <div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
    <b>即時雷達全市場掃描中</b>
    <div class="screener-fast-note">正在取得全市場最新行情與雷達訊號；完成後本頁會自動更新，不展示舊報酬率。</div>
  </div></div>
  <div class="screener-fast-note">本次掃描由背景單例執行，避免網頁請求逾時；若資料源失敗，完成後會明示真實原因。</div>
</section>''', "screener")
            rows = list(radar_cache.get("rows") or [])
            skipped_liquidity = radar_cache.get("skipped", 0)
            momentum = radar_cache.get("momentum") or {}
            radar_diagnostics = radar_cache.get("radar_diagnostics") or {}
            source_date = radar_cache.get("source_date") or _screener_source_date()
            scan_count = int(radar_cache.get("scan_universe_count") or 0)
            finished_text = str(finished_at).replace("T", " ")[:19]
            source_note = (f'資料來源：雷達即時全市場掃描，已掃 {scan_count or "全市場"} 檔；'
                           f'行情更新時間 {finished_text}；法人資料日 {source_date or "未標日期"}')
        else:
            persisted = _load_persisted_screener_snapshot(mode)
            persisted_hit = bool(persisted and _screener_snapshot_valid_for_today(persisted))
            if persisted_hit:
                rows, skipped_liquidity, momentum = compute_screener_rows(mode)
                source_note = (f'資料來源：最近一次完整資料，資料日 '
                               f'{persisted.get("source_date") or "未標日期"}')
            else:
                # 無完整快照時不要讓使用者的頁面請求同步等待全市場抓價。
                # 仍使用同一套 compute_screener_rows 選股邏輯，只把全量計算移至背景；
                # 前端沿用既有 pending fragment 自動輪詢，不更動任何版面。
                started = _start_screener_background_refresh(mode)
                # 若同模式已有 worker，仍回傳 pending，前端會持續輪詢；
                # 若本次成功啟動，背景 worker 完成後快照會由 compute_screener_rows 寫入。
                pending_html = _screener_building_fragment(mode, _screener_source_date())
                if not started:
                    pending_html = pending_html.replace(
                        '系統每 5 秒自動檢查背景結果',
                        '同模式已有背景工作執行中，系統每 5 秒自動檢查結果')
                return respond_page("選股台", pending_html, "screener")
    # 直接網址、warmup 快照與 fragment 走不同分支；統一從同一份
    # worker cache 回填雷達診斷，避免零結果頁只剩「沒有符合條件」。
    if mode == "radar" and not radar_diagnostics:
        radar_diagnostics = (_screener_cache.get("radar") or {}).get(
            "radar_diagnostics") or {}
    rows = list(rows)   # 複製一份再篩選排序，避免就地排序動到快取裡那份
    unfiltered_row_count = len(rows)

    # ── 篩選 ──
    if min_score.isdigit():
        rows = [r for r in rows
                if r["score"] is not None and r["score"] >= int(min_score)]
    try:
        if max_pe:
            rows = [r for r in rows if r["pe"] and r["pe"] <= float(max_pe)]
    except ValueError:
        pass
    if industry_filter:
        rows = [r for r in rows if r["industry"] == industry_filter]
    if cat_filter:
        rows = [r for r in rows if r["category"] == cat_filter]

    # ── 雷達專屬篩選：型態導向，不用分數 ──
    if mode == "radar":
        bk = request.args.get("breakout", "")
        if bk == "60":
            rows = [r for r in rows if r["breakout"] == "季線新高"]
        elif bk == "20":
            rows = [r for r in rows if r["breakout"] in ("季線新高", "破月高")]
        try:
            min_vol = float(request.args.get("min_vol", "") or 0)
            if min_vol:
                rows = [r for r in rows
                        if r.get("vol_ratio") and r["vol_ratio"] >= min_vol]
        except ValueError:
            pass
        min_streak = request.args.get("min_streak", "")
        if min_streak.isdigit():
            rows = [r for r in rows if r["streak"] >= int(min_streak)]

    # ── 排序 ──
    sorters = {
        "score": lambda r: (r["score"] if r["score"] is not None else -1),
        "pct": lambda r: r["pct"],
        "yoy": lambda r: r["cum_yoy"] if r["cum_yoy"] is not None else -999,
        "pe": lambda r: -r["pe"] if r["pe"] else -9999,
        "streak": lambda r: r["streak"],
        "turnover": lambda r: r["turnover"],
        "yield": lambda r: r["yield"] if r.get("yield") else -1,
        "pb": lambda r: -r["pb"] if r.get("pb") else -9999,
    }
    if cat_filter == "金融" and sort_key == "score":
        sort_key = "yield"   # 金融股沒有分數，改用殖利率當預設排序
    if mode == "radar":
        # 突破位階 → 量能倍數 → 連買天數 → 漲幅，不加總成單一分數
        def radar_key(r):
            bk = 2 if r["breakout"] == "季線新高" else (1 if r["breakout"] else 0)
            fatigue = -1 if (r.get("up_streak") or 0) >= 5 else 0
            return (bk + fatigue, r.get("vol_ratio") or 0, r["streak"], r["pct"])
        radar_sorters = {
            "pattern": radar_key,
            "vol": lambda r: (r.get("vol_ratio") or 0,),
            "pct": lambda r: (r["pct"],),
            "streak": lambda r: (r["streak"],),
            "turnover": lambda r: (r["turnover"],),
        }
        rows.sort(key=radar_sorters.get(sort_key, radar_key), reverse=True)
    else:
        rows.sort(key=sorters.get(sort_key, sorters["score"]), reverse=True)
    shown = rows[:limit]

    # ── 分數分布：判斷今天整體訊號強不強 ──
    bands = [(80, "80 以上"), (70, "70–79"), (60, "60–69"), (0, "60 以下")]
    dist, rest = [], sorted(rows, key=lambda r: (r["score"] or -1), reverse=True)
    for i, (lo, label) in enumerate(bands):
        hi = bands[i - 1][0] if i else 999
        n = len([r for r in rest if r["score"] is not None
                 and lo <= r["score"] < hi])
        dist.append((label, n))

    industries = sorted({r["industry"] for r in rows})

    # ── 依產業檢視 ──
    # 總排行容易被當紅族群整片佔滿，看不到其他產業有沒有東西。
    # 這裡改成「每個有動能的產業各出代表」，並依產業動能排序，
    # 讓「哪些族群正在成長」和「該族群裡誰最強」兩個問題分開回答。
    sector_blocks = []
    if view == "sector":
        by_ind = {}
        for r in rows:
            by_ind.setdefault(r["industry"], []).append(r)
        ranked_inds = []
        for ind_txt, members in by_ind.items():
            members.sort(key=lambda x: (x["score"] or -1), reverse=True)
            code_of = next((c for c, v in ind_map.items()
                            if industry_name(v) == ind_txt), None)
            st = momentum.get(ind_map.get(code_of)) if code_of else None
            ranked_inds.append({
                "name": ind_txt,
                "p75": st["p75"] if st else None,
                "median": st["median"] if st else None,
                "count": st["count"] if st else None,
                "members": members,
            })
        # 有產業動能資料的排前面，並依領先群成長率高低排序
        ranked_inds.sort(key=lambda x: (x["p75"] is not None,
                                        x["p75"] if x["p75"] is not None else 0),
                         reverse=True)
        sector_blocks = ranked_inds

    def opt(v, t, cur):
        return f'<option value="{v}"{" selected" if str(cur) == str(v) else ""}>{t}</option>'

    def radar_row(r):
        """
        雷達不給綜合分數。雷達回答的是「今天什麼在動、動在什麼位置」，
        那是型態問題不是估值問題；硬給一個總分只會跟黑馬混淆。
        """
        badge = (f'<span class="badge">{r["breakout"]}</span>'
                 if r["breakout"] else '<span class="badge muted">區間內</span>')
        state = r.get("radar_state") or "狀態資料不足"
        state_class = "" if state in ("真正帶量突破", "帶量上漲") else " muted"
        state_badge = f'<span class="badge{state_class}">{state}</span>'
        q = r.get("data_quality") or {}
        missing = "、".join(q.get("missing") or [])
        quality = f'資料 {q.get("valid", 0)}/{q.get("total", 0)}'
        if missing:
            quality += f'・缺 {missing}'
        vr = r.get("vol_ratio")
        vol_txt = f"{vr:.1f} 倍" if vr else "—"
        vol_cls = "hot" if vr and vr >= 2 else ("warm" if vr and vr >= 1.5 else "")
        streak_txt = f"{r['streak']} 日" if r["streak"] else "—"
        return f"""
<div class="row">
  <div><span class="name">{r['name']}</span><span class="code">{r['code']}</span>{badge}{state_badge}</div>
  <div class="price">{fmt_pct(r['pct'])}</div>
  <div class="meta">
    <span><em>價</em> <span class="num">{r['close']:,.2f}</span></span>
    <span><em>量能</em> <span class="num {vol_cls}">{vol_txt}</span>（20日均量）</span>
    <span><em>距高點</em> <span class="num">{f"{r['pos']:+.1f}%" if r['pos'] is not None else '—'}</span></span>
    <span><em>連買</em> {streak_txt}</span>
    <span><em>金額</em> <span class="num">{r['turnover']:.1f}</span> 億</span>
    <span><em>產業</em> {r['industry']}</span>
    <span><em>資料</em> {quality}</span>
  </div>
</div>"""

    CAT_TAG = {"電子": "電", "傳產": "傳", "金融": "金"}

    def stock_row(r):
        cat_tag = (f'<span class="cat cat-{r["category"]}">'
                   f'{CAT_TAG.get(r["category"], "")}</span>')
        badge = (f'<span class="badge">{r["breakout"]}</span>'
                 if r["breakout"] else "")
        q = r.get("data_quality") or {}
        missing = "、".join(q.get("missing") or [])
        quality = f'資料 {q.get("valid", 0)}/{q.get("total", 0)}'
        if missing:
            quality += f'・缺 {missing}'
        quality_badge = f'<span class="badge muted">{quality}</span>'
        if r["score"] is None:
            # 金融股不評分，只列事實
            return f"""
<div class="row">
  <div>{cat_tag}<span class="name">{r['name']}</span><span class="code">{r['code']}</span>{badge}{quality_badge}</div>
  <div class="price num">{r['close']:,.2f}</div>
  <div class="meta">
    <span><em>產業</em> {r['industry']}</span>
    <span><em>PB</em> {f"{r['pb']:.2f}" if r['pb'] else '—'}</span>
    <span><em>殖利率</em> {f"{r['yield']:.1f}%" if r['yield'] else '—'}</span>
    <span><em>PE</em> {f"{r['pe']:.1f}" if r['pe'] else '—'}</span>
    <span><em>連買</em> {r['streak']} 日</span>
    <span><em>距高點</em> {f"{r['pos']:+.1f}%" if r['pos'] is not None else '—'}</span>
    <span><em>金額</em> <span class="num">{r['turnover']:.1f}</span> 億</span>
  </div>
  <div class="chg">{fmt_pct(r['pct'])}</div>
</div>"""
        c = r["caps"]
        extra = (f'<span><em>PEG代理</em> {r["peg"]:.2f}</span>' if r["peg"]
                 else (f'<span><em>PB</em> {r["pb"]:.2f}</span>' if r["pb"] else ""))
        return f"""
<div class="row">
  <div>{cat_tag}<span class="name">{r['name']}</span><span class="code">{r['code']}</span>{badge}{quality_badge}</div>
  <div class="price num">{r['score']}<span class="sub">分</span></div>
  <div class="meta">
    <span><em>價</em> <span class="num">{r['close']:,.2f}</span> {fmt_pct(r['pct'])}</span>
    <span><em>營收年增</em> {f"{r['cum_yoy']:+.1f}%" if r['cum_yoy'] is not None else '—'}</span>
    <span><em>PE</em> {f"{r['pe']:.1f}" if r['pe'] else '—'}</span>
    {extra}
    <span><em>殖利率</em> {f"{r['yield']:.1f}%" if r['yield'] else '—'}</span>
    <span><em>連買</em> {r['streak']} 日</span>
    <span><em>金額</em> <span class="num">{r['turnover']:.1f}</span> 億</span>
  </div>
  <div class="chg sub">營收{r['rev']}/{c[0]}·估值{r['val']}/{c[1]}·產業{r['mom']}/{c[2]}·籌碼{r['streak_score']}/{c[3]}·技術{r['chip']}/{c[4]}</div>
  <div class="bar"><div style="width:{r['score']}%"></div></div>
</div>"""

    def sector_block(b, per):
        mom = (f'領先群 {b["p75"]:+.1f}%・中位 {b["median"]:+.1f}%・{b["count"]} 家'
               if b["p75"] is not None else '無產業動能資料')
        picks = "".join(stock_row(r) for r in b["members"][:per])
        return f"""
<div class="sector">
  <div class="sector-head">
    <span class="sector-name">{b['name']}</span>
    <span class="sector-mom">{mom}</span>
  </div>
  <div class="rows">{picks}</div>
</div>"""

    if mode == "radar":
        controls = f"""
<form method="get" class="controls">
  <input type="hidden" name="mode" value="radar">
  <input type="hidden" name="cat" value="{cat_filter}">
  <input type="hidden" name="view" value="list">
  <div class="fields">
    <div><label>排序</label><select name="sort" onchange="this.form.submit()">
      {opt('pattern','型態（突破→量能→連買）',sort_key)}
      {opt('vol','量能倍數',sort_key)}{opt('pct','當日漲幅',sort_key)}
      {opt('streak','法人連買天數',sort_key)}{opt('turnover','成交金額',sort_key)}
    </select></div>
    <div><label>突破狀態</label><select name="breakout" onchange="this.form.submit()">
      {opt('','不限',request.args.get('breakout',''))}
      {opt('60','僅創季線新高',request.args.get('breakout',''))}
      {opt('20','已突破月高以上',request.args.get('breakout',''))}
    </select></div>
    <div><label>量能倍數</label><select name="min_vol" onchange="this.form.submit()">
      {opt('','不限',request.args.get('min_vol',''))}
      {opt('1.5','≥ 1.5 倍',request.args.get('min_vol',''))}
      {opt('2','≥ 2 倍',request.args.get('min_vol',''))}
      {opt('3','≥ 3 倍',request.args.get('min_vol',''))}
    </select></div>
    <div><label>法人連買</label><select name="min_streak" onchange="this.form.submit()">
      {opt('','不限',request.args.get('min_streak',''))}
      {opt('2','≥ 2 日',request.args.get('min_streak',''))}
      {opt('3','≥ 3 日',request.args.get('min_streak',''))}
      {opt('5','≥ 5 日',request.args.get('min_streak',''))}
    </select></div>
    <div><label>顯示筆數</label><select name="limit" onchange="this.form.submit()">
      {opt(10,'10 筆',limit)}{opt(20,'20 筆',limit)}{opt(50,'50 筆',limit)}
    </select></div>
  </div>
</form>"""
    else:
        controls = f"""
<form method="get" class="controls">
  <input type="hidden" name="mode" value="{mode}">
  <input type="hidden" name="view" value="{view}">
  <input type="hidden" name="cat" value="{cat_filter}">
  <div class="fields">
    <div><label>排序</label><select name="sort" onchange="this.form.submit()">
      {'' if cat_filter == '金融' else opt('score','綜合分數',sort_key)}{opt('pct','當日漲幅',sort_key)}
      {opt('yoy','營收年增',sort_key)}{opt('pe','本益比（低→高）',sort_key)}
      {opt('streak','法人連買天數',sort_key)}{opt('turnover','成交金額',sort_key)}
      {opt('yield','殖利率',sort_key)}{opt('pb','股價淨值比（低→高）',sort_key)}
    </select></div>
    <div><label>顯示筆數</label><select name="limit" onchange="this.form.submit()">
      {opt(10,'10 筆',limit)}{opt(20,'20 筆',limit)}{opt(50,'50 筆',limit)}
    </select></div>
    {'' if cat_filter == '金融' else f'''<div><label>最低分數</label><select name="min_score" onchange="this.form.submit()">
      {opt('','不限',min_score)}{opt(60,'60 以上',min_score)}
      {opt(70,'70 以上',min_score)}{opt(80,'80 以上',min_score)}
    </select></div>'''}
    <div><label>本益比上限</label><select name="max_pe" onchange="this.form.submit()">
      {opt('','不限',max_pe)}{opt(15,'15 倍',max_pe)}{opt(20,'20 倍',max_pe)}
      {opt(30,'30 倍',max_pe)}{opt(50,'50 倍',max_pe)}
    </select></div>
    <div><label>產業</label><select name="industry" onchange="this.form.submit()">
      {opt('','全部',industry_filter)}
      {''.join(opt(i, i, industry_filter) for i in industries)}
    </select></div>
    <div><label>類股範圍</label><select name="cat" onchange="this.form.submit()">
      {opt('','全部',cat_filter)}
      {opt('電子','電子科技',cat_filter)}
      {opt('傳產','傳統產業',cat_filter)}
      {opt('金融','金融保險',cat_filter)}
    </select></div>
  </div>
</form>"""

    n_60 = len([r for r in rows if r["breakout"] == "季線新高"])
    n_20 = len([r for r in rows if r["breakout"] == "破月高"])
    n_vol = len([r for r in rows if (r.get("vol_ratio") or 0) >= 2])
    n_streak = len([r for r in rows if r["streak"] >= 3])
    # 金融股不評分，分數分布全是 0，改列對它有意義的統計
    n_pb1 = len([r for r in rows if r.get("pb") and r["pb"] <= 1.0])
    n_dy4 = len([r for r in rows if r.get("yield") and r["yield"] >= 4])
    fin_dist = (f'<span class="dist-item"><b>{n_pb1}</b> 檔 PB≤1</span>'
                f'<span class="dist-item"><b>{n_dy4}</b> 檔殖利率≥4%</span>'
                f'<span class="dist-item"><b>{len([r for r in rows if r["streak"] >= 3])}</b>'
                f' 檔連買≥3日</span>')

    radar_dist = (f'<span class="dist-item"><b>{n_60}</b> 檔創季線新高</span>'
                  f'<span class="dist-item"><b>{n_20}</b> 檔破月高</span>'
                  f'<span class="dist-item"><b>{n_vol}</b> 檔量能≥2倍</span>'
                  f'<span class="dist-item"><b>{n_streak}</b> 檔連買≥3日</span>')

    cat_counts = {}
    for r in rows:
        cat_counts[r["category"]] = cat_counts.get(r["category"], 0) + 1
    cat_html = "".join(
        f'<span class="dist-item"><b>{cat_counts.get(k, 0)}</b> 檔{k}</span>'
        for k in ("電子", "傳產", "金融"))

    dist_html = "".join(
        f'<span class="dist-item"><b>{n}</b> 檔 {label}</span>' for label, n in dist)

    row_fn = radar_row if mode == "radar" else stock_row
    per_sector = 2 if limit >= 20 else 1
    if mode == "radar":
        view = "list"   # 雷達不看產業動能，依產業檢視對它沒有意義
    if view == "sector" and not ind_map:
        # 持久化 rows 已含產業名稱；只有依產業檢視需要補讀產業代碼對照，
        # 不讓預設總排行為了非必要資訊再等待共享資料。
        ind_map = get_industry_map() or {}
        by_ind = {}
        for r in rows:
            by_ind.setdefault(r["industry"], []).append(r)
        ranked_inds = []
        for ind_txt, members in by_ind.items():
            members.sort(key=lambda x: (x["score"] or -1), reverse=True)
            code_of = next((c for c, v in ind_map.items()
                            if industry_name(v) == ind_txt), None)
            st = momentum.get(ind_map.get(code_of)) if code_of else None
            ranked_inds.append({"name": ind_txt, "p75": st["p75"] if st else None,
                                "median": st["median"] if st else None,
                                "count": st["count"] if st else None,
                                "members": members})
        ranked_inds.sort(key=lambda x: (x["p75"] is not None,
                                        x["p75"] if x["p75"] is not None else 0),
                         reverse=True)
        sector_blocks = ranked_inds

    if view == "sector":
        main_html = ("".join(sector_block(b, per_sector) for b in sector_blocks)
                     or '<div class="empty">沒有符合條件的標的，試著放寬篩選。</div>')
        count_note = f"{len(sector_blocks)} 個產業・每個產業取前 {per_sector} 名"
    else:
        if shown:
            main_html = '<div class="rows">' + "".join(row_fn(r) for r in shown) + '</div>'
        elif mode == "radar" and unfiltered_row_count == 0:
            main_html = _render_radar_empty_state(
                radar_diagnostics, skipped_liquidity=skipped_liquidity)
        elif mode == "radar":
            main_html = _render_radar_empty_state(
                radar_diagnostics, skipped_liquidity=skipped_liquidity,
                filtered_out_count=unfiltered_row_count)
        else:
            main_html = f'''<div class="empty">沒有符合條件的標的。<br><br>
<span style="font-size:12.5px">
{cat_filter + "類" if cat_filter else ""}目前沒有同時滿足「法人買超」與流動性門檻
（電子 10 元／1 億，傳產與金融 8 元／0.3 億）的標的，
其中 {skipped_liquidity} 檔因流動性被排除。<br>
可試著切換類股範圍，或放寬上方篩選條件。</span></div>'''
        count_note = f"共 {len(rows)} 檔符合條件"

    body = f"""
<div class="tabs">
  <a href="/web/screener?mode=blackhorse&view={view}&cat={cat_filter}"
     class="{'on' if mode != 'radar' else ''}">黑馬</a>
  <a href="/web/screener?mode=radar&view={view}&cat={cat_filter}"
     class="{'on' if mode == 'radar' else ''}">雷達</a>
  <a href="/web/chips">籌碼超人</a>
  <a href="/web/screener?mode=review">成效</a>
  <a href="/web/screener?mode=turning">轉折觀察</a>
  {'' if mode == 'radar' else f'''<span class="tabs-gap"></span>
  <a href="/web/screener?mode={mode}&view=list&cat={cat_filter}"
     class="{'on' if view != 'sector' else ''}">總排行</a>
  <a href="/web/screener?mode={mode}&view=sector&cat={cat_filter}"
     class="{'on' if view == 'sector' else ''}">依產業</a>'''}
</div>
<div class="mode-note">{
  ('' if mode == 'radar' else CATEGORY_NOTE.get(cat_filter, ''))}{
  '候選池為電子 90 檔＋傳產 60 檔＋金融 30 檔（各類分別取近 10 日累計買超前段），'
  '每檔用所屬類別的權重評分後合併排名——電子看成長與 PEG，傳產看 PB 與殖利率，金融不評分。'
  if mode != 'radar' else
  '當日法人買超且漲幅 1.5% 以上，涵蓋全部類股。雷達看的是型態與位階，'
  '不給綜合分數——「今天什麼在動」跟「什麼值得抱幾個月」是兩個問題。'}{
  '　產業依「領先群營收年增率」由高至低排列。' if view == 'sector' else ''}<br>
  <span class="source-note">{html.escape(source_note)}</span></div>

<div class="dist">{radar_dist if mode == "radar" else (fin_dist if cat_filter == "金融" else dist_html + cat_html)}<span class="dist-note">{count_note}</span></div>
{controls}
{main_html}
"""
    return respond_page("選股台", body, "screener")


# --- LINE Bot 訊息接收與路由分派 ---
def _line_signature_valid(raw_body, signature):
    """在寫入去重表前先驗證 LINE 簽章，避免偽造請求污染去重資料。"""
    secret = os.environ.get("LINE_CHANNEL_SECRET", "")
    if not secret or not signature:
        return False
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, str(signature).strip())


def _line_event_dedup_key(raw_body, signature):
    """優先使用 LINE webhook event id；舊 payload 則以 body+signature fallback。"""
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        event_ids = []
        for item in payload.get("events") or []:
            if not isinstance(item, dict):
                continue
            value = item.get("webhookEventId") or item.get("eventId")
            if value:
                event_ids.append(str(value).strip())
        if event_ids:
            return "event:" + ",".join(event_ids)
    except Exception:
        pass
    digest = hashlib.sha256(raw_body + b"\\0" + str(signature).encode("utf-8")).hexdigest()
    return "payload:" + digest


def _claim_line_event(event_key):
    """跨 worker 原子領取 webhook；資料庫暫時故障時 fail-open，避免整個 Bot 停擺。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO line_event_dedup (event_id) VALUES (%s) "
            "ON CONFLICT (event_id) DO NOTHING RETURNING event_id",
            (event_key,))
        claimed = cur.fetchone() is not None
        conn.commit()
        cur.close()
        return claimed
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ LINE webhook 去重寫入失敗，採放行處理：{exc}")
        return True
    finally:
        release_db_connection(conn)


_FAST_LINE_EVENT_TTL = 120
_fast_line_event_seen = {}
_fast_line_event_lock = threading.Lock()


def _line_payload_is_menu(raw_body):
    """只判斷純選單文字事件；其他 webhook 仍走資料庫跨 worker 去重。"""
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        events = payload.get("events") or []
        if not events:
            return False
        for item in events:
            message = item.get("message") if isinstance(item, dict) else None
            if not isinstance(message, dict) or message.get("type") != "text":
                return False
            if str(message.get("text", "")).strip().upper() not in {
                    "MENU", "選單", "幫助", "HELP"}:
                return False
        return True
    except Exception:
        return False


def _claim_fast_line_event(event_key):
    """純選單事件的短期進程內去重；避免為靜態選單回覆等待 DB。"""
    now = time.time()
    with _fast_line_event_lock:
        expired = [key for key, seen_at in _fast_line_event_seen.items()
                   if now - seen_at >= _FAST_LINE_EVENT_TTL]
        for key in expired:
            _fast_line_event_seen.pop(key, None)
        if event_key in _fast_line_event_seen:
            return False
        _fast_line_event_seen[event_key] = now
        return True


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    raw_body = request.get_data(cache=True)
    if not _line_signature_valid(raw_body, signature):
        abort(400)
    try:
        event_key = _line_event_dedup_key(raw_body, signature)
        if _line_payload_is_menu(raw_body):
            claimed = _claim_fast_line_event(event_key)
        else:
            claimed = _claim_line_event(event_key)
        if not claimed:
            print(f"ℹ️ 忽略重複 LINE webhook：{event_key[:80]}")
            return "OK"
        handler.handle(raw_body.decode("utf-8"), signature)
    except InvalidSignatureError:
        abort(400)
    except Exception as exc:
        # handler 失敗時回 500，讓 LINE 有機會依 webhook 重試機制再次送達；
        # 已成功處理的事件仍由 dedup 表避免重複執行。
        print(f"❌ LINE webhook 處理失敗：{type(exc).__name__}: {exc}")
        return "Webhook processing failed", 500
    finally:
        _LINE_CHAT.shared = False  # 同一條執行緒接下來會處理別的請求
    return "OK"

@handler.add(FollowEvent)
def handle_follow(event):
    """新用戶加好友：先給選單卡，再用一段文字講清楚這不是投資建議。"""
    user_id = event.source.user_id
    add_user_to_db(user_id)
    notice = TextSendMessage(text=(
        "歡迎！直接打股票代號（例如 2330）就能查。\n\n"
        "使用前請先了解：這裡只整理公開資料，不是投資建議，也不推薦任何個股。"
        "資料可能延遲或有誤，請以官方公告為準；投資有風險，盈虧由你自己承擔。\n\n"
        "你的自選股和持股只用來產生你自己的分析。\n\n"
        "作者：蔡秉軒"))
    try:
        notice.quick_reply = build_quick_reply()
        line_bot_api.reply_message(event.reply_token, [build_menu_flex(_account_for_line(user_id)), notice])
    except Exception as e:
        print(f"❌ 歡迎訊息發送失敗 {user_id}: {e}")


# ============================================================
# LINE V95 UX：版本化自訂 APNG Loading → 背景分析 → 完成結果
# ============================================================
# V95 使用真正可見的自訂 APNG 雷達掃描動畫；資產路徑使用版本號，避免 LINE/CDN 沿用舊版靜態圖。
# 查詢都使用 LINE 官方原生 Loading，完成後優先 Reply 正式結果。
# 官方原生 Loading 不會送出計費訊息；只對真正的重型查詢使用。
_LINE_UX_CONFIG = {
    "quote":       {"emoji": "📊", "name": "個股", "seconds": 30,
                     "accent": "#2F6FD6", "stages": ["抓取即時行情", "分析估值與基本面", "整理法人與新聞"]},
    "positions":   {"emoji": "🩺", "name": "自選", "seconds": 45,
                     "accent": "#2B8A78", "stages": ["讀取你的自選股", "逐檔檢查五大因子", "整理需要注意的標的"]},
    "news":        {"emoji": "📰", "name": "新聞", "seconds": 35,
                     "accent": "#7956C7", "stages": ["整理最新新聞", "篩選個股相關事件", "濃縮成重點摘要"]},
    "premarket":   {"emoji": "🌅", "name": "盤前", "seconds": 45,
                     "accent": "#B78635", "stages": ["掃描美股與總經", "判讀對台股的可能影響", "整理今日盤前重點"]},
    "debrief":     {"emoji": "🌙", "name": "解盤", "seconds": 45,
                     "accent": "#526B91", "stages": ["整理今日大盤", "分析法人與量價", "濃縮盤後重點"]},
    "chips":       {"emoji": "🦸", "name": "籌碼", "seconds": 45,
                     "accent": "#C26A2E", "stages": ["整理三大法人", "追蹤近十日方向", "找出籌碼轉折"]},
    "swing":       {"emoji": "📈", "name": "波段", "seconds": 0,
                     "accent": "#5367B5", "stages": ["讀取名單", "計算賣出價", "整理結果"]},
    "radar":       {"emoji": "🚨", "name": "雷達", "seconds": 0,
                     "accent": "#C34848", "stages": ["掃描即時行情", "檢查量價與突破", "比對法人異常訊號"]},
    "positions_export": {"emoji": "📦", "name": "持股", "seconds": 30,
                          "accent": "#64748B", "stages": ["整理持股資料", "計算目前部位", "準備持股明細"]},
    "etf":         {"emoji": "📦", "name": "ETF", "seconds": 35,
                     "accent": "#3B7A63", "stages": ["讀取 ETF 行情", "整理商品與配息資料", "整理報酬與風險資訊"]},
}
_LINE_ASYNC_JOB_LOCK = threading.Lock()
_LINE_ASYNC_JOBS = {}
_LINE_ASYNC_JOB_TTL = 300
# Render currently runs this service as one 512 MiB instance with one Gunicorn
# worker. Keep expensive LINE reports globally serialized so two different
# users/features cannot multiply their peak memory at the same time. A request
# that cannot enter is answered immediately instead of spawning another daemon.
_LINE_HEAVY_QUERY_SLOT = threading.Lock()
_LINE_LOADING_IMAGE_CACHE = {}
_LINE_LOADING_IMAGE_LOCK = threading.Lock()


def _line_ux_config(feature):
    return _LINE_UX_CONFIG.get(str(feature or ""), {
        "emoji": "⏳", "name": "查詢", "seconds": 30,
        "accent": "#356B91", "stages": ["準備資料", "分析中", "整理結果"]})


def _line_job_key(user_id):
    return str(user_id or "").strip()


def _line_async_claim(user_id, feature):
    """同一使用者同時只允許一個重型 LINE 查詢，避免狂點造成重複抓資料。"""
    key = _line_job_key(user_id)
    now = time.time()
    with _LINE_ASYNC_JOB_LOCK:
        stale = [k for k, v in _LINE_ASYNC_JOBS.items()
                 if now - float(v.get("started_at", 0)) > _LINE_ASYNC_JOB_TTL]
        for k in stale:
            _LINE_ASYNC_JOBS.pop(k, None)
        old = _LINE_ASYNC_JOBS.get(key)
        if old and old.get("running"):
            return False
        _LINE_ASYNC_JOBS[key] = {
            "running": True, "feature": str(feature or ""), "started_at": now}
        return True


def _line_async_release(user_id):
    with _LINE_ASYNC_JOB_LOCK:
        _LINE_ASYNC_JOBS.pop(_line_job_key(user_id), None)


def _line_async_active_feature(user_id):
    """Return the feature already running for this user, if any."""
    with _LINE_ASYNC_JOB_LOCK:
        item = _LINE_ASYNC_JOBS.get(_line_job_key(user_id)) or {}
        return str(item.get("feature") or "") if item.get("running") else ""


def _png_chunk(kind, payload):
    raw = kind + payload
    return struct.pack(">I", len(payload)) + raw + struct.pack(">I", zlib.crc32(raw) & 0xffffffff)


def _circle(px, py, cx, cy, r, rgba):
    rr = r * r
    x0, x1 = max(0, int(cx-r)), min(len(px[0])-1, int(cx+r))
    y0, y1 = max(0, int(cy-r)), min(len(px)-1, int(cy+r))
    for y in range(y0, y1+1):
        dy = y-cy
        for x in range(x0, x1+1):
            dx = x-cx
            if dx*dx + dy*dy <= rr:
                px[y][x] = rgba


def _rect(px, x0, y0, x1, y1, rgba):
    x0, x1 = max(0, int(x0)), min(len(px[0])-1, int(x1))
    y0, y1 = max(0, int(y0)), min(len(px)-1, int(y1))
    for y in range(y0, y1+1):
        row = px[y]
        for x in range(x0, x1+1):
            row[x] = rgba



def _make_line_stage_dot_apng(feature, stage_index):
    """小型進度點：三個點以錯開相位呼吸，避免永遠像靜態 ●○○。"""
    cfg = _line_ux_config(feature)
    hx = cfg.get("accent", "#356B91").lstrip("#")
    try:
        ar, ag, ab = int(hx[0:2],16), int(hx[2:4],16), int(hx[4:6],16)
    except Exception:
        ar, ag, ab = 53,107,145
    W=H=30; frames=24
    out=[b"\x89PNG\r\n\x1a\n", _png_chunk(b"IHDR",struct.pack(">IIBBBBB",W,H,8,6,0,0,0)), _png_chunk(b"acTL",struct.pack(">II",frames,0))]
    for i in range(frames):
        px=[[(255,255,255,0) for _ in range(W)] for _ in range(H)]
        # 每個點都有自己的相位；視覺上形成 1→2→3 的連續呼吸。
        phase=((i + int(stage_index)*8) % frames) / frames
        pulse=0.5+0.5*math.sin(2*math.pi*phase)
        radius=4+int(round(1.5*pulse))
        alpha=145+int(100*pulse)
        _circle(px,0,15,15,radius,(ar,ag,ab,alpha))
        raw=bytearray()
        for row in px:
            raw.append(0)
            for r,g,b,a in row: raw += bytes((r,g,b,a))
        comp=zlib.compress(bytes(raw),9)
        seq=0 if i==0 else 2*i-1
        out.append(_png_chunk(b"fcTL",struct.pack(">IIIIIHHBB",seq,W,H,0,0,2,10,0,0)))
        out.append(_png_chunk(b"IDAT",comp) if i==0 else _png_chunk(b"fdAT",struct.pack(">I",2*i)+comp))
    out.append(_png_chunk(b"IEND",b""))
    return b"".join(out)

def _make_line_loading_apng(feature):
    """V99：重新設計的產品級 Loading。

    核心：不是「畫一個圖示讓它轉」，而是讓資料本身產生動畫。
    每個功能使用不同的動作語言；黑馬／雷達不使用 Loading。
    """
    cfg=_line_ux_config(feature)
    hx=cfg.get("accent","#356B91").lstrip("#")
    try: ar,ag,ab=int(hx[0:2],16),int(hx[2:4],16),int(hx[4:6],16)
    except Exception: ar,ag,ab=53,107,145
    W,H,frames=360,150,36
    bg=(249,250,252,255); ink=(39,52,68,225); line=(214,220,228,220)
    accent=(ar,ag,ab,245); faint=(ar,ag,ab,55)
    def blend(c,a): return (c[0],c[1],c[2],max(0,min(255,int(a))))
    def seg(px,a,b,c,w=2):
        x0,y0=a; x1,y1=b; n=max(abs(x1-x0),abs(y1-y0),1)
        for k in range(n+1):
            q=k/n; _circle(px,0,int(x0+(x1-x0)*q),int(y0+(y1-y0)*q),max(1,w//2),c)
    def poly(px,pts,c,w=2):
        for a,b in zip(pts,pts[1:]): seg(px,a,b,c,w)
    def card(px,x0,y0,x1,y1,c=(220,226,233,220),fill=(255,255,255,255)):
        _rect(px,x0+5,y0,x1-5,y1,fill); _rect(px,x0,y0+5,x1,y1-5,fill)
        for x,y in ((x0+5,y0+5),(x1-5,y0+5),(x0+5,y1-5),(x1-5,y1-5)): _circle(px,0,x,y,5,fill)
        seg(px,(x0+5,y0),(x1-5,y0),c,2); seg(px,(x1,y0+5),(x1,y1-5),c,2); seg(px,(x1-5,y1),(x0+5,y1),c,2); seg(px,(x0,y1-5),(x0,y0+5),c,2)
    def dot(px,x,y,r,c): _circle(px,0,x,y,r,c)
    def draw(px,i):
        import math as m
        t=i/(frames-1); phase=t*2*m.pi; pulse=.5+.5*m.sin(phase)
        # 很淡的基準，不再有厚重灰底。
        _rect(px,72,126,288,127,(235,239,243,180))
        if feature=="quote":
            # 個股：K線逐根生成 + 最新價格脈衝
            xs=[92,116,140,164,188,212,236,260,284]; highs=[98,82,92,70,79,58,68,48,60]; lows=[116,108,113,94,103,76,88,67,78]; closes=[108,91,101,78,88,66,76,57,70]
            n=max(1,min(len(xs),2+int(t*(len(xs)-1))))
            for k in range(n):
                c=accent if k==n-1 else (ar,ag,ab,115)
                seg(px,(xs[k],highs[k]),(xs[k],lows[k]),c,2)
                _rect(px,xs[k]-5,min(closes[k],(highs[k]+lows[k])//2),xs[k]+5,max(closes[k],(highs[k]+lows[k])//2),c)
            x=xs[n-1]; y=closes[n-1]; dot(px,x,y,10,blend(accent,45+30*pulse)); dot(px,x,y,3,accent)
        elif feature=="premarket":
            # 盤前：全球資料節點依序醒來，最後匯成台股走勢。
            pts=[(96,78),(180,52),(264,78)]; labels=["US","MACRO","TW"]
            for k,(x,y) in enumerate(pts):
                local=(i-k*8)%frames; p=.5+.5*m.sin(2*m.pi*local/frames)
                dot(px,x,y,13,(235,239,243,230)); dot(px,x,y,7,blend(accent,80+130*p))
                if k>0: seg(px,pts[k-1],(x-13,y),line,2)
            market=[(90,108),(120,101),(150,105),(180,88),(210,94),(240,76),(270,82)]
            n=max(1,min(len(market),2+int(t*(len(market)-1))))
            poly(px,market[:n],accent,3); dot(px,*market[n-1],3,accent)
        elif feature=="debrief":
            # 盤後：四個資料模組依序收斂到今日結論。
            nodes=[(98,56),(98,100),(262,56),(262,100)]; center=(180,78)
            for k,(x,y) in enumerate(nodes):
                active=((i-k*7)%frames)/frames
                a=70+int(150*(.5+.5*m.sin(2*m.pi*active)))
                dot(px,x,y,10,(ar,ag,ab,a)); seg(px,(x+(13 if x<180 else -13),y),center,line,2)
            dot(px,180,78,20,blend(accent,30+30*pulse)); dot(px,180,78,8,accent)
            ring=22+int(4*pulse); dot(px,180,78,ring,blend(accent,35))
        elif feature=="chips":
            # 籌碼：外資／投信／自營三股資金流真正匯入核心。
            sources=[(92,54),(92,78),(92,102)]; c=(190,78)
            for k,(sx,sy) in enumerate(sources):
                seg(px,(sx,sy),(c[0]-18,c[1]),line,2)
                q=((i-k*8)%frames)/frames; x=int(sx+(c[0]-18-sx)*q); y=int(sy+(c[1]-sy)*q)
                dot(px,x,y,5,blend(accent,90)); dot(px,x,y,2,accent)
            dot(px,*c,18,blend(accent,35+25*pulse)); dot(px,*c,9,accent)
        elif feature=="news":
            # 新聞：文章不是滑一條掃描線，而是由多篇逐漸濃縮成一張摘要卡。
            for k,y in enumerate((45,69,93)):
                q=max(0,min(1,(t*3-k)*1.2)); x=76+int(62*q)
                card(px,x,y,x+170,y+19,blend(accent,80 if k else 150),(255,255,255,255))
                _rect(px,x+12,y+6,x+52,y+9,blend(accent,170 if q>0.7 else 80)); _rect(px,x+61,y+7,x+150,y+9,line)
            # 最後一張摘要卡呼吸
            q=max(0,min(1,(t-.58)/.35)); w=int(80*q)
            card(px,140,53,220,97,blend(accent,120),(255,255,255,255)); _rect(px,153,67,153+w,71,accent); _rect(px,153,79,205,82,line)
        elif feature=="positions":
            # 健檢：五因子依序打勾，掃描游標由左至右。
            labels=["REV","VAL","IND","FLOW","TECH"]
            for k,x in enumerate((82,126,170,214,258)):
                active=(i//5)%5
                c=accent if k==active else line
                dot(px,x,72,13,blend(c,65 if k!=active else 220));
                if k<active or (k==active and i%5>=3):
                    seg(px,(x-5,72),(x-1,77),accent,2); seg(px,(x-1,77),(x+6,66),accent,2)
                _rect(px,x-14,96,x+14,98,blend(accent,110 if k==active else 45))
        elif feature=="turning":
            # 轉折：兩條趨勢線交會，交點脈衝。
            a=[(86,105),(120,98),(150,90),(180,78),(210,66),(242,58),(274,51)]
            b=[(86,54),(120,62),(150,70),(180,78),(210,88),(242,96),(274,103)]
            poly(px,a,line,2); poly(px,b,line,2); poly(px,a[:max(2,2+int(t*5))],accent,3); poly(px,b[:max(2,2+int(t*5))],accent,3)
            dot(px,180,78,10,blend(accent,40+35*pulse)); dot(px,180,78,3,accent)
        elif feature=="etf":
            # ETF：三張基金資訊卡從後往前聚焦到中間。
            for k,(x,y) in enumerate(((86,57),(145,45),(204,57))):
                q=.5+.5*m.sin(phase+k*2.1); shift=int(5*q)
                card(px,x+shift,y,x+54+shift,y+42,blend(accent,90 if k!=1 else 180),(255,255,255,255))
                _rect(px,x+12+shift,y+12,x+34+shift,y+15,blend(accent,180 if k==1 else 90)); _rect(px,x+12+shift,y+23,x+43+shift,y+25,line)
            dot(px,172,107,3,accent)
        elif feature=="positions_export":
            # 持股：一頁組合報告由底部浮起，內容逐行生成。
            q=(.5+.5*m.sin(phase)); y=int(37+5*(1-q)); card(px,122,y,238,y+78,blend(accent,130),(255,255,255,255))
            _rect(px,140,y+16,192,y+19,blend(accent,180))
            for k,w in enumerate((72,52,66,44)): _rect(px,140,y+29+k*9,140+w,y+31+k*9,line)
        else:
            _rect(px,90,83,270,85,line); x=90+int(180*t); _rect(px,90,83,x,85,accent); dot(px,x,84,4,accent)
    out=[b"\x89PNG\r\n\x1a\n",_png_chunk(b"IHDR",struct.pack(">IIBBBBB",W,H,8,6,0,0,0)),_png_chunk(b"acTL",struct.pack(">II",frames,0))]
    for i in range(frames):
        px=[[(255,255,255,255) for _ in range(W)] for _ in range(H)]; draw(px,i)
        raw=bytearray()
        for row in px:
            raw.append(0)
            for r,g,b,a in row: raw+=bytes((r,g,b,a))
        comp=zlib.compress(bytes(raw),9); seq=0 if i==0 else 2*i-1
        out.append(_png_chunk(b"fcTL",struct.pack(">IIIIIHHBB",seq,W,H,0,0,2,10,0,0)))
        out.append(_png_chunk(b"IDAT",comp) if i==0 else _png_chunk(b"fdAT",struct.pack(">I",2*i)+comp))
    out.append(_png_chunk(b"IEND",b"")); return b"".join(out)

@app.route("/line-assets/loading-v99/<feature>/stage-<int:stage_index>.png", methods=["GET"])
def line_stage_dot_asset(feature, stage_index):
    """LINE 階段進度點：每一個點本身都是 APNG，依序呼吸而非永遠停在第一點。"""
    feature = str(feature or "").strip().lower()
    if feature not in _LINE_UX_CONFIG or stage_index not in (0, 1, 2):
        abort(404)
    key = f"stage:{feature}:{stage_index}"
    with _LINE_LOADING_IMAGE_LOCK:
        data = _LINE_LOADING_IMAGE_CACHE.get(key)
        if data is None:
            data = _make_line_stage_dot_apng(feature, stage_index)
            _LINE_LOADING_IMAGE_CACHE[key] = data
    return app.response_class(data, mimetype="image/png", headers={"Cache-Control":"no-cache, no-store, must-revalidate", "Pragma":"no-cache", "Expires":"0"})


@app.route("/line-assets/loading-v99/<feature>.png", methods=["GET"])
def line_loading_asset_v98(feature):
    """V99 主動畫資產；版本化 URL 避免 LINE 快取舊版。"""
    feature = str(feature or "").strip().lower()
    if feature not in _LINE_UX_CONFIG:
        abort(404)
    with _LINE_LOADING_IMAGE_LOCK:
        data = _LINE_LOADING_IMAGE_CACHE.get(f"main:{feature}")
        if data is None:
            data = _make_line_loading_apng(feature)
            _LINE_LOADING_IMAGE_CACHE[f"main:{feature}"] = data
    return app.response_class(data, mimetype="image/png", headers={"Cache-Control":"no-cache, no-store, must-revalidate", "Pragma":"no-cache", "Expires":"0"})


@app.route("/line-assets/loading-v97/<feature>.png", methods=["GET"])
def line_loading_asset(feature):
    """LINE 自製載入動畫資產；V97 使用版本化 URL，避免舊版圖片快取。"""
    feature = str(feature or "").strip().lower()
    if feature not in _LINE_UX_CONFIG:
        abort(404)
    with _LINE_LOADING_IMAGE_LOCK:
        data = _LINE_LOADING_IMAGE_CACHE.get(feature)
        if data is None:
            data = _make_line_loading_apng(feature)
            _LINE_LOADING_IMAGE_CACHE[feature] = data
    return app.response_class(data, mimetype="image/png", headers={"Cache-Control":"no-cache, no-store, must-revalidate", "Pragma":"no-cache", "Expires":"0"})


def _line_async_normalize_result(result):
    if isinstance(result, (TextSendMessage, FlexSendMessage)):
        return result
    if isinstance(result, (list, tuple)):
        normalized = []
        for item in result:
            if isinstance(item, (TextSendMessage, FlexSendMessage)):
                normalized.append(item)
            elif item is not None:
                normalized.append(TextSendMessage(text=str(item)))
        return normalized or [TextSendMessage(text="目前沒有可用結果，請稍後再試。")]
    if result is None:
        return TextSendMessage(text="目前沒有可用結果，請稍後再試。")
    return TextSendMessage(text=str(result))


def _line_async_query(user_id, feature, build_fn, reply_token, base_url=None,
                      quick_reply_builder=None):
    """先用 LINE 原生 Loading（不傳送訊息），完成後優先使用 Reply API。

    Reply Token 只能使用一次且須在 webhook 收到後一分鐘內使用。
    舊版先用 Reply Token 傳送自訂 Loading Flex，導致正式結果只能改走
    Push API，查詢功能因此受到月推播額度影響。新版改用獨立的
    /v2/bot/chat/loading/start 顯示原生動畫，保留 Reply Token 給分析結果。
    """
    cfg = _line_ux_config(feature)
    if not _line_async_claim(user_id, feature):
        active_feature = _line_async_active_feature(user_id)
        active_cfg = _line_ux_config(active_feature or feature)
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(
                    text=(f"{active_cfg['emoji']} {active_cfg['name']}分析仍在處理中，"
                          f"目前這次「{cfg['name']}」查詢尚未開始；完成後再輸入即可。"),
                    quick_reply=build_quick_reply()))
        except Exception as exc:
            print(f"⚠️ LINE 重複查詢回覆失敗 {user_id}: {exc}")
        return False

    # This Render service has a single 512 MiB instance. Per-user deduplication
    # alone still lets different users/features build large reports together.
    # Admit one expensive LINE report at a time and explicitly reject overflow.
    if not _LINE_HEAVY_QUERY_SLOT.acquire(blocking=False):
        _line_async_release(user_id)
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(
                    text="📊 目前另一份分析正在整理，為避免服務中斷，請稍候再輸入一次。",
                    quick_reply=build_quick_reply()))
            print(f"⏳ LINE 查詢因全域記憶體保護暫緩 {user_id} {cfg['name']}")
        except Exception as exc:
            print(f"⚠️ LINE 忙碌提示送出失敗 {user_id} {cfg['name']}: {type(exc).__name__}: {exc}")
        return False

    # 官方 Loading API 不會消耗 Reply Token，也不會送出一則計費訊息。
    # 即使 Loading API 暫時失敗，也不能中斷正式分析與結果回覆。
    # 設為官方允許的最長 60 秒，讓較慢的持股／個股分析期間 Loading 不會太早消失。
    loading_seconds = 60
    # 先快速嘗試原生 Loading，避免網路重試讓 LINE webhook 卡住；若 API 沒啟動，
    # 立刻用 Reply Token 顯示文字收件回饋，完成結果改由 Push 傳回。
    loading_ok = start_loading_animation(
        user_id, loading_seconds, max_attempts=1, timeout=(1.2, 1.8))
    reply_token_used = False
    if not loading_ok:
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(
                    text=f"⏳ 已收到「{cfg['name']}」查詢，正在整理資料；完成後會在這裡自動回覆。",
                    quick_reply=build_quick_reply()))
            reply_token_used = True
            print(f"📩 LINE Loading 未啟動，已先回覆收件狀態：{user_id} / {cfg['name']}")
        except Exception as ack_exc:
            print(f"⚠️ LINE 收件狀態回覆失敗，保留 Reply Token 給結果：{user_id} / {cfg['name']} / {type(ack_exc).__name__}")

    # LINE 原生 Loading 單次最多顯示 60 秒。遇到冷資料查詢時定期延長，
    # 讓使用者不會在分析尚未完成時看著動畫消失；這不會送出額外訊息。
    loading_stop = threading.Event()
    loading_heartbeat = None
    if loading_ok:
        def _keep_loading_visible():
            while not loading_stop.wait(45):
                if not start_loading_animation(user_id, loading_seconds):
                    print(f"⚠️ LINE Loading 延長失敗：{user_id} / {cfg['name']}")
        try:
            loading_heartbeat = threading.Thread(
                target=_keep_loading_visible,
                name=f"line-loading-{feature}", daemon=True)
            loading_heartbeat.start()
        except Exception as exc:
            print(f"⚠️ LINE Loading 延長執行緒啟動失敗：{user_id} / {cfg['name']}: {exc}")

    def _send_final_messages(messages):
        """最多五則使用同一個 Reply Token；超出部分才使用 Push。"""
        normalized = list(messages or [])
        if not normalized:
            normalized = [TextSendMessage(text="目前沒有可用結果，請稍後再試。")]
        for message in normalized:
            try:
                message.quick_reply = (quick_reply_builder() if quick_reply_builder else build_quick_reply())
            except Exception:
                pass

        reply_batch = normalized[:5]
        push_batch = normalized[5:]
        if reply_token_used:
            reply_exc = RuntimeError("Reply Token 已用於收件狀態")
        else:
            reply_exc = None
        if reply_exc is None:
            try:
                line_bot_api.reply_message(reply_token, reply_batch)
                print(f"📩 LINE 背景查詢使用 Reply 回傳 {user_id} {cfg['name']}（{len(reply_batch)} 則）")
            except Exception as exc:
                reply_exc = exc
        if reply_exc is not None:
            print(f"⚠️ LINE Reply 回傳失敗，改用 Push 備援 {user_id} {cfg['name']}: {type(reply_exc).__name__}: {reply_exc}")
            # 僅在 Reply API 失敗時才退回 Push；正常主動查詢不再固定消耗 Push 額度。
            for index, message in enumerate(reply_batch, 1):
                _push_line_with_retry(user_id, message, reply=True)
                print(f"📤 LINE Push 備援送出 {user_id} {cfg['name']} {index}/{len(reply_batch)}")

        # LINE 單次 Reply 最多五則；超出的結果保留原有 Push 傳送能力。
        for index, message in enumerate(push_batch, 1):
            try:
                _push_line_with_retry(user_id, message, reply=True)
                print(f"📤 LINE 超量分段 Push 送出 {user_id} {cfg['name']} {index}/{len(push_batch)}")
            except Exception as push_exc:
                # 前五則已成功 Reply；額外分段失敗只記錄，不再補發錯誤訊息造成重複通知。
                print(f"❌ LINE 額外分段 Push 失敗 {user_id} {cfg['name']} {index}/{len(push_batch)}: {push_exc}")
                break

    shared = getattr(_LINE_CHAT, "shared", False)

    def worker():
        t0 = time.time()
        _LINE_CHAT.shared = shared  # 換了執行緒要重新記住是不是群組
        try:
            result = build_fn()
            outbound = _line_async_normalize_result(result)
            outbound_messages = outbound if isinstance(outbound, list) else [outbound]
            _send_final_messages(outbound_messages)
            print(f"✅ LINE 背景查詢完成 {user_id} {cfg['name']}（{time.time()-t0:.1f}s，訊息數={len(outbound_messages)}，NativeLoading={'有' if loading_ok else '無'}）")
        except Exception as exc:
            print(f"❌ LINE 背景查詢失敗 {user_id} {cfg['name']}: {type(exc).__name__}: {exc}")
            error_message = TextSendMessage(
                text=(f"{cfg['emoji']} 【{cfg['name']}】\n\n"
                      "這次資料整理沒有完成，可能是外部資料源暫時延遲。\n"
                      "請稍後再試一次；如果連續失敗，再告訴我。"),
                quick_reply=build_quick_reply())
            try:
                # 若已先回覆收件提示，Reply Token 已消耗，錯誤狀態直接 Push。
                if reply_token_used:
                    raise RuntimeError("Reply Token 已用於收件狀態")
                line_bot_api.reply_message(reply_token, error_message)
            except Exception as reply_exc:
                print(f"⚠️ LINE 錯誤通知改用 Push 備援 {user_id}: {reply_exc}")
                try:
                    _push_line_with_retry(user_id, error_message, reply=True)
                except Exception as push_exc:
                    print(f"❌ LINE 背景查詢失敗通知也送不出去 {user_id}: {push_exc}")
        finally:
            loading_stop.set()
            _line_async_release(user_id)
            _LINE_HEAVY_QUERY_SLOT.release()

    try:
        threading.Thread(
            target=worker,
            name=f"line-query-{feature}",
            daemon=True).start()
        return True
    except Exception as exc:
        loading_stop.set()
        _line_async_release(user_id)
        _LINE_HEAVY_QUERY_SLOT.release()
        print(f"❌ LINE 背景查詢執行緒啟動失敗 {user_id}: {exc}")
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(text=f"{cfg['emoji']} {cfg['name']}暫時無法啟動，請稍後再試。"))
        except Exception as reply_exc:
            print(f"❌ LINE 啟動失敗通知送出失敗 {user_id}: {reply_exc}")
        return False


def _line_fugle_holdings_quotes(user_id, codes):
    """Read only the requesting owner's recent, same-day private collector rows."""
    service = _fugle_background_service
    if service is None or not service.enabled_for(user_id):
        return {}
    try:
        from fugle_live import normalize_quotes
        now = taiwan_now()
        snapshot = service.read(user_id) or {}
        allowed = set(codes)
        raw = [row for code, row in (snapshot.get("quotes") or {}).items()
               if code in allowed]
        quotes = normalize_quotes(raw, allowed, now,
            max_observation_age=86400 if _taiwan_post_close(now) else 180)
        for quote in quotes.values():
            quote["source"] = "富果伺服器背景行情"
        return quotes
    except Exception as exc:
        print("⚠️ LINE 富果行情讀取失敗：%s" % type(exc).__name__, flush=True)
        return {}


# Verify the actual account mapping without logging account IDs or credentials.
try:
    from line_portfolio_sharing import SharingSettings as _LineSharingSettings
    _line_sharing_ready = bool(_LineSharingSettings(get_db_connection, release_db_connection, os.environ).owner())
    print("LINE具名持股分享：" + ("公開查詢擁有者已確認" if _line_sharing_ready else "缺少明確擁有者"), flush=True)
except Exception as _sharing_config_error:
    print("LINE具名持股分享設定檢查未完成：" + type(_sharing_config_error).__name__, flush=True)


def _line_shared_owner_portfolio_flex(url=None):
    """公開的持股卡。url 是「查的人」自己的登入連結，絕不能用持股主人的。"""
    from line_portfolio_sharing import SharingSettings
    owner = SharingSettings(get_db_connection, release_db_connection, os.environ).owner()
    if not owner:
        return TextSendMessage(text="秉軒的持股暫時無法讀取，請稍後再試。")
    # Everyone receives the same owner's public report. Never use requester ID
    # to select the portfolio; private web / trading access stays unchanged.
    return _line_public_portfolio(owner, url)


def _reply_taiex_line_card(event, payload):
    if payload.get("type") == "flex":
        outbound = FlexSendMessage(alt_text=payload["altText"], contents=payload["contents"])
    else:
        outbound = TextSendMessage(text=payload["text"])
    line_bot_api.reply_message(event.reply_token, outbound)


def _taiex_admin_line_action(event, data):
    try:
        return taiex_line_admin_action(
            event.source.user_id, getattr(event.source, "type", ""), data,
            is_admin=is_admin, users=lambda: _admin_user_rows(status="all", limit=500, offset=0),
            service=_taiex_reduction_service(),
            queue_check=lambda: run_in_background("大盤加減碼提醒", _run_taiex_reduction_alerts))
    except Exception as exc:
        print("LINE月線管理未確認：" + type(exc).__name__, flush=True)
        return {"type": "text", "text": "操作結果未確認，請重新開啟「名單」查看狀態；測試重試使用同一紀錄防止重複。"}


@handler.add(PostbackEvent)
def handle_taiex_admin_postback(event):
    data = str(event.postback.data or "")
    if data.startswith("tr=1&"):
        _reply_taiex_line_card(event, _taiex_admin_line_action(event, data))
    elif data.startswith("lk="):
        _handle_line_link_postback(event, data)


def _line_link_reply(event, text):
    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=text))


def _line_link_account_summary(cur, account):
    """確認卡上用來認出帳號的資訊：遮罩 Email、持股與自選檔數（不含金額）。"""
    cur.execute("SELECT email FROM user_auth_identities WHERE user_id = %s AND email IS NOT NULL "
                "ORDER BY created_at LIMIT 1", (account,))
    row = cur.fetchone()
    email = _line_link.mask_email(row[0] if row else "")
    cur.execute("SELECT COUNT(DISTINCT code) FROM positions WHERE user_id = %s AND shares > 0", (account,))
    holdings = int((cur.fetchone() or [0])[0] or 0)
    cur.execute("SELECT COUNT(*) FROM watchlists WHERE user_id = %s", (account,))
    watch = int((cur.fetchone() or [0])[0] or 0)
    return email, holdings, watch


def _line_link_confirm_card(code, email, holdings, watch):
    return _line_card("確認綁定台股 BOT 帳號", line_cards.message(
        "綁定帳號", email or "沒有 Email 的帳號", [f"持股 {holdings} 檔，自選 {watch} 檔", "綁定後提醒會送到這個 LINE"],
        [line_cards.postback("確認綁定", f"lk=ok&c={code}"), line_cards.postback("不是我，取消", f"lk=no&c={code}", "secondary")]))


def _handle_line_link_text(event, line_uid, text):
    """LINE 端的「綁定 123456」與「解除綁定」。有處理就回傳 True。"""
    if getattr(event.source, "type", "user") != "user":
        return False
    code = _line_link.parse_bind_text(text)
    if code:
        if _LINE_LINK_FAILS.locked(line_uid):
            _line_link_reply(event, _line_link.MESSAGES[_line_link.LOCKED])
            return True
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            result, account = _line_link.claim(cur, code, line_uid, taiwan_now())
            summary = _line_link_account_summary(cur, account) if result == _line_link.OK else None
            conn.commit()
            cur.close()
        except Exception as exc:
            conn.rollback()
            print(f"❌ LINE 綁定碼處理失敗：{type(exc).__name__}", flush=True)
            _line_link_reply(event, "綁定暫時失敗，請稍後再試。")
            return True
        finally:
            release_db_connection(conn)
        if result == _line_link.BAD_CODE:
            _LINE_LINK_FAILS.fail(line_uid)
        if result != _line_link.OK:
            _line_link_reply(event, _line_link.MESSAGES.get(result, "綁定沒有成功，請稍後再試。"))
            return True
        _LINE_LINK_FAILS.clear(line_uid)
        line_bot_api.reply_message(event.reply_token, _line_link_confirm_card(code, *summary))
        return True
    if _line_link.is_unbind_text(text):
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            account = _line_link.unlink_line(cur, line_uid)
            conn.commit()
            cur.close()
        except Exception as exc:
            conn.rollback()
            print(f"❌ LINE 解除綁定失敗：{type(exc).__name__}", flush=True)
            _line_link_reply(event, "解除綁定暫時失敗，請稍後再試。")
            return True
        finally:
            release_db_connection(conn)
        _line_map_forget()
        if account:
            _line_link_reply(event, "已解除綁定。這個 LINE 不會再收到那個帳號的提醒；帳號的持股、紀錄、自選股都還在，之後可以在 App 設定重新綁定。")
        else:
            _line_link_reply(event, "這個 LINE 沒有綁定其他帳號，不需要解除。")
        return True
    return False


def _handle_line_link_postback(event, data):
    line_uid = str(event.source.user_id or "")
    params = dict(part.split("=", 1) for part in data.split("&") if "=" in part)
    action, code = params.get("lk"), str(params.get("c") or "")
    if not re.fullmatch(r"\d{6}", code):
        return
    now = taiwan_now()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        if action == "no":
            _line_link.cancel(cur, code, line_uid, now)
            conn.commit()
            cur.close()
            _line_link_reply(event, "已取消，這組綁定碼已作廢。如果不是你本人產生的，可以忽略。")
            return
        name = None
        try:
            name = line_bot_api.get_profile(line_uid).display_name
        except Exception:
            name = None
        result, _account = _line_link.confirm(cur, code, line_uid, now, display_name=name)
        conn.commit()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"❌ LINE 綁定確認失敗：{type(exc).__name__}", flush=True)
        _line_link_reply(event, "綁定暫時失敗，請稍後再試。")
        return
    finally:
        release_db_connection(conn)
    _line_map_forget()
    if result == _line_link.OK:
        _line_link_reply(event, "✅ 綁定完成！之後沒開 App 通知的提醒會送到這裡，也可以直接在這裡查自選股。要解除時輸入「解除綁定」或到 App 設定。")
    else:
        _line_link_reply(event, _line_link.MESSAGES.get(result, "綁定沒有成功，請回 App 重新產生綁定碼。"))


@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    line_uid = event.source.user_id
    _LINE_CHAT.shared = getattr(event.source, "type", "user") != "user"
    if _handle_line_link_text(event, line_uid, event.message.text.strip()):
        return
    # 綁定了 Google 帳號的 LINE 就代表那個帳號：查詢、自選、網頁登入都用那個帳號。
    user_id = _account_for_line(line_uid)
    if _admin_console.is_blocked(user_id):
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="這個帳號已被停用，如有疑問請聯絡經營者。"))
        return
    flex_reply = None  # 若為 Flex 訊息（彩色選單），改用這個回覆
    admin_quick_reply = None
    text = event.message.text.strip()
    text_upper = text.upper()
    # 隱藏指令別名：秉軒與「高雄許光漢」都是同一位使用者，
    # 只把不同說法統一成既有指令，不建立第二份資料或改變資料歸屬。
    hidden_command_text = "".join(text.split())
    if hidden_command_text in {"高雄許光漢持股", "高雄許光漢的持股", "秉軒的持股"}:
        text = "秉軒持股"
    elif hidden_command_text in {
        "秉軒的操作日報", "秉軒操作日報",
        "高雄許光漢操作日報", "高雄許光漢的操作日報",
    }:
        # 舊操作日報指令也統一導向合併圖卡，避免使用者要分開查詢。
        text = "秉軒持股"
    text_upper = text.upper()
    pure_code = normalize_code(text)  # 保留主動式ETF的英文尾碼，如 00981A

    if text in ("產業地圖", "產業排行", "產業轉強", "產業轉弱", "概念股") or text.startswith("概念股 ") or (text.startswith("#") and len(text) <= 65):
        allowed, _ = rate_limit_ok(user_id, "normal")
        if allowed:
            reply = _line_try("產業地圖", lambda: build_line_industry_message(user_id, text, request.url_root.rstrip("/"))) or TextSendMessage(text="產業地圖暫時讀不到，請稍後再試。")
        else:
            reply = TextSendMessage(text="查太快了，請稍後再試。")
        reply.quick_reply = build_quick_reply()
        line_bot_api.reply_message(event.reply_token, reply)
        return

    if text in ("名單", "使用者名單", "使用者", "VIP", "月線提醒管理", "月線提醒測試", "名單詳情"):
        if text == "名單詳情" and is_admin(user_id) and getattr(event.source, "type", "") == "user":
            payload = {"type": "text", "text": build_admin_user_list_report(status="all", limit=10)}
        else:
            action = "test" if text == "月線提醒測試" else "list"
            payload = _taiex_admin_line_action(event, "tr=1&action=" + action)
        _reply_taiex_line_card(event, payload)
        return

    # Explicit per-user opt-in; no automatic broadcast to existing users.
    if text in ("減碼提醒", "減碼提醒開啟", "減碼提醒關閉"):
        try:
            reply = _taiex_reduction_service().command(user_id, text)
        except Exception as exc:
            print("月線提醒設定未確認：" + type(exc).__name__, flush=True)
            reply = "提醒設定未能確認，請稍後輸入「減碼提醒」查看狀態。"
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=reply))
        if text == "減碼提醒開啟":
            run_in_background("大盤加減碼提醒", _run_taiex_reduction_alerts)
        return

    # 「選單」是純靜態回覆，不應先等待 LINE 個人資料、使用者 upsert
    # 或活動紀錄寫入；否則資料庫池／Supabase 短暫延遲就會讓使用者
    # 看到訊息已送出，卻要按第二、第三次才收到選單。
    # 先回覆，再把非必要的紀錄放到背景執行緒，維持快速且不改變功能。
    if text_upper in ["MENU", "選單", "幫助", "HELP"]:
        allowed, wait = rate_limit_ok(user_id, "normal")
        if not allowed:
            line_bot_api.reply_message(event.reply_token, TextSendMessage(
                text=f"⏳ 選單請稍等 {wait} 秒再試。", quick_reply=build_quick_reply()))
            return
        try:
            menu_reply = build_menu_flex(user_id, request.url_root.rstrip("/"))
            menu_reply.quick_reply = build_quick_reply()
            line_bot_api.reply_message(event.reply_token, menu_reply)
        except Exception as exc:
            print(f"❌ 選單快速回覆失敗 {user_id}: {type(exc).__name__}: {exc}")
            try:
                line_bot_api.reply_message(
                    event.reply_token,
                    TextSendMessage(text="選單載入失敗，請稍後再試。", quick_reply=build_quick_reply()))
            except Exception as fallback_exc:
                print(f"❌ 選單 fallback 回覆失敗 {user_id}: {fallback_exc}")
            return

        def _record_menu_activity():
            try:
                add_user_to_db(user_id)
                record_activity(user_id, "more", action="message", source="line")
            except Exception as exc:
                print(f"⚠️ 選單背景紀錄失敗 {user_id}: {exc}")

        try:
            threading.Thread(target=_record_menu_activity, daemon=True).start()
        except Exception as exc:
            print(f"⚠️ 選單背景紀錄執行緒啟動失敗 {user_id}: {exc}")
        return

    # 隱藏指令要先回覆，避免資料庫 upsert 或一般限流流程失敗時，
    # 使用者只看到自己送出的訊息、機器人卻完全沒有回覆。
    if text == "公開我的持股":
        if not is_admin(user_id) or getattr(event.source, "type", "") != "user":
            message = "此分享指令限管理員本人於機器人一對一對話設定。"
        else:
            try:
                from line_portfolio_sharing import SharingSettings
                ok = SharingSettings(get_db_connection, release_db_connection, os.environ).enable(user_id)
                message = ("已開啟你的持股分享。其他人輸入「秉軒的持股」即可查看配置比例、今日漲跌與操作日報；不含實際股數、成本、資產金額或操作權限。"
                           if ok else "分享已綁定其他管理員，沒有變更帳號。")
            except Exception:
                message = "分享設定未能確認，請稍後再試；不會改動持股。"
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=message))
        return

    if _LINE_CHAT.shared and text_upper in ("網頁", "WEB", "網頁版", "產生登入網址", "登入網址", "LOGIN URL", "顯示登入網址", "顯示網址",
                                            "選股台", "選股工作台", "工作台"):
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="這個是你自己的登入連結，請到和我的一對一聊天室打。"))
        return

    if text == "秉軒持股":
        line_base_url = public_web_base_url(request.url_root.rstrip("/"))
        # 按鈕用查的人自己的登入連結，不是持股主人的。
        url = _line_feature_web_url(user_id, "home", line_base_url)
        _line_async_query(
            user_id, "positions_export",
            lambda: _line_shared_owner_portfolio_flex(url),
            event.reply_token, line_base_url)
        return


    add_user_to_db(user_id)


    # 濫用防護：耗時指令有較嚴格的上限。擋下時明確告知還要等多久，
    # 而不是靜默忽略——後者會讓人以為機器人壞了而狂點，反而更糟。
    kind = "heavy" if (text in HEAVY_COMMANDS or text in SLOW_COMMANDS) else "normal"
    allowed, wait = rate_limit_ok(user_id, kind)
    if not allowed:
        line_bot_api.reply_message(event.reply_token, TextSendMessage(
            text=(f"⏳ 查詢太頻繁了，請稍等 {wait} 秒再試。\n\n"
                  f"每個指令都要即時抓取行情與財務資料，"
                  f"短時間內重複查詢會影響其他使用者。"),
            quick_reply=build_quick_reply()))
        return

    feature = infer_line_feature(text)
    if feature:
        record_activity(user_id, feature, action="message", source="line")

    # V86：所有真正需要抓行情／新聞／法人／全市場計算的查詢統一走背景。
    # 不在這裡使用 request.url_root 進背景執行緒；先轉成純字串，避免 Flask
    # request context 離開 webhook 後被背景 worker 讀取而出現「查詢沒有完成」。
    line_base_url = public_web_base_url(request.url_root.rstrip("/"))

    # 📱 安裝教學：LINE 只顯示清楚步驟；完整截圖統一放在 Web 教學頁。
    if text in ("安裝教學", "加入主畫面", "手機App", "手機 APP"):
        try:
            install_reply = build_line_install_message(user_id, line_base_url)
            install_reply.quick_reply = build_quick_reply()
            line_bot_api.reply_message(event.reply_token, install_reply)
        except Exception as exc:
            print(f"❌ LINE 安裝教學失敗 {user_id}: {type(exc).__name__}: {exc}")
            try:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="安裝教學暫時打不開，請稍後再試。", quick_reply=build_quick_reply()))
            except Exception:
                pass
        return

    # 📅 行事曆：直接在 LINE 顯示本月台股＋國際重要事件，不跳網頁。
    if text in ("大行事曆", "行事曆", "日曆"):
        try:
            cal_reply = _line_big_calendar_flex(user_id, line_base_url)
            cal_reply.quick_reply = build_quick_reply()
            line_bot_api.reply_message(event.reply_token, cal_reply)
        except Exception as exc:
            print(f"❌ LINE 行事曆失敗 {user_id}: {type(exc).__name__}: {exc}")
            try:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📅 行事曆暫時無法載入，請稍後再試。", quick_reply=build_quick_reply()))
            except Exception:
                pass
        return

    async_feature = None
    async_builder = None

    if text in ("自選", "WATCHLIST", "健檢", "自選健檢"):
        async_feature = "positions"
        async_builder = lambda: build_line_watchlist_message(user_id, line_base_url)
    elif is_etf(pure_code) and 4 <= len(pure_code) <= 7 and len(text) <= 8 and " " not in text:
        async_feature = "etf"
        async_builder = lambda: build_single_etf_report(pure_code, user_id, line_base_url)
    elif 4 <= len(pure_code) <= 7 and len(text) <= 8 and " " not in text:
        # 純股票代號（例如 2308）直接在 LINE 對話回傳個股健檢 Flex 訊息；
        # 網頁完整分析連結只是附加入口，不取代聊天內的分析內容。
        async_feature = "quote"
        async_builder = lambda: build_single_stock_report(pure_code, user_id, line_base_url)
    elif text in ("新聞", "自選新聞"):
        async_feature = "news"
        async_builder = lambda: build_news_digest(user_id, line_base_url)
    elif text in ("盤前", "早安"):
        async_feature = "premarket"
        async_builder = lambda: build_morning_push_message(user_id, line_base_url)
    elif text in ("解盤", "盤後解盤", "盤後"):
        async_feature = "debrief"
        async_builder = lambda: build_market_recap_line_message(user_id, line_base_url)
    elif text in ("籌碼", "籌碼超人", "認養", "轉折", "轉折觀察"):
        async_feature = "chips"
        async_builder = lambda: build_line_chips_message(user_id, line_base_url)
    elif text in ("雷達", "選股", "黑馬"):
        async_feature = "radar"
        async_builder = lambda: build_line_screener_message(user_id, line_base_url)
    elif text in ("波段", "波段名單"):
        async_feature = "swing"
        async_builder = lambda: build_line_swing_message(user_id, line_base_url)
    elif text in ("持股", "庫存", "我的持股"):
        async_feature = "positions_export"
        async_builder = lambda: build_line_holdings_message(user_id, line_base_url)
    elif text in ("匯出持股", "持股匯出"):
        async_feature = "positions_export"
        async_builder = lambda: build_holdings_text(user_id)

    if async_feature and async_builder:
        _line_async_query(user_id, async_feature, async_builder,
                          event.reply_token, line_base_url)
        # 重型查詢已在 _line_async_query 統一啟動 LINE 官方原生 Loading。
        return

    # 非重型／管理流程維持原本同步回覆。

    # 0. 管理指令（只有 ADMIN_USER_ID 本人可用，其他人輸入等同無效指令）
    if is_admin(user_id) and text in ["管理", "管理中心"]:
        reply = build_admin_dashboard_report()
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["使用者名單", "使用者", "名單"]:
        reply = build_admin_user_list_report(status="all", limit=10)
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["今日活躍", "活躍"]:
        reply = build_admin_user_list_report(status="today", limit=10)
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["沉睡使用者", "沉睡"]:
        reply = build_admin_user_list_report(status="dormant", limit=10)
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["功能統計", "使用統計", "統計", "數據"]:
        reply = build_admin_dashboard_report()
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["流失", "可能流失"]:
        reply = build_admin_churn_report()
        admin_quick_reply = build_admin_quick_reply()

    elif text in ["我的ID", "我的id", "MYID"]:
        reply = f"你的 user_id：\n{user_id}"

    elif text in ["選股台", "選股工作台", "工作台"]:
        token = create_web_token(user_id)
        base = request.url_root.rstrip("/")
        if token:
            reply = ("🧰 選股工作台\n\n"
                     "雷達、籌碼、波段與 ETF 會先顯示最近有效紀錄；\n"
                     "開盤期間只局部更新價格，不會重新掃全市場。\n\n"
                     f"{base}/web/workbench?t={token}")
        else:
            reply = "❌ 產生選股工作台連結失敗，請稍後再試。"

    elif text in ["網頁", "WEB", "網頁版"]:
        # 不把一大串個人登入網址印在訊息裡，按按鈕就開；要自己貼網址的打「產生登入網址」。
        flex_reply = build_line_web_message(user_id, line_base_url)
        reply = None

    elif text in ["產生登入網址", "登入網址", "LOGIN URL"]:
        # V122：登入網址一定直接以純文字回傳。
        # 不把「網址是否顯示」綁在 Flex／Clipboard Action 上，避免不同 LINE
        # 版本或 SDK 造成整則訊息送出失敗。網址本身就是可長按複製的完整 URL。
        token = create_web_token(user_id)
        base = request.url_root.rstrip("/")
        if token:
            login_url = f"{base}/web/login?t={token}"
            # V123：只回傳登入網址，不加任何其他文字，方便直接長按／複製。
            reply = login_url
            flex_reply = None
        else:
            reply = "❌ 產生登入網址失敗，請稍後再試。"

    elif text in ["顯示登入網址", "顯示網址"]:
        token = create_web_token(user_id)
        base = request.url_root.rstrip("/")
        if token:
            login_url = f"{base}/web/login?t={token}"
            reply = login_url
        else:
            reply = "❌ 產生登入網址失敗，請稍後再試。"

    elif text in ["登入碼", "驗證碼", "CODE"]:
        reply = "登入碼功能已取消。請輸入「網頁」或「產生登入網址」取得登入連結。"

    elif is_admin(user_id) and text in ["名單", "使用者", "VIP"]:
        reply = build_user_list_report()

    elif is_admin(user_id) and text in ["統計", "數據", "使用統計"]:
        reply = build_usage_stats_report()

    elif is_admin(user_id) and (text.startswith("異常開") or text.startswith("異常關")):
        turn_on = text.startswith("異常開")
        arg = text[3:].strip()
        rows = list_users(); target = None; ambiguous = None
        if arg.isdigit() and 1 <= int(arg) <= len(rows): target = rows[int(arg)-1]
        elif arg:
            matches = [r for r in rows if arg in r[1]]
            if len(matches) == 1: target = matches[0]
            elif len(matches) > 1: ambiguous = "、".join(m[1] for m in matches[:5])
        if target:
            changed = set_push_flags(target[0], anomaly_notify=turn_on)
            if changed:
                reply = (f"{'⚡ 已開啟異常提醒' if turn_on else '▫️ 已關閉異常提醒'}：{target[1]}\n\n" + build_admin_user_list_report(status="all", limit=10))
            else: reply = "❌ 異常提醒設定沒有成功寫入，請稍後再試。"
        elif ambiguous: reply = f"符合「{arg}」的有多人：{ambiguous}\n請改用編號，例如「異常開 3」"
        else: reply = f"找不到「{arg}」。輸入「名單」查看編號。"

    elif is_admin(user_id) and text in ["靜音管理", "管理靜音"]:
        reply = ("🔕 管理使用者靜音時段\n\n"
                 "設定：靜音 使用者編號 開始小時 結束小時\n"
                 "例如：靜音 3 23 07\n\n"
                 "關閉：靜音關 使用者編號\n"
                 "例如：靜音關 3\n\n"
                 "輸入「使用者名單」可查看每位使用者目前的靜音狀態。")

    elif is_admin(user_id) and text in ["異常額度", "每日異常上限"]:
        reply = ("⚡ 管理每位使用者的異常提醒額度\n\n"
                 "先輸入：異常上限 編號\n"
                 "例如：異常上限 3\n"
                 "我會顯示第3位目前額度，並提供 0／3／5／10／20／30／50 則快捷按鈕。\n\n"
                 "也可直接輸入：異常上限 3 10\n"
                 "→ 第 3 位每天最多收到 10 則異常提醒\n\n"
                 "可設定 0～50 則。")
    elif is_admin(user_id) and text.startswith("每日上限"):
        parts = text.split()
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：每日上限 編號 數量\n例如：每日上限 3 10"
        else:
            idx, limit = int(parts[1]), int(parts[2])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif limit > 50:
                reply = "❌ 每日上限最多 50 則。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_daily_limit=limit)
                reply = (f"✅ 已設定 {target[1]}：異常提醒每日上限 {limit} 則"
                         if changed else "❌ 設定失敗，請稍後再試。")
    elif is_admin(user_id) and (text.startswith("異常上限") or text.startswith("異常額度")):
        parts = text.split()
        if len(parts) == 2 and parts[1].isdigit():
            idx = int(parts[1])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            else:
                target = rows[idx-1]
                current = get_anomaly_user_settings(target[0])[0]
                reply = (f"👤 {target[1]}\n"
                         f"目前每日異常上限：{current} 則\n\n"
                         f"請直接點下方數字，或輸入：異常上限 {idx} 數量")
                admin_quick_reply = build_anomaly_limit_quick_reply(idx)
        elif len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：異常上限 編號 數量\n例如：異常上限 3 10（第3位每天最多10則）"
        else:
            idx, limit = int(parts[1]), int(parts[2])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif limit > 50:
                reply = "❌ 每日上限最多 50 則。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_daily_limit=limit)
                reply = (f"✅ 已設定 {target[1]}：異常提醒每日上限 {limit} 則\n\n"
                         + "輸入「使用者名單」可查看全部額度。" if changed else "❌ 設定失敗，請稍後再試。")

    elif is_admin(user_id) and text.startswith("異常冷卻"):
        parts = text.split()
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：異常冷卻 編號 分鐘\n例如：異常冷卻 3 60"
        else:
            idx, minutes = int(parts[1]), int(parts[2])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif minutes > 1440:
                reply = "❌ 冷卻時間最多 1440 分鐘。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_cooldown_minutes=minutes)
                reply = (f"✅ 已設定 {target[1]}：異常提醒冷卻 {minutes} 分鐘" if changed else "❌ 設定失敗，請稍後再試。")

    elif is_admin(user_id) and (text.startswith("S級突破") or text.startswith("S級不突破")):
        turn_on = text.startswith("S級突破")
        parts = text.split()
        if len(parts) != 2 or not parts[1].isdigit():
            reply = "格式：S級突破 編號 或 S級不突破 編號"
        else:
            idx = int(parts[1]); rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_s_bypass_limit=turn_on)
                reply = (f"✅ 已設定 {target[1]}：S級異常{'可突破每日上限' if turn_on else '也受每日上限限制'}" if changed else "❌ 設定失敗，請稍後再試。")

    elif is_admin(user_id) and (text.startswith("開通") or text.startswith("停用")):
        turn_on = text.startswith("開通")
        arg = text[2:].strip()
        rows = list_users()
        target, ambiguous = None, None

        if arg.isdigit() and 1 <= int(arg) <= len(rows):
            target = rows[int(arg) - 1]
        elif arg:
            matches = [r for r in rows if arg in r[1]]
            if len(matches) == 1:
                target = matches[0]
            elif len(matches) > 1:
                ambiguous = "、".join(m[1] for m in matches[:5])

        if target:
            changed = set_push_flags(target[0], notify=turn_on, requested=False)
            if changed:
                reply = (f"{'🔔 已開通' if turn_on else '🔕 已停用'}：{target[1]}\n\n"
                         + build_admin_user_list_report(status="all", limit=10))
            else:
                reply = "❌ 推播設定沒有成功寫入，請稍後再試。\n\n" + build_admin_user_list_report(status="all", limit=10)
        elif ambiguous:
            reply = f"符合「{arg}」的有多人：{ambiguous}\n請改用編號，例如「開通 3」"
        else:
            reply = f"找不到「{arg}」。輸入「名單」查看編號。"

    # 1. 加自選（可同時指定分類，例如「加 2330 長線」）
    elif "加" in text and 4 <= len(pure_code) <= 7:
        tag = normalize_tag(text.replace("加", "").replace(pure_code, "").strip())
        success = add_watchlist_db(user_id, pure_code, tag)
        c_name = stock_display_name(pure_code) or STOCK_NAME_MAP.get(pure_code, pure_code)
        if success:
            flex_reply = build_line_added_message(user_id, pure_code, tag, line_base_url)
            reply = None
        else:
            reply = f"❌ 新增自選失敗，資料庫寫入異常：{pure_code}"

    # 1.5 只改分類，不新增
    elif text.startswith("分類") and 4 <= len(pure_code) <= 7:
        tag = normalize_tag(text.replace("分類", "").replace(pure_code, "").strip())
        if not tag:
            reply = (f"請指定分類，例如「分類 {pure_code} 長線」\n\n"
                     f"可用分類：\n"
                     f"🌱 長線　適合看營收與估值\n"
                     f"⚡ 短線　適合看籌碼與位階\n"
                     f"👀 觀察　還沒進場，先追蹤")
        elif set_watchlist_tag(user_id, pure_code, tag):
            c_name = stock_display_name(pure_code) or pure_code
            reply = f"{TAG_ICONS[tag]} 已將 {pure_code} {c_name} 設為「{tag}」"
        else:
            reply = (f"❌ 自選清單裡沒有 {pure_code}\n"
                     f"先輸入「加 {pure_code} {tag}」新增")

    # 2. 刪自選
    elif "刪" in text and 4 <= len(pure_code) <= 7:
        remove_watchlist_db(user_id, pure_code)
        flex_reply = _line_card(f"已從自選股拿掉 {pure_code}", line_cards.message(
            "自選股", f"已拿掉 {_line_stock_name(pure_code)} {pure_code}", [], [line_cards.say("加回來", f"加 {pure_code}"), line_cards.say("看自選股", "自選")]))
        reply = None

    # 2.75 管理者可直接替指定使用者設定靜音時段
    elif is_admin(user_id) and text.startswith("靜音") and text != "靜音關" and len(text.split()) == 4:
        parts = text.split()
        if not all(x.isdigit() for x in parts[1:]):
            reply = "格式：靜音 使用者編號 開始小時 結束小時\n例如：靜音 3 23 07"
        else:
            idx, start_h, end_h = map(int, parts[1:])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif not (0 <= start_h <= 23 and 0 <= end_h <= 23):
                reply = "❌ 小時請輸入 0～23。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], quiet_hours_enabled=True, quiet_start=start_h, quiet_end=end_h)
                reply = (f"🔕 已設定 {target[1]}：{start_h:02d}:00～{end_h:02d}:00" if changed else "❌ 靜音設定失敗，請稍後再試。")
    elif is_admin(user_id) and text.startswith("靜音關") and len(text.split()) == 2:
        parts = text.split()
        if not parts[1].isdigit():
            reply = "格式：靜音關 使用者編號\n例如：靜音關 3"
        else:
            idx = int(parts[1]); rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], quiet_hours_enabled=False)
                reply = (f"🔔 已關閉 {target[1]} 的靜音時段" if changed else "❌ 靜音設定失敗，請稍後再試。")

    # 2.8 LINE 通知／靜音設定（使用者可自行調整）
    elif text in ["測試通知", "測試推播", "推播測試"]:
        ok, test_reply = send_line_test_notification(user_id)
        reply = test_reply
        if ok:
            flex_reply = build_line_notification_settings(user_id, "測試通知已送出")
    elif text in ["設定", "通知設定", "LINE設定", "LINE 設定"]:
        reply, flex_reply = None, build_line_notification_settings(user_id)
    elif text.startswith("靜音關") or text in ["取消靜音", "關閉靜音"]:
        if set_push_flags(user_id, quiet_hours_enabled=False):
            reply, flex_reply = None, build_line_notification_settings(user_id, "已關閉靜音")
        else:
            reply = "❌ 靜音設定更新失敗，請稍後再試。"
    elif text.startswith("靜音"):
        parts = text.split()
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：靜音 開始小時 結束小時\n例如：靜音 23 07"
        else:
            start_h, end_h = int(parts[1]), int(parts[2])
            if not (0 <= start_h <= 23 and 0 <= end_h <= 23):
                reply = "❌ 小時請輸入 0～23。"
            elif set_push_flags(user_id, quiet_hours_enabled=True, quiet_start=start_h, quiet_end=end_h):
                reply, flex_reply = None, build_line_notification_settings(user_id, f"{start_h:02d}:00 到 {end_h:02d}:00 靜音")
            else:
                reply = "❌ 靜音設定更新失敗，請稍後再試。"

    # 3. 推播開關設定
    elif text in ["推播開", "開啟推播", "訂閱", "申請推播"]:
        # 每日推播為名額制：LINE 免費方案每月僅 200 則主動訊息，
        # 以每人每個交易日 1 則計算，最多只能服務約 9 人，
        # 因此改為申請制，由管理者在後台開通，使用者無法自行啟用。
        if set_requested(user_id, True):
            flex_reply = build_push_request_message(
                user_id, request.url_root.rstrip("/"))
            reply = None
        else:
            reply = "❌ 推播申請沒有成功寫入，請稍後再試。"
    elif text in ["推播關", "關閉推播", "取消訂閱"]:
        # 關閉不需要審核，使用者隨時可以自己退出；同時清掉未處理申請。
        if set_push_flags(user_id, notify=False, requested=False):
            reply, flex_reply = None, build_line_notification_settings(user_id, "已關閉早上盤前")
        else:
            reply = "❌ 推播狀態沒有成功更新，請稍後再試。"

    else:
        # 指令沒對上時直接把選單給他，不要只回一句「請輸入選單」
        flex_reply = build_menu_flex(user_id, line_base_url)
        reply = None

    qr = admin_quick_reply or build_quick_reply()
    if isinstance(flex_reply, list):
        for msg in flex_reply:
            try:
                msg.quick_reply = qr
            except Exception:
                pass
        line_bot_api.reply_message(event.reply_token, flex_reply)
    elif flex_reply is not None:
        flex_reply.quick_reply = qr
        line_bot_api.reply_message(event.reply_token, flex_reply)
    else:
        line_bot_api.reply_message(
            event.reply_token, TextSendMessage(text=reply, quick_reply=qr))

@app.route("/web/api/perf-test", methods=["GET"])
@web_login_required
def web_api_perf_test(uid):
    """Authenticated performance probe. Never returns price values, names, tokens, or SQL data.

    GET /web/api/perf-test                  measures DB ping + positions + cache state
    GET /web/api/perf-test?snapshots=1      additionally times common shared-snapshot reads
    GET /web/api/perf-test?quotes=1         measures normal 3mo quote path (may populate cache)
    GET /web/api/perf-test?refresh=1        forces a fresh quote fetch for up to 25 own holdings
    """
    total_started = time.monotonic()
    request_id = "perf-" + secrets.token_hex(4)
    timings = {}
    errors = []
    _db_diag_set(operation="perf_test", request_id=request_id)
    try:
        # Cheap DB baseline isolates DB connection/check-out latency from a full page render.
        t0 = time.monotonic()
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
            cur.close()
        finally:
            release_db_connection(conn)
        timings["db_ping_ms"] = round((time.monotonic() - t0) * 1000, 1)

        t0 = time.monotonic()
        raw_positions = get_positions(uid)
        positions = merge_positions(raw_positions)
        codes = list(dict.fromkeys(str(p.get("code") or "").strip()
                                   for p in positions if p.get("code")))
        timings["positions_ms"] = round((time.monotonic() - t0) * 1000, 1)

        # Optional DB snapshot micro-benchmark. It reads metadata only and returns timings/hit state,
        # never the stored holdings, payload contents, tokens, or source values.
        snapshot_results = None
        if request.args.get("snapshots") == "1":
            snapshot_results = {}
            for snapshot_key in ("monthly_revenue", "valuation", "stock_info_map", "leaderboard_page"):
                snapshot_started = time.monotonic()
                try:
                    snapshot = _load_shared_data_snapshot(snapshot_key)
                    snapshot_results[snapshot_key] = {
                        "ms": round((time.monotonic() - snapshot_started) * 1000, 1),
                        "hit": bool(snapshot),
                    }
                except Exception as exc:
                    snapshot_results[snapshot_key] = {
                        "ms": round((time.monotonic() - snapshot_started) * 1000, 1),
                        "hit": False, "error": str(exc)[:160],
                    }

        cache_day, cache_session = _realtime_cache_period()
        cache_now = time.time()
        with _realtime_cache_lock:
            cached_codes = [
                code for code in codes
                if (lambda item: item is not None and
                    cache_now - item.get("at", 0) < REALTIME_CACHE_SECONDS)(
                        _realtime_cache.get(f"{code}:3mo:{cache_day}:{cache_session}"))
            ]
        refresh = request.args.get("refresh") == "1"
        run_quotes = refresh or request.args.get("quotes") == "1"
        tested_codes = codes[:25]
        valid_quotes = None
        if run_quotes and tested_codes:
            t0 = time.monotonic()
            try:
                quote_result = get_realtime_stocks_bulk(
                    tested_codes, workers=12, rng="3mo", force_refresh=refresh)
                valid_quotes = sum(1 for value in quote_result.values() if isinstance(value, dict))
            except Exception as exc:
                errors.append("quotes: " + str(exc)[:240])
                valid_quotes = 0
            timings["quotes_3mo_ms"] = round((time.monotonic() - t0) * 1000, 1)

        try:
            pool_in_use = len(getattr(connection_pool, "_used", {}))
        except Exception:
            pool_in_use = None
        try:
            # Render uses Linux; ru_maxrss is KiB. This is process peak RSS, not current RSS.
            peak_memory_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
        except Exception:
            peak_memory_mb = None

        timings["total_ms"] = round((time.monotonic() - total_started) * 1000, 1)
        result = {
            "ok": True,
            "request_id": request_id,
            "server_time": datetime.now(timezone.utc).isoformat(),
            "path": "/web/api/perf-test",
            "timings_ms": timings,
            "shared_snapshot_reads": snapshot_results,
            "holdings": {"count": len(positions), "unique_codes": len(codes)},
            "quote_cache": {
                "range": "3mo", "ttl_seconds": REALTIME_CACHE_SECONDS,
                "cached_before": len(cached_codes), "needed": len(codes),
                "tested_count": len(tested_codes) if run_quotes else 0,
                "valid_results": valid_quotes, "forced_refresh": refresh,
            },
            "db_pool": {"in_use_at_response": pool_in_use, "max": DB_POOL_MAX},
            "process_peak_memory_mb": peak_memory_mb,
            "errors": errors,
            "usage": {
                "baseline": "GET /web/api/perf-test",
                "shared_snapshots": "GET /web/api/perf-test?snapshots=1",
                "normal_quotes": "GET /web/api/perf-test?quotes=1",
                "force_quote_refresh": "GET /web/api/perf-test?refresh=1 (may take several seconds; warms quote cache)",
            },
        }
        print("🔬 PERF_TEST req=%s timings_ms=%s cached=%s/%s refresh=%s" %
              (request_id, timings, len(cached_codes), len(codes), refresh), flush=True)
        return jsonify(result)
    except Exception as exc:
        timings["total_ms"] = round((time.monotonic() - total_started) * 1000, 1)
        print("❌ PERF_TEST req=%s failed after %.0fms: %s" %
              (request_id, timings["total_ms"], exc), flush=True)
        return jsonify({"ok": False, "request_id": request_id,
                        "timings_ms": timings, "error": str(exc)[:240]}), 500
    finally:
        _db_diag_set(operation="-", request_id="-")


# ===== Research-only PIT backtest module (V284) =====
# No changes to production stock selection, ranking, cron or snapshots.
# An audit is always performed before any research-only backtest is allowed.
import datetime as _bt_dt
import calendar as _bt_calendar

_BT_DEFAULTS = {"strategy":"five_factor", "universe":"electronics", "months":12,
                "rebalance":"monthly", "top_n":25, "initial_capital":1000000,
                "weighting":"equal", "commission_rate":0.001425,
                "sell_tax_rate":0.003, "commission_discount":1.0}

def _bt_db_coverage():
    """Read-only metadata audit; do not infer publication timestamps from period."""
    out={"ok":True,"tables":{},"limitations":[],"config":dict(_BT_DEFAULTS)}
    conn=None
    try:
        conn=get_db_connection(); cur=conn.cursor()
        for name,period_col in (("revenue_history","period"),("inst_history","trade_date"),("stock_info",None)):
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s",(name,))
            columns=[r[0] for r in cur.fetchall()]
            if not columns:
                out["tables"][name]={"exists":False};continue
            cur.execute('SELECT COUNT(*), COUNT(DISTINCT code) FROM "'+name+'"')
            count,codes=cur.fetchone()
            info={"exists":True,"rows":int(count),"codes":int(codes),"columns":columns}
            if period_col:
                cur.execute('SELECT MIN("'+period_col+'")::text,MAX("'+period_col+'")::text,COUNT(DISTINCT "'+period_col+'") FROM "'+name+'"')
                a,b,n=cur.fetchone();info.update({"first":a,"last":b,"periods":int(n)})
            out["tables"][name]=info
        cur.close()
    except Exception as exc:
        out["ok"]=False;out["error"]="資料庫稽核失敗："+str(exc)[:180]
    finally:
        if conn is not None:
            try: release_db_connection(conn)
            except Exception: pass
    out["limitations"]=[
        "revenue_history 沒有公告日期或資料實際可取得時間；不可僅依 period 當成當月已知資料。",
        "stock_info 為目前產業分類，沒有歷史成分股/下市股票時可能產生存活者偏誤。",
        "inst_history 有交易日，但需要確認公布可用時間、缺漏日及完整電子股覆蓋率。",
        "尚未確認完整的歷史價格、歷史估值、歷史產業動能與五因子版本化原始訊號。",
        "缺少逐筆 PIT 因子資料及歷史可交易價格前，禁止產生績效數字。"]
    out["ready_for_real_backtest"]=False
    return out

def _bt_simulate_verified_rows(rows, *, top_n=25, initial_capital=1000000,
                               commission_rate=0.001425, sell_tax_rate=0.003,
                               commission_discount=1.0):
    """Pure research simulator. Input must be externally PIT-verified, no production calls.
    rows: monthly list of {decision_date,execution_date,candidates:[{code,score,
    known_at,execution_price}], next_execution_prices:{code:price}}.
    Execution-price rows MUST refer to actual later executable sessions, never decision-day closes.
    This engine deliberately refuses incomplete periods, so it cannot fabricate results.
    """
    if not rows or len(rows)<2: raise ValueError("至少需要兩個已驗證換股期，且須有下一期估值價格")
    cash=float(initial_capital); holdings={}; ledger=[]; equity=[]
    for idx, period in enumerate(rows):
        decision=_bt_dt.date.fromisoformat(period['decision_date'])
        execution=_bt_dt.date.fromisoformat(period['execution_date'])
        if execution<=decision: raise ValueError("成交日必須晚於決策日")
        if idx and decision<=_bt_dt.date.fromisoformat(rows[idx-1]['decision_date']):
            raise ValueError("決策日期必須遞增")
        candidates=period.get('candidates') or []
        if len(candidates)<top_n: raise ValueError("候選股不足 Top N，禁止自動補股")
        seen=set()
        for c in candidates:
            code=str(c['code']);known=_bt_dt.date.fromisoformat(c['known_at'])
            if known>decision:raise ValueError("使用未來資料："+code)
            if code in seen:raise ValueError("重複股票："+code)
            seen.add(code)
            if float(c['execution_price'])<=0:raise ValueError("無效成交價格")
            if len(c.get('factor_scores',{}))!=5:raise ValueError("缺少五因子 PIT 分數")
        selected=sorted(candidates,key=lambda x:(-float(x['score']),str(x['code'])))[:top_n]
        price_map={str(c['code']):float(c['execution_price']) for c in candidates}
        # Existing holdings must have an executable price, including delisted / removed symbols.
        for code in holdings:
            if code not in price_map:raise ValueError("缺少既有持股成交價："+code)
        total=cash+sum(qty*price_map[code] for code,qty in holdings.items())
        target=total/top_n
        targets={str(c['code']):int(target//float(c['execution_price'])) for c in selected}
        # Sells first, then buys; round down to whole shares, preserving cash.
        for code,qty in list(holdings.items()):
            delta=qty-targets.get(code,0)
            if delta>0:
                gross=delta*price_map[code];fee=gross*commission_rate*commission_discount;tax=gross*sell_tax_rate
                cash+=gross-fee-tax;holdings[code]-=delta
                ledger.append({"date":str(execution),"code":code,"side":"sell","shares":delta,"gross":round(gross,2),"fee":round(fee,2),"tax":round(tax,2)})
                if holdings[code]==0:del holdings[code]
        for c in selected:
            code=str(c['code']);want=targets[code]-holdings.get(code,0)
            if want<=0:continue
            price=price_map[code];unit=price*(1+commission_rate*commission_discount)
            qty=min(want,int(cash//unit))
            if qty<=0:continue
            gross=qty*price;fee=gross*commission_rate*commission_discount
            cash-=gross+fee;holdings[code]=holdings.get(code,0)+qty
            ledger.append({"date":str(execution),"code":code,"side":"buy","shares":qty,"gross":round(gross,2),"fee":round(fee,2),"tax":0})
        equity.append({"date":str(execution),"equity":round(cash+sum(qty*price_map[code] for code,qty in holdings.items()),2),"cash":round(cash,2),"holdings":dict(holdings)})
    return {"ok":True,"research_only":True,"equity":equity,"trades":ledger,
            "warning":"僅對外部已驗證 PIT 資料模擬；未含最低手續費、滑價、股利與公司行動，不能視為完整正式績效。"}

@app.route("/web/api/workbench/strategy-lab/backtest/audit")
@web_login_required
def web_strategy_lab_backtest_audit(uid):
    return _workbench_json_response(_bt_db_coverage())

@app.route("/web/api/workbench/strategy-lab/backtest")
@web_login_required
def web_strategy_lab_backtest(uid):
    audit=_bt_db_coverage()
    return _workbench_json_response({"ok":False,"status":"blocked_missing_pit_data",
        "message":"回測已建立研究專用框架，但歷史五因子 point-in-time 資料尚未驗證完整；禁止產生虛構績效。",
        "audit":audit},422)
# ===== End research-only module =====


# Isolated US → Taiwan intelligence feature. Reuses the authenticated site shell
# and existing PostgreSQL/background-job helpers without changing LINE messaging.
def _invalidate_revenue_quality_caches():
    _revenue_cache.update({"data": {}, "period": None, "checked_at": 0})
    with _SHARED_SNAPSHOT_MEMORY_LOCK:
        for key in ("monthly_revenue", "revenue_repair_v2_status"):
            _SHARED_SNAPSHOT_MEMORY_CACHE.pop(key, None)


def _verify_repaired_revenue(data):
    from taiex_job_store import SnapshotStore
    store = SnapshotStore(_taiex_reduction_connect, lambda conn: conn.close())
    valuation = (store.load("valuation", max_age_seconds=30*86400) or {})
    values = valuation.get("payload") or {}
    result = {}
    for code in ("2308", "2383"):
        item = data.get(code) or {}
        growth, pe = item.get("cum_yoy_pct"), (values.get(code) or {}).get("pe")
        result[code] = {"cum_yoy_pct":growth, "mom_pct":item.get("mom_pct"),
            "revenue_score":round(score_from_cum_revenue_growth(growth)*20/40),
            "pe":pe, "valuation_source_date":str(valuation.get("data_date") or ""),
            "valuation_score":score_from_valuation(pe,growth)[0] if pe is not None else None}
    return result


def _short_term_display_quotes(codes, stock_meta, intraday, scan=False):
    suffixes = {}
    for code in codes:
        suffix = short_term_market_suffix(stock_meta[code].get("market"))
        if suffix:
            suffixes[code] = suffix

    now = taiwan_now()
    if intraday:
        options = {"batch_size": 8, "single_recovery_limit": 6} if scan else {}
        quotes = _fetch_twse_mis_quotes(codes, market_suffix=suffixes, force_refresh=True,
                                        cache_result=False, quick_mode=True, **options)
    else:
        quotes = _fetch_official_daily_close_quotes(codes, market_suffix=suffixes, now=now)
    result = {}
    for code, item in quotes.items():
        quote_date = _parse_official_close_trade_date(item.get("close_date"))
        if (quote_date != now.date() or not item.get("close") or
                not item.get("has_live_trade_price") or
                bool(item.get("close_is_final")) == intraday):
            continue
        result[code] = {
            "price": item["close"], "change_pct": item.get("pct"),
            "date": quote_date.isoformat(), "time": item.get("close_time"),
            "final": not intraday, "source": item.get("source"),
        }
        if intraday:
            result[code].update(open=item.get("open"), high=item.get("high"),
                                low=item.get("low"), volume=item.get("volume"))
    return result


from industry_map_store import IndustryStore
from industry_pages import (
    _industry_expected_close, _industry_map_store, _queue_industry_close_retry,
    _record_industry_market_close, _warm_industry_map_in_background,
)


from corporate_actions import _queue_company_events


from watch_tags import _CAUTION_CACHE, _SwingStore, _caution_flags, _position_tags, _tag_bought, _watch_run


def _module_mark(*modules):
    """程式檔內容的指紋：改了算法重新部署就會不同，今天的結果要重算。"""
    digest = hashlib.sha256()
    for module in modules:
        with open(module.__file__, "rb") as source:
            digest.update(source.read())
    return digest.hexdigest()[:12]


from medal_pages import _medal_name_looks


_SWING_JOB = {"at": 0.0, "done": ""}


def _queue_swing_list(now):
    """收盤後更新波段清單；第一次上線每次補幾天，直到 61 天湊齊。"""
    import swing_list
    day = now.date()
    if (now.hour, now.minute) < (15, 30):
        day -= timedelta(days=1)
    for _ in range(20):
        if is_twse_trading_day(day):
            break
        day -= timedelta(days=1)
    key = day.strftime("%Y%m%d")
    if _SWING_JOB["done"] == key or time.time() - _SWING_JOB["at"] < 240:
        return
    if not _background_work_memory_safe(reserve_mb=60, label="波段選股"):
        return
    _SWING_JOB["at"] = time.time()

    def job():
        store = _SwingStore()
        before = store.load(swing_list.STATE_KEY) or {}
        mark = _module_mark(swing_list)
        if before.get("done") == [key, mark]:
            _SWING_JOB["done"] = key  # 今天的已經算好，重新部署不必再讀一次每天的收盤
            return "波段清單 今天已算好"
        told = {(n["day"], n["event_key"]) for n in before.get("news") or []}
        state = swing_list.update(before, now.replace(tzinfo=None), store, requests, is_trading_day=is_twse_trading_day)
        finished = bool(state.get("books") and state.get("applied") == key)
        state["done"] = [key, mark] if finished else None
        store.save(swing_list.STATE_KEY, state)
        _push_swing_news([n for n in state.get("news") or [] if (n["day"], n["event_key"]) not in told])
        if finished:
            _SWING_JOB["done"] = key
        books = state.get("books") or {}
        held = "/".join(str(len(b["holdings"])) for b in books.values())
        return f"波段清單 {state.get('collected')} 天、持有 {held or 0} 檔"

    run_in_background("波段清單", job)


_CAUTION_DONE_KEY = "caution:done"
_CAUTION_JOB = {"at": 0.0, "done": ""}


def _queue_caution():
    """波段把今天的收盤存好後，接著更新避雷標示；第一次要分好幾輪補滿一年股價。"""
    import swing_list
    day = _SWING_JOB["done"]
    if not day or _CAUTION_JOB["done"] == day or time.time() - _CAUTION_JOB["at"] < 240:
        return
    if not _background_work_memory_safe(reserve_mb=60, label="避雷"):
        return
    _CAUTION_JOB["at"] = time.time()

    def job():
        store, mark = _SwingStore(), _module_mark(caution, swing_list)
        finished = store.load(_CAUTION_DONE_KEY) == [day, mark]
        done, note = (True, "避雷 今天已算好") if finished else caution.run(
            store, requests, _revenue_growth, _financial_codes, is_trading_day=is_twse_trading_day)
        if done and not finished:
            store.save(_CAUTION_DONE_KEY, [day, mark])
        if done:
            _CAUTION_JOB["done"] = day
            _CAUTION_CACHE["at"] = 0.0
        return note

    run_in_background("避雷", job)


_MONTHLY_JOB = {"at": 0.0, "done": "", "reminded": ""}


def _queue_monthly_list(now):
    """避雷更新完後，接著走「每月換」今天的帳；選股日要等到晚上才選。"""
    import monthly_list
    day = _CAUTION_JOB["done"]
    if not day or _MONTHLY_JOB["done"] == day or time.time() - _MONTHLY_JOB["at"] < 240:
        return
    if not _background_work_memory_safe(reserve_mb=80, label="每月換"):
        return
    _MONTHLY_JOB["at"] = time.time()

    def job():
        store = _SwingStore()
        before = store.load(monthly_list.STATE_KEY) or {}
        if before.get("done") == day:
            _MONTHLY_JOB["done"] = day
            return "每月換 今天已算好"
        told = {(n["day"], n["event_key"]) for n in before.get("news") or []}
        state, done, note = monthly_list.update(before, now.replace(tzinfo=None), store, requests, is_trading_day=is_twse_trading_day)
        state["done"] = day if done else None
        store.save(monthly_list.STATE_KEY, state)
        _push_monthly_news([n for n in state.get("news") or [] if (n["day"], n["event_key"]) not in told])
        if done:
            _MONTHLY_JOB["done"] = day
        return note

    run_in_background("每月換", job)


def _queue_monthly_reminder(now):
    """選股隔天開盤前再提醒一次要賣要買什麼。"""
    import monthly_list
    today = now.strftime("%Y%m%d")
    if not (8, 30) <= (now.hour, now.minute) < (9, 0) or _MONTHLY_JOB["reminded"] == today or not is_twse_trading_day(now.date()):
        return
    _MONTHLY_JOB["reminded"] = today
    store = _SwingStore()
    state = store.load(monthly_list.STATE_KEY)
    news = monthly_list.pending_news(state)
    if not news or state.get("reminded") == today:
        return
    state["reminded"] = today
    store.save(monthly_list.STATE_KEY, state)
    _push_monthly_news(news, morning=True)


def _revenue_growth(periods):
    """{期別: {代號: 單月年增%}}，讀已存的月營收。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT period, code, yoy_pct FROM revenue_history WHERE period = ANY(%s) AND yoy_pct IS NOT NULL", (periods,))
        out = {}
        for period, code, growth in cur.fetchall():
            out.setdefault(str(period), {})[code] = float(growth)
        conn.rollback()
        cur.close()
        return out
    finally:
        release_db_connection(conn)


def _financial_codes():
    industries = get_industry_map() or {}
    if not industries:
        raise RuntimeError("產業別還沒載入")
    return {code for code in industries if is_financial(code, industries)}


def _swing_flows(codes, days=20):
    """這幾檔近 20 個交易日的法人買賣超（張），由舊到新；讀不到就不畫圖，不擋整頁。"""
    if not codes:
        return {}
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT h.code, h.trade_date, h.foreign_net_lots, h.trust_net_lots, h.dealer_net_lots
            FROM unnest(%s::text[]) AS wanted(code)
            CROSS JOIN LATERAL (
                SELECT * FROM inst_history WHERE code = wanted.code ORDER BY trade_date DESC LIMIT %s
            ) h ORDER BY h.code, h.trade_date""", (codes, days))
        rows = cursor.fetchall()
        conn.rollback()
        cursor.close()
    except Exception as exc:
        print(f"⚠️ 波段清單讀取法人買賣失敗：{type(exc).__name__}", flush=True)
        return {}
    finally:
        if conn is not None:
            release_db_connection(conn)
    flows = {code: [] for code in codes}
    for code, day, *net in rows:
        flows.setdefault(code, []).append((day.strftime("%Y%m%d"), *(v or 0 for v in net)))
    return flows


def _watch_buttons(uid, state, monthly):
    """波段頁每份名單下面的「一鍵匯入自選股」：({檔數: 按鈕}, 每月換的按鈕)。"""
    import watch_groups
    try:
        mine = {group["id"]: group for group in _watch_run(lambda cur: watch_groups.groups(cur, str(uid)))}
    except Exception as exc:
        print(f"⚠️ 自選股群組讀不到：{type(exc).__name__}", flush=True)
        return {}, ""
    return ({size: watch_groups.button("week", size, state, mine.get("week")) for size in watch_groups.SIZES["week"]},
            watch_groups.button("month", watch_groups.SIZES["month"][0], monthly, mine.get("month")))


def _watch_payload(uid):
    """自選股那一面：群組、名次、哪些手上有，加上最近收盤價。"""
    import monthly_list
    import swing_list
    import watch_groups
    store = _SwingStore()
    states = {"week": store.load(swing_list.STATE_KEY), "month": store.load(monthly_list.STATE_KEY)}
    data = _watch_run(lambda cur: watch_groups.view(cur, str(uid), states))
    day, rows = _latest_close_day()
    codes = dict.fromkeys(data["all"] + [code for group in data["groups"] for code in group["come"] + group["leave"]])
    stocks = {}
    for code in codes:
        row = rows.get(code) or {}
        close, change = row.get("close"), row.get("change") or 0
        name = row.get("name") or stock_display_name(code)
        pct = change / (close - change) * 100 if close and close != change else None
        stocks[code] = {"n": short_company_name(name) if name else code, "p": close, "t": pct,
                        "lim": price_limits.state(close, pct, code) if close and pct is not None else ""}
    return {"ok": True, "day": f"{day.month}/{day.day}" if day else "", "stocks": stocks, "csrf": current_web_csrf_token(), **data}


@app.route("/web/api/watch", methods=["GET", "POST"])
@web_login_required
def web_watch_groups(uid):
    """持股頁「自選股」：讀清單、一鍵匯入、管理群組。改完直接回最新的清單。"""
    import monthly_list
    import swing_list
    import watch_groups
    if request.method == "GET":
        return _workbench_json_response(_watch_payload(uid))
    if not valid_web_csrf(uid):
        return jsonify(ok=False, note="安全驗證已過期，請重新整理"), 403
    form, me = request.form, str(uid)
    action, group_id = form.get("action"), str(form.get("id") or "")
    codes = {key: [c for c in dict.fromkeys(form.get(key, "").split(",")) if _STOCK_CODE.fullmatch(c)][:watch_groups.MAX_STOCKS]
             for key in ("put", "drop")}
    made = group_id
    try:
        if action == "import":
            source, size = str(form.get("source") or ""), form.get("size", type=int)
            if source not in watch_groups.NAMES:
                raise watch_groups.Refused("找不到這份名單")
            state = _SwingStore().load(swing_list.STATE_KEY if source == "week" else monthly_list.STATE_KEY)
            made = _watch_run(lambda cur: watch_groups.do_import(cur, me, source, size, state))
        elif action == "save":
            made = _watch_run(lambda cur: watch_groups.do_save(cur, me, group_id, form.get("name"), codes["put"], codes["drop"]))
        elif action == "add":
            code = _resolve_stock_query(str(form.get("q") or "")[:40])
            if not code or not _STOCK_CODE.fullmatch(code):
                raise watch_groups.Refused("找不到這檔，改用股票代號試試")
            _watch_run(lambda cur: watch_groups.do_add(cur, me, group_id, code))
        elif action == "remove":
            _watch_run(lambda cur: watch_groups.do_remove(cur, me, codes["drop"]))
        elif action == "delete":
            _watch_run(lambda cur: watch_groups.do_delete(cur, me, group_id))
            made = ""
        elif action == "newtag":
            made = _watch_run(lambda cur: watch_groups.new_tag(cur, me, form.get("name")))
        elif action == "tag":
            picked, tag = form.get("code", "").split(",")[:watch_groups.MAX_STOCKS], str(form.get("tag") or "")
            if not all(_STOCK_CODE.fullmatch(code) for code in picked):
                return jsonify(ok=False), 400
            _watch_run(lambda cur: [watch_groups.set_tag(cur, me, code, tag) for code in dict.fromkeys(picked)])
            for page in ("positions", "positions-fast"):
                _web_fragment_cache_clear(page, uid)
            return jsonify(ok=True)
        else:
            return jsonify(ok=False), 400
    except watch_groups.Refused as reason:
        return jsonify(ok=False, note=str(reason)), 409
    for page in ("positions", "positions-fast"):
        _web_fragment_cache_clear(page, uid)
    if action == "newtag" or (action == "import" and form.get("brief") == "1"):
        return jsonify(ok=True, id=made)
    return _workbench_json_response({**_watch_payload(uid), "made": made})


@app.get("/web/api/workbench/swing")
@web_login_required
def web_workbench_swing(uid):
    """選股台「波段」分頁：只讀已算好的名單，不在請求裡計算。"""
    import monthly_list
    import swing_list
    import watch_groups
    store = _SwingStore()
    state, monthly = store.load(swing_list.STATE_KEY), store.load(monthly_list.STATE_KEY)
    foots, month_foot = _watch_buttons(uid, state, monthly)
    chart_css = _stock_detail_css().replace("#sp-detail", "#swing-list")
    now, times, until = taiwan_now(), (), None
    if state and state.get("books"):
        times, until = swing_list.schedule(state, now.replace(tzinfo=None), is_twse_trading_day)
        until = max(int((until - now.replace(tzinfo=None)).total_seconds()), 60)
    return _workbench_json_response({"ok": True, "fresh_seconds": until or 120, "html": f"<style>{chart_css}</style>"
                                    + swing_list.render_page_body(
                                        state, times, monthly_list.render_panel(monthly, now.date(), is_twse_trading_day, month_foot),
                                        monthly_list.CSS + watch_groups.BUTTON_CSS, foots)})


@app.get("/web/api/workbench/swing-flow")
@web_login_required
def web_workbench_swing_flow(uid):
    """點開一檔才讀的法人近 20 天買賣超。"""
    import swing_list
    code = str(request.args.get("code") or "")
    if not re.fullmatch(r"\d{4}", code):
        return jsonify(ok=False), 400
    rows = _swing_flows([code]).get(code)
    if rows is None:
        return jsonify(ok=False), 503
    return _workbench_json_response({"ok": True, "html": swing_list.flow_card(rows)})


from short_term import create_blueprint as create_short_term_blueprint, market_suffix as short_term_market_suffix
_short_term_service = None
app.register_blueprint(create_short_term_blueprint(
    login=web_login_required, service=_short_term_service))


from settings_theme import create_blueprint as create_settings_theme_blueprint
app.register_blueprint(create_settings_theme_blueprint(
    web_login_required=web_login_required, valid_csrf=valid_web_csrf,
    store_factory=_theme_preferences_store, themes=WEB_UI_THEMES))


from revenue_repair_routes import create_blueprint as create_revenue_repair_blueprint
app.register_blueprint(create_revenue_repair_blueprint(
    _taiex_reduction_connect, lambda conn: conn.close(),
    _invalidate_revenue_quality_caches, _verify_repaired_revenue))




from fugle_background import start_server_service
set_industry_close_store(_industry_map_store)


from price_alert_service import _price_alerts


import price_alerts

from quote_lab import create_blueprint as create_quote_lab_blueprint
app.register_blueprint(create_quote_lab_blueprint(
    web_login_required=web_login_required,
    render_page=render_page,
    get_db_connection=get_db_connection,
    release_db_connection=release_db_connection,
    csrf_token=_web_csrf_user_signature,
    valid_csrf=valid_web_csrf,
    apply_quotes=_apply_fugle_browser_quotes,
    background_service=_fugle_background_service,
    apply_background=lambda uid, rows: _fugle_background_view(uid, rows),
))


def _start_boot_background_jobs():
    """開機後的計時工作，跑在服務網頁的程序裡（見 web_process.py）。"""
    mark_job_boot()

    def later(seconds, job):
        timer = threading.Timer(seconds, job)
        timer.daemon = True
        timer.start()

    enabled = _stockbot_background_jobs_enabled()
    if enabled:
        later(25, _warm_home_cards)
    else:
        print("⏸️ STOCKBOT_BACKGROUND_JOBS=0：這台伺服器不啟動開機背景排程", flush=True)
    if os.environ.get("DATABASE_URL"):
        # 部署時新舊 process 會短暫並存；舊版只認明文權杖，等 10 分鐘舊版下線後
        # 才把剩下的明文列一次改存雜湊（用到時也會個別轉換）。
        later(600, _hash_legacy_web_sessions)
        later(180, _purge_deleted_accounts)   # 漏跑（主機睡著）時開機補清封存帳號
        if enabled:
            _schedule_daily_snapshot_recovery()
            later(60, _market_monitor_tick)


def _admin_console_forget_sessions(target):
    with _WEB_SESSION_CACHE_LOCK:
        for key in [k for k, v in _WEB_SESSION_CACHE.items() if v[1] == str(target)]:
            _WEB_SESSION_CACHE.pop(key, None)


def _admin_console_memory():
    info = _admin_console.memory_info()
    info["rss_mb"] = _current_process_rss_bytes() / 1048576 or info["rss_mb"]
    info["limit_mb"] = float(RENDER_MEMORY_LIMIT_MB or 512)
    return info


def _admin_console_db_download():
    meter = db_usage.METER
    with meter.lock:
        return meter.total, dict(meter.parts)


_admin_console.register(
    app, db=get_db_connection, release=release_db_connection, is_admin=is_admin,
    login_required=web_login_required, csrf_ok=valid_web_csrf, csrf_input=csrf_hidden_input,
    render_page=render_page, current_user=current_web_user, feature_label=_activity_feature_label,
    forget_sessions=_admin_console_forget_sessions,
    push=lambda uid, title, body, url, tag: send_web_push(uid, title, body, url, tag=tag),
    memory=_admin_console_memory, db_download=_admin_console_db_download,
    memory_ok=lambda name: (_background_work_memory_safe(reserve_mb=200, label="後台手動重跑 " + name), "主機記憶體已接近上限"),
    job_actions={"預熱快取": lambda: run_in_background("預熱快取", _do_warmup)},
)


import market_scan_memory
market_scan_memory.register(globals())
on_web_process_start(_start_boot_background_jobs)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
