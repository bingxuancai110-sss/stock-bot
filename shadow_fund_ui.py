"""Server-rendered ETF research panels and Shadow Fund views."""

from collections import defaultdict
from html import escape
from urllib.parse import urlencode
from statistics import stdev
from math import sqrt

from active_etf_charts import time_chart
from shadow_fund import DISCLAIMER, FUNDS
from shadow_fund_figures import IDEAS, allocation_bar, allocation_ring, curve, figure, rules
from shadow_fund_store import PAGE_SIZE

TABS = {"overview": "總覽", "positions": "成分股", "report": "日報", "performance": "績效",
        "ledger": "帳本", "strategy": "規則"}


def h(value):
    return escape(str(value), quote=True)


def pct(value):
    return f"{value*100:+.2f}%" if value is not None else "—"


def number(value, decimals=0):
    return f"{value:,.{decimals}f}" if value is not None else "—"


def link(label, **params):
    url = "/web/active-etf?" + urlencode(params)
    return f'<a data-app-nav="1" href="{h(url)}">{h(label)}</a>'


def href(**params):
    return h("/web/active-etf?" + urlencode(params))


def panel(title, body):
    return f'<section class="sf-panel"><h2>{h(title)}</h2>{body}</section>'


def metric(label, value, tone=""):
    return f'<div class="sf-metric"><small>{h(label)}</small><strong class="{tone}">{h(value)}</strong></div>'


def tone(value):
    return "sf-up" if value and value > 0 else "sf-down" if value and value < 0 else ""


def list_table(headers, rows):
    heading = "".join(f"<th scope=\"col\">{h(cell)}</th>" for cell in headers)
    contents = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return (f'<div class="sf-scroll" tabindex="0" role="region" aria-label="資料表"><table><thead><tr>{heading}</tr></thead>'
            f'<tbody>{contents}</tbody></table></div>') if rows else '<p class="sf-subtle">目前沒有紀錄。</p>'


def pages(page, available, **params):
    links = []
    if page > 1:
        links.append(link("上一頁", **params, lab_page=page-1))
    if len(available) > PAGE_SIZE:
        links.append(link("下一頁", **params, lab_page=page+1))
    return '<div class="sf-controls">' + "".join(links) + "</div>" if links else ""


def comparisons(model, fund):
    lines = defaultdict(dict)
    for row in model.get("series", []):
        values = lines[row["day"]]
        if row.get("cumulative") is not None:
            values[row["fund"]] = row["cumulative"]*100
        if row.get("benchmark") is not None:
            values["benchmark"] = 100*row["benchmark"]
    legend = [(code, title.removesuffix("基金")) for code, (title, _) in FUNDS.items() if not fund or code == fund]
    if any("benchmark" in row for row in lines.values()):
        legend.append(("benchmark", "0050 含息"))
    rows = [dict(values, day=day) for day, values in sorted(lines.items())]
    chart = time_chart(rows, legend, "成立以來累積報酬", "%", digits=1)
    if not any("benchmark" in row for row in lines.values()):
        chart += '<p class="sfx-soft">0050 含息資料尚未齊全。</p>'
    return f'<div class="sfx-one {fund}">{chart}</div>' if fund else chart


WARMUP_SESSIONS = 10  # signals_by_stock 需要連續 10 個完整交易日


def short_day(value):
    return f"{int(value[5:7])}/{int(value[8:10])}" if value else ""


def progress(model):
    """已連續幾天資料完整、哪一天還在等補；滿 10 天後回傳 None。"""
    streak = model.get("ready_streak")
    if streak is None or streak >= WARMUP_SESSIONS:
        return None
    pending = model.get("ready_pending")
    if not streak and pending:
        return min(pending["streak"], WARMUP_SESSIONS - 1), pending["day"]
    return streak, None


def warmup(model):
    """資料還沒累積滿 10 個完整交易日前，說明為什麼全是現金、還差幾天。"""
    state = progress(model)
    if state is None:
        return ""
    done, pending = state
    left = WARMUP_SESSIONS - done
    marks = "".join(f'<i class="{"on" if index < done else "wait" if pending and index == done else ""}"></i>'
                    for index in range(WARMUP_SESSIONS))
    note = (f'{short_day(pending)} 的 ETF 資料還沒到齊，下個交易日收盤後補算。'
            if pending else "中間有一天資料不完整就重新累積。")
    return (f'<div class="sfx-wait"><h2>再 {left} 天資料齊了就開始買</h2>'
            f'<div class="sfx-days" role="img" aria-label="已完整 {done} 天，需要 {WARMUP_SESSIONS} 天">{marks}</div>'
            f'<p><b>{done}</b> / {WARMUP_SESSIONS} 個完整交易日</p><p>{note}在這之前都是現金。</p></div>')


def stamp(value):
    """把 ISO 時間轉成「12/18 19:01」。"""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(value)).strftime("%m/%d %H:%M")
    except ValueError:
        return str(value or "")


def batch_status(batch, brief=False):
    """給一般使用者看的一句話；盤後批次、覆蓋率與公司行動核對這些後台細節不顯示。"""
    status = batch.get("status")
    label = {"completed": "已更新", "waiting": "資料確認中", "incomplete": "沒有模擬成交",
             "expired": "還沒有結果"}.get(status, "尚無紀錄")
    text = {
        "completed": "",
        "waiting": "確認完成後會自動更新。",
        "incomplete": "資料還沒到齊，為了不失真，這一天不成交。",
        "expired": "下個交易日收盤後會再更新。",
    }.get(status, "每個交易日 19:00 起更新。")
    if brief:  # 上面的累積說明已經講過原因
        text = ""
    day = short_day(batch.get("day") or "")
    return (f'<div class="sfx-state" data-state="{h(status or "pending")}"><i></i>'
            f'<p><b>{(day + " ") if day else ""}{label}</b>{text}</p></div>')


def combined(series):
    """五檔基金平均起來的累積報酬，和 0050 同一段期間比。"""
    days = defaultdict(list)
    market = {}
    for row in series:
        if row.get("cumulative") is not None:
            days[row["day"]].append(row["cumulative"])
        if row.get("benchmark") is not None:
            market.setdefault(row["day"], row["benchmark"])
    ordered = sorted(days)
    return [sum(days[day]) / len(days[day]) for day in ordered], [market.get(day) for day in ordered]


def invested(row):
    """已經有部位才算開始操作；全部現金的基金還沒有績效可以比。"""
    weight = row.get("cash_weight")
    return row.get("cumulative") is not None and (weight is None or weight < 0.9995)


def top(model, fund):
    latest = model.get("latest", {})
    rows = [row for code, row in latest.items() if not fund or code == fund]
    title = FUNDS[fund][0] if fund else "五檔模擬基金"
    art = figure(fund) if fund else ""
    intro = f'<div class="sfx-name">{art}<div><h1>{h(title)}</h1><p>{h(IDEAS[fund][0] if fund else "照主動 ETF 經理人的動作，用五種方法模擬買賣")}</p></div></div>'
    body = ""
    if any(invested(row) for row in rows):
        mine, market = combined(model.get("series", []))
        returns = [row["cumulative"] for row in rows if row.get("cumulative") is not None]
        value = sum(returns) / len(returns)
        bench = next((row["benchmark"] for row in rows if row.get("benchmark") is not None), None)
        gap = round((value - bench) * 100, 1) if bench is not None else None
        head = (f'<em class="{tone(value)}">{pct(value)}</em>' if gap is None else "和 0050 平手" if not gap else
                f'<em class="{tone(gap)}">{"贏" if gap > 0 else "輸"} 0050 {abs(gap):.1f}%</em>')
        since = next((row["founded"] for row in rows if row.get("founded")), None)
        body = (f'<strong class="sfx-say">{head}</strong><div class="sfx-vs"><div><small><i class="me"></i>{"這檔" if fund else "五檔平均"}</small><b>{pct(value)}</b></div>'
                f'<div><small><i></i>0050 含息</small><b>{pct(bench)}</b></div></div>{curve(mine, market)}'
                + (f'<small class="sfx-since">從 {short_day(since)} 成立算起</small>' if since else ""))
    elif progress(model) is not None:
        body = warmup(model)
    elif latest:
        body = '<strong class="sfx-say">還沒買進</strong><small class="sfx-since">目前 100% 現金，等夠好的標的出現。</small>'
    return f'<header class="sfx-top">{intro}{body}{batch_status(model.get("batch", {}), brief="ready_pending" in model)}</header>'


def box(title, body, note=""):
    side = f"<small>{h(note)}</small>" if note else ""
    return f'<div class="sfx-box"><h2>{h(title)}{side}</h2>{body}</div>'


def nums(rows):
    return '<dl class="sfx-nums">' + "".join(
        f'<div><dt>{h(label)}</dt><dd class="{mood}">{h(value)}</dd></div>' for label, value, mood in rows) + "</dl>"


def fund_ranking(latest):
    """五檔基金一檔一列：看法小圖、報酬、錢放在哪；成立以來報酬由高到低。"""
    def key(item):
        row = latest.get(item[0], {})
        value = row.get("cumulative")
        return (not invested(row), value is None, -(value or 0), item[0])
    rows = []
    for code, (label, _) in sorted(FUNDS.items(), key=key):
        row = latest.get(code, {})
        value = row.get("cumulative")
        cash = row.get("cash_weight")
        result = (f'<strong class="{tone(value)}">{pct(value)}</strong>' if invested(row)
                  else f'<strong class="wait">{"還沒買" if row else "未成立"}</strong>')
        mix = words = ""
        if invested(row) and cash is not None:
            mix = allocation_bar(row.get("industries"), cash)
            words = f'<small class="mix">股票 {1 - cash:.0%}・現金 {cash:.0%}・{number(row.get("positions"))} 檔</small>'
        rows.append(f'<a class="sf-rank-row sf-reveal {code}" data-code="{code}" data-app-nav="1" '
                    f'href="{href(view="shadow", fund=code)}">{figure(code)}'
                    f'<span class="nm"><b>{h(label.removesuffix("基金"))}</b><small>{h(IDEAS[code][0])}</small></span>'
                    f'<span class="rt">{result}</span><span class="go" aria-hidden="true"></span>{mix}{words}</a>')
    day = max((row.get("day", "") for row in latest.values()), default="")
    return box("五檔基金", f'<div class="sfx-funds">{"".join(rows)}</div>', f"成立以來・{short_day(day)} 收盤" if day else "")


def quiet_note(model, what):
    """還沒有調倉或成交時，一句話說明原因，不放空表格。"""
    reason = "資料還在累積，滿 10 個完整交易日才開始建倉；在那之前" if progress(model) else "這段期間"
    return f'<p class="sfx-soft sf-quiet">{reason}沒有{what}。</p>'


def spans(fund, tab, span):
    return '<div class="sfx-spans">' + "".join(
        f'<a data-app-nav="1" aria-current="{"true" if key == span else "false"}" href="'
        + href(**({"fund": fund} if fund else {}), view="shadow", lab_tab=tab, lab_span=key) + f'">{label}</a>'
        for key, label in (("1m", "1 月"), ("3m", "3 月"), ("6m", "6 月"), ("all", "全部"))) + "</div>"


def holding_row(row, fund, names, widest):
    """一檔持股：權重長條上的直線是目標權重，點開看其他數字。"""
    code, source = row["symbol"], row["decision"]
    gain = row["unrealized"] / row["cost"] if row.get("cost") else None
    target = source.get("target")
    mark = f'<u style="left:{min(100, target / widest * 100):.1f}%"></u>' if target else ""
    more = nums((("股數", number(row["qty"]), ""), ("平均成本", number(row["cost"] / row["qty"], 2), ""),
                 ("市值", number(row["value"]), ""), ("未實現損益", number(row["unrealized"]), tone(row["unrealized"])),
                 ("目標權重", pct(target).lstrip("+"), ""), ("信念分數", number(source.get("score"), 1), "")))
    return (f'<details class="sfx-hold"><summary><span class="nm"><b>{h(names.get(code) or code)}</b><small>{h(code)}・{h(row["industry"])}</small></span>'
            f'<span class="rt"><strong>{row["weight"]:.1%}</strong><small class="{tone(gain)}">{pct(gain)}</small></span>'
            f'<span class="wt"><i style="width:{min(100, row["weight"] / widest * 100):.1f}%"></i>{mark}</span></summary>{more}'
            + link("看信念分數走勢", view="shadow", fund=fund, lab_tab="positions", lab_symbol=code) + "</details>")


def trade_rows(fills, names, *, dated):
    rows = []
    for row in fills:
        buy = row["action"] in {"新增", "加碼"}
        cost = row["fees"] + row["tax"] + row["slippage"]
        code = row["symbol"]
        rows.append(f'<li><i class="{"b" if buy else "s"}">{h(row["action"])}</i>'
                    f'<span class="nm"><b>{h(names.get(code) or code)}</b><small>{(short_day(row["day"]) + "・") if dated else ""}{number(row["qty"])} 股・{number(row["price"], 0 if row["price"] >= 1000 else 2)} 元</small></span>'
                    f'<span class="rt"><strong>{number(row["gross"])}</strong><small>費用 {number(cost)}</small></span></li>')
    return f'<ul class="sfx-log">{"".join(rows)}</ul>'


# 帳本裡的狀態用白話講。
PLAIN = {
    "非定期調倉日": "不是調整日，不動", "未達調倉緩衝": "差不到 1 個百分點，不動", "持股已符合目標": "張數剛好，不動",
    "現金、成交量上限或最小交易單位限制": "錢不夠買一張，或成交量不夠", "停牌、漲跌停或成交條件未確認": "停牌或漲跌停，沒成交",
    "依策略、緩衝與成交限制檢查": "", "ETF 訊號資料不足": "ETF 資料還沒到齊",
}


def plain(text):
    return PLAIN.get(text, text or "")


def decision_rows(decisions, names):
    rows = []
    for row in decisions:
        code = row["symbol"]
        before, after = (pct(row[key]).lstrip("+") for key in ("previous", "actual"))
        score = f'信念 {row["score"]:.0f}・' if row.get("score") is not None else ""
        rows.append(f'<li><span class="nm"><b>{h(names.get(code) or code)}</b><small>{score}{h(plain(row.get("status")))}</small></span>'
                    f'<span class="rt"><strong>{after}</strong><small>原本 {before}</small></span></li>')
    return f'<ul class="sfx-log plain">{"".join(rows)}</ul>'


def render_fund(models, fund, tab="overview", *, page=1, day=None, symbol=None, span="all", names=None):
    """One page with every tab rendered; the tab bar switches panels without a reload.

    Day, symbol and page only apply to the tab they were opened from.
    """
    head = render_lab(models["overview"], fund, tab, span=span, names=names, part="head")
    panels = []
    for key in TABS:
        options = dict(page=page, day=day, symbol=symbol) if key == tab else {}
        content = render_lab(models[key], fund, key, span=span, names=names, part="content", **options)
        hidden = "" if key == tab else " hidden"
        panels.append(f'<div class="sf-tabpanel" id="sf-panel-{key}" role="tabpanel" '
                      f'aria-labelledby="sf-tab-{key}" data-sf-panel="{key}"{hidden}>{content}</div>')
    return head + "".join(panels) + "</div>"


def render_lab(model, fund=None, tab="overview", *, page=1, day=None, symbol=None, span="all", names=None,
               part="all"):
    names = names or {}
    latest = model.get("latest", {})
    selected = latest.get(fund, {})
    head = '<div class="sf-lab">'
    if fund:
        head += f'<div class="sfx-back">{link("‹ 全部基金", view="shadow")}</div>'
    head += top(model, fund)
    note = f'<p class="sfx-foot">{h(DISCLAIMER)}</p>'
    body = ""

    if fund:
        tabs = "".join(f'<a data-app-nav="1" data-sf-tab="{key}" id="sf-tab-{key}" '
                       f'aria-controls="sf-panel-{key}" aria-current="{"page" if key == tab else "false"}" '
                       f'class="{"is-on" if key == tab else ""}" '
                       f'href="{href(view="shadow",fund=fund,lab_tab=key)}">{label}</a>' for key, label in TABS.items())
        head += f'<nav class="sf-tabs" aria-label="基金內容">{tabs}</nav>'

    def done():
        if part == "head":
            return head
        if part == "content":
            return body
        return head + body + "</div>"

    if part == "head":
        return head
    if fund and tab == "strategy":
        body += rules(fund) + note
        return done()
    if not fund:
        body += fund_ranking(latest)
        if any(invested(row) for row in latest.values()):
            body += box("走勢比較", spans(fund, tab, span) + comparisons(model, fund))
        body += rules() + note
        return done()
    if not selected:
        body += box("還沒成立", '<p class="sfx-soft">這檔基金尚未完成首個有效交易日批次。</p>')
        return done()

    if tab == "overview":
        cash = selected.get("cash_weight")
        body += box("錢放在哪", allocation_ring(selected.get("industries"), cash, selected.get("positions"))
                    if cash is not None else '<p class="sfx-soft">配置待確認。</p>', short_day(selected.get("day")) + " 收盤")
        returns = [row["daily"] for row in model.get("series", []) if row.get("daily") is not None]
        volatility = stdev(returns)*sqrt(252) if len(returns) >= 20 else None
        main = nums((("資產總值", number(selected.get("assets")), ""),
                     ("今日報酬", pct(selected.get("daily")), tone(selected.get("daily"))),
                     ("單位淨值", number(selected.get("nav"), 3), ""),
                     ("最深跌幅", pct(selected.get("mdd")), tone(selected.get("mdd")))))
        more = nums((("已實現損益", number(selected.get("realized")), tone(selected.get("realized"))),
                     ("未實現損益", number(selected.get("unrealized")), tone(selected.get("unrealized"))),
                     ("累計交易成本", number(selected.get("costs")), ""),
                     ("當日換手率", pct(selected.get("turnover")).lstrip("+"), ""),
                     ("年化波動率", pct(volatility).lstrip("+"), ""),
                     ("應收股利", number(selected.get("outstanding_cash")), ""),
                     ("發放日待確認", number(selected.get("payment_unconfirmed")), "")))
        body += box("重點數字", f'{main}<details class="sfx-more"><summary>更多數據</summary>{more}</details>')
        body += note
    if tab == "performance":
        body += box("和 0050 比", spans(fund, tab, span) + comparisons(model, fund))
        charts = (("nav","基金淨值", "元", 2), ("drawdown","從高點回落", "%", 1),
                  ("cash_weight","現金比例", "%", 0), ("positions","持股檔數", "檔", 0))
        for key, label, unit, digits in charts:
            values = [dict(day=row["day"], n=(row[key]*100 if unit=="%" else row[key])
                           if row.get(key) is not None and row.get("status") != "暫估淨值" else None)
                      for row in model.get("series", [])]
            body += box(label, f'<div class="sfx-one {fund}">' + time_chart(values, (("n", label),), label, unit, digits=digits) + "</div>", unit)
    if tab == "positions":
        positions = model.get("positions", [])
        if not positions:
            body += box("成分股", quiet_note(model, "持股") if progress(model) else '<p class="sfx-soft">目前 100% 現金，沒有持股。</p>')
        else:
            if symbol:
                scores = [dict(day=date,n=score) for date, score in model.get("scores", [])]
                decision = next((row["decision"] for row in positions if row["symbol"]==symbol), {})
                labels = {"raw_strength":"信念強度","volatility":"波動折減","liquidity":"流動性折減",
                          "coverage":"證據覆蓋","concentration":"產業折減"}
                details = [(labels[key], number(value,3), "") for key,value in decision.get("risk", {}).items() if key in labels]
                if fund == "SF05":
                    details += [(FUNDS[key][0].removesuffix("基金") if key in FUNDS else "BOT 五因子", number(value,1) + " 分", "")
                                for key,value in (decision.get("factors") or {}).items()]
                body += box(f"{names.get(symbol) or symbol} 信念分數", time_chart(scores, (("n","信念分數"),), "信念分數", "分", digits=0) + nums(details))
            shown = positions[:PAGE_SIZE]
            widest = max(max(row["weight"], row["decision"].get("target") or 0) for row in shown) or 1
            body += box("成分股", '<p class="sfx-soft key"><i></i>現在權重<u></u>目標權重</p>'
                        + "".join(holding_row(row, fund, names, widest) for row in shown)
                        + pages(page, positions, view="shadow", fund=fund, lab_tab=tab),
                        f'{number(selected.get("positions"))} 檔')
    if tab in {"report","ledger"}:
        fills = model.get("fills", [])
        decisions = model.get("decisions", [])
        if tab=="report":
            report = model.get("report") or {}
            report_day = report.get("day") or day or ""
            others = "".join(link(short_day(d),view="shadow",fund=fund,lab_tab=tab,lab_day=d) for d in model.get("days", []))
            picker = f'<details class="sfx-more"><summary>看其他天</summary><div class="sfx-dates">{others}</div></details>' if others else ""
            facts = nums((("今日報酬",pct(report.get("daily")),tone(report.get("daily"))),
                          ("成立以來",pct(report.get("cumulative")),tone(report.get("cumulative"))),
                          ("資產",number(report.get("assets")),""),
                          ("現金比例",pct(report.get("cash_weight")).lstrip("+"),""))) if report else ""
            updated = f'更新 {stamp(report.get("updated"))}' if report.get("updated") else ""
            body += box(f"{short_day(report_day)} 日報" if report_day else "操作日報",
                        f'<p class="sfx-soft">{h("・".join(filter(None, (report.get("status", "尚無日報"), plain(report.get("reason"))))))}</p>'
                        f'{facts}{picker}', updated)
        if not fills and not decisions:
            body += box("買賣" if tab == "report" else "模擬成交帳本", quiet_note(model, "調倉與成交"))
        else:
            if fills:
                body += box("當天買賣" if tab == "report" else "模擬成交帳本",
                            trade_rows(fills[:PAGE_SIZE], names, dated=tab == "ledger")
                            + (pages(page, fills, view="shadow", fund=fund, lab_tab=tab) if tab == "ledger" else ""))
            if decisions:
                body += box("每檔的決定", decision_rows(decisions[:PAGE_SIZE], names)
                            + pages(page, max((fills, decisions), key=len), view="shadow", fund=fund, lab_tab=tab,
                                    **({"lab_day": day} if day else {})), "右邊是調整後的權重")
    return done()


def render_leader(model, *, etf=None, symbol=None, window=90, signals=False, page=1):
    rows = model.get("episodes", [])
    data = model.get("metrics", {})
    start = '<section class="sf-research">'
    note = '<p class="sf-subtle">事件依公開持股的觀測日期排序。主動增減持為扣除基金申贖及公司行動後的推估。</p>'
    content = ""
    if etf:
        row = data.get(etf, {})
        bits = "".join(metric(name, value) for name,value in (
            ("領先布局指數", number(row.get("score"),1)),("歷史率先布局次數",number(row.get("leaders"))),
            ("成熟事件",number(row.get("samples"))),("平均領先交易日",number(row.get("lead_days"),1)),
            ("10 日擴散率",number(row.get("expansion"),1)+("%" if row.get("expansion") is not None else ""))))
        for horizon in (5,10,20):
            result = row.get("excess",{}).get(str(horizon),{})
            value = result.get("mean")
            bits += metric(f"{horizon} 日超額／樣本", (f"{value:+.2f} pp" if value is not None else "—")+f"／{result.get('n',0)}")
        sectors = "、".join(f"{name} {count} 次" for name,count in row.get("industries",[]))
        stocks = "、".join(f"{name} {count} 次" for name,count in row.get("stocks",[]))
        ready = row.get("samples") or row.get("score") is not None
        content += panel("布局領先能力", '<p>資料累積中，有足夠的布局事件後才會出現。</p>' if not ready else f'<div class="sf-controls">{link("90 日",code=etf,leader_window=90)}'
                         f'{link("180 日",code=etf,leader_window=180)}</div><div class="sf-metrics">{bits}</div>'
                         f'<p>常見領先產業 {h(sectors or "樣本不足")}<br>常見領先個股 {h(stocks or "樣本不足")}</p>')
    if signals and data:
        ranked = sorted(((code,row) for code,row in data.items() if row.get("score") is not None),
                        key=lambda pair: (-pair[1]["score"],pair[0]))
        content += panel("ETF 領先者排行榜", list_table(("ETF","領先指數","成熟事件"),
                         [(link(code,code=code),number(row["score"],1),number(row["samples"])) for code,row in ranked]))
    list_elems = []
    for row in rows[:PAGE_SIZE]:
        members = row["members"]
        first = "、".join(entry["etf"] for entry in members if entry["lag"]==0)
        sequence = " · ".join(f'{entry["day"][5:]} {entry["etf"]}' for entry in members)
        label = ("首次布局" if row["day"]==model.get("day") else "共識擴散") if signals else f'參與 {len(members)} 檔'
        target = link(row["symbol"],view="lookup",q=row["symbol"]) if not symbol else h(symbol)
        list_elems.append(f'<li><b>{target} · {h(label)}</b><small>{h(row["day"])} 首位 {h(first)}</small>'
                          f'<p>{h(sequence)}</p></li>')
    observed = model.get("observations", [])
    if symbol and observed:
        def evidence_label(row):
            return f'{row["bps"]:+.2f} bp' if row["bps"] is not None else "待核對"
        list_elems.extend(f'<li><b>{h(row["etf"])} · {h(row["status"])}</b>'
                          f'<small>{h(row["day"])} · 公開股數變化 {row["raw"]:+,.0f} 股</small>'
                          f'<p>主動調倉推估 {evidence_label(row)} · 公開持股權重 {h(row.get("weight"))}%</p></li>'
                          for row in observed[:PAGE_SIZE])
    params = {"code":etf,"leader_window":window} if etf else {"view":"lookup","q":symbol}
    pager = pages(page,max((rows,observed),key=len),**params) if not signals else ""
    title = "今日布局與共識擴散" if signals else "ETF 布局時間軸" if symbol else "歷史布局事件"
    content += panel(title, note + ('<ol class="sf-timeline">' + "".join(list_elems) + "</ol>"
                     if list_elems else '<p class="sf-subtle">目前沒有可發布的事件。</p>') + pager)
    return start + content + "</section>"
