"""盤前變化偵測：和前一天比，找出重大變化，以及盤前頁。"""
import html
import json
from daily_home_context import (
    _change_event_identity, _premarket_json_value, _premarket_record_list, _premarket_record_map,
)
from datetime import date
from db_core import get_db_connection, release_db_connection
from flask import make_response, request
from futures_snapshot import _taiex_reduction_connect
from market_index import _latest_taifex_night_data_date, fetch_taiex_summary, fetch_taifex_night_summary
from page_shell import render_page, respond_page
from shared_snapshots import _save_shared_data_snapshot
from stock_news import _valid_news_uri
from stock_quotes import stock_display_name
from today_changes import (
    US_INDEX_SNAPSHOT_KEY, _format_level_price, _jsonable, _level_score_label, _premarket_display_date,
)
from tw_calendar import is_twse_trading_day, taiwan_now, taiwan_today
from user_accounts import get_user_watchlist
from watchlist_scores import compute_watchlist_scores
from web_app import app, web_login_required
from world_quotes import BRIEF_INDICES, _QUOTE_DATES, _QUOTE_OBSERVED_AT, fetch_quotes_bulk


# ===== 每日盤前變化偵測（內嵌版） =====
CHANGE_LEVEL = {"S": 4, "A": 3, "B": 2, "C": 1}

LEVEL_LABEL = {"S": "重大變化", "A": "明顯變化", "B": "一般變化", "C": "無明顯變化"}


def init_premarket_change_tables():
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
