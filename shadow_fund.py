"""Point-in-time ETF research and deterministic, hypothetical fund accounting."""

from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite, prod, sqrt

VERSION = "shadow-1.3.0"
EXECUTION_MODEL = "SAME_DAY_CLOSE_POST_DISCLOSURE"
DISCLAIMER = "假設性模擬績效。盤後訊號以當日官方收盤價模擬成交，存在時點偏差。"
FUNDS = {
    "SF01": ("共識擴散基金", "近五日至少三檔 ETF 淨增持，且較前五日擴大。"),
    "SF02": ("領先布局基金", "追蹤具有成熟樣本與正超額報酬的領先 ETF，最長 20 個交易日。"),
    "SF03": ("連續增持基金", "近五日至少三日淨增持，最新一日仍為正。"),
    "SF04": ("逆勢信念基金", "近五日含息報酬下跌至少 3%，ETF 仍持續增持。"),
    "SF05": ("BOT 綜合策略基金", "ETF 買盤 70%（前四種方法符合的取平均），加上營收 30%。"),
}
POLICY = {
    "entry": 70, "exit": 50, "cash_factor": 1.5, "buffer": .01, "bps": 5,
    "starting_cash": 10_000_000, "units": 1_000_000,
    "lot": 1000, "min_turnover": 20_000_000, "participation": .01,
    "slippage": .001, "fee": .001425, "tax": .003,
    "stock_cap": None, "industry_cap": None,
    "composite_weights": (.70, .30),
    "minimum_etfs": 3, "minimum_coverage": .75, "stop": .15,
}


def numeric(value):
    try:
        result = float(value)
        return result if isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def positive(value):
    parsed = numeric(value)
    return parsed if parsed is not None and parsed > 0 else None


def point_change(old, new, prior_units, units, nav, close, *, stock_ratio, fund_ratio=1):
    """Return None across unknown inputs. Ratios are new shares per old share."""
    old, new = numeric(old), numeric(new)
    prior_units, units, nav, close, stock_ratio, fund_ratio = map(
        positive, (prior_units, units, nav, close, stock_ratio, fund_ratio))
    if old is None or new is None or min(old, new) < 0:
        return None
    if not all((prior_units, units, nav, close, stock_ratio, fund_ratio)):
        return None
    scaled_units = units / (prior_units * fund_ratio)
    if not .5 < scaled_units < 2:
        return None
    adjusted_old = old * stock_ratio
    raw = new - old
    delta = new - adjusted_old * scaled_units
    bps = delta / units * close / nav * 10000
    return raw, delta, bps


def rank_percentiles(values):
    ordered = sorted(values, key=values.get)
    result = {}
    start = 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and values[ordered[end]] == values[ordered[start]]:
            end += 1
        value = 50 if len(ordered) == 1 else 100 * (start + end - 1) / (2 * (len(ordered) - 1))
        for symbol in ordered[start:end]:
            result[symbol] = value
        start = end
    return result


def total_return(quotes):
    """Use verified wealth relatives only. Never mix price and total returns."""
    returns = [numeric((quote or {}).get("relative")) for quote in quotes]
    if not returns or any(value is None or value <= 0 for value in returns):
        return None
    return prod(returns) - 1


def rank_leaders(episodes, as_of, window=90, coverage=None):
    """Score mature episodes, sharing first place between same-day disclosures."""
    groups = defaultdict(list)
    for event in episodes:
        if not as_of - window < event["session"] <= as_of - 9:
            continue
        if coverage is not None and not all(coverage.get(session, False)
                                            for session in range(event["session"],event["session"]+10)):
            continue
        first = [row for row in event["members"] if row["lag"] == 0]
        later = [row["lag"] for row in event["members"] if row["lag"] > 0]
        for row in event["members"]:
            groups[row["etf"]].append((event, 1 / len(first) if row["lag"] == 0 else 0, later))
    result = {}
    for etf, rows in groups.items():
        leaders = [row for row in rows if row[1]]
        lags = [min(row[2]) for row in leaders if row[2]]
        first = 100 * sum(row[1] for row in rows) / len(rows)
        spread = 100 * len(lags) / len(leaders) if leaders else None
        lag = sum(lags) / len(lags) if lags else None
        score = None
        if len(rows) >= 10 and len(leaders) >= 3:
            score = .40 * first + .35 * spread + .25 * min((lag or 0) / 5, 1) * 100
        excess = {}
        for horizon in (5, 10, 20):
            values = [row[0].get("excess", {}).get(str(horizon)) for row in leaders
                      if row[0]["session"] + horizon <= as_of]
            valid = [value for value in values if value is not None]
            excess[str(horizon)] = {"mean": sum(valid) / len(valid) if valid else None, "n": len(valid)}
        sectors = Counter(row[0]["industry"] for row in leaders if row[0].get("industry"))
        stocks = Counter(row[0]["symbol"] for row in leaders)
        result[etf] = dict(samples=len(rows), leaders=len(leaders), first_share=first,
                           expansion=spread, lead_days=lag, score=score, excess=excess,
                           industries=sectors.most_common(5), stocks=stocks.most_common(5))
    return result


def advance_episodes(day, session, events, prior, stats):
    """Only start episodes for verified new allocations after a 20-session cooldown."""
    updates = {}
    grouped = defaultdict(list)
    for row in events:
        if row["new_layout"]:
            grouped[row["symbol"]].append(row)
    for symbol, rows in grouped.items():
        previous = prior.get(symbol)
        if previous and session - previous["session"] < 10:
            members = {row["etf"] for row in previous["members"]}
            event = dict(previous, members=previous["members"] + [
                dict(etf=row["etf"], day=day, lag=session - previous["session"], bps=row["bps"])
                for row in rows if row["etf"] not in members])
        elif previous and session - previous.get("latest_layout", previous["session"]) <= 20:
            event = dict(previous)
        else:
            first = [dict(etf=row["etf"], day=day, lag=0, bps=row["bps"]) for row in rows]
            qualified = {row["etf"]: stats[row["etf"]]["score"] for row in rows
                         if (stats.get(row["etf"], {}).get("score") or 0) >= 60
                         and (stats[row["etf"]]["excess"]["20"]["mean"] or 0) > 0}
            event = dict(day=day, session=session, symbol=symbol, industry=rows[0]["industry"],
                         members=first, qualified=qualified, reductions=[], excess={})
        event["latest_layout"] = session
        updates[symbol] = event
    for row in events:
        event = updates.get(row["symbol"]) or prior.get(row["symbol"])
        if (event and session - event["session"] < 20 and row["etf"] in event["qualified"]
                and row["bps"] is not None and row["bps"] <= -POLICY["bps"]):
            updates[row["symbol"]] = dict(event, reductions=sorted(set(event["reductions"]) | {row["etf"]}))
    return list(updates.values())


def signals_by_stock(daily, symbols, market, episodes, factors, session, etf_count):
    """Build a shared feature set once. Missing horizons stay null."""
    combined = {symbol: [defaultdict(float) for _ in daily] for symbol in symbols}
    for index, rows in enumerate(daily):
        if rows is not None:
            for row in rows["events"]:
                if row["symbol"] in combined and row["bps"] is not None:
                    combined[row["symbol"]][index][row["etf"]] += row["bps"]
    features = {}
    for symbol, buckets in combined.items():
        quote = market.get(symbol) or {}
        if len(daily) < 10 or any(rows is None for rows in daily[-10:]):
            continue
        # Per-stock coverage must be visible every day. An empty basket is unknown
        # unless the source adapter explicitly proved an observed zero.
        if any(session["observed"] - session["invalid"].get(symbol, 0) <
               max(POLICY["minimum_etfs"], session["expected"] * POLICY["minimum_coverage"])
               for session in daily[-10:]):
            continue
        def net(values):
            counts = Counter()
            for item in values:
                counts.update(item)
            return counts
        recent, previous = net(buckets[-5:]), net(buckets[-10:-5])
        b = sum(value >= 5 for value in recent.values())
        s = sum(value <= -5 for value in recent.values())
        sums = [sum(item.values()) for item in buckets[-5:]]
        feature = dict(b=b, s=s, breadth=(b-s)/max(1, etf_count), participation=b/max(1, etf_count),
                       growth=b-sum(value >= 5 for value in previous.values()), strength=sum(sums),
                       strength10=sum(net(buckets[-10:]).values()), positive_days=sum(value >= 5 for value in sums),
                       latest=sums[-1], relative=quote.get("return5"), downside=quote.get("relative5"))
        episode = episodes.get(symbol)
        if episode and session - episode["session"] < 20:
            available = [value for etf, value in episode["qualified"].items() if etf not in episode["reductions"]]
            if available:
                feature.update(lead_score=sum(available)/len(available), lead_age=session-episode["session"],
                               lead_bps=sum(row["bps"] for row in episode["members"] if row["lag"] == 0),
                               spread=len(episode["members"])/max(1, etf_count))
        features[symbol] = feature

    ranks = {key: rank_percentiles({symbol: row[key] for symbol, row in features.items()
                                   if row.get(key) is not None})
             for key in ("breadth", "participation", "growth", "strength", "strength10",
                         "lead_bps", "spread", "downside")}
    output = {}
    for symbol, row in features.items():
        def mix(*pairs):
            return sum(weight * ranks[key][symbol] for key, weight in pairs)
        liquid = market[symbol].get("turnover20", 0) >= POLICY["min_turnover"]
        scores = [
            mix(("breadth", .40), ("strength", .35), ("growth", .25)),
            (.50*row["lead_score"] + mix(("lead_bps", .30), ("spread", .20))
             if "lead_score" in row else None),
            .40*row["positive_days"]*20 + mix(("strength", .25), ("strength10", .10), ("participation", .25)),
            (.10*row["positive_days"]*20 + mix(("strength", .45), ("participation", .25), ("downside", .20))
             if row.get("downside") is not None else None),
        ]
        eligible = [row["b"] >= 3 and row["b"] > row["s"] and row["growth"] > 0,
                    row.get("lead_age", 20) < 5,
                    row["b"] >= 2 and row["positive_days"] >= 3 and row["latest"] >= 5 and row["strength"] >= 5,
                    row["relative"] is not None and row["relative"] <= -.03 and row["b"] >= 2
                    and row["positive_days"] >= 2 and row["strength"] > 0]
        keep = [row["b"] >= 2 and row["b"] > row["s"] and row["strength"] > 0,
                "lead_score" in row,
                row["positive_days"] >= 2 and row["strength"] > 0,
                row["relative"] is not None and row["relative"] <= 0 and row["strength"] > 0]
        # 前四種方法各看不同情況，很少同時成立，所以只平均符合的那幾種。
        # 已經持有、今天沒有新訊號的，改看還符合續抱的方法。沒有營收資料就不給分。
        passed = eligible if any(eligible) else keep
        matched = {fund: score for fund, score, allowed in zip(FUNDS, scores, passed)
                   if allowed and score is not None}
        revenue = numeric(factors.get(symbol))
        composite = None
        contributions = {}
        if (revenue is not None and 0 <= revenue <= 100
                and row["relative"] is not None and row["downside"] is not None):
            etf_weight, revenue_weight = POLICY["composite_weights"]
            contributions = {fund: etf_weight * score / len(matched) for fund, score in matched.items()}
            contributions["REV"] = revenue_weight * revenue
            composite = sum(contributions.values())
        output[symbol] = {
            fund: dict(score=scores[index], entry=liquid and eligible[index], keep=keep[index],
                       factors=row, reason=FUNDS[fund][1])
            for index, fund in enumerate(tuple(FUNDS)[:4])
        }
        output[symbol]["SF05"] = dict(score=composite, entry=liquid and any(eligible),
                                      keep=any(keep), factors=contributions, reason=FUNDS["SF05"][1])
    return output


def allocation(fund, signals, market, current, policy=POLICY):
    """Allocate by conviction, liquidity, volatility, coverage and sector crowding."""
    strength = {}
    details = {}
    for symbol in sorted(set(signals) | set(current)):
        row = signals.get(symbol, {}).get(fund)
        quote = market.get(symbol) or {}
        prior = current.get(symbol, 0)
        score = row["score"] if row else None
        unknown = (row is None or (score is None and fund in {"SF04", "SF05"})
                   or not quote.get("action_verified")
                   or (bool(prior) and (quote.get("volatility") is None or not quote.get("turnover20"))))
        allowed = False if unknown else (
            row["keep"] and score is not None and score >= policy["exit"] if prior else
            row["entry"] and score is not None and score >= policy["entry"])
        risk = {}
        if allowed and positive(quote.get("turnover20")) and quote.get("volatility") is not None:
            risk = {"raw_strength": (max(0, score - 50) / 50)**2,
                    "volatility": 1 / (1 + 5 * quote["volatility"]),
                    "liquidity": min(1, sqrt(quote["turnover20"] / 100_000_000)),
                    "coverage": quote.get("coverage", 0)}
            strength[symbol] = prod(risk.values())
        details[symbol] = dict(row or {}, score=score, unknown=unknown, allowed=bool(allowed),
                               risk=risk, previous=prior)
    sector = Counter()
    for symbol, value in strength.items():
        sector[market[symbol]["industry"]] += value
    for symbol in strength:
        multiplier = 1 / (1 + sector[market[symbol]["industry"]])
        strength[symbol] *= multiplier
        details[symbol]["risk"]["concentration"] = multiplier
        details[symbol]["risk"]["adjusted_strength"] = strength[symbol]

    frozen = sum(row["previous"] for row in details.values() if row["unknown"])
    denominator = sum(strength.values()) + policy["cash_factor"]
    for symbol, row in details.items():
        target = (1 - min(1, frozen)) * strength.get(symbol, 0) / denominator
        if policy["stock_cap"] is not None:
            target = min(target, policy["stock_cap"])
        row["target"] = row["previous"] if row["unknown"] else min(target, row["previous"]) if (
            row["previous"] and row["score"] is not None and row["score"] < policy["entry"]) else target
    if policy["industry_cap"] is not None:
        totals = Counter()
        for symbol, row in details.items():
            if symbol in market:
                totals[market[symbol]["industry"]] += row["target"]
        for symbol, row in details.items():
            if symbol in market and not row["unknown"]:
                total = totals[market[symbol]["industry"]]
                if total > policy["industry_cap"]:
                    row["target"] *= policy["industry_cap"] / total
    return details


def money(value):
    return Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def trade_cost(gross, sell, policy=POLICY):
    costs = [money(gross * Decimal(str(policy[key]))) for key in ("fee", "tax", "slippage")]
    if not sell:
        costs[1] = money(0)
    return costs


def account_fund(fund, state, market, signals, day, *, rebalance, ready, policy=POLICY, sessions=()):
    """Return the next isolated ledger. Publication happens in a single DB transaction."""
    cash = money(state["cash"])
    realized = money(state.get("realized", 0))
    positions = {symbol: dict(row) for symbol, row in state["positions"].items()}
    receivables = list(state.get("receivables", []))
    entries = []
    for item in receivables[:]:
        if item.get("pay_day") and item["pay_day"] <= day:
            cash += money(item["amount"])
            realized += money(item["amount"])
            entries.append(dict(symbol=item["symbol"], kind="cash_paid", amount=item["amount"],
                                cash_kind=item.get("cash_kind","dividend")))
            receivables.remove(item)
    unknown_marks = []
    for symbol, row in positions.items():
        quote = market.get(symbol) or {}
        known_action = quote.get("action_verified")
        if quote.get("close") is None or not known_action or row.get("unreconciled"):
            row["unreconciled"] = day if not row.get("unreconciled") else row["unreconciled"]
            unknown_marks.append(symbol)
            continue
        ratio = quote.get("ratio", 1)
        quantity = Decimal(str(ratio)) * row["qty"]
        if quantity != int(quantity):
            row["unreconciled"] = day
            unknown_marks.append(symbol)
            continue
        dividend = quote.get("cash_per_share", 0)
        if dividend:
            amount = money(Decimal(str(dividend)) * row["qty"])
            receivables.append(dict(symbol=symbol, amount=float(amount), ex_day=day, pay_day=quote.get("pay_day"),
                                    cash_kind=quote.get("cash_kind","dividend")))
            row["income"] = float(money(row.get("income", 0)) + amount)
            entries.append(dict(symbol=symbol, kind="cash_entitlement", amount=float(amount)))
        if ratio != 1:
            entries.append(dict(symbol=symbol, kind="shares_adjusted", ratio=ratio, qty=int(quantity)))
            row["qty"] = int(quantity)
        row["close"] = quote["close"]

    def assets():
        return cash + sum((money(item["amount"]) for item in receivables), money(0)) + sum(
            (money(Decimal(str(row["close"])) * row["qty"]) for row in positions.values()), money(0))

    before_assets = assets()
    weights = {symbol: float(money(Decimal(str(row["close"])) * row["qty"]) / before_assets)
               for symbol, row in positions.items()}
    decisions = allocation(fund, signals if ready else {}, market, weights, policy)
    pending = []
    fills = []
    cash_floor = money(before_assets * Decimal(str(max(0, 1 - sum(
        item["target"] for item in decisions.values())))))
    for symbol, row in decisions.items():
        held = positions.get(symbol)
        quote = market.get(symbol) or {}
        old_qty = held["qty"] if held else 0
        row.update(quantity_before=old_qty, industry=quote.get("industry", (held or {}).get("industry", "未分類")),
                   turnover20=quote.get("turnover20"), volatility=quote.get("volatility"))
        if held and symbol not in unknown_marks:
            value = money(Decimal(str(held["close"])) * old_qty) + money(held.get("income", 0))
            if value < money(held["cost"]) * Decimal(str(1-policy["stop"])):
                row.update(target=0, unknown=False, reason="持股成本風控")
        if fund == "SF04" and held and len(sessions) > 20 and held.get("since", day) <= sessions[-21]:
            row.update(target=0, keep=False, unknown=False, reason="逆勢策略持有期到期")
        hard_exit = old_qty and not row["unknown"] and (not row.get("keep") or row["target"] == 0)
        if (row["unknown"] or unknown_marks or not ready) and row.get("reason") != "持股成本風控":
            row["status"] = "資料不足"
            continue
        if not (hard_exit or rebalance or (fund == "SF02" and row.get("entry"))):
            row["status"] = "非定期調倉日"
            continue
        if old_qty and not hard_exit and abs(row["target"] - row["previous"]) < policy["buffer"]:
            row["status"] = "未達調倉緩衝"
            continue
        if not quote.get("close"):
            row["status"] = "無有效收盤價"
            continue
        price = Decimal(str(quote["close"]))
        lot = policy["lot"]
        target = 0 if hard_exit else int(before_assets * Decimal(str(row["target"])) / price / lot) * lot
        diff = target - old_qty
        if diff:
            pending.append((diff > 0, -row["target"], symbol, abs(diff), price))
        else:
            row["status"] = "持股已符合目標"

    for buy, _, symbol, requested, price in sorted(pending):
        row, quote = decisions[symbol], market[symbol]
        position = positions.get(symbol)
        old_qty = position["qty"] if position else 0
        if not quote.get("tradable") or (quote.get("limit_up") if buy else quote.get("limit_down")):
            row["status"] = "停牌、漲跌停或成交條件未確認"
            continue
        lot = policy["lot"]
        volume_cap = int(quote.get("volume20", 0) * policy["participation"])
        quantity = min(requested, volume_cap // lot * lot)
        if not buy and requested == old_qty and old_qty <= volume_cap:
            quantity = old_qty
        if buy:
            buy_cash = max(money(0), cash - cash_floor)
            estimate = price * Decimal(str(1+policy["fee"]+policy["slippage"]))
            quantity = min(quantity, int(buy_cash / estimate / lot) * lot)
            while quantity and money(price * quantity) + sum(trade_cost(money(price * quantity), False, policy)) > buy_cash:
                quantity -= lot
        if not quantity:
            row["status"] = "現金、成交量上限或最小交易單位限制"
            continue
        gross = money(price * quantity)
        fee, tax, slip = trade_cost(gross, not buy, policy)
        costs = fee + tax + slip
        if buy:
            cash_change = -gross - costs
            cash += cash_change
            positions[symbol] = dict(qty=old_qty + quantity, close=float(price),
                                     cost=float(money((position or {}).get("cost", 0)) + gross + costs),
                                     income=(position or {}).get("income", 0), industry=row["industry"],
                                     since=(position or {}).get("since", day))
            action = "加碼" if old_qty else "新增"
        else:
            cash_change = gross - costs
            cash += cash_change
            cost = money(position["cost"])
            proceeds_cost = money(cost * quantity / old_qty)
            realized += gross - costs - proceeds_cost
            if old_qty == quantity:
                del positions[symbol]
            else:
                position.update(qty=old_qty-quantity, cost=float(cost-proceeds_cost),
                                income=float(money(position.get("income", 0))*(old_qty-quantity)/old_qty))
            action = "出清" if old_qty == quantity else "減碼"
        row["status"] = "已成交" if quantity == requested else "部分成交"
        fills.append(dict(symbol=symbol, action=action, qty=quantity, requested=requested,
                          price=float(price), gross=float(gross), cash_delta=float(cash_change),
                          fees=float(fee), tax=float(tax), slippage=float(slip), price_day=day,
                          source="official_close", execution_model=EXECUTION_MODEL))

    value = assets()
    nav = float(value / policy["units"])
    previous_nav = state.get("verified_nav", 10)
    peak = max(state.get("peak", 10), nav) if not unknown_marks else state.get("peak", 10)
    drawdown = nav / peak - 1 if not unknown_marks else None
    mdd = min(state.get("mdd", 0), drawdown) if drawdown is not None else state.get("mdd", 0)
    industry = Counter()
    for symbol, row in positions.items():
        row["value"] = float(money(Decimal(str(row["close"])) * row["qty"]))
        row["weight"] = row["value"] / float(value)
        row["unrealized"] = row["value"] - row["cost"]
        industry[row["industry"]] += row["weight"]
    for symbol, row in decisions.items():
        row["actual"] = positions.get(symbol, {}).get("weight", 0)
    prior_provisional = state.get("prior_provisional")
    state = dict(prior_provisional=bool(unknown_marks), cash=float(cash), realized=float(realized), receivables=receivables, peak=peak, mdd=mdd,
                 verified_nav=nav if not unknown_marks else previous_nav,
                 costs=state.get("costs", 0)+sum(item["fees"]+item["tax"]+item["slippage"] for item in fills))
    summary = dict(nav=nav, assets=float(value), daily=nav/previous_nav-1 if not unknown_marks
                   and not prior_provisional else None,
                   cumulative=nav/10-1 if not unknown_marks else None, cash_weight=float(cash/value),
                   positions=len(positions), industries=dict(industry), drawdown=drawdown, mdd=mdd,
                   turnover=sum(row["gross"] for row in fills)/float(before_assets),
                   unrealized=sum(row["unrealized"] for row in positions.values()),
                   outstanding_cash=sum(item["amount"] for item in receivables),
                   payment_unconfirmed=sum(item["amount"] for item in receivables if not item.get("pay_day")),
                   status="暫估淨值" if unknown_marks else "已入帳" if fills else "今日無交易",
                   reason="行情或公司行動待核對" if unknown_marks else
                          "ETF 訊號資料不足" if not ready else "依策略、緩衝與成交限制檢查",
                   unverified=unknown_marks, fills=len(fills))
    return state, summary, positions, decisions, fills, entries
