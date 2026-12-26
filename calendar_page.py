"""行事曆頁：一個月的格子，下面列出這個月的美國數據、休市日和我的除權息。"""
from calendar import monthcalendar
from datetime import date, timedelta
from html import escape

WEEKDAYS = "一二三四五六日"
LEGEND = (("data", "美國數據"), ("holiday", "台股休市"), ("mine", "我的除權息"))


def parse_month(value, today):
    """網址的 m=2027-01；只開放這個月到明年年底，其他一律回這個月。"""
    try:
        picked = date.fromisoformat(f"{value}-01")
    except ValueError:
        return today.replace(day=1)
    return picked if today.replace(day=1) <= picked <= date(today.year + 1, 12, 1) else today.replace(day=1)


def month_end(first):
    return (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def _arrow(target, label, path, today):
    if parse_month(f"{target:%Y-%m}", today) != target:
        return '<span class="cal-step" aria-hidden="true"></span>'
    return (f'<a class="cal-step" href="/web/calendar?m={target:%Y-%m}" data-app-nav="1" aria-label="{label}">'
            f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{path}"/></svg></a>')


def render(first, events, today, is_open):
    """events：[{day, time, title, kind}]，由早到晚；is_open(day) 是不是開盤日。"""
    by_day = {}
    for event in events:
        by_day.setdefault(event["day"], []).append(event)
    cells = "".join(f'<span class="cal-head">{name}</span>' for name in WEEKDAYS)
    for week in monthcalendar(first.year, first.month):
        for number in week:
            if not number:
                cells += "<span></span>"
                continue
            day = first.replace(day=number)
            kinds = dict.fromkeys(event["kind"] for event in by_day.get(day, ()))
            state = ("" if is_open(day) else " off") + (" now" if day == today else "") + (" past" if day < today else "")
            words = "、".join(event["title"] for event in by_day.get(day, ()))
            cells += (f'<span class="cal-day{state}"{f""" title="{escape(words)}" """ if words else ""}><b>{number}</b>'
                      f'<i aria-hidden="true">{"".join(f"<s class={kind}></s>" for kind in kinds)}</i></span>')
    rows = ""
    # 這個月過完的先收起來，免得要往下滑才看到接下來的；都過完了就照列。
    for day in [day for day in sorted(by_day) if day >= today] or sorted(by_day):
        items = "".join(f'<li class="{event["kind"]}"><b>{escape(event["title"])}</b><small>{escape(event["time"])}</small></li>' for event in by_day[day])
        label = "今天" if day == today else "明天" if day == today + timedelta(days=1) else f"週{WEEKDAYS[day.weekday()]}"
        rows += f'<div class="cal-row{" past" if day < today else ""}"><time datetime="{day}"><b>{day.day}</b><small>{label}</small></time><ul>{items}</ul></div>'
    before, after = (first - timedelta(days=1)).replace(day=1), month_end(first) + timedelta(days=1)
    title = f"{first.month} 月" if first.year == today.year else f"{first.year} 年 {first.month} 月"
    return ('<div class="cal-page"><section class="cal-card"><div class="cal-top">' + _arrow(before, "上個月", "M15 5l-7 7 7 7", today)
            + f"<h1>{title}</h1>" + _arrow(after, "下個月", "M9 5l7 7-7 7", today) + f'</div><div class="cal-grid">{cells}</div>'
            + '<p class="cal-legend">' + "".join(f'<span><s class="{kind}"></s>{name}</span>' for kind, name in LEGEND) + "</p></section>"
            + f'<section class="cal-card cal-list">{rows or "<p>這個月沒有大事</p>"}</section>'
            + '<p class="cal-note">時間都是台灣時間，美國數據以官方公布為準</p></div>'
            + '<link rel="stylesheet" href="/static/calendar-page.css?v=1">')
