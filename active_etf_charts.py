"""Shared axes and legends for ETF snapshot charts."""

from html import escape
from math import isfinite


def chart_number(value):
    for scale, suffix in ((100_000_000, "億"), (10_000, "萬")):
        if abs(value) >= scale:
            return f"{value / scale:,.2f}".rstrip("0").rstrip(".") + suffix
    return f"{value:,.3f}".rstrip("0").rstrip(".")


def tick_labels(ticks):
    """刻度間距夠大時不寫小數（3,102.75 → 3,103）。"""
    if abs(ticks[0] - ticks[-1]) >= 40 and max(map(abs, ticks)) < 10_000:
        return [f"{round(value):,}" for value in ticks]
    return [chart_number(value) for value in ticks]


def chart_tone(value):
    return "up" if value > 0 else "down" if value < 0 else "neutral"


def time_chart(rows, series, title, unit, *, steps=(), bars=False, signed=False, continuity=None, precision=2, digits=None):
    columns = [[float(row[key]) if row.get(key) is not None and isfinite(row[key]) else None
                for row in rows] for key, _ in series]
    known = [value for column in columns for value in column if value is not None]
    if not known:
        return '<p class="etf-caption">目前沒有可繪製的資料。</p>'

    right, top, bottom = 349, 16, 130
    low, high = min(known), max(known)
    if bars:
        low, high = min(0, low), max(0, high)
    if signed:
        high = max(abs(low), high) or 1
        low = -high
    elif high == low:
        pad = max(abs(high) * .04, .01)
        low, high = low - pad, high + pad

    ticks = [high - i * (high - low) / 4 for i in range(5)]
    labels = tick_labels(ticks) if digits is None else [f"{value + 0:.{digits}f}" for value in ticks]
    # 刻度數字越長，左邊就多留一點，免得開頭被切掉。
    left = max(48, 12 + 6 * max(map(len, labels)))

    def y(value):
        return bottom - (value - low) / (high - low) * (bottom - top)

    slot = (right - left) / len(rows)

    def x(i):
        if bars:
            return left + (i + .5) * slot
        if len(rows) == 1:
            return (left + right) / 2
        return left + i * (right - left) / (len(rows) - 1)

    grid = "".join(
        f'<path class="etfc-grid" d="M{left} {y(v):.1f}H{right}"/>'
        f'<text x="{left - 5}" y="{y(v) + 3:.1f}" text-anchor="end">{label}</text>' for v, label in zip(ticks, labels)
    )
    if bars:
        grid += f'<path class="etfc-zero" d="M{left} {y(0):.1f}H{right}"/>'
    dates = "".join(
        f'<text x="{x(i):.1f}" y="149" text-anchor="{anchor}">{escape(rows[i]["day"][5:])}</text>'
        for i in sorted({0, (len(rows) - 1) // 2, len(rows) - 1})
        for anchor in ["start" if i == 0 and len(rows) > 1 else "end" if i == len(rows) - 1 and len(rows) > 1 else "middle"]
    )
    drawings = []
    for index, ((key, label), column) in enumerate(zip(series, columns)):
        commands, marks = [], []
        previous = None
        for i, value in enumerate(column):
            if value is None:
                previous = None
                continue
            px, py = x(i), y(value)
            tooltip = escape(f'{rows[i]["day"]} · {label} {value:,.{precision}f} {unit}')
            if bars:
                width = max(1.4, min(19, slot * .67))
                height = max(1.6, abs(py - y(0)))
                tone = chart_tone(value) if signed else "warning"
                direction = "up" if value > 0 else "down" if value < 0 else "flat"
                marks.append(f'<rect class="etfc-fill-{tone}" data-etf-bar="{direction}" x="{px - width / 2:.2f}" '
                             f'y="{min(py, y(0)):.2f}" width="{width:.2f}" height="{height:.2f}" rx="1.5">'
                             f'<title>{tooltip}</title></rect>')
                continue
            connected = previous is not None and (not continuity or rows[i].get(continuity))
            if not connected:
                commands.append(f"M{px:.2f},{py:.2f}")
            elif key in steps:
                commands.append(f"H{px:.2f}V{py:.2f}")
            else:
                commands.append(f"L{px:.2f},{py:.2f}")
            if len(rows) <= 24 or not connected or i == len(rows) - 1:
                marks.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="2.6"><title>{tooltip}</title></circle>')
            previous = value
        trace = f'<path class="etfc-trace" d="{" ".join(commands)}" pathLength="1"/>' if commands else ""
        drawings.append(f'<g class="etfc-series-{index}">{trace}{"".join(marks)}</g>')

    keys = (("up", "正值"), ("down", "負值")) if bars and signed else (
        ("warning", series[0][1]),) if bars else tuple((str(i), name) for i, (_, name) in enumerate(series))
    legend = "".join(f'<span><i class="etfc-fill-{tone}"></i>{escape(label)}</span>' for tone, label in keys)
    return (f'<figure class="etfc-figure"><figcaption><b>{escape(title)}</b><small>{escape(unit)}</small></figcaption>'
            f'<svg viewBox="0 0 360 156" role="img" aria-label="{escape(title, quote=True)}">'
            f'{grid}{dates}{"".join(drawings)}</svg><div class="etfc-legend">{legend}</div></figure>')
