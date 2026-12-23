"""讓開機後的背景工作跑在真正服務網頁的程序。

正式站用 gunicorn preload：主程序先載入整個程式，再分出（fork）一個網頁程序。
計時器如果在載入時就開始，會跑在主程序，抓回來的資料佔一份記憶體，網頁程序卻用不到。
這裡改成等分出網頁程序後才在裡面開始；不是 preload（本機、測試）就立刻開始。
"""
import gc
import os
import sys

_deferred = []
_master_pid = None


def _loading_in_gunicorn_master():
    """preload 時，主程序是在 Arbiter.setup() 裡載入程式；網頁程序自己載入時不會經過它。"""
    frame = sys._getframe(1)
    while frame is not None:
        code = frame.f_code
        if code.co_name == "setup" and frame.f_globals.get("__name__") == "gunicorn.arbiter":
            return True
        frame = frame.f_back
    return False


def on_web_process_start(start):
    """在網頁程序裡執行 start()；網頁程序當掉重開時會再執行一次。"""
    global _master_pid
    if not hasattr(os, "register_at_fork") or not _loading_in_gunicorn_master():
        start()
        return
    if _master_pid is None:
        _master_pid = os.getpid()
        os.register_at_fork(before=_slim_master, after_in_child=_run_deferred)
    _deferred.append(start)


def _slim_master():
    """分出網頁程序前，先還掉載入時的暫存，並固定共用的部分，兩個程序才能共用同一份。"""
    if os.getpid() != _master_pid:
        return
    try:
        import ctypes
        gc.collect()
        ctypes.CDLL(None).malloc_trim(0)
    except Exception:
        pass
    gc.freeze()


def _run_deferred():
    if os.getppid() != _master_pid:   # 網頁程序自己再分出的程序不用跑
        return
    for start in _deferred:
        try:
            start()
        except Exception as exc:
            print("⚠️ 開機背景工作啟動失敗：%s" % type(exc).__name__, flush=True)
    print("▶ 背景計時工作已在網頁程序啟動（%d 組）" % len(_deferred), flush=True)
