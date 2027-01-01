"""排行榜頁。"""
import calendar
import html
import json
import math
import threading
import time
from datetime import date, datetime, timedelta
from db_core import get_db_connection, release_db_connection
from flask import request
from institutional_flows import _leaderboard_date
from leaderboard_data import (
    BOT_INITIAL_CAPITAL, BOT_STOP_LOSS_PCT, LEADERBOARD_MIN_SNAPSHOTS, _build_current_month_board,
    _curve_volatility_and_stability, _leaderboard_cache, _leaderboard_cache_lock, _leaderboard_data_date,
    _load_persisted_leaderboard_page, _maybe_refresh_leaderboard_background, _rank_status_from_previous,
    _rebase_period_curve, get_leaderboard_member, get_my_rank_summary, get_rank_status_map,
    join_leaderboard, leaderboard_season_info, leaderboard_verified_long_return, leave_leaderboard,
    max_drawdown,
)
from leaderboard_view import render_member_holdings, render_strategy_details
from medal_pages import _medal_name_looks
from page_caches import _web_fragment_cache_get, _web_fragment_cache_put
from page_shell import render_loading_shell, render_page, respond_page, wants_fragment
from price_history import next_taiwan_trading_day
from tw_calendar import _is_taiwan_intraday_window, is_twse_trading_day, taiwan_today
from user_accounts import inject_csrf_inputs, preserve_web_token, safe_html_text, valid_web_csrf
from web_app import app, web_login_required



def _leaderboard_settlement_periods(today=None):
    """回傳今天是否為月末／季末最後一個台股交易日。"""
    today = today or taiwan_today()
    if not is_twse_trading_day(today):
        return []
    try:
        next_trade = next_taiwan_trading_day(today)
    except Exception as exc:
        print(f"⚠️ 判斷排行榜結算日失敗：{exc}")
        return []
    periods = []
    if next_trade.month != today.month or next_trade.year != today.year:
        periods.append(("month", f"{today.year}-{today.month:02d}", f"{today.year}/{today.month:02d} 月榜"))
    if (((today.month - 1) // 3) != ((next_trade.month - 1) // 3) or
            next_trade.year != today.year):
        q = (today.month - 1) // 3 + 1
        periods.append(("season", f"{today.year}Q{q}", f"{today.year} 第 {q} 季"))
    return periods


def render_leaderboard_chart(series_map, chart_market, top_keys, highlight_key=None, *,
                             start_date=None, include_previous_close=False):
    """Plot a board's time window and stitch the signed-in member's verified intervals."""
    def period_returns(curve, *, reset_start=False):
        points = list(curve or [])
        if start_date is None and not reset_start:
            return points
        visible = points if start_date is None else [(day, value) for day, value in points if day >= start_date]
        if not visible:
            return []
        first_value = visible[0][1]
        if include_previous_close and start_date is not None:
            first_value = next((value for day, value in reversed(points) if day < start_date), first_value)
        baseline = 1 + first_value / 100
        if baseline <= .01:
            return []
        return [(day, ((1 + value / 100) / baseline - 1) * 100) for day, value in visible]

    own_key = str(highlight_key) if highlight_key is not None else None
    ordered_keys = list(dict.fromkeys(str(key) for key in top_keys))
    if own_key in series_map:
        ordered_keys = [own_key] + [key for key in ordered_keys if key != own_key]

    lines = []
    for key in ordered_keys:
        item = series_map.get(key)
        if not item:
            continue
        name = safe_html_text(item.get("nickname") if isinstance(item, dict) else key)
        curve = (item.get("curve") or []) if isinstance(item, dict) else item
        shown_curve = period_returns(curve)
        if start_date is None and isinstance(item, dict) and (item.get("joined") or item.get("history")):
            shown_curve, _, _, _ = leaderboard_verified_long_return(item)
        elif key == own_key and isinstance(item, dict):
            joined = item.get("joined")
            current_start = curve[0][0] if curve else None
            earlier = [segment for segment in (item.get("history") or [])
                       if segment and (current_start is None or segment[-1][0] < current_start)]
            if earlier:
                combined = []
                growth = 1.0
                for segment in sorted(earlier, key=lambda points: points[0][0]) + [curve]:
                    eligible = [(day, value) for day, value in segment
                                if (joined is None or day >= joined) and (not combined or day > combined[-1][0])]
                    if start_date is None and len(eligible) < 2:
                        continue
                    returns = period_returns(eligible, reset_start=True)
                    if not returns:
                        continue
                    combined.extend((day, (growth * (1 + value / 100) - 1) * 100)
                                    for day, value in returns)
                    growth = 1 + combined[-1][1] / 100
                if combined:
                    shown_curve = combined
        if len(shown_curve) >= 2:
            lines.append((key, name, shown_curve))

    chart_market = period_returns(chart_market, reset_start=True)
    all_dates = sorted({day for _, _, curve in lines for day, _ in curve}
                       | {day for day, _ in chart_market})
    if len(all_dates) < 2:
        return ('<div class="empty">資料還在累積中，'
                '至少需要 2 天以上的資料才能畫出走勢。</div>')

    vals = [0] + [v for _, _, curve in lines for _, v in curve] + [v for _, v in chart_market]
    lo, hi = min(vals), max(vals)
    if hi - lo < 1:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.12
    lo, hi = lo - pad, hi + pad

    W, H = 640, 190
    xi = {d: i for i, d in enumerate(all_dates)}
    n = len(all_dates)
    X = lambda d: (xi[d] / (n - 1)) * W
    Y = lambda v: (1 - (v - lo) / (hi - lo)) * H

    parts = [f'<line x1="0" y1="{Y(0):.1f}" x2="{W}" y2="{Y(0):.1f}" '
             f'stroke="var(--rule)" stroke-width="1" stroke-dasharray="2,3"/>']
    if chart_market:
        p = "M " + " L ".join(f"{X(d):.1f},{Y(v):.1f}" for d, v in chart_market)
        ui_market_points = html.escape(json.dumps([{'x':round(X(d),1),'y':round(Y(v),1),'date':d.isoformat(),'value':v,'name':'加權指數'} for d,v in chart_market],ensure_ascii=False),quote=True)
        parts.append(f'<path class="leaderboard-chart-market" data-ui-points="{ui_market_points}" d="{p}" fill="none" stroke="#8799A8" '
                     f'stroke-width="1.6" stroke-dasharray="5,4" vector-effect="non-scaling-stroke"/>')

    own_tint = "#1457B8"
    own_mark = '<b style="color:inherit!important;font-weight:800!important">你</b> '
    tints = ["#E5484D", "#17A673", "#F08C00", "#8E4EC6", "#12A5BC", "#D6409F", "#8A5A2B", "#7C8F1C"]
    legend, others = [], 0
    series = []
    for key, name, curve in lines:
        mine = key == own_key
        color = own_tint if mine else tints[others % len(tints)]
        others += not mine
        p = "M " + " L ".join(f"{X(d):.1f},{Y(v):.1f}" for d, v in curve)
        series_key_attr = html.escape(str(key), quote=True)
        ui_points = html.escape(json.dumps([{'x':round(X(d),1),'y':round(Y(v),1),'date':d.isoformat(),'value':v,'name':name} for d,v in curve],ensure_ascii=False),quote=True)
        series.append(f'<path class="leaderboard-chart-series" data-ui-points="{ui_points}" data-series-key="{series_key_attr}" d="{p}" fill="none" stroke="{color}" '
                     f'stroke-width="{3.6 if mine else 1.6}" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>')
        legend.append(f'<button type="button" class="leaderboard-chart-toggle" data-series-toggle="{series_key_attr}" aria-pressed="true"><i style="background:{color}"></i>{own_mark if mine else ""}{name} '
                      f'{curve[-1][1]:+.1f}%</button>')
    parts.extend(reversed(series))  # 自己排第一個，最後畫才會疊在最上面
    if chart_market:
        # 大盤的第一個收盤比圖晚開始時，寫清楚從哪天算。
        first_day = chart_market[0][0]
        since = f"（{first_day.month}/{first_day.day} 起）" if first_day > all_dates[0] else ""
        legend.append(f'<span class="leaderboard-chart-market-toggle"><i style="background:#8799A8"></i>'
                      f'大盤{since} {chart_market[-1][1]:+.1f}%</span>')

    # X 軸刻度：依涵蓋期間自動切換單位。
    #
    # 只寫「08/20 – 09/03」的話，資料一長就看不出中間哪一段在漲跌——
    # 使用者要的是「幾月到幾月」。但現在只有十幾天，硬標月份會變成
    # 「8月、9月」兩個字擠在一起，反而更難看，所以依跨度自動決定：
    #   < 2 個月  → 標日期（現況）
    #   2 個月～2 年 → 標月份
    #   > 2 年    → 標年份
    span_days = (all_dates[-1] - all_dates[0]).days
    ticks = []
    if span_days < 60:
        unit, fmt = "day", "%m/%d"
        keys = [d.strftime(fmt) for d in all_dates]
    elif span_days < 730:
        unit, fmt = "month", "%Y-%m"
        keys = [d.strftime(fmt) for d in all_dates]
    else:
        unit, fmt = "year", "%Y"
        keys = [d.strftime(fmt) for d in all_dates]

    # 每個單位取第一個出現的位置當刻度
    seen = set()
    for d, key in zip(all_dates, keys):
        if key in seen:
            continue
        seen.add(key)
        label = (d.strftime("%m/%d") if unit == "day" else
                 (f"{d.month}月" if unit == "month" else str(d.year)))
        ticks.append((d, label))
    # 刻度太密就抽稀，避免文字互相重疊
    max_ticks = 6
    if len(ticks) > max_ticks:
        step = (len(ticks) + max_ticks - 1) // max_ticks
        ticks = ticks[::step]
    # 月份刻度跨年時，第一個補上年份才不會誤會
    if unit == "month" and ticks:
        first_d, first_label = ticks[0]
        if len({d.year for d, _l in ticks}) > 1:
            ticks[0] = (first_d, f"{first_d.year} {first_label}")

    axis_parts = []
    for d, label in ticks:
        x = X(d)
        axis_parts.append(
            f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{H}" '
            f'stroke="var(--rule)" stroke-width="1" stroke-dasharray="2,4" '
            f'opacity="0.55"/>')
    axis_html = "".join(
        f'<span style="position:absolute;left:{X(d) / W * 100:.2f}%;'
        f'transform:translateX(-{0 if X(d) < W * .04 else 100 if X(d) > W * .96 else 50}%);white-space:nowrap">{label}</span>'
        for d, label in ticks)

    return f"""
<svg class="ui-interactive-chart" viewBox="0 0 {W} {H}" width="100%" height="{H}" preserveAspectRatio="none"
     style="display:block">{''.join(axis_parts)}{''.join(parts)}</svg>
<div class="chart-axis" style="position:relative;height:16px;margin-top:3px;
     color:var(--ink-faint);font-size:10.5px">{axis_html}</div>
<div class="legend" style="margin-top:6px">{''.join(legend)}
  <span style="color:var(--ink-faint);margin-left:auto">
    {all_dates[0].strftime('%Y/%m/%d')} – {all_dates[-1].strftime('%Y/%m/%d')}</span>
</div>"""

_LEADERBOARD_HISTORICAL_CACHE = {}

_LEADERBOARD_HISTORICAL_CACHE_LOCK = threading.RLock()


def get_leaderboard_historical_summary(months=6, seasons=4):
    """只回傳已完成的自然月／自然季；當期結算完成後才進入歷史。"""
    today = taiwan_today()
    try:
        _cache_key = (int(months), int(seasons), today.year, today.month)
    except (TypeError, ValueError):
        _cache_key = (6, 4, today.year, today.month)
    _now_mono = time.monotonic()
    with _LEADERBOARD_HISTORICAL_CACHE_LOCK:
        _entry = _LEADERBOARD_HISTORICAL_CACHE.get(_cache_key)
        if _entry and _now_mono - _entry[0] < 300.0:
            print("⚡ 排行榜歷史彙總命中 300 秒快取", flush=True)
            return _entry[1]
    out = {"months": [], "seasons": []}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT s.snapshot_date, s.user_id, s.return_pct, m.nickname
            FROM leaderboard_rank_snapshots s
            LEFT JOIN leaderboard_members m ON m.user_id = s.user_id
            WHERE s.board = 'long' AND s.snapshot_date >= %s
            ORDER BY s.snapshot_date ASC, s.rank ASC
        """, (date(today.year - 2, 1, 1),))
        rows = cur.fetchall(); cur.close()
    except Exception as exc:
        print(f"⚠️ 讀取排行榜歷史失敗: {exc}")
        return out
    finally:
        release_db_connection(conn)

    by_user = {}
    for d, user_id, ret, nickname in rows:
        if d is None or ret is None:
            continue
        key = str(user_id).strip()
        # 00991A 經理人已下架：不要再把舊快照列入月榜／賽季歷史。
        # 只從排行榜歷史彙總排除，不刪除資料庫中的原始快照。
        _history_identity = f"{key} {nickname or ''}".casefold()
        if "00991a" in _history_identity:
            continue
        bot_display_names = {"bot:blackhorse": "黑馬", "bot:radar": "雷達", "bot:yaochi_00981a": "瑤池金母｜00981A 經理人", "bot:manager_00403a": "張哲瑋｜00403A 經理人"}
        display_name = bot_display_names.get(key) or (nickname or key)
        by_user.setdefault(key, []).append((d, float(ret), display_name))

    def pk(d, kind):
        return f"{d.year}-{d.month:02d}" if kind == 'month' else f"{d.year}Q{(d.month-1)//3+1}"

    def period_bounds(period, kind):
        if kind == 'month':
            y, mo = map(int, period.split('-'))
            start = date(y, mo, 1)
            end = date(y, mo, calendar.monthrange(y, mo)[1])
        else:
            y, q = int(period[:4]), int(period[-1])
            start = date(y, (q-1)*3+1, 1)
            end_month = (q-1)*3+3
            end = date(y, end_month, calendar.monthrange(y, end_month)[1])
        return start, end

    def completed_period_keys(kind, limit):
        keys = sorted({pk(d, kind) for vals in by_user.values() for d, _, _ in vals}, reverse=True)
        completed = []
        for period in keys:
            _start, end = period_bounds(period, kind)
            # 當期即使已到最後交易日，也先留在「今日結算」；跨日後才進歷史。
            if end >= today:
                continue
            completed.append(period)
            if len(completed) >= limit:
                break
        return completed

    def build(kind, limit):
        try:
            limit = max(0, int(limit))
        except (TypeError, ValueError):
            limit = 0
        result = []
        for period in completed_period_keys(kind, limit):
            start, end = period_bounds(period, kind)
            users = []
            for uid, vals in by_user.items():
                inside = sorted([x for x in vals if start <= x[0] <= end], key=lambda x: x[0])
                if not inside:
                    continue
                _end_d, end_r, nick = inside[-1]
                before = sorted([x for x in vals if x[0] < start], key=lambda x: x[0])
                base_r = before[-1][1] if before else inside[0][1]
                try:
                    period_ret = ((1 + end_r/100) / (1 + base_r/100) - 1) * 100
                except ZeroDivisionError:
                    continue
                users.append({"user_id": uid, "nickname": nick, "return_pct": period_ret})
            users.sort(key=lambda x: x['return_pct'], reverse=True)
            result.append({"period": period, "rows": users})
        return result

    out['months'] = build('month', months)
    out['seasons'] = build('season', seasons)
    with _LEADERBOARD_HISTORICAL_CACHE_LOCK:
        _LEADERBOARD_HISTORICAL_CACHE[_cache_key] = (time.monotonic(), out)
        if len(_LEADERBOARD_HISTORICAL_CACHE) > 12:
            _oldest = sorted(_LEADERBOARD_HISTORICAL_CACHE.items(), key=lambda item: item[1][0])[:4]
            for _old_key, _ in _oldest:
                _LEADERBOARD_HISTORICAL_CACHE.pop(_old_key, None)
    return out


def leaderboard_aligned_benchmark(curve, market_by_date, return_key, shown_return, today, season_start, month_start):
    """Use the two valuation dates behind the displayed ranking return."""
    if shown_return is None:
        return None
    points = list(curve or [])
    if return_key == "m30":
        points = [(day, value) for day, value in points if day >= today - timedelta(days=30)]
    elif return_key == "season_ret":
        points = [(day, value) for day, value in points if day >= season_start]
    elif return_key == "month_ret":
        before = [(day, value) for day, value in points if day < month_start]
        points = before[-1:] + [(day, value) for day, value in points if month_start <= day <= today]
    if len(points) < 2:
        return None
    start, start_value = points[0]
    end, end_value = points[-1]
    index_start, index_end = market_by_date.get(start), market_by_date.get(end)
    if start >= end or index_start is None or index_end is None or min(start_value, index_start, index_end) <= -100:
        return None
    aligned_return = ((100 + end_value) / (100 + start_value) - 1) * 100
    if not math.isclose(aligned_return, shown_return, rel_tol=0, abs_tol=.005):
        return None
    market_return = ((100 + index_end) / (100 + index_start) - 1) * 100
    return market_return, round(shown_return - market_return, 2)


def render_leaderboard_relative_return(comparison):
    if comparison is None:
        return ""
    _, difference = comparison
    if difference > 0:
        tone, label, value = "up", "超額報酬", f"+{difference:.2f}"
    elif difference < 0:
        tone, label, value = "down", "落後加權", f"{abs(difference):.2f}"
    else:
        return '<span class="lb-relative" data-tone="flat">與加權持平</span>'
    return (f'<span class="lb-relative" data-tone="{tone}"><span>{label}</span>'
            f'<b>{value} <small>個百分點</small></b></span>')


@app.route("/web/leaderboard", methods=["GET", "POST"])
@web_login_required
def web_leaderboard(uid):
    """
    全站績效排行榜。

    三個刻意的限制：
    ・預設不參加，要自己填暱稱加入——排行榜會把報酬率給別人看，
      跟「持股只用於你自己的分析」是兩件事，必須明確 opt-in。
    ・只顯示報酬率、持股檔數、加入天數，不顯示任何金額與持股內容。
    ・報酬率從加入那天起算，不用歷史成本，否則比的是誰入市早不是誰操作好。
    """
    page_started = time.monotonic()
    msg = ""
    cheer = None  # ("join"|"leave", 暱稱)：成功時播一次動畫
    if request.method == "POST" and not valid_web_csrf():
        return respond_page("排行榜", '<div class="msg">安全驗證已過期，請重新整理後再送出。</div>', "leaderboard")
    if request.method == "POST":
        before = get_leaderboard_member(uid)
        if request.form.get("action") == "leave":
            if leave_leaderboard(uid):
                msg = "已退出排行榜。"
                cheer = ("leave", before["nickname"]) if before else None
            else:
                msg = "退出失敗，請稍後再試。"
        else:
            ok, err = join_leaderboard(
                uid, request.form.get("nickname", ""),
                show_holdings=bool(request.form.get("show_holdings")))
            msg = ("已完成排行榜報名；目前先進入排隊觀察中，"
                   "有效資料達標後會依既有規則正式納入。" if ok
                   else (err or "加入失敗"))
            if ok and before:
                msg = "已儲存排行榜設定。"
            elif ok:
                cheer = ("join", request.form.get("nickname", "").strip()[:12])

    # 送出表單後直接回完整頁面：載入殼會再 GET 一次，「已完成報名」或錯誤訊息就不見了。
    if not wants_fragment() and request.method != "POST":
        return render_loading_shell(
            "排行榜", "leaderboard",
            ["正在讀取成員名單…", "正在計算每人的報酬率…", "正在整理排名…"],
                note="以個股與 ETF 的收盤紀錄估算報酬，賣出費稅計入損益。")

    _leaderboard_fragment_cache_key = None
    if request.method == "GET" and wants_fragment() and request.args.get("refresh") != "1":
        _leaderboard_fragment_cache_key = (
            str(uid), str(request.args.get("t") or request.cookies.get("stockbot_token") or ""),
            tuple(sorted((k, tuple(request.args.getlist(k))) for k in request.args.keys()
                         if k not in {"t", "fragment", "_nav"})))
        # 排行榜以快照為資料來源，數十秒內重用既有 HTML 可省去數次遠端 DB round-trip。
        _leaderboard_cache_ttl = 600.0 if _is_taiwan_intraday_window() else 600.0
        _cached_leaderboard_body = _web_fragment_cache_get(
            "leaderboard", _leaderboard_fragment_cache_key, _leaderboard_cache_ttl)
        if _cached_leaderboard_body is not None:
            print("⚡ 排行榜命中個人 HTML 快取", flush=True)
            return respond_page("排行榜", _cached_leaderboard_body, "leaderboard")

    me = get_leaderboard_member(uid)
    board_started = time.monotonic()

    # V247：短時間內再次切回排行榜，優先用程序記憶體裡已解析的快照，
    # 避免每次都重新讀取／解析較大的 Supabase JSONB 曲線資料。
    with _leaderboard_cache_lock:
        _board_memory = _leaderboard_cache.get((100, 365))
    _board_memory_fresh = bool(
        _board_memory and _board_memory.get("value") and
        time.time() - float(_board_memory.get("at") or 0) < 600
    )
    if _board_memory_fresh:
        persisted_for_page = {
            "value": _board_memory["value"],
            "data_date": _board_memory.get("data_date"),
            "computed_at": None,
            "source_meta": {"source": "process_memory_cache"},
        }
        print("⚡ 排行榜命中 180 秒記憶體快取：%.0fms" %
              ((time.monotonic() - board_started) * 1000), flush=True)
    else:
        persisted_for_page = _load_persisted_leaderboard_page(allow_stale=True)
    if persisted_for_page:
        all_boards, (series_map, market) = persisted_for_page["value"]
        with _leaderboard_cache_lock:
            _leaderboard_cache[(100, 365)] = {
                "at": time.time(), "value": persisted_for_page["value"],
                "source": "persisted_stale",
                "data_date": persisted_for_page.get("data_date"),
            }
        # 使用者開頁時絕不啟動重型排行榜重算。
        # 最新快照由 warmup／既有排程負責建立；這裡只負責把最後一份
        # 完整結果快速送出，避免背景工作與 HTTP 請求搶 DB／CPU。
        board_done = time.monotonic()
        print("⚡ 排行榜頁面只讀 Supabase 快照：%.0fms" %
              ((board_done - board_started) * 1000))
    else:
        # 沒有任何持久化快照時，也不能讓使用者卡在一年行情＋機器人模擬。
        # 先啟動一次背景建立，HTTP 立即回傳「整理中」，瀏覽器每 3 秒重試；
        # 一旦快照完成就直接顯示。這是唯一允許由頁面觸發背景重算的情況。
        _maybe_refresh_leaderboard_background(force=False)
        pending_html = """
<div class="msg">排行榜正在建立最新資料，頁面會自動更新。<br>
<span class="sub">不需要停留等待，約數秒後會自動重新整理。</span></div>
<script>
(function(){
  var n=0;
  function retry(){
    n++;
    if(n>40) return;
    var u=new URL(window.location.href);
    u.searchParams.set('fragment','1');
    fetch(u.toString(), {credentials:'same-origin'})
      .then(function(r){ if(!r.ok) throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理')); return r.text(); })
      .then(function(html){
        if(html.indexOf('排行榜正在建立最新資料') >= 0){
          setTimeout(retry,3000);
        }else{
          var c=document.getElementById('content');
          if(c) c.innerHTML=html;
        }
      })
      .catch(function(){ setTimeout(retry,3000); });
  }
  setTimeout(retry,3000);
})();
</script>
"""
        if wants_fragment():
            return preserve_web_token(inject_csrf_inputs(pending_html))
        return render_page("排行榜", pending_html, nav_active="leaderboard")
    # 舊的持久化快照可能還保存「黑馬機器人／雷達機器人」或 bot:xxx，
    # 顯示層統一改成中文名稱，避免快取未重建時把內部 ID 顯示給使用者。
    bot_display_names = {"bot:blackhorse": "黑馬", "bot:radar": "雷達", "bot:yaochi_00981a": "瑤池金母｜00981A 經理人", "bot:manager_00403a": "張哲瑋｜00403A 經理人"}
    def _normalise_bot_names(rows):
        out = []
        for row in rows or []:
            item = dict(row)
            uid = str(item.get("user_id") or "").strip()
            if uid in bot_display_names:
                item["nickname"] = bot_display_names[uid]
            elif item.get("nickname") in ("黑馬機器人", "雷達機器人"):
                item["nickname"] = "黑馬" if uid == "bot:blackhorse" else "雷達" if uid == "bot:radar" else "瑤池金母｜00981A 經理人"
            # ETF 經理人是「一般參賽者」，不是機器人。
            # 舊版快照可能曾把他們標成 is_bot=True，這裡強制洗回正常參賽者。
            if uid in {"bot:yaochi_00981a", "bot:manager_00403a"}:
                item["is_bot"] = False
                item["is_manager"] = True
            out.append(item)
        return out

    def _dedup_board(rows):
        out, seen = [], set()
        for row in rows or []:
            item = dict(row)
            key = str(item.get("user_id") or "").strip()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out

    # 00981A、00403A 兩位經理人只參加短線／賽季／月榜，不納入「長線｜加入後累計」。
    # 長線是拿一般參賽者的累計績效比較，00981A 的歷史績效跨度過大，
    # 因此從長線榜與長線排名計算一起排除。
    _long_excluded_manager_ids = {
        "bot:yaochi_00981a",
        "bot:manager_00403a",
    }
    _long_rows = [
        r for r in (all_boards.get("long") or [])
        if str((r or {}).get("user_id") or "").strip() not in _long_excluded_manager_ids
    ]
    boards = {
        "long": _normalise_bot_names(_dedup_board(_long_rows[:100])[:20]),
        "short": _normalise_bot_names(_dedup_board((all_boards.get("short") or [])[:100])[:20]),
        "season": _normalise_bot_names(_dedup_board((all_boards.get("season") or [])[:100])[:20]),
        "waiting": _normalise_bot_names(_dedup_board(all_boards.get("waiting") or [])),
    }
    month_rows, month_info = _build_current_month_board(all_boards, series_map, market)
    season_info = all_boards.get("season_info") or leaderboard_season_info()

    # 強制把兩位經理人補回「本季」：舊版 Supabase 快照可能沒有 season rows，
    # 但只要 series_map 還有他們的實際績效曲線，就可以在顯示層重新計算本季績效。
    _manager_ids = {"bot:yaochi_00981a", "bot:manager_00403a"}
    _manager_names = {
        "bot:yaochi_00981a": "瑤池金母｜00981A 經理人",
        "bot:manager_00403a": "張哲瑋｜00403A 經理人",
    }
    _season_rows = [dict(r) for r in (boards.get("season") or [])]
    _season_seen = {str(r.get("user_id") or "").strip() for r in _season_rows}
    for _mid in _manager_ids:
        if _mid in _season_seen:
            continue
        _sitem = series_map.get(_mid) or {}
        _curve = _sitem.get("curve") if isinstance(_sitem, dict) else _sitem
        _scurve = _rebase_period_curve(_curve, start_date=season_info["start"])
        if len(_scurve) < 2:
            continue
        _season_rows.append({
            "user_id": _mid,
            "nickname": _manager_names[_mid],
            "holdings": 1 if _mid == "bot:yaochi_00981a" else 0,
            "etf_holdings": 1 if _mid == "bot:yaochi_00981a" else 0,
            "joined": _curve[0][0] if _curve else season_info["start"],
            "show": True, "detail": None,
            "ret": _curve[-1][1], "m30": None, "days": len(_curve), "m30_days": 0,
            "points": len(_curve), "is_bot": False, "is_manager": True,
            "season_ret": _scurve[-1][1],
            "season_days": (_scurve[-1][0] - _scurve[0][0]).days,
            "season_mdd": max_drawdown(_scurve),
            "bot_mode": "yaochi_00981a" if _mid == "bot:yaochi_00981a" else "manager_00403a",
        })
    _season_rows.sort(key=lambda r: r.get("season_ret") if r.get("season_ret") is not None else -1e99, reverse=True)
    boards["season"] = _normalise_bot_names(_dedup_board(_season_rows[:100])[:20])
    boards["month"] = _normalise_bot_names(_dedup_board(month_rows[:100])[:20])
    with _leaderboard_cache_lock:
        leaderboard_meta = dict(_leaderboard_cache.get((100, 365)) or {})
    # 開頁不會重算排行榜，顯示的就是已保存的那份；寫「更新中」會讓人一直等（週末尤其明顯）。
    if leaderboard_meta.get("source") in ("persisted", "persisted_stale"):
        leaderboard_source = "已保存排名"
    else:
        leaderboard_source = "本次完整計算"
    leaderboard_data_date = leaderboard_meta.get("data_date") or _leaderboard_data_date(
        series_map, market)
    leaderboard_data_date = (leaderboard_data_date.isoformat()
                             if isinstance(leaderboard_data_date, (date, datetime))
                             else str(leaderboard_data_date or "未標日期"))
    # 期間結算卡：只有「今天真的就是該期最後一個台股交易日」才顯示。
    # 不能只用「資料更新到今天」判斷，否則每個月第一個交易日也會被誤當成結算日。
    settlement_html = ""
    _today = taiwan_today()
    _data_day = _leaderboard_date(leaderboard_data_date)
    _settlement_period_kinds = {p[0] for p in _leaderboard_settlement_periods(_today)}
    if _data_day == _today and _settlement_period_kinds:
        def _render_settlement_card(board_name, icon, title, info, ret_key, days_key):
            # 是否結算完全由 TWSE 月末／季末最後交易日判斷；
            # market curve 只負責確認資料已經更新到今天。
            if board_name not in _settlement_period_kinds:
                return ""
            _pts = []
            for _pt in (market or []):
                if isinstance(_pt, (list, tuple)) and _pt:
                    _dd = _leaderboard_date(_pt[0])
                    if _dd is not None and info["start"] <= _dd <= info["end"]:
                        _pts.append(_dd)
            if not _pts or max(_pts) != _today:
                return ""
            _rows = boards.get(board_name) or []
            _rank = next((i for i, r in enumerate(_rows, 1)
                          if str(r.get("user_id") or "").strip() == str(uid).strip()), None)
            _row = _rows[_rank - 1] if _rank else None
            _series_item = series_map.get(str(uid)) or {}
            _curve = _series_item.get("curve") if isinstance(_series_item, dict) else _series_item
            _period_curve = _rebase_period_curve(_curve, start_date=info["start"])
            _ret = _row.get(ret_key) if _row else (_period_curve[-1][1] if _period_curve else None)
            _days = int(_row.get(days_key) or 0) if _row else len(_period_curve)
            _mdd = max_drawdown(_period_curve) if _period_curve else None
            _vol, _stability = _curve_volatility_and_stability(_period_curve)
            _mkt_curve = _rebase_period_curve(market, start_date=info["start"])
            _mkt_ret = _mkt_curve[-1][1] if _mkt_curve else None
            _excess = (_ret - _mkt_ret) if _ret is not None and _mkt_ret is not None else None
            _participant_count = len([r for r in _rows if r.get(ret_key) is not None])
            # 更多成績單指標：排名百分位、超越人數、正報酬日／勝率、平均日報酬。
            _daily_changes = []
            for _i in range(1, len(_period_curve)):
                try:
                    _daily_changes.append(float(_period_curve[_i][1]) - float(_period_curve[_i-1][1]))
                except Exception:
                    continue
            _positive_days = sum(1 for _x in _daily_changes if _x > 0)
            _negative_days = sum(1 for _x in _daily_changes if _x < 0)
            _flat_days = sum(1 for _x in _daily_changes if _x == 0)
            _active_days = len(_daily_changes)
            _win_rate = (_positive_days / _active_days * 100.0) if _active_days else None
            _avg_day = (sum(_daily_changes) / _active_days) if _active_days else None
            _positive_txt = f"{_positive_days} 天" if _active_days else "—"
            _win_txt = f"{_win_rate:.0f}%" if _win_rate is not None else "—"
            _avg_txt = f"{_avg_day:+.2f}%" if _avg_day is not None else "—"
            _beaten = (_participant_count - _rank) if _rank and _participant_count else None
            _percentile = (( _participant_count - _rank + 1) / _participant_count * 100.0) if _rank and _participant_count else None
            _beaten_txt = f"{_beaten} 人" if _beaten is not None else "—"
            _percentile_txt = f"前 {_percentile:.0f}%" if _percentile is not None else "—"
            _return_mdd_ratio = (float(_ret) / abs(float(_mdd))) if _ret is not None and _mdd not in (None, 0) else None
            _return_mdd_txt = f"{_return_mdd_ratio:.2f}" if _return_mdd_ratio is not None else "—"
            _max_up_streak = _max_down_streak = _cur_up = _cur_down = 0
            for _x in _daily_changes:
                if _x > 0:
                    _cur_up += 1; _cur_down = 0
                elif _x < 0:
                    _cur_down += 1; _cur_up = 0
                else:
                    _cur_up = _cur_down = 0
                _max_up_streak = max(_max_up_streak, _cur_up)
                _max_down_streak = max(_max_down_streak, _cur_down)
            _up_streak_txt = f"{_max_up_streak} 天" if _active_days else "—"
            _down_streak_txt = f"{_max_down_streak} 天" if _active_days else "—"
            _ret_txt = f"{float(_ret):+.2f}%" if _ret is not None else "—"
            _mkt_txt = f"{float(_mkt_ret):+.2f}%" if _mkt_ret is not None else "—"
            _excess_txt = f"{float(_excess):+.2f}%" if _excess is not None else "—"
            _mdd_txt = f"−{abs(float(_mdd)):.2f}%" if _mdd is not None else "—"
            _rank_txt = f"#{_rank}" if _rank else "未上榜"
            _stability_txt = html.escape(_stability or "資料不足")
            _start_txt = info["start"].strftime("%Y/%m/%d")
            _end_txt = info["end"].strftime("%Y/%m/%d")
            _span_txt = f"{_start_txt}–{_end_txt}"
            _best_day = max(_daily_changes) if _daily_changes else None
            _worst_day = min(_daily_changes) if _daily_changes else None
            _best_txt = f"{_best_day:+.2f}%" if _best_day is not None else "—"
            _worst_txt = f"{_worst_day:+.2f}%" if _worst_day is not None else "—"

            # 成績單圖表：累積報酬 vs 大盤。直接用 inline SVG，不依賴外部 JS。
            def _scorecard_svg(curve, market_curve):
                try:
                    c = [(d, float(v)) for d, v in (curve or []) if d is not None and v is not None]
                    m = {d: float(v) for d, v in (market_curve or []) if d is not None and v is not None}
                    c = sorted(c, key=lambda x: x[0])
                    if len(c) < 2:
                        return '<div class="scorecard-chart-empty">本期有效資料不足，暫無法繪製趨勢圖。</div>'
                    pairs = [(d, v, m.get(d)) for d, v in c]
                    vals = [v for _, v, _ in pairs] + [mv for _, _, mv in pairs if mv is not None]
                    lo, hi = min(vals), max(vals)
                    if hi == lo:
                        hi += 1.0; lo -= 1.0
                    W, H, L, R, T, B = 560, 210, 42, 14, 18, 32
                    def xy(i, v):
                        x = L + i * (W-L-R) / max(1, len(pairs)-1)
                        y = T + (hi-v) * (H-T-B) / (hi-lo)
                        return x, y
                    pts = ' '.join(f'{xy(i,v)[0]:.1f},{xy(i,v)[1]:.1f}' for i,(_,v,_) in enumerate(pairs))
                    market_pairs = [(i, mv) for i,(_,_,mv) in enumerate(pairs) if mv is not None]
                    mpts = ' '.join(f'{xy(i,mv)[0]:.1f},{xy(i,mv)[1]:.1f}' for i,mv in market_pairs)
                    grid = []
                    for frac in (0, .5, 1):
                        y = T + frac*(H-T-B)
                        val = hi - frac*(hi-lo)
                        grid.append(f'<line x1="{L}" y1="{y:.1f}" x2="{W-R}" y2="{y:.1f}" stroke="#e8edf2" stroke-width="1"/><text x="4" y="{y+4:.1f}" fill="#8b97a5" font-size="10">{val:+.1f}%</text>')
                    end_label = pairs[-1][0].strftime('%m/%d') if hasattr(pairs[-1][0], 'strftime') else ''
                    start_label = pairs[0][0].strftime('%m/%d') if hasattr(pairs[0][0], 'strftime') else ''
                    market_line = f'<polyline points="{mpts}" fill="none" stroke="#a7b0ba" stroke-width="2" stroke-dasharray="5 4" stroke-linecap="round"/>' if mpts else ''
                    market_legend = '<span><i class="legend-market"></i>大盤</span>' if mpts else ''
                    return f'''<div class="scorecard-chart">
  <div class="scorecard-chart-head"><b>績效走勢</b><span>累積報酬</span></div>
  <svg viewBox="0 0 {W} {H}" role="img" aria-label="本期累積報酬走勢圖">{''.join(grid)}
    <polyline points="{pts}" fill="none" stroke="#1769aa" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
    {market_line}
    <text x="{L}" y="{H-7}" fill="#8b97a5" font-size="10">{start_label}</text>
    <text x="{W-R}" y="{H-7}" text-anchor="end" fill="#8b97a5" font-size="10">{end_label}</text>
  </svg>
  <div class="scorecard-chart-legend"><span><i class="legend-user"></i>你的報酬</span>{market_legend}</div>
</div>'''
                except Exception:
                    return '<div class="scorecard-chart-empty">圖表資料暫時無法產生。</div>'

            _chart_html = _scorecard_svg(_period_curve, _mkt_curve)
            return f'''<section class="settlement-report-card">
  <div class="settlement-report-top"><span>{icon} {html.escape(title)}</span><small>{html.escape(info.get("label", ""))}</small></div>
  <div class="settlement-report-title"><span class="scorecard-rank">{_rank_txt}</span> <b>本期最終排名</b><em>共 {_participant_count} 人</em></div>
  <div class="settlement-report-main"><strong>{html.escape(_ret_txt)}</strong><span>本期總報酬</span></div>
  {_chart_html}
  <div class="settlement-report-grid">
    <div><small>超額大盤</small><b>{html.escape(_excess_txt)}</b><span>大盤 {html.escape(_mkt_txt)}</span></div>
    <div><small>排名位置</small><b>{html.escape(_percentile_txt)}</b><span>超越 {html.escape(_beaten_txt)}</span></div>
    <div><small>最大回撤</small><b>{html.escape(_mdd_txt)}</b><span>從本期高點至低點</span></div>
    <div><small>報酬／回撤</small><b>{html.escape(_return_mdd_txt)}</b><span>數值越高代表報酬相對回撤較大</span></div>
    <div><small>穩定度</small><b>{_stability_txt}</b><span>依本期日報酬波動</span></div>
    <div><small>有效樣本</small><b>{_days} 天</b><span>本期有效紀錄</span></div>
    <div><small>上漲天數</small><b>{html.escape(_positive_txt)}</b><span>下跌 { _negative_days } 天・持平 { _flat_days } 天</span></div>
    <div><small>勝率</small><b>{html.escape(_win_txt)}</b><span>有變動日中上漲占比</span></div>
    <div><small>平均單日</small><b>{html.escape(_avg_txt)}</b><span>本期平均日報酬</span></div>
    <div><small>最佳單日</small><b>{html.escape(_best_txt)}</b><span>單日報酬</span></div>
    <div><small>最差單日</small><b>{html.escape(_worst_txt)}</b><span>單日報酬</span></div>
    <div><small>最長連漲</small><b>{html.escape(_up_streak_txt)}</b><span>連續上漲交易日</span></div>
    <div><small>最長連跌</small><b>{html.escape(_down_streak_txt)}</b><span>連續下跌交易日</span></div>
    <div><small>參賽人數</small><b>{_participant_count} 人</b><span>本期有有效績效</span></div>
  </div>
  <div class="settlement-report-period"><span>📅 結算期間</span><b>{_span_txt}</b></div>
  <div class="settlement-report-foot"><span>✓ 本期已完成結算</span><span>結算日 {_today.strftime("%Y/%m/%d")}</span></div>
</section>'''

        _cards = [
            _render_settlement_card("month", "📅", "本月結算成績單", month_info, "month_ret", "month_days"),
            _render_settlement_card("season", "🏆", "本季結算成績單", season_info, "season_ret", "season_days"),
        ]
        _cards = [x for x in _cards if x]
        if _cards:
            settlement_html = '''<section class="settlement-wrap">
  <div class="settlement-kicker">TODAY · SETTLEMENT</div>
  <h2>🏁 今日結算成績單</h2>
  <p>今天是本期最後一個有效交易日。本月及本季成績將依各自的結算日封存。結算完成後，這一期會自動封存到「更多 → 排行榜歷史」。</p>
  ''' + ''.join(_cards) + '''
</section>'''
    rank_inputs = []
    for board_name in ("short", "long", "season", "month"):
        for current_rank, row in enumerate(boards.get(board_name, []), 1):
            rank_inputs.append((board_name, row.get("user_id"), current_rank))
    rank_status_map = get_rank_status_map(rank_inputs)
    rank_status_done = time.monotonic()
    view = request.args.get("board", "short")
    active_board = view if view in ("short", "long", "season", "month") else "short"
    is_short = active_board == "short"

    # ── 參加／退出 ──
    waiting_user_ids = {str(r.get("user_id")) for r in (boards.get("waiting") or [])}
    ranked_user_ids = {str(r.get("user_id")) for name in ("short", "long", "season", "month")
                       for r in (boards.get(name) or [])}
    # 剛加入時快照裡可能還沒有自己，一樣算排隊中。
    me_is_waiting = bool(me and (str(uid) in waiting_user_ids or str(uid) not in ranked_user_ids))
    # 自己在排隊時，講清楚還差幾筆——只說「尚不足」會讓人不知道要等多久
    my_wait_note = "有效每日紀錄尚不足，達標後自動納入正式名次。"
    if me_is_waiting:
        mine = next((r for r in (boards.get("waiting") or [])
                     if str(r.get("user_id")) == str(uid)), None)
        if mine is not None:
            pts = int(mine.get("points") or 0)
            need = max(0, LEADERBOARD_MIN_SNAPSHOTS - pts)
            my_wait_note = (
                f"已加入，目前累積 {pts}/{LEADERBOARD_MIN_SNAPSHOTS} 筆每日紀錄。"
                + (f"再 {need} 個交易日收盤後自動納入正式名次。" if need
                   else "資料已達標，下次更新後納入正式名次。"))
    if me:
        joined_txt = me["joined_on"].strftime("%Y/%m/%d") if me["joined_on"] else "—"
        chk = " checked" if me.get("show_holdings") else ""
        state = "公開中" if me.get("show_holdings") else "未公開"
        member_state = "排隊觀察中" if me_is_waiting else "正式參賽中"
        panel = f"""
<div class="callout">
  <b>{member_state}</b>：你以 <b>{safe_html_text(me['nickname'])}</b> 的身分報名，起算日 {joined_txt}。
  <div class="sub" style="margin-top:8px">{my_wait_note if me_is_waiting else "已符合目前資料條件，沿用既有規則計算。"}</div>
  持股內容：<b>{state}</b>
  <div class="sub" style="margin-top:8px">
    重新加入不會重設起算日——否則賠錢時退出再加入就能把負報酬洗掉。
  </div>
</div>
<form class="add" method="post">
  <h3>修改設定</h3>
  <div class="fields">
    <div><label>顯示暱稱</label>
      <input name="nickname" maxlength="12" value="{safe_html_text(me['nickname'])}" required></div>
  </div>
  <label class="opt" style="margin-top:10px">
    <input type="checkbox" name="show_holdings"{chk}>
    公開我的最大持股與最佳持股
  </label>
  <div class="sell-hint">
    勾選後其他人會看到你的<b>最大持股（代號與權重）</b>、
    <b>報酬最好的一檔</b>與<b>最大產業佔比</b>。<br>
    仍然不會顯示任何金額、股數或完整持股清單。不勾選就只顯示報酬率。
  </div>
  <button type="submit">儲存</button>
</form>
<form method="post" style="margin-top:12px"
      data-confirm="退出後你的成績會從榜上移除。" data-confirm-title="退出排行榜？" data-confirm-ok="退出" data-confirm-danger
      onsubmit="return !!window.StockBotConfirm||confirm(this.dataset.confirm)">
  <input type="hidden" name="action" value="leave">
  <button class="del" type="submit">退出排行榜</button>
</form>"""
    else:
        panel = """
<form class="add" method="post">
  <h3>參加排行榜</h3>
  <div class="fields">
    <div><label>顯示暱稱（其他人看得到）</label>
      <input name="nickname" maxlength="12" placeholder="例如：阿軒" required></div>
  </div>
  <label class="opt" style="margin-top:10px">
    <input type="checkbox" name="show_holdings">
    順便公開我的最大持股與最佳持股（可不勾）
  </label>
  <button type="submit">加入</button>
  <div class="sell-hint">
    參加後其他成員會看到你的<b>暱稱、報酬率、最大回檔、持股檔數、加入天數</b>。<br>
    <b>不會</b>顯示任何金額、股數或完整持股清單。隨時可以退出。<br>
    報酬率從你加入那天起算，之前的損益不列入。
  </div>
</form>"""

    # ── 榜單 ──
    # 個人戰況仍沿用前 100 名摘要；榜單卡片本身則只批次查詢畫面上的前 20 名。
    # 已有本頁 top20 與排名狀態，直接重用；避免 get_my_rank_summary()
    # 預設再呼叫 build_leaderboard(top_n=100) 造成第二次重型計算。
    my_rank = get_my_rank_summary(uid, boards=all_boards,
                                  rank_status_map=rank_status_map)

    def render_rank_status(status, compact=False):
        if status.get("rank") is None:
            return '<span class="rank-move muted">尚未上榜</span>'
        if status.get("delta") is None:
            return '<span class="rank-move muted">等待前一日</span>'
        delta = status["delta"]
        if delta > 0:
            text = f"↑ {delta} 名"
            if status.get("streak", 0) >= 2:
                text += f"・連續 {status['streak']} 次上升"
            return f'<span class="rank-move up">{text}</span>'
        if delta < 0:
            text = f"↓ {abs(delta)} 名"
            if status.get("streak", 0) >= 2:
                text += f"・連續 {status['streak']} 次下降"
            return f'<span class="rank-move down">{text}</span>'
        return '<span class="rank-move flat">— 無變化</span>'

    def render_my_rank_card(board_name, label):
        status = my_rank[board_name]
        if status.get("rank") is None:
            title = "尚未上榜"
            detail = "有足夠有效紀錄後會顯示你的排名。"
        elif status.get("delta") is None:
            title = f"#{status['rank']}"
            detail = "已建立目前排名，等待前一日紀錄比較。"
        else:
            title = f"#{status['rank']}　{render_rank_status(status)}"
            detail = f"昨日 #{status['previous']}"
        return f'''<div class="my-rank-card"><small>{label}</small><b>{title}</b><span>{detail}</span></div>'''

    return_keys = {"short": "m30", "long": "ret", "season": "season_ret", "month": "month_ret"}
    market_by_date = dict(market or [])

    def member_comparison(row, key, shown_return):
        if key == "ret" and row.get("long_verified_intervals"):
            market_return = row.get("long_mkt_ret")
            return (market_return, round(shown_return - market_return, 2)) if market_return is not None else None
        item = series_map.get(str(row.get("user_id") or "").strip()) or {}
        curve = item.get("curve") if isinstance(item, dict) else item
        return leaderboard_aligned_benchmark(curve, market_by_date, key, shown_return,
                                             _today, season_info["start"], month_info["start"])

    medal_looks = _medal_name_looks({str(r.get("user_id") or "").strip() for rows in (boards[b] for b in ("short", "long", "season", "month"))
                                     for r in rows if not r.get("is_bot")})

    def board_rows(rows, key, status_map):
        """用手機優先的簡潔卡片呈現榜單，明細只在使用者主動展開時讀取。"""
        if not rows:
            return ('<div class="empty">這個榜還沒有資料。<br><br>'
                    '<span style="font-size:12.5px">加入後會先進入排隊觀察；'
                    '有效資料達標後才會出現正式名次。</span></div>')
        out, podium = [], len(rows) >= 3
        for current_rank, r in enumerate(rows, 1):
            mine = str(r.get("user_id")) == str(uid)
            rank = f"#{current_rank}"
            nickname = safe_html_text(r["nickname"])
            is_bot = r.get("is_bot")
            is_benchmark = is_bot and r.get("bot_mode") == "yaochi_00981a"
            main_v = r.get(key)
            # 某些機器人／經理人或快照在該榜單可能暫時沒有數值；
            # 排行榜頁不能因 None 與 0 比較而整頁 500。
            try:
                main_v_num = float(main_v) if main_v is not None else None
            except (TypeError, ValueError):
                main_v_num = None
            return_text = f"{main_v_num:+.2f}%" if main_v_num is not None else "—"
            cls = "flat" if main_v_num in (None, 0) else ("up" if main_v_num > 0 else "down")
            board_for_status = {"m30": "short", "ret": "long", "season_ret": "season", "month_ret": "month"}.get(key, "long")
            rank_state = status_map.get(
                (board_for_status, str(r.get("user_id")).strip()),
                _rank_status_from_previous(current_rank, []))
            movement = render_rank_status(rank_state)
            previous = rank_state.get("previous")
            rise_attr = (f' data-lb-previous="{previous}"'
                         if mine and isinstance(previous, int) and previous > current_rank else "")
            # 各榜獨立顯示自己的有效樣本。
            if key == "m30":
                span = r.get("m30_days") or 0
            elif key == "ret":
                span = r.get("days") or 0
            else:
                span = r.get("month_days" if key == "month_ret" else "season_days") or 0
            sample_note = '<small>樣本偏少・參考排名</small>' if span < 10 else ''
            span_html = (f'<span class="rank-meta-item rank-meta-sample">'
                         f'<em>有效樣本</em><b class="rank-meta-value">{span} 天{sample_note}</b></span>')

            supporting = []
            # 對照數字跟著目前所看的榜單走，避免短線／賽季畫面一直拿長線累計比較。
            # 短線：主數字＝近30天，對照本季。
            # 賽季：主數字＝本季，對照近30天。
            # 長線：主數字＝加入後累計，對照近30天。
            if key == "m30" and r.get("season_ret") is not None:
                sc = "up" if r["season_ret"] >= 0 else "down"
                supporting.append(f'<span class="rank-meta-item"><em>本季</em>'
                                  f'<b class="rank-meta-value num {sc}">{r["season_ret"]:+.1f}%</b></span>')
            elif key == "ret" and r.get("m30") is not None:
                sc = "up" if r["m30"] >= 0 else "down"
                supporting.append(f'<span class="rank-meta-item"><em>短線近 30 天</em>'
                                  f'<b class="rank-meta-value num {sc}">{r["m30"]:+.1f}%</b></span>')
            elif key == "season_ret" and r.get("m30") is not None:
                sc = "up" if r["m30"] >= 0 else "down"
                supporting.append(f'<span class="rank-meta-item"><em>短線近 30 天</em>'
                                  f'<b class="rank-meta-value num {sc}">{r["m30"]:+.1f}%</b></span>')
            comparison = member_comparison(r, key, main_v_num)
            relative_badge = render_leaderboard_relative_return(comparison)
            if comparison is not None:
                supporting.append(f'<span class="rank-meta-item rank-meta-excess"><em>加權指數 {comparison[0]:+.2f}%</em>'
                                  f'{relative_badge}</span>')
            mdd_key = {"m30": "m30_mdd", "ret": "long_mdd", "season_ret": "season_mdd", "month_ret": "month_mdd"}.get(key, "long_mdd")
            mdd = r.get(mdd_key)
            if mdd is not None:
                supporting.append(f'<span class="rank-meta-item"><em>最大回檔</em>'
                                  f'<b class="rank-meta-value num">-{mdd:.1f}%</b></span>')
            stab_key = {"m30": "m30_stability", "ret": "long_stability", "season_ret": "season_stability"}.get(key, "long_stability")
            stab = r.get(stab_key)
            if stab and stab != "資料不足":
                supporting.append(f'<span class="rank-meta-item"><em>穩定度</em>'
                                  f'<b class="rank-meta-value">{safe_html_text(str(stab))}</b></span>')
            holdings_text = f'{r["holdings"]} 檔'
            if r.get("etf_holdings"):
                holdings_text += f'（含 ETF {r["etf_holdings"]} 檔）'
            supporting.append(f'<span class="rank-meta-item"><em>持股</em>'
                              f'<b class="rank-meta-value">{holdings_text}</b></span>')

            detail = (render_strategy_details(r, BOT_INITIAL_CAPITAL, BOT_STOP_LOSS_PCT)
                      if is_bot else render_member_holdings(r.get("detail")))
            participant_label = ("ETF 對照" if is_benchmark else "策略機器人") if is_bot else ("我" if mine else "")
            participant_tag = f'<small class="lb-participant">{participant_label}</small>' if participant_label else ""
            look = medal_looks.get(str(r.get("user_id") or "").strip()) or ("", "", "")
            out.append(f"""
<details class="lb-member" data-personal="{str(mine).lower()}" data-place="{current_rank}"{f' data-podium="{len(out) + 1}"' if podium and len(out) < 3 else ""}{rise_attr}{look[0]}>
  <summary class="lb-member-trigger">
    <span class="lb-place">{rank}</span>
    <span class="lb-name"><b{look[1]}>{nickname}</b>{look[2]}{participant_tag}</span>
    <span class="lb-movement">{movement}</span>
    <span class="lb-return"><strong class="lb-performance {cls}">{return_text}</strong>{relative_badge}</span>
    <span class="lb-chevron" aria-hidden="true"></span>
  </summary>
  <div class="lb-member-detail">
    <div class="lb-detail-overview">
      <div><span class="lb-muted">期間報酬</span><strong class="lb-performance {cls}">{return_text}</strong></div>
      <div><span class="lb-muted">目前名次</span><strong>{rank}</strong>{movement}</div>
    </div>
    <section class="lb-detail-section"><h3>績效指標</h3><div class="lb-metrics">{''.join(supporting)}{span_html}</div></section>
    {detail}
  </div>
</details>""")
        return f'<div class="lb-standings{" has-podium" if podium else ""}"><div class="lb-columns" aria-hidden="true"><span>名次</span><span>參與者</span><span>升降</span><span>期間報酬</span></div>{"".join(out)}</div>'

    # 兩榜都先渲染好。資料本來就都算過了（build_leaderboard 同時回 short/long），
    # 原本卻只挑一榜輸出、切換靠 <a> 重新載入整頁——等於為了換個排序
    # 重跑一次完整計算與整頁渲染。改成兩榜都輸出、前端切換顯示，
    # 跟選股台的分頁一樣即點即換。
    board_html = {
        "short": board_rows(boards["short"], "m30", rank_status_map),
        "long": board_rows(boards["long"], "ret", rank_status_map),
        "season": board_rows(boards["season"], "season_ret", rank_status_map),
        "month": board_rows(boards["month"], "month_ret", rank_status_map),
    }
    situation_labels = {
        "month": "月榜｜本月",
        "short": "短線｜近 30 天",
        "long": "長線｜加入後累計",
        "season": f"賽季｜{(all_boards.get('season_info') or leaderboard_season_info()).get('label', '本季')}",
    }

    def render_situation_panel(board_name):
        status = my_rank[board_name]
        row = status.get("row")
        panel_style = "" if board_name == active_board else "display:none"
        if not row:
            if me_is_waiting:
                state_title = "你已成功加入排行榜，目前正在排隊觀察。"
                state_copy = (f"系統會累積有效的每日績效紀錄；達到 {LEADERBOARD_MIN_SNAPSHOTS} 筆後，才會列入正式名次。"
                              "等待期間不會捏造排名，也不會提前公開你的持股明細。")
            elif me:
                state_title = "你已加入排行榜，正在累積績效資料。"
                state_copy = (f"有效每日紀錄累積達 {LEADERBOARD_MIN_SNAPSHOTS} 筆後，這裡就會顯示你的正式排名、期間報酬與相對大盤表現。"
                              "資料尚不足時會先顯示狀態，不會用猜測數字代替。")
            else:
                state_title = "你還沒加入排行榜。"
                state_copy = ("加入後就會從加入日開始累積自己的績效與排名曲線，"
                              "不需要先有持股。請往下找到「加入排行榜」，填寫顯示暱稱即可開始。")
            return (f'<div class="rank-situation-panel" data-situation-panel="{board_name}" style="{panel_style}">'
                    f'<div class="rank-situation-empty">'
                    f'<strong class="rank-state-title">{state_title}</strong>'
                    f'<span class="rank-state-copy">{state_copy}</span>'
                    f'</div></div>')

        key = return_keys[board_name]
        days_key = {"short": "m30_days", "long": "days", "season": "season_days", "month": "month_days"}[board_name]
        value = row.get(key)
        sample_days = int(row.get(days_key) or 0)
        value_cls = "up" if value is not None and value >= 0 else ("down" if value is not None else "flat")
        value_txt = f"{value:+.2f}%" if value is not None else "—"
        rank_title = f"#{status['rank']}" if status.get("rank") else "尚未上榜"
        rank_move = render_rank_status(status) if status.get("delta") is not None else '<span class="rank-move muted">尚無前一日紀錄</span>'
        previous_txt = f"#{status['previous']}" if status.get("previous") else "—"
        previous_note = situation_labels[board_name] if status.get("previous") else "尚無前一日紀錄"
        comparison = member_comparison(row, key, value)
        relative_badge = render_leaderboard_relative_return(comparison) or '<span>相對報酬暫缺</span>'
        period_label = {"short": "近 30 天", "long": "加入後", "season": "本季", "month": "本月"}[board_name]
        sample_note = f"樣本 {sample_days} 天｜參考排名" if sample_days < 10 else f"樣本 {sample_days} 天"
        if board_name == "season":
            _season_info = all_boards.get("season_info") or leaderboard_season_info()
            _season_start = _season_info["start"].strftime("%Y/%m/%d")
            _season_end = _season_info["end"].strftime("%Y/%m/%d")
            sample_note = f"{_season_start}–{_season_end}｜{sample_note}"
        market_txt = f"加權指數 {comparison[0]:+.2f}%" if comparison is not None else "尚無同期大盤資料"
        return f'''<div class="rank-situation-panel" data-situation-panel="{board_name}" style="{panel_style}">
  <div class="rank-situation-grid">
    <div class="rank-situation-item"><small>目前排名</small><b>{rank_title}</b><span class="rank-situation-sub">{rank_move}</span></div>
    <div class="rank-situation-item"><small>{period_label}</small><b class="num {value_cls}">{value_txt}</b><span class="rank-situation-sub">{sample_note}</span></div>
    <div class="rank-situation-item"><small>昨日排名</small><b>{previous_txt}</b><span class="rank-situation-sub">{previous_note}</span></div>
    <div class="rank-situation-item"><small>相對大盤</small>{relative_badge}<span class="rank-situation-sub">{market_txt}</span></div>
  </div>
</div>'''

    situation_panels = "".join(render_situation_panel(name) for name in ("short", "long", "season", "month"))
    leaderboard_guide_html = f'''<section class="rank-explainer" aria-label="排行榜規則說明">
  <details class="rank-explainer-details">
    <summary>
      <span class="rank-explainer-summary-title">排行榜規則</span>
    </summary>
    <div class="rank-explainer-content">
      <p class="rank-explainer-lead">排名依所選榜單的期間報酬率排序；其他指標用來幫助你理解報酬背後的風險與穩定度。這不是獲利保證，也不代表未來績效。</p>
      <div class="rank-explainer-periods">
        <div><b>短線｜近 30 天</b><span>所有參賽者用相同的近 30 天區間比較，觀察近期表現。</span></div>
        <div><b>長線｜加入後累計</b><span>從各自加入排行榜的起算日累積，加入日期不同，觀察期間也不同。</span></div>
        <div><b>賽季｜本季</b><span>每季重新起算，依本季有效交易日的績效比較。</span></div>
      </div>
      <div class="rank-explainer-metrics">
        <b>卡片上的指標代表什麼？</b>
        <ul>
          <li><strong>報酬率：</strong>目前所選期間的組合累積表現，也是榜單排序依據。</li>
          <li><strong>超額報酬：</strong>相對同期大盤多賺或少賺多少；不是單看正報酬。</li>
          <li><strong>最大回檔：</strong>期間內從高點到低點的最大下跌幅度，幫助觀察風險。</li>
          <li><strong>穩定度：</strong>依期間日報酬波動提供的輔助觀察；資料不足時不顯示評級。</li>
        </ul>
      </div>
      <div class="rank-explainer-bottom"><b>如何參加？</b>往下找到「加入排行榜」，填寫顯示暱稱即可，<b>不需要先有持股</b>。加入後先進入排隊觀察；每日有效紀錄累積達到 {LEADERBOARD_MIN_SNAPSHOTS} 筆後，才納入正式名次。你可以選擇是否公開部分持股資訊；不勾選時，榜上只顯示績效，不顯示持股明細。</div>
    </div>
  </details>
</section>'''
    my_rank_html = f'''<section class="rank-situation">
  <div class="rank-situation-title"><h2>我的排名</h2>
    <span class="rank-situation-badge" data-situation-badge="1">{situation_labels[active_board]}</span></div>
  {situation_panels}
</section>'''

    # 排隊區要顯示進度，不能只寫「計算中」。
    # 使用者最想知道的是「還要多久」，看不到進度就會以為卡住或壞了。
    waiting_html = ""
    if boards["waiting"]:
        def waiting_row(r):
            pts = int(r.get("points") or 0)
            need = max(0, LEADERBOARD_MIN_SNAPSHOTS - pts)
            prog = f"{pts}/{LEADERBOARD_MIN_SNAPSHOTS}"
            tail = ("再 %d 個交易日收盤後納入正式名次" % need if need
                    else "資料已達標，下次更新後納入")
            return (f'<div class="row">'
                    f'<div><span class="name">{safe_html_text(r["nickname"])}</span>'
                    f' <span class="badge">排隊觀察中</span></div>'
                    f'<div class="price flat">{prog}</div>'
                    f'<div class="meta"><span>{tail}</span>'
                    f'<span><em>持股</em> {r.get("holdings", 0)} 檔</span></div>'
                    f'</div>')
        items = "".join(waiting_row(r) for r in boards["waiting"])
        waiting_html = f"""
<div class="section-head"><h2>排隊觀察中</h2>
  <span class="section-note">已加入・等待資料達標</span></div>
<div class="mode-note">
  加入後就在這裡，不必等三天才能報名。每個交易日收盤會存一筆資料，
  累積 {LEADERBOARD_MIN_SNAPSHOTS} 筆後自動進入正式名次——
  兩個資料點算出來的報酬不夠可信，先不佔別人的名次。
</div>
<div class="rows">{items}</div>"""

    # 用 button 而非 <a>：連結會觸發整頁重新載入，那正是要避免的事。
    # 保留 data-board 讓 JS 知道該顯示哪一組。
    tabs = f"""
<div class="tabs rank-tabs" id="rankTabs" role="group" aria-label="排行榜分類">
  <button type="button" data-board="short" class="{'on' if active_board == 'short' else ''}">短線 <small>近 30 天</small></button>
  <button type="button" data-board="long" class="{'on' if active_board == 'long' else ''}">長線 <small>加入後累計</small></button>
  <button type="button" data-board="season" class="{'on' if active_board == 'season' else ''}">賽季 <small>本季</small></button>
  <button type="button" data-board="month" class="{'on' if active_board == 'month' else ''}">月榜 <small>本月</small></button>
</div>
<div class="rank-switch-note" data-board-note="month" style="{' ' if active_board == 'month' else 'display:none'}">比較本月累計報酬。</div>
<div class="rank-switch-note" data-board-note="short" style="{' ' if active_board == 'short' else 'display:none'}">
  比較所有人近 30 天的報酬。
</div>
<div class="rank-switch-note" data-board-note="long" style="{' ' if active_board == 'long' else 'display:none'}">
  比較各自加入後的累計報酬。
</div>
<div class="rank-switch-note" data-board-note="season" style="{' ' if active_board == 'season' else 'display:none'}">
  賽季期間：{html.escape((all_boards.get('season_info') or leaderboard_season_info())['start'].strftime('%Y/%m/%d'))}–{html.escape((all_boards.get('season_info') or leaderboard_season_info())['end'].strftime('%Y/%m/%d'))}
</div>
"""

    my_curve_key = str(uid) if me and str(uid) in series_map else None
    chart_periods = {
        "short": ("短期｜近 30 天", _today - timedelta(days=30)),
        "long": ("長期｜加入後可核對累計", None),
        "season": ("賽季｜本季", season_info["start"]),
        "month": ("月榜｜本月", month_info["start"]),
    }
    chart_panels = []
    for board_name, (chart_title, start_date) in chart_periods.items():
        chart = render_leaderboard_chart(
            series_map, market, [str(row["user_id"]) for row in boards[board_name]],
            highlight_key=my_curve_key, start_date=start_date, include_previous_close=board_name == "month")
        panel_style = "" if board_name == active_board else ' style="display:none"'
        chart_panels.append(
            f'<div class="callout rank-chart-panel" data-rank-chart="{board_name}"{panel_style}>'
            f'<div class="lb-long-chart-title">{chart_title}</div>{chart}</div>')

    history_assets = """<style>
.settlement-wrap{margin:0 0 18px;padding:16px;border:1px solid #d8c28d;border-radius:20px;background:linear-gradient(145deg,#fff8dd,#fffdf7);box-shadow:0 8px 22px rgba(120,95,35,.08)}
.settlement-kicker{font-size:9px;letter-spacing:.18em;color:#9a7736;font-weight:900}.settlement-wrap h2{margin:5px 0 4px}.settlement-wrap>p{margin:0 0 12px;color:#766a55;font-size:12px;line-height:1.6}
.settlement-report-card{border:1px solid #e4d2a5;border-radius:16px;background:#fffef8;padding:14px;margin-top:10px}.settlement-report-top{display:flex;justify-content:space-between;gap:10px;align-items:center;color:#7d6538;font-weight:900}.settlement-report-top small{color:#8b8f98;font-weight:600}.settlement-report-title{margin-top:12px;font-size:15px;display:flex;align-items:center;gap:5px}.settlement-report-title b{font-size:12px;color:#7c8796;font-weight:700}.settlement-report-title em{margin-left:auto;font-style:normal;color:#9a8a6d;font-size:10.5px}.scorecard-rank{font-size:20px;font-weight:950;color:#18263a}.settlement-report-main{text-align:center;padding:9px 0 11px}.settlement-report-main strong{display:block;font-size:34px;line-height:1.05;font-weight:950}.settlement-report-main span{display:block;margin-top:5px;color:#7b8591;font-size:12px}.settlement-report-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.settlement-report-grid div{padding:9px;border-radius:11px;background:#faf8f0;border:1px solid #eee6d5}.settlement-report-grid small{display:block;color:#7f8997;font-size:10.5px}.settlement-report-grid b{display:block;margin-top:3px;font-size:17px}.settlement-report-grid span{display:block;margin-top:2px;color:#9aa1aa;font-size:9.5px}.settlement-report-period{display:flex;justify-content:space-between;gap:8px;margin-top:10px;padding:9px 10px;border-radius:10px;background:#fbf8ef;color:#8a7b60;font-size:10.5px}.settlement-report-period b{color:#5d6570;font-size:10.5px}.settlement-report-foot{display:flex;justify-content:space-between;gap:8px;margin-top:10px;padding-top:9px;border-top:1px solid #eee6d5;color:#7b8794;font-size:10.5px}.scorecard-chart{margin:4px 0 12px;padding:10px 10px 7px;border:1px solid #e8edf2;border-radius:12px;background:#fbfcfd}.scorecard-chart-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:3px;color:#344255;font-size:11px}.scorecard-chart-head span{color:#8b97a5;font-weight:600}.scorecard-chart svg{display:block;width:100%;height:auto}.scorecard-chart-legend{display:flex;gap:14px;justify-content:flex-end;color:#8b97a5;font-size:9.5px}.scorecard-chart-legend span{display:flex;align-items:center;gap:4px}.scorecard-chart-legend i{display:inline-block;width:15px;height:3px;border-radius:3px}.legend-user{background:#1769aa}.legend-market{background:#a7b0ba}.scorecard-chart-empty{margin:4px 0 12px;padding:22px 10px;text-align:center;border:1px dashed #dfe5eb;border-radius:12px;color:#8b97a5;font-size:11px;background:#fbfcfd}
.leaderboard-history{margin-top:18px}.history-tabs{margin-bottom:10px}.history-tabs button{min-width:86px}.history-note{font-size:12px;color:var(--ink-soft);margin:0 0 10px}.history-grid{display:grid;gap:10px}.history-period{border:1px solid var(--rule);border-radius:12px;background:var(--paper);overflow:hidden}.history-period-head{display:flex;justify-content:space-between;padding:10px 12px;background:var(--paper-2,#f7f3ea);border-bottom:1px solid var(--rule)}.history-period-head span{font-size:11px;color:var(--ink-faint)}.history-rank-row{display:grid;grid-template-columns:28px 1fr auto;gap:8px;padding:9px 12px;border-bottom:1px solid rgba(120,130,140,.12)}.history-rank-row:last-child{border-bottom:0}.history-rank{font-weight:900;color:var(--ink-faint)}.history-name{font-weight:750;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.history-empty{padding:12px;color:var(--ink-faint);font-size:12px}.history-more{border-top:1px solid var(--rule);background:var(--paper)}.history-more summary{list-style:none;cursor:pointer;padding:11px 12px;color:#1769aa;font-size:12px;font-weight:800;text-align:center}.history-more summary::-webkit-details-marker{display:none}.history-more summary:before{content:"⌄ ";font-size:13px}.history-more[open] summary:before{content:"⌃ "}.history-more-body{border-top:1px solid rgba(120,130,140,.12)}@media(min-width:720px){.history-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
/* Rank explainer: compact by default; full rules expand on demand. */
.rank-explainer{margin:0 0 16px;padding:0;border:1px solid #C9D9E5;border-radius:16px;background:#FFFFFF;color:#233D51;box-shadow:0 4px 14px rgba(31,63,87,.05);overflow:hidden}
.rank-explainer-details>summary{list-style:none;cursor:pointer;padding:15px;display:flex;flex-direction:column;gap:5px}
.rank-explainer-details>summary::-webkit-details-marker{display:none}
.rank-explainer-kicker{font-size:10px;letter-spacing:.15em;font-weight:900;color:#315E80}
.rank-explainer-summary-title{font-size:20px;line-height:1.3;font-weight:900;color:#172B40}
.rank-explainer-summary-lead{font-size:12.5px;line-height:1.65;color:#425D72}
.rank-explainer-toggle{display:flex;align-items:center;justify-content:space-between;margin-top:5px;padding:9px 11px;border-radius:10px;background:#EDF4F8;color:#315E80;font-size:12px;font-weight:850}
.rank-explainer-details[open] .rank-explainer-toggle span{transform:rotate(45deg)}
.rank-explainer-content{padding:0 15px 15px;border-top:1px solid #DFE8EF}
.rank-explainer-lead{margin:12px 0 13px;font-size:13px;line-height:1.75;color:#425D72}
.rank-explainer-periods{display:grid;grid-template-columns:1fr;gap:8px}
.rank-explainer-periods>div{padding:10px 11px;border:1px solid #DFE8EF;border-radius:10px;background:#F5F8FB}
.rank-explainer-periods b{display:block;color:#1F4F70;font-size:13px;margin-bottom:3px}
.rank-explainer-periods span{display:block;color:#425D72;font-size:12px;line-height:1.6}
.rank-explainer-metrics{margin-top:13px;padding-top:12px;border-top:1px solid #DFE8EF}
.rank-explainer-metrics>b{font-size:13px;color:#172B40}
.rank-explainer-metrics ul{margin:8px 0 0;padding-left:19px;color:#425D72;font-size:12px;line-height:1.75}
.rank-explainer-metrics li{margin:4px 0}
.rank-explainer-metrics strong{color:#243F55}
.rank-explainer-bottom{margin-top:13px;padding:11px 12px;border-left:3px solid #315E80;border-radius:0 9px 9px 0;background:#EDF4F8;color:#314F65;font-size:12px;line-height:1.75}
/* V10 final override: legacy dark/light palette blocks must never wash out the empty-state copy. */
body #app-page-content .rank-situation .rank-situation-panel .rank-situation-empty,
body #app-page-content .rank-situation .rank-situation-panel .rank-situation-empty * {
  color:#253E50 !important;-webkit-text-fill-color:#253E50 !important;opacity:1 !important;
  text-shadow:none !important;filter:none !important;visibility:visible !important;
}
body #app-page-content .rank-situation .rank-situation-panel .rank-situation-empty {
  display:block !important;box-sizing:border-box !important;padding:16px !important;
  background:#F4F7F9 !important;border:1px solid #C7D6E0 !important;border-radius:13px !important;
  font-size:14px !important;line-height:1.9 !important;font-weight:700 !important;text-align:left !important;
}
body #app-page-content .rank-situation .rank-situation-panel .rank-situation-empty b,
body #app-page-content .rank-situation .rank-situation-panel .rank-situation-empty strong {
  color:#15364C !important;-webkit-text-fill-color:#15364C !important;font-weight:950 !important;
}
body #app-page-content .rank-situation .rank-situation-title h2,
body #app-page-content .rank-situation .rank-situation-title .rank-situation-badge {
  opacity:1 !important;text-shadow:none !important;
}
@media(min-width:720px){.rank-explainer-periods{grid-template-columns:repeat(3,minmax(0,1fr))}}
</style><script>(function(){var t=document.getElementById('historyTabs');if(!t)return;t.addEventListener('click',function(e){var b=e.target.closest('button[data-history]');if(!b)return;var k=b.getAttribute('data-history');t.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b)});document.querySelectorAll('[data-history-panel]').forEach(function(x){x.style.display=x.getAttribute('data-history-panel')===k?'':'none'})})})();</script>
<style id="v258-rank-visual-system">
/* V258: one consistent high-contrast fintech system; no large blue champion panel. */
#app-page-content .rank-rows .rank-card,
.rank-rows .rank-card {
  box-sizing:border-box !important; margin:0 0 11px !important; padding:14px 13px 13px !important;
  background:#FFFFFF !important; border:1px solid #D4DDE4 !important; border-left:4px solid #AEBBC5 !important;
  border-radius:14px !important; box-shadow:0 2px 5px rgba(16,24,40,.045) !important;
  color:#17212B !important; overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card.rank-champion,
.rank-rows .rank-card.rank-champion {
  background:#FFFEFB !important; border:1px solid #DCCFAF !important; border-left:3px solid #B8872E !important;
  border-radius:14px !important; box-shadow:0 3px 10px rgba(92,72,28,.065) !important;
}
#app-page-content .rank-rows .rank-card.rank-silver,
.rank-rows .rank-card.rank-silver { border-left-color:#98A5AF !important; }
#app-page-content .rank-rows .rank-card.rank-bronze,
.rank-rows .rank-card.rank-bronze { border-left-color:#B77D56 !important; }
#app-page-content .rank-rows .rank-card.rank-silver,
.rank-rows .rank-card.rank-silver { background:#FFFFFF !important; border-color:#D4DDE4 !important; border-left:3px solid #98A5AF !important; }
#app-page-content .rank-rows .rank-card.rank-bronze,
.rank-rows .rank-card.rank-bronze { background:#FFFFFF !important; border-color:#D4DDE4 !important; border-left:3px solid #B77D56 !important; }
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour,
.rank-rows .rank-card.rank-champion .rank-honour {
  display:flex !important; align-items:center !important; justify-content:flex-start !important; flex-direction:row !important;
  gap:10px !important; margin:0 0 12px !important; padding:0 0 11px !important; min-height:0 !important;
  background:transparent !important; border:0 !important; border-left:0 !important; border-bottom:1px solid #E9E1D0 !important;
  border-radius:0 !important; box-shadow:none !important; color:#44391F !important; text-align:left !important;
}
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour:before,
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour:after,
.rank-rows .rank-card.rank-champion .rank-honour:before,
.rank-rows .rank-card.rank-champion .rank-honour:after { display:none !important; content:none !important; }
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour-icon,
.rank-rows .rank-card.rank-champion .rank-honour-icon {
  display:grid !important; place-items:center !important; width:38px !important; height:38px !important; flex:0 0 38px !important;
  padding:2px !important; box-sizing:border-box !important; background:#FFF4D7 !important;
  border:1px solid #E4D09B !important; border-radius:10px !important; filter:none !important;
}
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour-icon svg,
.rank-rows .rank-card.rank-champion .rank-honour-icon svg { display:block !important; width:30px !important; height:30px !important; }
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour b,
.rank-rows .rank-card.rank-champion .rank-honour b { display:block !important; margin:0 !important; color:#59431A !important; font-size:14px !important; line-height:1.3 !important; font-weight:900 !important; letter-spacing:0 !important; }
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour small,
.rank-rows .rank-card.rank-champion .rank-honour small { display:block !important; margin-top:3px !important; color:#6B6251 !important; font-size:12px !important; line-height:1.4 !important; font-weight:650 !important; }
#app-page-content .rank-rows .rank-card .rank-row-main,
.rank-rows .rank-card .rank-row-main {
  display:grid !important; grid-template-columns:minmax(0,1fr) max-content !important;
  grid-template-areas:"primary returns" "movement movement" !important; align-items:center !important;
  gap:7px 10px !important; min-width:0 !important;
}
#app-page-content .rank-rows .rank-card .rank-primary-line,
.rank-rows .rank-card .rank-primary-line {
  grid-area:primary !important; display:grid !important; grid-template-columns:38px minmax(0,1fr) !important;
  align-items:center !important; gap:9px !important; min-width:0 !important; margin:0 !important;
}
#app-page-content .rank-rows .rank-card .rank-number,
.rank-rows .rank-card .rank-number {
  display:inline-flex !important; align-items:center !important; justify-content:center !important;
  box-sizing:border-box !important; width:38px !important; min-width:38px !important; max-width:38px !important;
  height:36px !important; min-height:36px !important; margin:0 !important; padding:0 !important;
  border:1px solid #C9D2D9 !important; border-radius:10px !important; background:#F0F3F5 !important;
  color:#344054 !important; font-size:14px !important; line-height:1 !important; font-weight:950 !important;
  font-variant-numeric:tabular-nums !important; white-space:nowrap !important;
}
#app-page-content .rank-rows .rank-card.rank-champion .rank-number,
.rank-rows .rank-card.rank-champion .rank-number { background:#FFF1C7 !important; color:#785614 !important; border-color:#DCC17C !important; }
#app-page-content .rank-rows .rank-card.rank-silver .rank-number,
.rank-rows .rank-card.rank-silver .rank-number { background:#E7EBEF !important; color:#44515B !important; border-color:#BCC6CE !important; }
#app-page-content .rank-rows .rank-card.rank-bronze .rank-number,
.rank-rows .rank-card.rank-bronze .rank-number { background:#F4E4D9 !important; color:#85502F !important; border-color:#D7B39B !important; }
#app-page-content .rank-rows .rank-card .name,
.rank-rows .rank-card .name {
  display:block !important; min-width:0 !important; max-width:100% !important; margin:0 !important; padding:0 !important;
  color:#17212B !important; font-size:16px !important; line-height:1.35 !important; font-weight:850 !important;
  white-space:normal !important; overflow:visible !important; text-overflow:clip !important; overflow-wrap:anywhere !important; word-break:normal !important;
}
#app-page-content .rank-rows .rank-card.rank-champion .name,
.rank-rows .rank-card.rank-champion .name { color:#241F16 !important; }
#app-page-content .rank-rows .rank-card .rank-return,
.rank-rows .rank-card .rank-return {
  grid-area:returns !important; justify-self:end !important; align-self:center !important; display:inline-flex !important;
  align-items:center !important; justify-content:center !important; box-sizing:border-box !important; margin:0 !important;
  padding:6px 9px !important; border-radius:9px !important; font-size:clamp(18px,4.6vw,22px) !important;
  line-height:1.1 !important; font-weight:950 !important; letter-spacing:-.02em !important; white-space:nowrap !important;
  font-variant-numeric:tabular-nums !important; border:1px solid transparent !important;
}
#app-page-content .rank-rows .rank-card .rank-return.up,
.rank-rows .rank-card .rank-return.up { color:#A61B1B !important; background:#FEE4E2 !important; border-color:#F1A6A0 !important; }
#app-page-content .rank-rows .rank-card .rank-return.down,
.rank-rows .rank-card .rank-return.down { color:#05603A !important; background:#D1FADF !important; border-color:#6CE9A6 !important; }
#app-page-content .rank-rows .rank-card .rank-return.flat,
.rank-rows .rank-card .rank-return.flat { color:#344054 !important; background:#F2F4F7 !important; border-color:#D0D5DD !important; }
#app-page-content .rank-rows .rank-card .rank-movement,
.rank-rows .rank-card .rank-movement {
  grid-area:movement !important; justify-self:start !important; margin:0 0 0 47px !important; padding:4px 8px !important;
  color:#475467 !important; background:#F4F6F8 !important; border:1px solid #D8E0E6 !important;
  border-radius:7px !important; font-size:12px !important; line-height:1.3 !important; font-weight:750 !important;
}
#app-page-content .rank-rows .rank-card .rank-movement,
.rank-rows .rank-card .rank-movement {
  justify-self:start !important; margin:0 0 0 47px !important; padding:0 !important;
  color:#667085 !important; background:transparent !important; border:0 !important; border-radius:0 !important;
  font-size:11.5px !important; line-height:1.35 !important; font-weight:650 !important; box-shadow:none !important;
}
#app-page-content .rank-rows .rank-card .rank-meta,
#app-page-content .rank-rows .rank-card .rank-detail,
#app-page-content .rank-rows .rank-card .rank-private,
.rank-rows .rank-card .rank-meta,
.rank-rows .rank-card .rank-detail,
.rank-rows .rank-card .rank-private { margin:10px 0 0 47px !important; padding:0 !important; color:#344054 !important; font-size:12.5px !important; line-height:1.55 !important; font-weight:650 !important; }
#app-page-content .rank-rows .rank-card .rank-meta,
.rank-rows .rank-card .rank-meta { display:flex !important; flex-wrap:wrap !important; gap:5px 12px !important; }
#app-page-content .rank-rows .rank-card .rank-meta span,
#app-page-content .rank-rows .rank-card .rank-private,
.rank-rows .rank-card .rank-meta span,
.rank-rows .rank-card .rank-private { color:#344054 !important; font-size:12.5px !important; font-weight:700 !important; }
#app-page-content .rank-rows .rank-card .rank-meta em,
#app-page-content .rank-rows .rank-card .rank-detail-body em,
.rank-rows .rank-card .rank-meta em,
.rank-rows .rank-card .rank-detail-body em { color:#667085 !important; font-size:11.5px !important; font-style:normal !important; font-weight:750 !important; }
#app-page-content .rank-rows .rank-card .rank-detail-body > span > em,
.rank-rows .rank-card .rank-detail-body > span > em { white-space:nowrap !important; font-size:10.5px !important; letter-spacing:-.025em !important; }
#app-page-content .rank-rows .rank-card .rank-detail > summary,
#app-page-content .rank-rows .rank-card summary,
.rank-rows .rank-card .rank-detail > summary,
.rank-rows .rank-card summary {
  display:block !important; margin:10px 0 0 47px !important; padding:9px 10px !important;
  color:#344054 !important; background:#F3F5F6 !important; border:1px solid #D1D9DF !important;
  border-radius:9px !important; font-size:12.5px !important; line-height:1.4 !important; font-weight:800 !important;
}
#app-page-content .rank-rows .rank-card.rank-champion .rank-detail > summary,
.rank-rows .rank-card.rank-champion .rank-detail > summary { color:#59431A !important; background:#FBF6E9 !important; border-color:#E5D7B7 !important; }
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body,
.rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
  display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:7px !important;
  margin:8px 0 0 47px !important; padding:0 !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span,
.rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span {
  display:flex !important; flex-direction:column !important; align-items:flex-start !important; justify-content:center !important;
  min-width:0 !important; margin:0 !important; padding:8px 9px !important; background:#F7F8F8 !important;
  border:1px solid #DCE2E6 !important; border-radius:9px !important; color:#273640 !important;
  font-size:12px !important; line-height:1.4 !important; font-weight:750 !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card.rank-champion > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span,
.rank-rows .rank-card.rank-champion > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span { background:#FFFEFB !important; border-color:#E9E0CC !important; }
#app-page-content .rank-rows .rank-card.rank-champion .rank-champion-prompt,
.rank-rows .rank-card.rank-champion .rank-champion-prompt { display:none !important; }
#app-page-content .rank-rows .rank-source-note,
#app-page-content .rank-rows .rank-source-note *,
.rank-rows .rank-source-note { color:#475467 !important; font-weight:700 !important; }
@media(max-width:420px) {
  #app-page-content .rank-rows .rank-card, .rank-rows .rank-card { padding:12px 10px 11px !important; }
  #app-page-content .rank-rows .rank-card .rank-primary-line,
  .rank-rows .rank-card .rank-primary-line { grid-template-columns:34px minmax(0,1fr) !important; gap:7px !important; }
  #app-page-content .rank-rows .rank-card .rank-number,
  .rank-rows .rank-card .rank-number { width:34px !important; min-width:34px !important; max-width:34px !important; height:34px !important; min-height:34px !important; }
  #app-page-content .rank-rows .rank-card .name,
  .rank-rows .rank-card .name { font-size:15px !important; }
  #app-page-content .rank-rows .rank-card .rank-return,
  .rank-rows .rank-card .rank-return { font-size:18px !important; padding:5px 6px !important; }
  #app-page-content .rank-rows .rank-card .rank-meta,
  #app-page-content .rank-rows .rank-card .rank-detail,
  #app-page-content .rank-rows .rank-card .rank-private,
  #app-page-content .rank-rows .rank-card summary,
  .rank-rows .rank-card .rank-meta,
  .rank-rows .rank-card .rank-detail,
  .rank-rows .rank-card .rank-private,
  .rank-rows .rank-card summary { margin-left:41px !important; }
  #app-page-content .rank-rows .rank-card .rank-detail-body,
  .rank-rows .rank-card .rank-detail-body { margin-left:41px !important; }
}
/* V259: reduce card-like decoration and fix mobile holding-weight clipping. */
#app-page-content .rank-rows .rank-card .rank-return,
#app-page-content .rank-rows .rank-card.rank-champion .rank-return,
.rank-rows .rank-card .rank-return,
.rank-rows .rank-card.rank-champion .rank-return {
  display:inline !important; padding:0 !important; margin:0 !important;
  background:transparent !important; border:0 !important; border-radius:0 !important;
  box-shadow:none !important; font-size:clamp(16px,4vw,19px) !important;
  line-height:1.2 !important; letter-spacing:-.015em !important; font-weight:850 !important;
}
#app-page-content .rank-rows .rank-card .rank-return.up,
#app-page-content .rank-rows .rank-card.rank-champion .rank-return.up,
.rank-rows .rank-card .rank-return.up { color:#B42318 !important; }
#app-page-content .rank-rows .rank-card .rank-return.down,
#app-page-content .rank-rows .rank-card.rank-champion .rank-return.down,
.rank-rows .rank-card .rank-return.down { color:#067647 !important; }
#app-page-content .rank-rows .rank-card .rank-return.flat,
#app-page-content .rank-rows .rank-card.rank-champion .rank-return.flat,
.rank-rows .rank-card .rank-return.flat { color:#344054 !important; }
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > summary,
#app-page-content .rank-rows .rank-card > .rank-detail > summary,
.rank-rows .rank-card > .rank-detail > summary {
  margin-left:0 !important; padding:8px 0 !important; background:transparent !important;
  border:0 !important; border-top:1px solid #E1E7EC !important; border-radius:0 !important;
  color:#344054 !important; font-size:12.5px !important; font-weight:750 !important;
}
#app-page-content .rank-rows .rank-card.rank-champion > .rank-detail > summary,
.rank-rows .rank-card.rank-champion > .rank-detail > summary {
  background:transparent !important; border-color:#E5DCC7 !important; color:#59431A !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body,
.rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
  margin:7px 0 0 !important; padding:0 !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:8px 14px !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item,
.rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item {
  display:flex !important; flex-direction:column !important; align-items:flex-start !important;
  justify-content:flex-start !important; gap:3px !important; min-width:0 !important;
  padding:4px 0 !important; margin:0 !important; overflow:visible !important;
  background:transparent !important; border:0 !important; border-bottom:1px solid #E8EDF1 !important;
  border-radius:0 !important; color:#24313B !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .rank-detail-item em,
.rank-rows .rank-card .rank-detail-item em {
  display:block !important; color:#667085 !important; font-size:11px !important;
  line-height:1.35 !important; font-weight:700 !important; white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .rank-detail-value,
.rank-rows .rank-card .rank-detail-value {
  display:block !important; max-width:100% !important; min-width:0 !important;
  color:#24313B !important; font-size:13px !important; line-height:1.4 !important;
  font-weight:800 !important; overflow-wrap:anywhere !important; word-break:normal !important;
}
#app-page-content .rank-rows .rank-card .rank-holding-weight,
.rank-rows .rank-card .rank-holding-weight {
  display:block !important; color:#24313B !important; font-size:13px !important;
  line-height:1.3 !important; font-weight:900 !important; font-variant-numeric:tabular-nums !important;
}
#app-page-content .rank-rows .rank-card .rank-detail-return,
.rank-rows .rank-card .rank-detail-return {
  display:inline !important; margin:0 !important; padding:0 !important;
  background:transparent !important; border:0 !important; border-radius:0 !important;
  font-size:14px !important; line-height:1.3 !important; font-weight:850 !important;
}
#app-page-content .rank-rows .rank-card .rank-detail-return.up,
.rank-rows .rank-card .rank-detail-return.up { color:#B42318 !important; }
#app-page-content .rank-rows .rank-card .rank-detail-return.down,
.rank-rows .rank-card .rank-detail-return.down { color:#067647 !important; }
#app-page-content .rank-rows .rank-card .rank-detail-return.flat,
.rank-rows .rank-card .rank-detail-return.flat { color:#344054 !important; }
#app-page-content .rank-rows .rank-card.rank-champion,
.rank-rows .rank-card.rank-champion {
  border-left-width:3px !important; box-shadow:none !important;
}
#app-page-content .rank-rows .rank-card .rank-number,
.rank-rows .rank-card .rank-number { border-radius:8px !important; }
@media(max-width:420px) {
  #app-page-content .rank-rows .rank-card .rank-return,
  .rank-rows .rank-card .rank-return { font-size:16px !important; }
  #app-page-content .rank-rows .rank-card .rank-meta,
  #app-page-content .rank-rows .rank-card .rank-private,
  .rank-rows .rank-card .rank-meta,
  .rank-rows .rank-card .rank-private { margin-left:41px !important; }
  #app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body,
  .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body { grid-template-columns:repeat(2,minmax(0,1fr)) !important; }
}

/* V260: mobile leaderboard typography/layout repair. Keep the ranking logic unchanged. */
#app-page-content .rank-rows,
.rank-rows { width:100% !important; max-width:100% !important; min-width:0 !important; }
#app-page-content .rank-rows .rank-card,
.rank-rows .rank-card { width:100% !important; max-width:100% !important; min-width:0 !important; box-sizing:border-box !important; }
#app-page-content .rank-rows .rank-card .rank-row-main,
.rank-rows .rank-card .rank-row-main {
  grid-template-columns:minmax(0,1fr) max-content !important;
  grid-template-areas:"primary returns" "movement movement" !important;
  column-gap:8px !important; row-gap:7px !important; min-width:0 !important;
}
#app-page-content .rank-rows .rank-card .rank-primary-line,
.rank-rows .rank-card .rank-primary-line { min-width:0 !important; grid-template-columns:34px minmax(0,1fr) !important; gap:8px !important; }
#app-page-content .rank-rows .rank-card .name,
.rank-rows .rank-card .name {
  min-width:0 !important; max-width:100% !important; overflow-wrap:anywhere !important;
  word-break:normal !important; line-break:auto !important; font-size:clamp(14px,3.8vw,17px) !important;
  line-height:1.4 !important;
}
#app-page-content .rank-rows .rank-card .rank-return,
.rank-rows .rank-card .rank-return {
  max-width:100% !important; white-space:nowrap !important; font-size:clamp(15px,4vw,19px) !important;
  font-variant-numeric:tabular-nums !important; align-self:start !important;
}
#app-page-content .rank-rows .rank-card .rank-movement,
.rank-rows .rank-card .rank-movement { margin-left:42px !important; min-width:0 !important; white-space:normal !important; overflow-wrap:anywhere !important; }
#app-page-content .rank-rows .rank-card .rank-meta,
.rank-rows .rank-card .rank-meta {
  display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  align-items:start !important; gap:10px 12px !important; margin:12px 0 0 42px !important;
  min-width:0 !important; width:auto !important;
}
#app-page-content .rank-rows .rank-card .rank-meta > span,
.rank-rows .rank-card .rank-meta > span {
  display:flex !important; flex-direction:column !important; align-items:flex-start !important;
  justify-content:flex-start !important; gap:3px !important; min-width:0 !important; max-width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important; word-break:normal !important;
  line-height:1.45 !important; font-size:12.5px !important;
}
#app-page-content .rank-rows .rank-card .rank-meta > span > em,
.rank-rows .rank-card .rank-meta > span > em {
  display:block !important; width:100% !important; margin:0 !important; white-space:normal !important;
  font-size:11px !important; line-height:1.35 !important; color:#667085 !important;
}
#app-page-content .rank-rows .rank-card .rank-meta .num,
.rank-rows .rank-card .rank-meta .num { white-space:normal !important; font-variant-numeric:tabular-nums !important; }
#app-page-content .rank-rows .rank-card .rank-detail,
#app-page-content .rank-rows .rank-card .rank-private,
.rank-rows .rank-card .rank-detail,
.rank-rows .rank-card .rank-private { margin-left:0 !important; min-width:0 !important; max-width:100% !important; }
#app-page-content .rank-rows .rank-card .rank-detail > summary,
.rank-rows .rank-card .rank-detail > summary { margin-left:0 !important; white-space:normal !important; overflow-wrap:anywhere !important; }
#app-page-content .rank-rows .rank-card .rank-detail-body,
.rank-rows .rank-card .rank-detail-body { min-width:0 !important; max-width:100% !important; }
#app-page-content .rank-rows .rank-card .rank-honour,
.rank-rows .rank-card .rank-honour { min-width:0 !important; max-width:100% !important; box-sizing:border-box !important; }
#app-page-content .rank-rows .rank-card .rank-honour > div,
.rank-rows .rank-card .rank-honour > div { min-width:0 !important; overflow-wrap:anywhere !important; }
@media (min-width:600px) and (max-width:1099px) {
  #app-page-content .rank-rows .rank-card .rank-meta,
  .rank-rows .rank-card .rank-meta { grid-template-columns:repeat(2,minmax(0,1fr)) !important; }
}
@media (max-width:380px) {
  #app-page-content .rank-rows .rank-card,
  .rank-rows .rank-card { padding:11px 9px !important; }
  #app-page-content .rank-rows .rank-card .rank-meta,
  .rank-rows .rank-card .rank-meta { margin-left:0 !important; }
  #app-page-content .rank-rows .rank-card .rank-movement,
  .rank-rows .rank-card .rank-movement { margin-left:42px !important; }
  #app-page-content .rank-rows .rank-card .rank-primary-line,
  .rank-rows .rank-card .rank-primary-line { grid-template-columns:31px minmax(0,1fr) !important; gap:6px !important; }
  #app-page-content .rank-rows .rank-card .rank-number,
  .rank-rows .rank-card .rank-number { width:31px !important; min-width:31px !important; max-width:31px !important; }
}

/* V262: final leaderboard layout. No viewport-dependent columns: iOS webviews may report a 980px layout viewport.
   Every metric gets its own label/value tile so line-wrapping cannot separate labels from their numbers. */
#app-page-content .rank-rows,
.rank-rows {
  width:100% !important; max-width:100% !important; min-width:0 !important;
}
#app-page-content .rank-rows .rank-card,
.rank-rows .rank-card {
  width:100% !important; max-width:100% !important; min-width:0 !important;
  box-sizing:border-box !important; overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .rank-meta,
.rank-rows .rank-card .rank-meta {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  align-items:stretch !important;
  gap:8px !important;
  margin:13px 0 0 42px !important;
  width:auto !important; min-width:0 !important; box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-item,
.rank-rows .rank-card .rank-meta-item {
  display:flex !important; flex-direction:column !important; align-items:flex-start !important;
  justify-content:flex-start !important; gap:4px !important;
  min-width:0 !important; max-width:100% !important; min-height:54px !important;
  margin:0 !important; padding:8px 9px !important;
  border:1px solid #E2E9EF !important; border-radius:10px !important;
  background:#F5F8FA !important; color:#26394A !important;
  box-sizing:border-box !important; white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-item > em,
.rank-rows .rank-card .rank-meta-item > em {
  display:block !important; margin:0 !important; padding:0 !important;
  color:#718092 !important; font-size:10.5px !important; line-height:1.3 !important;
  font-style:normal !important; font-weight:750 !important; white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-value,
.rank-rows .rank-card .rank-meta-value {
  display:block !important; width:100% !important; max-width:100% !important; min-width:0 !important;
  margin:0 !important; padding:0 !important; border:0 !important; border-radius:0 !important;
  background:transparent !important; color:#26394A !important;
  font-size:13px !important; line-height:1.4 !important; font-weight:850 !important;
  text-align:left !important; white-space:normal !important; overflow-wrap:anywhere !important;
  font-variant-numeric:tabular-nums !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-value.up,
.rank-rows .rank-card .rank-meta-value.up { color:#B42318 !important; }
#app-page-content .rank-rows .rank-card .rank-meta-value.down,
.rank-rows .rank-card .rank-meta-value.down { color:#067647 !important; }
#app-page-content .rank-rows .rank-card .rank-meta-value small,
.rank-rows .rank-card .rank-meta-value small {
  display:block !important; margin-top:3px !important; color:#9A6B2F !important;
  font-size:9px !important; line-height:1.3 !important; font-weight:700 !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-excess,
.rank-rows .rank-card .rank-meta-excess { grid-column:auto !important; min-height:54px !important; }
#app-page-content .rank-rows .rank-card .rank-meta-excess .rank-meta-value,
.rank-rows .rank-card .rank-meta-excess .rank-meta-value { overflow-wrap:normal !important; }
#app-page-content .rank-rows .rank-card .rank-row-main,
.rank-rows .rank-card .rank-row-main {
  grid-template-columns:minmax(0,1fr) max-content !important;
  grid-template-areas:"primary returns" "movement movement" !important;
  column-gap:8px !important; row-gap:7px !important; min-width:0 !important;
}
#app-page-content .rank-rows .rank-card .rank-primary-line,
.rank-rows .rank-card .rank-primary-line {
  min-width:0 !important; grid-template-columns:34px minmax(0,1fr) !important; gap:8px !important;
}
#app-page-content .rank-rows .rank-card .name,
.rank-rows .rank-card .name {
  min-width:0 !important; max-width:100% !important; white-space:normal !important;
  overflow:visible !important; text-overflow:clip !important; overflow-wrap:anywhere !important;
  line-height:1.35 !important; font-size:clamp(14px,3.8vw,17px) !important;
}
#app-page-content .rank-rows .rank-card .rank-return,
.rank-rows .rank-card .rank-return {
  max-width:100% !important; white-space:nowrap !important; font-size:clamp(15px,4vw,19px) !important;
  font-variant-numeric:tabular-nums !important; align-self:start !important;
}
#app-page-content .rank-rows .rank-card .rank-movement,
.rank-rows .rank-card .rank-movement {
  margin-left:42px !important; min-width:0 !important; white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .rank-detail,
#app-page-content .rank-rows .rank-card .rank-private,
.rank-rows .rank-card .rank-detail,
.rank-rows .rank-card .rank-private {
  margin-left:0 !important; min-width:0 !important; max-width:100% !important; width:100% !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail > summary,
.rank-rows .rank-card > .rank-detail > summary {
  display:flex !important; align-items:center !important; justify-content:space-between !important;
  gap:10px !important; width:100% !important; box-sizing:border-box !important;
  margin-left:0 !important; white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .rank-honour,
.rank-rows .rank-card .rank-honour {
  display:flex !important; align-items:center !important; gap:10px !important;
  padding:10px !important; width:100% !important; box-sizing:border-box !important; min-width:0 !important;
}
#app-page-content .rank-rows .rank-card .rank-honour-icon,
.rank-rows .rank-card .rank-honour-icon {
  flex:0 0 42px !important; width:42px !important; height:42px !important;
}
@media (min-width:1100px) {
  #app-page-content .rank-rows .rank-card .rank-meta,
  .rank-rows .rank-card .rank-meta { grid-template-columns:repeat(3,minmax(0,1fr)) !important; }
  #app-page-content .rank-rows .rank-card .rank-meta-excess,
  .rank-rows .rank-card .rank-meta-excess { grid-column:auto !important; }
}


/* V263: rebuild leaderboard detail panels on narrow screens.
   Keep the ranking numbers/logic untouched. The prior global .rank-detail-body grid
   leaked into bot-only details, pushing content sideways and clipping long rules. */
#app-page-content .rank-rows .rank-card,
.rank-rows .rank-card {
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail,
#app-page-content .rank-rows .rank-card > .rank-private,
.rank-rows .rank-card > .rank-detail,
.rank-rows .rank-card > .rank-private {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:12px 0 0 !important;
  padding:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail > summary,
.rank-rows .rank-card > .rank-detail > summary {
  display:flex !important;
  align-items:center !important;
  justify-content:space-between !important;
  gap:10px !important;
  width:100% !important;
  min-width:0 !important;
  margin:0 !important;
  padding:12px 0 !important;
  box-sizing:border-box !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  border-top:1px solid #E5EAF0 !important;
  border-radius:0 !important;
  background:transparent !important;
  text-align:left !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body,
.rank-rows .rank-card > .rank-detail > .rank-detail-body {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  align-items:start !important;
  gap:12px !important;
  position:static !important;
  inset:auto !important;
  transform:none !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body > .rank-detail-item,
.rank-rows .rank-card > .rank-detail > .rank-detail-body > .rank-detail-item {
  display:flex !important;
  flex-direction:column !important;
  align-items:flex-start !important;
  justify-content:flex-start !important;
  gap:4px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:0 !important;
  padding:8px 0 10px !important;
  box-sizing:border-box !important;
  border:0 !important;
  border-bottom:1px solid #E7ECF0 !important;
  border-radius:0 !important;
  background:transparent !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
}
/* Bot portfolio/history panels use normal document flow, never the generic two-column grid. */
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list > .rank-detail-body,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list > .rank-detail-body,
.rank-rows .rank-card > .rank-detail.bot-hold-list > .rank-detail-body,
.rank-rows .rank-card > .rank-detail.bot-history-list > .rank-detail-body {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  box-sizing:border-box !important;
  overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card,
.rank-rows .rank-card .bot-virtual-card {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  gap:10px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:0 0 12px !important;
  padding:12px !important;
  box-sizing:border-box !important;
  border:1px solid #DCE6ED !important;
  border-radius:12px !important;
  background:#F5F8FA !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card > div,
.rank-rows .rank-card .bot-virtual-card > div {
  min-width:0 !important;
  overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card small,
.rank-rows .rank-card .bot-virtual-card small {
  font-size:11px !important;
  line-height:1.4 !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card b,
.rank-rows .rank-card .bot-virtual-card b {
  font-size:clamp(14px,3.7vw,17px) !important;
  line-height:1.4 !important;
  overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-rule,
.rank-rows .rank-card .bot-rule {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:10px 0 !important;
  padding:12px !important;
  box-sizing:border-box !important;
  border-radius:10px !important;
  font-size:12px !important;
  line-height:1.65 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-hold,
.rank-rows .rank-card .bot-hold {
  display:grid !important;
  grid-template-columns:minmax(0,1fr) 48px 58px !important;
  gap:5px 8px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-name,
.rank-rows .rank-card .bot-hold-name,
#app-page-content .rank-rows .rank-card .bot-hold-meta,
.rank-rows .rank-card .bot-hold-meta {
  min-width:0 !important;
  overflow-wrap:anywhere !important;
  white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-meta,
.rank-rows .rank-card .bot-hold-meta { grid-column:1/-1 !important; }
#app-page-content .rank-rows .rank-card .bot-hold-bar,
.rank-rows .rank-card .bot-hold-bar { grid-column:1/-1 !important; width:100% !important; box-sizing:border-box !important; }
#app-page-content .rank-rows .rank-card .bot-history-timeline,
.rank-rows .rank-card .bot-history-timeline,
#app-page-content .rank-rows .rank-card .bot-history-all-body,
.rank-rows .rank-card .bot-history-all-body {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  box-sizing:border-box !important;
}
@media (max-width:420px) {
  #app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body,
  .rank-rows .rank-card > .rank-detail > .rank-detail-body {
    grid-template-columns:repeat(2,minmax(0,1fr)) !important;
    gap:10px !important;
  }
  #app-page-content .rank-rows .rank-card .bot-virtual-card,
  .rank-rows .rank-card .bot-virtual-card { grid-template-columns:1fr !important; }
  #app-page-content .rank-rows .rank-card .rank-meta,
  .rank-rows .rank-card .rank-meta {
    margin-left:42px !important;
    width:calc(100% - 42px) !important;
    grid-template-columns:repeat(2,minmax(0,1fr)) !important;
    gap:8px !important;
  }
}


/* V264: prevent ranking detail horizontal overflow.
   Fixes two causes seen on iOS: nested history spans inheriting nowrap from the
   legacy .rank-detail-body rule, and expanded bot-history summaries inheriting
   the old 47px left margin. Layout is container-driven rather than relying only
   on viewport media queries (some in-app browsers report a wider layout viewport). */
#app-page-content,
#app-page-content .rank-rows,
#app-page-content .rank-rows .rank-card,
#app-page-content .rank-rows .rank-card > .rank-detail,
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body {
  min-width:0 !important;
  max-width:100% !important;
  box-sizing:border-box !important;
}
#app-page-content { overflow-x:clip !important; }
#app-page-content .rank-rows { width:100% !important; overflow-x:clip !important; }
#app-page-content .rank-rows .rank-card { overflow-x:clip !important; }

/* Public holding details: columns respond to the card's usable width, not device DPI. */
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
  display:grid !important;
  grid-template-columns:repeat(auto-fit, minmax(min(100%, 250px), 1fr)) !important;
  gap:8px 14px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  overflow:visible !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item {
  display:flex !important;
  flex-direction:column !important;
  align-items:flex-start !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  box-sizing:border-box !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
}
#app-page-content .rank-rows .rank-card .rank-detail-item em,
#app-page-content .rank-rows .rank-card .rank-detail-value,
#app-page-content .rank-rows .rank-card .rank-detail-return,
#app-page-content .rank-rows .rank-card .rank-holding-weight,
#app-page-content .rank-rows .rank-card .rank-detail-item b,
#app-page-content .rank-rows .rank-card .rank-detail-item strong {
  min-width:0 !important;
  max-width:100% !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  box-sizing:border-box !important;
}

/* Bot holdings and history panels must stay inside the rank card. */
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:10px 0 0 !important;
  padding:0 !important;
  box-sizing:border-box !important;
  overflow:clip !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list > .rank-detail-body,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list > .rank-detail-body {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  box-sizing:border-box !important;
  overflow:clip !important;
}
#app-page-content .rank-rows .rank-card .bot-hold,
#app-page-content .rank-rows .rank-card .bot-cash-row {
  display:grid !important;
  grid-template-columns:minmax(0,1fr) 48px 58px !important;
  gap:5px 7px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-name,
#app-page-content .rank-rows .rank-card .bot-hold-name small,
#app-page-content .rank-rows .rank-card .bot-hold-meta,
#app-page-content .rank-rows .rank-card .bot-cash-name,
#app-page-content .rank-rows .rank-card .bot-cash-name small,
#app-page-content .rank-rows .rank-card .bot-cash-note {
  min-width:0 !important;
  max-width:100% !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  box-sizing:border-box !important;
}

/* Repair nested history content: especially .bot-history-reason-buy, which used
   to inherit white-space:nowrap from the old generic rank-detail span rule. */
#app-page-content .rank-rows .rank-card .bot-history-timeline {
  display:block !important;
  position:relative !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  box-sizing:border-box !important;
  overflow:visible !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline-item {
  display:grid !important;
  grid-template-columns:58px minmax(0,1fr) !important;
  column-gap:12px !important;
  align-items:start !important;
  position:relative !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  box-sizing:border-box !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline:before { left:62px !important; }
#app-page-content .rank-rows .rank-card .bot-history-dot { left:58px !important; }
#app-page-content .rank-rows .rank-card .bot-history-left {
  display:block !important;
  grid-column:1 !important;
  grid-row:1 !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  text-align:right !important;
  padding:1px 4px 0 0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-date,
#app-page-content .rank-rows .rank-card .bot-history-pnl,
#app-page-content .rank-rows .rank-card .bot-history-left small {
  display:inline-block !important;
  white-space:normal !important;
  max-width:100% !important;
  overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-history-content {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  padding:0 0 1px 12px !important;
  margin:0 !important;
  box-sizing:border-box !important;
  overflow:clip !important;
}
#app-page-content .rank-rows .rank-card .bot-history-row {
  display:flex !important;
  flex-direction:column !important;
  align-items:flex-start !important;
  gap:3px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-main {
  display:flex !important;
  flex-wrap:wrap !important;
  align-items:baseline !important;
  gap:4px 6px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-price,
#app-page-content .rank-rows .rank-card .bot-history-hold,
#app-page-content .rank-rows .rank-card .bot-history-reason {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-main b,
#app-page-content .rank-rows .rank-card .bot-history-main small {
  display:inline-block !important;
  max-width:100% !important;
  min-width:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:break-word !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-reason-buy,
#app-page-content .rank-rows .rank-card .bot-history-reason span {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:break-word !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-reason {
  padding:5px 7px !important;
  margin:3px 0 0 !important;
  line-height:1.45 !important;
}
#app-page-content .rank-rows .rank-card .bot-history-all {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-all > summary {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:10px 8px !important;
  box-sizing:border-box !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
  text-align:left !important;
}
#app-page-content .rank-rows .rank-card .bot-history-all-body {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:6px 0 0 !important;
  padding:0 !important;
  box-sizing:border-box !important;
  overflow:clip !important;
}


/* V266: final phone layout override. This must ship with the page template; old cached HTML can still show the earlier two-column layout. */
/* V265: hard mobile containment fix. Previous rules still allowed two-column
   holding summaries at phone width, so long labels were clipped at card edge. */
#app-page-content .rank-rows,
#app-page-content .rank-rows .rank-card,
#app-page-content .rank-rows .rank-card * {
  min-width:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card {
  width:100% !important;
  max-width:100% !important;
  overflow-x:hidden !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail,
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
  grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr)) !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item,
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item em,
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item b,
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item strong {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold,
#app-page-content .rank-rows .rank-card .bot-cash-row {
  grid-template-columns:minmax(0,1fr) 48px 58px !important;
  gap:5px 6px !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-name,
#app-page-content .rank-rows .rank-card .bot-hold-meta,
#app-page-content .rank-rows .rank-card .bot-cash-name,
#app-page-content .rank-rows .rank-card .bot-cash-note {
  overflow-wrap:anywhere !important;
  word-break:normal !important;
  white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline,
#app-page-content .rank-rows .rank-card .bot-history-all-body {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline-item {
  grid-template-columns:48px minmax(0,1fr) !important;
  column-gap:6px !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline:before { left:49px !important; }
#app-page-content .rank-rows .rank-card .bot-history-dot { left:45px !important; }
#app-page-content .rank-rows .rank-card .bot-history-content {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  padding:0 0 1px 7px !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .bot-history-all > summary {
  width:100% !important;
  max-width:100% !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
}
@media (max-width:700px) {
  #app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
    grid-template-columns:minmax(0,1fr) !important;
  }
  #app-page-content .rank-rows .rank-card .bot-virtual-card {
    grid-template-columns:minmax(0,1fr) !important;
  }
  #app-page-content .rank-rows .rank-card .bot-hold,
  #app-page-content .rank-rows .rank-card .bot-cash-row {
    grid-template-columns:minmax(0,1fr) 44px 54px !important;
    gap:4px 5px !important;
  }
  #app-page-content .rank-rows .rank-card .bot-history-timeline-item {
    grid-template-columns:44px minmax(0,1fr) !important;
    column-gap:5px !important;
  }
  #app-page-content .rank-rows .rank-card .bot-history-timeline:before { left:45px !important; }
  #app-page-content .rank-rows .rank-card .bot-history-dot { left:41px !important; }
  #app-page-content .rank-rows .rank-card .bot-history-left { padding-right:2px !important; }
  #app-page-content .rank-rows .rank-card .bot-history-content { padding-left:6px !important; }
}

/* V267: final fix based on real iPhone screenshots. Earlier rules depended on
   viewport media queries and retained fixed-width robot table columns. Keep all
   leaderboard content inside its available width, regardless of webview DPI. */
#app-page-content,
#app-page-content .rank-rows,
#app-page-content [data-board-panel],
#app-page-content .rank-rows .rank-card,
#app-page-content .rank-rows .rank-card > .rank-detail,
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows { display:block !important; overflow-x:clip !important; }
#app-page-content .rank-rows .rank-card { overflow:hidden !important; }
#app-page-content .rank-rows .rank-card.rank-champion,
#app-page-content .rank-rows .rank-card.rank-silver,
#app-page-content .rank-rows .rank-card.rank-bronze {
  margin-left:0 !important;
  margin-right:0 !important;
  width:100% !important;
  max-width:100% !important;
}

/* Ordinary public holding details: retain two equal, full-width columns. */
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  gap:8px !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item {
  width:100% !important;
  min-width:0 !important;
  max-width:100% !important;
  overflow:hidden !important;
  overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .rank-detail-item,
#app-page-content .rank-rows .rank-card .rank-detail-item em,
#app-page-content .rank-rows .rank-card .rank-detail-item b,
#app-page-content .rank-rows .rank-card .rank-detail-item strong {
  min-width:0 !important;
  max-width:100% !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
  box-sizing:border-box !important;
}

/* Robot snapshot: stack virtual-account metrics; never squeeze into 3 columns. */
#app-page-content .rank-rows .rank-card .bot-virtual-card {
  display:grid !important;
  grid-template-columns:minmax(0,1fr) !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 12px !important;
  padding:12px !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card > div,
#app-page-content .rank-rows .rank-card .bot-virtual-card small,
#app-page-content .rank-rows .rank-card .bot-virtual-card b {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
}

/* Bot holdings use a two-column row card, not three fixed table columns.
   The weight and return remain visible even when the webview is very narrow. */
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:10px 0 0 !important;
  padding:0 !important;
  overflow:hidden !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list > .rank-detail-body,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list > .rank-detail-body {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  overflow:hidden !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-head { display:none !important; }
#app-page-content .rank-rows .rank-card .bot-hold {
  display:grid !important;
  grid-template-columns:minmax(0,1fr) minmax(0,auto) !important;
  grid-template-rows:auto auto auto auto !important;
  gap:3px 10px !important;
  align-items:start !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:0 !important;
  padding:10px 0 !important;
  overflow:hidden !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-name {
  grid-column:1 !important; grid-row:1 !important;
  display:block !important; width:100% !important; min-width:0 !important; max-width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important; word-break:normal !important;
  font-size:13px !important; line-height:1.4 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-name small {
  display:block !important; margin:2px 0 0 !important; width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-wt {
  grid-column:1 !important; grid-row:2 !important; text-align:left !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
  color:#66788B !important; font-size:11px !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-wt:before {
  content:'權重 ' !important; color:#8E959D !important; font-weight:650 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-pct {
  grid-column:2 !important; grid-row:1 / span 2 !important; align-self:center !important;
  justify-self:end !important; max-width:100% !important; min-width:0 !important;
  white-space:nowrap !important; text-align:right !important; font-size:14px !important;
  line-height:1.3 !important; font-weight:850 !important; font-variant-numeric:tabular-nums !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-bar {
  grid-column:1 / -1 !important; grid-row:3 !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  height:5px !important; margin:3px 0 0 !important; box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-meta {
  grid-column:1 / -1 !important; grid-row:4 !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  white-space:normal !important; overflow-wrap:anywhere !important; word-break:normal !important;
  font-size:10.5px !important; line-height:1.4 !important;
}
#app-page-content .rank-rows .rank-card .bot-cash-row {
  display:grid !important; grid-template-columns:minmax(0,1fr) auto !important;
  gap:5px 10px !important; align-items:start !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  overflow:hidden !important; box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-cash-name { grid-column:1 !important; min-width:0 !important; white-space:normal !important; }
#app-page-content .rank-rows .rank-card .bot-cash-wt { grid-column:2 !important; white-space:nowrap !important; }
#app-page-content .rank-rows .rank-card .bot-cash-note {
  grid-column:1 / -1 !important; text-align:left !important; white-space:normal !important;
  width:100% !important; max-width:100% !important; overflow-wrap:anywhere !important;
}

/* Bot history timeline: a narrow date rail plus one fluid content column. */
#app-page-content .rank-rows .rank-card .bot-history-timeline,
#app-page-content .rank-rows .rank-card .bot-history-all,
#app-page-content .rank-rows .rank-card .bot-history-all-body {
  display:block !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  margin-left:0 !important; padding-left:0 !important; padding-right:0 !important;
  overflow:hidden !important; box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline-item {
  display:grid !important;
  grid-template-columns:42px minmax(0,1fr) !important;
  column-gap:7px !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  margin:0 !important; padding:0 0 12px !important;
  overflow:hidden !important; box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline:before { left:43px !important; }
#app-page-content .rank-rows .rank-card .bot-history-dot { left:39px !important; }
#app-page-content .rank-rows .rank-card .bot-history-left {
  grid-column:1 !important; width:100% !important; max-width:100% !important; min-width:0 !important;
  text-align:right !important; padding:1px 2px 0 0 !important; box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-content {
  grid-column:2 !important; width:100% !important; max-width:100% !important; min-width:0 !important;
  padding:0 0 1px 7px !important; margin:0 !important; overflow:hidden !important; box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-date,
#app-page-content .rank-rows .rank-card .bot-history-pnl,
#app-page-content .rank-rows .rank-card .bot-history-left small {
  max-width:100% !important; white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-history-main,
#app-page-content .rank-rows .rank-card .bot-history-row,
#app-page-content .rank-rows .rank-card .bot-history-price,
#app-page-content .rank-rows .rank-card .bot-history-hold,
#app-page-content .rank-rows .rank-card .bot-history-reason,
#app-page-content .rank-rows .rank-card .bot-history-reason-buy,
#app-page-content .rank-rows .rank-card .bot-history-reason span {
  width:100% !important; max-width:100% !important; min-width:0 !important;
  white-space:normal !important; overflow-wrap:anywhere !important; word-break:normal !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-history-all > summary {
  display:block !important; width:100% !important; max-width:100% !important; min-width:0 !important;
  margin:8px 0 0 !important; padding:10px 8px !important;
  white-space:normal !important; overflow-wrap:anywhere !important; box-sizing:border-box !important;
}

/* V269: real fix for the layout shown in the latest iPhone screenshots.
   The rank card is a grid; direct <details> children were auto-placed in a
   later grid column, leaving a large empty left gutter and clipping the right.
   Force all detail panels to span the full card and reset inherited offsets. */
#app-page-content .rank-rows .rank-card > .rank-detail,
#app-page-content .rank-rows .rank-card > .rank-private,
#app-page-content .rank-rows .rank-card > details.rank-detail,
#app-page-content .rank-rows .rank-card > details.bot-history-all,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list {
  grid-column:1 / -1 !important;
  justify-self:stretch !important;
  align-self:stretch !important;
  display:block !important;
  float:none !important;
  position:relative !important;
  left:auto !important; right:auto !important;
  inset:auto !important;
  transform:none !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin-left:0 !important;
  margin-right:0 !important;
  padding-left:0 !important;
  padding-right:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail > summary,
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body,
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body > span,
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body > .rank-detail-item {
  grid-column:1 / -1 !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin-left:0 !important;
  margin-right:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  gap:10px !important;
  padding:0 !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > .rank-detail-item {
  display:flex !important;
  flex-direction:column !important;
  align-items:flex-start !important;
  justify-content:flex-start !important;
  gap:4px !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
  white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card {
  grid-template-columns:minmax(0,1fr) !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  margin-left:0 !important; margin-right:0 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-list > summary,
#app-page-content .rank-rows .rank-card .bot-history-list > summary,
#app-page-content .rank-rows .rank-card .bot-history-all > summary {
  display:block !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  margin:0 !important; padding:12px 8px !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
  box-sizing:border-box !important;
}
@media (max-width:700px) {
  #app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
    grid-template-columns:minmax(0,1fr) !important;
  }
}

/* V270 ROOT FIX: real leaderboard stylesheet (not screener/positions CSS).
   The previous layout kept two separate 47px indents: one on .rank-detail and
   another on .rank-detail-body. On mobile webviews those nested indents made
   the second detail column extend past the card and get clipped by overflow:hidden.
   Reset the full path from the rank card down; normal player details stay two columns,
   robot detail bodies stay normal document flow, and robot virtual cards stack. */
#app-page-content .rank-rows .rank-card > .rank-detail,
#app-page-content .rank-rows .rank-card > .rank-private,
body #app-page-content .rank-rows .rank-card > .rank-detail,
body #app-page-content .rank-rows .rank-card > .rank-private {
  display:block !important;
  float:none !important;
  clear:both !important;
  position:relative !important;
  inset:auto !important;
  margin:12px 0 0 !important;
  padding:0 !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  transform:none !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body,
body #app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  gap:8px !important;
  float:none !important;
  clear:both !important;
  position:static !important;
  inset:auto !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  transform:none !important;
  overflow:visible !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body > span,
body #app-page-content .rank-rows .rank-card > .rank-detail > .rank-detail-body > span {
  display:flex !important;
  flex-direction:column !important;
  align-items:flex-start !important;
  width:auto !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:0 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
  box-sizing:border-box !important;
}
/* Bot-specific details are document flow; never inherit the player-detail grid. */
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-all,
body #app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list,
body #app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list,
body #app-page-content .rank-rows .rank-card > .rank-detail.bot-history-all {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:12px 0 0 !important;
  padding:0 !important;
  overflow:visible !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list > .rank-detail-body,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list > .rank-detail-body,
#app-page-content .rank-rows .rank-card > .rank-detail.bot-history-all > .rank-detail-body,
body #app-page-content .rank-rows .rank-card > .rank-detail.bot-hold-list > .rank-detail-body,
body #app-page-content .rank-rows .rank-card > .rank-detail.bot-history-list > .rank-detail-body,
body #app-page-content .rank-rows .rank-card > .rank-detail.bot-history-all > .rank-detail-body {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 0 !important;
  padding:0 !important;
  overflow:visible !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-virtual-card,
body #app-page-content .rank-rows .rank-card .bot-virtual-card {
  display:grid !important;
  grid-template-columns:minmax(0,1fr) !important;
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:8px 0 12px !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .bot-hold,
#app-page-content .rank-rows .rank-card .bot-cash-row,
#app-page-content .rank-rows .rank-card .bot-history-timeline-item,
#app-page-content .rank-rows .rank-card .bot-history-content,
#app-page-content .rank-rows .rank-card .bot-history-main,
#app-page-content .rank-rows .rank-card .bot-history-row,
body #app-page-content .rank-rows .rank-card .bot-hold,
body #app-page-content .rank-rows .rank-card .bot-cash-row,
body #app-page-content .rank-rows .rank-card .bot-history-timeline-item,
body #app-page-content .rank-rows .rank-card .bot-history-content,
body #app-page-content .rank-rows .rank-card .bot-history-main,
body #app-page-content .rank-rows .rank-card .bot-history-row {
  min-width:0 !important;
  max-width:100% !important;
  box-sizing:border-box !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
}
@media (max-width:700px) {
  #app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body,
  body #app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {
    grid-template-columns:repeat(2,minmax(0,1fr)) !important;
    margin-left:0 !important;
    margin-right:0 !important;
  }
  #app-page-content .rank-rows .rank-card .bot-virtual-card,
  body #app-page-content .rank-rows .rank-card .bot-virtual-card {
    grid-template-columns:minmax(0,1fr) !important;
  }
}

/* Season metadata must wrap, and the label itself includes both full dates. */
#app-page-content .rank-situation-item,
#app-page-content .rank-situation-item .rank-situation-sub {
  min-width:0 !important; max-width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important; word-break:normal !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-situation-item .rank-situation-sub {
  line-height:1.45 !important;
}

/* V271: polished, non-tile leaderboard metrics and readable bot history. */
#app-page-content .rank-rows .rank-card .rank-meta,
body #app-page-content .rank-rows .rank-card .rank-meta {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  gap:0 16px !important;
  align-items:start !important;
  margin:12px 0 0 42px !important;
  padding:0 !important;
  width:auto !important;
  min-width:0 !important;
  background:transparent !important;
  border:0 !important;
  border-radius:0 !important;
  box-sizing:border-box !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-item,
body #app-page-content .rank-rows .rank-card .rank-meta-item {
  display:flex !important;
  flex-direction:column !important;
  align-items:flex-start !important;
  justify-content:flex-start !important;
  gap:3px !important;
  min-width:0 !important;
  max-width:100% !important;
  min-height:0 !important;
  margin:0 !important;
  padding:9px 2px 10px !important;
  border:0 !important;
  border-bottom:1px solid #E7EDF2 !important;
  border-radius:0 !important;
  background:transparent !important;
  box-shadow:none !important;
  color:#26394A !important;
  box-sizing:border-box !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-item > em,
body #app-page-content .rank-rows .rank-card .rank-meta-item > em {
  display:block !important;
  margin:0 !important;
  padding:0 !important;
  color:#7A8998 !important;
  font-size:11px !important;
  line-height:1.3 !important;
  font-style:normal !important;
  font-weight:700 !important;
  white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-value,
body #app-page-content .rank-rows .rank-card .rank-meta-value {
  display:block !important;
  width:auto !important;
  max-width:100% !important;
  min-width:0 !important;
  margin:0 !important;
  padding:0 !important;
  border:0 !important;
  border-radius:0 !important;
  background:transparent !important;
  box-shadow:none !important;
  color:#26394A !important;
  font-size:14px !important;
  line-height:1.4 !important;
  font-weight:850 !important;
  text-align:left !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  font-variant-numeric:tabular-nums !important;
}
#app-page-content .rank-rows .rank-card .rank-meta-excess {
  grid-column:1 / -1 !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline-item,
body #app-page-content .rank-rows .rank-card .bot-history-timeline-item {
  grid-template-columns:64px minmax(0,1fr) !important;
  column-gap:8px !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline:before,
body #app-page-content .rank-rows .rank-card .bot-history-timeline:before {
  left:59px !important;
}
#app-page-content .rank-rows .rank-card .bot-history-dot,
body #app-page-content .rank-rows .rank-card .bot-history-dot {
  left:55px !important;
}
#app-page-content .rank-rows .rank-card .bot-history-left,
body #app-page-content .rank-rows .rank-card .bot-history-left {
  width:64px !important;
  max-width:64px !important;
  min-width:64px !important;
  padding:1px 3px 0 0 !important;
  text-align:right !important;
  overflow:visible !important;
}
#app-page-content .rank-rows .rank-card .bot-history-date,
body #app-page-content .rank-rows .rank-card .bot-history-date {
  display:block !important;
  font-size:9px !important;
  line-height:1.2 !important;
  white-space:normal !important;
  overflow-wrap:normal !important;
  word-break:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-history-pnl,
body #app-page-content .rank-rows .rank-card .bot-history-pnl {
  display:block !important;
  width:max-content !important;
  max-width:100% !important;
  margin-left:auto !important;
  font-size:12.5px !important;
  line-height:1.15 !important;
  letter-spacing:-.035em !important;
  white-space:nowrap !important;
  overflow-wrap:normal !important;
  word-break:keep-all !important;
}
/* V272: Taiwan stock convention must win over older card/theme rules.
   Class is derived from the numeric return: positive=red, negative=green, zero=neutral. */
#app-page-content .rank-rows .rank-card .rank-return.up,
body #app-page-content .rank-rows .rank-card .rank-return.up,
#app-page-content .rank-rows .rank-card.rank-silver .rank-return.up,
#app-page-content .rank-rows .rank-card.rank-bronze .rank-return.up,
#app-page-content .rank-rows .rank-card.rank-champion .rank-return.up {
  color:#B42318 !important;
  background:#FEE4E2 !important;
  border:1px solid #F1A6A0 !important;
}
#app-page-content .rank-rows .rank-card .rank-return.down,
body #app-page-content .rank-rows .rank-card .rank-return.down,
#app-page-content .rank-rows .rank-card.rank-silver .rank-return.down,
#app-page-content .rank-rows .rank-card.rank-bronze .rank-return.down,
#app-page-content .rank-rows .rank-card.rank-champion .rank-return.down {
  color:#067647 !important;
  background:#D1FADF !important;
  border:1px solid #6CE9A6 !important;
}
#app-page-content .rank-rows .rank-card .rank-return.flat,
body #app-page-content .rank-rows .rank-card .rank-return.flat,
#app-page-content .rank-rows .rank-card.rank-silver .rank-return.flat,
#app-page-content .rank-rows .rank-card.rank-bronze .rank-return.flat,
#app-page-content .rank-rows .rank-card.rank-champion .rank-return.flat {
  color:#344054 !important;
  background:#F2F4F7 !important;
  border:1px solid #D0D5DD !important;
}
#app-page-content .rank-rows .rank-card .bot-history-left small,
body #app-page-content .rank-rows .rank-card .bot-history-left small {
  display:block !important;
  font-size:8px !important;
  line-height:1.2 !important;
  white-space:normal !important;
  overflow-wrap:normal !important;
}
@media (max-width:420px) {
  #app-page-content .rank-rows .rank-card .rank-meta,
  body #app-page-content .rank-rows .rank-card .rank-meta {
    grid-template-columns:repeat(2,minmax(0,1fr)) !important;
    gap:0 12px !important;
    margin-left:0 !important;
  }
  #app-page-content .rank-rows .rank-card .bot-history-timeline-item,
  body #app-page-content .rank-rows .rank-card .bot-history-timeline-item {
    grid-template-columns:60px minmax(0,1fr) !important;
    column-gap:7px !important;
  }
  #app-page-content .rank-rows .rank-card .bot-history-left,
  body #app-page-content .rank-rows .rank-card .bot-history-left {
    width:60px !important;
    max-width:60px !important;
    min-width:60px !important;
  }
  #app-page-content .rank-rows .rank-card .bot-history-timeline:before,
  body #app-page-content .rank-rows .rank-card .bot-history-timeline:before {
    left:56px !important;
  }
  #app-page-content .rank-rows .rank-card .bot-history-dot,
  body #app-page-content .rank-rows .rank-card .bot-history-dot {
    left:52px !important;
  }
}

/* V276: date range on its own line; keep buy/sell prices together.
   Presentation only — no history data, sorting, or expand/collapse behavior changed. */
#app-page-content .rank-rows .rank-card .bot-history-price-dates,
body #app-page-content .rank-rows .rank-card .bot-history-price-dates {
  display:block !important;
  width:100% !important;
  max-width:100% !important;
  line-height:1.3 !important;
  white-space:normal !important;
  overflow-wrap:normal !important;
  word-break:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-history-price-values,
body #app-page-content .rank-rows .rank-card .bot-history-price-values {
  display:inline-block !important;
  width:auto !important;
  max-width:100% !important;
  margin-top:1px !important;
  white-space:nowrap !important;
  overflow-wrap:normal !important;
  word-break:keep-all !important;
  font-variant-numeric:tabular-nums !important;
  letter-spacing:-.015em !important;
}
@media (max-width:360px) {
  #app-page-content .rank-rows .rank-card .bot-history-price-values,
  body #app-page-content .rank-rows .rank-card .bot-history-price-values {
    font-size:10px !important;
    letter-spacing:-.04em !important;
  }
}

</style>"""

    settings_title = "修改排行榜設定" if me else "加入排行榜"
    settings_note = ("修改暱稱、持股公開範圍或退出排行榜"
                     if me else "從今天開始累積你的排名與報酬")
    if me:
        settings_html = f'''<section class="leaderboard-settings">
  <details class="disclosure"><summary>{settings_title}　<span class="sub">{settings_note}</span></summary>
    {panel}
  </details>
</section>'''
        join_top_html = ""
    else:
        settings_html = ""
        join_top_html = f'''<section class="leaderboard-settings join-top">
  <div class="section-head"><h2>加入排行榜</h2>
    <span class="section-note">隨時可以加入</span></div>
  <div class="callout" style="margin-bottom:12px">
    取個暱稱就能加入，<b>不需要先有持股</b>。<br>
    <span style="font-size:12.5px;color:var(--ink-faint)">
    加入後會先進「排隊觀察中」，等每日紀錄累積到
    {LEADERBOARD_MIN_SNAPSHOTS} 筆才納入正式名次——
    資料點太少算出來的報酬不可信，但你從加入當天就看得到自己在名單裡。</span>
  </div>
  {panel}
</section>'''

    cheer_html = (
        f'<div id="lb-cheer" hidden data-kind="{cheer[0]}" data-name="{safe_html_text(cheer[1])}" '
        f'data-need="{LEADERBOARD_MIN_SNAPSHOTS}"></div>'
        '<link rel="stylesheet" href="/static/leaderboard-cheer.css?v=1">'
        '<script defer src="/static/leaderboard-cheer.js?v=1"></script>') if cheer else ''

    body = f"""
{f'<div class="msg">{msg}</div>' if msg else ''}
{cheer_html}
<link rel="stylesheet" href="/static/leaderboard.css?v=8">
<link rel="stylesheet" href="/static/medal-names.css?v=1">
<div id="leaderboard-page">
<header class="lb-controls">
  {tabs}
  <div class="lb-source"><span>資料日 <b>{html.escape(leaderboard_data_date)}</b></span><span>{leaderboard_source}</span></div>
</header>
<details class="lb-personal">
  <summary>我的排名 <span class="lb-chevron" aria-hidden="true"></span></summary>
  {my_rank_html}
</details>
<section class="lb-section" aria-labelledby="lb-standings-title">
<h2 id="lb-standings-title">榜單名次</h2>
<div class="rank-list-caption" data-board-caption="short"
     style="{'' if is_short else 'display:none'}">
  <span>{len(boards["short"])} 位顯示中・依報酬排序</span></div>
<div class="rank-list-caption" data-board-caption="long"
     style="{'' if active_board == 'long' else 'display:none'}">
  <span>{len(boards["long"])} 位顯示中・依加入後可核對報酬排序</span></div>
<div class="rank-list-caption" data-board-caption="season"
     style="{'' if active_board == 'season' else 'display:none'}">
  <span>{len(boards["season"])} 位顯示中・依本季報酬排序</span></div>
<div data-board-panel="short" style="{' ' if active_board == 'short' else 'display:none'}">{board_html["short"]}</div>
<div data-board-panel="long" style="{' ' if active_board == 'long' else 'display:none'}">{board_html["long"]}</div>
<div data-board-panel="season" style="{' ' if active_board == 'season' else 'display:none'}">{board_html["season"]}</div>
<div class="rank-list-caption" data-board-caption="month" style="{'' if active_board == 'month' else 'display:none'}">
  <span>{len(boards["month"])} 位顯示中・依本月報酬排序</span></div>
<div data-board-panel="month" style="{' ' if active_board == 'month' else 'display:none'}">{board_html["month"]}</div>
</section>
<section class="lb-section" aria-labelledby="lb-trend-title">
<h2 id="lb-trend-title">走勢比較</h2>
{"".join(chart_panels)}
</section>
{settlement_html}
{waiting_html}
{join_top_html}
{settings_html}
{leaderboard_guide_html}

<dialog class="lb-sheet" aria-labelledby="lb-sheet-title">
  <header class="lb-sheet-header">
    <div><span class="lb-muted" data-lb-context></span><h2 id="lb-sheet-title"></h2></div>
    <form method="dialog"><button type="submit" autofocus aria-label="關閉明細">完成</button></form>
  </header>
  <nav class="lb-sheet-jumps" aria-label="機器人明細" hidden>
    <button type="button" data-lb-jump=".lb-detail-overview">概況</button>
    <button type="button" data-lb-jump=".lb-holdings-section">持股</button>
    <button type="button" data-lb-jump=".lb-history">歷史</button>
  </nav>
  <div class="lb-sheet-body"></div>
</dialog>

<script>
(function () {{
  // 短線／長線／賽季切換：三榜的 HTML 都已經在頁面上，這裡只切換顯示，
  // 不重新請求。原本用 <a href> 會整頁重載，為了換個排序
  // 重跑一次完整計算，開一次要等好幾秒。
  var tabs = document.getElementById('rankTabs');
  if (!tabs) return;
  tabs.querySelectorAll('button[data-board]').forEach(function (button) {{
    button.setAttribute('aria-pressed', String(button.classList.contains('on')));
  }});
  tabs.addEventListener('click', function (e) {{
    var btn = e.target.closest('button[data-board]');
    if (!btn) return;
    var board = btn.getAttribute('data-board');
    Array.prototype.forEach.call(tabs.querySelectorAll('button'), function (b) {{
      b.classList.toggle('on', b === btn);
      b.setAttribute('aria-pressed', String(b === btn));
    }});
    ['panel', 'note', 'caption'].forEach(function (kind) {{
      Array.prototype.forEach.call(
        document.querySelectorAll('[data-board-' + kind + ']'), function (el) {{
          el.style.display =
            (el.getAttribute('data-board-' + kind) === board) ? '' : 'none';
        }});
    }});
    tabs.closest('#leaderboard-page').querySelectorAll('[data-rank-chart]').forEach(function (panel) {{
      panel.style.display = panel.dataset.rankChart === board ? '' : 'none';
    }});
    Array.prototype.forEach.call(document.querySelectorAll('[data-situation-panel]'), function (el) {{
      el.style.display = (el.getAttribute('data-situation-panel') === board) ? '' : 'none';
    }});
    var situationBadge = document.querySelector('[data-situation-badge]');
    if (situationBadge) {{
      var labels = {{short:'短線｜近 30 天', long:'長線｜加入後累計', season:'賽季｜本季', month:'月榜｜本月'}};
      situationBadge.textContent = labels[board] || '';
    }}
    // 網址同步更新，重新整理或分享連結時停在同一榜；
    // 用 replaceState 不留歷史紀錄，返回鍵才不會卡在切換上。
    try {{
      var u = new URL(window.location.href);
      u.searchParams.set('board', board);
      window.history.replaceState(window.history.state, '', u.toString());
    }} catch (ignore) {{}}
    tabs.dispatchEvent(new CustomEvent('leaderboard:period', {{bubbles:true}}));
  }});
}})();
</script>
<script src="/static/leaderboard.js?v=5"></script>

{history_assets}
<details class="disclosure leaderboard-method"><summary>這些數字怎麼來的</summary>
<div class="callout" style="margin-top:10px">
  <b>計算口徑與資料說明</b><br>
  <span style="font-size:12.5px;color:var(--ink-faint)">
  ・<b>短線榜</b>比近 30 天，所有人區間一致；<b>長線榜</b>比加入後的累計，
    加得早的人天然佔優，所以務必連天數一起看。兩榜是兩種不同的能力，
    不該塞進同一個排行。<br>
  ・以<b>股票部位收盤紀錄</b>估算時間加權報酬，扣除買入與賣出的資金移動。賣出使用扣費稅後的收入，現金餘額與股息未納入。<br>
  ・一律從<b>加入排行榜那天</b>起算。用歷史成本的話，
    輸入三年前買的股票就能直接屠榜。<br>
  ・<b>最大回檔</b>是報酬曲線從高點到低點的最大跌幅。只看報酬會獎勵冒險——
    重壓一檔賭對了就登頂，但那跟操作得好是兩件事。<br>
  ・個股與 ETF 都可納入持股市值與時間加權報酬；ETF 不套用個股營收、PE 或法人評分，避免兩種商品口徑混在一起。<br>
  ・<b>vs 大盤</b>是<b>超額報酬</b>——你的報酬減掉大盤同期報酬，
    括號裡是大盤自己的漲跌。例如「贏 7.2%（大盤 +5.2%）」代表
    你賺了 12.4%，其中 5.2% 是大盤帶上去的、7.2% 才是你自己做出來的。
    多頭時人人都賺，這個數字才看得出有沒有做對事情。<br>
  ・<b>持股資訊需本人勾選才會顯示</b>，預設不公開，而且只給最大持股、
    最佳持股與最大產業，不會有金額、股數或完整清單。<br>
  ・<b>數據由使用者自行輸入，未經驗證。</b>天數太少的會標「僅 N 天」——
    3 天賺 8% 跟 30 天賺 8% 的可信度完全不同。<br>
  ・排行榜是給自己一個參照，不是比賽。看別人的數字之前，
    先確認自己的操作有沒有理由。</span>
</div>
</details>
</div>"""
    body += """<style id="app-native-board-v1">
/* Make the leaderboard scan like one ranked list, while retaining all expanded detail. */
body #app-page-content .legend .leaderboard-chart-toggle{appearance:none!important;display:inline-flex!important;align-items:center!important;gap:5px!important;margin:0!important;padding:4px 6px!important;border:1px solid transparent!important;border-radius:8px!important;background:transparent!important;color:inherit!important;font:inherit!important;font-size:10px!important;line-height:1.3!important;cursor:pointer!important;-webkit-tap-highlight-color:transparent!important}
body #app-page-content .legend .leaderboard-chart-toggle[aria-pressed="false"]{opacity:.38!important;text-decoration:line-through!important}
body #app-page-content .legend .leaderboard-chart-toggle:focus-visible{outline:2px solid #2875A3!important;outline-offset:1px!important}
body #app-page-content .legend .leaderboard-chart-toggle i{width:8px!important;height:8px!important;border-radius:50%!important;flex:none!important}
body #app-page-content .leaderboard-chart-series{transition:opacity .12s cubic-bezier(.22,.8,.26,1)}
body #app-page-content .rank-rows{display:block!important;margin:9px 0 18px!important;padding:0 14px!important;border:1px solid #E3E8EC!important;border-radius:17px!important;background:#fff!important;box-shadow:0 3px 12px rgba(25,48,68,.035)!important;overflow:hidden!important}
body #app-page-content .rank-rows .rank-card,body #app-page-content .rank-rows .rank-card.rank-champion,body #app-page-content .rank-rows .rank-card.rank-silver,body #app-page-content .rank-rows .rank-card.rank-bronze{margin:0!important;padding:13px 1px!important;border:0!important;border-bottom:1px solid #E7EBEE!important;border-radius:0!important;background:transparent!important;box-shadow:none!important}
body #app-page-content .rank-rows .rank-card:last-child{border-bottom:0!important}
body #app-page-content .rank-rows .rank-card.rank-mine{background:#F5F9FC!important}
body #app-page-content .rank-rows .rank-row-main{display:grid!important;grid-template-columns:minmax(0,1fr) auto!important;align-items:center!important;gap:4px 8px!important}
body #app-page-content .rank-rows .rank-primary-line{grid-column:1;grid-row:1;display:flex!important;align-items:center!important;gap:9px!important;min-width:0!important}
body #app-page-content .rank-rows .rank-number{display:inline-flex!important;align-items:center!important;justify-content:center!important;width:30px!important;height:30px!important;flex:none!important;border-radius:10px!important;background:#F0F3F5!important;color:#5B6D79!important;font-size:12px!important;font-weight:850!important}
body #app-page-content .rank-rows .rank-champion .rank-number{background:#F8F0DC!important;color:#916719!important}
body #app-page-content .rank-rows .rank-primary-line .name{overflow:hidden!important;text-overflow:ellipsis!important;white-space:nowrap!important;font-size:14px!important;font-weight:800!important}
body #app-page-content .rank-rows .rank-return{grid-column:2!important;grid-row:1!important;justify-self:end!important;margin:0!important;padding:5px 9px!important;border-radius:9px!important;font-size:15px!important;font-weight:900!important;white-space:nowrap!important}
body #app-page-content .rank-rows .rank-movement{grid-column:1/-1!important;margin-left:39px!important;font-size:10px!important}
body #app-page-content .rank-rows .rank-meta{display:grid!important;grid-template-columns:repeat(3,minmax(0,1fr))!important;gap:0 10px!important;margin:7px 0 0 39px!important;padding:0!important;border:0!important;background:transparent!important}
body #app-page-content .rank-rows .rank-meta-item{padding:5px 0!important;border-bottom:0!important}
body #app-page-content .rank-rows .rank-meta-item>em{font-size:9px!important}
body #app-page-content .rank-rows .rank-meta-value{font-size:12px!important}
body #app-page-content .rank-rows .rank-detail,body #app-page-content .rank-rows .rank-private{margin:5px 0 0 39px!important}
body #app-page-content .rank-rows .rank-honour{display:none!important}
body #app-page-content .rank-rows .rank-detail>summary{padding:8px 0 2px!important;font-size:11px!important}
@media(max-width:480px){body #app-page-content .rank-rows{padding:0 11px!important}body #app-page-content .rank-rows .rank-meta{grid-template-columns:repeat(2,minmax(0,1fr))!important;margin-left:39px!important}}
</style><script>(function(){
  function toggleLeaderboardSeries(event){
    var target=event.target;
    var button=target&&target.closest?target.closest('button[data-series-toggle]'):null;
    if(!button)return;
    var panel=button.closest('.rank-chart-panel');
    var svg=panel&&panel.querySelector('svg.ui-interactive-chart');
    if(!svg)return;
    var key=button.getAttribute('data-series-toggle');
    var lines=Array.prototype.filter.call(svg.querySelectorAll('.leaderboard-chart-series'),function(item){return item.getAttribute('data-series-key')===key;});
    if(!lines.length)return;
    var show=button.getAttribute('aria-pressed')!=='true';
    button.setAttribute('aria-pressed',show?'true':'false');
    lines.forEach(function(line){
      line.style.display=show?'':'none';
      line.setAttribute('aria-hidden',show?'false':'true');
    });
  }
  document.addEventListener('click',toggleLeaderboardSeries,true);
})();</script>"""
    print("⏱️ 排行榜頁：榜單 %.0fms、排名狀態 %.0fms、HTML %.0fms、合計 %.0fms" % (
        (board_done - board_started) * 1000,
        (rank_status_done - board_done) * 1000,
        (time.monotonic() - rank_status_done) * 1000,
        (time.monotonic() - page_started) * 1000))
    if request.method == "GET" and wants_fragment() and _leaderboard_fragment_cache_key is not None:
        _web_fragment_cache_put("leaderboard", _leaderboard_fragment_cache_key, body)
    return respond_page("排行榜", body, "leaderboard")


@app.route("/web/leaderboard/history")
@web_login_required
def web_leaderboard_history(uid):
    """已完成的月榜／賽季榜歷史；當期不提前封存。"""
    history = get_leaderboard_historical_summary(months=12, seasons=8)
    def render_history(items, empty_text):
        if not items:
            return f'<div class="empty">{html.escape(empty_text)}</div>'
        blocks=[]
        for item in items:
            all_rows=item["rows"] or []
            def history_row(i, r):
                cls = "up" if r["return_pct"] >= 0 else "down"
                return f'<div class="history-rank-row"><span class="history-rank">{i}</span><span class="history-name">{safe_html_text(r["nickname"])}</span><b class="num {cls}">{r["return_pct"]:+.2f}%</b></div>'
            rows=''.join(history_row(i, r) for i, r in enumerate(all_rows[:5], 1))
            rest=all_rows[5:]
            more=''
            if rest:
                rest_html=''.join(history_row(i, r) for i, r in enumerate(rest, 6))
                more=f'<details class="history-more"><summary>查看其餘 {len(rest)} 名</summary><div class="history-more-body">{rest_html}</div></details>'
            blocks.append(f'<div class="history-period"><div class="history-period-head"><b>{html.escape(item["period"])}</b><span>Top 5</span></div>{rows or "<div class=history-empty>資料不足</div>"}{more}</div>')
        return '<div class="history-grid">' + ''.join(blocks) + '</div>'
    body=f'''<div class="more-hero"><div class="eyebrow">台股 BOT</div><h1>排行榜歷史</h1><p>只有完成月／季結算的成績才會封存到這裡；當期不會提前出現。</p><p class="history-rules-link"><a href="/web/leaderboard#rules" data-app-nav="1">排行榜計分規則 ›</a></p></div>
<section class="leaderboard-history" style="margin-top:0">
  <div class="tabs history-tabs" id="historyTabs"><button type="button" class="on" data-history="months">月榜</button><button type="button" data-history="seasons">賽季榜</button></div>
  <div class="history-panel" data-history-panel="months"><div class="history-note">最近 12 個已結算月份。</div>{render_history(history["months"],"目前還沒有已結算的月榜歷史。")}</div>
  <div class="history-panel" data-history-panel="seasons" style="display:none"><div class="history-note">最近 8 個已結算賽季。</div>{render_history(history["seasons"],"目前還沒有已結算的賽季歷史。")}</div>
</section>
<style>.leaderboard-history{{margin-top:18px}}.history-tabs{{margin-bottom:10px}}.history-tabs button{{min-width:86px}}.history-note{{font-size:12px;color:var(--ink-soft);margin:0 0 10px}}.history-grid{{display:grid;gap:10px}}.history-period{{border:1px solid var(--rule);border-radius:12px;background:var(--paper);overflow:hidden}}.history-period-head{{display:flex;justify-content:space-between;padding:10px 12px;background:var(--paper-2,#f7f3ea);border-bottom:1px solid var(--rule)}}.history-period-head span{{font-size:11px;color:var(--ink-faint)}}.history-rank-row{{display:grid;grid-template-columns:28px 1fr auto;gap:8px;padding:9px 12px;border-bottom:1px solid rgba(120,130,140,.12)}}.history-rank-row:last-child{{border-bottom:0}}.history-rank{{font-weight:900;color:var(--ink-faint)}}.history-name{{font-weight:750;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}.history-empty{{padding:12px;color:var(--ink-faint);font-size:12px}}</style>
<script>(function(){{var t=document.getElementById('historyTabs');if(!t)return;t.addEventListener('click',function(e){{var b=e.target.closest('button[data-history]');if(!b)return;var k=b.getAttribute('data-history');t.querySelectorAll('button').forEach(function(x){{x.classList.toggle('on',x===b)}});document.querySelectorAll('[data-history-panel]').forEach(function(x){{x.style.display=x.getAttribute('data-history-panel')===k?'':'none'}})}})}})();</script>'''
    return respond_page("排行榜歷史", body, "more")
