"""上市上櫃的上個月營收：每天追進度、列出還沒公布的公司。「每月換」選股前就看這裡齊了沒。

- 來源是公開資訊觀測站的 CSV，一個市場一次請求，含 KY 公司；連續抓太快會被擋 (307)，擋下就等下一輪。
- 還缺誰：最近一天有成交的上市上櫃股票，這個月還沒有的；存託憑證 (91 開頭) 不用公布月營收。
- 期限是每月 10 日，遇假日順延到下一個上班日；順延時很多公司會拖到當天才公布。
"""
from __future__ import annotations

import csv
import io
import re
import time
from datetime import date, datetime, timedelta

MARKETS = ("sii", "otc")
CSV_URL = "https://mopsov.twse.com.tw/server-java/FileDownLoad"
HTML_URL = "https://mopsov.twse.com.tw/nas/t21/{market}/t21sc03_{roc}_{month}_{kind}.html"
KEY = "revenue_feed:latest"         # {"month", "at", "ok", "now": {代號: 千元}, "before": {代號: 去年同月}}
STATUS_KEY = "revenue_feed:status"  # survey() 的結果，畫面只讀這一小份
DUE_DAY = 10
LISTED = 200                        # 缺的公司最多列幾家
STAMP = "%Y%m%d %H:%M"
_HEADERS = {"User-Agent": "Mozilla/5.0"}


class Blocked(ValueError):
    """被公開資訊觀測站擋下，要過幾分鐘再抓。"""


# ── 抓資料 ──

def _num(text):
    try:
        return float(str(text).replace(",", "").strip())
    except ValueError:
        return None


def _check(res):
    if res.status_code == 307 or b"SECURITY REASONS" in res.content[:3000]:
        raise Blocked("被公開資訊觀測站擋下")
    res.raise_for_status()
    if res.status_code != 200:
        raise ValueError(f"HTTP {res.status_code}")
    return res.content


def download(month, market, http, timeout=30):
    """一個市場整個月的 CSV 原檔。month 是 YYYYMM。"""
    res = http.post(CSV_URL, headers=_HEADERS, timeout=timeout, data={
        "step": "9", "functionName": "show_file2", "filePath": f"/t21/{market}/",
        "fileName": f"t21sc03_{int(month[:4]) - 1911}_{int(month[4:])}.csv"})
    return _check(res)


def _from_csv(month, market, http):
    rows = csv.DictReader(io.StringIO(download(month, market, http).decode("utf-8-sig")))
    if "營業收入-當月營收" not in (rows.fieldnames or ()):
        raise ValueError("月營收 CSV 格式不對")
    period, now, before = (int(month[:4]) - 1911, int(month[4:])), {}, {}
    for row in rows:
        code, value = str(row.get("公司代號") or "").strip(), _num(row["營業收入-當月營收"])
        if not re.fullmatch(r"\d{4}", code) or value is None:
            continue
        if tuple(int(n) for n in re.findall(r"\d+", row.get("資料年月") or "")) != period:
            raise ValueError("月營收 CSV 月份不對")
        now[code] = value
        last_year = _num(row.get("營業收入-去年當月營收"))
        if last_year is not None:
            before[code] = last_year
    return now, before


def _from_html(month, market, http):
    now, before = {}, {}
    for kind in (0, 1):             # 1 是外國公司（KY）
        res = http.get(HTML_URL.format(market=market, roc=int(month[:4]) - 1911, month=int(month[4:]), kind=kind),
                       headers=_HEADERS, timeout=30)
        if res.status_code == 404 and kind == 1:
            continue
        for code, rest in re.findall(r"<tr align=right><td align=center>(\d{4})</td>(.*?)</tr>", _check(res).decode("big5", "ignore"), re.S):
            cells = [_num(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", rest, re.S | re.I)]
            if len(cells) > 3 and cells[1] is not None:
                now[code] = cells[1]
                if cells[3] is not None:
                    before[code] = cells[3]
    return now, before


def fetch_market(month, market, http):
    """→ ({代號: 當月營收}, {代號: 去年同月營收})，單位千元。月初還沒人公布時是空的。"""
    try:
        return _from_csv(month, market, http)
    except Blocked:
        raise
    except Exception as exc:        # CSV 改版或壞掉時退回網頁版
        print(f"月營收 {month} {market} CSV 讀不到，改讀網頁：{type(exc).__name__}", flush=True)
        return _from_html(month, market, http)


def fetch(month, http, pause=0.0):
    """已經公布完的月份：兩個市場都要有資料，少一個就丟例外。"""
    now, before = {}, {}
    for market in MARKETS:
        if pause and market != MARKETS[0]:
            time.sleep(pause)
        part, last_year = fetch_market(month, market, http)
        if not part:
            raise ValueError("月營收表格讀不到")
        now.update(part)
        before.update(last_year)
    return now, before


# ── 進度 ──

def previous_month(day: date):
    return (day.replace(day=1) - timedelta(days=1)).strftime("%Y%m")


def deadline(month, is_trading_day):
    """這個月份最晚哪一天公布：次月 10 日，遇假日順延。"""
    first = date(int(month[:4]), int(month[4:]), 1)
    day = (first + timedelta(days=32)).replace(day=DUE_DAY)
    while not is_trading_day(day):
        day += timedelta(days=1)
    return day


def refresh(month, store, http, now: datetime, gap=240, pause=3.0):
    """再抓一次並併進已存的；只增不減，一個市場失敗不影響另一個。

    ok：最近一次兩個市場都抓成功的時間。gap：上次抓完不到這麼多秒就不再抓。
    """
    saved = store.load(KEY) or {}
    if saved.get("month") != month:
        saved = {"month": month, "at": "", "ok": "", "now": {}, "before": {}}
    if saved["at"] and 0 <= (now - datetime.strptime(saved["at"], STAMP)).total_seconds() < gap:
        return saved
    saved["at"], failed = now.strftime(STAMP), False
    for market in MARKETS:
        if pause and market != MARKETS[0]:
            time.sleep(pause)
        try:
            part, last_year = fetch_market(month, market, http)
        except Exception as exc:
            failed = True
            print(f"月營收 {month} {market} 暫時抓不到：{type(exc).__name__}", flush=True)
            continue
        saved["now"].update(part)
        saved["before"].update(last_year)
    if not failed:
        saved["ok"] = saved["at"]
    store.save(KEY, saved)
    return saved


def expected(rows):
    """要公布月營收的股票：有成交的上市上櫃，存託憑證除外。"""
    return [code for code in rows if not code.startswith("91")]


def survey(saved, rows):
    """還缺哪些公司。rows：最近一天的收盤 {代號: [報酬, 收盤, 成交百萬, 名稱, …]}。

    直接拿有成交的股票來對，不靠上個月的名單，新上市的也不會漏。已下市、停止交易的不算缺。成交大的排前面。
    """
    wanted = expected(rows)
    missing = sorted((code for code in wanted if code not in saved["now"]), key=lambda code: -rows[code][2])
    return {"month": saved["month"], "at": saved["at"], "ok": saved["ok"], "total": len(wanted), "n": len(missing),
            "missing": [[code, rows[code][3]] for code in missing[:LISTED]]}
