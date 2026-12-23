"""Signals from changes between dated issuer disclosures and official close archives."""

from collections import defaultdict
from datetime import date, timedelta
import json
from urllib.parse import urlencode

from active_etf_metrics import available_sum, comparable_change, nav_by_day
from active_etf_tracker import e, holding_changes, report_badge, signed, signed_lots


TREND_SPANS = (5, 10, 20, 60, 90, 120)
SIGNAL_PRESETS = (("week", "本週"), ("month", "本月"))


def signal_preset_start(target, period):
    day = date.fromisoformat(target)
    if period == "week":
        return (day - timedelta(days=day.weekday())).isoformat()
    if period == "month":
        return day.replace(day=1).isoformat()
    return None


def signal_calendar(target, previous, length):
    available = [target]
    for _ in range(length - 1):
        available.append(previous(available[-1]))
    return available


def signal_dates(target, previous, start=None, end=None):
    available = signal_calendar(target, previous, TREND_SPANS[-1])
    if start is None and end is None:
        return available[:6], 1, available
    end = end or start
    canonical = [date.fromisoformat(value).isoformat() for value in (start or "", end or "")]
    if canonical != [start, end] or not available[-1] <= start <= end <= target:
        raise ValueError("Invalid signal dates")
    selected = [day for day in available if start <= day <= end]
    return selected + ([previous(selected[-1])] if selected else []), len(selected), available


def collect_periods(products, histories, days, market=None, nav=None):
    units = nav_by_day(nav or {})
    periods = []
    for day, previous in zip(days, days[1:]):
        period = {}
        for fund in products:
            snapshots = histories.get(fund, {})
            current, prior = snapshots.get(day), snapshots.get(previous)
            if current and prior:
                changes = holding_changes({"rows": prior}, {"rows": current})
                if market is not None:
                    points = units.get(fund, {})
                    verified = []
                    for row in changes:
                        symbol = row["code"]
                        metrics = comparable_change(prior, current, symbol, market.get(previous, {}).get(symbol),
                                                   market.get(day, {}).get(symbol), points.get(previous, {}).get("units"),
                                                   points.get(day, {}).get("units"))
                        if metrics is not None:
                            verified.append({**metrics, **row})
                        else:
                            verified.append({**row, "excluded": True})
                    changes = verified
                period[fund] = changes
        periods.append((day, period))
    return periods


def aggregate(periods, quotes, funds):
    stocks = {}
    etfs = {}
    for day, period in periods:
        for fund in sorted(funds & period.keys()):
            for change in period[fund]:
                if change.get("excluded"):
                    continue
                symbol, delta = change["code"], change["delta"]
                price = quotes.get(day, {}).get(symbol, (None, None))[0]
                amount = change.get("rawAmount", delta * price if price else None)
                item = dict(change, fund=fund, day=day, amount=amount)
                stock = stocks.setdefault(symbol, {"name": change["name"], "items": [], "funds": defaultdict(int),
                                                   "in": 0, "out": 0, "shares": 0, "missing": 0})
                etf = etfs.setdefault(fund, {"net": 0, "priced": 0, "missing": 0, "largest": None})
                stock["items"].append(item)
                stock["funds"][fund] += delta
                stock["shares"] += delta
                if amount is None:
                    stock["missing"] += 1
                    etf["missing"] += 1
                else:
                    stock["in" if amount > 0 else "out"] += abs(amount)
                    etf["net"] += amount
                    etf["priced"] += 1
                    if etf["largest"] is None or abs(amount) > abs(etf["largest"]["amount"]):
                        etf["largest"] = item
    return stocks, etfs


def amount(value):
    if value is None:
        return "—"
    if not value:
        return "0 元"
    if abs(value) >= 100_000_000:
        return signed(value / 100_000_000, " 億")
    if abs(value) >= 10_000:
        return signed(value / 10_000, " 萬")
    return signed(value, " 元")


def net(stock):
    return stock["in"] - stock["out"]


def sides(stock):
    return (sum(delta > 0 for delta in stock["funds"].values()),
            sum(delta < 0 for delta in stock["funds"].values()))


def signal_buttons(choices, selected):
    return "".join(f'<button type="button" data-signal-choice="{key}" '
                   f'aria-pressed="{str(key == selected).lower()}">{e(label)}</button>' for key, label in choices)


def leading_contributors(items):
    by_direction = {1: defaultdict(float), -1: defaultdict(float)}
    for item in items:
        value = item["amount"]
        if value:
            by_direction[1 if value > 0 else -1][item["fund"]] += abs(value)
    leaders = {}
    for direction in (1, -1):
        totals = by_direction[direction]
        if not totals:
            continue
        fund, value = min(totals.items(), key=lambda pair: (-pair[1], pair[0]))
        leaders[direction, fund] = 100 * value / sum(totals.values())
    return leaders


def signal_history(items, coverage, products, *, by_fund=False):
    by_day = defaultdict(list)
    for item in items:
        by_day[item["day"]].append(item)
    sections = []
    buttons = []
    up_days = down_days = comparable_days = 0
    for index, (day, comparable) in enumerate(coverage.items()):
        active = index == 0
        changes = sorted(by_day[day], key=lambda item: (-abs(item["amount"] or 0), -abs(item["delta"]), item["fund"]))
        priced = [item["amount"] for item in changes if item["amount"] is not None]
        net_shares = sum(item["delta"] for item in changes)
        net_amount = sum(priced) if priced else None
        day_amount = amount(net_amount)
        direction = (net_amount or 0) if by_fund else net_shares
        tone = "up" if direction > 0 else "down" if direction < 0 else "flat"
        description = ("缺揭露" if not comparable else "無異動" if not changes else
                       "缺均價" if by_fund and not priced else "增持" if tone == "up" else "減持" if tone == "down" else "持平")
        comparable_days += bool(comparable)
        up_days += direction > 0
        down_days += direction < 0
        buttons.append(f'<button type="button" data-signal-choice="{e(day)}" aria-pressed="{str(active).lower()}" '
                       f'aria-label="{e(day)} {description}"><time datetime="{e(day)}">{e(day[5:].replace("-", "/"))}</time>'
                       f'<span class="signal-date-dot {tone}" aria-hidden="true"></span></button>')
        status = f'{comparable} 檔 ETF 可比' if comparable else "揭露待比對"
        if changes and len(priced) < len(changes):
            status += f' · {len(changes) - len(priced)} 筆缺價'
        leaders = {} if by_fund else leading_contributors(changes)
        entries = []
        for item in changes[:8] if by_fund else changes:
            fund = item["fund"]
            name, code = (item["name"], item["display_code"]) if by_fund else (products[fund]["name"], fund)
            change_direction = 1 if item["delta"] > 0 else -1
            lead = leaders.get((change_direction, fund))
            lead_note = ""
            if lead is not None:
                label = "當日增持最多" if change_direction > 0 else "當日減持最多"
                lead_note = f'<span class="signal-ledger-lead">{label} · 占同方向 {lead:.0f}%</span>'
            entries.append(
                '<li class="signal-ledger-entry"><div class="signal-ledger-main">'
                f'<span class="signal-ledger-name">{e(name)}</span>'
                f'<span class="signal-ledger-sub">{e(code)} {report_badge(item["status"])}</span>'
                f'{lead_note}</div><div class="signal-ledger-values">'
                f'<span class="signal-ledger-amount">{amount(item["amount"])}</span>'
                f'<span class="signal-ledger-sub">{signed_lots(item["delta"] / 1000, " 張")}</span>'
                f'<span class="signal-ledger-sub">權重差 {signed(item["weight_diff"])}</span></div></li>'
            )
        content = (('<ul class="signal-ledger" aria-label="當日異動">' + "".join(entries) + '</ul>') if entries else
                   '<p>可比 ETF 無持股異動</p>' if comparable else '<p>缺少可配對的前後期持股</p>')
        if by_fund and len(changes) > len(entries):
            content += f'<p>共 {len(changes)} 筆異動 · 列出估算金額最大的 {len(entries)} 筆</p>'
        sections.append(
            f'<section class="signal-history-day" data-signal-panel="{e(day)}"{"" if active else " hidden"}>'
            f'<div class="signal-ledger-heading"><div><time datetime="{e(day)}">{e(day.replace("-", "/"))}</time>'
            f'<span>{status}</span></div><div><span class="signal-ledger-total">{day_amount}</span>'
            f'<span>淨額估算</span></div></div>{content}</section>'
        )
    direction_summary = (f'<p class="signal-direction-summary"><span class="up">增持 {up_days} 日</span>'
                         f' · <span class="down">減持 {down_days} 日</span> · {comparable_days}/{len(coverage)} 日可比</p>'
                         if not by_fund else "")
    return ('<div class="signal-history signal-ledger-view" data-signal-switch><div class="signal-ledger-overview"><span>'
            + ("成分股異動" if by_fund else "ETF 持股異動") + '</span>' + direction_summary + '</div>'
            + '<div class="signal-history-picker signal-date-strip" role="group" aria-label="逐日異動">' + "".join(buttons) + '</div>'
            + "".join(sections) + '</div>')


def flow_concentration(stocks, inflow, outflow):
    rows = []
    for key, label, total, tone in (("in", "增持", inflow, "up"), ("out", "減持", outflow, "down")):
        largest = sorted((row for row in stocks.values() if row[key] > 0),
                         key=lambda row: (-row[key], row["name"]))[:3]
        if not largest:
            continue
        share = 100 * sum(row[key] for row in largest) / total
        names = "、".join(row["name"] for row in largest)
        rows.append(f'<div class="signal-concentration-row"><div><strong>{label}金額前 {len(largest)} 檔</strong>'
                    f'<b class="{tone}">{share:.0f}%</b></div><div class="signal-concentration-track {tone}" aria-hidden="true">'
                    f'<i style="width:{share:.2f}%"></i></div><small>{e(names)}</small></div>')
    return ('<details class="signal-card signal-secondary signal-concentration"><summary>資金集中度</summary>'
            '<p class="signal-note">各方向前三大個股占同方向估算總額的比例。</p>' + "".join(rows) +
            '</details>') if rows else ""


def trend_series(periods, quotes, funds):
    trend = []
    for day, period in periods:
        compared = funds & period.keys()
        records = [row for code in compared for row in period[code]]
        values = []
        for row in records:
            if not row.get("excluded"):
                price = quotes.get(day, {}).get(row["code"], (None, None))[0]
                values.append(row.get("rawAmount", row["delta"] * price if price else None))
        observed = available_sum(values) if records else (0 if compared else None)
        trend.append(dict(day=day, value=observed, compared=len(compared)))
    return trend


def render_signals(products, histories, days, quotes, *, filters, target, available, count, market=None, nav=None):
    from etf_issuer_holdings import issuer_for
    from industry_map import base_catalogue

    periods = collect_periods(products, histories, days, market, nav)
    preset = filters.get("period")
    preset_start = signal_preset_start(target, preset)
    custom = bool(filters.get("start") or preset_start)
    window = periods[:count]
    recent = (window if custom else periods)[:5]
    eligible = set.intersection(*(set(period) for _, period in window)) if window else set()
    latest_day = window[0][0] if window else None
    fund = filters.get("fund", "")
    issuer = filters.get("issuer", "")
    issuers = {code: issuer_for(item["name"]) or "" for code, item in products.items()}
    allowed = {code for code in products if (not fund or code == fund) and (not issuer or issuers[code] == issuer)}
    selected = eligible & allowed
    stocks, etfs = aggregate(window, quotes, selected)
    history_funds = selected if custom else allowed
    historical, _ = aggregate(recent, quotes, history_funds)
    coverage = {day: len(history_funds & period.keys()) for day, period in recent}
    fund_history = defaultdict(list)
    for stock in historical.values():
        for item in stock["items"]:
            fund_history[item["fund"]].append(item)
    latest = sum(latest_day in histories.get(code, {}) for code in products)
    inflow = sum(stock["in"] for stock in stocks.values())
    outflow = sum(stock["out"] for stock in stocks.values())
    missing = sum(stock["missing"] for stock in stocks.values())
    valued = any(etf["priced"] for etf in etfs.values())
    price_days = sum(any(price is not None for price, _ in quotes.get(day, {}).values()) for day, _ in window)
    up = sorted((s for s in stocks if net(stocks[s]) > 0), key=lambda s: (-net(stocks[s]), s))
    down = sorted((s for s in stocks if net(stocks[s]) < 0), key=lambda s: (net(stocks[s]), s))
    mode = filters.get("sort", "net-in")
    query = filters.get("q", "").strip()[:60]
    requested = " ".join(query.casefold().split())
    start = preset_start or filters.get("start") or target
    end = target if preset_start else filters.get("end") or start
    basis = start if start == end else f'{start} ～ {end}'

    def link(**changes):
        params = {key: filters.get(key) for key in ("start", "end", "period", "sort", "q", "fund", "issuer", "all")}
        params.update(changes)
        return "/web/active-etf?" + urlencode({"view": "flows", **{k: v for k, v in params.items() if v}})

    def stock_history(symbol):
        return signal_history(historical.get(symbol, {}).get("items", []), coverage, products)

    def dots_for(buy, sell):
        dots = '<i class="positive"></i>' * min(buy, 6) + '<i class="negative"></i>' * min(sell, 6)
        return f'<span class="signal-dots" aria-hidden="true">{dots}</span>'

    def direction(buy, sell):
        return f'{dots_for(buy, sell)}<small>{buy} 檔增持 · {sell} 檔減持</small>'

    def feature(symbol, label):
        if not symbol:
            return f'<div class="signal-card signal-feature"><small>{label}</small><p>暫無可估算資料</p></div>'
        stock = stocks[symbol]
        pct = quotes.get(latest_day, {}).get(symbol, (None, None))[1]
        buy, sell = sides(stock)
        return ('<details class="signal-feature"><summary><div class="signal-feature-row">'
                f'<span class="signal-feature-label">{label}</span>'
                f'<div class="signal-feature-name"><strong>{e(stock["name"])}</strong><small>{e(symbol)} · {signed(pct)}</small></div>'
                f'<div class="signal-feature-value"><b>{amount(net(stock))}</b><small>{buy} 增持 · {sell} 減持</small></div>'
                '<span class="signal-feature-arrow" aria-hidden="true">⌄</span></div></summary>'
                f'{stock_history(symbol)}</details>')

    positive, negative, split = [], [], []
    for symbol, stock in stocks.items():
        buy, sell = sides(stock)
        if buy and sell:
            split.append(symbol)
        elif buy >= 2:
            positive.append(symbol)
        elif sell >= 2:
            negative.append(symbol)
    consensus_choices = (("bull", f"多方 {len(positive)}", positive), ("bear", f"空方 {len(negative)}", negative),
                         ("split", f"分歧 {len(split)}", split))
    consensus_tabs = signal_buttons([(key, label) for key, label, _ in consensus_choices], "bull")
    consensus_panels = []
    for key, _, symbols in consensus_choices:
        ranked_symbols = sorted(symbols, key=lambda s: (-sum(sides(stocks[s])), -abs(net(stocks[s])), s))
        entries = "".join(
            f'<details class="signal-inline"><summary class="signal-simple-row"><strong>{e(stocks[s]["name"])}'
            f' <small>{e(s)}</small></strong><span>{direction(*sides(stocks[s]))}</span></summary>'
            f'{stock_history(s)}</details>' for s in ranked_symbols
        )
        entries = entries or '<p class="signal-note">這一類目前沒有個股。</p>'
        consensus_panels.append(f'<div data-signal-panel="{key}"{"" if key == "bull" else " hidden"}>{entries}</div>')
    fund_rank = sorted((code for code, row in etfs.items() if row["net"]),
                       key=lambda code: (-abs(etfs[code]["net"]), code))
    fund_rank = ([code for code in fund_rank if etfs[code]["net"] > 0][:3]
                 + [code for code in fund_rank if etfs[code]["net"] < 0][:3])
    largest = max((abs(etfs[code]["net"]) for code in fund_rank), default=1)
    fund_rows = []
    for code in fund_rank:
        row = etfs[code]
        top = row["largest"]
        tone = "positive" if row["net"] > 0 else "negative"
        fund_rows.append(
            '<details class="signal-inline"><summary class="signal-fund-row">'
            f'<strong>{e(products[code]["name"])} <small>{code}</small></strong><b>{amount(row["net"])}</b>'
            f'<span class="signal-fund-track {tone}"><i style="--bar-size:{50 * abs(row["net"]) / largest:.2f}%"></i></span>'
            f'<small>最大一筆 {e(top["name"])} {amount(top["amount"])}</small></summary>'
            + signal_history(fund_history[code], {day: int(code in period) for day, period in recent}, products, by_fund=True)
            + '</details>'
        )

    running = defaultdict(int)
    alive = None
    streak_funds = allowed
    streak_window = []
    for session in (window if custom else recent):
        candidate = streak_funds & session[1].keys()
        if not candidate:
            break
        streak_funds = candidate
        streak_window.append(session)
    if len(streak_window) < 2:
        streak_funds, streak_window = set(), []
    for streak_day, period in streak_window:
        session, _ = aggregate([(streak_day, period)], {}, streak_funds)
        increasing = {symbol for symbol, stock in session.items() if stock["shares"] > 0}
        alive = increasing if alive is None else alive & increasing
        for symbol in alive:
            running[symbol] += 1
    streaks = sorted((s for s, count in running.items() if count >= 2 and s in stocks),
                     key=lambda s: (-running[s], s))
    streak_rows = "".join(
        f'<details class="signal-inline"><summary class="signal-simple-row"><strong>{e(stocks[s]["name"])}'
        f' <small>{e(s)}</small></strong><span class="signal-streak">{dots_for(running[s], 0)}'
        f'連 {running[s]} 日</span></summary>{stock_history(s)}</details>' for s in streaks[:5]
    )

    choices = {"net-in": ("淨買超", up), "net-out": ("淨賣超", down),
               "gross-in": ("總流入", sorted((s for s in stocks if stocks[s]["in"]),
                                              key=lambda s: (-stocks[s]["in"], s))),
               "gross-out": ("總流出", sorted((s for s in stocks if stocks[s]["out"]),
                                                key=lambda s: (-stocks[s]["out"], s))),
               "new": ("新建倉", sorted(s for s in stocks if any(item["status"] == "新增" for item in stocks[s]["items"]))),
               "consensus": ("一致增持", positive), "split": ("方向分歧", split),
               "all": ("全部異動", sorted(stocks, key=lambda s: (-abs(net(stocks[s])), s)))}
    if mode not in choices:
        mode = "net-in"
    def ranking_panel(rank_mode):
        tab_label, ranked = choices[rank_mode]
        if requested:
            ranked = [s for s in ranked if requested in f'{s} {stocks[s]["name"]}'.casefold()]
        displayed = ranked if filters.get("all") == "1" or requested else ranked[:5]
        rank_rows = []
        for i, symbol in enumerate(displayed, 1):
            stock = stocks[symbol]
            has_price = len(stock["items"]) > stock["missing"]
            ranking_value = stock["in"] if rank_mode == "gross-in" else -stock["out"] if rank_mode == "gross-out" else net(stock)
            estimate = amount(ranking_value) if has_price else "缺價"
            gross_in = amount(stock["in"]) if has_price else "—"
            gross_out = amount(-stock["out"]) if has_price else "—"
            missing_note = f' · {stock["missing"]} 筆缺價' if stock["missing"] else ""
            pct = quotes.get(latest_day, {}).get(symbol, (None, None))[1]
            rank_rows.append(
                f'<details class="signal-inline"><summary class="signal-rank-row"><span>{i}</span><strong>{e(stock["name"])}'
                f'<small>{e(symbol)} · {sides(stock)[0]} 增持／{sides(stock)[1]} 減持</small></strong>'
                f'<span><b>{estimate}</b><small>{signed_lots(stock["shares"] / 1000, " 張")} · {signed(pct)}</small></span></summary>'
                f'<p class="etf-caption">排行期間 · 流入 {gross_in} · 流出 {gross_out}{missing_note}</p>'
                f'{stock_history(symbol)}</details>'
            )
        show_all = ""
        if len(displayed) < len(ranked):
            href = e(link(sort=rank_mode, all="1"))
            show_all = f'<a class="signal-all" data-app-nav="1" href="{href}#etf-signal-ranking">查看全部 {len(ranked)} 檔{e(tab_label)} ›</a>'
        rows = "".join(rank_rows) or '<p class="signal-note">沒有符合這個條件的個股。</p>'
        hidden = "" if rank_mode == mode else " hidden"
        return f'<div data-signal-panel="{rank_mode}"{hidden}>{rows}{show_all}</div>'

    def options(values, current):
        return "".join(f'<option value="{e(value)}"{" selected" if value == current else ""}>{e(label)}</option>'
                       for value, label in values)

    fund_options = options([("", "全部 ETF")] + sorted((c, f'{c} {p["name"]}') for c, p in products.items()), fund)
    issuer_options = options([("", "全部投信")] + [(s, s) for s in sorted(set(issuers.values()) - {""})], issuer)
    sort_options = options([(key, choice[0]) for key, choice in choices.items()], mode)
    rank_choices = [("net-in", f"買超 {len(up)}"), ("net-out", f"賣超 {len(down)}")]
    if mode not in {"net-in", "net-out"}:
        rank_choices.append((mode, choices[mode][0]))
    rank_tabs = signal_buttons(rank_choices, mode)
    rankings = "".join(ranking_panel(key) for key, _ in rank_choices)
    splitbar = ""
    if inflow + outflow:
        buy_width = round(100 * inflow / (inflow + outflow), 2)
        splitbar = f'<div class="signal-splitbar" aria-hidden="true" style="--buy-width:{buy_width}%"></div>'
    empty = '<p class="signal-note">本期無符合條件的異動。</p>'
    streak_label = (f'固定比較 {len(streak_funds)} 檔 ETF · 最多觀察 {len(streak_window)} 日 · {len(streaks)} 檔連續 2 日以上'
                    if streak_funds else "目前沒有同一檔 ETF 能連續比較兩個交易日。")
    trend = trend_series(periods[:TREND_SPANS[-1]], quotes, allowed)
    catalog = base_catalogue()
    groups = defaultdict(list)
    for symbol, item in stocks.items():
        industry = catalog.stocks.get(symbol, (None, None, "未分類"))[2]
        for kind, label in [("industry", industry)] + [("concept", tag[1]) for tag in catalog.stock_tags.get(symbol, ()) if tag[2] == "production_verified" and catalog.rank_eligible.get((symbol, tag[0]), True)]:
            groups[kind, label].append((symbol, item))
    industry_rows = []
    for (kind, label), entries in groups.items():
        items = [row for _, s in entries for row in s["items"]]
        industry_rows.append(dict(kind=kind, label=label, raw=available_sum([row["amount"] for row in items]),
                                  adjusted=available_sum([row.get("adjustedAmount") for row in items]),
                                  stocks=[dict(code=code, name=item["name"], raw=available_sum([row["amount"] for row in item["items"]]),
                                               adjusted=available_sum([row.get("adjustedAmount") for row in item["items"]])) for code, item in entries],
                                  count=len({row["fund"] for row in items})))
    spans = ''.join(f'<option value="{span}">{span} 日</option>' for span in TREND_SPANS)
    chart = (f'<section class="etf2-card" data-etf-signal-trend="{e(json.dumps(trend, separators=(",", ":")))}"><h3>籌碼流向趨勢</h3>'
             '<div class="etf-chart-controls"><label>交易日 '
             f'<select data-etf-signal-span>{spans}</select></label></div>'
             '<div class="etfc-legend"><span><i class="etfc-fill-up"></i><i class="etfc-fill-down"></i>每日估算 · 左軸（億）</span>'
             '<span><i class="etfc-fill-0"></i>累計估算 · 右軸（億）</span></div>'
             '<canvas data-etf-net-trend aria-label="每日淨異動與累計估算"></canvas><p data-etf-net-coverage class="etf-caption" aria-live="polite"></p></section>') if trend else ""
    industry_chart = (f'<section class="etf2-card" data-etf-industry="{e(json.dumps(industry_rows, ensure_ascii=False))}"><h3>產業資金流向</h3>'
                      '<div class="etf-chart-controls"><label>分類 <select data-etf-industry-kind><option value="industry">產業</option><option value="concept">已查核概念</option></select></label>'
                      '<label>口徑 <select data-etf-industry-basis><option value="raw">原始異動</option><option value="adjusted">規模調整後</option></select></label></div>'
                      '<div data-etf-industry-bars></div><div data-etf-industry-detail aria-live="polite"></div>'
                      '<p class="etf-caption">金額皆為估算。概念可重疊，不加總為市場流向。</p></section>')
    def hidden_filters(keys):
        return "".join(f'<input type="hidden" name="{key}" value="{e(filters[key])}">'
                       for key in keys if filters.get(key))

    date_options = []
    for value in available:
        session = date.fromisoformat(value)
        label = f'{session.month}月{session.day}日 週{"一二三四五六日"[session.weekday()]}'
        date_options.append((value, label))

    def date_select(name, label, selection):
        placeholder = '' if selection in available else ' selected'
        options = [f'<option value="" disabled{placeholder}>選擇日期</option>']
        for value, caption in date_options:
            selected_date = ' selected' if value == selection else ''
            options.append(f'<option value="{value}"{selected_date}>{caption}</option>')
        return f'<label>{label}<select name="{name}" required>{"".join(options)}</select></label>'

    preset_links = "".join(
        f'<a data-app-nav="1" aria-current="{str(preset == key if key else not custom).lower()}" '
        f'href="{e(link(start=None, end=None, period=key, all=None))}">{label}</a>'
        for key, label in ((None, "今日"), *SIGNAL_PRESETS)
    )
    period_controls = (
        f'<div class="signal-period-controls">{preset_links}'
        f'<button type="button" data-etf-signal-range data-active="{str(custom and not preset_start).lower()}" '
        'aria-expanded="false" aria-controls="etf-signal-date-range">自訂日期</button></div>'
        '<form id="etf-signal-date-range" class="signal-date-form" method="get" action="/web/active-etf" hidden>'
        '<input type="hidden" name="view" value="flows">'
        + hidden_filters(("sort", "q", "fund", "issuer", "t"))
        + date_select("start", "起日", (window[-1][0] if window else start) if preset_start else filters.get("start"))
        + date_select("end", "迄日", end)
        + '<button type="submit">查看區間</button></form>'
    )
    basis_note = f'{basis} · {count} 個交易日' if custom else f'{basis} · 盤後持股異動'
    coverage_note = (f'{latest}／{len(products)} 檔已揭露 {latest_day} 持股 · {len(selected)} 檔可比較'
                     f' · 均價涵蓋 {price_days}／{len(window)} 日'
                     + (f' · {missing} 筆缺價' if missing else "") if window else "此區間沒有交易日。")
    ranking_filters = hidden_filters(("start", "end", "period", "t"))
    return (
        '<section class="active-etf etf-signals etf2">'
        f'<header class="signal-heading"><div><h2>今日訊號</h2><p>{basis_note}</p></div>'
        f'{period_controls}</header>'
        '<nav class="signal-jump" aria-label="快速跳轉">'
        '<a href="#etf-signal-consensus">多空共識</a><a href="#etf-signal-funds">ETF 增減持</a>'
        '<a href="#etf-signal-streak">連續增持</a><a href="#etf-signal-ranking">個股排行</a></nav>'
        '<section class="signal-card signal-overview"><h3>主動 ETF 個股淨流向 <small>估算</small></h3>'
        f'<div class="signal-hero">{amount(inflow - outflow) if valued else "—"}</div>'
        f'<p class="signal-note">{coverage_note}</p>'
        f'{splitbar}'
        '<div class="signal-metrics">'
        f'<div><small>合計增持</small><b>{amount(inflow) if valued else "—"}</b><small>{sum(s["in"] > 0 for s in stocks.values())} 檔個股有估值</small></div>'
        f'<div><small>合計減持</small><b>{amount(-outflow) if valued else "—"}</b><small>{sum(s["out"] > 0 for s in stocks.values())} 檔個股有估值</small></div>'
        f'<div><small>有異動 ETF</small><b>{len(etfs)} 檔</b><small>追蹤 {len(products)} 檔</small></div></div></section>'
        f'{chart}{industry_chart}'
        f'<section class="signal-card signal-feature-list" aria-label="流入與流出重點">{feature(up[0] if up else None, "淨流入最多")}'
        f'{feature(down[0] if down else None, "淨流出最多")}</section>'
        f'{flow_concentration(stocks, inflow, outflow)}'
        '<section id="etf-signal-consensus" class="signal-card" data-signal-switch><h3>多空共識</h3>'
        f'<div class="signal-segments signal-choice-group" role="group" aria-label="共識方向">{consensus_tabs}</div>'
        f'<p class="signal-note">至少兩檔 ETF 參與 · 依參與家數排序</p>{"".join(consensus_panels)}</section>'
        '<details id="etf-signal-funds" class="signal-card signal-secondary"><summary>ETF 增減持</summary>'
        f'<p class="signal-note">各 ETF 揭露成分股淨變動估算</p>'
        '<div class="signal-fund-legend"><span class="down">淨減持</span><span class="up">淨增持</span></div>'
        f'{"".join(fund_rows) or empty}</details>'
        '<details id="etf-signal-streak" class="signal-card signal-secondary"><summary>連續增持</summary>'
        f'<p class="signal-note">{streak_label}</p>'
        f'{streak_rows or empty}</details>'
        '<section id="etf-signal-ranking" class="signal-card" data-signal-switch><h3>個股排行</h3>'
        f'<div class="signal-segments signal-choice-group" role="group" aria-label="個股排行">{rank_tabs}</div>'
        '<details class="signal-filters"' + (' open' if query or fund or issuer else '') + '><summary>搜尋與篩選</summary>'
        '<form class="etf-flow-filters" action="/web/active-etf" method="get"><input type="hidden" name="view" value="flows">'
        f'{ranking_filters}'
        f'<label>個股<input name="q" value="{e(query)}" placeholder="代號或名稱"></label>'
        f'<label>ETF<select name="fund">{fund_options}</select></label>'
        f'<label>投信<select name="issuer">{issuer_options}</select></label>'
        f'<label>排行<select name="sort">{sort_options}</select></label>'
        f'<button type="submit">套用</button><a data-app-nav="1" href="{e(link(q=None, fund=None, issuer=None, sort=None, all=None))}#etf-signal-ranking">清除</a>'
        '</form></details>'
        f'{rankings}'
        + '</section><details class="etf-flow-method"><summary>資料與估算口徑</summary>'
        '<p>金額為已揭露股數差 × 同日成交均價。多日區間以各交易日估算加總，'
        '只計入全區間每個交易日都有前後期持股可比較的 ETF。'
        '共識按各檔 ETF 期間股數淨增減計算。持股變動可能包含申贖或公司行動。</p></details></section>'
    )
