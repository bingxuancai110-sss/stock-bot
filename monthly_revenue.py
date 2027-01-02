"""月營收：抓取、備援、存檔、連續成長月數。"""
import re
import revenue_feed
import threading
import time
from db_core import get_db_connection, release_db_connection
from html.parser import HTMLParser
from industry_data import TPEX_BASE, TWSE_BASE, _pick, _session, fetch_json_bulk
from psycopg2.extras import execute_values
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from tw_calendar import taiwan_today



def save_revenue_history(period, data):
    """
    存下這一期的月營收快照。TWSE 只給最新一期，所以歷史只能這樣一個月一個月累積。
    累積幾期之後就能算「連續成長月數」。
    """
    if not period or not data:
        return
    rows = [
        (code, str(period),
         info.get("yoy_pct"), info.get("cum_yoy_pct"),
         info.get("mom_pct"), info.get("month_revenue"))
        for code, info in data.items()
    ]

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        execute_values(
            cursor,
            """
            INSERT INTO revenue_history
                (code, period, yoy_pct, cum_yoy_pct, mom_pct, month_revenue)
            VALUES %s
            ON CONFLICT (code, period) DO UPDATE SET
                yoy_pct = EXCLUDED.yoy_pct,
                cum_yoy_pct = EXCLUDED.cum_yoy_pct,
                mom_pct = EXCLUDED.mom_pct,
                month_revenue = EXCLUDED.month_revenue
            """,
            rows,
            page_size=500,
        )
        conn.commit()
        cursor.close()
        print(f"💾 已存入月營收快照（{period}），共 {len(rows)} 檔")
    except Exception as e:
        conn.rollback()
        print(f"❌ 寫入月營收快照失敗（{period}）: {e}")
    finally:
        release_db_connection(conn)


def get_revenue_growth_months(codes, max_months=12):
    """
    算「單月營收年增率連續為正的月數」。需要資料庫累積多期才有意義，
    現在只有一期，所有股票都會是 0 或 1，屬預期行為。
    """
    codes = [str(c).strip() for c in codes]
    if not codes:
        return {}

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT code, period, yoy_pct FROM revenue_history
            WHERE code = ANY(%s)
            ORDER BY code, period DESC
            """,
            (codes,),
        )
        rows = cursor.fetchall()
        cursor.close()
    except Exception as e:
        print(f"❌ 查詢營收連續成長失敗: {e}")
        return {}
    finally:
        release_db_connection(conn)

    series = {}
    for code, _period, yoy in rows:
        series.setdefault(code, []).append(yoy)

    result = {}
    for code in codes:
        streak = 0
        for yoy in series.get(code, [])[:max_months]:
            if yoy is not None and yoy > 0:
                streak += 1
            else:
                break
        result[code] = streak
    return result

# --- 月營收（TWSE OpenAPI t187ap05_L，全上市公司；TPEx 補上櫃／興櫃） ---
_revenue_cache = {"period": None, "data": {}, "checked_at": 0,
                  "source": "none", "source_date": None}

_REVENUE_REFRESH_LOCK = threading.Lock()

REVENUE_CACHE_CHECK_SECONDS = 600

REVENUE_COMPLETE = 0.8      # 新月份公布到上個月家數的這個比例 (上市加上櫃約 84%)，全站才換成新月份


def _normalize_revenue_period(raw):
    """把月營收的民國年月轉成可比較的 YYYYMM 整數。

    官方常見格式是 11508；也容忍 115/08、115-08、202608 等格式。
    回傳 None 表示資料年月欄位異常，絕不把異常值當成有效月份。
    """
    t = str(raw or "").strip().replace("/", "").replace("-", "")
    if len(t) == 5 and t.isdigit():
        y, m = int(t[:3]), int(t[3:])
        if 1 <= m <= 12:
            return (y + 1911) * 100 + m
    if len(t) == 6 and t.isdigit():
        y, m = int(t[:4]), int(t[4:])
        if 2000 <= y <= 2100 and 1 <= m <= 12:
            return y * 100 + m
    return None


def _revenue_period_label(period):
    key = _normalize_revenue_period(period)
    return f"{key // 100:04d}-{key % 100:02d}" if key else str(period or "")


def _load_latest_revenue_history():
    """讀取資料庫裡最新一個「已經公布得差不多」的月份；月初只有幾家公布的新月份先不用。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT r.code, r.period, r.yoy_pct, r.cum_yoy_pct,
                   r.mom_pct, r.month_revenue
            FROM revenue_history r
            JOIN (
                SELECT MAX(period) FILTER (WHERE n >= %s * most) AS latest_period
                FROM (SELECT period, n, MAX(n) OVER () AS most
                      FROM (SELECT period, COUNT(*) AS n FROM revenue_history
                            GROUP BY period ORDER BY period DESC LIMIT 4) recent) counted
            ) p ON r.period = p.latest_period
            ORDER BY r.code
        """, (REVENUE_COMPLETE,))
        rows = cursor.fetchall()
        cursor.close()
    except Exception as exc:
        print(f"⚠️ 讀取最新月營收歷史快照失敗: {exc}")
        return {}, None
    finally:
        release_db_connection(conn)

    if not rows:
        return {}, None
    period = str(rows[0][1]) if rows[0][1] is not None else None
    data = {
        row[0]: {
            "yoy_pct": row[2],
            "cum_yoy_pct": row[3],
            "mom_pct": row[4],
            "month_revenue": row[5],
        }
        for row in rows
    }
    return data, period


class _RevenueHTMLTableParser(HTMLParser):
    """輕量解析 MOPS 月營收歷史 HTML；不依賴 pandas/lxml。"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self._row = None
        self._cell = None
        self._in_cell = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
            self._in_cell = True

    def handle_data(self, data):
        if self._in_cell and self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("td", "th") and self._in_cell and self._row is not None:
            text = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._row.append(text)
            self._cell = None
            self._in_cell = False
        elif tag == "tr" and self._row is not None:
            if any(str(x).strip() for x in self._row):
                self.rows.append(self._row)
            self._row = None


def _parse_mops_revenue_html(text, target_period):
    from revenue_parser import parse_html
    return parse_html(text)


def _parse_mops_revenue_csv(raw, target_period, target_code=None):
    from revenue_parser import parse_csv
    return parse_csv(raw, target_code)


def _fetch_mops_revenue_csv(target_key, target_code=None, market=None):
    """優先使用 MOPS 官方靜態 CSV。比 HTML 快很多，且單一股票可找到後立即停止。"""
    key = _normalize_revenue_period(target_key)
    if not key:
        return {}, None
    roc_year = key // 100 - 1911
    month = key % 100
    period_text = f"{roc_year:03d}{month:02d}"

    market_text = str(market or "").strip().lower()
    if market_text in ("上櫃", "上柜", "tpex", "otc", "two"):
        markets = [("上櫃", "otc")]
    elif market_text in ("上市", "twse", "sii", "tse", "tse.tw"):
        markets = [("上市", "sii")]
    elif market_text in ("興櫃", "rotc", "emerging"):
        markets = [("興櫃", "rotc")]
    else:
        markets = [("上市", "sii"), ("上櫃", "otc"), ("興櫃", "rotc")]

    combined = {}
    for label, market_path in markets:
        try:
            raw = revenue_feed.download(str(key), market_path, _session, timeout=10)
            data = _parse_mops_revenue_csv(raw, key, target_code=target_code)
        except Exception as exc:
            print(f"⚠️ MOPS CSV {label} {period_text} 失敗: {type(exc).__name__}")
            continue
        if data:
            print(f"⚡ MOPS CSV 月營收成功（{period_text}/{label}），{('單股 '+str(target_code)) if target_code else str(len(data))+' 檔'}")
            combined.update(data)
            if target_code:
                break
    return (combined, period_text) if combined else ({}, None)


def _fetch_mops_revenue_fallback(target_key, target_code=None, market=None):
    """官方月營收歷史 fallback：先走快速 CSV，失敗才退回 HTML。"""
    fast, fast_period = _fetch_mops_revenue_csv(target_key, target_code=target_code, market=market)
    if fast:
        return fast, fast_period

    key = _normalize_revenue_period(target_key)
    if not key:
        return {}, None
    roc_year = key // 100 - 1911
    month = key % 100
    period_text = f"{roc_year:03d}{month:02d}"
    market_text = str(market or "").strip().lower()
    if market_text in ("上櫃", "上柜", "tpex", "otc", "two"):
        endpoints = [("上櫃", f"https://mopsov.twse.com.tw/nas/t21/otc/t21sc03_{roc_year}_{month}_0.html")]
    elif market_text in ("上市", "twse", "sii", "tse", "tse.tw"):
        endpoints = [("上市", f"https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_{roc_year}_{month}_0.html")]
    elif market_text in ("興櫃", "rotc", "emerging"):
        endpoints = [("興櫃", f"https://mopsov.twse.com.tw/nas/t21/rotc/t21sc03_{roc_year}_{month}_0.html")]
    else:
        endpoints = [
            ("上市", f"https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_{roc_year}_{month}_0.html"),
            ("上櫃", f"https://mopsov.twse.com.tw/nas/t21/otc/t21sc03_{roc_year}_{month}_0.html"),
            ("興櫃", f"https://mopsov.twse.com.tw/nas/t21/rotc/t21sc03_{roc_year}_{month}_0.html"),
        ]
    combined = {}
    for label, url in endpoints:
        try:
            r = _session.get(url, timeout=10, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36",
                "Referer": "https://mops.twse.com.tw/",
            })
            r.raise_for_status()
            raw = r.content
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = raw.decode("cp950", errors="replace")
            data = _parse_mops_revenue_html(text, key)
            if target_code:
                data = {k: v for k, v in data.items() if k.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == str(target_code).rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}
            combined.update(data)
            if target_code and combined:
                break
        except Exception as exc:
            print(f"⚠️ MOPS HTML {label} {period_text} fallback 失敗: {exc}")
    if combined:
        print(f"🛟 MOPS HTML 月營收 fallback 成功（{period_text}），共 {len(combined)} 檔")
        return combined, period_text
    return {}, None


def _fill_missing_revenue(data, period, saved, saved_period):
    """官方三個來源偶爾會有一個逾時；少掉的公司用資料庫裡同一個月份的補上。"""
    key = _normalize_revenue_period(period)
    if not key or key != _normalize_revenue_period(saved_period):
        return data
    return {**saved, **data}


def _load_shared_monthly_revenue():
    """共享快照裡的月營收：(資料, 月份, 資料日)；沒有則 ({}, None, None)。"""
    shared = _load_shared_data_snapshot("monthly_revenue") or {}
    data, meta = shared.get("payload") or {}, shared.get("source_meta") or {}
    period = meta.get("period")
    if not (isinstance(data, dict) and data and period):
        return {}, None, None
    if not meta.get("complete"):  # 舊快照可能少了整個市場，或月初只有幾家
        history, history_period = _load_latest_revenue_history()
        filled = _fill_missing_revenue(data, period, history, history_period)
        if filled is data and len(data) < REVENUE_COMPLETE * len(history):
            return history, str(history_period), None
        data = filled
    return data, str(period), shared.get("data_date")


def fetch_monthly_revenue(force_refresh=False, homepage=False):
    """抓最新一期月營收，涵蓋上市、上櫃、興櫃。

    重要原則：
    1. 以「所有回傳列中最大的資料年月」判定最新月份，不能拿第一列當月份。
    2. 每月 1～15 日是新月份公布高峰，這段期間即使有舊快照也必須重新問官方。
    3. warmup 會用 force_refresh=True，避免 Render worker 的記憶體快取
       把「尚未公告的新月份」誤當成已公告。
    4. 若官方端點暫時失敗，保留舊資料；但不把舊資料的月份偽裝成新月份。
    """
    now = time.time()
    today = taiwan_today()
    release_window = today.day <= 15

    # 公布期以外數字不會變，每天由 warmup 更新一次就夠，不要讓開頁的人等官方來源。
    fresh_seconds = REVENUE_CACHE_CHECK_SECONDS if release_window else 86400
    if (not force_refresh and _revenue_cache["data"] and
            now - _revenue_cache.get("checked_at", 0) < fresh_seconds):
        return _revenue_cache["data"]

    # 首頁同步渲染不能等待官方月營收 API。
    # 首頁只讀既有共享快照／歷史快照；官方最新月份由 warmup／背景流程更新。
    if homepage:
        shared_data, shared_period, shared_date = _load_shared_monthly_revenue()
        if shared_data:
            _revenue_cache.update({
                "period": shared_period, "data": shared_data,
                "checked_at": now, "source": "shared",
                "source_date": shared_date,
            })
            print("⚡ 首頁月營收只讀 Supabase 快照（月份 %s），共 %s 筆" %
                  (shared_period, len(shared_data)))
            return shared_data

        history_data, history_period = _load_latest_revenue_history()
        if history_data:
            _revenue_cache.update({
                "period": history_period, "data": history_data,
                "checked_at": now, "source": "history",
                "source_date": None,
            })
            print("⚡ 首頁月營收改讀歷史快照（月份 %s），共 %s 筆" %
                  (history_period or "未知月份", len(history_data)))
            return history_data

        print("⚠️ 首頁沒有可用月營收快照，跳過官方抓取，避免阻塞首頁")
        return {}

    # 非公布期可以使用共享快照；公布期必須先問官方，避免卡在上個月。
    if not force_refresh and not release_window and not _revenue_cache["data"]:
        shared_data, shared_period, shared_date = _load_shared_monthly_revenue()
        if shared_data:
            _revenue_cache.update({
                "period": shared_period, "data": shared_data,
                "checked_at": now, "source": "shared",
                "source_date": shared_date,
            })
            print("⚡ 月營收改讀 Supabase 快照（月份 %s），共 %s 筆" %
                  (shared_period, len(shared_data)))
            return shared_data

    # force_refresh 時不要相信記憶體裡可能殘留的「月份標籤」。
    # 例如舊快取可能寫著 11509，但 9 月其實尚未公告；這時必須以資料庫
    # 真正存在的最新歷史資料（例如 11508）作為 fallback，而不是讓錯誤月份
    # 標籤一路污染後面的累計營收修復／評分。
    fallback_data = {} if force_refresh else (_revenue_cache.get("data") or {})
    fallback_period = None if force_refresh else _revenue_cache.get("period")
    history_data, history_period = _load_latest_revenue_history()
    if history_data:
        if (not fallback_data or force_refresh or
                not _normalize_revenue_period(fallback_period)):
            fallback_data, fallback_period = history_data, history_period
            _revenue_cache["period"] = history_period
            _revenue_cache["data"] = history_data
            _revenue_cache["source"] = "history"
            _revenue_cache["source_date"] = None
            print("🔄 月營收以資料庫最新已公告月份（%s）作為 fallback，繼續檢查官方新月份" %
                  (history_period or "未知月份"))

    _revenue_cache["checked_at"] = now

    def to_float(v):
        try:
            return float(str(v).replace(",", ""))
        except (ValueError, TypeError):
            return None

    sources = [
        f"{TWSE_BASE}/opendata/t187ap05_L",   # 上市
        f"{TPEX_BASE}/mopsfin_t187ap05_O",    # 上櫃
        f"{TPEX_BASE}/t187ap05_R",            # 興櫃
    ]

    fetched = fetch_json_bulk(sources, timeout=20)

    source_rows = {}
    source_periods = {}
    for url in sources:
        rows = fetched.get(url)
        if not isinstance(rows, list) or not rows:
            continue

        # 不再使用 rows[0] 判斷月份；同一批資料若排序改變，舊寫法會 silent failure。
        periods = []
        for row in rows:
            per = _pick(row, "資料年月", "Period")
            key = _normalize_revenue_period(per)
            if key:
                periods.append(key)
        if periods:
            source_rows[url] = rows
            source_periods[url] = max(periods)

    if not source_periods:
        print("⚠️ 月營收官方端點本次沒有有效資料，沿用既有月份 %s" %
              (fallback_period or "未知"))
        return fallback_data

    latest_key = max(source_periods.values())
    latest_period = f"{latest_key // 100 - 1911:03d}{latest_key % 100:02d}"

    # 三個市場必須以同一個資料年月組合；若某市場還停在上月，寧可暫時缺資料，
    # 也不能把 7 月與 8 月混在同一份「最新營收」快照裡。
    result = {}
    included_sources = []
    for url, source_key in source_periods.items():
        if source_key != latest_key:
            print("⚠️ 月營收來源落後，暫不混入：%s=%s（最新=%s）" %
                  (url, _revenue_period_label(source_key), _revenue_period_label(latest_key)))
            continue
        included_sources.append(url)
        for row in source_rows.get(url, []):
            per = _pick(row, "資料年月", "Period")
            if _normalize_revenue_period(per) != latest_key:
                continue
            code = _pick(row, "公司代號", "SecuritiesCompanyCode", "Code")
            if not code:
                continue
            # 官方 OpenAPI 的欄位名稱曾出現不同版本；不能只鎖死單一欄位名。
            # 先做多版本 alias，再從同一列的累計營收／去年累計營收直接計算。
            def _row_value_by_keywords(keys, must_have=(), must_not=()):
                for k, v in row.items():
                    nk = re.sub(r"\s+", "", str(k or ""))
                    if not all(x in nk for x in must_have):
                        continue
                    if any(x in nk for x in must_not):
                        continue
                    if v not in (None, ""):
                        return v
                return ""

            yoy_raw = _pick(
                row,
                "營業收入-去年同月增減(%)",
                "營業收入-去年同月增減百分比",
                "營業收入去年同月增減(%)",
                "去年同月增減(%)",
            )
            cum_raw = _pick(
                row,
                "累計營業收入-前期比較增減(%)",
                "累計營業收入-前期比較增減百分比",
                "累計營業收入前期比較增減(%)",
                "累計營業收入前期比較增減",
                "累計營收-前期比較增減(%)",
                "累計營收前期比較增減(%)",
                "累計營收增減(%)",
            )
            # 最後再用關鍵字掃描，容忍官方欄名的小幅改名。
            if not cum_raw:
                cum_raw = _row_value_by_keywords(
                    row, must_have=("累計",),
                )
                # 上面的寬鬆搜尋可能找到「累計營業收入」金額，不是百分比；
                # 若找到數字過大，改找帶「增減／比較／%」的欄位。
                try:
                    if cum_raw and abs(float(str(cum_raw).replace(",", ""))) > 1000:
                        cum_raw = ""
                except Exception:
                    pass
            if not cum_raw:
                cum_raw = _row_value_by_keywords(
                    row, must_have=("累計",),
                )
                for k, v in row.items():
                    nk = re.sub(r"\s+", "", str(k or ""))
                    if "累計" in nk and any(x in nk for x in ("增減", "比較", "%", "百分")) and v not in (None, ""):
                        cum_raw = v
                        break

            month_raw = _pick(row, "營業收入-當月營收", "當月營收")
            mom_raw = _pick(row, "營業收入-上月比較增減(%)", "營業收入-上月比較增減百分比", "上月比較增減(%)")

            # 若 API 完全沒有累計 YoY，直接用官方同一列的「今年累計」與「去年累計」計算，
            # 絕不把單月 YoY 當成累計 YoY。
            if not cum_raw:
                cur_cum = _row_value_by_keywords(row, must_have=("累計", "營業收入"), must_not=("去年", "前期", "比較", "增減", "%", "百分"))
                prev_cum = _row_value_by_keywords(row, must_have=("累計",), must_not=("增減", "%", "百分"))
                # 優先挑含「去年／前期」的欄位作為去年累計。
                for k, v in row.items():
                    nk = re.sub(r"\s+", "", str(k or ""))
                    if "累計" in nk and ("去年" in nk or "前期" in nk) and "增減" not in nk and "%" not in nk and v not in (None, ""):
                        prev_cum = v
                        break
                try:
                    a = to_float(cur_cum); b = to_float(prev_cum)
                    if a is not None and b not in (None, 0):
                        cum_raw = (a / b - 1.0) * 100.0
                except Exception:
                    pass

            result[code] = {
                "yoy_pct": to_float(yoy_raw),
                "cum_yoy_pct": to_float(cum_raw),
                "mom_pct": to_float(mom_raw),
                "month_revenue": to_float(month_raw),
            }

    if not result or not included_sources:
        print("⚠️ 月營收官方端點本次沒有有效資料，沿用既有月份 %s" %
              (fallback_period or "未知"))
        return fallback_data

    # 8 月營收在 9 月公布期，若官方仍只回 7 月，不可以把它當成新資料。
    # 這裡只拒絕「明顯舊於上一個完整月份」的結果，不自行捏造 8 月數字。
    expected_key = (today.year * 100 + today.month) - 1
    if today.month == 1:
        expected_key = (today.year - 1) * 100 + 12
    if latest_key < expected_key:
        print("⚠️ 月營收官方 OpenAPI 仍停在 %s，預期至少 %s；啟動 MOPS 歷史頁 fallback" %
              (_revenue_period_label(latest_key), _revenue_period_label(expected_key)))
        mops_data, mops_period = _fetch_mops_revenue_fallback(expected_key)
        if mops_data:
            latest_period = mops_period
            result = mops_data
            print("✅ 已使用 MOPS 歷史頁取得 %s 月營收，取代舊的 %s 月快照" %
                  (_revenue_period_label(expected_key), _revenue_period_label(latest_key)))
        else:
            print("⚠️ MOPS 歷史頁也無法取得 %s，保留舊資料，不猜測新月份" %
                  _revenue_period_label(expected_key))
            return fallback_data

    # 月初只有幾家公布：先存起來，全站仍用上個月的完整資料，等公布得差不多再一起換。
    if (_normalize_revenue_period(latest_period) != _normalize_revenue_period(history_period)
            and len(result) < REVENUE_COMPLETE * len(history_data)):
        print("⏳ %s 月營收才公布 %s 家，先沿用 %s（%s 家）" %
              (_revenue_period_label(latest_period), len(result), _revenue_period_label(history_period), len(history_data)))
        save_revenue_history(latest_period, result)
        _revenue_cache.update(period=history_period, data=history_data, source="history", source_date=None)
        return history_data

    fetched_count = len(result)
    result = _fill_missing_revenue(result, latest_period, history_data, history_period)
    if len(result) > fetched_count:
        print("🔄 月營收有 %s 檔這次沒抓到，沿用資料庫同月份的數字" % (len(result) - fetched_count))
    _revenue_cache["period"] = latest_period
    _revenue_cache["data"] = result
    _revenue_cache["source"] = "mops_history" if _normalize_revenue_period(latest_period) != latest_key else "external"
    _revenue_cache["source_date"] = today
    _revenue_cache["checked_at"] = now
    print("✅ 月營收抓取成功（%s；各來源 %s），共 %s 檔" %
          (_revenue_period_label(latest_key),
           ", ".join(_revenue_period_label(v) for v in source_periods.values()),
           len(result)))
    save_revenue_history(latest_period, result)
    _save_shared_data_snapshot(
        "monthly_revenue", result, data_date=today,
        source_meta={"source": "TWSE+TPEx", "period": latest_period, "filled": True, "complete": True},
    )
    return result
