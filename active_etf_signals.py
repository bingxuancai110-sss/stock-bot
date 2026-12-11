"""Signals from changes between dated issuer disclosures and official close archives."""

from collections import defaultdict
from urllib.parse import urlencode

from active_etf_tracker import e, holding_changes, report_badge, signed, table, url


def collect_periods(products, histories, days):
    periods = []
    for day, previous in zip(days, days[1:]):
        period = {}
        for fund in products:
            snapshots = histories.get(fund, {})
            current, prior = snapshots.get(day), snapshots.get(previous)
            if current and prior:
                period[fund] = holding_changes({"rows": prior}, {"rows": current})
        periods.append((day, period))
    return periods


def aggregate(periods, quotes, funds):
    stocks = {}
    etfs = {}
    for day, period in periods:
        for fund in sorted(funds & period.keys()):
            for change in period[fund]:
                symbol, delta = change["code"], change["delta"]
                price = quotes.get(day, {}).get(symbol, (None, None))[0]
                amount = delta * price if price else None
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


def render_signals(products, histories, days, quotes, *, filters):
    from etf_issuer_holdings import issuer_for

    periods = collect_periods(products, histories, days)
    recent = periods[:5]
    cohort = set.intersection(*(set(period) for _, period in recent)) if len(recent) == 5 else set()
    five = filters.get("period") == "5"
    window = recent if five else periods[:1]
    eligible = cohort if five else set(window[0][1])
    fund = filters.get("fund", "")
    issuer = filters.get("issuer", "")
    issuers = {code: issuer_for(item["name"]) or "" for code, item in products.items()}
    selected = {code for code in eligible if (not fund or code == fund) and (not issuer or issuers[code] == issuer)}
    stocks, etfs = aggregate(window, quotes, selected)
    latest = sum(days[0] in histories.get(code, {}) for code in products)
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

    def link(**changes):
        params = {key: filters.get(key) for key in ("period", "sort", "q", "fund", "issuer", "all")}
        params.update(changes)
        return "/web/active-etf?" + urlencode({"view": "flows", **{k: v for k, v in params.items() if v}})

    def stock_link(symbol):
        return link(q=symbol, sort="all", all=None) + "#etf-signal-ranking"

    def dots_for(buy, sell):
        dots = '<i class="positive"></i>' * min(buy, 6) + '<i class="negative"></i>' * min(sell, 6)
        return f'<span class="signal-dots" aria-hidden="true">{dots}</span>'

    def direction(buy, sell):
        return f'{dots_for(buy, sell)}<small>{buy} 檔增持 · {sell} 檔減持</small>'

    def feature(symbol, label):
        if not symbol:
            return f'<div class="signal-card signal-feature"><small>{label}</small><p>暫無可估算資料</p></div>'
        stock = stocks[symbol]
        pct = quotes.get(days[0], {}).get(symbol, (None, None))[1]
        return (f'<a class="signal-card signal-feature" data-app-nav="1" href="{e(stock_link(symbol))}">'
                f'<small>{label}</small><strong>{e(stock["name"])}</strong><small>{e(symbol)} · {signed(pct)}</small>'
                f'<b>{amount(net(stock))}</b>{direction(*sides(stock))}</a>')

    positive, negative, split = [], [], []
    for symbol, stock in stocks.items():
        buy, sell = sides(stock)
        if buy and sell:
            split.append(symbol)
        elif buy >= 2:
            positive.append(symbol)
        elif sell >= 2:
            negative.append(symbol)
    consensus = sorted(positive + negative + split, key=lambda s: (-sum(sides(stocks[s])), -abs(net(stocks[s])), s))
    agreement = "".join(
        f'<a class="signal-simple-row" data-app-nav="1" href="{e(stock_link(s))}"><strong>{e(stocks[s]["name"])}'
        f' <small>{e(s)}</small></strong><span>{direction(*sides(stocks[s]))}</span></a>' for s in consensus[:3]
    )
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
            f'<a class="signal-fund-row" data-app-nav="1" href="{e(link(fund=code, sort="all", all="1"))}#etf-signal-ranking">'
            f'<strong>{e(products[code]["name"])} <small>{code}</small></strong><b>{amount(row["net"])}</b>'
            f'<span class="signal-fund-track {tone}"><i style="--bar-size:{50 * abs(row["net"]) / largest:.2f}%"></i></span>'
            f'<small>最大一筆 {e(top["name"])} {amount(top["amount"])}</small></a>'
        )

    running = defaultdict(int)
    alive = None
    streak_funds = set()
    streak_window = []
    allowed = {code for code in products if (not fund or code == fund) and (not issuer or issuers[code] == issuer)}
    for length in range(len(recent), 1, -1):
        candidate = set.intersection(*(set(period) for _, period in recent[:length])) & allowed
        if candidate:
            streak_funds, streak_window = candidate, recent[:length]
            break
    for basis, period in streak_window:
        session, _ = aggregate([(basis, period)], {}, streak_funds)
        increasing = {symbol for symbol, stock in session.items() if stock["shares"] > 0}
        alive = increasing if alive is None else alive & increasing
        for symbol in alive:
            running[symbol] += 1
    streaks = sorted((s for s, count in running.items() if count >= 2 and s in stocks),
                     key=lambda s: (-running[s], s))
    streak_rows = "".join(
        f'<a class="signal-simple-row" data-app-nav="1" href="{e(stock_link(s))}"><strong>{e(stocks[s]["name"])}'
        f' <small>{e(s)}</small></strong><span class="signal-streak">{dots_for(running[s], 0)}'
        f'連 {running[s]} 日</span></a>' for s in streaks[:5]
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
    tab_label, ranked = choices[mode]
    if requested:
        ranked = [s for s in ranked if requested in f'{s} {stocks[s]["name"]}'.casefold()]
    displayed = ranked if filters.get("all") == "1" or requested else ranked[:5]
    rank_rows = []
    for i, symbol in enumerate(displayed, 1):
        stock = stocks[symbol]
        details = []
        for item in sorted(stock["items"], key=lambda row: (row["day"], abs(row["delta"])), reverse=True):
            code = item["fund"]
            href = url(code, tab="holdings", holding=symbol)
            details.append(f'<tr><th scope="row"><a data-app-nav="1" href="{e(href)}">{e(products[code]["name"])}</a>'
                           f'<small>{e(item["day"])} · {code}</small></th><td>{report_badge(item["status"])}</td>'
                           f'<td>{signed(item["delta"] / 1000, "")}</td><td>{amount(item["amount"])}</td>'
                           f'<td>{signed(item["weight_diff"], " pp")}</td></tr>')
        has_price = len(stock["items"]) > stock["missing"]
        ranking_value = stock["in"] if mode == "gross-in" else -stock["out"] if mode == "gross-out" else net(stock)
        estimate = amount(ranking_value) if has_price else "缺價"
        gross_in = amount(stock["in"]) if has_price else "—"
        gross_out = amount(-stock["out"]) if has_price else "—"
        missing_note = f' · {stock["missing"]} 筆缺價' if stock["missing"] else ""
        pct = quotes.get(days[0], {}).get(symbol, (None, None))[1]
        rank_rows.append(
            f'<details><summary class="signal-rank-row"><span>{i}</span><strong>{e(stock["name"])}<small>{e(symbol)}</small></strong>'
            f'<span><b>{estimate}</b><small>{signed(stock["shares"] / 1000, " 張")} · {signed(pct)}</small></span></summary>'
            f'<p class="etf-caption">{direction(*sides(stock))} · 流入 {gross_in} · 流出 {gross_out}{missing_note}</p>'
            f'{table(("ETF／揭露日期", "異動", "增減張數", "估算", "權重變化"), details)}</details>'
        )

    def options(values, current):
        return "".join(f'<option value="{e(value)}"{" selected" if value == current else ""}>{e(label)}</option>'
                       for value, label in values)

    fund_options = options([("", "全部 ETF")] + sorted((c, f'{c} {p["name"]}') for c, p in products.items()), fund)
    issuer_options = options([("", "全部投信")] + [(s, s) for s in sorted(set(issuers.values()) - {""})], issuer)
    sort_options = options([(key, choice[0]) for key, choice in choices.items()], mode)
    rank_tabs = "".join(
        f'<a data-app-nav="1" aria-current="{str(mode == key).lower()}" '
        f'href="{e(link(sort=key, all=None))}#etf-signal-ranking">{label} {len(rows)}</a>'
        for key, label, rows in (("net-in", "淨買超", up), ("net-out", "淨賣超", down))
    )
    basis = f'{days[5]} ～ {days[0]}' if five else days[0]
    splitbar = ""
    if inflow + outflow:
        buy_width = round(100 * inflow / (inflow + outflow), 2)
        splitbar = f'<div class="signal-splitbar" aria-hidden="true" style="--buy-width:{buy_width}%"></div>'
    empty = '<p class="signal-note">本期無符合條件的異動。</p>'
    streak_label = (f'固定比較 {len(streak_funds)} 檔 ETF · 最多觀察 {len(streak_window)} 日 · {len(streaks)} 檔連續 2 日以上'
                    if streak_funds else "目前沒有同一檔 ETF 能連續比較兩個交易日。")
    return (
        '<section class="active-etf etf-signals">'
        f'<header class="signal-heading"><div><h2>今日訊號</h2><p>{basis} · 盤後持股異動</p></div>'
        '<nav class="signal-segments" aria-label="期間">'
        f'<a data-app-nav="1" aria-current="{str(not five).lower()}" href="{e(link(period=None, all=None))}">今日</a>'
        f'<a data-app-nav="1" aria-current="{str(five).lower()}" href="{e(link(period="5", all=None))}">近 5 日</a></nav></header>'
        '<nav class="signal-jump" aria-label="快速跳轉">'
        '<a href="#etf-signal-consensus">多空共識</a><a href="#etf-signal-funds">ETF 誰買誰賣</a>'
        '<a href="#etf-signal-streak">連續增持</a><a href="#etf-signal-ranking">個股排行</a></nav>'
        '<section class="signal-card signal-overview"><h3>主動 ETF 個股淨流向 <small>估算</small></h3>'
        f'<div class="signal-hero">{amount(inflow - outflow) if valued else "—"}</div>'
        f'<p class="signal-note">{latest}／{len(products)} 檔已揭露 {days[0]} 持股 · {len(selected)} 檔可比較'
        f'{"完整 5 日" if five else ""} · 均價涵蓋 {price_days}／{len(window)} 日'
        f'{f" · {missing} 筆缺價" if missing else ""}</p>'
        f'{splitbar}'
        '<div class="signal-metrics">'
        f'<div><small>合計增持</small><b>{amount(inflow) if valued else "—"}</b><small>{sum(s["in"] > 0 for s in stocks.values())} 檔個股有估值</small></div>'
        f'<div><small>合計減持</small><b>{amount(-outflow) if valued else "—"}</b><small>{sum(s["out"] > 0 for s in stocks.values())} 檔個股有估值</small></div>'
        f'<div><small>有異動 ETF</small><b>{len(etfs)} 檔</b><small>追蹤 {len(products)} 檔</small></div></div></section>'
        f'<div class="signal-feature-grid">{feature(up[0] if up else None, "淨流入最多")}'
        f'{feature(down[0] if down else None, "淨流出最多")}</div>'
        '<section id="etf-signal-consensus" class="signal-card"><h3>多空共識</h3>'
        '<div class="signal-metrics signal-consensus">'
        f'<div><small>一致增持</small><b class="up">{len(positive)} 檔</b></div>'
        f'<div><small>一致減持</small><b class="down">{len(negative)} 檔</b></div>'
        f'<div><small>方向分歧</small><b>{len(split)} 檔</b></div></div>'
        f'<p class="signal-note">參與 ETF 最多的個股 · 至少兩檔參與</p>{agreement or empty}</section>'
        '<section id="etf-signal-funds" class="signal-card"><h3>ETF 誰買誰賣</h3>'
        f'<p class="signal-note">各 ETF 揭露成分股淨變動估算</p>'
        '<div class="signal-fund-legend"><span class="down">淨減持</span><span class="up">淨增持</span></div>'
        f'{"".join(fund_rows) or empty}</section>'
        '<section id="etf-signal-streak" class="signal-card"><h3>連續增持</h3>'
        f'<p class="signal-note">{streak_label}</p>'
        f'{streak_rows or empty}</section>'
        '<section id="etf-signal-ranking" class="signal-card"><h3>個股排行</h3>'
        f'<nav class="signal-segments" aria-label="個股排行">{rank_tabs}</nav>'
        '<details class="signal-filters"' + (' open' if query or fund or issuer else '') + '><summary>搜尋與篩選</summary>'
        '<form class="etf-flow-filters" action="/web/active-etf" method="get"><input type="hidden" name="view" value="flows">'
        f'<input type="hidden" name="period" value="{5 if five else 1}">'
        f'<label>個股<input name="q" value="{e(query)}" placeholder="代號或名稱"></label>'
        f'<label>ETF<select name="fund">{fund_options}</select></label>'
        f'<label>投信<select name="issuer">{issuer_options}</select></label>'
        f'<label>排行<select name="sort">{sort_options}</select></label>'
        f'<button type="submit">套用</button><a data-app-nav="1" href="{e(link(q=None, fund=None, issuer=None, sort=None, all=None))}#etf-signal-ranking">清除</a>'
        '</form></details>'
        f'{"".join(rank_rows) or empty}'
        + (f'<a class="signal-all" data-app-nav="1" href="{e(link(all="1"))}#etf-signal-ranking">查看全部 {len(ranked)} 檔{e(tab_label)} ›</a>'
           if len(displayed) < len(ranked) else '')
        + '</section><details class="etf-flow-method"><summary>資料與估算口徑</summary>'
        '<p>金額為已揭露股數差 × 同日成交均價，缺價不納入金額。近 5 日以各日估算加總，'
        '只採五天均有前後期持股的 ETF，均價或揭露不足時依上方涵蓋率解讀。'
        '共識按各檔 ETF 期間股數淨增減計算。持股變動可能包含申贖或公司行動。</p></details></section>'
    )
