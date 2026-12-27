"""入口、更多、籌碼與文字版頁面。"""
import html
from account_pages import _moved_page
from flask import redirect, request
from institutional_flows import _start_chips_background_refresh, build_chips_payload
from line_messages import build_holdings_text, render_chips_web_body
from page_shell import render_loading_shell, respond_page, wants_fragment
from stock_pages import _STOCK_CODE
from stock_quotes import normalize_code
from urllib.parse import urlencode
from user_accounts import WEB_UI_THEMES, get_web_ui_theme, inject_csrf_inputs, is_admin, preserve_web_token
from web_app import app, web_login_required
from workbench_pages import render_workbench_page



@app.route("/web")
@web_login_required
def web_home(uid):
    # 網頁預設入口固定進入「今日」；沒有持股時，今日頁仍會提供新增持股入口。
    return redirect("/web/portfolio")


@app.route("/web/market", methods=["GET", "POST"])
@web_login_required
def web_market(uid):
    """看盤頁已由個股概況取代；舊書籤和舊通知裡的連結照樣能用。"""
    code = normalize_code(str(request.values.get("code") or request.values.get("q") or ""))
    args = {key: request.args[key] for key in ("t", "fragment") if request.args.get(key)}
    if _STOCK_CODE.fullmatch(code or ""):
        return redirect("/web/stock-analysis?" + urlencode({"code": code, **args}))
    return redirect("/web/stocks" + ("?" + urlencode(args) if args else ""))


@app.route("/web/chips")
@web_login_required
def web_chips(uid):
    """籌碼超人完整網頁版；LINE 按鈕與選股模式列都進這裡。"""
    if request.args.get("legacy") != "1":
        # 直接進入時由 web_login_required 統一顯示 Loader；fragment 則直接回
        # 工作台的「籌碼」內容，避免 fetch 跟著 redirect 後拿到整份 HTML。
        if wants_fragment():
            return preserve_web_token(inject_csrf_inputs(render_workbench_page("籌碼")))
        return redirect("/web/workbench?tab=籌碼")
    if not wants_fragment():
        return render_loading_shell(
            "籌碼超人", "screener",
            ["正在讀取法人資料…", "正在整理近十日資金方向…", "正在組裝完整籌碼分析…"],
            note="LINE 顯示快速摘要；網頁版提供完整五區法人資料與資料日期。",
            staged=False)
    result = build_chips_payload(allow_compute=False)
    if (result.get("payload") or {}).get("building"):
        _start_chips_background_refresh()
    # 籌碼超人是選股分析區的一員；從 LINE 進入也應亮「選股」，不亮「更多」。
    return respond_page("籌碼超人", render_chips_web_body(result), "screener")


@app.route("/web/api/holdings-text")
@web_login_required
def web_holdings_text(uid):
    """持股頁「複製持股」要放進剪貼簿的文字。"""
    return build_holdings_text(uid, limit=None), 200, {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store"}


@app.route("/web/more")
@web_login_required
def web_more(uid):
    """一般使用者的工具、設定與說明：每列一個去處，不重複底部分頁已有的入口。"""
    def row(href, icon, title, hint, extra="", tint=""):
        return (f'<a class="mp-row{" mp-" + tint if tint else ""}" href="{href}"{extra}>'
                f'<svg class="mp-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="{icon}"/></svg>'
                f'<span class="mp-text"><b>{title}</b><small>{hint}</small></span>'
                '<svg class="mp-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></a>')

    def group(title, rows):
        return f'<div class="mp-group" role="group" aria-label="{title}"><h2>{title}</h2><div class="mp-list">{"".join(rows)}</div></div>'

    nav = ' data-app-nav="1"'
    theme_label = html.escape(WEB_UI_THEMES.get(get_web_ui_theme(uid), {}).get("label", ""))
    account = ('<a class="mp-account" href="/web/settings" data-app-nav="1">'
               '<span class="mp-avatar" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20a7.5 7.5 0 0 1 15 0"/></svg></span>'
               '<span class="mp-text"><b>我的帳號與設定</b>'
               f'<small>帳號、通知、外觀・目前風格 {theme_label or "預設"}</small></span>'
               '<svg class="mp-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></a>')
    # 底部只剩五格：排行榜、產業地圖放在最上面的「常用」。
    frequent = group("常用", [
        row("/web/leaderboard", "M4 19V9h4v10m4 0V4h4v15m4 0v-7h-4M2 21h20", "排行榜", "自己加入才列名，用暱稱比成績", nav, "amber"),
        row("/web/industry-map", "M3 4h7v7H3zm10 0h8v4h-8zm0 7h8v9h-8zM3 14h7v6H3z", "產業地圖", "哪些族群在漲、資金往哪去", nav, "teal"),
    ])
    tools = group("工具", [
        row("/web/trades", "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6", "交易紀錄", "買賣明細與已實現損益", nav, "slate"),
        row("/web/calendar", "M4 6h16v14H4zM4 10h16M8 3v4m8-4v4", "行事曆", "美國數據、休市日和你的除權息", nav, "rose"),
    ])
    help_rows = group("說明", [
        row("/web/install", "M7 2h10v20H7zM11 18h2", "加入主畫面", "像 App 一樣從桌面打開", ' data-mp-install="1"', "slate"),
        row("/web/portfolio?tour=1", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM15.5 8.5l-2 5-5 2 2-5z", "新手導覽", "一步一步認識各分頁", ' data-sb-tour-start="1"'),
        row("/web/leaderboard/history", "M8 4h8v5a4 4 0 0 1-8 0zM8 6H5a3 3 0 0 0 3 4m8-4h3a3 3 0 0 1-3 4M12 13v4m-4 4h8m-6-4h4", "排行榜歷史與規則", "月榜、賽季與計分方式"),
        row("/web/portfolio#sources", "M12 8c4.4 0 8-1.3 8-3s-3.6-3-8-3-8 1.3-8 3 3.6 3 8 3zM4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3", "資料來源", "行情、法人與 ETF 資料從哪來"),
    ])
    body = '<div class="mp-page">' + account + frequent + tools + help_rows
    import medals
    body = body.replace(account, account + medals.more_card(uid), 1)
    if is_admin(uid):
        body += group("管理員", [row("/web/admin", "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z", "管理員後台", "使用者、排程與資料狀態")])
    body += '</div><link rel="stylesheet" href="/static/more-page.css?v=4">'
    return respond_page("更多", body, nav_active="more")


@app.route("/web/watchlist")
@web_login_required
def web_watchlist_dashboard(uid):
    """名單儀表板拿掉了；自選股在個股概況。"""
    return _moved_page("/web/stocks")
