"""「大家的成本在哪」：用換手率推估現在這批股東各自買在什麼價位。

沒有任何官方資料會公布每位股東的買價，所以用學界和看盤軟體通用的換手模型還原：
- 每天真正換手的股數 = 成交量 − 當沖量（當沖當天買當天賣，隔天不會變成股東）。
- 當天換手的比例 = 換手股數 ÷ 總股數；原本的股東按同樣比例被換掉。
- 當天買進的人平均分布在當天最低到最高價之間（和五分線比對，對結果影響約 1 個百分點）。
- 過去的價格扣掉之後配發的股利（還原權息），領過的股利等於降低成本。

只做計算與排版，不連網、不碰資料庫。
"""
from html import escape
import gzip
import json
from pathlib import Path

RATIO_FILE = Path(__file__).with_name("data") / "daytrade_ratio.json.gz"
ROWS = 12          # 圖上大約分幾格
EDGE = 0.01        # 頭尾各 1% 的極端價位併進最外面那格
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
    """每個交易日留到今天的持股：([(低, 高, 占總股數比例)], 還沒換手過的比例)。"""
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
        if not volume or volume <= 0:
            continue
        turnover = min(volume * (1 - _ratio_at(ratios, str(day)[:10])) / shares, 1.0)
        low, high = sorted((float(low or close), float(high or close)))
        out.append((low * factor, high * factor, keep * turnover))
        keep *= 1 - turnover
    return out, keep


def _share_between(parts, start, end):
    """成本落在 [start, end) 的持股比例。"""
    total = 0.0
    for low, high, weight in parts:
        if high > low:
            total += weight * max(0.0, min(high, end) - max(low, start)) / (high - low)
        elif start <= low < end:
            total += weight
    return total


def _edges(parts, price):
    """分格的價位：現價剛好落在格線上，上下兩邊才不會混在同一格。"""
    middles = sorted(((low + high) / 2, weight) for low, high, weight in parts)
    known = sum(weight for _m, weight in middles)
    low = high = None
    seen = 0.0
    for middle, weight in middles:
        seen += weight
        if low is None and seen >= known * EDGE:
            low = middle
        if high is None and seen >= known * (1 - EDGE):
            high = middle
    low, high = min(low, price), max(high, price)
    step = (high - low) / ROWS
    if step <= price * 1e-6:
        return None
    below = max(1, round((price - low) / step))
    above = max(1, round((high - price) / step))
    below = min(below, int((price - price * 1e-6) / step) or 1)   # 價位不能變成負的
    return [price + step * k for k in range(-below, above + 1)]


def compute(stock, shares, ratios=()):
    """現在股東的成本分布；資料不足回 None。

    trapped 套牢、profit 獲利、unknown 太早以前就持有查不到，三個加起來是 1。
    """
    closes = (stock or {}).get("closes") or []
    if len(closes) < 20 or not closes[-1] or not shares or shares <= 0:
        return None
    price = float(closes[-1])
    parts, unknown = layers(stock, float(shares), ratios)
    known = sum(weight for _l, _h, weight in parts)
    edges = _edges(parts, price) if known > 0 else None
    if not edges:
        return None
    far = float("inf")
    bins = []
    for i, (start, end) in enumerate(zip(edges, edges[1:])):
        first, last = i == 0, i == len(edges) - 2
        bins.append({"low": start, "high": end, "first": first, "last": last, "above": start >= price - price * 1e-9,
                     "ratio": _share_between(parts, -far if first else start, far if last else end)})
    trapped = _share_between(parts, price, far)
    return {"price": price, "bins": bins, "trapped": trapped, "profit": known - trapped, "unknown": unknown,
            "average": sum((low + high) / 2 * weight for low, high, weight in parts) / known,
            "since": str(stock["close_dates"][0])[:10], "days": len(parts)}


def _money(value):
    return f"{value:,.0f}" if value >= 100 else f"{value:,.1f}" if value >= 10 else f"{value:,.2f}"


def _pct(value):
    return "不到 1%" if 0 < value < .01 else f"{value * 100:.0f}%"


def render(code, name, data):
    """上面兩句結論，中間橫條圖（紅＝套牢、綠＝獲利），下面說明怎麼算。"""
    if not data:
        return '<div class="sub">這檔的日線或股數資料不足，還算不出大家的成本。</div>'
    price, average = data["price"], data["average"]
    gap = (price / average - 1) * 100
    versus = "和平均成本差不多" if abs(gap) < 1 else f'比平均成本{"高" if gap > 0 else "低"} {abs(gap):.0f}%'
    top = max(b["ratio"] for b in data["bins"]) or 1
    rows, marked = [], False
    line = f'<div class="chip-now"><span>現價 {price:,.2f}</span></div>'
    for b in reversed(data["bins"]):
        if not b["above"] and not marked:
            rows.append(line)
            marked = True
        label = (f'{_money(b["high"])} 以下' if b["first"] else f'{_money(b["low"])} 以上' if b["last"]
                 else f'{_money(b["low"])}–{_money(b["high"])}')
        rows.append(f'<div class="chip-row"><span class="chip-price">{label}</span><span class="chip-bar">'
                    f'<i style="width:{max(1.0, b["ratio"] / top * 100):.1f}%;background:{"#A82A20" if b["above"] else "#155C42"}"></i></span>'
                    f'<span class="chip-pct">{b["ratio"] * 100:.1f}%</span></div>')
    year, month = data["since"][:4], int(data["since"][5:7])
    old = (f'，另外 {_pct(data["unknown"])} 在 {year} 年 {month} 月以前就持有，查不到成本' if data["unknown"] >= .005 else "")
    return f"""
<div class="chip-head"><b>{escape(str(name))}</b><span class="chip-sub-tag">估算</span>
  <span class="sub">{escape(str(code))}・現價 {price:,.2f}</span></div>
<div class="chip-summary">大家的平均成本約 <b>{_money(average)}</b> 元，現價{versus}。<br>
  現在的持股約 <b>{_pct(data["trapped"])}</b> 套牢、<b>{_pct(data["profit"])}</b> 獲利{old}。</div>
{''.join(rows)}
<div class="chip-note">紅色是買在現價之上的人，股價漲回那裡時可能想解套賣出；綠色是目前賺錢的人。百分比是占全部股數。</div>
<details class="chip-how"><summary>怎麼算的？</summary><div class="chip-note">
  從 {year} 年 {month} 月開始，每天看有多少股票換了主人（成交量扣掉當沖，除以總股數），新買的人用當天的價位，原本的股東按比例減少，一路算到今天。
  領過的股利已經從成本扣掉。<br>
  沒有人公布每位股東的買價，所以這是估算：它假設每位股東賣出的機會一樣，長期不賣的大股東實際成本可能更低。</div></details>"""
