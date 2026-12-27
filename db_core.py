"""資料庫連線池：借出、歸還、慢查詢紀錄，以及 fork 後重建。"""
import db_usage
import os
import psycopg2
import re
import socket
import threading
import time
from psycopg2 import pool
from urllib.parse import urlparse


# --- Supabase 連線池（程式啟動時建立一次，取代每次呼叫都開新連線） ---
_db_url = os.environ.get("DATABASE_URL")

if not _db_url:
    raise RuntimeError("DATABASE_URL 未設定，無法啟動 Stock Bot。")

_url = urlparse(_db_url)

if not _url.hostname:
    raise RuntimeError("DATABASE_URL 格式錯誤：缺少 hostname。")

_ipv4_addr = socket.gethostbyname(_url.hostname)

# 一定要用 ThreadedConnectionPool 而不是 SimpleConnectionPool。
# gunicorn 開了多執行緒之後，SimpleConnectionPool 可能把同一條連線
# 同時交給兩個執行緒，兩邊交錯寫入同一個 SSL 串流，就會出現
# 「SSL error: decryption failed or bad record mac」——
# 錯誤訊息看起來像憑證問題，實際上是併發問題，很容易查錯方向。
# 單執行緒時永遠不會發生，所以加上 --threads 之前都相安無事。

# ===== DB 診斷模式（只記錄慢的連線／SQL，不改資料） =====
DB_DIAG_ENABLED = os.environ.get("DB_DIAG_ENABLED", "1") != "0"

DB_DIAG_CONN_WARN_MS = float(os.environ.get("DB_DIAG_CONN_WARN_MS", "100"))

DB_DIAG_SQL_WARN_MS = float(os.environ.get("DB_DIAG_SQL_WARN_MS", "500"))

DB_DIAG_HOLD_WARN_MS = float(os.environ.get("DB_DIAG_HOLD_WARN_MS", "1000"))

_DB_DIAG_LOCAL = threading.local()

_DB_CONN_CHECKOUT = {}

_DB_CONN_LOCK = threading.Lock()


def _db_diag_context():
    return (getattr(_DB_DIAG_LOCAL, "operation", "-"),
            getattr(_DB_DIAG_LOCAL, "request_id", "-"))


def _db_diag_sql(sql):
    try:
        text = re.sub(r"\s+", " ", str(sql)).strip()
        if len(text) > 220:
            text = text[:220] + "…"
        return text
    except Exception:
        return "<sql-format-error>"


class _TimedCursor(psycopg2.extensions.cursor):
    def execute(self, query, vars=None):
        run = super().execute
        if not DB_DIAG_ENABLED:
            return run(query, vars)
        started = time.monotonic()
        try:
            # 一般 cursor 在 execute 就把結果全部收完，所以這裡量到的就是這段 SQL 的下載量。
            return db_usage.measured(self.connection, lambda: run(query, vars), query, vars)
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000
            if elapsed_ms >= DB_DIAG_SQL_WARN_MS:
                operation, request_id = _db_diag_context()
                print(
                    "🐢 DB慢SQL %.0fms | op=%s | req=%s | sql=%s" %
                    (elapsed_ms, operation, request_id, _db_diag_sql(query)),
                    flush=True,
                )

    def fetchall(self):
        if not DB_DIAG_ENABLED:
            return super().fetchall()
        started = time.monotonic()
        try:
            return super().fetchall()
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000
            if elapsed_ms >= DB_DIAG_SQL_WARN_MS:
                operation, request_id = _db_diag_context()
                print(
                    "🐢 DB慢fetchall %.0fms | op=%s | req=%s" %
                    (elapsed_ms, operation, request_id),
                    flush=True,
                )


class _TimedConnection(psycopg2.extensions.connection):
    def cursor(self, *args, **kwargs):
        kwargs.setdefault("cursor_factory", _TimedCursor)
        return super().cursor(*args, **kwargs)

DB_POOL_MAX = int(os.environ.get("DB_POOL_MAX", "10"))

DB_POOL_FULL_WAIT_SECONDS = 8.0

# Render 日誌顯示同時使用 7-8 條連線時，尚未預熱的連線會在 pool lock 內依序建立，
# 造成約 1.3 秒一階的排隊。預設預熱 8 條，避免一般頁面切換再臨時建立連線；
# 如需控制 Supabase 連線上限，可透過 DB_POOL_MIN 環境變數覆寫。
DB_POOL_MIN = int(os.environ.get("DB_POOL_MIN", str(min(8, DB_POOL_MAX))))

if DB_POOL_MAX < DB_POOL_MIN:
    raise RuntimeError("DB_POOL_MAX 不可小於 DB_POOL_MIN。")


class _ParallelConnectPool(psycopg2.pool.ThreadedConnectionPool):
    """psycopg2 原版在 pool lock 裡建立新連線，同時要連線的請求只能一條一條等。
    Render 日誌（12/18）：閒置連線遇到 bad record mac 被整批丟棄後，
    首頁的並行查詢排成約 1.25 秒一階的樓梯，共享資料等了 10～14 秒。
    這裡在 lock 內只預留名額，真正的 TCP／TLS 握手在 lock 外並行。"""

    def __init__(self, *args, **kwargs):
        self._connecting = 0
        super().__init__(*args, **kwargs)

    def getconn(self, key=None):
        with self._lock:
            if self.closed:
                raise psycopg2.pool.PoolError("connection pool is closed")
            if key is None:
                key = self._getkey()
            if key in self._used:
                return self._used[key]
            if self._pool:
                self._used[key] = conn = self._pool.pop()
                self._rused[id(conn)] = key
                return conn
            if len(self._used) + self._connecting >= self.maxconn:
                raise psycopg2.pool.PoolError("connection pool exhausted")
            self._connecting += 1
        try:
            conn = psycopg2.connect(*self._args, **self._kwargs)
        except BaseException:
            with self._lock:
                self._connecting -= 1
            raise
        with self._lock:
            self._connecting -= 1
            if self.closed:
                conn.close()
                raise psycopg2.pool.PoolError("connection pool is closed")
            self._used[key] = conn
            self._rused[id(conn)] = key
        return conn

connection_pool = _ParallelConnectPool(
    DB_POOL_MIN, DB_POOL_MAX,
    database=_url.path[1:],
    user=_url.username,
    password=_url.password,
    host=_ipv4_addr,
    port=_url.port,
    sslmode='require',
    options='-c timezone=Asia/Taipei',
    connect_timeout=10,
    # 連線被 Supabase pooler 中途切斷時，下次借出才會發現而丟出例外。
    # 開啟 keepalive 讓閒置連線不被靜默斷開。
    keepalives=1,
    keepalives_idle=30,
    keepalives_interval=10,
    keepalives_count=3,
    connection_factory=_TimedConnection,
)


def _reset_db_pool_after_fork():
    """gunicorn 先載入程式再 fork 出 worker；兩邊共用同一條加密連線會互相弄壞（bad record mac）。

    worker 改從空的連線池開始，自己建立連線。舊連線只是不再使用，不能關：關了會連主程序那邊一起斷。
    """
    global _DB_CONN_LOCK
    _DB_INHERITED_CONNECTIONS.append((connection_pool._pool, connection_pool._used))
    connection_pool._pool, connection_pool._used, connection_pool._rused = [], {}, {}
    connection_pool._connecting = 0
    connection_pool._lock = threading.Lock()
    _DB_CONN_LOCK = threading.Lock()
    _DB_CONN_LAST_RETURN.clear()
    _DB_CONN_CHECKOUT.clear()

_DB_INHERITED_CONNECTIONS = []

if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_db_pool_after_fork)

_DB_POOL_STARTED_AT = time.monotonic()

_DB_CONN_LAST_RETURN = {}

_DB_CONN_IDLE_PROBE_SECONDS = 30


def _discard_idle_db_connections():
    """關掉連線池裡所有閒置連線，讓下一次 getconn 重新建立。

    2026-12-17 19:30 的影子基金補救批次：Supabase 那端同時斷掉閒置連線後，
    池裡每一條都回「SSL error: decryption failed or bad record mac」。
    舊版只重試 3 次，每次都借到另一條壞連線，整批因此失敗。
    一條閒置連線壞掉時，其他同時閒置的多半也壞了，直接整批丟棄較穩。
    借出中的連線不動。
    """
    lock = getattr(connection_pool, "_lock", None)
    idle = getattr(connection_pool, "_pool", None)
    if lock is None or not isinstance(idle, list):
        return 0
    with lock:
        stale = list(idle)
        idle[:] = []
    for conn in stale:
        with _DB_CONN_LOCK:
            _DB_CONN_LAST_RETURN.pop(id(conn), None)
        try:
            conn.close()
        except Exception:
            pass
    if stale:
        print(f"♻️ 已丟棄 {len(stale)} 條閒置 DB 連線，下次借出時重新建立", flush=True)
    return len(stale)


def get_db_connection():
    """
    借一條連線。診斷模式會量測「排隊等 connection」的時間，
    這是目前要確認首頁 6~10 秒波動是否來自 connection pool 的關鍵。
    """
    purged = False
    # 連線池滿時排隊等別人歸還（最多 8 秒），不要 0.3 秒就放棄讓頁面少一塊資料。
    full_deadline = time.monotonic() + DB_POOL_FULL_WAIT_SECONDS
    full_logged = False
    _attempt = 0
    checkout_started = time.monotonic()
    while _attempt < 3:
        try:
            conn = connection_pool.getconn()
        except pool.PoolError as e:
            if "exhausted" in str(e) and time.monotonic() < full_deadline:
                if not full_logged:
                    print(f"⚠️ DB 連線池暫滿，排隊等候：{e}", flush=True)
                    full_logged = True
                time.sleep(0.1)
                continue
            print(f"⚠️ DB 連線池暫滿，等候 {DB_POOL_FULL_WAIT_SECONDS:.0f} 秒仍無空位：{e}", flush=True)
            raise
        _attempt += 1
        try:
            if conn.closed:
                with _DB_CONN_LOCK:
                    _DB_CONN_LAST_RETURN.pop(id(conn), None)
                connection_pool.putconn(conn, close=True)
                continue
            # SSL sockets can be dead while psycopg2 still reports closed == 0.
            # Validate only idle connections, not every hot query; discard/retry
            # before handing a broken socket to a snapshot or a user request.
            with _DB_CONN_LOCK:
                idle_since = _DB_CONN_LAST_RETURN.pop(id(conn), _DB_POOL_STARTED_AT)
            if time.monotonic() - idle_since >= _DB_CONN_IDLE_PROBE_SECONDS:
                probe = conn.cursor()
                try:
                    probe.execute("SELECT 1")
                finally:
                    probe.close()
                conn.rollback()
            wait_ms = (time.monotonic() - checkout_started) * 1000
            with _DB_CONN_LOCK:
                _DB_CONN_CHECKOUT[id(conn)] = time.monotonic()
            if DB_DIAG_ENABLED and wait_ms >= DB_DIAG_CONN_WARN_MS:
                operation, request_id = _db_diag_context()
                try:
                    in_use = len(connection_pool._used)
                except Exception:
                    in_use = "?"
                print(
                    "⏳ DB等連線 %.0fms | in_use=%s/%s | op=%s | req=%s" %
                    (wait_ms, in_use, DB_POOL_MAX, operation, request_id),
                    flush=True,
                )
            return conn
        except Exception as e:
            print(f"⚠️ 取得連線異常，丟棄重試: {e}")
            try:
                connection_pool.putconn(conn, close=True)
            except Exception:
                pass
            if not purged:
                purged = True
                _discard_idle_db_connections()
            if _attempt < 3:
                time.sleep(0.1 * _attempt)
    raise RuntimeError("無法取得資料庫連線")


def release_db_connection(conn):
    """
    歸還連線。診斷模式同時量測一條 connection 被持有多久，
    避免「SQL 很快，但連線被某段 Python 工作長時間佔住」被誤判成 DB 慢。
    """
    hold_ms = None
    try:
        with _DB_CONN_LOCK:
            checkout_ts = _DB_CONN_CHECKOUT.pop(id(conn), None)
        if checkout_ts is not None:
            hold_ms = (time.monotonic() - checkout_ts) * 1000
    except Exception:
        pass
    if DB_DIAG_ENABLED and hold_ms is not None and hold_ms >= DB_DIAG_HOLD_WARN_MS:
        operation, request_id = _db_diag_context()
        print(
            "🔒 DB連線持有 %.0fms | op=%s | req=%s" %
            (hold_ms, operation, request_id),
            flush=True,
        )
    """
    歸還連線。交易若停在異常狀態，必須先 rollback 再放回，
    否則下一個借到這條連線的人會直接收到
    「current transaction is aborted」而摸不著頭緒。
    """
    if not conn:
        return
    try:
        # 連線處於錯誤或交易中的狀態時先清乾淨
        if conn.closed:
            connection_pool.putconn(conn, close=True)
            return
        if conn.get_transaction_status() not in (
                psycopg2.extensions.TRANSACTION_STATUS_IDLE,):
            conn.rollback()
        with _DB_CONN_LOCK:
            _DB_CONN_LAST_RETURN[id(conn)] = time.monotonic()
        connection_pool.putconn(conn)
    except Exception as e:
        print(f"⚠️ 歸還連線失敗，關閉該連線: {e}")
        with _DB_CONN_LOCK:
            _DB_CONN_LAST_RETURN.pop(id(conn), None)
        try:
            connection_pool.putconn(conn, close=True)
        except Exception:
            pass
