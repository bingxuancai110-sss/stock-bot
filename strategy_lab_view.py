"""策略研究頁要畫的資料：把研究快照整理成六份名單＋每檔的數字、走勢、每月營收。

只整理既有結果，不改選股計算；沒有的數字一律是 None，畫面顯示「沒有資料」。
"""
import re

KEYS = ("四因子複合", "營收動能", "價格動能", "ROE品質", "低波動", "價值")
FACTORS = ("公司獲利能力", "股價趨勢", "價格穩定度", "營收成長")
MONTHS = 6


def _number(value):
    found = re.search(r"[+-]?\d+(?:\.\d+)?", str(value if value is not None else "").replace(",", ""))
    return float(found[0]) if found else None


def _rows(payload, key):
    rows = ((payload or {}).get("strategy_data") or {}).get(key)
    return [r for r in rows if isinstance(r, dict) and r.get("code")] if isinstance(rows, list) else []


def listed_codes(payload):
    """六份名單上的股票代號，不重複、照出現順序。"""
    return list(dict.fromkeys(str(r["code"]) for key in KEYS for r in _rows(payload, key)))


def _facts(key, row):
    details = {str(m[0]): m[1] for m in row.get("detail_metrics") or [] if isinstance(m, (list, tuple)) and len(m) > 1}
    metric = _number(row.get("metric"))
    out = {"roe": _number(row.get("roe")), "pe": _number(row.get("pe")), "pb": _number(row.get("pb")),
           "dy": _number(row.get("yield")), "vol": _number(details.get("波動率")),
           "rev": _number(details.get("累計營收YoY") or details.get("最新累計營收年增")),
           "yoy": _number(details.get("當月營收YoY") or details.get("當月YoY"))}
    # 股價資料不夠半年的，研究結果用的是三個月漲幅，畫面要寫清楚是哪一段。
    for label, window in (("120", "半年"), ("60", "三個月")):
        value = _number(details.get(label + "D報酬") or details.get(label + "日報酬"))
        if value is not None:
            out.update(ret=value, win=window)
            break
    if key == "價格動能" and metric is not None:
        out.update(ret=metric, win="三個月" if str(row.get("metric_label") or "").startswith("60") else "半年")
    if key == "營收動能":
        out["rev"] = metric
    if key == "ROE品質":
        out["roe"] = metric
    if key == "低波動":
        out["vol"] = metric
    return {k: v for k, v in out.items() if v is not None}


def _thin(closes, limit=61):
    """走勢圖用的點數；從最後一天往回等距取，最新收盤一定留著。"""
    step = max(1, -(-len(closes) // limit))
    return closes[::-1][::step][::-1]


def build_view(payload, closes=None, revenue=None, names=None):
    """closes: {代號: [收盤]}；revenue: {代號: [(期別, 營收千元, 年增%)]}，舊到新。"""
    closes, revenue, names = closes or {}, revenue or {}, names or {}
    stocks, lists, passed, median = {}, {}, {}, None
    for key in KEYS:
        rows = _rows(payload, key)
        lists[key] = [str(r["code"]) for r in rows]
        for row in rows:
            code = str(row["code"])
            stock = stocks.setdefault(code, {"name": code, "ind": ""})
            name = str(row.get("name") or "")
            if stock["name"] == code:
                stock["name"] = name if name and name != code else str(names.get(code) or code)
            stock["ind"] = stock["ind"] or str(row.get("industry") or "")
            for field, value in _facts(key, row).items():
                stock.setdefault(field, value)
            if key == "四因子複合":
                flags = row.get("factor_pass") or {}
                passed[code] = [bool(flags.get(name)) for name in FACTORS]
                for metric in row.get("detail_metrics") or []:
                    if metric and metric[0] == "全體波動中位數" and median is None:
                        median = _number(metric[1])
    steady = set(lists["低波動"])
    for code, stock in stocks.items():
        line = [round(float(v), 2) for v in closes.get(code) or [] if v]
        if len(line) > 20:
            line = line[-121:]
            stock["close"] = line[-1]
            stock["px"] = _thin(line)
            if code in steady:
                tail = line[-61:]
                stock["day"] = [round((b / a - 1) * 100, 1) for a, b in zip(tail, tail[1:])]
        months = []
        for period, amount, yoy in (revenue.get(code) or [])[-MONTHS:]:
            if amount is None:
                continue
            amount = float(amount) / 100000  # 千元 → 億元
            # 去年同月由年增率反推；年增低於 -100% 代表正負號變了，反推沒有意義。
            last = amount / (1 + float(yoy) / 100) if yoy is not None and float(yoy) > -100 else None
            months.append([str(period), round(amount, 4), None if last is None else round(last, 4),
                           None if yoy is None else round(float(yoy), 1)])
        if months:
            stock["rv"] = months
    return {"lists": lists, "passed": passed, "stocks": stocks, "median": median,
            "at": (payload or {}).get("built_at")}
