"""Stock comparison views. Only shared, observed price dates enter the chart."""
from datetime import date
from html import escape
from math import isfinite
import re


def parse_codes(values, normalize):
    codes = []
    for raw in values:
        for part in re.split(r"[\s,，、+]+", raw.strip()):
            if re.fullmatch(r"[0-9]{4,6}[a-zA-Z]?", part):
                code = normalize(part)
                if code and code not in codes:
                    codes.append(code)
    return codes[:4]


def controls(codes, watchlist):
    fields = ""
    for i in range(4):
        value = escape(codes[i]) if i < len(codes) else ""
        fields += f'''<div class="pair-slot" style="--series:var(--line{i})">
        <i aria-hidden="true"></i><input name="codes" aria-label="第 {i+1} 檔股票代號" autocomplete="off"
        enterkeyhint="next" autocapitalize="characters" spellcheck="false" value="{value}"
        placeholder="{'股票代號' if i < 2 else '選填'}">
        <button type="button" data-remove="{i}" aria-label="移除第 {i+1} 檔">×</button></div>'''
    chips = "".join(f'<button type="button" data-pick="{escape(str(c))}" aria-pressed="{str(c in codes).lower()}">{escape(str(name))} <small>{escape(str(c))}</small></button>'
                    for c, name in watchlist)
    return f'''<section id="stock-compare">
    <form action="/web/compare" method="get" class="pair-form">
      <div class="pair-top"><h2>選擇個股</h2><button type="button" data-clear>清空</button></div>
      <div class="pair-fields">{fields}</div>
      {f'<div class="pair-quick" role="group" aria-label="我的自選股">{chips}</div>' if chips else ''}
      <p role="status" class="pair-msg"></p>
      <button type="submit" class="pair-go">開始比較</button>
      <a hidden data-compare-link data-app-nav="1" href="/web/compare"></a>
    </form>'''


def common_prices(items, prices):
    histories = []
    for item in items:
        quote = prices[item["code"]]
        values = {}
        dates, closes = quote.get("close_dates") or [], quote.get("closes") or []
        if len(dates) != len(closes):
            return []
        for day, close in zip(dates, closes):
            try:
                key = date.fromisoformat(str(day)[:10]).isoformat()
                value = float(close)
            except (TypeError, ValueError):
                continue
            if isfinite(value) and value > 0:
                values[key] = value
        histories.append(values)
    if len(histories) < 2:
        return []
    common = sorted(set.intersection(*(set(x) for x in histories)))[-61:]
    return [(day, [x[day] for x in histories]) for day in common]


def trend(items, prices):
    series = common_prices(items, prices)
    if len(series) < 2:
        return '<p class="pair-info">共同報價日期不足，暫無走勢可比較。</p>'
    tabs, panels = [], []
    windows = [d for d in (5, 20, 60) if len(series) > d]
    if len(series)-1 not in windows:
        windows.append(len(series)-1)
    default = 20 if 20 in windows else windows[-1]
    for span in windows:
        data = series[-span-1:]
        selected = span == default
        label = f"{span} 日" if span in (5,20,60) else "全部"
        tabs.append(f'<button type="button" data-window="{span}" aria-pressed="{str(selected).lower()}">{label}</button>')
        curves = [[100*(row[i]/data[0][1][i]-1) for _,row in data] for i in range(len(items))]
        low = min(-.1, min(map(min, curves)))
        high = max(.1, max(map(max, curves)))
        def y(v):
            return 13+136*(high-v)/(high-low)
        marks, legend = [], []
        for v in (high, (high+low)/2, low):
            marks.append(f'<path d="M49 {y(v):.2f}H326" stroke="var(--edge)"/><text x="45" y="{y(v)+4:.2f}" text-anchor="end">{v:.1f}%</text>')
        marks.append(f'<path d="M49 {y(0):.2f}H326" stroke="var(--muted)" opacity=".55"/>')
        for item, curve in zip(items, curves):
            color = f'var(--line{item["slot"]})'
            points = " ".join(f"{49+j*277/span:.2f},{y(v):.2f}" for j,v in enumerate(curve))
            marks.append(f'<polyline class="pair-line" points="{points}" fill="none" stroke="{color}" stroke-width="2.2" stroke-linejoin="round" pathLength="1"/><circle cx="326" cy="{y(curve[-1]):.2f}" r="3" fill="{color}"/>')
            peak = 1
            drawdown = 0
            for value in curve:
                peak = max(peak, 1+value/100)
                drawdown = min(drawdown, 100*((1+value/100)/peak-1))
            tone = "rise" if curve[-1]>0 else "fall" if curve[-1]<0 else ""
            legend.append(f'<div class="pair-key" style="--series:{color}"><span><i></i>{escape(item["name"])} <small>{item["code"]}</small></span><b class="{tone}">{curve[-1]:+.2f}%</b><span>{drawdown:.2f}%</span></div>')
        gap = max(c[-1] for c in curves)-min(c[-1] for c in curves)
        panels.append(f'''<div data-chart="{span}" {"" if selected else "hidden"}>
        <div class="pair-dates">{data[0][0]} 至 {data[-1][0]} · {len(data)} 筆共同報價</div>
        <svg viewBox="0 0 336 176" role="img" aria-label="各股相對期初價格漲跌幅">
        {"".join(marks)}<text x="49" y="170">{data[0][0][5:]}</text><text x="187" y="170" text-anchor="middle">{data[span//2][0][5:] if span>1 else ""}</text><text x="326" y="170" text-anchor="end">{data[-1][0][5:]}</text></svg>
        <div class="pair-key pair-label"><span>個股</span><span>區間漲跌</span><span>最大回撤</span></div>
        {"".join(legend)}<p class="pair-gap">最高與最低漲跌幅相差 <b>{gap:.2f}</b> 個百分點</p></div>''')
    return f'''<section class="pair-card"><div class="pair-top"><h3>股價走勢</h3><div class="pair-tabs">{"".join(tabs)}</div></div>
    {"".join(panels)}<details><summary>怎麼看這張圖？</summary>各股從同一天的 0% 起算，按共同報價日比較價格變化，不含配息再投資。末筆可能為盤中價。最大回撤是期間內從先前高點到後續低點的最大跌幅。</details></section>'''


def flows(items):
    maximum = max(abs(it["cum_lots"] or 0) for it in items) or 1
    bars = []
    for it in items:
        value = it["cum_lots"]
        tone = "rise" if value and value>0 else "fall" if value else ""
        label = f"{value:+,}" if value else "0" if value == 0 else "—"
        bars.append(f'''<div class="pair-flow"><span>{escape(it["name"])}</span>
        <div><i class="{tone}" style="width:{50*abs(value or 0)/maximum:.3f}%"></i></div>
        <b class="{tone}">{label}</b></div>''')
    return f'''<section class="pair-card"><div class="pair-top"><h3>近 10 日法人動向</h3><small>張</small></div>
    <div class="pair-axis"><span class="fall">← 賣超</span><span class="rise">買超 →</span></div>
    {"".join(bars)}<small>依最近 10 個交易日已收錄的法人資料加總。</small></section>'''
