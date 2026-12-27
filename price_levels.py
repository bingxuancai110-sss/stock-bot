"""結構型支撐、壓力：近 60 天的波段高低點加上月線、季線，相近的併成一個價位。

不用單次插針的低點當支撐。個股頁、選股和持股提醒共用同一套，數字才會一致。
bars 由舊到新，每根是 (日期, 收盤, 最高, 最低, …)。
"""

from price_limits import _tick as tick

RADIUS = 2
TOLERANCE = 0.015
FAR = 0.20         # 離現價超過兩成：價位照樣列，但要說明太遠，不適合等到那裡才停損
LAUNCH_DAYS = 20   # 起漲點最多往回找幾天
BASE_DAYS = 5      # 整理區至少幾天
BASE_RANGE = 1.12  # 整理區的收盤價高低最多差多少
LIMIT = 1.11       # 一天漲超過這個幅度是減資之類的調整，不是跳空
TRAIL = 0.80       # 移動停損：近 60 天最高收盤價的幾成


def on_tick(level, close=None):
    """把算出來的平均值改成掛得出去的價位。給了現價，就保證還在現價原本的那一邊。"""
    if level is None:
        return None
    step = tick(level)
    price = round(round(level / step) * step, 2)
    if close is not None and level != close and (price - close) * (level - close) <= 0:
        price = round(price + (step if level > close else -step), 2)
    return price


def _pivots(bars, side):
    column = 3 if side == "support" else 2
    found = []
    for i in range(RADIUS, len(bars) - RADIUS):
        level = bars[i][column]
        around = [[bars[j][column] for j in span if bars[j][column] is not None]
                  for span in (range(i - RADIUS, i), range(i + 1, i + RADIUS + 1))]
        if level is None or min(map(len, around)) < RADIUS:
            continue
        if all(level <= min(part) if side == "support" else level >= max(part) for part in around):
            found.append((float(level), i, 2.0))
    return found


def _launch(bars, close):
    """起漲點：最近一串還沒補的向上跳空，第一個跳空前那根的低點。沒有跳空就用最近一段整理區的低點。"""
    if any(None in bar[1:4] for bar in bars):
        return None
    floor, found = bars[-1][3], None
    for i in range(len(bars) - 2, max(len(bars) - 1 - LAUNCH_DAYS, 0), -1):
        if bars[i][2] < min(floor, close) and bars[i + 1][1] <= bars[i][1] * LIMIT:
            found = i
        elif found is not None and found - i > 3:
            break
        floor = min(floor, bars[i][3])
    if found is not None:
        return bars[found][3]
    for end in range(len(bars), BASE_DAYS - 1, -1):
        start = end - BASE_DAYS
        closes = [bar[1] for bar in bars[start:end]]
        if max(closes) / min(closes) > BASE_RANGE or max(closes) >= close:
            continue
        while start and max(*closes, bars[start - 1][1]) / min(*closes, bars[start - 1][1]) <= BASE_RANGE:
            start -= 1
            closes.append(bars[start][1])
        return min(bar[3] for bar in bars[start:end])
    return None


def structure_level(bars, close, side, ma20=None, ma60=None):
    """(價位, 強度)；side 是 support（在現價下方找）或 resistance（在現價上方找），找不到回 (None, 0.0)。

    急漲的股票一路沒有拉回，波段低點會落在很遠的地方；支撐離現價超過兩成時，改看有沒有更近的起漲點。
    """
    level, strength = _structure(bars, close, side, ma20, ma60)
    if side == "support" and bars and (level is None or far(level, close)):
        start = _launch(bars[-60:], close)
        if start and (level or 0) < start < close:
            return on_tick(float(start), close), 2.0
    return on_tick(level, close), strength


def _structure(bars, close, side, ma20, ma60):
    bars = bars[-60:]
    last = len(bars) - 1
    candidates = _pivots(bars, side) + [(float(ma), last, 1.0) for ma in (ma20, ma60) if ma]
    clusters = []  # [價位總和, 個數, 強度, 最近一次在第幾根]
    for level, index, strength in sorted(candidates):
        if not (level < close if side == "support" else level > close):
            continue
        for cluster in clusters:
            center = cluster[0] / cluster[1]
            if abs(level - center) / center <= TOLERANCE:
                cluster[0] += level
                cluster[1] += 1
                cluster[2] += strength
                cluster[3] = max(cluster[3], index)
                break
        else:
            clusters.append([level, 1, strength, index])
    if not clusters:
        return None, 0.0
    scored = []
    for total, count, strength, index in clusters:
        center = total / count
        recency = max(0.55, 1.0 - max(0, last - index) / 120.0)
        scored.append((strength * recency - abs(close - center) / close * 100 * 0.08, center, strength, count))
    _score, center, strength, count = max(scored)
    return round(center, 2), round(strength + count * 0.25, 2)


def pair(bars, close):
    """(支撐, 壓力)：近 60 天有根據的兩個價位，股價創高或創低、那一邊沒有價位時給 None。

    bars 只放到前一個交易日。和個股頁「股價/技術面」必須是同一組數字，再遠也照給，包括結構證據不足時退回均線和區間高低點。
    """
    bars = bars[-60:]
    closes = [bar[1] for bar in bars]
    if len(bars) < 20:
        return None, None
    ma20 = round(sum(closes[-20:]) / 20, 2)
    ma60 = round(sum(closes) / 60, 2) if len(bars) >= 60 else None
    support = structure_level(bars, close, "support", ma20, ma60)[0]
    resistance = structure_level(bars, close, "resistance", ma20, ma60)[0]
    if support is None:
        lows = [min(bar[3] for bar in bars[-20:]), min(bar[3] for bar in bars)]
        support = max((round(x, 2) for x in (ma20, ma60, *lows) if x and x < close), default=None)
    if resistance is None:
        highs = [max(bar[2] for bar in bars[-20:]), max(bar[2] for bar in bars)]
        resistance = min((round(x, 2) for x in highs if x > close), default=None)
    return on_tick(support, close), on_tick(resistance, close)


def trail(closes, support):
    """(移動停損價, 最高收盤)：支撐太遠或沒有時才給。已經比最高收盤低兩成就沒有停損價，只回最高收盤。

    closes 是包含今天的收盤價，由舊到新。
    """
    close, peak = closes[-1], max(closes[-60:])
    if support and not far(support, close):
        return None, None
    stop = on_tick(peak * TRAIL)
    return (stop if (support or 0) < stop < close else None), peak


def text(level):
    """價位的寫法，每個畫面都一樣：不到 100 元寫兩位小數（19.50），其他把後面的 0 拿掉。"""
    return f"{level:,.2f}" if abs(level) < 100 else f"{level:,.2f}".rstrip("0").rstrip(".")


def far(level, close):
    return abs(level / close - 1) > FAR
