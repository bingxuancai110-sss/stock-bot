"""選股工作台「轉折」「籌碼」內頁：法人轉向確認了沒，以及誰在買、買得多不多。

只做計算與排版，不連網、不碰資料庫；樣式在 main.py 的 WORKBENCH_V2_CSS（#wb-detail .wbv*／.wbf*）。
轉折的條件直接拆開既有快照（main.build_turning_observation），不另外打分。
"""
from html import escape
import re

import price_levels
from wb_value import _label, _n, _row, _tone

NAMES = (("foreign", "外資"), ("trust", "投信"), ("dealer", "自營商"))
VOLUME_UP = 1.3    # 與 build_turning_observation 的量能門檻一致
CONFIRM = 3        # 同上：達成三項算已確認
WINDOW = 10        # 籌碼清單用近十日，內頁同口徑
CHART_DAYS = 20
W = 330


def _md(day):
    parts = str(day or "")[:10].split("-")
    return f"{int(parts[1])}/{int(parts[2])}" if len(parts) == 3 else ""


def _lots(value):
    return f"{abs(value):,.0f} 張"


def _side(value, buy="買超", sell="賣超"):
    return buy if value > 0 else sell if value < 0 else "沒有買賣"


def _plus(value):
    return f"{value:+,.0f}" if round(value) else "0"


def _price(value):
    return price_levels.text(float(value))


def _number(text):
    try:
        return float(str(text).replace(",", ""))
    except ValueError:
        return None


# ── 轉折 ──────────────────────────────────────────────────────────────

def _find(reasons, pattern):
    for text in reasons:
        hit = re.search(pattern, text)
        if hit:
            return _number(hit.group(1)) if hit.groups() else True
    return None


def turning_checks(item):
    """把快照裡的 score（0–5）拆回五個條件；加總一定等於 score。"""
    up = item["direction"] == "up"
    reasons = [str(r) for r in item.get("reason_details") or []]
    changes = item.get("investor_changes") or []
    total, prior = float(item.get("current_total_lots") or 0), (item.get("prior_avg") or {}).get("total")
    turned = item.get("event_type") == ("賣轉買" if up else "買轉賣") or any(("轉買" if up else "轉賣") in str(c) for c in changes)
    rose, fell = (bool(_find(reasons, f"{word}20日均線")) for word in ("站回", "跌破"))
    crossed = rose if up else fell
    ma20, close = _find(reasons, r"20日均線 ([\d,.]+)"), item.get("close")
    streak = int(_find(reasons, r"連續(?:上漲|下跌) (\d+) 天") or 0)
    ratio = float(item.get("vol_ratio") or 0)
    score = int(item.get("score") or 0)
    flags = [turned, crossed, streak >= 2, ratio >= VOLUME_UP]
    # 舊快照把「反方向穿越月線」也算進 score，拆的時候要一起扣掉
    held = score - sum(flags) - (item.get("score_version") != 2 and (fell if up else rose)) >= 1
    who = "、".join(str(c) for c in changes if ("轉買" if up else "轉賣") in str(c))
    flow = f"前 5 天平均每天{_side(prior)} {_lots(prior)}，這天{_side(total)} {_lots(total)}" if prior is not None else f"這天{_side(total)} {_lots(total)}"
    line = "月線" if not ma20 else f"月線 {_price(ma20)}"
    if crossed:
        cross = f"收盤 {_price(close)}，剛{'站回' if up else '跌破'}{line}"
    elif rose or fell:
        cross = f"收盤 {_price(close)}，反而{'站回' if rose else '跌破'}{line}"
    elif not ma20 or close is None:
        cross = "日線不足，還沒有月線"
    elif abs(close / ma20 - 1) < .0005:
        cross = f"收盤 {_price(close)}，剛好在{line} 附近"
    elif (close >= ma20) == up:
        cross = f"早就在{line} {'上' if up else '下'}方，不是這天才{'站回' if up else '跌破'}"
    else:
        cross = f"收盤 {_price(close)}，還在{line} {'下' if up else '上'}方"
    support = item.get("support")
    return [
        {"ok": turned, "title": "法人轉向", "text": flow + (f"（{who}）" if who else "")},
        {"ok": crossed, "title": "站回月線" if up else "跌破月線", "text": cross},
        {"ok": flags[2], "title": f"連{'漲' if up else '跌'} 2 天以上", "text": f"目前連{'漲' if up else '跌'} {streak} 天" if streak else f"這天沒有{'上漲' if up else '下跌'}"},
        {"ok": flags[3], "title": "成交量放大", "text": f"是平常的 {ratio:.1f} 倍" + ("" if flags[3] else f"，{VOLUME_UP} 倍以上才算") if ratio else "成交量資料不足"},
        {"ok": held, "title": "守住支撐" if up else "跌破支撐",
         "text": (f"近期支撐 {_price(support)}，" + (("還在上方" if held else "沒有守穩") if up else ("已經跌破" if held else "還沒跌破"))) if support else "附近沒有明顯的支撐"}]


def build_turning(item, inst_rows):
    """item: 轉折快照的一檔；inst_rows: [(日期, 外資, 投信, 自營, 合計)] 由舊到新。"""
    if not item or item.get("direction") not in ("up", "down"):
        return None
    up, day = item["direction"] == "up", str(item.get("data_date") or "")[:10]
    checks, state = turning_checks(item), item.get("state")
    current, prior = item.get("current") or {}, item.get("prior_avg") or {}
    people = []
    for key, name in NAMES:
        now, before = float(current.get(key) or 0), float(prior.get(key) or 0)
        tag, tone = (("沒有動作", "soft") if not now else ("轉買", "up") if now > 0 > before else ("轉賣", "down") if now < 0 < before else
                     ("買進", "up") if now > 0 else ("賣出", "down"))
        people.append({"name": name, "now": now, "before": before, "tag": tag, "tone": tone})
    turned = [p["name"] for p in people if p["tag"] == ("轉買" if up else "轉賣")]
    flow = item.get("direction_flow")
    if flow in ("sell_to_buy", "buy_to_sell"):
        head = "法人由賣轉買" if up else "法人由買轉賣"
    elif turned:
        head = f"{'、'.join(turned)}轉{'買' if up else '賣'}，法人合計{'買超' if up else '賣超'}"
    else:
        head = f"法人{'買超' if up else '賣超'}放大"
    tail = {"confirmed": f"轉{'強' if up else '弱'}已確認", "invalid": f"但股價沒跟著{'漲' if up else '跌'}，已失效"}.get(state, "還要再觀察")
    total, before = float(item.get("current_total_lots") or 0), prior.get("total")
    note = f"{_md(day)} {_side(total)} {_lots(total)}" + (f"，前 5 天平均每天{_side(float(before))} {_lots(float(before))}" if before is not None else "")
    rows = [r for r in inst_rows or [] if str(r[0])[:10] <= day][-CHART_DAYS:] if day else []
    close, support, resistance = (item.get(k) for k in ("close", "support", "resistance"))
    return {"up": up, "state": state, "day": day, "verdict": f"{head}，{tail}", "note": note, "checks": checks, "people": people,
            "bars": [(str(r[0])[:10], float(r[4] or 0)) for r in rows], "before": None if before is None else float(before), "total": total,
            "ratio": float(item.get("vol_ratio") or 0), "invalid": [str(x).replace("20日均線", "月線") for x in item.get("invalid_reasons") or []],
            "close": close and round(float(close), 2), "support": support, "resistance": resistance,
            "streak": checks[2]}


def _flow_chart(bars, average=None):
    """每日買賣超長條；最後一天用實色，前五天平均畫虛線。"""
    high, low = max([0] + [v for _d, v in bars]), min([0] + [v for _d, v in bars])
    span, top, height = (high - low) or 1, 20, 92
    y = lambda v: top + (high - v) / span * height
    step = W / len(bars)
    wide, out, zero = min(step * .66, 16), [], y(0)
    if average is not None and len(bars) > 5:
        left = W - 6 * step
        out.append(f'<rect x="{left:.1f}" y="{top - 6}" width="{5 * step:.1f}" height="{height + 12}" rx="6" class="wbf-zone"/>')
    for i, (_day, v) in enumerate(bars):
        mid, last = (i + .5) * step, i == len(bars) - 1
        out.append(f'<rect x="{mid - wide / 2:.1f}" y="{min(y(v), zero):.1f}" width="{wide:.1f}" height="{max(1, abs(y(v) - zero)):.1f}" rx="1.5" class="wbf-{_tone(v)}{"" if last or average is None else " wbf-pale"}"/>')
    out.append(f'<line x1="0" x2="{W}" y1="{zero:.1f}" y2="{zero:.1f}" class="wbf-zero"/>')
    if average is not None and len(bars) > 5:
        at = y(max(low, min(high, average)))
        out.append(f'<line x1="{left:.1f}" x2="{left + 5 * step:.1f}" y1="{at:.1f}" y2="{at:.1f}" class="wbf-avg"/>')
        out.append(_label(left + 2.5 * step, 9, "前 5 天"))
    last = bars[-1]
    out.append(f'<text x="{W}" y="9" text-anchor="end" class="wbv-t wbv-t-{_tone(last[1])}">{_md(last[0])}</text>')
    marks = [0, len(bars) // 2] if len(bars) > 8 else [0]
    out += [f'<text x="{(i + .5) * step:.1f}" y="{top + height + 20}" text-anchor="{"start" if not i else "middle"}" class="wbv-t">{_md(bars[i][0])}</text>' for i in marks]
    return f'<svg class="wbv-svg" viewBox="0 0 {W} {top + height + 24}" role="img" aria-label="近 {len(bars)} 天三大法人買賣超">{"".join(out)}</svg>'


def _pillars(items):
    return '<div class="wbv-pillars">' + "".join(
        f'<div><span>{a}</span><b class="wbv-{tone}">{escape(word)}</b><small>{escape(text)}</small></div>' for a, word, tone, text in items) + "</div>"


def _head(verdict, note):
    return f'<div class="wbk-verdict">{escape(verdict)}' + (f"<small>{escape(note)}</small>" if note else "") + "</div>"


def _card(title, small, tone, body):
    return f'<section class="wbk-card wbv-card"><h4 class="wbk-h">{title}<small class="wbv-{tone}">{escape(small)}</small></h4>{body}</section>'


def _more(title, *paragraphs):
    return f'<details class="wbv-more"><summary>{title}</summary>' + "".join(f"<p>{p}</p>" for p in paragraphs) + "</details>"


TICK = ('<svg width="11" height="9" viewBox="0 0 11 9" aria-hidden="true"><path d="M1.5 4.6 4.2 7.2 9.5 1.6" fill="none" stroke="#fff" '
        'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def render_turning(d):
    up = d["up"]
    done = sum(c["ok"] for c in d["checks"])
    top = _head(d["verdict"], d["note"]) + _pillars([
        ("法人", "買超" if up else "賣超", "up" if up else "down", _lots(d["total"])),
        ("股價", ("連漲" if up else "連跌") if d["streak"]["ok"] else "還沒跟上", ("up" if up else "down") if d["streak"]["ok"] else "soft", d["streak"]["text"].replace("目前", "")),
        ("成交量", "放大" if d["ratio"] >= VOLUME_UP else "普通", "navy" if d["ratio"] >= VOLUME_UP else "soft", f'平常的 {d["ratio"]:.1f} 倍' if d["ratio"] else "資料不足")])
    out = ""
    if d["invalid"]:
        out += _card("為什麼失效？", "已失效", "warn", "".join(f'<p class="wbv-line">{escape(x)}</p>' for x in d["invalid"]))
    state = {"confirmed": ("已確認", "navy"), "invalid": ("已失效", "warn")}.get(d["state"], ("觀察中", "soft"))
    out += _card("轉折確認了嗎？", f'{state[0]}・5 項達成 {done} 項', state[1],
                 '<ul class="wbk-checks">' + "".join(
                     f'<li class="{"ok" if c["ok"] else ""}"><i>{TICK if c["ok"] else ""}</i><div><b>{escape(c["title"])}</b><p>{escape(c["text"])}</p></div><em></em></li>' for c in d["checks"])
                 + f'</ul>' + _more("怎樣才算確認？", f"五項裡達成 {CONFIRM} 項以上，就是「已確認」；不到 {CONFIRM} 項先放在「觀察中」。",
                                   "法人只買一天可能是短線進出，所以要再看股價和成交量有沒有一起動。條件到齊代表機會比較高，不保證一定會漲或跌。"))
    chart = _flow_chart(d["bars"], d["before"]) if len(d["bars"]) >= 6 else ""
    people = '<div class="wbf-people"><div class="wbf-th"><span></span><span>前 5 天平均</span><span>' + (_md(d["day"]) or "最新") + '</span><span></span></div>' + "".join(
        f'<div><b>{p["name"]}</b><span class="wbv-{_tone(round(p["before"]))}">{_plus(p["before"])}</span><span class="wbv-{_tone(p["now"])}">{_plus(p["now"])}</span><em class="wbv-{p["tone"]}">{p["tag"]}</em></div>' for p in d["people"]) + "</div>"
    out += _card("誰在轉？", "單位：張", "soft", chart + people + _more(
        "外資、投信、自營商是誰？", "外資是國外來的大資金，買賣量最大。投信是國內的基金公司，買進通常會抱一段時間。自營商是證券公司自己的錢，進出比較快，參考性較低。",
        "他們的錢多、會做研究，所以大家會看他們往哪邊走。但法人也會看錯，或只是調整部位。"))
    if d["close"] and (d["support"] or d["resistance"]):
        close, low, high = d["close"], d["support"], d["resistance"]
        body = ""
        if low and high and low < close < high:
            at = (close - low) / (high - low) * 100
            body = (f'<div class="wbf-road"><u style="left:{at:.1f}%"></u></div><div class="wbv-ends"><span>支撐<b>{_price(low)}</b></span>'
                    f'<span style="left:{min(74, max(26, at)):.1f}%">現在<b>{_price(close)}</b></span><span>壓力<b>{_price(high)}</b></span></div>')
        steps, dead = [], d["state"] == "invalid"
        if low and low < close:
            gap = f"再跌 {(1 - low / close) * 100:.1f}% 會碰到"
            steps.append(("下方支撐" if dead else "守住" if up else "會不會跌破", low, gap + ("" if dead else "。跌破代表撐不住，這次轉強可能失敗" if up else "。跌破的話，容易再往下找支撐")))
        if high and high > close:
            gap = f"再漲 {(high / close - 1) * 100:.1f}% 會碰到"
            steps.append(("上方壓力" if dead else "挑戰" if up else "會不會漲回", high, gap + ("" if dead else "。站上去，代表買盤夠強" if up else "。站上去代表賣壓被吃掉，轉弱可能不算數")))
        elif up:
            steps.append(("上方", None, "已經沒有近 60 天的壓力，要留意漲多拉回"))
        steps.append(("重新轉向", None, "這次的訊號已經不算數，要等法人和股價重新往同一邊走") if dead else ("法人", None, f"下一個交易日還有沒有繼續{'買' if up else '賣'}。只有一天的話，可能只是短線進出"))
        body += '<ul class="wbf-next">' + "".join(f'<li><b>{a}{" " + _price(p) if p else ""}</b><p>{t}</p></li>' for a, p, t in steps) + "</ul>"
        out += _card("接下來看哪裡？", "", "soft", body + _more(
            "支撐和壓力是什麼？", "支撐是股價之前跌到附近就有人接的價位，壓力是漲到附近就有人賣的價位。這裡是用近期的高低點算出來的，只能當參考。"))
    return top, out


# ── 籌碼 ──────────────────────────────────────────────────────────────

def _streak(values):
    """從最新一天往回數：連買為正、連賣為負。"""
    if not values or not values[-1]:
        return 0
    sign, days = 1 if values[-1] > 0 else -1, 0
    for v in reversed(values):
        if v * sign <= 0:
            break
        days += 1
    return days * sign


def _cost(name, values, closes):
    """買方在買進那幾天的加權平均收盤價（賣方同理）；至少三天才算。"""
    total = sum(v for _d, v in values)
    side = 1 if total > 0 else -1
    pairs = [(abs(v), closes[d]) for d, v in values if v * side > 0 and d in closes]
    if not total or len(pairs) < 3:
        return None
    return {"name": name, "buy": side > 0, "price": sum(v * p for v, p in pairs) / sum(v for v, _p in pairs), "days": len(pairs)}


def _retail(margin, days, total):
    """融資同一段期間的增減，和法人方向對照。"""
    if not margin:
        return None
    part = [v for d, v in margin if str(d)[:10] in days] or [v for _d, v in margin[-WINDOW:]]
    # 用餘額相減，中間缺一兩天資料也不會少算
    balance, before = margin[-1][1][0], part[0][0] - part[0][1]
    change = balance - before
    pct = change / before * 100 if before > 0 else None
    still = pct is None or abs(pct) < 1
    if still or not total:
        text, tone, word = "散戶借錢買的部位沒什麼變", "soft", "變化不大"
    elif total > 0:
        text, tone, word = (("法人在買、散戶在退，籌碼往法人集中", "up", "往法人集中") if change < 0 else
                            ("法人和散戶一起買，人氣旺，但震盪也會變大", "warn", "一起買"))
    else:
        text, tone, word = (("法人在賣、散戶借錢接，要小心", "warn", "散戶在接") if change > 0 else
                            ("法人和散戶都在退，先等賣壓結束", "down", "都在退"))
    short = margin[-1][1][2]
    return {"balance": balance, "change": change, "pct": pct, "short": short, "short_change": short - (part[0][2] - part[0][3]),
            "days": len(part), "text": text, "tone": tone, "word": word, "date": str(margin[-1][0])[:10]}


def build_chips(inst_rows, bars, margin=None, qfii=None, tdcc=None, issued=None):
    """inst_rows: [(日期, 外資, 投信, 自營, 合計)]；bars: [(日期, 收盤, 成交股數)]，都由舊到新。"""
    rows = [(str(r[0])[:10], *(float(x or 0) for x in r[1:5])) for r in inst_rows or []][-CHART_DAYS:]
    if len(rows) < 3:
        return None
    recent = rows[-WINDOW:]
    days = {r[0] for r in recent}
    closes = {str(d)[:10]: c for d, c, _v in bars or []}
    traded = {str(d)[:10]: v / 1000 for d, _c, v in bars or [] if v}
    volume = sum(traded.get(day, 0) for day in days)
    price = bars[-1][1] if bars else None
    people = []
    for k, (_key, name) in enumerate(NAMES, 1):
        values = [r[k] for r in rows]
        part = values[-WINDOW:]
        people.append({"name": name, "sum": sum(part), "buy": sum(v > 0 for v in part), "sell": sum(v < 0 for v in part),
                       "streak": _streak(values), "bars": values})
    total = sum(r[4] for r in recent)
    foreign, trust = people[0], people[1]
    top = max(abs(foreign["sum"]), abs(trust["sum"])) or 1
    side = 0  # 方向一致時才接著說「幾天裡買了幾天」
    acts = [p for p in (foreign, trust) if abs(p["sum"]) >= top * .05 and p["sum"]]
    if len(acts) == 2 and acts[0]["sum"] * acts[1]["sum"] > 0:
        side = 1 if acts[0]["sum"] > 0 else -1
        head = f"外資和投信都在{'買' if side > 0 else '賣'}"
    elif len(acts) == 2:
        buyer, seller = sorted(acts, key=lambda p: -p["sum"])
        head = f"{buyer['name']}在買，{seller['name']}在賣"
    elif acts:
        side = 1 if acts[0]["sum"] > 0 else -1
        head = f"主要是{acts[0]['name']}在{'買' if side > 0 else '賣'}"
    else:
        head = "外資和投信都沒什麼動作"
    count = len(recent)
    buy, sell = sum(r[4] > 0 for r in recent), sum(r[4] < 0 for r in recent)
    tail = f"，{count} 天裡{'買了' if side > 0 else '賣了'} {buy if side > 0 else sell} 天" if side * total > 0 else ""
    # 只算兩邊都有資料的日子，缺成交量那天不會把比例灌高
    share = sum(r[4] for r in recent if r[0] in traded) / volume * 100 if volume else None
    main = max((foreign, trust), key=lambda p: abs(sum(p["bars"])))
    cost = _cost(main["name"], list(zip((r[0] for r in rows), main["bars"])), closes)
    span = [closes[r[0]] for r in rows if r[0] in closes] + ([price] if price else [])
    return {"day": rows[-1][0], "daily": rows[-WINDOW:], "count": count, "people": people, "total": total, "buy": buy, "sell": sell, "share": share, "price": price,
            "before": bars[-2][1] if bars and len(bars) > 1 else None, "price_day": str(bars[-1][0])[:10] if bars else "",
            "issued": total * 1000 / issued * 100 if issued else None, "amount": total * price / 1e5 if price else None,
            "bars": [r[4] for r in rows], "cost": cost, "low": min(span) if span else None, "high": max(span) if span else None, "length": len(rows),
            "retail": _retail(margin, days, total), "qfii": qfii or [], "tdcc": tdcc or [],
            "verdict": head + tail, "note": f"近 {count} 天（到 {_md(rows[-1][0])}）三大法人{_side(total)} {_lots(total)}"}


def _power(share):
    if share is None:
        return "—", "soft"
    size = abs(share)
    return ("很強", "up" if share > 0 else "down") if size >= 10 else ("中等", "navy") if size >= 3 else ("不大", "soft")


def _mini(values):
    top, wide = max(abs(v) for v in values) or 1, 150 / len(values)
    return ('<svg viewBox="0 0 150 36" preserveAspectRatio="none" aria-hidden="true"><line x1="0" x2="150" y1="18" y2="18" class="wbf-zero"/>' + "".join(
        f'<rect x="{i * wide + wide * .16:.1f}" y="{18 - v / top * 17 if v > 0 else 18:.1f}" width="{wide * .68:.1f}" height="{max(.8, abs(v) / top * 17):.1f}" class="wbf-{_tone(v)}{"" if i >= len(values) - WINDOW else " wbf-pale"}"/>'
        for i, v in enumerate(values) if v) + "</svg>")


def side_word(d):
    """法人合計是買進、賣出，還是和成交量比起來幾乎抵銷。"""
    if d["share"] is not None and abs(d["share"]) < 1:
        return "拉鋸", "soft"
    return "買進" if d["total"] > 0 else "賣出", _tone(d["total"])


def render_chips(d):
    total = d["total"]
    word, tone = _power(d["share"])
    side = d["buy"] if total > 0 else d["sell"]
    top = _head(d["verdict"], d["note"]) + _pillars([
        ("法人合計", *side_word(d), _lots(total)),
        ("持續", f"{side} 天", "navy" if side >= 7 else "soft", f'{d["count"]} 天裡{"買超" if total > 0 else "賣超"}'),
        ("力道", word, tone, f'占成交量 {abs(d["share"]):.1f}%' if d["share"] is not None else "沒有資料")])
    rows = ""
    for p in d["people"]:
        run = p["streak"]
        text = (f'連{"買" if run > 0 else "賣"} {abs(run)} 天' if abs(run) >= 2 else f'買 {p["buy"]} 天、賣 {p["sell"]} 天')
        rows += (f'<div><div><b>{p["name"]}</b><small>{text}</small></div>{_mini(p["bars"])}'
                 f'<span class="wbv-{_tone(p["sum"])}">{p["sum"]:+,.0f}<small>張</small></span></div>')
    out = _card("誰在買、誰在賣？", f'近 {d["count"]} 天合計', "soft", f'<div class="wbf-who">{rows}</div><p class="wbk-foot">紅買綠賣。圖是近 {d["length"]} 天，深色是最近 {d["count"]} 天</p>' + _more(
        "外資、投信、自營商是誰？", "外資是國外來的大資金，買賣量最大。投信是國內的基金公司，買進通常會抱一段時間。自營商是證券公司自己的錢，進出比較快，參考性較低。",
        "連續買好幾天，比一天突然買很多更值得看。"))
    act = "買" if total > 0 else "賣"
    items = []
    if d["share"] is not None:
        items.append(_row("占成交量", f'{abs(d["share"]):.1f}%', word, tone, f'這 {d["count"]} 天每成交 100 張，法人淨{act}約 {abs(d["share"]):.0f} 張' if abs(d["share"]) >= 1 else "和總成交量比，法人買賣幾乎抵銷", [
            "同樣買 1,000 張，對大型股是小錢，對小型股就很多，所以要跟成交量比。",
            "10% 以上算很強，3% 到 10% 算中等，3% 以下影響不大。成交量不含盤後和鉅額交易，和看盤軟體可能差一點。"]))
    if d["issued"] is not None:
        items.append(_row("占公司股數", f'{abs(d["issued"]):.2f}%', "買進" if total > 0 else "賣出", _tone(total), f'這 {d["count"]} 天{act}掉公司全部股票的比例' if total < 0 else f'這 {d["count"]} 天買走公司全部股票的比例', [
            "法人買走的越多，市場上能買賣的股票就越少，股價比較容易動。10 天超過 1% 就算不少。"]))
    if d["amount"] is not None:
        items.append(_row("大約金額", f'{_n(abs(d["amount"]), 1)} 億', "買進" if total > 0 else "賣出", _tone(total), "合計張數乘上最新股價估算", ["實際成交價每天不同，這裡只抓個大概。"]))
    if items:
        out += _card("買得多不多？" if total >= 0 else "賣得多不多？", word, tone, f'<div class="wbv-rows wbf-first">{"".join(items)}</div>')
    c = d["cost"]
    if c and d["price"] and d["high"] > d["low"]:
        low, high = min(d["low"], c["price"]), max(d["high"], c["price"])
        at = lambda x: (x - low) / (high - low) * 100
        gap = (d["price"] / c["price"] - 1) * 100
        act = "買進" if c["buy"] else "賣出"
        text = ("和法人的價位差不多" if abs(gap) < 1 else f'現在比{c["name"]}{act}的價位{"高" if gap > 0 else "低"} {abs(gap):.1f}%')
        hint = ("" if not c["buy"] else "漲多了，追進去的成本會比法人高不少" if gap > 10 else "比法人買得還便宜，但也代表法人暫時套牢" if gap < -3 else "")
        out += _card(f'{c["name"]}大概{act}在多少？', f'約 {_price(round(c["price"], 1))} 元', "navy",
                     f'<div class="wbf-road"><i style="left:{at(c["price"]):.1f}%"></i><u style="left:{at(d["price"]):.1f}%"></u></div>'
                     f'<div class="wbf-keys"><span><s class="a"></s>{c["name"]}平均 {_price(round(c["price"], 1))}</span><span><s class="b"></s>現在 {_price(d["price"])}</span></div>'
                     f'<p class="wbv-line">{text}</p>' + (f'<p class="wbk-foot">{hint}</p>' if hint else "") +
                     _more("這個價位怎麼算的？", f'近 {d["length"]} 天裡，{c["name"]}有 {c["days"]} 天是{act}的。把那幾天的收盤價，依張數多寡平均起來。',
                           "法人實際成交價不會公布，也不知道更早以前的成本，所以只是估算。"))
    r, items = d["retail"], []
    if r:
        items.append(_row("融資", f'{r["balance"]:,} 張', *((f'{r["pct"]:+.1f}%', _tone(round(r["pct"], 1))) if r["pct"] is not None else ("—", "soft")), f'近 {r["days"]} 天{"增加" if r["change"] > 0 else "減少"} {_lots(r["change"])}' if r["change"] else f'近 {r["days"]} 天沒有增減', [
            "融資是跟券商借錢買股票，大多是散戶在用。融資減少、法人買進，通常代表股票往比較穩的人手上集中。",
            "融資太多時，股價一跌就會有人被迫賣出，跌得更快。"]))
        items.append(_row("融券", f'{r["short"]:,} 張', "增加" if r["short_change"] > 0 else "減少" if r["short_change"] < 0 else "持平", "soft", f'近 {r["days"]} 天{"增加" if r["short_change"] > 0 else "減少"} {_lots(r["short_change"])}' if r["short_change"] else f'近 {r["days"]} 天沒有增減', [
            "融券是先借股票來賣，賭它會跌。融券很多時，股價反而上漲，這些人要買回來還，會把股價再推高，叫做軋空。"]))
    if d["qfii"]:
        now, first = d["qfii"][-1][1], d["qfii"][0][1]
        items.append(_row("外資持股", f"{now:.1f}%", f"{now - first:+.2f}", _tone(round(now - first, 2)), f'近 {len(d["qfii"])} 天的變化，單位是百分點', ["公司全部股票裡，外資手上有多少。比例高代表外資長期看好，但外資一起賣的時候壓力也比較大。"]))
    if d["tdcc"]:
        now = d["tdcc"][-1][1][0]
        gap = now - d["tdcc"][-2][1][0] if len(d["tdcc"]) > 1 else None
        items.append(_row("千張大戶", f"{now:.1f}%", "每週更新" if gap is None else f"{gap:+.2f}", "soft" if gap is None else _tone(round(gap, 2)), "持有 1,000 張以上的人，手上股票占多少" if gap is None else "和上週比，單位是百分點", ["集保公司每週公布一次。比例上升，代表股票往大戶手上集中。"]))
    if items:
        out += _card("散戶和大戶呢？", r["word"] if r else "", r["tone"] if r else "soft", (f'<p class="wbv-line">{r["text"]}</p>' if r else "") + f'<div class="wbv-rows">{"".join(items)}</div>')
    return top, out
