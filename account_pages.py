"""設定、LINE 綁定、刪除帳號，以及已搬走頁面的轉址。"""
import account_delete as _account_delete
import admin_console as _admin_console
import html
import json
import line_link as _line_link
import os
import time
from db_core import get_db_connection, release_db_connection
from flask import abort, make_response, redirect, request
from home_quotes import _invalidate_home_intraday_payload_cache
from page_shell import render_page, respond_page
from push_pages import _push_json
from push_service import line_bot_api
from shared_snapshots import _SHARED_SNAPSHOT_MEMORY_CACHE, _SHARED_SNAPSHOT_MEMORY_LOCK
from static_pages import PUSH_SETTINGS_CARD_HTML
from stock_quotes import normalize_code
from tw_calendar import as_taiwan_datetime, taiwan_now
from urllib.parse import quote, urlencode
from user_accounts import (
    WEB_UI_THEMES, _WEB_SESSION_CACHE, _WEB_SESSION_CACHE_LOCK, _line_chat_id, _line_map_forget,
    csrf_hidden_input, get_web_ui_theme, is_admin, save_web_ui_theme, valid_web_csrf,
)
from web_app import app, web_login_required



def _moved_page(path, **params):
    """拿掉的頁面：舊書籤和舊連結轉到接手的地方，保留站內換頁要的參數。"""
    params.update({key: request.args[key] for key in ("t", "fragment") if request.args.get(key)})
    return redirect(path + ("?" + urlencode(params) if params else ""))


@app.route("/web/compare")
@web_login_required
def web_compare(uid):
    """個股比較併進個股概況的「跟別檔比」；第一檔是主角，其餘帶過去比。"""
    from stock_compare import parse_codes
    codes = parse_codes(request.args.getlist("codes"), normalize_code)
    if not codes:
        return _moved_page("/web/stocks")
    rest = {"compare": ",".join(codes[1:])} if len(codes) > 1 else {}
    return _moved_page("/web/stock-analysis", code=codes[0], **rest)

# ── 設定頁：綁定／解除 LINE ──
_LINE_BOT_BASIC_ID = {"value": None, "at": 0.0}


def _line_bot_basic_id():
    """官方帳號的 @ID，用來做「打開 LINE 並帶入綁定碼」的連結；查不到就只給複製按鈕。"""
    configured = (os.environ.get("LINE_BOT_BASIC_ID") or "").strip()
    if configured:
        return configured
    cache = _LINE_BOT_BASIC_ID
    if cache["value"] is not None and time.time() - cache["at"] < 6 * 3600:
        return cache["value"]
    value = ""
    try:
        value = str(getattr(line_bot_api.get_bot_info(), "basic_id", "") or "")
    except Exception as exc:
        print(f"⚠️ 讀取 LINE 官方帳號 ID 失敗：{type(exc).__name__}", flush=True)
    cache.update(value=value, at=time.time())
    return value


def _settings_line_row_html(uid):
    """設定頁「帳號」區的 LINE 列：LINE 建立的帳號、已綁定、尚未綁定三種。"""
    if _line_link.is_line_native(uid):
        return ('<div class="settings-line-row is-on"><span class="settings-line-ico">L</span>'
                '<span class="settings-line-text"><b>LINE 已連 ✓</b><small>這個帳號就是從 LINE 建立的，提醒和查詢都會在 LINE 對話裡。</small></span></div>')
    link = None
    try:
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            link = _line_link.link_for_account(cur, uid)
            conn.rollback()
            cur.close()
        finally:
            release_db_connection(conn)
    except Exception as exc:
        print(f"⚠️ 讀取 LINE 綁定失敗：{type(exc).__name__}", flush=True)
    if link:
        name = html.escape(str(link[1] or "LINE"))
        when = as_taiwan_datetime(link[2])
        since = f" · {when:%Y/%m/%d} 綁定" if when else ""
        return (f'<div class="settings-line-row is-on"><span class="settings-line-ico">L</span>'
                f'<span class="settings-line-text"><b>LINE 已綁定 ✓</b><small>{name}{since}</small></span>'
                f'<form method="post" action="/web/settings#account" class="settings-line-form">{csrf_hidden_input()}'
                '<input type="hidden" name="action" value="unlink_line">'
                '<button type="submit" class="settings-line-btn is-quiet">解除綁定</button></form></div>'
                '<p class="settings-muted" style="margin-top:8px">解除只會拿掉「這個 LINE 對應這個帳號」，持股、紀錄、自選股全部保留，之後可以再綁。LINE 打「解除綁定」也可以。</p>')
    return ('<div class="settings-line-row"><span class="settings-line-ico">L</span>'
            '<span class="settings-line-text"><b>LINE 尚未綁定</b><small>收不到 LINE 通知，也不能在 LINE 查自己的自選股。</small></span>'
            '<a class="settings-line-btn" href="/web/settings/line-link">綁定</a></div>')


def _web_unlink_line(uid):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        gone = _line_link.unlink_account(cur, uid)
        conn.commit()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"❌ 解除 LINE 綁定失敗：{type(exc).__name__}", flush=True)
        return "解除綁定沒有成功，請稍後再試。"
    finally:
        release_db_connection(conn)
    _line_map_forget()
    return "已解除 LINE 綁定；帳號資料都還在。" if gone else "這個帳號目前沒有綁定 LINE。"


@app.route("/web/settings/line-link")
@web_login_required
def web_settings_line_link(uid):
    """顯示 6 位數綁定碼（10 分鐘、一次性）。已有沒過期的碼就沿用，不會一進頁就作廢。"""
    if _line_link.is_line_native(uid):
        return respond_page("綁定 LINE", '<div class="msg">這個帳號本來就是用 LINE 建立的，不需要綁定。</div>'
                            '<p><a href="/web/settings#account">← 回設定</a></p>', "settings")
    now = taiwan_now()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        if _line_link.link_for_account(cur, uid):
            conn.rollback()
            cur.close()
            return redirect("/web/settings#account")
        row = _line_link.active_code(cur, uid, now)
        if row and request.args.get("new") != "1":
            code, expires = str(row[0]), row[1]
        else:
            code, expires = _line_link.create_code(cur, uid, now)
        conn.commit()
        cur.close()
    except Exception as exc:
        conn.rollback()
        print(f"❌ 產生 LINE 綁定碼失敗：{type(exc).__name__}", flush=True)
        return respond_page("綁定 LINE", '<div class="msg">綁定碼暫時產生失敗，請稍後再試。</div>', "settings")
    finally:
        release_db_connection(conn)
    seconds = max(0, int((expires - now).total_seconds()))
    message = f"綁定 {code}"
    basic_id = _line_bot_basic_id()
    open_line = (f'<a class="ll-btn ll-line" href="https://line.me/R/oaMessage/{quote(basic_id)}/?{quote(message)}">打開 LINE 送出綁定碼</a>'
                 '<p class="ll-muted ll-center">會自動帶入「' + html.escape(message) + '」，按送出即可</p>') if basic_id else (
                 '<p class="ll-muted ll-center">到台股 BOT 的 LINE 對話，送出「' + html.escape(message) + '」</p>')
    digits = "".join(f"<span>{d}</span>" for d in code)
    body = f'''<style>
.ll-wrap{{max-width:440px;margin:0 auto}}
.ll-card{{margin:12px 0;padding:22px 20px;border:1px solid var(--rule,#e3e9ef);border-radius:20px;background:var(--paper,#fff);color:var(--ink,#0e2235)}}
.ll-card h2{{margin:0;font-size:19px;font-weight:800}}
.ll-muted{{margin:6px 0 0;font-size:12px;line-height:1.7;color:var(--ink-soft,#8b9bab)}}
.ll-center{{text-align:center}}
.ll-code{{display:flex;gap:8px;justify-content:center;margin:18px 0 8px}}
.ll-code span{{width:44px;height:56px;border-radius:12px;background:var(--soft,#f3f6f9);display:grid;place-items:center;font:700 26px/1 Inter,-apple-system,sans-serif;font-variant-numeric:tabular-nums}}
.ll-btn{{display:block;margin-top:14px;padding:13px;border-radius:12px;text-align:center;font-weight:800;font-size:15px;text-decoration:none;border:0;width:100%;cursor:pointer}}
#app-page-content a.ll-line,a.ll-line{{background:#06C755;color:#fff}}
.ll-copy{{background:var(--soft,#f3f6f9);color:var(--ink,#0e2235)}}
.ll-note b{{display:block;font-size:13px}}
</style>
<div class="ll-wrap">
  <section class="ll-card">
    <h2>把 LINE 連到這個帳號</h2>
    <p class="ll-muted">綁定後，沒開 App 通知的提醒會送到 LINE，也能在 LINE 查這個帳號的自選股。持股與紀錄不會搬動或合併。</p>
    <div class="ll-code" aria-label="綁定碼 {code}">{digits}</div>
    <p class="ll-muted ll-center" data-ll-status>綁定碼 · 剩 <b data-ll-left>{seconds // 60}:{seconds % 60:02d}</b> · 只能用一次</p>
    {open_line}
    <button type="button" class="ll-btn ll-copy" data-ll-copy="{html.escape(message, quote=True)}">複製「{html.escape(message)}」</button>
    <a class="ll-btn ll-copy" href="/web/settings/line-link?new=1">重新產生一組</a>
  </section>
  <section class="ll-card ll-note">
    <b>這個 LINE 已經有自己的持股？</b>
    <p class="ll-muted">會被拒絕，避免兩份資料混在一起。請在 LINE 輸入「網頁」登入那個帳號，再到設定按「綁定 Google 到目前帳號」。</p>
  </section>
  <p class="ll-muted ll-center"><a href="/web/settings#account">← 回設定</a></p>
</div>
<script>
(function () {{
  var left = {seconds}, out = document.querySelector('[data-ll-left]');
  var status = document.querySelector('[data-ll-status]');
  var copy = document.querySelector('[data-ll-copy]');
  if (copy) copy.addEventListener('click', function () {{
    var text = copy.getAttribute('data-ll-copy');
    (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject()).then(function () {{
      copy.textContent = '已複製，到 LINE 貼上送出';
    }}).catch(function () {{ copy.textContent = text; }});
  }});
  var tick = setInterval(function () {{
    left -= 1;
    if (left <= 0) {{ clearInterval(tick); if (status) status.textContent = '綁定碼已過期，請按「重新產生一組」。'; return; }}
    if (out) out.textContent = Math.floor(left / 60) + ':' + ('0' + left % 60).slice(-2);
  }}, 1000);
  // 在 LINE 按完「確認綁定」回來，這頁自己跳回設定。
  var poll = setInterval(function () {{
    if (left <= 0) return clearInterval(poll);
    fetch('/web/api/line-link/status', {{credentials: 'same-origin'}}).then(function (r) {{ return r.json(); }})
      .then(function (d) {{ if (d && d.linked) {{ clearInterval(poll); location.href = '/web/settings#account'; }} }})
      .catch(function () {{}});
  }}, 4000);
}})();
</script>'''
    return respond_page("綁定 LINE", body, "settings")


@app.route("/web/api/line-link/status")
@web_login_required
def web_api_line_link_status(uid):
    return _push_json({"linked": bool(_line_chat_id(uid)) and not _line_link.is_line_native(uid)})


def _delete_done_html(until):
    from welcome_pages import CONTACT
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>帳號已停用</title>
<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#eef2f6;font-family:-apple-system,"PingFang TC","Noto Sans TC",sans-serif;color:#1f2a37}}
.c{{max-width:380px;margin:24px;padding:28px 24px;background:#fff;border-radius:20px;box-shadow:0 8px 30px rgba(20,40,70,.08)}}
h1{{font-size:20px;margin:0 0 10px;text-align:center}}p{{font-size:14px;line-height:1.7;color:#4b5a6b;margin:0 0 14px}}
.d{{background:#fff4d6;color:#6b4e00;border-radius:12px;padding:10px 12px}}
a.b{{display:block;padding:13px;border-radius:12px;background:#2f6fb5;color:#fff;text-decoration:none;font-weight:700;text-align:center}}</style></head>
<body><div class="c"><h1>帳號已停用</h1>
<p>你的帳號已登出、停用，不會再收到通知，也不會出現在排行榜。</p>
<p class="d">你的資料先放在封存區，<b>{until.month}/{until.day}（日）</b>結束後會永久刪除、無法救回。在那之前如果刪錯了，請聯絡經營者：{CONTACT}</p>
<a class="b" href="/auth/choose">回到登入頁</a></div></body></html>"""


@app.route("/web/settings/delete-account", methods=["GET", "POST"])
@web_login_required
def web_settings_delete_account(uid):
    """自己刪除帳號：先看警示、勾選、輸入指定文字，後端再驗一次，才停用並封存。"""
    from welcome_pages import CONTACT
    msg = ""
    until = _account_delete.purge_date(taiwan_now().date())
    if request.method == "POST":
        phrase = (request.form.get("confirm_text") or "").strip()
        if not valid_web_csrf():
            msg = "安全驗證已過期，請重新整理後再試。"
        elif request.form.get("understand") != "1":
            msg = "請先勾選「我了解刪除後帳號會停用」。"
        elif phrase != _account_delete.CONFIRM_PHRASE:
            msg = f"請完整輸入「{_account_delete.CONFIRM_PHRASE}」才能刪除。"
        else:
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                _aid, until, counts = _account_delete.archive_account(cur, uid, taiwan_now().date())
                conn.commit()
                cur.close()
            except Exception as exc:
                conn.rollback()
                print(f"❌ 刪除帳號失敗：{type(exc).__name__}", flush=True)
                msg = "刪除沒有成功，資料都還在，請稍後再試。"
            else:
                print(f"🗑️ 使用者自行刪除帳號（封存到 {until}），共 {sum(counts.values())} 筆、{len(counts)} 類", flush=True)
                with _WEB_SESSION_CACHE_LOCK:
                    for key in [k for k, v in _WEB_SESSION_CACHE.items() if v[1] == str(uid)]:
                        _WEB_SESSION_CACHE.pop(key, None)
                try:
                    _line_map_forget()
                    _invalidate_home_intraday_payload_cache(uid)
                    owners = _account_delete.snapshot_owner_ids(uid)
                    with _SHARED_SNAPSHOT_MEMORY_LOCK:
                        for key in list(_SHARED_SNAPSHOT_MEMORY_CACHE):
                            if any(o in key.split(":") or key.startswith(o + ":") or key.endswith(":" + o) or (":" + o + ":") in key for o in owners):
                                _SHARED_SNAPSHOT_MEMORY_CACHE.pop(key, None)
                except Exception:
                    pass
                response = make_response(_delete_done_html(until), 200)
                response.delete_cookie("stockbot_token", path="/")
                response.headers["Cache-Control"] = "no-store"
                return response
            finally:
                release_db_connection(conn)
    phrase_attr = html.escape(_account_delete.CONFIRM_PHRASE, quote=True)
    until_txt = f"{until.month}/{until.day}（日）"
    body = f"""
<style>
.dz-wrap{{max-width:520px;margin:0 auto;padding:4px 2px 24px}}
.dz-alert{{border:2px solid #d64545;border-radius:18px;padding:18px 16px}}
.dz-alert h2{{margin:0 0 8px;font-size:19px}}
.dz-alert p,.dz-alert li{{font-size:14px;line-height:1.7;margin:0}}
.dz-alert ul{{margin:8px 0 0;padding-left:20px}}
.dz-when{{margin-top:12px;border-radius:14px;padding:12px 14px;font-size:14px;line-height:1.7}}
.dz-keep{{margin-top:12px;border-radius:14px;padding:12px 14px;font-size:13px;line-height:1.7}}
.dz-form{{margin-top:14px;display:grid;gap:12px}}
.dz-check{{display:flex;gap:10px;align-items:center;font-size:14px;line-height:1.5}}
.dz-check input{{width:20px;height:20px;margin-top:1px;flex:none}}
.dz-form label.t{{font-size:13px}}
.dz-form input[type=text]{{width:100%;box-sizing:border-box;padding:12px;border:1.5px solid #c9d3de;border-radius:12px;font-size:16px}}
.dz-form .dz-btn{{padding:14px;border-radius:14px;font-size:16px;font-weight:700;width:100%}}
.dz-cancel{{display:block;text-align:center;padding:13px;border-radius:14px;text-decoration:none;font-weight:700}}
.dz-msg{{margin-top:12px;padding:10px 12px;border-radius:12px;font-size:14px}}
/* 顏色放進風格層、用高權重固定，七種風格都看得清楚（底色和字色一起固定） */
@layer sbstyle{{
#app-page-content#app-page-content .dz-alert{{background:#fdecec!important}}
#app-page-content#app-page-content .dz-alert, #app-page-content#app-page-content .dz-alert *{{color:#7a1f1f!important}}
#app-page-content#app-page-content .dz-alert h2{{color:#b02323!important}}
#app-page-content#app-page-content .dz-when{{background:#fff4d6!important}}
#app-page-content#app-page-content .dz-when, #app-page-content#app-page-content .dz-when *{{color:#6b4e00!important}}
#app-page-content#app-page-content .dz-keep{{background:#f3f6fa!important}}
#app-page-content#app-page-content .dz-keep, #app-page-content#app-page-content .dz-keep *{{color:#4b5a6b!important}}
#app-page-content#app-page-content .dz-check, #app-page-content#app-page-content .dz-form label.t{{color:inherit!important;opacity:1!important;font-weight:600}}
#app-page-content#app-page-content .dz-form input[type=text]{{background:#fff!important;color:#1f2a37!important}}
#app-page-content#app-page-content .dz-cancel{{background:#e8eef5!important;color:#2f4b6b!important}}
#app-page-content#app-page-content .dz-msg{{background:#fff4d6!important;color:#6b4e00!important}}
}}
</style>
<div class="dz-wrap">
<div class="dz-alert">
<h2>⚠️ 刪除帳號</h2>
<p>按下刪除後，帳號<b>立刻停用並登出所有裝置</b>，不再收到通知，也不會出現在排行榜。下面這些資料會被封存，之後<b>永久刪除</b>：</p>
<ul><li>所有持股、成本、買進理由與賣出紀錄</li><li>已實現損益、交易日記、每日資產紀錄</li>
<li>自選股、群組、價格提醒、支撐壓力提醒</li><li>排行榜名次與參加紀錄、成就勳章進度</li>
<li>通知設定、LINE 綁定</li></ul>
</div>
<div class="dz-when"><b>{until_txt}結束後永久刪除，無法救回。</b>在那之前如果刪錯了，請聯絡經營者（{CONTACT}），可以幫你還原。</div>
<div class="dz-keep">不會被刪的：LINE 好友關係，以及大家共用的股價與籌碼資料。若只是想換帳號或離開這台裝置，請改用「登出」，資料會保留。</div>
{('<div class="dz-msg">' + html.escape(msg) + '</div>') if msg else ''}
<form class="dz-form" method="post" action="/web/settings/delete-account" data-dz-form>
{csrf_hidden_input()}
<label class="dz-check"><input type="checkbox" name="understand" value="1" data-dz-check><span>我了解帳號會立刻停用，{until_txt}後資料永久刪除</span></label>
<label class="t" for="dz-text">請輸入「<b>{phrase_attr}</b>」確認：</label>
<input id="dz-text" type="text" name="confirm_text" autocomplete="off" autocapitalize="off" spellcheck="false" data-dz-text placeholder="{phrase_attr}">
<button class="dz-btn" type="submit" data-dz-submit disabled style="background:#d64545!important;color:#fff!important;border:0!important">刪除我的帳號</button>
<a class="dz-cancel" href="/web/settings?s=account" data-app-nav="1">不刪了，回設定</a>
</form></div>
<script>(function(){{var f=document.querySelector('[data-dz-form]');if(!f)return;
var c=f.querySelector('[data-dz-check]'),t=f.querySelector('[data-dz-text]'),b=f.querySelector('[data-dz-submit]');
function u(){{b.disabled=!(c.checked&&t.value.trim()==={json.dumps(_account_delete.CONFIRM_PHRASE)});b.style.opacity=b.disabled?'.45':'1';}}
c.addEventListener('change',u);t.addEventListener('input',u);u();}})();</script>
"""
    return respond_page("刪除帳號", body, "settings")


@app.route("/cron/purge-deleted-accounts", methods=["POST", "GET"])
def cron_purge_deleted_accounts():
    """永久刪除已過保留日（禮拜天）的封存帳號。可重複執行；GitHub 排程每天跑一次，開機時也會補跑。"""
    if request.args.get("token") != os.environ.get("CRON_SECRET"):
        abort(403)
    return f"已永久刪除 {_purge_deleted_accounts()} 筆封存帳號", 200


def _purge_deleted_accounts():
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        n = _account_delete.purge_expired(cur, taiwan_now().date())
        conn.commit()
        cur.close()
        if n:
            print(f"🧹 已永久刪除 {n} 筆封存帳號", flush=True)
        return n
    except Exception as exc:
        conn.rollback()
        print(f"⚠️ 清除封存帳號失敗：{type(exc).__name__}", flush=True)
        return 0
    finally:
        release_db_connection(conn)


@app.route("/web/admin/deleted-accounts", methods=["GET", "POST"])
@web_login_required
def web_admin_deleted_accounts(uid):
    """管理員：看封存中的帳號、幫本人還原。"""
    if not is_admin(uid):
        return make_response("Forbidden", 403)
    msg = ""
    today = taiwan_now().date()
    if request.method == "POST":
        if not valid_web_csrf():
            msg = "安全驗證已過期，請重新整理後再試。"
        else:
            try:
                archive_id = int(request.form.get("archive_id") or 0)
            except ValueError:
                archive_id = 0
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                ok, msg = _account_delete.restore_account(cur, archive_id, today)
                (conn.commit if ok else conn.rollback)()
                cur.close()
            except Exception as exc:
                conn.rollback()
                print(f"❌ 還原帳號失敗：{type(exc).__name__}", flush=True)
                msg = "還原沒有成功，封存資料都還在。"
            finally:
                release_db_connection(conn)
            if msg.startswith("已還原"):
                _line_map_forget()
                _admin_console.audit(uid, 'account.restore', str(archive_id), {})
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        items = _account_delete.list_archives(cur, today)
        conn.commit()
        cur.close()
    finally:
        release_db_connection(conn)
    rows = []
    for it in items:
        who = html.escape(it["email"] or it["owner_ref"])
        until = it["purge_after"]
        note = ('<small style="color:#b02323">本人已重新註冊新帳號，要先請他刪掉新帳號才能還原</small>'
                if it["has_new_account"] else "")
        rows.append(
            f'<div class="admin-panel"><b>{who}</b><br><small>{html.escape(str(it["owner_ref"]))}</small><br>'
            f'<small>刪除於 {it["deleted_at"]:%m/%d %H:%M}，{until.month}/{until.day}（日）後永久刪除</small><br>{note}'
            f'<form method="post">{csrf_hidden_input()}<input type="hidden" name="archive_id" value="{it["archive_id"]}">'
            f'<button type="submit"{" disabled" if it["has_new_account"] else ""}>還原這個帳號</button></form></div>')
    body = ('<div class="admin-wrap"><div class="more-hero"><div class="eyebrow">ADMIN ONLY</div><h1>已刪除的帳號</h1>'
            '<p>使用者自己刪除的帳號先放在這裡，禮拜天過後永久刪除。本人聯絡時可以在這裡還原。</p></div>'
            + (f'<div class="msg">{html.escape(msg)}</div>' if msg else "")
            + ("".join(rows) or '<div class="admin-panel">目前沒有封存中的帳號。</div>') + '</div>')
    return render_page("已刪除的帳號", body, "more")


@app.route("/web/settings", methods=["GET", "POST"])
@web_login_required
def web_settings(uid):
    # 帳號與使用說明；已移除目前沒有實際用途的提醒門檻。
    msg = ""
    google_bind_href = "/auth/google?mode=bind"
    if request.method == "POST":
        if not valid_web_csrf():
            return respond_page("設定", '<div class="msg">安全驗證已過期，請重新整理後再送出。</div>', "settings")
        action = (request.form.get("action") or "").strip()
        if action == "save_ui_theme":
            selected = (request.form.get("ui_theme") or "").strip()
            if selected not in WEB_UI_THEMES:
                msg = "請選擇有效的網站配色。"
            elif save_web_ui_theme(uid, selected):
                msg = f"風格已儲存：{WEB_UI_THEMES[selected]['label']}。"
            else:
                msg = "配色保存結果尚未確認，請重新整理查看目前設定。"
        elif action == "unlink_line":
            msg = _web_unlink_line(uid)
        else:
            msg = "此頁目前沒有可儲存的欄位。"

    selected_theme = get_web_ui_theme(uid)
    preview_fonts = {
        "sans": '-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC",sans-serif',
        "serif": '"Noto Serif TC","Songti TC","PMingLiU",Georgia,serif',
        "mono": 'ui-monospace,"SF Mono",Menlo,Consolas,monospace',
    }

    def _style_preview_vars(key, theme):
        hero = {
            "vivid": "linear-gradient(135deg,#6A4CF0,#B14BE0 55%,#F0609A)",
            "glass": "linear-gradient(135deg,#3D63F2,#785CF5 60%,#40BEE6)",
            "neon": "radial-gradient(90% 120% at 100% 0%,rgba(255,61,201,.6),rgba(255,61,201,0) 60%),linear-gradient(135deg,#2A1873,#0F2E6E)",
        }.get(key, theme["hero"])
        hero_ink = "#111111" if key == "pop" else "#FFFFFF"
        border = {"pop": "2px solid #111111", "neon": "1px solid #2DE2FF"}.get(key, "1px solid " + theme["line"])
        return (f"--pv-page:{theme['page']};--pv-surface:{theme['surface']};--pv-soft:{theme['soft']};"
                f"--pv-ink:{theme['ink']};--pv-muted:{theme['muted']};--pv-line:{theme['line']};"
                f"--pv-brand:{theme['brand']};--pv-hero:{hero};--pv-hero-ink:{hero_ink};--pv-hero-border:{border};"
                f"--pv-radius:{theme['radius']}px;--pv-font:{preview_fonts.get(theme['font'], preview_fonts['sans'])}")

    theme_options_html = "".join(
        f'''<label class="settings-theme-option">
          <input type="radio" name="ui_theme" data-theme-color="{theme['page']}" value="{key}"{' checked' if key == selected_theme else ''}>
          <span class="settings-theme-option-card">
            <span class="sty-pv" aria-hidden="true" style="{html.escape(_style_preview_vars(key, theme), quote=True)}">
              <span class="sty-pv-hero"><em>組合市值</em><strong>1,284,500</strong><small class="sty-pv-up">+2.31%</small></span>
              <span class="sty-pv-row"><span class="sty-pv-box"><em>台積電</em><strong class="sty-pv-up">1,085</strong></span><span class="sty-pv-box"><em>0050</em><strong class="sty-pv-down">198.4</strong></span></span>
              <span class="sty-pv-nav"><i class="on"></i><i></i><i></i><i></i></span>
            </span>
            <b>{theme['label']}</b><small>{theme['description']}</small>
          </span>
        </label>'''
        for key, theme in WEB_UI_THEMES.items())

    admin_users_panel = ""
    if is_admin(uid):
        admin_users_panel = (
            '<section class="settings-panel settings-admin-panel">'
            '<div class="settings-panel-kicker">管理員專用</div>'
            '<h2>其他使用者設定</h2>'
            '<p>查看與調整其他使用者的 LINE 盤前推播、異常提醒、每日額度及靜音時段。這裡不會顯示或修改對方的持股內容。</p>'
            '<a class="settings-admin-link" href="/web/admin/users">開啟使用者設定管理　→</a>'
            '</section>'
        )

    google_email = ""
    try:
        _conn = get_db_connection()
        try:
            _cur = _conn.cursor()
            _cur.execute("SELECT email FROM user_auth_identities WHERE provider='google' AND user_id=%s "
                         "AND email IS NOT NULL ORDER BY created_at LIMIT 1", (str(uid),))
            _row = _cur.fetchone()
            _conn.rollback()
            _cur.close()
            google_email = str(_row[0]) if _row and _row[0] else ""
        finally:
            release_db_connection(_conn)
    except Exception:
        google_email = ""
    if "@" in google_email:
        _name, _, _host = google_email.partition("@")
        google_email = (_name[:2] + "***@" + _host)
    line_state = "unknown"
    try:
        if _line_link.is_line_native(uid):
            line_state = "native"
        else:
            _conn = get_db_connection()
            try:
                _cur = _conn.cursor()
                line_state = "linked" if _line_link.link_for_account(_cur, uid) else "none"
                _conn.rollback()
                _cur.close()
            finally:
                release_db_connection(_conn)
    except Exception:
        line_state = "unknown"
    line_badge = {"native": ("g", "LINE 帳號"), "linked": ("g", "已綁定"), "none": ("w", "未綁定")}.get(line_state, ("", ""))
    google_badge = ('<span class="sh-badge g">已登入</span>' if google_email else '<span class="sh-badge w">未綁定</span>')
    theme_label_now = html.escape(WEB_UI_THEMES.get(selected_theme, {}).get("label", ""))
    msg_is_unlink = (request.method == "POST" and (request.form.get("action") or "") == "unlink_line")
    section = (request.args.get("s") or "").strip()
    if request.method == "POST":
        section = {"save_ui_theme": "appearance", "unlink_line": "account"}.get((request.form.get("action") or "").strip(), section)
    if section not in ("account", "notify", "appearance", "advanced"):
        section = ""

    SH_BELL, SH_BRUSH, SH_BOLT = (f'<svg viewBox="0 0 24 24"><path d="{path}"/></svg>' for path in (
        "M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 21h4",
        "M12 3a9 9 0 1 0 0 18c1.6 0 2-1 1.6-2.2-.5-1.5.4-2.8 2-2.8H18a3 3 0 0 0 3-3c0-5.500-4-10-9-10zM7.500 12.500h.01M9.500 8h.01M14.500 8h.01",
        "M13 3 5 13.500h6L10.500 21 19 10.500h-6z"))

    def sh_row(href, ico, tint, title, hint, right=""):
        return (f'<a class="sh-row" href="/web/settings?s={href}" data-app-nav="1">'
                f'<span class="sh-ico sh-{tint}" aria-hidden="true">{ico}</span>'
                f'<span class="sh-text"><b>{title}</b><small>{hint}</small></span>{right}'
                '<span class="sh-chev" aria-hidden="true">›</span></a>')

    def sh_back(title):
        return (f'<div class="sh-top"><a class="sh-back" href="/web/settings" data-app-nav="1" aria-label="回到設定">‹</a>'
                f'<h2>{title}</h2></div>')

    logout_card = ('<div class="sh-card sh-logout"><a class="settings-account-btn is-danger" href="/auth/logout">登出目前帳號</a></div>'
                   '<p class="settings-muted sh-note">只會登出這個瀏覽器，不會刪除帳號、持股、交易紀錄、自選股或設定。</p>')
    if section == "account":
        section_html = (
            sh_back("帳號") +
            '<section class="settings-panel" id="account">'
            '<div class="settings-panel-kicker">登入方式</div>'
            f'<h2>Google{" · " + html.escape(google_email) if google_email else ""}</h2>'
            '<p>三件事不同：「登入」是進入已存在的帳號；「綁定」是替目前帳號多加一種登入方式；「登出」只離開這個瀏覽器。系統不會自動合併帳號，資料也不會被刪除。</p>'
            '<a class="settings-account-btn is-primary" href="/auth/google?mode=login">使用 Google 登入既有帳號</a>'
            f'<a class="settings-account-btn is-secondary" href="{html.escape(google_bind_href, quote=True)}">綁定 Google 到目前帳號</a>'
            '</section>'
            '<section class="settings-panel" id="line">'
            '<div class="settings-panel-kicker">LINE</div>'
            '<h2>LINE 連線</h2>'
            f'{_settings_line_row_html(uid)}'
            '</section>'
            '<section class="settings-panel settings-logout-panel">'
            '<div class="settings-panel-kicker">切換帳號</div>'
            '<h2>登出／切換帳號</h2>'
            '<p>要換帳號時先登出，再用另一個 Google 帳號登入。要回到原帳號，請用原本綁定的 Google 登入。</p>'
            '<a class="settings-account-btn is-danger" href="/auth/logout">登出目前帳號</a>'
            '</section>'
            '<section class="settings-panel settings-delete-panel">'
            '<div class="settings-panel-kicker" style="color:#b02323">危險操作</div>'
            '<h2>刪除我的帳號</h2>'
            '<p>停用這個帳號並刪除全部資料（持股、交易紀錄、自選股、設定）。資料先封存到下個禮拜天，之後永久刪除。下一頁會再要你確認。</p>'
            '<a class="settings-account-btn is-danger" href="/web/settings/delete-account" data-app-nav="1">刪除帳號…</a>'
            '</section>')
    elif section == "notify":
        section_html = (
            sh_back("通知") +
            '<section class="settings-panel settings-notify-panel" id="notify">'
            '<div class="settings-panel-kicker">通知</div>'
            '<h2>通知要送到哪裡</h2>'
            f'{PUSH_SETTINGS_CARD_HTML}'
            '</section>')
    elif section == "appearance":
        section_html = (
            sh_back("外觀") +
            '<section class="settings-panel" id="appearance">'
            '<div class="settings-panel-kicker">個人化外觀</div>'
            '<h2>網站風格</h2>'
            '<p>點一下就會立刻換成那個風格，並自動存到你的帳號，不用重新整理。每個風格的顏色、字體、圓角都不一樣。</p>'
            '<form class="settings-theme-form" method="post" action="/web/settings?s=appearance" data-settings-theme-form>'
            f'{csrf_hidden_input()}<input type="hidden" name="action" value="save_ui_theme">'
            f'<div class="settings-theme-grid">{theme_options_html}</div>'
            '<span class="settings-theme-live" data-theme-status role="status" aria-live="polite"></span>'
            '<button class="settings-theme-save" type="submit">套用並儲存風格</button>'
            '</form></section>'
            '<section class="settings-panel"><div class="settings-panel-kicker">這台裝置</div>'
            '<h2>觸覺回饋</h2><div id="haptics-slot"></div></section>')
    elif section == "advanced":
        section_html = (
            sh_back("進階") +
            '<section class="settings-panel"><div class="settings-panel-kicker">即時行情</div>'
            '<h2>富果即時行情</h2>'
            '<p>其他使用者要自己申請富果行情 API 金鑰，貼在下面的欄位即可開啟盤中即時報價，金鑰只存在你這台裝置。若你的帳號已由伺服器提供金鑰，下面會顯示「不需要在這裡輸入」。</p>'
            '<div data-fugle-slot></div></section>' +
            '<section class="settings-panel"><div class="settings-panel-kicker">交易紀錄說明</div>'
            '<h2>關於交易成本</h2>'
            '<p>手續費與證交稅請在交易當下直接填寫：買進時填在「新增持股」的手續費欄，賣出時填在賣出面板。以對帳單上的實際金額為準，比用折扣推算準確。</p>'
            '<p style="margin-top:10px">持股頁的「淨損益」是未實現的估計值，會依牌價手續費與證交稅試算；實際賣出時一律以你填寫的交易成本為準。</p></section>')
    else:
        section_html = (
            '<script>(function(){var m={"#notify":"notify","#appearance":"appearance","#account":"account","#line":"account"},k=m[location.hash];if(k&&!/[?&]s=/.test(location.search))location.replace("/web/settings?s="+k)})()</script>'
            '<div class="sh-sec">帳號</div><div class="sh-card">'
            + sh_row("account", "G", "grey", "登入方式", f'Google{" · " + html.escape(google_email) if google_email else ""}', google_badge)
            + sh_row("account", "L", "green", "LINE 綁定", "收 LINE 通知、在 LINE 查自選股",
                     (f'<span class="sh-badge {line_badge[0]}">{line_badge[1]}</span>' if line_badge[1] else ""))
            + '</div><div class="sh-sec">通知</div><div class="sh-card">'
            + sh_row("notify", SH_BELL, "rose", "通知設定", "走 App 或 LINE、每種提醒的開關、靜音時段")
            + '</div><div class="sh-sec">外觀</div><div class="sh-card">'
            + sh_row("appearance", SH_BRUSH, "blue", "網站風格與觸覺回饋", "7 種風格點一下就換、點按震動", f'<span class="sh-val">{theme_label_now}</span>')
            + '</div><div class="sh-sec">進階</div><div class="sh-card">'
            + sh_row("advanced", SH_BOLT, "amber", "富果即時行情與交易成本說明", "盤中即時報價、手續費怎麼填")
            + '</div>' + logout_card
            + (admin_users_panel or ""))
    body = f'''<style>
.settings-page{{max-width:760px;margin:0 auto}}
.settings-panel{{margin:12px 0;padding:18px;border:1px solid var(--rule,#ded8cd);border-radius:12px;background:var(--paper,#fffefa);color:var(--ink,#29372f)}}
.settings-panel-kicker{{font-size:10px;letter-spacing:.1em;font-weight:800;color:#916b54;margin-bottom:8px}}
.settings-panel h2{{font-size:18px;margin:0 0 8px;font-weight:800}}
.settings-panel p{{margin:0;color:var(--ink-soft,#596257);font-size:13px;line-height:1.85}}
.settings-panel .settings-admin-link{{display:block;margin-top:13px;padding:12px 14px;border:1px solid #d8d7cc;border-radius:8px;background:#f5f4ee;color:#334737;text-decoration:none;font-size:13px;font-weight:800;text-align:center}}
.settings-muted{{font-size:12px!important;color:var(--ink-faint,#72766c)!important}}
.settings-line-row{{display:flex;align-items:center;gap:12px;margin-top:14px;padding:12px 14px;border:1px dashed color-mix(in srgb,#06C755 55%,transparent);border-radius:12px}}
.settings-line-row.is-on{{border-style:solid;border-color:var(--rule,#ded8cd)}}
.settings-line-ico{{flex:none;width:34px;height:34px;border-radius:10px;display:grid;place-items:center;font-weight:800;color:#078A3F;background:rgba(6,199,85,.14)}}
.settings-line-text{{display:flex;flex-direction:column;min-width:0;flex:1}}
.settings-line-text b{{font-size:15px}}
.settings-line-text small{{font-size:12px;color:var(--ink-soft,#596257);line-height:1.6}}
.settings-line-form{{margin:0}}
#app-page-content a.settings-line-btn,.settings-line-btn{{flex:none;display:inline-block;padding:7px 14px;border-radius:999px;border:0;background:#06C755;color:#fff;font-weight:800;font-size:13px;text-decoration:none;cursor:pointer}}
.settings-line-btn.is-quiet{{background:var(--soft,#f1f1ec);color:var(--ink-soft,#596257)}}
.settings-notify-panel .push-card{{border:0;box-shadow:none;padding:6px 0 0;background:transparent}}
.settings-theme-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin-top:14px}}
.settings-theme-option{{display:block;cursor:pointer;min-width:0}}
.settings-theme-option{{position:relative}}.settings-theme-option>input{{position:absolute;left:0;top:0;width:1px!important;height:1px!important;min-height:0!important;margin:0;padding:0;opacity:0;pointer-events:none}}
.settings-theme-option>input:focus-visible+.settings-theme-option-card{{outline:3px solid color-mix(in srgb,var(--brass) 28%,transparent);outline-offset:2px}}
.settings-theme-option-card{{display:block;height:100%;padding:11px;border:1px solid var(--rule);border-radius:10px;background:var(--paper);transition:border-color .2s,box-shadow .2s}}
.settings-theme-option>input:checked+.settings-theme-option-card{{border:2px solid var(--brass);padding:10px;box-shadow:0 0 0 2px color-mix(in srgb,var(--brass) 12%,transparent)}}
.sty-pv{{display:flex;flex-direction:column;gap:6px;padding:8px;margin-bottom:10px;border-radius:8px;background:var(--pv-page);border:1px solid rgba(127,127,127,.25);font-family:var(--pv-font);color:var(--pv-ink);pointer-events:none}}
.sty-pv em{{display:block;font-style:normal;font-size:9px;line-height:1.3;opacity:.75}}
.sty-pv strong{{display:block;font-size:14px;line-height:1.25;font-weight:800;font-variant-numeric:tabular-nums}}
.sty-pv-hero{{display:block;padding:8px 9px;border-radius:var(--pv-radius);background:var(--pv-hero);color:var(--pv-hero-ink);border:var(--pv-hero-border)}}
.sty-pv-hero small{{display:inline-block;margin-top:2px;font-size:10px;font-weight:800}}
.sty-pv-hero .sty-pv-up{{color:inherit;opacity:.9}}
.sty-pv-row{{display:grid;grid-template-columns:1fr 1fr;gap:6px}}
.sty-pv-box{{display:block;padding:6px 7px;border-radius:var(--pv-radius);background:var(--pv-surface);border:1px solid var(--pv-line)}}
.sty-pv-box em{{color:var(--pv-muted)}}
.sty-pv .sty-pv-up{{color:#D83D35}}.sty-pv .sty-pv-down{{color:#0B8758}}
.sty-pv-nav{{display:flex;justify-content:space-around;align-items:center;height:16px;border-radius:var(--pv-radius);background:var(--pv-surface);border:1px solid var(--pv-line)}}
.sty-pv-nav i{{width:14px;height:5px;border-radius:3px;background:var(--pv-muted);opacity:.45}}
.sty-pv-nav i.on{{background:var(--pv-brand);opacity:1}}
.settings-theme-form[data-instant="1"] .settings-theme-save{{display:none}}
.settings-theme-live{{display:block;min-height:20px;margin-top:10px;font-size:12px;color:var(--ink-soft)}}
.settings-theme-option-card>b{{display:block;font-size:12px;color:var(--ink)}}
.settings-theme-option-card>small{{display:block;margin-top:4px;color:var(--ink-soft);font-size:10px;line-height:1.5}}
.settings-theme-save{{display:block;width:100%;margin-top:12px;padding:11px;border:0;border-radius:9px;background:var(--brass);color:#fff;font-weight:850;cursor:pointer}}
@media(max-width:480px){{.settings-theme-grid{{grid-template-columns:1fr 1fr}}.sty-pv strong{{font-size:12px}}}}
/* 帳號按鈕要有 class：風格層會把沒有 class 的連結改成強調色，深底按鈕的字就看不見。 */#app-page-content a.settings-account-btn{{display:block;text-align:center;text-decoration:none;padding:12px 14px;border-radius:8px;font-weight:800;margin-top:12px;border:1px solid transparent}}#app-page-content a.settings-account-btn.is-primary{{background:#245779;color:#fff!important;-webkit-text-fill-color:#fff}}#app-page-content a.settings-account-btn.is-secondary{{margin-top:10px;background:#eef5fa;background:color-mix(in srgb,currentColor 9%,transparent);border-color:#c9dceb;border-color:color-mix(in srgb,currentColor 28%,transparent);color:#245779!important;-webkit-text-fill-color:#245779}}#app-page-content a.settings-account-btn.is-danger{{background:#fff5f4;background:color-mix(in srgb,currentColor 8%,transparent);border-color:#e7c4c0;border-color:color-mix(in srgb,currentColor 28%,transparent);color:#a33b32!important;-webkit-text-fill-color:#a33b32}}
.sh-sec{{margin:16px 4px 6px;font-size:13px;font-weight:600;letter-spacing:.04em;opacity:.65}}
.sh-card{{overflow:hidden;border:1px solid var(--rule,#e3e9ef);border-radius:16px;background:var(--paper,#fff)}}
#app-page-content a.sh-row{{display:flex;align-items:center;gap:12px;padding:12px 14px;color:inherit;text-decoration:none;border-top:1px solid var(--rule,#e3e9ef)}}
.sh-card>a.sh-row:first-child{{border-top:0}}
.sh-ico{{flex:none;width:38px;height:38px;border-radius:12px;display:grid;place-items:center;font-weight:800;font-size:17px;background:#E8EDF2}}
.sh-green{{background:rgba(6,199,85,.14);color:#078A3F}}.sh-rose{{background:#FBE5E8}}.sh-blue{{background:#E3EDF8}}.sh-amber{{background:#FBEEDD}}
.sh-text{{flex:1;min-width:0;display:flex;flex-direction:column}}.sh-text b{{font-size:15px;font-weight:700}}.sh-text small{{font-size:12px;opacity:.65;line-height:1.5}}
.sh-badge{{flex:none;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;background:#E3EDF8;color:#1c5a86}}
.sh-badge.g{{background:#E3F8EC;color:#078A3F}}.sh-badge.w{{background:#FBF1DC;color:#B27A0A}}
.sh-val{{flex:none;font-size:12px;opacity:.7}}.sh-chev{{flex:none;opacity:.45;font-size:20px}}
.sh-top{{display:flex;align-items:center;gap:10px;margin:4px 0 8px}}.sh-top h2{{margin:0;font-size:22px;font-weight:800}}
#app-page-content a.sh-back{{display:grid;place-items:center;width:36px;height:36px;border-radius:50%;background:var(--paper,#fff);border:1px solid var(--rule,#e3e9ef);color:inherit;text-decoration:none;font-size:20px}}
.sh-logout{{margin-top:16px;padding:12px}}.sh-note{{margin:8px 6px 0!important}}
</style>
<div class="settings-page">
  {f'<div class="msg">{html.escape(msg)}</div>' if msg else ''}
  {section_html}
</div>'''
    return respond_page("設定", body, "settings")


@app.get("/web/hot-rank")
@web_login_required
def web_hot_rank(uid):
    """熱門排行拿掉了；想找股票就到選股台。"""
    return _moved_page("/web/workbench")
