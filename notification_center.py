"""Render saved market and personal notifications."""
from datetime import timedelta
from contextlib import closing
from hashlib import sha256
from html import escape
import json


CATEGORIES = {
    "market": ("市場", "/web/premarket"),
    "industry_map": ("產業地圖", "/web/industry-map"),
    "radar": ("雷達", "/web/workbench?tab=雷達"),
    "blackhorse": ("黑馬", "/web/workbench?tab=黑馬"),
    "watchlist": ("自選股", "/web/watchlist"),
}
DAILY_CATEGORIES = {
    "market": ("market",),
    "radar": ("radar", "breakout"),
    "blackhorse": ("blackhorse",),
    "watchlist": ("watchlist", "watchlist_position"),
}
RADAR_PREFIX = "notification-center:radar:"
BELL = ('<svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M18 8a6 6 0 0 0-12 0c0 7-2 7-2 9h16c0-2-2-2-2-9M10 21h4"/></svg>')


def notification_scope(uid):
    return sha256(f"stockbot-notices:{uid}".encode()).hexdigest()[:24]


def notification_id(day, kind, event):
    identity = (day, kind, event["title"], event.get("detail"))
    return sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:20]


def notification_ids(events):
    ids = dict.fromkeys(notification_id(*event) for event in events)
    return " ".join(ids)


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


def read_events(cur, category, uid, today):
    since = today - timedelta(days=13)
    if category == "industry_map":
        from industry_map import ARCHIVE_PREFIX

        keys = [ARCHIVE_PREFIX + market + ":" + (since + timedelta(days=i)).isoformat()
                for i in range(14) for market in ("twse", "tpex")]
        # Read just the dates of completed market pairs, without opening the quote payloads.
        cur.execute("""
            SELECT data_date, MAX(computed_at) FROM shared_data_snapshots
            WHERE snapshot_key = ANY(%s) AND data_date BETWEEN %s AND %s
            GROUP BY data_date
            HAVING COUNT(DISTINCT split_part(snapshot_key, ':', 4)) = 2
            ORDER BY data_date DESC
        """, (keys, since, today))
        return [(str(day), {"title": "產業地圖收盤資料已更新",
                            "detail": "上市、上櫃收盤資料已存齊。",
                            "observed_at": saved.isoformat() if saved else ""})
                for day, saved in cur.fetchall()]
    if category == "radar":
        keys = [RADAR_PREFIX + (since + timedelta(days=i)).isoformat() for i in range(14)]
        cur.execute("""
            SELECT event_day, title, detail FROM (
                SELECT snapshot_date AS event_day, NULL::text AS observed_at, title, detail, id::text AS event_id
                FROM premarket_events
                WHERE snapshot_date BETWEEN %s AND %s AND category = ANY(%s) AND user_id IS NULL
                UNION ALL
                SELECT s.data_date, event.value->>'observed_at', event.value->>'title',
                       event.value->>'detail', event.key
                FROM shared_data_snapshots s CROSS JOIN LATERAL jsonb_each(s.payload) AS event
                WHERE s.snapshot_key = ANY(%s)
            ) feed
            ORDER BY event_day DESC, observed_at DESC NULLS LAST, event_id DESC LIMIT 120
        """, (since, today, list(DAILY_CATEGORIES[category]), keys))
    else:
        cur.execute("""
        SELECT snapshot_date, title, detail FROM premarket_events
        WHERE snapshot_date BETWEEN %s AND %s AND category = ANY(%s)
          AND user_id IS NOT DISTINCT FROM %s
        ORDER BY snapshot_date DESC, id DESC LIMIT 120
        """, (since, today, list(DAILY_CATEGORIES[category]), str(uid) if category == "watchlist" else None))
    return [(str(day), {"title": title, "detail": detail}) for day, title, detail in cur.fetchall()]


def render_center(category, feeds, unavailable=(), page=1, *, allowed=None):
    categories = {key: value for key, value in CATEGORIES.items() if allowed is None or key in allowed}
    labels = {"all": "全部", **{key: label for key, (label, _) in categories.items()}}
    feeds = {key: feed for key, feed in feeds.items() if key in categories}
    unavailable = [key for key in unavailable if key in categories]
    if category not in labels:
        category = "all"
    counts = {key: min(len(feed), 120) for key, feed in feeds.items()}
    counts["all"] = sum(counts.values())
    tabs = "".join(
        '<a href="/web/notifications?kind={}" data-notice-tab="{}" data-haptic="none"{}>{}<small>{}</small></a>'.format(
            key, key, ' aria-current="page"' if key == category else "",
            label, "—" if key in unavailable else counts.get(key, 0))
        for key, label in labels.items()
    )
    events = [(day, kind, event) for kind, feed in feeds.items()
              for day, event in feed]
    events.sort(key=lambda row: (row[0], row[2].get("observed_at") or ""), reverse=True)
    panels = "".join(
        render_panel(kind, [row for row in events if kind == "all" or row[1] == kind],
                     labels, unavailable, page if kind == category else 1,
                     visible=kind == category)
        for kind in labels
    )
    return f'''<style>{CENTER_CSS}</style><section class="notice-center" aria-label="通知台" data-notice-ids="{notification_ids(events)}">
      <div class="notice-center-head">
      <a class="notice-home-link" data-app-nav="1" href="/web/portfolio"><span aria-hidden="true">‹</span> 返回首頁</a>
      <div class="notice-tools"><button type="button" class="notice-mark-all" hidden>全部已讀</button>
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
                       if crossing else f'{escape(row["category"])} · 上漲 {row["up"]}/{row["valid"]} 檔')
            rows.append(f'<li><span><a data-app-nav="1" href="{href}">#{escape(name)} ›</a>'
                        f'<small>{samples}</small></span>'
                        f'<b>{value}</b></li>')
        count = f' {rotation[key + "_count"]} 個' if crossing else ""
        eligible = rotation["compared_count" if crossing else "sampled_count"]
        entries = (f'<ul>{"".join(rows)}</ul>' if rows else
                   f'<p>{empty if eligible else "有效樣本不足。"}</p>')
        return f'<div><h5>{label}{count}</h5>{entries}</div>'

    more = escape(url(kind="concept", mode="verified", days=1, sort="return"))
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


def render_panel(category, events, labels, unavailable, page, visible):
    page_size = 30
    pages = max(1, (len(events) + page_size - 1) // page_size)
    page = min(page, pages)
    page_start = (page - 1) * page_size
    cards = []
    last_day = None
    for day, kind, event in events[page_start:page_start + page_size]:
        if day != last_day:
            cards.append(f'<h2>{escape(day)}</h2>')
            last_day = day
        link = ""
        badge = labels[kind]
        title = event["title"]
        detail = f'<p>{escape(event.get("detail") or "")}</p>'
        rotation = event.get("rotation") if kind == "industry_map" else None
        if rotation:
            title = "收盤概念股輪動"
            detail = render_industry_rotation(rotation)
            link = ""
        elif category == "all" and kind in ("market", "industry_map"):
            label, source = CATEGORIES[kind]
            link = f'<a class="notice-chart-link" data-app-nav="1" href="{source}">開啟{label} ›</a>'
        notice_id = notification_id(day, kind, event)
        cards.append(f'<article data-kind="{kind}" data-notice-id="{notice_id}"><div class="notice-card-meta"><b>{escape(badge)}</b>'
                     f'</div><h3>{escape(title)}</h3>{detail}{link}</article>')
    notes = []
    relevant_errors = [key for key in unavailable if category in ("all", key)]
    if relevant_errors:
        missing = "、".join(labels[key] for key in relevant_errors)
        notes.append(f'{missing}暫時讀取失敗，可重新整理。')
    if not cards and not notes:
        notes.append('這個分類最近 14 天沒有紀錄。')
    status = "".join(f'<p class="notice-center-empty" role="status">{escape(note)}</p>' for note in notes)
    source_link = ""
    if category != "all" and not (category == "industry_map" and any(
            event.get("rotation") for _, _, event in events[page_start:page_start + page_size])):
        label, source = CATEGORIES[category]
        source_link = f'<a class="notice-chart-link" href="{source}">開啟{label} ›</a>'
    pagination = ""
    if pages > 1:
        links = []
        for caption, number in (("‹ 上一頁", page - 1), ("下一頁 ›", page + 1)):
            if 1 <= number <= pages:
                links.append(f'<a data-app-nav="1" href="/web/notifications?kind={category}&amp;page={number}">{caption}</a>')
        pagination = f'<nav class="notice-pagination" aria-label="通知分頁">第 {page} / {pages} 頁 {"".join(links)}</nav>'
    hidden = "" if visible else " hidden"
    return (f'<div data-notice-panel="{category}" data-count="{len(events)}" data-page="{page}" '
            f'data-notice-ids="{notification_ids(events)}"{hidden}>'
            f'{source_link}{status}{"".join(cards)}{pagination}</div>')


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
.notice-center .notice-home-link{gap:6px;white-space:nowrap;color:#244b65;background:#e4eef5;border-color:#9bb6c9}
.notice-home-link span{font-size:1.18rem;line-height:1}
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
@media(max-width:540px){.notice-center-tabs{grid-template-columns:repeat(3,minmax(0,1fr))}}
.notice-center article h4{margin:16px 0 6px;font-size:.92rem;color:inherit}
.notice-rotation-ranks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin:6px 0}
.notice-rotation-ranks>div{min-width:0;padding:8px;border:1px solid var(--ui-line,#d3dee5);border-radius:9px}
.notice-center .notice-rotation-ranks h5{margin:0;font-size:.76rem;color:var(--ui-muted,#556d7e)}
.notice-rotation-ranks ul{list-style:none;margin:4px 0 0;padding:0}
.notice-rotation-ranks li{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:2px 6px;
  padding:5px 0;border-top:1px solid var(--ui-line,#d3dee5);font-size:.78rem}
.notice-rotation-ranks li>span{display:grid;gap:2px;min-width:0}
.notice-rotation-ranks li small{font-size:.7rem;color:var(--ui-muted,#556d7e)}
.notice-rotation-ranks a{overflow-wrap:anywhere}.notice-rotation-ranks li b{white-space:nowrap}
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
article[data-kind=watchlist] .notice-card-meta b{background:#f0eafa;color:#62428a}
.notice-center dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:10px 0 2px}
.notice-center dl div{background:var(--ui-page,#edf1f4);padding:6px;border-radius:8px}
.notice-center dt{font-size:.72rem;color:var(--ui-muted,#556d7e)}
.notice-center dd{margin:2px 0 0;font-size:.9rem;font-weight:750;font-variant-numeric:tabular-nums}
.notice-center article p{margin:6px 0 0;line-height:1.6;overflow-wrap:anywhere}
.notice-chart-link{display:inline-flex;align-items:center;min-height:44px;margin-bottom:-7px;font-size:.86rem}
.notice-pagination{display:flex;align-items:center;gap:14px;margin:12px 0}
.notice-pagination a{display:inline-flex;align-items:center;min-height:44px}
"""
