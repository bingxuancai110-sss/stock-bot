"""「先逛逛」：沒登入的人用示範持股看真正的頁面，只能看。

安全做法：
- 示範身分只在 web_login_required 裡、GET、而且網址在下面清單時才成立。
  綁定、設定、排行榜、通知、管理頁和所有寫入都看不到這個身分，等於沒登入。
  新加的頁面預設不開放，要開放才加進清單。
- 不建立帳號、不存訪客的任何資料；持股固定寫在這裡，股價和市場資料是真的。
"""
from collections import deque
from datetime import date, datetime
import re
import threading
import time
from urllib.parse import urlencode

UID = "demo:guest"
COOKIE = "stockbot_demo"
HOURS = 6
PER_MINUTE = 300     # 全部訪客合計，避免有人用示範模式大量抓資料

PAGES = frozenset({
    "/web/portfolio", "/web/positions", "/web/more", "/web/active-etf", "/web/workbench", "/web/screener",
    "/web/stocks", "/web/stock-analysis", "/web/stock", "/web/industry-map", "/web/position-trend",
    "/web/active-etf/leader.json", "/web/active-etf/shadow-funds.json", "/web/active-etf/lookup-suggestions",
})
APIS = frozenset("/web/api/" + name for name in (
    "chip-bins", "exdiv-upcoming", "home-chips", "home-watch", "inst-days", "live-quotes", "market-pulse",
    "portfolio/intraday", "positions/crash", "positions/factors", "positions/history", "positions/intraday",
    "positions/quotes", "positions/risk", "positions/trim", "pick-factors",
    "stock-chips", "stock-compare", "stock-news", "stock-page", "stock-quarterly", "stock-resolve", "stock-suggest", "stock-switch", "stocks/marks",
    "taiex/intraday", "workbench/flow", "workbench/kline", "workbench/quotes", "workbench/short-term",
    "workbench/snapshot", "workbench/source", "workbench/sparklines", "workbench/strategy-detail",
    "workbench/swing", "workbench/swing-flow", "workbench/value"))
# 會要求重新計算或重抓的參數：示範模式一律不給
_FORCE = ("refresh", "force", "rebuild", "nocache")

# 買進價是當天的實際收盤價
_LOTS = (("2330", 200, 1850.0, "2026-03-10"), ("2454", 100, 1705.0, "2026-03-10"),
         ("0050", 2000, 75.2, "2026-03-10"), ("2317", 1000, 250.0, "2026-05-12"))

_hits = deque()
_lock = threading.Lock()


def positions():
    return [{"id": -i, "code": code, "shares": shares, "cost": cost, "bought_on": date.fromisoformat(day),
             "note": None, "created_at": datetime.fromisoformat(day + "T13:30:00")}
            for i, (code, shares, cost, day) in enumerate(_LOTS, 1)]


def history(bars, taiex):
    """示範持股每天收盤的總市值，格式同 get_portfolio_snapshots；從最後一次買進那天開始。

    bars：代號 -> {close_dates, closes}；taiex：日期 -> 收盤。任何一檔缺那天就跳過。
    """
    start = max(date.fromisoformat(day) for *_rest, day in _LOTS)
    closes = {code: dict(zip((bars.get(code) or {}).get("close_dates") or [], (bars.get(code) or {}).get("closes") or []))
              for code, *_rest in _LOTS}
    cost = sum(shares * price for _code, shares, price, _day in _LOTS)
    days = set.intersection(*(set(day for day, close in row.items() if close) for row in closes.values()), set(taiex))
    return [{"date": day, "value": round(sum(shares * closes[code][day] for code, shares, *_rest in _LOTS)),
             "cost": cost, "taiex": taiex[day]} for day in sorted(days) if day >= start]


def visiting(request):
    """這個瀏覽器按過「先逛逛」。"""
    return request.cookies.get(COOKIE) == "1"


def allows(request):
    return (visiting(request) and request.method in ("GET", "HEAD")
            and (request.path in PAGES or request.path in APIS))


def without_force(request):
    """網址帶了要求重抓的參數時，回傳去掉之後的網址；沒有就回 None。"""
    kept = [(k, v) for k, v in request.args.items(multi=True) if k not in _FORCE]
    if len(kept) == sum(1 for _ in request.args.items(multi=True)):
        return None
    return request.path + ("?" + urlencode(kept) if kept else "")


def too_busy(now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        while _hits and now - _hits[0] > 60:
            _hits.popleft()
        if len(_hits) >= PER_MINUTE:
            return True
        _hits.append(now)
        return False


BLOCKED_TEXT = "先逛逛只能看。用 Google 註冊後就能新增持股、改設定。"
BLOCKED_HTML = ('<div class="card" style="padding:22px;margin:18px 0"><h2>這裡要登入才能用</h2>'
                f'<p>{BLOCKED_TEXT}</p>'
                '<a class="btn" href="/auth/choose" style="display:block;text-align:center;text-decoration:none;padding:13px;'
                'border-radius:12px;background:#244D68;color:#fff;font-weight:800;margin:12px 0">用 Google 註冊</a>'
                '<a href="/web/portfolio" style="display:block;text-align:center;padding:10px">繼續逛</a></div>')

BANNER = ('<div id="sb-demo-bar" role="note" style="position:relative;z-index:60;display:flex;align-items:center;justify-content:center;gap:14px;'
          'padding:calc(8px + env(safe-area-inset-top,0px)) 14px 8px;background:#1E3242;color:#fff;font-size:13px;font-weight:700;line-height:1.5">'
          '<span>示範持股，只能看；股價是真的</span>'
          '<a href="/demo/exit" style="flex:none;padding:3px 12px;border-radius:99px;border:1px solid rgba(255,255,255,.45);color:#fff;text-decoration:none;font-weight:700">離開</a></div>'
          # 富果金鑰要登入才能填，示範模式不顯示那張卡。
          '<style>#stockbot-fugle-panel{display:none!important}</style>')
_BODY = re.compile(r"<body\b[^>]*>", re.I)


def add_banner(html):
    """整頁 HTML 最上面加一條「這是示範」；片段沒有 body，不會被改到。"""
    return _BODY.sub(lambda m: m.group(0) + BANNER, html, count=1)
