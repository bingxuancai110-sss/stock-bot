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
from pathlib import Path

import price_levels

RATIO_FILE = Path(__file__).with_name("data") / "daytrade_ratio.json.gz"
LEVELS = 48        # 熱區上下切幾層
RECENT = 3         # 站上或跌破之後，幾個交易日內還算「剛」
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
    return [(low, high, weight) for low, high, weight, _factor in reversed(days) if weight > 0], keep


def _daily(stock, shares, ratios=()):
    """([(低, 高, 留到今天的比例, 還原比例)], 還沒換手過的比例)，舊的在前；價格都已還原股利。"""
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
        out.append((low * factor, high * factor, keep * turnover, factor))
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


def turning_points(bars, factors):
    """和個股頁同一組支撐和壓力，以及最近三天有沒有收盤站上或跌破；資料不足回 None。

    bars 由舊到新，每根 (日期, 收盤, 最高, 最低)；factors 是同一天的還原比例，除息日不會被當成跌破。
    state: ahead 還在中間、inside 今天碰到壓力、broke 剛站上壓力、failed 剛跌破支撐。
    high 壓力、stop 支撐 (沒有就是 None)；line 是剛被站上或跌破的那個價位。
    trail 移動停損價、peak 近 60 天最高收盤，支撐太遠時才有。
    """
    last = len(bars) - 1
    if last < 24:
        return None
    around = lambda t: price_levels.pair(bars[max(0, t - 60):t], bars[t][1])
    price = bars[last][1]
    support, resistance = around(last)
    trail, peak = price_levels.trail([bar[1] * factor / factors[last] for bar, factor in zip(bars, factors)], support)
    found = {"state": "ahead", "high": resistance, "stop": support, "trail": trail, "peak": peak, "line": None}
    if resistance and bars[last][2] >= resistance:
        found["state"] = "inside"
    for t in range(last, last - RECENT, -1):
        low, high = (level and level * factors[t - 1] / factors[t] for level in around(t - 1))
        close = bars[t][1]
        if high and close >= high:
            return {**found, "state": "broke", "line": high} if price >= high else found
        if low and close < low:
            return {**found, "state": "failed", "line": low} if price < low else found
    return found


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
    parts = [(low, high, weight) for low, high, weight, _factor in days if weight > 0]
    known = sum(weight for _l, _h, weight in parts)
    if known <= 0:
        return None
    far, bars = float("inf"), _bars(stock)
    trapped = _share_between(parts, price, far)
    return {"price": price, "parts": parts, "bars": bars, "pressure": turning_points([(day, close, high, low) for day, _open, high, low, close in bars], [day[3] for day in days][-len(bars):]), "trapped": trapped, "profit": known - trapped, "unknown": unknown,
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
.cb-two{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:10px 0}.cb-two>div{padding:9px 10px;border-radius:9px;background:var(--card)}.cb-two>.cb-trail{grid-column:1/-1}.cb-two small,.cb-two span{display:block;font-size:12px;color:var(--ink-soft)}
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
    zones, block = [], data["pressure"] or {}
    for value, tone, text in ((block.get("high"), "up", "壓力"), (block.get("stop"), "down", "支撐"), (block.get("trail"), "down", "移動停損")):
        if value and low < value < high:
            at = y(value)
            # 壓力寫在線的上面、支撐寫在線的下面，兩條線再近字也不會疊在一起
            out += (f'<path class="cb-rule {tone}" d="M0 {at:.1f}H{plot}"/>'
                    f'<text class="cb-word {tone}" x="{plot - 5}" y="{at - 5 if tone == "up" else at + 14:.1f}" text-anchor="end">{text} {price_levels.text(value)}</text>')
    for title, found in (("上方最多人套牢在", _zone(parts, price, high)), ("下方最多人買在", _zone(parts, low, price))):
        if found:
            start, end, share = found
            zones.append(f'<p><span>{title}</span><span>占全部股票</span><b>{_money(start)}–{_money(end)}</b>'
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


# 390 檔上市櫃股票 2017–2026 年，每檔每 10 個交易日取樣一次，共 30,556 次，看之後 60 個交易日：
# 一直抱著，最差的一成虧 19.6%、平均賺 3.5%；收盤跌破當時的支撐就隔天賣，最差的一成虧 12.9%、平均賺 2.3%。
# 賣掉之後的那段時間，續跌和漲回去各約一半。
PAST = "這兩個價位不能預測漲跌，用處是控制虧損。過去十年，收盤跌破支撐就賣，60 天裡最差的一成，虧損從約 20% 縮小到 13%，代價是平均少賺約 1.2%。賣掉之後，續跌和漲回去大約各半。以上沒扣手續費和稅，也不保證這次一樣。"

# 同一批股票裡，支撐離現價超過兩成的 10,824 次：一直抱著最差的一成虧 25%、平均賺 5.2%；
# 收盤比最高收盤低兩成就隔天賣，最差的一成虧 20%、平均賺 2.7%。碰到這種支撐之後守住 37%、跌破 53%，和隨便一條線差不多。
PAST_FAR = "支撐太遠時改用移動停損：收盤比近 60 天最高收盤低兩成就賣。過去十年，60 天裡最差的一成，虧損從約 25% 縮小到 20%，代價是平均少賺約 2.5%。跌到起漲點後，守住的不到四成，別指望它一定反彈。以上沒扣手續費和稅，也不保證這次一樣。"


def _advice(data):
    """壓力和支撐：哪個收盤價續抱、哪個收盤價停損。"""
    block, price = data["pressure"], data["price"]
    if not block:
        return '<div class="cb-plan"><div class="cb-title">還看不出支撐和壓力</div><p>這檔的日線太短，給不出價位。</p></div>'
    high, stop, state = block["high"], block["stop"], block["state"]
    if state == "broke":
        title, text = f'剛站上 {price_levels.text(block["line"])}，可以續抱', "接下來看新的壓力和支撐。"
    elif state == "failed":
        title, text = f'剛跌破 {price_levels.text(block["line"])}，停損價到了', "接下來看新的壓力和支撐。"
    elif state == "inside":
        title, text = f"今天碰到壓力 {price_levels.text(high)}", "先看收盤有沒有站上。"
    elif high:
        title = f"再漲 {(high / price - 1) * 100:.1f}% 碰到壓力"
        text = "收盤站上壓力就續抱，跌破支撐就停損。" if stop else "近 60 天下面沒有支撐，給不出停損價。"
    else:
        title, text = "近 60 天上面沒有壓力", "收盤跌破支撐再停損。" if stop else "下面也沒有支撐，先不給價位。"
    far_stop = bool(stop) and price_levels.far(stop, price)
    if far_stop:
        text = f"支撐在 {price_levels.text(stop)}，還要再跌 {(1 - stop / price) * 100:.0f}% 才到，別等到那裡才停損。"
    trail, peak = block["trail"], block["peak"]
    if trail:
        text = f"{'支撐太遠' if stop else '下面沒有支撐'}，先看移動停損：收盤跌破 {price_levels.text(trail)} 就賣。"
    elif peak:
        text += f"現價已經比近 60 天最高收盤低 {(1 - price / peak) * 100:.0f}%。"
    freed = _share_between(data["parts"], price, high) if high else 0
    if freed >= .01:
        text += f"漲到壓力之前，有 {_pct(freed)} 的股票會解套。"

    def box(label, value, tone, action):
        if not value:
            return f'<div><small>{label}</small><b>沒有</b><span>近 60 天找不到</span></div>'
        paint = f'style="color:var(--{tone})!important;-webkit-text-fill-color:var(--{tone})!important"'
        return f'<div><small>{label}　{(value / price - 1) * 100:+.1f}%</small><b class="cb-{tone}" {paint}>{price_levels.text(value)}</b><span>{action}</span></div>'

    return (f'<div class="cb-plan cb-s-{state}"><div class="cb-title">{title}</div><p>{text}</p><div class="cb-two">'
            f'{box("壓力", high, "up", "收盤站上，續抱")}{box("支撐", stop, "down", "太遠，不適合當停損" if far_stop else "收盤跌破，停損")}'
            + (f'<div class="cb-trail">{box("移動停損", trail, "down", "收盤跌破就賣，股價創新高會跟著往上移")[5:]}' if trail else "")
            + f'</div>{BUTTON_SLOT}'
            + (f'<p class="cb-past">{PAST_FAR if trail else PAST}</p>' if trail or stop and not far_stop else "") + "</div>")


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
