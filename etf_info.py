"""ETF 目錄、配息、績效排名與評分。"""
import html
import re
import requests
import time
from datetime import date, datetime, timedelta
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import STOCK_NAME_MAP, _realtime_cache_lock, get_realtime_stocks_bulk, stock_display_name
from tw_calendar import is_twse_trading_day, taiwan_now, taiwan_today


# ETF 商品屬性只放已由官方產品頁核實的資料；未知 ETF 不猜測配息政策。
# 官方產品頁與證交所 ETF 商品頁已核實的 ETF metadata；未知 ETF 不猜測配息政策。
# 0050、00981A、009816 的資料查閱日：2026-08-23。
ETF_PRODUCT_METADATA = {
    "0050": {
        "name": "元大台灣50",
        "category": "市值型",
        "management_style": "被動式",
        "distribution_policy": "distributing",
        "distribution_frequency": "半年配（依官方公告）",
        "listing_date": "2003-06-30",
        "inception_date": "2003-06-25",
        "benchmark": "FTSE TWSE Taiwan 50 Index（臺灣50指數）",
        "source_urls": [
            "https://www.yuantaetfs.com/product/detail/0050/Basic_information",
        ],
    },
    "00981A": {
        "name": "主動統一台股增長",
        "category": "主動式",
        "management_style": "主動式",
        "distribution_policy": "distributing",
        "distribution_frequency": "季配息（依官方公告）",
        "policy_note": "基金之配息來源可能為收益平準金",
        "listing_date": "2025-05-27",
        "inception_date": "2025-05-15",
        "benchmark": "臺灣證券交易所發行量加權股價報酬指數",
        "source_urls": [
            "https://www.twse.com.tw/zh/ETFortune/etfInfo/00981A",
            "https://www.ezmoney.com.tw/ETF/Fund/Info?fundCode=63YTW",
        ],
    },
    "009816": {
        "name": "凱基台灣TOP50",
        "category": "市值型",
        "management_style": "被動式",
        "distribution_policy": "non_distributing",
        "listing_date": "2026-02-03",
        "inception_date": "2026-01-22",
        "benchmark": "臺灣指數公司特選臺灣TOP50指數",
        "source_urls": [
            "https://www.kgifund.com.tw/Fund/Detail?fundID=J023",
            "https://www.twse.com.tw/zh/ETFortune-institute/etfInfo/009816",
        ],
    },
}

ETF_CATALOG_URL = "https://www.twse.com.tw/rwd/zh/ETF/list"

ETF_CATALOG_CACHE_SECONDS = 86400

_etf_catalog_cache = {"at": 0, "data": None}


def _split_twse_etf_cell(value):
    """拆開證交所 ETF 清單中的 <br> 多商品儲存格，避免多幣別代號錯配。"""
    text = html.unescape(str(value or ""))
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    pieces = []
    for chunk in re.split(r"[\r\n]+", text):
        chunk = re.sub(r"\s+", " ", chunk).strip()
        if chunk:
            pieces.append(chunk)
    return pieces


def _parse_twse_etf_date(value):
    """將 TWSE 上市日期（YYYY.MM.DD／YYYY-MM-DD）轉成 ISO 日期。"""
    match = re.search(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})", str(value or ""))
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
    except ValueError:
        return None


def _etf_catalog_classification(code, name, benchmark, override=None):
    """用透明規則作第一版策略分組；這不是基金公司或證交所的策略認證。"""
    override = override or {}
    verified_category = override.get("category")
    if verified_category in ("主動式", "高股息", "市值型", "主題型"):
        return verified_category, "已核實 ETF metadata 覆寫"

    text = f"{name or ''} {benchmark or ''}"
    # 「主動式」是管理方式，不代表投資標的是股票；債券／固定收益
    # 必須先排到其他，否則 00982D／00983D／00984D 會錯進主動式股票榜。
    fixed_income_terms = (
        "債", "債券", "公司債", "公債", "非投", "高收益債", "投資級債",
        "固定收益", "信用債", "利率債", "收益債"
    )
    blocked_terms = (
        "槓桿", "反向", "正2", "正二", "反1", "反二", "期貨",
        "多資產", "多重資產", "平衡", "貨幣", "原物料", "黃金", "白銀", "石油"
    )
    if any(term in text for term in fixed_income_terms + blocked_terms):
        return "其他", "名稱／標的關鍵字：非第一版四大股票策略"
    if "主動" in text or str(code).upper().endswith("A"):
        return "主動式", "官方名稱／代號尾碼 A 規則候選"
    if any(term in text for term in ("高股息", "高息", "優息", "股利", "收益")):
        return "高股息", "名稱／標的關鍵字規則候選；不代表配息政策"
    if any(term in text for term in ("50", "大型", "龍頭", "市值", "加權", "TOP")):
        return "市值型", "名稱／標的關鍵字規則候選"
    return "主題型", "其餘一般股票型／產業主題規則候選"


def _fallback_etf_catalog():
    """官方清單暫時不可用時，只回傳已核實覆寫，且不把它宣稱成完整商品池。"""
    fallback = {}
    for code, override in ETF_PRODUCT_METADATA.items():
        item = dict(override)
        item.setdefault("source", "已核實 ETF metadata（官方清單暫時不可用）")
        item.setdefault("classification_basis", "已核實 ETF metadata 覆寫")
        fallback[code] = item
    return fallback


def fetch_twse_etf_catalog(force_reload=False):
    """取得 TWSE 官方上市 ETF 清單，按上市日過濾並跨 worker 快取。"""
    now = time.time()
    with _realtime_cache_lock:
        cached = _etf_catalog_cache.get("data")
        if (cached and not force_reload and
                now - _etf_catalog_cache.get("at", 0) < ETF_CATALOG_CACHE_SECONDS):
            return cached

    if not force_reload:
        try:
            shared = _load_shared_data_snapshot(
                "etf_catalog", max_age_seconds=ETF_CATALOG_CACHE_SECONDS)
            payload = (shared.get("payload") if shared else None) or {}
            if isinstance(payload, dict) and payload:
                with _realtime_cache_lock:
                    _etf_catalog_cache.update({"at": now, "data": payload})
                return payload
        except Exception as exc:
            print(f"⚠️ 讀取 ETF 清單共享快照失敗: {exc}")

    try:
        response = requests.get(
            ETF_CATALOG_URL, timeout=15,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        response.raise_for_status()
        raw = response.json()
        fields = raw.get("fields") if isinstance(raw, dict) else None
        rows = raw.get("data") if isinstance(raw, dict) else None
        if not isinstance(fields, list) or not isinstance(rows, list):
            raise ValueError("TWSE ETF 清單格式不完整")
        field_index = {str(field).strip(): index for index, field in enumerate(fields)}
        required = ("上市日期", "證券代號", "證券簡稱", "發行人", "標的指數")
        if any(field not in field_index for field in required):
            raise ValueError("TWSE ETF 清單缺少必要欄位")

        today = taiwan_today()
        catalog = {}
        for row in rows:
            if not isinstance(row, list):
                continue
            def cell(field):
                index = field_index[field]
                return row[index] if index < len(row) else ""

            code_parts = _split_twse_etf_cell(cell("證券代號"))
            date_parts = _split_twse_etf_cell(cell("上市日期"))
            name_parts = _split_twse_etf_cell(cell("證券簡稱"))
            issuer = re.sub(r"\s+", " ", html.unescape(str(cell("發行人") or ""))).strip()
            benchmark = re.sub(r"\s+", " ", html.unescape(str(cell("標的指數") or ""))).strip()
            if not code_parts:
                continue
            for index, raw_code in enumerate(code_parts):
                code_match = re.search(r"(?<!\d)(\d{4,6}[A-Za-z]?)(?!\d)", raw_code)
                if not code_match:
                    continue
                code = code_match.group(1).upper()
                if not code.startswith("00"):
                    continue
                listing_date = _parse_twse_etf_date(
                    date_parts[index] if index < len(date_parts) else (date_parts[0] if date_parts else ""))
                if not listing_date:
                    continue
                try:
                    if date.fromisoformat(listing_date) > today:
                        continue
                except ValueError:
                    continue
                name = (name_parts[index] if index < len(name_parts)
                        else (name_parts[0] if name_parts else code))
                category, basis = _etf_catalog_classification(
                    code, name, benchmark, ETF_PRODUCT_METADATA.get(code))
                catalog[code] = {
                    "name": name,
                    "listing_date": listing_date,
                    "issuer": issuer or "待確認",
                    "benchmark": benchmark or "待確認",
                    "category": category,
                    "asset_class": ("固定收益／債券" if any(term in f"{name} {benchmark}" for term in (
                                        "債", "債券", "非投", "固定收益", "收益債"))
                                    else "股票／股權" if category in ("主動式", "高股息", "市值型", "主題型")
                                    else "其他資產／待確認"),
                    "classification_basis": basis,
                    "distribution_policy": "unknown",
                    "source": "TWSE ETF 上市清單",
                    "source_url": ETF_CATALOG_URL,
                    "catalog_retrieved_date": today.isoformat(),
                }
        if not catalog:
            raise ValueError("TWSE ETF 清單沒有可用商品")

        with _realtime_cache_lock:
            _etf_catalog_cache.update({"at": time.time(), "data": catalog})
        _save_shared_data_snapshot(
            "etf_catalog", catalog, data_date=today,
            source_meta={"source": "TWSE ETF 上市清單", "count": len(catalog),
                         "url": ETF_CATALOG_URL})
        return catalog
    except Exception as exc:
        print(f"⚠️ 抓取 TWSE ETF 上市清單失敗: {exc}")
        fallback = _fallback_etf_catalog()
        with _realtime_cache_lock:
            _etf_catalog_cache.update({"at": time.time(), "data": fallback})
        return fallback


def get_etf_metadata(code, distribution_map=None):
    """合併官方上市清單、核實覆寫與官方已發生配息紀錄。"""
    code = str(code).strip().upper()
    catalog = fetch_twse_etf_catalog()
    meta = dict(catalog.get(code) or {})
    override = dict(ETF_PRODUCT_METADATA.get(code) or {})
    if override:
        meta.update(override)
        meta["classification_basis"] = "已核實 ETF metadata 覆寫"
    meta.setdefault("name", STOCK_NAME_MAP.get(code, code))
    meta.setdefault("category", "待分類")
    meta.setdefault("management_style", "待確認")
    meta.setdefault("distribution_policy", "unknown")
    if meta.get("category") == "主動式" and not override.get("management_style"):
        meta["management_style"] = "主動式"
    # 既有共享 catalog 可能是在固定收益排除規則加入前建立；
    # 每次合併 metadata 時再校正一次，避免舊快取讓債券 ETF 留在主動式股票榜。
    if not override:
        corrected_category, corrected_basis = _etf_catalog_classification(
            code, meta.get("name"), meta.get("benchmark"), {})
        if corrected_category != meta.get("category"):
            meta["category"] = corrected_category
            meta["classification_basis"] = corrected_basis
    if meta.get("category") in ("主動式", "高股息", "市值型", "主題型"):
        meta["asset_class"] = "股票／股權"
    elif any(term in f'{meta.get("name") or ""} {meta.get("benchmark") or ""}'
             for term in ("債", "債券", "非投", "固定收益", "收益債")):
        meta["asset_class"] = "固定收益／債券"
    else:
        meta.setdefault("asset_class", "其他資產／待確認")

    # 官方清單沒有配息金額；以證交所配息頁已發生且金額有效的公告補入。
    # 沒有紀錄不代表不配息，只有明確核實的 override 才能標示不分配。
    if distribution_map is None:
        distribution_map = fetch_twse_etf_distribution_history()
    distribution = (distribution_map or {}).get(code) or {}
    records = distribution.get("records") if isinstance(distribution, dict) else None
    if isinstance(records, list) and records:
        meta["distribution_records"] = records
        meta["distribution_record_count"] = len(records)
        meta["latest_distribution_amount"] = distribution.get("latest_amount")
        meta["latest_distribution_ex_date"] = distribution.get("latest_ex_date")
        meta["distribution_source"] = distribution.get("source") or "TWSE ETF 配息清單"
        meta["distribution_source_url"] = distribution.get("source_url") or ETF_DISTRIBUTION_URL
        if meta.get("distribution_policy") == "unknown":
            meta["distribution_policy"] = "distributing"
    return meta

# 證交所 ETF 配息清單是官方公告資料；只採已發生且有每單位金額的紀錄。
# 未查到紀錄不等於不配息，仍保留 unknown，避免把資料缺口當成 0%。
ETF_DISTRIBUTION_URL = "https://www.twse.com.tw/zh/ETFortune/dividendList"

ETF_DISTRIBUTION_CACHE_SECONDS = 86400

ETF_DISTRIBUTION_SHARED_MAX_AGE = 3 * 86400

ETF_DISTRIBUTION_SNAPSHOT_KEY = "etf_distribution_history"

_etf_distribution_cache = {"at": 0, "data": None}


def _parse_twse_roc_date(value):
    """解析證交所民國日期；也接受西元日期，並拒絕不存在日期。"""
    text = html.unescape(str(value or "")).replace(" ", "")
    match = re.search(r"(?:民國)?(\d{2,3})年(\d{1,2})月(\d{1,2})日", text)
    if match:
        try:
            return date(int(match.group(1)) + 1911, int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    return _parse_twse_etf_date(text)


def _clean_twse_html_cell(value):
    text = html.unescape(str(value or ""))
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_twse_etf_distribution_history(force_reload=False):
    """批次抓證交所官方 ETF 配息清單，按代號保存已發生的現金配息紀錄。"""
    now = time.time()
    with _realtime_cache_lock:
        cached = _etf_distribution_cache.get("data")
        if (cached is not None and not force_reload and
                now - _etf_distribution_cache.get("at", 0) < ETF_DISTRIBUTION_CACHE_SECONDS):
            return cached

    if not force_reload:
        try:
            shared = _load_shared_data_snapshot(
                ETF_DISTRIBUTION_SNAPSHOT_KEY,
                max_age_seconds=ETF_DISTRIBUTION_SHARED_MAX_AGE)
            payload = (shared.get("payload") if shared else None) or {}
            if isinstance(payload, dict) and payload:
                with _realtime_cache_lock:
                    _etf_distribution_cache.update({"at": now, "data": payload})
                return payload
        except Exception as exc:
            print(f"⚠️ 讀取 ETF 配息共享快照失敗: {exc}")

    today = taiwan_today()
    start_year = max(2010, today.year - 3)
    params = {"startDate": str(start_year), "endDate": str(today.year)}
    try:
        response = requests.get(
            ETF_DISTRIBUTION_URL, params=params, timeout=6,
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-TW,zh;q=0.9"})
        response.raise_for_status()
        # TWSE 的 onclick 屬性通常是雙引號包住、內部 document.location
        # 再用單引號包 URL；不能用「排除單引號」的舊 regex，否則整張表會零筆。
        row_html_list = re.findall(
            r"<tr\b[^>]*etfInfo/[^>]*>(.*?)</tr>",
            response.text, flags=re.IGNORECASE | re.DOTALL)
        result = {}
        for row_html in row_html_list:
            cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row_html,
                               flags=re.IGNORECASE | re.DOTALL)
            if len(cells) < 6:
                continue
            code_match = re.search(r"(?<!\d)(\d{4,6}[A-Za-z]?)(?!\d)",
                                   _clean_twse_html_cell(cells[0]))
            if not code_match:
                continue
            code = code_match.group(1).upper()
            if not code.startswith("00"):
                continue
            ex_date = _parse_twse_roc_date(_clean_twse_html_cell(cells[2]))
            if not ex_date or ex_date > today:
                continue
            amount_text = _clean_twse_html_cell(cells[5]).replace(",", "")
            try:
                amount = float(amount_text)
            except (TypeError, ValueError):
                continue
            if amount <= 0:
                continue
            payment_date = _parse_twse_roc_date(_clean_twse_html_cell(cells[4]))
            base_date = _parse_twse_roc_date(_clean_twse_html_cell(cells[3]))
            record = {
                "ex_date": ex_date.isoformat(),
                "base_date": base_date.isoformat() if base_date else None,
                "payment_date": payment_date.isoformat() if payment_date else None,
                "amount": round(amount, 6),
                "source": "TWSE ETF 配息清單",
                "source_url": (f"{ETF_DISTRIBUTION_URL}?stkNo={code}&"
                               f"startDate={start_year}&endDate={today.year}"),
            }
            result.setdefault(code, []).append(record)

        for code, records in result.items():
            records.sort(key=lambda item: item["ex_date"], reverse=True)
            result[code] = {
                "records": records,
                "record_count": len(records),
                "latest_amount": records[0]["amount"],
                "latest_ex_date": records[0]["ex_date"],
                "source": "TWSE ETF 配息清單",
                "source_url": ETF_DISTRIBUTION_URL,
                "retrieved_date": today.isoformat(),
            }
        payload = result
        with _realtime_cache_lock:
            _etf_distribution_cache.update({"at": time.time(), "data": payload})
        _save_shared_data_snapshot(
            ETF_DISTRIBUTION_SNAPSHOT_KEY, payload, data_date=today,
            source_meta={"source": "TWSE ETF 配息清單", "url": ETF_DISTRIBUTION_URL,
                         "recorded_codes": len(payload), "start_year": start_year,
                         "end_year": today.year})
        return payload
    except Exception as exc:
        print(f"⚠️ 抓取 TWSE ETF 配息清單失敗: {exc}")
        with _realtime_cache_lock:
            cached = _etf_distribution_cache.get("data")
        return cached if isinstance(cached, dict) else {}

# ── ETF 商品績效排名 ──
# 商品排名和會員績效排行榜是兩件事：這裡比較 ETF 本身，會員排行榜則比較使用者持股 TWR。
# 先採價格報酬，因為完整配息紀錄尚未對所有上市 ETF 核實；不把價格報酬冒充含息總報酬。
ETF_PRODUCT_RANKING_SNAPSHOT_KEY = "etf_product_rankings"

ETF_PRODUCT_RANKING_CACHE_SECONDS = 900

ETF_PRODUCT_RANKING_SHARED_MAX_AGE = 10 * 86400  # 寧可顯示標了日期的舊排名，也不要整頁沒有名次

ETF_PRODUCT_RANKING_SCHEMA_VERSION = 5

ETF_PRODUCT_RANKING_PERIODS = {
    "short": {"label": "短期（近 40 個交易日，約 2 個月）", "days": 40},
    "long": {"label": "長期（近 250 個交易日，約 1 年）", "days": 250},
}

_etf_product_ranking_cache = {"at": 0, "data": None}


def _parse_history_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text[:10])
    except (TypeError, ValueError):
        return None


def _etf_watchlist_rank_rows(codes):
    """從既有 ETF 商品排名快照取自選 ETF 的短／長期資料，不重掃全市場。"""
    wanted = {str(code).strip().upper() for code in (codes or [])}
    if not wanted:
        return {}, "無自選 ETF"
    try:
        payload, _fresh, source = _load_etf_product_ranking_snapshot()
    except Exception as exc:
        print(f"⚠️ 讀取自選 ETF 排名快照失敗: {exc}")
        return {}, "ETF 排名紀錄待確認"
    categories = (payload or {}).get("categories") if isinstance(payload, dict) else None
    if not isinstance(categories, dict):
        return {}, source or "ETF 排名紀錄待確認"
    found = {code: {} for code in wanted}
    for period_key in ETF_PRODUCT_RANKING_PERIODS:
        period_rows = categories.get(period_key) or {}
        if not isinstance(period_rows, dict):
            continue
        for rows in period_rows.values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("code") or "").strip().upper()
                if code in wanted:
                    found[code][period_key] = dict(row)
    return found, source or "ETF 排名紀錄"


def _etf_component_point(breakdown, labels):
    """把 ETF 排名的事實型分項貢獻轉成快照欄位；完全缺資料仍回 None。"""
    values = []
    for label in labels:
        raw = (breakdown or {}).get(label)
        try:
            values.append(float(raw))
        except (TypeError, ValueError):
            continue
    if not values:
        return None
    return int(round(sum(values)))


def _compute_etf_watchlist_scores(codes, prices=None):
    """ETF 自選健檢：只使用 ETF 商品排名模型，不套用個股法人／營收／PE。"""
    codes = list(dict.fromkeys(str(code).strip().upper() for code in (codes or [])
                               if str(code).strip()))
    if not codes:
        return {}
    rank_map, rank_source = _etf_watchlist_rank_rows(codes)
    try:
        price_map = prices() if prices else get_realtime_stocks_bulk(
            codes, workers=min(12, max(1, len(codes))), rng="3mo", market_suffix=".TW")
    except Exception as exc:
        print(f"⚠️ 取得自選 ETF 行情失敗: {exc}")
        price_map = {}
    try:
        distribution_map = fetch_twse_etf_distribution_history()
    except Exception as exc:
        print(f"⚠️ 取得自選 ETF 配息資料失敗: {exc}")
        distribution_map = {}

    result = {}
    for code in codes:
        periods = rank_map.get(code) or {}
        selected_period = "long" if periods.get("long") else ("short" if periods.get("short") else None)
        selected = periods.get(selected_period) if selected_period else None
        selected = dict(selected) if isinstance(selected, dict) else None
        try:
            meta = get_etf_metadata(code, distribution_map=distribution_map)
        except Exception as exc:
            print(f"⚠️ 讀取自選 ETF metadata 失敗 {code}: {exc}")
            meta = {}
        quote = price_map.get(code)
        category = str((selected or {}).get("category") or meta.get("category") or "待分類")
        name = str(meta.get("name") or (selected or {}).get("name") or
                    stock_display_name(code, fallback=code))
        breakdown = (selected or {}).get("score_breakdown") or {}
        total_raw = (selected or {}).get("score") if selected else None
        try:
            total = int(round(float(total_raw))) if total_raw is not None else None
        except (TypeError, ValueError):
            total = None
        result[code] = {
            "code": code,
            "name": name,
            "asset_type": "etf",
            "stock": quote or {"close": None, "pct": None},
            "total": total,
            # 舊 watchlist_scores schema 的四個欄位改存 ETF 分項貢獻，
            # 顯示與變化說明會依 asset_type 使用 ETF 名稱，不再誤稱法人／營收。
            "chip": _etf_component_point(breakdown, ["同期超額報酬"]),
            "position": _etf_component_point(breakdown, ["絕對價格報酬"]),
            "revenue": _etf_component_point(breakdown, ["配息殖利率"]),
            "valuation": _etf_component_point(
                breakdown, ["回撤控制", "波動控制", "資料完整度"]),
            "cum_lots": None, "buy_days": None, "streak": None,
            "cum_yoy": None, "pe": None,
            "etf_category": category,
            "etf_period": selected_period,
            "etf_selected": selected,
            "etf_periods": periods,
            "etf_score_status": ("ranked" if selected else "pending"),
            "etf_rank_source": rank_source,
            "etf_data_date": ((selected or {}).get("end_date") or
                              (selected or {}).get("data_date")),
        }
    return result


def _etf_ranking_snapshot_is_current(payload):
    if not isinstance(payload, dict):
        return False
    if int(payload.get("schema_version") or 0) < ETF_PRODUCT_RANKING_SCHEMA_VERSION:
        return False
    data_date = _parse_history_date(payload.get("market_data_date") or payload.get("data_date"))
    now = taiwan_now()
    today = now.date()
    if not data_date or data_date > today:
        return False
    # 收盤前沿用上一個交易日的排名就是最新；15:00 後才需要當天的。
    expected = today if now.hour >= 15 else today - timedelta(days=1)
    while not is_twse_trading_day(expected):
        expected -= timedelta(days=1)
    return data_date >= expected


def _load_etf_product_ranking_snapshot():
    now = time.time()
    with _realtime_cache_lock:
        cached = _etf_product_ranking_cache.get("data")
        if cached is not None and now - _etf_product_ranking_cache.get("at", 0) < ETF_PRODUCT_RANKING_CACHE_SECONDS:
            return cached, _etf_ranking_snapshot_is_current(cached), "記憶體快取"
    try:
        shared = _load_shared_data_snapshot(
            ETF_PRODUCT_RANKING_SNAPSHOT_KEY,
            max_age_seconds=ETF_PRODUCT_RANKING_SHARED_MAX_AGE)
        payload = (shared.get("payload") if shared else None) or {}
        if (isinstance(payload, dict) and isinstance(payload.get("categories"), dict)
                and int(payload.get("schema_version") or 0) >= ETF_PRODUCT_RANKING_SCHEMA_VERSION):
            with _realtime_cache_lock:
                _etf_product_ranking_cache.update({"at": now, "data": payload})
            return payload, _etf_ranking_snapshot_is_current(payload), "共享資料"
        if isinstance(payload, dict) and payload:
            return None, False, "舊版排名紀錄"
    except Exception as exc:
        print(f"⚠️ 讀取 ETF 商品排名快照失敗: {exc}")
    return None, False, "尚未建立資料"
