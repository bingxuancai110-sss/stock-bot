"""選股台「波段」分頁：照固定規則列出要賣、要買、續抱的股票並記成績，不下單。

- 每週最後一個交易日（通常是週五）收盤後排一次：近 60 日漲幅、近 20 日波動、月營收相對近 12 月高點，集中買前 3 名；
  另外並行記 5 檔、10 檔兩種做法，頁面可切換。
- 60 日已漲超過 150%、或收盤在 60 日均線（季線）下的不買，手上已有的不受影響。
- 每檔先買七成，漲 5% 再加三成；從買進後最高收盤回落 25% 就賣；曾經漲到 30% 以上的改成回落 15%。出場價只會跟著往上。
- 選股日還在前 30 名就續抱；掉出去才賣，空位由前面的名次補。
- 每天收盤檢查：跌破前 20 天最低收盤（支撐）或平均成本 15% 就賣，先到先賣；大盤收在 20 日均線下、或 20 日均線低於 60 日均線，就全部賣掉。
- 大盤要兩關都過才買：收盤站上月線、月線在季線上面（頁面「能不能進場」那張卡）。
- 訊號當天收盤後出，下一個交易日開盤價成交；開盤就跌停當作賣不掉，再等一天。

規則來自 2022–2026 回測（見 docs/swing-list.md），上線後的成績才算數。
資料一天抓一次（證交所／櫃買收盤、公開資訊觀測站月營收），不掃盤中、不抓個股。
"""
from __future__ import annotations

import html
import json
import re
from bisect import bisect_left, bisect_right
from datetime import date, datetime, time, timedelta

import hot_rank
import price_limits
import push_layout

WINDOW = 61                 # 60 個日報酬需要 61 天
SIZES = (3, 5, 10)          # 同時持有幾檔；第一個是頁面預設
MIN_VALUE_M = 100           # 20 日均成交金額（百萬元）
BUY_VALUE_M = 300           # 要買的門檻再高一點：20 日均成交金額 3 億
KEEP_PLACE = 30             # 選股日還在這個名次內就續抱
MAX_RUN = 1.5               # 60 日漲超過這麼多就不追（1.5 = 150%）
STOP = 0.15                 # 比平均成本低這麼多就賣
SUPPORT_DAYS = 20           # 收盤跌破前幾天的最低收盤就賣
FIRST, ADD = 0.7, 0.3       # 先買七成，漲到加碼點再補三成
ADD_AT = 0.05               # 比第一次買進價漲這麼多就加碼
TRAIL = 0.25                # 從買進後的最高收盤回落這麼多就賣
LOCK_AT, LOCK_TRAIL = 0.3, 0.15     # 最高曾比平均成本漲這麼多，回落幅度就收緊
LIMIT = 0.093               # 視為漲跌停的日漲跌幅
BUY_COST, SELL_COST = 0.00186, 0.00486      # 手續費、稅和滑價
INDEX_NAME = "發行量加權股價指數"
REV_URL = "https://mopsov.twse.com.tw/nas/t21/{market}/t21sc03_{roc}_{month}_{kind}.html"
STATE_KEY = "swing_list:state"
READY_AT = time(15, 30)      # 收盤資料大致到齊，這之後才更新
KEEP_DAYS = 125             # 收盤多留幾天，「每月換」要看 120 天均線
RULES = "20261223b"          # 挑股規則改了就換；還沒進場的帳會用新規則重排一次
_HEADERS = {"User-Agent": "Mozilla/5.0"}


def day_key(day):
    return "swing_list:day:" + day


def rev_key(month):
    return "swing_list:rev:" + month


# ── 抓資料 ──

def fetch_day(day: date, http):
    """回傳 {"i": 大盤收盤, "r": {代號: [日報酬, 收盤, 成交金額百萬, 名稱, 開盤]}}；休市回傳 {"closed": True}。

    上櫃還沒公布、或回應不是預期格式時丟例外，下次再試。
    """
    text = day.strftime("%Y%m%d")
    res = http.get("https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX",
                   params={"date": text, "type": "ALLBUT0999", "response": "json"},
                   headers=_HEADERS, timeout=15)
    res.raise_for_status()
    payload = res.json()
    rows = hot_rank._parse_twse(payload, text)
    if not rows:
        if "沒有符合" in str((payload or {}).get("stat") or ""):
            return {"closed": True}
        raise ValueError("證交所收盤資料尚未公布")
    index = None
    for table in payload.get("tables") or []:
        for row in table.get("data") or []:
            if len(row) > 1 and str(row[0]).strip() == INDEX_NAME:
                index = hot_rank._num(row[1])
    if not index:
        raise ValueError("缺少大盤收盤")
    res = http.get("https://www.tpex.org.tw/www/zh-tw/afterTrading/otc",
                   params={"date": day.strftime("%Y/%m/%d"), "type": "EW", "response": "json"},
                   headers=_HEADERS, timeout=15)
    res.raise_for_status()
    otc = hot_rank._parse_tpex(res.json(), text)
    if not otc:
        raise ValueError("上櫃收盤資料尚未公布")
    rows.update(otc)
    out = {}
    for code, item in rows.items():
        previous = item["close"] - item["change"]
        if hot_rank.is_common_stock(code) and previous > 0:
            # 漲跌是相對交易所參考價，除權息當天也不會被當成下跌。
            out[code] = [round(item["change"] / previous, 5), item["close"],
                         round(item["value"] / 1e6, 1), item["name"], item.get("open") or item["close"]]
    return {"i": index, "r": out}


def parse_revenue(text):
    """公開資訊觀測站月營收彙總表 → {代號: 當月營收（千元）}。"""
    out = {}
    for code, rest in re.findall(r"<tr align=right><td align=center>(\d{4})</td>(.*?)</tr>", text, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", rest, re.S | re.I)
        if len(cells) > 1:
            value = hot_rank._num(cells[1].strip())
            if value is not None:
                out[code] = value
    return out


def fetch_revenue(month: str, http):
    year, number = int(month[:4]), int(month[4:])
    out = {}
    for market in ("sii", "otc"):
        for kind in (0, 1):             # 1 是外國公司（KY）
            res = http.get(REV_URL.format(market=market, roc=year - 1911, month=number, kind=kind),
                           headers=_HEADERS, timeout=30)
            if res.status_code == 404 and kind == 1:
                continue
            res.raise_for_status()
            rows = parse_revenue(res.content.decode("big5", "ignore"))
            if kind == 0 and not rows:
                raise ValueError("月營收表格讀不到")
            out.update(rows)
    return out


# ── 計算 ──

def revenue_months(day: str):
    """這一天已經公布的最近 12 個營收月份（次月 11 日起算數）。"""
    year, month, number = int(day[:4]), int(day[4:6]), int(day[6:])
    month -= 1 if number >= 11 else 2
    out = []
    for _ in range(12):
        while month <= 0:
            month += 12
            year -= 1
        out.append(f"{year}{month:02d}")
        month -= 1
    return out          # 新到舊


def _percentiles(values):
    """百分位；同值給平均名次（很多檔同時「營收創新高」，不能讓代號大小決定先後）。"""
    ordered = sorted(values.values())
    top = max(len(ordered) - 1, 1)
    return {code: (bisect_left(ordered, v) + bisect_right(ordered, v) - 1) / 2 / top
            for code, v in values.items()}


def rank(history, revenues, limit=10):
    return rank_all(history, revenues)[:limit]


def rank_all(history, revenues):
    """history：最近 61 個交易日（舊到新）的快照；revenues：12 個月（新到舊）。"""
    if len(history) < WINDOW or len(revenues) < 12:
        return []
    history = history[-WINDOW:]
    today = history[-1]["r"]
    momentum, swing, record, detail = {}, {}, {}, {}
    for code, (_, close, _, name, *_) in today.items():
        if not 10 <= close <= 1000 or code not in history[0]["r"]:
            continue
        returns = [d["r"][code][0] if code in d["r"] else None for d in history[1:]]
        if sum(r is not None for r in returns) < 55:
            continue
        value = sum(d["r"][code][2] if code in d["r"] else 0 for d in history[-20:]) / 20
        if value < MIN_VALUE_M:
            continue
        total, path = 1.0, []
        for r in returns:
            total *= 1 + (r or 0)
            path.append(total)
        recent = [r or 0 for r in returns[-20:]]
        mean = sum(recent) / len(recent)
        momentum[code] = total - 1
        swing[code] = (sum((r - mean) ** 2 for r in recent) / len(recent)) ** 0.5
        sales = [m.get(code) for m in revenues[:12]]
        if all(s is not None for s in sales) and max(sales) > 0:
            record[code] = sales[0] / max(sales)
        detail[code] = {"code": code, "name": name, "close": close,
                        "ret60": momentum[code], "rev": record.get(code), "turnover": value,
                        "above": total > sum(path) / len(path)}       # 收盤在 60 日均線上
    ranks = [_percentiles(f) for f in (momentum, swing, record)]
    scores = {code: sum(r[code] for r in ranks) / 3
              for code in momentum if all(code in r for r in ranks)}
    ordered = sorted(scores, key=lambda code: (-scores[code], code))
    return [dict(detail[code], place=n + 1, p=[round(r[code], 3) for r in ranks])
            for n, code in enumerate(ordered)]


def market_strong(closes):
    """大盤多頭：收盤在月線上，而且月線在季線上。"""
    if len(closes) < 60:
        return False
    month, quarter = sum(closes[-20:]) / 20, sum(closes[-60:]) / 60
    return closes[-1] > month > quarter


# ── 模擬帳戶：起始資金 1，最多 book["size"] 檔、每檔平均分 ──

def equity(book):
    return book["cash"] + sum(h["value"] for h in book["holdings"].values())


def _gain(held):
    """相對平均成本的漲跌。"""
    return held["growth"] / held["base"] - 1


def _trail(held):
    """從最高收盤回落多少就賣；收緊後不再放寬。"""
    return LOCK_TRAIL if held.get("locked") or held["peak"] >= held["base"] * (1 + LOCK_AT) else TRAIL


def _broke_support(held):
    """今天收盤低於前 20 天的最低收盤；path 最後一個是今天，買進前的也算在內。"""
    before = held["path"][-SUPPORT_DAYS - 1:-1]
    return len(before) == SUPPORT_DAYS and held["growth"] < min(before) * 0.9995     # 收在同一個價位不算跌破


def levels(held):
    """出場、成本、加碼、最高點的價位（用最新收盤價回推，除權息後也對得上）。"""
    first = held["close"] / held["growth"]
    cost, peak = first * held["base"], first * held["peak"]
    path = held.get("path") or []
    support = first * min(path[-SUPPORT_DAYS:]) if len(path) >= SUPPORT_DAYS else 0
    loss, trail = cost * (1 - STOP), peak * (1 - _trail(held))
    limit = max(loss, trail)
    why = f"跌 {STOP * 100:.0f}% 就賣" if loss >= trail else f"最高點回落 {_trail(held) * 100:.0f}% 就賣"
    return {"cost": cost, "peak": peak, "exit": max(limit, support), "support": support > limit, "why": why,
            "add": None if held["added"] else first * (1 + ADD_AT)}


def exit_word(at):
    return "停利" if at["exit"] > at["cost"] else "停損"


def _log(book, day, action, code, name, reason, ret=None):
    book["log"] = (book["log"] + [{"day": day, "action": action, "code": code, "name": name,
                                   "reason": reason, "ret": ret}])[-60:]


def _opening(row):
    """相對前一天（交易所參考價）的開盤漲跌；沒有開盤價的舊資料用收盤。"""
    price = row[4] if len(row) > 4 and row[4] else row[1]
    return price * (1 + row[0]) / row[1] - 1, price


def step(book, day, snapshot):
    """走一個交易日：開盤成交前一天的訊號，收盤再檢查停損和大盤。"""
    rows, holdings = snapshot["r"], book["holdings"]
    jump = {}
    for code, held in holdings.items():
        row = rows.get(code)
        held["today"] = row[0] if row else 0.0
        if row:
            jump[code] = _opening(row)[0]
            held["value"] *= 1 + jump[code]
            held["growth"] *= 1 + jump[code]

    waiting = {}
    for code, reason in book["sell"].items():
        held = holdings.get(code)
        if not held:
            continue
        if jump.get(code, -1) <= -LIMIT:
            waiting[code] = reason          # 開盤就跌停或停止交易，賣不掉
            continue
        book["cash"] += held["value"] * (1 - SELL_COST)
        _log(book, day, "sell", code, held["name"], reason, _gain(held))
        book["done"].append(round(_gain(held), 4))
        del holdings[code]
    for pick in book["buy"]:
        row = rows.get(pick["code"])
        up, price = _opening(row) if row else (LIMIT, None)
        amount = min(equity(book) / book["size"] * FIRST, book["cash"])
        if up >= LIMIT or amount <= 0.02 * equity(book) or len(holdings) >= book["size"]:
            continue                        # 開盤就漲停買不到，放掉不追
        book["cash"] -= amount
        past = [round(level / (1 + up), 4) for level in pick.get("back") or []]
        holdings[pick["code"]] = dict({k: v for k, v in pick.items() if k != "back"}, day=day, close=price,
                                      value=amount * (1 - BUY_COST), growth=1.0, base=1.0, peak=1.0, added=None,
                                      today=row[0], path=past)
        _log(book, day, "buy", pick["code"], pick["name"], reason_for(pick))
    for code in book["add"]:
        held = holdings.get(code)
        amount = min(equity(book) / book["size"] * ADD, book["cash"])
        if not held or code in waiting or jump.get(code, LIMIT) >= LIMIT or amount <= 0.02 * equity(book):
            continue
        shares, more = held["value"] / held["growth"], amount * (1 - BUY_COST) / held["growth"]
        book["cash"] -= amount
        held["value"] += amount * (1 - BUY_COST)
        held["base"] = (held["base"] * shares + held["growth"] * more) / (shares + more)
        held["added"] = day
        _log(book, day, "add", code, held["name"], f"比第一次買進漲 {ADD_AT * 100:.0f}% 以上，加碼三成")

    for code, held in holdings.items():     # 開盤走到收盤
        row = rows.get(code)
        if row:
            move = row[1] / _opening(row)[1]
            held["value"] *= move
            held["growth"] *= move
            held["close"] = row[1]
        held["peak"] = max(held["peak"], held["growth"])
        held["locked"] = _trail(held) == LOCK_TRAIL     # 先記住，之後加碼墊高成本也不會又放寬
        held["path"] = (held["path"] + [round(held["growth"], 4)])[-30:]
    book["sell"], book["buy"], book["add"] = waiting, [], []
    book["index"] = (book["index"] + [snapshot["i"]])[-60:]
    book["curve"] = (book["curve"] + [[day, round(equity(book), 5), snapshot["i"]]])[-1200:]

    book["market_ok"] = market_strong(book["index"])
    for code, held in holdings.items():
        if code in book["sell"]:
            continue
        if not book["market_ok"]:
            book["sell"][code] = "大盤轉弱，全部先出場"
        elif _gain(held) <= -STOP:
            book["sell"][code] = f"比平均成本低超過 {STOP * 100:.0f}%，停損"
        elif held["growth"] <= held["peak"] * (1 - _trail(held)):
            book["sell"][code] = f"從最高點回落超過 {_trail(held) * 100:.0f}%，" + ("停利" if _gain(held) > 0 else "停損")
        elif _broke_support(held):
            book["sell"][code] = f"收盤跌破前 {SUPPORT_DAYS} 天最低收盤，" + ("停利" if _gain(held) > 0 else "停損")
        elif not held["added"] and held["growth"] >= 1 + ADD_AT:
            book["add"].append(code)


def rebalance(book, day, ranked):
    """選股日：強的續抱、掉出前 30 名的賣、空位補上。"""
    book["signal_day"] = day
    size = book["size"]
    buyable = [p for p in ranked[:KEEP_PLACE] 
               if p["ret60"] <= MAX_RUN and p["turnover"] >= BUY_VALUE_M and p.get("above", True)]     # 漲過頭、成交太少、跌破季線的不買
    if not book["market_ok"]:
        book["watch"], book["buy"] = buyable[:size], []
        return
    book["watch"] = []
    by_code = {p["code"]: p for p in ranked}
    for code, held in book["holdings"].items():
        now = by_code.get(code)
        if now:
            held.update(place=now["place"], ret60=now["ret60"], rev=now["rev"], p=now["p"])
        if code in book["sell"]:
            continue
        if not now:
            book["sell"][code] = ("股價超出 10–1000 元的範圍" if not 10 <= held["close"] <= 1000
                                  else "成交金額不到 1 億，或資料不齊")
        elif now["place"] > KEEP_PLACE:
            book["sell"][code] = f'排名掉到第 {now["place"]} 名'
    book["add"] = [code for code in book["add"] if code not in book["sell"]]
    staying = set(book["holdings"]) - set(book["sell"])
    book["buy"] = [p for p in buyable if p["code"] not in book["holdings"]][:size - len(staying)]


def new_book(day, history, size=SIZES[0]):
    closes = [d["i"] for d in history[-60:]]
    return {"size": size, "cash": 1.0, "holdings": {}, "sell": {}, "buy": [], "add": [], "watch": [], "log": [], "done": [], "index": closes,
            "curve": [[day, 1.0, closes[-1]]], "market_ok": market_strong(closes), "signal_day": None}


# ── 選股日：每週最後一個交易日 ──

def _weekday(day):
    return day.weekday() < 5


def next_pick(day: str, is_trading_day=_weekday) -> date:
    """day 之後的下一個選股日。週五休市就提前到那週最後一個交易日，整週休市就再往後一週。"""
    after = datetime.strptime(day, "%Y%m%d").date()
    friday = after + timedelta(days=4 - after.weekday())
    while True:
        for back in range(5):
            text = friday - timedelta(days=back)
            if text > after and is_trading_day(text):
                return text
        friday += timedelta(days=7)


def pick_due(days, signal_day, closed=(), is_trading_day=_weekday):
    """上次選股之後，已經有一週收完了。closed 是查過確定沒開盤的日子（例如臨時停市）。"""
    week = lambda text: datetime.strptime(text, "%Y%m%d").date().isocalendar()[:2]
    still = lambda d: is_trading_day(d) and d.strftime("%Y%m%d") not in closed
    ends = [d for d, after in zip(days, days[1:]) if week(d) != week(after)]
    if week(next_pick(days[-1], still).strftime("%Y%m%d")) != week(days[-1]):
        ends.append(days[-1])
    return bool(ends) and ends[-1] > signal_day


def schedule(state, now: datetime, is_trading_day=_weekday):
    """主卡上的更新時間：[(標題, 內容)]，以及頁面最晚什麼時候要重新讀。"""
    applied, closed = state["applied"], set(state.get("closed") or [])
    signal_day = next(iter(state["books"].values()))["signal_day"]
    is_open = lambda d: is_trading_day(d) and d.strftime("%Y%m%d") not in closed
    word = lambda d: ("今天 " if d == now.date() else "明天 " if d == now.date() + timedelta(days=1) else "") + _day_word(d)
    clock = f"{READY_AT:%H:%M}"
    coming = datetime.strptime(applied, "%Y%m%d").date() + timedelta(days=1)
    while not is_open(coming):
        coming += timedelta(days=1)
    ready = datetime.combine(coming, READY_AT)
    pick = next_pick(applied, is_open)
    if pick_due([applied], signal_day, closed, is_trading_day):
        rows, until = [("選股", f"{_md(applied)} 收盤已更新，名單還在整理，好了會自動換上")], now + timedelta(minutes=2)
    elif now >= ready:
        what = "選股" if pick == coming else "更新"
        rows, until = [(what, f"還在等{word(coming)}的收盤資料，到了會自動更新")], now + timedelta(minutes=2)
    elif pick == coming:
        rows, until = [("下次選股", f"{word(pick)}約 {clock} 後更新")], ready
    else:
        rows, until = [("下次更新", f"{word(coming)}約 {clock} 後"), ("下次選股", f"{word(pick)}約 {clock} 後")], ready
    stamp = state.get("updated")
    rows.append(("上次更新", f"{_md(stamp[:8])} {stamp[9:]}" if stamp else f"{_md(applied)} 收盤後"))
    return rows, until


def news_for(book, day, was_strong, is_trading_day=_weekday):
    """這個收盤日要通知的事：大盤轉強或轉弱、下一個交易日要買、加碼、賣的股票。"""
    out = []

    def tell(key, title, detail, **more):
        out.append({"day": f"{day[:4]}-{day[4:6]}-{day[6:]}", "event_key": key, "title": title, "detail": detail, **more})

    gain = lambda held: f'{"賺" if _gain(held) > 0 else "賠"} {abs(_gain(held)) * 100:.1f}%'
    if book["market_ok"] and not was_strong:
        tell("strong", "大盤轉強", "收盤站上月線，月線也在季線上。" + (
            "今天就是選股日。" if book["signal_day"] == day else f"{_day_word(next_pick(day, is_trading_day))}收盤選股，選到才會通知買進。"))
    elif was_strong and not book["market_ok"]:
        tell("weak", "大盤轉弱", "手上的全部先出場，等轉強再買。" if book["holdings"] else "先不買，等轉強。")
    for code, reason in book["sell"].items():
        held = book["holdings"].get(code)
        if held:
            tell("sell:" + code, f'賣出 {held["name"]} {code}', f'{reason}。收盤 {_price(held["close"])}，{gain(held)}。', code=code, brief=f'{held["name"]}，{gain(held)}')
    for pick in book["buy"]:
        at = _fresh_levels(pick)
        tell("buy:" + pick["code"], f'買進 {pick["name"]} {pick["code"]}',
             f'收盤 {_price(pick["close"])}，先買七成。跌破 {_price(at["exit"])} 停損。', code=pick["code"], brief=f'{pick["name"]}，跌破 {_price(at["exit"])} 停損')
    for code in book["add"]:
        held = book["holdings"][code]
        tell("add:" + code, f'加碼 {held["name"]} {code}', f'收盤 {_price(held["close"])}，比第一次買進漲 {ADD_AT * 100:.0f}% 以上，再買三成。', code=code, brief=f'{held["name"]}，再買三成')
    return out


def push_text(news):
    """手機通知：標題講要做什麼，內文一句一行；好幾則合成一則時一檔一行。"""
    if len(news) == 1:
        title = re.sub(r" \d{4,6}[A-Z]?$", "", news[0]["title"])      # 代號點開就看得到
        return f"波段 {title}", push_layout.lines(*[bit for bit in re.split(r"[。，]", news[0]["detail"]) if bit])
    acts = {"sell": "賣", "buy": "買", "add": "加碼"}
    kinds = [item["event_key"].split(":")[0] for item in news]
    counts = [f"{word} {kinds.count(kind)} 檔" for kind, word in acts.items() if kind in kinds]
    market = [item["title"] for item in news if item["event_key"] in ("strong", "weak")]
    rows = [f'{acts[kind]} {item.get("brief") or item["title"].split(" ")[1]}' for kind, item in zip(kinds, news) if kind in acts]
    return "波段 " + "，".join(market + ["、".join(counts)]), push_layout.rows(rows, "檔")


def refresh_quotes(books, history):
    """名單和要買的股票還沒進帳：股價換成最新收盤，並算好近 20 天走勢（今天是 1）供支撐用。

    history：最近 20 個交易日的快照，由舊到新。
    """
    days = [snapshot["r"] for snapshot in history]
    for book in books.values():
        for pick in book["watch"] + book["buy"]:
            code = pick["code"]
            if code not in days[-1]:
                continue
            pick["today"], pick["close"] = days[-1][code][:2]
            level, back = 1.0, [1.0]
            for rows in days[:0:-1]:
                level /= 1 + (rows[code][0] if code in rows else 0)
                back.insert(0, round(level, 5))
            pick["back"] = back


# ── 排程 ──

def update(state, now: datetime, store, http, day_budget=4, month_budget=2, is_trading_day=_weekday):
    """做一小段工作並回傳新的 state。store 需有 load(key)、save(key, payload)、delete(key)。

    一次最多抓 day_budget 天與 month_budget 個月，免費主機也吃得下；
    第一次上線要分好幾次才補齊 61 天。
    """
    state = dict(state or {})
    have = set(state.get("days") or [])
    closed = set(state.get("closed") or [])
    last = now.date() if now.time() >= READY_AT else now.date() - timedelta(days=1)

    wanted, cursor = [], last
    for _ in range(130):
        text = cursor.strftime("%Y%m%d")
        if cursor.weekday() < 5 and text not in closed:
            wanted.append(text)
        if len(wanted) >= WINDOW:
            break
        cursor -= timedelta(days=1)
    missing = [d for d in wanted if d not in have]
    for text in missing[:day_budget]:
        try:
            snapshot = fetch_day(datetime.strptime(text, "%Y%m%d").date(), http)
        except Exception as exc:        # 一天抓不到不擋其他天，下次再試
            print(f"波段清單 {text} 收盤暫時抓不到：{type(exc).__name__}", flush=True)
            continue
        if snapshot.get("closed"):
            # 當天的「查無資料」可能只是還沒公布，隔天再認定休市。
            if text != now.strftime("%Y%m%d"):
                closed.add(text)
            continue
        store.save(day_key(text), snapshot)
        have.add(text)
    state["closed"] = sorted(closed)[-60:]
    state["days"] = sorted(have)[-KEEP_DAYS:]
    for old in sorted(have)[:-KEEP_DAYS]:
        store.delete(day_key(old))

    days = state["days"]
    ready = [d for d in wanted if d not in closed]
    state["collected"] = sum(d in have for d in ready)
    if len(ready) < WINDOW or any(d not in have for d in ready):
        return state

    books = state.get("books") or {}
    stage = lambda: (state.get("applied"), next((b["signal_day"] for b in books.values()), None))
    before = stage()
    lead = books.get(str(SIZES[0]))         # 通知以頁面預設的 3 檔為準
    was_strong = lead["market_ok"] if lead else None
    if books:
        for text in days:
            if text > state["applied"]:
                snapshot = store.load(day_key(text))
                for book in books.values():
                    step(book, text, snapshot)
        state["applied"] = days[-1]
    signal_day = next((book["signal_day"] for book in books.values()), None)
    changed = state.get("rules") != RULES and not any(b["holdings"] or b["buy"] for b in books.values())
    if not books or changed or pick_due(days, signal_day, closed, is_trading_day):
        months = revenue_months(days[-1])
        absent = [m for m in months if not store.load(rev_key(m))]
        for month in absent[:month_budget]:
            store.save(rev_key(month), fetch_revenue(month, http))
        if len(absent) <= month_budget:
            history = [store.load(day_key(d)) for d in days[-WINDOW:]]
            ranked = rank_all(history, [store.load(rev_key(m)) for m in months])
            books = books or {str(size): new_book(days[-1], history, size) for size in SIZES}
            for book in books.values():
                rebalance(book, days[-1], ranked)
            state["applied"], state["rules"] = days[-1], RULES
    if stage() != before:
        state["updated"] = now.strftime("%Y%m%d %H:%M")         # 有新收盤或新名單才算更新，重開機重跑不算
    if books:
        state["books"] = books
        if state["applied"] == days[-1]:
            refresh_quotes(books, [store.load(day_key(d)) for d in days[-SUPPORT_DAYS:]])
    if lead:
        # 選股可能比收盤晚幾分鐘才算完，同一天再跑一次時只補上新的
        old = state.get("news") or []
        seen = {(n["day"], n["event_key"]) for n in old}
        state["news"] = ([n for n in news_for(lead, days[-1], was_strong, is_trading_day) if (n["day"], n["event_key"]) not in seen] + old)[:60]
    return state


# ── 畫面 ──

# 五年回測：各年報酬、換不同天開始時最慘的回落（%）、賺錢的比例（%）。
BACKTEST_END = "12/21"         # 2026 年只測到這天，規則和大盤都是
MARKET_YEARS = (("2022", -22), ("2023", 27), ("2024", 28), ("2025", 26), ("2026", 36))
BACKTEST = {3: ((-5, 86, 101, 39, 64), 27, 50), 5: ((-3, 60, 91, 42, 36), 23, 47), 10: ((1, 40, 53, 32, 34), 18, 45)}
OTHER_DAYS = {3: 33, 5: 29, 10: 23}       # 改在週一到週四選，四天的平均年化

CSS = """
.sw{font-family:var(--rd-num,inherit);color:var(--ink,#1D2939)}
.sw *{box-sizing:border-box}.sw .up{color:#D93025}.sw .down{color:#0B8F55}
.sw-hero{position:relative;overflow:hidden;border-radius:20px;padding:18px 18px 16px;margin:10px 0 14px;color:#fff;background:linear-gradient(140deg,#10283F 0%,#1B4D73 62%,#2B7391 100%);box-shadow:0 14px 30px rgba(16,40,63,.24)}
.sw-beta{display:flex;align-items:center;gap:8px;margin:10px 2px 0;font-size:12px;font-weight:500;color:var(--muted,#667085)}
.sw-beta b{flex:none;padding:3px 9px;border-radius:99px;font-size:12px;font-weight:700;background:#FFF1D6;color:#8A5300;-webkit-text-fill-color:#8A5300}
.sw-trial{margin:10px 0 0;font-size:13px;line-height:1.5;color:var(--muted,#667085)}
.sw-hero.is-out{background:linear-gradient(140deg,#252B34 0%,#414C59 70%,#5B6875 100%)}
.sw-hero small{display:block;font-size:12px;font-weight:500;color:rgba(255,255,255,.74)}
.sw-hero h3{margin:4px 0 6px;font-size:32px;line-height:1.2;font-weight:800;color:#fff;letter-spacing:.01em}
.sw-hero p{margin:0;font-size:13px;line-height:1.55;color:rgba(255,255,255,.88)}
.sw-vs{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0 0}.sw-vs i{display:inline-block;width:14px;height:3px;margin:0 6px 3px 0;border-radius:2px;background:rgba(255,255,255,.5)}.sw-vs i.me{background:#8FD3F0}
.sw-vs b{display:block;margin-top:2px;font-size:24px;font-weight:800;color:#fff}
.sw-curve{display:block;width:100%;height:64px;margin-top:8px}
.sw-nums{display:grid;grid-template-columns:repeat(5,auto);justify-content:space-between;gap:6px;margin:12px 0 0}.sw-nums b{display:block;margin-top:2px;font-size:15px;font-weight:700}.sw-hero .sw-few{margin-top:8px}
.sw-now{margin:14px 0 0;padding:13px 0 0;border-top:1px solid rgba(255,255,255,.2)}.sw-now b{display:block;margin:0 0 2px;font-size:17px;font-weight:800}
#swing-list .sw-hero em{font-style:normal;color:#fff!important;-webkit-text-fill-color:#fff!important}#swing-list .sw-hero em.up{color:#FF9C92!important;-webkit-text-fill-color:#FF9C92!important}#swing-list .sw-hero em.down{color:#7FE0B0!important;-webkit-text-fill-color:#7FE0B0!important}
.sw-curve path{fill:none;stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round;vector-effect:non-scaling-stroke;stroke-dasharray:1;animation:sw-draw 1.1s ease-out both}
@keyframes sw-draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}
.sw-next{display:grid;grid-template-columns:auto 1fr;gap:5px 12px;margin:12px 0 0;font-size:13px;line-height:1.45}.sw-next dt{color:rgba(255,255,255,.7)}.sw-next dd{margin:0;font-weight:600;color:#fff}
.sw-card{background:var(--sw-paper,#fff);border:1px solid var(--sw-line,#E1E6EC);border-radius:18px;padding:14px 16px 6px;margin:0 0 14px}
.sw-card>h4{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:0 0 10px;font-size:15.5px;font-weight:700;color:inherit}
.sw-card>h4 small,.sw-note{font-size:12px;font-weight:500;color:var(--ink-soft,#667085)}
.sw-calm{padding:12px;margin:0 0 8px;border-radius:14px;background:#F1F4F7;color:#344054;font-size:14px;font-weight:700}
.sw-ar{width:1em;height:1.1em;fill:currentColor;vertical-align:-.12em}.sw-ar+.sw-ar{margin-left:1px}.sw-do i{display:block;margin-bottom:-3px;font-style:normal;font-size:15px;line-height:1}
.sw-lv small i{margin-right:4px;font-style:normal;font-size:14px}.sw-log b>span{white-space:nowrap}.sw-log .sw-ar{width:.8em;height:.9em;margin-right:2px}.sw-log .sw-ar+.sw-ar{margin-left:-2px}
#swing-list .sw-lv i.up{color:#D93025!important;-webkit-text-fill-color:#D93025!important}#swing-list .sw-lv i.down{color:#0B8F55!important;-webkit-text-fill-color:#0B8F55!important}
.sw-meter{position:relative;height:7px;margin:9px 0 5px;border-radius:4px;background:linear-gradient(90deg,#BFE5D2 0 33.3%,#EDF1F5 33.3%)}
.sw-meter i{position:absolute;top:-3px;width:13px;height:13px;margin-left:-6.5px;border:3px solid #fff;border-radius:50%;background:#1F5C87;box-shadow:0 1px 5px rgba(16,40,63,.4)}
.sw-meter i.hot{background:#0B8F55}.sw-scale{display:flex;justify-content:space-between;font-size:11.5px;font-weight:500;color:#667085}
.sw-years{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:2px 0 8px;text-align:center}
.sw-bars{display:flex;justify-content:center;gap:4px;height:112px;position:relative}
.sw-bars i{position:relative;width:15px;height:100%}.sw-bars i:after{content:"";position:absolute;left:0;right:0;top:var(--t);height:var(--h);border-radius:3px;background:#AEBAC6;transform-origin:50% var(--o)}
.sw-bars i.me:after{background:#1F5C87}@keyframes sw-grow{from{transform:scaleY(0)}to{transform:none}}
.sw-years b{display:block;font-size:13px;font-weight:700}.sw-years small{display:block;font-size:11.5px;color:var(--ink-soft,#667085)}
.sw-key{display:inline-block;width:9px;height:9px;margin:0 4px 0 8px;border-radius:2px;background:#AEBAC6}.sw-key.me{background:#1F5C87}
.sw-step{position:relative;display:grid;grid-template-columns:34px minmax(0,1fr);gap:12px;padding:0 0 18px}
.sw-step>i{display:grid;place-items:center;width:34px;height:34px;border-radius:50%;background:#1F5C87;color:#fff;font-style:normal;font-size:15px;font-weight:800}
.sw-step:not(:last-child):before{content:"";position:absolute;left:16px;top:38px;bottom:4px;width:2px;border-radius:1px;background:var(--sw-line,#E1E6EC)}
.sw-step b{display:block;padding-top:6px;font-size:15px;font-weight:700}.sw-step p,.sw-q p{margin:4px 0 0;font-size:13px;line-height:1.65;color:#526071}
.sw-fac{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin:10px 0 0}.sw-fac>div{padding:9px 10px;border-radius:11px;background:#EAF1F7}
.sw-fac b{padding:0;font-size:14px}.sw-fac small{display:block;margin-top:2px;font-size:12px;line-height:1.45;color:#526071}
.sw-chips{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 0}.sw-chips span{padding:5px 10px;border-radius:9px;background:#F1F4F7;font-size:12.5px;font-weight:700;color:#344054}
.sw-chips.out span{background:#E8F6EF;color:#0A6B40}
.sw-q{border-top:1px solid var(--sw-line,#EDF0F4)}.sw-q:first-of-type{border-top:0}.sw-q p{margin:0 0 14px}
.sw-q>summary{display:flex;justify-content:space-between;align-items:center;gap:10px;min-height:46px;font-size:14px;font-weight:700;cursor:pointer;list-style:none}
.sw-q>summary::-webkit-details-marker{display:none}.sw-q>summary:after{content:"";flex:none;width:8px;height:8px;margin-right:4px;border:solid #8290A0;border-width:0 2px 2px 0;transform:rotate(45deg)}.sw-q[open]>summary:after{transform:rotate(225deg)}
:root[data-ui-theme=night] .sw-fac>div{background:#223240}:root[data-ui-theme=night] .sw-chips span{background:#223240;color:#DCE6EE}:root[data-ui-theme=night] .sw-chips.out span{background:#133326;color:#7FDDB2}
:root[data-ui-theme=night] #swing-list :is(.sw-step p,.sw-q p,.sw-fac small){color:#A9B8C6!important;-webkit-text-fill-color:#A9B8C6!important}
.sw-gate{display:grid;grid-template-columns:26px minmax(0,1fr) auto;gap:11px;align-items:center;padding:11px 0;border-top:1px solid var(--sw-line,#EDF0F4)}
.sw-gate>i{display:grid;place-items:center;width:26px;height:26px;border-radius:50%;background:#8290A0;color:#fff;font-style:normal;font-size:13px;font-weight:800}.sw-gate.ok>i{background:#1F5C87}
.sw-gate b{font-size:15px;font-weight:700}.sw-gate p{display:flex;justify-content:space-between;gap:8px;margin:0;font-size:12.5px;color:var(--ink-soft,#526071)}.sw-gate em{min-width:62px;text-align:right;font-style:normal;font-size:14px;font-weight:800;white-space:nowrap}
.sw-gbar{position:relative;height:8px;margin:7px 0 6px;border-radius:4px;background:var(--sw-line,#E8EDF2)}.sw-gbar:after{content:"";position:absolute;left:70%;top:-3px;width:2px;height:14px;border-radius:1px;background:var(--ink,#1D2939)}
.sw-gbar u{display:block;height:100%;border-radius:4px;background:#A9B6C3;transform-origin:left;animation:sw-wide .42s cubic-bezier(.22,.8,.26,1) both}.sw-gate.ok .sw-gbar u{background:#1F5C87}
@layer sbstyle{:root:is([data-ui-theme=night],[data-ui-theme=neon]) #app-page-content #swing-list summary .up{color:#FF7A70!important;-webkit-text-fill-color:#FF7A70!important}:root:is([data-ui-theme=night],[data-ui-theme=neon]) #app-page-content #swing-list summary .down{color:#4FCB94!important;-webkit-text-fill-color:#4FCB94!important}}
:root[data-ui-theme=night] .sw-gate.ok .sw-gbar u{background:#69B7DE}
.sw-log{display:grid;grid-template-columns:46px 42px minmax(0,1fr) auto;gap:8px;padding:9px 0;border-top:1px solid var(--sw-line,#EDF0F4);font-size:13px}
.sw-log small{display:block;color:var(--ink-soft,#667085);font-size:12px}
.sw-note{line-height:1.7;margin:0 4px 16px}
:root[data-ui-theme=night] .sw{--sw-paper:#17232E;--sw-line:#2A3947}
#swing-list .sw-hero :is(h3,b){color:#fff!important;-webkit-text-fill-color:#fff!important}
#swing-list .sw-hero :is(small,p){color:rgba(255,255,255,.8)!important;-webkit-text-fill-color:rgba(255,255,255,.8)!important}
:root[data-ui-theme=night] #swing-list :is(.sw-scale span,.sw-trial){color:#A9B8C6!important;-webkit-text-fill-color:#A9B8C6!important}
:root[data-ui-theme=night] #swing-list .up{color:#FF7A70!important;-webkit-text-fill-color:#FF7A70!important}:root[data-ui-theme=night] #swing-list .down{color:#4FCB94!important;-webkit-text-fill-color:#4FCB94!important}
:root[data-ui-theme=night] #swing-list .sw-calm{background:#223240;color:#E6EDF3!important}
:root[data-ui-theme=night] #swing-list .sw-meter{background:linear-gradient(90deg,#1F6B4B 0 33.3%,#2A3947 33.3%)}
:root[data-ui-theme=night] #swing-list :is(.sw-bars i.me:after,.sw-key.me){background:#69B7DE}

@keyframes sw-wide{from{transform:scaleX(0)}to{transform:none}}
#swing-list .wbk-canvas{height:342px}
#swing-list{touch-action:pan-x pan-y}
.sw-row{display:flex;align-items:center;gap:12px;min-height:62px;padding:9px 0}.sw-k,div.sw-row{border-top:1px solid var(--sw-line,#EDF0F4)}
#swing-list .sw-k{margin:0;padding:0;border-width:1px 0 0;border-radius:0;background:none;box-shadow:none}
#swing-list summary.sw-row{margin:0;padding:9px 0!important;border:0;background:none!important;box-shadow:none!important;list-style:none;cursor:pointer}
#swing-list summary.sw-row::-webkit-details-marker{display:none}#swing-list summary.sw-row:before{display:none}
#swing-list summary.sw-row:after{content:"";position:static!important;inset:auto!important;flex:none;width:7px;height:7px;margin:0 3px 0 0!important;border:solid #98A5B3;border-width:0 2px 2px 0;background:none;transform:translateY(-2px) rotate(45deg)}
#swing-list .sw-k[open]>summary.sw-row:after{transform:translateY(2px) rotate(225deg)}
.sw-no{flex:none;width:22px;white-space:nowrap;font-style:normal;font-size:16px;font-weight:700;color:#8290A0;text-align:center}
.sw-do{display:grid;flex:none;place-items:center;align-content:center;width:44px;height:42px;border-radius:11px;font-style:normal;font-size:12px;font-weight:700;white-space:nowrap}
#swing-list .sw-do{padding:0;color:#fff!important;-webkit-text-fill-color:#fff!important}.sw-do.sell{background:#0B8F55}.sw-do.buy{background:#D93025}
.sw-who{flex:1;min-width:0}.sw-who b{display:block;font-size:15.5px;font-weight:700;color:var(--ink,#1D2939)}
.sw-row small{display:block;margin-top:1px;font-size:12px;line-height:1.45;font-weight:500;color:var(--muted,#667085)}
.sw-px{flex:none;min-width:62px;text-align:right;white-space:nowrap}.sw-px data,.sw-px b{display:block;font-size:17px;line-height:1.35;font-weight:700;color:var(--ink,#1D2939)}
.sw-in{padding:0 0 16px}.sw-in .sw-trial{margin:0 0 10px;font-size:12px}.sw-in .sw-meter{margin-top:14px}[data-flow]{min-height:40px}[data-flow]>small{font-size:12px;color:var(--muted,#667085)}
.sw-lv{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:10px 0 12px}.sw-lv>div{padding:8px 4px;border-radius:11px;background:#F1F4F7;text-align:center}
.sw-lv b{display:block;white-space:nowrap;margin:1px 0;font-size:15px;font-weight:800}.sw-lv small{display:block;font-size:11px;line-height:1.35;font-weight:500;color:#667085}
.sw-lv .stop{background:#E8F6EF}.sw-lv .add{background:#FDEDEB}.sw-lv .take{background:#FFF4E0}
:root[data-ui-theme=night] .sw-lv>div{background:#223240}:root[data-ui-theme=night] .sw-lv .stop{background:#133326}:root[data-ui-theme=night] .sw-lv .add{background:#3B1D1D}:root[data-ui-theme=night] .sw-lv .take{background:#3A2C12}
:root[data-ui-theme=night] #swing-list .sw-lv small{color:#B7C5D1!important;-webkit-text-fill-color:#B7C5D1!important}
#swing-list .wbk-level.wbk-s-up{stroke:var(--up)}#swing-list .wbk-level.wbk-s-down{stroke:var(--down)}#swing-list .wbk-level.wbk-s-amber{stroke:var(--st-warn,#B25E00)}
.sw-flow{margin:10px 0 0;padding:10px 12px;border-radius:12px;background:#F6F8FA}
.sw-flow-h{display:flex;justify-content:space-between;align-items:baseline;gap:8px}.sw-flow small{font-size:12px;font-weight:500;color:#667085}
.sw-flow-h b{font-size:14px;font-weight:800;white-space:nowrap}.sw-flow svg{display:block;width:100%;height:54px;margin:6px 0}
.sw-flow line{stroke:#C5CED8;stroke-width:1;vector-effect:non-scaling-stroke}.sw-flow .b-up{fill:#D93025}.sw-flow .b-down{fill:#0B8F55}.sw-flow .old{opacity:.42}
.sw-flow-w{display:flex;justify-content:space-between;gap:6px}.sw-flow-w span{font-size:12px;font-weight:500;color:#526071;white-space:nowrap}.sw-flow-w b{font-weight:700}
:root[data-ui-theme=night] .sw-flow{background:#1E2D3A}:root[data-ui-theme=night] .sw-flow line{stroke:#3B4D5E}:root[data-ui-theme=night] .sw-flow .b-up{fill:#FF7A70}:root[data-ui-theme=night] .sw-flow .b-down{fill:#4FCB94}
:root[data-ui-theme=night] #swing-list :is(.sw-flow small,.sw-flow-w span){color:#A9B8C6!important;-webkit-text-fill-color:#A9B8C6!important}
.sw-month small{display:block;white-space:nowrap}.sw-month{display:grid;grid-template-columns:62px 1fr 1fr 40px;gap:8px;align-items:center;padding:9px 0;border-top:1px solid var(--sw-line,#EDF0F4);font-size:13px;font-weight:500}
.sw-month em{justify-self:end;font-style:normal;font-size:14px;font-weight:800}
.sw-pick{position:absolute;opacity:0;pointer-events:none}.sw-panel,.sw-mode{display:none}
.sw-sizes.two{grid-template-columns:1fr 1fr}
#sw-mode-week:checked~.sw-mode[data-mode=week],#sw-mode-month:checked~.sw-mode[data-mode=month]{display:block}
#stockbot-app #app-page-content #swing-list :is(#sw-mode-week:checked~.sw-sizes label[for=sw-mode-week],#sw-mode-month:checked~.sw-sizes label[for=sw-mode-month]){background:#1F5C87!important;color:#fff!important;-webkit-text-fill-color:#fff!important}
#sw-mode-week:focus-visible~.sw-sizes label[for=sw-mode-week],#sw-mode-month:focus-visible~.sw-sizes label[for=sw-mode-month]{outline:2px solid #69B7DE;outline-offset:2px}
.sw-sizes{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin:10px 0 0;padding:4px;border-radius:14px;background:#E8EDF2}
.sw-sizes label{display:grid;place-items:center;min-height:40px;border-radius:11px;font-size:14px;font-weight:700;color:#526071;cursor:pointer}
:root[data-ui-theme=night] .sw-sizes{background:#223240}:root[data-ui-theme=night] .sw-sizes label{color:#A9B8C6}
#sw-size-3:checked~.sw-panel[data-size="3"]{display:block}
#stockbot-app #app-page-content #swing-list #sw-size-3:checked~.sw-sizes label[for=sw-size-3]{background:#1F5C87!important;color:#fff!important;-webkit-text-fill-color:#fff!important}
#sw-size-3:focus-visible~.sw-sizes label[for=sw-size-3]{outline:2px solid #69B7DE;outline-offset:2px}
#sw-size-5:checked~.sw-panel[data-size="5"]{display:block}
#stockbot-app #app-page-content #swing-list #sw-size-5:checked~.sw-sizes label[for=sw-size-5]{background:#1F5C87!important;color:#fff!important;-webkit-text-fill-color:#fff!important}
#sw-size-5:focus-visible~.sw-sizes label[for=sw-size-5]{outline:2px solid #69B7DE;outline-offset:2px}
#sw-size-10:checked~.sw-panel[data-size="10"]{display:block}
#stockbot-app #app-page-content #swing-list #sw-size-10:checked~.sw-sizes label[for=sw-size-10]{background:#1F5C87!important;color:#fff!important;-webkit-text-fill-color:#fff!important}
#sw-size-10:focus-visible~.sw-sizes label[for=sw-size-10]{outline:2px solid #69B7DE;outline-offset:2px}
@media(prefers-reduced-motion:reduce){.sw *,.sw *:after{animation:none!important}}
"""


def _pct(value, digits=1):
    cls = "up" if value > 0.0005 else "down" if value < -0.0005 else "flat"
    return f'<span class="{cls}" style="display:inline;font:inherit">{value * 100:+.{digits}f}%</span>'


def _day_word(day):
    return f'{day.month}/{day.day}（{"一二三四五六日"[day.weekday()]}）'


def _md(day):
    return f"{int(day[4:6])}/{int(day[6:])}"


def _ret60_text(pick):
    return f'60 天{"漲" if pick["ret60"] >= 0 else "跌"} {abs(pick["ret60"]) * 100:.0f}%'


def reason_for(pick):
    """為什麼在名單上：三項各贏過多少股票。"""
    ranks = pick["p"]
    rev = pick["rev"]
    return "・".join((
        _ret60_text(pick),
        f"波動前 {max(round((1 - ranks[1]) * 100), 1)}%",
        "營收一年新高" if rev >= 0.9999 else f"營收是高點的 {rev * 100:.0f}%"))


def _line(values, width, height, low=None, high=None):
    low = min(values) if low is None else low
    high = max(values) if high is None else high
    span = (high - low) or 1
    last = max(len(values) - 1, 1)
    return "M" + "L".join(f"{n * width / last:.1f},{height - 3 - (v - low) / span * (height - 6):.1f}"
                          for n, v in enumerate(values))


_UP, _DOWN = (f'<svg class="sw-ar" viewBox="-1.5 -1.5 21 23" aria-hidden="true"><path d="{d}"/></svg>'
              for d in ("M9 0l9 10.5h-4.8V20H4.8v-9.5H0z", "M9 20l9-10.5h-4.8V0H4.8v9.5H0z"))
ARROW = {"buy": _UP, "add": _UP + _UP, "sell": _DOWN}      # 買進紅、加碼紅雙箭頭、賣出綠


def _trades(book, code, held=None):
    """這檔在模擬帳裡的買賣，標到 K 線上。"""
    marks = {(x["day"], x["action"]) for x in book["log"] if x["code"] == code}
    if held:
        marks |= {(day, kind) for day, kind in ((held["day"], "buy"), (held["added"], "add")) if day}
        if code in book["sell"]:
            marks.add((book["curve"][-1][0], "sell"))
    return [{"date": f"{day[:4]}-{day[4:6]}-{day[6:]}", "kind": kind} for day, kind in sorted(marks)]


def _action(kind, label, stock, code, reason, **more):
    arrow = ARROW["sell" if kind == "sell" else "add" if label == "加碼" else "buy"]
    return _row(stock, code, html.escape(reason), f'<em class="sw-do {kind}"><i aria-hidden="true">{arrow}</i>{label}</em>', **more)


def _row(stock, code, sub, lead="", gain=None, body="", marks=None, at=None):
    """名單的一列：左邊股票、右邊股價。有 body 的可以點開，法人和 K 線點開才讀。"""
    close, today = stock["close"], stock.get("today")
    text = f"{close:,.2f}" if close < 100 else f"{close:,.1f}".removesuffix(".0")
    limit = price_limits.state(close, None if today is None else today * 100, code)
    # data-live-*：開著頁面時由 live_quotes.JS 換成今天的價格，名次和訊號不變
    change = "收盤" if today is None else {"up": "漲停 ", "down": "跌停 "}.get(limit, "") + _pct(today)
    cells = (f'{lead}<div class="sw-who"><b>{html.escape(stock["name"])}</b><small>{html.escape(code)}・{sub}</small></div>'
             f'<div class="sw-px" data-live-box data-lim="{limit}"><data value="{close}" data-live-price>{text}</data><small data-live-pct>{change}</small></div>'
             + ("" if gain is None else f'<div class="sw-px"><b data-live-gain="{gain:.6f}" data-live-close="{close}">{_pct(gain)}</b><small>這筆賺賠</small></div>'))
    if not body:
        return f'<div class="sw-row" data-live="{html.escape(code)}">{cells}</div>'
    data = html.escape(json.dumps({"marks": marks or [], "exit": at and {
        "price": round(at["exit"], 2), "name": "支撐" if at["support"] else exit_word(at)}}), quote=True)
    return (f'<details class="sw-k" data-live="{html.escape(code)}" data-code="{html.escape(code)}" data-plan="{data}"><summary class="sw-row">{cells}</summary>'
            f'<div class="sw-in">{body}<div class="wbk"><div data-wbk="verdict" hidden></div><div data-wbk="chart"></div></div>'
            '<div data-flow><small>正在讀取法人買賣…</small></div></div></details>')


def _price(value):
    return f"{value:,.2f}" if value < 100 else f"{value:,.1f}"


def _mark(kind):
    return f'<i class="{"down" if kind == "sell" else "up"}">{ARROW[kind]}</i>' if kind else ""


def _levels_grid(at, held=True, trial=False):
    """展開後的點位四格。trial：沒有要買，只是試算。"""
    cost, word = "成本" if held else "試算買進" if trial else "買進", exit_word(at)
    arrows = {word: "sell", "買進": "buy", "試算買進": "buy", "加碼": "add"}
    cells = [(word, at["exit"], f"近 {SUPPORT_DAYS} 天最低，跌破就賣" if at["support"] else at["why"], "stop"),
             (cost, at["cost"], "平均價" if held else "最新收盤", ""),
             ("加碼", at["add"], "收盤站上再買三成" if at["add"] else "已加碼", "add"),
             ("最高收盤" if held else "漲到這裡", at["peak"] if held else min(at["exit"] / (1 - TRAIL), at["cost"] * (1 + LOCK_AT)), "再創高，出場價跟著升" if held else "出場價開始跟著升", "take")]
    grid = "".join(f'<div class="{cls}"><small>{_mark(arrows.get(name))}{name}</small><b>{_price(value) if value else "—"}</b><small>{note}</small></div>'
                   for name, value, note, cls in cells)
    return f'<div class="sw-lv">{grid}</div>'


def _lots(value):
    return ("買 " if value > 0 else "賣 " if value < 0 else "") + f"{abs(value):,.0f} 張"


def flow_card(rows):
    """法人近 20 天每日買賣超。rows：[(日期, 外資, 投信, 自營商)]，由舊到新，單位張。"""
    if not rows:
        return '<div class="sw-flow"><small>還沒有法人買賣資料</small></div>'
    totals = [sum(row[1:]) for row in rows]
    high, low = max(totals + [0]), min(totals + [0])
    span, step = (high - low) or 1, 320 / len(rows)
    zero = high / span * 52 + 1
    bars = "".join(
        f'<rect class="{"b-up" if v > 0 else "b-down"}{"" if n >= len(rows) - 5 else " old"}" x="{n * step + step * .14:.1f}" '
        f'y="{min(zero, zero - v / span * 52):.1f}" width="{step * .72:.1f}" height="{max(abs(v) / span * 52, 1):.1f}" rx="1.5"/>'
        for n, v in enumerate(totals))
    recent = rows[-5:]
    who = [sum(row[n] for row in recent) for n in (1, 2, 3)]
    net = sum(who)
    cells = "".join(f'<span>{name} <b class="{"up" if v > 0 else "down" if v < 0 else ""}">{_lots(v)}</b></span>'
                    for name, v in zip(("外資", "投信", "自營"), who))
    return (f'<div class="sw-flow"><div class="sw-flow-h"><small>法人近 {len(rows)} 天・到 {_md(rows[-1][0])}</small>'
            f'<b class="{"up" if net > 0 else "down" if net < 0 else ""}">近 {len(recent)} 天{_lots(net)}</b></div>'
            f'<svg viewBox="0 0 320 54" preserveAspectRatio="none" role="img" aria-label="法人近 {len(rows)} 天買賣超">'
            f'<line x1="0" x2="320" y1="{zero:.1f}" y2="{zero:.1f}"/>{bars}</svg><div class="sw-flow-w">{cells}</div></div>')


def _fresh_levels(pick):
    """還沒買的股票：假設用最新收盤價買進。"""
    return levels({"close": pick["close"], "growth": 1.0, "base": 1.0, "peak": 1.0, "added": None, "path": pick.get("back")})


def _hero(book, times=()):
    """最上面這張：先講贏或輸大盤多少，再講現在該做什麼。"""
    count, curve = len(book["holdings"]), book["curve"]
    if count:
        now, why = f"抱著 {count} 檔", "大盤多頭，照名單抱。"
        if not book["market_ok"]:
            now, why = "下個開盤日全部出場", "大盤轉弱，先把股票賣掉。"
    elif book["buy"]:
        now, why = f'下個開盤日進場 {len(book["buy"])} 檔', "大盤多頭，可以開始。"
    else:
        now, why = "現在空手", ("大盤還沒轉強，先不買。" if not book["market_ok"]
                              else "大盤已經轉強，等選股日再進場。")
    since = _md(curve[0][0])
    if len(curve) > 1:
        score = scoreboard(book)
        word, tone, gap = _verdict(score["mine"], score["market"])
        head = "和大盤平手" if word == "平手" else f'<em class="{tone}">{word}大盤 {abs(gap):.1f}%</em>'
        if not score["count"] and not count:
            # 一筆都沒買賣時，和大盤的差距只是大盤自己的漲跌，不能算規則贏了。
            head = "還沒進場，先不比輸贏"
        mine, market = [c[1] for c in curve], [c[2] / curve[0][2] for c in curve]
        low, high = min(mine + market), max(mine + market)
        done = score["count"]
        rate = lambda level: f"{(level - 1) * 100:+.1f}%" if abs(level - 1) >= 0.0005 else "0.0%"
        cells = [("買賣", f"{done} 筆"), ("賺錢比例", f'{score["wins"] / done * 100:.0f}%' if done else "—"),
                 ("平均賺", "—" if score["gain"] is None else f'{score["gain"] * 100:+.0f}%'),
                 ("平均賠", "—" if score["loss"] is None else f'{score["loss"] * 100:+.0f}%'),
                 ("最慘跌", f'{-score["drop"] * 100:.1f}%')]
        body = (f'<small>{since} 到 {_md(curve[-1][0])} 收盤</small><h3>{head}</h3>'
                f'<div class="sw-vs"><div><small><i class="me"></i>照規則做</small><b>{rate(mine[-1])}</b></div>'
                f'<div><small><i></i>大盤</small><b>{rate(market[-1])}</b></div></div>'
                f'<svg class="sw-curve" viewBox="0 0 320 64" preserveAspectRatio="none" role="img" aria-label="照規則做和大盤的走勢">'
                f'<path pathLength="1" stroke="rgba(255,255,255,.42)" d="{_line(market, 320, 64, low, high)}"/>'
                f'<path pathLength="1" stroke="#8FD3F0" d="{_line(mine, 320, 64, low, high)}"/></svg>'
                '<div class="sw-nums">' + "".join(f"<div><small>{name}</small><b>{value}</b></div>" for name, value in cells) + '</div>'
                + ("" if done >= 20 else f'<small class="sw-few">滿 20 筆買賣再下結論，現在 {done} 筆。</small>'))
    else:
        body = f'<small>{since} 開始記</small><h3>贏或輸大盤</h3><p>下一個交易日收盤後有第一筆。</p>'
    return (f'<div class="sw-hero{"" if book["market_ok"] else " is-out"}">{body}'
            f'<div class="sw-now"><b>{now}</b><p>{why}</p>'
            + (f'<dl class="sw-next">{"".join(f"<dt>{name}</dt><dd>{text}</dd>" for name, text in times)}</dl>' if times else "") + '</div></div>')


def _actions(book, foot=""):
    rows = []
    for code, reason in book["sell"].items():
        held = book["holdings"].get(code)
        if held:
            if held["today"] <= -LIMIT:
                reason += "。今天跌停，賣不掉就下個開盤日再賣"
            rows.append(_action("sell", "賣出", held, code, reason))
    for code in book["add"]:
        rows.append(_action("buy", "加碼", book["holdings"][code], code, f"比第一次買進漲 {ADD_AT * 100:.0f}% 以上，再買三成"))
    rows += [_action("buy", "買進", p, p["code"], _ret60_text(p), marks=_trades(book, p["code"]), at=_fresh_levels(p),
                     body=f'<p class="sw-trial">{reason_for(p)}</p>' + _levels_grid(_fresh_levels(p), False))
             for p in book["buy"]]
    body = "".join(rows) or '<div class="sw-calm">不用動。</div>'
    note = '<p class="sw-note">買進先買七成。點位先用收盤價算，開盤成交後會更新。</p>' if book["buy"] else ""
    return f'<div class="sw-card"><h4>下一個交易日要做的<small>{len(rows)} 個動作</small></h4>{body}{note}{foot}</div>'


def _top(book, pick, number):
    return _row(pick, pick["code"], _ret60_text(pick), f'<i class="sw-no">{number}</i>', marks=_trades(book, pick["code"]), at=_fresh_levels(pick),
                body=f'<p class="sw-trial">{reason_for(pick)}<br>還沒買，點位是假設用最新收盤買進。</p>'
                     + _levels_grid(_fresh_levels(pick), False, True))


def _holding(book, code, held):
    gain = _gain(held)
    at = levels(held)
    room = 1 - at["exit"] / held["close"]
    word = exit_word(at)
    left = "已碰到出場價" if room <= 0 else f"再跌 {room * 100:.0f}% {word}"
    locked = at["exit"] / at["cost"] - 1
    position = min(max((gain - locked) / 0.45, 0), 1) * 100        # 左端是出場價，越靠左越接近賣出
    room_text = f'<span data-live-room="{at["exit"]:.4f}" data-word="{word}">{left}</span>'
    return _row(held, code, room_text, gain=gain, marks=_trades(book, code, held), at=at,
                body=f'<p class="sw-trial">第 {held["place"]} 名・{_md(held["day"])} 買</p>'
                     f'<div class="sw-meter"><i class="{"hot" if room < 0.05 else ""}" style="left:{position:.0f}%"></i></div>'
                     f'<div class="sw-scale"><span style="margin:0">{word} {locked * 100:+.0f}%</span>'
                     f'<span style="margin:0">{left}</span></div>' + _levels_grid(at))


def _backtest(size):
    mine_years, worst, win = BACKTEST[size]
    top, bottom = 105, -25

    def bar(value, cls):
        return (f'<i class="{cls}" style="--t:{(top - max(value, 0)) / (top - bottom) * 100:.1f}%;'
                f'--h:{abs(value) / (top - bottom) * 100:.1f}%;--o:{"100%" if value >= 0 else "0%"}" title="{value:+d}%"></i>')
    years = "".join(f'<div><div class="sw-bars">{bar(mine, "me")}{bar(market, "")}</div><b>{mine:+d}%</b>'
                    f'<small>{market:+d}%</small><small>{year}</small></div>'
                    for mine, (year, market) in zip(mine_years, MARKET_YEARS))
    behind = "、".join(year for mine, (year, market) in zip(mine_years, MARKET_YEARS) if mine < market)
    behind += " 輸大盤。" if behind else ""
    return (f'<div class="sw-card"><h4>過去五年買 {size} 檔<small><i class="sw-key me"></i>規則<i class="sw-key"></i>大盤</small></h4>'
            f'<div class="sw-years">{years}</div>'
            f'<p class="sw-note" style="margin:0 0 8px">{behind}{MARKET_YEARS[-1][0]} 年只算到 {BACKTEST_END}。途中最慘從高點跌掉 {worst}%，買 100 次約賺 {win} 次。'
            f'週五選是五天裡成績最好的，改週一到週四選平均每年 +{OTHER_DAYS[size]}%，把這裡的數字打個折看。</p></div>')


FACTORS = (("漲得多", "近 60 天的漲幅"), ("夠活潑", "近 20 天每天漲跌的幅度"),
           ("營收好", "最新月營收，離一年最高多近"))
STEPS = (
    ("看", "先看大盤，兩關都過才買", "沒有固定點數，看均線。兩關都過之後，等那週最後一個交易日收盤選股，下個開盤日才買。",
     ("大盤收盤站上月線（20 日均線）", "月線在季線（60 日均線）上面")),
    ("挑", "每週五收盤後排一次名次", "三項各占三分之一，加起來由高排到低，從第 1 名往下買。",
     ("週五休市就提前一個交易日", "股價 10–1000 元", "平均一天成交 3 億以上", "60 天漲超過 150% 不買", "股價在季線下不買")),
    ("買", "下個開盤日進場，每檔錢一樣多", "先買七成，方向對了再補滿。開盤就漲停買不到，放棄不追。",
     ("先買 70%", f"漲 {ADD_AT * 100:.0f}% 再買 30%")),
    ("抱", "還強就不賣", "選股日還在前 30 名就續抱，時間到也不用換。", ("前 30 名續抱", "掉出去才換")),
    ("賣", "每天收盤檢查，碰到一項就賣", "出場價只會跟著股價往上調，不會往下。跌停賣不掉，就一直掛到賣掉。",
     (f"跌破前 {SUPPORT_DAYS} 天最低收盤", f"比平均成本低 {STOP * 100:.0f}%", f"從最高收盤回落 {TRAIL * 100:.0f}%", f"漲過 {LOCK_AT * 100:.0f}% 後，回落 {LOCK_TRAIL * 100:.0f}%", "選股日掉出前 30 名", "大盤兩關少一關，全部賣")),
)
QUESTIONS = (
    ("為什麼是週五選、週一買？", "五年測下來，週五收盤選、週一開盤買 3 檔平均每年 +53%，週四選 +41%。但拖到收盤才買就沒差別（+28% 和 +30%），所以重點是開盤就買。"),
    ("法人有買，會加分嗎？", "不會，法人圖是給你參考的。把法人買超放進排名測過：2024 年 11 月以後變好，2022 到 2024 年 9 月卻明顯變差，不穩定就不採用。"),
    ("漲很多了還追？", "會買漲多的，但 60 天漲超過 150% 不買。五年測下來，等拉回或靠近支撐才買，成績反而比較差。"),
    ("賺到的會吐回去多少？", "100 元買、最高收 120，最慢跌破 90 就賣；最高收過 130 以上就收緊，像漲到 150，跌破 127.5 就賣。隔天才成交，遇到跌停會更低。"),
    ("為什麼跌破趨勢線不直接賣？", "測過。買 3 檔平均每年從 +53% 變 +42%，最慘的跌幅差不多，常常賣掉後又漲回去。所以圖上只標支撐和壓力。"),
    ("為什麼不先停利或減碼？", "五年測下來，漲 20% 到 50% 就先賣，報酬會變少，跌的時候也沒有少賠。"),
    ("為什麼不只買第 1 名？", "五年測下來，只買 1 檔平均每年 +9%，途中最慘跌掉 44%；買 3 檔平均每年 +53%，最慘 27%。"),
    ("最多會賠多少？", "跌破支撐或賠到 15% 就賣，遇到連續跌停會賠更多。"),
)


def _rules_card():
    factors = "".join(f"<div><b>{name}</b><small>{text}</small></div>" for name, text in FACTORS)
    steps = "".join(
        f'<div class="sw-step"><i>{word}</i><div><b>{title}</b><p>{text}</p>{f"<div class=sw-fac>{factors}</div>" if word == "挑" else ""}'
        f'<div class="sw-chips{" out" if word == "賣" else ""}">' + "".join(f"<span>{chip}</span>" for chip in chips) + '</div></div></div>'
        for word, title, text, chips in STEPS)
    asked = "".join(f'<details class="sw-q"><summary>{q}</summary><p>{a}</p></details>' for q, a in QUESTIONS)
    return (f'<div class="sw-card"><h4>規則</h4>{steps}</div>'
            f'<div class="sw-card"><h4>常見問題</h4>{asked}</div>')


def _gate_card(book):
    """能不能進場：大盤的兩關，現在幾點、還差多少。"""
    closes = book["index"]
    if len(closes) < 60:
        return ""
    now, month, quarter = closes[-1], sum(closes[-20:]) / 20, sum(closes[-60:]) / 60
    day, rows = _md(book["curve"][-1][0]), []
    for title, name, value, base_name, base in (("大盤站上月線", "大盤", now, "月線", month), ("月線在季線上面", "月線", month, "季線", quarter)):
        passed = value > base
        low, high = min(value, base), max(value, base)
        # 刻度線在 70%，條子長度照比例，差 10% 就到頭
        width = 70 + max(min((value / base - 1) / 0.1, 1), -1) * 30
        rows.append(f'<div class="sw-gate{" ok" if passed else ""}"><i>{"✓" if passed else "✕"}</i><div><b>{title}</b>'
                    f'<div class="sw-gbar"><u style="width:{width:.0f}%"></u></div>'
                    f'<p>{name} {value:,.0f}<span>{base_name} {base:,.0f}</span></p></div>'
                    f'<em>{"過了" if passed else f"還差 {round(high) - round(low):,}"}</em></div>')
    passed = sum(value > base for value, base in ((now, month), (month, quarter)))
    if passed == 2:
        head, note = "可以進場", "兩關都過。每週最後一個交易日收盤選股，下個開盤日買。手上有股票時少一關，下個開盤日全部賣。"
    else:
        head, note = f"先不要買，過了 {passed} 關", "兩關都過才買。過了之後，還要等那週最後一個交易日收盤選股，下個開盤日才進場。"
    return f'<div class="sw-card"><h4>{head}<small>{day} 收盤</small></h4>{"".join(rows)}<p class="sw-note" style="margin:10px 0 8px">{note}</p></div>'


def _book_panel(book, times=(), foot=""):
    """foot：匯入自選股的按鈕，放在第一張有名單的卡片下面。"""
    busy = bool(book["buy"] or book["sell"])
    parts = [_hero(book, times), _gate_card(book), _actions(book, foot if busy else "")]
    foot = "" if busy else foot
    if book["holdings"]:
        held = sorted(book["holdings"].items(), key=lambda item: -_gain(item[1]))
        day = _md(book["curve"][-1][0])
        parts.append(f'<div class="sw-card"><h4>手上的股票<small data-live-cap>{day} 收盤</small></h4>'
                     + "".join(_holding(book, code, h) for code, h in held)
                     + '<p class="sw-note">賣不賣看收盤價，盤中只更新股價。</p>' + foot + '</div>')
        foot = ""
    if book["watch"]:
        day = _md(book["curve"][-1][0])
        parts.append(f'<div class="sw-card"><h4>目前前 {len(book["watch"])} 名・先不買<small data-live-cap>{day} 收盤</small></h4>'
                     + "".join(_top(book, p, n) for n, p in enumerate(book["watch"], 1))
                     + f'<p class="sw-note">名次和買賣照 {day} 收盤算，盤中只更新股價。</p>{foot}</div>')
    return "".join(parts)


ACTION_WORD = {"buy": "買", "add": "加", "sell": "賣"}


def scoreboard(book):
    """和大盤比：總成績、每個月、完成的買賣、最大回落。"""
    curve = book["curve"]
    months, base = [], curve[0]
    for n, point in enumerate(curve[1:], 1):
        if n + 1 == len(curve) or curve[n + 1][0][:6] != point[0][:6]:
            months.append((point[0][:6], point[1] / base[1] - 1, point[2] / base[2] - 1))
            base = point
    peak, drop = 0, 0
    for _, value, _ in curve:
        peak = max(peak, value)
        drop = min(drop, value / peak - 1)
    wins = [r for r in book["done"] if r > 0]
    losses = [r for r in book["done"] if r <= 0]
    return {"mine": curve[-1][1] / curve[0][1] - 1, "market": curve[-1][2] / curve[0][2] - 1, "months": months,
            "drop": drop, "count": len(book["done"]), "wins": len(wins),
            "gain": sum(wins) / len(wins) if wins else None, "loss": sum(losses) / len(losses) if losses else None}


def _verdict(mine, market):
    gap = round((mine - market) * 100, 1)
    return ("贏", "up", gap) if gap > 0 else ("輸", "down", gap) if gap < 0 else ("平手", "flat", gap)


def _month_card(book, base="大盤"):
    """base：拿來比的對象，對應 curve 第三欄。"""
    months = scoreboard(book)["months"]
    if not months:
        return ""
    # 整個月規則的資產一毛沒動＝沒進場，和大盤的差距只是大盤自己的漲跌，不算贏也不算輸。
    verdicts = [("空手", "flat", 0.0) if abs(mine) < 1e-9 else _verdict(mine, market) for _, mine, market in months]
    won = sum(word == "贏" for word, _, _ in verdicts)
    # 第一個月是從開始記帳那天算，不是整個月，要標出來。
    began = str(book["curve"][0][0])
    since = f"<small>{int(began[4:6])}/{int(began[6:8])} 起</small>" if months[0][0] == began[:6] else ""
    rows = "".join(
        f'<div class="sw-month"><span>{month[:4]}/{int(month[4:])}{since if month == months[0][0] else ""}</span><span>規則 {_pct(mine)}</span><span>{base} {_pct(market)}</span>'
        f'<em><span class="{tone}">{word}</span></em></div>'
        for (month, mine, market), (word, tone, _) in reversed(list(zip(months, verdicts))[-12:]))
    return f'<div class="sw-card"><h4>每個月的成績<small>{len(months)} 個月裡贏 {won} 個月</small></h4>{rows}</div>'


def _log_card(book):
    if not book["log"]:
        return ""
    rows = "".join(
        f'<div class="sw-log"><span>{_md(x["day"])}</span><b><span class="{"up" if x["action"] != "sell" else "down"}">'
        f'{ARROW[x["action"]]}{ACTION_WORD[x["action"]]}</span></b><div>{html.escape(x["name"])}<small>{html.escape(x["reason"])}</small></div>'
        f'<b>{_pct(x["ret"]) if x["ret"] is not None else ""}</b></div>' for x in reversed(book["log"][-20:]))
    return f'<div class="sw-card"><h4>買賣紀錄<small>最近 20 筆</small></h4>{rows}</div>'


def render_page_body(state, times=(), monthly="", monthly_css="", foots=None):
    """monthly：「每月換」那一面的內容；有給才出現上面的切換。foots：{檔數: 匯入自選股的按鈕}。"""
    state = state or {}
    books = state.get("books") or {}
    parts = []
    if not books:
        have = min(state.get("collected") or 0, WINDOW)
        text = (f"已收集 {have}/{WINDOW} 天收盤" if have < WINDOW else "正在整理月營收")
        parts.append(f'<div class="sw-hero is-out"><small>第一次要一兩個小時</small><h3>資料準備中</h3><p>{text}</p></div>')
    # 用單選鈕切換，不需要 JavaScript。
    parts += [f'<input class="sw-pick" type="radio" name="sw-size" id="sw-size-{size}"{" checked" if size == SIZES[0] else ""}>'
              for size in SIZES]
    parts.append('<div class="sw-sizes" role="group" aria-label="同時買幾檔">'
                 + "".join(f'<label for="sw-size-{size}">買 {size} 檔</label>' for size in SIZES) + '</div>')
    for size in SIZES:
        book = books.get(str(size))
        parts.append(f'<div class="sw-panel" data-size="{size}">{_book_panel(book, times, (foots or {}).get(size, "")) + _month_card(book) if book else ""}'
                     f'{_backtest(size)}{_log_card(book) if book else ""}</div>')
    parts.append(_rules_card())
    parts.append('<p class="sw-beta"><b>Beta 測試版</b>規則還在驗證，正式成績剛開始累積。</p>')
    parts.append('<p class="sw-note">成績以訊號下一個交易日的開盤價成交計算，已扣手續費、稅和滑價，沒算零股手續費低消。這是照規則跑的模擬紀錄，不會下單，也不是投資建議。</p>')
    body = "".join(parts)
    if monthly:
        body = ('<input class="sw-pick" type="radio" name="sw-mode" id="sw-mode-week" checked><input class="sw-pick" type="radio" name="sw-mode" id="sw-mode-month">'
                '<div class="sw-sizes two" role="group" aria-label="多久換一次股"><label for="sw-mode-week">每週換</label><label for="sw-mode-month">每月換</label></div>'
                f'<div class="sw-mode" data-mode="week">{body}</div><div class="sw-mode" data-mode="month">{monthly}</div>')
    return f'<style>{CSS}{monthly_css}</style><section class="sw" id="swing-list">{body}</section>'
