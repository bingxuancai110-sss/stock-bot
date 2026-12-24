"""持股關鍵價位通知：只有到了該考慮賣、守或加碼的價位才通知，單純漲跌不通知。

比的是「昨天收盤還在線的哪一邊，現在換邊了沒」：跌破支撐、跌破月線、從賺變賠、站上壓力。
價位用昨天以前的日線算好，盤中不會跟著跑；同一檔同方向一天只講一次，之後幾天反覆穿越也不再講，
除非又跌破更低的支撐。
"""
import price_levels
import push_layout

MARGIN = 0.01       # 要超過這條線 1% 才算，貼著線上下跳不通知
HOLD_MINUTES = 10   # 而且要維持這麼久，瞬間插針不通知
MIN_ROOM = 0.03     # 站上壓力但再漲不到 3% 又是下一個壓力，沒有意義就不講
QUIET_DAYS = 14     # 同一檔同方向，幾天內不重複；再跌破更低的支撐例外
MIN_BARS = 20
SETTLE_GAP = 0.01   # 日線最後一根和正式昨收差在這以內，當成少了收盤撮合


def average(closes, days):
    return round(sum(closes[-days:]) / days, 2) if len(closes) >= days else None


def settle_close(bar, prev):
    """昨天那根的收盤改用正式昨收。

    ETF 日線缺一天時是用五分線補的，少了 13:30 最後那筆撮合，會差個幾檔 (18.71 對 18.65)。
    差超過 1% 就不是這種小誤差 (除權息、分割或舊資料)，原樣留著讓後面的檢查擋下來。
    """
    day, close, high, low = bar
    if abs(close / prev - 1) > SETTLE_GAP:
        return bar
    return day, prev, max(high, prev), min(low, prev)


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
    down = [(text, line) for text, line in (("跌破支撐", levels["support"]), ("跌破月線", levels["ma20"]), ("跌破成本", cost)) if fell(line)]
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


def worth_saying(hit, bars, said_on, today):
    """最近講過同方向的就不重複；例外是後來又跌破更低的支撐。

    「更低」是指上次通知那天到昨天的最低價都沒碰到過這條線，在同一條線上下來回不算。
    """
    if not said_on:
        return True
    line = next((line for text, line in hit["reasons"] if text == "跌破支撐"), None)
    lows = [bar[3] for bar in bars if str(bar[0])[:10] >= said_on.isoformat()]
    return bool(line and said_on < today and lows and line < min(lows))


def money(value):
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}".rstrip("0").rstrip(".")


def _mine(hit):
    gain = hit["gain"]
    return "" if gain is None else "打平" if abs(gain) < .5 else f'{"賺" if gain > 0 else "賠"} {abs(gain):.0f}%'


def _next(hit, distance=False):
    """「下個支撐 867」；單獨一檔時再補離現在多遠。"""
    word, edge = ("支撐", "下面") if hit["side"] == "down" else ("壓力", "上面")
    if not hit["next"]:
        return f"{edge}沒有{word}了"
    far = f'（再{"跌" if hit["side"] == "down" else "漲"} {abs(hit["next"] / hit["price"] - 1) * 100:.0f}%）' if distance else ""
    return f'下個{word} {money(hit["next"])}{far}'


def _hold(hit):
    """每檔還要寫跌破哪條線時，一行放不下「下個支撐」，改短。"""
    return f'守 {money(hit["next"])}' if hit["next"] else "沒有支撐了"


def build(hits, names):
    """[(標題, 內文, [代號])]；同方向好幾檔合成一則，一檔一行，賠最多的排最前面。"""
    out = []
    for side in ("down", "up"):
        found = sorted(((code, hit) for code, hit in hits.items() if hit["side"] == side), key=lambda x: x[1]["gain"] or 0)
        if not found:
            continue
        codes = [code for code, _hit in found]
        if len(found) == 1:
            code, hit = found[0]
            text, line = hit["reasons"][0]
            now = push_layout.lines(f'股價 {money(hit["price"])}', _mine(hit))
            out.append((f"{names.get(code, code)} {text} {money(line)}", f"{now}\n{_next(hit, True)}", codes))
            continue
        same = {hit["reasons"][0][0] for _code, hit in found}
        rows = []
        for code, hit in found:
            broke = "" if len(same) == 1 else hit["reasons"][0][0].replace("跌破", "破")
            rows.append(f"{names.get(code, code)} " + "，".join(filter(None, [broke, _mine(hit), _next(hit) if not broke else _hold(hit)])))
        out.append((push_layout.who([names.get(code, code) for code in codes], same.pop() if len(same) == 1 else "跌破關鍵價"),
                    push_layout.rows(rows, "檔"), codes))
    return out
