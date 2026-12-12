"""Normalize affected portfolio valuations using audited share changes and official closes."""

from collections import defaultdict
from datetime import date
from math import isfinite
import re

import requests

TWSE_STOCK_DAY = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"


def parse_twse_stock_month(payload, symbol, month):
    title = str(payload.get("title") or "")
    fields = payload.get("fields") or []
    if (payload.get("stat") != "OK" or not re.search(rf"(?<!\d){re.escape(symbol)}(?!\d)", title)
            or "日期" not in fields or "收盤價" not in fields):
        return {}
    date_column, close_column = fields.index("日期"), fields.index("收盤價")
    closes = {}
    for row in payload.get("data") or ():
        try:
            year, m, d = map(int, row[date_column].split("/"))
            session = date(year + 1911 if year < 1911 else year, m, d)
            close = float(row[close_column].replace(",", ""))
        except (AttributeError, IndexError, TypeError, ValueError):
            continue
        if session.replace(day=1) == month and isfinite(close) and close > 0:
            closes[session.isoformat()] = close
    return closes


def fetch_twse_stock_month(symbol, month):
    response = requests.get(TWSE_STOCK_DAY, params={"stockNo": symbol, "date": month.strftime("%Y%m%d"),
                                                   "response": "json"}, timeout=(3, 6))
    response.raise_for_status()
    return parse_twse_stock_month(response.json(), symbol, month)


def repair_valuations(snapshots, actions, traded, official_close):
    """Value only periods where the affected share delta can be verified.

    The old daily totals do not record the capture time or per-stock lots.
    The apply day can contain either version; leave it out of the timeline.
    """
    snapshots_by_day = {point["date"]: point for point in snapshots}
    edits = defaultdict(lambda: [0.0, 0.0])
    unresolved, omitted = set(), set()
    for symbol, effective, applied, old_shares, new_shares, old_cost, new_cost in actions:
        if applied < effective or int(new_shares) <= int(old_shares):
            continue
        impacted = [point["date"] for point in snapshots if effective <= point["date"] < applied]
        omitted.add(applied)
        if not impacted:
            continue
        has_trades = any(effective <= d <= applied for d in traded.get(symbol, ()))
        cost_shift = float(new_cost - old_cost)
        # Audited share conversions preserve basis to within per-lot rounding.
        cost_valid = abs(cost_shift) <= max(.05, .0001 * float(new_shares))
        if has_trades or not cost_valid:
            unresolved.update(impacted)
            continue
        closes = official_close(symbol, impacted)
        for day in impacted:
            close = closes.get(day)
            point = snapshots_by_day[day]
            stale_value = int(old_shares) * close if close else None
            if (stale_value is None or point.get("value") is None or point.get("cost") is None
                    or point["value"] + max(1, stale_value * 1e-6) < stale_value
                    or point["cost"] + max(1, float(old_cost) * 1e-6) < float(old_cost)):
                unresolved.add(day)
                continue
            edits[day][0] += (int(new_shares) - int(old_shares)) * close
            edits[day][1] += cost_shift

    result = []
    corrected = 0
    for point in snapshots:
        day = point["date"]
        if day in unresolved:
            result.append({**point, "performance_break": True})
        elif day in omitted:
            continue
        elif day in edits and point.get("value") is not None and point.get("cost") is not None:
            value, cost = edits[day]
            corrected += 1
            result.append({**point, "value": point["value"] + value, "cost": point["cost"] + cost})
        else:
            result.append(point)
    return result, corrected, len(unresolved)
