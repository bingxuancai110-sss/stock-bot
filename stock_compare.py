"""Stock comparison views. Only shared, observed price dates enter the chart."""
from datetime import date
from html import escape
from math import isfinite
import re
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
    <link rel="stylesheet" href="/static/stock-compare.css?v=6">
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
    maximum = max(abs(it.get("cum_lots") or 0) for it in items) or 1
    bars = []
    for it in items:
        value = it.get("cum_lots")
        tone = "rise" if value and value>0 else "fall" if value else ""
        label = f"{value:+,}" if value else "0" if value == 0 else "—"
        bars.append(f'''<div class="pair-flow"><span>{escape(it["name"])}</span>
        <div><i class="{tone}" style="width:{50*abs(value or 0)/maximum:.3f}%"></i></div>
        <b class="{tone}">{label}</b></div>''')
    return f'''
    <div class="pair-axis"><span class="fall">← 賣超</span><span class="rise">買超 →</span></div>
    {"".join(bars)}'''


def context_cards(items, prices):
    data = common_prices(items, prices)
    if len(data)<2:
        return ""
    def pct(v):
        if v is None:
            return '<b>—</b>'
        tone = "rise" if v>0 else "fall" if v<0 else ""
        return f'<b class="{tone}" style="--heat:{min(19,4+abs(v)):.1f}%">{v:+.1f}%</b>'
    momentum, levels, changes = [], [], []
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
    period = f'{data[0][0]} 至 {data[-1][0]}'
    return f'''<section class="pair-card"><h3>短中期漲跌</h3>
    <div class="pair-grid"><small>截至 {data[-1][0][5:]}</small><small>5 日</small><small>20 日</small><small>60 日</small></div>
    {"".join(momentum)}<small>按共同報價計算，期間不足顯示 —。</small>
    <details class="pair-more"><summary>區間位置與均線距離</summary><small>{period} · {len(data)} 筆報價</small>
    {"".join(levels)}<details><summary>怎麼看位置與波動？</summary>圓點代表最後報價，越靠右越接近區間最高價。均線差距為正表示高於均價。日波動是相鄰報價漲跌幅的樣本標準差，至少需 10 筆漲跌資料。</details></details></section>'''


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


def daily_moves(items, prices):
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
        risk = "".join(rows)
    return risk


def valuation_chart(items):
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
    return f'''<section class="pair-card"><h3>估值比較</h3><div class="pair-tabs pair-pricing">{"".join(tabs)}</div>{"".join(panels)}</section>'''


def _lab(title, sub, sections):
    tabs, panels = [], []
    for index, (key, label, body, note) in enumerate(sections):
        tabs.append(f'<button type="button" data-window="{key}" aria-pressed="{str(not index).lower()}">{label}</button>')
        panels.append(f'<div data-chart="{key}" {"" if not index else "hidden"}>{body}<small>{note}</small></div>')
    return f'''<section class="pair-card pair-lab"><h3>{title}</h3><small>{sub}</small>
    <div class="pair-tabs pair-pricing" role="group" aria-label="{title}">{"".join(tabs)}</div>{"".join(panels)}</section>'''


def _signed_bars(items, values, fmt, captions=None):
    limit = max((abs(x) for x in values if x is not None), default=0) or 1
    bars = []
    for j,(item,x) in enumerate(zip(items, values)):
        label = escape(item["name"])
        tone = "rise" if x and x>0 else "fall" if x else ""
        value = fmt.format(x) if x is not None else "—"
        caption = f'<small>{escape(str(captions[j]))}</small>' if captions else ''
        width = 50*abs(x or 0)/limit
        if x is not None and x != 0:
            width = max(.75, float(width))
        start = 50-width if x and x<0 else 50
        color = "var(--down,#008f70)" if x and x<0 else "var(--up,#d83b45)"
        bars.append(f'''<div class="lab-bar" style="display:grid;grid-template-columns:30% minmax(0,1fr) 27%;align-items:center;gap:8px;min-height:58px">
        <span>{label}{caption}</span>
        <svg viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden="true" style="display:block;width:100%;height:24px">
          <rect y="6" width="100" height="12" rx="4" fill="var(--tint,#eaf1f7)"/>
          <rect class="lab-fill" x="{start:.3f}" y="6" width="{width:.3f}" height="12" rx="2" fill="{color}"/>
          <path d="M50 1V23" stroke="var(--muted,#64748b)" opacity=".55"/>
        </svg><b class="{tone}">{value}</b></div>''')
    return "".join(bars)


def fund_lab(items):
    sections = [("total","合計",flows(items),"依已收錄的法人資料加總。")]
    for j,(key,label) in enumerate([("foreign","外資"),("trust","投信"),("dealer","自營商")]):
        values, captions = [], []
        for item in items:
            info = item.get("detail")
            count, net = info[2+2*j:4+2*j] if info else (0,None)
            values.append(net if count else None)
            captions.append(f"已收錄 {count} 日" if count else "未取得")
        sections.append((key,label,_signed_bars(items,values,"{:+,}",captions),
                         "紅色向右為買超，綠色向左為賣超。按有資料的天數加總，天數不同時請留意。"))
    dates = [str(it["detail"][1]) for it in items if it.get("detail") and it["detail"][1]]
    end = f"截至 {max(dates)} · " if dates else ""
    tables = daily_institutions(items)
    merged = [(key,label,chart+table,note)
              for (key,label,chart,note),table in zip(sections,tables)]
    return _lab("法人買賣超",end+"近 10 個交易日 · 張",merged)


def growth_lab(items):
    sections = []
    for key,label,note in [
        ("yoy","單月年增","和去年同月比，減少季節性影響。"),
        ("mom","單月月增","和上個月比，反映短期變化。"),
        ("cum_yoy","累計年增","今年截至公布月份的累計營收，和去年同期比較。")]:
        values = [it.get(key) for it in items]
        periods = [it.get("period") or "月份未提供" for it in items]
        sections.append((key,label,_signed_bars(items,values,"{:+.1f}%",periods),note+" 各股依最新公布月份列示。"))
    values = [(float(it["vol_ratio"])-1)*100 if it.get("vol_ratio") is not None else None for it in items]
    sections.append(("activity","量能",_signed_bars(items,values,"{:+.1f}%"),
                     "相對 20 日均量的增減幅度。+50% 代表成交量是均量的 1.5 倍，盤中尚未累計全日。"))
    return _lab("營收與量能","切換比較基準 · 中線為 0%",sections)


def risk_lab(items, prices):
    data = common_prices(items,prices)[-21:]
    if len(data)<3:
        return ""
    stats = []
    for i,item in enumerate(items):
        prices_i = [row[i] for _,row in data]
        moves = [100*(b/a-1) for a,b in zip(prices_i,prices_i[1:])]
        gain = 100*(prices_i[-1]/prices_i[0]-1)
        dips, high = [], 0
        for price in prices_i:
            high = max(high,price)
            dips.append(100*(price/high-1))
        ups = [m for m in moves if m>0]
        downs = [m for m in moves if m<0]
        stats.append((gain,stdev(moves),dips,sum(ups)/len(ups) if ups else None,
                      sum(downs)/len(downs) if downs else None))
    ceiling = max(.1,max(row[0] for row in stats))*1.12
    floor = min(-.1,min(row[0] for row in stats))*1.12
    right = max(.1,max(row[1] for row in stats))*1.12
    depth = max(.1,-min(min(r[2]) for r in stats))
    def y(v):
        return 17+128*(ceiling-v)/(ceiling-floor)
    def frame(top,mid,low):
        return ''.join(f'<path d="M51 {yy}H320" stroke="var(--edge)"/><text x="45" y="{yy+4}" text-anchor="end">{v:.1f}%</text>'
                       for yy,v in [(17,top),(81,mid),(145,low)])
    scatter = [frame(ceiling,(ceiling+floor)/2,floor),f'<path d="M51 {y(0)}H320" stroke="var(--muted)" opacity=".65"/>']
    curves = [frame(0,-depth/2,-depth)]
    legend, draw, swings = [], [], []
    length = max(abs(x) for row in stats for x in (row[3] or 0,row[4] or 0)) or 1
    for it,(gain,vol,dips,up,down) in zip(items,stats):
        c = f'var(--line{it["slot"]})'
        name = escape(it["name"])
        x = 51+269*vol/right
        scatter.append(f'<circle cx="{x:.2f}" cy="{y(gain):.2f}" r="7" fill="{c}" fill-opacity=".78" stroke="var(--paper)" stroke-width="2"/>')
        pts = " ".join(f"{51+269*j/(len(dips)-1):.2f},{17-128*d/depth:.2f}" for j,d in enumerate(dips))
        curves.append(f'<polyline class="pair-line" fill="none" stroke="{c}" stroke-width="2.2" stroke-linejoin="round" pathLength="1" points="{pts}"/>')
        start = f'<div class="pair-key" style="--series:{c}"><span><i></i>{name}</span>'
        legend.append(start+f'<b class="{"rise" if gain>0 else "fall" if gain<0 else ""}">{gain:+.2f}%</b><span>{vol:.2f}%</span></div>')
        draw.append(start+f'<b>{min(dips):.2f}%</b><span>{dips[-1]:.2f}%</span></div>')
        plus = f"{up:+.2f}%" if up is not None else "—"
        minus = f"{down:+.2f}%" if down is not None else "—"
        swings.append(f'''<div class="lab-swing"><b>{name}</b>
        <div class="lab-wings"><span class="fall">{minus}</span><div>
        <i class="fall" style="width:{50*abs(down or 0)/length:.2f}%"></i>
        <i class="rise" style="width:{50*(up or 0)/length:.2f}%"></i></div><span class="rise">{plus}</span></div></div>''')
    def chart(title,marks,left,mid,end,cols,rows):
        return f'''<svg viewBox="0 0 336 174" role="img" aria-label="{title}">{"".join(marks)}
        <text x="51" y="166">{left}</text><text x="186" y="166" text-anchor="middle">{mid}</text>
        <text x="320" y="166" text-anchor="end">{end}</text></svg>
        <div class="pair-key pair-label"><span>個股</span><span>{cols[0]}</span><span>{cols[1]}</span></div>{"".join(rows)}'''
    panels = []
    if len(data)>=11:
        panels.append(("map","風險報酬",chart("區間漲跌與日波動",scatter,"0%","日波動 →",f"{right:.2f}%",("漲跌","日波動"),legend),
                       "越高代表區間漲幅越大，越右代表日波動越大。位置相近的圓點可能重疊，可對照下方數字。"))
    panels.extend([("dip","回撤走勢",chart("距當時高點的跌幅",curves,data[0][0][5:],"",data[-1][0][5:],("最深","目前"),draw),
                    "每個點都和當時為止的區間最高價相比。線回到 0% 代表重返高點或創新高。"),
                   ("swings","漲跌力道",'<div class="pair-axis"><span class="fall">平均跌幅</span><span class="rise">平均漲幅</span></div>'+"".join(swings),
                    "只計算上漲日或下跌日的平均幅度。平盤不計，沒有該方向的樣本顯示 —。")])
    panels.append(("days","漲跌日",daily_moves(items, prices),"每格代表一次共同報價變化，左舊右新。紅漲、綠跌、灰平。"))
    return _lab("風險與報酬",f"{data[0][0]} 至 {data[-1][0]} · {len(data)-1} 次共同報價變化",panels)


def daily_institutions(items):
    """Display the same recent trading sessions for all stocks, preserving gaps."""
    histories = []
    for item in items:
        detail = item.get("detail") or ()
        history = detail[8] if len(detail)>8 else []
        histories.append({str(row[0]):row[1:] for row in history or []})
    dates = sorted(set().union(*histories), reverse=True)[:10]
    if not dates:
        return ['<small>尚未取得每日法人資料。</small>']*4
    heads = ''.join(f'<th scope="col">{escape(it["name"])}<small>{escape(it["code"])}</small></th>' for it in items)
    sections = []
    for idx,label in enumerate(("合計","外資","投信","自營商")):
        rows = []
        for day in dates:
            cells = []
            for history in histories:
                value = history[day][idx] if day in history else None
                tone = "rise" if value and value>0 else "fall" if value else ""
                text = f"{value:+,}" if value else "0" if value==0 else "—"
                cells.append(f'<td class="{tone}">{text}</td>')
            rows.append(f'<tr><th scope="row">{escape(day[5:].replace("-","/"))}</th>{"".join(cells)}</tr>')
        body = f'''<div class="lab-scroll" tabindex="0" role="region" aria-label="{label}買賣超">
        <table class="lab-history"><thead><tr><th scope="col">日期</th>{heads}</tr></thead>
        <tbody>{"".join(rows)}</tbody></table></div>'''
        sections.append(f'<details class="pair-more"><summary>逐日明細 · {label}</summary>{body}<small>單位為張。0 表示持平，— 表示未取得。</small></details>')
    return sections


def comparison_groups(items, prices):
    groups = [
        ("trend", "走勢", trend(items, prices) + context_cards(items, prices)),
        ("risk", "風險", risk_lab(items, prices) or '<p class="pair-info">至少需要 3 筆共同報價才能比較風險。</p>'),
        ("fund", "法人", fund_lab(items)),
        ("finance", "財務", valuation_chart(items) + growth_lab(items)),
    ]
    labels, panels = [], []
    for i,(key,title,body) in enumerate(groups):
        labels.append(f'<input type="radio" name="comparison-group" id="group-{key}" aria-controls="panel-{key}" {"checked" if not i else ""}>'
                      f'<label for="group-{key}">{title}</label>')
        panels.append(f'<div class="pair-panel" id="panel-{key}">{body}</div>')
    return f'<div class="pair-groups" role="group" aria-label="比較項目">{"".join(labels+panels)}</div>'
