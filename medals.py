"""成就勳章：用自己的收盤紀錄、買賣紀錄和排行榜名次，判斷哪些勳章已經達標。

只做計算和版面，不連網、不碰資料庫；資料由 main 傳進來。每次都從頭重算，
所以紀錄改了，勳章會跟著改，不會留下不該有的。資料不夠就寫還缺什麼，不推估。
"""
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
from html import escape
import json

GROUPS = (
    ("抱得住", ("hold100", "hold365", "comeback")),
    ("贏大盤", ("beat1", "beat3", "dodge", "beat5d", "quarter", "top1")),
    ("賣得好", ("win1", "sell30", "sell100", "win7", "cutloss", "pocket")),
    ("衝上去", ("red5", "up3", "month10", "paper", "million", "steady")),
)
# 代號: (名稱, 條件, 金屬, 底色, 點綴色)。圖在 static/medals/，做法見 scripts/medals_art/。
MEDALS = {
    "hold100": ("抱得住", "同一檔股票抱滿 100 天", "gold", "#0d4a8f", "#5cc3ff"),
    "hold365": ("抱滿一年", "同一檔股票抱滿 365 天", "iris", "#0b5b45", "#7ee08a"),
    "comeback": ("跌下去又爬回來", "從高點跌超過一成，後來又創新高", "rose", "#7a1f3d", "#ff9a3d"),
    "beat1": ("打敗大盤", "一整個月的報酬贏過大盤", "silver", "#a3142b", "#ffd166"),
    "beat3": ("連贏三個月", "連續三個月都贏過大盤", "iris", "#3b1a78", "#ff7ac8"),
    "dodge": ("躲過大跌", "大盤一天跌 3% 以上，你跌不到 1%", "silver", "#123a63", "#ff4d5e"),
    "beat5d": ("連五天贏大盤", "連續 5 個交易日都贏過大盤", "gold", "#1b2a6b", "#ffe45c"),
    "quarter": ("一季大勝", "一整季贏大盤 10 個百分點以上", "gold", "#0f5a4a", "#ff5a4d"),
    "top1": ("月榜第一", "月底結算時排第一名，至少 3 人參加", "iris", "#5a1146", "#4fd6ff"),
    "win1": ("第一次賺錢賣出", "賣掉一檔賺錢的股票", "rose", "#1c5c3f", "#9be85b"),
    "sell30": ("賺三成才賣", "一次賣出賺 30% 以上", "gold", "#20305c", "#e8283f"),
    "sell100": ("賣在翻倍", "一次賣出賺 100% 以上", "iris", "#7a1010", "#ffb52e"),
    "win7": ("十戰七勝", "連續 10 次賣出，至少 7 次賺錢", "silver", "#23314f", "#ff5470"),
    "cutloss": ("小賠就走", "賠不到一成就賣掉，累計 5 次", "silver", "#3d2468", "#ffcf4d"),
    "pocket": ("落袋十萬", "賣出的損益加起來賺到 10 萬元", "gold", "#6b2412", "#ffd75a"),
    "red5": ("連紅五天", "持股連續 5 個交易日上漲", "gold", "#5c1020", "#ff5a1f"),
    "up3": ("一天漲 3%", "整包持股一天漲 3% 以上", "silver", "#15226b", "#ff4538"),
    "month10": ("一個月賺一成", "一整個月的報酬超過 10%", "rose", "#1d2f4f", "#ff3b4e"),
    "paper": ("帳面賺十萬", "還沒賣的持股，連兩天收盤都賺超過 10 萬元", "silver", "#1a1f4a", "#58d3ff"),
    "million": ("第一桶金", "持股市值連兩天收盤都超過 100 萬元", "gold", "#12406b", "#ff5a5f"),
    "steady": ("穩如山", "一整個月裡，從高點最多只跌 3%", "gold", "#154a5c", "#bfeaff"),
}
# 會一步一步累積的；靠某一天運氣的不拿來說「最接近」。
STEADY = {"hold100", "hold365", "beat3", "cutloss", "pocket", "paper", "million"}
SEEN_KEY = "medals-seen:"
ASSET = "1"


def scope(uid):
    return sha256(f"stockbot-medals:{uid}".encode()).hexdigest()[:24]


def _weekday(day):
    return day.weekday() < 5


def _next_open(day, is_open):
    for _ in range(20):
        day += timedelta(days=1)
        if is_open(day):
            return day
    return None


def _month_after(first):
    return date(first.year + first.month // 12, first.month % 12 + 1, 1)


def _growth(before, after):
    return ((1 + after / 100) / (1 + before / 100) - 1) * 100


def daily_moves(segments, index, is_open):
    """相鄰兩個交易日的 (日期, 我的漲跌, 大盤漲跌, 是否接得上前一筆)；中間缺一天就不算那筆。"""
    moves, last = [], None
    for segment in segments:
        for (d0, v0), (d1, v1) in zip(segment, segment[1:]):
            if v0 <= -99 or _next_open(d0, is_open) != d1:
                continue
            a, b = index.get(d0), index.get(d1)
            moves.append((d1, _growth(v0, v1), (b / a - 1) * 100 if a and b else None, last == d0))
            last = d1
    return moves


def period_return(segments, index, first, end, is_open):
    """[first, end) 這段的 (結束日, 我的報酬, 大盤報酬, 最大回檔)。

    要有前一個交易日的收盤當起點、也要有最後一個交易日的收盤，少一頭就回 None。
    """
    last = end - timedelta(days=1)
    while not is_open(last) and last >= first:
        last -= timedelta(days=1)
    base = first - timedelta(days=1)
    while not is_open(base) and (first - base).days < 20:
        base -= timedelta(days=1)
    for segment in segments:
        points = [(d, v) for d, v in segment if base <= d <= last]
        if len(points) < 2 or points[0][0] != base or points[-1][0] != last or points[0][1] <= -99:
            continue
        peak, fall = points[0][1], 0.0
        for _, value in points:
            peak = max(peak, value)
            fall = min(fall, _growth(peak, value))
        a, b = index.get(base), index.get(last)
        return last, _growth(points[0][1], points[-1][1]), (b / a - 1) * 100 if a and b else None, fall
    return None


def _sales(trades):
    """同一天賣同一檔算一次 (分批買進的會拆成好幾筆)。回 [(日期, 代號, 損益, %)]，由舊到新。"""
    grouped, order = {}, []
    for trade in reversed(trades):  # 進來是新到舊
        if not trade.get("sold_on"):
            continue
        key = (trade["sold_on"], str(trade["code"]).strip())
        if key not in grouped:
            grouped[key] = [0.0, 0.0, True]
            order.append(key)
        row = grouped[key]
        if trade.get("realized_pl") is None:
            row[2] = False
            continue
        row[0] += float(trade["realized_pl"])
        row[1] += float(trade["buy_cost"] or 0) * float(trade["shares"] or 0)
    order.sort(key=lambda key: key[0])
    return [(day, code, grouped[day, code][0], grouped[day, code][0] / grouped[day, code][1] * 100)
            for day, code in order if grouped[day, code][2] and grouped[day, code][1] > 0]


def _streak(moves, good):
    """回 (第一次連滿 5 天的日期, 現在連幾天)。"""
    run, done = 0, None
    for day, mine, market, joined in moves:
        hit = good(mine, market)
        run = (run + 1 if joined else 1) if hit else 0
        if run >= 5 and done is None:
            done = day
    return done, run


def _money(value):
    return f"{value:,.0f} 元"


def evaluate(today, snapshots, segments, positions, trades, ranks, name_of, is_open=_weekday):
    """回 {代號: {got: 日期或 None, why, left, part, money}}。

    snapshots: [{date, value, cost, taiex}] 由舊到新；segments: portfolio_return_curve 給的可核對區間；
    positions: 目前持股；trades: 已賣出 (新到舊)；ranks: [(月底結算日, 名次, 人數)]。
    why 是怎麼拿到的，left 是還差多少，money 表示句子裡有金額 (要跟著隱私遮罩)。
    """
    out = {}

    def put(key, got, why, left, part=0.0, money=False):
        out[key] = {"got": got, "why": why if got else "", "left": "" if got else left,
                    "part": 1.0 if got else round(min(.99, max(0.0, part)), 3), "money": money}

    index = {s["date"]: float(s["taiex"]) for s in snapshots if s.get("taiex")}

    # ── 抱多久：現在抱著的，加上已經賣掉的 ──
    holds = [(p["bought_on"], today, p["code"], True) for p in positions if p.get("bought_on")]
    holds += [(t["bought_on"], t["sold_on"], t["code"], False) for t in trades if t.get("bought_on") and t.get("sold_on")]
    for key, days in (("hold100", 100), ("hold365", 365)):
        done = min(((a + timedelta(days=days), code) for a, b, code, _ in holds if (b - a).days >= days),
                   default=None, key=lambda row: row[0])
        now = min(((a, code) for a, _, code, held in holds if held), default=None, key=lambda row: row[0])
        if done:
            put(key, done[0], f"{name_of(done[1])}抱滿 {days} 天", "")
        elif now:
            passed = max(0, (today - now[0]).days)
            put(key, None, "", f"{name_of(now[1])}再抱 {days - passed} 天", passed / days)
        else:
            put(key, None, "", "持股要有買進日期才能算")

    # ── 跌下去又爬回來 ──
    got, deepest, below = None, 0.0, 0.0
    for segment in segments:
        peak, fall, peak_day = -100.0, 0.0, None
        for day, value in segment:
            if value >= peak:
                if fall <= -10 and got is None:
                    got = (day, fall)
                peak, fall, peak_day = value, 0.0, day
            elif peak > -99:
                fall = min(fall, _growth(peak, value))
                deepest = min(deepest, fall)
        below = _growth(value, peak) if peak_day and fall <= -10 else 0.0
    if got:
        put("comeback", got[0], f"從高點跌了 {-got[1]:.1f}%，又爬回來", "")
    elif below:
        put("comeback", None, "", f"再漲 {max(.1, below):.1f}% 就回到高點", 1 - min(1, below / 25))
    elif segments:
        put("comeback", None, "", f"目前最深只跌過 {-deepest:.1f}%")
    else:
        put("comeback", None, "", "收盤紀錄還不夠")

    # ── 每天、每月、每季 ──
    moves = daily_moves(segments, index, is_open)
    pairs = [m for m in moves if m[2] is not None]
    drops = [m for m in pairs if m[2] <= -3]
    dodge = next((m for m in drops if m[1] >= -1), None)
    if dodge:
        mine = f"你只跌 {-dodge[1]:.1f}%" if dodge[1] < -.05 else f"你還漲 {dodge[1]:.1f}%" if dodge[1] > .05 else "你沒跌"
        put("dodge", dodge[0], f"大盤跌 {-dodge[2]:.1f}%，{mine}", "")
    elif drops:
        best = max(drops, key=lambda m: m[1])
        put("dodge", None, "", f"最接近：大盤跌 {-best[2]:.1f}%，你跌 {-best[1]:.1f}%", 1 / max(1, -best[1]))
    else:
        put("dodge", None, "", "還沒遇到大盤跌 3% 的日子")

    empty = "還沒有連續的收盤紀錄"
    for key, good, text in (("beat5d", lambda a, b: b is not None and a > b, "連續 5 天都贏大盤"),
                            ("red5", lambda a, b: a > 0, "連續 5 天都上漲")):
        done, run = _streak(moves, good)
        put(key, done, text, f"目前連 {run} 天，還差 {5 - run} 天" if moves else empty, run / 5)
    jump = next((m for m in moves if m[1] >= 3), None)
    top = max((m[1] for m in moves), default=None)
    put("up3", jump and jump[0], jump and f"這一天漲了 {jump[1]:.1f}%",
        empty if top is None else f"目前最多一天漲 {max(0, top):.1f}%", max(0, top or 0) / 3)

    months, quarters = [], []
    if snapshots:
        first = snapshots[0]["date"].replace(day=1)
        while first <= today:
            after = _month_after(first)
            months.append((first, period_return(segments, index, first, after, is_open)))
            if first.month % 3 == 1:
                quarters.append((first, period_return(segments, index, first, _month_after(_month_after(after)), is_open)))
            first = after
    full = [(first, r) for first, r in months if r]
    no_month = "還沒有記滿一整個月"
    beats = [(first, r) for first, r in full if r[2] is not None]
    win = next(((f, r) for f, r in beats if r[1] > r[2]), None)
    closest = max((r[1] - r[2] for _, r in beats), default=None)
    put("beat1", win and win[1][0], win and f"{win[0].month} 月你 {win[1][1]:+.1f}%，大盤 {win[1][2]:+.1f}%",
        no_month if closest is None else f"最接近的一個月輸 {-closest:.1f} 個百分點", 0 if closest is None else 1 / (1 + max(0, -closest)))
    run, done = 0, None
    for _, r in months:
        if r is None and run and _ == today.replace(day=1):
            break  # 這個月還沒走完，先不打斷
        run = run + 1 if r and r[2] is not None and r[1] > r[2] else 0
        if run >= 3 and done is None:
            done = r[0]
    put("beat3", done, "三個月都贏過大盤", f"目前連贏 {run} 個月，還差 {3 - run} 個月" if beats else no_month, run / 3)
    good = next((r for _, r in full if r[1] >= 10), None)
    top = max((r[1] for _, r in full), default=None)
    put("month10", good and good[0], good and f"這個月賺了 {good[1]:.1f}%",
        no_month if top is None else f"目前最好的一個月 {top:+.1f}%", max(0, top or 0) / 10)
    calm = next((r for _, r in full if r[3] >= -3), None)
    top = max((r[3] for _, r in full), default=None)
    put("steady", calm and calm[0], calm and f"整個月最多只跌 {-calm[3]:.1f}%",
        no_month if top is None else f"最穩的一個月跌過 {-top:.1f}%", 3 / -top if top else 0)
    full = [r for _, r in quarters if r and r[2] is not None]
    good = next((r for r in full if r[1] - r[2] >= 10), None)
    top = max((r[1] - r[2] for r in full), default=None)
    put("quarter", good and good[0], good and f"這一季贏大盤 {good[1] - good[2]:.1f} 個百分點",
        "還沒有記滿一整季" if top is None else f"目前最好的一季{'贏' if top >= 0 else '輸'} {abs(top):.1f} 個百分點", max(0, top or 0) / 10)

    done = next(((day, people) for day, rank, people in sorted(ranks) if rank == 1 and people >= 3), None)
    best = min((rank for _, rank, _ in ranks), default=None)
    put("top1", done and done[0], done and f"{done[0].month} 月結算，{done[1]} 人裡的第一名",
        "月底結算後才會排名" if best is None else "拿過第一，但當時不到 3 人" if best == 1 else f"目前最好是第 {best} 名",
        0 if best is None else 1 / best)

    # ── 賣出 ──
    sales = _sales(trades)
    best = max(sales, key=lambda s: s[3], default=None)
    for key, goal in (("win1", 0), ("sell30", 30), ("sell100", 100)):
        hit = next((s for s in sales if (s[3] >= goal if goal else s[2] > 0)), None)
        left = "還沒有賣出紀錄" if not best else "還沒有賺錢的賣出" if best[2] <= 0 else f"目前最多賺 {best[3]:.1f}%"
        put(key, hit and hit[0], hit and f"{name_of(hit[1])}賣掉賺 {hit[3]:.1f}%", left, best[3] / goal if best and goal else 0)
    done, wins = None, 0
    for i in range(10, len(sales) + 1):
        wins = sum(s[2] > 0 for s in sales[i - 10:i])
        if wins >= 7 and done is None:
            done = (sales[i - 1][0], wins)
    put("win7", done and done[0], done and f"10 次賣出，賺了 {done[1]} 次",
        f"再賣 {10 - len(sales)} 次才能算" if len(sales) < 10 else f"最近 10 次賺 {wins} 次",
        len(sales) / 20 if len(sales) < 10 else wins / 7)
    small = [s for s in sales if -10 < s[3] < 0]
    put("cutloss", small[4][0] if len(small) >= 5 else None, "5 次都在賠一成以內賣掉", f"已經 {len(small)} 次，還差 {5 - len(small)} 次", len(small) / 5)
    total, done = 0.0, None
    for day, _, profit, _ in sales:
        total += profit
        if total >= 100_000 and done is None:
            done = day
    put("pocket", done, "賣出累計賺到 10 萬元",
        f"還差 {_money(100_000 - total)}" if sales else "還沒有賣出紀錄", total / 100_000, bool(sales) and not done)

    # ── 帳面 (連兩天收盤都到才算，避免某一天的股價抓錯) ──
    closes = [(s["date"], float(s["value"]), float(s["cost"])) for s in snapshots if s.get("value") and s.get("cost") is not None]
    for key, goal, pick, why in (("paper", 100_000, lambda r: r[1] - r[2], "帳面賺超過 10 萬元"),
                                 ("million", 1_000_000, lambda r: r[1], "持股市值超過 100 萬元")):
        done = next((b[0] for a, b in zip(closes, closes[1:]) if min(pick(a), pick(b)) >= goal), None)
        now = pick(closes[-1]) if closes else 0
        left = "還沒有收盤紀錄" if not closes else f"還差 {_money(goal - now)}" if now < goal else "明天收盤還在就拿到"
        put(key, done, why, left, now / goal, bool(closes) and not done and now < goal)
    return out


def payload(results, seen):
    """給頁面和動畫用的資料，照牆上的順序。"""
    items = []
    for group, ids in GROUPS:
        for key in ids:
            name, rule, metal, c1, c2 = MEDALS[key]
            row = results[key]
            items.append({"id": key, "name": name, "rule": rule, "group": group, "metal": metal, "c1": c1, "c2": c2,
                          "got": f"{row['got']:%Y.%m.%d}" if row["got"] else "", "why": row["why"], "left": row["left"],
                          "part": row["part"], "money": row["money"], "fresh": bool(row["got"]) and key not in seen})
    return items


def _script_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("&", "\\u0026")


def _sensitive(item):
    return ' data-home-sensitive="1"' if item["money"] else ""


def render_page(items, uid, csrf, since=None):
    got = [i for i in items if i["got"]]
    fresh = [i for i in items if i["fresh"]]
    near = max((i for i in items if not i["got"] and i["id"] in STEADY), key=lambda i: i["part"], default=None)
    top = (f'<header class="md-top"><div class="md-count"><small>已拿到</small><b><span data-md-count>{len(got) - len(fresh)}</span>'
           f'<i>/ {len(items)}</i></b></div>')
    if fresh:
        top += (f'<button type="button" class="md-open" data-md-open-all><span><b>{len(fresh)} 枚可以解鎖</b>'
                '<small>點一下，一枚一枚打開</small></span></button>')
    elif near and near["part"] > 0:
        top += (f'<button type="button" class="md-near" data-md="{near["id"]}"><img src="/static/medals/{near["id"]}-off.webp?v={ASSET}" alt="" width="58" height="58">'
                f'<span><small>最接近的一枚</small><b>{near["name"]}</b><em{_sensitive(near)}>{escape(near["left"])}</em>'
                f'<i class="md-bar"><u style="--p:{near["part"]}"></u></i></span></button>')
    top += '</header>'
    walls, n = [], 0
    by_id = {i["id"]: i for i in items}
    for group, ids in GROUPS:
        cells = []
        for key in ids:
            item = by_id[key]
            lit = item["got"] and not item["fresh"]
            state = "is-fresh" if item["fresh"] else "is-lit" if lit else "is-off"
            note = "點我解鎖" if item["fresh"] else item["got"] if lit else item["left"]
            bar = f'<i class="md-bar"><u style="--p:{item["part"]}"></u></i>' if not item["got"] and item["part"] > 0 else ""
            cells.append(f'<button type="button" class="md-cell {state}" data-md="{key}" style="--n:{min(n, 11)}">'
                         f'<span class="md-pic"><img src="/static/medals/{key}{"" if lit else "-off"}.webp?v={ASSET}" alt="" width="96" height="96" decoding="async"{" loading=lazy" if n > 8 else ""}></span>'
                         f'<b>{item["name"]}</b><small{_sensitive(item) if not item["got"] else ""}>{escape(note)}</small>{bar}</button>')
            n += 1
        have = sum(1 for key in ids if by_id[key]["got"] and not by_id[key]["fresh"])
        walls.append(f'<section class="md-group"><h2>{group}<span>{have} / {len(ids)}</span></h2><div class="md-grid">{"".join(cells)}</div></section>')
    foot = f'<p class="md-foot">收盤紀錄從 {since.year} 年 {since.month} 月 {since.day} 日開始，更早的不算。</p>' if since else ""
    data = _script_json({"scope": scope(uid), "csrf": csrf, "medals": items})
    return (f'<link rel="stylesheet" href="/static/medals.css?v={ASSET}"><div class="md-page" id="medal-wall">{top}{"".join(walls)}{foot}'
            f'<script type="application/json" data-md-data>{data}</script></div>')


def more_card(uid):
    """「更多」頁的入口。拿到幾枚由 medals.js 從這台裝置記下的數字補上，不為了這一行去讀資料庫。"""
    pics = "".join(f'<img src="/static/medals/{key}.webp?v={ASSET}" alt="" width="64" height="64">' for key in ("beat1", "top1", "hold100"))
    return (f'<link rel="stylesheet" href="/static/medals.css?v={ASSET}">'
            f'<a class="md-entry" href="/web/medals" data-app-nav="1" data-md-scope="{scope(uid)}">'
            '<span class="md-entry-text"><b>成就勳章</b><em data-md-entry>抱得住、贏大盤，都算數</em></span>'
            f'<span class="md-entry-pics" aria-hidden="true">{pics}</span></a>')
