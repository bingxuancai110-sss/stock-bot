"""今日頁「要注意」和支撐壓力尺：只用日線和法人紀錄算，算不出來就不顯示。

支撐壓力和持股提醒、個股頁同一套 (price_levels)，數字才會一致。
"""
import price_levels
import stock_alerts

NEAR = 0.03     # 離支撐不到 3% 才算靠近
STREAK = 3      # 外資連買或連賣幾天才提
MAX_NOTES = 3   # 平常最多三行；有漲停、跌停的日子多留兩行給其他原因，最多五行


def levels(rows):
    """rows：[(日期, 收盤, 最高, 最低)]，由舊到新；天數太少回 None。"""
    found = stock_alerts.daily_levels(rows)
    if not found:
        return None
    closes = [row[1] for row in rows]
    before = stock_alerts.average(closes[:-1], 20)
    ma20 = found["ma20"]
    support, resistance = price_levels.pair(rows[:-1], closes[-1])      # 和個股頁同一組數字
    return {"close": closes[-1], "support": support, "resistance": resistance,
            "broke_ma20": bool(before and ma20 and closes[-2] >= before and closes[-1] < ma20)}


def streak(values):
    """最近連買 (正) 或連賣 (負) 幾天；values 由舊到新，最後一天是 0 就算沒有。"""
    count = 0
    for value in reversed(values):
        side = (value or 0) > 0, (value or 0) < 0
        if not any(side) or (count and (count > 0) != side[0]):
            break
        count += 1 if side[0] else -1
    return count


def without_prices(items):
    """資料已經舊了：跌破、離支撐、漲跌停都要看現在的股價，拿掉；外資連買賣一天才變一次，留著。"""
    kept = []
    for item in items or []:
        parts = [part for part in item.get("parts") or [] if part[0].startswith("外資連")]
        if parts:
            kept.append({**item, "parts": parts, "text": "，".join(part[0] for part in parts), "tone": parts[0][1], "limit": ""})
    return kept


def notes(stocks):
    """stocks：[{code, name, weight, levels, streak, limit}]；一檔一行，跌停、漲停最前面，再來是跌破的。

    parts 是每句話和自己的顏色：跌停的股票被外資連買，連買還是紅色。
    """
    found = []
    for stock in stocks:
        level, run, parts, rank = stock.get("levels") or {}, stock.get("streak") or 0, [], 9
        support, close = level.get("support"), level.get("close")
        if level.get("broke_ma20"):
            parts.append(["跌破月線", "down"])
            rank = 0
        if support and close and 0 <= close / support - 1 < NEAR:
            parts.append([f"離支撐 {(close / support - 1) * 100:.1f}%", "warn"])
            rank = min(rank, 1)
        if abs(run) >= STREAK:
            parts.append([f"外資連{'買' if run > 0 else '賣'} {abs(run)} 天", "up" if run > 0 else "down"])
            rank = min(rank, 2 if run < 0 else 3)
        limit = stock.get("limit") or ""
        if limit:
            rank = -2 if limit == "down" else -1
        if parts or limit:
            tone = limit or ("warn" if rank <= 1 else "down" if run < 0 else "up")
            found.append((rank, -(stock.get("weight") or 0), {"code": stock["code"], "name": stock["name"],
                                                               "text": "，".join(part[0] for part in parts), "parts": parts, "tone": tone, "limit": limit}))
    room = max(MAX_NOTES, min(MAX_NOTES + 2, sum(row[0] < 0 for row in found) + 2))
    return [item for _rank, _weight, item in sorted(found, key=lambda row: row[:2])[:room]]
