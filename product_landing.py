"""Public, shareable product introduction for the Taiwan Stock Bot."""


def render_product_landing():
    """Return a self-contained marketing page with no user-specific data or APIs."""
    return r'''<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f5f7f5">
  <meta name="description" content="用台股 BOT 整理市場觀察、個股圖表、選股工具、投資組合與產業輪動，一個介面快速掌握。">
  <meta property="og:type" content="website">
  <meta property="og:title" content="台股 BOT｜市場觀察與產業輪動，一頁掌握">
  <meta property="og:description" content="看看台股 BOT 如何整合市場觀察、個股圖表、選股工具、投資組合與產業地圖。">
  <meta property="og:url" content="https://stock-bot-6xct.onrender.com/about">
  <title>台股 BOT｜市場觀察與產業輪動，一頁掌握</title>
  <style>
    :root{color-scheme:light;--ink:#183545;--muted:#61747b;--line:#dce5e1;--paper:#f5f7f5;--white:#fff;--blue:#1c3b49;--blue2:#285c70;--sage:#dcece4;--gold:#d2ae72;--red:#bd5149;--green:#218365;--radius:24px;--shadow:0 18px 55px rgba(26,54,66,.09)}
    *{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--paper);color:var(--ink);font-family:system-ui,-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC",sans-serif;-webkit-font-smoothing:antialiased}a{color:inherit}button,a{-webkit-tap-highlight-color:transparent}a:focus-visible{outline:3px solid #5790a0;outline-offset:4px}
    .page{width:min(1160px,100% - 48px);margin:auto}.topbar{height:78px;display:flex;align-items:center;justify-content:space-between;gap:20px}.brand{display:inline-flex;align-items:center;gap:11px;text-decoration:none;font-size:17px;font-weight:850;letter-spacing:-.03em}.brand-mark{display:grid;place-items:center;width:38px;height:38px;border-radius:13px;background:var(--blue);color:#fff}.brand-mark svg{width:23px;height:23px}.top-actions{display:flex;align-items:center;gap:19px}.top-actions a{text-decoration:none;font-size:13px;font-weight:750}.top-actions .login{padding:10px 17px;border:1px solid var(--line);border-radius:99px;background:#fff}
    .hero{position:relative;isolation:isolate;display:grid;grid-template-columns:minmax(0,1.04fr) minmax(340px,.96fr);gap:36px;align-items:center;min-height:510px;padding:62px clamp(28px,6vw,76px);border-radius:34px;overflow:hidden;background:radial-gradient(circle at 82% 18%,rgba(119,169,173,.23),transparent 31%),linear-gradient(133deg,#193846,#214b59 57%,#285565);color:#fff;box-shadow:var(--shadow)}.hero:after{content:"";position:absolute;z-index:-1;inset:0;background-image:linear-gradient(rgba(255,255,255,.035) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.035) 1px,transparent 1px);background-size:38px 38px;mask-image:linear-gradient(100deg,transparent,black)}.hero-copy{max-width:560px}.eyebrow{display:inline-flex;align-items:center;gap:9px;margin:0 0 19px;color:#c8dbd9;font-size:11px;font-weight:850;letter-spacing:.15em;text-transform:uppercase}.eyebrow:before{content:"";width:23px;height:2px;background:var(--gold)}h1{max-width:650px;margin:0;font-size:clamp(38px,5vw,61px);line-height:1.16;letter-spacing:-.055em;font-weight:880}.hero-copy>p{max-width:480px;margin:20px 0 0;color:#d4e0df;font-size:16px;line-height:1.9}.hero-actions{display:flex;flex-wrap:wrap;gap:11px;margin-top:29px}.cta{display:inline-flex;min-height:50px;align-items:center;justify-content:center;gap:9px;padding:0 19px;border:1px solid transparent;border-radius:13px;text-decoration:none;font-weight:850;font-size:14px;transition:transform .16s ease,background-color .16s ease}.cta:hover{transform:translateY(-2px)}.cta-primary{background:#f4eee2;color:#263c43}.cta-secondary{border-color:rgba(255,255,255,.24);background:rgba(255,255,255,.06);color:#fff}.hero-note{margin-top:17px;color:#b9cccd;font-size:11px;line-height:1.65}
    .product-preview{position:relative;width:min(100%,430px);justify-self:end;padding:16px;border:1px solid rgba(255,255,255,.18);border-radius:25px;background:rgba(238,246,244,.12);box-shadow:0 22px 50px rgba(7,25,33,.25);backdrop-filter:blur(12px)}.preview-window{padding:17px;border-radius:18px;background:#f8faf8;color:var(--ink)}.preview-top{display:flex;justify-content:space-between;align-items:center;gap:10px;padding-bottom:14px;border-bottom:1px solid #e5ebe8}.preview-top b{font-size:14px}.preview-pill{padding:6px 9px;border-radius:99px;background:#e7f0ec;color:#587367;font-size:10px;font-weight:800}.preview-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}.preview-card{min-width:0;padding:12px;border:1px solid #e6ece9;border-radius:13px;background:#fff}.preview-card.wide{grid-column:1/-1}.preview-label{color:#71838a;font-size:10px;font-weight:750}.preview-card h3{margin:5px 0 0;font-size:14px}.preview-lines{display:flex;align-items:end;gap:5px;height:54px;margin-top:9px}.preview-lines i{flex:1;border-radius:4px 4px 1px 1px;background:linear-gradient(180deg,#72a895,#b5d1c3)}.preview-lines i:nth-child(1){height:32%}.preview-lines i:nth-child(2){height:48%}.preview-lines i:nth-child(3){height:37%}.preview-lines i:nth-child(4){height:64%}.preview-lines i:nth-child(5){height:52%}.preview-lines i:nth-child(6){height:78%}.preview-lines i:nth-child(7){height:91%;background:linear-gradient(180deg,#c96b60,#e0a096)}.preview-bars{display:grid;gap:7px;margin-top:11px}.preview-bar{display:grid;grid-template-columns:66px 1fr 32px;align-items:center;gap:6px;font-size:9px;color:#5e737c}.preview-bar i{height:6px;border-radius:99px;background:#e9efed;overflow:hidden}.preview-bar i:after{content:"";display:block;width:var(--w);height:100%;border-radius:inherit;background:#69a28d}.preview-caption{margin:10px 0 0;text-align:right;color:#d3e1df;font-size:10px}
    .trust-strip{display:grid;grid-template-columns:repeat(3,1fr);margin:22px 0 0;padding:0 5px}.trust-item{padding:7px 20px;border-right:1px solid var(--line)}.trust-item:first-child{padding-left:0}.trust-item:last-child{border:0}.trust-item b{display:block;font-size:13px}.trust-item span{display:block;margin-top:4px;color:var(--muted);font-size:11px;line-height:1.6}
    .preview-bar{grid-template-columns:48px minmax(0,1fr) 32px}.preview-bar .preview-track{display:block;height:6px;border-radius:99px;background:#e9efed;overflow:hidden}.preview-bar .preview-track i{display:block;width:var(--w);height:100%;border-radius:inherit;background:#69a28d}.preview-bar .preview-track i:after{display:none}
    .section{padding:88px 0 0}.section-heading{max-width:650px;margin-bottom:27px}.section-heading .eyebrow{margin-bottom:10px;color:#668079}.section-heading h2{margin:0;font-size:clamp(27px,3.5vw,39px);line-height:1.3;letter-spacing:-.045em}.section-heading p{margin:10px 0 0;color:var(--muted);font-size:14px;line-height:1.8}.feature-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.feature{min-width:0;padding:23px;border:1px solid var(--line);border-radius:20px;background:#fff;transition:transform .18s ease,box-shadow .18s ease}.feature:hover{transform:translateY(-3px);box-shadow:0 14px 34px rgba(26,54,66,.08)}.feature-icon{display:grid;place-items:center;width:43px;height:43px;border-radius:14px;background:#e9f2ed;color:#39745e}.feature-icon svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}.feature h3{margin:17px 0 7px;font-size:18px}.feature p{margin:0;color:var(--muted);font-size:13px;line-height:1.8}.feature ul{display:grid;gap:7px;margin:15px 0 0;padding:0;list-style:none}.feature li{display:flex;gap:8px;color:#3f5862;font-size:12px;line-height:1.55}.feature li:before{content:"✓";color:#43866c;font-weight:900}
    .workflow{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;border:1px solid var(--line);border-radius:22px;background:#fff;overflow:hidden}.step{position:relative;padding:25px}.step+.step{border-left:1px solid var(--line)}.step-no{color:#6c9a87;font-size:11px;font-weight:900;letter-spacing:.1em}.step h3{margin:10px 0 7px;font-size:16px}.step p{margin:0;color:var(--muted);font-size:12px;line-height:1.8}
    .closing{display:flex;align-items:center;justify-content:space-between;gap:24px;margin:82px 0 0;padding:34px 38px;border-radius:24px;background:#e7efeb}.closing h2{margin:0;font-size:clamp(22px,3vw,30px);letter-spacing:-.04em}.closing p{margin:7px 0 0;color:var(--muted);font-size:13px;line-height:1.7}.closing .cta{flex:none;background:var(--blue);color:#fff}.disclaimer{margin:17px 0 0;color:#74858a;font-size:10px;line-height:1.8}.footer{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:36px 0 28px;color:#74858a;font-size:11px}.footer a{font-weight:750;text-decoration:none}
    @media(max-width:850px){.page{width:min(100% - 32px,680px)}.hero{grid-template-columns:1fr;gap:32px;min-height:0;padding:44px clamp(22px,6vw,44px)}.product-preview{width:min(100%,520px);justify-self:start}.feature-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.section{padding-top:66px}}
    @media(max-width:560px){.page{width:calc(100% - 28px)}.topbar{height:66px}.brand{font-size:15px}.brand-mark{width:35px;height:35px}.top-actions{gap:10px}.top-actions>a:first-child{display:none}.top-actions .login{padding:9px 12px;font-size:12px}.hero{gap:25px;padding:34px 21px 23px;border-radius:24px}.eyebrow{font-size:9px;margin-bottom:13px}h1{font-size:clamp(35px,10vw,48px)}.hero-copy>p{margin-top:14px;font-size:14px;line-height:1.8}.hero-actions{margin-top:21px}.cta{min-height:47px;padding:0 14px;font-size:12px}.hero-note{font-size:10px}.product-preview{padding:9px;border-radius:19px}.preview-window{padding:13px}.preview-card{padding:10px}.preview-card h3{font-size:12px}.preview-lines{height:43px}.trust-strip{gap:0;margin-top:17px;padding:0}.trust-item{padding:6px 10px}.trust-item b{font-size:11px}.trust-item span{font-size:9px}.section{padding-top:56px}.section-heading{margin-bottom:18px}.section-heading p{font-size:13px}.feature-grid{grid-template-columns:1fr;gap:9px}.feature{display:grid;grid-template-columns:42px minmax(0,1fr);column-gap:12px;padding:15px;border-radius:16px}.feature-icon{grid-row:1/4;width:40px;height:40px}.feature h3{margin:0 0 3px;font-size:15px}.feature p{font-size:11px;line-height:1.65}.feature ul{grid-column:2;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px 10px;margin-top:9px}.feature li{font-size:10px}.workflow{grid-template-columns:1fr;border-radius:17px}.step{display:grid;grid-template-columns:30px 1fr;column-gap:7px;padding:15px}.step+.step{border-left:0;border-top:1px solid var(--line)}.step-no{grid-row:1/3}.step h3{margin:0 0 3px;font-size:14px}.step p{font-size:11px}.closing{display:block;margin-top:55px;padding:23px 19px;border-radius:19px}.closing p{font-size:12px}.closing .cta{margin-top:17px;width:100%}.disclaimer{font-size:9px}.footer{padding:27px 0 22px;font-size:10px}}
    @media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.cta,.feature{transition:none}}
  </style>
</head>
<body>
  <div class="page">
    <header class="topbar">
      <a class="brand" href="/about" aria-label="台股 BOT 介紹頁首頁">
        <span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 18V9m5 9V5m5 13v-6m5 6V3" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/><path d="M2 21h20" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg></span>
        <span>台股 BOT</span>
      </a>
      <nav class="top-actions" aria-label="主要連結"><a href="#features">功能介紹</a><a class="login" href="/auth/choose?ui=v11-botanical-editorial">登入／開始使用&nbsp; →</a></nav>
    </header>

    <main>
      <section class="hero" aria-labelledby="hero-title">
        <div class="hero-copy">
          <p class="eyebrow">TAIWAN STOCK MARKET COMPANION</p>
          <h1 id="hero-title">看市場、看個股，<br>把投資觀察整理在一起。</h1>
          <p>台股 BOT 把大盤觀察、個股圖表、選股工具、投資組合與產業地圖，收進一個為手機操作設計的介面。</p>
          <div class="hero-actions"><a class="cta cta-primary" href="/auth/choose?ui=v11-botanical-editorial">登入／註冊，開始看看 <span aria-hidden="true">→</span></a><a class="cta cta-secondary" href="#features">認識功能</a></div>
          <p class="hero-note">個人投資資料只會在登入後顯示。行情卡片會標示可用資料與更新狀態。</p>
        </div>
        <div class="product-preview" aria-label="台股 BOT 介面示意">
          <div class="preview-window">
            <div class="preview-top"><b>投資觀察工作台</b><span class="preview-pill">功能介面示意</span></div>
            <div class="preview-grid">
              <article class="preview-card wide"><span class="preview-label">個股看盤</span><h3>價格走勢與技術圖表</h3><div class="preview-lines" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div></article>
              <article class="preview-card"><span class="preview-label">市場觀察</span><h3>指數與風險提示</h3><div class="preview-bars" aria-hidden="true"><span class="preview-bar"><b>市場</b><span class="preview-track"><i style="--w:76%"></i></span><b>觀察</b></span><span class="preview-bar"><b>個股</b><span class="preview-track"><i style="--w:54%"></i></span><b>追蹤</b></span></div></article>
              <article class="preview-card"><span class="preview-label">產業地圖</span><h3>族群強弱與輪動</h3><div class="preview-bars" aria-hidden="true"><span class="preview-bar"><b>族群</b><span class="preview-track"><i style="--w:84%"></i></span><b>比較</b></span><span class="preview-bar"><b>趨勢</b><span class="preview-track"><i style="--w:61%"></i></span><b>回看</b></span></div></article>
            </div>
          </div>
          <p class="preview-caption">介面示意，非即時行情</p>
        </div>
      </section>

      <div class="trust-strip" aria-label="產品特色">
        <div class="trust-item"><b>一個介面</b><span>市場、個股與組合集中查看</span></div>
        <div class="trust-item"><b>手機優先</b><span>觸控操作與清楚的頁面導覽</span></div>
        <div class="trust-item"><b>更新有依據</b><span>依資料來源顯示行情日期與狀態</span></div>
      </div>

      <section class="section" id="features" aria-labelledby="features-title">
        <div class="section-heading"><p class="eyebrow">WHAT YOU CAN DO</p><h2 id="features-title">從市場全貌，到自己的觀察清單</h2><p>把分散的行情與分析工具放進一致的使用流程，想看全市場或追蹤個股都能快速切換。</p></div>
        <div class="feature-grid">
          <article class="feature"><span class="feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 19V9m5 10V5m5 14v-7m5 7V3M2 21h20"/></svg></span><h3>市場與大盤</h3><p>查看大盤概況、主要市場指標與風險觀察，快速掌握市場背景。</p><ul><li>今日市場總覽</li><li>盤前與收盤觀察</li><li>重要市場提醒</li></ul></article>
          <article class="feature"><span class="feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 19V5m0 14h16M7 15l4-4 3 2 6-7"/><path d="M16 6h4v4"/></svg></span><h3>個股圖表與追蹤</h3><p>用 K 線與常用技術指標查看走勢，管理持股與自選觀察名單。</p><ul><li>日、週、年線檢視</li><li>技術指標與畫線</li><li>持股與資產配置</li></ul></article>
          <article class="feature"><span class="feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5M8 10.5h5m-2.5-2.5v5"/></svg></span><h3>選股與市場排行</h3><p>用不同觀察入口整理市場名單，查看條件、排名與個股資訊。</p><ul><li>雷達與黑馬名單</li><li>條件篩選與搜尋</li><li>排行榜與歷史表現</li></ul></article>
          <article class="feature"><span class="feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 6h16v13H4zM8 3v6m8-6v6M7 13h4m2 0h4m-10 3h4"/></svg></span><h3>產業地圖</h3><p>以概念族群查看市場熱度，追蹤相對大盤的強弱與近期輪動變化。</p><ul><li>概念族群熱力圖</li><li>產業強弱排行</li><li>輪動位置與歷史軌跡</li></ul></article>
          <article class="feature"><span class="feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9m-8 12h4"/></svg></span><h3>通知與變化摘要</h3><p>集中查看市場、產業地圖、雷達、黑馬與自選股的近期變化。</p><ul><li>依類別快速篩選</li><li>回看近期通知</li><li>從通知前往相關頁面</li></ul></article>
          <article class="feature"><span class="feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 19V5m0 14h16M7 16l4-4 3 2 5-6"/><circle cx="7" cy="16" r="1"/><circle cx="11" cy="12" r="1"/><circle cx="14" cy="14" r="1"/><circle cx="19" cy="8" r="1"/></svg></span><h3>投資組合概況</h3><p>整理個人持股與現金配置，並查看組合表現與近期操作紀錄。</p><ul><li>持股權重與資產配置</li><li>個股走勢連結</li><li>登入後查看個人資料</li></ul></article>
        </div>
      </section>

      <section class="section" aria-labelledby="workflow-title">
        <div class="section-heading"><p class="eyebrow">A SIMPLE FLOW</p><h2 id="workflow-title">打開網頁，就從這三步開始</h2></div>
        <div class="workflow"><article class="step"><span class="step-no">01</span><h3>先看市場</h3><p>從今日總覽與大盤觀察了解市場狀態，再決定要深入查看的方向。</p></article><article class="step"><span class="step-no">02</span><h3>找到觀察標的</h3><p>使用搜尋、選股工具、排行榜或產業地圖，整理值得持續追蹤的標的。</p></article><article class="step"><span class="step-no">03</span><h3>持續追蹤變化</h3><p>在個股頁面、自選股和通知台回看走勢與資料更新狀態。</p></article></div>
      </section>

      <section class="closing" aria-labelledby="closing-title"><div><h2 id="closing-title">想親自看看台股 BOT？</h2><p>登入後即可使用個人化頁面與投資組合工具。</p></div><a class="cta" href="/auth/choose?ui=v11-botanical-editorial">登入／註冊&nbsp; →</a></section>
      <p class="disclaimer">台股 BOT 提供市場資訊整理與投資觀察工具，不保證投資績效，也不會自動替你下單。行情更新時間與資料完整度依各資料來源及頁面標示為準。投資決策請自行評估風險。</p>
    </main>
    <footer class="footer"><span>© 台股 BOT</span><a href="/auth/choose?ui=v11-botanical-editorial">前往登入&nbsp; →</a></footer>
  </div>
</body>
</html>'''
