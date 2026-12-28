"""主動 ETF 操作日報：清單頁和單檔基金「操作日報」分頁共用的畫面。"""

from active_etf_tracker import e, format_value, holding_changes, money, report_entries, signed, url

# 狀態、樣式、算買進還是賣出
KINDS = (("新增", "new", True), ("加碼", "add", True), ("減碼", "cut", False), ("移除", "out", False))
STYLE = {label: style for label, style, _ in KINDS}
BUYS = {label for label, _, buy in KINDS if buy}
NOTE = "買賣大小是用持股變動和權重估算，約佔基金的比例。變動也可能來自申購贖回或公司行動。"


def trade_size(row):
    """這筆買賣約佔基金多少百分比：買進看買後權重裡新買的部分，賣出看賣前權重裡賣掉的部分。"""
    weight, change, pct = row["weight"], row["weight_diff"], row["pct"]
    if weight is None:
        return None
    if row["status"] in BUYS:
        return weight if pct is None else weight * pct / (100 + pct)
    return None if change is None or pct is None else (weight - change) * -pct / 100


def tally(changes):
    counts = dict.fromkeys(STYLE, 0)
    for row in changes:
        counts[row["status"]] += 1
    return counts


def mix_bar(counts, widest=None):
    """各類筆數的比例長條；給 widest 時，長度也代表總筆數多寡。"""
    width = f' style="width:{max(8, sum(counts.values()) / widest * 100):.1f}%"' if widest else ""
    parts = "".join(f'<i class="{STYLE[label]}" style="flex:{count}"></i>' for label, count in counts.items() if count)
    return f'<span class="dr-mix" aria-hidden="true"{width}>{parts}</span>'


def mix_text(counts):
    return "".join(f'<span class="{STYLE[label]}">{label} {count}</span>' for label, count in counts.items() if count)


def biggest(changes):
    """買最多和賣最多各一檔，給清單那一列用。"""
    def pick(buy):
        rows = [row for row in changes if (row["status"] in BUYS) == buy and trade_size(row)]
        return max(rows, key=trade_size)["name"] if rows else None

    bought, sold = pick(True), pick(False)
    return "・".join(filter(None, (bought and f"買最多 {bought}", sold and f"賣最多 {sold}")))


def filters(changes, comparable=True):
    counts = tally(changes)
    return '<div class="dr-pick" role="group" aria-label="只看一種異動">' + "".join(
        f'<button type="button" class="{style}" data-etf-change-button="{label}" aria-pressed="false"'
        f'{"" if counts[label] else " disabled"}><b>{counts[label] if comparable else "—"}</b><small>{label}</small></button>'
        for label, style, _ in KINDS) + "</div>"


def change_rows(changes, bonded, empty=""):
    if not changes:
        return f'<p class="sfx-soft">{e(empty)}</p>'
    order = {label: index for index, label in enumerate(STYLE)}
    sizes = {row["code"]: trade_size(row) or 0 for row in changes}
    widest = max(sizes.values()) or 1
    unit, scale = ("面額", 1) if bonded else ("張", 1000)
    rows = []
    for row in sorted(changes, key=lambda item: (order[item["status"]], -sizes[item["code"]], item["code"])):
        quantity = f'{row["delta"] / scale:+,.3f}'.rstrip("0").rstrip(".")
        quantity = f"{unit} {quantity}" if bonded else f"{quantity} {unit}"
        # 新增一定是從零開始、移除一定是全部，幅度不用再寫一次。
        extent = f' <span>{signed(row["pct"])}</span>' if row["status"] in ("加碼", "減碼") else ""
        weight = "—" if row["weight"] is None else f'{row["weight"]:.2f}%'
        moved = "" if row["weight_diff"] is None else f'<small>權重 {signed(row["weight_diff"])}</small>'
        rows.append(
            f'<li class="{STYLE[row["status"]]}" data-etf-change="{e(row["status"])}"><i>{e(row["status"])}</i>'
            f'<span class="nm"><b>{e(row["name"])} <small>{e(row["display_code"])}</small></b><small><span>{quantity}</span>{extent}</small></span>'
            f'<span class="rt"><strong>{weight}</strong>{moved}</span>'
            f'<span class="wt" aria-hidden="true"><i style="width:{sizes[row["code"]] / widest * 100:.1f}%"></i></span></li>')
    return ('<p class="sfx-soft dr-key"><span><i></i>這次買賣的大小</span><span>右邊是目前權重</span></p>'
            f'<ul class="dr-rows">{"".join(rows)}</ul>')


def fund_numbers(data, code, day, previous_day, *, official_size=None, previous_official_size=None):
    points = {row["day"]: row for row in data.get("history", {}).get(code, [])}
    nav = points.get(day, {})
    quote = data.get("quotes", {}).get(code, {})
    close = quote.get("close") if quote.get("day") == day else nav.get("close")
    official = official_size is not None
    size = official_size if official else nav.get("size")
    before = previous_official_size if official else points.get(previous_day, {}).get("size")
    change = f"較前期 {signed((size / before - 1) * 100)}" if size is not None and before else ""
    return ('<dl class="sfx-nums dr-nums">'
            f'<div><dt>{"基金規模" if official else "基金規模估算"}</dt><dd>{money(size)}</dd><dd class="sub">{change}</dd></div>'
            f'<div><dt>收盤折溢價</dt><dd>{signed(nav.get("premium"))}</dd>'
            f'<dd class="sub">收盤 {format_value(close)}・淨值 {format_value(nav.get("nav"))}</dd></div></dl>')


def slash(day):
    return f"{int(day[5:7])}/{int(day[8:10])}" if day else "—"


def render_reports(data, disclosures, holdings_day, previous_day):
    """清單頁：每檔基金一列，點開看買賣了什麼。"""
    products = data.get("products") or {}
    reports = []
    for code, _ in report_entries(products, disclosures):
        audit = disclosures[code]
        current, prior = audit.get("current_rows"), audit.get("prior_rows")
        changes = holding_changes({"rows": prior}, {"rows": current}) if prior and current else []
        if changes:
            reports.append((code, changes, audit.get("unit") == "face_value"))
    total = tally(row for _, changes, _ in reports for row in changes)
    buys = sum(count for label, count in total.items() if label in BUYS)
    sells = sum(total.values()) - buys
    local = [code for code, item in products.items() if item.get("kind") == "台股"]
    published = sum(bool(disclosures.get(code, {}).get("current")) for code in local)
    waiting = len(local) - published

    top = ('<header class="sfx-top"><div class="sfx-name"><div><h1>操作日報</h1>'
           f'<p>{slash(holdings_day)} 持股和 {slash(previous_day)} 比，經理人買賣了什麼</p></div></div>')
    if reports:
        top += (f'<strong class="sfx-say">{len(reports)} 檔基金有動作</strong>'
                f'<div class="dr-total"><span class="add">買進 <b>{buys}</b> 筆</span><span class="cut">賣出 <b>{sells}</b> 筆</span></div>'
                + mix_bar(total) + f'<p class="dr-mixtext">{mix_text(total)}</p>')
    else:
        top += '<strong class="sfx-say">還沒有異動</strong>'
    if local:
        state = f"還有 {waiting} 檔沒公布或沒更新" if waiting else "全部到齊"
        top += (f'<div class="sfx-state" data-state="{"incomplete" if waiting else "completed"}"><i></i>'
                f'<p><b>台股型 {published}／{len(local)} 檔已公布</b>{state}</p></div>')
    top += "</header>"

    widest = max((len(changes) for _, changes, _ in reports), default=1)
    rows = []
    for code, changes, bonded in reports:
        counts = tally(changes)
        rows.append(
            '<details class="dr-fund"><summary>'
            f'<span class="nm"><b>{e(products[code]["name"])}</b><small>{e(code)}</small></span>'
            f'<span class="rt"><strong>{len(changes)} 筆</strong></span><i class="go" aria-hidden="true"></i>'
            f'{mix_bar(counts, widest)}<span class="dr-mixtext">{mix_text(counts)}</span>'
            f'<small class="dr-most">{e(biggest(changes))}</small></summary>'
            f'<div class="etf-inline-report">{fund_numbers(data, code, holdings_day, previous_day)}'
            f'{filters(changes)}{change_rows(changes, bonded)}'
            f'<a data-app-nav="1" href="{e(url(code, tab="daily", report_day=holdings_day))}">看這檔基金的完整日報</a></div></details>')
    body = "".join(rows) or '<p class="sfx-soft">這一期還沒有可以比對的持股異動。投信公布後會自動更新。</p>'
    return ('<div class="active-etf sf-lab dr-page">'
            '<div class="sfx-back"><a data-app-nav="1" href="/web/active-etf">‹ ETF 雷達</a></div>'
            f'{top}<div class="sfx-box"><h2>各檔基金<small>動作多的排前面</small></h2><div class="dr-list">{body}</div></div>'
            f'<p class="sfx-foot">{NOTE}</p></div>')


def render_fund_report(data, code, day, previous_day, changes, *, comparable, bonded, disclosure,
                       official_size=None, previous_official_size=None):
    """單檔基金的「操作日報」分頁。"""
    quantity = "持債面額" if bonded else "持股股數"
    empty = f"兩期的{quantity}一樣，沒有買賣。" if comparable else "當期或上一個交易日的持股還沒到齊，暫時不能比對。"
    period = f"{slash(previous_day)} 到 {slash(day)}" if day and previous_day else "等待持股揭露"
    counts = tally(changes)
    head = (mix_bar(counts) + (f'<p class="dr-most">{e(biggest(changes))}</p>' if biggest(changes) else "")) if changes else ""
    return ('<div class="sf-lab dr-page"><div class="etf-report sfx-box">'
            f'<h2>{f"{len(changes)} 筆異動" if comparable else "待比對"}<small>{period}</small></h2>{head}'
            f'{filters(changes, comparable)}{change_rows(changes, bonded, empty)}</div>'
            '<div class="sfx-box"><h2>基金</h2>'
            + fund_numbers(data, code, day, previous_day, official_size=official_size,
                           previous_official_size=previous_official_size)
            + f'{disclosure}</div><p class="sfx-foot">比對投信兩期公布的{quantity}。{NOTE}</p></div>')
