"""成就勳章：用自己的收盤紀錄、買賣紀錄和排行榜名次，判斷哪些勳章已經達標。

只做計算和版面，不連網、不碰資料庫；資料由 main 傳進來。每次都從頭重算，
所以紀錄改了，勳章會跟著改，不會留下不該有的。資料不夠就寫還缺什麼，不推估。
"""
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
from html import escape
import json

# 一套五枚，五枚都拿到才送那一套的獎勵 (REWARDS)。
GROUPS = (
    ("抱得住", ("hold100", "hold200", "hold365", "hold3", "longfish")),
    ("贏大盤", ("beat1", "beat3", "beat5d", "quarter", "beat6")),
    ("排行榜", ("top3", "top1", "climb", "stay3", "top1x2")),
    ("守得穩", ("steady", "dodge", "comeback", "dodge3", "calm3")),
    ("衝上去", ("red5", "up3", "month10", "red8", "up5")),
    ("賣得好", ("win1", "sell30", "sell100", "win7", "sell5")),
    ("不硬凹", ("cutloss", "chute", "scale", "helmet", "boomerang")),
    ("存大錢", ("pocket", "paper", "million", "chest", "million2")),
)
# 集滿一套送的東西。主卡背景在 static/medal-scene.js (影片由 scripts/medal_scenes/ 先算好)，走勢線在 static/medal-fx.js，名字樣式在 static/medal-names.css。
REWARDS = {
    "抱得住": {"bg": "forest", "line": "stardust", "name": "silver"},
    "贏大盤": {"bg": "onyx", "line": "bolt", "name": "iris"},
    "排行榜": {"bg": "city", "line": "neon", "name": "crown"},
    "守得穩": {"bg": "snow", "line": "ice"},
    "衝上去": {"bg": "dawn", "line": "fire"},
    "賣得好": {"bg": "sea", "line": "water"},
    "不硬凹": {"bg": "rain", "line": "rainbow"},
    "存大錢": {"bg": "mint", "line": "gold", "name": "gold"},
}
REWARD_NAMES = {
    "bg": {"forest": "森林", "onyx": "黑金", "city": "夜景", "snow": "雪山", "dawn": "火山", "sea": "深海", "rain": "雨後彩虹", "mint": "金庫"},
    "line": {"stardust": "螢光線", "bolt": "電光線", "neon": "霓虹線", "ice": "結霜線", "fire": "火光線", "water": "水光線", "rainbow": "彩虹線", "gold": "金線"},
    "name": {"silver": "銀色名字", "iris": "虹彩名字", "crown": "皇冠名字", "gold": "金色名字"},
}
REWARD_KINDS = ("bg", "line", "name")
# 創作者專屬的主卡，只有管理員帳號有 (medal_pages.py)；畫面在 static/creator-look.js。
CREATOR_LOOK = "genesis"
# 成就卡：集滿幾套換哪一張。
CARDS = ((0, "藍卡"), (1, "銀卡"), (3, "金卡"), (5, "虹彩卡"), (8, "黑卡"))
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
    "hold200": ("抱滿 200 天", "同一檔股票抱滿 200 天", "silver", "#4a2a12", "#ffb648"),
    "hold3": ("三檔都抱住", "三檔股票各抱滿 100 天", "gold", "#4b1442", "#ff86c2"),
    "longfish": ("放長線釣大魚", "抱滿 180 天才賣，還賺 30% 以上", "iris", "#0a3a5e", "#ff9f45"),
    "beat6": ("連贏半年", "連續六個月都贏過大盤", "gold", "#0c2f66", "#ff5562"),
    "top3": ("站上頒獎台", "月底結算排進前三名，至少 5 人參加", "silver", "#17406b", "#ffc53d"),
    "climb": ("往上爬三名", "一個月前進 3 名以上，至少 5 人參加", "rose", "#26324f", "#66e0a3"),
    "stay3": ("三個月都前三", "連續三個月排進前三名，至少 5 人參加", "gold", "#5a1230", "#ffd166"),
    "top1x2": ("兩座后冠", "拿過兩次月榜第一，至少 3 人參加", "iris", "#2a1360", "#ffd447"),
    "dodge3": ("三次都躲過", "三次大盤單日跌 3% 以上，你都跌不到 1%", "gold", "#3a2257", "#ff7a59"),
    "calm3": ("連穩三個月", "連續三個月，每個月從高點最多只跌 5%", "silver", "#0e3b52", "#ff5b57"),
    "red8": ("連紅八天", "持股連續 8 個交易日上漲", "iris", "#1b1550", "#ff5d3a"),
    "up5": ("一天漲 5%", "整包持股一天漲 5% 以上", "gold", "#2b1b2e", "#ff4a1c"),
    "sell5": ("五次都賺三成", "累計 5 次賣出賺 30% 以上", "gold", "#0f4a43", "#ffb13d"),
    "chute": ("平安落地", "賠不到一成就賣掉，累計 10 次", "silver", "#14466b", "#ff9d2e"),
    "scale": ("賺多賠少", "最近 10 次賣出，平均賺的是平均賠的兩倍", "gold", "#4a1534", "#5fd3ff"),
    "helmet": ("十次沒大賠", "連續 10 次賣出，沒有一次賠超過一成", "rose", "#263a2c", "#ffc83a"),
    "boomerang": ("賠了又賺回來", "賣出損益從高點掉 1 萬元以上，又創新高", "iris", "#0c3f4a", "#ff6f61"),
    "chest": ("落袋三十萬", "賣出的損益加起來賺到 30 萬元", "gold", "#143c6e", "#c65a24"),
    "million2": ("第二桶金", "持股市值連兩天收盤都超過 200 萬元", "iris", "#173a3a", "#ffca45"),
}
# 會一步一步累積的；靠某一天運氣的不拿來說「最接近」。
STEADY = {"hold100", "hold200", "hold365", "hold3", "beat3", "beat6", "stay3", "sell5", "cutloss", "chute", "pocket", "chest", "paper", "million", "million2"}
SEEN_KEY = "medals-seen:"
WEAR_KEY = "medals-wear:"
LAST_KEY = "medals-last:"
ASSET = "3"
CSS = "4"  # 只改樣式時加這個，圖不用重抓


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


def _streak(moves, good, goal=5):
    """回 (第一次連滿 goal 天的日期, 現在連幾天)。"""
    run, done = 0, None
    for day, mine, market, joined in moves:
        hit = good(mine, market)
        run = (run + 1 if joined else 1) if hit else 0
        if run >= goal and done is None:
            done = day
    return done, run


def _in_a_row(months, good, goal, today):
    """連續幾個月都符合：回 (第一次連滿的日期, 現在連幾個月)。這個月還沒走完，先不打斷。"""
    run, done = 0, None
    for first, r in months:
        if r is None and run and first == today.replace(day=1):
            break
        run = run + 1 if r and good(r) else 0
        if run >= goal and done is None:
            done = r[0]
    return done, run


def _money(value):
    return f"{value:,.0f} 元"


def evaluate(today, snapshots, segments, positions, trades, ranks, name_of, is_open=_weekday, unrealized=None):
    """回 {代號: {got: 日期或 None, why, left, part, money}}。

    snapshots: [{date, value, cost, taiex}] 由舊到新；segments: portfolio_return_curve 給的可核對區間；
    positions: 目前持股；trades: 已賣出 (新到舊)；ranks: [(月底結算日, 名次, 人數)]；
    unrealized: 現在的未實現損益 (已扣賣出手續費和稅)，沒有就用收盤市值減成本。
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
    for key, days in (("hold100", 100), ("hold200", 200), ("hold365", 365)):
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

    reach = {}
    for a, b, code, _ in holds:
        if (b - a).days >= 100:
            reach[code] = min(reach.get(code, today), a + timedelta(days=100))
    full3 = sorted(reach.values())
    put("hold3", full3[2] if len(full3) >= 3 else None, "三檔股票都抱滿 100 天", f"已經 {len(full3)} 檔，還差 {3 - len(full3)} 檔", len(full3) / 3)
    long = [((t["sold_on"] - t["bought_on"]).days, float(t["realized_pl"]) / (float(t["buy_cost"]) * float(t["shares"])) * 100, t["sold_on"], t["code"])
            for t in trades if t.get("bought_on") and t.get("sold_on") and t.get("realized_pl") is not None
            and float(t["buy_cost"] or 0) * float(t["shares"] or 0) > 0]
    hit = min((row for row in long if row[0] >= 180 and row[1] >= 30), key=lambda row: row[2], default=None)
    best = max((row[1] for row in long if row[0] >= 180), default=None)
    put("longfish", hit and hit[2], hit and f"{name_of(hit[3])}抱了 {hit[0]} 天，賺 {hit[1]:.1f}%",
        "還沒賣過抱滿 180 天的股票" if best is None else f"抱滿 180 天的，目前最多賺 {best:.1f}%" if best > 0 else "抱滿 180 天的還沒賺過", max(0, best or 0) / 30)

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
    safe = [m for m in drops if m[1] >= -1]
    put("dodge3", safe[2][0] if len(safe) >= 3 else None, "三次大跌都躲過", f"已經躲過 {len(safe)} 次，還差 {3 - len(safe)} 次", len(safe) / 3)

    empty = "還沒有連續的收盤紀錄"
    for key, goal, good, text in (("beat5d", 5, lambda a, b: b is not None and a > b, "連續 5 天都贏大盤"),
                                  ("red5", 5, lambda a, b: a > 0, "連續 5 天都上漲"),
                                  ("red8", 8, lambda a, b: a > 0, "連續 8 天都上漲")):
        done, run = _streak(moves, good, goal)
        put(key, done, text, f"目前連 {run} 天，還差 {goal - run} 天" if moves else empty, run / goal)
    top = max((m[1] for m in moves), default=None)
    for key, goal in (("up3", 3), ("up5", 5)):
        jump = next((m for m in moves if m[1] >= goal), None)
        put(key, jump and jump[0], jump and f"這一天漲了 {jump[1]:.1f}%",
            empty if top is None else f"目前最多一天漲 {max(0, top):.1f}%", max(0, top or 0) / goal)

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
    for key, goal in (("beat3", 3), ("beat6", 6)):
        done, run = _in_a_row(months, lambda r: r[2] is not None and r[1] > r[2], goal, today)
        put(key, done, f"{'三' if goal == 3 else '六'}個月都贏過大盤", f"目前連贏 {run} 個月，還差 {goal - run} 個月" if beats else no_month, run / goal)
    done, run = _in_a_row(months, lambda r: r[3] >= -5, 3, today)
    put("calm3", done, "三個月都最多只跌 5%", f"目前連 {run} 個月，還差 {3 - run} 個月" if full else no_month, run / 3)
    good = next((r for _, r in full if r[1] >= 10), None)
    top = max((r[1] for _, r in full), default=None)
    put("month10", good and good[0], good and f"這個月賺了 {good[1]:.1f}%",
        no_month if top is None else f"紀錄完整的 {len(full)} 個月裡，最好的一個月 {top:+.1f}%", max(0, top or 0) / 10)
    calm = next((r for _, r in full if r[3] >= -3), None)
    top = max((r[3] for _, r in full), default=None)
    put("steady", calm and calm[0], calm and f"整個月最多只跌 {-calm[3]:.1f}%",
        no_month if top is None else f"紀錄完整的 {len(full)} 個月裡，最穩的一個月跌過 {-top:.1f}%", 3 / -top if top else 0)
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
    board = sorted(ranks)
    firsts = [day for day, rank, people in board if rank == 1 and people >= 3]
    put("top1x2", firsts[1] if len(firsts) > 1 else None, "拿到第二次月榜第一", f"已經 {len(firsts)} 次，還差 {2 - len(firsts)} 次", len(firsts) / 2)
    board = [row for row in board if row[2] >= 5]  # 人太少，前三名和進步幾名都不算數
    few = "要有 5 個人以上參加月榜才算"
    podium = next((row for row in board if row[1] <= 3), None)
    best = min((rank for _, rank, _ in board), default=None)
    put("top3", podium and podium[0], podium and f"{podium[0].month} 月結算，{podium[2]} 人裡第 {podium[1]} 名", few if best is None else f"目前最好是第 {best} 名", 3 / best if best else 0)
    run, done, up, most, last = 0, None, None, 0, None
    for day, rank, people in board:
        near = last and (day.year - last[0].year) * 12 + day.month - last[0].month == 1
        run = (run + 1 if near else 1) if rank <= 3 else 0
        if run >= 3 and done is None:
            done = day
        if near:
            most = max(most, last[1] - rank)
            if last[1] - rank >= 3 and up is None:
                up = (day, last[1], rank)
        last = (day, rank)
    put("stay3", done, "三個月都在前三名", f"目前連 {run} 個月，還差 {3 - run} 個月" if board else few, run / 3)
    put("climb", up and up[0], up and f"從第 {up[1]} 名升到第 {up[2]} 名", f"目前一個月最多前進 {most} 名" if board else few, most / 3)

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
    big = [s for s in sales if s[3] >= 30]
    put("sell5", big[4][0] if len(big) >= 5 else None, "5 次賣出都賺 30% 以上", f"已經 {len(big)} 次，還差 {5 - len(big)} 次", len(big) / 5)

    # ── 停損 ──
    small = [s for s in sales if -10 < s[3] < 0]
    for key, goal in (("cutloss", 5), ("chute", 10)):
        put(key, small[goal - 1][0] if len(small) >= goal else None, f"{goal} 次都在賠一成以內賣掉",
            f"已經 {len(small)} 次，還差 {goal - len(small)} 次", len(small) / goal)
    done = ratio = None
    for i in range(10, len(sales) + 1):
        up, down = [s[3] for s in sales[i - 10:i] if s[3] > 0], [-s[3] for s in sales[i - 10:i] if s[3] < 0]
        ratio = sum(up) / len(up) / (sum(down) / len(down)) if len(up) > 1 and len(down) > 1 else None
        if ratio and ratio >= 2 and done is None:
            done = (sales[i - 1][0], ratio)
    put("scale", done and done[0], done and f"平均賺的是平均賠的 {done[1]:.1f} 倍",
        f"再賣 {10 - len(sales)} 次才能算" if len(sales) < 10 else f"目前是 {ratio:.1f} 倍" if ratio else "10 次裡要各有兩次賺和賠",
        len(sales) / 20 if len(sales) < 10 else (ratio or 0) / 2)
    run, done = 0, None
    for day, _, _, pct in sales:
        run = run + 1 if pct > -10 else 0
        if run >= 10 and done is None:
            done = day
    put("helmet", done, "連續 10 次賣出都沒賠超過一成", f"目前連 {run} 次，還差 {10 - run} 次" if sales else "還沒有賣出紀錄", run / 10)

    total = peak = 0.0
    reached, back, hole = {}, None, 0.0
    for day, _, profit, _ in sales:
        total += profit
        for goal in (100_000, 300_000):
            if total >= goal:
                reached.setdefault(goal, day)
        if total > peak:
            if hole >= 10_000 and back is None:
                back = day
            peak, hole = total, 0.0
        hole = max(hole, peak - total)
    for key, goal in (("pocket", 100_000), ("chest", 300_000)):
        done = reached.get(goal)
        put(key, done, f"賣出累計賺到 {goal // 10_000} 萬元",
            f"還差 {_money(goal - total)}" if sales else "還沒有賣出紀錄", total / goal, bool(sales) and not done)
    put("boomerang", back, "賠掉的都賺回來了", f"再賺 {_money(peak - total + 1)}就創新高" if hole >= 10_000 else "還沒從高點掉過 1 萬元",
        0, hole >= 10_000 and not back)

    # ── 帳面 (連兩天收盤都到才算，避免某一天的股價抓錯) ──
    closes = [(s["date"], float(s["value"]), float(s["cost"])) for s in snapshots if s.get("value") and s.get("cost") is not None]
    for key, goal, pick, why in (("paper", 100_000, lambda r: r[1] - r[2], "帳面賺超過 10 萬元"),
                                 ("million", 1_000_000, lambda r: r[1], "持股市值超過 100 萬元"),
                                 ("million2", 2_000_000, lambda r: r[1], "持股市值超過 200 萬元")):
        done = next((b[0] for a, b in zip(closes, closes[1:]) if min(pick(a), pick(b)) >= goal), None)
        now = pick(closes[-1]) if closes else 0
        if key == "paper" and closes and unrealized is not None:
            now = unrealized  # 「還差多少」和持股頁的未實現損益同一個數字 (已扣賣出手續費和稅)
        left = "還沒有收盤紀錄" if not closes else f"還差 {_money(goal - now)}" if now < goal else "明天收盤還在就拿到"
        put(key, done, why, left, now / goal, bool(closes) and not done and now < goal)
    return out


def pack(results, since):
    """算好的結果存起來，下次先拿來顯示。"""
    return {"since": since and since.isoformat(),
            "results": {key: {**row, "got": row["got"] and row["got"].isoformat()} for key, row in results.items()}}


def unpack(saved):
    """pack 的反向，回 (結果, 收盤紀錄第一天)；勳章增減過的舊資料不能用，回 None。"""
    try:
        results = {key: {**row, "got": date.fromisoformat(row["got"]) if row["got"] else None}
                   for key, row in saved["results"].items()}
        if set(results) != set(MEDALS):
            return None
        return results, date.fromisoformat(saved["since"]) if saved["since"] else None
    except (KeyError, TypeError, ValueError):
        return None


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


def sets(items):
    """八套各拿到幾枚、送什麼。達標但還沒打開的先不算，打開那一刻才集滿。"""
    lit = {i["id"] for i in items if i["got"] and not i["fresh"]}
    return [{"group": group, "ids": list(ids), "have": len(lit.intersection(ids)), "total": len(ids),
             "done": lit.issuperset(ids), "reward": REWARDS[group]} for group, ids in GROUPS]


def allowed(wear, items):
    """只留下集滿的那幾套送的東西；勳章後來不算數了，身上的也要拿下來。"""
    mine = {(kind, key) for row in sets(items) if row["done"] for kind, key in row["reward"].items()}
    return {kind: key for kind, key in (wear or {}).items() if (kind, key) in mine}


def level(items):
    """回 (第幾張卡, 名稱, 集滿幾套, 下一張 (幾套, 名稱) 或 None)。"""
    done = sum(row["done"] for row in sets(items))
    at = max(i for i, (need, _) in enumerate(CARDS) if done >= need)
    return at, CARDS[at][1], done, CARDS[at + 1] if at + 1 < len(CARDS) else None


def name_look(payload):
    """排行榜那一列用的 (列的屬性, 名字的 class, 名字後面的小勳章)；沒換過就都是空的。"""
    key = ((payload or {}).get("wear") or {}).get("name")
    group = next((g for g, reward in REWARDS.items() if key and reward.get("name") == key), None)
    if not group:
        return "", "", ""
    icon = dict(GROUPS)[group][-1]
    return (f' data-md-name="{key}"', ' class="lb-nm"',
            f'<img class="lb-pin" src="/static/medals/{icon}.webp?v={ASSET}" alt="{group}集滿" width="25" height="25" loading="lazy">')


def _script_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("&", "\\u0026")


def _sensitive(item):
    return ' data-home-sensitive="1"' if item["money"] else ""


def _top(items):
    got, fresh = [i for i in items if i["got"]], [i for i in items if i["fresh"]]
    at, card, done, after = level(items)
    goal = f"再集滿 {after[0] - done} 套，換{after[1]}" if after else "八套全部集滿"
    top = (f'<header class="md-top" data-level="{at}"><canvas data-md-card="{at}" aria-hidden="true"></canvas>'
           f'<div class="md-count"><small>已拿到</small><b><span data-md-count>{len(got) - len(fresh)}</span><i>/ {len(items)}</i></b></div>'
           f'<div class="md-level"><b>{card}</b><small>集滿 {done} / {len(GROUPS)} 套</small><small>{goal}</small></div>')
    if fresh:
        top += (f'<button type="button" class="md-open" data-md-open-all><span><b>{len(fresh)} 枚可以解鎖</b>'
                '<small>點一下，一枚一枚打開</small></span></button>')
    else:
        near = max((i for i in items if not i["got"] and i["id"] in STEADY), key=lambda i: i["part"], default=None)
        if near and near["part"] > 0:
            top += (f'<button type="button" class="md-near" data-md="{near["id"]}"><img src="/static/medals/{near["id"]}-off.webp?v={ASSET}" alt="" width="58" height="58">'
                    f'<span><small>最接近的一枚</small><b>{near["name"]}</b><em{_sensitive(near)}>{escape(near["left"])}</em>'
                    f'<i class="md-bar"><u style="--p:{near["part"]}"></u></i></span></button>')
    return top + '</header>'


def _gift(row):
    """一套下面的獎勵列：沒集滿也能點開看、試用。"""
    names = "、".join(REWARD_NAMES[kind][row["reward"][kind]] for kind in REWARD_KINDS if kind in row["reward"])
    lead = "已經是你的了" if row["done"] else f"集滿送，還差 {row['total'] - row['have']} 枚"
    return (f'<button type="button" class="md-gift{" is-done" if row["done"] else ""}" data-md-gift="{row["group"]}">'
            f'<i class="md-swatch" data-bg="{row["reward"]["bg"]}" aria-hidden="true"></i>'
            f'<span><small>{lead}</small><b>{names}</b></span><em>{"換上" if row["done"] else "看看"}</em></button>')


def _creator_card(wear, csrf):
    """創作者專屬那一款：wear 裡有 creator 這一項的才看得到。"""
    if "creator" not in (wear or {}):
        return ""
    on = wear["creator"] == CREATOR_LOOK
    return ('<section class="md-group"><h2>創作者專屬</h2>'
            f'<button type="button" class="md-gift is-done" data-md-creator data-csrf="{escape(csrf)}" aria-pressed="{"true" if on else "false"}">'
            '<i class="md-swatch" style="background:url(/static/creator/genesis-day.webp?v=1) 50% 88%/170% auto" aria-hidden="true"></i>'
            f'<span><small>只有你有</small><b>創世</b></span><em>{"拿下來" if on else "換上"}</em></button></section>')


def render_page(items, uid, csrf, since=None, wear=None, pending=False):
    walls, n = [], 0
    by_id, rows = {i["id"]: i for i in items}, sets(items)
    for row in rows:
        cells = []
        for key in row["ids"]:
            item = by_id[key]
            lit = item["got"] and not item["fresh"]
            state = "is-fresh" if item["fresh"] else "is-lit" if lit else "is-off"
            note = "點我解鎖" if item["fresh"] else item["got"] if lit else item["left"]
            bar = f'<i class="md-bar"><u style="--p:{item["part"]}"></u></i>' if not item["got"] and item["part"] > 0 else ""
            cells.append(f'<button type="button" class="md-cell {state}" data-md="{key}" style="--n:{min(n, 11)}">'
                         f'<span class="md-pic"><img src="/static/medals/{key}{"" if lit else "-off"}.webp?v={ASSET}" alt="" width="96" height="96" decoding="async"{" loading=lazy" if n > 8 else ""}></span>'
                         f'<b>{item["name"]}</b><small{_sensitive(item) if not item["got"] else ""}>{escape(note)}</small>{bar}</button>')
            n += 1
        walls.append(f'<section class="md-group" data-set="{row["group"]}"><h2>{row["group"]}<span>{row["have"]} / {row["total"]}</span></h2>'
                     f'<div class="md-grid">{"".join(cells)}</div>{_gift(row)}</section>')
    foot = f'<p class="md-foot">要看每天收盤的勳章，紀錄從 {since.year} 年 {since.month} 月 {since.day} 日開始；抱多久、買賣賺賠這類照你填的日期算，可能更早。</p>' if since else ""
    note = '<p class="md-foot" data-md-note role="status">先顯示上次的結果，正在更新</p>' if pending else ""
    data = _script_json({"scope": scope(uid), "csrf": csrf, "medals": items, "sets": rows, "names": REWARD_NAMES, "wear": wear or {}})
    return (f'<link rel="stylesheet" href="/static/medals.css?v={CSS}"><div class="md-page" id="medal-wall"{" data-md-pending" if pending else ""}>{note}{_top(items)}{_creator_card(wear, csrf)}{"".join(walls)}{foot}'
            f'<script type="application/json" data-md-data>{data}</script></div>')


def more_card(uid):
    """「更多」頁的入口。拿到幾枚由 medals.js 從這台裝置記下的數字補上，不為了這一行去讀資料庫。"""
    pics = "".join(f'<img src="/static/medals/{key}.webp?v={ASSET}" alt="" width="64" height="64">' for key in ("beat1", "top1", "hold100"))
    return (f'<link rel="stylesheet" href="/static/medals.css?v={CSS}">'
            f'<a class="md-entry" href="/web/medals" data-app-nav="1" data-md-scope="{scope(uid)}">'
            '<span class="md-entry-text"><b>成就勳章</b><em data-md-entry>抱得住、贏大盤，都算數</em></span>'
            f'<span class="md-entry-pics" aria-hidden="true">{pics}</span></a>')
