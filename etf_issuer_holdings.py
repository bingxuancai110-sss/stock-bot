"""Read public holdings from ETF issuers and normalize to dated positions."""
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha1
from html import unescape
from io import BytesIO
from html.parser import HTMLParser
from math import isfinite
import csv
import json
import re
from urllib.parse import urlencode
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile, is_zipfile

import requests

UA = {"User-Agent": "StockBot ETF disclosure reader/1.0"}
CTBC = "https://www.ctbcinvestments.com"
CAPITAL = "https://www.capitalfund.com.tw"
FHW = "https://www.fhtrust.com.tw"
NOMURA = "https://www.nomurafunds.com.tw"
FIRST = "https://www.fsitc.com.tw"
ESUN = "https://www.esunam.com"
ALLIANZ = "https://etf.allianzgi.com.tw"
AB = "https://webapi.alliancebernstein.com/v2/funds/tw/zh-tw/investor"
FUBON = "https://websys.fsit.com.tw/FubonETF/Trade/Assets.aspx"
KGI = "https://www.kgifund.com.tw/Fund/Detail?fundID=J024"
SINOPAC = "https://sitc.sinopac.com/SinopacEtfs/Etfs/SinglePcf/"
TAISHIN = "https://www.tsit.com.tw/ETF/Home/ETFSeriesDetail/"
YUANTA = "https://www.yuantaetfs.com/tradeInfo/pcf/"
SCHRODERS = ("https://www.schroders.com/zh-tw/tw/individual/fund-centre/etf/?"
             "channel=etf&clientId=schdr&clientVersion=v1&externalId=SCHDR_F00002KHVY&fundName=AIETF"
             "&language=zh-tw&location=tw&r=%2Ffund%2FSCHDR_F00002KHVY%2F")
BLACKROCK = "https://www.blackrock.com/tw/products/349339/fund"
MEGA = "https://www.megafunds.com.tw/MEGA/etf/trade_pcf.aspx"
JPM = "https://am.jpmorgan.com/tw/zh/asset-management/twetf/"
CATHAY_API = "https://cwapi.cathaysite.com.tw/api"
PUBLIC_HOLDINGS = "https://popostock.cc/etf/"
# MoneyDJ 的完整持股頁是第二個備用來源；只用在台股型，非台股掛牌代號視為網站標錯。
MONEYDJ = "https://www.moneydj.com/ETF/X/Basic/Basic0007B.xdjhtm?etfid="
PUBLIC_HOLDINGS_CODES = {"00400A", "00996A"}
PUBLIC_SOURCES = (PUBLIC_HOLDINGS, MONEYDJ)


def request(url, *, params=None, form=None, payload=None, session=None, headers=None):
    client = session or requests
    opts = {"params": params, "headers": {**UA, **(headers or {})}, "timeout": (4, 8)}
    response = (client.post(url, data=form, json=payload, **opts)
                if form is not None or payload is not None else client.get(url, **opts))
    response.raise_for_status()
    return response


def decode(response):
    value = response.json()
    return json.loads(value) if isinstance(value, str) else value


def numeric(raw):
    try:
        value = float(str(raw).replace(",", "").strip().rstrip("%"))
        return value if isfinite(value) else None
    except (ValueError, TypeError):
        return None


def disclosure_day(raw):
    text = str(raw or "").strip()
    epoch = re.fullmatch(r"/Date\((\d+)(?:[+-]\d{4})?\)/", text)
    if epoch:
        taipei = timezone(timedelta(hours=8))
        return datetime.fromtimestamp(int(epoch[1])/1000, taipei).date().isoformat()
    ymd = re.match(r"^(\d{3,4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)", text)
    mdy = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)", text)
    if ymd:
        year, month, day = map(int, ymd.groups())
        return date(year + 1911 if year < 1000 else year, month, day).isoformat()
    if mdy:
        month, day, year = map(int, mdy.groups())
        return date(year, month, day).isoformat()
    return None


def ticker_key(ticker, name):
    """不同公司撞到同一個代號時的識別碼（例：西班牙與法國都有 SAN）。"""
    return f"{ticker}:{sha1(name.encode()).hexdigest()[:6].upper()}"


def align_shared_tickers(snapshot, previous):
    """沿用上一期的識別碼，撞號的其中一檔進出時，另一檔不會被看成換了股票。"""
    if not previous:
        return snapshot
    known = {(row.get("display_code", key), row["name"]): key for key, row in previous["rows"].items()}
    rows = {}
    for key, row in snapshot["rows"].items():
        ticker = row.get("display_code", key)
        if row["name"] == key and key in previous["rows"]:
            row = {**row, "name": previous["rows"][key]["name"]}
        kept = known.get((ticker, row["name"]), key)
        if kept != key and ":" in kept + key:
            key = kept
            row = {**row, "code": key}
            if ":" in key:
                row["display_code"] = ticker
            else:
                row.pop("display_code", None)
        rows[key] = row
    return {**snapshot, "rows": rows}


def normalize(source, ref_day, entries, size=None, unit="shares", *, shared_tickers=False):
    day = disclosure_day(ref_day)
    if not day:
        return None
    result = {}
    entries = [(str(row[0] or "").strip().upper(), *row[1:4]) for row in entries]
    shared = set()
    if shared_tickers:
        names = {}
        for code, name, *_ in entries:
            names.setdefault(code, set()).add(str(name or code).strip())
        shared = {code for code, seen in names.items() if len(seen) > 1}
    for code, name, shares, weight in entries:
        if re.fullmatch(r"\d{4,6}[A-Z]? TT", code):
            code = code[:-3]
        ticker = None
        if code in shared:
            ticker, code = code, ticker_key(code, str(name or code).strip())
        shares, weight = numeric(shares), numeric(weight)
        if not code or code in result or shares is None or shares <= 0 or weight is None or not 0 <= weight <= 100:
            return None
        result[code] = {"code": code, "name": str(name or code).strip(), "shares": shares, "weight": weight}
        if ticker:
            result[code]["display_code"] = ticker
    if not result or not 50 <= sum(row["weight"] for row in result.values()) <= 105:
        return None
    return {"day": day, "source": source, "rows": result, "net_assets": numeric(size), "unit": unit}


def dated_candidates(today, exact=False):
    return (d for back in range(1 if exact else 8) if (d := today - timedelta(days=back)).weekday() < 5)


def basket_dates(today, exact=False):
    """Dates to ask 野村／安聯 for when the holdings at `today`'s close are wanted.

    Both sites file a basket under the trading day it applies to, and that basket
    lists the holdings at the previous trading day's close (Date=12/18 gives the
    12/17 holdings). The next day's basket is posted in the afternoon (野村 by
    16:30), so ask for the next weekdays first; up to three of them covers a
    one- or two-day holiday. Until it is posted, fall back to the older baskets.
    """
    ahead = [d for step in range(1, 6) if (d := today + timedelta(days=step)).weekday() < 5][:3]
    return ahead if exact else ahead + list(dated_candidates(today))


@lru_cache(maxsize=12)
def directory(issuer, asof):
    if issuer == "群益":
        rows = decode(request(CAPITAL + "/CFWeb/api/etf/items", payload={})).get("data", [])
        return {str(x["stockNo"]).strip(): x["fundNo"] for x in rows if x.get("stockNo") and x.get("fundNo")}
    if issuer == "復華":
        rows = decode(request(FHW + "/api/fundList", params={"ec001": 3})).get("result", [])
        return {str(x["etf002"]).strip(): x["fundID"] for x in rows if x.get("etf002") and x.get("fundID")}
    if issuer == "國泰":
        rows = decode(request(CATHAY_API + "/ETF/GetETFList", params={"FundType": "", "PerPageCount": 9999, "status": 1})).get("result") or []
        return {str(x["stockCode"]).strip(): x["fundCode"] for x in rows if x.get("stockCode") and x.get("fundCode")}
    if issuer == "玉山":
        rows = decode(request(ESUN + "/ETFAPI/GetETFFundSelectList", payload={"TypeID": 5542})).get("Entries", [])
        return {str(x["FundShortName"]).strip(): x["FundNo"] for x in rows if x.get("FundShortName") and x.get("FundNo")}
    return {}


def capital(code, name, today):
    fund = directory("群益", today).get(code)
    if not fund:
        return None
    api = CAPITAL + "/CFWeb/api/etf/buyback"
    data = decode(request(api, payload={"fundId": fund})).get("data") or {}
    meta = data.get("pcf") or {}
    return normalize(CAPITAL, meta.get("date2"), ((r["stocNo"], r["stocName"], r["share"], r["weight"])
                     for r in data.get("stocks", [])), meta.get("nav"))


def nomura(code, name, today, *, exact=False):
    api = NOMURA + "/API/ETFAPI/api/Fund/GetFundTradeInfo"
    for day in basket_dates(today, exact):
        data = decode(request(api, payload={"Type": 1, "Keyword": "", "FundNo": code, "Date": day.isoformat()}))
        detail = data.get("Entries") or {}
        if detail.get("Stocks"):
            return normalize(NOMURA + "/ETFWEB", detail.get("CNavDtStr"),
                             ((r["CStockCode"], r["CStockName"], r["CQuantity"], r["CWeightsPct"])
                              for r in detail["Stocks"]), detail.get("CAnceTotalAv"))


def fuhhwa(code, name, today, *, exact=False):
    fund = directory("復華", today).get(code)
    if not fund:
        return None
    for day in dated_candidates(today, exact):
        params = {"fundID": fund, "qDate": day.strftime("%Y/%m/%d")}
        items = decode(request(FHW + "/api/assets", params=params)).get("result") or []
        if items:
            item = items[0]
            bond = code.endswith("D")
            kinds = {"債券", "國外債券"} if bond else {"股票"}
            rows = [x for x in (item.get("detail") or []) if x.get("ftype") in kinds and x.get("stockid")]
            if not rows:
                continue
            return normalize(FHW, item.get("dDate"),
                             ((row["stockid"], row["stockname"], row["qshare"], row["prate_addaccint"]) for row in rows),
                             item.get("pcf_FundNav"), "face_value" if bond else "shares")


def ctbc(code, name, today, *, exact=False):
    bond = code.endswith("D")
    asset_class = "BOND" if bond else "STOCK"
    with requests.Session() as session:
        auth = decode(request(CTBC + "/API/home/AuthToken", params={"token": "www.ctbcinvestments.com"},
                              payload={}, session=session))
        params = {"token": auth["Data"]["token"]}
        result = decode(request(CTBC + "/API/etf/ETFList", params=params, payload={}, session=session)).get("Data") or []
        rows = result.get("Data", []) if isinstance(result, dict) else result
        fund = next((x.get("FID") for x in rows if x.get("ETF_ID") == code), None)
        if not fund:
            return None
        for day in dated_candidates(today, exact):
            response = decode(request(CTBC + "/API/etf/ETFHoldingWeight", params=params,
                                      payload={"FID": fund, "StartDate": day.isoformat()}, session=session))
            data = response.get("Data") or {}
            assets = data.get("FundAssets") or []
            groups = [g for g in data.get("FundAssetsDetail", []) if g.get("Code") == asset_class]
            if assets and groups and groups[0].get("Data"):
                item = assets[0]
                return normalize(CTBC, item.get("資料日期"),
                                 ((r["code_"], r["name_"], r["qty_"], r["weights_"]) for r in groups[0]["Data"]),
                                 item.get("基金淨資產"), "face_value" if bond else "shares")


def dynamic_stock_rows(detail):
    for table in detail.get("DynamicTableData", []):
        if not str(table.get("TableTitle") or "").startswith("股票"):
            continue
        labels = [str(col.get("Name") or "").strip() for col in table.get("Columns", [])]
        if all(label in labels for label in ("股票代號", "股票名稱", "股數", "權重(%)")):
            indexes = [labels.index(label) for label in ("股票代號", "股票名稱", "股數", "權重(%)")]
            return [tuple(row[i] for i in indexes) for row in table.get("Rows", [])]
        return [tuple(row[1:5]) for row in table.get("Rows", []) if len(row) >= 5]
    return []


def esun(code, name, today):
    fund = directory("玉山", today).get(name)
    if not fund:
        return None
    response = request(ESUN + "/ETFAPI/GetFundTradeInfo", payload={"FundNo": fund, "Date": None},
                       headers={"Referer": ESUN + "/ETF/trad-info"})
    detail = decode(response).get("Entries") or {}
    if str(detail.get("CFundShortName") or "").strip() != name:
        return None
    return normalize(ESUN + "/ETF/trad-info", detail.get("CNavDt"), dynamic_stock_rows(detail),
                     detail.get("CAnceTotalAv"))


def allianz(code, name, today, *, exact=False):
    api = ALLIANZ + "/webapi/api"
    page = ALLIANZ + "/list-trade"
    with requests.Session() as session:
        request(page, session=session)
        token = decode(request(api + "/AntiForgery/GetAntiForgeryToken", session=session))["token"]
        headers = {"X-XSRF-TOKEN": token, "Referer": page}
        types = decode(request(api + "/Category/GetFundTypeDropdownOptions", payload={},
                               session=session, headers=headers)).get("Entries") or []
        group = next((x["Id"] for x in types if "主動" in str(x.get("Name") or "")), None)
        if group is None:
            return None
        funds = decode(request(api + "/Category/GetFundDropdownOptions", payload={"TypeId": group},
                               session=session, headers=headers)).get("Entries") or []
        fund = next((x["FundNo"] for x in funds if str(x.get("SecuritiesCode") or "").strip() == code), None)
        if not fund:
            return None
        for day in basket_dates(today, exact):
            result = decode(request(api + "/Fund/GetFundTradeInfo", session=session, headers=headers,
                                    payload={"Type": 1, "FundNo": fund, "Keyword": "", "Date": day.isoformat()}))
            detail = result.get("Entries") or {}
            rows = dynamic_stock_rows(detail)
            if rows:
                return normalize(page, detail.get("CNavDt"), rows, detail.get("CAnceTotalAv"))


def firstsec(code, name, today):
    fid = {"00994A": "182", "00408A": "183"}.get(code)
    if not fid:
        return None
    source = FIRST + "/FundDetail.aspx?" + urlencode({"ID": fid})
    response = request(FIRST + "/WebAPI.aspx/Get_hd",
                       payload={"pStrFundID": fid, "pStrDate": ""}, headers={"Referer": source})
    rows = json.loads(decode(response)["d"])
    stocks = [row for row in rows if str(row.get("group")) == "1" and row.get("A")]
    days = {row.get("sdate") for row in stocks}
    if len(days) == 1:
        return normalize(source, days.pop(), ((r["A"], r["B"], r["D"], r["C"]) for r in stocks))


def isin(code):
    body = "TW000" + code
    digits = "".join(str(int(ch, 36)) for ch in body)
    total = 0
    for i, digit in enumerate(reversed(digits)):
        value = int(digit) * (2 if i % 2 == 0 else 1)
        total += value if value < 10 else value - 9
    return body + str((-total) % 10)


def alliance(code, name, today):
    path = f"{AB}/{isin(code)}"
    basket = decode(request(path + "/basket"))
    payload = decode(request(path + "/holdings", params={"date": basket["asOfDate"]}))
    category = "holdings-section-bond" if code.endswith("D") else "holdings-section-equity"
    for group in payload.get("domesticHoldings") or []:
        if group.get("holdingCategory") != category:
            continue
        return normalize("https://www.abfunds.com.tw/", group.get("asOfDate"),
                         ((r["holdingCode"], r["holding"], r["holdingShares"], r["holdingPerc"])
                          for r in group.get("holdings", [])), None,
                         "face_value" if code.endswith("D") else "shares")


class TableRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.row is not None and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        if tag == "tr" and self.row:
            self.rows.append(self.row)
            self.row = None


def html_stocks(markup, code_index, name_index, shares_index, weight_index):
    parser = TableRows()
    parser.feed(markup)
    top = max(code_index, name_index, shares_index, weight_index)
    return [(r[code_index], r[name_index], r[shares_index], r[weight_index]) for r in parser.rows
            if len(r) > top and re.fullmatch(r"[0-9A-Z][0-9A-Z./-]{0,14}(?:\s+[A-Z]{1,4})?", r[code_index])
            and numeric(r[shares_index]) is not None and numeric(r[weight_index]) is not None]


def html_issuer(code, name, today, issuer):
    if issuer == "台新":
        source = TAISHIN + code
    elif issuer == "永豐":
        source = SINOPAC + code
    elif issuer == "富邦":
        source = FUBON + "?" + urlencode({"stkId": code, "lan": "TW"})
    else:
        if code != "00407A":
            return None
        source = KGI
    markup = unescape(request(source).text)
    if issuer == "台新":
        matched = re.search(r'id="NAV_DATE"[^>]*value="([^"]+)"', markup)
        at = markup.find("股數")
        fragment = markup[at:markup.find("</table>", at)] if at >= 0 else ""
    elif issuer == "凱基":
        matched = re.search(r"持股比重(?:<[^>]*>|\s)*\((\d{4}/\d{2}/\d{2})\)", markup)
        begin = markup.find("股票代號", matched.end()) if matched else -1
        end = markup.find("股票代號", begin + 1)
        fragment = markup[begin:end if end > begin else None] if begin >= 0 else ""
    elif issuer == "永豐":
        matched = re.search(r"資料日期[：:]\s*(\d{4}/\d{1,2}/\d{1,2})", markup)
        begin = markup.find("證券代碼")
        end = markup.find("證券代碼", begin + 1)
        fragment = markup[begin:end if end > begin else None] if begin >= 0 else ""
    else:
        matched = re.search(r"資料日期[：:]\s*(\d{4}/\d{1,2}/\d{1,2})", markup)
        begin = markup.find("債券代碼" if code.endswith("D") else "股票代碼")
        fragment = markup[begin:markup.find("</table>", begin)] if begin >= 0 else ""
    if matched:
        return normalize(source, matched[1], html_stocks(fragment, 0, 1, 2, 4 if issuer == "富邦" else 3),
                         unit="face_value" if code.endswith("D") else "shares")

def parse_public_holdings(markup, source, code, today):
    heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup, re.S | re.I)
    if not heading or not re.match(re.escape(code) + r"(?![A-Z0-9])",
                                   unescape(re.sub(r"<[^>]*>", "", heading[1])).strip()):
        return None
    # The full holdings section carries its own as-of date, independent of the price and flow tables.
    section = re.search(r"完整持股\s*[（(]\s*(\d{4}/\d{2}/\d{2})\s*[，,]\s*共\s*(\d+)\s*檔\s*[）)]",
                        markup)
    if not section or not (basis := disclosure_day(section[1])) or basis > today.isoformat():
        return None
    table = re.search(r"<table\b[^>]*>.*?</table>", markup[section.end():], re.S | re.I)
    if not table:
        return None

    parser = TableRows()
    parser.feed(table[0])
    if not parser.rows or parser.rows[0] != ["#", "股票", "代號", "權重", "股數"]:
        return None
    body = parser.rows[1:]
    if len(body) != int(section[2]) or any(
            len(row) != 5 or not re.fullmatch(r"\d{4}[A-Z]?", row[2])
            or not re.fullmatch(r"\d+(?:\.\d+)?%", row[3])
            or not re.fullmatch(r"[\d,]+", row[4]) for row in body):
        return None
    return normalize(source, basis, ((row[2], row[1], row[4], row[3]) for row in body))


def read_public_holdings(code, today):
    source = f"{PUBLIC_HOLDINGS}{code}/"
    return parse_public_holdings(request(source).text, source, code, today)


def parse_moneydj(markup, source, code, today):
    if f"({code}.TW)-全部持股" not in markup:
        return None
    basis = re.search(r"資料日期[：:]\s*(\d{4}/\d{2}/\d{2})", markup)
    start = markup.find("MainContent_stable3")
    if not basis or start < 0 or not (day := disclosure_day(basis[1])) or day > today.isoformat():
        return None
    table = markup[start:markup.find("</table>", start)]
    rows = re.findall(r'<td class="col05">(.*?)</td><td class="col06">(.*?)</td><td class="col07">(.*?)</td>',
                      table, re.S)
    # 表格每一列都要讀得懂，少一列就整份不用。
    if len(rows) != table.count("<tr") - 1:
        return None
    entries = []
    for cell, weight, shares in rows:
        title = unescape(re.sub(r"<[^>]*>", "", cell)).strip()
        if title.endswith(".TF)"):  # 期貨不算持股
            continue
        matched = re.fullmatch(r"(.+?)\((\d{4}[A-Z]?)\.([A-Z]+)\)", title)
        if not matched:
            return None
        name, symbol, market = matched.groups()
        entries.append((symbol, name if market in {"TW", "TWO"} else symbol, shares, weight))
    return normalize(source, day, entries)


def read_moneydj(code, today):
    source = f"{MONEYDJ}{code}.TW"
    # 網站沒有回報編碼，直接用 UTF-8 解，避免中文變亂碼。
    return parse_moneydj(request(source).content.decode("utf-8", "replace"), source, code, today)


def holdings_source_label(source):
    return "公開持股彙整" if source.startswith(PUBLIC_SOURCES) else "投信原始公告"


def mega(code, name, today):
    with requests.Session() as session:
        page = request(MEGA, session=session).text
        prefix = "ctl00$ContentPlaceHolder1$"
        options = re.search(r'name="' + re.escape(prefix) + r'fund_id"[^>]*>(.*?)</select>', page, re.S)
        if not options:
            return None
        fund = next((fid for fid, label in re.findall(r'<option[^>]*value="([^"]+)"[^>]*>([^<]*)', options[1])
                     if label.strip().startswith(name.removeprefix("主動"))), None)
        if not fund:
            return None
        form = dict(re.findall(r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', page))
        form.update({prefix + "category_id": "", prefix + "fund_id": fund, prefix + "button1": "查 詢"})
        page = request(MEGA, form=form, session=session, headers={"Referer": MEGA}).text
    title = re.search(r"股票代號[：: ]+(" + re.escape(code) + r")\b", page)
    if not title:
        return None
    rows = html_stocks(page[title.end():], 0, 1, 2, 3)
    after = re.sub(r"<[^>]*>", " ", unescape(page[title.end():title.end()+20000]))
    dates = re.findall(r"\d{4}/\d{2}/\d{2}", after)
    # The first date heads the creation/redemption announcement. The next
    # date is the explicitly printed asset basis date.
    if len(dates) >= 2:
        return normalize(MEGA, dates[1], rows)


def cathay(code, name, today, *, exact=False):
    """國泰投信官網「投資組合」：每日完整持股（股數＋權重），以 GetETFAssets 的 preDate 確認資料日。

    GetETFDetailStockList 對未來的平日會回最近一份持股，所以先問淨資產 API 的資料日，
    與查詢日相同才採用，避免把舊持股標成新日期。
    """
    fund = directory("國泰", today.isoformat()).get(code)
    if not fund:
        return None
    for day in dated_candidates(today, exact):
        params = {"FundCode": fund, "SearchDate": day.isoformat(), "status": 1}
        assets = decode(request(CATHAY_API + "/ETF/GetETFAssets", params=params)).get("result") or {}
        if disclosure_day(assets.get("preDate")) != day.isoformat():
            continue
        reply = request(CATHAY_API + "/ETF/GetETFDetailStockList", params=params)
        rows = decode(reply).get("result") or []
        snapshot = normalize(reply.url, day.isoformat(),
                             ((r.get("stockCode"), r.get("stockName"), r.get("volumn"), r.get("weights"))
                              for r in rows), assets.get("fundNav"))
        if snapshot:
            return snapshot
    return None

def jpmorgan(code, name, today, *, exact=False):
    api = "https://am.jpmorgan.com/FundsMarketingHandler/excel"
    for day in dated_candidates(today, exact):
        try:
            reply = request(api, params={"type": "holding_pcf", "cusip": isin(code), "country": "tw",
                                         "role": "twetf", "locale": "zh-TW", "date": day.isoformat()})
        except requests.HTTPError as exc:
            if exc.response.status_code in {404, 500}:
                continue
            raise
        stream = BytesIO(reply.content)
        if not is_zipfile(stream):
            continue
        with ZipFile(stream) as book:
            sheet = "xl/worksheets/sheet1.xml"
            shared = "xl/sharedStrings.xml"
            if any(book.getinfo(path).file_size > 2_000_000 for path in (sheet, shared)):
                return None
            words = ["".join(cell.itertext()) for cell in ElementTree.fromstring(book.read(shared))]
            rows = []
            for xml_row in ElementTree.fromstring(book.read(sheet)).findall(".//{*}row"):
                row = {}
                for cell in xml_row.findall("{*}c"):
                    value = cell.findtext("{*}v")
                    if value is None:
                        continue
                    column = cell.attrib["r"].rstrip("0123456789")
                    row[column] = words[int(value)] if cell.get("t") == "s" else value
                rows.append(row)
        basis = next((m[1] for row in rows for value in row.values()
                      if (m := re.fullmatch(r"基金資產\s*-\s*股票\s*\((\d{4}-\d{2}-\d{2})\)", value))), None)
        begin = next((i for i, row in enumerate(rows) if list(row.values())[:5] ==
                      ["股票代碼", "股票名稱", "股數", "金額", "權重(%)"]), None)
        if begin is not None and basis:
            records = [(r["A"], r["B"], r["C"], r["E"]) for r in rows[begin + 1:]
                       if r.get("A") and r.get("B") and numeric(r.get("C")) is not None
                       and numeric(r.get("E")) is not None]
            return normalize(reply.url, basis, records, shared_tickers=True)


def yuanta(code, name, today):
    source = YUANTA + code
    page = request(source).text
    state = re.search(r"window\.__NUXT__=\(function\(([^)]*)\).*?}}\(([^<]*)\)\);?</script>", page, re.S)
    section = re.search(r'基金權重-股票</h3>(.{0,800}?)class="each_table"', page, re.S)
    holdings = re.search(r"\bStockWeights:\[([^\]]*)\]", page)
    if not state or not section or not holdings:
        return None
    basis = re.search(r"\d{4}/\d{2}/\d{2}", section[1])
    if not basis:
        return None
    # Nuxt shares scalar values through aliases. Decode only literals and
    # positional references from the published state, without evaluating JS.
    token = r'"(?:\\.|[^"\\])*"|[^,]+'
    aliases = state[1].split(",")
    values = re.findall(token, state[2])
    if len(aliases) != len(values):
        return None
    mapping = dict(zip(aliases, values))

    def scalar(raw):
        value = mapping.get(raw.strip(), raw.strip())
        return json.loads(value) if value.startswith('"') else value

    field = re.compile(r'(\w+):("(?:\\.|[^"\\])*"|[^,]+)')
    entries = []
    raw_rows = holdings[1].removeprefix("{").removesuffix("}").split("},{")
    for raw in raw_rows:
        row = dict(field.findall(raw))
        if not {"code", "name", "qty", "weights"} <= row.keys():
            return None
        entries.append(tuple(scalar(row[key]) for key in ("code", "name", "qty", "weights")))
    return normalize(source, basis[0], entries)


def blackrock(code, name, today):
    if code != "00985D":
        return None
    reply = request(BLACKROCK + "/1480664180144.ajax",
                    params={"dataType": "fund", "fileName": code + "_holdings", "fileType": "csv"})
    lines = reply.content.decode("utf-8-sig").splitlines()
    basis = re.fullmatch(r'截至,"(\d{4})年(\d{1,2})月(\d{1,2})日"', lines[0]) if lines else None
    start = next((i for i, line in enumerate(lines) if line.startswith("Ticker,Name,Sector,")), None)
    if not basis or start is None:
        return None
    entries = []
    for row in csv.DictReader(lines[start:]):
        sector = row.get("Sector") or ""
        if "債券" not in sector or row.get("Maturity") in {None, "-", ""}:
            continue
        maturity = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", row["Maturity"])
        if not maturity:
            return None
        security = (f'{row["Ticker"]} {date(*map(int, maturity.groups())).isoformat()} '
                    f'{row["Coupon (%)"]}% {row["Market Currency"]} {row["Effective Date"]} {row["Name"]}')
        label = f'{row["Name"]} · {row["Coupon (%)"]}% · {date(*map(int, maturity.groups())).isoformat()}'
        entries.append((security, label, row["Par Value"], row["Weight (%)"]))
    snapshot = normalize(BLACKROCK, date(*map(int, basis.groups())).isoformat(), entries, unit="face_value")
    if snapshot:
        for row in snapshot["rows"].values():
            row["display_code"] = row["code"].split(" ", 1)[0]
    return snapshot


def schroders(code, name, today):
    if code != "00419A":
        return None
    api = "https://fev2-vite.schdr.eu-central-1.isgdigital.com/api/v1/getEtfPcfAndFundHoldings"
    data = decode(request(api, params={"isin": isin(code), "externalId": "SCHDR_F00002KHVY",
                                       "location": "tw", "channel": "etf", "language": "zh-tw"}))
    detail = data.get("fxPcfSubscriptionRedemptionSection") or {}

    def plain(value):
        return unescape(re.sub(r"<[^>]*>", "", str(value))).strip()

    assets = next((item for item in detail.get("subscriptionRedemption", {}).get("items", [])
                   if item.get("attribute") == "netAssets"), {})
    dated = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", str(assets.get("asOfDate", "")))
    stocks = next((g for g in detail.get("holdings", {}).get("groups", [])
                   if unescape(g.get("title", "")) == "股票"), {})
    if not dated or [unescape(x) for x in stocks.get("columns", [])] != [
        "股票代號", "股票名稱", "股數", "總金額", "權重 (%)"
    ]:
        return None
    day, month, year = map(int, dated.groups())
    total = numeric(plain(assets.get("value", "")).removeprefix("新台幣").strip())
    rows = []
    for code, label, shares, _, weight in stocks.get("rows", []):
        tw_code = re.fullmatch(r"([0-9A-Z]{4,6})\.(?:TW|TWO)", plain(code))
        if not tw_code:
            return None
        rows.append((tw_code[1], plain(label), plain(shares), plain(weight)))
    return normalize(SCHRODERS, date(year, month, day).isoformat(), rows, total)


HOME = {
    "統一": "https://www.ezmoney.com.tw/ETF",
    "群益": CAPITAL, "野村": NOMURA + "/ETFWEB", "復華": FHW + "/ETF",
    "中信": CTBC, "玉山": ESUN + "/ETF/trad-info", "安聯": ALLIANZ + "/list-trade",
    "第一金": FIRST, "聯博": "https://www.abfunds.com.tw/", "台新": TAISHIN,
    "永豐": SINOPAC, "富邦": FUBON, "凱基": KGI, "兆豐": MEGA, "元大": YUANTA,
    "國泰": "https://www.cathaysite.com.tw/ETF/product", "摩根": JPM, "施羅德": SCHRODERS,
    "貝萊德": BLACKROCK,
}

READERS = {"群益": capital, "野村": nomura, "復華": fuhhwa, "中信": ctbc, "玉山": esun,
           "安聯": allianz, "第一金": firstsec, "聯博": alliance, "兆豐": mega, "摩根": jpmorgan, "貝萊德": blackrock, "元大": yuanta, "施羅德": schroders, "國泰": cathay}
HTML_ISSUERS = {"台新", "永豐", "富邦", "凱基"}
DATED_ISSUERS = {"野村", "復華", "中信", "安聯", "摩根", "國泰"}


def issuer_for(name):
    base = name.removeprefix("主動")
    return next((issuer for issuer in HOME if base.startswith(issuer)), "")


def fetch_dated_holdings(code, name, day):
    issuer = issuer_for(name)
    if issuer not in DATED_ISSUERS:
        return None
    snapshot = READERS[issuer](code, name, date.fromisoformat(day), exact=True)
    return snapshot if snapshot and snapshot["day"] == day else None


def issuer_url(code, name):
    issuer = issuer_for(name)
    if issuer in {"台新", "元大", "永豐"}:
        return HOME[issuer] + code
    if issuer == "國泰" and code == "00400A":
        return "https://www.cathaysite.com.tw/fund-details/EEA"
    if issuer == "富邦":
        return FUBON + "?" + urlencode({"stkId": code, "lan": "TW"})
    return HOME.get(issuer, "")


def has_reader(name):
    issuer = issuer_for(name)
    return (issuer == "統一" or issuer in READERS or issuer in HTML_ISSUERS
            or name == "主動國泰動能高息")


def fetch_issuer(code, name, today):
    issuer = issuer_for(name)
    if issuer in HTML_ISSUERS:
        return html_issuer(code, name, today, issuer)
    reader = READERS.get(issuer)
    official = None
    if reader:
        try:
            official = reader(code, name, today)
        except requests.RequestException as exc:
            if code not in PUBLIC_HOLDINGS_CODES:
                raise
            status = getattr(exc.response, "status_code", None)
            print(f"主動 ETF {code} 投信官網讀取失敗：{type(exc).__name__} {status or ''}，改用備用來源", flush=True)
        except (IndexError, BadZipFile, ElementTree.ParseError) as exc:
            raise ValueError("Invalid public issuer disclosure") from exc
    if code not in PUBLIC_HOLDINGS_CODES or (official and official["day"] == today.isoformat()):
        return official
    best, failure = official, None
    for reader in (read_public_holdings, read_moneydj):
        if best and best["day"] == today.isoformat():
            break
        try:
            fallback = reader(code, today)
        except requests.RequestException as exc:
            print(f"主動 ETF {code} 備用來源讀取失敗：{type(exc).__name__}", flush=True)
            failure = exc
            continue
        if fallback and (not best or fallback["day"] > best["day"]):
            best = fallback
    if not best and failure:
        raise failure
    return best
