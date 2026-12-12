"""ETF Intelligence calculations over dated, complete issuer disclosures."""

from datetime import date
from base64 import b64encode
from hashlib import sha256
import json
from math import log
from statistics import median, pstdev
from zlib import compress

from active_etf_cost_ledger import comparable_quote
from active_etf_metrics import adjusted_quantity, estimate_price
from active_etf_tracker import number


PREFIX = "active_etf_intelligence:v1:"
VERSION = 1
HISTORY_BACKFILL_VERSION = 1
ARCHIVE_AGE = 10 * 365 * 86400
CLASSES = ("增持", "無明顯異動", "減持")


def recover_disclosure_gaps(products, histories, sessions, checked, target, *, limit=12):
    """Try exact-date official sources before replaying the ledger. Existing disclosures win."""
    from active_etf_tracker import get_source
    from etf_issuer_holdings import DATED_ISSUERS, fetch_dated_holdings, issuer_for

    available = {}
    checked = {code: {day: tried for day, tried in days.items() if day in sessions}
               for code, days in checked.items() if code in products}
    candidates = []
    for code, fund in products.items():
        name = fund.get("name") or ""
        if fund.get("kind") != "台股" or issuer_for(name) not in DATED_ISSUERS:
            continue
        days = histories.get(code) or {}
        listed = fund.get("listed")
        if not days and not listed:
            continue
        first, latest = (min(days), max(days)) if days else (listed, target)
        for rank, day in enumerate(sessions):
            if (day > latest or (day == latest and days) or day in days
                    or (listed and day < listed) or checked.get(code, {}).get(day) == target):
                continue
            candidates.append((day < first, rank, code, day, name))
    for _, _, code, day, name in sorted(candidates)[:limit]:
        checked.setdefault(code, {})[day] = target
        item = get_source(lambda: fetch_dated_holdings(code, name, day), None, f"{code} 歷史持股 {day}")
        if item and item["day"] == day:
            clean = {key: value for key, value in item.items() if key not in ("obtained_at", "published_at")}
            available.setdefault(code, {}).update(full_disclosures(code, [clean]))
    return available, checked


def version_of(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def full_disclosures(code, snapshots):
    """Match the existing ETF completeness rules, including legacy stock snapshots."""
    valid = {}
    for item in snapshots:
        try:
            day = date.fromisoformat(item["day"]).isoformat()
        except (KeyError, ValueError, TypeError):
            continue
        positions = item.get("rows")
        if item.get("unit", "shares" if code in {"00981A", "00403A"} else None) != "shares":
            continue
        if not isinstance(positions, dict) or not positions or not item.get("source"):
            continue
        if any(not isinstance(row, dict) or (number(row.get("shares")) or 0) <= 0
               for row in positions.values()):
            continue
        valid[day] = item
    return valid


def merge_inputs(previous, disclosures, observed_at):
    """Keep original issuer versions and the first time each was observed."""
    merged = dict(previous)
    for day, item in disclosures.items():
        snapshot = {key: value for key, value in item.items()
                    if key not in {"obtained_at", "published_at"}}
        versions = merged.get(day, [])
        digest = version_of(snapshot)
        obtained = item.get("obtained_at")
        if any(record["version"] == digest and (not obtained or record["obtained_at"] == obtained)
               for record in versions):
            continue
        merged[day] = [*versions, {
            "version": digest, "obtained_at": obtained or observed_at,
            "published_at": item.get("published_at"), "observed_live": bool(obtained), "snapshot": snapshot,
        }]
    return merged


def replay_position(symbol, snapshots, previous_days, quotes, units):
    """Replay an ETF/stock ledger with three independent cost buckets."""
    snapshots = sorted(snapshots.items())
    if not snapshots:
        return None
    unknown = tracked = unpriced = cost = 0.0
    realized = None
    opened = first_cost = None
    cycle = 0
    timeline = []
    previous_day = None
    old = 0
    last_weight = None
    for day, positions in snapshots:
        position = positions.get(symbol, {})
        total = number(position.get("shares")) or 0
        weight = number(position.get("weight")) if total else 0
        if not old and not total:
            previous_day = day
            last_weight = 0
            continue
        quote = quotes.get(day)
        prior_quote = quotes.get(previous_day)
        continuous = previous_days.get(day) == previous_day and previous_day is not None
        comparable = continuous and comparable_quote(prior_quote, quote)
        # A reliable close comparison fails across rebasing and share-count changes.
        reference_price, price_source = estimate_price(quote)
        change = total - old if comparable else None
        units_change = adjusted_quantity(old, total, units.get(previous_day), units.get(day)) if comparable else None
        amount = None
        event = "無異動"
        if not previous_day:
            cycle += 1
            event, unknown = "既有部位", total
        elif not continuous or (not comparable and bool(prior_quote) and bool(quote)):
            event = "揭露缺口" if not continuous else "疑似公司行動或價格基準變化"
            if not old:
                cycle += 1
                opened = None
            unknown, tracked, unpriced, cost, first_cost = total, 0.0, 0.0, 0.0, None
        elif total != old:
            if old == 0:
                cycle += 1
                opened = day if comparable else None
            if total > old:
                event = "新增" if not old else "增持"
                if comparable and reference_price is not None:
                    tracked += total - old
                    cost += (total - old) * reference_price
                    first_cost = first_cost or day
                else:
                    unpriced += total - old
            else:
                event = "完全退出" if total == 0 else "減持"
                fraction = total / old
                if comparable and reference_price is not None and tracked:
                    amount = (tracked * reference_price - cost) * (1 - fraction)
                    realized = (realized or 0.0) + amount
                unknown, tracked, unpriced, cost = (
                    unknown * fraction, tracked * fraction, unpriced * fraction, cost * fraction)

        average = cost / tracked if tracked else None
        close = number(quote[1]) if quote and len(quote) > 1 else None
        timeline.append({
            "day": day, "event": event, "cycle": cycle, "observed_open": opened,
            "shares": total, "unknown": unknown, "tracked": tracked, "unpriced": unpriced,
            "basis_value": cost, "average": average, "first_cost": first_cost,
            "coverage": 100 * min(tracked / total, 1) if total else None,
            "unrealized": tracked * close - cost if close is not None and tracked else None,
            "realized": amount, "raw": change, "adjusted": units_change,
            "flow_uncertain": bool(change and (
                not units.get(day) or not units.get(previous_day) or units[day] != units[previous_day])),
            "unit_change": (units[day] - units[previous_day]
                            if units.get(day) and units.get(previous_day) else None),
            "price_source": price_source if comparable and change else None,
            "close": close, "weight": weight,
            "weight_delta": weight - last_weight if comparable and weight is not None and last_weight is not None else None,
            "comparable": comparable, "continuous": continuous,
            "allocation_amount": units_change * reference_price if units_change is not None and reference_price is not None else None,
            "raw_amount": change * reference_price if change is not None and reference_price is not None else None,
        })
        if not total:
            opened = None
            first_cost = None
        old, previous_day, last_weight = total, day, weight
    if not timeline:
        return None
    return {"baseline": snapshots[0][0], "current": timeline[-1], "realized": realized,
            "timeline": timeline}


def fund_costs(disclosures, previous_days, quotes, units, symbols):
    portfolios = {day: item["rows"] for day, item in disclosures.items()}
    return {symbol: result for symbol in sorted(symbols)
            if (result := replay_position(symbol, portfolios, previous_days, quotes.get(symbol, {}), units))}


def pack(value):
    return {"packed": b64encode(compress(json.dumps(value, ensure_ascii=False,
                                                    separators=(",", ":")).encode())).decode()}


def lifecycle(timeline):
    """Confirm routine phase changes after two consecutive comparable observations."""
    phase, pending, streak = "資料不足", None, 0
    highest = None
    transitions = []
    active_cycle = None
    for row in timeline:
        if row["cycle"] != active_cycle:
            highest = None
            active_cycle = row["cycle"]
        weight = row["weight"]
        if weight is not None and row["shares"]:
            highest = max(weight, highest if highest is not None else weight)
        adjusted, change = row["adjusted"], row["weight_delta"]
        if row["event"] == "完全退出":
            phase_to, reason = "完全退出", "完整快照確認持股歸零"
        elif row["event"] == "新增" and row["observed_open"] == row["day"]:
            phase_to, reason = "初始建倉", "前一交易日完整快照未持有"
        elif adjusted is None or change is None or not row["continuous"]:
            phase_to, reason = "資料不足", "缺少可比持股、權重或基金單位"
        else:
            if adjusted > 0 and change >= .1:
                signal, reason = "加速配置", "連續兩次調整後增持且權重上升至少 0.1 個百分點"
            elif adjusted < 0 and change <= -.1:
                signal, reason = "降低配置", "連續兩次調整後減持且權重下降至少 0.1 個百分點"
            else:
                signal, reason = "穩定持有", "連續兩次未出現達門檻的同向配置變化"
            streak = streak + 1 if signal == pending else 1
            pending = signal
            if streak < 2:
                continue
            phase_to = signal
        if phase_to != phase:
            transitions.append({"day": row["day"], "phase": phase_to, "reason": reason, "cycle": active_cycle})
            phase = phase_to
        if phase_to in {"完全退出", "初始建倉", "資料不足"}:
            pending, streak = None, 0
    return {"current": phase, "peak": highest, "transitions": transitions}


def percentile(history, value):
    """Midrank percentile avoids calling a constant series an extreme."""
    return 100 * sum((x < value) + .5 * (x == value) for x in history) / len(history)


def fund_activity(disclosures, costs, quotes):
    top = {day: sum(sorted((number(row.get("weight")) for row in snap["rows"].values()
                            if number(row.get("weight")) is not None), reverse=True)[:10])
           for day, snap in disclosures.items()}
    by_day = {}
    for symbol, ledger in costs.items():
        for row in ledger["timeline"]:
            by_day.setdefault(row["day"], {})[symbol] = row
    lookback = {}
    for symbol, dates in quotes.items():
        observations = sorted((day, quote) for day, quote in dates.items() if quote and len(quote) > 1)
        for i, (day, quote) in enumerate(observations):
            if i < 20:
                continue
            window = observations[i - 20:i]
            returns = [number(point[0]) for _, point in window]
            if any(pct is None for pct in returns):
                continue
            momentum = 1.0
            for pct in returns:
                momentum *= 1 + pct / 100
            lookback[symbol, day] = (100 * (momentum - 1), pstdev(returns), number(quote[0]))
    result = {}
    for day, rows in sorted(by_day.items()):
        active = [(symbol, row) for symbol, row in rows.items() if row["adjusted"] is not None]
        # A fund-level intensity requires comparable observations across the whole disclosed portfolio.
        if active and len(active) == len(rows):
            eligible = [abs(row["weight_delta"]) for _, row in active if row["weight_delta"] is not None]
            intensity = sum(eligible) / 2 if len(eligible) == len(rows) else None
        else:
            intensity = None
        additions = [lookback[symbol, day] for symbol, row in active
                     if row["adjusted"] > 0 and (symbol, day) in lookback]
        holder_volatility = [lookback[symbol, day][1] for symbol, row in active
                             if row["shares"] and (symbol, day) in lookback]
        same_day_moves = [p[2] for p in additions if p[2] is not None]
        result[day] = {"intensity": intensity, "top10": top.get(day),
                       "comparable": len(active), "observed": len(rows),
                       "trend": 100 * sum(p[0] > 0 for p in additions) / len(additions) if additions else None,
                       "contrarian": 100 * sum(pct < 0 for pct in same_day_moves) / len(same_day_moves)
                       if same_day_moves else None,
                       "volatility": -median(holder_volatility) if holder_volatility else None,
                       "changes": sorted([(symbol, row["adjusted"]) for symbol, row in active if row["adjusted"]],
                                         key=lambda item: -abs(item[1]))[:10]}
    return result


def detect_anomalies(activity):
    observations, events = [], []
    for day, row in sorted(activity.items()):
        value = row["intensity"]
        if value is None:
            continue
        baseline = observations[-120:]
        if len(baseline) >= 20:
            score = percentile(baseline, value)
            center = median(baseline)
            mad = median(abs(x - center) for x in baseline)
            if score >= 90 and value > center:
                events.append({"day": day, "percentile": score, "sample": len(baseline),
                               "level": "高度異常" if score >= 99 else "顯著異常" if score >= 95 else "值得注意",
                               "median": center, "intensity": value,
                               "robust_z": .67448975 * (value - center) / mad if mad else None,
                               "reason": "基金配置權重變動強度高於自身歷史",
                               "changes": row["changes"], "comparable": row["comparable"],
                               "observed": row["observed"]})
        observations.append(value)
    return {"events": events, "eligible": len(observations)}


def compare_funds(funds, code, window):
    target = funds[code]
    days = sorted(target.get("activity", {}))
    basis = days[-1] if days else None
    if not basis:
        return {"sample": 0, "peers": 0, "scores": {}}
    def metrics(fund):
        start = days[-window] if window and len(days) >= window else days[0]
        rows = [row for day, row in sorted(fund.get("activity", {}).items()) if start <= day <= basis]
        result = {}
        for key in ("top10", "intensity", "trend", "contrarian", "volatility"):
            points = [row[key] for row in rows if row.get(key) is not None]
            if len(points) >= 20:
                result[key] = median(points)
        return len(rows), result
    sample, own = metrics(target)
    peers = [metrics(fund)[1] for symbol, fund in funds.items()
             if symbol != code and fund.get("kind") == target.get("kind")]
    scores = {}
    for key, value in own.items():
        values = [row[key] for row in peers if key in row]
        if len(values) >= 3:
            scores[key] = {"score": percentile(values, value), "value": value, "benchmark": median(values),
                           "peers": len(values)}
    return {"sample": sample, "peers": len(peers), "scores": scores, "basis": basis}


def divergence(ledgers):
    by_day = {}
    for fund, ledger in ledgers.items():
        for row in ledger["timeline"]:
            if row["raw"] or row["adjusted"]:
                by_day.setdefault(row["day"], {})[fund] = row
    events = []
    for day, candidates in sorted(by_day.items(), reverse=True):
        for basis in ("adjusted", "raw"):
            positions = [(fund, row) for fund, row in candidates.items() if row[basis]]
            up = [(fund, row) for fund, row in positions if row[basis] > 0]
            down = [(fund, row) for fund, row in positions if row[basis] < 0]
            if up and down:
                receipt_days = [row.get("received") for _, row in up + down]
                events.append({"day": day, "basis": basis, "up": up, "down": down,
                               "available": max(receipt_days) if all(receipt_days) else None})
                break
    return events


def study_returns(events, session_days, quotes, benchmark):
    """Use the first full trading session after the recorded public observation."""
    results = {}
    for event in events:
        when = event.get("available")
        if not when:
            continue
        start = next((i for i, day in enumerate(session_days) if day > when[:10]), None)
        if start is None:
            continue
        observation = {}
        for window in (5, 20, 60):
            days = session_days[start:start + window]
            if len(days) != window:
                continue
            pairs = [(number((quotes.get(day) or [None])[0]), number(benchmark.get(day))) for day in days]
            if any(stock is None or reference is None for stock, reference in pairs):
                continue
            total = reference_total = 1.0
            for stock, reference in pairs:
                total *= 1 + stock / 100
                reference_total *= 1 + reference / 100
            observation[window] = {"stock": (total - 1) * 100, "benchmark": (reference_total - 1) * 100,
                                   "excess": (total - reference_total) * 100}
        if observation:
            results[event["day"]] = observation
    return results


def forecast_research(ledger, cutoff):
    # Only observed, timestamped releases are eligible for eventual point-in-time features.
    # The replayed historical corpus has no reliable publication timestamps for all its inputs.
    confirmed = sum(row["adjusted"] is not None and row["day"] <= cutoff
                    for row in (ledger or {}).get("timeline", []))
    return {"state": "研究資料累積中", "comparable_days": confirmed, "probabilities": None}


def point_in_time_features(old, costs, versions, market_versions, previous_days):
    """Collect only genuine live observations and keep the first feature revision for validation."""
    features = {symbol: dict(rows) for symbol, rows in old.items()}
    successors = {prior: day for day, prior in previous_days.items()}
    for symbol, ledger in costs.items():
        points = features.setdefault(symbol, {})
        for row in ledger["timeline"]:
            day = row["day"]
            prior_day = previous_days.get(day)
            holding = versions[day][-1]
            prior = (versions.get(prior_day) or [None])[-1]
            market = (market_versions.get(symbol, {}).get(day) or [None])[-1]
            if (not prior or not prior.get("observed_live") or not holding.get("observed_live") or not market
                    or row["adjusted"] is None or not row["shares"]):
                continue
            available = max(holding["obtained_at"], prior["obtained_at"], market["observed_at"])
            if available[:10] != day:
                continue
            if day not in points:
                points[day] = {"as_of": available, "holding_version": holding["version"],
                               "features": {key: row[key] for key in
                                            ("adjusted", "weight", "coverage", "unrealized", "unit_change")},
                               "target": None}
        timeline = {row["day"]: row for row in ledger["timeline"]}
        for day, point in points.items():
            next_day = successors.get(day)
            next_row = timeline.get(next_day)
            if not next_row or next_row["adjusted"] is None:
                continue
            observation = versions[next_day][-1]
            if not observation.get("observed_live"):
                continue
            minimum = max(1, timeline[day]["shares"] * .001) if day in timeline else None
            if minimum is None:
                continue
            adjusted = next_row["adjusted"]
            class_id = 0 if adjusted >= minimum else 2 if adjusted <= -minimum else 1
            points[day] = {**point, "target": next_day, "actual_class": class_id,
                           "actual_available": observation["obtained_at"], "actual_version": observation["version"]}
    return {symbol: rows for symbol, rows in features.items() if rows}


def walk_forward_baseline(rows):
    """Evaluate expanding class frequencies using labels already available at each cutoff."""
    scored = []
    for sample in sorted(rows, key=lambda row: row["as_of"]):
        counts = [0, 0, 0]
        if "actual_class" not in sample:
            continue
        for candidate in rows:
            if (candidate.get("actual_available") and candidate["actual_available"] < sample["as_of"]
                    and candidate.get("target") and candidate["target"] < sample["as_of"][:10]):
                counts[candidate["actual_class"]] += 1
        if sum(counts) < 60 or min(counts) < 5:
            continue
        probabilities = [(count + 1) / (sum(counts) + 3) for count in counts]
        scored.append((sample["actual_class"], probabilities))
    if not scored:
        return {"evaluated": 0, "available": len(rows)}
    class_count = [sum(actual == i for actual, _ in scored) for i in range(3)]
    predicted = [max(range(3), key=probs.__getitem__) for _, probs in scored]
    predicted_count = [predicted.count(i) for i in range(3)]
    hit = [sum(guess == actual == i for guess, (actual, _) in zip(predicted, scored)) for i in range(3)]
    recalls = [hit[i] / class_count[i] if class_count[i] else None for i in range(3)]
    precisions = [hit[i] / predicted_count[i] if predicted_count[i] else None for i in range(3)]
    return {
        "evaluated": len(scored), "available": len(rows),
        "balanced_accuracy": sum(recalls) / 3 if all(x is not None for x in recalls) else None,
        "recall": dict(zip(CLASSES, recalls)), "precision": dict(zip(CLASSES, precisions)),
        "brier": sum(sum((p - (i == actual)) ** 2 for i, p in enumerate(probs))
                     for actual, probs in scored) / len(scored),
        "log_loss": -sum(log(probs[actual]) for actual, probs in scored) / len(scored),
    }


def refresh_fund(code, fund, raw, old_input, observed_at, get_quotes, previous_day, nav, old_result, *,
                 recovered=None, fallback_quotes=None):
    """Rebuild only when versioned fund/market inputs change. Prior inputs survive source retention."""
    versions = old_input.get("disclosures", {})
    for prior in raw.get("revisions") or []:
        versions = merge_inputs(versions, full_disclosures(code, [prior]), observed_at)
    versions = merge_inputs(versions, {day: item for day, item in (recovered or {}).items() if day not in versions}, observed_at)
    versions = merge_inputs(versions, full_disclosures(code, raw.get("history") or []), observed_at)
    disclosures = {day: rows[-1]["snapshot"] for day, rows in versions.items()}
    if not disclosures:
        return None, None

    previous_days = {day: previous_day(day) for day in disclosures}
    calendar = sorted(set(disclosures) | set(previous_days.values()))
    symbols = {symbol for snap in disclosures.values() for symbol in snap["rows"]}
    previous_quotes = old_input.get("quotes") or {}
    quotes, market_versions = {}, dict(old_input.get("market_versions") or {})
    market = get_quotes(calendar, symbols)
    quote_days = set(calendar)
    for symbol in sorted(symbols):
        prior = previous_quotes.get(symbol, {})
        live_quotes = market.get(symbol, {})
        supplements = {day: row for day, row in (fallback_quotes or {}).get(symbol, {}).items()
                       if day in quote_days}
        quotes[symbol] = {**supplements, **prior, **live_quotes}
        revisions = dict(market_versions.get(symbol) or {})
        for day, new_quote in quotes[symbol].items():
            if new_quote == prior.get(day):
                continue
            revisions[day] = [*revisions.get(day, []), {"observed_at": observed_at, "quote": new_quote}]
        if revisions:
            market_versions[symbol] = revisions
    units = dict(old_input.get("units") or {})
    units.update({point["day"]: point["units"] for point in nav if (number(point.get("units")) or 0) > 0})
    inputs = {"disclosures": versions, "quotes": quotes, "market_versions": market_versions, "units": units}
    fingerprint = version_of({"v": VERSION, "kind": fund.get("kind"), "inputs": inputs})
    if (old_result or {}).get("fingerprint") == fingerprint:
        return inputs, old_result
    costs = fund_costs(disclosures, previous_days, quotes, units, symbols)
    for ledger in costs.values():
        for row in ledger["timeline"]:
            record = versions[row["day"]][-1]
            row["received"] = record["obtained_at"] if record.get("observed_live") else None
    activity = fund_activity(disclosures, costs, quotes)
    features = point_in_time_features((old_result or {}).get("features", {}), costs, versions, market_versions, previous_days)
    return inputs, {
        "fingerprint": fingerprint, "baseline": min(disclosures), "basis": max(disclosures),
        "days": len(disclosures), "kind": fund.get("kind"), "name": fund.get("name") or code,
        "ledgers": costs, "activity": activity, "anomalies": detect_anomalies(activity), "features": features,
    }
