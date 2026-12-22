"""持股關鍵價位通知：只有到了該考慮賣、守或加碼的價位才通知，單純漲跌不通知。

比的是「昨天收盤還在線的哪一邊，現在換邊了沒」：跌破支撐、跌破月線、從賺變賠、站上壓力。
價位用昨天以前的日線算好，盤中不會跟著跑；同一檔同方向一天只講一次，之後幾天反覆穿越也不再講。
"""
import price_levels

MARGIN = 0.01       # 要超過這條線 1% 才算，貼著線上下跳不通知
HOLD_MINUTES = 10   # 而且要維持這麼久，瞬間插針不通知
MIN_ROOM = 0.03     # 站上壓力但再漲不到 3% 又是下一個壓力，沒有意義就不講
QUIET_DAYS = 14     # 同一檔同方向，幾天內不重複
MIN_BARS = 20


def average(closes, days):
    return round(sum(closes[-days:]) / days, 2) if len(closes) >= days else None


def daily_levels(bars):
    """bars：到昨天為止的日線 (日期, 收盤, 最高, 最低)。天數太少就回 None。"""
    bars = bars[-60:]
    if len(bars) < MIN_BARS:
        return None
    closes = [bar[1] for bar in bars]
    ma20, ma60 = average(closes, 20), average(closes, 60)
    return {"bars": bars, "prev": closes[-1], "ma20": ma20, "ma60": ma60,
            "support": price_levels.structure_level(bars, closes[-1], "support", ma20, ma60)[0],
            "resistance": price_levels.structure_level(bars, closes[-1], "resistance", ma20, ma60)[0]}


def steady_prices(points):
    """[現在的價格, 至少十分鐘前的價格]；開盤還不夠久就回空的。"""
    minute, now = points[-1]
    before = [price for at, price in points if at <= minute - HOLD_MINUTES]
    return [now, before[-1]] if before else []


def crossing(levels, prices, cost):
    """現在換邊的線：{side, reasons: [(文字, 價位)], next}；沒有就回 None。"""
    if not prices:
        return None
    prev, price, high, low = levels["prev"], prices[0], max(prices), min(prices)
    fell = lambda line: line and prev >= line and high < line * (1 - MARGIN)
    down = [(text, line) for text, line in (("跌破支撐", levels["support"]), ("跌破月線", levels["ma20"]), ("從賺變賠，跌破成本", cost)) if fell(line)]
    line = levels["resistance"]
    up = [("站上壓力", line)] if line and prev <= line and low > line * (1 + MARGIN) else []
    if not down and not up:
        return None
    side = "support" if down else "resistance"
    after = price_levels.structure_level(levels["bars"], price, side, levels["ma20"], levels["ma60"])[0]
    if up and not down and after and after / price - 1 < MIN_ROOM:
        return None
    return {"side": "down" if down else "up", "reasons": down or up, "price": price,
            "gain": (price / cost - 1) * 100 if cost else None,
            "next": after}


def money(value):
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}".rstrip("0").rstrip(".")


def _gain(hit):
    gain = hit["gain"]
    if gain is None:
        return ""
    return "你目前打平" if abs(gain) < .5 else f'你{"還賺" if hit["side"] == "down" else "目前賺"} {gain:.0f}%' if gain > 0 else f"你目前賠 {-gain:.0f}%"


def _single(name, hit):
    text, line = hit["reasons"][0]
    also = [reason.split("，")[-1] for reason, _line in hit["reasons"][1:]]
    first = "，".join(filter(None, [f'現價 {money(hit["price"])}', _gain(hit)])) + "。" + (f'同時也{"、".join(also)}。' if also else "")
    far = abs(hit["next"] / hit["price"] - 1) * 100 if hit["next"] else 0
    if hit["side"] == "down":
        then = (f'站不回 {money(line)} 的話，下一個支撐在 {money(hit["next"])}，再跌 {far:.0f}% 會到。' if hit["next"]
                else f"站不回 {money(line)} 的話，下面近 60 天沒有支撐，先想好要守在哪裡。")
    else:
        then = (f'守住 {money(line)} 的話，下一個壓力在 {money(hit["next"])}，再漲 {far:.0f}% 會到。' if hit["next"]
                else f"上面近 60 天沒有壓力，{money(line)} 從壓力變成要守住的價位。")
    return f"{name} {text} {money(line)}", f"{first}\n{then}"


def build(hits, names):
    """[(標題, 內文, [代號])]；同方向一檔寫完整，好幾檔就合成一則、一檔一行。"""
    out = []
    for side, words in (("down", "跌破關鍵價位"), ("up", "站上壓力")):
        found = {code: hit for code, hit in hits.items() if hit["side"] == side}
        if len(found) == 1:
            code, hit = next(iter(found.items()))
            out.append((*_single(names.get(code, code), hit), [code]))
        elif found:
            rows = []
            for code, hit in found.items():
                text, line = hit["reasons"][0]
                after = f'下一個{"支撐" if side == "down" else "壓力"} {money(hit["next"])}' if hit["next"] else ""
                rows.append(f'{names.get(code, code)} {text.split("，")[-1]} {money(line)}，' + "，".join(filter(None, [_gain(hit), after])))
            out.append((f"{len(found)} 檔持股{words}", "\n".join(rows[:6] + ([f"還有 {len(rows) - 6} 檔"] if len(rows) > 6 else [])), list(found)))
    return out
