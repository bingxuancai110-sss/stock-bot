"""Public active ETF disclosures. Keep quote dates and issuer disclosure dates separate."""
from datetime import date, datetime, timedelta
import csv
from html import escape, unescape
from math import isfinite
import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode

import requests

from etf_issuer_holdings import holdings_source_label

CATALOG = "https://openapi.twse.com.tw/v1/opendata/t187ap47_L"
TPEX_CATALOG = "https://info.tpex.org.tw/api/etfFilter"
SITCA_NAV = "https://www.sitca.org.tw/MemberK0000/F/03/nav.csv"
TWSE_QUOTES = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TWSE_DATED_QUOTES = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
TPEX_QUOTES = "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc"
NAV = "https://mis.twse.com.tw/stock/data/all_etf.txt"
UNION = "https://www.ezmoney.com.tw/ETF/Fund/Info?"
UNION_INDEX = "https://www.ezmoney.com.tw/ETF/Transaction/RiskDisclosure?actionName=Estimate"
DASHBOARD_SOURCES = {"catalog": [CATALOG, TPEX_CATALOG],
                     "quotes": [TWSE_DATED_QUOTES, TWSE_QUOTES, TPEX_QUOTES], "nav": [SITCA_NAV, NAV]}
KEY = "active_etf_dashboard_v1"
# 商品清單週末沒變就不會重存；預設 24 小時過期會讓頁面誤判「找不到官方資料」。
KEY_MAX_AGE = 90 * 86400
ACTIVE_CODE = re.compile(r"00\d{3}[AD]$")
LOCK = Lock()
CACHE = {"at": -1e6, "data": {}}
CATALOG_RETRY_SECONDS = 600
_catalog_checked_at = -1e6
ISSUER_CACHE = {}
ISSUER_IN_FLIGHT = set()
ISSUER_RETRY_SECONDS = 540
HOLDINGS_HISTORY_LIMIT = 65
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


def read_tpex_catalog(today):
    result = {}
    for row in fetch(TPEX_CATALOG).json()["data"]:
        code = str(row.get("stockNo") or "").strip()
        name = str(row.get("stockName") or "").strip()
        listed = day_text(row.get("listingDate"))
        if not ACTIVE_CODE.fullmatch(code) or not name.startswith("主動") or not listed or listed > today:
            continue
        kind = "債券" if code.endswith("D") else "海外股票" if code in {"00411A", "00998A"} else "未分類"
        result[code] = dict(code=code, name=name, market="上櫃", kind=kind, listed=listed)
    return result


def read_sitca_nav(today, products):
    response = fetch(SITCA_NAV)
    try:
        data = response.content.decode("utf-8-sig")
    except UnicodeDecodeError:
        data = response.content.decode("cp950")
    reader = csv.DictReader(data.splitlines())
    if not {"日期", "基金淨值", "幣別", "受益憑證代號"}.issubset(reader.fieldnames or []):
        raise ValueError("SITCA daily NAV columns changed")
    result = {}
    for row in reader:
        code = (row.get("受益憑證代號") or "").strip()
        day, nav = day_text(row.get("日期")), number(row.get("基金淨值"))
        if code in products and (row.get("幣別") or "").strip() == "TWD" and day and day <= today and nav and nav > 0:
            result[code, day] = {"day": day, "nav": nav, "source": SITCA_NAV}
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


def read_twse_dated_quotes(day, *, symbols=None):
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
            if (code not in symbols if symbols is not None else not ACTIVE_CODE.fullmatch(code)):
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


def read_tpex_quotes(day, *, symbols=None):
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
            if (values[0] in symbols if symbols is not None else ACTIVE_CODE.fullmatch(values[0])):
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
            if (not ACTIVE_CODE.fullmatch(code) or not day or day > now.date().isoformat()
                    or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]", stamp)):
                continue
            point = {"day": day, "time": stamp}
            if units and units > 0 and units.is_integer():
                point.update(units=units, units_source=NAV, units_change=None)
                change = number(item.get("d"))
                if change is not None and change.is_integer() and units - change > 0:
                    point["units_change"] = change
            if nav and nav > 0 and stamp >= "15:30":
                point["nav"] = nav
            if len(point) == 2:
                continue
            previous = result.get(code, {})
            if (day, stamp) >= (previous.get("day", ""), previous.get("time", "")):
                result[code] = point
    return result


MIS_UNITS_DAYS = 5


def remember_mis_units(old, nav, products):
    """Keep the issued units MIS reported for each of the last few trading days.

    Only the unit fields are kept (no time stamp), so the saved snapshot does not
    change on every refresh.
    """
    kept = {code: dict(days) for code, days in (old or {}).items() if code in products}
    for code, point in nav.items():
        if code in products and point.get("units"):
            kept.setdefault(code, {})[point["day"]] = {
                key: point[key] for key in ("units", "units_source", "units_change") if key in point}
    return {code: {day: days[day] for day in sorted(days)[-MIS_UNITS_DAYS:]}
            for code, days in kept.items() if days}


def save_points(history, items, limit):
    for code, item in items.items():
        points = {x["day"]: x for x in history.get(code, [])}
        points[item["day"]] = item
        history[code] = [points[day] for day in sorted(points)[-limit:]]


def _merge_catalog(old, today):
    products = dict(old.get("products") or {})
    checked = dict(old.get("catalog_checked") or {})
    for market, read in (("上市", read_catalog), ("上櫃", read_tpex_catalog)):
        if checked.get(market) == today:
            continue
        catalog = get_source(lambda: read(today), {}, f"{market}基金主檔")
        if catalog:
            products = {code: fund for code, fund in products.items() if fund["market"] != market}
            products.update(catalog)
            checked[market] = today
    return products, checked


def catalog_is_current(checked, day):
    return all((checked or {}).get(market) == day for market in ("上市", "上櫃"))


def catalog_check_due():
    return monotonic() - _catalog_checked_at >= CATALOG_RETRY_SECONDS


def refresh_catalog(now, read_snapshot, write_snapshot):
    """Discover official listings before the first closing quote is available."""
    global _catalog_checked_at
    today = now.date().isoformat()
    with LOCK:
        old = (read_snapshot(KEY, max_age_seconds=KEY_MAX_AGE) or {}).get("payload") or {}
        if catalog_is_current(old.get("catalog_checked"), today) or not catalog_check_due():
            return "官方名單今日已查核或等待重試"
        _catalog_checked_at = monotonic()
        products, checked = _merge_catalog(old, today)
        if checked == (old.get("catalog_checked") or {}):
            return "官方名單尚未更新"
        result = {**old, "products": products, "catalog_checked": checked}
        if not write_snapshot(KEY, result, data_date=old.get("close_day") or today,
                              source_meta=DASHBOARD_SOURCES):
            return "官方名單保存失敗"
        CACHE["data"] = result
        added = sorted(products.keys() - (old.get("products") or {}).keys())
        return f"追蹤 {len(products)} 檔，新加入 {'、'.join(added) if added else '0 檔'}"


def refresh_dashboard(now, read_snapshot, write_snapshot, target_day=None):
    old = (read_snapshot(KEY, max_age_seconds=KEY_MAX_AGE) or {}).get("payload") or {}
    products, catalog_checked = _merge_catalog(old, now.date().isoformat())
    twse = {}
    if target_day:
        twse = get_source(lambda: saved_market_quotes(read_snapshot, "twse", target_day), {}, "上市收盤紀錄")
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
        otc = get_source(lambda: saved_market_quotes(read_snapshot, "tpex", otc_day), {}, "上櫃收盤紀錄")
        quotes.update(otc or get_source(lambda: read_tpex_quotes(otc_day), {}, "上櫃收盤"))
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
    published_nav = {code: point for code, point in (old.get("published_nav") or {}).items() if code in products}
    nav_points = {(code, point["day"]): point for code, point in nav.items() if code in products}
    mis_units = remember_mis_units(old.get("mis_units"), nav, products)
    official_nav = get_source(lambda: read_sitca_nav(now.date().isoformat(), products), {}, "公會正式淨值")
    official_codes = {code for code, _ in official_nav} | {code for code, point in published_nav.items() if point.get("source") == SITCA_NAV}
    nav_points = {key: point for key, point in nav_points.items() if key[0] not in official_codes or key in official_nav}
    for key, point in official_nav.items():
        # Some issuers report the official NAV to SITCA only after MIS has moved on
        # to the next trading day; pair it with the units MIS showed for that day.
        units = mis_units.get(key[0], {}).get(key[1], {})
        nav_points[key] = {**units, **nav_points.get(key, {}), **point}
    paired = {}
    for (code, day), values in sorted(nav_points.items()):
        previous = published_nav.get(code, {})
        if previous.get("day") == day:
            values = ({**values, **previous} if previous.get("source") == SITCA_NAV and values.get("source") != SITCA_NAV
                      else {**previous, **values})
        if not values.get("nav"):
            continue
        if values.get("units"):
            values = {**values, "size": values["units"] * values["nav"]}
        if day >= published_nav.get(code, {}).get("day", ""):
            published_nav[code] = values
        quote = latest.get(code)
        if quote and quote["day"] == day:
            paired[code] = dict(values, close=quote["close"],
                                premium=(quote["close"] / values["nav"] - 1) * 100)
    save_points(history, paired, 90)
    result = {"products": products, "quotes": latest, "history": history, "published_nav": published_nav,
              "close_day": close_day, "catalog_checked": catalog_checked, "mis_units": mis_units}
    if products and result != old:
        saved = write_snapshot(KEY, result, data_date=close_day or now.date(),
                               source_meta=DASHBOARD_SOURCES)
        if saved and close_day:
            count = sum(q["day"] == close_day for q in latest.values())
            print(f"主動 ETF 行情快照 {close_day} 有效 {count}/{len(products)} 檔", flush=True)
    return result


def dashboard(now, read_snapshot, write_snapshot, refresh=False, target_day=None, *, reload_saved=False):
    # Serialize public source fetches and reuse one batch across users.
    with LOCK:
        if reload_saved or not CACHE["data"]:
            saved = (read_snapshot(KEY, max_age_seconds=KEY_MAX_AGE) or {}).get("payload")
            if saved:
                CACHE["data"] = saved
        if not refresh:
            return CACHE["data"]
        data = CACHE["data"]
        quotes = data.get("quotes") or {}
        stale_close = bool(target_day and (
            (data.get("close_day") or "") < target_day
            or any((quotes.get(code, {}).get("day") or "") < target_day
                   for code in data.get("products", {}))))
        stale_catalog = not catalog_is_current(data.get("catalog_checked"), now.date().isoformat())
        interval = 180 if not data.get("products") else 300 if stale_close or stale_catalog else 7200
        if monotonic() - CACHE["at"] < interval:
            return CACHE["data"]
        CACHE["at"] = monotonic()
        CACHE["data"] = refresh_dashboard(now, read_snapshot, write_snapshot, target_day)
        return CACHE["data"]


def refresh_missing_nav(now, read_snapshot, write_snapshot, day):
    """影子基金結帳前：有台股 ETF 還缺當天淨值或單位數就再抓一次。

    公會淨值傍晚陸續公布，平常的行情快照收盤到齊後兩小時才重抓，會趕不上 19:30。
    """
    with LOCK:
        data = (read_snapshot(KEY, max_age_seconds=KEY_MAX_AGE) or {}).get("payload") or {}
        history = data.get("history") or {}
        missing = [code for code, meta in (data.get("products") or {}).items()
                   if meta.get("kind") == "台股" and meta.get("listed") and meta["listed"] < day
                   and not any(point.get("day") == day and point.get("units") for point in history.get(code, []))]
        if not missing:
            return False
        CACHE["at"] = monotonic()
        CACHE["data"] = refresh_dashboard(now, read_snapshot, write_snapshot, day)
        return True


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


def skipped_dated_days(code, name, day, known, limit=3):
    """Fetch the trading days just before `day` that the daily fetch never saw.

    Only issuers whose site can be asked for a given day. The shadow fund needs
    two consecutive disclosures, so a skipped day (a missed run, or the day the
    野村／安聯 reader moved to same-day holdings) would otherwise drop the ETF.
    """
    from etf_issuer_holdings import DATED_ISSUERS, fetch_dated_holdings, issuer_for

    if not name or issuer_for(name) not in DATED_ISSUERS or len(known) < 2:
        return []
    earliest = min(known)
    found = []
    cursor = date.fromisoformat(day)
    for _ in range(limit):
        cursor -= timedelta(days=1)
        while cursor.weekday() >= 5:
            cursor -= timedelta(days=1)
        wanted = cursor.isoformat()
        if wanted in known or wanted < earliest:
            break
        item = get_source(lambda: fetch_dated_holdings(code, name, wanted), None, f"{code} 補抓 {wanted} 持股")
        if item:
            found.append(item)
    return found


def fetch_holdings(code, now, read_snapshot, write_snapshot, refresh=False, links=None, name="", target_day=None):
    from etf_issuer_holdings import (PUBLIC_SOURCES, align_shared_tickers, fetch_issuer,
                                     has_reader, issuer_for)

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
        previous = updated.get(current["day"])
        current = align_shared_tickers(current, previous or next(
            (updated[day] for day in sorted(updated, reverse=True) if day < current["day"]), None))
        if (previous and current["source"].startswith(PUBLIC_SOURCES)
                and not previous["source"].startswith(PUBLIC_SOURCES)):
            return history
        if previous and {k: v for k, v in previous.items() if k not in {"obtained_at", "published_at"}} == current:
            return history
        revisions = list(old.get("revisions") or [])
        if previous:
            revisions.append(previous)
        current = {**current, "obtained_at": now.isoformat()}
        updated[current["day"]] = current
        for item in skipped_dated_days(code, name, current["day"], updated):
            updated[item["day"]] = {**align_shared_tickers(item, current), "obtained_at": now.isoformat()}
        saved =[updated[day] for day in sorted(updated)[-HOLDINGS_HISTORY_LIMIT:]]
        if saved != old.get("history") and write_snapshot(
            key, {"history": saved, "revisions": revisions}, data_date=saved[-1]["day"],
            source_meta={"url": saved[-1]["source"]}
        ) is False:
            return history
        return saved
    finally:
        with LOCK:
            ISSUER_IN_FLIGHT.discard(code)


def stale_holdings(products, dates, target_day, previous_day):
    """台股型落後兩個交易日以上，或掛牌超過一週還抓不到任何持股。"""
    listed_before = (date.fromisoformat(target_day) - timedelta(days=7)).isoformat()
    stale = {}
    for code, fund in sorted(products.items()):
        day = dates.get(code)
        if not day and str(fund.get("listed") or "9999") <= listed_before:
            stale[code] = None
        elif day and fund.get("kind") == "台股" and day < previous_day:
            stale[code] = day
    return stale


def holding_changes(previous, current):
    before, after = previous["rows"], current["rows"]
    rows = []
    for code in before.keys() | after.keys():
        old, new = before.get(code, {}), after.get(code, {})
        old_shares, new_shares = old.get("shares", 0), new.get("shares", 0)
        if old_shares == new_shares:
            continue
        status = "新增" if not old_shares else "移除" if not new_shares else "加碼" if new_shares > old_shares else "減碼"
        old_weight = number(old.get("weight")) if old else 0
        new_weight = number(new.get("weight")) if new else 0
        rows.append({"code": code, "display_code": (new or old).get("display_code", code), "name": (new or old)["name"], "status": status,
                     "delta": new_shares - old_shares,
                     "pct": (new_shares / old_shares - 1) * 100 if old_shares else None,
                     "weight": new_weight,
                     "weight_diff": new_weight - old_weight if new_weight is not None and old_weight is not None else None})
    return sorted(rows, key=lambda row: (("新增", "加碼", "減碼", "移除").index(row["status"]),
                                        -abs(row["weight_diff"] or 0), row["code"]))


def e(value):
    return escape(str(value if value is not None else ""), quote=True)


def format_value(value, digits=2):
    return "—" if value is None else f"{value:,.{digits}f}"


def money(value):
    if value is None:
        return "—"
    if abs(value) >= 100_000_000:
        return f"{value / 100_000_000:,.2f} 億"
    # 千萬級的金額寫成「7,510 萬」，手機上的小格放得下；萬以下照原樣到元。
    return f"{value / 10_000:,.0f} 萬" if abs(value) >= 1_000_000 else f"{value:,.0f} 元"


def lots_text(value, sign=False):
    """張數：整數不寫 .00，零股才留到小數兩位。"""
    if value is None:
        return "—"
    text = f"{value:{'+' if sign else ''},.2f}".rstrip("0").rstrip(".")
    return "0" if text in {"+0", "-0"} else text


def signed_lots(value, suffix=""):
    if value is None:
        return "—"
    cls = "up" if value > 0 else "down" if value < 0 else "flat"
    return f'<span class="{cls}">{lots_text(value, True)}{suffix}</span>'


def signed(value, suffix="%"):
    if value is None:
        return "—"
    cls = "up" if value > 0 else "down" if value < 0 else "flat"
    return f'<span class="{cls}">{value:+,.2f}{suffix}</span>'


def url(code=None, *, tab=None, holding=None, report_day=None):
    params = {"code": code} if code else {}
    if code and tab:
        params["tab"] = tab
    if code and holding:
        params["holding"] = holding
    if code and tab == "daily" and report_day:
        params["date"] = report_day
    return "/web/active-etf" + ("?" + urlencode(params) if params else "")


def render_loading(code):
    return f'<section class="active-etf" data-active-etf-wait data-etf-code="{e(code)}"><p role="status">正在讀取官方 ETF 資料…</p><a data-app-nav="1" href="{url(code)}">重新讀取</a></section>'


PINNED_CODE = "00981A"


def render_list(data, expected_day=None, *, disclosures=None, holdings_day=None, previous_day=None,
                performance_days=None, favorites=()):
    items = []
    quotes = data.get("quotes") or {}
    products = data.get("products") or {}
    history = data.get("history") or {}
    published = data.get("published_nav") or {}
    close_day = data.get("close_day")
    disclosures = disclosures or {}
    performance_days = performance_days or {}
    market_tiles = []
    # 00981A 固定排第一（換排序欄位時 active-etf.js 也照樣留在最上面）。
    order = sorted(products, key=lambda code: (code != PINNED_CODE, -(quotes.get(code, {}).get("turnover") or 0), code))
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
        prices = {row["day"]: number(row.get("close")) for row in history.get(code, [])}
        performance = {f"period{span}": ((q["close"] / prices[basis] - 1) * 100
                                         if q.get("close") and q.get("day") == close_day and prices.get(basis) else None)
                       for span, basis in performance_days.items()}
        sort_keys += " " + " ".join(f'data-etf-{key}="{e(value)}"' for key, value in
                                     {**performance, "size": n.get("size")}.items())
        market_tiles.append(dict(code=code, name=name, turnover=q.get("turnover") if q.get("day") == close_day else None,
                                 size=n.get("size") if q.get("day") == close_day else None,
                                 today=q.get("pct") if q.get("day") == close_day else None, **performance))
        items.append(
            f'<li data-etf-row data-etf-kind="{e(p.get("kind"))}" data-etf-disclosed="{int(bool(audit.get("current")))}" '
            f'data-etf-favorite="{int(code in favorites)}" data-etf-pin="{int(code == PINNED_CODE)}" {sort_keys}>'
            f'<a data-app-nav="1" class="etf-radar-row" href="{url(code)}">'
            '<div class="etf-radar-fund" data-etf-name>'
            f'<strong>{e(name)}</strong><small>{e(code)}<span class="etf-radar-extra"> · {e(" · ".join(filter(None, meta)))}</span></small></div>'
            f'<div class="etf-radar-number"><span>{format_value(q.get("close"))}</span><small class="{tone(q.get("pct"))}">{signed(q.get("pct"))}</small></div>'
            f'<div class="etf-radar-number etf-radar-extra"><span>{money(q.get("turnover"))}</span><small>{lots + " 張" if shares is not None else "—"}</small></div>'
            f'<div class="etf-radar-meta"><span>折溢價 {signed(n.get("premium"))}</span>'
            f'<span>{"淨值 " + e(published[code]["day"][5:]) if code in published else "淨值待同步"} · 詳情 ›</span></div></a>'
            f'{render_disclosure(audit, holdings_day, previous_day)}</li>'
        )

    latest_changes = [row["pct"] for row in quotes.values()
                      if row.get("day") == close_day and row.get("pct") is not None]
    up = sum(change > 0 for change in latest_changes)
    down = sum(change < 0 for change in latest_changes)
    flat = len(latest_changes) - up - down
    local = [code for code, p in products.items() if p.get("kind") == "台股"]
    disclosed = sum(bool(disclosures.get(code, {}).get("current")) for code in local)
    quote_coverage = sum(quotes.get(code, {}).get("day") == close_day for code in products) if close_day else 0
    coverage_totals = (
        ("當日收盤", quote_coverage),
        ("已有可用淨值", len(set(products) & set(published))),
        ("當期持股", sum(bool(disclosures.get(code, {}).get("current")) for code in products)),
        ("較早持股", sum(bool(disclosures.get(code, {}).get("latest")) and not disclosures[code].get("current") for code in products)),
        ("尚無持股", sum(not disclosures.get(code, {}).get("latest") for code in products)),
    )
    coverage_html = ''.join(f'<li><span>{label}</span><b>{count}／{len(products)} 檔</b></li>' for label, count in coverage_totals)
    breadth = (f'<div class="etf2-breadth" aria-label="上漲 {up} 檔，下跌 {down} 檔，平盤 {flat} 檔">'
               f'<i class="up" style="--count:{up}"></i><i class="down" style="--count:{down}"></i><i style="--count:{flat}"></i></div>' if latest_changes else "")
    buttons = "".join(f'<option value="{key}">{label}</option>' for key, label in
                      (("turnover", "成交金額"), ("volume", "成交張數"), ("price", "收盤價"),
                       ("change", "漲跌幅"), ("premium", "折溢價"), ("size", "基金規模"),
                       ("period5", "近 5 日績效"), ("period20", "近 20 日績效"), ("period60", "近 60 日績效")))
    market_date = f'<time datetime="{e(close_day)}">{e(close_day)} 收盤</time>' if close_day else '<span>收盤日期待更新</span>'
    pending = ""
    if expected_day and (close_day or "") < expected_day:
        pending = f'<p class="active-etf-empty">{e(expected_day)} 收盤資料更新中，以下為最近可用行情。</p>'
    elif close_day:
        if quote_coverage < len(products):
            pending = '<p class="active-etf-empty">尚未更新的基金顯示各自最近的行情日期。</p>'
    ranked = report_entries(products, disclosures)
    daily = ""
    if ranked:
        daily = ('<a class="etf-radar-report-link" data-app-nav="1" href="/web/active-etf?view=reports">'
                 '<i class="etf-radar-report-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M7 3h7l5 5v13H7z"/><path d="M10 13h6M10 17h6"/></svg></i>'
                 f'<span>最新操作日報 <small>{e(holdings_day)}</small></span><strong><b>{len(ranked)}</b> 檔有加減碼異動</strong>'
                 '<em aria-hidden="true">›</em></a>')
    return f'''<section class="active-etf active-etf-market etf-radar etf2 etf-radar-home etf2-compact">
    <section class="etf-radar-overview">
      <header><h2>ETF 雷達</h2>{market_date}</header>
      <div class="etf-radar-breadth">
        <div class="etf-radar-total"><b>{len(products)}</b><small>檔掛牌</small></div>
        <div class="etf-radar-ud">{metric("上漲", f'<span class="up">{up if latest_changes else "—"}</span>')}
        {metric("下跌", f'<span class="down">{down if latest_changes else "—"}</span>')}{metric("平盤", f'<span class="flat">{flat}</span>' if latest_changes else "—")}</div></div>
      {breadth}
      <div class="etf-radar-status">
        <div><small>收盤行情</small><b>{quote_coverage}<em>／{len(products)}</em></b></div>
        <div><small>台股型持股揭露</small><b>{disclosed}<em>／{len(local)}</em></b></div>
      </div>
      <details class="etf-disclosure"><summary>全市場資料覆蓋</summary><ul>{coverage_html}</ul></details>
    </section>
    {daily}{pending}<div class="etf-radar-tools">
      <div class="etf-radar-search-row">
        <label class="etf-market-search"><span class="etf-sr">搜尋主動 ETF</span><input type="search"
          placeholder="搜尋代號或基金名稱" data-etf-search></label>
        <button type="button" data-etf-compact aria-expanded="false">詳細</button>
      </div>
      <details class="etf-radar-lens etf-radar-extra"><summary>市場熱力圖 <small>依成交金額或規模</small></summary>
      <section class="etf2-card" data-etf-market-heat="{e(json.dumps(market_tiles, ensure_ascii=False))}">
      <div class="etf-chart-controls">
      <label>績效 <select data-etf-heat-metric><option value="today">今日漲跌幅</option><option value="period5">近 5 日</option>
      <option value="period20">近 20 日</option><option value="period60">近 60 日</option></select></label>
      <label>面積 <select data-etf-heat-area><option value="turnover">成交金額</option><option value="size">基金規模</option></select></label></div>
      <div class="etf2-market-heatmap" data-etf-market-tiles></div><div class="etf-chart-controls" data-etf-heat-picker></div><div data-etf-market-selection aria-live="polite"></div>
      <div class="etfc-legend"><span><i class="etfc-fill-up"></i>上漲</span><span><i class="etfc-fill-down"></i>下跌</span>
      <span><i class="etfc-fill-neutral"></i>平盤</span><span><i class="etfc-hatched"></i>缺績效</span></div>
      <p class="etf-caption">色越深，漲跌幅越大。期間績效採收盤價比較，缺面積資料的商品仍列於行情清單。</p>
      </section></details>
      <div class="etf-radar-filters">
        <label><span class="etf-sr">分類</span><select data-etf-filter><option value="">全部分類</option><option>台股</option>
        <option>海外股票</option><option>債券</option><option>未分類</option></select></label>
        <label><span class="etf-sr">排序欄位</span><select data-etf-sort>{buttons}</select></label>
        <button type="button" data-etf-direction aria-pressed="false">高到低</button>
      </div>
      <div class="etf-chart-controls etf-radar-extra"><label>揭露 <select data-etf-disclosure-filter><option value="">全部</option>
      <option value="1">當期已揭露</option><option value="0">當期未揭露</option></select></label>
      <label><input type="checkbox" data-etf-favorites-filter>只看自選</label></div>
    </div>
    <p class="active-etf-empty" data-etf-empty hidden>沒有符合條件的 ETF。</p>
    <section class="etf-radar-results">
      <header class="etf-radar-columns"><span>基金 <small data-etf-result-count>{len(items)} 檔</small></span><span>收盤／漲跌</span><span class="etf-radar-extra">成交金額／量</span></header>
      <ul class="etf-radar-list" aria-label="主動 ETF 行情清單">{"".join(items)}</ul>
    </section>
    <footer>資料來源：<a href="https://www.twse.com.tw/zh/products/securities/etf/products/active-list.html">證交所</a> ·
    <a href="https://www.tpex.org.tw/zh-tw/product/etf/product/active.html">櫃買中心</a></footer></section>'''


def report_entries(products, disclosures):
    return sorted(((code, audit["changes"]) for code, audit in disclosures.items()
                   if code in products and (audit.get("changes") or 0) > 0),
                  key=lambda item: (-item[1], item[0]))


REPORT_TONES = {"新增": "new", "移除": "exit", "加碼": "increase", "減碼": "reduce"}


def report_badge(status):
    return f'<span class="etf-report-badge etf-report-{REPORT_TONES[status]}">{e(status)}</span>'


def report_percent(value):
    return "—" if value is None else f"{value:.2f}%"


def report_table(changes, bonded, empty):
    scale = 1 if bonded else 1000
    status_order = {status: index for index, status in enumerate(REPORT_TONES)}
    rows = []
    for row in sorted(changes, key=lambda item: (status_order[item["status"]], -abs(item["delta"]), item["code"])):
        quantity = f'{row["delta"] / scale:+,.3f}'.rstrip("0").rstrip(".")
        tone = "up" if row["delta"] > 0 else "down"
        rows.append(
            f'<tr data-etf-change="{e(row["status"])}"><th scope="row">{e(row["name"])}<small>{e(row["display_code"])}</small></th>'
            f'<td>{report_badge(row["status"])}</td><td class="{tone}">{quantity}</td>'
            f'<td>{report_percent(row["pct"])}</td><td>{report_percent(row["weight"])}'
            f'<small title="本期權重減上期權重">{signed(row["weight_diff"])}</small></td></tr>'
        )
    if not rows:
        rows.append(f'<tr><td class="etf-report-empty" colspan="5">{e(empty)}</td></tr>')
    quantity_label = "面額變動" if bonded else "張數變動"
    headings = ("標的", "狀態", quantity_label, "變動幅度", "目前權重")
    return '<div class="etf-report-table">' + table(headings, rows, last_note="權重變動") + '</div>'


def report_counters(changes, comparable):
    counts = {label: 0 for label in REPORT_TONES}
    for row in changes:
        counts[row["status"]] += 1
    return ('<div class="etf-report-counters" role="group" aria-label="篩選異動類別">' + "".join(
        f'<button type="button" data-etf-change-button="{label}" class="etf-report-{tone}" aria-pressed="false"{" disabled" if not counts[label] else ""}>'
        f'<small>{label}</small><b>{counts[label] if comparable else "—"}</b></button>'
        for label, tone in REPORT_TONES.items()
    ) + '</div>')


def report_summary(data, code, day, previous_day, *, official_size=None, previous_official_size=None):
    points = {row["day"]: row for row in data.get("history", {}).get(code, [])}
    nav = points.get(day, {})
    quote = data.get("quotes", {}).get(code, {})
    close = quote.get("close") if quote.get("day") == day else nav.get("close")
    size = official_size if official_size is not None else nav.get("size")
    previous_size = previous_official_size if official_size is not None else points.get(previous_day, {}).get("size")
    size_change = (size / previous_size - 1) * 100 if size is not None and previous_size else None
    label = "基金規模" if official_size is not None else "基金規模估算"
    change = f'<small>較前期 {signed(size_change)}</small>' if size_change is not None else ""
    return (f'<div class="etf-report-summary"><div><small>{label}</small><b>{money(size)}</b>{change}</div>'
            f'<div><small>收盤折溢價</small><b>{signed(nav.get("premium"))}</b>'
            f'<small>收盤 {format_value(close)} · 淨值 {format_value(nav.get("nav"))}</small></div></div>')


REPORT_COMPARISON = "變動幅度以上期為基準，新增以 — 顯示。權重變動為本期減上期，異動可能包含申贖或公司行動。"


def report_mix(changes):
    """操作日報列表：每檔基金的新增／加碼／減碼／移除筆數，做成小標籤。"""
    counts = {}
    for row in changes:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    tones = {"新增": "new", "加碼": "up", "減碼": "down", "移除": "exit"}  # 移除用灰色，不跟減碼搶綠色
    return "".join(f'<i class="etf-mix-{tones[status]}">{status} {counts[status]}</i>'
                   for status in ("新增", "加碼", "減碼", "移除") if counts.get(status))


def render_reports(data, disclosures, holdings_day, previous_day):
    products = data.get("products") or {}
    reports = report_entries(products, disclosures)
    rows = []
    for code, count in reports:
        evidence = disclosures[code]
        current, prior = evidence.get("current_rows"), evidence.get("prior_rows")
        bonded = evidence.get("unit") == "face_value"
        changes = holding_changes({"rows": prior}, {"rows": current}) if prior and current else []
        if not changes:
            continue
        detail = (report_summary(data, code, holdings_day, previous_day) + report_counters(changes, True)
                  + report_table(changes, bonded, ""))
        rows.append(
            '<div role="listitem"><details><summary class="etf-report-index-row">'
            f'<span class="etf-report-fund"><small>{e(code)}</small><strong>{e(products[code]["name"])}</strong></span>'
            f'<span class="etf-report-count">{report_mix(changes)}<b>{count}</b> 筆</span>'
            '<span class="etf-report-chevron" aria-hidden="true">›</span></summary>'
            f'<div class="etf-inline-report">{detail}'
            f'<a data-app-nav="1" href="{e(url(code, tab="daily", report_day=holdings_day))}">完整日報 ›</a></div></details></div>'
        )
    published = len(rows)
    content = (f'<div class="etf-report-index-list" role="list" aria-label="可查看的操作日報">{"".join(rows)}</div>'
               if rows else '<p class="active-etf-empty">這一期尚無已確認的持股異動日報。</p>')
    return ('<section class="active-etf etf-report-index">'
            '<a class="active-etf-back" data-app-nav="1" href="/web/active-etf">‹ ETF 雷達</a>'
            '<header class="etf-market-summary"><div class="etf-market-heading"><h2>操作日報</h2>'
            f'<time datetime="{e(holdings_day)}">{e(holdings_day)}</time></div>'
            f'<p class="etf-caption">{published} 檔有異動 · 比較 {e(previous_day)} 揭露持股</p>'
            f'</header>{content}<p class="etf-caption">{REPORT_COMPARISON}</p></section>')


def table(headers, rows, *, last_note=None):
    columns = "".join(
        f'<th scope="col">{e(label)}' + (f'<small>{e(last_note)}</small>' if last_note and index == len(headers) - 1 else "") + '</th>'
        for index, label in enumerate(headers)
    )
    return f'<div class="active-etf-scroller"><table><thead><tr>{columns}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def tone(value):
    """紅漲綠跌：漲跌幅的顏色 class，平盤或缺值為 flat。"""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "flat"
    return "up" if value > 0 else "down" if value < 0 else "flat"


def metric(label, value):
    return f'<div><small>{e(label)}</small><b>{value}</b></div>'


def allocation(values, caption, *, strip=False, morph=False):
    positive = [(label, weight) for label, weight in values if weight > 0]
    first = sorted(positive, key=lambda x: -x[1])[:5]
    total = sum(weight for _, weight in positive)
    if not first or total > 105:
        return ""
    shown = sum(weight for _, weight in first)
    if shown < 100:
        first.append(("其他／未列示", 100 - shown))
    start, stops, legend, segments = 0, [], [], []
    for i, (label, weight) in enumerate(first):
        end = min(100, start + weight)
        color = COLORS[i]
        stops.append(f"{color} {start:.3f}% {end:.3f}%")
        legend.append(f'<li><i style="background:{color}"></i><span>{e(label)}</span><b>{weight:.2f}%</b></li>')
        segments.append(f'<i style="width:{end - start:.3f}%;background:{color}" '
                        f'data-etf-segment="{end:.3f}" aria-hidden="true"></i>')
        start = end
    if strip:
        summary = "、".join(f"{label} {weight:.2f}%" for label, weight in first)
        return (f'<figure class="etf-allocation-strip" aria-label="{e(summary)}">'
                '<figcaption>持股配置</figcaption>'
                f'<div>{"".join(segments)}</div></figure>')
    start_angle = "from 180deg," if morph else ""
    marker = ' data-etf-morph-ring' if morph else ""
    return (f'<div class="etf-allocation"><div class="etf-ring"{marker} aria-hidden="true" '
            f'style="background:conic-gradient({start_angle}{",".join(stops)})"><span>{e(caption)}</span></div>'
            f'<ul class="etf-legend">{"".join(legend)}</ul></div>')


def chart(points):
    if len(points) < 2:
        return '<p class="etf-caption">至少兩筆同日收盤與淨值資料後可繪製走勢。</p>'
    from active_etf_charts import time_chart

    return (time_chart(points, (("close", "收盤價"), ("nav", "淨值")), "收盤與淨值", "元／單位")
            + time_chart(points, (("premium", "折溢價"),), "折溢價", "%", bars=True, signed=True))


def render_dividend(records, points, quote, market_day, today):
    from active_etf_charts import time_chart

    rows = sorted((row for row in records if row["ex_date"] <= today.isoformat()),
                  key=lambda row: row["ex_date"])
    if not rows:
        return '<p>目前未取得配息公告。</p>'

    def preceding_distributions(day):
        cutoff = (date.fromisoformat(day) - timedelta(days=365)).isoformat()
        return [row for row in rows if cutoff < row["ex_date"] <= day]

    close = number(quote.get("close"))
    latest_day = quote.get("day")
    current_close = bool(close and close > 0 and latest_day and latest_day == market_day
                         and latest_day <= today.isoformat())
    basis = latest_day if current_close else today.isoformat()
    trailing = preceding_distributions(basis)
    total = sum(row["amount"] for row in trailing)
    yield_pct = total / close * 100 if current_close and trailing else None

    closes = {point["day"]: number(point.get("close")) for point in points if point["day"] <= basis}
    if current_close:
        closes[latest_day] = close
    trend = []
    for day, price in sorted(closes.items()):
        preceding = preceding_distributions(day)
        if price and price > 0 and preceding:
            trend.append({"day": day, "yield": sum(row["amount"] for row in preceding) / price * 100})
    cash_chart = (time_chart([{"day": row["ex_date"], "cash": row["amount"]} for row in trailing],
                             (("cash", "每單位配息"),), "近 12 個月各次配息", "元／單位", bars=True, precision=4)
                  if trailing else "")
    yield_chart = (time_chart(trend, (("yield", "近 12 個月配息率"),), "配息率走勢", "%")
                   if len(trend) > 1 else '<p class="etf-caption">歷史收盤資料不足，暫無配息率走勢。</p>')
    pending = min((row for row in rows if (row.get("payment_date") or "") >= today.isoformat()),
                  key=lambda row: row["payment_date"], default=None)
    next_payment = (
        f'<p class="etf-caption">公告發放日 <time datetime="{e(pending["payment_date"])}">'
        f'{e(pending["payment_date"])}</time> · 每單位 {format_value(pending["amount"], 4)} 元'
        f' · 除息日 {e(pending["ex_date"])}</p>' if pending else ""
    )
    table_rows = [f'<tr><th>{e(row["ex_date"])}</th><td>{format_value(row["amount"], 4)}</td>'
                  f'<td>{e(row.get("payment_date") or "—")}</td></tr>' for row in reversed(rows)]
    return ('<div class="etf-metrics">'
            + metric("近 12 個月配息率", format_value(yield_pct) + ("%" if yield_pct is not None else ""))
            + metric("每單位配息合計", format_value(total, 4)) + metric("配息次數", str(len(trailing)))
            + '</div><p class="etf-caption">配息率為各日期往前 365 日已除息的配息合計，除以該日正式收盤價。'
              '歷史走勢只使用已保存的收盤資料。配息採證交所公告的每單位原始金額，未調整分割。</p>'
            + next_payment + cash_chart + yield_chart + table(("除息日", "元／單位", "發放日"), table_rows))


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
        link = (f'<a href="{e(source)}" rel="noopener noreferrer">{holdings_source_label(source)} ↗</a>'
                if source.startswith("https://") else f'<small>{e(source or "來源未記錄")}</small>')
        lines.append(f'<li>{label}：{e(period["day"])} · {e(period["count"])} 筆 · {link}</li>')
    latest_label = f'{e(latest["day"])} · {e(latest["count"])} 筆' if latest else "尚未取得"
    if latest and target_day and latest["day"] < target_day:
        state = "較早揭露"
    return (f'<details class="etf-disclosure"{" open" if opened else ""}><summary>已存持股 '
            f'{latest_label} · {state}</summary><ul>{"".join(lines)}</ul></details>')


def render_holding_history(fund, symbol, holdings, predecessors, closes, *, fund_name="", show_cost=False):
    snapshots = sorted((s for s in holdings if s.get("unit", "shares") == "shares"
                        and s.get("source") and s.get("rows")), key=lambda s: s["day"])
    item = next((s["rows"][symbol] for s in reversed(snapshots) if symbol in s["rows"]), None)
    if not item:
        return (f'<section class="active-etf"><a data-app-nav="1" href="{e(url(fund, tab="holdings"))}">‹ 成分股</a>'
                '<p class="etf-caption">目前沒有這檔股票的持股揭露紀錄。</p></section>')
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
        delta = (shares - last_shares) / 1000 if adjacent else None
        points.append((day, shares / 1000, number(closes.get(day)), adjacent, delta))
        if not adjacent:
            label = "首筆揭露" if last_day is None else "缺期，無法判定異動日"
            change = "—"
        elif shares != last_shares:
            status = "新增" if last_shares == 0 else "移除" if shares == 0 else "加碼" if shares > last_shares else "減碼"
            label = report_badge(status)
            change = signed_lots((shares - last_shares) / 1000)
        else:
            label, change = "無異動", "—"
        weekday = "一二三四五六日"[date.fromisoformat(day).weekday()]
        events.append((delta != 0, f'<tr><th scope="row"><time datetime="{e(day)}">{e(day[2:].replace("-", "/"))}</time>'
                       f'<small>週{weekday}</small></th><td>{label}<small>{change}</small></td>'
                       f'<td><b>{lots_text(shares / 1000)}</b></td><td>{format_value(number(closes.get(day)))}</td></tr>'))
        last_day, last_shares = day, shares

    from active_etf_charts import time_chart

    history_points = [{"day": day, "lots": lots, "close": close, "adjacent": adjacent, "delta": delta}
                      for day, lots, close, adjacent, delta in points]
    charts = (
        time_chart(history_points, (("lots", "期末持有"),), "持有張數", "張", steps=("lots",), continuity="adjacent")
        + time_chart(history_points, (("delta", "持股異動"),), "持股異動", "張", bars=True, signed=True)
        + time_chart(history_points, (("close", "正式收盤"),), "個股收盤價", "元／股", continuity="adjacent")
    )

    headings = ("揭露日期", "異動／張數", "持有張數", "收盤價")
    changed = [row for visible, row in reversed(events) if visible]
    close_day, last_close = next(((p[0], p[2]) for p in reversed(points) if p[2] is not None), ("", None))
    cost_link = ""
    if show_cost:
        from active_etf_intelligence_ui import link

        target = e(link("cost", fund, symbol, back="holding"))
        cost_link = f'<a class="etfi-history-ledger" data-app-nav="1" href="{target}">查看估算成本帳本 ›</a>'
    return ('<section class="active-etf etf-stock-history" aria-label="個股持股歷程">'
            f'<a class="active-etf-back" data-app-nav="1" href="{e(url(fund, tab="holdings"))}">‹ 返回成分股</a>'
            '<section class="etf-position-history">'
            f'<h2>{e(item["name"])} {e(symbol)}</h2><p class="etf-caption">{e(fund)} {e(fund_name)}'
            f' · {e(points[0][0])} ～ {e(points[-1][0])}</p><div class="etf-history-kpis">'
            + metric("最近揭露持有張數", lots_text(points[-1][1]) + " 張")
            + metric("收盤價" + (f" · {close_day[5:]}" if close_day else ""), format_value(last_close))
            + '</div>' + cost_link + '</section><section class="etf-position-history"><h3>持股走勢</h3>'
            + charts
            + '</section><section class="etf-position-history"><h3>持股異動紀錄</h3>'
            + table(headings, changed)
            + f'<details class="etf-full-disclosure"><summary>查看全部 {len(events)} 期持股揭露</summary>'
            + table(headings, (row for _, row in reversed(events))) + '</details>'
            + '<p class="etf-caption">日期為投信揭露的持股基準日。缺期時走勢斷線。'
              '持股異動可能包含申贖或公司行動。</p></section></section>')


def constituent_cost_cell(item, basis, research):
    ledger = ((research.get("ledgers") or {}).get(item["code"]) or {}).get("current") or {}
    aligned = (research.get("basis") == basis and ledger.get("day") == basis
               and number(ledger.get("shares")) == number(item["shares"]))
    cost = number(ledger.get("average")) if aligned else None
    coverage = number(ledger.get("coverage")) if aligned else None
    priced = cost is not None and cost > 0 and coverage is not None and 0 < coverage <= 100
    amount = format_value(cost) if priced else "—"
    caption = f"覆蓋 {coverage:.1f}%" if priced else "成本未知" if aligned else "待同步"
    return f'<td class="etfi-constituent-cost"><strong>{amount}</strong><small>{caption}</small></td>'


def render_detail(code, data, holdings, distributions, today, industry=None, *,
                  holdings_day=None, previous_day=None, audit=None, initial_tab="overview", research=None, leader_html=""):
    from etf_issuer_holdings import has_reader, issuer_url
    from active_etf_intelligence_ui import detail_research_links

    p = data["products"][code]
    q = data.get("quotes", {}).get(code, {})
    points = data.get("history", {}).get(code, [])
    nav = next((row for row in reversed(points) if row["day"] == q.get("day")), {})
    latest_nav = data.get("published_nav", {}).get(code) or nav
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

    quote_link = "/web/stock-analysis?" + urlencode({"code": code})
    current = holdings[-1] if holdings else None
    official_size = current.get("net_assets") if current and current["day"] == q.get("day") else None
    overview = '<div class="etf-metrics">' + "".join([
        metric("收盤價", format_value(q.get("close"))),
        metric("漲跌幅", f'<span class="{tone(q.get("pct"))}">{signed(q.get("pct"))}</span>'),
        metric("收盤折溢價", signed(nav.get("premium"))),
        metric("成交金額", money(q.get("turnover"))),
        metric("每單位淨值", format_value(latest_nav.get("nav"), 4)),
        metric("基金淨資產" if official_size is not None else "基金規模估算",
               money(official_size if official_size is not None else latest_nav.get("size"))),
    ]) + '</div>'
    overview += (f'<p class="etf-caption">行情 {e(q.get("day") or "待更新")} · 淨值揭露 '
                 f'{e(latest_nav.get("day") or "待更新")}'
                 f'{" · 投信投顧公會" if latest_nav.get("source") == SITCA_NAV else ""}</p>'
                 f'<a data-app-nav="1" href="{e(quote_link)}">看個股概況與 K 線 ›</a>')
    if p.get("kind") != "債券":
        overview += detail_research_links(code, research or {})
    panel("overview", overview + leader_html)
    by_day = {item["day"]: item for item in holdings}
    report = by_day.get(holdings_day)
    old = by_day.get(previous_day)
    bonded = bool((report or current or {}).get("unit") == "face_value")
    history_enabled = not bonded
    show_cost = history_enabled and p.get("kind") == "台股"
    if not (audit and audit.get("changes") is not None and report and old
            and report.get("unit", "shares") == old.get("unit", "shares")):
        old = None
    changes = holding_changes(old, report) if old else []
    quantity_scale = 1 if bonded else 1000
    quantity_title = "面額" if bonded else "張數"
    quantity_note = "持債面額" if bonded else "持股股數"
    position_title = "債券成分" if bonded else "成分股"
    empty = f"兩期揭露的{quantity_note}相同。" if old else "當期或上一交易日持股未存齊，或揭露單位不同。"
    disclosure = f'{previous_day} → {holdings_day}' if holdings_day and previous_day else "持股揭露待更新"
    summary = report_summary(data, code, holdings_day, previous_day, official_size=(report or {}).get("net_assets"),
                             previous_official_size=(old or {}).get("net_assets"))
    panel("daily",
          '<section class="etf-report"><div class="etf-section-heading"><div><h3>持股異動日報</h3>'
          f'<p>{e(disclosure)}</p></div></div>{render_disclosure(audit or {}, holdings_day, previous_day)}'
          + summary + report_counters(changes, bool(old)) +
          '<div class="etf-section-heading etf-holdings-heading"><h3>異動明細</h3>'
          f'<span>{f"共 {len(changes)} 檔" if old else "待比對"}</span></div>'
          + report_table(changes, bonded, empty) +
          f'<p class="etf-caption">以投信兩期揭露的{quantity_note}比對。{REPORT_COMPARISON}</p></section>')
    if current:
        holdings_rows = sorted(current["rows"].values(), key=lambda x: (-x["weight"], x["code"]))
        allocation_values = [(row["name"], row["weight"]) for row in holdings_rows]
        allocation_html = allocation(allocation_values, position_title, morph=True)
        allocation_strip = allocation(allocation_values, position_title, strip=True)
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
            symbol = e(item.get("display_code", item["code"]))
            label = f"{name}<small>{symbol}</small>"
            row_attr = ""
            cost_cell = '<td class="etf-cost" aria-label="持有成本尚未提供">—</td>'
            if history_enabled:
                href = url(code, tab="holdings", holding=item["code"])
                row_attr = ' class="etf-holding-row"'
                label = (f'{name}<small>{symbol} <span aria-hidden="true">›</span></small>'
                         f'<a class="etf-holding-row-link" data-app-nav="1" href="{e(href)}" '
                         f'aria-label="{name} {symbol} 持股紀錄"></a>')
                cost_cell = constituent_cost_cell(item, current["day"], research or {}) if show_cost else ""
            rows.append(
                f'<tr{row_attr}><th scope="row">{label}</th><td>{lots}</td>'
                f'<td class="etf-weight"><b>{weight:.2f}%</b>'
                f'<span class="etf-weight-track" aria-hidden="true"><i style="width:{min(weight, 100):.2f}%"></i></span></td>'
                f'{cost_cell}</tr>'
            )
        history_html = ""
        if history_enabled:
            former = {symbol: item for snapshot in holdings if snapshot.get("unit", "shares") == "shares"
                      for symbol, item in snapshot["rows"].items() if symbol not in current["rows"]}
            if former:
                links = "".join(f'<li><a data-app-nav="1" href="{e(url(code, tab="holdings", holding=symbol))}">'
                                f'{e(item["name"])} {e(symbol)}</a></li>' for symbol, item in sorted(former.items()))
                history_html += f'<details class="etf-former-holdings"><summary>查看曾持有的個股</summary><ul>{links}</ul></details>'
        cost_note = ('<p class="etf-caption etfi-cost-note">覆蓋率是目前持股中能估算成本的比例。成本只計入這部分。</p>'
                     if show_cost else "")
        headings = ("標的" if bonded else "成分股", quantity_title, "權重")
        layout = ""
        if show_cost:
            headings += ("估算成本",)
            layout = " etf-holdings-with-cost"
        elif bonded:
            headings += ("持有成本",)
        else:
            layout = " etf-holdings-with-history"
        panel("holdings",
              f'<section class="etf-composition"><div class="etf-section-heading"><div><h3>{position_title}配置</h3>'
              f'<p>投信揭露 <time datetime="{e(current["day"])}">{e(current["day"])}</time></p></div>'
              f'<a href="{e(current["source"])}">{holdings_source_label(current["source"])} ↗</a></div>{controls}{chart_html}</section>'
              f'<div class="etf-section-heading etf-holdings-heading"><h3>{position_title}明細</h3><span>{len(rows)} 檔</span></div>'
              + cost_note + f'<div class="etf-holdings-list">{allocation_strip}<div class="etf-holdings-table{layout}">' + table(
                  headings, rows, last_note="元／股" if show_cost else None)
              + '</div></div>' + history_html)
    else:
        source = issuer_url(code, p.get("name") or "")
        status = ("尚未取得通過驗證的投信揭露，可稍後查看。" if has_reader(p.get("name") or "")
                  else "這家投信的持股暫時需要到官網查詢。")
        panel("holdings", f'<p>{status}</p>' +
              (f'<a href="{e(source)}">投信原始公告 ↗</a>' if source else ""))
    panel("dividend", render_dividend((distributions or {}).get("records", []), points, q, data.get("close_day"), today))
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
        if latest_nav:
            basis = e(latest_nav["day"])
            value = format_value(latest_nav["nav"], 4)
            panel("nav", f'<p>最新可用淨值 {value} 元 · {basis}。同日收盤待配對，折溢價留空。</p>')
        else:
            panel("nav", '<p>目前尚未取得可用淨值。</p>')
    subtitle = " · ".join(filter(None, (p.get("market"), p.get("kind"), p.get("manager"))))
    back_url = ("/web/active-etf?" + urlencode({"view": "reports", "date": holdings_day})
                if initial_tab == "daily" and holdings_day else url())
    back_label = "操作日報清單" if initial_tab == "daily" else "主動 ETF 清單"
    return (f'<section class="active-etf active-etf-detail"><a class="active-etf-back" data-app-nav="1" href="{back_url}">‹ {back_label}</a>'
            f'<header class="active-etf-head"><div><small>{e(code)} · {e(subtitle)}</small><h2>{e(p["name"])}</h2></div>'
            f'<div class="etf-header-quote"><b>{format_value(q.get("close"))}</b><small class="{tone(q.get("pct"))}">{signed(q.get("pct"))}</small></div></header>'
            f'<nav class="active-etf-panels" aria-label="ETF 明細">{buttons}</nav>{"".join(panels)}</section>')
