"""Server-rendered ETF research panels and Shadow Fund views."""

from collections import Counter, defaultdict
from html import escape
from urllib.parse import urlencode
from statistics import stdev
from math import ceil, sqrt

from active_etf_charts import time_chart
from shadow_fund import DISCLAIMER, FUNDS, POLICY, VERSION
from shadow_fund_store import PAGE_SIZE

TABS = {"overview": "總覽", "positions": "成分股", "report": "操作日報", "performance": "績效",
        "ledger": "交易帳本", "strategy": "策略"}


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


def bars(allocation):
    parts = []
    for label, weight in sorted(allocation.items(), key=lambda row: -row[1]):
        progress = max(0, min(100, 100*weight))
        parts.append(f'<div class="sf-bar sf-reveal"><span>{h(label)}</span><b>{progress:.2f}%</b>'
                     f'<progress max="100" value="{progress:.5f}" aria-label="{h(label)}"></progress></div>')
    return "".join(parts) or '<p class="sf-subtle">沒有股票曝險。</p>'


def comparisons(model, fund):
    lines = defaultdict(dict)
    for row in model.get("series", []):
        values = lines[row["day"]]
        if row.get("cumulative") is not None:
            values[row["fund"]] = row["cumulative"]*100
        if row.get("benchmark") is not None:
            values["benchmark"] = 100*row["benchmark"]
    legend = [(code, title) for code, (title, _) in FUNDS.items() if not fund or code == fund]
    if any("benchmark" in row for row in lines.values()):
        legend.append(("benchmark", "0050 含息"))
    rows = [dict(values, day=day) for day, values in sorted(lines.items())]
    chart = time_chart(rows, legend, "成立以來累積報酬", "%")
    if not any("benchmark" in row for row in lines.values()):
        chart += '<p class="sf-subtle">0050 含息資料尚未齊全。</p>'
    return chart


WARMUP_SESSIONS = 10  # signals_by_stock 需要連續 10 個完整交易日


def warmup(model):
    """資料還沒累積滿 10 個完整交易日前，說明為什麼全是現金、還差幾天。"""
    streak = model.get("ready_streak")
    if streak is None or streak >= WARMUP_SESSIONS:
        return ""
    left = WARMUP_SESSIONS - streak
    return (f'<section class="sf-panel sf-warmup sf-reveal"><h2>資料累積中</h2>'
            f'<div class="sf-warmup-count"><strong>{streak}</strong><small>/ {WARMUP_SESSIONS} 個完整交易日</small></div>'
            f'<progress max="{WARMUP_SESSIONS}" value="{streak}" aria-label="資料累積進度"></progress>'
            f'<p>策略要有連續 {WARMUP_SESSIONS} 個交易日的完整 ETF 持股資料才開始評分建倉，'
            f'還差 <b>{left}</b> 個交易日。中間有一天資料不完整就重新累積；在這之前各基金都是 100% 現金。</p></section>')


def stamp(value):
    """把 ISO 時間轉成「12/18 19:01」。"""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(value)).strftime("%m/%d %H:%M")
    except ValueError:
        return str(value or "")


def batch_checks(coverage):
    expected, passed = coverage.get("expected"), coverage.get("comparable")
    actions = coverage.get("corporate_actions") or {}
    checks = []
    if expected and passed is not None:
        minimum = ceil(expected * POLICY["minimum_coverage"])
        checks.append(("ETF 持股比對", passed, expected, f"門檻 {minimum} 檔", passed >= minimum))
    if actions:
        count = sum(value is True for value in actions.values())
        checks.append(("公司行動報表", count, len(actions), "需全數核對", count == len(actions)))
    if not checks:
        return ""
    tiles = "".join(
        f'<div class="sf-check sf-reveal" data-pass="{int(ok)}">'
        f'<span>{name}</span><strong>{done} <small>/ {total}</small></strong>'
        f'<progress max="{total}" value="{done}" aria-label="{name}"></progress>'
        f'<small>{hint}</small></div>'
        for name, done, total, hint, ok in checks
    )
    return f'<div class="sf-check-grid">{tiles}</div>'


def fund_card(code, label, rule, row):
    value = row.get("cumulative")
    result = (f'<strong class="{tone(value)}">{pct(value)}</strong><small>成立以來</small>'
              if value is not None else f'<small>{"報酬待確認" if row else "尚未成立"}</small>')
    stats = ""
    if row:
        stats = (f'<footer><span>淨值 <b>{number(row.get("nav"),3)}</b></span>'
                 f'<span>現金 <b>{pct(row.get("cash_weight")).lstrip("+")}</b></span>'
                 f'<time>{h(row.get("day",""))}</time></footer>')
    return (f'<a class="sf-tile sf-reveal" data-code="{code}" data-app-nav="1" href="{href(view="shadow",fund=code)}">'
            f'<div><small>{code}</small><b>{h(label)}</b></div><div>{result}</div>'
            f'<p>{h(rule)}</p>{stats}</a>')


def batch_status(batch, latest):
    status = batch.get("status")
    label = {"completed": "日報已發布", "waiting": "等待資料確認", "incomplete": "未進行模擬成交",
             "expired": "已過交易截止，尚無結案紀錄"}
    stamp = " ".join(part for part in (batch.get("day"), batch.get("time")) if part)
    coverage = batch.get("coverage") or {}
    text = "等待首個有效交易日的盤後批次。"
    details = ""
    if status in {"waiting", "incomplete", "expired"}:
        published = any(row.get("day") == batch.get("day") for row in latest.values())
        if status == "expired":
            text = ("19:30 最後一輪沒有留下結案紀錄，可能是服務重新部署或資料庫連線中斷。"
                    "目前沒有當日成交或日報紀錄，以下為最後一次檢查的結果。")
        elif status == "waiting":
            text = "資料尚未達到成交門檻，達標後才會發布日報。"
            next_check = {"preflight": "19:00", "primary": "19:15", "retry": "19:30"}.get(coverage.get("slot"))
            if next_check:
                text += f"下一次排程檢查為 {next_check}。"
        else:
            text = "當日 0 筆模擬成交。" if published else "當日 0 筆模擬成交，未產出操作日報。"
        reasons = Counter((coverage.get("rejected") or {}).values())
        rows = [f'<li>{count} 檔 {h(reason)}</li>' for reason, count in reasons.most_common()]
        actions = coverage.get("corporate_actions") or {}
        action_labels = {"twse_ex": "上市除權息", "twse_reduction": "上市減資", "twse_split": "上市分割",
                         "tpex_ex": "上櫃除權息", "tpex_reduction": "上櫃減資", "tpex_par_value": "上櫃面額變更",
                         "tpex_split": "上櫃分割", "tpex_reverse_split": "上櫃反分割"}
        missing = [action_labels.get(key, key) for key, verified in actions.items() if verified is not True]
        if missing:
            rows.append(f'<li>未核對報表：{h("、".join(missing))}</li>')
        reason = coverage.get("close_skipped") or coverage.get("reason")
        if reason:
            rows.insert(0, f'<li>{h(reason)}</li>')
        if rows:
            details = f'<details><summary>查看原因</summary><ul>{"".join(rows)}</ul></details>'
    elif status == "completed":
        text = "可進入各基金的操作日報查看當日成交與淨值。"
    return (f'<aside class="sf-batch" data-status="{h(status or "pending")}" aria-label="盤後批次">'
            f'<div><span>最近盤後批次</span><time>{h(stamp)}</time></div>'
            f'<strong>{label.get(status, "尚無批次紀錄")}</strong><p>{text}</p>{batch_checks(coverage)}{details}</aside>')


def fund_ranking(latest):
    """五檔基金排成一張表：成立以來報酬由高到低，一檔一列，點了進基金頁。"""
    def key(item):
        value = latest.get(item[0], {}).get("cumulative")
        return (value is None, -(value or 0), item[0])
    rows = []
    for rank, (code, (label, _)) in enumerate(sorted(FUNDS.items(), key=key), 1):
        row = latest.get(code, {})
        value = row.get("cumulative")
        result = (f'<strong class="{tone(value)}">{pct(value)}</strong>' if value is not None
                  else f'<strong>{"待確認" if row else "未成立"}</strong>')
        cash = f'現金 {pct(row.get("cash_weight")).lstrip("+")}' if row.get("cash_weight") is not None else ""
        nav = f' · 淨值 {number(row.get("nav"), 3)}' if row.get("nav") is not None else ""
        rows.append(f'<a class="sf-rank-row sf-reveal" data-code="{code}" data-app-nav="1" '
                    f'href="{href(view="shadow", fund=code)}"><span class="sf-rank-no">{rank}</span>'
                    f'<span class="sf-rank-name"><b>{h(label)}</b><small>{code}{nav}</small></span>'
                    f'<span class="sf-rank-ret">{result}<small>{cash}</small></span>'
                    f'<span class="sf-rank-go" aria-hidden="true">›</span></a>')
    day = max((row.get("day", "") for row in latest.values()), default="")
    note = f'<small>成立以來報酬 · {h(day)}</small>' if day else '<small>成立以來報酬</small>'
    return (f'<section class="sf-panel sf-ranking"><h2>基金排行</h2>{note}'
            f'<div class="sf-rank-list">{"".join(rows)}</div></section>')


def quiet_note(model, what):
    """還沒有調倉或成交時，一句話說明原因，不放空表格。"""
    reason = ("資料還在累積，滿 10 個完整交易日才開始建倉；在那之前" if warmup(model)
              else "這段期間")
    return f'<p class="sf-subtle sf-quiet">{reason}沒有{what}。</p>'


def render_fund(models, fund, tab="overview", *, page=1, day=None, symbol=None, span="all", names=None):
    """One page with every tab rendered; the tab bar switches panels without a reload.

    Day, symbol and page only apply to the tab they were opened from.
    """
    head = render_lab(models[tab], fund, tab, span=span, names=names, part="head")
    panels = []
    for key in TABS:
        options = dict(page=page, day=day, symbol=symbol) if key == tab else {}
        content = render_lab(models[key], fund, key, span=span, names=names, part="content", **options)
        hidden = "" if key == tab else " hidden"
        panels.append(f'<div class="sf-tabpanel" id="sf-panel-{key}" role="tabpanel" '
                      f'aria-labelledby="sf-tab-{key}" data-sf-panel="{key}"{hidden}>{content}</div>')
    return head + "".join(panels) + "</section>"


def render_lab(model, fund=None, tab="overview", *, page=1, day=None, symbol=None, span="all", names=None,
               part="all"):
    names = names or {}
    latest = model.get("latest", {})
    batch = model.get("batch", {})
    selected = latest.get(fund, {})
    title, description = FUNDS[fund] if fund else ("影子基金", "五檔模擬策略 · 交易日 19:00 起核對")
    backlink = link("‹ 全部基金", view="shadow") if fund else ""
    fund_tag = f'<span>{h(fund)} · 影子基金</span>' if fund else ""
    head = (f'<section class="active-etf sf-lab">{backlink}<header class="sf-hero">{fund_tag}'
            f'<h1 style="color:#fff!important;-webkit-text-fill-color:#fff!important">{h(title)}</h1>'
            f'<p>{h(description)}</p></header>')
    status = f'{batch_status(batch, latest)}<aside class="sf-notice">{h(DISCLAIMER)}</aside>'
    body = ""

    def done():
        if part == "head":
            return head
        if part == "content":
            return body
        return head + body + "</section>"

    if not fund:
        head += status + warmup(model)
        total = sum(row["assets"] for row in latest.values())
        metrics = metric("已成立基金總資產", "NT$ " + number(total) if latest else "尚未成立")
        metrics += metric("初始模擬本金合計", "NT$ " + number(len(FUNDS)*POLICY["starting_cash"]))
        body += panel("基金總覽", f'<div class="sf-metrics">{metrics}</div>')
        body += fund_ranking(latest)
    else:
        if part == "all":
            head += status
        tabs = "".join(f'<a data-app-nav="1" data-sf-tab="{key}" id="sf-tab-{key}" '
                       f'aria-controls="sf-panel-{key}" aria-current="{"page" if key == tab else "false"}" '
                       f'class="{"is-on" if key == tab else ""}" '
                       f'href="{href(view="shadow",fund=fund,lab_tab=key)}">{label}</a>' for key, label in TABS.items())
        head += f'<nav class="sf-tabs" aria-label="基金內容">{tabs}</nav>'
        if part == "content" and tab == "overview":
            # 全分頁模式：批次狀態只放在總覽。
            body += status + warmup(model)
        if not selected:
            body += '<p class="sf-subtle">這檔基金尚未完成首個有效交易日批次。</p>'

    if not latest and tab in {"overview", "performance", "positions", "report", "ledger"}:
        return done()
    if tab in {"overview", "performance"}:
        if fund:
            value = selected.get("cumulative")
            returns = [row["daily"] for row in model.get("series", []) if row.get("daily") is not None]
            volatility = stdev(returns)*sqrt(252) if len(returns) >= 20 else None
            alpha = value-selected["benchmark"] if value is not None and selected.get("benchmark") is not None else None
            key_facts = "".join((metric("資產總值", number(selected.get("assets"))),
                                 metric("成立以來", pct(value), tone(value)),
                                 metric("今日報酬", pct(selected.get("daily")), tone(selected.get("daily"))),
                                 metric("現金比例", pct(selected.get("cash_weight")).lstrip("+"))))
            facts = "".join((metric("單位淨值", number(selected.get("nav"),3)),
                             metric("應收股利", number(selected.get("outstanding_cash"),2)),
                             metric("發放日待確認", number(selected.get("payment_unconfirmed"),2)),
                             metric("持有檔數", number(selected.get("positions"))),
                             metric("最大回撤", pct(selected.get("mdd")), tone(selected.get("mdd"))),
                             metric("已實現／未實現", number(selected.get("realized")) + "／" + number(selected.get("unrealized"))),
                             metric("累計交易成本", number(selected.get("costs"))),
                             metric("當日換手率", pct(selected.get("turnover")).lstrip("+")),
                             metric("年化波動率", pct(volatility).lstrip("+")),
                             metric("相對 0050", (f"{alpha*100:+.2f} pp" if alpha is not None else "—"),tone(alpha))))
            body += panel("基金概況", f'<div class="sf-metrics sf-key">{key_facts}</div>'
                          f'<details class="sf-more"><summary>更多數據</summary>'
                          f'<div class="sf-metrics">{facts}</div></details>')
        ranges = "".join(link(label, **({"fund": fund} if fund else {}), view="shadow", lab_tab=tab, lab_span=key)
                         for key,label in (("1m","1 月"),("3m","3 月"),("6m","6 月"),("all","成立以來")))
        body += panel("績效比較", f'<div class="sf-controls">{ranges}</div>{comparisons(model, fund)}')
        if fund and tab == "performance":
            charts = (("nav","基金淨值", "元"), ("drawdown","回撤", "%"),
                      ("cash_weight","現金比例", "%"), ("positions","持股檔數", "檔"))
            for key, label, unit in charts:
                values = [dict(day=row["day"], n=(row[key]*100 if unit=="%" else row[key])
                               if row.get(key) is not None and row.get("status") != "暫估淨值" else None)
                          for row in model.get("series", [])]
                if key=="nav":
                    for item, row in zip(values,model.get("series", [])):
                        item["benchmark"] = 10*(1+row["benchmark"]) if row.get("benchmark") is not None else None
                series = (("n",label),("benchmark","0050 含息（基期 10）")) if key=="nav" else (("n",label),)
                body += panel(label, time_chart(values, series, label, unit))
    if fund and tab == "positions" and not model.get("positions") and not symbol:
        body += warmup(model) or panel("成分股", '<p class="sf-subtle">目前 100% 現金，沒有持股。</p>')
    elif fund and tab == "positions":
        positions = model.get("positions", [])
        rows = []
        for row in positions[:PAGE_SIZE]:
            code = row["symbol"]
            source = row["decision"]
            rows.append((link(f'{code} {names.get(code,"")}',view="shadow",fund=fund,lab_tab=tab,lab_symbol=code),
                         number(row["qty"]), number(row["cost"]/row["qty"],2), number(row["value"]),
                         pct(row["weight"]).lstrip("+"), pct(source.get("target")).lstrip("+"),
                         number(source.get("score"),1), h(row["industry"]), number(row["unrealized"]),
                         number(source.get("turnover20")), pct(source.get("volatility")).lstrip("+")))
        body += panel("成分股與目標權重", list_table(("股票","股數","平均成本","市值","實際","目標","信念","產業","未實現","20 日均成交額","日波動"),rows)
                      + pages(page, positions, view="shadow", fund=fund, lab_tab=tab))
        body += panel("持股權重分布", bars({row["symbol"]:row["weight"] for row in positions[:PAGE_SIZE]}))
        body += panel("產業配置與現金", bars(dict(selected.get("industries", {}),
                      **({"現金":selected["cash_weight"]} if "cash_weight" in selected else {}))))
        if symbol:
            scores = [dict(day=date,n=score) for date, score in model.get("scores", [])]
            decision = next((row["decision"] for row in positions if row["symbol"]==symbol), {})
            details = "".join(metric({"raw_strength":"信念強度","volatility":"波動折減","liquidity":"流動性折減",
                                      "coverage":"證據覆蓋","concentration":"產業折減"}.get(key,key), number(value,3))
                              for key,value in decision.get("risk", {}).items())
            factors = decision.get("factors") or {}
            contributions = "".join(metric(key+" 貢獻分數",number(value,1)) for key,value in factors.items()
                                    if fund=="SF05")
            body += panel(f"{symbol} 信念歷史", time_chart(scores, (("n","信念評分"),), "信念評分", "分")
                          + f'<div class="sf-metrics">{details}{contributions}</div>')
    if fund and tab in {"report","ledger"}:
        report = model.get("report") or {}
        if tab=="report":
            report_day = report.get("day") or day
            reports = "".join(link("成立日",view="shadow",fund=fund,lab_tab=tab,lab_day=selected["founded"])
                              for _ in [0] if selected.get("founded"))
            reports += "".join(link(d,view="shadow",fund=fund,lab_tab=tab,lab_day=d) for d in model.get("days", []))
            facts = "".join(metric(label,value) for label,value in (
                ("今日報酬",pct(report.get("daily"))),("成立以來",pct(report.get("cumulative"))),
                ("淨值",number(report.get("nav"),3)),("資產",number(report.get("assets"))),
                ("現金比例",pct(report.get("cash_weight")).lstrip("+")),("成交筆數",number(report.get("fills")))))
            body += panel("每日操作日報", f'<details><summary>選擇日報日期</summary><div class="sf-controls">{reports}</div></details>'
                          f'<p>{h(report_day or "")} · {h(report.get("status","尚無日報"))} · {h(report.get("reason",""))}</p>'
                          f'<div class="sf-metrics">{facts}</div>'
                          f'<small class="sf-meta">更新 {h(stamp(report.get("updated")))} · 策略版本 {h(report.get("version",""))}</small>')
            decision_list = model.get("decisions", [])
            rows = [(h(row["symbol"]),pct(row["previous"]).lstrip("+"),pct(row["target"]).lstrip("+"),
                     pct(row["actual"]).lstrip("+"),number(row.get("score"),1),h(row.get("status","")),
                     h(row.get("reason",""))) for row in decision_list[:PAGE_SIZE]]
            if rows:
                body += panel("調倉決策｜公開持股推估", list_table(("股票","原權重","目標","實際","信念","結果","原因"),rows))
            if report.get("industries"):
                body += panel("當日產業配置", bars(report["industries"]))
        fills = model.get("fills", [])
        rows = [(h(row["day"]),h(row["symbol"]),h(row["action"]),number(row["qty"]),
                 number(row["price"],2),number(row["gross"]),number(row["fees"]+row["tax"]+row["slippage"],2),
                 h(row["id"])) for row in fills[:PAGE_SIZE]]
        if not rows and not model.get("decisions"):
            body += panel("調倉與成交" if tab == "report" else "模擬成交帳本", quiet_note(model, "調倉與成交"))
        else:
            body += panel("模擬成交帳本", list_table(("交易日","股票","操作","股數","當日收盤","成交額","費稅滑價","成交 ID"),rows)
                          + pages(page,max((fills,model.get("decisions",[])),key=len),view="shadow",fund=fund,
                                  lab_tab=tab,**({"lab_day":day} if day else {})))
        timeline = [row for row in fills[:PAGE_SIZE] if row["action"] in {"新增","出清"}]
        if timeline:
            body += panel("新增與出清時間軸", '<ol class="sf-timeline">' + "".join(
                f'<li class="sf-reveal"><b class="{tone(1 if row["action"]=="新增" else -1)}">{h(row["symbol"])} {h(row["action"])}</b><small>{h(row["day"])}</small></li>'
                for row in timeline) + "</ol>")
    if fund and tab == "strategy":
        body += panel(f"策略 {VERSION}", f'<p>{h(description)}</p><div class="sf-metrics">'
                      + metric("進場信念門檻", str(POLICY["entry"])) + metric("出清信念門檻", str(POLICY["exit"]))
                      + metric("現金保留因子", str(POLICY["cash_factor"])) + metric("調倉緩衝", "1 個百分點")
                      + '</div><p>信念強度按波動、流動性、揭露覆蓋及產業集中度調整。持股檔數與現金比例隨訊號變動。</p>'
                      '<p>初版硬性風險上限待確認：單股 8%、產業 30%。目前採動態風險折減。</p>'
                      '<p>一般基金在每週最後交易日調倉。領先布局基金可隨新訊號調整，所有基金每日檢查風險。</p>')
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
        content += panel("布局領先能力", f'<div class="sf-controls">{link("90 日",code=etf,leader_window=90)}'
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
