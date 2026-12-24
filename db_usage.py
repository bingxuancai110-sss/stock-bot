"""量每段 SQL 從資料庫下載了多少位元組，定時寫進日誌，用來找出誰在吃 Supabase 流量。

數字來自 Linux 的 TCP_INFO（這條連線實際收到的位元組，含加密），不是用列數估算。
讀不到（非 Linux、沙箱不支援）就安靜地不記，不影響查詢。
"""
import os
import re
import socket
import struct
import threading
import time

REPORT_SECONDS = float(os.environ.get("DB_USAGE_REPORT_SECONDS", "600"))
_BYTES_RECEIVED_AT = 128          # struct tcp_info.tcpi_bytes_received
_TCP_INFO = getattr(socket, "TCP_INFO", 11)
_TABLE = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+([a-z_]+)", re.I)
_CTE = re.compile(r"\b([a-z_]+)\s+AS\s*\(", re.I)
_NOT_TABLES = {"unnest", "select", "lateral"}


def received(conn):
    """這條連線到目前為止收到的位元組；量不到回 None。"""
    try:
        with socket.fromfd(conn.fileno(), socket.AF_INET, socket.SOCK_STREAM) as sock:
            info = sock.getsockopt(socket.IPPROTO_TCP, _TCP_INFO, 256)
        return struct.unpack_from("=Q", info, _BYTES_RECEIVED_AT)[0]
    except Exception:
        return None


def label(sql, params=None):
    """哪張表；共享快照再加上快照種類（日期、代號換成 N），例如 shared_data_snapshots:hot_rank_day:N。"""
    text = (bytes(sql[:2000]).decode("utf-8", "replace") if isinstance(sql, (bytes, bytearray)) else str(sql))[:4000]
    skip = _NOT_TABLES | {name.lower() for name in _CTE.findall(text)}
    table = next((name.lower() for name in _TABLE.findall(text) if name.lower() not in skip), "其他")
    if table != "shared_data_snapshots" or not isinstance(params, (list, tuple)):
        return table
    for value in params:
        if isinstance(value, (list, tuple)):
            value = value[0] if value else None
        if isinstance(value, str) and value:
            family = re.sub(r"\d+[A-Z]?", "N", re.sub(r"[0-9a-f]{12,}", "#", value))
            return f"{table}:{family[:48]}"
    return table


class Meter:
    def __init__(self, clock=time.monotonic, report_seconds=REPORT_SECONDS):
        self.clock, self.report_seconds = clock, report_seconds
        self.lock = threading.Lock()
        self.since = clock()
        self.total = 0
        self.parts = {}

    def add(self, sql, params, size):
        """記一筆；到了該回報的時間就回傳一行摘要，否則 None。"""
        name = label(sql, params) if size >= 2048 else "小查詢"
        with self.lock:
            self.total += size
            calls, seen = self.parts.get(name, (0, 0))
            self.parts[name] = (calls + 1, seen + size)
            now = self.clock()
            if now - self.since < self.report_seconds:
                return None
            minutes, parts = (now - self.since) / 60, self.parts
            self.since, self.parts = now, {}
            total = self.total
        top = sorted(parts.items(), key=lambda item: -item[1][1])[:8]
        return "📊 DB下載 %.0f分 %.2fMB｜開機後 %.1fMB｜%s" % (
            minutes, sum(size for _calls, size in parts.values()) / 1e6, total / 1e6,
            "、".join("%s %.2fMB/%d次" % (name, size / 1e6, calls) for name, (calls, size) in top))


METER = Meter()
_WARNED = []


def measured(conn, run, sql, params):
    """執行 run() 並把這次收到的位元組記在 sql 名下。"""
    before = received(conn)
    if before is None and not _WARNED:
        _WARNED.append(True)
        print("📊 這台主機量不到 DB 下載量，不會有流量日誌", flush=True)
    try:
        return run()
    finally:
        if before is not None:
            after = received(conn)
            if after is not None and after >= before:
                line = METER.add(sql, params, after - before)
                if line:
                    print(line, flush=True)
