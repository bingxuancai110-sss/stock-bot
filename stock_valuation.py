"""本益比、殖利率、股價淨值比，以及估值評分。"""
import json
import os
import re
import threading
import time
from datetime import date
from industry_data import TPEX_BASE, TWSE_BASE, _pick, fetch_json_bulk
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from tw_calendar import taiwan_now, taiwan_today


# --- 估值資料（TWSE 每日本益比／殖利率／股價淨值比） ---
_valuation_cache = {"date": None, "data": {},
                    "source": "none", "source_date": None}

_VALUATION_FILE_CACHE = "/tmp/stock_bot_valuation_cache.json"

_VALUATION_FILE_CACHE_TTL = 86400

_valuation_file_lock = threading.Lock()

_VALUATION_REFRESH_LOCK = threading.Lock()


def _load_valuation_file_cache(today):
    try:
        with _valuation_file_lock:
            if (not os.path.exists(_VALUATION_FILE_CACHE) or
                    time.time() - os.path.getmtime(_VALUATION_FILE_CACHE) > _VALUATION_FILE_CACHE_TTL):
                return None
            with open(_VALUATION_FILE_CACHE, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            if payload.get("date") != today or not payload.get("data"):
                return None
            return payload["data"]
    except Exception as exc:
        print(f"⚠️ 讀取估值檔案快取失敗: {exc}")
        return None


def _write_valuation_file_cache(today, data):
    temp_path = _VALUATION_FILE_CACHE + f".{os.getpid()}.tmp"
    try:
        with _valuation_file_lock:
            with open(temp_path, "w", encoding="utf-8") as fh:
                json.dump({"date": today, "data": data}, fh,
                          ensure_ascii=False, separators=(",", ":"))
            os.replace(temp_path, _VALUATION_FILE_CACHE)
    except Exception as exc:
        print(f"⚠️ 寫入估值檔案快取失敗: {exc}")
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass


def _valuation_source_day(*tables):
    """官方估值檔的資料日（民國年 1151221）；上市、上櫃不同天時取較早的那天。"""
    days = []
    for rows in tables:
        raw = str((rows[0] if rows else {}).get("Date") or "")
        if re.fullmatch(r"\d{7}", raw):
            days.append(date(int(raw[:3]) + 1911, int(raw[3:5]), int(raw[5:])))
    return min(days) if days else None


def fetch_valuation():
    """
    抓全市場本益比、殖利率、股價淨值比。一天快取一次。
    注意：TWSE 的本益比是用「近四季已申報財報」算的歷史本益比，
    不是分析師預估的未來本益比，看的時候要記得這點。
    """
    today = taiwan_now().strftime("%Y%m%d")
    if _valuation_cache["date"] == today and _valuation_cache["data"]:
        return _valuation_cache["data"]

    file_data = _load_valuation_file_cache(today)
    if file_data:
        _valuation_cache["date"] = today
        _valuation_cache["data"] = file_data
        _valuation_cache["source"] = "file"
        _valuation_cache["source_date"] = today
        print("⚡ 估值改讀同日檔案快照，共 %s 筆" % len(file_data))
        return file_data

    shared = _load_shared_data_snapshot("valuation")
    shared_data = (shared.get("payload") if shared else None) or {}
    if isinstance(shared_data, dict) and shared_data:
        _valuation_cache["date"] = today
        _valuation_cache["data"] = shared_data
        _valuation_cache["source"] = "shared"
        _valuation_cache["source_date"] = shared.get("data_date")
        print("⚡ 估值改讀 Supabase 快照（來源日 %s），共 %s 筆" %
              (shared.get("data_date") or "未標日期", len(shared_data)))
        return shared_data

    def to_float(v):
        try:
            f = float(str(v).replace(",", "").strip())
            return f if f > 0 else None
        except (ValueError, TypeError):
            return None

    result = {}
    # 上市與上櫃兩個端點並行抓，不必等第一個回來才發第二個
    twse_url = f"{TWSE_BASE}/exchangeReport/BWIBBU_ALL"
    tpex_url = f"{TPEX_BASE}/tpex_mainboard_peratio_analysis"
    fetched = fetch_json_bulk([twse_url, tpex_url])

    # 上市
    for row in fetched.get(twse_url) or []:
        code = _pick(row, "Code")
        if code:
            result[code] = {"pe": to_float(row.get("PEratio")),
                            "pb": to_float(row.get("PBratio")),
                            "yield": to_float(row.get("DividendYield"))}
    # 上櫃（欄位名稱與上市不同，要另外對應）
    for row in fetched.get(tpex_url) or []:
        code = _pick(row, "SecuritiesCompanyCode", "Code")
        if code:
            result[code] = {"pe": to_float(row.get("PriceEarningRatio")),
                            "pb": to_float(row.get("PriceBookRatio")),
                            "yield": to_float(row.get("YieldRatio"))}

    if result:
        _valuation_cache["date"] = today
        _valuation_cache["data"] = result
        _valuation_cache["source"] = "external"
        # 官方檔案標的是哪個交易日就記哪天；盤中與假日抓到的是前一個交易日的資料
        source_day = _valuation_source_day(fetched.get(twse_url), fetched.get(tpex_url)) or taiwan_today()
        _valuation_cache["source_date"] = source_day
        _write_valuation_file_cache(today, result)
        _save_shared_data_snapshot(
            "valuation", result, data_date=source_day,
            source_meta={"source": "TWSE+TPEx", "retrieved_on": today},
        )
        print(f"✅ 估值資料抓取成功，共 {len(result)} 筆（含上櫃）")
    return result


def score_from_valuation(pe, growth_pct):
    """
    估值分數（0-25）。用 PEG 概念：本益比 ÷ 成長率。
    這裡的成長率用「累計營收年增率」代替標準PEG的EPS成長率——
    因為免費資料拿不到預估EPS。方向正確，但不是標準PEG。

    重要：PEG 極低（<0.3）通常不是真的便宜，而是景氣循環股從谷底反彈
    造成的失真——營收年增率因去年基期低而暴衝，但本益比用的是過去四季
    獲利，兩者時間軸對不上。循環股最危險的買點恰好就是本益比看起來
    最低的時候，所以這段不給滿分，改為示警。
    回傳 (分數, PEG值或None, 說明)
    """
    if pe is None:
        return 10, None, "無本益比資料（可能虧損或剛上市）"
    if growth_pct is None or growth_pct <= 0:
        if pe <= 12:
            return 14, None, f"本益比 {pe:.1f} 偏低，但缺乏成長性"
        if pe <= 20:
            return 8, None, f"本益比 {pe:.1f}"
        return 3, None, f"本益比 {pe:.1f} 偏高且無成長"

    peg = pe / growth_pct

    # 成長率高到不合常理時，多半是去年基期極低所致，不是本業真的翻倍
    if growth_pct >= 100:
        return 12, peg, (f"本益比 {pe:.1f}，PEG {peg:.2f}\n"
                         f"　　⚠️ 年增 {growth_pct:.0f}% 恐為低基期效應，"
                         f"PEG 失真，需自行查核獲利品質")
    if peg <= 0.3:
        return 15, peg, (f"本益比 {pe:.1f}，PEG {peg:.2f}\n"
                         f"　　⚠️ PEG 異常低，留意是否為景氣循環股高獲利期")
    if peg <= 0.5:
        return 25, peg, f"本益比 {pe:.1f}，PEG {peg:.2f}，明顯低估"
    if peg <= 1.0:
        return 20, peg, f"本益比 {pe:.1f}，PEG {peg:.2f}，估值合理"
    if peg <= 1.5:
        return 13, peg, f"本益比 {pe:.1f}，PEG {peg:.2f}，估值偏高"
    if peg <= 2.5:
        return 6, peg, f"本益比 {pe:.1f}，PEG {peg:.2f}，成長已充分反映"
    return 2, peg, f"本益比 {pe:.1f}，PEG {peg:.2f}，估值昂貴"
