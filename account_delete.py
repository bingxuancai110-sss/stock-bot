"""使用者自己刪除帳號：清掉所有以此帳號為主鍵的資料。

不寫死資料表清單：直接查出資料庫裡每一張有 user_id 欄位的表，之後新增的表也會被一起清掉。
共用資料（股價、法人、排行榜結算用的公開名次等不含個人帳號者）沒有 user_id，不會動到。
"""

CONFIRM_PHRASE = "刪除我的帳號"


def snapshot_owner_ids(uid):
    """shared_data_snapshots 的 key 裡代表這個帳號的字串：帳號本身，加上用雜湊代替帳號的兩種 scope。"""
    from medals import scope as medals_scope
    from notification_center import notification_scope
    return [str(uid), medals_scope(uid), notification_scope(uid)]


def _esc(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def snapshot_key_patterns(owner):
    """以冒號為界的完整比對（u1 不會誤中 u10）：key 等於、開頭、結尾或中間剛好是 owner。"""
    e = _esc(owner)
    return [e, e + ":%", "%:" + e, "%:" + e + ":%"]


def user_tables(cur):
    cur.execute(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = 'user_id' ORDER BY table_name"
    )
    return [r[0] for r in cur.fetchall()]


def delete_account(cur, uid):
    """在呼叫端的交易裡刪光這個帳號的資料，回傳 {表名: 刪除筆數}。呼叫端負責 commit。"""
    uid = str(uid)
    counts = {}
    for table in user_tables(cur):
        cur.execute(f'DELETE FROM "{table}" WHERE user_id = %s', (uid,))
        if cur.rowcount:
            counts[table] = cur.rowcount
    # 其他帳號綁在這個 LINE 帳號上的對照（只拆綁定，對方資料不動）
    cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
                "AND table_name='line_links' AND column_name='line_user_id'")
    if cur.fetchone():
        cur.execute("DELETE FROM line_links WHERE line_user_id = %s", (uid,))
        if cur.rowcount:
            counts["line_links(被綁的 LINE)"] = cur.rowcount
    cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
                "AND table_name='oauth_login_states' AND column_name='bind_user_id'")
    if cur.fetchone():
        cur.execute("DELETE FROM oauth_login_states WHERE bind_user_id = %s", (uid,))
    # shared_data_snapshots 沒有 user_id 欄位，但 snapshot_key 帶著帳號，內容是個人資料
    patterns = [pat for owner in snapshot_owner_ids(uid) for pat in snapshot_key_patterns(owner)]
    cur.execute("DELETE FROM shared_data_snapshots WHERE snapshot_key LIKE ANY(%s)", (patterns,))
    if cur.rowcount:
        counts["shared_data_snapshots"] = cur.rowcount
    return counts
