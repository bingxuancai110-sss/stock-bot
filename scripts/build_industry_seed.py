"""Build staging seed from operator-supplied official exports only; no HTTP."""
import argparse
import ast
import csv
from datetime import datetime, timezone, timedelta
import gzip
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from industry_map import number, pack_market  # noqa: E402

TAIPEI = timezone(timedelta(hours=8))


def open_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def roster_from_csv(twse, tpex, industry_names):
    stocks = {}
    dates = set()
    duplicates = set()
    for market, file in (("上市", twse), ("上櫃", tpex)):
        for row in open_rows(file):
            code = row["公司代號"].strip()
            if not re.fullmatch(r"[1-9][0-9]{3}", code) or code.startswith("91"):
                continue
            if code in stocks:
                duplicates.add(code)
            raw = row["出表日期"]
            dates.add(f"{int(raw[:3])+1911:04d}-{raw[3:5]}-{raw[5:]}")
            shares = number(row.get("已發行普通股數或TDR原股發行股數"))
            stock_type = row.get("產業別", "").strip().zfill(2)
            stocks[code] = [row["公司簡稱"].strip(), market,
                            industry_names.get(stock_type, f"未知類別({stock_type})"),
                            int(shares) if shares and shares > 0 else None]
    if len(dates) != 1 or duplicates or len(stocks) < 1600:
        raise ValueError("invalid official roster snapshot")
    return stocks, dates.pop()


def market_from_json(path, market, expected):
    payload = json.loads(path.read_bytes())
    if re.sub(r"\D", "", str(payload.get("date", ""))) != expected.replace("-", ""):
        raise ValueError(f"unexpected market date in {path.name}")
    quotes, issued, benchmark = {}, {}, None
    fields = ("證券代號", "收盤價", "漲跌價差") if market == "twse" else ("代號", "收盤", "漲跌")
    for table in payload.get("tables", []):
        schema = [name.strip() for name in table.get("fields", [])]
        if "指數" in schema and "漲跌百分比(%)" in schema:
            for values in table["data"]:
                row = dict(zip(schema, values))
                if row.get("指數") == "發行量加權股價指數":
                    benchmark = number(row["漲跌百分比(%)"])
        if not all(field in schema for field in fields):
            continue
        for values in table["data"]:
            row = dict(zip(schema, values))
            code = row[fields[0]]
            if not re.fullmatch(r"[1-9][0-9]{3}", code) or code.startswith("91"):
                continue
            close, change = number(row.get(fields[1])), number(row.get(fields[2]))
            if close is None or change is None:
                continue
            sign = re.sub(r"<[^>]*>", "", row.get("漲跌(+/-)", "")).strip()
            if sign == "-":
                change = -abs(change)
            previous = close - change
            if previous <= 0:
                continue
            quotes[code] = {"close": close, "pct": change / previous * 100,
                            "close_date": expected, "close_is_final": True,
                            "volume": row.get("成交股數"),
                            "turnover": row.get("成交金額", row.get("成交金額(元)"))}
            shares = number(row.get("發行股數"))
            if shares and shares > 0:
                issued[code] = int(shares)
    if len(quotes) < 600 or (market == "twse" and benchmark is None):
        raise ValueError(f"incomplete market file: {path.name}")
    return benchmark, pack_market(quotes, session=expected, issued=issued)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, help="Contains twse-roster.csv, tpex-roster.csv, twse-YYYYMMDD.json and tpex-YYYYMMDD.json")
    parser.add_argument("output", type=Path)
    parser.add_argument("--history-only", action="store_true",
                        help="Write a streaming market history archive without the roster")
    args = parser.parse_args()
    source = (Path(__file__).resolve().parents[1] / "stock_quotes.py").read_text(encoding="utf-8")
    mapping = ast.literal_eval(re.search(r"(?ms)^INDUSTRY_NAME_MAP = (\{.*?^\})", source)[1])
    roster, roster_day = roster_from_csv(args.folder / "twse-roster.csv", args.folder / "tpex-roster.csv", mapping)
    days = []
    for twse in sorted(args.folder.glob("twse-????????.json")):
        token = twse.stem.split("-")[1]
        day = datetime.strptime(token, "%Y%m%d").date().isoformat()
        benchmark, listed = market_from_json(twse, "twse", day)
        _, otc = market_from_json(args.folder / f"tpex-{token}.json", "tpex", day)
        days.append({"day": day, "benchmark": benchmark, "quotes": {**listed, **otc}})
    if not days:
        raise ValueError("no trading days were supplied")
    verified_at = datetime.now(TAIPEI).isoformat()
    with args.output.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as stream:
        def write_row(row):
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")

        if args.history_only:
            write_row({"verified_at": verified_at})
            for entry in reversed(days):
                write_row(entry)
        else:
            write_row({"days": days, "roster": roster, "roster_day": roster_day,
                       "verified_at": verified_at})
    print({"roster": len(roster), "coverage": [(row["day"], len(set(roster) & row["quotes"].keys()))
                                                    for row in days], "seed_bytes": args.output.stat().st_size})


if __name__ == "__main__":
    main()
