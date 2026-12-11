"""Reverse lookup from saved issuer disclosures."""

from pathlib import Path
from urllib.parse import urlencode

from active_etf_tracker import e, format_value, number, report_badge, signed, table, url


# A lookup can replace only the result inside an already-open app shell.
LOOKUP_RESULT_STYLE = (
    '<style>'
    + Path(__file__).with_name('static').joinpath('active-etf-lookup-results.css').read_text(encoding='utf-8')
    + '</style>'
)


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


def holder_list(holders, products, symbol, target, changes):
    if not holders:
        return '<p class="lookup-empty">已取得的最新揭露未找到持有這檔股票的 ETF。</p>'
    active_funds = {row[0] for _, _, rows in changes for row in rows}
    ordered = sorted(holders, key=lambda item: (-(number(item[2].get("weight")) or 0), item[0]))
    scale = max((number(item[2].get("weight")) or 0 for item in ordered), default=0) or 1
    rows = []
    for index, (fund, day, position) in enumerate(ordered):
        weight = number(position.get("weight"))
        shares = number(position.get("shares"))
        fresh = day == target
        freshness = "" if fresh else " · " + day[5:].replace("-", "/") + " 揭露"
        activity = '<span class="lookup-holder-activity">近 5 日有異動</span>' if fund in active_funds else ""
        ratio = min(100, max(0, 100 * (weight or 0) / scale))
        rows.append(
            f'<li data-lookup-holder data-weight="{e(weight)}" data-shares="{e(shares)}"'
            f' data-fresh="{str(fresh).lower()}" data-changed="{str(fund in active_funds).lower()}"{" hidden" if index >= 5 else ""}>'
            f'<a data-app-nav="1" href="{e(url(fund, tab="holdings", holding=symbol))}">'
            f'<span class="lookup-holder-name"><strong>{e(products[fund]["name"])}</strong>'
            f'<small>{e(fund + freshness)}</small>{activity}</span>'
            f'<span class="lookup-holder-shares">{lots(shares)}</span>'
            f'<span class="lookup-holder-weight">{format_value(weight) + "%" if weight is not None else "—"}</span>'
            f'<span class="lookup-weight-track" aria-hidden="true"><i style="width:{ratio:.2f}%"></i></span></a></li>'
        )
    return (
        '<details class="lookup-list-options"><summary>篩選與排序</summary>'
        '<div class="lookup-list-controls"><label>篩選<select data-lookup-scope><option value="all">全部揭露</option>'
        '<option value="fresh">只看當日</option><option value="changed">近 5 日有異動</option></select></label>'
        '<label>排序<select data-lookup-sort><option value="weight">持有權重</option>'
        '<option value="shares">持有張數</option></select></label></div></details>'
        '<div class="lookup-holder-head" aria-hidden="true"><span>主動 ETF</span><span>張數</span><span>權重</span></div>'
        f'<ul class="lookup-holders" aria-label="持有這檔股票的 ETF">{"".join(rows)}</ul>'
        '<p data-lookup-no-holders class="etf-caption" hidden>沒有符合條件的 ETF。</p>'
        f'<button type="button" class="lookup-show-all" data-lookup-show-all aria-expanded="false"'
        f'{" hidden" if len(rows) <= 5 else ""}>查看全部 {len(rows)} 檔</button>'
    )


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
    reported_shares = sum(number(position.get("shares")) or 0 for _, day, position in holders if day == days[0])
    current_total = lots(reported_shares) + " 張" if current else "—"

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
    active_count = len({row[0] for _, _, rows in changes for row in rows})
    result = (
        '<section class="lookup-card lookup-result"><div class="lookup-title">'
        f'<div><h3>{e(name)}</h3><span>{e(symbol)}</span></div><time datetime="{e(days[0])}">{e(days[0])}</time></div>'
        f'<div class="lookup-summary"><div><small>當日確認持有</small><strong>{reported_holders} 檔</strong></div>'
        f'<div><small>當日揭露合計</small><strong>{current_total}</strong></div></div>'
        f'<p class="etf-caption">當日已揭露 {current}／{len(products)} 檔 · 近期有揭露 {covered} 檔</p></section>'
        '<div class="lookup-view-switch" role="group" aria-label="反查結果">'
        f'<button type="button" data-lookup-view="holders" aria-pressed="true">持有 ETF · {len(holders)}</button>'
        f'<button type="button" data-lookup-view="changes" aria-pressed="false">近 5 日異動{f" · {active_count}" if active_count else ""}</button></div>'
        '<section class="lookup-card" data-lookup-panel="holders"><h3>持有分布</h3>'
        f'<p class="etf-caption">當日 {reported_holders} 檔 · 較早揭露 {len(holders) - reported_holders} 檔</p>'
        + holder_list(holders, products, symbol, days[0], changes)
        + '</section><section class="lookup-card" data-lookup-panel="changes" hidden><h3>近 5 日持股異動</h3>'
        + change_chart(changes, first_active)
        + '<p class="etf-caption">點日期看明細。僅計入有前後兩期揭露的 ETF。</p>'
        + "".join(day_groups) + '</section>'
    )
    return opening + LOOKUP_RESULT_STYLE + result + '</div></section>'
