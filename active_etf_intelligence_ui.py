"""ETF research views on the existing active-ETF shell."""

from urllib.parse import urlencode
from xml.sax.saxutils import escape

from active_etf_charts import chart_tone, time_chart
from active_etf_intelligence import compare_funds, divergence, forecast_research, lifecycle, walk_forward_baseline
from notification_center import ETF_NOTICE_URL


VIEWS = {
    "cost": "自主成本帳本", "dna": "經理人操作指紋", "anomaly": "異常行為偵測",
    "cycle": "ETF 信念週期", "divergence": "經理人分歧", "forecast": "下一步推演",
}


def e(value):
    return escape(str(value if value is not None else ""), {'"': "&quot;", "'": "&#x27;"})


def link(view, fund="", symbol="", **extra):
    return "/web/active-etf?" + urlencode({"view": "research", "research": view,
                                          "fund": fund, "symbol": symbol, **extra})


def research_links(choices, fund="", symbol="", back=""):
    return '<div class="etfi-links">' + "".join(
        f'<a data-app-nav="1" data-haptic="none" href="{e(link(view, fund, symbol, back=back))}">{e(VIEWS[view])}<span aria-hidden="true">›</span></a>'
        for view in choices) + '</div>'


def detail_research_links(fund, snapshot):
    items = (("dna", "操作指紋", "歷史配置風格"),
             ("anomaly", "異常偵測", "異常事件與原因"),
             ("forecast", "下一步推演", "模型驗證進度"))
    cards = "".join(
        f'<a data-app-nav="1" data-haptic="none" href="{e(link(view, fund))}">'
        f'<strong>{title}</strong><small>{description}</small><span aria-hidden="true">›</span></a>'
        for view, title, description in items
    )
    status = "資料至 " + snapshot["basis"] if snapshot.get("basis") else "首輪研究資料待同步"
    return (f'<section class="etfi-entry etfi-detail-entry"><header><h3>經理人情報</h3>'
            f'<small>{e(status)}</small></header><div class="etfi-detail-links">{cards}</div></section>')


def value(amount, unit="", decimals=2):
    return "—" if amount is None else f"{amount:,.{decimals}f}{unit}"


def metric(label, value_text, direction=None):
    tone = " etfi-up" if direction is not None and direction > 0 else " etfi-down" if direction is not None and direction < 0 else ""
    return f'<div class="etfi-metric"><span>{e(label)}</span><strong class="{tone.strip()}">{e(value_text)}</strong></div>'


def card(title, contents):
    return f'<section class="etfi-card"><h3>{e(title)}</h3>{contents}</section>'


def grid(*items):
    return f'<div class="etfi-grid">{"".join(items)}</div>'


def note(message):
    return f'<p class="etfi-note">{e(message)}</p>'


def list_rows(items):
    return '<ul class="etfi-list">' + "".join(
        f'<li><div><strong>{e(title)}</strong><small>{e(detail)}</small></div><b>{e(total)}</b></li>'
        for title, detail, total in items) + '</ul>'


def event_rows(items, cap=5):
    items = list(items)
    more = (f'<details class="etfi-more"><summary>其餘 {len(items) - cap} 筆</summary>'
            f'{list_rows(items[cap:])}</details>' if len(items) > cap else "")
    return list_rows(items[:cap]) + more


def selector(view, products, fund, symbols, symbol, window, back):
    funds = "".join(f'<option value="{e(code)}"{" selected" if code == fund else ""}>{e(code)} {e(item.get("name"))}</option>'
                    for code, item in sorted(products.items()))
    stocks = "".join(f'<option value="{e(code)}">{e(name)}</option>' for code, name in sorted(symbols.items()))
    return (f'<form class="etfi-filters" method="get" action="/web/active-etf">'
            f'<input type="hidden" name="view" value="research"><input type="hidden" name="research" value="{e(view)}">'
            f'<input type="hidden" name="window" value="{e(window)}"><input type="hidden" name="back" value="{e(back)}">'
            f'<label>主動 ETF<select name="fund">{funds}</select></label>'
            f'<label>成分股<input name="symbol" list="etfi-stocks" value="{e(symbol)}" placeholder="輸入股票代號">'
            f'<datalist id="etfi-stocks">{stocks}</datalist></label><button type="submit" data-haptic="none">查詢</button></form>')


def cost_view(ledger, comparison, title, window):
    if not ledger:
        return card("持股成本", note("尚無這組 ETF 與個股的完整持股資料。"))
    item = ledger["current"]
    total, tracked, unpriced = item["shares"], item["tracked"], item["unpriced"]
    coverage = item["coverage"] or 0
    unpriced_pct = unpriced / total * 100 if total else 0
    ring = (f'<div class="etfi-ring" aria-hidden="true" style="--known:{coverage:.4f}%;--unpriced:{coverage + unpriced_pct:.4f}%">'
            f'<div><strong>{value(item["coverage"], "%", 1)}</strong><span>可估成本</span></div></div>')
    events = [row for row in reversed(ledger["timeline"]) if row["event"] != "無異動"]
    view_rows = ledger["timeline"][-window:] if window else ledger["timeline"]
    distance = ((item["close"] / item["average"] - 1) * 100
                if item["average"] and item["close"] else None)
    difference = item["close"] - item["average"] if distance is not None else None
    if difference is None:
        chart_summary = "需要同日收盤價與可估成本，才能比較差距。"
    elif difference == 0:
        chart_summary = "收盤價與可估部位的每股成本相同。"
    else:
        direction = "高於" if difference > 0 else "低於"
        chart_summary = f'收盤價{direction}可估成本 {abs(difference):,.2f} 元（{abs(distance):.2f}%）。'

    def portion(label, detail, shares):
        pct = shares / total * 100 if total else None
        return label, detail, f'{value(shares, " 股", 0)} · {value(pct, "%", 1)}'

    event_rows_data = []
    for row in events:
        delta = row.get("raw")
        change = f'異動 {delta:+,.0f} 股' if delta is not None else "異動股數無法比對"
        if row["event"] == "既有部位":
            change = "首筆揭露"
        source = row["price_source"]
        event_rows_data.append((f'{row["day"]} · {row["event"]}',
                                f'{change} · 週期 {row["cycle"]}' + (f' · {source}' if source else ""),
                                f'期末 {value(row["shares"], " 股", 0)}'))
    comparison_rows = [(code, f'成本覆蓋 {value(row["coverage"], "%")}', value(row["average"], " 元"))
                       for code, row in sorted(comparison.items()) if row["shares"]]
    return (
        card(title, grid(metric("可估部位每股成本", value(item["average"], " 元")),
                         metric("可估成本的持股比例", value(item["coverage"], "%")),
                         metric("該基準日正式收盤", value(item["close"], " 元")),
                         metric("股價與估算成本距離", value(distance, "%"), distance),
                         metric("估算未實現損益", value(item["unrealized"], " 元", 0), item["unrealized"]),
                         metric("已可估算實現損益", value(ledger.get("realized"), " 元", 0), ledger.get("realized")))
             + note(f'最早完整資料 {ledger["baseline"]} · 追蹤起點 {item["first_cost"] or "—"} · 部位基準 {item["day"]}'))
        + card("目前有多少持股能估成本",
               note(f'目前持有 {value(total, " 股", 0)}。以下按能否估算成本分類。')
               + f'<div class="etfi-ring-layout etfi-cost-breakdown">{ring}' +
               list_rows((portion("已有價格可估", "有可比持股紀錄與當日市場價格", tracked),
                          portion("新增但仍缺資料", "缺可比資料或當日市場價格", unpriced),
                          portion("較早部位成本未知", "首次揭露時已持有，或期間資料中斷", item["unknown"])))
               + '</div>')
        + card("股價與估算成本",
               grid(metric("同日收盤價", value(item["close"], " 元")),
                    metric("可估部位每股成本", value(item["average"], " 元")))
               + f'<p class="etfi-cost-comparison">{e(chart_summary)}</p>'
               + time_chart(view_rows, (("close", "收盤價"), ("average", "可估部位成本")),
                            "收盤與成本走勢", "元／股", steps=("average",), continuity="continuous")
               + note("橙線從首次能估成本的日期開始。資料中斷時保留空白。"))
        + card("成本異動與持有週期", event_rows(event_rows_data)
               if event_rows_data else note("目前沒有可列出的成本事件。"))
        + card("跨 ETF 持有成本", list_rows(comparison_rows) if comparison_rows else note("目前沒有同股的其他可查詢部位。"))
        + note("成本採市場均價或同日正式收盤估算。減持按比例分攤三類部位，股數變化可能包含申贖或實物移轉。")
    )


def cycle_view(ledger, window):
    if not ledger:
        return card("目前配置階段", note("尚無可判定持有週期的完整資料。"))
    model = lifecycle(ledger["timeline"])
    phases = ("初始建倉", "加速配置", "穩定持有", "降低配置", "完全退出")
    tones = ("up", "up", "neutral", "down", "down")
    track = '<ol class="etfi-stages">' + "".join(
        f'<li class="etfc-tone-{tone}"{" aria-current=step" if stage == model["current"] else ""}><span>{i}</span>{stage}</li>'
        for i, (stage, tone) in enumerate(zip(phases, tones), 1)) + '</ol>'
    current = ledger["current"]
    peak = model["peak"]
    gap = current["weight"] - peak if current["weight"] is not None and peak is not None else None
    timeline = ledger["timeline"][-window:] if window else ledger["timeline"]
    lots = [{"day": row["day"], "lots": row["adjusted"] / 1000 if row["adjusted"] is not None else None}
            for row in timeline]
    return (card(model["current"], track + grid(metric("目前配置權重", value(current["weight"], "%")),
                 metric("距本輪高峰", value(gap, " 個百分點")), metric("成本覆蓋", value(current["coverage"], "%")),
                 metric("確認建倉日", current["observed_open"] or "—")))
            + card("配置走勢", time_chart(timeline, (("weight", "占 ETF 資產比例"),), "配置權重", "%", continuity="continuous")
                   + time_chart(lots, (("lots", "規模調整後異動"),), "規模調整後異動", "張", bars=True, signed=True))
            + card("階段切換歷程", event_rows((row["phase"], row["reason"], row["day"])
                                            for row in reversed(model["transitions"])))
            + note("以公開配置行為分類。歷史首筆已有持股時，建倉日期留空。"))


def anomaly_view(selected, window):
    report = selected.get("anomalies") or {}
    events = report.get("events", [])
    count = report.get("eligible", 0)
    data = [{"day": day, "intensity": row["intensity"]} for day, row in sorted(selected.get("activity", {}).items())]
    if window:
        data = data[-window:]
    return (card("異常程度", grid(metric("可比配置日", f"{count} 日"), metric("異常事件", f"{len(events)} 件"))
                 + (note("至少需要 20 筆先前可比觀察，才能判定今日強度的歷史百分位。") if count <= 20 else ""))
            + card("歷史配置調整強度", time_chart(data, (("intensity", "配置調整強度"),), "每日調整強度", "%", bars=True))
            + card("異常事件時間軸", event_rows(
                (f'{row["day"]} · {row["level"]}',
                 f'{row["reason"]} · {row["sample"]} 日基準 · {row["comparable"]}/{row["observed"]} 筆可比',
                 value(row["percentile"], " 百分位", 1)) for row in reversed(events))
                if events else note("目前沒有通過資料門檻的異常事件。")))


def dna_view(funds, fund, window):
    stats = compare_funds(funds, fund, window) if fund in funds else {"sample": 0, "peers": 0, "scores": {}}
    dimensions = (("trend", "趨勢追蹤"), ("contrarian", "逆勢布局"), ("top10", "持股集中"),
                  ("intensity", "操作活躍"), ("growth", "成長偏好"), ("volatility", "低波動偏好"))
    rows = []
    for key, title in dimensions:
        score = stats["scores"].get(key, {}).get("score")
        bar = f'<i style="--etfc-width:{score:.2f}%"></i>' if score is not None else ""
        rows.append(f'<li><span>{title}</span><span class="etfc-rank-track{" is-missing" if score is None else ""}" '
                    f'aria-hidden="true">{bar}</span><b>{value(score, decimals=0)}</b></li>')
    axis = '<div class="etfc-rank-axis"><span>0</span><span>50</span><span>100</span></div>'
    return card("同類基金比較", note(f'本基金可觀察 {stats["sample"]} 日 · 同類基金 {stats["peers"]} 檔')
                + axis + f'<ul class="etfc-rank" aria-label="操作指紋百分位">{"".join(rows)}</ul>'
                + note("至少需要 20 筆有效觀察及 3 檔可比較同類基金，才能顯示百分位。"))


def divergence_view(ledgers, symbol, study):
    events = divergence(ledgers)
    if not events:
        return card("配置分歧", note("目前沒有可查證的同日相反配置。"))
    event = events[0]
    key = event["basis"]
    event_summary = f'{event["day"]} · {"規模調整後異動" if key == "adjusted" else "原始持股異動"}'
    scale = max(abs(row[key]) for direction in ("up", "down") for _, row in event[direction])

    def side(direction, title):
        rows = []
        for fund, row in sorted(event[direction], key=lambda item: -abs(item[1][key])):
            lots = row[key] / 1000
            rows.append(f'<li><strong>{e(fund)}</strong><b>{lots:+,.3f} 張</b>'
                        f'<span class="etfc-rank-track" aria-hidden="true"><i style="--etfc-width:{100 * abs(row[key]) / scale:.2f}%"></i></span>'
                        f'<small>估算成本 {value(row["average"], " 元")} · 覆蓋 {value(row["coverage"], "%")}</small></li>')
        return f'<section class="etfi-card etfc-tone-{direction} etfc-divergence"><h3>{title} · {len(rows)} 檔</h3><ul>{"".join(rows)}</ul></section>'
    historical = []
    for period in (5, 20, 60):
        outcomes = [item[str(period)] for item in study.values() if str(period) in item]
        average = sum(row["excess"] for row in outcomes) / len(outcomes) if outcomes else None
        historical.append((period, len(outcomes), average))
    scale_history = max((abs(avg) for _, _, avg in historical if avg is not None), default=0) or 1
    history = []
    for period, count, average in historical:
        color = chart_tone(average) if average is not None else "neutral"
        bar = (f'<span class="etfc-rank-track" aria-hidden="true"><i style="--etfc-width:{100 * abs(average) / scale_history:.2f}%"></i></span>'
               if average is not None else "")
        history.append(f'<li class="etfc-tone-{color}"><strong>{period} 個交易日</strong><b>{value(average, " 個百分點")}</b>'
                       f'{bar}<small>{count} 筆已到期樣本</small></li>')
    return (card(f"{symbol} · 配置分歧", note(event_summary)) + '<div class="etfi-dual">'
            + side("up", "增加配置") + side("down", "減少配置") + '</div>'
            + card("歷史分歧事件", event_rows((row["day"], "規模調整後異動" if row["basis"] == "adjusted" else "原始持股異動",
                                             f'{len(row["up"])}／{len(row["down"])} 檔') for row in events))
            + card("事件後相對加權指數的報酬", f'<div class="etfc-divergence"><ul>{"".join(history)}</ul></div>'
                   + note("從有取得時間的事件後第一個完整交易日開始，缺行情及未到期樣本留空。")))


def signal_research(index):
    basis = index.get("day")
    if not basis:
        return ""
    previous = "/web/active-etf?view=flows"
    cards = []
    for fund, item in sorted((index.get("funds") or {}).items()):
        events = [event for event in item["anomalies"]["events"] if event["day"] == basis]
        if events:
            cards.append(("anomaly", fund, "", f'{fund} · {events[-1]["level"]}'))
    for event in (index.get("divergence") or [])[:3]:
        cards.append(("divergence", "", event["symbol"], f'{event["symbol"]} · 配置分歧'))
    for event in (index.get("phases") or [])[:3]:
        cards.append(("cycle", event["fund"], event["symbol"], f'{event["symbol"]} · {event["phase"]}'))
    links = "".join(f'<a data-app-nav="1" href="{e(link(view, fund, symbol, back=previous))}">{e(title)}<span>›</span></a>'
                    for view, fund, symbol, title in cards[:9])
    return '<section class="etfi-entry"><h3>配置研究訊號</h3>' + note(basis) + (
        f'<div class="etfi-links">{links}</div>' if links else note("沒有通過門檻的當日事件。")) + '</section>'


def render_research(view, fund, symbol, products, snapshot, index, *, names, target, window, back,
                    alerts=None, csrf="", token=None):
    funds = index.get("funds") or {}
    positions = (index.get("positions") or {}).get(symbol, {})
    ledgers = snapshot.get("ledgers") or {}
    ledger = ledgers.get(symbol)
    view = view if view in VIEWS else "cost"
    if view == "cost":
        body = cost_view(ledger, {code: item["current"] for code, item in positions.items()},
                         f"{symbol} {names.get(symbol, '')}".strip(), window)
    elif view == "cycle":
        body = cycle_view(ledger, window)
    elif view == "anomaly":
        body = anomaly_view(snapshot, window)
        if alerts is not None:
            action = "/web/active-etf/research-notification" + ("?" + urlencode({"t": token}) if token else "")
            detail = "已訂閱此 ETF" if alerts else "尚未訂閱此 ETF"
            button = "關閉通知" if alerts else "開啟通知"
            body = card("通知台", f'<div data-etf-alert-state>{note(detail)}</div>'
                        f'<form class="etfi-alert" method="post" action="{e(action)}" data-name="{e((products.get(fund) or {}).get("name") or fund)}">'
                        f'<input type="hidden" name="fund" value="{e(fund)}">'
                        f'<input type="hidden" name="csrf_token" value="{e(csrf)}">'
                        f'<input type="hidden" name="enabled" value="{0 if alerts else 1}">'
                        f'<button type="button" data-haptic="none" onclick="var b=this;import(\'/static/notice-fly.js?v=2\').then(function(m){{m.etfAlert(b)}})">{button}</button></form>') + body
    elif view == "dna":
        body = dna_view(funds, fund, window)
    elif view == "divergence":
        body = divergence_view(positions, symbol, (index.get("study") or {}).get(symbol, {}))
    else:
        state = forecast_research(ledger, target)
        features = (snapshot.get("features") or {}).get(symbol, {})
        evaluation = walk_forward_baseline(list(features.values())[-120:])
        available, evaluated = evaluation["available"], evaluation["evaluated"]
        progress = (f'<div class="etfc-validation"><label for="etfc-validation">可驗證特徵 {evaluated}／{available} 筆</label>'
                    f'<meter id="etfc-validation" min="0" max="{available}" value="{evaluated}"></meter></div>'
                    if available else "")
        body = card(state["state"], grid(metric("規模可比日", f'{state["comparable_days"]} 日'),
                    metric("具取得時間的特徵", f'{len(features)} 筆'),
                    metric("基準模型樣本外驗證", f'{evaluated} 筆'), metric("公開模型機率", "—")) + progress
                    + note("模型須先完成時間序列樣本外驗證。"))
    origin = ("lookup" if "view=lookup" in back else "holding" if "holding=" in back
              else "holdings" if "tab=holdings" in back
              else back if back in ("/web/active-etf?view=flows", ETF_NOTICE_URL) else "")
    navigation = "".join(f'<a data-app-nav="1" data-etfi-replace="1" data-haptic="none" href="{e(link(key, fund, symbol, back=origin, window=window))}"'
                         f'{" aria-current=page" if key == view else ""}>{e(label)}</a>'
                         for key, label in VIEWS.items())
    periods = "".join(f'<a data-app-nav="1" data-etfi-replace="1" data-haptic="none" href="{e(link(view, fund, symbol, window=days, back=origin))}"'
                      f'{" aria-current=true" if window == days else ""}>{label}</a>'
                      for days, label in ((20, "20 日"), (60, "60 日"), (120, "120 日"), (0, "全部")))
    return (f'<section class="active-etf etfi"><a class="active-etf-back" data-app-nav="1" data-etfi-back="1" data-haptic="none" href="{e(back)}">‹ 返回</a>'
            f'<header class="etfi-heading"><small>{e(fund)} · {e(products.get(fund, {}).get("name"))}</small>'
            f'<h2>{e(VIEWS[view])}</h2></header><nav class="etfi-tabs" aria-label="經理人情報">{navigation}</nav>'
            f'{selector(view, products, fund, {code: names.get(code, code) for code in ledgers}, symbol, window, origin)}'
            f'<nav class="etfi-period" aria-label="歷史區間">{periods}</nav>{body}</section>')
