"""「大家的成本在哪」：用換手率推估現在這批股東各自買在什麼價位。

沒有任何官方資料會公布每位股東的買價，所以用學界和看盤軟體通用的換手模型還原：
- 每天真正換手的股數 = 成交量 − 當沖量（當沖當天買當天賣，隔天不會變成股東）。
- 當天換手的比例 = 換手股數 ÷ 總股數；原本的股東按同樣比例被換掉。
- 當天買進的人平均分布在當天最低到最高價之間（和五分線比對，對結果影響約 1 個百分點）。
- 過去的價格扣掉之後配發的股利（還原權息），領過的股利等於降低成本。

只做計算與排版，不連網、不碰資料庫。
"""
from datetime import date
from html import escape
import gzip
import json
from math import exp, log
from pathlib import Path

RATIO_FILE = Path(__file__).with_name("data") / "daytrade_ratio.json.gz"
LEVELS = 48        # 熱區上下切幾層
STEP = .01         # 找套牢區用的格子：1% 一格
# 390 檔上市櫃股票 2017–2026 年碰到套牢區之後 20 個交易日的結果：
# (這區至少占多少股票, 次數, 收盤站上%, 跌回%, 運氣最差的一成 抱著不動跌幅%, 跌回隔天賣跌幅%, 跌回隔天賣平均少賺幾%)
# 收盤後才知道有沒有跌回，所以用隔天收盤價算賣出。
HISTORY = ((.25, 2997, 22, 66, 14, 9, 0), (.10, 2948, 31, 61, 15, 9, .3), (0, 2708, 42, 55, 14, 9, .6))
BUTTON_SLOT = "<!--zone-alert-->"   # 「加入通知」每個人狀態不同，內容共用快取後才補上
PERIODS = (("3m", "三個月", 62), ("6m", "半年", 123), ("1y", "一年", 245))
_RATIOS = None


def day_trade_ratios(code):
    """[(季初日期 YYYY-MM-DD, 當沖占成交量比例)]，由舊到新；沒有資料回空的。"""
    global _RATIOS
    if _RATIOS is None:
        try:
            _RATIOS = json.loads(gzip.decompress(RATIO_FILE.read_bytes()))
        except (OSError, ValueError):
            _RATIOS = {"quarters": [], "codes": {}}
    values = _RATIOS["codes"].get(str(code), "").split(",")
    return [(start, int(v) / 100) for start, v in zip(_RATIOS["quarters"], values) if v]


def _ratio_at(ratios, day):
    """那一天適用的當沖比例；比資料更早就用最早一季，更晚就用最近一季。"""
    found = ratios[0][1] if ratios else 0.0
    for start, value in ratios:
        if start > day:
            break
        found = value
    return found


def layers(stock, shares, ratios=()):
    """每個交易日留到今天的持股：([(低, 高, 占總股數比例)], 還沒換手過的比例)，新的在前。"""
    days, keep = _daily(stock, shares, ratios)
    return [(low, high, weight) for low, high, _close, weight, _after in reversed(days) if weight > 0], keep


def _daily(stock, shares, ratios=()):
    """([(低, 高, 收, 留到今天的比例, 那天之後都沒換手的比例)], 還沒換手過的比例)，舊的在前；價格都已還原股利。"""
    names = ("close_dates", "closes", "highs", "lows", "volumes")
    columns = [stock.get(name) or [] for name in names]
    if not columns[0] or len({len(column) for column in columns}) != 1:
        return [], 1.0
    adjusted = stock.get("adj_closes") or []
    if len(adjusted) != len(columns[0]):
        adjusted = columns[1]
    out, keep, factor = [], 1.0, 1.0
    for day, close, high, low, volume, adj in reversed(list(zip(*columns, adjusted))):
        if not close:
            continue
        # 越早的價格扣掉的股利只會越多；補值的日子沒有還原價，沿用後一天的比例
        factor = min(factor, (adj or close) / close)
        turnover = min(max(volume or 0, 0) * (1 - _ratio_at(ratios, str(day)[:10])) / shares, 1.0)
        low, high = sorted((float(low or close), float(high or close)))
        out.append((low * factor, high * factor, close * factor, keep * turnover, keep))
        keep *= 1 - turnover
    return out[::-1], keep


def _share_between(parts, start, end):
    """成本落在 [start, end) 的持股比例。"""
    total = 0.0
    for low, high, weight in parts:
        if high > low:
            total += weight * max(0.0, min(high, end) - max(low, start)) / (high - low)
        elif start <= low < end:
            total += weight
    return total


def _curve(parts, low, high):
    """每個價位有多少持股，兩旁略作平滑；只給畫圖和找密集區用。"""
    step = (high - low) / LEVELS
    raw = [_share_between(parts, low + step * i, low + step * (i + 1)) for i in range(LEVELS)]
    return [sum(k * raw[min(max(i + j - 2, 0), LEVELS - 1)] for j, k in enumerate((1, 2, 3, 2, 1))) / 9 for i in range(LEVELS)]


def _zone(parts, low, high):
    """這段價位裡最多人買的一區：(低, 高, 占總股數比例)；幾乎沒人就回 None。"""
    if high - low <= 0:
        return None
    curve = _curve(parts, low, high)
    peak = max(range(LEVELS), key=curve.__getitem__)
    first = last = peak
    while first > 0 and curve[first - 1] >= curve[peak] * .6 and peak - first < LEVELS // 5:
        first -= 1
    while last < LEVELS - 1 and curve[last + 1] >= curve[peak] * .6 and last - peak < LEVELS // 5:
        last += 1
    step = (high - low) / LEVELS
    start, end = low + step * first, low + step * (last + 1)
    share = _share_between(parts, start, end)
    return (start, end, share) if share >= .005 else None


def _crowd(hist, start, end):
    """第 start 到 end 格裡最多人套牢的一區 (起, 迄, 量)；格子是 1% 一格。"""
    if end - start < 4:
        return None
    pick = lambda i: hist.get(i, 0.0)
    smooth = [sum(k * pick(i + j) for j, k in zip((-2, -1, 0, 1, 2), (1, 2, 3, 2, 1))) / 9 for i in range(start, end)]
    peak = max(range(len(smooth)), key=smooth.__getitem__)
    if smooth[peak] <= 0:
        return None
    first = last = peak
    while first > 0 and smooth[first - 1] >= smooth[peak] * .6 and peak - first < 10:
        first -= 1
    while last < len(smooth) - 1 and smooth[last + 1] >= smooth[peak] * .6 and last - peak < 10:
        last += 1
    return start + first, start + last + 1, sum(pick(i) for i in range(start + first, start + last + 1))


def pressure(days):
    """上方最大的套牢區，以及股價和它的關係；上方沒什麼人套牢時回 None。

    規則和歷史驗證同一套 (數字見 HISTORY)：在現價上方 3% 到一年高點之間找最多人買的一區；
    最近 20 天內碰到過就沿用碰到那天的區間，收盤站上區頂算突破、收盤跌破區底再 3% 算沒過。
    state: ahead 還沒到、inside 正在裡面、broke 剛站上、failed 剛跌回。
    """
    if len(days) < 60:
        return None
    base = log(min(low for low, *_rest in days) * .98)
    at = lambda price: (log(price) - base) / STEP
    price_of = lambda i: exp(base + i * STEP)
    hist = {}

    def add(day):
        low, high, _close, weight, _after = day
        start, end = at(low), max(at(high), at(low) + 1e-6)
        for i in range(int(start), int(end) + 1):
            hist[i] = hist.get(i, 0.0) + weight * max(0.0, min(i + 1, end) - max(i, start)) / (end - start)

    def zone(t):
        """用第 t 天收盤後的持股找套牢區。"""
        ceiling = max(day[1] for day in days[max(0, t - 249):t + 1])
        found = _crowd(hist, int(at(days[t][2]) + 3), int(at(ceiling)) + 1)
        share = found[2] / days[t][4] if found and days[t][4] > 0 else 0
        return (found[0], found[1], share) if share >= .01 else None

    def result(state, found, **extra):
        return {"state": state, "low": price_of(found[0]), "high": price_of(found[1]), "stop": price_of(found[0] - 3), "share": found[2], **extra}

    total = len(days)
    first = max(total - 20, 1)
    for day in days[:first]:
        add(day)
    for t in range(first, total):
        found = zone(t - 1)
        if found and at(days[t][1]) >= found[0]:
            for u in range(t, total):
                close, ago = at(days[u][2]), total - 1 - u
                state = "broke" if close >= found[1] else "failed" if u > t and close < found[0] - 3 else ""
                if state and ago <= 5:
                    return result(state, found, ago=ago)
                if state:
                    break
            else:
                return result("inside", found)
            for day in days[t:]:
                add(day)
            break
        add(days[t])
    found = zone(total - 1)
    return result("ahead", found) if found else None


def _weekly(bars):
    """日 K 併成週 K；一年份的日 K 在手機上會細到看不清楚。"""
    out, week = [], None
    for day, open_, high, low, close in bars:
        key = date.fromisoformat(day).isocalendar()[:2]
        if key != week:
            out.append([day, open_, high, low, close])
            week = key
        else:
            row = out[-1]
            row[2], row[3], row[4] = max(row[2], high), min(row[3], low), close
    return out


def _bars(stock):
    """[(日期, 開, 高, 低, 收)]；缺的欄位用收盤補。"""
    closes = stock["closes"]
    columns = [stock.get(name) if len(stock.get(name) or []) == len(closes) else closes for name in ("opens", "highs", "lows")]
    out = []
    for day, close, open_, high, low in list(zip(stock["close_dates"], closes, *columns))[-PERIODS[-1][2]:]:
        if close:
            open_ = open_ or close
            out.append((str(day)[:10], open_, max(high or close, open_, close), min(low or close, open_, close), close))
    return out


def compute(stock, shares, ratios=()):
    """現在股東的成本分布；資料不足回 None。

    trapped 套牢、profit 獲利、unknown 太早以前就持有查不到，三個加起來是 1。
    """
    closes = (stock or {}).get("closes") or []
    if len(closes) < 20 or not closes[-1] or not shares or shares <= 0:
        return None
    price = float(closes[-1])
    days, unknown = _daily(stock, float(shares), ratios)
    parts = [(low, high, weight) for low, high, _close, weight, _after in days if weight > 0]
    known = sum(weight for _l, _h, weight in parts)
    if known <= 0:
        return None
    far = float("inf")
    trapped = _share_between(parts, price, far)
    return {"price": price, "parts": parts, "bars": _bars(stock), "pressure": pressure(days), "trapped": trapped, "profit": known - trapped, "unknown": unknown,
            "average": sum((low + high) / 2 * weight for low, high, weight in parts) / known,
            "since": str(stock["close_dates"][0])[:10], "days": len(parts)}


def _money(value):
    return f"{value:,.0f}" if value >= 100 else f"{value:,.1f}" if value >= 10 else f"{value:,.2f}"


def _pct(value):
    return "不到 1%" if 0 < value < .01 else f"{value * 100:.0f}%"


# 樣式跟著內容一起送：外框頁面還是舊版時，圖也不會變成一團黑
CSS = """.cb{--cb-heat:var(--brass,#2f6f9f)}.cb h4{margin:0 0 12px;font-size:16px;color:var(--ink)}.cb h4 small{margin-left:8px;font-size:12px;font-weight:400;color:var(--ink-soft)}
.cb-stats{display:grid;grid-template-columns:1.2fr 1fr 1fr;gap:8px;margin-bottom:14px}.cb-stats p{margin:0;min-width:0}
.cb-stats small{display:block;font-size:12px;color:var(--ink-soft)}.cb-stats b{font-size:20px;line-height:1.35;color:var(--ink);font-variant-numeric:tabular-nums;white-space:nowrap}
.cb-pick{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none}.cb-tabs{display:flex;gap:4px;padding:3px;margin-bottom:10px;border-radius:9px;background:var(--paper-2)}
.cb-tabs label{flex:1;padding:8px 0;border-radius:7px;font-size:13px;font-weight:600;text-align:center;color:var(--ink-soft)!important;background:none!important;cursor:pointer;--sb-feedback-surface:transparent!important;--sb-feedback-ink:var(--ink-soft)!important}.cb-view{display:none}
.cb-3m:checked~.cb-tabs .cb-t-3m,.cb-6m:checked~.cb-tabs .cb-t-6m,.cb-1y:checked~.cb-tabs .cb-t-1y{background:var(--card)!important;color:var(--ink)!important;--sb-feedback-surface:var(--card)!important;--sb-feedback-ink:var(--ink)!important;box-shadow:0 1px 3px rgba(0,0,0,.12)}
.cb-3m:checked~.cb-v-3m,.cb-6m:checked~.cb-v-6m,.cb-1y:checked~.cb-v-1y{display:block}.cb-pick:focus-visible~.cb-tabs{outline:2px solid var(--cb-heat)}
.cb-chart{display:block;width:100%;height:auto}.cb-chart text{font-size:12px;fill:var(--ink-soft);font-variant-numeric:tabular-nums}.cb-chart .cb-hot{font-weight:700;fill:var(--cb-heat)}
.cb-chart .cb-note{font-size:11.5px;font-weight:700;fill:var(--cb-heat);stroke:var(--card);stroke-width:3.5px;paint-order:stroke}.cb-chart .cb-off{font-weight:700;fill:var(--ink)}
.cb-chart stop{stop-color:var(--cb-heat)}.cb-frame{fill:none;stroke:var(--sep)}.cb-pill{fill:var(--ink)}.cb-chart .cb-pill-text{font-weight:700;fill:var(--card)}
.cb-k{stroke-width:1}.cb-k.up{stroke:var(--up);fill:var(--up)}.cb-k.down{stroke:var(--down);fill:var(--down)}.cb-k.flat{stroke:var(--ink-faint);fill:var(--ink-faint)}
.cb-now{stroke:var(--ink);stroke-dasharray:4 3}.cb-avg{stroke:var(--cb-heat);stroke-width:2}.cb-key{display:flex;align-items:center;gap:7px;margin:4px 0 0;font-size:12px;color:var(--ink-soft)}
.cb-key i{width:72px;height:8px;border-radius:4px;border:1px solid var(--sep);background:linear-gradient(90deg,transparent,var(--cb-heat));opacity:.75}
.cb-zones{margin:12px 0 0;border-top:1px solid var(--sep)}.cb-zones p{display:grid;grid-template-columns:1fr auto;gap:2px 10px;margin:0;padding:10px 0;border-bottom:1px solid var(--sep);font-size:12px;color:var(--ink-soft)}
.cb-zones b{font-size:15px;color:var(--ink);font-variant-numeric:tabular-nums}.cb-zones span:nth-child(even){text-align:right}
.cb-plan{margin:0 0 14px;padding:12px;border-radius:12px;background:var(--paper-2)}.cb-title{font-size:17px;font-weight:700;color:var(--ink)}.cb-plan p{margin:4px 0 0;font-size:13px;line-height:1.55;color:var(--ink-soft)}
.cb-two{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:10px 0}.cb-two>div{padding:9px 10px;border-radius:9px;background:var(--card)}.cb-two small,.cb-two span{display:block;font-size:12px;color:var(--ink-soft)}
.cb-two b{font-size:20px;line-height:1.35;font-variant-numeric:tabular-nums}.cb-two b.cb-up{color:var(--up)!important;-webkit-text-fill-color:currentColor!important}.cb-two b.cb-down{color:var(--down)!important;-webkit-text-fill-color:currentColor!important}.cb-plan .cb-past{font-size:12px}
.cb-s-broke .cb-title{color:var(--up)!important}.cb-s-failed .cb-title{color:var(--down)!important}.cb-rule{stroke-width:1.6}.cb-rule.up{stroke:var(--up)}.cb-rule.down{stroke:var(--down)}
.cb-chart .cb-word{font-weight:700;stroke:var(--card);stroke-width:3.5px;paint-order:stroke}.cb-chart .cb-word.up{fill:var(--up)}.cb-chart .cb-word.down{fill:var(--down)}
.cb-split{display:flex;gap:2px;height:10px;margin-top:16px;border-radius:5px;overflow:hidden}.cb-split i{display:block}
.cb-split .cb-up{background:var(--up)}.cb-split .cb-down{background:var(--down)}.cb-split .cb-none{background:var(--ink-faint);opacity:.5}
.cb-legend{display:flex;justify-content:space-between;margin-top:6px;font-size:13px;font-weight:700;color:var(--ink-soft)}.cb-legend .cb-up{color:var(--up)}.cb-legend .cb-down{color:var(--down)}"""


def _view(code, key, bars, data):
    """一個期間的 K 線：背景顏色越深越多人買在那裡，右邊標現價和最密集的價位。"""
    width, plot, height = 350, 296, 236
    price, average, parts = data["price"], data["average"], data["parts"]
    if key == "1y":
        bars = _weekly(bars)
    low, high = min(min(b[3] for b in bars), price), max(max(b[2] for b in bars), price)
    pad = (high - low) * .06 or price * .02
    low, high = max(low - pad, 0), high + pad
    y = lambda value: height - (value - low) / (high - low) * height
    curve = _curve(parts, low, high)
    top = max(curve) or 1
    heat = f"cb-{escape(str(code))}-{key}"
    stops = "".join(f'<stop offset="{(i + .5) / LEVELS:.3f}" stop-opacity="{(v / top) ** 1.4 * .6:.3f}"/>' for i, v in enumerate(reversed(curve)))
    slot = plot / len(bars)
    candles = {"up": "", "down": "", "flat": ""}
    for i, (_day, open_, up, down, close) in enumerate(bars):
        middle, body = slot * (i + .5), max(slot * .66, 1)
        tone = "up" if close > open_ else "down" if close < open_ else "flat"
        head, tail = y(max(open_, close)), y(min(open_, close))
        candles[tone] += (f"M{middle:.1f} {y(up):.1f}V{y(down):.1f}M{middle - body / 2:.1f} {head:.1f}h{body:.1f}"
                          f"v{max(tail - head, .6):.1f}h-{body:.1f}z")
    now = y(price)
    out = (f'<svg class="cb-chart" viewBox="0 0 {width} {height + 20}" role="img" aria-label="K 線與成本熱區，現價 {_money(price)}">'
           f'<defs><linearGradient id="{heat}" x1="0" y1="0" x2="0" y2="1">{stops}</linearGradient></defs>'
           f'<rect width="{plot}" height="{height}" rx="6" fill="url(#{heat})"/><rect class="cb-frame" x=".5" y=".5" width="{plot - 1}" height="{height - 1}" rx="6"/>'
           + "".join(f'<path class="cb-k {tone}" d="{path}"/>' for tone, path in candles.items() if path))
    used, zones = [now], []
    block = data["pressure"]
    if block:
        for value, tone, text in ((block["high"], "up", "站上續抱"), (block["stop"], "down", "跌破賣出")):
            if not low < value < high:
                continue
            at = y(value)
            out += (f'<path class="cb-rule {tone}" d="M0 {at:.1f}H{plot}"/>'
                    f'<text class="cb-word {tone}" x="{plot - 5}" y="{at - 5 if tone == "up" and at > 18 else at + 14:.1f}" text-anchor="end">{text}</text>')
            if all(abs(at - other) > 17 for other in used):
                used.append(at)
                out += f'<text class="cb-word {tone}" x="{plot + 6}" y="{at + 4:.1f}">{_money(value)}</text>'
    floor = _zone(parts, low, price)
    if floor:
        start, end, share = floor
        zones.append(f'<p><span>下方最多人買在</span><span>占全部股票</span><b>{_money(start)}–{_money(end)}</b>'
                     f'<span><b>{_pct(share)}</b>　離現價 {((start + end) / 2 / price - 1) * 100:+.0f}%</span></p>')
    if low < average < high:
        at = y(average)
        out += (f'<path class="cb-avg" d="M0 {at:.1f}H{plot}"/>'
                f'<text class="cb-note" x="6" y="{at - 6 if at > 24 else at + 15:.1f}">平均成本 {_money(average)}</text>')
    out += (f'<path class="cb-now" d="M0 {now:.1f}H{plot}"/><rect class="cb-pill" x="{plot + 2}" y="{now - 10:.1f}" width="52" height="20" rx="5"/>'
            f'<text class="cb-pill-text" x="{plot + 28}" y="{now + 4:.1f}" text-anchor="middle">{_money(price)}</text>'
            f'<text x="0" y="{height + 16}">{int(bars[0][0][5:7])}/{int(bars[0][0][8:10])}</text>'
            f'<text x="{plot / 2:.0f}" y="{height + 16}" text-anchor="middle">{"週 K" if key == "1y" else "日 K"}</text>'
            f'<text x="{plot}" y="{height + 16}" text-anchor="end">{int(bars[-1][0][5:7])}/{int(bars[-1][0][8:10])}</text></svg>')
    outside = []
    if not low < average < high:
        outside.append(f'平均成本 {_money(average)} 在圖的{"下方" if average <= low else "上方"}')
    under, over = _share_between(parts, float("-inf"), low), _share_between(parts, high, float("inf"))
    if under >= .01:
        outside.append(f"有 {_pct(under)} 的股票買在 {_money(low)} 以下")
    if over >= .01:
        outside.append(f"有 {_pct(over)} 的股票買在 {_money(high)} 以上")
    return (out + '<p class="cb-key"><i></i>藍色越濃，越多人買在那裡</p>'
            + (f'<div class="chip-note">圖沒畫到的：{"；".join(outside)}。</div>' if outside else "")
            + (f'<div class="cb-zones">{"".join(zones)}</div>' if zones else ""))


def _advice(data):
    """碰到套牢區怎麼辦：現在在哪個階段、哪個收盤價續抱、哪個收盤價賣，以及過去的結果。"""
    block, price = data["pressure"], data["price"]
    if not block:
        return '<div class="cb-plan"><div class="cb-title">上方沒有大批套牢的人</div><p>一年高點以下，沒有明顯的解套賣壓，這張圖給不出賣出價。</p>' + BUTTON_SLOT + '</div>'
    low, high, stop, share = (block[key] for key in ("low", "high", "stop", "share"))
    where = f'{_money(low)}–{_money(high)}'
    title, text = {
        "ahead": (f"還沒碰到套牢區，還差 {(low / price - 1) * 100:.0f}%", f"上面 {where} 套了 {_pct(share)} 的股票。漲到那裡再看下面兩個價位。"),
        "inside": ("正在套牢區，看收盤決定", f"{where} 套了 {_pct(share)} 的股票，這裡可能有解套賣壓。"),
        "broke": ("剛站上套牢區，可以續抱", f"{where} 的 {_pct(share)} 股票已經解套，股價收在上面。"),
        "failed": ("沒過套牢區，賣出訊號", f"碰到 {where} 之後又跌回來，那裡套了 {_pct(share)} 的股票。"),
    }[block["state"]]
    _least, count, broke, back, hold, sold, less = next(row for row in HISTORY if share >= row[0])
    return (f'<div class="cb-plan cb-s-{block["state"]}"><div class="cb-title">{title}</div><p>{text}</p><div class="cb-two">'
            f'<div><small>收盤站上</small><b class="cb-up" style="color:var(--up)!important;-webkit-text-fill-color:var(--up)!important">{_money(high)}</b><span>過了，續抱</span></div>'
            f'<div><small>{"碰到後收盤跌破" if block["state"] == "ahead" else "收盤跌破"}</small><b class="cb-down" style="color:var(--down)!important;-webkit-text-fill-color:var(--down)!important">{_money(stop)}</b><span>沒過，賣出</span></div></div>{BUTTON_SLOT}'
            f'<p class="cb-past">過去十年類似的 {count:,} 次，一個月內 {broke}% 站上去、{back}% 跌回來。'
            f'跌回後隔天賣，運氣最差的那一成，虧損從約 {hold}% 縮小到 {sold}% 左右{f"，代價是平均少賺約 {less}%" if less else ""}。這是統計，不保證這次一樣。</p></div>')


def render(code, name, data):
    """三個數字、可切換期間的 K 線熱區、賺錢與套牢的比例條，最後說明怎麼算。"""
    if not data:
        return '<div class="sub">這檔的日線或股數資料不足，還算不出大家的成本。</div>'
    price, average, bars = data["price"], data["average"], data["bars"]
    gap = (price / average - 1) * 100
    versus = "差不多" if abs(gap) < 1 else f'{"高" if gap > 0 else "低"} {abs(gap):.0f}%'
    year, month = data["since"][:4], int(data["since"][5:7])
    shares = [("up", "賺錢", data["profit"]), ("none", "查不到", data["unknown"]), ("down", "套牢", data["trapped"])]
    shares = [row for row in shares if row[0] != "none" or row[2] >= .005]
    old = f'<div class="chip-note">灰色的人在 {year} 年 {month} 月以前就持有，查不到成本。</div>' if len(shares) == 3 else ""
    group = f"cb-{escape(str(code))}"
    # 上市不久、資料不夠長的，不重複給同一張圖
    periods = [p for i, p in enumerate(PERIODS) if not i or len(bars) > PERIODS[i - 1][2]]
    picks = "".join(f'<input class="cb-pick cb-{key}" type="radio" name="{group}" id="{group}-{key}-p"{" checked" if key == "3m" else ""}>' for key, _t, _n in periods)
    tabs = "".join(f'<label class="cb-t-{key}" for="{group}-{key}-p">{text}</label>' for key, text, _n in periods)
    views = "".join(f'<div class="cb-view cb-v-{key}">{_view(code, key, bars[-count:], data)}</div>' for key, _t, count in periods)
    return f"""
<style>{CSS}</style><div class="cb"><h4>{escape(str(name))}<small>{escape(str(code))}・估算</small></h4>
<div class="cb-stats"><p><small>大家的平均成本</small><b>{_money(average)}</b></p><p><small>現價</small><b>{_money(price)}</b></p><p><small>現價比成本</small><b>{versus}</b></p></div>
{_advice(data)}{picks}<div class="cb-tabs">{tabs}</div>{views}
<div class="cb-split">{''.join(f'<i class="cb-{tone}" style="width:{value * 100:.1f}%"></i>' for tone, _t, value in shares)}</div>
<div class="cb-legend">{''.join(f'<span class="cb-{tone}">{text} {_pct(value)}</span>' for tone, text, value in shares)}</div>{old}
<details class="chip-how"><summary>怎麼算的？</summary><div class="chip-note">
  從 {year} 年 {month} 月開始，每天看有多少股票換了主人（成交量扣掉當沖，除以總股數），新買的人用當天的價位，原本的股東按比例減少，一路算到今天。領過的股利已經從成本扣掉。<br>
  沒有人公布每位股東的買價，所以這是估算：它假設每位股東賣出的機會一樣，長期不賣的大股東實際成本可能更低。</div></details></div>"""
