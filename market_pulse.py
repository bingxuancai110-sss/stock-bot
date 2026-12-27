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
import re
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
    rows, error = [], None
    for back in range(6):
        end = today - timedelta(days=back)
        if end.weekday() >= 5:
            continue
        resp = None
        for attempt in range(2):  # 期交所從新加坡常讀取逾時：給 45 秒、失敗再試一次
            try:
                resp = http.post("https://www.taifex.com.tw/cht/3/futContractsDateDown",
                                 data={"queryStartDate": (end - timedelta(days=95)).strftime("%Y/%m/%d"),
                                       "queryEndDate": end.strftime("%Y/%m/%d"), "commodityId": "TXF"},
                                 headers=_HEADERS, timeout=45)
                break
            except Exception:
                if attempt:
                    raise
        try:
            resp.raise_for_status()
        except Exception as exc:
            error = exc  # 平日休市（例如 12/25）結束日會回 HTTP 錯誤，改查前一天
            continue
        rows = parse_taifex_csv(resp.content.decode("big5", errors="ignore"))
        if rows:
            break
    if not rows:
        if error:
            raise error
        return None
    day, net = rows[-1]
    prev = rows[-2][1] if len(rows) >= 2 else None
    return {"day": day, "net": net, "change": (net - prev) if prev is not None else None,
            "series": rows[-60:]}


# ───────────── Yahoo：美元兌台幣 ─────────────

def fetch_usd_twd(http):
    resp = http.get("https://query1.finance.yahoo.com/v8/finance/chart/TWD=X",
                    params={"range": "3mo", "interval": "1d"}, headers=_HEADERS, timeout=8)
    resp.raise_for_status()
    result = (resp.json().get("chart") or {}).get("result") or []
    if not result:
        return None
    raw = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    stamps = result[0].get("timestamp") or [None] * len(raw)
    series = []
    for ts, close in zip(stamps, raw):
        if close is None:
            continue
        day = (datetime.utcfromtimestamp(ts) + timedelta(hours=8)).strftime("%Y/%m/%d") if ts else ""
        if series and series[-1][0] == day:
            series[-1] = (day, float(close))
        else:
            series.append((day, float(close)))
    if len(series) < 2:
        return None
    rate, prev = series[-1][1], series[-2][1]
    return {"rate": rate, "change": rate - prev, "pct": (rate / prev - 1) * 100 if prev else None,
            "series": series[-60:]}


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


def parse_mis_live(payload, today_key):
    """MIS getStockInfo 回應 → {code: {close, previous_close, time}}。

    z（最新成交價）在兩筆成交之間會是 "-"，這時改用 trade.z（最後一筆成交）。
    今天還沒成交過（開盤集合競價）的就略過，不拿昨收冒充。"""
    out = {}
    for row in (payload or {}).get("msgArray") or []:
        if not isinstance(row, dict) or str(row.get("d") or "") != today_key:
            continue
        code = str(row.get("c") or "").strip()
        prev = _num(row.get("y"))
        price = _num(row.get("z"))
        if price is None:
            price = _num((row.get("trade") or {}).get("z"))
        if not code or not prev or prev <= 0 or not price or price <= 0:
            continue
        out[code] = {"close": price, "previous_close": prev, "time": str(row.get("t") or "")}
    return out


_live_sticky = {"day": "", "quotes": {}}
LIVE_BATCH = 10          # MIS 一次要太多檔常常整批逾時，10 檔一批最穩
LIVE_STICKY_SECONDS = 600


def fetch_live_quotes(get, codes, today_key, deadline=14.0, clock=time.time):
    """分批抓權值股盤中報價，抓到的記起來（10 分鐘內有效），這次沒抓到的先用上次的。

    失敗回傳目前記得的（可能是空 dict，呼叫端會顯示重試中）。"""
    if _live_sticky["day"] != today_key:
        _live_sticky.update(day=today_key, quotes={})
    start = clock()
    for i in range(0, len(codes), LIVE_BATCH):
        batch = codes[i:i + LIVE_BATCH]
        symbols = "|".join(f"tse_{c}.tw_{today_key}" for c in batch)
        for attempt in range(2):
            if clock() - start > deadline:
                break
            try:
                payload = get(symbols)
                if str(payload.get("rtcode") or "0000") in ("0000", "0"):
                    for code, quote in parse_mis_live(payload, today_key).items():
                        _live_sticky["quotes"][code] = dict(quote, at=clock())
                    break
            except Exception:
                pass
    now = clock()
    return {c: q for c, q in _live_sticky["quotes"].items()
            if c in codes and now - q["at"] <= LIVE_STICKY_SECONDS}


def top_codes(close_rows, shares, top=TOP_WEIGHTS):
    caps = {code: row["close"] * shares[code] for code, row in (close_rows or {}).items()
            if row.get("market") == "上市" and code in (shares or {}) and row.get("close")}
    return sorted(caps, key=lambda c: -caps[c])[:top]


def build_pulse(board, futures, fx, contributions, contrib_label, asof="", in_session=False, taiex=None, cycle=None):
    ups = sorted((c for c in contributions if c[2] > 0), key=lambda c: -c[2])[:5]
    downs = sorted((c for c in contributions if c[2] < 0), key=lambda c: c[2])[:5]
    return {
        "breadth": {"day": board["day"], "up": board["up"], "down": board["down"],
                    "flat": max(0, board["count"] - board["up"] - board["down"])} if board else None,
        "futures": futures, "fx": fx,
        "lift": ups, "drag": downs, "contrib_label": contrib_label,
        "asof": asof, "in_session": in_session, "taiex": taiex, "cycle": cycle,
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


def trend_chart(series, fmt, label, invert_hint=""):
    """近期走勢折線：series=[(日期, 值)] 由舊到新。"""
    pts = [(d, v) for d, v in series or [] if v is not None]
    if len(pts) < 2:
        return '<p class="mp2-empty">歷史資料不足。</p>'
    vals = [v for _, v in pts]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.12 or abs(hi) * 0.01 or 1
    lo, hi = lo - pad, hi + pad
    W, H, L, R, T, B = 320, 150, 44, 8, 10, 22
    xs = [L + i * (W - L - R) / (len(pts) - 1) for i in range(len(pts))]
    ys = [T + (hi - v) / (hi - lo) * (H - T - B) for v in vals]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    area = f"{L},{H - B} {line} {xs[-1]:.1f},{H - B}"
    grid = "".join(
        f'<line x1="{L}" x2="{W - R}" y1="{T + f * (H - T - B):.1f}" y2="{T + f * (H - T - B):.1f}" class="g"/>'
        f'<text x="{L - 4}" y="{T + f * (H - T - B) + 3:.1f}" text-anchor="end">{html.escape(fmt(hi - f * (hi - lo)))}</text>'
        for f in (0, 0.5, 1))
    mid = len(pts) // 2
    xl = "".join(f'<text x="{xs[i]:.1f}" y="{H - 6}" text-anchor="{a}">{html.escape(_md(pts[i][0]))}</text>'
                 for i, a in ((0, "start"), (mid, "middle"), (len(pts) - 1, "end")))
    first, last = vals[0], vals[-1]
    hi_i, lo_i = vals.index(max(vals)), vals.index(min(vals))
    summary = (f'<div class="mp2-cs"><span>{html.escape(label)}</span>'
               f'<span>{len(pts)} 個交易日：{html.escape(fmt(first))} → <b>{html.escape(fmt(last))}</b></span>'
               f'<span>最高 {html.escape(fmt(vals[hi_i]))}（{html.escape(_md(pts[hi_i][0]))}）・'
               f'最低 {html.escape(fmt(vals[lo_i]))}（{html.escape(_md(pts[lo_i][0]))}）</span>'
               + (f'<span>{html.escape(invert_hint)}</span>' if invert_hint else "") + '</div>')
    return (f'<svg class="mp2-chart" viewBox="0 0 {W} {H}" role="img" aria-label="{html.escape(label)}">{grid}'
            f'<polygon points="{area}" class="a"/><polyline points="{line}" class="l"/>'
            f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="3.5" class="d"/>{xl}</svg>{summary}')


def _gauge(share):
    """市場廣度半圓儀表：share＝上漲家數 ÷ (上漲＋下跌)，0.5 置中。"""
    deg = -90 + 180 * max(0.0, min(1.0, share))
    tone = "偏多" if share >= 0.55 else "偏空" if share <= 0.45 else "多空拉鋸"
    cls = "mp2-up" if share >= 0.55 else "mp2-down" if share <= 0.45 else "mp2-flat"
    return ('<div class="mp2-gauge" aria-hidden="true">'
            '<svg viewBox="0 0 150 84" width="150" height="84">'
            '<defs><linearGradient id="mp2g" x1="0" x2="1"><stop offset="0" style="stop-color:var(--st-down,#0B8F55)"/>'
            '<stop offset=".5" stop-color="#d6dde4"/><stop offset="1" style="stop-color:var(--st-up,#D93025)"/></linearGradient></defs>'
            '<path d="M12 76 A63 63 0 0 1 138 76" fill="none" stroke="url(#mp2g)" stroke-width="12" stroke-linecap="round"/>'
            f'<g class="mp2-needle" style="--deg:{deg:.1f}deg"><line x1="75" y1="76" x2="75" y2="26" stroke-width="3" stroke-linecap="round"/></g>'
            '<circle class="mp2-hub" cx="75" cy="76" r="6"/></svg>'
            f'<b class="{cls}">{tone}</b><small>上漲家數佔比</small></div>')


def _index_line(taiex):
    """加權指數收在哪、漲跌多少；讀不到就不放。"""
    if not taiex or not taiex.get("close") or taiex.get("pct") in (None, ""):
        return ""
    sign = taiex.get("sign")
    cls, arrow = {"+": ("mp2-up", "▲"), "-": ("mp2-down", "▼")}.get(sign, ("", ""))
    day = re.sub(r"\D", "", str(taiex.get("date") or ""))
    when = f"<small>{int(day[4:6])}/{int(day[6:8])}</small>" if len(day) == 8 else ""
    return (f'<div class="mp2-index"><span>加權指數{when}</span><b>{html.escape(str(taiex["close"]))}</b>'
            f'<em class="{cls}">{arrow}{html.escape(str(taiex["pts"]))}（{html.escape(str(taiex["pct"]))}%）</em></div>')


def render(pulse):
    if not pulse or not any([pulse.get("breadth"), pulse.get("futures"), pulse.get("fx"),
                             pulse.get("lift"), pulse.get("drag")]):
        return '<p class="mp2-empty">公開資料暫時讀不到，稍後會自動再試。</p>'
    parts = []
    b = pulse.get("breadth")
    if pulse.get("in_session"):
        # 盤中只放權值股貢獻；仪表、家數、期貨、匯率等收盤資料齊全後再一起出現。
        b = None
        pulse = dict(pulse, futures=None, fx=None)
        if not (pulse.get("lift") or pulse.get("drag")):
            return '<p class="mp2-empty">盤中權值股行情暫時讀不到，稍後會自動再試。</p>'
    parts.append(_index_line(pulse.get("taiex")))
    if b:
        total = max(1, b["up"] + b["down"] + b["flat"])
        up_w, down_w = b["up"] / total * 100, b["down"] / total * 100
        share = b["up"] / max(1, b["up"] + b["down"])
        parts.append(
            '<div class="mp2-top">' + _gauge(share) +
            '<div class="mp2-breadth">'
            f'<div class="mp2-n"><span>上漲</span><b class="mp2-up" data-mp2-count="{b["up"]}">{b["up"]:,}</b></div>'
            f'<div class="mp2-bar" aria-hidden="true"><i class="u" style="width:{up_w:.1f}%"></i>'
            f'<i class="f" style="width:{100 - up_w - down_w:.1f}%"></i><i class="d" style="width:{down_w:.1f}%"></i></div>'
            f'<div class="mp2-n"><span>下跌</span><b class="mp2-down" data-mp2-count="{b["down"]}">{b["down"]:,}</b></div>'
            f'<p class="mp2-note">上漲 {b["up"]:,}・平 {b["flat"]:,}・下跌 {b["down"]:,}・{_md(b["day"])} 收盤</p>'
            '</div></div>')
    tiles, panels = [], []
    f = pulse.get("futures")
    if f:
        side = "淨多" if f["net"] > 0 else "淨空" if f["net"] < 0 else "持平"
        change = ""
        if f.get("change") is not None:
            change = f'<span class="mp2-s">較前日 {_signed(f["change"])} 口</span>'
        tiles.append(
            f'<label class="mp2-tile" for="mp2-ck-f"><span class="mp2-tk">外資台指期・{_md(f["day"])} 未平倉</span>'
            f'<b><small>{side}</small><span data-mp2-count="{abs(f["net"])}">{abs(f["net"]):,}</span> 口</b>{change}'
            '<span class="mp2-more">看近期走勢</span></label>')
        panels.append('<div class="mp2-panel mp2-pf">' + trend_chart(
            f.get("series"), lambda v: f"{v / 10000:+.1f}萬" if abs(v) >= 10000 else f"{v:+,.0f}",
            "外資台指期淨未平倉（口，負數＝淨空單）",
            "線往下＝空單變多、往上＝空單回補。期交所每個交易日約 15:00 公布。") + '</div>')
    fx = pulse.get("fx")
    if fx:
        hint = "台幣貶值" if fx["change"] > 0 else "台幣升值" if fx["change"] < 0 else "持平"
        tiles.append(
            '<label class="mp2-tile" for="mp2-ck-x"><span class="mp2-tk">美元兌台幣</span>'
            f'<b>{fx["rate"]:.3f}</b><span class="mp2-s">{_signed(fx["change"], 3)}・{hint}</span>'
            '<span class="mp2-more">看近期走勢</span></label>')
        panels.append('<div class="mp2-panel mp2-px">' + trend_chart(
            fx.get("series"), lambda v: f"{v:.2f}", "美元兌台幣匯率",
            "線往上＝台幣貶值、往下＝台幣升值。Yahoo 匯價，約 5 分鐘更新。") + '</div>')
    if tiles:
        parts.append('<div class="mp2-tw"><input type="checkbox" id="mp2-ck-f" class="mp2-ck" aria-label="外資台指期走勢">'
                     '<input type="checkbox" id="mp2-ck-x" class="mp2-ck" aria-label="匯率走勢">'
                     f'<div class="mp2-tiles">{"".join(tiles)}</div>{"".join(panels)}</div>')

    lift, drag = pulse.get("lift") or [], pulse.get("drag") or []
    if lift or drag:
        peak = max([abs(p) for _, _, p in lift + drag] or [1]) or 1

        def side(item, up):
            if not item:
                return '<span class="mp2-side"></span>'
            code, name, points = item
            width = max(6.0, abs(points) / peak * 100)
            label = f'{html.escape(name)} {_signed(points, 1)}'
            return (f'<span class="mp2-side{" r" if up else " l"}" data-code="{html.escape(code)}">'
                    + (f'<em>{label}</em><i style="--w:{width:.0f}%"></i>' if not up else f'<i style="--w:{width:.0f}%"></i><em>{label}</em>')
                    + '</span>')
        rows = []
        for i in range(max(len(lift), len(drag))):
            rows.append(f'<div class="mp2-wr" style="--i:{i}">{side(drag[i] if i < len(drag) else None, False)}'
                        f'{side(lift[i] if i < len(lift) else None, True)}</div>')
        parts.append(
            '<div class="mp2-weights">'
            f'<div class="mp2-wh"><b>權值股對指數貢獻</b><small>{html.escape(pulse.get("contrib_label") or "")}・點數估算</small></div>'
            '<div class="mp2-wl"><span>拖累</span><span>拉抬</span></div>'
            + "".join(rows) + '</div>')
    if pulse.get("cycle") and not pulse.get("in_session"):
        import business_cycle
        parts.append(business_cycle.render(pulse["cycle"]))
    if pulse.get("asof"):
        tail = "盤中每分鐘更新，收盤資料齊全後顯示完整大盤多空" if pulse.get("in_session") else "收盤後資料"
        parts.append(f'<p class="mp2-foot">資料時間 {html.escape(pulse["asof"])}・{tail}</p>')
    return "".join(parts)


PULSE_CSS = """
#hv2 .mp2-sec{margin:0 0 12px;padding:14px 14px 12px;border-radius:var(--st-radius,16px);background:var(--st-surface,#fff);box-shadow:var(--st-shadow,0 4px 16px rgba(20,40,60,.06))}
#hv2 .mp2-title{display:flex;justify-content:space-between;align-items:baseline;margin:0 0 8px}
#hv2 .mp2-title b{font-size:15px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mp2-title small{font-size:11px;color:var(--st-ink-faint,#94a3ae);font-weight:700}
#hv2 .mp2-index{display:flex;align-items:baseline;gap:8px;margin:0 0 12px;font-variant-numeric:tabular-nums}
#hv2 .mp2-index :is(span,b){white-space:nowrap}#hv2 .mp2-index span{font-size:13px;color:var(--st-ink-soft,#5d6d79)}#hv2 .mp2-index small{margin-left:5px;font-size:11.5px;color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-index b{margin-left:auto;font-size:18px;font-weight:700}#hv2 .mp2-index em{font-style:normal;font-size:13px;font-weight:600;white-space:nowrap}
#hv2 .mp2-top{display:grid;grid-template-columns:150px minmax(0,1fr);gap:14px;align-items:center}
#hv2 .mp2-gauge{display:flex;flex-direction:column;align-items:center}
#hv2 .mp2-gauge svg{display:block;overflow:visible}
#hv2 .mp2-needle{transform-origin:75px 76px;transform:rotate(var(--deg))}
#hv2 .mp2-needle line{stroke:var(--st-ink,#1d2939)}
#hv2 .mp2-hub{fill:var(--st-ink,#1d2939)}
#hv2 .mp2-gauge b{font-size:15px;font-weight:900;margin-top:2px}
#hv2 .mp2-gauge small{font-size:10.5px;font-weight:600;color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-n{display:flex;justify-content:space-between;align-items:baseline}
#hv2 .mp2-n span{font-size:12px;font-weight:700;color:var(--st-ink-faint,#8b9bab)}
#hv2 .mp2-n b{font-size:21px;font-weight:900;font-variant-numeric:tabular-nums}
#hv2 .mp2-bar{display:flex;height:8px;margin:6px 0;border-radius:6px;overflow:hidden;background:var(--st-soft,#eef2f6)}
#hv2 .mp2-bar i{display:block;height:100%}
#hv2 .mp2-bar .u{background:var(--st-up,#D93025);transform-origin:left}#hv2 .mp2-bar .d{background:var(--st-down,#0B8F55);transform-origin:right}#hv2 .mp2-bar .f{background:transparent}
#hv2 .mp2-note{margin:4px 0 0;font-size:10.5px;font-weight:600;color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-tiles{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:12px}
#hv2 .mp2-tile{display:flex;flex-direction:column;padding:9px 11px;border-radius:12px;background:var(--st-soft,#f3f6f9);min-width:0}
#hv2 .mp2-tk{font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#8b9bab);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#hv2 .mp2-tile b{font-size:18px;font-weight:900;color:var(--st-ink,#1d2939);font-variant-numeric:tabular-nums;margin-top:1px}
#hv2 .mp2-tile b small{font-size:12px;font-weight:700;color:var(--st-ink-soft,#4d6074);margin-right:3px}
#hv2 .mp2-s{font-size:11px;font-weight:700;color:var(--st-ink-faint,#7b8795)}
#hv2 .mp2-weights{margin-top:12px}
#hv2 .mp2-wh{display:flex;justify-content:space-between;align-items:baseline;margin:0 0 2px}
#hv2 .mp2-wh b{font-size:13px;font-weight:900;color:var(--st-ink,#1d2939)}
#hv2 .mp2-wh small{font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-wl{display:grid;grid-template-columns:1fr 1fr;font-size:10.5px;font-weight:700;color:var(--st-ink-faint,#94a3ae);margin:0 0 2px}
#hv2 .mp2-wl span:first-child{text-align:right;padding-right:8px}#hv2 .mp2-wl span:last-child{padding-left:8px}
#hv2 .mp2-wr{display:grid;grid-template-columns:1fr 1fr;height:26px}
#hv2 .mp2-side{display:flex;align-items:center;gap:6px;min-width:0;color:var(--st-ink,#1d2939);padding:0;overflow:hidden}
#hv2 .mp2-side.l{justify-content:flex-end;padding-right:6px!important;border-right:1px solid var(--st-sep,#e3e9ef)}
#hv2 .mp2-side.r{padding-left:6px!important}
#hv2 .mp2-wr>.mp2-side:first-child{border-right:1px solid var(--st-sep,#e3e9ef)}
#hv2 .mp2-side em{flex:none}
#hv2 .mp2-side i{flex:0 1 auto}
#hv2 .mp2-tw{position:relative}
#hv2 .mp2-ck{position:absolute!important;width:1px!important;height:1px!important;opacity:0;pointer-events:none;margin:0}
#hv2 label.mp2-tile{cursor:pointer;-webkit-tap-highlight-color:transparent;border:1.5px solid transparent}
#hv2 .mp2-more{font-size:10.5px;font-weight:800;color:var(--st-accent,#2f6fdb);margin-top:3px}
#hv2 .mp2-more::after{content:" ▾"}
#hv2 #mp2-ck-f:checked~.mp2-tiles label[for=mp2-ck-f],#hv2 #mp2-ck-x:checked~.mp2-tiles label[for=mp2-ck-x]{border-color:var(--st-accent,#2f6fdb)}
#hv2 #mp2-ck-f:checked~.mp2-tiles label[for=mp2-ck-f] .mp2-more::after,#hv2 #mp2-ck-x:checked~.mp2-tiles label[for=mp2-ck-x] .mp2-more::after{content:" ▴"}
#hv2 .mp2-panel{display:none;margin-top:8px;padding:10px 10px 8px;border-radius:12px;background:var(--st-soft,#f3f6f9)}
#hv2 #mp2-ck-f:checked~.mp2-pf,#hv2 #mp2-ck-x:checked~.mp2-px{display:block;animation:mp2-rise .28s cubic-bezier(.22,.8,.26,1) both}
#hv2 .mp2-chart{display:block;width:100%;height:auto}
#hv2 .mp2-chart text{font-size:9.5px;font-weight:700;fill:var(--st-ink-faint,#8b9bab)}
#hv2 .mp2-chart .g{stroke:var(--st-sep,#dfe6ec);stroke-width:1;stroke-dasharray:3 3}
#hv2 .mp2-chart .a{fill:var(--st-accent,#2f6fdb);opacity:.1}
#hv2 .mp2-chart .l{fill:none;stroke:var(--st-accent,#2f6fdb);stroke-width:2;stroke-linejoin:round}
#hv2 .mp2-chart .d{fill:var(--st-accent,#2f6fdb)}
#hv2 .mp2-cs{display:flex;flex-direction:column;gap:1px;margin-top:4px;font-size:11px;font-weight:600;color:var(--st-ink-soft,#4d6074)}
#hv2 .mp2-cs span:first-child{font-weight:800;color:var(--st-ink,#1d2939)}
#hv2 .mp2-cs span:last-child{color:var(--st-ink-faint,#8b9bab)}
#hv2 .mp2-side em{font-style:normal;font-size:12px;font-weight:800;white-space:nowrap}
#hv2 .mp2-side i{display:block;height:11px;border-radius:3px;width:calc(var(--w) * .45);min-width:5px}
#hv2 .mp2-side.l i{background:var(--st-down,#0B8F55);transform-origin:right}
#hv2 .mp2-side.r i{background:var(--st-up,#D93025);transform-origin:left}
#hv2 .mp2-up{color:var(--st-up,#D93025)}#hv2 .mp2-down{color:var(--st-down,#0B8F55)}#hv2 .mp2-flat{color:var(--st-ink-faint,#94a3ae)}
#hv2 .mp2-empty,#hv2 .mp2-loading{margin:6px 0 10px;color:var(--st-ink-faint,#94a3ae);font-size:12.5px}
#hv2 .mp2-loading{min-height:180px}
#hv2 .mp2-play .mp2-needle{animation:mp2-needle .95s cubic-bezier(.2,1.2,.35,1) .15s both}
#hv2 .mp2-play .mp2-bar .u,#hv2 .mp2-play .mp2-bar .d{animation:mp2-grow .7s ease .3s both}
#hv2 .mp2-play .mp2-tile{animation:mp2-rise .42s cubic-bezier(.22,.8,.26,1) both}
#hv2 .mp2-play .mp2-tile:nth-child(1){animation-delay:.45s}#hv2 .mp2-play .mp2-tile:nth-child(2){animation-delay:.55s}
#hv2 .mp2-play .mp2-side i{animation:mp2-grow .42s cubic-bezier(.22,.8,.26,1) both;animation-delay:calc(.65s + var(--i) * 80ms)}
#hv2 .mp2-wr{--i:0}
@keyframes mp2-needle{from{transform:rotate(-90deg)}to{transform:rotate(var(--deg))}}
@keyframes mp2-grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}
#hv2 .mp2-foot{margin:10px 2px 0;font-size:11px;font-weight:700;color:var(--st-ink-soft,#6b7c8d);text-align:right}
@keyframes mp2-rise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@media(prefers-reduced-motion:reduce){#hv2 .mp2-play *{animation:none!important}}
@media(max-width:360px){#hv2 .mp2-top{grid-template-columns:124px minmax(0,1fr);gap:10px}#hv2 .mp2-gauge svg{width:124px;height:70px}}
"""


def _all_css():
    import business_cycle
    return PULSE_CSS + business_cycle.CSS


def placeholder_html(body=None, built_at=None):
    """body 有值＝伺服器已備好內容，直接嵌入（不再顯示讀取中）。"""
    if body:
        inner, attrs = body, ' data-mp2-loaded="1" data-mp2-inline="1"' + (f' data-mp2-at="{int(built_at)}"' if built_at else "")
    else:
        inner, attrs = '<p class="mp2-loading">正在讀取大盤多空資料…</p>', ""
    return (f'<style>{_all_css()}</style>'
            f'<section class="mp2-sec" aria-label="大盤多空" data-market-pulse{attrs}>'
            '<div class="mp2-title"><b>大盤多空</b><small>公開資料</small></div>'
            f'<div class="mp2-body" data-market-pulse-body>{inner}</div>'
            '</section>')
