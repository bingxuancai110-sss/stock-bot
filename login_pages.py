"""登入：Google、LINE、從 LINE 帶登入狀態、登出。"""
import os
import requests
import secrets
from db_core import get_db_connection, release_db_connection
from flask import abort, make_response, redirect, request
from page_shell import UI_BUILD, render_page
from static_pages import NEED_LOGIN_HTML
from urllib.parse import urlencode
from user_accounts import (
    WEB_SESSION_DAYS, _account_for_line, _is_retired_link, create_web_token, current_web_user,
    resolve_web_token, safe_html_text,
)
from web_app import _retired_link_page, _web_login_handoff_hash, _web_session_cookie_kwargs, app
from welcome_pages import render_welcome_page



def _consume_web_login_handoff(code):
    """Use a handoff code once; return its user_id, or None if unknown/used/expired."""
    code = str(code or "").strip()
    if not code or len(code) > 128:
        return None
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM web_login_handoffs WHERE code_hash = %s AND expires_at > NOW() "
            "RETURNING user_id",
            (_web_login_handoff_hash(code),),
        )
        row = cursor.fetchone()
        conn.commit()
        cursor.close()
        return str(row[0]) if row and row[0] else None
    except Exception as exc:
        print(f"⚠️ 使用換網址登入轉換碼失敗: {type(exc).__name__}", flush=True)
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        return None
    finally:
        if conn is not None:
            release_db_connection(conn)


def _safe_local_next(value):
    """Only same-site paths such as /web/positions?x=1; never //host or full URLs."""
    value = str(value or "").strip()
    if (not value.startswith("/") or value.startswith("//") or "\\" in value
            or any(ord(ch) < 32 for ch in value)):
        return "/web/portfolio"
    return value


def _mark_fresh_login(resp):
    """剛登入：進站後馬上問要不要收手機通知（static/push-invite.js 問完就清掉）。"""
    resp.set_cookie("sb_login", "1", max_age=600, path="/", samesite="Lax", secure=True)


@app.route("/web/session/handoff", methods=["GET"])
def web_session_handoff():
    """New host: trade the one-time code from the old host for this host's cookie."""
    from flask import redirect as _redirect
    response = _redirect(_safe_local_next(request.args.get("next")), 302)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    user_id = _consume_web_login_handoff(request.args.get("code"))
    if user_id:
        token = create_web_token(user_id)
        if token:
            response.set_cookie("stockbot_token", token, **_web_session_cookie_kwargs())
    return response


@app.route("/web/login")
def web_login():
    """帶 ?t=權杖進來：換成 HttpOnly cookie 後導向不含權杖的乾淨網址。"""
    token = request.args.get("t", "")
    if _is_retired_link(token):
        return redirect("/web/portfolio") if resolve_web_token(request.cookies.get("stockbot_token")) else _retired_link_page()
    uid = resolve_web_token(token)
    if not uid:
        return render_page("需要登入", NEED_LOGIN_HTML), 401
    resp = make_response(redirect("/web/portfolio"))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.set_cookie("stockbot_token", token, **_web_session_cookie_kwargs())
    return resp


@app.route("/web/session/adopt", methods=["POST"])
def web_session_adopt():
    """一次性遷移：舊版存在 localStorage 的權杖以 POST 本文換成 HttpOnly cookie。"""
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        abort(403)
    payload = request.get_json(silent=True) or {}
    token = str(payload.get("token") or "").strip()
    if not token or len(token) > 256 or _is_retired_link(token) or not resolve_web_token(token):
        return make_response("", 401)
    resp = make_response("", 204)
    resp.headers["Cache-Control"] = "no-store"
    resp.set_cookie("stockbot_token", token, **_web_session_cookie_kwargs())
    return resp

# ── 官方 LINE Login OAuth：使用 LINE Login Channel，不混用 Messaging API 憑證 ──
def _line_login_configured():
    return bool((os.environ.get("LINE_LOGIN_CHANNEL_ID") or "").strip() and
                (os.environ.get("LINE_LOGIN_CHANNEL_SECRET") or "").strip())


def _line_redirect_uri():
    return (os.environ.get("LINE_LOGIN_REDIRECT_URI") or
            "https://stock-bot-6xct.onrender.com/auth/line/callback")


@app.route("/auth/line")
def auth_line_start():
    if not _line_login_configured():
        return render_page("LINE 登入尚未啟用",
            '<div class="msg">網站的 LINE 官方登入尚未設定完成。請在 Render 設定 LINE_LOGIN_CHANNEL_ID、LINE_LOGIN_CHANNEL_SECRET 與 LINE_LOGIN_REDIRECT_URI。注意：LINE Messaging API 是原本 LINE Bot 用來收發訊息的服務；網站登入需要另外設定 LINE Login，兩者不是同一組憑證。原本透過 LINE Bot 取得的網頁登入網址仍可使用。</div>'), 503
    state = secrets.token_urlsafe(32)
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("INSERT INTO line_oauth_login_states (state, expires_at) VALUES (%s, NOW() + INTERVAL '10 minutes')", (state,))
        conn.commit()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"LINE OAuth state create failed: {type(exc).__name__}")
        return render_page("LINE 登入暫時無法使用", '<div class="msg">目前無法建立安全登入流程，請稍後再試。</div>'), 503
    finally:
        release_db_connection(conn)
    params = urlencode({
        "response_type": "code",
        "client_id": os.environ["LINE_LOGIN_CHANNEL_ID"].strip(),
        "redirect_uri": _line_redirect_uri(),
        "state": state,
        "scope": "profile openid",
    })
    return redirect("https://access.line.me/oauth2/v2.1/authorize?" + params)


@app.route("/auth/line/callback")
def auth_line_callback():
    state = (request.args.get("state") or "").strip()
    if not state or len(state) > 256:
        return render_page("LINE 登入失敗", '<div class="msg">登入驗證無效，請重新操作。</div>'), 400
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE line_oauth_login_states SET used=TRUE WHERE state=%s AND used=FALSE AND expires_at>NOW() RETURNING state", (state,))
        valid_state = cur.fetchone()
        conn.commit()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"LINE OAuth state verify failed: {type(exc).__name__}")
        return render_page("LINE 登入暫時失敗", '<div class="msg">目前無法驗證登入狀態，請稍後再試。</div>'), 503
    finally:
        release_db_connection(conn)
    if not valid_state:
        return render_page("LINE 登入連結已失效", '<div class="msg">登入連結已過期或已使用，請重新開始。</div>'), 400
    if request.args.get("error"):
        return render_page("LINE 登入已取消", '<div class="msg">你已取消 LINE 登入，原本資料沒有變更。</div>'), 400
    code = (request.args.get("code") or "").strip()
    if not code:
        return render_page("LINE 登入失敗", '<div class="msg">LINE 沒有回傳授權碼，請重新操作。</div>'), 400
    try:
        token_resp = requests.post("https://api.line.me/oauth2/v2.1/token", data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": _line_redirect_uri(),
            "client_id": os.environ["LINE_LOGIN_CHANNEL_ID"].strip(),
            "client_secret": os.environ["LINE_LOGIN_CHANNEL_SECRET"].strip(),
        }, timeout=12)
        if token_resp.status_code != 200:
            print(f"LINE token exchange failed: HTTP {token_resp.status_code}")
            return render_page("LINE 登入失敗", '<div class="msg">LINE 授權驗證失敗，請確認 LINE Login Channel 的回呼網址設定。</div>'), 401
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            return render_page("LINE 登入失敗", '<div class="msg">LINE 未回傳有效的存取權杖。</div>'), 401
        profile_resp = requests.get("https://api.line.me/v2/profile", headers={"Authorization": "Bearer " + access_token}, timeout=12)
        if profile_resp.status_code != 200:
            print(f"LINE profile lookup failed: HTTP {profile_resp.status_code}")
            return render_page("LINE 登入失敗", '<div class="msg">無法取得 LINE 使用者身分，請重新登入。</div>'), 401
        profile = profile_resp.json()
        line_user_id = str(profile.get("userId") or "").strip()
        if not line_user_id:
            return render_page("LINE 登入失敗", '<div class="msg">LINE 使用者識別碼缺失。</div>'), 401
    except Exception as exc:
        print(f"LINE OAuth callback failed: {type(exc).__name__}")
        return render_page("LINE 登入暫時失敗", '<div class="msg">連線 LINE 驗證服務失敗，請稍後再試。</div>'), 503
    # 此應用既有帳號以 LINE userId 作為 user_id；沿用原 ID，避免建立另一份持股資料。
    # 這個 LINE 綁到 Google 帳號時，登入的是那個帳號。
    token = create_web_token(_account_for_line(line_user_id))
    if not token:
        return render_page("LINE 登入暫時失敗", '<div class="msg">無法建立登入工作階段，請稍後再試。</div>'), 503
    resp = make_response(redirect("/web/portfolio"))
    _mark_fresh_login(resp)
    resp.set_cookie("stockbot_token", token, max_age=WEB_SESSION_DAYS * 86400,
                    path="/", httponly=True, samesite="Lax", secure=True)
    return resp

# ── Google OAuth：首次註冊／登入／既有 LINE 帳號綁定 ──
def _google_oauth_configured():
    return bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))


def _google_redirect_uri():
    # 固定正式站 callback，避免依賴未驗證的 Host 標頭產生 OAuth redirect_uri。
    # 若日後改用自訂網域，請同步設定 Render 的 GOOGLE_REDIRECT_URI 與 Google Cloud URI。
    return (os.environ.get("GOOGLE_REDIRECT_URI") or
            "https://stock-bot-6xct.onrender.com/auth/google/callback")


def _create_oauth_state(intent, bind_user_id=None):
    state = secrets.token_urlsafe(32)
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO oauth_login_states (state, intent, bind_user_id, expires_at) "
            "VALUES (%s, %s, %s, NOW() + INTERVAL '10 minutes')",
            (state, intent, str(bind_user_id) if bind_user_id else None))
        conn.commit()
        cur.close()
        return state
    except Exception as exc:
        conn.rollback()
        print(f"❌ 建立 Google OAuth state 失敗：{type(exc).__name__}")
        return None
    finally:
        release_db_connection(conn)


def _consume_oauth_state(state):
    if not state or len(str(state)) > 256:
        return None
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE oauth_login_states SET used=TRUE "
            "WHERE state=%s AND used=FALSE AND expires_at>NOW() "
            "RETURNING intent, bind_user_id",
            (state,))
        row = cur.fetchone()
        conn.commit()
        cur.close()
        return (row[0], row[1]) if row else None
    except Exception as exc:
        conn.rollback()
        print(f"❌ 驗證 Google OAuth state 失敗：{type(exc).__name__}")
        return None
    finally:
        release_db_connection(conn)


def _google_identity_from_code(code):
    """以 Google token endpoint 換取 ID Token，再向 Google tokeninfo 驗證簽章／受眾等資訊。"""
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "")
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "")
    redirect_uri = _google_redirect_uri()
    try:
        token_resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={"code": code, "client_id": client_id,
                  "client_secret": client_secret, "redirect_uri": redirect_uri,
                  "grant_type": "authorization_code"},
            timeout=12)
        if token_resp.status_code != 200:
            print(f"⚠️ Google token exchange failed: HTTP {token_resp.status_code}")
            return None
        token_data = token_resp.json()
        id_token = token_data.get("id_token")
        if not id_token:
            return None
        # 使用 Google 官方驗證函式檢查簽章、audience、issuer 與有效期限。
        from google.auth.transport.requests import Request as GoogleAuthRequest
        from google.oauth2 import id_token as google_id_token
        claims = google_id_token.verify_oauth2_token(
            id_token, GoogleAuthRequest(), audience=client_id)
        if claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
            return None
        if str(claims.get("email_verified", "")).lower() not in ("true", "1"):
            return None
        subject = str(claims.get("sub", "")).strip()
        if not subject:
            return None
        return {"subject": subject, "email": str(claims.get("email", ""))[:320]}
    except Exception as exc:
        print(f"⚠️ Google OAuth 驗證失敗：{type(exc).__name__}")
        return None


def _bind_google_identity(user_id, identity):
    """更換既有帳號的 Google 登入身分，保留原 user_id 與所有投資資料。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT user_id FROM user_auth_identities WHERE provider='google' AND provider_subject=%s", (identity["subject"],))
        existing = cur.fetchone()
        if existing and str(existing[0]) != str(user_id):
            conn.rollback(); cur.close()
            return False, "這個 Google 帳號已綁定其他台股 BOT 帳號，不能直接覆蓋或合併。"
        # 僅移除目前帳號的舊 Google 身分；不刪帳號、不改持股 user_id。
        cur.execute("DELETE FROM user_auth_identities WHERE provider='google' AND user_id=%s AND provider_subject<>%s", (str(user_id), identity["subject"]))
        cur.execute("INSERT INTO user_auth_identities (provider, provider_subject, user_id, email) VALUES ('google', %s, %s, %s) ON CONFLICT (provider, provider_subject) DO UPDATE SET email=EXCLUDED.email WHERE user_auth_identities.user_id=EXCLUDED.user_id", (identity["subject"], str(user_id), identity.get("email", "")))
        cur.execute("SELECT user_id FROM user_auth_identities WHERE provider='google' AND provider_subject=%s", (identity["subject"],))
        after=cur.fetchone()
        if not after or str(after[0]) != str(user_id):
            conn.rollback(); cur.close(); return False, "綁定衝突，沒有變更既有資料。"
        conn.commit(); cur.close()
        return True, "Google 已更新綁定；原帳號 ID、持股、自選股與設定均保留。"
    except Exception as exc:
        conn.rollback(); print(f"Google identity bind failed: {type(exc).__name__}")
        return False, "綁定暫時失敗，請稍後再試。"
    finally:
        release_db_connection(conn)


@app.route("/auth/choose")
def auth_google_choose():
    '''未登入入口：提供清楚的 Google 註冊與登入，成功後再進入新手教學。'''
    body = render_welcome_page(logged_out=request.args.get("logged_out") == "1")
    response = make_response(body)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-StockBot-UI-Version"] = UI_BUILD
    return response


@app.route("/auth/login")
def auth_login_alias():
    """直接進入既有 Google 帳號登入流程，不會建立新帳號。"""
    return redirect("/auth/google?mode=login")


@app.route("/auth/google")
def auth_google_start():
    if not _google_oauth_configured():
        return render_page("Google 登入尚未啟用",
            '<div class="msg">Google 登入尚未完成伺服器設定；目前不會影響原本的 LINE 登入。</div>'), 503
    mode = request.args.get("mode", "login").strip().lower()
    if mode not in ("login", "register", "bind"):
        abort(400)
    bind_user_id = None
    if mode == "bind":
        bind_user_id = current_web_user()
        if not bind_user_id:
            return render_page("請先登入",
                '<div class="msg">請先透過 LINE 的登入網址登入既有帳號，再回設定綁定 Google。</div>'), 401
    state = _create_oauth_state(mode, bind_user_id)
    if not state:
        return render_page("登入暫時無法使用",
            '<div class="msg">目前無法建立安全登入流程，請稍後再試。</div>'), 503
    params = urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": _google_redirect_uri(),
        "response_type": "code",
        "scope": "openid email",
        "state": state,
        # 明確顯示 Google 帳號選擇器，避免使用者誤以為另一個帳號已被綁定。
        "prompt": "select_account",
    })
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + params)


@app.route("/auth/google/callback")
def auth_google_callback():
    """嚴格區分 Google 註冊、登入、綁定；以 Google sub 作為身分唯一鍵。"""
    state_result = _consume_oauth_state(request.args.get("state", ""))
    if not state_result:
        return render_page("登入連結已失效",
            '<div class="msg">登入驗證已過期或已使用，請重新開始。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 400
    intent, bind_user_id = state_result
    if request.args.get("error"):
        return render_page("Google 授權已取消",
            '<div class="msg">你已取消 Google 授權，原本的帳號與投資資料沒有變更。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 400
    code = (request.args.get("code") or "").strip()
    if not code:
        return render_page("Google 驗證失敗",
            '<div class="msg">Google 沒有回傳有效授權碼，請重新操作。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 400

    identity = _google_identity_from_code(code)
    if not identity or not identity.get("subject"):
        return render_page("Google 驗證失敗",
            '<div class="msg">無法驗證 Google 身分，請重新登入。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 401

    # 綁定是獨立流程：必須從已登入的原帳號發起，不能退化成註冊或登入。
    if intent == "bind":
        if not bind_user_id:
            return render_page("綁定失敗",
                '<div class="msg">原帳號工作階段已失效。請先登入原帳號，再重新綁定 Google。</div>'), 401
        ok, message = _bind_google_identity(str(bind_user_id), identity)
        if not ok:
            # 綁定衝突時提供明確的「登入既有 Google 帳號」入口。
            # 使用者可能只是想登入，卻因瀏覽器仍帶著另一個 BOT session 而進入 bind 流程。
            # 不在此處自動合併／改綁；改由使用者明確選擇 login intent。
            body = (
                '<div class="msg">' + safe_html_text(message) + '</div>'
                '<div class="auth-conflict-actions" style="display:grid;gap:10px;margin-top:16px">'
                '<a class="btn" href="/auth/google?mode=login" '
                'style="display:block;text-align:center;text-decoration:none;padding:13px;border-radius:12px;background:#245779;color:#fff;font-weight:800">'
                '使用這個 Google 帳號登入既有台股 BOT</a>'
                '<a class="btn" href="/auth/choose" '
                'style="display:block;text-align:center;text-decoration:none;padding:13px;border-radius:12px;background:#eef5fa;color:#245779;font-weight:800">'
                '返回登入／註冊選擇</a></div>'
                '<p class="sub" style="margin-top:12px">登入會開啟此 Google 身分已綁定的帳號；不會合併帳號，也不會更動持股資料。</p>'
            )
            return render_page("Google 綁定未完成", body), 409
        return render_page("Google 綁定完成",
            '<div class="msg">Google 已綁定到原本的台股 BOT 帳號。帳號 ID 不變，持股、自選股與設定均保留。</div>'
            '<a href="/web/settings">返回設定</a>')

    if intent not in ("login", "register"):
        return render_page("登入流程無效",
            '<div class="msg">無法辨識這次操作是註冊還是登入，請回到登入頁重新操作。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 400

    subject = str(identity["subject"])
    email = str(identity.get("email") or "")[:320]
    conn = get_db_connection()
    user_id = None
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT user_id FROM user_auth_identities "
            "WHERE provider='google' AND provider_subject=%s",
            (subject,))
        existing = cur.fetchone()

        if intent == "register":
            # 註冊永遠不等於登入：只要此 Google sub 已有綁定，就拒絕重複註冊。
            if existing:
                conn.rollback()
                cur.close()
                return render_page("這個 Google 帳號已經註冊",
                    '<div class="msg">這個 Google 身分已有台股 BOT 帳號。為避免建立第二份帳號或讓持股看起來遺失，這次不會登入也不會建立新帳號。請改按「使用 Google 登入」。</div>'
                    '<a href="/auth/google?mode=login">使用 Google 登入</a>'), 409

            # 使用 Google 穩定 subject 作為新帳號 ID；只在明確選註冊時建立。
            new_user_id = "google:" + subject
            cur.execute(
                "INSERT INTO user_auth_identities (provider, provider_subject, user_id, email) "
                "VALUES ('google', %s, %s, %s) "
                "ON CONFLICT (provider, provider_subject) DO NOTHING "
                "RETURNING user_id",
                (subject, new_user_id, email))
            inserted = cur.fetchone()
            if not inserted:
                # 避免兩個分頁同時註冊同一個 Google 身分時，意外把註冊當成登入。
                conn.rollback()
                cur.close()
                return render_page("這個 Google 帳號已經註冊",
                    '<div class="msg">這個 Google 身分剛完成註冊或已存在。為避免重複帳號，這次註冊已停止；請改按「使用 Google 登入」。</div>'
                    '<a href="/auth/google?mode=login">使用 Google 登入</a>'), 409
            user_id = str(inserted[0])
            # 新 Google 帳號要建立 BOT 主帳號資料列；持股等其他資料仍以此固定 ID 關聯。
            cur.execute(
                "INSERT INTO users (user_id, notify, display_name) VALUES (%s, FALSE, %s) "
                "ON CONFLICT (user_id) DO NOTHING",
                (user_id, email or "Google 使用者"))
            conn.commit()
            cur.close()

        else:  # intent == 'login'
            # 登入永遠不等於註冊：沒有既有綁定就停止，不產生新帳號。
            if not existing or not existing[0]:
                conn.rollback()
                cur.close()
                email_note = safe_html_text(email) if email else "這個 Google 身分"
                return render_page("這個 Google 帳號尚未註冊",
                    '<div class="msg">' + email_note + ' 尚未建立台股 BOT 帳號。這次登入不會建立新帳號；請返回選擇「使用 Google 註冊」。</div>'
                    '<a href="/auth/google?mode=register">使用 Google 註冊</a>'), 404
            user_id = str(existing[0])
            # 舊版已存在的 Google 身分若缺少 users 主資料列，安全補上，不改寫既有資料。
            cur.execute(
                "INSERT INTO users (user_id, notify, display_name) VALUES (%s, FALSE, %s) "
                "ON CONFLICT (user_id) DO NOTHING",
                (user_id, email or "Google 使用者"))
            conn.commit()
            cur.close()

    except Exception as exc:
        conn.rollback()
        print(f"Google auth account resolution failed: {type(exc).__name__}")
        return render_page("帳號處理暫時失敗",
            '<div class="msg">這次沒有完成註冊或登入，也沒有刻意更動既有持股。請稍後再試。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 503
    finally:
        release_db_connection(conn)

    if not user_id:
        return render_page("帳號處理暫時失敗",
            '<div class="msg">沒有取得有效的台股 BOT 帳號，請重新操作。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 503

    token = create_web_token(user_id)
    if not token:
        return render_page("登入暫時失敗",
            '<div class="msg">帳號已保留，但目前無法建立網頁工作階段。請重試，不要重複註冊。</div>'
            '<a href="/auth/choose">返回登入／註冊</a>'), 503

    # OAuth 成功後設置同一個 cookie 名稱，以新帳號 session 取代舊瀏覽器 session。
    resp = make_response(redirect("/web/portfolio"))
    _mark_fresh_login(resp)
    if intent == "register":
        # 新帳號第一次進站自動播放新手導覽（static/onboarding-tour.js 看完後會清掉）。
        resp.set_cookie("sb_tour", "pending", max_age=30 * 86400, path="/", samesite="Lax", secure=True)
    else:
        # 登入既有帳號時，不沿用這支手機上一個新帳號留下的標記。
        resp.delete_cookie("sb_tour", path="/")
    resp.set_cookie("stockbot_token", token,
                    max_age=WEB_SESSION_DAYS * 86400,
                    path="/", httponly=True, samesite="Lax", secure=True)
    return resp
