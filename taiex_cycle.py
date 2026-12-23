"""大盤加減碼規則（A、B 各半）：只看加權指數收盤，不含任何持股或下單。

兩半各自獨立，策略股票配置 = 0%、50% 或 100%：
A 半：自上次買回後的最高收盤回落超過 8% 賣出；自賣出後的最低收盤反彈 5% 買回。
B 半：收盤低於近 60 日最高收盤的 92%（賣出線）時空手；回到線上且高於近 20 日
      最低收盤 5% 才買回。
"""
DROP = 0.08
REBOUND = 0.05
HIGH_DAYS = 60
LOW_DAYS = 20


def walk(prices):
    """prices: 由舊到新的 (date, close)。自第 60 個交易日起回傳每日規則狀態。

    起點假設兩半都持股；A 半的最高收盤取前 60 日。
    """
    closes = [float(close) for _, close in prices]
    a_in = b_in = True
    peak = trough = None
    rows = []
    for i in range(HIGH_DAYS - 1, len(closes)):
        close = closes[i]
        high = max(closes[i - HIGH_DAYS + 1:i + 1])
        low = min(closes[i - LOW_DAYS + 1:i + 1])
        if peak is None:
            peak = high
        if a_in:
            peak = max(peak, close)
            if close < peak * (1 - DROP):
                a_in, trough = False, close
        else:
            trough = min(trough, close)
            if close >= trough * (1 + REBOUND):
                a_in, peak = True, close
        line = high * (1 - DROP)
        if close < line:
            b_in = False
        elif close > low * (1 + REBOUND):
            b_in = True
        rows.append({
            "date": prices[i][0].isoformat(), "close": close,
            "a_in": a_in, "b_in": b_in, "target_pct": 50 * a_in + 50 * b_in,
            # 持股時是賣出價；空手時是買回價。皆以當日收盤資料計算。
            "a_price": peak * (1 - DROP) if a_in else trough * (1 + REBOUND),
            "b_price": line if b_in else max(line, low * (1 + REBOUND)),
        })
    return rows


def change_event(previous, row, next_day):
    """目標配置有變才產生事件；next_day 為預定以收盤執行的交易日。"""
    before, after = previous["target_pct"], row["target_pct"]
    if before == after:
        return None
    reasons = []
    for half, name in (("a", "A"), ("b", "B")):
        if previous[half + "_in"] != row[half + "_in"]:
            reasons.append(f"{name} 半{'買回' if row[half + '_in'] else '賣出'}：" + {
                ("a", False): "自買回後最高收盤回落超過 8%",
                ("a", True): "自賣出後最低收盤反彈 5%",
                ("b", False): "收盤跌破近 60 日最高收盤的 92%",
                ("b", True): "收盤回到賣出線上，且比近 20 日低點高 5%",
            }[half, row[half + "_in"]])
    return {**row, "kind": "refill" if after > before else "reduce", "from_pct": before,
            "next_day": next_day, "reasons": reasons,
            # 投遞紀錄的主鍵之一；避開舊規則的 2、3、30、45 與測試的 10。
            "level": 1000 + after}


def price_lines(row):
    """兩半各自的下一個觸發價（白話）。"""
    return [f"A 半{'持股中：收盤跌破' if row['a_in'] else '空手中：收盤回到'} "
            f"{row['a_price']:,.0f}{' 就賣出' if row['a_in'] else ' 就買回'}",
            f"B 半{'持股中：收盤跌破' if row['b_in'] else '空手中：收盤回到'} "
            f"{row['b_price']:,.0f}{' 就賣出' if row['b_in'] else ' 就買回'}"]


RULE_LINES = [
    "A 半：自買回後最高收盤回落超過8%賣出；自賣出後最低收盤反彈5%買回。",
    "B 半：收盤跌破近60日最高收盤的92%賣出；回到該線上且比近20日低點高5%才買回。",
    "訊號以收盤判斷，下一個交易日收盤執行。",
]
