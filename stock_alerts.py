"""盤中急漲急跌、收盤重點兩種通知：看哪些數字、怎麼寫。

手機通知一眼只看得到幾行，所以只講和自己有關的：大盤、我的組合、我的股票、法人對我的股票做了什麼。
行情是 position_intraday.lines() 的 {代號: {day, prev, p: [[開盤後第幾分鐘, 價], …]}}。
"""

INDEX = "^TWII"
INDEX_LEVELS = (1.5, 3.0, 5.0)   # 大盤當天漲跌超過幾 % 提醒一次
STOCK_LEVELS = (5.0, 9.5)        # 個股：明顯漲跌、接近漲跌停
FAST_MINUTES, FAST_PCT = 30, 1.0  # 大盤半小時內的急漲急跌
DAILY_CAP = 6                    # 一人一天最多幾則盤中通知
MAX_ROWS = 4


def change(line):
    return (line["p"][-1][1] / line["prev"] - 1) * 100


def word(pct):
    return "平盤" if abs(pct) < .05 else f'{"漲" if pct > 0 else "跌"} {abs(pct):.1f}%'


def _price(value):
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}".rstrip("0").rstrip(".")


def today_lines(lines, day):
    """只留今天的行情；Yahoo 還停在前一個交易日的不算。"""
    return {code: line for code, line in lines.items() if line["day"] == day and line["p"] and line["prev"]}


def _crossed(name, pct, levels, sent):
    """這次跨過的門檻 (還沒通知過的)；一次跳過兩級就只講最大的，兩級都記成通知過。"""
    side = "up" if pct > 0 else "down"
    keys = [f"intraday_{name}_{side}_{level:g}" for level in levels if abs(pct) >= level]
    return keys if keys and keys[-1] not in sent else []


def _fast_move(points):
    """半小時內大盤的變化 %；資料不夠長就是 None。"""
    minute, now = points[-1]
    before = [price for at, price in points if at <= minute - FAST_MINUTES]
    return (now / before[-1] - 1) * 100 if before else None


def intraday(lines, held, watched, names, sent):
    """(標題, 內文, 這次要記下的 key)；沒有新的大動作就回 None。"""
    keys, title, body = [], "", []
    index = lines.get(INDEX)
    if index:
        pct, now = change(index), index["p"][-1][1]
        crossed = _crossed("index", pct, INDEX_LEVELS, sent)
        fast = _fast_move(index["p"])
        side = "up" if (fast or 0) > 0 else "down"
        hurry = fast is not None and abs(fast) >= FAST_PCT and f"intraday_index_fast_{side}" not in sent
        if crossed or hurry:
            keys += crossed + ([f"intraday_index_fast_{side}"] if hurry else [])
            title = f"大盤半小時急{word(fast)}" if hurry else f"大盤今天{word(pct)}"
            body.append(f"加權指數 {now:,.0f} 點，今天{word(pct)}")
    moved = []
    for code in dict.fromkeys([*held, *watched]):
        line = lines.get(code)
        crossed = _crossed(code, change(line), STOCK_LEVELS, sent) if line else []
        if crossed:
            keys += crossed
            moved.append((code not in held, -abs(change(line)), code))
    moved.sort()
    for _watch, _size, code in moved[:MAX_ROWS]:
        pct = change(lines[code])
        near = "，接近漲停" if pct >= STOCK_LEVELS[-1] else "，接近跌停" if pct <= -STOCK_LEVELS[-1] else ""
        body.append(f'{names.get(code, code)} {word(pct)}{near}，現價 {_price(lines[code]["p"][-1][1])}{"" if code in held else "（自選）"}')
    if len(moved) > MAX_ROWS:
        body.append(f"另外 {len(moved) - MAX_ROWS} 檔也有大動作")
    if not keys:
        return None
    if not title:
        first = moved[0][2]
        title = f"{names.get(first, first)} 今天{word(change(lines[first]))}" + (f"，另有 {len(moved) - 1} 檔" if len(moved) > 1 else "")
    newest = max(line["p"][-1][0] for line in lines.values())
    body.append(f"{9 + newest // 60:02d}:{newest % 60:02d} 的價格，可能稍有延遲")
    return title, "\n".join(body), keys


def _names(rows, show):
    return "、".join(show(*row) for row in rows)


def closing(lines, held, watched, names, portfolio_pct=None, lots=None, extra=()):
    """收盤重點 (標題, 內文)；什麼都沒有就回 None。

    lots: {代號: 三大法人合計張數}；extra: 沒有持股和自選的人改看的市場消息。
    """
    index = lines.get(INDEX)
    market = change(index) if index else None
    title = f"今天收盤：大盤{word(market)}" if market is not None else "今天收盤重點"
    body = []
    codes = [code for code in dict.fromkeys(held or watched)]
    whose = "持股" if held else "自選"
    if held and portfolio_pct is not None:
        gap = "" if market is None or abs(portfolio_pct - market) < .3 else "，比大盤好" if portfolio_pct > market else "，比大盤差"
        body.append(f"你的持股{word(portfolio_pct)}{gap}")
    moves = sorted((change(lines[code]), code) for code in codes if code in lines)
    down = [(names.get(code, code), pct) for pct, code in moves if pct <= -.05][:3]
    up = [(names.get(code, code), pct) for pct, code in reversed(moves) if pct >= .05][:3]
    show = lambda name, pct: f"{name} {abs(pct):.1f}%"
    # 跌的日子先講跌最多的，漲的日子先講漲最多的
    rows = [("跌最多", down), ("漲最多", up)]
    if (portfolio_pct if portfolio_pct is not None else market or 0) > 0:
        rows.reverse()
    body += [f"{label}：{_names(found, show)}" for label, found in rows if found]
    traded = sorted((lots[code], code) for code in codes if (lots or {}).get(code))
    for label, found in (("法人賣", [r for r in traded if r[0] < 0][:3]), ("法人買", [r for r in reversed(traded) if r[0] > 0][:3])):
        if found:
            body.append(f"{label}你的{whose}：" + _names(found, lambda amount, code: f"{names.get(code, code)} {abs(amount):,} 張"))
    if not codes:
        body += list(extra)
    return (title, "\n".join(body)) if body or market is not None else None
