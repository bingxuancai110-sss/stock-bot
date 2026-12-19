"""今日頁「大盤多空」儀表：漲跌家數、外資台指期未平倉、權值股拉抬／拖累、美元兌台幣。

全部只讀公開資料，不改既有任何計算：
- 漲跌家數：證交所＋櫃買最新一日收盤（沿用 hot_rank 的逐日快取）。
- 外資台指期：期交所「三大法人－區分各期貨契約」臺股期貨 (TXF)。
- 權值股點數：以 (收盤×已發行股數) 占上市普通股總市值比例 × 前一日加權指數 × 個股漲跌幅 估算，
  盤中若有即時報價就用即時漲跌幅；畫面會標明「估算」。
- 匯率：Yahoo Finance TWD=X 日線最後兩筆。
"""
from __future__ import annotations

import csv
import html
import io
import threading
import time
from datetime import date, datetime, timedelta

_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"}
TOP_WEIGHTS = 40
_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _cached(key, ttl, loader):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        value = loader()
    except Exception as exc:  # 公開資料偶爾逾時，不讓首頁壞掉
        print("⚠️ 大盤多空 %s 讀取失敗：%s" % (key, type(exc).__name__), flush=True)
        value = None
    if value is not None:
        _cache[key] = (now, value)
        return value
    return hit[1] if hit else None


def _num(value):
    text = str(value if value is not None else "").replace(",", "").replace("+", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


# ───────────── 期交所：外資台指期未平倉 ─────────────

def parse_taifex_csv(text):
    """回傳 [(日期, 外資多空未平倉淨額口數)]，日期由舊到新。"""
    rows = []
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None) or []
    try:
        i_date, i_who, i_net = header.index("日期"), header.index("身份別"), header.index("多空未平倉口數淨額")
        i_name = header.index("商品名稱")
    except ValueError:
        return rows
    for row in reader:
        if len(row) <= max(i_date, i_who, i_net, i_name):
            continue
        if "外資" not in row[i_who] or "臺股期貨" not in row[i_name]:
            continue
        net = _num(row[i_net])
        if net is None:
            continue
        rows.append((row[i_date].strip(), int(net)))
    rows.sort()
    return rows


def fetch_foreign_futures(http, today: date):
    # 結束日若還沒有資料（假日、收盤前），期交所會回錯誤頁，所以往前找最近有資料的一天。
    rows = []
    for back in range(6):
        end = today - timedelta(days=back)
        if end.weekday() >= 5:
            continue
        resp = http.post("https://www.taifex.com.tw/cht/3/futContractsDateDown",
                         data={"queryStartDate": (end - timedelta(days=14)).strftime("%Y/%m/%d"),
                               "queryEndDate": end.strftime("%Y/%m/%d"), "commodityId": "TXF"},
                         headers=_HEADERS, timeout=10)
        resp.raise_for_status()
        rows = parse_taifex_csv(resp.content.decode("big5", errors="ignore"))
        if rows:
            break
    if not rows:
        return None
    day, net = rows[-1]
    prev = rows[-2][1] if len(rows) >= 2 else None
    return {"day": day, "net": net, "change": (net - prev) if prev is not None else None}


# ───────────── Yahoo：美元兌台幣 ─────────────

def fetch_usd_twd(http):
    resp = http.get("https://query1.finance.yahoo.com/v8/finance/chart/TWD=X",
                    params={"range": "5d", "interval": "1d"}, headers=_HEADERS, timeout=8)
    resp.raise_for_status()
    result = (resp.json().get("chart") or {}).get("result") or []
    if not result:
        return None
    closes = [c for c in ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
              if c is not None]
    if len(closes) < 2:
        return None
    rate, prev = float(closes[-1]), float(closes[-2])
    return {"rate": rate, "change": rate - prev, "pct": (rate / prev - 1) * 100 if prev else None}


# ───────────── 證交所：已發行股數 ─────────────

def fetch_issued_shares(http):
    resp = http.get("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", headers=_HEADERS, timeout=12)
    resp.raise_for_status()
    out = {}
    for row in resp.json() or []:
        code = str(row.get("公司代號") or "").strip()
        shares = _num(row.get("已發行普通股數或TDR原股發行股數"))
        if code and shares and shares > 0:
            out[code] = shares
    return out or None


# ───────────── 權值股點數估算 ─────────────

def index_contributions(close_rows, shares, index_prev, live=None, top=TOP_WEIGHTS):
    """close_rows: 最新收盤日 {code: {name, close, change, market}}（hot_rank 格式）。

    live 為 None：以 close_rows 當日漲跌估算當日貢獻（權重用前一日收盤市值）。
    live 有值：盤中，權重用 close_rows 收盤市值，漲跌幅用即時報價 {code: {close, previous_close}}。
    回傳 [(code, name, points)] 依市值排序的前 top 檔中有漲跌者。
    """
    if not close_rows or not shares or not index_prev:
        return []
    caps = {}
    for code, row in close_rows.items():
        if row.get("market") != "上市" or code not in shares:
            continue
        base = row["close"] if live is not None else row["close"] - row["change"]
        if base and base > 0:
            caps[code] = base * shares[code]
    total = sum(caps.values())
    if total <= 0:
        return []
    out = []
    for code in sorted(caps, key=lambda c: -caps[c])[:top]:
        row = close_rows[code]
        if live is not None:
            quote = live.get(code) or {}
            now_px, prev_px = _num(quote.get("close")), _num(quote.get("previous_close"))
            if not now_px or not prev_px:
                continue
            pct = now_px / prev_px - 1
        else:
            prev_px = row["close"] - row["change"]
            if prev_px <= 0:
                continue
            pct = row["change"] / prev_px
        points = index_prev * caps[code] / total * pct
        if abs(points) >= 0.05:
            out.append((code, row.get("name") or code, points))
    return out


def top_codes(close_rows, shares, top=TOP_WEIGHTS):
    caps = {code: row["close"] * shares[code] for code, row in (close_rows or {}).items()
            if row.get("market") == "上市" and code in (shares or {}) and row.get("close")}
    return sorted(caps, key=lambda c: -caps[c])[:top]


def build_pulse(board, futures, fx, contributions, contrib_label):
    ups = sorted((c for c in contributions if c[2] > 0), key=lambda c: -c[2])[:3]
    downs = sorted((c for c in contributions if c[2] < 0), key=lambda c: c[2])[:3]
    return {
        "breadth": {"day": board["day"], "up": board["up"], "down": board["down"],
                    "flat": max(0, board["count"] - board["up"] - board["down"])} if board else None,
        "futures": futures, "fx": fx,
        "lift": ups, "drag": downs, "contrib_label": contrib_label,
    }


# ───────────── 畫面 ─────────────

def _md(day_text):
    text = str(day_text or "").replace("/", "-")
    parts = text.split("-")
    if len(parts) == 3:
        return f"{int(parts[1])}/{int(parts[2])}"
    return text


def _signed(value, digits=0, unit=""):
    if value is None:
        return '<span class="mp2-flat">—</span>'
    cls = "mp2-up" if value > 0 else "mp2-down" if value < 0 else "mp2-flat"
    arrow = "▲" if value > 0 else "▼" if value < 0 else ""
    return f'<span class="{cls}">{arrow}{abs(value):,.{digits}f}{unit}</span>'


def render(pulse):
    if not pulse or not any([pulse.get("breadth"), pulse.get("futures"), pulse.get("fx"),
                             pulse.get("lift"), pulse.get("drag")]):
        return '<p class="mp2-empty">公開資料暫時讀不到，稍後會自動再試。</p>'
    rows = []
    b = pulse.get("breadth")
    if b:
        total = max(1, b["up"] + b["down"] + b["flat"])
        up_w, down_w = b["up"] / total * 100, b["down"] / total * 100
        rows.append(
            '<div class="mp2-row mp2-breadth">'
            f'<span class="mp2-k">漲跌家數<small>{_md(b["day"])} 收盤</small></span>'
            '<div class="mp2-bar-wrap">'
            f'<div class="mp2-nums"><span class="mp2-up">上漲 {b["up"]:,}</span>'
            f'<span class="mp2-flat">平 {b["flat"]:,}</span><span class="mp2-down">下跌 {b["down"]:,}</span></div>'
            f'<div class="mp2-bar" aria-hidden="true"><i class="u" style="width:{up_w:.1f}%"></i>'
            f'<i class="f" style="width:{100 - up_w - down_w:.1f}%"></i><i class="d" style="width:{down_w:.1f}%"></i></div>'
            '</div></div>')
    f = pulse.get("futures")
    if f:
        side = "淨多單" if f["net"] > 0 else "淨空單" if f["net"] < 0 else "多空持平"
        cls = "mp2-up" if f["net"] > 0 else "mp2-down" if f["net"] < 0 else "mp2-flat"
        change = ""
        if f.get("change") is not None:
            change = f'<small>較前日 {_signed(f["change"])} 口</small>'
        rows.append(
            '<div class="mp2-row">'
            f'<span class="mp2-k">外資台指期<small>{_md(f["day"])} 未平倉</small></span>'
            f'<span class="mp2-v"><b class="{cls}">{side} {abs(f["net"]):,} 口</b>{change}</span></div>')

    def chips(items):
        if not items:
            return '<span class="mp2-flat">—</span>'
        return "".join(
            f'<a class="mp2-chip" href="/web/stock-analysis?code={html.escape(code)}" data-app-nav="1">'
            f'{html.escape(name)} {_signed(points, 1)}</a>' for code, name, points in items)

    if pulse.get("lift") or pulse.get("drag"):
        rows.append(
            '<div class="mp2-row mp2-weights">'
            f'<span class="mp2-k">權值股<small>{html.escape(pulse.get("contrib_label") or "")}・估算</small></span>'
            f'<div class="mp2-chips"><div><em>拉抬</em>{chips(pulse.get("lift"))}</div>'
            f'<div><em>拖累</em>{chips(pulse.get("drag"))}</div></div></div>')
    fx = pulse.get("fx")
    if fx:
        hint = "台幣貶值" if fx["change"] > 0 else "台幣升值" if fx["change"] < 0 else "持平"
        rows.append(
            '<div class="mp2-row">'
            '<span class="mp2-k">美元兌台幣</span>'
            f'<span class="mp2-v"><b>{fx["rate"]:.3f}</b><small>{_signed(fx["change"], 3)}・{hint}</small></span></div>')
    return "".join(rows)


PULSE_CSS = """
#hv2 .mp2-sec{margin:0 0 12px;padding:14px 14px 6px;border-radius:var(--st-radius,16px);background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06))}
#hv2 .mp2-title{display:flex;justify-content:space-between;align-items:baseline;margin:0 0 4px}
#hv2 .mp2-title b{font-size:15px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mp2-title small{font-size:11px;color:var(--st-ink-faint,#94a3ae);font-weight:700}
#hv2 .mp2-row{display:grid;grid-template-columns:88px minmax(0,1fr);gap:10px;align-items:center;padding:10px 0;border-top:1px solid var(--st-sep,#eef2f5)}
#hv2 .mp2-title+.mp2-body .mp2-row:first-child{border-top:0}
#hv2 .mp2-k{display:flex;flex-direction:column;font-size:13px;font-weight:800;color:var(--st-ink-soft,#344054);line-height:1.3}
#hv2 .mp2-k small{font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-v{display:flex;flex-direction:column;align-items:flex-end;text-align:right;font-variant-numeric:tabular-nums}
#hv2 .mp2-v b{font-size:15px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mp2-v small{font-size:11.5px;font-weight:700;color:var(--st-ink-faint,#7b8795)}
#hv2 .mp2-nums{display:flex;justify-content:space-between;font-size:12.5px;font-weight:800;font-variant-numeric:tabular-nums}
#hv2 .mp2-bar{display:flex;height:6px;margin-top:6px;border-radius:6px;overflow:hidden;background:var(--st-soft,#eef2f6)}
#hv2 .mp2-bar i{display:block;height:100%}
#hv2 .mp2-bar .u{background:var(--st-up,#D93025)}#hv2 .mp2-bar .d{background:var(--st-down,#0B8F55)}#hv2 .mp2-bar .f{background:transparent}
#hv2 .mp2-weights{grid-template-columns:1fr;gap:7px}
#hv2 .mp2-weights .mp2-k{flex-direction:row;align-items:baseline;gap:8px}
#hv2 .mp2-chips{display:flex;flex-direction:column;gap:6px;min-width:0}
#hv2 .mp2-chips>div{display:flex;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;align-items:center;gap:5px}
#hv2 .mp2-chips em{flex:none;width:30px;font-style:normal;font-size:11px;font-weight:800;color:var(--st-ink-faint,#7b8795)}
#app-page-content #hv2 a.mp2-chip{padding:3px 8px!important;border-radius:999px!important;background:var(--st-soft,#f1f5f8)!important;color:var(--st-ink,#1d2939)!important;font-size:12.5px!important;line-height:1.5!important;font-weight:800;text-decoration:none;white-space:nowrap}
#hv2 .mp2-up{color:var(--st-up,#D93025)}#hv2 .mp2-down{color:var(--st-down,#0B8F55)}#hv2 .mp2-flat{color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-empty,#hv2 .mp2-loading{margin:6px 0 10px;color:var(--st-ink-faint,#94a3ae);font-size:12.5px}
"""


def placeholder_html():
    return (f'<style>{PULSE_CSS}</style>'
            '<section class="mp2-sec" aria-label="大盤多空" data-market-pulse>'
            '<div class="mp2-title"><b>大盤多空</b><small>公開資料</small></div>'
            '<div class="mp2-body" data-market-pulse-body><p class="mp2-loading">正在讀取大盤多空資料…</p></div>'
            '</section>')
