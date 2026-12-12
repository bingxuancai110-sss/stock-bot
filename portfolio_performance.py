"""Normalize affected portfolio valuations using audited share changes and official closes."""

from collections import defaultdict
from datetime import date
from html import escape
from math import isfinite
import re

import requests

TWSE_STOCK_DAY = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"


def parse_twse_stock_month(payload, symbol, month):
    title = str(payload.get("title") or "")
    fields = payload.get("fields") or []
    if (payload.get("stat") != "OK" or not re.search(rf"(?<!\d){re.escape(symbol)}(?!\d)", title)
            or "日期" not in fields or "收盤價" not in fields):
        return {}
    date_column, close_column = fields.index("日期"), fields.index("收盤價")
    closes = {}
    for row in payload.get("data") or ():
        try:
            year, m, d = map(int, row[date_column].split("/"))
            session = date(year + 1911 if year < 1911 else year, m, d)
            close = float(row[close_column].replace(",", ""))
        except (AttributeError, IndexError, TypeError, ValueError):
            continue
        if session.replace(day=1) == month and isfinite(close) and close > 0:
            closes[session.isoformat()] = close
    return closes


def fetch_twse_stock_month(symbol, month):
    response = requests.get(TWSE_STOCK_DAY, params={"stockNo": symbol, "date": month.strftime("%Y%m%d"),
                                                   "response": "json"}, timeout=(3, 6))
    response.raise_for_status()
    return parse_twse_stock_month(response.json(), symbol, month)


def repair_valuations(snapshots, actions, traded, official_close):
    """Value only periods where the affected share delta can be verified.

    The old daily totals do not record the capture time or per-stock lots.
    The apply day can contain either version; leave it out of the timeline.
    """
    snapshots_by_day = {point["date"]: point for point in snapshots}
    edits = defaultdict(lambda: [0.0, 0.0])
    unresolved, omitted = set(), set()
    for symbol, effective, applied, old_shares, new_shares, old_cost, new_cost in actions:
        if applied < effective or int(new_shares) <= int(old_shares):
            continue
        impacted = [point["date"] for point in snapshots if effective <= point["date"] < applied]
        omitted.add(applied)
        if not impacted:
            continue
        has_trades = any(effective <= d <= applied for d in traded.get(symbol, ()))
        cost_shift = float(new_cost - old_cost)
        # Audited share conversions preserve basis to within per-lot rounding.
        cost_valid = abs(cost_shift) <= max(.05, .0001 * float(new_shares))
        if has_trades or not cost_valid:
            unresolved.update(impacted)
            continue
        closes = official_close(symbol, impacted)
        for day in impacted:
            close = closes.get(day)
            point = snapshots_by_day[day]
            stale_value = int(old_shares) * close if close else None
            if (stale_value is None or point.get("value") is None or point.get("cost") is None
                    or point["value"] + max(1, stale_value * 1e-6) < stale_value
                    or point["cost"] + max(1, float(old_cost) * 1e-6) < float(old_cost)):
                unresolved.add(day)
                continue
            edits[day][0] += (int(new_shares) - int(old_shares)) * close
            edits[day][1] += cost_shift

    result = []
    corrected = 0
    for point in snapshots:
        day = point["date"]
        if day in unresolved:
            result.append({**point, "performance_break": True})
        elif day in omitted:
            continue
        elif day in edits and point.get("value") is not None and point.get("cost") is not None:
            value, cost = edits[day]
            corrected += 1
            result.append({**point, "value": point["value"] + value, "cost": point["cost"] + cost})
        else:
            result.append(point)
    return result, corrected, len(unresolved)


def render_monthly_performance_history(snapshots, segments, today, *, months=12, title="歷史績效"):
    """Display saved snapshot coverage separately from reconcilable returns."""
    by_month = defaultdict(list)
    for point in snapshots:
        day = point["date"]
        by_month[day.replace(day=1)].append(day)

    month_keys = []
    month = today.replace(day=1)
    for _ in range(months):
        month_keys.append(month)
        month = date(month.year - 1, 12, 1) if month.month == 1 else month.replace(month=month.month - 1)

    def performance_rows(month):
        rows = []
        for segment in segments:
            indices = [i for i, (day, _) in enumerate(segment) if day.replace(day=1) == month]
            if not indices:
                continue
            first, last = indices[0], indices[-1]
            base_idx = max(0, first - 1)
            if base_idx == last:
                continue
            before, start_value = segment[base_idx]
            end, end_value = segment[last]
            base = 1 + start_value / 100
            if base <= 0:
                continue
            change = (1 + end_value / 100) / base * 100 - 100
            tone = "up" if change > 0 else "down" if change < 0 else ""
            readings = "".join(
                f'<tr><td>{day:%m/%d}</td><td>{((1 + value / 100) / base * 100 - 100):+.2f}%</td></tr>'
                for day, value in segment[first:last + 1]
            )
            rows.append(
                f'<details class="portfolio-history-segment"><summary>'
                f'<span>{before:%m/%d} 至 {end:%m/%d}</span><b data-tone="{tone}">{change:+.2f}%</b>'
                f'</summary><table aria-label="{month:%Y 年 %m 月}可核對的每日報酬"><thead><tr><th>日期</th>'
                f'<th>相對這段起點</th></tr></thead><tbody>{readings}</tbody></table></details>'
            )
        return rows

    months_html = []
    for month in month_keys:
        saved = sorted(set(by_month[month]))
        rows = performance_rows(month)
        status = f"{len(saved)} 天收盤快照" if saved else "沒有已存快照"
        if not rows:
            rows = ["<p>有快照，這個月暫無可核對的績效區間。</p>" if saved
                    else "<p>這個月沒有已存的組合收盤快照。</p>"]
        saved_dates = (f'<p class="portfolio-history-dates">快照日期 {"、".join(f"{day:%m/%d}" for day in saved)}</p>'
                       if saved else "")
        months_html.append(f'<details class="portfolio-history-month"><summary><b>{month:%Y 年 %m 月}</b>'
                           f'<span>{status}</span></summary>{"".join(rows)}{saved_dates}</details>')

    return ('<section class="portfolio-trend-card portfolio-performance-history" aria-label="歷史績效">'
            f'<h3>{escape(title)}</h3><p>每段從可核對的起點計算。展開月份可看快照日期及能核對的每日報酬。</p>'
            + "".join(months_html) + '</section>')


def render_portfolio_history_summary(snapshots, segments, recent_curve, today):
    """Keep stored evidence and earlier verified returns visible before the latest chart."""
    saved = sorted({point["date"] for point in snapshots})
    if not saved:
        return ""

    recent_start = recent_curve[0][0] if len(recent_curve) >= 2 else None
    earlier = [segment for segment in segments
               if len(segment) >= 2 and (recent_start is None or segment[-1][0] < recent_start)]
    if recent_start == saved[0] and not earlier:
        return ""

    verified_dates = {day for segment in segments for day, _ in segment}
    tiles = []
    month = today.replace(day=1)
    months = []
    for _ in range(6):
        months.append(month)
        month = date(month.year - 1, 12, 1) if month.month == 1 else month.replace(month=month.month - 1)
    for month in reversed(months):
        days = {day for day in saved if day.replace(day=1) == month}
        count = len(days & verified_dates)
        label = (f"已存 {len(days)} 天 · 可核對 {count} 天" if days else "沒有已存快照")
        tiles.append(f'<li><b>{month:%m 月}</b><span>{label}</span></li>')

    charts = []
    for segment in earlier:
        start, end = segment[0][0], segment[-1][0]
        values = [value for _, value in segment]
        low, high = min(0, min(values)), max(0, max(values))
        span = high - low or 1
        total_days = (end - start).days or 1
        vertices = " ".join(f"{6 + (day - start).days * 268 / total_days:.1f},{39 - (value - low) * 32 / span:.1f}"
                            for day, value in segment)
        zero = 39 + low * 32 / span
        delta = values[-1]
        charts.append(
            f'<figure class="portfolio-history-mini"><figcaption><span>{start:%Y/%m/%d}–{end:%m/%d}</span>'
            f'<b>{delta:+.2f}%</b></figcaption>'
            f'<svg viewBox="0 0 280 44" role="img" aria-label="{start:%m 月 %d 日}至{end:%m 月 %d 日}報酬走勢">'
            f'<line x1="6" y1="{zero:.1f}" x2="274" y2="{zero:.1f}" stroke="currentColor" stroke-dasharray="3 4"/>'
            f'<polyline points="{vertices}" fill="none" stroke="var(--ui-blue,#2870a7)" stroke-width="2"/></svg></figure>'
        )

    comparison = (f"下方主圖從 {recent_start:%Y/%m/%d} 起算。"
                  if recent_start else "目前缺少能連續核對的近期報酬。")
    historical = ('<details class="portfolio-history-preview"><summary>查看較早的績效走勢'
                  f'<span>{len(charts)} 段</span></summary>'
                  '<p>每段各自從 0% 開始，缺口保留。</p>' + "".join(charts) + '</details>'
                  if charts else "<p>較早的日期仍可查已存快照，報酬以可核對的區間為準。</p>")
    return ('<section class="portfolio-trend-card portfolio-history-summary" aria-label="歷史資料範圍">'
            '<h3>較早的資料</h3>'
            f'<p>最早已存收盤快照 <strong>{saved[0]:%Y/%m/%d}</strong>。{comparison}</p>'
            f'<ul>{"".join(tiles)}</ul>{historical}</section>')
