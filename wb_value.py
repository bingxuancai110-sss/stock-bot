"""選股工作台「黑馬」內頁的價值卡：現在貴不貴、營收有沒有成長、有沒有賺錢。

只做計算與排版，不連網、不碰資料庫。build() 算數字與判讀，render() 轉成 HTML；
樣式在 main.py 的 WORKBENCH_V2_CSS（#wb-detail .wbv*）。只影響顯示，不影響黑馬評分。
"""
from datetime import date
from html import escape
from statistics import median

from quarterly_financials import margins

MIN_PEERS = 5          # 同業少於這個數就不比
CHEAP, DEAR = 0.8, 1.2  # 相對同業中位數的倍數
MIN_BAND_DAYS = 120    # 至少要有這麼多天的本益比，才和自己的過去比
SAME = 0.03            # 官方本益比與季報算出來的差在 3% 內，視為同一個口徑


def _n(value, digits=2):
    return f"{value:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{value:,.0f}"


def _signed(value):
    return f"{value:+,.1f}%"


def _announced(year, season):
    """該季財報的法定公告期限；在這天之前，市場還看不到那一季的 EPS。"""
    y = year + 1911
    return {1: date(y, 5, 15), 2: date(y, 8, 14), 3: date(y, 11, 14), 4: date(y + 1, 3, 31)}[season]


def _rolling_eps(quarters):
    """[(公告日, 連續四季 EPS 合計)]，由舊到新；中間缺季就跳過。"""
    out = []
    for i in range(3, len(quarters)):
        part = quarters[i - 3:i + 1]
        order = [y * 4 + s for y, s, _v in part]
        eps = [v[4] for _y, _s, v in part]
        if order[-1] - order[0] == 3 and None not in eps:
            out.append((_announced(*part[-1][:2]), sum(eps)))
    return out


def _pe_band(closes, rolling, now_pe):
    """和自己過去一年比：最低、最高、中位數，以及有幾成的日子比現在便宜。"""
    values = []
    for day, close in closes[-250:]:
        known = [eps for since, eps in rolling if since <= day]
        if known and known[-1] > 0:
            values.append(close / known[-1])
    if len(values) < MIN_BAND_DAYS or not now_pe or abs(values[-1] / now_pe - 1) > SAME:
        return None
    return {"low": min(values), "high": max(values), "mid": median(values), "now": values[-1],
            "cheaper": round(sum(v < values[-1] for v in values) / len(values) * 100), "days": len(values)}


def _span(days):
    return "過去一年" if days >= 230 else f"近 {round(days / 21)} 個月"


def _against(value, peer):
    if not value or not peer:
        return None
    ratio = value / peer
    return "cheap" if ratio <= CHEAP else "dear" if ratio >= DEAR else "fair"


def to_latest(raw, closes, valued_on):
    """官方估值是用它那天的收盤價算的，換成最新收盤價，才會和畫面上的股價一致；回 (本益比, 淨值比, 殖利率)。"""
    pe, pb, dy = raw.get("pe"), raw.get("pb"), raw.get("yield")
    base = [close for day, close in closes if valued_on and day <= valued_on]
    if base and closes[-1][1]:
        move = closes[-1][1] / base[-1]
        pe, pb, dy = pe and pe * move, pb and pb * move, dy and dy / move
    return pe, pb, dy


def _valuation(code, closes, valuation, valued_on, industries, rolling, cum_yoy):
    pe, pb, dy = to_latest((valuation or {}).get(code) or {}, closes, valued_on)
    price = closes[-1][1] if closes else None
    if price and not pe and rolling and rolling[-1][1] > 0:
        pe = price / rolling[-1][1]  # 官方沒給本益比，但季報是賺錢的
    mine = str((industries or {}).get(code) or "").strip().zfill(2)
    peers = [v for c, v in (valuation or {}).items()
             if c != code and isinstance(v, dict) and str(industries.get(c) or "").strip().zfill(2) == mine] if mine != "00" else []

    def middle(key):
        values = [v[key] for v in peers if v.get(key)]
        return median(values) if len(values) >= MIN_PEERS else None

    eps = price / pe if price and pe else None
    if eps and rolling and abs(rolling[-1][1] / eps - 1) <= SAME:
        eps = rolling[-1][1]
    band = _pe_band(closes, rolling, pe)
    peer = {"pe": middle("pe"), "pb": middle("pb"), "yield": middle("yield")}
    votes = [_against(pe, peer["pe"]) if pe else _against(pb, peer["pb"])]
    if band:
        votes.append("dear" if band["cheaper"] >= 70 else "cheap" if band["cheaper"] <= 30 else "fair")
    votes = [v for v in votes if v]
    score = sum({"dear": 1, "cheap": -1}.get(v, 0) for v in votes)
    return {"price": price, "day": closes[-1][0] if closes else None, "pe": pe, "pb": pb, "yield": dy, "eps": eps,
            "peg": pe / cum_yoy if pe and cum_yoy and cum_yoy > 0 else None, "cum_yoy": cum_yoy,
            "peer": peer, "peers": len(peers), "band": band,
            "state": None if not votes else "dear" if score > 0 else "cheap" if score < 0 else "fair"}


def _trend(pct, small):
    return "up" if pct >= small else "down" if pct <= -small else "flat"


def _revenue(rows):
    """rows: [(期別, 月營收千元, 年增%, 累計年增%)] 由舊到新。"""
    rows = [r for r in rows or [] if r[1]][-12:]
    if not rows:
        return None
    # 只畫最後一段連續的月份：中間缺月份時，橫軸會從 9 月直接跳到 1 月，連續成長月數也會算錯。
    month_no = []
    for r in rows:
        digits = "".join(ch for ch in str(r[0]) if ch.isdigit())
        month_no.append(int(digits[:-2]) * 12 + int(digits[-2:]))
    start = len(rows) - 1
    while start and month_no[start] - month_no[start - 1] == 1:
        start -= 1
    rows = rows[start:]
    months = [{"label": f"{int(str(p)[-2:])}月", "now": rev / 1e5, "yoy": yoy,
               "last": rev / (1 + yoy / 100) / 1e5 if yoy is not None and yoy > -99 else None}
              for p, rev, yoy, _cum in rows]
    known = [m["yoy"] for m in months if m["yoy"] is not None]
    streak = 0
    if known:
        for y in reversed(known):
            if y * known[-1] <= 0:
                break
            streak += 1
    recent = sum(known[-3:]) / len(known[-3:]) if known else None
    return {"months": months, "yoy": months[-1]["yoy"], "cum": rows[-1][3], "recent": recent, "streak": streak,
            "growing": bool(known and known[-1] > 0), "known": len(known),
            "state": None if recent is None else _trend(recent, 5)}


def _profit(quarters):
    quarters = [q for q in quarters or [] if q[2][4] is not None][-8:]
    if not quarters:
        return None
    rows = [{"label": f"{y}Q{s}", "key": (y, s), **margins(v)} for y, s, v in quarters]
    last = rows[-1]
    ago = next((r for r in rows if r["key"] == (last["key"][0] - 1, last["key"][1])), None)
    sums = {day: eps for day, eps in _rolling_eps(quarters)}
    now = sums.get(_announced(*last["key"]))
    before = sums.get(_announced(last["key"][0] - 1, last["key"][1]))
    if now is None:
        state = None
    elif now <= 0:
        state = "loss"
    elif before is None:
        state = None
    elif before <= 0:
        state = "turn"
    else:
        state = _trend((now / before - 1) * 100, 10)
    return {"rows": rows, "last": last, "ago": ago, "eps4": now, "before": before, "state": state,
            "pct": (now / before - 1) * 100 if now and before and now > 0 and before > 0 else None}


def _verdict(value, revenue, profit):
    r, p = revenue and revenue["state"], profit and profit["state"]
    words = {"up": "成長", "down": "衰退", "flat": "持平"}
    good = r == "up" and p in ("up", "turn", None) or p in ("up", "turn") and r is None
    if p == "loss":  # 虧損時「便宜」沒有意義，不拿股價下結論
        return {"up": "營收有成長，但還在虧損"}.get(r, "公司還在虧損") + "，先看能不能轉盈"
    if p == "turn":
        head = "已經轉虧為盈" + (f"，營收{words[r]}" if r else "")
    elif r and p:
        head = (f"營收和獲利都{'在' if r != 'flat' else ''}{words[r]}" if r == p else
                "營收有成長，獲利還沒跟上" if r == "up" else f"營收{words[r]}，獲利{words[p]}")
    elif r or p:
        head = f"營收{words[r]}" if r else f"獲利{words[p]}"
    else:
        head = ""
    tail = {"cheap": "股價也不貴" if good else "股價不貴", "fair": "股價在合理範圍", "dear": "但股價不便宜" if good else "股價也不便宜"}.get(value["state"], "")
    return "，".join(x for x in (head, tail) if x) or "估值與財報資料還不夠，先看走勢"


def _note(value):
    pe, peer, band = value["pe"], value["peer"]["pe"], value["band"]
    if not pe:
        return "近四季沒有獲利，算不出本益比" if value["pb"] else ""
    parts = []
    if peer:
        ratio = pe / peer
        parts.append(f"本益比 {_n(pe, 1)} 倍，" + ("和同業差不多" if abs(ratio - 1) < .05 else f"是同業的 {_n(ratio, 1)} 倍" if ratio >= 2 else f"比同業{'高' if ratio > 1 else '低'} {abs(ratio - 1) * 100:.0f}%"))
    if band:
        parts.append(f"{_span(band['days'])}{'只' if band['cheaper'] <= 30 else ''}有 {band['cheaper']}% 的日子比現在便宜")
    return "；".join(parts) or f"本益比 {_n(pe, 1)} 倍"


def build(code, closes, valuation, valued_on, industries, industry_label, rev_rows, quarters):
    """closes: [(date, 收盤)] 由舊到新；quarters: FinancialStore.quarters() 的單季資料。都沒有就回 None。"""
    revenue, profit = _revenue(rev_rows), _profit(quarters)
    value = _valuation(code, closes or [], valuation or {}, valued_on, industries or {}, _rolling_eps(quarters or []),
                       revenue and revenue["cum"])
    if not revenue and not profit and not value["pe"] and not value["pb"]:
        return None
    return {"value": value, "revenue": revenue, "profit": profit, "industry": industry_label or "同產業",
            "verdict": _verdict(value, revenue, profit), "note": _note(value)}


# ── 排版 ──────────────────────────────────────────────────────────────

STATE = {"cheap": ("不貴", "navy"), "fair": ("合理", "soft"), "dear": ("偏貴", "warn")}
TREND = {"up": ("成長", "up"), "down": ("衰退", "down"), "flat": ("持平", "soft"), "loss": ("虧損", "down"), "turn": ("轉盈", "up")}
NONE = ("—", "soft")
BESIDE = {"cheap": ("低於同業", "navy"), "fair": ("接近同業", "soft"), "dear": ("高於同業", "warn")}


def _state(value):
    """沒有本益比時只比淨值比，不能說貴或便宜，只說和同業比是高是低。"""
    return (STATE if value["pe"] else BESIDE).get(value["state"], NONE)


def _tone(value):
    return "up" if value > 0 else "down" if value < 0 else "soft"


def _pillars(data):
    value, revenue, profit = data["value"], data["revenue"], data["profit"]
    items = [
        ("股價", *_state(value), f"本益比 {_n(value['pe'], 1)}" if value["pe"] else f"淨值比 {_n(value['pb'])}" if value["pb"] else "沒有資料"),
        ("營收", *TREND.get(revenue and revenue["state"], NONE), f"單月 {revenue['yoy']:+.0f}%" if revenue and revenue["yoy"] is not None else "沒有資料"),
        ("獲利", *TREND.get(profit and profit["state"], NONE), f"一年賺 {_n(profit['eps4'])} 元" if profit and profit["eps4"] is not None else "沒有資料")]
    return '<div class="wbv-pillars">' + "".join(
        f'<div><span>{a}</span><b class="wbv-{tone}">{word}</b><small>{escape(text)}</small></div>' for a, word, tone, text in items) + "</div>"


def _row(name, value, tag, tone, line, paragraphs):
    return (f'<details class="wbv-row"><summary><b>{name}</b><span>{escape(value)}</span><em class="wbv-{tone}">{tag}</em>'
            f'<small>{escape(line)}</small></summary>' + "".join(f"<p>{escape(p)}</p>" for p in paragraphs) + "</details>")


def _bars(items, unit):
    top = max(v for _l, v, _c in items)
    return '<div class="wbv-bars">' + "".join(
        f'<div><span>{escape(label)}</span><i><u class="{cls}" style="width:{max(2, v / top * 100):.1f}%"></u></i><b>{_n(v, 1)}{unit}</b></div>'
        for label, v, cls in items) + "</div>"


def _value_card(data):
    v, peer = data["value"], data["value"]["peer"]
    word, tone = _state(v)
    body, rows = "", []
    if v["pe"] and peer["pe"]:
        body += '<h5>和同產業比</h5>' + _bars([("這一檔", v["pe"], "me"), ("同業中位數", peer["pe"], "")], " 倍")
    if v["band"]:
        b = v["band"]
        at = lambda x: (x - b["low"]) / ((b["high"] - b["low"]) or 1) * 100
        body += (f'<h5>和自己{_span(b["days"])}比</h5><div class="wbv-band"><i style="left:{at(b["mid"]):.1f}%"></i><u style="left:{at(b["now"]):.1f}%"></u></div>'
                 f'<div class="wbv-ends"><span>最便宜<b>{_n(b["low"], 1)} 倍</b></span><span style="left:{min(78, max(22, at(b["mid"]))):.1f}%">中間<b>{_n(b["mid"], 1)} 倍</b></span><span>最貴<b>{_n(b["high"], 1)} 倍</b></span></div>')
    if v["pe"]:
        side = _against(v["pe"], peer["pe"])
        tag = BESIDE.get(side, NONE)
        rows.append(_row("本益比", f'{_n(v["pe"], 1)} 倍', *tag, f'照過去一年的獲利，大約 {_n(v["pe"], 0)} 年賺回股價', [
            f'股價除以過去四季每股賺的錢：{_n(v["price"])} ÷ {_n(v["eps"])} ≈ {_n(v["pe"], 1)}。數字越低，代表用越少錢買到同樣的獲利。',
            "不同產業不能直接比，所以拿同業來比。航運、鋼鐵、記憶體這類景氣循環股，賺最多的時候本益比反而最低，那時要更小心。"]))
    else:
        rows.append(_row("本益比", "算不出來", "—", "soft", "近四季沒有獲利，或還沒有資料", [
            "本益比是股價除以過去四季每股賺的錢。公司虧損時沒辦法算，改看下面的股價淨值比。"]))
    if v["pb"]:
        side = _against(v["pb"], peer["pb"])
        tag = BESIDE.get(side, NONE)
        rows.append(_row("股價淨值比", f'{_n(v["pb"])} 倍', *tag, f'同業中位數 {_n(peer["pb"])} 倍' if peer["pb"] else "股價是公司帳面價值的幾倍", [
            "把公司的資產扣掉負債，再除以股數，就是每股淨值。股價淨值比是股價為它的幾倍。",
            "1 倍以下，代表股價比帳面價值還低。很會賺錢的公司本來就會比較高，不一定是貴。"]))
    if v["yield"]:
        rows.append(_row("殖利率", f'{_n(v["yield"])}%', *(("配息高", "navy") if v["yield"] >= 5 else ("配息普通", "soft") if v["yield"] >= 2 else ("配息少", "soft")),
                         f'放 10 萬元，一年大約領 {_n(v["yield"] * 1000, 0)} 元', [
            "最近一年度配的現金股利，除以現在的股價。" + (f'同業中位數是 {_n(peer["yield"])}%。' if peer["yield"] else ""),
            "成長型公司常把錢留著擴大規模，配得少不一定不好。股價大跌也會讓殖利率變高，要一起看獲利。"]))
    if v["peg"]:
        g, cum = v["peg"], v["cum_yoy"]
        tag, line = ((("參考", "soft"), "營收成長太快或太突然，這個數字容易失真") if cum >= 100 or g <= .3 else
                     (("不貴", "navy"), "營收成長的速度，追得上股價") if g <= 1 else
                     (("偏高", "warn"), "股價漲得比營收成長快"))
        rows.append(_row("本益成長比", _n(g), *tag, line, [
            f'本益比除以今年累計營收年增率：{_n(v["pe"], 1)} ÷ {_n(cum, 1)} ≈ {_n(g)}。用來看「貴得有沒有道理」。',
            "1 以下，代表成長追得上股價；超過 1.5 就偏貴。這裡用營收成長代替獲利成長，只適合當參考。"]))
    when = f'用 {v["day"].month}/{v["day"].day} 收盤價算' if v["day"] else ""
    foot = "、".join(x for x in (f'同業是{data["industry"]} {v["peers"]} 檔' if peer["pe"] or peer["pb"] else "", when) if x)
    return (f'<section class="wbk-card wbv-card"><h4 class="wbk-h">現在貴不貴？<small class="wbv-{tone}">{word}</small></h4>{body}'
            f'<div class="wbv-rows">{"".join(rows)}</div>' + (f'<p class="wbk-foot">{escape(foot)}</p>' if foot else "") + "</section>")


W, BASE = 330, 118


def _label(x, y, text, cls=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" class="wbv-t {cls}">{escape(text)}</text>'


def _bar(x, w, h, cls, y=None):
    return f'<rect x="{x:.1f}" y="{BASE - h if y is None else y:.1f}" width="{w:.1f}" height="{max(h, 1):.1f}" rx="2" class="{cls}"/>'


def _revenue_card(r):
    if not r:
        return ""
    months, out = r["months"], []
    step = W / len(months)
    top = max([m["now"] for m in months] + [m["last"] or 0 for m in months])
    wide = min(step * .36, 24)
    for i, m in enumerate(months):
        mid = i * step + step / 2
        now, last = m["now"] / top * 84, (m["last"] or 0) / top * 84
        if m["last"]:
            out.append(_bar(mid - wide - 1, wide, last, "wbv-b-last"))
        out.append(_bar(mid + (1 if m["last"] else -wide / 2), wide, now, "wbv-b-now"))
        if m["yoy"] is not None and len(months) <= 7:
            out.append(_label(mid, BASE - max(now, last) - 7, f'{m["yoy"]:+.0f}%', "wbv-t-" + _tone(m["yoy"])))
        out.append(_label(mid, BASE + 15, m["label"]))
    word, tone = TREND.get(r["state"], NONE)
    fact = lambda name, v: f'<div><span>{name}</span><b class="wbv-{_tone(v)}">{_signed(v)}</b></div>' if v is not None else ""
    if not r["streak"]:
        line = ""
    elif r["streak"] == r["known"] and r["known"] > 1:
        line = f'近 {r["known"]} 個月，每個月都比去年同月{"多" if r["growing"] else "少"}'
    else:
        line = f'已經連續 {r["streak"]} 個月比去年同月{"多" if r["growing"] else "少"}'
    unit = "億元" if months[-1]["now"] >= 1 else "千萬元"
    amount = months[-1]["now"] if unit == "億元" else months[-1]["now"] * 10
    return (f'<section class="wbk-card wbv-card"><h4 class="wbk-h">營收有沒有成長？<small class="wbv-{tone}">{word}</small></h4>'
            f'<div class="wbv-facts"><div><span>{months[-1]["label"]}營收</span><b>{_n(amount, 1)} {unit}</b></div>{fact("比去年同月", r["yoy"])}{fact("今年累計", r["cum"])}</div>'
            f'<div class="wbv-key"><span><s class="wbv-k-last"></s>去年同月</span><span><s class="wbv-k-now"></s>今年</span></div>'
            f'<svg class="wbv-svg" viewBox="0 0 {W} {BASE + 20}" role="img" aria-label="{escape(line or "每月營收")}">{"".join(out)}</svg>'
            + (f'<p class="wbv-line">{line}</p>' if line else "") +
            '<details class="wbv-more"><summary>為什麼要跟去年同月比？</summary><p>很多行業有淡旺季，例如年底出貨多、過年工作天少。跟上個月比容易誤會，跟去年同一個月比，才看得出公司是不是真的變大。</p>'
            '<p>單月數字會跳動，最好連續幾個月都成長。如果某個月突然暴增，也可能只是去年那個月特別低。</p></details></section>')


def _profit_card(p):
    if not p:
        return ""
    rows, out = p["rows"], []
    step, wide = W / len(rows), min(W / len(rows) * .56, 26)
    high, low = max(0, *(r["eps"] for r in rows)), min(0, *(r["eps"] for r in rows))
    span = (high - low) or 1
    zero = 22 + high / span * (BASE - 34 if low < 0 else BASE - 22)
    scale = (zero - 22) / high if high else (BASE - 34) / span
    for i, r in enumerate(rows):
        mid, h = i * step + step / 2, abs(r["eps"]) * scale
        loss = r["eps"] < 0
        out.append(_bar(mid - wide / 2, wide, h, "wbv-b-loss" if loss else "wbv-b-now" if i >= len(rows) - 4 else "wbv-b-last", zero if loss else zero - h))
        out.append(_label(mid, zero + h + 12 if loss else zero - h - 6, f'{r["eps"]:.2f}', "wbv-t-ink"))
        out.append(_label(mid, BASE + 15, r["label"]))
    word, tone = TREND.get(p["state"], NONE)
    facts = ""
    if p["eps4"] is not None:
        facts = f'<div><span>近四季每股賺</span><b>{_n(p["eps4"])} 元</b></div>'
        if p["before"] is not None:
            facts += f'<div><span>前一年四季</span><b>{_n(p["before"])} 元</b></div>'
        if p["pct"] is not None:
            facts += f'<div><span>成長</span><b class="wbv-{_tone(p["pct"])}">{_signed(p["pct"])}</b></div>'
    last, ago, table = p["last"], p["ago"], ""
    if last["gross"] is not None:
        cells = []
        for key, name, what in (("gross", "毛利率", "賣 100 元，扣掉製造成本剩多少"), ("op", "營業利益率", "再扣掉人事、研發等開銷剩多少"), ("net", "淨利率", "最後真正賺到口袋的有多少")):
            if last[key] is None:
                continue
            gap = last[key] - ago[key] if ago and ago[key] is not None else None
            change = "" if gap is None else f'<em class="wbv-{_tone(round(gap, 1))}">{"▲" if gap >= .05 else "▼" if gap <= -.05 else ""}{abs(gap):.1f}</em>'
            cells.append(f'<div><b>{name}</b><span>{last[key]:.1f}%{change}</span><small>{what}</small></div>')
        table = (f'<h5>賺錢的能力<small>{last["label"]}' + ("，和去年同季比" if ago else "") + '</small></h5><div class="wbv-margins">' + "".join(cells) + "</div>")
    return (f'<section class="wbk-card wbv-card"><h4 class="wbk-h">有沒有賺錢？<small class="wbv-{tone}">{word}</small></h4>'
            f'<div class="wbv-facts">{facts}</div><h5>每季每股賺多少（元）</h5>'
            f'<svg class="wbv-svg" viewBox="0 0 {W} {BASE + 20}" role="img" aria-label="每季每股盈餘">{"".join(out)}</svg>{table}'
            '<details class="wbv-more"><summary>每股盈餘（EPS）是什麼？</summary><p>公司賺的錢，平均分到每一股是多少。手上有 1 張（1,000 股），每股賺 5 元，就等於公司這段時間幫這張股票賺了 5,000 元。</p>'
            '<p>有些公司會靠賣土地、賣股票賺一次性的錢。營業利益率一起變好，代表是本業真的在進步。</p></details></section>')


def render(data):
    """(標題卡裡的結論, 三張價值卡)。"""
    top = (f'<div class="wbk-verdict">{escape(data["verdict"])}' + (f'<small>{escape(data["note"])}</small>' if data["note"] else "")
           + f"</div>{_pillars(data)}")
    return top, _value_card(data) + _revenue_card(data["revenue"]) + _profit_card(data["profit"])
