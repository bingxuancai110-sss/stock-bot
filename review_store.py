"""選股成績：事後驗證的存檔與背景更新。"""
import html
import json
import threading
import time
from background_jobs import _BACKGROUND_JOB_EXECUTOR, _background_work_memory_safe
from flask import make_response
from futures_snapshot import _taiex_reduction_store
from pick_records import (
    _review_price_map, _sync_today_pick_factors_from_screener_snapshot, analyze_pick_factors,
    evaluate_picks, get_picks_since,
)
from price_history import _workbench_number, trading_days_since
from today_changes import _jsonable
from strength_list import SINCE
from tw_calendar import is_twse_trading_day, taiwan_now, taiwan_today
from web_app import app, web_login_required



def render_pick_factors(mode_label, fa):
    """把因子分析畫成 HTML。只呈現分組數字，不下結論、不給建議。"""
    if not fa:
        return f'<div class="sub">{mode_label}：還沒有推薦紀錄。</div>'
    if not fa.get("groups"):
        return (f'<div class="sub">{mode_label}：成熟樣本只有 {fa["n"]} 筆，'
                f'還不足以分組比較。</div>')

    ov = fa.get("overall") or {"n": fa.get("n", 0), "avg": 0.0, "median": 0.0, "win": 0.0}
    day_win = ov.get("day_win")
    best_day = ov.get("best_day")
    worst_day = ov.get("worst_day")
    top20 = ov.get("top20_avg")
    bot20 = ov.get("bottom20_avg")
    stored_n = fa.get("stored_n", fa.get("n", 0))
    stored_days = fa.get("stored_days", fa.get("days_spread", 0))
    out = [f'<div class="mode-note">{mode_label}　成熟樣本 {fa["n"]} 筆・'
           f'涵蓋 {fa["days_spread"]} 個推薦日・'
           f'整體平均 {(ov.get("avg") if ov.get("avg") is not None else 0):+.1f}%・中位 {(ov.get("median") if ov.get("median") is not None else 0):+.1f}%・'
           f'勝率 {(ov.get("win") if ov.get("win") is not None else 0):.0f}%</div>',
           f'<div class="wb-factor-experiment-status"><b>實驗資料狀態</b><span>已保存推薦 {stored_n} 筆・涵蓋 {stored_days} 個推薦日</span><small>成效只使用滿 5 日的成熟樣本；新資料會先進入實驗資料，不會被誤算成 0 筆。</small></div>',
           '<div class="callout" style="margin-top:10px">'
           '<b>成效摘要</b><br>'
           '<span style="font-size:12.5px;color:var(--ink-faint)">'
           f'推薦日勝率 {(day_win if day_win is not None else 0):.0f}%（{ov.get("positive_days", 0)}/{fa["days_spread"]} 天）・'
           f'最好推薦日 {(best_day if best_day is not None else 0):+.1f}%・最差推薦日 {(worst_day if worst_day is not None else 0):+.1f}%・'
           f'前 20% 樣本平均 {(top20 if top20 is not None else 0):+.1f}%・後 20% 樣本平均 {(bot20 if bot20 is not None else 0):+.1f}%'
           '</span></div>']

    for title, items in fa["groups"]:
        rows = ""
        for name, st in items:
            if st.get("insufficient"):
                stored_n = st.get("stored_n", st.get("n", 0))
                stored_days = st.get("stored_days")
                extra = (f'<span><em>已保存</em> {stored_n} 筆'
                         + (f'／{stored_days} 個推薦日' if stored_days is not None else '')
                         + '</span>')
                rows += (f'<div class="row">'
                         f'<div><span class="name">{html.escape(name)}</span></div>'
                         f'<div class="price num">—</div>'
                         f'<div class="meta"><span><em>成熟可驗證</em> {st.get("n", 0)} 筆</span>'
                         f'{extra}'
                         f'<span><em>要求</em> 每組至少 10 筆</span>'
                         f'</div></div>')
                continue
            avg = st.get("avg")
            median = st.get("median")
            win = st.get("win")
            cls = "up" if (avg or 0) >= 0 else "down"
            mcls = "up" if (median or 0) >= 0 else "down"
            rows += (f'<div class="row">'
                     f'<div><span class="name">{html.escape(name)}</span></div>'
                     f'<div class="price num {cls}">{avg:+.1f}%</div>'
                     f'<div class="meta">'
                     f'<span><em>中位</em> <span class="num {mcls}">'
                     f'{median:+.1f}%</span></span>'
                     f'<span><em>勝率</em> {win:.0f}%</span>'
                     f'<span><em>樣本</em> {st["n"]} 筆</span>'
                     f'</div></div>')
        out.append(f'<div class="section-head"><h2>{title}</h2></div>'
                   f'<div class="rows">{rows}</div>')

    out.append(
        '<div class="callout" style="margin-top:16px">'
        '<b>怎麼讀這些數字</b><br>'
        '<span style="font-size:12.5px;color:var(--ink-faint)">'
        '・<b>依名次</b>：如果排序有意義，第 1–2 名應該系統性優於第 3–5 名。'
        '兩組差不多，代表名次只是分數的排列，沒有額外資訊。<br>'
        '・<b>依分數</b>：高分組贏不過低分組，代表這套評分對後續報酬沒有預測力。<br>'
        '・<b>依各評分成分</b>：總分是五項相加，只看總分只知道「有沒有用」，'
        '不知道是<b>哪一項</b>沒用。可能其中兩項有效、被另外三項的雜訊蓋掉；'
        '也可能有某一項是<b>反向</b>的，正在扣分。<br>'
        '　　高分組明顯優於低分組 → 那一項值得加重；'
        '高分組明顯較差 → 那一項是反指標，該減碼甚至反向；'
        '兩組差不多 → 那一項沒有作用，權重可以讓給其他項。<br>'
        '　　同樣要每組至少 10 筆，且最好涵蓋多個推薦日才作數。<br>'
        '・<b>依技術訊號</b>：有黃金交叉／MACD 金叉的推薦，後續報酬是否系統性優於無訊號組。'
        '兩組差不多就代表那個訊號沒有加分的價值。要等每組累積 10 筆以上、'
        '且涵蓋多個推薦日，才適合據此決定要不要納入評分。<br>'
        '・<b>依推薦日</b>：同一天的推薦會一起受當天盤勢影響。報酬若集中在少數幾天，'
        '實際的獨立觀察數遠少於樣本數，統計可信度要打折。<br>'
        '・<b>產業 × 推薦日分散度</b>：一個產業表現差，可能是規律，'
        '也可能只是那幾檔都在同一天被推薦、而那天整個族群剛好回檔。'
        '括號裡的天數越多、其中為負的天數佔比越高，才越像是規律。'
        '只分散在 1–2 天的結論不要當真。<br>'
        '・任何一組樣本少於 10 筆，差異多半是運氣而非規律。<br>'
        '・這裡只做分組統計，不會自動調整任何評分或排序規則。'
        '</span></div>')
    return "".join(out)


@app.route("/web/api/pick-factors")
@web_login_required
def web_pick_factors(uid):
    """Read saved factor groups; expensive calculations belong to the shared job."""
    from flask import make_response
    cached, fresh = _get_workbench_review_snapshot()
    factors = cached.get("factor_data") or {}
    available = all(mode in factors for mode in ("blackhorse","radar","turning"))
    updated = str(cached.get("computed_at") or "")
    parts = []
    if available:
        parts.append('<div class="wb-factor-read-status">因子統計更新 '+html.escape(updated.replace('T',' ')[:19])+(' · 更新中' if not fresh and is_twse_trading_day() else '')+'</div>')
        for mode,label in (("blackhorse","黑馬"),("radar","雷達"),("turning","轉折")):
            parts.append(render_pick_factors(label,factors[mode]))
    else:
        parts.append('<div class="wb-factor-read-status">因子分析正在整理，完成後會自動顯示。</div>')
    response = make_response("".join(parts),200 if available else 202)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Factors-Status'] = 'fresh' if fresh else 'building' if _WORKBENCH_REVIEW_REFRESH_RUNNING else 'deferred'
    response.headers['X-Factors-Available'] = '1' if available else '0'
    response.headers['X-Factors-Updated-At'] = updated
    return response


def _workbench_json_response(payload, status=200):
    response = make_response(json.dumps(_jsonable(payload), ensure_ascii=False), status)
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response

_WORKBENCH_REVIEW_CACHE_SECONDS = 900

_workbench_review_cache = {"at": 0, "evaluations": {}}

_workbench_review_lock = threading.Lock()

_WORKBENCH_REVIEW_REFRESH_LOCK = threading.Lock()

_WORKBENCH_REVIEW_REFRESH_RUNNING = False

_WORKBENCH_REVIEW_SNAPSHOT_LOADED = False


def _load_workbench_review_snapshot():
    saved = _taiex_reduction_store().load("workbench_review:v1", max_age_seconds=7*86400)
    payload = (saved or {}).get("payload")
    return payload if isinstance(payload, dict) and isinstance(payload.get("evaluations"), dict) else None


def _save_workbench_review_snapshot(snapshot):
    return _taiex_reduction_store().save("workbench_review:v1", snapshot,
        data_date=taiwan_today(), source_meta={"kind":"recommendation_review","version":1})


def _workbench_review_snapshot_complete(snapshot):
    modes={"blackhorse","radar","turning"}
    return modes.issubset(snapshot.get("evaluations") or {}) and modes.issubset(snapshot.get("factor_data") or {})


def _workbench_review_mode_picks(mode_keys, days=90):
    """沿用既有 pick_history，並相容早期盤中雷達可能留下的 radar_live mode。"""
    rows = []
    for mode in mode_keys:
        for item in get_picks_since(mode, days):
            copied = dict(item)
            copied["_history_mode"] = mode
            rows.append(copied)
    return sorted(rows, key=lambda item: (str(item.get("date") or ""),
        -int(_workbench_number(item.get("rank"), 999999) or 999999)), reverse=True)


def _workbench_merge_evaluations(mode_keys, days=90, price_map=None):
    """沿用 evaluate_picks() 原始公式，保留每筆成熟推薦的個股／大盤／超額報酬。

    radar_live 只為相容舊歷史名稱；同日同代號同排名會以 radar 正式紀錄優先，避免重複統計。
    """
    evaluations = []
    for source_mode in mode_keys:
        evaluation = evaluate_picks(source_mode, days, price_map=price_map)
        if isinstance(evaluation, dict):
            evaluations.append((source_mode, evaluation))
    if not evaluations:
        return None
    horizons = {}
    for period in ("5–19 日", "20–59 日", "60 日以上"):
        sample_map = {}
        for source_mode, evaluation in evaluations:
            stats = (evaluation.get("horizons") or {}).get(period)
            if not isinstance(stats, dict):
                continue
            for raw_sample in stats.get("samples") or []:
                if not isinstance(raw_sample, dict):
                    continue
                item = dict(raw_sample)
                item["history_mode"] = source_mode
                key = (str(item.get("code") or ""), str(item.get("date") or ""),
                       str(item.get("rank") or ""))
                existing = sample_map.get(key)
                if existing is None or (source_mode == "radar" and existing.get("history_mode") == "radar_live"):
                    sample_map[key] = item
        samples = sorted(sample_map.values(), key=lambda item: (
            str(item.get("date") or ""),
            -int(_workbench_number(item.get("rank"), 999999) or 999999)), reverse=True)
        values = [float(item["ret"]) for item in samples
                  if _workbench_number(item.get("ret")) is not None]
        if not values:
            continue
        values.sort()
        count = len(values)
        market_values = [float(item["market"]) for item in samples
                         if _workbench_number(item.get("market")) is not None]
        horizons[period] = {
            "n": count, "avg": sum(values) / count,
            "median": values[count // 2] if count % 2 else (values[count // 2 - 1] + values[count // 2]) / 2,
            "win_rate": sum(1 for value in values if value > 0) / count * 100,
            "market": sum(market_values) / len(market_values) if market_values else None,
            "samples": samples,
            # 有多少筆真的用了還原權值。Yahoo 沒回傳 adjclose 時會退回未還原價，
            # 那結果跟修正前一樣——把筆數顯示出來才知道除權息到底有沒有被處理。
            "adjusted_n": sum(1 for item in samples if item.get("adjusted")),
        }
    picks = _workbench_review_mode_picks(mode_keys, days)
    today = taiwan_today()
    return {"horizons": horizons, "total_picks": len(picks),
            "pending": sum(1 for pick in picks if hasattr(pick.get("date"), "__sub__") and trading_days_since(pick["date"], today) < 5)}


def review_refresh_state():
    """目前的成績快照，以及是不是正在背景更新。"""
    with _workbench_review_lock:
        return dict(_workbench_review_cache), bool(_WORKBENCH_REVIEW_REFRESH_RUNNING)


def _start_workbench_review_background_refresh():
    """成效價格比對沿用既有公式，但不讓手機網頁等待大量即時報價。"""
    global _WORKBENCH_REVIEW_REFRESH_RUNNING, _workbench_review_cache
    with _WORKBENCH_REVIEW_REFRESH_LOCK:
        if _WORKBENCH_REVIEW_REFRESH_RUNNING:
            return False
        if not _background_work_memory_safe(reserve_mb=120, label="選股成效統計"):
            return False
        _WORKBENCH_REVIEW_REFRESH_RUNNING = True
    def worker():
        global _WORKBENCH_REVIEW_REFRESH_RUNNING, _workbench_review_cache
        try:
            # Admission can change while another market job owns the queue.
            if not _background_work_memory_safe(reserve_mb=120, label="選股成效統計"):
                return
            today = taiwan_today()
            for mode in ("blackhorse","radar","turning"):
                _sync_today_pick_factors_from_screener_snapshot(mode)
            codes = sorted({p["code"] for mode in ("blackhorse","radar","radar_live","turning")
                for p in get_picks_since(mode,90)
                if hasattr(p.get("date"),"__sub__") and (today-p["date"]).days>=5})
            prices = _review_price_map(codes,"6mo") if codes else {}
            if codes and not any(prices.get(c) for c in codes):
                raise RuntimeError("成效歷史行情全部暫缺，保留已保存統計")
            evaluations = {"blackhorse": _workbench_merge_evaluations(("blackhorse",),price_map=prices),
                           "radar": _workbench_merge_evaluations(("radar", "radar_live"),price_map=prices),
                           "turning": _workbench_merge_evaluations(("turning",),price_map=prices)}
            factors = {mode:analyze_pick_factors(mode,price_map=prices,sync_factors=False)
                       for mode in ("blackhorse","radar","turning")}
            snapshot = {"at":time.time(),"computed_at":taiwan_now().isoformat(),
                        "evaluations":_jsonable(evaluations),
                        "factor_data":_jsonable(factors),
                        "missing_quotes":sum(not prices.get(c) for c in codes)}
            if not _save_workbench_review_snapshot(snapshot):
                raise RuntimeError("成效快照尚未確認保存，保留原統計")
            with _workbench_review_lock:
                _workbench_review_cache = snapshot
            print("✅ 工作台成效背景統計完成")
        except Exception as exc:
            print("⚠️ 工作台成效背景統計失敗: %s" % exc)
        finally:
            with _WORKBENCH_REVIEW_REFRESH_LOCK:
                _WORKBENCH_REVIEW_REFRESH_RUNNING = False
    try:
        _BACKGROUND_JOB_EXECUTOR.submit(worker)
    except Exception:
        with _WORKBENCH_REVIEW_REFRESH_LOCK:
            _WORKBENCH_REVIEW_REFRESH_RUNNING = False
        raise
    return True


def _get_workbench_review_snapshot():
    """先回傳真實 pick_history 累積紀錄；成熟報酬沿用舊公式，由背景快取補上。"""
    global _WORKBENCH_REVIEW_SNAPSHOT_LOADED, _workbench_review_cache
    now = time.time()
    with _workbench_review_lock:
        if not _WORKBENCH_REVIEW_SNAPSHOT_LOADED:
            _WORKBENCH_REVIEW_SNAPSHOT_LOADED = True
            try:
                saved = _load_workbench_review_snapshot()
                if saved and float(saved.get("at") or 0)>float(_workbench_review_cache.get("at") or 0):
                    _workbench_review_cache = saved
            except Exception as exc:
                print("⚠️ 成效已保存快照讀取失敗: %s" % type(exc).__name__)
        cached = dict(_workbench_review_cache)
    fresh = _workbench_review_snapshot_complete(cached) and now - float(cached.get("at") or 0) < _WORKBENCH_REVIEW_CACHE_SECONDS
    if not fresh:
        _start_workbench_review_background_refresh()
    return cached, fresh


def build_workbench_review_payload():
    cached, fresh = _get_workbench_review_snapshot()
    today = taiwan_today()
    modes = []
    for key, label, source_modes in (("blackhorse", "黑馬", ("blackhorse",)),
                                     ("radar", "雷達", ("radar", "radar_live")),
                                     # 轉折只存「已確認」，成效反映的就是
                                     # 「已確認」這個結論準不準。
                                     ("turning", "轉折", ("turning",))):
        picks = _workbench_review_mode_picks(source_modes, 90)
        evaluation = (cached.get("evaluations") or {}).get(key)
        horizon_rows = []
        for period in ("5–19 日", "20–59 日", "60 日以上"):
            stats = (evaluation or {}).get("horizons", {}).get(period)
            if not isinstance(stats, dict):
                continue
            market, average = _workbench_number(stats.get("market")), _workbench_number(stats.get("avg"))
            sample_rows = []
            for sample in stats.get("samples") or []:
                if not isinstance(sample, dict):
                    continue
                stock_pct = _workbench_number(sample.get("ret"))
                market_pct = _workbench_number(sample.get("market"))
                sample_rows.append({
                    "date": str(sample.get("date") or ""),
                    "code": str(sample.get("code") or ""),
                    "name": str(sample.get("name") or sample.get("code") or ""),
                    "rank": _workbench_number(sample.get("rank")),
                    "score": _workbench_number(sample.get("score")),
                    "stock_pct": stock_pct,
                    "market_pct": market_pct,
                    "excess_pct": _workbench_number(sample.get("excess")) if sample.get("excess") is not None else (
                        round(stock_pct - market_pct, 2) if stock_pct is not None and market_pct is not None else None),
                })
            horizon_rows.append({"period": period, "samples": _workbench_number(stats.get("n"), 0),
                "average_pct": average, "median_pct": _workbench_number(stats.get("median")),
                "win_rate": _workbench_number(stats.get("win_rate")), "market_pct": market,
                "excess_pct": round(average - market, 2) if average is not None and market is not None else None,
                # 幾筆用了還原權值。Yahoo 沒給 adjclose 時會退回未還原價，
                # 那樣除權息仍會被算成虧損，必須讓人看得出來。
                "adjusted_n": _workbench_number(stats.get("adjusted_n"), 0),
                "sample_rows": sample_rows})
        recent = []
        for pick in picks[:5]:
            pick_date = pick.get("date")
            elapsed = trading_days_since(pick_date, today) if hasattr(pick_date, "__sub__") else None
            recent.append({"date": str(pick_date or ""), "code": str(pick.get("code") or ""),
                "name": str(pick.get("name") or pick.get("code") or ""),
                "rank": _workbench_number(pick.get("rank")), "elapsed_days": elapsed})
        modes.append({"key": key, "label": label, "available": bool(picks), "total_picks": len(picks),
            "pending": sum(1 for item in recent if item.get("elapsed_days") is not None and item["elapsed_days"] < 5),
            "recent": recent, "horizons": horizon_rows, "statistics_ready": bool(evaluation),
            "note": (f"已累積 {len(picks)} 筆既有推薦紀錄；近期推薦先列出，成熟樣本才計算報酬與同期大盤比較。"
                     if picks else "近 90 日尚未找到既有推薦紀錄。") + (
                         f" {SINCE[5:].replace('-', '/')} 以前記的是舊挑法，之後記「強勢排行」每天的前五名，不能直接相比。"
                         if key == "radar" and any(str(p.get("date")) < SINCE for p in picks) else "")})
    building = bool(_WORKBENCH_REVIEW_REFRESH_RUNNING)
    deferred = not fresh and not building
    # 休市日沒有新資料，背景重整不必在畫面上掛「更新中」。
    quiet = not is_twse_trading_day()
    return {"ok": True, "modes": modes, "computed_at": cached.get("computed_at"), "statistics_building": building,
            "statistics_quiet": quiet,
            "statistics_stale":not fresh,"missing_quotes":cached.get("missing_quotes",0),
            "statistics_deferred": deferred,
            "note": ("成效統計稍後更新，先顯示最近一次的結果，晚點重新開啟即可。" if deferred else
                     "已先列出既有累積推薦；成熟成效已排隊或正在更新，完成後自動顯示。" if not fresh
                     else "成熟樣本依既有公式計算，並只在可取得同期大盤時比較。")}


@app.route("/web/api/workbench/review")
@web_login_required
def web_workbench_review(uid):
    try:
        return _workbench_json_response(build_workbench_review_payload())
    except Exception as exc:
        print(f"⚠️ 工作台成效 API 失敗（uid={uid}）：{exc}")
        return _workbench_json_response({"ok": False,
                                         "error": "成效資料暫時無法載入，保留其他選股資料。"}, 503)
