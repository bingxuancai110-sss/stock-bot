"""成就勳章。"""
import threading
import time
from db_core import get_db_connection, release_db_connection
from flask import jsonify, request
from institutional_flows import _refresh_in_thread
from leaderboard_data import get_portfolio_snapshots, portfolio_return_curve
from page_caches import _web_fragment_cache_clear
from page_shell import respond_page
from position_records import get_realized_trades
from positions_store import get_positions, merge_positions
from price_history import next_taiwan_trading_day
from shared_snapshots import (
    _load_shared_data_snapshot, _load_shared_data_snapshots_bulk, _save_shared_data_snapshot,
)
from stock_quotes import get_realtime_stocks_bulk, short_company_name, stock_display_name
from trade_charts import _positions_fee_settings, net_profit
from tw_calendar import is_twse_trading_day, taiwan_today
from user_accounts import current_web_csrf_token, is_admin, valid_web_csrf
from web_app import app, web_login_required


_MEDALS_MEMO = {}

_MEDALS_BUILDING = {}  # {uid: 正在算的鎖}；同一個人同時只算一份

_MEDALS_BUILDING_LOCK = threading.Lock()


def _unrealized(uid, positions):
    """現在全部賣掉會賺賠多少，和持股頁同一個算法；缺任何一檔股價就回 None。"""
    merged = merge_positions(positions)
    try:
        prices = get_realtime_stocks_bulk([p["code"] for p in merged]) if merged else {}
        discount, min_fee = _positions_fee_settings(uid)
        nets = [net_profit(p["code"], p["shares"], p["cost"], (prices.get(p["code"]) or {}).get("close"),
                           p.get("lots"), discount, min_fee)[0] for p in merged]
    except Exception as e:
        print(f"⚠️ 勳章未實現損益讀取失敗：{type(e).__name__}", flush=True)
        return None
    return sum(nets) if nets and None not in nets else None


def _medal_fresh(uid):
    """兩分鐘內算好的那份：(算好的時間, 哪一天, 結果, 收盤紀錄第一天)；沒有就回 None。"""
    saved = _MEDALS_MEMO.get(uid)
    return saved if saved and time.monotonic() - saved[0] <= 120 and saved[1] == taiwan_today() else None


def _build_medals(uid):
    """從全部紀錄重算一次，並留一份在資料庫，下次開頁先給他看。"""
    import medals
    with _MEDALS_BUILDING_LOCK:
        building = _MEDALS_BUILDING.setdefault(uid, threading.Lock())
    with building:
        saved = _medal_fresh(uid)
        if saved:
            return saved
        today = taiwan_today()
        snapshots, segments = get_portfolio_snapshots(uid, days=1095), []
        portfolio_return_curve(uid, snapshots, segments=segments)
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                WITH ends AS (SELECT MAX(snapshot_date) AS day FROM leaderboard_rank_snapshots
                              WHERE board = 'month' GROUP BY date_trunc('month', snapshot_date))
                SELECT r.snapshot_date, r.rank, (SELECT COUNT(*) FROM leaderboard_rank_snapshots a
                                                 WHERE a.board = 'month' AND a.snapshot_date = r.snapshot_date)
                FROM leaderboard_rank_snapshots r JOIN ends ON ends.day = r.snapshot_date
                WHERE r.board = 'month' AND r.user_id = %s""", (str(uid).strip(),))
            ranks = [row for row in cur.fetchall() if next_taiwan_trading_day(row[0]).month != row[0].month and row[0] <= today]
            cur.close()
        finally:
            release_db_connection(conn)
        positions = get_positions(uid)
        results = medals.evaluate(today, snapshots, segments, positions, get_realized_trades(uid, limit=5000),
                                  ranks, lambda code: short_company_name(stock_display_name(code)), is_twse_trading_day,
                                  unrealized=_unrealized(uid, positions))
        saved = (time.monotonic(), today, results, snapshots[0]["date"] if snapshots else None)
        while len(_MEDALS_MEMO) >= 32:
            _MEDALS_MEMO.pop(next(iter(_MEDALS_MEMO)), None)
        _MEDALS_MEMO[uid] = saved
        _save_shared_data_snapshot(medals.LAST_KEY + medals.scope(uid), medals.pack(results, saved[3]), data_date=today,
                                   source_meta={"kind": "medals_last"})
        return saved


def _last_medals(uid):
    """上次算好的那份 (結果, 收盤紀錄第一天)；沒有、或勳章改版過就回 None。"""
    import medals
    row = _load_shared_data_snapshot(medals.LAST_KEY + medals.scope(uid), max_age_seconds=60 * 86400) or {}
    return medals.unpack(row.get("payload"))


def _medal_items(uid, saved=None):
    """這個人的全部勳章：(清單, 收盤紀錄第一天)；解鎖過哪些另外讀。"""
    import medals
    saved = saved or _medal_fresh(uid) or _build_medals(uid)
    seen = _load_shared_data_snapshot(medals.SEEN_KEY + medals.scope(uid), max_age_seconds=20 * 366 * 86400) or {}
    return medals.payload(saved[2], set((seen.get("payload") or {}).get("ids") or [])), saved[3]


def _medal_wear(uid, items=None):
    """身上換了哪些獎勵；有給 items 就順便核對，不再擁有的拿下來。"""
    import medals
    key = medals.WEAR_KEY + medals.scope(uid)
    saved = _load_shared_data_snapshot(key, max_age_seconds=20 * 366 * 86400) or {}
    wear = (saved.get("payload") or {}).get("wear") or {}
    # 創作者專屬那款不靠勳章：只給管理員帳號，沒選過就是換上；其他人就算存了也拿不到。
    creator = {"creator": wear.get("creator", medals.CREATOR_LOOK)} if is_admin(uid) else {}
    wear = {k: v for k, v in wear.items() if k != "creator"}
    if items is None:
        return {**wear, **creator}
    kept = medals.allowed(wear, items)
    # 一枚都沒有多半是紀錄暫時讀不到，不要因此把換好的東西清掉。
    if kept != wear and any(i["got"] for i in items) and _save_medal_wear(uid, {**kept, **creator}):
        print("🏅 勳章獎勵：不再擁有的已拿下", flush=True)
    return {**kept, **creator}


def _save_medal_wear(uid, wear):
    import medals
    saved = _save_shared_data_snapshot(medals.WEAR_KEY + medals.scope(uid), {"wear": wear}, data_date=taiwan_today(),
                                       source_meta={"kind": "medals_wear"})
    if saved:
        _web_fragment_cache_clear("leaderboard")
    return saved


def _medal_name_looks(user_ids):
    """排行榜上每個人的名字樣式；讀不到就照原本的樣子，不影響排行榜。"""
    import medals
    keys = {medals.WEAR_KEY + medals.scope(user_id): user_id for user_id in user_ids if user_id}
    try:
        rows = _load_shared_data_snapshots_bulk(sorted(keys), max_age_seconds=20 * 366 * 86400) or {}
    except Exception as e:
        print(f"⚠️ 名字樣式讀取失敗：{type(e).__name__}", flush=True)
        return {}
    return {keys[key]: medals.name_look((row or {}).get("payload")) for key, row in rows.items() if key in keys}


@app.get("/web/medals")
@web_login_required
def web_medals(uid):
    """成就勳章：從「更多」進來的勳章牆。先給上次算好的，背景重算好再由畫面用 ready=1 來拿。"""
    import medals
    fresh = _medal_fresh(uid)
    if request.args.get("ready") and not fresh:
        return "", 204, {"Cache-Control": "no-store"}
    last = None if fresh else _last_medals(uid)
    if last:
        _refresh_in_thread(lambda: _build_medals(uid))
        items, since = _medal_items(uid, (0, None, *last))
        wear = _medal_wear(uid)  # 舊的清單不能拿來判斷身上的獎勵還算不算數
    else:
        items, since = _medal_items(uid, fresh)
        wear = _medal_wear(uid, items)
    return respond_page("成就勳章", medals.render_page(items, uid, current_web_csrf_token(), since, wear, pending=bool(last)), "more")


@app.get("/web/api/medals/new")
@web_login_required
def web_medals_new(uid):
    """收盤後第一次打開今日頁時問一次：有沒有剛達標、還沒看過解鎖動畫的勳章。"""
    import medals
    items, _ = _medal_items(uid)
    return jsonify(scope=medals.scope(uid), csrf=current_web_csrf_token(), total=len(items),
                   got=sum(1 for i in items if i["got"] and not i["fresh"]),
                   sets=medals.sets(items), names=medals.REWARD_NAMES, wear=_medal_wear(uid, items),
                   medals=[i for i in items if i["fresh"]]), 200, {"Cache-Control": "no-store"}


@app.post("/web/api/medals/seen")
@web_login_required
def web_medals_seen(uid):
    """記下看過解鎖動畫的勳章；只收真的達標的。"""
    import medals
    if not valid_web_csrf(uid):
        return jsonify(error="安全驗證失敗"), 403
    asked, (items, _) = set(request.form.get("ids", "").split(",")), _medal_items(uid)
    ids = [i["id"] for i in items if i["got"] and (not i["fresh"] or i["id"] in asked)]
    if any(i["fresh"] and i["id"] in asked for i in items):
        if not _save_shared_data_snapshot(medals.SEEN_KEY + medals.scope(uid), {"ids": ids}, data_date=taiwan_today(),
                                          source_meta={"kind": "medals_seen"}):
            return jsonify(error="暫時存不起來"), 503
    return jsonify(ok=True)


@app.route("/web/api/medals/wear", methods=["GET", "POST"])
@web_login_required
def web_medals_wear(uid):
    """集滿一套送的獎勵：看現在換了哪些、換上或拿下一樣。只收真的集滿的那幾套。"""
    import medals
    if request.method == "GET":
        return jsonify(wear=_medal_wear(uid)), 200, {"Cache-Control": "no-store"}
    if not valid_web_csrf(uid):
        return jsonify(error="安全驗證失敗"), 403
    kind, key = request.form.get("kind", ""), request.form.get("id", "")
    if kind == "creator":
        if not is_admin(uid) or key not in ("", medals.CREATOR_LOOK):
            return jsonify(error="這一款是創作者專屬"), 403
        wear = {**_medal_wear(uid), "creator": key}
        if not _save_medal_wear(uid, wear):
            return jsonify(error="暫時存不起來"), 503
        return jsonify(wear=wear)
    items, _ = _medal_items(uid)
    if kind not in medals.REWARD_KINDS or (key and not medals.allowed({kind: key}, items)):
        return jsonify(error="這一套還沒集滿"), 400
    wear = _medal_wear(uid, items)
    creator = {"creator": wear.pop("creator")} if "creator" in wear else {}
    if creator and key and kind in ("bg", "line"):
        creator["creator"] = ""  # 換上別套的主卡或走勢線，創世就先收起來
    wear = {**{k: v for k, v in {**wear, kind: key}.items() if v}, **creator}
    if not _save_medal_wear(uid, wear):
        return jsonify(error="暫時存不起來"), 503
    return jsonify(wear=wear)
