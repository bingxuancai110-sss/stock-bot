"""個股評分與文字說明：技術面、籌碼面、營收、五因子。"""
from stock_valuation import score_from_valuation



def score_stock_by_category(code, ind_map, price, cum_yoy, val, streak,
                            cum_lots, turnover, momentum_stats):
    """
    依股票所屬類別套用對應的評分規則，讓不同類股的分數可以互相比較。
    回傳 dict，金融股回傳 category="金融" 且 total=None（不評分）。
    """
    cat = stock_category(code, ind_map)
    pe = (val or {}).get("pe")
    pb = (val or {}).get("pb")
    dy = (val or {}).get("yield")

    if cat == "金融":
        # 金融股不評分：真正該看的 ROE、利差、逾放比在免費資料中沒有，
        # 硬給分數只會讓人誤以為那個數字有意義。
        return {"category": cat, "total": None, "pe": pe, "pb": pb, "yield": dy,
                "detail": "金融股不評分，僅列事實供判讀"}

    mom_score, mom_desc = score_from_industry_momentum(
        momentum_stats.get(ind_map.get(str(code).strip())))
    streak_score_raw = score_from_streak(streak)
    chip_amount = score_from_chip_amount(
        cum_lots, price.get("avg_price_10d"), price.get("turnover_10d_billion")
    )
    technical_score = score_from_technical_structure(price)
    chip_tech = round(chip_amount + technical_score)

    # 五大因子 V2 權重：營收成長 20、估值 25、產業動能 30、
    # 法人連續性 5、籌碼／技術 20，合計 100；前端與明細必須沿用同一組上限。
    # 電子與傳產保留各自原有的原始評分門檻，再縮放至相同權重上限。
    if cat == "電子":
        rev = round(score_from_cum_revenue_growth(cum_yoy) * 20 / 40)  # 0-20
        val_score, peg, val_desc = score_from_valuation(pe, cum_yoy)    # 0-25
    else:
        rev = score_revenue_traditional(cum_yoy)                        # 0-20
        val_score, val_desc = score_value_traditional(pb, dy, pe)       # 0-25
        peg = (pe / cum_yoy) if (pe and cum_yoy and cum_yoy > 0) else None

    mom = round(mom_score * 30 / 20)                                    # 0-30
    streak_score = round(streak_score_raw * 5 / 30)                     # 0-5
    chip_tech = round((chip_amount + technical_score) * 2)              # 0-20
    # 統一防線：五大因子先限制在模型正式權重內，避免來源資料或未來改動造成超額分數。
    rev = max(0, min(20, int(round(rev))))
    val_score = max(0, min(25, int(round(val_score))))
    mom = max(0, min(30, int(round(mom))))
    streak_score = max(0, min(5, int(round(streak_score))))
    chip_tech = max(0, min(20, int(round(chip_tech))))
    caps = ("20", "25", "30", "5", "20")

    return {
        "category": cat,
        "total": rev + val_score + mom + streak_score + chip_tech,
        "rev": rev, "val": val_score, "mom": mom,
        "streak_score": streak_score, "chip": chip_tech,
        "chip_amount_score": round(chip_amount, 1),
        "technical_score": round(technical_score, 1),
        "net_amount_billion": (round(float(cum_lots) * float(price.get("avg_price_10d")) / 100_000.0, 2)
                                if cum_lots is not None and price.get("avg_price_10d") is not None else None),
        "turnover_10d_billion": price.get("turnover_10d_billion"),
        "caps": caps, "peg": peg, "pe": pe, "pb": pb, "yield": dy,
        "val_desc": val_desc, "mom_desc": mom_desc,
    }


def _build_factor_details(code, stock, model, cum_yoy, val, streak, cum_lots, category):
    """Build transparent explanations using the SAME color semantics as factor cards.

    Color meaning is intentionally unified everywhere:
      🔴 strong (>=80% of factor max)
      🟡 medium (60-79%)
      🟢 weak (>0-59%)
      ⚪ data / no contribution
    The colors describe scoring strength, not "red=bad / green=good".
    """
    stock = stock or {}
    val = val or {}
    close = stock.get("close")
    ma20 = stock.get("ma20")
    ma20_prev = stock.get("ma20_prev")
    ma60 = stock.get("ma60")
    ma60_prev = stock.get("ma60_prev")
    low10 = stock.get("low_10d")
    high20 = stock.get("high_20d")
    high60 = stock.get("high_60d")
    support = stock.get("support")
    broke_support = bool(stock.get("broke_support"))
    vol_ratio = float(stock.get("vol_ratio") or 0)
    avg_price_10d = stock.get("avg_price_10d")
    turnover10 = stock.get("turnover_10d_billion")

    def fmt_num(v, digits=1):
        try:
            return f"{float(v):.{digits}f}"
        except Exception:
            return "—"

    def signed(v, digits=1, suffix="%"):
        try:
            return f"{float(v):+.{digits}f}{suffix}"
        except Exception:
            return "—"

    def icon(score, max_score):
        try:
            r = float(score) / float(max_score) if float(max_score) > 0 else 0
        except Exception:
            r = 0
        if r >= 0.8:
            return "🔴"
        if r >= 0.6:
            return "🟡"
        if r > 0:
            return "🟢"
        return "⚪"

    # 1) Revenue
    rev_score = float(model.get("rev") or 0)
    rev_max = 20.0
    if cum_yoy is None:
        rev_lines = ["⚪ 最新累計營收年增率無資料，模型使用缺資料基準分"]
    else:
        rev_lines = [f"{icon(rev_score, rev_max)} 累計營收年增 {signed(cum_yoy)}"]
        if category == "電子":
            if cum_yoy >= 50: bucket = "≥50%，落在最高成長級距"
            elif cum_yoy >= 30: bucket = "30%～49.9%，落在高成長級距"
            elif cum_yoy >= 20: bucket = "20%～29.9%，落在成長級距"
            elif cum_yoy >= 10: bucket = "10%～19.9%，落在中度成長級距"
            elif cum_yoy >= 5: bucket = "5%～9.9%，落在低度成長級距"
            elif cum_yoy > 0: bucket = "0%～4.9%，僅保留小幅成長分"
            elif cum_yoy > -10: bucket = "-10%～0%，進入衰退級距"
            else: bucket = "≤-10%，進入最弱級距"
        else:
            if cum_yoy >= 25: bucket = "≥25%，傳產成長最高級距"
            elif cum_yoy >= 15: bucket = "15%～24.9%"
            elif cum_yoy >= 10: bucket = "10%～14.9%"
            elif cum_yoy >= 5: bucket = "5%～9.9%"
            elif cum_yoy > 0: bucket = "0%～4.9%"
            elif cum_yoy > -10: bucket = "-10%～0%"
            else: bucket = "≤-10%"
        rev_lines.append(f"⚪ {bucket} → 營收成長 {rev_score:.0f}/{rev_max:.0f}")
    rev_lines.append(f"⚪ 本因子權重上限 {rev_max:.0f} 分")

    # 2) Valuation
    val_score = float(model.get("val") or 0)
    val_max = 25.0
    val_lines = []
    pe = val.get("pe")
    pb = val.get("pb")
    dy = val.get("yield")
    if category == "電子":
        peg = model.get("peg")
        if pe is not None: val_lines.append(f"⚪ PE {fmt_num(pe)} 倍")
        else: val_lines.append("⚪ PE 無資料")
        if cum_yoy is not None and float(cum_yoy) > 0 and pe is not None:
            val_lines.append(f"⚪ 估值模型使用 PE ÷ 累計營收成長率，PEG ≈ {fmt_num(peg,2) if peg is not None else '—'}")
        elif cum_yoy is not None:
            val_lines.append(f"⚪ 累計營收年增 {signed(cum_yoy)}")
        desc = model.get("val_desc")
        if desc: val_lines.append("⚪ " + str(desc).replace("\n", " ").strip())
    else:
        if pb is not None: val_lines.append(f"⚪ PB {fmt_num(pb,2)} 倍")
        else: val_lines.append("⚪ PB 無資料")
        if dy is not None: val_lines.append(f"⚪ 殖利率 {fmt_num(dy,2)}%")
        else: val_lines.append("⚪ 殖利率無資料")
        if pe is not None: val_lines.append(f"⚪ PE {fmt_num(pe)} 倍（輔助）")
        desc = model.get("val_desc")
        if desc: val_lines.append("⚪ " + str(desc).replace("\n", " ").strip())
    val_lines.append(f"{icon(val_score, val_max)} 本因子得分 {val_score:.0f}/{val_max:.0f}")

    # 3) Industry momentum
    mom_score = float(model.get("mom") or 0)
    mom_max = 30.0
    mom_desc = str(model.get("mom_desc") or "產業動能資料不足").replace("\n", " ").strip()
    mom_lines = ["⚪ " + mom_desc, f"{icon(mom_score, mom_max)} 本因子得分 {mom_score:.0f}/{mom_max:.0f}"]

    # 4) Institutional continuity
    streak_score = float(model.get("streak_score") or 0)
    streak_max = 5.0
    streak_val = int(streak or 0)
    if streak_val >= 8: streak_bucket = "≥8天 → 原始30分"
    elif streak_val >= 5: streak_bucket = "5～7天 → 原始25分"
    elif streak_val >= 3: streak_bucket = "3～4天 → 原始18分"
    elif streak_val >= 2: streak_bucket = "2天 → 原始10分"
    elif streak_val >= 1: streak_bucket = "1天 → 原始5分"
    else: streak_bucket = "0天 → 原始0分"
    streak_lines = [
        f"{icon(streak_score, streak_max)} 法人連續買超 {streak_val} 天",
        f"⚪ {streak_bucket}",
        f"{icon(streak_score, streak_max)} 換算後法人連續性 {streak_score:.0f}/{streak_max:.0f}",
    ]

    # 5) Chip / technical
    chip_score = float(model.get("chip_amount_score") or 0)
    tech_score = float(model.get("technical_score") or 0)
    chip_tech_score = float(model.get("chip") or 0)
    chip_lines = []
    if cum_lots is None or avg_price_10d is None or turnover10 is None:
        chip_lines.append("⚪ 法人資金強度資料不足")
    else:
        net_amt = model.get("net_amount_billion")
        ratio = (float(net_amt) / float(turnover10) * 100.0) if float(turnover10 or 0) > 0 and net_amt is not None else None
        direction = "淨買超" if float(cum_lots) > 0 else "淨賣超／無買超"
        chip_lines.append(f"{icon(chip_score, 5)} 近10日法人{direction} {float(cum_lots):+.0f} 張")
        chip_lines.append(f"⚪ 換算淨買超金額約 {fmt_num(net_amt,2)} 億元")
        chip_lines.append(f"⚪ 占近10日成交金額 {signed(ratio) if ratio is not None else '—'}")
    chip_lines.append(f"{icon(chip_score, 5)} 籌碼子分數 {chip_score:.1f}/5")

    tech_lines = []
    if close is None:
        tech_lines.append("⚪ 股價資料不足，無法判斷技術結構")
    else:
        if ma20 is not None:
            diff20 = (float(close)-float(ma20))/float(ma20)*100 if ma20 else 0
            tech_lines.append(f"{icon(tech_score, 5)} 股價 {fmt_num(close,2)} {'站上' if close >= ma20 else '跌破'} 20MA {fmt_num(ma20,2)}（{signed(diff20)}）")
            if ma20_prev is not None:
                tech_lines.append(f"{icon(tech_score, 5)} 20MA {'向上' if ma20 > ma20_prev else '向下或持平'}（前值 {fmt_num(ma20_prev,2)}）")
        else:
            tech_lines.append("⚪ 20MA 資料不足")
        if ma60 is not None:
            tech_lines.append(f"{icon(tech_score, 5)} 股價 {'站上' if close >= ma60 else '跌破'} 60MA {fmt_num(ma60,2)}")
            if ma60_prev is not None:
                tech_lines.append(f"{icon(tech_score, 5)} 60MA {'向上' if ma60 > ma60_prev else '向下或持平'}")
        if low10 is not None and ma20 is not None and close >= ma20 and low10 <= ma20*1.03:
            tech_lines.append(f"{icon(tech_score, 5)} 近10日曾回踩20MA附近，之後重新站在20MA上方")
        elif support is not None and not broke_support and low10 is not None and low10 <= support*1.03:
            tech_lines.append(f"{icon(tech_score, 5)} 近10日曾回踩支撐 {fmt_num(support,2)} 附近且未有效跌破")
        else:
            tech_lines.append("⚪ 未偵測到明確的近期均線／支撐回踩訊號")
        if high20 is not None and close > high20:
            tech_lines.append(f"{icon(tech_score, 5)} 突破近20日高點")
        else:
            tech_lines.append("⚪ 尚未突破近20日高點")
        if high60 is not None and close >= high60:
            tech_lines.append(f"{icon(tech_score, 5)} 站上近60日高點")
        if high20 is not None and close > high20 and vol_ratio >= 1.3:
            tech_lines.append(f"{icon(tech_score, 5)} 突破時量能約為20日均量 {vol_ratio:.2f} 倍")
        elif vol_ratio >= 1.5 and close >= (ma20 or close):
            tech_lines.append(f"🟡 上攻時量能約為20日均量 {vol_ratio:.2f} 倍")
        else:
            tech_lines.append(f"⚪ 目前量能約為20日均量 {vol_ratio:.2f} 倍，未因量能額外加分")
    tech_lines.append(f"{icon(tech_score, 5)} 技術子分數 {tech_score:.1f}/5")
    chip_lines.append(f"{icon(chip_tech_score, 20)} 籌碼／技術合計 {chip_tech_score:.0f}/20")

    return [
        {"name": "營收成長", "lines": rev_lines},
        {"name": "估值", "lines": val_lines},
        {"name": "產業動能", "lines": mom_lines},
        {"name": "法人連續性", "lines": streak_lines},
        {"name": "籌碼／技術", "lines": ["<b>籌碼 5 分</b>"] + chip_lines + ["<b>技術 5 分</b>"] + tech_lines},
    ]


def score_from_industry_momentum(ind_stats):
    """
    產業動能分數（0-20）。看的是「這檔股票所在的產業，領先群跑得多快」，
    而不是這一家公司自己好不好——後者已由營收成長那項評分。
    回傳 (分數, 說明文字)
    """
    if not ind_stats:
        return 8, "產業動能資料不足"

    p75 = ind_stats["p75"]
    median = ind_stats["median"]
    rank = ind_stats.get("rank")
    count = ind_stats["count"]
    detail = f"（前25%為 {p75:+.1f}%、中位 {median:+.1f}%，{count} 家，排名第 {rank}）"

    if p75 >= 80:
        return 20, f"族群領先群強勁噴發{detail}"
    if p75 >= 50:
        return 17, f"族群領先群高速成長{detail}"
    if p75 >= 30:
        return 14, f"族群領先群成長明確{detail}"
    if p75 >= 15:
        return 10, f"族群領先群穩健成長{detail}"
    if p75 > 0:
        return 5, f"族群成長有限{detail}"
    return 1, f"族群整體衰退{detail}"

# ── 類股分類與各自的評分規則 ──
# 電子、傳產、金融三類的財務結構差很多，用同一套標準會系統性失真：
#   電子成長股 → 看 PEG，營收年增 15% 只算普通
#   傳產循環股 → 看 PB 與殖利率，營收年增 15% 已經很好；
#                而且景氣循環股最危險的時候正好是本益比最低的時候
#   金融股     → 「營收」是利息與投資收益，且真正該看的 ROE、利差、
#                逾放比在免費資料裡都沒有，因此不評分，只列事實
ELECTRONIC_INDUSTRIES = {
    "13",  # 電子工業（舊總類）
    "24",  # 半導體業
    "25",  # 電腦及週邊設備業
    "26",  # 光電業
    "27",  # 通信網路業
    "28",  # 電子零組件業
    "29",  # 電子通路業
    "30",  # 資訊服務業
    "31",  # 其他電子業
    "36",  # 數位雲端
}

# ── BOT 自訂類股歸類 ──
# 這裡不是覆蓋證交所官方產業分類，而是「五大因子評分模型」的分析分組。
# 例如 8996 高力官方產業分類屬電機機械／傳統產業，
# 但因使用者希望在本 BOT 中把它視為電子股，因此套用電子股評分規則。
CUSTOM_ELECTRONIC_CODES = {
    "8996",  # 高力：BOT 分析上歸入電子股
}


def stock_category(code, ind_map):
    """回傳 電子 / 金融 / 傳產；BOT 可用自訂代碼覆蓋官方產業分類。"""
    code = str(code).strip()
    raw = ind_map.get(code)
    ind = str(raw).strip().zfill(2) if raw else ""
    if ind == "17":
        return "金融"
    if code in CUSTOM_ELECTRONIC_CODES or ind in ELECTRONIC_INDUSTRIES:
        return "電子"
    return "傳產"


def score_revenue_traditional(cum_yoy_pct):
    """
    傳產的營收成長分數（0-20）。門檻比電子低：
    電子 +15% 只算普通，傳產 +15% 已經相當好。
    """
    if cum_yoy_pct is None:
        return 6
    if cum_yoy_pct >= 25:
        return 20
    if cum_yoy_pct >= 15:
        return 17
    if cum_yoy_pct >= 10:
        return 14
    if cum_yoy_pct >= 5:
        return 10
    if cum_yoy_pct > 0:
        return 6
    if cum_yoy_pct > -10:
        return 3
    return 0


def score_value_traditional(pb, dividend_yield, pe):
    """
    傳產的估值分數（0-25）。以股價淨值比與殖利率為主，本益比只作輔助。
    循環股的本益比在獲利高點時最低，單看 PE 會在最危險的時候給最高分。
    回傳 (分數, 說明)
    """
    score, parts = 0, []

    if pb is None:
        score += 8
        parts.append("無淨值比資料")
    elif pb <= 0.8:
        score += 14
        parts.append(f"PB {pb:.2f}，低於淨值")
    elif pb <= 1.2:
        score += 12
        parts.append(f"PB {pb:.2f}，接近淨值")
    elif pb <= 2.0:
        score += 8
        parts.append(f"PB {pb:.2f}")
    elif pb <= 3.5:
        score += 4
        parts.append(f"PB {pb:.2f} 偏高")
    else:
        score += 1
        parts.append(f"PB {pb:.2f} 明顯偏高")

    if dividend_yield is None:
        score += 3
        parts.append("無殖利率資料")
    elif dividend_yield >= 6:
        score += 11
        parts.append(f"殖利率 {dividend_yield:.1f}%")
    elif dividend_yield >= 4:
        score += 9
        parts.append(f"殖利率 {dividend_yield:.1f}%")
    elif dividend_yield >= 2:
        score += 6
        parts.append(f"殖利率 {dividend_yield:.1f}%")
    elif dividend_yield > 0:
        score += 3
        parts.append(f"殖利率 {dividend_yield:.1f}% 偏低")
    else:
        score += 1
        parts.append("未配息")

    if pe:
        parts.append(f"PE {pe:.1f}")
    return min(25, score), "，".join(parts)


def score_from_cum_revenue_growth(cum_yoy_pct):
    """
    累計營收年增率轉分數（0-40）。用「今年至今 vs 去年同期」而非單月，
    比較不會被單月出貨遞延或去年基期異常扭曲，適合長線判斷。
    """
    if cum_yoy_pct is None:
        return 8  # 無資料給基本分，不因缺資料被過度懲罰
    if cum_yoy_pct >= 50:
        return 40
    if cum_yoy_pct >= 30:
        return 34
    if cum_yoy_pct >= 20:
        return 28
    if cum_yoy_pct >= 10:
        return 22
    if cum_yoy_pct >= 5:
        return 16
    if cum_yoy_pct > 0:
        return 10
    if cum_yoy_pct > -10:
        return 4
    return 0


def score_from_streak(streak):
    """連續買超天數轉分數（0-30）。連續性比單日大買更能代表法人真的在佈局。"""
    if streak >= 8:
        return 30
    if streak >= 5:
        return 25
    if streak >= 3:
        return 18
    if streak >= 2:
        return 10
    if streak >= 1:
        return 5
    return 0


def _turning_reason_details(inst_item, stock, direction, cross_up, cross_down,
                            up_streak, down_streak, vol_ratio, broke_support,
                            prior_days=5):
    """把轉折判斷用到的原始數值轉成逐項事實；不使用泛化的方向變化文案。"""
    current = inst_item.get("current") or {}
    prior_avg = inst_item.get("prior_avg") or {}
    investor_names = {"foreign": "外資", "trust": "投信", "dealer": "自營商"}

    def fmt_lots(value):
        try:
            return f"{float(value):+,.0f} 張"
        except (TypeError, ValueError):
            return "資料不足"

    def fmt_abs_lots(value):
        try:
            return f"{abs(float(value)):,.0f} 張"
        except (TypeError, ValueError):
            return "資料不足"

    def side_text(value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return "方向不明"
        if value > 0:
            return "買超"
        if value < 0:
            return "賣超"
        return "接近中性"

    def fmt_price(value):
        try:
            return f"{float(value):,.2f}"
        except (TypeError, ValueError):
            return "資料不足"

    details = []
    for key in ("foreign", "trust", "dealer"):
        current_value = current.get(key)
        prior_value = prior_avg.get(key)
        if current_value is None or prior_value is None:
            continue
        name = investor_names[key]
        try:
            current_number = float(current_value)
            prior_number = float(prior_value)
        except (TypeError, ValueError):
            continue
        if current_number > 0 and prior_number < 0:
            details.append(
                f"{name}由前{prior_days}日平均賣超 {abs(prior_number):,.0f} 張，"
                f"轉為今日買超 {current_number:,.0f} 張")
        elif current_number < 0 and prior_number > 0:
            details.append(
                f"{name}由前{prior_days}日平均買超 {prior_number:,.0f} 張，"
                f"轉為今日賣超 {abs(current_number):,.0f} 張")

    total = current.get("total", inst_item.get("current_total_lots"))
    prior_total = prior_avg.get("total", inst_item.get("prior_avg_total_lots"))
    if total is not None:
        total_text = (f"三大法人今日{side_text(total)} {fmt_abs_lots(total)}")
        if prior_total is not None:
            total_text += f"；前{prior_days}日平均{side_text(prior_total)} {fmt_abs_lots(prior_total)}"
        details.append(total_text)

    ratio = inst_item.get("magnitude_ratio")
    try:
        if ratio is not None and float(ratio) >= 2.5:
            details.append(f"今日合計絕對值約為前{prior_days}日平均的 {float(ratio):.1f} 倍")
    except (TypeError, ValueError):
        pass

    close = stock.get("close")
    ma20 = stock.get("ma20")
    if cross_up and close is not None and ma20 is not None:
        details.append(f"收盤 {fmt_price(close)} 站回20日均線 {fmt_price(ma20)}")
    elif cross_down and close is not None and ma20 is not None:
        details.append(f"收盤 {fmt_price(close)} 跌破20日均線 {fmt_price(ma20)}")
    elif close is not None and ma20 is not None:
        relation = "高於" if float(close) >= float(ma20) else "低於"
        details.append(f"收盤 {fmt_price(close)}，目前{relation}20日均線 {fmt_price(ma20)}，本日未形成均線穿越")
    else:
        details.append("20日均線資料不足，無法判定站回或跌破")

    if direction == "up":
        details.append(f"連續上漲 {up_streak} 天" if up_streak else "今日未形成連續上漲")
    elif direction == "down":
        details.append(f"連續下跌 {down_streak} 天" if down_streak else "今日未形成連續下跌")

    if vol_ratio > 0:
        details.append(f"成交量約為20日均量 {vol_ratio:.1f} 倍")
    else:
        details.append("20日均量資料不足")

    support = stock.get("support")
    resistance = stock.get("resistance")
    if support is not None:
        if broke_support:
            details.append(f"現價 {fmt_price(close)} 已跌破近期支撐參考 {fmt_price(support)}")
        else:
            details.append(f"現價 {fmt_price(close)} 尚在近期支撐 {fmt_price(support)} 上方")
    else:
        details.append("近期支撐資料不足")
    if resistance is not None:
        details.append(f"近期壓力參考 {fmt_price(resistance)}")
    return details[:10]


def macd_cross_state(stock, fast=12, slow=26, signal=9, recent_days=5):
    """
    MACD 交叉判斷（DIF 穿越 MACD 訊號線）。

    DIF   = EMA(12) − EMA(26)
    MACD  = DIF 的 EMA(9)
    柱狀體 = DIF − MACD

    只描述事實，不加分、不改變雷達的篩選與排序。

    回傳 "MACD 金叉" / "MACD 死叉" / None。
    需要至少 slow + signal + recent_days 根日K；不足回 None，
    不用較短區間硬算——樣本不夠時 EMA 還沒收斂，算出來的交叉不可信。
    """
    closes = (stock or {}).get("closes") or []
    need = slow + signal + recent_days
    if len(closes) < need:
        return None

    def ema_series(values, period):
        """回傳與輸入等長的 EMA 序列；前 period 筆用簡單平均起步。"""
        if len(values) < period:
            return []
        k = 2.0 / (period + 1)
        seed = sum(values[:period]) / period
        out = [None] * (period - 1) + [seed]
        prev = seed
        for v in values[period:]:
            prev = v * k + prev * (1 - k)
            out.append(prev)
        return out

    fast_ema = ema_series(closes, fast)
    slow_ema = ema_series(closes, slow)
    if not fast_ema or not slow_ema:
        return None

    dif = [(f - s_) if (f is not None and s_ is not None) else None
           for f, s_ in zip(fast_ema, slow_ema)]
    dif_valid = [x for x in dif if x is not None]
    if len(dif_valid) < signal + recent_days:
        return None

    sig = ema_series(dif_valid, signal)
    if not sig:
        return None
    # 對齊：sig 對應 dif_valid 的尾段
    pairs = [(d, m) for d, m in zip(dif_valid, sig) if m is not None]
    if len(pairs) < recent_days + 1:
        return None

    today_dif, today_sig = pairs[-1]
    for back in range(1, recent_days + 1):
        if len(pairs) <= back:
            break
        prev_dif, prev_sig = pairs[-1 - back]
        if prev_dif <= prev_sig and today_dif > today_sig:
            return "MACD 金叉"
        if prev_dif >= prev_sig and today_dif < today_sig:
            return "MACD 死叉"
    return None


def golden_cross_state(stock, short_n=20, long_n=60, recent_days=5):
    """
    判斷 20 日均線與 60 日均線（季線）的黃金／死亡交叉。

    只描述事實，不加分、不改變雷達的篩選與排序——
    交接文件明訂不可因畫面需求自行改分數或排序，
    所以這裡只回傳一個標籤，讓使用者自己判斷。

    回傳：
      "黃金交叉" —— 近 N 日內 20MA 由下向上穿過 60MA
      "死亡交叉" —— 近 N 日內 20MA 由上向下穿過 60MA
      "站上季線" —— 沒有剛交叉，但 20MA 已在 60MA 上方
      None      —— 資料不足或不符合上述任一種

    需要至少 long_n + recent_days 根日K；不足就回 None，
    不用較短的區間硬算——那算出來的「季線」不是季線。
    """
    closes = (stock or {}).get("closes") or []
    need = long_n + recent_days
    if len(closes) < need:
        return None

    def ma(values, n, offset):
        """offset=0 是最新一日，往前推 offset 日的 n 日均線。"""
        end = len(values) - offset
        if end - n < 0:
            return None
        window = values[end - n:end]
        return sum(window) / n if window else None

    today_short, today_long = ma(closes, short_n, 0), ma(closes, long_n, 0)
    if today_short is None or today_long is None:
        return None

    # 往前找 recent_days 天內有沒有發生穿越
    for back in range(1, recent_days + 1):
        prev_short, prev_long = ma(closes, short_n, back), ma(closes, long_n, back)
        if prev_short is None or prev_long is None:
            break
        if prev_short <= prev_long and today_short > today_long:
            return "黃金交叉"
        if prev_short >= prev_long and today_short < today_long:
            return "死亡交叉"

    return "站上季線" if today_short > today_long else None


def _breakout_label(stock):
    """
    以既有的位階欄位判斷價格突破狀態，不做新的計算。

    resistance 為 None 代表已突破近 60 日高點（既有 fmt_resistance 的口徑）；
    pos_vs_60d_high 貼近 0 表示就在高點附近；跌破近期低點則反向標示。
    判斷不到就回 None，畫面不顯示，不硬給一個模稜兩可的字。
    """
    if not stock:
        return None
    if stock.get("resistance") is None and stock.get("close"):
        return "突破60日高"
    pos = stock.get("pos_vs_60d_high")
    if pos is not None:
        if pos >= -1:
            return "逼近60日高"
        if pos <= -30:
            return "距高點逾三成"
    if stock.get("broke_support"):
        return "跌破近期支撐"
    return None

# --- 真實評分邏輯 ---
def score_from_net_lots(lots):
    """保留舊函式供相容舊畫面；五大因子不再用張數直接計分。"""
    if lots >= 5000: return 40
    if lots >= 2000: return 35
    if lots >= 1000: return 28
    if lots >= 300: return 20
    if lots >= 50: return 12
    if lots > 0: return 5
    return 0


def calc_turnover_billion(close, volume_shares):
    """成交金額（億元）。"""
    if not close or not volume_shares:
        return 0.0
    return (close * volume_shares) / 100_000_000


def score_from_chip_amount(net_lots, avg_price_10d, turnover_10d_billion):
    """
    籌碼 0-5 分：用「近10日法人淨買超金額 / 近10日成交金額」評估資金強度。
    不直接用張數，避免 10 元股與 10,000 元股的張數不可比。
    """
    if net_lots is None or avg_price_10d is None or turnover_10d_billion is None:
        return 0.0
    if turnover_10d_billion <= 0 or net_lots <= 0:
        return 0.0
    net_amount_billion = float(net_lots) * float(avg_price_10d) / 100_000.0
    ratio_pct = net_amount_billion / float(turnover_10d_billion) * 100.0
    if ratio_pct >= 15:
        return 5.0
    if ratio_pct >= 10:
        return 4.2
    if ratio_pct >= 5:
        return 3.2
    if ratio_pct >= 2:
        return 2.0
    if ratio_pct > 0:
        return 0.8
    return 0.0


def score_from_technical_structure(price):
    """
    技術 0-5 分：看趨勢、均線位置、回踩支撐、突破與量價確認，
    不再用「今日漲跌幅」直接代表技術強弱。
    """
    if not price:
        return 0.0
    close = price.get("close")
    ma20 = price.get("ma20")
    ma20_prev = price.get("ma20_prev")
    ma60 = price.get("ma60")
    ma60_prev = price.get("ma60_prev")
    low_10d = price.get("low_10d")
    high_20d = price.get("high_20d")
    high_60d = price.get("high_60d")
    support = price.get("support")
    broke_support = bool(price.get("broke_support"))
    vol_ratio = price.get("vol_ratio") or 0

    if close is None:
        return 0.0

    score = 0.0

    # 1) 趨勢結構：價格站在均線之上，且均線本身向上。
    if ma20 and close >= ma20:
        score += 0.75
    if ma20 and ma20_prev and ma20 > ma20_prev:
        score += 0.75

    # 2) 均線位置：避免只因離20MA太遠就被當成「更強」。
    if ma20:
        diff20 = (close - ma20) / ma20 * 100
        if 0 <= diff20 <= 15:
            score += 0.5
        elif diff20 > 15:
            score += 0.3
    if ma60 and close >= ma60:
        score += 0.5

    # 3) 回踩支撐後守住：最近10日曾靠近20MA／支撐，現在重新站上。
    pullback = False
    if ma20 and low_10d is not None and close >= ma20:
        pullback = low_10d <= ma20 * 1.03
    if support and close >= support and not broke_support:
        if low_10d is not None and low_10d <= support * 1.03:
            pullback = True
    if pullback:
        score += 1.0

    # 4) 突破結構：近20日／60日高點，不用今天漲幅判斷。
    if high_20d and close > high_20d:
        score += 0.6
    if high_60d and close >= high_60d:
        score += 0.4

    # 5) 量價確認：只有在突破或明確上攻時才給量能加分。
    if high_20d and close > high_20d and vol_ratio >= 1.3:
        score += 0.5
    elif vol_ratio >= 1.5 and close >= (ma20 or close):
        score += 0.3

    return round(min(5.0, score), 1)


def score_from_technical(pct, turnover_billion):
    """舊介面相容函式；五大因子不再使用此舊的單日量價算法。"""
    pct_score = max(0, min(30, pct * 3))
    vol_score = max(0, min(30, turnover_billion))
    return round(pct_score + vol_score)


def fmt_resistance(r):
    """
    壓力為 None 代表「近 60 日內找不到更高的價位」，不等於上方真的沒有賣壓——
    更早之前的套牢區這個窗口看不到。寫「無壓力位」會讓人以為頭上淨空，
    所以改成明講判斷範圍。
    """
    return f"{r}" if r is not None else "近60日創高（更早的套牢區未納入）"


def fmt_support(price):
    """支撐顯示。近期支撐全跌破時要講清楚，否則只看到一個數字會誤以為還撐得住。"""
    s = price.get("support")
    if price.get("broke_support"):
        return f"{s}（已跌破近期支撐）"
    return f"{s}"


def build_position_desc(price):
    """
    描述「這根K棒站在什麼位置」，讓突破、追高、無量漲停能被區分開來。
    只陳述事實，不下買賣結論。
    """
    parts = []
    close = price.get("close")
    h20, h60 = price.get("high_20d"), price.get("high_60d")
    ma20 = price.get("ma20")
    vol_ratio = price.get("vol_ratio")
    up_streak = price.get("up_streak", 0)
    pos = price.get("pos_vs_60d_high")

    # 位階
    if h60 and close >= h60:
        parts.append("・突破近60日高點（創季線以來新高）")
    elif h20 and close >= h20:
        parts.append("・突破近20日高點")
    elif pos is not None:
        parts.append(f"・距近60日高點 {pos:+.1f}%")

    # 與均線關係
    if ma20 and close:
        diff = (close - ma20) / ma20 * 100
        if diff >= 15:
            parts.append(f"・站上20日均線 {diff:+.1f}%，乖離偏大")
        else:
            parts.append(f"・20日均線 {ma20}（{diff:+.1f}%）")

    # 量能相對自己過去的水準
    if vol_ratio:
        if vol_ratio >= 3:
            parts.append(f"・量能為20日均量的 {vol_ratio} 倍，爆量")
        elif vol_ratio >= 1.5:
            parts.append(f"・量能為20日均量的 {vol_ratio} 倍，明顯放大")
        elif vol_ratio < 0.8:
            parts.append(f"・量能僅20日均量的 {vol_ratio} 倍，量縮")
        else:
            parts.append(f"・量能為20日均量的 {vol_ratio} 倍")

    # 連漲／連跌天數。注意 up_streak==0 是「今天沒漲」，不是「首根上漲」。
    down_streak = price.get("down_streak", 0)
    if up_streak >= 5:
        parts.append(f"・已連續上漲 {up_streak} 天")
    elif up_streak >= 2:
        parts.append(f"・連續上漲 {up_streak} 天")
    elif up_streak == 1:
        parts.append("・今日為近期首根上漲K棒")
    elif down_streak >= 5:
        parts.append(f"・已連續下跌 {down_streak} 天")
    elif down_streak >= 2:
        parts.append(f"・連續下跌 {down_streak} 天")
    elif down_streak == 1:
        parts.append("・今日翻黑，為近期首根下跌K棒")

    return "\n".join(parts) if parts else "・位階資料不足"


def build_technical_desc(pct, volume_lots, net_lots, turnover_billion=None):
    parts = []
    if pct >= 3:
        parts.append(f"・當日大漲 {pct:.2f}%，漲勢強勁")
    elif pct >= 1:
        parts.append(f"・當日上漲 {pct:.2f}%")
    elif pct <= -3:
        parts.append(f"・當日重挫 {pct:.2f}%，賣壓沉重")
    elif pct < 0:
        parts.append(f"・當日下跌 {pct:.2f}%")
    else:
        parts.append(f"・當日持平（{pct:+.2f}%）")

    if turnover_billion is None:
        parts.append(f"・成交量 {volume_lots:,} 張")
    elif turnover_billion >= 50:
        parts.append(f"・成交金額 {turnover_billion:.1f} 億（{volume_lots:,} 張），量能爆發")
    elif turnover_billion >= 15:
        parts.append(f"・成交金額 {turnover_billion:.1f} 億（{volume_lots:,} 張），量能明顯放大")
    else:
        parts.append(f"・成交金額 {turnover_billion:.1f} 億（{volume_lots:,} 張）")

    if net_lots > 0:
        parts.append(f"・三大法人合計買超 {net_lots:,} 張")
    elif net_lots < 0:
        parts.append(f"・三大法人合計賣超 {abs(net_lots):,} 張，籌碼面偏空")
    else:
        parts.append("・三大法人買賣持平")

    return "\n".join(parts)


def build_risk_desc(pct, net_lots):
    if net_lots < 0 and pct > 0:
        return "・法人籌碼與股價走勢背離（法人賣超但股價上漲），須留意隔日反轉風險"
    if pct >= 5:
        return "・短線漲幅已大，乖離率偏高，慎防獲利了結賣壓"
    if net_lots > 0 and pct > 0:
        return "・籌碼與價格同步走強，仍須留意大盤系統性風險"
    return "・盤勢仍有變數，操作務必自行設好停損停利"


def score_from_revenue_growth(yoy_pct):
    """依營收年增率評分，作為「有題材／獲利」的量化依據（0-50分）。"""
    if yoy_pct is None:
        return 0
    if yoy_pct >= 50:
        return 50
    if yoy_pct >= 30:
        return 40
    if yoy_pct >= 15:
        return 30
    if yoy_pct >= 5:
        return 20
    if yoy_pct > 0:
        return 10
    return 0
