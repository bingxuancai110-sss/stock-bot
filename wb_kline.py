"""選股工作台「黑馬／雷達」內頁的 K 線資料：日線、均線、副圖，以及由日線算出的判讀。

只做計算，不連網、不碰資料庫；畫圖在 static/workbench-kline.js。
指標算法沿用個股頁（stock_profile），兩邊看到的數字才會一致。
"""
from stock_profile import _kd_series, _ma_series, _macd_series, _ohlc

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


def build_payload(stock, inst_rows, mode):
    """mode: 'radar' 或 'blackhorse'。inst_rows: [(日期, 三大法人合計張數)]，由舊到新。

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

    def cut(values, digits=2):
        return [None if v is None else round(v, digits) for v in values[start:]]

    return {
        "mode": mode, "date": dates[last],
        "d": dates[start:], "o": cut(opens), "h": cut(highs), "l": cut(lows), "c": cut(closes),
        "v": [int(v) for v in vols[start:]], "vma": cut(vma, 0),
        "ma5": cut(ma5), "ma20": cut(ma20), "ma60": cut(ma60),
        "k": cut(k9, 1), "kd": cut(d9, 1), "dif": cut(dif, 3), "dea": cut(dea, 3), "hist": cut(hist, 3),
        "inst": [None if v is None else round(v) for v in inst[start:]],
        "level": {"price": level, "i": level_i - start, "day": _md(dates[level_i])},
        "vol": {"ratio": None if ratio is None else round(ratio, 1),
                "spike": None if not spike else {"day": _md(dates[spike[0]]), "ratio": round(spike[1], 1)}},
        "macd_cross": recent_cross(macd_up, macd_dn), "kd_cross": recent_cross(kd_up, kd_dn),
        "run": {"days": run, "total": round(run_total), "i": None if run_from is None else max(0, run_from - start),
                "to": None if not inst_known else inst_known[-1][0] - start},
        "gap20": None if gap20 is None else round(gap20, 1),
        "marks": marks, "checks": checks, "verdict": verdict, "note": note,
    }
