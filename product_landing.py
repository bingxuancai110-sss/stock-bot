"""Public, shareable product introduction for the Taiwan Stock Bot."""


def render_product_landing():
    """Return a self-contained marketing page with no user-specific data or APIs."""
    return r'''<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#f5f7f5">
  <meta name="description" content="認識台股 BOT：整合市場觀察、個股圖表、選股工具、投資組合與產業輪動的一頁式投資觀察工作台。">
  <meta property="og:type" content="website">
  <meta property="og:title" content="台股 BOT｜一頁看懂投資觀察工作台">
  <meta property="og:description" content="從市場總覽、選股、個股技術圖表到產業輪動，認識台股 BOT 的完整功能。">
  <meta property="og:url" content="https://stock-bot-6xct.onrender.com/about">
  <title>台股 BOT｜一頁看懂投資觀察工作台</title>
  <style>
    :root{color-scheme:light;--ink:#183545;--muted:#61747b;--line:#dce5e1;--paper:#f5f7f5;--white:#fff;--blue:#1c3b49;--blue2:#285c70;--sage:#dcece4;--gold:#d2ae72;--red:#bd5149;--green:#218365;--radius:24px;--shadow:0 18px 55px rgba(26,54,66,.09)}
    *{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--paper);color:var(--ink);font-family:system-ui,-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC",sans-serif;-webkit-font-smoothing:antialiased}a{color:inherit}button,a{-webkit-tap-highlight-color:transparent}a:focus-visible{outline:3px solid #5790a0;outline-offset:4px}
    .page{width:min(1160px,100% - 48px);margin:auto}.topbar{height:78px;display:flex;align-items:center;justify-content:space-between;gap:20px}.brand{display:inline-flex;align-items:center;gap:11px;text-decoration:none;font-size:17px;font-weight:850;letter-spacing:-.03em}.brand-mark{display:grid;place-items:center;width:38px;height:38px;border-radius:13px;background:var(--blue);color:#fff}.brand-mark svg{width:23px;height:23px}.top-actions{display:flex;align-items:center;gap:19px}.top-actions a{text-decoration:none;font-size:13px;font-weight:750}.top-actions .login{padding:10px 17px;border:1px solid var(--line);border-radius:99px;background:#fff}
    .hero{position:relative;isolation:isolate;display:grid;grid-template-columns:minmax(0,1.04fr) minmax(340px,.96fr);gap:36px;align-items:center;min-height:510px;padding:62px clamp(28px,6vw,76px);border-radius:34px;overflow:hidden;background:radial-gradient(circle at 82% 18%,rgba(119,169,173,.23),transparent 31%),linear-gradient(133deg,#193846,#214b59 57%,#285565);color:#fff;box-shadow:var(--shadow)}.hero:after{content:"";position:absolute;z-index:-1;inset:0;background-image:linear-gradient(rgba(255,255,255,.035) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.035) 1px,transparent 1px);background-size:38px 38px;mask-image:linear-gradient(100deg,transparent,black)}.hero-copy{max-width:560px}.eyebrow{display:inline-flex;align-items:center;gap:9px;margin:0 0 19px;color:#c8dbd9;font-size:11px;font-weight:850;letter-spacing:.15em;text-transform:uppercase}.eyebrow:before{content:"";width:23px;height:2px;background:var(--gold)}h1{max-width:650px;margin:0;font-size:clamp(38px,5vw,61px);line-height:1.16;letter-spacing:-.055em;font-weight:880}.hero-copy>p{max-width:480px;margin:20px 0 0;color:#d4e0df;font-size:16px;line-height:1.9}.hero-actions{display:flex;flex-wrap:wrap;gap:11px;margin-top:29px}.cta{display:inline-flex;min-height:50px;align-items:center;justify-content:center;gap:9px;padding:0 19px;border:1px solid transparent;border-radius:13px;text-decoration:none;font-weight:850;font-size:14px;transition:transform .16s ease,background-color .16s ease}.cta:hover{transform:translateY(-2px)}.cta-primary{background:#f4eee2;color:#263c43}.cta-secondary{border-color:rgba(255,255,255,.24);background:rgba(255,255,255,.06);color:#fff}.hero-note{margin-top:17px;color:#b9cccd;font-size:11px;line-height:1.65}
    .product-preview{position:relative;width:min(100%,430px);justify-self:end;padding:16px;border:1px solid rgba(255,255,255,.18);border-radius:25px;background:rgba(238,246,244,.12);box-shadow:0 22px 50px rgba(7,25,33,.25);backdrop-filter:blur(12px)}.preview-window{padding:17px;border-radius:18px;background:#f8faf8;color:var(--ink)}.preview-top{display:flex;justify-content:space-between;align-items:center;gap:10px;padding-bottom:14px;border-bottom:1px solid #e5ebe8}.preview-top b{font-size:14px}.preview-pill{padding:6px 9px;border-radius:99px;background:#e7f0ec;color:#587367;font-size:10px;font-weight:800}.preview-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}.preview-card{min-width:0;padding:12px;border:1px solid #e6ece9;border-radius:13px;background:#fff}.preview-card.wide{grid-column:1/-1}.preview-label{color:#71838a;font-size:10px;font-weight:750}.preview-card h3{margin:5px 0 0;font-size:14px}.preview-lines{display:flex;align-items:end;gap:5px;height:54px;margin-top:9px}.preview-lines i{flex:1;border-radius:4px 4px 1px 1px;background:linear-gradient(180deg,#72a895,#b5d1c3)}.preview-lines i:nth-child(1){height:32%}.preview-lines i:nth-child(2){height:48%}.preview-lines i:nth-child(3){height:37%}.preview-lines i:nth-child(4){height:64%}.preview-lines i:nth-child(5){height:52%}.preview-lines i:nth-child(6){height:78%}.preview-lines i:nth-child(7){height:91%;background:linear-gradient(180deg,#c96b60,#e0a096)}.preview-bars{display:grid;gap:7px;margin-top:11px}.preview-bar{display:grid;grid-template-columns:66px 1fr 32px;align-items:center;gap:6px;font-size:9px;color:#5e737c}.preview-bar i{height:6px;border-radius:99px;background:#e9efed;overflow:hidden}.preview-bar i:after{content:"";display:block;width:var(--w);height:100%;border-radius:inherit;background:#69a28d}.preview-caption{margin:10px 0 0;text-align:right;color:#d3e1df;font-size:10px}
    .trust-strip{display:grid;grid-template-columns:repeat(4,1fr);margin:22px 0 0;padding:0 5px}.trust-item{padding:7px 20px;border-right:1px solid var(--line)}.trust-item:first-child{padding-left:0}.trust-item:last-child{border:0}.trust-item b{display:block;font-size:13px}.trust-item span{display:block;margin-top:4px;color:var(--muted);font-size:11px;line-height:1.6}
    .preview-bar{grid-template-columns:48px minmax(0,1fr) 32px}.preview-bar .preview-track{display:block;height:6px;border-radius:99px;background:#e9efed;overflow:hidden}.preview-bar .preview-track i{display:block;width:var(--w);height:100%;border-radius:inherit;background:#69a28d}.preview-bar .preview-track i:after{display:none}
    .section{padding:88px 0 0}.section-heading{max-width:650px;margin-bottom:27px}.section-heading .eyebrow{margin-bottom:10px;color:#668079}.section-heading h2{margin:0;font-size:clamp(27px,3.5vw,39px);line-height:1.3;letter-spacing:-.045em}.section-heading p{margin:10px 0 0;color:var(--muted);font-size:14px;line-height:1.8}.feature-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.feature{min-width:0;padding:23px;border:1px solid var(--line);border-radius:20px;background:#fff;transition:transform .18s ease,box-shadow .18s ease}.feature:hover{transform:translateY(-3px);box-shadow:0 14px 34px rgba(26,54,66,.08)}.feature-icon{display:grid;place-items:center;width:43px;height:43px;border-radius:14px;background:#e9f2ed;color:#39745e}.feature-icon svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}.feature h3{margin:17px 0 7px;font-size:18px}.feature p{margin:0;color:var(--muted);font-size:13px;line-height:1.8}.feature ul{display:grid;gap:7px;margin:15px 0 0;padding:0;list-style:none}.feature li{display:flex;gap:8px;color:#3f5862;font-size:12px;line-height:1.55}.feature li:before{content:"✓";color:#43866c;font-weight:900}
    .workflow{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;border:1px solid var(--line);border-radius:22px;background:#fff;overflow:hidden}.step{position:relative;padding:25px}.step+.step{border-left:1px solid var(--line)}.step-no{color:#6c9a87;font-size:11px;font-weight:900;letter-spacing:.1em}.step h3{margin:10px 0 7px;font-size:16px}.step p{margin:0;color:var(--muted);font-size:12px;line-height:1.8}
    .anchor-nav{position:sticky;top:0;z-index:30;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 10px;margin:0 auto 16px;border:1px solid rgba(212,224,220,.88);border-radius:15px;background:rgba(248,250,248,.93);box-shadow:0 6px 20px rgba(25,53,63,.06);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px)}.anchor-links{display:flex;align-items:center;gap:4px;min-width:0;overflow:auto;scrollbar-width:none}.anchor-links::-webkit-scrollbar{display:none}.anchor-links a{display:inline-flex;align-items:center;min-height:38px;padding:0 12px;border-radius:9px;color:#536a72;text-decoration:none;white-space:nowrap;font-size:12px;font-weight:800}.anchor-links a:hover{background:#e9f1ed;color:#285b49}.anchor-nav .anchor-cta{display:inline-flex;flex:none;align-items:center;justify-content:center;min-height:40px;padding:0 14px;border-radius:10px;background:var(--blue);color:#fff;text-decoration:none;font-size:12px;font-weight:850}
    .profile-section{display:grid;grid-template-columns:minmax(0,.86fr) minmax(0,1.14fr);gap:24px;align-items:stretch;padding:24px;border:1px solid var(--line);border-radius:22px;background:#fff}.profile-lead{padding:7px 4px}.profile-lead .eyebrow{color:#668079}.profile-lead h2{margin:0;font-size:clamp(24px,3vw,34px);line-height:1.3;letter-spacing:-.045em}.profile-lead p{margin:12px 0 0;color:var(--muted);font-size:13px;line-height:1.85}.profile-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.profile-item{padding:14px;border-radius:13px;background:#f3f6f4}.profile-item span{display:block;color:#74847e;font-size:10px;font-weight:750}.profile-item b{display:block;margin-top:5px;font-size:13px;line-height:1.55}.feature{position:relative;overflow:hidden}.feature:before{content:"";position:absolute;inset:0 auto 0 0;width:3px;background:transparent;transition:background-color .18s ease}.feature:hover:before{background:#6f9a83}.faq-list{display:grid;gap:8px}.faq-list details{border:1px solid var(--line);border-radius:14px;background:#fff;overflow:hidden}.faq-list summary{display:flex;align-items:center;justify-content:space-between;gap:16px;min-height:56px;padding:13px 17px;cursor:pointer;list-style:none;font-size:13px;font-weight:850}.faq-list summary::-webkit-details-marker{display:none}.faq-list summary:after{content:"＋";flex:none;color:#5f8874;font-size:18px}.faq-list details[open] summary:after{content:"－"}.faq-list details p{margin:0;padding:0 17px 16px;color:var(--muted);font-size:12px;line-height:1.85}.section[id]{scroll-margin-top:82px}
    .closing{display:flex;align-items:center;justify-content:space-between;gap:24px;margin:82px 0 0;padding:34px 38px;border-radius:24px;background:#e7efeb}.closing h2{margin:0;font-size:clamp(22px,3vw,30px);letter-spacing:-.04em}.closing p{margin:7px 0 0;color:var(--muted);font-size:13px;line-height:1.7}.closing .cta{flex:none;background:var(--blue);color:#fff}.disclaimer{margin:17px 0 0;color:#74858a;font-size:10px;line-height:1.8}.footer{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:36px 0 28px;color:#74858a;font-size:11px}.footer a{font-weight:750;text-decoration:none}
    @media(max-width:850px){.page{width:min(100% - 32px,680px)}.hero{grid-template-columns:1fr;gap:32px;min-height:0;padding:44px clamp(22px,6vw,44px)}.product-preview{width:min(100%,520px);justify-self:start}.feature-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.section{padding-top:66px}.profile-section{grid-template-columns:1fr;gap:15px}}
    @media(max-width:560px){.page{width:calc(100% - 28px)}.topbar{height:66px}.brand{font-size:15px}.brand-mark{width:35px;height:35px}.top-actions{gap:10px}.top-actions>a:first-child{display:none}.top-actions .login{padding:9px 12px;font-size:12px}.hero{gap:25px;padding:34px 21px 23px;border-radius:24px}.eyebrow{font-size:9px;margin-bottom:13px}h1{font-size:clamp(35px,10vw,48px)}.hero-copy>p{margin-top:14px;font-size:14px;line-height:1.8}.hero-actions{margin-top:21px}.cta{min-height:47px;padding:0 14px;font-size:12px}.hero-note{font-size:10px}.product-preview{padding:9px;border-radius:19px}.preview-window{padding:13px}.preview-card{padding:10px}.preview-card h3{font-size:12px}.preview-lines{height:43px}.anchor-nav{gap:6px;padding:5px;margin-bottom:10px;border-radius:12px}.anchor-links{gap:0}.anchor-links a{min-height:38px;padding:0 9px;font-size:10px}.anchor-nav .anchor-cta{min-height:38px;padding:0 10px;font-size:10px}.trust-strip{grid-template-columns:repeat(2,minmax(0,1fr));gap:0;margin-top:17px;padding:0}.trust-item{padding:9px 8px;border-right:0;border-bottom:1px solid var(--line)}.trust-item:nth-child(odd){border-right:1px solid var(--line)}.trust-item:nth-last-child(-n+2){border-bottom:0}.trust-item b{font-size:11px}.trust-item span{font-size:9px}.section{padding-top:56px}.section-heading{margin-bottom:18px}.section-heading p{font-size:13px}.profile-section{padding:17px;border-radius:17px}.profile-grid{gap:6px}.profile-item{padding:11px}.profile-item b{font-size:11px}.feature-grid{grid-template-columns:1fr;gap:9px}.feature{display:grid;grid-template-columns:42px minmax(0,1fr);column-gap:12px;padding:15px;border-radius:16px}.feature-icon{grid-row:1/4;width:40px;height:40px}.feature h3{margin:0 0 3px;font-size:15px}.feature p{font-size:11px;line-height:1.65}.feature ul{grid-column:2;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px 10px;margin-top:9px}.feature li{font-size:10px}.workflow{grid-template-columns:1fr;border-radius:17px}.step{display:grid;grid-template-columns:30px 1fr;column-gap:7px;padding:15px}.step+.step{border-left:0;border-top:1px solid var(--line)}.step-no{grid-row:1/3}.step h3{margin:0 0 3px;font-size:14px}.step p{font-size:11px}.faq-list summary{min-height:51px;padding:12px;font-size:12px}.faq-list details p{padding:0 12px 13px;font-size:11px}.closing{display:block;margin-top:55px;padding:23px 19px;border-radius:19px}.closing p{font-size:12px}.closing .cta{margin-top:17px;width:100%}.disclaimer{font-size:9px}.footer{padding:27px 0 22px;font-size:10px}}
    .demo-section{display:grid;grid-template-columns:minmax(220px,.68fr) minmax(0,1.32fr);gap:28px;align-items:center;padding:25px;border:1px solid var(--line);border-radius:25px;background:#fff;box-shadow:var(--shadow)}.demo-copy{align-self:start;padding:8px 4px}.demo-copy .eyebrow{color:#668079}.demo-copy h2{margin:0;font-size:clamp(25px,3vw,36px);line-height:1.28;letter-spacing:-.04em}.demo-copy>p{color:var(--muted);font-size:13px;line-height:1.8}.demo-tabs{display:grid;gap:7px;margin-top:18px}.demo-tabs button{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:45px;padding:0 13px;border:1px solid var(--line);border-radius:11px;background:#fff;color:#536b72;text-align:left;font:inherit;font-size:12px;font-weight:820;cursor:pointer;transition:background .16s ease,border-color .16s ease,color .16s ease}.demo-tabs button:after{content:"↗";font-size:14px;color:#82948d}.demo-tabs button[aria-pressed=true]{border-color:#8db0a0;background:#eaf2ed;color:#245c48;box-shadow:inset 3px 0 0 #54856c}.demo-copy .demo-caption{margin-top:14px;padding:10px 11px;border-radius:10px;background:#f1f5f2;color:#6b7d78;font-size:10px;line-height:1.7}.demo-stage{min-width:0;padding:22px;border-radius:21px;background:radial-gradient(circle at 70% 10%,#eaf1ed,#e7eceb 56%,#dce5e2)}.demo-device{width:min(100%,480px);margin:auto;padding:8px;border:1px solid #d1dcd8;border-radius:30px;background:#f8faf9;box-shadow:0 18px 44px rgba(22,47,55,.18)}.demo-screen{min-height:510px;overflow:hidden;border:1px solid #e4eae7;border-radius:23px;background:#f4f6f4}.demo-status{display:flex;justify-content:space-between;align-items:center;height:22px;padding:0 14px;background:#fff;color:#344d56;font-size:9px;font-weight:800}.demo-app-head{display:flex;align-items:center;justify-content:space-between;padding:12px 15px;border-bottom:1px solid #e5eae7;background:#fff}.demo-app-head b{font-size:15px}.demo-app-head span{display:inline-grid;place-items:center;width:29px;height:29px;border:1px solid #dfe7e3;border-radius:50%;color:#3e6671;font-size:13px}.demo-page{padding:13px}.demo-page[hidden]{display:none!important}.demo-page-title{display:flex;align-items:end;justify-content:space-between;gap:8px;margin-bottom:11px}.demo-page-title b{font-size:13px}.demo-page-title small{color:#6b7e84;font-size:9px}.demo-quote{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 8px;padding:12px;border:1px solid #e1e8e4;border-radius:13px;background:#fff}.demo-quote small{color:#718188;font-size:9px}.demo-quote strong{grid-column:1/-1;font-size:16px;letter-spacing:.02em}.demo-quote em{align-self:center;color:#a77757;font-size:9px;font-style:normal;font-weight:750}.demo-chart-controls{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:10px 0}.demo-chart-controls>span{color:#74848a;font-size:9px}.demo-periods{display:flex;gap:4px}.demo-periods button{min-width:38px;min-height:30px;border:1px solid #dce5e1;border-radius:8px;background:#fff;color:#66797d;font-size:9px;font-weight:800;cursor:pointer}.demo-periods button[aria-pressed=true]{border-color:#87a99a;background:#e5efe9;color:#285d49}.demo-chart-wrap{padding:8px 6px 4px;border:1px solid #e0e7e3;border-radius:13px;background:#fff}.demo-chart{display:block;width:100%;height:auto;touch-action:pan-y}.demo-chart .grid{stroke:#e8eeeb;stroke-width:1}.demo-chart .support{stroke:#c49663;stroke-width:1.5;stroke-dasharray:5 4}.demo-chart .ma{fill:none;stroke:#4d7f98;stroke-width:2}.demo-chart .wick{stroke-width:1.5}.demo-chart .up{fill:#c95b52;stroke:#c95b52}.demo-chart .down{fill:#33866d;stroke:#33866d}.demo-chart .volume-up{fill:#e5b5ae}.demo-chart .volume-down{fill:#b9d8cb}.demo-chart .focus{fill:#fff;stroke:#244d61;stroke-width:2}.demo-chart text{fill:#839198;font-size:8px}.demo-chart [data-demo-point]{cursor:pointer}.demo-chart [data-demo-point]:focus-visible{outline:2px solid #3e8295;outline-offset:2px}.demo-chart-readout{display:flex;justify-content:space-between;gap:8px;margin-top:6px;color:#62777c;font-size:9px}.demo-chart-readout strong{color:#315c6c}.demo-industry-summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:9px}.demo-industry-summary div{padding:8px;border-radius:9px;background:#fff}.demo-industry-summary span{display:block;color:#728187;font-size:8px}.demo-industry-summary b{display:block;margin-top:3px;font-size:10px}.demo-rotation-chart{display:block;width:100%;height:auto;margin-top:7px;border:1px solid #e2e8e5;border-radius:12px;background:#fff}.demo-rotation-chart .zone-a{fill:#eef5f1}.demo-rotation-chart .zone-b{fill:#f7f2eb}.demo-rotation-chart .zone-c{fill:#f1f5f6}.demo-rotation-chart .axis{stroke:#c5d0cb;stroke-dasharray:4 4}.demo-rotation-chart text{fill:#738289;font-size:8px}.demo-rotation-chart [data-demo-sector]{cursor:pointer;stroke:#fff;stroke-width:2}.demo-rotation-chart [data-demo-sector]:focus{outline:2px solid #244d61}.demo-rotation-chart [data-demo-sector]:nth-of-type(1){fill:#c86256}.demo-rotation-chart [data-demo-sector]:nth-of-type(2){fill:#438b73}.demo-rotation-chart [data-demo-sector]:nth-of-type(3){fill:#6693a3}.demo-rotation-chart [data-demo-sector]:nth-of-type(4){fill:#d0a761}.demo-map-note{margin-top:8px;padding:9px 10px;border-radius:9px;background:#edf2ef;color:#59706c;font-size:9px;line-height:1.6}.demo-list{display:grid;gap:7px;margin-top:10px}.demo-list-item{display:grid;grid-template-columns:36px minmax(0,1fr) auto;align-items:center;gap:8px;padding:11px;border:1px solid #e1e8e4;border-radius:12px;background:#fff}.demo-list-index{display:grid;place-items:center;width:30px;height:30px;border-radius:9px;background:#e7f0eb;color:#55796a;font-size:10px;font-weight:900}.demo-list-item b{display:block;font-size:11px}.demo-list-item small{display:block;margin-top:3px;color:#7a888c;font-size:8px}.demo-list-item em{padding:5px 7px;border-radius:99px;background:#f2eee5;color:#8a7048;font-size:8px;font-style:normal;font-weight:800}.demo-bottom-nav{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:2px;padding:7px 5px 9px;border-top:1px solid #e0e7e3;background:rgba(255,255,255,.97)}.demo-bottom-nav span{display:grid;justify-items:center;gap:3px;padding:5px 1px;border-radius:9px;color:#75848a;font-size:8px}.demo-bottom-nav span i{font-size:13px;font-style:normal}.demo-bottom-nav span[aria-current=page]{background:#e8f0ed;color:#285d49;font-weight:850}.demo-screener-filters{display:flex;gap:5px;overflow:hidden;margin-top:8px}.demo-screener-filters span{padding:6px 8px;border:1px solid #dfe7e3;border-radius:8px;background:#fff;color:#5a7379;font-size:8px;white-space:nowrap}.demo-chart-alt{display:none}.demo-interaction-note{margin-top:7px;color:#728286;font-size:8px}
    @media(max-width:850px){.demo-section{grid-template-columns:1fr}.demo-copy{padding:2px}.demo-tabs{grid-template-columns:repeat(4,minmax(0,1fr));gap:5px}.demo-tabs button{justify-content:center;min-height:43px;padding:4px;text-align:center;font-size:10px}.demo-tabs button:after{display:none}.demo-stage{padding:16px}}
    @media(max-width:560px){.demo-section{gap:15px;padding:15px;border-radius:19px}.demo-tabs{grid-template-columns:repeat(2,minmax(0,1fr));margin-top:12px}.demo-tabs button{font-size:11px}.demo-stage{padding:8px;border-radius:16px}.demo-device{padding:5px;border-radius:24px}.demo-screen{min-height:480px;border-radius:19px}.demo-app-head{padding:10px 12px}.demo-page{padding:10px}.demo-chart-wrap{padding:6px 4px 3px}.demo-chart-readout{font-size:8px}.demo-industry-summary div{padding:7px 5px}.demo-list-item{padding:9px}}
    @media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.cta,.feature,.demo-tabs button{transition:none}}
    .demo-chart .focus{opacity:0}.demo-chart [data-selected=true] .focus{opacity:1}.demo-chart [data-selected=true] rect{stroke:#183d50;stroke-width:1.5}.demo-rotation-chart [data-demo-sector][data-selected=true]{stroke:#183d50;stroke-width:3}
    .demo-bottom-nav{grid-template-columns:repeat(6,minmax(0,1fr))}.demo-bottom-nav [data-demo-nav]{cursor:pointer}.demo-bottom-nav [data-demo-nav]:hover{background:#e8f0ed;color:#285d49}.demo-bottom-nav [data-demo-nav]:focus-visible{outline:2px solid #4d7f98;outline-offset:1px}.demo-indicator-controls{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}.demo-indicator-controls button{min-height:29px;padding:0 9px;border:1px solid #dce5e1;border-radius:8px;background:#fff;color:#61767b;font-size:8px;font-weight:800;cursor:pointer}.demo-indicator-controls button[aria-pressed=true]{border-color:#87a99a;background:#e5efe9;color:#285d49}.demo-indicator-wrap{margin-top:8px;padding:7px 8px 5px;border:1px solid #e0e7e3;border-radius:11px;background:#fff}.demo-indicator-head{display:flex;justify-content:space-between;align-items:center;color:#74848a;font-size:8px}.demo-indicator-head b{color:#526c75;font-size:9px}.demo-macd{display:block;width:100%;height:auto;margin-top:3px}.demo-macd .zero{stroke:#d6dfdb;stroke-dasharray:3 3}.demo-macd .positive{fill:#d98b82}.demo-macd .negative{fill:#79ad99}.demo-macd .dif{fill:none;stroke:#4d7f98;stroke-width:1.6}.demo-macd .dea{fill:none;stroke:#c49a5f;stroke-width:1.5}.demo-macd [data-demo-macd-point]{cursor:pointer}.demo-macd [data-demo-macd-point][data-selected=true]{stroke:#183d50;stroke-width:2}.demo-indicator-readout{margin-top:2px;color:#728286;font-size:8px}.demo-equity-chart{display:block;width:100%;height:auto}.demo-equity-chart .grid{stroke:#e8eeeb;stroke-width:1}.demo-equity-chart .line{fill:none;stroke:#4f8a75;stroke-width:2.5}.demo-equity-chart [data-demo-equity-point]{fill:#fff;stroke:#4f8a75;stroke-width:2;cursor:pointer}.demo-equity-chart [data-demo-equity-point][data-selected=true]{fill:#c96759;stroke:#fff;stroke-width:2.5}.demo-rotation-chart [data-demo-asset]{cursor:pointer;transition:stroke-width .15s ease,opacity .15s ease}.demo-rotation-chart [data-demo-asset][data-selected=true]{stroke:#183d50;stroke-width:23;opacity:.88}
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
    <nav class="anchor-nav" aria-label="頁面導覽"><div class="anchor-links"><a href="#highlights">產品定位</a><a href="#demo">內頁預覽</a><a href="#features">功能模組</a><a href="#flow">使用流程</a><a href="#faq">常見問題</a></div><a class="anchor-cta" href="/auth/choose?ui=v11-botanical-editorial">開始使用&nbsp; →</a></nav>

    <main>
      <section class="hero" aria-labelledby="hero-title">
        <div class="hero-copy">
          <p class="eyebrow">MARKET INSIGHT · STOCK TOOLS · INDUSTRY MAP</p>
          <h1 id="hero-title">從市場到個股，<br>讓每一步觀察都有脈絡。</h1>
          <p>台股 BOT 整合大盤、選股、K 線、投資組合與產業輪動，讓你在一個工作台整理市場資訊、追蹤自己的觀察。</p>
          <div class="hero-actions"><a class="cta cta-primary" href="/auth/choose?ui=v11-botanical-editorial">登入／註冊，開始看看 <span aria-hidden="true">→</span></a><a class="cta cta-secondary" href="#features">認識功能</a></div>
          <p class="hero-note">這是市場資訊與投資觀察工具，不是 ETF 或基金商品。個人資料只在登入後顯示。</p>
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

      <div class="trust-strip" aria-label="產品模組">
        <div class="trust-item"><b>市場觀察</b><span>大盤與風險概況</span></div>
        <div class="trust-item"><b>選股探索</b><span>條件、雷達與排行</span></div>
        <div class="trust-item"><b>個股追蹤</b><span>K 線與技術工具</span></div>
        <div class="trust-item"><b>產業輪動</b><span>概念族群強弱</span></div>
      </div>

      <section class="section" id="highlights" aria-labelledby="highlights-title">
        <div class="section-heading"><p class="eyebrow">PRODUCT PROFILE</p><h2 id="highlights-title">先認識它，再決定怎麼用</h2><p>像閱讀一份清楚的產品說明，快速了解台股 BOT 的定位、資料呈現方式與主要觀察模組。</p></div>
        <div class="profile-section"><div class="profile-lead"><p class="eyebrow">A MARKET TOOLKIT</p><h2>你的台股<br>投資觀察工作台</h2><p>把市場環境、個股走勢、選股名單、產業概念與個人組合串在同一個使用流程。你可以先看全局，再深入追蹤自己關注的標的。</p></div><div class="profile-grid"><div class="profile-item"><span>服務定位</span><b>市場資訊與投資觀察工具</b></div><div class="profile-item"><span>使用入口</span><b>台股 BOT 網頁與 LINE</b></div><div class="profile-item"><span>個人資訊</span><b>登入後查看自己的持股與設定</b></div><div class="profile-item"><span>行情資訊</span><b>依來源與頁面標示更新狀態</b></div><div class="profile-item"><span>交易方式</span><b>提供分析工具，不會自動下單</b></div><div class="profile-item"><span>適用方式</span><b>手機優先，也支援平板與桌面</b></div></div></div>
      </section>

      <section class="section" id="demo" aria-labelledby="demo-title">
        <div class="demo-section">
          <div class="demo-copy">
            <p class="eyebrow">INSIDE THE BOT</p>
            <h2 id="demo-title">先逛逛內頁，<br>再決定從哪裡開始。</h2>
            <p data-demo-description>看盤頁把個股走勢、K 線與常用技術資訊放在同一個畫面。點選 K 棒可以查看示意資料，切換區間會改變圖表視窗。</p>
            <div class="demo-tabs" role="group" aria-label="選擇內頁預覽"><button type="button" data-demo-tab="chart" aria-pressed="true">看盤 K 線</button><button type="button" data-demo-tab="industry" aria-pressed="false">產業地圖</button><button type="button" data-demo-tab="screener" aria-pressed="false">選股台</button><button type="button" data-demo-tab="portfolio" aria-pressed="false">投資組合</button></div>
            <p class="demo-caption">真實功能版型重繪示意；不含個人資料、即時報價或績效數據。</p>
          </div>
          <div class="demo-stage"><div class="demo-device"><div class="demo-screen">
            <div class="demo-status"><span>9:41</span><span>● 5G ▰</span></div>
            <div class="demo-app-head"><b data-demo-screen-title>看盤</b><span aria-hidden="true">♧</span></div>
            <div class="demo-page" data-demo-page="chart">
              <div class="demo-page-title"><b>個股報價與 K 線</b><small>行情日期依頁面標示</small></div>
              <div class="demo-quote"><small>個股樣例　·　代號示意</small><em>示意畫面</em><strong>行情依資料更新狀態顯示</strong></div>
              <div class="demo-chart-controls"><span>價格走勢 · 示意資料</span><div class="demo-periods" role="group" aria-label="切換圖表區間"><button type="button" data-demo-period="1M" aria-pressed="false">1M</button><button type="button" data-demo-period="3M" aria-pressed="true">3M</button><button type="button" data-demo-period="6M" aria-pressed="false">6M</button></div></div>
              <div class="demo-chart-wrap"><svg class="demo-chart" viewBox="0 0 360 208" role="img" aria-label="可互動 K 線與成交量圖示意"><g class="grid"><path d="M30 24H350M30 66H350M30 108H350M30 150H350"/></g><text x="4" y="27">高</text><text x="4" y="111">中</text><text x="4" y="153">低</text><text x="30" y="166">近期</text><text x="317" y="166">最新</text><path class="support" data-demo-layer="support" d="M30 120H350"/><polyline class="ma" data-demo-layer="ma" points="30,90 65,86 100,92 135,84 170,88 205,79 240,81 275,72 310,70 345,58"/><g data-demo-candles></g><g data-demo-volume></g></svg><div class="demo-chart-readout"><span data-demo-readout aria-live="polite">點選 K 棒查看示意資料</span><strong data-demo-range>示意區間 3M</strong></div></div>
              <div class="demo-indicator-controls" role="group" aria-label="切換圖表圖層"><button type="button" data-demo-toggle="ma" aria-pressed="true">均線</button><button type="button" data-demo-toggle="support" aria-pressed="true">支撐線</button><button type="button" data-demo-toggle="macd" aria-pressed="true">MACD</button></div>
              <div class="demo-indicator-wrap" data-demo-layer="macd"><div class="demo-indicator-head"><b>MACD（12, 26, 9）</b><span>動能示意</span></div><svg class="demo-macd" viewBox="0 0 360 72" role="img" aria-label="可互動 MACD 動能柱示意圖"><line class="zero" x1="30" y1="37" x2="350" y2="37"/><g data-demo-macd-bars></g><polyline class="dif" data-demo-macd-dif points=""/><polyline class="dea" data-demo-macd-dea points=""/></svg><div class="demo-indicator-readout" data-demo-macd-readout aria-live="polite">點選動能柱查看示意變化</div></div>
              <div class="demo-industry-summary"><div><span>圖表</span><b>K 線</b></div><div><span>趨勢</span><b>均線</b></div><div><span>量能</span><b>成交量</b></div></div>
            </div>
            <div class="demo-page" data-demo-page="industry" hidden>
              <div class="demo-page-title"><b>產業地圖 · 輪動四象限</b><small>資料日期依頁面標示</small></div>
              <svg class="demo-rotation-chart" viewBox="0 0 360 230" role="img" aria-label="可互動產業輪動四象限示意"><rect class="zone-a" x="36" y="20" width="140" height="88"/><rect class="zone-b" x="176" y="20" width="158" height="88"/><rect class="zone-c" x="36" y="108" width="140" height="92"/><rect x="176" y="108" width="158" height="92" fill="#f2f5f2"/><path class="axis" d="M176 20V200M36 108H334"/><text x="43" y="34">改善</text><text x="304" y="34">領先</text><text x="43" y="191">落後</text><text x="301" y="191">轉弱</text><text x="115" y="220">相對大盤 →</text><text x="7" y="18">動能 ↑</text><circle data-demo-sector="半導體" data-quadrant="領先" cx="250" cy="65" r="10"/><circle data-demo-sector="光電業" data-quadrant="改善" cx="134" cy="70" r="8"/><circle data-demo-sector="金融業" data-quadrant="轉弱" cx="250" cy="152" r="9"/><circle data-demo-sector="網通業" data-quadrant="落後" cx="105" cy="155" r="7"/></svg>
              <div class="demo-map-note" data-demo-sector-readout aria-live="polite">點選圖上的族群圓點，查看象限名稱。圖形位置為介面示意。</div>
              <div class="demo-industry-summary"><div><span>視覺化</span><b>族群熱力圖</b></div><div><span>強弱比較</span><b>輪動象限</b></div><div><span>族群追蹤</span><b>概念股</b></div></div>
            </div>
            <div class="demo-page" data-demo-page="screener" hidden>
              <div class="demo-page-title"><b>選股台</b><small>依條件瀏覽觀察名單</small></div><div class="demo-screener-filters"><span>個股</span><span>黑馬</span><span>雷達</span><span>篩選條件</span></div>
              <div class="demo-list"><div class="demo-list-item"><span class="demo-list-index">01</span><span><b>趨勢觀察標的</b><small>代號與行情依實際名單顯示</small></span><em>查看依據</em></div><div class="demo-list-item"><span class="demo-list-index">02</span><span><b>型態觀察標的</b><small>條件、分類與排序可調整</small></span><em>查看依據</em></div><div class="demo-list-item"><span class="demo-list-index">03</span><span><b>市場篩選結果</b><small>結果數量依資料更新而異</small></span><em>開啟個股</em></div></div>
              <div class="demo-map-note">示意標的僅展示介面結構，不代表推薦名單。</div>
            </div>
            <div class="demo-page" data-demo-page="portfolio" hidden>
              <div class="demo-page-title"><b>我的投資組合</b><small>個人頁面 · 登入後查看</small></div><div class="demo-quote"><small>資產配置與持股資料</small><em>隱私保護</em><strong>登入後顯示你的個人資訊</strong></div><div class="demo-chart-wrap"><svg class="demo-rotation-chart" viewBox="0 0 360 175" role="img" aria-label="可互動資產配置示意圖"><circle cx="112" cy="87" r="54" fill="none" stroke="#e4ebe7" stroke-width="18"/><circle data-demo-asset="股票" cx="112" cy="87" r="54" fill="none" stroke="#4f8a75" stroke-width="18" stroke-dasharray="130 210" transform="rotate(-90 112 87)"/><circle data-demo-asset="現金" cx="112" cy="87" r="54" fill="none" stroke="#c96759" stroke-width="18" stroke-dasharray="85 255" stroke-dashoffset="-132" transform="rotate(-90 112 87)"/><circle data-demo-asset="其他配置" cx="112" cy="87" r="54" fill="none" stroke="#bd9a5c" stroke-width="18" stroke-dasharray="35 305" stroke-dashoffset="-220" transform="rotate(-90 112 87)"/><text x="214" y="58">持股權重</text><text x="214" y="88">現金配置</text><text x="214" y="118">組合走勢</text><circle cx="203" cy="55" r="4" fill="#4f8a75"/><circle cx="203" cy="85" r="4" fill="#c96759"/><circle cx="203" cy="115" r="4" fill="#bd9a5c"/></svg><p class="demo-map-note" data-demo-asset-readout aria-live="polite">點選圓環色塊查看資產類型示意。</p><div class="demo-chart-controls"><span>組合走勢 · 示意資料</span><div class="demo-periods" role="group" aria-label="切換組合圖表區間"><button type="button" data-demo-portfolio-period="1M" aria-pressed="false">1M</button><button type="button" data-demo-portfolio-period="3M" aria-pressed="true">3M</button><button type="button" data-demo-portfolio-period="6M" aria-pressed="false">6M</button></div></div><div class="demo-chart-wrap"><svg class="demo-equity-chart" viewBox="0 0 360 116" role="img" aria-label="可互動投資組合走勢示意圖"><g class="grid"><path d="M30 20H350M30 48H350M30 76H350"/></g><text x="30" y="105">較早</text><text x="323" y="105">近期</text><polyline class="line" data-demo-equity-line points=""/><g data-demo-equity-points></g></svg><div class="demo-chart-readout"><span data-demo-equity-readout aria-live="polite">點選走勢資料點查看區間示意</span><strong data-demo-equity-range>示意區間 3M</strong></div></div><p class="demo-interaction-note">圖表僅示意個人化組合頁面，不含實際持倉比例。</p></div>
              <div class="demo-map-note">只有登入帳號本人能查看其持股與資產設定。</div>
            </div>
            <nav class="demo-bottom-nav" aria-label="示意底部導覽"><span><i>⌂</i>今日</span><span data-demo-nav="chart" aria-current="page"><i>⌁</i>看盤</span><span data-demo-nav="portfolio"><i>▤</i>持股</span><span data-demo-nav="screener"><i>⌕</i>選股</span><span data-demo-nav="industry"><i>▦</i>產業地圖</span><span><i>☰</i>更多</span></nav>
          </div></div></div>
        </div>
      </section>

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

      <section class="section" id="flow" aria-labelledby="workflow-title">
        <div class="section-heading"><p class="eyebrow">A SIMPLE FLOW</p><h2 id="workflow-title">打開網頁，就從這三步開始</h2></div>
        <div class="workflow"><article class="step"><span class="step-no">01</span><h3>先看市場</h3><p>從今日總覽與大盤觀察了解市場狀態，再決定要深入查看的方向。</p></article><article class="step"><span class="step-no">02</span><h3>找到觀察標的</h3><p>使用搜尋、選股工具、排行榜或產業地圖，整理值得持續追蹤的標的。</p></article><article class="step"><span class="step-no">03</span><h3>持續追蹤變化</h3><p>在個股頁面、自選股和通知台回看走勢與資料更新狀態。</p></article></div>
      </section>

      <section class="section" id="faq" aria-labelledby="faq-title">
        <div class="section-heading"><p class="eyebrow">GOOD TO KNOW</p><h2 id="faq-title">常見問題</h2></div>
        <div class="faq-list"><details><summary>台股 BOT 是主動式 ETF 或基金嗎？</summary><p>不是。台股 BOT 是市場資訊整理與投資觀察工具，不發行基金、ETF 或其他投資商品。</p></details><details><summary>行情是即時更新的嗎？</summary><p>資料來源、更新頻率會依功能頁與來源而不同，請以頁面顯示的行情日期、更新時間與資料狀態為準。</p></details><details><summary>其他人能看到我的持股嗎？</summary><p>個人持股與組合資料需要登入後查看。這個公開介紹頁不會顯示個人資料。</p></details><details><summary>台股 BOT 會幫我自動買賣嗎？</summary><p>不會。頁面提供市場觀察及分析工具，不會自動替使用者下單，投資決策與交易由使用者自行判斷。</p></details></div>
      </section>

      <section class="closing" aria-labelledby="closing-title"><div><h2 id="closing-title">想親自看看台股 BOT？</h2><p>登入後即可使用個人化頁面與投資組合工具。</p></div><a class="cta" href="/auth/choose?ui=v11-botanical-editorial">登入／註冊&nbsp; →</a></section>
      <p class="disclaimer">台股 BOT 提供市場資訊整理與投資觀察工具，不保證投資績效，也不會自動替你下單。行情更新時間與資料完整度依各資料來源及頁面標示為準。投資決策請自行評估風險。</p>
    </main>
    <footer class="footer"><span>© 台股 BOT</span><a href="/auth/choose?ui=v11-botanical-editorial">前往登入&nbsp; →</a></footer>
  </div>
  <script>
  (() => {
    const root = document.querySelector('.demo-section');
    if (!root) return;
    const pages = [...root.querySelectorAll('[data-demo-page]')];
    const tabs = [...root.querySelectorAll('[data-demo-tab]')];
    const navItems = [...root.querySelectorAll('[data-demo-nav]')];
    const descriptions = {
      chart: '看盤頁把個股走勢、K 線與常用技術資訊放在同一個畫面。點選 K 棒可以查看示意資料，切換區間會改變圖表視窗。',
      industry: '產業地圖用熱力圖和輪動四象限呈現概念族群強弱。點選圓點可查看它所在的示意象限。',
      screener: '選股台將市場觀察名單、篩選分類和個股進入點放在同一個工作區，實際名單依當前資料顯示。',
      portfolio: '持股頁整理個人組合、權重與走勢。此示意不含持股數量或帳戶資訊，實際個人內容需登入查看。'
    };
    const pageTitles = {chart:'看盤',industry:'產業地圖',screener:'選股',portfolio:'持股'};
    const description = root.querySelector('[data-demo-description]');
    const screenTitle = root.querySelector('[data-demo-screen-title]');
    function selectPage(name) {
      tabs.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.demoTab === name)));
      pages.forEach(page => { page.hidden = page.dataset.demoPage !== name; });
      navItems.forEach(item => {
        if (item.dataset.demoNav === name) item.setAttribute('aria-current','page');
        else item.removeAttribute('aria-current');
      });
      if (description) description.textContent = descriptions[name];
      if (screenTitle) screenTitle.textContent = pageTitles[name];
    }
    tabs.forEach(button => button.addEventListener('click', () => selectPage(button.dataset.demoTab)));
    navItems.forEach(item => {
      item.setAttribute('tabindex','0');
      item.setAttribute('role','button');
      item.addEventListener('click', () => selectPage(item.dataset.demoNav));
      item.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();selectPage(item.dataset.demoNav);}});
    });

    const svgNs = 'http://www.w3.org/2000/svg';
    const chart = root.querySelector('.demo-chart');
    const candleLayer = chart && chart.querySelector('[data-demo-candles]');
    const volumeLayer = chart && chart.querySelector('[data-demo-volume]');
    const movingAverage = chart && chart.querySelector('.ma');
    const macdBars = root.querySelector('[data-demo-macd-bars]');
    const macdDif = root.querySelector('[data-demo-macd-dif]');
    const macdDea = root.querySelector('[data-demo-macd-dea]');
    const macdReadout = root.querySelector('[data-demo-macd-readout]');
    const readout = root.querySelector('[data-demo-readout]');
    const rangeReadout = root.querySelector('[data-demo-range]');
    function drawDemoChart(period) {
      if (!candleLayer || !volumeLayer) return;
      const count = period === '1M' ? 12 : period === '6M' ? 28 : 20;
      const phase = period === '1M' ? .4 : period === '6M' ? 1.8 : 1.1;
      const dx = 310 / count;
      const closes = [];
      candleLayer.replaceChildren();
      volumeLayer.replaceChildren();
      for (let i = 0; i < count; i++) {
        const mid = 91 + Math.sin(i * .69 + phase) * 19 + Math.cos(i * .24 + phase) * 12 - i * .28;
        const open = Math.max(39, Math.min(141, mid + Math.sin(i * 1.47 + phase) * 8));
        const close = Math.max(39, Math.min(141, mid + Math.cos(i * 1.19 + phase) * 9));
        const high = Math.max(34, Math.min(open, close) - 7 - (i % 3) * 2);
        const low = Math.min(148, Math.max(open, close) + 7 + (i % 4) * 2);
        const x = 36 + (i + .5) * dx;
        const rising = close < open;
        const group = document.createElementNS(svgNs,'g');
        group.setAttribute('class','candle-point');
        group.setAttribute('data-demo-point',String(i + 1));
        group.setAttribute('data-demo-direction',rising?'上漲示意':'下跌示意');
        group.setAttribute('tabindex','0');
        group.setAttribute('role','button');
        group.setAttribute('aria-label',`第 ${i + 1} 根示意 K 棒`);
        const wick = document.createElementNS(svgNs,'line');
        wick.setAttribute('x1',x); wick.setAttribute('x2',x); wick.setAttribute('y1',high); wick.setAttribute('y2',low);
        wick.setAttribute('class',`wick ${rising?'up':'down'}`);
        const body = document.createElementNS(svgNs,'rect');
        body.setAttribute('x',x - Math.max(2.4,dx*.29)); body.setAttribute('y',Math.min(open,close));
        body.setAttribute('width',Math.max(4,dx*.58)); body.setAttribute('height',Math.max(3,Math.abs(close-open)));
        body.setAttribute('rx','1'); body.setAttribute('class',rising?'up':'down');
        const marker = document.createElementNS(svgNs,'circle');
        marker.setAttribute('cx',x); marker.setAttribute('cy',Math.min(open,close) - 5); marker.setAttribute('r','3'); marker.setAttribute('class','focus');
        group.append(wick,body,marker); candleLayer.appendChild(group);
        const vol = document.createElementNS(svgNs,'rect');
        const volumeHeight = 6 + (Math.abs(close-open) * .48) + ((i * 7) % 11);
        vol.setAttribute('x',x - Math.max(2.4,dx*.29)); vol.setAttribute('y',198 - volumeHeight);
        vol.setAttribute('width',Math.max(4,dx*.58)); vol.setAttribute('height',volumeHeight);
        vol.setAttribute('class',rising?'volume-up':'volume-down'); volumeLayer.appendChild(vol);
        closes.push({x,y:close});
      }
      const maPoints = closes.map((point,i) => {
        const slice = closes.slice(Math.max(0,i-3),i+1);
        const avg = slice.reduce((sum,item)=>sum+item.y,0)/slice.length;
        return `${point.x},${avg}`;
      }).join(' ');
      if (movingAverage) movingAverage.setAttribute('points',maPoints);
      if (macdBars && macdDif && macdDea) {
        macdBars.replaceChildren();
        const prices = closes.map(point => 160-point.y);
        const ema = (series,period) => {
          const alpha=2/(period+1), result=[];
          series.forEach((value,i)=>result.push(i ? result[i-1]+alpha*(value-result[i-1]) : value));
          return result;
        };
        const ema12=ema(prices,12), ema26=ema(prices,26);
        const dif=ema12.map((value,i)=>value-ema26[i]);
        const dea=ema(dif,9);
        const histogram=dif.map((value,i)=>2*(value-dea[i]));
        const barScale=Math.max(.01,...histogram.map(Math.abs));
        const lineScale=Math.max(.01,...dif.map(Math.abs),...dea.map(Math.abs));
        const difPoints=[],deaPoints=[];
        histogram.forEach((value,i)=>{
          const x=36+(i+.5)*dx;
          const height=Math.max(2,Math.abs(value)/barScale*17);
          const bar=document.createElementNS(svgNs,'rect');
          bar.setAttribute('x',x-Math.max(2.2,dx*.28));
          bar.setAttribute('y',value>=0?37-height:37);
          bar.setAttribute('width',Math.max(4,dx*.56));
          bar.setAttribute('height',height);
          bar.setAttribute('rx','1');
          bar.setAttribute('class',value>=0?'positive':'negative');
          bar.setAttribute('data-demo-macd-point',String(i+1));
          bar.setAttribute('tabindex','0');
          bar.setAttribute('role','button');
          bar.setAttribute('aria-label','第 '+(i+1)+' 根 MACD 動能柱示意');
          macdBars.appendChild(bar);
          difPoints.push(x+','+Math.max(15,Math.min(62,37-dif[i]/lineScale*19)));
          deaPoints.push(x+','+Math.max(15,Math.min(62,37-dea[i]/lineScale*19)));
        });
        macdDif.setAttribute('points',difPoints.join(' '));
        macdDea.setAttribute('points',deaPoints.join(' '));
      }
      if (rangeReadout) rangeReadout.textContent = `示意區間 ${period}`;
      if (readout) readout.textContent = '點選 K 棒查看示意資料';
    }
    function selectCandle(target) {
      if (!target || !target.matches('[data-demo-point]')) return;
      candleLayer.querySelectorAll('[data-demo-point]').forEach(point => point.removeAttribute('data-selected'));
      target.setAttribute('data-selected','true');
      if (readout) readout.textContent = `第 ${target.dataset.demoPoint} 根 K 棒 · 介面示意資料`;
    }
    if (chart) {
      chart.addEventListener('click',event => selectCandle(event.target.closest('[data-demo-point]')));
      chart.addEventListener('keydown',event => {
        if (event.key === 'Enter' || event.key === ' ') {
          const point = event.target.closest('[data-demo-point]');
          if (point) { event.preventDefault(); selectCandle(point); }
        }
      });
    }
    root.querySelectorAll('[data-demo-period]').forEach(button => button.addEventListener('click',() => {
      root.querySelectorAll('[data-demo-period]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)));
      drawDemoChart(button.dataset.demoPeriod);
    }));
    root.querySelectorAll('[data-demo-toggle]').forEach(button => button.addEventListener('click',() => {
      const enabled = button.getAttribute('aria-pressed') !== 'true';
      button.setAttribute('aria-pressed',String(enabled));
      const layer = root.querySelector('[data-demo-layer="' + button.dataset.demoToggle + '"]');
      if (layer) layer.style.display = enabled ? '' : 'none';
    }));
    if (macdBars) {
      const showMomentum = point => {
        if (!point || !point.matches('[data-demo-macd-point]')) return;
        macdBars.querySelectorAll('[data-demo-macd-point]').forEach(item=>item.removeAttribute('data-selected'));
        point.setAttribute('data-selected','true');
        if (macdReadout) macdReadout.textContent = '第 ' + point.dataset.demoMacdPoint + ' 根動能柱 · 示意數值，不代表實際報價';
      };
      macdBars.addEventListener('click',event=>showMomentum(event.target.closest('[data-demo-macd-point]')));
      macdBars.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){const point=event.target.closest('[data-demo-macd-point]');if(point){event.preventDefault();showMomentum(point);}}});
    }
    root.querySelectorAll('[data-demo-sector]').forEach(point => {
      const describe = () => {
        root.querySelectorAll('[data-demo-sector]').forEach(item=>item.removeAttribute('data-selected'));
        point.setAttribute('data-selected','true');
        const output = root.querySelector('[data-demo-sector-readout]');
        if (output) output.textContent = `${point.dataset.demoSector} · ${point.dataset.quadrant}象限。座標是視覺示意，不代表當日產業排名。`;
      };
      point.addEventListener('click',describe);
      point.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();describe();}});
      point.setAttribute('tabindex','0');
      point.setAttribute('role','button');
      point.setAttribute('aria-label',`${point.dataset.demoSector}，${point.dataset.quadrant}象限示意`);
    });
    root.querySelectorAll('[data-demo-asset]').forEach(segment => {
      const describe = () => {
        root.querySelectorAll('[data-demo-asset]').forEach(item=>item.removeAttribute('data-selected'));
        segment.setAttribute('data-selected','true');
        const output = root.querySelector('[data-demo-asset-readout]');
        if (output) output.textContent = `${segment.dataset.demoAsset}配置示意。實際比例只會在登入後依個人資料顯示。`;
      };
      segment.addEventListener('click',describe);
      segment.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();describe();}});
      segment.setAttribute('tabindex','0');
      segment.setAttribute('role','button');
      segment.setAttribute('aria-label',`${segment.dataset.demoAsset}配置示意`);
    });
    const equityLine = root.querySelector('[data-demo-equity-line]');
    const equityPoints = root.querySelector('[data-demo-equity-points]');
    const equityReadout = root.querySelector('[data-demo-equity-readout]');
    const equityRange = root.querySelector('[data-demo-equity-range]');
    function drawEquity(period) {
      if (!equityLine || !equityPoints) return;
      const count = period === '1M' ? 8 : period === '6M' ? 18 : 12;
      const values = Array.from({length:count},(_,i)=>59-Math.sin(i*.68+period.length)*13-Math.cos(i*.31)*8-i*.35);
      const points = values.map((y,i)=>({x:36+i*(302/(count-1)),y}));
      equityLine.setAttribute('points',points.map(point=>point.x+','+point.y).join(' '));
      equityPoints.replaceChildren();
      points.forEach((point,i)=>{
        const circle=document.createElementNS(svgNs,'circle');
        circle.setAttribute('cx',point.x);circle.setAttribute('cy',point.y);circle.setAttribute('r','3.5');
        circle.setAttribute('data-demo-equity-point',String(i+1));circle.setAttribute('tabindex','0');circle.setAttribute('role','button');
        circle.setAttribute('aria-label','第 ' + (i+1) + ' 個投資組合走勢示意點');
        equityPoints.appendChild(circle);
      });
      if (equityRange) equityRange.textContent='示意區間 ' + period;
      if (equityReadout) equityReadout.textContent='點選走勢資料點查看區間示意';
    }
    root.querySelectorAll('[data-demo-portfolio-period]').forEach(button=>button.addEventListener('click',()=>{
      root.querySelectorAll('[data-demo-portfolio-period]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)));
      drawEquity(button.dataset.demoPortfolioPeriod);
    }));
    if (equityPoints) {
      const showEquityPoint = point => {
        if (!point || !point.matches('[data-demo-equity-point]')) return;
        equityPoints.querySelectorAll('[data-demo-equity-point]').forEach(item=>item.removeAttribute('data-selected'));
        point.setAttribute('data-selected','true');
        if (equityReadout) equityReadout.textContent='第 ' + point.dataset.demoEquityPoint + ' 個走勢位置 · 僅為介面示意';
      };
      equityPoints.addEventListener('click',event=>showEquityPoint(event.target.closest('[data-demo-equity-point]')));
      equityPoints.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){const point=event.target.closest('[data-demo-equity-point]');if(point){event.preventDefault();showEquityPoint(point);}}});
    }
    drawDemoChart('3M');
    drawEquity('3M');
  })();
  </script>
</body>
</html>'''
