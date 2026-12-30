"""證交所連不上時的備援：由 GitHub Actions 代抓，網站照原本的程式讀。

2026-12-30 起新加坡主機連 www / openapi.twse.com.tw 會一直逾時，別的地方正常。
做法：直接連線失敗的網址記下來，scripts/twse_relay_worker.py 代抓後傳回來存在本機
暫存檔；下次同一個要求就拿那份回應。直接連得到時一律用直接的結果。
不寫資料庫 (不增加 Supabase 流量)，重啟後暫存清空、需要時會重抓。
"""
import base64
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from flask import abort, jsonify, request
from requests.adapters import HTTPAdapter
from requests.structures import CaseInsensitiveDict

HOSTS = {"www.twse.com.tw", "openapi.twse.com.tw"}
AUDIENCE = "https://stock-bot-6xct.onrender.com/cron/twse-relay"
WORKFLOW = "/.github/workflows/twse-relay.yml@refs/heads/main"

MAX_AGE = 26 * 3600      # 代抓的回應最多用這麼久
REFRESH_AFTER = 600      # 還有人要、且超過這麼久就重抓
WANT_TTL = 2 * 3600      # 這麼久沒人要就不再抓
DOWN_SECONDS = 300       # 連線失敗後這段時間，有代抓資料就不再乾等逾時
MAX_BODY = 12 * 1024 * 1024
_KEY = re.compile(r"[0-9a-f]{64}")

_down_until = 0.0
_original_send = HTTPAdapter.send


def _folder():
    path = Path(os.environ.get("TWSE_RELAY_DIR") or Path(tempfile.gettempdir()) / "twse-relay")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sent_body(prepared):
    body = prepared.body or b""
    return body.encode() if isinstance(body, str) else body


def _key(prepared):
    raw = b"\n".join((prepared.method.encode(), prepared.url.encode(), _sent_body(prepared)))
    return hashlib.sha256(raw).hexdigest()


def _write(path, data):
    handle, temp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(handle, "wb") as stream:
        stream.write(data)
    os.replace(temp, path)


def _age(path):
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return float("inf")


def _want(prepared):
    try:
        item = dict(method=prepared.method, url=prepared.url,
                    body=base64.b64encode(_sent_body(prepared)).decode(),
                    content_type=prepared.headers.get("Content-Type", ""))
        _write(_folder() / (_key(prepared) + ".want"), json.dumps(item).encode())
    except (OSError, TypeError):
        pass  # 暫存寫不進去就當沒有備援，原本的錯誤照常往外丟


def _saved(prepared):
    path = _folder() / (_key(prepared) + ".body")
    if _age(path) > MAX_AGE:
        return None
    try:
        kind, _, content = path.read_bytes().partition(b"\n")
    except OSError:
        return None
    response = requests.Response()
    response.status_code = 200
    response.reason = "OK"
    response._content = content
    response._content_consumed = True
    response.headers = CaseInsensitiveDict({"Content-Type": kind.decode("latin-1")})
    response.encoding = requests.utils.get_encoding_from_headers(response.headers)
    response.url = prepared.url
    response.request = prepared
    return response


def _send(adapter, prepared, *args, **kwargs):
    global _down_until
    if urlsplit(prepared.url).hostname not in HOSTS or os.environ.get("TWSE_RELAY") == "0":
        return _original_send(adapter, prepared, *args, **kwargs)
    if time.monotonic() < _down_until:
        response = _saved(prepared)
        if response is not None:
            _want(prepared)
            return response
    try:
        response = _original_send(adapter, prepared, *args, **kwargs)
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
        _down_until = time.monotonic() + DOWN_SECONDS
        _want(prepared)
        response = _saved(prepared)
        if response is None:
            raise
        return response
    _down_until = 0.0
    return response


HTTPAdapter.send = _send


def wanted():
    """代抓程式該抓的清單；順便清掉過期檔案。"""
    out = []
    for path in _folder().iterdir():
        if _age(path) > (WANT_TTL if path.suffix == ".want" else MAX_AGE):
            path.unlink(missing_ok=True)
        elif path.suffix == ".want" and _age(path.with_suffix(".body")) > REFRESH_AFTER:
            try:
                out.append(dict(json.loads(path.read_bytes()), key=path.stem))
            except (OSError, ValueError):
                continue
    return out


def _require_worker():
    from taiex_cron_auth import REPOSITORY, authorized

    # 只認本庫 main 上這一支 workflow 的 GitHub 身分，不靠共用密碼。
    if not authorized(request.headers, None, None, audience=AUDIENCE, workflow=REPOSITORY + WORKFLOW):
        abort(403)


def cron_twse_relay_wanted():
    _require_worker()
    return jsonify(wanted=wanted())


def cron_twse_relay_store(key):
    _require_worker()
    # 只收自己列出來要抓的網址，不能塞別的。
    if not _KEY.fullmatch(key) or not (_folder() / (key + ".want")).exists():
        abort(404)
    if (request.content_length or 0) > MAX_BODY:
        abort(413)
    content = request.get_data()
    if not content:
        abort(400)
    kind = request.headers.get("Content-Type", "").split("\n")[0]
    _write(_folder() / (key + ".body"), kind.encode("latin-1", "ignore") + b"\n" + content)
    print("🔁 證交所代抓收到 %s bytes" % len(content), flush=True)
    return jsonify(ok=True)


def register(app):
    app.add_url_rule("/cron/twse-relay", view_func=cron_twse_relay_wanted, methods=["GET"])
    app.add_url_rule("/cron/twse-relay/<key>", view_func=cron_twse_relay_store, methods=["POST"])
