"""全市場熱門排行：漲幅、跌幅、成交金額、爆量。

資料只取證交所 MI_INDEX 與櫃買中心上櫃日收盤兩份官方盤後資料，
不另做評分；「爆量」= 當日成交股數 ÷ 前 5 個交易日平均成交股數。
每一天的資料收盤後就不會再變，所以逐日快取（記憶體＋可選的共享快照）。
"""
from __future__ import annotations

import html
import threading
import time
from datetime import date, datetime, timedelta

TABS = (
    ("gain", "漲幅"),
    ("loss", "跌幅"),
    ("value", "成交金額"),
    ("surge", "爆量"),
)
TOP_N = 30
SURGE_LOOKBACK = 5
MIN_LOTS_FOR_MOVE = 100      # 漲跌幅排行只看成交 100 張以上，避免冷門股一張就上榜
MIN_LOTS_FOR_SURGE = 1000    # 爆量至少 1,000 張
MIN_SURGE_RATIO = 2.0
POST_CLOSE_HHMM = (14, 30)   # 官方盤後資料約 14:00–14:30 公布
BOARD_TTL = 600
EMPTY_DAY_RETRY = 600

_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
_day_cache: dict[str, dict] = {}
_empty_day_at: dict[str, float] = {}
_board_cache = {"at": 0.0, "key": None, "data": None}
_lock = threading.Lock()


def _num(value):
    text = str(value if value is not None else "").replace(",", "").replace("+", "").strip()
    if not text or text in ("--", "---", "X"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def is_common_stock(code: str) -> bool:
    return len(code) == 4 and code.isdigit() and not code.startswith("0")


def is_etf(code: str) -> bool:
    return code.startswith("00") and 4 <= len(code) <= 6


def _parse_twse(payload, day_text):
    out = {}
    if not isinstance(payload, dict) or str(payload.get("stat") or "").upper() != "OK":
        return out
    if str(payload.get("date") or "")[:8] != day_text:
        return out
    for table in payload.get("tables") or []:
        fields = [str(f).strip() for f in (table.get("fields") or [])]
        need = ("證券代號", "證券名稱", "成交股數", "成交金額", "收盤價", "漲跌(+/-)", "漲跌價差")
        if not all(n in fields for n in need):
            continue
        idx = {n: fields.index(n) for n in need}
        for row in table.get("data") or []:
            if len(row) <= max(idx.values()):
                continue
            code = str(row[idx["證券代號"]]).strip()
            close = _num(row[idx["收盤價"]])
            diff = _num(row[idx["漲跌價差"]])
            sign = str(row[idx["漲跌(+/-)"]])
            if not code or close is None or close <= 0 or diff is None:
                continue
            diff = -abs(diff) if "-" in sign else abs(diff)
            out[code] = {
                "name": str(row[idx["證券名稱"]]).strip(),
                "close": close,
                "open": _num(row[fields.index("開盤價")]) if "開盤價" in fields else None,
                "change": diff,
                "volume": _num(row[idx["成交股數"]]) or 0.0,
                "value": _num(row[idx["成交金額"]]) or 0.0,
                "market": "上市",
            }
    return out


def _parse_tpex(payload, day_text):
    out = {}
    if not isinstance(payload, dict):
        return out
    if str(payload.get("date") or "").replace("/", "").replace("-", "")[:8] != day_text:
        return out
    for table in payload.get("tables") or []:
        fields = [str(f).replace("<br>", "").strip() for f in (table.get("fields") or [])]
        need = ("代號", "名稱", "收盤", "漲跌", "成交股數", "成交金額(元)")
        if not all(n in fields for n in need):
            continue
        idx = {n: fields.index(n) for n in need}
        for row in table.get("data") or []:
            if len(row) <= max(idx.values()):
                continue
            code = str(row[idx["代號"]]).strip()
            close = _num(row[idx["收盤"]])
            diff = _num(row[idx["漲跌"]])
            if not code or close is None or close <= 0 or diff is None:
                continue
            if str(row[idx["漲跌"]]).strip().startswith("-"):
                diff = -abs(diff)
            out[code] = {
                "name": str(row[idx["名稱"]]).strip(),
                "close": close,
                "open": _num(row[fields.index("開盤")]) if "開盤" in fields else None,
                "change": diff,
                "volume": _num(row[idx["成交股數"]]) or 0.0,
                "value": _num(row[idx["成交金額(元)"]]) or 0.0,
                "market": "上櫃",
            }
    return out


def fetch_day(day: date, http):
    """抓某一天上市＋上櫃收盤；非交易日或尚未公布回傳 {}。"""
    day_text = day.strftime("%Y%m%d")
    twse = http.get("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX",
                    params={"date": day_text, "type": "ALLBUT0999", "response": "json"},
                    headers=_HEADERS, timeout=10)
    twse.raise_for_status()
    rows = _parse_twse(twse.json(), day_text)
    if not rows:
        return {}
    tpex = http.get("https://www.tpex.org.tw/www/zh-tw/afterTrading/otc",
                    params={"date": day.strftime("%Y/%m/%d"), "type": "EW", "response": "json"},
                    headers=_HEADERS, timeout=10)
    tpex.raise_for_status()
    otc = _parse_tpex(tpex.json(), day_text)
    if not otc:
        # 上櫃尚未公布時不要存半套資料，稍後再試。
        raise ValueError("TPEx 收盤資料尚未公布")
    rows.update(otc)
    return rows


def _get_day(day: date, http, store=None):
    key = day.strftime("%Y%m%d")
    if key in _day_cache:
        return _day_cache[key]
    if time.time() - _empty_day_at.get(key, 0) < EMPTY_DAY_RETRY:
        return {}
    if store is not None:
        saved = store.load(key)
        if isinstance(saved, dict) and saved:
            _day_cache[key] = saved
            return saved
    rows = fetch_day(day, http)
    if rows:
        _day_cache[key] = rows
        if len(_day_cache) > 12:
            for old in sorted(_day_cache)[:-12]:
                _day_cache.pop(old, None)
        if store is not None:
            try:
                store.save(key, rows, day)
            except Exception:
                pass
    else:
        _empty_day_at[key] = time.time()
    return rows


def _first_candidate(now: datetime) -> date:
    today = now.date()
    if (now.hour, now.minute) >= POST_CLOSE_HHMM:
        return today
    return today - timedelta(days=1)


def collect_days(now: datetime, http, store=None, need=1 + SURGE_LOOKBACK, max_back=20):
    """由近到遠取得 need 個交易日的收盤資料：[(date, rows), ...]。"""
    found = []
    cursor = _first_candidate(now)
    for _ in range(max_back):
        if len(found) >= need:
            break
        if cursor.weekday() < 5:
            try:
                rows = _get_day(cursor, http, store)
            except Exception:
                rows = {}
                if not found:
                    # 最新一天抓失敗（例如上櫃還沒公布），先退一天，稍後重試。
                    _empty_day_at[cursor.strftime("%Y%m%d")] = time.time()
            if rows:
                found.append((cursor, rows))
        cursor -= timedelta(days=1)
    return found


def build_board(days, include_etf=False):
    if not days:
        return None
    latest_day, latest = days[0]
    history = [rows for _, rows in days[1:]]

    def wanted(code):
        return is_common_stock(code) or (include_etf and is_etf(code))

    items = []
    for code, row in latest.items():
        if not wanted(code):
            continue
        prev = row["close"] - row["change"]
        pct = (row["change"] / prev * 100.0) if prev > 0 else None
        past = [h[code]["volume"] for h in history if code in h and h[code].get("volume")]
        avg = sum(past) / len(past) if len(past) >= 3 else None
        items.append({
            "code": code, "name": row["name"], "market": row.get("market", ""),
            "close": row["close"], "change": row["change"], "pct": pct,
            "lots": row["volume"] / 1000.0, "value": row["value"],
            "ratio": (row["volume"] / avg) if avg else None,
        })

    movers = [i for i in items if i["pct"] is not None and i["lots"] >= MIN_LOTS_FOR_MOVE]
    gain = sorted((i for i in movers if i["pct"] > 0), key=lambda i: (-i["pct"], -i["value"]))[:TOP_N]
    loss = sorted((i for i in movers if i["pct"] < 0), key=lambda i: (i["pct"], -i["value"]))[:TOP_N]
    value = sorted((i for i in items if i["value"] > 0), key=lambda i: -i["value"])[:TOP_N]
    surge = sorted((i for i in items if i["ratio"] and i["ratio"] >= MIN_SURGE_RATIO
                    and i["lots"] >= MIN_LOTS_FOR_SURGE), key=lambda i: -i["ratio"])[:TOP_N]
    up = sum(1 for i in items if i["change"] > 0)
    down = sum(1 for i in items if i["change"] < 0)
    return {
        "day": latest_day.isoformat(), "history_days": len(history),
        "gain": gain, "loss": loss, "value": value, "surge": surge,
        "up": up, "down": down, "count": len(items), "include_etf": include_etf,
    }


def get_board(now: datetime, http, store=None, include_etf=False):
    key = (_first_candidate(now).isoformat(), include_etf)
    with _lock:
        cached = _board_cache
        if cached["key"] == key and cached["data"] and time.time() - cached["at"] < BOARD_TTL:
            return cached["data"]
        days = collect_days(now, http, store)
        board = build_board(days, include_etf=include_etf)
        if board:
            _board_cache.update(at=time.time(), key=key, data=board)
        return board


# ───────────────────────── 畫面 ─────────────────────────

def _fmt_value(v):
    if v >= 1e8:
        return f"{v / 1e8:,.1f} 億"
    return f"{v / 1e4:,.0f} 萬"


def _pct_html(pct):
    if pct is None:
        return '<span class="hr-flat">—</span>'
    if pct > 0:
        return f'<span class="hr-up">▲{pct:.2f}%</span>'
    if pct < 0:
        return f'<span class="hr-down">▼{abs(pct):.2f}%</span>'
    return '<span class="hr-flat">0.00%</span>'


def _row(rank, item, tab):
    code = html.escape(item["code"])
    name = html.escape(item["name"])
    if tab == "value":
        metric = f'<b class="hr-metric">{_fmt_value(item["value"])}</b><small>成交額</small>'
    elif tab == "surge":
        metric = f'<b class="hr-metric">{item["ratio"]:.1f} 倍</b><small>{item["lots"]:,.0f} 張</small>'
    else:
        metric = f'<b class="hr-metric">{_fmt_value(item["value"])}</b><small>成交額</small>'
    return (
        f'<a class="hr-row" href="/web/stock-analysis?code={code}" data-app-nav="1">'
        f'<span class="hr-rank">{rank}</span>'
        f'<span class="hr-name"><b>{name}</b><small>{code}・{html.escape(item["market"])}</small></span>'
        f'<span class="hr-price"><b>{item["close"]:,.2f}</b>{_pct_html(item["pct"])}</span>'
        f'<span class="hr-side">{metric}</span></a>'
    )


_NOTES = {
    "gain": "收盤漲幅由高到低；只列成交 100 張以上的個股。",
    "loss": "收盤跌幅由大到小；只列成交 100 張以上的個股。",
    "value": "當日成交金額由高到低。",
    "surge": "成交量 ÷ 前 5 個交易日平均量，2 倍以上且成交 1,000 張以上。",
}


HOT_RANK_CSS = """
.hr-wrap{margin:4px 0 24px}
.hr-head{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:2px 2px 10px}
.hr-head small{color:var(--st-ink-soft,#526b84);font-size:13px;font-weight:800}
.hr-breadth{display:flex;gap:12px;font-size:12px;font-weight:800;color:var(--st-ink-soft,#526b84)}
.hr-tabs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;padding:4px;margin:0 0 10px;border-radius:12px;background:var(--st-soft,#eef3f7)}
.hr-tabs a{display:block;padding:9px 0;border-radius:9px;text-align:center;font-size:14px;font-weight:800;color:var(--st-ink-soft,#526b84);text-decoration:none}
.hr-tabs a.on{background:var(--st-surface,#fff);color:var(--st-ink,#1d2939);box-shadow:0 2px 8px rgba(20,40,60,.08)}
.hr-tools{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:0 2px 8px;color:var(--st-ink-faint,#7b8795);font-size:12px;line-height:1.5}
.hr-tools a{flex:none;padding:5px 10px;border:1px solid var(--st-line,#d7e0ea);border-radius:999px;color:var(--st-ink-soft,#526b84);font-weight:800;text-decoration:none}
.hr-tools a.on{border-color:var(--st-accent,#2b648a);color:var(--st-accent,#2b648a)}
.hr-list{border-radius:var(--st-radius,16px);background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06));overflow:hidden}
.hr-row{display:grid;grid-template-columns:26px minmax(0,1fr) auto 78px;gap:10px;align-items:center;padding:12px 14px;border-top:1px solid var(--st-sep,#eef2f5);color:inherit;text-decoration:none}
.hr-row:first-child{border-top:0}
.hr-row:active{background:var(--st-soft,#f3f6f9)}
.hr-rank{color:var(--st-ink-faint,#94a3ae);font-size:13px;font-weight:900;text-align:center;font-variant-numeric:tabular-nums}
.hr-row:nth-child(-n+3) .hr-rank{color:var(--st-accent,#2b648a)}
.hr-name{display:flex;flex-direction:column;min-width:0}
.hr-name b{overflow:hidden;font-size:16px;font-weight:800;white-space:nowrap;text-overflow:ellipsis;color:var(--st-ink,#1d2939)}
.hr-name small,.hr-side small{color:var(--st-ink-faint,#7b8795);font-size:11.5px;font-weight:700}
.hr-price{display:flex;flex-direction:column;align-items:flex-end;font-variant-numeric:tabular-nums}
.hr-price b{font-size:15px;font-weight:800;color:var(--st-ink,#1d2939)}
.hr-price span{font-size:12.5px;font-weight:800}
.hr-side{display:flex;flex-direction:column;align-items:flex-end;font-variant-numeric:tabular-nums}
.hr-metric{font-size:13.5px;font-weight:800;color:var(--st-ink-soft,#344054)}
.hr-up{color:var(--st-up,#D93025)}.hr-down{color:var(--st-down,#0B8F55)}.hr-flat{color:var(--st-ink-faint,#7b8795)}
.hr-empty{padding:26px 16px;text-align:center;color:var(--st-ink-faint,#7b8795);font-size:14px;line-height:1.6}
.hr-source{margin:10px 4px 0;color:var(--st-ink-faint,#94a3ae);font-size:11px;line-height:1.6}
@media(max-width:380px){.hr-row{grid-template-columns:22px minmax(0,1fr) auto 66px;gap:7px;padding:11px 10px}.hr-name b{font-size:15px}}
"""


def render_page_body(board, tab="gain", include_etf=False):
    tab = tab if tab in dict(TABS) else "gain"
    etf_q = "&etf=1" if include_etf else ""
    tabs = "".join(
        f'<a class="{"on" if key == tab else ""}" href="/web/hot-rank?tab={key}{etf_q}" data-app-nav="1">{label}</a>'
        for key, label in TABS)
    toggle_href = f"/web/hot-rank?tab={tab}" + ("" if include_etf else "&etf=1")
    toggle = (f'<a class="{"on" if include_etf else ""}" href="{toggle_href}" data-app-nav="1">'
              f'{"含 ETF ✓" if include_etf else "含 ETF"}</a>')
    if not board:
        body = '<div class="hr-empty">交易所收盤資料暫時讀不到，請稍後再試。</div>'
        head_meta = ""
        breadth = ""
    else:
        rows = board.get(tab) or []
        if tab == "surge" and board.get("history_days", 0) < 3:
            body = '<div class="hr-empty">前幾天的成交量資料還不夠，暫時算不出爆量。</div>'
        elif not rows:
            body = '<div class="hr-empty">這個分頁今天沒有符合條件的個股。</div>'
        else:
            body = "".join(_row(n, item, tab) for n, item in enumerate(rows, 1))
        d = board["day"]
        head_meta = f'<small>{int(d[5:7])}/{int(d[8:10])} 收盤</small>'
        breadth = (f'<span class="hr-breadth"><span class="hr-up">上漲 {board["up"]:,}</span>'
                   f'<span class="hr-down">下跌 {board["down"]:,}</span></span>')
    return (
        f'<style>{HOT_RANK_CSS}</style>'
        f'<section class="hr-wrap" id="hot-rank">'
        f'<div class="hr-head">{head_meta}{breadth}</div>'
        f'<nav class="hr-tabs" aria-label="排行種類">{tabs}</nav>'
        f'<div class="hr-tools"><span>{_NOTES[tab]}</span>{toggle}</div>'
        f'<div class="hr-list">{body}</div>'
        '<p class="hr-source">資料來源：臺灣證券交易所每日收盤行情、櫃買中心上櫃股票每日收盤行情。'
        '盤中顯示的是上一個交易日收盤，約 14:30 後更新為當天。</p>'
        '</section>'
    )
