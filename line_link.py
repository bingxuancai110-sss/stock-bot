"""把 LINE 對話綁到一個非 LINE 建立的帳號（例如 Google 註冊的帳號）。

綁定只記一筆「這個 LINE userId 就是這個帳號」的對照，不搬、不合併任何
持股、交易紀錄或自選股；解除也只刪這筆對照。流程：

1. App 設定頁產生 6 位數綁定碼（10 分鐘內有效、只能用一次，重產會作廢舊碼）。
2. 使用者在 LINE 送「綁定 123456」→ claim：檢查後記下是哪個 LINE 送的，回確認卡。
3. 同一個 LINE 按「確認綁定」→ confirm：再檢查一次才寫入對照。

防綁錯：碼只顯示在已登入的 App、短效一次性；確認卡顯示遮罩過的 Email；
這個 LINE 已有自己的持股／自選股／交易紀錄時一律拒絕；一個帳號只綁一個
LINE、一個 LINE 也只綁一個帳號；連續打錯碼會暫時鎖住（見 FailureGate）。
"""
import re
import secrets
import threading
import time
from datetime import timedelta

CODE_TTL = timedelta(minutes=10)
LINE_UID_RE = re.compile(r"^U[0-9a-f]{32}$")
BIND_TEXT_RE = re.compile(r"^綁定\s*(\d{6})$")
UNBIND_TEXTS = frozenset({"解除綁定", "解除LINE綁定", "解除 LINE 綁定", "取消綁定"})

# claim / confirm 的結果代碼
OK = "ok"
BAD_CODE = "bad_code"            # 不存在、過期、已用過
LOCKED = "locked"                # 打錯太多次
LINE_IS_ACCOUNT = "line_is_account"  # 帳號本身就是 LINE 建立的，不用綁
ACCOUNT_LINKED = "account_linked"    # 帳號已經綁了別的 LINE
LINE_LINKED = "line_linked"          # 這個 LINE 已經綁到別的帳號
LINE_HAS_DATA = "line_has_data"      # 這個 LINE 自己有資料，避免混在一起
NOT_CLAIMER = "not_claimer"          # 按確認的不是送碼的那個 LINE


def is_line_native(user_id):
    """LINE 建立的帳號，user_id 就是 LINE userId。"""
    return bool(LINE_UID_RE.match(str(user_id or "")))


def parse_bind_text(text):
    match = BIND_TEXT_RE.match(str(text or "").strip())
    return match.group(1) if match else None


def is_unbind_text(text):
    return "".join(str(text or "").split()) in {"".join(t.split()) for t in UNBIND_TEXTS}


def mask_email(email):
    email = str(email or "").strip()
    if "@" not in email:
        return ""
    name, domain = email.split("@", 1)
    return (name[:2] if len(name) > 2 else name[:1]) + "***@" + domain


def ensure_tables(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS line_links (
            line_user_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL UNIQUE,
            display_name TEXT,
            linked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS line_link_codes (
            code TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at TIMESTAMPTZ NOT NULL,
            claimed_by TEXT,
            used_at TIMESTAMPTZ
        )""")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_line_link_codes_user ON line_link_codes (user_id)")
    # 綁定碼等於帳號鑰匙：不讓 Supabase 對外 API（anon）讀寫；伺服器是資料表擁有者，不受影響。
    for table in ("line_links", "line_link_codes"):
        cur.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


class FailureGate:
    """同一個 LINE 10 分鐘內打錯 5 次就先鎖住，擋亂猜綁定碼。"""

    def __init__(self, limit=5, window=600.0, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._fails = {}
        self._lock = threading.Lock()

    def _recent(self, key, now):
        return [t for t in self._fails.get(key, ()) if now - t < self.window]

    def locked(self, key):
        with self._lock:
            now = self.clock()
            recent = self._recent(key, now)
            self._fails[key] = recent
            return len(recent) >= self.limit

    def fail(self, key):
        with self._lock:
            now = self.clock()
            self._fails[key] = self._recent(key, now) + [now]

    def clear(self, key):
        with self._lock:
            self._fails.pop(key, None)


def line_has_own_data(cur, line_user_id):
    """這個 LINE 自己的帳號有沒有任何持股、自選股或交易紀錄。"""
    uid = str(line_user_id)
    for table in ("positions", "watchlists", "realized_trades", "position_change_logs"):
        cur.execute(f"SELECT 1 FROM {table} WHERE user_id = %s LIMIT 1", (uid,))
        if cur.fetchone():
            return True
    return False


def account_for_line(cur, line_user_id):
    cur.execute("SELECT user_id FROM line_links WHERE line_user_id = %s", (str(line_user_id),))
    row = cur.fetchone()
    return str(row[0]) if row else None


def link_for_account(cur, user_id):
    """回傳 (line_user_id, display_name, linked_at) 或 None。"""
    cur.execute("SELECT line_user_id, display_name, linked_at FROM line_links WHERE user_id = %s",
                (str(user_id),))
    return cur.fetchone()


def active_code(cur, user_id, now):
    cur.execute("""SELECT code, expires_at FROM line_link_codes
                    WHERE user_id = %s AND used_at IS NULL AND expires_at > %s
                    ORDER BY created_at DESC LIMIT 1""", (str(user_id), now))
    return cur.fetchone()


def create_code(cur, user_id, now, rand=secrets.randbelow):
    """作廢這個帳號還沒用掉的舊碼，產生新碼；回傳 (code, expires_at)。"""
    uid = str(user_id)
    cur.execute("DELETE FROM line_link_codes WHERE user_id = %s AND used_at IS NULL", (uid,))
    cur.execute("DELETE FROM line_link_codes WHERE expires_at < %s", (now - timedelta(days=1),))
    expires = now + CODE_TTL
    for _ in range(20):
        code = "%06d" % rand(1000000)
        cur.execute("""INSERT INTO line_link_codes (code, user_id, created_at, expires_at)
                       VALUES (%s, %s, %s, %s) ON CONFLICT (code) DO NOTHING RETURNING code""",
                    (code, uid, now, expires))
        if cur.fetchone():
            return code, expires
    raise RuntimeError("could not allocate a link code")


def _blocking_reason(cur, account, line_user_id):
    if is_line_native(account):
        return LINE_IS_ACCOUNT
    linked = link_for_account(cur, account)
    if linked and str(linked[0]) != str(line_user_id):
        return ACCOUNT_LINKED
    other = account_for_line(cur, line_user_id)
    if other and other != account:
        return LINE_LINKED
    if other == account:
        return None
    if line_has_own_data(cur, line_user_id):
        return LINE_HAS_DATA
    return None


def claim(cur, code, line_user_id, now):
    """LINE 送出綁定碼。回傳 (結果, 帳號 user_id)。成功時記下是哪個 LINE 送的。"""
    cur.execute("""SELECT user_id, expires_at, used_at FROM line_link_codes
                    WHERE code = %s FOR UPDATE""", (str(code),))
    row = cur.fetchone()
    if not row or row[2] is not None or row[1] <= now:
        return BAD_CODE, None
    account = str(row[0])
    reason = _blocking_reason(cur, account, line_user_id)
    if reason:
        return reason, account
    cur.execute("UPDATE line_link_codes SET claimed_by = %s WHERE code = %s", (str(line_user_id), str(code)))
    return OK, account


def confirm(cur, code, line_user_id, now, display_name=None):
    """同一個 LINE 按「確認綁定」。回傳 (結果, 帳號 user_id)。"""
    cur.execute("""SELECT user_id, expires_at, used_at, claimed_by FROM line_link_codes
                    WHERE code = %s FOR UPDATE""", (str(code),))
    row = cur.fetchone()
    if not row or row[2] is not None or row[1] <= now:
        return BAD_CODE, None
    account = str(row[0])
    if str(row[3] or "") != str(line_user_id):
        return NOT_CLAIMER, account
    reason = _blocking_reason(cur, account, line_user_id)
    if reason:
        return reason, account
    cur.execute("""INSERT INTO line_links (line_user_id, user_id, display_name, linked_at)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (line_user_id) DO NOTHING""",
                (str(line_user_id), account, display_name, now))
    cur.execute("UPDATE line_link_codes SET used_at = %s WHERE code = %s", (now, str(code)))
    return OK, account


def cancel(cur, code, line_user_id, now):
    """確認卡上按「不是我」：作廢這組碼。只有送碼的 LINE 能作廢。"""
    cur.execute("""UPDATE line_link_codes SET used_at = %s
                    WHERE code = %s AND claimed_by = %s AND used_at IS NULL""",
                (now, str(code), str(line_user_id)))
    return cur.rowcount > 0


def unlink_account(cur, user_id):
    """回傳被解除的 LINE userId（沒綁就是 None）。只刪對照，不碰帳號資料。"""
    cur.execute("DELETE FROM line_links WHERE user_id = %s RETURNING line_user_id", (str(user_id),))
    row = cur.fetchone()
    return str(row[0]) if row else None


def unlink_line(cur, line_user_id):
    """回傳被解除的帳號 user_id（沒綁就是 None）。"""
    cur.execute("DELETE FROM line_links WHERE line_user_id = %s RETURNING user_id", (str(line_user_id),))
    row = cur.fetchone()
    return str(row[0]) if row else None


MESSAGES = {
    BAD_CODE: "綁定碼不對或已過期。請回到 App「設定 › 綁定 LINE」重新產生一組，10 分鐘內送出。",
    LOCKED: "打錯太多次，請 10 分鐘後再試。",
    LINE_IS_ACCOUNT: "這個帳號本來就是用 LINE 建立的，不需要綁定。",
    ACCOUNT_LINKED: "這個帳號已經綁定另一個 LINE。要改綁請先到 App 設定解除綁定。",
    LINE_LINKED: "這個 LINE 已經綁定另一個帳號。要改綁請先輸入「解除綁定」。",
    LINE_HAS_DATA: ("這個 LINE 自己已經有持股或自選股，為了不讓兩份資料混在一起，不能綁到別的帳號。\n"
                    "想用 Google 登入同一份資料：請在 LINE 輸入「網頁」登入這個 LINE 的帳號，"
                    "再到設定按「綁定 Google 到目前帳號」。"),
    NOT_CLAIMER: "請用送出綁定碼的那個 LINE 按確認。",
}
