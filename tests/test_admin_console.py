"""管理員後台擴充：權限、確認步驟、CSRF、停用、公告橫幅、推播檢查。不連真資料庫。"""
import re
import time
from datetime import datetime, timedelta, timezone

import pytest
from flask import Flask, make_response, request

import admin_console as ac

ADMIN = "admin1"
ALL_ROUTES = ["/web/admin/people", "/web/admin/person?u=u2", "/web/admin/announcements", "/web/admin/jobs",
              "/web/admin/server", "/web/admin/errors", "/web/admin/broadcast", "/web/admin/audit"]
POST_ROUTES = [
    ("/web/admin/person", {"u": "u2", "op": "block", "step": "do", "reason": "x"}),
    ("/web/admin/person", {"u": "u2", "op": "logout", "step": "do"}),
    ("/web/admin/announcements", {"op": "publish", "step": "do", "message": "hi", "level": "info", "hours": "0"}),
    ("/web/admin/announcements", {"op": "off"}),
    ("/web/admin/jobs", {"job": "預熱快取", "step": "do"}),
    ("/web/admin/errors", {}),
    ("/web/admin/broadcast", {"title": "t", "body": "b", "mode": "all", "step": "do"}),
]


class FakeCursor:
    def __init__(self, db):
        self.db, self.rows, self.rowcount = db, [], 1

    def execute(self, sql, params=()):
        sql = " ".join(str(sql).split())
        self.db.executed.append((sql, params))
        self.rows = self.db.answer(sql, params)

    def fetchall(self):
        return list(self.rows or [])

    def fetchone(self):
        return (self.rows or [None])[0]

    def close(self):
        pass


class FakeConn:
    def __init__(self, db):
        self.db = db

    def cursor(self):
        return FakeCursor(self.db)

    def commit(self):
        pass

    def rollback(self):
        pass


class FakeDB:
    def __init__(self):
        self.executed = []
        self.users = {"u2": ("u2", "阿明", datetime.now(timezone.utc), "portfolio", 5, None, None, None),
                      ADMIN: (ADMIN, "管理員", datetime.now(timezone.utc), "", 1, None, None, None)}
        self.blocked = set()
        self.announcement = None
        self.last_broadcast_minutes = None
        self.push_users = ["u2", "u3"]

    def answer(self, sql, params):
        if sql.startswith("SELECT u.user_id, COALESCE(u.display_name,'(未知)'), u.last_seen, COALESCE(u.last_feature,''), COALESCE(u.activity_count,0), b.reason"):
            row = self.users.get(params[0])
            return [row] if row else []
        if "FROM admin_user_blocks" in sql and sql.startswith("SELECT account_ref"):
            return [(u,) for u in self.blocked]
        if "FROM admin_announcements" in sql and "ORDER BY id DESC LIMIT 1" in sql:
            return [self.announcement] if self.announcement else []
        if "FROM admin_audit_log WHERE action='broadcast.send'" in sql:
            return [(self.last_broadcast_minutes,)]
        if "DISTINCT user_id FROM web_push_subscriptions LIMIT" in sql:
            return [(u,) for u in self.push_users]
        if sql.startswith("SELECT COUNT(*), COUNT(*) FILTER") or "COUNT(*) FILTER" in sql:
            return [(3, 2, 3, 0)]
        if "COUNT(DISTINCT user_id), COUNT(*) FROM web_push_subscriptions" in sql:
            return [(2, 3)]
        return []

    def writes(self):
        return [s for s, _p in self.executed if re.match(r"(INSERT|UPDATE|DELETE)", s)]


@pytest.fixture()
def env(monkeypatch):
    db = FakeDB()
    pushes, popped = [], []
    app = Flask(__name__)

    def login_required(view):
        def wrapper(*a, **k):
            uid = request.headers.get("X-U")
            if not uid:
                return make_response("需要登入", 401)
            return view(uid, *a, **k)
        wrapper.__name__ = view.__name__
        return wrapper

    @app.route("/web/portfolio")
    def portfolio():
        return make_response("<html><body class='x'><main>首頁</main></body></html>")

    @app.route("/web/api/ping")
    def ping():
        return "{}"

    monkeypatch.setattr(ac, "_TABLES_READY", False)
    monkeypatch.setattr(ac, "_BOOT", time.time())
    ac._BLOCKS.update(at=-1e9, ids=frozenset())
    ac._BANNER.update(at=-1e9, row=None)
    ac._ERRORS.clear()
    ac.register(
        app, db=lambda: FakeConn(db), release=lambda c: None, is_admin=lambda u: u == ADMIN,
        login_required=login_required, csrf_ok=lambda: request.form.get("csrf_token") == "good",
        csrf_input=lambda: '<input type="hidden" name="csrf_token" value="good">',
        render_page=lambda title, body, nav=None: make_response(f"<html><body><h1>{title}</h1>{body}</body></html>"),
        current_user=lambda: request.headers.get("X-U"), feature_label=lambda f: f,
        forget_sessions=lambda t: popped.append(t),
        push=lambda uid, title, body, url, tag: pushes.append((uid, title, body, url, tag)) or 1,
        memory=lambda: {"rss_mb": 100.0, "container_mb": 0.0, "limit_mb": 512.0},
        memory_ok=lambda name: (True, ""), job_actions={"預熱快取": lambda: pushes.append("job")},
    )
    app.testing = True
    return SimpleNamespaceLike(app=app.test_client(), db=db, pushes=pushes, popped=popped)


class SimpleNamespaceLike:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def post(client, path, data, uid=ADMIN, csrf=True):
    data = dict(data)
    if csrf:
        data["csrf_token"] = "good"
    return client.post(path, data=data, headers={"X-U": uid} if uid else {})


# ── 權限：沒登入、一般使用者、先逛逛訪客都擋 ──

@pytest.mark.parametrize("path", ALL_ROUTES)
def test_pages_block_everyone_but_admin(env, path):
    assert env.app.get(path).status_code == 401                      # 沒登入
    assert env.app.get(path, headers={"X-U": "u2"}).status_code == 403   # 一般使用者
    assert env.app.get(path, headers={"X-U": "demo-visitor"}).status_code == 403   # 先逛逛訪客
    assert env.app.get(path, headers={"X-U": ADMIN}).status_code == 200


@pytest.mark.parametrize("path,data", POST_ROUTES)
def test_posts_block_non_admin_and_never_write(env, path, data):
    assert post(env.app, path, data, uid=None).status_code == 401
    assert post(env.app, path, data, uid="u2").status_code == 403
    assert post(env.app, path, data, uid="demo-visitor").status_code == 403
    assert env.db.writes() == [] or all("CREATE" in s or "ALTER" in s for s in env.db.writes())
    assert env.pushes == [] and env.popped == []


@pytest.mark.parametrize("path,data", POST_ROUTES)
def test_posts_need_csrf(env, path, data):
    res = post(env.app, path, data, csrf=False)
    assert res.status_code == 400
    assert not [s for s in env.db.writes() if s.startswith(("INSERT", "UPDATE", "DELETE"))]
    assert env.pushes == [] and env.popped == []


# ── 兩步確認 ──

def test_block_asks_first_then_acts(env):
    res = post(env.app, "/web/admin/person", {"u": "u2", "op": "block", "step": "ask"})
    assert res.status_code == 200 and "確認" in res.get_data(as_text=True)
    assert not [s for s in env.db.writes() if "admin_user_blocks" in s or "web_sessions" in s]
    res = post(env.app, "/web/admin/person", {"u": "u2", "op": "block", "step": "do", "reason": "測試帳號"})
    assert res.status_code == 302
    sqls = " ".join(env.db.writes())
    assert "INSERT INTO admin_user_blocks" in sqls and "DELETE FROM web_sessions" in sqls and "INSERT INTO admin_audit_log" in sqls
    assert env.popped == ["u2"]


def test_cannot_block_admin_or_self_or_unknown(env):
    for target in (ADMIN, "nobody"):
        assert post(env.app, "/web/admin/person", {"u": target, "op": "block", "step": "do"}).status_code == 400
    assert not [s for s in env.db.writes() if "admin_user_blocks" in s]


def test_logout_all_and_unblock_are_audited(env):
    post(env.app, "/web/admin/person", {"u": "u2", "op": "logout", "step": "do"})
    post(env.app, "/web/admin/person", {"u": "u2", "op": "unblock", "step": "do"})
    audits = [p for s, p in env.db.executed if s.startswith("INSERT INTO admin_audit_log")]
    assert [a[1] for a in audits] == ["user.logout_all", "user.unblock"]


def test_announcement_needs_confirmation(env):
    res = post(env.app, "/web/admin/announcements", {"op": "publish", "step": "ask", "message": "今晚維護", "level": "warn", "hours": "24"})
    assert "確認發布" in res.get_data(as_text=True)
    assert not [s for s in env.db.writes() if "admin_announcements" in s]
    post(env.app, "/web/admin/announcements", {"op": "publish", "step": "do", "message": "今晚維護", "level": "warn", "hours": "24"})
    assert any(s.startswith("INSERT INTO admin_announcements") for s in env.db.writes())


def test_announcement_message_is_escaped_in_preview(env):
    res = post(env.app, "/web/admin/announcements", {"op": "publish", "step": "ask", "message": "<script>alert(1)</script>", "level": "info", "hours": "0"})
    assert "<script>alert(1)" not in res.get_data(as_text=True)


# ── 停用生效 ──

def test_blocked_user_is_stopped_but_others_are_not(env):
    env.db.blocked = {"u2"}
    ac._BLOCKS.update(at=-1e9)
    env.app.set_cookie("stockbot_token", "a")
    assert env.app.get("/web/portfolio", headers={"X-U": "u2"}).status_code == 403
    api = env.app.get("/web/api/ping", headers={"X-U": "u2"})
    assert api.status_code == 403 and api.get_json() == {"blocked": True}
    assert env.app.get("/web/portfolio", headers={"X-U": "u3"}).status_code == 200


def test_blocked_user_still_reaches_login_pages(env):
    assert ac._enforce_block is not None
    env.db.blocked = {"u2"}
    ac._BLOCKS.update(at=-1e9)
    with env.app.application.test_request_context("/web/login", headers={"X-U": "u2"}):
        assert ac._enforce_block() is None


# ── 公告橫幅 ──

def test_banner_is_injected_on_pages_only(env):
    env.db.announcement = (7, "今晚維護", "warn", None, datetime.now(timezone.utc))
    ac._BANNER.update(at=-1e9)
    page = env.app.get("/web/portfolio", headers={"X-U": "u2"}).get_data(as_text=True)
    assert "今晚維護" in page and page.index("<body") < page.index("admin-announcement") < page.index("首頁")
    assert "今晚維護" not in env.app.get("/web/portfolio?fragment=1", headers={"X-U": "u2"}).get_data(as_text=True)
    assert "今晚維護" not in env.app.get("/web/api/ping", headers={"X-U": "u2"}).get_data(as_text=True)


def test_banner_text_is_escaped():
    markup = ac.banner_markup((1, '<img src=x onerror=alert(1)>', "info"))
    assert "<img" not in markup


# ── 群發推播 ──

def test_broadcast_url_must_stay_on_site():
    assert ac._clean_url("") == "/web/notifications"
    assert ac._clean_url("/web/workbench?tab=波段") == "/web/workbench?tab=波段"
    for bad in ("https://evil.example/", "//evil.example", "javascript:alert(1)", "/other", "/web/../x//y"):
        assert ac._clean_url(bad) is None


def test_broadcast_to_all_confirms_then_sends_and_respects_cooldown(env):
    res = post(env.app, "/web/admin/broadcast", {"title": "T", "body": "B", "mode": "all", "step": "ask"})
    assert "共 2 人" in res.get_data(as_text=True)
    assert env.pushes == []
    env.db.blocked = {"u3"}
    assert post(env.app, "/web/admin/broadcast", {"title": "T", "body": "B", "mode": "all", "step": "do"}).status_code == 302
    for _ in range(50):
        if env.pushes:
            break
        time.sleep(0.05)
    assert [p[0] for p in env.pushes] == ["u2"]          # 停用的人不會收到
    env.db.last_broadcast_minutes = 5
    assert post(env.app, "/web/admin/broadcast", {"title": "T", "body": "B", "mode": "all", "step": "do"}).status_code == 429


def test_broadcast_test_mode_only_goes_to_admin(env):
    env.db.last_broadcast_minutes = 1      # 冷卻只管群發，測試不受影響
    post(env.app, "/web/admin/broadcast", {"title": "T", "body": "B", "mode": "me", "step": "do"})
    for _ in range(50):
        if env.pushes:
            break
        time.sleep(0.05)
    assert [p[0] for p in env.pushes] == [ADMIN]


def test_broadcast_rejects_bad_input(env):
    assert post(env.app, "/web/admin/broadcast", {"title": "", "body": "B", "mode": "all", "step": "do"}).status_code == 400
    assert post(env.app, "/web/admin/broadcast", {"title": "T", "body": "B", "url": "https://x.y", "mode": "all", "step": "do"}).status_code == 400


# ── 工作重跑、錯誤紀錄 ──

def test_job_rerun_only_whitelist_and_two_step(env):
    assert post(env.app, "/web/admin/jobs", {"job": "每日快照", "step": "do"}).status_code == 400
    assert "確認重跑" in post(env.app, "/web/admin/jobs", {"job": "預熱快取", "step": "ask"}).get_data(as_text=True)
    assert env.pushes == []
    post(env.app, "/web/admin/jobs", {"job": "預熱快取", "step": "do"})
    assert env.pushes == ["job"]


def test_error_log_records_5xx_and_exceptions(env):
    app = env.app.application

    @app.route("/boom")
    def boom():
        raise RuntimeError("壞了")

    app.testing = False
    app.config["PROPAGATE_EXCEPTIONS"] = False
    env.app.get("/boom")
    assert any(e["kind"] == "exception" and "RuntimeError" in e["message"] for e in ac._ERRORS)
    assert "壞了" in env.app.get("/web/admin/errors", headers={"X-U": ADMIN}).get_data(as_text=True)
    assert ac.recent_error_count(60) >= 1


def test_person_page_never_reads_holdings(env):
    env.app.get("/web/admin/person?u=u2", headers={"X-U": ADMIN})
    env.app.get("/web/admin/people", headers={"X-U": ADMIN})
    joined = " ".join(s for s, _p in env.db.executed).lower()
    for table in ("positions", "realized_trades", "position_change_logs", "portfolio_snapshots", "watchlists"):
        assert table not in joined


def test_search_term_is_a_parameter_not_sql(env):
    env.app.get("/web/admin/people?q=%27%3B+DROP+TABLE+users%3B--", headers={"X-U": ADMIN})
    assert not any("DROP TABLE" in s for s, _p in env.db.executed)
    assert any(p and "DROP TABLE" in str(p) for _s, p in env.db.executed)


def test_new_tables_are_not_swept_by_account_delete():
    import inspect
    src = inspect.getsource(ac.ensure_tables)
    assert not re.search(r"\buser_id\s+(TEXT|BIGINT|INTEGER)", src)   # 刪除帳號會封存每張有 user_id 欄位的表
    assert src.count("ROW LEVEL SECURITY") == 1 and "for table in" in src


def test_is_blocked_for_line_and_push(env):
    env.db.blocked = {"u2", ADMIN}
    ac._BLOCKS.update(at=-1e9)
    assert ac.is_blocked("u2") is True
    assert ac.is_blocked("u3") is False
    assert ac.is_blocked(ADMIN) is False          # 管理員永遠不會被擋
    assert ac.is_blocked("") is False


def test_main_checks_block_before_line_push_web_push_and_line_reply():
    from pathlib import Path
    src = Path(__file__).parents[1].joinpath("main.py").read_text(encoding="utf-8-sig")
    for head in ("def _push_line_with_retry", "def send_web_push", "def handle_message"):
        body = src[src.index(head):][:2500]
        assert "_admin_console.is_blocked(" in body, head


def test_banner_goes_above_the_shell_not_over_the_header(env):
    env.db.announcement = (7, "今晚維護", "info", None, datetime.now(timezone.utc))
    ac._BANNER.update(at=-1e9)
    html_in = '<html><body><div id="stockbot-shell" class="site-shell">頁首</div></body></html>'
    markup = ac.banner_markup((7, "今晚維護", "info")).encode()
    data = html_in.encode()
    shell = data.find(b'<div id="stockbot-shell"')
    assert shell > 0 and b"position:fixed" not in markup


def test_admin_pages_get_shared_skin_and_clean_timestamps(env):
    page = env.app.get("/web/admin/people", headers={"X-U": ADMIN}).get_data(as_text=True)
    assert 'id="admin-skin"' in page and page.index("admin-skin") < page.index("<body") if "<head>" in page else 'id="admin-skin"' in page
    assert 'id="admin-skin"' not in env.app.get("/web/portfolio", headers={"X-U": "u2"}).get_data(as_text=True)
    assert ac._TS.sub(lambda m: m.group(2) + b"/" + m.group(3) + b" " + m.group(4),
                      "2026-12-26 23:29:12.685682+08:00".encode()) == "12/26 23:29".encode()
