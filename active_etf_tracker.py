"""Public active ETF disclosures. Keep quote dates and issuer disclosure dates separate."""
from datetime import date, datetime, timedelta
from html import escape, unescape
from math import isfinite
import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode

import requests

CATALOG = "https://openapi.twse.com.tw/v1/opendata/t187ap47_L"
TWSE_QUOTES = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TWSE_DATED_QUOTES = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
TPEX_QUOTES = "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc"
NAV = "https://mis.twse.com.tw/stock/data/all_etf.txt"
UNION = "https://www.ezmoney.com.tw/ETF/Fund/Info?"
UNION_INDEX = "https://www.ezmoney.com.tw/ETF/Transaction/RiskDisclosure?actionName=Estimate"
KEY = "active_etf_dashboard_v1"
ACTIVE_CODE = re.compile(r"00\d{3}[AD]$")
LOCK = Lock()
CACHE = {"at": -1e6, "data": {}}
ISSUER_CACHE = {}
ISSUER_IN_FLIGHT = set()
ISSUER_RETRY_SECONDS = 540
HOLDINGS_HISTORY_LIMIT = 25
COLORS = ("#087d85", "#356ea6", "#ae5934", "#7265a0", "#557687", "#63737d")


def number(raw):
    try:
        val = float(str(raw).replace(",", "").replace("%", "").strip())
        return val if isfinite(val) else None
    except (TypeError, ValueError):
        return None


def day_text(value):
    value = str(value or "").strip()
    try:
        if len(value) == 7 and value.isdigit():
            return date(int(value[:3]) + 1911, int(value[3:5]), int(value[5:])).isoformat()
        if len(value) == 8 and value.isdigit():
            return date(int(value[:4]), int(value[4:6]), int(value[6:])).isoformat()
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def fetch(url, **params):
    response = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
    response.raise_for_status()
    return response


def get_source(loader, fallback, label):
    try:
        return loader()
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(f"主動 ETF {label} 暫未更新：{type(exc).__name__}", flush=True)
        return fallback


def read_catalog(today):
    result = {}
    for row in fetch(CATALOG).json():
        code = str(row.get("基金代號") or "").strip()
        listed = day_text(row.get("上市日期"))
        kind = str(row.get("基金類型") or "")
        if not ACTIVE_CODE.fullmatch(code) or "主動式" not in kind or not listed or listed > today:
            continue
        result[code] = {"code": code, "name": row.get("基金簡稱") or code, "market": "上市",
                        "kind": "債券" if code.endswith("D") else "海外股票" if "國外" in kind
                        or row.get("是否包含國外成分股") == "是" else "台股",
                        "listed": listed, "manager": row.get("基金經理人")}
    return result


def quote_row(code, name, close, change, volume, turnover, day, market):
    close, change = number(close), number(change)
    if not day or close is None or close <= 0:
        return None
    previous = close - change if change is not None else None
    pct = change / previous * 100 if previous and previous > 0 else None
    return {"code": code, "name": name or code, "close": close, "change": change,
            "pct": pct, "volume": number(volume), "turnover": number(turnover),
            "day": day, "market": market}


def read_twse_quotes():
    result = {}
    for row in fetch(TWSE_QUOTES).json():
        code = str(row.get("Code") or "").strip()
        if ACTIVE_CODE.fullmatch(code):
            item = quote_row(code, row.get("Name"), row.get("ClosingPrice"), row.get("Change"),
                             row.get("TradeVolume"), row.get("TradeValue"), day_text(row.get("Date")), "上市")
            if item:
                result[code] = item
    return result


def read_twse_dated_quotes(day):
    payload = fetch(TWSE_DATED_QUOTES, date=day.replace("-", ""), type="ALLBUT0999", response="json").json()
    if day_text(payload.get("date")) != day:
        return {}
    result = {}
    columns = ("證券代號", "證券名稱", "收盤價", "漲跌價差", "成交股數", "成交金額", "漲跌(+/-)")
    for table in payload.get("tables", []):
        fields = [str(field).strip() for field in table.get("fields", [])]
        if not set(columns).issubset(fields):
            continue
        offsets = [fields.index(field) for field in columns]
        for row in table.get("data", []):
            if len(row) <= max(offsets):
                continue
            code, name, close, change, volume, turnover, sign = (row[i] for i in offsets)
            code = str(code).strip()
            if not ACTIVE_CODE.fullmatch(code):
                continue
            change = number(change)
            if change is not None and re.sub(r"<[^>]*>", "", str(sign)).strip() == "-":
                change = -abs(change)
            item = quote_row(code, name, close, change, volume, turnover, day, "上市")
            if item:
                result[code] = item
    return result


def saved_market_quotes(read_snapshot, market, day):
    snapshot = (read_snapshot("official_daily_close_quotes:" + market) or {}).get("payload") or {}
    if day_text(snapshot.get("day")) != day or snapshot.get("market_complete") is not True:
        return {}
    rows = {}
    for code, quote in (snapshot.get("quotes") or {}).items():
        if (not ACTIVE_CODE.fullmatch(code) or quote.get("close_is_final") is not True
                or day_text(quote.get("close_date")) != day):
            continue
        close, previous = number(quote.get("close")), number(quote.get("previous_close"))
        change = close - previous if close is not None and previous and previous > 0 else None
        item = quote_row(code, None, close, change, quote.get("volume"), quote.get("turnover"),
                         day, "上市" if market == "twse" else "上櫃")
        if item:
            rows[code] = item
    return rows


def read_tpex_quotes(day):
    payload = fetch(TPEX_QUOTES, **{"date": day.replace("-", "/"), "id": "", "response": "json",
                                  "type": "EW", "order": "0", "sort": "asc"}).json()
    if day_text(payload.get("date")) != day:
        return {}
    result = {}
    columns = ("代號", "名稱", "收盤", "漲跌", "成交股數", "成交金額(元)")
    for table in payload.get("tables", []):
        fields = [str(field).strip() for field in table.get("fields", [])]
        if not set(columns).issubset(fields):
            continue
        offsets = [fields.index(field) for field in columns]
        for row in table.get("data", []):
            if len(row) <= max(offsets):
                continue
            values = [row[i] for i in offsets]
            values[0] = str(values[0]).strip()
            if ACTIVE_CODE.fullmatch(values[0]):
                item = quote_row(*values, day, "上櫃")
                if item:
                    result[values[0]] = item
    return result


def read_nav(now):
    result = {}
    for group in fetch(NAV).json().get("a1", []):
        for item in group.get("msgArray", []):
            code = str(item.get("a") or "").strip()
            day = day_text(item.get("i"))
            stamp = str(item.get("j") or "")
            nav, units = number(item.get("f")), number(item.get("c"))
            if (not ACTIVE_CODE.fullmatch(code) or not day or not nav or nav <= 0
                    or day > now.date().isoformat() or stamp < "15:30"):
                continue
            previous = result.get(code, {})
            if (day, stamp) >= (previous.get("day", ""), previous.get("time", "")):
                result[code] = {"day": day, "time": stamp, "nav": nav,
                                "units": units, "units_change": number(item.get("d")),
                                "size": units * nav if units is not None and units > 0 else None}
    return result


def save_points(history, items, limit):
    for code, item in items.items():
        points = {x["day"]: x for x in history.get(code, [])}
        points[item["day"]] = item
        history[code] = [points[day] for day in sorted(points)[-limit:]]


def refresh_dashboard(now, read_snapshot, write_snapshot, target_day=None):
    old = (read_snapshot(KEY) or {}).get("payload") or {}
    catalog = get_source(lambda: read_catalog(now.date().isoformat()), {}, "基金主檔")
    twse = {}
    if target_day:
        twse = get_source(lambda: saved_market_quotes(read_snapshot, "twse", target_day), {}, "上市收盤快照")
        if not twse:
            twse = get_source(lambda: read_twse_dated_quotes(target_day), {}, "上市指定日收盤")
    if not twse:
        twse = get_source(read_twse_quotes, {}, "上市收盤")
    nav = get_source(lambda: read_nav(now), {}, "淨值")
    close_day = max((row["day"] for row in twse.values()), default="")
    close_day = max(close_day, old.get("close_day") or "")
    quotes = twse
    otc_day = target_day or close_day
    if otc_day:
        otc = get_source(lambda: saved_market_quotes(read_snapshot, "tpex", otc_day), {}, "上櫃收盤快照")
        quotes.update(otc or get_source(lambda: read_tpex_quotes(otc_day), {}, "上櫃收盤"))
    products = dict(old.get("products", {}))
    if catalog:
        products = {code: p for code, p in products.items() if p["market"] != "上市"}
    products.update(catalog)
    old_quotes = old.get("quotes", {})
    latest = {code: q for code, q in old_quotes.items() if code in products}
    for code, row in quotes.items():
        if code not in products:
            products[code] = {k: row[k] for k in ("code", "name", "market")}
            products[code]["kind"] = "債券" if code.endswith("D") else "未分類"
        if row["day"] >= latest.get(code, {}).get("day", ""):
            latest[code] = row
    close_day = max((row["day"] for row in latest.values()), default="")
    history = dict(old.get("history", {}))
    paired = {}
    for code, values in nav.items():
        quote = latest.get(code)
        if quote and quote["day"] == values["day"]:
            paired[code] = dict(values, close=quote["close"],
                                premium=(quote["close"] / values["nav"] - 1) * 100)
    save_points(history, paired, 90)
    result = {"products": products, "quotes": latest, "history": history,
              "close_day": close_day, "catalog_day": now.date().isoformat() if catalog else old.get("catalog_day")}
    if products and result != old:
        saved = write_snapshot(KEY, result, data_date=close_day or now.date(),
                               source_meta={"catalog": CATALOG, "quotes": [TWSE_DATED_QUOTES, TWSE_QUOTES, TPEX_QUOTES], "nav": NAV})
        if saved and close_day:
            count = sum(q["day"] == close_day for q in latest.values())
            print(f"主動 ETF 行情快照 {close_day} 有效 {count}/{len(products)} 檔", flush=True)
    return result


def dashboard(now, read_snapshot, write_snapshot, refresh=False, target_day=None):
    # Serialize public source fetches and reuse one batch across users.
    with LOCK:
        if not CACHE["data"]:
            CACHE["data"] = (read_snapshot(KEY) or {}).get("payload") or {}
        if not refresh:
            return CACHE["data"]
        data = CACHE["data"]
        quotes = data.get("quotes") or {}
        stale_close = bool(target_day and (
            (data.get("close_day") or "") < target_day
            or any((quotes.get(code, {}).get("day") or "") < target_day
                   for code in data.get("products", {}))))
        interval = 300 if stale_close else 7200 if data.get("products") else 180
        if monotonic() - CACHE["at"] < interval:
            return CACHE["data"]
        CACHE["at"] = monotonic()
        CACHE["data"] = refresh_dashboard(now, read_snapshot, write_snapshot, target_day)
        return CACHE["data"]


def union_links():
    markup = fetch(UNION_INDEX).text
    links = {}
    for match in re.finditer(r'<a\s+title="(00\d{3}[AD])[^"]*"\s+href="/ETF/Fund/Info\?fundCode=([A-Za-z0-9]+)"', markup):
        links[match[1]] = UNION + urlencode({"fundCode": match[2]})
    return links


def union_holdings(url, today):
    markup = fetch(url).text
    match = re.search(r'<div id="DataAsset" data-content="([^"]+)"', markup)
    if not match:
        return None
    data = json.loads(unescape(match[1]))
    from etf_issuer_holdings import normalize

    sections = {item.get("AssetCode"): item for item in data if item.get("Details")}
    bond = "ST" not in sections and "BD" in sections
    assets = sections.get("BD" if bond else "ST", {}).get("Details") or []
    dates = {day_text(row.get("TranDate")) for row in assets}
    if len(dates) != 1:
        return None
    day = dates.pop()
    if not day or day > today:
        return None
    assets_value = next((item.get("Value") for item in data if item.get("AssetCode") == "NAV"
                         and item.get("MoneyType") == "NTD" and day_text(item.get("EditDate")) == day), None)
    return normalize(url, day, ((r.get("DetailCode"), r.get("DetailName"), r.get("Share"), r.get("NavRate"))
                                for r in assets), assets_value, unit="face_value" if bond else "shares")


def holdings_due(code):
    with LOCK:
        return (code not in ISSUER_IN_FLIGHT
                and monotonic() - ISSUER_CACHE.get(code, -1e6) >= ISSUER_RETRY_SECONDS)


def fetch_holdings(code, now, read_snapshot, write_snapshot, refresh=False, links=None, name="", target_day=None):
    from etf_issuer_holdings import fetch_issuer, has_reader, issuer_for

    key = f"active_etf_holdings:{code}"
    old = (read_snapshot(key) or {}).get("payload") or {}
    history = [item for item in old.get("history", [])
               if "unit" in item or code in {"00981A", "00403A"}]
    if (not refresh or (name and not has_reader(name))
            or (target_day and history and history[-1]["day"] >= target_day)):
        return history
    with LOCK:
        if (code in ISSUER_IN_FLIGHT or
                monotonic() - ISSUER_CACHE.get(code, -1e6) < ISSUER_RETRY_SECONDS):
            return history
        ISSUER_IN_FLIGHT.add(code)
        ISSUER_CACHE[code] = monotonic()

    try:
        if not name or issuer_for(name) == "統一":
            links = links if links is not None else get_source(union_links, {}, "統一投信商品清單")
            current = (get_source(lambda: union_holdings(links[code], now.date().isoformat()), None, code)
                       if code in links else None)
        else:
            current = get_source(lambda: fetch_issuer(code, name, now.date()), None, code)
        if not current or current["day"] > now.date().isoformat():
            return history

        updated = {item["day"]: item for item in history}
        updated[current["day"]] = current
        saved = [updated[day] for day in sorted(updated)[-HOLDINGS_HISTORY_LIMIT:]]
        if saved != old.get("history") and write_snapshot(
            key, {"history": saved}, data_date=saved[-1]["day"],
            source_meta={"url": saved[-1]["source"]}
        ) is False:
            return history
        return saved
    finally:
        with LOCK:
            ISSUER_IN_FLIGHT.discard(code)


def holding_changes(previous, current):
    before, after = previous["rows"], current["rows"]
    rows = []
    for code in before.keys() | after.keys():
        old, new = before.get(code, {}), after.get(code, {})
        old_shares, new_shares = old.get("shares", 0), new.get("shares", 0)
        if old_shares == new_shares:
            continue
        status = "新增" if not old_shares else "移除" if not new_shares else "加碼" if new_shares > old_shares else "減碼"
        rows.append({"code": code, "display_code": (new or old).get("display_code", code), "name": (new or old)["name"], "status": status,
                     "delta": new_shares - old_shares,
                     "pct": (new_shares / old_shares - 1) * 100 if old_shares else None,
                     "weight": new.get("weight", 0), "weight_diff": new.get("weight", 0) - old.get("weight", 0)})
    return sorted(rows, key=lambda row: (("新增", "加碼", "減碼", "移除").index(row["status"]),
                                        -abs(row["weight_diff"]), row["code"]))


def e(value):
    return escape(str(value if value is not None else ""), quote=True)


def format_value(value, digits=2):
    return "—" if value is None else f"{value:,.{digits}f}"


def money(value):
    return "—" if value is None else f"{value / 100_000_000:,.2f} 億" if abs(value) >= 100_000_000 else f"{value:,.0f} 元"


def signed(value, suffix="%"):
    if value is None:
        return "—"
    cls = "up" if value > 0 else "down" if value < 0 else "flat"
    return f'<span class="{cls}">{value:+,.2f}{suffix}</span>'


def url(code=None, *, tab=None, holding=None):
    params = {"code": code} if code else {}
    if code and tab:
        params["tab"] = tab
    if code and holding:
        params["holding"] = holding
    return "/web/active-etf" + ("?" + urlencode(params) if params else "")


def render_loading(code):
    return f'<section class="active-etf" data-active-etf-wait data-etf-code="{e(code)}"><p role="status">正在讀取官方 ETF 資料…</p><a data-app-nav="1" href="{url(code)}">重新讀取</a></section>'


def render_list(data, expected_day=None, *, disclosures=None, holdings_day=None, previous_day=None):
    items = []
    quotes = data.get("quotes") or {}
    products = data.get("products") or {}
    history = data.get("history") or {}
    close_day = data.get("close_day")
    disclosures = disclosures or {}
    order = sorted(products, key=lambda code: (-(quotes.get(code, {}).get("turnover") or 0), code))
    for code in order:
        p, q = products[code], quotes.get(code, {})
        n = next((x for x in reversed(history.get(code, [])) if x["day"] == q.get("day")), {})
        name = p.get("name", code)
        meta = [p.get("market"), p.get("kind")]
        if not q.get("day"):
            meta.append("行情待更新")
        elif q["day"] != close_day:
            meta.append(q["day"])
        sort_keys = " ".join(f'data-etf-{key}="{e(value)}"' for key, value in
                             {"price": q.get("close"), "change": q.get("pct"), "turnover": q.get("turnover"),
                              "volume": q.get("volume"), "premium": n.get("premium")}.items())
        shares = q.get("volume")
        lots = format_value(shares / 1000 if shares is not None else None, 1)
        audit = disclosures.get(code, {})
        items.append(
            f'<li data-etf-row data-etf-kind="{e(p.get("kind"))}" {sort_keys}>'
            f'<a data-app-nav="1" class="etf-market-row" href="{url(code)}">'
            '<div class="etf-market-main"><div class="etf-market-name" data-etf-name>'
            f'<div><span class="etf-ticker">{e(code)}</span><small>{e(" · ".join(filter(None, meta)))}</small></div>'
            f'<strong>{e(name)}</strong></div>'
            f'<div class="etf-market-price"><strong>{format_value(q.get("close"))}</strong>'
            f'<span>{signed(q.get("pct"))}</span></div><span class="etf-market-chevron" aria-hidden="true">›</span></div>'
            '<div class="etf-market-stats">'
            f'<div><small>成交量（張）</small><b>{lots}</b></div>'
            f'<div><small>成交金額</small><b>{money(q.get("turnover"))}</b></div>'
            f'<div><small>折溢價</small><b>{signed(n.get("premium"))}</b></div></div></a>'
            f'{render_disclosure(audit, holdings_day, previous_day)}</li>'
        )

    latest_changes = [row["pct"] for row in quotes.values()
                      if row.get("day") == close_day and row.get("pct") is not None]
    up = sum(change > 0 for change in latest_changes)
    down = sum(change < 0 for change in latest_changes)
    buttons = "".join(f'<option value="{key}">{label}</option>' for key, label in
                      (("turnover", "成交金額"), ("volume", "成交張數"), ("price", "收盤價"),
                       ("change", "漲跌幅"), ("premium", "折溢價")))
    market_date = f'<time datetime="{e(close_day)}">{e(close_day)} 收盤</time>' if close_day else '<span>收盤日期待更新</span>'
    pending = ""
    if expected_day and (close_day or "") < expected_day:
        pending = f'<p class="active-etf-empty">{e(expected_day)} 收盤資料更新中，以下為最近可用行情。</p>'
    elif close_day:
        coverage = sum(q.get("day") == close_day for q in quotes.values())
        if coverage < len(products):
            pending = f'<p class="active-etf-empty">本日行情已更新 {coverage}/{len(products)} 檔，其餘顯示各自的行情日期。</p>'
    ranked = report_entries(products, disclosures)
    daily = ""
    if ranked:
        names = "、".join(products[code]["name"] for code, _ in ranked[:2])
        if len(ranked) > 2:
            names += f"等 {len(ranked)} 檔"
        daily = ('<a class="etf-market-summary etf-report-entry" data-app-nav="1" '
                 'href="/web/active-etf?view=reports"><span><strong>最新操作日報</strong>'
                 f'<small>{e(names)}</small></span>'
                 f'<span class="etf-report-entry-count">{len(ranked)} 檔 ›</span></a>')
    return f'''<section class="active-etf active-etf-market">
    <div class="etf-market-summary">
      <div class="etf-market-heading"><h2>主動 ETF 行情</h2>{market_date}</div>
      <div class="etf-market-breadth">{metric("掛牌商品", str(len(products)))}
        {metric("上漲", f'<span class="up">{up}</span>')}{metric("下跌", f'<span class="down">{down}</span>')}</div>
    </div>
    {pending}{daily}<div class="etf-market-tools">
      <label class="etf-market-search"><span class="etf-sr">搜尋主動 ETF</span><input type="search"
        placeholder="搜尋代號或基金名稱" data-etf-search></label>
      <div class="etf-market-filters">
        <label><span class="etf-sr">分類</span><select data-etf-filter><option value="">全部分類</option><option>台股</option>
        <option>海外股票</option><option>債券</option><option>未分類</option></select></label>
        <label><span class="etf-sr">排序欄位</span><select data-etf-sort>{buttons}</select></label>
        <button type="button" data-etf-direction aria-pressed="false">高到低</button>
      </div>
    </div>
    <p class="active-etf-empty" data-etf-empty hidden>沒有符合條件的 ETF。</p>
    <ul class="etf-market-list" aria-label="主動 ETF 行情清單">{"".join(items)}</ul>
    <footer>資料來源：<a href="https://www.twse.com.tw/zh/products/securities/etf/products/active-list.html">證交所</a> ·
    <a href="https://www.tpex.org.tw/zh-tw/product/etf/product/active.html">櫃買中心</a></footer></section>'''


def report_entries(products, disclosures):
    return sorted(((code, audit["changes"]) for code, audit in disclosures.items()
                   if code in products and audit.get("changes") is not None),
                  key=lambda item: (-item[1], item[0]))


REPORT_TONES = {"新增": "new", "加碼": "increase", "減碼": "reduce", "移除": "exit"}


def report_badge(status):
    return f'<span class="etf-report-badge etf-report-{REPORT_TONES[status]}">{e(status)}</span>'


def holding_flow_prices(read_snapshot, day):
    prices = {}
    for market in ("twse", "tpex"):
        payload = ((read_snapshot("official_daily_close_quotes:" + market) or {}).get("payload") or {})
        if day_text(payload.get("day")) != day:
            continue
        for code, quote in (payload.get("quotes") or {}).items():
            if quote.get("close_is_final") is not True or day_text(quote.get("close_date")) != day:
                continue
            turnover, volume = number(quote.get("turnover")), number(quote.get("volume"))
            if turnover and volume and turnover > 0 and volume > 0:
                prices[code] = turnover / volume
    return prices


def flow_amount(delta, price):
    return "—" if price is None else signed(delta * price / 100_000_000, " 億")


def render_flows(products, disclosures, prices, day, previous, *, filters=None):
    filters = filters or {}
    fund = filters.get("fund", "")
    issuer = filters.get("issuer", "")
    query = filters.get("q", "").strip()[:60]
    mode = filters.get("sort", "net-in")
    modes = {
        "net-in": ("淨流入", lambda row: row["in"] - row["out"]),
        "net-out": ("淨流出", lambda row: row["out"] - row["in"]),
        "gross-in": ("總流入", lambda row: row["in"]),
        "gross-out": ("總流出", lambda row: row["out"]),
        "new": ("新建倉", lambda row: row["new"]),
        "consensus": ("同步加碼", lambda row: row["buyers"] if row["buyers"] >= 2 and not row["sellers"] else 0),
        "split": ("方向分歧", lambda row: row["buyers"] + row["sellers"] if row["buyers"] and row["sellers"] else 0),
        "all": ("全部異動", lambda row: len(row["changes"])),
    }
    if mode not in modes:
        mode = "net-in"
    from etf_issuer_holdings import issuer_for
    issuers = {code: issuer_for(item["name"]) or "" for code, item in products.items()}
    if fund not in products:
        fund = ""
    if issuer not in issuers.values():
        issuer = ""
    scope = {code: item for code, item in products.items()
             if (not fund or code == fund) and (not issuer or issuers[code] == issuer)}
    stocks = {}
    covered, missing = 0, 0
    for code, _ in report_entries(scope, disclosures):
        evidence = disclosures[code]
        current, prior = evidence.get("current_rows"), evidence.get("prior_rows")
        if not current or not prior or evidence.get("unit") != "shares":
            continue
        covered += 1
        for change in holding_changes({"rows": prior}, {"rows": current}):
            symbol = change["code"]
            if query.casefold() not in f'{symbol} {change["name"]}'.casefold():
                continue
            price = prices.get(symbol)
            delta = change["delta"]
            stock = stocks.setdefault(symbol, {"name": change["name"], "in": 0, "out": 0,
                                                "new": 0, "buyers": 0, "sellers": 0, "changes": []})
            stock["changes"].append((code, change))
            stock["buyers" if delta > 0 else "sellers"] += 1
            stock["new"] += change["status"] == "新增"
            if price is None:
                missing += 1
            elif delta > 0:
                stock["in"] += delta * price
            else:
                stock["out"] -= delta * price

    def options(values, selected):
        return "".join(f'<option value="{e(value)}"{" selected" if value == selected else ""}>{e(label)}</option>'
                       for value, label in values)

    inflow = sum(stock["in"] for stock in stocks.values())
    outflow = sum(stock["out"] for stock in stocks.values())
    has_valuations = any(symbol in prices for symbol in stocks)
    summary = "".join(metric(label, flow_amount(amount, 1) if has_valuations else "—")
                      for label, amount in (("流入估算", inflow), ("流出估算", -outflow), ("淨額估算", inflow - outflow)))
    score = modes[mode][1]
    ranked = sorted(stocks.items(), key=lambda item: (-score(item[1]), item[0]))
    rows = []
    for symbol, stock in ranked:
        if score(stock) <= 0:
            break
        price = prices.get(symbol)
        details = []
        for code, change in sorted(stock["changes"], key=lambda item: -abs(item[1]["delta"])):
            href = url(code, tab="holdings", holding=symbol)
            status, delta = change["status"], change["delta"]
            details.append(f'<tr><th scope="row"><a data-app-nav="1" href="{e(href)}">{e(products[code]["name"])} ›</a>'
                           f'<small>{e(code)}</small></th><td class="etf-status-cell etf-report-{REPORT_TONES[status]}">{report_badge(status)}</td>'
                           f'<td>{signed(delta / 1000, "")}</td><td>{flow_amount(delta, price)}</td>'
                           f'<td>{signed(change["weight_diff"], " 個百分點")}</td></tr>')
        gross_in, gross_out = stock["in"], stock["out"]
        amount = gross_in if mode == "gross-in" else -gross_out if mode == "gross-out" else gross_in - gross_out
        amount_label = "流入" if mode == "gross-in" else "流出" if mode == "gross-out" else "淨額"
        rows.append(
            '<details><summary class="etf-report-index-row">'
            f'<span class="etf-report-fund"><strong>{e(stock["name"])} <small>{e(symbol)}</small></strong>'
            f'<small>{stock["buyers"]} 檔增持 · {stock["sellers"]} 檔減持</small></span>'
            f'<span><small>{amount_label}</small> {flow_amount(amount, 1) if price else "缺價"}</span>'
            '<span class="etf-report-chevron" aria-hidden="true">›</span></summary>'
            f'<div class="etf-inline-report"><p class="etf-caption">流入 {flow_amount(gross_in, 1) if price else "—"}'
            f' · 流出 {flow_amount(-gross_out, 1) if price else "—"}</p>'
            f'{table(("主動 ETF", "異動", "增減張數", "金額估算", "權重變化"), details)}</div></details>'
        )
    fund_options = options([("", "全部 ETF")] + sorted((code, f'{code} {item["name"]}') for code, item in products.items()), fund)
    issuer_options = options([("", "全部投信")] + [(name, name) for name in sorted(set(issuers.values()) - {""})], issuer)
    sort_options = options([(key, value[0]) for key, value in modes.items()], mode)
    return ('<section class="active-etf etf-report-index etf-flows">'
            '<header class="etf-market-summary"><div class="etf-market-heading"><h2>個股資金流向</h2>'
            f'<time datetime="{e(day)}">{e(day)}</time></div>'
            f'<p class="etf-caption">{e(previous)} → {e(day)} · 已比對 {covered}／{len(scope)} 檔 ETF'
            f' · {missing} 筆異動缺均價</p></header>'
            '<form class="etf-flow-filters" action="/web/active-etf" method="get">'
            '<input type="hidden" name="view" value="flows">'
            f'<label>個股<input name="q" value="{e(query)}" placeholder="代號或名稱"></label>'
            f'<label>ETF<select name="fund">{fund_options}</select></label>'
            f'<label>投信<select name="issuer">{issuer_options}</select></label>'
            f'<label>排行<select name="sort">{sort_options}</select></label>'
            '<button type="submit">套用</button><a data-app-nav="1" href="/web/active-etf?view=flows">清除</a></form>'
            f'<div class="etf-flow-summary">{summary}</div>'
            f'<section class="etf-report-index-list"><h3>{e(modes[mode][0])} · {len(rows)} 檔</h3>'
            + ("".join(rows) or '<p class="etf-caption">沒有符合條件的持股異動。</p>') + '</section>'
            '<details class="etf-flow-method"><summary>估算與排行方式</summary>'
            '<p>金額以揭露股數差乘當日成交均價估算，缺價不列入金額排行。'
            '同步加碼指至少兩檔 ETF 增持，且沒有 ETF 減持。方向分歧指兩邊都有 ETF。'
            '持股變動可能包含申贖或公司行動。</p></details></section>')


def render_reports(products, disclosures, holdings_day, previous_day, prices=None):
    prices = prices or {}
    reports = report_entries(products, disclosures)
    rows = []
    for code, count in reports:
        evidence = disclosures[code]
        current, prior = evidence.get("current_rows"), evidence.get("prior_rows")
        scale = 1 if evidence.get("unit") == "face_value" else 1000
        changes = holding_changes({"rows": prior}, {"rows": current}) if prior and current else []
        lines = "".join(
            f'<tr><th scope="row">{e(row["name"])}<small>{e(row["display_code"])}</small></th>'
            f'<td class="etf-status-cell etf-report-{REPORT_TONES[row["status"]]}">{report_badge(row["status"])}</td><td>{signed(row["delta"] / scale, "")}</td>'
            f'<td>{flow_amount(row["delta"], prices.get(row["code"]) if scale == 1000 and products[code].get("kind") == "台股" else None)}</td>'
            f'<td>{format_value(row["weight"])}%</td></tr>'
            for row in changes
        )
        detail = (table(("標的", "狀態", "面額變化" if scale == 1 else "張數變化", "估算金額", "目前權重"), lines)
                  if lines else '<p class="etf-caption">兩期揭露持股無異動。</p>' if count == 0
                  else '<p class="etf-caption">請開啟完整日報查看異動。</p>')
        rows.append(
            '<div role="listitem"><details><summary class="etf-report-index-row">'
            f'<span class="etf-report-fund"><small>{e(code)}</small><strong>{e(products[code]["name"])}</strong></span>'
            f'<span class="etf-report-count">{f"{count} 筆異動" if count else "無異動"}</span>'
            '<span class="etf-report-chevron" aria-hidden="true">›</span></summary>'
            f'<div class="etf-inline-report">{detail}'
            f'<a data-app-nav="1" href="{e(url(code, tab="daily"))}">完整日報 ›</a></div></details></div>'
        )
    rows = "".join(rows)
    content = (f'<div class="etf-report-index-list" role="list" aria-label="可查看的操作日報">{rows}</div>'
               if rows else '<p class="active-etf-empty">這一期尚無可查看的操作日報。</p>')
    changed = sum(count > 0 for _, count in reports)
    return ('<section class="active-etf etf-report-index">'
            '<a class="active-etf-back" data-app-nav="1" href="/web/active-etf">‹ ETF 雷達</a>'
            '<header class="etf-market-summary"><div class="etf-market-heading"><h2>操作日報</h2>'
            f'<time datetime="{e(holdings_day)}">{e(holdings_day)}</time></div>'
            f'<p class="etf-caption">比較 {e(previous_day)} 揭露持股</p>'
            '<div class="etf-report-index-summary">'
            f'{metric("已出刊", f"{len(reports)}／{len(products)} 檔")}'
            f'{metric("有異動", f"{changed} 檔")}'
            '</div>'
            f'</header>{content}</section>')


def table(headers, rows):
    columns = "".join(f'<th scope="col">{e(label)}</th>' for label in headers)
    return f'<div class="active-etf-scroller"><table><thead><tr>{columns}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def metric(label, value):
    return f'<div><small>{e(label)}</small><b>{value}</b></div>'


def allocation(values, caption):
    positive = [(label, weight) for label, weight in values if weight > 0]
    first = sorted(positive, key=lambda x: -x[1])[:5]
    total = sum(weight for _, weight in positive)
    if not first or total > 105:
        return ""
    shown = sum(weight for _, weight in first)
    if shown < 100:
        first.append(("其他／未列示", 100 - shown))
    start, stops, legend = 0, [], []
    for i, (label, weight) in enumerate(first):
        end = min(100, start + weight)
        color = COLORS[i]
        stops.append(f"{color} {start:.3f}% {end:.3f}%")
        legend.append(f'<li><i style="background:{color}"></i><span>{e(label)}</span><b>{weight:.2f}%</b></li>')
        start = end
    return (f'<div class="etf-allocation"><div class="etf-ring" aria-hidden="true" '
            f'style="background:conic-gradient({",".join(stops)})"><span>{e(caption)}</span></div>'
            f'<ul class="etf-legend">{"".join(legend)}</ul></div>')


def chart(points):
    if len(points) < 2:
        return '<p class="etf-caption">至少兩筆同日收盤與淨值資料後可繪製走勢。</p>'
    all_values = [p[key] for p in points for key in ("close", "nav")]
    low, high = min(all_values), max(all_values)
    span = max(high - low, 0.01)
    spread = max(max(abs(p["premium"]) for p in points), .01)
    xs = [20 + i * 320 / (len(points) - 1) for i in range(len(points))]
    lines = "".join(
        f'<polyline fill="none" stroke="{color}" stroke-width="2.2" points="'
        + " ".join(f'{x:.1f},{105 - (p[key] - low) / span * 87:.1f}' for x, p in zip(xs, points))
        + '"/>'
        for key, color in (("close", "#244b65"), ("nav", "#bc663d"))
    )
    bars = "".join(
        f'<line x1="{x:.1f}" x2="{x:.1f}" y1="144" y2="{144 - p["premium"] / spread * 24:.1f}" '
        f'stroke="{"#c2413b" if p["premium"] >= 0 else "#168066"}" stroke-width="3"><title>{e(p["day"])} '
        f'{p["premium"]:+.2f}%</title></line>'
        for x, p in zip(xs, points)
    )
    return (f'<svg class="etf-nav-chart" viewBox="0 0 360 182" role="img" aria-label="收盤、淨值與折溢價走勢">'
            f'<path d="M20 105H340M20 144H340" stroke="#cbd7de" stroke-dasharray="4 4"/>'
            f'{lines}{bars}<text x="18" y="178" font-size="11">{e(points[0]["day"][5:])}</text>'
            f'<text x="342" y="178" font-size="11" text-anchor="end">{e(points[-1]["day"][5:])}</text></svg>'
            '<p class="etf-caption">藍線 收盤價 · 橙線 淨值 · 紅柱 溢價 · 綠柱 折價</p>')


def render_disclosure(audit, target_day, previous_day, *, opened=False):
    latest = audit.get("latest") or {}
    state = "可比對" if audit.get("changes") is not None else "待比對"
    lines = []
    for label, period, expected in (
        ("已存入的最新持股", latest, None),
        ("當期", audit.get("current"), target_day),
        ("上一交易日", audit.get("previous"), previous_day),
    ):
        if not period:
            lines.append(f'<li>{label}：{e(expected or "")} 尚未存入</li>')
            continue
        source = period.get("source") or ""
        link = (f'<a href="{e(source)}" rel="noopener noreferrer">投信原始來源 ↗</a>'
                if source.startswith("https://") else f'<small>{e(source or "來源未記錄")}</small>')
        lines.append(f'<li>{label}：{e(period["day"])} · {e(period["count"])} 筆 · {link}</li>')
    latest_label = f'{e(latest["day"])} · {e(latest["count"])} 筆' if latest else "尚無"
    return (f'<details class="etf-disclosure"{" open" if opened else ""}><summary>已存持股 '
            f'{latest_label} · {state}</summary><ul>{"".join(lines)}</ul></details>')


def render_holding_history(fund, symbol, holdings, predecessors, closes):
    snapshots = sorted((s for s in holdings if s.get("unit", "shares") == "shares"
                        and s.get("source") and s.get("rows")), key=lambda s: s["day"])
    item = next((s["rows"][symbol] for s in reversed(snapshots) if symbol in s["rows"]), None)
    if not item:
        return '<p class="etf-caption">目前沒有這檔股票的持股揭露紀錄。</p>'
    first = next(i for i, s in enumerate(snapshots) if symbol in s["rows"])
    snapshots = snapshots[max(0, first - 1):]
    predecessors, closes = predecessors or {}, closes or {}
    points, events = [], []
    last_day, last_shares = None, None
    for snapshot in snapshots:
        day = snapshot["day"]
        holding = snapshot["rows"].get(symbol)
        shares = holding["shares"] if holding else 0
        adjacent = last_day is not None and predecessors.get(day) == last_day
        points.append((day, shares / 1000, number(closes.get(day)), adjacent))
        if not adjacent:
            label = "首筆揭露" if last_day is None else "缺期，無法判定異動日"
            change = "—"
        elif shares != last_shares:
            status = "新增" if last_shares == 0 else "移除" if shares == 0 else "加碼" if shares > last_shares else "減碼"
            label = report_badge(status)
            change = signed((shares - last_shares) / 1000, "")
        else:
            label, change = "無異動", "—"
        weekday = "一二三四五六日"[date.fromisoformat(day).weekday()]
        events.append(f'<tr><th scope="row">{e(day)}<small>週{weekday}</small></th><td>{label}</td>'
                      f'<td>{change}</td><td>{format_value(shares / 1000)}</td>'
                      f'<td>{format_value(number(closes.get(day)))}</td></tr>')
        last_day, last_shares = day, shares

    def trend(index, title, color):
        values = [point[index] for point in points if point[index] is not None]
        if not values:
            return '<p class="etf-caption">目前未取得可對齊的個股收盤價。</p>'
        low, high = min(values), max(values)
        span = high - low
        days = [(date.fromisoformat(p[0]) - date.fromisoformat(points[0][0])).days for p in points]
        before = None
        elements = []
        for offset, point in zip(days, points):
            value = point[index]
            if value is None:
                before = None
                continue
            x = 12 + 336 * offset / max(days[-1], 1)
            y = 74 - 57 * (value - low) / span if span else 45
            if before and point[3]:
                px, py = before
                elements.append(f'<path d="M{px:.1f},{py:.1f}H{x:.1f}V{y:.1f}" fill="none" stroke="{color}" stroke-width="2"/>'
                                if index == 1 else f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{x:.1f}" y2="{y:.1f}" stroke="{color}" stroke-width="2"/>')
            elements.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.7" fill="{color}"><title>{e(point[0])} · {format_value(value)}</title></circle>')
            before = x, y
        return (f'<figure><figcaption>{title} <small>{format_value(low)} ～ {format_value(high)}</small></figcaption>'
                f'<svg class="etf-nav-chart" viewBox="0 0 360 86" role="img" aria-label="{title}">'
                '<path d="M12 74H348M12 17H348" stroke="#cbd7de" stroke-dasharray="4 4"/>'
                + "".join(elements) + '</svg></figure>')

    return ('<section class="etf-position-history" aria-label="個股持股歷程">'
            f'<div class="etf-section-heading"><div><h3>{e(item["name"])} {e(symbol)} · 持股歷程</h3>'
            f'<p>{e(points[0][0])} ～ {e(points[-1][0])} · {len(points)} 期揭露</p></div>'
            f'<a data-app-nav="1" href="{e(url(fund, tab="holdings"))}">返回成分股</a></div>'
            + trend(1, "期末持有張數", "#356ea6") + trend(2, "個股收盤價（元）", "#ae5934")
            + table(("揭露日期", "持股異動", "增減張數", "持有張數", "收盤價"), reversed(events))
            + '<p class="etf-caption">日期為投信揭露的持股基準日。缺期時走勢斷線，無法判定實際交易日。持股異動可能包含申贖或公司行動。</p></section>')


def render_detail(code, data, holdings, distributions, today, industry=None, *,
                  holdings_day=None, previous_day=None, audit=None, initial_tab="overview", holding_symbol=None, trading_predecessors=None, stock_closes=None):
    from etf_issuer_holdings import has_reader, issuer_url

    p = data["products"][code]
    q = data.get("quotes", {}).get(code, {})
    points = data.get("history", {}).get(code, [])
    nav = next((row for row in reversed(points) if row["day"] == q.get("day")), {})
    panels = []
    tabs = (("overview", "總覽"), ("daily", "操作日報"), ("holdings", "成分股"),
            ("dividend", "股利"), ("nav", "折溢價"))
    if initial_tab not in dict(tabs):
        initial_tab = "overview"
    buttons = "".join(
        f'<button type="button" data-etf-tab="{key}" aria-pressed="{str(key == initial_tab).lower()}">{label}</button>'
        for key, label in tabs
    )

    def panel(key, content):
        panels.append(f'<div data-etf-panel="{key}"' + ("" if key == initial_tab else " hidden") + f'>{content}</div>')

    quote_link = "/web/market?" + urlencode({"code": code})
    current = holdings[-1] if holdings else None
    official_size = current.get("net_assets") if current and current["day"] == q.get("day") else None
    overview = '<div class="etf-metrics">' + "".join([
        metric("收盤價", format_value(q.get("close"))),
        metric("漲跌幅", signed(q.get("pct"))),
        metric("收盤折溢價", signed(nav.get("premium"))),
        metric("成交金額", money(q.get("turnover"))),
        metric("每單位淨值", format_value(nav.get("nav"), 4)),
        metric("基金淨資產" if official_size is not None else "基金規模估算",
               money(official_size if official_size is not None else nav.get("size"))),
    ]) + '</div>'
    overview += (f'<p class="etf-caption">行情 {e(q.get("day") or "待更新")} · 淨值揭露 '
                 f'{e(nav.get("day") or "待更新")}</p>'
                 f'<a data-app-nav="1" href="{e(quote_link)}">開啟即時行情與 K 線 ›</a>')
    panel("overview", overview)
    by_day = {item["day"]: item for item in holdings}
    report = by_day.get(holdings_day)
    old = by_day.get(previous_day)
    bonded = bool((report or current or {}).get("unit") == "face_value")
    history_enabled = not bonded and p.get("kind") == "台股"
    if not (audit and audit.get("changes") is not None and report and old
            and report.get("unit", "shares") == old.get("unit", "shares")):
        old = None
    changes = holding_changes(old, report) if old else []
    quantity_scale = 1 if bonded else 1000
    quantity_title = "面額" if bonded else "張數"
    quantity_note = "持債面額" if bonded else "持股股數"
    position_title = "債券成分" if bonded else "成分股"
    categories = (("新增", "new"), ("加碼", "increase"), ("減碼", "reduce"), ("移除", "exit"))
    counts = {label: 0 for label, _ in categories}
    for row in changes:
        counts[row["status"]] += 1
    counters = "".join(
        f'<button type="button" data-etf-change-button="{label}" class="etf-report-{tone}" aria-pressed="false"{" disabled" if not counts[label] else ""}>'
        f'<small>{label}</small><b>{counts[label] if old else "—"}</b></button>'
        for label, tone in categories
    )
    rows = [
        f'<tr data-etf-change="{e(row["status"])}"><th scope="row">{e(row["name"])}<small>{e(row["display_code"])}</small></th>'
        f'<td>{report_badge(row["status"])}</td><td>{signed(row["delta"]/quantity_scale, "")}</td>'
        f'<td>{signed(row["pct"])}</td><td>{format_value(row["weight"])}%'
        f'<small aria-label="兩期權重差 {row["weight_diff"]:+.2f}%">{signed(row["weight_diff"])}</small></td></tr>'
        for row in changes
    ]
    if not rows:
        empty = f"兩期揭露的{quantity_note}相同。" if old else "當期或上一交易日持股未存齊，或揭露單位不同。"
        rows.append(f'<tr><td class="etf-report-empty" colspan="5">{e(empty)}</td></tr>')
    disclosure = f'{previous_day} → {holdings_day}' if holdings_day and previous_day else "持股揭露待更新"
    aum = official_size if official_size is not None else nav.get("size")
    size_label = "基金規模" if official_size is not None else "基金規模估算"
    summary = metric(size_label, money(aum)) + metric("收盤折溢價", signed(nav.get("premium")))
    price_note = f'收盤 {format_value(q.get("close"))} · 淨值 {format_value(nav.get("nav"))}'
    panel("daily",
          '<section class="etf-report"><div class="etf-section-heading"><div><h3>持股異動日報</h3>'
          f'<p>{e(disclosure)}</p></div></div>{render_disclosure(audit or {}, holdings_day, previous_day, opened=True)}'
          f'<div class="etf-report-summary">{summary}</div>'
          f'<p class="etf-caption">{price_note}</p><div class="etf-report-counters" role="group" aria-label="篩選異動類別">{counters}</div>'
          '<div class="etf-section-heading etf-holdings-heading"><h3>異動明細</h3>'
          f'<span>{f"共 {len(changes)} 檔" if old else "待比對"}</span></div>'
          '<div class="etf-report-table">' + table(("標的", "狀態", "增減" + quantity_title, "變動幅度", "目前權重"), rows) +
          f'</div><p class="etf-caption">以投信兩期揭露的{quantity_note}比對，差異可能包含申贖或公司行動。目前權重下方的 % 為本期權重減上期權重。</p></section>')
    if current:
        holdings_rows = sorted(current["rows"].values(), key=lambda x: (-x["weight"], x["code"]))
        allocation_html = allocation([(x["name"], x["weight"]) for x in holdings_rows], position_title)
        sectors = {}
        if industry:
            for item in holdings_rows:
                sector = industry(item["code"]) or "未分類"
                sectors[sector] = sectors.get(sector, 0) + item["weight"]
        sector_html = allocation(list(sectors.items()), "產業分布") if sectors.keys() - {"未分類"} else ""
        controls = ""
        if sector_html:
            controls = (
                '<div class="etf-allocation-switch" role="group" aria-label="配置圖分類">'
                '<button type="button" data-etf-allocation="holdings" aria-pressed="true">成分股</button>'
                '<button type="button" data-etf-allocation="sectors" aria-pressed="false">產業分布</button></div>'
            )
        chart_html = (
            f'<div data-etf-allocation-view="holdings">{allocation_html}</div>'
            + (f'<div data-etf-allocation-view="sectors" hidden>{sector_html}</div>' if sector_html else "")
        )
        rows = []
        for item in holdings_rows:
            lots = format_value(item["shares"] / quantity_scale, 3).rstrip("0").rstrip(".")
            weight = item["weight"]
            name = e(item["name"])
            if history_enabled:
                href = url(code, tab="holdings", holding=item["code"])
                name = f'<a data-app-nav="1" href="{e(href)}">{name} ›</a>'
            rows.append(
                f'<tr><th scope="row">{name}<small>{e(item.get("display_code", item["code"]))}</small></th><td>{lots}</td>'
                f'<td class="etf-weight"><b>{weight:.2f}%</b>'
                f'<span class="etf-weight-track" aria-hidden="true"><i style="width:{min(weight, 100):.2f}%"></i></span></td>'
                '<td class="etf-cost" aria-label="持有成本尚未提供">—</td></tr>'
            )
        history_html = ""
        if history_enabled:
            if holding_symbol:
                history_html = render_holding_history(code, holding_symbol, holdings, trading_predecessors, stock_closes)
            former = {symbol: item for snapshot in holdings if snapshot.get("unit", "shares") == "shares"
                      for symbol, item in snapshot["rows"].items() if symbol not in current["rows"]}
            if former:
                links = "".join(f'<li><a data-app-nav="1" href="{e(url(code, tab="holdings", holding=symbol))}">'
                                f'{e(item["name"])} {e(symbol)}</a></li>' for symbol, item in sorted(former.items()))
                history_html += f'<details class="etf-former-holdings"><summary>查看曾持有的個股</summary><ul>{links}</ul></details>'
        panel("holdings",
              history_html + f'<section class="etf-composition"><div class="etf-section-heading"><div><h3>{position_title}配置</h3>'
              f'<p>投信揭露 <time datetime="{e(current["day"])}">{e(current["day"])}</time></p></div>'
              f'<a href="{e(current["source"])}">原始公告 ↗</a></div>{controls}{chart_html}</section>'
              f'<div class="etf-section-heading etf-holdings-heading"><h3>{position_title}明細</h3><span>{len(rows)} 檔</span></div>'
              '<div class="etf-holdings-table">' + table(("標的" if bonded else "成分股", quantity_title, "權重", "持有成本"), rows) + '</div>')
    else:
        source = issuer_url(code, p.get("name") or "")
        status = ("尚未取得通過驗證的投信揭露，可稍後查看。" if has_reader(p.get("name") or "")
                  else "這家投信的持股暫時需要到官網查詢。")
        panel("holdings", f'<p>{status}</p>' +
              (f'<a href="{e(source)}">投信原始公告 ↗</a>' if source else ""))
    distributions = distributions or {}
    records = distributions.get("records", [])
    trailing = [row for row in records if (today - timedelta(days=365)).isoformat() < row["ex_date"] <= today.isoformat()]
    total = sum(row["amount"] for row in trailing)
    if records:
        yield_pct = (total / q["close"] * 100) if q.get("close") and trailing and q.get("day") == data.get("close_day") else None
        rows = [f'<tr><th>{e(x["ex_date"])}</th><td>{format_value(x["amount"],4)}</td><td>{e(x.get("payment_date") or "—")}</td></tr>'
                for x in records]
        panel("dividend", '<div class="etf-metrics">' + metric("近 12 個月配息率", format_value(yield_pct) + ("%" if yield_pct is not None else "")) +
              metric("每單位配息合計", format_value(total, 4)) + metric("配息次數", str(len(trailing))) +
              '</div><p class="etf-caption">已公告且已除息的近 365 日配息，除以最新收盤價。來源為證交所 ETF 配息清單。</p>' +
              table(("除息日", "元／單位", "發放日"), rows))
    else:
        panel("dividend", '<p>目前未取得配息公告。</p>')
    if points:
        series = points[-90:]
        premiums = [row["premium"] for row in series]
        rows = [f'<tr><th>{e(x["day"])}</th><td>{format_value(x["close"])}</td><td>{format_value(x["nav"],4)}</td><td>{signed(x["premium"])}</td></tr>'
                for x in reversed(series)]
        panel("nav", '<p class="etf-caption">收盤價與同日盤後揭露淨值配對。歷史從系統開始保存的日期累積。</p>' +
              chart(series) + '<div class="etf-metrics">' +
              metric("區間平均", signed(sum(premiums)/len(premiums))) +
              metric("區間最高", signed(max(premiums))) + metric("區間最低", signed(min(premiums))) +
              '</div>' + table(("日期", "收盤", "淨值", "折溢價"), rows))
    else:
        panel("nav", '<p>目前沒有可配對的同日收盤與淨值。</p>')
    subtitle = " · ".join(filter(None, (p.get("market"), p.get("kind"), p.get("manager"))))
    back_url = "/web/active-etf?view=reports" if initial_tab == "daily" else url()
    back_label = "操作日報清單" if initial_tab == "daily" else "主動 ETF 清單"
    return (f'<section class="active-etf active-etf-detail"><a class="active-etf-back" data-app-nav="1" href="{back_url}">‹ {back_label}</a>'
            f'<header class="active-etf-head"><div><small>{e(code)} · {e(subtitle)}</small><h2>{e(p["name"])}</h2></div>'
            f'<div class="etf-header-quote"><b>{format_value(q.get("close"))}</b><small>{signed(q.get("pct"))}</small></div></header>'
            f'<nav class="active-etf-panels" aria-label="ETF 明細">{buttons}</nav>{"".join(panels)}</section>')
