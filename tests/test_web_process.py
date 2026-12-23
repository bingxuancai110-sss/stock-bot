"""開機背景工作要跑在服務網頁的程序，不能留在 gunicorn 主程序。用真的 gunicorn 驗證。"""
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("gunicorn")
ROOT = Path(__file__).resolve().parents[1]
APP = """
import os, threading
from web_process import on_web_process_start
ran = []
threads = []
def start():
    ran.append(os.getpid())
    t = threading.Timer(0.05, lambda: threads.append(os.getpid())); t.daemon = True; t.start()
on_web_process_start(start)
def app(environ, start_response):
    start_response("200 OK", [("Content-Type", "text/plain")])
    return [repr((os.getpid(), os.getppid(), ran, threads)).encode()]
"""


def _ask(port):
    deadline = time.time() + 15
    while True:
        try:
            body = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                "http://127.0.0.1:%d/" % port, timeout=2).read().decode()
            result = eval(body)
            if result[3]:
                return result
        except OSError:
            pass
        assert time.time() < deadline, "gunicorn 沒有起來"
        time.sleep(0.1)


@pytest.mark.parametrize("preload", [True, False])
def test_boot_jobs_run_in_the_process_that_serves_pages(tmp_path, preload):
    (tmp_path / "boot_app.py").write_text(APP, encoding="utf-8")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = dict(os.environ, PYTHONPATH="%s%s%s" % (tmp_path, os.pathsep, ROOT))
    env.pop("GUNICORN_CMD_ARGS", None)
    command = [sys.executable, "-m", "gunicorn", "boot_app:app", "--workers", "1", "--threads", "2",
               "--bind", "127.0.0.1:%d" % port, "--log-level", "error"] + (["--preload"] if preload else [])
    server = subprocess.Popen(command, env=env, cwd=tmp_path)
    try:
        pid, parent, ran, threads = _ask(port)
        assert parent == server.pid and ran == [pid] and threads == [pid]
        os.kill(pid, signal.SIGKILL)   # 網頁程序當掉：主程序再開一個，背景工作也要跟著回來
        time.sleep(0.5)
        again, _, ran, threads = _ask(port)
        assert again != pid and ran == [again] and threads == [again]
    finally:
        server.terminate()
        server.wait(10)


def test_outside_gunicorn_jobs_start_at_once():
    sys.path.insert(0, str(ROOT))
    from web_process import on_web_process_start
    ran = []
    on_web_process_start(lambda: ran.append(1))
    assert ran == [1]
