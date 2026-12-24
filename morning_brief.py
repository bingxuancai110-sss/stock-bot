"""App 首頁「早報」懸浮氣球：開盤前（開盤日 05:00–13:30）顯示，點開是半屏面板。

全部是大盤層級的公開資料（昨夜美股、風險指標、外資台指期、匯率）加近期走勢圖，
不含任何個股、持股或買賣建議。
"""
from html import escape

UP, DN, FLAT = "#E5383B", "#0F9D63", "#8B9BAB"
LINE_COLORS = ("#1c5a86", "#E5383B", "#F2A33A", "#7A5CC8")


def _color(change):
    if change is None or abs(change) < 1e-9:
        return FLAT
    return UP if change > 0 else DN


def _cls(value):
    if value is None or abs(value) < 0.005:
        return ""
    return "mb-up" if value > 0 else "mb-dn"


def _pct(value):
    return "—" if value is None else f"{value:+.2f}%"


def _num(value, digits=2, suffix=""):
    return "—" if value is None else f"{value:,.{digits}f}{suffix}"


def _md(day):
    parts = str(day or "").replace("/", "-").split("-")
    if len(parts) == 3:
        return f"{int(parts[1])}/{int(parts[2])}"
    return str(day or "")


def _clean(series):
    return [(d, float(v)) for d, v in (series or []) if v is not None]


def _scale(vals, pad=0.1):
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or abs(hi) * 0.01 or 1.0
    return lo - span * pad, hi + span * pad


def area_chart(series, fmt=lambda v: f"{v:,.2f}", ref=None, ref_label="", W=170, H=64):
    """小型面積走勢圖：顏色看整段期間漲跌（紅漲綠跌），標出最高、最低與起訖日。"""
    pts = _clean(series)
    if len(pts) < 2:
        return ""
    vals = [v for _, v in pts]
    allv = vals + ([ref] if ref is not None else [])
    lo, hi = _scale(allv)
    L, R, T, B = 2, 2, 6, 14
    xs = [L + i * (W - L - R) / (len(pts) - 1) for i in range(len(pts))]

    def y_of(v):
        return T + (hi - v) / (hi - lo) * (H - T - B)

    ys = [y_of(v) for v in vals]
    color = _color(vals[-1] - vals[0])
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    area = f"{L},{H - B} {line} {xs[-1]:.1f},{H - B}"
    gid = f"g{abs(hash((tuple(vals[:3]), color, W))) % 100000}"
    ref_svg = ""
    if ref is not None:
        ry = y_of(ref)
        ref_svg = (f'<line x1="{L}" x2="{W - R}" y1="{ry:.1f}" y2="{ry:.1f}" stroke="#8B9BAB" stroke-width="1" stroke-dasharray="3 3"/>'
                   f'<text x="{W - R}" y="{ry - 2:.1f}" text-anchor="end">{escape(ref_label)}</text>')
    marks = ""
    axis = (f'<text x="{L}" y="{H - 3}" text-anchor="start">{escape(_md(pts[0][0]))}</text>'
            f'<text x="{W - R}" y="{H - 3}" text-anchor="end">{escape(_md(pts[-1][0]))}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-hidden="true"><defs>'
            f'<linearGradient id="{gid}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="{color}" stop-opacity=".28"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>'
            f'{ref_svg}<polygon points="{area}" fill="url(#{gid})"/>'
            f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>'
            f'{marks}<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="2.8" fill="{color}" stroke="#fff" stroke-width="1.2"/>{axis}</svg>')


def bar_chart(series, W=340, H=84, color=None, avg=False, keep=40):
    """多空淨部位柱狀圖：零軸以上（淨多）紅、以下（淨空）綠。"""
    pts = _clean(series)[-keep:]
    if len(pts) < 2:
        return ""
    vals = [v for _, v in pts]
    lo, hi = min(min(vals), 0), max(max(vals), 0)
    span = (hi - lo) or 1.0
    L, R, T, B = 2, 2, 6, 14
    zero = T + hi / span * (H - T - B)
    bw = (W - L - R) / len(pts)
    bars = ""
    for i, v in enumerate(vals):
        y = T + (hi - max(v, 0)) / span * (H - T - B)
        h = max(0.8, abs(v) / span * (H - T - B))
        bars += (f'<rect x="{L + i * bw + 0.6:.1f}" y="{(y if v >= 0 else zero):.1f}" width="{max(1, bw - 1.2):.1f}" '
                 f'height="{h:.1f}" rx="1" fill="{color or (UP if v > 0 else DN)}" opacity="{1 if i == len(vals) - 1 else .55}"/>')
    avg_svg = ""
    if avg:
        mean = sum(vals) / len(vals)
        ay = T + (hi - mean) / span * (H - T - B)
        avg_svg = (f'<line x1="{L}" x2="{W - R}" y1="{ay:.1f}" y2="{ay:.1f}" stroke="#F2A33A" stroke-width="1.3" stroke-dasharray="4 3"/>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-hidden="true">'
            f'<line x1="{L}" x2="{W - R}" y1="{zero:.1f}" y2="{zero:.1f}" stroke="#8B9BAB" stroke-width="1"/>{bars}{avg_svg}'
            f'<text x="{L}" y="{H - 3}" text-anchor="start">{escape(_md(pts[0][0]))}</text>'
            f'<text x="{W - R}" y="{H - 3}" text-anchor="end">{escape(_md(pts[-1][0]))}</text>'
            '</svg>')


def compare_chart(items, W=340, H=120):
    """多條走勢疊在一起，起點都設成 100，直接比誰漲得多。items=[(名稱, series)]"""
    rows = []
    for name, series in items:
        pts = _clean(series)
        if len(pts) >= 2 and pts[0][1]:
            rows.append((name, [(d, v / pts[0][1] * 100) for d, v in pts]))
    if not rows:
        return ""
    allv = [v for _, p in rows for _, v in p]
    lo, hi = _scale(allv + [100.0], 0.08)
    L, R, T, B = 30, 4, 6, 14
    n = max(len(p) for _, p in rows)

    def y_of(v):
        return T + (hi - v) / (hi - lo) * (H - T - B)

    grid = ""
    for f in (0, 0.5, 1):
        v = hi - f * (hi - lo)
        y = T + f * (H - T - B)
        grid += (f'<line x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}" stroke="#E3E9EF" stroke-width="1"/>'
                 f'<text x="{L - 3}" y="{y + 3:.1f}" text-anchor="end">{v:.0f}</text>')
    base = y_of(100.0)
    grid += f'<line x1="{L}" x2="{W - R}" y1="{base:.1f}" y2="{base:.1f}" stroke="#8B9BAB" stroke-width="1" stroke-dasharray="3 3"/>'
    lines, legend = "", ""
    for k, (name, pts) in enumerate(rows):
        color = LINE_COLORS[k % len(LINE_COLORS)]
        xs = [L + i * (W - L - R) / (len(pts) - 1) for i in range(len(pts))]
        pl = " ".join(f"{x:.1f},{y_of(v):.1f}" for x, (_, v) in zip(xs, pts))
        lines += (f'<polyline points="{pl}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>'
                  f'<circle cx="{xs[-1]:.1f}" cy="{y_of(pts[-1][1]):.1f}" r="2.4" fill="{color}"/>')
        legend += f'<span><i style="background:{color}"></i>{escape(name)} <b style="color:{_color(pts[-1][1] - 100)}">{pts[-1][1] - 100:+.1f}%</b></span>'
    first = rows[0][1]
    axis = (f'<text x="{L}" y="{H - 3}" text-anchor="start">{escape(_md(first[0][0]))}</text>'
            f'<text x="{W - R}" y="{H - 3}" text-anchor="end">{escape(_md(first[-1][0]))}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="近一個月走勢對照">{grid}{lines}{axis}</svg>'
            f'<div class="mb-leg">{legend}</div>')


def _range(series, fmt):
    vals = [v for _, v in _clean(series)]
    if len(vals) < 2:
        return ""
    return f"近月 低 {fmt(min(vals))}・高 {fmt(max(vals))}"


def _card(label, value, pct, chart, sub="", wide=False):
    pct_html = f'<span class="{_cls(pct)}">{_pct(pct)}</span>' if pct is not None else ""
    sub_html = f'<div class="r"><span>{escape(sub)}</span></div>' if sub else ""
    return (f'<div class="mb-ch{" wide" if wide else ""}"><small>{escape(label)}</small>'
            f'<div class="v"><b>{value}</b>{pct_html}</div>{chart}{sub_html}</div>')


def _chip(name, value):
    return (f'<span class="mb-chip">{escape(name)} <b style="color:{_color(value)}">{value:+,.1f} 億</b></span>')


def _money_html(flows):
    """資金面：三大法人買賣超、成交金額、融資餘額（證交所全市場統計，單位億元）。"""
    if not flows:
        return ""
    out = []
    inst = flows.get("inst") or []
    if len(inst) >= 2:
        day, last = inst[-1]
        total_series = [(d, r["total"]) for d, r in inst]
        foreign_series = [(d, r["foreign"]) for d, r in inst]
        f_sum = sum(v for _, v in foreign_series)
        out.append(
            f'<div class="mb-ch wide"><small>三大法人合計買賣超（{escape(_md(day))}，億元）</small>'
            f'<div class="v"><b style="color:{_color(last["total"])}">{last["total"]:+,.1f} 億</b></div>'
            f'<div class="mb-chips">{_chip("外資", last["foreign"])}{_chip("投信", last["trust"])}{_chip("自營商", last["dealer"])}</div>'
            f'{bar_chart(total_series, H=84, keep=12)}'
            f'<div class="r"><span>近 {len(inst)} 個交易日・外資累計 {f_sum:+,.1f} 億</span></div></div>')
    turn = flows.get("turnover") or []
    if len(turn) >= 5:
        last_t = turn[-1][1]
        base = [v for _, v in turn[-6:-1]]
        ratio = f"・為前五日均額的 {last_t / (sum(base) / len(base)) * 100:.0f}%" if base and sum(base) else ""
        out.append(
            f'<div class="mb-ch wide"><small>全市場成交金額（上市，億元）</small>'
            f'<div class="v"><b>{last_t:,.0f} 億</b></div>'
            f'{bar_chart(turn, H=84, color="#1c5a86", avg=True, keep=22)}'
            f'<div class="r"><span>{escape(_md(turn[-1][0]))} 資料{ratio}・虛線＝近一個月平均</span></div></div>')
    margin = flows.get("margin") or []
    if len(margin) >= 3:
        cur, prev = margin[-1][1], margin[-2][1]
        first = margin[0][1]
        out.append(_card("融資餘額（億元）", f"{cur:,.0f}", (cur / prev - 1) * 100 if prev else None,
                         area_chart(margin, lambda x: f"{x:,.0f}", W=340, H=84),
                         f"近 {len(margin)} 日{'增加' if cur >= first else '減少'} {abs(cur - first):,.0f} 億", wide=True))
    if not out:
        return ""
    return f'<div class="mb-sec">資金面</div><div class="mb-cards">{"".join(out)}</div>'


def _stock_link(code, name, tab="chips"):
    return (f'<a class="mb-nm" href="/web/stock-analysis?code={escape(str(code))}&tab={tab}" data-app-nav="1">'
            f'<b>{escape(str(name))}</b><small>{escape(str(code))}</small></a>')


def _hbars(items, fmt, color, empty="目前沒有資料"):
    """橫條排行：items=[(code, name, value, sub)]，條長依絕對值。"""
    if not items:
        return f'<p class="mb-empty" style="padding:8px">{escape(empty)}</p>'
    top = max(abs(v) for _c, _n, v, _s in items) or 1
    rows = ""
    for code, name, value, sub in items:
        w = max(4, min(100, abs(value) / top * 100))
        rows += (f'<div class="mb-hb">{_stock_link(code, name)}'
                 f'<span class="mb-bar"><s style="width:{w:.0f}%;background:{color}"></s></span>'
                 f'<span class="mb-hv" style="color:{color}">{escape(fmt(value))}<small>{escape(sub)}</small></span></div>')
    return rows


def _focus_html(focus):
    """今日焦點：昨天資金集中的個股、昨夜美股龍頭、重大訊息與總經新聞（全是已發生的事實）。"""
    if not focus:
        return ""
    out = []
    val = focus.get("value") or []
    if val:
        items = [(r["code"], r["name"], r["value"] / 1e8, f'{r["pct"]:+.2f}%' if r.get("pct") is not None else "")
                 for r in val]
        out.append(f'<div class="mb-ch wide"><small>成交金額最大（{escape(_md(focus.get("day")))}，億元）</small>'
                   f'{_hbars(items, lambda v: f"{v:,.0f} 億", "#1c5a86")}</div>')
    day = focus.get("inst_day")
    buys, sells = focus.get("buys") or [], focus.get("sells") or []
    if buys or sells:
        b = [(r["code"], r["name"], r["amt"], f'{r["lots"]:+,} 張') for r in buys]
        s = [(r["code"], r["name"], r["amt"], f'{r["lots"]:+,} 張') for r in sells]
        out.append(f'<div class="mb-ch wide"><small>三大法人買超最多（{escape(_md(day))}，估算金額）</small>'
                   f'{_hbars(b, lambda v: f"{v:+,.1f} 億", UP)}</div>')
        out.append(f'<div class="mb-ch wide"><small>三大法人賣超最多（{escape(_md(day))}，估算金額）</small>'
                   f'{_hbars(s, lambda v: f"{v:+,.1f} 億", DN)}</div>')
    lock = focus.get("lock") or []
    if lock:
        rows = "".join(
            f'<div class="mb-hb">{_stock_link(r["code"], r["name"])}<span></span>'
            f'<span class="mb-hv" style="color:{UP}">連買 {r["streak"]} 天<small>累計 {r["lots"]:,} 張</small></span></div>'
            for r in lock)
        out.append(f'<div class="mb-ch wide"><small>三大法人連續買超（最新一天仍在買）</small>{rows}</div>')
    us = focus.get("us") or []
    if us:
        chips = "".join(f'<span class="mb-chip">{escape(n)} <b style="color:{_color(p)}">{p:+.2f}%</b></span>'
                        for n, p in us if p is not None)
        out.append(f'<div class="mb-ch wide"><small>昨夜美股半導體龍頭</small><div class="mb-chips" style="margin-top:6px">{chips}</div></div>')
    sec = f'<div class="mb-sec">昨天資金動向（個股）</div><div class="mb-cards">{"".join(out)}</div>' if out else ""
    news = ""
    evs = focus.get("events") or []
    items = focus.get("news") or []
    lines = ""
    for ev in evs:
        title = str(ev.get("title") or "")
        title = title if len(title) <= 46 else title[:45] + "…"
        lines += (f'<div class="mb-nw"><a href="/web/stock-analysis?code={escape(str(ev.get("code")))}" data-app-nav="1">'
                  f'<b>{escape(str(ev.get("name") or ev.get("code")))}</b><small>{escape(str(ev.get("code")))}'
                  f'・{escape(_md(ev.get("day")))} {escape(str(ev.get("time") or ""))}</small>'
                  f'<span>{escape(title)}</span></a></div>')
    for it in items:
        src = f"（{it['source']}）" if it.get("source") else ""
        inner = f'<b>總經</b><small>{escape(src)}</small><span>{escape(str(it["title"]))}</span>'
        link = it.get("link")
        lines += (f'<div class="mb-nw"><a href="{escape(link)}" target="_blank" rel="noopener noreferrer">{inner}</a></div>'
                  if link else f'<div class="mb-nw"><a>{inner}</a></div>')
    if lines:
        news = f'<div class="mb-sec">重大訊息與新聞</div><div class="mb-ch wide">{lines}</div>'
    if not (sec or news):
        return ""
    foot = '<p class="mb-note">以上都是昨天已發生的資料，不代表今天會延續，也不是買賣建議；法人金額為買賣超張數 × 收盤價的估算。</p>'
    return sec + news + foot


def render_sheet(data):
    """data: {'quotes': {symbol: {'label','close','pct','series'}}, 'us_date','futures','fx','today'}"""
    q = data.get("quotes") or {}
    if not any((v or {}).get("close") is not None for v in q.values()):
        return ""

    def card(sym, digits=2, suffix="", ref=None, ref_label="", label=None):
        v = q.get(sym) or {}
        if v.get("close") is None:
            return ""
        fmt = (lambda x: f"{x:,.{digits}f}{suffix}")
        return _card(label or v.get("label") or sym, fmt(v["close"]), v.get("pct"),
                     area_chart(v.get("series"), fmt, ref, ref_label), _range(v.get("series"), fmt))

    date_text = escape(str(data.get("today") or ""))
    us_date = data.get("us_date")
    head = (f'<div class="mb-head"><small>{date_text}'
            f'{f"・美股資料 {escape(us_date)} 收盤" if us_date else ""}</small></div>')
    compare = compare_chart([((q.get(s) or {}).get("label") or s, (q.get(s) or {}).get("series"))
                             for s in ("^SOX", "^IXIC", "^GSPC", "^DJI", "^TWII")])
    compare_html = (f'<div class="mb-sec">近一個月走勢對照（起點＝100）</div><div class="mb-cmp">{compare}</div>'
                    if compare else "")
    us = "".join((card("^SOX"), card("^IXIC"), card("^GSPC"), card("^DJI")))
    risk = "".join((card("^VIX", ref=20.0, ref_label="20"), card("^TNX", 3, "%"),
                    card("DX-Y.NYB"), card("BZ=F")))
    tw = []
    twii = q.get("^TWII") or {}
    if twii.get("close") is not None:
        tw.append(_card("台灣加權指數", f"{twii['close']:,.2f}", twii.get("pct"),
                        area_chart(twii.get("series"), lambda x: f"{x:,.0f}", W=340, H=84),
                        _range(twii.get("series"), lambda x: f"{x:,.0f}"), wide=True))
    tw.append(card("TSM", label="台積電 ADR"))
    fx = data.get("fx") or {}
    if fx.get("rate") is not None:
        tw.append(_card("美元／台幣", f"{fx['rate']:.3f}", fx.get("pct"),
                        area_chart(fx.get("series"), lambda x: f"{x:.2f}"),
                        _range(fx.get("series"), lambda x: f"{x:.2f}")))
    adr_vs = compare_chart([("台積電 ADR", (q.get("TSM") or {}).get("series")),
                            ("台股 2330", (q.get("2330.TW") or {}).get("series"))], H=96)
    if adr_vs:
        tw.append(f'<div class="mb-ch wide"><small>台積電 ADR 與台股走勢對照（起點＝100）</small>{adr_vs}</div>')
    fut = data.get("futures") or {}
    if fut.get("net") is not None:
        chg = fut.get("change")
        sub = (f"{_md(fut.get('day'))} 資料" + (f"・較前一日 {chg:+,} 口" if chg is not None else "")
               + "・零軸以上淨多、以下淨空")
        tw.append(_card("外資台指期淨部位", f"{fut['net']:+,} 口", None, bar_chart(fut.get("series")),
                        sub, wide=True))
    money = _money_html(data.get("flows"))
    return (head + compare_html
            + f'<div class="mb-sec">昨夜美股</div><div class="mb-cards">{us}</div>'
            + f'<div class="mb-sec">風險與商品</div><div class="mb-cards">{risk}</div>'
            + f'<div class="mb-sec">台股相關</div><div class="mb-cards">{"".join(tw)}</div>'
            + money
            + _focus_html(data.get("focus"))
            + '<p class="mb-note">資料來自公開行情（Yahoo、證交所、期交所），僅供參考，不是預測或買賣建議。</p>')


MB_CSS = """
#hv2 .mb-fab>input{position:absolute!important;left:0!important;top:0!important;width:1px!important;height:1px!important;min-width:0!important;margin:0!important;padding:0!important;border:0!important;opacity:0;pointer-events:none;-webkit-appearance:none;appearance:none}
#hv2 .mb-bubble{position:fixed;left:16px;bottom:calc(env(safe-area-inset-bottom,0px) + 96px);z-index:900;display:flex;align-items:center;gap:6px;height:48px;padding:0 16px 0 12px;border-radius:24px;background:linear-gradient(135deg,#16466b,#0b2540);color:#fff;font-size:14px;font-weight:900;box-shadow:0 8px 24px rgba(14,34,53,.32);cursor:pointer;-webkit-tap-highlight-color:transparent}
#hv2 .mb-bubble svg{width:22px;height:22px;fill:none;stroke:#fff;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#hv2 .mb-bubble i{position:absolute;top:6px;right:8px;width:9px;height:9px;border-radius:50%;background:#ff6a6a;border:2px solid #0b2540}
#hv2 .mb-fab.seen .mb-bubble i{display:none}
#hv2 .mb-fab.bounce .mb-bubble{animation:mb-bounce 1.1s ease .6s both}
@keyframes mb-bounce{0%{transform:translateY(30px) scale(.6);opacity:0}45%{transform:translateY(-8px) scale(1.04);opacity:1}65%{transform:translateY(0) scale(.98)}80%{transform:translateY(-3px)}100%{transform:none}}
#hv2 .mb-scrim{position:fixed;inset:0;z-index:1000;background:rgba(10,20,30,.38);opacity:0;pointer-events:none;transition:opacity .28s}
#hv2 .mb-sheet{position:fixed;left:0;right:0;bottom:0;z-index:1001;max-height:82vh;display:flex;flex-direction:column;padding:8px 14px calc(env(safe-area-inset-bottom,0px) + 16px);border-radius:22px 22px 0 0;background:var(--st-surface,#fff);box-shadow:0 -10px 30px rgba(10,20,30,.18);transform:translateY(105%);visibility:hidden;pointer-events:none;transition:transform .28s cubic-bezier(.22,.8,.26,1),visibility 0s linear .32s}
#hv2 #mb-open:checked~.mb-scrim{opacity:1;pointer-events:auto}
#hv2 #mb-open:checked~.mb-sheet{transform:none;visibility:visible;pointer-events:auto;transition:transform .28s cubic-bezier(.22,.8,.26,1),visibility 0s}
#hv2 #mb-open:checked~.mb-bubble{opacity:0;pointer-events:none}
#hv2 .mb-grab{width:38px;height:5px;border-radius:3px;background:var(--st-sep,#d6dde4);margin:0 auto 8px}
#hv2 .mb-sheet-h{display:flex;align-items:center;justify-content:space-between;margin:0 0 10px}
#hv2 .mb-sheet-h b{font-size:16px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mb-sheet-h label{width:32px;height:32px;border-radius:50%;display:grid;place-items:center;background:var(--st-soft,#f1f5f8);color:var(--st-ink-soft,#4d6074);font-size:15px;cursor:pointer}
#hv2 .mb-body{overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch}
#hv2 .mb-sec{font-size:12px;font-weight:700;color:var(--st-ink-faint,#8b9bab);margin:16px 2px 8px;display:flex;align-items:center;gap:6px}
#hv2 .mb-sec:before{content:"";width:4px;height:12px;border-radius:2px;background:#1c5a86}
#hv2 .mb-up{color:var(--st-up,#e5383b)!important}#hv2 .mb-dn{color:var(--st-down,#0b8f55)!important}
#hv2 .mb-head{padding:2px 2px 4px}
#hv2 .mb-head b{display:block;font-size:20px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mb-head small{font-size:11.5px;color:var(--st-ink-faint,#8b9bab)}
#hv2 .mb-cmp{background:var(--st-soft,#f6f8fb);border-radius:16px;padding:12px 12px 8px}
#hv2 .mb-cmp svg,#hv2 .mb-ch svg{display:block;width:100%;height:auto}
#hv2 .mb-leg{display:flex;flex-wrap:wrap;gap:4px 12px;margin-top:6px;font-size:11.5px;color:var(--st-ink-soft,#6b7c8e)}
#hv2 .mb-leg i{display:inline-block;width:10px;height:3px;border-radius:2px;margin-right:4px;vertical-align:middle}
#hv2 .mb-leg b{font-family:Inter,sans-serif;font-weight:800}
#hv2 .mb-cards{display:grid;grid-template-columns:1fr 1fr;gap:8px}
#hv2 .mb-ch{background:var(--st-soft,#f6f8fb);border-radius:14px;padding:10px 10px 6px;min-width:0}
#hv2 .mb-ch.wide{grid-column:1/-1}
#hv2 .mb-ch small{display:block;font-size:11.5px;color:var(--st-ink-soft,#6b7c8e)}
#hv2 .mb-ch .v{display:flex;align-items:baseline;justify-content:space-between;gap:6px;margin:2px 0 4px}
#hv2 .mb-ch .v b{font-size:18px;font-weight:800;color:var(--st-ink,#1d2939)}
#hv2 .mb-ch .v span{font-size:12px;font-weight:800}
#hv2 .mb-ch .r{display:flex;justify-content:space-between;font-size:10.5px;color:var(--st-ink-faint,#8b9bab);margin-top:2px}
#hv2 .mb-ch text,#hv2 .mb-cmp text{font-size:9px;fill:#8b9bab;font-family:Inter,sans-serif}
#hv2 .mb-chips{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 6px}
#hv2 .mb-chip{background:var(--st-surface,#fff);border-radius:10px;padding:3px 8px;font-size:11.5px;color:var(--st-ink-soft,#6b7c8e)}
#hv2 .mb-chip b{font-family:Inter,sans-serif;font-weight:800}
#hv2 .mb-hb{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,.8fr) 78px;align-items:center;gap:8px;padding:7px 0;border-top:1px solid rgba(139,155,171,.18)}
#hv2 .mb-hb:first-of-type{border-top:0}
#hv2 .mb-nm{display:block;min-width:0;text-decoration:none;color:var(--st-ink,#1d2939)}
#hv2 .mb-nm b{font-size:13.5px;font-weight:800}#hv2 .mb-nm small{display:inline;margin-left:4px;font-size:10.5px}
#hv2 .mb-bar{display:block;height:8px;border-radius:4px;background:rgba(139,155,171,.15);overflow:hidden}
#hv2 .mb-bar s{display:block;height:100%;border-radius:4px;text-decoration:none}
#hv2 .mb-hv{text-align:right;font-family:Inter,"Noto Sans TC",sans-serif;font-weight:800;font-size:12.5px;white-space:nowrap}
#hv2 .mb-hv small{display:block;font-size:10px;font-weight:600;color:var(--st-ink-faint,#8b9bab)}
#hv2 .mb-nw{padding:9px 0;border-top:1px solid rgba(139,155,171,.18)}#hv2 .mb-nw:first-child{border-top:0}
#hv2 .mb-nw a{display:block;text-decoration:none;color:var(--st-ink,#1d2939)}
#hv2 .mb-nw b{font-size:13px;font-weight:800}#hv2 .mb-nw small{display:inline;margin-left:6px;font-size:10.5px}
#hv2 .mb-nw span{display:block;font-size:12.5px;line-height:1.5;color:var(--st-ink-soft,#4d6074);margin-top:2px}
#hv2 .mb-note{font-size:11px;line-height:1.6;color:var(--st-ink-faint,#8b9bab);margin:14px 2px 4px}
#hv2 .mb-empty{padding:24px 8px;text-align:center;color:var(--st-ink-faint,#8b9bab);font-size:13px}
#hv2 .mb-bubble{padding-right:8px}
#app-page-content #hv2 button.mb-x{display:grid!important;place-items:center;background:rgba(255,255,255,.18)!important;color:#fff!important;-webkit-text-fill-color:#fff!important;margin-left:4px;width:28px;height:28px;border:0;border-radius:50%;background:rgba(255,255,255,.18);color:#fff;font-size:12px;font-weight:900;line-height:28px;padding:0;cursor:pointer}
#hv2 .mb-bye{margin:8px 0 6px;text-align:center;font-size:11px;font-weight:600;color:var(--st-ink-faint,#8b9bab)}
#app-page-content #hv2 button.mb-done{display:flex!important;align-items:center;justify-content:center;text-align:center!important;margin:0!important;padding:0 12px!important;width:100%!important;background:#0b2540!important;color:#fff!important;-webkit-text-fill-color:#fff!important;border:0!important;border-radius:14px!important;flex:none;height:46px!important;font-size:14.5px!important;font-weight:900!important;cursor:pointer}
#hv2 img.mb-init{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none}
#hv2 .mb-fab.gone .mb-bubble{display:none}
#hv2 .mb-toast{position:fixed;left:24px;right:24px;bottom:calc(env(safe-area-inset-bottom,0px) + 100px);z-index:1100;display:none;align-items:center;justify-content:center;gap:12px;padding:11px 14px;border-radius:12px;background:#1d2939;color:#fff;font-size:12.5px;font-weight:700}
#hv2 .mb-toast.on{display:flex}
#app-page-content #hv2 .mb-toast button{background:none!important;color:#8fd1ff!important;-webkit-text-fill-color:#8fd1ff!important;border:0;background:none;color:#8fd1ff;font-size:12.5px;font-weight:900;padding:0}
@media(min-width:700px){#hv2 .mb-sheet{left:50%;right:auto;width:520px;margin-left:-260px}}
@media(prefers-reduced-motion:reduce){#hv2 .mb-fab.bounce .mb-bubble{animation:none}#hv2 .mb-sheet{transition:none}}
"""


_JS_INIT = "var f=this.closest('[data-mb-fab]');var d=new Date(),k=d.getFullYear()+'-'+(d.getMonth()+1)+'-'+d.getDate();try{if(localStorage.getItem('sb_mb_gone')===k)f.classList.add('gone')}catch(e){}"
_JS_DISMISS = "event.preventDefault();event.stopPropagation();var f=this.closest('[data-mb-fab]');var d=new Date(),k=d.getFullYear()+'-'+(d.getMonth()+1)+'-'+d.getDate();f.querySelector('#mb-open').checked=false;f.classList.add('gone');try{localStorage.setItem('sb_mb_gone',k)}catch(e){}var t=f.querySelector('[data-mb-toast]');t.classList.add('on');clearTimeout(window._mbT);window._mbT=setTimeout(function(){t.classList.remove('on')},5000);return false"
_JS_UNDO = "event.preventDefault();var f=this.closest('[data-mb-fab]');f.classList.remove('gone');try{localStorage.removeItem('sb_mb_gone')}catch(e){}f.querySelector('[data-mb-toast]').classList.remove('on');return false"


def placeholder(body=None):
    """body 有值＝伺服器已備好內容，直接嵌入；沒有就由 morning-brief.js 補抓。
    收起／復原的程式直接寫在按鈕上（不靠 morning-brief.js），這樣即使手機還拿著舊版 js 也照樣能按。"""
    inner = body or '<p class="mb-empty">早報整理中…</p>'
    ready = ' data-mb-loaded="1"' if body else ""
    return (f'<style>{MB_CSS}</style><div class="mb-fab" data-mb-fab>'
            '<img alt="" width="1" height="1" class="mb-init" '
            'src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==" '
            f'onload="{_JS_INIT}">'
            '<input type="checkbox" id="mb-open" aria-label="打開早報">'
            '<label for="mb-open" class="mb-bubble" data-no-haptic><svg viewBox="0 0 24 24" aria-hidden="true">'
            '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4"/></svg>早報<i aria-hidden="true"></i>'
            f'<button type="button" class="mb-x" onclick="{_JS_DISMISS}" aria-label="收起今天的早報" data-no-haptic>✕</button></label>'
            '<label for="mb-open" class="mb-scrim" aria-hidden="true"></label>'
            '<div class="mb-sheet" role="dialog" aria-label="盤前早報"><div class="mb-grab" data-mb-grab></div>'
            '<div class="mb-sheet-h" data-mb-grab><b>盤前早報</b>'
            '<label for="mb-open" aria-label="關閉" data-no-haptic>✕</label></div>'
            f'<div class="mb-body" data-mb-body{ready}>{inner}</div>'
            '<p class="mb-bye">今天不會再出現，下個開盤日 05:00 自動回來</p>'
            f'<button type="button" class="mb-done" onclick="{_JS_DISMISS}" data-no-haptic>看完了，收起今天的早報</button></div>'
            '<div class="mb-toast" data-mb-toast role="status">早報已收起，下個開盤日 05:00 回來 '
            f'<button type="button" onclick="{_JS_UNDO}" data-no-haptic>復原</button></div></div>')
