"""ETF 商品排名：績效、配息、風險與建議。"""
import html
import math
import re
import requests
import threading
import time
from background_jobs import _background_work_memory_safe
from datetime import date, timedelta
from etf_info import (
    ETF_PRODUCT_RANKING_CACHE_SECONDS, ETF_PRODUCT_RANKING_PERIODS, ETF_PRODUCT_RANKING_SCHEMA_VERSION,
    ETF_PRODUCT_RANKING_SNAPSHOT_KEY, _etf_product_ranking_cache, _load_etf_product_ranking_snapshot,
    _parse_history_date, fetch_twse_etf_catalog, fetch_twse_etf_distribution_history, get_etf_metadata,
)
from pick_records import LIGHT_STAGE_RESERVE_MB
from price_history import _fetch_taiex_history
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import _realtime_cache_lock, get_realtime_stocks_bulk
from tw_calendar import taiwan_today


_ETF_RANKING_BUILD_LOCK = threading.Lock()


def _guarded_history_quotes(codes, rng, market_suffix=None):
    """Keep all requested symbols, or abort before publishing a partial ranking.

    每檔只留日期和收盤價：排名只用這兩欄，兩百檔 ETF 才不會把整份日線都堆在記憶體。
    """
    codes = list(dict.fromkeys(codes))
    quotes = {}
    for offset in range(0, len(codes), 4):
        if not _background_work_memory_safe(reserve_mb=LIGHT_STAGE_RESERVE_MB, label="歷史下載"):
            raise RuntimeError("歷史下載暫緩：記憶體不足，未發布部分排名")
        batch = codes[offset:offset + 4]
        fetched = get_realtime_stocks_bulk(
            batch, workers=1, rng=rng, market_suffix=market_suffix,
            skip_mis=True, cache_result=False) or {}
        for code, quote in fetched.items():
            quotes[code] = {key: quote.get(key) for key in ("close_dates", "closes")} if quote else {}
    if not _background_work_memory_safe(reserve_mb=LIGHT_STAGE_RESERVE_MB, label="歷史下載"):
        raise RuntimeError("歷史下載暫緩：記憶體不足，未發布部分排名")
    return quotes

# TWSE ETF 投資篩選器提供逐檔官方資產規模與市場欄位；
# 只在快照過期時抓一次，不讓每個 ETF 卡片各自打官方端點。
ETF_PRODUCT_METRICS_URL = "https://www.twse.com.tw/zh/ETFortune/ajaxProductsResult"

ETF_PRODUCT_METRICS_CACHE_SECONDS = 86400

ETF_PRODUCT_METRICS_SHARED_MAX_AGE = 3 * 86400

ETF_PRODUCT_METRICS_SNAPSHOT_KEY = "etf_product_metrics"

_etf_product_metrics_cache = {"at": 0, "data": None}


def _parse_etf_metric_number(value, integer=False):
    """解析 TWSE 商品指標；破折號、空白與非數字維持 None，不轉成 0。"""
    text = html.unescape(str(value or "")).replace(",", "").strip()
    if text in ("", "-", "—", "N/A", "NA"):
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return int(number) if integer else number


def fetch_twse_etf_product_metrics(force_reload=False):
    """取得 TWSE ETF 篩選器的逐檔官方市場欄位並跨 worker 快取。"""
    now = time.time()
    with _realtime_cache_lock:
        cached = _etf_product_metrics_cache.get("data")
        if (isinstance(cached, dict) and not force_reload and
                now - _etf_product_metrics_cache.get("at", 0) < ETF_PRODUCT_METRICS_CACHE_SECONDS):
            return cached

    if not force_reload:
        try:
            shared = _load_shared_data_snapshot(
                ETF_PRODUCT_METRICS_SNAPSHOT_KEY,
                max_age_seconds=ETF_PRODUCT_METRICS_SHARED_MAX_AGE)
            payload = (shared.get("payload") if shared else None) or {}
            if isinstance(payload, dict) and payload:
                with _realtime_cache_lock:
                    _etf_product_metrics_cache.update({"at": now, "data": payload})
                return payload
        except Exception as exc:
            print(f"⚠️ 讀取 ETF 官方指標共享快照失敗: {exc}")

    try:
        response = requests.post(
            ETF_PRODUCT_METRICS_URL, data={}, timeout=8,
            headers={"User-Agent": "Mozilla/5.0",
                     "X-Requested-With": "XMLHttpRequest",
                     "Accept-Language": "zh-TW,zh;q=0.9"})
        response.raise_for_status()
        raw = response.json()
        rows = raw.get("data") if isinstance(raw, dict) else None
        if not isinstance(rows, list) or raw.get("status") != "success":
            raise ValueError("TWSE ETF 商品指標格式不完整")
        retrieved_date = taiwan_today().isoformat()
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            code_match = re.search(r"(?<!\d)(\d{4,6}[A-Za-z]?)(?!\d)",
                                   str(row.get("stockNo") or ""))
            if not code_match:
                continue
            code = code_match.group(1).upper()
            if not code.startswith("00"):
                continue
            result[code] = {
                "asset_size_billion": _parse_etf_metric_number(row.get("totalAv")),
                "official_close": _parse_etf_metric_number(row.get("close1")),
                "ytd_avg_turnover_million": _parse_etf_metric_number(row.get("valueYTD")),
                "ytd_volume_shares": _parse_etf_metric_number(row.get("volumeYTD"), integer=True),
                "holders": _parse_etf_metric_number(
                    str(row.get("holders") or "").replace(",", ""), integer=True),
                "retrieved_date": retrieved_date,
                "source": "TWSE ETF 投資篩選器",
                "source_url": "https://www.twse.com.tw/zh/ETFortune/products",
            }
        if not result:
            raise ValueError("TWSE ETF 商品指標沒有可用資料")
        with _realtime_cache_lock:
            _etf_product_metrics_cache.update({"at": time.time(), "data": result})
        _save_shared_data_snapshot(
            ETF_PRODUCT_METRICS_SNAPSHOT_KEY, result, data_date=taiwan_today(),
            source_meta={"source": "TWSE ETF 投資篩選器",
                         "url": "https://www.twse.com.tw/zh/ETFortune/products",
                         "count": len(result),
                         "data_date_basis": "官方動態篩選 endpoint 回應日／擷取日"})
        return result
    except Exception as exc:
        print(f"⚠️ 抓取 TWSE ETF 官方商品指標失敗: {exc}")
        with _realtime_cache_lock:
            cached = _etf_product_metrics_cache.get("data")
        return cached if isinstance(cached, dict) else {}


def get_etf_catalog_products():
    """回傳完整官方 ETF 商品池，逐檔套用核實覆寫。"""
    catalog = fetch_twse_etf_catalog()
    distribution_map = fetch_twse_etf_distribution_history()
    metrics_map = fetch_twse_etf_product_metrics()
    products = {}
    for code in catalog.keys():
        meta = get_etf_metadata(code, distribution_map=distribution_map)
        official_metrics = metrics_map.get(code) if isinstance(metrics_map, dict) else None
        if isinstance(official_metrics, dict):
            meta["official_metrics"] = official_metrics
        products[code] = meta
    return products


def _etf_distribution_records_for_window(meta, start_date, end_date):
    records = []
    for raw in (meta or {}).get("distribution_records") or []:
        try:
            ex_date = date.fromisoformat(str(raw.get("ex_date") or "")[:10])
            amount = float(raw.get("amount"))
        except (TypeError, ValueError):
            continue
        if amount > 0 and start_date <= ex_date <= end_date:
            records.append((ex_date, amount))
    return records


def _etf_distribution_metrics(meta, start_date, end_date, start_close):
    """以除息交易日落在觀測窗內的實際現金配息計算期間配息率。"""
    policy = str((meta or {}).get("distribution_policy") or "unknown")
    if policy == "non_distributing":
        return {"amount": None, "yield_pct": None, "count": 0, "status": "non_distributing"}
    if not start_close or start_close <= 0:
        return {"amount": None, "yield_pct": None, "count": 0, "status": "unknown"}
    records = _etf_distribution_records_for_window(meta, start_date, end_date)
    if not records:
        return {"amount": None, "yield_pct": None, "count": 0, "status": "unknown"}
    amount = sum(value for _day, value in records)
    return {"amount": round(amount, 6),
            "yield_pct": round(amount / float(start_close) * 100, 4),
            "count": len(records), "status": "verified"}


def _etf_recent_distribution_records(meta, limit=4):
    """回傳最近幾次已核實現金配息；沿用 TWSE 官方紀錄，不自行預估下次配息。"""
    records = []
    for raw in (meta or {}).get("distribution_records") or []:
        if not isinstance(raw, dict):
            continue
        try:
            ex_date = date.fromisoformat(str(raw.get("ex_date") or "")[:10])
            amount = float(raw.get("amount"))
        except (TypeError, ValueError):
            continue
        if amount <= 0:
            continue
        records.append({
            "ex_date": ex_date.isoformat(),
            "amount": round(amount, 6),
            "base_date": raw.get("base_date"),
            "payment_date": raw.get("payment_date"),
        })
    records.sort(key=lambda item: item["ex_date"], reverse=True)
    return records[:max(0, int(limit or 0))]


def _etf_distribution_stability_metrics(meta, end_date, end_close):
    """把原始年化參考殖利率與近四次配息穩定性分開，避免單次高配息直接灌高分。"""
    trailing = _etf_trailing_distribution_metrics(meta, end_date, end_close)
    recent = _etf_recent_distribution_records(meta, limit=4)
    raw_yield = trailing.get("yield_pct")
    status = trailing.get("status", "unknown")
    result = {
        "raw_yield_pct": raw_yield,
        "score_yield_pct": None,
        "stability_status": status,
        "recent_records": recent,
        "recent_count": len(recent),
        "recent_mean_amount": None,
        "recent_median_amount": None,
    }
    if status == "non_distributing":
        return result
    if raw_yield is None:
        result["stability_status"] = "partial_or_unknown"
        return result
    if len(recent) < 4:
        # 不足四次時不把單筆／少數筆配息拿來給殖利率分數；原始參考值仍照實顯示。
        result["stability_status"] = "insufficient_recent_records"
        return result
    amounts = sorted(float(item["amount"]) for item in recent)
    mean_amount = sum(amounts) / len(amounts)
    middle = len(amounts) // 2
    median_amount = (amounts[middle - 1] + amounts[middle]) / 2
    result["recent_mean_amount"] = round(mean_amount, 6)
    result["recent_median_amount"] = round(median_amount, 6)
    if mean_amount <= 0:
        result["stability_status"] = "insufficient_recent_records"
        return result
    # 以近四次中位數／平均值作穩定性折減；四次接近時不改變，單次異常高時會降低。
    adjusted = float(raw_yield) * (median_amount / mean_amount)
    result["score_yield_pct"] = round(adjusted, 4)
    result["stability_status"] = "verified_four_records"
    return result


def _format_recent_distribution_records(records, prefix="近4次官方配息", multiline=True):
    """將官方最近四次除息日／每單位金額整理成 LINE 可讀的逐列文字。"""
    if not records:
        return f"{prefix}：待確認"
    records = list(records[:4])
    pieces = []
    for record in records:
        ex_date = str(record.get("ex_date") or "未標日期")
        amount = record.get("amount")
        amount_text = f"每單位 {float(amount):.4f} 元" if amount is not None else "金額待確認"
        pieces.append(f"・{ex_date}　{amount_text}")
    label = prefix if len(records) >= 4 else f"{prefix}（目前 {len(records)} 筆）"
    if multiline:
        return f"{label}：\n" + "\n".join(pieces)
    return f"{label}：" + "、".join(piece.lstrip("・").strip() for piece in pieces)


def _etf_trailing_distribution_metrics(meta, end_date, end_close, days=365):
    """用官方除息紀錄計算近12月現金配息；資料未滿一整年不硬算年化殖利率。"""
    policy = str((meta or {}).get("distribution_policy") or "unknown")
    if policy == "non_distributing":
        return {"amount": None, "yield_pct": None, "observed_yield_pct": None,
                "count": 0, "status": "non_distributing", "coverage_days": 0}
    if not end_date or not end_close or end_close <= 0:
        return {"amount": None, "yield_pct": None, "observed_yield_pct": None,
                "count": 0, "status": "unknown", "coverage_days": 0}
    start_date = end_date - timedelta(days=max(1, int(days)))
    records = _etf_distribution_records_for_window(meta, start_date, end_date)
    if not records:
        return {"amount": None, "yield_pct": None, "observed_yield_pct": None,
                "count": 0, "status": "unknown", "coverage_days": 0}
    amount = sum(value for _day, value in records)
    all_records = []
    for raw in (meta or {}).get("distribution_records") or []:
        try:
            all_records.append(date.fromisoformat(str(raw.get("ex_date") or "")[:10]))
        except (TypeError, ValueError):
            continue
    earliest = min(all_records) if all_records else records[-1][0]
    coverage_days = max(1, (end_date - earliest).days + 1)
    observed_yield = round(amount / float(end_close) * 100, 4)
    # 只有官方紀錄至少覆蓋約 11 個月，才把最近12月金額標成可比較的年化窗口。
    annualized = coverage_days >= 330
    return {"amount": round(amount, 6),
            "yield_pct": observed_yield if annualized else None,
            "observed_yield_pct": observed_yield,
            "count": len(records),
            "status": "verified" if annualized else "partial",
            "coverage_days": coverage_days}

# 四類仍各自排名；權重依商品使用目的調整，分數不可跨類別直接比較。
ETF_CATEGORY_SCORE_WEIGHTS = {
    "主動式": {"同期超額報酬": 30, "絕對價格報酬": 20, "配息殖利率": 15,
              "回撤控制": 15, "波動控制": 10, "資料完整度": 10},
    "高股息": {"配息殖利率": 40, "同期超額報酬": 20, "絕對價格報酬": 15,
              "回撤控制": 10, "波動控制": 5, "資料完整度": 10},
    "市值型": {"同期超額報酬": 40, "絕對價格報酬": 25, "回撤控制": 15,
              "波動控制": 10, "資料完整度": 10},
    "主題型": {"同期超額報酬": 25, "絕對價格報酬": 25, "回撤控制": 20,
              "波動控制": 20, "資料完整度": 10},
}


def _history_from_quote(quote):
    """從既有行情結果整理有效日期／收盤價，排除重複日期與非正價格。"""
    dates = quote.get("close_dates") or [] if isinstance(quote, dict) else []
    closes = quote.get("closes") or [] if isinstance(quote, dict) else []
    pairs = []
    seen = set()
    for raw_date, raw_close in zip(dates, closes):
        parsed = _parse_history_date(raw_date)
        try:
            close = float(raw_close)
        except (TypeError, ValueError):
            continue
        if not parsed or close <= 0 or parsed in seen:
            continue
        seen.add(parsed)
        pairs.append((parsed, close))
    pairs.sort(key=lambda item: item[0])
    return pairs


def _market_return_for_window(market_history, start_date, end_date):
    """用 ETF 自己的觀測起訖日找同期大盤，避免不同上市日直接硬對陣列。"""
    if not market_history or not start_date or not end_date:
        return None
    start = next(((d, value) for d, value in market_history if d >= start_date), None)
    end_candidates = [(d, value) for d, value in market_history if d <= end_date]
    end = end_candidates[-1] if end_candidates else None
    if not start or not end or start[1] <= 0:
        return None
    return (end[1] / start[1] - 1) * 100


def _etf_ranking_comment(category, period_key, item, market_return):
    """四種類別各自使用不同的事實型評論；不把報酬結果寫成預測。"""
    excess = item.get("excess_pct")
    if excess is None:
        comparison = "同期大盤資料不足"
    elif excess >= 3:
        comparison = f"跑贏同期大盤 {excess:+.1f} 個百分點"
    elif excess <= -3:
        comparison = f"落後同期大盤 {abs(excess):.1f} 個百分點"
    else:
        comparison = f"與同期大盤接近（{excess:+.1f} 個百分點）"

    distribution_status = item.get("distribution_status")
    distribution_yield = item.get("distribution_yield_pct")
    distribution_amount = item.get("distribution_amount")
    distribution_count = int(item.get("distribution_count") or 0)
    if distribution_status == "verified" and distribution_yield is not None:
        distribution_note = (f"近12個月現金配息 {float(distribution_amount):.2f} 元、"
                             f"年化參考殖利率 {float(distribution_yield):.2f}%（{distribution_count} 次）")
    elif distribution_status == "partial" and distribution_amount is not None:
        coverage = int(item.get("distribution_coverage_days") or 0)
        distribution_note = (f"已發生現金配息 {float(distribution_amount):.2f} 元（{distribution_count} 次），"
                             f"官方資料覆蓋 {coverage} 日，未滿 12 個月，年化配息排名待資料完整")
    elif distribution_status == "non_distributing":
        distribution_note = "不分配／累積型，現金配息不適用"
    else:
        distribution_note = "官方配息金額尚待確認，配息項目未給分"

    if category == "主動式":
        return (f"主動式｜{period_key}價格報酬{comparison}；{distribution_note}；"
                "結果不等於經理人長期能力。")
    if category == "高股息":
        return (f"高股息｜{period_key}價格報酬{comparison}；{distribution_note}；"
                "年化配息排名與績效排名分開看，綜合分數再搭配風險與大盤比較。")
    if category == "市值型":
        return (f"市值型｜{period_key}相對加權指數{comparison}；用來觀察跟隨核心市場的程度。")
    return (f"主題型｜{period_key}價格報酬{comparison}；主題集中與波動風險需一併觀察。")


def _etf_window_risk_stats(window):
    """從同一觀測窗計算最大回撤與日報酬波動；不足資料時回傳 None。"""
    values = []
    for _day, raw_value in window or []:
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue
        if value > 0:
            values.append(value)
    if len(values) < 3:
        return {"max_drawdown_pct": None, "volatility_pct": None}
    peak = values[0]
    max_drawdown = 0.0
    for value in values:
        peak = max(peak, value)
        if peak > 0:
            max_drawdown = min(max_drawdown, (value / peak - 1.0) * 100)
    returns = [(values[index] / values[index - 1] - 1.0) * 100
               for index in range(1, len(values)) if values[index - 1] > 0]
    if len(returns) < 2:
        volatility = None
    else:
        mean = sum(returns) / len(returns)
        variance = sum((value - mean) ** 2 for value in returns) / len(returns)
        volatility = math.sqrt(variance)
    return {"max_drawdown_pct": round(max_drawdown, 2),
            "volatility_pct": round(volatility, 2) if volatility is not None else None}


def _etf_percentile_score(value, values, higher_is_better=True):
    """同類別橫截面百分位，單一商品給中性 50 分，不製造虛假優勢。"""
    valid = []
    for raw in values or []:
        try:
            number = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            valid.append(number)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not valid or not math.isfinite(number):
        return None
    if len(valid) == 1 or max(valid) == min(valid):
        return 50.0
    better = sum(1 for candidate in valid if candidate < number)
    equal = sum(1 for candidate in valid if candidate == number)
    percentile = (better + 0.5 * equal) / len(valid)
    if not higher_is_better:
        percentile = 1.0 - percentile
    return round(max(0.0, min(100.0, percentile * 100)), 1)


def _apply_etf_period_scores(rows, required_days):
    """在單一類別／期間內依類別專屬權重計算 100 分；名次以分數，另保留報酬名次。"""
    if not rows:
        return
    category = str(rows[0].get("category") or "")
    weights = ETF_CATEGORY_SCORE_WEIGHTS.get(category, ETF_CATEGORY_SCORE_WEIGHTS["主題型"])
    excess_values = [item.get("excess_pct") for item in rows]
    return_values = [item.get("return_pct") for item in rows]
    # 配息排名仍只採「年化窗口」；綜合評分的配息因子更嚴格，
    # 只採近四次官方紀錄的穩定性調整值；不足四次不給配息因子分數，
    # 不把單次高配息直接當成下一期可持續收益。
    dividend_values = [item.get("distribution_score_yield_pct") for item in rows]
    drawdown_values = [item.get("max_drawdown_pct") for item in rows]
    volatility_values = [item.get("volatility_pct") for item in rows]
    for item in rows:
        score_values = {
            "同期超額報酬": _etf_percentile_score(item.get("excess_pct"), excess_values, True),
            "絕對價格報酬": _etf_percentile_score(item.get("return_pct"), return_values, True),
            "配息殖利率": _etf_percentile_score(
                item.get("distribution_score_yield_pct"), dividend_values, True),
            "回撤控制": _etf_percentile_score(item.get("max_drawdown_pct"), drawdown_values, True),
            "波動控制": _etf_percentile_score(item.get("volatility_pct"), volatility_values, False),
        }
        components = {}
        for label, weight in weights.items():
            if label == "資料完整度":
                components[label] = 10.0 if item.get("observations", 0) >= required_days else 0.0
            else:
                # 配息資料未知時不當成 0%：該項只是不給分，並在畫面明示資料待確認。
                raw_score = score_values.get(label)
                components[label] = round((raw_score or 0.0) * float(weight) / 100.0, 1)
        item["score"] = round(sum(components.values()), 1)
        item["score_breakdown"] = components

    return_ranked = sorted(rows, key=lambda item: (item.get("return_pct", -999999), item.get("code", "")), reverse=True)
    for rank, item in enumerate(return_ranked, 1):
        item["return_rank"] = rank
    dividend_ranked = sorted(
        [item for item in rows if item.get("distribution_annualized_yield_pct") is not None],
        key=lambda item: (item.get("distribution_annualized_yield_pct", -999999), item.get("code", "")),
        reverse=True)
    for rank, item in enumerate(dividend_ranked, 1):
        item["distribution_rank"] = rank
    rows.sort(key=lambda item: (item.get("score", -999999), item.get("return_pct", -999999), item.get("code", "")), reverse=True)
    for rank, item in enumerate(rows, 1):
        item["rank"] = rank


def _etf_watchlist_advice(score):
    """將 ETF 已計算出的事實欄位整理成簡短判讀，不做價格預測。"""
    row = score.get("etf_selected") or {}
    if not row:
        return "⏳ ETF 同類排名紀錄尚未建立，暫不把資料不足誤標成低分"
    notes = []
    excess = row.get("excess_pct")
    if excess is not None:
        try:
            excess = float(excess)
            if excess >= 3:
                notes.append(f"同期超額報酬 {excess:+.2f} 個百分點")
            elif excess <= -3:
                notes.append(f"同期落後大盤 {abs(excess):.2f} 個百分點")
            else:
                notes.append(f"同期超額報酬 {excess:+.2f} 個百分點，與大盤接近")
        except (TypeError, ValueError):
            pass
    drawdown = row.get("max_drawdown_pct")
    if drawdown is not None:
        try:
            if float(drawdown) <= -20:
                notes.append(f"觀測期間最大回撤 {float(drawdown):+.2f}%，波動需留意")
            else:
                notes.append(f"觀測期間最大回撤 {float(drawdown):+.2f}%")
        except (TypeError, ValueError):
            pass
    distribution_status = row.get("distribution_status")
    yield_pct = row.get("distribution_annualized_yield_pct")
    if distribution_status == "verified" and yield_pct is not None:
        notes.append(f"官方近12月年化參考殖利率 {float(yield_pct):.2f}%")
    elif distribution_status == "partial":
        notes.append("官方配息紀錄未滿約12個月，暫不年化")
    elif distribution_status == "non_distributing":
        notes.append("不分配／累積型，現金殖利率不適用")
    return "；".join(notes) if notes else "目前可取得 ETF 指標沒有明顯方向，持續觀察"


def _format_etf_watchlist_lines(code, score, score_change=None,
                                watchlist_status="※ 已在自選清單"):
    """ETF 自選健檢的 LINE 版面；與個股格式分開，缺值不補零。"""
    row = score.get("etf_selected") or {}
    name = score.get("name") or code
    category = score.get("etf_category") or "待分類"
    period = "長期" if score.get("etf_period") == "long" else "短期" if score.get("etf_period") == "short" else "待排名"
    lines = [f"📦 {code} {name}", f"{category} ETF｜ETF 專用健檢（{period}）", "─" * 14]
    quote = score.get("stock") or {}
    close, pct = quote.get("close"), quote.get("pct")
    if close is not None and pct is not None:
        lines.append(f"💰 最新價格 {float(close):,.2f}（{float(pct):+.2f}%）")
    elif close is not None:
        lines.append(f"💰 最新價格 {float(close):,.2f}（漲跌資料待確認）")
    else:
        lines.append("💰 最新價格待確認")

    total = score.get("total")
    if total is None:
        lines.append("🟡 ETF 綜合評分：待建立同類排名（不是低分）")
    else:
        flag = "🟢" if total >= 70 else ("🟡" if total >= 45 else "🔴")
        lines.append(f"{flag} ETF 綜合評分：{int(total)}／100")
        breakdown = (row.get("score_breakdown") or {})
        metric_available = {
            "同期超額報酬": row.get("excess_pct") is not None,
            "絕對價格報酬": row.get("return_pct") is not None,
            "配息殖利率": row.get("distribution_annualized_yield_pct") is not None,
            "回撤控制": row.get("max_drawdown_pct") is not None,
            "波動控制": row.get("volatility_pct") is not None,
            "資料完整度": row.get("observations") is not None,
        }
        parts = []
        for label in ("同期超額報酬", "絕對價格報酬", "配息殖利率", "回撤控制", "波動控制", "資料完整度"):
            if label not in breakdown:
                continue
            if not metric_available.get(label):
                parts.append(f"{label}待確認")
                continue
            try:
                parts.append(f"{label}{float(breakdown[label]):.1f}")
            except (TypeError, ValueError):
                parts.append(f"{label}待確認")
        if parts:
            lines.append("　分項貢獻　" + "　".join(parts))
    performance = _etf_performance_comparison(row)
    lines += ["", "【績效對照】", "價格報酬不含配息",
              f"ETF 價格報酬：{performance['return_text']}",
              f"同期大盤：{performance['market_text']}",
              f"超額報酬：{performance['excess_text']}（{performance['verdict_text']}）"]
    distribution_status = row.get("distribution_status")
    yield_pct = row.get("distribution_annualized_yield_pct")
    if distribution_status == "verified" and yield_pct is not None:
        lines.append(f"💰 年化參考殖利率 {float(yield_pct):.2f}%")
    elif distribution_status == "partial":
        observed = row.get("distribution_observed_yield_pct")
        observed_text = f"；觀察期率 {float(observed):.2f}%" if observed is not None else ""
        lines.append(f"💰 配息年化待確認{observed_text}（官方資料未滿約12個月）")
    elif distribution_status == "non_distributing":
        lines.append("💰 殖利率不適用（不分配／累積型）")
    else:
        lines.append("💰 年化參考殖利率待確認")
    lines.append(_format_recent_distribution_records(
        row.get("distribution_recent_records") or []))
    if row.get("distribution_stability_status") == "verified_four_records" and row.get("distribution_score_yield_pct") is not None:
        lines.append(f"評分用穩定殖利率 {float(row['distribution_score_yield_pct']):.2f}%（近4次中位數／平均值調整）")
    elif distribution_status != "non_distributing":
        lines.append("評分用穩定殖利率待近4次官方配息資料完整")
    if row.get("max_drawdown_pct") is not None or row.get("volatility_pct") is not None:
        dd = (f"最大回撤 {float(row['max_drawdown_pct']):+.2f}%"
              if row.get("max_drawdown_pct") is not None else "最大回撤待確認")
        vol = (f"波動 {float(row['volatility_pct']):.2f}%"
               if row.get("volatility_pct") is not None else "波動待確認")
        lines.append(f"📉 {dd}　{vol}")
    if score_change:
        lines.append(f"分數變化　{score_change}")
    lines += [f"判讀　{_etf_watchlist_advice(score)}"]
    if watchlist_status:
        lines.append(watchlist_status)
    lines.append("※ ETF 不套用個股法人、營收、PE、支撐／壓力評分；配息與報酬採官方／既有價格資料。")
    return lines


def build_etf_product_rankings(force_refresh=False):
    # Warm-up and page-triggered refreshes share admission and single-flight.
    if not _ETF_RANKING_BUILD_LOCK.acquire(blocking=False):
        raise RuntimeError("ETF排名已在建立中，沿用最近完整快照")
    try:
        return _build_etf_product_rankings(force_refresh=force_refresh)
    finally:
        _ETF_RANKING_BUILD_LOCK.release()


def _build_etf_product_rankings(force_refresh=False):
    """建立四類 ETF 的短／長期價格報酬排名與同期大盤對照。"""
    now = time.time()
    with _realtime_cache_lock:
        cached = _etf_product_ranking_cache.get("data")
        if (not force_refresh and cached is not None and
                now - _etf_product_ranking_cache.get("at", 0) < ETF_PRODUCT_RANKING_CACHE_SECONDS):
            return cached
    if not force_refresh:
        shared, _fresh, _source = _load_etf_product_ranking_snapshot()
        if shared:
            return shared

    if not _background_work_memory_safe(reserve_mb=LIGHT_STAGE_RESERVE_MB, label="ETF排名"):
        raise RuntimeError("ETF排名暫緩：保留網站記憶體與上次完整快照")
    catalog = get_etf_catalog_products()
    # 長期榜要 250 個交易日，而一年日線只有約 243 天，一定不夠：
    # 上市夠久的直接抓兩年，其他抓一年，每檔只抓一次。
    market_history = _fetch_taiex_history("2y")
    codes = [code for code, meta in catalog.items()
             if meta.get("category") in ("主動式", "高股息", "市值型", "主題型")]
    cutoff = taiwan_today() - timedelta(days=320)
    long_candidates = []
    for code in codes:
        listing = _parse_history_date((catalog.get(code) or {}).get("listing_date"))
        if listing and listing <= cutoff:
            long_candidates.append(code)
    quotes = _guarded_history_quotes(long_candidates, "2y", market_suffix=".TW")
    quotes.update(_guarded_history_quotes(
        [code for code in codes if code not in quotes], "1y", market_suffix=".TW"))
    period_rows = {key: {"active": [], "dividend": [], "market": [], "theme": []}
                   for key in ETF_PRODUCT_RANKING_PERIODS}
    category_key = {"主動式": "active", "高股息": "dividend",
                    "市值型": "market", "主題型": "theme"}

    for code, meta in catalog.items():
        category = meta.get("category")
        key = category_key.get(category)
        if not key:
            continue
        history = _history_from_quote(quotes.get(code) or {})
        if not history:
            continue
        for period_key, period in ETF_PRODUCT_RANKING_PERIODS.items():
            required = int(period["days"])
            # 短期至少要有完整 40 日、長期至少要有完整 250 日，
            # 不把剛上市商品用較短的歷史硬塞進不同期間排名。
            if len(history) < required:
                continue
            window = history[-required:]
            start_date, start_close = window[0]
            end_date, end_close = window[-1]
            if start_close <= 0:
                continue
            return_pct = (end_close / start_close - 1) * 100
            market_return = _market_return_for_window(
                market_history, start_date, end_date)
            excess = (return_pct - market_return
                       if market_return is not None else None)
            risk_stats = _etf_window_risk_stats(window)
            distribution = _etf_trailing_distribution_metrics(meta, end_date, end_close)
            window_distribution = _etf_distribution_metrics(
                meta, start_date, end_date, start_close)
            distribution_stability = _etf_distribution_stability_metrics(
                meta, end_date, end_close)
            official_metrics = meta.get("official_metrics") or {}
            item = {
                "code": code,
                "name": str(meta.get("name") or code),
                "category": category,
                "asset_size_billion": official_metrics.get("asset_size_billion"),
                "official_close": official_metrics.get("official_close"),
                "ytd_avg_turnover_million": official_metrics.get("ytd_avg_turnover_million"),
                "ytd_volume_shares": official_metrics.get("ytd_volume_shares"),
                "holders": official_metrics.get("holders"),
                "official_metrics_retrieved_date": official_metrics.get("retrieved_date"),
                "return_pct": round(return_pct, 2),
                "market_return_pct": (round(market_return, 2)
                                       if market_return is not None else None),
                "excess_pct": round(excess, 2) if excess is not None else None,
                "max_drawdown_pct": risk_stats.get("max_drawdown_pct"),
                "volatility_pct": risk_stats.get("volatility_pct"),
                "distribution_amount": distribution.get("amount"),
                "distribution_yield_pct": distribution.get("yield_pct"),
                "distribution_annualized_yield_pct": distribution.get("yield_pct"),
                "distribution_observed_yield_pct": distribution.get("observed_yield_pct"),
                "distribution_score_yield_pct": distribution_stability.get("score_yield_pct"),
                "distribution_stability_status": distribution_stability.get("stability_status", "unknown"),
                "distribution_recent_records": distribution_stability.get("recent_records") or [],
                "distribution_recent_count": distribution_stability.get("recent_count", 0),
                "distribution_recent_mean_amount": distribution_stability.get("recent_mean_amount"),
                "distribution_recent_median_amount": distribution_stability.get("recent_median_amount"),
                "distribution_coverage_days": distribution.get("coverage_days", 0),
                "distribution_count": distribution.get("count", 0),
                "distribution_status": distribution.get("status", "unknown"),
                "window_distribution_amount": window_distribution.get("amount"),
                "window_distribution_yield_pct": window_distribution.get("yield_pct"),
                "window_distribution_count": window_distribution.get("count", 0),
                "observations": len(window),
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            }
            item["comment"] = _etf_ranking_comment(
                category,
                "短期" if period_key == "short" else "長期",
                item, market_return)
            period_rows[period_key][key].append(item)

    for period_key, period in ETF_PRODUCT_RANKING_PERIODS.items():
        required_days = int(period.get("days") or 0)
        for key, rows in period_rows[period_key].items():
            _apply_etf_period_scores(rows, required_days)

    market_data_date = market_history[-1][0].isoformat() if market_history else None
    result = {
        "schema_version": ETF_PRODUCT_RANKING_SCHEMA_VERSION,
        "data_date": market_data_date,
        "market_data_date": market_data_date,
        "periods": ETF_PRODUCT_RANKING_PERIODS,
        "categories": period_rows,
        "source": "Yahoo Finance 日收盤序列／TWSE ETF 官方上市清單／TWSE ETF 配息清單",
        "source_note": "價格報酬取 Yahoo 日收盤且不含配息；現金配息取 TWSE 官方已發生且金額有效紀錄。原始近12月參考殖利率＝已發配息加總／期末價格；年化配息排名只採官方紀錄覆蓋滿約 12 個月者，綜合評分的配息因子只採最近四次官方配息的中位數／平均值穩定性調整值，不足四次不給配息因子分數；大盤為同期間台灣加權指數價格報酬。",
    }
    with _realtime_cache_lock:
        _etf_product_ranking_cache.update({"at": time.time(), "data": result})
    try:
        _save_shared_data_snapshot(
            ETF_PRODUCT_RANKING_SNAPSHOT_KEY, result,
            data_date=market_data_date or taiwan_today(),
            source_meta={"source": "ETF product ranking", "schema_version": ETF_PRODUCT_RANKING_SCHEMA_VERSION,
                         "short_days": 40, "long_days": 250,
                         "category_counts": {key: len(period_rows["short"].get(key) or [])
                                             for key in period_rows["short"]}})
    except Exception as exc:
        print(f"⚠️ 保存 ETF 商品排名快照失敗: {exc}")
    return result


def _etf_performance_comparison(row):
    """統一整理 ETF 價格報酬、同期大盤與超額報酬；缺值不補零。"""
    row = row or {}

    def finite_number(value):
        try:
            number = float(value)
            return number if math.isfinite(number) else None
        except (TypeError, ValueError):
            return None

    return_pct = finite_number(row.get("return_pct"))
    market_pct = finite_number(row.get("market_return_pct"))
    excess_pct = finite_number(row.get("excess_pct"))
    result = {
        "return_pct": return_pct,
        "market_return_pct": market_pct,
        "excess_pct": excess_pct,
        "return_text": f"{return_pct:+.2f}%" if return_pct is not None else "待確認",
        "market_text": f"{market_pct:+.2f}%" if market_pct is not None else "待確認",
        "excess_text": (f"{excess_pct:+.2f} 個百分點"
                        if excess_pct is not None else "待確認"),
        "direction": "unknown",
        "verdict_text": "同期大盤或超額報酬待確認",
    }
    if excess_pct is not None:
        if excess_pct > 0:
            result["direction"] = "better"
            result["verdict_text"] = f"勝過同期大盤 {excess_pct:.2f} 個百分點"
        elif excess_pct < 0:
            result["direction"] = "worse"
            result["verdict_text"] = f"落後同期大盤 {abs(excess_pct):.2f} 個百分點"
        else:
            result["direction"] = "same"
            result["verdict_text"] = "與同期大盤相同"
    return result
