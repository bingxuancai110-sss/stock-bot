"""持股異動紀錄與月度回顧。"""
import calendar
import html
from datetime import date, datetime, timedelta
import trade_journal
from db_core import get_db_connection, release_db_connection
from leaderboard_data import (
    _portfolio_chain_rows, _portfolio_raw_rows, get_portfolio_snapshots, portfolio_return_curve,
)
from position_records import (
    _filter_position_change_logs, _filter_voided_same_day_logs, _position_change_date,
    enrich_position_change_logs, get_position_change_logs, get_realized_trades,
)
from positions_store import get_positions, merge_positions
from shared_snapshots import _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import get_realtime_stocks_bulk, stock_display_name
from tw_calendar import taiwan_today



def _position_change_journal_status(log):
    """依既有加減碼日誌判定日報分類；只將正股數完整歸零標為刪除。"""
    action = str(log.get("action") or "").strip()
    before = int(log.get("shares_before") or 0)
    after = int(log.get("shares_after") or 0)
    if action == "add":
        return ("新增", "new") if before == 0 else ("加碼", "add")
    if action == "reduce" and before > 0 and after == 0:
        return "刪除", "delete"
    return "減碼", "reduce"


def render_position_change_history(user_id, current_positions=None, price_map=None,
                                   inst_data=None, logs=None, start_date=None, end_date=None):
    """交易紀錄頁使用跨日期完整操作歷程；首頁仍使用逐日操作日報。"""
    all_logs = (list(logs) if logs is not None else
                get_position_change_logs(user_id, limit=5000))
    if not all_logs:
        return ""
    current_positions = (current_positions if current_positions is not None
                         else merge_positions(get_positions(user_id)))
    codes = sorted({str(p.get("code")).strip() for p in current_positions if p.get("code")} |
                   {str(log.get("code")).strip() for log in all_logs if log.get("code")})
    if price_map is None:
        price_map = get_realtime_stocks_bulk(codes, rng="1d") if codes else {}
    total_value = sum(
        float((price_map.get(p.get("code")) or {}).get("close") or 0) * int(p.get("shares") or 0)
        for p in current_positions if price_map.get(p.get("code"))
    )
    enriched = enrich_position_change_logs(all_logs, current_positions, price_map, total_value)
    enriched = _filter_position_change_logs(enriched, start_date=start_date, end_date=end_date)
    enriched = _filter_voided_same_day_logs(enriched)
    if not enriched:
        return ('<section class="position-history"><div class="position-history-head"><h2>完整操作歷程</h2></div>'
                '<div class="position-journal-empty">這個日期區間沒有操作紀錄。</div></section>')

    group_order = (("新增", "new"), ("加碼", "add"), ("減碼", "reduce"), ("刪除", "delete"))
    groups = {label: [] for label, _cls in group_order}
    for log in enriched:
        label, _cls = _position_change_journal_status(log)
        groups[label].append(log)
    summary_parts = []
    for label, cls in group_order:
        items = groups[label]
        shares = sum(abs(int(item.get("shares_delta") or 0)) for item in items)
        amounts = [abs(int(item.get("shares_delta") or 0)) * float(item.get("trade_price"))
                   for item in items if item.get("trade_price") is not None]
        amount_text = f"{sum(amounts):,.0f}" if amounts else "待確認"
        summary_parts.append(
            f'<div class="position-history-summary {cls}"><b>{label}</b><strong>{shares:,} 股</strong>'
            f'<small>{len(items)} 筆　成交／成本 {amount_text}</small></div>')

    # 依股票分組，而不是把所有操作依時間混在一起。
    #
    # 混在一起時看不出「這一檔我到底進出幾次、現在是加碼還是在減」，
    # 而那才是回頭看交易紀錄時最想知道的事。分組後每一檔上方直接寫出
    # 淨變動與筆數，底下才是它自己的逐筆歷程。
    #
    # 首頁維持既有的逐日操作日報（render_position_change_journal），
    # 那裡要看的是「今天做了什麼」，跟這裡的用途不同，不共用。
    groups = {}
    for log in enriched:
        code = str(log.get("code") or "").strip()
        groups.setdefault(code, []).append(log)

    def group_sort_key(item):
        """依該檔最近一次操作的日期排序，最近動過的排前面。"""
        _code, logs_of = item
        newest = max((_position_change_date(x.get("trade_date")) or date.min)
                     for x in logs_of)
        return newest

    row_parts = []
    for code, logs_of in sorted(groups.items(), key=group_sort_key, reverse=True):
        name = html.escape(str(stock_display_name(code, inst_data or {})))
        net = sum(int(x.get("shares_delta") or 0) for x in logs_of)
        net_cls = "up" if net > 0 else ("down" if net < 0 else "flat")
        inner = []
        for log in sorted(logs_of, key=lambda item: (
                _position_change_date(item.get("trade_date")) or date.min,
                int(item.get("id") or 0)), reverse=True):
            label, cls = _position_change_journal_status(log)
            delta = int(log.get("shares_delta") or 0)
            before = int(log.get("shares_before") or 0)
            after = int(log.get("shares_after") or 0)
            log_day = _position_change_date(log.get("trade_date"))
            price = log.get("trade_price")
            # 配股沒有成交價，不是漏填。
            price_text = (f"{price:,.2f}" if price is not None else
                          "配股" if trade_journal.is_system(log.get("note")) else "待確認")
            note = html.escape(trade_journal.shown(log.get("note")))
            delta_cls = "up" if delta > 0 else "down"
            weekday = "一二三四五六日"[log_day.weekday()] if log_day else "—"
            inner.append(f'''<div class="stock-log-row">
  <span class="stock-log-date">{log_day.strftime("%m/%d") if log_day else "日期待確認"}</span>
  <span class="stock-log-week">週{weekday}</span>
  <span class="position-journal-badge {cls}">{label}</span>
  <span class="stock-log-delta {delta_cls}">{delta:+,} 股</span>
  <span class="stock-log-shares">{before:,} → {after:,}</span>
  <span class="stock-log-price">{price_text}</span>
  <span class="stock-log-note">{note}</span>
</div>''')
        row_parts.append(f'''<div class="stock-group">
  <div class="stock-group-head">
    <div><b>{name}</b><span class="code">{html.escape(code)}</span></div>
    <div class="stock-group-net {net_cls}">淨 {net:+,} 股・{len(logs_of)} 筆</div>
  </div>
  {"".join(inner)}
</div>''')
    start = _position_change_date(start_date)
    end = _position_change_date(end_date)
    range_text = (f"{start.strftime('%Y/%m/%d')} – {end.strftime('%Y/%m/%d')}" if start and end else
                  f"{start.strftime('%Y/%m/%d')} 起" if start else
                  f"截至 {end.strftime('%Y/%m/%d')}" if end else "全部操作歷程")
    return f'''<section class="position-history">
  <div class="position-history-head"><div class="position-journal-title-actions"><h2>完整操作歷程</h2></div><small>{len(enriched)} 筆操作<br>{html.escape(range_text)}</small></div>
  <div class="position-history-summary-grid">{"".join(summary_parts)}</div>
  {"".join(row_parts)}
</section>'''


def _month_review_bounds(month_key, today=None):
    """回傳 YYYY-MM 的日曆月範圍；無效月份不推測，直接回傳 None。"""
    try:
        parsed = datetime.strptime(str(month_key or ""), "%Y-%m")
        start = date(parsed.year, parsed.month, 1)
    except (TypeError, ValueError):
        return None, None
    last_day = calendar.monthrange(start.year, start.month)[1]
    end = date(start.year, start.month, last_day)
    reference = today or taiwan_today()
    return start, min(end, reference)


def _month_review_key(user_id, month_key):
    return f"monthly_review:{str(user_id).strip()}:{str(month_key).strip()}"


def _is_last_calendar_day(day_value=None):
    day_value = day_value or taiwan_today()
    return (day_value + timedelta(days=1)).month != day_value.month


def get_monthly_review_user_ids():
    """回顧不只限於現有持股；已全數賣出者仍應保有當月操作與已實現損益。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT user_id FROM positions
            UNION SELECT user_id FROM position_change_logs
            UNION SELECT user_id FROM realized_trades
            ORDER BY user_id
        """)
        ids = [row[0] for row in cur.fetchall()]
        cur.close()
        return ids
    except Exception as exc:
        print(f"⚠️ 讀取月度回顧使用者清單失敗: {exc}")
        return []
    finally:
        release_db_connection(conn)


REVIEW_CALC = 2     # 月度回顧的算法版本；改了就加一，舊的存檔會自動改用原始紀錄重算


def build_monthly_review_payload(user_id, month_key, logs=None, realized_trades=None,
                                 snapshots=None, today=None, current_positions=None):
    """月度回顧只整理已保存紀錄；快照不足時保留 None，不推估組合或大盤報酬。"""
    start, end = _month_review_bounds(month_key, today=today)
    if not start or not end or end < start:
        return None
    all_logs = list(logs) if logs is not None else get_position_change_logs(user_id, limit=5000)
    # 先用目前庫存推回每一筆的前後股數，才分得出「新增／加碼」「減碼／刪除」（和完整操作歷程同一套）。
    if current_positions is None:
        current_positions = merge_positions(get_positions(user_id))
    all_logs = enrich_position_change_logs(all_logs, current_positions, {}, 0)
    period_logs = _filter_position_change_logs(all_logs, start_date=start, end_date=end)
    period_logs = _filter_voided_same_day_logs(period_logs)
    statuses = (("新增", "new"), ("加碼", "add"), ("減碼", "reduce"), ("刪除", "delete"))
    actions = []
    for label, key in statuses:
        matches = [item for item in period_logs
                   if _position_change_journal_status(item)[0] == label]
        shares = sum(abs(int(item.get("shares_delta") or 0)) for item in matches)
        known_amounts = [abs(int(item.get("shares_delta") or 0)) * float(item["trade_price"])
                         for item in matches if item.get("trade_price") is not None]
        actions.append({"label": label, "key": key, "count": len(matches),
                        "shares": shares,
                        "amount": sum(known_amounts) if known_amounts else None,
                        "amount_known_count": len(known_amounts)})

    all_realized = (list(realized_trades) if realized_trades is not None
                    else get_realized_trades(user_id, limit=5000))
    period_realized = [item for item in all_realized
                       if start <= (_position_change_date(item.get("sold_on")) or date.min) <= end]
    priced_realized = [float(item["realized_pl"]) for item in period_realized
                       if item.get("realized_pl") is not None]

    all_snapshots = (list(snapshots) if snapshots is not None
                     else get_portfolio_snapshots(user_id, days=1095))
    ordered_snapshots = sorted(all_snapshots, key=lambda item: item.get("date") or date.min)
    in_month = [item for item in ordered_snapshots
                if start <= (item.get("date") or date.min) <= end]
    # 和持股頁走勢圖同一套：整段紀錄算可核對區間，再取這個月的第一筆收盤當起點。
    points = [item for item in ordered_snapshots
              if item.get("value") and item["value"] > 0 and item["date"] <= end]
    portfolio_pct = market_pct = None
    if len(points) >= 2:
        segments = []
        curve = portfolio_return_curve(user_id, points, segments=segments)
        rows = [row for row in _portfolio_raw_rows(points, curve, segments) if row["date"] >= start]
        if len(rows) >= 2:
            _day, portfolio_pct, market_pct = _portfolio_chain_rows(rows)[-1]
    last_snapshot = in_month[-1] if in_month else None

    return {
        "calc": REVIEW_CALC,
        "month": str(month_key), "start_date": start.isoformat(), "end_date": end.isoformat(),
        "actions": actions, "operation_count": len(period_logs),
        "realized_count": len(priced_realized),
        "realized_pl": sum(priced_realized) if priced_realized else None,
        "portfolio_pct": portfolio_pct, "market_pct": market_pct,
        "excess_pct": (portfolio_pct - market_pct
                       if portfolio_pct is not None and market_pct is not None else None),
        "snapshot_count": len(in_month),
        "last_snapshot_date": (last_snapshot.get("date").isoformat()
                               if last_snapshot and last_snapshot.get("date") else None),
        "last_portfolio_value": (float(last_snapshot.get("value"))
                                 if last_snapshot and last_snapshot.get("value") is not None else None),
    }


def save_monthly_review_snapshot(user_id, month_key, today=None):
    """相同使用者與月份採 upsert，排程重試不會產生重複月度回顧。"""
    payload = build_monthly_review_payload(user_id, month_key, today=today)
    if not payload:
        return False
    source_date = payload.get("last_snapshot_date") or payload.get("end_date")
    return _save_shared_data_snapshot(
        _month_review_key(user_id, month_key), payload, data_date=source_date,
        source_meta={"kind": "monthly_review", "month": month_key,
                     "rule": "last_calendar_day", "version": 1})


def load_monthly_review_payload(user_id, month_key, today=None):
    """已封存月份優先讀取月末結果；本月或未封存月份按既有原始資料即時計算。"""
    current_month = (today or taiwan_today()).strftime("%Y-%m")
    if str(month_key) != current_month:
        saved = _load_shared_data_snapshot(_month_review_key(user_id, month_key),
                                           max_age_seconds=4 * 366 * 86400)
        # 舊算法存的月份不拿來用，改用原始紀錄重算，才會和本月、走勢圖同一套。
        if saved and isinstance(saved.get("payload"), dict) and saved["payload"].get("calc") == REVIEW_CALC:
            payload = dict(saved["payload"])
            payload["archived"] = True
            payload["archived_at"] = (saved.get("computed_at").isoformat()
                                      if saved.get("computed_at") else None)
            return payload
    payload = build_monthly_review_payload(user_id, month_key, today=today)
    if payload:
        payload["archived"] = False
    return payload


def render_monthly_review(user_id, month_key, today=None):
    """交易紀錄頁頂部的月度回顧；不放首頁，避免混淆今日操作與跨日成果。"""
    payload = load_monthly_review_payload(user_id, month_key, today=today)
    title = str(month_key or "本月").replace("-", " / ")
    if not payload:
        return f'''<section class="monthly-review"><div class="monthly-review-head"><div><h2>本月回顧</h2><small>{html.escape(title)}・資料不足</small></div></div><div class="position-journal-empty">月份格式或可用資料不足，未產生推估數字。</div></section>'''

    def amount_text(value, known_count):
        return f"{value:,.0f}" if value is not None else ("待確認" if known_count == 0 else "部分待確認")

    action_html = "".join(
        f'<div class="monthly-action {item["key"]}"><small>{item["label"]}</small><b>{item["shares"]:,} 股</b><span>{item["count"]} 筆</span><em>成交／成本 {amount_text(item["amount"], item["amount_known_count"])}</em></div>'
        for item in payload.get("actions", []))

    def metric(label, value, suffix="%", neutral="資料不足"):
        if value is None:
            return f'<div class="monthly-metric"><small>{label}</small><b class="flat">{neutral}</b></div>'
        cls = "up" if value >= 0 else "down"
        return f'<div class="monthly-metric"><small>{label}</small><b class="{cls}">{value:+,.{1 if suffix == '%' else 0}f}{suffix}</b></div>'

    performance = (
        metric("股票部位報酬估算", payload.get("portfolio_pct")) +
        metric("同期大盤", payload.get("market_pct")) +
        metric("超額報酬", payload.get("excess_pct")) +
        metric("已實現損益", payload.get("realized_pl"), suffix=" 元", neutral="尚無賣出紀錄"))
    status = ("已於月末封存" if payload.get("archived")
              else "本月累積中" if str(month_key) == (today or taiwan_today()).strftime("%Y-%m")
              else "整月結算")
    # 有兩天以上的組合紀錄才播得出來；這個月還沒過完就播到今天為止。
    play = (f'<div class="monthly-review-play"><button type="button" data-review-open="month:{html.escape(str(month_key), quote=True)}">播放這個月的回顧</button>'
            '<a data-app-nav="1" href="/web/review">所有回顧 ›</a></div>' if payload.get("snapshot_count", 0) > 1 else "")
    snapshot_note = (f'組合紀錄 {payload.get("snapshot_count", 0)} 筆・最新 {payload.get("last_snapshot_date")}'
                     if payload.get("last_snapshot_date") else "尚無足夠組合紀錄，不顯示報酬比較")
    return f'''<section class="monthly-review">
  <div class="monthly-review-head"><div><h2>本月回顧</h2><small>{html.escape(title)}・{html.escape(status)}</small></div><span>{payload.get("operation_count", 0)} 筆操作</span></div>
  <div class="monthly-review-note">每月最後一個日曆日更新。操作彙總取自操作日誌；組合與大盤只在已有連續收盤紀錄時依收盤紀錄與交易紀錄估算。</div>
  <div class="monthly-action-grid">{action_html}</div>
  <div class="monthly-metrics">{performance}</div>
  {play}<div class="monthly-review-foot">{html.escape(snapshot_note)}</div>
</section><style>
.monthly-review{{margin:0 0 16px;padding:16px;border:1px solid #cbd9e4;border-top:4px solid #3d6382;border-radius:12px;background:#fbfdff;box-shadow:0 4px 14px rgba(35,55,74,.06)}}.monthly-review-head{{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}}.monthly-review h2{{margin:0;color:#1d3348;font-size:22px;line-height:1.2}}.monthly-review-head small,.monthly-review-foot{{display:block;margin-top:4px;color:#617486;font-size:12px;font-weight:700}}.monthly-review-head>span{{padding:5px 8px;border-radius:99px;background:#e8f1f7;color:#315a78;font-size:12px;font-weight:900;white-space:nowrap}}.monthly-review-note{{margin:12px 0;color:#536b7d;font-size:13px;line-height:1.65}}.monthly-action-grid,.monthly-metrics{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}}.monthly-action,.monthly-metric{{min-width:0;padding:10px;border:1px solid #e2e9ee;border-radius:8px;background:#fff}}.monthly-action small,.monthly-action span,.monthly-action em,.monthly-metric small{{display:block;color:#667788;font-size:11px;font-style:normal;line-height:1.4}}.monthly-action b,.monthly-metric b{{display:block;margin:4px 0 2px;font-size:16px;color:#1d2939;white-space:nowrap}}.monthly-action em{{margin-top:4px;overflow-wrap:anywhere}}.monthly-action.add b{{color:#D93025}}.monthly-action.reduce b{{color:#0B8F55}}.monthly-action.delete b{{color:#667085}}.monthly-review-play{{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:12px}}.monthly-review-play button{{min-height:44px;padding:0 18px;border:0;border-radius:22px;background:var(--st-accent,#2f6f9f);color:#fff;font:inherit;font-size:15px;font-weight:800;cursor:pointer}}.monthly-review-play a{{padding:12px 4px;color:var(--st-accent,#2f6f9f);font-size:14px;font-weight:800;text-decoration:none}}.monthly-review-foot{{margin-top:11px;padding-top:9px;border-top:1px solid #e2e9ee}}@media(max-width:640px){{.monthly-review{{padding:14px 12px}}.monthly-review h2{{font-size:21px}}.monthly-action-grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}.monthly-metrics{{grid-template-columns:repeat(2,minmax(0,1fr))}}.monthly-action b,.monthly-metric b{{font-size:15px}}}}
</style>'''


def archive_monthly_reviews_if_due(today=None):
    """月末封存；月末那天是假日或主機沒開時，下個月第一次執行會補上月的。相同鍵 upsert，重試安全。"""
    today = today or taiwan_today()
    user_ids = get_monthly_review_user_ids()
    if not _is_last_calendar_day(today):
        month_end = today.replace(day=1) - timedelta(days=1)
        month_key = month_end.strftime("%Y-%m")
        missing = [uid for uid in user_ids
                   if not _load_shared_data_snapshot(_month_review_key(uid, month_key),
                                                     max_age_seconds=4 * 366 * 86400)]
        saved = sum(1 for uid in missing if save_monthly_review_snapshot(uid, month_key, today=month_end))
        return (f"補存 {month_key} 月度回顧 {saved}/{len(missing)} 位" if missing
                else "月度回顧非月末，不執行")
    month_key = today.strftime("%Y-%m")
    saved = sum(1 for uid in user_ids if save_monthly_review_snapshot(uid, month_key, today=today))
    return f"月度回顧 {month_key} 已封存 {saved}/{len(user_ids)} 位"


def render_position_change_journal(user_id, current_positions=None, price_map=None,
                                  inst_data=None, logs=None, trade_date=None,
                                  display_limit=100, realized_trades=None):
    """呈現操作日報；總資產口徑是目前已登錄持股的最新可得市值，不含未輸入的現金／其他資產。"""
    all_logs = logs if logs is not None else get_position_change_logs(user_id, limit=5000)
    if not all_logs:
        return ""
    current_positions = (current_positions if current_positions is not None
                         else merge_positions(get_positions(user_id)))
    codes = sorted({str(p.get("code")).strip() for p in current_positions if p.get("code")} |
                   {str(log.get("code")).strip() for log in all_logs if log.get("code")})
    if price_map is None:
        price_map = get_realtime_stocks_bulk(codes, rng="1d") if codes else {}
    total_value = sum(
        float((price_map.get(p.get("code")) or {}).get("close") or 0) * int(p.get("shares") or 0)
        for p in current_positions if price_map.get(p.get("code"))
    )
    enriched = enrich_position_change_logs(all_logs, current_positions, price_map, total_value)
    enriched = _filter_voided_same_day_logs(enriched)
    realized_trades = (list(realized_trades) if realized_trades is not None
                       else get_realized_trades(user_id, limit=500))
    realized_by_key = {}
    for trade in realized_trades:
        sold_date = _position_change_date(trade.get("sold_on"))
        trade_code = str(trade.get("code") or "").strip()
        realized_pl = trade.get("realized_pl")
        if sold_date and trade_code and realized_pl is not None:
            key = (trade_code, sold_date)
            realized_by_key[key] = realized_by_key.get(key, 0.0) + float(realized_pl)
    selected_date = _position_change_date(trade_date) if trade_date else None
    if selected_date:
        enriched = [log for log in enriched
                    if _position_change_date(log.get("trade_date")) == selected_date]
    enriched = enriched[:max(1, int(display_limit))]
    if not enriched:
        label = selected_date.strftime("%Y/%m/%d") if selected_date else "這個範圍"
        return (f'<section class="position-journal"><div class="position-journal-head">'
                f'<h2>操作日報</h2><small>{html.escape(label)}<br>沒有操作紀錄</small></div>'
                f'<div class="position-journal-empty">這個日期範圍內沒有加碼／減碼紀錄。</div></section>')

    inst_data = inst_data or {}
    grouped = {}
    for log in enriched:
        grouped.setdefault(_position_change_date(log.get("trade_date")), []).append(log)

    journal_group_order = (("新增", "new"), ("加碼", "add"),
                           ("減碼", "reduce"), ("刪除", "delete"))
    day_sections = []
    displayed_stock_count = 0

    def merge_journal_logs(logs_in_group):
        """同日同檔同類型合併顯示；底層原始 log 不改寫。"""
        merged, order = {}, []
        for log in logs_in_group:
            code = str(log.get("code") or "").strip()
            if not code:
                continue
            if code not in merged:
                item = dict(log)
                existing_logs = list(log.get("_merged_logs") or [])
                item["_merged_logs"] = existing_logs if existing_logs else [dict(log)]
                item["_merged_count"] = int(log.get("_merged_count") or len(item["_merged_logs"]) or 1)
                merged[code] = item
                order.append(code)
                continue
            item = merged[code]
            item["_merged_logs"].append(dict(log))
            item["shares_delta"] = int(item.get("shares_delta") or 0) + int(log.get("shares_delta") or 0)
            # SQL 讀回的 logs 是「最新在前」，不能直接用第一筆 before／最後一筆 after。
            # 先依實際操作順序（created_at，再 id）排序，再取最早 before 與最後 after，
            # 否則像「-10 股」很容易被畫成「3 → 8 股」這種數學上不可能的結果。
            item["_merged_logs"].sort(key=lambda x: (
                str(x.get("created_at") or ""), int(x.get("id") or 0)))
            ordered = item["_merged_logs"]
            raw_befores = [int(x.get("shares_before") or 0) for x in ordered]
            raw_afters = [int(x.get("shares_after") or 0) for x in ordered]
            item["shares_before"] = raw_befores[0] if raw_befores else 0
            item["shares_after"] = raw_afters[-1] if raw_afters else int(item.get("shares_after") or 0)
            before = int(item.get("shares_before") or 0)
            delta = int(item.get("shares_delta") or 0)
            item["change_pct"] = (delta / before * 100) if before > 0 else None
            # 顯示成交價以最後一筆操作為準，與「操作後」一致。
            last_price = ordered[-1].get("trade_price") if ordered else None
            if last_price is not None:
                item["trade_price"] = last_price
            item["_merged_count"] = int(item.get("_merged_count") or 1) + 1
        return [merged[c] for c in order]
    for day in sorted(grouped, key=lambda value: value or date.min, reverse=True):
        day_logs = grouped[day]
        day_text = day.strftime("%Y/%m/%d") if day else "日期待確認"
        # 同日同檔先跨「新增／加碼／減碼」全部合併，再決定最後分類。
        # 這樣若今天是 11→1 再 1→0，首頁只顯示「刪除 11 股、11→0」，
        # 不會先列一筆減碼、再列一筆刪除，避免使用者誤以為發生兩種不同事件。
        day_by_code = {}
        code_order = []
        for raw_log in day_logs:
            code = str(raw_log.get("code") or "").strip()
            if not code:
                continue
            if code not in day_by_code:
                item = dict(raw_log)
                item["_merged_logs"] = [dict(raw_log)]
                item["_merged_count"] = 1
                day_by_code[code] = item
                code_order.append(code)
            else:
                item = day_by_code[code]
                item["_merged_logs"].append(dict(raw_log))
                item["_merged_count"] = int(item.get("_merged_count") or 1) + 1

        merged_day_logs = []
        for code in code_order:
            item = day_by_code[code]
            ordered = sorted(item["_merged_logs"], key=lambda x: (
                str(x.get("created_at") or ""), int(x.get("id") or 0)))
            item["_merged_logs"] = ordered
            item["shares_before"] = int(ordered[0].get("shares_before") or 0)
            item["shares_after"] = int(ordered[-1].get("shares_after") or 0)
            item["shares_delta"] = sum(int(x.get("shares_delta") or 0) for x in ordered)
            before = int(item["shares_before"])
            delta = int(item["shares_delta"])
            item["change_pct"] = (delta / before * 100) if before > 0 else None
            last_price = ordered[-1].get("trade_price")
            if last_price is not None:
                item["trade_price"] = last_price
            # 最終歸零就是「刪除」；其餘才依淨變化判斷新增／加碼／減碼。
            if item["shares_after"] == 0 and before > 0 and delta < 0:
                item["action"] = "reduce"
                item["_journal_force_delete"] = True
            elif delta > 0:
                item["action"] = "add"
                item["_journal_force_delete"] = False
            else:
                item["action"] = "reduce"
                item["_journal_force_delete"] = False
            merged_day_logs.append(item)

        row_parts = []
        attached_pnl_keys = set()
        status_groups = {label: [] for label, _cls in journal_group_order}
        for log in merged_day_logs:
            if log.get("_journal_force_delete"):
                status_label, status_cls = "刪除", "delete"
            else:
                status_label, status_cls = _position_change_journal_status(log)
            status_groups[status_label].append((log, status_label, status_cls))
        for group_label, group_cls in journal_group_order:
            logs_in_group = status_groups[group_label]
            if not logs_in_group:
                continue
            row_parts.append(
                f'<div class="position-journal-category {group_cls}"><b>{group_label}</b>'
                f'<small>{len(logs_in_group)} 筆</small></div>')
            merged_group = merge_journal_logs([x[0] for x in logs_in_group])
            displayed_stock_count += len(merged_group)
            row_parts[-1] = (
                f'<div class="position-journal-category {group_cls}"><b>{group_label}</b>'
                f'<small>{len(merged_group)} 檔</small></div>')
            for log in merged_group:
                status_label, status_cls = group_label, group_cls
                code = str(log.get("code") or "")
                name = html.escape(str(stock_display_name(code, inst_data)))
                action = ("加碼" if log.get("action") == "add" else
                           ("刪除" if status_label == "刪除" else "減碼"))
                delta = int(log.get("shares_delta") or 0)
                before = int(log.get("shares_before") or 0)
                delta_text = f"{delta:+,} 股"
                delta_class = "up" if delta > 0 else "down"
                after = int(log.get("shares_after") or 0)
                change_pct = log.get("change_pct")
                change_text = ("100%" if status_label == "新增" else
                               (f"{change_pct:+.2f}%" if change_pct is not None else "待確認"))
                weight = log.get("current_weight")
                # 持股已歸零時，目前權重必然是 0；不應因刪除標的缺少即時價格而顯示待確認。
                weight_text = ("0.00%" if after == 0 else
                               f"{weight:.2f}%" if weight is not None else "待確認")
                event_weight = log.get("event_weight")
                event_weight_text = (f"{event_weight:+.2f}%"
                                     if event_weight is not None else "待確認")
                event_weight_class = ("up" if event_weight is not None and event_weight > 0 else
                                      "down" if event_weight is not None and event_weight < 0 else "flat")
                price = log.get("trade_price")
                price_text = (f"成交 {price:,.2f}" if price is not None else
                              "配股" if trade_journal.is_system(log.get("note")) else "成交價待確認")
                note = html.escape(trade_journal.shown(log.get("note")))
                note_html = f'<small>{note}</small>' if note else ''
                merged_count = int(log.get("_merged_count") or 1)
                merged_logs = list(log.get("_merged_logs") or [])
                pnl_key = (code, day)
                realized_pl = realized_by_key.get(pnl_key)
                if pnl_key in attached_pnl_keys:
                    pnl_html = ''
                elif action == "減碼" and realized_pl is not None:
                    attached_pnl_keys.add(pnl_key)
                    pnl_cls = "up" if realized_pl >= 0 else "down"
                    pnl_html = (f'<small class="position-journal-pnl {pnl_cls}">'
                                 f'已實現損益 {realized_pl:+,.0f}</small>')
                elif action == "減碼":
                    pnl_html = '<small class="position-journal-pnl flat">已實現損益 待確認</small>'
                else:
                    pnl_html = ''
                detail_html = ""
                if merged_count > 1:
                    detail_rows = []
                    for idx, raw_log in enumerate(merged_logs, 1):
                        raw_delta = int(raw_log.get("shares_delta") or 0)
                        raw_before = int(raw_log.get("shares_before") or 0)
                        raw_after = int(raw_log.get("shares_after") or 0)
                        raw_pct = (raw_delta / raw_before * 100) if raw_before > 0 else None
                        raw_pct_text = f"{raw_pct:+.2f}%" if raw_pct is not None else "待確認"
                        raw_price = raw_log.get("trade_price")
                        raw_price_text = f"　成交 {float(raw_price):,.2f}" if raw_price is not None else ""
                        raw_cls = "up" if raw_delta > 0 else "down" if raw_delta < 0 else "flat"
                        detail_rows.append(
                            f'<div class="position-journal-detail-row">'
                            f'<span>第 {idx} 筆</span>'
                            f'<b class="{raw_cls}">{raw_delta:+,} 股</b>'
                            f'<span>{raw_before:,} → {raw_after:,} 股</span>'
                            f'<span>{html.escape(raw_pct_text)}{raw_price_text}</span>'
                            f'</div>')
                    detail_html = (
                        f'<details class="position-journal-details" data-home-view="journal-{day_text}-{html.escape(code, quote=True)}">'
                        f'<summary><span class="journal-expand-label">展開 {merged_count} 筆操作 ⌄</span><span class="journal-collapse-label">收合操作 ⌃</span></summary>'
                        f'<div class="position-journal-detail-body">{"".join(detail_rows)}</div>'
                        f'</details>')

                extra_html = (f'<div class="position-journal-extra">{pnl_html}{note_html}</div>'
                              if pnl_html or note_html else "")
                row_parts.append(f'''<div class="position-journal-row state-{status_cls}">
  <div class="position-journal-name"><b>{name}</b><small>{html.escape(code)}<br>{price_text}</small></div>
  <div class="position-journal-status"><span class="position-journal-badge {status_cls}">{status_label}</span></div>
  <div class="position-journal-cell"><b class="{delta_class}">{delta_text}</b><small>{before:,} → {after:,}</small></div>
  <div class="position-journal-cell"><b>{html.escape(change_text)}</b><small>持股變動幅度</small></div>
  <div class="position-journal-cell"><b>{html.escape(weight_text)}</b><small>目前權重</small><small class="{event_weight_class}">{html.escape(event_weight_text)}</small><small>權重變動</small></div>
  {extra_html}{detail_html}
</div>''')
        cancelled_html = ""

        if not row_parts:
            continue
        day_sections.append(
            f'<div class="position-journal-day">{day_text}</div>'
            f'{"".join(row_parts)}')

    filter_text = (selected_date.strftime("%Y/%m/%d") if selected_date else "全部日期")
    return f'''<section class="position-journal">
  <div class="position-journal-head"><div class="position-journal-title-actions"><h2>操作日報</h2></div><small>{displayed_stock_count} 檔標的・{len(enriched)} 筆原始操作<br>{html.escape(filter_text)}</small></div>
  <div class="position-journal-table-head"><span>標的</span><span>狀態</span><span>持股變動</span><span>持股變動<br>幅度</span><span>目前權重<br>權重變動</span></div>
  {"".join(day_sections)}
</section>'''
