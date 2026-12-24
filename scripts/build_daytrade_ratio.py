"""整理 data/daytrade_ratio.json.gz：每檔每季當沖占成交量的比例，cost_basis.py 用。

用法：python scripts/build_daytrade_ratio.py 暫存資料夾 [最早月份 2022-01]
每個月取一個交易日的官方當沖量與成交量（證交所、櫃買各兩個請求，間隔幾秒避免被擋）；
抓過的日子留在暫存資料夾，中斷後重跑會接著做。大約一年重跑一次就好，沒更新時沿用最近一季。
"""
from datetime import date, timedelta
import gzip
import json
from pathlib import Path
import sys
import threading
import time

import requests

GAP = 5.5
HEADERS = {"User-Agent": "Mozilla/5.0"}
URLS = {
    "t": ("https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date={0:%Y%m%d}&selectType=All&response=json",
          "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={0:%Y%m%d}&type=ALLBUT0999&response=json"),
    "o": ("https://www.tpex.org.tw/www/zh-tw/intraday/stat?date={0:%Y/%m/%d}&type=Daily&response=json",
          "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={0:%Y/%m/%d}&type=EW&response=json"),
}


def _get(url):
    for wait in (20, 40, 0):
        try:
            return requests.get(url, headers=HEADERS, timeout=90).json()
        except (requests.RequestException, ValueError) as exc:
            print("重試", url, type(exc).__name__, flush=True)
            time.sleep(wait)
    return {}


def _column(payload, name):
    """{代號: 那一欄的整數}；欄位名稱含 name 的第一張個股表。"""
    out = {}
    for table in payload.get("tables") or []:
        fields = [str(f).strip() for f in table.get("fields") or []]
        if not fields or fields[0] not in ("證券代號", "代號") or name not in fields:
            continue
        at = fields.index(name)
        for row in table.get("data") or []:
            text = str(row[at]).replace(",", "").strip()
            out[str(row[0]).strip()] = int(text) if text.isdigit() else 0
    return out


def collect(market, days, folder):
    for target in days:
        path = folder / f"{market}{target}.json"
        if path.exists():
            continue
        for back in range(12):  # 遇到假日往前找最近的交易日
            day = target - timedelta(days=back)
            if day.weekday() > 4:
                continue
            traded = _column(_get(URLS[market][0].format(day)), "當日沖銷交易成交股數")
            time.sleep(GAP)
            if not traded:
                continue
            volume = _column(_get(URLS[market][1].format(day)), "成交股數")
            time.sleep(GAP)
            if volume:
                path.write_text(json.dumps({"day": str(day), "r": {c: [traded.get(c, 0), v] for c, v in volume.items() if v and len(c) <= 6}}))
                print(market, day, len(volume), flush=True)
                break


def build(folder, target):
    totals, quarters = {}, set()
    for path in folder.glob("[to]*.json"):
        data = json.loads(path.read_text())
        year, month = data["day"][:4], int(data["day"][5:7])
        quarter = f"{year}-{(month - 1) // 3 * 3 + 1:02d}-01"
        quarters.add(quarter)
        for code, (traded, volume) in data["r"].items():
            item = totals.setdefault(code, {}).setdefault(quarter, [0, 0])
            item[0] += traded
            item[1] += volume
    quarters = sorted(quarters)
    codes = {code: ",".join(str(round(100 * min(rows[q][0] / rows[q][1], .99))) if q in rows else "" for q in quarters)
             for code, rows in sorted(totals.items())}
    text = json.dumps({"quarters": quarters, "codes": codes}, separators=(",", ":"))
    target.write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    print(len(quarters), "季", len(codes), "檔", target.stat().st_size, "bytes")


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    first = date.fromisoformat((sys.argv[2] if len(sys.argv) > 2 else "2022-01") + "-01")
    days, cursor = [], date.today().replace(day=1)
    while cursor >= first:
        days.append(min(cursor.replace(day=21), date.today() - timedelta(days=1)))
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    workers = [threading.Thread(target=collect, args=(market, days, folder)) for market in URLS]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    build(folder, Path(__file__).resolve().parents[1] / "data" / "daytrade_ratio.json.gz")


if __name__ == "__main__":
    main()
