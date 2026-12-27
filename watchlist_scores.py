"""自選股評分、分數變化與說明。"""
import json
from cum_revenue_repair import _repair_missing_cumulative_revenue
from db_core import get_db_connection, release_db_connection
from etf_info import _compute_etf_watchlist_scores
from industry_data import get_industry_momentum
from institutional_flows import (
    fetch_institutional_data, get_consecutive_days_batch, get_cumulative_net_buy_for_codes,
)
from monthly_revenue import _revenue_cache, fetch_monthly_revenue
from psycopg2.extras import execute_values
from shared_snapshots import _load_shared_data_snapshot
from stock_quotes import get_industry_map, get_realtime_stocks_bulk, stock_display_name
from stock_scores import _build_factor_details, calc_turnover_billion, score_stock_by_category
from stock_valuation import fetch_valuation
from trade_fees import is_etf


# --- 自選股健檢：用長線指標評估「這檔還健康嗎」，不是評估「今天漲不漲」 ---
def score_watchlist_chips(cum_lots, buy_days, streak):
    """
    籌碼分數（0-30）。看的是近10日法人的累計方向與持續性，
    不是單日買賣超——單日雜訊太大，隔天就翻臉的情況很常見。
    """
    if cum_lots > 0:
        base = min(20, 8 + cum_lots / 1500)  # 累計買超越多分數越高，20分封頂
        base += min(10, streak * 2)          # 連續買超再加成
        return round(min(30, base))
    if cum_lots == 0:
        return 12
    # 累計賣超，依賣超幅度扣分
    return max(0, round(10 + cum_lots / 3000))


def score_watchlist_position(price):
    """
    位階分數（0-20）。股價相對近期高點與均線的位置。
    高檔乖離大不代表不好，但持有時該知道自己站在哪。
    """
    score = 0
    close = price.get("close")
    pos = price.get("pos_vs_60d_high")
    ma20 = price.get("ma20")

    # 距離季線高點的位置：貼近高點代表趨勢強，但過度乖離要留意
    if pos is not None:
        if pos >= 0:
            score += 15   # 創新高，趨勢最強
        elif pos >= -8:
            score += 13
        elif pos >= -20:
            score += 9
        elif pos >= -35:
            score += 5
        else:
            score += 2    # 距高點超過35%，明顯轉弱
    else:
        score += 7

    # 站上或跌破20日均線
    if ma20 and close:
        diff = (close - ma20) / ma20 * 100
        if diff >= 20:
            # 乖離過大不直接扣分，也不再因「站得更遠」額外加分。
            # 追高風險改以獨立提示呈現，避免高分系統反而鼓勵追價。
            score += 10   # 與一般站穩均線之上同級
        elif diff >= 0:
            score += 10   # 站穩均線之上
        elif diff >= -8:
            score += 5
        else:
            score += 1    # 跌破均線且距離拉開
    else:
        score += 5

        # 位階只反映價格結構，不讓接近高點本身過度推高健康分。
    return min(20, round(score * 20 / 25))


def build_watchlist_advice(total, chip_score, pos_score, rev_score, val_score,
                           cum_lots, streak, price, cum_yoy, pe):
    """
    把四個面向的訊號合成一句可操作的觀察。
    規則式，不是預測——講的是「現在這組數字代表什麼、該注意什麼」。
    """
    close = price.get("close")
    ma20 = price.get("ma20")
    pos = price.get("pos_vs_60d_high")
    ma_diff = ((close - ma20) / ma20 * 100) if (ma20 and close) else None

    # 最優先：基本面惡化
    if cum_yoy is not None and cum_yoy < 0 and cum_lots < 0:
        return "⚠️ 營收衰退且法人同步出場，兩個面向一起轉弱，建議重新檢視持有理由"

    # 貴 + 弱：本益比偏高但股價已回落一段，通常代表市場在下修對它的成長預期。
    # 這個組合比「跌破月線」更有資訊量（它說明了為什麼弱），所以排在前面。
    #
    # 但不能只看 val_score 低就說「本益比偏高」——分數低有兩種原因：
    #   (a) 本益比真的高
    #   (b) 營收年增暴衝導致 PEG 失真，被降分示警（低基期效應）
    # 情況 (b) 的本益比可能只有 9 倍，硬說「偏高」是明顯錯誤的判讀。
    # 所以要拿實際的 PE 值把關，不是只信分數。
    expensive = pe is not None and pe >= 25
    if expensive and pos is not None and pos <= -20:
        if cum_lots < 0:
            return "🔻 本益比偏高但股價已回落一段，法人同步減碼，市場恐在重新評價其成長性"
        return "🤔 本益比偏高但股價已回落一段，市場可能在重新評價成長性，留意估值是否過去給太高"

    # 低本益比 × 高成長：多半是景氣循環股的獲利高點，或去年基期極低。
    # 這種組合看起來便宜，實際上最危險，值得單獨講一句。
    if (pe is not None and pe <= 15 and cum_yoy is not None and cum_yoy >= 80
            and pos is not None and pos <= -20):
        return ("⚠️ 本益比低但營收年增暴衝，多為低基期或獲利高點造成的失真；"
                "股價已回落一段，留意獲利能否延續")

    # 籌碼與趨勢同時轉弱
    if cum_lots < 0 and ma_diff is not None and ma_diff < 0:
        return "⚠️ 法人賣超且跌破月線，短線偏弱，若持有應設好停損位"

    if cum_lots < 0:
        return "🔻 法人近期站在賣方，但價格結構尚未破壞，可觀察是否只是短線調節"

    # 高乖離示警
    if ma_diff is not None and ma_diff >= 20:
        return "🔥 基本面與籌碼皆強，但短線乖離過大，此時進場成本偏高，等回測均線較穩"

    # 強勢且結構健康
    if total >= 70 and pos is not None and pos >= -8:
        return "✅ 籌碼、位階、基本面三方同向，趨勢完整，持有可續抱並以月線為防守"

    # 基本面好但還在低位（最值得留意的一種）
    if rev_score >= 18 and pos is not None and pos <= -20 and cum_lots > 0:
        return "💡 基本面佳但股價仍距高點一段，法人已在承接，屬落後補漲的觀察對象"

    if val_score <= 8 and rev_score >= 18:
        return "💰 成長性不錯但估值已偏貴，追價空間有限，等回檔較有利"

    if streak >= 3 and pos is not None and pos > -20:
        return "📈 法人持續買超且價格站在相對高位，趨勢延續中"

    if rev_score <= 10:
        return "📉 營收成長動能偏弱，基本面缺乏支撐，僅適合短線看待"

    return "😐 各面向訊號中性，暫無明顯方向，續觀察法人動向與月線支撐"


def _compute_stock_watchlist_scores(codes, allow_network_revenue_repair=True, prices=None):
    """
    prices：已經有人在抓同一批報價時，傳入取得 {代號: 報價} 的函式，就不再抓一次。
    計算個股自選評分；LINE、持股頁、選股台共用「網頁五大因子模型」。
    這裡只統一模型，不調整五大因子的權重／門檻，待成效資料累積後再評估。
    """
    codes = [str(c).strip() for c in codes if c]
    if not codes:
        return {}

    institutional_data = fetch_institutional_data(wait=allow_network_revenue_repair) or {}
    # LINE 即時查詢不能在營收公告期間同步重抓整批官方資料。背景 warmup
    # 已保存最新可用快照；若快照缺資料就讓營收因子顯示資料不足，避免卡住回覆。
    revenue_data = fetch_monthly_revenue(
        homepage=not allow_network_revenue_repair) or {}
    # 五大因子真正使用前，先修補「有月營收、但累計 YoY 為 NULL」的個股。
    # 這是針對目前使用者的自選股做按需修補，不會把單月 YoY 冒充累計 YoY。
    revenue_data = _repair_missing_cumulative_revenue(
        codes, revenue_data, allow_network_fallback=allow_network_revenue_repair)
    valuation_data = fetch_valuation() or {}
    industry_map = get_industry_map() or {}
    momentum_stats = get_industry_momentum(revenue_data, industry_map)
    streaks = get_consecutive_days_batch(codes)
    cum_map = get_cumulative_net_buy_for_codes(codes, days=10)
    price_map = prices() if prices else get_realtime_stocks_bulk(codes)

    correction = (_load_shared_data_snapshot("revenue_repair_v2_status", max_age_seconds=7*86400) or {}).get("payload") or {}
    corrected_codes = set(correction.get("corrected_codes") or [])
    result = {}
    for code in codes:
        stock = price_map.get(code)
        if not stock:
            continue

        cum_lots, buy_days = cum_map.get(code, (0, 0))
        streak = streaks.get(code, 0)
        cum_yoy = revenue_data.get(code, {}).get("cum_yoy_pct")
        val = valuation_data.get(code, {}) or {}
        turnover = calc_turnover_billion(stock.get("close"), stock.get("volume"))

        model = score_stock_by_category(
            code, industry_map, stock, cum_yoy, val, streak,
            cum_lots, turnover, momentum_stats
        )
        # 「位階」與「籌碼／技術」是兩個不同概念：
        # 位階看股價相對 60 日高點與 20 日均線；籌碼／技術則沿用五大因子模型。
        # 舊版曾把 model["chip"] 寫進 position，導致首頁把籌碼／技術分數誤標成位階。
        position_score = score_watchlist_position(stock)
        category = model.get("category")
        total = model.get("total")
        if total is None:
            result[code] = {
                "code": code,
                "name": stock_display_name(code, institutional_data, stock.get("name")),
                "stock": stock,
                "total": None,
                "asset_type": "stock",
                "category": category,
                "factors": [],
                "cum_lots": cum_lots, "buy_days": buy_days, "streak": streak,
                "cum_yoy": cum_yoy, "pe": val.get("pe"),
            }
            continue

        caps = [float(x) for x in model.get("caps", (20,25,30,5,20))]
        factors = [
            {"name": "營收成長", "value": model.get("rev"), "max": caps[0]},
            {"name": "估值", "value": model.get("val"), "max": caps[1]},
            {"name": "產業動能", "value": model.get("mom"), "max": caps[2]},
            {"name": "法人連續性", "value": model.get("streak_score"), "max": caps[3]},
            {"name": "籌碼／技術", "value": model.get("chip"), "max": caps[4]},
        ]
        factor_details = _build_factor_details(
            code, stock, model, cum_yoy, val, streak, cum_lots, category
        )
        for factor in factors:
            detail = next((d for d in factor_details if d.get("name") == factor.get("name")), None)
            factor["details"] = detail.get("lines", []) if detail else []
            if factor["name"] == "營收成長":
                factor["details"].append("資料月份：" + str(_revenue_cache.get("period") or "未提供"))
                if code in corrected_codes:
                    factor["details"].append("營收欄位已更正，修正前的分數不宜直接比較。")
        result[code] = {
            "code": code,
            "name": stock_display_name(code, institutional_data, stock.get("name")),
            "stock": stock,
            "total": int(round(total)),
            "asset_type": "stock",
            "category": category,
            "factors": factors,
            "chip": model.get("chip"),
            "position": position_score,
            "revenue": model.get("rev"),
            "valuation": model.get("val"),
            "momentum": model.get("mom"),
            "streak_score": model.get("streak_score"),
            "chip_tech": model.get("chip"),
            "caps": caps,
            "cum_lots": cum_lots, "buy_days": buy_days, "streak": streak,
            "cum_yoy": cum_yoy, "pe": model.get("pe"), "pb": model.get("pb"),
            "yield": model.get("yield"), "peg": model.get("peg"),
            "val_desc": model.get("val_desc"), "mom_desc": model.get("mom_desc"),
            "data_correction_note": ("本期營收欄位已更正，修正前的歷史分數不宜直接比較。" if code in corrected_codes else None),
            "revenue_period": _revenue_cache.get("period"),
            "turnover": turnover,
        }
    return result


def compute_watchlist_scores(codes, allow_network_revenue_repair=True, prices=None):
    """自選股評分總入口：個股與 ETF 分流，避免用錯商品模型。"""
    normalized = list(dict.fromkeys(
        str(code).strip().upper() for code in (codes or []) if str(code).strip()))
    if not normalized:
        return {}
    stock_codes = [code for code in normalized if not is_etf(code)]
    etf_codes = [code for code in normalized if is_etf(code)]
    result = {}
    if stock_codes:
        result.update(_compute_stock_watchlist_scores(
            stock_codes, allow_network_revenue_repair=allow_network_revenue_repair, prices=prices))
    if etf_codes:
        result.update(_compute_etf_watchlist_scores(etf_codes, prices=prices))
    return result


def save_watchlist_scores(user_id, scores):
    """存下今天的自選股分數。同一天重複寫入會覆蓋，cron 跑兩次也不會重複。"""
    if not scores:
        return
    rows = []
    for s in scores.values():
        factors = s.get("factors") or []
        by_name = {str(x.get("name")): x.get("value") for x in factors if isinstance(x, dict)}
        caps = s.get("caps") or []
        rows.append((
            str(user_id).strip(), s["code"], s.get("total"), s.get("chip"),
            s.get("position"), s.get("revenue"), s.get("valuation"),
            (s.get("stock") or {}).get("close"),
            (s.get("stock") or {}).get("support"),
            (s.get("stock") or {}).get("resistance"),
            s.get("asset_type") or ("etf" if is_etf(s.get("code")) else "stock"),
            s.get("category"), by_name.get("營收成長"), by_name.get("估值"),
            by_name.get("產業動能"), by_name.get("法人連續性"),
            by_name.get("籌碼／技術"), json.dumps(caps, ensure_ascii=False),
        ))
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        execute_values(
            cursor,
            """
            INSERT INTO watchlist_scores
                (user_id, code, snapshot_date, total, chip, position,
                 revenue, valuation, close, support, resistance, asset_type,
                 category, factor_revenue, factor_valuation, factor_momentum,
                 factor_streak, factor_chip_tech, factor_caps)
            VALUES %s
            ON CONFLICT (user_id, code, snapshot_date) DO UPDATE SET
                total = EXCLUDED.total, chip = EXCLUDED.chip,
                position = EXCLUDED.position, revenue = EXCLUDED.revenue,
                valuation = EXCLUDED.valuation, close = EXCLUDED.close,
                support = EXCLUDED.support, resistance = EXCLUDED.resistance,
                asset_type = EXCLUDED.asset_type, category = EXCLUDED.category,
                factor_revenue = EXCLUDED.factor_revenue,
                factor_valuation = EXCLUDED.factor_valuation,
                factor_momentum = EXCLUDED.factor_momentum,
                factor_streak = EXCLUDED.factor_streak,
                factor_chip_tech = EXCLUDED.factor_chip_tech,
                factor_caps = EXCLUDED.factor_caps
            """,
            rows,
            template="(%s, %s, CURRENT_DATE, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            page_size=200,
        )
        conn.commit()
        cursor.close()
    except Exception as e:
        conn.rollback()
        print(f"❌ 寫入自選股評分快照失敗: {e}")
    finally:
        release_db_connection(conn)


def get_previous_scores(user_id, codes, days_back=7):
    """
    取每檔最近一筆「今天以前」的分數，用來比對變化。
    不硬性取昨天：週末與假日沒有快照，取最近一筆有紀錄的才不會整片空白。
    回傳 {code: {"total":…, "date":…, 各分項}}
    """
    codes = [str(c).strip() for c in codes if c]
    if not codes:
        return {}
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT ON (code)
                   code, snapshot_date, total, chip, position, revenue, valuation,
                   asset_type, factor_revenue, factor_valuation, factor_momentum,
                   factor_streak, factor_chip_tech, factor_caps
            FROM watchlist_scores
            WHERE user_id = %s AND code = ANY(%s)
              AND snapshot_date < CURRENT_DATE
              AND snapshot_date >= CURRENT_DATE - %s
            ORDER BY code, snapshot_date DESC
            """,
            (str(user_id).strip(), codes, days_back),
        )
        rows = cursor.fetchall()
        result = {r[0]: {"date": r[1], "total": r[2], "chip": r[3],
                         "position": r[4], "revenue": r[5], "valuation": r[6],
                         "asset_type": r[7] or "stock",
                         "factor_revenue": r[8], "factor_valuation": r[9],
                         "factor_momentum": r[10], "factor_streak": r[11],
                         "factor_chip_tech": r[12], "factor_caps": r[13]}
                  for r in rows}

        # LINE 單次查詢的股票不一定在該使用者自選清單內，因此個人快照可能不存在。
        # 五大因子是全站共用模型，前次分數可安全地從其他使用者已保存的同股票快照補齊；
        # 僅讀取股票代號與分數，不讀取或暴露其他使用者識別資料。
        missing_codes = [code for code in codes if code not in result]
        if missing_codes:
            cursor.execute(
                """
                SELECT DISTINCT ON (code)
                       code, snapshot_date, total, chip, position, revenue, valuation,
                       asset_type, factor_revenue, factor_valuation, factor_momentum,
                       factor_streak, factor_chip_tech, factor_caps
                FROM watchlist_scores
                WHERE code = ANY(%s)
                  AND snapshot_date < CURRENT_DATE
                  AND snapshot_date >= CURRENT_DATE - %s
                ORDER BY code, snapshot_date DESC
                """,
                (missing_codes, days_back),
            )
            fallback_rows = cursor.fetchall()
            for r in fallback_rows:
                result[r[0]] = {"date": r[1], "total": r[2], "chip": r[3],
                                "position": r[4], "revenue": r[5], "valuation": r[6],
                                "asset_type": r[7] or "stock",
                                "factor_revenue": r[8], "factor_valuation": r[9],
                                "factor_momentum": r[10], "factor_streak": r[11],
                                "factor_chip_tech": r[12], "factor_caps": r[13]}
        cursor.close()
        return result
    except Exception as e:
        print(f"❌ 讀取歷史評分失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)


def describe_score_change(cur, prev):
    """
    把分數變化講成一句話，並指出是哪個面向在動。
    只講變化夠大的（±5 分以上）——每天一兩分的波動是雜訊，
    每檔都報一次會讓真正重要的變化被淹沒。
    回傳 (箭頭符號, 說明文字) 或 (None, None)
    """
    if not prev or cur.get("total") is None or prev.get("total") is None:
        return None, None
    cur_type = cur.get("asset_type") or ("etf" if is_etf(cur.get("code")) else "stock")
    prev_type = prev.get("asset_type") or ("etf" if is_etf(cur.get("code")) else "stock")
    # 模型切換時不拿個股舊分項與 ETF 新分項硬比，等下一筆同模型快照。
    if cur_type != prev_type:
        return None, None
    diff = cur["total"] - prev["total"]
    if abs(diff) < 5:
        return None, None

    # 找出貢獻最多的面向，讓「為什麼變」有依據而不只是報數字。
    if cur_type == "etf":
        parts = [("同期超額報酬", (cur.get("chip") or 0) - (prev.get("chip") or 0)),
                 ("價格報酬", (cur.get("position") or 0) - (prev.get("position") or 0)),
                 ("配息殖利率", (cur.get("revenue") or 0) - (prev.get("revenue") or 0)),
                 ("風險控制", (cur.get("valuation") or 0) - (prev.get("valuation") or 0))]
    else:
        parts = [("籌碼", cur["chip"] - prev["chip"]),
                 ("位階", cur["position"] - prev["position"]),
                 ("營收", cur["revenue"] - prev["revenue"]),
                 ("估值", cur["valuation"] - prev["valuation"])]
    driver, dval = max(parts, key=lambda x: abs(x[1]))
    reason = f"，主要來自{driver}{dval:+d}" if abs(dval) >= 3 else ""
    arrow = "📈" if diff > 0 else "📉"
    return arrow, f"{prev['total']}→{cur['total']} 分（{diff:+d}）{reason}"


def build_web_factor_observation(score):
    """以網頁五大因子做純資料歸納；不沿用舊版四因子買賣話術。"""
    factors = [x for x in (score.get("factors") or []) if isinstance(x, dict) and x.get("max")]
    if not factors:
        return "目前沒有足夠的五大因子分項資料。"
    ranked = sorted(factors, key=lambda x: (float(x.get("value") or 0) / float(x.get("max") or 1)), reverse=True)
    strong = ranked[0]
    weak = ranked[-1]
    def label(x):
        ratio = float(x.get("value") or 0) / float(x.get("max") or 1)
        return "偏強" if ratio >= 0.8 else ("中上" if ratio >= 0.6 else ("中性" if ratio >= 0.4 else "偏弱"))
    cat = score.get("category") or "個股"
    return (f"📌 {cat}｜目前相對較強：{strong.get('name')}（{label(strong)}）；"
            f"主要較弱：{weak.get('name')}（{label(weak)}）。"
            "目前先沿用網頁五大因子模型，待成效資料累積後再評估是否調整因子。")
