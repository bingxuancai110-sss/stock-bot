"""選股工作台內頁（黑馬／雷達／轉折／籌碼）的 K 線資料：日線、均線、副圖，以及由日線算出的判讀。

只做計算，不連網、不碰資料庫；畫圖在 static/workbench-kline.js。
指標算法沿用個股頁（stock_profile），兩邊看到的數字才會一致。
"""
from stock_profile import _boll_series, _kd_series, _ma_series, _macd_series, _ohlc, _rsi_series

VIEW_BARS = 125        # 前端最多看 6 個月
BREAK_VOLUME = 1.5     # 與 selection_logic.radar_state 的「帶量」門檻一致
SPIKE_VOLUME = 2.0
RECENT = 5             # 「最近」指 5 個交易日內


def _md(day):
    """2026-12-21 → 12/21"""
    parts = str(day or "")[:10].replace("/", "-").split("-")
    if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
        return f"{int(parts[1])}/{int(parts[2])}"
    return ""


def _price(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _last_cross(a, b, up=True):
    """最近一次 a 由下往上（up=False 則由上往下）穿過 b 的位置；沒有則 None。"""
    for i in range(len(a) - 1, 0, -1):
        if None in (a[i], b[i], a[i - 1], b[i - 1]):
            return None
        if up and a[i - 1] <= b[i - 1] and a[i] > b[i]:
            return i
        if not up and a[i - 1] >= b[i - 1] and a[i] < b[i]:
            return i
    return None


def _volume_ratio(vols, i, n=20):
    """當天量 ÷ 前 20 個交易日均量（不含當天）。"""
    base = [v for v in vols[max(0, i - n):i] if v]
    return vols[i] / (sum(base) / len(base)) if len(base) >= 10 and vols[i] else None


def _breakout(closes, highs, look=60):
    """最近 5 日內、收盤突破「之前 60 日最高」且現在仍守住的那天：(位置, 前高位置)。"""
    last = len(closes) - 1
    for i in range(last, max(look, last - RECENT + 1) - 1, -1):
        level = max(highs[i - look:i])
        if closes[i] > level:
            if closes[last] < level:
                return None
            # 同一波連續創高時，標最早突破的那一天。
            first, first_level = i, level
            for j in range(i - 1, max(look, last - RECENT + 1) - 1, -1):
                lv = max(highs[j - look:j])
                if closes[j] > lv:
                    first, first_level = j, lv
            peak = max(k for k in range(first - look, first) if highs[k] == first_level)
            return first, peak
    return None


def _cross_check(name, up_text, down_text, a, b, dates):
    ok = a[-1] is not None and b[-1] is not None and a[-1] > b[-1]
    i = _last_cross(a, b) if ok else None
    return {"ok": ok, "title": name, "text": up_text if ok else down_text,
            "when": _md(dates[i]) if i is not None else ("目前" if ok else "還沒")}


def _ma_check(closes, ma20, ma60, dates):
    """「站上季線」與「月線站上季線」兩項。"""
    if ma60[-1] is None:
        why = "上市未滿 60 個交易日，還沒有季線"
        return [{"ok": False, "title": "站上季線", "text": why, "when": "還沒"},
                {"ok": False, "title": "月線站上季線", "text": why, "when": "還沒"}]
    above = closes[-1] > ma60[-1]
    i = _last_cross(closes, ma60) if above else None
    first = {"ok": above, "title": "站上季線",
             "text": (f"收盤在季均價 {_price(round(ma60[-1], 1))} 之上" if above
                      else f"收盤還低於季均價 {_price(round(ma60[-1], 1))}"),
             "when": _md(dates[i]) if i is not None else ("目前" if above else "還沒")}
    over = ma20[-1] > ma60[-1]
    i = _last_cross(ma20, ma60) if over else None
    gap = abs(ma20[-1] / ma60[-1] - 1) * 100
    second = {"ok": over, "title": "月線站上季線",
              "text": f"月線 {_price(round(ma20[-1], 1))}，季線 {_price(round(ma60[-1], 1))}"
                      + ("" if over else f"，還差 {gap:.1f}%"),
              "when": _md(dates[i]) if i is not None else ("目前" if over else "還沒")}
    return [first, second]


def _high_text(closes, highs):
    """還沒突破時：離近 60 日最高還差多少。"""
    prior = highs[-61:-1]
    if len(prior) < 60:
        return "上市未滿 60 個交易日，還沒有可比的前高"
    level = max(prior)
    if closes[-1] >= level:
        return f"收盤追平近 60 日最高 {_price(level)}"
    return f"近 60 日最高 {_price(level)}，還差 {(level / closes[-1] - 1) * 100:.1f}%"


def _inst_run(values):
    """從最新一天往回數：連買為正、連賣為負；回傳 (天數, 累計張數)。"""
    values = [v for v in values if v is not None]
    if not values or not values[-1]:
        return 0, 0
    sign, days, total = (1 if values[-1] > 0 else -1), 0, 0
    for v in reversed(values):
        if v * sign <= 0:
            break
        days, total = days + 1, total + v
    return days * sign, total


def _obv_series(closes, vols):
    """能量潮：收漲把當天量加進來、收跌就扣掉。"""
    out, total = [0.0], 0.0
    for i in range(1, len(closes)):
        total += vols[i] if closes[i] > closes[i - 1] else -vols[i] if closes[i] < closes[i - 1] else 0
        out.append(total)
    return out


def _dmi_atr_series(highs, lows, closes, n=14):
    """Wilder 的 +DI、-DI、ADX，以及 ATR 佔股價的百分比。"""
    size = len(closes)
    pdi, mdi, adx, atr = ([None] * size for _ in range(4))
    if size <= n:
        return pdi, mdi, adx, atr
    tr, up, down = [0.0], [0.0], [0.0]
    for i in range(1, size):
        tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
        a, b = highs[i] - highs[i - 1], lows[i - 1] - lows[i]
        up.append(a if a > b and a > 0 else 0.0)
        down.append(b if b > a and b > 0 else 0.0)
    s_tr, s_up, s_down = sum(tr[1:n + 1]), sum(up[1:n + 1]), sum(down[1:n + 1])
    dx = []
    for i in range(n, size):
        if i > n:
            s_tr += tr[i] - s_tr / n
            s_up += up[i] - s_up / n
            s_down += down[i] - s_down / n
        pdi[i] = s_up / s_tr * 100 if s_tr else 0.0
        mdi[i] = s_down / s_tr * 100 if s_tr else 0.0
        atr[i] = s_tr / n / closes[i] * 100
        both = pdi[i] + mdi[i]
        dx.append(abs(pdi[i] - mdi[i]) / both * 100 if both else 0.0)
        if len(dx) == n:
            adx[i] = sum(dx) / n
        elif len(dx) > n:
            adx[i] = (adx[i - 1] * (n - 1) + dx[-1]) / n
    return pdi, mdi, adx, atr


def _readings(closes, s):
    """每個指標一句白話。tone: up 偏多／down 偏空／warn 過熱或過冷／flat 中性。"""
    c, rows = closes[-1], []

    def add(chart, name, value, tone, tag, text):
        rows.append({"chart": chart, "name": name, "value": value, "tone": tone, "tag": tag, "text": text})

    m5, m20, m60 = s["ma5"][-1], s["ma20"][-1], s["ma60"][-1]
    if m60 is not None:
        if m5 > m20 > m60:
            add("均線", "均線排列", "多頭", "up", "偏多", "5 日線、月線、季線由上往下排好，趨勢往上")
        elif m5 < m20 < m60:
            add("均線", "均線排列", "空頭", "down", "偏空", "5 日線、月線、季線由下往上排，趨勢往下")
        else:
            add("均線", "均線排列", "交錯", "flat", "中性", "三條均線還沒排出方向，趨勢正在整理或轉換")
    up, mid, low = (s[k][-1] for k in ("bu", "ma20", "bl"))
    if up is not None and up > low:
        if c > up:
            add("布林", "布林通道", "上軌外", "warn", "過熱", "收盤衝出上軌，短線漲得急，容易先震盪")
        elif c < low:
            add("布林", "布林通道", "下軌外", "warn", "過冷", "收盤跌破下軌，短線跌得急，可能先反彈")
        elif c >= mid:
            add("布林", "布林通道", "中軌上", "up", "偏多", "收盤在中軌和上軌之間，買方較強")
        else:
            add("布林", "布林通道", "中軌下", "down", "偏空", "收盤在中軌以下，賣方較強")
    dif, dea = s["dif"][-1], s["dea"][-1]
    if dif is not None and dea is not None:
        good = dif > dea
        side = "零軸上方，屬於強勢區" if dif > 0 else "零軸下方，還在弱勢區"
        add("MACD", "MACD", f"快線 {dif:.2f}", "up" if good else "down", "偏多" if good else "偏空",
            f"快線在慢線{'上' if good else '下'}方，位置在{side}")
    k, d = s["k"][-1], s["kd"][-1]
    if k is not None:
        if k >= 80:
            add("KD", "KD", f"K {k:.0f}", "warn", "高檔", "K 值超過 80，短線偏熱" + ("，但還沒轉弱" if k > d else "，而且開始轉弱"))
        elif k <= 20:
            add("KD", "KD", f"K {k:.0f}", "warn", "低檔", "K 值低於 20，短線跌深" + ("，開始轉強" if k > d else "，還沒止穩"))
        else:
            add("KD", "KD", f"K {k:.0f}", "up" if k > d else "down", "偏多" if k > d else "偏空",
                f"K 值在 D 值{'上方，短線動能向上' if k > d else '下方，短線動能向下'}")
    r = s["rsi"][-1]
    if r is not None:
        if r >= 70:
            add("RSI", "RSI", f"{r:.0f}", "warn", "過熱", "超過 70，買氣很旺，也容易拉回")
        elif r <= 30:
            add("RSI", "RSI", f"{r:.0f}", "warn", "過冷", "低於 30，賣壓很重，也容易反彈")
        else:
            add("RSI", "RSI", f"{r:.0f}", "up" if r >= 50 else "down", "偏多" if r >= 50 else "偏空",
                f"在 50 {'以上，買方力道較大' if r >= 50 else '以下，賣方力道較大'}")
    b = s["bias"][-1]
    if b is not None:
        if abs(b) > 20:
            tone, tag = "warn", "過熱" if b > 0 else "過冷"
            text = "離月線超過 20%，短線" + ("漲過頭" if b > 0 else "跌過頭")
        elif abs(b) > 8:
            tone, tag, text = "flat", "偏遠", f"股價在月線{'上' if b > 0 else '下'}方，已經有一段距離"
        else:
            tone, tag, text = "flat", "正常", "離月線不遠，沒有明顯過熱或過冷"
        add("乖離", "乖離率", f"{b:+.1f}%", tone, tag, text)
    o, om = s["obv"][-1], s["obvma"][-1]
    if om is not None:
        good = o > om
        add("OBV", "OBV 能量潮", "均線上" if good else "均線下", "up" if good else "down", "偏多" if good else "偏空",
            "在 20 日均線上方，近期量能偏向買方" if good else "在 20 日均線下方，近期量能偏向賣方")
    p, m, a = s["pdi"][-1], s["mdi"][-1], s["adx"][-1]
    if a is not None:
        good = p > m
        if a < 20:
            add("DMI", "DMI 趨勢", f"ADX {a:.0f}", "flat", "盤整", "ADX 低於 20，趨勢不明顯")
        else:
            add("DMI", "DMI 趨勢", f"ADX {a:.0f}", "up" if good else "down", "偏多" if good else "偏空",
                f"{'買' if good else '賣'}方力道較大，趨勢" + ("明確" if a >= 25 else "正在形成"))
    t = s["atr"][-1]
    if t is not None:
        add("ATR", "ATR 波動", f"{t:.1f}%", "warn" if t >= 5 else "flat", "波動大" if t >= 5 else "正常",
            f"平均一天上下震盪約 {_price(round(t * c / 100, 1))} 元")
    return rows


def _trend_word(close, ma20, ma60):
    """股價走勢一個詞：月線和季線都站上是偏強，都在下面是偏弱，其他是整理中。"""
    if not ma20 or not ma60:
        return "整理中", "soft"
    above = (close >= ma20) + (close >= ma60)
    return ("偏強", "up") if above == 2 else ("偏弱", "down") if not above else ("整理中", "soft")


def _reads_summary(readings):
    """技術指標那一列收起來時的樣子：一句話、結論、顏色，和色條的 [偏多, 要留意, 普通, 偏空] 項數。"""
    count = {tone: sum(r["tone"] == tone for r in readings) for tone in ("up", "warn", "flat", "down")}
    up, down = count["up"], count["down"]
    line = "、".join(f"{n} 項{name}" for n, name in ((up, "偏多"), (down, "偏空"), (count["warn"], "要留意")) if n)
    word, tone = ("偏多", "up") if up >= down + 2 else ("偏空", "down") if down >= up + 2 else ("拉鋸", "soft")
    return {"line": line or "都在普通範圍", "word": word, "tone": tone, "mix": list(count.values())}


def build_payload(stock, inst_rows, mode, turning=None):
    """mode: 'radar'、'blackhorse'、'turning' 或 'chips'；turning 是轉折快照的那一檔。
    inst_rows: [(日期, 三大法人合計張數)]，由舊到新。

    日線不足 25 根時回 None（畫出來也判讀不了）。
    """
    dates, opens, highs, lows, closes, vols = _ohlc(stock or {})
    dates = [str(d)[:10] for d in dates]
    n = len(closes)
    if n < 25:
        return None
    last = n - 1
    ma5, ma20, ma60 = (_ma_series(closes, k) for k in (5, 20, 60))
    k9, d9 = _kd_series(closes, highs, lows)
    dif, dea, hist = _macd_series(closes)
    vols = [v or 0 for v in vols]
    vma = _ma_series(vols, 20)
    bu, _mid, bl = _boll_series(closes)
    obv = _obv_series(closes, vols)
    pdi, mdi, adx, atr = _dmi_atr_series(highs, lows, closes)
    extra = {
        "bu": bu, "bl": bl, "rsi": _rsi_series(closes), "obv": obv, "obvma": _ma_series(obv, 20),
        "bias": [None if m is None else (c / m - 1) * 100 for c, m in zip(closes, ma20)],
        "pdi": pdi, "mdi": mdi, "adx": adx, "atr": atr}
    inst_map = {str(d)[:10]: float(v) for d, v in inst_rows or [] if v is not None}
    inst = [inst_map.get(d) for d in dates]
    # 盤中當天還沒有法人資料，連買天數從最新有資料的那天往回數。
    inst_known = [(i, v) for i, v in enumerate(inst) if v is not None]
    run, run_total = _inst_run([v for _i, v in inst_known])
    run_from = inst_known[-abs(run)][0] if run else None
    recent10 = [v for _i, v in inst_known[-10:]]
    buy_days = sum(v > 0 for v in recent10)

    start = max(0, n - VIEW_BARS)
    ratio = _volume_ratio(vols, last)
    ratios = [(i, _volume_ratio(vols, i)) for i in range(max(0, n - RECENT), n)]
    spikes = [(i, r) for i, r in ratios if r and r >= SPIKE_VOLUME]
    spike = max(spikes, key=lambda x: x[1]) if spikes else None
    gap20 = (closes[last] / ma20[last] - 1) * 100 if ma20[last] else None
    brk = _breakout(closes, highs)
    brk_ratio = _volume_ratio(vols, brk[0]) if brk else None
    if brk:
        level_i = brk[1]
    else:
        window = range(max(0, last - 60), last)
        level_i = max(window, key=lambda i: (highs[i], i))
    level = highs[level_i]

    macd_up, macd_dn = _last_cross(dif, dea), _last_cross(dif, dea, False)
    kd_up, kd_dn = _last_cross(k9, d9), _last_cross(k9, d9, False)

    def recent_cross(up, down):
        found = [(i, s) for i, s in ((up, 1), (down, -1)) if i is not None and i >= start]
        return {"i": max(found)[0] - start, "up": max(found)[1]} if found else None

    ma_checks = _ma_check(closes, ma20, ma60, dates)
    marks = []
    if mode == "radar":
        strong = bool(brk and brk_ratio and brk_ratio >= BREAK_VOLUME)
        checks = [
            {"ok": strong, "title": "帶量突破前高",
             "text": (f"收盤越過前高 {_price(level)}，量是平常的 {brk_ratio:.1f} 倍" if brk and brk_ratio
                      else f"收盤越過前高 {_price(level)}" if brk else _high_text(closes, highs)),
             "when": _md(dates[brk[0]]) if strong else "還沒"},
            _cross_check("MACD 金叉", "快線在慢線上方，趨勢轉強", "快線還在慢線下方", dif, dea, dates),
            _cross_check("KD 金叉", "K 值在 D 值上方，短線動能轉強", "K 值還在 D 值下方", k9, d9, dates),
            *ma_checks]
        if brk:
            head = "帶量突破前高" if strong else "突破前高，但量能普通"
        elif closes[last] >= level * 0.97:
            head = "逼近前高，還沒突破"
        elif gap20 is not None and gap20 >= 0:
            head = "站在月線上方，還沒突破前高"
        else:
            head = "股價還在月線下方"
        fresh = [i for i in (macd_up, kd_up) if i is not None and i > last - RECENT]
        macd_ok, kd_ok = checks[1]["ok"], checks[2]["ok"]
        if (macd_ok or kd_ok) and fresh:
            tail = "動能剛轉強"
        elif macd_ok and kd_ok:
            tail = "動能偏強"
        elif macd_ok or kd_ok:
            tail = "動能訊號不一致"
        else:
            tail = "動能還沒轉強"
        verdict = f"{head}，{tail}"
        if gap20 is None:
            note = ""
        elif gap20 > 20:
            note = f"收盤已離月線 {gap20:.1f}%，短線追價要小心"
        elif gap20 > 8:
            note = f"收盤離月線 {gap20:.1f}%，位置偏遠"
        elif gap20 >= 0:
            note = f"收盤離月線 {gap20:.1f}%，位置還不遠"
        else:
            note = f"收盤低於月線 {abs(gap20):.1f}%，先看能不能站回去"
        if brk:
            marks.append({"i": brk[0] - start, "at": "close", "text": f"突破前高 {_md(dates[brk[0]])}", "tone": "up"})
    else:
        rising = bool(ma20[last] and n >= 26 and ma20[last - 5] and ma20[last] > ma20[last - 5])
        if run >= 3:
            inst_title, inst_ok = f"法人連買 {run} 天", True
            inst_text = f"累計 +{run_total:,.0f} 張，近 {len(recent10)} 日買 {buy_days} 天"
            inst_when = f"{_md(dates[run_from])} 起"
        else:
            inst_title, inst_ok, inst_when = "法人連買 3 天以上", False, "還沒"
            inst_text = (f"近 {len(recent10)} 日買 {buy_days} 天"
                         + (f"，目前連賣 {-run} 天" if run <= -2 else "") if recent10 else "目前沒有法人買賣資料")
        checks = [
            {"ok": inst_ok, "title": inst_title, "text": inst_text, "when": inst_when},
            ma_checks[0],
            {"ok": bool(brk), "title": "創季線新高",
             "text": f"收盤越過近 60 日最高 {_price(level)}" if brk else _high_text(closes, highs),
             "when": _md(dates[brk[0]]) if brk else "還沒"},
            {"ok": rising, "title": "月線往上走",
             "text": (f"月均價一週內由 {_price(round(ma20[last - 5], 1))} "
                      f"{'升' if rising else '降'}到 {_price(round(ma20[last], 1))}"
                      if ma20[last - 5] else "日線不足，還看不出月線方向"),
             "when": "目前" if rising else "還沒"},
            ma_checks[1]]
        head = (f"法人連買 {run} 天" if run >= 3 else f"法人連賣 {-run} 天" if run <= -3
                else "法人買賣互見" if recent10 else "尚無法人資料")
        tail = ("股價創季線新高" if brk else "股價站在季線上方" if checks[1]["ok"]
                else "股價還在季線下方" if ma60[last] else "上市未滿一季")
        verdict = f"{head}，{tail}"
        if ma60[last] is None:
            note = ""
        elif checks[4]["ok"]:
            note = "月線在季線上方且往上走，中期趨勢偏多" if rising else "月線在季線上方，但已經走平或往下"
        else:
            note = "月線還在季線下方，中期趨勢等它翻上來更穩"
        if brk:
            marks.append({"i": brk[0] - start, "at": "close", "text": f"季線新高 {_md(dates[brk[0]])}", "tone": "up"})
        cross60 = _last_cross(closes, ma60) if checks[1]["ok"] else None
        if cross60 is not None and cross60 >= start:
            marks.append({"i": cross60 - start, "at": "ma60", "text": f"站上季線 {_md(dates[cross60])}", "tone": "season"})

    lines = []
    if mode == "turning" and turning:  # 圖上只標轉折那天和支撐、壓力，不混進別的訊號
        up, day = turning.get("direction") == "up", str(turning.get("data_date") or "")[:10]
        marks = [{"i": dates.index(day) - start, "at": "close", "text": f"法人轉{'買' if up else '賣'} {_md(day)}",
                  "tone": "up" if up else "down"}] if day in dates[start:] else []
        verdict = tail  # 法人買賣上面的卡片講過了
        if turning.get("vol_ratio") and day == dates[last]:
            ratio = float(turning["vol_ratio"])  # 和上面卡片同一個倍數
            spike = (last, ratio) if spike and spike[0] == last else spike
        lines = [{"price": float(turning[key]), "text": f"{name} {_price(float(turning[key]))}"}
                 for key, name in (("resistance", "壓力"), ("support", "支撐")) if turning.get(key)]

    def cut(values, digits=2):
        return [None if v is None else round(v, digits) for v in values[start:]]

    readings = _readings(closes, {"ma5": ma5, "ma20": ma20, "ma60": ma60, "dif": dif, "dea": dea,
                                  "k": k9, "kd": d9, **extra})
    return {
        "mode": mode, "date": dates[last],
        "d": dates[start:], "o": cut(opens), "h": cut(highs), "l": cut(lows), "c": cut(closes),
        "v": [int(v) for v in vols[start:]], "vma": cut(vma, 0),
        "ma5": cut(ma5), "ma20": cut(ma20), "ma60": cut(ma60),
        "k": cut(k9, 1), "kd": cut(d9, 1), "dif": cut(dif, 3), "dea": cut(dea, 3), "hist": cut(hist, 3),
        **{key: cut(values, 0 if key.startswith("obv") else 2 if key in ("bu", "bl", "atr") else 1)
           for key, values in extra.items()},
        "readings": readings, "reads": _reads_summary(readings),
        "inst": [None if v is None else round(v) for v in inst[start:]],
        "level": {"price": level, "i": level_i - start, "day": _md(dates[level_i])},
        "vol": {"ratio": None if ratio is None else round(ratio, 1),
                "spike": None if not spike else {"day": _md(dates[spike[0]]), "ratio": round(spike[1], 1)}},
        "macd_cross": recent_cross(macd_up, macd_dn), "kd_cross": recent_cross(kd_up, kd_dn),
        "run": {"days": run, "total": round(run_total), "i": None if run_from is None else max(0, run_from - start),
                "to": None if not inst_known else inst_known[-1][0] - start},
        "gap20": None if gap20 is None else round(gap20, 1),
        "marks": marks, "lines": lines, "checks": checks, "verdict": verdict, "note": note,
        "trend": _trend_word(closes[last], ma20[last], ma60[last]),
    }
