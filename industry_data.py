"""證交所／櫃買公開資料的共用連線，以及產業別與產業動能。"""
import requests
import ssl
from concurrent.futures import ThreadPoolExecutor
from db_core import get_db_connection, release_db_connection
from psycopg2.extras import execute_values
from requests.adapters import HTTPAdapter
from stock_quotes import industry_name



def _industry_group(value):
    """持股分組用的短名稱：代碼「24」→「半導體」；已是名稱就去掉「業」，沒有資料寫「未分類」。"""
    text = str(value or "").strip()
    if text.isdigit():
        text = industry_name(text)
    return text.removesuffix("業") or "未分類"

# ── 資料來源涵蓋範圍 ──
# 證交所 OpenAPI 只含「上市」；上櫃與興櫃要另外接櫃買中心（TPEx）。
# 少了這塊，上櫃／興櫃股票會出現「名稱＝代號」「營收無資料」的情況。
TWSE_BASE = "https://openapi.twse.com.tw/v1"

TPEX_BASE = "https://www.tpex.org.tw/openapi/v1"

# 櫃買中心（TPEx）的 SSL 憑證缺少 Subject Key Identifier 擴充欄位，
# 新版 OpenSSL 預設開啟 RFC 5280 嚴格檢查會直接拒絕連線，
# 錯誤訊息是 CERTIFICATE_VERIFY_FAILED: Missing Subject Key Identifier。
# 這裡只關掉「嚴格擴充欄位檢查」，仍然驗證憑證鏈與主機名稱，
# 不使用 verify=False（那會連對方是不是本人都不檢查）。
class _RelaxedStrictAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)

_session = requests.Session()

_session.mount("https://www.tpex.org.tw", _RelaxedStrictAdapter())

_session.headers.update({"User-Agent": "Mozilla/5.0"})


def _get_json(url, timeout=25):
    try:
        return _session.get(url, timeout=timeout).json()
    except Exception as e:
        print(f"❌ 抓取失敗 {url}: {e}")
        return None


def fetch_json_bulk(urls, timeout=25, workers=6):
    """
    並行抓多個 JSON 端點，回傳 {url: 資料 或 None}。
    月營收要打 3 個端點、估值要打 2 個，序列跑等於把各自的 timeout 相加，
    而它們彼此不相依，沒有理由一個等完才發下一個。
    """
    urls = list(dict.fromkeys(u for u in urls if u))
    if not urls:
        return {}
    with ThreadPoolExecutor(max_workers=min(workers, len(urls))) as ex:
        return dict(zip(urls, ex.map(lambda u: _get_json(u, timeout), urls)))


def _pick(row, *names):
    """欄位名稱各來源不一致，依序嘗試；找不到回傳空字串。"""
    for n in names:
        if n in row and row[n] not in (None, ""):
            return str(row[n]).strip()
    return ""


def fetch_and_save_industry():
    """
    抓公司基本資料（名稱＋產業別），涵蓋上市、上櫃、興櫃三個市場。
    產業別幾乎不變，抓一次就夠，之後想更新再打一次端點即可。
    回傳 (筆數, 產業別樣本清單)。
    """
    sources = [
        ("上市", f"{TWSE_BASE}/opendata/t187ap03_L"),
        ("上櫃", f"{TPEX_BASE}/mopsfin_t187ap03_O"),
        ("興櫃", f"{TPEX_BASE}/mopsfin_t187ap03_R"),
    ]

    records, counts = [], {}
    fetched = fetch_json_bulk([u for _m, u in sources])   # 三個市場並行抓
    for market, url in sources:
        rows = fetched.get(url)
        if not rows:
            counts[market] = 0
            continue
        n = 0
        for row in rows:
            # 欄位名稱各市場不同：證交所用中文，櫃買中心用英文。
            # 產業別在上櫃／興櫃叫 SecuritiesIndustryCode，
            # 漏掉它會讓 1,200 多檔上櫃興櫃股票沒有產業別，
            # 進而完全不出現在依類股分組的選股結果裡。
            code = _pick(row, "公司代號", "SecuritiesCompanyCode", "Code")
            name = _pick(row, "公司簡稱", "CompanyAbbreviation",
                         "CompanyName", "Name", "公司名稱")
            industry = _pick(row, "產業別", "SecuritiesIndustryCode", "Industry")
            if not code:
                continue
            records.append((code, name, industry.zfill(2) if industry else "", market))
            n += 1
        counts[market] = n
        with_ind = sum(1 for c, _nm, i, m in records if m == market and i)
        print(f"✅ {market}公司基本資料 {n} 筆（有產業別 {with_ind} 筆）")

    if not records:
        return 0, []

    if not records:
        return 0, []

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        execute_values(
            cursor,
            """
            INSERT INTO stock_info (code, name, industry, market)
            VALUES %s
            ON CONFLICT (code) DO UPDATE SET
                name = EXCLUDED.name,
                industry = EXCLUDED.industry,
                market = EXCLUDED.market
            """,
            records,
            page_size=500,
        )
        conn.commit()
        cursor.close()
        print(f"💾 已存入公司基本資料，共 {len(records)} 檔")
    except Exception as e:
        conn.rollback()
        print(f"❌ 寫入公司基本資料失敗: {e}")
        return 0, []
    finally:
        release_db_connection(conn)

    ind_counts = {}
    for _c, _n, i, m in records:
        if i:
            ind_counts[m] = ind_counts.get(m, 0) + 1
    sample = [f"{m}：{c} 檔（有產業別 {ind_counts.get(m, 0)} 檔）"
              for m, c in counts.items()]
    sample += sorted({ind for _, _, ind, _ in records if ind})[:30]
    return len(records), sample


def get_industry_momentum(revenue_data, industry_map):
    """
    用真實資料推導「產業動能」：把全市場月營收依產業別加總，
    算出各產業的累計營收年增率中位數，排出哪些族群整體需求在成長。

    這是用資料反推需求，不是預測。產業營收集體暴衝，通常就代表
    該環節供不應求、產品在漲價——跟研究機構說的「供給緊張」是同一件事，
    差別在這是已發生的驗證，而且每月自動更新，不需人工維護。

    回傳 {產業代碼: {"median": 中位數年增率, "count": 家數, "rank": 名次}}
    """
    buckets = {}
    for code, info in (revenue_data or {}).items():
        ind = industry_map.get(code)
        if not ind:
            continue
        cum = info.get("cum_yoy_pct")
        if cum is None:
            continue
        buckets.setdefault(ind, []).append(cum)

    stats = {}
    for ind, values in buckets.items():
        if len(values) < 3:  # 家數太少的產業，統計值沒有代表性
            continue
        values.sort()
        n = len(values)
        median = values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2
        # 用第75百分位（領先群跑多快），而不是中位數。
        # 大產業動輒六七十家，中位數會被一堆平庸公司拉平，各產業幾乎沒差別；
        # 看領先群才分得出哪個族群真的有一批公司在噴。
        p75 = values[min(n - 1, int(n * 0.75))]
        stats[ind] = {"median": round(median, 1), "p75": round(p75, 1), "count": n}

    for rank, (ind, _s) in enumerate(
        sorted(stats.items(), key=lambda x: x[1]["p75"], reverse=True), start=1
    ):
        stats[ind]["rank"] = rank

    return stats


def save_industry_momentum(stats):
    """
    存下這一期的產業動能排名。營收一個月才更新一期，所以這張表長得很慢，
    但沒有它就只能看到「現在誰最強」，看不到「誰正在變強」——
    後者才是抓題材轉換的依據。
    """
    if not stats:
        return
    rows = [(ind, s.get("p75"), s.get("median"), s.get("rank"), s.get("count"))
            for ind, s in stats.items()]
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        execute_values(
            cursor,
            """
            INSERT INTO industry_momentum_history
                (industry, snapshot_date, p75, median, rank, count)
            VALUES %s
            ON CONFLICT (industry, snapshot_date) DO UPDATE SET
                p75 = EXCLUDED.p75, median = EXCLUDED.median,
                rank = EXCLUDED.rank, count = EXCLUDED.count
            """,
            rows,
            template="(%s, CURRENT_DATE, %s, %s, %s, %s)",
            page_size=200,
        )
        conn.commit()
        cursor.close()
        print(f"💾 已存入產業動能排名，共 {len(rows)} 個產業")
    except Exception as e:
        conn.rollback()
        print(f"❌ 寫入產業動能排名失敗: {e}")
    finally:
        release_db_connection(conn)
