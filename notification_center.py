"""Render saved market and personal notifications."""
from datetime import date, datetime, timedelta, timezone
from contextlib import closing
from hashlib import sha256
from html import escape
import json
from math import isfinite
import re
from urllib.parse import urlencode
from zoneinfo import ZoneInfo


CATEGORIES = {
    "market": ("市場", "/web/premarket"),
    "industry_map": ("產業地圖", "/web/industry-map"),
    "radar": ("雷達", "/web/workbench?tab=雷達"),
    "blackhorse": ("黑馬", "/web/workbench?tab=雷達"),
    "leaderboard": ("排行榜", "/web/leaderboard"),
    "etf_reports": ("操作日報", "/web/active-etf?view=reports"),
    "etf_lookup": ("ETF 自選", "/web/active-etf?view=lookup"),
    "etf_anomaly": ("ETF 異常", "/web/active-etf?view=research&research=anomaly"),
    "holding_events": ("持股事件", "/web/positions"),
    "swing": ("波段", "/web/workbench?tab=波段"),
    "zone": ("支撐壓力", "/web/stocks"),
}
DAILY_CATEGORIES = {
    "market": ("market",),
    "radar": ("radar", "breakout"),
    "blackhorse": ("blackhorse",),
}
LEADERBOARD_BOARDS = {
    "short": ("短線", "近 30 天"),
    "long": ("長線", "加入後累計"),
    "season": ("賽季", "本季"),
    "month": ("月榜", "本月"),
}
RADAR_PREFIX = "notification-center:radar:"
ETF_LOOKUP_PREFIX = "notification-center:etf-lookup:"
ETF_REPORT_PREFIX = "notification-center:etf-reports:"
ETF_ANOMALY_PREFIX = "notification-center:etf-anomaly:"
ETF_ANOMALY_PREF_PREFIX = "notification-center:etf-anomaly-pref:"
ETF_NOTICE_TYPES = ("etf_reports", "etf_lookup", "etf_anomaly")
ETF_NOTICE_URL = "/web/notifications?kind=active_etf"
BLACKHORSE_FACTORS = {
    "rev": "營收成長", "val": "估值", "mom": "產業動能",
    "streak_score": "法人連續性", "chip": "籌碼／技術",
}
US_INDICES = (("道瓊", "^DJI"), ("那斯達克", "^IXIC"), ("S&P 500", "^GSPC"), ("費城半導體", "^SOX"))
TAIPEI = timezone(timedelta(hours=8))
BELL = ('<svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M18 8a6 6 0 0 0-12 0c0 7-2 7-2 9h16c0-2-2-2-2-9M10 21h4"/></svg>')


def notification_scope(uid):
    return sha256(f"stockbot-notices:{uid}".encode()).hexdigest()[:24]


def notification_id(day, kind, event):
    identity = ((day, kind, event["event_key"]) if kind in ETF_NOTICE_TYPES and event.get("event_key")
                else (day, kind, event["title"], event.get("detail")))
    return sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:20]


def notification_ids(events):
    ids = dict.fromkeys(notification_id(*event) for event in events)
    return " ".join(ids)


def _day(value, reference=None):
    text = str(value or "")
    if re.fullmatch(r"\d{8}", text):
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    elif reference and re.fullmatch(r"\d{1,2}/\d{1,2}", text):
        month, day = map(int, text.split("/"))
        try:
            candidate = date(reference.year, month, day)
            return candidate if candidate <= reference else candidate.replace(year=reference.year - 1)
        except ValueError:
            return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _instant(value):
    try:
        stamp = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _number(value):
    try:
        value = float(value)
        return value if isfinite(value) else None
    except (ValueError, TypeError):
        return None


def latest_us_close(snapshots, today):
    """Select one completed US session and only use quotes from that session."""
    ny = ZoneInfo("America/New_York")
    by_day = {}
    for source, saved, payload in snapshots:
        if not isinstance(payload, dict) or not (stamp := _instant(saved)):
            continue
        market_time = stamp.astimezone(ny)
        cutoff = market_time.date() - timedelta(days=market_time.hour < 16)
        for name, symbol in US_INDICES:
            observed = _instant(payload.get(f"{symbol}_observed_at"))
            observed = observed.astimezone(ny) if observed else None
            day = observed.date() if observed else _day(payload.get(f"{symbol}_date"), market_time.date())
            close = _number(payload.get(f"{symbol}_close"))
            if (not day or day.weekday() >= 5 or day > cutoff or day > today or
                    (today - day).days >= 14 or close is None or close <= 0):
                continue
            quotes = by_day.setdefault(day, {})
            quality = (observed is not None, stamp)
            if symbol not in quotes or quality > quotes[symbol]["quality"]:
                quotes[symbol] = dict(name=name, close=close, stamp=stamp, source=source,
                                      pct=_number(payload.get(f"{symbol}_pct")), quality=quality)
    if not by_day:
        return None
    day = max(by_day)
    quotes = by_day[day]
    stamp = max(quote["stamp"] for quote in quotes.values()).astimezone(TAIPEI)
    return str(day), {
        "title": "美股最近收盤", "detail": "美東交易日 " + str(day),
        "us_close": [dict(name=name, **{k: v for k, v in quotes.get(symbol, {}).items()
                                       if k in ("close", "pct", "source")}) for name, symbol in US_INDICES],
        "observed_at": stamp.isoformat(),
    }


def read_us_close(cur, today):
    cur.execute("""
        SELECT '指數資料', computed_at, payload FROM shared_data_snapshots
        WHERE snapshot_key = 'us_indices'
        UNION ALL
        SELECT '盤前資料', created_at AT TIME ZONE 'UTC', market FROM (
            SELECT created_at, market FROM premarket_snapshots
            WHERE snapshot_date BETWEEN %s AND %s
            ORDER BY snapshot_date DESC LIMIT 5
        ) brief
    """, (today - timedelta(days=13), today))
    return latest_us_close(cur.fetchall(), today)


NOTABLE_RADAR_STATES = ("真正帶量突破", "帶量上漲")
NOTABLE_RADAR_VOLUME = 1.5


def radar_stock_is_notable(row):
    """通知台只留值得看的雷達訊號：真正帶量突破、帶量上漲、跌破，或量比 1.5 倍以上。

    「價格強、量能普通」這類每批都會進進出出的弱訊號不再洗版；舊資料沒存明細的照留。"""
    if not isinstance(row, dict):
        return True
    state = str(row.get("radar_state") or "")
    breakout = str(row.get("breakout") or "")
    volume = _number(row.get("vol_ratio"))
    if not state and not breakout and volume is None:
        return True
    if "跌破" in breakout or any(mark in state for mark in NOTABLE_RADAR_STATES):
        return True
    return volume is not None and volume >= NOTABLE_RADAR_VOLUME


def focus_radar_feed(events):
    """把雷達「新增 N 檔」批次濾成重點：去掉弱訊號，同一天已通知過的股票不再重複出現。

    events 為 read_events 的 (day, event) 清單、新到舊排序；回傳同樣格式與順序。"""
    seen_by_day = {}
    kept = []
    for day, event in reversed(events):
        if event.get("event_key") != "radar_entered":
            kept.append((day, event))
            continue
        evidence = dict(event.get("evidence") or {})
        rows = event.get("stocks") or evidence.get("stocks") or []
        by_code = {str(row.get("code")): row for row in rows if isinstance(row, dict)}
        codes = evidence.get("codes")
        if not by_code or not isinstance(codes, list):
            kept.append((day, event))
            continue
        seen = seen_by_day.setdefault(day, set())
        focus = [str(code) for code in codes
                 if str(code) not in seen and radar_stock_is_notable(by_code.get(str(code)))]
        if not focus:
            continue
        seen.update(focus)
        evidence["codes"] = focus
        if "stocks" in evidence:
            evidence["stocks"] = [by_code[code] for code in focus if code in by_code]
        title = re.sub(r"新增 \d+ 檔", f"新增 {len(focus)} 檔", str(event.get("title") or ""))
        kept.append((day, {**event, "title": title, "evidence": evidence,
                           "stocks": [by_code[code] for code in focus if code in by_code]}))
    kept.reverse()
    return kept


def radar_event_identity(event):
    evidence = event.get("evidence") or {}
    identity = [event["event_key"], evidence.get("codes"), evidence.get("old"), evidence.get("new")]
    return sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:20]


def radar_stock_evidence(row, name):
    return {"code": str(row.get("code") or "").strip(), "name": name,
            **{key: row[key] for key in ("breakout", "radar_state", "vol_ratio", "pct",
                                        "ma_cross", "macd_cross") if row.get(key) is not None}}


def save_events(connect, prefix, today, events):
    if not events:
        return
    with closing(connect()) as conn, conn, conn.cursor() as cur:
        cur.execute("""
            INSERT INTO shared_data_snapshots (snapshot_key, data_date, payload)
            VALUES (%s, %s, %s::jsonb)
            ON CONFLICT (snapshot_key) DO UPDATE SET
                computed_at = NOW(),
                payload = EXCLUDED.payload || shared_data_snapshots.payload
            WHERE shared_data_snapshots.payload IS DISTINCT FROM
                  (EXCLUDED.payload || shared_data_snapshots.payload)
        """, (prefix + today.isoformat(), today, json.dumps(events, ensure_ascii=False)))


def _same_leaderboard_period(board, old_day, day):
    if board == "month":
        return (old_day.year, old_day.month) == (day.year, day.month)
    if board == "season":
        return (old_day.year, (old_day.month - 1) // 3) == (day.year, (day.month - 1) // 3)
    return True


def leaderboard_notices(rows, since):
    """Group one member's published ranks by snapshot date. Compare within each board period."""
    by_day = {}
    previous = {}
    for board, day, rank, return_pct in sorted(rows, key=lambda row: row[1]):
        if board not in LEADERBOARD_BOARDS or not isinstance(rank, int) or rank < 1:
            continue
        earlier = previous.get(board)
        previous[board] = (day, rank)
        if day < since:
            continue
        same_period = earlier and _same_leaderboard_period(board, earlier[0], day)
        old_rank = earlier[1] if same_period else None
        if old_rank == rank:
            continue
        if old_rank is None:
            status = "本期首次入榜" if earlier else "首次有排名"
        elif old_rank > rank:
            status = "升至第 1 名" if rank == 1 else "進入前三" if rank <= 3 < old_rank else ""
        else:
            status = ""
        by_day.setdefault(day, {})[board] = {
            "rank": rank, "old_rank": old_rank, "status": status,
            "previous_day": str(earlier[0]) if same_period else "",
            "return_pct": _number(return_pct),
        }
    return [(str(day), {"title": "我的排名變動", "leaderboard": changes})
            for day, changes in sorted(by_day.items(), reverse=True)]


def read_leaderboard_notices(cur, uid, since, today):
    # At most 14 dates in the feed and one prior snapshot per board for comparison.
    cur.execute("""
        SELECT board.key, r.snapshot_date, r.rank, r.return_pct
        FROM leaderboard_members m
        CROSS JOIN unnest(%s::text[]) AS board(key)
        CROSS JOIN LATERAL (
            SELECT s.snapshot_date, s.rank, s.return_pct
            FROM leaderboard_rank_snapshots s
            WHERE s.board = board.key AND s.user_id = m.user_id
              AND s.snapshot_date <= %s AND s.snapshot_date >= COALESCE(m.joined_on, DATE '1900-01-01')
            ORDER BY s.snapshot_date DESC
            LIMIT 15
        ) r
        WHERE m.user_id = %s
    """, (list(LEADERBOARD_BOARDS), today, str(uid).strip()))
    return leaderboard_notices(cur.fetchall(), since)


def read_events(cur, category, uid, today):
    since = today - timedelta(days=13)
    if category == "etf_reports":
        keys = [ETF_REPORT_PREFIX + (since + timedelta(days=i)).isoformat() for i in range(14)]
        cur.execute("""
            SELECT data_date, payload FROM shared_data_snapshots
            WHERE snapshot_key = ANY(%s) AND payload ? 'title' ORDER BY data_date DESC
        """, (keys,))
        return [(str(day), event) for day, event in cur.fetchall()]
    if category == "etf_anomaly":
        keys = [ETF_ANOMALY_PREFIX + (since + timedelta(days=i)).isoformat() for i in range(14)]
        cur.execute("""
            SELECT s.data_date, event.key, event.value
            FROM shared_data_snapshots s
            CROSS JOIN LATERAL jsonb_each(s.payload) AS event
            JOIN shared_data_snapshots preference ON preference.snapshot_key = %s || event.key
            WHERE s.snapshot_key = ANY(%s) AND preference.payload->>'enabled' = 'true'
            ORDER BY s.data_date DESC, event.key LIMIT 120
        """, (ETF_ANOMALY_PREF_PREFIX + notification_scope(uid) + ":", keys))
        return [(str(day), {**event, "event_key": code}) for day, code, event in cur.fetchall()]
    if category == "etf_lookup":
        keys = [ETF_LOOKUP_PREFIX + (since + timedelta(days=i)).isoformat() for i in range(14)]
        cur.execute("""
            SELECT s.data_date, w.code, s.payload->w.code
            FROM shared_data_snapshots s JOIN watchlists w ON s.payload ? w.code
            WHERE s.snapshot_key = ANY(%s) AND w.user_id = %s
            ORDER BY s.data_date DESC, w.code LIMIT 120
        """, (keys, str(uid)))
        return [(str(day), {**event, "event_key": code}) for day, code, event in cur.fetchall()]
    if category == "leaderboard":
        return read_leaderboard_notices(cur, uid, since, today)
    if category == "holding_events":
        return read_holding_events(cur, uid, since)
    if category == "zone":
        return read_zone_events(cur, uid, since)
    if category == "swing":
        cur.execute("SELECT payload->'news' FROM shared_data_snapshots WHERE snapshot_key = 'swing_list:state'")
        row = cur.fetchone()
        return [(event["day"], event) for event in (row and row[0]) or [] if event["day"] >= since.isoformat()]
    if category == "industry_map":
        from industry_map_store import completed_closes

        return [(str(day), {"title": "產業地圖收盤紀錄已存檔",
                            "detail": "上市、上櫃收盤資料已存齊。",
                            "observed_at": saved.isoformat() if saved else ""})
                for day, saved in completed_closes(cur, since, today)]
    if category == "radar":
        keys = [RADAR_PREFIX + (since + timedelta(days=i)).isoformat() for i in range(14)]
        cur.execute("""
            SELECT event_day, title, detail, observed_at, evidence, event_key, stocks FROM (
                SELECT snapshot_date AS event_day, NULL::text AS observed_at, title, detail,
                       id::text AS event_id, evidence, event_key, NULL::jsonb AS stocks
                FROM premarket_events
                WHERE snapshot_date BETWEEN %s AND %s AND category = ANY(%s) AND user_id IS NULL
                UNION ALL
                SELECT s.data_date, event.value->>'observed_at', event.value->>'title',
                       event.value->>'detail', event.key, event.value->'evidence', event.value->>'event_key',
                       event.value->'stocks'
                FROM shared_data_snapshots s CROSS JOIN LATERAL jsonb_each(s.payload) AS event
                WHERE s.snapshot_key = ANY(%s)
            ) feed
            ORDER BY event_day DESC, observed_at DESC NULLS LAST, event_id DESC LIMIT 400
        """, (since, today, list(DAILY_CATEGORIES[category]), keys))
    else:
        cur.execute("""
            SELECT snapshot_date, title, detail, NULL::text, evidence, event_key, NULL::jsonb FROM premarket_events
        WHERE snapshot_date BETWEEN %s AND %s AND category = ANY(%s)
          AND user_id IS NOT DISTINCT FROM %s
        ORDER BY snapshot_date DESC, id DESC LIMIT 120
        """, (since, today, list(DAILY_CATEGORIES[category]), None))
    events = []
    seen = set()
    for day, title, detail, observed_at, evidence, event_key, stocks in cur.fetchall():
        if category == "radar" and observed_at:
            # Older snapshots embedded the batch time in the text and used a new
            # database key on every scan. Collapse identical historical messages.
            comparable = re.sub(r"^盤中 \d\d:\d\d · ", "", detail or "")
            key = (day, title, comparable, json.dumps(evidence or {}, ensure_ascii=False, sort_keys=True))
            if key in seen:
                continue
            seen.add(key)
        events.append((str(day), dict(title=title, detail=detail, observed_at=observed_at,
                                      evidence=evidence or {}, event_key=event_key, stocks=stocks)))
    if category == "radar":
        # 雷達一天掃幾十批，弱訊號與重複股票只留在雷達頁，通知台只放重點。
        events = focus_radar_feed(events)[:120]
    return events


def read_zone_events(cur, uid, since):
    """自己加入的支撐壓力提醒：碰到、站上、跌破各一則。"""
    from zone_alerts import notice
    if uid is None:
        return []
    cur.execute("""SELECT code, name, kind, day, price, high, stop, created_at FROM zone_alert_events
                   WHERE user_id = %s AND day >= %s ORDER BY id DESC LIMIT 120""", (str(uid), since))
    keys = ("code", "name", "kind", "day", "price", "high", "stop", "at")
    rows = [dict(zip(keys, row)) for row in cur.fetchall()]
    return [(str(row["day"]), notice({**row, "at": row["at"].isoformat()})) for row in rows]


def read_holding_events(cur, uid, since):
    """持股或自選股的除權息、重大訊息、法說會、董監申報轉讓（公司動態事件庫）。"""
    from company_events import STORE_KEY, events_for_codes, notice_event
    if uid is None:
        return []
    cur.execute("""
        SELECT code FROM positions WHERE user_id = %s AND shares > 0
        UNION SELECT code FROM watchlists WHERE user_id = %s
    """, (str(uid), str(uid)))
    codes = {str(row[0]) for row in cur.fetchall()}
    if not codes:
        return []
    cur.execute("SELECT payload FROM shared_data_snapshots WHERE snapshot_key = %s", (STORE_KEY,))
    row = cur.fetchone()
    store = row[0] if row else {}
    if isinstance(store, str):
        store = json.loads(store)
    return [(ev.get("notice_day") or ev.get("day"), notice_event(ev))
            for ev in events_for_codes(store, codes, since)][:120]


def render_center(category, feeds, unavailable=(), page=1, *, allowed=None,
                  us_close=None, zones=()):
    categories = {key: value for key, value in CATEGORIES.items() if allowed is None or key in allowed}
    labels = {"all": "全部", **{key: label for key, (label, _) in categories.items()}}
    tabs_labels = {key: label for key, label in labels.items() if key not in ETF_NOTICE_TYPES}
    if any(kind in categories for kind in ETF_NOTICE_TYPES):
        tabs_labels["active_etf"] = "主動式 ETF"
    feeds = {key: feed for key, feed in feeds.items() if key in categories}
    # 沒加過支撐壓力提醒的人不用多看一格分類
    if not zones and not feeds.get("zone") and category != "zone":
        tabs_labels.pop("zone", None)
    if "blackhorse" in feeds:
        feeds["blackhorse"] = group_blackhorse(feeds["blackhorse"])
    unavailable = [key for key in unavailable if key in categories]
    if category in ETF_NOTICE_TYPES and category in categories:
        category = "active_etf"
    if category not in tabs_labels:
        category = "all"
    counts = {key: min(len(feed), 120) for key, feed in feeds.items()}
    counts["all"] = sum(counts.values())
    counts["active_etf"] = sum(counts.get(kind, 0) for kind in ETF_NOTICE_TYPES)
    tabs = "".join(
        '<a href="/web/notifications?kind={}" data-notice-tab="{}" data-haptic="none"{}>{}<small>{}</small></a>'.format(
            key, key, ' aria-current="page"' if key == category else "",
            label, "—" if key in unavailable else counts.get(key, 0))
        for key, label in tabs_labels.items()
    )
    events = [(day, kind, event) for kind, feed in feeds.items()
              for day, event in feed]
    events.sort(key=lambda row: (row[0], row[2].get("observed_at") or ""), reverse=True)
    panels = "".join(
        render_panel(kind, [row for row in events if kind == "all" or row[1] == kind
                            or (kind == "active_etf" and row[1] in ETF_NOTICE_TYPES)],
                     labels, unavailable, page if kind == category else 1,
                     visible=kind == category, us_close=us_close if "market" in categories else None,
                     zones=zones if kind in ("all", "zone") else ())
        for kind in tabs_labels
    )
    return f'''<style>{CENTER_CSS}</style><section class="notice-center" aria-label="通知台" data-notice-ids="{notification_ids(events)}">
      <div class="notice-center-head">
      <a class="notice-home-link" data-app-nav="1" href="/web/portfolio"><span aria-hidden="true">‹</span> <b data-notice-return-label>返回首頁</b></a>
      <div class="notice-tools"><button type="button" class="notice-mark-all" data-haptic="none" hidden>全部已讀</button>
      <a class="notice-refresh" data-app-nav="1" href="/web/notifications?kind={category}&amp;refresh=1">↻ 重新整理</a></div></div>
      <div class="notice-period"><strong>最近 14 天</strong><small data-notice-count aria-live="polite">本分類 {counts.get(category, 0)} 筆</small></div>
      <nav class="notice-center-tabs" aria-label="通知分類">{tabs}</nav>
      {panels}
    </section>{TODAY_NAV_COMPAT}'''


def render_industry_rotation(rotation):
    from industry_map_ui import pct, tone, url

    def signed(value, suffix="%"):
        return f'<span class="notice-signed" data-tone="{tone(value)}">{pct(value, suffix)}</span>'

    def ranking(key, label, empty, crossing=False):
        rows = []
        for row in rotation[key]:
            name = row["name"]
            href = escape(url(group=row["key"], kind="concept", mode="verified", days=1))
            value = (f'{signed(row["before"], "")} <span class="notice-rotation-arrow">→</span> '
                     f'{signed(row["current"], "")}' if crossing else signed(row["return"]))
            samples = (f'有效 {row["valid_before"]}→{row["valid_current"]}/{row["count"]} 檔'
                       if crossing else f'上漲 {row["up"]}/{row["valid"]} 檔 · '
                                        f'相對大盤 {signed(row["relative"], " 個百分點")}')
            rows.append(f'<li><span><a data-app-nav="1" href="{href}">#{escape(name)} ›</a>'
                        f'<small>{samples}</small></span>'
                        f'<b>{value}</b></li>')
        count = f' {rotation[key + "_count"]} 個' if crossing else ""
        eligible = rotation["compared_count" if crossing else "sampled_count"]
        entries = (f'<ul>{"".join(rows)}</ul>' if rows else
                   f'<p>{empty if eligible else "有效樣本不足。"}</p>')
        return f'<div><h5>{label}{count}</h5>{entries}</div>'

    more = escape(url(kind="concept", mode="verified", days=1, sort="return",
                      refresh=1, closing=rotation["day"]))
    return (
        '<div class="notice-market-context">'
        f'<span>加權指數 <b>{signed(rotation["benchmark"])}</b></span>'
        f'<span>跑贏大盤 <b>{rotation["outperforming_count"]}/{rotation["sampled_count"]} 個概念</b></span>'
        '</div><h4>細分概念股漲跌</h4>'
        '<div class="notice-rotation-ranks">'
        + ranking("gainers", "領漲概念", "今天沒有上漲概念。")
        + ranking("losers", "領跌概念", "今天沒有下跌概念。")
        + '</div><h4>相對大盤翻轉</h4><p>前一交易日 → 本日（百分點）</p>'
        '<div class="notice-rotation-ranks">'
        + ranking("cross_up", "跑輸轉跑贏", "今天沒有轉為跑贏的概念。", crossing=True)
        + ranking("cross_down", "跑贏轉跑輸", "今天沒有轉為跑輸的概念。", crossing=True)
        + '</div><h4>概念相對強度方向</h4><div class="notice-rotation-breadth">'
        f'<span>改善 <b>{rotation["improving_count"]}</b></span>'
        f'<span>轉弱 <b>{rotation["weakening_count"]}</b></span>'
        f'<span>持平 <b>{rotation["flat_count"]}</b></span></div>'
        f'<p>跨日比較 {rotation["compared_count"]} 個概念。每組至少 {rotation["min_valid"]} 檔已驗證成分有收盤資料。</p>'
        f'<a class="notice-rotation-link" data-app-nav="1" href="{more}">查看完整細分概念排行 <span aria-hidden="true">›</span></a>'
    )


def render_us_close(snapshot):
    if not snapshot:
        return ('<article class="notice-us-close"><h3>美股最近收盤</h3>'
                '<p>目前沒有交易日可核對的收盤紀錄。</p></article>')
    day, event = snapshot
    quotes = []
    for quote in event["us_close"]:
        price, change = quote.get("close"), quote.get("pct")
        pct = f"{change:+.2f}%" if change is not None else "漲跌幅尚缺"
        css = "up" if change is not None and change > 0 else "down" if change is not None and change < 0 else "flat"
        value = f'<strong>{price:,.2f}</strong><span class="{css}">{pct}</span>' if price else '<span>本日尚缺報價</span>'
        quotes.append(f'<div><dt>{escape(quote["name"])}</dt><dd>{value}</dd></div>')
    stamp = _instant(event["observed_at"]).astimezone(TAIPEI)
    sources = "、".join(sorted({quote["source"] for quote in event["us_close"] if "source" in quote}))
    return (
        '<article class="notice-us-close"><h3>美股最近收盤</h3>'
        f'<p>美東交易日 {escape(day)} · 台灣時間 {stamp:%m/%d %H:%M} 已存檔</p>'
        f'<dl>{"".join(quotes)}</dl><small>來源：{escape(sources)}</small>'
        '<a class="notice-chart-link" data-app-nav="1" href="/web/us-rotation">查看美股輪動 ›</a></article>'
    )


def event_stock_links(event):
    evidence = event.get("evidence")
    if not isinstance(evidence, dict):
        return ""
    codes = evidence.get("codes")
    if not isinstance(codes, list):
        codes = [evidence.get("code")]
    rows = event.get("stocks") or evidence.get("stocks") or []
    names = {str(row["code"]): row["name"] for row in rows
             if isinstance(row, dict) and "code" in row and "name" in row}
    links = []
    for code in dict.fromkeys(str(code or "").strip() for code in codes):
        if not re.fullmatch(r"[0-9A-Z]{4,8}", code):
            continue
        label = f'{names[code]} {code}' if code in names else code
        href = escape("/web/stock-analysis?" + urlencode({"code": code}))
        links.append(f'<a data-app-nav="1" href="{href}">{escape(label)} ›</a>')
    if not links:
        return ""
    extra = f'<small>另 {len(links)-6} 檔可至原頁查看</small>' if len(links) > 6 else ""
    return f'<div class="notice-stocks">{"".join(links[:6])}{extra}</div>'


def radar_stock_rows(event):
    items = radar_stock_items(event)
    if not items:
        return ""
    tail = (f'<details><summary>查看其餘 {len(items)-6} 檔</summary>'
            f'<ul class="notice-signal-list">{"".join(items[6:])}</ul></details>') if len(items) > 6 else ""
    return f'<ul class="notice-signal-list">{"".join(items[:6])}</ul>{tail}'


def render_radar_day(day, events):
    """同一天好幾批盤中雷達新增合成一張卡：每檔一行，最新的批次在上。"""
    items = []
    for event in events:
        observed = _instant(event.get("observed_at"))
        items += radar_stock_items(event, f"{observed.astimezone(TAIPEI):%H:%M}" if observed else "")
    tail = (f'<details><summary>查看其餘 {len(items)-8} 檔</summary>'
            f'<ul class="notice-signal-list notice-radar-day">{"".join(items[8:])}</ul></details>') if len(items) > 8 else ""
    names = list(dict(pair for event in events for pair in radar_names(event, pairs=True)).values())
    line = f'{len(names)} 檔：' + "、".join(names[:5]) + ("…" if len(names) > 5 else "")
    latest = _instant(events[0].get("observed_at"))
    body = f'<ul class="notice-signal-list notice-radar-day">{"".join(items[:8])}</ul>{tail}'
    return notice_row("radar", notification_id(day, "radar", events[0]), "雷達",
                      f"盤中雷達新增訊號（{len(events)} 批）", line,
                      f"{latest.astimezone(TAIPEI):%H:%M}" if latest else "", body)


def radar_stock_items(event, at=""):
    evidence = event.get("evidence") or {}
    rows = event.get("stocks") or evidence.get("stocks") or []
    by_code = {row["code"]: row for row in rows if isinstance(row, dict) and isinstance(row.get("code"), str)}
    codes = evidence.get("codes")
    if not isinstance(codes, list):
        codes = [evidence.get("code")]
    items = []
    for code in dict.fromkeys(str(value or "").strip() for value in codes):
        if not re.fullmatch(r"[0-9A-Z]{4,8}", code):
            continue
        row = by_code.get(code, {})
        signal = " · ".join(dict.fromkeys(str(row[key]) for key in ("breakout", "radar_state") if row.get(key)))
        stats = []
        if (change := _number(row.get("pct"))) is not None:
            stats.append(f"漲跌 {change:+.2f}%")
        if (volume := _number(row.get("vol_ratio"))) is not None and volume >= 0:
            stats.append(f"量比 {volume:.2f} 倍")
        crosses = [str(row[key]) for key in ("ma_cross", "macd_cross")
                   if row.get(key) in ("黃金交叉", "死亡交叉", "MACD 金叉", "MACD 死叉")]
        data = " · ".join(([at] if at else []) + stats)
        extra = f'<small>{escape(data)}</small>' if data else ""
        if crosses:
            extra += f'<small>另有 {escape("、".join(crosses))}（觀察標記）</small>'
        name = escape(str(row.get("name") or ""))
        heading = f'{name} <small>{escape(code)}</small>' if name else escape(code)
        href = escape("/web/stock-analysis?" + urlencode({"code": code}))
        items.append(f'<li><a data-app-nav="1" href="{href}">{heading} ›</a>'
                     f'<b>{escape(signal or "當時未保存型態明細")}</b>{extra}</li>')
    return items


def blackhorse_factor_notes(change):
    before, after = change.get("old_factors") or {}, change.get("new_factors") or {}
    movements = []
    for key, label in BLACKHORSE_FACTORS.items():
        a, b = _number(before.get(key)), _number(after.get(key))
        if a is not None and b is not None and a != b:
            movements.append((b - a, label, a, b))
    if not movements:
        return '<p class="notice-factor-note">此筆未保存可解釋分數變動的前後因子明細。</p>'
    movements.sort(key=lambda row: (-abs(row[0]), row[1]))
    rows = "".join(notice_comparison(label, a, b, unit=" 分",
                                     direction=f"{'加分' if delta > 0 else '扣分'} {delta:+g} 分")
                   for delta, label, a, b in movements)
    return f'<h4>因子加減分</h4><div class="notice-changes">{rows}</div>'


def group_blackhorse(feed):
    """Combine the saved score and rank changes for one stock and session."""
    groups, cards, seen = {}, [], set()
    for day, event in feed:
        event_key = event.get("event_key")
        identity = (day, event_key or event["title"])
        if identity in seen:
            continue
        seen.add(identity)
        evidence = event.get("evidence") or {}
        code = evidence.get("code")
        metric = (event_key or "").removeprefix("blackhorse_").split("_", 1)[0]
        if not code or metric not in ("score", "rank"):
            cards.append((day, event))
            continue
        group_key = (day, str(code))
        if group_key not in groups:
            card = dict(event, changes={})
            groups[group_key] = card
            cards.append((day, card))
        groups[group_key]["changes"][metric] = evidence
    return cards[:120]


def notice_comparison(label, old, new, *, unit="", direction="", mode="number"):
    def display(value):
        if value is None or value == "":
            return "—"
        return escape(str(value)) if mode == "text" else f"{value:,.2f}".rstrip("0").rstrip(".")

    return (
        f'<div class="notice-change"><span>{escape(label)}</span>'
        f'<b>{display(old)} <i aria-hidden="true">→</i> {display(new)}{escape(unit)}</b>'
        f'{f"<small>{escape(direction)}</small>" if direction else ""}</div>'
    )


def structured_notice(kind, event):
    title, description, comparison = event["title"], event.get("detail") or "", []
    evidence = event.get("evidence") or {}
    event_key = event.get("event_key") or ""
    before, after = evidence.get("old"), evidence.get("new")
    if kind == "blackhorse" and event.get("changes"):
        name = evidence.get("stock_name") or title.split(" 黑馬", 1)[0]
        title = f'{name} {evidence["code"]}｜黑馬變動'
        for metric, values in event["changes"].items():
            old, new = _number(values.get("old")), _number(values.get("new"))
            if old is None or new is None:
                continue
            if metric == "score":
                label, unit, delta = "黑馬分數", " 分", new - old
            else:
                label, unit, delta = "黑馬排名", " 名", old - new
            direction = "上升" if delta > 0 else "下降" if delta < 0 else "持平"
            change = f'{direction} {abs(delta):g}{unit}' if delta else direction
            comparison.append(notice_comparison(label, old, new, unit=unit, direction=change))
        if comparison:
            description = "前一交易日 → 本日"
    elif kind == "radar" and event_key.startswith("breakout_") and isinstance(after, str):
        comparison.append(notice_comparison("雷達型態", before or "無型態", after, mode="text"))
        description = "上一批盤中資料 → 本批" if event.get("observed_at") else "前一交易日 → 本日"
    elif kind == "market":
        old, new = _number(before), _number(after)
        if old is not None and new is not None:
            comparison.append(notice_comparison("單日漲跌幅", old, new, unit="%",
                                                direction=f"相差 {new - old:+.2f} 個百分點"))
            description = "前次資料 → 本次資料"
    return title, description, "".join(comparison)


def render_leaderboard_notice(changes):
    rows = []
    for board, (label, window) in LEADERBOARD_BOARDS.items():
        item = changes.get(board)
        if not item:
            continue
        rank, old = item["rank"], item["old_rank"]
        delta = old - rank if old is not None else 0
        tone = "up" if delta > 0 else "down" if delta < 0 else "flat"
        direction = f'{"上升" if delta > 0 else "下降"} {abs(delta)} 名' if delta else ""
        status = " · ".join(part for part in (direction, item["status"]) if part)
        previous = (f'<samp title="上次排名日期 {escape(item["previous_day"])}">#{old}</samp>'
                    '<span aria-hidden="true">→</span>') if old is not None else ""
        pct = item["return_pct"]
        pct_tone = "up" if pct is not None and pct > 0 else "down" if pct is not None and pct < 0 else "flat"
        result = f"{pct:+.2f}%" if pct is not None else "—"
        rows.append(
            f'<a class="notice-leaderboard-row" data-app-nav="1" href="/web/leaderboard?board={board}">'
            f'<span class="notice-leaderboard-period"><strong>{label}</strong><small>{window}</small></span>'
            f'<span class="notice-leaderboard-rank" data-tone="{tone}">'
            f'<span>{previous}<strong aria-label="目前第 {rank} 名">#{rank}</strong></span>'
            f'<small>{status}</small></span>'
            f'<span class="notice-leaderboard-return"><small>期間報酬</small>'
            f'<b class="notice-signed" data-tone="{pct_tone}">{result}</b></span>'
            f'<span class="notice-leaderboard-chevron" aria-hidden="true">›</span></a>'
        )
    return '<div class="notice-leaderboard-rows">' + "".join(rows) + '</div>'


NOTICE_GLYPHS = {"radar": "雷", "blackhorse": "馬", "market": "盤", "industry_map": "產",
                 "leaderboard": "榜", "holding_events": "事", "swing": "波", "zone": "價", "etf_reports": "E", "etf_lookup": "E", "etf_anomaly": "E"}


def notice_row(kind, notice_id, badge, title, line, at, body, extra=""):
    """像手機通知列表：一則一行（圖示、標題、一句摘要、時間），點開才看完整內容。"""
    glyph = NOTICE_GLYPHS.get(kind, "•")
    clock = f'<time>{escape(at)}</time>' if at else ""
    summary = f'<span class="nr-line">{escape(line)}</span>' if line else ""
    return (f'<article class="notice-row" data-kind="{kind}" data-notice-id="{notice_id}"{extra}><details>'
            f'<summary><span class="nr-icon" aria-hidden="true">{glyph}</span><span class="nr-main">'
            f'<span class="notice-card-meta"><b>{escape(badge)}</b>{clock}</span>'
            f'<strong class="nr-title">{escape(title)}</strong>{summary}</span></summary>'
            f'<div class="nr-body">{body}</div></details></article>')


def radar_names(event, pairs=False):
    evidence = event.get("evidence") or {}
    rows = event.get("stocks") or evidence.get("stocks") or []
    names = {row.get("code"): row.get("name") for row in rows if isinstance(row, dict)}
    codes = evidence.get("codes") if isinstance(evidence.get("codes"), list) else [evidence.get("code")]
    found = [(code, str(names.get(code) or code)) for code in dict.fromkeys(codes) if code]
    return found if pairs else [name for _, name in found]


def render_etf_notice(day, kind, event, badge):
    day = escape(day)
    params = {"view": "lookup", "q": event.get("event_key", "")}
    action = "查看個股反查"
    tone = "holdings"
    details = f'<p>{escape(event["detail"])}</p>' if event.get("detail") else ""
    if kind == "etf_reports":
        params = {"view": "reports", "date": day}
        action, tone = "查看當日操作日報", "reports"
        summary = (("有異動", event["fund_count"]), ("可比對", event["comparable"]),
                   ("當日揭露", f'{event["disclosed"]} / {event["total"]}'))
        details = '<dl class="notice-etf-stats">' + "".join(
            f'<div><dt>{label}</dt><dd>{escape(str(value))}</dd></div>' for label, value in summary
        ) + '</dl>'
        details += '<ul class="notice-etf-reports">' + "".join(
            f'<li><a data-app-nav="1" href="{escape("/web/active-etf?" + urlencode({"code": fund["code"], "tab": "daily", "date": day}))}">'
            f'<span><small>{escape(fund["code"])}</small><strong>{escape(fund["name"])}</strong></span>'
            f'<b>{int(fund["changes"])} 筆異動</b><span aria-hidden="true">›</span></a></li>'
            for fund in event.get("funds", [])
        ) + '</ul>'
    elif kind == "etf_anomaly":
        params = {"view": "research", "research": "anomaly", "fund": event.get("event_key", ""),
                  "back": ETF_NOTICE_URL}
        action, tone = "查看異常詳情", "anomaly"
    elif event.get("up") is not None and event.get("down") is not None:
        details = ('<div class="notice-etf-directions">'
                   f'<span data-direction="up">增持 <b>{int(event["up"])} 檔</b></span>'
                   f'<span data-direction="down">減持 <b>{int(event["down"])} 檔</b></span></div>'
                   '<p>依可比投信揭露的持股股數計算。</p>')
    href = escape("/web/active-etf?" + urlencode(params))
    line = (f'{event["fund_count"]} 檔 ETF 有異動' if kind == "etf_reports" and event.get("fund_count") is not None
            else f'增持 {int(event["up"])} 檔、減持 {int(event["down"])} 檔'
            if event.get("up") is not None and event.get("down") is not None else event.get("detail") or "")
    body = (f'<div class="notice-etf-card" data-etf-tone="{tone}">{details}'
            f'<a class="notice-etf-action" data-app-nav="1" href="{href}">{action}<span aria-hidden="true">›</span></a></div>')
    return notice_row(kind, notification_id(day, kind, event), badge, event["title"], line, "", body)


def render_panel(category, events, labels, unavailable, page, visible, *, us_close=None, zones=()):
    page_size = 30
    pages = max(1, (len(events) + page_size - 1) // page_size)
    page = min(page, pages)
    page_start = (page - 1) * page_size
    page_events = events[page_start:page_start + page_size]
    # 同一天的盤中雷達新增合成一張卡，不再一批一張、重複同一句說明。
    radar_days = {}
    for day, kind, event in page_events:
        if kind == "radar" and event.get("event_key") == "radar_entered":
            radar_days.setdefault(day, []).append(event)
    days = {}
    for day, *_ in page_events:
        days[day] = days.get(day, 0) + 1
    blocks, cards = [], []
    last_day = None
    for day, kind, event in page_events:
        if day != last_day:
            cards = []
            blocks.append((day, cards))
            last_day = day
        if kind == "radar" and len(radar_days.get(day, ())) > 1 and event.get("event_key") == "radar_entered":
            if event is radar_days[day][0]:
                cards.append(render_radar_day(day, radar_days[day]))
            continue
        if kind in ETF_NOTICE_TYPES:
            cards.append(render_etf_notice(day, kind, event, labels[kind]))
            continue
        link = ""
        badge = labels[kind]
        if kind == "holding_events":
            badge = event.get("badge") or badge
        if kind == "blackhorse":
            badge = {"blackhorse_entered": "黑馬 · 新入榜", "blackhorse_exited": "黑馬 · 移出名單"}.get(
                event.get("event_key"), "黑馬 · 分數與排名" if event.get("changes") else badge)
        title, text, comparison = structured_notice(kind, event)
        observed = _instant(event.get("observed_at"))
        stamp = ""
        if observed and kind == "radar":
            stamp = f'<small>盤中 {observed.astimezone(TAIPEI):%H:%M}</small>'
            text = re.sub(r"^盤中 \d\d:\d\d · ", "", text).replace("前一交易日不同", "上一批盤中資料不同")
        if observed and kind == "industry_map":
            stamp = f'<small>{observed.astimezone(TAIPEI):%H:%M} 存檔</small>'
        detail = f'<p>{escape(text)}</p>' if text else ""
        if comparison:
            detail += f'<div class="notice-changes">{comparison}</div>'
        if kind == "radar" and event.get("event_key") == "radar_entered":
            detail += radar_stock_rows(event)
        elif kind in ("radar", "blackhorse"):
            detail += event_stock_links(event)
        if kind == "blackhorse" and ("score" in event.get("changes", {})):
            detail += blackhorse_factor_notes(event["changes"]["score"])
        if kind == "leaderboard":
            stamp = '<small>已保存排名</small>'
            detail = render_leaderboard_notice(event["leaderboard"])
        rotation = event.get("rotation") if kind == "industry_map" else None
        if rotation:
            title = "收盤概念股輪動"
            detail = render_industry_rotation(rotation)
            link = ""
        elif kind == "industry_map":
            href = escape("/web/industry-map?" + urlencode({"refresh": 1, "closing": day}))
            link = f'<a class="notice-chart-link" data-app-nav="1" href="{href}">查看產業地圖 ›</a>'
        elif kind == "zone":
            from zone_alerts import link as zone_link
            link = f'<a class="notice-chart-link" data-app-nav="1" href="{escape(zone_link(event["code"]))}">看這檔的成本圖 ›</a>'
        elif category == "all" and kind in ("market", "swing"):
            label, source = CATEGORIES[kind]
            link = f'<a class="notice-chart-link" data-app-nav="1" href="{source}">開啟{label} ›</a>'
        notice_id = notification_id(day, kind, event)
        at = f"{observed.astimezone(TAIPEI):%H:%M}" if observed and kind in ("radar", "industry_map", "zone") else ""
        if kind == "radar" and event.get("event_key") == "radar_entered":
            names = radar_names(event)
            line = f'{len(names)} 檔：' + "、".join(names[:5]) + ("…" if len(names) > 5 else "") if names else text
        elif kind == "leaderboard":
            line = "點開看各榜名次變化"
        elif rotation:
            line = "點開看概念股漲跌排行"
        else:
            line = text
        cards.append(notice_row(kind, notice_id, badge, title, line, at, detail + link))
    notes = []
    relevant_errors = [key for key in unavailable if category in ("all", key)
                       or (category == "active_etf" and key in ETF_NOTICE_TYPES)]
    if relevant_errors:
        missing = "、".join(labels[key] for key in relevant_errors)
        notes.append(f'{missing}暫時讀取失敗，可重新整理。')
    if not cards and not notes:
        notes.append("最近 14 天沒有已保存的名次變動。首次入榜後，變動會顯示在這裡。"
                     if category == "leaderboard" else "最近 14 天沒有主動式 ETF 通知。收藏個股或在 ETF 的異常偵測頁訂閱，即可看到相關通知。"
                     if category == "active_etf" else "最近 14 天你的持股與自選股沒有除權息、重大訊息、法說會或董監申報轉讓。"
                     if category == "holding_events" else "大盤轉強、買進、加碼、賣出時會顯示在這裡。"
                     if category == "swing" else "在「大家的成本」按「加入通知」，碰到壓力、站上或跌破支撐時會顯示在這裡。"
                     if category == "zone" else "這個分類最近 14 天沒有紀錄。")
    status = "".join(f'<p class="notice-center-empty" role="status">{escape(note)}</p>' for note in notes)
    # 一天一組，像手機的通知列表；每則一行，點開才看完整內容。
    cards = []
    for day, day_cards in blocks:
        cards.append(f'<h2>{escape(day)} <small>{days[day]} 則</small></h2><div class="notice-list">{"".join(day_cards)}</div>')
    source_link = ""
    if category == "active_etf":
        source_link = ('<div class="notice-etf-entry"><div><strong>主動式 ETF</strong>'
                       '<small>操作日報、自選個股異動及已訂閱的異常</small></div>'
                       '<a data-app-nav="1" href="/web/active-etf">ETF 雷達 ›</a></div>')
    elif category not in ("all", "zone") and not (category == "industry_map" and any(
            event.get("rotation") for _, _, event in events[page_start:page_start + page_size])):
        label, source = CATEGORIES[category]
        source_link = f'<a class="notice-chart-link" data-app-nav="1" href="{source}">開啟{label} ›</a>'
    pagination = ""
    if pages > 1:
        links = []
        for caption, number in (("‹ 上一頁", page - 1), ("下一頁 ›", page + 1)):
            if 1 <= number <= pages:
                links.append(f'<a data-app-nav="1" href="/web/notifications?kind={category}&amp;page={number}">{caption}</a>')
        pagination = f'<nav class="notice-pagination" aria-label="通知分頁">第 {page} / {pages} 頁 {"".join(links)}</nav>'
    hidden = "" if visible else " hidden"
    market_summary = render_us_close(us_close) if page == 1 and category == "market" else ""
    if zones and page == 1:
        from zone_alerts import waiting
        market_summary = waiting(zones) + market_summary
    return (f'<div data-notice-panel="{category}" data-count="{len(events)}" data-page="{page}" '
            f'data-notice-ids="{notification_ids(events)}"{hidden}>'
            f'{market_summary}{source_link}{status}{"".join(cards)}{pagination}</div>')


# A fresh notification fragment can arrive in a home shell opened before its
# route table was updated. Correct that shell's selection as soon as it mounts.
TODAY_NAV_COMPAT = """
<script>
(() => {
  if (location.pathname !== '/web/notifications') return;
  document.querySelectorAll('.app-bottom-nav [data-app-nav-key], .top-nav [data-app-nav-key]').forEach(link => {
    const today = link.dataset.appNavKey === 'portfolio';
    link.classList.toggle('on', today);
    if (today) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  window.StockBotExperience?.sync();
})();
</script>
"""


HEADER_CSS = """
html body#stockbot-app #stockbot-shell > .wrap > .app-header > .app-header-actions{
  position:relative;grid-area:account;align-self:center;justify-self:end;display:flex;align-items:center;
  height:46px;border:1px solid var(--ui-line,#d3dee5);border-radius:24px;
  background:var(--ui-surface,#fff);box-sizing:border-box
}
html body#stockbot-app #stockbot-shell > .wrap > .app-header > .app-header-actions > a{
  position:static!important;inset:auto!important;transform:none!important;
  display:grid!important;place-items:center;min-width:44px;height:44px;min-height:44px!important;
  padding:0!important;margin:0!important;border:0!important;box-shadow:none!important;
  background:transparent!important;color:var(--ui-ink,#18374a)
}
html body#stockbot-app #stockbot-shell > .wrap > .app-header > .app-header-actions > a + a{
  border-radius:0;border-inline-start:1px solid var(--ui-line,#d3dee5)!important
}
.app-header-actions .app-account-link::after,.app-header-actions .app-account-link span{display:none!important}
.app-header-actions a:focus-visible{outline:2px solid currentColor;outline-offset:-3px}
.app-notice-link .app-notice-dot{position:absolute;top:8px;right:7px;width:9px;height:9px;
  border-radius:50%;background:#d02139;box-shadow:0 0 0 2px var(--ui-surface,#fff);pointer-events:none}
.app-notice-link .app-notice-dot[data-notice-count]{
  top:3px;right:4px;width:auto;min-width:16px;height:16px;padding:0 3px;border-radius:9px;
  display:grid;place-items:center;color:#fff;font-size:9px;font-weight:850;line-height:1;
}
.app-notice-link .app-notice-dot[hidden]{display:none!important}
"""

CENTER_CSS = """
/* The rendered feed also arrives in app shells opened before a deployment.
   Suppress the shell's page overlays while the user is reading this feed. */
html body#stockbot-app:has(#app-page-content .notice-center) :is(#page-nav-loader,#page-nav-progress-card){
  display:none!important
}
.notice-center{max-width:720px;margin:0 auto;color:var(--ui-ink,#18374a)}
.notice-center-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;padding:4px 2px}
.notice-center h2,.notice-center article p,.notice-center article small{
  color:var(--ui-muted,#556d7e);font-size:.86rem
}
.notice-center a{font-weight:750;color:inherit}
.notice-center-tabs{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:5px;
  padding:5px;margin:10px 0 18px;border-radius:15px;background:var(--ui-surface,#fff);
  border:1px solid var(--ui-line,#d3dee5)}
.notice-center-tabs a{display:grid;place-items:center;min-height:44px;text-decoration:none;border-radius:10px;font-size:.9rem}
.notice-center-tabs small,.notice-period small{display:block;font-size:.76rem;opacity:.8}
.notice-period{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px;padding:8px 2px 0}
.notice-period strong{font-size:.9rem}
.notice-tools{display:flex;align-items:center;gap:6px}
.notice-tools .notice-mark-all[hidden]{display:none!important}
.notice-tools .notice-mark-all,.notice-refresh,.notice-home-link{padding:9px 10px;min-height:44px;display:inline-flex;
  align-items:center;box-sizing:border-box;font-size:.86rem;border:1px solid var(--ui-line,#d3dee5);border-radius:12px;
  background:var(--ui-surface,#fff);text-decoration:none}
html body#stockbot-app #app-page-content .notice-tools button.notice-mark-all{
  color:#244b65!important;-webkit-text-fill-color:#244b65!important;
  background:#e4eef5!important;border:1px solid #9bb6c9!important;
  opacity:1!important;font-weight:750;white-space:nowrap;cursor:pointer
}
html body#stockbot-app #app-page-content .notice-tools button.notice-mark-all:active{
  background:#d4e5ef!important
}
.notice-center .notice-home-link{gap:6px;white-space:nowrap;color:#244b65;background:#e4eef5;border-color:#9bb6c9}
.notice-home-link [aria-hidden]{font-size:1.18rem;line-height:1}
.notice-center-tabs a[data-notice-tab]{position:relative}
.notice-center-tabs a[data-unread=true]::before{content:"";position:absolute;top:7px;right:6px;width:6px;height:6px;
  border-radius:50%;background:#d02139}
.notice-center [data-notice-panel][hidden]{display:none!important}
html body#stockbot-app #app-page-content .notice-center-tabs a[data-notice-tab]{
  background:transparent!important;color:var(--ui-ink,#18374a)!important;
  -webkit-text-fill-color:currentColor!important;-webkit-tap-highlight-color:transparent;
  box-shadow:none!important;border-color:transparent!important;filter:none!important;
  touch-action:manipulation
}
html body#stockbot-app #app-page-content .notice-center-tabs a[data-notice-tab][aria-current=page]{
  background:#e4eef5!important;color:#244b65!important;box-shadow:inset 0 0 0 1px #9bb6c9!important
}
html body#stockbot-app #app-page-content .notice-center-tabs a[data-notice-tab] small{
  color:inherit!important;-webkit-text-fill-color:currentColor!important;opacity:.86
}
html body#stockbot-app #app-page-content .notice-center-tabs a[data-notice-tab]:active{
  box-shadow:inset 0 0 0 2px currentColor!important
}
.notice-center-tabs a:focus-visible{outline:2px solid currentColor;outline-offset:-3px}
.notice-center-tabs:has([data-notice-tab=active_etf]){grid-template-columns:repeat(4,minmax(0,1fr))}
.notice-center-tabs a[data-notice-tab=active_etf]{grid-column:span 2}
@media(max-width:540px){.notice-center-tabs{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:540px){
  .notice-center-tabs:has([data-notice-tab=active_etf]){grid-template-columns:repeat(3,minmax(0,1fr))}
  .notice-center-tabs a[data-notice-tab=active_etf]{grid-column:auto}
  .notice-center-tabs a:last-child:nth-child(3n+1){grid-column:1/-1}
}
.notice-etf-entry,.notice-etf-card{
  --notice-etf-accent:var(--ui-blue,#397dba);
  --notice-etf-soft:color-mix(in srgb,var(--notice-etf-accent) 10%,var(--ui-surface,#fff));
}
.notice-etf-entry{display:flex;align-items:center;justify-content:space-between;gap:8px 12px;
  flex-wrap:wrap;padding:12px 14px;margin-bottom:12px;border-radius:15px;
  border:1px solid var(--ui-line,#d3dee5);background:var(--notice-etf-soft)}
.notice-etf-entry small{display:block;color:var(--ui-muted,#556d7e);font-size:.75rem}
.notice-etf-entry a,.notice-etf-action{min-height:44px;display:inline-flex;align-items:center;gap:8px;text-decoration:none}
.notice-etf-card[data-etf-tone=anomaly]{--notice-etf-accent:#9b651b}
.notice-center article.notice-etf-card{padding:13px 14px;box-shadow:0 2px 10px #183b560a}
.notice-etf-card .notice-card-meta b{background:var(--notice-etf-soft);color:var(--notice-etf-accent)}
.notice-etf-card .notice-card-meta time{color:var(--ui-muted,#556d7e);font-size:.75rem;white-space:nowrap}
.notice-etf-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:9px 0}
.notice-etf-stats div{min-width:0;padding:7px 6px;background:var(--notice-etf-soft);border-radius:9px;text-align:center}
.notice-etf-stats dt{font-size:.72rem;color:var(--ui-muted,#556d7e)}
.notice-etf-stats dd{margin:2px 0 0;font-weight:750;white-space:nowrap;font-variant-numeric:tabular-nums}
.notice-etf-card .notice-etf-reports{padding:0;margin:0;list-style:none}
.notice-etf-reports a{display:grid;grid-template-columns:minmax(0,1fr) auto auto;align-items:center;
  min-height:46px;gap:8px;border-bottom:1px solid var(--ui-line,#d3dee5);text-decoration:none}
.notice-etf-reports a span:first-child{display:grid;min-width:0;gap:1px;overflow-wrap:anywhere}
.notice-etf-reports a b{font-size:.78rem;white-space:nowrap}
.notice-etf-card .notice-etf-action{width:100%;justify-content:space-between;margin-top:5px;color:var(--notice-etf-accent)}
.notice-etf-directions{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.notice-etf-directions span{border-radius:8px;padding:5px 9px;font-size:.8rem;color:var(--notice-etf-direction);
  background:color-mix(in srgb,var(--notice-etf-direction) 11%,var(--ui-surface,#fff))}
.notice-etf-directions [data-direction=up]{--notice-etf-direction:#ad3440}
.notice-etf-directions [data-direction=down]{--notice-etf-direction:#08745c}
:root[data-ui-theme=night] .notice-etf-card[data-etf-tone=anomaly]{--notice-etf-accent:#efb568}
:root[data-ui-theme=night] .notice-etf-directions [data-direction=up]{--notice-etf-direction:#ff939a}
:root[data-ui-theme=night] .notice-etf-directions [data-direction=down]{--notice-etf-direction:#74dbbd}
.notice-center article h4{margin:16px 0 6px;font-size:.92rem;color:inherit}
.notice-rotation-ranks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin:6px 0}
.notice-rotation-ranks>div{min-width:0;padding:8px;border:1px solid var(--ui-line,#d3dee5);border-radius:9px}
.notice-center .notice-rotation-ranks h5{margin:0;font-size:.76rem;color:var(--ui-muted,#556d7e)}
.notice-rotation-ranks ul{list-style:none;margin:4px 0 0;padding:0}
.notice-rotation-ranks li{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:baseline;gap:2px 6px;
  padding:5px 0;border-top:1px solid var(--ui-line,#d3dee5);font-size:.78rem}
.notice-rotation-ranks li>span{display:grid;gap:2px;min-width:0}
.notice-rotation-ranks li small{font-size:.7rem;color:var(--ui-muted,#556d7e)}
.notice-rotation-ranks a{overflow-wrap:anywhere}.notice-rotation-ranks li b{white-space:nowrap}
@media(max-width:560px){.notice-rotation-ranks{grid-template-columns:minmax(0,1fr)}}
.notice-center article .notice-signed[data-tone=up]{color:#aa3430;-webkit-text-fill-color:currentColor}
.notice-center article .notice-signed[data-tone=down]{color:#167361;-webkit-text-fill-color:currentColor}
.notice-center article .notice-rotation-arrow{color:var(--ui-muted,#556d7e);-webkit-text-fill-color:currentColor}
.notice-market-context{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);
  gap:8px;margin:10px 0 0}
.notice-market-context>span{display:grid;gap:3px;padding:8px 10px;border-radius:9px;
  background:var(--ui-surface-soft,#edf2f8);color:var(--ui-muted,#556d7e);font-size:.76rem}
.notice-market-context b{color:var(--ui-ink,#18374a);font-size:.89rem;font-variant-numeric:tabular-nums}
.notice-rotation-breadth{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:10px 0}
.notice-rotation-breadth span{padding:7px 4px;text-align:center;border-radius:8px;background:var(--ui-surface-soft,#edf2f8);font-size:.79rem}
.notice-rotation-breadth b{font-variant-numeric:tabular-nums}
.notice-center .im-rotation-callouts{list-style:none;padding:0;margin:8px 0 12px}
.notice-center .im-rotation-callouts li{display:grid;grid-template-columns:4em minmax(0,1fr) auto;gap:3px 6px;align-items:center;padding:8px 0;border-top:1px solid var(--ui-line)}
.notice-center .im-rotation-callouts li a{overflow-wrap:anywhere}
.notice-center .im-rotation-callouts li b{font-size:.8rem;white-space:nowrap}
.notice-center .im-rotation-comparison{grid-column:2/-1;font-size:.75rem;color:var(--ui-muted,#556d7e);font-variant-numeric:tabular-nums}
.notice-center .notice-rotation-link{display:flex;align-items:center;justify-content:space-between;min-height:44px;padding:0 11px;border-radius:9px;text-decoration:none;background:#e4eef5;color:#244b65!important}
.notice-center h2{margin:20px 0 8px;padding-inline:3px}
.notice-center article,.notice-center-empty{margin:0 0 8px;padding:14px 16px;border-radius:15px;
  background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#d3dee5)}
.notice-center article h3{margin:3px 0;font-size:1rem;color:inherit}
.notice-card-meta{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:7px}
.notice-card-meta b{font-size:.78rem;padding:3px 8px;border-radius:7px;background:#edf2f8;color:#295874}
article[data-kind=radar] .notice-card-meta b{background:#e8f2f0;color:#246459}
article[data-kind=blackhorse] .notice-card-meta b{background:#fbf0df;color:#805018}
article[data-kind=leaderboard] .notice-card-meta b{background:#f5ecd4;color:#795515}
.notice-center article[data-kind=leaderboard] .notice-leaderboard-rows{margin-top:12px;border-top:1px solid var(--ui-line,#d3dee5)}
.notice-center article[data-kind=leaderboard] a.notice-leaderboard-row{
  display:grid;grid-template-columns:minmax(48px,1fr) minmax(76px,1.35fr) auto 8px;
  align-items:center;gap:6px;padding:9px 0;min-height:56px;border-bottom:1px solid var(--ui-line,#d3dee5);
  font-variant-numeric:tabular-nums;text-decoration:none;color:inherit}
.notice-center article[data-kind=leaderboard] a.notice-leaderboard-row:last-child{border-bottom:0}
.notice-center article[data-kind=leaderboard] a.notice-leaderboard-row:focus-visible{outline:2px solid currentColor;outline-offset:2px}
.notice-center article[data-kind=leaderboard] a.notice-leaderboard-row:active{background:var(--ui-surface-soft,#edf2f8)}
.notice-center .notice-leaderboard-row small{display:block;font-size:.69rem;font-weight:600;line-height:1.35}
.notice-center .notice-leaderboard-period>strong{font-size:.88rem}
.notice-center .notice-leaderboard-rank>span{display:flex;align-items:baseline;gap:4px;white-space:nowrap}
.notice-center .notice-leaderboard-rank>span>strong{font-size:1.10rem}
.notice-center .notice-leaderboard-rank samp,.notice-center .notice-leaderboard-rank>span>span{font:inherit;font-size:.75rem;color:var(--ui-muted,#556d7e)}
.notice-center .notice-leaderboard-rank[data-tone=up] :is(strong,small){color:#aa3430}
.notice-center .notice-leaderboard-rank[data-tone=down] :is(strong,small){color:#167361}
.notice-center .notice-leaderboard-return{text-align:right;white-space:nowrap}
.notice-center .notice-leaderboard-chevron{color:var(--ui-muted,#556d7e)}
@media(max-width:360px){
  .notice-center article[data-kind=leaderboard]{padding-inline:12px}
  .notice-center article[data-kind=leaderboard] a.notice-leaderboard-row{grid-template-columns:minmax(42px,1fr) minmax(75px,1.25fr) auto 6px;gap:5px}
}
.notice-center dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:10px 0 2px}
.notice-center dl div{background:var(--ui-page,#edf1f4);padding:6px;border-radius:8px}
.notice-center dt{font-size:.72rem;color:var(--ui-muted,#556d7e)}
.notice-center dd{margin:2px 0 0;font-size:.9rem;font-weight:750;font-variant-numeric:tabular-nums}
.notice-center article p{margin:6px 0 0;line-height:1.6;overflow-wrap:anywhere}
.notice-chart-link{display:inline-flex;align-items:center;min-height:44px;margin-bottom:-7px;font-size:.86rem}
.notice-pagination{display:flex;align-items:center;gap:14px;margin:12px 0}
.notice-pagination a{display:inline-flex;align-items:center;min-height:44px}
.notice-us-close dl{grid-template-columns:repeat(2,minmax(0,1fr))}
.notice-us-close dd{display:grid;gap:2px}
.notice-us-close dd span{font-size:.79rem}
.notice-us-close .notice-chart-link{margin-inline-start:10px}
.notice-stocks{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}
.notice-stocks a{display:inline-flex;align-items:center;min-height:32px;padding:3px 7px;
  border-radius:7px;background:var(--ui-surface-soft,#e4eef5);font-size:.75rem;text-decoration:none}
.notice-changes{display:grid;gap:5px;margin-top:8px}
.notice-change{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 7px;align-items:baseline;
  padding:7px 9px;border-radius:8px;background:var(--ui-surface-soft,#edf2f8);font-size:.8rem}
.notice-change i{font-style:normal;color:var(--ui-muted,#556d7e);padding-inline:2px}
.notice-change b{font-variant-numeric:tabular-nums}
.notice-change small{grid-column:2;text-align:right}
.notice-signal-list{list-style:none;margin:8px 0;padding:0;display:grid;gap:5px}
.notice-signal-list li{display:grid;gap:3px;padding:7px 9px;border-radius:8px;background:var(--ui-surface-soft,#edf2f8)}
.notice-signal-list a{width:fit-content;font-size:.88rem}
.notice-signal-list b{font-size:.8rem}
.notice-center .notice-factor-note{font-size:.75rem}
.notice-center .notice-radar-day li{grid-template-columns:minmax(0,1fr) auto;align-items:baseline;gap:2px 8px}
.notice-center .notice-radar-day li>b{text-align:right;white-space:nowrap}
.notice-center .notice-radar-day li>small{grid-column:1/-1}
/* 手機通知列表 */
.notice-center .notice-list{display:grid;gap:0;border-radius:16px;overflow:hidden;
  border:1px solid var(--ui-line,#d3dee5);background:var(--ui-surface,#fff)}
.notice-center article.notice-row{margin:0;padding:0;border:0;border-radius:0;background:transparent;box-shadow:none}
.notice-center article.notice-row+article.notice-row{border-top:1px solid var(--ui-line,#d3dee5)}
.notice-row>details>summary{display:grid;grid-template-columns:38px minmax(0,1fr) 14px;align-items:center;gap:11px;
  padding:11px 12px 11px 13px;list-style:none;cursor:pointer;-webkit-tap-highlight-color:transparent}
.notice-row>details>summary::-webkit-details-marker{display:none}
.notice-row>details>summary::after{content:"›";font-size:1.25rem;line-height:1;color:var(--ui-muted,#556d7e);transition:transform .2s}
.notice-row>details[open]>summary::after{transform:rotate(90deg)}
.notice-row>details>summary:active{background:var(--ui-surface-soft,#edf2f8)}
.notice-row .nr-icon{display:grid;place-items:center;width:38px;height:38px;border-radius:11px;font-weight:800;font-size:.95rem;
  color:#fff;background:#3f6f95}
.notice-row[data-kind=radar] .nr-icon{background:#2f8a78}
.notice-row[data-kind=blackhorse] .nr-icon{background:#b0731f}
.notice-row[data-kind=market] .nr-icon{background:#3e6fa8}
.notice-row[data-kind=industry_map] .nr-icon{background:#7a5ea6}
.notice-row[data-kind=leaderboard] .nr-icon{background:#a8842a}
.notice-row[data-kind=zone] .nr-icon{background:#2f6f9f}
.notice-row[data-kind^=etf] .nr-icon{background:#397dba}
.notice-row .nr-main{display:grid;gap:1px;min-width:0}
.notice-center .notice-row .notice-card-meta{margin:0;gap:6px}
.notice-center .notice-row .notice-card-meta b{padding:0;background:none!important;font-size:.74rem;color:var(--ui-muted,#556d7e)!important}
.notice-center .notice-row .notice-card-meta time{font-size:.74rem;color:var(--ui-muted,#556d7e);font-variant-numeric:tabular-nums}
.notice-row .nr-title{font-size:.95rem;line-height:1.35;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.notice-row .nr-line{font-size:.82rem;line-height:1.35;color:var(--ui-muted,#556d7e);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.notice-row .nr-body{padding:0 14px 14px 62px}
.notice-row .nr-body>:first-child{margin-top:0}
.notice-row .notice-etf-card{padding:0}
.notice-center h2 small{font-weight:500;margin-inline-start:6px}
@media(max-width:380px){.notice-row .nr-body{padding-left:14px}}
.notice-center details.notice-day{margin:8px 0}
.notice-center details.notice-day>summary{display:flex;align-items:center;justify-content:space-between;gap:8px;
  min-height:48px;padding:0 14px;border-radius:13px;border:1px solid var(--ui-line,#d3dee5);
  background:var(--ui-surface,#fff);list-style:none;cursor:pointer;font-size:.9rem}
.notice-center details.notice-day>summary::-webkit-details-marker{display:none}
.notice-center details.notice-day>summary::after{content:"›";font-size:1.2rem;color:var(--ui-muted,#556d7e);transition:transform .2s}
.notice-center details.notice-day[open]>summary::after{transform:rotate(90deg)}
.notice-center details.notice-day>summary small{margin-inline-start:auto;color:var(--ui-muted,#556d7e)}
.notice-center details.notice-day[open]>summary{margin-bottom:8px}
"""
