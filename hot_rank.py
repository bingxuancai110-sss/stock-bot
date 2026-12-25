"""全市場熱門排行：漲幅、跌幅、成交金額、爆量。

資料只取證交所 MI_INDEX 與櫃買中心上櫃日收盤兩份官方盤後資料，
不另做評分；「爆量」= 當日成交股數 ÷ 前 5 個交易日平均成交股數。
每一天的資料收盤後就不會再變，所以逐日快取（記憶體＋可選的共享快照）。
"""
from __future__ import annotations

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
