"""推播：LINE 主動訊息與手機通知。"""
import admin_console as _admin_console
import os
import requests
import threading
import time
import web_push as _web_push
from db_core import get_db_connection, release_db_connection
from linebot import LineBotApi
from urllib.parse import urlparse
from user_accounts import _line_chat_id, is_admin


_CANONICAL_BASE_URL = (os.environ.get("CANONICAL_BASE_URL") or "").strip().rstrip("/")

line_bot_api = LineBotApi(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN"))


def _push_line_with_retry(user_id, message, max_attempts=3, reply=False):
    """LINE push 的有限重試：429/5xx/網路錯誤才重試，避免瞬間故障直接丟失通知。

    主動通知（異常提醒、排行榜結算…）也在這裡轉送到使用者已開啟推播的主畫面 App；
    使用者只用 App 通知時不再送 LINE，省下 LINE 每月額度。
    reply=True 是使用者在 LINE 查詢的回覆：一定送回 LINE，不轉送 App。"""
    if _admin_console.is_blocked(user_id):   # 管理員停用的帳號：LINE 與 App 都不再推播
        return None
    if not reply:
        try:
            if _mirror_line_push_to_web(user_id, message) and not _web_push_line_too(user_id):
                return None
        except Exception as exc:
            print(f"⚠️ App 推播轉送失敗：{type(exc).__name__}", flush=True)
    # 帳號 ID 不一定是 LINE userId：Google 帳號要綁了 LINE 才送得到，沒綁就不送。
    chat_id = _line_chat_id(user_id)
    if not chat_id:
        return None
    getattr(message, "__dict__", {}).pop("_app_push", None)  # App 專用的內容，不能跟著送給 LINE
    last_exc = None
    for attempt in range(1, max_attempts + 1):
        try:
            return line_bot_api.push_message(chat_id, message)
        except Exception as exc:
            last_exc = exc
            status = getattr(exc, "status_code", None)
            if status is None:
                response = getattr(exc, "response", None)
                status = getattr(response, "status_code", None)
            retryable = status is None or int(status) == 429 or int(status) >= 500
            if not retryable or attempt >= max_attempts:
                raise
            delay = min(0.8 * (2 ** (attempt - 1)), 4.0)
            print(f"⚠️ LINE 推播暫時失敗，{delay:.1f}s 後重試 ({attempt}/{max_attempts})：{exc}")
            time.sleep(delay)
    if last_exc:
        raise last_exc

# 只允許官方推播服務；訂閱網址由瀏覽器提供，不能讓它把伺服器導去打任意網址。
_WEB_PUSH_ALLOWED_HOSTS = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com",
                           "notify.windows.com")

_WEB_PUSH_CACHE_SECONDS = 60

_WEB_PUSH_SUBS_CACHE = {}

_WEB_PUSH_PREFS_CACHE = {}

_WEB_PUSH_CACHE_LOCK = threading.Lock()

_WEB_PUSH_KEY = {"key": None}

_WEB_PUSH_KEY_LOCK = threading.Lock()

_WEB_PUSH_SESSION = requests.Session()


def _web_push_endpoint_allowed(endpoint):
    try:
        parsed = urlparse(str(endpoint or ""))
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    return (parsed.scheme == "https" and len(str(endpoint)) <= 1024 and
            any(host == allowed or host.endswith("." + allowed) for allowed in _WEB_PUSH_ALLOWED_HOSTS))


def _web_push_private_key():
    """VAPID 私鑰：優先用環境變數 VAPID_PRIVATE_KEY，否則第一次使用時產生並存進資料庫。"""
    if _WEB_PUSH_KEY["key"] is not None:
        return _WEB_PUSH_KEY["key"]
    with _WEB_PUSH_KEY_LOCK:
        if _WEB_PUSH_KEY["key"] is not None:
            return _WEB_PUSH_KEY["key"]
        pem = (os.environ.get("VAPID_PRIVATE_KEY") or "").strip().replace("\\n", "\n")
        if not pem:
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute("INSERT INTO app_secrets (name, value) VALUES ('vapid_private_pem', %s) "
                            "ON CONFLICT (name) DO NOTHING", (_web_push.generate_vapid_private_pem(),))
                cur.execute("SELECT value FROM app_secrets WHERE name = 'vapid_private_pem'")
                pem = cur.fetchone()[0]
                conn.commit()
                cur.close()
            except Exception:
                conn.rollback()
                raise
            finally:
                release_db_connection(conn)
        _WEB_PUSH_KEY["key"] = _web_push.load_private_key(pem)
        return _WEB_PUSH_KEY["key"]


def _web_push_subject():
    return _CANONICAL_BASE_URL or DEFAULT_WEB_BASE_URL


def _web_push_site():
    """通知點開要去的網址；一定要是 App 現在用的這個網域，換過網域後舊的預設值不能用。"""
    return (_CANONICAL_BASE_URL or os.environ.get("RENDER_EXTERNAL_URL") or DEFAULT_WEB_BASE_URL).strip().rstrip("/")


def _web_push_forget(user_id):
    with _WEB_PUSH_CACHE_LOCK:
        _WEB_PUSH_SUBS_CACHE.pop(str(user_id), None)
        _WEB_PUSH_PREFS_CACHE.pop(str(user_id), None)


def _web_push_subscriptions(user_id):
    uid = str(user_id or "").strip()
    if not uid:
        return []
    now = time.monotonic()
    with _WEB_PUSH_CACHE_LOCK:
        cached = _WEB_PUSH_SUBS_CACHE.get(uid)
        if cached and now - cached[0] < _WEB_PUSH_CACHE_SECONDS:
            return list(cached[1])
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT endpoint, p256dh, auth, device FROM web_push_subscriptions "
                    "WHERE user_id = %s ORDER BY created_at", (uid,))
        subs = [{"endpoint": r[0], "p256dh": r[1], "auth": r[2], "device": r[3]} for r in cur.fetchall()]
        conn.rollback()
        cur.close()
    finally:
        release_db_connection(conn)
    with _WEB_PUSH_CACHE_LOCK:
        _WEB_PUSH_SUBS_CACHE[uid] = (now, subs)
    return list(subs)


def _web_push_line_too(user_id):
    """使用者有開 App 推播時，LINE 是否也照送。

    LINE 免費額度很少，所以一般使用者開了 App 推播就只走 App；只有管理員
    可以自己選擇 LINE 要不要同時發送（預設照送）。"""
    uid = str(user_id or "").strip()
    try:
        if not is_admin(uid):
            return False
    except Exception:
        return False
    now = time.monotonic()
    with _WEB_PUSH_CACHE_LOCK:
        cached = _WEB_PUSH_PREFS_CACHE.get(uid)
        if cached and now - cached[0] < _WEB_PUSH_CACHE_SECONDS:
            return cached[1]
    value = True
    try:
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT line_too FROM web_push_prefs WHERE user_id = %s", (uid,))
            row = cur.fetchone()
            conn.rollback()
            cur.close()
            value = True if row is None else bool(row[0])
        finally:
            release_db_connection(conn)
    except Exception:
        value = True
    with _WEB_PUSH_CACHE_LOCK:
        _WEB_PUSH_PREFS_CACHE[uid] = (now, value)
    return value


def send_web_push(user_id, title, body, url="/web/notifications", tag=None, subscriptions=None, urgency="high"):
    """送到這位使用者所有已開啟推播的裝置；失效的訂閱（404／410）直接刪除。

    urgency 一律 high：蘋果對 normal 會看手機省電狀況延後，鎖著的手機就等不到。"""
    if _admin_console.is_blocked(user_id):
        return 0
    subs = subscriptions if subscriptions is not None else _web_push_subscriptions(user_id)
    if not subs:
        return 0
    plain = _web_push.build_payload(title, body, url, tag)
    apple = _web_push.build_payload(title, body, url, tag, site=_web_push_site())
    key = _web_push_private_key()
    sent, gone, delivered = 0, [], []
    for sub in subs:
        if not _web_push_endpoint_allowed(sub.get("endpoint")):
            gone.append(sub.get("endpoint"))
            continue
        try:
            by_system = urlparse(sub["endpoint"]).netloc.endswith("push.apple.com")
            status = _web_push.send(sub, apple if by_system else plain, key, _web_push_subject(), session=_WEB_PUSH_SESSION,
                                    urgency=urgency)
        except Exception as exc:
            print(f"⚠️ App 推播送出失敗：{type(exc).__name__}", flush=True)
            continue
        if 200 <= status < 300:
            sent += 1
            delivered.append(sub["endpoint"])
        elif status in (404, 410):
            gone.append(sub["endpoint"])
        else:
            print(f"⚠️ App 推播服務回應 {status}", flush=True)
    print(f"📤 App 推播 {tag or '-'}：{len(subs)} 台裝置，收下 {sent} 台", flush=True)
    if gone or delivered:
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            if gone:
                cur.execute("DELETE FROM web_push_subscriptions WHERE endpoint = ANY(%s)", (gone,))
            if delivered:
                cur.execute("UPDATE web_push_subscriptions SET last_success_at = NOW() "
                            "WHERE endpoint = ANY(%s)", (delivered,))
            conn.commit()
            cur.close()
        except Exception:
            conn.rollback()
        finally:
            release_db_connection(conn)
        if gone:
            _web_push_forget(user_id)
    return sent


def _line_message_text(message):
    """把 LINE 訊息轉成推播文字：純文字取 text，Flex 卡片取 alt_text。"""
    for attr in ("text", "alt_text"):
        value = getattr(message, attr, None)
        if value:
            return str(value)
    if isinstance(message, (list, tuple)):
        return "\n".join(filter(None, (_line_message_text(m) for m in message)))
    return ""


def _mirror_line_push_to_web(user_id, message):
    """有訂閱就在背景轉送一份到 App，回傳是否有訂閱（不等推播服務回應）。"""
    subs = _web_push_subscriptions(user_id)
    if not subs:
        return False
    override = getattr(message, "_app_push", None)
    if override is False:   # 只給 LINE 的訊息
        return False
    if isinstance(override, dict) and override.get("title"):
        threading.Thread(target=send_web_push, args=(user_id, override["title"], override.get("body", "")),
                         kwargs={"subscriptions": subs, "url": override.get("url") or "/web/notifications",
                                 "tag": override.get("tag"), "urgency": override.get("urgency") or "high"}, daemon=True).start()
        return True
    text = _line_message_text(message).strip()
    if not text:
        return False
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = lines[0][:80] if lines else "台股 BOT"
    body = "\n".join(lines[1:]) or title
    threading.Thread(target=send_web_push, args=(user_id, title, body),
                     kwargs={"subscriptions": subs}, daemon=True).start()
    return True

DEFAULT_WEB_BASE_URL = "https://stock-bot-6xct.onrender.com"
