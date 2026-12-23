"""歡迎頁（/auth/choose）與介紹頁（/about）。

兩頁都是公開、獨立的 HTML，不帶任何使用者資料，也不載入站內舊 CSS；
樣式在 static/welcome.css，配色對齊站內預設風格「霧藍」。
手機畫面是示意，數字固定，不是即時行情。
"""

WELCOME_CSS_VERSION = "wl-13"
WELCOME_JS_VERSION = "wl-10"

GOOGLE_G = (
    '<svg class="wl-g" viewBox="0 0 48 48" aria-hidden="true">'
    '<path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11a9.4 9.4 0 0 1-4.1 6.2v5.1h6.6c3.9-3.6 6.1-8.8 6.1-15z"/>'
    '<path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.5-4.9l-6.6-5.1c-1.8 1.2-4.1 2-6.9 2-5.3 0-9.8-3.6-11.4-8.4H5.8v5.3A20 20 0 0 0 24 44z"/>'
    '<path fill="#FBBC05" d="M12.6 27.6a12 12 0 0 1 0-7.2v-5.3H5.8a20 20 0 0 0 0 17.8z"/>'
    '<path fill="#EA4335" d="M24 12.1c3 0 5.7 1 7.8 3.1l5.8-5.8C34.1 6.1 29.5 4 24 4A20 20 0 0 0 5.8 15.1l6.8 5.3c1.6-4.8 6.1-8.3 11.4-8.3z"/>'
    '</svg>'
)

ICONS = {
    "logo": "M4 19V11M9.5 19V6M15 19v-9M20.5 19V4",
    "home": "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z",
    "pos": "M4 5h16v14H4zM8 9h8M8 13h5",
    "search": "M10.8 18a7.2 7.2 0 1 1 0-14.4 7.2 7.2 0 0 1 0 14.4zM16 16l5 5",
    "etf": "M4 5h16v14H4zM7 14l3-3 3 2 4-5M14 8h3v3",
    "more": "M5 5h14M5 12h14M5 19h14",
    "trend": "M3 17l5-5 4 4 8-8M14 8h6v6",
    "pie": "M12 3v9h9A9 9 0 1 1 12 3zM15 3.5A9 9 0 0 1 20.5 9H15z",
    "map": "M3 4h7v7H3zm10 0h8v4h-8zm0 7h8v9h-8zM3 14h7v6H3z",
    "trophy": "M8 4h8v5a4 4 0 0 1-8 0zM8 6H4v1a4 4 0 0 0 4 4M16 6h4v1a4 4 0 0 1-4 4M12 13v4M8 21h8M10 17h4v4h-4z",
    "bell": "M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0",
    "phone": "M8 3h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM11 18h2",
    "check": "M5 12.5l4.2 4.2L19 7",
    "spark": "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z",
    "shield": "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
}


def _icon(name):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


def _head(title, description, url_path):
    return f'''<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#F1F4F7">
<meta name="description" content="{description}">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="https://stock-bot-6xct.onrender.com{url_path}">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="台股 BOT">
<link rel="manifest" href="/web/manifest.json">
<link rel="apple-touch-icon" sizes="180x180" href="/static/apple-touch-icon-180.png?v=2">
<link rel="stylesheet" href="/static/welcome.css?v={WELCOME_CSS_VERSION}">
<script defer src="/static/welcome.js?v={WELCOME_JS_VERSION}"></script>
<title>{title}</title>
</head>'''


# 手機示意改用「完成版內頁」的真實截圖（static/about/*.jpg，示範資料）。
# blur = 要模糊的區塊 (上, 左, 寬, 高，單位 %)；fade = 從這個高度（%）往下漸層模糊。
SHOTS = (
    ("today", "今日", "home", "打開先看總市值、今天賺賠、有沒有贏大盤",
     [], 100),
    ("positions", "持股", "pos", "組合 vs 加權走勢、資產配置、一行一檔看損益",
     [], 100),
    ("etf", "主動ETF", "etf", "51 檔主動 ETF 的漲跌雷達，經理人加減碼一眼看",
     [], 100),
    ("screener", "選股", "search", "每一檔都有分數和上榜理由",
     [], 100),
    ("more", "更多", "more", "排行榜、產業地圖、加減碼規劃、換風格都在這",
     [], 100),
)


def _shot_img(key, blur, fade, alt):
    boxes = "".join(
        f'<i class="wl-blur" style="top:{t}%;left:{l}%;width:{w}%;height:{h}%"></i>' for t, l, w, h in blur)
    return (f'<div class="wl-shotimg" style="--fade:{fade}%"><img src="/static/about/{key}.jpg" alt="{alt}" '
            f'loading="lazy" decoding="async">{boxes}<span class="wl-fade"></span></div>')


def _phone_mock(floats=False):
    """手機裡輪播真實內頁截圖；點底欄切頁，手一碰就停止自動輪播。"""
    slides = "".join(
        f'<div class="wl-slide{" on" if i == 0 else ""}" data-i="{i}">{_shot_img(k, bl, fd, name + "頁面截圖")}</div>'
        for i, (k, name, _ic, _cap, bl, fd) in enumerate(SHOTS))
    nav = "".join(
        f'<button type="button" class="{"on" if i == 0 else ""}" data-i="{i}">{_icon(ic)}{name}</button>'
        for i, (_k, name, ic, _c, _b, _f) in enumerate(SHOTS))
    caps = "".join(
        f'<span class="wl-cap{" on" if i == 0 else ""}" data-i="{i}"><b>{name}</b>{cap}</span>'
        for i, (_k, name, _ic, cap, _b, _f) in enumerate(SHOTS))
    prog = "".join('<i></i>' for _ in SHOTS)
    fl = ""
    if floats:
        fl = (f'<span class="wl-float wl-float-a" aria-hidden="true"><span class="wl-float-icon">{_icon("trend")}</span><span>組合今日 <em class="wl-fup">▲0.57%</em><small>示範資料</small></span></span>'
              f'<span class="wl-float wl-float-b" aria-hidden="true"><span class="wl-float-icon">{_icon("spark")}</span><span>16 步新手導覽<small>一分鐘上手</small></span></span>')
    return f'''<div class="wl-visual" data-wl-phone>
  <div class="wl-phone"><div class="wl-screen">{slides}<div class="wl-pnav">{nav}</div></div><span class="wl-finger" aria-hidden="true"></span>{fl}</div>
  <div class="wl-caps" aria-live="polite">{caps}</div>
  <div class="wl-prog" aria-hidden="true">{prog}</div>
  <p class="wl-demo-note">畫面為示範資料；登入後看到的是你自己的資料。</p>
</div>'''


# 設定 → 外觀 的七種網站風格（顏色抄自 main.py WEB_UI_THEMES，只是示意色票）
THEME_SWATCHES = (
    ("經典霧藍", "#F1F4F7", "#FFFFFF", "#243647", "linear-gradient(135deg,#1B3C53,#356B86)", "#244D68", ""),
    ("夜間深色", "#0F161E", "#17212C", "#E8EFF4", "linear-gradient(135deg,#1D3B4D,#2B5670)", "#7DB9D6", ""),
    ("財經報刊", "#F2ECDF", "#FBF7EE", "#1C1915", "#1C1915", "#1C1915", " is-paper"),
    ("活力漸層", "#F3F0FF", "#FFFFFF", "#1F1A3D", "linear-gradient(135deg,#6A4CF0,#D24FB0)", "#6A4CF0", ""),
    ("毛玻璃", "#E9ECFA", "rgba(255,255,255,.62)", "#1B2240", "linear-gradient(135deg,#3D63F2,#8E6CF5)", "#3D63F2", " is-glass"),
    ("霓虹夜光", "#0A0820", "#141133", "#F2F0FF", "linear-gradient(135deg,#2A1873,#3B1E9A)", "#2DE2FF", " is-neon"),
    ("漫畫方塊", "#FFF3D1", "#FFFFFF", "#111111", "#FFD43B", "#111111", " is-pop"),
)


def _themes():
    cards = []
    for name, page, surf, ink, hero, brand, cls in THEME_SWATCHES:
        cards.append(
            f'<figure class="wl-theme{cls}" style="--t-page:{page};--t-surf:{surf};--t-ink:{ink};--t-hero:{hero};--t-brand:{brand}">'
            '<div class="wl-theme-scr" aria-hidden="true"><i class="t-hero"><s></s><s></s></i>'
            '<i class="t-row"><s></s><s></s><s></s></i><i class="t-card"><s></s><s></s></i><i class="t-btn"></i></div>'
            f'<figcaption>{name}</figcaption></figure>')
    return '<div class="wl-themes" data-wl-snap>' + "".join(cards) + "</div>"


NOTES = (
    ("早報", "08:00", "昨夜美股：那斯達克 +1.2%", "點開看今天的早報：大盤、外資動向、要注意的事"),
    ("主動 ETF", "15:40", "台積電 2330｜主動 ETF 持股異動", "3 檔主動 ETF 今天加碼，點開看經理人買了多少"),
    ("持股事件", "18:05", "你的持股有新動態", "2317 鴻海 公布重大訊息，點開看公司動態"),
)


def _notes():
    items = "".join(
        f'<li class="wl-note"><span class="wl-note-app">{_icon("logo")}</span><div><p class="wl-note-h"><b>台股 BOT・{k}</b><time>{t}</time></p>'
        f'<p class="wl-note-t">{h}</p><p class="wl-note-b">{b}</p></div></li>'
        for k, t, h, b in NOTES)
    return (f'<div class="wl-notes-wrap"><div class="wl-lock-scr"><p class="wl-lock-time">8:00</p><p class="wl-lock-date">星期四 12月24日</p>'
            f'<ol class="wl-notes">{items}</ol></div><p class="wl-demo-note2">通知內容為示範；可在設定裡選擇要收哪些通知，也能送到 LINE。</p></div>')


def _sticky():
    return (f'<div class="wl-sticky" data-wl-sticky><span><b>台股 BOT</b><small>免下載・第一次有 16 步導覽</small></span>'
            f'<a class="wl-sticky-btn" href="/auth/choose">{GOOGLE_G}開始使用</a></div>')


def _top(links_html):
    return f'''<header class="wl-wrap wl-top">
  <a class="wl-brand" href="/about" aria-label="台股 BOT 介紹"><span class="wl-mark">{_icon("logo")}</span>台股 BOT</a>
  <nav class="wl-top-links" aria-label="頁首連結">{links_html}</nav>
</header>'''


def _foot():
    return ('<footer class="wl-wrap wl-foot"><span>© 台股 BOT · 投資資訊僅供研究參考，不構成買賣建議，也不會替你自動下單。</span>'
            '<a href="/about">認識台股 BOT →</a></footer>')


SHOT_BY_ICON = {"home": "today", "pie": "positions", "search": "screener", "etf": "etf", "map": "more", "trophy": "more"}


def _features(items, extra_class=""):
    """功能卡：點一下彈出該頁的完整畫面（真實截圖）。"""
    cards = []
    for icon, title, text, bullets in items:
        bl = ("<ul>" + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>") if bullets else ""
        shot = SHOT_BY_ICON.get(icon, "")
        tap = f' data-wl-shot="{shot}" data-wl-title="{title}" tabindex="0" role="button" aria-haspopup="dialog"' if shot else ""
        chev = '<span class="wl-chev" aria-hidden="true"></span>' if shot else ""
        cards.append(f'<article class="wl-feature{" is-tap" if shot else ""}"{tap}><span class="wl-icon">{_icon(icon)}</span>'
                     f'<div><h3>{title}</h3><p>{text}</p></div>{chev}{bl}</article>')
    return f'<div class="wl-features {extra_class}">' + "".join(cards) + "</div>"


def _steps():
    return '''<ol class="wl-steps">
  <li class="wl-step"><b>用 Google 註冊</b><span>不用另外記帳號密碼，按一下就建立你的投資空間。</span></li>
  <li class="wl-step"><b>跟著 1 分鐘導覽</b><span>16 步帶你認識今日、持股、主動 ETF、選股、更多，可隨時跳過。</span></li>
  <li class="wl-step"><b>新增第一筆持股</b><span>輸入股票、股數和成本，損益與配置就會每天自動更新。</span></li>
</ol>'''


def _auth_buttons(dark_bg=True):
    """切換「第一次使用／已有帳號」＋一顆 Google 按鈕；沒有 JS 時也是可點的註冊連結。"""
    return f'''<div class="wl-authcard" data-wl-auth>
  <div class="wl-seg" role="tablist" aria-label="註冊或登入"><i></i>
    <button type="button" role="tab" class="on" aria-selected="true" data-mode="register">第一次使用</button>
    <button type="button" role="tab" aria-selected="false" data-mode="login">已有帳號</button></div>
  <a class="wl-gbtn" href="/auth/google?mode=register" data-wl-gbtn><span class="wl-gi">{GOOGLE_G}</span>
    <span class="wl-gt"><b data-wl-g1>用 Google 註冊</b><small data-wl-g2>10 秒建立你的投資空間</small></span>
    <span class="wl-go"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span></a>
  <p class="wl-auth-note" data-wl-note>只會建立新帳號，不會因為 Email 相同就和舊帳號合併。</p>
  <div class="wl-trust"><span>不會自動下單</span><span>只有你看得到持股</span></div>
</div>'''


def render_welcome_page(logged_out=False):
    """未登入入口：註冊／登入。"""
    notice = ('<div class="wl-notice wl-rise">' + _icon("check")
              + '已登出。你的持股資料都還在，下次用同一個 Google 帳號登入即可。</div>') if logged_out else ""
    features = _features([
        ("home", "今日總覽", "總市值、今日損益、相對大盤，打開就看到。", ["總市值與今日損益", "加權指數對照", "今日組合貢獻"]),
        ("pie", "持股與損益", "記下買賣，市值、損益、配置比例與走勢自動整理。", ["組合 vs 加權走勢", "資產配置", "交易紀錄"]),
        ("search", "選股工作台", "分數、籌碼、技術轉折，每一檔都附上理由。", ["黑馬、雷達、轉折、籌碼", "分數與上榜理由", "篩選與搜尋"]),
        ("etf", "主動 ETF 動向", "經理人今天加碼、減碼什麼，一眼看懂。", ["ETF 雷達", "操作日報與今日訊號", "個股反查、影子基金"]),
    ])
    return _head("台股 BOT｜登入或註冊", "台股 BOT：大盤、持股損益、選股與主動 ETF 動向整理在同一個地方。", "/auth/choose") + f'''
<body class="wl">
{_top('<a class="wl-top-link" href="/about">產品介紹</a>')}
<main class="wl-wrap">
  {notice}
  <section class="wl-hero has-auth" aria-labelledby="wl-title">
    <div class="wl-grid-lines"></div>
    <div class="wl-hero-copy wl-rise">
      <span class="wl-pill"><i></i>手機、電腦都能開</span>
      <h1 id="wl-title"><span class="wl-nw">看懂大盤、記好持股，</span><br><span class="wl-grad wl-nw">每天 3 分鐘掌握台股。</span></h1>
      <p class="wl-hero-lead">台股 BOT 把大盤、持股損益、選股線索和主動 ETF 動向整理在同一個地方，不用再到處切 App。</p>
      <ul class="wl-checks"><li>{_icon("check")}免下載</li><li>{_icon("check")}Google 一鍵登入</li><li>{_icon("check")}新手有導覽</li></ul>
    </div>
    <div class="wl-rise wl-rise-2">{_phone_mock()}</div>
    <div class="wl-rise wl-rise-3 wl-auth-slot">{_auth_buttons(True)}</div>
  </section>

  <section class="wl-section" aria-labelledby="wl-features-title">
    <div class="wl-head"><p class="wl-eyebrow">登入後可以做什麼</p><h2 id="wl-features-title">四個分頁，涵蓋你每天要看的事</h2></div>
    {features}
  </section>

  <section class="wl-section" aria-labelledby="wl-steps-title">
    <div class="wl-head"><p class="wl-eyebrow">三步開始</p><h2 id="wl-steps-title">第一次來？這樣開始最快</h2></div>
    {_steps()}
  </section>

  <section class="wl-section">
    <div class="wl-band"><span class="wl-icon">{_icon("phone")}</span><div><b>不用到 App Store 下載</b><p>登入後可以照著教學，把台股 BOT 加到 iPhone 或 Android 主畫面，像 App 一樣一點就開。</p></div></div>
  </section>
</main>
{_foot()}
</body></html>'''


FAQ = (
    ("台股 BOT 是主動式 ETF 或基金嗎？", "不是。台股 BOT 是市場資訊整理與投資觀察工具，不發行基金、ETF 或其他投資商品。"),
    ("行情是即時更新的嗎？", "資料來源、更新頻率會依功能頁與來源而不同，請以頁面顯示的行情日期、更新時間與資料狀態為準。"),
    ("其他人能看到我的持股嗎？", "不會。個人持股與組合資料需要登入後才看得到，這個公開介紹頁不會顯示任何個人資料。"),
    ("台股 BOT 會幫我自動買賣嗎？", "不會。頁面提供市場觀察及分析工具，不會自動替使用者下單，投資決策與交易由使用者自行判斷。"),
)


# 介紹頁首屏的跑馬燈：示範行情（數字取自介紹頁截圖的示範資料，不是即時報價）
TICKER = (
    ("加權指數", "23,145", "+0.82%", 1), ("台積電", "1,065", "+1.24%", 1), ("奇鋐", "1,245", "+4.18%", 1),
    ("廣達", "312.5", "+2.63%", 1), ("台達電", "468.0", "-0.42%", -1), ("聯發科", "1,640", "+0.86%", 1),
    ("主動統一台股增長", "20.75", "-2.67%", -1), ("鴻海", "204.5", "-0.24%", -1), ("主動中信台灣收益", "6.34", "-2.01%", -1),
)

# 「打開之後」逐頁導覽：每頁的標註位置以截圖原寬 560px 為準（x, y, w, h，單位 px）
STORY = (
    ("today", "今日", "打開第一眼，先知道今天賺多少",
     "總市值、今天損益、有沒有贏大盤，放在同一個畫面最上面。不用自己開計算機。",
     ((24, 110, 512, 256, "總市值和今天賺賠"), (24, 400, 512, 180, "跟加權指數比，贏還是輸"), (24, 620, 512, 120, "常用功能一點就到"))),
    ("positions", "持股", "每一檔賺賠，自動幫你算好",
     "記下買賣之後，市值、損益、資產配置每天自動更新。走勢圖直接拿你的組合跟大盤比。",
     ((24, 116, 512, 464, "你的組合 vs 加權指數"), (24, 610, 512, 320, "資產配置一條看完"))),
    ("etf", "主動 ETF", "經理人今天買了什麼，一眼看",
     "51 檔主動式 ETF 的漲跌雷達，加上每天的操作日報：誰加碼、誰減碼、買了多少。",
     ((24, 236, 512, 250, "51 檔今天漲跌分布"), (24, 506, 512, 108, "今天有哪些加減碼"))),
    ("screener", "選股", "每一檔都有分數，也有上榜理由",
     "黑馬、雷達、轉折、籌碼、波段，各種條件先幫你篩過一輪，點進去看為什麼上榜。",
     ((24, 176, 512, 54, "切換不同的選股名單"), (24, 380, 512, 290, "分數高低一眼比"))),
    ("more", "更多", "比較、排行、產業地圖都在這",
     "個股比較、排行榜、產業地圖、加減碼規劃、交易紀錄，還能換成你喜歡的網站風格。",
     ((24, 300, 512, 250, "常用：比較、排行、產業地圖"), (24, 610, 512, 420, "工具：加減碼規劃、交易紀錄"))),
)


def _ticker():
    row = "".join(
        f'<span class="{"is-up" if d > 0 else "is-down"}"><b>{n}</b><em>{px}</em><i>{"▲" if d > 0 else "▼"} {ch.lstrip("+-")}</i></span>'
        for n, px, ch, d in TICKER)
    return (f'<div class="ab-ticker" aria-hidden="true"><div class="ab-ticker-track"><div>{row}</div><div>{row}</div></div></div>')


def _story():
    n = len(STORY)
    rail = "".join(f'<button type="button" data-ab-go="{i}"{" class=\"on\"" if i == 0 else ""}><small>{i + 1:02d}</small>{tab}</button>'
                   for i, (_k, tab, *_r) in enumerate(STORY))
    slides, panes = [], []
    for i, (key, tab, title, text, pins) in enumerate(STORY):
        marks = "".join(
            f'<span class="ab-pin" style="--x:{x / 5.6:.2f};--y:{y / 5.6:.2f};--w:{w / 5.6:.2f};--h:{h / 5.6:.2f};--d:{k}">'
            f'<b>{k + 1}</b><em>{label}</em></span>'
            for k, (x, y, w, h, label) in enumerate(pins))
        slides.append(f'<div class="ab-slide{" on" if i == 0 else ""}"><img src="/static/about/{key}.jpg" alt="{tab}頁面畫面" '
                      f'loading="{"eager" if i == 0 else "lazy"}" decoding="async">{marks}</div>')
        items = "".join(f"<li><b>{k + 1}</b>{p[4]}</li>" for k, p in enumerate(pins))
        panes.append(f'<article class="ab-pane{" on" if i == 0 else ""}"><p class="ab-no">{i + 1:02d}<span>／{n:02d}　{tab}</span></p>'
                     f'<h3>{title}</h3><p>{text}</p><ol>{items}</ol></article>')
    return f'''<section class="ab-story" id="tour" style="--n:{n}" data-ab-story aria-label="打開之後長這樣">
  <div class="ab-stage">
    <div class="ab-rail" role="tablist" aria-label="分頁">{rail}<i class="ab-rail-bar"></i></div>
    <div class="ab-panes">{"".join(panes)}</div>
    <div class="ab-device"><div class="ab-screen">{"".join(slides)}</div><p class="ab-note">示範資料；登入後是你自己的資料</p></div>
  </div>
</section>'''


def render_about_page():
    """公開產品介紹頁，可分享，不含任何使用者資料。"""
    faq = "".join(f"<details><summary>{q}</summary><p>{a}</p></details>" for q, a in FAQ)
    return _head("台股 BOT｜你的台股投資工作台", "認識台股 BOT：今日總覽、持股損益、選股工作台、主動式 ETF 與產業地圖，整理在同一個工作台。", "/about") + f'''
<body class="wl wl-ab">
{_top('<a class="wl-top-link is-hide-sm" href="#tour">導覽</a><a class="wl-top-link is-hide-sm" href="#faq">常見問題</a><a class="wl-top-cta" href="/auth/choose">登入／註冊</a>')}
<main>
  <section class="ab-hero" aria-labelledby="wl-title">
    {_ticker()}
    <div class="ab-hero-in">
      <div class="ab-hero-copy">
        <p class="ab-kicker"><i></i>給自己管錢的台股投資人</p>
        <h1 id="wl-title">每天打開一次，<br><span>台股的事都知道了。</span></h1>
        <p class="ab-lead">你的持股今天賺多少、大盤怎麼走、主動 ETF 經理人在買什麼，台股 BOT 幫你整理在同一個畫面。網頁打開就能用，不用下載。</p>
        <div class="ab-cta"><a class="ab-btn ab-btn-g" href="/auth/choose">{GOOGLE_G}用 Google 開始</a><a class="ab-btn ab-btn-line" href="#tour">先看裡面長怎樣 ↓</a></div>
      </div>
      <div class="ab-hero-art" aria-hidden="true">
        <div class="ab-crop ab-crop-a"></div>
        <div class="ab-crop ab-crop-b"></div>
        <div class="ab-crop ab-crop-c"></div>
      </div>
    </div>
  </section>

  <div class="ab-intro wl-wrap"><h2>打開之後長這樣</h2><p>往下滑，一頁一頁看。畫面都是正式版截圖，數字是示範資料。</p></div>
  {_story()}

  <div class="wl-wrap">
  <section class="wl-section wl-notes-sec" aria-labelledby="wl-notes-title">
    <div class="wl-notes-copy"><p class="ab-label">通知</p><h2 id="wl-notes-title">不用一直盯盤，<br>有變化它會跟你說</h2><p>早報、持股動態、主動 ETF 加減碼、波段訊號，只收你想要的。加到主畫面後，iPhone 和 Android 都能收到手機通知。</p></div>
    {_notes()}
  </section>

  <section class="wl-section" aria-labelledby="wl-themes-title">
    <div class="ab-head"><p class="ab-label">外觀</p><h2 id="wl-themes-title">7 種風格，點一下就換</h2><p>在「設定 → 外觀」挑你喜歡的樣子，晚上也有深色可以選。</p></div>
    {_themes()}
  </section>

  <section class="wl-section" aria-labelledby="wl-steps-title">
    <div class="ab-head"><p class="ab-label">開始</p><h2 id="wl-steps-title">一分鐘就能上手</h2></div>
    {_steps()}
  </section>

  <section class="wl-section" id="faq" aria-labelledby="wl-faq-title">
    <div class="ab-head"><p class="ab-label">常見問題</p><h2 id="wl-faq-title">開始之前你可能想知道</h2></div>
    <div class="wl-faq">{faq}</div>
  </section>

  <section class="wl-section">
    <div class="ab-closing"><div><h2>今天收盤，<br>就用它看一次。</h2><p>用 Google 註冊，第一次進站有 16 步新手導覽。</p></div>
      <a class="ab-btn ab-btn-g" href="/auth/choose">{GOOGLE_G}用 Google 開始</a></div>
  </section>
  </div>
</main>
{_sticky()}
{_foot()}
</body></html>'''
