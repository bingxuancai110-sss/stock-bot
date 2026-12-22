"""結構型支撐、壓力：近 60 天的波段高低點加上月線、季線，相近的併成一個價位。

不用單次插針的低點當支撐。個股頁、選股和持股提醒共用同一套，數字才會一致。
bars 由舊到新，每根是 (日期, 收盤, 最高, 最低, …)。
"""

RADIUS = 2
TOLERANCE = 0.015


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


def structure_level(bars, close, side, ma20=None, ma60=None):
    """(價位, 強度)；side 是 support（在現價下方找）或 resistance（在現價上方找），找不到回 (None, 0.0)。"""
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
