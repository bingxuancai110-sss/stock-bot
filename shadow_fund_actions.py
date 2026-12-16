"""Public exchange corporate actions collected in the Shadow Fund preflight."""

import csv
from datetime import date
from io import StringIO
from html import unescape
import re

import requests

from shadow_fund import numeric, positive

SOURCE_PREFIX = "shadow:exchange-actions:"
TWSE = "https://www.twse.com.tw/rwd/zh/"
TPEX = "https://www.tpex.org.tw/www/zh-tw/bulletin/"
MOPS = "https://mopsov.twse.com.tw/mops/web/ajax_t108sb27"
TWSE_SPLIT_NOTICE = "https://www.twse.com.tw/zh/ETFortune-institute/split"
REPORTS = {
    "twse_ex": (TWSE + "exRight/TWT49U", "twse"),
    "tpex_ex": (TPEX + "exDailyQ", "tpex"),
    "twse_reduction": (TWSE + "reducation/TWTAUU", "twse"),
    "tpex_reduction": (TPEX + "revivt", "tpex"),
    "tpex_par_value": (TPEX + "pvChgRslt", "tpex"),
    "twse_split": (TWSE + "split/TWTCAU", "twse"),
    "tpex_split": (TPEX + "etfSplitRslt", "tpex"),
    "tpex_reverse_split": (TPEX + "etfRvsRslt", "tpex"),
}


def market_date(value):
    raw = str(value or "").strip()
    parts = re.fullmatch(r"(\d{3,4})[-/年]?(\d{2})[-/月]?(\d{2})日?", raw)
    if not parts:
        return None
    year, month, day = map(int, parts.groups())
    if year < 1911:
        year += 1911
    try:
        return date(year, month, day)
    except ValueError:
        return None


def clean(value):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", str(value))).split())


def scalar(value):
    return numeric(str(value or "").strip().replace(",", ""))


def cells(fragment):
    return [clean(text) for text in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", fragment, re.I | re.S)]


def official_rows(payload, market):
    if not isinstance(payload, dict):
        raise ValueError("Unrecognized exchange report")
    if market == "twse" and payload.get("stat") != "OK":
        if "沒有符合條件" in payload.get("stat", "") or "查無資料" in payload.get("stat", ""):
            return []
        raise ValueError("TWSE report did not confirm coverage")
    if market == "tpex":
        tables = payload.get("tables")
        if not tables or not isinstance(tables[0], dict):
            raise ValueError("TPEx table is missing")
        payload = tables[0]
    fields, rows = payload.get("fields"), payload.get("data")
    if not fields or not isinstance(rows, list):
        raise ValueError("Exchange report schema changed")
    if any(not isinstance(row, list) or len(row) != len(fields) for row in rows):
        raise ValueError("Exchange report row is incomplete")
    return [dict(zip(fields, row)) for row in rows]


def tpex_csv_rows(content, session, report):
    try:
        body = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        body = content.decode("cp950")
    table = [row for row in csv.reader(StringIO(body)) if any(cell.strip() for cell in row)]
    if len(table) < 4 or len(table[1]) != 1 or len(table[-1]) != 1:
        raise ValueError("TPEx CSV is incomplete")
    date_field = "除權息日期" if report == "tpex_ex" else "恢復買賣日期"
    day_range = re.fullmatch(r"(資料日期|恢復買賣日期)[:：]([0-9/]+)至([0-9/]+)", table[1][0].strip())
    count = re.fullmatch(r"共([0-9,]+)筆", table[-1][0].strip())
    fields, data = table[2], table[3:-1]
    if (not day_range or any(market_date(value) != session for value in day_range.groups()[1:])
            or not count or int(count[1].replace(",", "")) != len(data)
            or date_field not in fields or not {"代號", "股票代號", "證券代號"}.intersection(fields)):
        raise ValueError("TPEx CSV did not confirm the requested session")
    return official_rows({"fields": fields, "data": data}, "tpex_csv")


def fetch_report_rows(session, report, url, market, get, timeout):
    formatted = session.strftime("%Y%m%d" if market == "twse" else "%Y/%m/%d")
    params = dict(startDate=formatted, endDate=formatted, response="json")
    try:
        response = get(url, params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
        rows = official_rows(payload, market)
        if market == "tpex":
            requested = session.strftime("%Y%m%d")
            if payload.get("date") != f"{requested}~{requested}":
                raise ValueError("TPEx JSON returned a different date range")
            fields = payload["tables"][0]["fields"]
            if not {"除權息日期", "恢復買賣日期"}.intersection(fields):
                raise ValueError("TPEx JSON date column is missing")
        return rows
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError):
        if market != "tpex":
            raise
    response = get(url, params={**params, "response": "csv"}, timeout=timeout)
    response.raise_for_status()
    return tpex_csv_rows(response.content, session, report)


def mops_schedule(html, session):
    results = {}
    conflicts = set()
    if not all(heading in html for heading in ("公司代號", "除息交易日", "現金股利發放日")):
        return results
    for block in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.I | re.S):
        row = cells(block)
        if len(row) != 19 or not re.fullmatch(r"[1-9][0-9]{3}", row[0]):
            continue
        code = row[0]
        if market_date(row[10]) != session or market_date(row[16]) is None or market_date(row[16]) > session:
            continue
        pay = market_date(row[11])
        if not pay or pay < session:
            continue
        amount = (scalar(row[7]) or 0) + (scalar(row[8]) or 0)
        if amount <= 0:
            continue
        entry = (amount, pay.isoformat())
        if code in results and results[code] != entry:
            conflicts.add(code)
        results[code] = entry
    return {code: entry for code, entry in results.items() if code not in conflicts}


def ex_action(row, report, detail=None):
    source, market = REPORTS[report]
    kind = row.get("權/息")
    if market == "twse" and kind == "息":
        cash = positive(scalar(row.get("權值+息值")))
        if cash:
            return {"ratio": 1, "cash": cash, "source": source}
    elif market == "twse" and detail:
        cash = units(detail.get("(每股配發現金股利)除息"))
        stock = units(detail.get("A. 按普通股股東持股比例每千股無償配股"))
        issued = units(detail.get("C. (有償) 現金增資"))
        if cash is not None and stock is not None and issued == 0 and cash >= 0 and stock >= 0 and (cash or stock):
            return {"ratio":1+stock/1000,"cash":cash,"source":TWSE+"exRight/TWT49UDetail"}
    elif market == "tpex" and kind in {"除息", "除權", "除權息"}:
        cash = scalar(row.get("現金股利"))
        stock = scalar(row.get("每仟股無償配股"))
        issued = scalar(row.get("現金增資股數"))
        reference_cash = scalar(row.get("息值"))
        if (cash is not None and stock is not None and issued == 0 and cash >= 0 and stock >= 0
                and (cash or stock) and reference_cash is not None and abs(cash-reference_cash) < .000001):
            return {"ratio": 1+stock/1000, "cash": cash, "source": source}
    return {"unverified": "複合除權、現增或現金金額待核對", "source": source}


def action_details(fragment):
    details = {}
    for group in re.findall(r"<tr\b[^>]*>(.*?)</tr>", fragment, re.I | re.S):
        values = cells(group)
        if len(values) == 2:
            details[values[0].rstrip(":：")] = values[1]
    return details


def units(value):
    match = re.match(r"^([+-]?[0-9,]+(?:\.[0-9]+)?)(?:\s|$)",clean(value))
    return scalar(match.group(1)) if match else None


def reduction(row, report, detail=None):
    source, market = REPORTS[report]
    if market == "tpex":
        detail = action_details(row.get("詳細資料", ""))
    if not detail:
        return {"unverified": "減資換股或退款條件待核對", "source": source}

    shares = units(detail.get("每壹仟股換發新股票"))
    refund = units(detail.get("每股退還股款"))
    dividend = units(detail.get("原股每股配發現金股利")) if market=="twse" else 0
    issued_key = "減資並(有償)現金增資" if market=="twse" else "現金增資總股數"
    raw_issued = detail.get(issued_key)
    issued = 0 if raw_issued == "NA" else units(raw_issued)
    if shares and 0 < shares < 1000 and refund is not None and refund >= 0 and dividend == 0 and issued == 0:
        basis = row.get("最後交易日之收盤價格",row.get("停止買賣前收盤價格"))
        return {"ratio":shares/1000,"cash":refund,"reference_before":scalar(basis),
                "cash_kind":"capital_return" if refund else None,
                "source":TWSE+"reducation/TWTAVUDetail" if market=="twse" else source}
    return {"unverified": "減資換股或退款條件待核對", "source": source}


def twse_action_detail(report,row,code,get,timeout):
    args = re.fullmatch(r"([0-9]{4,6}[A-Z]?)[ ,]+([0-9]{8})",clean(row.get("詳細資料","")))
    if not args or args[1] != code:
        return {}
    route, date_key = ("reducation/TWTAVUDetail","FILE_DATE") if report=="twse_reduction" else (
        "exRight/TWT49UDetail","T1")
    try:
        response = get(TWSE+route,params={"STK_NO":code,date_key:args[2],"response":"json"},timeout=timeout)
        response.raise_for_status()
        results = official_rows(response.json(),"twse")
        if len(results)==1 and any(key.rstrip("：")== "股票代號" and clean(value)==code
                                  for key,value in results[0].items()):
            return {key.rstrip("："):value for key,value in results[0].items()}
    except (requests.RequestException,ValueError,TypeError,KeyError):
        pass
    return {}


def twse_split_ratios(html, session):
    table = re.search(r'<table id="myTable".*?</table>',html,re.S)
    if not table or "分割(反分割)比率" not in table.group(0):
        return {}
    ratios = {}
    for fragment in re.findall(r"<tr\b[^>]*>(.*?)</tr>",table.group(0),re.S):
        row = cells(fragment)
        if len(row) == 8 and market_date(row[4]) == session:
            ratio = positive(scalar(row[5]))
            if ratio and ((row[3] == "分割" and ratio > 1) or (row[3] == "反分割" and ratio < 1)):
                ratios[row[1]] = ratio
    return ratios


def split_action(row, report, ratios, code):
    source, market = REPORTS[report]
    ratio = ratios.get(code)
    previous = scalar(row.get("停止買賣前收盤價格"))
    if market == "tpex":
        details = action_details(row.get("詳細資料", ""))
        names = ("分割比率", "反分割比率", "分割(反分割)比率", "變更股票面額換股率")
        values = {value for name in names if (value := positive(scalar(details.get(name))))}
        ratio = next(iter(values)) if len(values) == 1 else None
        previous = scalar(row.get("最後交易日之收盤價格"))
    if ratio and ratio != 1:
        return {"ratio":ratio,"cash":0,"reference_before":previous,"source":source,
                **({"ratio_source":TWSE_SPLIT_NOTICE} if market == "twse" else {})}
    return {"unverified":"分割比例待核對","source":source}


def request_twse_split_ratios(session,get,timeout):
    try:
        response = get(TWSE_SPLIT_NOTICE,timeout=timeout)
        response.raise_for_status()
        response.encoding = "utf8"
        return twse_split_ratios(response.text,session)
    except (requests.RequestException,ValueError):
        return {}


def get_reports(session, *, get=requests.get, timeout=(2.5,4.5), priority=(), payment_limit=8):
    """Retrieve each market report once per session. Keep ambiguous cases visible."""
    package = {"stocks": {}, "funds": {}, "coverage": {}, "retrieved_for": session.isoformat()}
    payment_candidates = {}
    details_limit = 6
    for report, (url, market) in REPORTS.items():
        try:
            rows = fetch_report_rows(session, report, url, market, get, timeout)
        except (requests.RequestException, ValueError, TypeError, KeyError, IndexError):
            package["coverage"][report] = False
            continue
        package["coverage"][report] = True
        ratios = request_twse_split_ratios(session,get,timeout) if report == "twse_split" and rows else {}
        for row in rows:
            event_day = next((row[key] for key in ("資料日期","除權息日期","恢復買賣日期") if key in row), None)
            if market_date(event_day) != session:
                continue
            code = next((clean(row[key]) for key in ("股票代號","ETF代號","證券代號","代號") if key in row), "")
            if not re.fullmatch(r"[0-9]{4,6}[A-Z]?",code):
                continue
            detail = None
            wants_detail = report=="twse_reduction" or (report=="twse_ex" and row.get("權/息")!="息")
            if wants_detail and details_limit:
                detail = twse_action_detail(report,row,code,get,timeout)
                details_limit -= 1
            if report.endswith("_ex"):
                action = ex_action(row,report,detail)
                cash = action.get("cash",0)
                if cash and re.fullmatch(r"[1-9][0-9]{3}",code):
                    payment_candidates[code] = market
                table = package["stocks"]
            elif report.endswith("_reduction"):
                action = reduction(row,report,detail)
                table = package["stocks"]
            else:
                action = split_action(row,report,ratios,code)
                table = package["stocks"] if report == "tpex_par_value" else package["funds"]
            if code in table and table[code] != action:
                action = {"unverified":"同日多項公司行動待核對","source":url}
            table[code] = action
    prioritized = sorted(payment_candidates, key=lambda code: (code not in priority,code))
    for code in prioritized[:payment_limit]:
        match = fetch_mops(session, payment_candidates[code], code, get, timeout).get(code)
        action = package["stocks"][code]
        if match and action.get("cash") and abs(match[0]-action["cash"]) <= .000001:
            action.update(cash=match[0],pay_day=match[1],payment_source=MOPS)
    return package


def fetch_mops(session, market, code, get, timeout):
    years = (session.year, session.year-1) if session.month == 1 else (session.year,)
    for year in years:
        params = dict(step="1",firstin="1",off="1",year=str(year-1911),
                      TYPEK="sii" if market == "twse" else "otc",type="1",co_id_1=code,co_id_2=code)
        try:
            response = get(MOPS,params=params,timeout=timeout,
                           headers={"Referer":MOPS.replace("ajax_","")})
            response.raise_for_status()
            response.encoding = "utf-8"
            matches = mops_schedule(response.text,session)
            if code in matches:
                return matches
        except (requests.RequestException, ValueError):
            return {}
    return {}
