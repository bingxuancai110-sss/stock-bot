"""個股頁補強：技術面、走勢與風險、產業面、法人逐日明細。

只用頁面已經拿到的日線（get_realtime_stock 一年資料）、產業地圖快照與 inst_history，
不另打行情來源；算不出來的欄位顯示「—」，不拿預設值頂替。
"""
from __future__ import annotations

import html
from statistics import pstdev, stdev


def _clean(values):
    out = []
    for v in values or []:
        try:
            x = float(v)
        except (TypeError, ValueError):
            x = None
        out.append(x if x is not None and x == x and x > 0 else None)
    return out


def _series(stock):
    """回傳對齊的 (dates, closes, highs, lows, volumes)，只留收盤有效的日子。"""
    closes = _clean(stock.get("closes"))
    n = len(closes)
    dates = [str(d) for d in (stock.get("close_dates") or [])][-n:] if stock.get("close_dates") else [""] * n
    dates = ([""] * (n - len(dates))) + dates
    highs = _clean(stock.get("highs"))[-n:] if stock.get("highs") else []
    lows = _clean(stock.get("lows"))[-n:] if stock.get("lows") else []
    vols = list(stock.get("volumes") or [])[-n:]
    highs = highs if len(highs) == n else [None] * n
    lows = lows if len(lows) == n else [None] * n
    vols = vols if len(vols) == n else [None] * n
    rows = [(d, c, h or c, l or c, v) for d, c, h, l, v in zip(dates, closes, highs, lows, vols) if c]
    return ([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows],
            [r[3] for r in rows], [r[4] for r in rows])


def _ema(values, n):
    if len(values) < n:
        return []
    k = 2 / (n + 1)
    out = [sum(values[:n]) / n]
    for v in values[n:]:
        out.append(v * k + out[-1] * (1 - k))
    return [None] * (n - 1) + out


def rsi(closes, n=14):
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for a, b in zip(closes[:n], closes[1:n + 1]):
        gains += max(0, b - a)
        losses += max(0, a - b)
    avg_g, avg_l = gains / n, losses / n
    for a, b in zip(closes[n:], closes[n + 1:]):
        avg_g = (avg_g * (n - 1) + max(0, b - a)) / n
        avg_l = (avg_l * (n - 1) + max(0, a - b)) / n
    if avg_l == 0:
        return 100.0
    return 100 - 100 / (1 + avg_g / avg_l)


def kd(closes, highs, lows, n=9):
    """台股常用 KD(9,3,3)：K、D 從 50 起算。"""
    if len(closes) < n:
        return None, None
    k = d = 50.0
    for i in range(n - 1, len(closes)):
        hi, lo = max(highs[i - n + 1:i + 1]), min(lows[i - n + 1:i + 1])
        rsv = (closes[i] - lo) / (hi - lo) * 100 if hi > lo else 50
        k = k * 2 / 3 + rsv / 3
        d = d * 2 / 3 + k / 3
    return k, d


def macd(closes):
    if len(closes) < 35:
        return None
    e12, e26 = _ema(closes, 12), _ema(closes, 26)
    dif = [a - b for a, b in zip(e12, e26) if a is not None and b is not None]
    sig = _ema(dif, 9)
    if not sig or sig[-1] is None:
        return None
    prev_hist = dif[-2] - sig[-2] if len(dif) > 1 and sig[-2] is not None else None
    return {"dif": dif[-1], "signal": sig[-1], "hist": dif[-1] - sig[-1], "prev_hist": prev_hist}


def bollinger(closes, n=20):
    if len(closes) < n:
        return None
    sample = closes[-n:]
    mid = sum(sample) / n
    sd = pstdev(sample)
    up, low = mid + 2 * sd, mid - 2 * sd
    pos = (closes[-1] - low) / (up - low) * 100 if up > low else 50
    return {"mid": mid, "up": up, "low": low, "pos": pos, "width": (up - low) / mid * 100 if mid else None}


def ma(closes, n):
    return sum(closes[-n:]) / n if len(closes) >= n else None


def technicals(stock):
    dates, closes, highs, lows, vols = _series(stock)
    if len(closes) < 2:
        return None
    last = closes[-1]
    mas = {n: ma(closes, n) for n in (5, 10, 20, 60, 120, 240)}
    k, d = kd(closes, highs, lows)
    year = closes[-240:]
    hi52, lo52 = max(highs[-240:]), min(lows[-240:])
    valid_vols = [v for v in vols if isinstance(v, (int, float)) and v > 0]
    vol_ratio = None
    if len(valid_vols) >= 21 and isinstance(vols[-1], (int, float)) and vols[-1] > 0:
        base = sum(valid_vols[-21:-1]) / 20
        vol_ratio = vols[-1] / base if base else None
    align = None
    if all(mas[n] for n in (5, 20, 60)):
        if mas[5] > mas[20] > mas[60]:
            align = "多頭排列"
        elif mas[5] < mas[20] < mas[60]:
            align = "空頭排列"
        else:
            align = "均線糾結"
    return {"last": last, "mas": mas, "rsi": rsi(closes), "k": k, "d": d, "macd": macd(closes),
            "boll": bollinger(closes), "hi52": hi52, "lo52": lo52, "days": len(year),
            "pos52": (last - lo52) / (hi52 - lo52) * 100 if hi52 > lo52 else 50,
            "vol_ratio": vol_ratio, "align": align}


def price_stats(stock):
    dates, closes, _, _, _ = _series(stock)
    if len(closes) < 3:
        return None
    last = closes[-1]

    def move(n):
        return (last / closes[-1 - n] - 1) * 100 if len(closes) > n else None

    window = closes[-60:]
    lo, hi = min(window), max(window)
    moves = [(b / a - 1) * 100 for a, b in zip(closes[-21:], closes[-20:])]
    peak, dips = 0, []
    for c in closes[-120:]:
        peak = max(peak, c)
        dips.append((c / peak - 1) * 100)
    ups = [m for m in moves if m > 0]
    downs = [m for m in moves if m < 0]
    return {
        "m5": move(5), "m20": move(20), "m60": move(60), "m120": move(120),
        "lo": lo, "hi": hi, "last": last, "pos": (last - lo) / (hi - lo) * 100 if hi > lo else 50,
        "gap5": (last / ma(closes, 5) - 1) * 100 if ma(closes, 5) else None,
        "gap20": (last / ma(closes, 20) - 1) * 100 if ma(closes, 20) else None,
        "vol": stdev(moves) if len(moves) >= 10 else None,
        "mdd": min(dips) if dips else None, "dd_now": dips[-1] if dips else None,
        "up_avg": sum(ups) / len(ups) if ups else None, "down_avg": sum(downs) / len(downs) if downs else None,
        "strip": moves, "up_days": len(ups), "down_days": len(downs), "flat_days": len(moves) - len(ups) - len(downs),
        "since": dates[-len(window)] if dates and dates[-len(window)] else "",
    }


# ───────────── 畫面 ─────────────

def _pct(v, digits=1, signed=True):
    if v is None:
        return '<b>—</b>'
    cls = "spx-up" if v > 0 else "spx-down" if v < 0 else ""
    return f'<b class="{cls}">{v:+.{digits}f}%</b>' if signed else f'<b>{v:.{digits}f}%</b>'


def _num(v, digits=2):
    return "—" if v is None else f"{v:,.{digits}f}"


def _cell(label, value_html, note=""):
    note_html = f"<small>{html.escape(note)}</small>" if note else ""
    return f'<div class="spx-c"><span>{html.escape(label)}</span>{value_html}{note_html}</div>'


def render_moves(st):
    if not st:
        return '<p class="spx-empty">日線資料不足，暫時無法計算。</p>'
    strip = "".join(f'<i class="{"u" if m > 0 else "d" if m < 0 else ""}"></i>' for m in st["strip"])
    return (
        '<div class="spx-grid4">'
        + _cell("5 日", _pct(st["m5"])) + _cell("20 日", _pct(st["m20"]))
        + _cell("60 日", _pct(st["m60"])) + _cell("120 日", _pct(st["m120"])) + '</div>'
        '<div class="spx-range"><div class="spx-range-h"><span>近 60 日區間位置</span>'
        f'<small>低 {_num(st["lo"])}・高 {_num(st["hi"])}</small></div>'
        f'<div class="spx-scale"><i style="left:{st["pos"]:.1f}%"></i></div>'
        f'<div class="spx-range-f"><span>距 5 日線 {_pct(st["gap5"])}</span><span>距 20 日線 {_pct(st["gap20"])}</span></div></div>'
        '<div class="spx-grid4">'
        + _cell("日波動", _pct(st["vol"], 2, signed=False), "近 20 日")
        + _cell("最大回撤", _pct(st["mdd"]), "近 120 日")
        + _cell("平均漲幅", _pct(st["up_avg"], 2), "上漲日")
        + _cell("平均跌幅", _pct(st["down_avg"], 2), "下跌日") + '</div>'
        f'<div class="spx-strip-h"><span>近 20 日漲跌日</span><small>漲 {st["up_days"]}・平 {st["flat_days"]}・跌 {st["down_days"]}</small></div>'
        f'<div class="spx-strip">{strip}</div>'
        '<p class="spx-note">依日線收盤計算；日波動為每日漲跌幅的標準差，回撤是和當時為止最高價相比。</p>')


def _tag(text, tone=""):
    return f'<em class="spx-tag {tone}">{html.escape(text)}</em>'


def render_tech(t):
    if not t:
        return '<p class="spx-empty">日線資料不足，暫時無法計算技術指標。</p>'
    last, mas = t["last"], t["mas"]
    ma_cells = "".join(
        _cell(f"MA{n}", f'<b class="{"spx-up" if mas[n] and last > mas[n] else "spx-down" if mas[n] else ""}">{_num(mas[n])}</b>',
              "站上" if mas[n] and last > mas[n] else "跌破" if mas[n] else "資料不足")
        for n in (5, 20, 60, 120, 240))
    rsi_v = t["rsi"]
    rsi_tag = (_tag("過熱", "u") if rsi_v is not None and rsi_v >= 70 else
               _tag("超賣", "d") if rsi_v is not None and rsi_v <= 30 else _tag("中性"))
    k, d = t["k"], t["d"]
    kd_tag = _tag("—")
    if k is not None:
        kd_tag = (_tag("高檔", "u") if k >= 80 else _tag("低檔", "d") if k <= 20 else
                  _tag("K>D 偏多", "u") if k > d else _tag("K<D 偏空", "d"))
    m = t["macd"]
    macd_tag = _tag("—")
    if m:
        cross = m["prev_hist"] is not None and (m["prev_hist"] <= 0 < m["hist"] or m["prev_hist"] >= 0 > m["hist"])
        macd_tag = (_tag("黃金交叉" if m["hist"] > 0 else "死亡交叉", "u" if m["hist"] > 0 else "d") if cross else
                    _tag("柱狀體翻紅" if m["hist"] > 0 else "柱狀體翻綠", "u" if m["hist"] > 0 else "d"))
    b = t["boll"]
    boll_tag = _tag("—")
    if b:
        boll_tag = (_tag("貼近上軌", "u") if b["pos"] >= 85 else _tag("貼近下軌", "d") if b["pos"] <= 15 else _tag("通道中段"))
    align = t["align"] or "資料不足"
    align_tone = "u" if align == "多頭排列" else "d" if align == "空頭排列" else ""
    vr = t["vol_ratio"]
    return (
        f'<div class="spx-sum">{_tag(align, align_tone)}{rsi_tag if rsi_v is not None else ""}{macd_tag if m else ""}</div>'
        f'<div class="spx-grid5">{ma_cells}</div>'
        '<div class="spx-ind">'
        f'<div><span>RSI 14</span><b>{_num(rsi_v, 1)}</b>{rsi_tag}</div>'
        f'<div><span>KD 9</span><b>{_num(k, 1)} / {_num(d, 1)}</b>{kd_tag}</div>'
        f'<div><span>MACD</span><b>{_num(m["dif"] if m else None)} / {_num(m["signal"] if m else None)}</b>{macd_tag}</div>'
        f'<div><span>布林 20</span><b>{_num(b["low"] if b else None)} ~ {_num(b["up"] if b else None)}</b>{boll_tag}</div>'
        f'<div><span>量能</span><b>{"—" if vr is None else f"{vr:.2f} 倍"}</b>{_tag("比 20 日均量")}</div>'
        '</div>'
        f'<div class="spx-range"><div class="spx-range-h"><span>52 週高低</span>'
        f'<small>低 {_num(t["lo52"])}・高 {_num(t["hi52"])}</small></div>'
        f'<div class="spx-scale"><i style="left:{t["pos52"]:.1f}%"></i></div></div>'
        '<p class="spx-note">指標依日線計算：RSI(14)、KD(9,3,3)、MACD(12,26,9)、布林(20,2σ)。'
        '指標只描述過去價格，不是買賣訊號。</p>')


def render_inst_daily(rows):
    """rows: [(date, foreign, trust, dealer, total)] 由新到舊，最多 10 天。"""
    if not rows:
        return ""
    def cell(v):
        cls = "spx-up" if v and v > 0 else "spx-down" if v and v < 0 else ""
        return f'<td class="{cls}">{"—" if v is None else f"{v:+,}" if v else "0"}</td>'
    body = "".join(
        f'<tr><th>{d.month}/{d.day}</th>{cell(f)}{cell(t)}{cell(dl)}{cell(tot)}</tr>'
        for d, f, t, dl, tot in rows[:10])
    return ('<details class="spx-more"><summary>近 10 日逐日明細（張）</summary>'
            '<div class="spx-tbl"><table><thead><tr><th>日期</th><th>外資</th><th>投信</th><th>自營商</th><th>合計</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div></details>')


def industry_view(catalogue, days, code, valuation=None, names=None):
    """從產業地圖快照整理：產業今日／20 日表現、在全部產業的排名、同業比較。"""
    from industry_map import benchmark_return, industry_id, period_metrics, summarize
    row = (catalogue.stocks or {}).get(code) if catalogue else None
    if not row or not days:
        return None
    label = row[2]
    group = catalogue.groups.get(industry_id(label))
    if not group:
        return None
    industries = {k: g for k, g in catalogue.groups.items() if g.kind == "industry" and len(g.members) >= 3}
    out = {"label": label, "count": len(group.members)}
    for w in (1, 5, 20):
        bench = benchmark_return(days, w)
        everyone = period_metrics(days, set().union(*[set(g.members) for g in industries.values()]), w)
        ranked = []
        for key, g in industries.items():
            s = summarize(g.members, everyone, bench)
            if s["return"] is not None:
                ranked.append((s["return"], key))
        ranked.sort(reverse=True)
        mine = summarize(group.members, everyone, bench)
        rank = next((i + 1 for i, (_, key) in enumerate(ranked) if key == industry_id(label)), None)
        out[w] = {"return": mine["return"], "relative": mine["relative"], "rank": rank, "total": len(ranked),
                  "up": mine["up"], "down": mine["down"]}
    last = days[-1]["quotes"]
    m20 = period_metrics(days, group.members, 20)
    peers = []
    for member in group.members:
        q = last.get(member)
        if not q:
            continue
        cap = q[1] * q[4] if q[1] and q[4] else 0
        peers.append((cap, member, q[0], (m20.get(member) or {}).get("return")))
    peers.sort(reverse=True)
    top = peers[:6]
    if code not in [p[1] for p in top]:
        mine_row = next((p for p in peers if p[1] == code), None)
        if mine_row:
            top = top[:5] + [mine_row]
    valuation = valuation or {}
    out["peers"] = [{"code": c, "name": (names or {}).get(c) or catalogue.stocks.get(c, (c,))[0], "day": d1, "m20": r20,
                     "pe": (valuation.get(c) or {}).get("pe"), "me": c == code}
                    for _, c, d1, r20 in top]
    out["day"] = days[-1].get("day")
    return out


def _pe(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{v:.1f}" if v > 0 else "—"


def render_industry(view, tags_html=""):
    if not view:
        return '<p class="spx-empty">產業資料整理中，稍後重新整理就會出現。</p>'
    def rank(w):
        r = view.get(w) or {}
        return "—" if not r.get("rank") else f'第 {r["rank"]} / {r["total"]}'
    head = (f'<div class="spx-ind-h"><b>{html.escape(view["label"])}</b><small>同產業 {view["count"]} 檔'
            f'{"・" + html.escape(str(view["day"])) + " 收盤" if view.get("day") else ""}</small></div>')
    grid = '<div class="spx-grid3">' + "".join(
        _cell(title, _pct((view.get(w) or {}).get("return"), 2), f'全部產業{rank(w)}')
        for w, title in ((1, "今日"), (5, "近 5 日"), (20, "近 20 日"))) + '</div>'
    rel = (view.get(20) or {}).get("relative")
    rel_html = f'<p class="spx-note">近 20 日比大盤 {_pct(rel, 2)}；排名依產業內個股等權平均。</p>' if rel is not None else ""
    rows = "".join(
        f'<tr class="{"me" if p["me"] else ""}"><th><a href="/web/stock-analysis?code={html.escape(p["code"])}" data-app-nav="1">'
        f'{html.escape(str(p["name"]))}<small>{html.escape(p["code"])}</small></a></th>'
        f'<td>{_pct(p["day"], 2)}</td><td>{_pct(p["m20"], 1)}</td>'
        f'<td>{_pe(p["pe"])}</td></tr>'
        for p in view.get("peers") or [])
    peers = ('<div class="spx-sub">同業比較（市值前幾名）</div><div class="spx-tbl"><table class="spx-peers">'
             '<thead><tr><th>公司</th><th>今日</th><th>20 日</th><th>本益比</th></tr></thead>'
             f'<tbody>{rows}</tbody></table></div>') if rows else ""
    tags = f'<div class="spx-sub">相關題材</div><div class="spx-tags">{tags_html}</div>' if tags_html else ""
    return head + grid + rel_html + peers + tags


SPX_CSS = """
.spx-grid3,.spx-grid4,.spx-grid5{display:grid;gap:8px;margin:0 0 10px}
.spx-grid3{grid-template-columns:repeat(3,minmax(0,1fr))}.spx-grid4{grid-template-columns:repeat(4,minmax(0,1fr))}.spx-grid5{grid-template-columns:repeat(5,minmax(0,1fr))}
.spx-c{display:flex;flex-direction:column;padding:8px 9px;border-radius:12px;background:#f5f7f2;min-width:0}
.spx-c span{font-size:11px;font-weight:700;color:#778278}
.spx-c b{font-size:15px;font-weight:900;color:#26382f;font-variant-numeric:tabular-nums;white-space:nowrap}
.spx-c small{font-size:10.5px;color:#8a948b}
.spx-up{color:#b5443c!important}.spx-down{color:#26734e!important}
.spx-range{margin:2px 0 12px}
.spx-range-h,.spx-strip-h{display:flex;justify-content:space-between;align-items:baseline;font-size:12px;font-weight:800;color:#4d5d52;margin:0 0 6px}
.spx-range-h small,.spx-strip-h small{font-weight:600;color:#8a948b}
.spx-scale{position:relative;height:8px;border-radius:5px;background:linear-gradient(90deg,#cfe4d6,#eceee6,#f1d2cd)}
.spx-scale i{position:absolute;top:50%;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;background:#26382f;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.25)}
.spx-range-f{display:flex;justify-content:space-between;font-size:12px;color:#5e6b61;margin-top:6px}
.spx-range-f b{font-size:12px}
.spx-strip{display:grid;grid-template-columns:repeat(20,1fr);gap:3px;margin:0 0 8px}
.spx-strip i{height:16px;border-radius:3px;background:#dfe3dc}.spx-strip i.u{background:#d9675e}.spx-strip i.d{background:#4f9a72}
.spx-note{font-size:11px;line-height:1.6;color:#8a948b;margin:4px 0 0}
.spx-empty{font-size:12.5px;color:#8a948b}
.spx-sum{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
.spx-tag{display:inline-block;font-style:normal;font-size:11px;font-weight:800;padding:2px 8px;border-radius:999px;background:#eceee6;color:#5e6b61;white-space:nowrap}
.spx-tag.u{background:#f8e3e0;color:#b5443c}.spx-tag.d{background:#dff0e5;color:#26734e}
.spx-ind{display:flex;flex-direction:column;margin:0 0 10px}
.spx-ind>div{display:grid;grid-template-columns:64px minmax(0,1fr) auto;gap:8px;align-items:center;padding:8px 0;border-top:1px solid #eef0e8}
.spx-ind>div:first-child{border-top:0}
.spx-ind span{font-size:12px;font-weight:800;color:#5e6b61}
.spx-ind b{font-size:14px;font-weight:900;color:#26382f;font-variant-numeric:tabular-nums}
.spx-ind-h{display:flex;align-items:baseline;gap:8px;margin:0 0 10px}
.spx-ind-h b{font-size:17px;font-weight:900;color:#26382f}.spx-ind-h small{font-size:11.5px;color:#8a948b}
.spx-sub{font-size:12.5px;font-weight:900;color:#4d5d52;margin:12px 0 6px}
.spx-tbl{overflow-x:auto;-webkit-overflow-scrolling:touch}
.spx-tbl table{width:100%;border-collapse:collapse;font-size:12.5px;font-variant-numeric:tabular-nums}
.spx-tbl th,.spx-tbl td{padding:7px 6px;text-align:right;border-top:1px solid #eef0e8;white-space:nowrap}
.spx-tbl thead th{font-size:11px;color:#8a948b;font-weight:700;border-top:0}
.spx-tbl th:first-child{text-align:left}
.spx-tbl td b{font-size:12.5px}
.spx-peers tr.me{background:#f6f6ef}
#app-page-content .spx-peers a{color:#26382f!important;text-decoration:none!important;font-weight:800;background:none!important}
.spx-peers a small{font-size:10.5px;color:#8a948b;margin-left:4px;font-weight:500}
.spx-tags{display:flex;flex-wrap:wrap;gap:6px}
.spx-more{margin-top:10px}.spx-more summary{font-size:12.5px;font-weight:800;color:#557b62;cursor:pointer}
@media(max-width:520px){.spx-grid5{grid-template-columns:repeat(3,minmax(0,1fr))}.spx-grid4{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""
