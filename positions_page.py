"""持股頁：清單、體檢、崩盤重播、歷史與相關接口。"""
import caution
import html
import json
import live_quotes
import math
import price_limits
import re
import secrets
import threading
import time
import trade_journal
from company_stores import _cached_stock_marks, _exdiv_placeholder, _recent_exright_codes
from concurrent.futures import ThreadPoolExecutor
from daily_home_context import _HOMEPAGE_CACHE_LOCK
from flask import jsonify, redirect, request
from home_cards import _bar_rows, _fetch_recent_closes
from home_quotes import day_pl_by_code
from home_prices import _get_homepage_prices_cached
from industry_data import _industry_group
from institutional_flows import _t86_cache
from page_caches import (
    _clear_portfolio_trend_html_cache, _web_fragment_cache_clear, _web_fragment_cache_get,
    _web_fragment_cache_put,
)
from page_shell import fmt_pct, render_loading_shell, respond_page, wants_fragment
from pick_records import _score_validation
from position_ledger import (
    SELL_REASONS, _exright_cache_key, add_position, apply_exright_adjustment, delete_position,
    delete_position_exact_id, detect_exright_adjustments, get_exright_ignored, render_exright_cards,
    sell_position, sell_position_all, set_exright_ignored, summarize_trade_habits,
)
from position_records import _filter_voided_same_day_logs, get_position_change_logs, get_realized_trades
from positions_store import PositionsDataUnavailable, get_positions, merge_positions
from price_history import _daily_bars, _fetch_taiex_history
from review_store import _workbench_json_response
from shared_snapshots import _save_shared_data_snapshot
from stock_quotes import (
    STOCK_NAME_MAP, _fetch_twse_mis_quotes, get_industry_map, get_market_map, get_realtime_stock,
    normalize_code, stock_display_name,
)
from trade_charts import (
    _positions_fee_settings, net_profit, portfolio_trend_series_cached, render_stock_sparkline,
    render_trade_habits, render_trade_habits_after,
)
from trade_fees import TAX_RATE_ETF, TAX_RATE_STOCK, broker_fee, get_fee_settings, get_profile, is_etf
from tw_calendar import _is_taiwan_intraday_window, taiwan_now, taiwan_today
from user_accounts import (
    csrf_hidden_input, get_portfolio_cash, get_portfolio_target_weights, save_portfolio_cash,
    save_portfolio_target_weights, valid_web_csrf,
)
from watch_tags import _caution_flags, _position_tags, _tag_bought
from watchlist_scores import _compute_stock_watchlist_scores
from web_app import app, web_login_required


_HOMEPAGE_JOURNAL_CACHE = {}


def render_positions_fast_summary(uid, preview=False):
    """持股頁首屏只讀資料庫，避免等待外部報價才顯示已有持股。
"""
    saved = get_positions(uid)
    if preview:
        # The background response needs neither live quotes nor the shared name map.
        codes = list(dict.fromkeys(str(row.get("code") or "").strip() for row in saved))
        codes = [code for code in codes if code]
        rows = "".join(
            f'<li><b>{html.escape(STOCK_NAME_MAP.get(code, code))}</b><span>{html.escape(code)}</span></li>'
            for code in codes[:12]
        )
        tail = f'<p class="positions-preview-more">其餘 {len(codes) - 12} 檔會在完整頁顯示</p>' if len(codes) > 12 else ""
        return f'''<section class="app-route-preview positions-preload-preview" data-app-preview data-positions-preview>
  <h2>我的持股</h2>
  <p class="app-preview-status" role="status">正在載入完整持股與行情…</p>
  {f'<ul>{rows}</ul>' if rows else ''}{tail}
</section>'''
    positions = merge_positions(saved)
    style = '''<style>
.position-fast-card{background:#fff;border:1px solid #E5E5EA;border-radius:12px;padding:16px;margin:12px 0;box-shadow:0 3px 14px rgba(35,39,35,.05)}
.position-fast-card h2{margin:0 0 12px;font-size:20px}
.position-fast-row{display:flex;gap:10px;padding:11px 0;border-top:1px solid #eee}
.position-fast-row:first-of-type{border-top:0}
.position-fast-row b{display:block;font-size:15px}
.position-fast-row small,.position-fast-note{color:var(--ink-soft);font-size:12px}
.position-fast-empty{padding:10px 0;color:var(--ink-soft);line-height:1.6}
</style>'''
    if not positions:
        return style + '''<section class="position-fast-card">
  <h2>我的持股</h2>
  <div class="position-fast-empty"><b>目前還沒有持股紀錄</b><br>
    可以到持股頁新增股票；即時價格與損益會在有資料後顯示。</div>
</section>'''
    rows = []
    for p in positions:
        code = html.escape(str(p.get("code", "")))
        name = html.escape(str(stock_display_name(p.get("code", ""))))
        shares = int(p.get("shares") or 0)
        cost = float(p.get("cost") or 0)
        rows.append(
            f'''<div class="position-fast-row">
  <div><b>{name} <span class="code">{code}</span></b>
    <small>{shares:,} 股・成本 {cost:,.2f}／股・即時報價載入中…</small></div>
</div>''')
    return style + f'''<section class="position-fast-card">
  <h2>我的持股 <small class="position-fast-note">先顯示已儲存資料</small></h2>
  {"".join(rows)}
  <div class="position-fast-empty">正在補上即時價格、損益與走勢資料…</div>
</section>'''


def _plain_price(value):
    """千元以上不寫小數，其他最多兩位、尾巴的 0 不寫；跟頁面更新行情的寫法一致。"""
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}".rstrip("0").rstrip(".")


def _total_spark(points):
    """總市值旁邊的近一個月小走勢（組合報酬率）；點下去打開「走勢」分頁。"""
    values = [float(point[1]) for point in points or [] if point[1] is not None]
    if len(values) < 3:
        return ""
    width, height, pad = 132, 44, 4
    low, high = min(values), max(values)
    xy = [(i * (width - 6) / (len(values) - 1) + 1, pad + (high - v) / ((high - low) or 1) * (height - pad * 2))
          for i, v in enumerate(values)]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    change = ((1 + values[-1] / 100) / (1 + values[0] / 100) - 1) * 100
    tone = "up" if change >= 0 else "down"
    return f'''<button type="button" class="p4-spark {tone}" data-p4-trend aria-label="近一個月組合走勢，打開走勢分頁">
    <svg viewBox="0 0 {width} {height}" aria-hidden="true"><defs><linearGradient id="p4-spark-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-opacity=".28"/><stop offset="1" stop-opacity="0"/></linearGradient></defs>
      <polygon points="{xy[0][0]:.1f},{height} {path} {xy[-1][0]:.1f},{height}" fill="url(#p4-spark-fill)"/><polyline points="{path}"/><circle cx="{xy[-1][0]:.1f}" cy="{xy[-1][1]:.1f}" r="2.6"/></svg>
    <small>近 1 月 <b>{change:+.1f}%</b></small></button>'''


def _journal_strip(position):
    """持股面板上那張「當初為什麼買」的便條；畫面由 trade-journal.js 畫。"""
    data = json.dumps(trade_journal.strip(position["code"], position.get("lots") or []), ensure_ascii=False)
    return f'<div data-tj-strip="{html.escape(data, quote=True)}"></div>'


def _position_sheet(code, name, body, chart=True, marks="", day_pl=None, cost=None):
    """點一檔從下面拉出的面板：當日走勢、四個數字、判讀，再來是買賣和明細。"""
    day_cls = "flat" if day_pl is None else "up" if day_pl >= 0 else "down"
    chart_html = f'''<div class="p4-chart"><svg data-p4-big data-cost="{cost or ''}" preserveAspectRatio="none" role="img" aria-label="{name} 當日走勢"></svg><p data-p4-note role="status"></p></div>
      <div class="p4-hours"><span>09:00</span><span>10</span><span>11</span><span>12</span><span>13:30</span></div>
      <div class="p4-range"><span>最低<b data-p4-stat="low">—</b></span><i data-p4-range><u></u></i><span>最高<b data-p4-stat="high">—</b></span></div>
      <div class="p4-stats"><span>你的均價<b data-home-sensitive>{_plain_price(cost) if cost else "—"}</b></span><span>總量<b data-p4-stat="lots">—</b></span><span>未實現<b data-p4-copy="net" data-home-sensitive>—</b></span><span>今日損益<b class="{day_cls}" data-position-day-pl="1" data-home-sensitive>{"—" if day_pl is None else f"{day_pl:+,.0f}"}</b></span></div>
      {marks}
      <div class="p4-inst"><h4>三大法人買賣</h4><div data-inst-days="{code}"></div></div>''' if chart else ""
    return f'''<dialog class="p4-sheet" aria-label="{name}"><div class="position-detail-body" tabindex="-1" autofocus>
    <div class="p4-top"><button type="button" class="p4-close" data-p4-close aria-label="收起"></button>
      <div class="p4-head"><b>{name}<small>{code}</small></b><span><b data-p4-copy="price">—</b><em data-p4-copy="pct"></em></span></div></div>
    {chart_html}
    {body}
  </div></dialog>'''

_POSITION_ALLOCATION_COLORS = ["#1C5A86", "#5B8FD6", "#2FA37A", "#E0A33A",
                               "#8165B5", "#3A8FA3", "#CF6A36", "#6E8498",
                               "#C25B8A", "#8FA83A", "#4B4F9C", "#B08D6A"]


def render_position_allocation(allocation_items, total_value, held_count, cash_amount, reopen=False,
                               total_cost=None, realized_total=None):
    allocation_ready = cash_amount is not None and len(allocation_items) == held_count
    asset_total = total_value + (cash_amount or 0)
    allocation_items = list(allocation_items)
    if cash_amount:
        allocation_items.append({"code": "cash", "name": "現金", "value": cash_amount})
    allocation_items.sort(key=lambda item: item["value"], reverse=True)
    cash_value = f"{cash_amount:,.2f}".rstrip("0").rstrip(".") if cash_amount is not None else "暫時無法讀取"
    cash_form = f'''<details id="position-cash" class="position-cash"{' open' if reopen else ''}>
  <summary><b>現金<i>編輯</i></b><span data-home-sensitive data-position-cash-balance>{cash_value}</span><span>編輯</span></summary>
  <form method="post" action="/web/positions#position-cash" data-position-cash-form>
    {csrf_hidden_input()}<input type="hidden" name="action" value="save_cash">
    <label for="position-cash-input">台幣金額</label>
    <input id="position-cash-input" name="portfolio_cash" type="number" min="0" max="999999999999.99" step="0.01" inputmode="decimal" value="{cash_amount if cash_amount is not None else ''}" required>
    <button type="submit">儲存</button>
    <span class="position-cash-status" data-position-cash-status role="status"></span>
  </form>
</details>'''
    if allocation_items and asset_total and allocation_ready:
        _allocation_colors = _POSITION_ALLOCATION_COLORS
        _circ = 2 * math.pi * 40
        _arc_offset = 0.0
        _arc_html, _legend_html = [], []
        for _i, _item in enumerate(allocation_items):
            _weight = _item["value"] / asset_total * 100
            _color = "#B9C5D0" if _item["code"] == "cash" else _allocation_colors[_i % len(_allocation_colors)]
            _arc_len = _circ * max(0.0, min(100.0, _weight)) / 100.0
            _code_attr = html.escape(_item["code"], quote=True)
            _name_text = html.escape(_item["name"])
            _arc_html.append(
                f'<circle class="allocation-slice" data-allocation-code="{_code_attr}" '
                f'cx="50" cy="50" r="40" fill="none" stroke="{_color}" stroke-width="14" '
                f'stroke-dasharray="{_arc_len:.3f} {_circ:.3f}" '
                f'stroke-dashoffset="{-_arc_offset:.3f}" transform="rotate(-90 50 50)" '
                f'tabindex="0" role="button" aria-label="{_name_text}，權重 {_weight:.1f}%"></circle>')
            _legend_html.append(
                f'<button type="button" class="allocation-item" data-allocation-select="{_code_attr}" '
                f'data-allocation-name="{_name_text}" data-allocation-weight="{_weight:.4f}" data-allocation-value="{_item["value"]:.2f}" '
                f'aria-pressed="false"><i style="background:{_color}"></i><span>{_name_text}</span>'
                f'<b data-home-sensitive>{_weight:.1f}%</b></button>')
            _arc_offset += _arc_len
    else:
        _arc_html, _legend_html = [], []
    stats_html = ""
    if total_cost is not None:
        stats_html = (f'<div class="p3-alloc-stats"><div><small>持有成本</small><b data-home-sensitive>{total_cost:,.0f}</b></div>'
                      f'<div><small>已實現損益</small><b class="{"up" if (realized_total or 0) > 0 else "down" if (realized_total or 0) < 0 else "flat"}" data-home-sensitive>{f"{realized_total:+,.0f}" if realized_total else "0"}</b></div></div>')
    asset_note = (f'<small class="p3-alloc-total">占比含現金・總資產 <span data-home-sensitive>{asset_total:,.0f}</span></small>'
                  if allocation_ready and asset_total else "")
    return f'''<section class="position-allocation" data-allocation-ready="{str(allocation_ready).lower()}" data-allocation-cash="{cash_amount if cash_amount is not None else ''}" aria-label="資產配置互動圖表">
  <div class="position-allocation-head"><h2>資產配置</h2>{asset_note}<button type="button" data-allocation-reset{' hidden' if not _arc_html else ''}>顯示全部</button></div>
  <div class="p3-alloc-foot">{stats_html}{cash_form}</div>
  <p class="position-allocation-pending"{' hidden' if allocation_ready else ''}>資料尚未齊全，比例待確認。</p>
  <div class="position-allocation-chart"{' hidden' if not _arc_html else ''}>
    <div class="position-allocation-body"><div class="position-allocation-visual"><svg viewBox="0 0 100 100" role="img" aria-label="持股與現金權重分布">{''.join(_arc_html)}<circle cx="50" cy="50" r="31" fill="#fff" stroke="#eef1f3" stroke-width=".5"/></svg><div class="position-allocation-center"><b data-allocation-center-title>總資產</b><strong data-allocation-center-weight data-home-sensitive>100.0%</strong><small data-allocation-center-value data-home-sensitive>{asset_total:,.0f} 元</small></div></div><div class="position-allocation-legend" data-no-haptic>{''.join(_legend_html)}<button type="button" class="p4-legend-more" data-legend-more aria-expanded="false">看全部</button></div></div>
    <div class="allocation-selection" aria-live="polite"><strong>點選圓環或名稱查看占比</strong></div>
  </div>
</section>'''


@app.route("/web/positions", methods=["GET", "POST"])
@web_login_required
def web_positions(uid):
    positions_page_started = time.monotonic()
    cash_json = (request.method == "POST" and request.form.get("action") == "save_cash"
                 and (request.form.get("response_format") == "json"
                      or request.headers.get("Accept") == "application/json"))
    # 寫入前先驗證 CSRF。失敗不能清除快取，也不能回 HTTP 200 讓前端誤認新增成功。
    if request.method == "POST" and not valid_web_csrf(uid):
        print("⚠️ 持股 POST CSRF 驗證失敗（不記錄 token）", flush=True)
        if cash_json:
            return jsonify(ok=False, message="安全驗證已過期，請重新開啟持股頁。"), 403, {"Cache-Control": "no-store"}
        return respond_page("持股", '<div class="msg">安全驗證已過期，請重新整理後再送出。</div>', "positions"), 400
    if cash_json:
        saved, message, status = save_portfolio_cash(uid, request.form.get("portfolio_cash"))
        if saved is not None:
            for cache_page in ("positions", "positions-fast"):
                _web_fragment_cache_clear(cache_page, uid)
        return jsonify(ok=saved is not None, cash=saved, message=message), status, {"Cache-Control": "no-store"}
    # 持股有任何寫入操作時，先清除同一位使用者的持股／首頁頁面快取，避免舊數字殘留。
    if request.method == "POST":
        for _cache_page in ("positions", "positions-fast", "portfolio", "portfolio-fast"):
            _web_fragment_cache_clear(_cache_page, uid)
        _clear_portfolio_trend_html_cache(uid)
        with _HOMEPAGE_CACHE_LOCK:
            _HOMEPAGE_JOURNAL_CACHE.pop((uid, taiwan_today()), None)
    # GET 且不是要片段時，先秒回骨架讓使用者馬上看到畫面，
    # 真正的抓價工作交給後續的 fragment 請求。
    # POST 不能這樣做——表單送出必須當場處理完，否則新增／賣出會遺失。
    if request.method == "GET" and not wants_fragment():
        return render_loading_shell(
            "持股", "positions",
            ["正在讀取你的持股…", "正在抓即時報價…", "正在計算損益與權重…"],
            note="先顯示已儲存持股，再補上即時價格與損益。",
            staged=True)

    if request.method == "GET" and wants_fragment() and request.args.get("fast") == "1":
        return respond_page("持股", render_positions_fast_summary(uid, preview=request.args.get("preview") == "1"), "positions")

    # V255：先以使用者／日期／查詢狀態查片段快取，避免每次切回持股都先等 positions SQL。
    # 持股相關 POST 會在上方主動失效此快取；即時行情仍由頁面內的輕量行情 API 更新。
    _positions_fast_fragment_key = None
    if request.method == "GET" and wants_fragment() and request.args.get("refresh") != "1":
        _positions_fast_fragment_key = (
            str(uid), str(request.args.get("t") or request.cookies.get("stockbot_token") or ""),
            taiwan_today().isoformat(),
            tuple(sorted((k, tuple(request.args.getlist(k))) for k in request.args.keys()
                         if k not in {"t", "fragment", "_nav", "refresh", "fast"})))
        _positions_fast_ttl = 600.0 if _is_taiwan_intraday_window() else 900.0
        _cached_positions_fast_body = _web_fragment_cache_get(
            "positions-fast", _positions_fast_fragment_key, _positions_fast_ttl)
        if _cached_positions_fast_body is not None:
            print("⚡ 持股頁命中前置 HTML 快取（跳過持股資料 DB 查詢）", flush=True)
            return respond_page("持股", _cached_positions_fast_body, "positions")

    fee_disc = min_fee = None

    msg = ""
    def trade_result_response(message, succeeded=None, pending=False):
        """Finish an executed trade without a second DB read on the request path.

        The trade helper commits its transaction before returning.  Re-reading
        all positions here used to turn a successful sale into an HTTP error
        whenever Supabase briefly dropped the follow-up connection.
        """
        safe_message = html.escape(str(message or ""))
        safe_message = (safe_message.replace("&lt;br&gt;", "<br>")
                        .replace("&lt;b&gt;", "<b>")
                        .replace("&lt;/b&gt;", "</b>"))
        if succeeded is None:
            succeeded = str(message or "").lstrip().startswith("✅")
        body = (
            '<link rel="stylesheet" href="/static/portfolio-v2.css?v=positions-5">'
            f'<section class="p2-trade-result {"waiting" if pending else "success" if succeeded else "error"}" role="status">'
            f'<span class="p2-result-mark" aria-hidden="true">{"…" if pending else "✓" if succeeded else "!"}</span>'
            f'<h2>{"結果待確認" if pending else "記帳完成" if succeeded else "操作未完成"}</h2>'
            f'<p>{safe_message}</p>'
            '<div class="p2-card-actions"><a class="p2-primary-action" href="/web/positions" data-no-busy="1">回到持股</a>'
            '<a href="/web/trades" data-no-busy="1">查看操作日報　›</a></div></section>'
        )
        return respond_page("持股操作結果", body, "positions")

    if request.method == "POST":
        action = request.form.get("action")
        if action == "save_cash":
            _, msg, _ = save_portfolio_cash(uid, request.form.get("portfolio_cash"))
            if not msg:
                return redirect("/web/positions?cash_saved=1#position-cash", 303)
        elif action == "save_target_weights":
            # Targets are personal preferences only; never modify position/trade tables.
            current_codes = {str(x.get("code") or "").strip()
                             for x in merge_positions(get_positions(uid))}
            submitted = {}
            missing_codes = []
            for code in sorted(current_codes):
                field = "target_weight_" + code
                raw = (request.form.get(field) or "").strip()
                if not raw:
                    missing_codes.append(code)
                    continue
                try:
                    submitted[code] = float(raw)
                except ValueError:
                    msg = f"{code} 的目標比例格式不正確，沒有儲存。"
                    break
            else:
                if missing_codes:
                    msg = "請先填寫所有目前持股的目標比例；未填代號：" + "、".join(missing_codes[:8]) + (" 等" if len(missing_codes) > 8 else "")
                elif set(submitted) != current_codes:
                    msg = "持股清單已變動，請重新整理後再設定，沒有儲存。"
                else:
                    ok, info = save_portfolio_target_weights(uid, submitted)
                    msg = ("✅ " if ok else "⚠️ ") + info
        elif action == "sell_all":
            shares_input = (request.form.get("sell_shares") or "").strip()
            if not shares_input:
                return trade_result_response("請輸入賣出股數。", succeeded=False)
            ok, info = sell_position_all(
                uid, request.form.get("code"),
                sell_price=(request.form.get("sell_price") or "").strip(),
                fee=(request.form.get("fee") or "").strip(),
                tax=(request.form.get("tax") or "").strip(),
                sell_reason=request.form.get("sell_reason"),
                sell_shares=shares_input)
            if ok:
                msg = (f"✅ 已賣出 {info['shares']:,} 股（FIFO：優先賣出最早買進的批次，"
                       f"共涉及 {info['lots']} 筆），已實現損益 "
                       f"{info['realized_pl']:+,.0f} 元。")
            else:
                msg = f"賣出失敗：{info}"
            return trade_result_response(msg, succeeded=ok)
        elif action == "exright_apply":
            ok, info = apply_exright_adjustment(
                uid, request.form.get("code"), request.form.get("ratio"))
            if ok:
                msg = (f"✅ 已完成除權調整：1 股變 {info['ratio']:.3f} 股，"
                       f"股數 {info['before']:,} → {info['after']:,}，"
                       f"總成本不變、已攤到新的股數上（畸零股捨去）。"
                       f"已記入操作日誌。")
            else:
                msg = f"除權調整失敗：{info}"
        elif action == "exright_ignore":
            set_exright_ignored(uid, request.form.get("code"),
                                request.form.get("ratio"))
            msg = "已忽略這筆除權提示；若之後偵測到不同的配股率會再提醒。"
        elif action == "delete_exact":
            ok, info = delete_position_exact_id(uid, request.form.get("delete_lot_id"))
            msg = "已刪除這筆持股。" if ok else f"刪除失敗：{info}"
        elif action == "delete":
            ok = delete_position(
                uid, request.form.get("id"),
                fallback_code=request.form.get("delete_code"),
                fallback_shares=request.form.get("delete_shares"),
                fallback_cost=request.form.get("delete_cost"),
                fallback_bought_on=request.form.get("delete_bought_on"),
                fallback_note=request.form.get("delete_note"),
                fallback_created_at=request.form.get("delete_created_at"))
            msg = "已刪除這筆持股。" if ok else "刪除失敗：找不到完全匹配的持股資料，沒有改動任何持股。"
        elif action == "sell":
            ok, err, summary = sell_position(
                uid, request.form.get("id"), request.form.get("sell_shares"),
                sell_price=(request.form.get("sell_price") or "").strip(),
                fee=(request.form.get("fee") or "").strip(),
                tax=(request.form.get("tax") or "").strip(),
                sell_reason=request.form.get("sell_reason"))
            if not ok:
                msg = err or "賣出失敗，請稍後再試。"
            elif summary:
                # 剛填完賣價與費用，最想知道的就是這筆到底賺賠多少，
                # 只回「已記錄」等於要人自己再翻到已實現損益去對。
                name = stock_display_name(summary["code"])
                sign = "獲利" if summary["pl"] >= 0 else "虧損"
                held = (f"，持有 {summary['held_days']} 天"
                        if summary["held_days"] is not None else "")
                msg = (f"已賣出 {name} {summary['shares']:,} 股 "
                       f"@{summary['sell_price']:,.2f}（成本 {summary['cost']:,.2f}"
                       f"{held}）。<br>"
                       f"實現{sign} <b>{summary['pl']:+,.0f}</b> "
                       f"（{summary['pct']:+.2f}%），"
                       f"已扣手續費 {summary['fee']:,.0f}、"
                       f"證交稅 {summary['tax']:,.0f}。")
            else:
                msg = "已賣出，但查不到報價，這筆沒有損益紀錄。"
            return trade_result_response(msg, succeeded=ok)
        else:
            code = normalize_code(request.form.get("code", ""))
            try:
                shares = int(request.form.get("shares", "0"))
                cost = float(request.form.get("cost", "0"))
            except ValueError:
                shares, cost = 0, 0.0
            # 買進手續費直接攤進每股成本，跟券商「成本價」的口徑一致
            # （券商庫存頁顯示的成本價本來就已含買進手續費）。
            # 留空代表你填的成本價已經含手續費了，不再重複加。
            buy_fee = (request.form.get("buy_fee") or "").strip()
            if not code or shares <= 0 or cost <= 0:
                msg = "請填入正確的代號、股數與成本價。"
            else:
                try:
                    bf = float(buy_fee) if buy_fee else 0.0
                except ValueError:
                    bf = 0.0
                if bf > 0:
                    cost = (cost * shares + bf) / shares
                note = (request.form.get("position_note") or "").strip()[:200]
                request_key = (request.form.get("submission_key") or "").strip()
                if not request_key:
                    return trade_result_response("⚠️ 此交易表單版本已過期，本次沒有新增。請重新開啟持股頁後填寫。")
                add_result = add_position(uid, code, shares, cost,
                                  request.form.get("bought_on") or None,
                                  note=note or None, request_key=request_key)
                if add_result is True:
                    _tag_bought(uid, code, request.form.get("position_tag"))
                if add_result == "conflict":
                    return trade_result_response("⚠️ 這份表單先前已送出不同內容，本次沒有新增。請先核對持股與操作日報，再開啟新的交易表單。")
                if not add_result:
                    # commit 回應遺失時資料可能已入帳，不能宣稱「沒有寫入」。
                    return trade_result_response("暫時無法確認這筆記帳結果，資料可能已入帳。請先查看持股與操作日報；保留本表單重試會使用同一筆識別碼，避免重複新增。", pending=True)
                else:
                    if add_result == "duplicate":
                        msg = f"✅ {code} 這筆買進先前已完成記錄；這次是安全確認，沒有重複新增。"
                    else:
                        msg = (f"已新增 {code}（含手續費，每股成本 {cost:,.2f}）。"
                               if bf > 0 else f"已新增 {code}。")
                    # INSERT 與操作日誌已在 add_position 內一併 commit。
                    # 成功後直接回傳輕量確認，避免再同步重算整頁行情／圖表；
                    # 若重算期間 Render 重啟，使用者會看到 429，卻無法判斷是否已寫入。
                    return trade_result_response(msg if str(msg).startswith("✅") else "✅ " + msg)

    positions_data_started = time.monotonic()
    # 持股頁原本依序等待 6～7 次資料庫往返與組合走勢（冷快取 2～11 秒）。
    # 只依賴 uid 的讀取改為並行；request.args 先在主執行緒取成純字串。
    _aux_pool = ThreadPoolExecutor(max_workers=3)
    _target_weights_future = _aux_pool.submit(get_portfolio_target_weights, uid)
    _tags_future = _aux_pool.submit(_position_tags, uid)
    positions = merge_positions(get_positions(uid))
    target_weights = _target_weights_future.result()
    _tags, _tag_lists, _own_tags = _tags_future.result()
    # 照組別排：每週、每月、自己取名的、其他；同一組裡大的在前
    _group_rank = {key: 1000 * (20 - n) for n, key in enumerate(["week", "month", *_own_tags])}
    positions_data_done = time.monotonic()
    _positions_fragment_cache_key = None
    if request.method == "GET" and wants_fragment() and request.args.get("refresh") != "1":
        _position_signature = tuple(sorted(
            (str(p.get("code") or ""), str(p.get("shares") or ""), str(p.get("cost") or ""))
            for p in positions))
        _session_token = str(request.args.get("t") or request.cookies.get("stockbot_token") or "")
        _positions_fragment_cache_key = (
            str(uid), _session_token, taiwan_today().isoformat(), _position_signature,
            tuple(sorted((k, tuple(request.args.getlist(k))) for k in request.args.keys()
                         if k not in {"t", "fragment", "_nav"})))
        # 短時間切回持股時先回傳最近完整頁；行情 API 仍會更新即時報價。
        _position_cache_ttl = 180.0 if _is_taiwan_intraday_window() else 600.0
        _cached_positions_body = _web_fragment_cache_get(
            "positions", _positions_fragment_cache_key, _position_cache_ttl)
        if _cached_positions_body is not None:
            _aux_pool.shutdown(wait=False)
            print("⚡ 持股頁命中個人 HTML 快取（持股 %s 檔）" % len(positions), flush=True)
            return respond_page("持股", _cached_positions_body, "positions")
    # 主卡裡的組合 vs 加權指數走勢：和原本的走勢圖同一套報酬計算，只改成主卡內的小圖。
    _trend_future = _aux_pool.submit(portfolio_trend_series_cached, uid)
    _realized_future = _aux_pool.submit(get_realized_trades, uid, 5000)
    _cash_and_ignored_future = _aux_pool.submit(
        lambda: (get_portfolio_cash(uid), get_exright_ignored(uid)))
    if fee_disc is None or min_fee is None:
        fee_disc, min_fee = get_fee_settings(get_profile(uid))
    inst_started = time.monotonic()
    # 持股畫面與賣出表單不可被法人快照的資料庫讀取拖住。股票名稱可由
    # 現有名稱對照／行情快照補足；此處只讀程序已快取資料，不發出同步 DB 查詢。
    inst = dict(_t86_cache.get("data") or {})
    position_code_set = {str(p.get("code") or "").strip() for p in positions}
    inst = {code: value for code, value in inst.items()
            if str(code).strip() in position_code_set}
    inst_done = time.monotonic()

    def sell_form(lot_id, max_shares, code, cur_price, lot_cost, label="賣出"):
        """
        展開式賣出面板。四個欄位都可以自己填，因為只有你知道實際成交的數字；
        賣價預帶目前市價、手續費與稅預帶牌價試算值，方便但可以覆蓋。
        """
        tax_rate = TAX_RATE_ETF if is_etf(code) else TAX_RATE_STOCK
        px = f"{cur_price:.2f}" if cur_price else ""
        gross = (cur_price or 0) * max_shares
        est_fee = round(broker_fee(gross, fee_disc, min_fee)) if gross else 0
        est_tax = round(gross * tax_rate) if gross else 0
        return f"""
<details class="sellbox"><summary>{label}</summary>
<form method="post" action="/web/positions" class="sellpanel">
  {csrf_hidden_input()}
  <input type="hidden" name="action" value="sell">
  <input type="hidden" name="id" value="{html.escape(str(lot_id), quote=True)}">
  <input type="hidden" name="delete_lot_id" value="{html.escape(str(lot_id), quote=True)}">
  <div class="fields">
    <div><label>賣出股數</label>
      <input type="number" name="sell_shares" min="1" max="{max_shares}"
             value="{max_shares}" required></div>
    <div><label>賣出價</label>
      <input type="number" step="0.01" name="sell_price" value="{px}"
             placeholder="{px or '市價'}"></div>
    <div><label>手續費</label>
      <input type="number" step="1" name="fee" placeholder="{est_fee}"></div>
    <div><label>證交稅</label>
      <input type="number" step="1" name="tax" placeholder="{est_tax}"></div>
    <div><label>賣出理由（選填）</label>
      <select name="sell_reason">
        <option value="">未填</option>
        {"".join(f'<option value="{r}">{r}</option>' for r in SELL_REASONS)}
      </select></div>
  </div>
  <p class="sell-weight" data-trade-weight hidden><span>這檔占比</span><b data-home-sensitive></b></p>
  <div class="row-actions">
    <a class="cancel-link" href="/web/positions" data-no-busy="1">返回／取消</a>
    <button type="submit">確認賣出</button>
  </div>
  <div class="sell-hint">
    成本 {lot_cost:,.2f}／股，全部賣出 {max_shares:,} 股。
    手續費留空依你的費率設定估算，證交稅留空依商品類型估算（{est_fee:,} 與 {est_tax:,}）；
    填入對帳單上的實際金額，已實現損益才會跟券商對得起來。<br>
    賣出理由不影響任何計算，只用於之後回顧「哪一種理由的賣出事後看是對的」。
  </div>
</form>
</details>"""

    def delete_form(lot_id, name, lot=None):
        # 額外帶上這筆 lot 的內容；若手機上拿到的是舊 fragment，後端仍能
        # 在「代號＋股數＋成本」唯一匹配時安全地找到正確那筆。
        lot = lot or {}
        code = html.escape(str(lot.get("code") or ""), quote=True)
        shares = int(lot.get("shares") or 0)
        cost = float(lot.get("cost") or 0)
        return (f'<form method="post" style="display:inline;margin:0" '
                f'data-confirm="這筆持股會整筆移除，不會記入已實現損益。" data-confirm-title="刪除 {html.escape(str(name), quote=True)}？" '
                f'data-confirm-ok="刪除" data-confirm-danger onsubmit="return !!window.StockBotConfirm||confirm(this.dataset.confirm)">'
                f'{csrf_hidden_input()}'
                f'<input type="hidden" name="action" value="delete_exact">'
                f'<input type="hidden" name="delete_lot_id" value="{lot_id}">'
                f'<input type="hidden" name="id" value="{lot_id}">'
                f'<input type="hidden" name="delete_code" value="{code}">'
                f'<input type="hidden" name="delete_shares" value="{shares}">'
                f'<input type="hidden" name="delete_cost" value="{cost:.4f}">'
                f'<input type="hidden" name="delete_bought_on" value="{html.escape(str(lot.get("bought_on") or ""), quote=True)}">'
                f'<input type="hidden" name="delete_note" value="{html.escape(str(lot.get("note") or ""), quote=True)}">'
                f'<input type="hidden" name="delete_created_at" value="{html.escape(str(lot.get("created_at") or ""), quote=True)}">'
                f'<button class="del" type="submit">刪除</button></form>')

    def sell_all_form(p, name, cur_price):
        """
        整檔一次賣出。分批買進的股票原本每一筆都要各自展開面板送一次表單，
        9 筆就要操作 9 次，但券商實際上是一次賣掉的。

        後端仍逐筆結算（各筆用自己的成本算已實現損益），
        所以分批的歷史與損益都不會失真，只是操作合併成一次。
        """
        code = p["code"]
        total = int(p.get("shares") or 0)
        tax_rate = TAX_RATE_ETF if is_etf(code) else TAX_RATE_STOCK
        px = f"{cur_price:.2f}" if cur_price else ""
        gross = (cur_price or 0) * total
        est_fee = round(broker_fee(gross, fee_disc, min_fee)) if gross else 0
        est_tax = round(gross * tax_rate) if gross else 0
        return f'''
<details class="sellbox sellbox-all"><summary>全部賣出（{len(p.get("lots", []))} 筆・<span data-home-sensitive>{total:,} 股</span>）</summary>
<form method="post" action="/web/positions" class="sellpanel">
  {csrf_hidden_input()}
  <input type="hidden" name="action" value="sell_all">
  <input type="hidden" name="code" value="{html.escape(str(code), quote=True)}">
  {f'<div class="sell-slide"><output>左右拖曳選股數</output><input type="range" min="0" max="{min(10, total)}" step="1" value="0" data-sell-slide="{total}" aria-label="拖曳選賣出股數"></div>' if total > 1 else ''}
  <div class="fields">
    <div><label>賣出股數</label>
      <input type="number" name="sell_shares" min="1" max="{total}" step="1" inputmode="numeric" placeholder="最多 {total:,} 股" required></div>
    <div><label>賣出價</label>
      <input type="number" step="0.01" inputmode="decimal" name="sell_price" placeholder="{px}"></div>
    <div><label>手續費</label>
      <input type="number" step="1" inputmode="numeric" name="fee" placeholder="{est_fee}"></div>
    <div><label>證交稅</label>
      <input type="number" step="1" inputmode="numeric" name="tax" placeholder="{est_tax}"></div>
    <div><label>賣出理由（選填）</label>
      <select name="sell_reason">
        <option value="">未填</option>
        {"".join(f'<option value="{r}">{r}</option>' for r in SELL_REASONS)}
      </select></div>
  </div>
  <p class="sell-weight" data-trade-weight hidden><span>這檔占比</span><b data-home-sensitive></b></p>
  <button type="submit">確認賣出指定股數</button>
  <div class="sell-hint">
    會先賣出最早買進的批次（FIFO）；若指定股數跨越多筆，系統會依各筆成本分別計算已實現損益。
    手續費與證交稅會依本次賣出股數分攤，總額等於你填的數字；
    留空就先估算整筆費稅，再按股數分攤（{est_fee:,} 與 {est_tax:,}）。<br>
    已實現損益仍以各筆自己的成本計算，分批紀錄不會消失。
  </div>
</form>
</details>'''

    def lots_html(p, name, cur_price):
        """單筆就一組賣出面板＋刪除鍵；分批買進則每一筆各自可賣出或刪除。"""
        lots = p.get("lots", [])
        if not lots:
            return ""
        # 持股頁新版：單筆也放進「N 筆買進批次」面板，由卡片上的連結開啟。
        items = "".join(
            f'<div class="lot">'
            f'<span class="num" data-home-sensitive>{l["shares"]:,}</span> 股　'
            f'成本 <span class="num" data-home-sensitive>{l["cost"]:,.2f}</span>　'
            f'{l["bought_on"].strftime("%Y/%m/%d") if l["bought_on"] else "未填日期"}'
            f'<div class="lot-actions">{delete_form(l["id"], name, l)}</div>'
            f'</div>' for l in lots)
        return (sell_all_form(p, name, cur_price)
                + f'<details class="lots"><summary>{len(lots)} 筆買進批次</summary>'
                  f'{items}</details>')

    rows_html, total_value, total_cost = [], 0.0, 0.0
    allocation_items = []
    import stock_page
    import watch_groups
    _p4_marks = _cached_stock_marks([str(p["code"]) for p in positions])
    _cautions = _caution_flags()
    enriched = []
    # 主頁抓 3mo 日線：這已足夠計算近 60 日位階／均線，且能直接重用
    # 首頁剛取得的同代號報價快取；原本使用 1d 會建立另一份 cache key，
    # 從首頁切到持股時又重新打 Yahoo，容易把切頁拖到 20～30 秒。
    quote_started = time.monotonic()
    # 先用首頁／持股共用的持久 3mo 序列組頁，不讓 Yahoo/MIS 慢回應阻塞切頁；
    # 盤中現價由頁面下方的 /web/api/positions/quotes 立即局部更新。
    _position_codes = [p["code"] for p in positions]
    price_map = _get_homepage_prices_cached(uid, _position_codes, refresh_official=False)
    quote_done = time.monotonic()
    for p in positions:
        price = price_map.get(p["code"])
        if price:
            value = price["close"] * p["shares"]
            cost_total = p["cost"] * p["shares"]
            total_value += value
            total_cost += cost_total
            enriched.append((p, price, value, cost_total))
        else:
            enriched.append((p, None, 0.0, p["cost"] * p["shares"]))
            total_cost += p["cost"] * p["shares"]

    # 今日損益和今日頁、LINE 用同一個算法（今天買賣的部分按成交價切開）。
    try:
        _today_logs = get_position_change_logs(uid, 5000, trade_date=taiwan_today())
    except Exception:
        _today_logs = []
    _day_quotes = dict(price_map)
    _sold_out = sorted({str(log["code"]) for log in _today_logs if log["shares_delta"] < 0}
                       - set(map(str, _position_codes)))
    if _sold_out:
        try:
            _day_quotes.update(_fetch_twse_mis_quotes(_sold_out, force_refresh=False, quick_mode=True))
        except Exception:
            pass
    _day_by_code, total_day_pl, _p3_day_base = day_pl_by_code(positions, _day_quotes, _today_logs)

    total_fee = sum(
        net_profit(p["code"], p["shares"], p["cost"], pr["close"],
                   p.get("lots"), fee_disc, min_fee)[2]
        for p, pr, _v, _c in enriched if pr)

    # 上面資產配置長條的占比含現金；有現金時卡片把兩個數字都寫出來，才不會看起來對不起來。
    try:
        _cash_for_weight = float(_cash_and_ignored_future.result()[0] or 0)
    except Exception:
        _cash_for_weight = 0.0

    def weight_all_html(value):
        if _cash_for_weight <= 0 or not value:
            return ""
        return (f'（含現金占 <b data-position-weight-all data-home-sensitive>'
                f'{value / (total_value + _cash_for_weight) * 100:.1f}%</b>）')

    for p, price, value, cost_total in sorted(
            enriched, key=lambda x: x[2], reverse=True):
        name = stock_display_name(p["code"], inst,
                                  price["name"] if price else None)
        weight = (value / total_value * 100) if total_value else 0
        if price and value > 0 and total_value > 0:
            allocation_items.append({"code": str(p["code"]), "name": str(name), "value": value})
        target_pct = target_weights.get(str(p.get("code") or ""))
        if target_pct is None:
            target_line_html = '<div class="position-target-summary"><span>目標權重</span><b>尚未設定</b></div>'
        else:
            deviation = weight - target_pct
            deviation_label = (f"高於目標 {deviation:.1f} 個百分點" if deviation > 0.05
                               else f"低於目標 {abs(deviation):.1f} 個百分點" if deviation < -0.05
                               else "符合目標")
            deviation_class = "over" if deviation > 0.05 else "under" if deviation < -0.05 else "on-target"
            target_line_html = (f'<div class="position-target-summary"><span>目標權重</span>'
                                f'<b data-home-sensitive>{target_pct:.1f}%</b><em class="{deviation_class}" data-home-sensitive>{deviation_label}</em></div>')
        if price:
            gross_pl = (price["close"] - p["cost"]) / p["cost"] * 100
            net_amt, pl, cost_fee = net_profit(
                p["code"], p["shares"], p["cost"], price["close"],
                p.get("lots"), fee_disc, min_fee)
            pl = pl if pl is not None else gross_pl
            day_pl = _day_by_code.get(str(p["code"]), 0.0)
            net_amt = net_amt if net_amt is not None else (value - cost_total)
            held = ((taiwan_now().date() - p["bought_on"]).days
                    if p["bought_on"] else None)
            quote_stamp = html.escape(str(price.get("source") or "最近有效行情"))
            if price.get("updated_at"):
                quote_stamp += "・" + html.escape(str(price.get("updated_at")))
            if price.get("_history_cache_stale"):
                quote_stamp += "・歷史序列快取，更新中"
            net_pct_text = fmt_pct(pl)
            gross_pct_text = fmt_pct(gross_pl)
            _lot_dates = [lot.get("bought_on") for lot in (p.get("lots") or [])
                          if lot.get("bought_on")]
            _last_position_trade = max(_lot_dates) if _lot_dates else p.get("bought_on")
            _last_position_trade_text = (_last_position_trade.strftime("%Y/%m/%d")
                                         if hasattr(_last_position_trade, "strftime")
                                         else str(_last_position_trade or "未提供"))
            day_cls = 'up' if day_pl >= 0 else 'down'
            net_cls = 'up' if net_amt >= 0 else 'down'
            limit_state = None
            limit_known = bool(price.get("limit_known")) and (
                price.get("close_date") == taiwan_today().strftime("%Y%m%d") and
                (price.get("close_is_final") or price.get("has_live_trade_price")))
            if limit_known:
                try:
                    limit_state = "none"
                    if price.get("limit_up") and abs(float(price["close"]) - float(price["limit_up"])) < 0.001:
                        limit_state = "up"
                    elif price.get("limit_down") and abs(float(price["close"]) - float(price["limit_down"])) < 0.001:
                        limit_state = "down"
                except (TypeError, ValueError):
                    limit_state = None
            else:
                limit_state = price_limits.state(price.get("close"), price.get("pct"), p["code"]) or None
            quote_stamp_safe = quote_stamp
            code_attr = html.escape(str(p['code']), quote=True)
            lot_count = len(p.get("lots") or []) or 1
            actions = f"""<div class="position-card-actions">
      <div class="p4-actions"><button type="button" class="p3-buy" data-p2-buy="{code_attr}">買進</button><button type="button" class="p2-sell-action" data-p2-sell>賣出</button><a href="/web/stock-analysis?code={code_attr}" data-app-nav="1">個股概況</a><button type="button" data-p4-more aria-expanded="false">明細</button></div>
      <div data-wg-tag="{code_attr}"></div>
      <div class="p4-more" hidden>
        <p class="p3-stamp">市值 <b data-position-value data-home-sensitive>{value:,.0f}</b>・占持股 <b data-position-weight data-home-sensitive>{weight:.1f}%</b>{weight_all_html(value)}<br><span class="position-quote-stamp" data-position-stamp="1">{quote_stamp_safe}</span></p>
        <div class="p3-links"><button type="button" data-p3-open="trend">損益走勢</button><button type="button" data-p3-open="chipdist">套牢籌碼</button><button type="button" data-p3-open="lots">{lot_count} 筆買進</button></div>
      </div>
      <details class="disclosure trend" data-code="{code_attr}" ontoggle="window.loadPositionTrend(this)">
        <summary>損益走勢</summary>
        <div class="trend-body"><div class="sub">展開後載入一年損益走勢…</div></div>
      </details>
      <details class="disclosure chipdist" data-code="{code_attr}" ontoggle="window.loadPositionChips(this)">
        <summary>套牢籌碼分布</summary>
        <div class="chipdist-body"><div class="sub">展開後估算大家的成本…</div></div>
      </details>
      {lots_html(p, name, price['close'])}
    </div>"""
            sheet = _position_sheet(code_attr, html.escape(str(name)), _journal_strip(p) + actions, marks=stock_page.holding_marks(p['code'], is_etf(p['code']), _p4_marks.get(str(p['code']))), day_pl=day_pl, cost=p['cost'])
            rows_html.append(f"""
<article class="position-card p3-card" data-position-code="{code_attr}" data-tag="{_tags.get(str(p['code']), '')}" data-shares="{p['shares']}"
 data-sort-group="{_group_rank.get(_tags.get(str(p['code'])), 0) + weight:.2f}" data-sort-value="{value:.2f}" data-sort-pl="{net_amt:.2f}" data-sort-pct="{pl:.4f}" data-sort-day="{price['pct']:.4f}" data-sort-weight="{weight:.4f}" data-sort-name="{html.escape(str(name), quote=True)}">
  <details class="position-more">
  <summary class="p4-row" aria-label="{html.escape(str(name), quote=True)} 當日走勢與買賣">
    <span class="p4-name{' is-long' if len(str(name)) > 6 else ''}"><h3>{html.escape(str(name))}</h3><small><span data-home-sensitive>{p['shares']:,}</span> 股・均 <span data-home-sensitive>{_plain_price(p['cost'])}</span></small></span>
    <svg class="p4-line" data-p4-line preserveAspectRatio="none" aria-hidden="true"></svg>
    <span class="p4-num"><b class="{day_cls}" data-position-price="1">{_plain_price(price['close'])}</b><em class="{day_cls}{' is-limit-board' if limit_state in ('up', 'down') else ''}" data-position-pct="1" data-limit-state="{limit_state or ''}" data-limit-known="{'1' if limit_known else '0'}" data-limit-label="{'漲停' if limit_state == 'up' else '跌停' if limit_state == 'down' else ''}">{price['pct']:+.2f}%</em></span>
    <span class="p4-num"><b class="{net_cls}" style="--n:{len(f'{net_amt:+,.0f}')}" data-position-net data-home-sensitive>{net_amt:+,.0f}</b><em class="{net_cls}" data-position-net-pct data-home-sensitive>{net_pct_text}</em></span>
    {caution.line(_cautions.get(str(p['code'])), 'grid-column:1/-1;margin-top:-2px')}
  </summary>
  {sheet}
  </details>
</article>""")
        else:
            _noquote_target = target_weights.get(str(p.get("code") or ""))
            _noquote_target_html = (f'<div class="position-target-summary"><span>目標權重</span><b data-home-sensitive>{_noquote_target:.1f}%</b><em>目前權重待行情確認</em></div>'
                                    if _noquote_target is not None else '<div class="position-target-summary"><span>目標權重</span><b>尚未設定</b><em>目前權重待行情確認</em></div>')
            code_attr = html.escape(str(p['code']), quote=True)
            lot_count = len(p.get("lots") or []) or 1
            actions = f"""<div class="position-card-actions">
      <div class="p4-actions"><button type="button" class="p3-buy" data-p2-buy="{code_attr}">買進</button><button type="button" class="p2-sell-action" data-p2-sell>賣出</button><a href="/web/stock-analysis?code={code_attr}" data-app-nav="1">個股概況</a><button type="button" data-p3-open="lots">{lot_count} 筆買進</button></div>
      {lots_html(p, p['code'], None)}
      <p class="p3-stamp"><span class="flat position-quote-stamp" data-position-stamp="1">暫無可驗證行情</span></p>
    </div>"""
            sheet = _position_sheet(code_attr, code_attr, _journal_strip(p) + actions)
            rows_html.append(f"""
<article class="position-card p3-card position-card-noquote" data-position-code="{code_attr}" data-tag="{_tags.get(str(p['code']), '')}" data-shares="{p['shares']}" data-sort-group="{_group_rank.get(_tags.get(str(p['code'])), 0)}" data-sort-value="0" data-sort-pl="0" data-sort-pct="0" data-sort-day="0" data-sort-weight="0" data-sort-name="{code_attr}">
  <details class="position-more">
  <summary class="p4-row" aria-label="{code_attr} 買賣">
    <span class="p4-name"><h3>{html.escape(str(p['code']))}</h3><small><span data-home-sensitive>{p['shares']:,}</span> 股・均 <span data-home-sensitive>{_plain_price(p['cost'])}</span></small></span>
    <svg class="p4-line" data-p4-line preserveAspectRatio="none" aria-hidden="true"></svg>
    <span class="p4-num"><b data-position-price="1">—</b><em class="flat" data-position-pct="1">查無行情</em></span>
    <span class="p4-num"><b data-position-net data-home-sensitive>—</b><em data-position-net-pct data-home-sensitive></em></span>
  </summary>
  {sheet}
  </details>
</article>""")

    _p2_active_codes = {str(p.get("code") or "").strip() for p in positions}
    try:
        _p2_realized = _realized_future.result()
    except Exception:
        _p2_realized = []
    try:
        _portfolio_cash, _exright_ignored = _cash_and_ignored_future.result()
    except Exception:
        _portfolio_cash, _exright_ignored = None, {}
    _p2_realized_total = sum(float(item.get("realized_pl") or 0) for item in _p2_realized
                             if item.get("realized_pl") is not None)
    _p2_priced_count = sum(1 for _p, _pr, _v, _c in enriched if _pr)
    _p2_valuation_complete = _p2_priced_count == len(positions)
    _p2_quote_stamps = [str(_pr.get("updated_at")) for _p, _pr, _v, _c in enriched
                        if _pr and _pr.get("updated_at")]
    _p2_last_quote = max(_p2_quote_stamps) if _p2_quote_stamps else "最近有效行情"
    pl_total = (((total_value - total_fee - total_cost) / total_cost * 100)
                if total_cost else None)
    pl_total_text = f"{pl_total:+.2f}%" if pl_total is not None else "—"
    try:
        _p3_series = _trend_future.result() or {}
    except Exception as exc:
        print(f"⚠️ 持股頁組合走勢載入失敗: {exc}")
        _p3_series = {}
    _p3_net_total = total_value - total_cost - total_fee
    _p3_day_pct = (total_day_pl / _p3_day_base * 100) if _p2_valuation_complete and _p3_day_base > 0 else None
    _p3_series_json = json.dumps(_p3_series, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    totals = f"""
<section class="p4-sum" data-home-privacy-card data-home-privacy-label="持股金額與損益">
  <div class="p4-sum-top"><div class="total-label">{'已確認市值' if not _p2_valuation_complete else '總市值'}</div><button type="button" class="positions-privacy-toggle" data-home-privacy-toggle aria-label="隱藏持股金額與損益" title="隱藏持股金額與損益" aria-pressed="false">
         <svg class="eye-open" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3.2"/></svg>
         <svg class="eye-closed" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18M10.7 5.2A10.8 10.8 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3 3.8M6.2 6.5C3.5 8.4 2 12 2 12s3.5 7 10 7a10.5 10.5 0 0 0 4-.8M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>
       </button></div>
  <div class="p3-hero-value"><span class="total-value num" data-fugle-total="value" data-home-sensitive data-home-original="{total_value:,.0f}">{f'{total_value:,.0f}' if _p2_priced_count else '—'}</span><small>元</small></div>
  {_total_spark(_p3_series.get("1m"))}
  {'' if _p2_valuation_complete else f'<p class="p4-sum-note">行情已確認 {_p2_priced_count} / {len(positions)} 檔，損益待行情齊全再計算</p>'}
  <div class="p4-sum-grid">
    <div><div class="total-label">今日損益</div>
      <b data-fugle-total="day_pl" data-home-sensitive data-home-original="{total_day_pl:+,.0f}" class="total-value num {('up' if total_day_pl >= 0 else 'down') if _p2_valuation_complete else 'flat'}">{f'{total_day_pl:+,.0f}' if _p2_valuation_complete else '—'}</b>
      <em class="{'up' if (_p3_day_pct or 0) >= 0 else 'down'}" data-home-sensitive data-home-original="{'' if _p3_day_pct is None else f'{_p3_day_pct:+.2f}%'}">{'' if _p3_day_pct is None else f'{_p3_day_pct:+.2f}%'}</em></div>
    <div><div class="total-label">未實現損益</div>
      <b data-fugle-total="net_pl" data-home-sensitive data-home-original="{_p3_net_total:+,.0f}" class="total-value num {('up' if _p3_net_total >= 0 else 'down') if _p2_valuation_complete else 'flat'}">{f'{_p3_net_total:+,.0f}' if _p2_valuation_complete else '—'}</b>
      <em class="total-sub {'up' if (pl_total or 0) >= 0 else 'down'}" data-home-sensitive data-home-original="{f'{pl_total:+.2f}%' if _p2_valuation_complete and pl_total is not None else ''}">{f'{pl_total:+.2f}%' if _p2_valuation_complete and pl_total is not None else ''}</em></div>
  </div>
</section>""" if positions else ""
    trend_panel = f"""<div class="p3-hero">
  <div class="p3-hero-chart" data-p3-chart>
    <script type="application/json" data-p3-series>{_p3_series_json}</script>
    <div class="p3-chart-plot" data-p3-plot>{'' if _p3_series else '<p class="p3-chart-empty">走勢資料累積中，收盤紀錄滿 2 天後會出現。</p>'}</div>
    <div class="p3-chart-dates" data-p3-dates></div>
    <div class="p3-chart-legend" data-p3-legend></div>
    <div class="p3-chart-tabs" role="tablist" aria-label="走勢期間"{'' if _p3_series else ' hidden'}>{''.join(f'<button type="button" role="tab" data-p3-period="{k}" aria-selected="false"{"" if k in _p3_series else " disabled"}>{label}</button>' for k, label in (("1m", "1月"), ("3m", "3月"), ("ytd", "今年"), ("1y", "1年"), ("all", "全部")))}</div>
  </div>
</div>""" if positions else '<p class="p2-empty">有持股之後，這裡會出現你的組合和大盤的走勢。</p>'

    allocation_html = render_position_allocation(
        allocation_items, total_value, sum(p["shares"] > 0 for p in positions),
        _portfolio_cash, reopen=request.method == "POST" and request.form.get("action") == "save_cash",
        total_cost=total_cost if positions else None, realized_total=_p2_realized_total)
    if request.args.get("cash_saved") == "1":
        msg = "現金餘額已儲存"

    # 除權偵測：股價已因除權下跌但股數還沒更新時，損益會顯示成大幅虧損。
    # 只提示不自動改——判斷錯會把使用者的持股資料弄壞，而他不一定馬上發現。
    exright_html = ""
    try:
        detected = detect_exright_adjustments(positions, price_map)
        ignored = _exright_ignored
        # 使用者明確按過「忽略」的同一配股率不會被自動套用。
        # 安全模式：還原價比值只能當作「候選事件」，不是官方配股公告。
        # 不在頁面載入時自動改動持股；歷史事件與未來事件都必須先核對券商實際股數。
        # 避免開啟頁面、快取重算或行情資料修訂時重複／錯誤調整真實持股。
        # 浮點不能用等號比：忽略時存的 2.9842 和這次算出的 2.9843
        # 其實是同一次除權，差 0.001 以內就當作同一筆。
        # 近 30 天已調整過（官方公告自動調整或手動套用）的不再提示，免得重複加股。
        recent_done = _recent_exright_codes(uid) if detected else set()
        found = [x for x in detected
                 if x["code"] not in recent_done
                 and abs((ignored.get(x["code"]) or 0) - x["ratio"]) > 0.001]
        exright_html = render_exright_cards(found, csrf_hidden_input())
        # 存一份給首頁用。首頁的 fast 摘要不抓報價，沒有這份快取就無從提示。
        # 給首頁用的快取寫入不必讓持股頁等待。
        _aux_pool.submit(_save_shared_data_snapshot, _exright_cache_key(uid),
                         {"items": detected}, data_date=taiwan_today())
    except Exception as exc:
        print(f"⚠️ 除權偵測失敗: {exc}")
    finally:
        _aux_pool.shutdown(wait=False)

    holding_card_css = """<style>
.position-card{background:#fff;border:1px solid rgba(31,71,107,.14);border-radius:22px;padding:18px 18px 14px;margin:14px 0;box-shadow:0 10px 28px rgba(27,62,92,.07);overflow:hidden}
.position-card-top{display:flex;justify-content:space-between;gap:14px;align-items:flex-start}
.position-card-title{display:flex;gap:10px;min-width:0;align-items:flex-start}.position-card-title h3{margin:0;font-size:22px;line-height:1.2;color:#173b5d}.position-card-title small{display:block;margin-top:5px;color:#71859a;font-size:12px}.position-card-code{display:inline-flex;align-items:center;justify-content:center;min-width:44px;height:28px;padding:0 8px;border-radius:9px;background:#edf5fb;color:#1e5a86;font-size:12px;font-weight:800}.position-card-price{text-align:right;white-space:nowrap;min-width:0;flex:0 1 auto}.position-card-price b{display:block;font-size:24px;color:#173b5d;line-height:1.05;letter-spacing:-.35px;max-width:100%;overflow:hidden;text-overflow:ellipsis}.position-card-price span{display:block;margin-top:5px;font-size:14px;font-weight:800}.position-card-primary{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:16px 0 10px}.position-card-primary>div,.position-card-grid>div{background:#f7fafc;border-radius:13px;padding:10px}.position-card-primary small,.position-card-grid small{display:block;color:#7a8ea0;font-size:11px;margin-bottom:4px}.position-card-primary b{display:block;font-size:16px;color:#173b5d}.position-card-primary em{display:block;margin-top:2px;font-size:11px;font-style:normal;color:#7a8ea0}.position-card-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}.position-card-grid b{font-size:14px;color:#294e6d;line-height:1.35;word-break:break-word}.position-card-weight{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:8px;margin:12px 0 4px;color:#71859a;font-size:11px}.position-card-weight>div{height:7px;background:#e8eef3;border-radius:99px;overflow:hidden}.position-card-weight i{display:block;height:100%;background:linear-gradient(90deg,#4b88b1,#1d5f88);border-radius:99px}.position-card-weight b{font-size:12px;color:#294e6d}.position-card-actions{margin-top:8px}.position-card-actions>details{border-top:1px solid #edf1f4;padding:10px 0}.position-card-actions summary{color:#2a5b7f;font-weight:700;cursor:pointer}.position-card-noquote{opacity:.9}.position-quote-stamp{font-size:11px!important;color:#7a8ea0!important;font-weight:500!important}
.target-allocation-panel{margin:14px 0 18px;padding:16px;border:1px solid #d8e4ee;border-radius:18px;background:linear-gradient(180deg,#f7fbff,#fff);box-shadow:0 8px 24px rgba(27,62,92,.05)}.target-allocation-head{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;margin-bottom:10px}.target-allocation-head h3{margin:0;color:#173b5d;font-size:18px}.target-allocation-head p{margin:5px 0 0;color:#71859a;font-size:11px;line-height:1.6}.target-allocation-total{flex:0 0 auto;padding:6px 9px;border-radius:999px;background:#edf3f8;color:#526879;font-size:11px;font-weight:800}.target-allocation-total.valid{background:#eaf7ef;color:#087443}.target-allocation-total.invalid{background:#fff2e5;color:#9a651d}.target-allocation-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 14px}.target-allocation-row{display:flex;align-items:center;justify-content:space-between;gap:10px;min-width:0;padding:10px 0;border-top:1px solid #e9eff4}.target-allocation-row>span:first-child{display:flex;flex-direction:column;gap:3px;min-width:0}.target-allocation-row b{font-size:12px;color:#294e6d;line-height:1.4;overflow-wrap:anywhere}.target-allocation-row small{font-size:10px;color:#8998a6}.target-allocation-input{display:flex;align-items:center;gap:4px;flex:0 0 88px}.target-allocation-input input{width:100%;min-width:0;box-sizing:border-box;border:1px solid #cfdce7;border-radius:9px;background:#fff;padding:9px 7px;text-align:right;font:inherit;font-size:14px;font-weight:800;color:#173b5d}.target-allocation-input i{font-style:normal;color:#71859a;font-size:12px}.target-allocation-foot{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:12px;padding-top:12px;border-top:1px solid #dfe8ef;color:#526879;font-size:12px}.target-allocation-foot button{border:0;border-radius:11px;background:#1e5f8a;color:#fff;padding:11px 14px;font-size:12px;font-weight:850;white-space:nowrap}.target-allocation-foot button:disabled{opacity:.45}.target-allocation-hint{margin:8px 0 0;color:#71859a;font-size:11px;line-height:1.5}.target-allocation-hint.error{color:#b45309}.target-allocation-hint.valid{color:#087443}.position-target-summary{display:flex;flex-wrap:wrap;align-items:center;gap:7px 10px;margin:8px 0;padding:9px 10px;border-radius:10px;background:#f5f9fc;border:1px solid #e1eaf1;color:#71859a;font-size:11px}.position-target-summary b{color:#294e6d;font-size:13px}.position-target-summary em{font-style:normal;font-weight:800}.position-target-summary .over{color:#b45309}.position-target-summary .under{color:#0b6f9e}.position-target-summary .on-target{color:#087443}
.bot-virtual-card{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;background:linear-gradient(135deg,#eff7fc,#f8fbfd);border:1px solid #d8e8f2;border-radius:16px;padding:12px;margin-bottom:10px}.bot-virtual-card small{display:block;color:#71859a;font-size:10px}.bot-virtual-card b{display:block;margin-top:3px;color:#173b5d;font-size:15px}.bot-virtual-card .up{color:#16814c}.bot-virtual-card .down{color:#c63b3b}
@media(max-width:520px){.position-card{border-radius:19px;padding:15px}.position-card-title h3{font-size:20px}.position-card-price{min-width:0;max-width:44%;}.position-card-price b{font-size:23px;letter-spacing:-.4px}.position-card-price span{font-size:13px}.position-card-primary{grid-template-columns:repeat(3,minmax(0,1fr))!important;gap:6px!important}.position-card-primary>div:last-child{grid-column:auto}.bot-virtual-card{grid-template-columns:1fr}.position-card-grid{grid-template-columns:1fr 1fr}}
.position-more{margin-top:8px;border-top:1px solid #edf1f4}.position-more>summary{list-style:none;cursor:pointer;padding:11px 2px 9px;color:#2a5b7f;font-size:12px;font-weight:800;display:flex;align-items:center;justify-content:space-between}.position-more>summary::-webkit-details-marker{display:none}.position-more>summary:after{content:'＋';font-size:16px;font-weight:500;color:#8294a6}.position-more[open]>summary:after{content:'−'}.position-detail-body{padding:2px 0 4px}.position-card-grid{margin-top:8px!important}.position-card-actions{margin-top:8px!important}.position-card-primary>div{min-width:0!important;min-height:58px!important;display:flex!important;flex-direction:column!important;justify-content:center!important}.position-card-primary b{font-size:17px!important;line-height:1.15!important;overflow-wrap:anywhere}
@media(max-width:520px){.position-card-primary>div{padding:8px 6px!important;min-height:54px!important;border-radius:11px!important}.position-card-primary small{font-size:10px!important;white-space:nowrap}.position-card-primary b{font-size:14px!important}}
.position-card{position:relative;border-left:4px solid #d9e3ec;transition:border-color .2s,box-shadow .2s;background:#fff}.position-card:has(.position-card-primary .up){border-left-color:#d93025}.position-card:has(.position-card-primary .down){border-left-color:#0b8f55}.position-card .up{color:#d93025!important}.position-card .down{color:#0b8f55!important}.position-factors{margin-top:10px;border-top:1px solid #edf1f4;padding-top:2px}.position-factors>summary{list-style:none;cursor:pointer;padding:11px 2px 9px;color:#2a5b7f;font-size:13px;font-weight:850;display:flex;align-items:center;justify-content:space-between}.position-factors>summary::-webkit-details-marker{display:none}.position-factors>summary:after{content:'＋';font-size:17px;font-weight:500;color:#8294a6}.position-factors[open]>summary:after{content:'−'}.position-factors-body{padding:4px 0 10px}.position-factor-loading,.position-factor-empty{padding:11px 12px;border:1px dashed #d7e2ea;border-radius:11px;background:#f8fafc;color:#71808f;font-size:12px;line-height:1.6}.position-factor-overview{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:11px 12px;border-radius:12px;background:#f5f9fc;border:1px solid #dfe9f1;margin-bottom:9px}.position-factor-overview small{display:block;color:#71808f;font-size:10px}.position-factor-overview b{display:block;margin-top:2px;color:#173b5d;font-size:22px;line-height:1}.position-factor-overview em{font-style:normal;color:#607789;font-size:11px;line-height:1.45;text-align:right}.position-factor-list{display:grid;gap:7px}.position-factor-item>summary{list-style:none;cursor:pointer}.position-factor-item>summary::-webkit-details-marker{display:none}.position-factor-item>summary b{white-space:nowrap}.position-factor-item[open]>summary b{ }.position-factor-details{margin-top:8px;padding:9px 10px;border-top:1px solid rgba(120,140,155,.18);background:rgba(255,255,255,.62);border-radius:8px;color:#526879;font-size:11px;line-height:1.7}.position-factor-details>div{margin:2px 0}.position-factor-details b{color:#244f70;font-weight:900}.position-factor-item.strong .position-factor-details{background:#fffafa}.position-factor-item.weak .position-factor-details{background:#f7fcf8}.position-factor-item.mid .position-factor-details{background:#fffdf8}.position-factor-item{padding:9px 10px;border:1px solid #e4ebf0;border-radius:10px;background:#fff}.position-factor-head{display:flex;align-items:center;justify-content:space-between;gap:8px}.position-factor-head span{font-size:12px;font-weight:850;color:#294e6d}.position-factor-head b{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}.position-factor-track{height:8px;margin-top:6px;background:#e9eff3;border-radius:99px;overflow:hidden}.position-factor-track i{display:block;height:100%;border-radius:99px}.position-factor-item.strong .position-factor-head b{color:#1f638f}.position-factor-item.strong .position-factor-track i{background:#2d78a8}.position-factor-item.mid .position-factor-head b{color:#a66b18}.position-factor-item.mid .position-factor-track i{background:#d59a37}.position-factor-item.neutral .position-factor-head b{color:#667788}.position-factor-item.neutral .position-factor-track i{background:#91a2af}.position-factor-item.weak .position-factor-head b{color:#a14d4d}.position-factor-item.weak .position-factor-track i{background:#c56b6b}.position-factor-note{margin:8px 0 0;padding:9px 10px;border-radius:9px;background:#f8fafc;color:#526879;font-size:11px;line-height:1.6}.position-factor-note b{color:#244f70}.position-live-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#12a150;margin-right:5px;vertical-align:1px;box-shadow:0 0 0 3px rgba(18,161,80,.12)}.position-factor-source{margin-top:7px;color:#8997a4;font-size:10px}.position-factor-status{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.position-factor-status span{padding:4px 7px;border-radius:999px;font-size:10px;font-weight:800;background:#eef4f8;color:#45647a}.position-factor-status span.good{background:#fff0f0;color:#c62828}.position-factor-status span.warn{background:#fff4e4;color:#9a651d}.position-factor-status span.weak{background:#eaf4ef;color:#087443}.position-factor-legend{display:flex;flex-wrap:wrap;gap:5px 9px;padding:0 2px 8px;color:#71808f;font-size:10px;line-height:1.4}.pf-dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:3px;vertical-align:-1px}.pf-dot.strong{background:#d93025}.pf-dot.mid{background:#d59a37}.pf-dot.weak{background:#0b8f55}.pf-dot.neutral{background:#d8dee3}.position-factor-item.strong{border-color:#efc3c3;background:#fff5f5}.position-factor-item.strong .position-factor-head b{color:#c62828}.position-factor-item.strong .position-factor-track i{background:#d93025}.position-factor-item.mid{border-color:#f1d8a7;background:#fffaf0}.position-factor-item.mid .position-factor-head b{color:#9a651d}.position-factor-item.mid .position-factor-track i{background:#d59a37}.position-factor-item.neutral{border-color:#d9e1e8;background:#f8fafc}.position-factor-item.weak{border-color:#bfe3cf;background:#f3fbf6}.position-factor-item.weak .position-factor-head b{color:#087443}.position-factor-item.weak .position-factor-track i{background:#0b8f55}.position-factor-note{border-left:4px solid #52718d}.position-factor-note b{color:#244f70}

/* V37: holdings read as one native portfolio list; keep every detail/action available on expand. */
body #app-page-content .rows[data-sb-has~="card"]{display:block!important;margin:8px 0 18px!important;padding:0 14px!important;border-radius:18px!important;background:#fff!important;border:1px solid #E4E9ED!important;box-shadow:0 3px 12px rgba(25,48,68,.035)!important;overflow:hidden!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card{display:block!important;margin:0!important;padding:15px 2px 11px!important;border:0!important;border-bottom:1px solid #E7EBEE!important;border-radius:0!important;background:transparent!important;box-shadow:none!important;overflow:visible!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card:last-child{border-bottom:0!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card:has(.position-card-primary .up),body #app-page-content .rows[data-sb-has~="card"] .position-card:has(.position-card-primary .down){border-left:0!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-top{align-items:center!important;gap:8px!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-title h3{font-size:18px!important;color:#182F42!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-code{min-width:42px!important;height:26px!important;border-radius:8px!important;background:#EFF3F5!important;color:#466173!important;font-size:11px!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-price b{font-size:20px!important;color:#20384B!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary{margin:11px 0 4px!important;padding:8px 0!important;gap:0!important;border-top:1px solid #EEF1F3!important;border-bottom:1px solid #EEF1F3!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary>div{min-height:0!important;padding:3px 7px!important;border-radius:0!important;background:transparent!important;border-left:1px solid #EEF1F3!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary>div:first-child{border-left:0!important;padding-left:0!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary small{font-size:10px!important;color:#82909A!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary b{font-size:14px!important;color:#263F52!important}
body #app-page-content .rows[data-sb-has~="card"] .position-more{margin-top:2px!important;border-top:0!important}
body #app-page-content .rows[data-sb-has~="card"] .position-more>summary{padding:7px 0 2px!important;font-size:11px!important;color:#587488!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-grid>div{border-radius:9px!important;background:#F6F8F9!important}
@media(max-width:520px){body #app-page-content .rows[data-sb-has~="card"]{padding:0 11px!important;border-radius:15px!important}body #app-page-content .rows[data-sb-has~="card"] .position-card{padding-top:13px!important}body #app-page-content .rows[data-sb-has~="card"] .position-card-title h3{font-size:17px!important}body #app-page-content .rows[data-sb-has~="card"] .position-card-price b{font-size:19px!important}body #app-page-content .rows[data-sb-has~="card"] .position-card-primary>div{padding:3px 5px!important}}

.position-submit-progress-backdrop{position:fixed;inset:0;background:rgba(18,38,56,.42);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);z-index:100000;display:flex;align-items:center;justify-content:center;padding:20px;box-sizing:border-box}
.position-submit-progress-card{width:min(390px,100%);background:#fff;border:1px solid rgba(31,71,107,.12);border-radius:24px;box-shadow:0 24px 70px rgba(14,36,55,.28);padding:24px 22px 22px;text-align:center;animation:positionProgressIn .2s cubic-bezier(.22,.8,.26,1)}
@keyframes positionProgressIn{from{transform:translateY(10px);opacity:0}to{transform:translateY(0);opacity:1}}
.position-submit-progress-icon{width:52px;height:52px;margin:0 auto 12px;border-radius:17px;background:#edf5fb;color:#1e5f8a;display:flex;align-items:center;justify-content:center;font-size:24px;font-weight:900;animation:positionProgressPulse 1.2s ease-in-out infinite}
@keyframes positionProgressPulse{0%,100%{transform:scale(1)}50%{transform:scale(1.06)}}
.position-submit-progress-card h3{margin:0;color:#173b5d;font-size:19px}.position-submit-progress-card p{margin:6px 0 16px;color:#7a8ea0;font-size:12px;line-height:1.5}
.position-submit-progress-track{height:9px;border-radius:999px;background:#e7eef5;overflow:hidden}.position-submit-progress-bar{height:100%;width:12%;max-width:100%;border-radius:999px;background:linear-gradient(90deg,#3d78b5,#6da8ef);transition:width .42s cubic-bezier(.22,.8,.26,1);box-shadow:0 2px 8px rgba(61,120,181,.2)}
.position-submit-progress-bar.is-waiting{width:38%!important;max-width:none;animation:positionSubmitWaiting 1.05s ease-in-out infinite alternate}
@keyframes positionSubmitWaiting{from{transform:translateX(0)}to{transform:translateX(145%)}}
@media(prefers-reduced-motion:reduce){.position-submit-progress-bar.is-waiting{animation:none;transform:none}}
.position-submit-progress-percent{display:none!important}
.sell-weight{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px;margin:10px 0;padding:10px 13px;border-radius:12px;border:1px solid rgba(127,150,170,.3);font-size:12px}.sell-weight[hidden]{display:none}.sell-weight b{margin-left:auto;font-size:16px;font-variant-numeric:tabular-nums}
.position-confirm-backdrop{position:fixed;inset:0;background:rgba(18,38,56,.48);backdrop-filter:blur(5px);-webkit-backdrop-filter:blur(5px);z-index:99999;display:flex;align-items:flex-end;justify-content:center;padding:0;box-sizing:border-box;animation:positionConfirmDim .28s cubic-bezier(.22,.8,.26,1)}
.position-confirm-modal{width:min(520px,100%);background:#fff;border:0;border-radius:24px 24px 0 0;max-height:92dvh;padding-bottom:env(safe-area-inset-bottom,0px);box-sizing:border-box;box-shadow:0 -12px 44px rgba(14,36,55,.28);overflow:auto;animation:positionConfirmIn .28s cubic-bezier(.22,.8,.26,1)}
@keyframes positionConfirmIn{from{transform:translateY(100%)}to{transform:translateY(0)}}
@keyframes positionConfirmDim{from{opacity:0}}
@media(prefers-reduced-motion:reduce){.position-confirm-backdrop,.position-confirm-modal{animation:none}}
.position-confirm-head{padding:20px 20px 14px;border-bottom:1px solid #edf1f4;display:flex;align-items:center;gap:12px}
.position-confirm-icon{width:42px;height:42px;border-radius:14px;background:#edf5fb;color:#1e5a86;display:flex;align-items:center;justify-content:center;font-size:21px;font-weight:900;flex:0 0 auto}
.position-confirm-head h3{margin:0;color:#173b5d;font-size:19px;line-height:1.25}.position-confirm-head p{margin:4px 0 0;color:#7a8ea0;font-size:12px}
.position-confirm-body{padding:16px 20px 8px}.position-confirm-stock{padding:12px 14px;border-radius:15px;background:#f6f9fc;border:1px solid #e1eaf1;margin-bottom:12px}.position-confirm-stock b{display:block;color:#173b5d;font-size:18px}.position-confirm-stock span{display:block;margin-top:3px;color:#71859a;font-size:11px}
.position-confirm-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}.position-confirm-item{background:#fafbfd;border:1px solid #edf1f4;border-radius:12px;padding:10px 11px;min-width:0}.position-confirm-item small{display:block;color:#7a8ea0;font-size:10px;margin-bottom:4px}.position-confirm-item b{display:block;color:#294e6d;font-size:14px;line-height:1.35;overflow-wrap:anywhere}.position-confirm-warning{margin:12px 0 6px;padding:10px 12px;border-radius:12px;background:#fff8ed;border:1px solid #f2d9aa;color:#8a631d;font-size:11px;line-height:1.6}
.position-confirm-actions{display:grid;grid-template-columns:1fr 1fr;gap:9px;padding:14px 20px 18px}.position-confirm-actions button{appearance:none;border:0;border-radius:13px;padding:13px 12px;font-size:15px;font-weight:850;cursor:pointer}.position-confirm-cancel{background:#f1f4f7;color:#526879}.position-confirm-actions button{min-height:52px}.position-confirm-submit{background:#1e5f8a;color:#fff;box-shadow:none}.position-confirm-submit.is-sell{background:#C63A32}
@media(max-width:520px){.position-confirm-head{padding:18px 17px 13px}.position-confirm-body{padding:14px 17px 7px}.position-confirm-actions{padding:12px 17px 16px}.position-confirm-grid{gap:7px}.position-confirm-item{padding:9px}.position-confirm-item b{font-size:13px}}
@media(max-width:520px){.target-allocation-panel{padding:13px;border-radius:16px}.target-allocation-list{grid-template-columns:1fr}.target-allocation-head h3{font-size:16px}.target-allocation-row{padding:9px 0}.target-allocation-foot{align-items:stretch;flex-direction:column}.target-allocation-foot button{width:100%;padding:13px}.position-target-summary{gap:5px 8px}}
/* V36: Compact holdings list with a single clear row of key numbers. */
.rows{display:grid;gap:8px}
.position-card{border:1px solid #E2E7EC!important;border-left:3px solid #D7E0E8!important;border-radius:14px!important;padding:13px 14px 10px!important;margin:0!important;box-shadow:none!important;background:#fff!important}
.position-card:has(.position-card-primary .up){border-left-color:#D65A52!important}
.position-card:has(.position-card-primary .down){border-left-color:#15956A!important}
.position-card-top{align-items:center!important;gap:10px!important}
.position-card-title{align-items:center!important;gap:8px!important}
.position-card-code{min-width:40px!important;height:25px!important;border-radius:7px!important;background:#F0F3F6!important;color:#53687A!important;font-size:11px!important}
.position-card-title h3{font-size:17px!important;line-height:1.3!important;color:#20364B!important;font-weight:750!important}
.position-card-title small{font-size:10px!important;color:#7B8996!important;margin-top:3px!important}
.position-card-price b{font-size:20px!important;color:#20364B!important;font-weight:700!important}
.position-card-price span{font-size:12px!important;margin-top:4px!important}
.position-card-primary{gap:0!important;margin:10px 0 2px!important;padding:9px 0 5px!important;border-top:1px solid #EDF0F3!important}
.position-card-primary>div{min-height:0!important;padding:2px 9px!important;background:transparent!important;border-radius:0!important;border-left:1px solid #E7EBEF!important;justify-content:flex-start!important}
.position-card-primary>div:first-child{padding-left:0!important;border-left:0!important}
.position-card-primary small{font-size:10px!important;color:#7B8996!important;margin-bottom:4px!important}
.position-card-primary b{font-size:13px!important;color:#263B4E!important;line-height:1.2!important}
.position-more{margin-top:4px!important;border-top:1px solid #EDF0F3!important}
.position-more>summary{padding:9px 1px 5px!important;color:#5E7284!important;font-size:11px!important;font-weight:650!important}
.position-card-grid>div{padding:9px!important;background:#F7F8FA!important;border-radius:9px!important}
.position-card-weight{margin:10px 0 4px!important}
@media(max-width:520px){
 .position-card{padding:12px 11px 9px!important;border-radius:12px!important}
 .position-card-title h3{font-size:16px!important}
 .position-card-price{max-width:46%!important}
 .position-card-price b{font-size:19px!important}
 .position-card-primary{margin-top:8px!important}
 .position-card-primary>div{padding:2px 6px!important}
 .position-card-primary small{font-size:9px!important}
 .position-card-primary b{font-size:12px!important}
 .position-more>summary{min-height:38px!important;padding-top:8px!important}
}
</style>"""

    # History and the timeline use existing ledgers; the larger log query is
    # intentionally deferred to an authenticated API when the user opens that tab.
    _p2_history_groups = {}
    for _trade in _p2_realized:
        _code = str(_trade.get("code") or "").strip()
        if not _code or _code in _p2_active_codes:
            continue
        _p2_history_groups.setdefault(_code, []).append(_trade)
    _p2_history_rows = []
    for _code, _items in sorted(_p2_history_groups.items(), key=lambda item: str(item[0])):
        _pl = sum(float(item.get("realized_pl") or 0) for item in _items)
        _qty = sum(int(item.get("shares") or 0) for item in _items)
        _last = max((item.get("sold_on") for item in _items if item.get("sold_on")), default=None)
        _p2_history_rows.append(
            f'<li class="p2-event"><span class="p2-event-date">{html.escape(str(_last or "—")[2:].replace("-", "/") or "—")}</span>'
            f'<span class="p2-event-main"><b>{html.escape(stock_display_name(_code))} <em>{html.escape(_code)}</em></b>'
            f'<small>共賣出 {_qty:,} 股・{len(_items)} 筆</small></span>'
            f'<span class="p2-event-value {"up" if _pl >= 0 else "down"}" data-home-sensitive>{_pl:+,.0f}</span></li>')
    _p2_history_html = "".join(_p2_history_rows) or '<li class="p2-empty"><svg viewBox="0 0 48 48" aria-hidden="true"><rect x="9" y="13" width="30" height="24" rx="4"/><path d="M9 21h30M17 13v-3h14v3M18 29l4 4 8-8"/></svg>還沒有賣光的股票。全部賣出後，總共賺賠多少會列在這裡。</li>'

    body = f"""
<link rel="stylesheet" href="/static/portfolio-v2.css?v=positions-5">
<script>/* 換版時還開著的舊畫面沒有這支，補上才不會跑版。 */window.StockBotPageFlags||document.head.appendChild(Object.assign(document.createElement('script'),{{src:'/static/page-flags.js?v=2'}}))</script>
<div id="portfolio-v2" data-marks-after="p4:lines">
<style>{watch_groups.HOLDING_CSS}</style>
<div data-wg-top style="min-height:60px"></div>
<div data-wg-view hidden></div>
{holding_card_css}
{f'<div class="msg">{msg}</div>' if msg else ''}
{exright_html}
{totals}
{allocation_html}
<section class="p2-holdings" aria-label="投資組合持股">
<div class="p3-list-head">
<div class="p2-tabs p3-tabs" role="tablist" aria-label="持股檢視">
 <button type="button" role="tab" aria-selected="true" aria-controls="p2-panel-current" data-p2-view="current">明細<i>{len(positions)}</i></button>
 <button type="button" role="tab" aria-selected="false" aria-controls="p2-panel-trend" data-p2-view="trend">走勢</button>
 <button type="button" role="tab" aria-selected="false" aria-controls="p2-panel-trim" data-p2-view="trim">加減碼</button>
 <button type="button" role="tab" aria-selected="false" aria-controls="p2-panel-history" data-p2-view="history">已出清</button>
 <button type="button" role="tab" aria-selected="false" aria-controls="p2-panel-activity" data-p2-view="activity">交易紀錄</button>
 <button type="button" role="tab" aria-selected="false" aria-controls="p2-panel-risk" data-p2-view="risk">體檢</button>
</div>
<button type="button" class="p2-primary-action p3-add" data-p2-add aria-label="新增交易"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg></button>
</div>
<section class="p2-current-list" id="p2-panel-current" role="tabpanel" data-p2-panel="current">
<div data-wg-mix data-lists="{html.escape(json.dumps(_tag_lists), quote=True)}" data-own="{html.escape(json.dumps(list(_own_tags.items())), quote=True)}" hidden></div>
<div class="p2-holdings-toolbar p3-sort p4-cols" role="group" aria-label="持股排序，預設照市值">
 <button type="button" data-p3-sort="group" aria-pressed="false" hidden>組別</button><button type="button" data-p3-sort="name" aria-pressed="false">商品</button><span>當日走勢</span><button type="button" data-p3-sort="day" aria-pressed="false">現價</button><button type="button" data-p3-sort="pl" aria-pressed="false">損益</button>
 <select id="p2-sort" data-p2-sort aria-label="持股排序" hidden>
 <option value="value">持股市值</option><option value="day">今日漲跌</option><option value="pct">損益百分比</option><option value="name">股票名稱</option><option value="weight">權重由高到低</option><option value="pl">損益金額</option><option value="group">組別</option>
</select></div>
<div class="rows">
{''.join(rows_html) if rows_html else '<div class="empty">還沒有持股。按右上的「＋」，記下第一檔。</div>'}
</div>
{f'<div id="positions-quote-status" class="sub" style="margin:10px 0 0;{"" if _is_taiwan_intraday_window() else "display:none"}">現價約每 5 秒更新一次；暫時讀不到時，先顯示最後一筆價格。</div>' if positions else ''}
{_exdiv_placeholder()}
{'<button type="button" class="p6-copy" data-holdings-copy>複製持股文字</button>' if positions else ''}
</section>
<section class="p4-trend" id="p2-panel-trend" role="tabpanel" data-p2-panel="trend" hidden>{trend_panel}</section>
<section class="p2-history-list" id="p2-panel-history" role="tabpanel" data-p2-panel="history" hidden><ul class="p2-timeline">{_p2_history_html}</ul></section>
<section class="p2-activity-list" id="p2-panel-activity" role="tabpanel" data-p2-panel="activity" hidden><div class="p4-filters"><div class="p2-tabs p2-filter-tabs" role="group" aria-label="交易類型篩選"><button type="button" aria-pressed="true" data-p2-filter="all">全部</button><button type="button" aria-pressed="false" data-p2-filter="buy">買進</button><button type="button" aria-pressed="false" data-p2-filter="sell">賣出</button></div><input type="search" data-p2-search placeholder="名稱或代號" aria-label="搜尋股票"><input type="month" data-p2-month aria-label="月份"></div><ul class="p2-timeline" data-p2-timeline><li class="p2-empty">開啟分頁後載入你的交易紀錄…</li></ul></section>
</section>
{stock_page.MARKS_SCRIPT if positions else ''}
<section class="p5-risk" id="p2-panel-risk" role="tabpanel" data-p2-panel="risk" hidden><div data-risk-check><div data-crash-replay></div></div></section>
<section class="p6-trim" id="p2-panel-trim" role="tabpanel" data-p2-panel="trim" hidden><div data-trim-plan></div></section>

<dialog class="p2-trade-dialog" id="p2-trade-dialog" aria-labelledby="p2-trade-dialog-title">
<section class="p2-trade-sheet">
<header class="p2-trade-sheet-head"><div><h2 id="p2-trade-dialog-title">新增交易</h2><p>只記錄投資組合，不會送出券商委託</p></div><button type="button" class="p2-trade-close" data-p2-close aria-label="關閉新增交易">×</button></header>
<form class="add" method="post" action="/web/positions">
  {csrf_hidden_input()}
  <input type="hidden" name="submission_key" value="{secrets.token_urlsafe(24)}">
  <div class="fields">
    <div><label for="p2-trade-code">股票代號</label>
      <input id="p2-trade-code" name="code" inputmode="numeric" placeholder="2330" required></div>
    <div><label for="p2-trade-shares">股數</label>
      <input id="p2-trade-shares" name="shares" inputmode="numeric" placeholder="1000" required></div>
    <div><label for="p2-trade-cost">成本價</label>
      <input id="p2-trade-cost" name="cost" inputmode="decimal" placeholder="950.5" required></div>
    <div><label for="p2-trade-fee">手續費（可略）</label>
      <input id="p2-trade-fee" name="buy_fee" inputmode="numeric" placeholder="0"></div>
    <div><label for="p2-trade-date">買進日期（可略）</label>
      <input id="p2-trade-date" name="bought_on" type="date"></div>
    <fieldset class="wg-pick" data-wg-pick><legend>放哪一組？</legend>
      <label><input type="radio" name="position_tag" value="week" required><span>每週換</span></label><label><input type="radio" name="position_tag" value="month"><span>每月換</span></label><label><input type="radio" name="position_tag" value="none" checked><span>其他</span></label>
      <button type="button" class="wg-new" data-wg-new>＋ 自己取名</button>
      <div class="wg-name" data-wg-name hidden><input type="text" maxlength="4" placeholder="自己取名，最多 4 個字" aria-label="組別名字" autocomplete="off" enterkeyhint="done"><button type="button">新增</button></div>
      <p data-wg-why aria-live="polite" hidden></p></fieldset>
    <div style="grid-column:1/-1"><label for="p2-trade-note">為什麼買？（可跳過）</label>
      <input id="p2-trade-note" name="position_note" maxlength="200" autocomplete="off" placeholder="一句話就好，賣的時候拿出來對照">
      <div data-tj-chips></div></div>
  </div>
  <div class="p2-trade-preview" aria-live="polite"><span>成交金額<b data-p2-trade-gross>—</b></span><span>手續費<b data-p2-trade-fee-total>—</b></span><strong>預估投入<b data-p2-trade-total>—</b></strong></div>
  <p class="sell-weight" data-trade-weight hidden><span>這檔占比</span><b data-home-sensitive></b></p>
  <button type="submit">確認記錄買進</button>
  <div class="sell-hint">
    直接抄券商庫存頁的「成本價」就好，那個數字已含買進手續費，手續費欄留空即可。<br>
    新增後會同步記入操作日報；若填的是純成交價，在手續費欄填實際金額，會自動攤進每股成本。
  </div>
</form>
</section>
</dialog>
<script src="/static/portfolio-v2.js?v=20261231-2" defer></script>
<script src="/static/trade-weight.js?v=3" defer></script>
<script src="/static/positions-hero.js?v=12" defer></script>
<script src="/static/positions-intraday.js?v=10" defer></script>
<script src="/static/crash-replay.js?v=1" defer></script>
<script src="/static/risk-check.js?v=5" defer></script>
<script src="/static/trim-plan.js?v=3" defer></script>
<script src="/static/holdings-copy.js?v=1" defer></script>
<script src="/static/trade-journal.js?v=1" defer></script>
{price_limits.JS}{live_quotes.JS}
<script src="/static/watch-groups.js?v=8" defer></script>
</div>"""
    body += '''<script>
(function(){
  var targetForm=document.getElementById('target-allocation-form');
  if(targetForm){
    var targetInputs=Array.prototype.slice.call(targetForm.querySelectorAll('input[name^="target_weight_"]'));
    var sumEl=document.getElementById('target-allocation-sum');
    var hintEl=document.getElementById('target-allocation-hint');
    var badgeEl=targetForm.closest('.target-allocation-panel')?.querySelector('[data-target-total]');
    function updateTargetSum(){
      var total=0, complete=true;
      targetInputs.forEach(function(input){var raw=input.value.trim();if(raw===''){complete=false;return;}var n=Number(raw);if(!Number.isFinite(n)||n<0||n>100){complete=false;return;}total+=n;});
      total=Math.round(total*100)/100;
      if(sumEl)sumEl.textContent=total.toFixed(1)+'%';
      var valid=complete&&Math.abs(total-100)<=0.05;
      if(badgeEl){badgeEl.textContent=valid?'合計 100%':(complete?'合計 '+total.toFixed(1)+'%':'待設定');badgeEl.classList.toggle('valid',valid);badgeEl.classList.toggle('invalid',!valid);}
      if(hintEl){hintEl.classList.toggle('valid',valid);hintEl.classList.toggle('error',complete&&!valid);hintEl.textContent=valid?'比例合計為 100%，可以儲存。':(complete?'目前合計 '+total.toFixed(1)+'%，必須等於 100% 才能儲存。':'請填寫所有持股的目標比例，合計必須為 100%。');}
      var submit=targetForm.querySelector('button[type="submit"]');if(submit)submit.disabled=!valid;
      return valid;
    }
    targetInputs.forEach(function(input){input.addEventListener('input',updateTargetSum);});
    targetForm.addEventListener('submit',function(ev){if(!updateTargetSum()){ev.preventDefault();if(hintEl)hintEl.focus();}});
    updateTargetSum();
  }
  function esc(v){return String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\"/g,'&quot;').replace(/'/g,'&#39;')}
  function num(v){var n=Number(String(v||'').replace(/,/g,''));return Number.isFinite(n)?n:null}
  function money(v,digits){var n=num(v);return n==null?'未填':n.toLocaleString('zh-TW',{minimumFractionDigits:digits||0,maximumFractionDigits:digits||0})}
  function shares(v){var n=num(v);return n==null?'未填':n.toLocaleString('zh-TW')+' 股'}
  function showConfirm(form, type){
    var old=document.getElementById('position-confirm-backdrop'); if(old) old.remove();
    var isAdd=type==='add';
    var code=(form.querySelector('[name="code"]')||{}).value||'';
    var card=form.closest('.position-card');
    var stockEl=card?.querySelector('h3');
    if(!code && card) code=card.getAttribute('data-position-code')||card.querySelector('.position-card-code')?.textContent.trim()||'';
    var name=code;
    if(stockEl && !isAdd) name=stockEl.textContent.trim();
    var s=(form.querySelector('[name="shares"], [name="sell_shares"]')||{}).value||'';
    var cost=(form.querySelector('[name="cost"]')||{}).value||'';
    var price=(form.querySelector('[name="sell_price"]')||{}).value||'';
    var fee=(form.querySelector('[name="buy_fee"], [name="fee"]')||{}).value||'';
    var tax=(form.querySelector('[name="tax"]')||{}).value||'';
    var date=(form.querySelector('[name="bought_on"]')||{}).value||'未填';
    var note=(form.querySelector('[name="position_note"]')||{}).value||'';
    var reason=(form.querySelector('[name="sell_reason"]')||{}).value||'';
    var isSwap=type==='swap';
    var title=isAdd?'確認加碼':(isSwap?'確認換股':'確認賣出');
    var subtitle=isAdd?'確認後才會寫入持股與操作日報':(isSwap?'你選擇「換股」，確認後才會執行賣出並寫入交易紀錄':'確認後才會執行賣出並更新持股與交易紀錄');
    var icon=isAdd?'＋':(isSwap?'⇄':'−');
    var weight=window.StockBotTradeWeight?window.StockBotTradeWeight.text(form):'';
    if(window.__stockbotHomePrivacyMasked===true&&weight) weight='******';
    var qty=num(s), unit=isAdd?num(cost):num(price);
    var total=qty && unit ? qty*unit : null;
    var rows=isAdd
      ? [['股數',shares(s)],['成本價',cost?money(cost,2)+'／股':'未填'],['預計金額',total!=null?money(total,0)+' 元':'—'],['買進手續費',fee?money(fee,0)+' 元':'未填／不另加'],['買進日期',date],['為什麼買',note||'沒寫']]
      : [['賣出股數',shares(s)],['賣出價',price?money(price,2)+'／股':'市價／送出後估算'],['成交金額',total!=null?money(total,0)+' 元':'送出後計算'],['手續費',fee?money(fee,0)+' 元':'系統估算'],['證交稅',tax?money(tax,0)+' 元':'系統估算'],['理由',reason||'未填']];
    if(weight) rows.push(['這檔占比',weight]);
    var html='<div class="position-confirm-backdrop" id="position-confirm-backdrop" role="dialog" aria-modal="true">'+
      '<div class="position-confirm-modal">'+
      '<div class="position-confirm-head"><div class="position-confirm-icon">'+icon+'</div><div><h3>'+esc(title)+'</h3><p>'+esc(subtitle)+'</p></div></div>'+
      '<div class="position-confirm-body"><div class="position-confirm-stock"><b>'+esc(name||'股票')+' <span style="font-size:13px;color:#71859a">'+esc(code)+'</span></b><span>'+ (isAdd?'這筆資料將新增為一筆持股':(isSwap?'這筆資料將從目前持股中賣出並記錄換股':'這筆資料將從目前持股中賣出')) +'</span></div>'+
      '<div class="position-confirm-grid">'+rows.map(function(r){return '<div class="position-confirm-item"><small>'+esc(r[0])+'</small><b>'+esc(r[1])+'</b></div>'}).join('')+'</div>'+
      (isAdd?'<div class="position-confirm-warning">送出後會立即寫入持股，並產生一筆加碼操作紀錄。若股數填錯，之後還要再修正，請先確認股數。</div>':'<div class="position-confirm-warning">這筆操作會正式賣出：更新持股、已實現損益與交易紀錄。為避免重複賣出，送出後請等待完成提示，不要重複點擊。</div>')+
      '</div><div class="position-confirm-actions"><button type="button" class="position-confirm-cancel">返回</button><button type="button" class="position-confirm-submit'+(isAdd?'':' is-sell')+'">'+(isAdd?'確認買進':'確認賣出')+'</button></div></div></div>';
    // Native modal dialogs make everything outside their top layer inert.
    // Keep the confirmation and pending feedback inside the active trade sheet.
    var overlayHost=form.closest('dialog[open]') || document.body;
    overlayHost.insertAdjacentHTML('beforeend',html);
    var back=overlayHost.querySelector('#position-confirm-backdrop');
    var cancel=back.querySelector('.position-confirm-cancel');
    var submit=back.querySelector('.position-confirm-submit');
    cancel.onclick=function(){back.remove()};
    back.addEventListener('click',function(e){if(e.target===back) back.remove()});
    var confirmed=false;
    function showSubmitProgress(){
      var isAddAction = isAdd;
      var title = isAddAction ? '正在新增你的持股' : '正在送出你的賣出';
      var sub = isAddAction ? '正在確認資料並寫入持股與操作日報…' : '正在更新持股與交易紀錄…';
      var icon = isAddAction ? '＋' : '✓';
      var wrap=document.createElement('div');
      wrap.className='position-submit-progress-backdrop';
      wrap.innerHTML='<div class="position-submit-progress-card" role="status" aria-live="polite">'+
        '<div class="position-submit-progress-icon">'+icon+'</div>'+
        '<h3>'+esc(title)+'</h3>'+
        '<p class="position-submit-progress-sub">'+esc(sub)+'</p>'+
        '<div class="position-submit-progress-track"><div class="position-submit-progress-bar"></div></div>'+
        '</div>';
      overlayHost.appendChild(wrap);
      var bar=wrap.querySelector('.position-submit-progress-bar');
      var subEl=wrap.querySelector('.position-submit-progress-sub');
      var value=8, finished=false;
      function setProgress(v){ value=Math.max(0,Math.min(100,v)); if(bar){bar.classList.remove('is-waiting');bar.style.width=value+'%';} }
      var timer=null;
      if(bar)bar.classList.add('is-waiting');
      var responseDeadline=setTimeout(function(){
        if(finished)return;
        if(subEl)subEl.textContent='回應時間較長，請先確認持股與操作日報；不要重複送出。';
        var close=document.createElement('button');close.type='button';close.textContent='返回查看原頁面';
        close.onclick=function(){if(wrap.parentNode)wrap.remove();};
        var content=wrap.querySelector('.position-submit-progress-card');if(content)content.appendChild(close);
      },30000);

      if(window.StockBotUI)window.StockBotUI.formState(form,'loading','正在儲存持股與操作日報…');
      form.dataset.uiSubmitting='1';
      var body=new FormData(form);
      // 持股頁可能是以 fragment 動態載入，window.location.href 不一定是 /web/positions。
      // 使用表單自身已保留的 action（含 ?t=），避免 LINE WebView 的 URL token 與 cookie 不一致。
      var submitUrl = form.getAttribute('action') || '/web/positions';
      try {
        var submitUrlObj = new URL(submitUrl, window.location.origin);
        if(!submitUrlObj.searchParams.get('t')) {
          var authToken = new URLSearchParams(window.location.search).get('t') || '';
          if(!authToken) { try { authToken = localStorage.getItem('stockbot_web_token') || ''; } catch(ignore) {} }
          if(authToken) submitUrlObj.searchParams.set('t', authToken);
        }
        submitUrl = submitUrlObj.pathname + submitUrlObj.search;
      } catch(ignore) { submitUrl = '/web/positions'; }
      fetch(submitUrl, {
        method:'POST', body:body, credentials:'same-origin', cache:'no-store',
        headers:{'X-Requested-With':'XMLHttpRequest'}
      }).then(function(resp){
        if(!resp.ok) {
          return resp.text().then(function(text){
            var message = text && text.indexOf('安全驗證已過期') >= 0
              ? '安全驗證已過期，請重新整理後再送出。' : (resp.status>=500?'伺服器暫時忙碌，請稍後再試':resp.status===401||resp.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理');
            throw new Error(message);
          });
        }
        return resp.text().then(function(html){ return {url:resp.url || window.location.href,html:html}; });
      }).then(function(result){
        var url=result.url || '/web/positions';
        var responseHtml=result.html;
        clearTimeout(responseDeadline);
        var responseDoc=new DOMParser().parseFromString(responseHtml,'text/html');
        var responseMessage=responseDoc.querySelector('#app-page-content .msg');
        // 買賣 POST 使用輕量 trade_result_response，不含舊版 .msg；
        // 只檢查 .msg 會把已 commit 的成功結果誤判成未知，讓使用者以為沒送出。
        var tradeResult=responseDoc.querySelector('#app-page-content .p2-trade-result');
        var confirmedSuccess=!!(tradeResult&&tradeResult.classList.contains('success'));
        var confirmedError=!!(tradeResult&&tradeResult.classList.contains('error'));
        if(confirmedError){var rejected=new Error(tradeResult.textContent.trim()||'操作沒有完成。');rejected.confirmedRejection=true;throw rejected;}
        if(tradeResult&&tradeResult.classList.contains('waiting'))throw new Error(tradeResult.textContent.trim());
        if(responseMessage && /失敗|錯誤|不正確|請填|過期|無法|⚠/.test(responseMessage.textContent||'')) throw new Error(responseMessage.textContent);
        if(!responseDoc.getElementById('app-page-content') || (!confirmedSuccess && (!responseMessage || !/已新增|已賣出|✅|成功/.test(responseMessage.textContent||'')))) throw new Error((responseMessage&&responseMessage.textContent)||'未能確認處理結果，請先檢查持股與操作日報。');
        finished=true;
        document.dispatchEvent(new CustomEvent('stockbot:positionschanged'));
        if(timer) clearInterval(timer);
        setProgress(100);
        if(!form.isConnected){if(wrap.parentNode)wrap.remove();if(window.StockBotUI)window.StockBotUI.notify("持股記帳已完成。","success");return;}
        if(window.StockBotTradeCompletion){
          if(wrap.parentNode)wrap.remove();
          window.StockBotTradeCompletion.show({form:form,isBuy:isAddAction,url:submitUrl,message:(tradeResult&&tradeResult.querySelector('p')?tradeResult.querySelector('p').textContent:responseMessage.textContent).trim()});
        }else{
          if(subEl)subEl.textContent=isAddAction?'買進記帳已完成。':'賣出記帳已完成。';
          var done=document.createElement('button');done.type='button';done.textContent='完成';done.onclick=function(){wrap.remove();var dialog=form.closest('dialog');if(dialog&&dialog.open)dialog.close();};wrap.querySelector('.position-submit-progress-card').appendChild(done);
        }
      }).catch(function(err){
        clearTimeout(responseDeadline);
        if(timer) clearInterval(timer);
        if(wrap && wrap.parentNode) wrap.remove();
        if(finished){if(window.StockBotUI)window.StockBotUI.notify("記帳已完成，請核對持股資料。","success");return;}
        confirmed=false; submit.disabled=false;
        delete form.dataset.uiSubmitting;
        var outcomeLabel=err&&err.confirmedRejection?'操作未完成：':'結果待確認：';
        if(window.StockBotUI) window.StockBotUI.formState(form,'error',outcomeLabel+(err && err.message ? err.message : '網路或伺服器回應中斷，資料可能已入帳')+'；請先核對持股與日報。');
        else alert(outcomeLabel+(err && err.message ? err.message : '網路或伺服器回應中斷，資料可能已入帳'));
      });
    }
    function go(){
      if(confirmed) return;
      confirmed=true;
      submit.disabled=true;
      back.remove();
      showSubmitProgress();
    }
    submit.onclick=go;
    setTimeout(function(){cancel.focus()},30);
  }
  if(!window.__positionConfirmBound){
  window.__positionConfirmBound=true;
  document.addEventListener('submit',function(e){
    var form=e.target;
    // 這個監聽掛在 document 上，換頁後還在；排行榜的表單也叫 form.add，所以只認持股的表單。
    if(!form || !form.matches('form.add[action="/web/positions"], form.sellpanel')) return;
    if(form.dataset.uiSubmitting==='1'){e.preventDefault();return;}
    if(form.dataset.confirmed==='1'){delete form.dataset.confirmed;return}
    if(form.matches('form.add')){e.preventDefault();showConfirm(form,'add');return}
    // 所有賣出（不只「換股」）都走同一個確認＋進度流程。
    // 事件在 capture 階段攔截，避免原生表單先送出；showConfirm/go 內另有 confirmed 鎖。
    e.preventDefault();
    var reason=form.querySelector('[name="sell_reason"]');
    showConfirm(form, reason && reason.value==='換股' ? 'swap' : 'sell');
  },true);
  document.addEventListener('keydown',function(e){
    if(e.key==='Escape'){var m=document.getElementById('position-confirm-backdrop');if(m)m.remove()}
  });
  }
})();
</script>'''
    body += '''<style>.position-success-overlay{position:fixed;inset:0;z-index:2147483640;display:flex;align-items:center;justify-content:center;background:rgba(20,31,43,.10);opacity:0;pointer-events:none;transition:opacity .2s}.position-success-overlay.show{opacity:1}.position-success-card{min-width:190px;padding:22px 24px;border-radius:18px;background:#fff;box-shadow:0 14px 45px rgba(20,31,43,.18);text-align:center;transform:translateY(8px) scale(.96);transition:transform .2s}.position-success-overlay.show .position-success-card{transform:translateY(0) scale(1)}.position-success-check{width:54px;height:54px;margin:0 auto 10px;border-radius:50%;display:grid;place-items:center;background:#e7f5ee;color:#27835d;font-size:31px;font-weight:900;animation:position-success-pop .42s cubic-bezier(.2,1.2,.35,1)}.position-success-card b{display:block;font-size:16px;color:#203142}.position-success-card span{display:block;margin-top:4px;font-size:12px;color:#7b8995}@keyframes position-success-pop{0%{transform:scale(.4);opacity:0}70%{transform:scale(1.12);opacity:1}100%{transform:scale(1)}}@media(prefers-reduced-motion:reduce){.position-success-overlay,.position-success-card{transition:none}.position-success-check{animation:none}}</style><script>
(function(){
  var timer=null,busy=false,stopped=false,pollInterval=5000,lastOfficialCheck=0,root=document.getElementById('positions-quote-status');
  if(!root)return;
  function numberText(value,digits,max){var n=Number(value);return Number.isFinite(n)?n.toLocaleString('zh-TW',{minimumFractionDigits:digits,maximumFractionDigits:max==null?digits:max}):'—';}
  function signedText(value,digits){var n=Number(value);return Number.isFinite(n)?(n>=0?'+':'')+numberText(n,digits):'—';}
  // 盤中判斷改在前端做，而不是靠渲染當下的狀態。
  // 原本狀態列只在「渲染那一刻是盤中」才輸出，元素不存在就整段不啟動；
  // 於是開盤前開的頁面、或從別頁切換過來的，之後即使進入盤中也永遠不會跳，
  // 只能手動刷新。改成一律啟動，由這裡決定要不要真的去抓。
  function stop(){document.removeEventListener('stockbot:fuglequotes',onFugle);stopped=true;if(timer)clearTimeout(timer);timer=null;document.removeEventListener('visibilitychange',onVisibility);document.removeEventListener('stockbot:pageleaving',stop);}
  function schedule(){if(stopped||!root.isConnected){stop();return;}if(timer)clearTimeout(timer);timer=setTimeout(refresh,pollInterval);}
  function applyQuotes(data,limitsOnly,preserveUnknownLimit){
      if(stopped||!root.isConnected){stop();return;}
      var updates=data.updates||[],hasLimit=updates.some(function(item){return item.limit_state==='up'||item.limit_state==='down';});
      pollInterval=data.market_open?(Number(data.official_count||0)>=Number(data.requested_count||0)?5000:30000):60000;root.style.display=data.market_open?'':'none';
      function setSensitive(el,text){if(!el)return;if(el.hasAttribute('data-home-sensitive')){el.setAttribute('data-home-original',text);el.textContent=window.__stockbotHomePrivacyMasked===true?'******':text;}else el.textContent=text;}
      updates.forEach(function(item){var row=document.querySelector('[data-position-code="'+String(item.code).replace(/"/g,'\\"')+'"]');if(!row)return;var price=row.querySelector('[data-position-price]'),pct=row.querySelector('[data-position-pct]'),day=row.querySelector('[data-position-day-pl]'),stamp=row.querySelector('[data-position-stamp]');if(pct&&(!preserveUnknownLimit||item.limit_known)){var state=item.limit_state==='up'||item.limit_state==='down'?item.limit_state:'';pct.classList.toggle('is-limit-board',!!state);pct.dataset.limitState=state;pct.dataset.limitKnown=item.limit_known?'1':'0';pct.dataset.limitLabel=state==='up'?'漲停':state==='down'?'跌停':'';}if(limitsOnly||item.price==null)return;if(pct){setSensitive(pct,item.pct==null?'':signedText(item.pct,2)+'%');pct.classList.toggle('up',Number(item.pct)>=0);pct.classList.toggle('down',Number(item.pct)<0);}if(price){setSensitive(price,numberText(item.price,0,Number(item.price)>=1000?0:2));price.classList.remove('flat');price.classList.add('num');price.classList.toggle('up',Number(item.pct)>=0);price.classList.toggle('down',Number(item.pct)<0);}if(day){setSensitive(day,signedText(item.day_pl,0));day.classList.toggle('up',Number(item.day_pl)>=0);day.classList.toggle('down',Number(item.day_pl)<0);}if(stamp)stamp.textContent=(item.source||'最近有效行情')+(item.updated_at?'・'+item.updated_at:'');});
      if(data.market_open)root.textContent=data.note||('現價更新於 '+(data.fetched_at||'剛剛')+'。');
      (data.updates||[]).forEach(function(item){
        if(!Object.prototype.hasOwnProperty.call(item,'value'))return;
        var row=document.querySelector('[data-position-code="'+item.code+'"]');if(!row)return;
        function put(selector,value,digits,percent){row.querySelectorAll(selector).forEach(function(el){var valid=value!=null&&Number.isFinite(Number(value)),shown=!valid?'—':(percent?(selector.indexOf('weight')>=0?numberText(value,digits):signedText(value,digits))+'%':(selector.indexOf('data-position-net')>=0?signedText(value,digits):numberText(value,digits)));if(el.hasAttribute('data-home-sensitive')){el.setAttribute('data-home-original',shown);el.textContent=window.__stockbotHomePrivacyMasked===true?'******':shown;}else el.textContent=shown;if(selector.indexOf('gross')>=0||selector.indexOf('net')>=0){el.classList.toggle('up',valid&&value>=0);el.classList.toggle('down',valid&&value<0);}});}
        put('[data-position-value]',item.value,0);put('[data-position-net]',item.net_pl,0);row.querySelectorAll('[data-position-net]').forEach(function(el){el.style.setProperty('--n',el.textContent.length);});put('[data-position-net-pct]',item.net_pct,2,true);put('[data-position-weight]',item.weight,1,true);
        row.dataset.sortValue=String(item.value||0);row.dataset.sortPl=String(item.net_pl||0);row.dataset.sortPct=String(item.net_pct||0);row.dataset.sortWeight=String(item.weight||0);
        var track=row.querySelector('.p2-weight-track i');if(track)track.style.width=Math.max(0,Math.min(100,Number(item.weight)||0))+'%';
      });
      if(data.valuation_complete){
        var totalValue=document.querySelector('[data-fugle-total="value"]'),totalNet=document.querySelector('[data-fugle-total="net_pl"]'),totalDay=document.querySelector('[data-fugle-total="day_pl"]');
        function putTotal(el,value,plain){if(!el||value==null)return;var shown=plain?numberText(value,0):signedText(value,0);el.dataset.homeOriginal=shown;var card=el.closest('[data-home-privacy-card]');el.textContent=card&&card.classList.contains('is-privacy-hidden')?'******':shown;el.classList.toggle('up',Number(value)>=0);el.classList.toggle('down',Number(value)<0);el.classList.remove('flat')}
        putTotal(totalValue,data.total_value,true);putTotal(totalNet,data.total_net_pl,false);putTotal(totalDay,data.total_day_pl,false);var dayPct=totalDay&&totalDay.parentElement.querySelector('em');if(dayPct&&data.total_day_pct!=null){putTotal(dayPct,data.total_day_pl,false);var dayText=signedText(data.total_day_pct,2)+'%';dayPct.dataset.homeOriginal=dayText;if(dayPct.textContent!=='******')dayPct.textContent=dayText;}
        var netSub=totalNet&&totalNet.parentElement.querySelector('.total-sub');if(netSub&&data.total_net_pct!=null){netSub.classList.toggle('up',data.total_net_pct>=0);netSub.classList.toggle('down',data.total_net_pct<0);var pctText=signedText(data.total_net_pct,2)+'%';netSub.dataset.homeOriginal=pctText;var privacyCard=netSub.closest('[data-home-privacy-card]');netSub.textContent=privacyCard&&privacyCard.classList.contains('is-privacy-hidden')?'******':pctText}
      }
  }
  function onFugle(e){if(e.detail&&e.detail.positions)applyQuotes(e.detail.positions,false,true);}
  document.addEventListener('stockbot:fuglequotes',onFugle);
  function refresh(){
    if(stopped||!root.isConnected){stop();return;}
    if(document.hidden||busy){schedule();return;}
    var fugleActive=!!(window.StockBotFugle&&window.StockBotFugle.active());
    if(fugleActive){window.StockBotFugle.request();if(Date.now()-lastOfficialCheck<30000){schedule();return;}lastOfficialCheck=Date.now();}
    // 不在前端自行判斷交易時段：iOS Safari／時區或頁面片段導覽可能令
    // inMarket() 靜默判錯，整個持股頁就完全不發請求。改由伺服器 API
    // 依台灣交易時段決定是否回傳行情；非交易時段 API 只回狀態、不抓行情。
    busy=true;
    // token 也要看 localStorage：片段導覽會用 replaceState 改寫網址，
    // 只從 window.location.search 取的話會拿不到，端點就回 401。
    var token='';
    try{
      token=new URLSearchParams(window.location.search).get('t')
            ||localStorage.getItem('stockbot_web_token')||'';
    }catch(ignore){token='';}
    var url='/web/api/positions/quotes';
    if(token)url+='?t='+encodeURIComponent(token);
    fetch(url,{credentials:'same-origin',cache:'no-store'}).then(function(response){if(!response.ok)throw new Error((response.status>=500?'伺服器暫時忙碌，請稍後再試':response.status===401||response.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return response.json();}).then(function(data){
      applyQuotes(data,fugleActive);
    }).catch(function(e){pollInterval=30000;root.textContent='盤中行情暫時無法更新：'+(e&&e.message?e.message:e)+'（若顯示登入已過期，請重新開啟網頁）；先保留最後有效價格。';}).finally(function(){busy=false;schedule();});
  }
  function factorClass(ratio){return ratio>=0.8?'strong':ratio>=0.6?'mid':ratio>=0.4?'neutral':'weak';}
  function factorStatus(ratio){return ratio>=0.8?'偏強':ratio>=0.6?'中上':ratio>=0.4?'中性':'偏弱';}
  function renderPositionFactors(data){
    if(!data||!data.ok)return '<div class="position-factor-empty">五大因子暫時無法載入：'+(data&&data.error?data.error:'未知錯誤')+'</div>';
    if(!data.scored)return '<div class="position-factor-empty"><b>'+numberText(data.score,0)+'</b>'+String(data.note||'目前沒有可用的個股五大因子評分。')+'</div>';
    var fs=Array.isArray(data.factors)?data.factors:[];
    if(!fs.length)return '<div class="position-factor-empty">目前沒有可用的五大因子分項資料。</div>';
    var total=data.score==null?'—':Number(data.score).toFixed(0)+' 分';
    var valid=fs.filter(function(x){return x.value!=null&&x.max>0;});
    var best=valid.slice().sort(function(a,b){return (b.value/b.max)-(a.value/a.max);})[0];
    var worst=valid.slice().sort(function(a,b){return (a.value/a.max)-(b.value/b.max);})[0];
    var bars=fs.map(function(x){var v=Number(x.value),max=Number(x.max),ratio=max>0?Math.max(0,Math.min(1,v/max)):0,cls=factorClass(ratio),details=Array.isArray(x.details)?x.details:[],detailHtml=details.length?'<div class="position-factor-details">'+details.map(function(line){return '<div>'+escText(line).replace(/&lt;b&gt;/g,'<b>').replace(/&lt;\\/b&gt;/g,'</b>')+'</div>';}).join('')+'</div>':'';return '<details class="position-factor-item '+cls+'"><summary class="position-factor-head"><span>'+escText(x.name)+'</span><b>'+v.toFixed(0)+' / '+max.toFixed(0)+'　'+factorStatus(ratio)+'　›</b></summary><div class="position-factor-track"><i style="width:'+(ratio*100).toFixed(1)+'%"></i></div>'+detailHtml+'</details>';}).join('');
    var note='';
    if(best)note+='<b>目前相對較強：</b>'+escText(best.name)+'（'+factorStatus(best.value/best.max)+'）。';
    if(worst&&(!best||worst.name!==best.name))note+=' <b>主要拖累：</b>'+escText(worst.name)+'（'+factorStatus(worst.value/worst.max)+'）。';
    if(data.val_desc)note+=' '+escText(String(data.val_desc).replace(/\\n/g,' '));
    if(data.mom_desc)note+=' '+escText(String(data.mom_desc).replace(/\\n/g,' '));
    return '<div class="position-factor-overview"><div><small>五大因子綜合分數</small><b>'+escText(total)+'</b></div><em>'+escText(data.category||'個股')+'<br>資料日 '+escText(data.source_date||'未標日期')+'</em></div><div class="position-factor-legend"><span><i class="pf-dot strong"></i>強（≥80%）</span><span><i class="pf-dot mid"></i>中（60～79%）</span><span><i class="pf-dot weak"></i>弱（&gt;0～59%）</span><span><i class="pf-dot neutral"></i>資料／無貢獻</span></div><div class="position-factor-list">'+bars+'</div>'+(note?'<div class="position-factor-note">'+note+'</div>':'')+'<div class="position-factor-source">分數沿用選股模型最近保存資料；不在手機端重新計算。</div>';
  }
  function escText(v){return String(v==null?'':v).replace(/[&<>'"]/g,function(c){return({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'})[c]});}
  function loadPositionFactors(box){
    if(!box||!box.open||box.dataset.loaded)return;
    box.dataset.loaded='1';
    var code=box.getAttribute('data-factor-code'),body=box.querySelector('.position-factors-body');
    if(!code||!body)return;
    body.innerHTML='<div class="position-factor-loading">正在載入五大因子…</div>';
    var token='';try{token=new URLSearchParams(window.location.search).get('t')||localStorage.getItem('stockbot_web_token')||'';}catch(ignore){token='';}
    var url='/web/api/positions/factors?code='+encodeURIComponent(code);if(token)url+='&t='+encodeURIComponent(token);
    fetch(url,{credentials:'same-origin',cache:'no-store'}).then(function(r){if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json();}).then(function(data){body.innerHTML=renderPositionFactors(data);}).catch(function(e){box.dataset.loaded='';body.innerHTML='<div class="position-factor-empty">五大因子載入失敗：'+escText(e&&e.message?e.message:e)+'<br><small>請重新展開一次。</small></div>';});
  }
  window.loadPositionFactors=loadPositionFactors;
  function bindFactorDetails(){
    document.querySelectorAll('.position-factors').forEach(function(box){
      if(box.dataset.bound)return;box.dataset.bound='1';
      var summary=box.querySelector('summary');
      if(summary)summary.addEventListener('click',function(){ window.setTimeout(function(){ loadPositionFactors(box); },0); });
    });
  }
  bindFactorDetails();
  function onVisibility(){if(!document.hidden)refresh();}
  document.addEventListener('visibilitychange',onVisibility);
  document.addEventListener('stockbot:pageleaving',stop);
  // 立刻抓一次，不要等第一個 15 秒。
  // 頁面本身要載入十幾秒，再等 15 秒才第一次更新的話，
  // 使用者開頁後約半分鐘內看到的都是昨收，會以為行情沒更新。
  refresh();
})();
</script>'''

    if positions and _is_taiwan_intraday_window():
        body += ''''''
    body += """<style id="positions-interactive-list-final">
body #app-page-content .rows[data-sb-has~="card"]{display:block!important;margin:8px 0 18px!important;padding:0 14px!important;border:1px solid #E4E9ED!important;border-radius:18px!important;background:#fff!important;box-shadow:0 3px 12px rgba(25,48,68,.035)!important;overflow:hidden!important}
body #app-page-content .rows[data-sb-has~="card"]>.position-card{display:block!important;margin:0!important;padding:15px 2px 11px!important;border:0!important;border-bottom:1px solid #E7EBEE!important;border-radius:0!important;background:transparent!important;box-shadow:none!important;overflow:visible!important}
body #app-page-content .rows[data-sb-has~="card"]>.position-card:last-child{border-bottom:0!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-top{align-items:center!important;gap:8px!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-title h3{font-size:18px!important;color:#182F42!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-code{min-width:42px!important;height:26px!important;border-radius:8px!important;background:#EFF3F5!important;color:#466173!important;font-size:11px!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-price b{font-size:20px!important;color:#20384B!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary{margin:11px 0 4px!important;padding:8px 0!important;gap:0!important;border-top:1px solid #EEF1F3!important;border-bottom:1px solid #EEF1F3!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary>div{min-height:0!important;padding:3px 7px!important;border-radius:0!important;background:transparent!important;border-left:1px solid #EEF1F3!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary>div:first-child{border-left:0!important;padding-left:0!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary small{font-size:10px!important;color:#82909A!important}
body #app-page-content .rows[data-sb-has~="card"] .position-card-primary b{font-size:14px!important;color:#263F52!important}
body #app-page-content .rows[data-sb-has~="card"] .position-more{margin-top:2px!important;border-top:0!important}
body #app-page-content .rows[data-sb-has~="card"] .position-more>summary{padding:7px 0 2px!important;font-size:11px!important;color:#587488!important}
@media(max-width:520px){body #app-page-content .rows[data-sb-has~="card"]{padding:0 11px!important;border-radius:15px!important}body #app-page-content .rows[data-sb-has~="card"]>.position-card{padding-top:13px!important}body #app-page-content .rows[data-sb-has~="card"] .position-card-title h3{font-size:17px!important}body #app-page-content .rows[data-sb-has~="card"] .position-card-price b{font-size:19px!important}}

body #app-page-content .position-allocation{margin:4px 0 18px!important;padding:15px!important;border:1px solid #E3E9ED!important;border-radius:17px!important;background:#fff!important;box-shadow:0 3px 12px rgba(25,48,68,.035)!important}
body #app-page-content .position-allocation-head{display:flex!important;justify-content:space-between!important;align-items:center!important;gap:10px!important;margin-bottom:12px!important}
body #app-page-content .position-allocation-head h2{margin:0!important;font-size:17px!important;color:#20384B!important}
body #app-page-content .position-allocation-head small{display:block!important;margin-top:3px!important;color:#7E8D99!important;font-size:10px!important}
body #app-page-content .position-allocation-head button{border:0!important;border-radius:9px!important;padding:7px 9px!important;background:#EFF3F5!important;color:#4A6578!important;font-size:10px!important;font-weight:800!important;cursor:pointer!important}
.position-cash{margin:0 0 14px;border:1px solid var(--line,#DCE3E9);border-radius:12px;background:var(--surface,#fff);color:var(--ink,#243647)}
.position-cash summary{display:grid;grid-template-columns:1fr auto auto;align-items:center;gap:10px;list-style:none;padding:11px 12px;cursor:pointer}
.position-cash summary::-webkit-details-marker{display:none}
.position-cash summary span:last-child{color:var(--brand,#244D68);font-size:12px;font-weight:800}
.position-cash form{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;padding:0 12px 12px}
.position-cash form label{grid-column:1/-1;font-size:12px}
.position-cash input{min-width:0;padding:8px 10px;font-size:16px}
.position-cash form button{padding:8px 12px;border:0;border-radius:9px;background:var(--brand,#244D68);color:#fff}
.position-cash-status{grid-column:1/-1;font-size:12px;color:var(--ink,#243647)}
.position-cash-status:empty{display:none}
.position-allocation-pending{font-size:12px;margin:8px 0 0;color:var(--muted,#526879)}
body #app-page-content .position-allocation-body{display:grid!important;grid-template-columns:126px minmax(0,1fr)!important;gap:13px!important;align-items:center!important}
body #app-page-content .position-allocation-visual{position:relative!important;width:126px!important;height:126px!important}
body #app-page-content .position-allocation-visual svg{display:block!important;width:100%!important;height:100%!important;overflow:visible!important}
body #app-page-content .allocation-slice{cursor:pointer!important;transition:stroke-width .2s cubic-bezier(.22,.8,.26,1),opacity .2s cubic-bezier(.22,.8,.26,1)!important}
body #app-page-content .allocation-slice.is-selected{stroke-width:18!important}
body #app-page-content .position-allocation-center{position:absolute!important;inset:0!important;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;text-align:center!important;pointer-events:none!important;padding:30px!important}
body #app-page-content .position-allocation-center b{max-width:100%!important;overflow:hidden!important;text-overflow:ellipsis!important;white-space:nowrap!important;color:#596F7F!important;font-size:9px!important}
body #app-page-content .position-allocation-center strong{margin-top:3px!important;color:#20384B!important;font-size:17px!important;font-variant-numeric:tabular-nums!important}
body #app-page-content .position-allocation-center small{margin-top:2px!important;color:#7C8D99!important;font-size:8px!important;white-space:nowrap!important}
body #app-page-content .position-allocation-legend{display:grid!important;gap:2px!important;min-width:0!important}
body #app-page-content .allocation-item{display:grid!important;grid-template-columns:9px minmax(0,1fr) auto!important;align-items:center!important;gap:6px!important;width:100%!important;min-width:0!important;padding:5px 4px!important;border:0!important;border-radius:7px!important;background:transparent!important;text-align:left!important;color:#536B7C!important;font-size:10px!important;cursor:pointer!important}
body #app-page-content .allocation-item[aria-pressed="true"]{background:#F0F5F7!important;color:#20384B!important}
body #app-page-content .allocation-item i{width:8px!important;height:8px!important;border-radius:50%!important}
body #app-page-content .allocation-item span{overflow:hidden!important;text-overflow:ellipsis!important;white-space:nowrap!important}
body #app-page-content .allocation-item b{font-size:10px!important;font-variant-numeric:tabular-nums!important}
body #app-page-content .allocation-item:focus-visible,body #app-page-content .allocation-slice:focus-visible{outline:2px solid #2875A3!important;outline-offset:2px!important}
body #app-page-content .allocation-selection{display:grid!important;grid-template-columns:1fr auto!important;gap:4px 10px!important;align-items:center!important;margin-top:12px!important;padding:11px 12px!important;border-radius:12px!important;background:#F3F7FA!important;border:1px solid #E1EAF0!important}
body #app-page-content .allocation-selection span{grid-column:1!important;color:#718494!important;font-size:10px!important;font-weight:800!important}
body #app-page-content .allocation-selection strong{grid-column:1!important;color:#19384F!important;font-size:14px!important}
body #app-page-content .allocation-selection small{grid-column:1!important;color:#667D8F!important;font-size:11px!important;line-height:1.5!important}
body #app-page-content .allocation-selection button{grid-column:2!important;grid-row:1/4!important;border:0!important;border-radius:9px!important;padding:9px 11px!important;background:#1D5878!important;color:white!important;font-size:11px!important;font-weight:850!important;cursor:pointer!important}
body #app-page-content .position-card.allocation-focused{background:#F3F8FB!important;box-shadow:inset 3px 0 #2676A5!important}
</style>"""
    body += """<script id="positions-allocation-interactions">
(function(){
  if(window.__positionAllocationBound)return;
  window.__positionAllocationBound=true;
  function setAllocationPrivate(node,text){if(!node)return;node.setAttribute('data-home-sensitive','');node.setAttribute('data-home-original',text);node.textContent=window.__stockbotHomePrivacyMasked===true?'******':text;}
  function assetValue(value){return Number(value).toLocaleString('zh-TW',{maximumFractionDigits:2})+' 元';}
  function selectAllocation(root,code){
    var button=root.querySelector('[data-allocation-select="'+CSS.escape(code)+'"]');
    var slice=root.querySelector('.allocation-slice[data-allocation-code="'+CSS.escape(code)+'"]');
    if(!button)return;
    root.querySelectorAll('.allocation-item').forEach(function(x){x.setAttribute('aria-pressed',String(x===button));});
    root.querySelectorAll('.allocation-slice').forEach(function(x){x.classList.toggle('is-selected',x===slice);x.style.opacity=x===slice?'1':'.28';});
    var title=root.querySelector('[data-allocation-center-title]'),weight=root.querySelector('[data-allocation-center-weight]'),value=root.querySelector('[data-allocation-center-value]');
    if(title)title.textContent=button.dataset.allocationName||code;
    if(weight)setAllocationPrivate(weight,Number(button.dataset.allocationWeight||0).toFixed(1)+'%');
    if(value)setAllocationPrivate(value,assetValue(button.dataset.allocationValue||0));
    var panel=root.querySelector('.allocation-selection');
    if(panel){
      var label=document.createElement('strong'),detail=document.createElement('small'),action=document.createElement('button');
      label.textContent=code==='cash'?'現金':(button.dataset.allocationName||code)+'（'+code+'）';
      setAllocationPrivate(detail,'組合占比 '+Number(button.dataset.allocationWeight||0).toFixed(1)+'% ・ '+assetValue(button.dataset.allocationValue||0));
      action.type='button';action.dataset.allocationOpen=code;action.textContent=code==='cash'?'編輯現金':'查看持股明細　›';
      panel.replaceChildren(label,detail,action);
    }
    document.querySelectorAll('#app-page-content .position-card').forEach(function(card){card.classList.toggle('allocation-focused',card.dataset.positionCode===code);});
  }
  document.addEventListener('click',function(event){
    var choose=event.target.closest('[data-allocation-select],[data-allocation-code]');
    if(choose){var root=choose.closest('.position-allocation');if(root)selectAllocation(root,choose.dataset.allocationSelect||choose.dataset.allocationCode);return;}
    var reset=event.target.closest('[data-allocation-reset]');
    if(reset){var root=reset.closest('.position-allocation');if(!root)return;root.querySelectorAll('.allocation-item').forEach(function(x){x.setAttribute('aria-pressed','false');});root.querySelectorAll('.allocation-slice').forEach(function(x){x.classList.remove('is-selected');x.style.opacity='1';});root.querySelector('[data-allocation-center-title]').textContent='總資產';setAllocationPrivate(root.querySelector('[data-allocation-center-weight]'),'100.0%');setAllocationPrivate(root.querySelector('[data-allocation-center-value]'),assetValue(Array.from(root.querySelectorAll('.allocation-item')).reduce(function(s,x){return s+Number(x.dataset.allocationValue||0);},0)));root.querySelector('.allocation-selection').innerHTML='<strong>點選圓環或名稱查看占比</strong>';document.querySelectorAll('#app-page-content .position-card').forEach(function(card){card.classList.remove('allocation-focused');});return;}
    var open=event.target.closest('[data-allocation-open]');
    if(open&&open.dataset.allocationOpen==='cash'){var editor=document.getElementById('position-cash');if(editor){editor.open=true;editor.querySelector('input[name="portfolio_cash"]').focus();}return;}
    if(open){var card=document.querySelector('.position-card[data-position-code="'+CSS.escape(open.dataset.allocationOpen)+'"]');if(card){var detail=card.querySelector('.position-more');if(detail)detail.open=true;card.scrollIntoView({behavior:(window.StockBotUI&&window.StockBotUI.reducedMotion()?'auto':'smooth'),block:'center'});card.classList.add('allocation-focused');}}
  });
  document.addEventListener('keydown',function(event){if((event.key==='Enter'||event.key===' ')&&event.target.matches('.allocation-slice')){event.preventDefault();var root=event.target.closest('.position-allocation');if(root)selectAllocation(root,event.target.dataset.allocationCode);}});
})();
</script>"""
    print("⏱️ 持股頁：持股資料 %.0fms、法人(持股) %.0fms、3mo行情 %.0fms、HTML %.0fms、合計 %.0fms" % (
        (positions_data_done - positions_data_started) * 1000,
        (inst_done - inst_started) * 1000,
        (quote_done - quote_started) * 1000,
        (time.monotonic() - quote_done) * 1000,
        (time.monotonic() - positions_page_started) * 1000), flush=True)
    if request.method == "GET" and wants_fragment():
        if _positions_fragment_cache_key is not None:
            _web_fragment_cache_put("positions", _positions_fragment_cache_key, body)
        if _positions_fast_fragment_key is not None:
            _web_fragment_cache_put("positions-fast", _positions_fast_fragment_key, body)
    return respond_page("持股", body, "positions")


@app.get("/web/api/positions/intraday")
@web_login_required
def web_positions_intraday(uid):
    """持股頁的當日走勢；codes 是清單小線，code 是點開一檔的大圖。盤中存一分鐘。"""
    import position_intraday
    market_open = _is_taiwan_intraday_window()
    ttl = 60 if market_open else 600
    markets = get_market_map() or {}
    out = {"ok": True, "open": market_open, "today": taiwan_today().isoformat()}
    code = request.args.get("code", "").strip()
    if code:
        out["detail"] = position_intraday.detail(code, markets.get(code), ttl)
    else:
        out["lines"] = position_intraday.lines(
            [c.strip() for c in request.args.get("codes", "").split(",")], markets, ttl)
    return jsonify(out), 200, {"Cache-Control": "no-store"}


def _journal_changed(uid):
    for page in ("positions", "positions-fast"):
        _web_fragment_cache_clear(page, uid)


@app.get("/web/api/positions/risk")
@web_login_required
def web_positions_risk(uid):
    """持股頁「體檢」分頁：點開才算，一年收盤留在記憶體共用。"""
    import risk_check
    headers = {"Cache-Control": "no-store"}
    try:
        held = sorted(merge_positions(get_positions(uid)), key=lambda p: -p["cost"] * p["shares"])[:risk_check.MAX_HOLDINGS]
    except PositionsDataUnavailable:
        return jsonify({"data": None, "retry": True, "note": "暫時讀不到持股，等一下再試。"}), 200, headers
    if not held:
        return jsonify({"data": None, "note": "還沒有持股。記下第一檔之後，這裡就會幫你體檢。"}), 200, headers
    industries = get_industry_map() or {}
    items = [{"code": p["code"], "name": stock_display_name(p["code"]), "shares": float(p["shares"]),
              "group": risk_check.etf_group(p["code"]) or _industry_group(industries.get(p["code"]))}
             for p in held]
    closes = _year_closes(["TAIEX", *(p["code"] for p in items)])
    data = risk_check.analyze(items, closes, closes.get("TAIEX") or [])
    if not data:
        return jsonify({"data": None, "retry": True, "note": "現在讀不到股價，等一下再試。"}), 200, headers
    data["money"] = get_portfolio_cash(uid) or 0  # 占比和持股清單同一個分母：股票加現金
    return jsonify({"data": data}), 200, headers

_RISK_CLOSES = None


def _year_closes(codes):
    """{代號: [(日期, 收盤)]} 一年份；記憶體裡大家共用一份，體檢和每週每月的回顧都用它。"""
    import risk_check
    global _RISK_CLOSES
    if _RISK_CLOSES is None:
        _RISK_CLOSES = risk_check.CloseStore()

    def fetch(missing):
        out = {}
        if "TAIEX" in missing:
            out["TAIEX"] = _fetch_taiex_history("1y")
        stocks = [code for code in missing if code != "TAIEX"]
        out.update(_fetch_recent_closes(stocks, span="1y") if stocks else {})
        for code in [code for code in stocks if not out.get(code)][:5]:  # 讀不到的用各內頁存下來的日線
            out[code] = [row[:2] for row in _bar_rows(_daily_bars().get(code))]
        return out

    market_open = _is_taiwan_intraday_window()
    return _RISK_CLOSES.get(codes, fetch, (taiwan_today(), market_open), 1800 if market_open else 3 * 3600)


@app.get("/web/api/positions/crash")
@web_login_required
def web_positions_crash(uid):
    """體檢「崩盤重播」：2020、2022 每天的漲跌。讀專案裡的檔案，不連網。"""
    import crash_replay
    import risk_check
    headers = {"Cache-Control": "no-store"}
    try:
        codes = {p["code"] for p in merge_positions(get_positions(uid))}
    except PositionsDataUnavailable:
        return jsonify({"scenes": None}), 503, headers
    groups = {code: _industry_group(value) for code, value in (get_industry_map() or {}).items()}
    held = [{"code": code, "group": risk_check.etf_group(code) or groups.get(code)} for code in sorted(codes)]
    return jsonify({"scenes": crash_replay.replay(held, groups) if held else []}), 200, headers


@app.route("/web/api/positions/history")
@web_login_required
def web_positions_history(uid):
    """Lazy-load this user's existing trade ledger after they open the journal tab."""
    try:
        trades = get_realized_trades(uid, limit=1000)
        logs = _filter_voided_same_day_logs(get_position_change_logs(uid, limit=1000))
        events = []
        noted = trade_journal.noted_buys(logs)
        for trade in trades:
            code = str(trade.get("code") or "").strip()
            shares = int(trade.get("shares") or 0)
            price = trade.get("sell_price")
            events.append({
                "date": str(trade.get("sold_on") or ""), "code": code,
                "name": stock_display_name(code), "type": "sell", "label": "賣出",
                "shares": shares, "price": float(price) if price is not None else None,
                "amount": shares * float(price) if price is not None else None,
                "realized_pl": float(trade["realized_pl"]) if trade.get("realized_pl") is not None else None,
                "fee": float(trade["fee"]) if trade.get("fee") is not None else None,
                "tax": float(trade["tax"]) if trade.get("tax") is not None else None,
                "note": str(trade.get("sell_reason") or ""),
                "journal": trade_journal.has_reason(trade, noted),
            })
        for log in logs:
            code = str(log.get("code") or "").strip()
            action = str(log.get("action") or "操作")
            action_key = action.strip().lower()
            is_sell = action_key == "reduce" or "減" in action or "賣" in action
            shares = abs(int(log.get("shares_delta") or 0))
            if is_sell and any(
                str(trade.get("code") or "").strip() == code
                and trade.get("sold_on") == log.get("trade_date")
                and int(trade.get("shares") or 0) == shares
                for trade in trades
            ):
                continue
            is_buy = action_key == "add" or "加" in action or "新增" in action
            price = log.get("trade_price")
            events.append({
                "date": str(log.get("trade_date") or ""), "code": code,
                "name": stock_display_name(code),
                "type": "sell" if is_sell else "buy" if is_buy else "other",
                "label": "賣出" if is_sell else "買進／加碼" if is_buy else action,
                "shares": shares, "price": float(price) if price is not None else None,
                "amount": shares * float(price) if price is not None else None,
                "realized_pl": None,
                "fee": None, "tax": None,
                "note": trade_journal.shown(log.get("note")),
            })
        events.sort(key=lambda item: item.get("date") or "", reverse=True)
        return _workbench_json_response({"ok": True, "events": events[:1000],
                                         "limited": len(events) > 1000})
    except Exception as exc:
        print(f"⚠️ 持股交易紀錄載入失敗（uid={uid}）：{type(exc).__name__}")
        return _workbench_json_response({"ok": False, "events": [],
                                         "note": "目前無法載入交易紀錄，請稍後再試。"}, 503)


@app.route("/web/api/score-validation")
@web_login_required
def web_score_validation(uid):
    mode=str(request.args.get("mode") or "blackhorse").strip()
    if mode not in ("blackhorse","radar","turning"):
        mode="blackhorse"
    code=str(request.args.get("code") or "").strip()
    try:
        data=_score_validation(mode, days=180, code=code or None)
        return jsonify(data)
    except Exception as e:
        print(f"❌ 分數驗證失敗 {mode} {code}: {type(e).__name__}: {e}")
        return jsonify({"error":f"{type(e).__name__}: {e}"}),500


@app.route("/web/api/trade-habits")
@web_login_required
def web_trade_habits(uid):
    """
    操作習慣統計。做成獨立端點、由前端展開時才呼叫——
    交易紀錄頁本來就慢，這一塊不該讓每個人都先等它算完。
    after=1 才另外抓報價算「賣出後走勢」。
    """
    with_after = request.args.get("after") == "1"
    started = time.monotonic()
    try:
        h = summarize_trade_habits(uid, with_after=with_after)
        # after=1 只回傳「賣出後走勢」那一段：基礎統計已經隨頁面送出了，
        # 整份重送會讓畫面上出現兩份一樣的內容。
        html_out = (render_trade_habits_after(h) if with_after
                    else render_trade_habits(h))
        # 計時寫進 Render Logs。使用者回報「一直停在計算中」時，
        # 這一行能分辨「伺服器根本沒收到請求」與「算太久」——
        # 沒有它就只能猜。
        print("⏱️ 操作習慣 %s：%.0fms（交易 %s 筆、日誌 %s 筆、含賣出後走勢=%s）" %
              (str(uid)[-6:], (time.monotonic() - started) * 1000,
               h.get("n"), h.get("n_logs"), with_after))
        return html_out
    except Exception as e:
        import traceback
        print("❌ 操作習慣統計失敗 %s（%.0fms）: %s" %
              (str(uid)[-6:], (time.monotonic() - started) * 1000, e))
        traceback.print_exc()
        return ('<div class="sub">統計暫時無法計算：'
                + html.escape(type(e).__name__)
                + '。詳細原因已寫入伺服器日誌。</div>')


@app.route("/web/position-trend")
@web_login_required
def web_position_trend(uid):
    """只為使用者展開的單一持股載入一年走勢，避免主頁一次抓完所有歷史行情。"""
    code = normalize_code(request.args.get("code", ""))
    if not code:
        return respond_page("持股走勢", '<div class="sub">股票代號不正確。</div>', "positions")

    positions = merge_positions(get_positions(uid))
    position = next((p for p in positions if str(p.get("code")) == code), None)
    if not position:
        return respond_page("持股走勢", '<div class="sub">找不到這檔持股，可能已經被修改。</div>', "positions")

    price = get_realtime_stock(code, rng="1y")
    if not price:
        body = (f'<div class="sub">{html.escape(code)} 暫時查無一年走勢資料，'
                '目前持股頁其他資料不受影響。</div>')
    else:
        body = render_stock_sparkline(
            price, position.get("cost"), position.get("shares"), position.get("lots"))
    return respond_page("持股走勢", body, "positions")

_POSITION_FACTOR_CACHE = {}

_POSITION_FACTOR_CACHE_LOCK = threading.Lock()

_POSITION_FACTOR_CACHE_TTL = 300


def _position_factor_snapshot(code):
    """Lazy-load the canonical web five-factor score for one holding.

    The positions page and LINE must not read different historical snapshots.
    When the user expands a holding, calculate that one stock through the same
    _compute_stock_watchlist_scores() core used by LINE/workbench.  This keeps
    the initial positions page fast while guaranteeing identical factor values.
    """
    code = normalize_code(code or "")
    if not code:
        return {"ok": False, "error": "缺少股票代號"}
    now = time.monotonic()
    key = code
    with _POSITION_FACTOR_CACHE_LOCK:
        cached = _POSITION_FACTOR_CACHE.get(key)
        if cached and now - cached[0] < _POSITION_FACTOR_CACHE_TTL:
            return cached[1]

    if is_etf(code):
        result = {"ok": True, "code": code, "asset_type": "ETF",
                  "scored": False, "note": "ETF 不套用個股五大因子模型。"}
        with _POSITION_FACTOR_CACHE_LOCK:
            _POSITION_FACTOR_CACHE[key] = (now, result)
        return result

    try:
        scored = _compute_stock_watchlist_scores([code]) or {}
        item = scored.get(code) or scored.get(str(code).strip())
        if not item:
            result = {"ok": True, "code": code, "scored": False,
                      "note": "目前沒有可用的最新五大因子評分。"}
        elif item.get("total") is None:
            result = {"ok": True, "code": code, "scored": False,
                      "category": item.get("category"),
                      "note": "金融股目前不套用五大因子分數；保留事實資料供判讀。"}
        else:
            factors = item.get("factors") or []
            result = {
                "ok": True,
                "code": code,
                "scored": True,
                "category": item.get("category"),
                "mode": "web_unified",
                "source_date": str(taiwan_today()),
                "score": float(item.get("total")),
                "factors": factors,
                "val_desc": item.get("val_desc"),
                "mom_desc": item.get("mom_desc"),
                "cum_yoy": item.get("cum_yoy"),
                "pe": item.get("pe"),
                "pb": item.get("pb"),
                "yield": item.get("yield"),
                "note": "持股頁與 LINE 共用同一套網頁五大因子計算核心；展開後才計算，不影響持股頁首屏。",
                "revenue_refreshed": True,
                "revenue_cum_yoy": item.get("cum_yoy"),
            }
    except Exception as exc:
        print(f"⚠️ 持股五大因子統一模型計算失敗 {code}: {exc}")
        result = {"ok": False, "code": code, "error": "五大因子計算失敗，請稍後再試"}

    with _POSITION_FACTOR_CACHE_LOCK:
        _POSITION_FACTOR_CACHE[key] = (now, result)
    return result


@app.route("/web/api/positions/factors")
@web_login_required
def web_positions_factors(uid):
    factor_started = time.monotonic()
    code = normalize_code(request.args.get("code") or "")
    if not code:
        print("🔎 持股五大因子 API：缺少股票代號")
        return _workbench_json_response({"ok": False, "error": "缺少股票代號"}, 400)
    # Security: only allow the logged-in user to request factors for a current holding.
    current_codes = {str(p.get("code") or "").strip() for p in merge_positions(get_positions(uid))}
    if code not in current_codes:
        print(f"🔎 持股五大因子 API：403 code={code}")
        return _workbench_json_response({"ok": False, "error": "這檔股票目前不在你的持股中"}, 403)
    result = _position_factor_snapshot(code)
    print(f"⏱️ 持股五大因子：{code} {int((time.monotonic()-factor_started)*1000)}ms | scored={bool(result.get('scored'))}")
    return _workbench_json_response(result)


@app.route("/web/api/positions/quotes")
@web_login_required
def web_positions_quotes(uid):
    """持股頁盤中局部更新；僅限登入者目前持有的代號，不開放任意行情查詢。"""
    market_open = _is_taiwan_intraday_window()
    positions = merge_positions(get_positions(uid))
    position_by_code = {}
    for position in positions:
        code = str(position.get("code") or "").strip()
        if code:
            position_by_code[code] = position
    codes = [code for code, position in position_by_code.items()
             if re.fullmatch(r"\d{4,6}[A-Za-z]?", code) and int(position.get("shares") or 0) > 0][:50]
    if not codes:
        return _workbench_json_response({"ok": True, "updates": [], "market_open": True,
                                         "note": "目前沒有可更新的持股。"})
    try:
        # 盤中輪詢只讀共用的官方 MIS 短快取；不因每位使用者的輪詢而強制打外部端點。
        # 快取有效時立即回傳可用官方報價；缺少的代號不捏造價格，TTL 到期後再補抓。
        # 盤中顯示價格只允許官方 TWSE MIS。
        # MIS 暫時查不到時，寧可保留畫面最後一筆，也不能退回 Yahoo 日線/延遲行情。
        official_quotes = _fetch_twse_mis_quotes(
            codes, force_refresh=False, quick_mode=True)
        updates = []
        fee_disc, min_fee = _positions_fee_settings(uid)
        total_value = total_net_pl = 0.0
        valued_count = 0
        today_logs = get_position_change_logs(uid, 5000, trade_date=taiwan_today())
        sold_out = sorted({str(log["code"]) for log in today_logs if log["shares_delta"] < 0}
                          - set(position_by_code))
        if sold_out:
            official_quotes = dict(official_quotes, **_fetch_twse_mis_quotes(
                sold_out, force_refresh=False, quick_mode=True))
        day_by_code, total_day_pl, day_base = day_pl_by_code(positions, official_quotes, today_logs)
        for code in codes:
            quote_data = official_quotes.get(code)
            if not isinstance(quote_data, dict):
                continue
            try:
                price = float(quote_data.get("close"))
                pct = float(quote_data.get("pct"))
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            limit_known = bool(quote_data.get("limit_known")) and (
                market_open or quote_data.get("close_is_final")) and quote_data.get("has_live_trade_price")
            limit_state = None
            if not limit_known:
                limit_state = price_limits.state(price, pct, code) or None
            else:
                try:
                    limit_state = "none"
                    if quote_data.get("limit_up") and abs(price - float(quote_data["limit_up"])) < 0.001:
                        limit_state = "up"
                    elif quote_data.get("limit_down") and abs(price - float(quote_data["limit_down"])) < 0.001:
                        limit_state = "down"
                except (TypeError, ValueError):
                    limit_state = None
            update = {"code": code, "limit_state": limit_state, "limit_known": limit_known}
            if market_open or quote_data.get("close_is_final"):
                position = position_by_code[code]
                shares = int(position.get("shares") or 0)
                avg_cost = float(position.get("cost") or 0)
                value = price * shares
                net_pl, net_pct, _ = net_profit(
                    code, shares, avg_cost, price, position.get("lots"), fee_disc, min_fee)
                day_pl = day_by_code.get(code)
                if net_pl is not None:
                    total_value += value
                    total_net_pl += net_pl
                    valued_count += 1
                update.update({"price": price, "pct": pct,
                               "day_pl": day_pl,
                               "value": value,
                               "net_pl": net_pl,
                               "net_pct": net_pct,
                               "updated_at": quote_data.get("updated_at") or quote_data.get("close_time"),
                               "source": quote_data.get("source") or "最近有效行情"})
            updates.append(update)
        valuation_complete = valued_count == len(positions) and bool(positions)
        if valuation_complete:
            total_cost = sum(float(position.get("cost") or 0) * int(position.get("shares") or 0)
                             for position in positions)
            for item in updates:
                if item.get("value") is not None:
                    item["weight"] = item["value"] / total_value * 100 if total_value else 0
        return _workbench_json_response({"ok": True, "updates": updates, "market_open": market_open,
                                         "valuation_complete": valuation_complete,
                                         "total_value": total_value if valuation_complete else None,
                                         "total_net_pl": total_net_pl if valuation_complete else None,
                                         "total_net_pct": (total_net_pl / total_cost * 100
                                                           if valuation_complete and total_cost else None),
                                         "total_day_pl": total_day_pl if valuation_complete else None,
                                         "total_day_pct": (total_day_pl / day_base * 100
                                                           if valuation_complete and day_base else None),
                                         "fetched_at": taiwan_now().strftime("%Y-%m-%d %H:%M:%S"),
                                         "official_count": len(updates),
                                         "requested_count": len(codes),
                                         "note": ("現價是證交所最後成交價，約每 5 秒更新；暫時讀不到時，先顯示最後一筆價格。"
                                                  if market_open else "")})
    except Exception as exc:
        print(f"⚠️ 持股盤中行情更新失敗（uid={uid}）：{exc}")
        return _workbench_json_response({"ok": False, "updates": [], "market_open": True,
                                         "note": "盤中持股行情暫時無法更新；保留最後有效價格與資料來源。"}, 503)
