"""選股紀錄：每天存名單、事後驗證報酬、分析因子。"""
import json
import math
import re
import time
from background_jobs import _background_work_memory_safe
from datetime import date, datetime, timedelta, timezone
from db_core import get_db_connection, release_db_connection
from institutional_flows import _get_turning_web_snapshot
from market_index import fetch_taiex_summary
from price_history import _workbench_number, trading_days_since
from psycopg2.extras import execute_values
from shared_snapshots import _SHARED_SNAPSHOT_MAX_AGE, _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import get_industry_map, get_realtime_stocks_bulk, industry_name, normalize_code
from trade_fees import is_etf
from tw_calendar import _is_taiwan_intraday_window, as_taiwan_datetime, is_twse_trading_day, taiwan_today



def _sync_today_pick_factors_from_screener_snapshot(mode):
    """把今日最新完整選股快照的五項因子補進 pick_history。

    這是成效實驗的保險帶：即使某次計算只更新了 screener_result_snapshots、
    或舊版 save_picks 曾經漏寫子分數，今天的推薦仍會有完整的五項因子。
    不從其他日期猜資料，也不覆蓋已有的非 NULL 歷史值。
    """
    mode = str(mode or "").strip()
    if mode not in ("blackhorse", "radar"):
        return 0
    snap = _load_persisted_screener_snapshot(mode)
    if not snap or not isinstance(snap.get("rows"), list):
        return 0
    _record_closing_picks(mode)
    today = snap.get("source_date")
    rows = _ranked_picks(snap.get("rows"))
    if not rows:
        return 0
    conn = None
    updated = 0
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        for rank, r in enumerate(rows[:5], 1):
            code = str(r.get("code") or "").strip()
            if not re.fullmatch(r"\d{4}", code):
                continue
            vals = []
            for key in ("rev", "val", "mom", "streak_score", "chip"):
                v = _workbench_number(r.get(key))
                vals.append(v)
            # 只更新當日紀錄；NULL 用新快照補，已有值保留。
            cur.execute("""
                UPDATE pick_history
                SET score_rev = COALESCE(score_rev, %s),
                    score_val = COALESCE(score_val, %s),
                    score_mom = COALESCE(score_mom, %s),
                    score_streak = COALESCE(score_streak, %s),
                    score_chip = COALESCE(score_chip, %s)
                WHERE mode = %s AND code = %s AND pick_date = %s
            """, (*vals, mode, code, today))
            updated += cur.rowcount
        conn.commit()
        cur.close()
        if updated:
            print(f"💾 成效實驗補齊今日 {mode} 五項因子：{updated} 筆")
    except Exception as exc:
        if conn:
            conn.rollback()
        print(f"⚠️ 補齊今日 {mode} 因子失敗：{exc}")
    finally:
        if conn:
            release_db_connection(conn)
    return updated


def analyze_pick_factors(mode, days=90, price_map=None, sync_factors=True):
    """
    選股因子分析：把既有推薦紀錄按不同維度切開，看哪一群表現好、哪一群拖累。

    只做分組統計，不產生新的訊號、分數或排序規則——
    目的是提供調整既有規則的依據，而不是自己發明規則。

    能回答的問題（受限於 pick_history 目前存的欄位）：
      ・分數高的真的比較會漲嗎（黑馬的評分有沒有預測力）
      ・第 1 名真的比第 5 名好嗎（名次排序有沒有意義）
      ・哪些產業在拖累
      ・報酬是不是集中在某幾個推薦日（樣本獨立性）

    注意：五個子分數現在已存進 pick_history；但樣本仍在累積，不能只靠小樣本調權重。
    另外提供「推薦日等權」統計，避免同一天 5 檔被當成 5 個獨立實驗。
    """
    if sync_factors:_sync_today_pick_factors_from_screener_snapshot(mode)
    picks = get_picks_since(mode, days)
    if not picks:
        return None

    # 已保存資料與成熟可驗證資料分開計算。
    # 今天重新快照的資料已可用來做「因子保存」實驗，但尚未滿 5 日，
    # 不能把未成熟報酬拿來算成效。因此畫面會明確顯示「已保存／成熟可驗證」。
    factor_fields = ("score_rev", "score_val", "score_mom", "score_streak", "score_chip")
    stored_factor_counts = {}
    stored_factor_days = {}
    for field in factor_fields:
        valid = []
        for p in picks:
            try:
                v = p.get(field)
                if v is None or v == "" or isinstance(v, bool):
                    continue
                v = float(v)
                if math.isfinite(v):
                    valid.append(p)
            except (TypeError, ValueError, OverflowError):
                continue
        stored_factor_counts[field] = len(valid)
        stored_factor_days[field] = len(set(str(x.get("date"))[:10] for x in valid))

    span = "1y" if days > 120 else "6mo"
    if price_map is None:
        price_map = _review_price_map(list({p["code"] for p in picks}),span)
    today = taiwan_today()

    rows = []
    for p in picks:
        cur = price_map.get(p["code"])
        if not cur or not p.get("price"):
            continue
        # PostgreSQL DATE 通常回傳 datetime.date，但部分部署／驅動可能回傳
        # datetime 或 ISO 字串。統一成 date，避免因「date 與 datetime 不可比較」
        # 讓整個因子分析三種模式一起失敗。
        pick_date = p.get("date")
        if isinstance(pick_date, datetime):
            pick_date = pick_date.date()
        elif isinstance(pick_date, str):
            try:
                pick_date = datetime.fromisoformat(pick_date[:10]).date()
            except (TypeError, ValueError):
                try:
                    pick_date = datetime.strptime(pick_date[:10], "%Y-%m-%d").date()
                except (TypeError, ValueError):
                    continue
        if not isinstance(pick_date, date):
            continue
        elapsed = (today - pick_date).days
        if elapsed < 5:                      # 未滿 5 日的不納入，跟成效頁一致
            continue
        try:
            ret, _adjusted, _split_detected = _pick_return_split_safe(
                cur, pick_date, p["price"])
        except Exception as exc:
            print(f"⚠️ 因子分析單筆報酬計算失敗 {p.get('code')}: {type(exc).__name__}: {exc}")
            continue
        # 成效統計只接受真正的數值。若歷史資料某欄意外變成 dict/list，
        # 不可以讓 sum()/median 把整個模式打死，也不能把 dict 猜成數字。
        try:
            if isinstance(ret, bool) or ret is None:
                continue
            ret = float(ret)
            if not math.isfinite(ret):
                continue
        except (TypeError, ValueError, OverflowError):
            print(f"⚠️ 因子分析忽略非數值報酬 {p.get('code')}: {type(ret).__name__}")
            continue
        rows.append({**p, "date": pick_date, "ret": ret, "elapsed": elapsed,
                     "split_adjusted": _split_detected})

    def _numeric_returns(items):
        vals = []
        for r in items:
            v = r.get("ret") if isinstance(r, dict) else None
            try:
                if isinstance(v, bool) or v is None:
                    continue
                v = float(v)
                if math.isfinite(v):
                    vals.append(v)
            except (TypeError, ValueError, OverflowError):
                continue
        return vals

    if len(rows) < 5:
        # 保持回傳結構完整，避免「樣本不足」被 render_pick_factors 誤報成資料格式錯誤。
        vals = sorted(_numeric_returns(rows))
        if vals:
            n0 = len(vals)
            med0 = vals[n0 // 2] if n0 % 2 else (vals[n0 // 2 - 1] + vals[n0 // 2]) / 2
            overall0 = {"n": n0, "avg": sum(vals) / n0, "median": med0,
                        "win": sum(1 for v in vals if v > 0) / n0 * 100}
        else:
            overall0 = {"n": 0, "avg": None, "median": None, "win": None}
        return {"n": len(rows), "groups": [],
                "days_spread": len(set(r["date"] for r in rows)),
                "overall": overall0,
                "stored_n": len(picks),
                "stored_days": len(set(str(x.get("date"))[:10] for x in picks)),
                "stored_factor_counts": stored_factor_counts,
                "stored_factor_days": stored_factor_days}

    def stat(items):
        vals = _numeric_returns(items)
        if not vals:
            return {"n": 0, "avg": None, "median": None, "win": None}
        vals = sorted(vals)
        n = len(vals)
        med = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
        return {"n": n, "avg": sum(vals) / n, "median": med,
                "win": len([v for v in vals if v > 0]) / n * 100}

    def day_equal_stat(items):
        # 同一天先平均，再讓每個推薦日各占 1 票。
        by_day = {}
        for r in items:
            if r.get("ret") is not None:
                by_day.setdefault(r["date"], []).append(r["ret"])
        day_vals = [sum(_numeric_returns([{"ret": x} for x in v])) / len(_numeric_returns([{"ret": x} for x in v]))
                    for v in by_day.values() if _numeric_returns([{"ret": x} for x in v])]
        if not day_vals:
            return {"n": 0, "avg": None, "median": None, "win": None}
        vals = sorted(day_vals)
        n = len(vals)
        med = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
        return {"n": n, "avg": sum(vals) / n, "median": med,
                "win": len([v for v in vals if v > 0]) / n * 100}

    groups = []
    groups.append(("整體（推薦日等權）", [("每個推薦日先平均", day_equal_stat(rows))]))

    # ── 依名次 ──
    # 如果排序有意義，前段名次的報酬應該系統性優於後段。
    front = [r for r in rows if (r.get("rank") or 99) <= 2]
    back = [r for r in rows if (r.get("rank") or 99) >= 3]
    if front and back:
        groups.append(("依名次", [("第 1–2 名", stat(front)), ("第 3–5 名", stat(back))]))

    # ── 依分數 ──（雷達沒有分數，只有黑馬適用）
    scored = []
    for r in rows:
        try:
            if r.get("score") is not None and str(r.get("score")).strip() != "":
                r["_score_num"] = float(r.get("score"))
                scored.append(r)
        except (TypeError, ValueError):
            continue
    if len(scored) >= 8:
        cut = sorted(r["_score_num"] for r in scored)[len(scored) // 2]
        hi = [r for r in scored if r["_score_num"] >= cut]
        lo = [r for r in scored if r["_score_num"] < cut]
        if hi and lo:
            groups.append((f"依分數（以 {cut} 分為界）",
                           [(f"高分組 ≥{cut}", stat(hi)), (f"低分組 <{cut}", stat(lo))]))

    # ── 依各評分成分 ──
    #
    # 只看總分只能得出「這套評分沒有預測力」，卻不知道是哪一項沒用。
    # 黑馬總分是五項相加，可能其中兩項有效、被另外三項的雜訊蓋掉；
    # 也可能有某一項是反向的，正在扣分。逐項拆開才看得出來。
    #
    # 每一項用該項自己的中位數切兩組（不是用滿分比例）——
    # 各項的滿分不同（營收 25、籌碼技術 10），用固定門檻會切得很不平均。
    for field, label, cap in (("score_rev", "營收", 25),
                              ("score_val", "估值", 20),
                              ("score_mom", "產業動能", 20),
                              ("score_streak", "連續性", 20),
                              ("score_chip", "籌碼技術", 10)):
        have = []
        for r in rows:
            try:
                if r.get(field) is not None and str(r.get(field)).strip() != "":
                    r[f"_{field}_num"] = float(r.get(field))
                    have.append(r)
            except (TypeError, ValueError):
                continue
        # 權重調整前的最低門檻：兩組都至少 10 筆。
        # 不足時也要把該因子列出來，明確告訴使用者「還不能判斷」，
        # 不能因為程式直接跳過而讓人誤以為這個因子沒有資料。
        if len(have) < 20:
            groups.append((f"依{label}得分（滿分 {cap}）",
                           [(f"{label}：樣本不足，暫不判斷",
                             {"n": len(have), "avg": None, "median": None,
                              "win": None, "insufficient": True,
                              "stored_n": stored_factor_counts.get(field, 0),
                              "stored_days": stored_factor_days.get(field, 0)})]))
            continue
        vals = sorted(r[f"_{field}_num"] for r in have)
        cut = vals[len(vals) // 2]
        hi = [r for r in have if r[f"_{field}_num"] >= cut]
        lo = [r for r in have if r[f"_{field}_num"] < cut]
        # 權重調整要求每一組至少 10 筆，且最好分散在多個推薦日。
        if len(hi) < 10 or len(lo) < 10:
            groups.append((f"依{label}得分（滿分 {cap}）",
                           [(f"{label}：切組後樣本不足，暫不判斷",
                             {"n": len(have), "avg": None, "median": None,
                              "win": None, "insufficient": True,
                              "stored_n": stored_factor_counts.get(field, 0),
                              "stored_days": stored_factor_days.get(field, 0)})]))
            continue
        groups.append((f"依{label}得分（滿分 {cap}，以 {cut:g} 分為界）",
                       [(f"{label}高分 ≥{cut:g}", stat(hi)),
                        (f"{label}低分 <{cut:g}", stat(lo))]))

    # ── 依技術訊號 ──
    # 這是「加分之前」該先看的：有黃金交叉的推薦，後續報酬是不是真的比較好？
    # 沒有這組數字就調權重，等於憑「大家都說黃金交叉是好訊號」在改。
    # 雷達的分數已經證明過，聽起來合理的指標實際上可能是反向的。
    for field, label in (("ma_cross", "20/60 均線交叉"), ("macd_cross", "MACD 交叉")):
        buckets_of = {}
        for r in rows:
            tag = str(r.get(field) or "").strip() or "無訊號"
            buckets_of.setdefault(tag, []).append(r)
        items = [(tag, stat(v)) for tag, v in buckets_of.items() if len(v) >= 3]
        if len(items) >= 2:
            items.sort(key=lambda x: x[1]["avg"], reverse=True)
            groups.append((f"依{label}（樣本 ≥3）", items))

    # ── 依產業 ──（樣本 ≥3 才列，否則是雜訊）
    by_ind = {}
    ind_map = get_industry_map() or {}
    for r in rows:
        raw = r.get("industry") or ind_map.get(str(r["code"]).strip())
        if not raw:
            continue
        raw_s = str(raw).strip()
        nm = industry_name(raw_s) if raw_s.isdigit() else raw_s
        by_ind.setdefault(nm, []).append(r)
    ind_rows = [(nm, stat(v)) for nm, v in by_ind.items() if len(v) >= 3]
    ind_rows.sort(key=lambda x: x[1]["avg"], reverse=True)
    if ind_rows:
        groups.append(("依產業（樣本 ≥3）", ind_rows[:6]))

    # ── 產業 × 推薦日 ──
    # 「某產業勝率 7%」可能是規律，也可能只是那幾檔都在同一天被推薦、
    # 而那天正好整個族群回檔。同一天的標的會一起漲跌，
    # 分散在越多天仍然表現差，才比較像是規律而不是巧合。
    spread_rows = []
    for nm, items in by_ind.items():
        if len(items) < 3:
            continue
        days_of = {}
        for r in items:
            days_of.setdefault(r["date"], []).append(r["ret"])
        neg_days = 0
        for v in days_of.values():
            rv = _numeric_returns([{"ret": x} for x in v])
            if rv and sum(rv) / len(rv) < 0:
                neg_days += 1
        st = stat(items)
        spread_rows.append((
            f"{nm}（{len(days_of)} 天，其中 {neg_days} 天為負）",
            {**st, "days": len(days_of), "neg_days": neg_days}))
    # 按「分散在幾天」排序：天數多的結論比較可信，排前面方便判讀
    spread_rows.sort(key=lambda x: (-x[1]["days"], x[1]["avg"]))
    if spread_rows:
        groups.append(("產業 × 推薦日分散度", spread_rows[:6]))

    # ── 依推薦日 ──
    # 同一天的推薦會一起受當天盤勢影響。若報酬集中在少數幾天，
    # 那實際的獨立觀察數遠少於樣本數，統計可信度要打折。
    by_day = {}
    for r in rows:
        by_day.setdefault(r["date"], []).append(r)
    day_rows = [(d.strftime("%m/%d"), stat(v)) for d, v in sorted(by_day.items())]
    if len(day_rows) >= 2:
        groups.append((f"依推薦日（共 {len(day_rows)} 天）", day_rows[-8:]))

    # ── 整體穩定度／尾端分布 ──
    # 平均報酬可能被少數暴漲股拉高，所以另外看「推薦日勝率」與上下尾端。
    day_vals = []
    for v in by_day.values():
        rv = _numeric_returns(v)
        if rv:
            day_vals.append(sum(rv) / len(rv))
    overall = stat(rows)
    if day_vals:
        pos_days = sum(1 for v in day_vals if v > 0)
        overall["positive_days"] = pos_days
        overall["day_win"] = pos_days / len(day_vals) * 100
        overall["best_day"] = max(day_vals)
        overall["worst_day"] = min(day_vals)
    else:
        overall.update({"positive_days": 0, "day_win": None,
                        "best_day": None, "worst_day": None})

    vals = sorted(r["ret"] for r in rows if r.get("ret") is not None)
    if vals:
        k = max(1, int(len(vals) * 0.2))
        overall["top20_avg"] = sum(vals[-k:]) / k
        overall["bottom20_avg"] = sum(vals[:k]) / k
        overall["top20_n"] = k
    else:
        overall["top20_avg"] = overall["bottom20_avg"] = None
        overall["top20_n"] = 0

    return {"n": len(rows), "groups": groups, "days_spread": len(by_day),
            "overall": overall,
            "stored_n": len(picks),
            "stored_days": len(set(str(x.get("date"))[:10] for x in picks)),
            "stored_factor_counts": stored_factor_counts,
            "stored_factor_days": stored_factor_days}

# 產業近期表現的顯示門檻。樣本或天數太少時不顯示——
# 「某產業 1 筆勝率 0%」只是雜訊，標出來反而誤導。
INDUSTRY_PERF_MIN_PICKS = 5

INDUSTRY_PERF_MIN_DAYS = 3

INDUSTRY_PERF_KEY = "industry_recent_perf"


def compute_industry_recent_performance(days=90):
    """
    以既有推薦紀錄統計各產業近期表現，供清單上標示參考。

    合併黑馬與雷達的樣本——「這個產業近期怎麼樣」跟是哪個模式選出來的無關，
    合併後樣本較多，結論比較穩。

    只做分組統計，不改變任何評分或排序；純粹把已經發生的事實整理出來，
    讓看清單的人自己判斷。
    """
    all_rows, dates_seen = [], set()
    for mode in ("blackhorse", "radar"):
        picks = get_picks_since(mode, days)
        if not picks:
            continue
        span = "1y" if days > 120 else "6mo"
        # Reuse bounded history batches and refuse partial statistics on pressure.
        price_map = _review_price_map(list({p["code"] for p in picks}), span)
        today = taiwan_today()
        for p in picks:
            cur = price_map.get(p["code"])
            if not cur or not p.get("price"):
                continue
            if (today - p["date"]).days < 5:      # 未滿 5 日不納入，與成效頁一致
                continue
            d_list = cur.get("close_dates") or []
            adjs = cur.get("adj_closes") or []
            ret = None
            if d_list and adjs and len(d_list) == len(adjs):
                idx = next((i for i, d in enumerate(d_list) if d >= p["date"]), None)
                if idx is not None and adjs[idx] and adjs[-1]:
                    ret = (adjs[-1] - adjs[idx]) / adjs[idx] * 100
            if ret is None:
                ret = (cur["close"] - p["price"]) / p["price"] * 100
            all_rows.append({"industry": p.get("industry"), "date": p["date"],
                             "ret": ret})
            dates_seen.add(p["date"])

    if not all_rows:
        return None

    ind_map = get_industry_map() or {}
    by_ind = {}
    for r in all_rows:
        raw = r.get("industry")
        if not raw:
            continue
        raw_s = str(raw).strip()
        nm = industry_name(raw_s) if raw_s.isdigit() else raw_s
        by_ind.setdefault(nm, []).append(r)

    out = {}
    for nm, items in by_ind.items():
        day_map = {}
        for r in items:
            day_map.setdefault(r["date"], []).append(r["ret"])
        if (len(items) < INDUSTRY_PERF_MIN_PICKS
                or len(day_map) < INDUSTRY_PERF_MIN_DAYS):
            continue
        wins = len([r for r in items if r["ret"] > 0])
        neg_days = len([1 for v in day_map.values() if sum(v) / len(v) < 0])
        out[nm] = {
            "n": len(items),
            "days": len(day_map),
            "neg_days": neg_days,
            "avg": round(sum(r["ret"] for r in items) / len(items), 2),
            "win": round(wins / len(items) * 100),
        }
    if not out:
        return None

    span_dates = sorted(dates_seen)
    return {
        "industries": out,
        "start": span_dates[0].isoformat(),
        "end": span_dates[-1].isoformat(),
        "total_days": len(span_dates),
    }


def save_turning_picks(top_n=5):
    """
    把轉折的「已確認」標的存進 pick_history，之後才有成效可以回頭驗證。

    只存已確認：觀察中還沒達門檻、已失效是條件已被破壞，
    兩者都不是轉折在主張的結論，混進去會讓成效數字失去意義。

    沿用既有的 pick_history 欄位（score 存轉折分數、industry 存產業），
    不新增資料表，也不改變轉折本身的判斷與排序。
    """
    try:
        # _get_turning_web_snapshot() 回傳 (payload, is_fresh, source_note)
        result, is_fresh, _source = _get_turning_web_snapshot()
        if not result:
            return 0
        # 過舊的快照不存：那會把前幾天的判斷記成今天的推薦，
        # 之後算成效時起算日就是錯的。
        if not is_fresh:
            print("⚠️ 轉折快照非近期資料，本次不納入成效追蹤")
            return 0
        items = result.get("items") or []
    except Exception as exc:
        print(f"⚠️ 讀取轉折快照失敗（成效追蹤）: {exc}")
        return 0

    confirmed = [x for x in items if x.get("state") == "confirmed"]
    if not confirmed:
        return 0

    rows = []
    for item in confirmed[:top_n]:
        close = item.get("close")
        if close is None:
            continue
        rows.append({
            "code": str(item.get("code") or "").strip(),
            "name": item.get("name"),
            "industry": item.get("industry"),
            "score": item.get("score"),
            "close": close,
        })
    if not rows:
        return 0
    return save_picks("turning", rows, top_n=top_n)


def save_industry_recent_performance(days=90):
    """每日快照時算一次並保存，讓選股台只讀不算。"""
    try:
        data = compute_industry_recent_performance(days)
        if not data:
            return 0
        _save_shared_data_snapshot(INDUSTRY_PERF_KEY, data,
                                   data_date=taiwan_today())
        return len(data.get("industries") or {})
    except Exception as exc:
        print(f"❌ 產業近期表現快照失敗: {exc}")
        return 0


def get_industry_recent_performance():
    """
    讀取已保存的產業近期表現。讀不到就回 None，呼叫端不顯示標示——
    寧可不標，也不要在清單上放一個現算的、會拖慢頁面的數字。
    """
    try:
        snap = _load_shared_data_snapshot(INDUSTRY_PERF_KEY)
        if not snap:
            return None
        payload = snap.get("payload") if isinstance(snap, dict) else None
        return payload or (snap if isinstance(snap, dict)
                           and snap.get("industries") else None)
    except Exception as exc:
        print(f"⚠️ 讀取產業近期表現失敗: {exc}")
        return None


def industry_perf_note(industry_label, perf=None):
    """
    產出一行產業近期表現的說明文字，例如：
      建材營造　08/17–08/25 推薦 14 筆・勝率 7%・7 天中 7 天為負

    刻意把區間日期寫出來：這只是這段期間的表現，不是長期規律，
    沒有日期的話看的人容易當成「這個產業本來就不行」。
    """
    if not industry_label:
        return None
    perf = perf if perf is not None else get_industry_recent_performance()
    if not perf:
        return None
    st = (perf.get("industries") or {}).get(str(industry_label))
    if not st:
        return None
    start = str(perf.get("start", ""))[5:].replace("-", "/")
    end = str(perf.get("end", ""))[5:].replace("-", "/")
    return (f"{start}–{end} 推薦 {st['n']} 筆・勝率 {st['win']}%・"
            f"{st['days']} 天中 {st['neg_days']} 天為負")

# 全市場輕量初篩後，恢復最多 240 檔深度候選；每批只載入四檔歷史資料。
# 批次大小和總候選數分開控制，不能為省記憶體把排行縮成四檔抽樣。
RADAR_SCHEDULED_DEEP_SCAN_LIMIT = 240

RADAR_SCAN_POLICY_VERSION = 3


def _ranked_picks(rows):
    """跟選股頁預設一樣：分數由高到低，同分看量能。"""
    def number(row, key):
        try:
            return float(row.get(key))
        except (TypeError, ValueError):
            return -1.0
    return sorted((r for r in rows or [] if isinstance(r, dict)),
                  key=lambda r: (number(r, "score"), number(r, "vol_ratio")), reverse=True)


def _has_picks(mode, day):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM pick_history WHERE mode = %s AND pick_date = %s LIMIT 1", (mode, day))
        found = cur.fetchone() is not None
        conn.rollback()
        cur.close()
        return found
    finally:
        release_db_connection(conn)


def _record_closing_picks(mode):
    """把收盤後算好的選股快照前五名記進成效；那天記過就不動。回傳那天是否已有紀錄。

    只讀已保存的快照，不重掃市場，所以記憶體緊的時候也能記。
    快照必須是當天收盤後算的，日期用資料日，不用今天的日期（週末打開也不會記成週六）。
    """
    snap = _load_persisted_screener_snapshot(mode)
    day, computed = (snap or {}).get("source_date"), as_taiwan_datetime((snap or {}).get("computed_at"))
    if isinstance(day, datetime):
        day = day.date()
    if (not isinstance(day, date) or not computed or computed.date() < day
            or (computed.date() == day and (computed.hour, computed.minute) < (13, 45))):
        return False
    if _has_picks(mode, day):
        return True
    if computed.date() > day and is_twse_trading_day(computed.date()) and computed.hour >= 9:
        return False  # 隔天盤中重算的，價格已經不是那天的收盤
    ranked = _radar_rule_picks(snap["rows"]) if mode == "radar" else _ranked_picks(snap["rows"])
    if not ranked:
        return True  # 今天沒有符合條件的股票，不用再試
    return bool(save_picks(mode, ranked, pick_date=day))

_TODAY_PICKS = {"at": 0.0, "done": {}}


def _queue_today_picks(now):
    """收盤資料到齊後，每 15 分鐘看今天的選股紀錄存了沒；都存好就停。"""
    day, job = now.date(), _TODAY_PICKS
    if (not (16, 45) <= (now.hour, now.minute) <= (23, 50) or time.time() - job["at"] < 900
            or not is_twse_trading_day(day)):
        return
    done = job["done"].setdefault(day, set())
    if len(done) == 3:
        return
    job["at"] = time.time()
    for mode in ("blackhorse", "radar", "turning"):
        if mode in done:
            continue
        try:
            if mode == "turning":
                saved = _has_picks(mode, day) or save_turning_picks()
            else:
                saved = _record_closing_picks(mode)
        except Exception as exc:
            print("⚠️ 選股紀錄補存失敗 %s：%s" % (mode, type(exc).__name__), flush=True)
            continue
        if saved:
            done.add(mode)

_DEFERRED_SNAPSHOT = {"at": 0.0}


def _fold_closed_day_picks(picks):
    """舊紀錄有幾筆記在週末（其實是前一個交易日的名單）：改回交易日，那天已有紀錄就不重複算。"""
    days = {p["date"] for p in picks}
    target = {}
    for day in days:
        real = day
        for _ in range(15):
            if is_twse_trading_day(real):
                break
            real -= timedelta(days=1)
        target[day] = real
    kept = [dict(p, date=target[p["date"]]) for p in picks
            if target[p["date"]] == p["date"] or target[p["date"]] not in days]
    return sorted(kept, key=lambda p: (-p["date"].toordinal(), p["rank"] or 999))


def save_picks(mode, rows, top_n=5, pick_date=None):
    """
    存下今天這個模式選出的前 N 名。同一天重複跑會覆蓋，cron 跑兩次不會重複。
    存「當下價格」是關鍵——之後要算報酬得知道推薦當天是多少錢，
    事後再回頭抓歷史價會對不上（推薦時是盤中價，收盤價又是另一個數字）。
    """
    if not rows:
        return 0
    # 一併存下各評分成分。
    #
    # 先前只存總分，成效分析就只能得出「總分沒有預測力」這種結論，
    # 卻看不出是哪一項沒用——五個成分混在一起，
    # 可能其中兩項有效、被另外三項的雜訊蓋掉。
    # 要據以調整權重，就得逐項對照後續報酬。
    def _pick_num(r, *keys):
        # 相容不同版本的欄位名稱；非數字維持 NULL，不猜值。
        for key in keys:
            v = r.get(key) if isinstance(r, dict) else None
            if v is None or v == "" or isinstance(v, bool):
                continue
            try:
                v = float(v)
                if math.isfinite(v):
                    return v
            except (TypeError, ValueError, OverflowError):
                continue
        return None

    picks = []
    for i, r in enumerate(rows[:top_n], start=1):
        picks.append((
            mode, r["code"], i, r.get("score"), r.get("name"),
            r.get("industry"), r.get("close"),
            r.get("ma_cross"), r.get("macd_cross"),
            _pick_num(r, "score_rev", "rev", "revenue_score", "revenue"),
            _pick_num(r, "score_val", "val", "valuation_score", "valuation"),
            _pick_num(r, "score_mom", "mom", "industry_score", "momentum_score"),
            _pick_num(r, "score_streak", "streak_score", "continuity_score", "streak"),
            _pick_num(r, "score_chip", "chip", "chip_score", "technical_score"),
        ))
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        execute_values(
            cursor,
            """
            INSERT INTO pick_history
                (mode, code, pick_date, rank, score, name, industry, price,
                 ma_cross, macd_cross,
                 score_rev, score_val, score_mom, score_streak, score_chip)
            VALUES %s
            ON CONFLICT (mode, code, pick_date) DO UPDATE SET
                rank = EXCLUDED.rank, score = EXCLUDED.score,
                name = EXCLUDED.name, industry = EXCLUDED.industry,
                price = EXCLUDED.price,
                ma_cross = EXCLUDED.ma_cross, macd_cross = EXCLUDED.macd_cross,
                score_rev = COALESCE(EXCLUDED.score_rev, pick_history.score_rev),
                score_val = COALESCE(EXCLUDED.score_val, pick_history.score_val),
                score_mom = COALESCE(EXCLUDED.score_mom, pick_history.score_mom),
                score_streak = COALESCE(EXCLUDED.score_streak, pick_history.score_streak),
                score_chip = COALESCE(EXCLUDED.score_chip, pick_history.score_chip)
            """,
            [(*pick[:2], pick_date or taiwan_today(), *pick[2:]) for pick in picks],
            template="(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            page_size=100,
        )
        conn.commit()
        cursor.close()
        print(f"💾 已存入 {mode} 選股名單，共 {len(picks)} 檔")
        return len(picks)
    except Exception as e:
        conn.rollback()
        print(f"❌ 寫入選股名單失敗: {e}")
        return 0
    finally:
        release_db_connection(conn)


def get_picks_since(mode, days=90):
    """取近 N 天的選股名單，供成效計算。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT code, pick_date, rank, score, name, industry, price,
                   ma_cross, macd_cross,
                   score_rev, score_val, score_mom, score_streak, score_chip
            FROM pick_history
            WHERE mode = %s AND pick_date >= CURRENT_DATE - %s
              AND price IS NOT NULL AND price > 0
            ORDER BY pick_date DESC, rank
            """,
            (mode, days),
        )
        rows = cursor.fetchall()
        cursor.close()
        return _fold_closed_day_picks([{"code": r[0], "date": r[1], "rank": r[2], "score": r[3],
                 "name": r[4], "industry": r[5], "price": r[6],
                 "ma_cross": r[7], "macd_cross": r[8],
                 "score_rev": r[9], "score_val": r[10], "score_mom": r[11],
                 "score_streak": r[12], "score_chip": r[13]} for r in rows])
    except Exception as e:
        print(f"❌ 讀取選股名單失敗: {e}")
        return []
    finally:
        release_db_connection(conn)


def _pick_return_split_safe(cur, pick_date, raw_price):
    """
    計算推薦至今報酬，額外處理股票面額變更／換股造成的機械性價格縮放。

    Yahoo adjclose 主要處理除權息，但不一定會把台股面額變更
    （例如 10 元面額改 0.5 元、1 股換 20 股）當成 split 修正。
    這類事件會讓價格看起來瞬間變成 1/20，但投資人的經濟價值沒有
    瞬間剩 1/20，因此不能把它當成 -95%/-96% 的選股虧損。

    只在價格跳變接近常見整數倍／分割倍數，而且 Yahoo adjclose
    也同步跳變時視為結構性縮放；一般大跌不會因為只是跌很多就自動修正。
    """
    if not cur or not raw_price:
        return None, False, False
    if isinstance(pick_date, datetime):
        pick_date = pick_date.date()
    elif isinstance(pick_date, str):
        try:
            pick_date = datetime.fromisoformat(pick_date[:10]).date()
        except (TypeError, ValueError):
            try:
                pick_date = datetime.strptime(pick_date[:10], "%Y-%m-%d").date()
            except (TypeError, ValueError):
                return None, False, False
    if not isinstance(pick_date, date):
        return None, False, False
    dates = cur.get("close_dates") or []
    closes = cur.get("closes") or []
    adjs = cur.get("adj_closes") or []
    if not (dates and closes and len(dates) == len(closes)):
        return None, False, False
    idx = next((i for i, d in enumerate(dates) if d >= pick_date), None)
    if idx is None or idx >= len(closes) or not closes[idx] or not closes[-1]:
        return None, False, False

    start_adj = (adjs[idx] if len(adjs) == len(dates) and adjs[idx]
                 else closes[idx])
    end_adj = (adjs[-1] if len(adjs) == len(dates) and adjs[-1]
               else closes[-1])
    use_yahoo_adj = len(adjs) == len(dates) and bool(adjs[idx]) and bool(adjs[-1])

    scale = 1.0
    common_ratios = (0.05, 0.1, 0.2, 0.25, 1/3, 0.5, 2.0, 3.0, 4.0, 5.0, 10.0, 20.0)
    split_detected = False
    for j in range(max(idx + 1, 1), len(closes)):
        prev = closes[j - 1]
        cur_close = closes[j]
        if not prev or not cur_close:
            continue
        rr = cur_close / prev
        if rr <= 0.25 or rr >= 4.0:
            nearest = min(common_ratios, key=lambda x: abs(x - rr))
            if abs(rr / nearest - 1.0) <= 0.03:
                adj_ok = True
                if len(adjs) == len(dates) and j > 0 and adjs[j] and adjs[j - 1]:
                    ar = adjs[j] / adjs[j - 1]
                    adj_ok = abs(ar / rr - 1.0) <= 0.03
                if adj_ok:
                    split_detected = True
                    if rr < 1:
                        scale /= rr
                    else:
                        scale *= rr

    if split_detected:
        end_adj *= scale
        return (end_adj - start_adj) / start_adj * 100, True, True
    if use_yahoo_adj:
        return (end_adj - start_adj) / start_adj * 100, True, False
    return (closes[-1] - raw_price) / raw_price * 100, False, False


def _score_validation_horizon_return(cur, pick_date, raw_price, horizon):
    """以推薦日後第 N 個交易日收盤計算價格報酬；只使用推薦當下已知的 score。"""
    if not cur or not raw_price:
        return None
    dates=cur.get("close_dates") or []
    closes=cur.get("closes") or []
    if not dates or not closes or len(dates)!=len(closes):
        return None
    if isinstance(pick_date, datetime):
        pick_date=pick_date.date()
    elif isinstance(pick_date,str):
        try: pick_date=datetime.fromisoformat(pick_date[:10]).date()
        except Exception: return None
    if not isinstance(pick_date,date):
        return None
    idx=None
    for i,d in enumerate(dates):
        try:
            dd=d.date() if isinstance(d,datetime) else (datetime.fromisoformat(str(d)[:10]).date() if isinstance(d,str) else d)
            if dd>=pick_date:
                idx=i; break
        except Exception:
            continue
    if idx is None or idx+horizon>=len(closes):
        return None
    try:
        start=float(raw_price); end=float(closes[idx+horizon])
    except (TypeError,ValueError):
        return None
    if start<=0 or end<=0:
        return None
    # 還原面額變更／split，避免把機械性 1/20 變價當成真實虧損。
    scale=1.0; split=False
    ratios=(0.05,0.1,0.2,0.25,1/3,0.5,2.0,3.0,4.0,5.0,10.0,20.0)
    for j in range(idx+1,idx+horizon+1):
        try: prev=float(closes[j-1]); now=float(closes[j])
        except (TypeError,ValueError): continue
        if prev<=0 or now<=0: continue
        rr=now/prev
        if rr<=0.25 or rr>=4.0:
            nearest=min(ratios,key=lambda x:abs(x-rr))
            if abs(rr/nearest-1.0)<=0.03:
                split=True
                scale *= (1.0/rr if rr<1 else rr)
    if split:
        end*=scale
    ret=(end-start)/start*100.0
    return ret if math.isfinite(ret) else None


def _score_validation(mode, days=180, code=None):
    """驗證「推薦當下分數」與後續 5/10/20 個交易日價格報酬的關聯。
    不改任何選股規則；只做 out-of-sample 回看，並明確排除尚未成熟樣本。
    """
    picks=get_picks_since(mode,days)
    if code:
        code=normalize_code(code)
        picks=[p for p in picks if normalize_code(p.get('code',''))==code]
    if not picks:
        return {"mode":mode,"n_total":0,"mature":{},"history":[]}
    # 個股展開時只抓這一檔，不能把 180 天全部推薦股票一起抓；否則一個詳情抽屜就可能觸發數十／上百檔 Yahoo 請求，容易造成 HTTP 500 或逾時。
    pick_codes={normalize_code(p.get('code')) for p in picks if p.get('code')}
    if code:
        pick_codes={code}
    try:
        price_map=get_realtime_stocks_bulk(sorted(pick_codes),workers=8,rng='1y') if pick_codes else {}
    except Exception as e:
        print(f'⚠️ 分數驗證行情抓取失敗 {mode} {code}: {type(e).__name__}: {e}')
        price_map={}
    today=taiwan_today()
    horizons=(5,10,20)
    all_rows=[]
    for p in picks:
        pd=p.get('date')
        if isinstance(pd,datetime): pd=pd.date()
        if isinstance(pd,str):
            try: pd=datetime.fromisoformat(pd[:10]).date()
            except Exception: continue
        if not isinstance(pd,date): continue
        score=None
        try:
            if p.get('score') is not None and str(p.get('score')).strip()!='': score=float(p['score'])
        except Exception: score=None
        raw_code=p.get("code")
        raw_rank=p.get("rank")
        raw_price=p.get("price")
        try:
            safe_rank=int(raw_rank) if raw_rank is not None else None
        except Exception:
            safe_rank=None
        try:
            safe_price=float(raw_price) if raw_price is not None else None
        except Exception:
            safe_price=None
        row={"code":normalize_code(raw_code) if raw_code else "","name":str(p.get("name") or ""),"date":pd.isoformat(),"rank":safe_rank,"score":score,"price":safe_price}
        cur=price_map.get(normalize_code(p.get("code")))
        for h in horizons:
            row[f'r{h}']=_score_validation_horizon_return(cur,pd,p.get('price'),h)
        all_rows.append(row)
    def nums(key, rows):
        return [r[key] for r in rows if isinstance(r.get(key),(int,float)) and not isinstance(r.get(key),bool) and math.isfinite(float(r[key]))]
    def med(vals):
        if not vals:return None
        a=sorted(float(x) for x in vals); n=len(a)
        return a[n//2] if n%2 else (a[n//2-1]+a[n//2])/2
    def pearson(rows,key):
        pairs=[]
        for r in rows:
            if r.get('score') is None or r.get(key) is None: continue
            pairs.append((float(r['score']),float(r[key])))
        n=len(pairs)
        if n<5:return None
        mx=sum(x for x,y in pairs)/n; my=sum(y for x,y in pairs)/n
        denx=sum((x-mx)**2 for x,y in pairs); deny=sum((y-my)**2 for x,y in pairs)
        if denx<=0 or deny<=0:return None
        return sum((x-mx)*(y-my) for x,y in pairs)/(denx*deny)**0.5
    result={"mode":mode,"n_total":len(all_rows),"history":all_rows if code else [],"mature":{}}
    for h in horizons:
        key=f'r{h}'; mature=[r for r in all_rows if r.get(key) is not None]
        scored=[r for r in mature if r.get('score') is not None]
        if scored:
            cut=sorted(r['score'] for r in scored)[len(scored)//2]
            hi=[r for r in scored if r['score']>=cut]; lo=[r for r in scored if r['score']<cut]
            hiavg=sum(r[key] for r in hi)/len(hi) if hi else None
            loavg=sum(r[key] for r in lo)/len(lo) if lo else None
            gap=hiavg-loavg if hiavg is not None and loavg is not None else None
            avg=sum(r[key] for r in mature)/len(mature)
            # 圖表資料：每一筆成熟推薦保留「當下分數 × 後續報酬」，前端直接畫散點，不重新計分。
            points=[{"score":float(r['score']),"return":float(r[key]),"date":r.get('date'),"code":r.get('code'),"name":r.get('name')} for r in scored if r.get(key) is not None and math.isfinite(float(r['score'])) and math.isfinite(float(r[key]))]
            result['mature'][str(h)]={"n":len(mature),"score_n":len(scored),"days":len(set(r['date'] for r in mature)),"avg":avg,"median":med(nums(key,mature)),"win":sum(1 for r in mature if r[key]>0)/len(mature)*100,"corr":pearson(scored,key),"cut":cut,"high_avg":hiavg,"low_avg":loavg,"gap":gap,"high_n":len(hi),"low_n":len(lo),"points":points}
        else:
            result['mature'][str(h)]={"n":len(mature),"score_n":0,"days":len(set(r['date'] for r in mature)),"avg":None,"median":med(nums(key,mature)),"win":sum(1 for r in mature if r[key]>0)/len(mature)*100 if mature else None,"corr":None}
    if code:
        result['verdict']='個股歷史樣本僅供觀察；樣本少於10筆不做準確度結論。'
    else:
        result['verdict']='只有在成熟樣本、推薦日分散且高低分組各至少10筆時，才把分數差異當成調權重依據。'
    return result


def _review_price_map(codes, span):
    """Abort optional research between bounded batches; never publish partial statistics."""
    price_map = {}
    codes = list(dict.fromkeys(codes))
    for offset in range(0, len(codes), 4):
        if not _background_work_memory_safe(reserve_mb=LIGHT_STAGE_RESERVE_MB, label="成效統計"):
            raise RuntimeError("成效統計暫緩：保留網頁服務記憶體，未發布部分統計")
        price_map.update(get_realtime_stocks_bulk(
            codes[offset:offset + 4], workers=1, rng=span, skip_mis=True, request_timeout=5) or {})
    if not _background_work_memory_safe(reserve_mb=LIGHT_STAGE_RESERVE_MB, label="成效統計"):
        raise RuntimeError("成效統計暫緩：保留網頁服務記憶體，未發布部分統計")
    return price_map


def evaluate_picks(mode, days=90, price_map=None):
    """
    計算選股成效：把每一筆推薦的當時價格跟現價比，並依「推薦後經過幾天」分組。

    誠實度的幾個要求：
    ・用現價算報酬，所以一筆推薦只能歸入一個天期——70 天前的推薦拿現價算，
      得到的是 70 天的報酬不是 5 天的。因此由長到短判斷，取它已經走過的
      最長區間，標籤也照實寫成區間而非定點。
    ・同時算大盤同期報酬做對照。多頭時什麼都在漲，沒有對照組的話
      「平均 +5%」看不出是選股有效還是單純市場好。
    ・樣本數一併呈現，讓人自己判斷這個數字可不可信。
    """
    picks = get_picks_since(mode, days)
    if not picks:
        return None

    # 抓長一點的區間：要能涵蓋最舊一筆推薦的日期，才找得到那天的還原價。
    # 除權息當天股價機械性下跌，用未還原價比較會把配息記成虧損，
    # 而 8～9 月正是台股除權息旺季，不修正會系統性低估成效。
    span = "1y" if days > 120 else "6mo"
    if price_map is None:
        price_map = _review_price_map(list({p["code"] for p in picks}), span)
    today = taiwan_today()

    def pick_return(code, pick_date, raw_price):
        ret, adjusted, _split_detected = _pick_return_split_safe(
            price_map.get(code), pick_date, raw_price)
        return ret, adjusted

    # 大盤對照：用快照裡存的加權指數，沒有就退回不比較
    taiex_by_date = {}
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT snapshot_date, taiex_close FROM portfolio_snapshots
            WHERE taiex_close IS NOT NULL AND snapshot_date >= CURRENT_DATE - %s
            """,
            (days,))
        taiex_by_date = {r[0]: r[1] for r in cursor.fetchall()}
        cursor.close()
    except Exception as e:
        print(f"⚠️ 讀取大盤對照失敗: {e}")
    finally:
        release_db_connection(conn)

    taiex_now = None
    t = fetch_taiex_summary()
    if t and t.get("close"):
        try:
            taiex_now = float(str(t["close"]).replace(",", ""))
        except (TypeError, ValueError):
            taiex_now = None

    horizons = [(60, "60 日以上"), (20, "20–59 日"), (5, "5–19 日")]
    buckets = {label: [] for _d, label in horizons}
    market = {label: [] for _d, label in horizons}

    for p in picks:
        cur = price_map.get(p["code"])
        if not cur:
            continue
        elapsed = trading_days_since(p["date"], today)
        ret, adjusted = pick_return(p["code"], p["date"], p["price"])
        if ret is None:
            continue
        p = {**p, "adjusted": adjusted}
        for d, label in horizons:       # 由長到短，落在第一個符合的區間
            if elapsed >= d:
                buckets[label].append((ret, p))
                base = taiex_by_date.get(p["date"])
                if base and taiex_now:
                    market[label].append((taiex_now - base) / base * 100)
                break

    result = {}
    for _d, label in reversed(horizons):   # 顯示時由短到長
        vals = [r for r, _p in buckets[label]]
        if not vals:
            continue
        vals_sorted = sorted(vals)
        n = len(vals_sorted)
        median = (vals_sorted[n // 2] if n % 2
                  else (vals_sorted[n // 2 - 1] + vals_sorted[n // 2]) / 2)
        mk = market[label]
        samples = []
        for sample_ret, sample_pick in buckets[label]:
            sample_base = taiex_by_date.get(sample_pick["date"])
            sample_market = None
            if sample_base and taiex_now:
                sample_market = (taiex_now - sample_base) / sample_base * 100
            samples.append({
                "date": sample_pick["date"],
                "code": sample_pick["code"],
                "name": sample_pick.get("name") or sample_pick["code"],
                "rank": sample_pick.get("rank"),
                "score": sample_pick.get("score"),
                "ret": sample_ret,
                "adjusted": bool(sample_pick.get("adjusted")),
                "market": sample_market,
                "excess": (sample_ret - sample_market)
                          if sample_market is not None else None,
            })
        result[label] = {
            "n": n,
            "avg": sum(vals) / n,
            "median": median,
            "win_rate": len([v for v in vals if v > 0]) / n * 100,
            "best": max(buckets[label], key=lambda x: x[0]),
            "worst": min(buckets[label], key=lambda x: x[0]),
            "market": (sum(mk) / len(mk)) if mk else None,
            "samples": samples,
        }

    pending = len([p for p in picks if trading_days_since(p["date"], today) < 5])
    # 有多少筆真的用了還原價。若這個數字是 0，代表 Yahoo 沒回傳 adjclose，
    # 那結果就跟修正前一樣，不該以為除權息已經處理好了。
    counted = [pk for _lbl, rows in buckets.items() for _r, pk in rows]
    adjusted_n = len([pk for pk in counted if pk.get("adjusted")])
    return {"horizons": result, "total_picks": len(picks), "pending": pending,
            "adjusted_n": adjusted_n, "counted_n": len(counted)}

# 實測（正式站日誌）這些階段只多用 0～30 MiB；門檻訂 200 時，主機平常就用到 350 以上，
# 等於每天都被略過。留 100 MiB 仍夠網頁使用。
LIGHT_STAGE_RESERVE_MB = 100

# ============================================================
# 選股台：黑馬／雷達的完整版
# LINE 受限於訊息長度只能給 5 檔；網頁可以給 20 檔並支援排序篩選。
# ============================================================
def _screener_empty_result_has_scan_evidence(mode, snapshot):
    """只有雷達留有完整掃描診斷時，才把空清單視為「有效的零結果」。"""
    if str(mode or "").strip() not in ("radar", "radar_live") or not isinstance(snapshot, dict):
        return False
    meta = snapshot.get("source_meta") if isinstance(snapshot.get("source_meta"), dict) else {}
    diag = snapshot.get("radar_diagnostics")
    if not isinstance(diag, dict):
        diag = meta.get("radar_diagnostics") if isinstance(meta.get("radar_diagnostics"), dict) else {}
    def _count(key, default=0):
        try:
            return max(0, int(float(diag.get(key, default) or 0)))
        except (TypeError, ValueError):
            return default
    universe = _count("universe_count")
    quote_missing = _count("quote_missing_count")
    pct_missing = _count("spark_pct_missing_count")
    deep = _count("deep_candidate_count")
    final_count = _count("final_count", len(snapshot.get("rows") or []))
    finished = (snapshot.get("scan_finished_at") or meta.get("scan_finished_at")
                or snapshot.get("computed_at"))
    # 沒掃到候選、行情大量缺漏、或缺少完成時間，都不是可信的「零檔」。
    return bool(finished and universe > 0 and deep > 0
                and quote_missing + pct_missing < universe
                and final_count == 0)


def _load_persisted_screener_snapshot(mode):
    """讀取專用選股完整快照；過期、格式不符或資料庫錯誤就回傳 None。"""
    mode = str(mode).strip()
    if mode not in ("blackhorse", "radar", "radar_live"):
        return None
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT snapshot_date, computed_at, rows_json, skipped_liquidity,
                   momentum_json, source_meta
            FROM screener_result_snapshots
            WHERE mode = %s
            LIMIT 1
            """,
            (mode,),
        )
        row = cur.fetchone()
        cur.close()
    except Exception as exc:
        print(f"⚠️ 讀取選股持久化快照失敗 {mode}: {exc}")
        row = None
    finally:
        release_db_connection(conn)
    if not row:
        return None

    snapshot_date, computed_at, rows, skipped, momentum, source_meta = row
    try:
        if isinstance(source_meta, str):
            try:
                source_meta = json.loads(source_meta)
            except Exception:
                source_meta = {}
        source_meta = source_meta if isinstance(source_meta, dict) else {}
        # 新版快照把資料來源日與「保存所需的索引日期」分開。
        # 來源日未確認時，snapshot_date 只作為 DB 索引，不能冒充行情日期。
        if source_meta.get("source_date_confirmed") is False:
            actual_source_date = None
        else:
            actual_source_date = source_meta.get("source_data_date") or snapshot_date
        if isinstance(actual_source_date, str):
            try:
                actual_source_date = date.fromisoformat(actual_source_date[:10])
            except ValueError:
                actual_source_date = None
        if computed_at:
            computed_at = (computed_at if computed_at.tzinfo
                           else computed_at.replace(tzinfo=timezone.utc))
            age = (datetime.now(timezone.utc) - computed_at).total_seconds()
            max_age = _SHARED_SNAPSHOT_MAX_AGE.get("screener_" + mode, 3 * 86400)
            # 週末、國定假日或補假可能讓最近交易日快照超過 72 小時；
            # 非盤中時段允許讀取最多 7 日快照，但稍後仍須由
            # _screener_snapshot_valid_for_today 確認 source_date 是最新可確認交易日。
            # 盤中不放寬，避免舊快照冒充今日資料。
            if not _is_taiwan_intraday_window():
                max_age = max(max_age, 7 * 86400)
            if age < 0 or age > max_age:
                return None
        if not isinstance(rows, list):
            return None

        payload = {
            "rows": rows,
            "skipped": int(skipped or 0),
            "momentum": momentum if isinstance(momentum, dict) else {},
            "source_date": actual_source_date,
            "computed_at": computed_at,
            "source_meta": source_meta,
        }
        if mode in ("radar", "radar_live") and not _radar_snapshot_matches_policy(payload):
            return None
        if not rows and not _screener_empty_result_has_scan_evidence(mode, payload):
            print(f"⚠️ 選股快照 {mode} 是空清單且沒有足夠掃描證據，視為不可用並觸發重建")
            return None
        return payload
    except Exception as exc:
        print(f"⚠️ 解析選股持久化快照失敗 {mode}: {exc}")
        return None


def _radar_snapshot_matches_policy(snapshot):
    if not isinstance(snapshot, dict):
        return False
    diag = (snapshot.get("radar_diagnostics") or
            (snapshot.get("source_meta") or {}).get("radar_diagnostics") or {})
    return bool(diag.get("scan_policy_version") == RADAR_SCAN_POLICY_VERSION
                and diag.get("deep_candidate_limit") == RADAR_SCHEDULED_DEEP_SCAN_LIMIT
                and not any(is_etf(str(row.get("code") or ""))
                            for row in snapshot.get("rows", []) if isinstance(row, dict)))


def _radar_rule_picks(rows):
    """雷達挑法 (2026-12 回測後)：收盤創 20／60 日新高、當天漲但不到 3%、量不到均量 1.5 倍，
    成交金額大的排前面。分數、爆量、大漲在回測裡都是反指標，所以不再拿來挑。"""
    def number(value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return None
        return value if math.isfinite(value) else None

    picked = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("breakout") not in ("季線新高", "破月高"):
            continue
        pct, ratio = number(row.get("pct")), number(row.get("vol_ratio"))
        if pct is None or ratio is None or not (0 < pct < 3 and 0 <= ratio < 1.5):
            continue
        picked.append(row)
    return sorted(picked, key=lambda r: number(r.get("turnover")) or 0.0, reverse=True)
