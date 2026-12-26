"""持股頁「加減碼」：大盤 K 線、兩份規則現在的賣出價與買回價、照規則每檔賣或買幾股。

規則直接用 taiex_cycle（和 LINE 減碼提醒同一套）；K 線和提醒讀同一份證交所月資料。
"""
from datetime import date, timedelta
import time

from taiex_cycle import HIGH_DAYS, walk
from taiex_market_data import MONTHS, URL, parse_month

SOURCE = "TWSE 加權指數"
BARS_SHOWN = 250
# 和建議差不到這個比例就當作符合，避免為了幾股一直叫人動。
TOLERANCE = 0.03


def _ohlc(raw, month, today):
    closes = parse_month(raw, month, today)  # 欄位、日期、收盤的檢查和提醒共用
    fields = raw["fields"]
    index = [fields.index(name) for name in ("日期", "開盤指數", "最高指數", "最低指數")]
    by_day = {}
    for row in raw["data"]:
        y, m, d = (int(x) for x in str(row[index[0]]).split("/"))
        by_day[date(y + 1911 if y < 1911 else y, m, d)] = [float(str(row[i]).replace(",", "")) for i in index[1:]]
    return [(day, *by_day[day], close) for day, close in closes]


def load_bars(today, load_many, save, get, sleep=time.sleep, closed_through=None):
    """[(日期, 開, 高, 低, 收)]，約 18 個月。過去的月份用存好的，本月缺 closed_through 才重抓。

    closed_through 是最近一個已收盤的交易日（預設今天）；休市日和盤中就不會去要還不存在的資料。

    快取的 fetched_on 記「資料實際走到哪一天」，提醒工作看到它比今天舊就會自己重抓。
    """
    months, cursor = [], today.replace(day=1)
    for _ in range(MONTHS):
        months.append(cursor)
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    closed_through = closed_through or today
    keys = {month: "taiex_official_month_" + month.strftime("%Y%m") for month in months}
    saved = load_many(list(keys.values()), max_age_seconds=180 * 86400)
    bars = []
    for month in reversed(months):
        key = keys[month]
        cached = (saved.get(key) or {}).get("payload") or {}
        current = month == today.replace(day=1)
        last = (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        if current and closed_through < month:
            continue  # 這個月還沒有交易日收過盤
        wanted = (closed_through if current else last).isoformat()
        raw = cached.get("raw")
        if not raw or cached.get("fetched_on", "") < wanted:
            try:
                sleep(0.6)
                response = get(URL, params={"date": month.strftime("%Y%m01"), "response": "json"},
                               headers={"User-Agent": "Mozilla/5.0"}, timeout=(3, 8))
                response.raise_for_status()
                fresh = response.json()
                newest = parse_month(fresh, month, today)[-1][0]
                save(key, {"fetched_on": (newest if current else last).isoformat(), "raw": fresh},
                     data_date=newest, source_meta={"source": SOURCE})
                raw = fresh
            except Exception:
                # 本月初還沒有資料、或一時抓不到：本月可以用舊的，過去的月份缺了規則就不能算。
                if not current and not raw:
                    raise
        if raw:
            bars.extend(_ohlc(raw, month, today))
    return bars


def market(bars):
    """K 線、目前兩份的狀態與價位、期間內每次賣出和買回。資料不足回 None。"""
    if len(bars) < HIGH_DAYS + 1:
        return None
    rows = walk([(bar[0], bar[4]) for bar in bars])
    shown = bars[-BARS_SHOWN:]
    first = shown[0][0].isoformat()
    events = [{"d": row["date"], "half": half, "buy": row[half + "_in"]}
              for previous, row in zip(rows, rows[1:]) if row["date"] >= first
              for half in ("a", "b") if previous[half + "_in"] != row[half + "_in"]]
    now, before = rows[-1], rows[-2]
    return {
        "as_of": now["date"], "close": now["close"], "previous_close": before["close"],
        "target_pct": now["target_pct"], "previous_pct": before["target_pct"],
        "halves": [{"held": now[h + "_in"], "price": round(now[h + "_price"], 2),
                    "changed": before[h + "_in"] != now[h + "_in"]} for h in ("a", "b")],
        "bars": [[bar[0].isoformat(), *(round(v, 2) for v in bar[1:])] for bar in shown],
        "events": events,
    }


def news(info, checked):
    """上次看到 checked (ISO 日期) 之後，建議持股有沒有變。第一次看只算當天。沒變回 None。"""
    day = info["as_of"]
    since = checked or info["bars"][-2][0]
    net = sum(50 if e["buy"] else -50 for e in info["events"] if since < e["d"] <= day)
    if not net:
        return None
    target = info["target_pct"]
    word = "買回" if net > 0 else "賣出"
    return {"day": day, "event_key": f"trim-{day}", "buy": net > 0, "target_pct": target,
            "title": f"大盤{word}訊號：建議持股 {target}%",
            "detail": f"加權指數收 {info['close']:,.0f}，建議持股 {target - net}% 改成 {target}%。"}


def push_body(item, result):
    """手機通知內文：大盤一行，再加這個人自己要賣或買多少。"""
    lines = [item["detail"]]
    if result and result["action"] != "none":
        word = "賣" if result["action"] == "sell" else "買"
        amount = result["amount"]
        lines.append(f"照你的持股約要{word} {amount / 10000:,.1f} 萬元" if amount >= 10000 else f"照你的持股約要{word} {amount:,} 元")
    elif result:
        lines.append("你現在的比例已經差不多，不用動")
    return "\n".join(lines)


def plan(holdings, cash, target_pct):
    """holdings: [{code, name, shares, price, monthly}]。回傳照目標比例每檔要賣或買幾股。

    「每月換」照自己的規則，不加不減，也不算進比例；讀不到股價的同樣先不算。
    """
    counted = [h for h in holdings if not h["monthly"] and h["price"] > 0]
    stock = sum(h["shares"] * h["price"] for h in counted)
    base = stock + max(0.0, cash)
    result = {"stock": round(stock), "cash": round(max(0.0, cash)), "action": "none", "amount": 0,
              "now_pct": round(stock / base * 100) if base else 0, "rows": [],
              "monthly": [h["name"] for h in holdings if h["monthly"]],
              "unpriced": [h["name"] for h in holdings if not h["monthly"] and h["price"] <= 0]}
    if not base:
        return result
    gap = base * target_pct / 100 - stock
    if abs(gap) <= base * TOLERANCE:
        return result
    result["action"] = "buy" if gap > 0 else "sell"
    result["amount"] = round(abs(gap))
    if stock:
        ratio = abs(gap) / stock
        for h in sorted(counted, key=lambda h: -h["shares"] * h["price"]):
            shares = round(h["shares"] * ratio)
            if shares:
                result["rows"].append({"code": h["code"], "name": h["name"], "held": h["shares"],
                                       "shares": shares, "value": round(shares * h["price"])})
    return result
