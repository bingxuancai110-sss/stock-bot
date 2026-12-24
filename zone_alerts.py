"""套牢區通知：使用者按「加入通知」之後，碰到、站上、跌破時各講一次。

價位和判斷規則都來自 cost_basis.pressure；這裡只決定「現在該不該講、講什麼」，不連網、不碰資料庫。
一筆提醒有兩種狀態：
- watch   等股價碰到上方最大的套牢區，區間每個交易日重算一次。
- touched 碰到了，區間從此固定；收盤站上或跌破就有結果，20 個交易日都沒結果就重新等。
"""
from html import escape
from urllib.parse import urlencode

import push_layout
from cost_basis import _money as money

HOLD_DAYS = 20     # 碰到之後最多等幾個交易日
REST_DAYS = 28     # 有結果之後幾個日曆天內，已經在區間裡的股價不再當成新的一次
LIMIT = 30         # 一個人最多同時等幾檔
CREATE_SQL = ("""
CREATE TABLE IF NOT EXISTS zone_alerts (
    user_id TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'watch',
    low DOUBLE PRECISION, high DOUBLE PRECISION, stop DOUBLE PRECISION,
    level_day DATE, touched_on DATE, checked_on DATE, resolved_on DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, code)
)""", """
CREATE TABLE IF NOT EXISTS zone_alert_events (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    day DATE NOT NULL,
    price DOUBLE PRECISION, high DOUBLE PRECISION, stop DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)""", "CREATE INDEX IF NOT EXISTS idx_zone_alert_events_user ON zone_alert_events (user_id, day DESC)")

BELL = ('<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-2 7-2 9h16c0-2-2-2-2-9M10 21h4"/></svg>')
_PRESS = "var b=this;import('/static/zone-alert.js?v=1').then(function(m){{m.{}(b)}})"


def first_state(block, day):
    """剛加入時存什麼：已經在套牢區裡就直接固定區間，其他情況先等。"""
    inside = bool(block) and block["state"] == "inside"
    usable = inside or bool(block) and block["state"] == "ahead"
    return {"state": "touched" if inside else "watch", "level_day": day, "touched_on": day if inside else None,
            **{key: block[key] if usable else None for key in ("low", "high", "stop")}}


def reached(alert, block, day):
    """重算出來的區間說股價已經在裡面：上次檢查之後才碰到的才算。剛有結果的那陣子不算。"""
    rested = not alert["resolved_on"] or (day - alert["resolved_on"]).days > REST_DAYS
    return bool(block) and block["state"] == "inside" and rested


def outcome(alert, close, day, waited):
    """碰到之後看收盤：broke 站上、failed 跌破、expired 等太久、None 還沒結果。waited 是碰到後過了幾個交易日。"""
    if close >= alert["high"]:
        return "broke"
    if close < alert["stop"] and day > alert["touched_on"]:
        return "failed"
    return "expired" if waited >= HOLD_DAYS else None


SIDE = {"touch": "up", "broke": "up", "failed": "down"}
_TAIL = {"touch": "碰到套牢區", "broke": "站上套牢區", "failed": "沒過套牢區"}


def describe(event):
    """一檔一則：(標題, 內文)。"""
    price, high, stop = (money(event[key]) for key in ("price", "high", "stop"))
    title = f'{event["name"]} {_TAIL[event["kind"]]}'
    if event["kind"] == "touch":
        return title, f"股價 {price}，先看收盤\n站上 {high} 續抱\n跌破 {stop} 賣出"
    if event["kind"] == "broke":
        return title, f"收盤 {price}，站上 {high}\n可以續抱"
    return title, f"收盤 {price}，跌破 {stop}\n賣出訊號"


def messages(events):
    """[(標題, 內文, [代號], 種類)]；同一次同一種有好幾檔就合成一則，一檔一行。"""
    out = []
    for kind in ("failed", "broke", "touch"):
        found = [event for event in events if event["kind"] == kind]
        if len(found) == 1:
            out.append((*describe(found[0]), [found[0]["code"]], kind))
        elif found:
            line = {"touch": lambda e: f'{e["name"]} 守 {money(e["stop"])}，過 {money(e["high"])}',
                    "broke": lambda e: f'{e["name"]} {money(e["price"])}，續抱',
                    "failed": lambda e: f'{e["name"]} {money(e["price"])}，賣出訊號'}[kind]
            out.append((push_layout.who([event["name"] for event in found], _TAIL[kind]),
                        push_layout.rows(map(line, found), "檔"), [event["code"] for event in found], kind))
    return out


def link(code):
    return "/web/stock-analysis?" + urlencode({"code": code, "tab": "cost"})


def notice(event):
    """通知台的一則。"""
    title, body = describe(event)
    return {"title": title, "detail": "，".join(body.split("\n")), "event_key": f'{event["code"]}:{event["kind"]}',
            "observed_at": event["at"], "code": event["code"]}


def status(alert):
    """通知台「正在幫你看」那一行。"""
    if alert["high"] is None:
        return "上方出現新的套牢區再通知"
    ends = f'站上 {money(alert["high"])} 續抱，跌破 {money(alert["stop"])} 賣出'
    return f'已經碰到，{ends}' if alert["state"] == "touched" else f'等股價到 {money(alert["low"])}'


CSS = """.za{margin:12px 0 2px}.za button.za-add{display:flex!important;align-items:center;justify-content:center;gap:7px;width:100%;min-height:46px;margin:0;border:0!important;border-radius:11px;
background:var(--brass,#2f6f9f)!important;color:#fff!important;-webkit-text-fill-color:#fff!important;font:inherit;font-size:15px;font-weight:700;--sb-feedback-surface:var(--brass,#2f6f9f)!important;--sb-feedback-ink:#fff!important}
.za-done{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:46px;padding-left:12px;border-radius:11px;background:var(--card)}.za-done b{font-size:15px;color:var(--ink)}
.za button.za-off{min-width:64px;min-height:44px;margin:0;border:0!important;background:none!important;color:var(--ink-soft)!important;-webkit-text-fill-color:currentColor!important;font:inherit;font-size:13px;box-shadow:none!important}
.za[data-on="0"] .za-done,.za[data-on="1"] button.za-add{display:none!important}.za .za-note{margin:6px 0 0!important;font-size:12px!important}.za .za-note a{font-weight:700;color:var(--ink)}"""


def note(on, reach):
    """按鈕下面那句：會通知什麼，以及現在收不收得到。"""
    if not on:
        return "碰到套牢區，或收盤站上、跌破時提醒你。"
    if reach:
        return "碰到、站上或跌破時通知你。"
    return '手機通知還沒開，現在只會留在通知台。<a href="/web/settings?s=notify">去開啟 ›</a>'


def button(code, name, on, reach):
    """成本卡片裡的「加入通知」。內容是晚點才載入的片段，所以動作寫在 onclick 裡再去拿程式。"""
    return (f'<style>{CSS}</style><div class="za" data-on="{int(on)}" data-code="{escape(str(code), quote=True)}" data-name="{escape(str(name), quote=True)}">'
            f'<button type="button" class="za-add" onclick="{_PRESS.format("add")}">{BELL}<span>加入通知</span></button>'
            f'<div class="za-done"><b>✓ 已加入通知台</b><button type="button" class="za-off" onclick="{_PRESS.format("remove")}">取消</button></div>'
            f'<p class="za-note" role="status">{note(on, reach)}</p></div>')


def waiting(alerts):
    """通知台最上面：正在等的股票，可以直接取消。"""
    if not alerts:
        return ""
    rows = "".join(
        f'<div class="nz-row" data-code="{escape(alert["code"], quote=True)}"><a data-app-nav="1" href="{escape(link(alert["code"]))}"><b>{escape(alert["name"])}</b>'
        f'<small>{escape(status(alert))}</small></a><button type="button" aria-label="取消 {escape(alert["name"], quote=True)} 的套牢區通知" '
        f'onclick="{_PRESS.format("drop")}">取消</button></div>' for alert in alerts)
    return (f'<style>{LIST_CSS}</style><section class="nz"><h2>套牢區提醒 <small><span data-nz-count>{len(alerts)}</span> 檔等待中</small></h2>'
            f'<div class="notice-list">{rows}</div></section>')


LIST_CSS = """.nz{margin-bottom:18px}.nz-row{display:flex;align-items:center;gap:8px;padding:10px 6px 10px 14px}.nz-row+.nz-row{border-top:1px solid var(--ui-line,#d3dee5)}
html body#stockbot-app #app-page-content .nz-row a{background:none!important;display:grid;flex:1;min-width:0;gap:2px;text-decoration:none}.nz-row b{font-size:.95rem}.nz-row small{font-size:.82rem;font-weight:400;color:var(--ui-muted,#556d7e)}
html body#stockbot-app #app-page-content .nz-row button{min-width:60px;min-height:44px;margin:0;border:0!important;background:none!important;box-shadow:none!important;color:var(--ui-muted,#556d7e)!important;-webkit-text-fill-color:currentColor!important;font-size:.84rem}"""
