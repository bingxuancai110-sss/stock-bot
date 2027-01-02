"""排行榜：成員、報酬率、名次、存檔與背景更新。"""
import calendar
import demo_mode
import math
import requests
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from db_core import get_db_connection, release_db_connection
from institutional_flows import _leaderboard_date, _t86_cache
from page_caches import _clear_portfolio_trend_html_cache, _web_fragment_cache_clear
from pick_records import get_picks_since
from positions_store import get_positions, merge_positions
from price_history import _demo_portfolio_history, _etf_lookup_market, _workbench_number
from psycopg2.extras import execute_values
from shared_snapshots import _SHARED_SNAPSHOT_MAX_AGE, _load_shared_data_snapshot, _save_shared_data_snapshot
from stock_quotes import (
    STOCK_NAME_MAP, get_industry_map, get_realtime_stock, get_realtime_stocks_bulk, industry_name,
    short_company_name, stock_display_name,
)
from trade_fees import TAX_RATE_ETF, TAX_RATE_STOCK, broker_fee, is_etf
from tw_calendar import taiwan_today



def save_portfolio_snapshot(user_id, total_value, total_cost, taiex_close):
    """
    存一天的組合市值快照。同一天重複寫入會覆蓋（保持最新收盤數字），
    這樣即使 cron 意外跑了兩次也不會產生重複的一天。
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO portfolio_snapshots
                (user_id, snapshot_date, total_value, total_cost, taiex_close)
            VALUES (%s, CURRENT_DATE, %s, %s, %s)
            ON CONFLICT (user_id, snapshot_date) DO UPDATE SET
                total_value = EXCLUDED.total_value,
                total_cost = EXCLUDED.total_cost,
                taiex_close = EXCLUDED.taiex_close
            """,
            (str(user_id).strip(), total_value, total_cost, taiex_close),
        )
        conn.commit()
        cursor.close()
        _clear_portfolio_trend_html_cache(user_id)
        return True
    except Exception as e:
        conn.rollback()
        print(f"❌ 寫入組合快照失敗: {e}")
        return False
    finally:
        release_db_connection(conn)

# ── 排行榜 ──
_LEADERBOARD_MEMBER_CACHE = {}

_LEADERBOARD_MEMBER_CACHE_LOCK = threading.Lock()

_LEADERBOARD_MEMBER_CACHE_TTL = 30.0


def _clear_leaderboard_member_cache(user_id):
    with _LEADERBOARD_MEMBER_CACHE_LOCK:
        _LEADERBOARD_MEMBER_CACHE.pop(str(user_id).strip(), None)


def get_leaderboard_member(user_id):
    uid = str(user_id).strip()
    now = time.monotonic()
    with _LEADERBOARD_MEMBER_CACHE_LOCK:
        cached = _LEADERBOARD_MEMBER_CACHE.get(uid)
        if cached and now - cached[0] < _LEADERBOARD_MEMBER_CACHE_TTL:
            return dict(cached[1]) if cached[1] else None
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT nickname, joined_on, COALESCE(show_holdings, FALSE) "
                    "FROM leaderboard_members WHERE user_id = %s",
                    (uid,))
        r = cur.fetchone()
        cur.close()
        value = ({"nickname": r[0], "joined_on": r[1], "show_holdings": r[2]}
                 if r else None)
        with _LEADERBOARD_MEMBER_CACHE_LOCK:
            _LEADERBOARD_MEMBER_CACHE[uid] = (time.monotonic(), value)
            if len(_LEADERBOARD_MEMBER_CACHE) > 2048:
                oldest = sorted(_LEADERBOARD_MEMBER_CACHE.items(), key=lambda item: item[1][0])[:256]
                for key, _entry in oldest:
                    _LEADERBOARD_MEMBER_CACHE.pop(key, None)
        return dict(value) if value else None
    except Exception as e:
        print(f"❌ 讀取排行榜成員失敗: {e}")
        return None
    finally:
        release_db_connection(conn)


def join_leaderboard(user_id, nickname, show_holdings=False):
    """
    加入排行榜。重新加入時「不」重設起算日——
    否則賠錢的人可以退出再加入把負報酬洗掉，排行榜就沒有意義了。
    """
    nick = str(nickname or "").strip()[:12]
    if not nick:
        return False, "請輸入暱稱"
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO leaderboard_members (user_id, nickname, show_holdings, joined_on)
            VALUES (%s, %s, %s, COALESCE(
                (SELECT joined_on FROM leaderboard_past WHERE user_id = %s), CURRENT_DATE))
            ON CONFLICT (user_id) DO UPDATE SET
                nickname = EXCLUDED.nickname,
                show_holdings = EXCLUDED.show_holdings
            """,
            (str(user_id).strip(), nick, bool(show_holdings), str(user_id).strip()))
        conn.commit()
        cur.close()
        _clear_leaderboard_member_cache(user_id)
        clear_leaderboard_cache()
        return True, None
    except Exception as e:
        conn.rollback()
        print(f"❌ 加入排行榜失敗: {e}")
        return False, "加入失敗，請稍後再試"
    finally:
        release_db_connection(conn)


def leave_leaderboard(user_id):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        # 先記下起算日，跟刪除同一筆交易。
        cur.execute(
            "INSERT INTO leaderboard_past (user_id, joined_on) "
            "SELECT user_id, COALESCE(joined_on, CURRENT_DATE) FROM leaderboard_members "
            "WHERE user_id = %s ON CONFLICT (user_id) DO NOTHING",
            (str(user_id).strip(),))
        cur.execute("DELETE FROM leaderboard_members WHERE user_id = %s",
                    (str(user_id).strip(),))
        conn.commit()
        cur.close()
        _clear_leaderboard_member_cache(user_id)
        clear_leaderboard_cache()
        return True
    except Exception as e:
        conn.rollback()
        print(f"❌ 退出排行榜失敗: {e}")
        return False
    finally:
        release_db_connection(conn)


def get_realized_by_date(user_id, start_date):
    """依賣出日取得成本與扣除費稅後的收入。未知資料保留 None。"""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT sold_on, SUM(shares::double precision * buy_cost),
                       CASE WHEN COUNT(net_proceeds) = COUNT(*) THEN SUM(net_proceeds) END
                FROM (
                    SELECT sold_on, shares, buy_cost,
                           CASE
                               WHEN fee IS NOT NULL AND tax IS NOT NULL
                               THEN shares::double precision * sell_price - fee - tax
                               WHEN realized_pl IS NOT NULL
                               THEN shares::double precision * buy_cost + realized_pl
                           END AS net_proceeds
                    FROM realized_trades
                    WHERE user_id = %s AND sold_on > %s
                ) trades
                GROUP BY sold_on
                """,
                (str(user_id).strip(), start_date),
            )
            return {day: (cost, proceeds) for day, cost, proceeds in cur.fetchall()}
    except Exception as exc:
        print(f"❌ 讀取賣出紀錄失敗: {type(exc).__name__}")
        return None
    finally:
        if conn is not None:
            release_db_connection(conn)


def compute_twr(snaps, since=None, realized=None, *, segments=None):
    """Chain the latest verified return interval, with cash flow at interval end."""
    if realized is None:
        return []
    pts = [point for point in snaps if since is None or point["date"] >= since]
    sales = iter(sorted(realized.items()))
    sale = next(sales, None)
    cumulative = 1.0
    curve = []
    previous = None
    prior_repricing = None
    for current in pts:
        day, value, cost = current["date"], current.get("value"), current.get("cost")
        sold_cost = net_proceeds = 0.0
        complete = True
        while sale is not None and sale[0] <= day:
            sale_day, (sale_cost, proceeds) = sale
            if previous and sale_day > previous["date"]:
                if sale_cost is None or proceeds is None:
                    complete = False
                else:
                    sold_cost += sale_cost
                    net_proceeds += proceeds
            sale = next(sales, None)
        if (current.get("performance_break") or value is None or cost is None
                or not math.isfinite(value) or not math.isfinite(cost) or value <= 0):
            if segments is not None and len(curve) >= 2:
                segments.append(curve)
            previous, curve, cumulative = None, [], 1.0
            continue
        factor = None
        if previous and complete:
            bought = cost - previous["cost"] + sold_cost
            tolerance = max(.01, max(abs(cost), abs(previous["cost"]), sold_cost) * 2e-7)
            if math.isfinite(bought) and bought >= -tolerance:
                flow = max(0.0, bought) - net_proceeds
                factor = (value - flow) / previous["value"]
        # Older snapshots contain aggregate market value only. A sudden unit-basis
        # change cannot be validated from those totals or turned into investment return.
        if (previous and factor is not None and math.isfinite(factor) and factor > 0
                and 0 < (day - previous["date"]).days <= 4
                and (factor >= 1.7 or factor <= 1 / 1.7)):
            recovering = bool(prior_repricing and (day - prior_repricing[0]).days <= 75
                              and (factor > 1) != (prior_repricing[1] > 1)
                              and .65 <= factor * prior_repricing[1] <= 1.45)
            if recovering:
                if segments is not None:
                    del segments[prior_repricing[2]:]
                curve, prior_repricing = [], None
            else:
                if segments is not None and len(curve) >= 2:
                    segments.append(curve)
                curve = []
                prior_repricing = (day, factor, len(segments) if segments is not None else 0)
            factor = None
        if factor is None or not math.isfinite(factor) or factor <= 0 or not math.isfinite(cumulative * factor):
            if segments is not None and len(curve) >= 2:
                segments.append(curve)
            cumulative, curve = 1.0, [(day, 0.0)]
        else:
            cumulative *= factor
            curve.append((day, (cumulative - 1.0) * 100))
        previous = current
    if segments is not None and len(curve) >= 2:
        segments.append(curve)
    return curve


def _portfolio_performance_actions(user_id, start, end):
    """Load approved historical share corrections and overlapping holding changes."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT code, ex_date, (applied_at AT TIME ZONE 'Asia/Taipei')::date,
                       shares_before, shares_after, cost_before, cost_after
                FROM exright_manual_adjustments
                WHERE user_id = %s AND ex_date <= %s
                  AND (applied_at AT TIME ZONE 'Asia/Taipei')::date >= %s
                ORDER BY ex_date, applied_at
            """, (str(user_id).strip(), end, start))
            actions = cur.fetchall()
            trades = {}
            if actions:
                cur.execute("""
                    SELECT code, trade_date FROM position_change_logs
                    WHERE user_id = %s AND code = ANY(%s) AND trade_date BETWEEN %s AND %s
                      AND source IS DISTINCT FROM 'exright'
                """, (str(user_id).strip(), sorted({row[0] for row in actions}),
                      min(row[1] for row in actions), max(row[2] for row in actions)))
                for code, day in cur.fetchall():
                    trades.setdefault(code, set()).add(day)
            return actions, trades
    finally:
        release_db_connection(conn)


def _portfolio_official_closes(symbol, days, *, refresh=False):
    from portfolio_performance import fetch_twse_stock_month

    remaining = set(days)
    closes = {}
    archives = _etf_lookup_market([day.isoformat() for day in days], {symbol}).get(symbol, {})
    for day in days:
        row = archives.get(day.isoformat())
        if row and len(row) > 1 and row[1] and row[1] > 0:
            closes[day] = float(row[1])
            remaining.discard(day)
    for month in sorted({day.replace(day=1) for day in remaining}):
        key = f"portfolio:official-close:{symbol}:{month.isoformat()}"
        saved = _load_shared_data_snapshot(key, max_age_seconds=30 * 86400) or {}
        payload = saved.get("payload") or {}
        if not payload and refresh:
            try:
                payload = fetch_twse_stock_month(symbol, month)
                if payload:
                    _save_shared_data_snapshot(key, payload, data_date=month,
                                               source_meta={"source": "TWSE STOCK_DAY"})
            except (requests.RequestException, ValueError) as exc:
                print(f"組合歷史收盤暫未取得：{type(exc).__name__}", flush=True)
        for day in remaining:
            close = payload.get(day.isoformat())
            if close is not None and close > 0:
                closes[day] = float(close)
    return closes


def portfolio_return_curve(user_id, snapshots, since=None, *, refresh_prices=False, segments=None):
    from portfolio_performance import repair_valuations

    if len(snapshots) < 2:
        return []
    start = max(snapshots[0]["date"], since) if since is not None else snapshots[0]["date"]
    try:
        actions, trades = _portfolio_performance_actions(user_id, start, snapshots[-1]["date"])
        normalized, repaired, missing = repair_valuations(
            snapshots, actions, trades,
            lambda symbol, days: _portfolio_official_closes(symbol, days, refresh=refresh_prices),
        )
    except Exception as exc:
        print(f"組合歷史校正暫緩：{type(exc).__name__}", flush=True)
        return []
    sales = get_realized_by_date(user_id, start)
    curve = compute_twr(normalized, since=since, realized=sales, segments=segments)
    if refresh_prices and (actions or (curve and curve[0][0] > start)):
        print(f"組合績效校正：除權紀錄 {len(actions)} 筆、重估 {repaired} 日、缺證據 {missing} 日、可比點 {len(curve)}",
              flush=True)
    return curve


def taiex_series(snaps, since=None):
    """從快照裡的大盤收盤算同期累積漲跌幅，當作排行榜的對照組。"""
    pts = [s for s in snaps if s.get("taiex")]
    if since:
        pts = [s for s in pts if s["date"] >= since]
    if len(pts) < 2:
        return []
    base = pts[0]["taiex"]
    return [(s["date"], (s["taiex"] - base) / base * 100) for s in pts]


def _leaderboard_m30(snaps, latest_curve, history, joined, curve):
    value = None
    try:
        value = portfolio_window_return(snaps, latest_curve, history, days=30, since=joined)
    except Exception as exc:
        print(f"⚠️ 近 30 天報酬串接失敗，改用單段計算: {type(exc).__name__}", flush=True)
    return value if value is not None else window_return(curve, 30)


def window_return(curve, days=30):
    """
    取曲線最後 N 天的報酬率。

    累積報酬曲線是連乘出來的，所以某一段的報酬不能直接相減，
    要用比值還原：(1 + 期末) ÷ (1 + 期初) − 1。
    直接相減在報酬率大的時候會明顯失真——
    例如從 +100% 到 +120%，實際只漲了 10%，相減卻會得到 20%。
    """
    if len(curve) < 2:
        return None
    # 以「今天」為基準往回算，不能用曲線最後一點——
    # 那樣 cutoff 會跟著資料一起往前移，永遠都在窗內，
    # 於是 50 天前就停止更新的曲線也會被當成「近 30 天」而給出數字。
    cutoff = taiwan_today() - timedelta(days=days)
    seg = [(d, v) for d, v in curve if d >= cutoff]
    if len(seg) < 2:
        return None
    start, end = seg[0][1] / 100, seg[-1][1] / 100
    # 期初累積報酬接近 -100% 時分母趨近 0，算出來的百分比會爆掉，
    # 而那種情況本身就是資料異常，不該硬給一個數字
    if start <= -0.99:
        return None
    return ((1 + end) / (1 + start) - 1) * 100


def max_drawdown(curve):
    """
    從累積報酬曲線算最大回檔（%）。

    為什麼要列這個：只用報酬率排名會獎勵冒險——重壓一檔賭對了就登頂，
    但那跟「操作得好」是兩件事。把最大回檔放在旁邊，
    看得出同樣 +20% 的人，一個中途只回檔 5%、另一個回檔 30%，
    後者承受的痛苦與運氣成分高得多。
    """
    if len(curve) < 2:
        return None
    peak, mdd = 0.0, 0.0
    for _d, v in curve:
        value = 1 + v / 100.0
        peak = max(peak, value)
        if peak > 0:
            mdd = max(mdd, (1 - value / peak) * 100)
    return mdd


def summarize_member_holdings(uid, prices, inst, positions=None, ind_map=None,
                              joined_on=None):
    """
    整理一位成員的持股摘要：最大持股、表現最好的持股、產業集中度。
    只有本人勾選「公開持股」時才會被呼叫。

    「最佳持股」的報酬率從「加入排行榜日」與「該持股最早買入日」
    中較晚者起算。這樣保留加入後績效口徑，又不會把實際買入前的
    漲幅誤算到後來才持有的標的。
    """
    positions = (positions if positions is not None
                 else merge_positions(get_positions(uid)))
    if not positions:
        return None

    ind_map = (ind_map if ind_map is not None else get_industry_map() or {})
    rows, total = [], 0.0
    for p in positions:
        pr = prices.get(p["code"])
        if not pr:
            continue
        value = pr["close"] * p["shares"]
        total += value
        # 用「加入排行榜日／最早買入日」中較晚者之後的第一個有效
        # 交易日收盤價當基準。加入日或買入日可能是週末／假日，
        # 所以不要求序列一定有該日；找不到就不捏造報酬率。
        since_return = None
        if joined_on and pr.get("close_dates") and pr.get("closes"):
            start_date = (joined_on.date()
                          if isinstance(joined_on, datetime) else joined_on)
            bought_on = p.get("bought_on")
            bought_on = (bought_on.date()
                         if isinstance(bought_on, datetime) else bought_on)
            if bought_on and bought_on > start_date:
                start_date = bought_on
            history = [(d, c) for d, c in zip(
                pr.get("close_dates", []), pr.get("closes", []))
                       if d >= start_date and c is not None]
            if history:
                base_close = history[0][1]
                if base_close:
                    since_return = (pr["close"] - base_close) / base_close * 100

        rows.append({
            "code": p["code"],
            "name": short_company_name(stock_display_name(p["code"], inst, pr["name"])),
            "value": value,
            "ret": since_return,
            "industry": industry_name(ind_map[p["code"]]) if ind_map.get(p["code"]) else None,
        })
    if not rows or total <= 0:
        return None

    for r in rows:
        r["weight"] = r["value"] / total * 100

    biggest = max(rows, key=lambda r: r["weight"])
    scored = [r for r in rows if r["ret"] is not None]
    # 只依既有「加入排行榜後」報酬排序，前端顯示前兩名；不混用買進成本、
    # 不加入新分數。保留 best 供既有讀取端相容使用。
    best_two = sorted(scored, key=lambda r: r["ret"], reverse=True)[:2]
    best = best_two[0] if best_two else None

    # 產業集中度：最大產業佔多少。這比列出個股洩漏的資訊少，
    # 但同樣看得出風格——重壓單一族群還是分散配置。
    by_ind = {}
    for r in rows:
        if r["industry"]:
            by_ind[r["industry"]] = by_ind.get(r["industry"], 0) + r["weight"]
    top_ind = max(by_ind.items(), key=lambda x: x[1]) if by_ind else None

    return {"biggest": biggest, "best": best, "best_two": best_two,
            "top_industry": top_ind}


def save_leaderboard_rank_snapshots(snapshot_date=None):
    # 每日收盤後保存短線／長線名次；沒有足夠快照不補造排名。
    snapshot_date = snapshot_date or taiwan_today()
    # 這一步必須用剛寫入的 portfolio_snapshots 重算，不能讀到舊的完整頁快照。
    # 不呼叫 clear_leaderboard_cache()：它會另啟背景重算，造成兩份昂貴的排行榜工作互相搶 DB／行情。
    with _leaderboard_cache_lock:
        _leaderboard_cache.clear()
    try:
        _web_fragment_cache_clear("leaderboard")
    except Exception:
        pass
    try:
        with _fast_rank_summary_cache_lock:
            _fast_rank_summary_cache.clear()
    except Exception:
        pass
    full_value = build_leaderboard(top_n=100, days=365, force_rebuild=True)
    boards, (series_map, market) = full_value
    month_rows, _ = _build_current_month_board(boards, series_map, market, today=snapshot_date)
    boards = {**boards, "month": month_rows}
    rows = []
    for board_name in ("short", "long", "season", "month"):
        for rank, row in enumerate(boards.get(board_name, []), start=1):
            value = (row.get("m30") if board_name == "short" else
                     row.get("ret") if board_name == "long" else
                     row.get("season_ret") if board_name == "season" else
                     row.get("month_ret"))
            rows.append((board_name, snapshot_date, row.get("user_id"), rank, value))
    if not rows:
        return 0
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        execute_values(cur, '''
            INSERT INTO leaderboard_rank_snapshots
                (board, snapshot_date, user_id, rank, return_pct)
            VALUES %s
            ON CONFLICT (board, snapshot_date, user_id) DO UPDATE SET
                rank=EXCLUDED.rank, return_pct=EXCLUDED.return_pct
        ''', rows)
        conn.commit()
        # build_leaderboard() 已在 fresh compute 時保存前100名完整 payload；
        # 若本次命中既有 payload，也不在這裡用前20名覆蓋它。
        return len(rows)
    except Exception as e:
        conn.rollback()
        print(f"❌ 儲存排行榜名次快照失敗: {e}")
        return 0
    finally:
        release_db_connection(conn)


def get_rank_status(user_id, board, current_rank):
    # 取得最近一次有效排名與連續升降次數；資料不足明確回傳 None。
    if current_rank is None:
        return {"rank": None, "previous": None, "delta": None, "streak": 0, "direction": None}
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute('''
            SELECT rank FROM leaderboard_rank_snapshots
            WHERE board=%s AND user_id=%s AND snapshot_date < CURRENT_DATE
            ORDER BY snapshot_date DESC LIMIT 8
        ''', (board, str(user_id).strip()))
        previous_rows = [r[0] for r in cur.fetchall()]
        cur.close()
    except Exception as e:
        print(f"❌ 讀取排名變化失敗: {e}")
        previous_rows = []
    finally:
        release_db_connection(conn)
    if not previous_rows:
        return {"rank": current_rank, "previous": None, "delta": None, "streak": 0, "direction": None}
    previous = previous_rows[0]
    delta = previous - current_rank
    direction = "up" if delta > 0 else ("down" if delta < 0 else "same")
    seq = [current_rank] + previous_rows
    streak = 0
    last_sign = 1 if delta > 0 else (-1 if delta < 0 else 0)
    if last_sign:
        for before, after in zip(seq[1:], seq[:-1]):
            sign = 1 if before - after > 0 else (-1 if before - after < 0 else 0)
            if sign != last_sign:
                break
            streak += 1
    return {"rank": current_rank, "previous": previous, "delta": delta,
            "streak": streak, "direction": direction}


def _rank_status_from_previous(current_rank, previous_rows):
    if current_rank is None:
        return {"rank": None, "previous": None, "delta": None, "streak": 0, "direction": None}
    if not previous_rows:
        return {"rank": current_rank, "previous": None, "delta": None, "streak": 0, "direction": None}
    previous = previous_rows[0]
    delta = previous - current_rank
    direction = "up" if delta > 0 else ("down" if delta < 0 else "same")
    seq = [current_rank] + previous_rows
    streak = 0
    last_sign = 1 if delta > 0 else (-1 if delta < 0 else 0)
    if last_sign:
        for before, after in zip(seq[1:], seq[:-1]):
            sign = 1 if before - after > 0 else (-1 if before - after < 0 else 0)
            if sign != last_sign:
                break
            streak += 1
    return {"rank": current_rank, "previous": previous, "delta": delta,
            "streak": streak, "direction": direction}


def get_rank_status_map(rank_inputs):
    """一次讀取多位成員的最近排名快照，避免 board_rows 產生 N+1 查詢。"""
    inputs = [(str(board), str(user_id).strip(), rank)
              for board, user_id, rank in (rank_inputs or [])]
    result = {(board, user_id): _rank_status_from_previous(rank, [])
              for board, user_id, rank in inputs}
    if not inputs:
        return result
    user_ids = sorted({user_id for _board, user_id, _rank in inputs})
    boards = sorted({board for board, _user_id, _rank in inputs})
    conn = get_db_connection()
    previous_map = defaultdict(list)
    today = taiwan_today()
    try:
        cur = conn.cursor()
        cur.execute('''
            SELECT board, user_id, rank
            FROM (
                SELECT board, user_id, rank,
                       ROW_NUMBER() OVER (
                         PARTITION BY board, user_id ORDER BY snapshot_date DESC
                       ) AS rn
                FROM leaderboard_rank_snapshots
                WHERE board = ANY(%s)
                  AND user_id = ANY(%s)
                  AND snapshot_date < %s
                  AND (board <> 'month' OR snapshot_date >= %s)
                  AND (board <> 'season' OR snapshot_date >= %s)
            ) ranked
            WHERE rn <= 8
            ORDER BY board, user_id, rn
        ''', (boards, user_ids, today, today.replace(day=1), leaderboard_season_info(today)['start']))
        for board, user_id, rank in cur.fetchall():
            previous_map[(str(board), str(user_id).strip())].append(rank)
        cur.close()
    except Exception as e:
        print(f"❌ 批次讀取排名變化失敗: {e}")
    finally:
        release_db_connection(conn)
    for board, user_id, rank in inputs:
        result[(board, user_id)] = _rank_status_from_previous(
            rank, previous_map.get((board, user_id), []))
    return result

_FAST_RANK_SUMMARY_CACHE_SECONDS = 30

_fast_rank_summary_cache = {}

_fast_rank_summary_cache_lock = threading.Lock()


def get_fast_rank_summary(user_id):
    """首頁 fast 專用：

    目前名次以「最新排行榜完整快照」為準，前一名次才讀 rank snapshot。
    這很重要：排行榜完整頁可能已經更新到最新交易日，但每日快照工作若
    中途失敗，leaderboard_rank_snapshots 仍可能停在前一天；首頁若只讀
    rank_snapshots，就會把「目前名次」卡在舊資料。

    不在首頁現場重算一年行情；完整排行榜快照由背景 warmup／每日快照建立。
    """
    uid = str(user_id).strip()
    now = time.time()
    with _fast_rank_summary_cache_lock:
        cached = _fast_rank_summary_cache.get(uid)
        if cached and now - cached.get("at", 0) < _FAST_RANK_SUMMARY_CACHE_SECONDS:
            return cached["value"]

    grouped = defaultdict(list)
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute('''
            SELECT board, snapshot_date, rank
            FROM leaderboard_rank_snapshots
            WHERE user_id=%s AND board = ANY(%s)
            ORDER BY board ASC, snapshot_date DESC
        ''', (uid, ["short", "long", "season"]))
        for board, snapshot_date, rank in cur.fetchall():
            if len(grouped[board]) < 2:
                grouped[board].append((snapshot_date, rank))
        cur.close()
    except Exception as exc:
        print(f"⚠️ 首頁快速讀取排行榜快照失敗: {exc}")
    finally:
        release_db_connection(conn)

    persisted = None
    try:
        persisted = _load_persisted_leaderboard_page(allow_stale=False)
    except Exception as exc:
        print(f"⚠️ 首頁讀取最新排行榜完整快照失敗: {exc}")

    current_from_page = {}
    page_date = None
    if persisted:
        try:
            boards, _graph = persisted.get("value") or ({}, ({}, []))
            page_date = persisted.get("data_date")
            for board in ("short", "long", "season", "month"):
                rows = boards.get(board) or []
                found = next((idx for idx, row in enumerate(rows, 1)
                              if str(row.get("user_id") or "").strip() == uid), None)
                current_from_page[board] = found
        except Exception as exc:
            print(f"⚠️ 首頁解析最新排行榜名次失敗: {exc}")

    result = {}
    for board, label in (("short", "短線"), ("long", "長線"), ("season", "賽季"), ("month", "月榜")):
        entries = grouped.get(board, [])
        snapshot_current = entries[0] if entries else None
        previous = entries[1] if len(entries) > 1 else None
        current_rank = current_from_page.get(board) or (snapshot_current[1] if snapshot_current else None)
        previous_rank = previous[1] if previous else None
        if current_rank is None or previous_rank is None:
            delta, direction = None, None
        else:
            delta = previous_rank - current_rank
            direction = "up" if delta > 0 else ("down" if delta < 0 else "same")
        rank_date = (page_date if current_from_page.get(board) is not None else
                     (snapshot_current[0] if snapshot_current else None))
        result[board] = {
            "rank": current_rank,
            "previous": previous_rank,
            "delta": delta,
            "streak": 0,
            "direction": direction,
            "label": label,
            "snapshot_date": (rank_date.isoformat()
                              if hasattr(rank_date, "isoformat")
                              else (str(rank_date) if rank_date else None)),
        }
    with _fast_rank_summary_cache_lock:
        _fast_rank_summary_cache[uid] = {"at": time.time(), "value": result}
        if len(_fast_rank_summary_cache) > 1000:
            cutoff = time.time() - _FAST_RANK_SUMMARY_CACHE_SECONDS * 2
            for cache_key, entry in list(_fast_rank_summary_cache.items()):
                if entry.get("at", 0) < cutoff:
                    _fast_rank_summary_cache.pop(cache_key, None)
    return result

_LEADERBOARD_STATUS_CACHE_SECONDS = 180

_leaderboard_status_cache = {}

_leaderboard_status_cache_lock = threading.Lock()


def _get_leaderboard_rank_status_cached(rank_inputs):
    key = tuple(sorted((str(b), str(u).strip(), int(r) if r is not None else None)
                       for b, u, r in (rank_inputs or [])))
    now = time.time()
    with _leaderboard_status_cache_lock:
        cached = _leaderboard_status_cache.get(key)
        if cached and now - cached[0] < _LEADERBOARD_STATUS_CACHE_SECONDS:
            return cached[1]
    value = get_rank_status_map(rank_inputs)
    with _leaderboard_status_cache_lock:
        _leaderboard_status_cache[key] = (time.time(), value)
        if len(_leaderboard_status_cache) > 8:
            oldest = sorted(_leaderboard_status_cache.items(), key=lambda kv: kv[1][0])[:4]
            for k, _v in oldest:
                _leaderboard_status_cache.pop(k, None)
    return value


def get_my_rank_summary(user_id, boards=None, rank_status_map=None):
    # 首頁用的個人排名摘要；短線與長線分開計算。
    boards = boards if boards is not None else build_leaderboard(top_n=100, days=365)[0]
    if rank_status_map is None:
        rank_inputs = []
        for board in ("short", "long", "season", "month"):
            rows = boards.get(board, [])
            current_rank = next((i for i, row in enumerate(rows, 1)
                                 if row.get("user_id") == str(user_id)), None)
            rank_inputs.append((board, user_id, current_rank))
        rank_status_map = _get_leaderboard_rank_status_cached(rank_inputs)
    result = {}
    for board, label in (("short", "短線"), ("long", "長線"), ("season", "賽季"), ("month", "月榜")):
        current_rows = boards.get(board, [])
        current_row = next((row for row in current_rows
                            if row.get("user_id") == str(user_id)), None)
        current_rank = next((i for i, row in enumerate(current_rows, 1)
                             if row.get("user_id") == str(user_id)), None)
        status = dict(rank_status_map.get(
            (board, str(user_id).strip()),
            _rank_status_from_previous(current_rank, [])))
        # 保留該成員的真實榜單資料，首頁與排行榜 UI 可共用，
        # 不需要再跑一次完整排行榜計算。
        status["row"] = current_row
        status["label"] = label
        result[board] = status
    return result

_leaderboard_cache = {}

_leaderboard_cache_lock = threading.Lock()

# 排行榜快照以每日資料為主；使用者加入/退出會明確 clear_leaderboard_cache。
LEADERBOARD_CACHE_SECONDS = 180

# 排行榜頁面採「快照優先、背景重算」，避免使用者每次進頁都等待重型計算。
_LEADERBOARD_REFRESH_MIN_SECONDS = 300

_leaderboard_refresh_lock = threading.Lock()

_leaderboard_refresh_state = {"started_at": 0.0, "thread": None}


def clear_leaderboard_cache(refresh=True):
    """成員加入、退出或設定變更後立即清掉排行榜結果。"""
    with _leaderboard_cache_lock:
        _leaderboard_cache.clear()
    # 已結算快照或成員資料更新時，不沿用舊的排行榜 HTML 片段。
    _web_fragment_cache_clear("leaderboard")
    # 每日收盤快照完成後，首頁 fast 不能繼續拿舊的個人名次摘要。
    with _fast_rank_summary_cache_lock:
        _fast_rank_summary_cache.clear()
    # 持股交易只使快取失效，不在買賣請求後啟動全體成員一整年的重型重算。
    # 收盤快照流程會更新排行榜；加入／退出排行榜等成員設定變更仍保留即時重算。
    if refresh:
        try:
            _maybe_refresh_leaderboard_background(force=True)
        except Exception as exc:
            print(f"⚠️ 排行榜背景更新啟動失敗: {exc}")


def _leaderboard_data_date(series_map, market):
    """從已計算的真實曲線找出頁面可標示的最新資料日。"""
    dates = []
    for item in (series_map or {}).values():
        for point in (item.get("curve") or []):
            if isinstance(point, (list, tuple)) and point:
                parsed = _leaderboard_date(point[0])
                if parsed:
                    dates.append(parsed)
    for point in market or []:
        if isinstance(point, (list, tuple)) and point:
            parsed = _leaderboard_date(point[0])
            if parsed:
                dates.append(parsed)
    return max(dates) if dates else None


def _leaderboard_snapshot_valid(snapshot):
    """快照仍須接近目前資料日；週末只顯示最近交易日的真實曲線。"""
    if not snapshot:
        return False
    data_date = _leaderboard_date(snapshot.get("data_date"))
    if not data_date:
        return False
    today = taiwan_today()
    return data_date <= today and (today - data_date).days <= 3


def leaderboard_verified_long_return(item, market_by_date=None):
    """Compound the observable intervals since joining and compare the same index intervals."""
    latest = item.get("curve") or []
    joined = item.get("joined")
    previous = sorted(
        (segment for segment in (item.get("history") or [])
         if segment and (not latest or segment[-1][0] < latest[0][0])),
        key=lambda segment: segment[0][0],
    )
    curve = []
    growth = market_growth = 1.0
    observed_days = 0
    intervals = 0
    for segment in previous + [latest]:
        points = [(day, value) for day, value in segment
                  if (joined is None or day >= joined) and (not curve or day > curve[-1][0])]
        if len(points) < 2:
            continue
        start, baseline = points[0]
        end = points[-1][0]
        if baseline <= -99:
            continue
        curve.extend((day, (growth * (100 + value) / (100 + baseline) - 1) * 100)
                     for day, value in points)
        growth = 1 + curve[-1][1] / 100
        observed_days += (end - start).days
        intervals += 1
        if market_growth is not None and market_by_date is not None:
            first, last = market_by_date.get(start), market_by_date.get(end)
            if first is None or last is None or first <= -100 or last <= -100:
                market_growth = None
            else:
                market_growth *= (100 + last) / (100 + first)

    benchmark = (market_growth - 1) * 100 if intervals and market_by_date is not None and market_growth is not None else None
    return curve, benchmark, observed_days, intervals


def leaderboard_verified_long_rows(rows, series_map, market):
    market_by_date = dict(market or [])
    updated = []
    for row in rows or []:
        item = series_map.get(str(row.get("user_id") or "").strip())
        if not isinstance(item, dict) or not (item.get("joined") or item.get("history")):
            updated.append(row)
            continue
        curve, benchmark, days, intervals = leaderboard_verified_long_return(item, market_by_date)
        if not curve:
            updated.append(row)
            continue
        value = curve[-1][1]
        excess = value - benchmark if benchmark is not None else None
        drawdown = max_drawdown(curve)
        updated.append(dict(row, ret=value, days=days, mdd=drawdown, long_mdd=drawdown,
                            mkt_ret=benchmark, long_mkt_ret=benchmark, excess=excess,
                            long_excess=excess, long_verified_intervals=intervals))
    return sorted(updated, key=lambda row: row["ret"] if row.get("ret") is not None else -math.inf,
                  reverse=True)


def _load_persisted_leaderboard_page(allow_stale=False):
    """讀取排行榜完整頁 payload。

    allow_stale=True 時，過期快照仍可先拿來顯示；呼叫端會另外啟動背景更新。
    """
    max_age = (30 * 86400 if allow_stale else
               _SHARED_SNAPSHOT_MAX_AGE.get("leaderboard_page", 3 * 86400))
    shared = _load_shared_data_snapshot("leaderboard_page", max_age_seconds=max_age)
    if not shared:
        return None
    if not allow_stale and not _leaderboard_snapshot_valid(shared):
        return None
    source_meta = shared.get("source_meta") or {}
    # 舊快照可能混用除權前後股數與價格，由背景更新重算。
    schema_version = source_meta.get("schema_version")
    if schema_version not in (10, "10"):
        return None
    payload = shared.get("payload") or {}
    boards = payload.get("boards") if isinstance(payload, dict) else None
    graph = payload.get("graph") if isinstance(payload, dict) else None
    if not isinstance(boards, dict) or not isinstance(graph, dict):
        return None
    # 舊版 payload 缺少 ETF 檔數欄位時，補 0 即可維持既有排行榜顯示。
    # 不需要為了這個欄位把整個排行榜重新計算一次。
    for board_name in ("long", "short", "waiting"):
        board_rows = boards.get(board_name)
        if isinstance(board_rows, list):
            for row in board_rows:
                if isinstance(row, dict):
                    row.setdefault("etf_holdings", 0)
    raw_series_map = graph.get("series_map")
    raw_market = graph.get("market")
    if not isinstance(raw_series_map, dict) or not isinstance(raw_market, list):
        return None

    def decode_curve(points):
        curve = []
        for point in points or []:
            if not isinstance(point, (list, tuple)) or len(point) < 2:
                continue
            day = _leaderboard_date(point[0])
            try:
                value = float(point[1])
            except (TypeError, ValueError):
                continue
            if day and math.isfinite(value):
                curve.append((day, value))
        return curve

    series_map = {}
    for key, item in raw_series_map.items():
        if not isinstance(item, dict):
            continue
        series_map[str(key)] = {
            "nickname": str(item.get("nickname") or ""),
            "curve": decode_curve(item.get("curve")),
            "history": [decode_curve(curve) for curve in item.get("history") or []],
            "snapshot_days": [day for value in item.get("snapshot_days") or [] if (day := _leaderboard_date(value))],
            "joined": _leaderboard_date(item.get("joined")),
        }
    market = decode_curve(raw_market)
    boards["long"] = leaderboard_verified_long_rows(boards.get("long"), series_map, market)
    return {
        "value": (boards, (series_map, market)),
        "data_date": shared.get("data_date"),
        "computed_at": shared.get("computed_at"),
        "source_meta": shared.get("source_meta") or {},
    }


def _save_persisted_leaderboard_page(value, data_date=None):
    """保存與網頁 top20／365 日口徑完全相同的排行榜 payload。"""
    if not value or not data_date:
        return False
    boards, graph = value
    series_map, market = graph
    return _save_shared_data_snapshot(
        "leaderboard_page",
        {"boards": boards,
         "graph": {"series_map": series_map, "market": market}},
        data_date=data_date,
        source_meta={"source": "leaderboard_build", "schema_version": 10,
                     "top_n": 100, "days": 365, "member_count": len(boards.get("waiting", [])) +
                     len(boards.get("long", []))},
    )

# 進入正式名次所需的有效每日快照筆數。
# 用「快照筆數」而不是「加入後幾個日曆日」：遇到連假時可能過了三天
# 卻只有一筆快照，那種報酬率算得出來但不可信。
# 未達標的人仍然立刻出現在「排隊觀察中」，只是不佔正式名次——
# 目的是不讓人覺得「要等三天才能加入」，而是「已經加入、還在暖身」。
LEADERBOARD_MIN_SNAPSHOTS = 3

# 機器人組合的模擬參數。全部寫死並公開，讓人看得出結果是怎麼來的。
BOT_TOP_N = 10           # 每個推薦日納入前 10 名

BOT_HOLD_DAYS = 20       # D 方案最大持有天數

BOT_MAX_WEIGHT = 0.20    # 單一股票持倉權重上限 20%

BOT_SCORE_DROP_POINTS = 15.0  # 自持有後最高分回落 15 分視為大幅下降（實驗門檻）

BOT_STOP_LOSS_PCT = -20.0  # D 方案：單筆自買進價跌幅達 -20% 即停損

BOT_INITIAL_CAPITAL = 1_000_000.0  # 虛擬帳戶固定初始資產；不途中補資金

BOT_MODES = (("blackhorse", "黑馬"), ("radar", "雷達"), ("yaochi_00981a", "瑤池金母｜00981A 經理人"), ("manager_00403a", "張哲瑋｜00403A 經理人"))


def _simulate_yaochi_00981a(days=365):
    """瑤池金母：以 00981A 實際還原後價格走勢作為排行榜 PK 對手。"""
    q = get_realtime_stock("00981A", rng="1y") or {}
    dates = q.get("close_dates") or []
    closes = q.get("adj_closes") or q.get("closes") or []
    if len(dates) != len(closes) or len(dates) < 2:
        return None
    pairs = [(d, float(v)) for d, v in zip(dates, closes) if d is not None and v not in (None, 0)]
    if len(pairs) < 2:
        return None
    cutoff = taiwan_today() - timedelta(days=int(days))
    pairs = [(d, v) for d, v in pairs if d >= cutoff]
    if len(pairs) < 2:
        return None
    base = pairs[0][1]
    curve = [(d, (v / base - 1.0) * 100.0) for d, v in pairs]
    virtual_curve = [(d, BOT_INITIAL_CAPITAL * (1.0 + ret / 100.0)) for d, ret in curve]
    virtual_asset = virtual_curve[-1][1] if virtual_curve else BOT_INITIAL_CAPITAL
    latest = pairs[-1][1]
    holdings = [{
        "code": "00981A", "name": STOCK_NAME_MAP.get("00981A", "00981A"),
        "weight": 100.0, "pct": 0.0, "lots": 1,
        "first_pick": pairs[0][0], "days_left": 0, "etf_latest_price": latest,
    }]
    return {
        "curve": curve, "virtual_curve": virtual_curve,
        "initial_capital": BOT_INITIAL_CAPITAL, "virtual_asset": virtual_asset,
        "holdings": holdings, "history": [], "picks_days": len(curve),
        "invested_pct": 100.0, "cash_pct": 0.0,
        "strategy_code": "ETF00981A",
        "strategy_label": "00981A 實際績效線｜100% 持有主動統一台股增長",
    }


def _simulate_manager_etf(code, display_name, days=365):
    """主動 ETF 經理人參賽線：以 ETF 實際還原價格計算，不納入選股機器人規則。"""
    q = get_realtime_stock(code, rng="1y") or {}
    dates = q.get("close_dates") or []
    closes = q.get("adj_closes") or q.get("closes") or []
    if len(dates) != len(closes) or len(dates) < 2:
        return None
    pairs = [(d, float(v)) for d, v in zip(dates, closes) if d is not None and v not in (None, 0)]
    cutoff = taiwan_today() - timedelta(days=int(days))
    pairs = [(d, v) for d, v in pairs if d >= cutoff]
    if len(pairs) < 2:
        return None
    base = pairs[0][1]
    curve = [(d, (v / base - 1.0) * 100.0) for d, v in pairs]
    virtual_curve = [(d, BOT_INITIAL_CAPITAL * (1.0 + ret / 100.0)) for d, ret in curve]
    return {
        "curve": curve, "virtual_curve": virtual_curve,
        "initial_capital": BOT_INITIAL_CAPITAL,
        "virtual_asset": virtual_curve[-1][1] if virtual_curve else BOT_INITIAL_CAPITAL,
        "holdings": [{"code": code, "name": STOCK_NAME_MAP.get(code, code), "weight": 100.0, "pct": 0.0, "lots": 1, "first_pick": pairs[0][0], "days_left": 0, "etf_latest_price": pairs[-1][1]}],
        "history": [], "picks_days": len(curve), "invested_pct": 100.0, "cash_pct": 0.0,
        "strategy_code": code, "strategy_label": f"{display_name}｜100% 持有 {code}",
    }


def simulate_bot_portfolio(mode, days=365):
    """
    D 方案實驗版機器人：
      1) 每個推薦日取前 BOT_TOP_N 名；基準配置為等權，且單一股票權重上限 BOT_MAX_WEIGHT；
      2) 訊號消失（下一個有推薦紀錄的交易日不再位於前 N 名） -> 賣出；
      3) 分數自持有後最高分回落至少 BOT_SCORE_DROP_POINTS 分 -> 賣出；
      4) 單筆自買進價跌幅達 BOT_STOP_LOSS_PCT -> 停損賣出；
      5) 最多持有 BOT_HOLD_DAYS 個交易日 -> 到期賣出。

    這是「實驗規則」，不是宣告它一定比固定 20 日更好。排行榜目前以此
    作為 D 方案觀察線；成效資料累積後再比較 A/B/C/D。

    注意：pick_history 只保存前 N 名，因此「訊號消失」的定義是「在下一個
    有保存的推薦日不再出現在前 N 名」。如果中間沒有推薦快照，不自行推測。
    """
    if mode == "yaochi_00981a":
        return _simulate_yaochi_00981a(days=days)
    if mode == "manager_00403a":
        return _simulate_manager_etf("00403A", "張哲瑋｜00403A 經理人", days=days)

    picks = get_picks_since(mode, days=days) or []
    if not picks:
        return None

    by_date = {}
    for p in picks:
        d = p.get("date")
        if not d:
            continue
        by_date.setdefault(d, []).append(p)
    if not by_date:
        return None
    for d in list(by_date):
        by_date[d] = sorted(by_date[d], key=lambda x: (x.get("rank") or 999))[:BOT_TOP_N]

    # 每個推薦日的 top-N lookup，用於 D 方案的「訊號是否仍存在」與分數追蹤。
    daily_lookup = {}
    for d, items in by_date.items():
        daily_lookup[d] = {str(x.get("code") or "").strip(): x for x in items
                           if str(x.get("code") or "").strip()}

    codes = sorted({str(p["code"]).strip() for v in by_date.values() for p in v})
    if not codes:
        return None
    quotes = get_realtime_stocks_bulk(codes, workers=16, rng="1y") or {}

    series = {}
    for code in codes:
        q = quotes.get(code) or {}
        dates = q.get("close_dates") or []
        closes = q.get("adj_closes") or q.get("closes") or []
        if len(dates) != len(closes) or len(dates) < 2:
            continue
        series[code] = {d: c for d, c in zip(dates, closes) if c}
    if not series:
        return None

    all_days = sorted({d for m in series.values() for d in m})
    first_pick = min(by_date)
    trading_days = [d for d in all_days if d >= first_pick]
    if len(trading_days) < 2:
        return None
    idx = {d: i for i, d in enumerate(trading_days)}
    pick_days_sorted = sorted(d for d in by_date if d in idx)
    if not pick_days_sorted:
        return None

    # 每一筆 lot 先建立「最晚」到期日；再沿交易日往後走，讓 B/C 可以提前退出。
    lots = []
    for pick_day in pick_days_sorted:
        i0 = idx[pick_day]
        target_i = i0 + BOT_HOLD_DAYS
        for it in by_date[pick_day]:
            code = str(it["code"]).strip()
            if code not in series:
                continue
            lots.append({
                "code": code, "buy_i": i0, "target_i": target_i,
                "sell_i": None, "exit_reason": "",
                "name": it.get("name") or code, "pick_date": pick_day,
                "buy_score": _workbench_number(it.get("score")),
                "buy_rank": it.get("rank"),
                "buy_reason": (f"當日進入前 {BOT_TOP_N} 名"
                               + (f"（排名 #{int(it.get('rank'))}）" if str(it.get('rank') or '').isdigit() else "")),
                "peak_score": _workbench_number(it.get("score")),
            })
    if not lots:
        return None

    fee_rate = broker_fee(1_000_000) / 1_000_000
    curve, nav = [], 1.0
    open_lots = []
    # buy lots on their recommendation day; purchases affect returns from next trading day.
    lots_by_buy = {}
    for lot in lots:
        lots_by_buy.setdefault(lot["buy_i"], []).append(lot)

    for i in range(len(trading_days)):
        # Activate today's buys.
        for lot in lots_by_buy.get(i, []):
            open_lots.append(lot)

        if i == 0:
            continue
        today, prev = trading_days[i], trading_days[i - 1]
        rets = []
        survivors = []
        for lot in open_lots:
            if lot.get("sell_i") is not None:
                continue
            if not (lot["buy_i"] < i):
                survivors.append(lot)
                continue

            code = lot["code"]
            m = series.get(code) or {}
            buy_price = m.get(trading_days[lot["buy_i"]])
            today_price = m.get(today)
            # D10 停損：以這一筆 lot 的實際買進價為基準，跌幅達 -20% 當日收盤退出。
            if (lot.get("sell_i") is None and buy_price and today_price):
                try:
                    stop_ret = (float(today_price) / float(buy_price) - 1.0) * 100.0
                    if stop_ret <= BOT_STOP_LOSS_PCT:
                        lot["sell_i"] = i
                        lot["exit_reason"] = f"停損：自買進價 {stop_ret:.1f}%（門檻 {BOT_STOP_LOSS_PCT:.0f}%）"
                except (TypeError, ValueError, ZeroDivisionError):
                    pass

            # 尚未因停損退出的 lot 才繼續檢查後續訊號與分數。
            signal_state = None
            for d in pick_days_sorted:
                j = idx[d]
                if j <= lot["buy_i"]:
                    continue
                if j > i:
                    break
                signal_state = daily_lookup.get(d, {}).get(code)
                # 有一個後續推薦日即可判斷：有 -> 仍有訊號；無 -> 訊號消失。
                if signal_state is None:
                    lot["sell_i"] = i
                    lot["exit_reason"] = "訊號消失"
                    break

                score_now = _workbench_number(signal_state.get("score"))
                if score_now is not None:
                    if lot.get("peak_score") is None:
                        lot["peak_score"] = score_now
                    else:
                        lot["peak_score"] = max(float(lot["peak_score"]), float(score_now))
                    if (lot.get("peak_score") is not None and
                            float(lot["peak_score"]) - float(score_now) >= BOT_SCORE_DROP_POINTS):
                        lot["sell_i"] = i
                        lot["exit_reason"] = f"分數較持有後高點下降 {BOT_SCORE_DROP_POINTS:.0f} 分"
                        break

            if lot.get("sell_i") is None and i >= lot["target_i"]:
                lot["sell_i"] = i
                lot["exit_reason"] = f"持有 {BOT_HOLD_DAYS} 個交易日到期"

            a, b = m.get(prev), m.get(today)
            if not a or not b:
                # 行情缺口不拿不存在的價格推估；若今天是退出日，仍保留到下一次可驗證日。
                if lot.get("sell_i") is None:
                    survivors.append(lot)
                continue
            r = b / a - 1.0
            if i == lot["buy_i"] + 1:
                r -= fee_rate
            if lot.get("sell_i") == i:
                r -= fee_rate + (TAX_RATE_ETF if is_etf(code) else TAX_RATE_STOCK)
            # 賣出日當天仍計入到收盤退出，然後不再放回 survivors。
            rets.append((lot, r))
            if lot.get("sell_i") is None:
                survivors.append(lot)

        open_lots = survivors
        if rets:
            # 實際資金配置與畫面上的持股權重使用同一口徑：
            # 5 檔以上等權吃滿 100%；少於 5 檔時單檔最多 20%，
            # 因此不足 5 檔才會真的留下現金。
            active_codes = {lot["code"] for lot, _r in rets if lot.get("sell_i") is None or lot.get("sell_i") == i}
            if not active_codes:
                active_codes = {lot["code"] for lot, _r in rets}
            n_active = len(active_codes)
            target_weight = min(BOT_MAX_WEIGHT, 1.0 / n_active) if n_active else 0.0
            by_code = {}
            for lot, r in rets:
                by_code.setdefault(lot["code"], []).append(r)
            weighted_ret = 0.0
            for code, code_rets in by_code.items():
                # 同一檔若有多個歷史 lot，先取平均價格報酬，再套該檔目前權重，
                # 避免重複上榜造成同一股票重複吃到權重。
                code_ret = sum(code_rets) / len(code_rets)
                weighted_ret += target_weight * code_ret
            nav *= (1.0 + weighted_ret)
        curve.append((today, (nav - 1.0) * 100))

    virtual_curve = [(d, BOT_INITIAL_CAPITAL * (1.0 + ret / 100.0)) for d, ret in curve]
    virtual_asset = virtual_curve[-1][1] if virtual_curve else BOT_INITIAL_CAPITAL

    # 歷史操作帳本：每一筆 lot 都保留買入、賣出、持有天數、原因與淨報酬。
    # 這裡只整理模擬過程中「實際已退出」的 lot，不另造交易；虛擬資產本身
    # 仍以同一條 NAV 曲線計算，避免畫面上的歷史明細與資產數字使用不同口徑。
    last_i = len(trading_days) - 1
    history = []
    for lot in lots:
        sell_i = lot.get("sell_i")
        if sell_i is None or sell_i > last_i:
            continue
        code = lot["code"]
        m = series.get(code) or {}
        buy_i = lot.get("buy_i")
        if buy_i is None or buy_i >= len(trading_days) or sell_i >= len(trading_days):
            continue
        buy_date = trading_days[buy_i]
        sell_date = trading_days[sell_i]
        buy_p = m.get(buy_date)
        sell_p = m.get(sell_date)
        if not buy_p or not sell_p:
            continue
        # 以買入含費成本為分母，買賣費用按各自成交金額計算。
        buy_cost = buy_p * (1 + fee_rate)
        sell_tax_rate = TAX_RATE_ETF if is_etf(code) else TAX_RATE_STOCK
        sell_net = sell_p * (1 - fee_rate - sell_tax_rate)
        net_pct = (sell_net / buy_cost - 1) * 100
        history.append({
            "code": code, "name": lot.get("name") or code,
            "buy_date": buy_date, "sell_date": sell_date,
            "buy_price": float(buy_p), "sell_price": float(sell_p),
            "hold_days": max(0, sell_i - buy_i),
            "buy_score": lot.get("buy_score"),
            "buy_rank": lot.get("buy_rank"),
            "buy_reason": lot.get("buy_reason") or f"當日進入前 {BOT_TOP_N} 名",
            "exit_reason": lot.get("exit_reason") or "—",
            "return_pct": net_pct,
        })
    history.sort(key=lambda x: (x["sell_date"], x["buy_date"], str(x["code"])), reverse=True)

    # 最後交易日仍開放的部位；已退出 lot 不顯示為目前持股。
    merged = {}
    for lot in lots:
        sell_i = lot.get("sell_i")
        if sell_i is not None and sell_i <= last_i:
            continue
        m = series.get(lot["code"]) or {}
        buy_p = m.get(trading_days[lot["buy_i"]])
        now_p = m.get(trading_days[last_i])
        if not buy_p or not now_p:
            continue
        h = merged.setdefault(lot["code"], {
            "code": lot["code"], "name": lot["name"], "lots": 0,
            "pct_sum": 0.0, "first_pick": lot["pick_date"],
            "days_left": max(0, lot["target_i"] - last_i),
            "exit_reason": "",
        })
        h["lots"] += 1
        h["pct_sum"] += (now_p / buy_p - 1) * 100
        if lot["pick_date"] < h["first_pick"]:
            h["first_pick"] = lot["pick_date"]
        h["days_left"] = max(h["days_left"], max(0, lot["target_i"] - last_i))

    # D 方案的持倉顯示與實際 NAV 使用同一套配置口徑。
    # 5 檔以上：等權吃滿 100%；少於 5 檔：單檔最多 20%，不足部分才留現金。
    # 因此「目前只有 5 檔」時就是每檔 20%，不再出現 50% 股票＋50% 無來源現金的錯覺。
    holdings = []
    unique_count = len(merged)
    target_weight_pct = (min(BOT_MAX_WEIGHT, 1.0 / unique_count) * 100.0
                         if unique_count else 0.0)
    for h in merged.values():
        h["pct"] = h["pct_sum"] / h["lots"]
        h["weight"] = target_weight_pct
        h.pop("pct_sum")
        holdings.append(h)
    invested_pct = min(100.0, target_weight_pct * unique_count)
    cash_pct = max(0.0, 100.0 - invested_pct)
    holdings.sort(key=lambda x: (-x["weight"], -x["pct"]))

    return {
        "curve": curve, "virtual_curve": virtual_curve,
        "initial_capital": BOT_INITIAL_CAPITAL, "virtual_asset": virtual_asset,
        "holdings": holdings, "history": history, "picks_days": len(by_date),
        "invested_pct": invested_pct, "cash_pct": cash_pct,
        "strategy_code": "D10", "strategy_label": "前10名／5檔20%起等權配置（單股上限20%）／-20%停損／訊號消失或分數下降15分／20日到期，先到先賣",
    }


def _leaderboard_refresh_worker():
    """背景重算完整排行榜；失敗不影響目前已顯示的快照。"""
    try:
        started = time.monotonic()
        build_leaderboard(top_n=100, days=365, force_rebuild=True)
        print("⚡ 排行榜背景更新完成：%.1fs" % (time.monotonic() - started))
    except Exception as exc:
        print(f"⚠️ 排行榜背景更新失敗: {exc}")
    finally:
        with _leaderboard_refresh_lock:
            _leaderboard_refresh_state["thread"] = None


def _maybe_refresh_leaderboard_background(force=False):
    """最多每 5 分鐘啟動一次背景更新，避免多人同時重算。"""
    now = time.time()
    with _leaderboard_refresh_lock:
        thread = _leaderboard_refresh_state.get("thread")
        if thread is not None and thread.is_alive():
            return False
        last = float(_leaderboard_refresh_state.get("started_at") or 0)
        if not force and now - last < _LEADERBOARD_REFRESH_MIN_SECONDS:
            return False
        _leaderboard_refresh_state["started_at"] = now
        thread = threading.Thread(target=_leaderboard_refresh_worker,
                                  name="leaderboard-refresh", daemon=True)
        _leaderboard_refresh_state["thread"] = thread
        thread.start()
        print("⚡ 已啟動排行榜背景更新")
        return True


def _fresh_bot_rows_for_persisted_leaderboard(days=365, market=None):
    """持久化排行榜仍可沿用真人快照，但機器人必須每次重算，避免舊版10%權重被快取住。"""
    rows = []
    series_map = {}
    for bot_mode, bot_name in BOT_MODES:
        try:
            sim = simulate_bot_portfolio(bot_mode, days=days)
        except Exception as exc:
            print(f"⚠️ 持久排行榜機器人重算失敗 {bot_mode}: {exc}")
            continue
        if not sim or len(sim.get("curve") or []) < 2:
            continue
        curve = sim["curve"]
        recent = [(d,v) for d,v in curve if d >= taiwan_today()-timedelta(days=30)]
        m30 = None
        if len(recent)>=2:
            base=1+recent[0][1]/100
            if base: m30=((1+recent[-1][1]/100)/base-1)*100
        bot_mkt = market[-1][1] if market else None
        rows.append({
            "user_id":f"bot:{bot_mode}","nickname":bot_name,"holdings":len(sim.get("holdings") or []),
            "etf_holdings":0,"joined":curve[0][0],"show":True,"detail":None,
            "ret":curve[-1][1],"m30":m30,"mdd":max_drawdown(curve),"days":len(curve),
            "m30_days":len(recent),"excess":((curve[-1][1]-bot_mkt) if bot_mkt is not None else None),"mkt_ret":bot_mkt,"points":len(curve),"is_bot":(bot_mode not in {"yaochi_00981a", "manager_00403a"}),
            "is_manager":(bot_mode in {"yaochi_00981a", "manager_00403a"}),
            "bot_mode":bot_mode,"bot_holdings":sim.get("holdings") or [],"bot_history":sim.get("history") or [],
            "initial_capital":sim.get("initial_capital",BOT_INITIAL_CAPITAL),"virtual_asset":sim.get("virtual_asset"),
            "virtual_curve":sim.get("virtual_curve") or [],"invested_pct":sim.get("invested_pct",0.0),
            "cash_pct":sim.get("cash_pct",100.0),
            "bot_rule": (
                "00981A 實際績效線：100% 持有主動統一台股增長，作為『瑤池金母』PK 對手。"
                if bot_mode == "yaochi_00981a" else
                f"D10 方案：前 {BOT_TOP_N} 名；目前持股採等權配置，5 檔時每檔 20%，6～10 檔等權，"
                f"少於 5 檔才留現金；訊號消失／分數下降 {BOT_SCORE_DROP_POINTS:.0f} 分／-20% 停損／{BOT_HOLD_DAYS} 日到期。"
            ),
        })
        series_map[f"bot:{bot_mode}"]={"nickname":bot_name,"curve":curve}
    return rows,series_map


def leaderboard_season_info(today=None):
    """目前排行榜賽季：以自然季為單位，1/1、4/1、7/1、10/1 開新賽季。"""
    today = today or taiwan_today()
    q = (today.month - 1) // 3 + 1
    start_month = (q - 1) * 3 + 1
    start = date(today.year, start_month, 1)
    if q == 4:
        end = date(today.year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(today.year, start_month + 3, 1) - timedelta(days=1)
    return {
        "id": f"{today.year}Q{q}",
        "label": f"第 {q} 季｜{start:%Y/%m/%d}–{end:%Y/%m/%d}",
        "start": start,
        "end": end,
    }


def _rebase_period_curve(curve, start_date=None, days_window=None):
    pts = list(curve or [])
    if start_date is not None:
        pts = [(d, v) for d, v in pts if d >= start_date]
    if days_window is not None:
        cutoff = taiwan_today() - timedelta(days=int(days_window))
        pts = [(d, v) for d, v in pts if d >= cutoff]
    if len(pts) < 2:
        return []
    base = pts[0][1]
    if base <= -99.0:
        return []
    base_factor = 1 + base / 100.0
    return [(d, ((1 + v / 100.0) / base_factor - 1) * 100.0) for d, v in pts]


def _curve_volatility_and_stability(curve):
    """以每日 TWR 變動估算波動；只作顯示，不改變任何排名。"""
    pts = list(curve or [])
    if len(pts) < 3:
        return None, "資料不足"
    daily = []
    for (_d1, v1), (_d2, v2) in zip(pts, pts[1:]):
        a, b = 1 + v1 / 100.0, 1 + v2 / 100.0
        if a <= 0:
            continue
        daily.append((b / a - 1) * 100.0)
    if len(daily) < 2:
        return None, "資料不足"
    mean = sum(daily) / len(daily)
    variance = sum((x - mean) ** 2 for x in daily) / (len(daily) - 1)
    vol = variance ** 0.5
    # A/B/C/D 只描述波動區間，不參與排名；樣本越長越有參考價值。
    if vol < 1.0:
        grade = "A"
    elif vol < 1.8:
        grade = "B"
    elif vol < 2.8:
        grade = "C"
    elif vol < 4.0:
        grade = "D"
    else:
        grade = "E"
    return vol, grade


def _augment_leaderboard_period_metrics(boards, series_map, market):
    """把短／長／賽季的同口徑輔助指標補進既有快照；不改原始排名報酬。"""
    season = leaderboard_season_info()
    season_start = season["start"]
    market_short = _rebase_period_curve(market, days_window=30)
    market_long = _rebase_period_curve(market)
    market_season = _rebase_period_curve(market, start_date=season_start)

    def excess(curve, mkt):
        if not curve or not mkt:
            return None, None
        return curve[-1][1], mkt[-1][1]

    # long / short / waiting 是不同榜單，同一位參賽者可能同時出現在
    # long 與 short。賽季榜是「每位參賽者一筆」，不能直接把多個榜單串起來，
    # 否則同一人會被算兩次（甚至看起來像每位參賽者都有兩個名額）。
    # 每位參賽者只保留一筆；同一人同時出現在長線／短線不能在賽季重複計算。
    # 舊版這裡建立 seen 後又用同一個 seen 判斷，會讓所有 row 都被跳過，
    # 因而無法重新產生正確的 season_ret。
    unique_rows = {}
    for board_name in ("long", "short", "waiting", "season"):
        for r in (boards.get(board_name) or []):
            uid = str(r.get("user_id") or "").strip()
            if uid and uid not in unique_rows:
                unique_rows[uid] = r
    all_rows = list(unique_rows.values())
    for r in all_rows:
        uid = str(r.get("user_id") or "").strip()
        item = series_map.get(uid) or {}
        curve = item.get("curve") if isinstance(item, dict) else item
        curve = curve or []
        short_curve = _rebase_period_curve(curve, days_window=30)
        season_curve = _rebase_period_curve(curve, start_date=season_start)
        long_curve = list(curve)

        r["m30_mdd"] = max_drawdown(short_curve) if short_curve else None
        r["long_mdd"] = max_drawdown(long_curve) if long_curve else None
        r["season_mdd"] = max_drawdown(season_curve) if season_curve else None
        r["m30_vol"], r["m30_stability"] = _curve_volatility_and_stability(short_curve)
        r["long_vol"], r["long_stability"] = _curve_volatility_and_stability(long_curve)
        r["season_vol"], r["season_stability"] = _curve_volatility_and_stability(season_curve)

        sv, sm = excess(short_curve, market_short)
        lv, lm = excess(long_curve, market_long)
        qv, qm = excess(season_curve, market_season)
        r["m30_excess"] = (sv - sm) if sv is not None and sm is not None else None
        r["long_excess"] = (lv - lm) if lv is not None and lm is not None else None
        r["season_ret"] = qv
        r["season_mkt_ret"] = qm
        r["season_excess"] = (qv - qm) if qv is not None and qm is not None else None
        r["season_days"] = ((season_curve[-1][0] - season_curve[0][0]).days
                             if len(season_curve) >= 2 else 0)
        if short_curve:
            r["m30"] = short_curve[-1][1]
            r["m30_days"] = ((short_curve[-1][0] - short_curve[0][0]).days
                              if len(short_curve) >= 2 else 0)
        if long_curve:
            r["ret"] = long_curve[-1][1]
            r["days"] = ((long_curve[-1][0] - long_curve[0][0]).days
                          if len(long_curve) >= 2 else 0)

    season_scored = [r for r in all_rows
                     if r.get("season_ret") is not None
                     and (r.get("season_days") or 0) >= 1]
    boards["season"] = sorted(
        season_scored,
        key=lambda r: r.get("season_ret") if r.get("season_ret") is not None else -1e99,
        reverse=True,
    )
    boards["season"] = boards["season"][:100]
    boards["season_info"] = season
    return boards


def build_leaderboard(top_n=20, days=365, force_rebuild=False):
    """
    算出排行榜。分短線與長線兩榜，因為那本來就是兩種不同的能力——
    長期穩健和短期爆發硬塞進同一個排行，比的會變成誰先加入。

      短線榜：近 30 天報酬。所有人區間一致，最公平，新人也馬上有得比。
      長線榜：加入後的累積報酬。加得早的人天然佔優，所以一定要把
              參加天數列在旁邊，讓人自己判斷。

    不設「滿 N 天才能上榜」的門檻：一個要等一個月才看得到自己的功能，
    多數人第一天就放棄了。改成照實標示天數，天數太少的加註提醒——
    「顯示得夠清楚」比「擋住不讓進」好。
    """
    cache_key = (int(top_n), int(days))
    build_started = time.monotonic()
    now = time.time()
    with _leaderboard_cache_lock:
        cached = _leaderboard_cache.get(cache_key)
        if not force_rebuild and cached and now - cached["at"] < LEADERBOARD_CACHE_SECONDS:
            print("⏱️ 排行榜計算：記憶體快取 %.0fms" %
                  ((time.monotonic() - build_started) * 1000))
            return cached["value"]

    # 排行榜的內容只依賴已保存的每日組合快照與成員公開設定；
    # Render 重啟或切換 worker 後，先讀完整頁 payload，避免重新抓所有公開持股的一年行情。
    if not force_rebuild and cache_key in ((20, 365), (100, 365)):
        persisted = _load_persisted_leaderboard_page()
        if persisted:
            stored_boards, stored_graph = persisted["value"]
            # 網頁顯示前 20 名，但保留前 100 名給 get_my_rank_summary()，
            # 與原本排行榜頁面「前20顯示、前100個人摘要」的功能完全一致。
            # 先建立可修改的排行榜副本與曲線資料。
            # v144 這裡直接使用了尚未定義的 boards / series_map / market，
            # 在讀取持久化快照時會直接 NameError，造成排行榜或相關頁面 500。
            boards = {
                "long": (stored_boards.get("long") or [])[:int(top_n)],
                "short": (stored_boards.get("short") or [])[:int(top_n)],
                "waiting": stored_boards.get("waiting") or [],
            }
            series_map, market = stored_graph
            # 真人榜沿用持久化快照；機器人則強制重算，避免舊快照殘留舊版數據。
            # 卡住，即使程式已改成5檔20%也看不到。
            fresh_bots, fresh_bot_series = _fresh_bot_rows_for_persisted_leaderboard(days=days, market=market)
            for board_name in ("long", "short", "waiting"):
                boards[board_name] = [r for r in (boards.get(board_name) or []) if not str(r.get("user_id") or "").startswith("bot:")]
            if fresh_bots:
                boards["long"].extend(fresh_bots)
                boards["short"].extend([r for r in fresh_bots if r.get("m30") is not None])
                series_map.update(fresh_bot_series)
                boards["long"].sort(key=lambda r: (r.get("ret") is not None, r.get("ret") or -1e99), reverse=True)
                boards["short"].sort(key=lambda r: (r.get("m30") is not None, r.get("m30") or -1e99), reverse=True)
                boards["long"] = boards["long"][:int(top_n)]
                boards["short"] = boards["short"][:int(top_n)]
            _augment_leaderboard_period_metrics(boards, series_map, market)
            value = (boards, (series_map, market))
            with _leaderboard_cache_lock:
                _leaderboard_cache[cache_key] = {
                    "at": now, "value": value, "source": "persisted",
                    "data_date": persisted.get("data_date"),
                }
            print("⚡ 排行榜改讀 Supabase 真人快照＋重新計算機器人（資料日 %s）；耗時 %.0fms" %
                  (persisted.get("data_date") or "未標日期", (time.monotonic() - build_started) * 1000))
            return value

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT user_id, nickname, joined_on, "
                    "COALESCE(show_holdings, FALSE) FROM leaderboard_members")
        members = cur.fetchall()
        cur.close()
    except Exception as e:
        print(f"❌ 讀取排行榜失敗: {e}")
        # 回傳結構必須跟正常情況一致，少一層會讓呼叫端拋 ValueError、
        # 整頁 500，而前端只看得到「載入失敗」，完全看不出真正原因。
        return {"long": [], "short": [], "season": [], "waiting": []}, ({}, [])
    finally:
        release_db_connection(conn)

    if not members:
        return {"long": [], "short": [], "season": [], "waiting": []}, ({}, [])

    # 同一次排行榜計算中，持股資料只讀一次；原本公開持股成員會在
    # 收集行情、整理公開摘要、計算持股檔數時重複查詢資料庫。
    positions_map = {
        str(m[0]): merge_positions(get_positions(m[0]))
        for m in members
    }

    # 先收集所有要公開持股的成員的代號，一次並行抓完報價
    open_uids = [m[0] for m in members if m[3]]
    codes = set()
    for uid in open_uids:
        codes |= {p["code"] for p in positions_map.get(str(uid), [])}
    # 最佳持股要看加入日後的歷史價格，不能只抓預設的近 3 個月。
    # 1 年足以涵蓋一般排行榜成員的加入期間；超過期間者會顯示資料不足，
    # 不用買進成本混算成另一種口徑。
    prices = (get_realtime_stocks_bulk(list(codes), workers=16, rng="1y")
              if codes else {})
    inst = dict(_t86_cache.get("data") or {}) if codes else {}
    ind_map = get_industry_map() or {} if codes else {}

    rows, series_map, market = [], {}, []
    for uid, nick, joined, show in members:
        snaps = get_portfolio_snapshots(uid, days=days)
        history = []
        latest_curve = portfolio_return_curve(uid, snaps, refresh_prices=True, segments=history)
        curve = _rebase_period_curve(latest_curve, start_date=joined)
        # Preserve dated evidence even for a member whose current interval is too short to rank.
        series_map[str(uid)] = {
            "nickname": str(nick), "curve": curve, "history": history,
            "snapshot_days": [row["date"] for row in snaps], "joined": joined,
        }
        mk = taiex_series(snaps, since=curve[0][0]) if len(curve) >= 2 else []
        if not market:
            market = taiex_series(snaps)

        member_positions = positions_map.get(str(uid), [])
        etf_holdings = sum(1 for position in member_positions
                           if is_etf(position.get("code")))
        holds = (summarize_member_holdings(
            uid, prices, inst,
            positions=member_positions, ind_map=ind_map,
            joined_on=joined)
                 if show else None)
        base = {
            "user_id": str(uid),
            "nickname": nick,
            "holdings": len(member_positions),
            "etf_holdings": etf_holdings,
            "joined": joined,
            "show": show,
            "detail": holds,
        }
        if len(curve) < 2:
            rows.append({**base, "ret": None, "days": 0, "mdd": None,
                         "excess": None, "m30": None, "m30_days": 0,
                         "points": len(curve)})
            continue

        # 近 30 天實際涵蓋幾天，用來標示樣本夠不夠
        cutoff = taiwan_today() - timedelta(days=30)
        seg = [d for d, _v in curve if d >= cutoff]
        m30_days = (seg[-1] - seg[0]).days if len(seg) >= 2 else 0

        rows.append({
            **base,
            "ret": curve[-1][1],
            "days": (curve[-1][0] - curve[0][0]).days,
            "mdd": max_drawdown(curve),
            "excess": (curve[-1][1] - mk[-1][1]) if mk else None,
            "mkt_ret": mk[-1][1] if mk else None,
            # 與持股頁「1 月」同一套算法（串接所有已確認區間），兩邊數字才會一致
            "m30": _leaderboard_m30(snaps, latest_curve, history, joined, curve),
            "m30_days": m30_days,
            "points": len(curve),
        })

    # 機器人組合：讓使用者看得出「我自己操作，比無腦跟著推薦買還好嗎」。
    #
    # 條件刻意跟真人一致：同樣扣手續費與證交稅、同樣用時間加權報酬。
    # 但仍要標示為模擬，因為它沒有滑價、沒有零股限制，
    # 也不會因為看到跌 5% 就手癢賣掉——那些是真人才有的摩擦。
    for bot_mode, bot_name in BOT_MODES:
        try:
            sim = simulate_bot_portfolio(bot_mode, days=days)
        except Exception as exc:
            print(f"⚠️ 機器人組合模擬失敗 {bot_mode}: {exc}")
            continue
        if not sim or len(sim["curve"]) < 2:
            continue
        bot_curve = sim["curve"]
        bot_ret = bot_curve[-1][1]
        # 近 30 天：與真人同一套口徑，取 30 天前那一點當基準重新換算
        cutoff = taiwan_today() - timedelta(days=30)
        recent = [(d, v) for d, v in bot_curve if d >= cutoff]
        bot_m30 = None
        if len(recent) >= 2:
            base = 1 + recent[0][1] / 100
            if base:
                bot_m30 = ((1 + recent[-1][1] / 100) / base - 1) * 100
        # 用既有的 max_drawdown，不要自己算——它回傳的是正數，
        # 顯示端寫的是 f'-{mdd:.1f}%'，自己算成負數會顯示成 "--3.2%"。
        # 口徑也必須跟真人一致，否則兩邊的回檔不能直接比較。
        mdd = max_drawdown(bot_curve)
        # 欄位要跟真人列完全一致：顯示端有幾處是直接索引 r["days"]、
        # r["m30_days"]、r["excess"]，缺一個就 KeyError，整個排行榜頁 500。
        # 這正是加入機器人後排行榜進不去的原因。
        bot_mkt = market[-1][1] if market else None
        rows.append({
            "user_id": f"bot:{bot_mode}",
            "nickname": bot_name,
            "holdings": len(sim["holdings"]),
            "etf_holdings": 0,
            "joined": bot_curve[0][0],
            "show": True,
            "detail": None,
            "ret": bot_ret,
            "m30": bot_m30,
            "mdd": mdd,
            "days": len(bot_curve),
            "m30_days": len(recent),
            "excess": (bot_ret - bot_mkt) if bot_mkt is not None else None,
            "mkt_ret": bot_mkt,
            "points": len(bot_curve),
            "is_bot": (bot_mode not in {"yaochi_00981a", "manager_00403a"}),
            "is_manager": (bot_mode in {"yaochi_00981a", "manager_00403a"}),
            "bot_mode": bot_mode,
            "bot_holdings": sim["holdings"],
            "bot_history": sim.get("history") or [],
            "initial_capital": sim.get("initial_capital", BOT_INITIAL_CAPITAL),
            "virtual_asset": sim.get("virtual_asset"),
            "virtual_curve": sim.get("virtual_curve") or [],
            "invested_pct": sim.get("invested_pct", 0.0),
            "cash_pct": sim.get("cash_pct", 100.0),
            "bot_rule": (
                "00981A 實際績效線：100% 持有主動統一台股增長，作為『瑤池金母』PK 對手。"
                if bot_mode == "yaochi_00981a" else
                f"D10 方案：每個推薦日納入前 {BOT_TOP_N} 名；5 檔時每檔 20%，6～10 檔等權配置，不足 5 檔才保留現金；"
                f"訊號消失或分數自持有後高點下降 {BOT_SCORE_DROP_POINTS:.0f} 分即賣出，"
                f"最晚持有 {BOT_HOLD_DAYS} 個交易日；已扣手續費與證交稅。"
                f"共 {sim['picks_days']} 個推薦日。"
            ),
        })
        series_map[f"bot:{bot_mode}"] = {"nickname": bot_name, "curve": bot_curve}

    boards_for_metrics = {"long": [], "short": [], "waiting": []}
    # 快照筆數不足的先留在排隊區。算得出報酬不代表那個報酬可信——
    # 兩個資料點就排進正式榜，會讓剛加入的人壓在累積很久的人上面。
    scored = [r for r in rows
              if r["ret"] is not None
              and (r.get("points") or 0) >= LEADERBOARD_MIN_SNAPSHOTS]
    long_all = sorted(scored, key=lambda r: r["ret"], reverse=True)
    short_all = sorted([r for r in scored if r["m30"] is not None],
                       key=lambda r: r["m30"], reverse=True)
    short_board = short_all[:top_n]
    waiting = [r for r in rows
               if r["ret"] is None
               or (r.get("points") or 0) < LEADERBOARD_MIN_SNAPSHOTS]
    value_boards = {"long": long_all, "short": short_board, "waiting": waiting}
    _augment_leaderboard_period_metrics(value_boards, series_map, market)
    long_all = leaderboard_verified_long_rows(long_all, series_map, market)
    value_boards["long"] = long_all[:top_n]
    value = (value_boards, (series_map, market))
    data_date = _leaderboard_data_date(series_map, market)
    with _leaderboard_cache_lock:
        _leaderboard_cache[cache_key] = {
            "at": time.time(), "value": value, "source": "computed",
            "data_date": data_date,
        }
    if cache_key in ((20, 365), (100, 365)) and data_date:
        persisted_value = (
            {"long": long_all[:100], "short": short_all[:100],
             "season": value_boards.get("season") or [], "waiting": waiting},
            (series_map, market),
        )
        saved_page = _save_persisted_leaderboard_page(
            persisted_value, data_date=data_date)
        season_scores = [row["season_ret"] for row in value_boards.get("season", []) if row.get("season_ret") is not None]
        top_season = f"{max(season_scores):.2f}%" if season_scores else "無"
        historical_count = sum(len(entry.get("history") or []) for entry in series_map.values())
        print(f"排行榜完整頁快照{'已保存' if saved_page else '保存失敗'}（資料日 {data_date}；"
              f"賽季最高 {top_season}；已保存 {historical_count} 段可核對歷史）", flush=True)
    print("⏱️ 排行榜計算：完整計算 %.0fms" %
          ((time.monotonic() - build_started) * 1000))
    return value


def get_portfolio_snapshots(user_id, days=120):
    """取近 N 天的組合快照，依日期由舊到新排序（畫圖要正序）。

    欄位是 REAL，正式站的連線只回 6 位有效數字（155,834.33 → 155,834），
    差那幾毛會讓賣出日的成本對不起來、整天被當成無法核對，所以一律轉成雙精度再讀。"""
    if str(user_id).strip() == demo_mode.UID:
        return [dict(row) for row in _demo_portfolio_history()[-days:]]
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT snapshot_date, total_value::double precision, total_cost::double precision,
                   taiex_close::double precision
            FROM portfolio_snapshots WHERE user_id = %s
            ORDER BY snapshot_date DESC LIMIT %s
            """,
            (str(user_id).strip(), days),
        )
        rows = cursor.fetchall()
        cursor.close()
        rows.reverse()
        return [{"date": r[0], "value": r[1], "cost": r[2], "taiex": r[3]} for r in rows]
    except Exception as e:
        print(f"❌ 讀取組合快照失敗: {e}")
        return []
    finally:
        release_db_connection(conn)


def get_all_position_user_ids():
    """回傳目前有持股紀錄的所有 user_id，供每日快照 cron 逐一處理。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT user_id FROM positions ORDER BY user_id")
        ids = [r[0] for r in cursor.fetchall()]
        cursor.close()
        return ids
    except Exception as e:
        print(f"❌ 讀取持股使用者清單失敗: {e}")
        return []
    finally:
        release_db_connection(conn)


def get_missing_portfolio_snapshot_user_ids(snapshot_date=None):
    """找出有持股但指定資料日尚未保存 portfolio snapshot 的使用者。

    每日快照可能在某一位使用者處理後逾時或失敗，checkpoint 會讓下一次從
    中間續跑；若工作最後被標成完成，仍要能辨識漏掉的 user，不能把「完成」
    當成所有使用者都已保存。
    """
    snapshot_date = snapshot_date or taiwan_today()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT DISTINCT p.user_id
            FROM positions p
            LEFT JOIN portfolio_snapshots s
              ON s.user_id = p.user_id AND s.snapshot_date = %s
            WHERE s.user_id IS NULL
            ORDER BY p.user_id
        """, (snapshot_date,))
        ids = [r[0] for r in cursor.fetchall()]
        cursor.close()
        return ids
    except Exception as e:
        print(f"⚠️ 檢查缺少每日組合快照失敗: {e}")
        # 檢查失敗時不捏造「完整」；回傳 None 讓呼叫端保守維持既有狀態。
        return None
    finally:
        release_db_connection(conn)


def get_all_watchlist_user_ids():
    """回傳有自選股的所有 user_id，供每日評分快照 cron 逐一處理。"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT user_id FROM watchlists ORDER BY user_id")
        ids = [r[0] for r in cursor.fetchall()]
        cursor.close()
        return ids
    except Exception as e:
        print(f"❌ 讀取自選股使用者清單失敗: {e}")
        return []
    finally:
        release_db_connection(conn)

PORTFOLIO_ONE_MONTH_DAYS = 30


def _portfolio_raw_rows(pts, return_curve=None, verified_segments=None):
    """把「已確認區間」的報酬曲線對回快照日期；持股頁、組合走勢圖與排行榜共用。"""
    by_date = {day: (index, value)
               for index, segment in enumerate(verified_segments or [return_curve or []])
               for day, value in segment}
    raw = []
    for session, point in enumerate(pts):
        day = point["date"]
        if day not in by_date:
            continue
        segment, value = by_date[day]
        raw.append({"date": day, "port": value, "taiex": point.get("taiex") or None,
                    "segment": segment, "session": session})
    return raw


def _portfolio_chain_rows(rows):
    """把分段的報酬曲線串成一條連續曲線，以第一列為 0%。回傳 [(日期, 組合%, 加權%或None)]。

    組合只串接可核對的區間；加權指數一律是「那天收盤 ÷ 第一天收盤」，不跟著分段，
    否則組合斷開那天的大盤漲跌會被漏掉，和證交所的數字對不起來。
    某一天缺大盤收盤時只讓那一天的加權空白。"""
    norm, groups = [], []
    for row in rows:
        if not groups or row["segment"] != groups[-1][0]["segment"]:
            groups.append([])
        groups[-1].append(row)
    portfolio_growth = 1.0
    tbase = next((r["taiex"] for r in rows if r["taiex"]), None)
    for group in groups:
        pbase = 1 + group[0]["port"] / 100
        for row in group:
            port = (portfolio_growth * ((1 + row["port"] / 100) / pbase) - 1) * 100
            market = None
            if tbase and row["taiex"] is not None:
                market = (row["taiex"] / tbase - 1) * 100
            norm.append((row["date"], round(port, 3), None if market is None else round(market, 3)))
        portfolio_growth = 1 + norm[-1][1] / 100
    return norm


def _portfolio_skipped_days(rows):
    """這段期間有幾天紀錄對不起來、組合報酬沒算進去（曲線分段處跨掉的快照天數）。"""
    return sum(b["session"] - a["session"] for a, b in zip(rows, rows[1:]) if a["segment"] != b["segment"])


def portfolio_window_return(snapshots, return_curve=None, verified_segments=None,
                            days=PORTFOLIO_ONE_MONTH_DAYS, since=None):
    """近 N 個日曆天的組合報酬（%）。和持股頁「1 月」是同一個算法，兩邊數字一定相同。"""
    pts = [s for s in snapshots if s.get("value") and s["value"] > 0]
    if len(pts) < 2:
        return None
    cutoff_day = taiwan_today() - timedelta(days=days)
    rows = [row for row in _portfolio_raw_rows(pts, return_curve, verified_segments)
            if row["date"] >= cutoff_day and (since is None or row["date"] >= since)]
    if len(rows) < 2:
        return None
    return _portfolio_chain_rows(rows)[-1][1]


def leaderboard_month_info(today=None):
    today = today or taiwan_today()
    start = date(today.year, today.month, 1)
    end = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    return {"id": f"{today.year}-{today.month:02d}", "label": f"{today.year}/{today.month:02d} 月榜", "start": start, "end": end}


def _build_current_month_board(base_boards, series_map, market, today=None):
    today = today or taiwan_today()
    info = leaderboard_month_info(today); start = info["start"]; unique = {}
    for bn in ("long", "short", "season", "waiting"):
        for r in (base_boards.get(bn) or []):
            uid=str(r.get("user_id") or "").strip()
            if uid and uid not in unique: unique[uid]=dict(r)
    def pr(curve):
        pts=[]
        for d,v in (curve or []):
            dd=_leaderboard_date(d)
            if dd is not None and dd <= today and v is not None: pts.append((dd,float(v)))
        pts.sort(); inside=[x for x in pts if x[0]>=start]; before=[x for x in pts if x[0]<start]
        if not inside: return None,0
        base=before[-1][1] if before else inside[0][1]; end=inside[-1][1]
        try: return ((1+end/100)/(1+base/100)-1)*100,len(inside)
        except ZeroDivisionError: return None,len(inside)
    mr,_=pr(market); rows=[]
    for uid,row in unique.items():
        item=series_map.get(uid) or {}; curve=item.get("curve") if isinstance(item,dict) else item
        ret,days=pr(curve)
        if ret is None or days<1: continue
        rr=dict(row); rr.update(month_ret=ret,month_days=days,month_mkt_ret=mr,month_excess=(ret-mr) if mr is not None else None); rows.append(rr)
    rows.sort(key=lambda x:x.get("month_ret",-1e99),reverse=True)
    return rows[:100],info
