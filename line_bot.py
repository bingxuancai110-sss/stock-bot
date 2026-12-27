"""LINE 機器人：webhook、選單、非同步查詢與指令。"""
import admin_console as _admin_console
import base64
import hashlib
import hmac
import json
import line_cards
import line_link as _line_link
import math
import os
import re
import requests
import struct
import threading
import time
import zlib
from admin_pages import build_usage_stats_report
from background_jobs import run_in_background
from db_core import get_db_connection, release_db_connection
from flask import abort, request
from line_links import _LINE_CHAT, _line_card, _line_full_web_url, public_web_base_url
from line_messages import (
    LINE_MENU, _line_big_calendar_flex, _line_feature_web_url, _line_public_portfolio, _line_stock_name,
    build_holdings_text, build_line_added_message, build_line_chips_message, build_line_holdings_message,
    build_line_industry_message, build_line_install_message, build_line_screener_message,
    build_line_swing_message, build_line_watchlist_message, build_line_web_message,
    build_market_recap_line_message, build_morning_push_message, build_news_digest,
    build_push_request_message, build_single_etf_report, build_single_stock_report,
)
from linebot import WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import (
    FlexSendMessage, FollowEvent, MessageAction, MessageEvent, PostbackEvent, QuickReply, QuickReplyButton,
    TextMessage, TextSendMessage,
)
from push_jobs import (
    _run_taiex_reduction_alerts, _taiex_reduction_service, add_user_to_db,
    build_line_notification_settings, build_user_list_report, send_line_test_notification,
)
from push_service import _push_line_with_retry, line_bot_api
from review_pages import _line_try
from stock_quotes import STOCK_NAME_MAP, normalize_code, stock_display_name
from taiex_line_cards import admin_action as taiex_line_admin_action
from trade_fees import is_etf
from tw_calendar import taiwan_now
from user_accounts import (
    TAG_ICONS, _LINE_LINK_FAILS, _account_for_line, _admin_user_rows, _line_chat_id, _line_map_forget,
    add_watchlist_db, build_admin_churn_report, build_admin_dashboard_report, build_admin_user_list_report,
    create_web_token, get_anomaly_user_settings, infer_line_feature, is_admin, list_users, normalize_tag,
    record_activity, remove_watchlist_db, set_push_flags, set_requested, set_watchlist_tag,
)
from web_app import app
from workbench_pages import rate_limit_ok


handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET"))

# 會跑比較久的指令，送出後先叫載入動畫
SLOW_COMMANDS = {
    "籌碼", "籌碼超人", "認養",
    "自選", "WATCHLIST", "健檢", "自選健檢",
    "盤前", "早安", "解盤", "盤後解盤", "盤後", "新聞", "自選新聞",
}


def start_loading_animation(user_id, seconds=60, max_attempts=3, timeout=(2.0, 5.0)):
    """可靠啟動 LINE 官方原生 Loading。

    V91 修正：V90 只有一次 1.5 秒請求，API 若瞬時網路延遲就會
    靜默失敗，使用者便完全看不到動畫。這裡改成短重試 + 明確記錄。
    LINE 官方允許 5~60 秒，且重複呼叫會延長目前 Loading 的剩餘時間。
    """
    token = (os.environ.get("LINE_CHANNEL_ACCESS_TOKEN") or "").strip()
    chat_id = _line_chat_id(user_id) or ""
    if not token:
        print("❌ LINE Loading 無法啟動：LINE_CHANNEL_ACCESS_TOKEN 未設定")
        return False
    if not chat_id:
        print("❌ LINE Loading 無法啟動：chatId 為空")
        return False

    loading_seconds = min(60, max(5, int(seconds) // 5 * 5))
    url = "https://api.line.me/v2/bot/chat/loading/start"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {"chatId": chat_id, "loadingSeconds": loading_seconds}

    try:
        attempts = max(1, min(3, int(max_attempts)))
    except (TypeError, ValueError):
        attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if r.status_code in (200, 202):
                print(f"✅ LINE Loading 已啟動 {chat_id[-6:]} ({loading_seconds}s, attempt={attempt})")
                return True
            print(f"⚠️ LINE Loading 回應 {r.status_code} attempt={attempt}: {r.text[:500]}")
        except Exception as e:
            print(f"⚠️ LINE Loading 連線失敗 attempt={attempt} {chat_id[-6:]}: {type(e).__name__}: {e}")
        if attempt < attempts:
            time.sleep(0.35 * attempt)
    return False


def build_quick_reply():
    """輸入框上方的快捷列，跟著最新一則訊息；和選單卡同一組，不必往回捲。"""
    return QuickReply(items=[
        QuickReplyButton(action=MessageAction(label=label, text=label))
        for label in ("持股", "自選", "雷達", "籌碼", "波段", "盤前", "解盤", "新聞", "行事曆", "網頁", "選單")
    ])


def build_anomaly_limit_quick_reply(user_index):
    """管理員查看某位使用者額度後，提供常用額度按鈕，避免只能手打指令。"""
    values = [0, 3, 5, 10, 20, 30, 50]
    return QuickReply(items=[
        QuickReplyButton(action=MessageAction(
            label=f"{v}則", text=f"異常上限 {user_index} {v}"))
        for v in values
    ])


def build_admin_quick_reply():
    items = [
        ("使用者名單", "使用者名單"),
        ("⚡ 異常額度", "異常額度"),
        ("🔕 靜音管理", "靜音管理"),
        ("今日活躍", "今日活躍"),
        ("沉睡使用者", "沉睡使用者"),
        ("功能統計", "功能統計"),
        ("可能流失", "流失"),
        ("回管理中心", "管理"),
    ]
    return QuickReply(items=[
        QuickReplyButton(action=MessageAction(label=label, text=text))
        for label, text in items
    ])


def build_menu_flex(user_id, base_url=None):
    """選單卡：一格一個指令，按了就查；最下面進網頁。"""
    root = public_web_base_url(base_url)
    return _line_card("台股 BOT 選單", line_cards.menu(
        LINE_MENU, lambda name: f"{root}/static/line-icons/{name}.png", _line_full_web_url(user_id, base_url, "/web/portfolio"),
        _line_full_web_url(user_id, base_url, "/web/admin") if is_admin(user_id) else None))

HEAVY_COMMANDS = {"黑馬", "選股", "轉折", "雷達", "籌碼", "籌碼超人", "認養", "盤前", "早安"}

# --- LINE Bot 訊息接收與路由分派 ---
def _line_signature_valid(raw_body, signature):
    """在寫入去重表前先驗證 LINE 簽章，避免偽造請求污染去重資料。"""
    secret = os.environ.get("LINE_CHANNEL_SECRET", "")
    if not secret or not signature:
        return False
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, str(signature).strip())


def _line_event_dedup_key(raw_body, signature):
    """優先使用 LINE webhook event id；舊 payload 則以 body+signature fallback。"""
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        event_ids = []
        for item in payload.get("events") or []:
            if not isinstance(item, dict):
                continue
            value = item.get("webhookEventId") or item.get("eventId")
            if value:
                event_ids.append(str(value).strip())
        if event_ids:
            return "event:" + ",".join(event_ids)
    except Exception:
        pass
    digest = hashlib.sha256(raw_body + b"\\0" + str(signature).encode("utf-8")).hexdigest()
    return "payload:" + digest


def _claim_line_event(event_key):
    """跨 worker 原子領取 webhook；資料庫暫時故障時 fail-open，避免整個 Bot 停擺。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO line_event_dedup (event_id) VALUES (%s) "
            "ON CONFLICT (event_id) DO NOTHING RETURNING event_id",
            (event_key,))
        claimed = cur.fetchone() is not None
        conn.commit()
        cur.close()
        return claimed
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ LINE webhook 去重寫入失敗，採放行處理：{exc}")
        return True
    finally:
        release_db_connection(conn)

_FAST_LINE_EVENT_TTL = 120

_fast_line_event_seen = {}

_fast_line_event_lock = threading.Lock()


def _line_payload_is_menu(raw_body):
    """只判斷純選單文字事件；其他 webhook 仍走資料庫跨 worker 去重。"""
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        events = payload.get("events") or []
        if not events:
            return False
        for item in events:
            message = item.get("message") if isinstance(item, dict) else None
            if not isinstance(message, dict) or message.get("type") != "text":
                return False
            if str(message.get("text", "")).strip().upper() not in {
                    "MENU", "選單", "幫助", "HELP"}:
                return False
        return True
    except Exception:
        return False


def _claim_fast_line_event(event_key):
    """純選單事件的短期進程內去重；避免為靜態選單回覆等待 DB。"""
    now = time.time()
    with _fast_line_event_lock:
        expired = [key for key, seen_at in _fast_line_event_seen.items()
                   if now - seen_at >= _FAST_LINE_EVENT_TTL]
        for key in expired:
            _fast_line_event_seen.pop(key, None)
        if event_key in _fast_line_event_seen:
            return False
        _fast_line_event_seen[event_key] = now
        return True


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    raw_body = request.get_data(cache=True)
    if not _line_signature_valid(raw_body, signature):
        abort(400)
    try:
        event_key = _line_event_dedup_key(raw_body, signature)
        if _line_payload_is_menu(raw_body):
            claimed = _claim_fast_line_event(event_key)
        else:
            claimed = _claim_line_event(event_key)
        if not claimed:
            print(f"ℹ️ 忽略重複 LINE webhook：{event_key[:80]}")
            return "OK"
        handler.handle(raw_body.decode("utf-8"), signature)
    except InvalidSignatureError:
        abort(400)
    except Exception as exc:
        # handler 失敗時回 500，讓 LINE 有機會依 webhook 重試機制再次送達；
        # 已成功處理的事件仍由 dedup 表避免重複執行。
        print(f"❌ LINE webhook 處理失敗：{type(exc).__name__}: {exc}")
        return "Webhook processing failed", 500
    finally:
        _LINE_CHAT.shared = False  # 同一條執行緒接下來會處理別的請求
    return "OK"


@handler.add(FollowEvent)
def handle_follow(event):
    """新用戶加好友：先給選單卡，再用一段文字講清楚這不是投資建議。"""
    user_id = event.source.user_id
    add_user_to_db(user_id)
    notice = TextSendMessage(text=(
        "歡迎！直接打股票代號（例如 2330）就能查。\n\n"
        "使用前請先了解：這裡只整理公開資料，不是投資建議，也不推薦任何個股。"
        "資料可能延遲或有誤，請以官方公告為準；投資有風險，盈虧由你自己承擔。\n\n"
        "你的自選股和持股只用來產生你自己的分析。\n\n"
        "作者：蔡秉軒"))
    try:
        notice.quick_reply = build_quick_reply()
        line_bot_api.reply_message(event.reply_token, [build_menu_flex(_account_for_line(user_id)), notice])
    except Exception as e:
        print(f"❌ 歡迎訊息發送失敗 {user_id}: {e}")

# ============================================================
# LINE V95 UX：版本化自訂 APNG Loading → 背景分析 → 完成結果
# ============================================================
# V95 使用真正可見的自訂 APNG 雷達掃描動畫；資產路徑使用版本號，避免 LINE/CDN 沿用舊版靜態圖。
# 查詢都使用 LINE 官方原生 Loading，完成後優先 Reply 正式結果。
# 官方原生 Loading 不會送出計費訊息；只對真正的重型查詢使用。
_LINE_UX_CONFIG = {
    "quote":       {"emoji": "📊", "name": "個股", "seconds": 30,
                     "accent": "#2F6FD6", "stages": ["抓取即時行情", "分析估值與基本面", "整理法人與新聞"]},
    "positions":   {"emoji": "🩺", "name": "自選", "seconds": 45,
                     "accent": "#2B8A78", "stages": ["讀取你的自選股", "逐檔檢查五大因子", "整理需要注意的標的"]},
    "news":        {"emoji": "📰", "name": "新聞", "seconds": 35,
                     "accent": "#7956C7", "stages": ["整理最新新聞", "篩選個股相關事件", "濃縮成重點摘要"]},
    "premarket":   {"emoji": "🌅", "name": "盤前", "seconds": 45,
                     "accent": "#B78635", "stages": ["掃描美股與總經", "判讀對台股的可能影響", "整理今日盤前重點"]},
    "debrief":     {"emoji": "🌙", "name": "解盤", "seconds": 45,
                     "accent": "#526B91", "stages": ["整理今日大盤", "分析法人與量價", "濃縮盤後重點"]},
    "chips":       {"emoji": "🦸", "name": "籌碼", "seconds": 45,
                     "accent": "#C26A2E", "stages": ["整理三大法人", "追蹤近十日方向", "找出籌碼轉折"]},
    "swing":       {"emoji": "📈", "name": "波段", "seconds": 0,
                     "accent": "#5367B5", "stages": ["讀取名單", "計算賣出價", "整理結果"]},
    "radar":       {"emoji": "🚨", "name": "雷達", "seconds": 0,
                     "accent": "#C34848", "stages": ["掃描即時行情", "檢查量價與突破", "比對法人異常訊號"]},
    "positions_export": {"emoji": "📦", "name": "持股", "seconds": 30,
                          "accent": "#64748B", "stages": ["整理持股資料", "計算目前部位", "準備持股明細"]},
    "etf":         {"emoji": "📦", "name": "ETF", "seconds": 35,
                     "accent": "#3B7A63", "stages": ["讀取 ETF 行情", "整理商品與配息資料", "整理報酬與風險資訊"]},
}

_LINE_ASYNC_JOB_LOCK = threading.Lock()

_LINE_ASYNC_JOBS = {}

_LINE_ASYNC_JOB_TTL = 300

# Render currently runs this service as one 512 MiB instance with one Gunicorn
# worker. Keep expensive LINE reports globally serialized so two different
# users/features cannot multiply their peak memory at the same time. A request
# that cannot enter is answered immediately instead of spawning another daemon.
_LINE_HEAVY_QUERY_SLOT = threading.Lock()

_LINE_LOADING_IMAGE_CACHE = {}

_LINE_LOADING_IMAGE_LOCK = threading.Lock()


def _line_ux_config(feature):
    return _LINE_UX_CONFIG.get(str(feature or ""), {
        "emoji": "⏳", "name": "查詢", "seconds": 30,
        "accent": "#356B91", "stages": ["準備資料", "分析中", "整理結果"]})


def _line_job_key(user_id):
    return str(user_id or "").strip()


def _line_async_claim(user_id, feature):
    """同一使用者同時只允許一個重型 LINE 查詢，避免狂點造成重複抓資料。"""
    key = _line_job_key(user_id)
    now = time.time()
    with _LINE_ASYNC_JOB_LOCK:
        stale = [k for k, v in _LINE_ASYNC_JOBS.items()
                 if now - float(v.get("started_at", 0)) > _LINE_ASYNC_JOB_TTL]
        for k in stale:
            _LINE_ASYNC_JOBS.pop(k, None)
        old = _LINE_ASYNC_JOBS.get(key)
        if old and old.get("running"):
            return False
        _LINE_ASYNC_JOBS[key] = {
            "running": True, "feature": str(feature or ""), "started_at": now}
        return True


def _line_async_release(user_id):
    with _LINE_ASYNC_JOB_LOCK:
        _LINE_ASYNC_JOBS.pop(_line_job_key(user_id), None)


def _line_async_active_feature(user_id):
    """Return the feature already running for this user, if any."""
    with _LINE_ASYNC_JOB_LOCK:
        item = _LINE_ASYNC_JOBS.get(_line_job_key(user_id)) or {}
        return str(item.get("feature") or "") if item.get("running") else ""


def _png_chunk(kind, payload):
    raw = kind + payload
    return struct.pack(">I", len(payload)) + raw + struct.pack(">I", zlib.crc32(raw) & 0xffffffff)


def _circle(px, py, cx, cy, r, rgba):
    rr = r * r
    x0, x1 = max(0, int(cx-r)), min(len(px[0])-1, int(cx+r))
    y0, y1 = max(0, int(cy-r)), min(len(px)-1, int(cy+r))
    for y in range(y0, y1+1):
        dy = y-cy
        for x in range(x0, x1+1):
            dx = x-cx
            if dx*dx + dy*dy <= rr:
                px[y][x] = rgba


def _rect(px, x0, y0, x1, y1, rgba):
    x0, x1 = max(0, int(x0)), min(len(px[0])-1, int(x1))
    y0, y1 = max(0, int(y0)), min(len(px)-1, int(y1))
    for y in range(y0, y1+1):
        row = px[y]
        for x in range(x0, x1+1):
            row[x] = rgba


def _make_line_stage_dot_apng(feature, stage_index):
    """小型進度點：三個點以錯開相位呼吸，避免永遠像靜態 ●○○。"""
    cfg = _line_ux_config(feature)
    hx = cfg.get("accent", "#356B91").lstrip("#")
    try:
        ar, ag, ab = int(hx[0:2],16), int(hx[2:4],16), int(hx[4:6],16)
    except Exception:
        ar, ag, ab = 53,107,145
    W=H=30; frames=24
    out=[b"\x89PNG\r\n\x1a\n", _png_chunk(b"IHDR",struct.pack(">IIBBBBB",W,H,8,6,0,0,0)), _png_chunk(b"acTL",struct.pack(">II",frames,0))]
    for i in range(frames):
        px=[[(255,255,255,0) for _ in range(W)] for _ in range(H)]
        # 每個點都有自己的相位；視覺上形成 1→2→3 的連續呼吸。
        phase=((i + int(stage_index)*8) % frames) / frames
        pulse=0.5+0.5*math.sin(2*math.pi*phase)
        radius=4+int(round(1.5*pulse))
        alpha=145+int(100*pulse)
        _circle(px,0,15,15,radius,(ar,ag,ab,alpha))
        raw=bytearray()
        for row in px:
            raw.append(0)
            for r,g,b,a in row: raw += bytes((r,g,b,a))
        comp=zlib.compress(bytes(raw),9)
        seq=0 if i==0 else 2*i-1
        out.append(_png_chunk(b"fcTL",struct.pack(">IIIIIHHBB",seq,W,H,0,0,2,10,0,0)))
        out.append(_png_chunk(b"IDAT",comp) if i==0 else _png_chunk(b"fdAT",struct.pack(">I",2*i)+comp))
    out.append(_png_chunk(b"IEND",b""))
    return b"".join(out)


def _make_line_loading_apng(feature):
    """V99：重新設計的產品級 Loading。

    核心：不是「畫一個圖示讓它轉」，而是讓資料本身產生動畫。
    每個功能使用不同的動作語言；黑馬／雷達不使用 Loading。
    """
    cfg=_line_ux_config(feature)
    hx=cfg.get("accent","#356B91").lstrip("#")
    try: ar,ag,ab=int(hx[0:2],16),int(hx[2:4],16),int(hx[4:6],16)
    except Exception: ar,ag,ab=53,107,145
    W,H,frames=360,150,36
    bg=(249,250,252,255); ink=(39,52,68,225); line=(214,220,228,220)
    accent=(ar,ag,ab,245); faint=(ar,ag,ab,55)
    def blend(c,a): return (c[0],c[1],c[2],max(0,min(255,int(a))))
    def seg(px,a,b,c,w=2):
        x0,y0=a; x1,y1=b; n=max(abs(x1-x0),abs(y1-y0),1)
        for k in range(n+1):
            q=k/n; _circle(px,0,int(x0+(x1-x0)*q),int(y0+(y1-y0)*q),max(1,w//2),c)
    def poly(px,pts,c,w=2):
        for a,b in zip(pts,pts[1:]): seg(px,a,b,c,w)
    def card(px,x0,y0,x1,y1,c=(220,226,233,220),fill=(255,255,255,255)):
        _rect(px,x0+5,y0,x1-5,y1,fill); _rect(px,x0,y0+5,x1,y1-5,fill)
        for x,y in ((x0+5,y0+5),(x1-5,y0+5),(x0+5,y1-5),(x1-5,y1-5)): _circle(px,0,x,y,5,fill)
        seg(px,(x0+5,y0),(x1-5,y0),c,2); seg(px,(x1,y0+5),(x1,y1-5),c,2); seg(px,(x1-5,y1),(x0+5,y1),c,2); seg(px,(x0,y1-5),(x0,y0+5),c,2)
    def dot(px,x,y,r,c): _circle(px,0,x,y,r,c)
    def draw(px,i):
        import math as m
        t=i/(frames-1); phase=t*2*m.pi; pulse=.5+.5*m.sin(phase)
        # 很淡的基準，不再有厚重灰底。
        _rect(px,72,126,288,127,(235,239,243,180))
        if feature=="quote":
            # 個股：K線逐根生成 + 最新價格脈衝
            xs=[92,116,140,164,188,212,236,260,284]; highs=[98,82,92,70,79,58,68,48,60]; lows=[116,108,113,94,103,76,88,67,78]; closes=[108,91,101,78,88,66,76,57,70]
            n=max(1,min(len(xs),2+int(t*(len(xs)-1))))
            for k in range(n):
                c=accent if k==n-1 else (ar,ag,ab,115)
                seg(px,(xs[k],highs[k]),(xs[k],lows[k]),c,2)
                _rect(px,xs[k]-5,min(closes[k],(highs[k]+lows[k])//2),xs[k]+5,max(closes[k],(highs[k]+lows[k])//2),c)
            x=xs[n-1]; y=closes[n-1]; dot(px,x,y,10,blend(accent,45+30*pulse)); dot(px,x,y,3,accent)
        elif feature=="premarket":
            # 盤前：全球資料節點依序醒來，最後匯成台股走勢。
            pts=[(96,78),(180,52),(264,78)]; labels=["US","MACRO","TW"]
            for k,(x,y) in enumerate(pts):
                local=(i-k*8)%frames; p=.5+.5*m.sin(2*m.pi*local/frames)
                dot(px,x,y,13,(235,239,243,230)); dot(px,x,y,7,blend(accent,80+130*p))
                if k>0: seg(px,pts[k-1],(x-13,y),line,2)
            market=[(90,108),(120,101),(150,105),(180,88),(210,94),(240,76),(270,82)]
            n=max(1,min(len(market),2+int(t*(len(market)-1))))
            poly(px,market[:n],accent,3); dot(px,*market[n-1],3,accent)
        elif feature=="debrief":
            # 盤後：四個資料模組依序收斂到今日結論。
            nodes=[(98,56),(98,100),(262,56),(262,100)]; center=(180,78)
            for k,(x,y) in enumerate(nodes):
                active=((i-k*7)%frames)/frames
                a=70+int(150*(.5+.5*m.sin(2*m.pi*active)))
                dot(px,x,y,10,(ar,ag,ab,a)); seg(px,(x+(13 if x<180 else -13),y),center,line,2)
            dot(px,180,78,20,blend(accent,30+30*pulse)); dot(px,180,78,8,accent)
            ring=22+int(4*pulse); dot(px,180,78,ring,blend(accent,35))
        elif feature=="chips":
            # 籌碼：外資／投信／自營三股資金流真正匯入核心。
            sources=[(92,54),(92,78),(92,102)]; c=(190,78)
            for k,(sx,sy) in enumerate(sources):
                seg(px,(sx,sy),(c[0]-18,c[1]),line,2)
                q=((i-k*8)%frames)/frames; x=int(sx+(c[0]-18-sx)*q); y=int(sy+(c[1]-sy)*q)
                dot(px,x,y,5,blend(accent,90)); dot(px,x,y,2,accent)
            dot(px,*c,18,blend(accent,35+25*pulse)); dot(px,*c,9,accent)
        elif feature=="news":
            # 新聞：文章不是滑一條掃描線，而是由多篇逐漸濃縮成一張摘要卡。
            for k,y in enumerate((45,69,93)):
                q=max(0,min(1,(t*3-k)*1.2)); x=76+int(62*q)
                card(px,x,y,x+170,y+19,blend(accent,80 if k else 150),(255,255,255,255))
                _rect(px,x+12,y+6,x+52,y+9,blend(accent,170 if q>0.7 else 80)); _rect(px,x+61,y+7,x+150,y+9,line)
            # 最後一張摘要卡呼吸
            q=max(0,min(1,(t-.58)/.35)); w=int(80*q)
            card(px,140,53,220,97,blend(accent,120),(255,255,255,255)); _rect(px,153,67,153+w,71,accent); _rect(px,153,79,205,82,line)
        elif feature=="positions":
            # 健檢：五因子依序打勾，掃描游標由左至右。
            labels=["REV","VAL","IND","FLOW","TECH"]
            for k,x in enumerate((82,126,170,214,258)):
                active=(i//5)%5
                c=accent if k==active else line
                dot(px,x,72,13,blend(c,65 if k!=active else 220));
                if k<active or (k==active and i%5>=3):
                    seg(px,(x-5,72),(x-1,77),accent,2); seg(px,(x-1,77),(x+6,66),accent,2)
                _rect(px,x-14,96,x+14,98,blend(accent,110 if k==active else 45))
        elif feature=="turning":
            # 轉折：兩條趨勢線交會，交點脈衝。
            a=[(86,105),(120,98),(150,90),(180,78),(210,66),(242,58),(274,51)]
            b=[(86,54),(120,62),(150,70),(180,78),(210,88),(242,96),(274,103)]
            poly(px,a,line,2); poly(px,b,line,2); poly(px,a[:max(2,2+int(t*5))],accent,3); poly(px,b[:max(2,2+int(t*5))],accent,3)
            dot(px,180,78,10,blend(accent,40+35*pulse)); dot(px,180,78,3,accent)
        elif feature=="etf":
            # ETF：三張基金資訊卡從後往前聚焦到中間。
            for k,(x,y) in enumerate(((86,57),(145,45),(204,57))):
                q=.5+.5*m.sin(phase+k*2.1); shift=int(5*q)
                card(px,x+shift,y,x+54+shift,y+42,blend(accent,90 if k!=1 else 180),(255,255,255,255))
                _rect(px,x+12+shift,y+12,x+34+shift,y+15,blend(accent,180 if k==1 else 90)); _rect(px,x+12+shift,y+23,x+43+shift,y+25,line)
            dot(px,172,107,3,accent)
        elif feature=="positions_export":
            # 持股：一頁組合報告由底部浮起，內容逐行生成。
            q=(.5+.5*m.sin(phase)); y=int(37+5*(1-q)); card(px,122,y,238,y+78,blend(accent,130),(255,255,255,255))
            _rect(px,140,y+16,192,y+19,blend(accent,180))
            for k,w in enumerate((72,52,66,44)): _rect(px,140,y+29+k*9,140+w,y+31+k*9,line)
        else:
            _rect(px,90,83,270,85,line); x=90+int(180*t); _rect(px,90,83,x,85,accent); dot(px,x,84,4,accent)
    out=[b"\x89PNG\r\n\x1a\n",_png_chunk(b"IHDR",struct.pack(">IIBBBBB",W,H,8,6,0,0,0)),_png_chunk(b"acTL",struct.pack(">II",frames,0))]
    for i in range(frames):
        px=[[(255,255,255,255) for _ in range(W)] for _ in range(H)]; draw(px,i)
        raw=bytearray()
        for row in px:
            raw.append(0)
            for r,g,b,a in row: raw+=bytes((r,g,b,a))
        comp=zlib.compress(bytes(raw),9); seq=0 if i==0 else 2*i-1
        out.append(_png_chunk(b"fcTL",struct.pack(">IIIIIHHBB",seq,W,H,0,0,2,10,0,0)))
        out.append(_png_chunk(b"IDAT",comp) if i==0 else _png_chunk(b"fdAT",struct.pack(">I",2*i)+comp))
    out.append(_png_chunk(b"IEND",b"")); return b"".join(out)


@app.route("/line-assets/loading-v99/<feature>/stage-<int:stage_index>.png", methods=["GET"])
def line_stage_dot_asset(feature, stage_index):
    """LINE 階段進度點：每一個點本身都是 APNG，依序呼吸而非永遠停在第一點。"""
    feature = str(feature or "").strip().lower()
    if feature not in _LINE_UX_CONFIG or stage_index not in (0, 1, 2):
        abort(404)
    key = f"stage:{feature}:{stage_index}"
    with _LINE_LOADING_IMAGE_LOCK:
        data = _LINE_LOADING_IMAGE_CACHE.get(key)
        if data is None:
            data = _make_line_stage_dot_apng(feature, stage_index)
            _LINE_LOADING_IMAGE_CACHE[key] = data
    return app.response_class(data, mimetype="image/png", headers={"Cache-Control":"no-cache, no-store, must-revalidate", "Pragma":"no-cache", "Expires":"0"})


@app.route("/line-assets/loading-v99/<feature>.png", methods=["GET"])
def line_loading_asset_v98(feature):
    """V99 主動畫資產；版本化 URL 避免 LINE 快取舊版。"""
    feature = str(feature or "").strip().lower()
    if feature not in _LINE_UX_CONFIG:
        abort(404)
    with _LINE_LOADING_IMAGE_LOCK:
        data = _LINE_LOADING_IMAGE_CACHE.get(f"main:{feature}")
        if data is None:
            data = _make_line_loading_apng(feature)
            _LINE_LOADING_IMAGE_CACHE[f"main:{feature}"] = data
    return app.response_class(data, mimetype="image/png", headers={"Cache-Control":"no-cache, no-store, must-revalidate", "Pragma":"no-cache", "Expires":"0"})


@app.route("/line-assets/loading-v97/<feature>.png", methods=["GET"])
def line_loading_asset(feature):
    """LINE 自製載入動畫資產；V97 使用版本化 URL，避免舊版圖片快取。"""
    feature = str(feature or "").strip().lower()
    if feature not in _LINE_UX_CONFIG:
        abort(404)
    with _LINE_LOADING_IMAGE_LOCK:
        data = _LINE_LOADING_IMAGE_CACHE.get(feature)
        if data is None:
            data = _make_line_loading_apng(feature)
            _LINE_LOADING_IMAGE_CACHE[feature] = data
    return app.response_class(data, mimetype="image/png", headers={"Cache-Control":"no-cache, no-store, must-revalidate", "Pragma":"no-cache", "Expires":"0"})


def _line_async_normalize_result(result):
    if isinstance(result, (TextSendMessage, FlexSendMessage)):
        return result
    if isinstance(result, (list, tuple)):
        normalized = []
        for item in result:
            if isinstance(item, (TextSendMessage, FlexSendMessage)):
                normalized.append(item)
            elif item is not None:
                normalized.append(TextSendMessage(text=str(item)))
        return normalized or [TextSendMessage(text="目前沒有可用結果，請稍後再試。")]
    if result is None:
        return TextSendMessage(text="目前沒有可用結果，請稍後再試。")
    return TextSendMessage(text=str(result))


def _line_async_query(user_id, feature, build_fn, reply_token, base_url=None,
                      quick_reply_builder=None):
    """先用 LINE 原生 Loading（不傳送訊息），完成後優先使用 Reply API。

    Reply Token 只能使用一次且須在 webhook 收到後一分鐘內使用。
    舊版先用 Reply Token 傳送自訂 Loading Flex，導致正式結果只能改走
    Push API，查詢功能因此受到月推播額度影響。新版改用獨立的
    /v2/bot/chat/loading/start 顯示原生動畫，保留 Reply Token 給分析結果。
    """
    cfg = _line_ux_config(feature)
    if not _line_async_claim(user_id, feature):
        active_feature = _line_async_active_feature(user_id)
        active_cfg = _line_ux_config(active_feature or feature)
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(
                    text=(f"{active_cfg['emoji']} {active_cfg['name']}分析仍在處理中，"
                          f"目前這次「{cfg['name']}」查詢尚未開始；完成後再輸入即可。"),
                    quick_reply=build_quick_reply()))
        except Exception as exc:
            print(f"⚠️ LINE 重複查詢回覆失敗 {user_id}: {exc}")
        return False

    # This Render service has a single 512 MiB instance. Per-user deduplication
    # alone still lets different users/features build large reports together.
    # Admit one expensive LINE report at a time and explicitly reject overflow.
    if not _LINE_HEAVY_QUERY_SLOT.acquire(blocking=False):
        _line_async_release(user_id)
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(
                    text="📊 目前另一份分析正在整理，為避免服務中斷，請稍候再輸入一次。",
                    quick_reply=build_quick_reply()))
            print(f"⏳ LINE 查詢因全域記憶體保護暫緩 {user_id} {cfg['name']}")
        except Exception as exc:
            print(f"⚠️ LINE 忙碌提示送出失敗 {user_id} {cfg['name']}: {type(exc).__name__}: {exc}")
        return False

    # 官方 Loading API 不會消耗 Reply Token，也不會送出一則計費訊息。
    # 即使 Loading API 暫時失敗，也不能中斷正式分析與結果回覆。
    # 設為官方允許的最長 60 秒，讓較慢的持股／個股分析期間 Loading 不會太早消失。
    loading_seconds = 60
    # 先快速嘗試原生 Loading，避免網路重試讓 LINE webhook 卡住；若 API 沒啟動，
    # 立刻用 Reply Token 顯示文字收件回饋，完成結果改由 Push 傳回。
    loading_ok = start_loading_animation(
        user_id, loading_seconds, max_attempts=1, timeout=(1.2, 1.8))
    reply_token_used = False
    if not loading_ok:
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(
                    text=f"⏳ 已收到「{cfg['name']}」查詢，正在整理資料；完成後會在這裡自動回覆。",
                    quick_reply=build_quick_reply()))
            reply_token_used = True
            print(f"📩 LINE Loading 未啟動，已先回覆收件狀態：{user_id} / {cfg['name']}")
        except Exception as ack_exc:
            print(f"⚠️ LINE 收件狀態回覆失敗，保留 Reply Token 給結果：{user_id} / {cfg['name']} / {type(ack_exc).__name__}")

    # LINE 原生 Loading 單次最多顯示 60 秒。遇到冷資料查詢時定期延長，
    # 讓使用者不會在分析尚未完成時看著動畫消失；這不會送出額外訊息。
    loading_stop = threading.Event()
    loading_heartbeat = None
    if loading_ok:
        def _keep_loading_visible():
            while not loading_stop.wait(45):
                if not start_loading_animation(user_id, loading_seconds):
                    print(f"⚠️ LINE Loading 延長失敗：{user_id} / {cfg['name']}")
        try:
            loading_heartbeat = threading.Thread(
                target=_keep_loading_visible,
                name=f"line-loading-{feature}", daemon=True)
            loading_heartbeat.start()
        except Exception as exc:
            print(f"⚠️ LINE Loading 延長執行緒啟動失敗：{user_id} / {cfg['name']}: {exc}")

    def _send_final_messages(messages):
        """最多五則使用同一個 Reply Token；超出部分才使用 Push。"""
        normalized = list(messages or [])
        if not normalized:
            normalized = [TextSendMessage(text="目前沒有可用結果，請稍後再試。")]
        for message in normalized:
            try:
                message.quick_reply = (quick_reply_builder() if quick_reply_builder else build_quick_reply())
            except Exception:
                pass

        reply_batch = normalized[:5]
        push_batch = normalized[5:]
        if reply_token_used:
            reply_exc = RuntimeError("Reply Token 已用於收件狀態")
        else:
            reply_exc = None
        if reply_exc is None:
            try:
                line_bot_api.reply_message(reply_token, reply_batch)
                print(f"📩 LINE 背景查詢使用 Reply 回傳 {user_id} {cfg['name']}（{len(reply_batch)} 則）")
            except Exception as exc:
                reply_exc = exc
        if reply_exc is not None:
            print(f"⚠️ LINE Reply 回傳失敗，改用 Push 備援 {user_id} {cfg['name']}: {type(reply_exc).__name__}: {reply_exc}")
            # 僅在 Reply API 失敗時才退回 Push；正常主動查詢不再固定消耗 Push 額度。
            for index, message in enumerate(reply_batch, 1):
                _push_line_with_retry(user_id, message, reply=True)
                print(f"📤 LINE Push 備援送出 {user_id} {cfg['name']} {index}/{len(reply_batch)}")

        # LINE 單次 Reply 最多五則；超出的結果保留原有 Push 傳送能力。
        for index, message in enumerate(push_batch, 1):
            try:
                _push_line_with_retry(user_id, message, reply=True)
                print(f"📤 LINE 超量分段 Push 送出 {user_id} {cfg['name']} {index}/{len(push_batch)}")
            except Exception as push_exc:
                # 前五則已成功 Reply；額外分段失敗只記錄，不再補發錯誤訊息造成重複通知。
                print(f"❌ LINE 額外分段 Push 失敗 {user_id} {cfg['name']} {index}/{len(push_batch)}: {push_exc}")
                break

    shared = getattr(_LINE_CHAT, "shared", False)

    def worker():
        t0 = time.time()
        _LINE_CHAT.shared = shared  # 換了執行緒要重新記住是不是群組
        try:
            result = build_fn()
            outbound = _line_async_normalize_result(result)
            outbound_messages = outbound if isinstance(outbound, list) else [outbound]
            _send_final_messages(outbound_messages)
            print(f"✅ LINE 背景查詢完成 {user_id} {cfg['name']}（{time.time()-t0:.1f}s，訊息數={len(outbound_messages)}，NativeLoading={'有' if loading_ok else '無'}）")
        except Exception as exc:
            print(f"❌ LINE 背景查詢失敗 {user_id} {cfg['name']}: {type(exc).__name__}: {exc}")
            error_message = TextSendMessage(
                text=(f"{cfg['emoji']} 【{cfg['name']}】\n\n"
                      "這次資料整理沒有完成，可能是外部資料源暫時延遲。\n"
                      "請稍後再試一次；如果連續失敗，再告訴我。"),
                quick_reply=build_quick_reply())
            try:
                # 若已先回覆收件提示，Reply Token 已消耗，錯誤狀態直接 Push。
                if reply_token_used:
                    raise RuntimeError("Reply Token 已用於收件狀態")
                line_bot_api.reply_message(reply_token, error_message)
            except Exception as reply_exc:
                print(f"⚠️ LINE 錯誤通知改用 Push 備援 {user_id}: {reply_exc}")
                try:
                    _push_line_with_retry(user_id, error_message, reply=True)
                except Exception as push_exc:
                    print(f"❌ LINE 背景查詢失敗通知也送不出去 {user_id}: {push_exc}")
        finally:
            loading_stop.set()
            _line_async_release(user_id)
            _LINE_HEAVY_QUERY_SLOT.release()

    try:
        threading.Thread(
            target=worker,
            name=f"line-query-{feature}",
            daemon=True).start()
        return True
    except Exception as exc:
        loading_stop.set()
        _line_async_release(user_id)
        _LINE_HEAVY_QUERY_SLOT.release()
        print(f"❌ LINE 背景查詢執行緒啟動失敗 {user_id}: {exc}")
        try:
            line_bot_api.reply_message(
                reply_token,
                TextSendMessage(text=f"{cfg['emoji']} {cfg['name']}暫時無法啟動，請稍後再試。"))
        except Exception as reply_exc:
            print(f"❌ LINE 啟動失敗通知送出失敗 {user_id}: {reply_exc}")
        return False

# Verify the actual account mapping without logging account IDs or credentials.
try:
    from line_portfolio_sharing import SharingSettings as _LineSharingSettings
    _line_sharing_ready = bool(_LineSharingSettings(get_db_connection, release_db_connection, os.environ).owner())
    print("LINE具名持股分享：" + ("公開查詢擁有者已確認" if _line_sharing_ready else "缺少明確擁有者"), flush=True)
except Exception as _sharing_config_error:
    print("LINE具名持股分享設定檢查未完成：" + type(_sharing_config_error).__name__, flush=True)


def _line_shared_owner_portfolio_flex(url=None):
    """公開的持股卡。url 是「查的人」自己的登入連結，絕不能用持股主人的。"""
    from line_portfolio_sharing import SharingSettings
    owner = SharingSettings(get_db_connection, release_db_connection, os.environ).owner()
    if not owner:
        return TextSendMessage(text="秉軒的持股暫時無法讀取，請稍後再試。")
    # Everyone receives the same owner's public report. Never use requester ID
    # to select the portfolio; private web / trading access stays unchanged.
    return _line_public_portfolio(owner, url)


def _reply_taiex_line_card(event, payload):
    if payload.get("type") == "flex":
        outbound = FlexSendMessage(alt_text=payload["altText"], contents=payload["contents"])
    else:
        outbound = TextSendMessage(text=payload["text"])
    line_bot_api.reply_message(event.reply_token, outbound)


def _taiex_admin_line_action(event, data):
    try:
        return taiex_line_admin_action(
            event.source.user_id, getattr(event.source, "type", ""), data,
            is_admin=is_admin, users=lambda: _admin_user_rows(status="all", limit=500, offset=0),
            service=_taiex_reduction_service(),
            queue_check=lambda: run_in_background("大盤加減碼提醒", _run_taiex_reduction_alerts))
    except Exception as exc:
        print("LINE月線管理未確認：" + type(exc).__name__, flush=True)
        return {"type": "text", "text": "操作結果未確認，請重新開啟「名單」查看狀態；測試重試使用同一紀錄防止重複。"}


@handler.add(PostbackEvent)
def handle_taiex_admin_postback(event):
    data = str(event.postback.data or "")
    if data.startswith("tr=1&"):
        _reply_taiex_line_card(event, _taiex_admin_line_action(event, data))
    elif data.startswith("lk="):
        _handle_line_link_postback(event, data)


def _line_link_reply(event, text):
    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=text))


def _line_link_account_summary(cur, account):
    """確認卡上用來認出帳號的資訊：遮罩 Email、持股與自選檔數（不含金額）。"""
    cur.execute("SELECT email FROM user_auth_identities WHERE user_id = %s AND email IS NOT NULL "
                "ORDER BY created_at LIMIT 1", (account,))
    row = cur.fetchone()
    email = _line_link.mask_email(row[0] if row else "")
    cur.execute("SELECT COUNT(DISTINCT code) FROM positions WHERE user_id = %s AND shares > 0", (account,))
    holdings = int((cur.fetchone() or [0])[0] or 0)
    cur.execute("SELECT COUNT(*) FROM watchlists WHERE user_id = %s", (account,))
    watch = int((cur.fetchone() or [0])[0] or 0)
    return email, holdings, watch


def _line_link_confirm_card(code, email, holdings, watch):
    return _line_card("確認綁定台股 BOT 帳號", line_cards.message(
        "綁定帳號", email or "沒有 Email 的帳號", [f"持股 {holdings} 檔，自選 {watch} 檔", "綁定後提醒會送到這個 LINE"],
        [line_cards.postback("確認綁定", f"lk=ok&c={code}"), line_cards.postback("不是我，取消", f"lk=no&c={code}", "secondary")]))


def _handle_line_link_text(event, line_uid, text):
    """LINE 端的「綁定 123456」與「解除綁定」。有處理就回傳 True。"""
    if getattr(event.source, "type", "user") != "user":
        return False
    code = _line_link.parse_bind_text(text)
    if code:
        if _LINE_LINK_FAILS.locked(line_uid):
            _line_link_reply(event, _line_link.MESSAGES[_line_link.LOCKED])
            return True
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            result, account = _line_link.claim(cur, code, line_uid, taiwan_now())
            summary = _line_link_account_summary(cur, account) if result == _line_link.OK else None
            conn.commit()
            cur.close()
        except Exception as exc:
            conn.rollback()
            print(f"❌ LINE 綁定碼處理失敗：{type(exc).__name__}", flush=True)
            _line_link_reply(event, "綁定暫時失敗，請稍後再試。")
            return True
        finally:
            release_db_connection(conn)
        if result == _line_link.BAD_CODE:
            _LINE_LINK_FAILS.fail(line_uid)
        if result != _line_link.OK:
            _line_link_reply(event, _line_link.MESSAGES.get(result, "綁定沒有成功，請稍後再試。"))
            return True
        _LINE_LINK_FAILS.clear(line_uid)
        line_bot_api.reply_message(event.reply_token, _line_link_confirm_card(code, *summary))
        return True
    if _line_link.is_unbind_text(text):
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            account = _line_link.unlink_line(cur, line_uid)
            conn.commit()
            cur.close()
        except Exception as exc:
            conn.rollback()
            print(f"❌ LINE 解除綁定失敗：{type(exc).__name__}", flush=True)
            _line_link_reply(event, "解除綁定暫時失敗，請稍後再試。")
            return True
        finally:
            release_db_connection(conn)
        _line_map_forget()
        if account:
            _line_link_reply(event, "已解除綁定。這個 LINE 不會再收到那個帳號的提醒；帳號的持股、紀錄、自選股都還在，之後可以在 App 設定重新綁定。")
        else:
            _line_link_reply(event, "這個 LINE 沒有綁定其他帳號，不需要解除。")
        return True
    return False


def _handle_line_link_postback(event, data):
    line_uid = str(event.source.user_id or "")
    params = dict(part.split("=", 1) for part in data.split("&") if "=" in part)
    action, code = params.get("lk"), str(params.get("c") or "")
    if not re.fullmatch(r"\d{6}", code):
        return
    now = taiwan_now()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        if action == "no":
            _line_link.cancel(cur, code, line_uid, now)
            conn.commit()
            cur.close()
            _line_link_reply(event, "已取消，這組綁定碼已作廢。如果不是你本人產生的，可以忽略。")
            return
        name = None
        try:
            name = line_bot_api.get_profile(line_uid).display_name
        except Exception:
            name = None
        result, _account = _line_link.confirm(cur, code, line_uid, now, display_name=name)
        conn.commit()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"❌ LINE 綁定確認失敗：{type(exc).__name__}", flush=True)
        _line_link_reply(event, "綁定暫時失敗，請稍後再試。")
        return
    finally:
        release_db_connection(conn)
    _line_map_forget()
    if result == _line_link.OK:
        _line_link_reply(event, "✅ 綁定完成！之後沒開 App 通知的提醒會送到這裡，也可以直接在這裡查自選股。要解除時輸入「解除綁定」或到 App 設定。")
    else:
        _line_link_reply(event, _line_link.MESSAGES.get(result, "綁定沒有成功，請回 App 重新產生綁定碼。"))


@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    line_uid = event.source.user_id
    _LINE_CHAT.shared = getattr(event.source, "type", "user") != "user"
    if _handle_line_link_text(event, line_uid, event.message.text.strip()):
        return
    # 綁定了 Google 帳號的 LINE 就代表那個帳號：查詢、自選、網頁登入都用那個帳號。
    user_id = _account_for_line(line_uid)
    if _admin_console.is_blocked(user_id):
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="這個帳號已被停用，如有疑問請聯絡經營者。"))
        return
    flex_reply = None  # 若為 Flex 訊息（彩色選單），改用這個回覆
    admin_quick_reply = None
    text = event.message.text.strip()
    text_upper = text.upper()
    # 隱藏指令別名：秉軒與「高雄許光漢」都是同一位使用者，
    # 只把不同說法統一成既有指令，不建立第二份資料或改變資料歸屬。
    hidden_command_text = "".join(text.split())
    if hidden_command_text in {"高雄許光漢持股", "高雄許光漢的持股", "秉軒的持股"}:
        text = "秉軒持股"
    elif hidden_command_text in {
        "秉軒的操作日報", "秉軒操作日報",
        "高雄許光漢操作日報", "高雄許光漢的操作日報",
    }:
        # 舊操作日報指令也統一導向合併圖卡，避免使用者要分開查詢。
        text = "秉軒持股"
    text_upper = text.upper()
    pure_code = normalize_code(text)  # 保留主動式ETF的英文尾碼，如 00981A

    if text in ("產業地圖", "產業排行", "產業轉強", "產業轉弱", "概念股") or text.startswith("概念股 ") or (text.startswith("#") and len(text) <= 65):
        allowed, _ = rate_limit_ok(user_id, "normal")
        if allowed:
            reply = _line_try("產業地圖", lambda: build_line_industry_message(user_id, text, request.url_root.rstrip("/"))) or TextSendMessage(text="產業地圖暫時讀不到，請稍後再試。")
        else:
            reply = TextSendMessage(text="查太快了，請稍後再試。")
        reply.quick_reply = build_quick_reply()
        line_bot_api.reply_message(event.reply_token, reply)
        return

    if text in ("名單", "使用者名單", "使用者", "VIP", "月線提醒管理", "月線提醒測試", "名單詳情"):
        if text == "名單詳情" and is_admin(user_id) and getattr(event.source, "type", "") == "user":
            payload = {"type": "text", "text": build_admin_user_list_report(status="all", limit=10)}
        else:
            action = "test" if text == "月線提醒測試" else "list"
            payload = _taiex_admin_line_action(event, "tr=1&action=" + action)
        _reply_taiex_line_card(event, payload)
        return

    # Explicit per-user opt-in; no automatic broadcast to existing users.
    if text in ("減碼提醒", "減碼提醒開啟", "減碼提醒關閉"):
        try:
            reply = _taiex_reduction_service().command(user_id, text)
        except Exception as exc:
            print("月線提醒設定未確認：" + type(exc).__name__, flush=True)
            reply = "提醒設定未能確認，請稍後輸入「減碼提醒」查看狀態。"
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=reply))
        if text == "減碼提醒開啟":
            run_in_background("大盤加減碼提醒", _run_taiex_reduction_alerts)
        return

    # 「選單」是純靜態回覆，不應先等待 LINE 個人資料、使用者 upsert
    # 或活動紀錄寫入；否則資料庫池／Supabase 短暫延遲就會讓使用者
    # 看到訊息已送出，卻要按第二、第三次才收到選單。
    # 先回覆，再把非必要的紀錄放到背景執行緒，維持快速且不改變功能。
    if text_upper in ["MENU", "選單", "幫助", "HELP"]:
        allowed, wait = rate_limit_ok(user_id, "normal")
        if not allowed:
            line_bot_api.reply_message(event.reply_token, TextSendMessage(
                text=f"⏳ 選單請稍等 {wait} 秒再試。", quick_reply=build_quick_reply()))
            return
        try:
            menu_reply = build_menu_flex(user_id, request.url_root.rstrip("/"))
            menu_reply.quick_reply = build_quick_reply()
            line_bot_api.reply_message(event.reply_token, menu_reply)
        except Exception as exc:
            print(f"❌ 選單快速回覆失敗 {user_id}: {type(exc).__name__}: {exc}")
            try:
                line_bot_api.reply_message(
                    event.reply_token,
                    TextSendMessage(text="選單載入失敗，請稍後再試。", quick_reply=build_quick_reply()))
            except Exception as fallback_exc:
                print(f"❌ 選單 fallback 回覆失敗 {user_id}: {fallback_exc}")
            return

        def _record_menu_activity():
            try:
                add_user_to_db(user_id)
                record_activity(user_id, "more", action="message", source="line")
            except Exception as exc:
                print(f"⚠️ 選單背景紀錄失敗 {user_id}: {exc}")

        try:
            threading.Thread(target=_record_menu_activity, daemon=True).start()
        except Exception as exc:
            print(f"⚠️ 選單背景紀錄執行緒啟動失敗 {user_id}: {exc}")
        return

    # 隱藏指令要先回覆，避免資料庫 upsert 或一般限流流程失敗時，
    # 使用者只看到自己送出的訊息、機器人卻完全沒有回覆。
    if text == "公開我的持股":
        if not is_admin(user_id) or getattr(event.source, "type", "") != "user":
            message = "此分享指令限管理員本人於機器人一對一對話設定。"
        else:
            try:
                from line_portfolio_sharing import SharingSettings
                ok = SharingSettings(get_db_connection, release_db_connection, os.environ).enable(user_id)
                message = ("已開啟你的持股分享。其他人輸入「秉軒的持股」即可查看配置比例、今日漲跌與操作日報；不含實際股數、成本、資產金額或操作權限。"
                           if ok else "分享已綁定其他管理員，沒有變更帳號。")
            except Exception:
                message = "分享設定未能確認，請稍後再試；不會改動持股。"
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=message))
        return

    if _LINE_CHAT.shared and text_upper in ("網頁", "WEB", "網頁版", "產生登入網址", "登入網址", "LOGIN URL", "顯示登入網址", "顯示網址",
                                            "選股台", "選股工作台", "工作台"):
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="這個是你自己的登入連結，請到和我的一對一聊天室打。"))
        return

    if text == "秉軒持股":
        line_base_url = public_web_base_url(request.url_root.rstrip("/"))
        # 按鈕用查的人自己的登入連結，不是持股主人的。
        url = _line_feature_web_url(user_id, "home", line_base_url)
        _line_async_query(
            user_id, "positions_export",
            lambda: _line_shared_owner_portfolio_flex(url),
            event.reply_token, line_base_url)
        return


    add_user_to_db(user_id)


    # 濫用防護：耗時指令有較嚴格的上限。擋下時明確告知還要等多久，
    # 而不是靜默忽略——後者會讓人以為機器人壞了而狂點，反而更糟。
    kind = "heavy" if (text in HEAVY_COMMANDS or text in SLOW_COMMANDS) else "normal"
    allowed, wait = rate_limit_ok(user_id, kind)
    if not allowed:
        line_bot_api.reply_message(event.reply_token, TextSendMessage(
            text=(f"⏳ 查詢太頻繁了，請稍等 {wait} 秒再試。\n\n"
                  f"每個指令都要即時抓取行情與財務資料，"
                  f"短時間內重複查詢會影響其他使用者。"),
            quick_reply=build_quick_reply()))
        return

    feature = infer_line_feature(text)
    if feature:
        record_activity(user_id, feature, action="message", source="line")

    # V86：所有真正需要抓行情／新聞／法人／全市場計算的查詢統一走背景。
    # 不在這裡使用 request.url_root 進背景執行緒；先轉成純字串，避免 Flask
    # request context 離開 webhook 後被背景 worker 讀取而出現「查詢沒有完成」。
    line_base_url = public_web_base_url(request.url_root.rstrip("/"))

    # 📱 安裝教學：LINE 只顯示清楚步驟；完整截圖統一放在 Web 教學頁。
    if text in ("安裝教學", "加入主畫面", "手機App", "手機 APP"):
        try:
            install_reply = build_line_install_message(user_id, line_base_url)
            install_reply.quick_reply = build_quick_reply()
            line_bot_api.reply_message(event.reply_token, install_reply)
        except Exception as exc:
            print(f"❌ LINE 安裝教學失敗 {user_id}: {type(exc).__name__}: {exc}")
            try:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="安裝教學暫時打不開，請稍後再試。", quick_reply=build_quick_reply()))
            except Exception:
                pass
        return

    # 📅 行事曆：直接在 LINE 顯示本月台股＋國際重要事件，不跳網頁。
    if text in ("大行事曆", "行事曆", "日曆"):
        try:
            cal_reply = _line_big_calendar_flex(user_id, line_base_url)
            cal_reply.quick_reply = build_quick_reply()
            line_bot_api.reply_message(event.reply_token, cal_reply)
        except Exception as exc:
            print(f"❌ LINE 行事曆失敗 {user_id}: {type(exc).__name__}: {exc}")
            try:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📅 行事曆暫時無法載入，請稍後再試。", quick_reply=build_quick_reply()))
            except Exception:
                pass
        return

    async_feature = None
    async_builder = None

    if text in ("自選", "WATCHLIST", "健檢", "自選健檢"):
        async_feature = "positions"
        async_builder = lambda: build_line_watchlist_message(user_id, line_base_url)
    elif is_etf(pure_code) and 4 <= len(pure_code) <= 7 and len(text) <= 8 and " " not in text:
        async_feature = "etf"
        async_builder = lambda: build_single_etf_report(pure_code, user_id, line_base_url)
    elif 4 <= len(pure_code) <= 7 and len(text) <= 8 and " " not in text:
        # 純股票代號（例如 2308）直接在 LINE 對話回傳個股健檢 Flex 訊息；
        # 網頁完整分析連結只是附加入口，不取代聊天內的分析內容。
        async_feature = "quote"
        async_builder = lambda: build_single_stock_report(pure_code, user_id, line_base_url)
    elif text in ("新聞", "自選新聞"):
        async_feature = "news"
        async_builder = lambda: build_news_digest(user_id, line_base_url)
    elif text in ("盤前", "早安"):
        async_feature = "premarket"
        async_builder = lambda: build_morning_push_message(user_id, line_base_url)
    elif text in ("解盤", "盤後解盤", "盤後"):
        async_feature = "debrief"
        async_builder = lambda: build_market_recap_line_message(user_id, line_base_url)
    elif text in ("籌碼", "籌碼超人", "認養", "轉折", "轉折觀察"):
        async_feature = "chips"
        async_builder = lambda: build_line_chips_message(user_id, line_base_url)
    elif text in ("雷達", "選股", "黑馬"):
        async_feature = "radar"
        async_builder = lambda: build_line_screener_message(user_id, line_base_url)
    elif text in ("波段", "波段名單"):
        async_feature = "swing"
        async_builder = lambda: build_line_swing_message(user_id, line_base_url)
    elif text in ("持股", "庫存", "我的持股"):
        async_feature = "positions_export"
        async_builder = lambda: build_line_holdings_message(user_id, line_base_url)
    elif text in ("匯出持股", "持股匯出"):
        async_feature = "positions_export"
        async_builder = lambda: build_holdings_text(user_id)

    if async_feature and async_builder:
        _line_async_query(user_id, async_feature, async_builder,
                          event.reply_token, line_base_url)
        # 重型查詢已在 _line_async_query 統一啟動 LINE 官方原生 Loading。
        return

    # 非重型／管理流程維持原本同步回覆。

    # 0. 管理指令（只有 ADMIN_USER_ID 本人可用，其他人輸入等同無效指令）
    if is_admin(user_id) and text in ["管理", "管理中心"]:
        reply = build_admin_dashboard_report()
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["使用者名單", "使用者", "名單"]:
        reply = build_admin_user_list_report(status="all", limit=10)
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["今日活躍", "活躍"]:
        reply = build_admin_user_list_report(status="today", limit=10)
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["沉睡使用者", "沉睡"]:
        reply = build_admin_user_list_report(status="dormant", limit=10)
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["功能統計", "使用統計", "統計", "數據"]:
        reply = build_admin_dashboard_report()
        admin_quick_reply = build_admin_quick_reply()

    elif is_admin(user_id) and text in ["流失", "可能流失"]:
        reply = build_admin_churn_report()
        admin_quick_reply = build_admin_quick_reply()

    elif text in ["我的ID", "我的id", "MYID"]:
        reply = f"你的 user_id：\n{user_id}"

    elif text in ["選股台", "選股工作台", "工作台"]:
        token = create_web_token(user_id)
        base = request.url_root.rstrip("/")
        if token:
            reply = ("🧰 選股工作台\n\n"
                     "雷達、籌碼、波段與 ETF 會先顯示最近有效紀錄；\n"
                     "開盤期間只局部更新價格，不會重新掃全市場。\n\n"
                     f"{base}/web/workbench?t={token}")
        else:
            reply = "❌ 產生選股工作台連結失敗，請稍後再試。"

    elif text in ["網頁", "WEB", "網頁版"]:
        # 不把一大串個人登入網址印在訊息裡，按按鈕就開；要自己貼網址的打「產生登入網址」。
        flex_reply = build_line_web_message(user_id, line_base_url)
        reply = None

    elif text in ["產生登入網址", "登入網址", "LOGIN URL"]:
        # V122：登入網址一定直接以純文字回傳。
        # 不把「網址是否顯示」綁在 Flex／Clipboard Action 上，避免不同 LINE
        # 版本或 SDK 造成整則訊息送出失敗。網址本身就是可長按複製的完整 URL。
        token = create_web_token(user_id)
        base = request.url_root.rstrip("/")
        if token:
            login_url = f"{base}/web/login?t={token}"
            # V123：只回傳登入網址，不加任何其他文字，方便直接長按／複製。
            reply = login_url
            flex_reply = None
        else:
            reply = "❌ 產生登入網址失敗，請稍後再試。"

    elif text in ["顯示登入網址", "顯示網址"]:
        token = create_web_token(user_id)
        base = request.url_root.rstrip("/")
        if token:
            login_url = f"{base}/web/login?t={token}"
            reply = login_url
        else:
            reply = "❌ 產生登入網址失敗，請稍後再試。"

    elif text in ["登入碼", "驗證碼", "CODE"]:
        reply = "登入碼功能已取消。請輸入「網頁」或「產生登入網址」取得登入連結。"

    elif is_admin(user_id) and text in ["名單", "使用者", "VIP"]:
        reply = build_user_list_report()

    elif is_admin(user_id) and text in ["統計", "數據", "使用統計"]:
        reply = build_usage_stats_report()

    elif is_admin(user_id) and (text.startswith("異常開") or text.startswith("異常關")):
        turn_on = text.startswith("異常開")
        arg = text[3:].strip()
        rows = list_users(); target = None; ambiguous = None
        if arg.isdigit() and 1 <= int(arg) <= len(rows): target = rows[int(arg)-1]
        elif arg:
            matches = [r for r in rows if arg in r[1]]
            if len(matches) == 1: target = matches[0]
            elif len(matches) > 1: ambiguous = "、".join(m[1] for m in matches[:5])
        if target:
            changed = set_push_flags(target[0], anomaly_notify=turn_on)
            if changed:
                reply = (f"{'⚡ 已開啟異常提醒' if turn_on else '▫️ 已關閉異常提醒'}：{target[1]}\n\n" + build_admin_user_list_report(status="all", limit=10))
            else: reply = "❌ 異常提醒設定沒有成功寫入，請稍後再試。"
        elif ambiguous: reply = f"符合「{arg}」的有多人：{ambiguous}\n請改用編號，例如「異常開 3」"
        else: reply = f"找不到「{arg}」。輸入「名單」查看編號。"

    elif is_admin(user_id) and text in ["靜音管理", "管理靜音"]:
        reply = ("🔕 管理使用者靜音時段\n\n"
                 "設定：靜音 使用者編號 開始小時 結束小時\n"
                 "例如：靜音 3 23 07\n\n"
                 "關閉：靜音關 使用者編號\n"
                 "例如：靜音關 3\n\n"
                 "輸入「使用者名單」可查看每位使用者目前的靜音狀態。")

    elif is_admin(user_id) and text in ["異常額度", "每日異常上限"]:
        reply = ("⚡ 管理每位使用者的異常提醒額度\n\n"
                 "先輸入：異常上限 編號\n"
                 "例如：異常上限 3\n"
                 "我會顯示第3位目前額度，並提供 0／3／5／10／20／30／50 則快捷按鈕。\n\n"
                 "也可直接輸入：異常上限 3 10\n"
                 "→ 第 3 位每天最多收到 10 則異常提醒\n\n"
                 "可設定 0～50 則。")
    elif is_admin(user_id) and text.startswith("每日上限"):
        parts = text.split()
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：每日上限 編號 數量\n例如：每日上限 3 10"
        else:
            idx, limit = int(parts[1]), int(parts[2])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif limit > 50:
                reply = "❌ 每日上限最多 50 則。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_daily_limit=limit)
                reply = (f"✅ 已設定 {target[1]}：異常提醒每日上限 {limit} 則"
                         if changed else "❌ 設定失敗，請稍後再試。")
    elif is_admin(user_id) and (text.startswith("異常上限") or text.startswith("異常額度")):
        parts = text.split()
        if len(parts) == 2 and parts[1].isdigit():
            idx = int(parts[1])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            else:
                target = rows[idx-1]
                current = get_anomaly_user_settings(target[0])[0]
                reply = (f"👤 {target[1]}\n"
                         f"目前每日異常上限：{current} 則\n\n"
                         f"請直接點下方數字，或輸入：異常上限 {idx} 數量")
                admin_quick_reply = build_anomaly_limit_quick_reply(idx)
        elif len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：異常上限 編號 數量\n例如：異常上限 3 10（第3位每天最多10則）"
        else:
            idx, limit = int(parts[1]), int(parts[2])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif limit > 50:
                reply = "❌ 每日上限最多 50 則。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_daily_limit=limit)
                reply = (f"✅ 已設定 {target[1]}：異常提醒每日上限 {limit} 則\n\n"
                         + "輸入「使用者名單」可查看全部額度。" if changed else "❌ 設定失敗，請稍後再試。")

    elif is_admin(user_id) and text.startswith("異常冷卻"):
        parts = text.split()
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：異常冷卻 編號 分鐘\n例如：異常冷卻 3 60"
        else:
            idx, minutes = int(parts[1]), int(parts[2])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif minutes > 1440:
                reply = "❌ 冷卻時間最多 1440 分鐘。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_cooldown_minutes=minutes)
                reply = (f"✅ 已設定 {target[1]}：異常提醒冷卻 {minutes} 分鐘" if changed else "❌ 設定失敗，請稍後再試。")

    elif is_admin(user_id) and (text.startswith("S級突破") or text.startswith("S級不突破")):
        turn_on = text.startswith("S級突破")
        parts = text.split()
        if len(parts) != 2 or not parts[1].isdigit():
            reply = "格式：S級突破 編號 或 S級不突破 編號"
        else:
            idx = int(parts[1]); rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], anomaly_s_bypass_limit=turn_on)
                reply = (f"✅ 已設定 {target[1]}：S級異常{'可突破每日上限' if turn_on else '也受每日上限限制'}" if changed else "❌ 設定失敗，請稍後再試。")

    elif is_admin(user_id) and (text.startswith("開通") or text.startswith("停用")):
        turn_on = text.startswith("開通")
        arg = text[2:].strip()
        rows = list_users()
        target, ambiguous = None, None

        if arg.isdigit() and 1 <= int(arg) <= len(rows):
            target = rows[int(arg) - 1]
        elif arg:
            matches = [r for r in rows if arg in r[1]]
            if len(matches) == 1:
                target = matches[0]
            elif len(matches) > 1:
                ambiguous = "、".join(m[1] for m in matches[:5])

        if target:
            changed = set_push_flags(target[0], notify=turn_on, requested=False)
            if changed:
                reply = (f"{'🔔 已開通' if turn_on else '🔕 已停用'}：{target[1]}\n\n"
                         + build_admin_user_list_report(status="all", limit=10))
            else:
                reply = "❌ 推播設定沒有成功寫入，請稍後再試。\n\n" + build_admin_user_list_report(status="all", limit=10)
        elif ambiguous:
            reply = f"符合「{arg}」的有多人：{ambiguous}\n請改用編號，例如「開通 3」"
        else:
            reply = f"找不到「{arg}」。輸入「名單」查看編號。"

    # 1. 加自選（可同時指定分類，例如「加 2330 長線」）
    elif "加" in text and 4 <= len(pure_code) <= 7:
        tag = normalize_tag(text.replace("加", "").replace(pure_code, "").strip())
        success = add_watchlist_db(user_id, pure_code, tag)
        c_name = stock_display_name(pure_code) or STOCK_NAME_MAP.get(pure_code, pure_code)
        if success:
            flex_reply = build_line_added_message(user_id, pure_code, tag, line_base_url)
            reply = None
        else:
            reply = f"❌ 新增自選失敗，資料庫寫入異常：{pure_code}"

    # 1.5 只改分類，不新增
    elif text.startswith("分類") and 4 <= len(pure_code) <= 7:
        tag = normalize_tag(text.replace("分類", "").replace(pure_code, "").strip())
        if not tag:
            reply = (f"請指定分類，例如「分類 {pure_code} 長線」\n\n"
                     f"可用分類：\n"
                     f"🌱 長線　適合看營收與估值\n"
                     f"⚡ 短線　適合看籌碼與位階\n"
                     f"👀 觀察　還沒進場，先追蹤")
        elif set_watchlist_tag(user_id, pure_code, tag):
            c_name = stock_display_name(pure_code) or pure_code
            reply = f"{TAG_ICONS[tag]} 已將 {pure_code} {c_name} 設為「{tag}」"
        else:
            reply = (f"❌ 自選清單裡沒有 {pure_code}\n"
                     f"先輸入「加 {pure_code} {tag}」新增")

    # 2. 刪自選
    elif "刪" in text and 4 <= len(pure_code) <= 7:
        remove_watchlist_db(user_id, pure_code)
        flex_reply = _line_card(f"已從自選股拿掉 {pure_code}", line_cards.message(
            "自選股", f"已拿掉 {_line_stock_name(pure_code)} {pure_code}", [], [line_cards.say("加回來", f"加 {pure_code}"), line_cards.say("看自選股", "自選")]))
        reply = None

    # 2.75 管理者可直接替指定使用者設定靜音時段
    elif is_admin(user_id) and text.startswith("靜音") and text != "靜音關" and len(text.split()) == 4:
        parts = text.split()
        if not all(x.isdigit() for x in parts[1:]):
            reply = "格式：靜音 使用者編號 開始小時 結束小時\n例如：靜音 3 23 07"
        else:
            idx, start_h, end_h = map(int, parts[1:])
            rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            elif not (0 <= start_h <= 23 and 0 <= end_h <= 23):
                reply = "❌ 小時請輸入 0～23。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], quiet_hours_enabled=True, quiet_start=start_h, quiet_end=end_h)
                reply = (f"🔕 已設定 {target[1]}：{start_h:02d}:00～{end_h:02d}:00" if changed else "❌ 靜音設定失敗，請稍後再試。")
    elif is_admin(user_id) and text.startswith("靜音關") and len(text.split()) == 2:
        parts = text.split()
        if not parts[1].isdigit():
            reply = "格式：靜音關 使用者編號\n例如：靜音關 3"
        else:
            idx = int(parts[1]); rows = list_users()
            if not (1 <= idx <= len(rows)):
                reply = "❌ 使用者編號不存在，請先輸入「名單」。"
            else:
                target = rows[idx-1]
                changed = set_push_flags(target[0], quiet_hours_enabled=False)
                reply = (f"🔔 已關閉 {target[1]} 的靜音時段" if changed else "❌ 靜音設定失敗，請稍後再試。")

    # 2.8 LINE 通知／靜音設定（使用者可自行調整）
    elif text in ["測試通知", "測試推播", "推播測試"]:
        ok, test_reply = send_line_test_notification(user_id)
        reply = test_reply
        if ok:
            flex_reply = build_line_notification_settings(user_id, "測試通知已送出")
    elif text in ["設定", "通知設定", "LINE設定", "LINE 設定"]:
        reply, flex_reply = None, build_line_notification_settings(user_id)
    elif text.startswith("靜音關") or text in ["取消靜音", "關閉靜音"]:
        if set_push_flags(user_id, quiet_hours_enabled=False):
            reply, flex_reply = None, build_line_notification_settings(user_id, "已關閉靜音")
        else:
            reply = "❌ 靜音設定更新失敗，請稍後再試。"
    elif text.startswith("靜音"):
        parts = text.split()
        if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
            reply = "格式：靜音 開始小時 結束小時\n例如：靜音 23 07"
        else:
            start_h, end_h = int(parts[1]), int(parts[2])
            if not (0 <= start_h <= 23 and 0 <= end_h <= 23):
                reply = "❌ 小時請輸入 0～23。"
            elif set_push_flags(user_id, quiet_hours_enabled=True, quiet_start=start_h, quiet_end=end_h):
                reply, flex_reply = None, build_line_notification_settings(user_id, f"{start_h:02d}:00 到 {end_h:02d}:00 靜音")
            else:
                reply = "❌ 靜音設定更新失敗，請稍後再試。"

    # 3. 推播開關設定
    elif text in ["推播開", "開啟推播", "訂閱", "申請推播"]:
        # 每日推播為名額制：LINE 免費方案每月僅 200 則主動訊息，
        # 以每人每個交易日 1 則計算，最多只能服務約 9 人，
        # 因此改為申請制，由管理者在後台開通，使用者無法自行啟用。
        if set_requested(user_id, True):
            flex_reply = build_push_request_message(
                user_id, request.url_root.rstrip("/"))
            reply = None
        else:
            reply = "❌ 推播申請沒有成功寫入，請稍後再試。"
    elif text in ["推播關", "關閉推播", "取消訂閱"]:
        # 關閉不需要審核，使用者隨時可以自己退出；同時清掉未處理申請。
        if set_push_flags(user_id, notify=False, requested=False):
            reply, flex_reply = None, build_line_notification_settings(user_id, "已關閉早上盤前")
        else:
            reply = "❌ 推播狀態沒有成功更新，請稍後再試。"

    else:
        # 指令沒對上時直接把選單給他，不要只回一句「請輸入選單」
        flex_reply = build_menu_flex(user_id, line_base_url)
        reply = None

    qr = admin_quick_reply or build_quick_reply()
    if isinstance(flex_reply, list):
        for msg in flex_reply:
            try:
                msg.quick_reply = qr
            except Exception:
                pass
        line_bot_api.reply_message(event.reply_token, flex_reply)
    elif flex_reply is not None:
        flex_reply.quick_reply = qr
        line_bot_api.reply_message(event.reply_token, flex_reply)
    else:
        line_bot_api.reply_message(
            event.reply_token, TextSendMessage(text=reply, quick_reply=qr))
