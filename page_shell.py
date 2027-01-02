"""頁面外框：共用版面、換頁片段、載入畫面。"""
import hashlib
import html
import os
import random
import re
from asset_versions import ACTIVE_ETF_CSS_VERSION
from flask import g as flask_g, has_request_context, make_response, request
from home_assets import _HV2_NAV_CSS, _HV2_TREND_CSS
from shell_assets import link_shell_blocks
from shell_styles import (
    BASE_CSS, GLOBAL_VISUAL_CSS, STOCKBOT_V2_TEMPLATE_CSS, USER_UI_THEME_CSS, VISUAL_ONLY_POLISH_CSS,
    WORKBENCH_CSS, WORKBENCH_TOUCH_CSS,
)
from tw_calendar import taiwan_now
from user_accounts import (
    WEB_UI_THEMES, current_web_user, get_web_ui_theme, inject_csrf_inputs, preserve_web_token,
)


UI_BUILD = "v3-industry-concepts-20261212"


def plain_text_page(lines):
    """
    診斷輸出用等寬字體呈現。

    直接回純文字時，手機瀏覽器會用比例字體並自動把換行吃掉，
    逐列對齊的表格會擠成一團完全無法閱讀——診斷頁最需要的就是對齊。
    包一層 <pre> 並宣告 UTF-8，欄位才會排整齊。
    """
    body = "\n".join(str(x) for x in lines)
    body = (body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return f"""<!DOCTYPE html><html lang="zh-Hant"><head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>診斷</title>
<style id="v181-polish">
/* V181：三個回饋的精修：權重右對齊、持股卡片放寬、選股台詳情返回不重載 */
.portfolio-allocation-legend{{width:100%;min-width:0}}
.portfolio-allocation-item{{
  display:grid!important;
  grid-template-columns:10px minmax(0,1fr)!important;
  align-items:center!important;
  gap:8px!important;
  width:100%!important;
}}
.portfolio-allocation-item>div{{
  min-width:0;
  display:grid;
  grid-template-columns:minmax(0,1fr) auto;
  align-items:baseline;
  column-gap:12px;
  width:100%;
}}
.portfolio-allocation-item b{{
  min-width:0;
  overflow:hidden;
  text-overflow:ellipsis;
  white-space:nowrap;
}}
.portfolio-allocation-item span{{
  justify-self:end;
  text-align:right;
  white-space:nowrap;
  font-variant-numeric:tabular-nums;
}}
@media(max-width:640px){{
  .portfolio-allocation-layout{{gap:12px}}
  .portfolio-allocation-svg{{width:132px;height:132px}}
  .portfolio-allocation-item>div{{column-gap:8px}}
  .portfolio-allocation-item b{{font-size:11px}}
  .portfolio-allocation-item span{{font-size:10px}}
}}

/* 持股明細：手機上增加橫向空間，讓價格與三個資料格不被壓扁。 */
@media(max-width:640px){{
  .position-card,.position-fast-card{{
    width:calc(100% + 28px)!important;
    margin-left:-14px!important;
    margin-right:-14px!important;
  }}
  .position-card{{padding-left:17px!important;padding-right:17px!important}}
  .position-card .position-top,
  .position-card .position-head{{column-gap:10px!important}}
}}

/* 選股台詳情抽屜：關閉時只還原清單，不觸發整頁重新載入。 */
.wb-drawer-actions{{display:flex;justify-content:space-between;align-items:center;gap:8px}}
.wb-drawer-actions button{{min-height:38px}}
.wb-drawer-actions #wb-back{{font-size:14px;font-weight:800;color:#245B8F}}
.wb-drawer-actions #wb-close{{font-size:26px;line-height:1}}
</style>
</head>
<body style="margin:0;background:#12161B;color:#D8DBD4">
<pre style="font-family:ui-monospace,'SF Mono',Menlo,Consolas,monospace;
 font-size:12px;line-height:1.6;padding:14px;margin:0;
 white-space:pre;overflow-x:auto">{body}</pre>
</body></html>"""

WORKBENCH_PAGE_TITLES = {"選股工作台", "選股"}

# 選股頁的專屬樣式另外提供成可快取的檔案：其他頁先載入但不套用（media="not all"），
# 切到選股時只換內容、不重開整頁，也能拿到同一份樣式。
WORKBENCH_ROUTE_CSS = WORKBENCH_CSS + WORKBENCH_TOUCH_CSS

WORKBENCH_ROUTE_CSS_VERSION = hashlib.sha1(WORKBENCH_ROUTE_CSS.encode("utf-8")).hexdigest()[:10]

# 主畫面 App 的 iPhone 啟動畫面：iOS 只認尺寸完全相符的直式圖（CSS 寬×高×倍率）。
_IOS_SPLASH_SIZES = [
    (440, 956, 3), (430, 932, 3), (402, 874, 3), (393, 852, 3), (428, 926, 3),
    (390, 844, 3), (375, 812, 3), (414, 896, 2), (375, 667, 2),
]

IOS_SPLASH_LINKS = "\n".join(
    f'<link rel="apple-touch-startup-image" href="/static/splash/splash-{w * r}x{h * r}.png" '
    f'media="(device-width: {w}px) and (device-height: {h}px) and '
    f'(-webkit-device-pixel-ratio: {r}) and (orientation: portrait)">'
    for w, h, r in _IOS_SPLASH_SIZES
)


def _shell_user_tag():
    """分頁快取 (sessionStorage) 用的使用者標記：帳號雜湊前 12 碼，換帳號就不會讀到別人的快照。"""
    try:
        uid = flask_g.get("web_uid") if has_request_context() else None
    except Exception:
        uid = None
    return hashlib.sha256(str(uid).encode("utf-8")).hexdigest()[:12] if uid else ""


def render_page(title, body, nav_active=None, user_name=None):
    """所有網頁共用的外框。用字串組裝就好，這個規模不需要模板引擎。"""
    MORE_NAV_ICON = "M5 5h5.5v5.5H5zM13.5 5H19v5.5h-5.5zM5 13.5h5.5V19H5zM13.5 13.5H19V19h-5.5z"
    # 盤前是獨立頁面，不能因為底部沒有專屬分頁就誤亮「今日」。
    active_nav = nav_active
    nav_items = [
        # 底部只留五格（今日／持股／主動ETF／選股／更多）；排行榜、產業地圖
        # 移到今日捷徑與「更多」頁的「常用」群組。
        ("/web/portfolio", "今日", "portfolio", "M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1z"),
        ("/web/positions", "持股", "positions", "M3 7.5A2.5 2.5 0 0 1 5.5 5h13A2.5 2.5 0 0 1 21 7.5v10a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5zM3 10h18M16 15h2"),
        ("/web/active-etf", "主動ETF", "active_etf", "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 12l5-5"),
        ("/web/workbench", "選股", "screener", "M10.8 18a7.2 7.2 0 1 1 0-14.4 7.2 7.2 0 0 1 0 14.4zM16 16l5 5"),
    ]
    # 底部選單選中時換成實心圖示；頂部分頁列只用線條版。
    nav_fills = {
        "portfolio": "M10.9 3.2a1.7 1.7 0 0 1 2.2 0l7.3 6.4c.4.4.6.9.6 1.4v8.3c0 1-.8 1.7-1.7 1.7H15v-5.3c0-.6-.5-1-1-1h-4c-.6 0-1 .4-1 1V21H4.7c-1 0-1.7-.8-1.7-1.7V11c0-.5.2-1 .6-1.4z",
        "positions": "M5.5 4h13A3.5 3.5 0 0 1 22 7.5V8.8H2V7.5A3.5 3.5 0 0 1 5.5 4zM2 10.6h20v6.9a3.5 3.5 0 0 1-3.5 3.5h-13A3.5 3.5 0 0 1 2 17.5zM15 14.2a1.2 1.2 0 0 0 0 2.4h2.5a1.2 1.2 0 0 0 0-2.4z",
        "active_etf": "M12 2.5a9.5 9.5 0 1 0 0 19 9.5 9.5 0 0 0 0-19zm0 3.3a6.2 6.2 0 1 1 0 12.4 6.2 6.2 0 0 1 0-12.4zm0 3a3.2 3.2 0 1 0 0 6.4 3.2 3.2 0 0 0 0-6.4z",
        "screener": "M10.8 2.5a8.3 8.3 0 1 0 4.9 15l4.2 4.2a1.4 1.4 0 0 0 2-2l-4.2-4.2a8.3 8.3 0 0 0-6.9-13zm0 3a5.3 5.3 0 1 1 0 10.6 5.3 5.3 0 0 1 0-10.6z",
        "more": "M5 3.5h4.5A1.5 1.5 0 0 1 11 5v4.5A1.5 1.5 0 0 1 9.5 11H5a1.5 1.5 0 0 1-1.5-1.5V5A1.5 1.5 0 0 1 5 3.5zm9.5 0H19A1.5 1.5 0 0 1 20.5 5v4.5A1.5 1.5 0 0 1 19 11h-4.5A1.5 1.5 0 0 1 13 9.5V5a1.5 1.5 0 0 1 1.5-1.5zM5 13h4.5a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19v-4.5A1.5 1.5 0 0 1 5 13zm9.5 0H19a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5h-4.5A1.5 1.5 0 0 1 13 19v-4.5a1.5 1.5 0 0 1 1.5-1.5z",
    }
    primary_nav_keys = {key for _, _, key, _ in nav_items}
    more_on = bool(active_nav and active_nav not in primary_nav_keys)

    def nav_link(href, label, key, icon_path, solid=False):
        selected = key == active_nav or (key == "more" and more_on)
        classes = "on" if selected else ""
        current = ' aria-current="page"' if selected else ""
        refresh = ' data-fresh-nav="1"' if href == "/web/portfolio" else ""
        accessible_label = "主動式 ETF" if key == "active_etf" else label
        fill = f'<path class="nav-solid" fill-rule="evenodd" d="{nav_fills[key]}"/>' if solid else ""
        return (f'<a href="{href}" class="{classes}"{current}{refresh} data-app-nav="1" data-app-nav-key="{key}" '
                f'aria-label="{accessible_label}"><svg class="app-nav-icon" viewBox="0 0 24 24" '
                f'aria-hidden="true"><path d="{icon_path}"/>{fill}</svg><span>{label}</span></a>')

    nav = ""
    if nav_active:
        nav = ('<nav class="top-nav" aria-label="主要導覽">'
               + "".join(nav_link(href, label, key, icon) for href, label, key, icon in nav_items)
               + nav_link("/web/more", "更多", "more", MORE_NAV_ICON)
               + "</nav>")

    # 主動ETF 的子分頁改成頁首下方的一排膠囊；底部永遠是同一組五格，不再整排換掉。
    def etf_chip(href, label, key, short):
        # 子選單：五顆等寬純文字按鈕。展開時顯示完整名稱，往下滑收進標題列時換成兩字短名。
        chip = nav_link(href, label, key, "").replace('<svg class="app-nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path d=""/></svg>', "")
        return chip.replace("<span>" + label + "</span>",
                            '<span class="etf-chip-l">' + label + '</span><span class="etf-chip-s" aria-hidden="true">' + short + "</span>", 1)
    shadow_nav_enabled = os.environ.get("SHADOW_FUNDS_V1", "").lower() in {"1", "true"}
    etf_chips = [
        etf_chip("/web/active-etf", "ETF 雷達", "active_etf", "雷達").replace('aria-label="主動式 ETF"', 'aria-label="ETF 雷達"'),
        etf_chip("/web/active-etf?view=reports", "操作日報", "etf_reports", "日報"),
        etf_chip("/web/active-etf?view=flows", "今日訊號", "etf_flows", "訊號"),
        etf_chip("/web/active-etf?view=lookup", "個股反查", "etf_lookup", "反查"),
    ]
    if shadow_nav_enabled:
        etf_chips.append(etf_chip("/web/active-etf?view=shadow", "影子基金", "etf_shadow", "影子"))
    etf_subnav = ""
    if nav_active and title != "登入台股 BOT":
        etf_subnav = ('<nav class="etf-subnav" data-etf-subnav data-etf-nav-group="etf" aria-label="主動式 ETF 分頁">'
                      '<div class="etf-subnav-track">' + "".join(etf_chips) + '</div></nav>')
    bottom_nav = ('<nav class="app-bottom-nav" data-etf-nav aria-label="主要導覽">'
                  + '<div class="bottom-inner" data-etf-nav-group="main">'
                  + "".join(nav_link(href, label, key, icon, solid=True) for href, label, key, icon in nav_items)
                  + nav_link("/web/more", "更多", "more", MORE_NAV_ICON, solid=True)
                  + '</div></nav>')

    # LINE WebView 偶爾不保留 cookie；導覽列也必須帶著有效 token，不能只有內容區帶。
    nav = preserve_web_token(nav)
    bottom_nav = preserve_web_token(bottom_nav)
    etf_subnav = preserve_web_token(etf_subnav)
    page_extra_css = WORKBENCH_ROUTE_CSS if title in WORKBENCH_PAGE_TITLES else ""
    workbench_route_link = ("" if title in WORKBENCH_PAGE_TITLES else
                            f'<link id="workbench-route-css" rel="stylesheet" media="not all" '
                            f'href="/assets/workbench-route.css?v={WORKBENCH_ROUTE_CSS_VERSION}">')
    # 未登入入口是獨立的註冊／登入頁，不顯示登入後的底部分頁或「綁定 Google」按鈕，避免新使用者誤以為已登入。
    if title == "登入台股 BOT":
        # 未登入入口不顯示任何登入後導覽元素；不能只靠視覺上縮小按鈕。
        nav = ""
        bottom_nav = ""
        etf_subnav = ""
        page_extra_css += "\n.auth-entry-page .app-header,.auth-entry-page .top-nav,.auth-entry-page .app-bottom-nav,.auth-entry-page .app-account-link{display:none!important}\n.auth-entry-page .wrap{padding-bottom:28px!important}\n.auth-entry-page #app-page-content{padding-top:0!important}"
    body = inject_csrf_inputs(body)
    body = preserve_web_token(body)
    page_back = ""
    if nav_active and nav_active not in primary_nav_keys and title != "更多":
        page_back = preserve_web_token(
            '<div class="page-back"><a href="#" data-history-back="1" aria-label="回上一頁">‹ 上一頁</a></div>')
    header_user = current_web_user()
    page_theme = get_web_ui_theme(header_user) if header_user and title != "登入台股 BOT" else "mist"
    # 右上角圖示不變；已登入的人讀到的是「我的帳號」，不能再寫註冊／登入。
    header_google_button = ""
    if title != "登入台股 BOT":
        if header_user:
            header_google_button = '<a class="app-account-link is-account" href="/web/settings" aria-label="我的帳號" title="我的帳號"><svg viewBox="0 0 48 48" role="img" aria-label="Google"><path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11a9.4 9.4 0 0 1-4.1 6.2v5.1h6.6c3.9-3.6 6.1-8.8 6.1-15z"/><path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.5-4.9l-6.6-5.1c-1.8 1.2-4.1 2-6.9 2-5.3 0-9.8-3.6-11.4-8.4H5.8v5.3A20 20 0 0 0 24 44z"/><path fill="#FBBC05" d="M12.6 27.6a12 12 0 0 1 0-7.2v-5.3H5.8a20 20 0 0 0 0 17.8z"/><path fill="#EA4335" d="M24 12.1c3 0 5.7 1 7.8 3.1l5.8-5.8C34.1 6.1 29.5 4 24 4A20 20 0 0 0 5.8 15.1l6.8 5.3c1.6-4.8 6.1-8.3 11.4-8.3z"/></svg><span class="app-account-settings-label">我的帳號</span></a>'
        else:
            header_google_button = (
                '<a class="app-account-link is-login" href="/auth/choose" aria-label="Google 登入／註冊" title="Google 登入／註冊">'
                '<svg viewBox="0 0 48 48" role="img" aria-label="Google">'
                '<path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11a9.4 9.4 0 0 1-4.1 6.2v5.1h6.6c3.9-3.6 6.1-8.8 6.1-15z"/>'
                '<path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.5-4.9l-6.6-5.1c-1.8 1.2-4.1 2-6.9 2-5.3 0-9.8-3.6-11.4-8.4H5.8v5.3A20 20 0 0 0 24 44z"/>'
                '<path fill="#FBBC05" d="M12.6 27.6a12 12 0 0 1 0-7.2v-5.3H5.8a20 20 0 0 0 0 17.8z"/>'
                '<path fill="#EA4335" d="M24 12.1c3 0 5.7 1 7.8 3.1l5.8-5.8C34.1 6.1 29.5 4 24 4A20 20 0 0 0 5.8 15.1l6.8 5.3c1.6-4.8 6.1-8.3 11.4-8.3z"/>'
                '</svg></a>'
            )
    from notification_center import BELL, HEADER_CSS, notification_scope
    if header_user and title != "登入台股 BOT":
        notice_current = ' aria-current="page"' if title == "通知台" else ""
        notice_link = preserve_web_token(
            f'<a class="app-notice-link" href="/web/notifications" data-app-nav="1" '
            f'data-notice-scope="{notification_scope(header_user)}" aria-label="通知台" title="通知台"{notice_current}>'
            f'{BELL}<span class="app-notice-dot" aria-hidden="true" hidden></span></a>')
        header_google_button = ('<div class="app-header-actions" role="group" aria-label="帳號與通知">'
                                + preserve_web_token(header_google_button) + notice_link + '</div>')
        page_extra_css += HEADER_CSS
    # 登入入口使用自己的編輯式 masthead，不輸出登入後的共用頁首／Google 綁定鈕。
    # 以 HTML 結構移除，比只靠 CSS 隱藏更可靠，也避免舊版樣式重新顯示。
    if title == "登入台股 BOT":
        header_html = ""
    else:
        header_html = f'''<header class="app-header">
  {page_back}
  {header_google_button}
  <div class="eyebrow">TAIWAN STOCK BOT</div>
  <h1>{title}</h1>
  <div class="dateline">{taiwan_now().strftime('%Y / %m / %d')}
    {'　' + user_name if user_name else ''}</div>
</header>'''

    # 路由專用的最後一層樣式放在共用視覺 CSS 之後，避免歷史全站 CSS 把顏色洗淡。
    late_page_css = ""
    if title == "設定":
        late_page_css += "\n/* Keep the shared page transition; only neutralize duplicate headers on mobile. */\n.app-header{animation:none!important;transform:none!important;opacity:1!important;}\n.app-header + .app-header{display:none!important;}\n"
    elif title == "排行榜" and "rank-situation" in body:
        late_page_css = r'''
/* v11: 排行榜閱讀性最後覆寫——深色字、無透明度、明確空白狀態。 */
body #app-page-content .rank-explainer,body #app-page-content .rank-explainer *{opacity:1!important;filter:none!important;text-shadow:none!important;visibility:visible!important;}
body #app-page-content .rank-explainer{color:#243D50!important;}
body #app-page-content .rank-explainer-summary-title{color:#172F42!important;-webkit-text-fill-color:#172F42!important;font-weight:950!important;}
body #app-page-content .rank-explainer-summary-lead,body #app-page-content .rank-explainer-lead,body #app-page-content .rank-explainer-periods span,body #app-page-content .rank-explainer-metrics ul,body #app-page-content .rank-explainer-bottom{color:#314B5E!important;-webkit-text-fill-color:#314B5E!important;font-weight:700!important;}
body #app-page-content .rank-explainer-periods b,body #app-page-content .rank-explainer-metrics>b,body #app-page-content .rank-explainer-metrics strong,body #app-page-content .rank-explainer-bottom b{color:#173C55!important;-webkit-text-fill-color:#173C55!important;font-weight:950!important;}
body #app-page-content .rank-explainer-toggle{background:#E2EDF3!important;color:#214E6B!important;-webkit-text-fill-color:#214E6B!important;border:1px solid #C3D5E1!important;font-weight:950!important;}
body #app-page-content .rank-situation{color:#1E394D!important;background:linear-gradient(145deg,#FFFFFF 0%,#F0F5F8 100%)!important;border-color:#BACDD9!important;}
body #app-page-content .rank-situation-title h2{color:#17364B!important;-webkit-text-fill-color:#17364B!important;}
body #app-page-content .rank-situation-badge{color:#173E56!important;-webkit-text-fill-color:#173E56!important;background:#E3EDF4!important;border-color:#B9D0DE!important;}
body #app-page-content .rank-situation .rank-situation-panel{opacity:1!important;filter:none!important;background:#F8FAFC!important;border:1px solid #C5D4DE!important;}
body #app-page-content .rank-situation .rank-situation-empty{display:block!important;box-sizing:border-box!important;margin:0!important;padding:16px!important;background:#F1F6F9!important;border:1px solid #C5D5DF!important;border-radius:13px!important;color:#2A4355!important;-webkit-text-fill-color:#2A4355!important;opacity:1!important;filter:none!important;font-size:14px!important;line-height:1.9!important;font-weight:750!important;}
body #app-page-content .rank-situation .rank-situation-empty .rank-state-title{display:block!important;margin:0 0 5px!important;color:#17364B!important;-webkit-text-fill-color:#17364B!important;font-size:15px!important;line-height:1.6!important;font-weight:950!important;}
body #app-page-content .rank-situation .rank-situation-empty .rank-state-copy{display:block!important;margin:0!important;padding:0!important;background:transparent!important;border:0!important;color:#2A4355!important;-webkit-text-fill-color:#2A4355!important;opacity:1!important;filter:none!important;font-size:13px!important;line-height:1.9!important;font-weight:750!important;}
body #app-page-content .rank-situation .rank-situation-empty .rank-state-copy b,body #app-page-content .rank-situation .rank-situation-empty .rank-state-copy strong{color:#17364B!important;-webkit-text-fill-color:#17364B!important;font-weight:950!important;}
body #app-page-content .rank-tabs button{color:#233E52!important;-webkit-text-fill-color:#233E52!important;font-weight:900!important;}
body #app-page-content .rank-switch-note{color:#24483F!important;-webkit-text-fill-color:#24483F!important;background:#E8F2EE!important;border:1px solid #B7D0C7!important;opacity:1!important;font-size:13px!important;font-weight:850!important;line-height:1.8!important;padding:12px 14px!important;border-radius:0 12px 12px 0!important;}
body #app-page-content .rank-source-note,body #app-page-content .rank-list-caption{color:#455F72!important;-webkit-text-fill-color:#455F72!important;opacity:1!important;font-weight:750!important;}
body #app-page-content .rank-card .name,body #app-page-content .rank-card .rank-meta,body #app-page-content .rank-card .rank-meta span,body #app-page-content .rank-card .rank-movement,body #app-page-content .rank-card .rank-private{color:#3C5365!important;-webkit-text-fill-color:#3C5365!important;opacity:1!important;}
body #app-page-content .rank-card .rank-number,body #app-page-content .rank-card .rank-return{font-weight:950!important;}
'''

    # 手機頁首不要固定在安全區上方；讓整個 masthead 隨頁面自然滑走。
    # 固定頁首在 iOS 瀏海／LINE WebView 內會蓋住正在閱讀的首頁內容。
    if nav_active:
        late_page_css += r'''
@media(max-width:699px){
  body .wrap{padding-top:12px!important}
  body .app-header,body header.app-header{position:relative!important;inset:auto!important;width:100%!important;max-width:760px!important;margin:0 auto 10px!important;padding-top:calc(env(safe-area-inset-top,0px) + 10px)!important;z-index:1!important;transform:none!important}
  body .app-header .page-back{position:relative!important;inset:auto!important;display:block!important;margin:0 0 8px!important}
  body .app-header .app-account-link{top:calc(env(safe-area-inset-top,0px) + 10px)!important}
  body .app-bottom-nav .bottom-inner{grid-template-columns:repeat(5,minmax(0,1fr))!important;gap:2px!important}
}
'''

    return link_shell_blocks(f"""<!DOCTYPE html>
<html lang="zh-Hant" data-ui-theme="{page_theme}"><head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="{'#F3EEE3' if title == '登入台股 BOT' else WEB_UI_THEMES[page_theme]['page']}">
<meta name="stockbot-ui-version" content="v2-template-refactor">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="台股 BOT">
<link rel="manifest" href="/web/manifest.json">
<link rel="apple-touch-icon" sizes="180x180" href="/static/apple-touch-icon-180.png?v=4">
{IOS_SPLASH_LINKS}
<script src="/static/haptics.js?v=19" defer></script>
<script src="/static/push-keeper.js?v=2" defer></script>
<title>{title}｜台股 BOT</title>
<style>@layer sbhome;</style><style>@layer todaytop,sbstyle;</style>
<!--shell:css:base--><style>{BASE_CSS}</style><!--/shell-->
<style>{page_extra_css}</style>
{workbench_route_link}
<!--shell:css:visual--><style id="global-visual-refresh-v236">{GLOBAL_VISUAL_CSS}</style><!--/shell-->
<style id="v12-final-page-overrides">{late_page_css}</style>
<!--shell:css:late--><style id="v274-visual-only-polish">{VISUAL_ONLY_POLISH_CSS}</style>
<style id="visual-refresh-v234">
/* V234 VISUAL-ONLY REFRESH
   Only presentation overrides: no data, calculations, routes, event handlers or DOM behavior changed. */
:root {{
  --paper:#F3F6FA !important;
  --paper-2:#EAF0F6 !important;
  --card:#FFFFFF !important;
  --ink:#172B40 !important;
  --ink-soft:#52697E !important;
  --ink-faint:#7F91A4 !important;
  --rule:#D9E3EC !important;
  --sep:#E8EEF4 !important;
  --up:#D83D35 !important;
  --down:#0B8758 !important;
  --brass:#356B91 !important;
  --brass-2:#78A7CC !important;
  --hero:#172B40 !important;
  --hero-soft:#254968 !important;
  --gold:#C79A45 !important;
  --radius:16px !important;
}}
html {{ background:#F3F6FA !important; }}
body {{ background:#F3F6FA !important; color:#172B40 !important; }}
.wrap {{ max-width:760px !important; }}
.app-header {{ border-bottom:1px solid #DCE5EE !important; }}
.app-header .eyebrow, header .eyebrow {{ color:#47779F !important; letter-spacing:.19em !important; font-weight:850 !important; }}
.app-header h1, header h1 {{ color:#172B40 !important; letter-spacing:-.025em !important; font-weight:850 !important; }}
.app-header .dateline, header .dateline {{ color:#71859A !important; }}
.card,.panel,.section-card,.stat-card,.position-card,.holding-card,.leaderboard-card,.trade-card,
.daily-card,.more-group,.rank-spotlight,.chips-section,.position-journal,.position-history,
.review-details,.portfolio-chart-card,.contribution-card,.rank-situation,.exright-card {{
  background:#FFFFFF !important;
  border:1px solid #DCE5EE !important;
  border-radius:16px !important;
  box-shadow:0 4px 16px rgba(23,43,64,.045) !important;
}}
.section-head {{ border-left-color:#477DA5 !important; padding-left:12px !important; }}
.section-head h2,.daily-section-title,.position-journal-head h2,.position-history-head h2 {{ color:#1A3550 !important; font-weight:800 !important; }}
.section-note,.muted,.help-text {{ color:#647A90 !important; }}
.tabs a,.tab-button,.filter-chip {{ background:#EAF1F7 !important; color:#3D5D79 !important; border:1px solid #D8E4EE !important; border-radius:10px !important; box-shadow:none !important; }}
.tabs a.on,.tab-button.active,.filter-chip.active {{ background:#356B91 !important; color:#FFFFFF !important; border-color:#356B91 !important; }}
button,.btn {{ border-radius:11px !important; font-weight:750 !important; box-shadow:0 2px 7px rgba(31,73,105,.10) !important; }}
input,select,textarea {{ background:#FFFFFF !important; color:#172B40 !important; border-color:#CBD9E6 !important; border-radius:9px !important; }}
input:focus,select:focus,textarea:focus {{ outline:2px solid rgba(53,107,145,.20) !important; border-color:#356B91 !important; }}
.callout,.daily-complete-sync,.app-fragment-status,.position-journal-note,.position-history-note {{ background:#F5F9FC !important; border-color:#DCE7F0 !important; color:#52697E !important; }}
/* Today: consistent navy-blue hero instead of a separate orange/brown theme. */
.daily-hero,.daily-fast-hero,.daily-fast-hero-copy {{
  background:linear-gradient(135deg,#173B5C 0%,#245E88 62%,#477FA6 100%) !important;
  color:#FFFFFF !important;
  border-radius:18px !important;
  box-shadow:0 8px 22px rgba(23,59,92,.14) !important;
}}
.daily-hero .eyebrow,.daily-fast-hero .eyebrow,.daily-fast-hero-copy .eyebrow {{ color:#DCECF8 !important; }}
.daily-fast-finance-visual {{ background:radial-gradient(circle at 78% 20%,rgba(89,164,213,.22),transparent 34%),linear-gradient(135deg,#173B5C 0%,#245E88 62%,#477FA6 100%) !important; }}
.daily-fast-panel {{ border-color:rgba(53,107,145,.18) !important; background:rgba(255,255,255,.08) !important; }}
.daily-fast-panel-title {{ border-color:rgba(255,255,255,.18) !important; }}
.daily-fast-panel-title b,.daily-fast-panel-title a,.daily-fast-panel-title span {{ color:#F3F8FC !important; }}
.daily-fast-quote {{ border-color:#DCE7F0 !important; background:#F6F9FC !important; }}
.daily-hero p,.daily-fast-hero p,.daily-fast-hero-copy p {{ color:#EEF6FC !important; }}
.market-strip,.daily-fast-summary-stack,.daily-fast-panel {{ border-radius:14px !important; }}
.daily-fast-panel,.market-strip .market-tile,.market-summary,.portfolio-summary,.summary-grid .summary-item {{ box-shadow:none !important; }}
/* Financial numbers: preserve Taiwan-market red-up / green-down semantics. */
.up,.positive,.gain,.is-up {{ color:#D83D35 !important; }}
.down,.negative,.loss,.is-down {{ color:#0B8758 !important; }}
.flat,.neutral {{ color:#7F91A4 !important; }}
.num,.price,.chg,.rank-return,.history-return,.position-journal-cell b,.position-journal-pnl {{
  font-variant-numeric:tabular-nums !important;
  font-feature-settings:"tnum" 1 !important;
}}
/* Holdings and operation journal: clean dividers, less nested-box appearance. */
.position-card,.position-fast-card,.stock-card,.stock-row,.quote-card,.watch-card {{ border-radius:14px !important; box-shadow:0 2px 10px rgba(23,43,64,.035) !important; }}
.position-journal,.position-history {{ overflow:hidden !important; }}
.position-journal-head,.position-history-head {{ background:#FFFFFF !important; border-bottom:1px solid #E5ECF2 !important; }}
.position-journal-note,.position-journal-category,.position-journal-table-head,.position-history-table-head {{ background:#F5F8FB !important; }}
.position-journal-row,.position-history-row,.stock-group {{ border-color:#E5ECF2 !important; }}
.position-journal-badge {{ border-radius:999px !important; }}
/* Trend chart: light canvas, clearer series contrast, without changing SVG/data/interaction. */
.portfolio-chart-card,.chart-card,.chart-panel {{ background:#FFFFFF !important; border-radius:16px !important; }}
.trend-chart,.trend-chart-viewport,.trend-chart-inner,.portfolio-trend-wrap {{ background:#F9FBFD !important; border-radius:12px !important; }}
.portfolio-trend-svg .grid {{ stroke:#E2EAF1 !important; }}
.portfolio-trend-svg .zero {{ stroke:#8FA1B1 !important; }}
.portfolio-trend-svg .tick,.portfolio-trend-svg .date {{ fill:#657B90 !important; }}
/* Workbench: keep dense research data readable, but reduce visual noise. */
.wb-stock-card,.wb-result-card,.wb-card,.watchlist-card {{ border-color:#DCE5EE !important; border-radius:14px !important; box-shadow:0 2px 9px rgba(23,43,64,.035) !important; }}
.wb-stock-card:hover,.wb-result-card:hover,.wb-card:hover,.watchlist-card:hover {{ box-shadow:0 5px 15px rgba(23,43,64,.07) !important; }}
.wb-chip-chart-host,.chips-inline-chart,.chips-chart-view,.chips-chart-wrap {{ border-color:#DFE8F0 !important; background:#FAFCFE !important; }}
.wb-chip-chart-btn,.chips-chart-tab {{ background:#F1F6FA !important; color:#365B7A !important; border-color:#D7E3ED !important; }}
.wb-chip-chart-tab.active {{ background:#356B91 !important; color:#FFFFFF !important; border-color:#356B91 !important; }}
/* Leaderboard: reserve gold for the champion and keep the rest of the page neutral. */
.rank-card {{ border-color:#DCE5EE !important; border-radius:14px !important; background:#FFFFFF !important; box-shadow:0 2px 10px rgba(23,43,64,.035) !important; }}
.rank-card.rank-champion {{ border-color:#D8B96F !important; background:linear-gradient(135deg,#FFF9E8 0%,#F9EFD5 100%) !important; box-shadow:0 6px 18px rgba(137,103,40,.11) !important; }}
.rank-card.rank-champion:before {{ border-color:rgba(181,137,43,.28) !important; }}
.rank-card:not(.rank-champion) .rank-return {{ color:#D83D35 !important; }}
.history-period {{ border-color:#DCE5EE !important; border-radius:14px !important; background:#FFFFFF !important; }}
.history-period-head {{ background:#EDF3F8 !important; border-color:#DCE5EE !important; }}
.history-rank-row {{ border-color:#E8EEF4 !important; }}
.history-more, .history-more summary {{ color:#356B91 !important; }}
/* Bottom navigation: clearer selected state and restrained glass effect. */
.app-bottom-nav {{ border-top:1px solid rgba(216,227,237,.96) !important; box-shadow:0 -6px 22px rgba(23,43,64,.055) !important; }}
.app-bottom-nav a.on,.bottom-inner a.on {{ color:#285E8C !important; background:#EAF2F9 !important; border:1px solid #D8E7F3 !important; }}
/* Respect reduced-motion preferences and avoid decorative movement affecting usability. */
@media (prefers-reduced-motion:reduce) {{ *,*::before,*::after {{ animation-duration:.01ms !important; transition-duration:.01ms !important; scroll-behavior:auto !important; }} }}


/* V239: visibility, mobile grid and contrast fixes only. Keep DOM, data and handlers intact. */
.app-header, header.app-header {{
  background: #F5F8FC !important;
  background-image: none !important;
  color: #172B40 !important;
  border: 0 !important;
  border-bottom: 2px solid #BFD4E4 !important;
  border-radius: 0 0 14px 14px !important;
  box-shadow: 0 5px 16px rgba(23,43,64,.09) !important;
  -webkit-backdrop-filter: none !important;
  backdrop-filter: none !important;
}}
.app-header .eyebrow, header .eyebrow {{
  color: #245B82 !important;
  font-size: 11px !important;
  font-weight: 950 !important;
  letter-spacing: .11em !important;
  line-height: 1.3 !important;
  text-shadow: none !important;
}}
.app-header h1, header h1 {{
  color: #172B40 !important;
  font-size: clamp(29px, 7.2vw, 34px) !important;
  font-weight: 950 !important;
  line-height: 1.12 !important;
  letter-spacing: -.025em !important;
  overflow-wrap: normal !important;
  word-break: keep-all !important;
  text-shadow: none !important;
}}
.app-header .dateline, header .dateline {{
  color: #526B81 !important;
  font-size: 13px !important;
  font-weight: 800 !important;
  line-height: 1.3 !important;
}}
.app-header .page-back a, header .page-back a {{
  color: #245B82 !important;
  background: #E8F1F7 !important;
  border: 1px solid #CADCE9 !important;
  box-shadow: none !important;
}}
@media (max-width: 699px) {{
  .app-header {{
    padding-top: max(60px, calc(env(safe-area-inset-top, 0px) + 12px)) !important;
    padding-bottom: 12px !important;
  }}
  .wrap {{
    padding-top: max(166px, calc(env(safe-area-inset-top, 0px) + 124px)) !important;
    padding-bottom: calc(104px + env(safe-area-inset-bottom, 0px)) !important;
  }}
  #app-page-content {{ padding-top: 0 !important; }}
}}

/* Home hero is dark on purpose, so every heading/body line inside it must be light. */
.daily-hero, .daily-fast-hero, .daily-fast-hero-copy {{ color: #FFFFFF !important; }}
.daily-hero .eyebrow, .daily-fast-hero .eyebrow, .daily-fast-hero-copy .eyebrow {{
  color: #DCEAF5 !important;
  font-weight: 900 !important;
  text-shadow: none !important;
}}
.daily-hero h1, .daily-fast-hero h1, .daily-fast-hero h2,
.daily-fast-hero-copy h1, .daily-hero h2 {{
  color: #FFFFFF !important;
  font-weight: 950 !important;
  text-shadow: none !important;
}}
.daily-hero > p, .daily-fast-hero > p, .daily-fast-hero-copy > p {{
  color: #E8F2F9 !important;
  font-weight: 650 !important;
  text-shadow: none !important;
}}
.daily-hero .hero-rank-panel, .daily-hero .hero-summary-panel {{
  background: #FFFFFF !important;
  border: 1px solid #D5E1EB !important;
  color: #172B40 !important;
}}
.daily-hero .hero-summary-panel-head b {{ color: #173B59 !important; }}
.daily-hero .hero-summary-panel-head a {{ color: #246A98 !important; }}
.daily-hero .hero-rank-panel .rank-mini {{
  min-width: 0 !important;
  padding: 9px 10px !important;
  border: 1px solid #DCE6EE !important;
  border-radius: 10px !important;
  background: #F3F7FA !important;
}}
.daily-hero .hero-rank-panel .rank-mini span,
.daily-hero .hero-rank-panel .rank-mini small {{
  color: #526B81 !important;
  font-size: 10.5px !important;
  line-height: 1.4 !important;
  font-weight: 750 !important;
}}
.daily-hero .hero-rank-panel .rank-mini b {{
  color: #172B40 !important;
  font-size: 19px !important;
  font-weight: 950 !important;
}}
.daily-hero .hero-rank-panel .rank-mini em {{ color: #526B81 !important; font-weight: 800 !important; }}
.daily-hero .hero-rank-panel .rank-mini em.up {{ color: #D83D35 !important; }}
.daily-hero .hero-rank-panel .rank-mini em.down {{ color: #078451 !important; }}
.daily-hero .hero-quote-panel {{
  background: rgba(255,255,255,.09) !important;
  border-color: rgba(255,255,255,.24) !important;
}}
.daily-hero .hero-quote-text {{ color: #F5FAFD !important; }}

/* Screener: the old span-two-column rule conflicted with the new grid areas and squeezed text. */
@media (max-width: 699px) {{
  .wb-shell, .wb-table, .wb-row-wrap, .wb-row {{
    box-sizing: border-box !important;
    width: 100% !important;
    max-width: 100% !important;
    min-width: 0 !important;
  }}
  .wb-table {{ overflow: visible !important; }}
  .wb-row-wrap {{ overflow: hidden !important; }}
  .wb-row.wb-rich-row {{
    position: relative !important;
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) !important;
    grid-template-areas: "main main" "price score" "institutional signal" !important;
    align-items: start !important;
    gap: 10px 12px !important;
    padding: 14px !important;
    overflow: visible !important;
  }}
  .wb-row.wb-rich-row > .wb-row-main {{
    grid-area: main !important;
    grid-column: 1 / -1 !important;
    grid-row: 1 !important;
    display: block !important;
    box-sizing: border-box !important;
    width: 100% !important;
    max-width: 100% !important;
    min-width: 0 !important;
    padding: 0 26px 0 0 !important;
    margin: 0 !important;
    white-space: normal !important;
    overflow: visible !important;
    overflow-wrap: anywhere !important;
  }}
  .wb-row.wb-rich-row > .wb-row-main .wb-name {{
    display: block !important;
    max-width: 100% !important;
    white-space: normal !important;
    overflow: visible !important;
    overflow-wrap: anywhere !important;
    word-break: normal !important;
    line-height: 1.28 !important;
    font-size: 19px !important;
  }}
  .wb-row.wb-rich-row > .wb-row-main .wb-industry,
  .wb-row.wb-rich-row > .wb-row-main .wb-fact-line,
  .wb-row.wb-rich-row > .wb-row-main .wb-tag,
  .wb-row.wb-rich-row > .wb-row-main .wb-radar-rank,
  .wb-row.wb-rich-row > .wb-row-main .wb-high-status,
  .wb-row.wb-rich-row > .wb-row-main .wb-breakout,
  .wb-row.wb-rich-row > .wb-row-main .wb-macd,
  .wb-row.wb-rich-row > .wb-row-main .wb-chase-warning {{
    max-width: 100% !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
    word-break: normal !important;
  }}
  .wb-row.wb-rich-row > .wb-price-block {{
    grid-area: price !important;
    grid-column: 1 !important;
    grid-row: 2 !important;
    display: flex !important;
    align-items: baseline !important;
    justify-content: flex-start !important;
    flex-wrap: wrap !important;
    min-width: 0 !important;
    width: 100% !important;
    max-width: 100% !important;
    margin: 0 !important;
    text-align: left !important;
    white-space: normal !important;
  }}
  .wb-row.wb-rich-row > .wb-score-block {{
    grid-area: score !important;
    grid-column: 2 !important;
    grid-row: 2 !important;
    display: flex !important;
    flex-direction: column !important;
    align-items: flex-end !important;
    justify-self: stretch !important;
    min-width: 0 !important;
    width: 100% !important;
    max-width: 100% !important;
    margin: 0 !important;
    text-align: right !important;
    overflow-wrap: anywhere !important;
  }}
  .wb-row.wb-rich-row > .wb-score-block .wb-score-parts {{
    max-width: 100% !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
    word-break: normal !important;
    line-height: 1.45 !important;
  }}
  .wb-row.wb-rich-row > .wb-institutional {{
    grid-area: institutional !important;
    grid-column: 1 !important;
    grid-row: 3 !important;
    display: flex !important;
    flex-direction: column !important;
    align-items: flex-start !important;
    justify-self: stretch !important;
    min-width: 0 !important;
    width: 100% !important;
    max-width: 100% !important;
    font-size: 12px !important;
    line-height: 1.35 !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
  }}
  .wb-row.wb-rich-row > .wb-signal {{
    grid-area: signal !important;
    grid-column: 2 !important;
    grid-row: 3 !important;
    display: flex !important;
    flex-direction: column !important;
    align-items: flex-end !important;
    justify-self: stretch !important;
    min-width: 0 !important;
    width: 100% !important;
    max-width: 100% !important;
    font-size: 12px !important;
    line-height: 1.35 !important;
    text-align: right !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
  }}
  .wb-row.wb-rich-row > span:last-child {{
    position: absolute !important;
    top: 10px !important;
    right: 12px !important;
    grid-area: auto !important;
    grid-column: auto !important;
    grid-row: auto !important;
    justify-self: auto !important;
    align-self: auto !important;
    pointer-events: none !important;
  }}
  .wb-row.wb-rich-row .wb-small,
  .wb-row.wb-rich-row .wb-code,
  .wb-row.wb-rich-row .wb-industry,
  .wb-row.wb-rich-row .wb-fact-line {{
    color: #4E657B !important;
    font-weight: 650 !important;
  }}
}}

/* Leaderboard: preserve full nicknames and match text contrast to each surface. */
.rank-situation {{
  background: #FFFFFF !important;
  border-color: #D5E1EB !important;
  color: #172B40 !important;
  box-shadow: 0 5px 18px rgba(20,48,75,.055) !important;
}}
.rank-situation h2, .rank-situation h3, .rank-situation b,
.rank-situation strong, .rank-situation .rank-situation-title {{ color: #172B40 !important; }}
.rank-situation small, .rank-situation span, .rank-situation p,
.rank-situation .rank-situation-sub {{ color: #526B81 !important; }}
.rank-situation .rank-situation-panel,
.rank-situation .rank-situation-item {{
  background: #F3F7FA !important;
  border-color: #D8E4ED !important;
  color: #172B40 !important;
}}
.rank-situation .rank-situation-panel *,
.rank-situation .rank-situation-item * {{ color: #526B81 !important; }}
.rank-situation .rank-situation-panel b,
.rank-situation .rank-situation-item b,
.rank-situation .rank-situation-panel strong,
.rank-situation .rank-situation-item strong {{ color: #172B40 !important; }}
.rank-situation .up, .rank-situation .positive {{ color: #D83D35 !important; }}
.rank-situation .down, .rank-situation .negative {{ color: #078451 !important; }}
.rank-card.rank-champion {{
  background: linear-gradient(140deg, #143852 0%, #205779 100%) !important;
  color: #FFFFFF !important;
  border-color: #C9A653 !important;
  border-top: 4px solid #D7B564 !important;
  box-shadow: 0 10px 25px rgba(20,56,82,.16) !important;
}}
.rank-card.rank-champion .name,
.rank-card.rank-champion .rank-number {{ color: #FFFFFF !important; }}
.rank-card.rank-champion .rank-meta,
.rank-card.rank-champion .rank-movement,
.rank-card.rank-champion .rank-meta span,
.rank-card.rank-champion .rank-meta em {{ color: #DCEAF5 !important; }}
.rank-card.rank-champion .rank-return.up {{ color: #FFB0A8 !important; }}
.rank-card.rank-champion .rank-return.down {{ color: #7BE2B7 !important; }}
.rank-card.rank-champion .rank-return.flat {{ color: #E5EFF6 !important; }}
.rank-card.rank-champion .rank-honour {{
  background: linear-gradient(180deg,#FFFFFF,#F7F9FB) !important;
  border-color: #E3D2A8 !important;
  color: #755821 !important;
}}
.rank-card.rank-champion .rank-honour b {{ color: #755821 !important; }}
.rank-card.rank-champion .rank-honour small {{ color: #7D6A48 !important; }}
.rank-card:not(.rank-champion) .rank-row-main {{
  display: grid !important;
  grid-template-columns: 30px minmax(0,1fr) auto !important;
  align-items: start !important;
  gap: 8px !important;
}}
.rank-card:not(.rank-champion) .name {{
  display: block !important;
  min-width: 0 !important;
  max-width: 100% !important;
  white-space: normal !important;
  overflow: visible !important;
  text-overflow: clip !important;
  overflow-wrap: anywhere !important;
  word-break: normal !important;
  line-height: 1.32 !important;
  font-size: 16px !important;
  color: #172F46 !important;
}}
.rank-card:not(.rank-champion) .rank-return {{
  font-size: clamp(17px,4.5vw,21px) !important;
  line-height: 1.12 !important;
  white-space: nowrap !important;
}}
.rank-card .rank-meta {{
  min-width: 0 !important;
  flex-wrap: wrap !important;
  line-height: 1.5 !important;
}}
.rank-card .rank-meta span {{ white-space: normal !important; overflow-wrap: anywhere !important; }}
.rank-card .rank-meta, .rank-card .rank-detail, .rank-card .rank-private {{ color: #526B81 !important; }}
.rank-card:not(.rank-champion) .rank-movement {{
  grid-column: 2 / -1 !important;
  justify-self: start !important;
  margin: 0 !important;
  white-space: normal !important;
}}
@media (max-width: 390px) {{
  .rank-card:not(.rank-champion) {{ padding: 13px 11px !important; }}
  .rank-card:not(.rank-champion) .rank-row-main {{ grid-template-columns: 29px minmax(0,1fr) auto !important; gap: 6px !important; }}
  .rank-card:not(.rank-champion) .name {{ font-size: 15px !important; }}
}}

/* Chart: keep the portfolio area subtle so it cannot cover the benchmark line. */
.portfolio-trend-svg .port-area {{
  fill: #4D8BB5 !important;
  fill-opacity: .10 !important;
  stroke: none !important;
  opacity: 1 !important;
}}
.portfolio-trend-svg .port-line {{ stroke: #1E6B9D !important; stroke-width: 4.5 !important; filter: none !important; }}
.portfolio-trend-svg .market-line {{ stroke: #8799A8 !important; stroke-width: 2.8 !important; stroke-dasharray: 7 6 !important; }}
.portfolio-trend-svg .grid {{ stroke: #E0E9F0 !important; }}
.portfolio-trend-svg .tick, .portfolio-trend-svg .date {{ fill: #536C81 !important; font-weight: 800 !important; }}

/* Global legibility: keep supporting text readable without making every paragraph ultra-bold. */
.section-note, .muted, .help-text, .section-subtitle,
#app-page-content small, #app-page-content .muted {{ color: #536B81 !important; }}
.app-bottom-nav, .bottom-nav {{ background: #FFFFFF !important; opacity: 1 !important; }}


/* V240: visible benchmark line + portfolio privacy toggle + champion details */
.home-metric-heading {{
  display:flex !important; align-items:center !important; justify-content:space-between !important;
  gap:8px !important; min-width:0 !important;
}}
.home-metric-main .home-metric-heading small {{
  color:#526B81 !important; font-size:13px !important; font-weight:900 !important; line-height:1.35 !important;
}}
.home-privacy-toggle {{
  display:inline-flex !important; align-items:center !important; justify-content:center !important;
  width:38px !important; height:38px !important; min-width:38px !important; min-height:38px !important;
  flex:0 0 38px !important; margin:-4px -4px 0 0 !important; padding:0 !important;
  border:1px solid #C7D9E7 !important; border-radius:11px !important;
  background:#EAF2F8 !important; color:#245B82 !important; box-shadow:none !important;
  -webkit-tap-highlight-color:transparent !important; cursor:pointer !important;
}}
.home-privacy-toggle svg {{
  display:block !important; width:20px !important; height:20px !important; fill:none !important;
  stroke:currentColor !important; stroke-width:1.9 !important; stroke-linecap:round !important; stroke-linejoin:round !important;
  pointer-events:none !important;
}}
.home-privacy-toggle .eye-closed {{ display:none !important; }}
.home-metric-main.is-privacy-hidden .home-privacy-toggle {{ background:#DCE9F3 !important; color:#173F5D !important; border-color:#ADC6D9 !important; }}
.home-metric-main.is-privacy-hidden .home-privacy-toggle .eye-open {{ display:none !important; }}
.home-metric-main.is-privacy-hidden .home-privacy-toggle .eye-closed {{ display:block !important; }}
.home-metric-main [data-home-sensitive] {{ font-variant-numeric:tabular-nums !important; overflow-wrap:normal !important; word-break:normal !important; }}
.home-metric-main.is-privacy-hidden b[data-home-sensitive],
.home-metric-main.is-privacy-hidden em [data-home-sensitive] {{ letter-spacing:.12em !important; color:#244B68 !important; }}
.home-metric-main em {{ line-height:1.45 !important; }}
@media (max-width:390px) {{
  .home-privacy-toggle {{ width:36px !important; height:36px !important; min-width:36px !important; min-height:36px !important; flex-basis:36px !important; }}
}}

/* The index line is intentionally a contrasting dashed navy, not the low-contrast gray used before. */
.portfolio-trend-svg .market-line-halo {{
  fill:none !important; stroke:#FFFFFF !important; stroke-width:9 !important; stroke-dasharray:10 6 !important;
  stroke-linecap:round !important; stroke-linejoin:round !important; vector-effect:non-scaling-stroke !important;
  opacity:1 !important; pointer-events:none !important;
}}
.portfolio-trend-svg .market-line {{
  fill:none !important; stroke:#304F69 !important; stroke-width:4.2 !important; stroke-dasharray:10 6 !important;
  stroke-linecap:round !important; stroke-linejoin:round !important; vector-effect:non-scaling-stroke !important;
  opacity:1 !important; pointer-events:none !important;
}}
.portfolio-trend-svg .market-endpoint-marker {{
  display:inline !important; fill:#304F69 !important; stroke:#FFFFFF !important; stroke-width:3 !important;
  vector-effect:non-scaling-stroke !important; pointer-events:none !important;
}}
.portfolio-trend-svg .market-end rect {{ fill:#304F69 !important; stroke:#FFFFFF !important; stroke-width:2 !important; }}
.portfolio-trend-svg .market-end text {{ fill:#FFFFFF !important; font-weight:950 !important; }}
.portfolio-trend-legend i.market {{
  display:inline-block !important; width:25px !important; height:4px !important; border-radius:0 !important;
  background:repeating-linear-gradient(90deg,#304F69 0 8px,transparent 8px 12px) !important;
}}
.portfolio-trend-stat.market-stat {{
  background:#F2F7FB !important; border:1px solid #CBDCE9 !important; border-radius:12px !important;
}}
.portfolio-trend-stat.market-stat small {{ color:#526B81 !important; font-weight:850 !important; }}
.portfolio-trend-stat.market-stat strong.market {{ color:#304F69 !important; font-weight:950 !important; }}

/* Champion holdings are real dashboard tiles below the disclosure, not a plain text paragraph. */
.rank-card.rank-champion .rank-detail {{ display:block !important; margin-top:13px !important; min-width:0 !important; }}
.rank-card.rank-champion .rank-detail > summary {{
  display:flex !important; align-items:center !important; justify-content:space-between !important; gap:10px !important;
  min-height:44px !important; box-sizing:border-box !important; padding:11px 13px !important;
  border:1px solid rgba(255,255,255,.22) !important; border-radius:12px !important;
  background:rgba(255,255,255,.10) !important; color:#FFFFFF !important;
  font-size:14px !important; font-weight:950 !important; line-height:1.35 !important; cursor:pointer !important;
  list-style:none !important; -webkit-tap-highlight-color:transparent !important;
}}
.rank-card.rank-champion .rank-detail > summary::-webkit-details-marker {{ display:none !important; }}
.rank-card.rank-champion .rank-detail > summary::after {{ content:'＋'; font-size:18px !important; line-height:1 !important; color:#E3C77E !important; flex:0 0 auto !important; }}
.rank-card.rank-champion .rank-detail[open] > summary::after {{ content:'－'; }}
.rank-card.rank-champion .rank-detail-body {{
  display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:9px !important;
  margin:10px 0 2px !important; padding:0 !important; min-width:0 !important; border:0 !important;
  background:transparent !important; color:#FFFFFF !important;
}}
.rank-card.rank-champion .rank-detail-body > span {{
  display:flex !important; flex-direction:column !important; align-items:flex-start !important; justify-content:flex-start !important;
  gap:5px !important; box-sizing:border-box !important; min-width:0 !important; min-height:82px !important;
  padding:11px 12px !important; border:1px solid rgba(255,255,255,.18) !important; border-radius:12px !important;
  background:rgba(255,255,255,.085) !important; color:#F2F7FB !important;
  font-size:13px !important; font-weight:850 !important; line-height:1.4 !important;
  white-space:normal !important; overflow-wrap:anywhere !important; word-break:normal !important;
}}
.rank-card.rank-champion .rank-detail-body > span:first-child {{ border-left:3px solid #D9B86C !important; }}
.rank-card.rank-champion .rank-detail-body > span em {{
  display:block !important; color:#BDD4E4 !important; font-size:11px !important; font-style:normal !important;
  font-weight:900 !important; line-height:1.35 !important; letter-spacing:.01em !important;
}}
.rank-card.rank-champion .rank-detail-body > span > .num {{
  display:inline-block !important; margin-top:auto !important; font-size:15px !important; font-weight:950 !important;
  font-variant-numeric:tabular-nums !important; white-space:nowrap !important;
}}
.rank-card.rank-champion .rank-detail-body .num.up {{ color:#FFB2AA !important; }}
.rank-card.rank-champion .rank-detail-body .num.down {{ color:#79E2B7 !important; }}
@media (max-width:360px) {{
  .rank-card.rank-champion .rank-detail-body {{ gap:7px !important; }}
  .rank-card.rank-champion .rank-detail-body > span {{ padding:9px !important; font-size:12px !important; }}
  .rank-card.rank-champion .rank-detail-body > span em {{ font-size:10px !important; }}
}}

/* Final finishing pass: sharper section titles, calmer cards, stable finance digits. */
.daily-section-title h2 {{ font-weight:950 !important; letter-spacing:-.02em !important; }}
.daily-card, .home-portfolio-card, .portfolio-trend-card {{ border-color:#D5E1EB !important; }}
.home-portfolio-grid {{ gap:9px !important; }}
.home-metric {{ min-width:0 !important; border-radius:13px !important; }}
.position-card, .position-fast-card {{ border-radius:15px !important; }}
.wb-row.wb-rich-row {{ border-radius:14px !important; }}
.rank-card:not(.rank-champion) {{ border-radius:15px !important; }}

/* V241: financial dashboard language — one hero surface, ledger rows, quieter dividers. */
:root {{ --ink:#172B40; --ink-soft:#526B81; --ink-faint:#75899A; --rule:#D8E3EC; --brand:#1E6B9D; --paper:#FFFFFF; --paper-2:#F2F6F9; --brass:#C18A2C; }}
.daily-card, .home-portfolio-card, .portfolio-trend-card {{ box-shadow:0 5px 18px rgba(21,52,76,.045) !important; }}
.home-portfolio-grid {{ background:#F1F5F8 !important; border-radius:14px !important; padding:10px 8px !important; }}
.home-metric {{ background:transparent !important; border:0 !important; box-shadow:none !important; border-radius:0 !important; padding:6px 9px !important; }}
.home-metric + .home-metric {{ border-left:1px solid #D4E0E9 !important; }}
.home-metric small, .home-metric label {{ color:#60768A !important; font-weight:800 !important; }}
.home-metric b, .home-metric strong {{ color:#172B40 !important; font-weight:950 !important; font-variant-numeric:tabular-nums !important; }}

/* Holdings become a compact portfolio ledger instead of thirteen floating cards. */
.position-card, .position-fast-card {{
  margin:0 !important; padding:17px 3px !important; border:0 !important; border-bottom:1px solid #D8E3EC !important;
  border-radius:0 !important; background:transparent !important; box-shadow:none !important; transform:none !important;
}}
.position-card:last-child, .position-fast-card:last-child {{ border-bottom:0 !important; }}
.position-card:hover, .position-fast-card:hover {{ box-shadow:none !important; transform:none !important; }}
.position-card .position-price, .position-fast-card .position-price {{ font-variant-numeric:tabular-nums !important; letter-spacing:-.025em !important; }}

/* Screener rows: keep all data, but present the list like a market watchlist. */
.wb-row-wrap {{ border:0 !important; border-radius:0 !important; box-shadow:none !important; background:transparent !important; }}
.wb-row.wb-rich-row {{
  margin:0 !important; border:0 !important; border-bottom:1px solid #D8E3EC !important; border-radius:0 !important;
  box-shadow:none !important; background:#FFFFFF !important; transform:none !important;
}}
.wb-row.wb-rich-row:hover {{ box-shadow:none !important; transform:none !important; }}
.wb-row.wb-rich-row .wb-score-block {{ color:#173F5D !important; }}
.wb-row.wb-rich-row .wb-score-block strong, .wb-row.wb-rich-row .wb-score-block b {{ font-weight:950 !important; }}

/* My ranking: a single dark performance dashboard with internal separators, not cards nested in cards. */
.rank-situation {{
  padding:18px 16px 12px !important; border:0 !important; border-radius:18px !important;
  background:linear-gradient(135deg,#14364F 0%,#1D5274 100%) !important;
  box-shadow:0 10px 24px rgba(20,56,82,.13) !important; color:#F4F8FB !important;
}}
.rank-situation-title {{ border:0 !important; border-bottom:1px solid rgba(220,236,246,.20) !important; padding:0 0 13px !important; margin:0 0 2px !important; }}
.rank-situation .rank-situation-title h2, .rank-situation h2, .rank-situation h3 {{ color:#FFFFFF !important; font-weight:950 !important; letter-spacing:-.02em !important; }}
.rank-situation .rank-situation-badge {{ color:#E6F0F7 !important; background:rgba(255,255,255,.09) !important; border:1px solid rgba(255,255,255,.20) !important; border-radius:8px !important; font-weight:850 !important; }}
.rank-situation .rank-situation-grid {{ display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:0 !important; background:transparent !important; border:0 !important; border-radius:0 !important; padding:0 !important; }}
.rank-situation .rank-situation-panel {{ background:transparent !important; border:0 !important; border-radius:0 !important; box-shadow:none !important; padding:0 !important; margin:0 !important; color:#FFFFFF !important; }}
.rank-situation .rank-situation-item {{
  display:flex !important; flex-direction:column !important; align-items:flex-start !important; justify-content:center !important;
  gap:6px !important; min-width:0 !important; min-height:94px !important; padding:13px 10px !important;
  background:transparent !important; border:0 !important; border-radius:0 !important; box-shadow:none !important; color:#FFFFFF !important;
}}
.rank-situation .rank-situation-item:nth-child(odd) {{ border-right:1px solid rgba(220,236,246,.20) !important; }}
.rank-situation .rank-situation-item:nth-child(-n+2) {{ border-bottom:1px solid rgba(220,236,246,.20) !important; }}
.rank-situation .rank-situation-item small {{ color:#BBD1E0 !important; font-size:11px !important; font-weight:850 !important; letter-spacing:.02em !important; }}
.rank-situation .rank-situation-item b {{ color:#FFFFFF !important; font-size:25px !important; line-height:1.08 !important; font-weight:950 !important; font-variant-numeric:tabular-nums !important; }}
.rank-situation .rank-situation-item span, .rank-situation .rank-situation-sub {{ color:#D7E5EF !important; font-size:11px !important; line-height:1.35 !important; }}
.rank-situation .rank-situation-item .up, .rank-situation .rank-situation-item .positive {{ color:#FFABA4 !important; font-weight:950 !important; }}
.rank-situation .rank-situation-item .down, .rank-situation .rank-situation-item .negative {{ color:#72E0B1 !important; font-weight:950 !important; }}
.rank-situation .rank-situation-empty {{ color:#E5EFF6 !important; line-height:1.65 !important; }}
@media(max-width:390px) {{
  .rank-situation {{ padding:15px 12px 10px !important; }}
  .rank-situation .rank-situation-item {{ min-height:86px !important; padding:11px 8px !important; }}
  .rank-situation .rank-situation-item b {{ font-size:22px !important; }}
}}

/* V247：排行榜改用全站一致的淺藍灰金融配色，冠軍卡不再使用突兀的深藍金框。 */
.rank-situation {{
  color:#233D51 !important; background:linear-gradient(145deg,#FFFFFF 0%,#EDF4F8 100%) !important;
  border:1px solid #CCDCE7 !important; border-radius:15px !important;
  box-shadow:0 5px 16px rgba(31,63,87,.07) !important;
}}
.rank-situation .rank-situation-title h2, .rank-situation .rank-situation-title h3 {{ color:#203C52 !important; }}
.rank-situation .rank-situation-badge {{ color:#315A76 !important; background:#E4EEF5 !important; border:1px solid #C6D9E7 !important; }}
.rank-situation .rank-situation-panel, .rank-situation .rank-situation-panel * {{ color:#526C80 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item small {{ color:#617A8E !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b {{ color:#203C52 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b.up,
.rank-situation .rank-situation-panel .rank-situation-item b.positive {{ color:#D84A43 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b.down,
.rank-situation .rank-situation-panel .rank-situation-item b.negative {{ color:#07865B !important; }}
.rank-situation .rank-situation-empty {{ color:#526C80 !important; }}
.rank-situation .rank-situation-item {{ border-color:#D8E4EC !important; }}
.rank-card.rank-champion {{
  background:linear-gradient(145deg,#FFFFFF 0%,#EAF3F9 100%) !important;
  color:#233D51 !important; border:1px solid #C4D7E5 !important; border-left:4px solid #8AAEC7 !important;
  border-radius:15px !important; box-shadow:0 6px 18px rgba(31,63,87,.08) !important;
}}
.rank-card.rank-champion .name, .rank-card.rank-champion .rank-number {{ color:#203C52 !important; }}
.rank-card.rank-champion .rank-meta, .rank-card.rank-champion .rank-meta span,
.rank-card.rank-champion .rank-movement, .rank-card.rank-champion .rank-private {{ color:#617A8E !important; }}
.rank-card.rank-champion .rank-return.up {{ color:#D84A43 !important; }}
.rank-card.rank-champion .rank-return.down {{ color:#07865B !important; }}
.rank-card.rank-champion .rank-return.flat {{ color:#34546B !important; }}
.rank-card.rank-champion .rank-honour {{ border-bottom-color:#D7E4ED !important; }}
.rank-card.rank-champion .rank-honour b {{ color:#203C52 !important; }}
.rank-card.rank-champion .rank-honour small {{ color:#617A8E !important; }}
.rank-card.rank-champion .rank-detail > summary {{
  background:#E7F0F6 !important; border:1px solid #C8DCE9 !important; color:#315D7B !important;
}}
.rank-card.rank-champion .rank-detail-body > span {{ border-color:#D7E4ED !important; color:#203C52 !important; background:transparent !important; }}
.rank-card.rank-champion .rank-detail-body > span em {{ color:#617A8E !important; }}
.rank-card.rank-champion .rank-detail-body > span > .num {{ color:#203C52 !important; }}
.rank-card.rank-champion .rank-detail-body .num.up {{ color:#D84A43 !important; }}
.rank-card.rank-champion .rank-detail-body .num.down {{ color:#07865B !important; }}
/* Ranking list: ledger-style rows, a restrained champion surface, fewer rounded boxes. */
.rank-card:not(.rank-champion) {{
  margin:0 !important; padding:16px 2px !important; border:0 !important; border-bottom:1px solid #D8E3EC !important;
  border-radius:0 !important; box-shadow:none !important; background:transparent !important; transform:none !important;
}}
.rank-card:not(.rank-champion):hover {{ transform:none !important; box-shadow:none !important; }}
.rank-rows .rank-card:last-child {{ border-bottom:0 !important; }}
.rank-card.rank-silver, .rank-card.rank-bronze {{ background:transparent !important; margin:0 !important; padding:16px 2px !important; border-radius:0 !important; box-shadow:none !important; }}
.rank-card .rank-number {{ width:31px !important; min-width:31px !important; height:31px !important; border-radius:50% !important; background:#EAF1F6 !important; color:#315771 !important; font-weight:950 !important; }}
.rank-card .name {{ color:#172B40 !important; font-size:16px !important; font-weight:900 !important; line-height:1.3 !important; }}
.rank-card .rank-return {{ font-size:22px !important; font-weight:950 !important; font-variant-numeric:tabular-nums !important; }}
.rank-card .rank-meta {{ color:#61778A !important; font-size:12px !important; line-height:1.55 !important; font-weight:700 !important; }}
.rank-card.rank-champion {{
  margin:14px 0 18px !important; padding:18px 15px 14px !important; border:0 !important; border-left:4px solid #D6B05B !important;
  border-radius:16px !important; background:linear-gradient(135deg,#14364F 0%,#1D5274 100%) !important;
  box-shadow:0 12px 26px rgba(20,56,82,.15) !important; color:#FFFFFF !important;
}}
.rank-card.rank-champion:before, .rank-card.rank-champion:after {{ display:none !important; content:none !important; }}
.rank-card.rank-champion .rank-honour {{
  display:flex !important; flex-direction:row !important; align-items:center !important; justify-content:flex-start !important;
  gap:12px !important; padding:0 0 13px !important; margin:0 0 8px !important; background:transparent !important;
  border:0 !important; border-bottom:1px solid rgba(255,255,255,.18) !important; border-radius:0 !important; text-align:left !important;
}}
.rank-card.rank-champion .rank-honour:before, .rank-card.rank-champion .rank-honour:after {{ display:none !important; content:none !important; }}
.rank-card.rank-champion .rank-honour-icon, .rank-card.rank-champion .rank-honour-icon svg {{ width:46px !important; height:46px !important; flex:0 0 46px !important; }}
.rank-card.rank-champion .rank-honour b {{ color:#FFFFFF !important; font-size:15px !important; font-weight:950 !important; }}
.rank-card.rank-champion .rank-honour small {{ display:block !important; color:#BBD2E1 !important; font-size:11px !important; font-weight:800 !important; }}
.rank-card.rank-champion .rank-detail-body {{ display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:0 12px !important; margin-top:8px !important; }}
.rank-card.rank-champion .rank-detail-body > span {{
  min-height:68px !important; padding:12px 5px !important; border:0 !important; border-top:1px solid rgba(255,255,255,.16) !important;
  border-radius:0 !important; background:transparent !important; box-shadow:none !important; color:#F3F8FB !important;
}}
.rank-card.rank-champion .rank-detail-body > span:first-child {{ border-left:0 !important; }}
.rank-card.rank-champion .rank-detail-body > span em {{ color:#BBD2E1 !important; font-size:11px !important; font-weight:850 !important; }}
.rank-card.rank-champion .rank-detail-body > span > .num {{ font-size:16px !important; font-weight:950 !important; }}
.rank-card.rank-champion .rank-champion-prompt {{ color:#688197 !important; font-weight:800 !important; }}

/* Charts become full-width analytical sections, not three separate bordered widgets. */
.rank-chart-panel {{
  margin:0 !important; padding:17px 0 20px !important; border:0 !important; border-bottom:1px solid #D8E3EC !important;
  border-radius:0 !important; background:transparent !important; box-shadow:none !important;
}}
.rank-chart-panel > div:first-child {{ color:#172B40 !important; font-size:17px !important; font-weight:950 !important; letter-spacing:-.01em !important; }}
.rank-chart-panel .sub {{ color:#6B8092 !important; font-size:12px !important; line-height:1.5 !important; font-weight:650 !important; }}
.rank-chart-panel svg {{ display:block !important; max-width:100% !important; overflow:visible !important; }}
.rank-chart-panel .legend {{ display:flex !important; flex-wrap:wrap !important; gap:8px 13px !important; margin-top:10px !important; padding-top:10px !important; border-top:1px solid #E1E9EF !important; }}
.rank-chart-panel .legend span {{ font-size:11px !important; color:#4E6579 !important; font-weight:750 !important; }}
.rank-chart-panel .legend i {{ width:9px !important; height:9px !important; border-radius:3px !important; }}

/* History reads as a compact statement table rather than a stack of cards. */
.leaderboard-history {{ margin-top:22px !important; }}
.history-grid {{ gap:18px !important; }}
.history-period {{ border:0 !important; border-bottom:1px solid #D8E3EC !important; border-radius:0 !important; background:transparent !important; overflow:visible !important; }}
.history-period-head {{ padding:12px 0 !important; background:transparent !important; border-bottom:1px solid #D8E3EC !important; }}
.history-period-head b {{ color:#173B59 !important; font-size:19px !important; font-weight:950 !important; }}
.history-rank-row {{ grid-template-columns:30px minmax(0,1fr) auto !important; padding:12px 0 !important; background:transparent !important; border-bottom:1px solid #E5ECF1 !important; }}
.history-rank {{ color:#8799A9 !important; font-size:14px !important; }}
.history-name {{ color:#243E54 !important; font-size:14px !important; font-weight:800 !important; white-space:normal !important; overflow:visible !important; text-overflow:clip !important; }}
.history-more {{ border:0 !important; background:transparent !important; }}
.history-more summary {{ color:#1E6B9D !important; font-size:13px !important; font-weight:950 !important; }}
.rank-list-caption {{ color:#536D82 !important; font-size:12px !important; font-weight:800 !important; }}
.rank-source-note {{ color:#71869A !important; font-size:11px !important; line-height:1.5 !important; }}


/* V242: interaction-first finance UI. Visual and touch feedback only; no data/handler changes. */
:root {{
  --ink:#132B40 !important;
  --ink-soft:#405D73 !important;
  --ink-faint:#617A8E !important;
  --rule:#C9D7E2 !important;
  --brand:#155C8B !important;
  --paper:#FFFFFF !important;
  --paper-2:#EFF4F8 !important;
}}
html, body {{ background:#F1F5F9 !important; color:#132B40 !important; }}
body {{ -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility; }}
.wrap {{ background:transparent !important; }}
.app-header, header.app-header {{
  background:#F8FAFC !important; color:#132B40 !important;
  border-bottom:1px solid #C5D5E1 !important; box-shadow:0 3px 12px rgba(17,45,67,.08) !important;
}}
.app-header .eyebrow, header .eyebrow {{ color:#155C8B !important; }}
.app-header h1, header h1 {{ color:#132B40 !important; }}
.app-header .dateline, header .dateline {{ color:#405D73 !important; }}

/* A consistent visual hierarchy: labels are quiet, values are high-contrast. */
.daily-section-title h2, .section-head h2, .position-journal-head h2,
.position-history-head h2, .rank-chart-head h2 {{ color:#132B40 !important; font-weight:900 !important; }}
.section-note, .section-subtitle, .help-text, .muted, .rank-list-caption,
.rank-source-note, .history-note {{ color:#405D73 !important; }}
input, select, textarea {{ color:#132B40 !important; background:#FFFFFF !important; border-color:#B9CAD7 !important; }}
input:focus-visible, select:focus-visible, textarea:focus-visible,
button:focus-visible, a:focus-visible, summary:focus-visible {{
  outline:3px solid rgba(21,92,139,.38) !important; outline-offset:2px !important;
}}
a, button, summary, select, .filter-chip, .tab-button {{
  -webkit-tap-highlight-color:transparent !important; touch-action:manipulation;
}}
button, .btn, .filter-chip, .tab-button {{ font-weight:800 !important; }}
button:active, .btn:active, .filter-chip:active, .tab-button:active {{ filter:brightness(.96); }}

/* Home: remove extra nested-card feeling and strengthen the market/portfolio hierarchy. */
.daily-card, .home-portfolio-card, .portfolio-trend-card {{
  background:#FFFFFF !important; border:1px solid #CFDCE6 !important;
  border-radius:16px !important; box-shadow:0 3px 12px rgba(19,43,64,.035) !important;
}}
.daily-section-title {{ border-bottom:1px solid #D8E3EC !important; padding-bottom:11px !important; }}
.home-portfolio-grid {{ background:#EDF3F7 !important; border-radius:12px !important; padding:8px !important; gap:0 !important; }}
.home-metric {{ padding:10px 9px !important; min-width:0 !important; }}
.home-metric + .home-metric {{ border-left:1px solid #C9D7E2 !important; }}
.home-metric small, .home-metric label {{ color:#405D73 !important; font-weight:800 !important; }}
.home-metric b, .home-metric strong {{ color:#132B40 !important; font-weight:950 !important; }}
.home-privacy-toggle {{ min-width:44px !important; width:44px !important; min-height:44px !important; height:44px !important; border-radius:10px !important; }}
.daily-complete-sync {{ border-color:#B8D0E0 !important; background:#EAF3F9 !important; }}

/* Holdings: ledger rows, no floating tiles or hover lift. Keep all existing detail controls. */
.position-card, .position-fast-card {{
  padding:16px 4px !important; border:0 !important; border-bottom:1px solid #C9D7E2 !important;
  border-radius:0 !important; box-shadow:none !important; background:transparent !important; transform:none !important;
}}
.position-card:hover, .position-fast-card:hover {{ box-shadow:none !important; transform:none !important; }}
.position-card .position-price, .position-fast-card .position-price {{
  color:#132B40 !important; font-size:clamp(21px,5.5vw,28px) !important;
  font-weight:950 !important; font-variant-numeric:tabular-nums !important;
}}
.position-card .muted, .position-fast-card .muted {{ color:#405D73 !important; }}
.position-card .position-detail summary, .position-fast-card .position-detail summary,
.position-card details > summary, .position-fast-card details > summary {{ min-height:44px !important; }}

/* Stock screener: true watchlist rows, readable data columns, controls visibly separate from content. */
.wb-row-wrap {{ background:transparent !important; border:0 !important; border-radius:0 !important; box-shadow:none !important; }}
.wb-row.wb-rich-row {{
  background:#FFFFFF !important; border:0 !important; border-bottom:1px solid #C9D7E2 !important;
  border-radius:0 !important; box-shadow:none !important; margin:0 !important; transform:none !important;
}}
.wb-row.wb-rich-row:nth-child(even) {{ background:#F7F9FB !important; }}
.wb-row.wb-rich-row:hover {{ box-shadow:none !important; transform:none !important; }}
.wb-row.wb-rich-row .wb-name {{ color:#132B40 !important; font-weight:900 !important; }}
.wb-row.wb-rich-row .wb-small, .wb-row.wb-rich-row .wb-code,
.wb-row.wb-rich-row .wb-industry, .wb-row.wb-rich-row .wb-fact-line {{ color:#405D73 !important; }}
.wb-row.wb-rich-row .wb-price-block, .wb-row.wb-rich-row .wb-score-block {{ min-width:0 !important; }}
.wb-row.wb-rich-row .wb-price-block strong, .wb-row.wb-rich-row .wb-score-block strong,
.wb-row.wb-rich-row .wb-score-block b {{ color:#132B40 !important; font-weight:950 !important; }}
.wb-row.wb-rich-row .wb-score-parts {{ color:#405D73 !important; font-size:11px !important; line-height:1.4 !important; }}
.wb-chip-chart-host, .chips-inline-chart, .chips-chart-view, .chips-chart-wrap {{ border-color:#C9D7E2 !important; }}
.wb-chip-chart-btn, .chips-chart-tab {{ min-height:40px !important; }}

/* Leaderboard: high-contrast active board selector and financial results. */
.rank-tabs {{
  background:#E1E8EF !important; border:1px solid #C4D2DE !important; border-radius:10px !important;
  padding:4px !important; gap:4px !important; box-shadow:none !important;
}}
.rank-tabs button, .rank-tabs a {{
  min-height:44px !important; padding:10px 9px !important; flex:1 1 0 !important; min-width:0 !important;
  border-radius:7px !important; border:1px solid transparent !important; background:transparent !important;
  color:#2E4C62 !important; font-size:13px !important; font-weight:850 !important; box-shadow:none !important;
}}
.rank-tabs button.on, .rank-tabs a.on {{
  color:#FFFFFF !important; background:#143E5A !important; border-color:#143E5A !important;
  box-shadow:0 2px 5px rgba(20,62,90,.20) !important;
}}
.rank-tabs button:not(.on):hover, .rank-tabs a:not(.on):hover {{ background:#D4E1EB !important; color:#132B40 !important; }}
.rank-switch-note {{ color:#304D63 !important; background:#E8F0F6 !important; border-left:3px solid #155C8B !important; padding:10px 12px !important; border-radius:0 7px 7px 0 !important; line-height:1.55 !important; }}
.rank-situation {{
  color:#F5F9FC !important; background:linear-gradient(145deg,#102F47 0%,#174D70 100%) !important;
  border:1px solid #0C2B41 !important; border-radius:15px !important; box-shadow:0 7px 18px rgba(12,43,65,.15) !important;
}}
.rank-situation .rank-situation-title h2, .rank-situation .rank-situation-title h3 {{ color:#FFFFFF !important; }}
.rank-situation .rank-situation-badge {{ color:#FFFFFF !important; background:#245D80 !important; border:1px solid #6B91AA !important; }}
.rank-situation .rank-situation-panel, .rank-situation .rank-situation-panel * {{ color:#E0EBF3 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item small {{ color:#C5D9E7 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b {{ color:#FFFFFF !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b.up,
.rank-situation .rank-situation-panel .rank-situation-item b.positive {{ color:#FFB5AE !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b.down,
.rank-situation .rank-situation-panel .rank-situation-item b.negative {{ color:#7CE7BA !important; }}
.rank-situation .rank-situation-empty {{ color:#E0EBF3 !important; }}
.rank-situation .rank-situation-item {{ border-color:rgba(231,241,248,.26) !important; }}
.rank-situation .rank-situation-item small {{ color:#C5D9E7 !important; font-size:12px !important; font-weight:850 !important; }}
.rank-situation .rank-situation-item b {{ color:#FFFFFF !important; font-size:clamp(22px,6vw,27px) !important; font-weight:950 !important; }}
.rank-situation .rank-situation-item span, .rank-situation .rank-situation-sub {{ color:#E0EBF3 !important; }}
.rank-situation .rank-situation-item .up, .rank-situation .rank-situation-item .positive {{ color:#FFB5AE !important; }}
.rank-situation .rank-situation-item .down, .rank-situation .rank-situation-item .negative {{ color:#7CE7BA !important; }}

/* Champion is one hero section; all other members are ledger-like rows, not individual buttons/cards. */
.rank-card.rank-champion {{
  background:linear-gradient(145deg,#102F47 0%,#174D70 100%) !important;
  color:#F5F9FC !important; border:1px solid #C7A354 !important; border-left:4px solid #D8B86A !important;
  border-radius:14px !important; box-shadow:0 8px 20px rgba(12,43,65,.15) !important;
}}
.rank-card.rank-champion .name, .rank-card.rank-champion .rank-number {{ color:#FFFFFF !important; }}
.rank-card.rank-champion .rank-meta, .rank-card.rank-champion .rank-meta span,
.rank-card.rank-champion .rank-movement, .rank-card.rank-champion .rank-private {{ color:#D5E4EF !important; }}
.rank-card.rank-champion .rank-return {{ font-size:clamp(22px,5.8vw,28px) !important; font-weight:950 !important; }}
.rank-card.rank-champion .rank-return.up {{ color:#FFB5AE !important; }}
.rank-card.rank-champion .rank-return.down {{ color:#7CE7BA !important; }}
.rank-card.rank-champion .rank-return.flat {{ color:#F2F7FA !important; }}
.rank-card.rank-champion .rank-detail > summary {{
  min-height:46px !important; border-radius:8px !important; background:rgba(255,255,255,.08) !important;
  border:1px solid rgba(235,244,250,.35) !important; color:#FFFFFF !important;
}}
.rank-card.rank-champion .rank-detail-body > span {{ border-color:rgba(231,241,248,.22) !important; color:#FFFFFF !important; background:transparent !important; }}
.rank-card.rank-champion .rank-detail-body > span em {{ color:#C5D9E7 !important; font-size:12px !important; }}
.rank-card.rank-champion .rank-detail-body > span > .num {{ color:#FFFFFF !important; font-size:16px !important; font-weight:950 !important; }}
.rank-card.rank-champion .rank-detail-body .num.up {{ color:#FFB5AE !important; }}
.rank-card.rank-champion .rank-detail-body .num.down {{ color:#7CE7BA !important; }}
.rank-card.rank-champion .rank-champion-prompt {{ color:#D5E4EF !important; }}
.rank-card:not(.rank-champion) {{
  margin:0 !important; padding:16px 8px !important; border:0 !important; border-bottom:1px solid #C5D3DF !important;
  border-radius:0 !important; box-shadow:none !important; background:transparent !important; transform:none !important;
}}
.rank-card:not(.rank-champion):nth-child(even) {{ background:#F7F9FB !important; }}
.rank-card:not(.rank-champion):hover {{ box-shadow:none !important; transform:none !important; }}
.rank-card:not(.rank-champion) .rank-number {{ background:#DDE7EF !important; border:1px solid #BFCFDA !important; color:#173E59 !important; font-weight:950 !important; }}
.rank-card:not(.rank-champion) .name {{ color:#132B40 !important; font-weight:900 !important; }}
.rank-card:not(.rank-champion) .rank-meta, .rank-card:not(.rank-champion) .rank-movement,
.rank-card:not(.rank-champion) .rank-private {{ color:#405D73 !important; }}
.rank-card:not(.rank-champion) .rank-return.up {{ color:#C42F2A !important; font-weight:950 !important; }}
.rank-card:not(.rank-champion) .rank-return.down {{ color:#08764B !important; font-weight:950 !important; }}
.rank-card:not(.rank-champion) .rank-return.flat {{ color:#314B60 !important; font-weight:900 !important; }}
.rank-card .rank-detail > summary, .rank-card summary, .history-more summary {{
  min-height:44px !important; display:flex !important; align-items:center !important;
  color:#155C8B !important; font-weight:900 !important; cursor:pointer !important;
}}

/* Charts and history: clearer analytical hierarchy, with no extra floating panels. */
.rank-chart-panel {{ margin:0 !important; padding:18px 0 !important; border:0 !important; border-bottom:1px solid #C5D3DF !important; border-radius:0 !important; background:transparent !important; box-shadow:none !important; }}
.rank-chart-panel > div:first-child {{ color:#132B40 !important; font-weight:950 !important; font-size:18px !important; }}
.rank-chart-panel .sub {{ color:#405D73 !important; }}
.rank-chart-panel .legend {{ border-top:1px solid #C9D7E2 !important; gap:9px 14px !important; }}
.rank-chart-panel .legend span {{ color:#2F4B60 !important; font-size:12px !important; font-weight:850 !important; }}
.rank-chart-panel svg text {{ fill:#405D73 !important; font-weight:700 !important; }}
.leaderboard-history {{ margin-top:24px !important; border-top:2px solid #173F5D !important; }}
.history-tabs button, .history-tabs a {{ min-height:44px !important; }}
.history-period {{ background:transparent !important; border:0 !important; border-bottom:1px solid #C5D3DF !important; border-radius:0 !important; box-shadow:none !important; }}
.history-period-head {{ background:#E7EEF4 !important; border:0 !important; border-bottom:1px solid #C5D3DF !important; padding:13px 12px !important; }}
.history-period-head b {{ color:#132B40 !important; font-weight:950 !important; }}
.history-rank-row {{ border-bottom:1px solid #D5E0E8 !important; min-height:48px !important; }}
.history-rank {{ color:#526B81 !important; font-weight:900 !important; }}
.history-name {{ color:#132B40 !important; font-weight:850 !important; white-space:normal !important; overflow:visible !important; text-overflow:clip !important; }}
.history-return, .history-rank-row .num {{ font-weight:950 !important; }}
.history-more {{ border:0 !important; background:transparent !important; }}
.history-more summary {{ min-height:46px !important; padding:9px 6px !important; border-top:1px solid #C5D3DF !important; }}

/* Navigation & controls: communicate action through state, not through card-like shadows. */
.app-bottom-nav {{ background:#FFFFFF !important; border-top:1px solid #C5D3DF !important; box-shadow:0 -4px 14px rgba(19,43,64,.07) !important; }}
.app-bottom-nav .bottom-inner {{ gap:4px !important; }}
.app-bottom-nav a {{ min-height:48px !important; justify-content:center !important; color:#526B81 !important; border:1px solid transparent !important; }}
.app-bottom-nav a b {{ font-weight:800 !important; }}
.app-bottom-nav a.on, .bottom-inner a.on {{ color:#123F60 !important; background:#E1EDF6 !important; border-color:#B9D0E1 !important; font-weight:950 !important; }}
.top-nav a, .tabs a, .tabs button, .filter-chip, .tab-button {{ min-height:42px !important; }}
.details summary, details > summary {{ cursor:pointer !important; -webkit-tap-highlight-color:transparent !important; }}

@media (max-width:420px) {{
  .rank-situation {{ border-radius:12px !important; padding:14px 11px !important; }}
  .rank-situation .rank-situation-item {{ min-height:82px !important; padding:10px 8px !important; }}
  .rank-situation .rank-situation-item b {{ font-size:22px !important; }}
  .rank-tabs button, .rank-tabs a {{ padding-left:5px !important; padding-right:5px !important; font-size:12px !important; }}
  .rank-card:not(.rank-champion) {{ padding-left:4px !important; padding-right:4px !important; }}
  .rank-card:not(.rank-champion) .rank-return {{ font-size:18px !important; }}
  .rank-chart-panel svg {{ height:auto !important; }}
}}
@media (prefers-reduced-motion:reduce) {{
  *, *::before, *::after {{ transition-duration:.01ms !important; animation-duration:.01ms !important; scroll-behavior:auto !important; }}
}}

/* V247 final palette override: make champion and leaderboard summary consistent with the cool, light app surfaces. */
.rank-situation {{
  color:#233D51 !important; background:linear-gradient(145deg,#FFFFFF 0%,#EDF4F8 100%) !important;
  border:1px solid #CCDCE7 !important; border-radius:15px !important;
  box-shadow:0 5px 16px rgba(31,63,87,.07) !important;
}}
.rank-situation .rank-situation-title h2, .rank-situation .rank-situation-title h3 {{ color:#203C52 !important; }}
.rank-situation .rank-situation-badge {{ color:#315A76 !important; background:#E4EEF5 !important; border:1px solid #C6D9E7 !important; }}
.rank-situation .rank-situation-panel, .rank-situation .rank-situation-panel * {{ color:#526C80 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item small {{ color:#617A8E !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b {{ color:#203C52 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b.up,
.rank-situation .rank-situation-panel .rank-situation-item b.positive {{ color:#D84A43 !important; }}
.rank-situation .rank-situation-panel .rank-situation-item b.down,
.rank-situation .rank-situation-panel .rank-situation-item b.negative {{ color:#07865B !important; }}
.rank-situation .rank-situation-empty {{ color:#526C80 !important; }}
.rank-situation .rank-situation-item {{ border-color:#D8E4EC !important; }}
.rank-card.rank-champion {{
  background:linear-gradient(145deg,#FFFFFF 0%,#EAF3F9 100%) !important;
  color:#233D51 !important; border:1px solid #C4D7E5 !important; border-left:4px solid #8AAEC7 !important;
  border-radius:15px !important; box-shadow:0 6px 18px rgba(31,63,87,.08) !important;
}}
.rank-card.rank-champion .name, .rank-card.rank-champion .rank-number {{ color:#203C52 !important; }}
.rank-card.rank-champion .rank-meta, .rank-card.rank-champion .rank-meta span,
.rank-card.rank-champion .rank-movement, .rank-card.rank-champion .rank-private {{ color:#617A8E !important; }}
.rank-card.rank-champion .rank-return.up {{ color:#D84A43 !important; }}
.rank-card.rank-champion .rank-return.down {{ color:#07865B !important; }}
.rank-card.rank-champion .rank-return.flat {{ color:#34546B !important; }}
.rank-card.rank-champion .rank-honour {{ border-bottom-color:#D7E4ED !important; }}
.rank-card.rank-champion .rank-honour b {{ color:#203C52 !important; }}
.rank-card.rank-champion .rank-honour small {{ color:#617A8E !important; }}
.rank-card.rank-champion .rank-detail > summary {{
  background:#E7F0F6 !important; border:1px solid #C8DCE9 !important; color:#315D7B !important;
}}
.rank-card.rank-champion .rank-detail-body > span {{ border-color:#D7E4ED !important; color:#203C52 !important; background:transparent !important; }}
.rank-card.rank-champion .rank-detail-body > span em {{ color:#617A8E !important; }}
.rank-card.rank-champion .rank-detail-body > span > .num {{ color:#203C52 !important; }}
.rank-card.rank-champion .rank-detail-body .num.up {{ color:#D84A43 !important; }}
.rank-card.rank-champion .rank-detail-body .num.down {{ color:#07865B !important; }}
.rank-card.rank-champion .rank-champion-prompt {{ color:#617A8E !important; }}
@media(max-width:420px) {{
  .rank-situation {{ padding:14px 11px !important; }}
  .rank-card.rank-champion {{ padding:17px 13px 13px !important; }}
}}
/* V255 FINAL LEADERBOARD REDESIGN
   Keep one consistent pearl/white finance palette. Dark colors are used only for ink and small rank markers,
   never as a huge filled hero card. Strong red/green return pills keep Taiwan-market convention. */
#app-page-content .rank-situation,
#app-page-content .rank-card.rank-champion,
#app-page-content .rank-card:not(.rank-champion),
#app-page-content .leaderboard-history,
#app-page-content .rank-chart-panel {{
  color:#17212B !important;
  background:#FFFFFF !important;
  border:1.5px solid #B7C4CF !important;
  border-radius:16px !important;
  box-shadow:0 3px 12px rgba(24,42,56,.055) !important;
}}
#app-page-content .rank-situation {{
  position:relative !important;
  padding:18px 16px !important;
  border-top:4px solid #187A73 !important;
  background:linear-gradient(180deg,#FFFFFF 0%,#F7FAFB 100%) !important;
}}
#app-page-content .rank-situation h2,
#app-page-content .rank-situation h3,
#app-page-content .rank-situation .rank-situation-title h2,
#app-page-content .rank-situation .rank-situation-title h3 {{
  color:#142B3A !important; font-size:19px !important; font-weight:900 !important;
}}
#app-page-content .rank-situation .rank-situation-item small,
#app-page-content .rank-situation .rank-situation-sub,
#app-page-content .rank-situation .rank-situation-item span {{
  color:#475467 !important; font-size:13px !important; font-weight:700 !important;
}}
#app-page-content .rank-situation .rank-situation-item b {{
  color:#142B3A !important; font-weight:950 !important;
}}
#app-page-content .rank-situation .rank-situation-item b.up,
#app-page-content .rank-situation .rank-situation-item b.positive {{ color:#B42318 !important; }}
#app-page-content .rank-situation .rank-situation-item b.down,
#app-page-content .rank-situation .rank-situation-item b.negative {{ color:#067647 !important; }}
#app-page-content .rank-tabs {{
  background:#E8EEF2 !important; border:1.5px solid #B8C5CF !important;
  border-radius:12px !important; padding:4px !important;
}}
#app-page-content .rank-tabs button,
#app-page-content .rank-tabs a {{
  color:#263746 !important; font-size:14px !important; font-weight:850 !important;
}}
#app-page-content .rank-tabs button.on,
#app-page-content .rank-tabs a.on {{
  background:#176B65 !important; border-color:#176B65 !important;
  color:#FFFFFF !important; box-shadow:0 2px 5px rgba(15,83,78,.18) !important;
}}
#app-page-content .rank-switch-note {{
  background:#EAF5F3 !important; border:1px solid #A8D4CA !important;
  border-left:5px solid #187A73 !important; color:#183C3A !important;
  font-size:14px !important; font-weight:750 !important;
}}
#app-page-content .rank-source-note,
#app-page-content .rank-list-caption {{
  color:#344054 !important; font-size:13.5px !important;
  font-weight:750 !important; line-height:1.65 !important;
}}
#app-page-content .rank-card.rank-champion {{
  position:relative !important;
  background:linear-gradient(145deg,#FFFFFF 0%,#F0F7F6 100%) !important;
  border:1.5px solid #95BEB8 !important; border-left:6px solid #187A73 !important;
  border-radius:16px !important; color:#17212B !important;
  box-shadow:0 4px 14px rgba(18,73,68,.075) !important;
}}
#app-page-content .rank-card.rank-champion .name,
#app-page-content .rank-card.rank-champion .rank-number,
#app-page-content .rank-card.rank-champion .rank-honour b {{ color:#142B3A !important; }}
#app-page-content .rank-card.rank-champion .rank-number {{
  background:#176B65 !important; color:#FFFFFF !important;
  border:1px solid #176B65 !important; border-radius:9px !important;
}}
#app-page-content .rank-card.rank-champion .rank-meta,
#app-page-content .rank-card.rank-champion .rank-meta span,
#app-page-content .rank-card.rank-champion .rank-movement,
#app-page-content .rank-card.rank-champion .rank-private,
#app-page-content .rank-card.rank-champion .rank-champion-prompt,
#app-page-content .rank-card.rank-champion .rank-honour small {{
  color:#475467 !important; font-size:13.5px !important; font-weight:700 !important;
}}
#app-page-content .rank-card:not(.rank-champion) {{
  background:#FFFFFF !important; border-color:#C0CCD5 !important;
  border-left:5px solid #8799A7 !important; color:#17212B !important;
}}
#app-page-content .rank-card:not(.rank-champion):nth-child(even) {{ background:#F3F6F8 !important; }}
#app-page-content .rank-card:not(.rank-champion) .name {{
  color:#111D27 !important; font-size:18px !important; font-weight:900 !important; line-height:1.45 !important;
}}
#app-page-content .rank-card:not(.rank-champion) .rank-number {{
  background:#E3EAEE !important; border:1.5px solid #93A4B0 !important;
  color:#172B3A !important; border-radius:8px !important; font-weight:950 !important;
}}
#app-page-content .rank-card:not(.rank-champion) .rank-meta,
#app-page-content .rank-card:not(.rank-champion) .rank-meta span,
#app-page-content .rank-card:not(.rank-champion) .rank-movement,
#app-page-content .rank-card:not(.rank-champion) .rank-private {{
  color:#344054 !important; font-size:13.5px !important; font-weight:700 !important; line-height:1.65 !important;
}}
#app-page-content .rank-card .rank-return.up,
#app-page-content .history-return.up,
#app-page-content .history-rank-row .num.up {{
  display:inline-flex !important; align-items:center !important; justify-content:center !important;
  padding:5px 10px !important; border-radius:9px !important;
  background:#FDE8E7 !important; border:1.5px solid #E9A09B !important;
  color:#A61B1B !important; font-size:20px !important; font-weight:950 !important;
  letter-spacing:-.02em !important; white-space:nowrap !important;
}}
#app-page-content .rank-card .rank-return.down,
#app-page-content .history-return.down,
#app-page-content .history-rank-row .num.down {{
  display:inline-flex !important; align-items:center !important; justify-content:center !important;
  padding:5px 10px !important; border-radius:9px !important;
  background:#DCFCEB !important; border:1.5px solid #75C9A0 !important;
  color:#05603A !important; font-size:20px !important; font-weight:950 !important;
  letter-spacing:-.02em !important; white-space:nowrap !important;
}}
#app-page-content .rank-card .rank-return.flat {{
  display:inline-flex !important; padding:5px 10px !important; border-radius:9px !important;
  background:#EAECF0 !important; border:1.5px solid #A7B0BC !important;
  color:#344054 !important; font-size:19px !important; font-weight:900 !important;
}}
#app-page-content .rank-card.rank-champion .rank-return.up {{ background:#FDE8E7 !important; border-color:#E9A09B !important; color:#A61B1B !important; }}
#app-page-content .rank-card.rank-champion .rank-return.down {{ background:#DCFCEB !important; border-color:#75C9A0 !important; color:#05603A !important; }}
#app-page-content .rank-card .rank-detail > summary,
#app-page-content .rank-card summary,
#app-page-content .history-more summary {{
  background:#EDF3F6 !important; border:1.5px solid #A9B9C4 !important;
  color:#18394B !important; font-size:14px !important; font-weight:850 !important;
  border-radius:9px !important;
}}
#app-page-content .rank-card.rank-champion .rank-detail > summary {{
  background:#E2F1ED !important; border-color:#8DC1B6 !important; color:#135D55 !important;
}}
#app-page-content .rank-card .rank-detail-body > span {{
  background:#FFFFFF !important; border:1px solid #C3CFD7 !important; color:#17212B !important;
}}
#app-page-content .rank-card .rank-detail-body > span em,
#app-page-content .rank-card .rank-detail-body > span small {{
  color:#475467 !important; font-size:12.5px !important; font-weight:700 !important;
}}
#app-page-content .rank-card .rank-detail-body > span > .num {{ color:#17212B !important; }}
#app-page-content .rank-card .rank-detail-body .num.up {{ color:#B42318 !important; font-weight:900 !important; }}
#app-page-content .rank-card .rank-detail-body .num.down {{ color:#067647 !important; font-weight:900 !important; }}
#app-page-content .rank-chart-panel {{
  background:#FFFFFF !important; border:1.5px solid #BCC8D1 !important;
  border-top:4px solid #176B65 !important; color:#17212B !important;
}}
#app-page-content .rank-chart-panel > div:first-child {{ color:#172B3A !important; font-size:19px !important; font-weight:900 !important; }}
#app-page-content .rank-chart-panel .sub,
#app-page-content .rank-chart-panel .legend span {{ color:#344054 !important; font-size:13.5px !important; font-weight:750 !important; }}
#app-page-content .rank-chart-panel svg text {{ fill:#344054 !important; font-size:12px !important; font-weight:750 !important; }}
#app-page-content .leaderboard-history {{
  background:#FFFFFF !important; border:1.5px solid #BCC8D1 !important; border-top:4px solid #176B65 !important;
}}
#app-page-content .history-period-head {{ background:#E8EEF2 !important; border-bottom:1.5px solid #B8C5CF !important; }}
#app-page-content .history-period-head b,
#app-page-content .history-name {{ color:#101828 !important; font-size:14px !important; font-weight:900 !important; }}
#app-page-content .history-rank {{ color:#344054 !important; font-size:14px !important; font-weight:900 !important; }}
#app-page-content .history-rank-row {{ border-bottom:1px solid #CDD6DD !important; }}
#app-page-content .history-rank-row:nth-child(even) {{ background:#F1F4F6 !important; }}
#app-page-content .history-return {{ font-size:15px !important; font-weight:950 !important; }}
@media(max-width:420px) {{
  #app-page-content .rank-situation {{ padding:15px 12px !important; }}
  #app-page-content .rank-card:not(.rank-champion) .rank-meta,
  #app-page-content .rank-card:not(.rank-champion) .rank-meta span,
  #app-page-content .rank-card:not(.rank-champion) .rank-private {{ font-size:13px !important; }}
  #app-page-content .rank-card:not(.rank-champion) .name {{ font-size:17px !important; }}
  #app-page-content .rank-card .rank-return.up,
  #app-page-content .rank-card .rank-return.down {{ font-size:19px !important; padding:4px 8px !important; }}
}}

/* V257 FINAL: one coherent finance UI. Champion uses ivory + restrained gold, never navy; all rank numbers share one rail. */
#app-page-content .rank-rows .rank-card,
.rank-rows .rank-card {{
  box-sizing:border-box !important; position:relative !important; overflow:hidden !important;
  margin:0 0 10px !important; padding:14px 13px 13px !important;
  background:#FFFFFF !important; color:#1D2939 !important;
  border:1px solid #C9D2D9 !important; border-left:4px solid #A8B4BD !important;
  border-radius:13px !important; box-shadow:0 2px 6px rgba(16,24,40,.045) !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion,
.rank-rows .rank-card.rank-champion {{
  background:#FFFEFB !important; color:#1D2939 !important;
  border:1px solid #D8CBAA !important; border-left:5px solid #BE8B2C !important;
  border-radius:14px !important; box-shadow:0 3px 10px rgba(94,73,28,.075) !important;
}}
#app-page-content .rank-rows .rank-card.rank-silver,
.rank-rows .rank-card.rank-silver {{
  background:#FCFDFE !important; border-color:#CBD3D9 !important; border-left:4px solid #98A4AD !important;
}}
#app-page-content .rank-rows .rank-card.rank-bronze,
.rank-rows .rank-card.rank-bronze {{
  background:#FFFCF9 !important; border-color:#E2D0C1 !important; border-left:4px solid #B77951 !important;
}}
/* Two columns: primary line (fixed rank + flexible name) and return; movement sits under the name line. */
#app-page-content .rank-rows .rank-card .rank-row-main,
.rank-rows .rank-card .rank-row-main {{
  display:grid !important; grid-template-columns:minmax(0,1fr) max-content !important;
  grid-template-areas:"primary ret" "movement movement" !important;
  align-items:center !important; column-gap:9px !important; row-gap:4px !important;
  min-width:0 !important;
}}
#app-page-content .rank-rows .rank-card .rank-primary-line,
.rank-rows .rank-card .rank-primary-line {{
  grid-area:primary !important; display:grid !important;
  grid-template-columns:38px minmax(0,1fr) !important; align-items:center !important;
  gap:9px !important; min-width:0 !important; margin:0 !important;
}}
#app-page-content .rank-rows .rank-card .rank-number,
.rank-rows .rank-card .rank-number {{
  grid-area:auto !important; position:static !important; float:none !important;
  display:inline-flex !important; align-items:center !important; justify-content:center !important;
  box-sizing:border-box !important; width:38px !important; min-width:38px !important; max-width:38px !important;
  height:36px !important; min-height:36px !important; margin:0 !important; padding:0 !important;
  border:1px solid #B6C1C8 !important; border-radius:9px !important;
  background:#E9EEF1 !important; color:#344054 !important;
  font-size:15px !important; line-height:1 !important; font-weight:950 !important;
  font-variant-numeric:tabular-nums !important; letter-spacing:-.02em !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion .rank-number,
.rank-rows .rank-card.rank-champion .rank-number {{
  background:#F7E6B5 !important; color:#67460B !important;
  border:1px solid #C49A45 !important; box-shadow:inset 0 1px 0 #FFF9E7 !important;
}}
#app-page-content .rank-rows .rank-card.rank-silver .rank-number,
.rank-rows .rank-card.rank-silver .rank-number {{
  background:#E2E8EC !important; color:#364152 !important; border-color:#AEBBC4 !important;
}}
#app-page-content .rank-rows .rank-card.rank-bronze .rank-number,
.rank-rows .rank-card.rank-bronze .rank-number {{
  background:#F3DFD0 !important; color:#7A4425 !important; border-color:#D0A486 !important;
}}
#app-page-content .rank-rows .rank-card .name,
.rank-rows .rank-card .name {{
  grid-area:auto !important; display:block !important; min-width:0 !important; max-width:100% !important;
  margin:0 !important; padding:0 !important; position:static !important; float:none !important;
  color:#17212B !important; font-size:16.5px !important; line-height:1.38 !important;
  font-weight:850 !important; white-space:normal !important; overflow-wrap:anywhere !important;
  word-break:normal !important; text-overflow:clip !important;
}}
#app-page-content .rank-rows .rank-card .rank-return,
.rank-rows .rank-card .rank-return {{
  grid-area:ret !important; justify-self:end !important; align-self:center !important;
  display:inline-flex !important; justify-content:center !important; align-items:center !important;
  box-sizing:border-box !important; margin:0 !important; padding:5px 8px !important;
  border-radius:8px !important; font-size:clamp(19px,4.9vw,24px) !important;
  line-height:1.08 !important; font-weight:950 !important; white-space:nowrap !important;
  font-variant-numeric:tabular-nums !important; letter-spacing:-.02em !important;
}}
#app-page-content .rank-rows .rank-card .rank-return.up,
.rank-rows .rank-card .rank-return.up {{
  color:#B42318 !important; background:#FEE4E2 !important; border:1px solid #F3AAA4 !important;
}}
#app-page-content .rank-rows .rank-card .rank-return.down,
.rank-rows .rank-card .rank-return.down {{
  color:#067647 !important; background:#D1FADF !important; border:1px solid #6CE9A6 !important;
}}
#app-page-content .rank-rows .rank-card .rank-return.flat,
.rank-rows .rank-card .rank-return.flat {{
  color:#344054 !important; background:#EAECF0 !important; border:1px solid #B8C0CC !important;
}}
#app-page-content .rank-rows .rank-card .rank-movement,
.rank-rows .rank-card .rank-movement {{
  grid-area:movement !important; grid-column:1 / -1 !important; justify-self:start !important;
  display:block !important; position:static !important; margin:1px 0 0 47px !important; padding:0 !important;
  color:#475467 !important; font-size:12.5px !important; line-height:1.4 !important; font-weight:750 !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}}
#app-page-content .rank-rows .rank-card .rank-meta,
#app-page-content .rank-rows .rank-card .rank-detail,
#app-page-content .rank-rows .rank-card .rank-private,
.rank-rows .rank-card .rank-meta,
.rank-rows .rank-card .rank-detail,
.rank-rows .rank-card .rank-private {{
  margin:9px 0 0 47px !important; padding:0 !important; color:#344054 !important;
  font-size:13px !important; line-height:1.6 !important; font-weight:650 !important;
}}
#app-page-content .rank-rows .rank-card .rank-meta,
.rank-rows .rank-card .rank-meta {{ display:flex !important; flex-wrap:wrap !important; gap:5px 11px !important; }}
#app-page-content .rank-rows .rank-card .rank-meta span,
.rank-rows .rank-card .rank-meta span {{ color:#344054 !important; font-size:13px !important; font-weight:700 !important; }}
#app-page-content .rank-rows .rank-card .rank-meta em,
#app-page-content .rank-rows .rank-card .rank-detail-body em,
.rank-rows .rank-card .rank-meta em,
.rank-rows .rank-card .rank-detail-body em {{
  display:block !important; margin:0 0 3px !important; color:#667085 !important;
  font-size:11px !important; line-height:1.3 !important; font-style:normal !important; font-weight:800 !important;
}}
/* Winner header: compact ivory band with a small trophy; keep gold as an accent, not a full-card gradient. */
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour,
.rank-rows .rank-card.rank-champion .rank-honour {{
  display:flex !important; flex-direction:row !important; align-items:center !important; justify-content:flex-start !important;
  gap:10px !important; min-height:0 !important; margin:0 0 12px !important; padding:9px 11px !important;
  color:#3D3525 !important; text-align:left !important; background:#FFFDF7 !important;
  border:1px solid #E6D8B7 !important; border-left:4px solid #BE8B2C !important;
  border-radius:10px !important; box-shadow:none !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour:before,
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour:after,
.rank-rows .rank-card.rank-champion .rank-honour:before,
.rank-rows .rank-card.rank-champion .rank-honour:after {{ content:none !important; display:none !important; }}
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour-icon,
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour-icon svg,
.rank-rows .rank-card.rank-champion .rank-honour-icon,
.rank-rows .rank-card.rank-champion .rank-honour-icon svg {{
  display:block !important; width:44px !important; height:44px !important; flex:0 0 44px !important;
  filter:drop-shadow(0 1px 1px rgba(94,73,28,.12)) !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour b,
.rank-rows .rank-card.rank-champion .rank-honour b {{
  display:block !important; margin:0 !important; color:#40331A !important;
  font-size:16px !important; line-height:1.25 !important; font-weight:950 !important; letter-spacing:0 !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion .rank-honour small,
.rank-rows .rank-card.rank-champion .rank-honour small {{
  display:block !important; margin-top:3px !important; color:#67583B !important;
  font-size:12px !important; line-height:1.4 !important; font-weight:750 !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion .rank-meta,
#app-page-content .rank-rows .rank-card.rank-champion .rank-meta span,
#app-page-content .rank-rows .rank-card.rank-champion .rank-movement,
#app-page-content .rank-rows .rank-card.rank-champion .rank-private,
.rank-rows .rank-card.rank-champion .rank-meta,
.rank-rows .rank-card.rank-champion .rank-meta span,
.rank-rows .rank-card.rank-champion .rank-movement,
.rank-rows .rank-card.rank-champion .rank-private {{ color:#344054 !important; }}
#app-page-content .rank-rows .rank-card .rank-tier,
.rank-rows .rank-card .rank-tier {{
  display:flex !important; align-items:center !important; gap:7px !important;
  margin:0 0 8px 0 !important; padding:0 !important; background:transparent !important;
  border:0 !important; box-shadow:none !important;
}}
#app-page-content .rank-rows .rank-card .rank-tier-medal,
.rank-rows .rank-card .rank-tier-medal {{
  display:inline-flex !important; align-items:center !important; justify-content:center !important;
  width:27px !important; height:27px !important; flex:0 0 27px !important; font-size:20px !important;
}}
#app-page-content .rank-rows .rank-card .rank-tier b,
.rank-rows .rank-card .rank-tier b {{ color:#475467 !important; font-size:12px !important; font-weight:900 !important; letter-spacing:.03em !important; }}
#app-page-content .rank-rows .rank-card .rank-tier small,
.rank-rows .rank-card .rank-tier small {{ display:none !important; }}
#app-page-content .rank-rows .rank-card .rank-detail > summary,
#app-page-content .rank-rows .rank-card summary,
.rank-rows .rank-card .rank-detail > summary,
.rank-rows .rank-card summary {{
  display:block !important; margin:9px 0 0 47px !important; padding:9px 10px !important;
  color:#344054 !important; background:#F2F4F7 !important; border:1px solid #D0D5DD !important;
  border-radius:9px !important; font-size:13px !important; line-height:1.35 !important; font-weight:850 !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion .rank-detail > summary,
.rank-rows .rank-card.rank-champion .rank-detail > summary {{
  color:#57441D !important; background:#FBF6E9 !important; border-color:#E5D7B7 !important;
}}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body,
.rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body {{
  display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  gap:7px !important; margin:8px 0 0 47px !important; padding:0 !important;
}}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span,
.rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span {{
  display:flex !important; flex-direction:column !important; align-items:flex-start !important; justify-content:center !important;
  gap:2px !important; min-width:0 !important; margin:0 !important; padding:9px 10px !important;
  background:#F8FAF9 !important; border:1px solid #DDE4DF !important; border-radius:9px !important;
  color:#26332B !important; font-size:13px !important; line-height:1.45 !important; font-weight:750 !important;
}}
#app-page-content .rank-rows .rank-card.rank-champion > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span,
.rank-rows .rank-card.rank-champion > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span {{ background:#FFFEFA !important; border-color:#E8DFC9 !important; }}
#app-page-content .rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span > .num,
.rank-rows .rank-card > .rank-detail:not(.bot-hold-list):not(.bot-history-list):not(.bot-history-all) > .rank-detail-body > span > .num {{ font-weight:950 !important; }}
/* This sentence repeated the champion label and interrupted the card stack; the heading now carries that status. */
#app-page-content .rank-rows .rank-champion-prompt,
.rank-rows .rank-champion-prompt {{ display:none !important; }}
#app-page-content .rank-rows .rank-source-note,
#app-page-content .rank-rows .rank-source-note *,
.rank-rows .rank-source-note {{ color:#475467 !important; font-weight:700 !important; }}
@media(max-width:420px) {{
  #app-page-content .rank-rows .rank-card .rank-row-main,
  .rank-rows .rank-card .rank-row-main {{ column-gap:6px !important; }}
  #app-page-content .rank-rows .rank-card .rank-primary-line,
  .rank-rows .rank-card .rank-primary-line {{ grid-template-columns:34px minmax(0,1fr) !important; gap:7px !important; }}
  #app-page-content .rank-rows .rank-card .rank-number,
  .rank-rows .rank-card .rank-number {{ width:34px !important; min-width:34px !important; max-width:34px !important; height:34px !important; min-height:34px !important; }}
  #app-page-content .rank-rows .rank-card .name,
  .rank-rows .rank-card .name {{ font-size:15.5px !important; }}
  #app-page-content .rank-rows .rank-card .rank-return,
  .rank-rows .rank-card .rank-return {{ font-size:clamp(18px,4.8vw,21px) !important; padding:4px 6px !important; }}
  #app-page-content .rank-rows .rank-card .rank-movement,
  .rank-rows .rank-card .rank-movement {{ margin-left:41px !important; }}
  #app-page-content .rank-rows .rank-card .rank-meta,
  #app-page-content .rank-rows .rank-card .rank-detail,
  #app-page-content .rank-rows .rank-card .rank-private,
  #app-page-content .rank-rows .rank-card .rank-detail-body,
  .rank-rows .rank-card .rank-meta,
  .rank-rows .rank-card .rank-detail,
  .rank-rows .rank-card .rank-private,
  .rank-rows .rank-card .rank-detail-body {{ margin-left:41px !important; }}
  #app-page-content .rank-rows .rank-card .rank-detail-body,
  .rank-rows .rank-card .rank-detail-body {{ grid-template-columns:minmax(0,1fr) !important; }}
  #app-page-content .rank-rows .rank-card.rank-champion .rank-honour-icon,
  #app-page-content .rank-rows .rank-card.rank-champion .rank-honour-icon svg,
  .rank-rows .rank-card.rank-champion .rank-honour-icon,
  .rank-rows .rank-card.rank-champion .rank-honour-icon svg {{ width:40px !important; height:40px !important; flex-basis:40px !important; }}
}}
</style>
<style id="stockbot-v2-template">{STOCKBOT_V2_TEMPLATE_CSS}</style>
<style id="hv2-global">{_HV2_GLOBAL_CSS}</style>
<style id="internal-top-loading">
#page-nav-loader{{position:fixed;left:0;right:0;top:env(safe-area-inset-top,0px);z-index:2147483001;height:3px;overflow:hidden;transform:translateY(-110%);opacity:0;transition:transform .12s cubic-bezier(.22,.8,.26,1),opacity .12s cubic-bezier(.22,.8,.26,1);pointer-events:none;display:block;background:transparent}}
#page-nav-loader.show{{transform:translateY(0);opacity:1}}
#page-nav-loader .nav-loader-card{{width:100%;height:3px;margin:0;padding:0;border:0;border-radius:0;background:transparent;box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none}}
#page-nav-loader .nav-loader-head{{display:none!important}}
#page-nav-loader .nav-loader-title,#page-nav-loader .nav-loader-spinner,#page-nav-loader .nav-loader-percent{{display:none!important}}
/* 導覽等待狀態不顯示估算百分比或開發診斷文字。 */
#page-nav-progress-card{{position:fixed;z-index:2147483000;top:calc(env(safe-area-inset-top,0px) + 14px);left:50%;transform:translateX(-50%);width:min(390px,calc(100vw - 28px));padding:13px 15px;border:1px solid #d8e3ec;border-radius:13px;background:rgba(250,252,254,.98);box-shadow:0 8px 26px rgba(29,41,57,.16);color:#27445d;display:none;box-sizing:border-box;pointer-events:none}}
#page-nav-progress-card{{display:none!important}}
#page-nav-progress-card.show{{
  position:fixed!important;z-index:2147483000!important;top:calc(env(safe-area-inset-top,0px) + 108px)!important;
  left:50%!important;right:auto!important;transform:translateX(-50%)!important;
  width:min(450px,calc(100vw - 22px))!important;box-sizing:border-box!important;
  display:flex!important;align-items:center!important;justify-content:space-between!important;gap:10px!important;
  padding:10px 11px!important;border:1px solid #BCD0DF!important;border-radius:12px!important;
  background:rgba(255,255,255,.98)!important;color:#173F59!important;
  box-shadow:0 6px 22px rgba(20,48,69,.18)!important;pointer-events:none!important;backdrop-filter:blur(8px)!important;
}}
#page-nav-progress-card.show:before{{content:"";position:absolute;left:0;right:0;top:0;height:3px;border-radius:12px 12px 0 0;
  background:linear-gradient(90deg,#245B82 0%,#4C91C5 45%,#7DB9D7 70%,#B99A67 100%)}}
#page-nav-progress-card.show #page-nav-progress-head{{flex:1;min-width:0;display:block!important;margin:0!important;padding:0!important;
  color:#173F59!important;font-size:12px!important;font-weight:900!important;line-height:1.35!important}}
#page-nav-progress-card.show #page-nav-progress-title{{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
#page-nav-progress-card.show #page-nav-progress-track{{display:none!important}}
#page-nav-progress-card.show #page-nav-progress-time{{display:inline-flex!important;flex:0 0 auto;align-items:center;justify-content:center;
  margin:0!important;padding:5px 8px!important;border-radius:8px!important;color:#FFFFFF!important;
  background:linear-gradient(90deg,#245B82 0%,#4C91C5 48%,#7DB9D7 72%,#B99A67 100%)!important;
  font-size:12px!important;font-weight:950!important;line-height:1.2!important;white-space:nowrap!important;
  font-variant-numeric:tabular-nums!important}}
#page-nav-progress-card.show #page-nav-progress-time:before{{content:"";display:inline-block;width:6px;height:6px;margin-right:5px;border-radius:50%;background:#FFFFFF;opacity:.95}}
@media(max-width:360px){{#page-nav-progress-card.show{{width:calc(100vw - 14px)!important;padding:8px!important;gap:6px!important}}
#page-nav-progress-card.show #page-nav-progress-head{{font-size:11px!important}}#page-nav-progress-card.show #page-nav-progress-time{{font-size:11px!important;padding:5px 6px!important}}}}
#page-nav-progress-head{{display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:12px;font-weight:800}}
#page-nav-progress-track{{height:5px;margin-top:10px;border-radius:99px;overflow:hidden;background:#e4ebf1}}
#page-nav-progress-bar{{height:100%;width:0;border-radius:99px;background:linear-gradient(90deg,#356b91,#7ba8c7,#b99a67);transition:width .2s linear}}
#page-nav-progress-time{{display:block;margin-top:6px;font-size:10.5px;line-height:1.35;color:#71879a;font-variant-numeric:tabular-nums}}
@media(prefers-reduced-motion:reduce){{#page-nav-progress-card{{animation:none}}#page-nav-progress-bar{{transition:none}}}}
#page-nav-loader .nav-loader-track{{display:block;height:3px;margin:0;border-radius:0;overflow:hidden;background:rgba(219,231,242,.40)}}
#page-nav-loader .nav-loader-bar{{position:relative;height:100%;width:0;border-radius:0;background:linear-gradient(90deg,#245B82,#4C91C5,#B99A67);transition:width .12s linear;overflow:hidden}}
#page-nav-loader.show .nav-loader-bar{{width:38%!important;animation:nav-progress-sweep 1.05s ease-in-out infinite}}
#page-nav-loader.done .nav-loader-bar{{width:100%!important;animation:none;transition:width .12s linear}}
#page-nav-loader .nav-loader-bar:after{{content:"";position:absolute;top:0;bottom:0;width:25%;left:-30%;background:rgba(255,255,255,.68);animation:nav-bar-shimmer 1s linear infinite}}
#page-nav-loader.done .nav-loader-bar:after{{animation:none;display:none}}
@keyframes nav-bar-shimmer{{to{{left:115%}}}}
@keyframes nav-progress-sweep{{0%{{transform:translateX(0)}}50%{{transform:translateX(85%)}}100%{{transform:translateX(0)}}}}
@media(prefers-reduced-motion:reduce){{#page-nav-loader,#page-nav-loader .nav-loader-bar,#page-nav-loader .nav-loader-bar:after{{transition:none!important;animation:none!important}}}}

/* 個股分析專用等待畫面：導覽開始即顯示暖白遮罩與動態研究指示，不只頂部細線。 */
#page-nav-progress-card.stock-analysis-loader.show{{
  inset:0!important;top:0!important;left:0!important;right:0!important;bottom:0!important;
  width:100vw!important;height:100vh!important;height:100dvh!important;max-width:none!important;
  transform:none!important;border:0!important;border-radius:0!important;padding:0!important;
  background:rgba(248,247,241,.97)!important;box-shadow:none!important;backdrop-filter:blur(5px)!important;
  display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;
  gap:12px!important;pointer-events:none!important;color:#26382f!important;
}}
#page-nav-progress-card.stock-analysis-loader.show:before{{
  content:"";position:static!important;display:block!important;flex:none!important;width:58px;height:58px;
  border:3px solid #dce5da;border-top-color:#557b62;border-right-color:#b49a6b;border-radius:50%;
  background:transparent!important;animation:stock-analysis-loader-spin .9s linear infinite!important;
}}
#page-nav-progress-card.stock-analysis-loader.show #page-nav-progress-head{{display:block!important;flex:none!important;text-align:center!important;margin:0!important;padding:0!important;color:#26382f!important;font-size:17px!important;font-weight:850!important;}}
#page-nav-progress-card.stock-analysis-loader.show #page-nav-progress-title{{white-space:normal!important;font-size:17px!important;color:#26382f!important;}}
#page-nav-progress-card.stock-analysis-loader.show #page-nav-progress-time{{display:block!important;flex:none!important;margin:0!important;padding:0!important;background:transparent!important;color:#7b857a!important;font-size:12px!important;font-weight:650!important;}}
#page-nav-progress-card.stock-analysis-loader.show #page-nav-progress-time:before{{display:none!important}}
#page-nav-progress-card.stock-analysis-loader.show #page-nav-progress-track{{display:block!important;width:min(260px,68vw)!important;height:5px!important;margin:2px 0 0!important;border-radius:99px!important;background:#e3e7df!important;overflow:hidden!important}}
#page-nav-progress-card.stock-analysis-loader.show #page-nav-progress-bar{{height:100%!important;width:36%!important;border-radius:99px!important;background:linear-gradient(90deg,#557b62,#b8c7a9,#b49a6b)!important;animation:nav-analysis-sweep 1.2s ease-in-out infinite alternate}}
@keyframes nav-analysis-sweep{{to{{transform:translateX(175%)}}}}
@media(prefers-reduced-motion:reduce){{#page-nav-progress-card.stock-analysis-loader.show #page-nav-progress-bar{{animation:none!important}}}}
@keyframes stock-analysis-loader-spin{{to{{transform:rotate(360deg)}}}}
@media(prefers-reduced-motion:reduce){{#page-nav-progress-card.stock-analysis-loader.show:before{{animation:none!important}}}}
/* Final iOS touch-state override: prevent the dark flash on holdings cards. */
.home-holdings-preview .home-holding-card > .home-holding-trigger,
.home-holdings-preview .home-holding-card > .home-holding-trigger:active,
.home-holdings-preview .home-holding-card > .home-holding-trigger:focus,
.home-holdings-preview .home-holding-card > .home-holding-trigger:focus-visible,
.home-holdings-preview .home-holding-card > .home-holding-trigger:active:focus {{
  -webkit-appearance:none!important; appearance:none!important;
  background:linear-gradient(100deg,var(--holding-tint,#F5F8F5),rgba(255,255,255,.98) 88%)!important;
  background-color:var(--holding-tint,#F5F8F5)!important; background-image:none!important;
  color:#17324D!important; -webkit-text-fill-color:#17324D!important;
  opacity:1!important; filter:none!important; -webkit-filter:none!important;
  mix-blend-mode:normal!important; box-shadow:none!important; outline:none!important;
  -webkit-tap-highlight-color:rgba(72,137,174,.08)!important;
}}
.home-holdings-preview .home-holding-card > .home-holding-trigger * {{
  -webkit-text-fill-color:currentColor;
}}
.home-holdings-preview .home-holding-card > .home-holding-trigger:active {{
  transform:scale(.995)!important;
  box-shadow:inset 0 0 0 1px rgba(112,151,177,.16)!important;
}}
.home-holdings-preview .home-holding-card > .home-holding-trigger .home-holding-chevron {{
  background:#fff!important; color:var(--holding-accent,#557b62)!important;
  -webkit-text-fill-color:var(--holding-accent,#557b62)!important;
}}
</style>
<style id="stockbot-motion-performance-v1">
@keyframes stockbot-rise-in{{from{{opacity:0;transform:translate3d(0,10px,0)}}to{{opacity:1;transform:translate3d(0,0,0)}}}}
@keyframes stockbot-focus-in{{from{{opacity:0;transform:scale(.985)}}to{{opacity:1;transform:scale(1)}}}}
@keyframes stockbot-row-in{{from{{opacity:0;transform:translate3d(0,6px,0)}}to{{opacity:1;transform:translate3d(0,0,0)}}}}
/* Each major area gets a short entrance in its own visual rhythm. */
body:not([data-app-view="portfolio"]) #app-page-content.app-page-enter :is(.daily-fast-hero,.daily-hero,.home-portfolio-card){{animation:stockbot-focus-in .28s cubic-bezier(.22,.8,.26,1) both}}
body:not([data-app-view="portfolio"]) #app-page-content.app-page-enter :is(.daily-fast-card,.portfolio-chart-card,.daily-operation-report){{animation:stockbot-rise-in .28s cubic-bezier(.22,.8,.26,1) both;animation-delay:35ms}}
body:not([data-app-view="positions"]) #app-page-content.app-page-enter :is(.position-card,.position-fast-card,.holding-card){{animation:stockbot-row-in .2s cubic-bezier(.22,.8,.26,1) both}}
body:not([data-app-view="positions"]) #app-page-content.app-page-enter :is(.position-card,.position-fast-card,.holding-card):nth-of-type(2){{animation-delay:25ms}}
body:not([data-app-view="positions"]) #app-page-content.app-page-enter :is(.position-card,.position-fast-card,.holding-card):nth-of-type(3){{animation-delay:50ms}}
body:not([data-app-view="positions"]) #app-page-content.app-page-enter :is(.position-card,.position-fast-card,.holding-card):nth-of-type(4){{animation-delay:75ms}}
#app-page-content.app-page-enter :is(.rank-situation,.rank-spotlight){{animation:stockbot-focus-in .28s cubic-bezier(.22,.8,.26,1) both}}
#app-page-content.app-page-enter .rank-card{{animation:stockbot-row-in .2s cubic-bezier(.22,.8,.26,1) both}}
#app-page-content.app-page-enter .rank-card:nth-of-type(2){{animation-delay:25ms}}
#app-page-content.app-page-enter .rank-card:nth-of-type(3){{animation-delay:50ms}}
#app-page-content.app-page-enter .rank-card:nth-of-type(4){{animation-delay:75ms}}
#app-page-content.app-page-enter .rank-card:nth-of-type(5){{animation-delay:100ms}}
body:not([data-app-view="screener"]) #app-page-content.app-page-enter :is(.wb-row,.wb-row-wrap,.more-group,.trade-row,.watchlist-row){{animation:stockbot-row-in .2s cubic-bezier(.22,.8,.26,1) both}}
#app-page-content.app-page-enter .market-chart-card,.market-page-enter .market-chart-card{{animation:stockbot-focus-in .28s cubic-bezier(.22,.8,.26,1) both}}
.market-chart-card.is-fullscreen{{animation:stockbot-focus-in .2s cubic-bezier(.22,.8,.26,1) both}}
.app-bottom-nav a,.top-nav a{{transition:color .2s cubic-bezier(.22,.8,.26,1),background-color .2s cubic-bezier(.22,.8,.26,1),transform .2s cubic-bezier(.22,.8,.26,1)}}
.app-bottom-nav a.on{{animation:stockbot-rise-in .2s cubic-bezier(.22,.8,.26,1) both}}
/* Defer painting long history sections until they approach the viewport. */
#app-page-content .leaderboard-history,#app-page-content .position-history,
#app-page-content .position-journal,#app-page-content .rank-chart-panel{{content-visibility:auto;contain-intrinsic-size:auto 360px}}
@media(prefers-reduced-motion:reduce){{#app-page-content.app-page-enter :is(.daily-fast-hero,.daily-hero,.home-portfolio-card,.daily-fast-card,.portfolio-chart-card,.daily-operation-report,.position-card,.position-fast-card,.holding-card,.rank-situation,.rank-spotlight,.rank-card,.wb-row,.wb-row-wrap,.more-group,.trade-row,.watchlist-row),#app-page-content.app-page-enter .market-chart-card,.market-page-enter .market-chart-card,.market-chart-card.is-fullscreen,.app-bottom-nav a.on{{animation:none!important;transition:none!important;transform:none!important}}}}
</style>
<style id="user-account-color-theme">{USER_UI_THEME_CSS}</style><!--/shell-->
<link rel="stylesheet" href="/static/ui-feedback.css?v=20270102-1">
<link rel="stylesheet" href="/static/app-shell.css?v=layout-0102">
<link rel="stylesheet" href="/static/workbench-mobile.css?v=screen-18">
<link rel="stylesheet" href="/static/app-experience.css?v=menu-0102">
<script defer src="/static/motion-core.js?v=3"></script>
<script defer src="/static/touch-feel.js?v=2"></script>
<script defer src="/static/motion-travel.js?v=3"></script>
<script defer src="/static/motion-settle.js?v=1"></script>
<script defer src="/static/motion-depth.js?v=3"></script>
<script defer src="/static/motion-stage.js?v=5"></script>
<script defer src="/static/motion-lists.js?v=1"></script>
<script defer src="/static/motion-stock.js?v=1"></script>
<script defer src="/static/motion-etf.js?v=1"></script>
<script defer src="/static/motion-hand.js?v=2"></script>
<script defer src="/static/ui-feedback.js?v=20261226-1"></script>
<script defer src="/static/app-experience.js?v=nav-1231c"></script>
<link rel="stylesheet" href="/static/page-skeleton.css?v=4">
<script defer src="/static/page-skeleton.js?v=5"></script>
<link rel="stylesheet" href="/static/pull-refresh.css?v=2">
<script defer src="/static/pull-refresh.js?v=4"></script>
<link rel="stylesheet" href="/static/motion-polish.css?v=4">
<script defer src="/static/motion-polish.js?v=2"></script>
<link rel="stylesheet" href="/static/active-etf-nav.css?v=8">
<script defer src="/static/active-etf-nav.js?v=12"></script>
<link rel="stylesheet" href="/static/shadow-fund.css?v=12">
<script defer src="/static/shadow-fund.js?v=2"></script>
<script defer src="/static/dashboard-motion.js?v=3"></script>
<script defer src="/static/page-anim.js?v=10"></script>
<script defer src="/static/institutional-chart.js?v=20261221-1"></script>
<script defer src="/static/workbench-kline.js?v=21"></script>
<script defer src="/static/notification-center.js?v=14"></script>
<link rel="stylesheet" href="/static/active-etf.css?v={ACTIVE_ETF_CSS_VERSION}">
<script defer src="/static/active-etf.js?v=15"></script>
<script defer src="/static/active-etf-lookup-v2.js?v=8"></script>
<script defer src="/static/active-etf-dashboard.js?v=16"></script>
<link rel="stylesheet" href="/static/trade-completion.css?v=20261225-1">
<link rel="stylesheet" href="/static/portfolio-polish.css?v=20261212-9">
<link rel="stylesheet" href="/static/app-polish.css?v=20261224-4">
<link rel="stylesheet" href="/static/today.css?v=home-1236">
<script defer src="/static/trade-completion.js?v=20261225-2"></script>
<script defer src="/static/settings-theme.js?v=style-1225"></script>
<script defer src="/static/medals.js?v=4"></script>
<script defer src="/static/medal-rewards.js?v=3"></script>
<script defer src="/static/industry-map.js?v=37"></script>
<script defer src="/static/position-allocation.js?v=20261227-1"></script>
<script defer src="/static/alloc-unroll.js?v=6"></script>
<script defer src="/static/market-pulse.js?v=9"></script>
<script defer src="/static/morning-brief.js?v=4"></script>
<script defer src="/static/lazy-panels.js?v=3"></script>
<script defer src="/static/review-boot.js?v=3"></script>
<script defer src="/static/fugle-live.js?v=20261228-1"></script>
<link rel="stylesheet" href="/static/theme-styles.css?v=style-1231">
<link rel="stylesheet" href="/static/redesign.css?v=rd-42">
<link rel="stylesheet" href="/static/theme-refine.css?v=refine-8">
<link rel="stylesheet" href="/static/touch-feel.css?v=2">
<link rel="stylesheet" href="/static/onboarding-tour.css?v=tour-13">
<script defer src="/static/onboarding-tour.js?v=home-1230"></script>
<script defer src="/static/push-invite.js?v=4"></script>
</head><body id="stockbot-app" class="{'auth-entry-page' if title == '登入台股 BOT' else ''}" data-sb-user="{_shell_user_tag()}" data-app-view="{html.escape(str(active_nav or 'page'), quote=True)}" data-stockbot-ui-version="v2-template-refactor">
<div id="page-nav-loader" aria-hidden="true">
  <div class="nav-loader-card">
    <div class="nav-loader-head">
      <div class="nav-loader-title">
        <span class="nav-loader-spinner"></span>
        <span id="page-nav-loader-title">正在開啟頁面</span>
      </div>
      <span class="nav-loader-percent" id="page-nav-loader-percent">0%</span>
    </div>
    <div class="nav-loader-track"><div class="nav-loader-bar" id="page-nav-loader-bar"></div></div>
  </div>
</div>
<div id="page-nav-progress-card" role="status" aria-live="polite" aria-atomic="true">
  <div id="page-nav-progress-head"><span id="page-nav-progress-title">正在載入頁面…</span></div>
  <div id="page-nav-progress-track"><div id="page-nav-progress-bar"></div></div>
  <small id="page-nav-progress-time" aria-hidden="true">已等待 0.0 秒</small>
</div>
<script id="internal-top-loading-js">
(function(){{
  const loader=document.getElementById('page-nav-loader');
  if(!loader)return;
  const bar=document.getElementById('page-nav-loader-bar');
  const pct=document.getElementById('page-nav-loader-percent');
  const title=document.getElementById('page-nav-loader-title');
  const progressCard=document.getElementById('page-nav-progress-card');
  const progressTitle=document.getElementById('page-nav-progress-title');
  const progressTime=document.getElementById('page-nav-progress-time');
  let active=false,hideTimer=0,resetTimer=0,progressRevealTimer=0,progressTimer=0,progressStartedAt=0,progressStartedPerf=0,progressElapsedBase=0,workbenchNavigationPending=false;

  function clearProgressTimers(){{
    window.clearTimeout(progressRevealTimer);window.clearInterval(progressTimer);
    progressRevealTimer=0;progressTimer=0;
  }}
  function paintElapsedTime(){{
    if(!active)return;
    // 使用 performance.now() 計算頁內經過時間，避免系統時間校正造成計時停住；
    // 跨整頁導覽時只把保存的牆鐘差值當作起始偏移。
    var sec=Math.max(0,progressElapsedBase+(performance.now()-progressStartedPerf)/1000);
    var text='已等待 '+sec.toFixed(1)+' 秒';
    if(progressTime)progressTime.textContent=text;
    if(sec>=7){{
      var slowTime=document.querySelector('.ui-feedback-route[data-state="waiting"] [data-route-elapsed]');
      if(slowTime)slowTime.textContent=text;
    }}
  }}

  window.showPageNavLoader=function(label, internalNavigation, handoffToNextPage){{
    label=label||'正在開啟頁面';
    var sameNavigation=active&&progressTitle&&progressTitle.textContent===label, now=Date.now(), savedStart=0, isWorkbenchHandoff=false;
    try{{
      savedStart=Number(sessionStorage.getItem('stockbot_nav_started_at')||0);
      var navQuery=new URLSearchParams(location.search);
      isWorkbenchHandoff=(location.pathname==='/web/workbench'&&navQuery.get('_nav')==='1');
    }}catch(ignore){{}}
    active=true;
    if(sameNavigation&&progressStartedAt){{
      // 同一個尚未完成的導覽可能會被共用函式啟動兩次；沿用這次導覽的起點。
    }}else if(isWorkbenchHandoff&&savedStart>0&&now>=savedStart&&now-savedStart<120000){{
      // 只有選股工作台使用整頁導覽，需要跨文件延續計時；一般頁面切換不能沿用舊時間。
      progressStartedAt=savedStart;
      progressStartedPerf=performance.now();
      progressElapsedBase=(now-savedStart)/1000;
    }}else{{
      progressStartedAt=now;
      progressStartedPerf=performance.now();
      progressElapsedBase=0;
    }}
    try{{
      if(handoffToNextPage||isWorkbenchHandoff)sessionStorage.setItem('stockbot_nav_started_at',String(progressStartedAt));
      else sessionStorage.removeItem('stockbot_nav_started_at');
    }}catch(ignore){{}}
    clearProgressTimers();
    window.clearTimeout(hideTimer);window.clearTimeout(resetTimer);
    if(title){{ title.textContent=label||'正在開啟頁面'; loader.setAttribute('aria-label',title.textContent); }}
    if(progressTitle)progressTitle.textContent=label||'正在開啟頁面';
    if(progressCard){{
      progressCard.classList.toggle('stock-analysis-loader',String(label||'').indexOf('個股概況')>=0||window.__stockAnalysisNavPending===true);
      if(!sameNavigation)progressCard.classList.remove('show');
      if(internalNavigation&&!progressCard.classList.contains('show')){{
        progressRevealTimer=window.setTimeout(function(){{if(active)progressCard.classList.add('show');}},700);
      }}else{{progressCard.classList.add('show');}}
    }}
    loader.classList.remove('done');loader.classList.add('show');
    progressTimer=window.setInterval(paintElapsedTime,250);
    paintElapsedTime();
  }};

  window.finishPageNavLoader=function(){{
    if(!active){{
      // 即使呼叫端已經完成或切頁被中斷，也要清掉舊的浮動提示與過期起始時間。
      clearProgressTimers();
      try{{sessionStorage.removeItem('stockbot_nav_started_at');}}catch(ignore){{}}
      if(progressCard)progressCard.classList.remove('show','stock-analysis-loader');
      loader.classList.remove('show');
      return;
    }}
    active=false;clearProgressTimers();window.__stockAnalysisNavPending=false;
    try{{sessionStorage.removeItem('stockbot_nav_started_at');}}catch(ignore){{}}
    loader.classList.add('done');
    hideTimer=window.setTimeout(function(){{
      loader.classList.remove('show');
      if(progressCard)progressCard.classList.remove('show','stock-analysis-loader');
      resetTimer=window.setTimeout(function(){{
        loader.classList.remove('done');
        if(bar)bar.style.width='0%';
      }},100);
    }},120);
  }};

  // 持股五大因子放在持久 shell，fragment 導航後仍可用；避免長 inline JS 造成 HTML 引號解析錯誤。
  (function(){{
    function esc(v){{return String(v==null?'':v).replace(/[&<>"']/g,function(c){{return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c];}});}}
    function status(r){{return r>=.8?'偏強':r>=.6?'中上':r>=.4?'中性':'偏弱';}}
    function cls(r){{return r>=.8?'strong':r>=.6?'mid':r>=.4?'neutral':'weak';}}
    function render(d){{
      if(!d||!d.ok)return '<div class="position-factor-empty">五大因子暫時無法載入：'+esc(d&&d.error||'未知錯誤')+'</div>';
      if(!d.scored)return '<div class="position-factor-empty">'+esc(d.note||'目前沒有可用的五大因子評分。')+'</div>';
      var fs=Array.isArray(d.factors)?d.factors:[];
      if(!fs.length)return '<div class="position-factor-empty">目前沒有可用的五大因子分項資料。</div>';
      var valid=fs.filter(function(x){{return Number(x.max)>0;}});
      var best=valid.slice().sort(function(a,b){{return (Number(b.value)/Number(b.max))-(Number(a.value)/Number(a.max));}})[0];
      var worst=valid.slice().sort(function(a,b){{return (Number(a.value)/Number(a.max))-(Number(b.value)/Number(b.max));}})[0];
      var bars=fs.map(function(x){{var v=Number(x.value)||0,m=Number(x.max)||0,r=m>0?Math.max(0,Math.min(1,v/m)):0;var details=Array.isArray(x.details)?x.details:[];var detailHtml=details.length?'<div class="position-factor-details">'+details.map(function(line){{return '<div>'+esc(line).replace(/&lt;b&gt;/g,'<b>').replace(/&lt;\\/b&gt;/g,'</b>')+'</div>';}}).join('')+'</div>':'';return '<details class="position-factor-item '+cls(r)+'"><summary class="position-factor-head"><span>'+esc(x.name)+'</span><b>'+v.toFixed(0)+' / '+m.toFixed(0)+'　'+status(r)+'　›</b></summary><div class="position-factor-track"><i style="width:'+(r*100).toFixed(1)+'%"></i></div>'+detailHtml+'</details>';}}).join('');
      var note='';
      if(best)note+='<b>目前相對較強：</b>'+esc(best.name)+'（'+status(Number(best.value)/Number(best.max))+'）。';
      if(worst&&(!best||worst.name!==best.name))note+=' <b>主要拖累：</b>'+esc(worst.name)+'（'+status(Number(worst.value)/Number(worst.max))+'）。';
      return '<div class="position-factor-overview"><div><small>五大因子綜合分數</small><b>'+esc(d.score==null?'—':Number(d.score).toFixed(0)+' 分')+'</b></div><em>'+esc(d.category||'個股')+'<br>資料日 '+esc(d.source_date||'未標日期')+'</em></div><div class="position-factor-list">'+bars+'</div>'+(note?'<div class="position-factor-note">'+note+'</div>':'')+'<div class="position-factor-source">分數沿用選股模型最近保存資料；不在手機端重新計算。</div>';
    }}
    window.loadPositionFactors=function(box){{
      if(!box||box.dataset.loaded==='1')return;
      var body=box.querySelector('.position-factors-body'),code=box.getAttribute('data-factor-code');
      if(!body||!code)return;
      box.dataset.loaded='1';
      body.innerHTML='<div class="position-factor-loading">正在載入五大因子…</div>';
      var token='';try{{token=new URLSearchParams(location.search).get('t')||localStorage.getItem('stockbot_web_token')||'';}}catch(ignore){{}}
      var url='/web/api/positions/factors?code='+encodeURIComponent(code)+(token?'&t='+encodeURIComponent(token):'');
      fetch(url,{{credentials:'same-origin',cache:'no-store'}}).then(function(r){{if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json();}}).then(function(d){{body.innerHTML=render(d);}}).catch(function(e){{box.dataset.loaded='';body.innerHTML='<div class="position-factor-empty">五大因子載入失敗：'+esc(e&&e.message||e)+'<br><small>請重新展開一次。</small></div>';}});
    }};
    document.addEventListener('click',function(e){{
      var summary=e.target.closest('.position-factors-trigger');
      if(!summary)return;
      var box=summary.closest('.position-factors');
      if(box)window.setTimeout(function(){{window.loadPositionFactors(box);}},0);
    }},true);
  }})();

  document.addEventListener('click',function(e){{
    const a=e.target.closest('a[href]');
    if(!a||e.defaultPrevented)return;
    if(a.target&&a.target!=='_self')return;
    if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
    const u=new URL(a.href,location.href);
    if(a.getAttribute('href').trim().startsWith('#')||
       (u.hash&&u.pathname===location.pathname&&u.search===location.search))return;
    if(u.origin!==location.origin)return;
    if(!u.pathname.startsWith('/web/'))return;
    if(u.href===location.href)return;
    if(a.matches('[data-im-local-view]')&&a.closest('#industry-map[data-im-local-ready]'))return;
    // 新手導覽按鈕在同一頁打開導覽卡、不換頁；不能叫出換頁計時，否則它永遠不會收起（曾卡 346 秒）。
    if(a.closest('[data-sb-tour-start]'))return;
    window.__stockAnalysisNavPending=(u.pathname==='/web/stock-analysis');
    if(a.dataset && a.dataset.appNav === '1')return; // SPA／分頁導覽由 switchAppPage 統一顯示單一頂部進度條。
    const labels={{
      '/web/':'正在開啟首頁',
      '/web/portfolio':'正在開啟首頁',
      '/web/positions':'正在開啟持股',
      '/web/stock-analysis':'正在載入個股概況',
      '/web/workbench':'正在開啟選股台'
    }};
    showPageNavLoader(labels[u.pathname]||'正在開啟頁面', true);
  }},true);

  try{{
    var bootQuery=new URLSearchParams(location.search);
    if(location.pathname==='/web/workbench'&&bootQuery.get('_nav')==='1'){{
      workbenchNavigationPending=true;
      window.showPageNavLoader('正在開啟選股工作台',true);
    }}
  }}catch(ignore){{}}
  window.addEventListener('pageshow',function(){{
    if(active&&!workbenchNavigationPending)finishPageNavLoader();
    if(!active){{
      if(progressCard)progressCard.classList.remove('show');
      loader.classList.remove('show','done');
    }}
    if(!workbenchNavigationPending){{
      clearProgressTimers();
      try{{sessionStorage.removeItem('stockbot_nav_started_at');}}catch(ignore){{}}
    }}
  }});
}})();
</script><div class="site-shell" id="stockbot-shell"><div class="wrap">
{header_html}
{etf_subnav}
{nav}
<main id="app-page-content" class="app-page-content">{body}</main>
<script src="/static/page-flags.js?v=1"></script>

<!--shell:js:app--><script>
(function() {{
  // 登入權杖只放在 HttpOnly cookie。舊版曾把權杖存進 localStorage：
  // 一律清掉；若此刻剛好是登入失效頁，就用 POST 本文（不放網址）把它換成
  // cookie 一次，讓既有主畫面 App 不必重新登入。
  try {{
    var savedToken = localStorage.getItem('stockbot_web_token');
    if (savedToken) {{
      localStorage.removeItem('stockbot_web_token');
      var loginText = (document.title + ' ' + document.body.innerText).slice(0, 600);
      if (/需要登入|登入狀態已失效/.test(loginText) && window.fetch) {{
        fetch('/web/session/adopt', {{method: 'POST', credentials: 'same-origin',
          headers: {{'Content-Type': 'application/json'}},
          body: JSON.stringify({{token: savedToken}})}})
          .then(function(r) {{ if (r.ok) window.location.reload(); }})
          .catch(function() {{}});
      }}
    }}
  }} catch (authError) {{
    // localStorage 在部分私密 WebView 可能被禁止，仍由 cookie／網址 token 工作。
  }}

  // 主畫面 App：Service Worker 提供離線頁並快取帶版本號的靜態檔；頁面資料不快取。
  try {{
    if ('serviceWorker' in navigator && window.isSecureContext) {{
      window.addEventListener('load', function() {{
        navigator.serviceWorker.register('/web/sw.js', {{scope: '/web/'}}).catch(function() {{}});
      }});
    }}
  }} catch (swError) {{}}

  function prefersReducedMotion() {{
    try {{ return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches; }}
    catch (ignore) {{ return false; }}
  }}

  // iOS／部分 LINE WebView 不提供 vibrate；不支援時只保留視覺回饋，不報錯。
  function haptic(kind) {{
    if (prefersReducedMotion() || !navigator.vibrate) return;
    var hapticMode = window.StockBotHaptics ? window.StockBotHaptics.mode() : 'full';
    if (hapticMode === 'off' || (hapticMode === 'lite' && kind !== 'success' && kind !== 'error' && kind !== 'medium')) return;
    try {{
      var pattern = kind === 'success' ? [8, 35, 8]
                  : kind === 'error' ? [16, 35, 16]
                  : kind === 'medium' ? 14 : 7;
      navigator.vibrate(pattern);
    }} catch (ignore) {{}}
  }}

  function pulse(target) {{
    if (window.StockBotUI || !target || prefersReducedMotion()) return;
    target.classList.remove('tap-pulse');
    void target.offsetWidth;
    target.classList.add('tap-pulse');
    window.setTimeout(function() {{ target.classList.remove('tap-pulse'); }}, 260);
  }}

  function isFeedbackTarget(target) {{
    return target && (target.matches('button,[data-haptic]') ||
      target.matches('.daily-focus a,.daily-card a,.app-bottom-nav a'));
  }}

  // 主導覽改為只替換內容 fragment：LINE WebView 不必每次切今日、持股、選股、排行
  // 都重建整張頁面。資料仍由每個既有 route／權杖 decorator 提供，未更改任何計算流程。
  var appContent = document.getElementById('app-page-content');
  var appNavBusy = false;
  var appNavKey = null;
  var appNavSeq = 0;
  var appNavController = null;
  var pageBehindNotices = null;
  var preloadedPages = new Map(), preloadAttempted = new Set();
  var preloadView = location.pathname;
  var preloadedData = new Map();
  var preloadTimer = 0, preloadJob = null;
  // 伺服器記憶體吃緊時會對預先載入回 429；之後一段時間不再逐頁重試，
  // 免得每次都多佔一條連線、拖慢使用者真正點的那一頁。
  var preloadPausedUntil = 0, preloadRetryTimer = 0;
  var noticePreload = null, noticeFetchedAt = -Infinity;
  function preloadNotifications() {{
    var bell = document.querySelector('.app-notice-link[data-notice-scope]');
    // 今日頁內容還沒進來就先不抓，免得和它搶伺服器；內容一到會再觸發一次。
    if (!bell || document.hidden || location.pathname !== '/web/portfolio' || !document.getElementById('hv2') ||
        noticePreload || performance.now() - noticeFetchedAt < 55000) return;
    var href = new URL(bell.href);
    var key = appViewKey(href.href);
    href.searchParams.set('fragment', '1');
    var controller = new AbortController();
    var timer = setTimeout(function() {{ controller.abort(); }}, 12000);
    noticeFetchedAt = performance.now();
    var job = {{key:key, controller:controller, result:fetch(href, {{
      credentials:'same-origin', cache:'no-store', priority:'low', signal:controller.signal
    }}).then(function(response) {{
      return response.ok && !response.redirected ? response.text() : '';
    }}).then(function(fragment) {{
      if (!fragment.includes('data-notice-ids=') || controller.signal.aborted) return '';
      preloadedPages.set(key, {{fragment:fragment, expiresAt:performance.now() + 180000}});
      if (window.StockBotNotifications) window.StockBotNotifications.preview(fragment);
      return fragment;
    }}).catch(function() {{ return ''; }}).finally(function() {{
      clearTimeout(timer);
      if (noticePreload === job) noticePreload = null;
    }})}};
    noticePreload = job;
  }}
  document.addEventListener('DOMContentLoaded', preloadNotifications, {{once:true}});
  document.addEventListener('stockbot:pagecontentready', preloadNotifications);
  document.addEventListener('visibilitychange', preloadNotifications);
  setInterval(preloadNotifications, 60000);
  var preloadTargets = {{
    '/web/positions': 'id="portfolio-v2"',
    '/web/leaderboard': 'id="rankTabs"',
    '/web/more': 'class="mp-group"', '/web/workbench': 'id="stockbot-workbench"'
  }};
  // 看過的頁面保留多久再重抓：底欄頁 3 分鐘（行情由 fugle-live 進頁後自己更新），主動ETF 資料 10 分鐘。
  var PAGE_KEEP_TTL = 180000;
  // 篩選／分類切換看過的結果在本頁暫存 2 分鐘，切回去立刻出現；不額外向伺服器要資料。
  var filterPages = new Map(), FILTER_TTL = 120000;
  var filterPaths = {{'/web/industry-map':1, '/web/workbench':1, '/web/screener':1}};
  // 「今日」不預載（伺服器要算 6–9 秒），但看過一次後切回來直接用。
  var revisitTargets = Object.assign({{'/web/portfolio': 'id="hv2"'}}, preloadTargets);
  // 跟持股無關、可以存進分頁 sessionStorage 撐過整頁重新載入的頁面。
  var storablePaths = {{'/web/active-etf':1, '/web/more':1, '/web/workbench':1}};
  function appViewKey(href) {{
    var url = new URL(href, window.location.href);
    ['fragment','_nav','fast'].forEach(function(key) {{ url.searchParams.delete(key); }});
    if (url.pathname === '/web/active-etf') {{
      ['snapshot','etf_ui','research_batch'].forEach(function(param) {{ url.searchParams.delete(param); }});
      if (url.origin === location.origin && !url.searchParams.has('t')) {{
        var etfTab = document.querySelector('.app-bottom-nav a[href^="/web/active-etf"]');
        var shellToken = etfTab && new URL(etfTab.href).searchParams.get('t');
        if (shellToken) url.searchParams.set('t', shellToken);
      }}
      if (url.searchParams.get('view') === 'flows' && url.searchParams.get('start') && !url.searchParams.get('end')) {{
        url.searchParams.set('end', url.searchParams.get('start'));
      }}
      if (url.searchParams.get('view') === 'research') {{
        ['symbol','back'].forEach(function(param) {{ if (!url.searchParams.get(param)) url.searchParams.delete(param); }});
        if (url.searchParams.get('window') === '60') url.searchParams.delete('window');
      }}
    }}
    url.searchParams.sort();
    return url.pathname + url.search;
  }}
  var appCurrentViewKey = appViewKey(window.location.href);
  var appRouteKeys = {{
    '/web/portfolio':'portfolio','/web/positions':'positions','/web/workbench':'screener','/web/active-etf':'active_etf',
    '/web/leaderboard':'leaderboard','/web/trades':'trades','/web/calendar':'more',
    '/web/settings':'settings','/web/more':'more','/web/chips':'screener',
    '/web/industry-map':'industry_map','/web/stocks':'stocks','/web/stock-analysis':'stocks','/web/notifications':'notifications'
  }};
  var appTitles = {{
    '/web/portfolio':'今日','/web/positions':'持股','/web/workbench':'選股','/web/active-etf':'主動式 ETF',
    '/web/leaderboard':'排行榜','/web/trades':'紀錄','/web/calendar':'行事曆',
    '/web/settings':'設定','/web/more':'更多','/web/chips':'籌碼超人',
    '/web/industry-map':'產業地圖','/web/stocks':'個股概況','/web/stock-analysis':'個股概況','/web/notifications':'通知台'
  }};
  appRouteKeys['/web/medals'] = 'more'; appTitles['/web/medals'] = '成就勳章';
  appRouteKeys['/web/review'] = 'portfolio'; appTitles['/web/review'] = '所有回顧';
  // 賣出後走勢：定義在殼層而不是片段裡。
  // 片段內的腳本標籤在這個環境不會執行（實測過三版都沒用）。
  // 但殼層腳本一定會跑——籌碼分布的 window.loadPositionChips 就是這樣做的，
  // 而那個是能用的。所以照同一套來。
  window.loadTradeHabitsAfter = function (btn) {{
    var box = document.getElementById('habitsAfterBox');
    if (!box || box.dataset.loaded === '1') return;
    box.dataset.loaded = '1';
    if (btn) {{ btn.disabled = true; btn.textContent = '計算中…'; }}
    box.innerHTML = '<div class="sub" style="margin-top:8px">'
      + '正在抓取每一檔的目前報價…</div>';
    var tk = '';
    try {{
      tk = new URLSearchParams(window.location.search).get('t')
           || localStorage.getItem('stockbot_web_token') || '';
    }} catch (ignore) {{ tk = ''; }}
    fetch('/web/api/trade-habits?after=1' + (tk ? ('&t=' + encodeURIComponent(tk)) : ''),
          {{ credentials: 'same-origin' }})
      .then(function (r) {{
        if (!r.ok) throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
        return r.text();
      }})
      .then(function (html) {{
        box.innerHTML = html;
        if (btn) btn.parentNode.removeChild(btn);
      }})
      .catch(function (e) {{
        box.dataset.loaded = '';
        if (btn) {{ btn.disabled = false; btn.textContent = '計算「賣出後的走勢」'; }}
        box.innerHTML = '<div class="sub" style="margin-top:8px">載入失敗：'
          + (e && e.message ? e.message : e) + '</div>';
      }});
  }};
  function upgradePreviewFragment(pathname, search) {{
    if (pageBehindNotices) return;
    // The staged document already owns its detail request, including retries.
    if (appContent.querySelector('#detail-status')) return;
    // 片段導覽沒有「先給預覽、再補完整」的機制——拿到什麼就顯示什麼。
    // 首次整頁載入的殼層有這套（finish() 裡的 detail 請求），
    // 但那段抓的是 #content，片段導覽用的是 #app-page-content，走不到。
    //
    // 結果是：只要伺服器回了預覽殼，畫面就永遠停在
    // 「系統正在跑・正在整合完整首頁」，即時貢獻與輪詢腳本都不會出現。
    //
    // 這裡在插入後檢查一次：還是預覽就自己去要完整版。
    var preview = appContent.querySelector('.daily-fast-sync, [data-fast-preview]');
    if (!preview) return;
    function previewIsCurrent() {{
      return preview.isConnected && appContent.contains(preview);
    }}
    var params = new URLSearchParams(search || window.location.search);
    params.set('fragment', '1');
    params.delete('fast');          // 關鍵：不帶 fast 才會拿到完整內容
    var full = pathname + '?' + params.toString();
    var tries = 0;
    function load() {{
      if (!previewIsCurrent()) return;
      tries += 1;
      fetch(full, {{credentials: 'same-origin', cache: 'no-store'}})
        .then(function (r) {{
          if (!r.ok) throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
          return r.text();
        }})
        .then(function (html) {{
          if (!previewIsCurrent() || html.trim() === 'AUTH_EXPIRED') return;
          var host = pageBehindNotices && pageBehindNotices.content.contains(preview)
            ? pageBehindNotices.content : appContent;
          if (host === appContent) document.dispatchEvent(new CustomEvent('stockbot:pageleaving'));
          host.innerHTML = html;
          executeFragmentScripts(host);
          document.dispatchEvent(new CustomEvent('stockbot:pagecontentready'));
          if (host === appContent && window.StockBotUI && pathname === '/web/portfolio') {{
            var restored = window.StockBotUI.restoreView(appCurrentViewKey);
            if (restored) window.scrollTo({{top:restored, behavior:'instant'}});
          }}
        }})
        .catch(function (e) {{
          if (!previewIsCurrent()) return;
          // 完整內容比較慢，逾時或短暫 5xx 都重試；
          // 但要把狀態寫出來，不要讓人對著「正在整合」乾等。
          var note = appContent.querySelector('.daily-fast-sync p, .daily-fast-sync div');
          if (tries < 6) {{
            if (note) note.textContent = '完整內容尚未回應，5 秒後自動重試（第 '
              + tries + ' 次）…';
            window.setTimeout(load, 5000);
          }} else if (note) {{
            note.textContent = '完整內容載入失敗：'
              + (e && e.message ? e.message : e) + '，請下拉重新整理。';
          }}
        }});
    }}
    load();
  }}
  function executeFragmentScripts(container) {{
    container.querySelectorAll('script').forEach(function(oldScript) {{
      var replacement = document.createElement('script');
      Array.prototype.slice.call(oldScript.attributes).forEach(function(attr) {{
        replacement.setAttribute(attr.name, attr.value);
      }});
      replacement.text = oldScript.text || oldScript.textContent || '';
      oldScript.parentNode.replaceChild(replacement, oldScript);
    }});
  }}
  function setAppNavState(path) {{
    var key = appRouteKeys[path] || '';
    var links = Array.from(document.querySelectorAll('[data-app-nav-key]'));
    var selectedKey = key;
    if (selectedKey && !links.some(function(link) {{ return link.dataset.appNavKey === selectedKey; }})) selectedKey = 'more';
    document.body.dataset.appView = key || 'page';
    var workbenchCss = document.getElementById('workbench-route-css');
    if (workbenchCss) workbenchCss.media = path === '/web/workbench' ? 'all' : 'not all';
    function select(link, active) {{
      link.classList.toggle('on', active);
      if (active) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current');
    }}
    links.forEach(function(link) {{
      select(link, !!selectedKey && link.dataset.appNavKey === selectedKey);
    }});
    window.StockBotEtfNav?.syncSelection?.();
    var bell = document.querySelector('.app-notice-link');
    if (bell) select(bell, path === new URL(bell.href, window.location.href).pathname);
    var h1 = document.querySelector('.app-header h1');
    if (h1 && appTitles[path]) h1.textContent = appTitles[path];
    if (appTitles[path]) document.title = appTitles[path] + '｜台股 BOT';
  }}
  // 選股頁樣式在其他頁先載入但不套用；切過去前確認已下載，避免內容先以無樣式出現。
  // 其他頁把自己的樣式放在內容裡；先下載好再換內容，才不會先擠成一團再跳開。
  function fragmentCssReady(fragment) {{
    var wanted = Array.from(fragment.matchAll(/<link[^>]+rel="stylesheet"[^>]+href="([/]static[/][^"]+)"/g), function(m) {{ return m[1]; }});
    var held = Array.from(document.head.querySelectorAll('link[data-route-css]'));
    return Promise.all(wanted.filter(function(href) {{ return !held.some(function(link) {{ return link.dataset.routeCss === href; }}); }}).map(function(href) {{
      return new Promise(function(resolve) {{
        var link = document.createElement('link');
        link.rel = 'stylesheet'; link.media = 'not all'; link.dataset.routeCss = href;
        link.onload = resolve;
        link.onerror = function() {{ link.remove(); resolve(); }};
        window.setTimeout(resolve, 1500);
        link.href = href;
        document.head.appendChild(link);
        held.push(link);
      }});
    }})).then(function() {{
      return function() {{ held.forEach(function(link) {{ link.media = wanted.includes(link.dataset.routeCss) ? 'all' : 'not all'; }}); }};
    }});
  }}
  function workbenchCssReady() {{
    var link = document.getElementById('workbench-route-css');
    if (!link || link.sheet) return Promise.resolve();
    return new Promise(function(resolve) {{
      link.addEventListener('load', resolve, {{once:true}});
      link.addEventListener('error', resolve, {{once:true}});
      window.setTimeout(resolve, 3000);
    }});
  }}
  function showAppToast(message, kind) {{
    var old = document.querySelector('.app-ux-toast');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var toast = document.createElement('div');
    toast.className = 'app-ux-toast ' + (kind === 'error' ? 'error' : 'success');
    toast.setAttribute('role','status');
    toast.textContent = message;
    document.body.appendChild(toast);
    window.setTimeout(function() {{ if (toast.parentNode) toast.parentNode.removeChild(toast); }}, 1800);
  }}
  function ensureTopNavLoadingForFullNavigation(title, steps) {{
    if (window.showPageNavLoader) window.showPageNavLoader(title || '正在開啟頁面');
  }}
  function finishTopNavLoading() {{
    if (window.finishPageNavLoader) window.finishPageNavLoader();
  }}
  function showLocalPageLoading(message) {{
    // V254：所有分頁共用固定在 viewport 頂端的彩色進度條與秒數膠囊。
    // 不再把計時器插在可捲動內容內，避免使用者捲動後找不到載入秒數。
    if (window.showPageNavLoader) window.showPageNavLoader(message || '正在開啟頁面', true);
  }}
  function hideLocalPageLoading() {{
    var banner = document.getElementById('app-page-local-loading');
    if (banner && banner._elapsedTimer) window.clearInterval(banner._elapsedTimer);
    if (banner && banner.parentNode) banner.parentNode.removeChild(banner);
  }}
  window.stockBotFinishPageLoading = finishTopNavLoading;

  function appTabDirection(path) {{
    var tabs = Array.from(document.querySelectorAll('.app-bottom-nav .bottom-inner:not([hidden]) a'));
    var current = tabs.findIndex(function(tab) {{ return tab.matches('[aria-current="page"]'); }});
    var next = tabs.findIndex(function(tab) {{ return new URL(tab.href).pathname === path; }});
    return current >= 0 && next >= 0 && current !== next ? (next > current ? 'forward' : 'backward') : '';
  }}

  function cancelAppPageRequest() {{
    appNavSeq += 1;
    if (appNavController) appNavController.abort();
    appNavController = null;
    appNavBusy = false;
    appNavKey = null;
    appContent.removeAttribute('aria-busy');
    appContent.classList.remove('app-page-loading');
    if (window.StockBotUI) window.StockBotUI.routeEnd(null);
    window.StockBotExperience?.finishNavigation?.();
    finishTopNavLoading();
  }}

  function stopPagePreload() {{
    window.clearTimeout(preloadTimer);
    preloadTimer = 0;
    if (preloadJob) preloadJob.controller.abort();
  }}

  function preloadDataPath(path) {{
    return '';       // 目前沒有哪一頁需要另外預抓資料
  }}

  function preloadDataKey(url) {{
    var keyUrl = new URL(url, location.href);
    if (keyUrl.origin !== location.origin) return '';
    if (!keyUrl.searchParams.get('t')) keyUrl.searchParams.delete('t');
    return appViewKey(keyUrl.href);
  }}

  // 新手導覽用：在背景先把下一個要介紹的頁面抓好，切過去直接顯示。
  var prefetching = {{}};
  window.stockBotPrefetchPage = function(href) {{
    var url = new URL(href, location.href);
    if (url.origin !== location.origin) return Promise.resolve(false);
    var key = appViewKey(url.href), saved = preloadedPages.get(key);
    if (saved && saved.expiresAt > performance.now()) return Promise.resolve(true);
    if (key === appCurrentViewKey) return Promise.resolve(true);
    if (prefetching[key]) return prefetching[key];
    url.searchParams.set('fragment', '1');
    prefetching[key] = fetch(url.pathname + url.search, {{credentials:'same-origin', cache:'no-store'}})
      .then(function(response) {{ return response.ok && !response.redirected ? response.text() : ''; }})
      .then(function(fragment) {{
        if (!fragment || fragment.trim() === 'AUTH_EXPIRED') return false;
        if (etfSnapshotView(url) && /class="active-etf[ "]/.test(fragment)) {{ rememberEtfSnapshot(key, fragment); return true; }}
        var marker = revisitTargets[url.pathname];
        if (!marker || !fragment.includes(marker) || fragment.includes('data-fast-preview') || fragment.includes('daily-fast-sync')) return false;
        preloadedPages.set(key, {{fragment:fragment, expiresAt:performance.now() + PAGE_KEEP_TTL, keep:true}});
        preloadAttempted.add(key);
        savePageStore();
        return true;
      }})
      .catch(function() {{ return false; }})
      .finally(function() {{ delete prefetching[key]; }});
    return prefetching[key];
  }};

  window.stockBotFetchPreloaded = function(url, options) {{
    var key = preloadDataKey(url);
    var saved = key && preloadedData.get(key);
    if (saved && saved.expiresAt > performance.now()) return Promise.resolve(new Response(saved.body));
    if (saved) preloadedData.delete(key);
    if (key && preloadJob && preloadJob.dataKey === key) {{
      return preloadJob.data.then(function(body) {{
        if (options.signal && options.signal.aborted) throw new DOMException('Aborted', 'AbortError');
        if (!body) return fetch(url, options);
        return new Response(body);
      }});
    }}
    return fetch(url, options).then(function(response) {{
      // 選股資料也留一份，切回選股不必再等一次；還在建置中的結果不留。
      if (!key || !response.ok || response.redirected) return response;
      response.clone().text().then(function(body) {{
        try {{
          var data = JSON.parse(body);
          if (data.ok && Array.isArray(data.rows) && !(data.meta && data.meta.building)) {{
            preloadedData.set(key, {{body:body, expiresAt:performance.now() + PAGE_KEEP_TTL}});
          }}
        }} catch (ignore) {{}}
      }}).catch(function() {{}});
      return response;
    }});
  }};

  function etfSnapshotView(url) {{
    if (url.pathname !== '/web/active-etf' || url.searchParams.has('refresh')) return false;
    if (['research','flows'].includes(url.searchParams.get('view'))) return true;
    return !['q','holding','fund','issuer','period','sort','all'].some(function(key) {{ return url.searchParams.has(key); }});
  }}

  function rememberEtfSnapshot(key, fragment) {{
    preloadedPages.delete(key);
    preloadedPages.set(key, {{fragment:fragment, expiresAt:performance.now() + ETF_SNAPSHOT_TTL, etf:true, keep:true}});
    var etfKeys = Array.from(preloadedPages.keys()).filter(function(item) {{ return item.split('?')[0] === '/web/active-etf'; }});
    if (etfKeys.length > 21) preloadedPages.delete(etfKeys[0]);
    savePageStore();
  }}

  // 看過的主動ETF、更多、選股頁面另存一份在這個分頁的 sessionStorage：整頁重新載入後，
  // 切回看過的頁面直接顯示，不必再向伺服器要一次（正式站每次 1–7 秒）。
  // 今日、持股跟持股資料有關，只留在記憶體，重新載入就重抓。
  // 以帳號雜湊分開；「重新整理」或換帳號就清掉。
  var ETF_SNAPSHOT_TTL = 600000, PAGE_STORE_KEY = 'sb_page_snap_v1', PAGE_STORE_MAX = 2400000;
  var pageStoreUser = (document.body && document.body.dataset.sbUser) || '', pageStoreTimer = 0;
  try {{ sessionStorage.removeItem('sb_etf_snap_v1'); }} catch (ignore) {{}}
  function isEtfKey(item) {{ return item.split('?')[0] === '/web/active-etf'; }}
  function savePageStore() {{
    if (!pageStoreUser) return;
    window.clearTimeout(pageStoreTimer);
    pageStoreTimer = window.setTimeout(function() {{
      var items = {{}}, total = 0, nowWall = Date.now(), nowPerf = performance.now();
      Array.from(preloadedPages.keys()).filter(function(item) {{ return storablePaths[item.split('?')[0]]; }}).reverse().forEach(function(item) {{
        var entry = preloadedPages.get(item), left = entry && entry.keep ? entry.expiresAt - nowPerf : 0;
        if (left <= 0 || total + entry.fragment.length > PAGE_STORE_MAX) return;
        items[item] = {{html:entry.fragment, until:nowWall + left}};
        total += entry.fragment.length;
      }});
      try {{ sessionStorage.setItem(PAGE_STORE_KEY, JSON.stringify({{user:pageStoreUser, items:items}})); }}
      catch (ignore) {{ clearPageStore(); }}
    }}, 250);
  }}
  function clearPageStore() {{
    window.clearTimeout(pageStoreTimer);
    try {{ sessionStorage.removeItem(PAGE_STORE_KEY); }} catch (ignore) {{}}
  }}
  function restorePageStore() {{
    var store = null;
    try {{ store = JSON.parse(sessionStorage.getItem(PAGE_STORE_KEY) || 'null'); }} catch (ignore) {{}}
    if (!store || !store.items) return;
    if (!pageStoreUser || store.user !== pageStoreUser) {{ clearPageStore(); return; }}
    var nowWall = Date.now(), nowPerf = performance.now();
    Object.keys(store.items).reverse().forEach(function(item) {{
      var saved = store.items[item], left = saved && saved.html ? saved.until - nowWall : 0;
      if (left > 0 && left <= ETF_SNAPSHOT_TTL && storablePaths[item.split('?')[0]] && !preloadedPages.has(item)) {{
        preloadedPages.set(item, {{fragment:saved.html, expiresAt:nowPerf + left, etf:isEtfKey(item), keep:true}});
        preloadAttempted.add(item);
      }}
    }});
  }}
  restorePageStore();

  function pagePreloadCandidates() {{
    var inEtf = location.pathname === '/web/active-etf';
    var targets = inEtf ? Array.from(document.querySelectorAll('.etfi-detail-links a,.etfi-tabs a,.etfi-period a'))
      .concat(Array.from(document.querySelectorAll('[data-etf-nav-group="etf"] a')))
      .map(function(link) {{ return new URL(link.href); }}).filter(etfSnapshotView) : Object.keys(preloadTargets).map(function(path) {{
      var link = document.querySelector('.app-bottom-nav a[data-app-nav="1"][href^="' + path + '"]');
      return link ? new URL(link.href) : null;
    }});
    return targets.filter(function(url) {{
      if (!url || url.origin !== location.origin) return false;
      var key = appViewKey(url.href), saved = preloadedPages.get(key);
      return key !== appCurrentViewKey && !preloadAttempted.has(key) &&
        !(saved && saved.expiresAt > performance.now());
    }});
  }}

  function schedulePagePreload() {{
    var connection = navigator.connection;
    if (performance.now() < preloadPausedUntil) return;
    if (preloadTimer || preloadJob || appNavBusy || document.hidden || !window.AbortController ||
        (appContent && appContent.querySelector('.wb-short-active')) ||
        !appContent || appContent.querySelector('.daily-fast-sync,[data-fast-preview]') ||
        appContent.querySelector('#loading:not(.is-complete)') ||
        (location.pathname === '/web/portfolio' && !appContent.querySelector('#hv2,.welcome-editorial,.sb-quest')) ||
        (connection && (connection.saveData || /2g$/.test(connection.effectiveType || '')))) return;
    if (!pagePreloadCandidates().length) return;
    preloadTimer = window.setTimeout(function() {{
      preloadTimer = 0;
      if (appNavBusy || document.hidden || appContent.querySelector('.wb-short-active')) return;
      var url = pagePreloadCandidates()[0];
      if (!url) return;
      var key = appViewKey(url.href), controller = new AbortController();
      var current = new URL(location.href);
      var batchResearch = url.searchParams.get('view') === 'research' && (current.searchParams.get('view') !== 'research' ||
        (current.searchParams.get('window') || '60') === (url.searchParams.get('window') || '60'));
      var job = {{ key:key, controller:controller, research:batchResearch }};
      preloadJob = job;
      preloadAttempted.add(key);
      url.searchParams.set('fragment', '1');
      if (batchResearch) url.searchParams.set('research_batch', '1');
      var deadline = window.setTimeout(function() {{ controller.abort(); }}, 9000);
      var preloadOptions = {{
        credentials:'same-origin', cache:'no-store', priority:'low', signal:controller.signal,
        headers:{{'X-StockBot-Preload':'1'}}
      }};
      job.fragmentResult = fetch(url, preloadOptions)
        .then(function(response) {{
          if (response.status === 429) {{
            // 預載被伺服器暫緩：依 Retry-After 暫停，時間到再補抓這一頁。
            var retryAfter = Math.min(120, Math.max(3, Number(response.headers.get('Retry-After')) || 120));
            preloadPausedUntil = performance.now() + retryAfter * 1000;
            job.retryAfter = retryAfter;
          }}
          if (!response.ok || response.redirected) return '';
          if (!batchResearch) return response.text();
          return response.json().then(function(packet) {{
            if (controller.signal.aborted) return '';
            for (var entry of packet.fragments || []) {{
              if (!entry.html || entry.html.trim() === 'AUTH_EXPIRED') continue;
              for (var href of entry.urls) {{
                var related = new URL(href, location.origin);
                if (url.searchParams.get('t')) related.searchParams.set('t', url.searchParams.get('t'));
                rememberEtfSnapshot(appViewKey(related.href), entry.html);
              }}
            }}
            return preloadedPages.get(key)?.fragment || '';
          }});
        }})
        .then(function(fragment) {{
          var etf = etfSnapshotView(url);
          var marker = etf ? 'class="active-etf ' : preloadTargets[url.pathname];
          if (controller.signal.aborted || !marker || !fragment.includes(marker) ||
              fragment.trim() === 'AUTH_EXPIRED') return '';
          if (etf) {{
            rememberEtfSnapshot(key, fragment);
            preloadAttempted.delete(key);
          }} else {{
            preloadedPages.set(key, {{fragment:fragment, expiresAt:performance.now() + PAGE_KEEP_TTL, keep:true}});
            savePageStore();
          }}
          return fragment;
        }}).catch(function() {{ return ''; }});
      job.result = job.fragmentResult.then(function(fragment) {{
          if (!fragment || controller.signal.aborted) return fragment;
          var dataPath = preloadDataPath(url.pathname);
          if (dataPath) {{
            var dataUrl = new URL(dataPath, location.origin);
            dataUrl.searchParams.set('fragment', '1');
            if (url.searchParams.get('t')) dataUrl.searchParams.set('t', url.searchParams.get('t'));
            job.dataKey = preloadDataKey(dataUrl.href);
            job.data = fetch(dataUrl, preloadOptions)
              .then(function(response) {{ return response.ok && !response.redirected ? response.text() : ''; }})
              .then(function(body) {{
                if (!body || controller.signal.aborted) return '';
                var data = JSON.parse(body);
                var ready = dataPath.indexOf('/workbench/') >= 0 ?
                  data.ok && Array.isArray(data.rows) && !(data.meta && data.meta.building) : data.ok !== false && data.snapshot;
                if (!ready) return '';
                preloadedData.set(job.dataKey, {{body:body, expiresAt:performance.now() + PAGE_KEEP_TTL}});
                return body;
              }}).catch(function() {{ return ''; }});
            return job.data.then(function() {{ return fragment; }});
          }}
          return fragment;
        }})
        .catch(function() {{ return ''; }})
        .finally(function() {{
          window.clearTimeout(deadline);
          if (preloadJob === job) preloadJob = null;
          if (job.interrupted) preloadAttempted.delete(key);
          if (job.retryAfter) {{
            preloadAttempted.delete(key);
            window.clearTimeout(preloadRetryTimer);
            preloadRetryTimer = window.setTimeout(schedulePagePreload, job.retryAfter * 1000 + 50);
          }}
          schedulePagePreload();
        }});
    }}, location.pathname === '/web/active-etf' ? 0 : 1000);
  }}

  function sameResearchGroup(key, target) {{
    var current = new URL(key, location.origin);
    if (target.pathname !== current.pathname || target.searchParams.get('view') !== 'research') return false;
    return ['fund','symbol','window','back','t'].every(function(field) {{
      var fallback = field === 'window' ? '60' : '';
      return (target.searchParams.get(field) || fallback) === (current.searchParams.get(field) || fallback);
    }});
  }}

  function resetPagePreloads(event) {{
    stopPagePreload();
    // App 進背景或離開頁面：看過的頁面留著（各自有保留時間），只停掉進行中的預載。
    // 持股有變動：今日、持股等頁面作廢；主動ETF 資料是盤後資料，只有「重新整理」才清。
    var backgrounded = event && (event.type === 'visibilitychange' || event.type === 'pagehide');
    Array.from(preloadedPages.keys()).forEach(function(item) {{
      var entry = preloadedPages.get(item);
      if (!(entry?.etf || (backgrounded && entry?.keep))) preloadedPages.delete(item);
    }});
    if (!backgrounded) {{ preloadedData.clear(); filterPages.clear(); }}
    preloadAttempted.clear();
    noticeFetchedAt = -Infinity;
  }}
  // 加入或取消支撐壓力提醒後，先前預載的通知台就舊了。
  document.addEventListener('stockbot:noticeschanged', function() {{
    Array.from(preloadedPages.keys()).forEach(function(item) {{
      if (item.split('?')[0] === '/web/notifications' || item.indexOf('view=research') > 0) preloadedPages.delete(item);
    }});
    if (noticePreload) noticePreload.controller.abort();
    noticeFetchedAt = -Infinity;
  }});
  document.addEventListener('stockbot:pagecontentready', function() {{
    if (location.pathname === '/web/portfolio' && preloadView !== location.pathname) {{
      preloadAttempted.clear();
    }}
    var etfContent = etfSnapshotView(new URL(location.href)) && appContent?.querySelector('.active-etf');
    if (etfContent && !preloadedPages.has(appCurrentViewKey)) {{
      rememberEtfSnapshot(appCurrentViewKey, etfContent.outerHTML);
    }}
    preloadView = location.pathname;
    if (etfContent) window.setTimeout(schedulePagePreload, 0);
    else schedulePagePreload();
  }});
  document.addEventListener('stockbot:shorttermactive', stopPagePreload);
  document.addEventListener('stockbot:homedetailready', schedulePagePreload);
  document.addEventListener('stockbot:positionschanged', function() {{
    resetPagePreloads();
    schedulePagePreload();
  }});
  document.addEventListener('DOMContentLoaded', schedulePagePreload, {{once:true}});
  document.addEventListener('visibilitychange', function() {{
    if (document.hidden) resetPagePreloads({{type:'visibilitychange'}}); else schedulePagePreload();
  }});
  window.addEventListener('pagehide', resetPagePreloads);
  // 送出任何表單（新增、賣出、修改持股或設定）後，今日／持股的舊畫面不能再拿來用。
  document.addEventListener('submit', function(e) {{
    var f = e.target;
    // GET 篩選表單只是換個看法，不是改資料，不必清掉預載。
    if (f && f.getAttribute && (f.getAttribute('method') || 'get').toLowerCase() === 'get') return;
    resetPagePreloads(); savePageStore();
  }}, true);

  function noticeReturnUrl() {{
    var value = pageBehindNotices?.url || history.state?.stockbotNoticeReturn;
    if (!value) return null;
    try {{
      var url = new URL(value, location.origin);
      return url.origin === location.origin && url.pathname.startsWith('/web/') &&
        url.pathname !== '/web/notifications' ? url : null;
    }} catch (ignore) {{ return null; }}
  }}

  function syncNoticeReturnLink() {{
    var link = appContent?.querySelector('.notice-home-link');
    var url = noticeReturnUrl();
    if (!link || !url) return;
    link.href = url.href;
    var label = link.querySelector('[data-notice-return-label]');
    if (label) label.textContent = appTitles[url.pathname] ? '返回' + appTitles[url.pathname] : '返回上一頁';
  }}
  document.addEventListener('DOMContentLoaded', syncNoticeReturnLink, {{once:true}});

  function restorePageFromNotices(target, pushState) {{
    var saved = pageBehindNotices;
    if (!saved) return false;
    var url = new URL(saved.url, location.origin);
    if (appViewKey(target.href) !== appViewKey(url.href) || target.hash !== url.hash) return false;
    if (pushState && history.state?.stockbotNoticeReturn) {{
      if (!saved.returning) {{
        saved.returning = true;
        history.back();
      }}
      return true;
    }}
    cancelAppPageRequest();
    pageBehindNotices = null;
    if (saved.panel && saved.panel.animate && !prefersReducedMotion()) {{
      var bounds = saved.panel.getBoundingClientRect();
      var overlay = document.createElement('div');
      overlay.className = 'app-notice-exit';
      overlay.setAttribute('aria-hidden','true');
      overlay.inert = true;
      Object.assign(saved.panel.style, {{position:'absolute',top:bounds.top+'px',left:bounds.left+'px',width:bounds.width+'px'}});
      overlay.append(saved.panel);
      document.body.append(overlay);
      var motion = saved.panel.animate([{{transform:'translateX(0)'}},{{transform:'translateX(88px)'}}],
        {{duration:280,easing:'cubic-bezier(.45,.05,.3,1)'}});
      overlay.animate([{{opacity:1}},{{opacity:0}}], {{duration:280}});
      motion.finished.then(function() {{overlay.remove();}}, function() {{overlay.remove();}});
    }}
    // Restore the stored scroll ourselves before the browser can apply its offset from the notices view.
    var nativeScrollRestoration = history.scrollRestoration;
    if (nativeScrollRestoration) history.scrollRestoration = 'manual';
    appContent.classList.remove('app-page-enter','ui-route-arrive');
    appContent.replaceChildren(...saved.content.childNodes);
    if (pushState) history.replaceState({{stockbotApp:true}}, '', saved.url);
    appCurrentViewKey = appViewKey(target.href);
    setAppNavState(target.pathname);
    window.StockBotExperience?.sync();
    document.dispatchEvent(new CustomEvent('stockbot:noticesclosed'));
    window.scrollTo({{top:saved.scrollY, behavior:'instant'}});
    requestAnimationFrame(function() {{
      if (location.href !== target.href) return;
      if (nativeScrollRestoration) history.scrollRestoration = nativeScrollRestoration;
      if (!appNavBusy && appCurrentViewKey === appViewKey(target.href))
        window.scrollTo({{top:saved.scrollY, behavior:'instant'}});
    }});
    schedulePagePreload();
    return true;
  }}

  function switchAppPage(rawHref, pushState, replaceEtfResearch) {{
    if (!appContent) {{ window.location.assign(rawHref); return; }}
    var target = new URL(rawHref, window.location.href);
    if (pushState) window.StockBotEtfNav?.rememberReturn(target);
    var key = appViewKey(target.href);
    var sameOrigin = target.origin === location.origin;
    var etfView = target.pathname === '/web/active-etf' && target.searchParams.get('view');
    var inlineEtf = sameOrigin && location.pathname === '/web/active-etf' &&
      (etfView === 'research' || (etfView === 'flows' && appContent.querySelector('.etf-signals')));
    var preserveEtfScroll = inlineEtf && (etfView === 'flows' || appContent.querySelector('.etfi')) && !target.hash;
    var etfScroll = preserveEtfScroll ? window.scrollY : 0;
    var refreshingEtf = sameOrigin && target.pathname === '/web/active-etf' && target.searchParams.get('snapshot') === '1';
    var priorEtfStamp = refreshingEtf ? appContent.querySelector('[data-etf-snapshot-stamp]')?.dataset.etfSnapshotStamp : '';
    if (sameOrigin && restorePageFromNotices(target, pushState)) return;
    if (pushState && sameOrigin && appNavBusy && appNavKey === key) return;
    if (refreshingEtf) {{
      [preloadedPages, preloadAttempted].forEach(function(cache) {{
        Array.from(cache.keys()).forEach(function(item) {{ if (item.split('?')[0] === '/web/active-etf') cache.delete(item); }});
      }});
      clearPageStore();
      if (preloadJob && preloadJob.key.split('?')[0] === '/web/active-etf') preloadJob.controller.abort();
      document.dispatchEvent(new CustomEvent('stockbot:etfsnapshotrefresh'));
    }}
    var routeChanged = sameOrigin && appCurrentViewKey.split('?')[0] !== target.pathname;
    var tabDirection = routeChanged ? appTabDirection(target.pathname) : '';
    window.StockBotNavWay = tabDirection;   // motion-depth.js：內容從哪一邊滑進來
    // Measure before navigation feedback changes the header size or browser scroll anchoring.
    var noticeSource = sameOrigin && target.pathname === '/web/notifications' && location.pathname !== '/web/notifications'
      ? {{url:new URL(location.href), scrollY:window.scrollY}} : null;
    var filterSaved = sameOrigin && filterPaths[target.pathname] && filterPages.get(key);
    if (filterSaved) {{
      if (performance.now() - filterSaved.at < FILTER_TTL) preloadedPages.set(key, {{fragment:filterSaved.fragment, expiresAt:performance.now() + 5000}});
      else filterPages.delete(key);
    }}
    var savedPage = sameOrigin && preloadedPages.get(key);
    var warmFragment = savedPage && savedPage.expiresAt > performance.now() ? savedPage.fragment : '';
    if (savedPage && !warmFragment) preloadedPages.delete(key);
    var matchingPreload = sameOrigin && [preloadJob, noticePreload].find(function(job) {{
      return job && (job.key === key || (job.research && sameResearchGroup(job.key, target))) && !job.controller.signal.aborted;
    }});
    var inFlight = matchingPreload && (matchingPreload.fragmentResult || matchingPreload.result);
    window.clearTimeout(preloadTimer);
    preloadTimer = 0;
    if (preloadJob && !warmFragment && !inFlight) {{
      preloadJob.interrupted = true;
      preloadJob.controller.abort();
    }}
    if (window.StockBotUI && !pageBehindNotices) window.StockBotUI.captureView(appCurrentViewKey);
    if (!appRouteKeys[target.pathname]) {{
      if (appNavBusy) cancelAppPageRequest();
      var fullRouteTitle = appTitles[target.pathname] || '頁面';
      if (window.showPageNavLoader) window.showPageNavLoader('正在開啟' + fullRouteTitle, true, true);
      if (window.StockBotUI) window.StockBotUI.routeStart('正在開啟' + fullRouteTitle + '…', target.pathname);
      if (routeChanged) window.StockBotExperience?.handoffNavigation?.(target.pathname, tabDirection);
      window.location.assign(target.pathname + target.search);
      return;
    }}
    // V244：頁內切換只使用共用頂部進度線，避免全螢幕遮罩、浮動卡片與第二條進度條互相覆蓋。
    target.searchParams.set('fragment', '1');
    target.searchParams.delete('fast');
    var navSeq = ++appNavSeq;
    appNavBusy = true;
    appNavKey = key;
    if (appNavController) {{ try {{ appNavController.abort(); }} catch (ignore) {{}} }}
    var controller = window.AbortController ? new AbortController() : null;
    appNavController = controller;
    if (target.pathname === '/web/portfolio') target.searchParams.set('_nav', String(Date.now()));
    var retryHref = target.pathname + (target.search ? '?' + target.searchParams.toString() : '');
    var requestUrl = target.pathname + '?' + target.searchParams.toString();
    var navStartedAt = performance.now();
    var routeTitle = appTitles[target.pathname] || '頁面';
    if (!warmFragment && !inlineEtf && window.showPageNavLoader) window.showPageNavLoader('正在開啟' + routeTitle, true);
    var routeLoadTimedOut = false;
    var routeLoadTimeoutId = null;
    appContent.setAttribute('aria-busy', 'true');
    appContent.classList.add('app-page-loading');
    var retry = function() {{ switchAppPage(retryHref, pushState, replaceEtfResearch); }};
    if (window.StockBotUI && warmFragment) window.StockBotUI.routeEnd(null);
    if (window.StockBotUI && !warmFragment && !inlineEtf) window.StockBotUI.routeStart('正在開啟' + routeTitle + '…', target.pathname, controller ? function() {{
      if (navSeq !== appNavSeq) return;
      if (matchingPreload) matchingPreload.controller.abort();
      cancelAppPageRequest();
    }} : null, retry, target.href);
    if (warmFragment && routeChanged) window.StockBotExperience?.previewNavigation?.(target.pathname);
    function requestPage() {{
      if (navSeq !== appNavSeq || (controller && controller.signal.aborted)) return Promise.resolve(null);
      return fetch(requestUrl, Object.assign({{credentials:'same-origin', cache:'no-store'}}, controller ? {{signal:controller.signal}} : {{}}))
      .then(function(response) {{
        if (navSeq !== appNavSeq) return null;
        if (response.status === 401) {{ target.searchParams.delete('fragment'); window.location.assign(target.pathname + target.search); return null; }}
        if (!response.ok) throw new Error((response.status>=500?'伺服器暫時忙碌，請稍後再試':response.status===401||response.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
        return response.text();
      }});
    }}
    // 看過的頁面馬上就能換，但換內容會佔住畫面；先讓底部選單的動畫跑出第一格再換。
    var firstFrame = warmFragment && routeChanged && !document.hidden && !prefersReducedMotion() ? new Promise(function(resolve) {{
      window.setTimeout(resolve, 80);
      requestAnimationFrame(function() {{ window.setTimeout(resolve, 0); }});
    }}) : Promise.resolve();
    var routeFetchPromise = warmFragment ? firstFrame.then(function() {{ return warmFragment; }}) : inFlight ?
      inFlight.then(function(fragment) {{ return preloadedPages.get(key)?.fragment ||
        (matchingPreload.key === key && fragment) || requestPage(); }}) : requestPage();
    if (target.pathname === '/web/workbench') routeFetchPromise = routeFetchPromise.then(function(fragment) {{
      return fragment === null ? null : workbenchCssReady().then(function() {{ return fragment; }});
    }});
    var useRouteCss = function() {{}};
    routeFetchPromise = routeFetchPromise.then(function(fragment) {{
      return fragment ? fragmentCssReady(fragment).then(function(use) {{ useRouteCss = use; return fragment; }}) : fragment;
    }});
    var routeTimeoutPromise = new Promise(function(resolve, reject) {{
      routeLoadTimeoutId = window.setTimeout(function() {{
        routeLoadTimedOut = true;
        if (controller) controller.abort();
        reject(new Error('頁面載入逾時。'));
      }}, 60000);
    }});
    Promise.race([routeFetchPromise, routeTimeoutPromise])
      .then(function(fragment) {{
        if (fragment === null) return;
        if (navSeq !== appNavSeq || (controller && controller.signal.aborted)) return;
        // 要整份回應就是這串字才算登入過期；頁面自己的程式碼也可能提到它，不能用「有沒有出現」判斷。
        if (fragment.trim() === 'AUTH_EXPIRED') {{
          target.searchParams.delete('fragment');
          window.location.assign(target.pathname + target.search);
          return;
        }}
        if (!warmFragment && sameOrigin && etfSnapshotView(target) && fragment.includes('class="active-etf ')) {{
          rememberEtfSnapshot(key, fragment);
        }} else if (!warmFragment && sameOrigin && filterPaths[target.pathname] &&
            Array.from(target.searchParams.keys()).some(function(param) {{ return ['fragment','t','_nav'].indexOf(param) < 0; }}) &&
            !fragment.includes('data-fast-preview') && !fragment.includes('daily-fast-sync')) {{
          filterPages.set(key, {{fragment:fragment, at:performance.now()}});
          if (filterPages.size > 24) filterPages.delete(filterPages.keys().next().value);
        }} else if (!warmFragment && !inFlight && sameOrigin && revisitTargets[target.pathname] &&
            Array.from(target.searchParams.keys()).every(function(param) {{ return param === 'fragment' || param === 't' || param === '_nav'; }}) &&
            fragment.includes(revisitTargets[target.pathname]) &&
            !fragment.includes('data-fast-preview') && !fragment.includes('daily-fast-sync')) {{
          preloadedPages.set(key, {{fragment:fragment, expiresAt:performance.now() + PAGE_KEEP_TTL, keep:true}});
          preloadAttempted.add(key);
          savePageStore();
        }}
        var notices = target.pathname === '/web/notifications';
        var fragmentHost = appContent;
        var noticeEntering = notices && appCurrentViewKey.split('?')[0] !== '/web/notifications';
        var previousNoticeReturn = !noticeEntering && notices ? noticeReturnUrl() : null;
        var priorPage = pushState ? noticeSource?.url : noticeReturnUrl();
        if (noticeEntering && priorPage && (pushState || appViewKey(priorPage.href) === appCurrentViewKey)) {{
          var parked = document.createElement('div');
          parked.hidden = true;
          parked.inert = true;
          var panel = document.createElement('div');
          pageBehindNotices = {{content:parked, panel:panel,
            url:priorPage.pathname + priorPage.search + priorPage.hash, scrollY:noticeSource?.scrollY ?? window.scrollY}};
          parked.append(...appContent.childNodes);
          appContent.append(parked, panel);
        }}
        if (notices && pageBehindNotices) {{
          fragmentHost = pageBehindNotices.panel;
        }} else {{
          pageBehindNotices = null;
          document.dispatchEvent(new CustomEvent('stockbot:pageleaving'));
        }}
        useRouteCss();
        fragmentHost.innerHTML = fragment;
        if (refreshingEtf) {{
          var stamp = fragmentHost.querySelector('[data-etf-snapshot-stamp]');
          var feedback = fragmentHost.querySelector('[data-etf-refresh-feedback]');
          if (feedback && stamp?.dataset.etfSnapshotStamp && priorEtfStamp && stamp.dataset.etfSnapshotStamp !== priorEtfStamp) {{
            feedback.textContent = '已讀到較新的同步紀錄';
          }}
        }}
        // 伺服器已回傳並插入頁面主內容時，先收起覆蓋卡片；大型頁面腳本隨後初始化，
        // 避免文字與資料已可見，載入卡仍蓋在畫面上造成「明明載入完卻卡住」的錯覺。
        if (window.finishPageNavLoader) window.finishPageNavLoader();
        hideLocalPageLoading();
        target.searchParams.delete('fragment');
        if (refreshingEtf) target.searchParams.delete('snapshot');
        if (pushState) {{
          var state = {{stockbotApp:true, scrollY:0}};
          var research = target.pathname === '/web/active-etf' && target.searchParams.get('view') === 'research';
          if (research) state.stockbotEtfResearchReturn = new URL(location.href).searchParams.get('view') === 'research'
            ? Boolean(history.state?.stockbotEtfResearchReturn) : true;
          if (notices && pageBehindNotices) state.stockbotNoticeReturn = pageBehindNotices.url;
          else if (previousNoticeReturn) state.stockbotNoticeReturn = previousNoticeReturn.pathname + previousNoticeReturn.search + previousNoticeReturn.hash;
          var method = replaceEtfResearch || refreshingEtf || (notices && !noticeEntering) ? 'replaceState' : 'pushState';
          var signalAnchor = target.pathname === '/web/active-etf' && target.hash.startsWith('#etf-signal-') ? target.hash : '';
          history[method](state, '', target.pathname + target.search + signalAnchor);
        }}
        appCurrentViewKey = appViewKey(target.href);
        setAppNavState(target.pathname);
        if (notices) syncNoticeReturnLink();
        executeFragmentScripts(fragmentHost);
        if (target.pathname !== '/web/portfolio') {{
            upgradePreviewFragment(target.pathname, target.search);
        }}
        appNavBusy = false;
        appContent.removeAttribute('aria-busy');
        appContent.classList.remove('app-page-loading');
        document.dispatchEvent(new CustomEvent(notices && pageBehindNotices ? 'stockbot:noticesready' : 'stockbot:pagecontentready'));
        if (window.StockBotUI) {{ window.StockBotUI.routeEnd(null); window.StockBotUI.scan(); }}
        try {{
          var navElapsed = Math.round((performance.now() - navStartedAt) * 10) / 10;
          console.info('[台股 BOT] 頁面切換完成', target.pathname, navElapsed + 'ms');
        }} catch (ignore) {{}}
        // Restore only after the actual fragment and its controls are ready.
        var restoredScroll = window.StockBotUI && !pageBehindNotices ? window.StockBotUI.restoreView(appCurrentViewKey) : 0;
        window.scrollTo({{top:preserveEtfScroll && pushState ? etfScroll : restoredScroll, behavior:'instant'}});
        window.StockBotExperience?.finishNavigation?.(routeChanged && !notices ? appContent : null, tabDirection);
        if (noticeEntering && fragmentHost.animate && !prefersReducedMotion()) {{
          fragmentHost.animate([{{transform:'translateX(76px)',opacity:.30}},{{transform:'translateX(0)',opacity:1}}],
            {{duration:280,easing:'cubic-bezier(.22,.8,.26,1)'}});
        }}
      }})
      .catch(function(error) {{
        if (navSeq !== appNavSeq) return;
        window.StockBotExperience?.finishNavigation?.();
        if (window.StockBotUI) window.StockBotUI.routeEnd(false, routeLoadTimedOut ? '載入逾時，原畫面和資料仍保留。' : '頁面暫時無法開啟，原畫面和資料仍保留。', retry);
        if (error && error.name === 'AbortError' && !routeLoadTimedOut) {{
          if (window.finishPageNavLoader) window.finishPageNavLoader();
          hideLocalPageLoading();
          appContent.removeAttribute('aria-busy');
          appContent.classList.remove('app-page-loading');
          return;
        }}
        if (routeLoadTimedOut) error = new Error('頁面載入逾時。');
        if (window.finishPageNavLoader) window.finishPageNavLoader();
        hideLocalPageLoading();
        appNavBusy = false;
        appContent.removeAttribute('aria-busy');
        appContent.classList.remove('app-page-loading');
        if(!window.StockBotUI) {{
        var retryNotice = document.createElement('div');
        retryNotice.className = 'app-fragment-status app-fragment-error';
        // 把錯誤內容顯示出來。只寫「請稍後再試」的話，
        // 到底是伺服器 500、逾時、還是網路斷線完全看不出來，
        // 每次都要去翻 Render Logs 才知道發生什麼事。
        var reason = (error && error.message) ? error.message : String(error || '');
        retryNotice.textContent = '頁面暫時無法切換：' + reason
          + '；原本資料仍保留，請確認連線後重試。';
        if (appContent.parentNode) {{
          appContent.parentNode.insertBefore(retryNotice, appContent);
          window.setTimeout(function() {{ if (retryNotice.parentNode) retryNotice.parentNode.removeChild(retryNotice); }}, 4200);
        }}
        }}
        if(!window.StockBotUI) showAppToast('頁面切換失敗，請再試一次','error');
        console.error(error);
      }})
      .finally(function() {{
        window.clearTimeout(routeLoadTimeoutId);
        if (navSeq === appNavSeq) {{
          appNavBusy = false;
          appNavKey = null;
          appNavController = null;
          schedulePagePreload();
        }}
      }});
  }}
  window.stockBotSwitchPage = switchAppPage;
  document.addEventListener('pointerdown', function(e) {{
    if(window.StockBotUI)return;
    var target = e.target.closest ? e.target.closest('a,button,[role="button"],[data-haptic]') : null;
    if (!target || target.disabled || target.dataset.haptic === 'none') return;
    target.classList.add('app-press');
    window.setTimeout(function() {{ target.classList.remove('app-press'); }}, 110);
  }}, true);
  document.addEventListener('touchstart', function(e) {{
    if(window.StockBotUI)return;
    var target = e.target.closest ? e.target.closest('a,button,[role="button"],[data-haptic]') : null;
    if (!target || target.disabled || target.dataset.haptic === 'none') return;
    target.classList.add('app-press');
    window.setTimeout(function() {{ target.classList.remove('app-press'); }}, 110);
  }}, {{capture:true, passive:true}});
  document.addEventListener('click', function(e) {{
    var backLink = e.target.closest ? e.target.closest('[data-history-back="1"]') : null;
    if (backLink) {{
      e.preventDefault();
      if (appNavBusy) return;
      try {{
        var ref = document.referrer || '';
        var sameOrigin = false;
        try {{ sameOrigin = ref.indexOf(window.location.origin + '/') === 0; }} catch (ignoreRef) {{}}
        var ownState = false;
        try {{ ownState = !!(history.state && history.state.stockbotApp); }} catch (ignoreState) {{}}
        if ((sameOrigin || ownState) && history.length > 1) history.back();
        else window.location.assign('/web/more');
      }} catch (ignore) {{ window.location.assign('/web/more'); }}
      return;
    }}
    var fullNav = e.target.closest ? e.target.closest('a[data-full-navigation="1"]') : null;
    if (fullNav) return;
    var appLink = e.target.closest ? e.target.closest('a[data-app-nav="1"]') : null;
    if (!appLink || appLink.target === '_blank' || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (appLink.dataset.etfiBack === '1' && history.state?.stockbotEtfResearchReturn && history.length > 1) {{
      history.back();
      return;
    }}
    if (appLink.matches('.notice-home-link') && history.state?.stockbotNoticeReturn && noticeReturnUrl()) {{
      if (!pageBehindNotices || !pageBehindNotices.returning) {{
        if (pageBehindNotices) pageBehindNotices.returning = true;
        history.back();
      }}
      return;
    }}
    if (appLink.closest('.app-bottom-nav[data-etf-nav][aria-busy="true"]')) return;
    if (appLink.dataset.etfExit === '1' && window.StockBotEtfNav) {{
      switchAppPage(window.StockBotEtfNav.exitHref(appLink), true);
      return;
    }}
    if (appContent && appLink.closest('.app-bottom-nav')
        && (appLink.pathname !== '/web/active-etf' || appViewKey(appLink.href) === appCurrentViewKey) && appLink.matches('[aria-current="page"]') &&
        appLink.pathname === location.pathname && appLink.pathname === appCurrentViewKey.split('?')[0]) {{
      if (appNavBusy) cancelAppPageRequest();
      window.scrollTo({{top:0, behavior:prefersReducedMotion() ? 'instant' : 'smooth'}});
      return;
    }}
    switchAppPage(appLink.href, true, appLink.dataset.etfiReplace === '1');
  }}, true);
  window.addEventListener('popstate', function(event) {{
    if (window.StockBotSheetBack && window.StockBotSheetBack(event)) return;
    if (restorePageFromNotices(new URL(location.href), false)) return;
    if (appRouteKeys[window.location.pathname]) {{
      switchAppPage(window.location.href, false);
    }}
  }});
  // 主畫面 App 沒有瀏覽器的下拉更新：static/pull-refresh.js 放開後呼叫這裡，只重抓目前頁面內容。
  window.StockBotRefreshPage = function() {{
    if (!appContent || !appRouteKeys[location.pathname]) {{ window.location.reload(); return; }}
    var key = appViewKey(location.href);
    preloadedPages.delete(key);
    preloadAttempted.delete(key);
    savePageStore();
    switchAppPage(location.href, false);
  }};

  // 點擊後立即給回饋；不攔截錨點、下載與外部連結。
  document.addEventListener('click', function(e) {{
    var target = e.target.closest ? e.target.closest('a,button,[data-haptic]') : null;
    if (!target || target.dataset.haptic === 'none') return;
    if (isFeedbackTarget(target)) {{
      pulse(target);
      haptic(target.dataset.haptic || 'soft');
    }}
    var a = target.matches('a') ? target : (target.closest ? target.closest('a') : null);
    if (!a) return;
    var href = a.getAttribute('href') || '';
    if (!href || href.charAt(0) === '#' || a.target === '_blank' || a.dataset.noBusy === '1' || a.dataset.fullNavigation === '1') return;
  }}, true);

  // 一般 POST 表單只允許送出一次。
  // 「新增持股／換股」由下方自訂確認視窗接管：
  // 第一次 submit 只開確認視窗，確認後才真正 requestSubmit。
  // 這裡必須跳過這兩類表單，否則全域防重送會先攔掉 requestSubmit，
  // 造成按「確認送出」後卡在處理中、實際沒有送出。
  document.addEventListener('submit', function(e) {{
    var form = e.target;
    // 一般 GET 篩選表單（產業地圖、選股台篩選等）：原地換內容，不整頁重載。
    if (form && form.matches && appContent && appContent.contains(form) && !e.defaultPrevented &&
        (form.getAttribute('method') || 'get').toLowerCase() === 'get' &&
        !form.matches('#industry-map .im-controls, .signal-date-form, .etf-flow-filters, form.etfi-filters, form.lookup-search, form.lookup-favorite, [data-no-inplace]')) {{
      var goUrl;
      try {{ goUrl = new URL(form.getAttribute('action') || location.pathname, location.href); }} catch (ignore) {{ goUrl = null; }}
      if (goUrl && goUrl.origin === location.origin && appRouteKeys[goUrl.pathname]) {{
        e.preventDefault();
        var goParams = new URLSearchParams(new FormData(form));
        Array.from(goParams.keys()).forEach(function(name) {{ if (!goParams.get(name)) goParams.delete(name); }});
        var tokenNow = new URLSearchParams(location.search).get('t');
        if (tokenNow && !goParams.has('t')) goParams.set('t', tokenNow);
        goUrl.search = goParams.toString();
        var goHref = goUrl.pathname + goUrl.search;
        window.history.replaceState(window.history.state, '', goHref);
        switchAppPage(goHref, false);
        return;
      }}
    }}
    if (!form || form.matches('#industry-map .im-controls, form.lookup-search, form.lookup-favorite')) return;
    if (form.matches('.signal-date-form, .etf-flow-filters')) {{
      e.preventDefault();
      var signalTarget = new URL(form.action);
      var signalParams = new URLSearchParams(new FormData(form));
      if (!signalParams.has('t') && signalTarget.searchParams.has('t')) signalParams.set('t', signalTarget.searchParams.get('t'));
      if (signalParams.get('start') && !signalParams.get('end')) signalParams.set('end', signalParams.get('start'));
      if (form.matches('.signal-date-form') && signalParams.get('start') > signalParams.get('end')) {{
        var endDate = form.elements.namedItem('end');
        endDate.setCustomValidity('迄日必須在起日當天或之後。');
        endDate.reportValidity();
        return;
      }}
      for (var [field, value] of [...signalParams]) {{ if (!value) signalParams.delete(field); }}
      signalTarget.search = signalParams.toString();
      if (form.matches('.etf-flow-filters')) signalTarget.hash = 'etf-signal-ranking';
      switchAppPage(signalTarget.href, true);
      return;
    }}
    if (form.matches('form.etfi-filters')) {{
      e.preventDefault();
      var destination = new URL(form.action);
      destination.search = new URLSearchParams(new FormData(form)).toString();
      switchAppPage(destination.href, true, true);
      return;
    }}
    if (form.matches('form.add, form.sellpanel, form[data-form-purpose="leaderboard-settlement"], form[data-settings-theme-form], form[data-position-cash-form]')) return;
    if (form.dataset.submitted === '1') {{
      e.preventDefault();
      return;
    }}
    form.dataset.submitted = '1';
    form.classList.add('tap-loading');
    if (window.StockBotUI) window.StockBotUI.formState(form, 'loading', '正在儲存，請稍候…');
    queueMicrotask(function() {{ if(e.defaultPrevented) {{ delete form.dataset.submitted; form.classList.remove('tap-loading'); var restore=form.querySelector('[data-old-text]'); if(restore) {{restore.disabled=false;if(restore.tagName==='INPUT')restore.value=restore.dataset.oldText;else restore.textContent=restore.dataset.oldText;}} if(window.StockBotUI)window.StockBotUI.formState(form,'error','尚未送出，請檢查輸入內容或確認操作。'); }} }});
    if (!form.matches('form.etfi-alert')) haptic('medium');
    var button = form.querySelector('button[type="submit"],input[type="submit"]');
    if (button) {{
      button.dataset.oldText = button.textContent || button.value || '';
      if (button.tagName === 'INPUT') button.value = '處理中…';
      else button.textContent = '處理中…';
      button.disabled = true;
    }}
  }}, true);

  // 套牢籌碼分布同樣只在展開時載入。
  // 它要重抓那一檔的十年日K，若在頁面載入時就為每一檔計算，
  // 十幾檔持股會多出十幾次請求，而多數人只會看其中一兩檔。
  window.loadPositionChips = function (details) {{
    if (!details || details.dataset.loaded === '1' || !details.open) return;
    var code = details.getAttribute('data-code') || '';
    var target = details.querySelector('.chipdist-body');
    if (!code || !target) return;
    details.dataset.loaded = '1';
    target.innerHTML = '<div class="sub">計算中…</div>';
    if(window.StockBotUI)window.StockBotUI.load(target,'正在載入籌碼分布…');
    fetch('/web/api/chip-bins?code=' + encodeURIComponent(code),
          {{credentials: 'same-origin'}})
      .then(function (r) {{
        if (!r.ok) throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
        return r.text();
      }})
      .then(function (html) {{ target.innerHTML = html; }})
      .catch(function (err) {{
        details.dataset.loaded = '';
        target.innerHTML = '<div class="sub">籌碼分布載入失敗：'
          + (err && err.message ? err.message : err) + '</div>';
      }});
  }};

  // 持股一年損益走勢只在使用者展開該檔時載入，避免主頁為所有圖表先抓歷史行情。
  window.loadPositionTrend = function (details) {{
    if (!details || details.dataset.loaded === '1' || !details.open) return;
    var code = details.getAttribute('data-code') || '';
    var target = details.querySelector('.trend-body');
    if (!code || !target) return;
    details.dataset.loaded = '1';
    details.setAttribute('aria-busy', 'true');
    target.textContent = '正在載入一年損益走勢…';
    if(window.StockBotUI)window.StockBotUI.load(target,'正在載入一年損益走勢…');
    var query = new URLSearchParams(window.location.search);
    var token = query.get('t');
    var url = '/web/position-trend?code=' + encodeURIComponent(code) + '&fragment=1';
    if (token) url += '&t=' + encodeURIComponent(token);
    fetch(url, {{ credentials: 'same-origin' }})
      .then(function (r) {{
        if (!r.ok) throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
        return r.text();
      }})
      .then(function (body) {{
        target.innerHTML = body;
        details.removeAttribute('aria-busy');
      }})
      .catch(function (e) {{
        target.textContent = '一年走勢暫時載入失敗，請稍後再試。';
        details.dataset.loaded = '0';
        details.removeAttribute('aria-busy');
        console.error(e);
      }});
  }};

  // 新頁面載入後，讓成功／失敗訊息有一致的顏色、短動畫與觸覺回饋。
  document.querySelectorAll('.msg,.callout').forEach(function(box) {{
    var text = box.textContent || '';
    if (/成功|完成|已儲存|已新增|已刪除/.test(text)) {{
      box.classList.add('feedback-success'); haptic('success');
    }} else if (/失敗|錯誤|無法|過期/.test(text)) {{
      box.classList.add('feedback-error'); haptic('error');
    }}
  }});
  // 首頁總市值隱私遮罩：只遮蔽顯示，不改動任何資料或計算；SPA 回到首頁也保留狀態。
  var homePrivacyKey = 'stockbot_home_value_masked_v1';
  window.__stockbotHomePrivacyMasked = false;
  function readHomePrivacyMasked() {{
    try {{ return window.localStorage.getItem(homePrivacyKey) === '1'; }}
    catch (ignore) {{ return window.__stockbotHomePrivacyMasked === true; }}
  }}
  function applyHomePrivacy(scope) {{
    var root = scope || document;
    if (!root || !root.querySelectorAll) return;
    var masked = readHomePrivacyMasked();
    window.__stockbotHomePrivacyMasked = masked;
    root.querySelectorAll('[data-home-sensitive]').forEach(function (node) {{
      var original = node.getAttribute('data-home-original');
      if (original === null) {{
        original = node.textContent.trim();
        node.setAttribute('data-home-original', original);
      }}
      // 數字正在翻滾 (page-anim.js)，停下來就是這個值，不要中途蓋掉。
      if (!masked && node.getAttribute('aria-label') === original && node.querySelector('.sb-odo')) return;
      var shown = masked ? '******' : original;
      if (node.textContent !== shown) node.textContent = shown;
    }});
    root.querySelectorAll('[data-home-privacy-card]').forEach(function (card) {{
      card.classList.toggle('is-privacy-hidden', masked);
      var button = card.querySelector('[data-home-privacy-toggle]');
      if (button) {{
        var label = card.getAttribute('data-home-privacy-label') || '總市值與成本';
        button.setAttribute('aria-pressed', masked ? 'true' : 'false');
        button.setAttribute('aria-label', (masked ? '顯示' : '隱藏') + label);
        button.setAttribute('title', (masked ? '顯示' : '隱藏') + label);
      }}
    }});
  }}
  document.addEventListener('click', function (event) {{
    var button = event.target && event.target.closest ? event.target.closest('[data-home-privacy-toggle]') : null;
    if (!button) return;
    event.preventDefault(); event.stopPropagation();
    var card = button.closest('[data-home-privacy-card]');
    if (!card) return;
    var next = !card.classList.contains('is-privacy-hidden');
    window.__stockbotHomePrivacyMasked = next;
    try {{ window.localStorage.setItem(homePrivacyKey, next ? '1' : '0'); }} catch (ignore) {{}}
    applyHomePrivacy(document);
    // 數字和星號是整片一起換，讓它們一起化開，不要閃一下。
    if (!prefersReducedMotion()) Array.from(document.querySelectorAll('[data-home-sensitive]')).slice(0, 80).forEach(function (node) {{
      var box = node.animate && node.getBoundingClientRect();
      if (box && box.width && box.bottom > 0 && box.top < innerHeight) node.animate([{{opacity:.15,filter:'blur(5px)'}},{{opacity:1,filter:'blur(0)'}}], {{duration:280,easing:'cubic-bezier(.22,.8,.26,1)'}});
    }});
  }}, true);
  applyHomePrivacy(document);
  if (appContent && window.MutationObserver) {{
    new MutationObserver(function () {{ applyHomePrivacy(appContent); }}).observe(appContent, {{ childList: true, subtree: true }});
  }}
  // 首次整頁載入若拿到的是預覽殼，也要自動補完整內容。
  // 殼層的 finish() 只在 staged 模式處理，直接開網址走不到那條。
  if (appContent) {{
    window.setTimeout(function () {{
      upgradePreviewFragment(window.location.pathname, window.location.search);
    }}, 300);
  }}
}})();
</script><!--/shell-->
<footer>
以上為你輸入之持股的數據整理，不構成投資建議。<br>
你輸入的持股只用於產生你自己的分析，作者不會查看個別使用者的持股內容。<br>
資料來源：臺灣證券交易所、櫃買中心、Yahoo Finance。作者：蔡秉軒
</footer>
{bottom_nav}

</div></div></body></html>""")


def fmt_pct(v):
    if v is None:
        return '<span class="flat">—</span>'
    cls = "flat" if abs(v) < 0.005 else ("up" if v > 0 else "down")
    return f'<span class="num {cls}">{v:+.2f}%</span>'

# ── 載入時輪播的投資語錄 ──
# 等待時給點東西讀，比盯著空白或骨架灰塊有意思。
# 挑的都是講「紀律、耐心、風險」的短句——跟這個工具想傳達的態度一致，
# 不放那種鼓吹重壓或保證獲利的句子。
INVESTING_QUOTES = [
    # 耐心與時間
    ("股市是把錢從沒耐心的人手上，轉移到有耐心的人手上的裝置。", "", "華倫・巴菲特"),
    ("時間是好公司的朋友，是平庸公司的敵人。", "", "華倫・巴菲特"),
    ("大錢不是靠買賣賺來的，是靠等待。", "", "傑西・李佛摩"),
    ("我最喜歡的持有期限是永遠。",
     "Our favorite holding period is forever.", "華倫・巴菲特"),
    ("有人今天能乘涼，是因為很久以前有人種了樹。", "", "華倫・巴菲特"),
    ("複利是世界第八大奇蹟。", "", "常被歸於愛因斯坦"),
    ("你不能為了讓孩子早點出生，就找九個女人懷孕一個月。", "", "華倫・巴菲特"),
    ("賺大錢的關鍵不在於思考，而在於坐得住。", "", "查理・蒙格"),
    ("在股市裡，時間是你的朋友，衝動是你的敵人。", "", "約翰・柏格"),
    ("投資應該像看油漆變乾或看草生長一樣無聊。",
     "Investing should be more like watching paint dry.", "保羅・薩繆森"),

    # 風險與虧損
    ("風險來自於你不知道自己在做什麼。",
     "Risk comes from not knowing what you're doing.", "華倫・巴菲特"),
    ("第一條規則是永遠不要賠錢，第二條是永遠別忘記第一條。", "", "華倫・巴菲特"),
    ("退潮時，才知道誰在裸泳。", "", "華倫・巴菲特"),
    ("我們無法預測，但可以做好準備。",
     "You can't predict. You can prepare.", "霍華・馬克斯"),
    ("在投資裡，讓你舒服的事情，很少讓你賺錢。", "", "霍華・馬克斯"),
    ("風險不是波動，而是永久損失資本的可能。", "", "霍華・馬克斯"),
    ("承擔風險沒問題，但別讓單一風險把你踢出局。", "", "彼得・伯恩斯坦"),
    ("投資最危險的四個字：這次不一樣。",
     "The four most expensive words: this time it's different.", "約翰・坦伯頓"),
    ("你要活得夠久，才能等到複利發揮作用。", "", "摩根・豪瑟"),
    ("生存是通往成功的必要條件。", "", "納西姆・塔雷伯"),
    ("永遠不要拿你有的、你需要的，去賭你沒有的、你不需要的。", "", "華倫・巴菲特"),

    # 人性與紀律
    ("別人貪婪時恐懼，別人恐懼時貪婪。", "", "華倫・巴菲特"),
    ("投資人最大的敵人，往往是他自己。",
     "The investor's chief problem is likely himself.", "班傑明・葛拉漢"),
    ("投資成功不需要高智商，需要的是控制住會讓人出事的衝動。", "", "華倫・巴菲特"),
    ("行情總在絕望中誕生，在半信半疑中成長，在憧憬中成熟，在充滿希望中毀滅。",
     "", "約翰・坦伯頓"),
    ("賠錢的真正原因，是等不及而在最壞的時候賣出。", "", "彼得・林區"),
    ("如果你無法忍受股價腰斬，就不該投資股票。", "", "彼得・林區"),
    ("每個人都有腦力賺股市的錢，但不是每個人都有那個胃。", "", "彼得・林區"),
    ("市場能維持非理性的時間，比你能維持不破產的時間更久。", "", "常被歸於凱因斯"),
    ("行情在悲觀中誕生，在懷疑中成長。", "", "約翰・坦伯頓"),
    ("投資是門把情緒排除在決策之外的功夫。", "", "班傑明・葛拉漢"),
    ("最重要的不是你多聰明，而是你能不能不做蠢事。", "", "查理・蒙格"),
    ("我這輩子的成功，很大程度來自於不做傻事，而不是特別聰明。", "", "查理・蒙格"),
    ("認識自己的能力圈，然後待在裡面。", "", "華倫・巴菲特"),

    # 價值與估值
    ("市場短期是投票機，長期是體重計。", "", "班傑明・葛拉漢"),
    ("價格是你付出的，價值是你得到的。",
     "Price is what you pay. Value is what you get.", "華倫・巴菲特"),
    ("用普通的價格買一家好公司，遠勝過用好價格買一家普通公司。", "", "華倫・巴菲特"),
    ("投資操作是經過分析、能保障本金並取得適當報酬的行為；不符合的就是投機。",
     "", "班傑明・葛拉漢"),
    ("好標的、好買點、好賣點，三者缺一不可。", "", "霍華・馬克斯"),
    ("買得便宜不是為了買得便宜，是為了留出犯錯的空間。", "", "賽斯・卡拉曼"),
    ("安全邊際是投資的核心概念。", "", "班傑明・葛拉漢"),
    ("再好的公司，出價太高也會變成糟糕的投資。", "", "霍華・馬克斯"),

    # 研究與功課
    ("懂你手上持有的是什麼，也懂你為什麼持有它。",
     "Know what you own, and know why you own it.", "彼得・林區"),
    ("在你買進之前，先能用兩分鐘說清楚買它的理由。", "", "彼得・林區"),
    ("投資你懂的東西，而不是你聽說的東西。", "", "彼得・林區"),
    ("你不必在每一件事上都正確，只要在少數幾件事上不犯大錯。", "", "彼得・林區"),
    ("讀年報，讀你要投資那家公司的年報，也讀它競爭對手的。", "", "華倫・巴菲特"),
    ("我這輩子沒見過不讀書的聰明人，一個都沒有。", "", "查理・蒙格"),
    ("預測未來最好的方式，是理解現在。", "", "彼得・杜拉克"),

    # 分散與配置
    ("分散是對無知的保護；若你清楚自己在做什麼，它就沒什麼必要。", "", "華倫・巴菲特"),
    ("別把所有雞蛋放在同一個籃子裡——除非你能看好那個籃子。", "", "安德魯・卡內基"),
    ("資產配置決定了你長期報酬的絕大部分。", "", "蓋瑞・布林森"),
    ("不要在乾草堆裡找針，直接買下整個乾草堆。", "", "約翰・柏格"),
    ("成本很重要，你付出去的每一分，都是你拿不回來的報酬。", "", "約翰・柏格"),

    # 態度與長期
    ("在別人絕望時買進，在別人樂觀時賣出，需要極大的意志力，回報也最豐厚。",
     "", "約翰・坦伯頓"),
    ("投資是少數幾件你越少動作、結果越好的事。", "", "摩根・豪瑟"),
    ("財富是你沒有花掉的那些錢。", "", "摩根・豪瑟"),
    ("控制你能控制的：成本、行為、時間長度。", "", "約翰・柏格"),
    ("計畫最重要的部分，是為計畫趕不上變化預留空間。", "", "摩根・豪瑟"),
    ("市場不會因為你需要錢，就在那天對你友善。", "", "霍華・馬克斯"),
    ("停損不是承認失敗，是承認你不知道接下來會怎樣。", "", "傑西・李佛摩"),
    ("一個投資人真正需要的，是在別人失去理智時保持理智。", "", "班傑明・葛拉漢"),
    # 認錯與修正
    ("虧損自己會照顧自己，獲利卻不會——會跑掉的是獲利。", "", "投資諺語"),
    ("承認錯誤不會讓你變窮，堅持錯誤才會。", "", "投資諺語"),
    ("當事實改變，我就改變想法。你呢？", "", "常被歸於凱因斯"),
    ("最貴的不是買錯，是買錯之後不肯認。", "", "投資諺語"),
    ("停損是成本，不是失敗；不停損才是失敗。", "", "投資諺語"),
    ("好的投資人常常改變主意，因為他們追求的是正確而不是面子。", "", "投資諺語"),
    ("在市場裡，堅持己見的代價由你自己付。", "", "投資諺語"),

    # 資訊與雜訊
    ("每天的股價新聞，九成是雜訊，一成是資訊，難的是分辨。", "", "投資諺語"),
    ("你看到的消息，價格通常已經反映過了。", "", "效率市場假說"),
    ("愈是斬釘截鐵的預測，愈值得懷疑。", "", "霍華・馬克斯"),
    ("知道自己不知道什麼，比知道什麼更重要。", "", "投資諺語"),
    ("預測市場走向的人分兩種：不知道的，和不知道自己不知道的。", "", "約翰・高伯瑞"),
    ("消息面決定短期價格，基本面決定長期價值。", "", "投資諺語"),
    ("如果一個投資機會需要你立刻決定，那多半不是機會。", "", "投資諺語"),

    # 部位與資金管理
    ("決定你能撐多久的不是眼光，是部位大小。", "", "投資諺語"),
    ("先想你能承受多少，再想你想賺多少。", "", "投資諺語"),
    ("重壓一次對的，不如穩定做對很多次。", "", "投資諺語"),
    ("留一點現金，不是為了報酬，是為了選擇權。", "", "投資諺語"),
    ("借來的錢會改變你的判斷，因為時間不再站在你這邊。", "", "投資諺語"),
    ("永遠不要因為一筆交易而讓自己失去繼續交易的資格。", "", "保羅・都鐸・瓊斯"),
    ("最重要的規則是守住本金，第二重要的還是守住本金。", "", "保羅・都鐸・瓊斯"),

    # 心態與情緒
    ("市場最會做的事，就是讓最多人不舒服。", "", "投資諺語"),
    ("恐懼與貪婪之間，只隔著一份紀律。", "", "投資諺語"),
    ("賺錢時的自信，通常來自運氣而非能力。", "", "投資諺語"),
    ("你不需要對每一檔股票有意見。", "", "華倫・巴菲特"),
    ("最好的投資決定，常常是什麼都不做。", "", "投資諺語"),
    ("急著回本的心情，是虧更多的開始。", "", "投資諺語"),
    ("別人賺錢跟你沒有關係，這句話很難，但很值錢。", "", "投資諺語"),
    ("投資是一場跟自己的比賽，不是跟別人的。", "", "投資諺語"),
    ("看盤看得越勤，越容易做出你事後會後悔的決定。", "", "投資諺語"),

    # 選股與產業
    ("買股票就是買公司的一部分，不是買一張會跳動的紙。", "", "班傑明・葛拉漢"),
    ("再厲害的騎師，騎一匹爛馬也贏不了。", "", "華倫・巴菲特"),
    ("要投資一家連傻瓜都能經營的公司，因為總有一天會有傻瓜來經營。", "", "彼得・林區"),
    ("護城河比一時的成長率更值錢。", "", "華倫・巴菲特"),
    ("景氣循環股最危險的時候，正是本益比看起來最低的時候。", "", "彼得・林區"),
    ("成長本身沒有價值，除非它需要的投入小於它產生的現金。", "", "華倫・巴菲特"),
    ("熱門產業裡的平庸公司，比冷門產業裡的優秀公司更危險。", "", "投資諺語"),
    ("公司的產品你若說不出它賣給誰、解決什麼問題，就別買。", "", "投資諺語"),

    # 週期與時間
    ("樹不會長到天上去。", "", "投資諺語"),
    ("循環永遠存在，只是每次的理由聽起來都很新。", "", "霍華・馬克斯"),
    ("最好的買點通常出現在最悲觀的時候，那也是最難下手的時候。", "", "投資諺語"),
    ("多頭市場裡，每個人都覺得自己是股神。", "", "投資諺語"),
    ("牛市在悲觀中誕生，在懷疑中成長，在樂觀中成熟，在興奮中死亡。", "", "約翰・坦伯頓"),
    ("下跌時記住上漲的日子，上漲時記住下跌的日子。", "", "投資諺語"),
    ("市場沒有新鮮事，只有你沒讀過的歷史。", "", "傑西・李佛摩"),

    # 成本與費用
    ("你控制不了報酬，但你控制得了成本。", "", "約翰・柏格"),
    ("在投資的世界，你付出的越多，得到的越少。", "", "約翰・柏格"),
    ("頻繁交易最穩定的受益者是券商。", "", "投資諺語"),
    ("稅與手續費是確定的損失，報酬是不確定的收益。", "", "投資諺語"),

    # 紀律與方法
    ("沒有寫下來的計畫，在盤中就不算計畫。", "", "投資諺語"),
    ("先想清楚什麼情況下你會賣，再決定買不買。", "", "投資諺語"),
    ("一套普通但你能執行的方法，勝過一套完美但你做不到的。", "", "投資諺語"),
    ("結果好不代表決策對，決策對不代表結果好。", "", "安妮・杜克"),
    ("在不確定的世界裡，過程比單次結果更值得檢討。", "", "投資諺語"),
    ("紀律的價值，在你最不想遵守的那天才會顯現。", "", "投資諺語"),
    ("如果你說不出自己為什麼賺錢，那你也守不住它。", "", "投資諺語"),
]


def render_quote_block():
    """
    隨機挑幾則語錄輪播。

    keyframes 必須依語錄則數動態產生：固定一組 keyframes 是行不通的，
    因為「每則該亮多久」取決於總共有幾則——四則輪播時每則只能亮四分之一
    的循環時間，若沿用單則的節奏（幾乎整個循環都亮著），四則就會同時
    出現而疊在一起。

    每則都用絕對定位疊在同一個位置，靠 opacity 決定誰可見；
    容器給固定高度，才不會在切換時把下面的內容推上推下。
    """
    picked = random.sample(INVESTING_QUOTES, min(4, len(INVESTING_QUOTES)))
    n = len(picked)
    per = 9          # 每則顯示秒數
    total = n * per  # 一輪的總長度
    share = 100.0 / n  # 每則佔整個循環的百分比

    # 淡入淡出各佔該則時段的 8%，中間是完全不透明
    fade = share * 0.08
    keyframes = []
    for i in range(n):
        start = i * share
        initial_opacity = 1 if i == 0 else 0
        keyframes.append(f"""
@keyframes q{i} {{
  0%{{opacity:{initial_opacity}}}
  {start:.2f}%{{opacity:{initial_opacity}}}
  {start + fade:.2f}%{{opacity:1}}
  {start + share - fade:.2f}%{{opacity:1}}
  {start + share:.2f}%{{opacity:0}}
  100%{{opacity:0}}
}}""")

    blocks = []
    for i, (zh, en, who) in enumerate(picked):
        blocks.append(
            f'<div class="quote-item" style="animation:q{i} {total}s linear infinite">'
            f'<div class="quote-text">{zh}</div>'
            f'{f"<div class=quote-en>{en}</div>" if en else ""}'
            f'<div class="quote-by">— {who}</div>'
            f'</div>')

    return (f'<style>{"".join(keyframes)}</style>'
            f'<div class="quote">{"".join(blocks)}</div>')


def render_loading_shell(title, nav_active, stages, note="", staged=False):
    """
    先秒回的「殼」：導覽列、進度條、投資語錄都立刻出現，
    真正的內容再由瀏覽器另外去要（fragment=1），回來後替換掉這一塊。

    為什麼不直接讓伺服器算完再回：那段時間瀏覽器是完全空白的，
    使用者不知道是在跑還是壞了，20 秒的空白比 20 秒的進度條難熬得多。

    進度條走的是「預估」而非真實進度——真實進度要後端持續回報，
    對這個規模的專案不划算，而且體感差異很小。重點是讓人知道還在跑。
    stages 是階段文字清單，會依序顯示。
    """
    stages_js = ",".join(f'"{s}"' for s in stages)
    staged_literal = "true" if staged else "false"
    fast_suffix = "\n          + '&fast=1'" if staged else ""
    detail_status_html = (
        '<div id="detail-status" class="load-note" '
        'style="display:none;margin:8px 0 0">正在補上即時持股分析…</div>'
        if staged else "")
    # V224：所有從 LINE／外部端點直接進入的完整頁面，都使用與首頁相同的全螢幕市場 Loader。
    # 之前只有 title == "今日" 才顯示，導致從「盤前／盤後／籌碼／持股」等端點
    # 直接進入時先看到白屏或普通 spinner。視覺 Loader 共用同一套，但文案依目前頁面調整。
    market_loader = True
    import launch_scene
    launch_scene_html = launch_scene.SCENE + launch_scene.CENTER
    loader_title = "正在載入今日市場" if title == "今日" else f"正在載入{title}"
    loader_status = "正在連接市場資料…" if title == "今日" else "正在準備頁面資料…"
    loader_foot = "資料準備完成後將自動進入首頁" if title == "今日" else "資料準備完成後將自動進入頁面"
    shell = f"""
<div id="loading" class="loading{' market-loading-screen' if market_loader else ''}">
  <div class="ui-shell-skeleton ui-skeleton-grid" aria-hidden="true"><div class="ui-skeleton"></div><div class="ui-skeleton"></div><div class="ui-skeleton wide"></div></div>
  {('<div class="market-loader-inner">{launch_scene_html}<div class="market-loader-title">{loader_title}</div><div class="market-loader-status" id="market-loader-status">{loader_status}</div><div class="market-loader-progress-row"><div class="market-loader-bar"><i style="width:38%"></i></div></div><div class="market-loader-steps"><div class="app-load-step active"><span>●</span><span>市場資料</span></div><div class="app-load-step pending"><span>○</span><span>法人與估值</span></div><div class="app-load-step pending"><span>○</span><span>你的持股行情</span></div><div class="app-load-step pending"><span>○</span><span>今日市場判讀</span></div></div><div class="market-loader-foot">{loader_foot}</div></div>') if market_loader else ('<div class="load-stage"><span id="loadstage">正在準備…</span></div>' + render_quote_block() + '<div class="load-note">' + note + '</div>')}
</div>
<script>/* 品牌開場只在這次打開 App 的第一頁出現，之後整頁載入只放灰色骨架。 */
try{{if(sessionStorage.getItem('sb_launched'))document.getElementById('loading').classList.add('sb-quiet');else sessionStorage.setItem('sb_launched','1');}}catch(e){{}}</script>
<div id="content" class="loading-content" aria-live="polite" style="display:none"></div>
<style>.loading-content{{min-height:190px}}.loading-content:empty{{background:linear-gradient(90deg,rgba(238,242,239,.65) 25%,rgba(250,250,247,.95) 38%,rgba(238,242,239,.65) 62%);background-size:400% 100%;animation:loading-content-shimmer 1.8s ease-in-out infinite;border-radius:16px}}@keyframes loading-content-shimmer{{0%{{background-position:100% 0}}100%{{background-position:0 0}}}}.loading .load-stage{{display:flex;align-items:center;gap:10px}}.loading .load-stage:before{{content:"";width:17px;height:17px;border:2px solid #c9d8e5;border-top-color:#3f6f91;border-radius:50%;animation:app-sync-spin .72s linear infinite;flex:none}}@media(prefers-reduced-motion:reduce){{.loading .load-stage:before{{animation:none;border-top-color:#c9d8e5}}.loading-content:empty{{animation:none;background:#F4F5F1}}}}.market-loading-screen{{position:fixed!important;inset:0!important;width:100vw!important;height:100vh!important;z-index:2147483000!important;margin:0!important;padding:0!important;border:0!important;border-radius:0!important;background:linear-gradient(145deg,#FBFAF6 0%,#F6F4EE 58%,#F2F5F3 100%)!important;display:flex!important;align-items:center!important;justify-content:center!important;overflow:hidden!important;color:#18283A!important;animation:market-loader-enter .2s cubic-bezier(.22,.8,.26,1) both}}.market-loader-inner{{width:min(88vw,390px);text-align:center;position:relative}}.market-loader-brand{{font-size:10px;letter-spacing:.24em;font-weight:900;color:#6C776F;margin-bottom:16px;opacity:.94}}.market-loader-brand span{{opacity:.45;font-weight:700}}.market-loader-visual{{height:138px;position:relative;margin:0 auto 20px;display:flex;align-items:center;justify-content:center}}.market-loader-grid{{position:absolute;inset:10px 18%;background:linear-gradient(rgba(53,107,145,.06) 1px,transparent 1px),linear-gradient(90deg,rgba(53,107,145,.06) 1px,transparent 1px);background-size:18px 18px;mask-image:radial-gradient(circle,black 15%,transparent 72%);animation:market-grid-drift 5s linear infinite}}.market-loader-scan{{position:absolute;width:150px;height:2px;background:linear-gradient(90deg,transparent,rgba(181,145,91,.58),transparent);filter:blur(.2px);animation:market-scan 2.6s ease-in-out infinite}}.market-loader-glow{{position:absolute;width:150px;height:150px;border-radius:50%;background:radial-gradient(circle,rgba(53,107,145,.13),rgba(53,107,145,0) 68%);animation:market-glow 2.4s ease-in-out infinite}}.market-loader-orbit{{width:96px;height:96px;position:relative;display:grid;place-items:center;z-index:2}}.market-loader-ring{{position:absolute;inset:0;border:2.5px solid #D8E1E8;border-top-color:#548B80;border-right-color:#548B80;border-radius:50%;animation:market-spin 1.15s linear infinite;filter:drop-shadow(0 3px 8px rgba(53,107,145,.12))}}.market-loader-ring.ring-2{{inset:9px;border:1px dashed rgba(53,107,145,.22);border-left-color:#B99A67;animation:market-spin-reverse 2.4s linear infinite}}.market-loader-dot{{width:15px;height:15px;border-radius:50%;background:#548B80;box-shadow:0 0 0 0 rgba(84,139,128,.24);animation:market-pulse 1.55s ease-in-out infinite}}.market-loader-chart{{position:absolute;right:10%;bottom:1px;width:115px;height:58px;display:flex;align-items:flex-end;gap:5px;opacity:.72;transform:skewY(-7deg)}}.market-loader-chart i{{display:block;flex:1;border-radius:4px 4px 1px 1px;background:linear-gradient(to top,#548B80,rgba(84,139,128,.18));animation:market-bars 1.8s ease-in-out infinite}}.market-loader-chart i:nth-child(1){{height:22%}}.market-loader-chart i:nth-child(2){{height:42%;animation-delay:.08s}}.market-loader-chart i:nth-child(3){{height:34%;animation-delay:.16s}}.market-loader-chart i:nth-child(4){{height:58%;animation-delay:.24s}}.market-loader-chart i:nth-child(5){{height:48%;animation-delay:.32s}}.market-loader-chart i:nth-child(6){{height:72%;animation-delay:.40s}}.market-loader-chart i:nth-child(7){{height:63%;animation-delay:.48s}}.market-loader-chart i:nth-child(8){{height:88%;animation-delay:.56s}}.market-loader-title{{font-size:24px;font-weight:850;letter-spacing:.03em;color:#18283A}}.market-loader-status{{margin-top:9px;font-size:13px;color:#718092;min-height:22px}}.market-loader-progress-row{{display:flex;align-items:center;gap:10px;margin:18px auto 20px;width:100%}}.market-loader-progress-row>span{{font-size:11px;font-weight:800;letter-spacing:.08em;color:#356B91;min-width:32px;text-align:right}}.market-loader-bar{{height:6px;background:#E1E6EA;border-radius:99px;overflow:hidden;margin:20px auto 20px;width:100%;box-shadow:inset 0 1px 2px rgba(0,0,0,.04)}}.market-loader-bar i{{display:block;height:100%;width:38%;background:linear-gradient(90deg,#548B80,#B6CDBD,#548B80);background-size:200% 100%;border-radius:99px;animation:market-shimmer 1.5s linear infinite;transition:width .12s linear;will-change:width,background-position}}.market-loader-steps{{display:grid;gap:9px;text-align:left;width:82%;margin:0 auto}}.market-loader-steps .app-load-step{{display:flex;align-items:center;gap:9px;font-size:12px;color:#9AA3AC;transition:all .28s cubic-bezier(.22,.8,.26,1)}}.market-loader-steps .app-load-step span:first-child{{width:15px;text-align:center}}.market-loader-steps .app-load-step.active{{color:#548B80;font-weight:800;transform:translateX(3px)}}.market-loader-steps .app-load-step.done{{color:#5D7765;font-weight:700}}.market-loader-foot{{margin-top:18px;font-size:10px;color:#A3A9AE;letter-spacing:.04em}}@keyframes market-loader-enter{{from{{opacity:0;transform:scale(.99)}}to{{opacity:1;transform:scale(1)}}}}@keyframes market-spin{{to{{transform:rotate(360deg)}}}}@keyframes market-grid-drift{{to{{background-position:0 18px,18px 0}}}}@keyframes market-scan{{0%,100%{{transform:translateY(-45px);opacity:0}}50%{{transform:translateY(45px);opacity:1}}}}@keyframes market-spin-reverse{{to{{transform:rotate(-360deg)}}}}@keyframes market-pulse{{0%{{transform:scale(.82);box-shadow:0 0 0 0 rgba(53,107,145,.25)}}70%{{transform:scale(1);box-shadow:0 0 0 16px rgba(53,107,145,0)}}100%{{transform:scale(.82);box-shadow:0 0 0 0 rgba(53,107,145,0)}}}}@keyframes market-glow{{0%,100%{{transform:scale(.88);opacity:.65}}50%{{transform:scale(1.08);opacity:1}}}}@keyframes market-bars{{0%,100%{{transform:scaleY(.72);transform-origin:bottom}}50%{{transform:scaleY(1);transform-origin:bottom}}}}@keyframes market-progress{{0%{{transform:translateX(-140%)}}50%{{transform:translateX(170%)}}100%{{transform:translateX(420%)}}}}@keyframes market-shimmer{{to{{background-position:200% 0}}}}@media(max-width:420px){{.market-loader-title{{font-size:22px}}.market-loader-steps{{width:90%}}.market-loader-chart{{right:2%;width:100px}}}}.market-loading-screen.is-complete{{opacity:0;transform:none;transition:opacity .12s cubic-bezier(.22,.8,.26,1)}}.market-loading-screen.is-hidden{{display:none!important}}@media(max-width:768px){{.market-loader-grid{{animation:market-grid-drift 8s linear infinite;opacity:.6}}.market-loader-scan{{animation:market-scan 3.4s ease-in-out infinite;opacity:.65}}.market-loader-glow{{animation:market-glow 3.2s ease-in-out infinite}}.market-loader-chart i{{animation:market-bars 2.4s ease-in-out infinite}}.market-loader-ring{{animation:market-spin 1.45s linear infinite;filter:none!important}}.market-loader-ring.ring-2{{animation:market-spin-reverse 3.4s linear infinite}}.market-loader-dot{{animation:market-pulse 1.8s ease-in-out infinite;box-shadow:none}}.market-loader-bar i{{animation:market-shimmer 2s linear infinite;background:linear-gradient(90deg,#548B80,#B6CDBD,#548B80);background-size:200% 100%}}}}@media(prefers-reduced-motion:reduce){{.market-loader-grid,.market-loader-scan,.market-loader-glow,.market-loader-chart i,.market-loader-ring,.market-loader-dot,.market-loader-bar i{{animation:none!important;transition:none!important}}}}</style>
{detail_status_html}
<script>
(function () {{
  var stages = [{stages_js}];
  var stageEl = document.getElementById('loadstage');
  var done = false, elapsed = 0, stageIndex = 0;

  // 首次進站保留整頁載入動畫；不向使用者顯示估算百分比。
  var startedAt = Date.now();
  var visualFrame = 0;
  var statusMessages = [
    '正在讀取頁面資料…', '正在等候伺服器回應…'
  ];
  var timer = null;
  // 此動畫只表示正在載入，不代表後端實際處理百分比。
  var expectedSec = 8;
  function visualProgress(sec) {{
    var stops = [
      [0, 8], [1, 16], [2, 29], [4, 52], [6, 74], [8, 89]
    ];
    if (sec <= expectedSec) {{
      for (var pi = 1; pi < stops.length; pi++) {{
        if (sec <= stops[pi][0]) {{
          var a = stops[pi - 1], b = stops[pi];
          var t = (sec - a[0]) / (b[0] - a[0]);
          t = t * t * (3 - 2 * t);
          return a[1] + (b[1] - a[1]) * t;
        }}
      }}
      return 90;
    }}
    return Math.min(97, 90 + (sec - expectedSec) * 0.12);
  }}
  function updateVisualProgress() {{
    if (done) return;
    var elapsedSec = (Date.now() - startedAt) / 1000;
    var progress = visualProgress(elapsedSec);
    var bar = document.querySelector('.market-loader-bar i');
    var pct = document.getElementById('market-loader-percent');
    if (bar) bar.style.width = progress.toFixed(1) + '%';
    if (pct) pct.textContent = Math.round(progress) + '%';
    var messageIndex = Math.min(statusMessages.length - 1, Math.floor(elapsedSec / 4));
    var marketStatus = document.getElementById('market-loader-status');
    if (marketStatus && elapsedSec > 2.5) {{
      if (elapsedSec >= 75) {{
        marketStatus.textContent = '連線時間較久，仍在等候資料回應…';
      }} else if (elapsedSec >= 60) {{
        marketStatus.textContent = '正在等候資料回應，請稍候…';
      }} else {{
        marketStatus.textContent = statusMessages[messageIndex];
      }}
    }}
    var stageStops = [2, 4, 6, 8];
    var targetStage = 0;
    for (var si2 = 0; si2 < stageStops.length; si2++) {{
      if (elapsedSec >= stageStops[si2]) targetStage = Math.min(stages.length - 1, si2 + 1);
    }}
    stageIndex = Math.max(stageIndex, targetStage);
    var steps = document.querySelectorAll('.market-loader-steps .app-load-step');
    for (var si = 0; si < steps.length; si++) {{
      steps[si].classList.remove('active');
      steps[si].classList.remove('done');
      var icon = steps[si].querySelector('span:first-child');
      if (si < stageIndex) {{ steps[si].classList.add('done'); if (icon) icon.textContent = '✓'; }}
      else if (si === stageIndex) {{ steps[si].classList.add('active'); if (icon) icon.textContent = '●'; }}
      else if (icon) icon.textContent = '○';
    }}
    visualTimer = window.setTimeout(updateVisualProgress, 1000);
  }}
  var visualTimer = window.setTimeout(updateVisualProgress, 40);

  function executeFragmentScripts(container) {{
    if (!container) return;
    container.querySelectorAll('script').forEach(function(oldScript) {{
      var replacement = document.createElement('script');
      Array.prototype.slice.call(oldScript.attributes).forEach(function(attr) {{
        replacement.setAttribute(attr.name, attr.value);
      }});
      replacement.text = oldScript.text || oldScript.textContent || '';
      oldScript.parentNode.replaceChild(replacement, oldScript);
    }});
  }}

  function finish(html) {{
    done = true;
    clearInterval(timer);
    if (visualTimer) window.clearTimeout(visualTimer);
    var bar = document.querySelector('.market-loader-bar i');
    var pct = document.getElementById('market-loader-percent');
    if (bar) bar.style.width = '100%';
    if (pct) pct.textContent = '100%';
    var marketStatus = document.getElementById('market-loader-status');
    if (marketStatus) marketStatus.textContent = '資料準備完成，正在開啟{title}…';
    var steps = document.querySelectorAll('.market-loader-steps .app-load-step');
    for (var si = 0; si < steps.length; si++) {{
      steps[si].classList.remove('active');
      steps[si].classList.add('done');
      var icon = steps[si].querySelector('span:first-child');
      if (icon) icon.textContent = '✓';
    }}
    setTimeout(function () {{
      var content = document.getElementById('content');
      if (!content) return;
      content.innerHTML = html;
      // 重要：LINE 直連先進入 Loader，再把 fragment 塞進 DOM。
      // innerHTML 不會自動執行其中的 <script>，這正是「朋友從首頁可以按、
      // 你從 LINE 進來不能按」的關鍵差異。這裡明確重建 script，讓走勢圖等
      // 頁面互動在 LINE 直連後也會初始化。
      executeFragmentScripts(content);
      content.style.display = '';
      document.dispatchEvent(new CustomEvent('stockbot:pagecontentready'));
      var loadingEl = document.getElementById('loading');
      if (loadingEl) loadingEl.classList.add('is-complete');
      setTimeout(function () {{
        if (loadingEl) loadingEl.classList.add('is-hidden');
        if (loadingEl) loadingEl.style.setProperty('display', 'none', 'important');
        if (content) {{
          content.classList.remove('market-page-enter');
          void content.offsetWidth;
          content.classList.add('market-page-enter');
          window.setTimeout(function() {{ content.classList.remove('market-page-enter'); }}, 180);
        }}
      }}, 340);
      if ({staged_literal}) {{
        var status = document.getElementById('detail-status');
        if (status) status.style.display = 'block';
        var stagedUrl = new URL(url, window.location.href);
        var detailParams = stagedUrl.searchParams;
        detailParams.set('fragment', '1');
        detailParams.set('detail', '1');
        // detail 請求不能沿用 fast=1，否則後端會再次回傳預覽殼，
        // 永遠不會進入完整內容／背景完成判斷。
        detailParams.delete('fast');
        var detailUrl = stagedUrl.href;
        var detailAttempt = 0;
        function loadDetail() {{
          detailAttempt += 1;
          fetchWithTimeout(detailUrl, 15000)
            .then(function (r) {{
              if (r.status === 401) throw new Error('登入狀態已失效');
              if (!r.ok) throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
              return r.text();
            }})
            .then(function (detailHtml) {{
              if (!content.isConnected) return;
              content.innerHTML = detailHtml;
              executeFragmentScripts(content);
              var pending = content.querySelector('[data-screener-pending="1"]');
              if (!pending && location.pathname === '/web/portfolio') {{
                document.dispatchEvent(new CustomEvent('stockbot:homedetailready'));
              }}
              if (pending && detailAttempt < 24) {{
                if (status) {{
                  status.style.display = 'block';
                  status.textContent = '即時資料仍在整理，頁面會自動再次檢查（第 ' + detailAttempt + ' 次）…';
                }}
                window.setTimeout(loadDetail, 5000);
              }} else if (status) {{
                status.style.display = pending ? 'block' : 'none';
              }}
            }})
            .catch(function (e) {{
              // 首屏資料已經可用；背景結果尚未完成時繼續輪詢，
              // 不把使用者卡在一次逾時或短暫 5xx。
              if (detailAttempt < 24) {{
                if (status) {{
                  status.style.display = 'block';
                  status.textContent = '完整分析暫時未回應，5 秒後自動重試（第 ' + detailAttempt + ' 次）…';
                }}
                window.setTimeout(loadDetail, 5000);
              }} else if (status) {{
                status.style.display = 'block';
                status.textContent = '完整分析仍未完成，請稍後重新整理查看最新狀態。';
              }}
              console.error(e);
            }});
        }}
        loadDetail();
      }}
    }}, 0);
  }}

  function fetchWithTimeout(url, timeoutMs) {{
    var timeoutId = null;
    var first = window.__sbFirstFetch;
    window.__sbFirstFetch = null;
    var request = first && first.url === url ? first.request
      : fetch(url, {{ credentials: 'same-origin', cache: 'no-store' }});
    var timeout = new Promise(function (_, reject) {{
      timeoutId = window.setTimeout(function () {{ reject(new Error('載入逾時，請重新整理查看最新狀態')); }}, timeoutMs);
    }});
    return Promise.race([request, timeout]).finally(function () {{
      if (timeoutId !== null) window.clearTimeout(timeoutId);
    }});
  }}
  var fragmentParams = new URLSearchParams(window.location.search);
  fragmentParams.set('fragment', '1');
  if ({staged_literal}) fragmentParams.set('fast', '1');
  var url = window.location.pathname + '?' + fragmentParams.toString();

  fetchWithTimeout(url, 90000)
    .then(function (r) {{
      if (r.status === 401) {{
        // Cookie 可能被 LINE WebView 清掉。先用同網域保存的 token
        // 嘗試恢復一次；若仍失效，才回到登入說明，不把完整登入頁
        // 塞進目前頁面的 content。
        var q = new URLSearchParams(window.location.search);
        var saved = null;
        try {{ saved = localStorage.getItem('stockbot_web_token'); }} catch (_) {{}}
        if (saved && q.get('auth_recover') !== '1'
           ) {{
          window.location.replace(window.location.pathname + '?t='
            + encodeURIComponent(saved) + '&auth_recover=1');
        }} else {{
          window.location.replace('/web/login');
        }}
        return null;
      }}
      if (!r.ok) {{
        var err = new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
        err.status = r.status;
        throw err;
      }}
      return r.text();
    }})
    .then(function (html) {{
        if (html !== null) finish(html);
    }})
    .catch(function (e) {{
      done = true;
      clearInterval(timer);
      if (visualTimer) window.clearTimeout(visualTimer);
      var message = (e && e.message ? e.message : String(e || '未知錯誤'));
      var marketStatus = document.getElementById('market-loader-status');
      var marketFoot = document.querySelector('.market-loader-foot');
      var loadingEl = document.getElementById('loading');
      if(loadingEl)loadingEl.dataset.uiLoadState='error';
      if(loadingEl)loadingEl.classList.remove('sb-quiet'); // 出錯要讓人看到原因和重新載入按鈕
      var marketMode = !!document.querySelector('.market-loading-screen');

      // 今日首頁使用全螢幕市場 Loader；其他頁面仍沿用原本的 loadstage。
      // 不要再假設 stageEl 一定存在，否則市場 Loader 出錯時會二次 TypeError，
      // 讓使用者只看到 90% 卡住，卻看不到真正原因。
      if (marketMode) {{
        if (marketStatus) {{
          marketStatus.textContent = message.indexOf('逾時') >= 0
            ? '分析時間較久，頁面尚未收到完整資料。'
            : '頁面資料暫時未完成，請重新載入。';
        }}
        var bar = document.querySelector('.market-loader-bar i');
        var pct = document.getElementById('market-loader-percent');
        if (bar) bar.style.width = '38%';
        if (pct) pct.textContent = '—';
        if (marketFoot) marketFoot.textContent =
          '可重新載入首頁；若持續發生，請檢查伺服器日誌。';
        if (loadingEl) {{
          var oldRetry = loadingEl.querySelector('.market-loader-retry');
          if (!oldRetry) {{
            oldRetry = document.createElement('button');
            oldRetry.className = 'market-loader-retry';
            oldRetry.type = 'button';
            oldRetry.textContent = '重新載入首頁';
            oldRetry.style.cssText = 'margin-top:16px;border:1px solid #b9c8d4;background:#fff;border-radius:999px;padding:9px 18px;color:#356B91;font-weight:800;font-size:12px;box-shadow:0 4px 12px rgba(53,107,145,.10);';
            oldRetry.onclick = function() {{
              try {{
                var u = new URL(window.location.href);
                u.searchParams.delete('fragment');
                u.searchParams.delete('_nav');
                u.searchParams.set('_retry', String(Date.now()));
                oldRetry.disabled = true;
                oldRetry.textContent = '重新載入中…';
                window.location.replace(u.pathname + (u.search ? '?' + u.searchParams.toString() : ''));
              }} catch (ignore) {{
                window.location.href = window.location.pathname + '?_retry=' + Date.now();
              }}
            }};
            var inner = loadingEl.querySelector('.market-loader-inner');
            if (inner) inner.appendChild(oldRetry);
          }}
        }}
      }} else if (stageEl) {{
        stageEl.textContent = '載入失敗：' + message;
        var hint = document.createElement('div');
        hint.className = 'sub';
        hint.style.marginTop = '8px';
        hint.textContent = '伺服器暫時沒有回應，通常重新整理一次就好。';
        if (stageEl.parentNode) stageEl.parentNode.appendChild(hint);
      }}
      console.error(e);
    }});
}})();
</script>"""
    # 防呆：若 shell 經過其他模板層／格式化流程後仍殘留 placeholder，
    # 在送出 HTML 前強制替換，絕不讓 {loader_title} 之類的字串出現在手機畫面。
    shell = (shell
             .replace("{loader_title}", str(loader_title))
             .replace("{loader_status}", str(loader_status))
             .replace("{loader_foot}", str(loader_foot))
             .replace("{launch_scene_html}", launch_scene_html))
    # 骨架也要走 render_page，才會帶上樣式與導覽列。
    page = render_page(title, shell, nav_active=nav_active)
    # 內容請求放在最前面就送出，不等後面二十個樣式檔下載完才開口要。
    return page.replace('<meta charset="UTF-8">', '<meta charset="UTF-8">\n' + _EARLY_FETCH % staged_literal, 1)


# 網址要跟載入畫面裡組的一模一樣，那邊才會接手用這一份。
_EARLY_FETCH = """<script>(function(){try{
var q=new URLSearchParams(location.search);q.set('fragment','1');if(%s)q.set('fast','1');
var url=location.pathname+'?'+q,request=fetch(url,{credentials:'same-origin',cache:'no-store'});
request.catch(function(){});window.__sbFirstFetch={url:url,request:request};
}catch(e){}})();</script>"""


def wants_fragment():
    """瀏覽器載入殼之後回頭要內容時會帶 fragment=1。"""
    return request.args.get("fragment") == "1"


def respond_page(title, body, nav_active):
    """
    內容算完後的回應：fragment 請求只回內容片段（給 JS 塞進頁面），
    否則回完整頁面——這樣即使 JS 被停用或有人直接開 fragment 網址，
    畫面仍然是完整可用的，不會變成一段沒有樣式的裸 HTML。
    """
    if wants_fragment():
        # 分頁內容由 JS 以 fragment=1 載入；不可讓瀏覽器／代理沿用舊 HTML。
        response = make_response(preserve_web_token(inject_csrf_inputs(body)))
        response.headers["Cache-Control"] = "no-store, no-cache, max-age=0, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response
    return render_page(title, body, nav_active=nav_active)


def _hv2_scope(css, prefix):
    out = []
    for chunk in re.split(r'(\{[^{}]*\})', css):
        if chunk.startswith('{') and chunk.endswith('}'):
            out.append(chunk)
        else:
            sels = [s.strip() for s in chunk.split(',') if s.strip()]
            out.append(','.join(prefix + ' ' + s for s in sels))
    return ''.join(out)

_HV2_GLOBAL_CSS = _HV2_NAV_CSS + _hv2_scope(_HV2_TREND_CSS, '#app-page-content')
