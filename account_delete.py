"""使用者自己刪除帳號：清掉所有以此帳號為主鍵的資料。

不寫死資料表清單：直接查出資料庫裡每一張有 user_id 欄位的表，之後新增的表也會被一起清掉。
共用資料（股價、法人、排行榜結算用的公開名次等不含個人帳號者）沒有 user_id，不會動到。
"""

CONFIRM_PHRASE = "刪除我的帳號"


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
    return counts
