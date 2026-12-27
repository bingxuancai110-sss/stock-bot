"""補回缺漏的累計營收年增率。"""
from db_core import get_db_connection, release_db_connection
from monthly_revenue import (
    _fetch_mops_revenue_fallback, _normalize_revenue_period, _revenue_cache, save_revenue_history,
)
from stock_quotes import get_market_map
from tw_calendar import taiwan_today



def _repair_missing_cumulative_revenue(codes, revenue_data, trace=None,
                                      allow_network_fallback=True):
    """補修缺失的「累計營收年增率」。

    月營收快照可能有「當月 YoY」但 cum_yoy_pct 為 NULL；這不能直接把單月 YoY
    當成累計 YoY。這裡優先使用 DB 已保存的每月營收，必要時才向 MOPS 官方歷史頁
    補月份，最後用「今年 1 月至最新月」對「去年同期」的營收總額計算累計 YoY。
    只修使用者目前要求評分的股票，避免全市場一次打數百／數千次外部請求。
    """
    def _trace(stage, **data):
        if isinstance(trace, list):
            row = {"stage": stage}
            row.update(data)
            trace.append(row)

    if not isinstance(revenue_data, dict):
        _trace("invalid_revenue_data", type=type(revenue_data).__name__)
        return revenue_data or {}

    targets = []
    for code in codes or []:
        code = str(code).strip()
        info = revenue_data.get(code) or {}
        if info.get("cum_yoy_pct") is None:
            targets.append(code)
    if not targets:
        _trace("nothing_to_repair", codes=[str(c).strip() for c in (codes or [])])
        return revenue_data

    _trace("targets", targets=list(targets))

    # 最新完整月：先以目前月營收快照的 period 為準，沒有才退回今天的上個月。
    latest_key = _normalize_revenue_period(_revenue_cache.get("period"))
    if not latest_key:
        today = taiwan_today()
        y, m = today.year, today.month - 1
        if m == 0:
            y, m = y - 1, 12
        latest_key = y * 100 + m

    _trace("latest_period", latest_key=latest_key, cache_period=_revenue_cache.get("period"))

    def prev_month(key):
        y, m = divmod(int(key), 100)
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        return y * 100 + m

    def months_through(key):
        y, m = divmod(int(key), 100)
        return [y * 100 + mm for mm in range(1, m + 1)]

    def code_matches(a, b):
        aa = str(a).strip().upper().rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        bb = str(b).strip().upper().rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        return aa == bb

    # 一次讀出目標股票的既有歷史；通常這裡就能直接修好，不必打網路。
    db_rows = {c: {} for c in targets}
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT code, period, month_revenue, cum_yoy_pct
            FROM revenue_history
            WHERE code = ANY(%s)
            ORDER BY code, period
        """, (targets,))
        for code, period, month_revenue, cum_yoy in cur.fetchall():
            c = next((x for x in targets if code_matches(x, code)), str(code))
            db_rows.setdefault(c, {})[int(_normalize_revenue_period(period) or 0)] = {
                "month_revenue": month_revenue,
                "cum_yoy_pct": cum_yoy,
            }
        cur.close()
        release_db_connection(conn)
    except Exception as exc:
        print(f"⚠️ 累計營收修補讀 DB 失敗：{type(exc).__name__}: {exc}")
        _trace("db_error", error=f"{type(exc).__name__}: {exc}")
        try:
            release_db_connection(conn)
        except Exception:
            pass

    _trace("db_loaded", rows={c: len(v) for c, v in db_rows.items()}, latest={c: db_rows.get(c, {}).get(latest_key) for c in targets})

    def try_calculate(code):
        rows = db_rows.get(code, {})
        # 若最新期本身已有官方累計 YoY，直接採用，不必重新計算。
        latest_item = rows.get(latest_key)
        if latest_item and latest_item.get("cum_yoy_pct") is not None:
            return float(latest_item["cum_yoy_pct"])

        current_months = months_through(latest_key)
        prior_year_key = latest_key - 100
        prior_months = [k - 100 for k in current_months]
        cur_vals = []
        prev_vals = []
        for ck, pk in zip(current_months, prior_months):
            cv = rows.get(ck, {}).get("month_revenue")
            pv = rows.get(pk, {}).get("month_revenue")
            try:
                cv = float(cv) if cv is not None else None
                pv = float(pv) if pv is not None else None
            except (TypeError, ValueError):
                cv = pv = None
            if cv is None or pv is None:
                return None
            cur_vals.append(cv)
            prev_vals.append(pv)
        if cur_vals and sum(prev_vals) != 0:
            return (sum(cur_vals) / sum(prev_vals) - 1.0) * 100.0
        return None

    for code in targets:
        # ★ 重要修正：latest_key 是「全市場目前看到的最新月份」，不能直接
        # 當成「這一檔股票已公告的最新月份」。例如 2026/10/01 全市場資料
        # 可能已進入 11509，但 2308 尚未公告 9 月；2308 此時必須回退到
        # 自己資料庫真正存在的最新月份 11508，才能計算 1~8 月累計 YoY。
        rows = db_rows.get(code, {})
        db_latest_key = None
        for k in sorted(rows, reverse=True):
            item = rows.get(k) or {}
            if item.get("month_revenue") is not None or item.get("cum_yoy_pct") is not None:
                db_latest_key = k
                break

        calculation_key = latest_key
        _trace("stock_latest_period", code=code, global_latest=latest_key,
               db_latest=db_latest_key)

        # 先用這一檔目前已存在的最新 DB 資料試算。這一步會讓「尚未公告新月份」
        # 的股票直接使用上一個已公告月份，而不是卡在全市場新月份。
        if db_latest_key and db_latest_key < latest_key:
            calculation_key = db_latest_key
            def _try_calculate_at(key):
                item = rows.get(key)
                if item and item.get("cum_yoy_pct") is not None:
                    return float(item["cum_yoy_pct"])
                current_months = months_through(key)
                cur_vals, prev_vals = [], []
                for ck in current_months:
                    pk = ck - 100
                    cv = rows.get(ck, {}).get("month_revenue")
                    pv = rows.get(pk, {}).get("month_revenue")
                    try:
                        cv = float(cv) if cv is not None else None
                        pv = float(pv) if pv is not None else None
                    except (TypeError, ValueError):
                        cv = pv = None
                    if cv is None or pv is None:
                        return None
                    cur_vals.append(cv)
                    prev_vals.append(pv)
                if cur_vals and sum(prev_vals) != 0:
                    return (sum(cur_vals) / sum(prev_vals) - 1.0) * 100.0
                return None

            calculated = _try_calculate_at(calculation_key)
            if calculated is not None:
                revenue_data.setdefault(code, {})["cum_yoy_pct"] = calculated
                revenue_data.setdefault(code, {})["revenue_period"] = str(calculation_key)
                _trace("calculated_from_stock_latest", code=code, period=calculation_key,
                       cum_yoy_pct=calculated)
                print(f"✅ 累計營收依個股最新已公告月份修補：{code}/{calculation_key} = {calculated:+.2f}%")
                continue

        calculated = try_calculate(code)
        if calculated is not None:
            revenue_data.setdefault(code, {})["cum_yoy_pct"] = calculated
            _trace("calculated_from_db", code=code, cum_yoy_pct=calculated)
            print(f"✅ 累計營收由既有月資料修補：{code} = {calculated:+.2f}%")
            continue

        _trace("db_calculation_failed", code=code, available_periods=sorted(db_rows.get(code, {}).keys())[-8:])

        # 使用者即時查詢只讀已快取／已保存的營收。缺資料時保留「資料不足」，
        # 不在 LINE webhook 背景工作內逐月呼叫 MOPS 最多 24 次；完整補抓由既有預熱工作負責。
        if not allow_network_fallback:
            _trace("network_repair_skipped", code=code, reason="user_facing_query")
            continue

        # 先直接問最新完整月的 MOPS 官方資料；若官方列本身有累計 YoY，這一步就結束。
        market = None
        try:
            mm = get_market_map() or {}
            market = mm.get(code)
        except Exception:
            market = None
        _trace("market_resolved", code=code, market=market)
        try:
            fetched, fetched_period = _fetch_mops_revenue_fallback(
                latest_key, target_code=code, market=market
            )
            _trace("mops_latest_result", code=code, fetched_period=fetched_period, found=bool(fetched), keys=list((fetched or {}).keys())[:10], item=(next((v for k, v in (fetched or {}).items() if code_matches(code, k)), None) if fetched else None))
            if fetched:
                item = fetched.get(code)
                if item is None:
                    item = next((v for k, v in fetched.items() if code_matches(code, k)), None)
                if item:
                    revenue_data.setdefault(code, {}).update(item)
                    if fetched_period:
                        save_revenue_history(fetched_period, {
                            code: item
                        })
                    if item.get("cum_yoy_pct") is not None:
                        print(f"✅ MOPS 直接補回累計營收：{code} = {float(item['cum_yoy_pct']):+.2f}%")
                        continue
                    db_rows.setdefault(code, {})[latest_key] = {
                        "month_revenue": item.get("month_revenue"),
                        "cum_yoy_pct": item.get("cum_yoy_pct"),
                    }
        except Exception as exc:
            _trace("mops_latest_error", code=code, error=f"{type(exc).__name__}: {exc}")
            print(f"⚠️ MOPS 最新月營收修補失敗 {code}: {type(exc).__name__}: {exc}")

        # 最新列仍沒有累計 YoY，就只為這檔股票補齊今年與去年同期的月營收。
        # 已存在 DB 的月份不再重抓。
        current_months = months_through(latest_key)
        needed = []
        rows = db_rows.setdefault(code, {})
        for ck in current_months:
            if ck not in rows or rows[ck].get("month_revenue") is None:
                needed.append(ck)
            pk = ck - 100
            if pk not in rows or rows[pk].get("month_revenue") is None:
                needed.append(pk)

        # 避免單一壞資料造成大量請求；最多補 24 個月。
        _trace("history_needed", code=code, needed=sorted(set(needed))[:24], count=len(set(needed)))
        for key in sorted(set(needed))[:24]:
            try:
                fetched, fetched_period = _fetch_mops_revenue_fallback(
                    key, target_code=code, market=market
                )
                if not fetched:
                    continue
                item = fetched.get(code)
                if item is None:
                    item = next((v for k, v in fetched.items() if code_matches(code, k)), None)
                if not item:
                    continue
                nk = _normalize_revenue_period(fetched_period or key) or key
                rows[nk] = {
                    "month_revenue": item.get("month_revenue"),
                    "cum_yoy_pct": item.get("cum_yoy_pct"),
                }
                save_revenue_history(fetched_period or str(key), {code: item})
                if item.get("cum_yoy_pct") is not None and nk == latest_key:
                    revenue_data.setdefault(code, {}).update(item)
            except Exception as exc:
                _trace("mops_history_error", code=code, period=key, error=f"{type(exc).__name__}: {exc}")
                print(f"⚠️ MOPS 歷史月營收修補失敗 {code}/{key}: {type(exc).__name__}: {exc}")

        # MOPS 補抓後，再以「這一檔實際存在的最新月份」重新計算一次。
        # 如果最新月份尚未公告，不應因全市場 latest_key 較新而直接判定資料不足。
        rows = db_rows.get(code, {})
        stock_latest_key = None
        for k in sorted(rows, reverse=True):
            item = rows.get(k) or {}
            if item.get("month_revenue") is not None or item.get("cum_yoy_pct") is not None:
                stock_latest_key = k
                break

        if stock_latest_key and stock_latest_key != latest_key:
            item = rows.get(stock_latest_key) or {}
            if item.get("cum_yoy_pct") is not None:
                calculated = float(item["cum_yoy_pct"])
            else:
                cur_vals, prev_vals = [], []
                for ck in months_through(stock_latest_key):
                    cv = rows.get(ck, {}).get("month_revenue")
                    pv = rows.get(ck - 100, {}).get("month_revenue")
                    try:
                        cv = float(cv) if cv is not None else None
                        pv = float(pv) if pv is not None else None
                    except (TypeError, ValueError):
                        cv = pv = None
                    if cv is None or pv is None:
                        cur_vals = []
                        break
                    cur_vals.append(cv); prev_vals.append(pv)
                calculated = ((sum(cur_vals) / sum(prev_vals) - 1.0) * 100.0
                              if cur_vals and sum(prev_vals) != 0 else None)
            if calculated is not None:
                revenue_data.setdefault(code, {})["cum_yoy_pct"] = calculated
                revenue_data.setdefault(code, {})["revenue_period"] = str(stock_latest_key)
                _trace("calculated_after_stock_fallback", code=code, period=stock_latest_key,
                       cum_yoy_pct=calculated)
                print(f"✅ 累計營收依個股最新月份完成修補：{code}/{stock_latest_key} = {calculated:+.2f}%")
                continue

        calculated = try_calculate(code)
        if calculated is not None:
            revenue_data.setdefault(code, {})["cum_yoy_pct"] = calculated
            _trace("calculated_after_mops", code=code, cum_yoy_pct=calculated, periods=len(db_rows.get(code, {})))
            print(f"✅ 累計營收計算修補完成：{code} = {calculated:+.2f}%")
        else:
            _trace("repair_failed", code=code, periods=sorted(db_rows.get(code, {}).keys())[-12:])
            print(f"⚠️ 累計營收仍無法計算：{code}（保留資料不足，不猜數字）")

    return revenue_data
