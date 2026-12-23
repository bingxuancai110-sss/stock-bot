"""Yahoo 的 ETF 日線常常隔好幾天才補上收盤，中間是空的；用同一來源的五分線把那幾天補回來。

少了那幾天，月線、支撐壓力和 K 線都會算錯，持股關鍵價位通知也會因為對不上昨收而整檔跳過。
一般股票的空白多半是當天沒有成交，不補。
"""
from datetime import datetime, timedelta, timezone
import threading

RECENT_DAYS = 7  # 五分線只拿得到最近五個交易日，更早的空白補不了
_TZ = timezone(timedelta(hours=8))
_LOCK = threading.Lock()
_FOUND = {"day": None, "bars": {}}


def missing_days(code, timestamps, closes, today):
    """最近幾天有日期、沒收盤的日子；今天不算。"""
    if not str(code).startswith("00"):
        return []
    days = [datetime.fromtimestamp(ts, _TZ).date() for ts, close in zip(timestamps, closes) if close is None]
    return [day for day in days if today - timedelta(days=RECENT_DAYS) <= day < today]


def daily_from_intraday(chart):
    """五分線合成日線：{日期: (收, 高, 低, 量, 開)}。"""
    quote, out = chart["indicators"]["quote"][0], {}
    for ts, o, h, l, c, v in zip(chart["timestamp"], *(quote[key] for key in ("open", "high", "low", "close", "volume"))):
        if not c:
            continue
        day = datetime.fromtimestamp(ts, _TZ).date()
        old = out.get(day)
        out[day] = ((c, max(old[1], h or c), min(old[2], l or c), old[3] + (v or 0), old[4]) if old
                    else (c, h or c, l or c, v or 0, o or c))
    return out


def last_session(meta, timestamps, quote, today):
    """過了午夜，Yahoo 常把剛結束那天的收盤留空，只在 meta 報最後成交價；用它補那一天，格式同 fill。

    只補「meta 報價日期就是那天、而且那天已經過完」的空白；不然畫面會整個退回再前一天的股價。
    """
    try:
        price, seen = float(meta["regularMarketPrice"]), datetime.fromtimestamp(int(meta["regularMarketTime"]), _TZ)
    except (KeyError, TypeError, ValueError):
        return {}
    closes = quote.get("close") or []
    if price <= 0 or seen.date() >= today or not timestamps or len(closes) != len(timestamps) or closes[-1] is not None:
        return {}
    if datetime.fromtimestamp(timestamps[-1], _TZ).date() != seen.date():
        return {}
    last = lambda key: ((quote.get(key) or [None])[-1])
    return {seen.date(): (price, max(last("high") or price, price), min(last("low") or price, price),
                          last("volume") or 0, last("open") or price)}


def fill(code, symbol, timestamps, closes, today, get):
    """要補的日子 {日期: (收, 高, 低, 量, 開)}；沒有空白就不連網，抓不到就回空的。"""
    days = missing_days(code, timestamps, closes, today)
    if not days:
        return {}
    with _LOCK:
        if _FOUND["day"] != today:
            _FOUND.update(day=today, bars={})
        found = _FOUND["bars"].get(symbol)
    if found is None:
        try:
            response = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=5m",
                           headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
            found = daily_from_intraday(response.json()["chart"]["result"][0])
        except Exception as exc:
            print(f"⚠️ ETF 日線空白補不到 {code}: {type(exc).__name__}", flush=True)
            return {}
        with _LOCK:
            _FOUND["bars"][symbol] = found
    return {day: found[day] for day in days if day in found}
