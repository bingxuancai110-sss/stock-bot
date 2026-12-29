"""買賣紀錄讀取：異動紀錄、已實現損益，以及同日更正的過濾。"""
from datetime import date, datetime
from db_core import get_db_connection, release_db_connection



def get_realized_trades(user_id, limit=100, code=None, month=None):
    """
    回傳已實現損益紀錄，依賣出日期新到舊排序。
    code：只看某一檔；month：只看某個月（格式 YYYY-MM）。
    兩者都用條件式組裝 SQL，不用「%s IS NULL OR …」——
    psycopg2 無法推斷那種寫法的參數型別，會直接丟型別錯誤，
    而錯誤被 except 吃掉後只回空清單，表面上看起來像「沒有紀錄」。
    """
    where, params = ["user_id = %s"], [str(user_id).strip()]
    if code:
        where.append("code = %s")
        params.append(str(code).strip())
    if month:
        where.append("to_char(sold_on, 'YYYY-MM') = %s")
        params.append(str(month).strip())
    params.append(limit)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT code, shares, buy_cost, sell_price, realized_pl,
                   realized_pct, bought_on, sold_on, fee, tax, sell_reason
            FROM realized_trades WHERE {' AND '.join(where)}
            ORDER BY sold_on DESC, id DESC LIMIT %s
            """,
            tuple(params),
        )
        rows = cursor.fetchall()
        cursor.close()
        trades = [
            {"code": r[0], "shares": r[1], "buy_cost": r[2], "sell_price": r[3],
             "realized_pl": r[4], "realized_pct": r[5],
             "bought_on": r[6], "sold_on": r[7],
             "fee": r[8], "tax": r[9], "sell_reason": r[10]}
            for r in rows
        ]
        # 同日 +23 / -23 這類誤操作產生的 realized trade 也不應出現在交易紀錄。
        return _filter_voided_same_day_realized_trades(user_id, trades)
    except Exception as e:
        print(f"❌ 讀取已實現損益失敗: {e}")
        return []
    finally:
        release_db_connection(conn)


def summarize_trades(trades):
    """
    交易紀錄的統計摘要。只算有損益數字的那些。

    盈虧比（平均獲利 ÷ 平均虧損）比勝率更值得看：
    勝率七成但每次小賺、輸一次全吐回去，長期仍是虧的。
    兩個數字要一起看才知道這套做法能不能持續。
    """
    priced = [t for t in trades if t["realized_pl"] is not None]
    if not priced:
        return None

    wins = [t for t in priced if t["realized_pl"] > 0]
    losses = [t for t in priced if t["realized_pl"] < 0]
    total_pl = sum(t["realized_pl"] for t in priced)
    avg_win = (sum(t["realized_pl"] for t in wins) / len(wins)) if wins else 0
    avg_loss = (abs(sum(t["realized_pl"] for t in losses)) / len(losses)) if losses else 0
    hold = [(t["sold_on"] - t["bought_on"]).days
            for t in priced if t["bought_on"] and t["sold_on"]]
    costs = sum((t.get("fee") or 0) + (t.get("tax") or 0) for t in priced)

    return {
        "count": len(priced),
        "total_pl": total_pl,
        "wins": len(wins), "losses": len(losses),
        "win_rate": len(wins) / len(priced) * 100,
        "avg_win": avg_win, "avg_loss": avg_loss,
        "payoff": (avg_win / avg_loss) if avg_loss else None,
        "best": max(priced, key=lambda t: t["realized_pl"]),
        "worst": min(priced, key=lambda t: t["realized_pl"]),
        "avg_hold": (sum(hold) / len(hold)) if hold else None,
        "costs": costs,
    }


def get_position_change_logs(user_id, limit=5000, code=None, trade_date=None):
    """讀取使用者的加碼／減碼日誌；缺少成交價時維持 None，不補猜價格。"""
    where, params = ["user_id = %s"], [str(user_id).strip()]
    if code:
        where.append("code = %s")
        params.append(str(code).strip())
    if trade_date:
        where.append("trade_date = %s")
        params.append(trade_date)
    params.append(int(limit))
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            f"""
            SELECT id, code, action, shares_delta, trade_price,
                   trade_date, note, created_at, source
            FROM position_change_logs
            WHERE {' AND '.join(where)}
            ORDER BY trade_date DESC NULLS LAST, id DESC
            LIMIT %s
            """, tuple(params))
        rows = cur.fetchall()
        cur.close()
        return [{
            "id": r[0], "code": str(r[1]).strip(), "action": r[2],
            "shares_delta": int(r[3]), "trade_price": float(r[4]) if r[4] is not None else None,
            "trade_date": r[5], "note": r[6], "created_at": r[7], "source": r[8],
        } for r in rows]
    except Exception as exc:
        print(f"❌ 讀取持股操作日誌失敗: {exc}")
        return []
    finally:
        release_db_connection(conn)


def _position_change_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text[:10]) if text else None
    except ValueError:
        return None


def enrich_position_change_logs(logs, current_positions, price_map, total_value):
    """以目前庫存反推功能上線前的基準股數，再逐筆重建加減碼前後狀態。

    這樣既有使用者不會因為功能上線前沒有歷史日誌，而把第一筆新日誌誤標成從 0 股開始。
    """
    current_by_code = {
        str(p.get("code")).strip(): int(p.get("shares") or 0)
        for p in (current_positions or []) if p.get("code")
    }
    all_delta = {}
    for log in logs or []:
        code = str(log.get("code") or "").strip()
        all_delta[code] = all_delta.get(code, 0) + int(log.get("shares_delta") or 0)
    state = {code: current_by_code.get(code, 0) - all_delta.get(code, 0)
             for code in set(current_by_code) | set(all_delta)}
    chronological = sorted(
        logs or [], key=lambda item: (_position_change_date(item.get("trade_date")) or date.min,
                                      int(item.get("id") or 0)))
    enriched_by_id = {}
    for log in chronological:
        code = str(log.get("code") or "").strip()
        delta = int(log.get("shares_delta") or 0)
        before = int(state.get(code, 0))
        after = before + delta
        # 還原出來的股數不可能是負的。舊資料若缺了某些操作紀錄
        # （例如刪除持股在補寫日誌之前發生），往回推會推出負數，
        # 畫面就會出現「−3 → 0 股」這種看不懂的數字。
        # 這裡把區間夾回 0 以上，並讓變動幅度在基準不合理時顯示待確認。
        if before < 0:
            before = max(0, after - delta) if after >= 0 else 0
            after = max(0, before + delta)
        if after < 0:
            after = 0
        trade_price = log.get("trade_price")
        event_value = (abs(delta) * float(trade_price)
                       if trade_price is not None else None)
        current_price = (price_map.get(code) or {}).get("close") if price_map else None
        current_shares = current_by_code.get(code, 0)
        current_weight = ((float(current_price) * current_shares / total_value * 100)
                          if current_price is not None and total_value > 0 else None)
        event_weight = ((delta * float(trade_price) / total_value * 100)
                        if trade_price is not None and total_value > 0 else None)
        change_pct = (delta / before * 100) if before > 0 else None
        item = dict(log)
        item.update({
            "shares_before": before, "shares_after": after,
            "change_pct": change_pct, "event_value": event_value,
            "current_weight": current_weight, "event_weight": event_weight,
        })
        enriched_by_id[item.get("id")] = item
        state[code] = after
    return [enriched_by_id.get(log.get("id"), log) for log in logs or []]


def _same_day_voided_log_ids(logs):
    """找出同日「加進去又完整撤回」的成對／群組操作。

    目的不是刪除真正的交易資料，而是讓操作日報忽略已完整撤回的同日操作。
    支援：
      +1 → -1
      +1 → +1 → -2
      +23 → -23 → +2
    只有同一天、同一檔、最後可完整抵銷的 add/reduce 才會被隱藏；
    跨日操作不配對，因此正常的隔日持有不受影響。
    """
    grouped = {}
    for log in logs or []:
        day = _position_change_date(log.get("trade_date"))
        code = str(log.get("code") or "").strip()
        key = (day, code)
        grouped.setdefault(key, []).append(log)

    voided_ids = set()
    for _key, items in grouped.items():
        # 依資料庫 id 保持實際操作順序；用 stack 做「先前尚未撤回的 add」配對。
        # 對 reduce 的股數先從最近的 add lot 扣除，能處理多筆 add 合併賣出的情況。
        open_adds = []  # [log_id, remaining_shares]
        for log in sorted(items, key=lambda x: int(x.get("id") or 0)):
            action = str(log.get("action") or "").strip()
            delta = int(log.get("shares_delta") or 0)
            lid = int(log.get("id") or 0)
            if not lid or delta == 0:
                continue
            if action == "add" and delta > 0:
                open_adds.append([lid, delta])
                continue
            if action not in {"reduce", "delete"} or delta >= 0:
                continue

            remaining = abs(delta)
            # 只有能完全由同日新增抵銷的部分才算撤回；若超出，
            # 多出來的部分屬於真正減碼，不會把整筆誤標為撤回。
            while remaining > 0 and open_adds:
                add_id, add_qty = open_adds[-1]
                used = min(remaining, add_qty)
                if used == add_qty:
                    voided_ids.add(add_id)
                    open_adds.pop()
                else:
                    open_adds[-1][1] -= used
                    # 部分抵銷後，該 add 仍有有效剩餘，不隱藏。
                remaining -= used

            # reduce/delete 本身只有在「完全由同日 add 抵銷」時才隱藏。
            if remaining == 0:
                voided_ids.add(lid)

    return voided_ids


def _filter_voided_same_day_logs(logs):
    """建立「操作日報」可見資料。

    這裡的規則很明確：
    1. 「刪除持股」是資料修正，不是交易，絕對不列入操作日報。
    2. 同一天「新增 → 賣回／撤回」且股數完整抵銷，視為這次輸入從未發生，
       新增與對應的減碼一起從操作日報移除。
    3. 真正的跨日交易、部分減碼仍照常保留。

    注意：被刪除的 lot 原本對應的 add 日誌也會在 delete_position() 時直接刪掉；
    這裡再做一次過濾，是為了清掉舊版殘留資料，避免任何「待確認／刪除」痕跡出現在操作日報。
    """
    raw = list(logs or [])
    voided_ids = _same_day_voided_log_ids(raw)
    out = []
    for log in raw:
        action = str(log.get("action") or "").strip()
        lid = int(log.get("id") or 0)
        # 刪除永遠不屬於操作日報。
        if action == "delete":
            continue
        # 同日完整撤回：整組 add/reduce 都視為無效輸入，不留下任何紀錄。
        if lid in voided_ids:
            continue
        out.append(log)
    return out


def _filter_voided_same_day_realized_trades(user_id, trades):
    """排除由同日誤加後立即賣回所產生的 realized_trades。

    以股票、日期、股數、賣價與被配對的 reduce/delete 日誌交叉確認，
    避免把真正的同日交易誤刪。
    """
    raw = list(trades or [])
    if not raw:
        return raw
    logs = get_position_change_logs(user_id, limit=5000)
    voided_ids = _same_day_voided_log_ids(logs)
    if not voided_ids:
        return raw

    # 同價賣兩次就有兩筆日誌：要記筆數，有幾筆撤回就濾幾筆。
    voided_reduce_keys = {}
    for log in logs:
        lid = int(log.get("id") or 0)
        action = str(log.get("action") or "").strip()
        delta = int(log.get("shares_delta") or 0)
        if lid not in voided_ids or action not in {"reduce", "delete"} or delta >= 0:
            continue
        day = _position_change_date(log.get("trade_date"))
        price = log.get("trade_price")
        price_key = round(float(price), 6) if price is not None else None
        key = (str(log.get("code") or "").strip(), day, abs(delta), price_key)
        voided_reduce_keys[key] = voided_reduce_keys.get(key, 0) + 1

    filtered = []
    for trade in raw:
        day = _position_change_date(trade.get("sold_on"))
        price = trade.get("sell_price")
        key = (str(trade.get("code") or "").strip(), day,
               int(trade.get("shares") or 0),
               round(float(price), 6) if price is not None else None)
        if voided_reduce_keys.get(key):
            voided_reduce_keys[key] -= 1
            continue
        filtered.append(trade)
    return filtered


def _filter_position_change_logs(logs, trade_date=None, start_date=None, end_date=None):
    """先重建完整持股歷程再篩選輸出範圍，確保期間起點的前後持股正確。"""
    exact = _position_change_date(trade_date) if trade_date else None
    start = _position_change_date(start_date) if start_date else None
    end = _position_change_date(end_date) if end_date else None
    result = []
    for log in logs or []:
        log_date = _position_change_date(log.get("trade_date"))
        if exact and log_date != exact:
            continue
        if start and (not log_date or log_date < start):
            continue
        if end and (not log_date or log_date > end):
            continue
        result.append(log)
    return result
