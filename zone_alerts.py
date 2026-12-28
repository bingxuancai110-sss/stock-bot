"""支撐壓力通知：使用者按「加入通知」之後，碰到壓力、收盤站上、收盤跌破支撐時各講一次；盤中跌破停損價先提醒，一天最多一次。

價位來自 cost_basis.turning_points；這裡只決定「現在該不該講、講什麼」，不連網、不碰資料庫。
按下去時的兩個價位固定住（只有移動停損會跟著新高往上移），收盤站上或跌破才算有結果；每天重算的話支撐會一直跟著股價跑，容易被洗出去。
- watch   等著。high 壓力、stop 支撐，都是空的就等下一次盤中重算。
- touched 已經講過「碰到壓力」，等收盤的結果。
- rest    跌破支撐講過了，隔一陣子再重新找價位。
"""
from html import escape
from urllib.parse import urlencode

import price_levels
import push_layout
from price_levels import text as money

HOLD_DAYS = 60     # 同一組價位最多用幾個交易日，之後重新找
REST_DAYS = 14     # 有結果之後幾個日曆天內：跌破的先休息，站上的不再講「碰到」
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
)""", "ALTER TABLE zone_alerts ADD COLUMN IF NOT EXISTS trail BOOLEAN NOT NULL DEFAULT FALSE", "CREATE INDEX IF NOT EXISTS idx_zone_alert_events_user ON zone_alert_events (user_id, day DESC)")

BELL = ('<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-2 7-2 9h16c0-2-2-2-2-9M10 21h4"/></svg>')
_PRESS = "var b=this;import('/static/zone-alert.js?v=6').then(function(m){{m.{}(b)}})"


def first_state(block, day):
    """剛加入或重新找價位時存什麼。今天已經碰到壓力的，使用者在畫面上看到了，不必再通知一次。"""
    inside = bool(block) and block["state"] == "inside"
    trail = block.get("trail") if block else None
    high, stop = (block["high"], trail or block["stop"]) if block else (None, None)
    return {"state": "touched" if inside else "watch", "level_day": day, "touched_on": day if inside else None,
            "low": high, "high": high, "stop": stop, "trail": bool(trail)}


def rested(alert, day):
    return not alert["resolved_on"] or (day - alert["resolved_on"]).days > REST_DAYS


def raised(alert, close):
    """移動停損：收盤創新高就往上移，不往下調；一般支撐維持按下時的價位。"""
    return max(alert["stop"], price_levels.on_tick(close * price_levels.TRAIL)) if alert["trail"] else alert["stop"]


def outcome(alert, close, waited):
    """看收盤：broke 站上、failed 跌破、expired 等太久、None 還沒結果。waited 是這組價位用了幾個交易日。"""
    if alert["high"] is not None and close >= alert["high"]:
        return "broke"
    if alert["stop"] is not None and close < alert["stop"]:
        return "failed"
    return "expired" if waited >= HOLD_DAYS else None


def _plan(alert, sep):
    """「站上 X 續抱、跌破 Y 停損」，沒有的那邊不寫。"""
    parts = [(f'站上 {money(alert["high"])} 續抱' if alert["high"] is not None else ""),
             (f'跌破 {money(alert["stop"])} 停損' if alert["stop"] is not None else "")]
    return sep.join(filter(None, parts))


SIDE = {"touch": "up", "broke": "up", "dip": "down", "failed": "down"}
_TAIL = {"touch": "碰到壓力", "broke": "站上壓力", "dip": "盤中破停損價", "failed": "跌破停損價"}


def describe(event):
    """一檔一則：(標題, 內文)。"""
    price = money(event["price"])
    title = f'{event["name"]} {_TAIL[event["kind"]]}'
    if event["kind"] == "touch":
        return title, f"股價 {price}，先看收盤\n" + _plan(event, "\n")
    if event["kind"] == "dip":
        return title, f'股價 {price}，停損 {money(event["stop"])}\n先看收盤有沒有站回去'
    if event["kind"] == "broke":
        return title, f'收盤 {price}，站上 {money(event["high"])}\n可以續抱'
    return title, f'收盤 {price}，跌破 {money(event["stop"])}\n停損價到了'


def messages(events):
    """[(標題, 內文, [代號], 種類)]；同一次同一種有好幾檔就合成一則，一檔一行。"""
    out = []
    for kind in ("failed", "broke", "dip", "touch"):
        found = [event for event in events if event["kind"] == kind]
        if len(found) == 1:
            out.append((*describe(found[0]), [found[0]["code"]], kind))
        elif found:
            line = {"touch": lambda e: f'{e["name"]} {money(e["price"])}，壓力 {money(e["high"])}',
                    "broke": lambda e: f'{e["name"]} {money(e["price"])}，續抱',
                    "dip": lambda e: f'{e["name"]} {money(e["price"])}，停損 {money(e["stop"])}',
                    "failed": lambda e: f'{e["name"]} {money(e["price"])}，停損價到了'}[kind]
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
    """按鈕下面和通知台用的一句話：這檔現在在等什麼。"""
    if alert["state"] == "rest":
        return "已經跌破停損價，過兩週再重新找價位"
    plan = _plan(alert, "，")
    if not plan:
        return "下個交易日重新找價位"
    return f"碰到壓力了，收盤{plan}" if alert["state"] == "touched" else f"收盤{plan}"


CSS = """.za{margin:12px 0 2px}.za button.za-add{display:flex!important;align-items:center;justify-content:center;gap:7px;width:100%;min-height:46px;margin:0;border:0!important;border-radius:11px;
background:var(--brass,#2f6f9f)!important;color:#fff!important;-webkit-text-fill-color:#fff!important;font:inherit;font-size:15px;font-weight:700;--sb-feedback-surface:var(--brass,#2f6f9f)!important;--sb-feedback-ink:#fff!important}
.za-done{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:46px;padding-left:12px;border-radius:11px;background:var(--card)}.za-done b{font-size:15px;color:var(--ink)}
.za button.za-off{min-width:64px;min-height:44px;margin:0;border:0!important;background:none!important;color:var(--ink-soft)!important;-webkit-text-fill-color:currentColor!important;font:inherit;font-size:13px;box-shadow:none!important}
.za[data-on="0"] .za-done,.za[data-on="1"] button.za-add{display:none!important}.za .za-note{margin:6px 0 0!important;font-size:12px!important}.za .za-note a{font-weight:700;color:var(--ink)}"""


def note(alert, reach):
    """按鈕下面那句：會通知什麼，以及現在收不收得到。alert 是已經加入的那一筆，還沒加入給 None。"""
    if not alert:
        return "碰到壓力、盤中跌破，或收盤站上、跌破時提醒你。價位以按下時為準，移動停損會跟著新高往上移。"
    text = f"{status(alert)}。"
    return text if reach else f'{text}手機通知還沒開，現在只會留在通知台。<a href="/web/settings?s=notify">去開啟 ›</a>'


def button(code, name, alert, reach):
    """成本卡片裡的「加入通知」。內容是晚點才載入的片段，所以動作寫在 onclick 裡再去拿程式。"""
    return (f'<style>{CSS}</style><div class="za" data-on="{int(bool(alert))}" data-code="{escape(str(code), quote=True)}" data-name="{escape(str(name), quote=True)}">'
            f'<button type="button" class="za-add" onclick="{_PRESS.format("add")}">{BELL}<span>加入通知</span></button>'
            f'<div class="za-done"><b>✓ 已加入通知台</b><button type="button" class="za-off" onclick="{_PRESS.format("remove")}">取消</button></div>'
            f'<p class="za-note" role="status">{note(alert, reach)}</p></div>')


def waiting(alerts):
    """通知台最上面：正在等的股票，可以直接取消。"""
    if not alerts:
        return ""
    def row(alert):
        code, name, low, high = escape(alert["code"], quote=True), escape(alert["name"]), alert["stop"], alert["high"]
        if low is not None and high is not None and alert["state"] != "rest":
            # 停損在左、壓力在右；現價由 notification-center.js 補上，抓不到就只有兩端的價位。
            hit = "<em>碰到壓力了</em>" if alert["state"] == "touched" else ""
            what = (f'<span class="nz-rail" data-nz-low="{low:g}" data-nz-high="{high:g}"><i hidden></i></span>'
                    f'<span class="nz-ends"><small>收盤跌破 {money(low)}</small><small>收盤站上 {money(high)}</small></span>')
        else:
            hit, what = "", f"<small>{escape(status(alert))}</small>"
        return (f'<div class="nz-row" data-code="{code}"><a data-app-nav="1" href="{escape(link(alert["code"]))}">'
                f'<span class="nz-name"><b>{name}</b>{hit}<span data-nz-now></span></span>{what}</a>'
                f'<button type="button" aria-label="取消 {escape(alert["name"], quote=True)} 的支撐壓力通知" onclick="{_PRESS.format("drop")}">取消</button></div>')

    rows = "".join(map(row, alerts))
    return (f'<details class="nz"><summary><span>正在幫你看 <span data-nz-count>{len(alerts)}</span> 檔的支撐壓力<small data-nz-near></small></span></summary>'
            f'<div class="notice-list">{rows}</div></details>')


LIST_CSS = """.nz{margin:12px 0 4px}.nz>summary{display:flex;align-items:center;min-height:44px;padding-inline:3px;font-size:.9rem;font-weight:700;color:var(--ui-ink,#18374a);cursor:pointer;list-style:none}.nz-row{background:var(--ui-surface,#fff);display:flex;align-items:center;gap:8px;padding:10px 6px 10px 14px}.nz-row+.nz-row{border-top:1px solid var(--ui-line,#d3dee5)}
html body#stockbot-app #app-page-content .nz-row a{background:none!important;display:grid;flex:1;min-width:0;gap:2px;text-decoration:none}.nz-row b{font-size:.95rem}.nz+.nz{margin-top:0}
html body#stockbot-app #app-page-content a.nz-day{display:grid;grid-template-columns:52px minmax(0,1fr);gap:10px;text-decoration:none}.nz-day span{display:grid;gap:2px}.nz-day time{font-size:.9rem;font-weight:700;font-variant-numeric:tabular-nums}.nz-day time small{display:block}
.nz[open]>summary{margin-bottom:8px}.nz>summary small{display:block;font-size:.82rem;font-weight:500;color:var(--ui-muted,#556d7e)}
.nz-name{display:flex;align-items:baseline;gap:7px}.nz-name em{font-style:normal;font-size:.76rem;font-weight:700;color:#3f6f95}.nz-name [data-nz-now]{margin-left:auto;font-size:.84rem;font-weight:600;font-variant-numeric:tabular-nums}
.nz-rail{position:relative;height:4px;margin:9px 0 6px;border-radius:4px;background:var(--ui-line,#d3dee5)}
.nz-rail i{position:absolute;top:50%;left:calc(var(--at)*1%);width:12px;height:12px;margin:-6px 0 0 -6px;border-radius:50%;background:#3f6f95;box-shadow:0 0 0 3px var(--ui-surface,#fff);transition:left .42s cubic-bezier(.22,.8,.26,1)}
.nz-ends{display:flex;justify-content:space-between;gap:8px}.nz-row small{font-size:.82rem;font-weight:400;color:var(--ui-muted,#556d7e)}
html body#stockbot-app #app-page-content .nz-row button{min-width:60px;min-height:44px;margin:0;border:0!important;background:none!important;box-shadow:none!important;color:var(--ui-muted,#556d7e)!important;-webkit-text-fill-color:currentColor!important;font-size:.84rem}"""
