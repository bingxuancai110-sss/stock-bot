"""DB pool recovery and shadow batch retry, without importing main or touching a database.

Regression for 2026-12-17 19:30: every idle pooled connection failed its probe with
"SSL error: decryption failed or bad record mac"; three retries each drew another
dead connection, so the final shadow-fund slot failed and left no close record.
"""
import ast
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import psycopg2
from psycopg2 import pool as pg_pool
import pytest
from main_function_loader import source as main_source

SOURCE = main_source()


def _functions(*names):
    nodes = []
    for name in names:
        start = SOURCE.index("def " + name + "(")
        end = SOURCE.find("\ndef ", start + 1)
        nodes.append(ast.parse(SOURCE[start:end]).body[0])
    return ast.Module(body=nodes, type_ignores=[])


class FakeConn:
    def __init__(self, dead=False):
        self.dead = dead
        self.closed = 0
        self.rolled_back = 0

    def cursor(self):
        conn = self

        class Cursor:
            def execute(self, sql):
                if conn.dead:
                    raise psycopg2.OperationalError("SSL error: decryption failed or bad record mac")

            def close(self):
                pass

        return Cursor()

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed = 1


class FakePool:
    def __init__(self, idle):
        self._lock = threading.Lock()
        self._pool = list(idle)
        self._used = {}
        self.created = []

    def getconn(self):
        with self._lock:
            conn = self._pool.pop() if self._pool else None
        if conn is None:
            conn = FakeConn()
            self.created.append(conn)
        self._used[id(conn)] = conn
        return conn

    def putconn(self, conn, close=False):
        self._used.pop(id(conn), None)
        if close:
            conn.close()
        else:
            self._pool.append(conn)


def _namespace(connection_pool):
    ns = dict(
        connection_pool=connection_pool, pool=pg_pool, psycopg2=psycopg2, time=time,
        threading=threading, _DB_CONN_LOCK=threading.Lock(), _DB_CONN_CHECKOUT={},
        _DB_CONN_LAST_RETURN={}, _DB_POOL_STARTED_AT=time.monotonic() - 3600,
        _DB_CONN_IDLE_PROBE_SECONDS=30, DB_DIAG_ENABLED=False, DB_DIAG_CONN_WARN_MS=100,
        DB_POOL_MAX=10, DB_POOL_FULL_WAIT_SECONDS=8.0, _db_diag_context=lambda: ("-", "-"),
        _SHADOW_DB_RETRY_DELAY_SECONDS=5, taiwan_now=lambda: "2026-12-18T19:30:20",
    )
    module = _functions("_discard_idle_db_connections", "get_db_connection",
                        "release_db_connection", "_is_db_connection_failure",
                        "_run_shadow_batch_with_retry")
    exec(compile(module, "<db-pool-recovery>", "exec"), ns)
    return ns


def test_discard_idle_closes_only_idle_connections():
    idle = [FakeConn(), FakeConn()]
    busy = FakeConn()
    fake = FakePool(idle)
    fake._used[id(busy)] = busy
    ns = _namespace(fake)

    assert ns["_discard_idle_db_connections"]() == 2
    assert fake._pool == []
    assert all(conn.closed for conn in idle)
    assert not busy.closed


def test_get_connection_recovers_when_every_idle_connection_is_dead():
    stale = [FakeConn(dead=True) for _ in range(8)]
    fake = FakePool(stale)
    ns = _namespace(fake)

    conn = ns["get_db_connection"]()

    assert conn in fake.created
    assert not conn.dead
    assert all(old.closed for old in stale)


def _stub_store(monkeypatch, calls):
    monkeypatch.setitem(sys.modules, "shadow_fund_store", SimpleNamespace(
        record_skipped_close=lambda conn, now, reason: calls.append(reason)))


def test_shadow_batch_retries_once_after_connection_failure(monkeypatch):
    calls, sleeps = [], []
    _stub_store(monkeypatch, calls)
    ns = _namespace(FakePool([]))
    ns["db_core"] = SimpleNamespace(_DB_CONN_LOCK=ns["_DB_CONN_LOCK"])
    attempts = []

    def run(conn):
        attempts.append(conn)
        if len(attempts) == 1:
            raise psycopg2.OperationalError("SSL SYSCALL error: EOF detected")
        return "completed"

    result = ns["_run_shadow_batch_with_retry"](run, slot="final", sleep=sleeps.append)

    assert result == "completed"
    assert len(attempts) == 2
    assert sleeps == [5]
    assert calls == []


def test_final_slot_records_reason_when_retry_also_fails(monkeypatch):
    calls = []
    _stub_store(monkeypatch, calls)
    ns = _namespace(FakePool([]))
    ns["db_core"] = SimpleNamespace(_DB_CONN_LOCK=ns["_DB_CONN_LOCK"])
    real_get = ns["get_db_connection"]
    failures = iter([RuntimeError("無法取得資料庫連線")] * 2)

    def flaky_get():
        error = next(failures, None)
        if error:
            raise error
        return real_get()

    ns["get_db_connection"] = flaky_get

    with pytest.raises(RuntimeError):
        ns["_run_shadow_batch_with_retry"](lambda conn: "unused", slot="final", sleep=lambda s: None)

    assert calls == ["最後一輪批次無法連上資料庫，重試後仍失敗"]


def test_non_database_errors_are_not_retried(monkeypatch):
    calls, sleeps = [], []
    _stub_store(monkeypatch, calls)
    ns = _namespace(FakePool([]))
    ns["db_core"] = SimpleNamespace(_DB_CONN_LOCK=ns["_DB_CONN_LOCK"])
    attempts = []

    def run(conn):
        attempts.append(conn)
        raise ValueError("strategy bug")

    with pytest.raises(ValueError):
        ns["_run_shadow_batch_with_retry"](run, slot="final", sleep=sleeps.append)

    assert len(attempts) == 1
    assert sleeps == [] and calls == []


def test_forked_worker_starts_with_an_empty_pool_and_leaves_parent_connections_open():
    """gunicorn 先載入程式再 fork：worker 不能沿用、也不能關掉主程序的連線。"""
    idle, borrowed = FakeConn(), FakeConn()
    old_lock = threading.Lock()
    old_lock.acquire()  # fork 當下主程序的執行緒可能正拿著鎖
    shared = SimpleNamespace(_pool=[idle], _used={1: borrowed}, _rused={id(borrowed): 1}, _connecting=1, _lock=old_lock)
    scope = {"connection_pool": shared, "threading": threading, "_DB_INHERITED_CONNECTIONS": [],
             "_DB_CONN_LOCK": old_lock, "_DB_CONN_LAST_RETURN": {1: 1.0}, "_DB_CONN_CHECKOUT": {1: 1.0}}
    exec(compile(_functions("_reset_db_pool_after_fork"), "main.py", "exec"), scope)
    scope["_reset_db_pool_after_fork"]()
    assert (shared._pool, shared._used, shared._rused, shared._connecting) == ([], {}, {}, 0)
    assert not shared._lock.locked() and not scope["_DB_CONN_LOCK"].locked()
    assert not scope["_DB_CONN_LAST_RETURN"] and not scope["_DB_CONN_CHECKOUT"]
    assert not idle.closed and not borrowed.closed
    assert scope["_DB_INHERITED_CONNECTIONS"]
