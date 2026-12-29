"""持股買賣時回算「現金」。

只有記過現金的人才動（存過金額，或現金大於 0）；不夠扣就扣到 0。
呼叫端傳自己的 cursor，讓現金和持股在同一個交易裡成功或回滾。
"""
def adjust_cash(cursor, user_id, delta):
    """回傳實際加減的金額；這個人沒記現金就回 None。"""
    uid = str(user_id).strip()
    cursor.execute(
        "SELECT portfolio_cash FROM user_profile WHERE user_id=%s "
        "AND (portfolio_cash > 0 OR portfolio_cash_tracked) FOR UPDATE", (uid,))
    row = cursor.fetchone()
    if not row:
        return None
    before = float(row[0] or 0)
    after = round(max(0.0, before + float(delta)), 2)
    cursor.execute(
        "UPDATE user_profile SET portfolio_cash=%s, portfolio_cash_tracked=TRUE WHERE user_id=%s",
        (after, uid))
    return round(after - before, 2)


def pay_for_new_lot(cursor, user_id, amount, shares):
    """剛 INSERT 的那一筆用現金買：扣現金，並記下扣了多少，刪掉記錯的那筆才還得回去。"""
    change = adjust_cash(cursor, user_id, -amount)
    if change:
        cursor.execute(
            "UPDATE positions SET cash_paid=%s, cash_paid_shares=%s "
            "WHERE id = currval(pg_get_serial_sequence('positions','id'))",
            (-change, int(shares)))


def refund_deleted_lot(cursor, user_id, pos_id):
    """刪除持股（資料修正）前呼叫：當初從現金扣的，按剩下的股數還回去。"""
    cursor.execute(
        "SELECT cash_paid, cash_paid_shares, shares FROM positions "
        "WHERE id=%s AND user_id=%s FOR UPDATE", (int(pos_id), str(user_id).strip()))
    row = cursor.fetchone()
    if row and row[0] and row[1]:
        adjust_cash(cursor, user_id, float(row[0]) * min(1.0, int(row[2]) / int(row[1])))


def cash_tracked(user_id):
    from db_core import get_db_connection, release_db_connection  # 匯入即要求 DATABASE_URL
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT portfolio_cash > 0 OR portfolio_cash_tracked FROM user_profile "
                        "WHERE user_id=%s", (str(user_id).strip(),))
            row = cur.fetchone()
            return bool(row and row[0])
    except Exception:
        if conn is not None:
            conn.rollback()
        return False
    finally:
        if conn is not None:
            release_db_connection(conn)
