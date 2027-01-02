"""個股概況的「跟別檔比」：能力圖＋八項數字，點一項浮出那一項的圖表。

只排版和排名次；數字由 stock_pages.web_stock_compare 用和個股概況同一套資料準備好。
能力圖畫的是名次不是數字：同類裡贏過幾成的股票，越往外越好。
"""
from html import escape
import math
import re

import price_levels
import quarterly_financials

MAX_CODES = 4          # 舊連結 ?compare= 最多帶三檔，現在只用第一檔
POOL = 8               # 名次最多跟同類成交最多的幾檔比
MIN_GROUP, SMALL_GROUP, WIDE_GROUP = 3, 5, 30
GROUPS_SHOWN = 6
MINE = "mine"
DAYS = 20


def parse_codes(values, normalize):
    """「2330,2317」或空格、頓號分開的代號 → 不重複的代號，最多四檔。"""
    codes = []
    for part in re.split(r"[\s,，、+]+", " ".join(values)):
        code = normalize(part) if re.fullmatch(r"\d{4,6}[A-Za-z]?", part) else ""
        if code and code not in codes:
            codes.append(code)
    return codes[:MAX_CODES]


def pick_groups(segments, members):
    """可以拿來比的細分 [(id, 名稱)]：三檔以上；五到三十檔的先，範圍小的在前，太少或太大的排後面。"""
    sized = [(len(members(key)), key, name.replace("－", " ")) for key, name in segments]
    return [(key, name) for count, key, name in sorted(
        (row for row in sized if row[0] >= MIN_GROUP), key=lambda row: (not SMALL_GROUP <= row[0] <= WIDE_GROUP, row[0]))][:GROUPS_SHOWN]


def busiest(codes, rows, me, limit=POOL - 1):
    """同類裡最近一天成交金額最大的幾檔，不含自己。"""
    others = [code for code in codes if code != me and (rows.get(code) or {}).get("value")]
    return sorted(others, key=lambda code: -rows[code]["value"])[:limit]


# ───────────── 八項數字 ─────────────

def _change(rows, span):
    """最後一筆減 span 筆之前；筆數不夠就從最早那筆算，只有一筆是 None。"""
    rows = rows[-span - 1:]
    return (rows[-1][1] - rows[0][1], len(rows) - 1) if len(rows) > 1 else (None, 0)


def item(code, name, stock, pe, revenue, inst, quarters=(), tdcc=()):
    """一檔的八項。stock 是日線那包；revenue [(期別, 月營收, 年增%, 累計年增%)]；inst [(日期, 外資, 投信, 自營, 合計)]；
    quarters 是 FinancialStore.quarters()；tdcc [(YYYYMMDD, [千張大戶%, …])]。都由舊到新。"""
    stock = stock or {}
    close = stock.get("close")
    dated = [(str(day), value) for day, value in zip(stock.get("close_dates") or [""] * len(stock.get("closes") or []), stock.get("closes") or []) if value]
    closes = [value for _day, value in dated]
    support = stock.get("support")
    lots = sum(row[4] or 0 for row in inst) if inst else None
    months = [(str(row[0]), float(row[2])) for row in revenue or [] if row[2] is not None]
    gross = [(y, s, value) for y, s, value in ((y, s, quarterly_financials.margins(single)["gross"]) for y, s, single in quarters or []) if value is not None]
    for i in range(len(gross) - 1, 0, -1):  # 中間少一季時，只留缺口後面連續的
        if gross[i][0] * 4 + gross[i][1] - gross[i - 1][0] * 4 - gross[i - 1][1] != 1:
            gross = gross[i:]
            break
    holders = [(str(day), float(row[0])) for day, row in tdcc or []]
    big, weeks = _change(holders, 4)
    moves = [(day, (now / before - 1) * 100) for (_, before), (day, now) in zip(dated, dated[1:])][-60:]
    last_year = next((v for y, s, v in gross if gross and (y, s) == (gross[-1][0] - 1, gross[-1][1])), None)
    return {
        "code": code, "name": name, "close": close, "pct": stock.get("pct"), "support": support,
        "month": (close / closes[-DAYS - 1] - 1) * 100 if close and len(closes) > DAYS else None,
        "pe": pe or None,
        "yoy": months[-1][1] if months else None,
        "gross": gross[-1][2] if gross else None, "gross_before": last_year,
        "amount": lots * 1000 * close / 1e8 if lots is not None and close else None, "lots": lots,
        "big": big,
        "gap": (close - support) / close * 100 if close and support else None,
        "jump": sum(abs(v) for _, v in moves) / len(moves) if len(moves) >= DAYS else None,
        "dated": dated[-60:], "moves": moves, "months": months[-12:], "quarters": gross[-5:], "holders": holders[-5:], "weeks": weeks,
        "inst": [(str(row[0]), (row[4] or 0) * 1000 * close / 1e8) for row in inst or []] if close else [],
    }


def _signed(value, unit="%", digits=1):
    text = f"{value:+,.{digits}f}"
    return f"{text.lstrip('+-') if not float(text.replace(',', '')) else text}{unit}"


def _money(value):
    return _signed(value, " 億", 2 if abs(value) < 1 else 1)


# (鍵, 名稱, 能力圖上的字, 越大越好, 顯示, 有沒有紅綠, 贏的時候怎麼說 (正數, 負數))；最後一格 None 表示不拿來下結論
METRICS = (
    ("month", "漲跌", "漲得多", True, _signed, True, ("漲得多", "跌得少")),
    ("pe", "本益比", "便宜", False, lambda v: f"{v:,.1f}", False, ("比較便宜",) * 2),
    ("yoy", "營收成長", "營收成長", True, lambda v: _signed(v, digits=0 if abs(v) >= 100 else 1), True, ("營收成長快", "營收退得少")),
    ("gross", "毛利率", "毛利率高", True, lambda v: f"{v:.1f}%", False, ("毛利率高",) * 2),
    ("amount", "法人買賣", "法人買", True, _money, True, ("法人買得多", "法人賣得少")),
    ("big", "大戶持股", "大戶買", True, lambda v: _signed(v, digits=2), True, ("大戶買得多", "大戶賣得少")),
    ("gap", "離支撐", "離支撐近", False, lambda v: f"{v:.1f}%", False, None),
    ("jump", "平常一天跳", "跳得小", False, lambda v: f"{v:.1f}%", False, ("波動比較小",) * 2),
)


def standing(it, pool, key, more):
    """這一項在同類裡贏過幾成，0～1；一樣的算一半。自己沒資料或沒有別檔可比是 None。"""
    values = [other[key] for other in pool if other["code"] != it["code"] and other[key] is not None]
    if it[key] is None or not values:
        return None
    mine = it[key] if more else -it[key]
    values = values if more else [-value for value in values]
    return sum(1 if mine > value else .5 if mine == value else 0 for value in values) / len(values)


def verdict(a, b, pool):
    """一句話：兩檔各贏在哪裡，各挑名次差最多的兩項。"""
    wins = {a["code"]: [], b["code"]: []}
    for key, _name, _axis, more, _fmt, _tone_, words in METRICS:
        x, y = standing(a, pool, key, more), standing(b, pool, key, more)
        if words is None or x is None or y is None or x == y:
            continue
        top = a if x > y else b
        wins[top["code"]].append((abs(x - y), words[0 if top[key] > 0 else 1]))
    parts = []
    for it in (a, b):
        best = [word for _gap, word in sorted(wins[it["code"]], key=lambda row: -row[0])[:2]]
        if best:
            parts.append(f'{it["name"]}贏在{"、".join(best)}')
    return "；".join(parts) + "。" if parts else ""


# ───────────── 畫圖 ─────────────

W = 310


def _cls(name):
    return f' class="{name}"' if name else ""


def _text(x, y, text, anchor="middle", cls="", size=12):
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}"{_cls(cls)}>{escape(text)}</text>'


def _svg(height, body, width=W, cls=""):
    return f'<svg viewBox="0 0 {width} {height}"{_cls(cls)} aria-hidden="true">{body}</svg>'


def _points(pairs):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pairs)


def radar(a, b, pool):
    """兩檔疊在一起的能力圖；兩檔都沒資料的那一角不畫。"""
    axes = [(metric[2], standing(a, pool, metric[0], metric[3]), standing(b, pool, metric[0], metric[3])) for metric in METRICS]
    axes = [axis for axis in axes if axis[1] is not None or axis[2] is not None]
    if len(axes) < 3:
        return ""
    radius, cx, cy = 92, 179, 126

    def spot(i, r):
        angle = 2 * math.pi * i / len(axes)
        return cx + r * math.sin(angle), cy - r * math.cos(angle)

    body = "".join(f'<polygon class="vr-grid" points="{_points(spot(i, radius * part) for i in range(len(axes)))}"/>' for part in (1, .66, .33))
    body += "".join('<line class="vr-grid" x1="%d" y1="%d" x2="%.1f" y2="%.1f"/>' % (cx, cy, *spot(i, radius)) for i in range(len(axes)))
    for side, slot in (("b", 2), ("a", 1)):
        spots = [spot(i, radius * (.12 + .88 * (axis[slot] or 0))) for i, axis in enumerate(axes)]
        body += (f'<g class="vr-{side}"><polygon points="{_points(spots)}"/>'
                 + "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5"/>' for x, y in spots) + "</g>")
    for i, axis in enumerate(axes):
        x, y = spot(i, radius + 13)
        side = math.sin(2 * math.pi * i / len(axes))
        anchor = "middle" if abs(side) < .1 else "start" if side > 0 else "end"
        body += _text(x, y + (0 if y < cy - radius else 12 if y > cy + radius else 5), axis[0], anchor, "vr-name", 13)
    return _svg(252, body, 358, "vs-radar")


def _scale(values, top, bottom):
    low, high = min(values), max(values)
    return lambda value: (top + bottom) / 2 if high == low else top + (high - value) / (high - low) * (bottom - top)


def _lines(a, b, limit, label, fmt, zero=False, dots=True):
    """兩條線共用一個座標，同一期對同一個位置；a、b 是 [(期別, 數字)]，缺的那期直接連過去。label 把期別清單變成底下的字。"""
    periods = sorted({period for period, _value in [*a, *b]})[-limit:]
    series = [(side, [(periods.index(period), value) for period, value in rows if period in periods]) for side, rows in (("a", a), ("b", b))]
    series = [(side, rows) for side, rows in series if rows]
    if len(periods) < 2:
        return ""
    right, height = W - 62, 210
    y = _scale([v for _side, rows in series for _i, v in rows] + ([0] if zero else []), 16, height - 40)
    x = lambda i: 12 + i * (right - 12) / (len(periods) - 1)
    body = f'<line class="vc-base" x1="12" x2="{right}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>' if zero else ""
    ends = {}
    for side, rows in reversed(series):
        spots = [(x(i), y(value)) for i, value in rows]
        marks = spots if dots else spots[-1:]
        body += (f'<g class="vc-{side}"><polyline class="vc-line" pathLength="1" points="{_points(spots)}"/>'
                 + "".join(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.5"/>' for px, py in marks) + "</g>")
        ends[side] = [spots[-1][1], fmt(rows[-1][1])]
    if len(ends) == 2:  # 兩個數字太近就推開
        upper, lower = sorted(ends.values(), key=lambda end: end[0])
        push = max(0, 16 - (lower[0] - upper[0])) / 2
        upper[0] -= push
        lower[0] += push
    body += "".join(_text(right + 8, py + 4, text, "start", f"vc-t{side}", 13) for side, (py, text) in ends.items())
    body += "".join(_text(x(i), height - 10, text, "start" if i == 0 else "middle") for i, text in enumerate(label(periods)) if text)
    return _svg(height, body)


def _day(text):
    digits = re.sub(r"\D", "", text)
    return f"{int(digits[4:6])}/{int(digits[6:8])}" if len(digits) >= 8 else ""


def _month(period):
    digits = re.sub(r"\D", "", period)
    return f"{int(digits[-2:])}月" if len(digits) >= 5 else ""


def _every(texts, step):
    """從最後一個往回，每隔幾個留一個字。"""
    return [text if (len(texts) - 1 - i) % step == 0 else "" for i, text in enumerate(texts)]


def _two(a, b, draw):
    parts = [(side, it, draw(side, it)) for side, it in (("a", a), ("b", b))]
    return "".join(f'<p class="vc-who vc-t{side}">{escape(it["name"])}</p>{svg or NO_DATA}' for side, it, svg in parts) if any(p[2] for p in parts) else ""


def _bars(values, labels, top):
    """上紅下綠的小柱。"""
    height, middle, step = 104, 43, W / len(values)
    body = f'<line class="vc-base solid" x1="0" x2="{W}" y1="{middle}" y2="{middle}"/>'
    for i, value in enumerate(values):
        size = max(1, abs(value) / top * 40) if top else 1
        body += (f'<rect class="vc-bar {"up" if value > 0 else "down"}" x="{i * step + step * .17:.1f}" width="{step * .66:.1f}" '
                 f'y="{middle - size if value > 0 else middle:.1f}" height="{size:.1f}" rx="2"/>')
    body += "".join(_text(min(max(i * step + step / 2, 14), W - 14), height - 5, text, size=11) for i, text in enumerate(labels) if text)
    return _svg(height, body)


def _support(side, it):
    closes = [value for _day_, value in it["dated"]]
    if len(closes) < 2 or not it["support"]:
        return ""
    height, right, y = 104, W - 66, _scale(closes + [it["support"]], 8, 92)
    spots = [(i * right / (len(closes) - 1), y(value)) for i, value in enumerate(closes)]
    here, floor = spots[-1][1], y(it["support"])
    return _svg(height, f'<line class="vc-base ink" x1="0" x2="{right}" y1="{floor:.1f}" y2="{floor:.1f}"/><g class="vc-{side}">'
                f'<polyline class="vc-line" pathLength="1" points="{_points(spots)}"/><circle cx="{right}" cy="{here:.1f}" r="4"/></g>'
                + _text(right + 8, min(here + 4, floor - 11), price_levels.text(closes[-1]), "start", f"vc-t{side}", 13)
                + _text(right + 8, floor + 5, f'支撐 {price_levels.text(it["support"])}', "start", size=11.5))


def _pe_bars(a, b, pool):
    known = sorted((it for it in pool if it["pe"]), key=lambda it: it["pe"])
    if not known:
        return ""
    step, top, body = W / len(known), known[-1]["pe"], ""
    wide = min(step - 10, 46)
    for i, it in enumerate(known):
        side = "a" if it["code"] == a["code"] else "b" if it["code"] == b["code"] else ""
        x, size = i * step + step / 2, it["pe"] / top * 140
        name = it["name"].replace("-KY", "")
        body += (f'<rect class="vc-pe {side}" x="{x - wide / 2:.1f}" y="{170 - size:.1f}" width="{wide:.1f}" height="{size:.1f}" rx="5"/>'
                 + _text(x, 162 - size, f'{it["pe"]:,.1f}' if it["pe"] < 1000 else f'{it["pe"]:,.0f}', cls="vc-num", size=12.5)
                 + _text(x, 188, name[:3] if len(known) > 6 else name[:4], cls=f"vc-t{side}" if side else "", size=11 if len(known) > 6 else 12))
    return _svg(200, body)


NO_DATA = '<p class="vc-none">目前沒有資料</p>'


def _hint(key, a, b):
    """每項名稱下面那行小字。"""
    days = max(len(a["inst"]), len(b["inst"]))
    weeks = max(a["weeks"], b["weeks"])
    month = next((_month(it["months"][-1][0]) for it in (a, b) if it["months"]), "")
    quarter = next((f'第{"一二三四"[it["quarters"][-1][1] - 1]}季' for it in (a, b) if it["quarters"]), "")
    return {"month": f"近 {DAYS} 天", "pe": "越低越便宜", "yoy": f"{month}比去年" if month else "和去年同月比", "gross": quarter or "最近一季",
            "amount": f"近 {days} 天" if days else "", "big": f"近 {weeks} 週" if weeks else "", "gap": "跌多少會碰到", "jump": "平均漲跌幅"}[key]


def chart(key, a, b, pool):
    """(標題, 圖, 一句說明)"""
    if key == "month":
        moved = [[(day, (value / rows[0][1] - 1) * 100) for day, value in rows] for rows in (it["dated"][-DAYS - 1:] for it in (a, b))]
        return (f"近 {DAYS} 天漲跌", _lines(*moved, DAYS + 1, lambda days: _every([_day(day) for day in days], 5), _signed, True, False),
                f"兩檔都從 {DAYS} 天前的價格算起，虛線是起點。")
    if key == "pe":
        without = [it["name"] for it in pool if not it["pe"]]
        return ("本益比", _pe_bars(a, b, pool), "由便宜排到貴。" + (f'{"、".join(without)}沒有本益比 (多半是虧錢)，不列。' if without else ""))
    if key == "yoy":
        return ("營收年增率，近 12 個月", _lines(a["months"], b["months"], 12, lambda months: _every([_month(period) for period in months], 3), METRICS[2][4], True, False),
                "每個月和去年同月比，虛線是持平。")
    if key == "gross":
        before = "、".join(f'{it["name"]} {it["gross_before"]:.1f}%' for it in (a, b) if it["gross_before"] is not None)
        rates = [[((y, s), value) for y, s, value in it["quarters"]] for it in (a, b)]
        return ("每季毛利率", _lines(*rates, 5, lambda periods: [f"Q{s}" for _y, s in periods], METRICS[3][4]),
                "賣 100 元的貨，扣掉成本剩多少。" + (f"去年同季：{before}。" if before else ""))
    if key == "amount":
        return ("法人每天買賣", _two(a, b, lambda _side, it: _bars([v for _d, v in it["inst"]], _every([_day(d) for d, _v in it["inst"]], 3), max(abs(v) for _d, v in it["inst"])) if it["inst"] else ""),
                "紅色是買、綠色是賣。兩張圖的高低各自算，不能互相比。")
    if key == "big":
        return ("大戶持股比例", _lines(a["holders"], b["holders"], 5, lambda weeks: [_day(day) for day in weeks], lambda v: f"{v:.1f}%"),
                "持有千張以上的大戶合計占多少，每週更新。")
    if key == "gap":
        return ("離支撐多遠", _two(a, b, _support), "虛線是支撐，和個股頁同一個價位。")
    top = max((abs(v) for it in (a, b) for _d, v in it["moves"][-DAYS:]), default=0)
    big = "、".join(f'{it["name"]} {sum(abs(v) >= 5 for _d, v in it["moves"])} 天' for it in (a, b) if it["moves"])
    return (f"每天漲跌，近 {DAYS} 天", _two(a, b, lambda _side, it: _bars([v for _d, v in it["moves"][-DAYS:]], _every([_day(d) for d, _v in it["moves"][-DAYS:]], 5), top) if it["moves"] else ""),
            f"近 60 天裡，一天漲跌超過 5% 的有：{big}。" if big else "")


# ───────────── 卡片 ─────────────

def _value(it, metric):
    value = it[metric[0]]
    if value is None:
        return "<b>—</b>"
    text = metric[4](value)
    moved = metric[5] and any(c in "123456789" for c in text)
    tone = ' class="up"' if moved and value > 0 else ' class="down"' if moved else ""
    return f"<b{tone}>{text}</b>"


def rows(a, b):
    """第一列寫左右各是哪一檔，往下捲會停在頁首下面。"""
    return (f'<div class="vs-top" data-vs-top><b class="vc-ta">{escape(a["name"])}</b><b class="vc-tb">{escape(b["name"])}</b></div>') + "".join(
        f'<button type="button" class="vs-row" data-vs-chart="{i}">{_value(a, metric)}<span>{metric[1]}<small>{_hint(metric[0], a, b)}</small></span>{_value(b, metric)}<i></i></button>'
        for i, metric in enumerate(METRICS))


def dialog(a, b, pool):
    slides = ""
    for metric in METRICS:
        title, svg, note = chart(metric[0], a, b, pool)
        slides += (f'<section aria-label="{title}"><h4>{title}</h4><p class="vc-two"><span class="vc-ta">{escape(a["name"])} {_plain(a, metric)}</span>'
                   f'<span class="vc-tb">{escape(b["name"])} {_plain(b, metric)}</span></p><div class="vc-box">{svg or NO_DATA}</div><p class="vc-note">{escape(note)}</p></section>')
    return (f'<dialog class="vs-pop" data-vs-pop data-stay aria-label="比較圖表"><button type="button" class="vc-x" data-vs-shut aria-label="關閉">✕</button>'
            f'<div class="vc-slide" data-vs-slide data-no-swipe tabindex="0">{slides}</div><div class="vc-nav"><button type="button" data-vs-step="-1" aria-label="上一項">‹</button>'
            f'<span>{"<i></i>" * len(METRICS)}</span><button type="button" data-vs-step="1" aria-label="下一項">›</button></div></dialog>')


def _plain(it, metric):
    return f'<b>{"—" if it[metric[0]] is None else metric[4](it[metric[0]])}</b>'


def _chips(kind, items, current):
    return "".join(f'<button type="button" data-vs-{kind}="{escape(key)}"{" aria-pressed=true" if key == current else ""}>{escape(name)}</button>' for key, name in items)


def card(me, other, pool, groups, group, choices, message=""):
    """me、other 是 item()；pool 是拿來排名次的那幾檔 (含這兩檔)；groups／choices 是 [(鍵, 名稱)]。"""
    tail = f' data-vs-group="{escape(group)}" data-vs-with="{escape(other["code"]) if other else ""}"'
    body = ""
    if other:
        who = lambda it, side, name: f'<div class="vc-t{side}"><strong>{name}</strong><small>{escape(it["code"])}</small></div>'
        other_name = f'<a href="/web/stock-analysis?code={escape(other["code"])}" data-app-nav="1">{escape(other["name"])}</a>'
        say, plot = verdict(me, other, pool), radar(me, other, pool)
        body = (f'<div class="vs-who">{who(me, "a", escape(me["name"]))}{who(other, "b", other_name)}</div>{plot}'
                + (f'<p class="vs-say">{escape(say)}</p>' if say else "")
                + (f'<p class="vs-note">越往外越好，用這 {len(pool)} 檔的名次畫。</p>' if plot else ""))
    picks = (f'<div class="vs-chips vs-groups" role="group" aria-label="跟哪一類比">{_chips("pick-group", groups, group)}</div>' if len(groups) > 1 else "")
    picks += (f'<div class="vs-chips" role="group" aria-label="換對手">{_chips("add", choices, other["code"] if other else "")}</div>' if choices else "")
    form = ('<form class="vs-form" data-vs-form data-no-inplace><input name="q" aria-label="要比的股票代號或名稱" placeholder="自己輸入代號或名稱" autocomplete="off" enterkeyhint="go">'
            '<button type="submit">比這檔</button></form>')
    note = f'<p class="vs-msg" role="status">{escape(message)}</p>' if message else ""
    return (f'<div{tail}><div class="vs-h"><h3>跟別檔比</h3><button type="button" data-vs-close aria-label="關閉">✕</button></div>'
            f'{body}{note}{picks}{form}'
            + (f'<div class="vs-rows">{rows(me, other)}</div><p class="vs-note">點任何一項看圖表。</p>{dialog(me, other, pool)}' if other else "") + "</div>")


CSS = """
#sp-detail .sp-acts{display:flex;gap:8px}
#stockbot-app #sp-detail#sp-detail .sp-vs-open{appearance:none;min-height:0!important;margin:0!important;padding:8px 14px!important;border:0!important;border-radius:999px!important;background:var(--st-surface,#fff)!important;box-shadow:0 1px 3px rgba(16,40,64,.08)!important;font:inherit;font-size:14px!important;font-weight:700!important;color:var(--st-accent,#1F5A85)!important;-webkit-text-fill-color:currentColor!important}
#stockbot-app #sp-detail#sp-detail .sp-vs-open[aria-expanded=true]{background:var(--st-soft,#EEF2F5)!important}
#sp-detail .sp-vs{--vs-a:var(--st-accent,#1F5A85);--vs-b:#DD8A1E;--vs-tb:#B0650A}
:is([data-ui-theme=night],[data-ui-theme=neon]) #sp-detail .sp-vs{--vs-tb:#F0A846}
#sp-detail .sp-vs[hidden]{display:none}
#sp-detail .sp-vs{padding:14px}
#sp-detail .sp-vs.is-busy>div{opacity:.5;pointer-events:none}
#sp-detail .vs-h{display:flex;align-items:center;justify-content:space-between}
#sp-detail .vs-h h3{margin:0;font-size:16px!important;font-weight:700!important;color:var(--ink)!important}
#stockbot-app #sp-detail#sp-detail .vs-h button{appearance:none;display:inline-grid;place-items:center;width:44px;height:44px;min-width:0!important;min-height:0!important;margin:-6px -8px -6px 0!important;padding:0!important;border:0!important;border-radius:50%!important;background:none!important;box-shadow:none!important;font-size:14px!important;color:var(--faint)!important;-webkit-text-fill-color:currentColor!important}
#sp-detail .vs-who{display:flex;justify-content:space-between;margin:8px 0 2px}
#sp-detail .vs-who strong{font-size:17px!important;font-weight:700!important;color:inherit!important}
#sp-detail .vs-who strong::before{content:"";display:inline-block;width:10px;height:10px;margin-right:6px;border-radius:50%;background:var(--vs-a)}
#sp-detail .vs-who .vc-tb strong::before{background:var(--vs-b)}
#sp-detail .vs-who a{color:inherit!important;text-decoration:none}
#sp-detail .vs-who small{margin-left:5px;font-size:12px!important;color:var(--soft)!important}
#sp-detail .vc-ta{color:var(--vs-a)!important}#sp-detail .vc-tb{color:var(--vs-tb)!important}
#sp-detail .vs-radar{display:block;width:100%;height:auto;overflow:visible}
#sp-detail .vr-grid{fill:none;stroke:var(--line);stroke-width:1}#sp-detail .vr-grid:first-child{fill:var(--tint)}
#sp-detail .vr-a polygon{fill:var(--vs-a);fill-opacity:.2;stroke:var(--vs-a)}#sp-detail .vr-b polygon{fill:var(--vs-b);fill-opacity:.2;stroke:var(--vs-b)}
#sp-detail :is(.vr-a,.vr-b) polygon{stroke-width:2.5;stroke-linejoin:round}#sp-detail :is(.vr-a,.vc-a) circle{fill:var(--vs-a)}#sp-detail :is(.vr-b,.vc-b) circle{fill:var(--vs-b)}
#sp-detail .vr-name{fill:var(--ink);font-weight:700}
#sp-detail .vs-say{margin:6px 0 0;font-size:15px!important;font-weight:700!important;line-height:1.6;color:var(--ink)!important}
#sp-detail :is(.vs-note,.vs-msg){margin:8px 0 0;font-size:12px!important;line-height:1.55;color:var(--soft)!important}
#sp-detail .vs-msg{color:var(--st-warn,#B25E00)!important}
#sp-detail .vs-chips{display:flex;gap:8px;margin:10px -14px 0;padding:0 14px 2px;overflow-x:auto;scrollbar-width:none}
#stockbot-app #sp-detail#sp-detail .vs-chips button{flex:none;width:auto!important;min-height:40px!important;margin:0!important;padding:0 13px!important;border:0!important;border-radius:999px!important;background:var(--tint)!important;box-shadow:none!important;font-size:14px!important;font-weight:600!important;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important}
#stockbot-app #sp-detail#sp-detail .vs-chips button[aria-pressed=true]{background:var(--vs-tb)!important;color:var(--st-surface,#fff)!important}
#stockbot-app #sp-detail#sp-detail .vs-groups button[aria-pressed=true]{background:var(--vs-a)!important}
#stockbot-app #sp-detail#sp-detail .vs-groups button{display:block;max-width:230px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#sp-detail .vs-form{display:flex;gap:8px;margin:10px 0 0}
#stockbot-app #sp-detail#sp-detail .vs-form input{flex:1;min-width:0;height:44px!important;margin:0!important;padding:0 14px!important;border:1px solid var(--line)!important;border-radius:12px!important;background:var(--st-surface,#fff)!important;box-shadow:none!important;font-size:16px!important;color:var(--ink)!important}
#stockbot-app #sp-detail#sp-detail .vs-form button{flex:none;width:auto!important;height:44px;min-height:0!important;margin:0!important;padding:0 16px!important;border:0!important;border-radius:12px!important;background:var(--navy)!important;box-shadow:none!important;font-size:15px!important;font-weight:700!important;color:var(--st-surface,#fff)!important;-webkit-text-fill-color:currentColor!important}
#sp-detail .vs-rows{margin-top:12px}
#sp-detail .vs-top{position:sticky;z-index:4;top:calc(72px + env(safe-area-inset-top,0px));display:flex;justify-content:space-between;gap:16px;margin:0 -12px;padding:10px 22px 10px 12px;background:var(--sp-solid)}
#sp-detail .vs-top.is-stuck{box-shadow:0 10px 16px -14px rgba(16,40,64,.45)}
#sp-detail .vs-top b{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:16px!important;font-weight:700!important}
#sp-detail .vs-top b::before{content:"";display:inline-block;width:10px;height:10px;margin-right:6px;border-radius:50%;background:var(--vs-a)}#sp-detail .vs-top .vc-tb::before{background:var(--vs-b)}
html[data-vs-stuck] body#stockbot-app #stockbot-shell#stockbot-shell>.wrap>.app-header::after{display:none!important}
#stockbot-app #sp-detail#sp-detail .vs-row{appearance:none;display:grid;grid-template-columns:1fr 1.1fr 1fr 10px;align-items:center;width:100%!important;min-height:56px!important;margin:0!important;padding:8px 0!important;border:0!important;border-top:1px solid var(--tint)!important;border-radius:0!important;background:none!important;box-shadow:none!important;font:inherit;text-align:left!important;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important;touch-action:manipulation}
#sp-detail .vs-row b{font-size:16px!important;font-weight:700!important;white-space:nowrap;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important}
#sp-detail .vs-row b.up{color:var(--up)!important}#sp-detail .vs-row b.down{color:var(--down)!important}
#sp-detail .vs-row b:nth-of-type(2){text-align:right}
#sp-detail .vs-row span{text-align:center;font-size:14px!important;font-weight:700!important;color:var(--ink)!important}
#sp-detail .vs-row small{display:block;font-size:12px!important;font-weight:400!important;color:var(--soft)!important}
#sp-detail .vs-row i{justify-self:end;width:6px;height:6px;border:solid var(--faint);border-width:1.6px 1.6px 0 0;transform:rotate(45deg)}
#stockbot-app #sp-detail#sp-detail .vs-pop{position:fixed;inset:0;width:min(358px,calc(100vw - 32px))!important;max-width:none;height:fit-content;max-height:calc(100dvh - 32px);margin:auto!important;padding:0!important;overflow:hidden auto;border:0!important;border-radius:22px!important;background:var(--st-surface,#fff)!important;box-shadow:0 24px 60px rgba(12,34,52,.35)!important;color:var(--ink)!important}
#stockbot-app #sp-detail#sp-detail .vs-pop:not([open]){display:none}
#sp-detail .vs-pop::backdrop{background:rgba(14,26,38,.62);-webkit-backdrop-filter:blur(7px);backdrop-filter:blur(7px)}
html[data-vs-open]{overflow:hidden}
#stockbot-app #sp-detail#sp-detail .vs-pop button{appearance:none;display:grid;place-items:center;width:44px!important;height:44px;min-height:0!important;margin:0!important;padding:0!important;border:0!important;border-radius:50%!important;background:none!important;box-shadow:none!important;color:var(--vs-a)!important;-webkit-text-fill-color:currentColor!important;font-size:22px!important}
#stockbot-app #sp-detail#sp-detail .vs-pop .vc-x{position:absolute;z-index:1;top:8px;right:8px;font-size:16px!important;color:var(--soft)!important}
#sp-detail .vc-slide{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none;overscroll-behavior:contain;outline-offset:-3px}#sp-detail .vc-slide::-webkit-scrollbar{display:none}
#sp-detail .vc-slide>section{flex:0 0 100%;min-width:0;padding:20px 20px 6px;scroll-snap-align:center;scroll-snap-stop:always}
#sp-detail .vc-slide h4{margin:0;padding-right:40px;font-size:18px!important;font-weight:700!important;color:var(--ink)!important}
#sp-detail .vc-two{display:flex;flex-wrap:wrap;gap:2px 18px;margin:8px 0 10px;font-size:14px!important;font-weight:700!important}
#sp-detail .vc-two b{margin-left:3px;font-size:18px!important;color:inherit!important;white-space:nowrap}
#sp-detail .vc-box{display:flex;flex-direction:column;justify-content:center;min-height:254px}
#sp-detail .vc-box svg{display:block;width:100%;height:auto;overflow:visible}
#sp-detail .vc-box text{fill:var(--soft)}#sp-detail .vc-box :is(.vc-ta,.vc-tb,.vc-num){font-weight:700}
#sp-detail .vc-box .vc-ta{fill:var(--vs-a)}#sp-detail .vc-box .vc-tb{fill:var(--vs-tb)}#sp-detail .vc-box .vc-num{fill:var(--ink)}
#sp-detail .vc-line{fill:none;stroke-width:2.6;stroke-linejoin:round;stroke-linecap:round}#sp-detail .vc-a .vc-line{stroke:var(--vs-a)}#sp-detail .vc-b .vc-line{stroke:var(--vs-b)}
#sp-detail .vc-base{stroke:var(--faint);stroke-dasharray:3 3}#sp-detail .vc-base.solid{stroke:var(--line);stroke-dasharray:none}#sp-detail .vc-base.ink{stroke:var(--ink);stroke-dasharray:4 4}
#sp-detail .vc-bar.up{fill:var(--up)}#sp-detail .vc-bar.down{fill:var(--down)}
#sp-detail .vc-pe{fill:var(--faint);opacity:.45}#sp-detail .vc-pe.a{fill:var(--vs-a);opacity:1}#sp-detail .vc-pe.b{fill:var(--vs-b);opacity:1}
#sp-detail .vc-who{margin:4px 0 2px;font-size:12px!important;font-weight:700!important}
#sp-detail .vc-none{margin:0;padding:20px 0;text-align:center;font-size:14px!important;color:var(--soft)!important}
#sp-detail .vc-note{min-height:42px;margin:8px 0 0;font-size:13px!important;line-height:1.55;color:var(--soft)!important}
#sp-detail .vc-nav{display:flex;align-items:center;justify-content:space-between;padding:0 8px 8px}
#sp-detail .vc-nav button:disabled{opacity:.25}
#sp-detail .vc-nav span{display:flex;gap:7px}#sp-detail .vc-nav i{width:7px;height:7px;border-radius:5px;background:var(--faint);opacity:.45;transition:width .2s}#sp-detail .vc-nav i.on{width:18px;background:var(--vs-a);opacity:1}
@media(prefers-reduced-motion:no-preference){
#sp-detail .vs-pop[open]{animation:vs-in .28s cubic-bezier(.22,.8,.26,1)}#sp-detail .vs-pop[open]::backdrop{animation:vs-fade .28s}
#sp-detail :is(.vr-a,.vr-b){transform-origin:179px 126px;animation:vs-grow .42s cubic-bezier(.22,.8,.26,1)}#sp-detail .vr-a{animation-delay:.08s;animation-fill-mode:backwards}
#sp-detail .vc-slide .on .vc-line{stroke-dasharray:1;animation:vs-draw .7s ease-out}#sp-detail .vc-slide .on :is(.vc-bar,.vc-pe){animation:vs-fade .42s}
@keyframes vs-in{from{opacity:0;transform:scale(.92)}}@keyframes vs-fade{from{opacity:0}}@keyframes vs-grow{from{opacity:0;transform:scale(.2)}}@keyframes vs-draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}}
"""

BUTTON = '<button type="button" class="sp-vs-open" data-vs-open aria-expanded="false" aria-controls="sp-vs">跟別檔比</button>'
BOX = '<section class="wbk-card sp-vs" id="sp-vs" data-vs hidden></section>'

SCRIPT = """<script>(function(){
  var root=document.getElementById('sp-detail'),box=root&&root.querySelector('[data-vs]');if(!box||box.dataset.ready)return;box.dataset.ready='1';
  var button=root.querySelector('[data-vs-open]'),turn=0,at=-1;
  function now(key){var card=box.querySelector('[data-vs-with]');return card?card.dataset[key]:''}
  function show(open){
    button.setAttribute('aria-expanded',String(open));
    if(window.StockBotMotion){box.hidden=open;window.StockBotMotion.reveal(box,open)}else box.hidden=!open;
  }
  function load(code,group,query){
    var mine=++turn;box.classList.add('is-busy');
    if(!box.firstElementChild)box.innerHTML='<div class="sp-wait">讀取中…</div>';
    return fetch('/web/api/stock-compare?'+new URLSearchParams({code:root.dataset.code,with:code||'',group:group||'',q:query||''}),{credentials:'same-origin'})
      .then(function(r){if(!r.ok)throw 0;return r.text()})
      .then(function(html){if(mine!==turn)return;
        var old=[].map.call(box.querySelectorAll('.vs-chips'),function(row){return row.scrollLeft}),same=group===now('vsGroup');
        box.innerHTML=html;wire();watch();
        box.querySelectorAll('.vs-chips').forEach(function(row,i){if(same||row.classList.contains('vs-groups'))row.scrollLeft=old[i]||0})})
      .catch(function(){
        if(mine!==turn)return;
        if(box.querySelector('.sp-wait'))box.innerHTML='<div class="sp-wait">暫時讀不到，關起來再點一次。</div>';
        else{var card=box.firstElementChild,p=box.querySelector('.vs-msg')||card.insertBefore(document.createElement('p'),box.querySelector('.vs-chips,.vs-form'));p.className='vs-msg';p.textContent='沒有讀到，再試一次。'}
      }).then(function(){if(mine!==turn)return;box.classList.remove('is-busy');
        var form=box.querySelector('[data-vs-form]');if(form){delete form.dataset.submitted;form.querySelector('button').disabled=false}});
  }
  /* 股名列停在頁首下面時，頁首那層淡霧要收掉，不然會蓋住股名 */
  var eye;
  function stuck(head,on){if(head)head.classList.toggle('is-stuck',on);document.documentElement.toggleAttribute('data-vs-stuck',on)}
  function watch(){
    var head=box.querySelector('[data-vs-top]');if(eye)eye.disconnect();stuck(head,false);if(!head||!window.IntersectionObserver)return;
    var top=parseFloat(getComputedStyle(head).top)||0;
    eye=new IntersectionObserver(function(seen){var r=seen[seen.length-1];if(!root.isConnected){eye.disconnect();stuck(null,false);return}
      stuck(head,r.intersectionRatio>0&&r.intersectionRatio<1&&r.boundingClientRect.top<=top+1)},{rootMargin:-(top+1)+'px 0px 0px 0px',threshold:[0,1]});
    eye.observe(head);
  }
  function pop(){return box.querySelector('[data-vs-pop]')}
  function shut(){var box_=pop();if(window.StockBotMotion&&window.StockBotMotion.close)window.StockBotMotion.close(box_);else box_.close()}
  function slide(){return box.querySelector('[data-vs-slide]')}
  function mark(){
    var line=slide(),last=line.children.length-1,i=Math.max(0,Math.min(last,Math.round(line.scrollLeft/(line.clientWidth||1))));
    if(i===at)return;at=i;
    [].forEach.call(line.children,function(page,k){page.classList.toggle('on',k===i)});
    pop().querySelectorAll('.vc-nav i').forEach(function(dot,k){dot.classList.toggle('on',k===i)});
    pop().querySelector('[data-vs-step="-1"]').disabled=i===0;pop().querySelector('[data-vs-step="1"]').disabled=i===last;
  }
  function go(i,how){var line=slide();line.scrollTo({left:i*line.clientWidth,behavior:how||'smooth'})}
  function wire(){
    var dialog=pop();if(!dialog)return;
    slide().addEventListener('scroll',mark,{passive:true});
    dialog.addEventListener('click',function(e){if(e.target===dialog)shut()});
    dialog.addEventListener('close',function(){document.documentElement.removeAttribute('data-vs-open')});
    dialog.addEventListener('keydown',function(e){var step=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;if(step){e.preventDefault();go(Math.max(0,at+step))}});
  }
  button.addEventListener('click',function(){
    var open=button.getAttribute('aria-expanded')!=='true';
    if(open&&!box.querySelector('[data-vs-with]'))load();
    show(open);
  });
  box.addEventListener('click',function(e){
    var hit=e.target.closest('[data-vs-add],[data-vs-pick-group],[data-vs-close],[data-vs-chart],[data-vs-shut],[data-vs-step]');if(!hit)return;
    var d=hit.dataset;
    if('vsClose' in d)show(false);
    else if('vsShut' in d)shut();
    else if(d.vsStep)go(at+Number(d.vsStep));
    else if(d.vsChart){pop().showModal();document.documentElement.setAttribute('data-vs-open','');at=-1;go(Number(d.vsChart),'instant');mark()}
    else if(d.vsAdd){if(d.vsAdd!==now('vsWith'))load(d.vsAdd,now('vsGroup'))}
    else if(d.vsPickGroup!==now('vsGroup'))load('',d.vsPickGroup);
  });
  box.addEventListener('submit',function(e){
    e.preventDefault();e.stopPropagation();
    var field=e.target.elements.q;if(field.value.trim())load(now('vsWith'),now('vsGroup'),field.value.trim());
  });
  var asked=new URLSearchParams(location.search).get('compare');
  if(asked){load(asked.split(',')[0]);show(true)}
})();</script>"""
