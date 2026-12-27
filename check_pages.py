"""管理員檢查頁：資料來源、營收、法人、回測。"""
import datetime as _bt_dt
import os
import re
import requests
import resource
import secrets
import time
from cum_revenue_repair import _repair_missing_cumulative_revenue
from datetime import datetime, timedelta, timezone
from db_core import DB_POOL_MAX, connection_pool, get_db_connection, release_db_connection
from flask import abort, jsonify, make_response, request
from futures_snapshot import _taiex_reduction_connect
from home_page import _db_diag_set
from industry_data import TPEX_BASE, TWSE_BASE, _get_json, _session, fetch_and_save_industry
from institutional_flows import (
    _fetch_t86_for_date, get_cumulative_net_buy, get_history_days_count, save_t86_history,
)
from monthly_revenue import (
    _fetch_mops_revenue_fallback, _normalize_revenue_period, _revenue_cache, fetch_monthly_revenue,
)
from page_shell import plain_text_page, respond_page
from positions_store import get_positions, merge_positions
from review_store import _workbench_json_response
from shared_snapshots import (
    _SHARED_SNAPSHOT_MEMORY_CACHE, _SHARED_SNAPSHOT_MEMORY_LOCK, _load_shared_data_snapshot,
)
from stock_quotes import (
    REALTIME_CACHE_SECONDS, _realtime_cache, _realtime_cache_lock, _realtime_cache_period,
    get_industry_map, get_market_map, get_name_map, get_realtime_stocks_bulk, industry_name,
    normalize_code,
)
from stock_scores import calc_turnover_billion, score_from_cum_revenue_growth, stock_category
from stock_valuation import score_from_valuation
from tw_calendar import _is_taiwan_intraday_window, _taiwan_post_close, taiwan_now, taiwan_today
from user_accounts import is_admin
from watchlist_scores import _compute_stock_watchlist_scores
from web_app import app, web_login_required



@app.route("/web/admin/revenue-debug")
@web_login_required
def web_admin_revenue_debug(uid):
    """ADMIN ONLY：追蹤單一股票累計營收 YoY 從來源到五大因子的完整資料鏈。"""
    if not is_admin(uid):
        return make_response("Forbidden", 403)
    code = normalize_code(request.args.get("code") or "2308")
    if not re.fullmatch(r"\d{4,6}[A-Za-z]?", code or ""):
        return _workbench_json_response({"ok": False, "error": "股票代號格式錯誤"}, 400)

    trace = []
    out = {"ok": True, "code": code, "checked_at": datetime.now().isoformat()}
    try:
        raw = fetch_monthly_revenue() or {}
        out["cache"] = {"period": _revenue_cache.get("period"), "source": _revenue_cache.get("source"), "updated_at": str(_revenue_cache.get("updated_at")), "code_present": code in raw}
        out["fetch_monthly_revenue"] = raw.get(code) or next((v for k,v in raw.items() if str(k).strip()==code), None)
        try:
            market_map = get_market_map() or {}
            out["market"] = market_map.get(code)
        except Exception as exc:
            out["market_error"] = f"{type(exc).__name__}: {exc}"

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT code, period, month_revenue, cum_yoy_pct FROM revenue_history WHERE code=%s ORDER BY period DESC LIMIT 24", (code,))
            rows = cur.fetchall()
            out["db_history"] = [{"code":r[0],"period":r[1],"month_revenue":r[2],"cum_yoy_pct":r[3]} for r in rows]
            cur.close()
        finally:
            release_db_connection(conn)

        latest_key = _normalize_revenue_period(_revenue_cache.get("period"))
        if latest_key:
            try:
                market = out.get("market")
                fetched, fetched_period = _fetch_mops_revenue_fallback(latest_key, target_code=code, market=market)
                item = next((v for k,v in (fetched or {}).items() if str(k).strip()==code), None)
                out["mops_direct"] = {"period": fetched_period, "item": item, "found": bool(item), "keys": list((fetched or {}).keys())[:20]}
            except Exception as exc:
                out["mops_direct"] = {"error": f"{type(exc).__name__}: {exc}"}

        # 這一步與正式評分完全相同，並保留每個分支的 trace。
        repaired = _repair_missing_cumulative_revenue([code], {code: dict(out["fetch_monthly_revenue"] or {})}, trace=trace)
        out["after_repair"] = repaired.get(code)
        try:
            scored = _compute_stock_watchlist_scores([code]) or {}
            item = scored.get(code) or {}
            out["final_score_path"] = {"cum_yoy": item.get("cum_yoy"), "revenue": item.get("revenue"), "valuation": item.get("valuation"), "total": item.get("total"), "pe": item.get("pe")}
        except Exception as exc:
            out["final_score_path_error"] = f"{type(exc).__name__}: {exc}"
        out["trace"] = trace
        return _workbench_json_response(out)
    except Exception as exc:
        out["ok"] = False
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["trace"] = trace
        return _workbench_json_response(out, 500)


@app.route("/sync-industry", methods=["POST", "GET"])
def sync_industry():
    """抓取並儲存上市公司產業別。一次性作業，之後想更新再打一次。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    count, sample = fetch_and_save_industry()
    if not count:
        return "抓取失敗或無資料，請看 Render Logs。", 200

    get_industry_map(force_reload=True)
    get_name_map(force_reload=True)
    return (
        f"公司基本資料同步完成\n"
        f"共存入：{count} 檔（上市＋上櫃＋興櫃）\n\n"
        + "\n".join(sample)
    ), 200


@app.route("/check-pool", methods=["POST", "GET"])
def check_pool():
    """
    診斷選股台候選池。用法：/check-pool?token=...&cat=傳產
    逐層顯示每個階段剩下幾檔，一眼看出是卡在分類、買超查詢還是流動性門檻。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    cat = request.args.get("cat", "傳產")

    ind_map = get_industry_map() or {}
    lines = [f"類股：{cat}", "=" * 30, f"stock_info 有產業別的代號數：{len(ind_map)}"]

    counts = {}
    for c in ind_map:
        k = stock_category(c, ind_map)
        counts[k] = counts.get(k, 0) + 1
    lines.append(f"各類股數量：{counts}")

    cat_codes = [c for c in ind_map if stock_category(c, ind_map) == cat]
    lines.append(f"本類股代號數：{len(cat_codes)}")
    lines.append(f"前 10 個：{cat_codes[:10]}")

    cum = get_cumulative_net_buy(days=10, top_n=120, codes=cat_codes)
    lines.append(f"近10日累計買超查詢結果：{len(cum)} 檔")
    if cum:
        lines.append("前 5 名：" + "、".join(
            f"{n}({c}) {cl:,}張/{bd}天" for c, n, cl, bd in cum[:5]))
    else:
        lines.append("⚠️ 查詢回傳空清單——看 Render Logs 是否有『查詢累計買超失敗』")

    hist_days = get_history_days_count()
    lines.append(f"inst_history 累積交易日數：{hist_days}")

    min_close = 10 if cat == "電子" else 8
    min_turnover = 1.0 if cat == "電子" else 0.3
    lines.append(f"流動性門檻：股價≥{min_close}、成交金額≥{min_turnover}億")

    ok = noprice = lowprice = lowturn = 0
    pool_prices = get_realtime_stocks_bulk([c for c, _n, _cl, _bd in cum[:30]])
    for c, _n, _cl, _bd in cum[:30]:
        pr = pool_prices.get(c)
        if not pr:
            noprice += 1
            continue
        if pr["close"] < min_close:
            lowprice += 1
            continue
        if calc_turnover_billion(pr["close"], pr["volume"]) < min_turnover:
            lowturn += 1
            continue
        ok += 1
    lines.append(f"前30名逐檔檢查：通過 {ok}、查無行情 {noprice}、"
                 f"股價過低 {lowprice}、成交金額不足 {lowturn}")
    return plain_text_page(lines), 200


@app.route("/check-source", methods=["POST", "GET"])
def check_source():
    """
    診斷單一代號在各資料源的狀況。
    用法：/check-source?token=...&code=7781
    會顯示資料庫裡存了什麼，以及各來源的原始欄位名稱——
    欄位名稱各市場不一致，抓不到時多半是名稱對不上而不是沒資料。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    code = normalize_code(request.args.get("code", "")) or "7781"
    lines = [f"診斷代號：{code}", "=" * 30, ""]

    # 資料庫
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT code, name, industry, market FROM stock_info WHERE code = %s",
                    (code,))
        row = cur.fetchone()
        cur.execute("SELECT COUNT(*), COUNT(name) FROM stock_info")
        total, named = cur.fetchone()
        cur.execute("SELECT market, COUNT(*) FROM stock_info GROUP BY market")
        by_market = cur.fetchall()
        cur.close()
        lines.append(f"[stock_info] 總筆數 {total}，有名稱 {named}")
        lines.append(f"  各市場：{dict(by_market)}")
        lines.append(f"  本代號：{row if row else '不存在'}")
    except Exception as e:
        lines.append(f"[stock_info] 查詢失敗：{e}")
    finally:
        release_db_connection(conn)

    lines.append("")
    sources = [
        ("上市基本資料", f"{TWSE_BASE}/opendata/t187ap03_L", ("公司代號",)),
        ("上櫃基本資料", f"{TPEX_BASE}/mopsfin_t187ap03_O", ("公司代號", "SecuritiesCompanyCode")),
        ("興櫃基本資料", f"{TPEX_BASE}/mopsfin_t187ap03_R", ("公司代號", "SecuritiesCompanyCode")),
    ]
    for label, url, keys in sources:
        rows = _get_json(url)
        if not rows:
            lines.append(f"[{label}] 抓取失敗或無資料")
            lines.append("")
            continue
        lines.append(f"[{label}] 共 {len(rows)} 筆")
        lines.append(f"  欄位：{list(rows[0].keys())[:12]}")
        hit = None
        for r in rows:
            for k in keys:
                if str(r.get(k, "")).strip() == code:
                    hit = r
                    break
            if hit:
                break
        lines.append(f"  找到本代號：{hit if hit else '否'}")
        lines.append("")

    return plain_text_page(lines), 200


@app.route("/check-js", methods=["GET"])
def check_js():
    """
    最小測試頁：確認這個環境裡哪一種 JS 寫法會執行。

    為什麼需要：目前的判斷是矛盾的——
      籌碼分布（殼層函式 + onclick）可以用
      操作習慣（片段內的 script 標籤）不能用
      持股輪詢（也是片段內的 script）不能用
    照理說程式裡有 executeFragmentScripts 會重建 script 標籤並執行，
    片段腳本應該要能跑。兩者必有一個判斷是錯的。

    這頁刻意不碰任何正式邏輯，只放四種寫法各一個，
    打開就知道哪些會變成「✅ 有執行」。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)

    body = """
<div class="callout">
  <b>JS 執行測試</b><br>
  下面四項，有執行的會變成綠色「✅ 有執行」。
  請把畫面截圖回報，這決定盤中輪詢該用哪一種寫法。
</div>

<div class="card" style="margin-top:12px">
  <div class="jsrow"><b>1. 片段內的 script 標籤</b>
    <span id="t1" class="jsbad">❌ 沒執行</span></div>
  <div class="sub">最常見的寫法。持股輪詢、操作習慣都是這一種。</div>
</div>
<script>
  var e1 = document.getElementById('t1');
  if (e1) { e1.textContent = '✅ 有執行'; e1.className = 'jsok'; }
</script>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>2. 片段內的 script（延遲 1 秒）</b>
    <span id="t2" class="jsbad">❌ 沒執行</span></div>
  <div class="sub">若第 1 項失敗但這項成功，代表是執行時機問題，不是不執行。</div>
</div>
<script>
  window.setTimeout(function () {
    var e2 = document.getElementById('t2');
    if (e2) { e2.textContent = '✅ 有執行'; e2.className = 'jsok'; }
  }, 1000);
</script>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>3. 內嵌 onclick 屬性</b>
    <span id="t3" class="jsbad">❌ 沒執行</span></div>
  <div class="sub">籌碼分布用的就是這種。
    <button type="button" class="jsbtn"
            onclick="var e=document.getElementById('t3');e.textContent='✅ 有執行';e.className='jsok';">
      點我測試
    </button></div>
</div>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>4. 殼層函式是否存在</b>
    <span id="t4" class="jsbad">❌ 找不到</span></div>
  <div class="sub">檢查 window.loadPositionChips（殼層定義的函式）在不在。
    <button type="button" class="jsbtn"
            onclick="var e=document.getElementById('t4');var ok=(typeof window.loadPositionChips==='function');e.textContent=ok?'✅ 存在':'❌ 不存在';e.className=ok?'jsok':'jsbad';">
      點我檢查
    </button></div>
</div>

<div class="card" style="margin-top:10px">
  <div class="jsrow"><b>5. fetch 能不能打自家 API</b>
    <span id="t5" class="jsbad">尚未測試</span></div>
  <div class="sub">輪詢要靠 fetch。這裡打操作習慣那個端點——它先前疑似不回應，正好一起確認。
    <button type="button" class="jsbtn"
            onclick="var e=document.getElementById('t5');e.textContent='請求中…';fetch('/web/api/trade-habits?after=0',{credentials:'same-origin'}).then(function(r){e.textContent='✅ HTTP '+r.status;e.className='jsok';}).catch(function(x){e.textContent='❌ '+x;e.className='jsbad';});">
      點我測試
    </button></div>
</div>

<style>
  .jsrow{display:flex;justify-content:space-between;align-items:center;
    margin-bottom:4px}
  .jsok{color:#197653;font-weight:700}
  .jsbad{color:#C0443C;font-weight:700}
  .jsbtn{margin-left:8px;padding:5px 12px;border:1px solid var(--rule);
    background:var(--card);border-radius:6px;font-size:12px}
</style>
"""
    return respond_page("JS 測試", body, "more")


@app.route("/check-revenue", methods=["POST", "GET"])
def check_revenue():
    """
    診斷月營收：直接顯示證交所／櫃買回的最新月份，以及快照存的月份。

    使用者回報「營收沒更新」時，光看程式碼分不出是：
      (a) 官方還沒公布　(b) 抓到了但沒存　(c) 存了但畫面讀舊快照
    這三種。把三邊的月份並排列出來就一目了然。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    lines = [f"月營收診斷　{taiwan_now().strftime('%Y-%m-%d %H:%M:%S')}", "=" * 56, ""]

    snap = _load_shared_data_snapshot("monthly_revenue")
    if snap:
        lines.append("【Supabase 資料】")
        lines.append(f"  月份　{(snap.get('source_meta') or {}).get('period')}")
        lines.append(f"  資料日　{snap.get('data_date')}")
        lines.append(f"  筆數　{len(snap.get('payload') or {})}")
    else:
        lines.append("【Supabase 資料】無或已過期")
    lines.append("")

    lines.append("【記憶體快取】")
    lines.append(f"  月份　{_revenue_cache.get('period')}")
    lines.append(f"  來源　{_revenue_cache.get('source')}")
    lines.append(f"  筆數　{len(_revenue_cache.get('data') or {})}")
    lines.append("")

    lines.append("【官方端點目前回的最新月份】")
    # 網址必須跟 fetch_monthly_revenue 用的完全一致，
    # 否則診斷測的是另一組端點，結果不代表實際抓取的狀況。
    # 先前診斷把興櫃寫成 mopsfin_t187ap05_R（正式用的是 t187ap05_R），
    # 又用 requests.get 而不是 _session，才會出現「上櫃查詢失敗」的假警報。
    endpoints = [(f"{TWSE_BASE}/opendata/t187ap05_L", "上市"),
                 (f"{TPEX_BASE}/mopsfin_t187ap05_O", "上櫃"),
                 (f"{TPEX_BASE}/t187ap05_R", "興櫃")]
    for url, label in endpoints:
        try:
            # 一定要用 _session：櫃買中心的憑證缺少 Subject Key Identifier，
            # 直接 requests.get 會被新版 OpenSSL 拒絕。
            # 正式抓取本來就走 _session，診斷用 requests.get 只會產生
            # 「上櫃查詢失敗」的假警報——先前就是這樣誤判成真的抓不到。
            r = _session.get(url, timeout=12)
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, list) or not data:
                lines.append(f"  {label}：回傳空資料")
                continue
            # 欄位名要跟 fetch_monthly_revenue 用的一致：
            # 月份在「資料年月」（民國格式，例如 11507 ＝ 115 年 7 月），
            # 不是「年度」「月份」——先前用錯鍵，所以一直顯示「無法解析」。
            periods = {}
            sample = None
            for row in data:
                per = str(row.get("資料年月") or row.get("Period") or "").strip()
                if per:
                    periods[per] = periods.get(per, 0) + 1
                code = str(row.get("公司代號") or row.get("SecuritiesCompanyCode")
                           or row.get("Code") or "").strip()
                if sample is None and code == "8996":
                    sample = row
            if periods:
                shown = "、".join(f"{p}（{n} 筆）" for p, n
                                  in sorted(periods.items(), reverse=True)[:3])
                lines.append(f"  {label}：{shown}")
            else:
                keys = list(data[0].keys())[:8] if data else []
                lines.append(f"  {label}：無法解析月份，欄位有 {keys}")
            if sample:
                lines.append(f"    高力 8996：資料年月 "
                             f"{sample.get('資料年月')}　"
                             f"當月營收 {sample.get('營業收入-當月營收')}　"
                             f"年增 {sample.get('營業收入-去年同月增減(%)')}%")
            elif label == "上市":
                lines.append("    （這批資料裡沒有 8996）")
        except Exception as exc:
            lines.append(f"  {label}：查詢失敗 {type(exc).__name__}: {exc}")

    def roc_to_ad(p):
        """11507 → 2026-07。民國年直接看不出是哪一年，換算後才好比對。"""
        t = str(p or "").strip()
        if len(t) == 5 and t.isdigit():
            return f"{int(t[:3]) + 1911}-{t[3:]}"
        return t

    lines.append("")
    lines.append("【換算成西元】")
    lines.append(f"  記憶體　{roc_to_ad(_revenue_cache.get('period'))}")
    if snap:
        lines.append(f"  資料　　{roc_to_ad((snap.get('source_meta') or {}).get('period'))}")

    lines += ["", "-" * 56, "判讀：",
              "・官方月份＝資料月份＝記憶體月份 → 官方本來就還沒公布新的",
              "・官方比資料新 → 抓取或寫入有問題",
              "・資料比記憶體新 → 該重啟或等快取過期"]
    return plain_text_page(lines), 200


@app.route("/check-mis", methods=["POST", "GET"])
def check_mis():
    """
    診斷 TWSE MIS 盤中報價。用法：/check-mis?token=...&codes=6488,3532,2308

    為什麼需要：實測發現同一時間有些持股拿得到盤中價、有些停在昨收，
    而且不是流動性問題（成交量很大的也會）。程式端只知道「MIS 沒回可用值」，
    看不出是沒回、回了但欄位是 '-'、還是日期對不上。
    這裡直接把原始回應攤開，才有辦法判斷。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)

    raw = request.args.get("codes", "")
    codes = [c for c in re.findall(r"\d{4,6}[A-Za-z]?", raw)][:20]
    if not codes:
        return plain_text_page(["請帶 codes 參數，例如：",
                                "/check-mis?token=...&codes=6488,3532,2308"]), 200

    lines = [f"TWSE MIS 原始回應診斷　{taiwan_now().strftime('%Y-%m-%d %H:%M:%S')}",
             f"盤中時段：{_is_taiwan_intraday_window()}　"
             f"收盤後：{_taiwan_post_close()}",
             "=" * 62, ""]

    symbols = []
    for code in codes:
        symbols.extend((f"tse_{code}.tw", f"otc_{code}.tw"))

    today_key = taiwan_today().strftime("%Y%m%d")
    got = {}
    try:
        response = requests.get(
            "https://mis.twse.com.tw/stock/api/getStockInfo.jsp",
            params={"ex_ch": "|".join(symbols), "json": "1", "delay": "0",
                    "_": int(time.time() * 1000)},
            headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        payload = response.json()
        lines.append(f"HTTP {response.status_code}　rtcode={payload.get('rtcode')}　"
                     f"msgArray {len(payload.get('msgArray') or [])} 筆")
        lines.append("")
        for item in payload.get("msgArray") or []:
            if not isinstance(item, dict):
                continue
            code = str(item.get("c") or "").strip()
            got.setdefault(code, []).append(item)
    except Exception as exc:
        lines.append(f"❌ 查詢失敗：{type(exc).__name__}: {exc}")
        return plain_text_page(lines), 200

    lines.append("代號    市場  日期      時間      z(成交)   y(昨收)  v(量)  判定")
    lines.append("-" * 62)
    for code in codes:
        items = got.get(code)
        if not items:
            lines.append(f"{code:<7} —     MIS 完全沒有回這個代號")
            continue
        for item in items:
            ch = str(item.get("ch") or "")
            market = "上市" if ch.startswith("tse") or "tse" in ch else "上櫃"
            d = str(item.get("d") or "-")
            t = str(item.get("t") or "-")
            z = str(item.get("z") or "-")
            y = str(item.get("y") or "-")
            v = str(item.get("v") or "-")
            # 重現程式的判定條件，看它為什麼被略過
            why = "採用"
            if d != today_key:
                why = f"略過：日期非今日（{d}）"
            elif z in ("", "-", "--"):
                pz = str(item.get("pz") or "-")
                why = ("採用 pz 備援" if pz not in ("", "-", "--")
                       else "略過：z 與 pz 都無值")
            elif y in ("", "-", "--"):
                why = "略過：無昨收 y"
            lines.append(f"{code:<7} {market}  {d:<9} {t:<9} {z:<9} {y:<8} {v:<6} {why}")

    lines += ["", "-" * 62,
              "判讀：",
              "・「MIS 完全沒有回這個代號」→ 市場別可能查錯（上市查成上櫃或反之）",
              "・「日期非今日」→ MIS 給的是上一個交易日，通常是開盤前",
              "・「z 與 pz 都無值」→ 該檔當下真的沒有成交價",
              "・「採用」卻在畫面看到昨收 → 問題在快取或前端，不在抓取"]
    return plain_text_page(lines), 200


@app.route("/check-inst", methods=["POST", "GET"])
def check_inst():
    """
    診斷單一代號的法人歷史。用法：/check-inst?token=...&code=6669

    把資料庫裡實際存的每日數字逐列印出來，並標出「近10日」查詢實際
    用到哪幾天——數字對不上時，多半不是加總錯，而是取到的日期範圍
    跟你以為的不一樣（例如某些日期只有上櫃資料、或回補漏了某天）。

    每個查詢各自借連線、各自處理錯誤：把三個查詢包在同一個 try 裡的話，
    任何一步出錯都會讓整頁只剩一行錯誤訊息，而且錯誤還可能被包裝成
    看似無關的樣子（例如連線在前一個錯誤後進入異常狀態，
    下一個查詢就報 SSL 錯誤），完全看不出真正壞在哪一步。
    """
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    code = normalize_code(request.args.get("code", "")) or "2330"
    try:
        days = max(1, min(60, int(request.args.get("days") or 15)))
    except ValueError:
        days = 15

    def q(sql, params, label):
        """跑一個查詢，回傳 (結果, 錯誤訊息)。錯誤不往外拋，讓其他步驟照跑。"""
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            rows = cur.fetchall()
            cur.close()
            return rows, None
        except Exception as e:
            print(f"❌ check-inst [{label}] 失敗: {e}")
            return [], f"{type(e).__name__}: {e}"
        finally:
            release_db_connection(conn)

    lines = [f"代號 {code} 的法人歷史", "=" * 58, ""]
    errors = []

    all_rows, err = q(
        "SELECT DISTINCT trade_date FROM inst_history "
        "ORDER BY trade_date DESC LIMIT %s", (days,), "交易日清單")
    if err:
        errors.append(f"[交易日清單] {err}")
    all_dates = [r[0] for r in all_rows]

    rows, err = q(
        "SELECT trade_date, foreign_net_lots, trust_net_lots, "
        "dealer_net_lots, total_net_lots FROM inst_history "
        "WHERE code = %s ORDER BY trade_date DESC LIMIT %s",
        (code, days), "個股明細")
    if err:
        errors.append(f"[個股明細] {err}")

    counts = {}
    if all_dates:
        cnt_rows, err = q(
            "SELECT trade_date, COUNT(*) FROM inst_history "
            "WHERE trade_date >= %s GROUP BY trade_date",
            (all_dates[-1],), "每日檔數")
        if err:
            errors.append(f"[每日檔數] {err}")
        counts = dict(cnt_rows)

    if errors:
        lines.append("⚠️ 部分查詢失敗：")
        lines += [f"　{e}" for e in errors]
        lines.append("")

    if not all_dates:
        lines.append("資料庫裡還沒有任何法人歷史，收盤後會自動補上，也可到後台手動更新。")
        return plain_text_page(lines), 200

    lines.append(f"資料庫最近 {len(all_dates)} 個交易日："
                 f"{all_dates[0]} ~ {all_dates[-1]}")
    lines.append("")
    lines.append("日期          外資    投信    自營    合計   全市場  10日窗")
    lines.append("-" * 58)

    win10 = set(all_dates[:10])
    have = {r[0] for r in rows}
    sums = [0, 0, 0, 0]
    for d, f, t, dl, tot in rows:
        f, t, dl, tot = (f or 0), (t or 0), (dl or 0), (tot or 0)
        n = counts.get(d, 0)
        thin = " <少" if 0 < n < 1500 else ""
        if d in win10:
            sums[0] += f; sums[1] += t; sums[2] += dl; sums[3] += tot
        lines.append(f"{d}  {f:>7,} {t:>7,} {dl:>7,} {tot:>7,}  {n:>6,}{thin}"
                     f"   {'Y' if d in win10 else ''}")

    lines += ["-" * 58,
              f"10日窗加總　外資 {sums[0]:+,}　投信 {sums[1]:+,}　"
              f"自營 {sums[2]:+,}　合計 {sums[3]:+,}",
              ""]

    missing = [d for d in all_dates[:10] if d not in have]
    if missing:
        lines.append(f"⚠️ 窗內有 {len(missing)} 天缺這檔的紀錄："
                     + "、".join(str(d) for d in missing))
    else:
        lines.append("窗內每一天都有這檔的紀錄")

    # 交易日連續性檢查：資料庫少了某一天時，10 日窗會悄悄往前多抓一天，
    # 數字照樣算得出來也看起來合理，只有跟外部資料對帳才會發現。
    gaps = []
    for i in range(len(all_dates) - 1):
        delta = (all_dates[i] - all_dates[i + 1]).days
        if delta > 4:      # 跨週末最多 3 天，超過代表中間漏了交易日
            gaps.append(f"{all_dates[i + 1]} → {all_dates[i]}（相隔 {delta} 天）")
    if gaps:
        lines += ["", "⚠️ 日期序列有異常間隔，可能漏抓了交易日："]
        lines += [f"　{g}" for g in gaps]
        lines.append("　用 /backfill?days=5&offset=N 回補")

    thin_days = [d for d in all_dates[:10] if 0 < counts.get(d, 0) < 1500]
    if thin_days:
        lines += ["", "⚠️ 以下日期全市場檔數偏少，可能只存到單一市場："]
        lines += [f"　{d}　{counts.get(d, 0):,} 檔" for d in thin_days]

    return plain_text_page(lines), 200


@app.route("/check-industry", methods=["POST", "GET"])
def check_industry():
    """列出每個產業別代碼＋對照名稱＋3家範例公司，用來人工確認對照表正確。"""
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT code, name, industry FROM stock_info ORDER BY industry, code")
        rows = cursor.fetchall()
        cursor.close()
    except Exception as e:
        return f"查詢失敗: {e}", 500
    finally:
        release_db_connection(conn)

    grouped = {}
    for code, name, ind in rows:
        grouped.setdefault(ind, []).append(f"{name}({code})")

    lines = []
    for ind in sorted(grouped):
        samples = "、".join(grouped[ind][:3])
        lines.append(f"{ind} = {industry_name(ind)}　共{len(grouped[ind])}檔　例：{samples}")

    return "產業別對照確認\n\n" + "\n".join(lines), 200


@app.route("/backfill", methods=["POST", "GET"])
def backfill_t86():
    """
    回補過去的 T86 歷史資料。
    用法：/backfill?token=你的CRON_SECRET&days=10&offset=0
      days   一次回補幾天（預設 10，上限 15，避免 Render timeout）
      offset 從幾天前開始往回算（第一次 0，第二次 10，第三次 20...）
    重複回補同一天不會產生重複資料。
    """
    secret = request.args.get("token")
    if secret != os.environ.get("CRON_SECRET"):
        abort(403)

    try:
        days = min(int(request.args.get("days", 5)), 15)
        offset = int(request.args.get("offset", 0))
    except ValueError:
        return "參數錯誤：days 與 offset 必須是數字", 400

    saved, skipped = [], []
    for i in range(offset, offset + days):
        query_date = (taiwan_now() - timedelta(days=i)).strftime("%Y%m%d")
        data = _fetch_t86_for_date(query_date)
        if data:
            save_t86_history(query_date, data)
            saved.append(f"{query_date}({len(data)})")
        else:
            skipped.append(query_date)
        time.sleep(1.2)  # 禮貌等待，避免被 TWSE 擋

    total_days = get_history_days_count()
    return (
        f"回補完成\n"
        f"成功：{len(saved)} 天 → {', '.join(saved) if saved else '無'}\n"
        f"無資料（假日或未公布）：{len(skipped)} 天 → {', '.join(skipped) if skipped else '無'}\n"
        f"目前資料庫累積：{total_days} 個交易日\n"
        f"下一批請用 offset={offset + days}"
    ), 200


@app.route("/web/api/perf-test", methods=["GET"])
@web_login_required
def web_api_perf_test(uid):
    """Authenticated performance probe. Never returns price values, names, tokens, or SQL data.

    GET /web/api/perf-test                  measures DB ping + positions + cache state
    GET /web/api/perf-test?snapshots=1      additionally times common shared-snapshot reads
    GET /web/api/perf-test?quotes=1         measures normal 3mo quote path (may populate cache)
    GET /web/api/perf-test?refresh=1        forces a fresh quote fetch for up to 25 own holdings
    """
    total_started = time.monotonic()
    request_id = "perf-" + secrets.token_hex(4)
    timings = {}
    errors = []
    _db_diag_set(operation="perf_test", request_id=request_id)
    try:
        # Cheap DB baseline isolates DB connection/check-out latency from a full page render.
        t0 = time.monotonic()
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
            cur.close()
        finally:
            release_db_connection(conn)
        timings["db_ping_ms"] = round((time.monotonic() - t0) * 1000, 1)

        t0 = time.monotonic()
        raw_positions = get_positions(uid)
        positions = merge_positions(raw_positions)
        codes = list(dict.fromkeys(str(p.get("code") or "").strip()
                                   for p in positions if p.get("code")))
        timings["positions_ms"] = round((time.monotonic() - t0) * 1000, 1)

        # Optional DB snapshot micro-benchmark. It reads metadata only and returns timings/hit state,
        # never the stored holdings, payload contents, tokens, or source values.
        snapshot_results = None
        if request.args.get("snapshots") == "1":
            snapshot_results = {}
            for snapshot_key in ("monthly_revenue", "valuation", "stock_info_map", "leaderboard_page"):
                snapshot_started = time.monotonic()
                try:
                    snapshot = _load_shared_data_snapshot(snapshot_key)
                    snapshot_results[snapshot_key] = {
                        "ms": round((time.monotonic() - snapshot_started) * 1000, 1),
                        "hit": bool(snapshot),
                    }
                except Exception as exc:
                    snapshot_results[snapshot_key] = {
                        "ms": round((time.monotonic() - snapshot_started) * 1000, 1),
                        "hit": False, "error": str(exc)[:160],
                    }

        cache_day, cache_session = _realtime_cache_period()
        cache_now = time.time()
        with _realtime_cache_lock:
            cached_codes = [
                code for code in codes
                if (lambda item: item is not None and
                    cache_now - item.get("at", 0) < REALTIME_CACHE_SECONDS)(
                        _realtime_cache.get(f"{code}:3mo:{cache_day}:{cache_session}"))
            ]
        refresh = request.args.get("refresh") == "1"
        run_quotes = refresh or request.args.get("quotes") == "1"
        tested_codes = codes[:25]
        valid_quotes = None
        if run_quotes and tested_codes:
            t0 = time.monotonic()
            try:
                quote_result = get_realtime_stocks_bulk(
                    tested_codes, workers=12, rng="3mo", force_refresh=refresh)
                valid_quotes = sum(1 for value in quote_result.values() if isinstance(value, dict))
            except Exception as exc:
                errors.append("quotes: " + str(exc)[:240])
                valid_quotes = 0
            timings["quotes_3mo_ms"] = round((time.monotonic() - t0) * 1000, 1)

        try:
            pool_in_use = len(getattr(connection_pool, "_used", {}))
        except Exception:
            pool_in_use = None
        try:
            # Render uses Linux; ru_maxrss is KiB. This is process peak RSS, not current RSS.
            peak_memory_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
        except Exception:
            peak_memory_mb = None

        timings["total_ms"] = round((time.monotonic() - total_started) * 1000, 1)
        result = {
            "ok": True,
            "request_id": request_id,
            "server_time": datetime.now(timezone.utc).isoformat(),
            "path": "/web/api/perf-test",
            "timings_ms": timings,
            "shared_snapshot_reads": snapshot_results,
            "holdings": {"count": len(positions), "unique_codes": len(codes)},
            "quote_cache": {
                "range": "3mo", "ttl_seconds": REALTIME_CACHE_SECONDS,
                "cached_before": len(cached_codes), "needed": len(codes),
                "tested_count": len(tested_codes) if run_quotes else 0,
                "valid_results": valid_quotes, "forced_refresh": refresh,
            },
            "db_pool": {"in_use_at_response": pool_in_use, "max": DB_POOL_MAX},
            "process_peak_memory_mb": peak_memory_mb,
            "errors": errors,
            "usage": {
                "baseline": "GET /web/api/perf-test",
                "shared_snapshots": "GET /web/api/perf-test?snapshots=1",
                "normal_quotes": "GET /web/api/perf-test?quotes=1",
                "force_quote_refresh": "GET /web/api/perf-test?refresh=1 (may take several seconds; warms quote cache)",
            },
        }
        print("🔬 PERF_TEST req=%s timings_ms=%s cached=%s/%s refresh=%s" %
              (request_id, timings, len(cached_codes), len(codes), refresh), flush=True)
        return jsonify(result)
    except Exception as exc:
        timings["total_ms"] = round((time.monotonic() - total_started) * 1000, 1)
        print("❌ PERF_TEST req=%s failed after %.0fms: %s" %
              (request_id, timings["total_ms"], exc), flush=True)
        return jsonify({"ok": False, "request_id": request_id,
                        "timings_ms": timings, "error": str(exc)[:240]}), 500
    finally:
        _db_diag_set(operation="-", request_id="-")

_BT_DEFAULTS = {"strategy":"five_factor", "universe":"electronics", "months":12,
                "rebalance":"monthly", "top_n":25, "initial_capital":1000000,
                "weighting":"equal", "commission_rate":0.001425,
                "sell_tax_rate":0.003, "commission_discount":1.0}


def _bt_db_coverage():
    """Read-only metadata audit; do not infer publication timestamps from period."""
    out={"ok":True,"tables":{},"limitations":[],"config":dict(_BT_DEFAULTS)}
    conn=None
    try:
        conn=get_db_connection(); cur=conn.cursor()
        for name,period_col in (("revenue_history","period"),("inst_history","trade_date"),("stock_info",None)):
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s",(name,))
            columns=[r[0] for r in cur.fetchall()]
            if not columns:
                out["tables"][name]={"exists":False};continue
            cur.execute('SELECT COUNT(*), COUNT(DISTINCT code) FROM "'+name+'"')
            count,codes=cur.fetchone()
            info={"exists":True,"rows":int(count),"codes":int(codes),"columns":columns}
            if period_col:
                cur.execute('SELECT MIN("'+period_col+'")::text,MAX("'+period_col+'")::text,COUNT(DISTINCT "'+period_col+'") FROM "'+name+'"')
                a,b,n=cur.fetchone();info.update({"first":a,"last":b,"periods":int(n)})
            out["tables"][name]=info
        cur.close()
    except Exception as exc:
        out["ok"]=False;out["error"]="資料庫稽核失敗："+str(exc)[:180]
    finally:
        if conn is not None:
            try: release_db_connection(conn)
            except Exception: pass
    out["limitations"]=[
        "revenue_history 沒有公告日期或資料實際可取得時間；不可僅依 period 當成當月已知資料。",
        "stock_info 為目前產業分類，沒有歷史成分股/下市股票時可能產生存活者偏誤。",
        "inst_history 有交易日，但需要確認公布可用時間、缺漏日及完整電子股覆蓋率。",
        "尚未確認完整的歷史價格、歷史估值、歷史產業動能與五因子版本化原始訊號。",
        "缺少逐筆 PIT 因子資料及歷史可交易價格前，禁止產生績效數字。"]
    out["ready_for_real_backtest"]=False
    return out


def _bt_simulate_verified_rows(rows, *, top_n=25, initial_capital=1000000,
                               commission_rate=0.001425, sell_tax_rate=0.003,
                               commission_discount=1.0):
    """Pure research simulator. Input must be externally PIT-verified, no production calls.
    rows: monthly list of {decision_date,execution_date,candidates:[{code,score,
    known_at,execution_price}], next_execution_prices:{code:price}}.
    Execution-price rows MUST refer to actual later executable sessions, never decision-day closes.
    This engine deliberately refuses incomplete periods, so it cannot fabricate results.
    """
    if not rows or len(rows)<2: raise ValueError("至少需要兩個已驗證換股期，且須有下一期估值價格")
    cash=float(initial_capital); holdings={}; ledger=[]; equity=[]
    for idx, period in enumerate(rows):
        decision=_bt_dt.date.fromisoformat(period['decision_date'])
        execution=_bt_dt.date.fromisoformat(period['execution_date'])
        if execution<=decision: raise ValueError("成交日必須晚於決策日")
        if idx and decision<=_bt_dt.date.fromisoformat(rows[idx-1]['decision_date']):
            raise ValueError("決策日期必須遞增")
        candidates=period.get('candidates') or []
        if len(candidates)<top_n: raise ValueError("候選股不足 Top N，禁止自動補股")
        seen=set()
        for c in candidates:
            code=str(c['code']);known=_bt_dt.date.fromisoformat(c['known_at'])
            if known>decision:raise ValueError("使用未來資料："+code)
            if code in seen:raise ValueError("重複股票："+code)
            seen.add(code)
            if float(c['execution_price'])<=0:raise ValueError("無效成交價格")
            if len(c.get('factor_scores',{}))!=5:raise ValueError("缺少五因子 PIT 分數")
        selected=sorted(candidates,key=lambda x:(-float(x['score']),str(x['code'])))[:top_n]
        price_map={str(c['code']):float(c['execution_price']) for c in candidates}
        # Existing holdings must have an executable price, including delisted / removed symbols.
        for code in holdings:
            if code not in price_map:raise ValueError("缺少既有持股成交價："+code)
        total=cash+sum(qty*price_map[code] for code,qty in holdings.items())
        target=total/top_n
        targets={str(c['code']):int(target//float(c['execution_price'])) for c in selected}
        # Sells first, then buys; round down to whole shares, preserving cash.
        for code,qty in list(holdings.items()):
            delta=qty-targets.get(code,0)
            if delta>0:
                gross=delta*price_map[code];fee=gross*commission_rate*commission_discount;tax=gross*sell_tax_rate
                cash+=gross-fee-tax;holdings[code]-=delta
                ledger.append({"date":str(execution),"code":code,"side":"sell","shares":delta,"gross":round(gross,2),"fee":round(fee,2),"tax":round(tax,2)})
                if holdings[code]==0:del holdings[code]
        for c in selected:
            code=str(c['code']);want=targets[code]-holdings.get(code,0)
            if want<=0:continue
            price=price_map[code];unit=price*(1+commission_rate*commission_discount)
            qty=min(want,int(cash//unit))
            if qty<=0:continue
            gross=qty*price;fee=gross*commission_rate*commission_discount
            cash-=gross+fee;holdings[code]=holdings.get(code,0)+qty
            ledger.append({"date":str(execution),"code":code,"side":"buy","shares":qty,"gross":round(gross,2),"fee":round(fee,2),"tax":0})
        equity.append({"date":str(execution),"equity":round(cash+sum(qty*price_map[code] for code,qty in holdings.items()),2),"cash":round(cash,2),"holdings":dict(holdings)})
    return {"ok":True,"research_only":True,"equity":equity,"trades":ledger,
            "warning":"僅對外部已驗證 PIT 資料模擬；未含最低手續費、滑價、股利與公司行動，不能視為完整正式績效。"}


@app.route("/web/api/workbench/strategy-lab/backtest/audit")
@web_login_required
def web_strategy_lab_backtest_audit(uid):
    return _workbench_json_response(_bt_db_coverage())


@app.route("/web/api/workbench/strategy-lab/backtest")
@web_login_required
def web_strategy_lab_backtest(uid):
    audit=_bt_db_coverage()
    return _workbench_json_response({"ok":False,"status":"blocked_missing_pit_data",
        "message":"回測已建立研究專用框架，但歷史五因子 point-in-time 資料尚未驗證完整；禁止產生虛構績效。",
        "audit":audit},422)

# ===== End research-only module =====


# Isolated US → Taiwan intelligence feature. Reuses the authenticated site shell
# and existing PostgreSQL/background-job helpers without changing LINE messaging.
def _invalidate_revenue_quality_caches():
    _revenue_cache.update({"data": {}, "period": None, "checked_at": 0})
    with _SHARED_SNAPSHOT_MEMORY_LOCK:
        for key in ("monthly_revenue", "revenue_repair_v2_status"):
            _SHARED_SNAPSHOT_MEMORY_CACHE.pop(key, None)


def _verify_repaired_revenue(data):
    from taiex_job_store import SnapshotStore
    store = SnapshotStore(_taiex_reduction_connect, lambda conn: conn.close())
    valuation = (store.load("valuation", max_age_seconds=30*86400) or {})
    values = valuation.get("payload") or {}
    result = {}
    for code in ("2308", "2383"):
        item = data.get(code) or {}
        growth, pe = item.get("cum_yoy_pct"), (values.get(code) or {}).get("pe")
        result[code] = {"cum_yoy_pct":growth, "mom_pct":item.get("mom_pct"),
            "revenue_score":round(score_from_cum_revenue_growth(growth)*20/40),
            "pe":pe, "valuation_source_date":str(valuation.get("data_date") or ""),
            "valuation_score":score_from_valuation(pe,growth)[0] if pe is not None else None}
    return result
