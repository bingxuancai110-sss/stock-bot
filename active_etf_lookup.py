"""Reverse lookup using persisted issuer positions and official closing snapshots."""
import json
from pathlib import Path
from urllib.parse import urlencode

from active_etf_cost_ledger import comparable_quote, compare_positions, estimated_cost, shares
from active_etf_tracker import e, format_value, money, number, signed, url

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


def analyse(products, histories, days, quotes, symbol):
    latest = days[0]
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
        pairs, amounts = {}, {}
        for fund, history in histories.items():
            current = history.get(day)
            if current is not None:
                amounts[fund] = shares(current, symbol)
            delta = compare_positions(history.get(earlier), current, symbol, safe)
            if delta is not None:
                pairs[fund] = delta
        known = [amount for amount in amounts.values() if amount is not None]
        daily.append(dict(day=day, compared=len(pairs), disclosed=len(amounts),
                          deltas=pairs, total=sum(known) if known else None,
                          close=quote[1] if quote else None,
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
    return signed(value / 1000, " 張")


def distribution(products, histories, target, symbol, holders, daily):
    labels = '<div class="lookup-roster-head"><span>主動 ETF</span><span>張數</span><span>權重</span></div>'
    rows = []
    for row in sorted(holders, key=lambda row: (-(row["weight"] or 0), row["code"])):
        code = row["code"]
        net = daily[0]["deltas"].get(code)
        fields = dict(weight=row["weight"], shares=row["shares"], value=row["value"], change=net)
        attrs = "".join(f' data-{key}="{e(value)}"' for key, value in fields.items())
        rows.append((row["day"], f'<li{attrs}><a data-app-nav="1" href="{e(url(code, tab="holdings", holding=symbol))}">'
                     f'<span><strong>{e(products[code]["name"])}</strong><small>{e(code)} · {e(row["day"][5:])}</small></span>'
                     f'<span>{lots(row["shares"])}</span><span>{format_value(row["weight"]) + "%" if row["weight"] is not None else "—"}</span>'
                     f'<small class="lookup-extra">市值 {money(row["value"])} · 最近一日 {change_lots(net)}</small></a></li>'))
    current = [row for day, row in rows if day == target]
    earlier = [row for day, row in rows if day != target]
    missing = [code for code in products if code not in histories]
    lag_without_position = [code for code, history in histories.items() if target not in history
                            and symbol not in history[max(history)]]

    def group(entries, limit=None):
        visible = len(entries) if limit is None else limit
        return (labels + f'<ol class="lookup-roster" data-v2-roster data-limit="{visible}">{"".join(entries)}</ol>'
                + (f'<button type="button" data-v2-more aria-expanded="false">查看全部 {len(entries)} 檔</button>'
                   if len(entries) > visible else ""))

    def notice(codes, label):
        if not codes:
            return ""
        return (f'<details class="lookup-disclosure"><summary>{label} · {len(codes)} 檔</summary><p>'
                + "、".join(e(products[code]["name"]) for code in codes) + '</p></details>')

    return ('<section class="lookup-card"><header class="lookup-section-title"><h3>持有分布</h3>'
            '<label>排序 <select data-v2-rank aria-label="持有分布排序"><option value="weight">持股權重</option>'
            '<option value="shares">持股張數</option><option value="value">持股市值</option>'
            '<option value="change">最新一日異動量</option></select></label></header>'
            + (group(current, 5) if current else '<p class="etf-caption">當日揭露未確認有持有 ETF。</p>')
            + (f'<details class="lookup-disclosure"><summary>較早揭露仍持有 · {len(earlier)} 檔</summary>{group(earlier)}</details>' if earlier else "")
            + notice(lag_without_position, "較早揭露未列為成分")
            + notice(missing, "尚未取得揭露")
            + '<p class="etf-caption">市值以同日正式收盤估算。異動榜依當日可比張數的絕對量排序。</p></section>')


def managers(products, histories, days, quotes, symbol, nav, daily):
    day, before = days[:2]
    details = []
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
        rows = "".join(f'<li><time>{e(basis[5:])}</time><span>{change_lots(delta)}</span><span>{lots(quantity)} 張</span>'
                       f'<span>{format_value(price)}</span></li>' for basis, delta, quantity, price in ledger)
        raw = change_lots(actual)
        details.append(f'<details class="lookup-disclosure"><summary><span>{e(products[code]["name"])} <small>{e(code)}</small></span>'
                       f'<span>{raw}</span></summary><div class="lookup-summary">'
                       + metric("基金規模變化", signed((new_size / old_size - 1) * 100) if old_size and new_size else "—")
                       + metric("規模帶動張數", change_lots(scale_change))
                       + metric("調倉殘差推估", change_lots(residual))
                       + metric("推估持股成本", f"{format_value(cost)} 元" if cost is not None else "—")
                       + f'</div><h4>歷史成本帳本</h4><p class="etf-caption">{e("起算 " + origin if origin else "缺完整建倉基準或價格，暫無當期成本。")}</p>'
                       + (f'<ul class="lookup-ledger"><li><span>日期</span><span>異動</span><span>期末</span><span>均價（元）</span></li>{rows}</ul>'
                          if rows else '<p class="etf-caption">沒有可列出的異動。</p>') + '</details>')
    return ('<section class="lookup-card"><h3>經理人動向</h3>'
            '<p class="etf-caption">以發行單位變化估算規模影響，持股變動扣除後為調倉殘差。成本使用當日成交均價回推，需從完整揭露的零持股起算。</p>'
            + ("".join(details) or '<p class="etf-caption">目前沒有持有或異動記錄。</p>') + '</section>')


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
    end = '</div><script src="/static/active-etf-lookup-v2.js?v=1" defer></script></section>'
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
    holders, same_day, daily, current = analyse(products, histories, days, quotes, symbol)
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
            '<div data-v2-bars class="lookup-bars" role="group" aria-label="持股淨變動"></div>'
            '<label class="lookup-date-pick" hidden>查看日期 <select data-v2-date></select></label>'
            '<div data-v2-day-detail class="lookup-day-detail" aria-live="polite"></div>')
    compare_note = '<p class="etf-caption">只比較連續兩期有效揭露。灰色為不可比，股數變動可能包含申贖。遇到價格或股本疑似重設的日期會排除。</p>'
    plot = ('<section class="lookup-card"><h3>股價與 ETF 持有張數</h3><p class="etf-caption">'
            '藍線：正式收盤（元） · 紅線：當日揭露合計（張）。兩線獨立刻度，揭露家數變動會影響合計。</p>'
            '<canvas class="lookup-trend" data-v2-trend aria-label="股價和持股雙軸走勢"></canvas></section>')
    tracking = ('<section class="lookup-card"><h3>ETF 持股異動熱力圖</h3><p class="etf-caption">點日期查看各 ETF 的揭露異動。</p>'
                '<div data-v2-heat aria-label="ETF 持股異動熱力圖"></div>'
                '<div data-v2-heat-detail class="lookup-day-detail" aria-live="polite"></div></section>')
    encoded = e(json.dumps(dict(daily=daily, funds={code: p["name"] for code, p in products.items()},
                                holders=[row["code"] for row in holders]),
                           ensure_ascii=False, separators=(",", ":")))
    saved = symbol in favorites
    return (opening + f'<div data-v2-data="{encoded}">'
            f'<p data-v2-fallback class="etf-caption"><a href="{e(lookup_url(symbol))}">重新開啟互動反查 ›</a></p>'
            '<section class="lookup-card lookup-result"><div class="lookup-title">'
            f'<div><h3>{e(symbol)} {e(name)}</h3><time datetime="{e(days[0])}">{e(days[0])}</time></div>'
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
            + panel("holders", distribution(products, histories, days[0], symbol, holders, daily))
            + '<section data-v2-shared class="lookup-card"><h3>持股淨變動</h3>' + bars + compare_note + '</section>'
            + panel("changes", tracking + plot)
            + panel("managers", managers(products, histories, days, quotes, symbol, nav, daily))
            + '</div>' + end)
