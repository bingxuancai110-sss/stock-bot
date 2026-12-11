"""Reverse lookup from saved issuer disclosures."""

from urllib.parse import urlencode

from active_etf_tracker import e, format_value, number, report_badge, signed, table, url


def lookup_url(query):
    return "/web/active-etf?" + urlencode({"view": "lookup", "q": query})


def lookup_matches(histories, query):
    names = {}
    for periods in histories.values():
        for day, positions in periods.items():
            for symbol, holding in positions.items():
                name = holding.get("name") or symbol
                if symbol not in names or (day, name) > names[symbol]:
                    names[symbol] = (day, name)
    matches = [(symbol, name) for symbol, (_, name) in names.items()
               if query.casefold() in f"{symbol} {name}".casefold()]
    exact = [entry for entry in matches if query.casefold() == entry[0].casefold()]
    if not exact:
        exact = [entry for entry in matches if query.casefold() == entry[1].casefold()]
    return sorted(exact or matches)


def lookup_positions(products, histories, symbol, days):
    holders, changes = [], []
    covered = sum(bool(periods) for periods in histories.values())
    current = sum(days[0] in periods for periods in histories.values())
    for fund, periods in histories.items():
        latest = max(periods)
        position = periods[latest].get(symbol)
        if position and number(position.get("shares")):
            holders.append((fund, latest, position))
    holders.sort(key=lambda item: (item[1] != days[0], -(number(item[2].get("weight")) or 0), item[0]))
    for day, previous in zip(days, days[1:]):
        comparable, changes_on_day = 0, []
        for fund in products:
            periods = histories.get(fund, {})
            if day not in periods or previous not in periods:
                continue
            comparable += 1
            old = periods[previous].get(symbol) or {}
            new = periods[day].get(symbol) or {}
            before = number(old.get("shares")) or 0
            after = number(new.get("shares")) or 0
            if before == after:
                continue
            label = "新增" if not before else "移除" if not after else "加碼" if after > before else "減碼"
            changes_on_day.append((fund, label, after - before, after, number(new.get("weight")) if after else 0))
        changes_on_day.sort(key=lambda item: (-abs(item[2]), item[0]))
        changes.append((day, comparable, changes_on_day))
    return holders, changes, current, covered


def lots(shares):
    return format_value(shares / 1000, 3).rstrip("0").rstrip(".") if shares is not None else "—"


def weight_chart(holders, products, target):
    today = [(fund, number(position.get("weight"))) for fund, day, position in holders if day == target]
    today = sorted(((fund, weight) for fund, weight in today if weight and 0 < weight <= 100),
                   key=lambda item: (-item[1], item[0]))[:5]
    if not today:
        return ""
    scale = today[0][1]
    rows = "".join(f'<li><span>{e(products[fund]["name"])}</span>'
                   f'<span class="lookup-weight-track" aria-hidden="true"><i style="width:{100 * weight / scale:.2f}%"></i></span>'
                   f'<strong>{weight:.2f}%</strong></li>' for fund, weight in today)
    return ('<figure class="lookup-chart"><figcaption>當日持有權重前五</figcaption>'
            f'<ul class="lookup-weights">{rows}</ul></figure>')


def change_chart(changes, selected):
    daily = [(day, sum(row[2] for row in rows) if comparable else None)
             for day, comparable, rows in reversed(changes)]
    maximum = max((abs(net) for _, net in daily if net is not None), default=0) or 1
    bars = []
    for day, net in daily:
        tone = "up" if net is not None and net > 0 else "down" if net is not None and net < 0 else "flat"
        value = signed(net / 1000, "") if net is not None and net else "0" if net is not None else "缺資料"
        length = 42 * abs(net or 0) / maximum
        bars.append(
            f'<button type="button" data-lookup-day="{e(day)}" aria-pressed="{str(day == selected).lower()}">'
            f'<span class="lookup-net-value">{value}</span><span class="lookup-net-track" aria-hidden="true">'
            f'<i class="{tone}" style="--bar-height:{length:.2f}%"></i></span>'
            f'<time datetime="{e(day)}">{e(day[5:].replace("-", "/"))}</time></button>'
        )
    return ('<figure class="lookup-chart"><figcaption>近五日淨異動 <small>張</small></figcaption>'
            f'<div class="lookup-net-chart" role="group" aria-label="點日期查看明細">{"".join(bars)}</div></figure>')


def render_lookup(products, histories, days, query, *, token=None):
    query = query.strip()[:40]
    token_field = f'<input type="hidden" name="t" value="{e(token)}">' if token else ""
    opening = ('<section class="active-etf etf-lookup">'
               '<header class="lookup-head"><h2>個股反查</h2><p>查台股型主動 ETF 的成分股與持股異動。</p>'
               '<form class="lookup-search" action="/web/active-etf" method="get" role="search">'
               f'<input type="hidden" name="view" value="lookup">{token_field}'
               f'<input type="search" name="q" maxlength="40" value="{e(query)}" aria-label="股票代號或名稱"'
               ' placeholder="輸入股票代號或名稱" enterkeyhint="search" autocomplete="off" required>'
               '<button type="submit">查詢</button></form></header><div class="lookup-feedback" role="status"></div>'
               '<div class="lookup-results" data-etf-lookup-results>')
    if not query:
        return (opening + '<div class="lookup-shortcuts" aria-label="查詢範例">'
                + "".join(f'<a href="{e(lookup_url(code))}">{label}</a>'
                          for code, label in (("2330", "2330 台積電"), ("2308", "2308 台達電"), ("3443", "3443 創意")))
                + '</div></div></section>')
    matches = lookup_matches(histories, query)
    if not matches:
        return (opening + '<p class="lookup-empty">在目前已儲存的揭露中找不到符合的股票。'
                '可試完整股票代號或公司簡稱。</p></div></section>')
    if len(matches) > 1:
        links = "".join(f'<li><a href="{e(lookup_url(symbol))}">'
                        f'<strong>{e(name)}</strong><span>{e(symbol)} ›</span></a></li>'
                        for symbol, name in matches[:30])
        more = '<p class="etf-caption">請輸入更完整的名稱或代號，縮小搜尋範圍。</p>' if len(matches) > 30 else ''
        return opening + f'<ul class="lookup-matches">{links}</ul>{more}</div></section>'

    symbol, name = matches[0]
    holders, changes, current, covered = lookup_positions(products, histories, symbol, days)
    reported_holders = sum(basis == days[0] for _, basis, _ in holders)
    holder_rows = []
    for fund, basis, position in holders:
        weight = number(position.get("weight"))
        holding_url = url(fund, tab="holdings", holding=symbol)
        holder_rows.append(
            f'<tr><th scope="row"><a data-app-nav="1" href="{e(holding_url)}">{e(products[fund]["name"])} ›</a>'
            f'<small>{e(fund)}</small></th><td>{lots(number(position.get("shares")))}</td>'
            f'<td>{format_value(weight) + "%" if weight is not None else "—"}</td>'
            f'<td><time datetime="{e(basis)}">{e(basis[5:].replace("-", "/"))}</time>'
            f'<small>{"當日" if basis == days[0] else "前期"}</small></td></tr>'
        )

    day_groups = []
    first_active = days[0]
    for day, comparable, rows in changes:
        count_up = sum(row[2] > 0 for row in rows)
        count_down = len(rows) - count_up
        detail = "".join(
            f'<tr><th scope="row"><a data-app-nav="1" href="{e(url(fund, tab="holdings", holding=symbol))}">'
            f'{e(products[fund]["name"])} ›</a><small>{e(fund)}</small></th>'
            f'<td>{report_badge(label)}<small>{signed(delta / 1000, " 張")}</small></td>'
            f'<td>{lots(after)}<small>{format_value(weight) + "%" if weight is not None else "—"}</small></td></tr>'
            for fund, label, delta, after, weight in rows
        )
        summary = f'{count_up} 增持 · {count_down} 減持' if rows else ("可比 ETF 無異動" if comparable else "待比對")
        day_groups.append(
            f'<section class="lookup-day" data-lookup-disclosure="{e(day)}"{"" if day == first_active else " hidden"}>'
            f'<header><time datetime="{e(day)}">{e(day[5:].replace("-", "/"))}</time><span>{summary}</span></header>'
            f'<p class="etf-caption">{comparable} 檔 ETF 可比</p>'
            + (table(("ETF", "異動／張數", "期末張數／權重"), detail) if detail else "")
            + '</section>'
        )
    result = (
        '<section class="lookup-card lookup-result"><div class="lookup-title">'
        f'<div><h3>{e(name)}</h3><span>{e(symbol)}</span></div><time datetime="{e(days[0])}">{e(days[0])}</time></div>'
        f'<p class="etf-caption">已揭露當日持股 {current}／{len(products)} 檔 · 已取得近期揭露 {covered} 檔</p></section>'
        '<section class="lookup-card"><h3>哪些 ETF 持有</h3>'
        f'<p class="etf-caption">當日確認 {reported_holders} 檔 · 另 {len(holders) - reported_holders} 檔以前期揭露為準。'
        '點 ETF 名稱可看持股走勢。</p>'
        + weight_chart(holders, products, days[0])
        + (table(("主動 ETF", "持有張數", "權重", "揭露日"), holder_rows) if holders else
           '<p class="lookup-empty">各檔最新可用揭露未列入這檔股票。</p>')
        + '</section><section class="lookup-card"><h3>近 5 日持股異動</h3>'
        + change_chart(changes, first_active)
        + '<p class="etf-caption">點日期看明細。僅計入有前後兩期揭露的 ETF。</p>'
        + "".join(day_groups) + '</section>'
    )
    return opening + result + '</div></section>'
