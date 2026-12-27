"""管理員後台擴充：使用者、公告、排程、主機、錯誤、群發推播、操作紀錄。

設計原則
- 新程式全放這裡，main.py 只在最後呼叫 register(app, ...) 並把舊頁的紀錄接進來。
- 每個頁面和動作都先擋：沒登入、「先逛逛」訪客、一般使用者一律進不來 (guard)。
- 會影響別人的動作 (停用、登出、公告、群發、重跑) 一律兩步：先看確認頁，再按確認；每一步都驗 CSRF，做完寫進操作紀錄。
- 隱私：不讀、不顯示任何人的持股、成本、交易明細 (隱私頁寫「經營者不會看你的持股明細」)。
- 流量：打開頁面只做少量小查詢 (計數、LIMIT 30)；錯誤紀錄、請求統計都放記憶體，不寫資料庫。
"""
import collections
import html
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import quote

from flask import got_request_exception, make_response, redirect, request

D = SimpleNamespace()          # main.py 傳進來的函式 (register 時填入)
_BOOT = time.time()
PAGE_SIZE = 30
SLOW_SECONDS = 3.0
STUCK_MINUTES = 45             # 背景工作執行超過這麼久就標成「疑似卡住」
BROADCAST_COOLDOWN_MINUTES = 60
BROADCAST_MAX_USERS = 500
BLOCK_TTL = 30                 # 停用名單在記憶體裡放幾秒
BANNER_TTL = 30

LEVELS = {"info": "一般公告", "warn": "重要提醒"}
DURATIONS = [("0", "手動關閉前一直顯示"), ("1", "1 小時"), ("12", "12 小時"),
             ("24", "1 天"), ("72", "3 天"), ("168", "7 天")]

CSS = """<style>
.ac-wrap{max-width:860px;margin:0 auto;color:var(--ink,#172033)}
.ac-card{background:var(--paper,#fff);border:1px solid var(--rule,#e4e8ee);border-radius:16px;padding:16px;margin:12px 0;box-sizing:border-box}
.ac-card h3{margin:0 0 8px;font-size:16px}
.ac-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0}
.ac-stat{background:var(--paper,#fff);border:1px solid var(--rule,#e4e8ee);border-radius:16px;padding:14px;box-sizing:border-box}
.ac-stat b{display:block;font-size:24px;line-height:1.1}
.ac-stat small{display:block;margin-top:5px;color:var(--ink-soft,#667085);font-size:12px}
.ac-note{font-size:12px;line-height:1.7;color:var(--ink-soft,#667085);margin:8px 0}
.ac-row{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:12px 0;border-top:1px solid var(--rule,#edf0f4)}
.ac-row:first-of-type{border-top:0}
.ac-row>div{min-width:0}
.ac-row b{display:block;font-size:14px;overflow-wrap:anywhere}
.ac-row small{display:block;margin-top:3px;font-size:12px;line-height:1.55;color:var(--ink-soft,#667085)}
.ac-pill{display:inline-block;border-radius:999px;padding:2px 9px;font-size:11px;font-weight:700;white-space:nowrap}
.ac-ok{background:#e7f6ee;color:#16794c}.ac-warn{background:#fff1da;color:#a15c07}.ac-bad{background:#fde8e6;color:#b42318}.ac-off{background:#eceff3;color:#5c6675}
.ac-tabs{display:flex;gap:6px;overflow-x:auto;padding:2px 0 6px;margin:6px 0}
.ac-tabs a{flex:none;padding:7px 13px;border-radius:999px;border:1px solid var(--rule,#e4e8ee);background:var(--paper,#fff);color:inherit;text-decoration:none;font-size:13px;font-weight:700}
.ac-tabs a.on{background:#315E9B;border-color:#315E9B;color:#fff}
.ac-btn{border:0;border-radius:10px;padding:11px 16px;font-size:14px;font-weight:800;background:#315E9B!important;color:#fff!important;cursor:pointer;text-decoration:none;display:inline-block}
.ac-btn.red{background:#c0392b!important}.ac-btn.gray{background:#e9edf2!important;color:#344054!important}
.ac-btn.sm{padding:7px 12px;font-size:12.5px;white-space:nowrap}
.ac-form label{display:block;font-size:13px;font-weight:700;margin:12px 0 5px}
.ac-form input[type=text],.ac-form input[type=search],.ac-form textarea,.ac-form select{width:100%;box-sizing:border-box;border:1px solid #cfd6df;border-radius:10px;padding:10px 12px;font-size:14px;background:var(--paper,#fff);color:inherit;font-family:inherit}
.ac-form textarea{min-height:76px;resize:vertical}
.ac-search{display:flex;gap:8px;margin:8px 0}
.ac-search input{flex:1}
.ac-flash{padding:11px 13px;border-radius:10px;background:#eaf3ff;color:#1d4f91;font-size:13px;margin:10px 0}
.ac-alert{display:flex;gap:10px;align-items:flex-start;padding:11px 13px;border-radius:12px;margin:8px 0;font-size:13px;line-height:1.55}
.ac-alert.warn{background:#fff6e5;color:#8a5200}.ac-alert.bad{background:#fdeceb;color:#a3261b}.ac-alert.ok{background:#eaf7ef;color:#16794c}
.ac-links{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
.ac-link{display:block;padding:13px;border:1px solid var(--rule,#e4e8ee);border-radius:14px;text-decoration:none;color:inherit;background:var(--paper2,#fafbfc)}
.ac-link b{display:block;font-size:14px}.ac-link small{display:block;margin-top:3px;font-size:12px;color:var(--ink-soft,#667085);line-height:1.5}
.ac-bars{display:flex;gap:4px;align-items:flex-end;height:44px;margin:8px 0}
.ac-bars i{flex:1;background:#9db7d9;border-radius:3px 3px 0 0;min-height:2px}
.ac-meter{height:9px;border-radius:5px;background:#e9edf2;overflow:hidden;margin:6px 0}
.ac-meter i{display:block;height:100%;background:#4a86c8}
.ac-meter.hot i{background:#e0572b}
.ac-pre{white-space:pre-wrap;word-break:break-all;font:11.5px/1.5 ui-monospace,Menlo,Consolas,monospace;background:#f4f6f9;border-radius:8px;padding:8px 10px;margin:6px 0 0;color:#344054;max-height:150px;overflow:auto}
.ac-back{display:inline-block;margin:6px 0;font-size:13px}
.ac-preview{padding:12px 14px;border-radius:12px;color:#fff;font-size:14px;line-height:1.5}
.ac-statbar{display:grid;grid-template-columns:repeat(4,1fr);background:var(--paper,#fff);border:1px solid var(--rule,#e4e8ee);border-radius:16px;margin:12px 0;overflow:hidden}
.ac-statbar div{padding:13px 6px;text-align:center;border-left:1px solid var(--rule,#edf0f4)}
.ac-statbar div:first-child{border-left:0}
.ac-statbar b{display:block;font-size:22px;line-height:1.1;font-variant-numeric:tabular-nums}
.ac-statbar small{display:block;margin-top:4px;font-size:11px;color:var(--ink-soft,#667085)}
.ac-sec{margin:20px 4px 7px;font-size:12px;font-weight:800;letter-spacing:.06em;color:var(--ink-soft,#667085)}
.ac-list{background:var(--paper,#fff);border:1px solid var(--rule,#e4e8ee);border-radius:16px;overflow:hidden}
.ac-item{display:flex;align-items:center;gap:12px;padding:12px 14px;text-decoration:none;color:inherit;border-top:1px solid var(--rule,#edf0f4)}
.ac-item:first-child{border-top:0}
.ac-item:active{background:rgba(49,94,155,.07)}
.ac-item i{flex:none;width:36px;height:36px;border-radius:10px;display:grid;place-items:center;font-style:normal;font-size:18px;background:#e8f0fb}
.ac-item.g2 i{background:#fff0dc}.ac-item.g3 i{background:#e3f5ec}.ac-item.g4 i{background:#efe9fb}
.ac-item span{flex:1;min-width:0}
.ac-item b{display:block;font-size:14.5px;font-weight:750}
.ac-item small{display:block;margin-top:2px;font-size:12px;line-height:1.45;color:var(--ink-soft,#667085)}
.ac-item em{flex:none;font-style:normal;font-size:20px;color:#a3acb9}
.ac-alerts{display:grid;gap:8px;margin:12px 0}
.ac-alerts .ac-alert{margin:0}
#admin-announcement{margin:calc(env(safe-area-inset-top,0px) + 10px) 14px 0;display:flex;gap:10px;align-items:flex-start;padding:11px 8px 11px 13px;border-radius:14px;background:#eaf1fb;color:#1f3b63;border:1px solid #cddbf0;font-size:13.5px;line-height:1.55;max-width:600px;box-sizing:border-box}
#admin-announcement.warn{background:#fff4de;color:#7a4a05;border-color:#f1dba8}
#admin-announcement svg{flex:none;width:18px;height:18px;margin-top:2px}
#admin-announcement span{flex:1;min-width:0;overflow-wrap:anywhere}

html[data-color-mode=dark] #admin-announcement,html[data-ui-theme=night] #admin-announcement{background:#1d2d47;color:#dbe7fb;border-color:#2c4468}
html[data-color-mode=dark] #admin-announcement.warn,html[data-ui-theme=night] #admin-announcement.warn{background:#3a2d12;color:#f6dfae;border-color:#5b4620}
@media(max-width:650px){.ac-grid{grid-template-columns:repeat(2,1fr)}.ac-links{grid-template-columns:1fr}}
</style>"""

_E = html.escape


def esc(value):
    return _E(str(value if value is not None else ""), quote=True)


# ───────────────────────── 共用小工具 ─────────────────────────

def _query(sql, params=(), many=True):
    """讀取用：失敗回空，不讓後台頁面整個壞掉。"""
    conn = D.db()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = cur.fetchall() if many else cur.fetchone()
        cur.close()
        try:
            conn.rollback()      # 結束唯讀交易
        except Exception:
            pass
        return rows
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"⚠️ 後台查詢失敗：{type(exc).__name__}", flush=True)
        return [] if many else None
    finally:
        D.release(conn)


def _execute(sql, params=()):
    """寫入用：成功回 rowcount，失敗回 None。"""
    conn = D.db()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        n = cur.rowcount
        conn.commit()
        cur.close()
        return n
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"⚠️ 後台寫入失敗：{type(exc).__name__}", flush=True)
        return None
    finally:
        D.release(conn)


_TABLES_READY = False
_TABLES_LOCK = threading.Lock()


def ensure_tables():
    global _TABLES_READY
    if _TABLES_READY:
        return True
    with _TABLES_LOCK:
        if _TABLES_READY:
            return True
        conn = D.db()
        try:
            cur = conn.cursor()
            cur.execute("""CREATE TABLE IF NOT EXISTS admin_audit_log (
                id BIGSERIAL PRIMARY KEY, at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                admin_ref TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '',
                detail JSONB NOT NULL DEFAULT '{}'::jsonb)""")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_admin_audit_log_at ON admin_audit_log (at DESC)")
            # 欄位叫 account_ref，不叫 user_id：刪除帳號會掃每張有 user_id 的表，停用名單不該被封存或清掉。
            cur.execute("""CREATE TABLE IF NOT EXISTS admin_user_blocks (
                account_ref TEXT PRIMARY KEY, reason TEXT NOT NULL DEFAULT '',
                blocked_by TEXT NOT NULL DEFAULT '', blocked_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
            cur.execute("""CREATE TABLE IF NOT EXISTS admin_announcements (
                id BIGSERIAL PRIMARY KEY, message TEXT NOT NULL, level TEXT NOT NULL DEFAULT 'info',
                active BOOLEAN NOT NULL DEFAULT TRUE, created_by TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), ends_at TIMESTAMPTZ)""")
            for table in ("admin_audit_log", "admin_user_blocks", "admin_announcements"):
                cur.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")   # 不讓 Supabase 對外 API 讀到
            conn.commit()
            cur.close()
            _TABLES_READY = True
            return True
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:
                pass
            print(f"⚠️ 後台資料表建立失敗：{type(exc).__name__}", flush=True)
            return False
        finally:
            D.release(conn)


def audit(admin_id, action, target="", detail=None):
    """寫一筆操作紀錄；失敗只記日誌，不影響原本的操作。管理員帳號只存雜湊尾碼以外的部分不外露。"""
    try:
        if not ensure_tables():
            return False
        n = _execute("INSERT INTO admin_audit_log (admin_ref, action, target, detail) VALUES (%s,%s,%s,%s::jsonb)",
                     (str(admin_id)[:80], str(action)[:60], str(target)[:120],
                      json.dumps(detail or {}, ensure_ascii=False, default=str)[:2000]))
        return bool(n)
    except Exception as exc:
        print(f"⚠️ 操作紀錄失敗：{type(exc).__name__}", flush=True)
        return False


def _guard(view):
    """登入 + 管理員；訪客 (先逛逛)、一般使用者、沒登入都進不來。"""
    def wrapper(uid, *args, **kwargs):
        if not uid or not D.is_admin(uid):
            return make_response("Forbidden", 403)
        return view(uid, *args, **kwargs)
    wrapper.__name__ = view.__name__
    return D.login_required(wrapper)


def _csrf_ok():
    return bool(D.csrf_ok())


def _bad_csrf():
    return make_response("安全驗證已過期，請重新整理頁面再試。", 400)


def _page(title, inner, back="/web/admin"):
    body = (CSS + '<div class="ac-wrap"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div>'
            f'<h1>{esc(title)}</h1></div>'
            f'<a class="ac-back" href="{esc(back)}">← 返回</a>{inner}</div>')
    return D.render_page(title, body, "more")


def _ago(value):
    """「3 小時前」；value 是資料庫時間 (含或不含時區)。"""
    dt = _aware(value)
    if not dt:
        return "沒有紀錄"
    secs = max((datetime.now(timezone.utc) - dt).total_seconds(), 0)
    if secs < 90:
        return "剛剛"
    if secs < 3600:
        return f"{int(secs // 60)} 分鐘前"
    if secs < 86400:
        return f"{int(secs // 3600)} 小時前"
    return f"{int(secs // 86400)} 天前"


def _aware(value):
    if not value:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if getattr(value, "tzinfo", None) is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


def _tw(value):
    dt = _aware(value)
    if not dt:
        return "—"
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%m/%d %H:%M")


def _hidden(**fields):
    return D.csrf_input() + "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in fields.items())


# ───────────────────────── 停用名單 (before_request) ─────────────────────────
_BLOCKS = {"at": -1e9, "ids": frozenset()}
_BLOCKS_LOCK = threading.Lock()
_BLOCK_EXEMPT = ("/web/login", "/web/logout", "/web/maintenance", "/web/blocked")


def blocked_ids(force=False):
    if not force and time.monotonic() - _BLOCKS["at"] < BLOCK_TTL:
        return _BLOCKS["ids"]
    with _BLOCKS_LOCK:
        if not force and time.monotonic() - _BLOCKS["at"] < BLOCK_TTL:
            return _BLOCKS["ids"]
        if not ensure_tables():
            return _BLOCKS["ids"]
        rows = _query("SELECT account_ref FROM admin_user_blocks")
        _BLOCKS.update(at=time.monotonic(), ids=frozenset(str(r[0]) for r in rows))
        return _BLOCKS["ids"]


def is_blocked(user_id):
    """給 LINE 機器人與推播用；管理員永遠不算停用。讀取失敗就當沒停用。"""
    try:
        uid = str(user_id or "")
        return bool(uid) and uid in blocked_ids() and not D.is_admin(uid)
    except Exception:
        return False


def _forget_blocks():
    _BLOCKS.update(at=-1e9)


def _enforce_block():
    path = request.path or ""
    if not path.startswith("/web") or path.startswith("/web/admin") or path in _BLOCK_EXEMPT:
        return None
    if not (request.cookies.get("stockbot_token") or request.args.get("t")):
        return None
    uid = D.current_user()
    if not uid or str(uid) not in blocked_ids():
        return None
    if path.startswith("/web/api/") or request.args.get("fragment") == "1" or request.method != "GET":
        return make_response(json.dumps({"blocked": True}, ensure_ascii=False), 403,
                             {"Content-Type": "application/json; charset=utf-8"})
    inner = ('<div class="more-hero"><h1>這個帳號已被停用</h1>'
             '<p>如果你覺得是誤會，請透過 LINE 官方帳號聯絡經營者。</p></div>')
    return make_response(D.render_page("帳號已停用", inner), 403)


# ───────────────────────── 公告橫幅 (after_request) ─────────────────────────
_BANNER = {"at": -1e9, "row": None}


def current_announcement(force=False):
    if not force and time.monotonic() - _BANNER["at"] < BANNER_TTL:
        return _BANNER["row"]
    row = None
    if ensure_tables():
        rows = _query("SELECT id, message, level, ends_at, created_at FROM admin_announcements "
                      "WHERE active AND (ends_at IS NULL OR ends_at > NOW()) ORDER BY id DESC LIMIT 1")
        if rows:
            row = rows[0]
    _BANNER.update(at=time.monotonic(), row=row)
    return row


_BANNER_CSS = ("<style>#admin-announcement{margin:calc(env(safe-area-inset-top,0px) + 10px) 14px 0;display:flex;gap:10px;"
               "align-items:flex-start;padding:11px 8px 11px 13px;border-radius:14px;background:#eaf1fb;color:#1f3b63;"
               "border:1px solid #cddbf0;font-size:13.5px;line-height:1.55;max-width:600px;box-sizing:border-box}"
               "#admin-announcement.warn{background:#fff4de;color:#7a4a05;border-color:#f1dba8}"
               "#admin-announcement svg{flex:none;width:18px;height:18px;margin-top:2px}"
               "#admin-announcement span{flex:1;min-width:0;overflow-wrap:anywhere}"
               "#admin-announcement button{flex:none;border:0!important;background:transparent!important;color:inherit!important;opacity:.55;"
               "font-size:20px;line-height:1;padding:0!important;margin:0!important;width:26px;height:26px!important;min-height:0!important;"
               "min-width:0!important;box-shadow:none!important;display:grid;place-items:center}"
               "html[data-color-mode=dark] #admin-announcement,html[data-ui-theme=night] #admin-announcement{background:#1d2d47;color:#dbe7fb;border-color:#2c4468}"
               "html[data-color-mode=dark] #admin-announcement.warn,html[data-ui-theme=night] #admin-announcement.warn{background:#3a2d12;color:#f6dfae;border-color:#5b4620}</style>")
_MEGAPHONE = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
              'stroke-linejoin="round" aria-hidden="true"><path d="M3 11v2a1 1 0 0 0 1 1h2l5 4V6L6 10H4a1 1 0 0 0-1 1z"/>'
              '<path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>')


def banner_markup(row):
    """一般流動的提示卡 (不蓋住頁首)，往下滑就跟著捲走；按 × 後這則不再出現。"""
    ann_id, message, level = row[0], row[1], row[2]
    key = f"sb_ann_{ann_id}"
    return (_BANNER_CSS + f'<div id="admin-announcement" class="{"warn" if level == "warn" else ""}" role="status">'
            f'{_MEGAPHONE}<span>{esc(message)}</span>'
            f'<button type="button" aria-label="關閉" onclick="try{{localStorage.setItem(\'{key}\',\'1\')}}catch(e){{}}'
            f'document.getElementById(\'admin-announcement\').remove()">×</button></div>'
            f'<script>try{{if(localStorage.getItem(\'{key}\')){{var a=document.getElementById(\'admin-announcement\');'
            f'a&&a.remove()}}}}catch(e){{}}</script>')


_BODY_TAG = re.compile(rb"<body[^>]*>", re.I)


# 舊後台子頁 (功能開關、維護模式、排行榜結算…) 的共用外觀：只在 /web/admin 頁面補一份樣式，不動那些頁面的程式。
ADMIN_SKIN = """<style id="admin-skin">
html body .admin-wrap,html body .maint-admin,html body .user-settings-wrap{max-width:720px!important;margin:0 auto!important}
html body :is(.admin-panel,.maint-form,.maint-status,.more-group,.user-settings-panel){background:var(--paper,#fff)!important;border:1px solid var(--rule,#e4e8ee)!important;border-radius:16px!important;box-shadow:none!important;padding:16px!important;margin:12px 0!important;box-sizing:border-box!important}
html body .maint-status.active{background:#fff3f0!important;border-color:#ffd4cc!important}
html body :is(.admin-panel,.maint-form,.more-group) h3{margin:0 0 10px!important;font-size:16px!important}
html body :is(.admin-panel,.maint-form,.more-group) :is(input[type=checkbox],input[type=radio]){width:20px!important;height:20px!important;min-width:0!important;min-height:0!important;padding:0!important;margin:0 8px 0 0!important;flex:none!important;accent-color:#315E9B;box-shadow:none!important;appearance:auto!important;-webkit-appearance:auto!important;border-radius:4px}
html body :is(.admin-panel,.maint-form,.more-group) input[type=radio]{border-radius:50%!important}
html body :is(.admin-panel,.maint-form,.more-group) label:has(>input[type=checkbox],>input[type=radio]){display:flex!important;align-items:center!important;gap:6px!important;padding:9px 0!important;font-size:14px!important;font-weight:600!important;margin:0!important;width:auto!important}
html body :is(.admin-panel,.maint-form,.user-settings-panel) :is(input:not([type=checkbox]):not([type=radio]):not([type=hidden]),select,textarea){width:100%!important;box-sizing:border-box!important;border:1px solid #cfd6df!important;border-radius:10px!important;padding:10px 12px!important;font-size:14px!important;background:var(--paper,#fff)!important;color:inherit!important;min-height:0!important}
html body :is(.admin-panel,.maint-form) button:not(.ac-btn),html body .flag-btn{border:0!important;border-radius:10px!important;padding:10px 16px!important;font-size:14px!important;font-weight:800!important;background:#315E9B!important;color:#fff!important;min-height:0!important;width:auto!important}
html body .flag-row{display:flex!important;align-items:center!important;justify-content:space-between!important;gap:12px!important;padding:13px 0!important}
html body .flag-row>div{min-width:0!important;flex:1!important}
html body .flag-row form{flex:none!important;margin:0!important}
html body .flag-btn{border-radius:999px!important;padding:8px 14px!important;white-space:nowrap!important}
html body#stockbot-app #stockbot-shell #app-page-content .more-group .more-item{display:flex!important;align-items:center!important;gap:10px!important;padding:12px 0!important;min-height:0!important}
html body#stockbot-app #stockbot-shell #app-page-content .more-group .more-item>span{grid-column:1 / -1!important;flex:1!important;min-width:0!important;overflow-wrap:anywhere!important}
html body#stockbot-app #stockbot-shell #app-page-content .more-group .more-item b{display:block!important;font-size:14px!important}
html body#stockbot-app #stockbot-shell #app-page-content .more-group .more-item small{display:block!important;font-size:12px!important;line-height:1.5!important;color:var(--ink-soft,#667085)!important}
html body pre{white-space:pre-wrap!important;word-break:break-word!important;font:13px/1.8 inherit!important;background:var(--paper,#fff)!important;border:1px solid var(--rule,#e4e8ee)!important;border-radius:16px!important;padding:16px!important;margin:12px 0!important}
html body .admin-grid{display:grid!important;grid-template-columns:repeat(2,1fr)!important;gap:10px!important}
html body .admin-stat{border-radius:16px!important;padding:14px!important}
html body .admin-links{display:grid!important;grid-template-columns:1fr!important;gap:0!important}
html body .admin-link{border:0!important;border-top:1px solid var(--rule,#edf0f4)!important;border-radius:0!important;background:transparent!important;padding:12px 0!important}
</style>"""
_TS = re.compile(rb"(\d{4})-(\d\d)-(\d\d)[ T](\d\d:\d\d):\d\d(?:\.\d+)?\+08:00")


def _inject_banner(response):
    """公告橫幅 (所有網頁)＋舊後台子頁的共用外觀 (只有 /web/admin)。"""
    try:
        path = request.path or ""
        if (request.method != "GET" or response.status_code != 200 or not path.startswith("/web")
                or path.startswith("/web/api/") or path in ("/web/login", "/web/maintenance")
                or request.args.get("fragment") == "1"
                or not (response.mimetype or "").startswith("text/html")
                or response.direct_passthrough or response.headers.get("Content-Encoding")):
            return response
        is_admin_page = path.startswith("/web/admin")
        row = current_announcement()
        if not row and not is_admin_page:
            return response
        data = response.get_data()
        if is_admin_page:
            data = _TS.sub(lambda m: m.group(2) + b"/" + m.group(3) + b" " + m.group(4), data)
            head = data.find(b"</head>")
            skin = ADMIN_SKIN.encode("utf-8")
            data = data[:head] + skin + data[head:] if head >= 0 else skin + data
        if row:
            markup = banner_markup(row).encode("utf-8")
            shell = data.find(b'<div id="stockbot-shell"')
            if shell >= 0:
                data = data[:shell] + markup + data[shell:]
            else:
                match = _BODY_TAG.search(data)
                if match:
                    data = data[:match.end()] + markup + data[match.end():]
        response.set_data(data)
    except Exception as exc:
        print(f"⚠️ 公告橫幅失敗：{type(exc).__name__}", flush=True)
    return response


# ───────────────────────── 請求統計與錯誤紀錄 (只放記憶體) ─────────────────────────
_ERRORS = collections.deque(maxlen=100)
_STATS = {}
_STATS_LOCK = threading.Lock()
_STAT_TOTALS = {"requests": 0, "errors": 0, "slow": 0}


def _record_error(kind, status, ms, message="", trace=""):
    _ERRORS.appendleft({
        "at": time.time(), "kind": kind, "method": request.method, "path": request.path[:120],
        "status": status, "ms": int(ms), "message": str(message)[:300], "trace": str(trace)[-1200:],
    })


def _on_exception(sender, exception, **_extra):
    try:
        import traceback
        tb = "".join(traceback.format_exception(type(exception), exception, exception.__traceback__)[-4:])
        started = getattr(request, "_ac_started", None)
        _record_error("exception", 500, (time.perf_counter() - started) * 1000 if started else 0,
                      f"{type(exception).__name__}: {exception}", tb)
        request._ac_error_logged = True
    except Exception:
        pass


def _before_timer():
    request._ac_started = time.perf_counter()


def _after_stats(response):
    try:
        started = getattr(request, "_ac_started", None)
        if started is None:
            return response
        ms = (time.perf_counter() - started) * 1000
        rule = request.url_rule.rule if request.url_rule else "(找不到網址)"
        with _STATS_LOCK:
            row = _STATS.setdefault(rule, [0, 0.0, 0.0, 0])
            row[0] += 1
            row[1] += ms
            row[2] = max(row[2], ms)
            _STAT_TOTALS["requests"] += 1
            if response.status_code >= 500:
                row[3] += 1
                _STAT_TOTALS["errors"] += 1
            if ms >= SLOW_SECONDS * 1000:
                _STAT_TOTALS["slow"] += 1
        if response.status_code >= 500 and not getattr(request, "_ac_error_logged", False):
            _record_error("5xx", response.status_code, ms)
        elif ms >= SLOW_SECONDS * 1000 and not rule.startswith("/cron"):
            _record_error("slow", response.status_code, ms, "回應很慢")
    except Exception:
        pass
    return response


def recent_error_count(minutes=60):
    cutoff = time.time() - minutes * 60
    return sum(1 for e in list(_ERRORS) if e["at"] >= cutoff and e["kind"] != "slow")


# ───────────────────────── 首頁 (hub) ─────────────────────────

def _user_counts():
    row = _query("""SELECT COUNT(*),
        COUNT(*) FILTER (WHERE last_seen >= CURRENT_DATE),
        COUNT(*) FILTER (WHERE last_seen >= NOW() - INTERVAL '7 days'),
        COUNT(*) FILTER (WHERE last_seen < NOW() - INTERVAL '7 days' OR last_seen IS NULL)
        FROM users""", many=False) or (0, 0, 0, 0)
    return [int(x or 0) for x in row]


def _device_counts():
    push = _query("SELECT COUNT(DISTINCT user_id), COUNT(*) FROM web_push_subscriptions", many=False) or (0, 0)
    return int(push[0] or 0), int(push[1] or 0)


def _job_alerts():
    alerts = []
    rows = _query("SELECT name, running, started_at, finished_at, result FROM job_runs")
    for name, running, started, finished, result in rows:
        if running and started and (datetime.now(timezone.utc) - _aware(started)).total_seconds() > STUCK_MINUTES * 60:
            alerts.append(("warn", f"背景工作「{name}」已執行超過 {STUCK_MINUTES} 分鐘，可能卡住了。"))
        elif result and str(result).startswith("失敗"):
            alerts.append(("bad", f"背景工作「{name}」最近一次失敗：{str(result)[:40]}"))
    return alerts


def hub_html(maintenance_text="正常運作", maintenance_on=False):
    ensure_tables()
    total, today, week, dormant = _user_counts()
    blocked = len(blocked_ids(force=True))
    app_users, devices = _device_counts()
    alerts = []
    if maintenance_on:
        alerts.append(("warn", "維護模式目前開著，一般使用者看不到網站。"))
    ann = current_announcement(force=True)
    if ann:
        alerts.append(("ok", f"公告顯示中：{ann[1][:40]}"))
    alerts += _job_alerts()
    mem = D.memory()
    if mem["limit_mb"] and mem["rss_mb"] / mem["limit_mb"] > 0.8:
        alerts.append(("warn", f"主機記憶體用了 {mem['rss_mb']:.0f} / {mem['limit_mb']:.0f} MB，快滿了。"))
    errs = recent_error_count(60)
    if errs:
        alerts.append(("bad", f"最近 1 小時有 {errs} 筆程式錯誤，看一下「錯誤紀錄」。"))
    alert_html = "".join(f'<div class="ac-alert {k}"><span>{"⚠️" if k != "ok" else "📢"}</span><span>{esc(t)}</span></div>'
                         for k, t in alerts) or '<div class="ac-alert ok"><span>✅</span><span>目前沒有需要處理的警示。</span></div>'

    def link(href, icon, title, sub):
        return f'<a class="ac-item" href="{href}"><i>{icon}</i><span><b>{esc(title)}</b><small>{sub}</small></span><em>›</em></a>'

    groups = [
        ("使用者與溝通", "g1", [
            link("/web/admin/people", "🧑‍🤝‍🧑", "使用者總覽", f"搜尋、活躍度、停用與登出｜停用中 {blocked} 人"),
            link("/web/admin/users", "🔔", "推播與靜音設定", "每位使用者的 LINE 推播設定"),
            link("/web/admin/announcements", "📣", "全站公告", "在每個頁面頂端顯示一則訊息"),
            link("/web/admin/broadcast", "📲", "App 群發推播", f"{app_users} 位使用者、{devices} 台裝置可收"),
            link("/web/admin/notifications", "📢", "LINE 推播中心", "額度、推播與異常提醒"),
            link("/web/admin/leaderboard-settlement", "🏆", "排行榜結算通知", "手動發送月榜／賽季結算 LINE"),
        ]),
        ("開關與維護", "g2", [
            link("/web/admin/features", "🔧", "功能開關", "關掉出問題的功能"),
            link("/web/admin/maintenance", "🚧", "維護模式", esc(maintenance_text)),
            link("/web/admin/taiex-reduction", "📉", "大盤加減碼提醒", "權限、收盤訊號與本人測試"),
            link("/web/admin/deleted-accounts", "🗑️", "已刪除的帳號", "封存中、本人要求時可還原"),
        ]),
        ("主機與排程", "g3", [
            link("/web/admin/server", "🖥️", "主機狀況", "記憶體、資料庫容量與流量、慢的頁面"),
            link("/web/admin/jobs", "⏱️", "排程與背景工作", "最近執行結果、卡住提醒、手動重跑"),
            link("/web/admin/errors", "🚨", "錯誤紀錄", f"最近 1 小時 {errs} 筆"),
            link("/web/admin/system", "📊", "資料更新中心", "資料有沒有更新"),
            link("/web/admin/data-cleanup", "🗄️", "資料清理", "容量、RAM、可清理歷史資料"),
        ]),
        ("紀錄與核對", "g4", [
            link("/web/admin/audit", "📜", "操作紀錄", "誰在什麼時候按了什麼"),
            link("/web/admin/transactions", "📋", "歷史交易", "真正的買進／加碼／賣出"),
            link("/web/admin/history", "🔍", "紀錄異常檢查", "疑似誤新增／撤回"),
            link("/web/admin/exright-correction", "🧾", "歷史除權息補正", "核對配股事件、修正股數與成本"),
            link("/web/admin/market-calendar", "📅", "台股行事曆", "開市、休市與今日交易狀態"),
            link("/web/admin/international-calendar", "🌎", "國際行事曆", "CPI、非農、PCE、GDP、FOMC"),
            link("/web/admin/revenue-debug?code=2308", "🧪", "營收資料診斷", "追查累計 YoY 到底斷在哪一層"),
        ]),
    ]
    sections = "".join(f'<div class="ac-sec">{title}</div><div class="ac-list">'
                       + "".join(item.replace('class="ac-item"', f'class="ac-item {tone}"') for item in items) + '</div>'
                       for title, tone, items in groups)
    stats = (f'<div class="ac-statbar"><div><b>{total}</b><small>使用者</small></div>'
             f'<div><b>{today}</b><small>今日活躍</small></div>'
             f'<div><b>{week}</b><small>7 天內</small></div>'
             f'<div><b>{dormant}</b><small>沉睡</small></div></div>')
    return (CSS + '<div class="ac-wrap"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div>'
            '<h1>管理員後台</h1><p>使用者、公告、排程、主機與紀錄都從這裡管理。這裡不會顯示任何人的持股明細。</p></div>'
            + stats + f'<div class="ac-alerts">{alert_html}</div>' + sections + '</div>')


# ───────────────────────── 使用者總覽 ─────────────────────────
_FILTERS = [("all", "全部"), ("today", "今日活躍"), ("week", "7 天內"), ("dormant", "沉睡"), ("blocked", "已停用")]


def _like(text):
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _people_page(uid):
    ensure_tables()
    flt = request.args.get("f", "all")
    flt = flt if flt in dict(_FILTERS) else "all"
    q = (request.args.get("q") or "").strip()[:40]
    try:
        page = max(int(request.args.get("p", "1")), 1)
    except ValueError:
        page = 1
    where, params = [], []
    if flt == "today":
        where.append("u.last_seen >= CURRENT_DATE")
    elif flt == "week":
        where.append("u.last_seen >= NOW() - INTERVAL '7 days'")
    elif flt == "dormant":
        where.append("(u.last_seen < NOW() - INTERVAL '7 days' OR u.last_seen IS NULL)")
    elif flt == "blocked":
        where.append("b.account_ref IS NOT NULL")
    if q:
        where.append("(u.display_name ILIKE %s OR u.user_id = %s)")
        params += [_like(q), q]
    rows = _query(f"""SELECT u.user_id, COALESCE(u.display_name,'(未知)'), u.last_seen, COALESCE(u.last_feature,''),
            COALESCE(u.activity_count,0), (b.account_ref IS NOT NULL)
        FROM users u LEFT JOIN admin_user_blocks b ON b.account_ref = u.user_id
        {('WHERE ' + ' AND '.join(where)) if where else ''}
        ORDER BY u.last_seen DESC NULLS LAST, u.user_id LIMIT %s OFFSET %s""",
                  tuple(params) + (PAGE_SIZE + 1, (page - 1) * PAGE_SIZE))
    more = len(rows) > PAGE_SIZE
    rows = rows[:PAGE_SIZE]
    ids = [r[0] for r in rows]
    sessions = dict(_query("SELECT user_id, COUNT(*) FROM web_sessions WHERE user_id = ANY(%s) AND expires_at > NOW() GROUP BY 1", (ids,))) if ids else {}
    pushes = dict(_query("SELECT user_id, COUNT(*) FROM web_push_subscriptions WHERE user_id = ANY(%s) GROUP BY 1", (ids,))) if ids else {}
    total, today, week, dormant = _user_counts()
    app_users, devices = _device_counts()
    tabs = "".join(f'<a class="{"on" if k == flt else ""}" href="/web/admin/people?f={k}{"&q=" + quote(q) if q else ""}">{label}</a>'
                   for k, label in _FILTERS)
    items = ""
    for user_id, name, last_seen, feature, count, is_blocked in rows:
        pill = ('<span class="ac-pill ac-bad">已停用</span>' if is_blocked else
                '<span class="ac-pill ac-ok">今日</span>' if (_aware(last_seen) and (datetime.now(timezone.utc) - _aware(last_seen)).days < 1) else
                '<span class="ac-pill ac-off">沒來</span>' if not last_seen or (datetime.now(timezone.utc) - _aware(last_seen)).days >= 7 else
                '<span class="ac-pill ac-warn">近期</span>')
        flag = " 🛡️" if D.is_admin(user_id) else ""
        items += (f'<a class="ac-row" style="text-decoration:none;color:inherit" href="/web/admin/person?u={quote(str(user_id), safe="")}">'
                  f'<div><b>{esc(name)}{flag}</b><small>最近使用 {esc(_ago(last_seen))}｜{esc(D.feature_label(feature) if feature else "—")}｜'
                  f'{int(sessions.get(user_id, 0))} 個登入、{int(pushes.get(user_id, 0))} 台 App 通知裝置</small></div>{pill}</a>')
    items = items or '<div class="ac-note">沒有符合的使用者。</div>'
    pager = ""
    base = f'/web/admin/people?f={flt}' + (f'&q={quote(q)}' if q else "")
    if page > 1:
        pager += f'<a class="ac-btn gray sm" href="{base}&p={page - 1}">上一頁</a> '
    if more:
        pager += f'<a class="ac-btn gray sm" href="{base}&p={page + 1}">下一頁</a>'
    inner = (f'<div class="ac-statbar"><div><b>{total}</b><small>使用者</small></div>'
             f'<div><b>{today}</b><small>今日活躍</small></div>'
             f'<div><b>{week}</b><small>7 天內</small></div>'
             f'<div><b>{app_users}</b><small>App 通知</small></div></div>'
             f'<form class="ac-search ac-form" method="get" action="/web/admin/people"><input type="hidden" name="f" value="{esc(flt)}">'
             f'<input type="search" name="q" value="{esc(q)}" placeholder="搜尋名稱或帳號代號"><button class="ac-btn" type="submit">搜尋</button></form>'
             f'<div class="ac-tabs">{tabs}</div><div class="ac-card">{items}</div><div>{pager}</div>'
             '<p class="ac-note">🛡️ 是管理員。名單只顯示最近使用與裝置數量；為了保護隱私，這裡不會顯示持股、成本或交易明細。每頁 30 人。</p>')
    return _page("使用者總覽", inner)


def _load_person(target):
    rows = _query("""SELECT u.user_id, COALESCE(u.display_name,'(未知)'), u.last_seen, COALESCE(u.last_feature,''),
            COALESCE(u.activity_count,0), b.reason, b.blocked_at, b.blocked_by
        FROM users u LEFT JOIN admin_user_blocks b ON b.account_ref = u.user_id WHERE u.user_id = %s""", (target,))
    return rows[0] if rows else None


def _person_page(uid):
    ensure_tables()
    target = (request.args.get("u") or "").strip()
    person = _load_person(target) if target else None
    if not person:
        return _page("使用者", '<div class="ac-card">找不到這位使用者。</div>', "/web/admin/people")
    _id, name, last_seen, feature, count, reason, blocked_at, blocked_by = person
    flash = esc(request.args.get("msg") or "")
    sessions = _query("SELECT COUNT(*), MAX(created_at) FROM web_sessions WHERE user_id=%s AND expires_at > NOW()", (target,), many=False) or (0, None)
    devices = _query("SELECT device, created_at, last_success_at FROM web_push_subscriptions WHERE user_id=%s ORDER BY created_at DESC LIMIT 8", (target,))
    top = _query("SELECT feature, COUNT(*) FROM activity_log WHERE user_id=%s AND occurred_at > NOW() - INTERVAL '30 days' GROUP BY 1 ORDER BY 2 DESC LIMIT 8", (target,))
    days = dict(_query("SELECT (occurred_at AT TIME ZONE 'UTC')::date, COUNT(*) FROM activity_log WHERE user_id=%s AND occurred_at > NOW() - INTERVAL '14 days' GROUP BY 1", (target,)))
    first = _query("SELECT MIN(occurred_at) FROM activity_log WHERE user_id=%s", (target,), many=False)
    today = datetime.now(timezone.utc).date()
    series = [int(days.get(today - timedelta(days=13 - i), 0)) for i in range(14)]
    peak = max(series) or 1
    bars = "".join(f'<i title="{series[i]}" style="height:{max(4, int(series[i] / peak * 100))}%"></i>' for i in range(14))
    feats = "".join(f'<div class="ac-row"><div><b>{esc(D.feature_label(f))}</b></div><span>{int(n)} 次</span></div>' for f, n in top) or '<div class="ac-note">30 天內沒有紀錄。</div>'
    devs = "".join(f'<div class="ac-row"><div><b>{esc(d or "未命名裝置")}</b><small>加入 {esc(_tw(c))}｜最近收到 {esc(_ago(s)) if s else "還沒收過"}</small></div></div>' for d, c, s in devices) or '<div class="ac-note">沒有開 App 通知的裝置。</div>'
    is_admin_target = D.is_admin(target)
    status = ('<span class="ac-pill ac-bad">已停用</span>' if reason is not None else '<span class="ac-pill ac-ok">正常</span>')
    block_note = (f'<div class="ac-alert bad"><span>⛔</span><span>{esc(_tw(blocked_at))} 被停用，原因：{esc(reason or "未填")}</span></div>' if reason is not None else "")
    if is_admin_target:
        actions = '<div class="ac-note">管理員帳號不能在這裡停用或登出。</div>'
    else:
        t = quote(target, safe="")
        def form(op, label, cls=""):
            return (f'<form method="post" action="/web/admin/person" style="display:inline">{_hidden(u=target, op=op, step="ask")}'
                    f'<button class="ac-btn {cls}" type="submit">{label}</button></form> ')
        actions = (form("unblock", "恢復這個帳號") if reason is not None else form("block", "停用帳號", "red")) + form("logout", "強制登出所有裝置", "gray")
    inner = (f'<div class="ac-card"><h3>{esc(name)} {status}</h3>{block_note}'
             f'<div class="ac-note">最近使用 {esc(_ago(last_seen))}（{esc(_tw(last_seen))}）｜最近功能 {esc(D.feature_label(feature) if feature else "—")}｜'
             f'累計操作 {int(count)} 次｜第一次使用 {esc(_tw(first[0])) if first and first[0] else "—"}</div>'
             f'<div class="ac-note">登入中的裝置 {int(sessions[0])} 個｜帳號代號 …{esc(str(target)[-5:])}</div></div>'
             + (f'<div class="ac-flash">{flash}</div>' if flash else "") +
             f'<div class="ac-card"><h3>管理動作</h3>{actions}'
             '<p class="ac-note">停用＝立刻登出並擋住網頁和 LINE 機器人（只回一句已停用），也不再推播，資料原封不動，之後可恢復。強制登出＝清掉所有裝置的登入，本人重新從 LINE 登入即可。每個動作都會先請你確認並寫進操作紀錄。</p></div>'
             f'<div class="ac-card"><h3>近 14 天活躍</h3><div class="ac-bars">{bars}</div></div>'
             f'<div class="ac-card"><h3>最常用的功能（30 天）</h3>{feats}</div>'
             f'<div class="ac-card"><h3>App 通知裝置</h3>{devs}</div>'
             '<p class="ac-note">為了保護隱私，這裡不會顯示持股、成本或交易明細。</p>')
    return _page(f"使用者：{name}", inner, "/web/admin/people")


_OPS = {
    "block": ("停用帳號", "這個人會立刻被登出，網頁打不開，LINE 機器人只回「已停用」，也不再收到任何推播，直到你恢復為止。資料不會刪除。", True),
    "unblock": ("恢復帳號", "這個人可以重新登入使用。", False),
    "logout": ("強制登出所有裝置", "這個人所有裝置的登入都會失效，需要重新從 LINE 登入。資料不受影響。", False),
}


def _drop_sessions(target):
    n = _execute("DELETE FROM web_sessions WHERE user_id=%s", (target,))
    D.forget_sessions(target)
    return n


def _person_action(uid):
    if not _csrf_ok():
        return _bad_csrf()
    ensure_tables()
    target = (request.form.get("u") or "").strip()
    op = request.form.get("op") or ""
    step = request.form.get("step") or "ask"
    person = _load_person(target) if target else None
    if not person or op not in _OPS:
        return make_response("找不到這位使用者或動作。", 400)
    if D.is_admin(target) or str(target) == str(uid):
        return make_response("管理員帳號不能在這裡停用或登出。", 400)
    title, effect, needs_reason = _OPS[op]
    name = person[1]
    if step != "do":
        reason_box = ('<label>原因（會記在操作紀錄，本人看不到）</label><input type="text" name="reason" maxlength="120" placeholder="例如：重複測試帳號">'
                      if needs_reason else "")
        inner = (f'<div class="ac-card ac-form"><h3>確認：{esc(title)}</h3><p>對象：<b>{esc(name)}</b>（帳號代號 …{esc(str(target)[-5:])}）</p>'
                 f'<p class="ac-note">{esc(effect)}</p><form method="post" action="/web/admin/person">'
                 f'{_hidden(u=target, op=op, step="do")}{reason_box}'
                 f'<div style="margin-top:14px"><button class="ac-btn red" type="submit">確認{esc(title)}</button> '
                 f'<a class="ac-btn gray" href="/web/admin/person?u={quote(target, safe="")}">取消</a></div></form></div>')
        return _page("確認動作", inner, f"/web/admin/person?u={quote(target, safe='')}")
    if op == "block":
        reason = (request.form.get("reason") or "").strip()[:120]
        _execute("INSERT INTO admin_user_blocks (account_ref, reason, blocked_by) VALUES (%s,%s,%s) "
                 "ON CONFLICT (account_ref) DO UPDATE SET reason=EXCLUDED.reason, blocked_by=EXCLUDED.blocked_by, blocked_at=NOW()",
                 (target, reason, str(uid)))
        _forget_blocks()
        _drop_sessions(target)
        audit(uid, "user.block", target, {"name": name, "reason": reason})
        msg = "已停用並登出。"
    elif op == "unblock":
        _execute("DELETE FROM admin_user_blocks WHERE account_ref=%s", (target,))
        _forget_blocks()
        audit(uid, "user.unblock", target, {"name": name})
        msg = "已恢復。"
    else:
        n = _drop_sessions(target)
        audit(uid, "user.logout_all", target, {"name": name, "sessions": n})
        msg = f"已登出 {int(n or 0)} 個登入。"
    return redirect(f"/web/admin/person?u={quote(target, safe='')}&msg={quote(msg)}")


# ───────────────────────── 公告 ─────────────────────────

def _announcements_page(uid):
    ensure_tables()
    if request.method == "POST":
        if not _csrf_ok():
            return _bad_csrf()
        op = request.form.get("op") or ""
        if op == "off":
            n = _execute("UPDATE admin_announcements SET active=FALSE WHERE active")
            _BANNER.update(at=-1e9)
            audit(uid, "announcement.off", "", {"rows": n})
            return redirect("/web/admin/announcements?msg=" + quote("公告已關閉。"))
        message = (request.form.get("message") or "").strip()[:120]
        level = request.form.get("level") if request.form.get("level") in LEVELS else "info"
        hours = request.form.get("hours") if request.form.get("hours") in dict(DURATIONS) else "0"
        if not message:
            return make_response("公告內容不能空白。", 400)
        if request.form.get("step") != "do":
            inner = (f'<div class="ac-card ac-form"><h3>確認發布公告</h3>'
                     f'<p class="ac-note">發布後，所有使用者打開任何頁面，頂端都會看到這則訊息（可自己按 × 關掉）。</p>'
                     f'{banner_preview(message, level)}'
                     f'<p class="ac-note">類型：{esc(LEVELS[level])}｜顯示：{esc(dict(DURATIONS)[hours])}</p>'
                     f'<form method="post" action="/web/admin/announcements">{_hidden(op="publish", step="do", message=message, level=level, hours=hours)}'
                     '<button class="ac-btn red" type="submit">確認發布給所有人</button> <a class="ac-btn gray" href="/web/admin/announcements">取消</a></form></div>')
            return _page("確認公告", inner, "/web/admin/announcements")
        ends = None if hours == "0" else datetime.now(timezone.utc) + timedelta(hours=int(hours))
        _execute("UPDATE admin_announcements SET active=FALSE WHERE active")
        _execute("INSERT INTO admin_announcements (message, level, created_by, ends_at) VALUES (%s,%s,%s,%s)",
                 (message, level, str(uid), ends))
        _BANNER.update(at=-1e9)
        audit(uid, "announcement.publish", "", {"message": message, "level": level, "hours": hours})
        return redirect("/web/admin/announcements?msg=" + quote("公告已發布。"))
    row = current_announcement(force=True)
    history = _query("SELECT message, level, created_at, ends_at, active FROM admin_announcements ORDER BY id DESC LIMIT 8")
    flash = esc(request.args.get("msg") or "")
    if row:
        ends = _tw(row[3]) if row[3] else "手動關閉前一直顯示"
        now_block = (f'<div class="ac-card"><h3>目前顯示中</h3>{banner_preview(row[1], row[2])}'
                     f'<p class="ac-note">發布於 {esc(_tw(row[4]))}｜顯示到 {esc(ends)}</p>'
                     f'<form method="post" action="/web/admin/announcements">{_hidden(op="off")}<button class="ac-btn gray" type="submit">關閉這則公告</button></form></div>')
    else:
        now_block = '<div class="ac-card"><h3>目前顯示中</h3><div class="ac-note">沒有公告。</div></div>'
    hist = "".join(f'<div class="ac-row"><div><b>{esc(m)}</b><small>{esc(LEVELS.get(l, l))}｜{esc(_tw(c))}</small></div>'
                   f'<span class="ac-pill {"ac-ok" if a and (e is None or _aware(e) > datetime.now(timezone.utc)) else "ac-off"}">{"顯示中" if a and (e is None or _aware(e) > datetime.now(timezone.utc)) else "已結束"}</span></div>'
                   for m, l, c, e, a in history) or '<div class="ac-note">還沒有發過公告。</div>'
    opts = "".join(f'<option value="{k}">{esc(v)}</option>' for k, v in DURATIONS)
    lv = "".join(f'<option value="{k}">{esc(v)}</option>' for k, v in LEVELS.items())
    inner = ((f'<div class="ac-flash">{flash}</div>' if flash else "") + now_block +
             '<div class="ac-card ac-form"><h3>發一則新公告</h3><form method="post" action="/web/admin/announcements">'
             f'{_hidden(op="publish", step="ask")}<label>內容（最多 120 字）</label><textarea name="message" maxlength="120" required placeholder="例如：今晚 22:00 會短暫維護，約 10 分鐘。"></textarea>'
             f'<label>類型</label><select name="level">{lv}</select><label>顯示多久</label><select name="hours">{opts}</select>'
             '<div style="margin-top:14px"><button class="ac-btn" type="submit">預覽並發布</button></div></form>'
             '<p class="ac-note">同一時間只會顯示一則，新的會取代舊的。發布前會先給你確認。</p></div>'
             f'<div class="ac-card"><h3>最近的公告</h3>{hist}</div>')
    return _page("全站公告", inner)


def banner_preview(message, level):
    """公告長什麼樣子的預覽 (和真的橫幅同色，不用 id，才不會跟頁面上真的那一則打架)。"""
    bg, fg, line = ("#fff4de", "#7a4a05", "#f1dba8") if level == "warn" else ("#eaf1fb", "#1f3b63", "#cddbf0")
    return (f'<div style="display:flex;gap:10px;align-items:flex-start;padding:11px 13px;border-radius:14px;'
            f'background:{bg};color:{fg};border:1px solid {line};font-size:13.5px;line-height:1.55">'
            f'<span style="width:18px;flex:none">{_MEGAPHONE}</span><span>{esc(message)}</span></div>')


# ───────────────────────── 排程與背景工作 ─────────────────────────

def _jobs_page(uid):
    flash = esc(request.args.get("msg") or "")
    rows = _query("SELECT name, running, started_at, finished_at, seconds, result, progress_stage, progress_index, progress_total "
                  "FROM job_runs ORDER BY COALESCE(started_at, finished_at) DESC NULLS LAST LIMIT 60")
    items = ""
    now = datetime.now(timezone.utc)
    for name, running, started, finished, seconds, result, stage, idx, total in rows:
        if running:
            age = (now - _aware(started)).total_seconds() / 60 if started else 0
            if age > STUCK_MINUTES:
                pill, text = "ac-bad", f"疑似卡住（已跑 {int(age)} 分鐘）"
            else:
                prog = f"{stage or ''} {idx or 0}" + (f"/{total}" if total else "")
                pill, text = "ac-warn", f"執行中 {prog.strip()}"
        elif result and str(result).startswith("失敗"):
            pill, text = "ac-bad", "失敗：" + str(result)[3:60]
        elif finished:
            pill, text = "ac-ok", "完成"
        else:
            pill, text = "ac-off", "沒有紀錄"
        detail = f"最近完成 {_tw(finished)}（{_ago(finished)}）" if finished else "尚未完成過"
        if seconds:
            detail += f"｜耗時 {float(seconds):.0f} 秒"
        action = ""
        if name in D.job_actions:
            action = (f'<form method="post" action="/web/admin/jobs">{_hidden(job=name, step="ask")}'
                      '<button class="ac-btn gray sm" type="submit">手動重跑</button></form>')
        items += (f'<div class="ac-row"><div><b>{esc(name)}</b><small>{esc(detail)}</small></div>'
                  f'<div style="text-align:right"><span class="ac-pill {pill}">{esc(text)}</span><div style="margin-top:6px">{action}</div></div></div>')
    items = items or '<div class="ac-note">還沒有背景工作紀錄。</div>'
    inner = ((f'<div class="ac-flash">{flash}</div>' if flash else "") +
             f'<div class="ac-card"><h3>背景工作</h3>{items}</div>'
             '<p class="ac-note">這裡列的是伺服器自己記下的背景工作。盤中即時、選股更新等排程是 GitHub Actions 按時打過來的，沒有進這張表；'
             '手動重跑只開放對主機負擔小的工作，而且記憶體不夠時會拒絕。</p>')
    return _page("排程與背景工作", inner)


def _jobs_action(uid):
    if not _csrf_ok():
        return _bad_csrf()
    name = request.form.get("job") or ""
    if name not in D.job_actions:
        return make_response("這個工作不能手動重跑。", 400)
    if request.form.get("step") != "do":
        inner = (f'<div class="ac-card ac-form"><h3>確認重跑：{esc(name)}</h3>'
                 '<p class="ac-note">會立刻在伺服器背景再跑一次，約需數十秒到數分鐘，期間主機會比較忙。</p>'
                 f'<form method="post" action="/web/admin/jobs">{_hidden(job=name, step="do")}'
                 '<button class="ac-btn red" type="submit">確認重跑</button> <a class="ac-btn gray" href="/web/admin/jobs">取消</a></form></div>')
        return _page("確認重跑", inner, "/web/admin/jobs")
    ok, why = D.memory_ok(name)
    if not ok:
        audit(uid, "job.rerun_refused", name, {"why": why})
        return redirect("/web/admin/jobs?msg=" + quote("記憶體不夠，這次沒有重跑：" + str(why)))
    try:
        D.job_actions[name]()
    except Exception as exc:
        audit(uid, "job.rerun_failed", name, {"error": type(exc).__name__})
        return redirect("/web/admin/jobs?msg=" + quote("啟動失敗：" + type(exc).__name__))
    audit(uid, "job.rerun", name)
    return redirect("/web/admin/jobs?msg=" + quote("已開始重跑，過一會兒重新整理看結果。"))


# ───────────────────────── 主機狀況 ─────────────────────────

def memory_info():
    """行程與容器的記憶體 (MB)；讀不到的欄位回 0。"""
    out = {"rss_mb": 0.0, "container_mb": 0.0, "limit_mb": 0.0}
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    out["rss_mb"] = int(line.split()[1]) / 1024
                    break
    except Exception:
        pass
    for path, key in (("/sys/fs/cgroup/memory.current", "container_mb"),
                      ("/sys/fs/cgroup/memory/memory.usage_in_bytes", "container_mb")):
        try:
            with open(path, encoding="utf-8") as fh:
                out[key] = int(fh.read().strip()) / 1048576
                break
        except Exception:
            continue
    return out


def _meter(value, limit, label):
    pct = min(value / limit * 100, 100) if limit else 0
    return (f'<div class="ac-row"><div style="flex:1"><b>{esc(label)}</b><small>{value:.0f} / {limit:.0f} MB（{pct:.0f}%）</small>'
            f'<div class="ac-meter {"hot" if pct > 80 else ""}"><i style="width:{pct:.0f}%"></i></div></div></div>')


def _server_page(uid):
    mem = D.memory()
    limit = mem["limit_mb"] or 512
    up = int(time.time() - _BOOT)
    uptime = f"{up // 86400} 天 {up % 86400 // 3600} 小時 {up % 3600 // 60} 分" if up >= 86400 else f"{up // 3600} 小時 {up % 3600 // 60} 分"
    size = _query("SELECT pg_database_size(current_database())", many=False)
    big = _query("""SELECT c.relname, pg_total_relation_size(c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE c.relkind='r' AND n.nspname='public' ORDER BY 2 DESC LIMIT 8""")
    db_html = _meter((size[0] if size else 0) / 1048576, D.db_limit_mb, "資料庫容量")
    tables = "".join(f'<div class="ac-row"><div><b>{esc(n)}</b></div><span>{s / 1048576:.1f} MB</span></div>' for n, s in big)
    dl_total, dl_parts = D.db_download()
    dl = "".join(f'<div class="ac-row"><div><b>{esc(n)}</b></div><span>{s / 1e6:.2f} MB／{c} 次</span></div>'
                 for n, (c, s) in sorted(dl_parts.items(), key=lambda kv: -kv[1][1])[:8]) or '<div class="ac-note">這個統計窗口還沒有大查詢。</div>'
    with _STATS_LOCK:
        stats = sorted(_STATS.items(), key=lambda kv: -kv[1][2])[:8]
        totals = dict(_STAT_TOTALS)
    slow = "".join(f'<div class="ac-row"><div><b>{esc(r)}</b><small>{c} 次｜平均 {t / c:.0f} ms｜錯誤 {e} 次</small></div><span>最慢 {m / 1000:.1f} 秒</span></div>'
                   for r, (c, t, m, e) in stats) or '<div class="ac-note">開機後還沒有請求。</div>'
    inner = (f'<div class="ac-card"><h3>主機</h3><div class="ac-note">已開機 {esc(uptime)}｜執行緒 {threading.active_count()}｜開機後請求 {totals["requests"]} 次、'
             f'錯誤 {totals["errors"]} 次、超過 {SLOW_SECONDS:.0f} 秒 {totals["slow"]} 次</div>'
             f'{_meter(mem["rss_mb"], limit, "網頁程序記憶體")}'
             + (_meter(mem["container_mb"], limit, "整台容器記憶體（含快取）") if mem["container_mb"] else "") + '</div>'
             f'<div class="ac-card"><h3>資料庫</h3>{db_html}{tables}'
             '<p class="ac-note">免費方案資料庫容量上限約 500 MB。</p></div>'
             f'<div class="ac-card"><h3>資料庫下載量（流出流量）</h3><div class="ac-note">開機後累計 {dl_total / 1e6:.1f} MB（每月上限 5 GB）。下面是目前統計窗口內最大的來源。</div>{dl}</div>'
             f'<div class="ac-card"><h3>最慢的頁面（開機後）</h3>{slow}</div>'
             '<p class="ac-note">請求統計和錯誤紀錄只放在記憶體，重新開機或部署後會歸零。</p>')
    return _page("主機狀況", inner)


# ───────────────────────── 錯誤紀錄 ─────────────────────────

def _errors_page(uid):
    if request.method == "POST":
        if not _csrf_ok():
            return _bad_csrf()
        n = len(_ERRORS)
        _ERRORS.clear()
        audit(uid, "errors.clear", "", {"rows": n})
        return redirect("/web/admin/errors")
    kind = request.args.get("k", "all")
    entries = [e for e in list(_ERRORS) if kind == "all" or e["kind"] == kind]
    tabs = "".join(f'<a class="{"on" if k == kind else ""}" href="/web/admin/errors?k={k}">{l}</a>'
                   for k, l in (("all", "全部"), ("exception", "程式錯誤"), ("5xx", "500 回應"), ("slow", "很慢")))
    names = {"exception": ("ac-bad", "程式錯誤"), "5xx": ("ac-bad", "500 回應"), "slow": ("ac-warn", "很慢")}
    items = ""
    for e in entries[:60]:
        cls, label = names.get(e["kind"], ("ac-off", e["kind"]))
        trace = f'<div class="ac-pre">{esc(e["trace"])}</div>' if e["trace"] else ""
        items += (f'<div class="ac-row" style="display:block"><div style="display:flex;justify-content:space-between;gap:10px">'
                  f'<b>{esc(e["method"])} {esc(e["path"])}</b><span class="ac-pill {cls}">{label}</span></div>'
                  f'<small>{esc(_tw(datetime.fromtimestamp(e["at"], timezone.utc)))}｜狀態 {e["status"]}｜{e["ms"]} ms｜{esc(e["message"])}</small>{trace}</div>')
    items = items or '<div class="ac-note">開機後沒有紀錄，很好。</div>'
    inner = (f'<div class="ac-tabs">{tabs}</div><div class="ac-card">{items}</div>'
             f'<form method="post" action="/web/admin/errors">{D.csrf_input()}<button class="ac-btn gray" type="submit">清空紀錄</button></form>'
             '<p class="ac-note">只留最近 100 筆、放在記憶體，部署或重開機後會清空。紀錄不含任何人的帳號代號或持股。</p>')
    return _page("錯誤紀錄", inner)


# ───────────────────────── 群發 App 推播 ─────────────────────────

def _clean_url(value):
    value = (value or "").strip()
    if not value:
        return "/web/notifications"
    if not value.startswith("/web/") or "//" in value or "\\" in value or ":" in value[:12] or len(value) > 200:
        return None
    return value


def _audience_ids(mode, uid):
    if mode == "me":
        return [str(uid)]
    rows = _query("SELECT DISTINCT user_id FROM web_push_subscriptions LIMIT %s", (BROADCAST_MAX_USERS + 1,))
    blocked = blocked_ids(force=True)
    return [str(r[0]) for r in rows if str(r[0]) not in blocked]


def _last_broadcast_minutes():
    row = _query("SELECT EXTRACT(EPOCH FROM (NOW() - MAX(at)))/60 FROM admin_audit_log WHERE action='broadcast.send'", many=False)
    return float(row[0]) if row and row[0] is not None else None


def _run_broadcast(uid, ids, title, body, url):
    sent_users, sent_devices = 0, 0
    for target in ids:
        try:
            n = D.push(target, title, body, url, "admin-broadcast")
        except Exception as exc:
            print(f"⚠️ 群發推播失敗：{type(exc).__name__}", flush=True)
            continue
        if n:
            sent_users += 1
            sent_devices += int(n)
        time.sleep(0.05)
    audit(uid, "broadcast.done", "", {"users": len(ids), "reached_users": sent_users, "devices": sent_devices})


def _broadcast_page(uid):
    ensure_tables()
    flash = esc(request.args.get("msg") or "")
    if request.method == "POST":
        if not _csrf_ok():
            return _bad_csrf()
        title = (request.form.get("title") or "").strip()[:30]
        body = (request.form.get("body") or "").strip()[:120]
        mode = "me" if request.form.get("mode") == "me" else "all"
        url = _clean_url(request.form.get("url"))
        if not title or not body or url is None:
            return make_response("標題、內容不能空白，連結只能是本站 /web/ 開頭的路徑。", 400)
        ids = _audience_ids(mode, uid)
        if mode == "all" and len(ids) > BROADCAST_MAX_USERS:
            return make_response(f"收件人超過 {BROADCAST_MAX_USERS} 人，請改用分批方式。", 400)
        if request.form.get("step") != "do":
            wait = _last_broadcast_minutes() if mode == "all" else None
            cooldown = ""
            if wait is not None and wait < BROADCAST_COOLDOWN_MINUTES:
                cooldown = (f'<div class="ac-alert warn"><span>⏳</span><span>上一次群發才過 {int(wait)} 分鐘，'
                            f'為了不打擾使用者，{BROADCAST_COOLDOWN_MINUTES} 分鐘內不能再群發。可以先「只發給我」測試。</span></div>')
            who = "只發給你自己的裝置" if mode == "me" else f"所有開了 App 通知的使用者：共 {len(ids)} 人"
            go = ('' if cooldown else f'<form method="post" action="/web/admin/broadcast" style="display:inline">'
                  f'{_hidden(title=title, body=body, url=url, mode=mode, step="do")}<button class="ac-btn red" type="submit">確認發送</button></form> ')
            inner = (f'<div class="ac-card"><h3>確認發送</h3>{cooldown}<div class="ac-preview" style="background:#315E9B"><b>{esc(title)}</b><br>{esc(body)}</div>'
                     f'<p class="ac-note">收件人：{esc(who)}<br>點開後前往：{esc(url)}<br>推播送出就收不回來。</p>{go}'
                     '<a class="ac-btn gray" href="/web/admin/broadcast">取消</a></div>')
            return _page("確認群發推播", inner, "/web/admin/broadcast")
        if mode == "all":
            wait = _last_broadcast_minutes()
            if wait is not None and wait < BROADCAST_COOLDOWN_MINUTES:
                return make_response("太快了，請稍後再發。", 429)
        audit(uid, "broadcast.send" if mode == "all" else "broadcast.test", mode, {"title": title, "body": body, "url": url, "recipients": len(ids)})
        threading.Thread(target=_run_broadcast, args=(uid, ids, title, body, url), daemon=True).start()
        return redirect("/web/admin/broadcast?msg=" + quote(f"已開始發送給 {len(ids)} 人，結果會寫進操作紀錄。"))
    app_users, devices = _device_counts()
    inner = ((f'<div class="ac-flash">{flash}</div>' if flash else "") +
             f'<div class="ac-card ac-form"><h3>寫一則推播</h3><div class="ac-note">目前 {app_users} 位使用者、{devices} 台裝置開了 App 通知（已停用的帳號不會收到）。</div>'
             '<form method="post" action="/web/admin/broadcast"><input type="hidden" name="step" value="ask">' + D.csrf_input() +
             '<label>標題（30 字內）</label><input type="text" name="title" maxlength="30" required>'
             '<label>內容（120 字內）</label><textarea name="body" maxlength="120" required></textarea>'
             '<label>點開後前往（本站路徑，可留空）</label><input type="text" name="url" placeholder="/web/notifications">'
             '<label>發給誰</label><select name="mode"><option value="me">只發給我（測試）</option><option value="all">所有開了 App 通知的使用者</option></select>'
             '<div style="margin-top:14px"><button class="ac-btn" type="submit">預覽</button></div></form>'
             f'<p class="ac-note">群發有 {BROADCAST_COOLDOWN_MINUTES} 分鐘冷卻，且每次都會先請你確認。這只走 App 通知，不佔 LINE 額度。</p></div>')
    return _page("App 群發推播", inner)


# ───────────────────────── 操作紀錄 ─────────────────────────
_AUDIT_LABELS = {
    "user.block": "停用使用者", "user.unblock": "恢復使用者", "user.logout_all": "強制登出",
    "announcement.publish": "發布公告", "announcement.off": "關閉公告",
    "job.rerun": "手動重跑", "job.rerun_refused": "重跑被拒", "job.rerun_failed": "重跑失敗",
    "broadcast.send": "群發推播", "broadcast.test": "測試推播", "broadcast.done": "推播結果",
    "errors.clear": "清空錯誤紀錄", "feature.toggle": "功能開關", "maintenance.change": "維護模式",
    "user.settings": "使用者推播設定", "account.restore": "還原已刪除帳號",
}


_DETAIL_KEYS = {"name": "名稱", "reason": "原因", "sessions": "登入數", "message": "內容", "level": "類型", "hours": "時數",
                "title": "標題", "body": "內文", "url": "連結", "recipients": "收件人", "users": "人數", "devices": "裝置數",
                "reached_users": "收到人數", "enabled": "開啟", "end": "結束", "rows": "筆數", "why": "原因", "error": "錯誤"}


def _audit_page(uid):
    ensure_tables()
    kind = request.args.get("k", "all")
    like = {"user": "user.%", "announcement": "announcement.%", "broadcast": "broadcast.%",
            "system": "%"}.get(kind, "%")
    if kind == "system":
        rows = _query("SELECT at, admin_ref, action, target, detail FROM admin_audit_log WHERE action IN ('feature.toggle','maintenance.change','job.rerun','job.rerun_refused','job.rerun_failed','errors.clear','account.restore') ORDER BY id DESC LIMIT 100")
    else:
        rows = _query("SELECT at, admin_ref, action, target, detail FROM admin_audit_log WHERE action LIKE %s ORDER BY id DESC LIMIT 100", (like,))
    tabs = "".join(f'<a class="{"on" if k == kind else ""}" href="/web/admin/audit?k={k}">{l}</a>'
                   for k, l in (("all", "全部"), ("user", "使用者"), ("announcement", "公告"), ("broadcast", "推播"), ("system", "系統")))
    names = dict(_query("SELECT user_id, COALESCE(display_name,'管理員') FROM users WHERE user_id = ANY(%s)",
                        (list({str(r[1]) for r in rows}),))) if rows else {}
    items = ""
    for at, admin_ref, action, target, detail in rows:
        d = detail if isinstance(detail, dict) else {}
        extra = "｜".join(f"{_DETAIL_KEYS.get(k, k)}：{v}" for k, v in d.items())[:160]
        who = names.get(str(admin_ref), "管理員")
        items += (f'<div class="ac-row"><div><b>{esc(_AUDIT_LABELS.get(action, action))}</b>'
                  f'<small>{esc(_tw(at))}｜{esc(who)}{"｜對象 …" + esc(str(target)[-5:]) if target else ""}{"｜" + esc(extra) if extra else ""}</small></div></div>')
    items = items or '<div class="ac-note">還沒有紀錄。</div>'
    inner = f'<div class="ac-tabs">{tabs}</div><div class="ac-card">{items}</div><p class="ac-note">最近 100 筆。紀錄不含任何持股資料。</p>'
    return _page("操作紀錄", inner)


# ───────────────────────── 掛上 Flask ─────────────────────────

def register(app, *, db, release, is_admin, login_required, csrf_ok, csrf_input, render_page, current_user,
             feature_label, forget_sessions, push, memory=None, memory_ok=None, job_actions=None,
             db_download=None, db_limit_mb=500):
    D.db, D.release, D.is_admin = db, release, is_admin
    D.login_required, D.csrf_ok, D.csrf_input = login_required, csrf_ok, csrf_input
    D.render_page, D.current_user, D.feature_label = render_page, current_user, feature_label
    D.forget_sessions, D.push = forget_sessions, push
    D.memory = memory or memory_info
    D.memory_ok = memory_ok or (lambda name: (True, ""))
    D.job_actions = job_actions or {}
    D.db_download = db_download or (lambda: (0, {}))
    D.db_limit_mb = db_limit_mb

    app.before_request(_before_timer)
    app.before_request(_enforce_block)
    app.after_request(_after_stats)
    app.after_request(_inject_banner)
    got_request_exception.connect(_on_exception, app, weak=False)

    def add(rule, view, methods=("GET",)):
        app.add_url_rule(rule, endpoint="admin_console_" + view.__name__.strip("_"), view_func=_guard(view), methods=list(methods))

    add("/web/admin/people", _people_page)
    add("/web/admin/person", _person_dispatch, ("GET", "POST"))
    add("/web/admin/announcements", _announcements_page, ("GET", "POST"))
    add("/web/admin/jobs", _jobs_dispatch, ("GET", "POST"))
    add("/web/admin/server", _server_page)
    add("/web/admin/errors", _errors_page, ("GET", "POST"))
    add("/web/admin/broadcast", _broadcast_page, ("GET", "POST"))
    add("/web/admin/audit", _audit_page)


def _person_dispatch(uid):
    return _person_action(uid) if request.method == "POST" else _person_page(uid)


def _jobs_dispatch(uid):
    return _jobs_action(uid) if request.method == "POST" else _jobs_page(uid)
