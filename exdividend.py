"""除權息行事曆：持股頁「即將除權息」卡與除權息前一天提醒。

來源：證交所 OpenAPI TWT48U_ALL（上市除權除息預告表）、櫃買 tpex_exright_prepost（上櫃）。
只顯示與提醒；配股的股數調整由 exright_auto.py 在除權日處理。預估金額＝目前股數 × 每股配息，
實際入帳以集保／券商為準（會扣匯費與二代健保補充保費）。
"""
from __future__ import annotations

import html
from datetime import date, timedelta

from company_events import event_id, roc_to_iso

_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
WINDOW_DAYS = 30


def _num(value):
    try:
        return float(str(value or "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def parse_twse(rows):
    out = []
    for r in rows or []:
        day = roc_to_iso(r.get("Date"))
        code = str(r.get("Code") or "").strip()
        if not day or not code:
            continue
        out.append({"code": code, "name": str(r.get("Name") or "").strip(), "ex_date": day,
                    "kind": str(r.get("Exdividend") or "").strip(),
                    "cash": _num(r.get("CashDividend")), "stock": _num(r.get("StockDividendRatio"))})
    return out


def parse_tpex(rows):
    out = []
    for r in rows or []:
        day = roc_to_iso(r.get("ExRrightsExDividendDate"))
        code = str(r.get("SecuritiesCompanyCode") or "").strip()
        if not day or not code:
            continue
        kind = str(r.get("ExRrightsExDividend") or "").replace("除", "").strip()
        out.append({"code": code, "name": str(r.get("CompanyName") or "").strip(), "ex_date": day,
                    "kind": kind, "cash": _num(r.get("CashDividend")), "stock": _num(r.get("StockDividendRatio"))})
    return out


def fetch_schedule(http):
    items = []
    r = http.get("https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL", headers=_HEADERS, timeout=15)
    r.raise_for_status()
    items += parse_twse(r.json())
    r = http.get("https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost", headers=_HEADERS, timeout=15)
    r.raise_for_status()
    items += parse_tpex(r.json())
    return items


def previous_trading_day(day: date, is_trading_day=None):
    d = day - timedelta(days=1)
    for _ in range(10):
        if d.weekday() < 5 and (is_trading_day is None or is_trading_day(d)):
            return d
        d -= timedelta(days=1)
    return d


def describe(item):
    bits = []
    if item.get("cash"):
        bits.append(f"每股配息 {item['cash']:g} 元")
    if item.get("stock"):
        bits.append(f"每千股配股 {item['stock'] * 1000:,.2f} 股")
    return "、".join(bits) or "現金增資除權（無配息配股）"


def label(item):
    has_cash, has_stock = bool(item.get("cash")), bool(item.get("stock"))
    return "除權息" if has_cash and has_stock else "除息" if has_cash else "除權"


def reminder_events(schedule, today: date, is_trading_day=None):
    """今天是除權息日前一個交易日的那些，做成事件庫格式（kind=exdiv）。"""
    out = []
    for item in schedule:
        ex = date.fromisoformat(item["ex_date"])
        if ex <= today or previous_trading_day(ex, is_trading_day) != today:
            continue
        title = f"{ex.month}/{ex.day} {label(item)}｜{describe(item)}"
        out.append({"id": event_id("exdiv", item["code"], item["ex_date"], title), "kind": "exdiv",
                    "code": item["code"], "name": item["name"], "day": item["ex_date"], "time": "",
                    "title": title, "detail": "明天起買進就領不到這次股利。",
                    "cash": item.get("cash") or None, "stock": item.get("stock") or None})
    return out


def upcoming_for_positions(schedule, positions, today: date, window=WINDOW_DAYS):
    """positions: {code: shares}。回傳依日期排序的持股除權息。"""
    end = (today + timedelta(days=window)).isoformat()
    rows = []
    for item in schedule:
        shares = positions.get(item["code"])
        if not shares or not (today.isoformat() <= item["ex_date"] <= end):
            continue
        rows.append({**item, "shares": shares,
                     "est_cash": shares * item["cash"] if item.get("cash") else 0,
                     "est_stock": int(shares * item["stock"]) if item.get("stock") else 0})
    rows.sort(key=lambda r: (r["ex_date"], r["code"]))
    return rows


EX_CSS = """
.exd-card{margin:0 0 12px;padding:12px 14px;border-radius:var(--st-radius,16px);background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06))}
.exd-head{display:flex;justify-content:space-between;align-items:baseline;margin:0 0 4px}
.exd-head b{font-size:15px;font-weight:900;color:var(--st-ink,#1d2939)}
.exd-head small{font-size:11px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
.exd-row{display:grid;grid-template-columns:52px minmax(0,1fr) auto;gap:10px;align-items:center;padding:9px 0;border-top:1px solid var(--st-sep,#eef2f5)}
.exd-head+.exd-row{border-top:0}
#app-page-content a.exd-row,#app-page-content a.exd-row *{text-decoration:none!important}
.exd-date{display:flex;flex-direction:column;align-items:center;padding:5px 0;border-radius:10px;background:var(--st-soft,#f1f5f8);line-height:1.15}
.exd-date b{font-size:15px;font-weight:900;color:var(--st-ink,#1d2939);font-variant-numeric:tabular-nums}
.exd-date small{font-size:10px;font-weight:800;color:var(--st-ink-faint,#7b8795)}
.exd-date.soon{background:#fdeeee}.exd-date.soon small{color:#c2453a}
.exd-main{min-width:0}
.exd-main b{display:block;font-size:14.5px;font-weight:800;color:var(--st-ink,#1d2939);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.exd-main small{display:block;font-size:11.5px;font-weight:700;color:var(--st-ink-faint,#7b8795)}
.exd-amt{text-align:right;font-variant-numeric:tabular-nums}
.exd-amt b{display:block;font-size:14px;font-weight:900;color:var(--st-up,#D93025)}
.exd-amt small{font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
.exd-note{margin:6px 0 0;font-size:10.5px;color:var(--st-ink-faint,#94a3ae);line-height:1.5}
"""


def render_card(rows, today: date):
    if not rows:
        return ""
    weekdays = "一二三四五六日"
    items = []
    for r in rows:
        ex = date.fromisoformat(r["ex_date"])
        soon = (ex - today).days <= 1
        amount = []
        if r["est_cash"]:
            amount.append(f'<b>約 {r["est_cash"]:,.0f} 元</b>')
        if r["est_stock"]:
            amount.append(f'<b>約 {r["est_stock"]:,} 股</b>')
        items.append(
            f'<a class="exd-row" href="/web/stock-analysis?code={html.escape(r["code"])}" data-app-nav="1">'
            f'<span class="exd-date{" soon" if soon else ""}"><small>{ex.month}月</small><b>{ex.day}</b></span>'
            f'<span class="exd-main"><b>{html.escape(r["name"])} {html.escape(r["code"])}</b>'
            f'<small>{"明天" if (ex - today).days == 1 else "今天" if ex == today else "週" + weekdays[ex.weekday()]}{label(r)}・{html.escape(describe(r))}・{r["shares"]:,} 股</small></span>'
            f'<span class="exd-amt">{"".join(amount)}<small>預估</small></span></a>')
    return (f'<style>{EX_CSS}</style><section class="exd-card" aria-label="即將除權息">'
            f'<div class="exd-head"><b>即將除權息</b><small>未來 {WINDOW_DAYS} 天・你的持股</small></div>'
            f'{"".join(items)}'
            + ('<p class="exd-note">有配股的那幾檔，除權日當天會自動把股數加上去（總成本不變、畸零股捨去），'
               '操作日誌會留一筆紀錄。</p>' if any(r["est_stock"] for r in rows) else '') +
            '<p class="exd-note">預估＝目前股數 × 每股配發，實際入帳會扣匯費與二代健保補充保費，以券商為準。'
            '資料來源：證交所／櫃買中心除權除息預告表。</p></section>')


def placeholder():
    return '<div data-lazy-src="/web/api/exdiv-upcoming" data-lazy-quiet></div>'
