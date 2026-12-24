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
    "industry_map": ("產業地圖", "/web/industry-map"),
    "radar": ("雷達", "/web/workbench?tab=雷達"),
    "leaderboard": ("排行榜", "/web/leaderboard"),
    "etf_reports": ("ETF 日報", "/web/active-etf?view=reports"),
    "etf_lookup": ("自選股 ETF 異動", "/web/active-etf?view=lookup"),
    "etf_anomaly": ("ETF 異常", "/web/active-etf?view=research&research=anomaly"),
    "holding_events": ("持股事件", "/web/positions"),
    "swing": ("波段", "/web/workbench?tab=波段"),
    "zone": ("支撐壓力", "/web/stocks"),
}
# 你的：和自己的持股、自選或按過的「加入通知」有關，一則一列，也只有這些算進鈴鐺的未讀數。
MINE = ("zone", "swing", "holding_events", "etf_anomaly", "etf_lookup", "leaderboard")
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
    # 雷達一天掃幾十批，弱訊號與重複股票只留在雷達頁，通知台只放重點。
    return focus_radar_feed(events)[:120]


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


OPEN_DAYS = 3      # 最近幾個有消息的日子直接攤開，更早的收起來
GLYPHS = {"zone": "價", "swing": "波", "holding_events": "事", "etf_anomaly": "E", "etf_lookup": "E", "leaderboard": "榜", "digest": "市"}


def notice_row(kind, ids, title, line, at, body):
    """像手機通知列表：一則兩行（標題和時間、一句摘要），點開摘要換成完整內容。"""
    clock = f'<time>{escape(at)}</time>' if at else ""
    summary = f'<span class="nr-line">{escape(line)}</span>' if line else ""
    mark = f' data-notice-id="{ids[0]}" data-ids="{" ".join(ids)}"' if ids else ""
    return (f'<article class="notice-row" data-kind="{kind}"{mark}><details>'
            f'<summary><span class="nr-icon" aria-hidden="true">{GLYPHS[kind]}</span><span class="nr-main">'
            f'<span class="notice-card-meta"><strong class="nr-title">{escape(title)}</strong>{clock}</span>{summary}</span></summary>'
            f'<div class="nr-body">{body}</div></details></article>')


def _href(path, **params):
    return escape(path + ("?" + urlencode(params) if params else ""), quote=True)


def _link(href, text):
    return f'<a class="notice-chart-link" data-app-nav="1" href="{href}">{escape(text)} ›</a>'


def _plain(kind, event):
    """一則「你的通知」：(標題, 摘要, 點過去的網址, 連結文字)。"""
    title, detail, key = event["title"], event.get("detail") or "", event.get("event_key") or ""
    if kind == "zone":
        from zone_alerts import link
        return title, detail, escape(link(event["code"]), quote=True), "看這檔的成本圖"
    if kind == "swing":
        return f"波段{title}", detail, escape(CATEGORIES["swing"][1], quote=True), "開啟波段"
    if kind == "holding_events":
        code = (event.get("evidence") or {}).get("code") or ""
        name = title.split("｜")[0].removesuffix(f" {code}")
        return f'{name} {event.get("badge") or "持股事件"}', detail, _href("/web/stock-analysis", code=code), "看這檔"
    if kind == "etf_anomaly":
        return title, detail, _href("/web/active-etf", view="research", research="anomaly", fund=key, back=ETF_NOTICE_URL), "查看異常詳情"
    if event.get("up") is not None and event.get("down") is not None:
        detail = f'{int(event["up"])} 檔 ETF 增持、{int(event["down"])} 檔減持'
    return title, detail, _href("/web/active-etf", view="lookup", q=key), "查看個股反查"


def _rank_line(changes):
    return "、".join(f'{LEADERBOARD_BOARDS[board][0]} ' + (f'#{item["old_rank"]} → ' if item["old_rank"] is not None else "") + f'#{item["rank"]}'
                    for board, item in changes.items() if board in LEADERBOARD_BOARDS)


def mine_rows(day, kind, events):
    """同一天同一類：兩則以內一則一列，三則以上合成一列，點開再看每一檔。"""
    label = CATEGORIES[kind][0]
    if kind == "leaderboard":
        return "".join(notice_row(kind, [notification_id(day, kind, event)], event["title"], _rank_line(event["leaderboard"]), "",
                                  render_leaderboard_notice(event["leaderboard"])) for event in events)
    items = [(notification_id(day, kind, event), *_plain(kind, event), _instant(event.get("observed_at"))) for event in events]
    if len(items) <= 2:
        return "".join(notice_row(kind, [notice], title, detail, f"{at.astimezone(TAIPEI):%H:%M}" if at and kind == "zone" else "",
                                  (f"<p>{escape(detail)}</p>" if detail else "") + _link(href, action))
                       for notice, title, detail, href, action, at in items)
    # 摘要只列名字；波段要連買進、賣出一起看才有意義。
    names = [title.removeprefix("波段") if kind == "swing" else re.split(r"持股異動|｜| ", title)[0] for _id, title, *_rest in items]
    names = list(dict.fromkeys(names))
    body = "".join(f'<li><a data-app-nav="1" href="{href}">{escape(title)} ›</a>{f"<small>{escape(detail)}</small>" if detail else ""}</li>'
                   for _id, title, detail, href, _action, _at in items)
    return notice_row(kind, list(dict.fromkeys(row[0] for row in items)), f"{label} {len(items)} 則",
                      "、".join(names[:3]) + ("…" if len(names) > 3 else ""), "", f'<ul class="notice-signal-list">{body}</ul>')


def market_row(day, feeds):
    """市場消息一天一列：雷達、ETF 日報、產業輪動各一行，點了直接到那一頁。"""
    lines = []
    names = dict(pair for event in feeds.get("radar", ()) for pair in radar_names(event))
    if names:
        shown = list(names.values())
        lines.append(("雷達", f"{len(names)} 檔新訊號", "、".join(shown[:4]) + ("…" if len(shown) > 4 else ""), escape(CATEGORIES["radar"][1], quote=True)))
    for event in feeds.get("etf_reports", ())[:1]:
        funds = event.get("funds") or []
        lines.append(("ETF 日報", f'{event["fund_count"]} 檔有異動', "、".join(fund["name"] for fund in funds[:2]) + ("…" if len(funds) > 2 else ""),
                      _href("/web/active-etf", view="reports", date=day)))
    for event in feeds.get("industry_map", ())[:1]:
        gainers = [row["name"] for row in (event.get("rotation") or {}).get("gainers", ())]
        lines.append(("產業輪動", "收盤排行", "領漲 " + "、".join(gainers[:3]) if gainers else "", _href("/web/industry-map", refresh=1, closing=day)))
    if not lines:
        return ""
    body = "".join(f'<a class="nr-link" data-app-nav="1" href="{href}"><span><b>{label}　{fact}</b>{f"<small>{escape(more)}</small>" if more else ""}</span>'
                   f'<i aria-hidden="true">›</i></a>' for label, fact, more, href in lines)
    return notice_row("digest", [], "市場動態", "、".join(f"{label} {fact}" for label, fact, *_ in lines), "", body)


def radar_names(event):
    evidence = event.get("evidence") or {}
    rows = event.get("stocks") or evidence.get("stocks") or []
    names = {row.get("code"): row.get("name") for row in rows if isinstance(row, dict)}
    codes = evidence.get("codes") if isinstance(evidence.get("codes"), list) else [evidence.get("code")]
    return [(code, str(names.get(code) or code)) for code in dict.fromkeys(codes) if code]


def _day_title(day, today):
    when = _day(day)
    if not when:
        return escape(str(day))
    ago = (today - when).days
    return "今天" if ago == 0 else "昨天" if ago == 1 else f'{when.month}/{when.day} 週{"一二三四五六日"[when.weekday()]}'


def render_center(category, feeds, unavailable=(), *, allowed=None, zones=(), today=None):
    """一條清單、一天一組：你的通知在前，市場消息合成最後一列。category 只用來從手機通知點進來時只看那一類。"""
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
            if kind in MINE:
                mine_ids.append((day, kind, event))
            if kind in only:
                days.setdefault(str(day), {}).setdefault(kind, []).append(event)
                if kind in MINE:
                    shown_ids.append((day, kind, event))
    groups = []
    for day in sorted(days, reverse=True):
        rows = "".join(mine_rows(day, kind, days[day][kind]) for kind in MINE if kind in days[day]) + market_row(day, days[day])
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
    waiting = ""
    if zones and "zone" in only:
        from zone_alerts import waiting as waiting_list
        waiting = waiting_list(zones)
    filtered = (f'<p class="notice-only">只看「{title}」<a data-app-nav="1" href="/web/notifications">看全部 ›</a></p>' if category != "all" else "")
    return f'''<style>{CENTER_CSS}</style><section class="notice-center" aria-label="通知台" data-notice-ids="{notification_ids(mine_ids)}">
      <div class="notice-center-head">
      <a class="notice-home-link" data-app-nav="1" href="/web/portfolio"><span aria-hidden="true">‹</span> <b data-notice-return-label>返回首頁</b></a>
      <div class="notice-tools"><a class="notice-refresh" data-app-nav="1" href="/web/notifications?kind={category}&amp;refresh=1">重新整理</a>
      <a class="notice-refresh" data-app-nav="1" href="/web/settings?s=notify">設定</a></div></div>
      {filtered}<div data-notice-panel="{category}" data-page="1" data-notice-ids="{notification_ids(shown_ids)}">{waiting}{status}{feed}</div>
    </section>{TODAY_NAV_COMPAT}'''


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
.notice-tools{display:flex;align-items:center;gap:6px}
.notice-refresh,.notice-home-link{padding:9px 10px;min-height:44px;display:inline-flex;
  align-items:center;box-sizing:border-box;font-size:.86rem;border:1px solid var(--ui-line,#d3dee5);border-radius:12px;
  background:var(--ui-surface,#fff);text-decoration:none}
.notice-center .notice-home-link{gap:6px;white-space:nowrap;color:#244b65;background:#e4eef5;border-color:#9bb6c9}
.notice-home-link [aria-hidden]{font-size:1.18rem;line-height:1}
.notice-center article .notice-signed[data-tone=up]{color:#aa3430;-webkit-text-fill-color:currentColor}
.notice-center article .notice-signed[data-tone=down]{color:#167361;-webkit-text-fill-color:currentColor}
.notice-center h2{margin:20px 0 8px;padding-inline:3px;font-weight:700}
.notice-only{display:flex;align-items:center;justify-content:space-between;margin:10px 3px 0;font-size:.9rem;color:var(--ui-muted,#556d7e)}
.notice-only a{display:inline-flex;align-items:center;min-height:44px}
.notice-older{margin-top:18px}.notice-older>summary{display:flex;align-items:center;min-height:44px;padding-inline:3px;list-style:none;cursor:pointer;
  font-size:.88rem;font-weight:700;color:var(--ui-muted,#556d7e)}.notice-older>summary::-webkit-details-marker{display:none}
.notice-center article,.notice-center-empty{margin:0 0 8px;padding:14px 16px;border-radius:15px;
  background:var(--ui-surface,#fff);border:1px solid var(--ui-line,#d3dee5)}
.notice-center article h3{margin:3px 0;font-size:1rem;color:inherit}
.notice-card-meta{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:7px}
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
.notice-center article p{margin:6px 0 0;line-height:1.6;overflow-wrap:anywhere}
.notice-chart-link{display:inline-flex;align-items:center;min-height:44px;margin-bottom:-7px;font-size:.86rem}
.notice-signal-list{list-style:none;margin:8px 0;padding:0;display:grid;gap:5px}
.notice-signal-list li{display:grid;gap:3px;padding:7px 9px;border-radius:8px;background:var(--ui-surface-soft,#edf2f8)}
.notice-signal-list a{width:fit-content;font-size:.88rem}.notice-signal-list a,.notice-chart-link{text-decoration:none!important}
.notice-signal-list b{font-size:.8rem}
.notice-signal-list small{line-height:1.5}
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
.notice-row .nr-icon{position:relative;display:grid;place-items:center;width:38px;height:38px;border-radius:11px;font-weight:800;font-size:.95rem;color:#fff;background:#3f6f95}
.notice-row[data-kind=digest] .nr-icon{color:var(--ui-muted,#556d7e);background:var(--ui-surface-soft,#edf2f8)}
.notice-row[data-new] .nr-icon::after{content:"";position:absolute;top:-3px;right:-3px;width:9px;height:9px;border-radius:50%;background:#d02139;box-shadow:0 0 0 2px var(--ui-surface,#fff)}
.notice-row a.nr-link{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:48px;padding:7px 0;text-decoration:none;border-top:1px solid var(--ui-line,#d3dee5)}
.notice-row a.nr-link:first-child{border-top:0}.nr-link span{display:grid;gap:2px;min-width:0}.nr-link b{font-size:.88rem}.nr-link i{font-style:normal;font-size:1.2rem;color:var(--ui-muted,#556d7e)}
.notice-row .nr-main{display:grid;gap:1px;min-width:0}
.notice-center .notice-row .notice-card-meta{margin:0;gap:6px}
.notice-row>details[open] .nr-line{display:none}
.notice-center .notice-row .notice-card-meta time{font-size:.74rem;color:var(--ui-muted,#556d7e);font-variant-numeric:tabular-nums}
.notice-row .nr-title{min-width:0;font-size:.95rem;line-height:1.35;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.notice-row .nr-line{font-size:.82rem;line-height:1.35;color:var(--ui-muted,#556d7e);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.notice-row .nr-body{padding:0 14px 14px 62px}
.notice-row .nr-body>:first-child{margin-top:0}
@media(max-width:380px){.notice-row .nr-body{padding-left:14px}}
"""
