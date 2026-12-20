"""個股分析頁（新版）：精簡版頭、評分條、基本面圖表、三大法人圖。

排版沿用站內主題變數（--st-*），跟其他頁一致；數字都是頁面已經拿到的資料，缺值顯示「—」。
"""
from __future__ import annotations

import html

W_BAR = 320


def _num(v, d=1):
    return "—" if v is None else f"{v:,.{d}f}"


def _signed_cls(v):
    return "sp-up" if v and v > 0 else "sp-down" if v and v < 0 else ""


# ───────────── 版頭 ─────────────

def head(name, code, price, pct, date_txt, mine=None):
    """mine=(股數, 損益%) 或 None。"""
    cls = _signed_cls(pct)
    arrow = "▲" if pct and pct > 0 else "▼" if pct and pct < 0 else ""
    px = "—" if price is None else f"{price:,.2f}".rstrip("0").rstrip(".") if price < 1000 else f"{price:,.0f}"
    chg = "" if pct is None else f'<span class="{cls}">{arrow}{abs(pct):.2f}%</span>'
    mine_html = ""
    if mine:
        sh, pnl = mine
        pc = _signed_cls(pnl)
        mine_html = (f'<div class="sp-mine"><span>持有 <b>{sh:,.0f}</b> 股</span>'
                     f'<span>損益 <b class="{pc}">{pnl:+.1f}%</b></span></div>')
    back = ('<a class="sp-back" href="/web/stocks" data-no-haptic '
            'onclick="try{if(history.length>1&&((history.state&&history.state.stockbotApp)||document.referrer.indexOf(location.origin+\'/\')===0)){history.back();return false}}catch(e){}">‹ 返回上一頁</a>')
    return (f'<header class="sp-head">{back}<div class="sp-nm"><h1>{html.escape(name)}</h1><span>{html.escape(code)}</span></div>'
            f'<div class="sp-px"><b class="{cls}">{html.escape(px)}</b>{chg}<small>{html.escape(date_txt)}</small></div>'
            f'{mine_html}</header>')


# ───────────── 綜合評分 ─────────────

def factors(score_total, rows):
    """rows=[(名稱, 分數, 滿分)]。只畫分數條，不寫說明。"""
    if not rows and score_total is None:
        return '<p class="sp-empty">目前沒有可用的評分資料。</p>'
    bars = ""
    for name, v, mx in rows:
        pct = 0 if v is None or not mx else max(0, min(100, v / mx * 100))
        tone = "hi" if pct >= 70 else "lo" if pct < 50 else ""
        bars += (f'<div class="sp-fr"><span>{html.escape(str(name))}</span><i><b class="{tone}" style="width:{pct:.0f}%"></b></i>'
                 f'<em>{_num(v, 0)}<small>/{_num(mx, 0)}</small></em></div>')
    head_ = ""
    if score_total is not None:
        head_ = f'<div class="sp-score"><b>{score_total:.0f}</b><span>/ 100</span></div>'
    return head_ + bars


# ───────────── 三大法人圖 ─────────────

def inst_chart(rows):
    """rows=[(date, 外資, 投信, 自營商, 合計)] 張，由新到舊（最多 20 日）。"""
    rows = [r for r in rows if r]
    if not rows:
        return '<p class="sp-empty">三大法人資料整理中，稍後重新整理就會出現。</p>'
    data = list(reversed(rows[:20]))
    parts = [(r[1] or 0, r[2] or 0, r[3] or 0) for r in data]
    mx = max(abs(a) + abs(b) + abs(c) for a, b, c in parts) or 1
    W, H = 340, 124
    mid = H / 2
    bw = W / len(parts)
    bars = ""
    for i, (f, t, d) in enumerate(parts):
        x, w = i * bw + bw * .17, bw * .66
        pos = neg = 0.0
        for v, col in ((f, "var(--st-accent,#2f6fdb)"), (t, "#f59e0b"), (d, "#8b5cf6")):
            h = abs(v) / mx * (mid - 6)
            if v >= 0:
                y = mid - pos - h
                pos += h
            else:
                y = mid + neg
                neg += h
            if h > 0:
                bars += f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{max(h, .6):.1f}" fill="{col}" rx="1"/>'
    first, last = data[0][0], data[-1][0]
    md = lambda d: str(d)[5:].replace("-", "/") if len(str(d)) >= 10 else str(d)
    axis = (f'<text x="0" y="{H - 1}" class="sp-ax">{md(first)}</text>'
            f'<text x="{W}" y="{H - 1}" text-anchor="end" class="sp-ax">{md(last)}</text>')
    svg = (f'<svg viewBox="0 0 {W} {H}" class="sp-svg" role="img" aria-label="近 20 日三大法人買賣超">'
           f'<line x1="0" x2="{W}" y1="{mid}" y2="{mid}" class="sp-zero"/>{bars}{axis}</svg>')
    sums = [sum(r[j] or 0 for r in rows[:5]) for j in (1, 2, 3)]
    tiles = "".join(
        f'<div><span>{n} 近 5 日</span><b class="{_signed_cls(v)}">{v:+,.0f}</b></div>'
        for n, v in zip(("外資", "投信", "自營商"), sums))
    return ('<div class="sp-legend"><span><i style="background:var(--st-accent,#2f6fdb)"></i>外資</span>'
            '<span><i style="background:#f59e0b"></i>投信</span><span><i style="background:#8b5cf6"></i>自營商</span>'
            f'<em>近 {len(data)} 日・張</em></div>{svg}<div class="sp-tiles">{tiles}</div>')


# ───────────── 基本面圖表 ─────────────

_ICONS = {
    "rev": '<path d="M4 19V10M10 19V5M16 19v-7M22 19H2"/>',
    "eps": '<circle cx="12" cy="12" r="9"/><path d="M12 7v10M9 9.5h4.5a2 2 0 0 1 0 4H10a2 2 0 0 0 0 4H15"/>',
    "gm": '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>',
}


def _icon(key):
    return (f'<i class="sp-ic"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="2.4" stroke-linecap="round">{_ICONS[key]}</svg></i>')


def _pair_bars(vals, cmp, labels, fmt, h=100):
    n = len(vals)
    peak = max([v for v in vals if v is not None] + [v for v in (cmp or []) if v is not None] + [0.01]) * 1.22
    bw = W_BAR / n
    base = h - 16
    out = ""
    for i, v in enumerate(vals):
        x, w = i * bw + bw * .14, bw * .72
        c = cmp[i] if cmp and cmp[i] is not None else None
        if c is not None and c > 0:
            ch = c / peak * (base - 6)
            out += f'<rect x="{x:.1f}" y="{base - ch:.1f}" width="{w:.1f}" height="{ch:.1f}" fill="var(--st-sep,#d5dde5)" rx="2"/>'
        if v is not None:
            hh = abs(v) / peak * (base - 6)
            col = "var(--st-up,#D93025)" if i == n - 1 else "var(--st-accent,#1c5a86)"
            wi, xi = (w * .62, x + w * .19) if c is not None else (w, x)
            out += f'<rect x="{xi:.1f}" y="{base - hh:.1f}" width="{wi:.1f}" height="{max(hh, 1):.1f}" fill="{col}" rx="2"/>'
    out += "".join(f'<text x="{i * bw + bw / 2:.1f}" y="{h - 3}" text-anchor="middle" class="sp-ax">{html.escape(l)}</text>'
                   for i, l in enumerate(labels))
    if vals[-1] is not None:
        lh = abs(vals[-1]) / peak * (base - 6)
        out += (f'<text x="{(n - 1) * bw + bw / 2:.1f}" y="{base - lh - 4:.1f}" text-anchor="middle" '
                f'class="sp-vl">{html.escape(fmt(vals[-1]))}</text>')
    return f'<svg viewBox="0 0 {W_BAR} {h}" class="sp-svg" aria-hidden="true">{out}</svg>'


def _lines(series, labels, h=100):
    pts = [v for s, _ in series for v in s if v is not None]
    if not pts:
        return ""
    lo, hi = min(pts) - 3, max(pts) + 3
    n = len(labels)
    out = ""
    for si, (s, col) in enumerate(series):
        coords = [(8 + i * (W_BAR - 16) / max(1, n - 1), (hi - v) / (hi - lo) * (h - 30) + 8)
                  for i, v in enumerate(s) if v is not None]
        if len(coords) < 2:
            continue
        out += (f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in coords)}" fill="none" stroke="{col}" '
                f'stroke-width="2.2" stroke-linejoin="round"/>')
        x, y = coords[-1]
        last = next(v for v in reversed(s) if v is not None)
        dy = 13 if si == 2 else -6
        out += (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{col}"/>'
                f'<text x="{x - 6:.1f}" y="{y + dy:.1f}" text-anchor="end" class="sp-vl" style="fill:{col}">{last:.1f}%</text>')
    out += "".join(f'<text x="{8 + i * (W_BAR - 16) / max(1, n - 1):.1f}" y="{h - 3}" text-anchor="middle" class="sp-ax">{html.escape(l)}</text>'
                   for i, l in enumerate(labels) if i % 2 == n % 2 or n < 5)
    return f'<svg viewBox="0 0 {W_BAR} {h}" class="sp-svg" aria-hidden="true">{out}</svg>'


def _fcard(icon, title, kw, kw_tone, legend, chart, note=""):
    return (f'<div class="sp-fc"><div class="sp-fh">{_icon(icon)}<b>{html.escape(title)}</b>'
            f'<span class="sp-kw {kw_tone}">{html.escape(kw)}</span></div>'
            f'<div class="sp-legend">{legend}</div>{chart}'
            + (f'<p class="sp-note">{html.escape(note)}</p>' if note else "") + '</div>')


def render_fund(rev_rows, quarters):
    """rev_rows=[(period, 月營收(千元), 年增%)] 由舊到新；quarters=[(年, 季, margins dict)] 由舊到新。"""
    out = ""
    rows = [r for r in rev_rows if r[1]]
    if rows:
        rows = rows[-12:]
        cur = [r[1] / 1e5 for r in rows]
        prev = [(r[1] / (1 + r[2] / 100)) / 1e5 if r[2] is not None and r[2] > -99 else None for r in rows]
        labels = [f"{int(str(r[0])[-2:])}月" if str(r[0])[-2:].isdigit() else str(r[0]) for r in rows]
        yoy = rows[-1][2]
        streak = 0
        for r in reversed(rows):
            if r[2] is not None and r[2] > 0:
                streak += 1
            else:
                break
        kw = "年增資料不足" if yoy is None else f"年增 {yoy:+.0f}%" + (f"・連 {streak} 月成長" if streak >= 3 else "")
        legend = ('<span><i style="background:var(--st-accent,#1c5a86)"></i>當月</span>'
                  '<span><i style="background:var(--st-sep,#d5dde5)"></i>去年同月</span><em>億元</em>')
        out += _fcard("rev", "月營收", kw, "up" if yoy and yoy > 0 else "down" if yoy and yoy < 0 else "",
                      legend, _pair_bars(cur, prev, labels, lambda v: f"{v:,.1f}"),
                      "" if len(rows) >= 6 else "月營收歷史從上線起每月累積，之後會越來越完整。")
    if quarters:
        import quarterly_financials as qf
        qs = [(y, s, qf.margins(v)) for y, s, v in quarters]
        labels = [f"{(y + 1911) % 100:02d}Q{s}" for y, s, _ in qs]
        eps = [m["eps"] for _, _, m in qs]
        eps_prev = [eps[i - 4] if i >= 4 else None for i in range(len(eps))]
        valid = [e for e in eps if e is not None]
        ttm = sum(valid[-4:]) if len(valid) >= 4 else None
        legend = ('<span><i style="background:var(--st-accent,#1c5a86)"></i>本季</span>'
                  '<span><i style="background:var(--st-sep,#d5dde5)"></i>去年同季</span><em>元</em>')
        if valid:
            out += _fcard("eps", "每股盈餘 EPS", "近四季 " + (f"{ttm:.1f} 元" if ttm is not None else "資料不足"),
                          "up" if ttm and ttm > 0 else "", legend,
                          _pair_bars([e if e is not None else None for e in eps], eps_prev, labels, lambda v: f"{v:.1f}"))
        if any(m["gross"] is not None for _, _, m in qs):
            g = [m["gross"] for _, _, m in qs]
            o = [m["op"] for _, _, m in qs]
            nn = [m["net"] for _, _, m in qs]
            gv = [v for v in g if v is not None]
            trend = ""
            if len(gv) >= 4 and gv[-1] > gv[-2] > gv[-3] > gv[-4]:
                trend = "・連 3 季上升"
            elif len(gv) >= 2:
                trend = "・較上季 " + ("上升" if gv[-1] > gv[-2] else "下降" if gv[-1] < gv[-2] else "持平")
            legend = ('<span><i style="background:var(--st-up,#D93025)"></i>毛利率</span>'
                      '<span><i style="background:var(--st-accent,#1c5a86)"></i>營益率</span>'
                      '<span><i style="background:var(--st-down,#0B8F55)"></i>淨利率</span>')
            out += _fcard("gm", "三率", f"毛利率 {gv[-1]:.1f}%{trend}" if gv else "資料不足",
                          "up" if len(gv) >= 2 and gv[-1] > gv[-2] else "down" if len(gv) >= 2 and gv[-1] < gv[-2] else "",
                          legend, _lines([(g, "var(--st-up,#D93025)"), (o, "var(--st-accent,#1c5a86)"),
                                          (nn, "var(--st-down,#0B8F55)")], labels))
    if not out:
        return ('<p class="sp-empty">財報與營收資料整理中（第一次要從公開資訊觀測站補近兩年），稍後重新整理就會出現。</p>')
    return out + '<p class="sp-src">資料：證交所月營收、公開資訊觀測站綜合損益表；金融業只有 EPS。</p>'


def fund_placeholder(code):
    return (f'<div data-lazy-src="/web/api/stock-fund?code={html.escape(code)}">'
            '<p class="sp-empty">讀取基本面中…</p></div>')


PAGE_CSS = """
.sp-wrap{max-width:760px;margin:0 auto}
.sp-head{padding:4px 2px 2px}
.sp-back{display:inline-block;margin:0 0 6px -4px;padding:6px 12px 6px 8px;border-radius:999px;background:var(--st-card,#fff);font-size:13.5px;font-weight:800;color:var(--st-accent,#1c5a86)!important;text-decoration:none;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.sp-nm{display:flex;align-items:baseline;gap:8px}
.sp-nm h1{margin:0;font-size:22px;font-weight:900;color:var(--st-ink,#1d2939)}
.sp-nm span{font-size:14px;font-weight:600;color:var(--st-ink-faint,#94a3ae)}
.sp-px{display:flex;align-items:baseline;gap:10px;margin-top:2px}
.sp-px b{font-size:24px;font-weight:900;font-variant-numeric:tabular-nums;color:var(--st-ink,#1d2939)}
.sp-px span{font-size:14px;font-weight:800;font-variant-numeric:tabular-nums}
.sp-px small{margin-left:auto;font-size:11.5px;color:var(--st-ink-faint,#94a3ae)}
.sp-up{color:var(--st-up,#D93025)!important}.sp-down{color:var(--st-down,#0B8F55)!important}
.sp-mine{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}
.sp-mine span{font-size:12px;padding:4px 10px;border-radius:999px;background:var(--st-surface,#fff);box-shadow:inset 0 0 0 1px var(--st-sep,#e3e9ef);color:var(--st-ink-soft,#4d6074)}
.sp-mine b{font-weight:900;color:var(--st-ink,#1d2939)}
.sp-sec{margin:14px 0 0;scroll-margin-top:var(--sa-stick,124px)}
.sp-sec>h2{margin:0 0 8px;font-size:16px;font-weight:900;color:var(--st-ink,#1d2939)}
.sp-card{padding:14px;border-radius:var(--st-radius,16px);background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06));min-width:0}
.sp-fc{padding:12px 14px 10px;border-radius:var(--st-radius,16px);background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06))}
.sp-fc+.sp-fc{margin-top:10px}
.sp-fh{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.sp-fh b{font-size:14px;font-weight:900;color:var(--st-ink,#1d2939)}
.sp-ic{display:grid;place-items:center;width:26px;height:26px;border-radius:8px;background:var(--st-soft,#eef3f7);color:var(--st-accent,#1c5a86)}
.sp-kw{margin-left:auto;font-size:12px;font-weight:800;border-radius:999px;padding:3px 9px;background:var(--st-soft,#eef3f7);color:var(--st-ink-soft,#4d6074);white-space:nowrap}
.sp-kw.up{background:rgba(217,48,37,.1);color:var(--st-up,#D93025)}.sp-kw.down{background:rgba(11,143,85,.1);color:var(--st-down,#0B8F55)}
.sp-legend{display:flex;gap:12px;align-items:center;font-size:11px;font-weight:700;color:var(--st-ink-soft,#4d6074);margin-bottom:2px}
.sp-legend i{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:4px;vertical-align:-1px}
.sp-legend em{margin-left:auto;font-style:normal;color:var(--st-ink-faint,#94a3ae)}
.sp-svg{display:block;width:100%;height:auto;overflow:visible}
.sp-ax{font-size:9px;font-weight:600;fill:var(--st-ink-faint,#8b9bab)}
.sp-vl{font-size:10px;font-weight:800;fill:var(--st-up,#D93025)}
.sp-zero{stroke:var(--st-sep,#d5dde5);stroke-width:1}
.sp-tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:8px}
.sp-tiles div{padding:6px 8px;border-radius:10px;background:var(--st-soft,#f3f6f9)}
.sp-tiles span{display:block;font-size:10.5px;color:var(--st-ink-faint,#8b9bab);font-weight:600}
.sp-tiles b{font-size:14px;font-weight:900;font-variant-numeric:tabular-nums}
.sp-score{display:flex;align-items:baseline;gap:6px;margin-bottom:6px}
.sp-score b{font-size:28px;font-weight:900;color:var(--st-ink,#1d2939)}.sp-score span{font-size:12px;color:var(--st-ink-faint,#94a3ae)}
.sp-fr{display:grid;grid-template-columns:78px 1fr 40px;gap:8px;align-items:center;padding:4px 0}
.sp-fr span{white-space:nowrap;font-size:12.5px;font-weight:700;color:var(--st-ink-soft,#4d6074)}
.sp-fr i{height:8px;border-radius:5px;background:var(--st-soft,#eef3f7);overflow:hidden}
.sp-fr i b{display:block;height:100%;border-radius:5px;background:var(--st-accent,#1c5a86)}
.sp-fr i b.hi{background:var(--st-up,#D93025)}.sp-fr i b.lo{background:#f2a33a}.sp-fr em small{font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
.sp-fr em{font-style:normal;font-size:13px;font-weight:900;text-align:right;font-variant-numeric:tabular-nums}
.sp-empty,.sp-note,.sp-src{margin:4px 0;font-size:12px;line-height:1.6;color:var(--st-ink-faint,#94a3ae)}
.sp-src{margin-top:8px;font-size:10.5px}
.sp-foot{margin:14px 2px 0;font-size:11px;line-height:1.6;color:var(--st-ink-faint,#94a3ae)}
.sp-news a{color:inherit}
@media(max-width:360px){.sp-px b{font-size:21px}}
"""
