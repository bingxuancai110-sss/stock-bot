"""Read-only web and LINE presentation for the Taiwan industry map."""
from datetime import date, datetime, timezone, timedelta
from html import escape
import json
from math import ceil, floor, log10
from threading import Lock
from urllib.parse import urlencode

import line_cards
from industry_map import (QUADRANTS, STATES, WINDOWS, benchmark_return, period_metrics,
                          daily_industry_rotation, industry_id, quadrant, stock_indicators,
                          stock_volume_ratio, summarize)

PATH = "/web/industry-map"
LABELS = {"return": "漲跌幅", "relative": "相對大盤", "turnover": "成交金額", "up_ratio": "上漲占比"}
TAIPEI = timezone(timedelta(hours=8))


def url(**query):
    return PATH + ("?" + urlencode(query) if query else "")


def pct(value, suffix="%"):
    return "—" if value is None else f"{value:+.2f}{suffix}"


def money(value):
    return "—" if value is None else f"{value / 1e8:,.2f} 億"


def tone(value):
    return "up" if value is not None and value > 0 else "down" if value is not None and value < 0 else "flat"


def membership_label(catalogue, code, key, status):
    label = STATES[status]
    if not catalogue.rank_eligible.get((code, key), True) and status != "watch_unverified":
        label += "・不納排名"
    return label


def tag_links(catalogue, code, *, compact=False):
    tags = catalogue.stock_tags.get(code, ())
    if not tags:
        return ""

    def link(item):
        key, name, status = item
        label = membership_label(catalogue, code, key, status)
        target = url(group=key, focus=code,
                     mode="verified" if status == "production_verified" else "candidate")
        style = ('' if compact else ' style="border:1px solid currentColor;border-radius:18px;'
                  'padding:5px 9px;font-size:.78rem;text-decoration:none"')
        if compact:
            eligible = catalogue.rank_eligible.get((code, key), True)
            compact_label = ("待驗證" if status == "watch_unverified" else "不排名")
            badge = f' <small>{compact_label}</small>' if not eligible else ""
        else:
            badge = f' <small>{label}</small>'
        title = f' title="{escape(name)} · {label}"' if compact else ""
        return (f'<a{style}{title} data-app-nav="1" href="{escape(target)}">'
                f'<span>#{escape(name)}</span>{badge}</a>')

    if not compact:
        return ('<div class="im-stock-tags" style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px">'
                + "".join(map(link, tags)) + '</div>')

    # Verified and initial classifications take precedence; tentative links
    # are still available with a visibly different status.
    priority = {"production_verified": 0, "watch_unverified": 2}
    ordered = sorted(tags, key=lambda item: priority.get(item[2], 1))
    classifications = [item for item in ordered if item[2] != "watch_unverified"]
    tentative = [item for item in ordered if item[2] == "watch_unverified"]
    primary = link(classifications[0]) if classifications else ""
    remaining = classifications[1:]
    count = len(remaining) + len(tentative)
    if not count:
        return f'<div class="p2-concept-tags" aria-label="概念股標籤">{primary}</div>'
    label = f'其他題材 ＋{count}' if primary else f'待核對題材 ＋{count}'
    extra = '<div class="p2-concept-links">' + "".join(map(link, remaining)) + '</div>' if remaining else ""
    if tentative:
        extra += ('<div class="p2-concept-watch"><b>待核對</b>'
                  '<p>題材關聯尚缺可核對的來源，未納入族群統計。</p>'
                  '<div class="p2-concept-links">' + "".join(map(link, tentative)) + '</div></div>')
    return (f'<div class="p2-concept-tags has-more" aria-label="概念股標籤">{primary}'
            f'<details class="p2-concept-more"><summary>{label}</summary>'
            f'<div class="p2-concept-extra">{extra}</div></details></div>')


def select(name, choices, value, label):
    options = "".join(f'<option value="{escape(str(key))}"{" selected" if key == value else ""}>{escape(title)}</option>'
                      for key, title in choices)
    return f'<label>{label}<select name="{name}">{options}</select></label>'


def controls(args, *, window, kind, mode, weight, sort, query, group="", view=""):
    options = [
        select("days", [(n, "今日" if n == 1 else f"{n} 日") for n in WINDOWS], window, "期間"),
        select("kind", [("industry", "大類產業"), ("concept", "細分概念")], kind, "分類"),
        select("mode", [("candidate", "含初步分類"), ("verified", "僅已驗證")], mode, "驗證狀態"),
        select("weight", [("equal", "等權"), ("cap", "市值加權")], weight, "權重"),
        select("sort", LABELS.items(), sort, "排序"),
    ]
    view = view or args.get("view")
    view_field = f'<input type="hidden" name="view" value="{escape(view)}">' if view in BOARD_VIEWS else ""
    if view == "ranking" and kind == "concept" and not group:
        # 概念排行自己有期間、搜尋和排序，這裡只留分類。
        return (f'<form class="im-controls" action="{PATH}" method="get">{view_field}'
                f'<div class="im-control-row"><div class="im-selects im-one">{options[1]}</div>'
                '<button type="submit">套用</button></div></form>')
    group_field = (f'<input type="hidden" name="group" value="{escape(group)}">'
                   f'<input type="hidden" name="sort" value="{escape(sort)}">'
                   f'<input type="hidden" name="page" value="{escape(str(args.get("page", 1)))}">'
                   f'<input type="hidden" name="q" value="{escape(query)}">'
                   f'<input type="hidden" name="rank_page" value="{escape(str(args.get("rank_page", 1)))}">'
                   if group else "")
    advanced_open = " open" if mode != "candidate" or weight != "equal" or (not group and sort != "return") else ""
    search = (f'<input type="search" name="q" aria-label="搜尋題材、公司名稱或股票代號" '
              f'placeholder="搜尋題材、公司或股票代號" value="{escape(query)}">' if not group else "")
    visible_options = options[:1] if group else options[:2]
    advanced_options = options[2:-1] if group else options[2:]
    return f"""<form class="im-controls{" im-detail-controls" if group else ""}" action="{PATH}" method="get">
      {group_field}{view_field}
      {search}
      <div class="im-control-row"><div class="im-selects">{''.join(visible_options)}</div>
        <button type="submit">套用</button></div>
      <details class="im-advanced"{advanced_open}><summary>進階篩選</summary>
        <div class="im-selects">{''.join(advanced_options)}</div></details>
    </form>"""


_MARKET_METRICS_LOCK = Lock()
_MARKET_METRICS = {"days": None, "data": {}}


def _market_metrics(days, stop, window, weight):
    """Every stock's period result at one end point, shared by all groups.

    A stock's compound return over a window does not depend on which group asks,
    yet hundreds of groups x 7-20 end points recomputed it ~27,000 times per page.
    Entries are tied to this exact days list (held, so its id cannot be reused).
    """
    key = (stop, window, weight)
    with _MARKET_METRICS_LOCK:
        if _MARKET_METRICS["days"] is days:
            hit = _MARKET_METRICS["data"].get(key)
            if hit is not None:
                return hit
            matrix = _MARKET_METRICS.get("matrix")
        else:
            matrix = None
    if matrix is None:
        matrix = _market_matrix(days)
    metrics = _matrix_period_metrics(matrix, days, stop, window, weight)
    with _MARKET_METRICS_LOCK:
        if _MARKET_METRICS["days"] is not days:
            _MARKET_METRICS["days"], _MARKET_METRICS["data"] = days, {}
        _MARKET_METRICS["matrix"] = matrix
        _MARKET_METRICS["data"][key] = metrics
    return metrics


def _market_matrix(days):
    """Day x stock arrays of growth factors and turnover; NaN marks a missing point."""
    import numpy as np
    codes = sorted({code for daily in days for code in daily["quotes"]})
    index = {code: column for column, code in enumerate(codes)}
    factors = np.full((len(days), len(codes)), np.nan)
    turnover = np.full((len(days), len(codes)), np.nan)
    present = np.zeros((len(days), len(codes)), dtype=bool)
    traded = np.zeros((len(days), len(codes)), dtype=bool)
    for row_index, daily in enumerate(days):
        for code, row in daily["quotes"].items():
            column = index[code]
            factors[row_index, column] = 1 + row[0] / 100
            present[row_index, column] = True
            if row[3] is not None:
                turnover[row_index, column] = row[3]
                traded[row_index, column] = True
    return codes, factors, turnover, present, traded


def _matrix_period_metrics(matrix, days, stop, window, weight):
    """Same result as period_metrics(days[:stop], <every stock>, window, weight).

    Reducing along the day axis multiplies and adds one day after another, in
    the same order as math.prod / sum, so the floats are identical.
    """
    import numpy as np
    if stop < window or stop < 1:
        return {}
    codes, factors, turnover, present, traded = matrix
    rows = slice(stop - window, stop)
    valid = present[rows].all(axis=0)
    growth = np.multiply.reduce(factors[rows], axis=0)
    turnover_ok = traded[rows].all(axis=0)
    turnover_sum = np.add.reduce(turnover[rows], axis=0)
    before = days[stop - window - 1]["quotes"] if stop > window else {}
    result = {}
    for column in np.flatnonzero(valid).tolist():
        code = codes[column]
        prior = before.get(code)
        cap = prior[1] * prior[4] if prior and prior[4] and prior[1] else None
        if weight == "cap" and not cap:
            continue
        result[code] = {
            "return": 100 * (float(growth[column]) - 1),
            "weight": cap if weight == "cap" else 1,
            "turnover": float(turnover_sum[column]) if turnover_ok[column] else None,
        }
    return result


def history(days, codes, window, weight, points=7):
    end_points = range(max(1, len(days) - points), len(days) + 1)
    result = []
    previous = None
    for stop in end_points:
        active = days[:stop]
        value = summarize(codes, _market_metrics(days, stop, window, weight),
                          benchmark_return(active, window))
        relative = value["relative"]
        momentum = relative - previous if relative is not None and previous is not None else None
        result.append({"day": active[-1]["day"], "relative": relative, "momentum": momentum,
                       "return": value["return"], "quadrant": quadrant(relative, momentum)})
        previous = relative
    return result[-points:]


def _chart_runs(points):
    run = []
    for point in points:
        if point is not None:
            run.append(point)
        elif run:
            yield run
            run = []
    if run:
        yield run


def _polyline(points, classes):
    coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
    return f'<polyline class="{classes}" points="{coords}" fill="none"/>'


def _axis(values, floor_span=.5):
    """把軸收在有點的範圍，但一定看得到 0 那條線；回傳 (下限, 上限, 刻度)。"""
    low, high = min(0, *values), max(0, *values)
    span = max(high - low, floor_span)
    low, high = low - .14 * span, high + .14 * span
    unit = 10 ** floor(log10((high - low) / 4))
    step = next(unit * n for n in (1, 2, 5, 10) if (high - low) / (unit * n) <= 5)
    return low, high, [round(step * n, 6) for n in range(ceil(low / step), floor(high / step) + 1)]


def _place_labels(bubbles, box):
    """每顆泡泡旁邊放得下名字才放，不蓋到別顆，也不互相疊；回傳 {第幾顆: (字, x, y, 對齊)}。"""
    left, top, right, bottom = box
    taken = [(x - r, y - r, x + r, y + r) for _, x, y, r in bubbles]
    placed = {}
    for i in sorted(range(len(bubbles)), key=lambda i: -bubbles[i][3]):
        name, x, y, r = bubbles[i]
        name = name if len(name) <= 7 else name[:6] + "…"
        wide = sum(10.5 if ord(c) > 255 else 6.3 for c in name)
        for tx, ty, anchor in ((x + r + 4, y + 4, "start"), (x - r - 4, y + 4, "end"),
                               (x, y - r - 5, "middle"), (x, y + r + 13, "middle")):
            start = tx - {"start": 0, "end": wide, "middle": wide / 2}[anchor]
            spot = (start, ty - 10, start + wide, ty + 3)
            if (spot[0] >= left and spot[2] <= right and spot[1] >= top and spot[3] <= bottom and not any(
                    spot[0] < o[2] and o[0] < spot[2] and spot[1] < o[3] and o[1] < spot[3]
                    for k, o in enumerate(taken) if k != i)):
                placed[i] = (name, tx, ty, anchor)
                taken.append(spot)
                break
    return placed


def rotation_chart(series, sizes=None):
    """sizes 是每個族群的成交金額，泡泡面積照它；沒給就一樣大。"""
    sizes = sizes or [None] * len(series)
    ready = [(name, link, trail, size or 0) for (name, link, trail), size in zip(series, sizes)
             if trail and trail[-1]["momentum"] is not None]
    if not ready:
        return '<div class="im-empty">相同期間至少需要多一個完整交易日，才能判斷動能變化。</div>'
    marks, chips, summaries = [], [], []
    available = [p for _, _, trail, _ in ready for p in trail[-4:] if p["momentum"] is not None]
    x_low, x_high, x_ticks = _axis([p["relative"] for p in available])
    y_low, y_high, y_ticks = _axis([p["momentum"] for p in available])
    regions = dict(zip(QUADRANTS, ("leading", "improving", "weakening", "lagging")))
    left, top, right, bottom = 34, 24, 350, 270
    at_x = lambda value: left + (value - x_low) / (x_high - x_low) * (right - left)
    at_y = lambda value: bottom - (value - y_low) / (y_high - y_low) * (bottom - top)
    point = lambda p: (at_x(p["relative"]), at_y(p["momentum"]))
    largest = max(size for *_, size in ready)
    radii = [6 + 10 * (size / largest) ** .5 if largest else 8 for *_, size in ready]
    labels = _place_labels([(name, *point(trail[-1]), radius) for (name, _, trail, _), radius in zip(ready, radii)],
                           (left, top, right, bottom))

    # 大的先畫，小的疊在上面才點得到
    for i in sorted(range(len(ready)), key=lambda i: -radii[i]):
        name, link, trail, _ = ready[i]
        trail = trail[-4:]
        current = trail[-1]
        region = regions[current["quadrant"]]
        paths = "".join(_polyline(line, "im-trail-line") for line in _chart_runs(
            point(p) if p["momentum"] is not None else None for p in trail))
        waypoints = [p for p in trail if p["momentum"] is not None]
        history_dots = []
        date_steps = []
        for index, day_point in enumerate(waypoints, 1):
            px, py = point(day_point)
            latest = day_point is current
            history_dots.append(
                f'<circle class="im-trail-dot" cx="{px:.2f}" cy="{py:.2f}" r="7"/>'
                f'<text class="im-step-number" x="{px:.2f}" y="{py + 3:.2f}" text-anchor="middle">{index}</text>')
            date_steps.append(
                f'<li><b>{index}</b><span>{escape(day_point["day"][5:])} · {day_point["quadrant"]}'
                f'{"（最新）" if latest else ""}</span></li>')
        history = ""
        if len(waypoints) > 1:
            history = (
                '<button class="im-trail-toggle" type="button" data-im-trail-toggle aria-expanded="false">顯示近期變化</button>'
                '<div class="im-trail-reading" data-im-trail-reading hidden>'
                '<small>圖上編號依日期排列，最大編號是最新位置。缺資料時斷線。</small>'
                '<ol>' + "".join(date_steps) + '</ol></div>')
        x, y = point(current)
        previous = trail[-2] if len(trail) > 1 else None
        has_previous = bool(previous and previous["momentum"] is not None)
        # 尾巴只畫前一天到今天，八個族群一起看才不亂；更早的按「顯示近期變化」
        way = [point(p) for p in ([previous] if has_previous else []) + [current]]
        tail = _polyline(way, "im-tail") if len(way) > 1 else ""
        text = ""
        if i in labels:
            word, tx, ty, anchor = labels[i]
            text = f'<text class="im-bubble-name" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{escape(word)}</text>'
        marks.append(f'<g class="im-rotation-group {region}" data-im-series="{i}" '
                     f'data-im-way="{" ".join(f"{px:.1f},{py:.1f}" for px, py in way)}">'
                     f'{tail}<g class="im-trail">{paths}</g>'
                     f'<circle class="im-rotation-hit" data-im-pick="{i}" cx="{x:.2f}" cy="{y:.2f}" r="{max(13, radii[i]):.1f}">'
                     f'<title>{escape(name)} · {current["quadrant"]}</title></circle>'
                     f'<circle class="im-current-dot" cx="{x:.2f}" cy="{y:.2f}" r="{radii[i]:.1f}"/>'
                     f'{text}<g class="im-trail">{"".join(history_dots)}</g></g>')
        chips.append((i, f'<button type="button" class="im-chart-chip {region}" data-im-pick="{i}" '
                      f'aria-pressed="false"><i></i><span>{escape(name)}</span>'
                      f'<b>{pct(current["relative"], "")}</b></button>'))
        summaries.append(f'<div class="im-rotation-read" data-im-reading="{i}" hidden><div class="im-rotation-title">'
                         f'<small>{escape(current["day"])} · {current["quadrant"]}</small>'
                         f'<strong>{escape(name)}</strong></div><div><small>相對大盤</small>'
                         f'<b>{pct(current["relative"], "")}<span> 百分點</span></b></div><div><small>較前一交易日</small>'
                         f'<b>{pct(current["momentum"], "")}<span> 百分點</span></b></div>'
                         f'<a href="{escape(link)}" data-app-nav="1">看族群 ›</a>'
                         + (f'<small class="im-day-move">{escape(previous["day"][5:])} {previous["quadrant"]} → '
                            f'{escape(current["day"][5:])} {current["quadrant"]}</small>' if has_previous else "")
                         + f'{history}</div>')

    zero_x, zero_y = at_x(0), at_y(0)
    zones = zone_names = ""
    for region, word, x1, y1, x2, y2 in (("improving", "改善", left, top, zero_x, zero_y),
                                         ("leading", "領先", zero_x, top, right, zero_y),
                                         ("lagging", "落後", left, zero_y, zero_x, bottom),
                                         ("weakening", "轉弱", zero_x, zero_y, right, bottom)):
        zones += (f'<rect class="im-zone {region}" x="{x1:.1f}" y="{y1:.1f}" '
                  f'width="{x2 - x1:.1f}" height="{y2 - y1:.1f}"/>')
        if x2 - x1 > 34 and y2 - y1 > 18:
            tx, anchor = (x1 + 6, "start") if x1 == left else (x2 - 6, "end")
            zone_names += (f'<text class="im-zone-label {region}" x="{tx:.1f}" y="{y1 + 14 if y1 == top else y2 - 7:.1f}" '
                           f'text-anchor="{anchor}">{word}</text>')
    grid = "".join(f'<path class="{"im-zero" if v == 0 else "im-gridline"}" d="M{at_x(v):.1f} {top}V{bottom}"/>'
                   f'<text x="{at_x(v):.1f}" y="{bottom + 13}" text-anchor="middle">{v:g}</text>' for v in x_ticks)
    grid += "".join(f'<path class="{"im-zero" if v == 0 else "im-gridline"}" d="M{left} {at_y(v):.1f}H{right}"/>'
                    f'<text x="{left - 5}" y="{at_y(v) + 3:.1f}" text-anchor="end">{v:g}</text>' for v in y_ticks)
    return (
        '<div class="im-interactive im-rotation" data-im-rotation>'
        '<p class="im-rotation-guide">越右邊越贏大盤，越上面越比前一天好。'
        + ('泡泡越大，成交越多；' if largest else '') + '尾巴是前一天的位置。</p>'
        '<svg viewBox="0 0 360 304" class="im-chart im-rotation-plot" role="img" '
        'aria-label="四象限產業輪動及歷史軌跡">'
        + zones + grid + zone_names +
        f'<text class="im-axis-label" x="{left}" y="15">比前一天（百分點）</text>'
        + "".join(marks) +
        f'<text class="im-axis-label" x="{right}" y="298" text-anchor="end">相對大盤（百分點）</text></svg>'
        '<div class="im-chart-chips" aria-label="選擇要查看的族群">'
        + "".join(chip for _, chip in sorted(chips)) +
        '</div><div class="im-rotation-summary" aria-live="polite"><small data-im-hint>點泡泡或名字看數值</small>'
        + "".join(summaries) + '</div></div>'
    )


def line_chart(points, *, volume=False, samples=()):
    if len(points) < 2 or not any(a is not None or b is not None for _, a, b in points):
        message = "可比較的歷史成交量不足。" if volume else "可比較的歷史報酬不足。"
        return f'<div class="im-empty">{message}</div>'
    reference = 1 if volume else 0
    values = [v for _, a, b in points for v in (a, b) if v is not None] + [reference]
    low, high = min(values), max(values)
    pad = max(.08, (high - low) * .10)
    low, high = max(0, low - pad) if volume else low - pad, high + pad
    y = lambda v: 164 - 136 * (v - low) / (high - low)
    x = lambda day: 49 + 288 * day / (len(points) - 1)
    series = []
    for column, kind in ((1, "returns"), (2, "relative")):
        positions = [(x(i), y(row[column])) if row[column] is not None else None
                     for i, row in enumerate(points)]
        series.extend(_polyline(run, f"im-history-line {kind}") for run in _chart_runs(positions) if len(run) > 1)
        series.extend(f'<circle class="im-history-mark {kind}" cx="{px:.2f}" cy="{py:.2f}" r="3"/>'
                      for pos in positions if pos is not None for px, py in [pos])
    grid = []
    for i in range(5):
        value = low + (high - low) * i / 4
        yy = y(value)
        axis_value = f"{value:.1f}×" if volume else f"{value:.1f}"
        grid.append(f'<path class="im-gridline" d="M49 {yy:.2f}H337"/>'
                    f'<text x="42" y="{yy+3:.2f}" text-anchor="end">{axis_value}</text>')
    grid.append(f'<path class="im-zero" d="M49 {y(reference):.2f}H337"/>')
    if volume:
        grid.append(f'<text class="im-volume-reference" x="335" y="{y(reference)-4:.2f}" '
                    'text-anchor="end">1 倍均量</text>')
    for i in sorted({0, (len(points)-1)//2, len(points)-1}):
        grid.append(f'<text x="{x(i):.2f}" y="183" text-anchor="middle">{escape(points[i][0][5:])}</text>')
    readouts = []
    for index, (day, a, b) in enumerate(points):
        if volume:
            readout = (f'<span>相對成交量 <b>{f"{a:.2f} 倍" if a is not None else "資料不足"}</b></span>'
                       f'<span>有效 {samples[index]} 檔</span>')
        else:
            readout = (f'<span><i class="im-series-key returns"></i> 族群報酬 <b>{pct(a)}</b></span>'
                       f'<span><i class="im-series-key relative"></i> 相對大盤 <b>{pct(b, " pp")}</b></span>')
        readouts.append(
            f'<div class="im-history-read" data-im-history-value="{index}" data-x="{x(index):.2f}" '
            f'data-y-a="{y(a) if a is not None else ""}" data-y-b="{y(b) if b is not None else ""}"'
            f'{" hidden" if index != len(points)-1 else ""}><small>{escape(day)}</small>'
            f'{readout}</div>'
        )
    label = "相對成交量歷史走勢" if volume else "族群績效與相對大盤歷史走勢"
    return (
        '<div class="im-interactive" data-im-history><div class="im-history-readings" aria-live="polite">'
        + "".join(readouts) + '</div>'
        '<svg class="im-chart im-history-plot" viewBox="0 0 360 196" role="img" '
        f'aria-label="{label}">'
        + "".join(grid) + "".join(series) +
        '<path class="im-history-cursor" data-im-history-guide d="M337 24V164"/>'
        '<circle class="im-history-focus returns" data-im-history-a r="4" hidden/>'
        '<circle class="im-history-focus relative" data-im-history-b r="4" hidden/>'
        '</svg>'
        f'<label class="im-history-slider">選擇交易日<input type="range" min="0" max="{len(points)-1}" '
        f'value="{len(points)-1}" step="1" aria-label="選擇交易日"></label></div>'
    )


def comparable(days, window, weight, codes):
    metrics = period_metrics(days, codes, window, weight)
    return metrics, benchmark_return(days, window)


def board(catalogue, days, *, mode, kind, window, weight, sort, query, v3_only=False):
    metrics, reference = comparable(days, window, weight, catalogue.stocks)
    found = {code for code, record in catalogue.stocks.items()
             if query and any(query in part.casefold() for part in (code, record[0]))}
    groups = []
    for key, group in catalogue.groups.items():
        if v3_only and catalogue.v3_groups and key not in catalogue.v3_groups:
            continue
        if group.kind != kind or (query and query not in group.name.casefold()
                                  and query not in group.category.casefold()
                                  and not any(query in name for name in catalogue.group_alias_names.get(key, ()))
                                  and not found.intersection(group.members)):
            continue
        eligible = catalogue.codes([key], mode)
        summary = summarize(eligible, metrics, reference)
        groups.append((key, group, summary))
    groups.sort(key=lambda item: (item[2][sort] is None, -(item[2][sort] or 0), item[1].name))
    return groups


def board_query(options):
    return dict(days=options["window"], weight=options["weight"], mode=options["mode"],
                kind=options["kind"], sort=options["sort"], q=options["query"])


def rotation_callouts(rotation, *, show_comparison=False):
    rows = []
    reach = max((abs(value) for key in ("improving", "weakening") for row in rotation[key]
                 for value in (row["before"], row["current"])), default=0) or 1
    for key, label, color in (("improving", "改善最快", "up"), ("weakening", "轉弱", "down")):
        for row in rotation[key]:
            name, delta = row["name"], row["delta"]
            href = escape(url(group=industry_id(name), view="rotation"))
            comparison = track = ""
            if show_comparison:
                start, end = (50 + 46 * row[when] / reach for when in ("before", "current"))
                track = (f'<i class="im-shift {color}" aria-hidden="true"><s style="left:{min(start, end):.1f}%;'
                         f'width:{abs(end - start):.1f}%"></s><u style="left:{start:.1f}%"></u><em style="left:{end:.1f}%"></em></i>')
                before, current = pct(row["before"], ""), pct(row["current"], "")
                comparison = f'<span class="im-rotation-comparison">前一日 {before} → 本日 {current}</span>'
            rows.append(
                f'<li><small>{label}</small><a data-app-nav="1" href="{href}">{escape(name)} ›</a>'
                f'<b class="{color}">{pct(delta, " 百分點")}</b>{track}{comparison}</li>'
            )
    return f'<ul class="im-rotation-callouts">{"".join(rows)}</ul>' if rows else '<p>相對強度與前一交易日持平。</p>'


def daily_rotation_section(catalogue, days):
    stocks = {code: catalogue.stocks[code] for code in catalogue.official_codes}
    rotation = daily_industry_rotation(stocks, days)
    if not rotation:
        return ('<section class="im-section im-daily-rotation"><h2>收盤輪動摘要</h2>'
                '<p class="im-empty">需要連續兩個交易日的產業收盤與大盤資料。</p></section>')
    better, worse = rotation["improving_count"], rotation["weakening_count"]
    share = 100 * better / ((better + worse) or 1)
    return (
        '<section class="im-section im-daily-rotation"><header><div><h2>收盤輪動摘要</h2>'
        f'<small>{escape(rotation["day"])} · 相對大盤較前一交易日的變化</small></div></header>'
        f'<div class="im-breadth" role="img" aria-label="{better} 個產業變強，{worse} 個變弱">'
        f'<b class="up">{better}<small> 個變強</small></b><b class="down">{worse}<small> 個變弱</small></b>'
        f'<i><s class="up" style="width:{share:.1f}%"></s><s class="down" style="width:{100 - share:.1f}%"></s></i></div>'
        f'{rotation_callouts(rotation, show_comparison=True)}</section>'
    )


BOARD_VIEWS = {"heat": "熱力圖", "rotation": "輪動圖", "ranking": "排行"}
VIEWS = {"overview": "總覽", **BOARD_VIEWS}


def leaders(catalogue, days, kind, title):
    """總覽用：一種分類裡今天漲最多、跌最多的幾個族群；少於 3 檔的族群不列，免得一檔就上榜。"""
    groups = board(catalogue, days, mode="candidate", kind=kind, window=1, weight="equal",
                   sort="return", query="", v3_only=kind == "concept")
    ready = [(key, group, row) for key, group, row in groups if row["return"] is not None and row["valid"] >= 3]
    more = (f'<a class="im-more" data-app-nav="1" href="{escape(url(view="ranking", kind=kind))}">完整排行 ›</a>')
    head = f'<header><div><h2>{title}</h2><small>{len(ready)} 個族群 · 今日漲跌</small></div>{more}</header>'
    if not ready:
        return f'<section class="im-section im-leaders">{head}<p class="im-empty">沒有可用的族群行情。</p></section>'
    best = [item for item in ready if item[2]["return"] > 0][:3]
    worst = [item for item in reversed(ready) if item[2]["return"] < 0][:3]
    top = max(abs(item[2]["return"]) for item in best + worst) if best or worst else 1
    columns = ""
    for label, rows, empty in (("漲最多", best, "今天沒有上漲的族群"), ("跌最多", worst, "今天沒有下跌的族群")):
        items = "".join(
            f'<li><a data-app-nav="1" href="{escape(url(group=key, view="overview", kind=kind))}">'
            f'<span>{escape(group.name)}</span><b class="{tone(row["return"])}">{pct(row["return"])}</b>'
            f'<i class="{tone(row["return"])}" aria-hidden="true"><s style="width:{max(4, abs(row["return"]) / top * 100):.0f}%"></s></i></a></li>'
            for key, group, row in rows)
        columns += f'<div><h3>{label}</h3>{f"<ul>{items}</ul>" if items else f"<p>{empty}</p>"}</div>'
    return f'<section class="im-section im-leaders">{head}<div class="im-leader-columns">{columns}</div></section>'


def overview(catalogue, days):
    return (f'<div data-im-board="{escape(url())}" data-im-window="1">{daily_rotation_section(catalogue, days)}'
            f'{leaders(catalogue, days, "industry", "大類產業")}{leaders(catalogue, days, "concept", "細分概念")}</div>')


def treemap(weights, width, height):
    """把一塊長方形切給每個權重，盡量切得接近正方形。回傳跟 weights 同順序的 (左, 上, 寬, 高) 百分比。"""
    order = sorted(range(len(weights)), key=lambda i: -weights[i])
    scale = width * height / (sum(weights) or 1)
    areas, boxes = [(i, weights[i] * scale) for i in order], [None] * len(weights)
    x, y, w, h = 0.0, 0.0, float(width), float(height)

    def worst(row, side):
        total = sum(area for _, area in row)
        return max(max(side * side * area / total ** 2, total ** 2 / (side * side * area)) for _, area in row)

    while areas:
        side, row = min(w, h), [areas.pop(0)]
        while areas and worst(row + areas[:1], side) <= worst(row, side):
            row.append(areas.pop(0))
        thick, at = sum(area for _, area in row) / side, 0.0
        for i, area in row:
            length = area / thick
            left, top, wide, high = (x, y + at, thick, length) if w >= h else (x + at, y, length, thick)
            boxes[i] = tuple(round(100 * value, 3) for value in (left / width, top / height, wide / width, high / height))
            at += length
        if w >= h:
            x, w = x + thick, w - thick
        else:
            y, h = y + thick, h - thick
    return boxes


HEAT_STEPS = (.35, 1.1, 2.2, 3.6, 6)


def heat_level(value, window):
    """0 到 5，數字越大顏色越深；看的期間越長，同樣的顏色代表越大的漲跌。"""
    return 0 if value is None else sum(abs(value) / window ** .5 >= step for step in HEAT_STEPS)


def home(catalogue, days, options, page, rank_page=1):
    """熱力圖、輪動圖、排行三個分頁的內容 {view: html}，共用同一次族群計算。"""
    groups = board(catalogue, days, **options)
    args = board_query(options)
    page_size = 12
    heat_size = 36 if options["kind"] == "industry" else 24
    page_count = max(1, ceil(len(groups) / heat_size))
    page = min(page, page_count)
    metric = options["sort"]
    ranked = [item for item in groups if item[2][metric] is not None]
    rank_count = max(1, ceil(len(ranked) / page_size))
    rank_page = min(rank_page, rank_count)
    current = dict(args, page=page, rank_page=rank_page)
    empty = '<p class="im-empty">沒有符合條件的族群行情。</p>'

    def pager(number, count, param, view):
        if count <= 1:
            return ""
        links = " ".join(
            f'<a data-app-nav="1" href="{escape(url(**dict(current, view=view, **{param: target})))}">{label}</a>'
            for label, target in (("‹ 上一頁", number - 1), ("下一頁 ›", number + 1))
            if 1 <= target <= count
        )
        return f'<div class="im-pager"><span>第 {number} / {count} 頁</span>{links}</div>'

    def samples(row):
        breadth = f'上漲 {row["up"]}/{row["valid"]} 檔' if row["valid"] else "行情不足"
        return f'{breadth} · 有效 {row["valid"]}/{row["count"]}'

    def rank_arrow(previous, current):
        if previous is None or previous == current:
            return ""
        up = previous > current
        direction = "名次上升" if up else "名次下降"
        return (f'<span class="im-rank-move {"up" if up else "down"}" role="img" '
                f'aria-label="{direction} {previous} → {current}" title="{previous} → {current}">'
                f'{"↑" if up else "↓"}</span>')

    def tile(key, group, row, box, historical=False):
        prior = previous_ranks.get(key)
        rank = heat_ranks.get(key)
        change = prior - rank if prior is not None and not historical and row[metric] is not None else 0
        ranks = f' data-im-before="{prior}" data-im-place="{rank}"' if change else ""
        value = row["return"]
        name = escape(group.name)
        breadth = f'上漲 {row["up"]}/{row["valid"]} 檔' if row["valid"] else "行情不足"
        look = (f'class="im-tile {tone(value)}" data-heat="{heat_level(value, options["window"])}" '
                f'style="--x:{box[0]}%;--y:{box[1]}%;--w:{box[2]}%;--h:{box[3]}%" data-im-key="{key}"')
        content = (f'<span class="im-tile-name"><span>{name}</span></span>'
                   f'<strong>{pct(value)}</strong><small>{breadth}</small>')
        if historical:
            return f'<div {look}>{content}</div>'
        target = escape(url(group=key, view="heat", **current))
        return f'<a {look} data-app-nav="1" href="{target}" title="{name} · {samples(row)}"{ranks}>{content}</a>'

    start = (page - 1) * heat_size
    comparison = ""
    previous_groups = board(catalogue, days[:-1], **options) if len(days) > options["window"] else []
    heat_ranks = {key: rank for rank, (key, _, _) in enumerate(groups, 1)}
    previous_ranks = {key: rank for rank, (key, _, row) in enumerate(previous_groups, 1)
                      if row[metric] is not None}
    shown = groups[start:start + heat_size]
    # 格子大小看成交金額。開根號讓半導體不會吃掉整張圖，再留底限讓最小的格子也放得下名字。
    sizes = [(row["turnover"] or row["valid"] or 0) ** .5 for _, _, row in shown]
    floor_size = max(sizes, default=1) * .3 or 1
    map_height = 420 if len(shown) <= 12 else 560 if len(shown) <= 24 else 660
    boxes = treemap([max(size, floor_size) for size in sizes], 366, map_height)
    tiles = [tile(*item, box) for item, box in zip(shown, boxes)]
    if tiles:
        earlier = {key: row for key, _, row in previous_groups}
        previous = [(key, group, earlier[key], box) for (key, group, _), box in zip(shown, boxes) if key in earlier]
        if any(row["return"] is not None for _, _, row, _ in previous):
            old_day, new_day = escape(days[-2]["day"]), escape(days[-1]["day"])
            comparison = (
                f'<div class="im-deck-controls" data-im-deck-controls>'
                f'<span class="im-deck-label" data-im-deck-label>最新交易日 · {new_day}</span>'
                '<div><button type="button" data-im-deck-previous hidden>看前日</button></div></div>'
                f'<template data-im-deck="{old_day}" data-im-deck-latest="{new_day}">'
                f'<div class="im-grid im-map im-deck-previous">{"".join(tile(*item, historical=True) for item in previous)}</div></template>'
            )

    strongest = sorted((item for item in groups if item[2]["relative"] is not None),
                       key=lambda item: item[2]["relative"], reverse=True)
    picked = strongest[:4] + strongest[max(4, len(strongest)-4):]
    trails = [
        (group.name, url(group=key, view="rotation", **current), history(
            days, catalogue.codes([key], options["mode"]), options["window"], options["weight"]))
        for key, group, _ in picked
    ]

    rows = []
    offset = (rank_page - 1) * page_size
    longest = max((abs(row[metric]) for _, _, row in ranked), default=0) or 1
    for rank, (key, group, row) in enumerate(ranked[offset:offset + page_size], offset + 1):
        value = row[metric]
        label = money(value) if metric == "turnover" else pct(value, " pp" if metric == "relative" else "%")
        color = tone(value) if metric in ("return", "relative") else "flat"
        target = escape(url(group=key, view="ranking", **current))
        previous_rank = previous_ranks.get(key)
        delta = previous_rank - rank if previous_rank is not None else 0
        movement = rank_arrow(previous_rank, rank)
        previous_attr = (f' data-im-before="{previous_rank}" data-im-place="{rank}"'
                         if delta else "")
        rows.append(f'<li{previous_attr}><a href="{target}" data-app-nav="1" data-im-key="{key}">'
                    f'<span class="im-rank-ladder"><span class="im-concept-rank">{rank}</span>{movement}</span><span class="im-concept-name">'
                    f'<strong>{escape(group.name)}</strong>'
                    f'<i class="im-rank-bar {color}" aria-hidden="true"><s style="width:{max(1.5, 100 * abs(value) / longest):.1f}%"></s></i>'
                    f'<small>{samples(row)}</small></span>'
                    f'<b class="{color}">{label}</b><span aria-hidden="true">›</span></a></li>')
    # Compare the full standings before slicing the visible page.
    current_ranks = {key: rank for rank, (key, _, _) in enumerate(ranked, 1)}
    falling_out = next(
        ((group.name, previous_ranks[key], current_ranks[key]) for key, group, _ in previous_groups
         if key in previous_ranks and key in current_ranks
         and offset < previous_ranks[key] <= offset + page_size < current_ranks[key]),
        None,
    )
    prior_note = ""
    if falling_out:
        name, before, after = falling_out
        prior_note = (f'<p class="im-rank-outside"><strong>{escape(name)}</strong>'
                      f'<span aria-label="名次 {before} 變為 {after}">{before} → {after}</span></p>')
    rank_list = f'<ol class="im-concept-list" data-im-rank-animation="market" start="{offset + 1}">{"".join(rows)}</ol>' if rows else empty
    sections = {
        "heat": (
            '<section id="im-heat" class="im-section"><header><div>'
            f'<h2 tabindex="-1">市場熱力圖</h2><small>{len(groups)} 個族群 · 格子越大，成交越多</small></div>'
            '<div class="im-legend" aria-label="綠色表示下跌，紅色表示上漲，越深幅度越大"><span>跌</span><i></i><span>漲</span></div></header>'
            f'{comparison}<div class="im-deck-stage" style="--map:{map_height}px"><div class="im-grid im-map im-deck-latest">{"".join(tiles) or empty}</div></div>'
            f'{pager(page, page_count, "page", "heat")}</section>'),
        "rotation": (
            '<section id="im-rotation" class="im-section"><header><div>'
            '<h2 tabindex="-1">輪動四象限</h2><small>相對大盤最強與最弱的代表族群</small></div></header>'
            f'{rotation_chart(trails, [row["turnover"] for _, _, row in picked])}</section>'),
        "ranking": (
            '<section id="im-ranking" class="im-section"><header><div>'
            f'<h2 tabindex="-1">族群排行</h2><small>{len(ranked)} 個族群 · 依{LABELS[metric]}排序</small></div>'
            '</header>'
            f'{rank_list}{prior_note}{pager(rank_page, rank_count, "rank_page", "ranking")}</section>'),
    }
    return {view: (f'<div class="im-market-board" data-im-board="{escape(url(view=view, **current))}" '
                   f'data-im-window="{options["window"]}">{section}</div>') for view, section in sections.items()}


CONCEPT_BATCH = 20
CONCEPT_PERIODS = {
    1: ("今日漲跌", "族群等權漲跌幅", "每日漲跌走勢", "當日漲跌"),
    5: ("5 日相對大盤", "近 5 個交易日報酬減同期大盤報酬", "5 日相對強弱走勢", "近 5 日漲跌"),
    20: ("近一月", "近 20 個交易日報酬減同期大盤報酬", "近一月相對強弱走勢", "近一月漲跌"),
}


def concept_rankings(catalogue, days):
    rankings = {}
    for index, (window, (_, note, trend_label, stock_label)) in enumerate(CONCEPT_PERIODS.items(), start=2):
        sort = "return" if window == 1 else "relative"
        suffix = "%" if window == 1 else " 百分點"
        options = dict(mode="candidate", kind="concept", window=window, weight="equal",
                       sort=sort, query="", v3_only=True)
        groups = board(catalogue, days, **options)
        previous_ranks = {"main": {}, "small": {}}
        if len(days) > window:
            for key, _, values in board(catalogue, days[:-1], **options):
                if values[sort] is not None:
                    ranks = previous_ranks["small" if values["valid"] < 3 else "main"]
                    ranks[key] = len(ranks) + 1
        scopes = {"main": [], "small": []}
        for key, group, values in groups:
            value = values[sort]
            if value is None:
                continue
            eligible = catalogue.codes([key], "candidate")
            trail = history(days, eligible, window, "equal", points=20)
            scope = "small" if values["valid"] < 3 else "main"
            rows = scopes[scope]
            rows.append({
                "key": key, "name": group.name, "category": group.category,
                "rank": len(rows) + 1,
                "previous_rank": previous_ranks[scope].get(key),
                "measure": pct(value, suffix),
                "tone": tone(value),
                "trend": [[p["day"], round(p[sort], 2) if p[sort] is not None else None] for p in trail],
                "samples": (f'上漲 {values["up"]}/{values["valid"]} 檔 · '
                            f'有效 {values["valid"]}/{values["count"]} 檔'),
            })
        rankings[window] = dict(note=note, scopes=scopes, suffix=suffix, stock_index=index,
                                stock_label=stock_label, trend_label=f"近 20 個交易日 · {trend_label}")
    return rankings


def concept_stock_quotes(catalogue, days, rankings):
    latest = days[-1]["quotes"] if days else {}
    keys = {row["key"] for entry in rankings.values()
            for rows in entry["scopes"].values() for row in rows}
    groups, quotes = {}, {}
    for key in sorted(keys):
        groups[key] = sorted(catalogue.codes([key], "candidate"))
    codes = {code for members in groups.values() for code in members}
    intervals = [period_metrics(days, codes, n) for n in CONCEPT_PERIODS if n != 1]
    for code in sorted(codes):
        quote = latest.get(code)
        quotes[code] = [catalogue.stocks[code][0], quote[1] if quote else None,
                        quote[0] if quote else None,
                        *(round(interval[code]["return"], 7) if code in interval else None
                          for interval in intervals)]
    return {"groups": groups, "stocks": quotes}


_CONCEPT_LOCK = Lock()
_CONCEPT_CACHE = {"source": None, "value": None}


def _concept_payload(catalogue, days):
    """Rankings for every period plus their JSON; the same for all views and pages.

    Tied to these exact catalogue and days objects (both held), so a new
    snapshot or catalogue always recomputes.
    """
    with _CONCEPT_LOCK:
        source = _CONCEPT_CACHE["source"]
        if source is not None and source[0] is catalogue and source[1] is days:
            return _CONCEPT_CACHE["value"]
    rankings = concept_rankings(catalogue, days)
    payload = escape(json.dumps(rankings, ensure_ascii=False, separators=(",", ":")))
    quotes = escape(json.dumps(concept_stock_quotes(catalogue, days, rankings),
                               ensure_ascii=False, separators=(",", ":")))
    value = (rankings, payload, quotes)
    with _CONCEPT_LOCK:
        _CONCEPT_CACHE["source"], _CONCEPT_CACHE["value"] = (catalogue, days), value
    return value


def concept_strength(catalogue, days, window, page, small_sample=False, explicit_period=False):
    rankings, payload, quotes = _concept_payload(catalogue, days)
    current = rankings[window]
    scope = "small" if small_sample else "main"
    rows = current["scopes"][scope]
    limit = max(CONCEPT_BATCH, min(len(rows), page * CONCEPT_BATCH))
    query = dict(view="concept-strength", days=window)
    if small_sample:
        query["sample"] = "small"
    period_buttons = "".join(
        f'<button type="button" data-im-rank-period="{n}" aria-pressed="{str(window == n).lower()}">{tab}</button>'
        for n, (tab, _, _, _) in CONCEPT_PERIODS.items())
    fallback = "".join(
        f'<li><a href="{escape(url(group=row["key"], **query))}">'
        f'<span class="im-concept-rank">{row["rank"]}</span><span class="im-concept-name">'
        f'<strong>{escape(row["name"])}</strong><small>{row["samples"]}</small></span>'
        f'<b class="{row["tone"]}">{row["measure"]}</b></a></li>' for row in rows[:CONCEPT_BATCH]
    )
    return (
        f'<section class="im-section im-concept" data-im-board="{url(view="concept-strength")}" '
        f'data-im-concept-periods="{payload}" data-im-period="{window}" data-im-scope="{scope}" '
        f'data-im-explicit-period="{str(explicit_period).lower()}" '
        f'data-im-concept-quotes="{quotes}" '
        f'data-im-limit="{limit}" data-im-batch="{CONCEPT_BATCH}">'
        f'<header><div><h2>概念股強弱</h2>'
        f'<small data-im-rank-note>{current["note"]}</small></div>'
        '</header>'
        '<div class="im-view-tabs im-rank-periods" role="group" aria-label="概念排行期間" data-im-rank-controls hidden>'
        f'{period_buttons}</div>'
        '<div class="im-rank-filters" data-im-rank-controls hidden>'
        '<input type="search" placeholder="搜尋題材或分類" aria-label="搜尋題材或分類" data-im-rank-search>'
        '<details class="im-rank-refine"><summary>篩選範圍</summary><div>'
        '<label>題材分類<select data-im-rank-category><option value="">全部分類</option></select></label>'
        '<label>有效成分<select data-im-rank-scope><option value="main">至少 3 檔</option>'
        '<option value="small">1–2 檔</option></select></label></div></details></div>'
        '<div class="im-ranking-toolbar" data-im-rank-controls hidden>'
        '<p class="im-concept-scope" role="status" data-im-rank-count></p>'
        '<select aria-label="強弱排序" data-im-rank-order><option value="strong">最強優先</option>'
        '<option value="weak">最弱優先</option></select></div>'
        '<p class="im-trend-guide" data-im-rank-controls hidden data-im-rank-unit>'
        '近 20 個交易日走勢 · 點族群看成分股</p>'
        f'<ol class="im-concept-list" data-im-rank-list data-im-rank-animation="concept">{fallback}</ol>'
        '<div class="im-rank-actions" data-im-rank-controls hidden>'
        '<button type="button" data-im-rank-more>顯示更多</button>'
        '<button type="button" data-im-rank-all>展開全部</button></div>'
        '<noscript><p>啟用 JavaScript 可搜尋及展開完整排行。</p></noscript></section>'
    )


def indicator_charts(days, eligible, inst, turnover, period):
    readings = [stock_indicators(days, code) for code in eligible]
    latest = days[-1]["quotes"] if days else {}

    def unavailable(required, reason):
        message = f"已有 {len(days)}／{required} 個交易日" if len(days) < required else reason
        return f'<small class="im-indicator-empty">{message}</small>'

    def bar(width, color="", extra=""):
        return (f'<div class="im-indicator-track {extra}" aria-hidden="true">'
                f'<i class="{color}" style="--im-bar:{width:.3f}%"></i></div>')

    averages = []
    for n in (5, 20, 60):
        values = [row[n] for row in readings if n in row]
        if values:
            above = sum(values)
            share = 100 * above / len(values)
            body = (f'<b>{share:.0f}% <small>{above}／{len(values)} 檔</small></b>'
                    f'{bar(share)}')
        else:
            body = unavailable(n, "缺少連續收盤價")
        averages.append(f'<div class="im-indicator-row"><span>{n} 日線</span>{body}</div>')

    ratios = [row["volume_ratio"] for row in readings if "volume_ratio" in row]
    if ratios:
        ratio = sum(ratios) / len(ratios)
        ceiling = max(2, ceil(ratio))
        label = "低於均量" if round(ratio, 2) < 1 else "高於均量" if round(ratio, 2) > 1 else "接近均量"
        volume = (
            f'<div class="im-indicator-heading"><span>相對成交量</span><b>{ratio:.2f} 倍'
            f' <small>{label} · {len(ratios)} 檔</small></b></div>'
            f'<div class="im-volume-scale" style="--im-reference:{100 / ceiling:.3f}%">'
            f'{bar(ratio / ceiling * 100)}'
            f'<div class="im-volume-labels" aria-hidden="true"><span>0</span>'
            f'<span>1 倍</span><span>{ceiling} 倍</span></div></div>'
        )
    else:
        volume = '<div class="im-indicator-heading"><span>相對成交量</span>' + unavailable(
            21, "缺少可比較的成交量") + '</div>'

    lots = [inst.get(code, {}) for code in eligible if code in latest]
    flows = []
    for column, name in (("foreign", "外資"), ("trust", "投信"), ("dealer", "自營商")):
        values = [row[column] for row in lots if row.get(column) is not None]
        flows.append((name, sum(values) if values else None))
    maximum = max(1, max((abs(value) for _, value in flows if value is not None), default=0))
    institutions = []
    for name, value in flows:
        if value is None:
            body = '<small class="im-indicator-empty">尚無同日資料</small>'
        else:
            color = tone(value)
            body = f'<b class="{color}">{value:+,.0f} 張</b>{bar(abs(value) / maximum * 50, color, "im-zero-track")}'
        institutions.append(f'<div class="im-indicator-row"><span>{name}</span>{body}</div>')
    volume_points, volume_samples = [], []
    for end in range(max(21, len(days) - 9), len(days) + 1):
        history = days[end-21:end]
        values = [ratio for code in eligible if (ratio := stock_volume_ratio(history, code)) is not None]
        volume_points.append((history[-1]["day"], sum(values) / len(values) if values else None, None))
        volume_samples.append(len(values))
    volume_trend = ""
    if sum(value is not None for _, value, _ in volume_points) >= 2:
        volume_trend = (f'<section class="im-indicator-volume-trend"><h3>近 {len(volume_points)} 個交易日量能</h3>'
                        '<small>拖動滑桿看每日成交量倍數與有效家數</small>'
                        f'{line_chart(volume_points, volume=True, samples=volume_samples)}</section>')
    return (
        '<div class="im-indicator-charts">'
        '<section><h3>成交活絡度</h3>'
        f'<div class="im-indicator-heading"><span>{period}成交額</span>'
        f'<b>{money(turnover) if turnover is not None else "資料不足"}</b></div>{volume}'
        '<small>1 倍代表前 20 個交易日均量</small></section>'
        '<section><h3>站上均線的成分股</h3>'
        f'{"".join(averages)}</section>'
        '<section><h3>收盤法人動向</h3>'
        '<div class="im-flow-labels"><span>← 賣超</span><span>0</span><span>買超 →</span></div>'
        f'{"".join(institutions)}</section>{volume_trend}</div>'
    )


def details(catalogue, days, key, options, inst, page, source_code, *,
            from_strength=False, small_sample=False, filters="", view="heat", rank_page=1):
    group = catalogue.groups[key]
    focused = source_code if source_code in group.members else ""
    eligible = catalogue.codes([key], options["mode"])
    metrics, benchmark = comparable(days, options["window"], options["weight"], eligible)
    score = summarize(eligible, metrics, benchmark)
    boxes = [
        ("族群報酬", pct(score["return"])), ("相對大盤", pct(score["relative"], " pp")),
        ("漲 / 跌 / 平", " / ".join(str(score[n]) if score[n] is not None else "—" for n in ("up","down","flat"))),
        ("有效成分", f'{score["valid"]} / {score["count"]}'),
    ]
    members = sorted(group.members, key=lambda c: (c not in metrics, -(metrics.get(c,{}).get("return") or 0), c))
    ranked = [code for code in members if code in metrics]
    ranks = ""
    if ranked:
        leaders = [("表現最佳", ranked[0]), ("表現最弱", ranked[-1])] if len(ranked) > 1 else [("有行情成分", ranked[0])]
        ranks = '<div class="im-top-stocks">' + "".join(
            f'<a href="/web/stock-analysis?code={escape(code)}" data-app-nav="1"><small>{label}</small> '
            f'<b>{escape(catalogue.stocks[code][0])} {escape(code)}</b> '
            f'<strong class="{tone(metrics[code]["return"])}">{pct(metrics[code]["return"])}</strong></a>'
            for label, code in leaders) + '</div>'
    tr = []
    for code in members:
        name = catalogue.stocks[code][0]
        edge = group.members[code]
        status = membership_label(catalogue, code, key, edge[0]) if edge else "大類成分"
        source = f'<small>{escape(edge[1])}</small>' if edge and edge[1] else ""
        if edge and edge[2].startswith("https://"):
            source += f' <a href="{escape(edge[2])}" rel="noopener noreferrer" target="_blank">證據</a>'
        reason = catalogue.reasons.get((code, key), "")
        if reason:
            source += f'<small>{escape(reason)}</small>'
        if source:
            source = ('<details class="im-membership-reason"><summary>判定理由與來源</summary>'
                      f'{source}</details>')
        value = metrics.get(code, {}).get("return")
        included = code in eligible
        status_class = "im-member-included" if included else "im-member-reference"
        mark = f' id="im-source-{escape(code)}" class="im-source-member"' if code == focused else ""
        badge = '<small class="im-source-badge">來源股票</small>' if code == focused else ""
        tr.append(f'<tr{mark}><td><a data-app-nav="1" href="/web/stock-analysis?code={escape(code)}">'
                  f'<b>{escape(name)}</b><small>{escape(code)}</small></a>{badge}</td>'
                  f'<td><span class="im-member-status {status_class}">{status}</span>{source}</td>'
                  f'<td class="{tone(value)}">{pct(value)}</td></tr>')
    shared = {}
    for code in group.members:
        for related, _, _ in catalogue.stock_tags.get(code, ()):
            if related != key:
                shared[related] = shared.get(related, 0) + 1
    neighbors = "".join(f'<a data-app-nav="1" href="{escape(url(group=g, mode=options["mode"]))}">'
                        f'#{escape(catalogue.groups[g].name)}</a>'
                        for g in sorted(shared, key=lambda g: (-shared[g], g))[:8])
    trajectory = history(days, eligible, options["window"], options["weight"])
    trend = history(days, eligible, options["window"], options["weight"], points=30)
    points = [(p["day"], p["return"], p["relative"]) for p in trend]
    status = trajectory[-1]["quadrant"] if trajectory else None
    title = escape(group.name)
    colors = (tone(score["return"]), tone(score["relative"]), "", "")
    primary = "".join(
        f'<div><small>{caption}</small><strong class="{color}">{value if value != "—" else "資料不足"}</strong></div>'
        for (caption, value), color in zip(boxes, colors))
    focus_link = (f'<a class="im-source-jump" href="#im-source-{escape(focused)}">'
                  f'<span>從個股進入</span><b>{escape(catalogue.stocks[focused][0])} {escape(focused)}</b>'
                  '<span>查看成分 ↓</span></a>') if focused else ""
    back_args = dict(view="concept-strength", days=options["window"]) if from_strength else dict(board_query(options), rank_page=rank_page)
    if from_strength and small_sample:
        back_args["sample"] = "small"
    if not from_strength:
        back_args["view"] = view
    back = escape(url(page=page, **back_args) if view != "overview" or from_strength else url())
    back_label = "返回概念排行" if from_strength else f"返回{VIEWS[view]}"
    period = "今日" if options["window"] == 1 else f'近 {options["window"]} 個交易日'
    secondary = indicator_charts(days, eligible, inst, score["turnover"], period)
    weight = "等權" if options["weight"] == "equal" else "市值加權"
    return (f'<a class="im-back" href="{back}" data-app-nav="1">‹ {back_label}</a>'
            f'<section class="im-section im-detail"><header><div><h2>{title}</h2>'
            f'<small>{period} · {weight} · {escape(status or "動能資料待累積")}</small></div>'
            f'<button type="button" class="im-fav" data-im-fav="{key}" aria-pressed="false">☆ 收藏</button></header>'
            f'<div class="im-metrics im-primary-metrics">{primary}</div>{focus_link}{ranks}{filters}</section>'
            '<details class="im-section im-detail-extra"><summary>績效走勢與輪動</summary>'
            '<h3>近 30 個交易日的區間績效</h3><small>紅線：族群報酬 · 藍線：相對大盤（百分點）</small>'
            f'{line_chart(points)}<h3>族群強弱與動能</h3>{rotation_chart([(group.name, url(group=key), trajectory)])}'
            '</details>'
            f'<details class="im-section im-detail-extra"><summary>成交、均線與法人圖表</summary>{secondary}</details>'
            f'<section class="im-section"><header><div><h2>完整成分股</h2>'
            f'<small>{len(members)} 檔關聯 · {len(eligible)} 檔納入本設定的統計範圍</small></div></header>'
            '<table class="im-table"><thead><tr><th>股票</th><th>關聯狀態</th><th>區間漲跌</th></tr></thead>'
            f'<tbody>{"".join(tr)}</tbody></table></section>'
            f'<section class="im-section"><h2>相關概念</h2><div class="im-related">{neighbors or "—"}</div></section>')


def parse_options(args):
    values = {"kind": ("industry", "concept"), "mode": ("candidate", "verified"),
              "weight": ("equal", "cap"), "sort": tuple(LABELS)}
    options = {key: args.get(key) if args.get(key) in valid else valid[0] for key, valid in values.items()}
    try:
        n = int(args.get("days", 1))
        page = max(1, int(args.get("page", 1)))
    except (TypeError, ValueError):
        n, page = 1, 1
    options["window"] = n if n in WINDOWS else 1
    options["query"] = str(args.get("q", ""))[:64].strip().casefold()
    return options, page


def render(catalogue, days, inst, args, *, expected=None, updated=None, roster_confirmed=False, published=None):
    options, page = parse_options(args)
    key = args.get("group", "")
    if key not in catalogue.groups:
        key = catalogue.group_aliases.get(key, "")
    if key not in catalogue.groups:
        key = ""
    if key:
        options["kind"] = catalogue.groups[key].kind
    # 舊網址沒有 view、但帶了分頁或篩選條件的，直接到熱力圖；什麼都沒帶就是總覽。
    old_board = any(args.get(name) for name in ("kind", "days", "mode", "weight", "sort", "q", "page", "group"))
    old_board = old_board or args.get("view") == "market"
    view = args.get("view") if args.get("view") in VIEWS else "heat" if old_board else "overview"
    strength = args.get("view") == "concept-strength" and (not key or options["kind"] == "concept")
    if not key and (strength or (view == "ranking" and options["kind"] == "concept")):
        # 概念強弱併進排行：排行選「細分概念」就是它，舊網址也開到這裡。
        view, strength, options["kind"] = "ranking", True, "concept"
    small_sample = args.get("sample") == "small"
    if strength:
        period = options["window"] if args.get("days") and options["window"] in CONCEPT_PERIODS else 1
        options.update(window=period, mode="candidate", weight="equal")
    last_day = days[-1]["day"] if days else None
    covered = len(set(days[-1]["quotes"]).intersection(catalogue.official_codes)) if days else 0
    stamp = escape(updated or "尚未同步")
    pending = ""
    if expected and (not last_day or last_day < expected):
        if published and (not last_day or published > last_day):
            message = f"{published} 收盤已存檔 · 本頁更新暫緩"
        else:
            message = f"等待 {expected} 完整收盤資料"
        params = {key: args[key] for key in ("view", "days", "group", "kind", "mode", "weight",
                                            "sort", "q", "sample", "focus") if key in args}
        pending = (f'<small class="im-freshness-note">{escape(message)} '
                   f'<a data-app-nav="1" href="{escape(url(refresh=1, **params))}">重新讀取 ›</a></small>')
    controls_html = controls(args, **options, group=key) if key and not strength else ""
    freshness = (
        f'<div class="im-freshness">'
        f'<div class="im-freshness-reading"><p><b>{escape(last_day or "—")}</b> 收盤</p>'
        f'<small>{covered:,}/{len(catalogue.official_codes):,} 檔 · {stamp}</small>{pending}</div>'
        '<small class="im-update-schedule">交易日約 13:45 更新 · 延遲時 16:45 重試（台灣時間）</small></div>'
    )
    try:
        rank_page = max(1, int(args.get("rank_page", 1)))
    except (TypeError, ValueError):
        rank_page = 1
    tabs = ""
    if key:
        filters = ('<details class="im-detail-filter"><summary>調整期間與統計方式</summary>'
                   f'{controls_html}</details>') if controls_html else ""
        body = details(catalogue, days, key, options, inst, page, args.get("focus", ""),
                       from_strength=strength, small_sample=small_sample, filters=filters, view=view, rank_page=rank_page)
        controls_html = ""
    else:
        if strength:
            page_html = home(catalogue, days, options, 1)
            page_html["ranking"] = concept_strength(catalogue, days, options["window"], page, small_sample, explicit_period=True)
        else:
            page_html = home(catalogue, days, options, page, rank_page)
            if options["kind"] == "concept":
                page_html["ranking"] = concept_strength(
                    catalogue, days, options["window"] if options["window"] in CONCEPT_PERIODS else 1, 1, explicit_period=True)
        panels = {"overview": overview(catalogue, days)}
        for name in BOARD_VIEWS:
            panels[name] = controls(args if not strength else {}, **options, view=name) + page_html[name]
        query = dict(board_query(options))
        links = {name: url(view=name, **query) for name in BOARD_VIEWS}
        links["overview"] = url()
        tabs = ('<nav class="im-primary-tabs" aria-label="產業地圖檢視">'
                + "".join(f'<a data-im-local-view="{name}" href="{escape(links[name])}"'
                          f'{" aria-current=page" if name == view else ""}><strong>{label}</strong></a>'
                          for name, label in VIEWS.items()) + '</nav>')
        body = (f'<div data-im-active-panel="{view}">{panels.pop(view)}</div>'
                + "".join(f'<template data-im-panel="{name}">{content}</template>'
                          for name, content in panels.items()))
    favs = '<section class="im-rail" hidden><b>收藏</b><div data-im-favorites></div></section>' if not key else ""
    return (f'<link rel="stylesheet" href="/static/industry-map.css?v=47">'
            f'<div id="industry-map" class="im-wrap">{freshness}{tabs}{favs}{controls_html}{body}'
            '<script defer src="/static/industry-rank-motion.js?v=4"></script>'
            '<script defer src="/static/industry-concepts.js?v=7"></script>'
            '<details class="im-method"><summary>計算方式與資料說明</summary>'
            f'<p>{("官方名冊已核對" if roster_confirmed else "附件名冊基準")} · 概念庫 {escape(catalogue.version)}'
            f' · {len(catalogue.pending)} 檔待補題材。</p>'
            '<p>個股區間報酬＝每日交易所參考漲跌幅連乘。採除權息調整參考價，未另外加入或再投資現金股息。'
            '等權是有效個股區間報酬平均。市值加權用區間前一交易日之收盤價 × 當日可得已發行股數。'
            '停牌、缺價、新上市未滿區間及缺市值權重，均排除並顯示樣本數。</p>'
            '<p>相對強度＝族群區間報酬 − 同期間加權指數報酬。動能＝當日相對強度 − 前一交易日相對強度。'
            '題材成份依 V3 查核欄位分類；只有「排名資格」為是的項目納入族群統計。排除項目保留於來源檔，'
            '未列在官方普通股名冊的題材股票不併入官方產業分類。</p>'
            '<p>軌跡以本版成分回看，同一股票在同族群只計一次。待驗證題材僅供查詢。成交額、相對量及法人淨買賣分項顯示。</p></details></div>')


def _line_leader(days, codes, up):
    """帶頭的股票：和族群同方向、漲跌幅乘成交金額最大的那一檔。"""
    quotes = days[-1]["quotes"]
    moves = [(abs(quotes[code][0]) * (quotes[code][3] or 0), code) for code in codes
             if code in quotes and quotes[code][0] and (quotes[code][0] > 0) == up]
    return max(moves)[1] if moves else ""


def _line_moves(rows):
    """一行一個族群：名稱太長就截掉，漲跌一定看得到。"""
    return [line_cards.box([line_cards.text(name.split("（")[0], "sm", line_cards.SOFT, flex=1),
                            line_cards.text(line_cards.move(value), "sm", line_cards.tone(value), weight="bold", align="end", flex=0)],
                           "horizontal", spacing="md", margin="md" if i else "none") for i, (name, value) in enumerate(rows)]


def line_card(catalogue, days, message, link, short=None):
    """產業地圖、產業轉強／轉弱、概念股、#題材 在 LINE 的卡片，回傳 (通知文字, 卡片)。

    link(路徑)：換成這個人自己的登入連結；short(全名)：股票簡稱。
    """
    raw = message.strip()
    name = lambda code: (short(catalogue.stocks[code][0]) if short else "") or catalogue.stocks[code][0]
    if not days:
        return "產業地圖", line_cards.message("產業地圖", "收盤資料還沒整理好", [], [line_cards.link("打開產業地圖", link(PATH))])
    day = date.fromisoformat(days[-1]["day"])
    when = f"{day.month}/{day.day}"
    if raw.startswith(("#", "概念股")):
        query = (raw[1:] if raw.startswith("#") else raw.removeprefix("概念股")).strip().casefold()
        items = board(catalogue, days, mode="candidate", kind="concept", window=1, weight="equal", sort="return", query=query)
        exact = query and (next((item for item in items if item[1].name.casefold() == query), None)
                           or next((item for item in items if query in catalogue.group_alias_names.get(item[0], ())), None)
                           or (items[0] if len(items) == 1 else None))
        if exact:
            return _line_concept(catalogue, days, exact, link, name, when)
        ready = [(group.name, row["return"]) for _, group, row in items if row["return"] is not None and (query or row["valid"] >= 3)][:8]
        body = _line_moves(ready)
        title = f"「{query}」相關" if query else "漲最多的概念"
        buttons = [line_cards.link("看全部概念", link(url(kind="concept", **({"q": query} if query else {}))))]
        buttons += [line_cards.say(name_.split("（")[0][:20], f"#{name_}") for name_, _ in ready[:2]]
        return title, line_cards.card("概念股", title, body or [line_cards.note("找不到這個概念")], buttons, when)
    groups = [item for item in board(catalogue, days, mode="candidate", kind="industry", window=1, weight="equal", sort="return", query="")
              if item[2]["return"] is not None and item[2]["valid"] >= 3]
    if raw in ("產業轉強", "產業轉弱"):
        up, rows = raw == "產業轉強", []
        for key, group, _row in groups:
            trail = history(days, catalogue.codes([key], "candidate"), 1, "equal")
            momentum, before = (trail[-1].get("momentum"), trail[-2].get("momentum")) if len(trail) > 1 else (None, None)
            if momentum is not None and before is not None and (before <= 0 < momentum if up else before >= 0 > momentum):
                rows.append((abs(momentum), group.name, _row["return"], len(rows)))
        # 挑轉折最明顯的六個，再照今天漲跌排，和右邊寫的數字才對得上。
        rows = sorted(((title, value) for _, title, value, _ in sorted(rows, reverse=True)[:6]), key=lambda row: row[1], reverse=up)
        title = "剛轉強的產業" if up else "剛轉弱的產業"
        body = _line_moves(rows)
        return title, line_cards.card("產業地圖", title, body or [line_cards.note("目前沒有")],
                                      [line_cards.link("打開產業地圖", link(PATH))], when)
    leader = lambda key, up: (lambda code: name(code) if code else "")(_line_leader(days, catalogue.codes([key], "candidate"), up))
    strong = [(group.name, row["return"], leader(key, True)) for key, group, row in groups if row["return"] > 0][:5]
    weak = [(group.name, row["return"], leader(key, False)) for key, group, row in reversed(groups) if row["return"] < 0][:5]
    up, down = sum(row["return"] > 0 for _, _, row in groups), sum(row["return"] < 0 for _, _, row in groups)
    alt = "產業地圖　" + "　".join(f"{label} {line_cards.move(value, 1)}" for label, value, _ in strong[:2] + weak[:1])
    return alt, line_cards.industry(strong, weak, link(PATH), when, lead=f"{up} 漲　{down} 跌" if groups else "")


def _line_concept(catalogue, days, item, link, name, when):
    key, group, row = item
    quotes, members = days[-1]["quotes"], catalogue.codes([key], "candidate")
    rows = sorted(((name(code), code, quotes[code][0], quotes[code][1], "") for code in members
                   if code in quotes and quotes[code][0] is not None), key=lambda stock: -stock[2])
    facts = [("漲／跌", f"{row['up']}／{row['down']}", line_cards.INK)] if row["valid"] else []
    for label, window in (("近 1 週", 5), ("近 1 個月", 20)):
        if len(days) >= window:
            value = summarize(members, *comparable(days, window, "equal", catalogue.stocks))["return"]
            if value is not None:
                facts.append((label, line_cards.move(value, 1), line_cards.tone(value)))
    return (f"{group.name} {line_cards.move(row['return'])}",
            line_cards.concept(group.name, row["return"], rows, len(members), link(url(group=key, mode="candidate")), when, facts=facts))
