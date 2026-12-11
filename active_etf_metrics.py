"""Comparable ETF disclosure metrics. Missing data stays unknown."""

from active_etf_cost_ledger import comparable_quote, shares
from active_etf_tracker import number


def nav_by_day(history):
    return {fund: {row["day"]: row for row in points} for fund, points in history.items()}


def adjusted_quantity(old, new, prior_units, current_units):
    """Remove proportional change due to issuance; reject possible fund splits."""
    old_units, new_units = number(prior_units), number(current_units)
    if old is None or new is None or not old_units or not new_units or min(old_units, new_units) < 0:
        return None
    ratio = new_units / old_units
    if not .5 < ratio < 2:
        return None
    return new - old * ratio


def estimate_price(quote):
    if not quote or len(quote) < 2:
        return None, None
    volume, turnover = (number(quote[2]), number(quote[3])) if len(quote) >= 4 else (None, None)
    if volume and turnover and volume > 0 and turnover > 0:
        return turnover / volume, "當日成交均價"
    close = number(quote[1])
    return (close, "當日正式收盤") if close and close > 0 else (None, None)


def comparable_change(before, after, symbol, quote_before, quote, units_before=None, units=None):
    if before is None or after is None or not comparable_quote(quote_before, quote):
        return None
    old, new = shares(before, symbol), shares(after, symbol)
    if old is None or new is None:
        return None
    old_weight = number(before[symbol].get("weight")) if symbol in before else 0
    weight = number(after[symbol].get("weight")) if symbol in after else 0
    price, source = estimate_price(quote)
    delta = new - old
    adjusted = adjusted_quantity(old, new, units_before, units)
    status = ("無變動" if delta == 0 else "新增" if old == 0 else
              "完全退出" if new == 0 else "增持" if delta > 0 else "減持")
    old_units, new_units = number(units_before), number(units)
    return {"raw": delta, "adjusted": adjusted, "weight": weight - old_weight if weight is not None and old_weight is not None else None,
            "rawAmount": delta * price if price is not None else None,
            "adjustedAmount": adjusted * price if adjusted is not None and price is not None else None,
            "priceSource": source, "status": status,
            "unitChange": new_units - old_units if old_units and new_units else None}


def available_sum(values):
    known = [value for value in values if value is not None]
    return sum(known) if known else None
