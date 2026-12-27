"""個股頁：概況、技術、籌碼、營收與走勢小圖。"""
import demo_mode
import html
import live_quotes
import math
import os
import price_limits
import re
import requests
import threading
import time
from company_stores import (
    _COMPANY_EVENTS_CACHE, _STOCK_MARK_CACHE, _WB_KLINE_LOCK, _cached_stock_marks, _chip_store,
    _company_cached, _company_event_store, _issued_shares, _latest_close_day, _latest_close_rows,
)
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from db_core import get_db_connection, release_db_connection
from etf_info import _etf_watchlist_rank_rows
from flask import jsonify, make_response, redirect, request
from fugle_quotes import _fugle_background_service
from home_cards import _bar_rows, _fetch_recent_closes
from institutional_flows import (
    _get_turning_web_snapshot, _refresh_in_thread, _t86_cache, _t86_refresh_due,
    describe_investor_breakdown, fetch_institutional_data, get_investor_breakdown,
)
from page_shell import respond_page
from price_history import _cached_mis_quotes, _daily_bars
from shared_snapshots import (
    _load_shared_data_snapshot, _load_shared_data_snapshots_bulk, _save_shared_data_snapshot,
)
from stock_news import _news_company_names, _valid_news_uri, fetch_stock_news
from stock_quotes import (
    STOCK_NAME_MAP, _fetch_yahoo_spark_bulk, get_industry_map, get_market_map, get_realtime_stock,
    industry_name, normalize_code, short_company_name, stock_display_name,
)
from stock_scores import build_position_desc, fmt_resistance, fmt_support
from stock_valuation import fetch_valuation
from trade_charts import _positions_fee_settings, net_profit
from trade_fees import is_etf
from tw_calendar import TW_TZ, _is_taiwan_intraday_window, is_twse_trading_day, taiwan_now, taiwan_today
from urllib.parse import quote
from user_accounts import add_watchlist_db, current_web_csrf_token, remove_watchlist_db, valid_web_csrf
from watch_tags import _caution_flags
from watchlist_scores import build_web_factor_observation, compute_watchlist_scores
from web_app import app, web_login_required
from workbench_styles import WORKBENCH_V2_CSS



def _format_stock_detail_lines(code, name, stock, score=None, bd=None,
                               industry_label=None, score_change=None,
                               watchlist_status=None):
    """LINE 個股查詢：先講事實，再講五大因子；不把模型分數包裝成買賣結論。"""
    lines = [f"📊 {code} {name}"]
    if industry_label:
        lines.append(industry_label)
    close_day = str(stock.get("close_date") or "").replace("-", "")[:8]
    if len(close_day) == 8 and close_day.isdigit():
        lines.append(f"📅 行情資料日 {close_day[:4]}/{close_day[4:6]}/{close_day[6:8]}")
    else:
        lines.append("📅 行情資料日未提供")
    lines.append("─" * 14)

    close, pct = stock.get("close"), stock.get("pct")
    if close is not None and pct is not None:
        lines.append(f"💰 {close:.2f}（{pct:+.2f}%）")
    elif close is not None:
        lines.append(f"💰 {close:.2f}（漲跌資料不足）")
    else:
        lines.append("💰 股價資料不足")
    high, low = stock.get("high"), stock.get("low")
    try:
        high = float(high) if high is not None and float(high) > 0 else None
        low = float(low) if low is not None and float(low) > 0 else None
    except (TypeError, ValueError):
        high, low = None, None
    lines.append(f"高低 {high:.2f}/{low:.2f}" if high is not None and low is not None else "高低資料不足")
    volume = stock.get("volume")
    try:
        volume = float(volume) if volume is not None and float(volume) >= 0 else None
    except (TypeError, ValueError):
        volume = None
    lines.append(f"📦 {int(volume / 1000):,} 張" if volume is not None else "📦 成交量資料不足")
    lines.append(f"🛡️ 支撐 {fmt_support(stock)}")
    lines.append(f"🚧 壓力 {fmt_resistance(stock.get('resistance'))}")

    if score:
        caps = score.get('caps',[20,25,30,5,20])
        lines += ["", "【五大因子】",
                  f"營收成長　{score.get('revenue', 0):.0f}/{caps[0]:.0f}",
                  f"估值　　　{score.get('valuation', 0):.0f}/{caps[1]:.0f}",
                  f"產業動能　{score.get('momentum', 0):.0f}/{caps[2]:.0f}",
                  f"法人連續性 {score.get('streak_score', 0):.0f}/{caps[3]:.0f}",
                  f"籌碼／技術 {score.get('chip_tech', 0):.0f}/{caps[4]:.0f}",
                  f"模型分數　{score['total']}／100"]
        if score_change:
            lines.append(score_change)

        cum_yoy, pe, pb, dy, peg = score.get("cum_yoy"), score.get("pe"), score.get("pb"), score.get("yield"), score.get("peg")
        lines += ["", "【關鍵數據】",
                  f"累計營收年增 {cum_yoy:+.1f}%" if cum_yoy is not None else "累計營收年增：資料不足",
                  f"PE {pe:.1f} 倍" if pe is not None else "PE：資料不足"]
        if score.get('category') == '電子':
            lines.append(f"估值模型：PE ÷ 累計營收年增率，PEG≈{peg:.2f}" if peg is not None else "估值模型：PE ÷ 累計營收年增率，PEG無法計算")
            lines.append("※ 這裡的 PEG 不是標準 EPS-PEG，僅作模型比較")
        else:
            lines.append(f"PB {pb:.2f} 倍" if pb is not None else "PB：資料不足")
            lines.append(f"殖利率 {dy:.2f}%" if dy is not None else "殖利率：資料不足")
        lines += ["", "【模型解讀】", build_web_factor_observation(score),
                  "※ 模型分數用來比較五大面向的相對強弱，不代表買賣建議。"]

    lines += ["", "【法人籌碼】近10日"]
    desc = describe_investor_breakdown(bd)
    lines.append(desc if desc else "　尚無法人歷史資料")
    lines += ["", "【位階】", build_position_desc(stock)]
    if watchlist_status:
        lines += ["", watchlist_status]
    return lines


def _spark_closes(codes):
    """{代號: [(日期, 收盤), …]}；列表小走勢用 Yahoo 的批次端點，40 檔只要兩三次請求。

    以前一檔一次請求，連開兩個列表就 80 次，會被 Yahoo 限流，接著點開的 K 線也讀不到。
    批次端點偶爾漏掉某一天，畫小線看不出來，但不能拿來算均線。
    """
    found = _fetch_yahoo_spark_bulk(codes, rng="3mo", market_map=get_market_map() or {}, cache_result=False, workers=2, timeout=5)
    return {code: [(datetime.fromtimestamp(stamp, TW_TZ).date(), float(close))
                   for stamp, close in zip(item.get("timestamps") or [], item.get("closes") or []) if stamp]
            for code, item in found.items()}

_WB_SPARK_LOCK = threading.Lock()

_WB_SPARK_CACHE = {}


@app.route("/web/api/workbench/sparklines")
@web_login_required
def web_workbench_sparklines(uid):
    """黑馬／雷達列表右側的 20 日收盤迷你走勢；列表先畫出來，走勢再補。"""
    raw = request.args.get("codes", "")
    codes = [c for c in dict.fromkeys(x.strip() for x in raw.split(",")) if re.fullmatch(r"\d{4,6}[A-Z]?", c)][:40]
    out, missing, now = {}, [], time.time()
    with _WB_SPARK_LOCK:
        for code in codes:
            hit = _WB_SPARK_CACHE.get(code)
            if hit and now - hit[0] < 600:
                out[code] = hit[1]
            else:
                missing.append(code)
    if missing:
        try:
            closes = _spark_closes(missing)
        except Exception as exc:
            print(f"⚠️ 工作台迷你走勢失敗: {type(exc).__name__}", flush=True)
            closes = {}
        live, today = _cached_mis_quotes(missing), taiwan_today()
        with _WB_SPARK_LOCK:
            for code in missing:
                pairs = closes.get(code) or []
                if pairs and code in live:  # 手上有今天的即時價就放在最後一點
                    pairs = [pair for pair in pairs if pair[0] != today] + [(today, float(live[code]["close"]))]
                values = [round(close, 4) for _day, close in pairs[-20:]]
                if len(values) >= 5:
                    _WB_SPARK_CACHE[code] = (now, values)
                    out[code] = values
    return jsonify(ok=True, series=out), 200, {"Cache-Control": "private, max-age=300"}

_WB_KLINE_CACHE = {}


@app.route("/web/api/workbench/kline")
@web_login_required
def web_workbench_kline(uid):
    """工作台內頁和個股頁的 K 線與判讀；點開單一檔才抓一年日線，不影響列表。"""
    code = str(request.args.get("code") or "").strip()
    mode = str(request.args.get("mode") or "")
    if not re.fullmatch(r"\d{4,6}[A-Z]?", code) or mode not in ("radar", "blackhorse", "turning", "chips", "stock"):
        return jsonify(ok=False, error="參數不正確"), 400, {"Cache-Control": "no-store"}
    key, now = (code, mode), time.time()
    with _WB_KLINE_LOCK:
        hit = _WB_KLINE_CACHE.get(key)
    if hit and now - hit[0] < (60 if _is_taiwan_intraday_window() else 600):
        return jsonify(ok=True, data=hit[1]), 200, {"Cache-Control": "no-store"}
    # 日線走外網、法人走資料庫，兩邊同時等
    pool = ThreadPoolExecutor(max_workers=1)
    price = pool.submit(_daily_bars().get, code)
    pool.shutdown(wait=False)
    inst = []
    try:
        inst = [(row[0], row[4]) for row in _inst_history_rows(code, 130)]
    except Exception as exc:
        print(f"⚠️ 工作台 K 線法人資料失敗: {type(exc).__name__}", flush=True)
    try:
        stock = price.result()
    except Exception as exc:
        print(f"⚠️ 工作台 K 線日線失敗: {type(exc).__name__}", flush=True)
        stock = None
    payload = _wb_kline_payload(code, mode, stock, inst)
    if not payload:
        return jsonify(ok=False, error="這檔的日線暫時讀不到"), 200, {"Cache-Control": "no-store"}
    return jsonify(ok=True, data=payload), 200, {"Cache-Control": "no-store"}


def _inst_history_rows(code, limit):
    """[(日期, 外資, 投信, 自營商, 合計)] 張，由舊到新。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT trade_date, foreign_net_lots, trust_net_lots, dealer_net_lots, total_net_lots
                       FROM inst_history WHERE code=%s ORDER BY trade_date DESC LIMIT %s""", (code, limit))
        rows = [(str(row[0]), *row[1:]) for row in reversed(cur.fetchall())]
        conn.rollback()
        cur.close()
        return rows
    finally:
        release_db_connection(conn)


def _inst_history_rows_many(codes, limit):
    """{代號: [(日期, 外資, 投信, 自營商, 合計)]}，由舊到新；一次查完。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT c.code, h.* FROM unnest(%s) AS c(code) CROSS JOIN LATERAL (
                           SELECT trade_date, foreign_net_lots, trust_net_lots, dealer_net_lots, total_net_lots
                           FROM inst_history WHERE code = c.code ORDER BY trade_date DESC LIMIT %s) h""", (list(codes), limit))
        out = {}
        for row in cur.fetchall():
            out.setdefault(row[0], []).append((str(row[1]), *row[2:]))
        conn.rollback()
        cur.close()
        return {code: sorted(rows) for code, rows in out.items()}
    finally:
        release_db_connection(conn)


def _wb_kline_payload(code, mode, stock, inst):
    """算好 K 線與判讀並留快取；日線不足或算不出來回 None。"""
    import wb_kline
    try:
        payload = wb_kline.build_payload(stock, inst, mode, _turning_item(code) if mode == "turning" else None)
    except Exception as exc:
        print(f"⚠️ 工作台 K 線計算失敗: {type(exc).__name__}: {exc}", flush=True)
        return None
    if payload and (stock or {}).get("saved"):
        payload["saved"] = True  # 行情來源連不上，用的是之前存的日線，畫面要講明白
    elif payload and inst:  # 法人資料沒讀到時不要把「尚無法人資料」留在快取裡
        with _WB_KLINE_LOCK:
            if len(_WB_KLINE_CACHE) >= 40:
                _WB_KLINE_CACHE.pop(next(iter(_WB_KLINE_CACHE)))
            _WB_KLINE_CACHE[(code, mode)] = (time.time(), payload)
    return payload

_WB_FLOW_CACHE = {}


def _turning_item(code):
    """轉折快照裡的那一檔；沒有就回 None。"""
    snapshot = _get_turning_web_snapshot()[0] or {}
    return next((dict(item, data_date=item.get("data_date") or snapshot.get("data_date"))
                 for item in snapshot.get("items") or []
                 if isinstance(item, dict) and str(item.get("code") or "") == code), None)


@app.route("/web/api/workbench/flow")
@web_login_required
def web_workbench_flow(uid):
    """轉折、籌碼內頁的收合列：轉折看法人轉向確認了沒，籌碼看誰在買、買得多不多。"""
    import stock_page
    import wb_flow
    code, kind = str(request.args.get("code") or "").strip(), str(request.args.get("kind") or "")
    if not re.fullmatch(r"\d{4}", code) or kind not in ("turning", "chips"):
        return jsonify(ok=False, error="參數不正確"), 400, {"Cache-Control": "no-store"}
    key, now = (code, kind), time.time()
    with _WB_KLINE_LOCK:
        hit = _WB_FLOW_CACHE.get(key)
    if hit and now - hit[0] < (60 if _is_taiwan_intraday_window() else 600):
        return jsonify(hit[1]), 200, {"Cache-Control": "no-store"}

    def attempt(label, work, default):
        try:
            return work()
        except Exception as exc:
            print(f"⚠️ 法人內頁 {label} 讀取失敗 {code}: {type(exc).__name__}", flush=True)
            return default

    industries = attempt("產業別", get_industry_map, {}) or {}
    body = {"ok": True, "industry": industry_name(industries[code]) if industries.get(code) else ""}
    if kind == "turning":
        inst = attempt("法人", lambda: _inst_history_rows(code, 30), [])
        data = attempt("計算", lambda: wb_flow.build_turning(_turning_item(code), inst), None)
        complete = bool(inst)
        if data:
            body["top"], body["cards"] = wb_flow.render_turning(data)[0], stock_page.turning_rows(data)
    else:
        # 收盤與成交量走外網、法人走資料庫，兩邊同時等
        pool = ThreadPoolExecutor(max_workers=1)
        price = pool.submit(_daily_bars().get, code)
        pool.shutdown(wait=False)
        data, complete = _wb_chips_data(code, lambda: _bar_rows(price.result()))
        complete = complete and not (price.result() or {}).get("saved")
        if data:
            body["top"], body["cards"] = wb_flow.render_chips(data)[0], stock_page.chips_rows(data)
            body.update(price=data["price"], price_day=data["price_day"],
                        change=(data["price"] / data["before"] - 1) * 100 if data["before"] else None)
    if not data:
        return jsonify(ok=False, error="法人資料暫時讀不到"), 200, {"Cache-Control": "no-store"}
    if complete:  # 有一項沒讀到就不留快取，下次再試
        with _WB_KLINE_LOCK:
            if len(_WB_FLOW_CACHE) >= 60:
                _WB_FLOW_CACHE.pop(next(iter(_WB_FLOW_CACHE)))
            _WB_FLOW_CACHE[key] = (now, body)
    return jsonify(body), 200, {"Cache-Control": "no-store"}


def _wb_chips_data(code, get_bars, inst=None):
    """籌碼判讀 (資料, 是否齊全)；get_bars() 回 [(日期, 收盤, 成交股數)]，放最後才等它。"""
    import wb_flow

    def attempt(label, work, default):
        try:
            return work()
        except Exception as exc:
            print(f"⚠️ 籌碼判讀 {label} 讀取失敗 {code}: {type(exc).__name__}", flush=True)
            return default

    store = attempt("籌碼資料", _chip_store, None)
    if inst is None:
        inst = attempt("法人", lambda: _inst_history_rows(code, 30), [])
    margin = attempt("融資券", lambda: store.series("margin", code), [])
    qfii = attempt("外資持股", lambda: store.series("qfii", code), [])
    tdcc = attempt("千張大戶", lambda: store.tdcc_series(code), [])
    shares = attempt("發行股數", _issued_shares, {}) or {}
    bars = attempt("日線", get_bars, []) or []
    data = attempt("計算", lambda: wb_flow.build_chips(inst, bars, margin, qfii, tdcc, shares.get(code)), None)
    return data, bool(bars and margin)

_WB_VALUE_CACHE = {}


@app.route("/web/api/workbench/value")
@web_login_required
def web_workbench_value(uid):
    """黑馬內頁的收合列：估值（和同業、和自己過去比）、月營收、每季獲利。"""
    import stock_page
    import wb_value
    code = str(request.args.get("code") or "").strip()
    if not re.fullmatch(r"\d{4}", code):
        return jsonify(ok=False, error="參數不正確"), 400, {"Cache-Control": "no-store"}
    now = time.time()
    with _WB_KLINE_LOCK:
        hit = _WB_VALUE_CACHE.get(code)
    if hit and now - hit[0] < (60 if _is_taiwan_intraday_window() else 600):
        return jsonify(ok=True, top=hit[1][0], cards=hit[1][1]), 200, {"Cache-Control": "no-store"}
    pool = ThreadPoolExecutor(max_workers=1)
    price = pool.submit(_daily_bars().get, code)
    pool.shutdown(wait=False)

    data, complete = _wb_value_data(code, lambda: [bar[:2] for bar in _bar_rows(price.result())])
    complete = complete and not (price.result() or {}).get("saved")
    if not data:
        return jsonify(ok=False, error="估值與營收資料暫時讀不到"), 200, {"Cache-Control": "no-store"}
    html_parts = wb_value.render(data)[0], stock_page.value_rows(data)
    if complete:  # 有一項沒讀到就不留快取，下次再試
        with _WB_KLINE_LOCK:
            if len(_WB_VALUE_CACHE) >= 60:
                _WB_VALUE_CACHE.pop(next(iter(_WB_VALUE_CACHE)))
            _WB_VALUE_CACHE[code] = (now, html_parts)
    return jsonify(ok=True, top=html_parts[0], cards=html_parts[1]), 200, {"Cache-Control": "no-store"}


def _revenue_history_rows(codes):
    """{代號: [(期別, 月營收千元, 年增%, 累計年增%)]}，近 12 個月，由舊到新。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT code, period, month_revenue, yoy_pct, cum_yoy_pct FROM revenue_history
                       WHERE code = ANY(%s) ORDER BY code, period""", (list(codes),))
        out = {}
        for row in cur.fetchall():
            out.setdefault(str(row[0]), []).append(tuple(row[1:]))
        conn.rollback()
        cur.close()
        return {code: rows[-12:] for code, rows in out.items()}
    finally:
        release_db_connection(conn)


def _wb_value_data(code, get_closes, rev_rows=None):
    """價值判讀 (資料, 是否齊全)；get_closes() 回 [(日期, 收盤)]，放最後才等它。"""
    import wb_value

    def attempt(label, work, default):
        try:
            return work()
        except Exception as exc:
            print(f"⚠️ 價值判讀 {label} 讀取失敗 {code}: {type(exc).__name__}", flush=True)
            return default

    def valuation():
        table = fetch_valuation() or {}
        day = (_load_shared_data_snapshot("valuation") or {}).get("data_date")
        return table, date.fromisoformat(str(day)[:10]) if day else None

    if rev_rows is None:
        rev_rows = attempt("月營收", lambda: _revenue_history_rows([code]).get(code) or [], [])
    quarters = attempt("季報", lambda: _financial_store().quarters(code), [])
    table, valued_on = attempt("估值", valuation, ({}, None))
    industries = attempt("產業別", get_industry_map, {}) or {}
    closes = attempt("收盤價", get_closes, []) or []
    live = _cached_mis_quotes([code]).get(code)
    if closes and live:
        today = taiwan_today()
        closes = [pair for pair in closes if pair[0] != today] + [(today, float(live["close"]))]
    label = industry_name(industries[code]) if industries.get(code) else ""
    data = attempt("計算", lambda: wb_value.build(code, closes, table, valued_on, industries, label, rev_rows, quarters), None)
    return data, bool(closes and rev_rows and quarters and table)


def _render_report_lines_html(text, title=None):
    """把既有 LINE 報告原文轉成簡潔網頁版；不改數據、不補不存在的值。"""
    parts=[]
    if title:
        parts.append(f'<section class="card"><h2>{html.escape(title)}</h2></section>')
    blocks=[]
    for raw in str(text or "").splitlines():
        line=raw.strip()
        if not line: continue
        if set(line)=={"─"}:
            blocks.append('<hr style="border:0;border-top:1px solid #e8eae6;margin:12px 0">')
        elif line.startswith("【") or line.startswith("📊") or line.startswith("💰") or line.startswith("📰"):
            blocks.append(f'<h3 style="margin:18px 0 7px;color:#18283A;font-size:16px">{html.escape(line)}</h3>')
        else:
            blocks.append(f'<p style="margin:6px 0;color:#454C55;line-height:1.7">{html.escape(line)}</p>')
    return '<section class="card">' + ''.join(blocks) + '</section>'

_STOCK_CODE = re.compile(r"\d{4,6}[A-Z]?")

_STOCK_PAGE_CACHE = {}

_STOCK_PAGE_JOBS = {}

_STOCK_PAGE_LOCK = threading.Lock()


def _html_fragment(body, status=200):
    response = make_response(body, status)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/web/api/stock-page")
@web_login_required
def web_stock_page_answers(uid):
    """個股頁的六個問題：估值、營收、獲利、籌碼、走勢、消息；判讀和選股工作台內頁同一套。"""
    code = normalize_code(request.args.get("code", ""))
    if not _STOCK_CODE.fullmatch(code or ""):
        return _html_fragment('<p class="sp-empty">參數不正確。</p>', 400)
    try:
        import stock_page
        if request.args.get("part") == "events":  # 開頁時公告還沒抓完，晚一點單獨補這一列
            return _html_fragment(stock_page._events_row(code, _stock_events(code), False))
        return _html_fragment(_stock_page_body(code) or _stock_page_job(code)["answers"].result())
    except Exception as exc:
        print("❌ 個股頁內容失敗 %s：%s: %s" % (code, type(exc).__name__, exc), flush=True)
        return _html_fragment('<section class="wbk-card sp-wait">這檔的資料暫時讀不到，稍後再試</section>')


def _stock_page_body(code):
    with _WB_KLINE_LOCK:
        hit = _STOCK_PAGE_CACHE.get(code)
    if hit and time.time() - hit[0] < (hit[2] or (60 if _is_taiwan_intraday_window() else 600)):
        return hit[1]
    return None


def _stock_page_job(code):
    """開頁那一刻就把日線、公告和六題一起開始準備，版頭和六題兩個請求共用同一份。

    同一檔正在準備時直接共用，不重複抓。日線不等證交所即時行情 (MIS)：新加坡主機
    常連不上，每次都要空等近兩秒，手上有現成的就用，沒有就用 Yahoo 日線。
    """
    with _STOCK_PAGE_LOCK:
        job = _STOCK_PAGE_JOBS.get(code)
        if job:
            return job
        pool = ThreadPoolExecutor(max_workers=4)
        job = {"price": pool.submit(lambda: {code: _daily_bars().get(code)}),
               "events": pool.submit(_stock_events, code)}
        job["answers"] = pool.submit(_stock_page_answers, code, job, pool)
        _STOCK_PAGE_JOBS[code] = job

    def done(_future):
        with _STOCK_PAGE_LOCK:
            _STOCK_PAGE_JOBS.pop(code, None)
        pool.shutdown(wait=False)
    job["answers"].add_done_callback(done)
    return job


def _stale_inst_day(inst, bars):
    """這檔的法人比股價舊時回傳法人最後一天 (M/D)；一樣新、或還沒到公布時間就回空字串。"""
    if not inst or not bars:
        return ""
    day, price_day = (re.sub(r"\D", "", str(rows[-1][0]))[:8] for rows in (inst, bars))
    now = taiwan_now()
    if price_day == now.strftime("%Y%m%d") and now.hour < 17:
        return ""
    return f"{int(day[4:6])}/{int(day[6:8])}" if len(day) == 8 and day < price_day else ""


def _stock_page_answers(code, job, pool):
    """六題的 HTML；估值和籌碼同時讀，公告最多等到開頁後 2.5 秒。"""
    import stock_page
    saved = _stock_page_body(code)
    if saved:
        return saved
    started = time.time()

    def bars():
        return _bar_rows(job["price"].result().get(code))

    etf = _etf_watchlist_rank_rows([code])[0].get(code) if is_etf(code) else None
    value_job = None if is_etf(code) else pool.submit(_wb_value_data, code, lambda: [bar[:2] for bar in bars()])
    inst = []
    try:
        inst = _inst_history_rows(code, 130)
    except Exception as exc:
        print("⚠️ 個股頁法人資料失敗 %s：%s" % (code, type(exc).__name__), flush=True)
    chips, chips_complete = _wb_chips_data(code, bars, inst[-30:])
    value, complete = value_job.result() if value_job else (None, True)
    try:
        stock = job["price"].result().get(code) or {}
    except Exception as exc:
        print("⚠️ 個股頁日線失敗 %s：%s" % (code, type(exc).__name__), flush=True)
        stock = {}
    kline = _wb_kline_payload(code, "stock", stock, [(row[0], row[4]) for row in inst])
    late = False
    try:
        events = job["events"].result(timeout=max(.1, 2.5 - (time.time() - started)))
    except Exception as exc:  # 逾時就先用事件庫裡的，背景抓完會留在快取
        print("⚠️ 個股頁公告失敗 %s：%s" % (code, type(exc).__name__), flush=True)
        events, late = _stock_events(code, network=False), True
    if not (value or chips or kline):
        return '<section class="wbk-card sp-wait">這檔的資料暫時讀不到，稍後再試</section>'
    behind = _stale_inst_day(inst, bars())
    if behind and _t86_refresh_due():  # 先給存好的，背景抓新的；畫面等一下會再要一次
        _refresh_in_thread(fetch_institutional_data)
    body = stock_page.render_answers(code, value, chips, kline, events, late, behind, etf, _caution_flags().get(code))
    # 有缺的只留 20 秒，剛好夠版頭後面那個請求拿去用
    keep = None if complete and chips_complete and kline and not kline.get("saved") and not late and not behind else 20
    with _WB_KLINE_LOCK:
        if len(_STOCK_PAGE_CACHE) >= 40:
            _STOCK_PAGE_CACHE.pop(next(iter(_STOCK_PAGE_CACHE)))
        _STOCK_PAGE_CACHE[code] = (time.time(), body, keep)
    return body


def _stock_events(code, network=True):
    """這檔近期的重大訊息、法說會、庫藏股、董監轉讓。"""
    import company_events
    today = taiwan_today()
    material = []
    if network:
        material = _company_cached("material:" + code, 6 * 3600,
                                   lambda: company_events.fetch_company_material(requests, code, today)) or []
        if today.month == 1:
            last_year = date(today.year - 1, 12, 31)
            material = material + (_company_cached("material_prev:" + code, 24 * 3600,
                                   lambda: company_events.fetch_company_material(requests, code, last_year)) or [])
    store_events = list((_company_event_store().get("events") or {}).values())
    known = {e["id"] for e in material}
    material = material + [e for e in store_events if e.get("code") == code and e.get("kind") in ("material", "buyback")
                           and e["id"] not in known]
    # 法說會一覽要連抓四頁、中間還要停頓，約 10 秒；背景工作每 6 小時會抓好，開頁不現場抓。
    fetched = (_COMPANY_EVENTS_CACHE.get("conferences") or (0, None))[1]
    conferences = fetched or [e for e in store_events if e.get("kind") == "conference"]
    return company_events.pick(code, material, conferences, [e for e in store_events if e.get("kind") == "insider"], today)


@app.get("/web/api/stock-news")
@web_login_required
def web_stock_news(uid):
    """個股頁「最近有什麼事」裡的新聞；比較慢，所以分開載入。"""
    import stock_page
    code = normalize_code(request.args.get("code", ""))
    if not _STOCK_CODE.fullmatch(code or ""):
        return _html_fragment("", 400)
    name = short_company_name(stock_display_name(code))
    news = _company_cached("news:" + code, 900, lambda: fetch_stock_news(
        name, max_items=5, within_hours=72, subject_name=name, known_names=_news_company_names([name]))) or []
    return _html_fragment(stock_page.render_news([
        (str(item.get("title") or "").strip(), str(item.get("source") or ""), _valid_news_uri(item.get("link")) or "")
        for item in news if str(item.get("title") or "").strip()]))

_STOCK_MARK_RUNNING = set()

_STOCK_MARK_STALE_SECONDS = 12 * 3600  # 舊判讀只頂幾秒：回給前端後背景重算，前端再抓一次換掉


def _compute_stock_marks(missing):
    """算判讀、放進記憶體並存一份給重啟後用；回傳 {代號: 判讀}。"""
    import stock_page
    now, out, save = time.time(), {}, {}
    # 日線走外網、其餘走資料庫，同時等；資料庫一次查完全部代號，不要一檔一檔來回
    def attempt(label, work, default):
        try:
            return work()
        except Exception as exc:
            print("⚠️ 個股清單%s失敗：%s" % (label, type(exc).__name__), flush=True)
            return default
    import wb_flow
    with ThreadPoolExecutor(max_workers=3) as pool:
        closes = pool.submit(attempt, "日線", lambda: _fetch_recent_closes(missing, "1y", True), {})
        revenue = pool.submit(attempt, "月營收", lambda: _revenue_history_rows(missing), {})
        inst = pool.submit(attempt, "法人", lambda: _inst_history_rows_many(missing, 30), {})
        closes, revenue, inst = closes.result(), revenue.result(), inst.result()
    for code in missing:
        bars = closes.get(code) or []
        value = None if is_etf(code) else _wb_value_data(
            code, lambda: [bar[:2] for bar in bars], revenue.get(code) or [])[0]
        chips = attempt("法人判讀", lambda: wb_flow.build_chips(inst.get(code) or [], bars), None)
        out[code] = stock_page.price_marks(value, chips)
        if bars:
            with _WB_KLINE_LOCK:
                if len(_STOCK_MARK_CACHE) >= 200:
                    _STOCK_MARK_CACHE.pop(next(iter(_STOCK_MARK_CACHE)))
                _STOCK_MARK_CACHE[code] = (now, out[code])
            save[code] = out[code]
    if save:
        _refresh_in_thread(lambda: _save_stock_marks(save, now))
    return out


def _save_stock_marks(marks, at):
    for code, value in marks.items():
        try:
            _save_shared_data_snapshot(f"stock_marks:{code}", {"at": at, "marks": value}, data_date=taiwan_today())
        except Exception as exc:
            print(f"⚠️ 判讀存檔失敗 {code}: {type(exc).__name__}", flush=True)


def _old_stock_marks(codes):
    """過期但還能先頂一下的判讀：記憶體優先，沒有就一次查回上次存的。"""
    oldest = time.time() - _STOCK_MARK_STALE_SECONDS
    with _WB_KLINE_LOCK:
        found = {code: hit[1] for code in codes if (hit := _STOCK_MARK_CACHE.get(code)) and hit[0] > oldest}
    rest = [code for code in codes if code not in found]
    if rest:
        try:
            saved = _load_shared_data_snapshots_bulk(["stock_marks:" + code for code in rest],
                                                     max_age_seconds=_STOCK_MARK_STALE_SECONDS)
        except Exception as exc:
            print(f"⚠️ 判讀讀取上次內容失敗: {type(exc).__name__}", flush=True)
            saved = {}
        for code in rest:
            payload = (saved.get("stock_marks:" + code) or {}).get("payload") or {}
            if payload.get("marks") and payload.get("at", 0) > oldest:
                found[code] = payload["marks"]
    return found


def _refresh_stock_marks(codes):
    """背景重算；同一檔同時只算一次。"""
    with _WB_KLINE_LOCK:
        todo = [code for code in codes if code not in _STOCK_MARK_RUNNING]
        _STOCK_MARK_RUNNING.update(todo)
    if not todo:
        return

    def run():
        try:
            _compute_stock_marks(todo)
        except Exception as exc:
            print(f"⚠️ 判讀背景更新失敗: {type(exc).__name__}", flush=True)
        finally:
            with _WB_KLINE_LOCK:
                _STOCK_MARK_RUNNING.difference_update(todo)

    _refresh_in_thread(run)


@app.get("/web/api/live-quotes")
@web_login_required
def web_live_quotes(uid):
    """波段和個股清單的今日股價；開盤日才連網，抓不到的代號不回，畫面留著收盤價。"""
    now = taiwan_now()
    clock = (now.hour, now.minute)
    if not is_twse_trading_day(now.date()) or not (8, 30) <= clock:
        return jsonify(ok=True, quotes={}, open=False), 200, {"Cache-Control": "no-store"}
    codes = [c for c in dict.fromkeys(x.strip() for x in request.args.get("codes", "").split(",")) if _STOCK_CODE.fullmatch(c)][:60]
    found = {}
    if codes and clock >= (9, 0):
        service = _fugle_background_service
        if service:         # 金鑰只給本人用；其他帳號回空的，照舊用 Yahoo
            found = {code: live_quotes.from_fugle(row) for code, row in service.quotes(uid, codes, now).items()}
        rest = [code for code in codes if code not in found]
        if rest:
            found.update(live_quotes.fetch(rest, get_market_map() or {}, requests.get, now))
    quotes = {code: {"lim": price_limits.state(q["price"], q["pct"], code), **q} for code, q in found.items()}
    return jsonify(ok=True, quotes=quotes, open=clock < (14, 30)), 200, {"Cache-Control": "no-store"}


@app.get("/web/api/stocks/marks")
@web_login_required
def web_stock_marks(uid):
    """個股清單和持股頁每檔的判讀；要一年日線，所以頁面先出來再補。"""
    import stock_page
    codes = [c for c in dict.fromkeys(x.strip() for x in request.args.get("codes", "").split(",")) if _STOCK_CODE.fullmatch(c)][:8]
    out = _cached_stock_marks(codes)
    old = _old_stock_marks([code for code in codes if code not in out])
    if old:
        out.update(old)
        _refresh_stock_marks(list(old))
    missing = [code for code in codes if code not in out]
    if missing:
        out.update(_compute_stock_marks(missing))
    return jsonify(ok=True, marks=out, stale=list(old)), 200, {"Cache-Control": "no-store"}


def _stock_detail_css():
    """工作台內頁的卡片樣式，換成個股頁的容器；兩頁共用一份。"""
    css = WORKBENCH_V2_CSS[WORKBENCH_V2_CSS.index("#wb-detail .wbk{"):]
    return css.replace("</style>", "").replace("#wb-detail", "#sp-detail")


def _wbk_version():
    """K 線程式的版本號，直接讀檔案裡那個，少一個地方要同步。"""
    global _WBK_VERSION
    if _WBK_VERSION is None:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "workbench-kline.js"), encoding="utf-8") as f:
            _WBK_VERSION = int(re.search(r"const VERSION = (\d+);", f.read())[1])
    return _WBK_VERSION

_WBK_VERSION = None


@app.route("/web/stock-analysis")
@web_login_required
def web_stock_analysis(uid):
    """個股頁：股價、一句結論和評分先出來，六個問題隨後由 /web/api/stock-page 補上。"""
    import stock_page
    code = normalize_code(request.args.get("code", ""))
    if not _STOCK_CODE.fullmatch(code or ""):
        return respond_page("個股概況", stock_page.render_missing(code or "", "這不是股票代號，請輸入代號或名稱再查一次。"), "portfolio")

    def num(v):
        try:
            x = float(str(v).replace(",", "").replace("%", "").strip())
            return x if math.isfinite(x) else None
        except (TypeError, ValueError):
            return None

    try:
        prices = _stock_page_job(code)["price"].result
        scoring = ThreadPoolExecutor(max_workers=1)
        score_job = scoring.submit(compute_watchlist_scores, [code], allow_network_revenue_repair=False, prices=prices)  # 不讓開頁的人等官方營收
        scoring.shutdown(wait=False)
        stock = prices().get(code) or {}
        if not stock:
            return respond_page("個股概況", stock_page.render_missing(code, f"目前拿不到 {code} 的股價。請確認代號，或過幾分鐘再試。"), "portfolio")
        name = short_company_name(stock_display_name(code, dict(_t86_cache.get("data") or {}), stock.get("name")))
        price, pct = num(stock.get("close") or stock.get("price")), num(stock.get("pct"))

        # 個人持倉：有持有才在版頭顯示一行；自選讀不到時就不放按鈕
        mine = watched = None
        try:
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute("""SELECT COALESCE(SUM(shares),0), COALESCE(SUM(shares*cost),0),
                                      EXISTS(SELECT 1 FROM watchlists WHERE user_id=%s AND code=%s)
                               FROM positions WHERE user_id=%s AND code=%s""", (str(uid), code, str(uid), code))
                row = cur.fetchone()
                conn.rollback()
                cur.close()
            finally:
                release_db_connection(conn)
            shares, cost_total, watched = num(row[0]) or 0, num(row[1]) or 0, bool(row[2])
            if shares > 0 and cost_total > 0 and price is not None:
                mine = (shares, net_profit(code, shares, cost_total / shares, price, None, *_positions_fee_settings(uid))[1])  # 扣完費用，和持股頁同一個數字
        except Exception as e:
            print(f"⚠️ 個股分析持倉查詢失敗 {code}: {e}")

        score = (score_job.result() or {}).get(code) or {}
        if name == code and score.get("name"):  # 剛重啟、名稱表還沒到時，評分那份資料裡有 ETF 名稱
            name = short_company_name(str(score["name"]))
        day = str(stock.get("close_date") or (stock.get("close_dates") or [""])[-1]).replace("-", "")[:8]
        trading = day == taiwan_today().strftime("%Y%m%d") and _is_taiwan_intraday_window()
        date_txt = f"{int(day[4:6])}/{int(day[6:8])} {'盤中' if trading else '收盤'}" if re.fullmatch(r"\d{8}", day) else ""
        industry = "ETF" if is_etf(code) else ""
        if not industry:
            label = (get_industry_map() or {}).get(code)
            industry = industry_name(label) if label else ""
        head = stock_page.head(name, code, industry, price, pct, date_txt, mine,
                               stock_page.score_line(num(score.get("total")), score.get("factors") or stock_page.etf_factors(score.get("etf_selected") or {})))
        return respond_page(name if len(name) > 5 else f"{name} 個股概況", stock_page.page(code, _wbk_version(), head, _stock_detail_css(), stock_page.watch_button(code, watched, current_web_csrf_token(), name)), "portfolio")
    except Exception as exc:
        print(f"❌ 獨立個股分析頁失敗 {code}: {type(exc).__name__}: {exc}")
        return respond_page("個股概況", f'<section class="card"><h2>個股概況暫時無法完成</h2><p>資料來源或欄位發生錯誤，請稍後重試。</p><p class="sub">{html.escape(type(exc).__name__)}</p></section>', "portfolio")


@app.get("/web/api/stock-compare")
@web_login_required
def web_stock_compare(uid):
    """個股概況的「跟別檔比」：每檔用和自己那頁同一份日線、估值、營收和法人。"""
    import stock_compare
    import wb_value
    codes = stock_compare.parse_codes([request.args.get("code", ""), request.args.get("with", "")], normalize_code)
    if not codes:
        return _html_fragment("", 400)
    message, query = "", str(request.args.get("q") or "").strip()
    if query:
        found = _resolve_stock_query(query)
        if not found or not _STOCK_CODE.fullmatch(found):
            message = f"找不到「{query}」，改用股票代號試試。"
        elif found in codes:
            message = "這檔已經在比了。"
        else:
            codes = (codes + [found])[:stock_compare.MAX_CODES]

    def attempt(label, work, default):
        try:
            return work()
        except Exception as exc:
            print("⚠️ 跟別檔比%s失敗：%s" % (label, type(exc).__name__), flush=True)
            return default

    stocks_only = [code for code in codes if not is_etf(code)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        bars = {code: pool.submit(attempt, "日線", lambda code=code: _daily_bars().get(code), None) for code in codes}
        revenue = pool.submit(attempt, "月營收", lambda: _revenue_history_rows(stocks_only) if stocks_only else {}, {})
        inst = pool.submit(attempt, "法人", lambda: _inst_history_rows_many(codes, 10), {})
        table = attempt("估值", fetch_valuation, {}) or {}
        valued = attempt("估值日期", lambda: date.fromisoformat(str((_load_shared_data_snapshot("valuation") or {}).get("data_date"))[:10]), None)
        mine = attempt("持股清單", lambda: _my_stock_codes(uid), [])
        bars, revenue, inst = {code: job.result() or {} for code, job in bars.items()}, revenue.result(), inst.result()

    names = attempt("名稱", lambda: fetch_institutional_data(wait=False), {}) or {}

    def name(code):
        return short_company_name(stock_display_name(code, names, (bars.get(code) or {}).get("name")))

    missing = [code for code in codes[1:] if not bars[code].get("close")]
    if missing:
        message = f"{'、'.join(missing)} 目前拿不到股價，先不比。"
    items = [stock_compare.item(
        code, name(code), bars[code],
        wb_value.to_latest(table.get(code) or {}, [bar[:2] for bar in _bar_rows(bars[code])], valued)[0] if code in stocks_only else None,
        revenue.get(code), inst.get(code)) for code in codes if code not in missing]
    choices = [(code, name(code)) for code in mine if code not in codes][:12]
    return _html_fragment(stock_compare.card(items, choices, message))


def _my_stock_codes(uid):
    """我的持股（金額大的在前）和自選股，不重複。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT code FROM positions WHERE user_id=%s GROUP BY code HAVING SUM(shares) > 0
                       ORDER BY SUM(shares * cost) DESC""", (str(uid),))
        codes = [str(row[0]) for row in cur.fetchall()]
        cur.execute("SELECT code FROM watchlists WHERE user_id=%s ORDER BY code", (str(uid),))
        codes += [str(row[0]) for row in cur.fetchall()]
        conn.rollback()
        cur.close()
        return list(dict.fromkeys(codes))
    finally:
        release_db_connection(conn)


@app.post("/web/api/stock-watch")
@web_login_required
def web_stock_watch(uid):
    """個股概況的「加入自選」。"""
    if not valid_web_csrf(uid):
        return jsonify(ok=False), 403
    code, save = normalize_code(request.form.get("code", "")), request.form.get("save")
    if not _STOCK_CODE.fullmatch(code or "") or save not in ("0", "1"):
        return jsonify(ok=False), 400
    done = add_watchlist_db(uid, code) if save == "1" else remove_watchlist_db(uid, code)
    return jsonify(ok=bool(done), saved=save == "1"), 200 if done else 503


@app.route("/web/stock")
@web_login_required
def web_line_stock_detail(uid):
    """LINE 個股完整頁；直接對應輸入的代號，不跳持股頁。"""
    code=normalize_code(request.args.get("code", ""))
    if not re.fullmatch(r"\d{4,6}[A-Za-z]?", code or ""):
        return respond_page("個股分析", '<section class="card"><div class="sub">股票代號不正確。</div></section>', "screener")
    try:
        stock=get_realtime_stock(code)
        if not stock:
            body='<section class="card"><div class="sub">查無目前行情，請稍後再試。</div></section>'
        else:
            inst=fetch_institutional_data(wait=False) or {}
            scores=compute_watchlist_scores([code]); score=scores.get(code)
            ind_map=get_industry_map() or {}; industry=ind_map.get(code)
            name=short_company_name(stock_display_name(code, inst, stock.get("name")))
            bd=get_investor_breakdown([code]).get(code)
            lines=_format_stock_detail_lines(code,name,stock,score=score,bd=bd,
                industry_label=((f"📌 {score.get('category') or '個股'}" + (f"｜{industry_name(industry)}" if industry else "")) if score else (industry_name(industry) if industry else None)))
            news=fetch_stock_news(name,max_items=5,within_hours=36,subject_name=name,known_names=_news_company_names([name]))
            report='\n'.join(lines)
            if news:
                report += '\n\n📰 相關新聞\n' + '\n'.join(f"・{x.get('title','')}（{x.get('source','')}）" for x in news)
            body=_render_report_lines_html(report, title=f"📊 {code} {name}｜完整個股分析")
            body += '<section class="card"><div class="sub">LINE 輸入代號後的完整分析與這個頁面共用同一套個股資料邏輯。</div></section>'
        return respond_page(f"{code} 個股分析", body, "screener")
    except Exception as exc:
        print(f"❌ LINE 個股完整頁失敗 {code}: {exc}")
        return respond_page("個股分析", '<section class="card"><div class="sub">個股完整分析暫時無法取得，請稍後再試。</div></section>', "screener")


@app.route("/web/postmarket")
@web_login_required
def web_line_postmarket(uid):
    """舊的盤後分析頁已併入今日頁；舊連結直接帶過去。"""
    return redirect("/web/portfolio")


@app.route("/web/news")
@web_login_required
def web_line_news(uid):
    """舊的自選股新聞頁已併入個股概況（每檔最下面有公告和新聞）。"""
    return redirect("/web/stocks")


@app.route("/web/etf-detail")
@web_login_required
def web_line_etf_detail(uid):
    """LINE 查 ETF 的「完整分析」：直接開同一檔的個股概況。"""
    code = normalize_code(request.args.get("code", ""))
    if not code or not is_etf(code):
        return redirect("/web/stocks")
    return redirect(f"/web/stock-analysis?code={code}")


@app.get("/web/api/stock-chips")
@web_login_required
def web_stock_chips(uid):
    """個股分析「法人籌碼」卡的融資券／大戶／外資小分頁（只讀公開資料）。"""
    import chip_data
    code = normalize_code(request.args.get("code", ""))
    part = request.args.get("part", "")
    if not re.fullmatch(r"\d{4,6}[A-Za-z]?", code or "") or part not in ("margin", "qfii", "tdcc"):
        return make_response('<p class="ck-empty">參數不正確。</p>', 400)
    store = _chip_store()
    try:
        if part == "margin":
            body = chip_data.render_margin(store.series("margin", code))
        elif part == "qfii":
            body = chip_data.render_qfii(store.series("qfii", code))
        else:
            body = chip_data.render_tdcc(store.tdcc_series(code))
    except Exception as exc:
        print("⚠️ 籌碼小分頁 %s %s 失敗：%s" % (part, code, type(exc).__name__), flush=True)
        body = '<p class="ck-empty">資料暫時讀不到，稍後再試。</p>'
    response = make_response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _quarterly_section_html(code):
    import quarterly_financials
    return quarterly_financials.section(code)

_FIN_STORE = None

_FIN_STORE_LOCK = threading.Lock()


def _financial_store():
    global _FIN_STORE
    import quarterly_financials
    with _FIN_STORE_LOCK:
        if _FIN_STORE is None:
            def load_many(keys):
                found = _load_shared_data_snapshots_bulk(keys, max_age_seconds=3 * 365 * 86400) or {}
                return {k: (v or {}).get("payload") for k, v in found.items() if v}

            def save(key, payload, day):
                _save_shared_data_snapshot(key, payload, data_date=day,
                                           source_meta={"source": "MOPS t163sb04 綜合損益表", "key": key})

            _FIN_STORE = quarterly_financials.FinancialStore(requests, load_many, save, taiwan_today)
        return _FIN_STORE


@app.get("/web/api/stock-quarterly")
@web_login_required
def web_stock_quarterly(uid):
    """個股分析「基本面與估值」卡的季報 EPS 與三率（公開資訊觀測站）。"""
    import quarterly_financials
    code = normalize_code(request.args.get("code", ""))
    if not re.fullmatch(r"\d{4,6}[A-Za-z]?", code or ""):
        return make_response('<p class="qf-empty">參數不正確。</p>', 400)
    try:
        body = quarterly_financials.render(_financial_store().quarters(code))
    except Exception as exc:
        print("⚠️ 季報 %s 失敗：%s" % (code, type(exc).__name__), flush=True)
        body = '<p class="qf-empty">資料暫時讀不到，稍後再試。</p>'
    response = make_response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _resolve_stock_query(query):
    """代號或名稱 → 代號；找不到回空字串。"""
    query = str(query or "").strip()
    if not query:
        return ""
    m = re.search(r"(?<!\d)(\d{4,6}[A-Za-z]?)(?!\d)", query)
    if m:
        return normalize_code(m.group(1))
    folded = query.casefold()
    pools = [STOCK_NAME_MAP or {}, {c: (r or {}).get("name") for c, r in _latest_close_rows().items()}]
    for pool in pools:
        for code, name in pool.items():
            if name and str(name).casefold() == folded:
                return str(code)
    for pool in pools:
        for code, name in pool.items():
            if name and folded in str(name).casefold():
                return str(code)
    return ""


@app.get("/web/api/stock-resolve")
@web_login_required
def web_stock_resolve(uid):
    """個股搜尋：代號或名稱 → 代號（讓搜尋框不必整頁重載）。"""
    code = _resolve_stock_query(request.args.get("q", ""))
    resp = jsonify({"code": code or ""})
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.get("/web/stocks")
@web_login_required
def web_stocks(uid):
    """「個股概況」入口：搜尋任一檔，並用一張表比較持股／自選股的股價、營收、獲利、法人。"""
    import stock_page
    query = str(request.args.get("q") or "").strip()
    message = ""
    if query:
        code = _resolve_stock_query(query)
        if code:
            return redirect(f"/web/stock-analysis?code={quote(code)}")
        message = f"找不到「{query}」，請改用股票代號試試。"
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT code, SUM(shares) FROM positions WHERE user_id=%s GROUP BY code HAVING SUM(shares) > 0 "
                    "ORDER BY SUM(shares * cost) DESC", (str(uid),))
        holding = [str(r[0]) for r in cur.fetchall()]
        if uid == demo_mode.UID:
            holding = [row["code"] for row in demo_mode.positions()]
        cur.execute("SELECT code FROM watchlists WHERE user_id=%s ORDER BY code", (str(uid),))
        watch = [str(r[0]) for r in cur.fetchall() if str(r[0]) not in holding]
        conn.rollback()
        cur.close()
    finally:
        release_db_connection(conn)
    codes = holding + watch
    now = taiwan_now()
    close_day, close_rows = _latest_close_day()
    # 今天已經開盤、官方收盤還沒公布：別檔換成今天的價格後，還沒換到的那列要標出是哪一天
    dated = f"{close_day.month}/{close_day.day}" if (
        close_day and close_day < now.date() and now.hour >= 9 and is_twse_trading_day(now.date())) else ""
    revenue, fin = {}, _financial_store()
    if codes:
        try:
            revenue = _revenue_history_rows(codes)
        except Exception as exc:
            print("⚠️ 個股頁月營收失敗：%s" % type(exc).__name__, flush=True)

    def row(code):
        quote_row = close_rows.get(code) or {}
        close, change = quote_row.get("close"), quote_row.get("change") or 0
        try:
            quarters = fin.quarters(code)
        except Exception:
            quarters = []
        marks = stock_page.trend_marks(revenue.get(code), quarters)
        name = quote_row.get("name") or stock_display_name(code)
        return stock_page.list_row(code, short_company_name(name) if name else code, close,
                                   change / (close - change) * 100 if close and close != change else None, *marks, dated=dated)

    groups = [("我的持股", "hold", [row(c) for c in holding], "還沒有持股；可以在上面搜尋任一檔。"),
              ("自選股", "watch", [row(c) for c in watch], "還沒有自選股。")]
    body = stock_page.render_list(groups, query, message, f"{close_day.month}/{close_day.day}" if close_day else "")
    response = make_response(respond_page("個股概況", body, "stocks"))
    response.headers["Cache-Control"] = "private, no-store"
    return response
