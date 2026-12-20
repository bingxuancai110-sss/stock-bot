"""早報用的資金面資料：證交所三大法人買賣金額、全市場成交金額、融資餘額金額。

都是證交所公開的全市場統計（不是個股）。已收盤的日子資料不會再變，所以逐日快取，
每次只補抓新的一天。
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

_BASE = "https://www.twse.com.tw/rwd/zh"
_HEADERS = {"User-Agent": "Mozilla/5.0"}
_LOCK = threading.Lock()
_DAY_CACHE = {}  # {date: {"inst": {...}, "margin": 億元} }


def _int(text):
    try:
        return int(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse_market_days(payload):
    """FMTQIK → [(date, 成交金額(億元), 加權指數)]，由舊到新。"""
    out = []
    for row in (payload or {}).get("data") or []:
        try:
            roc, _shares, value, _count, index, _chg = row[:6]
            y, m, d = (int(x) for x in str(roc).split("/"))
            amount = _int(value)
            if amount is None:
                continue
            out.append((date(y + 1911, m, d), amount / 1e8, float(str(index).replace(",", ""))))
        except (ValueError, TypeError, IndexError):
            continue
    return sorted(out)


def parse_institutions(payload):
    """BFI82U → {'foreign','trust','dealer','total'} 買賣差額（億元）。查無資料回 None。"""
    if not payload or payload.get("stat") != "OK":
        return None
    rows = {str(r[0]): _int(r[3]) for r in payload.get("data") or [] if len(r) >= 4}
    dealer_parts = [v for k, v in rows.items() if k.startswith("自營商") and v is not None]
    foreign = rows.get("外資及陸資(不含外資自營商)")
    trust = rows.get("投信")
    total = rows.get("合計")
    if foreign is None or trust is None or not dealer_parts:
        return None
    dealer = sum(dealer_parts)
    return {"foreign": foreign / 1e8, "trust": trust / 1e8, "dealer": dealer / 1e8,
            "total": (total if total is not None else foreign + trust + dealer) / 1e8}


def parse_margin_amount(payload):
    """MI_MARGN → 融資餘額金額（億元）。"""
    if not payload or payload.get("stat") != "OK":
        return None
    for table in payload.get("tables") or []:
        for row in table.get("data") or []:
            if row and str(row[0]).startswith("融資金額"):
                value = _int(row[-1])
                if value is not None:
                    return value * 1000 / 1e8  # 仟元 → 億元
    return None


def _get(http, path, params):
    resp = http.get(f"{_BASE}/{path}", params=dict(params, response="json"), headers=_HEADERS, timeout=12)
    resp.raise_for_status()
    return resp.json()


def _fetch_day(http, day):
    stamp = day.strftime("%Y%m%d")
    inst = margin = None
    try:
        inst = parse_institutions(_get(http, "fund/BFI82U", {"dayDate": stamp, "type": "day"}))
    except Exception:
        pass
    try:
        margin = parse_margin_amount(_get(http, "marginTrading/MI_MARGN", {"date": stamp, "selectType": "MS"}))
    except Exception:
        pass
    return day, {"inst": inst, "margin": margin}


def fetch_flows(http, today, days=10):
    """回傳 {'turnover': [(日期, 億)], 'index', 'inst': [(日期, {...})], 'margin': [(日期, 億)]}；全失敗回 None。"""
    market = []
    for back in (0, 1):
        first = date(today.year, today.month, 1)
        if back:
            first = (first - timedelta(days=1)).replace(day=1)
        try:
            market = parse_market_days(_get(http, "afterTrading/FMTQIK", {"date": first.strftime("%Y%m%d")})) + market
        except Exception:
            pass
        if len(market) >= 22:
            break
    market = sorted(set(market))
    if not market:
        return None
    recent = [d for d, _a, _i in market][-days:]
    with _LOCK:
        todo = [d for d in recent if d not in _DAY_CACHE]
    if todo:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for day, row in ex.map(lambda d: _fetch_day(http, d), todo):
                if row["inst"] is not None or row["margin"] is not None:
                    with _LOCK:
                        _DAY_CACHE[day] = row
    with _LOCK:
        rows = {d: _DAY_CACHE.get(d) for d in recent}
    iso = lambda d: d.strftime("%Y/%m/%d")
    return {
        "turnover": [(iso(d), a) for d, a, _i in market[-22:]],
        "index": [(iso(d), i) for d, _a, i in market[-22:]],
        "inst": [(iso(d), r["inst"]) for d, r in rows.items() if r and r["inst"]],
        "margin": [(iso(d), r["margin"]) for d, r in rows.items() if r and r["margin"] is not None],
    }
