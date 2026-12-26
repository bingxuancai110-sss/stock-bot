"""使用者自己刪除帳號：先封存、到期才真的清除。

流程
1. 按下刪除：這個帳號所有資料（每張有 user_id 欄位的表，加上帶帳號的共用快照、別人綁在這個 LINE 上的對照）
   一次搬進 account_archive 的一列（JSON），原表刪光。帳號立刻停用、登出、不再收通知、不在排行榜。
   登入憑證 (web_sessions…) 這類暫存資料不封存，直接刪。
2. 封存到「下一個禮拜天」(含)為止，經營者可從管理員後台還原；禮拜天當天才按刪除的，算到再下一個禮拜天。
3. 禮拜天過後 purge_expired 把封存列永久刪除（可重複執行，漏跑下次補清）。

不寫死資料表清單：直接查資料庫裡每一張有 user_id 欄位的表，之後新增的表也會自動封存與還原。
account_archive 自己的欄位叫 owner_ref，不叫 user_id，所以不會被這個機制掃進去。
"""
import json
from datetime import date, timedelta

CONFIRM_PHRASE = "刪除我的帳號"
ARCHIVE_TABLE = "account_archive"
# 登入憑證／一次性碼：不封存，直接刪（還原後本人重新登入即可）
TRANSIENT_TABLES = {"web_sessions", "web_login_handoffs", "line_link_codes"}
SNAPSHOT_KEY = "__shared_data_snapshots"
LINE_LINKS_KEY = "__line_links_as_line"
MIN_GRACE_DAYS = 1   # 至少要隔幾天才清；禮拜天當天刪就算到下個禮拜天


def ensure_table(cur):
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {ARCHIVE_TABLE} (
            archive_id BIGSERIAL PRIMARY KEY,
            owner_ref TEXT NOT NULL,
            email TEXT,
            deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            purge_after DATE NOT NULL,
            payload JSONB NOT NULL
        )""")
    cur.execute(f"CREATE INDEX IF NOT EXISTS idx_{ARCHIVE_TABLE}_owner ON {ARCHIVE_TABLE} (owner_ref)")
    cur.execute(f"CREATE INDEX IF NOT EXISTS idx_{ARCHIVE_TABLE}_purge ON {ARCHIVE_TABLE} (purge_after)")
    cur.execute(f"ALTER TABLE {ARCHIVE_TABLE} ENABLE ROW LEVEL SECURITY")   # 不讓 Supabase 對外 API 讀到


def purge_date(today):
    """今天按刪除，封存保留到哪一天（含）：下一個禮拜天，且至少隔 MIN_GRACE_DAYS 天。"""
    day = today + timedelta(days=MIN_GRACE_DAYS)
    return day + timedelta(days=(6 - day.weekday()) % 7)


def user_tables(cur):
    cur.execute(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = 'user_id' ORDER BY table_name"
    )
    return [r[0] for r in cur.fetchall() if r[0] != ARCHIVE_TABLE]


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


def _take_rows(cur, table, where, params):
    """把符合條件的列整批讀成 JSON 清單，並從原表刪掉。"""
    cur.execute(f'SELECT COALESCE(json_agg(t), \'[]\'::json) FROM "{table}" t WHERE {where}', params)
    rows = cur.fetchone()[0]
    if isinstance(rows, str):
        rows = json.loads(rows)
    if rows:
        cur.execute(f'DELETE FROM "{table}" WHERE {where}', params)
    return rows


def archive_account(cur, uid, today):
    """搬進封存區並刪掉原資料；回傳 (archive_id, purge_after, {表名: 筆數})。呼叫端負責 commit。"""
    ensure_table(cur)
    uid = str(uid)
    payload, counts = {}, {}
    for table in user_tables(cur):
        if table in TRANSIENT_TABLES:
            cur.execute(f'DELETE FROM "{table}" WHERE user_id = %s', (uid,))
            continue
        rows = _take_rows(cur, table, "user_id = %s", (uid,))
        if rows:
            payload[table] = rows
            counts[table] = len(rows)
    # 別的帳號綁在這個 LINE 帳號上的對照（user_id 不是自己、line_user_id 是自己）
    cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
                "AND table_name='line_links' AND column_name='line_user_id'")
    if cur.fetchone():
        rows = _take_rows(cur, "line_links", "line_user_id = %s", (uid,))
        if rows:
            payload[LINE_LINKS_KEY] = rows
            counts[LINE_LINKS_KEY] = len(rows)
    cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
                "AND table_name='oauth_login_states' AND column_name='bind_user_id'")
    if cur.fetchone():
        cur.execute("DELETE FROM oauth_login_states WHERE bind_user_id = %s", (uid,))
    # shared_data_snapshots 沒有 user_id 欄位，但 snapshot_key 帶著帳號，內容是個人資料
    patterns = [pat for owner in snapshot_owner_ids(uid) for pat in snapshot_key_patterns(owner)]
    rows = _take_rows(cur, "shared_data_snapshots", "snapshot_key LIKE ANY(%s)", (patterns,))
    if rows:
        payload[SNAPSHOT_KEY] = rows
        counts[SNAPSHOT_KEY] = len(rows)
    email = ""
    for row in payload.get("user_auth_identities", []):
        if row.get("email"):
            email = row["email"]
            break
    until = purge_date(today)
    cur.execute(f"INSERT INTO {ARCHIVE_TABLE} (owner_ref, email, purge_after, payload) "
                "VALUES (%s, %s, %s, %s::jsonb) RETURNING archive_id",
                (uid, email, until, json.dumps(payload, ensure_ascii=False)))
    return cur.fetchone()[0], until, counts


def list_archives(cur, today):
    """給管理員看：每一筆封存，以及這個帳號之後是不是又註冊了新帳號。"""
    ensure_table(cur)
    cur.execute(f"""SELECT a.archive_id, a.owner_ref, COALESCE(a.email, ''), a.deleted_at, a.purge_after,
                           EXISTS (SELECT 1 FROM users u WHERE u.user_id = a.owner_ref)
                    FROM {ARCHIVE_TABLE} a WHERE a.purge_after >= %s ORDER BY a.deleted_at DESC""", (today,))
    return [dict(zip(("archive_id", "owner_ref", "email", "deleted_at", "purge_after", "has_new_account"), r))
            for r in cur.fetchall()]


def restore_account(cur, archive_id, today):
    """還原。回傳 (ok, 訊息)。

    本人在封存期間又用同一個 Google／LINE 登入，系統會建立一個同代號的新帳號；
    為了不和舊資料混在一起，這時拒絕還原——要先請對方刪掉新帳號（再把舊資料救回來），或之後再處理。
    """
    ensure_table(cur)
    cur.execute(f"SELECT owner_ref, payload FROM {ARCHIVE_TABLE} WHERE archive_id = %s AND purge_after >= %s "
                "FOR UPDATE", (archive_id, today))
    row = cur.fetchone()
    if not row:
        return False, "找不到這筆封存（可能已還原或已超過保留日、被永久刪除）。"
    uid, payload = row
    if isinstance(payload, str):
        payload = json.loads(payload)
    cur.execute("SELECT 1 FROM users WHERE user_id = %s", (uid,))
    if cur.fetchone():
        return False, ("這個帳號在封存期間又重新註冊了，現在有一個新帳號。為了不讓新舊資料混在一起，"
                       "請先請本人在新帳號刪除自己（設定→帳號→刪除我的帳號），再回來還原這一筆。")
    restored = {}
    order = (["users"] if "users" in payload else []) + [t for t in payload if t != "users"]
    for table in order:
        rows = payload[table]
        target = "shared_data_snapshots" if table == SNAPSHOT_KEY else "line_links" if table == LINE_LINKS_KEY else table
        cur.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s", (target,))
        if not cur.fetchone():
            continue
        cur.execute(f'INSERT INTO "{target}" SELECT * FROM json_populate_recordset(NULL::"{target}", %s::json) '
                    "ON CONFLICT DO NOTHING", (json.dumps(rows, ensure_ascii=False),))
        restored[table] = cur.rowcount
        # 有列撞號被略過 → 不要默默少一筆：整筆還原取消（呼叫端 rollback），封存保留。
        # 共用快照是可重算的快取，撞到不算。
        if cur.rowcount < len(rows) and table != SNAPSHOT_KEY:
            return False, f"「{table}」有 {len(rows) - cur.rowcount} 筆資料和現有資料撞號，為了不少資料，沒有還原，封存仍保留。"
    cur.execute(f"DELETE FROM {ARCHIVE_TABLE} WHERE archive_id = %s", (archive_id,))
    return True, f"已還原 {sum(restored.values())} 筆資料（{len(restored)} 類）。請本人重新登入。"


def purge_expired(cur, today):
    """永久刪除已過保留日的封存，回傳筆數。可重複執行，漏跑下次補清。"""
    ensure_table(cur)
    cur.execute(f"DELETE FROM {ARCHIVE_TABLE} WHERE purge_after < %s", (today,))
    return cur.rowcount
