"""Web Push encryption (RFC 8291), VAPID (RFC 8292) and the LINE→App mirror."""
import ast
import json
import os
import re
import struct
import threading
import time
from types import SimpleNamespace
from urllib.parse import urlparse

import jwt
import pytest
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import web_push
from pathlib import Path
from tests.main_function_loader import source

ROOT_STATIC = Path(__file__).resolve().parents[1] / "static"


def _hmac(key, data):
    mac = hmac.HMAC(key, hashes.SHA256())
    mac.update(data)
    return mac.finalize()


def _receiver():
    """A browser-side key pair + auth secret, as PushManager.subscribe would create."""
    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)
    auth = os.urandom(16)
    return private, public, auth


def _decrypt(body, ua_private, ua_public, auth):
    """Independent receiver-side implementation of RFC 8291 §3.4 / RFC 8188."""
    salt = body[:16]
    rs, idlen = struct.unpack(">IB", body[16:21])
    as_public = body[21:21 + idlen]
    ciphertext = body[21 + idlen:]
    assert rs == 4096 and idlen == 65 and len(ciphertext) <= rs
    as_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public)
    ecdh = ua_private.exchange(ec.ECDH(), as_key)
    ikm = _hmac(_hmac(auth, ecdh), b"WebPush: info\x00" + ua_public + as_public + b"\x01")
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    padded = AESGCM(cek).decrypt(nonce, ciphertext, None)
    assert padded.endswith(b"\x02")
    return padded[:-1]


def test_payload_round_trips_through_an_independent_receiver():
    ua_private, ua_public, auth = _receiver()
    payload = web_push.build_payload("台積電 跌破均線", "2330 現價 1,020\n跌幅 -3.2%", "/web/positions", "anomaly")
    body = web_push.encrypt_payload(payload, web_push.b64url_encode(ua_public), web_push.b64url_encode(auth))
    data = json.loads(_decrypt(body, ua_private, ua_public, auth))
    assert data == {"title": "台積電 跌破均線", "body": "2330 現價 1,020\n跌幅 -3.2%",
                    "url": "/web/positions", "tag": "anomaly"}


def test_each_message_uses_fresh_salt_and_sender_key():
    _, ua_public, auth = _receiver()
    a = web_push.encrypt_payload(b"x", web_push.b64url_encode(ua_public), web_push.b64url_encode(auth))
    b = web_push.encrypt_payload(b"x", web_push.b64url_encode(ua_public), web_push.b64url_encode(auth))
    assert a[:16] != b[:16] and a[21:86] != b[21:86]


def test_bad_subscription_keys_are_rejected():
    with pytest.raises(ValueError):
        web_push.encrypt_payload(b"x", web_push.b64url_encode(b"\x04" * 10), web_push.b64url_encode(os.urandom(16)))


def test_vapid_header_is_a_valid_es256_jwt_for_the_push_origin():
    key = web_push.load_private_key(web_push.generate_vapid_private_pem())
    header = web_push.vapid_authorization("https://web.push.apple.com/abc/def", key,
                                          "https://stock-bot-6xct.onrender.com")
    token = re.search(r"t=([^,]+)", header)[1]
    k = re.search(r"k=(\S+)", header)[1]
    assert k == web_push.vapid_public_key_b64(key) and len(web_push.b64url_decode(k)) == 65
    claims = jwt.decode(token, key.public_key(), algorithms=["ES256"],
                        audience="https://web.push.apple.com")
    assert claims["sub"] == "https://stock-bot-6xct.onrender.com"
    assert 0 < claims["exp"] - time.time() <= 24 * 3600


def test_long_bodies_are_trimmed_and_urls_stay_local():
    raw = web_push.build_payload("t", "長" * 5000, "https://evil.example/")
    data = json.loads(raw)
    assert len(raw) <= web_push.MAX_PAYLOAD and data["url"] == "/web/notifications"


def test_apple_devices_can_show_the_message_without_the_service_worker():
    data = json.loads(web_push.build_payload("台達電 跌破月線", "賠 25%", "/web/positions", "level-2308", site="https://x.example/"))
    assert data["web_push"] == 8030 and "mutable" not in data  # 系統直接顯示，不必先叫醒 App
    assert data["notification"] == {"title": "台達電 跌破月線", "body": "賠 25%", "silent": False,
                                    "navigate": "https://x.example/web/positions", "tag": "level-2308"}
    assert (data["title"], data["body"], data["url"]) == ("台達電 跌破月線", "賠 25%", "/web/positions")  # 舊系統照舊
    raw = web_push.build_payload("t", "長" * 5000, site="https://x.example")
    assert len(raw) <= web_push.MAX_PAYLOAD and json.loads(raw)["notification"]["body"] == json.loads(raw)["body"]


def test_send_posts_encrypted_body_with_required_headers():
    ua_private, ua_public, auth = _receiver()
    key = web_push.load_private_key(web_push.generate_vapid_private_pem())
    seen = {}

    class Session:
        def post(self, url, data, headers, timeout):
            seen.update(url=url, data=data, headers=headers)
            return SimpleNamespace(status_code=201)

    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/xyz",
           "p256dh": web_push.b64url_encode(ua_public), "auth": web_push.b64url_encode(auth)}
    assert web_push.send(sub, b'{"title":"hi"}', key, "https://x.example", session=Session()) == 201
    assert seen["headers"]["Content-Encoding"] == "aes128gcm" and seen["headers"]["TTL"] == "86400"
    assert _decrypt(seen["data"], ua_private, ua_public, auth) == b'{"title":"hi"}'
    with pytest.raises(ValueError):
        web_push.send(dict(sub, endpoint="http://fcm.googleapis.com/x"), b"x", key, "s", session=Session())


# ── main.py wiring ──

def _fn(name):
    match = re.search(r'(?ms)^def ' + re.escape(name) + r'\b.*?(?=^def |^@|^class |^# ──|\Z)', source())
    assert match, name
    return ast.get_source_segment(match[0], ast.parse(match[0]).body[0])  # 只取函式本身，不帶到後面的變數


@pytest.fixture
def ns():
    ns = {"_admin_console": __import__("types").SimpleNamespace(is_blocked=lambda uid: False), "urlparse": urlparse, "threading": threading, "time": time,
          "_WEB_PUSH_ALLOWED_HOSTS": ("push.apple.com", "fcm.googleapis.com",
                                      "push.services.mozilla.com", "notify.windows.com")}
    for name in ("_web_push_endpoint_allowed", "_line_message_text", "_mirror_line_push_to_web",
                 "_push_line_with_retry"):
        exec(_fn(name), ns)
    return ns


@pytest.mark.parametrize("endpoint,ok", [
    ("https://web.push.apple.com/QGx", True),
    ("https://fcm.googleapis.com/fcm/send/abc", True),
    ("https://updates.push.services.mozilla.com/wpush/v2/x", True),
    ("https://evil.example/push.apple.com", False),
    ("https://push.apple.com.evil.example/x", False),
    ("http://web.push.apple.com/x", False),
    ("https://169.254.169.254/latest", False),
])
def test_only_known_push_services_are_accepted(ns, endpoint, ok):
    assert ns["_web_push_endpoint_allowed"](endpoint) is ok


def test_line_messages_become_notification_text(ns):
    text = ns["_line_message_text"]
    assert text(SimpleNamespace(text="hello")) == "hello"
    assert text(SimpleNamespace(alt_text="卡片摘要")) == "卡片摘要"
    assert text([SimpleNamespace(text="a"), SimpleNamespace(alt_text="b")]) == "a\nb"


def _wire(ns, subs, line_too):
    calls = {"web": [], "line": []}
    ns["_web_push_subscriptions"] = lambda uid: subs
    ns["_web_push_line_too"] = lambda uid: line_too
    ns["send_web_push"] = lambda uid, title, body, subscriptions=None: calls["web"].append((uid, title, body))
    ns["line_bot_api"] = SimpleNamespace(push_message=lambda uid, msg: calls["line"].append(uid))
    # Google 帳號綁了 LINE 就送到綁定的 LINE，沒綁就不送 LINE。
    ns["_line_chat_id"] = lambda uid: {"google:1": "Ulinked"}.get(uid, None if uid.startswith("google:") else uid)
    return calls


def _join_threads():
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon:
            t.join(timeout=2)


def test_line_push_is_mirrored_to_the_app(ns):
    calls = _wire(ns, [{"endpoint": "e"}], line_too=True)
    ns["_push_line_with_retry"]("U1", SimpleNamespace(text="異常提醒\n2330 急跌"))
    _join_threads()
    assert calls["web"] == [("U1", "異常提醒", "2330 急跌")] and calls["line"] == ["U1"]


def test_morning_brief_gets_its_own_app_notification_that_opens_the_panel(ns):
    calls = _wire(ns, [{"endpoint": "e"}], line_too=False)
    ns["send_web_push"] = lambda uid, title, body, subscriptions=None, url=None, tag=None, urgency=None: calls["web"].append((uid, title, body, url, tag, urgency))
    msg = SimpleNamespace(alt_text="🔥 今日值得注意\n月線",
                          _app_push={"title": "盤前早報", "body": "昨夜美股：費城半導體 +1.30%",
                                     "url": "/web/portfolio?open=morning", "tag": "morning-brief"})
    ns["_push_line_with_retry"]("U1", msg)
    _join_threads()
    assert calls["web"] == [("U1", "盤前早報", "昨夜美股：費城半導體 +1.30%", "/web/portfolio?open=morning", "morning-brief", "high")]
    assert calls["line"] == []


def test_app_only_users_skip_line(ns):
    calls = _wire(ns, [{"endpoint": "e"}], line_too=False)
    ns["_push_line_with_retry"]("U1", SimpleNamespace(text="提醒"))
    _join_threads()
    assert calls["web"] and calls["line"] == []


def test_users_without_app_push_still_get_line(ns):
    calls = _wire(ns, [], line_too=False)
    ns["_push_line_with_retry"]("U1", SimpleNamespace(text="提醒"))
    assert calls["web"] == [] and calls["line"] == ["U1"]


def test_linked_google_accounts_get_line_at_their_line_and_unlinked_ones_skip_it(ns):
    calls = _wire(ns, [], line_too=False)
    ns["_push_line_with_retry"]("google:1", SimpleNamespace(text="提醒"))
    ns["_push_line_with_retry"]("google:2", SimpleNamespace(text="提醒"))
    assert calls["line"] == ["Ulinked"]


def _line_too_ns(admin, row):
    ns = {"time": time, "threading": threading, "_WEB_PUSH_CACHE_LOCK": threading.Lock(),
          "_WEB_PUSH_PREFS_CACHE": {}, "_WEB_PUSH_CACHE_SECONDS": 60,
          "is_admin": lambda uid: admin, "release_db_connection": lambda c: None}

    class Cur:
        def execute(self, *a):
            pass

        def fetchone(self):
            return row

        def close(self):
            pass

    ns["get_db_connection"] = lambda: SimpleNamespace(cursor=Cur, rollback=lambda: None)
    exec(_fn("_web_push_line_too"), ns)
    return ns["_web_push_line_too"]


def test_only_admins_can_keep_line_alongside_app_push():
    assert _line_too_ns(admin=False, row=(True,))("U1") is False
    assert _line_too_ns(admin=True, row=None)("U1") is True
    assert _line_too_ns(admin=True, row=(False,))("U1") is False


def test_line_choice_is_admin_only_in_api_and_card():
    src = source()
    assert 'if "lineToo" in data and not is_admin(uid):' in src
    assert '"canChooseLine": admin' in src
    assert 'class="push-row" data-push-line-row hidden' in src
    js = (ROOT_STATIC / "push-settings.js").read_text(encoding="utf-8")
    assert "show(card.querySelector('[data-push-line-row]'), !!cfg.canChooseLine)" in js


def _quota_ns(app_only_ids, max_users=2):
    ns = {"PUSH_MAX_USERS": max_users,
          "_web_push_subscriptions": lambda uid: [1] if uid in app_only_ids else [],
          "_web_push_line_too": lambda uid: False}
    exec(_fn("_uses_app_push_only"), ns)
    exec(_fn("_apply_line_push_quota"), ns)
    return ns["_apply_line_push_quota"]


def test_app_only_users_are_not_capped_by_line_quota():
    quota = _quota_ns(app_only_ids={"A1", "A2", "A3", "A4"}, max_users=2)
    targets, over = quota(["L1", "A1", "L2", "A2", "L3", "A3", "A4", "L4"])
    assert targets == ["L1", "A1", "L2", "A2", "A3", "A4"]
    assert over == 2


def test_everyone_can_choose_app_notification_types():
    src = source()
    body = _fn("web_push_prefs")
    assert "abort(403)" in body and 'columns = {"daily": "daily", "anomaly": "anomaly", "swing": "swing", "monthly": "monthly", "trim": "trim", "lineToo": "line_too", **_EV_PUSH_COLUMNS}' in body
    # App 勾選的人會進每日與異常名單，但必須真的有推播訂閱。
    assert "WHERE p.daily AND EXISTS (SELECT 1 FROM web_push_subscriptions" in _fn("get_notify_users")
    assert "p.anomaly" in _fn("get_anomaly_notify_users")
    assert "ADD COLUMN IF NOT EXISTS daily BOOLEAN" in src
    # 第一次開啟推播時兩種通知預設打開。
    assert "INSERT INTO web_push_prefs (user_id, daily, anomaly) VALUES (%s, TRUE, TRUE)" in _fn("web_push_subscribe")
    # push_to_users 與排行榜結算都改用新的額度函式
    assert "_apply_line_push_quota(users)" in _fn("push_to_users")
    assert "targets[:PUSH_MAX_USERS]" not in src


def test_push_tables_are_hidden_from_the_public_api():
    src = source()
    for table in ("web_push_subscriptions", "web_push_prefs", "app_secrets"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in src
    assert 'for _push_table in ("web_push_subscriptions", "web_push_prefs", "app_secrets", "web_app_installs", "zone_alerts", "zone_alert_events")' in src
    assert "ENABLE ROW LEVEL SECURITY" in src
