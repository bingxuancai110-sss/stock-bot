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


def _card(tid, name, value_html, tag_html, plain):
    """選中某一項時，K 線下方出現的說明卡。"""
    return (f'<div class="spk-card" data-for="{tid}"><div class="spk-ch"><b>{html.escape(name)}</b>'
            f'<span class="spk-v">{value_html}</span></div>{tag_html}'
            f'<p class="spk-p">{plain}</p><label class="spk-x" for="spk-none">收起</label></div>')


def _pill(tid, name):
    return f'<label class="spk-pill" for="spk-{tid}">{html.escape(name)}</label>'


# 每個選項會打開哪些圖層（.o-* 在 K 線上、.s-* 為副圖）
_ITEM_LAYERS = {
    "ma": ["o-ma5", "o-ma20", "o-ma60"], "malong": ["o-ma120", "o-ma240"],
    "cross": ["o-cross", "o-ma5", "o-ma20"], "boll": ["o-boll"],
    "sr": ["o-res", "o-sup"], "y52": ["o-h52", "o-l52"], "gap": ["o-gap"], "brk": ["o-brk", "o-res", "o-sup"],
    "vol": ["o-vma", "o-spike"], "rsi": ["s-rsi"], "kd": ["s-kd", "o-kdx"],
    "macd": ["s-macd"], "bias": ["s-bias", "o-ma20"],
}
_CATS = [("trend", "趨勢"), ("level", "價位"), ("ind", "指標")]


def render_tech(t, k=None):
    if not t:
        return '<p class="spx-empty">日線資料不足，暫時無法計算技術指標。</p>'
    last, mas = t["last"], t["mas"]
    marks = (k or {}).get("marks") or {}
    n_days = len(k["c"]) if k else 0
    res, sup = (k["res"], k["sup"]) if k else (None, None)

    def ago_text(j):
        ago = n_days - 1 - j
        return "今天" if ago == 0 else "昨天" if ago == 1 else f"{ago} 個交易日前"

    def dist(val):
        if val is None or not last:
            return ""
        return f"{(val / last - 1) * 100:+.1f}%"
    rsi_v, k_v, d_v, m, b = t["rsi"], t["k"], t["d"], t["macd"], t["boll"]
    align = t["align"] or "資料不足"
    tone = lambda up: "u" if up else "d"

    # ── 各項說明卡（只會顯示被點的那一項）──
    cards, pills = [], {c: [] for c, _ in _CATS}

    def item(cat, tid, pill_name, card_name, value, tag_html, plain):
        pills[cat].append(_pill(tid, pill_name))
        cards.append(_card(tid, card_name, value, tag_html, plain))

    above = [f"MA{n}" for n in (5, 20, 60) if mas[n] and last > mas[n]]
    below = [f"MA{n}" for n in (5, 20, 60) if mas[n] and last <= mas[n]]
    item("trend", "ma", "均線", "均線（5／20／60 日）", html.escape(align),
         _tag(("站上 " + "、".join(above)) if above else "三條都跌破", tone(bool(above))) if mas[5] else "",
         "均線是過去幾天的平均價格。<b>股價在均線上面</b>代表最近買的人多半賺錢、偏強；"
         "<b>5 日線＞20 日線＞60 日線</b>叫多頭排列，反過來叫空頭排列。"
         "橘線＝5 日、藍線＝20 日（月線）、紫線＝60 日（季線）。")
    item("trend", "malong", "長期均線", "長期均線（120／240 日）",
         f'{_num(mas[120])} / {_num(mas[240])}',
         _tag("在年線之上", "u") if mas[240] and last > mas[240] else _tag("在年線之下", "d") if mas[240] else _tag("資料不足"),
         "120 日線約半年、240 日線約一年（年線）。<b>股價在年線上面</b>通常代表長期趨勢還在往上。")
    crosses = marks.get("cross") or []
    item("trend", "cross", "均線交叉", "均線交叉", f"{len(crosses)} 次",
         _tag(f"最近：{ago_text(crosses[-1][0])}{'金叉' if crosses[-1][1] > 0 else '死叉'}", tone(crosses[-1][1] > 0)) if crosses else _tag("近 90 日沒有"),
         "<b>5 日線由下往上穿過 20 日線叫「金叉」</b>，短線轉強；由上往下穿叫「死叉」，短線轉弱。圖上的 ▲▼ 就是交叉的位置。")
    if b:
        pos_txt = "貼近上軌（偏熱）" if b["pos"] >= 85 else "貼近下軌（偏冷）" if b["pos"] <= 15 else "在通道中段"
        item("trend", "boll", "布林通道", "布林通道", f'{_num(b["low"])} ~ {_num(b["up"])}',
             _tag(f"位置 {b['pos']:.0f}%・{pos_txt}", "u" if b["pos"] >= 85 else "d" if b["pos"] <= 15 else ""),
             "紫色帶狀是股價「正常會跑的範圍」。<b>碰到上緣</b>代表短線漲多、<b>碰到下緣</b>代表跌深；"
             "帶子突然變很窄，常是大行情要來的前兆。")
    item("level", "sr", "壓力・支撐", "壓力與支撐", f"{_num(res)} / {_num(sup)}",
         _tag(f"壓力 {dist(res)}・支撐 {dist(sup)}"),
         "<b>紅虛線＝壓力</b>（近 20 日最高價），漲到這附近常有人賣；"
         "<b>綠虛線＝支撐</b>（近 20 日最低價），跌到這附近常有人買。跌破支撐要小心。")
    item("level", "y52", "52 週高低", "52 週最高／最低", f'{_num(t["lo52"])} ~ {_num(t["hi52"])}',
         _tag(f"在一年區間的 {t['pos52']:.0f}% 位置"),
         "一年來的最高價和最低價。<b>越接近最高價</b>代表股價強勢；突破就是創一年新高。")
    brks = marks.get("brk") or []
    item("level", "brk", "突破・跌破", "突破／跌破", f"{len(brks)} 次",
         _tag(f"最近：{ago_text(brks[-1][0])}{'突破' if brks[-1][1] > 0 else '跌破'}", tone(brks[-1][1] > 0)) if brks else _tag("近 90 日沒有"),
         "<b>收盤站上前 20 天的最高價叫突破</b>，常是新一段漲勢的開始；跌破前 20 天最低價叫跌破，偏空。")
    gaps = marks.get("gap") or []
    open_gaps = [g for g in gaps if g[3] is None]
    item("level", "gap", "跳空缺口", "跳空缺口", f"{len(open_gaps)} 個未補",
         _tag(f"近 90 日共 {len(gaps)} 個"),
         "今天最低價比昨天最高價還高（或反過來），K 線中間就留下一段空白，叫<b>缺口</b>。"
         "沒被補回的缺口常變成支撐或壓力，圖上色塊就是缺口位置。")
    pats = marks.get("pat") or []
    vr = t["vol_ratio"]
    spikes = marks.get("spike") or []
    item("ind", "vol", "成交量", "成交量", "—" if vr is None else f"{vr:.2f} 倍",
         _tag(f"爆量 {len(spikes)} 次" if spikes else "近 90 日沒爆量", "u" if spikes else ""),
         "今天量是 20 日平均的幾倍。<b>價漲量增</b>比較健康；超過 2 倍叫<b>爆量</b>，代表有大資金進出，圖上會標出來。")
    if rsi_v is not None:
        item("ind", "rsi", "RSI", "RSI（強弱指標）", _num(rsi_v, 1),
             _tag("偏熱", "u") if rsi_v >= 70 else _tag("偏冷", "d") if rsi_v <= 30 else _tag("中性"),
             "0～100 分。<b>70 以上</b>代表最近買太多、容易拉回；<b>30 以下</b>代表賣太多、容易反彈。")
    if k_v is not None:
        item("ind", "kd", "KD", "KD（短線強弱）", f"K {_num(k_v, 1)}／D {_num(d_v, 1)}",
             _tag("高檔", "u") if k_v >= 80 else _tag("低檔", "d") if k_v <= 20 else _tag("K>D 偏多", "u") if k_v > d_v else _tag("K<D 偏空", "d"),
             "<b>K 線往上穿過 D 線</b>代表短線轉強（圖上 KD↑），往下穿代表轉弱（KD↓）。80 以上算高檔、20 以下算低檔。")
    if m:
        item("ind", "macd", "MACD", "MACD（中期動能）", f'{_num(m["dif"])} / {_num(m["signal"])}',
             _tag("柱子紅色・轉強", "u") if m["hist"] > 0 else _tag("柱子綠色・轉弱", "d"),
             "看中期力道。<b>柱子由綠翻紅</b>代表動能轉強，由紅翻綠代表轉弱；柱子越長力道越大。")
    if mas[20]:
        bias_v = (last / mas[20] - 1) * 100
        item("ind", "bias", "乖離率", "乖離率", f"{bias_v:+.1f}%", _tag("離 20 日線"),
             "股價離月線多遠。<b>正太多</b>代表漲太急、容易拉回；<b>負太多</b>代表跌太急、容易反彈。")

    # ── 近期訊號清單：每一筆可以單獨標在 K 線上 ──
    sigs = build_signals(k) if k else []
    sig_rows = ""
    for si, sg in enumerate(sigs):
        cls = "u" if sg["d"] > 0 else "d" if sg["d"] < 0 else "f"
        word = "偏多" if sg["d"] > 0 else "偏空" if sg["d"] < 0 else "留意"
        sig_rows += (f'<label class="spk-sg" for="spk-s{si}"><i class="dot {cls}"></i>'
                     f'<span class="sgm"><b>{html.escape(sg["name"])}</b><small>{_md_date(k, sg["j"])}・{ago_text(sg["j"])}</small></span>'
                     f'<em class="{cls}">{word}</em><u></u></label>'
                     f'<div class="sgx"><b>白話說明</b>{html.escape(sg.get("plain", ""))}'
                     f'<small>技術訊號只是參考，不保證之後的走勢。</small></div>')
    sig_block = ""
    if sig_rows:
        sig_block = ('<div class="spk-sigs"><div class="spk-sigh"><b>近期訊號</b><small>由新到舊・點一筆就標在 K 線上</small></div>'
                     + sig_rows + '</div>')
    else:
        sig_block = '<div class="spk-sigs"><div class="spk-sigh"><b>近期訊號</b></div><p class="spk-none-t">近 90 日沒有出現明顯訊號。</p></div>'
    extra_css = "".join(
        f"#spk-s{si}:checked~.spx-kbox .{layer}{{display:{'block' if layer.startswith('s-') else 'inline'}}}"
        for si, sg in enumerate(sigs) for layer in sg["layers"])

    radios = '<input type="radio" name="spk" class="spk-ck" id="spk-none" checked aria-label="不畫">' + "".join(
        f'<input type="radio" name="spk" class="spk-ck" id="spk-s{si}" aria-label="訊號 {si + 1}">' for si in range(len(sigs))
    ) + "".join(f'<input type="radio" name="spk" class="spk-ck" id="spk-{tid}" aria-label="{tid}">' for tid in _ITEM_LAYERS)
    cats = "".join(f'<input type="radio" name="spkc" class="spk-ck" id="spc-{c}"{" checked" if c == "trend" else ""} aria-label="{name}">'
                   for c, name in _CATS)
    tabs = "".join(f'<label class="spk-tab" for="spc-{c}">{name}</label>' for c, name in _CATS)
    groups = "".join(f'<div class="spk-row r-{c}">{"".join(pills[c]) or "<span class=spk-none-t>目前沒有資料</span>"}</div>'
                     for c, _ in _CATS)
    chart, zoom_ok = render_kline_pair(k, sigs) if k else ("", [])
    for si in zoom_ok:
        extra_css += (f"#spk-s{si}:checked~.spx-kbox-full{{display:none}}#spk-s{si}:checked~.spx-kbox-zoom{{display:block}}"
                      f"#spk-s{si}:checked~#spk-full:checked~.spx-kbox-full{{display:block}}#spk-s{si}:checked~#spk-full:checked~.spx-kbox-zoom{{display:none}}"
                      f"#spk-s{si}:checked~#spk-full:checked~.spx-kbox-full .spk-zm-back{{display:block}}")
    return (
        f'<style>{extra_css}</style><div class="spk">{radios}{cats}'
        '<input type="checkbox" class="spk-ck" id="spk-adv" aria-label="進階指標">'
        '<input type="checkbox" class="spk-ck" id="spk-full" aria-label="看全部">'
        + chart
        + f'<div class="spk-cards">{"".join(cards)}</div>'
        + sig_block
        + '<label class="spk-advbtn" for="spk-adv"></label>'
        + f'<div class="spk-adv"><div class="spk-tabs">{tabs}</div><div class="spk-rows">{groups}</div></div>'
        + '<p class="spx-note">指標依日線計算：RSI(14)、KD(9,3,3)、MACD(12,26,9)、布林(20,2σ)。'
          '訊號由規則自動判斷，只描述過去價格，不是買賣建議。</p>'
          '<script>(function(){document.querySelectorAll(".spk:not([data-spk])").forEach(function(r){'
          'r.setAttribute("data-spk","1");r.addEventListener("click",function(e){'
          'var l=e.target.closest&&e.target.closest("label[for^=spk-]");if(!l||!r.isConnected)return;'
          'var i=document.getElementById(l.htmlFor);if(i&&i.type==="radio"&&i.checked&&i.id!=="spk-none"){e.preventDefault();'
          'document.getElementById("spk-none").checked=true;}});});})();</script></div>')


# ───────────── K 線（指標點了才畫） ─────────────

def _ohlc(stock):
    """對齊的 (dates, opens, highs, lows, closes, vols)；沒有開盤價就用前一天收盤。"""
    closes = _clean(stock.get("closes"))
    n = len(closes)

    def fit(key, numeric=True):
        raw = list(stock.get(key) or [])[-n:]
        raw = ([None] * (n - len(raw))) + raw
        return _clean(raw) if numeric else raw
    dates = [str(d) for d in fit("close_dates", False)]
    opens, highs, lows, vols = fit("opens"), fit("highs"), fit("lows"), fit("volumes", False)
    rows, prev = [], None
    for d, o, h, l, c, v in zip(dates, opens, highs, lows, closes, vols):
        if not c:
            continue
        o = o or prev or c
        h = max(x for x in (h, o, c) if x)
        l = min(x for x in (l, o, c) if x)
        rows.append((d if d != "None" else "", o, h, l, c, v if isinstance(v, (int, float)) and v > 0 else None))
        prev = c
    return [list(col) for col in zip(*rows)] if rows else [[], [], [], [], [], []]


def _ma_series(values, n):
    out, total = [None] * len(values), 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def _boll_series(closes, n=20):
    up, mid, low = [None] * len(closes), [None] * len(closes), [None] * len(closes)
    for i in range(n - 1, len(closes)):
        sample = closes[i - n + 1:i + 1]
        m = sum(sample) / n
        sd = pstdev(sample)
        up[i], mid[i], low[i] = m + 2 * sd, m, m - 2 * sd
    return up, mid, low


def _rsi_series(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    g = sum(max(0, b - a) for a, b in zip(closes[:n], closes[1:n + 1])) / n
    l = sum(max(0, a - b) for a, b in zip(closes[:n], closes[1:n + 1])) / n
    out[n] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    for i in range(n + 1, len(closes)):
        a, b = closes[i - 1], closes[i]
        g = (g * (n - 1) + max(0, b - a)) / n
        l = (l * (n - 1) + max(0, a - b)) / n
        out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def _kd_series(closes, highs, lows, n=9):
    ks, ds = [None] * len(closes), [None] * len(closes)
    k = d = 50.0
    for i in range(n - 1, len(closes)):
        hi, lo = max(highs[i - n + 1:i + 1]), min(lows[i - n + 1:i + 1])
        rsv = (closes[i] - lo) / (hi - lo) * 100 if hi > lo else 50
        k = k * 2 / 3 + rsv / 3
        d = d * 2 / 3 + k / 3
        ks[i], ds[i] = k, d
    return ks, ds


def _macd_series(closes):
    n = len(closes)
    if n < 35:
        return [None] * n, [None] * n, [None] * n
    e12, e26 = _ema(closes, 12), _ema(closes, 26)
    dif = [a - b if a is not None and b is not None else None for a, b in zip(e12, e26)]
    start = next(i for i, v in enumerate(dif) if v is not None)
    sig_part = _ema(dif[start:], 9)
    sig = [None] * start + sig_part
    hist = [a - b if a is not None and b is not None else None for a, b in zip(dif, sig)]
    return dif, sig, hist


# K 線型態：(id, 名稱, 方向說明, 白話)
PATTERNS = [
    ("isl", "島狀反轉", "跳空上去又跳空下來（或反過來），中間幾根 K 棒像孤島。頂部出現偏空、底部出現偏多，是很強的轉折訊號"),
    ("star", "流星（射擊之星）", "漲了一段後出現長上影線、小實體，代表衝高被賣回來，偏空"),
    ("inv", "倒狀錘子", "跌了一段後出現長上影線、小實體，代表有人試著往上買，可能止跌"),
    ("ham", "錘子", "跌了一段後出現長下影線、小實體，代表殺低有人接，偏多"),
    ("hang", "吊人", "漲了一段後出現長下影線、小實體，看起來像錘子但出現在高檔，要小心"),
    ("eng", "吞噬", "今天的實體把昨天整根包住：紅包黑叫多頭吞噬偏多，黑包紅叫空頭吞噬偏空"),
    ("mstar", "晨星／夜星", "三根組合：長黑＋小實體＋長紅叫晨星（底部轉多）；長紅＋小實體＋長黑叫夜星（頭部轉空）"),
    ("doji", "十字星", "開盤收盤幾乎一樣，多空拉鋸；出現在一段漲勢或跌勢後，常是變盤前兆"),
    ("three", "紅三兵／黑三鴉", "連三根收高的紅 K 叫紅三兵（偏多）；連三根收低的黑 K 叫黑三鴉（偏空）"),
]


def detect_patterns(o, h, l, c, start=0):
    """回傳 [(index, pattern_id, 方向 1/-1, 標籤)]，index 為原始序列位置。"""
    out = []
    n = len(c)
    bodies = [abs(c[i] - o[i]) for i in range(n)]

    def trend(i):
        if i < 6:
            return 0
        if c[i - 1] > c[i - 6] * 1.03:
            return 1
        if c[i - 1] < c[i - 6] * 0.97:
            return -1
        return 0

    def avg_body(i):
        seg = bodies[max(0, i - 10):i] or [bodies[i]]
        return sum(seg) / len(seg) or 1e-9
    for i in range(max(1, start), n):
        rng = h[i] - l[i]
        if rng <= 0:
            continue
        body = bodies[i]
        upper = h[i] - max(o[i], c[i])
        lower = min(o[i], c[i]) - l[i]
        tr = trend(i)
        small = body <= rng * 0.35
        if small and upper >= max(body, rng * 0.02) * 2 and lower <= rng * 0.15:
            if tr > 0:
                out.append((i, "star", -1, "流星"))
            elif tr < 0:
                out.append((i, "inv", 1, "倒錘"))
        elif small and lower >= max(body, rng * 0.02) * 2 and upper <= rng * 0.15:
            if tr < 0:
                out.append((i, "ham", 1, "錘子"))
            elif tr > 0:
                out.append((i, "hang", -1, "吊人"))
        elif body <= rng * 0.08 and rng >= c[i] * 0.012 and tr != 0:
            out.append((i, "doji", -tr, "十字星"))
        pb = bodies[i - 1]
        if pb > 0 and body > pb and body >= avg_body(i) * 0.8:
            if c[i - 1] < o[i - 1] and c[i] > o[i] and o[i] <= c[i - 1] and c[i] >= o[i - 1] and tr <= 0:
                out.append((i, "eng", 1, "多頭吞噬"))
            elif c[i - 1] > o[i - 1] and c[i] < o[i] and o[i] >= c[i - 1] and c[i] <= o[i - 1] and tr >= 0:
                out.append((i, "eng", -1, "空頭吞噬"))
        if i >= 2:
            a, b = i - 2, i - 1
            big = avg_body(a) * 1.1
            if (c[a] < o[a] and bodies[a] >= big and bodies[b] <= bodies[a] * 0.4 and max(o[b], c[b]) <= c[a] * 1.003
                    and c[i] > o[i] and c[i] >= (o[a] + c[a]) / 2):
                out.append((i, "mstar", 1, "晨星"))
            elif (c[a] > o[a] and bodies[a] >= big and bodies[b] <= bodies[a] * 0.4 and min(o[b], c[b]) >= c[a] * 0.997
                    and c[i] < o[i] and c[i] <= (o[a] + c[a]) / 2):
                out.append((i, "mstar", -1, "夜星"))
            seq = (a, b, i)
            if all(c[x] > o[x] and bodies[x] >= avg_body(x) * 0.6 for x in seq) and c[a] < c[b] < c[i] \
                    and o[b] >= o[a] and o[i] >= o[b] and (not out or out[-1][1] != "three" or out[-1][0] < i - 2):
                if not any(e[1] == "three" and e[0] == i - 1 for e in out):
                    out.append((i, "three", 1, "紅三兵"))
            elif all(c[x] < o[x] and bodies[x] >= avg_body(x) * 0.6 for x in seq) and c[a] > c[b] > c[i] \
                    and o[b] <= o[a] and o[i] <= o[b]:
                if not any(e[1] == "three" and e[0] == i - 1 for e in out):
                    out.append((i, "three", -1, "黑三鴉"))
        # 島狀反轉：i 為第二個缺口那天
        for gap_at in range(max(1, i - 10), i):
            gap_min = c[i] * 0.004
            if l[gap_at] > h[gap_at - 1] + gap_min and h[i] < l[i - 1] - gap_min:
                island_low = min(l[gap_at:i])
                if island_low > max(h[gap_at - 1], h[i]):
                    out.append((i, "isl", -1, "頂部島狀反轉"))
                    break
            if h[gap_at] < l[gap_at - 1] - gap_min and l[i] > h[i - 1] + gap_min:
                island_high = max(h[gap_at:i])
                if island_high < min(l[gap_at - 1], l[i]):
                    out.append((i, "isl", 1, "底部島狀反轉"))
                    break
    return out


_KN = 90  # K 線顯示的交易日數


def kline_data(stock):
    dates, o, h, l, c, v = _ohlc(stock)
    if len(c) < 5:
        return None
    s = max(0, len(c) - _KN)
    full = {"ma": {n: _ma_series(c, n) for n in (5, 20, 60, 120, 240)}, "boll": _boll_series(c),
            "rsi": _rsi_series(c), "kd": _kd_series(c, h, l), "macd": _macd_series(c),
            "vma": _ma_series([x or 0 for x in v], 20) if any(v) else [None] * len(c)}
    cut = lambda arr: arr[s:]
    look = min(20, len(c))
    m5, m20 = full["ma"][5], full["ma"][20]
    kk, dd = full["kd"]
    vma = full["vma"]
    marks = {"cross": [], "gap": [], "spike": [], "brk": [], "kdx": []}
    for i in range(max(1, s), len(c)):
        j = i - s
        if m5[i] is not None and m20[i] is not None and m5[i - 1] is not None and m20[i - 1] is not None:
            if m5[i - 1] <= m20[i - 1] and m5[i] > m20[i]:
                marks["cross"].append((j, 1))
            elif m5[i - 1] >= m20[i - 1] and m5[i] < m20[i]:
                marks["cross"].append((j, -1))
        if kk[i] is not None and kk[i - 1] is not None and dd[i - 1] is not None:
            if kk[i - 1] <= dd[i - 1] and kk[i] > dd[i]:
                marks["kdx"].append((j, 1))
            elif kk[i - 1] >= dd[i - 1] and kk[i] < dd[i]:
                marks["kdx"].append((j, -1))
        if l[i] > h[i - 1]:
            fill = next((t - s for t in range(i + 1, len(c)) if l[t] <= h[i - 1]), None)
            marks["gap"].append((j, h[i - 1], l[i], fill, 1))
        elif h[i] < l[i - 1]:
            fill = next((t - s for t in range(i + 1, len(c)) if h[t] >= l[i - 1]), None)
            marks["gap"].append((j, h[i], l[i - 1], fill, -1))
        if v[i] and vma[i - 1] and v[i] >= vma[i - 1] * 2:
            marks["spike"].append((j, v[i] / vma[i - 1]))
        if i >= 21:
            was_up = c[i - 1] > max(h[i - 21:i - 1])
            was_down = c[i - 1] < min(l[i - 21:i - 1])
            if c[i] > max(h[i - 20:i]) and not was_up:
                marks["brk"].append((j, 1))
            elif c[i] < min(l[i - 20:i]) and not was_down:
                marks["brk"].append((j, -1))
    marks["pat"] = [(i - s, pid, d, name) for i, pid, d, name in detect_patterns(o, h, l, c, max(1, s))]
    bias = [(cv / mv - 1) * 100 if mv else None for cv, mv in zip(c, m20)]
    return {"marks": marks, "bias": cut(bias),
        "dates": cut(dates), "o": cut(o), "h": cut(h), "l": cut(l), "c": cut(c), "v": cut(v),
        "ma": {n: cut(arr) for n, arr in full["ma"].items()},
        "boll": tuple(cut(a) for a in full["boll"]), "rsi": cut(full["rsi"]),
        "kd": tuple(cut(a) for a in full["kd"]), "macd": tuple(cut(a) for a in full["macd"]),
        "vma": cut(full["vma"]),
        "res": max(h[-look:]), "sup": min(l[-look:]),
        "hi52": max(h[-240:]), "lo52": min(l[-240:]),
    }


def _md_date(k, j):
    d = k["dates"][j] or ""
    return d[5:].replace("-", "/") if len(d) >= 10 else d


def build_signals(k, limit=8):
    """近期訊號清單（由新到舊）：每筆可以單獨標在 K 線上。"""
    if not k:
        return []
    marks = k["marks"]
    out = []
    plain_pat = {p_[0]: p_[2] for p_ in PATTERNS}
    for j, _pid, d, name in marks["pat"]:
        out.append({"j": j, "name": name, "d": d, "cat": "型態", "layers": (), "pid": _pid,
                    "plain": plain_pat.get(_pid, "") + "。" + ("這次判讀偏多。" if d > 0 else "這次判讀偏空。" if d < 0 else "這次屬於變盤提醒。")})
    for j, d in marks["cross"]:
        out.append({"j": j, "name": "5/20 日線" + ("金叉" if d > 0 else "死叉"), "d": d, "cat": "均線", "layers": ("o-ma5", "o-ma20"),
                    "plain": ("5 日線（短期平均價）由下往上穿過 20 日線（月線），代表最近買盤變強、短線轉強。" if d > 0 else
                              "5 日線（短期平均價）由上往下穿過 20 日線（月線），代表最近賣壓變重、短線轉弱。") + "圖上藍、橘兩條線就是 5 日與 20 日線。"})
    for j, d in marks["kdx"]:
        out.append({"j": j, "name": "KD " + ("向上交叉" if d > 0 else "向下交叉"), "d": d, "cat": "KD", "layers": ("s-kd",),
                    "plain": ("KD 是看「最近是買方強還是賣方強」的指標。K 線（短線反應快）由下往上穿過 D 線（慢線），代表買氣轉強、可能開始反彈；"
                              "若發生在 20 以下的低檔，訊號比較可靠。" if d > 0 else
                              "KD 是看「最近是買方強還是賣方強」的指標。K 線（短線反應快）由上往下穿過 D 線（慢線），代表買氣轉弱、可能開始回檔；"
                              "若發生在 80 以上的高檔，訊號比較可靠。") + "下方小圖就是 K、D 兩條線，虛線標出交叉的那天。"})
    for j, d in marks["brk"]:
        out.append({"j": j, "name": "突破 20 日高" if d > 0 else "跌破 20 日低", "d": d, "cat": "價位", "layers": (),
                    "lvl": (max if d > 0 else min)([v for v in (k["h"] if d > 0 else k["l"])[max(0, j - 20):j] if v is not None] or [None]),
                    "plain": ("股價漲過了近 20 個交易日的最高點，表示上方沒有壓力了，常是新一波上漲的起點；但突破後若很快跌回去就是假突破。" if d > 0 else
                              "股價跌破近 20 個交易日的最低點，表示下方支撐失守，容易再往下探；但若很快站回去就可能是假跌破。")})
    for j, a, b, fill, d in marks["gap"]:
        if fill is None:
            out.append({"j": j, "name": ("向上" if d > 0 else "向下") + "缺口未補", "d": d, "cat": "缺口", "layers": (),
                        "gap": (a, b),
                        "plain": "缺口就是兩天之間價格完全沒有成交的空白區（圖上色塊）。" + (
                            "向上缺口代表一開盤就大漲，還沒有回補，下方色塊常成為支撐；若被跌回補掉，漲勢就弱了。" if d > 0 else
                            "向下缺口代表一開盤就大跌，還沒有回補，上方色塊常成為壓力；若被漲回補掉，跌勢就緩了。")})
    for j, r in marks["spike"]:
        out.append({"j": j, "name": f"爆量 {r:.1f} 倍", "d": 0, "cat": "量能", "layers": (), "r": r,
                    "plain": "當天成交量是平常（20 日均量）的好幾倍，表示有大資金進出、市場很關注。爆量搭配上漲偏多、搭配下跌偏空，單看爆量本身只是「要變盤的提醒」。"})
    out.sort(key=lambda x: (-x["j"], x["cat"]))
    seen, uniq = set(), []
    for sg in out:
        key = (sg["j"], sg["name"])
        if key not in seen:
            seen.add(key)
            uniq.append(sg)
    return uniq[:limit]


def _poly(xs, vals, y, cls):
    pts, segs = [], []
    for x, val in zip(xs, vals):
        if val is None:
            if len(pts) > 1:
                segs.append(pts)
            pts = []
            continue
        pts.append(f"{x:.1f},{y(val):.1f}")
    if len(pts) > 1:
        segs.append(pts)
    return "".join(f'<polyline class="{cls}" points="{" ".join(p)}"/>' for p in segs)


def _fp(v):
    return f"{v:,.0f}" if v >= 1000 else f"{v:,.1f}" if v >= 100 else f"{v:,.2f}"


# (id, 名稱, 顏色 class)
_MA_COLORS = {5: "m5", 20: "m20", 60: "m60", 120: "m120", 240: "m240"}


def render_kline(k, sigs=(), cid="spk-clip"):
    if not k:
        return '<p class="spx-empty">日線資料不足，暫時畫不出 K 線。</p>'
    n = len(k["c"])
    W, L, R = 372, 4, 56
    PT, PB = 8, 184          # 價格區
    VT, VB = 192, 232        # 成交量區
    pw = W - L - R
    cw = pw / n
    xs = [L + cw * (i + .5) for i in range(n)]
    lo = min(k["l"])
    hi = max(k["h"])
    # 布林與 20/60 日線也納入範圍，打開時才不會跑出框；更遠的線用夾邊標示。
    for arr in (k["boll"][0], k["boll"][2], k["ma"][20], k["ma"][60]):
        vals = [x for x in arr if x is not None]
        if vals:
            lo, hi = min(lo, min(vals)), max(hi, max(vals))
    pad = (hi - lo) * .12 or hi * .01 or 1
    lo, hi = lo - pad, hi + pad
    y = lambda val: PT + (hi - val) / (hi - lo) * (PB - PT)
    parts = [f'<defs><clipPath id="{cid}"><rect x="{L}" y="{PT}" width="{pw}" height="{PB - PT}"/></clipPath></defs>']
    # 價格格線
    for f in (0, .25, .5, .75, 1):
        val = hi - f * (hi - lo)
        yy = PT + f * (PB - PT)
        parts.append(f'<line class="g" x1="{L}" x2="{W - R}" y1="{yy:.1f}" y2="{yy:.1f}"/>'
                     f'<text class="ax" x="{W - R + 3}" y="{yy + 3:.1f}">{_fp(val)}</text>')
    # 日期
    for i in (0, n // 2, n - 1):
        d = k["dates"][i] or ""
        label = d[5:].replace("-", "/") if len(d) >= 10 else d
        anchor = "start" if i == 0 else "end" if i == n - 1 else "middle"
        parts.append(f'<text class="ax" x="{xs[i]:.1f}" y="{VB + 12}" text-anchor="{anchor}">{html.escape(label)}</text>')
    # 布林（放在 K 棒底下）
    up_b, mid_b, low_b = k["boll"]
    band_pts = [(x, u, lw) for x, u, lw in zip(xs, up_b, low_b) if u is not None]
    boll = ""
    if band_pts:
        poly = " ".join(f"{x:.1f},{y(u):.1f}" for x, u, _ in band_pts) + " " + \
               " ".join(f"{x:.1f},{y(lw):.1f}" for x, _, lw in reversed(band_pts))
        boll = (f'<polygon class="bb-f" points="{poly}"/>' + _poly(xs, up_b, y, "bb") +
                _poly(xs, low_b, y, "bb") + _poly(xs, mid_b, y, "bb-m"))
        last_u, last_l = up_b[-1], low_b[-1]
        if last_u is not None:
            boll += (f'<text class="tag bb-t" x="{W - R + 3}" y="{y(last_u) - 2:.1f}">上軌 {_fp(last_u)}</text>'
                     f'<text class="tag bb-t" x="{W - R + 3}" y="{y(last_l) + 9:.1f}">下軌 {_fp(last_l)}</text>')
            pos = (k["c"][-1] - last_l) / (last_u - last_l) * 100 if last_u > last_l else 50
            boll += (f'<circle class="bb-dot" cx="{xs[-1]:.1f}" cy="{y(k["c"][-1]):.1f}" r="4"/>'
                     f'<text class="tag bb-t" x="{xs[-1] - 6:.1f}" y="{PT + 10}" text-anchor="end">位置 {pos:.0f}%（0＝下軌、100＝上軌）</text>')
    boll_tags = ""
    if band_pts and up_b[-1] is not None:
        boll_tags, boll = boll[boll.index('<text'):], boll[:boll.index('<text')]
    parts.append(f'<g class="ov o-boll"><g clip-path="url(#{cid})">{boll}</g>{boll_tags}</g>')
    # K 棒
    bw = max(1.2, cw * .64)
    candles = []
    for x, o_, h_, l_, c_ in zip(xs, k["o"], k["h"], k["l"], k["c"]):
        cls = "cu" if c_ >= o_ else "cd"
        top, bot = y(max(o_, c_)), y(min(o_, c_))
        candles.append(f'<g class="{cls}"><line x1="{x:.1f}" x2="{x:.1f}" y1="{y(h_):.1f}" y2="{y(l_):.1f}"/>'
                       f'<rect x="{x - bw / 2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{max(.8, bot - top):.1f}"/></g>')
    parts.append(f'<g class="candles">{"".join(candles)}</g>')
    # 均線
    for p, arr in k["ma"].items():
        last = next((v for v in reversed(arr) if v is not None), None)
        tag = ""
        if last is not None:
            ty = min(max(y(last), PT + 6), PB - 2)
            tag = f'<text class="tag {_MA_COLORS[p]}" x="{W - R + 3}" y="{ty + 3:.1f}">MA{p} {_fp(last)}</text>'
        parts.append(f'<g class="ov o-ma{p}"><g clip-path="url(#{cid})">{_poly(xs, arr, y, "ml " + _MA_COLORS[p])}</g>{tag}</g>')

    # 水平關鍵價（超出畫面就貼邊並標箭頭）
    def hline(cls, label, val):
        yy = y(val)
        arrow = ""
        if yy < PT:
            yy, arrow = PT + 1, "↑ "
        elif yy > PB:
            yy, arrow = PB - 1, "↓ "
        return (f'<g class="ov {cls}"><line class="hl" x1="{L}" x2="{W - R}" y1="{yy:.1f}" y2="{yy:.1f}"/>'
                f'<text class="tag" x="{L + 3}" y="{yy - 3 if yy > PT + 10 else yy + 10:.1f}">{arrow}{label} {_fp(val)}</text>'
                f'<text class="tag" x="{W - R + 3}" y="{yy + 3:.1f}">{_fp(val)}</text></g>')
    parts.append(hline("o-res", "壓力（近 20 日高）", k["res"]))
    parts.append(hline("o-sup", "支撐（近 20 日低）", k["sup"]))
    parts.append(hline("o-h52", "52 週高", k["hi52"]))
    parts.append(hline("o-l52", "52 週低", k["lo52"]))
    # 訊號標記
    mk = k["marks"]

    placed = {}

    def flag(j, up, text, cls, lift=0, group="x"):
        """在 K 棒上方/下方插旗；同一圖層裡互相避開，不疊字。"""
        x = xs[j]
        tw = len(text) * 8.2 + 2
        tx = min(max(x, L + tw / 2), W - R - tw / 2)
        boxes = placed.setdefault(group, [])
        step = 0
        while True:
            if up > 0:
                yy = y(k["l"][j]) + 9 + step * 11
                ty0, ty1 = yy + 1, yy + 10
            else:
                yy = y(k["h"][j]) - 9 - step * 11
                ty0, ty1 = yy - 11, yy - 2
            if step >= 5 or not any(bx0 < tx + tw / 2 and bx1 > tx - tw / 2 and by0 < ty1 and by1 > ty0
                                    for bx0, bx1, by0, by1 in boxes):
                break
            step += 1
        boxes.append((tx - tw / 2, tx + tw / 2, ty0, ty1))
        if up > 0:
            return (f'<g class="{cls}"><path d="M{x:.1f} {y(k["l"][j]) + 2:.1f} l-3.5 5 h7z"/>'
                    f'<text x="{tx:.1f}" y="{yy + 7:.1f}" text-anchor="middle">{text}</text></g>')
        return (f'<g class="{cls}"><path d="M{x:.1f} {y(k["h"][j]) - 2:.1f} l-3.5 -5 h7z"/>'
                f'<text x="{tx:.1f}" y="{yy - 3:.1f}" text-anchor="middle">{text}</text></g>')
    parts.append('<g class="ov o-cross">' + "".join(
        flag(j, d, "金叉" if d > 0 else "死叉", "mk-u" if d > 0 else "mk-d", group="cross") for j, d in mk["cross"]) + '</g>')
    parts.append('<g class="ov o-kdx">' + "".join(
        flag(j, d, "KD↑" if d > 0 else "KD↓", "mk-u" if d > 0 else "mk-d", group="kdx") for j, d in mk["kdx"]) + '</g>')
    parts.append('<g class="ov o-brk">' + "".join(
        flag(j, d, "突破" if d > 0 else "跌破", "mk-u" if d > 0 else "mk-d", group="brk") for j, d in mk["brk"]) + '</g>')
    by_pid = {}
    for j, pid, d, name in mk.get("pat", []):
        by_pid.setdefault(pid, []).append(
            flag(j, d, name, "mk-p " + ("mk-u" if d > 0 else "mk-d"), group="pat"))
    for pid, _, _ in PATTERNS:
        parts.append(f'<g class="ov o-pt o-pt{pid}">{"".join(by_pid.get(pid, []))}</g>')
    gaps = []
    label_gaps = {g[0] for g in [g for g in mk["gap"] if g[3] is None][-2:]}
    for j, a, b, fill, d in mk["gap"]:
        x0 = xs[j] - cw / 2
        x1 = (xs[fill] if fill is not None else W - R)
        gaps.append(f'<rect class="gap {"gu" if d > 0 else "gd"}" x="{x0:.1f}" y="{y(b):.1f}" width="{max(2, x1 - x0):.1f}" height="{max(1.5, y(a) - y(b)):.1f}"/>')
        if fill is None and j in label_gaps:
            gaps.append(f'<text class="tag gap-t" x="{W - R - 2:.1f}" y="{y(b) - 3 if d < 0 else y(a) + 9:.1f}" text-anchor="end">'
                        f'{"向上" if d > 0 else "向下"}缺口 {_fp(a)}～{_fp(b)} 未補</text>')
    parts.append(f'<g class="ov o-gap" clip-path="url(#{cid})">{"".join(gaps)}</g>')
    # 單一訊號標記（近期訊號清單點了才顯示）
    for si, sg in enumerate(sigs):
        if sg.get("skip"):
            continue
        j = sg["j"]
        x = xs[j]
        col = "#d93025" if sg["d"] > 0 else "#0b8f55" if sg["d"] < 0 else "#f59e0b"
        g = ""
        if sg.get("gap"):
            ga, gb = sg["gap"]
            gx0 = xs[max(0, j - 1)] - cw / 2
            gy0, gy1 = y(gb), y(ga)
            if gy1 - gy0 < 6:
                mid_ = (gy0 + gy1) / 2
                gy0, gy1 = mid_ - 3, mid_ + 3
            g += (f'<rect x="{gx0:.1f}" y="{gy0:.1f}" width="{W - R - gx0:.1f}" height="{gy1 - gy0:.1f}" fill="{col}" opacity=".3"/>'
                  f'<line x1="{gx0:.1f}" x2="{W - R}" y1="{gy0:.1f}" y2="{gy0:.1f}" stroke="{col}" stroke-width="1.2"/>'
                  f'<line x1="{gx0:.1f}" x2="{W - R}" y1="{gy1:.1f}" y2="{gy1:.1f}" stroke="{col}" stroke-width="1.2"/>'
                  f'<text x="{gx0 - 3:.1f}" y="{(gy0 + gy1) / 2 + 3:.1f}" text-anchor="end" class="tag" fill="{col}" stroke="#fff" stroke-width="3" paint-order="stroke">{"向上" if sg["d"] > 0 else "向下"}缺口 {_fp(ga)}～{_fp(gb)}（未補）</text>')
        if sg.get("lvl") is not None:
            ly = y(sg["lvl"])
            lx0 = xs[max(0, j - 20)]
            g += (f'<line x1="{lx0:.1f}" x2="{W - R}" y1="{ly:.1f}" y2="{ly:.1f}" stroke="{col}" stroke-width="1.4" stroke-dasharray="5 3"/>'
                  f'<text x="{W - R + 3}" y="{ly + 3:.1f}" class="tag" fill="{col}">{_fp(sg["lvl"])}</text>'
                  f'<text x="{lx0 + 2:.1f}" y="{ly - 4:.1f}" class="tag" fill="{col}">近 20 日{"高點" if sg["d"] > 0 else "低點"}</text>')
        if sg["cat"] in ("型態", "價位") or sg.get("pid"):
            cy_ = (y(k["h"][j]) + y(k["l"][j])) / 2
            g += (f'<ellipse cx="{x:.1f}" cy="{cy_:.1f}" rx="{max(min(max(cw * 1.5, 6), W - R - x - 1), 3):.1f}" ry="{max((y(k["l"][j]) - y(k["h"][j])) / 2 + 6, 10):.1f}" '
                  f'fill="none" stroke="{col}" stroke-width="1.6"/>')
        if not sg.get("gap"):
            hx0, hx1 = max(x - cw * 2.2, L), min(x + cw * 2.2, W - R)
            g += (f'<rect x="{hx0:.1f}" y="{PT}" width="{hx1 - hx0:.1f}" height="{PB - PT}" fill="{col}" opacity=".10" rx="3"/>'
                  f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{PT}" y2="{PB}" stroke="{col}" stroke-width="1" stroke-dasharray="3 3"/>')
            label = f'{sg["name"]}・{_md_date(k, j)}'
            lw = sum(10 if ord(ch) > 255 else 5.6 for ch in label) + 16
            tx = min(max(x, L + lw / 2), W - R - lw / 2)
            g += (f'<rect x="{tx - lw / 2:.1f}" y="{PT + 2}" width="{lw:.1f}" height="16" rx="8" fill="{col}"/>'
                  f'<text x="{tx:.1f}" y="{PT + 13.5}" text-anchor="middle" class="sg-t">{html.escape(label)}</text>')
        parts.append(f'<g class="ov o-s{si}">{g}</g>')
    # 成交量（張）
    vols = [v or 0 for v in k["v"]]
    vmax = max(vols + [x or 0 for x in k["vma"]]) or 1
    vy = lambda val: VB - val / vmax * (VB - VT)
    bars = "".join(f'<rect class="{"cu" if c_ >= o_ else "cd"}" x="{x - bw / 2:.1f}" y="{vy(v):.1f}" width="{bw:.1f}" height="{VB - vy(v):.1f}"/>'
                   for x, v, o_, c_ in zip(xs, vols, k["o"], k["c"]) if v)
    parts.append(f'<line class="g" x1="{L}" x2="{W - R}" y1="{VB}" y2="{VB}"/><g class="vol">{bars}</g>'
                 f'<text class="ax" x="{W - R + 3}" y="{VT + 6}">量</text>')
    parts.append('<g class="ov o-spike">' + "".join(
        f'<g class="mk-s"><circle cx="{xs[j]:.1f}" cy="{vy(k["v"][j]) - 4:.1f}" r="2.6"/>'
        f'<text x="{xs[j]:.1f}" y="{vy(k["v"][j]) - 8:.1f}" text-anchor="middle">爆量{r:.1f}倍</text></g>'
        for j, r in mk["spike"][-4:]) + '</g>')
    for si, sg in enumerate(sigs):
        if sg.get("skip"):
            continue
        if sg["cat"] == "量能":
            j = sg["j"]
            parts.append(f'<g class="ov o-s{si}"><rect x="{xs[j] - cw * 1.1:.1f}" y="{VT}" width="{cw * 2.2:.1f}" height="{VB - VT}" fill="#f59e0b" opacity=".25"/>'
                         f'<text x="{min(xs[j], W - R - 30):.1f}" y="{VT + 10}" text-anchor="middle" class="tag" fill="#b7791f">量是平常的 {sg["r"]:.1f} 倍</text></g>')
    parts.append(f'<g class="ov o-vma">{_poly(xs, k["vma"], vy, "ml vma")}'
                 f'<text class="tag vma-t" x="{W - R + 3}" y="{VT + 18}">20日均量</text></g>')
    main = f'<svg class="spk-svg" viewBox="0 0 {W} {VB + 16}" role="img" aria-label="日 K 線">{"".join(parts)}</svg>'

    # 副圖：RSI / KD / MACD
    SH = 70

    def sub(cls, title, body, guides):
        g = "".join(f'<line class="g{" gd" if dash else ""}" x1="{L}" x2="{W - R}" y1="{gy:.1f}" y2="{gy:.1f}"/>'
                    f'<text class="ax" x="{W - R + 3}" y="{gy + 3:.1f}">{txt}</text>' for gy, txt, dash in guides)
        return (f'<div class="spk-sub {cls}"><div class="spk-sub-h">{title}</div>'
                f'<svg class="spk-svg" viewBox="0 0 {W} {SH}">{g}{body}</svg></div>')
    sy = lambda val, a, b: 6 + (b - val) / (b - a) * (SH - 12)
    rsi_y = lambda val: sy(val, 0, 100)
    subs = [sub("s-rsi", "RSI 14　70 以上偏熱、30 以下偏冷", _poly(xs, k["rsi"], rsi_y, "ml m20"),
                [(rsi_y(70), "70", True), (rsi_y(50), "50", False), (rsi_y(30), "30", True)])]
    kk, dd = k["kd"]
    kd_marks = ""
    for si, sg in enumerate(sigs):
        if sg.get("skip"):
            continue
        if sg["cat"] == "KD":
            xj = xs[sg["j"]]
            col_ = "#d93025" if sg["d"] > 0 else "#0b8f55"
            kd_marks += (f'<g class="ov o-s{si}"><rect x="{xj - cw * 2.2:.1f}" y="0" width="{cw * 4.4:.1f}" height="{SH}" fill="{col_}" opacity=".13"/>'
                         f'<line x1="{xj:.1f}" x2="{xj:.1f}" y1="0" y2="{SH}" stroke="{col_}" stroke-width="1" stroke-dasharray="3 3"/></g>')
    subs.append(sub("s-kd", '<i class="m5"></i>K　<i class="m60"></i>D　80 以上高檔、20 以下低檔',
                    _poly(xs, kk, rsi_y, "ml m5") + _poly(xs, dd, rsi_y, "ml m60") + kd_marks,
                    [(rsi_y(80), "80", True), (rsi_y(50), "50", False), (rsi_y(20), "20", True)]))
    dif, sig, hist = k["macd"]
    mvals = [abs(x) for x in dif + sig + hist if x is not None] or [1]
    mm = max(mvals) or 1
    my = lambda val: sy(val, -mm, mm)
    hbars = "".join(f'<rect class="{"cu" if hv >= 0 else "cd"}" x="{x - bw / 2:.1f}" y="{min(my(0), my(hv)):.1f}" '
                    f'width="{bw:.1f}" height="{max(.6, abs(my(hv) - my(0))):.1f}"/>'
                    for x, hv in zip(xs, hist) if hv is not None)
    subs.append(sub("s-macd", '<i class="m5"></i>DIF　<i class="m60"></i>訊號線　柱狀體＝DIF－訊號',
                    hbars + _poly(xs, dif, my, "ml m5") + _poly(xs, sig, my, "ml m60"), [(my(0), "0", False)]))
    bv = [abs(x) for x in k["bias"] if x is not None] or [1]
    bm = max(bv) or 1
    by = lambda val: sy(val, -bm, bm)
    bbars = "".join(f'<rect class="{"cu" if bv_ >= 0 else "cd"}" x="{x - bw / 2:.1f}" y="{min(by(0), by(bv_)):.1f}" '
                    f'width="{bw:.1f}" height="{max(.6, abs(by(bv_) - by(0))):.1f}"/>'
                    for x, bv_ in zip(xs, k["bias"]) if bv_ is not None)
    subs.append(sub("s-bias", "乖離率（股價離 20 日線幾 %）　太高容易拉回、太低容易反彈",
                    bbars, [(by(0), "0%", False), (by(bm * .66), f"+{bm * .66:.0f}%", True), (by(-bm * .66), f"-{bm * .66:.0f}%", True)]))
    return f'<div class="spx-kbox">{main}{"".join(subs)}</div>'


ZOOM_BARS = 30


def _slice_k(k, a):
    """取 K 線資料第 a 根之後的視窗（指標用完整資料算好再切，數值不變）。"""
    z = dict(k)
    for key in ("dates", "o", "h", "l", "c", "v", "vma", "bias", "rsi"):
        z[key] = k[key][a:]
    z["ma"] = {n_: arr[a:] for n_, arr in k["ma"].items()}
    for key in ("boll", "kd", "macd"):
        z[key] = tuple(arr[a:] for arr in k[key])
    m = k["marks"]
    z["marks"] = {
        "cross": [(j - a, d) for j, d in m["cross"] if j >= a],
        "kdx": [(j - a, d) for j, d in m["kdx"] if j >= a],
        "brk": [(j - a, d) for j, d in m["brk"] if j >= a],
        "spike": [(j - a, r) for j, r in m["spike"] if j >= a],
        "gap": [(j - a, lo_, hi_, None if f_ is None else f_ - a, d) for j, lo_, hi_, f_, d in m["gap"] if j >= a],
        "pat": [(j - a, pid, d, name) for j, pid, d, name in m["pat"] if j >= a],
    }
    return z


def zoom_view(k, sigs, bars=ZOOM_BARS):
    """點選訊號時用的拉近視窗：回傳 (視窗資料, 視窗內的訊號清單, 可拉近的訊號編號)。"""
    n = len(k["c"])
    a = max(0, n - bars)
    zs, ok = [], []
    for si, sg in enumerate(sigs):
        if sg["j"] >= a:
            zs.append(dict(sg, j=sg["j"] - a))
            ok.append(si)
        else:
            zs.append(dict(sg, skip=True))
    return _slice_k(k, a), zs, ok


def render_kline_pair(k, sigs):
    """完整 90 日圖 ＋ 拉近 40 日圖（點訊號時自動拉近，可切回全部）。"""
    full = render_kline(k, sigs)
    if not k or len(k["c"]) <= ZOOM_BARS + 5 or not sigs:
        return full, []
    kz, zs, ok = zoom_view(k, sigs)
    if not ok:
        return full, []
    zoom = render_kline(kz, zs, cid="spk-clip-z")
    full = full.replace('<div class="spx-kbox">', '<div class="spx-kbox spx-kbox-full"><label class="spk-zm spk-zm-back" for="spk-full">拉近看</label>', 1)
    zoom = zoom.replace('<div class="spx-kbox">', f'<div class="spx-kbox spx-kbox-zoom"><label class="spk-zm" for="spk-full">看全部 {len(k["c"])} 天</label>', 1)
    return full + zoom, ok


def kline_css():
    rules = []
    for si in range(8):
        rules.append(f"#spk-s{si}:checked~.spx-kbox .o-s{si}{{display:inline}}")
        rules.append(f"#spk-s{si}:checked~.spk-sigs label[for=spk-s{si}]{{background:linear-gradient(90deg,rgba(47,111,219,.09),transparent)}}")
        rules.append(f"#spk-s{si}:checked~.spk-sigs label[for=spk-s{si}] u{{background:#2f6fdb;color:#fff}}")
        rules.append(f"#spk-s{si}:checked~.spk-sigs label[for=spk-s{si}] u::after{{content:'收起'}}")
        rules.append(f"#spk-s{si}:checked~.spk-sigs label[for=spk-s{si}]+.sgx{{display:block}}")

    for tid, layers in list(_ITEM_LAYERS.items()) + [("pt" + p[0], ["o-pt" + p[0]]) for p in PATTERNS]:
        for layer in layers:
            disp = "block" if layer.startswith("s-") else "inline"
            rules.append(f"#spk-{tid}:checked~.spx-kbox .{layer}{{display:{disp}}}")
        rules.append(f"#spk-{tid}:checked~.spk-cards [data-for={tid}]{{display:block}}")
        rules.append(f"#spk-{tid}:checked~* label[for=spk-{tid}]{{color:#fff!important;background:#2f6fdb!important;border-color:#2f6fdb!important}}")
        rules.append(f"#spk-{tid}:checked~.spk-sum label[for=spk-{tid}]{{background:#e8f0ff!important;color:#1d2939!important;border-radius:8px}}")
        rules.append(f"#spk-{tid}:checked~.spk-sum label[for=spk-{tid}] em::after{{content:'收起'}}")
    for c, _ in _CATS:
        rules.append(f"#spc-{c}:checked~.spk-adv .r-{c}{{display:flex}}")
        rules.append(f"#spc-{c}:checked~.spk-adv label[for=spc-{c}]{{background:#fff;color:#1d2939;box-shadow:0 1px 4px rgba(0,0,0,.12)}}")
    return "\n".join(rules)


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
.spk{position:relative}
.spk-ck{position:absolute!important;width:1px!important;height:1px!important;opacity:0;pointer-events:none;margin:0;left:0;top:0}
.spx-kbox-zoom{display:none;animation:spk-zoom .42s cubic-bezier(.22,.8,.26,1)}@keyframes spk-zoom{from{opacity:.2;transform:scale(.96)}to{opacity:1;transform:none}}
.spx-kbox{position:relative;margin:4px 0 6px;border-radius:12px;background:#fbfcf8;border:1px solid #eef0e8;padding:6px 4px 4px}
.spk-svg{display:block;width:100%;height:auto;overflow:visible}
.spk-svg .g{stroke:#e8ebe3;stroke-width:.8}.spk-svg .gd{stroke-dasharray:3 3;stroke:#cfd5ca}
.spk-svg .ax{font-size:8.5px;font-weight:700;fill:#8a948b}
.spk-svg .cu line,.spk-svg line.cu{stroke:#d93025;stroke-width:1}.spk-svg .cu rect,.spk-svg rect.cu{fill:#d93025}
.spk-svg .cd line,.spk-svg line.cd{stroke:#0b8f55;stroke-width:1}.spk-svg .cd rect,.spk-svg rect.cd{fill:#0b8f55}
.spk-svg .vol rect{opacity:.45}
.spk-svg .ov,.spx-kbox .spk-sub{display:none}
.spk-zm{display:block;width:max-content;margin:0 6px 4px auto;font-size:11.5px;font-weight:800;color:#2f6fdb;background:rgba(255,255,255,.92);border:1px solid #d6e2f7;border-radius:999px;padding:3px 10px;cursor:pointer;-webkit-tap-highlight-color:transparent}.spx-kbox .spk-zm-back{display:none}
.spk-svg .ml{fill:none;stroke-width:1.4;stroke-linejoin:round}
.spk-svg .ml.m5{stroke:#f59e0b}.spk-svg .tag.m5{fill:#b7791f}
.spk-svg .ml.m20{stroke:#2f6fdb}.spk-svg .tag.m20{fill:#2f6fdb}
.spk-svg .ml.m60{stroke:#8b5cf6}.spk-svg .tag.m60{fill:#7c3aed}
.spk-svg .ml.m120{stroke:#0e9aa7}.spk-svg .tag.m120{fill:#0e7f8a}
.spk-svg .ml.m240{stroke:#64748b}.spk-svg .tag.m240{fill:#475569}
.spk-svg .ml.vma{stroke:#f59e0b;stroke-dasharray:3 2}
.spk-svg .tag{font-size:8.5px;font-weight:800;fill:#3d4b42;paint-order:stroke;stroke:#fbfcf8;stroke-width:2.5px;stroke-linejoin:round}
.spk-svg .bb{fill:none;stroke:#c084fc;stroke-width:1.1}.spk-svg .bb-m{fill:none;stroke:#c084fc;stroke-width:1;stroke-dasharray:3 3}
.spk-svg .bb-f{fill:#c084fc;opacity:.1}.spk-svg .bb-t{fill:#9333ea}.spk-svg .bb-dot{fill:#fff;stroke:#9333ea;stroke-width:2}
.spk-svg .hl{stroke-width:1.2;stroke-dasharray:5 4}
.spk-svg .o-res .hl{stroke:#d93025}.spk-svg .o-res .tag{fill:#b5443c}
.spk-svg .o-sup .hl{stroke:#0b8f55}.spk-svg .o-sup .tag{fill:#26734e}
.spk-svg .o-h52 .hl{stroke:#f59e0b}.spk-svg .o-h52 .tag{fill:#b7791f}
.spk-svg .o-l52 .hl{stroke:#64748b}.spk-svg .o-l52 .tag{fill:#475569}
.spk-svg .gap.gu{fill:#d93025;opacity:.16}.spk-svg .gap.gd{fill:#0b8f55;opacity:.16}.spk-svg .gap-t{fill:#5e6b61}
.spk-svg .mk-u path{fill:#d93025}.spk-svg .mk-d path{fill:#0b8f55}
.spk-svg .mk-u text,.spk-svg .mk-d text{font-size:8px;font-weight:900;paint-order:stroke;stroke:#fff;stroke-width:2.5px}
.spk-svg .mk-u text{fill:#b5443c}.spk-svg .mk-d text{fill:#26734e}
.spk-svg .mk-p text{font-size:8.5px}
.spk-svg .mk-s circle{fill:#f59e0b}.spk-svg .mk-s text{font-size:7.5px;font-weight:900;fill:#b7791f;paint-order:stroke;stroke:#fff;stroke-width:2.5px}
.spk-sub{margin-top:6px;border-top:1px solid #eef0e8;padding-top:4px}
.spk-sub-h{font-size:11px;font-weight:800;color:#5e6b61;margin:0 2px 2px}
.spk-sub-h i{display:inline-block;width:10px;height:3px;border-radius:2px;margin:0 3px 2px 0;vertical-align:middle}
.spk-sub-h i.m5{background:#f59e0b}.spk-sub-h i.m60{background:#8b5cf6}
.spk-sigs{margin:10px 0 6px;padding:2px 12px;border-radius:12px;background:var(--st-soft,#f3f6f9)}
.spk-sigh{display:flex;justify-content:space-between;align-items:baseline;margin:10px 0 2px}
.spk-sigh b{font-size:14px;font-weight:900;color:var(--st-ink,#1d2939)}.spk-sigh small{font-size:11px;color:var(--st-ink-faint,#8a948b)}
.spk-sg{display:grid;grid-template-columns:10px minmax(0,1fr) auto auto;gap:10px;align-items:center;padding:10px 0;cursor:pointer;-webkit-tap-highlight-color:transparent}
.spk-sg+.spk-sg{border-top:1px solid var(--st-sep,#e3e9ef)}
.spk-sg .dot{width:9px;height:9px;border-radius:50%;background:#94a3b8}.spk-sg .dot.u{background:#d93025}.spk-sg .dot.d{background:#0b8f55}.spk-sg .dot.f{background:#f59e0b}
.spk-sg .sgm b{display:block;font-size:14px;font-weight:800;color:var(--st-ink,#1d2939)}.spk-sg .sgm small{font-size:11.5px;color:var(--st-ink-faint,#8a948b);font-weight:600}
.spk-sg em{font-style:normal;font-size:12px;font-weight:800}.spk-sg em.u{color:#d93025!important}.spk-sg em.d{color:#0b8f55!important}.spk-sg em.f{color:#b7791f!important}
.spk-sg u{text-decoration:none;font-size:11.5px;font-weight:800;color:#2f6fdb;background:#e8f0ff;border-radius:999px;padding:4px 10px;white-space:nowrap}
.spk-sg u::after{content:"標在圖上"}
.sgx{display:none;margin:0 0 10px 19px;padding:9px 11px;border-radius:10px;background:var(--st-card,#fff);font-size:13px;line-height:1.6;color:var(--st-ink-soft,#4d6074);font-weight:600}
.sgx b{display:block;font-size:11.5px;color:#2f6fdb;margin-bottom:2px}.sgx small{display:block;margin-top:4px;font-size:11px;color:var(--st-ink-faint,#8a948b)}
.spk-sg+.sgx+.spk-sg{border-top:1px solid var(--st-sep,#e3e9ef)}
.spk-advbtn{display:flex;justify-content:space-between;align-items:center;margin:8px 0;padding:11px 12px;border-radius:12px;background:var(--st-soft,#f3f6f9);font-size:13px;font-weight:800;color:var(--st-ink-soft,#4d6074);cursor:pointer}
.spk-advbtn::before{content:"進階指標（均線、布林、RSI、KD、MACD…）"}.spk-advbtn::after{content:"▾"}
#spk-adv:checked~.spk-advbtn::after{content:"▴"}
.spk-adv{display:none}#spk-adv:checked~.spk-adv{display:block}
.spk-svg .sg-t{font-size:9.5px;font-weight:800;fill:#fff;stroke:none}
.spk-sum{margin:2px 0 8px;padding:10px 10px 6px;border-radius:12px;background:#f3f6fb;border:1px solid #e3e9f2}
.spk-sum-h{font-size:13px;font-weight:900;color:#1d2939;margin:0 0 6px;display:flex;justify-content:space-between;align-items:baseline}
.spk-sum-h small{font-size:10.5px;font-weight:700;color:#8a948b}
.spk-pt{display:grid;grid-template-columns:10px 1fr auto;gap:8px;align-items:center;padding:7px 2px;border-top:1px solid #e6ebf2;cursor:pointer;-webkit-tap-highlight-color:transparent;font-size:13px;font-weight:700;color:#26382f;line-height:1.4}
.spk-pt:first-of-type{border-top:0}
.spk-pt i{width:8px;height:8px;border-radius:50%;background:#94a3b8}
.spk-pt.u i{background:#d93025}.spk-pt.d i{background:#0b8f55}
.spk-pt em{font-style:normal;font-size:11px;font-weight:900;color:#2f6fdb;white-space:nowrap}
.spk-pt em::after{content:"看圖 ›"}
.spk-sum label.spk-pt[for]{background:none!important;border-color:#e6ebf2!important;color:#26382f!important}
.spk-hintbar{margin:6px 2px;font-size:12px;font-weight:800;color:#2f6fdb;display:none}
#spk-none:checked~.spk-hintbar{display:block}
.spk-cards{margin:6px 0 8px}
.spk-card{display:none;padding:10px 12px;border-radius:12px;background:#fff;border:1.5px solid #2f6fdb;animation:spk-in .28s cubic-bezier(.22,.8,.26,1) both}
.spk-ch{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:0 0 4px}
.spk-ch b{font-size:14px;font-weight:900;color:#1d2939}
.spk-v{font-size:13px;font-weight:900;color:#26382f;font-variant-numeric:tabular-nums;text-align:right}
.spk-p{margin:6px 0 4px;font-size:12.5px;line-height:1.6;font-weight:600;color:#4d5d52}
.spk-p b{color:#1d2939}
.spk-x{display:inline-block;font-size:11.5px;font-weight:800;color:#2f6fdb;cursor:pointer;padding:2px 0}
.spk-tabs{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;padding:3px;border-radius:11px;background:#eef1ea;margin:4px 0 8px}
.spk-tab{text-align:center;padding:7px 0;border-radius:9px;font-size:13px;font-weight:800;color:#6b766d;cursor:pointer;-webkit-tap-highlight-color:transparent}
.spk-rows{margin:0 0 10px}
.spk-row{display:none;flex-wrap:wrap;gap:6px}
.spk-none-t{font-size:12px;color:#8a948b}
.spk-pill{display:inline-flex;align-items:center;min-height:32px;padding:0 13px;border-radius:999px;border:1.5px solid #e1e5dc;background:#fff;font-size:12.5px;font-weight:800;color:#3d4b42;cursor:pointer;-webkit-tap-highlight-color:transparent;white-space:nowrap}
@keyframes spk-in{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
"""

SPX_CSS += kline_css()
