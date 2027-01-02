"""選股台「波段」分頁的「每月換」：成長不追貴。照固定規則每月換一次股並記成績，不下單。

- 每月 11 日起第一個交易日收盤後選：上市上櫃裡，站上 20、60、120 日線、離一年高點 10% 以內、沒踩到避雷的才排名。
- 五項排名次：營收驚喜、年增變快（算兩倍）、股價離一年高點近、本益比低、市值÷年營收低；沒資料的給偏低的名次。
- 隔天開盤買前 10 名，每檔錢一樣多；開盤就漲停買不到，換下一名。
- 下次選股還在前 20 名就續抱，完全不動；掉出去的隔天開盤賣，賣到的錢平分給新進榜的。
- 中途不停損、不加碼減碼：都回測過，報酬比較差（見 docs/monthly-list.md）。

股價沿用「波段」每天存好的全市場收盤和「避雷」算好的一年高點；另外自己補滿 120 天收盤和 37 個月營收，分批抓。
"""
from __future__ import annotations

import html
import json
import re
import time
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta
from datetime import time as clock

import caution
import price_limits
import push_layout
import quarterly_financials
import revenue_feed
import swing_list
from swing_list import ARROW, _line, _md, _pct, _price, day_key

NAME = "成長不追貴"
SIZE = 10
KEEP_PLACE = 20             # 還在這個名次內就續抱
PRICE_DAYS = 120            # 均線最長 120 天
MIN_TRADED = 100            # 120 天裡至少交易這麼多天
MIN_PRICE = 10
MIN_VALUE_M = 20            # 20 日均成交金額（百萬元）
NEAR_HIGH = 0.9             # 離一年高點 10% 以內
WORST = 0.2                 # 避雷：全市場最後這個比例
LOSS_QUARTERS = 3
MISSING = 0.3               # 沒資料的名次
REV_MONTHS = 37             # 營收驚喜要看 25 個月的「比去年同月多多少」
REV_PAGES = 25              # 每頁附去年同月，25 頁就湊得滿 37 個月
WEIGHTS = (1, 2, 1, 1, 1)
SIGNAL_DAY = 11             # 上個月營收 10 日前公布
READY_AT = clock(20, 30)    # 10 日遇假日會順延到當天，晚一點選才收得齊
# 當晚營收還沒收齊就等到隔天早上：公布期限已過，9 點前選好照樣趕得上開盤買
MORNING = clock(8, 0)
LAST_CALL = clock(8, 15)    # 到這時還沒公布的就跳過，選其他的，並寫出缺哪些
GIVE_UP = clock(8, 40)      # 還有公司逐家查不到結果，等到這時就不再等
TOO_LATE = clock(8, 50)     # 再晚就來不及開盤買，改等收盤後
SHORT_MAX = 0.05            # 缺超過這個比例就不選
STATE_KEY = "monthly_list:state"
REV_KEY = "monthly_list:rev"
_HEADERS = {"User-Agent": "Mozilla/5.0"}
SHARES_URLS = (("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "公司代號", "已發行普通股數或TDR原股發行股數"),
               ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", "SecuritiesCompanyCode", "IssueShares"))
TOTAL_RETURN_URL = "https://www.twse.com.tw/rwd/zh/TAIEX/MFI94U"
ETF = "0050"                # 真實成績拿它來比
ETF_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
EXRIGHT_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT49U"


# ── 抓資料 ──

def fetch_shares(http):
    """{代號: 已發行普通股數}。"""
    out = {}
    for url, code_key, shares_key in SHARES_URLS:
        res = http.get(url, headers=_HEADERS, timeout=30)
        res.raise_for_status()
        rows = {str(row.get(code_key) or "").strip(): quarterly_financials._num(row.get(shares_key) or "") for row in res.json()}
        rows = {code: shares for code, shares in rows.items() if code and shares}
        if not rows:
            raise ValueError("發行股數讀不到")
        out.update(rows)
    return out


def fetch_total_return(month, http):
    """大盤含息指數：{日期: 指數}。"""
    res = http.get(TOTAL_RETURN_URL, params={"date": month + "01", "response": "json"}, headers=_HEADERS, timeout=15)
    res.raise_for_status()
    out = {}
    for day, value in res.json().get("data") or []:
        year, number, date_ = day.strip().split("/")
        out[f"{int(year) + 1911}{number}{date_}"] = quarterly_financials._num(value)
    return out


def fetch_etf(month, http):
    """0050 一個月的日成交：{日期: [當天漲跌, 開盤, 收盤]}，含息。

    除息日證交所的漲跌寫 X0.00（不比價），改用除息參考價算，配的息才不會漏掉。
    """
    res = http.get(ETF_URL, params={"date": month + "01", "stockNo": ETF, "response": "json"}, headers=_HEADERS, timeout=15)
    res.raise_for_status()
    rows, marked = {}, []
    for row in res.json().get("data") or []:
        year, number, date_ = row[0].strip().split("/")
        day = f"{int(year) + 1911}{number}{date_}"
        opened, close = quarterly_financials._num(row[3]), quarterly_financials._num(row[6])
        diff = str(row[7]).strip()
        if not opened or not close:
            continue
        if diff.startswith("X"):
            marked.append(day)
            rows[day] = [0.0, opened, close]
        else:
            move = quarterly_financials._num(diff.lstrip("+")) or 0.0
            rows[day] = [round(close / (close - move) - 1, 6), opened, close]
    if marked:
        res = http.get(EXRIGHT_URL, params={"startDate": marked[0], "endDate": marked[-1], "response": "json"},
                       headers=_HEADERS, timeout=15)
        res.raise_for_status()
        payload = res.json()
        if payload.get("stat") != "OK":
            raise ValueError("除權息參考價讀不到")
        for row in payload.get("data") or []:
            if str(row[1]).strip() != ETF:
                continue
            year, number, date_ = re.findall(r"\d+", row[0])
            day, reference = f"{int(year) + 1911}{number}{date_}", quarterly_financials._num(row[4])
            if day in marked and reference:
                rows[day][0] = round(rows[day][2] / reference - 1, 6)
    return rows


def fill_etf(state, book, http):
    """開始記帳後的每一天都要有 0050。回傳是否齊了；抓不到下次再補。"""
    saved = state.setdefault("etf", {})
    missing = [point[0] for point in book["curve"][1:] if point[0] not in saved]
    for month in sorted({d[:6] for d in missing}):
        try:
            rows = fetch_etf(month, http)
        except Exception as exc:
            print(f"每月換 {ETF} 收盤暫時抓不到：{type(exc).__name__}", flush=True)
            continue
        saved.update({d: rows[d] for d in missing if d in rows})
    return all(d in saved for d in missing)


def record(book, etf):
    """真實成績：[[日期, 名單, 0050]]，第一筆是開始買的那天、兩邊都是 1。

    0050 跟名單同一天開盤買、算一樣的買進成本。某天 0050 還沒抓到，兩邊都只算到前一天，期間才一致。
    """
    points = book["curve"][1:]
    if not points or points[0][0] not in etf:
        return []
    start, base = points[0][0], book["curve"][0][1]
    out, value = [[start, 1.0, 1.0]], None
    for point in points:
        row = etf.get(point[0])
        if not row:
            break
        move, opened, close = row
        value = (1 - swing_list.BUY_COST) * close / opened if value is None else value * (1 + move)
        out.append([point[0], point[1] / base, round(value, 5)])
    return out


# ── 分批補齊 ──

def _months_back(day, count):
    latest = swing_list.revenue_months(day)[0]
    return [caution._shift(latest, -n) for n in range(count)]          # 新到舊


def _merge_month(table, month, now, before):
    own, data = table.setdefault("own", []), table.setdefault("m", {})
    data.setdefault(month, {}).update(now)
    last_year = data.setdefault(caution._shift(month, -12), {})
    for code, value in before.items():
        last_year.setdefault(code, value)
    if month not in own:
        own.append(month)


def fill_revenue(table, months, http, budget, pause=4.0):
    """table：{"own": 抓過的月份, "m": {月份: {代號: 營收}}}。回傳是否齊了。"""
    own, data = table.setdefault("own", []), table.setdefault("m", {})
    todo = [m for m in months[:REV_PAGES] if m not in own]
    for number, month in enumerate(todo[:budget]):
        if number and pause:
            time.sleep(pause)
        try:
            now, before = revenue_feed.fetch(month, http, pause)
        except Exception as exc:
            print(f"每月換 {month} 營收暫時抓不到：{type(exc).__name__}", flush=True)
            return False
        _merge_month(table, month, now, before)
    keep = set(months)
    for month in [m for m in data if m not in keep]:
        del data[month]
    table["own"] = [m for m in own if m in keep]
    return len(todo) <= budget


def refill(table, months, codes, http, budget=2, pause=4.0):
    """存好的舊月份少了現在有成交的股票 (多半是後來才上市櫃) 就重抓那個月。

    重抓過還是沒有的記在 table["none"]，不再重複抓；之後又多了新公司才會再抓。回傳抓了幾個月。
    """
    data, none, done = table.get("m", {}), table.setdefault("none", {}), 0
    for month in [m for m in list(none) if m not in months]:
        del none[month]
    for month in months[1:REV_PAGES]:
        gaps = [code for code in codes if code not in data.get(month, {})]
        if done >= budget or month not in table.get("own", []) or set(gaps) <= set(none.get(month, ())):
            continue
        if done and pause:
            time.sleep(pause)
        try:
            now, before = revenue_feed.fetch(month, http, pause)
        except Exception as exc:
            if not done:
                raise               # 一個月都沒抓到：交給排程稍後再試
            print(f"每月換 回補 {month} 營收暫時抓不到：{type(exc).__name__}", flush=True)
            break
        _merge_month(table, month, {c: v for c, v in now.items() if c not in data[month]}, before)
        none[month] = [code for code in gaps if code not in data[month]]
        done += 1
    return done


def fill_prices(state, days, store, http, budget, is_trading_day=swing_list._weekday):
    """「波段」留的天數不夠 120 天時往前補。回傳湊齊的日期（舊到新）；還沒齊就回傳空的。"""
    back = {d for d in state.get("back") or [] if d < days[0]}
    closed = set(state.get("shut") or [])
    cursor, wanted = datetime.strptime(days[0], "%Y%m%d").date(), []
    while len(wanted) + len(days) < PRICE_DAYS:
        cursor -= timedelta(days=1)
        text = cursor.strftime("%Y%m%d")
        if is_trading_day(cursor) and text not in closed:
            wanted.append(text)
    for text in [d for d in wanted if d not in back][:budget]:
        try:
            snapshot = swing_list.fetch_day(datetime.strptime(text, "%Y%m%d").date(), http)
        except Exception as exc:
            print(f"每月換 {text} 收盤暫時抓不到：{type(exc).__name__}", flush=True)
            break
        if snapshot.get("closed"):
            closed.add(text)
            continue
        store.save(day_key(text), snapshot)
        back.add(text)
    for text in (state.get("back") or []):       # 波段自己的天數夠了，多的就刪
        if text not in wanted and text not in days:
            store.delete(day_key(text))
            back.discard(text)
    state["back"], state["shut"] = sorted(back), sorted(closed)[-60:]
    if any(d in closed or d not in back for d in wanted):
        return []
    return (sorted(wanted) + sorted(days))[-PRICE_DAYS:]


# ── 選股 ──

def _ranks(values):
    """百分位名次（0–1，越大越前面）；同值給平均名次。"""
    ordered = sorted(values.values())
    total = len(ordered)
    return {code: (bisect_left(ordered, v) + bisect_right(ordered, v) + 1) / 2 / total for code, v in values.items()}


def _over(a, b):
    return a / b if a is not None and b is not None and b > 0 else None


def _quarter_facts(day, store):
    """{代號: (近四季 EPS, 近八季虧損幾季)}。"""
    reports = {}
    for year, season in quarterly_financials.periods_back(datetime.strptime(day, "%Y%m%d").date()):
        for market in quarterly_financials.MARKETS:
            for code, row in (store.load(quarterly_financials.FinancialStore.key(year, season, market)) or {}).items():
                reports.setdefault(code, {})[(year, season)] = row
    out = {}
    for code, cumulative in reports.items():
        singles = [value for _, _, value in quarterly_financials.single_quarters(cumulative)][-8:]
        eps = [value[4] for value in singles[-4:]]
        lost = sum((value[3] if value[3] is not None else value[4] or 0) < 0 for value in singles)
        out[code] = (sum(eps) if len(eps) == 4 and None not in eps else None, lost)
    return out


def _price_facts(days, store):
    """一天一天讀，不把 120 天同時留在記憶體。回傳 {代號: {name, close, today, above, traded, value}}。"""
    level, path, traded, value, last = {}, {}, {}, {}, {}
    for number, day in enumerate(days):
        rows = store.load(day_key(day))["r"]
        for code, row in rows.items():
            if number:
                level[code] = level.get(code, 1.0) * (1 + row[0])
            else:
                level[code] = 1.0
            traded[code] = traded.get(code, 0) + 1
            if number >= len(days) - 20:
                value[code] = value.get(code, 0) + row[2]
        for code, now in level.items():
            path.setdefault(code, []).append(now)
        if number == len(days) - 1:
            last = rows
    out = {}
    for code, row in last.items():
        levels = path[code]
        means = [sum(levels[-n:]) / n for n in (20, 60, 120) if len(levels) >= n]
        out[code] = {"name": row[3], "close": row[1], "today": row[0], "traded": traded[code], "value": value.get(code, 0) / 20,
                     "above": len(means) == 3 and all(levels[-1] > mean for mean in means)}
    return out


def _year_high(day, store):
    """{代號: 收盤／一年最高}，沿用避雷每天更新的結果。日期對不上就回傳 None，等它算好。"""
    state = store.load(caution.STATE_KEY)
    if not state or state["last"] != day:
        return None
    top = {}
    for back in range(12):
        for code, level in (store.load(caution.high_key(caution._shift(day[:6], -back))) or {}).items():
            top[code] = max(top.get(code, 0), level)
    return {code: level / top[code] for code, level in state["level"].items() if top.get(code)}


def score(prices, highs, revenue, months, quarters, shares, failed=None):
    """回傳過關的股票，名次由前到後。months 新到舊，revenue {月份: {代號: 千元}}。failed 有給就記下沒過的原因。"""
    failed = {} if failed is None else failed
    pool = {code: p for code, p in prices.items()
            if p["close"] >= MIN_PRICE and p["value"] >= MIN_VALUE_M and p["traded"] >= MIN_TRADED}
    growth, faster, surprise, drop, cheap, small, facts = {}, {}, {}, {}, {}, {}, {}
    for code, item in pool.items():
        sales = [revenue.get(m, {}).get(code) for m in months]
        part = lambda a, b: None if None in sales[a:b] or len(sales) < b else sum(sales[a:b])
        rate = lambda a: None if _over(part(a, a + 3), part(a + 12, a + 15)) is None else part(a, a + 3) / part(a + 12, a + 15) - 1
        now = rate(0)
        single = [_over(sales[n], sales[n + 12]) for n in (3, 4, 5)]
        single = [v - 1 for v in single if v is not None]
        year = part(0, 12)
        eps, _lost = quarters.get(code, (None, 0))
        fact = {"y3": now, "yp": sum(single) / len(single) if single else None,
                "off": highs.get(code), "pe": _over(item["close"], eps),
                "ps": _over(None if shares.get(code) is None else shares[code] * item["close"] / 1000, year)}
        if now is not None:
            growth[code] = now
            if fact["yp"] is not None:
                faster[code] = now - fact["yp"]
        if year is not None and max(sales[:12]) > 0:
            drop[code] = sales[0] / max(sales[:12])
        if None not in sales[:REV_MONTHS] and len(sales) >= REV_MONTHS:
            more = [sales[n] - sales[n + 12] for n in range(25)]
            mean = sum(more[1:]) / 24
            spread = (sum((v - mean) ** 2 for v in more[1:]) / 24) ** 0.5
            if spread > 0:
                surprise[code] = (more[0] - mean) / spread
        if fact["pe"] is not None:
            cheap[code] = 1 / fact["pe"]
        if fact["ps"] is not None:
            small[code] = -fact["ps"]
        fact["sales"] = [None if v is None else round(v / 1e5, 2) for v in reversed(sales[:13])]     # 億元，舊到新
        facts[code] = fact
    near = {code: highs[code] for code in pool if highs.get(code) is not None}
    tables = [_ranks(t) for t in (surprise, faster, near, cheap, small)]
    bad = [_ranks(t) for t in (growth, drop, near)]
    out = []
    for code, item in pool.items():
        why = ("跌破均線" if not item["above"] else "離高點超過 10%" if near.get(code, 0) < NEAR_HIGH
               else "營收成長太慢" if bad[0].get(code, 1) <= WORST else "營收離高點太遠" if bad[1].get(code, 1) <= WORST
               else "股價離高點太遠" if bad[2].get(code, 1) <= WORST
               else "近八季虧損太多" if quarters.get(code, (None, 0))[1] >= LOSS_QUARTERS else "")
        if why:
            failed[code] = why
            continue
        parts = [table.get(code, MISSING) for table in tables]
        total = sum(w * p for w, p in zip(WEIGHTS, parts)) / sum(WEIGHTS)
        out.append((total, code, parts))
    out.sort(key=lambda row: (-row[0], row[1]))
    keep = lambda v: None if v is None else round(v, 4)
    return [{"code": code, "name": pool[code]["name"], "close": pool[code]["close"], "today": pool[code]["today"], "place": n,
             "p": [round(p, 3) for p in parts], **{k: v if k == "sales" else keep(v) for k, v in facts[code].items()}}
            for n, (_, code, parts) in enumerate(out, 1)]


# ── 模擬帳戶 ──

FACTS = ("name", "place", "p", "y3", "yp", "off", "pe", "ps", "sales")


def new_book(day, index):
    return {"cash": 1.0, "holdings": {}, "sell": {}, "buy": [], "log": [], "done": [], "swap": None,
            "curve": [[day, 1.0, 1.0]], "index": index, "signal_day": None}


def equity(book):
    return book["cash"] + sum(h["value"] for h in book["holdings"].values())


def _log(book, day, action, code, name, reason, ret=None):
    book["log"] = (book["log"] + [{"day": day, "action": action, "code": code, "name": name, "reason": reason, "ret": ret}])[-60:]


def step(book, day, snapshot, market=None):
    """走一個交易日：開盤先賣後買，收盤更新市值。market：大盤含息當天漲跌，沒有就用不含息的。"""
    rows, holdings, limit = snapshot["r"], book["holdings"], swing_list.LIMIT
    opened = {}
    for code, held in holdings.items():
        row = rows.get(code)
        held["today"] = row[0] if row else 0.0
        if row:
            opened[code] = swing_list._opening(row)[0]
            held["value"] *= 1 + opened[code]
            held["growth"] *= 1 + opened[code]
    waiting = {}
    for code, reason in book["sell"].items():
        held = holdings.get(code)
        if not held:
            continue
        if opened.get(code, -1) <= -limit:
            waiting[code] = reason              # 開盤就跌停或停止交易，賣不掉，隔天再賣
            continue
        book["cash"] += held["value"] * (1 - swing_list.SELL_COST)
        gain = held["growth"] * (1 - swing_list.SELL_COST) * (1 - swing_list.BUY_COST) - 1
        _log(book, day, "sell", code, held["name"], reason, held["growth"] - 1)
        book["done"].append(round(gain, 4))
        del holdings[code]
    if book["buy"]:
        need = SIZE - len(holdings)
        can = [pick for pick in book["buy"] if pick["code"] not in holdings and pick["code"] in rows
               and swing_list._opening(rows[pick["code"]])[0] < limit][:need]
        amount = book["cash"] / len(can) if can else 0
        for pick in can:
            row = rows[pick["code"]]
            holdings[pick["code"]] = {**{k: pick[k] for k in FACTS}, "day": day, "close": row[1], "today": row[0],
                                      "value": amount * (1 - swing_list.BUY_COST), "growth": 1.0}
            _log(book, day, "buy", pick["code"], pick["name"], f'第 {pick["place"]} 名')
        if can:
            book["cash"] = 0.0
            swap = book["swap"]         # 漲停買不到而遞補的，改成真的買到的那幾檔
            swap["buy"] = [h["name"] for h in holdings.values() if h["day"] > swap["day"]]
        if not waiting:
            book["buy"] = []
    for code, held in holdings.items():
        row = rows.get(code)
        if row:
            move = row[1] / swing_list._opening(row)[1]
            held["value"] *= move
            held["growth"] *= move
            held["close"] = row[1]
    book["sell"] = waiting
    if market is None:
        market = snapshot["i"] / book["index"] - 1
    book["index"] = snapshot["i"]
    book["curve"] = (book["curve"] + [[day, round(equity(book), 5), round(book["curve"][-1][2] * (1 + market), 5)]])[-1200:]


def rebalance(book, day, ranked, failed=None, late=()):
    """選股日：前 20 名續抱，掉出去的賣，空位由前面的名次補。

    late：過了期限還沒公布營收的。不買；已經抱著的不因為少了這個數字掉名次就賣。
    """
    by_code = {p["code"]: p for p in ranked}
    book["signal_day"], book["sell"] = day, {}
    for code, held in book["holdings"].items():
        now = by_code.get(code)
        if now:
            held.update({k: now[k] for k in FACTS})
        if not now:
            book["sell"][code] = (failed or {}).get(code, "成交或股價太低")
        elif now["place"] > KEEP_PLACE and code not in late:
            book["sell"][code] = f'掉到第 {now["place"]} 名'
    if not book["holdings"]:
        book["cash"] = book["cash"] or 1.0
    staying = [code for code in book["holdings"] if code not in book["sell"]]
    # 多留幾名當候補：開盤就漲停買不到時往下遞補
    book["buy"] = [p for p in ranked if p["code"] not in book["holdings"] and p["code"] not in late][:SIZE + KEEP_PLACE] if len(staying) < SIZE else []
    book["swap"] = {"day": day, "sell": [book["holdings"][c]["name"] for c in book["sell"]], "buy": [p["name"] for p in to_buy(book)],
                    "keep": [book["holdings"][c]["name"] for c in staying]}


def to_buy(book):
    """要買的那幾檔（不含候補）。"""
    return book["buy"][:SIZE - sum(code not in book["sell"] for code in book["holdings"])]


# ── 時間 ──

def next_signal(after: date, is_trading_day=swing_list._weekday):
    """after 之後（不含）的下一個選股日：每月 11 日起第一個交易日。"""
    first = after.replace(day=SIGNAL_DAY)
    while True:
        day = first
        while not is_trading_day(day):
            day += timedelta(days=1)
        if day > after:
            return day
        first = (first.replace(day=28) + timedelta(days=7)).replace(day=SIGNAL_DAY)


def _next_open(day, is_trading_day):
    day += timedelta(days=1)
    while not is_trading_day(day):
        day += timedelta(days=1)
    return day


def signal_due(book, day, now):
    """這個月過了 11 日還沒選；當天要等到晚上，營收才收得齊。"""
    if int(day[6:]) < SIGNAL_DAY or (book["signal_day"] or "")[:6] == day[:6]:
        return False
    return now.strftime("%Y%m%d") > day or now.time() >= READY_AT


def pick_stage(last, now: datetime, is_trading_day=swing_list._weekday):
    """收盤日 last 的名單，現在能不能選。

    wait：收齊就選；quiet：半夜先不選；final：最後一次，缺幾家也選；closed：來不及開盤買，等收盤後。
    """
    day = datetime.strptime(last, "%Y%m%d").date()
    if now.date() == day:
        return "wait"
    opening = _next_open(day, is_trading_day)
    if now.date() > opening or now.date() == opening and now.time() >= TOO_LATE:
        return "closed"
    if now.time() < MORNING:
        return "quiet"
    return "final" if now.date() == opening and now.time() >= LAST_CALL else "wait"


def overdue(book, today: date, is_trading_day=swing_list._weekday):
    """這個月的選股日過了還沒選（營收沒收齊）。"""
    return bool(book) and (book["signal_day"] or "")[:6] != today.strftime("%Y%m") and \
        next_signal(today.replace(day=1), is_trading_day) < today


def schedule(state, today: date, is_trading_day=swing_list._weekday):
    """主卡上的時間。"""
    word = swing_list._day_word
    book = (state or {}).get("book")
    if book and (book["sell"] or book["buy"]):
        return [("買賣", f"{word(_next_open(datetime.strptime(book['curve'][-1][0], '%Y%m%d').date(), is_trading_day))} 開盤")]
    if overdue(book, today, is_trading_day):
        return [("下次選股", "等營收收齊"), ("買賣", "選好的下個開盤日")]
    after = today - timedelta(days=1)
    if book and book["signal_day"] == today.strftime("%Y%m%d"):
        after = today
    pick = next_signal(after, is_trading_day)
    return [("下次選股", f"{word(pick)} 晚上 {READY_AT:%H:%M}"), ("買賣", f"{word(_next_open(pick, is_trading_day))} 開盤")]


# ── 每天更新 ──

def update(state, now: datetime, store, http, is_trading_day=swing_list._weekday, day_budget=4, page_budget=1, pause=4.0):
    """排程每次做一小段；回傳 (新的 state, 今天的份是否做完, 一句進度)。只在波段和避雷都更新完之後呼叫。"""
    state = dict(state or {})
    days = (store.load(swing_list.STATE_KEY) or {}).get("days") or []
    if not days:
        return state, False, "每月換 等波段收盤"
    last = days[-1]
    book = state.get("book")
    etf_ready = True
    if book:
        _catch_up(state, book, days, store, http)
        if state.get("watch") is None:
            etf_ready = fill_etf(state, book, http)
    due = book is None or signal_due(book, last, now)
    if not due:
        waits = int(last[6:]) >= SIGNAL_DAY and (book["signal_day"] or "")[:6] != last[:6]
        return state, not waits and etf_ready, f"每月換 持有 {len(book['holdings'])} 檔" + ("，等晚上選股" if waits else "")

    select, months = book is not None, _months_back(last, REV_MONTHS)
    stage = pick_stage(last, now, is_trading_day) if select else "wait"
    if stage == "closed":
        _tell_postponed(state, last, months[0], store)
        return state, False, "每月換 來不及開盤買，等今天收盤後再選"
    span = fill_prices(state, days, store, http, day_budget, is_trading_day)
    table = store.load(REV_KEY) or {}
    before = list(table.get("own") or [])
    status = None
    if select:
        feed = revenue_feed.refresh(months[0], store, http, now, gap=1800 if stage == "quiet" else 200, pause=pause)
        if not feed["now"]:
            return state, False, "每月換 上個月營收還沒抓到"
        _merge_month(table, months[0], feed["now"], feed["before"])
        rows = store.load(day_key(last))["r"]
        if now.strftime("%Y%m%d") > last:       # 期限過了還缺的，逐家確認是沒交還是漏抓
            revenue_feed.confirm(feed, rows, store, http, now, pause=pause and pause + 1)
            _merge_month(table, months[0], feed["now"], feed["before"])
        status = revenue_feed.survey(feed, rows)
        store.save(revenue_feed.STATUS_KEY, status)
    filled = fill_revenue(table, months, http, page_budget, pause=pause)
    if table.get("own") != before or select:
        store.save(REV_KEY, table)
    state["progress"] = [len(state["back"]) + len(days), len(table["own"])]
    if not span or not filled:
        return state, False, f"每月換 補資料：收盤 {min(state['progress'][0], PRICE_DAYS)}/{PRICE_DAYS} 天、營收 {state['progress'][1]}/{REV_PAGES} 個月"
    highs = _year_high(last, store)
    if highs is None:
        return state, False, "每月換 等避雷算完一年高點"
    if select:
        short, month = status["n"], int(months[0][4:])
        if stage == "quiet":
            return state, False, f"每月換 {month} 月營收缺 {short} 家，早上再選"
        if short and stage != "final":
            return state, False, f"每月換 {month} 月營收還缺 {short} 家，收齊再選"
        if short and (short > SHORT_MAX * status["total"] or status["ok"][:8] != now.strftime("%Y%m%d")):
            return state, False, f"每月換 {month} 月營收缺 {short} 家，太多或今天還沒抓成功，先不選"
        if status["unsure"] and now.time() < GIVE_UP:
            return state, False, f"每月換 {month} 月營收缺 {short} 家，還有 {status['unsure']} 家沒確認是不是真的沒交"
    failed = {}
    ranked = score(_price_facts(span, store), highs, table["m"], months, _quarter_facts(last, store), fetch_shares(http), failed)
    if len(ranked) < 3:
        raise ValueError(f"過關的只有 {len(ranked)} 檔，資料可能不齊")
    state["month"] = months[0]
    if book is None:
        # 還沒到選股日：先給看排名，帳從下一次選股開始記
        state["book"] = new_book(last, store.load(day_key(last))["i"])
        state["book"]["signal_day"] = last if int(last[6:]) >= SIGNAL_DAY else None
        state["watch"], state["watch_day"] = ranked[:SIZE], last
        return state, True, f"每月換 資料齊了，過關 {len(ranked)} 檔"
    if state.pop("watch", None) is not None:        # 第一次正式選股，成績從今天起算
        state["book"] = book = new_book(last, book["index"])
    late = {code for code in revenue_feed.expected(rows) if code not in feed["now"]} if select else ()
    rebalance(book, last, ranked, failed, late)
    state["short"] = status if status["n"] else None
    state["news"] = (news_for(book, last) + _short_news(status, last) + (state.get("news") or []))[:60]
    return state, True, f"每月換 選好了：賣 {len(book['sell'])}、買 {len(to_buy(book))}"


def _month_word(month):
    return f"{int(month[4:])} 月營收"


def _names(status, count=10):
    names = "、".join(f"{name} {code}" for code, name in status["missing"][:count])
    return names + (f'…等 {status["n"]} 家' if status["n"] > count else "")


def _info(day, key, title, detail):
    return {"day": f"{day[:4]}-{day[4:6]}-{day[6:]}", "event_key": key, "title": title, "detail": detail, "mode": "month"}


def _proof(status):
    sure = status["n"] - status.get("unsure", 0)
    if not status.get("unsure", 0):
        return "已逐家向官方查過，確定沒交。"
    return f'{sure} 家查過確定沒交，{status["unsure"]} 家官方查詢沒回應。'


def _short_news(status, day):
    """選股時還缺幾家：寫進通知台，不要默默選。"""
    if not status["n"]:
        return []
    return [_info(day, "short", f'選股時有 {status["n"]} 家沒公布{_month_word(status["month"])}', f"{_names(status)}。這次不買這幾家。{_proof(status)}")]


def _tell_postponed(state, day, month, store):
    """早上來不及選：說一次今天不換股。"""
    if state.get("postponed") == day:
        return
    state["postponed"] = day
    status = store.load(revenue_feed.STATUS_KEY) or {}
    short = status["n"] if status.get("month") == month else 0
    why = f"{_month_word(month)}還缺 {short} 家" if short else "昨晚名單沒有選成"
    state["news"] = ([_info(day, "late", "今天先不換股", f"{why}，收盤後晚上再選。")] + (state.get("news") or []))[:60]


def _catch_up(state, book, days, store, http):
    """把還沒走過的交易日走完。"""
    todo = [d for d in days if d > book["curve"][-1][0]]
    if state.get("watch") is not None:              # 還沒開始記，只把起算日往後移
        if todo:
            book.update(new_book(todo[-1], store.load(day_key(todo[-1]))["i"]), signal_day=book["signal_day"])
        return
    totals = {}
    for month in sorted({d[:6] for d in todo + [book["curve"][-1][0]]}) if todo else ():
        try:
            totals.update(fetch_total_return(month, http))
        except Exception as exc:
            print(f"每月換 大盤含息指數暫時抓不到：{type(exc).__name__}", flush=True)
    for day in todo:
        now, past = totals.get(day), totals.get(book["curve"][-1][0])
        step(book, day, store.load(day_key(day)), now / past - 1 if now and past else None)


# ── 通知 ──

def news_for(book, day):
    out = []

    def tell(key, title, detail, **more):
        out.append({"day": f"{day[:4]}-{day[4:6]}-{day[6:]}", "event_key": key, "title": title, "detail": detail, "mode": "month", **more})

    for code, reason in book["sell"].items():
        held = book["holdings"][code]
        gain = held["growth"] - 1
        word = f'{"賺" if gain > 0 else "賠"} {abs(gain) * 100:.0f}%'
        tell("sell:" + code, f'賣出 {held["name"]} {code}', f"{reason}，{word}。下個開盤日賣。", code=code)
    for pick in to_buy(book):
        tell("buy:" + pick["code"], f'買進 {pick["name"]} {pick["code"]}', f'第 {pick["place"]} 名，收盤 {_price(pick["close"])}。下個開盤日買。', code=pick["code"])
    if not out:
        tell("same", "這個月不用換", f'{len(book["holdings"])} 檔都還在前 {KEEP_PLACE} 名，續抱。')
    return out


def pending_news(state):
    """還沒做的買賣，隔天早上再提醒一次用。"""
    book = (state or {}).get("book")
    if not book or not (book["sell"] or book["buy"]) or book["curve"][-1][0] != book["signal_day"]:
        return []
    return news_for(book, book["signal_day"])


def push_text(news, morning=False):
    """手機通知：賣一行、買一行，寫幾檔和前幾個名字；全部名單點開看。"""
    if news[0]["event_key"] == "late":
        return "每月換 今天先不換股", push_layout.lines(*news[0]["detail"].rstrip("。").split("，"))
    if news[0]["event_key"] == "same":
        return "每月換 這個月不用換", push_layout.lines(news[0]["detail"].rstrip("。"))
    out = []
    for kind, word in (("sell", "賣"), ("buy", "買")):
        names = [n["title"].split(" ")[1] for n in news if n["event_key"].startswith(kind + ":")]
        if not names:
            continue
        for shown in range(len(names), 0, -1):
            line = f'{word} {len(names)} 檔：{"、".join(names[:shown])}{"…" if shown < len(names) else ""}'
            if push_layout.width(line) <= push_layout.LINE:
                break
        out.append(line)
    short = next((n for n in news if n["event_key"] == "short"), None)
    if short:
        out.append(short["title"].removeprefix("選股時"))
    elif not morning:
        out.append("名單點開看，開盤前再提醒")
    return "9 點開盤換股" if morning else "每月換 下個開盤日換股", "\n".join(out)


# ── 畫面 ──

# 回測：2013-02 到 2026-12，跟正式規則一樣（續抱不動、賣掉的錢平分給新的），成本 0.67%；大盤含息
YEARS = ((2013, 31, 12), (2014, 36, 11), (2015, 45, -7), (2016, 63, 16), (2017, 50, 20), (2018, 18, -5), (2019, 31, 29),
         (2020, 51, 27), (2021, 76, 27), (2022, -10, -19), (2023, 108, 31), (2024, 48, 32), (2025, 53, 29), (2026, 35, 31))
SIZES = ((1, 52, 44, 60), (3, 52, 47, 39), (5, 52, 45, 36), (7, 52, 48, 32), (10, 52, 44, 30), (12, 51, 42, 29), (15, 49, 36, 30), (20, 49, 37, 28))
STEPS = (
    ("篩", "每月 11 日起，第一個交易日收盤後篩", "那時上個月營收都公布了，還缺就等到隔天早上 8 點多再選。上市上櫃都看，下面每一條都要符合。",
     ("站上 20、60、120 日線", "離一年高點 10% 以內", "近三月營收年增不在最後兩成", "營收離一年高點不在最差兩成",
      "近八季虧損不到 3 季", "每天成交 2,000 萬以上", "股價 10 元以上")),
    ("排", "用五項排名次", "每項看它在全市場排第幾，加起來越高越前面。",
     ("營收驚喜：比過去兩年平均高多少", "年增變快：比三個月前快多少（算兩倍）", "股價離一年高點越近越好", "本益比越低越好", "市值÷年營收越低越好")),
    ("買", "隔天開盤買前 10 名", "第一次買，每檔錢一樣多。開盤就漲停買不到，換下一名。", ()),
    ("抱", "中途漲跌都不動", "一個月看一次。沒有停損，也不加碼減碼，試過都會少賺。", ()),
    ("賣", "下次選股，掉出前 20 名就賣", "隔天開盤賣，賣到的錢平分給新進榜的，續抱的完全不用動。篩選有一條不符合，也算掉出。", ()),
)

CSS = """
.gm-new{display:inline-block;margin-left:5px;padding:0 5px;border-radius:5px;background:#FDEDEB;font-size:11px;vertical-align:1px}
#swing-list .gm-new{color:#D93025!important;-webkit-text-fill-color:#D93025!important}
.gm-t{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:14px 0 0;font-size:13.5px;font-weight:700}.gm-t small{font-size:12px;font-weight:500;color:var(--muted,#667085)}
.gm-rev{display:flex;align-items:flex-end;gap:4px;height:92px;margin:6px 0 4px}.gm-rev i{flex:1;height:var(--h);border-radius:4px 4px 2px 2px;background:#B8CCDC;transform-origin:bottom;animation:sw-grow .42s cubic-bezier(.22,.8,.26,1) both}.gm-rev i.hi{background:#1F5C87}
.gm-ax{display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted,#667085)}
.gm-five{display:grid;grid-template-columns:72px 1fr 66px;gap:9px 10px;align-items:center;margin:9px 0 4px;font-size:13px}.gm-five span{color:var(--muted,#526071)}
.gm-five i{height:8px;border-radius:4px;background:linear-gradient(90deg,#1F5C87 var(--p),var(--gm-tint,#EDF1F5) 0)}.gm-five b{text-align:right;font-weight:700;white-space:nowrap}
.gm-sw{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:0 0 10px}.gm-sw>div{padding:10px 11px;border-radius:13px;background:var(--gm-tint,#F1F4F7)}.gm-sw>.s{background:var(--gm-down,#E8F6EF)}.gm-sw>.b{background:var(--gm-up,#FDEDEB)}
.gm-sw small{display:block;font-size:12px;font-weight:600;color:var(--muted,#526071)}.gm-sw b{display:block;font-size:22px;font-weight:800;line-height:1.25}.gm-sw p{margin:3px 0 0;font-size:12px;line-height:1.55;color:var(--muted,#526071)}
.gm-yr{display:flex;gap:5px;height:150px;margin:6px 0 2px}.gm-yr>span{position:relative;flex:1;cursor:pointer}.gm-yr i{position:absolute;left:0;right:50%;top:var(--t);height:var(--h);border-radius:3px;background:#1F5C87;transform-origin:50% var(--o);animation:sw-grow .42s cubic-bezier(.22,.8,.26,1) both}
.gm-yr i.m{left:52%;right:0;background:#B9C5D0}.gm-yr small{position:absolute;bottom:0;left:-3px;right:-3px;text-align:center;font-size:10.5px;color:var(--muted,#667085)}
.gm-yr .pk i:first-child{background:#E07B1A}#swing-list .gm-yr .pk small{color:#C2620C!important;-webkit-text-fill-color:#C2620C!important;font-weight:800}
.gm-foc{display:flex;align-items:center;gap:12px;margin:8px 0 10px;padding:11px 14px;border-radius:14px;background:var(--gm-tint,#F1F4F7)}.gm-foc>b{flex:1;font-size:16px}.gm-foc div{text-align:right}.gm-foc small{font-size:12px;color:var(--muted,#667085)}.gm-foc div b{display:block;font-size:18px;font-weight:800;line-height:1.25}
.gm-sz{display:grid;grid-template-columns:50px repeat(3,1fr);gap:12px;align-items:center;margin:0 -10px;padding:8px 10px;border-radius:11px;font-size:14px}.gm-sz b{white-space:nowrap}.gm-sz em{display:block;font-style:normal;font-weight:700;line-height:1.35}
.gm-sz i{display:block;width:var(--w);height:5px;border-radius:3px;background:#A9BFD0;transform-origin:left;animation:sw-wide .42s cubic-bezier(.22,.8,.26,1) both}.gm-sz i.g{background:#8CCBB0}.gm-sz.me{background:var(--gm-pick,#E6F0F7)}.gm-sz.me i{background:#1F5C87}.gm-sz.me i.g{background:#0B8F55}
.gm-sz.hd{padding-block:0 2px;font-size:12px;color:var(--muted,#667085)}
#swing-list .gm-ru{list-style:none;margin:8px 0 2px;padding:2px 12px;border-radius:12px;background:var(--gm-tint,#F0F4F8)}#swing-list .gm-ru li{margin:0;padding:8px 0;font-size:14px;line-height:1.45;font-weight:600}#swing-list .gm-ru li+li{border-top:1px solid var(--sw-line,#DFE6ED)}
:root[data-ui-theme=night] .sw{--gm-tint:#223240;--gm-pick:#1D3A50;--gm-up:#3B1D1D;--gm-down:#133326;--muted:#A9B8C6}
:root[data-ui-theme=night] :is(.gm-rev i.hi,.gm-sz.me i:not(.g),.gm-yr i:not(.m)){background:#69B7DE}:root[data-ui-theme=night] .gm-rev i{background:#3E5568}:root[data-ui-theme=night] .gm-new{background:#3B1D1D}
:root[data-ui-theme=night] .gm-five i{background:linear-gradient(90deg,#69B7DE var(--p),var(--gm-tint) 0)}:root[data-ui-theme=night] .gm-yr .pk i:first-child{background:#F0A04B}:root[data-ui-theme=night] #swing-list .gm-yr .pk small{color:#F0A04B!important;-webkit-text-fill-color:#F0A04B!important}
"""


def _whole(value):
    return "—" if value is None else f"{value * 100:+.0f}%"


def _five(stock):
    ranks = stock["p"]
    off, before, now = stock["off"], stock["yp"], stock["y3"]
    return (("營收驚喜", ranks[0], f"前 {max(1, round((1 - ranks[0]) * 100))}%"),
            ("年增變快", ranks[1], "—" if None in (before, now) else f"{before * 100:.0f}→{now * 100:.0f}%"),
            ("近一年高點", ranks[2], "就在高點" if off > 0.995 else f"差 {(1 - off) * 100:.0f}%"),
            ("本益比", ranks[3], "—" if stock["pe"] is None else f'{stock["pe"]:.1f} 倍'),
            ("市值÷營收", ranks[4], "—" if stock["ps"] is None else f'{stock["ps"]:.1f} 倍'))


def _why(stock, month):
    """展開後 K 線下面：每月營收、五項排名。"""
    sales = [v or 0 for v in stock["sales"]]
    top = max(sales) or 1
    bars = "".join(f'<i class="{"hi" if n >= len(sales) - 3 else ""}" style="--h:{max(v, 0) / top * 100:.0f}%"></i>' for n, v in enumerate(sales))
    number = int(month[4:])
    amount = f"{sales[-1]:.1f} 億" if sales[-1] >= 1 else f"{sales[-1] * 1e4:,.0f} 萬"
    five = "".join(f'<span>{name}</span><i style="--p:{max(rank * 100, 5):.0f}%"></i><b>{text}</b>' for name, rank, text in _five(stock))
    return (f'<div class="gm-t">每月營收<small>近三月比去年同期 {_whole(stock["y3"])}</small></div><div class="gm-rev">{bars}</div>'
            f'<div class="gm-ax"><span>去年 {number} 月</span><span>今年 {number} 月 {amount}</span></div>'
            f'<div class="gm-t">為什麼選它<small>條越長，在全市場排越前面</small></div><div class="gm-five">{five}</div>')


def _row(stock, code, number, month, held=None, marks=(), new=False):
    close, today = stock["close"], stock.get("today")
    limit = price_limits.state(close, None if today is None else today * 100, code)
    change = "收盤" if today is None else {"up": "漲停 ", "down": "跌停 "}.get(limit, "") + _pct(today)
    text = _price(close).removesuffix(".0")
    cells = (f'<i class="sw-no">{number}</i><div class="sw-who"><b>{html.escape(stock["name"])}{"<span class=gm-new>新</span>" if new else ""}</b>'
             f'<small>{html.escape(code)}・營收 {_whole(stock["y3"])}</small></div>'
             f'<div class="sw-px" data-live-box data-lim="{limit}"><data value="{close}" data-live-price>{text}</data><small data-live-pct>{change}</small></div>')
    plan, grid = {"marks": list(marks), "exit": None, "note": "這是排名，還沒買"}, ""
    if held:
        gain, paid = held["growth"] - 1, close / held["growth"]
        cells += (f'<div class="sw-px" style="min-width:52px"><b data-live-gain="{gain:.6f}" data-live-close="{close}">{_pct(gain)}</b><small>買進後</small></div>')
        plan.update(exit={"price": round(paid, 2), "name": "買進", "tone": "amber"}, note=f"選股日掉出前 {KEEP_PLACE} 名才賣")
        grid = "".join(f'<div class="{cls}"><small>{name}</small><b>{value}</b><small>{note}</small></div>' for name, value, note, cls in (
            ("買進", _price(paid), _md(held["day"]) + " 開盤", ""), ("最新收盤", _price(close), "每天更新", ""),
            ("這筆賺賠", _pct(gain, 0), "還沒賣", "add" if gain > 0 else "stop"), ("名次", f'第 {held["place"]} 名', f"{KEEP_PLACE} 名內續抱", "")))
        grid = f'<div class="sw-lv">{grid}</div>'
    data = html.escape(json.dumps(plan, ensure_ascii=False), quote=True)
    return (f'<details class="sw-k" data-live="{html.escape(code)}" data-code="{html.escape(code)}" data-plan="{data}"><summary class="sw-row">{cells}</summary>'
            f'<div class="sw-in">{grid}<div class="wbk"><div data-wbk="verdict" hidden></div><div data-wbk="chart"></div></div>{_why(stock, month)}'
            '<div data-flow><small>正在讀取法人買賣…</small></div></div></details>')


def _money(value):
    """每 10 萬元現在賺賠多少。"""
    amount = round((value - 1) * 100000)
    return "沒賺沒賠" if not amount else f'{"賺" if amount > 0 else "賠"} {abs(amount):,} 元'


def _hero(book, times, started, real, today, is_trading_day):
    pending = to_buy(book) if book else []
    if book and (book["sell"] or pending):
        words = [f"{word} {n} 檔" for word, n in (("賣", len(book["sell"])), ("買", len(pending))) if n]
        now, why = "下個開盤日" + "、".join(words), "先賣再買，賣到的錢平分給新買的。" if book["sell"] else "每檔錢一樣多。"
    elif started and book["holdings"]:
        now, why = f'抱著 {len(book["holdings"])} 檔', "照名單抱，這個月不用動。"
    else:
        now, why = "還沒開始買", "等下次選股再進場。"
    if real:
        _, mine, etf = real[-1]
        word, tone, gap = swing_list._verdict(mine - 1, etf - 1)
        head = f"和 {ETF} 平手" if word == "平手" else f'<em class="{tone}">{word} {ETF} {abs(gap):.1f}%</em>'
        lines = [[p[i] for p in real] for i in (1, 2)]
        low, high = min(lines[0] + lines[1]), max(lines[0] + lines[1])
        body = (f'<small>真實成績・{_md(real[0][0])} 開盤到 {_md(real[-1][0])} 收盤</small><h3>{head}</h3>'
                f'<div class="sw-vs"><div><small><i class="me"></i>{NAME}</small><b>{(mine - 1) * 100:+.1f}%</b></div>'
                f'<div><small><i></i>{ETF} 含息</small><b>{(etf - 1) * 100:+.1f}%</b></div></div>'
                f'<svg class="sw-curve" viewBox="0 0 320 64" preserveAspectRatio="none" role="img" aria-label="{NAME}和 {ETF} 的走勢">'
                f'<path pathLength="1" stroke="rgba(255,255,255,.42)" d="{_line(lines[1], 320, 64, low, high)}"/>'
                f'<path pathLength="1" stroke="#8FD3F0" d="{_line(lines[0], 320, 64, low, high)}"/></svg>'
                f'<p>各放 10 萬元：名單{_money(mine)}，{ETF} {_money(etf)}。</p>')
    else:
        # 第一次買進的日子：已經選好就是下一個開盤日，還沒選就是下次選股的隔天
        if started:
            first = _next_open(datetime.strptime(book["curve"][-1][0], "%Y%m%d").date(), is_trading_day)
        else:
            first = _next_open(next_signal(today - timedelta(days=1), is_trading_day), is_trading_day)
        begin = (f"真實成績還在整理 {ETF} 的資料。" if started and len(book["curve"]) > 1
                 else f"真實成績從 {swing_list._day_word(first)}開盤買進起算，和 {ETF} 一起比。")
        body = f"<small>每月換一次・買 {SIZE} 檔</small><h3>{NAME}</h3><p>營收長得快、股價又不貴的股票。{begin}</p>"
    rows = "".join(f"<dt>{name}</dt><dd>{text}</dd>" for name, text in times)
    return f'<div class="sw-hero">{body}<div class="sw-now"><b>{now}</b><p>{why}</p><dl class="sw-next">{rows}</dl></div></div>'


def _swap_card(book):
    """這次換股：賣、買、繼續抱各幾檔。"""
    swap = book["swap"]
    names = lambda items: html.escape("、".join(items)) or "沒有"
    cells = "".join(f'<div class="{cls}"><small>{word}</small><b class="{tone}">{len(swap[key])} 檔</b><p>{names(swap[key])}</p></div>'
                    for word, key, cls, tone in (("賣", "sell", "s", "down"), ("買", "buy", "b", "up"), ("繼續抱", "keep", "", "")))
    return f'<div class="sw-card"><h4>這次換股<small>{_md(swap["day"])} 收盤選</small></h4><div class="gm-sw">{cells}</div></div>'


def _actions(book, foot=""):
    rows = []
    for code, reason in book["sell"].items():
        held = book["holdings"][code]
        rows.append(swing_list._action("sell", "賣出", held, code, f'{reason}，{"賺" if held["growth"] > 1 else "賠"} {abs(held["growth"] - 1) * 100:.0f}%'))
    rows += [swing_list._action("buy", "買進", p, p["code"], f'第 {p["place"]} 名') for p in to_buy(book)]
    if not rows:
        return ""
    note = '<p class="sw-note">開盤就漲停買不到，換下一名。</p>' if book["buy"] else ""
    return f'<div class="sw-card"><h4>下個開盤日要做的<small>{len(rows)} 個動作</small></h4>{"".join(rows)}{note}{foot}</div>'


def _log_card(book):
    """一次換股就有十幾筆，先收起來。"""
    card = swing_list._log_card(book)
    if not card:
        return ""
    rows = card[card.index("</h4>") + 5:-len("</div>")]
    return f'<div class="sw-card"><details class="sw-q"><summary>買賣紀錄（最近 20 筆）</summary>{rows}</details></div>'


def _years():
    top, bottom, scale = 110, -20, 86
    span = top - bottom

    def bar(value, cls):
        return (f'<i class="{cls}" style="--t:{(top - max(value, 0)) / span * scale:.1f}%;--h:{abs(value) / span * scale:.1f}%;'
                f'--o:{"100%" if value >= 0 else "0%"}"></i>')
    last = YEARS[-1]
    bars = "".join(f'<span role="button" tabindex="0" class="{"pk" if year == last[0] else ""}" data-gm-year="{year}" data-mine="{mine:+d}%" data-market="{market:+d}%" '
                   f'aria-label="{year} 年 {mine:+d}%，大盤 {market:+d}%">{bar(mine, "")}{bar(market, "m")}<small>{year % 100}</small></span>'
                   for year, mine, market in YEARS)
    return (f'<div class="sw-card"><h4>過去 14 年<small>每年都贏大盤</small></h4><div class="gm-yr">{bars}</div>'
            f'<div class="gm-foc"><b data-gm-at>{last[0]}</b><div><small>{NAME}</small><b data-gm-mine>{last[1]:+d}%</b></div>'
            f'<div><small>大盤</small><b data-gm-market>{last[2]:+d}%</b></div></div>'
            '<p class="sw-note" style="margin:0 0 8px">每年平均 +44%，大盤 +16%。最慘從高點跌掉 30%。挑規則只用 2013 到 2019，2020 以後是沒看過的考試。'
            '這是回測，已下市的股票沒算進去，實際會差一點。</p></div>')


def _sizes():
    bar = lambda text, width, cls="": f'<span><em>{text}</em><i class="{cls}" style="--w:{width:.0f}%"></i></span>'
    rows = "".join(f'<div class="gm-sz{" me" if n == SIZE else ""}"><b>{n} 檔</b>{bar(f"{win}%", win)}{bar(f"+{rate}%", rate * 2)}{bar(f"-{drop}%", drop / 0.6, "g")}</div>'
                   for n, win, rate, drop in SIZES)
    return ('<div class="sw-card"><h4>買幾檔比較好<small>過去 14 年</small></h4>'
            f'<div class="gm-sz hd"><span></span><span>勝率</span><span>每年平均</span><span>最慘跌掉</span></div>{rows}'
            '<p class="sw-note" style="margin:8px 0">10 檔以內，勝率和報酬都差不多，但買越少檔跌得越慘，所以用 10 檔。賺的平均一筆 +17%，賠的平均 -7%。</p></div>')


def _rules():
    steps = "".join(f'<div class="sw-step"><i>{word}</i><div><b>{title}</b><p>{text}</p>'
                    + (f'<ul class="gm-ru">{"".join(f"<li>{x}</li>" for x in items)}</ul>' if items else "") + "</div></div>"
                    for word, title, text, items in STEPS)
    return f'<div class="sw-card"><h4>規則</h4>{steps}</div>'


def _revenue_card(state, status, today, is_trading_day):
    """選股前：上個月營收公布到哪、還缺誰。選好後只在當時有缺才留著。"""
    book = state.get("book")
    picked = bool(book) and (book["signal_day"] or "")[:6] == today.strftime("%Y%m")
    if picked:
        status = state.get("short")
    if not status or status["month"] != revenue_feed.previous_month(today) or not status["at"]:
        return ""
    have, when = status["total"] - status["n"], datetime.strptime(status["at"], revenue_feed.STAMP)
    if picked:
        text = f'選股時還有 {status["n"]} 家沒公布，這次不買這幾家。{_proof(status)}'
    elif not status["n"]:
        text = f'{have:,} 家都公布了，可以照時間選股。'
    else:
        last = swing_list._day_word(revenue_feed.deadline(status["month"], is_trading_day))
        text = f'已公布 {have:,}／{status["total"]:,} 家，最晚 {last}。選股那晚沒收齊，就等到隔天早上 8 點多再選，一樣 9 點買。'
    names = ""
    if status["n"]:
        rest = f'…等 {status["n"]} 家' if status["n"] > len(status["missing"]) else ""
        listed = html.escape("、".join(f"{name} {code}" for code, name in status["missing"])) + rest
        names = f'<details class="sw-q"><summary>還缺的 {status["n"]:,} 家（成交大的在前）</summary><p class="sw-note">{listed}</p></details>'
    return (f'<div class="sw-card"><h4>{_month_word(status["month"])}<small>{when.month}/{when.day} {when:%H:%M} 更新</small></h4>'
            f'<p class="sw-note" style="margin:0 0 8px">{text}</p>{names}</div>')


def render_panel(state, today: date, is_trading_day=swing_list._weekday, foot="", revenue=None):
    state = state or {}
    book, watch, month = state.get("book"), state.get("watch"), state.get("month")
    times = schedule(state, today, is_trading_day)
    started = bool(book) and watch is None
    real = record(book, state.get("etf") or {}) if started else []
    parts = [_hero(book, times, started, real, today, is_trading_day), _revenue_card(state, revenue, today, is_trading_day)]
    if started:
        moves = _actions(book, foot)
        parts.append(moves)
        held = sorted(book["holdings"].items(), key=lambda item: item[1]["place"] if item[0] not in book["sell"] else 999)
        if held:
            fresh = max(h["day"] for _, h in held)
            rows = "".join(_row(h, code, n, month, held=h, marks=swing_list._trades({"log": book["log"], "sell": {}}, code),
                                new=h["day"] == fresh and h["day"] != min(x["day"] for _, x in held)) for n, (code, h) in enumerate(held, 1))
            parts.append(f'<div class="sw-card"><h4>現在抱的 {len(held)} 檔<small data-live-cap>{_md(book["curve"][-1][0])} 收盤</small></h4>{rows}{"" if moves else foot}</div>')
        if book["swap"]:
            parts.append(_swap_card(book))
        if real:
            parts.append(swing_list._month_card({**book, "curve": real}, ETF))
    elif watch:
        rows = "".join(_row(p, p["code"], n, month) for n, p in enumerate(watch, 1))
        parts.append(f'<div class="sw-card"><h4>目前前 {len(watch)} 名・先不買<small data-live-cap>{_md(state["watch_day"])} 收盤</small></h4>{rows}'
                     '<p class="sw-note">先給你看排名。到選股日會用最新資料重排，以那天的名單為準。</p>' + foot + '</div>')
    else:
        have, pages = state.get("progress") or (0, 0)
        parts.append(f'<div class="sw-card"><h4>第一次要整理資料</h4><p class="sw-note" style="margin:0 0 10px">收盤 {min(have, PRICE_DAYS)}/{PRICE_DAYS} 天、'
                     f"營收 {pages}/{REV_PAGES} 個月，大約要一兩個小時。</p></div>")
    parts += [_years(), _sizes(), _rules(), _log_card(book) if started else "",
              '<p class="sw-note">成績用開盤價成交計算，已扣手續費、稅和滑價，0050 和回測的大盤都含股息。這是照規則跑的模擬紀錄，不會下單，也不是投資建議。</p>']
    return "".join(parts)
