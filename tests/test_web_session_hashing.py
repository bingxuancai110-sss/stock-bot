"""Session tokens are stored hashed, and a host move never puts the token in a URL."""
import hashlib
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from flask import Flask, request

from tests.main_function_loader import source


def _fn(name):
    match = re.search(r'(?ms)^(?:@app\.\w+\(.*?\)\n)*def ' + re.escape(name)
                      + r'\b.*?(?=^def |^@|^class |^# ??|^_[A-Z_]+ = |\Z)', source())
    assert match, name
    text = match[0]
    return re.sub(r'(?m)^@app\.\w+\(.*?\)\n', '', text)


class FakeDB:
    """Just enough of web_sessions / web_login_handoffs for these functions."""

    def __init__(self):
        self.sessions = {}   # token column -> (user_id, expires_at)
        self.handoffs = {}   # code_hash -> (user_id, expires_at)
        self.statements = []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass


class FakeCursor:
    def __init__(self, db):
        self.db, self._row, self.rowcount = db, None, 0

    def close(self):
        pass

    def fetchone(self):
        return self._row

    def execute(self, sql, params=()):
        db, now = self.db, datetime.now(timezone.utc)
        sql_flat = " ".join(sql.split())
        db.statements.append((sql_flat, params))
        if sql_flat.startswith("INSERT INTO web_sessions"):
            db.sessions[params[0]] = (params[1], now + timedelta(days=params[2]))
        elif sql_flat.startswith("SELECT token, user_id, expires_at FROM web_sessions"):
            keys, preferred = params
            hits = [k for k in keys if k in db.sessions and db.sessions[k][1] > now]
            hits.sort(key=lambda k: k != preferred)
            self._row = (hits[0],) + db.sessions[hits[0]] if hits else None
        elif sql_flat.startswith("UPDATE web_sessions SET token = %s WHERE token = %s"):
            new, old = params
            db.sessions[new] = db.sessions.pop(old)
        elif sql_flat.startswith("UPDATE web_sessions SET expires_at"):
            pass
        elif sql_flat.startswith("DELETE FROM web_sessions"):
            for key in params[0]:
                db.sessions.pop(key, None)
        elif sql_flat.startswith("INSERT INTO web_login_handoffs"):
            db.handoffs[params[0]] = (params[1], now + timedelta(seconds=params[2]))
        elif sql_flat.startswith("DELETE FROM web_login_handoffs"):
            entry = db.handoffs.pop(params[0], None)
            self._row = (entry[0],) if entry and entry[1] > now else None
        else:
            raise AssertionError(sql_flat)


@pytest.fixture
def ns():
    db = FakeDB()
    ns = {
        "hashlib": hashlib, "secrets": secrets, "threading": threading, "time": time,
        "datetime": datetime, "timedelta": timedelta, "timezone": timezone,
        "request": request, "urlparse": urlparse, "urlencode": urlencode,
        "WEB_SESSION_DAYS": 180, "_WEB_TOKEN_HASH_PREFIX": "h:",
        "_WEB_LOGIN_HANDOFF_SECONDS": 60,
        "_WEB_SESSION_CACHE": {}, "_WEB_SESSION_CACHE_LOCK": threading.RLock(),
        "_WEB_SESSION_CACHE_TTL": 0.0,
        "_cache_web_session": lambda token, uid: None,
        "get_db_connection": lambda: db, "release_db_connection": lambda c: None,
        "connection_pool": None,
    }
    for name in ("_web_token_key", "_web_token_lookup_keys", "create_web_token",
                 "resolve_web_token", "_revoke_web_token", "_web_session_cookie_kwargs",
                 "_web_login_handoff_hash", "_create_web_login_handoff",
                 "_consume_web_login_handoff", "_safe_local_next", "web_session_handoff",
                 "_redirect_to_canonical_host"):
        exec(_fn(name), ns)
    ns["db"] = db
    return ns


def test_new_token_is_stored_only_as_hash(ns):
    token = ns["create_web_token"]("u1")
    assert token not in ns["db"].sessions
    assert list(ns["db"].sessions) == ["h:" + hashlib.sha256(token.encode()).hexdigest()]
    assert ns["resolve_web_token"](token) == "u1"


def test_stored_hash_cannot_be_used_as_a_token(ns):
    ns["create_web_token"]("u1")
    stored = next(iter(ns["db"].sessions))
    assert ns["resolve_web_token"](stored) is None


def test_legacy_plaintext_row_still_works_and_is_converted(ns):
    ns["db"].sessions["old-token"] = ("u2", datetime.now(timezone.utc) + timedelta(days=90))
    assert ns["resolve_web_token"]("old-token") == "u2"
    assert "old-token" not in ns["db"].sessions
    assert ns["_web_token_key"]("old-token") in ns["db"].sessions
    assert ns["resolve_web_token"]("old-token") == "u2"


def test_logout_removes_hashed_and_legacy_rows(ns):
    token = ns["create_web_token"]("u1")
    ns["db"].sessions["legacy"] = ("u1", datetime.now(timezone.utc) + timedelta(days=9))
    assert ns["_revoke_web_token"](token) and ns["_revoke_web_token"]("legacy")
    assert ns["db"].sessions == {}


def _canonical_app(ns, canonical):
    ns["_CANONICAL_BASE_URL"] = canonical
    app = Flask(__name__)
    app.before_request(ns["_redirect_to_canonical_host"])
    app.add_url_rule("/web/session/handoff", "handoff", view_func=ns["web_session_handoff"])
    app.add_url_rule("/web/positions", "positions", view_func=lambda: "positions")
    return app.test_client()


def test_host_move_sends_one_time_code_not_the_token(ns):
    token = ns["create_web_token"]("u1")
    old = _canonical_app(ns, "https://new.example")
    old.set_cookie("stockbot_token", token, domain="old.example")
    resp = old.get("/web/positions?tab=x", base_url="https://old.example")
    assert resp.status_code == 308
    location = resp.headers["Location"]
    assert token not in location
    parsed = urlparse(location)
    assert parsed.netloc == "new.example" and parsed.path == "/web/session/handoff"
    qs = parse_qs(parsed.query)
    assert qs["next"] == ["/web/positions?tab=x"]
    code = qs["code"][0]
    assert code not in ns["db"].handoffs  # stored hashed

    new = _canonical_app(ns, "https://new.example")
    landed = new.get(f"/web/session/handoff?{parsed.query}", base_url="https://new.example")
    assert landed.status_code == 302 and landed.headers["Location"] == "/web/positions?tab=x"
    cookie = [h for h in landed.headers.getlist("Set-Cookie") if h.startswith("stockbot_token=")]
    assert cookie and "HttpOnly" in cookie[0]
    new_token = cookie[0].split(";")[0].split("=", 1)[1]
    assert new_token != token and ns["resolve_web_token"](new_token) == "u1"

    reused = new.get(f"/web/session/handoff?{parsed.query}", base_url="https://new.example")
    assert not [h for h in reused.headers.getlist("Set-Cookie") if h.startswith("stockbot_token=")]


def test_host_move_without_login_just_redirects(ns):
    old = _canonical_app(ns, "https://new.example")
    resp = old.get("/web/positions", base_url="https://old.example")
    assert resp.headers["Location"] == "https://new.example/web/positions"
    assert ns["db"].handoffs == {}


@pytest.mark.parametrize("value", ["https://evil.example/x", "//evil.example", "/\\evil", "", None])
def test_handoff_next_stays_on_site(ns, value):
    assert ns["_safe_local_next"](value) == "/web/portfolio"


def test_legacy_rows_are_bulk_hashed_later_and_handoffs_expire():
    src = source()
    assert re.search(r"Timer\(600, _hash_legacy_web_sessions\)", src)
    assert '"web_login_handoffs": ("expires_at", 0)' in src
    assert "CREATE TABLE IF NOT EXISTS web_login_handoffs" in src
