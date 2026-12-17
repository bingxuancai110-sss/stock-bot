"""Stock comparison views. Only shared, observed price dates enter the chart."""
from datetime import date
from html import escape
from math import isfinite
import re
from itertools import combinations
from statistics import stdev
import json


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
        marks, legend, losses = [], [], []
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
            losses.append(drawdown)
            legend.append(f'<div class="pair-key" style="--series:{color}"><span><i></i>{escape(item["name"])} <small>{item["code"]}</small></span><b class="{tone}">{curve[-1]:+.2f}%</b><span>{drawdown:.2f}%</span></div>')
        gap = max(c[-1] for c in curves)-min(c[-1] for c in curves)
        ends = [c[-1] for c in curves]
        def leaders(values):
            names = [escape(it["name"]) for it,v in zip(items,values) if round(v,2)==round(max(values),2)]
            return "、".join(names) if len(names)<len(items) else "全部相同"
        points_json = json.dumps([[d, [round(c[j],2) for c in curves]] for j,(d,_) in enumerate(data)])
        panels.append(f'''<div data-chart="{span}" {"" if selected else "hidden"}>
        <div class="pair-dates">{data[0][0]} 至 {data[-1][0]} · {len(data)} 筆共同報價</div>
        <div class="pair-highlights"><div>區間表現最高<strong>{leaders(ends)}</strong>{max(ends):+.2f}%</div>
        <div>最大回撤最小<strong>{leaders(losses)}</strong>{max(losses):.2f}%</div></div>
        <svg data-series='{points_json}' viewBox="0 0 336 176" role="img" aria-label="各股相對期初價格漲跌幅">
        {"".join(marks)}<text x="49" y="170">{data[0][0][5:]}</text><text x="187" y="170" text-anchor="middle">{data[span//2][0][5:] if span>1 else ""}</text><text x="326" y="170" text-anchor="end">{data[-1][0][5:]}</text></svg>
        <div class="pair-readout">點選或左右滑動曲線，查看同日漲跌</div>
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


def relationship(a, b):
    if len(a) < 10 or len(a) != len(b) or not stdev(a) or not stdev(b):
        return None
    x, y = sum(a)/len(a), sum(b)/len(b)
    return sum((v-x)*(w-y) for v,w in zip(a,b))/((len(a)-1)*stdev(a)*stdev(b))


def context_cards(items, prices):
    data = common_prices(items, prices)
    if len(data)<2:
        return ""
    def pct(v):
        if v is None:
            return '<b>—</b>'
        tone = "rise" if v>0 else "fall" if v<0 else ""
        return f'<b class="{tone}" style="--heat:{min(19,4+abs(v)):.1f}%">{v:+.1f}%</b>'
    momentum, levels, changes, pairs = [], [], [], []
    for i,it in enumerate(items):
        name = escape(it["name"])
        closes = [row[i] for _,row in data]
        last = closes[-1]
        changes.append([100*(b/a-1) for a,b in zip(closes,closes[1:])])
        def move(n):
            return 100*(last/closes[-1-n]-1) if len(closes)>n else None
        def gap(n):
            return 100*(last*n/sum(closes[-n:])-1) if len(closes)>=n else None
        momentum.append(f'<div class="pair-grid"><span>{name}</span>{pct(move(5))}{pct(move(20))}{pct(move(60))}</div>')
        lo, hi = min(closes), max(closes)
        at = (last-lo)/(hi-lo)*100 if hi>lo else 50
        risk = f'{stdev(changes[-1]):.2f}%' if len(closes)>=11 else '—'
        levels.append(f'''<div class="pair-level" style="--series:var(--line{it['slot']})">
        <div class="pair-top"><b>{name}</b><small>日波動 {risk}</small></div>
        <div class="pair-scale"><i style="left:{at:.2f}%"></i></div>
        <div class="pair-top"><small>低 {lo:,.2f}</small><b>{last:,.2f}</b><small>高 {hi:,.2f}</small></div>
        <div class="pair-avg">距 5 日線 {pct(gap(5))}　距 20 日線 {pct(gap(20))}</div></div>''')
    for a,b in combinations(range(len(items)),2):
        r = relationship(changes[a],changes[b])
        if r is None:
            continue
        label = "高度同向" if r>=.7 else "偏同向" if r>=.3 else "偏反向" if r<=-.3 else "關聯較弱"
        pairs.append(f'''<div class="pair-linkage"><span>{escape(items[a]["name"])} × {escape(items[b]["name"])}</span>
        <strong>{r:+.2f}</strong><small>{label}</small></div>''')
    period = f'{data[0][0]} 至 {data[-1][0]}'
    return f'''<section class="pair-card"><h3>短中期漲跌</h3>
    <div class="pair-grid"><small>截至 {data[-1][0][5:]}</small><small>5 日</small><small>20 日</small><small>60 日</small></div>
    {"".join(momentum)}<small>按共同報價計算，期間不足顯示 —。</small></section>
    <section class="pair-card"><h3>股價在區間的哪裡？</h3><small>{period} · {len(data)} 筆報價</small>
    {"".join(levels)}<details><summary>怎麼看位置與波動？</summary>圓點代表最後報價，越靠右越接近區間最高價。均線差距為正表示高於均價。日波動是相鄰報價漲跌幅的樣本標準差，至少需 10 筆漲跌資料。</details></section>
    <section class="pair-card"><h3>這幾檔走勢有多像？</h3><small>{period} · {len(data)-1} 組漲跌幅</small>
    {"".join(pairs) or '<p>可比較的漲跌資料不足。</p>'}
    <small>相關係數越接近 +1 越常同向，接近 −1 則反向。少於 10 組或價格無波動的組合不列入。歷史相關性會改變。</small></section>'''


def comparison_stream(tasks, build):
    """Emit work status as it happens, never infer progress from elapsed time."""
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    import logging

    def emit(**data):
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"

    yield emit(labels=[name for name, _ in tasks] + ["整理比較圖表"])
    results = [None] * len(tasks)
    pending = {}
    queue = iter(enumerate(tasks))
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="compare")
    try:
        while True:
            while len(pending) < 2:
                job = next(queue, None)
                if job is None:
                    break
                index, (_, fetch) = job
                pending[pool.submit(fetch)] = index
                yield emit(step=index, state="active")
            if not pending:
                break
            ready, _ = wait(pending, timeout=8, return_when=FIRST_COMPLETED)
            if not ready:
                yield emit(waiting=True)
            for future in ready:
                index = pending.pop(future)
                try:
                    results[index] = future.result() or {}
                    status = "done" if results[index] else "empty"
                except Exception:
                    logging.exception("Comparison source failed: %s", tasks[index][0])
                    results[index] = {}
                    status = "failed"
                yield emit(step=index, state=status)
        yield emit(step=len(tasks), state="active")
        html = build(results).get_data(as_text=True)
        yield emit(step=len(tasks), state="done", html=html)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def research_charts(items, prices):
    data = common_prices(items, prices)[-21:]
    risk = ""
    if len(data) >= 3:
        rows = []
        for i, it in enumerate(items):
            values = [row[i] for _, row in data]
            moves = [100*(b/a-1) for a,b in zip(values, values[1:])]
            n = len(moves)
            up, down = sum(x>0 for x in moves), sum(x<0 for x in moves)
            flat = n-up-down
            worst = min(moves)
            peak = max(values)
            off = 100*(values[-1]/peak-1)
            def tone(x):
                return 'rise' if x>0 else 'fall' if x<0 else ''
            rows.append(f'''<div class="pair-days">
            <div class="pair-top"><b>{escape(it["name"])}</b><small>漲 {up}　平 {flat}　跌 {down}</small></div>
            <div class="pair-strip">{"".join(f'<i class="{tone(x)}"></i>' for x in moves)}</div>
            <div class="pair-top"><span>單日最低 <b class="{tone(worst)}">{worst:+.2f}%</b></span><span>距高點 <b>{off:.2f}%</b></span></div></div>''')
        risk = f'''<section class="pair-card"><h3>誰比較常下跌？</h3>
        <small>{data[0][0]} 至 {data[-1][0]} · {len(data)-1} 次變化</small>
        {"".join(rows)}<small>由左到右，每格代表相鄰共同報價的漲跌。紅漲、綠跌、灰平。距高點是最新報價與這段期間最高報價的差距。</small></section>'''
    tabs, panels = [], []
    for key,label,unit,note in [
        ("pe","本益比"," 倍","股價相當於近四季每股盈餘的幾倍。虧損或無有效本益比不列入。"),
        ("pb","股價淨值比"," 倍","股價相當於每股淨值的幾倍。跨產業比較時，資產結構會影響倍數。"),
        ("yield","殖利率","%","股利相對股價的比率，過去配息不代表未來配息。")]:
        vals = [float(it[key]) if it.get(key) is not None else None for it in items]
        vals = [v if v is not None and isfinite(v) and (v>0 or (v==0 and key=='yield')) else None for v in vals]
        top = max([v for v in vals if v is not None] or [0]) or 1
        selected = key=="pe"
        tabs.append(f'<button type="button" data-window="{key}" aria-pressed="{str(selected).lower()}">{label}</button>')
        bars = []
        for item,v in zip(items,vals):
            text = "—" if v is None else f"{v:.2f}{unit}"
            bar = "" if v is None else f'<i style="width:{100*v/top:.3f}%;background:var(--line{item["slot"]})"></i>'
            bars.append(f'<div class="pair-metric"><span>{escape(item["name"])}</span><div>{bar}</div><b>{text}</b></div>')
        panels.append(f'<div data-chart="{key}" {"" if selected else "hidden"}>{"".join(bars)}<small>{note}</small></div>')
    return risk + f'''<section class="pair-card"><h3>估值比較</h3><div class="pair-tabs pair-pricing">{"".join(tabs)}</div>{"".join(panels)}</section>'''
