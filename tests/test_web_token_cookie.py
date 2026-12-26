"""Session tokens must live only in the HttpOnly cookie, never in page URLs."""
import hashlib
import re
import threading
from unittest.mock import MagicMock

import pytest
from flask import Flask, abort, make_response, redirect, request

from tests.main_function_loader import source

GOOD = "good-token"


def _fn(name):
    match = re.search(r'(?ms)^def ' + re.escape(name) + r'\b.*?(?=^def |^@|^class |^# ──|\Z)', source())
    assert match, name
    return match[0]


@pytest.fixture
def env():
    revoked = []
    conn = MagicMock()
    ns = {
        "Flask": Flask, "request": request, "redirect": redirect, "make_response": make_response,
        "abort": abort, "WEB_SESSION_DAYS": 180, "threading": threading, "hashlib": hashlib,
        "_WEB_TOKEN_HASH_PREFIX": "h:",
        "_WEB_SESSION_CACHE": {GOOD: (0, "u1")}, "_WEB_SESSION_CACHE_LOCK": threading.RLock(),
        "resolve_web_token": lambda token: "u1" if token == GOOD else None,
        "_LINK_AGE_CACHE": {}, "_LINK_LOGIN_SINCE": "2026-12-26 23:45:00+08", "RETIRED_LINK_HTML": "",
        "render_page": lambda title, body: f"<h1>{title}</h1>", "NEED_LOGIN_HTML": "",
        "get_db_connection": lambda: conn, "release_db_connection": lambda c: None,
    }
    for name in ("_web_session_cookie_kwargs", "_is_top_level_navigation",
                 "_move_url_token_to_cookie", "_ignore_retired_url_token", "_is_retired_link",
                 "_retired_link_page", "current_web_user", "preserve_web_token", "web_login",
                 "web_session_adopt", "_revoke_web_token", "_web_token_key",
                 "_web_token_lookup_keys"):
        exec(_fn(name), ns)
    app = Flask(__name__)
    conn.cursor.return_value.fetchone.side_effect = lambda: (ns["old_link"],)
    ns["old_link"] = False
    app.before_request(ns["_move_url_token_to_cookie"])
    app.before_request(ns["_ignore_retired_url_token"])
    app.add_url_rule("/web/api/who", "who", view_func=lambda: ns["current_web_user"]() or "nobody")
    app.add_url_rule("/web/login", view_func=ns["web_login"])
    app.add_url_rule("/web/session/adopt", view_func=ns["web_session_adopt"], methods=["POST"])
    app.add_url_rule("/web/portfolio", "page", view_func=lambda: "page")
    app.add_url_rule("/web/api/thing", "api", view_func=lambda: "api")
    ns["conn"] = conn
    ns["revoked"] = revoked
    return app.test_client(), ns


NAV = {"Sec-Fetch-Mode": "navigate", "Accept": "text/html"}


def _cookie(resp):
    return [h for h in resp.headers.getlist("Set-Cookie") if h.startswith("stockbot_token=")]


def test_url_token_moves_to_cookie_and_clean_redirect(env):
    client, _ = env
    resp = client.get(f"/web/portfolio?tab=x&t={GOOD}&auth_recover=1", headers=NAV)
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/web/portfolio?tab=x"
    cookie = _cookie(resp)[0]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=Lax" in cookie
    assert resp.headers["Referrer-Policy"] == "no-referrer"


def test_invalid_url_token_is_dropped_without_cookie(env):
    client, _ = env
    resp = client.get("/web/portfolio?t=stolen-or-expired", headers=NAV)
    assert resp.status_code == 302 and resp.headers["Location"] == "/web/portfolio"
    assert not _cookie(resp)


@pytest.mark.parametrize("path,headers", [
    (f"/web/portfolio?fragment=1&t={GOOD}", NAV),
    (f"/web/api/thing?t={GOOD}", NAV),
    (f"/web/portfolio?t={GOOD}", {"Sec-Fetch-Mode": "cors", "Accept": "*/*"}),
])
def test_background_requests_are_not_redirected(env, path, headers):
    client, _ = env
    assert client.get(path, headers=headers).status_code == 200


def test_login_link_sets_cookie_and_lands_on_clean_url(env):
    client, _ = env
    resp = client.get(f"/web/login?t={GOOD}", headers=NAV)
    assert resp.status_code == 302 and resp.headers["Location"] == "/web/portfolio"
    assert "SameSite=Lax" in _cookie(resp)[0]
    assert client.get("/web/login?t=bad", headers=NAV).status_code == 401


def test_page_links_no_longer_get_token(env):
    _, ns = env
    html = '<a href="/web/positions">x</a><form action="/web/trades" method="post">'
    app = Flask(__name__)
    with app.test_request_context(f"/web/portfolio?t={GOOD}", headers={"Cookie": f"stockbot_token={GOOD}"}):
        assert ns["preserve_web_token"](html) == html


def test_localstorage_token_adopted_by_post_body_only(env):
    client, _ = env
    ok = client.post("/web/session/adopt", json={"token": GOOD})
    assert ok.status_code == 204 and _cookie(ok)
    assert client.post("/web/session/adopt", json={"token": "nope"}).status_code == 401
    cross = client.post("/web/session/adopt", json={"token": GOOD},
                        headers={"Origin": "https://evil.example"})
    assert cross.status_code == 403


def test_logout_revokes_token_in_database(env):
    _, ns = env
    assert ns["_revoke_web_token"](GOOD) is True
    sql, params = ns["conn"].cursor.return_value.execute.call_args[0]
    assert sql.startswith("DELETE FROM web_sessions")
    assert params == (["h:" + hashlib.sha256(GOOD.encode()).hexdigest(), GOOD],)
    assert GOOD not in ns["_WEB_SESSION_CACHE"]
    assert ns["_revoke_web_token"]("") is False


def test_server_code_no_longer_builds_token_urls():
    src = source()
    for pattern in (r'[?&]t=\{quote\(', r'"[?&]t=" \+ quote\(', r"localStorage\.setItem\('stockbot_web_token'"):
        assert not re.search(pattern, src), pattern


@pytest.mark.parametrize("path", ["/web/portfolio", "/web/admin", "/web/login"])
def test_links_sent_before_the_cutoff_no_longer_log_in(env, path):
    client, ns = env
    ns["old_link"] = True
    resp = client.get(f"{path}?t={GOOD}", headers=NAV)
    assert resp.status_code == 401 and "連結已失效" in resp.text and not _cookie(resp)
    assert client.get(f"/web/api/who?t={GOOD}").text == "nobody"
    assert client.post("/web/session/adopt", json={"token": GOOD}).status_code == 401


def test_browsers_already_logged_in_keep_working(env):
    client, ns = env
    ns["old_link"] = True
    client.set_cookie("stockbot_token", GOOD, secure=False)
    assert client.get("/web/api/who").text == "u1"
    assert client.get(f"/web/api/who?t={GOOD}").text == "u1"
    assert client.get(f"/web/portfolio?t={GOOD}", headers=NAV).headers["Location"] == "/web/portfolio"
    # 帶著別把舊連結進來：用自己的登入，不會變成別人，也不會被擋。
    assert client.get("/web/api/who?t=another-old-link").text == "u1"
    for path in ("/web/portfolio", "/web/login"):
        resp = client.get(f"{path}?t=another-old-link", headers=NAV)
        assert resp.status_code == 302 and not _cookie(resp)


def test_a_database_error_never_lets_a_link_in(env):
    client, ns = env
    ns["conn"].cursor.side_effect = RuntimeError("down")
    assert client.get(f"/web/api/who?t={GOOD}").text == "nobody"
    assert not ns["_LINK_AGE_CACHE"]
