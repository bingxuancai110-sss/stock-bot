"""個股頁：上面是股價、一句結論和評分，下面一列一個主題，點開才看細節。

細節卡片直接用選股工作台內頁的 wb_value／wb_flow／wb_kline，兩邊的數字和說法才會一樣。
這裡只做排版，不連網、不碰資料庫；樣式裡的 .wbk*／.wbv*／.wbf* 由 main.py 從工作台那份帶進來。
"""
from html import escape
import re

import caution
import live_quotes
import price_limits
import stock_compare
import wb_flow
import wb_value

LINK = re.compile(r"^https?://", re.I)


def _tone(value):
    return "up" if value and value > 0 else "down" if value and value < 0 else ""


def price_text(value):
    return "—" if value is None else f"{value:,.2f}" if value < 1000 else f"{value:,.0f}"


def change_html(pct):
    if pct is None:
        return ""
    return f'<span class="{_tone(pct)}">{"▲" if pct > 0 else "▼" if pct < 0 else ""}{abs(pct):.2f}%</span>'


# ───────────── 版頭 ─────────────

BACK = ('<a class="sp-back" href="/web/stocks" data-no-haptic '
        'onclick="try{if(history.length>1&&((history.state&&history.state.stockbotApp)||document.referrer.indexOf(location.origin+\'/\')===0))'
        '{history.back();return false}}catch(e){}" aria-label="返回上一頁">‹ 返回</a>')

COLORS = ("mom", "rev", "val", "chip")


def score_parts(factors):
    """五因子併成四段（法人連續性算進籌碼），和黑馬內頁一致；ETF 的因子名稱不同，照原樣列。"""
    names = {"產業動能": "動能", "營收成長": "營收", "估值": "估值", "法人連續性": "籌碼", "籌碼／技術": "籌碼"}
    rows = [(str(f.get("name") or ""), f.get("value")) for f in factors or [] if f.get("value") is not None]
    if not any(name in names for name, _v in rows):
        return [(name, float(v)) for name, v in rows]
    merged = {"動能": 0.0, "營收": 0.0, "估值": 0.0, "籌碼": 0.0}
    for name, v in rows:
        if name in names:
            merged[names[name]] += float(v)
    return list(merged.items())


def score_line(total, factors):
    if total is None:
        return ""
    parts = score_parts(factors)
    color = lambda i: COLORS[i % len(COLORS)]
    seg = "".join(f'<i class="wbk-c-{color(i)}" style="width:{max(0, v):.1f}%"></i>' for i, (_n, v) in enumerate(parts))
    words = "".join(f'<span><s class="wbk-c-{color(i)}"></s>{escape(n)} {v:.0f}</span>' for i, (n, v) in enumerate(parts))
    return (f'<div class="sp-score"><span class="wbk-ring" style="--p:{max(0, min(100, total)):.0f}"><i>{total:.0f}</i><small>分</small></span>'
            f'<div><div class="wbk-seg">{seg}</div><p>{words}</p></div></div>')


def class_rows(code, segments, themes):
    """版頭下的「細分」「題材」，點標籤看同一組的股票。兩個以內直接列；多的收成一行，點開才全部列出來。"""
    def chip(item):
        key, name = item
        return f'<a data-app-nav="1" href="/web/industry-map?group={escape(key)}&amp;focus={escape(code)}">{escape(name)}</a>'
    count = len(segments) + len(themes)
    if not count:
        return ""
    rows = "".join(f'<div class="sp-class"><small>{label}</small><div>{"".join(map(chip, items))}</div></div>'
                   for label, items in (("細分", segments), ("題材", themes)) if items)
    if count <= 2:
        return rows
    # 「CPO－封裝與光引擎」這種是某個題材底下的一環，單看不好懂；有一般的細分就先寫它
    first = next((name for _key, name in segments if "－" not in name), segments[0][1] if segments else None)
    brief = "・".join(([first] if first else []) + [name for _key, name in themes[:1 if first else 2]])
    return (f'<details class="sp-tags"><summary><span>{escape(brief)}</span><em>全部 {count} 個</em></summary>'
            f'<div>{rows}</div></details>')


def head(name, code, industry, price, pct, date_txt, mine=None, score="", classes=""):
    """mine=(股數, 損益%) 或 None。classes：class_rows() 的結果。"""
    own = ""
    if mine:
        own = f'<p class="sp-mine">持有 {mine[0]:,.0f} 股<span>損益 <b class="{_tone(mine[1])}">{mine[1]:+.1f}%</b></span></p>'
    # data-live-*：開著頁面時由 live_quotes.JS 換成今天的價格
    sub = " · ".join(x for x in (escape(industry), f"<span data-live-cap>{escape(date_txt)}</span>" if date_txt else "") if x)
    return (f'<section class="wbk-card wbk-main"><div class="wbk-head" data-live="{escape(code)}"><div><h3>{escape(name)}<small>{escape(code)}</small></h3><p>{sub}</p></div>'
            f'<div class="wbk-price" data-live-box data-lim="{price_limits.state(price, pct, code)}"><b data-live-price>{price_text(price)}</b><span data-live-pct="mark">{change_html(pct)}</span></div></div>'
            f'{classes}{own}<div class="wbk-verdict" data-sp-verdict></div><p class="sp-risk" data-sp-risk hidden></p>{score}</section>')


def watch_button(code, watched, csrf, name=""):
    if watched is None or not csrf:
        return ""
    return (f'<button type="button" class="sp-watch" data-sp-watch="{escape(code)}" data-name="{escape(name or code, quote=True)}" data-csrf="{escape(csrf, quote=True)}" aria-pressed="{str(bool(watched)).lower()}">'
            f'{"✓ 已在自選" if watched else "＋ 加入自選"}</button>')


def risk_text(kline, chips):
    """最上面那句結論多半在講公司好不好，這裡補上股價和籌碼要小心的地方，最多兩件。"""
    out = []
    if kline:
        gap = kline["gap20"]
        if gap is not None and abs(gap) > 20:
            out.append(f"比月線高 {gap:.0f}%，短線漲太急" if gap > 0 else f"比月線低 {-gap:.0f}%，短線跌太急")
        if kline["trend"][0] == "偏弱":
            out.append("股價在月線和季線下方")
    if chips and chips["total"] < 0 and wb_flow.side_word(chips)[0] != "拉鋸":
        out.append(f'法人 {chips["count"]} 天賣了 {abs(chips["total"]):,.0f} 張')
    if kline:
        swing = next((r for r in kline["readings"] if r["chart"] == "ATR" and r["tone"] == "warn"), None)
        if swing:
            out.append(f'平均一天震盪 {swing["value"]}')
    return "；".join(out[:2])


def placeholder(code):
    """還在算的時候先擺出同樣高度的列，內容到了就不會把下面推開。"""
    rows = "<i></i>" * (4 if str(code).startswith("00") else 7)
    return (f'<div data-lazy-src="/web/api/stock-page?code={escape(code)}">'
            f'<section class="wbk-card sp-wait sp-bones" role="status" aria-label="整理這檔的重點中">{rows}</section></div>')


# ───────────── 小圖 ─────────────

W, H = 84, 34


def _mini(body):
    return f'<svg class="sp-mini" viewBox="0 0 {W} {H}" aria-hidden="true">{body}</svg>'


def _bars(values, tone=None, pale=0):
    high, low = max([0, *values]), min([0, *values])
    span, step = (high - low) or 1, W / len(values)
    zero = high / span * H
    return _mini("".join(
        f'<rect x="{i * step + step * .16:.1f}" y="{min(zero, (high - v) / span * H):.1f}" width="{step * .68:.1f}" height="{max(1, abs(v) / span * H):.1f}" rx="1" '
        f'class="{tone or ("wbf-up" if v > 0 else "wbf-down")}{" wbf-pale" if i < pale else ""}"/>' for i, v in enumerate(values)))


def _pairs(months):
    top, step = max(max(m["now"], m["last"] or 0) for m in months) or 1, W / len(months)
    wide = step * .37
    bar = lambda x, v, cls: f'<rect x="{x:.1f}" y="{H - v / top * 33:.1f}" width="{wide:.1f}" height="{v / top * 33:.1f}" rx="1" class="{cls}"/>'
    return _mini("".join((bar(i * step + step * .1, m["last"], "wbv-b-last") if m["last"] else "") + bar(i * step + step * .52, m["now"], "wbv-b-now")
                         for i, m in enumerate(months)))


def _line(values):
    high, low, tone = max(values), min(values), "up" if values[-1] >= values[0] else "down"
    pts = [(1 + i * (W - 5) / (len(values) - 1), 3 + (high - v) / ((high - low) or 1) * (H - 6)) for i, v in enumerate(values)]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    x, y = pts[-1]
    return _mini(f'<polygon points="1,{H} {path} {x:.1f},{H}" class="wbf-{tone}" opacity=".1"/><polyline points="{path}" class="sp-line wbk-s-{tone}"/>'
                 f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" class="wbf-{tone}"/>')


# ───────────── 每一列 ─────────────

def _split(cards):
    return re.split(r"(?=<section )", cards)[1:]


def _inside(cards):
    """卡片放進展開區：拿掉外框，第一張的標題和問題重複，也拿掉。"""
    out = []
    for i, card in enumerate(cards):
        card = re.sub(r'^<section class="wbk-card', '<div class="sp-in', card).replace("</section>", "</div>")
        out.append(card if i else re.sub(r'<h4 class="wbk-h">.*?</h4>', "", card, count=1))
    return "".join(out)


TITLES = {"caution": "避雷", "etf": "這檔 ETF", "trend": "股價/技術面", "chips": "法人/籌碼", "cost": "大家的成本", "revenue": "營收", "profit": "獲利", "value": "估值", "news": "新聞"}


def _named(row):
    """工作台內頁用問句當標題，個股概況用短名稱。"""
    key = re.search(r'data-q="(\w+)"', row)[1]
    return re.sub(r"(<summary><span class=\"sp-t\"><b>).*?</b>", lambda m: m[1] + TITLES[key] + "</b>", row, count=1)


def _row(key, title, line, picture, word, tone, body):
    return (f'<details class="sp-q" data-q="{key}"><summary><span class="sp-t"><b>{title}</b><small>{escape(line)}</small></span>'
            f'{picture or "<i></i>"}<em class="wbv-{tone}">{escape(word)}</em></summary><div class="sp-body wbv-card">{body}</div></details>')


def _value_row(value, card):
    v, band, peer = value["value"], value["value"]["band"], value["value"]["peer"]
    word, tone = wb_value._state(v)
    picture = ""
    if band:
        at = (band["now"] - band["low"]) / ((band["high"] - band["low"]) or 1) * 100
        line = f'{"一年" if band["days"] >= 230 else wb_value._span(band["days"])}有 {band["cheaper"]}% 日子更便宜'
        picture = f'<span class="sp-band"><u style="left:{at:.0f}%"></u></span>'
    elif v["pe"]:
        line = f'本益比 {v["pe"]:.1f}' + (f'，同業 {peer["pe"]:.1f}' if peer["pe"] else " 倍")
    elif v["pb"]:
        line = f'還沒有獲利，淨值比 {v["pb"]:.2f}'
    else:
        line = "估值資料不足"
    return _row("value", "現在貴不貴？", line, picture, word, tone, _inside([card]))


def _revenue_row(revenue, card):
    word, tone = wb_value.TREND.get(revenue["state"], wb_value.NONE)
    line = f'{revenue["months"][-1]["label"]}比去年同月 {revenue["yoy"]:+.0f}%' if revenue["yoy"] is not None else "還沒有去年同月可以比"
    return _row("revenue", "營收有沒有成長？", line, _pairs(revenue["months"][-6:]), word, tone, _inside([card]))


def _profit_row(profit, card):
    word, tone = wb_value.TREND.get(profit["state"], wb_value.NONE)
    eps = profit["eps4"]
    line = "財報還不滿四季" if eps is None else f'一年每股{"賺" if eps >= 0 else "賠"} {abs(eps):.2f} 元'
    values = [r["eps"] for r in profit["rows"]]
    return _row("profit", "有沒有賺錢？", line, _bars(values, None if min(values) < 0 else "wbv-b-now", len(values) - 4), word, tone, _inside([card]))


DAY_SPANS = (1, 3, 5, 10)
INST_DAYS_CSS = """
.idv{margin:0 0 14px}
.idv>input{position:absolute!important;width:1px!important;height:1px!important;min-width:0!important;margin:0!important;padding:0!important;border:0!important;opacity:0;pointer-events:none;-webkit-appearance:none;appearance:none}
.idv-tabs{display:grid;grid-template-columns:repeat(4,1fr);gap:3px;padding:3px;margin:0 0 10px;border-radius:11px;background:var(--st-soft,#eef2f5)}
.idv-tabs label{display:flex;align-items:center;justify-content:center;min-height:36px;border-radius:9px;font-size:13px;font-weight:700;color:var(--st-ink-soft,#5b6976);cursor:pointer}
.idv-p{display:none}
.idv-p>p{margin:0 0 6px;font-size:12px;color:var(--st-ink-faint,#7b8795)}
.idv-n{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;text-align:center}
.idv-n span{font-size:12px;color:var(--st-ink-faint,#7b8795)}
.idv-n b{display:block;margin-top:2px;font-size:15px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--st-ink,#1d2939)}
.idv-more{margin:8px 0 0!important}
.p4-inst{margin:14px 0 0;padding:12px 0 0;border-top:1px solid var(--st-line,#e6ebef)}
.p4-inst>h4{margin:0 0 9px!important;font-size:14px}
.idv-more>summary{display:flex!important;align-items:center;justify-content:space-between;min-height:40px!important;padding:6px 0!important;font-size:13px;font-weight:700;color:var(--st-ink-soft,#5b6976);cursor:pointer}
.idv-d{border-top:1px solid var(--st-line,#e6ebef)}
.idv-d div{display:grid;grid-template-columns:44px repeat(4,minmax(0,1fr));gap:4px;padding:7px 0;border-bottom:1px solid var(--st-line,#e6ebef);font-size:12.5px;text-align:right;font-variant-numeric:tabular-nums;color:var(--st-ink,#1d2939)}
.idv-d div>:first-child{text-align:left}
.idv-d .idv-h{font-size:11.5px;color:var(--st-ink-faint,#7b8795)}
.idv .idv-up{color:var(--st-up,#d93025)!important;-webkit-text-fill-color:currentColor!important}
.idv .idv-down{color:var(--st-down,#17845b)!important;-webkit-text-fill-color:currentColor!important}
""" + "".join(f'.idv>input:nth-of-type({i}):checked~.idv-p:nth-of-type({i + 1}){{display:block}}'
              f'.idv>input:nth-of-type({i}):checked~.idv-tabs label:nth-of-type({i}){{background:var(--st-surface,#fff);color:var(--st-ink,#1d2939);box-shadow:0 1px 3px rgba(20,40,60,.14)}}'
              f'.idv>input:nth-of-type({i}):focus-visible~.idv-tabs label:nth-of-type({i}){{outline:2px solid var(--st-accent,#1c5a86)}}'
              for i in range(1, len(DAY_SPANS) + 1))


def _md(day):
    return f"{int(day[5:7])}/{int(day[8:10])}"


def _lots_cell(value, tag="b"):
    tone = "up" if value > 0 else "down" if value < 0 else ""
    return f'<{tag}{f""" class="idv-{tone}" """.rstrip() if tone else ""}>{f"{value:+,.0f}" if value else "0"}</{tag}>'


def inst_days(code, rows):
    """三大法人各買賣幾張：當日、3、5、10 日切換，下面一天一列。rows 由舊到新：[(日期, 外資, 投信, 自營商, 合計)]。"""
    rows = [(str(r[0])[:10], *(float(x or 0) for x in r[1:5])) for r in rows or []][-DAY_SPANS[-1]:]
    if not rows:
        return '<p class="wbv-line">還沒有這檔的法人買賣資料</p>'
    name = "idv-" + escape(code, quote=True)
    spans = DAY_SPANS
    inputs = "".join(f'<input type="radio" name="{name}" id="{name}-{n}"{" checked" if n == spans[0] else ""}>' for n in spans)
    labels = "".join(f'<label for="{name}-{n}">{"當日" if n == 1 else f"{n} 日"}</label>' for n in spans)
    panels = ""
    for n in spans:
        part = rows[-n:]
        when = _md(part[-1][0]) + " 當天" if len(part) == 1 else f"{_md(part[0][0])} 到 {_md(part[-1][0])}，{len(part)} 天合計"
        cells = "".join(f'<span>{title}{_lots_cell(sum(r[k] for r in part))}</span>' for k, title in enumerate(("外資", "投信", "自營商", "合計"), 1))
        panels += f'<div class="idv-p"><p>{when}，＋買 －賣（張）</p><div class="idv-n">{cells}</div></div>'
    days = "".join(f'<div><span>{_md(r[0])}</span>{"".join(_lots_cell(v, "span") for v in r[1:5])}</div>' for r in reversed(rows))
    return (f'<style>{INST_DAYS_CSS}</style><div class="idv">{inputs}<div class="idv-tabs">{labels}</div>{panels}'
            f'<details class="idv-more"><summary>看每天各買賣幾張</summary><div class="idv-d"><div class="idv-h"><span>每天</span><span>外資</span><span>投信</span><span>自營</span><span>合計</span></div>{days}</div></details></div>')


def _chips_row(chips, cards, code=""):
    """有 code 是個股頁：先看當日張數；沒有的是選股工作台內頁，維持十日合計。"""
    word, tone = wb_flow.side_word(chips)
    keep = [c for i, c in enumerate(cards) if (not i and not code) or "散戶和大戶呢？" in c]
    if code:
        day, last = chips["daily"][-1][0], chips["daily"][-1][4]
        # 右邊寫最近一天，左邊寫這幾天合計；兩個方向常常相反，都要標明是哪一段
        line = f'{chips["count"]} 天買賣{word}' if word == "拉鋸" else f'{chips["count"]} 天共{word} {abs(chips["total"]):,.0f} 張'
        mark, tone = (f'{_md(day)} {"買" if last > 0 else "賣"}', "up" if last > 0 else "down") if last else ("沒買賣", "soft")
        body = f'<div class="sp-in">{inst_days(code, chips["daily"])}</div>'
    else:
        line = f'{chips["count"]} 天{"買" if chips["total"] > 0 else "賣"} {abs(chips["total"]):,.0f} 張'
        mark, body = word if word == "拉鋸" else "法人" + word, ""
    return _row("chips", "誰在買、誰在賣？", line, _bars(chips["bars"], pale=len(chips["bars"]) - chips["count"]), mark, tone, body + _inside(keep))


def _levels(kline):
    """支撐、壓力各在哪，離現在多遠；行情是上次存的那份時沒有這兩個數字。"""
    close, low, high = kline["close"], kline["levels"]["support"], kline["levels"]["resistance"]
    if not low and not high:
        return ""
    price, road = wb_flow._price, ""
    if low and high and low < close < high:
        at = (close - low) / (high - low) * 100
        road = (f'<div class="wbf-road"><u style="left:{at:.1f}%"></u></div><div class="wbv-ends"><span>支撐<b>{price(low)}</b></span>'
                f'<span style="left:{min(74, max(26, at)):.1f}%">現在<b>{price(close)}</b></span><span>壓力<b>{price(high)}</b></span></div>')
    down = f"再跌 {(1 - low / close) * 100:.1f}% 會碰到，跌破容易再往下" if low else "近期的支撐都跌破了，還看不到下一個"
    up = f"再漲 {(high / close - 1) * 100:.1f}% 會碰到，站上去代表買盤夠強" if high else "已經在近 60 天最高，上面沒有明顯壓力，要留意漲多拉回"
    return (f'<div class="sp-in"><h4 class="wbk-h">支撐和壓力在哪？</h4>{road}<ul class="wbf-next"><li><b>支撐{" " + price(low) if low else ""}</b><p>{down}</p></li>'
            f'<li><b>壓力{" " + price(high) if high else ""}</b><p>{up}</p></li></ul>'
            '<p class="wbk-foot">支撐是跌到附近常有人接的價位，壓力是漲到附近常有人賣的價位，用近期高低點和均線估的。</p></div>')


def _cost_line(kline):
    """「大家的成本」收著時寫支撐壓力，和技術面那組同一份數字。"""
    levels = (kline or {}).get("levels") or {}
    ends = [f"{name} {wb_flow._price(levels[key])}" for name, key in (("支撐", "support"), ("壓力", "resistance")) if levels.get(key)]
    return "・".join(ends) or "現在的股東買在哪，漲跌到哪裡要處理"


def _trend_row(kline):
    checks = kline["checks"]
    done = sum(c["ok"] for c in checks)
    word, tone = kline["trend"]
    rows = "".join(f'<li class="{"ok" if c["ok"] else ""}"><i>{wb_flow.TICK if c["ok"] else ""}</i><div><b>{escape(c["title"])}</b><p>{escape(c["text"])}</p></div><em>{escape(c["when"])}</em></li>'
                   for c in checks)
    body = ('<div class="sp-in"><div class="wbk-verdict" data-wbk="verdict"></div><div data-wbk="chart"><div class="wbk-loading" role="status"><b>K 線正在載入中…</b></div></div></div>'
            f'{_levels(kline)}'
            f'<div class="sp-in"><h4 class="wbk-h">趨勢走穩了嗎？<small>{len(checks)} 項達成 {done} 項</small></h4><ul class="wbk-checks">{rows}</ul></div>')
    return _row("trend", "股價/技術面", kline["verdict"].split("，")[-1], _line([v for v in kline["c"][-60:] if v is not None]), word, tone, body)


# ───────────── 選股工作台內頁 ─────────────
# 同一種收合列；黑馬看價值，轉折看確認了沒，籌碼看誰在買。走勢、量價等列由網頁那邊接在後面。

def value_rows(value):
    """估值、營收、獲利三列；沒有資料的那一列照樣列出來，說清楚是資料還沒到。"""
    cards = iter(_split(wb_value.render(value)[1]))
    rows = _value_row(value, next(cards))
    for key, title, build in (("revenue", "營收有沒有成長？", _revenue_row), ("profit", "有沒有賺錢？", _profit_row)):
        rows += (build(value[key], next(cards)) if value[key]
                 else _row(key, title, "資料還沒到", "", "—", "soft", '<p class="wbv-line">公開資訊觀測站還沒有這檔的資料，或這次沒讀到。</p>'))
    return rows


def turning_rows(d):
    cards = dict((re.search(r'<h4 class="wbk-h">(.*?)<', card)[1], card) for card in _split(wb_flow.render_turning(d)[1]))
    take = lambda title: _inside([cards[title]])
    out, done = "", sum(c["ok"] for c in d["checks"])
    if d["invalid"]:
        out += _row("invalid", "為什麼失效？", d["invalid"][0], "", "已失效", "warn", take("為什麼失效？"))
    word, tone = {"confirmed": ("已確認", "navy"), "invalid": ("已失效", "warn")}.get(d["state"], ("觀察中", "soft"))
    dots = '<span class="sp-dots">' + "".join(f'<i class="{"on" if c["ok"] else ""}"></i>' for c in d["checks"]) + "</span>"
    out += _row("confirm", "轉折確認了嗎？", f'{len(d["checks"])} 項達成 {done} 項', dots, word, tone, take("轉折確認了嗎？"))
    lead = max(d["people"], key=lambda p: abs(p["now"]))
    values = [bar[1] for bar in d["bars"]]
    out += _row("who", "誰在轉？", f'{lead["name"]}{"買" if lead["now"] > 0 else "賣"} {wb_flow._lots(lead["now"])}' if lead["now"] else "三大法人都沒動作",
                _bars(values, pale=len(values) - 1) if values else "", "轉買" if d["up"] else "轉賣", "up" if d["up"] else "down", take("誰在轉？"))
    if "接下來看哪裡？" in cards:
        close, low, high = d["close"], d["support"], d["resistance"]
        ends = [f"{name} {wb_flow._price(price)}" for name, price in (("支撐", low), ("壓力", high)) if price]
        picture = ""
        if low and high and low < close < high:
            picture = f'<span class="sp-band sp-road"><u style="left:{(close - low) / (high - low) * 100:.0f}%"></u></span>'
        out += _row("next", "接下來看哪裡？", "、".join(ends), picture, "看價位", "soft", take("接下來看哪裡？"))
    return out


def chips_rows(d):
    cards = _split(wb_flow.render_chips(d)[1])
    find = lambda text: next((card for card in cards if text in card.split("</h4>")[0]), None)
    act = "買" if d["total"] > 0 else "賣"
    out = _chips_row(d, cards[:1])
    much, cost, crowd = find("得多不多？"), find("大概"), find("散戶和大戶呢？")
    if much:
        word, tone = wb_flow._power(d["share"])
        line = f'占成交量 {abs(d["share"]):.1f}%' if d["share"] is not None else f'占公司股數 {abs(d["issued"]):.2f}%' if d["issued"] is not None else "合計張數乘上股價"
        out += _row("much", f"{act}得多不多？", line, "", word, tone, _inside([much]))
    if cost:
        c = d["cost"]
        gap = (d["price"] / c["price"] - 1) * 100
        line = f'{c["name"]}平均約 {wb_flow._price(round(c["price"], 1))} 元'
        word = "差不多" if abs(gap) < 1 else f'{"高" if gap > 0 else "低"} {abs(gap):.0f}%'
        out += _row("price", f'法人{"買" if c["buy"] else "賣"}在多少？', line, "", word, "navy" if abs(gap) <= 10 else "warn", _inside([cost]))
    if crowd:
        r = d["retail"]
        out += _row("crowd", "散戶和大戶呢？", r["text"] if r else "看持股比例的變化", "", r["word"] if r else "看比例", r["tone"] if r else "soft", _inside([crowd]))
    return out


def _news_row(code):
    """新聞比較慢，展開區裡另外載入。"""
    body = f'<div data-lazy-src="/web/api/stock-news?code={escape(code)}"></div>'
    return _row("news", TITLES["news"], "近三天的相關新聞", "", "看新聞", "soft", f'<div class="sp-in">{body}</div>')


def etf_factors(row):
    """ETF 評分的分項換成好懂的短名稱；和 score_line 的四個顏色對應。"""
    parts = row.get("score_breakdown") or {}
    groups = (("贏大盤", ("同期超額報酬",)), ("漲幅", ("絕對價格報酬",)), ("配息", ("配息殖利率",)), ("抗跌", ("回撤控制", "波動控制")))
    out = [{"name": name, "value": sum(float(parts.get(key) or 0) for key in keys)}
           for name, keys in groups if any(parts.get(key) is not None for key in keys)]
    return out


def _etf_row(periods):
    """periods={"short": 近 2 個月, "long": 近 1 年}；數字都來自每天算好的 ETF 名次。"""
    known = [(label, periods[key]) for label, key in (("近 2 個月", "short"), ("近 1 年", "long"))
             if (periods.get(key) or {}).get("return_pct") is not None]
    if not known:
        return ""
    label, last = known[-1]
    gap = last.get("excess_pct")
    word, tone = ("看內容", "soft") if gap is None else ("贏大盤", "up") if gap > 0 else ("輸大盤", "down") if gap < 0 else ("同大盤", "soft")
    line = f'{label}{"漲" if last["return_pct"] >= 0 else "跌"} {abs(last["return_pct"]):.1f}%' + (f'，大盤 {last["market_return_pct"]:+.1f}%' if last.get("market_return_pct") is not None else "")

    def fact(title, text, cls=""):
        return f'<div><span>{title}</span><b class="{cls}">{text}</b></div>'

    body = ""
    for title, row in known:
        cells = fact("這檔", f'{row["return_pct"]:+.1f}%', _tone(row["return_pct"]))
        if row.get("market_return_pct") is not None:
            cells += fact("大盤", f'{row["market_return_pct"]:+.1f}%', _tone(row["market_return_pct"]))
        if row.get("max_drawdown_pct") is not None:
            cells += fact("高點回落最多", f'{abs(row["max_drawdown_pct"]):.1f}%')
        body += f'<h5>{title}漲跌</h5><div class="wbv-facts">{cells}</div>'
    cells = ""
    if last.get("distribution_annualized_yield_pct") is not None:
        cells += fact("一年配息約", f'{last["distribution_annualized_yield_pct"]:.1f}%')
    if last.get("asset_size_billion"):
        cells += fact("規模", f'{last["asset_size_billion"]:,.0f} 億')
    if last.get("holders"):
        cells += fact("持有人數", f'{last["holders"] / 10000:,.1f} 萬' if last["holders"] >= 10000 else f'{last["holders"]:,}')
    if last.get("rank"):
        cells += fact(f'{escape(str(last.get("category") or "同類"))}排名', f'第 {last["rank"]} 名')
    if cells:
        body += f'<h5>基本資料</h5><div class="wbv-facts">{cells}</div>'
    paid = [r for r in last.get("distribution_recent_records") or [] if isinstance(r, dict) and r.get("amount") and r.get("ex_date")]
    if paid:
        latest = max(paid, key=lambda r: str(r["ex_date"]))
        cells = fact("每股", f'{float(latest["amount"]):g} 元')
        for title, key in (("除息日", "ex_date"), ("發放日", "payment_date")):
            if latest.get(key):
                cells += fact(title, f"{int(str(latest[key])[5:7])}/{int(str(latest[key])[8:10])}")
        body += f'<h5>最近一次配息</h5><div class="wbv-facts">{cells}</div>'
    day = re.sub(r"\D", "", str(last.get("end_date") or ""))[:8]
    when = f"資料到 {int(day[4:6])}/{int(day[6:8])}，" if len(day) == 8 else ""
    body += f'<p class="wbv-line">{when}漲跌只算價格，沒有把配息加回去。上面的評分另有 10 分是看資料齊不齊。</p>'
    return _row("etf", TITLES["etf"], line, "", word, tone, body)


def render_answers(code, value, chips, kline, inst_until="", etf=None, warned=None):
    """每一項都可以是 None（資料讀不到或這檔沒有，例如 ETF 沒有營收），那一題就不列。"""
    rows = {}
    if found := caution.detail(warned):
        text, picture, word, body = found
        rows["caution"] = _row("caution", "", text, picture, word, "warn", body)
    if etf and (row := _etf_row(etf)):
        rows["etf"] = row
    if value:
        cards = iter(_split(wb_value.render(value)[1]))
        first = re.sub(r'<details class="wbv-row"><summary><b>本益成長比</b>.*?</details>', "", next(cards), flags=re.S)
        if value["value"]["pe"] or value["value"]["pb"]:
            rows["value"] = _value_row(value, first)
        if value["revenue"]:
            rows["revenue"] = _revenue_row(value["revenue"], next(cards))
        if value["profit"]:
            rows["profit"] = _profit_row(value["profit"], next(cards))
    if chips:
        rows["chips"] = _chips_row(chips, _split(wb_flow.render_chips(chips)[1]), code)
    rows["cost"] = _row("cost", "", _cost_line(kline), "", "看分布", "soft", '<div data-sp-cost class="sp-hold">計算中…</div>')
    if kline:
        rows["trend"] = _trend_row(kline)
    rows["news"] = _news_row(code)
    verdict = value["verdict"] if value else chips["verdict"] if chips else kline["verdict"] if kline else ""
    risk = risk_text(kline, chips if value else None)
    return (f'<section class="wbk-card sp-qa" data-verdict="{escape(verdict, quote=True)}" data-risk="{escape(risk, quote=True)}"{" data-behind" if chips and inst_until else ""}>'
            f'{"".join(_named(rows[key]) for key in TITLES if key in rows)}</section>')


def render_news(items):
    """items: [(標題, 來源, 連結)]。"""
    if not items:
        return '<p class="wbv-line">近三天沒有相關新聞</p>'
    rows = "".join(
        f'<li><a href="{escape(link, quote=True)}" target="_blank" rel="noopener"><b>{escape(title)}</b><p>{escape(source)}</p></a></li>' if LINK.match(link or "")
        else f"<li><b>{escape(title)}</b><p>{escape(source)}</p></li>" for title, source, link in items)
    return f'<ul class="wbf-next sp-news">{rows}</ul>'


# 內容是晚一點才載入的：載好後補上結論、打開網址指定的那一題，點開走勢才抓 K 線，技術指標接在圖下面。
SCRIPT = """<script>(function(){
  var root=document.getElementById('sp-detail');if(!root||root.dataset.ready)return;root.dataset.ready='1';
  var code=root.dataset.code,version=Number(root.dataset.kline),url='/web/api/workbench/kline?code='+encodeURIComponent(code)+'&mode=stock';
  function mount(box){
    if(!box||box.dataset.ready)return;box.dataset.ready='1';
    var chart=box.querySelector('[data-wbk="chart"]');
    function start(){var lib=window.StockBotWorkbenchKline;if(!root.isConnected)return;
      if(lib)lib.mount(box,{mode:'stock',url:url});else{chart.innerHTML='<p class="wbk-foot">K 線暫時載入不了，收起來再點一次試試</p>';delete box.dataset.ready}}
    var lib=window.StockBotWorkbenchKline;
    if(lib&&lib.version===version){start();return}
    if(!chart.querySelector('.wbk-loading'))chart.innerHTML='<div class="wbk-loading" role="status"><b>K 線正在載入中…</b></div>';
    var tag=document.createElement('script');tag.src='/static/workbench-kline.js?v='+version;
    tag.onload=tag.onerror=function(){tag.remove();start()};document.head.appendChild(tag);
  }
  root.addEventListener('toggle',function(e){if(e.target.matches('.sp-q[data-q="trend"]')&&e.target.open)mount(e.target)},true);
  /* 大家的成本要抓十年日線，點開才算 */
  root.addEventListener('toggle',function(e){
    var box=e.target.open&&e.target.matches('.sp-q[data-q="cost"]')&&e.target.querySelector('[data-sp-cost]');
    if(!box||box.dataset.ready)return;box.dataset.ready='1';box.className='sp-hold';box.textContent='計算中…';
    fetch('/web/api/chip-bins?code='+encodeURIComponent(code),{credentials:'same-origin'}).then(function(r){if(!r.ok)throw 0;return r.text()})
      .then(function(html){box.className='';box.innerHTML=html}).catch(function(){box.className='';delete box.dataset.ready;box.textContent='暫時讀不到，收起來再點一次。'});
  },true);
  /* 換頁時外框只認得「個股概況」，補上是哪一檔 */
  function title(){var h=document.querySelector('.app-header h1');if(h&&root.isConnected&&root.dataset.title)h.textContent=root.dataset.title}
  title();document.addEventListener('stockbot:pagecontentready',title,{once:true});
  var tabs={cost:'cost',fund:'revenue',industry:'value',chips:'chips',tdcc:'chips',tech:'trend',events:'news'};
  /* 法人還是前一天的：晚一點只換那一列，已經點開的維持點開 */
  function late(key){
    var old=root.querySelector('[data-q="'+key+'"]');if(!old||!root.isConnected)return;
    fetch('/web/api/stock-page?code='+encodeURIComponent(code),{credentials:'same-origin'}).then(function(r){return r.ok?r.text():''}).then(function(html){
      var box=document.createElement('div');box.innerHTML=html;var row=box.querySelector('[data-q="'+key+'"]');if(!row||(key==='chips'&&box.querySelector('[data-behind]')))return;
      row.open=old.open;old.replaceWith(row);
    }).catch(function(){});
  }
  root.addEventListener('click',function(e){
    var button=e.target.closest('[data-sp-watch]');if(!button||button.disabled)return;
    var save=button.getAttribute('aria-pressed')!=='true',spot=button.getBoundingClientRect();button.disabled=true;
    fetch('/web/api/stock-watch',{method:'POST',credentials:'same-origin',body:new URLSearchParams({code:button.dataset.spWatch,save:save?'1':'0',csrf_token:button.dataset.csrf})})
      .then(function(r){if(!r.ok)throw 0;button.setAttribute('aria-pressed',String(save));button.textContent=save?'✓ 已在自選':'＋ 加入自選';
        document.dispatchEvent(new CustomEvent('stockbot:noticeschanged'));
        if(save)import('/static/notice-fly.js?v=2').then(function(m){m.fly(spot,button.dataset.name||code,'自選股消息')}).catch(function(){})})
      .catch(function(){button.textContent='沒有存成功，再點一次'}).then(function(){button.disabled=false});
  });
  /* 展開的那一題標題固定在上方；捲過去後出現「收起」 */
  var eyes=new WeakMap(),page=document.documentElement;page.removeAttribute('data-sp-stuck');
  function stuck(head,on){head.classList.toggle('is-stuck',on);page.toggleAttribute('data-sp-stuck',!!root.querySelector('.sp-q>.is-stuck'))}
  root.addEventListener('toggle',function(e){
    var q=e.target;if(!q.matches('.sp-q'))return;var head=q.firstElementChild,eye=eyes.get(q);
    if(eye){eye.disconnect();eyes.delete(q)}stuck(head,false);
    if(!q.open||!window.IntersectionObserver)return;
    var top=parseFloat(getComputedStyle(head).top)||0;
    eye=new IntersectionObserver(function(rows){var r=rows[rows.length-1];if(root.isConnected)stuck(head,q.open&&r.intersectionRatio<1&&r.boundingClientRect.top<=top+1)},{rootMargin:-(top+1)+'px 0px 0px 0px',threshold:[0,1]});
    eye.observe(head);eyes.set(q,eye);
  },true);
  /* 捲到一半收起來：畫面停在這一題，不要掉到下面幾題 */
  root.addEventListener('click',function(e){
    var head=e.target.closest('.sp-q>summary.is-stuck');if(!head)return;e.preventDefault();
    var q=head.parentNode;q.open=false;stuck(head,false);
    q.scrollIntoView({block:'start',behavior:'instant'});
  });
  var pick=root.querySelector('[data-sp-pick]');
  function shutPick(){if(window.StockBotMotion)window.StockBotMotion.close(pick);else pick.close()}
  root.querySelector('[data-sp-switch]').addEventListener('click',function(){
    if(window.StockBotMotion)window.StockBotMotion.attach(pick,pick.querySelector('[data-sp-grip]'));
    pick.showModal();
    var mine=pick.querySelector('[data-sp-mine]');if(mine.dataset.ready)return;mine.dataset.ready='1';
    mine.innerHTML='<p class="sp-pick-n">讀取持股和自選中…</p>';
    fetch('/web/api/stock-switch?code='+encodeURIComponent(code),{credentials:'same-origin'}).then(function(r){if(!r.ok)throw 0;return r.text()})
      .then(function(html){mine.innerHTML=html}).catch(function(){delete mine.dataset.ready;mine.innerHTML='<p class="sp-pick-n">持股和自選暫時讀不到，可以直接搜尋。</p>'});
  });
  pick.addEventListener('click',function(e){if(e.target===pick||e.target.closest('[data-sp-shut]'))shutPick()});
  function filled(){
    var qa=root.querySelector('.sp-qa');if(!qa)return false;
    root.querySelector('[data-sp-verdict]').textContent=qa.dataset.verdict;
    var risk=root.querySelector('[data-sp-risk]');
    if(risk&&qa.dataset.risk){risk.innerHTML='<b>要留意</b>';risk.appendChild(document.createTextNode(qa.dataset.risk));risk.hidden=false}
    root.classList.remove('sp-loading');
    if('behind' in qa.dataset)setTimeout(function(){late('chips')},25000);
    var q=root.querySelector('[data-q="'+tabs[new URLSearchParams(location.search).get('tab')]+'"]');
    if(q){q.open=true;requestAnimationFrame(function(){q.scrollIntoView({block:'start'})})}
    return true;
  }
  if(!filled()){var watch=new MutationObserver(function(){if(!root.isConnected||filled())watch.disconnect();else if(!root.querySelector('.sp-bones'))root.classList.remove('sp-loading')});watch.observe(root,{childList:true,subtree:true})}
})();</script>"""


def external_links(code):
    """最下面一排外部網站按鈕：直接開到這一檔。ETF（00 開頭）財報狗沒有，就不放。"""
    code = escape(str(code), quote=True)
    items = [("Goodinfo", "看財報、股利", f"https://goodinfo.tw/tw/StockDetail.asp?STOCK_ID={code}"),
             ("鉅亨網", "看新聞、行情", f"https://www.cnyes.com/twstock/{code}")]
    if not str(code).startswith("00"):
        items.insert(1, ("財報狗", "看財報體質", f"https://statementdog.com/analysis/{code}"))
    links = "".join(f'<a href="{url}" target="_blank" rel="noopener noreferrer"><b>{name}</b><small>{what}</small></a>'
                    for name, what, url in items)
    return f'<section class="sp-ext" aria-label="外部網站"><p>想看更深，到這些網站直接看這一檔（會另開新分頁）</p><div>{links}</div></section>'


SWITCH_BUTTON = '<button type="button" class="sp-vs-open" data-sp-switch aria-haspopup="dialog">換一檔</button>'


def switch_dialog():
    """「換一檔」面板：搜尋框和清單頁同一套 (touch-feel.js 會接上建議和最近看過)，持股與自選打開才讀。"""
    return (f'<dialog class="sp-pick" data-sp-pick aria-label="換一檔股票"><div class="sp-pick-h" data-sp-grip><i></i><b>換一檔看</b>'
            '<button type="button" data-sp-shut aria-label="關閉">✕</button></div><div class="sp-pick-b">'
            '<form class="sk-search" method="get" action="/web/stocks" role="search" data-no-inplace data-own-submit>'
            '<input type="search" name="q" placeholder="輸入代號或名稱" autocomplete="off" enterkeyhint="search" aria-label="搜尋股票">'
            f'<button type="submit">查詢</button></form><div data-sp-mine></div>{LIST_SCRIPT}</div></dialog>')


def switch_list(groups):
    """groups: [(標題, [(代號, 名稱)])]。"""
    out = "".join(f'<h4>{escape(title)}</h4><div class="sp-pick-g">' + "".join(
        f'<a href="/web/stock-analysis?code={escape(code)}" data-app-nav="1"><b>{escape(name)}</b><small>{escape(code)}</small></a>'
        for code, name in rows) + "</div>" for title, rows in groups if rows)
    return out or '<p class="sp-pick-n">還沒有其他持股或自選股，用上面的搜尋找。</p>'


def page(code, kline_version, head_html, css, watch="", title=""):
    return (f'<style>{css}{PAGE_CSS}{SEARCH_CSS}</style><div id="sp-detail" class="sp-loading" data-code="{escape(code)}" data-title="{escape(title, quote=True)}" data-kline="{kline_version}"><div class="sp-top">{BACK}<div class="sp-acts">{SWITCH_BUTTON}{stock_compare.BUTTON}{watch}</div></div>{switch_dialog()}<div class="wbk">{head_html}{stock_compare.BOX}{placeholder(code)}{external_links(code)}'
            '<p class="sp-foot">評分和判讀只是篩選參考，不是買賣建議。資料來自證交所、櫃買中心、集保、公開資訊觀測站與 Yahoo，更新時間各不相同。</p></div></div>' + SCRIPT + stock_compare.SCRIPT
            + live_quotes.JS + '<script>sbLive(document.getElementById("sp-detail"))</script>')


# 收合列的樣式；工作台內頁也用，由 main.py 換成 #wb-detail
ROW_CSS = """
#sp-detail .sp-class{display:flex;gap:8px;align-items:flex-start;margin-top:8px}
#sp-detail .sp-class>small{flex:none;line-height:32px;opacity:.7;font-size:12px}
#sp-detail .sp-class>div{display:flex;flex-wrap:wrap;gap:6px;flex:1;min-width:0}
#sp-detail .sp-class a{display:inline-block;padding:0 11px;line-height:32px;border-radius:16px;background:var(--tint);color:inherit;text-decoration:none;font-size:12.5px}
#sp-detail .sp-score{display:flex;gap:12px;align-items:center;margin-top:14px;padding-top:14px;border-top:1px solid var(--tint)}
#sp-detail .sp-score>div{flex:1;min-width:0}
#sp-detail .sp-score .wbk-ring{position:relative;width:48px;height:48px}#sp-detail .sp-score .wbk-ring i{width:38px;height:38px;padding-bottom:9px;box-sizing:border-box;font-size:16px;line-height:1}#sp-detail .sp-score .wbk-ring small{position:absolute;left:0;right:0;bottom:8px;text-align:center;font-size:10px!important;line-height:1;color:var(--soft)!important}
#sp-detail .sp-score p{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 8px;margin:7px 0 0;font-size:12px!important;color:var(--soft)!important}
#sp-detail .sp-score s{display:inline-block;width:8px;height:8px;border-radius:3px;margin-right:4px}
#sp-detail .sp-qa{padding:2px 14px}
#sp-detail .sp-q{margin:0;padding:0;border:0;border-top:1px solid var(--tint);border-radius:0;background:none;box-shadow:none;scroll-margin-top:96px}
#sp-detail .sp-q:first-child{border-top:0}
#stockbot-app #stockbot-shell #app-page-content #sp-detail .sp-q>summary,#sp-detail .sp-q>summary{display:grid;grid-template-columns:minmax(0,1fr) 78px 66px 9px;gap:10px;align-items:center;min-height:68px;margin:0;padding:15px 0!important;list-style:none;cursor:pointer;touch-action:manipulation}
#sp-detail .sp-q>summary::-webkit-details-marker{display:none}
#sp-detail .sp-q>summary::after{content:"";position:static!important;width:7px;height:7px;margin:0;border:solid var(--faint);border-width:0 1.8px 1.8px 0;transform:translateY(-2px) rotate(45deg);transition:transform .2s}
#sp-detail .sp-q[open]:not([data-ui-closing])>summary::after{transform:translateY(2px) rotate(225deg)}
#sp-detail .sp-t b{display:block;font-size:15.5px!important;font-weight:700!important;line-height:1.35;white-space:nowrap;color:var(--ink)!important}
#sp-detail .sp-t small{display:block;margin-top:2px;overflow:hidden;text-overflow:ellipsis;font-size:12.5px!important;font-weight:400!important;white-space:nowrap;color:var(--soft)!important}
#sp-detail .sp-q>summary>em{font-style:normal;font-size:15.5px;font-weight:700;text-align:right;white-space:nowrap}
#sp-detail .sp-mini{display:block;width:100%;height:auto}#sp-detail .sp-line{fill:none;stroke-width:1.8;stroke-linejoin:round}
#sp-detail .sp-band{position:relative;display:block;height:9px;border-radius:5px;background:linear-gradient(90deg,#8FB8D6,#E3E3DA 50%,#E59A45)}
#sp-detail .sp-band u{position:absolute;top:-3px;width:15px;height:15px;margin-left:-7px;border-radius:50%;background:#fff;border:4px solid #13283B}
#sp-detail .sp-body{padding:0 0 16px}
#sp-detail .sp-in+.sp-in{margin-top:18px;padding-top:16px;border-top:1px solid var(--tint)}
#sp-detail .sp-t:has(+i:empty){grid-column:1/3}#sp-detail .sp-t+i:empty{display:none}
#sp-detail .sp-road{background:var(--tint)}
#sp-detail .sp-dots{display:flex;gap:4px;justify-content:center}#sp-detail .sp-dots i{flex:0 1 10px;aspect-ratio:1;border-radius:50%;box-shadow:inset 0 0 0 1.5px var(--faint)}#sp-detail .sp-dots .on{background:var(--navy);box-shadow:none}
@media(max-width:374px){#stockbot-app #stockbot-shell #app-page-content #sp-detail .sp-q>summary{grid-template-columns:minmax(0,1fr) 52px 62px 9px}}
@media(prefers-reduced-motion:reduce){#sp-detail *{animation:none!important;transition:none!important}}
"""

# 工作台內頁的展開區裡還用著舊分頁的明細，收緊間距、顏色跟著風格走
PANEL_CSS = """
#wb-detail [data-wbv="cards"]:empty+.sp-q{border-top:0}
#wb-detail .sp-qa .wb-analysis{--analysis-ink:var(--ink);--analysis-muted:var(--soft);--analysis-rule:var(--tint);--analysis-up:var(--up);--analysis-down:var(--down);margin:0;padding:0;border:0}
#wb-detail .sp-qa .wb-analysis-block{padding:6px 0 10px}#wb-detail .sp-qa .wb-analysis-block+.wb-analysis-block{padding-top:14px}
#wb-detail .sp-qa .wb-analysis-metrics>div+div,#wb-detail .sp-qa .wb-analysis-diverging>div+div{border-top-color:var(--tint)}
#wb-detail .sp-qa .wb-analysis-range{background:var(--tint)}
#wb-detail .sp-qa .wb-chip-dist,#wb-detail .sp-qa .wb-chip-dist-body,#wb-detail .sp-qa .wb-score-validation-body{margin:0;padding:0;border:0;background:none;box-shadow:none}
#wb-detail .sp-qa :is(.chips-chart-view,.chips-vchart-summary>span,.chip-summary,.wb-sv-note,.wb-sv-foot,.wb-sv-card,.wb-sv-card-head,.wb-sv-grid>div,.wb-sv-chart-empty){background:none!important;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important;border-color:var(--line)!important;box-shadow:none!important}
#wb-detail .sp-qa :is(.chip-summary,.wb-sv-note,.wb-sv-foot,.wb-sv-grid>div){background:var(--tint)!important}
#wb-detail .sp-qa :is(.wb-chip-dist-body,.chip-head,.chip-head b,.chip-pct,.wb-sv-chart-title,.wb-sv-card b,.chips-vchart-head b,.chips-vchart-summary b){color:var(--ink)!important;-webkit-text-fill-color:currentColor!important}
#wb-detail .sp-qa :is(.chip-head .sub,.chip-price,.chip-note,.chips-vchart-head small,.chips-vchart-summary>span,.wb-sv-note,.wb-sv-foot,.wb-sv-card small){color:var(--soft)!important;-webkit-text-fill-color:currentColor!important}
#wb-detail .sp-qa .chip-bar{background:var(--tint)!important}
#wb-detail .sp-qa :is(.buy-text,.wb-sv-good){color:var(--up)!important;-webkit-text-fill-color:currentColor!important}#wb-detail .sp-qa :is(.sell-text,.wb-sv-bad){color:var(--down)!important;-webkit-text-fill-color:currentColor!important}
#wb-detail .sp-qa .chips-vsvg text{fill:var(--soft)!important}#wb-detail .sp-qa .chips-vsvg .grid{stroke:var(--line)!important}#wb-detail .sp-qa .chips-vsvg .zero{stroke:var(--faint)!important}
#wb-detail .sp-qa .wb-analysis-reasons li{border-color:var(--tint)!important}
#wb-detail .sp-qa .wb-score-validation-body{padding:0}
html[data-ui-theme] #wb-drawer #wb-detail .sp-qa :is(.wb-analysis,.wb-analysis-block){background:none!important}
#wb-detail .wbk-main{padding-bottom:16px}
"""


PAGE_CSS = """
#sp-detail{max-width:560px;margin:0 auto}
#sp-detail .sp-top{display:flex;justify-content:space-between;align-items:center;margin:0 0 10px}
#sp-detail .sp-back{display:inline-block;margin:0;padding:8px 14px 8px 10px;border-radius:999px;background:var(--st-surface,#fff);font-size:14px;font-weight:700;color:var(--st-accent,#1F5A85)!important;text-decoration:none;box-shadow:0 1px 3px rgba(16,40,64,.08)}
#sp-detail .sp-watch{appearance:none;min-height:0!important;margin:0!important;padding:8px 14px!important;border:0!important;border-radius:999px!important;background:var(--st-accent,#1F5A85)!important;box-shadow:none!important;font:inherit;font-size:14px!important;font-weight:700!important;color:var(--st-surface,#fff)!important;-webkit-text-fill-color:currentColor!important;cursor:pointer;touch-action:manipulation}
#sp-detail .sp-watch[aria-pressed=true]{background:var(--st-surface,#fff)!important;color:var(--st-accent,#1F5A85)!important}
#sp-detail .wbk-verdict{min-height:0}
#sp-detail .sp-risk{margin:6px 0 0;font-size:13.5px!important;line-height:1.55;color:var(--soft)!important}#sp-detail .sp-risk[hidden]{display:none}
#sp-detail .sp-risk b{margin-right:8px;font-weight:700;color:var(--st-warn,#B25E00)!important;-webkit-text-fill-color:currentColor!important}
#sp-detail .sp-mine{margin:10px 0 0;font-size:13.5px!important;color:var(--soft)!important}
#sp-detail .sp-mine span{margin-left:12px}#sp-detail .sp-mine b{font-weight:700}
#sp-detail .sp-wait{padding:44px 14px;text-align:center;font-size:14px;color:var(--soft)}
#sp-detail .sp-bones{padding:2px 14px}
#sp-detail .sp-bones i{display:flex;align-items:center;gap:40%;height:68px;box-sizing:content-box}#sp-detail .sp-bones i+i{border-top:1px solid var(--tint)}
#sp-detail .sp-bones i::before,#sp-detail .sp-bones i::after{content:"";flex:1;height:12px;border-radius:6px;background:var(--tint)}#sp-detail .sp-bones i::after{flex:.5}
#sp-detail.sp-loading [data-sp-verdict]:empty{display:block;height:24px;border-radius:8px;background:var(--tint)}
#sp-detail.sp-loading [data-sp-risk][hidden]{display:block;width:70%;height:21px;border-radius:8px;background:var(--tint)}
#sp-detail .sp-hold{min-height:100vh;font-size:13px;color:var(--soft)}
@media(prefers-reduced-motion:no-preference){#sp-detail .sp-bones i,#sp-detail.sp-loading [data-sp-verdict]:empty,#sp-detail.sp-loading [data-sp-risk][hidden]{animation:sp-breathe 1.4s ease-in-out infinite alternate}
@keyframes sp-breathe{to{opacity:.45}}#sp-detail .sp-qa{animation:sp-arrive .28s cubic-bezier(.22,.8,.26,1)}@keyframes sp-arrive{from{opacity:0}}}
#sp-detail .sp-news{margin-top:0;border-top:0}
#sp-detail .sp-news b{display:block;line-height:1.5}#sp-detail .sp-news a{display:block;color:inherit!important;text-decoration:none}
#sp-detail .sp-news p{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
#sp-detail .sp-ext{margin:14px 0 0}
#sp-detail .sp-ext p{margin:0 6px 8px;font-size:12px!important;color:var(--faint)!important}
#sp-detail .sp-ext div{display:grid;grid-template-columns:repeat(auto-fit,minmax(96px,1fr));gap:8px}
#sp-detail .sp-ext a{display:flex;flex-direction:column;gap:2px;padding:10px 12px;border-radius:12px;background:var(--st-surface,#fff);box-shadow:0 1px 3px rgba(20,40,60,.07);text-decoration:none!important;min-width:0}
#sp-detail .sp-ext b{font-size:14px!important;font-weight:700!important;color:var(--st-accent,#1F5A85)!important}
#sp-detail .sp-ext b::after{content:" ↗";font-weight:400}
#sp-detail .sp-ext small{font-size:11.5px!important;color:var(--soft)!important;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#sp-detail .sp-tags{margin:12px 0 0;border:0;border-radius:12px;background:var(--tint)}
#stockbot-app #stockbot-shell #app-page-content #sp-detail .sp-tags>summary{display:flex;align-items:center;gap:10px;min-height:44px;margin:0;padding:0 30px 0 12px!important;border:0;background:none;list-style:none;cursor:pointer;touch-action:manipulation}
#sp-detail .sp-tags>summary>span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:13.5px;font-weight:700;color:var(--ink)}
#sp-detail .sp-tags>summary>em{flex:none;font-style:normal;font-size:12.5px;color:var(--soft)}
#sp-detail .sp-tags>div{padding:0 12px 12px}#sp-detail .sp-tags .sp-class:first-child{margin-top:0}#sp-detail .sp-tags .sp-class a{background:var(--card)}
#stockbot-app #stockbot-shell #app-page-content #sp-detail .sp-q[open]>summary{position:sticky!important;z-index:5;top:calc(72px + env(safe-area-inset-top,0px));margin:0 -14px;padding:15px 14px!important}
html[data-sp-stuck] body#stockbot-app #stockbot-shell#stockbot-shell>.wrap>.app-header::after{display:none!important}
/* 玻璃的卡片半透明，要給實色；夜色和霓虹的底色在 theme-refine.css */
#sp-detail{--sp-solid:var(--st-surface,#fff)}html[data-ui-theme=glass] #sp-detail{--sp-solid:#F6F7FF}
#stockbot-app #stockbot-shell #app-page-content #sp-detail .sp-q>summary.is-stuck{background:var(--sp-solid)!important;box-shadow:0 10px 16px -14px rgba(16,40,64,.45)}
#sp-detail .sp-q>summary.is-stuck>:is(svg,em,.sp-band,.sp-dots){visibility:hidden}
#sp-detail .sp-q>summary.is-stuck::before{content:"收起";position:absolute;right:34px;top:50%;height:34px;margin-top:-17px;padding:0 14px;border-radius:17px;background:var(--tint);font-size:13.5px;font-weight:700;line-height:34px;color:var(--navy);pointer-events:none}
@media(max-width:374px){#sp-detail .sp-acts{gap:6px}#stockbot-app #sp-detail#sp-detail .sp-top :is(.sp-back,.sp-vs-open,.sp-watch){padding:8px 10px!important;font-size:13px!important;white-space:nowrap}}
@media(min-width:761px){#stockbot-app #stockbot-shell #app-page-content #sp-detail .sp-q[open]>summary{position:relative!important;top:auto}}
#stockbot-app #app-page-content #sp-detail .sp-pick{position:fixed;inset:auto 0 0;box-sizing:border-box;width:min(560px,100%)!important;max-width:none;height:auto;max-height:86dvh;margin:0 auto!important;padding:0!important;overflow:hidden auto;overscroll-behavior:contain;border:0!important;border-radius:24px 24px 0 0!important;background:var(--sp-solid)!important;color:var(--st-ink,#13283B)!important}
#stockbot-app #app-page-content #sp-detail .sp-pick:not([open]){display:none}
#sp-detail .sp-pick::backdrop{background:rgba(12,22,34,.38)}
#sp-detail .sp-pick-h{position:sticky;top:0;z-index:1;display:flex;align-items:center;justify-content:space-between;padding:18px 8px 6px 18px;background:var(--sp-solid)}
#sp-detail .sp-pick-h>i{position:absolute;top:8px;left:50%;width:38px;height:4px;margin-left:-19px;border-radius:2px;background:var(--st-line,#d5dde4)}
#sp-detail .sp-pick-h>b{font-size:18px;font-weight:700}
#stockbot-app #sp-detail#sp-detail .sp-pick-h button{appearance:none;display:grid;place-items:center;width:44px!important;height:44px;min-width:0!important;min-height:0!important;margin:0!important;padding:0!important;border:0!important;border-radius:50%!important;background:none!important;box-shadow:none!important;font-size:16px!important;color:var(--st-ink-soft,#4D6074)!important;-webkit-text-fill-color:currentColor!important}
#sp-detail .sp-pick-b{padding:0 18px calc(22px + env(safe-area-inset-bottom,0px))}
#app-page-content #sp-detail .sp-pick .sk-search input{background:var(--st-soft,#EEF2F5);box-shadow:none}
#sp-detail .sp-pick .sk-found{background:var(--st-soft,#EEF2F5);box-shadow:none}
html body#stockbot-app #app-page-content #sp-detail .sp-pick .sk-seen a{background:var(--st-soft,#EEF2F5)!important}
#sp-detail .sp-pick h4{margin:14px 0 8px;font-size:13px!important;font-weight:400!important;color:var(--st-ink-soft,#4D6074)!important}
#sp-detail .sp-pick-g{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
#stockbot-app #app-page-content #sp-detail .sp-pick-g a{display:block;min-width:0;padding:10px 6px!important;border-radius:12px;background:var(--st-soft,#EEF2F5);text-align:center;text-decoration:none!important;color:var(--st-ink,#13283B)!important;touch-action:manipulation}
#sp-detail .sp-pick-g b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:15px;font-weight:700}
#sp-detail .sp-pick-g small{font-size:12px;color:var(--st-ink-soft,#4D6074)}
#sp-detail .sp-pick-n{margin:10px 0;font-size:14px!important;color:var(--st-ink-soft,#4D6074)!important}
@media(prefers-reduced-motion:no-preference){#sp-detail .sp-pick[open]{animation:sp-pick-up .42s cubic-bezier(.22,.8,.26,1)}@keyframes sp-pick-up{from{transform:translateY(100%)}}}
#sp-detail .sp-foot{margin:4px 6px 0;font-size:12px!important;line-height:1.6;color:var(--faint)!important}
""" + ROW_CSS + caution.DETAIL_CSS + stock_compare.CSS


# ───────────── 清單頁 ─────────────

def trend_marks(rev_rows, quarters):
    """清單的營收、獲利兩格，和內頁同一套判讀。"""
    revenue, profit = wb_value._revenue(rev_rows), wb_value._profit(quarters)
    return (wb_value.TREND.get(revenue and revenue["state"], wb_value.NONE), wb_value.TREND.get(profit and profit["state"], wb_value.NONE))


def price_marks(value, chips):
    """載入後才補的判讀 {欄: [字, 色]}：v 股價、r 營收、p 獲利、f 法人。"""
    trend = lambda part: list(wb_value.TREND.get(part and part["state"], wb_value.NONE))
    return {"v": list(wb_value._state(value["value"]) if value else wb_value.NONE), "r": trend(value and value["revenue"]),
            "p": trend(value and value["profit"]), "f": list(wb_flow.side_word(chips) if chips else wb_value.NONE)}


def holding_marks(code, etf, marks=None):
    """持股頁每檔下面那一行；marks 是已經算好的判讀，沒有就先留位置讓 MARKS_SCRIPT 補。"""
    if etf:
        return '<div class="p3-marks p3-marks-etf">ETF，看走勢就好</div>'
    cells = "".join(
        f'<span>{title}' + (f'<i class="t-{marks[key][1]}">{escape(marks[key][0])}</i>' if marks else f'<i class="t-soft" data-mark="{key}">…</i>') + "</span>"
        for title, key in (("股價", "v"), ("營收", "r"), ("獲利", "p"), ("法人", "f")))
    return f'<div class="p3-marks" data-marks="{escape(code)}">{cells}</div>'


# 判讀要抓一年日線才算得出來：頁面先出來，再一批一批補上。
MARKS_SCRIPT = """<script>(function(){
  var wrap=document.currentScript.parentNode,codes=[],i=0;
  wrap.querySelectorAll('[data-marks]').forEach(function(row){if(row.querySelector('[data-mark]')&&codes.indexOf(row.dataset.marks)<0)codes.push(row.dataset.marks)});
  function put(code,marks,old){wrap.querySelectorAll('[data-marks="'+code+'"] [data-mark]').forEach(function(el){
    var m=marks&&marks[el.dataset.mark];el.textContent=m?m[0]:'—';el.className='t-'+(m?m[1]:'soft');if(m&&!old)el.removeAttribute('data-mark')});
  }
  function load(part){return fetch('/web/api/stocks/marks?codes='+encodeURIComponent(part.join(',')),{credentials:'same-origin'}).then(function(r){return r.json()}).catch(function(){return{}})}
  /* 伺服器先給上一次的判讀時，過幾秒再抓一次換成最新的 */
  function again(part,left){setTimeout(function(){if(!wrap.isConnected)return;load(part).then(function(d){var old=d.stale||[];
    part.forEach(function(c){if(d.marks&&d.marks[c])put(c,d.marks[c],old.indexOf(c)>=0)});if(old.length&&left>1)again(old,left-1)})},8000)}
  function next(){
    var part=codes.slice(i,i+6);i+=6;if(!part.length||!wrap.isConnected)return;
    load(part).then(function(d){var old=d.stale||[];part.forEach(function(c){put(c,d.marks&&d.marks[c],old.indexOf(c)>=0)});if(old.length)again(old,3);next()});
  }
  /* 持股頁先讓當日走勢抓完再補判讀，免得兩邊搶主機 */
  if(wrap.dataset.marksAfter)wrap.addEventListener(wrap.dataset.marksAfter,next,{once:true});else next();
})();</script>"""


def quote_cell(code, price, pct):
    """清單名稱下面那一行：股價和漲跌。"""
    return {"html": f'<s data-live-price>{price_text(price)}</s> <s data-live-pct="mark">{change_html(pct)}</s>',
            "lim": price_limits.state(price, pct, code)}


def list_row(code, name, price, pct, revenue, profit, dated="", show_dated=False):
    """dated：股價不是今天的時候是哪一天的收盤；表頭統一標，只有別檔都更新了、這檔沒更新時才在這列標。"""
    quote = quote_cell(code, price, pct)
    day = f'<u data-live-old{'' if show_dated else ' hidden'}>{escape(dated)}</u>' if dated else ""
    cell = lambda mark: f'<em class="t-{mark[1]}">{escape(mark[0])}</em>'
    wait = lambda key: f'<em class="t-soft" data-mark="{key}">…</em>'
    return (f'<a class="sk-r" href="/web/stock-analysis?code={escape(code)}" data-app-nav="1" data-marks="{escape(code)}" data-live="{escape(code)}">'
            f'<span><b>{escape(name)}</b><small data-live-box data-lim="{quote["lim"]}">{quote["html"]}</small>{day}</span>{wait("v")}{cell(revenue)}{cell(profit)}{wait("f")}</a>')


def render_list(groups, query="", message="", cap=""):
    """groups: [(標題, id, [列 html...], 空白說明)]；cap 是說明股價時間的那行字，例如 12/23 收盤。"""
    radios, tabs, panels = [], [], []
    for i, (title, gid, rows, empty) in enumerate(groups):
        radios.append(f'<input type="radio" name="sk-g" id="sk-{gid}"{" checked" if i == 0 else ""}>')
        tabs.append(f'<label for="sk-{gid}" data-no-haptic>{escape(title)} {len(rows)}</label>')
        body = ('<div class="sk-t"><p class="sk-cap" data-live-cap>' + escape(cap) + '</p><div class="sk-r sk-th"><span></span><i>股價</i><i>營收</i><i>獲利</i><i>法人</i></div>' + "".join(rows) + "</div>"
                if rows else f'<p class="sk-empty">{escape(empty)}</p>')
        panels.append(f'<div class="sk-panel sk-p-{gid}">{body}</div>')
    rules = "".join(f'.sk-wrap #sk-{gid}:checked~.sk-tabs label[for=sk-{gid}]{{background:var(--st-ink,#13283B);color:var(--st-surface,#fff);font-weight:700}}'
                    f'.sk-wrap #sk-{gid}:checked~.sk-p-{gid}{{display:block}}' for _t, gid, _r, _e in groups)
    msg = f'<p class="sk-msg">{escape(message)}</p>' if message else ""
    return (f'<style>{LIST_CSS}{rules}</style><div class="sk-wrap">'
            '<form class="sk-search" method="get" action="/web/stocks" role="search">'
            f'<input type="search" name="q" value="{escape(query, quote=True)}" placeholder="輸入代號或名稱，例如 2330" '
            'autocomplete="off" enterkeyhint="search" aria-label="搜尋股票"><button type="submit">查詢</button></form>'
            f'{msg}{"".join(radios)}<div class="sk-tabs">{"".join(tabs)}</div>{"".join(panels)}{LIST_SCRIPT}{MARKS_SCRIPT}{live_quotes.JS}'
            '<script>sbLive(document.currentScript.parentNode)</script>'
            '<p class="sk-foot">點一檔就看它的個股概況。名稱下面是最新股價，時間寫在最上面；股價欄是和同業、和自己過去一年比；營收看近三個月，獲利看近四季，法人看近 10 天。ETF 沒有營收和獲利。</p></div>')


def render_missing(query, message):
    """查不到這檔時：說原因，留搜尋框和回清單的路，不要只剩一行字。"""
    return (f'<style>{LIST_CSS}</style><div class="sk-wrap">'
            '<form class="sk-search" method="get" action="/web/stocks" role="search">'
            f'<input type="search" name="q" value="{escape(query, quote=True)}" placeholder="輸入代號或名稱，例如 2330" '
            'autocomplete="off" enterkeyhint="search" aria-label="搜尋股票"><button type="submit">查詢</button></form>'
            f'<p class="sk-msg">{escape(message)}</p>{LIST_SCRIPT}'
            '<p class="sk-foot"><a href="/web/stocks" data-app-nav="1">回我的持股與自選股</a></p></div>')


LIST_SCRIPT = """<script>(function(){
  var wrap=document.currentScript.parentNode,f=wrap.querySelector('.sk-search');
  f.addEventListener('submit',function(e){
    if(!f.isConnected)return;var q=(f.q.value||'').trim();e.preventDefault();if(!q)return;
    var b=f.querySelector('button');b.disabled=true;
    fetch('/web/api/stock-resolve?q='+encodeURIComponent(q),{credentials:'same-origin'}).then(function(r){return r.json()}).then(function(d){
      b.disabled=false;
      if(d&&d.code){var a=document.createElement('a');a.href='/web/stock-analysis?code='+encodeURIComponent(d.code);a.setAttribute('data-app-nav','1');a.hidden=true;f.appendChild(a);a.click();setTimeout(function(){a.remove()},50)}
      else{var m=wrap.querySelector('.sk-msg');if(!m){m=document.createElement('p');m.className='sk-msg';f.after(m)}m.textContent='找不到「'+q+'」，請改用股票代號試試。'}
    }).catch(function(){b.disabled=false;f.submit()});
  },true);
})();</script>"""


SEARCH_CSS = """
.sk-search{display:flex;gap:8px;margin:4px 0 12px}
#app-page-content .sk-search input{flex:1;min-width:0;height:48px;margin:0;padding:0 14px;border-radius:14px;border:0;background:var(--st-surface,#fff);font-size:16px;color:var(--st-ink,#13283B);box-shadow:var(--st-shadow,0 6px 18px rgba(16,40,64,.05))}
#app-page-content .sk-search button{height:48px!important;margin:0!important;padding:0 18px!important;border-radius:14px!important;border:0!important;background:var(--st-accent,#1F5A85)!important;color:#fff!important;font-weight:700!important;font-size:15px!important}
.sk-msg{margin:-4px 0 10px;font-size:13px;color:var(--st-warn,#B25E00)}
"""

LIST_CSS = SEARCH_CSS + """
.sk-wrap{max-width:560px;margin:0 auto}
.sk-wrap>input{position:absolute!important;width:1px!important;height:1px!important;margin:0!important;padding:0!important;opacity:0;pointer-events:none;-webkit-appearance:none;appearance:none}
.sk-tabs{display:flex;gap:2px;margin:0 0 12px;padding:4px;border-radius:14px;background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 6px 18px rgba(16,40,64,.05))}
.sk-tabs label{flex:1;height:40px;line-height:40px;margin:0;border-radius:10px;text-align:center;font-size:14.5px;color:var(--st-ink-soft,#4D6074);cursor:pointer}
.sk-panel{display:none}
.sk-t{padding:6px 14px;border-radius:20px;background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 6px 18px rgba(16,40,64,.05))}
#app-page-content .sk-t .sk-r{display:grid!important;grid-template-columns:minmax(0,1fr) repeat(4,43px);gap:6px;align-items:center;min-height:62px;margin:0;padding:0!important;border:0;border-top:1px solid var(--st-soft,#EEF2F5);border-radius:0!important;background:none!important;box-shadow:none!important;text-align:center;text-decoration:none!important;color:var(--st-ink,#13283B)!important;font-variant-numeric:tabular-nums}
#app-page-content .sk-t .sk-th{min-height:36px;border-top:0}
.sk-th i{font-style:normal;font-size:12.5px;color:var(--st-ink-faint,#6B7F92)}
.sk-r>span{min-width:0;text-align:left}
.sk-r b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:16px;font-weight:700;line-height:1.35}
.sk-r s{text-decoration:none}.sk-r span>u{display:block;font-size:12px;text-decoration:none;color:var(--st-ink-faint,#6B7F92)}.sk-r span>u[hidden]{display:none}
#app-page-content .sk-cap{min-height:18px;margin:8px 0 0;font-size:12.5px;line-height:18px;color:var(--st-ink-soft,#4D6074)}
.sk-r small{font-size:12.5px;white-space:nowrap;color:var(--st-ink-soft,#4D6074)}
.sk-r em{font-style:normal;font-size:14.5px;font-weight:700;white-space:nowrap}
.sk-r .up,.sk-r .t-up{color:var(--st-up,#D12C2F)}.sk-r .down,.sk-r .t-down{color:var(--st-down,#0F9D63)}.sk-r .t-navy{color:var(--st-accent,#1F5A85)}.sk-r .t-warn{color:var(--st-warn,#B25E00)}.sk-r .t-soft{color:var(--st-ink-soft,#4D6074)}
.sk-empty{padding:18px 4px;font-size:14px;color:var(--st-ink-soft,#4D6074)}
.sk-foot{margin:10px 6px 0;font-size:12px;line-height:1.6;color:var(--st-ink-faint,#6B7F92)}
"""
