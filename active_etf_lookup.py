"""Reverse lookup using persisted issuer positions and official closing snapshots."""
import json
from pathlib import Path
from urllib.parse import urlencode

from active_etf_cost_ledger import comparable_quote, estimated_cost, shares
from active_etf_metrics import comparable_change, nav_by_day
from active_etf_tracker import e, format_value, money, number, signed, signed_lots, url

STYLE = '<style>' + Path(__file__).with_name("static").joinpath("active-etf-lookup-results.css").read_text(encoding="utf-8") + '</style>'
TABS = (("overview", "籌碼總覽"), ("holders", "持有分布"), ("changes", "異動追蹤"), ("managers", "經理人動向"))


def lookup_url(query):
    return "/web/active-etf?" + urlencode({"view": "lookup", "q": query})


def lookup_matches(names, query, limit=12):
    value = query.casefold()
    if not value:
        return []
    matches = [(code, name) for code, name in names.items() if value in (code + " " + name).casefold()]
    return sorted(matches, key=lambda row: (
        value not in (row[0].casefold(), row[1].casefold()),
        not any(word.casefold().startswith(value) for word in row), row[0],
    ))[:limit]


def lots(value):
    return format_value(value / 1000, 3).rstrip("0").rstrip(".") if value is not None else "—"


def analyse(products, histories, days, quotes, symbol, nav=None):
    latest = days[0]
    nav = nav_by_day(nav or {})
    holders = []
    for code, history in histories.items():
        basis = max(history)
        item = history[basis].get(symbol)
        if item is None:
            continue
        price = quotes.get(basis)
        amount = shares(history[basis], symbol)
        holders.append(dict(code=code, day=basis, shares=amount, weight=number(item.get("weight")),
                            value=amount * price[1] if price and amount is not None else None))
    daily = []
    for day, earlier in zip(days, days[1:]):
        previous_quote, quote = quotes.get(earlier), quotes.get(day)
        safe = comparable_quote(previous_quote, quote)
        pairs, amounts, changes = {}, {}, {}
        for fund, history in histories.items():
            current = history.get(day)
            if current is not None:
                amounts[fund] = shares(current, symbol)
            if safe:
                points = nav.get(fund, {})
                change = comparable_change(history.get(earlier), current, symbol, previous_quote, quote,
                                           points.get(earlier, {}).get("units"), points.get(day, {}).get("units"))
                if change is not None:
                    pairs[fund] = change["raw"]
                    changes[fund] = change
        known = [amount for amount in amounts.values() if amount is not None]
        daily.append(dict(day=day, compared=len(pairs), disclosed=len(amounts),
                          deltas=pairs, changes=changes, positions=amounts, total=sum(known) if known else None,
                          close=quote[1] if quote else None,
                          pct=quote[0] if quote else None,
                          net=sum(pairs.values()) if pairs else None,
                          blocked=bool(previous_quote and quote and not safe)))
    same_day = [row for row in holders if row["day"] == latest]
    current = sum(latest in history for history in histories.values())
    return holders, same_day, daily, current


def metric(label, value):
    return f'<div><small>{e(label)}</small><strong>{value}</strong></div>'


def change_lots(value):
    if value is None:
        return '<span class="lookup-missing">—</span>'
    return signed_lots(value / 1000, " 張")


def concentration(holders, products, symbol):
    palette = ("#215780", "#3785be", "#639acb", "#776bb6", "#b58041", "#8c9eac")
    rows = sorted((row for row in holders if (row["shares"] or 0) > 0),
                  key=lambda row: (-row["shares"], row["code"]))
    total = sum(row["shares"] for row in rows)
    heading = '<section class="lookup-card lookup-ownership"><h3>哪幾檔 ETF 持有最多？</h3>'
    if not total:
        return heading + '<p class="etf-caption">尚無可統計的當日持股張數。</p></section>'

    items = [(row["code"], products[row["code"]]["name"], row["shares"]) for row in rows[:5]]
    if len(rows) > 5:
        items.append((None, f"其他 {len(rows) - 5} 檔", sum(row["shares"] for row in rows[5:])))
    bands, entries = [], []
    for index, (code, label, shares) in enumerate(items):
        share = shares / total * 100
        color = palette[index]
        bands.append(f'<i style="--share:{share:.6f}%;--swatch:{color};--order:{index}"></i>')
        name = (f'<a data-app-nav="1" href="{e(url(code, tab="holdings", holding=symbol))}">'
                f'{e(label)} <small>{e(code)}</small></a>') if code else e(label)
        entries.append(f'<li><i style="--swatch:{color}"></i><span>{name}</span>'
                       f'<b>{share:.2f}%</b><small>{lots(shares)} 張</small></li>')
    leader_pct = rows[0]["shares"] / total * 100
    lead = f'{e(items[0][1])}持有最多，占 {leader_pct:.2f}%。'
    if len(rows) > 1:
        lead += f' 前兩檔合計占 {sum(row["shares"] for row in rows[:2]) / total * 100:.2f}%。'
    return (heading + f'<p class="lookup-ownership-lead">{lead}</p>'
            f'<p class="etf-caption">以當日已揭露、且有張數可統計的 {len(rows)} 檔主動 ETF 為範圍，共 {lots(total)} 張。</p>'
            f'<div class="lookup-ownership-track" aria-hidden="true">{"".join(bands)}</div>'
            f'<ul class="lookup-ownership-list">{"".join(entries)}</ul></section>')


def recent_activity(daily):
    window = daily[:5]
    available = [day for day in window if day["deltas"]]
    if not available:
        return ('<section class="lookup-card"><h3>近 5 日 ETF 動向</h3>'
                '<p class="etf-caption">這段期間沒有可比較的持股紀錄。</p></section>')
    added = {code for day in available for code, delta in day["deltas"].items() if delta > 0}
    reduced = {code for day in available for code, delta in day["deltas"].items() if delta < 0}
    gross_add = sum(delta for day in available for delta in day["deltas"].values() if delta > 0)
    gross_reduce = sum(delta for day in available for delta in day["deltas"].values() if delta < 0)
    net_up = sum(day["net"] is not None and day["net"] > 0 for day in available)
    net_down = sum(day["net"] is not None and day["net"] < 0 for day in available)
    return ('<section class="lookup-card lookup-activity"><h3>近 5 日 ETF 動向</h3>'
            f'<p class="etf-caption">可比 {len(available)}／{len(window)} 日 · 淨增持 {net_up} 日 · 淨減持 {net_down} 日</p>'
            '<div class="lookup-summary">'
            + metric(f"增持 · {len(added)} 檔 ETF", change_lots(gross_add))
            + metric(f"減持 · {len(reduced)} 檔 ETF", change_lots(gross_reduce))
            + '</div><p class="etf-caption">張數來自每日可比持股。同一 ETF 若曾增持也曾減持，兩邊都會計入。</p></section>')


def distribution(products, histories, target, symbol, holders, daily):
    labels = '<div class="lookup-roster-head"><span>主動 ETF</span><span>持有張數</span><span>基金內權重</span></div>'
    rows = []
    for row in sorted(holders, key=lambda row: (-(row["weight"] or 0), row["code"])):
        code = row["code"]
        net = daily[0]["deltas"].get(code)
        weight_changes = [day["changes"].get(code, {}).get("weight") for day in daily[:5]]
        known_weights = [value for value in weight_changes if value is not None]
        fields = dict(weight=row["weight"], shares=row["shares"], value=row["value"],
                      change=sum(known_weights) if known_weights else None)
        attrs = "".join(f' data-{key}="{e(value)}"' for key, value in fields.items() if value is not None)
        stale = row["day"] != target
        freshness = "當日揭露" if not stale else "沿用上次"
        five_samples = [day["deltas"][code] for day in daily[:5] if code in day["deltas"]]
        first = min(day for day, positions in histories[code].items() if symbol in positions)
        periods = []
        for count in (5, 20, 60):
            samples = [day["deltas"][code] for day in daily[:count] if code in day["deltas"]]
            periods.append(f'<li>{count} 日 · {len(samples)} 日可比 <b>{change_lots(sum(samples) if samples else None)}</b></li>')
        rows.append((row["day"], f'<li{attrs}><a data-app-nav="1" href="{e(url(code, tab="holdings", holding=symbol))}">'
                     f'<span><strong>{e(products[code]["name"])}</strong><small>{e(code)} · '
                     f'<time datetime="{e(row["day"])}">{e(row["day"][5:].replace("-", "/"))}</time>'
                     f' <span class="lookup-freshness{" is-prior" if stale else ""}">{freshness}</span></small></span>'
                     f'<span>{lots(row["shares"])}</span><span>{format_value(row["weight"]) + "%" if row["weight"] is not None else "—"}'
                     f'<progress max="100" value="{min(100, row["weight"] or 0)}" aria-label="基金配置權重"{" hidden" if row["weight"] is None else ""}></progress></span>'
                     f'<small class="lookup-extra">市值估算 {money(row["value"])} · '
                     f'當日 {"尚未揭露" if stale else change_lots(net)}</small>'
                     f'<small class="lookup-extra">近 5 日 {change_lots(sum(five_samples) if five_samples else None)}'
                     f' · 可比 {len(five_samples)}／5 日</small></a>'
                     f'<details class="etf-holder-history"><summary>持股摘要</summary><p>首次觀察到持有 {e(first)}</p>'
                     f'<ul>{"".join(periods)}</ul></details></li>'))
    current_count = sum(day == target for day, _ in rows)
    earlier_count = len(rows) - current_count
    missing = [code for code in products if code not in histories]
    lag_without_position = [code for code, history in histories.items() if target not in history
                            and symbol not in history[max(history)]]

    def group(entries, limit):
        visible = min(len(entries), limit)
        return (labels + f'<ol class="lookup-roster" data-v2-roster data-limit="{visible}">{"".join(entries)}</ol>'
                + (f'<button type="button" data-v2-more aria-expanded="false">查看全部 {len(entries)} 檔</button>'
                   if len(entries) > visible else ""))

    def notice(codes, label):
        if not codes:
            return ""
        return (f'<details class="lookup-disclosure"><summary>{label} · {len(codes)} 檔</summary><p>'
                + "、".join(e(products[code]["name"]) for code in codes) + '</p></details>')

    return ('<section class="lookup-card"><header class="lookup-section-title"><h3>持有這檔股票的 ETF</h3>'
            '<label>排序 <select data-v2-rank aria-label="持有分布排序"><option value="weight">基金內權重</option>'
            '<option value="shares">持股張數</option><option value="value">持股市值</option>'
            '<option value="change">近 5 日權重變化</option></select></label></header>'
            + f'<p class="etf-caption">當日確認 {current_count} 檔 · {earlier_count} 檔沿用最新一期。'
              '當日還沒公布的 ETF，張數和權重以該列日期為準。</p>'
            + (group([row for _, row in rows], 6) if rows else '<p class="etf-caption">目前未在可用的持股揭露中找到這檔股票。</p>')
            + notice(lag_without_position, "當日未公布，上一期未列入")
            + notice(missing, "未取得持股資料")
            + '<p class="etf-caption">基金內權重是這檔股票占單一 ETF 的比例。市值依各列揭露日的收盤價估算。</p></section>')


def managers(products, histories, days, quotes, symbol, nav, daily):
    from active_etf_intelligence_ui import research_links

    day, before = days[:2]
    groups = {"changed": [], "flat": [], "missing": []}
    ranked = sorted(histories, key=lambda code: (-abs(daily[0]["deltas"].get(code, 0)), code))
    for code in ranked:
        history = histories[code]
        if not any(symbol in positions for positions in history.values()):
            continue
        units = {item["day"]: number(item.get("units")) for item in nav.get(code, [])}
        sizes = {item["day"]: number(item.get("size")) for item in nav.get(code, [])}
        old_units, new_units = units.get(before), units.get(day)
        old_size, new_size = sizes.get(before), sizes.get(day)
        actual = daily[0]["deltas"].get(code)
        old_shares = shares(history.get(before), symbol)
        scale_change = None
        if actual is not None and old_units and new_units and .5 < new_units / old_units < 2:
            scale_change = old_shares * (new_units / old_units - 1)
        residual = actual - scale_change if scale_change is not None else None
        cost, origin, ledger = estimated_cost(list(reversed(days)), history, quotes, symbol)
        def records(entries):
            return "".join(f'<li><time datetime="{e(basis)}">{e(basis[5:])}</time><span>{change_lots(delta)}</span><span>{lots(quantity)} 張</span>'
                           f'<span>{format_value(price)}</span></li>' for basis, delta, quantity, price in entries)

        raw = "資料不足" if actual is None else "持股未變" if actual == 0 else change_lots(actual)
        group = "missing" if actual is None else "flat" if actual == 0 else "changed"
        rest = (f'<details class="lookup-manager-history"><summary>其餘 {len(ledger) - 4} 筆</summary>'
                f'<ul class="lookup-ledger">{records(ledger[4:])}</ul></details>' if len(ledger) > 4 else "")
        groups[group].append(f'<details class="lookup-manager-fund"><summary><span><strong>{e(products[code]["name"])}</strong><small>{e(code)}</small></span>'
                       f'<span class="lookup-manager-delta">{raw}</span></summary><div class="lookup-summary">'
                       + metric("基金規模變化", signed((new_size / old_size - 1) * 100) if old_size and new_size else "—")
                       + metric("規模帶動張數", change_lots(scale_change))
                       + metric("調倉殘差推估", change_lots(residual))
                       + metric("推估持股成本", f"{format_value(cost)} 元" if cost is not None else "—")
                       + f'</div><h4>歷史成本帳本</h4><p class="etf-caption">{e("起算 " + origin if origin else "缺完整建倉基準或價格，暫無當期成本。")}</p>'
                       + (f'<ul class="lookup-ledger"><li><span>日期</span><span>異動</span><span>期末</span><span>均價（元）</span></li>{records(ledger[:4])}</ul>{rest}'
                          if ledger else '<p class="etf-caption">沒有可列出的異動。</p>') + '</details>')
    return ('<section class="lookup-card lookup-manager"><h3>經理人動向</h3>'
            f'<p class="etf-caption">{e(day)} · {len(groups["changed"])} 檔有持股異動</p>'
            + research_links(("cost", "cycle", "divergence"), fund=ranked[0] if ranked else "",
                             symbol=symbol, back="lookup")
            + ("".join(groups["changed"]) or '<p class="etf-caption">當日沒有可比的持股異動。</p>')
            + ''.join(f'<details class="lookup-manager-group"><summary>{label} <b>{len(groups[key])} 檔</b></summary>{"".join(groups[key])}</details>'
                      for key, label in (("flat", "持股未變"), ("missing", "暫無可比資料")) if groups[key])
            + '<details class="lookup-manager-history"><summary>推估方法</summary><p class="etf-caption">以發行單位變化估算規模影響。成本使用當日成交均價回推，從完整揭露的零持股起算。</p></details></section>')


def render_lookup(products, histories, days, query, *, names=None, quotes=None, nav=None, favorites=(), token=None):
    query = query.strip()[:40]
    names, quotes, nav = names or {}, quotes or {}, nav or {}
    token_field = f'<input type="hidden" name="t" value="{e(token)}">' if token else ""
    favorite_action = "/web/active-etf/lookup-favorite" + ("?" + urlencode({"t": token}) if token else "")
    shortcuts = "".join(f'<a href="{e(lookup_url(code))}">{e(names.get(code, code))} {e(code)}</a>'
                        for code in sorted(set(favorites)) if code in names)
    opening = ('<section class="active-etf etf-lookup etf-lookup-v2">'
               '<header class="lookup-head"><h2>個股反查</h2><p>查台股型主動 ETF 持有與異動。</p>'
               '<form class="lookup-search" action="/web/active-etf" method="get" role="search">'
               f'<input type="hidden" name="view" value="lookup">{token_field}'
               f'<input type="search" name="q" maxlength="40" value="{e(query)}" aria-label="股票代號或名稱"'
               ' placeholder="股票代號或公司名稱" enterkeyhint="search" autocomplete="off"'
               ' list="etf-lookup-suggestions" required><button type="submit">查詢</button>'
               '<datalist id="etf-lookup-suggestions"></datalist></form></header>'
               '<details class="lookup-favorites-list"><summary>我的收藏</summary>'
               f'<div class="lookup-shortcuts" aria-label="自選股">{shortcuts}</div></details>'
               '<div class="lookup-feedback" role="status"></div><div class="lookup-results" data-etf-lookup-results>' + STYLE)
    end = '</div><script src="/static/active-etf-lookup-v2.js?v=7" defer></script></section>'
    if not query:
        return opening + '<p class="etf-caption">輸入個股代號或名稱開始查詢。</p>' + end
    matches = lookup_matches(names, query)
    exact = [row for row in matches if query.casefold() in (row[0].casefold(), row[1].casefold())]
    matches = exact or matches
    if len(matches) != 1:
        if not matches:
            return opening + '<p class="lookup-empty">找不到符合的股票，請試完整代號或公司名稱。</p>' + end
        return opening + '<ul class="lookup-matches">' + "".join(
            f'<li><a href="{e(lookup_url(code))}"><strong>{e(name)}</strong><span>{e(code)} ›</span></a></li>'
            for code, name in matches) + '</ul>' + end

    symbol, name = matches[0]
    holders, same_day, daily, current = analyse(products, histories, days, quotes, symbol, nav)
    present = len(same_day)
    five = [row["net"] for row in daily[:5] if row["net"] is not None]
    confirmed_shares = sum(row["shares"] or 0 for row in same_day)
    rate = 100 * present / current if current else None
    total = len(products)
    tabs = "".join(f'<button type="button" data-v2-tab="{key}" aria-pressed="{str(key == "overview").lower()}">{label}</button>'
                   for key, label in TABS)

    def panel(key, content):
        return f'<div data-v2-panel="{key}"{"" if key == "overview" else " hidden"}>{content}</div>'

    bars = ('<div class="lookup-range" role="group" aria-label="交易日區間">'
            '<button type="button" data-v2-range="5" aria-pressed="true">5 日</button>'
            '<button type="button" data-v2-range="20" aria-pressed="false">20 日</button>'
            '<button type="button" data-v2-range="60" aria-pressed="false">60 日</button></div>'
            '<div class="etf-chart-controls"><label>單位 <select data-etf-metric><option value="shares">張數</option><option value="amount">估算金額</option><option value="weight">配置權重差</option></select></label>'
            '<label>口徑 <select data-etf-basis><option value="raw">原始異動</option><option value="adjusted">規模調整後</option></select></label></div>'
            '<div data-v2-bars class="lookup-bars" role="group" aria-label="持股淨變動"></div>'
            '<label class="lookup-date-pick" hidden>查看日期 <select data-v2-date></select></label>'
            '<div data-v2-day-detail class="lookup-day-detail" aria-live="polite"></div>')
    compare_note = '<p class="etf-caption">只比較連續兩期有效揭露。灰色為不可比，股數變動可能包含申贖。遇到價格或股本疑似重設的日期會排除。</p>'
    plot = ('<section class="lookup-card"><h3>股價與 ETF 持有張數</h3><p class="etf-caption">'
            '揭露家數變動會影響持有合計。</p>'
            '<div class="etf-chart-controls"><label>走勢 <select data-etf-plot><option value="absolute">原始值</option><option value="indexed">期初 100</option><option value="cohort">固定可比 ETF</option><option value="cumulative">累計規模調整後異動</option></select></label>'
            '<label><input type="checkbox" data-etf-series="close" checked>股價</label><label><input type="checkbox" data-etf-series="total" checked>持有</label>'
            '<button type="button" data-etf-fullscreen>全螢幕</button></div>'
            '<div class="etfc-legend"><span><i class="etfc-fill-0"></i>股價 · 左軸</span>'
            '<span><i class="etfc-fill-1"></i>持股 · 右軸</span></div>'
            '<canvas class="lookup-trend" data-v2-trend aria-label="股價和持股雙軸走勢"></canvas><p data-etf-divergence class="etf-caption"></p></section>')
    tracking = ('<section class="lookup-card"><h3>ETF 持股異動熱力圖</h3><p class="etf-caption">點日期查看各 ETF 的揭露異動。</p>'
                '<label class="lookup-toggle"><span>只顯示有異動 ETF</span><input type="checkbox" role="switch" data-etf-changed></label>'
                '<div data-v2-heat aria-label="ETF 持股異動熱力圖"></div>'
                '<div data-v2-heat-detail class="lookup-day-detail" aria-live="polite"></div></section>')
    options = ''.join(f'<option value="{e(code)}">{e(code)} {e(products[code]["name"])}</option>'
                      for code in sorted(histories))
    events = ('<section class="lookup-card lookup-events"><h3>異動事件時間軸</h3>'
              '<details class="lookup-event-filters"><summary>篩選事件</summary><div class="etf-chart-controls">'
              f'<label>ETF <select data-etf-event-fund><option value="">全部</option>{options}</select></label>'
              '<label>事件 <select data-etf-event-kind><option value="">持股異動</option><option value="all">全部</option><option>新增</option><option>增持</option>'
              '<option>減持</option><option>完全退出</option><option>配置變動</option><option>受益權單位變動</option><option>資料異常</option></select></label>'
              '<label>日期 <select data-etf-event-date></select></label><label>至少 <select data-etf-event-strength><option value="0">不限</option>'
              '<option value="10000">10 張</option><option value="100000">100 張</option></select></label></div></details>'
              '<ol data-etf-event-list class="lookup-event-days"></ol></section>')
    encoded = e(json.dumps(dict(daily=daily, funds={code: p["name"] for code, p in products.items()},
                                holders=[row["code"] for row in holders]),
                           ensure_ascii=False, separators=(",", ":")))
    saved = symbol in favorites
    return (opening + f'<div data-v2-data="{encoded}">'
            f'<p data-v2-fallback class="etf-caption"><a href="{e(lookup_url(symbol))}">重新開啟互動反查 ›</a></p>'
            '<section class="lookup-card lookup-result"><div class="lookup-title">'
            f'<div><h3>{e(symbol)} {e(name)}</h3><strong class="etf-lookup-price">{format_value(daily[0]["close"])} {signed(daily[0]["pct"])}</strong>'
            f'<time datetime="{e(days[0])}">{e(days[0])} 收盤</time></div>'
            f'<form method="post" action="{e(favorite_action)}" class="lookup-favorite">'
            f'<input type="hidden" name="code" value="{e(symbol)}"><button type="submit" name="save" value="{int(not saved)}">'
            f'{"★ 已收藏" if saved else "☆ 收藏"}</button></form></div>'
            '<div class="lookup-summary">' + metric("當日確認持有", f"{present} 檔" if current else "—")
            + metric("當日揭露合計", f"{lots(confirmed_shares)} 張" if current else "—")
            + metric(f"近 5 日淨異動 · {len(five)}/5 日", change_lots(sum(five) if five else None))
            + metric("最近一日淨異動", change_lots(daily[0]["net"])) + '</div>'
            + f'<p class="lookup-coverage">當日已揭露 {current}／{total} 檔'
            f'<progress aria-label="當日揭露進度" max="{max(total, 1)}" value="{current}"></progress></p>'
            '<p class="etf-caption">收藏同步至自選股，異動顯示於通知台的 ETF 自選。</p></section>'
            f'<nav class="lookup-view-switch" aria-label="個股反查分析">{tabs}</nav>'
            + panel("overview", '<section class="lookup-card lookup-donut-card"><div><h3>ETF 持股普及度</h3>'
                    f'<p class="etf-caption">{present} 檔持有／{current} 檔當日揭露</p></div>'
                    f'<button type="button" data-v2-tab="holders" class="lookup-donut" aria-label="查看持有分布" style="--lookup-rate:{rate or 0:.2f}%"><b>{format_value(rate, 1) + "%" if rate is not None else "—"}</b></button></section>')
            + panel("holders", recent_activity(daily) + concentration(same_day, products, symbol)
                    + distribution(products, histories, days[0], symbol, holders, daily))
            + '<section data-v2-shared class="lookup-card"><h3>持股淨變動</h3>' + bars + compare_note + '</section>'
            + panel("changes", tracking + plot + events)
            + panel("managers", managers(products, histories, days, quotes, symbol, nav, daily))
            + '</div>' + end)
