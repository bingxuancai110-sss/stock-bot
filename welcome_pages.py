"""歡迎頁（/auth/choose）與介紹頁（/about）。

兩頁都是公開、獨立的 HTML，不帶任何使用者資料，也不載入站內舊 CSS；
樣式在 static/welcome.css，配色對齊站內預設風格「霧藍」。
手機畫面是示意，數字固定，不是即時行情。
"""

WELCOME_CSS_VERSION = "wl-1"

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
<title>{title}</title>
</head>'''


def _phone_mock():
    """手機裡的「今日」頁示意（固定數字，非即時行情）。"""
    nav = "".join(
        f'<span class="{"on" if key == "home" else ""}">{_icon(key)}{label}</span>'
        for key, label in (("home", "今日"), ("pos", "持股"), ("search", "選股"), ("etf", "主動ETF"), ("more", "更多"))
    )
    return f'''<div class="wl-visual" aria-hidden="true">
  <div class="wl-phone"><div class="wl-screen">
    <div class="wl-ph-status"><span>9:41</span><span>5G ▮</span></div>
    <div class="wl-ph-head"><b>今日</b><span>盤後更新</span></div>
    <div class="wl-ph-hero"><small>加權指數</small><strong>23,418</strong><em>▲ 186 (+0.80%)</em>
      <svg viewBox="0 0 200 46" preserveAspectRatio="none"><defs><linearGradient id="wlfill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFB4AE" stop-opacity=".45"/><stop offset="1" stop-color="#FFB4AE" stop-opacity="0"/></linearGradient></defs>
        <path d="M0 34 L14 30 L28 33 L42 26 L56 28 L70 22 L84 25 L98 18 L112 21 L126 15 L140 17 L154 11 L168 14 L182 7 L200 9 L200 46 L0 46Z" fill="url(#wlfill)"/>
        <path d="M0 34 L14 30 L28 33 L42 26 L56 28 L70 22 L84 25 L98 18 L112 21 L126 15 L140 17 L154 11 L168 14 L182 7 L200 9" fill="none" stroke="#FFD7D3" stroke-width="2" stroke-linejoin="round"/></svg>
    </div>
    <div class="wl-ph-card"><div class="wl-ph-card-title"><span>我的組合</span><span>今日</span></div>
      <div class="wl-ph-total"><strong>$1,286,400</strong><em>+12,840 (+1.0%)</em></div>
      <div class="wl-ph-bars"><i style="flex:38;background:#244D68"></i><i style="flex:24;background:#5C93B4"></i><i style="flex:18;background:#9CC3D9"></i><i style="flex:20;background:#D5E3EC"></i></div>
    </div>
    <div class="wl-ph-card"><div class="wl-ph-card-title"><span>持股</span><span>漲跌</span></div>
      <div class="wl-ph-row"><span><b>台積電</b><small>2330</small></span><span class="wl-chg wl-up">+1.9%</span></div>
      <div class="wl-ph-row"><span><b>鴻海</b><small>2317</small></span><span class="wl-chg wl-up">+0.8%</span></div>
      <div class="wl-ph-row"><span><b>聯發科</b><small>2454</small></span><span class="wl-chg wl-down">−0.6%</span></div>
    </div>
    <div class="wl-ph-nav">{nav}</div>
  </div></div>
  <div class="wl-float wl-float-a"><span class="wl-float-icon">{_icon("spark")}</span><span>新手導覽<small>1 分鐘認識各分頁</small></span></div>
  <div class="wl-float wl-float-b"><span class="wl-float-icon">{_icon("trend")}</span><span>持股損益自動算<small>市值・配置・走勢</small></span></div>
</div>'''


def _top(links_html):
    return f'''<header class="wl-wrap wl-top">
  <a class="wl-brand" href="/about" aria-label="台股 BOT 介紹"><span class="wl-mark">{_icon("logo")}</span>台股 BOT</a>
  <nav class="wl-top-links" aria-label="頁首連結">{links_html}</nav>
</header>'''


def _foot():
    return ('<footer class="wl-wrap wl-foot"><span>© 台股 BOT · 投資資訊僅供研究參考，不構成買賣建議，也不會替你自動下單。</span>'
            '<a href="/about">認識台股 BOT →</a></footer>')


def _features(items, extra_class=""):
    cards = []
    for icon, title, text, bullets in items:
        bl = ("<ul>" + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>") if bullets else ""
        cards.append(f'<article class="wl-feature"><span class="wl-icon">{_icon(icon)}</span>'
                     f'<div><h3>{title}</h3><p>{text}</p></div>{bl}</article>')
    return f'<div class="wl-features {extra_class}">' + "".join(cards) + "</div>"


def _steps():
    return '''<ol class="wl-steps">
  <li class="wl-step"><b>用 Google 註冊</b><span>不用另外記帳號密碼，按一下就建立你的投資空間。</span></li>
  <li class="wl-step"><b>跟著 1 分鐘導覽</b><span>第一次進站會帶你認識今日、持股、選股、主動 ETF 各在哪裡。</span></li>
  <li class="wl-step"><b>新增第一筆持股</b><span>輸入股票、股數和成本，損益與配置就會每天自動更新。</span></li>
</ol>'''


def _auth_buttons(dark_bg=True):
    first = "wl-btn-light" if dark_bg else "wl-btn-dark"
    second = "wl-btn-glass" if dark_bg else "wl-btn-outline"
    return f'''<div class="wl-auth">
  <a class="wl-btn {first}" href="/auth/google?mode=register">{GOOGLE_G}<span>第一次使用，用 Google 註冊</span></a>
  <a class="wl-btn {second}" href="/auth/google?mode=login">{GOOGLE_G}<span>已有帳號，用 Google 登入</span></a>
  <p class="wl-auth-note">註冊只會建立新帳號、登入只會開啟既有帳號；不會因為 Email 相同就自動合併。</p>
</div>'''


def render_welcome_page(logged_out=False):
    """未登入入口：註冊／登入。"""
    notice = ('<div class="wl-notice wl-rise">' + _icon("check")
              + '已登出。你的持股資料都還在，下次用同一個 Google 帳號登入即可。</div>') if logged_out else ""
    features = _features([
        ("home", "今日總覽", "大盤、你的持股今天漲跌、要注意的事，打開就看到。", None),
        ("pie", "持股與損益", "記下買賣，市值、損益、配置比例與走勢自動整理。", None),
        ("search", "選股工作台", "分數、籌碼、技術轉折，每一檔都附上理由。", None),
        ("etf", "主動 ETF 動向", "經理人今天加碼、減碼什麼，一眼看懂。", None),
    ])
    return _head("台股 BOT｜登入或註冊", "台股 BOT：大盤、持股損益、選股與主動 ETF 動向整理在同一個地方。", "/auth/choose") + f'''
<body class="wl">
{_top('<a class="wl-top-link" href="/about">產品介紹</a>')}
<main class="wl-wrap">
  {notice}
  <section class="wl-hero" aria-labelledby="wl-title">
    <div class="wl-grid-lines"></div>
    <div class="wl-hero-copy wl-rise">
      <span class="wl-pill"><i></i>手機、電腦都能開</span>
      <h1 id="wl-title"><span class="wl-nw">看懂大盤、記好持股，</span><br><span class="wl-grad wl-nw">每天 3 分鐘掌握台股。</span></h1>
      <p class="wl-hero-lead">台股 BOT 把大盤、持股損益、選股線索和主動 ETF 動向整理在同一個地方，不用再到處切 App。</p>
      <ul class="wl-checks"><li>{_icon("check")}免下載</li><li>{_icon("check")}Google 一鍵登入</li><li>{_icon("check")}新手有導覽</li></ul>
      {_auth_buttons(True)}
    </div>
    <div class="wl-rise wl-rise-2">{_phone_mock()}</div>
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


def _screens():
    today = '''<div class="wl-mini-card"><div class="wl-mini-line"><span>加權指數</span><span style="color:var(--wl-up)">+0.80%</span></div>
      <svg viewBox="0 0 200 50" style="width:100%;height:56px;margin-top:6px" preserveAspectRatio="none"><path d="M0 40 L20 34 L40 37 L60 28 L80 31 L100 22 L120 25 L140 16 L160 19 L180 10 L200 12" fill="none" stroke="#D83D35" stroke-width="2.4" stroke-linejoin="round"/></svg></div>
      <div class="wl-mini-card"><div class="wl-mini-line"><span>今天要注意</span><small>3 則</small></div><span class="wl-tag is-red">持股創新高</span><span class="wl-tag">法說會</span><span class="wl-tag is-green">除息</span></div>'''
    positions = '''<div style="display:flex;align-items:center;gap:16px;height:100%"><div class="wl-donut"></div>
      <div class="wl-legend"><span><i style="background:#244D68"></i>半導體 38%</span><span><i style="background:#5C93B4"></i>電子零組件 24%</span><span><i style="background:#9CC3D9"></i>金融 18%</span><span><i style="background:#D5E3EC"></i>其他 20%</span></div></div>'''
    screener = '''<div class="wl-mini-card"><div class="wl-mini-line"><span>聯電 <small>2303</small></span><span class="wl-mini-score">86</span></div><span class="wl-tag">籌碼</span><span class="wl-tag is-red">轉強</span></div>
      <div class="wl-mini-card"><div class="wl-mini-line"><span>廣達 <small>2382</small></span><span class="wl-mini-score" style="background:#356B86">81</span></div><span class="wl-tag">雷達</span><span class="wl-tag">ETF 加碼</span></div>'''
    cards = (("今日", "打開就知道大盤和你的持股今天怎麼了。", today),
             ("持股", "配置比例、損益、組合走勢，一張圖看清楚。", positions),
             ("選股", "每一檔都有分數和理由，不只是一串代號。", screener))
    return '<div class="wl-screens">' + "".join(
        f'<article class="wl-shot"><div class="wl-shot-view" aria-hidden="true">{view}</div>'
        f'<div class="wl-shot-body"><b>{title}</b><span>{text}</span></div></article>'
        for title, text, view in cards) + "</div>"


def render_about_page():
    """公開產品介紹頁，可分享，不含任何使用者資料。"""
    features = _features([
        ("home", "今日總覽", "大盤概況、持股今日漲跌與重要提醒。", ["盤前與收盤觀察", "今天要注意的事"]),
        ("pie", "持股與損益", "記錄買賣，自動算市值、損益與配置。", ["組合走勢", "產業配置"]),
        ("search", "選股工作台", "用分數、籌碼與技術條件找標的。", ["黑馬與雷達名單", "轉折訊號"]),
        ("etf", "主動式 ETF", "追蹤經理人每天的加碼與減碼。", ["操作日報", "個股反查"]),
        ("map", "產業地圖", "看哪個族群正在轉強或轉弱。", ["族群熱度", "輪動位置"]),
        ("trophy", "排行榜與通知", "和其他使用者比績效，重要變化即時提醒。", ["月榜與賽季", "通知台"]),
    ], "is-six")
    faq = "".join(f"<details><summary>{q}</summary><p>{a}</p></details>" for q, a in FAQ)
    return _head("台股 BOT｜你的台股投資工作台", "認識台股 BOT：今日總覽、持股損益、選股工作台、主動式 ETF 與產業地圖，整理在同一個工作台。", "/about") + f'''
<body class="wl">
{_top('<a class="wl-top-link is-hide-sm" href="#features">功能</a><a class="wl-top-link is-hide-sm" href="#faq">常見問題</a><a class="wl-top-cta" href="/auth/choose">登入／註冊</a>')}
<main class="wl-wrap">
  <section class="wl-hero" aria-labelledby="wl-title">
    <div class="wl-grid-lines"></div>
    <div class="wl-hero-copy wl-rise">
      <span class="wl-pill"><i></i>台股投資工作台</span>
      <h1 id="wl-title"><span class="wl-nw">從大盤到持股，</span><br><span class="wl-grad wl-nw">一個工作台就夠。</span></h1>
      <p class="wl-hero-lead">台股 BOT 幫你整理每天要看的市場資訊：大盤、自己的持股、選股線索、主動 ETF 動向與產業輪動。打開網頁就能用，手機電腦都順。</p>
      <ul class="wl-checks"><li>{_icon("check")}免下載</li><li>{_icon("check")}Google 一鍵註冊</li><li>{_icon("check")}資料只有你看得到</li></ul>
      <div class="wl-auth"><a class="wl-btn wl-btn-light" href="/auth/choose">開始使用 →</a><a class="wl-btn wl-btn-glass" href="#features">先看看有哪些功能</a></div>
    </div>
    <div class="wl-rise wl-rise-2">{_phone_mock()}</div>
  </section>

  <section class="wl-section" id="features" aria-labelledby="wl-features-title">
    <div class="wl-head"><p class="wl-eyebrow">功能一覽</p><h2 id="wl-features-title">每天要看的，都在這裡</h2><p>不用在券商 App、新聞、論壇之間來回切換，重點幫你整理好。</p></div>
    {features}
  </section>

  <section class="wl-section" aria-labelledby="wl-screens-title">
    <div class="wl-head"><p class="wl-eyebrow">內頁長這樣</p><h2 id="wl-screens-title">清楚、好讀，手機上也一樣</h2><p>以下為畫面示意，數字非即時行情。</p></div>
    {_screens()}
  </section>

  <section class="wl-section" aria-labelledby="wl-steps-title">
    <div class="wl-head"><p class="wl-eyebrow">三步開始</p><h2 id="wl-steps-title">一分鐘就能上手</h2></div>
    {_steps()}
  </section>

  <section class="wl-section" id="faq" aria-labelledby="wl-faq-title">
    <div class="wl-head"><p class="wl-eyebrow">常見問題</p><h2 id="wl-faq-title">開始之前你可能想知道</h2></div>
    <div class="wl-faq">{faq}</div>
  </section>

  <section class="wl-section">
    <div class="wl-closing"><div><h2>準備好整理你的投資了嗎？</h2><p>用 Google 註冊，第一次進站有 1 分鐘新手導覽。</p></div>
      <a class="wl-btn wl-btn-light" href="/auth/choose">開始使用 →</a></div>
  </section>
</main>
{_foot()}
</body></html>'''
