"""本週、本月、年度回顧：哪一期結束了、那一期賺賠多少、抽到哪一款風格。

只做計算，不連網也不碰資料庫；資料由 main 傳進來。畫面在 static/review/。
賺賠金額和報酬率都來自每天收盤後的組合紀錄，和持股頁的走勢同一個算法；
每一檔賺賠用買賣紀錄加那兩天的收盤價算。
"""
from calendar import monthrange
from datetime import date, time, timedelta
from html import escape
from random import Random

KINDS = ("year", "month", "week")          # 同一天有好幾份時，排前面的先跳
KIND_NAMES = {"week": "本週回顧", "month": "月度回顧", "year": "年度回顧"}
CLOSED_AT = time(13, 30)
POP_DAYS = {"week": 6, "month": 12, "year": 20}      # 過了幾天還沒開 App，就不再自動跳
STYLES = 30
EPOCH = date(2026, 1, 5)                   # 星期一；抽風格從這一週開始排順序
MAX_STOCKS = 40


def parse(ident):
    """"week:2026-W52" → (kind, 期間第一天, 期間最後一天)；看不懂回 None。"""
    kind, _, key = str(ident or "").partition(":")
    try:
        if kind == "week" and len(key) == 8:
            start = date.fromisoformat(f"{key}-1")
            return kind, start, start + timedelta(days=6)
        if kind == "month" and len(key) == 7:
            start = date.fromisoformat(f"{key}-01")
            return kind, start, start.replace(day=monthrange(start.year, start.month)[1])
        if kind == "year" and len(key) == 4:
            return kind, date(int(key), 1, 1), date(int(key), 12, 31)
    except ValueError:
        pass
    return None


def ident(kind, day):
    """day 所在的那一期。"""
    if kind == "week":
        year, week, _ = day.isocalendar()
        return f"week:{year}-W{week:02d}"
    return f"month:{day:%Y-%m}" if kind == "month" else f"year:{day.year}"


def last_session(start, end, is_open):
    """這段期間最後一個交易日；整段休市（春節）回 None。"""
    for back in range((end - start).days + 1):
        day = end - timedelta(days=back)
        if is_open(day):
            return day
    return None


def release_day(name, is_open):
    """哪一天放出來：最後一個交易日；年度固定 12/31。"""
    parsed = parse(name)
    if not parsed:
        return None
    kind, start, end = parsed
    session = last_session(start, end, is_open)
    return end if kind == "year" and session else session


def finished(name, now, is_open):
    day = release_day(name, is_open)
    return bool(day) and (now.date() > day or (now.date() == day and now.time() >= CLOSED_AT))


def ended(now, is_open, since, kinds=KINDS):
    """since 之後放出來的每一期，新的在前；[(放出來的日期, 代號)]。"""
    found = {}
    day = since - timedelta(days=7)
    while day <= now.date() + timedelta(days=6):
        for kind in kinds:
            found[ident(kind, day)] = True
        day += timedelta(days=1)
    rows = [(release_day(name, is_open), name) for name in found if finished(name, now, is_open)]
    return sorted((row for row in rows if row[0] >= since),
                  key=lambda row: (row[0], -KINDS.index(row[1].split(":")[0])), reverse=True)


def due(now, is_open, seen=()):
    """打開 App 要自動跳的：排第一的那份會跳，其餘一起算看過，留在通知台。"""
    rows = ended(now, is_open, now.date() - timedelta(days=max(POP_DAYS.values())))
    names = [name for day, name in rows if (now.date() - day).days <= POP_DAYS[name.split(":")[0]]]
    if not names:
        return []
    newest = {}
    for name in names:       # 同一種只看最新一期
        newest.setdefault(name.split(":")[0], name)
    return [newest[kind] for kind in KINDS if kind in newest and newest[kind] not in set(seen)]


def style_of(uid, name):
    """週和月共用 30 款：照順序抽，30 款都看過一輪才重新洗牌。年度回 0（專屬那座山）。"""
    kind, _start, end = parse(name)
    if kind == "year":
        return 0
    weeks = (end - EPOCH).days // 7
    if kind == "week":
        # 這週結束以前，結束了幾個月
        turn = weeks + _months(end - timedelta(days=1) if _month_end(end) else end)
    else:
        turn = (end - EPOCH + timedelta(days=1)).days // 7 + _months(end)
    cycle, place = divmod(turn, STYLES)
    order = _order(uid, cycle)
    return order[place]


def _month_end(day):
    return (day + timedelta(days=1)).day == 1


def _months(day):
    """EPOCH 那個月到 day 這個月，中間過完了幾個月。"""
    return (day.year - EPOCH.year) * 12 + day.month - EPOCH.month


def _order(uid, cycle):
    def shuffled(number):
        order = list(range(1, STYLES + 1))
        Random(f"{uid}:{number}").shuffle(order)
        return order
    order, before = shuffled(cycle), shuffled(cycle - 1)
    if order[0] == before[-1]:
        order[0], order[1] = order[1], order[0]
    return order


def _number(value, digits=2):
    return None if value is None else round(float(value), digits)


def daily(points, sales, segments):
    """每天賺賠幾元、當天報酬率、大盤當天漲跌；[(日期, 元, 你的倍數, 大盤倍數)]。

    points 是除權校正後的每日組合紀錄，segments 是持股頁走勢核對得起來的每一段。
    """
    factor = {}
    for segment in segments:
        for (_day, before), (day, after) in zip(segment, segment[1:]):
            factor[day] = (1 + after / 100) / (1 + before / 100)
    rows, previous, index = [], None, None
    for point in points:
        day, value, cost = point["date"], point.get("value"), point.get("cost")
        taiex = point.get("taiex")
        market = taiex / index if taiex and index else None
        money = None
        if previous and value is not None and cost is not None:
            sold = [sales[d] for d in sales if previous["date"] < d <= day]
            if day in factor:
                money = previous["value"] * (factor[day] - 1)
            elif all(basis is not None and proceeds is not None for basis, proceeds in sold):
                bought = cost - previous["cost"] + sum(basis for basis, _ in sold)
                money = value - bought + sum(proceeds for _, proceeds in sold) - previous["value"]
                if abs(money) > .4 * max(previous["value"], value, 1):      # 改了股數或成本，不是漲跌
                    money = None
        rows.append((day, money, factor.get(day), market))
        index = taiex or index
        previous = point if value is not None and cost is not None else previous
    return rows


def lots_of(positions, trades):
    """每一筆買進到賣出：(代號, 股數, 買進日, 每股成本, 賣出日, 賣掉實拿的錢)。"""
    lots = [(p["code"], float(p["shares"]), p.get("bought_on"), float(p["cost"]), None, None)
            for p in positions if p.get("shares") and p.get("cost") is not None]
    for t in trades:
        if not t.get("sold_on") or t.get("buy_cost") is None or not t.get("shares"):
            continue
        shares, cost = float(t["shares"]), float(t["buy_cost"])
        if t.get("fee") is not None and t.get("tax") is not None and t.get("sell_price") is not None:
            proceeds = shares * float(t["sell_price"]) - float(t["fee"]) - float(t["tax"])
        elif t.get("realized_pl") is not None:
            proceeds = shares * cost + float(t["realized_pl"])
        else:
            continue
        lots.append((t["code"], shares, t.get("bought_on"), cost, t["sold_on"], proceeds))
    return lots


def codes_between(lots, base, end):
    """base 收盤後到 end 之間手上有過的股票。"""
    return list(dict.fromkeys(lot[0] for lot in lots
                              if (lot[2] is None or lot[2] <= end) and (lot[4] is None or lot[4] > base)))


def _close_on(rows, day):
    """day 當天或之前最近一天的收盤；太久以前的不算。"""
    found = None
    for when, close in rows or ():
        if when > day:
            break
        found = (when, close)
    return found[1] if found and (day - found[0]).days <= 14 else None


def by_stock(lots, closes, base, end, name_of):
    """這段期間每一檔賺賠幾元、股價漲跌幾 %；缺收盤價的代號放在第二個回傳值。"""
    money, missing = {}, set()
    for code, shares, bought, cost, sold, proceeds in lots:
        if (bought and bought > end) or (sold and sold <= base):
            continue
        held_before = bought is None or bought <= base
        start = _close_on(closes.get(code), base) if held_before else cost
        still = sold is None or sold > end
        last = _close_on(closes.get(code), end) if still else None
        if start is None or (still and last is None):
            missing.add(code)
            continue
        money[code] = money.get(code, 0.0) + (shares * last if still else proceeds) - shares * start
    rows = []
    for code, amount in money.items():
        if code in missing:
            continue
        first, last = _close_on(closes.get(code), base), _close_on(closes.get(code), end)
        rows.append([code, str(name_of(code)), round(amount), _number((last / first - 1) * 100, 1) if first and last else None])
    rows.sort(key=lambda row: -abs(row[2]))
    return rows, missing


def window(points, name):
    """(起算那天, 最後一天)：前一次收盤紀錄起算；紀錄從這期中間開始就從第一筆起算。"""
    _kind, start, end = parse(name)
    inside = [p["date"] for p in points if start <= p["date"] <= end]
    before = [p["date"] for p in points if p["date"] < start]
    if not inside:
        return None
    if before and (start - before[-1]).days <= 14:
        return before[-1], inside[-1]
    return (inside[0], inside[-1]) if len(inside) > 1 else None


def build(name, uid, points, rows, stocks, final):
    """給畫面用的資料；days 是 [日期, 當天幾元, 你累計 %, 大盤累計 %]。"""
    kind, _start, _end = parse(name)
    span = window(points, name)
    if not span:
        return None
    base, last = span
    by_day = {point["date"]: point for point in points}
    mine = market = 1.0
    days, counted, matched = [], False, False
    for day, money, factor, index in rows:
        if not base < day <= last:
            continue
        mine *= factor or 1
        market *= index or 1
        counted, matched = counted or factor is not None, matched or index is not None
        days.append([day.isoformat(), None if money is None else round(money),
                     _number((mine - 1) * 100), _number((market - 1) * 100)])
    if not days or all(row[1] is None for row in days):
        return None
    total = sum(row[1] or 0 for row in days)
    return {
        "id": name, "kind": kind, "style": style_of(uid, name), "base": base.isoformat(), "end": last.isoformat(),
        "late": base >= parse(name)[1], "total": total, "you": days[-1][2] if counted else None,
        "market": days[-1][3] if matched else None,
        "from": _number(by_day[base].get("value"), 0), "to": _number(by_day[last].get("value"), 0),
        "days": days, "stocks": stocks[:MAX_STOCKS], "gap": round(total - sum(row[2] for row in stocks)), "final": bool(final),
    }


def strips(points, rows, names):
    """「所有回顧」清單用：每一期你和大盤的 %，加一條小走勢；沒有完整紀錄的那期不回。"""
    out = {}
    for name in names:
        span = window(points, name)
        if not span:
            continue
        mine = market = 1.0
        line, counted, matched = [0], False, False
        for day, _money, factor, index in rows:
            if not span[0] < day <= span[1]:
                continue
            mine *= factor or 1
            market *= index or 1
            counted, matched = counted or factor is not None, matched or index is not None
            line.append(_number((mine - 1) * 100))
        if not counted:
            continue
        step = max(1, -(-len(line) // 40))
        out[name] = {"you": line[-1], "market": _number((market - 1) * 100) if matched else None,
                     "line": line[:-1:step] + line[-1:]}
    return out


def span_text(name, is_open=None):
    kind, start, end = parse(name)
    if kind == "year":
        return f"{start.year} 年"
    if kind == "month":
        return f"{start.year} 年 {start.month} 月"
    days = [start + timedelta(days=i) for i in range(7)]
    days = [day for day in days if is_open(day)] if is_open else days
    first, last = (days[0], days[-1]) if days else (start, end)
    return f"{first.month}/{first.day}–{last.month}/{last.day}"


def title(name):
    kind, start, _end = parse(name)
    return {"week": "本週回顧", "month": f"{start.month} 月回顧", "year": f"{start.year} 年度回顧"}[kind]


def notices(now, is_open, since, first_record):
    """通知台：月度、年度各一則。每週的打開 App 就會自己跳出來，不另外佔通知台。

    first_record 是這個人第一天的組合紀錄。"""
    out = []
    for day, name in ended(now, is_open, since, ("year", "month")):
        if not first_record or first_record >= day:
            continue
        kind = name.split(":")[0]
        what = {"month": "這個月每一週的賺賠，和大盤比輸贏",
                "year": "這一年走過的山，從第一天走到最後一天"}[kind]
        out.append((day.isoformat(), {"title": f"{title(name)}出來了", "detail": what, "event_key": name}))
    return out


CSS = """
.rv-list{display:grid;gap:18px;max-width:720px;margin:0 auto}.rv-list h1{margin:0;font-size:26px;font-weight:900;color:var(--st-ink,#18374a)}
.rv-list h2{margin:0 2px 8px;font-size:15px;font-weight:800;color:var(--st-ink-soft,#556d7e)}
.rv-list ul{display:grid;margin:0;padding:0;list-style:none;border-radius:18px;overflow:hidden;background:var(--st-surface,#fff)}
.rv-list li+li{border-top:1px solid var(--st-sep,#e6edf1)}
.rv-list button{display:flex;align-items:center;justify-content:space-between;width:100%;min-height:56px;padding:12px 16px;border:0;background:none;color:var(--st-ink,#18374a);font:inherit;font-size:16px;font-weight:800;text-align:left;cursor:pointer}
.rv-list button i{font-style:normal;font-size:14px;color:var(--st-accent,#2f6f9f)}
.rv-list p{margin:0;color:var(--st-ink-soft,#556d7e);font-size:14px;line-height:1.7}
"""


def render_list(rows, is_open, opened=""):
    """「所有回顧」：每一期一列，點了就播。opened 是從通知點進來要直接播的那份。"""
    groups = []
    for kind, label in (("year", "年度"), ("month", "每個月"), ("week", "每一週")):
        items = [name for _day, name in rows if name.startswith(kind + ":")]
        if items:
            groups.append(f'<section><h2>{label}</h2><ul data-review-strips>' + "".join(
                f'<li><button type="button" data-review-open="{escape(name)}"><span>{escape(span_text(name, is_open))}</span>'
                f'<svg viewBox="0 0 84 34" aria-hidden="true"></svg><b></b><i aria-hidden="true">›</i></button></li>' for name in items) + "</ul></section>")
    body = "".join(groups) or "<p>還沒有回顧。每週、每月最後一個交易日收盤後會出現第一份。</p>"
    auto = f' data-review-auto="{escape(opened)}"' if parse(opened) else ""
    return f'<style>{CSS}</style><div class="rv-list"{auto}><h1>所有回顧</h1>{body}</div>'
