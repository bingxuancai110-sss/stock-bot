"""Estimates based on consecutive issuer disclosures and dated market observations."""

from active_etf_tracker import number


def comparable_quote(before, after):
    """Fail closed across missing prices, share-count changes and price rebasing."""
    if not before or not after or len(before) < 2 or len(after) < 2:
        return False
    old_close, close = number(before[1]), number(after[1])
    official_pct = number(after[0])
    old_issued = number(before[4]) if len(before) > 4 else None
    issued = number(after[4]) if len(after) > 4 else None
    if not old_close or not close or official_pct is None:
        return False
    if old_issued and issued and abs(issued / old_issued - 1) > .05:
        return False
    observed_pct = 100 * (close / old_close - 1)
    return abs(observed_pct) <= 15 and abs(observed_pct - official_pct) <= 3


def shares(positions, symbol):
    if positions is None:
        return None
    if symbol not in positions:
        return 0
    return number(positions[symbol].get("shares"))


def compare_positions(before, after, symbol, is_comparable):
    old, new = shares(before, symbol), shares(after, symbol)
    if not is_comparable or old is None or new is None:
        return None
    return new - old


def estimated_cost(days, history, quotes, symbol):
    """Replay a separate weighted-average ledger from a disclosed zero position."""
    average = None
    origin = None
    rows = []
    for earlier, day in zip(days, days[1:]):
        prior, current = history.get(earlier), history.get(day)
        old, new = shares(prior, symbol), shares(current, symbol)
        left, right = quotes.get(earlier), quotes.get(day)
        delta = compare_positions(prior, current, symbol, comparable_quote(left, right))
        if new == 0:
            average, origin = None, None
        elif delta is None:
            average, origin = None, None
        elif delta > 0:
            volume, turnover = (number(right[2]), number(right[3])) if len(right) >= 4 else (None, None)
            price = turnover / volume if volume and turnover and volume > 0 and turnover > 0 else None
            if price is None or (old and average is None):
                average, origin = None, None
            else:
                average = (old * (average or 0) + delta * price) / new
                origin = origin or day
        if delta and new is not None:
            rows.append((day, delta, new, average))
    return average, origin, list(reversed(rows))
