"""LINE 卡片外殼與導到網頁的連結。"""
import line_cards
import os
import threading
from linebot.models import FlexSendMessage, TextSendMessage
from push_service import DEFAULT_WEB_BASE_URL, _web_push_line_too, _web_push_subscriptions
from tw_calendar import taiwan_now
from urllib.parse import parse_qsl, urlencode, urlsplit
from user_accounts import _line_chat_id, create_web_token



def _line_full_web_url(user_id, base_url, target, extra_params=None):
    """所有 LINE「查看完整分析」共用同一套 token + 路由組裝。

    網址等於這個人的登入鑰匙，所以群組裡一律回 None，卡片就不會有網頁按鈕。
    """
    if getattr(_LINE_CHAT, "shared", False):
        return None
    token=create_web_token(user_id)
    if not token: return None
    params=dict(extra_params or {}); params["t"]=token
    return f"{public_web_base_url(base_url)}{target}?{urlencode(params, doseq=True)}"


def _line_card(alt, bubble):
    """卡片包成 LINE 訊息；alt 是手機通知列和聊天列表看到的那行字。"""
    return FlexSendMessage(alt_text=str(alt)[:400], contents=bubble)


def _line_page_url(user_id, path, base_url=None):
    """站內網址（可以帶參數和 #）換成帶登入的 LINE 按鈕網址。"""
    parts = urlsplit(path)
    url = _line_full_web_url(user_id, base_url, parts.path, dict(parse_qsl(parts.query)))
    return url and url + (f"#{parts.fragment}" if parts.fragment else "")


def _line_alert(user_id, title, body, path, tag, label="打開看 K 線", kind="提醒", facts=(), card_body=None):
    """主動提醒：App 收標題和內文，LINE 收一張小卡。不會走 LINE 的人不必產生登入連結。"""
    text = f"{title}\n{body}"
    if _line_chat_id(user_id) and not _uses_app_push_only(user_id):
        message = _line_card(text, line_cards.alert(title, body if card_body is None else card_body, _line_page_url(user_id, path), label, kind,
                                                   f"{taiwan_now():%H:%M}", facts))
    else:
        message = TextSendMessage(text=text)
    message._app_push = {"title": title, "body": body, "url": path, "tag": tag}
    return message


def _uses_app_push_only(user_id):
    """有 App 推播訂閱、而且不會再送 LINE 的人，不占 LINE 額度。"""
    try:
        return bool(_web_push_subscriptions(user_id)) and not _web_push_line_too(user_id)
    except Exception:
        return False


def public_web_base_url(base_url=None):
    """取得 LINE 推播可開啟的公開網址；背景 cron 沒有 request context。"""
    return (base_url or os.environ.get("WEB_BASE_URL")
            or os.environ.get("RENDER_EXTERNAL_URL")
            or DEFAULT_WEB_BASE_URL).rstrip("/")

_LINE_CHAT = threading.local()  # shared：正在回群組或多人聊天室，誰都按得到按鈕
