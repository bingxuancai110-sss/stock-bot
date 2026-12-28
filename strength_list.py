"""選股台「雷達」分頁：現在誰最強。每天收盤後排一次名次，不是買賣訊號。

- 先看線型：股價 > 月線 > 季線 > 半年線，離半年高點 10% 以內；股價 10 元以上、當天成交 1 億以上。
- 再排名次：近 10 日、近 120 日漲幅各除以近 60 日波動，取百分位平均，佔三分之二；營收名次佔三分之一。取前 20。
- 不設漲幅和量能上限，漲停、爆量都留著。
- 盤中只換股價，名次等收盤後再排，名單才不會一直跳。

排法是回測 816 種挑出來的（見 docs/strength-list.md）。
股價沿用「波段」每天存好的全市場收盤，營收沿用「每月換」的營收表，不另外抓資料。
"""
from __future__ import annotations

import html
import json
from collections import Counter
from datetime import date

import price_limits
import price_levels
import swing_list
from monthly_list import REV_KEY, REV_PAGES, _months_back, _over, _ranks
from swing_list import _line, _md, _pct, _price, day_key

SIZE = 20
DAYS = 120                  # 均線、高點和漲幅最長看 120 個交易日
SHORT, LONG, SWING = 10, 120, 60
MIN_TRADED = 100
MIN_PRICE = 10
MIN_VALUE_M = 100           # 當天成交金額（百萬元）
NEAR_HIGH = 0.9             # 離半年高點 10% 以內
MIN_SWING = 0.003           # 幾乎不動的股票（例如等下市收購），波動太小不能拿來除
MISSING = 0.3               # 沒資料的名次
REV_WEIGHT = 1 / 3
SEED = 25                   # 第一次上線往回算幾天，才知道每檔在榜多久、哪些族群是新的
NEW_SIZE, NEW_BEFORE = 3, 1 # 新族群：榜上有 3 檔以上，而且之前 20 天平均不到 1 檔
NEW_DAYS, NEW_LOOK = 5, 20  # 標記留 5 天
TURN_VALUE_M, TURN_LOW = 30, 1.2    # 底部轉強：當天成交 3000 萬以上，離半年最低收盤 20% 以內，而且在半年高低點的下半部
TURN_DAYS, TURN_BELOW = 5, 0.95     # 5 天內站回月線算剛轉強；還在月線下 5% 以內算等轉強
TURN_SIZE = 300
TURN_FOLLOW, TURN_FAILED = 10, 5    # 列過底部轉強的追蹤 10 個交易日，收盤跌回月線下就是轉強失敗，標 5 天
RECORD = 5                  # 每天前幾名記進「成效」
SINCE = "2026-12-28"        # 成效從這天起是新排法
STATE_KEY = "strength_list:state"
BOARD_KEY = "strength_list:board"


# ── 收盤資料：每檔留 120 天日報酬，不必每天重讀 120 份全市場收盤 ──

def _add_day(state, day, snapshot):
    """接上一天的收盤；returns 裡 None 是那天沒交易。報酬存成萬分之幾，省空間。"""
    count, returns = len(state["days"]), state["r"]
    for code, row in snapshot["r"].items():
        returns.setdefault(code, [None] * count).append(round(row[0] * 10000))
    for values in returns.values():
        if len(values) == count:
            values.append(None)
    state["days"].append(day)
    state["index"].append(snapshot["i"])


def fill(state, days, store):
    """補上 state 還沒有的日子並丟掉太舊的。中間缺日子就整份重建。"""
    have = state.get("days") or []
    kept = [day for day in have if day in days]
    if not have or kept != days[:len(kept)]:
        state.update(days=[], index=[], r={})
        kept = []
    state.setdefault("index", [])
    for day in days[len(kept):]:
        snapshot = store.load(day_key(day))
        if not snapshot:
            return False
        _add_day(state, day, snapshot)
    extra = len(state["days"]) - DAYS
    if extra > 0:
        state["days"], state["index"] = state["days"][extra:], state["index"][extra:]
        state["r"] = {code: values[extra:] for code, values in state["r"].items() if any(v is not None for v in values[extra:])}
    return True


# ── 營收名次：每個月公布完算一次 ──

def revenue_ranks(revenue, months):
    """{代號: 0–1}。三項百分位平均：近三月年增、離近一年高點多近、比平常多賺多少（營收驚喜）。"""
    growth, near, surprise = {}, {}, {}
    for code in set().union(*(revenue.get(month, {}) for month in months[:3])):
        sales = [revenue.get(month, {}).get(code) for month in months]
        if None in sales[:12]:
            continue
        if max(sales[:12]) > 0:
            near[code] = sales[0] / max(sales[:12])
        if len(sales) >= 15 and None not in sales[12:15]:
            rate = _over(sum(sales[:3]), sum(sales[12:15]))
            if rate is not None:
                growth[code] = rate - 1
        if len(sales) >= 37 and None not in sales[:37]:
            more = [sales[n] - sales[n + 12] for n in range(25)]
            mean = sum(more[1:]) / 24
            spread = (sum((v - mean) ** 2 for v in more[1:]) / 24) ** 0.5
            if spread > 0:
                surprise[code] = (more[0] - mean) / spread
    tables = [_ranks(values) for values in (growth, near, surprise)]
    return _ranks({code: sum(table.get(code, MISSING) for table in tables) / 3 for code in near})


def fill_revenue(state, day, store):
    """換了新月份、而且「每月換」已經收齊，才重算；還沒收齊就沿用上個月的名次。"""
    months = _months_back(day, 37)
    if (state.get("rev") or {}).get("month") == months[0]:
        return
    table = store.load(REV_KEY) or {}
    if set(months[:REV_PAGES]) <= set(table.get("own") or []):
        state["rev"] = {"month": months[0], "p": {code: round(p, 4) for code, p in revenue_ranks(table["m"], months).items()}}


# ── 排名次 ──

def _shape(returns):
    """一檔的走勢、波動，以及線型合不合格。"""
    level, levels = 1.0, [1.0]
    for value in returns:
        level *= 1 + (value or 0) / 10000
        levels.append(level)
    recent = [(value or 0) / 10000 for value in returns[-SWING:]]
    mean = sum(recent) / len(recent)
    swing = (sum((v - mean) ** 2 for v in recent) / (len(recent) - 1)) ** 0.5
    average = lambda n: sum(levels[-n:]) / min(n, len(levels))
    m20, m60, m120 = average(20), average(60), average(120)
    return {"levels": levels, "swing": swing if swing > MIN_SWING else None,
            "up": level > m20 > m60 > m120 and level >= max(levels[-DAYS:]) * NEAR_HIGH}


def rank(returns, today, revenue, missing_days=0):
    """現在最強的 SIZE 檔，名次由前到後。

    returns：{代號: 日報酬（萬分之幾，舊到新）}；today：{代號: [日報酬, 收盤, 成交金額百萬, 名稱, …]}。
    """
    pool = {}
    for code, row in today.items():
        values = returns.get(code) or []
        if row[1] >= MIN_PRICE and row[2] >= MIN_VALUE_M and sum(v is not None for v in values) >= MIN_TRADED - missing_days:
            pool[code] = _shape(values)
    gain = lambda levels, n: levels[-1] / levels[-1 - min(n, len(levels) - 1)] - 1
    tables = [_ranks({code: gain(shape["levels"], n) / shape["swing"] for code, shape in pool.items() if shape["swing"]})
              for n in (SHORT, LONG)]
    scored = []
    for code, shape in pool.items():
        if shape["up"] and shape["swing"]:
            price = sum(table[code] for table in tables) / len(tables)
            scored.append((price * (1 - REV_WEIGHT) + revenue.get(code, MISSING) * REV_WEIGHT, code))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [{"code": code, "name": today[code][3], "close": today[code][1], "today": today[code][0], "place": place,
             "score": round(score, 4), "rev": revenue.get(code),
             "short": round(gain(pool[code]["levels"], SHORT), 4), "month": round(gain(pool[code]["levels"], 20), 4),
             "half": round(gain(pool[code]["levels"], LONG), 4), "spark": [round(v, 3) for v in pool[code]["levels"][-60:]]}
            for place, (score, code) in enumerate(scored[:SIZE], 1)]


def turning(returns, today, revenue):
    """還在低檔、正要轉強的股票，剛站回月線的在前，再看營收名次。

    ago：幾天前站回月線，None 是還在月線下；average：月線換算成現在的價位。
    """
    found = []
    for code, row in today.items():
        values = returns.get(code) or []
        if row[1] < MIN_PRICE or row[2] < TURN_VALUE_M or sum(v is not None for v in values) < MIN_TRADED:
            continue
        levels = [1.0]
        for value in values:
            levels.append(levels[-1] * (1 + (value or 0) / 10000))
        low, high, level = min(levels[-DAYS:]), max(levels[-DAYS:]), levels[-1]
        if high <= low or level > low * TURN_LOW or (level - low) / (high - low) > 0.5:
            continue
        above = [levels[at] > sum(levels[at - 19:at + 1]) / 20 for at in range(len(levels) - TURN_DAYS - 1, len(levels))]
        average = sum(levels[-20:]) / 20
        ago = next((n for n in range(TURN_DAYS) if above[-1 - n] and not above[-2 - n]), None) if above[-1] else None
        if ago is None and (above[-1] or level < average * TURN_BELOW):
            continue
        found.append({"code": code, "name": row[3], "close": row[1], "today": row[0], "ago": ago, "average": round(row[1] * average / level, 2),
                      "low": round(level / low - 1, 4), "rev": revenue.get(code)})
    found.sort(key=lambda item: (item["ago"] is None, -(item["rev"] if item["rev"] is not None else MISSING), item["code"]))
    return found[:TURN_SIZE]


def _low_picks(day, picks):
    """今天附在概念下的「底部轉強」，記下來才知道後來有沒有失敗。還在月線下的不算，因為還沒轉強過。"""
    return [{"code": row["code"], "name": row["name"], "listed": day, "ago": row["ago"], "failed": None} for row in picks if row and row["ago"] is not None]


def follow(turns, days, returns, today):
    """列過的每天看一次收盤有沒有跌回月線下。days、returns 都到今天為止；同一天重跑結果一樣。"""
    day, kept = days[-1], []
    for item in turns:
        values = returns.get(item["code"])
        if item["listed"] >= day or item["listed"] not in days or not values:
            continue                    # 今天列的等一下重記
        item, levels = dict(item), [1.0]
        for value in values:
            levels.append(levels[-1] * (1 + (value or 0) / 10000))
        if item["failed"] in (None, day):
            item["failed"] = day if levels[-1] < sum(levels[-20:]) / 20 else None
        age = len(days) - 1 - days.index(item["failed"] or item["listed"]) if (item["failed"] or item["listed"]) in days else len(days)
        if age >= (TURN_FAILED if item["failed"] else TURN_FOLLOW + 1):
            continue
        row = today.get(item["code"])
        if row:
            item.update(close=row[1], today=row[0])
        item["since"] = round(levels[-1] / levels[days.index(item["listed"]) - len(days)] - 1, 4)
        kept.append(item)
    return kept


def _follow_turns(state, board, days, store, revenue, catalogue):
    """補上還沒追蹤的日子。第一次照名單紀錄往回算，才不用等好幾天才看得到。"""
    past = [item for item in board["history"] if item[0] in days]
    turns, last = board.get("turns") or [], board.get("turns_day")
    todo = [at for at, item in enumerate(past) if item[0] > last] if last else range(max(len(past) - TURN_FOLLOW, 0), len(past))
    for at in todo or [len(past) - 1]:
        day, codes = past[at]
        end = days.index(day) + 1
        returns = {code: values[:end - len(days)] for code, values in state["r"].items()} if end < len(days) else state["r"]
        today = store.load(day_key(day))["r"]
        turns = follow(turns, days[:end], returns, today)
        rows = [{"code": code, "name": today[code][3] if code in today else code} for code in codes]
        picks = concept_groups({"rows": rows, "history": past[:at + 1], "turning": turning(returns, today, revenue), "turns": turns}, catalogue)
        listed = _low_picks(day, [item["next"] for item in picks])
        again = {item["code"] for item in listed}
        # 還在追蹤的留著原來那筆；失敗後又站回月線、再被列出來的重新開始
        going = {item["code"] for item in turns if not item["failed"]}
        turns = [item for item in turns if not item["failed"] or item["code"] not in again] + [item for item in listed if item["code"] not in going]
    return turns


def next_board(before, day, rows):
    """和前一天的名單比：名次升降、在榜幾天、誰進來誰出去。"""
    before = before or {}
    old = {row["code"]: row for row in before.get("rows") or []}
    codes = {row["code"] for row in rows}
    for row in rows:
        was = old.get(row["code"])
        row["days"] = was["days"] + 1 if was else 1
        row["move"] = was["place"] - row["place"] if was else None
        row["more"] = bool(was and was.get("more"))
    entered = [row for row in rows if old and row["code"] not in old]
    left = [row["name"] for code, row in old.items() if code not in codes]
    news = [item for item in before.get("news") or [] if item["day"] != _iso(day)]
    if entered:
        news.insert(0, {"day": _iso(day), "event_key": "radar_entered", "title": f"雷達新上榜 {len(entered)} 檔",
                        "detail": "、".join(row["name"] for row in entered), "evidence": {"codes": [row["code"] for row in entered]},
                        "stocks": [{"code": row["code"], "name": row["name"]} for row in entered]})
    history = [item for item in before.get("history") or [] if item[0] != day] + [[day, [row["code"] for row in rows]]]
    return {"day": day, "rows": rows, "history": history[-NEW_LOOK - NEW_DAYS:], "in": [row["name"] for row in entered], "out": left, "news": news[:10]}


def _iso(day):
    return f"{day[:4]}-{day[4:6]}-{day[6:]}"


def board_date(board):
    return date.fromisoformat(_iso(board["day"]))


def update(state, board, days, store, industry, catalogue=None):
    """days：手上有收盤的日子（舊到新）。industry(代號) 回傳產業名稱。catalogue：概念名冊，追蹤底部轉強用。

    回傳 (state, board, 說明)；資料不夠時 board 是 None。
    """
    state, days = dict(state or {}), days[-DAYS:]
    if len(days) < DAYS:
        return state, None, f"雷達 收盤還在補 {len(days)}/{DAYS} 天"
    if not fill(state, days, store):
        return state, None, "雷達 有一天收盤讀不到，下次再試"
    fill_revenue(state, days[-1], store)
    revenue = (state.get("rev") or {}).get("p") or {}
    todo = [day for day in days if day > board["day"]] if board else days[-SEED:]
    if not todo:                    # 改了排法重算今天：和前一天比的結果留著
        same = {row["code"]: row for row in board["rows"]}
        rows = rank(state["r"], store.load(day_key(days[-1]))["r"], revenue)
        for row in rows:
            was = same.get(row["code"]) or {}
            row.update(days=was.get("days", 1), move=was.get("move"), more=was.get("more", False))
        history = [item for item in board.get("history") or [] if item[0] != board["day"]]
        board = {**board, "rows": rows, "history": history + [[board["day"], [row["code"] for row in rows]]]}
    first, before = not board, board or {}
    for day in todo:
        back = len(days) - 1 - days.index(day)
        returns = {code: values[:len(values) - back] for code, values in state["r"].items()} if back else state["r"]
        board = next_board(board, day, rank(returns, store.load(day_key(day))["r"], revenue, back))
        if first and day == todo[0]:
            for row in board["rows"]:
                row["more"] = True          # 再往前就沒算了，只知道至少這麼多天
    if first:                       # 往回算的那幾天只是為了知道在榜多久，不補發通知
        board["news"] = [item for item in board["news"] if item["day"] == _iso(board["day"])]
    for row in board["rows"]:
        row["industry"] = industry(row["code"])
    board["turning"] = turning(state["r"], store.load(day_key(board["day"]))["r"], revenue)
    if catalogue and board["history"]:
        board.update(turns=before.get("turns"), turns_day=before.get("turns_day"))
        board.update(turns=_follow_turns(state, board, days, store, revenue, catalogue), turns_day=board["day"])
    board["market"] = round(state["index"][-1] / state["index"][-21] - 1, 4)
    return state, board, f"雷達 {_md(board['day'])} 排好 {len(board['rows'])} 檔，新上榜 {len(board['in'])} 檔"


# ── 畫面 ──

CSS = """
.st-group{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin:0 0 10px}
.st-group>div{padding:9px 5px;border-radius:12px;background:#EAF1F7;text-align:center}
.st-group small{display:block;overflow:hidden;font-size:12px;font-weight:500;color:#526071;white-space:nowrap;text-overflow:ellipsis}.st-group b{font-size:16px;font-weight:800}
.st-label{display:flex;justify-content:space-between;align-items:baseline;margin:2px 0 7px;font-size:13px;font-weight:700}.st-label small{font-size:12px;font-weight:500;color:var(--ink-soft,#667085)}
.st-group+.st-label{margin-top:16px;margin-bottom:0}
.st-fine{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;padding:10px 0;border-top:1px solid rgba(130,144,160,.2)}.st-label+.st-fine{border-top:0}
.st-fine b{font-size:15px;font-weight:700}.st-fine i{font-style:normal;font-size:15px;font-weight:800;white-space:nowrap}
.st-fine small{grid-column:1/-1;font-size:12.5px;line-height:1.55;color:var(--ink-soft,#667085)}
.st-card u{margin-left:7px;padding:1px 7px;border-radius:6px;font-size:12px;font-weight:700;text-decoration:none;white-space:nowrap;vertical-align:1px;background:#FFF1D6;color:#8A5300;-webkit-text-fill-color:#8A5300}
.st-card u.turn{background:#E1EEF7;color:#1F5C87;-webkit-text-fill-color:#1F5C87}.st-old{margin:4px 0 0;padding:12px 0 10px;border-top:1px solid var(--sw-line,#EDF0F4)}#swing-list .st-old{border-width:1px 0 0;border-radius:0;background:none;box-shadow:none}#swing-list .st-old>summary{font-size:13px;font-weight:500;color:var(--ink-soft,#667085)}
.st-card u.wait{background:#EDF0F4;color:#526071;-webkit-text-fill-color:#526071}
#swing-list .st-card .sw-k:first-of-type{border-top:0}.st-none{margin:4px 0 0;font-size:13px;color:var(--ink-soft,#667085)}
[data-st-pick]{cursor:pointer;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;-webkit-tap-highlight-color:transparent;transition:opacity .28s,transform .2s cubic-bezier(.22,.8,.26,1),background-color .2s,box-shadow .2s}
.st-fine[data-st-pick]{margin:0 -8px;padding-left:8px;padding-right:8px}.st-fine[data-on]{border-radius:12px}
[data-st-pick]:active{transform:scale(.98)}.is-picking [data-st-pick]:not([data-on]){opacity:.38}
#swing-list [data-st-pick][data-on]{background:#D5E7F4;box-shadow:inset 0 0 0 1.5px #1F5C87;border-top-color:transparent}
:root[data-ui-theme=night] #swing-list [data-st-pick][data-on]{background:#26455C;box-shadow:inset 0 0 0 1.5px #69B7DE}
#swing-list .st-fold>summary{display:flex;justify-content:space-between;align-items:center;margin:0;padding:0!important;border:0;background:none!important;box-shadow:none!important;list-style:none;cursor:pointer}
#swing-list .st-fold>summary::-webkit-details-marker,#swing-list .st-fold>summary:before{display:none}#swing-list .st-fold>summary h4{margin:0;font-size:16px;font-weight:700}#swing-list .st-rules{padding:16px}#swing-list .st-rules+.sw-note{margin-top:14px}
#swing-list .st-fold>summary:after{content:"";position:static!important;inset:auto!important;flex:none;width:7px;height:7px;margin:0 3px 0 0!important;border:solid #98A5B3;border-width:0 2px 2px 0;background:none;transform:translateY(-2px) rotate(45deg)}
#swing-list .st-fold[open]>summary:after{transform:translateY(2px) rotate(225deg)}#swing-list .st-fold[open]>summary{margin-bottom:12px}
#swing-list summary.sw-row.st-row{display:grid;grid-template-columns:26px minmax(0,1fr) 52px auto 12px;gap:4px 9px;align-items:center;padding:12px 0 11px!important}
#swing-list summary.sw-row.st-row:after{grid-area:1/5;justify-self:end;margin:0!important}
.st-no{font-style:normal;font-size:16px;font-weight:800;color:#8290A0;text-align:center}.st-no.top{font-size:19px;color:#E07B1A}
.st-row .sw-who b{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 6px}
.st-row .sw-who b>span{font-size:11.5px;font-weight:500;white-space:nowrap;color:var(--ink-soft,#667085)}
#swing-list .st-row .sw-who b>.st-new{padding:1px 6px;border-radius:6px;font-weight:700;background:#FFF1D6!important;color:#8A5300!important;-webkit-text-fill-color:#8A5300!important}
.st-row .sw-who b>.st-move{font-weight:700}
.st-spark{width:52px;height:30px}.st-spark path{fill:none;stroke:#1F5C87;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
:root[data-ui-theme=night] .st-spark path{stroke:#69B7DE}
.st-gain{grid-column:2/-1;display:flex;flex-wrap:wrap;gap:2px 12px;font-size:12.5px;font-weight:500;color:var(--ink-soft,#667085)}.st-gain>span{white-space:nowrap}.st-gain b{margin-left:4px;font-size:13px;font-weight:700}
.st-warn{color:#B25E00}
.st-change small{font-size:12.5px;color:var(--ink-soft,#667085)}.st-change p{margin:2px 0 12px;font-size:14px;line-height:1.6}
:root[data-ui-theme=night] .st-group>div{background:#223240}:root[data-ui-theme=night] #swing-list .st-group small{color:#A9B8C6!important;-webkit-text-fill-color:#A9B8C6!important}
:root[data-ui-theme=night] #swing-list .st-warn{color:#F0B45C!important;-webkit-text-fill-color:#F0B45C!important}
"""


def _gain(value):
    """漲幅：整數百分比就好，看的是大小。"""
    return f'<b>{_pct(value, 0)}</b>'


def _median(values):
    ordered, half = sorted(values), len(values) // 2
    return ordered[half] if len(ordered) % 2 else (ordered[half - 1] + ordered[half]) / 2


def _short_industry(name):
    return {"電腦及週邊設備業": "電腦週邊", "化學生技醫療": "生技醫療"}.get(name, name.removesuffix("工業").removesuffix("業") or name)


# 概念名冊裡意思一樣、名字不同的題材，算集中度時合成一個。
_SAME_CONCEPT = {old: new for new, olds in {
    "資安": ("資安服務", "資訊安全"),
    "系統整合": ("資訊系統整合", "資訊服務／系統整合與企業IT", "企業資訊服務"),
    "雲端服務": ("雲端服務與SI", "雲端服務 MSP"),
    "企業軟體": ("企業軟體與SaaS", "ERP／企業軟體"),
    "工業電腦": ("工業電腦與嵌入式系統", "工業電腦／嵌入式與邊緣運算", "邊緣AI工業電腦", "強固型筆電與工業運算"),
    "金融科技": ("金融科技與支付", "金融科技／支付、金融系統與數位服務"),
    "網通設備": ("寬頻與無線網路設備", "網路通訊設備", "5G通訊供應鏈", "5G小型基地台與射頻", "射頻與無線通信設備"),
    "低軌衛星": ("衛星通訊供應鏈（低軌／地面接收／RF／PCB／NTN）", "衛星射頻微波"),
    "AI伺服器": ("AI伺服器供應鏈", "AI伺服器與資料中心供應鏈", "AI伺服器整機與ODM", "GPU伺服器平台"),
    "輝達供應鏈": ("NVIDIA輝達供應鏈",), "蘋果供應鏈": ("Apple蘋果供應鏈",), "特斯拉供應鏈": ("Tesla特斯拉供應鏈",),
    "散熱": ("散熱零組件", "AI伺服器液冷系統與元件", "熱管／均熱板", "均熱板與熱管", "散熱與機構零組件", "CDU冷卻分配設備"),
    "PCB": ("硬板PCB", "PCB板廠", "HDI高密度板", "PCB與電路板組裝"),
    "載板": ("ABF載板", "IC載板（ABF／BT）"),
    "CPO／矽光子": ("矽光子供應鏈", "CPO共同封裝光學"),
    "光通訊": ("光通訊零組件", "光收發模組", "光纖連接與被動光元件"),
    "記憶體模組": ("記憶體模組／SSD", "企業SSD與工控儲存"),
    "電源管理IC": ("PMIC 電源管理 IC",), "微控制器": ("MCU 微控制器", "MCU微控制器"),
    "ASIC／矽智財": ("ASIC設計與矽智財（含AI／雲端自研晶片）", "ASIC設計服務", "矽智財IP", "IC設計與ASIC"),
    "封測": ("封測服務", "半導體封裝測試"),
    "碳化矽／氮化鎵": ("SiC碳化矽", "GaN氮化鎵", "第三代半導體（SiC／GaN）"),
    "電阻電容": ("電阻", "鋁質／固態電容", "MLCC（積層陶瓷電容，含NP0／C0G）"),
    "資料中心電源": ("資料中心電源與備援（PSU／BBU／Power Shelf／800V HVDC）", "伺服器電源", "BBU備援電池", "資料中心電力系統"),
    "智慧電網": ("智慧電網／電網數位化與能源管理",), "營建": ("住宅建商與不動產開發", "住宅建商", "建設／住宅開發與營造"),
    "遊戲": ("電玩遊戲", "遊戲與數位娛樂"), "隱形眼鏡": ("隱形眼鏡／角膜接觸鏡設計、製造與銷售",),
}.items() for old in olds}


def _is_new(history, codes):
    """這幾天才冒出來的族群：某天榜上達到 NEW_SIZE 檔，而那天之前 NEW_LOOK 天平均不到 NEW_BEFORE 檔。"""
    counts = [len(codes.intersection(names)) for _, names in history]
    return bool(counts) and counts[-1] >= NEW_SIZE and any(
        counts[at] >= NEW_SIZE and sum(counts[at - NEW_LOOK:at]) <= NEW_BEFORE * NEW_LOOK
        for at in range(max(len(counts) - NEW_DAYS, NEW_LOOK), len(counts)))


def concept_groups(board, catalogue, size=4):
    """榜上股票集中在哪些細分概念，新族群排最前面，再來看檔數；檔數一樣時範圍小的在前。至少兩檔才算。

    每個概念附上一檔「底部轉強」：同族群、還在低檔的股票。同一檔不重複出現在兩個概念。
    """
    rows, members = board["rows"], {}
    for key, group in catalogue.groups.items():
        if group.kind == "concept":
            members.setdefault(_SAME_CONCEPT.get(group.name, group.name), set()).update(catalogue.codes([key], "candidate"))
    found = []
    for name, codes in members.items():
        listed = [row for row in rows if row["code"] in codes]
        if len(listed) >= 2:
            found.append({"name": name, "stocks": [row["name"] for row in listed], "key": frozenset(row["code"] for row in listed),
                          "new": _is_new(board.get("history") or [], codes), "reach": len(codes), "codes": codes})
    result, seen, listed, turning_rows = [], set(), {row["code"] for row in rows}, board.get("turning") or []
    for item in sorted(found, key=lambda item: (not item["new"], -len(item["stocks"]), item["reach"], item["name"])):
        if item["key"] not in seen:                               # 同一批股票不用列兩次
            seen.add(item["key"])
            result.append(item)
    failed = {item["code"] for item in board.get("turns") or [] if item["failed"]}
    for item in result[:size]:
        item["next"] = next((row for row in turning_rows if row["code"] in item["codes"] and row["code"] not in listed
                             and not (row["ago"] is None and row["code"] in failed)), None)      # 剛失敗的不再列成「等轉強」
        if item["next"]:
            listed.add(item["next"]["code"])
    return result[:size]


def _open_k(row, note):
    """點開才讀 K 線和法人買賣，跟「波段」同一套。"""
    code = html.escape(row["code"])
    plan = html.escape(json.dumps({"marks": [], "exit": None, "support": True, "note": note}, ensure_ascii=False), quote=True)
    return f'<details class="sw-k" data-live="{code}" data-code="{code}" data-plan="{plan}">'


_K_BODY = ('<div class="sw-in"><div class="wbk"><div data-wbk="verdict" hidden></div><div data-wbk="chart"></div></div>'
           '<div data-flow><small>正在讀取法人買賣…</small></div></div></details>')


def _price_html(row):
    close, today = row["close"], row["today"]
    limit = price_limits.state(close, today * 100, row["code"])
    return (f'<div class="sw-px" data-live-box data-lim="{limit}"><data value="{close}" data-live-price>{_price(close).removesuffix(".0")}</data>'
            f'<small data-live-pct>{ {"up": "漲停 ", "down": "跌停 "}.get(limit, "")}{_pct(today)}</small></div>')


def _low_row(row, tag, name, text, note, warning=""):
    code = html.escape(row["code"])
    warn = f'<small class="st-warn">⚠ {html.escape(warning)}</small>' if warning else ""
    return (_open_k(row, note) + f'<summary class="sw-row st-low"><div class="sw-who"><b>{html.escape(row["name"])}{f'<u class="{tag}">{name}</u>' if name else ""}</b>'
            f'<small>{code}・{text}</small>{warn}</div>{_price_html(row)}</summary>{_K_BODY}')


def _next_html(row, concept, warning=""):
    level = price_levels.on_tick(row["average"], row["close"])
    level = price_levels.text(level if level >= row["average"] else level + price_levels.tick(level))     # 往上取，才真的站上
    wait = row["ago"] is None
    return _low_row(row, "wait" if wait else "turn", "等轉強" if wait else "底部轉強",
                    f'{html.escape(concept)}・{"站上" if wait else "跌破"} {level} {"才算" if wait else "算失敗"}', "還在底部的觀察名單，不是買賣建議", warning)


def _failed_html(item):
    return _low_row(item, "", "", f'{_md(item["failed"])} 失敗・列入後 {_pct(item["since"])}', "轉強失敗，已經跌回月線下")


def _low_card(concepts, turns, warnings):
    """底部備選：每個概念一檔還在低檔的。失敗的不算備選，收在最下面一行，點開才看得到。"""
    rows = sorted((item for item in concepts if item["next"]), key=lambda item: item["next"]["ago"] is None)
    failed = sorted((item for item in turns or [] if item["failed"] and "close" in item), key=lambda item: item["failed"], reverse=True)
    body = "".join([_next_html(item["next"], item["name"], warnings.get(item["next"]["code"], "")) for item in rows]) or '<p class="st-none">現在沒有</p>'
    if failed:
        body += f'<details class="st-fold st-old"><summary>最近失敗 {len(failed)} 檔</summary>{"".join(_failed_html(item) for item in failed)}</details>'
    return f'<div class="sw-card st-card st-lows"><h4>底部備選<small>同概念、還沒漲的</small></h4>{body}</div>'


def _pick(name, codes):
    """點一下只看這幾檔，再點一次還原；行為在 workbench_pages 的 pickGroup。"""
    return f'data-st-pick="{html.escape(" ".join(codes))}" data-name="{html.escape(name)}" data-no-haptic role="checkbox" aria-checked="false" tabindex="0"'


def _groups_html(rows, concepts):
    big = Counter(_short_industry(row["industry"]) for row in rows).most_common(4)
    fine = "".join(f'<div class="st-fine" {_pick(item["name"], sorted(item["key"]))}><b>{html.escape(item["name"])}{"<u>新族群</u>" if item["new"] else ""}</b><i>{len(item["stocks"])} 檔</i>'
                   f'<small>{html.escape("、".join(item["stocks"]))}</small></div>' for item in concepts)
    return ('<div class="sw-card st-card"><h4>強的集中在哪<small>點一下只看那幾檔</small></h4><p class="st-label">大類</p><div class="st-group">'
            + "".join(f'<div {_pick(name, [row["code"] for row in rows if _short_industry(row["industry"]) == name])}><small>{html.escape(name)}</small><b>{count} 檔</b></div>' for name, count in big) + '</div>'
            + (f'<p class="st-label">細分概念</p>{fine}' if fine else "") + '</div>')


def _row_html(row, warning=""):
    code = html.escape(row["code"])
    if row["move"] is None:
        tag = '<span class="st-new">新</span>' if row["days"] == 1 else ""
    elif row["move"]:
        tag = f'<span class="st-move {"up" if row["move"] > 0 else "down"}">{"↑" if row["move"] > 0 else "↓"}{abs(row["move"])}</span>'
    else:
        tag = ""
    revenue = "沒資料" if row["rev"] is None else f'前 {max(round((1 - row["rev"]) * 100), 1)}%'
    spark = f'<svg class="st-spark" viewBox="0 0 52 30" aria-hidden="true"><path d="{_line(row["spark"], 52, 30)}"/></svg>'
    warn = f'<span class="st-warn">⚠ {html.escape(warning)}</span>' if warning else ""
    return (_open_k(row, "這是強勢排名，不是買賣建議") + '<summary class="sw-row st-row">'
            f'<i class="st-no{" top" if row["place"] <= 3 else ""}">{row["place"]}</i>'
            f'<div class="sw-who"><b>{html.escape(row["name"])}{tag}</b><small>{code}・{html.escape(_short_industry(row["industry"]))}</small></div>{spark}{_price_html(row)}'
            f'<div class="st-gain"><span>2 週{_gain(row["short"])}</span><span>半年{_gain(row["half"])}</span><span>營收<b>{revenue}</b></span>{warn}</div></summary>{_K_BODY}')


def _rules():
    steps = (("選", "先看線型", "月線、季線、半年線由上往下排好，股價在最上面，離半年高點 10% 以內，當天成交 1 億以上。"),
             ("排", "再比誰強", "近 2 週和近半年的漲幅佔三分之二，營收成長佔三分之一，取前 20。收盤後排一次。"),
             ("準", "過去準不準", "2020 年以後，上榜 10 天平均比大盤多 0.9%（沒扣手續費和稅），10 天約有 6 天贏。"),
             ("新", "新族群", "同概念 3 檔以上在榜，之前一個月幾乎沒有。標 5 天。"),
             ("底", "底部備選", "離半年低點 20% 以內，5 天內剛站回月線，挑營收最好的。還沒站上的列「等轉強」。回測沒有比大盤好，當觀察用。"),
             ("敗", "轉強失敗", "列入後 10 個交易日內，收盤跌回月線下。過去每 3 檔約有 2 檔會失敗。標 5 天。"))
    return ('<details class="sw-card st-fold st-rules"><summary><h4>怎麼排的</h4></summary>'
            + "".join(f'<div class="sw-step"><i>{key}</i><div><b>{title}</b><p>{text}</p></div></div>' for key, title, text in steps) + "</details>")


def render(board, warnings=None, concepts=()):
    """warnings：{代號: 避雷的一句話}；concepts：concept_groups(board, 名冊) 的結果。"""
    warnings = warnings or {}
    if not board:
        body = '<div class="sw-hero is-out"><small>雷達</small><h3>正在整理</h3><p>第一次要讀半年的收盤，排好會自動換上。</p></div>' + _rules()
        return f'<style>{swing_list.CSS}{CSS}</style><section class="sw" id="swing-list" data-panel="雷達">{body}</section>'
    rows, day = board["rows"], _md(board["day"])
    market = f'{board["market"] * 100:+.0f}%'
    if rows:
        middle = _median([row["month"] for row in rows])
        hero = (f'<h3>現在最強 {len(rows)} 檔</h3><p>近一個月大盤 {market}，這 {len(rows)} 檔中間那檔 {middle * 100:+.0f}%。</p>')
    else:
        hero = f'<h3>現在沒有夠強的</h3><p>近一個月大盤 {market}，沒有股票通過線型這一關。</p>'
    parts = [f'<div class="sw-hero{"" if rows else " is-out"}"><small>{day} 收盤</small>{hero}</div>']
    if rows:
        parts.append(_groups_html(rows, concepts))
        if concepts or board.get("turns"):
            parts.append(_low_card(concepts, board.get("turns"), warnings))
        parts.append(f'<div class="sw-card st-rank"><h4><span data-st-title>強勢排行</span><small data-live-cap>{day} 收盤價</small></h4>'
                     + "".join(_row_html(row, warnings.get(row["code"], "")) for row in rows) + '</div>')
    names = lambda items: html.escape("、".join(items)) or "沒有"
    parts.append('<div class="sw-card"><h4>今天的變化</h4><div class="st-change">'
                 f'<small>新上榜</small><p>{names(board["in"])}</p><small>掉出去</small><p>{names(board["out"])}</p></div></div>')
    parts.append(_rules())
    parts.append('<p class="sw-note">這裡只看誰強，不是買賣建議。要照規則買賣，看「波段」。</p>')
    return f'<style>{swing_list.CSS}{CSS}</style><section class="sw" id="swing-list" data-panel="雷達">{"".join(parts)}</section>'
