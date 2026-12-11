"""ETF research views on the existing active-ETF shell."""

from urllib.parse import urlencode
from xml.sax.saxutils import escape

from active_etf_intelligence import compare_funds, divergence, forecast_research, lifecycle, walk_forward_baseline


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
    status = "資料至 " + snapshot["basis"] if snapshot.get("basis") else "首輪研究快照待同步"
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


def plot(rows, series, label, *, steps=()):
    values = [row[key] for row in rows for key, _ in series if row.get(key) is not None]
    if not values:
        return note("目前沒有可繪製的資料。")
    low, high = min(values), max(values)
    span = high - low or max(abs(high) * .08, 1)
    segments = []
    for index, (key, _) in enumerate(series):
        commands, previous = [], None
        for i, row in enumerate(rows):
            item = row.get(key)
            if item is None:
                previous = None
                continue
            x = 44 + i / max(len(rows) - 1, 1) * 304
            y = 116 - (item - low) / span * 88
            if not previous:
                commands.append(f"M{x:.1f},{y:.1f}h.1")
            elif key in steps:
                commands.append(f"H{x:.1f}V{y:.1f}")
            else:
                commands.append(f"L{x:.1f},{y:.1f}")
            previous = item, x, y
        segments.append(f'<path class="etfi-series-{index}" d="{" ".join(commands)}"/>')
    labels = "".join(f'<span class="etfi-key-{i}">{e(name)}</span>' for i, (_, name) in enumerate(series))
    return (f'<figure class="etfi-plot"><svg viewBox="0 0 360 143" role="img" aria-label="{e(label)}">'
            f'<path class="etfi-gridline" d="M44 28H348M44 72H348M44 116H348"/>'
            f'<text x="40" y="32" text-anchor="end">{e(value(high, decimals=1))}</text>'
            f'<text x="40" y="120" text-anchor="end">{e(value(low, decimals=1))}</text>'
            f'<text x="44" y="139">{e(rows[0]["day"][5:])}</text>'
            f'<text x="348" y="139" text-anchor="end">{e(rows[-1]["day"][5:])}</text>'
            f'{"".join(segments)}</svg><figcaption>{labels}</figcaption></figure>')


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
        return card("持股成本", note("尚無這組 ETF 與個股的完整持股快照。"))
    item = ledger["current"]
    total, tracked, unpriced = item["shares"], item["tracked"], item["unpriced"]
    coverage = item["coverage"] or 0
    unpriced_pct = unpriced / total * 100 if total else 0
    ring = (f'<div class="etfi-ring" style="--known:{coverage:.4f}%;--unpriced:{coverage + unpriced_pct:.4f}%">'
            f'<div><strong>{e(value(total, decimals=0))}</strong><span>總股數</span></div></div>')
    events = [row for row in reversed(ledger["timeline"]) if row["event"] != "無異動"]
    view_rows = ledger["timeline"][-window:] if window else ledger["timeline"]
    distance = ((item["close"] / item["average"] - 1) * 100
                if item["average"] and item["close"] else None)
    comparison_rows = [(code, f'成本覆蓋 {value(row["coverage"], "%")}', value(row["average"], " 元"))
                       for code, row in sorted(comparison.items()) if row["shares"]]
    return (
        card(title, grid(metric("已追蹤部位估算均價", value(item["average"], " 元")),
                         metric("成本追蹤覆蓋", value(item["coverage"], "%")),
                         metric("該基準日正式收盤", value(item["close"], " 元")),
                         metric("股價與估算成本距離", value(distance, "%"), distance),
                         metric("估算未實現損益", value(item["unrealized"], " 元", 0), item["unrealized"]),
                         metric("已可估算實現損益", value(ledger.get("realized"), " 元", 0), ledger.get("realized")))
             + note(f'最早完整快照 {ledger["baseline"]} · 追蹤起點 {item["first_cost"] or "—"} · 部位基準 {item["day"]}'))
        + card("部位結構", f'<div class="etfi-ring-layout">{ring}' +
               list_rows((("已追蹤成本", "有市場參考價", value(tracked, " 股", 0)),
                          ("新增但成本不可估", "缺可比性或同日行情", value(unpriced, " 股", 0)),
                          ("歷史未知成本", "基準日既有部位或中斷後重設", value(item["unknown"], " 股", 0))))
               + '</div>')
        + card("股價與估算成本", plot(view_rows, (("close", "同日正式收盤"), ("average", "已追蹤部位均價")),
                                   "個股收盤價與已追蹤部位成本", steps=("average",)))
        + card("成本異動與持有週期", event_rows(
            (f'{row["day"]} · {row["event"]}', f'週期 {row["cycle"]} · {row["price_source"] or "無可採估價"}',
             value(row["shares"], " 股", 0)) for row in events) if events else note("目前沒有可列出的成本事件。"))
        + card("跨 ETF 持有成本", list_rows(comparison_rows) if comparison_rows else note("目前沒有同股的其他可查詢部位。"))
        + note("成本採市場均價或同日正式收盤估算。減持按比例分攤三類部位，股數變化可能包含申贖或實物移轉。")
    )


def cycle_view(ledger):
    if not ledger:
        return card("目前配置階段", note("尚無可判定持有週期的完整快照。"))
    model = lifecycle(ledger["timeline"])
    phases = ("初始建倉", "加速配置", "穩定持有", "降低配置", "完全退出")
    track = '<ol class="etfi-stages">' + "".join(
        f'<li{" aria-current=step" if stage == model["current"] else ""}><span>{i}</span>{stage}</li>'
        for i, stage in enumerate(phases, 1)) + '</ol>'
    current = ledger["current"]
    peak = model["peak"]
    gap = current["weight"] - peak if current["weight"] is not None and peak is not None else None
    return (card(model["current"], track + grid(metric("目前配置權重", value(current["weight"], "%")),
                 metric("距本輪高峰", value(gap, " 個百分點")), metric("成本覆蓋", value(current["coverage"], "%")),
                 metric("確認建倉日", current["observed_open"] or "—")))
            + card("配置權重", plot(ledger["timeline"], (("weight", "占 ETF 資產比例"),), "配置權重變化"))
            + card("階段切換歷程", event_rows((row["phase"], row["reason"], row["day"])
                                            for row in reversed(model["transitions"])))
            + note("以公開配置行為分類。歷史首筆已有持股時，建倉日期留空。"))


def anomaly_view(selected):
    report = selected.get("anomalies") or {}
    events = report.get("events", [])
    count = report.get("eligible", 0)
    data = [{"day": day, "intensity": row["intensity"]} for day, row in sorted(selected.get("activity", {}).items())]
    return (card("異常程度", grid(metric("可比配置日", f"{count} 日"), metric("異常事件", f"{len(events)} 件"))
                 + (note("至少需要 20 筆先前可比觀察，才能判定今日強度的歷史百分位。") if count <= 20 else ""))
            + card("歷史配置調整強度", plot(data, (("intensity", "配置調整強度"),), "歷史配置調整強度"))
            + card("異常事件時間軸", event_rows(
                (f'{row["day"]} · {row["level"]}',
                 f'{row["reason"]} · {row["sample"]} 日基準 · {row["comparable"]}/{row["observed"]} 筆可比',
                 value(row["percentile"], " 百分位", 1)) for row in reversed(events))
                if events else note("目前沒有通過資料門檻的異常事件。")))


def dna_view(funds, fund, window):
    stats = compare_funds(funds, fund, window) if fund in funds else {"sample": 0, "peers": 0, "scores": {}}
    dimensions = (("trend", "趨勢追蹤"), ("contrarian", "逆勢布局"), ("top10", "持股集中"),
                  ("intensity", "操作活躍"), ("growth", "成長偏好"), ("volatility", "低波動偏好"))
    return card("同類基金比較", note(f'本基金可觀察 {stats["sample"]} 日 · 同類基金 {stats["peers"]} 檔')
                + grid(*(metric(title, value(stats["scores"].get(key, {}).get("score"), "／100", 0))
                         for key, title in dimensions))
                + note("至少需要 20 筆有效觀察及 3 檔可比較同類基金，才能顯示百分位。"))


def divergence_view(ledgers, symbol, study):
    events = divergence(ledgers)
    if not events:
        return card("配置分歧", note("目前沒有可查證的同日相反配置。"))
    event = events[0]
    key = event["basis"]
    event_summary = f'{event["day"]} · {"規模調整後異動" if key == "adjusted" else "原始持股異動"}'
    def side(direction, title):
        return card(title, list_rows((fund, f'追蹤成本 {value(row["average"], " 元")} · 覆蓋 {value(row["coverage"], "%")}',
                                      value(row[key] / 1000, " 張", 3)) for fund, row in event[direction]))
    historical = []
    for period in (5, 20, 60):
        outcomes = [item[str(period)] for item in study.values() if str(period) in item]
        average = sum(row["excess"] for row in outcomes) / len(outcomes) if outcomes else None
        historical.append((f"{period} 個交易日", f"{len(outcomes)} 筆已到期樣本", value(average, " 個百分點")))
    return (card(f"{symbol} · 配置分歧", note(event_summary)) + '<div class="etfi-dual">'
            + side("up", "增加配置") + side("down", "減少配置") + '</div>'
            + card("歷史分歧事件", event_rows((row["day"], "規模調整後異動" if row["basis"] == "adjusted" else "原始持股異動",
                                             f'{len(row["up"])}／{len(row["down"])} 檔') for row in events))
            + card("事件後價格報酬 vs. 加權指數", list_rows(historical)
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
        body = cycle_view(ledger)
    elif view == "anomaly":
        body = anomaly_view(snapshot)
        if alerts is not None:
            action = "/web/active-etf/research-notification" + ("?" + urlencode({"t": token}) if token else "")
            detail = "已訂閱此 ETF" if alerts else "尚未訂閱此 ETF"
            button = "關閉通知" if alerts else "開啟通知"
            body = card("通知台", note(detail) + f'<form class="etfi-alert" method="post" action="{e(action)}">'
                        f'<input type="hidden" name="fund" value="{e(fund)}">'
                        f'<input type="hidden" name="csrf_token" value="{e(csrf)}">'
                        f'<input type="hidden" name="enabled" value="{0 if alerts else 1}">'
                        f'<button type="submit" data-haptic="none">{button}</button></form>') + body
    elif view == "dna":
        body = dna_view(funds, fund, window)
    elif view == "divergence":
        body = divergence_view(positions, symbol, (index.get("study") or {}).get(symbol, {}))
    else:
        state = forecast_research(ledger, target)
        features = (snapshot.get("features") or {}).get(symbol, {})
        evaluation = walk_forward_baseline(list(features.values())[-120:])
        body = card(state["state"], grid(metric("規模可比日", f'{state["comparable_days"]} 日'),
                    metric("具取得時間的特徵", f'{len(features)} 筆'),
                    metric("基準模型樣本外驗證", f'{evaluation["evaluated"]} 筆'), metric("公開模型機率", "—"))
                    + note("模型須先完成時間序列樣本外驗證。"))
    origin = ("lookup" if "view=lookup" in back else "holdings" if "tab=holdings" in back
              else back if back.endswith("view=flows") else "")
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
