"""避雷標示：營收、獲利、股價四個警訊，中兩項以上才標。只是提醒，不影響任何名單。

- 近三個月營收年增，在全市場排最後 20%
- 最近一個月營收離近一年最高月份，在全市場排最後 20%
- 近八季有三季以上虧損
- 股價（含除權息）離近一年最高收盤，在全市場排最後 20%

2022–2026 和 2015–2020 兩段回測，中兩項以上的股票平均每月比一般股票少賺 0.9% 和 0.6%；
沒中的也沒有明顯贏大盤，所以只拿來提醒、不拿來挑股（見 docs/caution.md）。
金融股的月營收跳動大，不適用；ETF 沒有營收也不標。

每天收盤後跟著「波段」已經抓好的全市場收盤更新一次；一年高點第一次要往回補約 160 天，分批抓。
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import datetime, timedelta
from html import escape

import quarterly_financials
import swing_list

STATE_KEY = "caution:state"
FLAGS_KEY = "caution:flags"
WORST = 0.2                 # 全市場最後這個比例算中
LOSS_QUARTERS = 3
MIN_HITS = 2
MIN_PRICE = 10              # 排名母體只算 10 元以上
MAX_AGE_DAYS = 14           # 算出來超過這麼多天就不標，免得拿舊資料嚇人
REVENUE, PEAK, LOSS, HIGH = 1, 2, 4, 8


def high_key(month):
    return "caution:high:" + month


# ── 一年高點 ──

def _raise_high(highs, code, level):
    if level > highs.get(code, 0):
        highs[code] = round(level, 5)


def _first_month(day):
    """留 12 個月份：這個月和前 11 個月。"""
    return _shift(day[:6], -11)


def update_highs(state, days, store, http, day_budget=4, is_trading_day=swing_list._weekday):
    """把還原後的股價水準往前、往後接起來，每個月份存一份最高值。

    days 是波段已經存好的交易日。回傳 (state, 一年是否補齊)。
    """
    state = dict(state or {})
    days = sorted(days)
    if not days:
        return state, False
    buckets, touched = {}, set()

    def bucket(day):
        month = day[:6]
        if month not in buckets:
            buckets[month] = store.load(high_key(month)) or {}
        touched.add(month)
        return buckets[month]

    # 停太久、中間接不起來就從頭來
    if state and state["last"] < days[0]:
        state = {}
    if not state:
        first = store.load(swing_list.day_key(days[0]))["r"]
        # first：接到哪天；probed：查到哪天（中間可能是臨時休市）
        state = {"first": days[0], "probed": days[0], "last": days[0], "level": dict.fromkeys(first, 1.0),
                 "base": dict.fromkeys(first, 1.0), "ret": {code: row[0] for code, row in first.items()}}
        for back in range(14):
            store.delete(high_key(_shift(days[-1][:6], -back)))
        highs = bucket(days[0])
        for code in first:
            _raise_high(highs, code, 1.0)

    level = state["level"]
    for day in days:
        if day <= state["last"]:
            continue
        highs = bucket(day)
        for code, row in store.load(swing_list.day_key(day))["r"].items():
            level[code] = round(level.get(code, 1.0) * (1 + row[0]), 5)
            _raise_high(highs, code, level[code])
        state["last"] = day

    start = datetime.strptime(_first_month(state["last"]) + "01", "%Y%m%d").date()
    base = state["base"]
    todo = _open_days(start, state["probed"], is_trading_day)
    for day in todo[:day_budget]:
        text = day.strftime("%Y%m%d")
        try:
            snapshot = swing_list.fetch_day(day, http)
        except Exception as exc:        # 抓不到就先存已經補好的，下次從這天接著補
            print(f"避雷 {text} 收盤暫時抓不到：{type(exc).__name__}", flush=True)
            break
        state["probed"] = text
        if snapshot.get("closed"):
            continue
        # 後一天的漲跌退回去，就是這一天的水準
        for code, change in state["ret"].items():
            base[code] = round(base.get(code, 1.0) / (1 + change), 5)
        highs = bucket(text)
        for code in snapshot["r"]:
            _raise_high(highs, code, base.setdefault(code, 1.0))
        state["ret"] = {code: row[0] for code, row in snapshot["r"].items()}
        state["first"] = text
    for month in touched:
        store.save(high_key(month), buckets[month])
    store.delete(high_key(_shift(state["last"][:6], -12)))
    return state, not todo or state["probed"] <= todo[-1].strftime("%Y%m%d")


def _open_days(start, before, is_trading_day):
    """start 到 before（不含）之間的交易日，新到舊。"""
    day, out = datetime.strptime(before, "%Y%m%d").date() - timedelta(days=1), []
    while day >= start:
        if is_trading_day(day):
            out.append(day)
        day -= timedelta(days=1)
    return out


def _shift(month, months):
    total = int(month[:4]) * 12 + int(month[4:]) - 1 + months
    return f"{total // 12}{total % 12 + 1:02d}"


# ── 判斷 ──

def _worst(values):
    """回傳函式：這個值是不是落在全市場最後 20%。"""
    ordered = sorted(values)
    if len(ordered) < 100:
        return lambda value: False
    return lambda value: value is not None and bisect_left(ordered, value) / (len(ordered) - 1) < WORST


def judge(closes, highs, revenues, yoy, losses, skip=()):
    """closes {代號: 收盤}、highs {代號: 收盤／一年最高}、revenues 近 12 個月（新到舊）的 {代號: 營收}、
    yoy 近三個月（新到舊）的 {代號: 年增%}、losses {代號: 近八季虧損幾季}。

    回傳 {代號: [年增%, 營收剩幾%, 虧損季數, 股價剩幾%, 中了哪些]}。
    """
    growth, peak = {}, {}
    for code in closes:
        now = [month.get(code) for month in revenues[:3]]
        rate = [month.get(code) for month in yoy[:3]]
        if len(now) == len(rate) == 3 and all(v is not None for v in now + rate) and all(r > -100 for r in rate):
            before = sum(n / (1 + r / 100) for n, r in zip(now, rate))
            if before > 0:
                growth[code] = (sum(now) / before - 1) * 100
        year = [month.get(code) for month in revenues]
        if len(year) == 12 and all(v is not None for v in year) and max(year[1:]) > 0:
            peak[code] = year[0] / max(year[1:]) * 100
    pool = [c for c, close in closes.items() if close >= MIN_PRICE and c not in skip]
    tests = [_worst([table[c] for c in pool if table.get(c) is not None]) for table in (growth, peak, highs)]
    out = {}
    for code in closes:
        if code in skip:
            continue
        lost = losses.get(code)
        mask = (REVENUE * tests[0](growth.get(code)) | PEAK * tests[1](peak.get(code))
                | LOSS * (lost is not None and lost >= LOSS_QUARTERS) | HIGH * tests[2](highs.get(code)))
        short = lambda table, scale=1: None if table.get(code) is None else round(table[code] * scale)
        out[code] = [short(growth), short(peak), lost, short(highs, 100), mask]
    return out


def count_losses(reports):
    """reports {(民國年, 季): {代號: 累計 EPS}} → {代號: 近八季 EPS 不到零或打平的季數}；不滿八季不算。"""
    out = {}
    for code in {c for table in reports.values() for c in table}:
        cumulative = {period: [table[code]] for period, table in reports.items() if table.get(code) is not None}
        singles = [value[0] for _, _, value in quarterly_financials.single_quarters(cumulative)][-8:]
        if len(singles) == 8 and None not in singles:
            out[code] = sum(v <= 0 for v in singles)
    return out


def _losses(day, store):
    periods = quarterly_financials.periods_back(datetime.strptime(day, "%Y%m%d").date())
    reports = {}
    for year, season in periods:
        table = reports.setdefault((year, season), {})
        for market in quarterly_financials.MARKETS:
            rows = store.load(quarterly_financials.FinancialStore.key(year, season, market)) or {}
            table.update({code: row[4] for code, row in rows.items()})
    return count_losses(reports)


def run(store, http, get_yoy, get_skip, day_budget=4, is_trading_day=swing_list._weekday):
    """排程每次呼叫做一小段；回傳 (是否完成今天的份, 一句進度)。

    get_yoy(["11511", …]) → {期別: {代號: 年增%}}；get_skip() → 不適用的代號（金融股）。
    """
    swing = store.load(swing_list.STATE_KEY) or {}
    days = swing.get("days") or []
    before = store.load(STATE_KEY)
    state, done = update_highs(before, days, store, http, day_budget, is_trading_day)
    if state and state != before:
        store.save(STATE_KEY, state)
    if not done:
        return False, f"避雷 補一年股價，已到 {state.get('first')}"
    day = state["last"]
    months = swing_list.revenue_months(day)
    revenues = []
    for month in months:
        table = store.load(swing_list.rev_key(month))
        if not table:
            table = swing_list.fetch_revenue(month, http)
            store.save(swing_list.rev_key(month), table)
        revenues.append(table)
    periods = [f"{int(m[:4]) - 1911}{m[4:]}" for m in months[:3]]
    rates = get_yoy(periods)
    top = {}
    for back in range(12):
        for code, level in (store.load(high_key(_shift(day[:6], -back))) or {}).items():
            top[code] = max(top.get(code, 0), level)
    closes = {code: row[1] for code, row in store.load(swing_list.day_key(day))["r"].items()}
    highs = {code: state["level"][code] / top[code] for code in closes if top.get(code) and code in state["level"]}
    rows = judge(closes, highs, revenues, [rates.get(p) or {} for p in periods], _losses(day, store), get_skip())
    store.save(FLAGS_KEY, {"day": day, "months": months[:3], "rows": rows})
    marked = sum(bin(row[4]).count("1") >= MIN_HITS for row in rows.values())
    return True, f"避雷 {day} 算好 {len(rows)} 檔，標示 {marked} 檔"


def fresh_rows(saved, today):
    """存下來的結果；太久沒更新就當作沒有。"""
    if not saved or (today - datetime.strptime(saved["day"], "%Y%m%d").date()).days > MAX_AGE_DAYS:
        return {}
    return saved["rows"]


# ── 畫面 ──

def hits(row):
    return bin(row[4]).count("1") if row else 0


def reasons(row):
    """名單上的那行字。營收兩項講的是同一件事，只寫一句。"""
    growth, _peak, _lost, _high, mask = row
    out = []
    if mask & REVENUE:
        out.append("營收成長慢" if growth >= 0 and not mask & PEAK else "營收變差")
    elif mask & PEAK:
        out.append("營收變差")
    if mask & LOSS:
        out.append("常虧損")
    if mask & HIGH:
        out.append("離高點遠")
    return out


_ICON = ('<svg viewBox="0 0 24 24" aria-hidden="true" style="width:13px;height:13px;flex:none;fill:none;stroke:currentColor;stroke-width:2.2;'
         'stroke-linecap:round;stroke-linejoin:round"><path d="M12 4 2.8 20h18.4z"/><path d="M12 10.5v4M12 17.4v.1"/></svg>')


def line(row, style=""):
    """中兩項以上才有字。"""
    if hits(row) < MIN_HITS:
        return ""
    return (f'<span class="cau-line" style="display:flex!important;align-items:center;gap:5px;font-size:12px!important;font-weight:600!important;'
            f'line-height:1.4;{style}">{_ICON}<span>{"、".join(reasons(row))}</span></span>')


def detail(row):
    """點開後那一列：(一句話, 小圖, 結論, 內容)；中不到兩項回傳 None。樣式是 DETAIL_CSS。"""
    if hits(row) < MIN_HITS:
        return None
    growth, peak, lost, high, mask = row
    items = [
        (REVENUE, "近三個月營收年增", growth, "%+d%%", None),
        (PEAK, "營收是近一年最高月的", peak, "%d%%", peak),
        (LOSS, "近八季有幾季虧損", lost, "%d 季", (lost or 0) / 8 * 100),
        (HIGH, "股價是近一年最高的", high, "%d%%", high),
    ]
    body = []
    for bit, name, value, pattern, width in items:
        on = bool(mask & bit)
        bar = "" if width is None or value is None else f'<i><u style="width:{min(100, max(0, width)):.0f}%"></u></i>'
        note = "" if not on else f"<small>{LOSS_QUARTERS} 季以上就算</small>" if bit == LOSS else f"<small>全市場最後 {WORST:.0%}</small>"
        body.append(f'<div class="cau-row{" on" if on else ""}"><span>{name}{note}</span><b>{"沒有資料" if value is None else pattern % value}</b>{bar}</div>')
    body.append('<p class="wbv-line">過去中兩項以上的股票，平均每月比一般股票少賺 0.6% 到 0.9%。這是提醒，不是叫你賣。</p>')
    count = hits(row)
    boxes = "".join(f'<s class="{"on" if n < count else ""}"></s>' for n in range(4))
    return "、".join(reasons(row)), f'<span class="cau-box">{boxes}</span>', f"中 {count} 項", "".join(body)


def list_field(row):
    """名單那一列帶給網頁的資料；沒中兩項就不帶。"""
    found = detail(row)
    return dict(zip(("text", "picture", "word", "body"), found)) if found else None


DETAIL_CSS = """
#sp-detail .cau-box{display:inline-flex;gap:4px;justify-self:end}#sp-detail .cau-box s{width:11px;height:11px;border-radius:3px;background:var(--line,#DDE4EB)}
#sp-detail .cau-box s.on{background:var(--st-warn,#D9822B)}
#sp-detail .cau-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:6px 12px;padding:11px 0;border-top:1px solid var(--line,#E6EBF0)}
#sp-detail .cau-row:first-child{border-top:0}
#sp-detail .cau-row span{font-size:14px!important;font-weight:600!important;color:var(--ink)!important}#sp-detail .cau-row small{display:block;margin-top:2px;font-size:12px!important;font-weight:400!important;color:var(--soft)!important}
#sp-detail .cau-row b{font-size:16px!important;font-weight:700!important;white-space:nowrap;color:var(--ink)!important}
#sp-detail .cau-row i{grid-column:1/-1;display:block;height:6px;border-radius:3px;overflow:hidden;background:var(--line,#E6EBF0)}
#sp-detail .cau-row u{display:block;height:100%;border-radius:3px;background:var(--faint,#9AAAB8)}#sp-detail .cau-row.on u{background:var(--st-warn,#D9822B)}
"""


def compare_card(items):
    """比較頁：每檔中幾項、哪幾項；都沒有資料（全是 ETF、金融股）就不列。"""
    if not any(item.get("caution") for item in items):
        return ""
    rows = []
    for item in items:
        row = item.get("caution")
        count = hits(row)
        text = "、".join(reasons(row)) if count else "沒有" if row else "不適用"
        rows.append(f'<div style="display:flex;justify-content:space-between;gap:12px;padding:11px 0;border-top:1px solid var(--edge)"><b>{escape(item["name"])}</b>'
                    f'<span{' class="cau-warn"' if count >= MIN_HITS else ""} style="text-align:right">{text}</span></div>')
    return ('<section class="pair-card"><h3>避雷</h3><small>營收、獲利、股價的四個警訊，中兩項以上要多留意</small>'
            + '<div style="margin-top:10px">' + "".join(rows) + "</div></section>")
