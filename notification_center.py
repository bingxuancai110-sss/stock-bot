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

from snapshot_cache import CACHE


CATEGORIES = {
    "price": ("到價提醒", "/web/stocks"),
    "industry_map": ("產業地圖", "/web/industry-map"),
    "radar": ("雷達", "/web/workbench?tab=雷達"),
    "leaderboard": ("排行榜", "/web/leaderboard"),
    "etf_reports": ("ETF 日報", "/web/active-etf?view=reports"),
    "etf_lookup": ("ETF 買賣自選股", "/web/active-etf?view=lookup"),
    "etf_anomaly": ("ETF 異常", "/web/active-etf?view=research&research=anomaly"),
    "holding_events": ("持股事件", "/web/positions"),
    "swing": ("波段", "/web/workbench?tab=波段"),
    "trim": ("加減碼", "/web/positions?view=trim"),
    "zone": ("支撐壓力", "/web/stocks"),
    "review": ("回顧", "/web/review"),
}
# 你的：和自己的持股、自選或按過的「加入通知」有關，一則一列，也只有這些算進鈴鐺的未讀數。
MINE = ("review", "trim", "price", "zone", "swing", "holding_events", "etf_anomaly", "etf_lookup", "leaderboard")
# 自己股票的例行公告（子公司、捐贈、人事稽核之類）：列在後面給想看的人看，不算未讀。
ROUTINE = "routine"
AHEAD = "ahead"      # 不是通知，是最上面的「接下來」
# 其他（雷達、ETF 日報、產業地圖）每天都有、和你買什麼無關，一天合成一列「市場動態」。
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
    if category == AHEAD:
        return read_ahead(cur, uid, today)
    if category == "price":
        from price_alerts import read_hits
        return read_hits(cur, uid, since)
    if category == "zone":
        return read_zone_events(cur, uid, since)
    if category == "trim":
        # 有庫存的人才看得到：這是「你的持股要不要加減」。
        cur.execute("SELECT 1 FROM positions WHERE user_id = %s AND shares > 0 LIMIT 1", (str(uid),))
        if not cur.fetchone():
            return []
        return [(item["day"], item) for item in _snapshot(cur, "trim_signal:state").get("news") or []
                if item["day"] >= since.isoformat()]
    if category == "swing":
        cur.execute("SELECT payload->'news' FROM shared_data_snapshots WHERE snapshot_key IN ('swing_list:state', 'monthly_list:state')")
        # 每月換的代號前面加記號，免得同一天和每週換選到同一檔時互相蓋掉
        return [(event["day"], {**event, "event_key": f'month:{event["event_key"]}'} if event.get("mode") == "month" else event)
                for row in cur.fetchall() for event in row[0] or [] if event["day"] >= since.isoformat()]
    if category == "industry_map":
        from industry_map_store import completed_closes

        return [(str(day), {"title": "產業地圖收盤紀錄已存檔",
                            "detail": "上市、上櫃收盤資料已存齊。",
                            "observed_at": saved.isoformat() if saved else ""})
                for day, saved in completed_closes(cur, since, today)]
    if category != "radar":
        return []
    keys = [RADAR_PREFIX + (since + timedelta(days=i)).isoformat() for i in range(14)]
    cur.execute("""
        SELECT event_day, title, detail, observed_at, evidence, event_key, stocks FROM (
            SELECT snapshot_date AS event_day, NULL::text AS observed_at, title, detail,
                   id::text AS event_id, evidence, event_key, NULL::jsonb AS stocks
            FROM premarket_events
            WHERE snapshot_date BETWEEN %s AND %s AND category IN ('radar', 'breakout') AND user_id IS NULL
            UNION ALL
            SELECT s.data_date, event.value->>'observed_at', event.value->>'title',
                   event.value->>'detail', event.key, event.value->'evidence', event.value->>'event_key',
                   event.value->'stocks'
            FROM shared_data_snapshots s CROSS JOIN LATERAL jsonb_each(s.payload) AS event
            WHERE s.snapshot_key = ANY(%s)
        ) feed
        ORDER BY event_day DESC, observed_at DESC NULLS LAST, event_id DESC LIMIT 400
    """, (since, today, keys))
    events = []
    seen = set()
    for day, title, detail, observed_at, evidence, event_key, stocks in cur.fetchall():
        if observed_at:
            # Older snapshots embedded the batch time in the text and used a new
            # database key on every scan. Collapse identical historical messages.
            comparable = re.sub(r"^盤中 \d\d:\d\d · ", "", detail or "")
            key = (day, title, comparable, json.dumps(evidence or {}, ensure_ascii=False, sort_keys=True))
            if key in seen:
                continue
            seen.add(key)
        events.append((str(day), dict(title=title, detail=detail, observed_at=observed_at,
                                      evidence=evidence or {}, event_key=event_key, stocks=stocks)))
    # 上面是 2026-12 以前盤中一批一批掃的舊紀錄；現在一天一則，跟著收盤後的強勢排行走。
    news = [(item["day"], item) for item in _snapshot(cur, "strength_list:board").get("news") or [] if item["day"] >= since.isoformat()]
    return sorted(news + focus_radar_feed(events), key=lambda pair: pair[0], reverse=True)[:120]


def read_zone_events(cur, uid, since):
    """自己加入的支撐壓力提醒：碰到、站上、盤中跌破、收盤跌破各一則。"""
    from zone_alerts import notice
    if uid is None:
        return []
    cur.execute("""SELECT code, name, kind, day, price, high, stop, created_at FROM zone_alert_events
                   WHERE user_id = %s AND day >= %s ORDER BY id DESC LIMIT 120""", (str(uid), since))
    keys = ("code", "name", "kind", "day", "price", "high", "stop", "at")
    rows = [dict(zip(keys, row)) for row in cur.fetchall()]
    return [(str(row["day"]), notice({**row, "at": row["at"].isoformat()})) for row in rows]


def _held(cur, uid):
    """{代號: 股數}：持股加自選股，只在自選的股數是 0。"""
    cur.execute("""
        SELECT code, shares FROM positions WHERE user_id = %s AND shares > 0
        UNION ALL SELECT code, 0 FROM watchlists WHERE user_id = %s
    """, (str(uid), str(uid)))
    held = {}
    for code, shares in cur.fetchall():
        held[str(code)] = held.get(str(code), 0) + shares
    return held


def _snapshot(cur, key):
    """讀一份共享快照；內容和上次一樣時資料庫不會再整包送一次。"""
    row = CACHE.read(cur, [key]).get(key)
    return (row and row[2]) or {}


def read_ahead(cur, uid, today):
    """「接下來」：自己的股票 30 天內的除權息和法說會。"""
    from company_events import STORE_KEY, upcoming
    if uid is None or not (held := _held(cur, uid)):
        return []
    return upcoming(_snapshot(cur, STORE_KEY), _snapshot(cur, "exdiv_schedule:v1").get("items"), held, today)


def read_holding_events(cur, uid, since):
    """持股或自選股的除權息、重大訊息、法說會、董監申報轉讓（公司動態事件庫）。"""
    from company_events import STORE_KEY, events_for_codes, notice_event
    if uid is None or not (held := _held(cur, uid)):
        return []
    store = _snapshot(cur, STORE_KEY)
    return [(ev.get("notice_day") or ev.get("day"), notice_event(ev, held[ev["code"]]))
            for ev in events_for_codes(store, held, since)][:120]


OPEN_DAYS = 3      # 最近幾個有消息的日子直接攤開，更早的收起來
# 圖示：(線條, 是否實心)。實心的是要你看價位或買賣的，淺色的知道就好。
ICONS = {
    "review": ("M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M10 8.5v7l5.5-3.5z", True),
    "price": ("M18 9a6 6 0 0 0-12 0c0 6-2 6-2 8h16c0-2-2-2-2-8M10 20.5h4", True),
    "zone": ("M3 8h18M4 19l5-6 4 3 7-12", True),
    "swing": ("M7 20V5m0 0L3.5 8.5M7 5l3.5 3.5M17 4v15m0 0-3.5-3.5M17 19l3.5-3.5", True),
    "trim": ("M4 19h16M7 15l4-5 3 3 5-7M19 6v4M19 6h-4", True),
    "holding_events": ("M4 10v4h3l7 4V6l-7 4zM17.5 9.5a4 4 0 0 1 0 5M7 14l1 5h2.5", True),
    "etf_anomaly": ("M12 4 3 20h18zM12 10v4m0 3v.01", False),
    "etf_lookup": ("M11 4a8.5 8.5 0 1 0 9 9h-9zM15 3.5a8 8 0 0 1 5.5 5.5H15z", False),
    "leaderboard": ("M4 20v-6h5v6M9 20V7h6v13M15 20v-9h5v9M2.5 20h19", False),
    ROUTINE: ("M6 3h8l4 4v14H6zM9.5 11h5M9.5 15h5", False),
    "digest": ("M4 20V11M10 20V5M16 20v-7M21.5 20h-19", False),
}
REFRESH, SETTINGS = "M20 12a8 8 0 1 1-2.4-5.7M20 4v4.5h-4.5", "M4 8h8.5M17.5 8H20M15 5.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5M4 16h2.5M11.5 16H20M9 13.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5"


def _svg(path):
    return ('<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="{path}"/></svg>')


def notice_row(kind, ids, title, line, *, at="", href="", links=()):
    """像手機通知列表的一列。只有一件事就整列點下去直接到那一頁；links 有好幾件才展開來選。"""
    path, solid = ICONS[kind]
    clock = f'<time>{escape(at)}</time>' if at else ""
    face = (f'<span class="nr-icon"{" data-solid" if solid else ""}>{_svg(path)}</span><span class="nr-main">'
            f'<span class="notice-card-meta"><strong class="nr-title">{escape(title)}</strong>{clock}</span>'
            f'{f"""<span class="nr-line">{escape(line)}</span>""" if line else ""}</span>')
    if href:
        inner = f'<a class="nr-go" data-app-nav="1" href="{href}">{face}<i aria-hidden="true">›</i></a>'
    else:
        body = "".join(f'<a class="nr-link" data-app-nav="1" href="{to}"><span><b>{escape(name)}</b>{f"<small>{escape(more)}</small>" if more else ""}</span>'
                       f'<i aria-hidden="true">›</i></a>' for name, more, to in links)
        inner = f'<details><summary>{face}</summary><div class="nr-body">{body}</div></details>'
    mark = f' data-notice-id="{ids[0]}" data-ids="{" ".join(ids)}"' if ids else ""
    return f'<article class="notice-row" data-kind="{kind}"{mark}>{inner}</article>'


def _href(path, **params):
    return escape(path + ("?" + urlencode(params) if params else ""), quote=True)


def _names(names, limit=3):
    names = list(dict.fromkeys(names))
    return "、".join(names[:limit]) + (f" 等 {len(names)} 檔" if len(names) > limit else "")


def _plain(kind, event):
    """一則「你的通知」：(股票或基金名, 標題, 摘要, 點過去的網址)。"""
    title, detail, key = event["title"], event.get("detail") or "", event.get("event_key") or ""
    if kind == "review":
        return title, title, detail, _href("/web/review", open=key)
    if kind == "price":
        from price_alerts import link
        return event["name"], title, detail, escape(link(event["code"]), quote=True)
    if kind == "zone":
        from zone_alerts import link
        return event["title"].split(" ")[0], title, detail, escape(link(event["code"]), quote=True)
    if kind == "trim":
        return "大盤", title, detail, escape(CATEGORIES["trim"][1], quote=True)
    if kind == "swing":
        monthly = event.get("mode") == "month"
        return title, f'{"每月換" if monthly else "波段"}{title}', detail, escape(CATEGORIES["swing"][1] + ("&mode=month" if monthly else ""), quote=True)
    if kind in ("holding_events", ROUTINE):
        code = (event.get("evidence") or {}).get("code") or ""
        name = title.split("｜")[0].removesuffix(f" {code}")
        return name, event.get("headline") or f'{name} {event.get("badge") or "持股事件"}', event.get("brief") or detail, _href("/web/stock-analysis", code=code)
    if kind == "etf_anomaly":
        return title.split("｜")[0], title, detail, _href("/web/active-etf", view="research", research="anomaly", fund=key, back=ETF_NOTICE_URL)
    name = title.removesuffix("持股異動")
    if event.get("up") is not None and event.get("down") is not None:
        up, down = int(event["up"]), int(event["down"])
        # 只有一邊在動時直接講幾檔，不然 1 檔加碼也會寫成「多數」。
        title = f'{name} ' + (f"{up} 檔 ETF 加碼" if up and not down else f"{down} 檔 ETF 減碼" if down and not up
                              else "多數 ETF 加碼" if up > down else "多數 ETF 減碼" if down > up else "ETF 有買有賣")
        detail = f"{up} 檔加碼、{down} 檔減碼"
    return name, title, detail, _href("/web/active-etf", view="lookup", q=key)


def _rank_links(changes):
    """自己的排名，一個榜一行：升到或退到第幾名、原本第幾名、期間報酬。"""
    links = []
    for board, (label, window) in LEADERBOARD_BOARDS.items():
        if not (item := changes.get(board)):
            continue
        rank, old, pct = item["rank"], item["old_rank"], item["return_pct"]
        move = f'{"升到" if rank < old else "退到"}第 {rank} 名' if old is not None else f"第 {rank} 名"
        more = [f"原本第 {old} 名" if old is not None else item["status"], f"{window}報酬 {pct:+.2f}%" if pct is not None else ""]
        links.append((f"{label}{move}", "，".join(filter(None, more)), f"/web/leaderboard?board={board}"))
    return links


def mine_rows(day, kind, events):
    """同一天同一類：一兩則各一列，直接點過去；再多就合成一列，展開來選。ETF、排名和例行公告兩則就合。"""
    label = "例行公告" if kind == ROUTINE else CATEGORIES[kind][0]
    ids = [] if kind == ROUTINE else list(dict.fromkeys(notification_id(day, kind, event) for event in events))
    if kind == "leaderboard":
        links = [link for event in events for link in _rank_links(event["leaderboard"])]
        if len(links) == 1:
            title, line, href = links[0]
            return notice_row(kind, ids, title, line, href=href)
        return notice_row(kind, ids, "我的排名變動", "、".join(title for title, *_ in links), links=links)
    items = [_plain(kind, event) for event in events]
    if len(items) <= (1 if kind in ("etf_lookup", ROUTINE) else 2):
        rows = []
        for event, (_name, title, line, href) in zip(events, items):
            at = _instant(event.get("observed_at")) if kind in ("price", "zone") else None
            rows.append(notice_row(kind, ids and [notification_id(day, kind, event)], title, line, href=href,
                                   at=f"{at.astimezone(TAIPEI):%H:%M}" if at else ""))
        return "".join(rows)
    line = _names([name for name, *_ in items])
    if kind == "etf_lookup":
        more = [name for name, title, *_ in items if title.endswith("加碼")]
        less = [name for name, title, *_ in items if title.endswith("減碼")]
        line = "；".join(f"{word} {_names(names, 2)}" for word, names in (("加碼", more), ("減碼", less)) if names) or line
    if kind in ("price", "holding_events"):
        line = "、".join(title for _name, title, *_ in items)
    return notice_row(kind, ids, f"{label} {len(items)} 則", line, links=[item[1:] for item in items])


def market_row(day, feeds):
    """市場消息一天一列：雷達、ETF 日報、產業輪動各一行，點了直接到那一頁。"""
    lines = []
    names = dict(pair for event in feeds.get("radar", ()) for pair in radar_names(event))
    if names:
        shown = list(names.values())
        lines.append(("雷達", f"{len(names)} 檔新上榜", "、".join(shown[:4]) + ("…" if len(shown) > 4 else ""), escape(CATEGORIES["radar"][1], quote=True)))
    for event in feeds.get("etf_reports", ())[:1]:
        funds = event.get("funds") or []
        lines.append(("ETF 日報", f'{event["fund_count"]} 檔有異動', "、".join(fund["name"] for fund in funds[:2]) + ("…" if len(funds) > 2 else ""),
                      _href("/web/active-etf", view="reports", date=day)))
    for event in feeds.get("industry_map", ())[:1]:
        gainers = [row["name"] for row in (event.get("rotation") or {}).get("gainers", ())]
        lines.append(("產業輪動", "收盤排行", "領漲 " + "、".join(gainers[:3]) if gainers else "", _href("/web/industry-map", refresh=1, closing=day)))
    if not lines:
        return ""
    return notice_row("digest", [], "市場動態", "、".join(f"{label} {fact}" for label, fact, *_ in lines),
                      links=[(f"{label}　{fact}", more, href) for label, fact, more, href in lines])


def radar_names(event):
    evidence = event.get("evidence") or {}
    rows = event.get("stocks") or evidence.get("stocks") or []
    names = {row.get("code"): row.get("name") for row in rows if isinstance(row, dict)}
    codes = evidence.get("codes") if isinstance(evidence.get("codes"), list) else [evidence.get("code")]
    return [(code, str(names.get(code) or code)) for code in dict.fromkeys(codes) if code]


def ahead_block(rows, today):
    """「接下來」：收合時寫最近的一件，點開照日期排。"""
    if not rows:
        return ""
    def when(day):
        ago = (_day(day) - today).days
        return "今天" if ago == 0 else "明天" if ago == 1 else f"{_day(day).month}/{_day(day).day}"
    day, name, what, _detail, _code = rows[0]
    body = "".join(f'<div class="nz-row"><a class="nz-day" data-app-nav="1" href="{_href("/web/stock-analysis", code=code)}"><time>{when(on)}<small>週{"一二三四五六日"[_day(on).weekday()]}</small></time>'
                   f'<span><b>{escape(who)} {event}</b>{f"<small>{escape(more)}</small>" if more else ""}</span></a></div>'
                   for on, who, event, more, code in rows[:12])
    return (f'<details class="nz"><summary><span>接下來 {len(rows)} 件事<small>{when(day)} {escape(name)} {what}</small></span></summary>'
            f'<div class="notice-list">{body}</div></details>')


def _day_title(day, today):
    when = _day(day)
    if not when:
        return escape(str(day))
    ago = (today - when).days
    return "今天" if ago == 0 else "昨天" if ago == 1 else f'{when.month}/{when.day} 週{"一二三四五六日"[when.weekday()]}'


def render_center(category, feeds, unavailable=(), *, allowed=None, zones=(), prices=(), today=None, pending=None):
    """一條清單、一天一組：你的通知在前，市場消息合成最後一列。category 只用來從手機通知點進來時只看那一類。

    pending：先給上一份內容時，那一份的時間（秒）；畫面會標出來，等背景更新好再換上。"""
    today = today or datetime.now(TAIPEI).date()
    known = [key for key in CATEGORIES if allowed is None or key in allowed]
    wanted = {"active_etf": ("etf_anomaly", "etf_lookup", "etf_reports")}.get(category, (category,))
    only = [key for key in wanted if key in known]
    if not only:
        category, only = "all", known
    title = "主動式 ETF" if category == "active_etf" else CATEGORIES[category][0] if category != "all" else ""
    days, mine_ids, shown_ids = {}, [], []
    for kind in known:
        for day, event in feeds.get(kind, ()):
            group = ROUTINE if kind == "holding_events" and not event.get("headline") else kind
            if group in MINE:
                mine_ids.append((day, kind, event))
            if kind in only:
                days.setdefault(str(day), {}).setdefault(group, []).append(event)
                if group in MINE:
                    shown_ids.append((day, kind, event))
    groups = []
    for day in sorted(days, reverse=True):
        rows = "".join(mine_rows(day, kind, days[day][kind]) for kind in (*MINE, ROUTINE) if kind in days[day]) + market_row(day, days[day])
        if rows:
            groups.append((sum(len(days[day].get(kind, ())) for kind in MINE), f'<h2>{_day_title(day, today)}</h2><div class="notice-list">{rows}</div>'))
    feed = "".join(html for _count, html in groups[:OPEN_DAYS])
    if older := groups[OPEN_DAYS:]:
        count = sum(count for count, _html in older)
        feed += (f'<details class="notice-older"><summary>更早 {len(older)} 天{f"，你的通知 {count} 則" if count else ""}</summary>'
                 f'{"".join(html for _count, html in older)}</details>')
    notes = []
    if missing := [CATEGORIES[key][0] for key in unavailable if key in only]:
        notes.append(f'{"、".join(missing)}暫時讀取失敗，可重新整理。')
    elif not groups:
        notes.append("最近 14 天沒有通知。")
    status = "".join(f'<p class="notice-center-empty" role="status">{note}</p>' for note in notes)
    from zone_alerts import LIST_CSS, waiting as waiting_list
    from price_alerts import waiting as waiting_prices
    waiting = (PUSH_ROW + (waiting_prices(prices) if "price" in only else "")
               + (waiting_list(zones) if "zone" in only else "")
               + (ahead_block(feeds.get(AHEAD), today) if "holding_events" in only else ""))
    filtered = (f'<p class="notice-only">只看「{title}」<a data-app-nav="1" href="/web/notifications">看全部 ›</a></p>' if category != "all" else "")
    panel = f"{waiting}{status}{feed}"
    asof = (f'<small class="notice-asof" role="status" data-notice-pending="{pending!r}">{datetime.fromtimestamp(pending, TAIPEI):%H:%M} 的內容，更新中</small>'
            if pending else "")
    return f'''<style>{CENTER_CSS}{LIST_CSS}</style><section class="notice-center" aria-label="通知台" data-notice-ids="{notification_ids(mine_ids)}">
      <div class="notice-center-head">
      <a class="notice-home-link" data-app-nav="1" href="/web/portfolio"><span aria-hidden="true">‹</span> <b data-notice-return-label>返回首頁</b></a>
      {asof}<div class="notice-tools"><a class="notice-refresh" data-app-nav="1" href="/web/notifications?kind={category}&amp;refresh=1" aria-label="重新整理">{_svg(REFRESH)}</a>
      <a class="notice-refresh" data-app-nav="1" href="/web/settings?s=notify" aria-label="通知設定">{_svg(SETTINGS)}</a></div></div>
      {filtered}<div data-notice-panel="{category}" data-page="1" data-notice-rev="{sha256(panel.encode()).hexdigest()[:16]}" data-notice-ids="{notification_ids(shown_ids)}">{panel}</div>
    </section>'''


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

# 只有收不到通知的手機看得到（push-invite.js 加上 sb-push-off），按了打開詢問卡片。
PUSH_ROW = '<button type="button" class="notice-push" data-push-open><b>手機通知還沒開</b><span>選擇要收哪些 ›</span></button>'

CENTER_CSS = """
/* The rendered feed also arrives in app shells opened before a deployment.
   Suppress the shell's page overlays while the user is reading this feed. */
html body#stockbot-app:has(#app-page-content .notice-center) :is(#page-nav-loader,#page-nav-progress-card){
  display:none!important
}
.notice-center{max-width:720px;margin:0 auto;color:var(--ui-ink,#18374a)}
.notice-center-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;padding:4px 2px}
.notice-center h2,.notice-center article small{
  color:var(--ui-muted,#556d7e);font-size:.86rem
}
.notice-center a{font-weight:750;color:inherit}
.notice-tools{display:flex;align-items:center;gap:6px}
.notice-center .notice-asof{flex:1;min-width:0;text-align:right;font-size:.76rem;color:var(--ui-muted,#556d7e)}
.notice-refresh{justify-content:center;width:44px}.notice-refresh,.notice-home-link{padding:9px 10px;min-height:44px;display:inline-flex;
  align-items:center;box-sizing:border-box;font-size:.86rem;border:1px solid var(--ui-line,#d3dee5);border-radius:12px;
  background:var(--ui-surface,#fff);text-decoration:none}
.notice-center .notice-home-link{gap:6px;white-space:nowrap;color:#244b65;background:#e4eef5;border-color:#9bb6c9}
.notice-home-link [aria-hidden]{font-size:1.18rem;line-height:1}
.notice-center h2{margin:20px 0 8px;padding-inline:3px;font-weight:700}
.notice-push{display:none}
html.sb-push-off body .notice-center .notice-push{display:flex;align-items:center;justify-content:space-between;gap:10px;width:100%;min-height:52px;
  margin:10px 0 0;padding:10px 16px;box-sizing:border-box;border:1px solid var(--ui-line,#d3dee5);border-radius:15px;
  background:var(--ui-surface,#fff);color:var(--ui-ink,#18374a);font:inherit;text-align:left;cursor:pointer}
.notice-push b{font-weight:700}.notice-push span{font-size:.88rem;color:var(--ui-muted,#556d7e)}
.notice-push[aria-busy="true"]{opacity:.6}
.notice-only{display:flex;align-items:center;justify-content:space-between;margin:10px 3px 0;font-size:.9rem;color:var(--ui-muted,#556d7e)}
.notice-only a{display:inline-flex;align-items:center;min-height:44px}
.notice-older{margin-top:18px}.notice-older>summary{display:flex;align-items:center;min-height:44px;padding-inline:3px;list-style:none;cursor:pointer;
  font-size:.88rem;font-weight:700;color:var(--ui-muted,#556d7e)}.notice-older>summary::-webkit-details-marker{display:none}
.notice-center article,.notice-center-empty{margin:0 0 8px;padding:14px 16px;border-radius:15px;
  background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#d3dee5)}
.notice-card-meta{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:7px}
/* 手機通知列表 */
.notice-center .notice-list{display:grid;gap:0;border-radius:16px;overflow:hidden;
  border:1px solid var(--ui-line,#d3dee5);background:var(--ui-surface,#fff)}
.notice-center article.notice-row{margin:0;padding:0;border:0;border-radius:0;background:transparent;box-shadow:none}
.notice-center article.notice-row+article.notice-row{border-top:1px solid var(--ui-line,#d3dee5)}
.notice-row>details>summary,.notice-row a.nr-go{display:grid;grid-template-columns:38px minmax(0,1fr) 14px;align-items:center;gap:11px;
  padding:11px 12px 11px 13px;list-style:none;cursor:pointer;text-decoration:none;-webkit-tap-highlight-color:transparent}
.nr-go>i{justify-self:center;font-style:normal;font-weight:400;font-size:1.35rem;line-height:1;color:var(--ui-muted,#556d7e)}
.notice-row>details>summary::-webkit-details-marker{display:none}
.notice-row>details>summary::after{content:"›";font-size:1.25rem;line-height:1;color:var(--ui-muted,#556d7e);transition:transform .2s}
.notice-row>details[open]>summary::after{transform:rotate(90deg)}
.notice-row>details>summary:active,.notice-row a.nr-go:active{background:var(--ui-surface-soft,#edf2f8)}
.notice-row .nr-icon{position:relative;display:grid;place-items:center;width:38px;height:38px;border-radius:11px;color:#3f6f95;background:var(--ui-surface-soft,#edf2f8)}
.notice-row .nr-icon[data-solid]{color:#fff;background:#3f6f95}
.notice-row[data-new] .nr-icon::after{content:"";position:absolute;top:-3px;right:-3px;width:9px;height:9px;border-radius:50%;background:#d02139;box-shadow:0 0 0 2px var(--ui-surface,#fff)}
.notice-row a.nr-link{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:48px;padding:7px 0;text-decoration:none;border-top:1px solid var(--ui-line,#d3dee5)}
.notice-row a.nr-link:first-child{border-top:0}.nr-link span{display:grid;gap:2px;min-width:0}.nr-link b{font-size:.88rem}.nr-link i{font-style:normal;font-weight:400;font-size:1.35rem;color:var(--ui-muted,#556d7e)}
.notice-row .nr-main{display:grid;gap:1px;min-width:0}
.notice-center .notice-row .notice-card-meta{margin:0;gap:6px}
.notice-row>details[open] .nr-line{display:none}
.notice-center .notice-row .notice-card-meta time{font-size:.74rem;color:var(--ui-muted,#556d7e);font-variant-numeric:tabular-nums}
.notice-row .nr-title{min-width:0;font-size:.95rem;line-height:1.35;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.notice-row .nr-line{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:.82rem;font-weight:500;line-height:1.4;color:var(--ui-muted,#556d7e)}
.notice-row .nr-body{padding:0 14px 14px 62px}
@media(prefers-reduced-motion:no-preference){
  .notice-row>details[open]>.nr-body,.nz[open]>.notice-list{animation:nr-open .2s cubic-bezier(.22,.8,.26,1)}
  @keyframes nr-open{from{opacity:0;transform:translateY(-6px)}}
}
@media(max-width:380px){.notice-row .nr-body{padding-left:14px}}
"""
