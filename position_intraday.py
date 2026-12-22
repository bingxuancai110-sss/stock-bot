"""持股頁的當日走勢：清單小線一次抓一批，點開的大圖再抓單檔。

資料來自 Yahoo（可能延遲），只拿來畫線；頁面上的現價與損益仍用原本的報價。
每一點是 [開盤後第幾分鐘, 價格]，前端按時間擺放，所以缺幾分鐘也不會把線擠歪。
"""

import re
import time
from datetime import datetime, timedelta, timezone

import requests

SPARK_URL = "https://query1.finance.yahoo.com/v8/finance/spark"
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
HEADERS = {"User-Agent": "Mozilla/5.0"}
CODE = re.compile(r"\d{4,6}[A-Za-z]?|\^TWII")  # ^TWII 是加權指數
MAX_CODES = 40
SESSION_MINUTES = 270  # 09:00–13:30
_TW = timezone(timedelta(hours=8))
_BATCH = 10
_CACHE_LIMIT = 300
_lines, _details = {}, {}


def _suffixes(code, market):
    if code.startswith("^"):
        return ("",)
    return {"上市": (".TW",), "上櫃": (".TWO",)}.get(str(market or ""), (".TW", ".TWO"))


def _points(timestamps, closes):
    """(日期, [[分鐘, 價], …])；只留最後一個交易日、開盤到收盤之間的有效價格。"""
    rows = []
    for stamp, close in zip(timestamps or [], closes or []):
        if not stamp or not close or close <= 0:
            continue
        at = datetime.fromtimestamp(stamp, _TW)
        minute = (at.hour - 9) * 60 + at.minute
        if 0 <= minute <= SESSION_MINUTES:
            rows.append((at.date().isoformat(), minute, round(float(close), 2)))
    if not rows:
        return None, []
    day = rows[-1][0]
    return day, [[minute, close] for row_day, minute, close in rows if row_day == day]


def parse_spark(payload):
    """{代號: {day, prev, p}}"""
    out = {}
    for symbol, item in (payload or {}).items():
        if not isinstance(item, dict):
            continue
        day, points = _points(item.get("timestamp"), item.get("close"))
        previous = item.get("previousClose") or item.get("chartPreviousClose")
        if points and previous:
            out[symbol.split(".")[0]] = {"day": day, "prev": previous, "p": points}
    return out


def parse_chart(payload):
    """單檔大圖：走勢加上當天最高、最低和總量（張）。"""
    chart = payload["chart"]["result"][0]
    meta = chart["meta"]
    day, points = _points(chart.get("timestamp"), chart["indicators"]["quote"][0].get("close"))
    previous = meta.get("previousClose") or meta.get("chartPreviousClose")
    if not points or not previous:
        return None
    volume = meta.get("regularMarketVolume")
    return {"day": day, "prev": previous, "p": points,
            "high": meta.get("regularMarketDayHigh"), "low": meta.get("regularMarketDayLow"),
            "lots": round(volume / 1000) if volume else None}


def _remember(cache, key, value):
    if len(cache) >= _CACHE_LIMIT:
        cache.pop(next(iter(cache)), None)
    cache[key] = (time.time(), value)


def _fresh(cache, key, ttl):
    hit = cache.get(key)
    return hit[1] if hit and time.time() - hit[0] < ttl else None


def lines(codes, markets, ttl):
    """清單小線。抓不到的代號不回傳，頁面就留白，不補假線。"""
    codes = [code for code in dict.fromkeys(codes) if CODE.fullmatch(code)][:MAX_CODES]
    out = {code: hit for code in codes if (hit := _fresh(_lines, code, ttl))}
    symbols = [code + suffix for code in codes if code not in out for suffix in _suffixes(code, markets.get(code))]
    for start in range(0, len(symbols), _BATCH):
        try:
            response = requests.get(SPARK_URL, headers=HEADERS, timeout=8, params={
                "symbols": ",".join(symbols[start:start + _BATCH]), "range": "1d", "interval": "5m"})
            response.raise_for_status()
            found = parse_spark(response.json())
        except (requests.RequestException, ValueError) as exc:
            print(f"⚠️ 持股當日走勢失敗: {type(exc).__name__}", flush=True)
            continue
        for code, line in found.items():
            _remember(_lines, code, line)
            out[code] = line
    return out


def detail(code, market, ttl):
    """點開一檔時的大圖；抓不到回 None。"""
    if not CODE.fullmatch(code):
        return None
    hit = _fresh(_details, code, ttl)
    if hit:
        return hit
    for suffix in _suffixes(code, market):
        try:
            data = parse_chart(requests.get(CHART_URL + code + suffix, headers=HEADERS, timeout=8,
                                            params={"range": "1d", "interval": "2m"}).json())
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
            print(f"⚠️ 個股當日走勢失敗: {type(exc).__name__}", flush=True)
            continue
        if data:
            _remember(_details, code, data)
            return data
    return None
