"""全站頁面外框共用的樣式（render_page 使用）。"""


# ============================================================
# 網頁版：版型與頁面
# 設計沿用「紙本月報」風格：冷灰紙底、黃銅結構色，
# 紅綠「只」用於漲跌，不用在按鈕或標籤，避免語意混淆。
# ============================================================
BASE_CSS = """
/* 視覺方向：明亮霧藍資料工作台；深墨文字、台股紅漲綠跌、低裝飾高可讀性。 */
:root{
  /* iOS 分組列表的配色：灰底、白卡、細分隔線。
     --paper 是頁面底色，--card 是卡片本身；原本兩者都偏白，
     卡片浮不出來，所以底色壓深、卡片維持純白。
     漲跌色沿用既有的紅綠——那兩個顏色代表的是意義，
     換掉會讓看慣的人一時反應不過來，不屬於「換風格」的範圍。 */
  --paper:#F5F7FA; --paper-2:#E9EEF4; --card:#FFFFFF;
  --ink:#10243E; --ink-soft:#52657A; --ink-faint:#8997A8;
  --rule:#D9E1EA; --sep:#E7ECF1;
  --up:#D93025; --down:#0B8F55; --brass:#1769B0; --brass-2:#5A9BD0;
  --hero:#10243E; --hero-soft:#183A5D; --gold:#C79A45;
  --radius:12px;
}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--paper);color:var(--ink);line-height:1.55;
  font-family:"Noto Sans TC","PingFang TC","Microsoft JhengHei",system-ui,sans-serif;
  -webkit-font-smoothing:antialiased}
/* B 美術第一階段：只升級共用視覺，不改資料／計算／操作日報。 */
.card{background:var(--card);border:1px solid var(--rule);border-radius:14px;box-shadow:0 4px 16px rgba(32,58,84,.06)}
.section-head{border-left:4px solid var(--brass);padding-left:11px}
.section-head h2{color:#173A5E;font-weight:750;letter-spacing:.01em}
.tabs a{background:#E7EEF5;color:#35536F;border:1px solid transparent;border-radius:9px;padding:8px 14px;font-weight:600;transition:.2s cubic-bezier(.22,.8,.26,1)}
.tabs a.on{background:#1769B0;color:#fff;border-color:#1769B0;box-shadow:0 3px 9px rgba(23,105,176,.20)}
button{border-radius:9px;background:#173A5E;box-shadow:0 2px 6px rgba(23,58,94,.12)}
@media(hover:hover) and (pointer:fine){button:hover{background:#0F2E4D}}
input,select{border-radius:8px;border-color:#CFDCE8;background:#FBFDFF}
input:focus,select:focus{outline:2px solid rgba(23,105,176,.25);border-color:#1769B0}
.callout{border-left:4px solid var(--brass);background:#F7FAFD;border-radius:10px}
  .wrap{max-width:720px;margin:0 auto;padding:0 16px 80px}
  /* Google 帳號入口：放在每頁共用頁首右上角，LINE 直連頁也會出現。 */
  .app-header{position:relative;padding-right:58px}
  .app-account-link{position:absolute;right:0;top:2px;min-height:44px;display:flex;align-items:center;justify-content:center;gap:7px;padding:0 11px;border:1px solid #D5E2ED;border-radius:24px;background:#fff;box-shadow:0 3px 10px rgba(30,65,92,.10);text-decoration:none;color:#315E82;font-size:11px;font-weight:800;white-space:nowrap}
  .app-account-link svg{width:24px;height:24px;display:block;flex:none}
  .app-account-link:after{content:"Google 登入／註冊";display:inline-block}
  .app-account-link.is-bind:after{content:"綁定 Google"}
  .app-account-link.is-account:after{content:none!important}
  .app-account-link.is-account{gap:7px;padding:0 12px;color:#315E82}
  .app-account-settings-icon{font-size:17px;line-height:1;color:#315E82}
  .app-account-settings-label{display:inline-block;font-size:11px;font-weight:900;color:#315E82;white-space:nowrap}
  .app-account-link:focus-visible{outline:3px solid rgba(23,105,176,.28);outline-offset:2px}
  @media(max-width:420px){.app-header{padding-right:12px}.app-account-link{top:-1px;min-height:36px;padding:0 8px;gap:5px;font-size:10px}.app-account-link svg{width:21px;height:21px}.app-account-settings-label{font-size:10px}}
  /* iOS 分組列表：卡片是白的、圓角較大、不用外框——
     灰底本身就把卡片分出來了，再加邊框會顯得雜。
     這幾條放在共用樣式，讓所有頁面的卡片一次改變外觀。 */
  .position-journal,.position-history,.chips-section,.callout,
  .rank-champion,.rank-honour,.rank-mine,.exright-card,
  .portfolio-chart-card,.daily-card,.contribution-card{
    border-radius:var(--radius);background:var(--card);border:0;
    box-shadow:0 1px 2px rgba(0,0,0,.04)}
  .position-journal-head,.position-history-head{border-bottom:1px solid var(--sep)}
  /* 籌碼分布的橫條圖。原本只寫在選股工作台的樣式表裡，
     持股頁沒有那段 CSS，長條就整個不見、變成一行行純文字。
     移到共用樣式，兩邊才會長一樣。 */
  /* 損益走勢下方的買進紀錄：一列一筆、三欄對齊。
     先前用全形空白串成一行，換行會斷在「@1,709.00 08/17」這種位置，
     分批買六七次就完全看不出斷點。 */
  .lotmarks{margin-top:6px;border-top:1px solid var(--sep);padding-top:5px}
  .lotmark{display:grid;grid-template-columns:54px 1fr 84px;gap:8px;
    padding:3px 0;font-size:11px;color:var(--ink-soft)}
  .lotmark-date{color:var(--ink-faint);font-variant-numeric:tabular-nums}
  .lotmark-sh{font-variant-numeric:tabular-nums}
  .lotmark-px{text-align:right;font-variant-numeric:tabular-nums;color:var(--ink)}
  .chip-note{margin-top:11px;color:var(--ink-faint);font-size:10.5px;line-height:1.6}
  .chip-how{margin-top:8px}
  .chip-how>summary{display:flex!important;align-items:center;justify-content:space-between;cursor:pointer;color:var(--ink-soft);font-size:11.5px}
  .chipdist-body{padding:4px 0 8px}
  .realized-collapse{margin:22px 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
  .realized-collapse>summary{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:15px 0;cursor:pointer;list-style:none;font-weight:700;color:var(--ink)}
  .realized-collapse>summary::-webkit-details-marker{display:none}
  .realized-collapse>summary::before{content:'＋';display:inline-block;width:22px;color:var(--brass);font-size:18px}
  .realized-collapse[open]>summary::before{content:'−'}
  .realized-collapse>summary small{margin-left:auto;color:var(--ink-faint);font-size:12px;font-weight:400}
  .realized-body{padding:2px 0 14px}
  .position-journal{margin:22px 0;border:1px solid #E5E5EA;border-radius:12px;background:#FFFFFF;overflow:hidden}
  .position-history{margin:22px 0;border:1px solid #E5E5EA;border-radius:12px;background:#FFFFFF;overflow:hidden}
  .position-journal-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:15px 15px 11px;border-bottom:1px solid #E5E5EA}
  .position-history-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:15px 15px 11px;border-bottom:1px solid #E5E5EA}.position-history-head h2{margin:0;font-size:18px}.position-history-head small{color:var(--ink-faint);font-size:11.5px;line-height:1.5;text-align:right}
  .position-journal-head h2{margin:0;font-size:18px}
  .position-journal-head small{color:var(--ink-faint);font-size:11.5px;line-height:1.5;text-align:right}
  .position-journal-title-actions{display:flex;align-items:center;gap:9px;min-width:0}.position-journal-export{display:inline-flex;align-items:center;padding:5px 8px;border:1px solid #B8CBDC;border-radius:6px;background:#F7FBFF;color:#345673;font-size:11px;font-weight:800;line-height:1;text-decoration:none;white-space:nowrap}.position-journal-export:hover{border-color:#527A9B;background:#EEF5FB}
  .position-journal-note{padding:9px 15px;background:#F9F9FB;color:var(--ink-soft);font-size:11.5px;line-height:1.6}
  .position-journal-day{padding:10px 15px 4px;color:var(--brass);font-size:12px;font-weight:700;letter-spacing:.04em}.journal-cancelled{margin:2px 15px 10px;padding:8px 11px;background:#F5F5F2;border-radius:7px;color:var(--ink-faint);font-size:11.5px;line-height:1.6}.journal-cancelled>summary{cursor:pointer;list-style:none}.journal-cancel-row{margin-top:5px;color:var(--ink-soft)}.journal-cancel-note{margin-top:6px;font-size:10.5px}
  .position-journal-details{grid-column:1 / -1;margin:8px 0 0;width:100%;min-width:0}.position-journal-details>summary{cursor:pointer;list-style:none;color:#48657E;font-size:10.5px;font-weight:700}.position-journal-details>summary::-webkit-details-marker{display:none}.position-journal-details>summary span{margin-left:4px;color:#91A0AF}.position-journal-detail-body{margin-top:6px;padding:7px 9px;background:#F8FAFC;border:1px solid #E7EDF3;border-radius:8px;width:100%;box-sizing:border-box}.position-journal-detail-row{display:grid;grid-template-columns:52px 72px 100px minmax(0,1fr);gap:8px;align-items:center;padding:7px 0;border-top:1px solid #E8EDF2;color:var(--ink-faint);font-size:10px;line-height:1.35}.position-journal-detail-row:first-child{border-top:0}.position-journal-detail-row b{font-size:10.5px;text-align:right}.position-journal-detail-row span:last-child{text-align:right;overflow-wrap:anywhere}
  .position-journal-table-head{display:grid;grid-template-columns:minmax(0,1.25fr) .72fr minmax(0,1fr) minmax(0,1fr) minmax(0,1.05fr);gap:9px;align-items:end;padding:9px 15px 7px;background:#F9F9FB;color:var(--ink-soft);font-size:11px;font-weight:700;line-height:1.25;border-bottom:1px solid #E5E5EA}
  .position-journal-table-head span:not(:first-child){text-align:right}
  .position-journal-row{display:grid;grid-template-columns:minmax(0,1.25fr) .72fr minmax(0,1fr) minmax(0,1fr) minmax(0,1.05fr);gap:9px;align-items:center;padding:12px 15px;border-top:1px solid #E5E5EA}
  .position-journal-name,.position-journal-status{min-width:0}
  .position-journal-name b{display:block;font-size:15px;overflow-wrap:anywhere}
  .position-journal-name small{display:block;color:var(--ink-soft);font-size:11px;margin-top:2px;overflow-wrap:anywhere}
  .position-journal-status{text-align:right}
  .position-journal-cell{min-width:0;color:var(--ink-soft);font-size:11px;line-height:1.45;text-align:right}
  .position-journal-cell b{display:block;color:var(--ink);font-size:14px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
  .position-journal-cell small{display:block;color:var(--ink-faint);font-size:10.5px;overflow-wrap:anywhere}
  .position-journal-pnl{margin-top:2px;font-weight:700}
  .position-journal-badge{display:inline-block;padding:3px 7px;border-radius:999px;font-size:11px;font-weight:700;line-height:1.25}
  .position-journal-badge.new{background:#F6F0D7;color:#927A12}
  .position-journal-badge.add{background:#FCE9E6;color:var(--up)}
  .position-journal-badge.reduce{background:#E8F2EA;color:var(--down)}
  .position-journal-badge.delete{background:#EDF0F3;color:#667085}
  .position-journal-category{display:flex;align-items:center;gap:7px;padding:10px 15px 6px;background:#F9F9FB;color:var(--ink-soft);border-top:1px solid #E5E5EA;font-size:12px;letter-spacing:.04em}
  .position-journal-category:first-of-type{border-top:0}.position-journal-category b{font-size:12px}.position-journal-category small{color:var(--ink-faint);font-size:10.5px}
  .position-journal-category.new b{color:#927A12}.position-journal-category.add b{color:var(--up)}.position-journal-category.reduce b{color:var(--down)}.position-journal-category.delete b{color:#667085}
  .position-history-note{padding:9px 15px;background:#F9F9FB;color:var(--ink-soft);font-size:11.5px;line-height:1.6}.position-history-summary-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;padding:11px 15px;border-bottom:1px solid #E5E5EA}.position-history-summary{min-width:0;padding:9px;border-radius:8px;background:#F6F4EE}.position-history-summary b,.position-history-summary strong,.position-history-summary small{display:block}.position-history-summary b{font-size:11px}.position-history-summary strong{margin-top:3px;color:var(--ink);font-size:20px;font-variant-numeric:tabular-nums}.position-history-summary small{margin-top:3px;color:var(--ink-faint);font-size:10px;line-height:1.4}.position-history-summary.new b{color:#927A12}.position-history-summary.add b{color:var(--up)}.position-history-summary.reduce b{color:var(--down)}.position-history-summary.delete b{color:#667085}.position-history-table-head,.position-history-row{display:grid;grid-template-columns:.74fr minmax(0,1.3fr) .68fr minmax(0,.95fr) minmax(0,1.05fr);gap:9px;align-items:center;padding:9px 15px}.position-history-table-head{background:#F9F9FB;color:var(--ink-soft);font-size:11px;font-weight:700;line-height:1.25}.position-history-table-head span:not(:nth-child(2)){text-align:right}.position-history-row{border-top:1px solid #E5E5EA}.stock-group{border-top:1px solid #E5E5EA;padding:12px 15px 6px}.stock-group-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;margin-bottom:6px;flex-wrap:wrap}.stock-group-head b{font-size:17px;color:var(--ink)}.stock-group-head .code{margin-left:7px;color:var(--ink-faint);font-size:12px}.stock-group-net{font-size:13px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}.stock-log-row{display:grid;grid-template-columns:52px 40px 54px 84px 96px 78px minmax(0,1fr);gap:8px;align-items:center;padding:7px 0 7px 12px;border-left:2px solid #EFEDE6}.stock-log-date{color:var(--ink-soft);font-size:12.5px;font-variant-numeric:tabular-nums}.stock-log-week,.stock-log-note{color:var(--ink-faint);font-size:11.5px}.stock-log-delta{font-size:14px;font-weight:700;font-variant-numeric:tabular-nums;text-align:right}.stock-log-shares{color:var(--ink-faint);font-size:11.5px;font-variant-numeric:tabular-nums}.stock-log-price{color:var(--ink-soft);font-size:12.5px;font-variant-numeric:tabular-nums;text-align:right}.position-history-date{color:var(--ink-soft);font-size:11px;font-variant-numeric:tabular-nums}.position-history-row .position-journal-cell:last-child{text-align:right}
  .position-journal-foot{padding:10px 15px 13px;color:var(--ink-faint);font-size:10.5px;line-height:1.55}
  .position-journal-empty{padding:14px 15px;color:var(--ink-soft);font-size:12.5px}
  .position-journal-no-trade .position-journal-head{background:#FAFBFC}
  .position-journal-no-trade .position-journal-head small{color:var(--ink-soft);font-weight:600}
  .home-journal-history{border-top:1px solid #E5E5EA;background:#FAFBFC}
  .home-journal-history>summary{cursor:pointer;list-style:none;padding:11px 15px;color:#48657E;font-size:12px;font-weight:700}
  .home-journal-history>summary::-webkit-details-marker{display:none}
  .home-journal-history>summary span{float:right;color:#91A0AF}
  .home-journal-history .position-journal{margin:0!important;border:0!important;border-radius:0!important;box-shadow:none!important}
  .home-journal-history-empty{padding:11px 15px;border-top:1px solid #E5E5EA;color:var(--ink-faint);font-size:11.5px}
  @media(max-width:640px){
    .position-journal-head{padding:13px 12px 10px}
    .position-journal-head h2{font-size:17px}
    .position-journal-head small{text-align:right;font-size:10.5px}
    .position-history-head{padding:13px 12px 10px}.position-history-head h2{font-size:17px}.position-history-head small{font-size:10.5px}.position-history-note{padding:9px 12px;font-size:10.5px}.position-history-summary-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;padding:9px 8px}.position-history-summary{padding:8px}.position-history-summary strong{font-size:14px}.position-history-summary small{font-size:9px}.position-history-table-head,.position-history-row{grid-template-columns:.7fr minmax(0,1.12fr) .58fr minmax(0,.85fr) minmax(0,.85fr);gap:5px;padding:8px}.position-history-table-head{font-size:9px}.position-history-row{padding:9px 8px}.position-history-date{font-size:9px}.stock-group{padding:11px 10px 4px}.stock-group-head b{font-size:15.5px}.stock-group-net{font-size:12px}.stock-log-row{grid-template-columns:46px 46px 74px minmax(0,1fr);gap:6px;row-gap:2px;padding:7px 0 7px 9px}.stock-log-week{display:none}.stock-log-shares{grid-column:2/4;font-size:10.5px}.stock-log-price{grid-column:4;text-align:right;font-size:11.5px}.stock-log-note{grid-column:1/5;font-size:10.5px}
    .position-journal-title-actions{gap:6px}.position-journal-export{padding:5px 7px;font-size:10px}
    .position-journal-table-head{grid-template-columns:minmax(0,1.25fr) .72fr minmax(0,1fr) minmax(0,1fr) minmax(0,1.05fr);gap:5px;padding:8px 8px 6px;font-size:9.5px}
    .position-journal-row{grid-template-columns:minmax(0,1.25fr) .72fr minmax(0,1fr) minmax(0,1fr) minmax(0,1.05fr);gap:6px 5px;padding:10px 8px}
    .position-journal-details{grid-column:1 / -1}
    .position-journal-name b{font-size:13px}
    .position-journal-name small{font-size:9.5px}
    .position-journal-cell{font-size:9.5px}
    .position-journal-cell b{font-size:12px}
    .position-journal-cell small{font-size:9px}
    .position-journal-status{font-size:9px}
    .position-journal-badge{padding:3px 5px;font-size:9.5px}
    .position-journal-category{padding:9px 8px 5px;font-size:11px}.position-journal-category b{font-size:11px}.position-journal-category small{font-size:9.5px}
    .position-journal-details{grid-column:1 / -1;margin-top:7px}.position-journal-details>summary{font-size:10.5px;padding:3px 0}.position-journal-detail-row{grid-template-columns:44px 58px 82px minmax(0,1fr);gap:5px;font-size:9px;padding:6px 0}.position-journal-detail-row b{font-size:9.5px}.position-journal-detail-body{padding:5px 7px}
    .position-journal-note,.position-journal-day,.position-journal-foot{padding-left:8px;padding-right:8px}
  }

/* v14 Premium investment workbench: unified visual system */
:root{--shadow-soft:0 8px 24px rgba(16,36,62,.055);--shadow-card:0 2px 10px rgba(16,36,62,.045)}
.card{box-shadow:var(--shadow-card);border-color:#E1E7EE}
.wrap{padding-bottom:88px}
header{padding:26px 0 16px}
header h1{font-weight:760;letter-spacing:-.02em}
nav{border-color:#DCE4EC;gap:6px;padding:8px 0;margin-bottom:14px}
nav a{padding:8px 10px;border-radius:8px;transition:background .2s cubic-bezier(.22,.8,.26,1),color .2s cubic-bezier(.22,.8,.26,1)}
nav a.on{background:#E8F0F8;color:#145B91;border-bottom:0;padding-bottom:8px}
.tabs{gap:7px!important}
.tabs a{box-shadow:none!important}
button{font-weight:700}
section,.daily-card,.contribution-card,.portfolio-chart-card{scroll-margin-top:12px}
.num{letter-spacing:-.02em}

  font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace}
.up{color:var(--up)} .down{color:var(--down)} .flat{color:var(--ink-faint)}
header{padding:30px 0 20px}
.eyebrow{font-size:11px;letter-spacing:.2em;color:var(--brass);
  text-transform:uppercase;margin-bottom:8px}
h1{font-size:27px;letter-spacing:.02em;font-weight:700;line-height:1.25}
.dateline{margin-top:6px;font-size:12.5px;color:var(--ink-faint)}
nav{display:flex;gap:16px;padding:14px 0;border-top:1px solid var(--rule);
  border-bottom:1px solid var(--rule);font-size:13.5px;margin-bottom:8px;
  flex-wrap:wrap}
nav a{color:var(--ink-soft);text-decoration:none}
nav a.on{color:var(--ink);font-weight:500;border-bottom:2px solid var(--brass);
  padding-bottom:2px}
.page-back{margin:-12px 0 10px}
.page-back a{display:inline-flex;align-items:center;gap:4px;color:var(--brass);
  text-decoration:none;font-size:13px;font-weight:600;padding:5px 0}
.page-back a::first-letter{font-size:20px;line-height:1}
.page-back a:hover{text-decoration:underline}
h2{font-size:16px;font-weight:600;letter-spacing:.02em}
.section-head{display:flex;align-items:baseline;justify-content:space-between;
  margin:30px 0 10px}
.section-note{font-size:12px;color:var(--ink-faint)}
.chips-meta{margin:16px 0 12px;padding:11px 13px;border-left:3px solid var(--brass);background:#F9F9FB;color:var(--ink-soft);font-size:12px;line-height:1.65}
.chips-section{background:#FFF;border:1px solid #E5E5EA;border-radius:14px;padding:16px 15px;margin:14px 0;box-shadow:0 3px 14px rgba(35,39,35,.045)}
.chips-section h2{font-size:17px;color:var(--ink);margin-bottom:4px}
.chips-section>p{color:var(--ink-soft);font-size:12px;line-height:1.65;margin-bottom:8px}
.chips-row{display:flex;justify-content:space-between;align-items:center;gap:12px;border-top:1px solid #EFEFF4;padding:11px 0}
 .wb-chip-card{margin:8px 0 12px;padding:0 0 10px;border:1px solid #dfe7ee;border-radius:14px;background:#fff;overflow:hidden}.wb-chip-card .wb-chip-row{width:100%;border:0!important;border-radius:0!important}.wb-chip-chart-wrap{border:1px solid #dfe7ee;border-radius:12px;background:#fff;padding:7px 6px 3px;overflow:hidden}.wb-chip-chart-tabs{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:2px 0 9px}.wb-chip-chart-tab{border:1px solid #d7e1ea;background:#f6f9fb;color:#49647b;border-radius:9px;padding:9px 3px;font-size:10px;font-weight:800;cursor:pointer}.wb-chip-chart-tab.active{background:#31577c;color:#fff;border-color:#31577c}.wb-chip-vsvg{display:block;width:100%;height:auto;min-height:245px}.wb-chip-vsvg .grid{stroke:#e7edf2;stroke-width:1;stroke-dasharray:3 4}.wb-chip-vsvg .zero{stroke:#8799aa;stroke-width:2}.wb-chip-vsvg .tick{fill:#80909e;font-size:10px}.wb-chip-vsvg rect.buy{fill:#d65a54}.wb-chip-vsvg rect.sell{fill:#4d9b72}.wb-chip-vsvg rect.flat{fill:#b8c4ce}.wb-chip-vsvg .value{font-size:9px;font-weight:800}.wb-chip-vsvg .value.buy{fill:#d04d47}.wb-chip-vsvg .value.sell{fill:#378b63}.wb-chip-vsvg .date{fill:#7d8e9d;font-size:9px}.wb-chip-vchart-head{display:flex;justify-content:space-between;align-items:flex-end;gap:8px;padding:5px 8px 2px}.wb-chip-vchart-head b{display:block;color:#294d6c;font-size:12px}.wb-chip-vchart-head small{display:block;color:#7a8b99;font-size:9px;margin-top:3px}.wb-chip-vchart-head>strong{font-size:12px;white-space:nowrap}.wb-chip-vchart{padding:0 2px}.wb-chip-vchart-summary{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;padding:6px 5px 7px}.wb-chip-vchart-summary span{padding:6px;border:1px solid #e0e7ed;border-radius:8px;background:#f8fafc;color:#7b8b99;font-size:8px}.wb-chip-vchart-summary b{display:block;margin-top:2px;color:#405a70;font-size:10px}.wb-chip-chart-note{font-size:8.5px;line-height:1.5;color:#7a8b99;padding:0 6px 4px}.wb-chip-vsvg .buy-text{fill:#d04d47}.wb-chip-vsvg .sell-text{fill:#378b63}@media(max-width:620px){.wb-chip-chart-tabs{gap:4px}.wb-chip-chart-tab{padding:8px 2px;font-size:9px}.wb-chip-vsvg{min-height:230px}.wb-chip-vchart-summary{gap:3px}.wb-chip-vchart-summary span{padding:5px;font-size:7.5px}.wb-chip-vchart-summary b{font-size:9px}}
.wb-chip-chart{padding:0 12px 12px;border-top:1px solid #edf1f4}.wb-chip-chart-btn{width:100%;margin-top:9px;padding:10px 12px;border:1px solid #cbd9e4;border-radius:10px;background:#f7fbfe;color:#315b82;font-weight:800;text-align:left;cursor:pointer}.wb-chip-chart-host{margin-top:9px;padding:10px;border-radius:10px;background:#f8fafc}.wb-chip-chart-title{display:flex;justify-content:space-between;gap:8px;align-items:baseline;margin-bottom:8px}.wb-chip-chart-title b{font-size:12px;color:#294e6b}.wb-chip-chart-title small{font-size:9px;color:#7a8b99}.wb-chip-day{padding:7px 0;border-top:1px solid #e7edf2}.wb-chip-day>small{display:block;color:#718394;font-size:9px;margin-bottom:4px}.wb-chip-bar-row{display:grid;grid-template-columns:34px 1fr 62px;gap:6px;align-items:center;margin:4px 0}.wb-chip-bar-row>span{font-size:9px;color:#6f8090}.wb-chip-bar-track{height:7px;border-radius:99px;background:#e9eef2;overflow:hidden}.wb-chip-bar-track i{display:block;height:100%;border-radius:99px}.wb-chip-bar-track i.foreign{background:#4f78a6}.wb-chip-bar-track i.trust{background:#7e9ab2}.wb-chip-bar-track i.dealer{background:#a65a5a}.wb-chip-bar-row b{font-size:9px;text-align:right}.wb-chip-bar-row b.up{color:#c64a40}.wb-chip-bar-row b.down{color:#2f8a68}.wb-chip-chart-note,.wb-chip-chart-empty{font-size:9px;line-height:1.5;color:#7a8b99;margin-top:7px}.wb-d-revenue-chart svg{height:285px!important}@media(max-width:620px){.wb-chip-chart-title{display:block}.wb-chip-chart-title small{display:block;margin-top:2px}.wb-chip-bar-row{grid-template-columns:32px 1fr 58px}}
.chips-row>div{min-width:0}.chips-row b{display:block;font-size:14px;overflow-wrap:anywhere}.chips-row small{display:block;color:var(--ink-soft);font-size:11px;margin-top:2px;line-height:1.5}.chips-row strong{font-size:15px;white-space:nowrap;color:var(--ink)}.chips-row-rich{align-items:flex-start}.chips-row-rich>div{flex:1}.chips-inline-chart{margin-top:8px;border:1px solid #dfe7ee;border-radius:10px;background:#f8fbfd;overflow:hidden}.chips-inline-chart summary{cursor:pointer;padding:7px 9px;color:#3f6689;font-size:11px;font-weight:800;list-style:none}.chips-inline-chart summary::-webkit-details-marker{display:none}.chips-inline-chart-body{padding:6px 8px 9px;color:#778895;font-size:12px;line-height:1.5}.chips-chart-wrap{border:1px solid #dfe7ee;border-radius:10px;background:#fff;padding:6px 6px 2px;overflow:hidden}.chips-chart-tabs{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;margin:4px 0 10px}.chips-chart-tab{border:1px solid #d7e1ea;background:#f6f9fb;color:#49647b;border-radius:10px;padding:9px 5px;font-size:11px;font-weight:800;cursor:pointer}.chips-chart-tab.active{background:#31577c;color:#fff;border-color:#31577c}.chips-chart-view{border:1px solid #dfe7ee;border-radius:12px;background:#fff;overflow:hidden}.chips-vchart-head{display:flex;justify-content:space-between;align-items:flex-end;gap:10px;padding:11px 12px 5px}.chips-vchart-head b{display:block;color:#294d6c;font-size:14px}.chips-vchart-head small{display:block;color:#7a8b99;font-size:10px;margin-top:4px}.chips-vchart-head>strong{font-size:14px;white-space:nowrap}.chips-vchart{padding:3px 5px 0}.chips-vsvg{display:block;width:100%;height:auto;min-height:265px}.chips-vsvg .grid{stroke:#e7edf2;stroke-width:1;stroke-dasharray:3 4}.chips-vsvg .zero{stroke:#8799aa;stroke-width:2}.chips-vsvg .tick{fill:#80909e;font-size:11px}.chips-vsvg .axis-title{fill:#d95750;font-size:11px;font-weight:800}.chips-vsvg .axis-title.sell{fill:#3d996d}.chips-vsvg rect.buy{fill:#d65a54}.chips-vsvg rect.sell{fill:#4d9b72}.chips-vsvg rect.flat{fill:#b8c4ce}.chips-vsvg .value{font-size:10px;font-weight:800}.chips-vsvg .value.buy{fill:#d04d47}.chips-vsvg .value.sell{fill:#378b63}.chips-vsvg .date{fill:#7d8e9d;font-size:9px}.chips-vchart-summary{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;padding:7px 9px 10px}.chips-vchart-summary span{padding:7px 8px;border:1px solid #e0e7ed;border-radius:8px;background:#f8fafc;color:#7b8b99;font-size:9px}.chips-vchart-summary b{display:block;margin-top:2px;color:#405a70;font-size:11px}.buy-text{color:#d04d47!important}.sell-text{color:#378b63!important}@media(max-width:620px){.chips-chart-tabs{gap:5px}.chips-chart-tab{padding:9px 3px;font-size:10px}.chips-vsvg{min-height:245px}.chips-vchart-head{padding:10px 9px 4px}.chips-vchart-head b{font-size:12px}.chips-vchart-head small{font-size:9px}.chips-vchart-head>strong{font-size:12px}.chips-vchart-summary{gap:4px;padding:6px}.chips-vchart-summary span{padding:6px 5px;font-size:8px}.chips-vchart-summary b{font-size:10px}}.chips-chart-wrap svg{display:block;width:100%;height:190px}.chips-chart-legend{display:flex;gap:8px 13px;flex-wrap:wrap;align-items:center;margin-top:5px;font-size:9.5px;color:#718394}.chips-chart-legend span{display:inline-flex;align-items:center;gap:4px}.chips-chart-legend i{width:7px;height:7px;border-radius:50%;display:inline-block}.chips-chart-legend i.pos{background:#4f78a6}.chips-chart-legend i.neg{background:#a65a5a}.chips-chart-legend b{color:#405a70}.chips-chart-note,.chips-chart-empty{margin-top:5px;color:#7a8b99;font-size:12px;line-height:1.55}.wb-d-revenue-chart,.wb-d-inst-chart{background:linear-gradient(180deg,#fbfdff,#f7fafc)}.wb-d-revenue-chart svg,.wb-d-inst-chart svg{display:block;width:100%;height:285px}.wb-d-chart-summary{display:flex;align-items:center;gap:9px;margin-top:8px;padding:9px 10px;border:1px solid #dce6ee;border-radius:9px;background:#f7fbfe}.wb-d-chart-summary b{color:#274f70;font-size:12px;white-space:nowrap}.wb-d-revenue-latest{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.wb-d-revenue-latest>div{padding:8px 9px;border:1px solid #dce6ee;border-radius:9px;background:#fff}.wb-d-revenue-latest small{display:block;color:#718394;font-size:9px}.wb-d-revenue-latest b{display:block;margin-top:3px;color:#274f70;font-size:14px}.wb-d-chart-summary span{color:#718394;font-size:12px;line-height:1.5}.wb-d-why-summary{display:flex;gap:12px;align-items:center;padding:12px;border:1px solid #d9e5ed;border-radius:12px;background:linear-gradient(135deg,#f4f9fd,#fff)}.wb-d-why-summary>div{min-width:74px;text-align:center;padding-right:12px;border-right:1px solid #dce6ee}.wb-d-why-summary>div b{display:block;font-size:26px;color:#244d6d}.wb-d-why-summary>div span{display:block;color:#728494;font-size:10px;font-weight:800}.wb-d-why-summary p{margin:0;color:#334e64;font-size:12px;line-height:1.65;font-weight:700}.wb-d-why-summary.single>div b{font-size:19px}.wb-d-why-grid{display:grid;gap:7px;margin-top:9px}.wb-d-why-row{display:grid;grid-template-columns:28px 1fr auto;gap:8px;align-items:center;padding:9px 10px;border:1px solid #e2e9ee;border-radius:9px;background:#fff}.wb-d-why-row.pass{border-left:3px solid #2b7a59;background:#f9fdfb}.wb-d-why-row.fail{border-left:3px solid #b7c1ca;background:#fafbfc}.wb-d-why-icon{font-weight:900;color:#267652}.wb-d-why-row.fail .wb-d-why-icon{color:#8b98a4}.wb-d-why-row b{display:block;color:#304c63;font-size:11px}.wb-d-why-row small{display:block;color:#8a98a4;font-size:9px;margin-top:2px}.wb-d-why-row strong{font-size:10px;color:#49657a;text-align:right;max-width:150px}.wb-d-why-pass{color:#267652!important}.wb-d-why-fail{color:#8b98a4!important}.wb-d-data-note{display:grid;gap:3px;margin-top:9px;padding:10px;border-radius:9px;background:#f7fafc}.wb-d-data-note b{font-size:10px;color:#3d5e75}.wb-d-data-note span{font-size:10.5px;line-height:1.55;color:#697b89}@media(max-width:620px){.wb-d-why-summary{align-items:flex-start}.wb-d-why-summary>div{min-width:68px}.wb-d-why-row strong{max-width:110px}.wb-d-chart-summary{display:block}.wb-d-chart-summary b{display:block;margin-bottom:3px}.chips-row-rich{display:block}.chips-row-rich>strong{display:block;margin-top:7px}}
/* 籌碼超人：讓資訊主體與數字指標分區，避免手機畫面全部擠在左側。 */
.chips-section{padding:16px}
.chips-row-rich{display:grid;grid-template-columns:minmax(0,1fr) minmax(92px,auto);gap:14px;align-items:center;padding:15px 2px}
.chips-row-rich>div{min-width:0}
.chips-row-rich>strong{justify-self:end;align-self:center;max-width:140px;padding:8px 10px;border:1px solid #DCE7F0;border-radius:10px;background:#F4F8FB;text-align:right;white-space:normal;line-height:1.35;font-size:14px}
.chips-row-rich>div>b{font-size:16px}
.chips-row-rich>div>small{font-size:12px}
.chips-inline-chart{max-width:100%}
@media(max-width:620px){.chips-section{padding:14px 12px}.chips-row-rich{grid-template-columns:minmax(0,1fr) minmax(80px,100px);gap:9px;padding:13px 0}.chips-row-rich>strong{font-size:12px;padding:7px 6px;max-width:100px}.chips-row-rich>div>b{font-size:15px}.chips-row-rich>div>small{font-size:11px}.chips-inline-chart summary{font-size:10.5px}}
@media(max-width:360px){.chips-row-rich{grid-template-columns:minmax(0,1fr) 82px;gap:7px}.chips-row-rich>strong{font-size:11px;padding:6px 4px}}
.chips-empty{padding:9px 0;color:var(--ink-faint);font-size:12px}
.callout{padding:12px 14px;margin:14px 0;background:#F5F5F1;color:var(--ink-soft);font-size:11.5px;line-height:1.7;border-radius:9px}
.rows{border-top:1px solid var(--rule)}
.row{display:grid;grid-template-columns:1fr auto;gap:3px 12px;
  padding:15px 0;border-bottom:1px solid var(--rule)}
.name{font-size:15.5px;font-weight:500}
.code{font-size:12px;color:var(--ink-faint);margin-left:6px}
.price{text-align:right;font-size:15.5px;font-weight:500}
.chg{text-align:right;font-size:12.5px}
.meta{grid-column:1/-1;display:flex;gap:16px;flex-wrap:wrap;
  font-size:12px;color:var(--ink-soft);margin-top:4px}
.meta em{font-style:normal;color:var(--ink-faint)}
.sub{color:var(--ink-faint);font-size:11px;margin-left:3px}
.bar{grid-column:1/-1;height:3px;background:var(--paper-2);margin-top:8px}
  /* 權重條：條與百分比同一行，條佔左側大部分、數字接在後面。
     刻度用 30% 當滿格而不是 100%——單一持股很少超過三成，
     用 100% 當基準的話所有條都擠在最左邊，長短看不出差別。
     超過 30% 的就滿格，不會溢出。 */
  .wbar{grid-column:1/-1;display:flex;align-items:center;gap:9px;margin-top:9px}
  .wbar-track{flex:1;min-width:0;height:9px;border-radius:5px;
    background:var(--paper-2);overflow:hidden}
  .wbar-track i{display:block;height:100%;border-radius:5px;
    background:var(--brass-2);min-width:6px}
  /* 「計算賣出後走勢」做成連結而不是 JS 按鈕——這個環境的內嵌腳本不執行。
     樣式做成按鈕的樣子，行為仍然是普通連結。 */
  /* 賣出後走勢的逐筆長條圖。中線＝賣出價，漲往右、跌往左，
     一眼看得出是多數小漲，還是少數大漲把平均拉起來。
     純 HTML 畫，不用 JS——這個環境的內嵌腳本不執行。 */
  .after-chart{grid-column:1/-1;margin:10px 0 4px}
  .after-row{display:grid;grid-template-columns:96px 1fr 58px;gap:8px;
    align-items:center;padding:2px 0}
  .after-name{font-size:11.5px;color:var(--ink);overflow:hidden;
    text-overflow:ellipsis;white-space:nowrap}
  .after-name small{margin-left:4px;color:var(--ink-faint);font-size:10px}
  .after-track{position:relative;height:12px;background:var(--paper-2);
    border-radius:3px;overflow:hidden}
  .after-track i{position:absolute;top:0;height:100%;border-radius:2px}
  .after-track i.up{background:var(--up)}
  .after-track i.down{background:var(--down)}
  .after-track u{position:absolute;left:50%;top:0;width:1px;height:100%;
    background:var(--ink-faint);opacity:.45}
  .after-pct{text-align:right;font-size:11.5px;font-variant-numeric:tabular-nums}
  .after-pct.up{color:var(--up)} .after-pct.down{color:var(--down)}
  .after-axis{display:grid;grid-template-columns:96px 1fr 58px;gap:8px;
    margin-top:5px;font-size:10px;color:var(--ink-faint)}
  .after-axis span:nth-child(2){text-align:center}
  /* 賣出後走勢：依賣出理由分組。
     主角是「相對大盤」——絕對漲跌會被大盤帶著走，判斷不了賣得對不對。 */
  .after-wrap{margin-top:10px}
  .after-verdict{padding:10px 12px;background:#FFF4F3;border-radius:9px;
    margin-bottom:12px;font-size:12.5px;line-height:1.65;color:#8A2A22}
  .after-cols{display:flex;justify-content:flex-end;gap:14px;
    font-size:9.5px;color:var(--ink-faint);padding:0 2px 4px}
  .after-cols span:first-child{width:58px;text-align:right}
  .after-cols span:last-child{width:62px;text-align:right}
  .after-group{padding:10px 0;border-top:1px solid var(--sep)}
  .after-g-head{display:flex;justify-content:space-between;align-items:baseline}
  .after-g-title{font-size:14px;font-weight:600}
  .after-g-title small{margin-left:7px;color:var(--ink-faint);
    font-size:10.5px;font-weight:400}
  .after-g-val{text-align:right}
  .after-g-main{font-size:17px;font-weight:700;font-variant-numeric:tabular-nums}
  .after-g-main.up{color:var(--up)} .after-g-main.down{color:var(--down)}
  .after-g-val small{display:block;font-size:9px;color:var(--ink-faint)}
  .after-g-sub{margin:2px 0 7px;font-size:10.5px;color:var(--ink-soft)}
  .after-item{display:grid;grid-template-columns:1fr 56px 58px 62px;
    gap:6px;align-items:center;padding:3px 0 3px 12px;font-size:11px}
  .after-i-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .after-i-name small{margin-left:5px;color:var(--ink-faint);font-size:9.5px}
  .after-i-date{color:var(--ink-faint);font-size:9.5px;text-align:right}
  .after-i-chg,.after-i-exc{text-align:right;font-variant-numeric:tabular-nums}
  .after-i-chg.up,.after-i-exc.up{color:var(--up)}
  .after-i-chg.down,.after-i-exc.down{color:var(--down)}
  .after-i-exc{font-weight:600}
  .after-more{margin:4px 0 0 12px}
  .after-more>summary{cursor:pointer;font-size:10.5px;color:var(--brass)}
  .habits-after-btn{display:inline-block;margin-top:10px;padding:8px 16px;
    background:var(--card);border:1px solid var(--rule);border-radius:8px;
    color:var(--brass);font-size:13px;font-weight:600;text-decoration:none}
  .habits-after-btn:active{background:var(--paper-2)}
  .wbar em{flex:0 0 auto;font-style:normal;font-size:11.5px;
    color:var(--ink-soft);font-variant-numeric:tabular-nums}
.bar div{height:100%;background:var(--brass-2)}
.review-details{margin-top:14px;border:1px solid #E5E5EA;border-radius:10px;background:#FFF;overflow:hidden}
.review-details>summary{cursor:pointer;padding:12px 14px;color:var(--brass);font-size:13px;font-weight:600;background:#F9F9FB}
.review-samples{border-top:1px solid #EFEFF4}
.review-sample{padding:11px 14px;border-bottom:1px solid #EFEFF4}
.review-sample:last-child{border-bottom:0}
.review-sample-title{display:flex;align-items:baseline;justify-content:space-between;gap:10px;font-size:13px}
.review-sample-title b{font-weight:600;color:var(--ink)}
.review-sample-title small{font-size:11px;color:var(--ink-faint);white-space:nowrap}
.review-sample-metrics{display:flex;flex-wrap:wrap;gap:5px 14px;margin-top:5px;color:var(--ink-soft);font-size:12px;line-height:1.55}
.review-sample-metrics span{white-space:nowrap}
.review-sample-metrics b{font-weight:600}
form.add{margin-top:26px;padding:18px;background:var(--paper-2)}
form.add h3{font-size:14px;font-weight:600;margin-bottom:12px}
.fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px}
label{display:block;font-size:11.5px;color:var(--ink-soft);margin-bottom:3px}
input,select{width:100%;padding:9px 10px;font-size:14px;background:#FDFDFC;
  border:1px solid var(--rule);border-radius:2px;color:var(--ink);
  font-family:inherit}
input:focus,select:focus{outline:2px solid var(--brass);outline-offset:-1px}
button{margin-top:12px;padding:10px 20px;font-size:14px;font-family:inherit;
  background:var(--ink);color:var(--paper);border:0;border-radius:2px;cursor:pointer}
@media(hover:hover) and (pointer:fine){button:hover{background:#000}}
.del{background:#FFF;color:var(--ink-soft);font-size:11.5px;
  padding:3px 10px;margin:0;border:1px solid var(--rule);border-radius:2px;
  cursor:pointer;line-height:1.4}
.del:hover{background:var(--up);color:#FFF;border-color:var(--up)}
.sell{background:#FFF;color:var(--ink-soft);font-size:11.5px;
  padding:3px 10px;margin:0;border:1px solid var(--rule);border-radius:2px;
  cursor:pointer;line-height:1.4}
.sell:hover{background:var(--brass);color:#FFF;border-color:var(--brass)}
.qty-input{width:64px;padding:4px 6px;font-size:12px;border:1px solid var(--rule);
  border-radius:2px;font-family:inherit;color:var(--ink)}
.disclosure{margin-top:10px}
.disclosure summary{color:var(--brass);cursor:pointer;font-size:12.5px}
/* .meta 是 flex 容器，裡面的 details 要用 flex-basis 才會獨佔一行；
   grid-column 在 flex 容器裡不生效，會讓它變成擠在同一行的普通項目。 */
.meta>.trend{flex:0 0 100%;margin-top:2px}
.meta>.trend summary{font-size:11.5px}
.lots{grid-column:1/-1;margin-top:6px;font-size:12px}
.lots summary{color:var(--brass);cursor:pointer;font-size:11.5px}
.lot{padding:7px 0 7px 12px;color:var(--ink-soft);
  border-left:2px solid var(--rule);margin-top:6px}
.empty{padding:40px 0;text-align:center;color:var(--ink-faint);font-size:14px}
.msg{margin:14px 0;padding:11px 14px;background:var(--paper-2);
  border-left:2px solid var(--brass);font-size:13px}
footer{margin-top:36px;padding-top:18px;border-top:1px solid var(--rule);
  font-size:15px;color:var(--ink-soft);line-height:1.9}
.totals{display:flex;gap:26px;flex-wrap:wrap;padding:18px 0 8px}
.totals>div{min-width:88px}
.band{display:flex;height:48px;width:100%;overflow:hidden;border-radius:2px;
  margin-top:4px}
.band span{display:flex;align-items:center;justify-content:center;
  font-size:11.5px;font-weight:500;white-space:nowrap;overflow:hidden}
.legend{display:flex;flex-wrap:wrap;gap:5px 18px;margin-top:10px;
  font-size:12.5px;color:var(--ink-soft)}
.legend i{display:inline-block;width:9px;height:9px;margin-right:5px;
  border-radius:1px}
.callout{margin-top:14px;padding:13px 15px;background:var(--paper-2);
  border-left:2px solid var(--brass);font-size:13.5px;line-height:1.7}
.alert{padding:13px 0;border-bottom:1px solid var(--rule);font-size:13.5px;
  line-height:1.7;display:flex;gap:11px}
.alert .tag{font-size:10.5px;letter-spacing:.1em;color:var(--brass);
  padding-top:3px;white-space:nowrap}
.tabs{display:flex;gap:6px;margin:18px 0 6px;align-items:center;flex-wrap:wrap}
.tabs-gap{flex:0 0 14px}
.sector{margin-top:22px}
.sector-head{display:flex;align-items:baseline;justify-content:space-between;
  gap:10px;padding:8px 11px;background:var(--paper-2);
  border-left:3px solid var(--brass)}
.sector-name{font-size:14.5px;font-weight:600}
.sector-mom{font-size:11.5px;color:var(--ink-soft);text-align:right}
.tabs a{padding:7px 18px;font-size:14px;text-decoration:none;
  color:var(--ink-soft);background:var(--paper-2);border-radius:2px}
.tabs a.on{background:var(--ink);color:var(--paper);font-weight:500}
.mode-note{font-size:12px;color:var(--ink-faint);margin-bottom:14px;line-height:1.6}
/* ── 排行榜 App 化 ── */
.rank-situation{position:relative;overflow:hidden;margin:18px 0 20px;padding:18px 16px 16px;background:#FFF;
  border:1px solid #C7C2B5;border-radius:16px;box-shadow:0 7px 20px rgba(35,39,35,.08)}
.rank-situation:before{content:'';position:absolute;left:0;right:0;top:0;height:4px;background:var(--brass)}
.rank-situation-title{display:flex;align-items:center;justify-content:space-between;
  gap:10px;margin-bottom:14px}
.rank-situation-title h2{font-size:20px;margin:0;letter-spacing:.01em}
.rank-situation-badge{font-size:11px;color:var(--brass);border:1px solid #B7A27B;
  background:#FBF8F0;border-radius:7px;padding:4px 8px;white-space:nowrap}
.rank-situation-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:0}
.rank-situation-item{padding:0 9px;border-left:1px solid var(--rule);min-width:0}
.rank-situation-item:first-child{padding-left:0;border-left:0}
.rank-situation-item:last-child{padding-right:0}
.rank-situation-item small{display:block;color:var(--ink-faint);font-size:11px;white-space:nowrap}
.rank-situation-item b{display:block;font-size:21px;line-height:1.25;margin-top:6px;white-space:nowrap;letter-spacing:.01em}
.rank-situation-item .rank-situation-sub{display:block;font-size:11px;color:var(--ink-faint);margin-top:4px;white-space:nowrap}
.rank-situation-empty{padding:8px 0;color:var(--ink-soft);font-size:13px}
.rank-switch-note{font-size:11px;color:var(--ink-faint);margin:7px 0 14px}
 .rank-source-note{font-size:11px;color:var(--ink-faint);margin:0 0 9px;text-align:right}
.rank-list-caption{display:flex;justify-content:flex-end;align-items:center;

  gap:10px;margin:9px 0 4px;color:var(--ink-faint);font-size:11.5px}
.rank-card{padding:16px 0;border-bottom:1px solid #C9CCC4}
.rank-card:last-child{border-bottom:0}
.rank-card.rank-champion{position:relative;overflow:hidden;margin:10px -11px 17px;padding:17px 13px 13px;
  border:1px solid #B4862D;border-radius:15px;background:radial-gradient(circle at 50% 0%,#FFF8DD 0%,#F7EAC0 46%,#F4E6BC 100%);
  box-shadow:0 8px 22px rgba(110,82,40,.22)}
.rank-card.rank-champion:before{content:'';position:absolute;inset:5px;border:1px solid rgba(181,137,43,.55);
  border-radius:11px;pointer-events:none}
.rank-card.rank-champion:after{content:'✦  ✦  ✦';position:absolute;right:18px;top:9px;color:#B4862D;
  font-size:10px;letter-spacing:4px;opacity:.7;pointer-events:none}
.rank-honour{position:relative;display:flex;align-items:center;gap:10px;margin-bottom:12px;color:#6E5228}
.rank-honour-icon{display:grid;place-items:center;width:74px;height:74px;line-height:1;
  filter:drop-shadow(0 3px 3px rgba(110,82,40,.20))}
.rank-honour-icon svg{display:block;width:74px;height:74px}
.rank-honour b{display:block;font-size:14px;letter-spacing:.08em}
.rank-honour small{display:block;color:#8A6A3B;font-size:11px;margin-top:2px}
.rank-card.rank-champion .rank-number{font-size:21px;color:#6E5228;font-weight:700}
.rank-card.rank-champion .name{font-size:19px;font-weight:700}
.rank-card.rank-champion .rank-return{font-size:24px}
.rank-card.rank-champion .rank-meta{color:#6B604B}
.rank-card.rank-champion .rank-honour{position:relative;justify-content:center;text-align:center;flex-direction:column;gap:4px;
  min-height:126px;padding:9px 12px 12px;margin:0 -2px 14px;background:linear-gradient(180deg,#FFF9E1,#F7E5B4);
  border:1px solid rgba(176,132,45,.58);border-radius:12px;box-shadow:inset 0 0 0 3px rgba(255,255,255,.38),
  0 3px 10px rgba(125,88,28,.10)}
.rank-card.rank-champion .rank-honour:before{content:'✦  ✦  ✦';position:absolute;top:7px;left:0;right:0;
  color:#B4862D;font-size:10px;letter-spacing:7px;opacity:.72}
.rank-card.rank-champion .rank-honour:after{content:'';position:absolute;left:18%;right:18%;bottom:8px;
  border-bottom:1px solid rgba(176,132,45,.48)}
.rank-card.rank-champion .rank-honour-icon{width:88px;height:88px}
.rank-card.rank-champion .rank-honour-icon svg{width:88px;height:88px}
.rank-card.rank-champion .rank-honour b{font-size:15px}
.rank-tier{display:flex;align-items:center;gap:8px;margin-bottom:8px}
.rank-tier-medal{font-size:25px;line-height:1;filter:drop-shadow(0 1px 1px rgba(35,39,35,.14))}
.rank-tier b{font-size:12px;letter-spacing:.08em;color:var(--ink-soft)}
.rank-tier small{font-size:11px;color:var(--ink-faint)}
.rank-card.rank-silver{margin:0 -11px 10px;padding:14px 11px;background:linear-gradient(135deg,#FAFBFA,#EEF0EE);
  border:1px solid #B8BEC1;border-radius:12px;box-shadow:0 3px 10px rgba(35,39,35,.08)}
.rank-card.rank-bronze{margin:0 -11px 10px;padding:14px 11px;background:linear-gradient(135deg,#FFF9F2,#F4E4D6);
  border:1px solid #B78662;border-radius:12px;box-shadow:0 3px 10px rgba(118,76,46,.10)}
.rank-champion-prompt{text-align:center;color:#8A6A3B;font-size:12px;letter-spacing:.04em;padding:0 0 5px}
.rank-row-main{display:grid;grid-template-columns:auto 1fr auto auto;gap:8px;align-items:center}
.rank-number{font-size:16px;min-width:31px;text-align:center}
.rank-card .name{font-size:15.5px;font-weight:600;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rank-return{text-align:right;font-size:17px;font-weight:600;white-space:nowrap}
.rank-movement{font-size:12px;white-space:nowrap;justify-self:end}
.rank-meta{display:flex;flex-wrap:wrap;gap:7px 14px;margin:7px 0 0 39px;
  color:var(--ink-soft);font-size:12px}
.rank-meta span{white-space:nowrap}
.rank-meta em{font-style:normal;color:var(--ink-faint)}
.rank-detail{margin:9px 0 0 39px;border-top:1px solid var(--paper-2);padding-top:7px}
.rank-detail summary{color:var(--brass);font-size:12px;cursor:pointer;list-style:none}
.rank-detail summary::-webkit-details-marker{display:none}
.rank-detail summary:after{content:'⌄';float:right;font-size:16px;line-height:12px}
.rank-detail[open] summary:after{content:'⌃'}
.rank-detail-body{display:flex;flex-wrap:wrap;gap:7px 14px;margin-top:8px;color:var(--ink-soft);font-size:12px}
.rank-detail-body span{white-space:nowrap}
.rank-detail-body em{font-style:normal;color:var(--ink-faint)}
.rank-private{display:block;margin:9px 0 0 39px;color:var(--ink-faint);font-size:12px}
.rank-mine{background:#F2F2F7;border-left:3px solid var(--brass);border-radius:10px;
  padding:14px 11px 14px 9px;margin:0 -11px}
/* 機器人的持股明細：三欄對齊，一列一檔。
   先前是把每一檔塞成一長串 span，31 檔就擠成一團看不出斷點。 */
.bot-rule{margin-bottom:10px;padding:9px 11px;background:#EEF2F6;border-radius:7px;
  color:#4A5C70;font-size:11px;line-height:1.7}
.bot-hold-list{display:block;margin-top:10px}.bot-hold-list>summary,.bot-history-list>summary{cursor:pointer;list-style:none;color:#2776b8;font-weight:800;padding:9px 0}.bot-hold-list>summary::-webkit-details-marker,.bot-history-list>summary::-webkit-details-marker{display:none}.bot-hold-list>summary:after,.bot-history-list>summary:after{content:"⌄";float:right}.bot-hold-list[open]>summary:after,.bot-history-list[open]>summary:after{content:"⌃"}
.bot-hold{display:grid;grid-template-columns:1fr 52px 62px;gap:3px 8px;
  align-items:baseline;padding:7px 0;border-top:1px solid #EDF0F4}
.bot-hold-head{border-top:0;padding-bottom:3px;color:#8E959D;font-size:10px}
.bot-hold-head span{text-align:right}
.bot-hold-head span:first-child{text-align:left}
.bot-hold-wt{text-align:right;font-size:12.5px;color:#4A5C70;font-weight:600;
  font-variant-numeric:tabular-nums}
.bot-hold-bar{grid-column:1/-1;height:5px;border-radius:3px;background:#EDF0F4;
  overflow:hidden;margin-top:2px}
.bot-hold-bar i{display:block;height:100%;background:#8FA8C4;border-radius:3px}
.bot-hold:first-of-type{border-top:0}
.bot-hold-name{font-size:13px;color:#1B2027;font-weight:600}
.bot-hold-name small{margin-left:6px;color:#8E959D;font-size:10.5px;font-weight:400}
.bot-hold-pct{text-align:right;font-size:13px;font-weight:700;
  font-variant-numeric:tabular-nums}
.bot-hold-meta{grid-column:1/-1;color:#8E959D;font-size:10.5px}
.bot-history-list{display:block;margin-top:14px;padding-top:12px;border-top:1px solid #E5E9EE}
.rank-detail-open .rank-detail-title{font-weight:700;color:var(--ink);font-size:13px;margin-bottom:6px}
.bot-history-row{display:grid;grid-template-columns:1.1fr 1fr 1fr .8fr 1.3fr;gap:7px;padding:8px 0;border-top:1px solid #EDF0F4;align-items:center;font-size:11px;color:#5D6C7C}
.bot-history-row:first-child{border-top:0}
.bot-history-main b{display:block;color:#1B2027;font-size:12.5px}
.bot-history-main small{color:#8E959D;font-size:10px}
.bot-history-reason{color:#66788B;line-height:1.5}
.bot-cash-row{display:grid;grid-template-columns:1fr 58px 72px;gap:3px 8px;align-items:center;padding:9px 0;border-top:1px solid #E5E9EE;margin-top:3px;color:#66788B;font-size:12px;line-height:1.25;min-height:30px}
.bot-cash-name{font-weight:700;color:#4A5C70}.bot-cash-name small{margin-left:5px;color:#9AA3AD;font-size:10px;font-weight:400}
.bot-cash-wt{text-align:right;font-size:12px;font-weight:800;color:#4A5C70;font-variant-numeric:tabular-nums}.bot-cash-note{text-align:right;font-size:10px;color:#8E959D;white-space:nowrap}
.bot-history-timeline{position:relative;margin:6px 0 2px;padding-left:0}
.bot-history-timeline:before{content:"";position:absolute;left:73px;top:12px;bottom:12px;width:2px;background:#E3E8EE}
.bot-history-timeline-item{position:relative;display:grid;grid-template-columns:64px minmax(0,1fr);column-gap:18px;padding:0 0 12px;min-height:72px;width:100%;box-sizing:border-box}
.bot-history-dot{position:absolute;left:69px;top:12px;width:8px;height:8px;border-radius:50%;background:#8FA8C4;border:2px solid #FFF;box-shadow:0 0 0 1px #C9D1DA;z-index:2}
.bot-history-left{grid-column:1;grid-row:1;min-width:0;text-align:right;padding-top:1px}
.bot-history-date{font-size:10px;font-weight:800;color:#6B7785;letter-spacing:.01em;line-height:1.25;margin:0 0 5px;white-space:nowrap}
.bot-history-pnl{display:block;font-size:16px;font-weight:900;line-height:1.1;letter-spacing:-.03em;font-variant-numeric:tabular-nums;white-space:nowrap}
.bot-history-pnl.up{color:#D93025}.bot-history-pnl.down{color:#0B8F55}.bot-history-pnl.flat{color:#667085}
.bot-history-left small{display:block;margin-top:4px;color:#8E959D;font-size:9.5px;line-height:1.25}
.bot-history-content{grid-column:2;grid-row:1;min-width:0;width:100%;max-width:100%;padding:0 0 1px;overflow:hidden}
.bot-history-row{display:flex!important;flex-direction:column;gap:3px;padding:0!important;border-top:0!important;align-items:flex-start!important;font-size:11px!important;line-height:1.3!important;color:#5D6C7C;min-width:0;width:100%}
.bot-history-main{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;min-width:0;max-width:100%}
.bot-history-main b{display:inline!important;color:#1B2027;font-size:13px!important;line-height:1.25!important;font-weight:700}
.bot-history-main small{color:#8E959D;font-size:10px!important;line-height:1.2!important}
.bot-history-price{color:#66788B;font-size:10.5px!important;line-height:1.3!important;font-variant-numeric:tabular-nums;white-space:normal;overflow-wrap:anywhere}
.bot-history-hold{font-size:10.5px!important;line-height:1.25!important;color:#66788B}
.bot-history-reason{display:block!important;box-sizing:border-box;width:100%;max-width:100%;margin-top:2px;padding:3px 7px;border-radius:5px;background:#F4F6F8;color:#66788B;font-size:10px!important;line-height:1.35!important;white-space:normal;overflow-wrap:anywhere}
.bot-history-reason.up{background:#FFF1F0;color:#B42318}.bot-history-reason.down{background:#EEF9F2;color:#087A4B}
.bot-history-all{margin-top:8px;border-top:1px solid #E5E9EE;padding-top:8px}
.bot-history-all>summary{cursor:pointer;list-style:none;color:#2776b8;font-size:11.5px;font-weight:800;padding:6px 0}
.bot-history-all>summary::-webkit-details-marker{display:none}
.bot-history-all>summary:after{content:"⌄";float:right;font-size:15px}
.bot-history-all[open]>summary:after{content:"⌃"}
.bot-history-all-body{margin-top:5px}
@media(max-width:640px){.bot-history-timeline:before{left:64px}.bot-history-timeline-item{grid-template-columns:56px minmax(0,1fr);column-gap:17px}.bot-history-dot{left:60px}.bot-history-pnl{font-size:15px}.bot-history-date{font-size:9.5px}.bot-history-content{padding-top:0}}

.rank-tabs{display:flex;gap:4px;margin:18px 0 8px;padding:4px;background:#D7D9D2;
  border-radius:11px;flex-wrap:nowrap;overflow-x:auto}
.rank-tabs a,.rank-tabs button{flex:1;text-align:center;padding:8px 7px;background:transparent;border-radius:8px;
  color:var(--ink-soft);font-size:13px;white-space:nowrap;min-width:25%;
  border:0;font-family:inherit;cursor:pointer;-webkit-appearance:none;appearance:none}
.rank-tabs a.on,.rank-tabs button.on{background:#FFF;color:var(--ink);font-weight:600;box-shadow:0 2px 7px rgba(35,39,35,.10)}
.rank-tabs a:hover,.rank-tabs button:hover{background:#F9F9FB;color:var(--ink)}
.rank-chart-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.rank-chart-head h2{margin:0}
@media(max-width:640px){
  .rank-situation-grid{grid-template-columns:repeat(2,1fr);gap:14px 0}
  .rank-situation-item:nth-child(3){padding-left:0;border-left:0}
  .rank-situation-item:nth-child(2){padding-right:0}
  .rank-situation-item:nth-child(3),.rank-situation-item:nth-child(4){padding-top:10px;border-top:1px solid var(--rule)}
  .rank-row-main{grid-template-columns:auto minmax(0,1fr) auto;gap:7px}
  .rank-movement{grid-column:2/-1;margin-top:-4px}
  .rank-meta,.rank-detail,.rank-private{margin-left:38px}
  .rank-card.rank-champion{margin-left:-8px;margin-right:-8px;padding:16px 11px 12px}
  .rank-card.rank-champion .rank-return{font-size:21px}
  .rank-card.rank-champion .name{font-size:17px}
}
.dist{display:flex;flex-wrap:wrap;gap:14px;padding:11px 13px;
  background:var(--paper-2);font-size:12.5px;color:var(--ink-soft);
  border-left:2px solid var(--brass)}
.dist-item b{color:var(--ink);font-size:14px}
.dist-note{color:var(--ink-faint);margin-left:auto}
.controls{margin:14px 0 6px}
.controls .fields{grid-template-columns:repeat(auto-fit,minmax(110px,1fr))}
.badge{font-size:10.5px;color:var(--brass);border:1px solid var(--brass);
  border-radius:2px;padding:1px 5px;margin-left:6px;vertical-align:2px}
.badge.muted{color:var(--ink-faint);border-color:var(--rule)}
.cat{display:inline-block;width:17px;height:17px;line-height:17px;
  text-align:center;font-size:10.5px;border-radius:2px;margin-right:6px;
  vertical-align:1px;color:#FFF;font-weight:500}
.cat-電子{background:#3A6EA5}
.cat-傳產{background:#7A6A3B}
.cat-金融{background:#2E7D5B}
.num.hot{color:var(--up);font-weight:600}
.num.warm{color:var(--brass);font-weight:600}
.profile-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
  gap:1px;background:var(--rule);border:1px solid var(--rule);margin-top:4px}
.pf{background:var(--paper);padding:9px 11px;display:flex;
  justify-content:space-between;gap:10px;font-size:12px;align-items:baseline}
.pf-k{white-space:nowrap}
.pf-k{color:var(--ink-faint)}
.pf-v{color:var(--ink);font-weight:500;text-align:right}
.pf-empty{color:var(--ink-faint);font-weight:400}
.q{padding:14px 0;border-bottom:1px solid var(--rule)}
.q-title{font-size:13.5px;font-weight:500;margin-bottom:8px}
.opt{display:block;font-size:13.5px;color:var(--ink-soft);padding:4px 0;
  cursor:pointer;margin:0}
.opt input{width:auto;margin-right:7px}
.req{font-size:10.5px;color:var(--brass);letter-spacing:.08em;margin-left:5px}
.opt-tag{font-size:10.5px;color:var(--ink-faint);letter-spacing:.08em;
  margin-left:5px}
.hint{font-size:12px;color:var(--ink-soft);background:var(--paper-2);
  padding:10px 13px;border-left:2px solid var(--brass);margin-top:8px}
/* ── 比較表 ──
   欄位數隨標的數變動，手機放不下就橫向捲動，
   而不是硬把字縮到看不清楚。第一欄固定，捲動時才知道在看哪個指標。 */
.cmp-wrap{overflow-x:auto;margin-top:4px}
.cmp{border-collapse:collapse;width:100%;font-size:13.5px;
  font-variant-numeric:tabular-nums}
.cmp th,.cmp td{padding:9px 10px;text-align:right;white-space:nowrap;
  border-bottom:1px solid var(--rule)}
.cmp thead th{font-weight:600;font-size:13px;border-bottom:1px solid var(--ink)}
.cmp thead th .code{display:block;font-size:11px;color:var(--ink-faint);
  margin:2px 0 0}
.cmp th.rk{text-align:left;font-weight:400;color:var(--ink-soft);
  position:sticky;left:0;background:var(--paper);min-width:92px}
.cmp th.rk span{display:block;font-size:10.5px;color:var(--ink-faint)}
.cmp td.best{background:var(--paper-2);font-weight:600;color:var(--ink)}
.chips{display:flex;flex-wrap:wrap;gap:7px;margin:10px 0 4px}
.tagchip{display:inline-block;padding:5px 12px;font-size:12.5px;
  text-decoration:none;color:var(--ink-soft);background:var(--paper-2);
  border-radius:2px}
.tagchip.on{background:var(--brass);color:#FFF}
/* 除權提示卡：用黃銅左框標示需要處理，但不用紅色——
   這不是錯誤，只是需要你確認一次的例行調整。 */
.exright-wrap{margin:4px 0 14px}
.exright-card{border:1px solid var(--rule);border-left:3px solid var(--brass);
  background:#FFFFFF;border-radius:2px;padding:12px 14px;margin:10px 0}
.exright-head{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.exright-head b{font-size:15px}
.exright-head .code{color:var(--ink-faint);font-size:12.5px}
.exright-cmp{display:flex;align-items:center;gap:14px;margin:10px 0 6px;flex-wrap:wrap}
.exright-cmp>div{display:flex;flex-direction:column}
.exright-cmp small{font-size:11px;color:var(--ink-faint)}
.exright-cmp b{font-size:15px;font-variant-numeric:tabular-nums}
.exright-cmp span{font-size:12px;color:var(--ink-soft)}
.exright-arrow{color:var(--brass);font-size:17px}
.total-label{font-size:12px;color:var(--ink-soft)}
.total-value{font-size:24px;font-weight:600;margin-top:2px}
.total-sub{font-size:12.5px}
/* ── 賣出面板 ──
   賣出要填四個欄位（股數、賣價、手續費、稅），全部攤在列表上會把版面撐爆，
   所以收在 details 裡，需要時才展開。 */
.sellbox{grid-column:1/-1;margin-top:8px}.sellbox-all>summary{color:var(--down);font-weight:600}
.sellbox>summary{display:inline-block;font-size:11.5px;color:var(--ink-soft);
  background:#FFF;border:1px solid var(--rule);border-radius:2px;
  padding:3px 12px;cursor:pointer;list-style:none}
.sellbox>summary::-webkit-details-marker{display:none}
.sellbox>summary:hover{background:var(--brass);color:#FFF;
  border-color:var(--brass)}
.sellpanel{margin-top:10px;padding:14px;background:var(--paper-2);
  border-left:2px solid var(--brass)}
.sellpanel .fields{grid-template-columns:repeat(auto-fit,minmax(96px,1fr));
  gap:9px}
.sellpanel label{font-size:11px}
.sellpanel input{padding:8px 9px;font-size:14px}
.sellpanel .row-actions{display:flex;gap:9px;align-items:center;
  margin-top:11px;flex-wrap:wrap}
.sellpanel button{margin:0;padding:8px 18px;font-size:13.5px}
.sellpanel .cancel-link{display:inline-block;margin:0;padding:8px 16px;
  border:1px solid var(--line);border-radius:6px;color:var(--ink-faint);
  background:var(--paper);font-size:13.5px;text-decoration:none}
.sellpanel .cancel-link:hover{color:var(--ink);border-color:var(--brass)}
.sell-hint{font-size:11px;color:var(--ink-faint);margin-top:9px;line-height:1.65}
.lot-actions{display:flex;gap:8px;margin-top:7px;flex-wrap:wrap}

/* ── 載入畫面 ──
   紙本月報的調性不適合轉圈圈或跳動的小動畫，所以用一條黃銅色進度條
   ＋會淡入淡出的投資語錄。等待時有東西可讀，比盯著空白畫面好。 */
.loading{padding:26px 0 10px}
.load-track{height:3px;background:var(--paper-2);overflow:hidden;
  border-radius:2px}
.load-bar{height:100%;width:0;background:var(--brass);
  transition:width .42s cubic-bezier(.22,.8,.26,1)}
.load-stage{margin-top:11px;font-size:12.5px;color:var(--ink-faint);
  display:flex;justify-content:space-between;gap:12px}
.load-stage b{color:var(--ink-soft);font-weight:500}
.quote{margin-top:34px;padding:22px 24px;background:var(--paper-2);
  border-left:2px solid var(--brass);min-height:150px;
  position:relative;overflow:hidden}
/* 每則語錄疊在同一個位置，靠 opacity 輪流顯示。
   都用絕對定位才不會互相把版面推開；容器已有 min-height 撐住高度。 */
.quote-item{position:absolute;top:22px;left:24px;right:24px;opacity:0}
.quote-text{font-size:16px;line-height:1.85;color:var(--ink);
  letter-spacing:.01em}
.quote-en{font-size:13px;line-height:1.7;color:var(--ink-soft);
  margin-top:9px;font-style:italic}
.quote-by{font-size:12px;color:var(--ink-faint);margin-top:13px;
  letter-spacing:.04em}
.load-note{margin-top:20px;font-size:11.5px;color:var(--ink-faint);
  line-height:1.7}
/* ── App shell：手機優先的固定導覽與安全區 ── */
	html{background:#F2F2F7;touch-action:manipulation}
	body{background:#F2F2F7;overflow-x:hidden;padding-bottom:calc(76px + env(safe-area-inset-bottom));-webkit-tap-highlight-color:transparent}
	/* body 的 overflow-x 會套到整個視窗，擋不住超寬內容把頁面撐寬（手機捏合縮放後會小一號）；在外框裁掉才有效。 */
	#stockbot-shell{overflow-x:clip}
a,button,input,select{touch-action:manipulation}
a,button{transition:transform .12s cubic-bezier(.22,.8,.26,1),opacity .12s cubic-bezier(.22,.8,.26,1),box-shadow .2s cubic-bezier(.22,.8,.26,1),background-color .2s cubic-bezier(.22,.8,.26,1),border-color .2s cubic-bezier(.22,.8,.26,1)}
a:active,button:active{transform:scale(.975);opacity:.82}.tap-loading{opacity:.68;cursor:wait}.app-ux-toast{position:fixed;z-index:10020;left:50%;bottom:calc(84px + env(safe-area-inset-bottom));transform:translateX(-50%);max-width:calc(100vw - 32px);padding:10px 14px;border:1px solid #c8d8e5;border-radius:999px;background:rgba(255,255,255,.98);box-shadow:0 7px 22px rgba(29,41,57,.16);font-size:13px;font-weight:800;color:#274c77;pointer-events:none;animation:toast-in .2s cubic-bezier(.22,.8,.26,1)}.app-ux-toast.error{color:#a33b2e;border-color:#e5c5bf;background:#fff8f6}
.app-press{transform:scale(.965)!important;filter:brightness(.97);box-shadow:0 0 0 3px rgba(63,111,145,.12)!important}
.app-press::after{content:"";position:absolute;inset:0;border-radius:inherit;box-shadow:inset 0 0 0 1px rgba(63,111,145,.16);pointer-events:none}
.app-nav-loading{position:fixed;z-index:2147483001;top:0;left:0;height:3px;width:0;background:linear-gradient(90deg,#245B82,#4C91C5,#B99A67);transition:width .12s cubic-bezier(.22,.8,.26,1),opacity .12s cubic-bezier(.22,.8,.26,1);pointer-events:none;overflow:hidden}.app-nav-loading.show{width:38%}.app-nav-loading.mid{width:76%}.app-nav-loading.done{width:100%;opacity:0}.app-nav-loading::after{content:"";position:absolute;top:0;bottom:0;width:22%;left:-25%;background:rgba(255,255,255,.72);animation:app-nav-shimmer .9s linear infinite}@keyframes app-nav-shimmer{to{left:110%}}#app-page-content.app-page-enter{animation:app-page-enter .2s cubic-bezier(.22,.8,.26,1) both}.market-page-enter{animation:app-page-enter .2s cubic-bezier(.22,.8,.26,1) both}@keyframes app-page-enter{from{opacity:.86;transform:translate3d(0,4px,0)}to{opacity:1;transform:translate3d(0,0,0)}}@media(prefers-reduced-motion:reduce){.app-nav-loading::after{animation:none}#app-page-content.app-page-enter,.market-page-enter{animation:none!important;will-change:auto}}
.app-nav-loading.show{width:42%}.app-nav-loading.mid{width:72%}.app-nav-loading.done{width:100%;opacity:0}
.app-load-card{display:flex;align-items:flex-start;gap:10px;margin:0 0 12px;padding:13px 14px;border:1px solid #c8d8e5;border-radius:14px;background:rgba(248,252,255,.98);box-shadow:0 6px 20px rgba(29,41,57,.10);animation:load-card-in .2s cubic-bezier(.22,.8,.26,1)}
/* 載入提示固定在視窗中，使用者滑到頁面任何位置都看得到；實際 top 由 JS 依固定標題列高度定位。 */
.app-load-card{position:fixed!important;z-index:10025;left:50%;top:88px!important;width:min(420px,calc(100vw - 28px));margin:0;transform:translateX(-50%);max-height:min(58vh,430px);overflow:auto;overscroll-behavior:contain;box-sizing:border-box;box-shadow:0 10px 28px rgba(29,41,57,.16)}
.app-load-card{contain:layout paint;pointer-events:none}.app-load-card::-webkit-scrollbar{width:4px}.app-load-card::-webkit-scrollbar-thumb{background:#C8D5E2;border-radius:4px}
@media(max-width:640px){.app-load-card{width:min(390px,calc(100vw - 24px));top:82px!important;padding:12px 14px}}
.app-load-card{border-left:4px solid #5B8FC6}.app-load-card.market-full-loader{inset:0!important;left:0!important;top:0!important;width:100vw!important;max-width:none!important;height:100vh!important;max-height:none!important;transform:none!important;margin:0!important;border:0!important;border-radius:0!important;display:flex!important;align-items:center!important;justify-content:center!important;padding:24px!important;background:rgba(250,248,243,.985)!important;box-shadow:none!important;pointer-events:auto!important;overflow:hidden!important;box-sizing:border-box!important}
.app-load-card.market-full-loader .market-loader-inner{width:min(410px,88vw);text-align:center;color:#102a43}
.app-load-card.market-full-loader .market-loader-brand{font-size:11px;letter-spacing:.24em;font-weight:800;opacity:.55;margin-bottom:20px}
.app-load-card.market-full-loader .market-loader-orbit{position:relative;width:94px;height:94px;margin:0 auto 20px}
.app-load-card.market-full-loader .market-loader-ring{position:absolute;inset:6px;border:2px solid rgba(16,42,67,.11);border-top-color:#3f6f91;border-right-color:#3f6f91;border-radius:50%;animation:market-loader-spin 1.05s linear infinite}
.app-load-card.market-full-loader .market-loader-dot{position:absolute;left:50%;top:50%;width:9px;height:9px;margin:-4.5px;border-radius:50%;background:#3f6f91;box-shadow:0 0 0 8px rgba(63,111,145,.08);animation:market-loader-pulse 1.15s ease-in-out infinite}
.app-load-card.market-full-loader .market-loader-title{font-size:20px;font-weight:800;line-height:1.35}
.app-load-card.market-full-loader .market-loader-status{font-size:13px;opacity:.62;margin-top:7px;min-height:20px}
.app-load-card.market-full-loader .market-loader-bar{height:5px;border-radius:999px;background:rgba(16,42,67,.08);overflow:hidden;margin:19px 0 15px}
.app-load-card.market-full-loader .market-loader-bar i{display:block;width:16%;height:100%;border-radius:999px;background:#3f6f91;animation:market-loader-progress 3.4s ease-in-out infinite}
.app-load-card.market-full-loader .market-loader-steps{display:grid;gap:8px;text-align:left;font-size:12px}
.app-load-card.market-full-loader .market-loader-step{display:flex;gap:8px;align-items:center;opacity:.32;transition:opacity .2s cubic-bezier(.22,.8,.26,1)}
.app-load-card.market-full-loader .market-loader-step.active,.app-load-card.market-full-loader .market-loader-step.done{opacity:.88}
.app-load-card.market-full-loader .market-loader-step b{width:15px;text-align:center;font-size:10px}
@keyframes market-loader-spin{to{transform:rotate(360deg)}}
@keyframes market-loader-pulse{0%,100%{transform:scale(.78);opacity:.55}50%{transform:scale(1.08);opacity:1}}
@keyframes market-loader-progress{0%{width:12%}45%{width:57%}75%{width:78%}100%{width:91%}}
@media (prefers-reduced-motion:reduce){.app-load-card.market-full-loader .market-loader-ring,.app-load-card.market-full-loader .market-loader-dot,.app-load-card.market-full-loader .market-loader-bar i{animation:none}}.app-load-card b{display:block;color:#274c77;font-size:14px;line-height:1.35}.app-load-card small{display:block;margin-top:3px;color:#6c8095;font-size:11.5px}.app-load-card .app-load-steps{margin-top:8px}.app-load-card .app-load-step{font-size:12px}
.app-load-card .app-sync-spinner{width:18px;height:18px;margin-top:1px}
@keyframes toast-in{from{opacity:0;transform:translate(-50%,6px)}to{opacity:1;transform:translate(-50%,0)}}
@keyframes load-card-in{from{opacity:0;transform:translateY(-5px)}to{opacity:1;transform:translateY(0)}}
.tap-pulse{animation:tap-pulse .2s cubic-bezier(.22,.8,.26,1)}.feedback-success{border-color:#BBD8C2!important;background:#F3FAF4!important;animation:feedback-in .2s cubic-bezier(.22,.8,.26,1)}.feedback-error{border-color:#E5B9B3!important;background:#FFF5F3!important;animation:feedback-in .2s cubic-bezier(.22,.8,.26,1)}
@keyframes tap-pulse{0%{box-shadow:0 0 0 0 rgba(139,105,52,.28)}100%{box-shadow:0 0 0 7px rgba(139,105,52,0)}}@keyframes feedback-in{0%{opacity:.45;transform:translateY(2px)}100%{opacity:1;transform:translateY(0)}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important}.tap-pulse,.feedback-success,.feedback-error{animation:none!important}.app-press{transform:none!important}.app-nav-loading{transition:none!important}.quote-item:first-child{opacity:1!important;animation:none!important}}
button[disabled],input[disabled],select[disabled]{opacity:.58;cursor:wait}
.wrap{max-width:760px;padding:94px 16px calc(104px + env(safe-area-inset-bottom))}
	.app-header{position:fixed;top:0;left:0;right:0;width:min(760px,100%);margin:0 auto;z-index:50;
	background:rgba(246,248,251,.98);backdrop-filter:blur(14px);padding:12px 16px 10px;border-bottom:1px solid rgba(212,222,232,.95);
	box-shadow:0 3px 12px rgba(29,41,57,.06)}
	@media(max-width:699px){.app-header{backdrop-filter:none;background:#F6F8FB}.app-bottom-nav{backdrop-filter:none;background:rgba(255,255,255,.98)}}
.app-header .eyebrow{margin-bottom:2px;font-size:10px;letter-spacing:.18em}
.app-header h1{font-size:21px;letter-spacing:.01em}
.app-header .dateline{font-size:11px;margin-top:2px}
.top-nav{display:none;gap:6px;overflow-x:auto;white-space:nowrap;padding:10px 0;margin:0 -2px 4px;border:0;scrollbar-width:none}
.top-nav::-webkit-scrollbar{display:none}
	.top-nav a{padding:7px 11px;border-radius:999px;background:#EAF0F6;color:var(--ink-soft);font-size:12.5px;text-decoration:none}
	.top-nav a.on{background:#355B7B;color:#FFF;border:0;padding-bottom:7px}
	.app-bottom-nav{position:fixed;left:0;right:0;bottom:0;z-index:30;display:flex;justify-content:center;background:rgba(255,255,255,.96);backdrop-filter:blur(16px);border-top:1px solid #D4DEE8;padding:8px 8px calc(8px + env(safe-area-inset-bottom));box-shadow:0 -5px 18px rgba(29,41,57,.07)}
.app-bottom-nav .bottom-inner{width:min(760px,100%);display:grid;grid-template-columns:repeat(5,1fr);gap:3px}
.app-bottom-nav a{display:flex;flex-direction:column;align-items:center;gap:2px;color:var(--ink-faint);font-size:11px;text-decoration:none;padding:3px 0;border-radius:10px}
.app-bottom-nav a b{font-size:17px;font-weight:500;line-height:1}
	.app-bottom-nav a.on{color:#355B7B;background:#EAF1F7;font-weight:700}
.daily-card{border-radius:18px;box-shadow:0 4px 18px rgba(18,22,27,.055)}
.more-hero{padding:18px 2px 12px}.more-hero .eyebrow{font-size:10px;letter-spacing:.18em;color:var(--brass)}.more-hero h1{margin:6px 0 4px;font-size:30px}.more-hero p{margin:0;color:var(--ink-soft);font-size:13px}
.more-group{background:#FFF;border:1px solid #E1E3DE;border-radius:18px;padding:6px 14px;margin:12px 0;box-shadow:0 4px 18px rgba(18,22,27,.045)}
.more-group-title{padding:10px 2px 7px;font-size:12px;color:var(--brass);font-weight:600;letter-spacing:.08em}.more-item{display:flex;align-items:center;gap:11px;padding:13px 2px;border-top:1px solid #EFEFF4;color:var(--ink);text-decoration:none}.more-item:first-of-type{border-top:0}.more-item .more-icon{width:28px;height:28px;display:grid;place-items:center;border-radius:9px;background:#F1F0EA;color:var(--brass);font-size:16px;flex:0 0 28px}.more-item span:nth-child(2){flex:1;min-width:0}.more-item b,.more-item small{display:block}.more-item b{font-size:14px}.more-item small{margin-top:3px;color:var(--ink-soft);font-size:11.5px}.more-item strong{font-size:22px;color:var(--ink-faint);font-weight:400}.more-note{margin:18px 4px;color:var(--ink-faint);font-size:11.5px;line-height:1.7}
@media(min-width:700px){.top-nav{display:flex}}
.rank-spotlight{background:#FFF;border:1px solid #E1E3DE;border-radius:18px;padding:18px;margin:14px 0;box-shadow:0 4px 18px rgba(18,22,27,.055)}
.rank-spotlight .daily-section-title span{font-size:12px;color:var(--ink-faint)}
.my-rank-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
.my-rank-card{background:#F5F5F1;border-radius:12px;padding:14px;min-height:112px}
.my-rank-card small,.my-rank-card span{display:block;color:var(--ink-soft);font-size:12px}
.my-rank-card b{display:block;font-size:22px;margin:8px 0 4px}
.rank-move{font-size:13px;font-weight:600;white-space:nowrap}.rank-move.muted{color:var(--ink-faint);font-weight:400}.rank-move.up{color:var(--up)}.rank-move.down{color:var(--down)}
@media(max-width:640px){.my-rank-grid{grid-template-columns:1fr}}
	/* 全站共用的明亮資料介面層：讓舊 renderer 也有一致卡片、表格與表單層級。 */
	.daily-card,.more-group,.rank-spotlight,.chips-section,.position-journal,.rank-situation,.review-details{border-color:#D9E2EC!important;background:#FFF!important;box-shadow:0 5px 18px rgba(29,41,57,.045)}
	.daily-card,.rank-spotlight,.more-group{border-radius:14px}
	.app-page-content{min-width:0}.app-page-loading{opacity:.96;transition:opacity .12s cubic-bezier(.22,.8,.26,1)}.app-fragment-status{display:flex;align-items:flex-start;gap:10px;margin:0 0 10px;padding:10px 11px;border:1px solid #cfddea;border-radius:8px;background:#f7fbff;color:#526b84;font-size:12px}.app-fragment-status b,.app-fragment-status small{display:block}.app-fragment-status small{margin-top:2px;color:#6c8095}.app-sync-float{position:fixed;z-index:10000;top:calc(env(safe-area-inset-top) + 12px);left:50%;width:min(420px,calc(100vw - 28px));margin:0;transform:translateX(-50%);box-shadow:0 8px 24px rgba(29,41,57,.16);border-color:#a8c5dd;background:#f8fcff}.app-sync-float b{font-size:14px;color:#274c77}.app-sync-float small{font-size:11px}.app-sync-spinner{width:17px;height:17px;border:2px solid #c9d8e5;border-top-color:#3f6f91;border-radius:50%;flex:none;animation:app-sync-spin .72s linear infinite}.app-load-steps{display:flex;flex-direction:column;gap:5px;margin-top:7px}.app-load-step{display:flex;align-items:center;gap:7px;line-height:1.25;color:#7d8da0;font-size:12px}.app-load-step .step-icon{width:16px;height:16px;display:inline-flex;align-items:center;justify-content:center;flex:none;border-radius:50%;font-size:11px;font-weight:900;color:#9aa9b8}.app-load-step.done{color:#4d6d63}.app-load-step.done .step-icon{color:#3f7b68}.app-load-step.active{color:#365f82;font-weight:800}.app-load-step.active .step-icon{border:2px solid #8fb0ca;border-right-color:transparent;animation:app-sync-spin .72s linear infinite}.app-load-step.pending .step-icon{border:2px solid #d7e0e8}.app-load-step.pending .step-icon::after{content:"";width:4px;height:4px;border-radius:50%;background:#c3ced8}.app-load-step.done .step-icon::before{content:"✓"}@keyframes app-sync-spin{to{transform:rotate(360deg)}}@media(max-width:640px){.app-sync-float{top:calc(env(safe-area-inset-top) + 10px);padding:12px 14px;width:min(390px,calc(100vw - 24px))}.app-sync-float b{font-size:14px}.app-sync-float small{font-size:12px}.app-load-step{font-size:12px}}@media(prefers-reduced-motion:reduce){.app-sync-spinner,.app-load-step.active .step-icon{animation:none;border-right-color:#8fb0ca}}.app-fragment-error{border-color:#e5c5bf;background:#fff8f6;color:#a33b2e}
	.section-head{margin-top:26px}.section-head h2{font-size:18px;font-weight:800;color:var(--ink)}
	.callout,.chips-meta,.hint,.msg,.dist{background:#EEF5FB;border-left-color:#527A9B;color:var(--ink-soft)}
	input,select{background:#FFF;border-color:#CAD7E5;border-radius:7px}input:focus,select:focus{outline-color:#6E8BA8}
	button{background:#355B7B;color:#FFF;border-radius:7px}
	@media(hover:hover) and (pointer:fine){button:hover{background:#274865}}
	.form.add,form.add,.sellpanel{background:#EEF3F8;border-radius:12px;border:1px solid #D9E2EC}
	.rows,.row,.rank-card,.chips-row,.more-item{border-color:#E5EBF1}
	.rank-tabs{background:#E8EFF6}.rank-tabs a.on{background:#FFF;color:#274865}.rank-mine{background:#EEF5FB;border-left-color:#527A9B}
	.profile-grid{background:#D9E2EC;border-color:#D9E2EC}.pf{background:#F9FBFD}
	.cmp th.rk{background:#F6F8FB}.cmp td.best{background:#EEF5FB}
	@media(max-width:640px){.wrap{padding-left:12px;padding-right:12px}.app-header{padding-left:12px;padding-right:12px}.section-head h2{font-size:17px}.daily-card,.rank-spotlight,.more-group{border-radius:12px}}
	@media(min-width:700px){body{padding-bottom:0}.app-bottom-nav{display:none}.wrap{padding-bottom:56px}}
/* ── 2.1 美術升級：不改結構，提升層次、可讀性與 App 質感 ── */
body{background:#F3F6F9;color:#182433}
.wrap{max-width:760px}
.app-header{background:rgba(248,250,252,.98);border-bottom:1px solid #D8E2EC;box-shadow:0 5px 18px rgba(25,45,65,.075)}
.app-header .eyebrow{color:#4B78A4;font-weight:800}
.app-header h1{font-weight:850;letter-spacing:.01em;color:#142231}
.app-header .dateline{color:#66788B}
.daily-card,.more-group,.rank-spotlight,.chips-section,.position-journal,.position-history,.review-details,.portfolio-chart-card,.contribution-card{
  border:1px solid #D7E1EA!important;background:#FFF!important;
  box-shadow:0 7px 24px rgba(29,52,73,.065)!important;
}
.daily-card,.more-group,.rank-spotlight,.portfolio-chart-card,.contribution-card{border-radius:16px}
.section-head{margin-top:30px;margin-bottom:12px;padding-left:11px;border-left:3px solid #527A9B}
.section-head h2{font-weight:850;letter-spacing:.005em;color:#172636}
.section-note{color:#6B7C8E}
.daily-section-title h2,.daily-section-title h3{color:#172636}
.daily-section-title span,.section-note{color:#718397}
.rows{border-top:1px solid #DCE5ED}
.row{border-bottom:1px solid #E3E9EF;transition:background-color .2s cubic-bezier(.22,.8,.26,1),transform .12s cubic-bezier(.22,.8,.26,1),box-shadow .2s cubic-bezier(.22,.8,.26,1)}
.row:hover{background:#F7FAFC;box-shadow:inset 3px 0 0 #7DA1C1}
.name{font-weight:750;color:#172636}
.price{font-weight:750;color:#182433}
button{box-shadow:0 3px 9px rgba(39,72,101,.14);font-weight:750}
button:active{box-shadow:0 1px 4px rgba(39,72,101,.12)}
a{color:#356EAA}
.top-nav a{border:1px solid #D8E3EC;background:#F1F5F8;color:#53687C;font-weight:700}
.top-nav a.on{background:#355B7B;color:#FFF;box-shadow:0 3px 9px rgba(53,91,123,.18)}
.app-bottom-nav{border-top-color:#D7E1EA;box-shadow:0 -7px 22px rgba(29,52,73,.085)}
.app-bottom-nav a{font-weight:650;color:#718092}
.app-bottom-nav a.on{color:#2F5E88;background:#EDF4FA;box-shadow:inset 0 0 0 1px #D6E5F1}
.callout,.chips-meta,.hint,.msg,.dist{border-radius:11px;box-shadow:0 2px 9px rgba(29,52,73,.035)}
input,select{box-shadow:inset 0 1px 2px rgba(29,41,57,.035)}
input:focus,select:focus{box-shadow:0 0 0 3px rgba(82,122,155,.13)}
.badge{font-weight:750}
@media(max-width:640px){
  .daily-card,.more-group,.rank-spotlight,.portfolio-chart-card,.contribution-card{border-radius:14px}
  .section-head{margin-top:25px;padding-left:9px}
}

/* V180 UI REDESIGN：完整視覺層級升級；不改資料與商業邏輯。 */
:root{
  --v180-bg:#F4F7FB; --v180-surface:#FFFFFF; --v180-surface-2:#F8FAFD;
  --v180-border:#E2E8F0; --v180-text:#12233A; --v180-muted:#708096;
  --v180-primary:#245B8F; --v180-primary-2:#397BAF;
  --v180-shadow:0 8px 26px rgba(25,55,85,.075);
  --v180-shadow-sm:0 3px 12px rgba(25,55,85,.055);
}
html{scroll-behavior:smooth} body{background:radial-gradient(circle at 50% -10%,#fff 0,#F4F7FB 42%,#EEF3F8 100%);}
.wrap{max-width:760px;padding-left:14px;padding-right:14px}
.card,.daily-card,.portfolio-chart-card,.contribution-card,.rank-spotlight,.rank-champion,.rank-honour,.rank-mine,.exright-card,.position-card,.position-fast-card,.watch-dashboard-intro,.screener-fast-card,.turning-section{
  border:1px solid var(--v180-border)!important; border-radius:18px!important; box-shadow:var(--v180-shadow-sm)!important; background:rgba(255,255,255,.96);
  transition:transform .2s cubic-bezier(.22,.8,.26,1),box-shadow .2s cubic-bezier(.22,.8,.26,1),border-color .2s cubic-bezier(.22,.8,.26,1);
}
.card:hover,.daily-card:hover,.position-card:hover,.screener-fast-card:hover,.rank-mine:hover{transform:translateY(-1px);box-shadow:var(--v180-shadow)!important;border-color:#D2DFEC!important}
.section-head{border-left:0;padding:0 0 9px;display:flex;align-items:center;gap:9px;position:relative}
.section-head:before{content:"";width:5px;height:22px;border-radius:5px;background:linear-gradient(180deg,var(--v180-primary-2),var(--v180-primary));flex:none}
.section-head h2{font-size:19px;letter-spacing:-.01em;color:var(--v180-text)}
.top-nav{position:sticky;top:0;z-index:40;backdrop-filter:blur(16px);background:rgba(244,247,251,.86);border-bottom:1px solid rgba(210,222,234,.8);padding:8px 0}
.top-nav a{border:0!important;background:transparent!important;border-radius:11px!important;color:#60738A!important;padding:8px 11px!important;transition:.2s cubic-bezier(.22,.8,.26,1)}
.top-nav a.on{background:#E5F0F8!important;color:#1E527F!important;box-shadow:inset 0 0 0 1px #D1E3F0!important}
button,.btn,.primary-btn{border-radius:12px!important;min-height:42px;transition:transform .12s cubic-bezier(.22,.8,.26,1),box-shadow .12s cubic-bezier(.22,.8,.26,1),filter .12s cubic-bezier(.22,.8,.26,1)}
button:hover,.btn:hover,.primary-btn:hover{transform:translateY(-1px);filter:brightness(1.02)}
button:active,.btn:active,.primary-btn:active{transform:translateY(0)}
input,select{min-height:42px;border-radius:11px!important;background:#FBFDFF!important;border-color:#D7E1EA!important}
input:focus,select:focus{outline:none!important;box-shadow:0 0 0 4px rgba(57,123,175,.11)!important;border-color:#78A9C8!important}
.tabs{gap:7px!important;overflow-x:auto;padding-bottom:3px;scrollbar-width:none}.tabs::-webkit-scrollbar{display:none}
.tabs a{border-radius:11px!important;padding:9px 13px!important;white-space:nowrap;transition:.2s cubic-bezier(.22,.8,.26,1)}
.app-bottom-nav{background:rgba(255,255,255,.91)!important;backdrop-filter:blur(18px);border-top:1px solid #DCE5ED!important;box-shadow:0 -8px 28px rgba(25,55,85,.08)!important}
.app-bottom-nav a{border-radius:13px!important;transition:.2s cubic-bezier(.22,.8,.26,1)}.app-bottom-nav a.on{background:#EAF3F9!important;color:#245B8F!important}
.callout,.chips-meta,.hint,.msg,.dist{border-radius:13px!important;box-shadow:none!important;border:1px solid #E0E8F0}
/* 數據密度：桌機留白、手機緊湊，避免一眼塞滿資訊。 */
.data-grid,.stat-grid{gap:10px!important}
@media(max-width:640px){
  .wrap{padding-left:12px;padding-right:12px;padding-bottom:92px}
  .card,.daily-card,.position-card,.screener-fast-card,.rank-mine{border-radius:16px!important}
  .section-head{margin-top:22px;padding-bottom:8px}
  .section-head h2{font-size:18px}
  .top-nav{display:none}
  .app-bottom-nav{padding-bottom:max(7px,env(safe-area-inset-bottom))}
  .app-bottom-nav .bottom-inner{gap:3px}
  .app-bottom-nav a{font-size:10px;padding:7px 5px!important}
}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;transition:none!important;animation-duration:.001ms!important;animation-iteration-count:1!important}}

/* ===== v180 全站 UI/UX REDESIGN ===== */
:root{
 --ui-bg:#f4f7fb;--ui-surface:#fff;--ui-surface-2:#f8fafc;--ui-text:#162333;--ui-muted:#718096;
 --ui-line:#e4eaf1;--ui-primary:#315e9b;--ui-primary-2:#4f7fc1;--ui-gold:#b58a4a;
 --ui-up:#d63d35;--ui-down:#16805a;--ui-radius:18px;--ui-shadow:0 10px 30px rgba(25,45,70,.07);
}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{background:linear-gradient(180deg,#f8fafc 0,#f3f6fa 100%);color:var(--ui-text);font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang TC","Noto Sans TC",sans-serif;-webkit-font-smoothing:antialiased}
body:before{content:"";position:fixed;inset:0;pointer-events:none;background:radial-gradient(circle at 85% 0,rgba(49,94,155,.055),transparent 32%),radial-gradient(circle at 5% 35%,rgba(181,138,74,.035),transparent 28%);z-index:-1}
.main-wrap,.page-wrap,.content-wrap{max-width:1080px;margin:0 auto;padding-left:18px;padding-right:18px}
.top-nav{position:sticky;top:0;z-index:1000;display:flex;align-items:center;gap:5px;max-width:1080px;margin:0 auto;padding:10px 14px;background:rgba(248,250,252,.88);border:1px solid rgba(228,234,241,.9);border-top:0;border-radius:0 0 18px 18px;backdrop-filter:blur(18px);box-shadow:0 8px 25px rgba(20,40,65,.06)}
.top-nav a{position:relative;padding:10px 13px;border-radius:11px;color:#66758a;text-decoration:none;font-weight:800;font-size:13px;transition:.2s cubic-bezier(.22,.8,.26,1)}
.top-nav a:hover{background:#edf3fa;color:var(--ui-primary);transform:translateY(-1px)}.top-nav a.on{background:#e8f0fa;color:#244f87}.top-nav a.on:after{content:"";position:absolute;left:20%;right:20%;bottom:3px;height:2px;border-radius:9px;background:var(--ui-primary)}
.page-back{max-width:1080px;margin:14px auto 0;padding:0 18px}.page-back a{color:#66758a;text-decoration:none;font-size:12px;font-weight:800}.page-back a:hover{color:var(--ui-primary)}
.more-hero{position:relative;overflow:hidden;border:1px solid var(--ui-line)!important;border-radius:24px!important;background:linear-gradient(135deg,#fff 0,#f6f9fd 100%)!important;box-shadow:var(--ui-shadow)!important;padding:24px!important;margin:18px 0!important}.more-hero:after{content:"";position:absolute;width:180px;height:180px;right:-55px;top:-75px;border-radius:50%;background:radial-gradient(circle,rgba(49,94,155,.12),transparent 68%)}.more-hero h1{position:relative;margin:5px 0 7px;font-size:30px;letter-spacing:-.025em}.more-hero p{position:relative;color:var(--ui-muted);line-height:1.7}.eyebrow{font-size:10px;letter-spacing:.14em;font-weight:900;color:var(--ui-primary)}
.card,.panel,.section-card,.stat-card,.position-card,.holding-card,.leaderboard-card,.trade-card{border:1px solid var(--ui-line);border-radius:var(--ui-radius);background:var(--ui-surface);box-shadow:var(--ui-shadow);transition:transform .2s cubic-bezier(.22,.8,.26,1),box-shadow .2s cubic-bezier(.22,.8,.26,1),border-color .2s cubic-bezier(.22,.8,.26,1)}
.card:hover,.panel:hover,.section-card:hover,.position-card:hover,.holding-card:hover,.leaderboard-card:hover,.trade-card:hover{box-shadow:0 14px 36px rgba(25,45,70,.1);border-color:#d8e2ed}
button,.btn,input,select,textarea{font-family:inherit}button,.btn{border-radius:12px!important;transition:transform .2s cubic-bezier(.22,.8,.26,1),box-shadow .2s cubic-bezier(.22,.8,.26,1),background .2s cubic-bezier(.22,.8,.26,1)}.btn-primary,button.primary{background:linear-gradient(135deg,#315e9b,#4679ba)!important;box-shadow:0 6px 16px rgba(49,94,155,.18)}button:hover,.btn:hover{transform:translateY(-1px)}button:active,.btn:active{transform:scale(.985)}
input,select,textarea{border:1px solid #d8e1eb!important;border-radius:12px!important;background:#fff!important;box-shadow:inset 0 1px 2px rgba(20,40,65,.025);transition:.2s}.input:focus,input:focus,select:focus,textarea:focus{outline:none!important;border-color:#6d96c6!important;box-shadow:0 0 0 4px rgba(49,94,155,.10)!important}
.up,.rise,.positive,.profit{color:var(--ui-up)!important}.down,.fall,.negative,.loss{color:var(--ui-down)!important}.muted,.sub,.secondary{color:var(--ui-muted)}
/* 首頁／市場摘要 */
.market-summary,.portfolio-summary,.dashboard-grid,.summary-grid{gap:12px!important}.market-summary>*,.portfolio-summary>*,.dashboard-grid>*,.summary-grid>*{border:1px solid var(--ui-line);border-radius:16px;background:#fff;box-shadow:0 7px 22px rgba(25,45,70,.055);padding:14px}
/* 股票卡片 */
.stock-card,.stock-row,.quote-card,.watch-card{border:1px solid var(--ui-line)!important;border-radius:16px!important;background:#fff!important;transition:.2s cubic-bezier(.22,.8,.26,1)!important}.stock-card:hover,.stock-row:hover,.quote-card:hover,.watch-card:hover{transform:translateY(-2px);box-shadow:0 12px 28px rgba(25,45,70,.09)!important;border-color:#cbd9e8!important}.stock-name,.quote-name{font-weight:900;color:#172a40}.stock-code,.quote-code{color:#8390a0;font-size:11px;font-weight:800}
/* 黑馬／雷達 */
.blackhorse-card,.radar-card,.signal-card,.factor-card{position:relative;overflow:hidden;border:1px solid var(--ui-line)!important;border-radius:18px!important;background:linear-gradient(145deg,#fff,#f8fbfe)!important;box-shadow:0 9px 26px rgba(25,45,70,.065)!important}.blackhorse-card:before,.radar-card:before,.signal-card:before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:linear-gradient(#315e9b,#7aa0c9)}.blackhorse-card:hover,.radar-card:hover,.signal-card:hover{transform:translateY(-2px)}
.score,.big-score,.factor-score{font-variant-numeric:tabular-nums;font-weight:950;letter-spacing:-.03em}.score{font-size:28px;color:#274f82}.score-label{font-size:10px;color:#7a8796;font-weight:800;letter-spacing:.05em}
.badge,.tag,.pill{border-radius:999px!important;font-weight:800!important;border:1px solid #dce5ee!important;background:#f5f8fb!important;color:#50657b!important;padding:4px 9px!important}
/* 五大因子 */
.factor-progress,.progress{height:7px!important;border-radius:99px!important;background:#e9eef4!important;overflow:hidden}.factor-progress>i,.progress>i{height:100%;display:block;border-radius:99px;background:linear-gradient(90deg,#315e9b,#6e9bd0);transition:width .42s cubic-bezier(.22,.8,.26,1)}
/* 持股 */
.position-card,.holding-card{padding:0!important;overflow:hidden}.position-card .card-head,.holding-card .card-head{padding:15px 16px;border-bottom:1px solid #edf1f5;background:linear-gradient(90deg,#fff,#f8fbfe)}.position-card .card-body,.holding-card .card-body{padding:14px 16px}.position-card:hover,.holding-card:hover{transform:translateY(-2px)}
.wb-holding-row{background:#fff!important;border-bottom:1px solid #edf1f5!important}.wb-holding-row:hover{background:#f7fbff!important;box-shadow:inset 3px 0 #315e9b!important}
/* 排行榜 */
.leaderboard-card,.rank-card{position:relative;overflow:hidden}.rank-card{padding:15px!important;border:1px solid var(--ui-line);border-radius:16px;background:#fff}.rank-card:hover{transform:translateY(-2px);box-shadow:0 13px 30px rgba(25,45,70,.09)}.rank-1,.rank-2,.rank-3{border-top:3px solid #b58a4a}.rank-1{background:linear-gradient(135deg,#fff,#fffaf0)}.rank-number{font-size:22px;font-weight:950;font-variant-numeric:tabular-nums}.rank-return{font-size:20px;font-weight:950}
/* 圖表 */
.chart-card,.chart-panel{border:1px solid var(--ui-line)!important;border-radius:18px!important;background:#fff!important;box-shadow:var(--ui-shadow)!important;padding:14px!important}.chart-card canvas,.chart-panel canvas{border-radius:12px}
/* 表格 */
table{border-collapse:separate!important;border-spacing:0!important;overflow:hidden;border:1px solid var(--ui-line);border-radius:16px;background:#fff;box-shadow:0 7px 22px rgba(25,45,70,.045)}th{background:#f4f7fb!important;color:#607187!important;font-size:11px!important}td,th{border-bottom:1px solid #edf1f5!important;padding:11px 10px!important}tr:last-child td{border-bottom:0!important}tbody tr:hover{background:#f8fbfe}
/* 底部導航 */
.app-bottom-nav{position:fixed;left:0;right:0;bottom:0;z-index:1200;padding:8px max(10px,env(safe-area-inset-left)) calc(8px + env(safe-area-inset-bottom));background:rgba(255,255,255,.9)!important;border-top:1px solid rgba(220,228,237,.95)!important;box-shadow:0 -10px 28px rgba(20,40,65,.08)!important;backdrop-filter:blur(18px)}.bottom-inner{max-width:620px;margin:auto;display:grid!important;grid-template-columns:repeat(5,1fr);gap:4px}.bottom-inner a{min-height:48px!important;border-radius:13px!important;color:#8390a0!important;text-decoration:none!important;display:flex!important;flex-direction:column;align-items:center;justify-content:center;gap:3px;font-size:10px;font-weight:800;transition:.2s}.bottom-inner a b{font-size:20px;line-height:1}.bottom-inner a.on{background:#edf3fa!important;color:#315e9b!important}.bottom-inner a:active{transform:scale(.96)}
body{padding-bottom:78px}
/* 載入 skeleton */
.skeleton,.loading-skeleton{background:linear-gradient(90deg,#f0f3f7 20%,#e7edf4 38%,#f0f3f7 56%);background-size:240% 100%;animation:v180-shimmer 1.25s linear infinite;border-radius:10px;color:transparent!important}.skeleton *{visibility:hidden}@keyframes v180-shimmer{to{background-position:-140% 0}}
/* page reveal */
body>.page,.page-wrap,.main-wrap{animation:v180-reveal .28s cubic-bezier(.22,.8,.26,1) both}@keyframes v180-reveal{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}
@media(max-width:760px){
 .main-wrap,.page-wrap,.content-wrap{padding-left:12px;padding-right:12px}.top-nav{display:none}.more-hero{padding:20px!important;border-radius:20px!important}.more-hero h1{font-size:25px}.card,.panel,.section-card,.position-card,.holding-card,.leaderboard-card,.trade-card{border-radius:16px}.market-summary,.portfolio-summary,.dashboard-grid,.summary-grid{grid-template-columns:1fr 1fr!important}.stock-card,.stock-row,.quote-card,.watch-card{border-radius:14px!important}.chart-card,.chart-panel{padding:11px!important;border-radius:15px!important}table{font-size:12px}td,th{padding:9px 7px!important}.rank-card{padding:13px!important}
}
@media(max-width:430px){.market-summary,.portfolio-summary,.dashboard-grid,.summary-grid{grid-template-columns:1fr!important}.more-hero h1{font-size:27px}.bottom-inner a{font-size:9px}.bottom-inner a b{font-size:18px}.score{font-size:24px}}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{animation-duration:.01ms!important;animation-iteration-count:1!important;scroll-behavior:auto!important;transition-duration:.01ms!important}}

"""

WORKBENCH_TOUCH_CSS = r'''
/* Keep selected and pressed controls legible, including iOS text fill. */
#app-page-content #stockbot-workbench .wb-asset-tabs button.on,
#app-page-content #stockbot-workbench .wb-tabs button.on{background:#E7F2EE!important;background-image:none!important;border-color:#94B9AA!important;color:#285749!important;-webkit-text-fill-color:#285749!important;box-shadow:inset 0 -2px 0 #79A490!important;transform:none!important}
#app-page-content #stockbot-workbench .wb-asset-tabs button.on *{color:#285749!important;-webkit-text-fill-color:#285749!important;opacity:1!important}
#app-page-content #stockbot-workbench button:hover,
#app-page-content #stockbot-workbench button:active{background:#EDF4F0!important;background-image:none!important;color:#294D40!important;-webkit-text-fill-color:#294D40!important;transform:none!important;filter:none!important;box-shadow:inset 0 0 0 1px #BAD2C5!important}
#app-page-content #stockbot-workbench .wb-asset-tabs button:active *{color:#294D40!important;-webkit-text-fill-color:#294D40!important;opacity:1!important}
#app-page-content #stockbot-workbench button{transition:none!important;touch-action:manipulation;-webkit-tap-highlight-color:rgba(81,128,104,.08)!important}
#app-page-content #stockbot-workbench button:focus-visible{outline:2px solid #7FA790!important;outline-offset:2px!important}
'''

WORKBENCH_CSS = '/* v13 選股工作台視覺層：不改資料架構，只提升層次、可讀性與手機觸控回饋。 */\n.wb-shell{position:relative;margin:20px 0 34px;padding:18px 18px 22px;border:1px solid #dbe5ef;border-radius:18px;background:linear-gradient(180deg,#f7fbff 0,#fff 190px);box-shadow:0 14px 38px rgba(39,76,119,.09);overflow:hidden}\n.wb-shell:before{content:"";position:absolute;left:0;right:0;top:0;height:4px;background:linear-gradient(90deg,#24486e,#6e99bd,#24486e)}\n.wb-intro{padding-top:5px}\n.wb-kicker{letter-spacing:.15em;color:#3f6689}\n.wb-intro h2{font-size:30px;letter-spacing:.01em}\n.wb-status{border-radius:10px;box-shadow:0 4px 14px rgba(39,76,119,.05)}\n.wb-pulse{border-radius:12px;background:linear-gradient(90deg,#f1f7fc,#fff);box-shadow:0 5px 16px rgba(39,76,119,.04)}\n.wb-asset-tabs{display:flex;gap:6px;width:max-content;margin:15px 0 4px;padding:5px;border:1px solid #d7e3ee;border-radius:12px;background:#edf4fa}\n.wb-asset-tabs button{border:0;border-radius:9px;padding:8px 16px;background:transparent;color:#5c7185;font-weight:800;transition:.2s}\n.wb-asset-tabs button.on{background:#fff;color:#24486e;box-shadow:0 3px 11px rgba(39,76,119,.11)}\n.wb-tabs{padding-left:4px;gap:24px}\n.wb-tools{padding:18px 0 12px}\n.wb-tools label,.wb-tools button{border-radius:10px;transition:.2s}\n.wb-tools label:focus-within{border-color:#52718d;box-shadow:0 0 0 3px rgba(82,113,141,.10)}\n.wb-tools button:hover{transform:translateY(-1px);box-shadow:0 4px 12px rgba(39,76,119,.08)}\n.wb-table{border-radius:14px;box-shadow:0 8px 24px rgba(23,42,58,.06)}\n.wb-head{background:linear-gradient(180deg,#edf4fa,#f8fbfe)}\n.wb-row{min-height:82px;transition:background .12s,transform .12s,box-shadow .12s}\n.wb-row:hover{background:#f7fbff;box-shadow:inset 4px 0 #52718d,0 3px 12px rgba(39,76,119,.05);transform:translateX(1px)}\n.wb-row:active{background:#eef6fd;transform:scale(.998)}\n.wb-result-more{background:#fbfdff;border-top:1px solid #e6edf4}\n.wb-result-more summary{padding:13px 16px;color:#3f6689;font-weight:900}\n.wb-score-change-panel{border-radius:14px!important;box-shadow:0 6px 20px rgba(39,76,119,.06)!important;background:linear-gradient(135deg,#f4f8fc,#fff)!important}\n.wb-factor-experiment-status{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 12px;margin:10px 0;padding:12px 14px;border:1px solid #d6e2ed;border-left:4px solid #52718d;border-radius:10px;background:#f6faff;color:#344054}\n.wb-factor-experiment-status b{font-size:13px;color:#24486e}\n.wb-factor-experiment-status span{font-size:12px;font-weight:800}\n.wb-factor-experiment-status small{width:100%;color:#667085;font-size:11px;line-height:1.5}\n.wb-disclaimer{padding:10px 4px 0}\n@media(max-width:620px){\n .wb-shell{margin:12px -2px 24px;padding:15px 12px 18px;border-radius:15px}\n .wb-intro h2{font-size:27px}\n .wb-pulse{grid-template-columns:1fr 1fr;gap:9px;padding:11px}\n .wb-asset-tabs{width:100%;display:grid;grid-template-columns:1fr 1fr}\n .wb-asset-tabs button{width:100%}\n .wb-factor-experiment-status{display:grid;gap:4px;padding:11px 12px}\n}\n\n.wb-shell{margin:16px 0 28px;color:#1d2939}.wb-intro{display:flex;justify-content:space-between;gap:14px;align-items:flex-start;border-bottom:2px solid #27364a;padding:4px 0 16px}.wb-kicker{margin:0;color:#526b84;font-size:11px;font-weight:800;letter-spacing:.08em}.wb-intro h2{margin:5px 0 4px;font-size:28px;letter-spacing:.02em}.wb-sub{margin:0;color:#667085;font-size:13px}.wb-status{border:1px solid #d4dce6;background:#f8fbff;padding:9px 11px;color:#526b84;font-size:11px;white-space:nowrap}.wb-pulse{display:grid;grid-template-columns:130px 180px 1fr 1fr 180px;align-items:center;gap:14px;border:1px solid #d7e0ea;border-left:3px solid #52718d;padding:14px 10px;background:#f7fbff;font-size:12px}.wb-pulse span{font-weight:800}.wb-pulse b{font-family:monospace;font-size:12px}.wb-pulse i{height:3px;background:#c94d45}.wb-pulse i:nth-of-type(2){background:#23795a}.wb-pulse em{font-style:normal;color:#667085}.wb-tabs{display:flex;gap:20px;border-bottom:1px solid #d7e0ea;padding:15px 10px 0}.wb-tabs button{border:0;background:transparent;color:#667085;padding:0 0 12px;font-size:13px;font-weight:700;border-bottom:2px solid transparent}.wb-tabs button.on{color:#274c77;border-color:#52718d}.wb-tools{display:grid;grid-template-columns:1fr auto auto;gap:8px;padding:16px 0}.wb-tools label{display:flex;gap:8px;align-items:center;border:1px solid #cfd9e5;background:#fff;padding:0 11px}.wb-tools input{width:100%;border:0;outline:0;padding:11px 0;font:inherit}.wb-tools button,.wb-filter-panel button{border:1px solid #cfd9e5;background:#fff;padding:9px 12px;color:#344054;font:inherit;font-size:12px}.wb-tools button:hover,.wb-filter-panel button.on{border-color:#52718d;color:#274c77;background:#f1f7fc}.wb-filter-panel{display:flex;gap:24px;margin:-8px 0 12px;padding:12px;border:1px solid #d9e3ed;background:#f7faff;font-size:12px}.wb-filter-panel div{display:flex;align-items:center;gap:6px;flex-wrap:wrap}.wb-filter-panel b{margin-right:5px;color:#526b84}.wb-filter-panel button{padding:5px 9px}.wb-meta{display:flex;justify-content:space-between;gap:12px;padding:7px 0 10px;color:#667085;font-size:11px}.wb-meta b{color:#1d2939}.wb-table{border:1px solid #d7e0ea;background:#fff;border-radius:12px;overflow:hidden}.wb-head,.wb-row{display:grid;grid-template-columns:minmax(190px,2fr) minmax(110px,1fr) minmax(110px,1fr) minmax(120px,1fr) minmax(145px,1.25fr) 22px;gap:10px;align-items:center;padding:12px 14px}.wb-head{background:#f3f7fb;border-bottom:1px solid #d7e0ea;color:#526b84;font-size:11px}.wb-head button{border:0;background:transparent;color:inherit;text-align:left;font:inherit;font-weight:800;padding:0}.wb-head button.on{color:#274c77}.wb-row{border-bottom:1px solid #edf1f5;text-align:left;cursor:pointer;background:#fff}.wb-row:hover{background:#f7fbff;box-shadow:inset 3px 0 #52718d}.wb-name{display:block;font-weight:800;font-size:19px;line-height:1.35;color:#182b3e}.wb-code,.wb-small{display:block;color:#66788a;font-size:13px;font-weight:700;line-height:1.35;margin-top:3px}.wb-industry{display:inline-flex;align-items:center;margin-top:6px;padding:3px 7px;border:1px solid #cad8e6;border-radius:999px;background:#f4f8fc;color:#41617e;font-size:11px;font-weight:800;line-height:1.25}.wb-mobile-sort{display:none;align-items:center;gap:6px;margin:-4px 0 12px;color:#526b84;font-size:12px;font-weight:800}.wb-mobile-sort button{border:1px solid #cfd9e5;background:#fff;border-radius:6px;padding:6px 10px;color:#526b84;font:inherit;font-size:11px}.wb-mobile-sort button.on{border-color:#52718d;background:#edf5fb;color:#274c77}.wb-turning-breakout{border-left:3px solid #9a5b17;background:#fffaf3}.wb-turning-note{margin:2px 0 8px;color:#667085;font-size:11px;line-height:1.5}.wb-turning-flow{display:inline-flex;margin-top:5px;padding:3px 6px;border-radius:5px;font-size:10px;font-weight:800;line-height:1.25}.wb-turning-flow.sell_to_buy,.wb-turning-flow.buying_strength{background:#fceceb;color:#D93025}.wb-turning-flow.buy_to_sell,.wb-turning-flow.selling_strength{background:#e9f6ef;color:#0B8F55}.wb-turning-flow.unknown{background:#eef2f6;color:#667085}.wb-num{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-weight:800}.wb-up{color:#D93025}.wb-down{color:#0B8F55}.wb-flat{color:#7b8795}.wb-tag{display:inline-block;font-size:10px;padding:3px 5px;background:#edf3f8;color:#345673;margin-right:5px}.wb-tag.ETF{background:#e8f4ed;color:#227052}.wb-tag.雷達{background:#e8f5f5;color:#256d6c}.wb-tag.轉折{background:#f0ebf8;color:#674d8c}.wb-tag.籌碼{background:#fff0df;color:#9a5b17}.wb-skeleton{height:54px;margin:0 14px;border-bottom:1px solid #edf1f5;background:linear-gradient(90deg,#fff 20%,#f2f6fa 45%,#fff 70%);background-size:220% 100%;animation:wbscan 1.1s linear infinite}@keyframes wbscan{to{background-position:-120% 0}}.wb-review-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;padding:14px}.wb-review-card{border:1px solid #d7e0ea;background:#fff;border-radius:10px;padding:14px}.wb-review-card h3{margin:0 0 5px;font-size:18px}.wb-review-card h3 small{font-size:11px;color:#667085;font-weight:700}.wb-review-card p{margin:0 0 10px;color:#667085;font-size:12px}.wb-review-recent{margin-top:10px;border-top:1px solid #edf1f5}.wb-review-recent summary{padding:10px 0 5px;cursor:pointer;color:#345673;font-size:12px;font-weight:800}.wb-review-recent ul{margin:0;padding:0;list-style:none}.wb-review-recent li{padding:7px 0;border-top:1px solid #edf1f5;font-size:12px;font-weight:700}.wb-review-recent li small{display:block;margin-top:2px;color:#667085;font-weight:400}.wb-review-row{display:grid;grid-template-columns:1.1fr 1fr 1fr;gap:8px;padding:10px 0;border-top:1px solid #edf1f5;font-size:12px}.wb-review-row b{display:block;font-family:ui-monospace,monospace}.wb-review-recent{margin-top:12px;padding-top:10px;border-top:1px solid #edf1f5;font-size:12px}.wb-review-recent>b{display:block;color:#344054}.wb-review-recent ul{margin:7px 0 0;padding:0;list-style:none}.wb-review-recent li{display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-top:1px solid #f0f3f6}.wb-review-recent li span{color:#667085;font-size:11px;text-align:right}.wb-disclaimer{margin:12px 0;color:#7b8795;font-size:11px;line-height:1.55}.wb-mask{position:fixed;inset:0;background:rgba(23,42,58,.22);z-index:1000};.wb-mask{touch-action:none}.wb-drawer{position:fixed;z-index:1001;right:0;top:0;bottom:0;width:min(430px,92vw);padding:22px;background:#fff;box-shadow:-12px 0 32px rgba(23,42,58,.16);transform:translateX(110%);transition:transform .2s cubic-bezier(.22,.8,.26,1);overflow:auto}.wb-drawer.open{transform:translateX(0)}.wb-drawer>button{float:right;border:0;background:transparent;font-size:26px;color:#526b84}.wb-detail h3{margin:5px 0;font-size:25px}.wb-detail p{color:#667085;font-size:12px}.wb-detail-grid{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:#dbe4ec;margin:18px 0}.wb-detail-grid div{background:#f9fbfd;padding:11px}.wb-detail-grid small{display:block;color:#7b8795}.wb-detail-grid b{display:block;margin-top:5px;font-family:ui-monospace,monospace}.wb-facts{padding:0;margin:0;list-style:none}.wb-facts li{border-top:1px solid #e4ebf1;padding:10px 0;font-size:12px;line-height:1.55}@media(max-width:620px){.wb-intro{display:block}.wb-status{display:inline-block;margin-top:12px}.wb-pulse{grid-template-columns:1fr 1fr;padding:12px}.wb-pulse i{grid-column:span 1}.wb-pulse em{grid-column:1/-1;border-top:1px solid #d7e0ea;padding-top:8px}.wb-tabs{gap:14px;overflow:auto}.wb-tools{grid-template-columns:1fr auto}.wb-tools label{grid-column:1/-1}.wb-filter-panel{display:block}.wb-filter-panel div+div{margin-top:10px}.wb-meta{display:block}.wb-meta span{display:block;margin-top:4px}.wb-head{display:none}.wb-row{grid-template-columns:1.6fr 1fr 1fr 18px;gap:8px;padding:12px}.wb-row .wb-institutional,.wb-row .wb-signal{display:none}.wb-mobile-sort{display:flex}.wb-row .wb-name{font-size:18px}.wb-row .wb-code{font-size:13px}.wb-row .wb-industry{font-size:11px}.wb-row .wb-tag{font-size:10px}.wb-review-grid{grid-template-columns:1fr;padding:10px}.wb-drawer{width:100%;}.wb-detail-grid{grid-template-columns:1fr 1fr}}\n\n.wb-asset-tabs{display:flex;gap:8px;margin:16px 0 4px;border-bottom:1px solid #d7e0ea}.wb-asset-tabs button{border:1px solid #cfd9e5;border-bottom:0;border-radius:8px 8px 0 0;background:#fff;padding:10px 18px;color:#526b84;font:inherit;font-weight:800}.wb-asset-tabs button.on{background:#edf5fb;border-color:#52718d;color:#274c77}.wb-rich-row{min-height:155px}.wb-row-main{min-width:0}.wb-score-block,.wb-price-block{display:flex;flex-direction:column;gap:5px}.wb-score{font-size:27px;color:#1d2939}.wb-score small{font-size:11px;color:#667085;margin-left:4px}.wb-score-parts,.wb-fact-line{display:block;color:#667085;font-size:11px;line-height:1.5;overflow-wrap:anywhere}.wb-breakout{display:inline-block;margin:5px 5px 0 0;padding:3px 7px;border:1px solid #8a6a35;border-radius:4px;background:#fffaf0;color:#72541e;font-size:11px;font-weight:800}.wb-high-status{display:inline-block;margin:5px 5px 0 0;padding:3px 7px;border:1px solid #52718d;border-radius:4px;background:#edf5fb;color:#274c77;font-size:11px;font-weight:800}.wb-holding-row{min-height:110px;align-items:center}.wb-holding-shares{display:flex;flex-direction:column;gap:5px;align-items:flex-end}.wb-holding-shares b{font-size:18px;color:#344054}.wb-holding-shares small{font-size:11px;color:#667085}.wb-holding-row .wb-fact-line{margin-top:8px}.wb-chip-group,.wb-turning-group{margin:12px 0;padding:12px;border:1px solid #d7e0ea;border-radius:12px;background:#f9fbfd}.wb-chip-group h3,.wb-turning-group h3{margin:0 0 7px;font-size:17px;color:#1d2939}.wb-chip-group h3 small,.wb-turning-group h3 small{font-size:11px;color:#667085;font-weight:600}.wb-turning-buy{border-left:4px solid #23795a}.wb-turning-sell{border-left:4px solid #b42318}.wb-turning-invalid{border-left:4px solid #b4a78d;background:#fffdf5}.wb-empty{padding:22px;color:#667085}.wb-tag.持股{background:#f5e8df;color:#85513a}.wb-rank-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1px;background:#ded7cc}.wb-rank-card{background:#FFFFFF;padding:18px}.wb-rank-card small,.wb-rank-card em{display:block;color:#857d71;font-size:11px;font-style:normal}.wb-rank-card b{display:block;font-family:ui-monospace,monospace;font-size:27px;margin:7px 0}.wb-rank-card span{font-size:12px;font-weight:800}@media(max-width:620px){.wb-rank-grid{grid-template-columns:1fr}}\n.wb-rich-row{align-items:start}.wb-rich-row .wb-row-main{grid-column:1 / span 2}.wb-rich-row .wb-score-block,.wb-rich-row .wb-price-block{align-self:start}.wb-rich-row .wb-institutional,.wb-rich-row .wb-signal{display:flex;flex-direction:column;gap:4px;color:#344054}.wb-rich-row .wb-institutional small,.wb-rich-row .wb-signal small{font-size:11px;color:#667085}.wb-radar-rank{display:inline-block;margin:0 7px 5px 0;padding:4px 8px;border-radius:5px;background:#e8f5f5;color:#256d6c;font-size:14px;font-weight:900;line-height:1.25}.wb-radar-rule{font-size:13px;color:#526b84}.wb-chip-row{grid-template-columns:minmax(240px,2fr) minmax(130px,1fr) minmax(130px,1fr) 22px;gap:12px;align-items:center;min-height:144px}.wb-chip-note,.wb-chip-split{display:block;margin-top:8px;color:#526b84;font-size:14px;line-height:1.55;overflow-wrap:anywhere}.wb-chip-split{font-weight:800;color:#344054}.wb-chip-amount,.wb-chip-meta{display:flex;flex-direction:column;gap:6px;color:#344054}.wb-chip-amount b{font-family:ui-monospace,monospace;font-size:20px}.wb-chip-meta b{font-size:14px}.wb-chip-amount small,.wb-chip-meta small{font-size:12px;color:#667085}.wb-turning-row{grid-template-columns:minmax(280px,2fr) minmax(110px,1fr) 22px;gap:14px;align-items:start;min-height:170px}.wb-turning-reason{margin:10px 0 7px;padding:8px 10px;border-left:3px solid #7b619b;background:#faf8fd;color:#344054;font-size:14px;font-weight:600;line-height:1.55}.wb-turning-reason b{display:block;margin-bottom:2px;color:#674d8c;font-size:12px}.wb-turning-fact{display:block;margin-top:5px;color:#526b84;font-size:13px;line-height:1.5;overflow-wrap:anywhere}.wb-turning-reasons{margin:8px 0 0;padding-left:18px;color:#667085;font-size:12px;line-height:1.55}.wb-turning-price{display:flex;flex-direction:column;gap:5px;align-items:flex-end}.wb-turning-price b{font-family:ui-monospace,monospace;font-size:21px;color:#1d2939}.wb-chip-group .wb-rich-row{border:0;border-top:1px solid #e8edf2}.wb-turning-group .wb-rich-row{border:0;border-top:1px solid #e8edf2}.wb-turning-group .wb-row-main{grid-column:1 / span 2}.wb-turning-group .wb-score-block{display:none}.wb-turning-group .wb-price-block{grid-column:3}.wb-turning-group .wb-institutional,.wb-turning-group .wb-signal{display:none}\n@media(max-width:620px){.wb-rich-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;padding:14px 10px}.wb-chip-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;padding:16px 12px}.wb-chip-row .wb-row-main{grid-column:1/-1}.wb-chip-row .wb-chip-amount{grid-column:1}.wb-chip-row .wb-chip-meta{grid-column:2;text-align:right}.wb-chip-row .wb-chip-note,.wb-chip-row .wb-chip-split{font-size:15px}.wb-chip-row .wb-name{font-size:27px}.wb-turning-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;padding:15px 12px}.wb-turning-row .wb-row-main{grid-column:1/-1}.wb-turning-row .wb-turning-price{grid-column:2;grid-row:2;align-self:start}.wb-turning-reason{font-size:15px}.wb-turning-fact{font-size:14px}.wb-rich-row .wb-row-main{grid-column:1/-1}.wb-rich-row .wb-score-block,.wb-rich-row .wb-price-block,.wb-rich-row .wb-institutional,.wb-rich-row .wb-signal{display:flex;grid-column:auto}.wb-rich-row .wb-score-block{grid-column:1}.wb-rich-row .wb-price-block{grid-column:2}.wb-rich-row .wb-institutional{grid-column:1}.wb-rich-row .wb-signal{grid-column:2}.wb-turning-group .wb-rich-row .wb-institutional,.wb-turning-group .wb-rich-row .wb-signal{display:none}.wb-turning-group .wb-rich-row .wb-price-block{grid-column:2}.wb-name{font-size:21px}}\n.wb-etf-period{margin:18px 0 26px;border:1px solid #b9cad8;border-radius:12px;overflow:hidden;background:#fff}.wb-etf-period>h3{display:flex;align-items:baseline;gap:10px;margin:0;padding:15px 16px;border-bottom:2px solid #405d77;background:#edf5fb;color:#1d3348;font-size:24px;font-weight:900;line-height:1.2}.wb-etf-period>h3 small{font-size:13px;color:#526b84;font-weight:800}.wb-etf-category{padding:14px 14px 0}.wb-etf-category h4{margin:0 0 8px;color:#344054;font-size:18px;font-weight:900}.wb-etf-category h4 small{font-size:12px;color:#667085;font-weight:800}.wb-etf-row{display:block;min-height:0;padding:16px;border:0;border-top:1px solid #dfe8ef;background:#fff}.wb-etf-row:hover{background:#f7fbff;box-shadow:inset 3px 0 #52718d}.wb-etf-top{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}.wb-etf-title{display:block;min-width:0}.wb-etf-title .wb-name{display:inline;font-size:22px}.wb-etf-score{text-align:right;white-space:nowrap}.wb-etf-score small,.wb-etf-metric small,.wb-etf-comment small{display:block;color:#667085;font-size:12px;font-weight:700}.wb-etf-score b{display:block;color:#1d2939;font-family:ui-monospace,monospace;font-size:25px;font-weight:900}.wb-etf-score b em{font-family:inherit;font-size:12px;font-style:normal;color:#667085}.wb-etf-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:12px}.wb-etf-metric{padding:9px 10px;border-left:3px solid #b7c8d8;background:#f7fafc}.wb-etf-metric b{display:block;margin-top:3px;font-size:16px;line-height:1.3}.wb-etf-comment{margin:12px 0 0;padding:10px 11px;border-left:3px solid #52718d;background:#f6faff;color:#344054;font-size:15px;font-weight:700;line-height:1.55}.wb-etf-breakdown{display:block;margin-top:9px;padding:7px 9px;background:#F9F9FB;border-radius:6px;color:#667085;font-size:12px;font-weight:700;line-height:1.6}.wb-etf-period-note{display:block;margin-top:8px;color:#667085;font-size:12px;font-weight:700}.wb-result-more{display:block;margin:0;background:#f8fbfd;border-top:1px solid #d7e0ea}.wb-result-more summary{cursor:pointer;padding:14px 16px;color:#274c77;font-size:15px;font-weight:900}.wb-result-more[open] summary{border-bottom:1px solid #d7e0ea}@media(max-width:620px){.wb-etf-period{margin:14px 0 22px;border-radius:10px}.wb-etf-period>h3{padding:15px 14px;font-size:25px}.wb-etf-category{padding:14px 0 0}.wb-etf-category h4{padding:0 14px;font-size:20px}.wb-etf-row{padding:16px 14px}.wb-etf-title .wb-name{font-size:27px}.wb-etf-score b{font-size:25px}.wb-etf-metrics{grid-template-columns:1fr 1fr}.wb-etf-metric:last-child:nth-child(odd){grid-column:1/-1}.wb-etf-metric b{font-size:17px}.wb-etf-comment{font-size:16px}.wb-result-more summary{padding:16px;font-size:16px}}\n.wb-turning-confirmed{border-left:4px solid #405d77}.wb-turning-observing{border-left:4px solid #b7791f;background:#fffdf7}.wb-turning-invalid{border-left:4px solid #7d8792;background:#f5f6f7}.wb-turning-flow.buy_to_sell,.wb-turning-flow.selling_strength{background:#e9f6ef;color:#0B8F55}.wb-turning-flow.sell_to_buy,.wb-turning-flow.buying_strength{background:#fceceb;color:#D93025}.wb-turning-flow.invalid{background:#eceff2;color:#525f6b}.wb-turning-failure-reason{border-left-color:#687482;background:#f0f2f4}.wb-row-wrap{border-bottom:1px solid #edf1f5}.wb-row-wrap .wb-row{border-bottom:0}.wb-chip-inline{padding:0 14px 9px;background:#fff}.wb-chip-inline>summary{cursor:pointer;color:#345673;font-size:11.5px;font-weight:800;padding:4px 0;list-style:none}.wb-chip-inline>summary::-webkit-details-marker{display:none}.wb-chip-inline>summary::before{content:\'▸ \';color:#7b8795}.wb-chip-inline[open]>summary::before{content:\'▾ \'}.wb-chip-inline>summary small{color:#7b8795;font-weight:400}.wb-chip-inline-body{margin-top:8px;font-size:12px;color:#344054}.wb-chip-dist{margin:16px 0 4px;border-top:1px solid #e4ebf1;padding-top:12px}.wb-chip-dist>summary{cursor:pointer;font-size:13px;font-weight:800;color:#274c77}.wb-chip-dist>summary small{color:#7b8795;font-weight:400}.wb-chip-dist-body{margin-top:10px;font-size:12px;color:#344054}.wb-chip-dist-hint{color:#7b8795;font-size:11px}.chip-head b{font-size:17px}.chip-head .sub{display:block;color:#7b8795;font-size:11px;margin-top:2px}.chip-summary{margin:9px 0 11px;padding:8px 10px;background:#f4f8fc;border-radius:6px;color:#41617e;font-size:11.5px;line-height:1.6}.chip-row{display:grid;grid-template-columns:96px 1fr 46px;gap:7px;align-items:center;padding:3px 0;font-size:11px}.chip-price{color:#667085;font-family:ui-monospace,monospace}.chip-bar{background:#eef2f6;height:13px;border-radius:3px;overflow:hidden}.chip-bar i{display:block;height:100%}.chip-pct{text-align:right;font-family:ui-monospace,monospace;color:#344054}.chip-tag{color:#9a5b17;font-weight:800;font-size:10px}.chip-note{margin-top:11px;color:#7b8795;font-size:10.5px;line-height:1.6}.wb-chip-direction{display:inline-flex;align-items:center;margin-top:7px;padding:4px 8px;border-radius:5px;font-size:13px;font-weight:900;line-height:1.25}.wb-chip-direction.chip-buy-to-sell{background:#e9f6ef;color:#0B8F55}.wb-chip-direction.chip-sell-to-buy{background:#fceceb;color:#D93025}.wb-chip-direction.chip-neutral{background:#eef2f6;color:#526b84}.wb-review-loading{display:flex;flex-direction:column;gap:5px;margin:14px;padding:16px;border-left:4px solid #52718d;background:#f4f9fd;color:#344054}.wb-review-loading b{font-size:16px}.wb-review-loading span{font-size:13px;line-height:1.5;color:#526b84}.wb-drawer{top:calc(68px + env(safe-area-inset-top,0px));padding:16px 22px 22px;padding-bottom:calc(22px + env(safe-area-inset-bottom,0px));overscroll-behavior:contain}.wb-drawer-actions{display:flex;align-items:center;justify-content:space-between;gap:10px;position:sticky;top:0;z-index:3;margin:0 -22px 14px;padding:12px 22px;min-height:50px;background:#fff;border-bottom:1px solid #d7e0ea;box-shadow:0 2px 8px rgba(23,42,58,.06);touch-action:manipulation}.wb-drawer-actions #wb-back{border:0;background:transparent;color:#274c77;font:inherit;font-size:15px;font-weight:900;padding:8px 0;min-height:40px}.wb-drawer-actions #wb-close{float:none;border:0;background:transparent;font-size:28px;line-height:1;color:#526b84;padding:6px;min-width:40px;min-height:40px;touch-action:manipulation}@media(max-width:620px){.wb-drawer{top:calc(64px + env(safe-area-inset-top,0px));width:100%;padding:14px 16px 24px;padding-bottom:calc(24px + env(safe-area-inset-bottom,0px))}.wb-drawer-actions{top:0;margin:0 -16px 14px;padding:12px 16px;min-height:52px}.wb-drawer h3{font-size:24px;line-height:1.3}.wb-turning-group h3{font-size:22px;font-weight:900}.wb-turning-group h3 small{font-size:14px}.wb-chip-direction{font-size:15px}}\n\n.wb-turning-row{display:grid;grid-template-columns:minmax(0,1fr) 22px;gap:10px;align-items:start;min-height:0}.wb-turning-card{display:block;min-width:0}.wb-turning-top{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}.wb-turning-title{display:block;min-width:0}.wb-turning-title .wb-name{margin-top:2px}.wb-turning-price{flex:0 0 auto;display:flex;flex-direction:column;align-items:flex-end;gap:3px}.wb-turning-price b{font-family:ui-monospace,monospace;font-size:22px;color:#1d2939}.wb-row-chevron{align-self:center;color:#667085;font-size:22px}.wb-turning-facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:11px}.wb-turning-facts>span{min-width:0;padding:8px 10px;border-left:3px solid #b7c8d8;background:#f7fafc}.wb-turning-facts small{display:block;color:#667085;font-size:11px;font-weight:800}.wb-turning-facts b{display:block;margin-top:3px;color:#344054;font-size:14px;line-height:1.45;overflow-wrap:anywhere}.wb-turning-reason{margin:11px 0 0;padding:10px 12px;border-left:3px solid #7b619b;background:#faf8fd;color:#344054;font-size:15px;line-height:1.65}.wb-turning-reason b,.wb-turning-reason span{display:block}.wb-turning-reason b{margin-bottom:4px;color:#674d8c;font-size:12px}.wb-turning-reasons{display:block;margin:9px 0 0;padding:0;list-style:none;color:#526b84;font-size:14px;line-height:1.6}.wb-turning-reasons li{display:block;padding:6px 10px;border-top:1px solid #edf1f5;overflow-wrap:anywhere}.wb-turning-reasons-title{font-weight:900;color:#344054;background:#f8fafc}.wb-turning-judgement{background:#faf8fd}.wb-turning-inst-lines{margin-top:10px}.wb-turning-inst-line{padding:10px 0;border-top:1px solid #e6e3ec}.wb-turning-inst-line:first-child{border-top:0;padding-top:0}.wb-turning-inst-line strong,.wb-turning-inst-total strong{display:block;color:#1d2939;font-size:18px;font-weight:900;line-height:1.25}.wb-turning-inst-line span,.wb-turning-inst-total span{display:block;margin-top:4px;color:#344054;font-size:15px;font-weight:700;line-height:1.65}.wb-turning-inst-total{margin-top:10px;padding:10px 11px;border-left:4px solid #52718d;background:#f4f8fc}.wb-turning-inst-total i{font-style:normal;color:#7b8795}.wb-inst-buy{color:#D93025;font-style:normal;font-weight:900}.wb-inst-sell{color:#0B8F55;font-style:normal;font-weight:900}.wb-etf-row{min-width:0;max-width:100%;overflow:hidden}.wb-etf-period-title{display:block;margin-bottom:10px;color:#526b84;font-size:13px;font-weight:900;line-height:1.45;overflow-wrap:anywhere}.wb-etf-top{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:12px;align-items:start}.wb-etf-title{min-width:0}.wb-etf-title .wb-name{display:block;margin-top:6px;overflow-wrap:anywhere;word-break:normal}.wb-etf-score{min-width:78px}.wb-etf-score small{white-space:nowrap}.wb-etf-score b{white-space:nowrap}.wb-review-horizon{margin-top:11px;padding-top:11px;border-top:1px solid #edf1f5}.wb-review-horizon header{display:flex;justify-content:space-between;gap:8px;align-items:baseline}.wb-review-horizon header>b{font-size:14px}.wb-review-horizon header small{color:#667085;font-size:11px;font-weight:700}.wb-review-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;margin-top:8px}.wb-review-metric{min-width:0;padding:8px;border-left:3px solid #b7c8d8;background:#f7fafc}.wb-review-metric small,.wb-review-metric em{display:block;color:#667085;font-size:10px;font-style:normal;line-height:1.4}.wb-review-metric b{display:block;margin:3px 0 2px;font-family:ui-monospace,monospace;font-size:15px;overflow-wrap:anywhere}.wb-review-samples{margin-top:12px;border-top:1px solid #edf1f5;padding-top:10px}.wb-review-samples>b{display:block;color:#344054;font-size:12px;margin-bottom:4px}.wb-review-sample{display:grid;grid-template-columns:minmax(110px,1.4fr) repeat(3,minmax(65px,1fr));gap:7px;align-items:center;border-top:1px solid #edf1f5;padding:8px 0;font-size:11px}.wb-review-sample>div{min-width:0}.wb-review-sample b{display:block;font-family:ui-monospace,monospace;font-size:12px;overflow-wrap:anywhere}.wb-review-sample small{display:block;color:#667085;font-size:10px;line-height:1.35}.wb-review-sample span{text-align:right;min-width:0}@media(max-width:620px){.wb-turning-row{display:grid;grid-template-columns:minmax(0,1fr) 18px;gap:7px;padding:14px 12px}.wb-turning-title .wb-name{font-size:22px}.wb-turning-facts{grid-template-columns:1fr;gap:6px}.wb-turning-facts>span{padding:8px 9px}.wb-turning-facts b{font-size:15px}.wb-turning-reason{font-size:16px;line-height:1.6}.wb-turning-reasons{font-size:15px}.wb-turning-inst-line strong,.wb-turning-inst-total strong{font-size:21px}.wb-turning-inst-line span,.wb-turning-inst-total span{font-size:16px;line-height:1.7}.wb-etf-period-title{font-size:14px;margin-bottom:9px}.wb-etf-top{gap:9px}.wb-etf-title .wb-name{font-size:22px;line-height:1.35}.wb-etf-score{min-width:72px}.wb-etf-score b{font-size:27px}.wb-etf-metrics{grid-template-columns:1fr;gap:6px}.wb-etf-metric{min-width:0}.wb-etf-metric:last-child:nth-child(odd){grid-column:auto}.wb-review-horizon header{display:block}.wb-review-horizon header small{display:block;margin-top:2px}.wb-review-metrics{grid-template-columns:1fr;gap:6px}.wb-review-metric{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:baseline;gap:4px 8px;padding:9px}.wb-review-metric small{grid-column:1}.wb-review-metric b{grid-column:2;grid-row:1 / span 2;text-align:right;font-size:16px}.wb-review-metric em{grid-column:1}.wb-review-sample{grid-template-columns:1fr 1fr;gap:5px 8px;padding:10px 0}.wb-review-sample>div{grid-column:1/-1}.wb-review-sample span{display:grid;grid-template-columns:1fr auto;gap:4px;text-align:left}.wb-review-sample span small{align-self:center}.wb-review-sample span b{text-align:right;font-size:13px}}\n\n\n.wb-review-extremes{margin:12px 0;padding:11px;border:1px solid #d7e0ea;border-radius:8px;background:#fbfdff}.wb-review-extremes>b{display:block;margin-bottom:8px;color:#344054;font-size:13px;font-weight:900}.wb-review-extremes>div{display:grid;grid-template-columns:1fr 1fr;gap:8px}.wb-review-extreme{min-width:0;padding:9px 10px;border-left:4px solid #b7c8d8;background:#f7fafc}.wb-review-extreme.best{border-left-color:#D93025;background:#fff7f6}.wb-review-extreme.worst{border-left-color:#0B8F55;background:#f4fbf7}.wb-review-extreme small,.wb-review-extreme b{display:block}.wb-review-extreme small{color:#667085;font-size:11px;font-weight:800}.wb-review-extreme b{margin-top:3px;color:#344054;font-size:14px;overflow-wrap:anywhere}.wb-review-extreme strong{display:block;margin-top:4px;font-family:ui-monospace,monospace;font-size:18px}.wb-review-samples>b small{margin-left:5px;color:#667085;font-size:10px;font-weight:700}.wb-review-more{display:block;margin-top:2px;border-top:1px solid #edf1f5}.wb-review-more summary{cursor:pointer;padding:10px 0;color:#274c77;font-size:12px;font-weight:900}.wb-review-more[open] summary{border-bottom:1px solid #edf1f5}\n@media(max-width:620px){.wb-review-extremes{padding:10px}.wb-review-extremes>div{grid-template-columns:1fr;gap:6px}.wb-review-extreme{display:grid;grid-template-columns:1fr auto;gap:3px 8px;align-items:center}.wb-review-extreme small{grid-column:1}.wb-review-extreme b{grid-column:1;margin-top:0;font-size:15px}.wb-review-extreme strong{grid-column:2;grid-row:1 / span 2;margin:0;font-size:18px;text-align:right}.wb-review-more summary{padding:12px 0;font-size:14px}}\n\n/* V15：選股工作台視覺升級——保留原本結構，只提高金融資訊層級與可讀性 */\n.wb-shell{--wb-navy:#183b5c;--wb-blue:#3e78a6;--wb-line:#d9e4ee;--wb-bg:#f3f7fb;}\n.wb-intro{padding:8px 0 18px;border-bottom:0;position:relative}.wb-intro:after{content:"";position:absolute;left:0;right:0;bottom:0;height:3px;background:linear-gradient(90deg,#294f70,#78a9cb,transparent);border-radius:3px}\n.wb-intro h2{color:var(--wb-navy);font-size:30px;letter-spacing:-.02em}.wb-sub{line-height:1.6}.wb-status{border-radius:10px;box-shadow:0 4px 12px rgba(34,69,98,.06)}\n.wb-pulse{border-radius:13px;background:linear-gradient(135deg,#f8fbfe,#eef5fa);box-shadow:0 5px 16px rgba(34,69,98,.05);border-color:#d6e2ec}\n.wb-tabs{gap:8px;padding:13px 4px 0;border-bottom:1px solid #d5e0ea}.wb-tabs button{padding:9px 13px 11px;border-radius:8px 8px 0 0}.wb-tabs button.on{background:#edf5fb;color:#183f61;border-bottom-color:#3e78a6}\n.wb-tools{padding:14px 0}.wb-tools label{border-radius:11px;box-shadow:0 3px 10px rgba(35,69,96,.04)}.wb-tools button,.wb-filter-panel button{border-radius:9px}\n.wb-table{border-radius:15px;box-shadow:0 8px 24px rgba(34,69,98,.06);border-color:#d6e2ec}.wb-head{background:linear-gradient(180deg,#f6f9fc,#eef4f8);padding-top:13px;padding-bottom:13px}.wb-row{min-height:118px;transition:transform .12s cubic-bezier(.22,.8,.26,1),box-shadow .12s cubic-bezier(.22,.8,.26,1),background .12s cubic-bezier(.22,.8,.26,1)}.wb-row:hover{background:#f8fbfe;box-shadow:inset 4px 0 #4d80a7,0 2px 8px rgba(45,79,106,.05)}.wb-row:active{transform:scale(.995);background:#edf5fb}\n.wb-rich-row{min-height:165px}.wb-name{font-size:20px;color:#173c5d}.wb-score{font-size:25px;color:#173c5d}.wb-score-block,.wb-price-block{padding:3px 0}.wb-up{color:#c93636!important}.wb-down{color:#168153!important}.wb-flat{color:#738195!important}\n.wb-score-change-panel{box-shadow:0 7px 22px rgba(35,73,103,.08)!important}.wb-score-change-head{background:linear-gradient(135deg,#edf5fb,#f8fbfe)!important}\n.wb-drawer{padding:20px 20px 30px}.wb-drawer.open{box-shadow:-18px 0 40px rgba(22,52,77,.18)}\n@media(max-width:620px){.wb-shell{margin-top:10px}.wb-intro h2{font-size:26px}.wb-tabs{gap:5px}.wb-tabs button{padding:8px 10px 10px;font-size:12px}.wb-row{border-radius:0}.wb-table{border-radius:13px}.wb-rich-row{min-height:150px}}\n\n.wb-etf-category-tabs{display:flex;gap:8px;padding:12px 14px;overflow-x:auto;overscroll-behavior-x:contain;border-bottom:1px solid #dfe8ef;background:#fff;scrollbar-width:none}.wb-etf-category-tabs::-webkit-scrollbar{display:none}.wb-etf-category-tab{flex:0 0 auto;border:1px solid #b9cad8;border-radius:9px;background:#fff;color:#526b84;padding:9px 12px;font-size:14px;font-weight:900;white-space:nowrap}.wb-etf-category-tab.active{border-color:#405d77;background:#edf5fb;color:#1d496c;box-shadow:inset 0 -2px #405d77}.wb-etf-category[hidden]{display:none}@media(max-width:640px){.wb-etf-category-tabs{padding:11px 12px}.wb-etf-category-tab{padding:9px 11px;font-size:15px}}\n.wb-score-change-empty{padding:18px 14px 19px;background:#fff;text-align:center}.wb-score-change-empty b{display:block;color:#344054;font-size:12px}.wb-score-change-empty small{display:block;margin-top:6px;color:#7b8795;font-size:12px;line-height:1.55}\n/* V9：面板在 JS 初始化前也必須可見 */\n.wb-score-change-panel{display:block!important;visibility:visible!important;opacity:1!important}\n.wb-score-change-panel[hidden]{display:block!important}\n.wb-score-change-panel{margin:10px 0 14px;border:1px solid #d7e2ec;border-radius:13px;background:#fff;overflow:hidden;box-shadow:0 4px 14px rgba(39,76,119,.06)}.wb-score-change-head{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 14px;background:linear-gradient(135deg,#f5f9fd,#edf5fb);border-bottom:1px solid #dfe8ef}.wb-score-change-head>div{display:flex;align-items:center;gap:8px}.wb-score-change-head span{font-size:14px;font-weight:900;color:#244a6c}.wb-score-change-head b{font-size:10px;padding:3px 7px;border-radius:999px;background:#e2edf6;color:#45647e}.wb-score-change-head small{font-size:9.5px;color:#7a8a99}.wb-score-change-list{display:flex;flex-direction:column}.wb-score-change-row{display:grid;grid-template-columns:minmax(0,1fr) auto 20px;align-items:center;gap:10px;width:100%;border:0;border-bottom:1px solid #edf1f5;background:#fff;text-align:left;padding:11px 13px;cursor:pointer}.wb-score-change-row:last-child{border-bottom:0}.wb-score-change-row:hover{background:#f7fbff}.wb-score-change-name{min-width:0}.wb-score-change-name b{display:block;color:#203b53;font-size:12px;line-height:1.35}.wb-score-change-name small{display:block;margin-top:3px;color:#7a8b9a;font-size:9.5px;line-height:1.45;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.wb-score-change-score{display:flex;align-items:center;gap:8px;white-space:nowrap}.wb-score-change-score b{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;color:#34536d;font-size:11px}.wb-score-change-score em{font-style:normal;font-family:ui-monospace,monospace;font-weight:900;font-size:10px}.wb-score-change-score em.up{color:#D93025}.wb-score-change-score em.down{color:#0B8F55}.wb-score-change-score em.flat{color:#7b8795}.wb-score-change-arrow{font-size:20px;color:#8a9aaa;text-align:right}@media(max-width:640px){.wb-score-change-head{align-items:flex-start;flex-direction:column;gap:4px}.wb-score-change-row{grid-template-columns:minmax(0,1fr) auto 15px;padding:11px 10px}.wb-score-change-name b{font-size:13px}.wb-score-change-name small{font-size:9px}.wb-score-change-score{display:flex;flex-direction:column;align-items:flex-end;gap:2px}}.wb-score-change-head-right{display:flex;align-items:center;gap:8px}.wb-score-change-head-right label{display:flex;align-items:center;gap:5px;color:#526b84;font-size:10px;font-weight:800}.wb-score-change-head-right select{border:1px solid #cfd9e5;border-radius:7px;background:#fff;color:#344054;padding:5px 7px;font:inherit;font-size:10px;outline:0}.wb-score-change-more{border-top:1px solid #dfe7ee;background:#fbfdff}.wb-score-change-more>summary{list-style:none;cursor:pointer;padding:11px 14px;color:#526b84;font-size:11px;font-weight:800}.wb-score-change-more>summary::-webkit-details-marker{display:none}.wb-score-change-more>summary:before{content:\'＋\';display:inline-block;margin-right:6px;color:#52718d}.wb-score-change-more[open]>summary:before{content:\'－\'}.wb-score-change-more>summary span{font-weight:600;color:#8491a0}.wb-score-change-more .wb-score-change-list{border-top:1px solid #edf1f5}.wb-score-change-more .wb-score-change-row:last-child{border-bottom:0}@media(max-width:640px){.wb-score-change-head-right{width:100%;justify-content:space-between}.wb-score-change-head-right select{max-width:145px}.wb-score-change-head-right small{font-size:9px}}.wb-d-loading{min-height:220px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:9px;color:#344054}.wb-d-loading b{font-size:17px}.wb-d-loading small{color:#7b8795;font-size:11px}.wb-d-loading-dot{width:28px;height:28px;border:3px solid #dbe7f1;border-top-color:#52718d;border-radius:50%;animation:wbdspin .75s linear infinite}@keyframes wbdspin{to{transform:rotate(360deg)}}\n/* 選股卡片內部詳情：外部工作台不改，只升級抽屜內容 */\n.wb-d-container{padding:4px 2px 30px}\n.wb-d-hero{margin:0 -4px 18px;padding:18px;border:1px solid #dbe4ec;border-radius:14px;background:linear-gradient(145deg,#f7fbff,#eef5fb);box-shadow:0 6px 18px rgba(39,76,119,.08)}\n.wb-d-hero-top{display:flex;justify-content:space-between;gap:14px;align-items:flex-start}\n.wb-d-label{display:inline-block;font-size:10px;font-weight:800;letter-spacing:.08em;color:#52708c;margin-bottom:5px}\n.wb-d-hero h3{margin:0!important;font-size:25px!important;line-height:1.2;color:#172b3f}\n.wb-d-hero h3 small{font-size:13px;color:#718096;font-weight:700}\n.wb-d-hero p{margin:6px 0 0!important;color:#66788a!important;font-size:12px!important}\n.wb-d-price{display:flex;align-items:baseline;gap:10px;margin-top:17px}\n.wb-d-price b{font-size:28px;font-family:ui-monospace,SFMono-Regular,monospace;color:#162c42}\n.wb-d-price span{font-size:14px;font-weight:800;color:#4b6b88}\n.wb-d-score{min-width:74px;text-align:center;border:1px solid #cad9e7;border-radius:12px;background:#fff;padding:8px 7px}\n.wb-d-score b{display:block;font-size:24px;line-height:1;font-family:ui-monospace,monospace;color:#234d74}\n.wb-d-score small{display:block;margin-top:5px;color:#718096;font-size:10px}\n.wb-d-rank{text-align:right}.wb-d-rank small{display:block;color:#718096;font-size:10px}.wb-d-rank b{font-size:28px;color:#234d74;font-family:ui-monospace,monospace}\n.wb-d-chip-signal{padding:7px 10px;border-radius:8px;font-size:12px;font-weight:800;background:#fff;border:1px solid #d5e0e9}\n.wb-d-chip-signal.chip-sell-to-buy{color:#19734a}.wb-d-chip-signal.chip-buy-to-sell{color:#a64a43}.wb-d-chip-signal.chip-neutral{color:#52677a}\n.wb-d-state{padding:7px 10px;border-radius:8px;font-size:12px;font-weight:800;background:#fff;border:1px solid #d5e0e9}\n.wb-d-state.good{color:#18794e}.wb-d-state.bad{color:#a84646}.wb-d-state.wait{color:#806b2e}\n.wb-d-section{margin:0 0 17px;padding:15px;border:1px solid #e0e7ee;border-radius:12px;background:#fff}\n.wb-d-section-head{margin-bottom:12px}.wb-d-section-head h4{margin:0;color:#213b54;font-size:15px}.wb-d-section-head small{display:block;margin-top:3px;color:#8491a0;font-size:10.5px}\n.wb-d-facts{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:#e1e8ee;border:1px solid #e1e8ee;border-radius:8px;overflow:hidden}\n.wb-d-fact{min-width:0;background:#f9fbfd;padding:10px 11px}.wb-d-fact small{display:block;color:#7a8998;font-size:10px}.wb-d-fact b{display:block;margin-top:4px;color:#263f55;font-size:12px;line-height:1.4;word-break:break-word}\n.wb-d-score-list{display:flex;flex-direction:column;gap:10px}.wb-d-score-row>div:first-child{display:flex;justify-content:space-between;font-size:11px;color:#536779}.wb-d-score-row b{font-family:ui-monospace,monospace;color:#244a6c}.wb-d-bar{height:7px;margin-top:5px;border-radius:99px;background:#e8eef3;overflow:hidden}.wb-d-bar i{display:block;height:100%;border-radius:99px;background:#4d789f}\n.wb-d-insight-grid{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin:12px 0 17px}.wb-d-insight-grid>div{padding:11px;border:1px solid #e0e7ee;border-radius:10px;background:#fbfcfd}.wb-d-insight-grid small{display:block;color:#8491a0;font-size:10px}.wb-d-insight-grid b{display:block;margin-top:4px;color:#244a6c;font-size:13px}.wb-d-insight-grid span{display:block;margin-top:3px;color:#697b8c;font-size:11px}\n.wb-d-inst-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.wb-d-inst-grid .wb-d-fact{border:1px solid #e0e7ee;border-radius:9px;background:#f9fbfd}\n.wb-d-list{list-style:none;padding:0;margin:0}.wb-d-list li{position:relative;padding:9px 0 9px 16px;border-top:1px solid #edf1f4;color:#405467;font-size:12px;line-height:1.55}.wb-d-list li:first-child{border-top:0}.wb-d-list li:before{content:"";position:absolute;left:2px;top:16px;width:5px;height:5px;border-radius:50%;background:#6c8ba5}\n.wb-d-note{padding:11px 12px;border-radius:9px;background:#f5f8fb;color:#526779;font-size:12px;line-height:1.65}\n.wb-d-empty{padding:14px;border-radius:9px;background:#f7f9fb;color:#8a96a3;font-size:11px;text-align:center}\n@media(max-width:620px){.wb-d-hero{padding:15px;border-radius:12px}.wb-d-hero h3{font-size:22px!important}.wb-d-price b{font-size:25px}.wb-d-facts{grid-template-columns:1fr 1fr}.wb-d-inst-grid{grid-template-columns:1fr}.wb-d-section{padding:13px}.wb-d-insight-grid{gap:7px}}\n\n\n\n/* V10: 個股詳細頁 1~8 區塊，只升級抽屜內部，不改外部選股台 */\n.wb-d-hero-premium{background:linear-gradient(135deg,#163b5c,#285c82 58%,#3b7597);color:#fff;border:0;box-shadow:0 12px 28px rgba(24,61,91,.18)}\n.wb-d-hero-premium .wb-d-label{color:#d8edf9}.wb-d-hero-premium h3{color:#fff}.wb-d-hero-premium h3 small,.wb-d-hero-premium p,.wb-d-hero-meta{color:#d4e6f0}.wb-d-hero-premium .wb-d-score{background:rgba(255,255,255,.12);border-color:rgba(255,255,255,.22);backdrop-filter:blur(8px)}\n.wb-d-hero-premium .wb-d-score span,.wb-d-hero-premium .wb-d-score b{color:#fff}.wb-d-hero-premium .wb-d-price b{color:#fff}.wb-d-hero-premium .wb-d-price span{font-weight:900}.wb-d-hero-delta{display:block;margin-top:4px;font-size:11px;font-weight:900}.wb-d-hero-delta.up{color:#9af0c2}.wb-d-hero-delta.down{color:#ffb0b0}.wb-d-hero-delta.flat{color:#dbe8ef}\n.wb-d-factor-section{background:linear-gradient(180deg,#fff,#f8fbfd)}.wb-d-factor{margin:11px 0}.wb-d-factor>div:first-child{display:flex;justify-content:space-between;align-items:center;font-size:11px}.wb-d-factor>div:first-child span{font-weight:800;color:#405b70}.wb-d-factor>div:first-child b{font-family:ui-monospace,monospace;color:#274d69}.wb-d-factor-track{height:9px;background:#e9f0f4;border-radius:99px;overflow:hidden;margin-top:5px}.wb-d-factor-track i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#397aa0,#1f5477)}\n.wb-d-facts-compact{grid-template-columns:repeat(2,minmax(0,1fr))}.wb-d-empty-mini{padding:12px;border:1px dashed #d8e3ea;border-radius:10px;background:#f8fafb;color:#778895;font-size:11px;line-height:1.6}.wb-d-explain{display:grid;gap:8px}.wb-d-explain-item{padding:9px 10px;border:1px solid #e6edf2;border-radius:9px;background:#fbfcfd}.wb-d-explain-item b{display:block;font-size:10px;color:#4a6578}.wb-d-explain-item p{margin:3px 0 0;font-size:10.5px;line-height:1.55;color:#687a87;word-break:break-word}.wb-d-section{box-shadow:0 2px 9px rgba(30,61,82,.035)}.wb-d-metric-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;margin:10px 0}.wb-d-metric{padding:9px 10px;border:1px solid #e3eaf0;border-radius:9px;background:#f8fafc}.wb-d-metric small{display:block;color:#7b8795;font-size:10px}.wb-d-metric b{display:block;margin-top:3px;color:#294a63;font-size:13px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}.wb-d-metric-grid+.wb-d-why-highlight{margin-top:8px}@media(max-width:620px){.wb-d-metric-grid{grid-template-columns:1fr 1fr}}\n@media(max-width:620px){.wb-d-facts-compact{grid-template-columns:1fr 1fr}.wb-d-hero-premium h3{font-size:21px}.wb-d-hero-meta{font-size:9px}}\n.wb-score-validation{margin:0 0 17px;border:1px solid #d7e1ea;border-radius:12px;background:#fff;overflow:hidden}.wb-score-validation>summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:14px 15px;background:linear-gradient(135deg,#f7fbff,#eef5fb)}.wb-score-validation>summary::-webkit-details-marker{display:none}.wb-score-validation>summary span{display:flex;flex-direction:column;gap:3px}.wb-score-validation>summary b{font-size:15px;color:#213b54}.wb-score-validation>summary small{font-size:10.5px;color:#8491a0}.wb-score-validation>summary em{font-style:normal;font-size:10px;font-weight:800;color:#52708c}.wb-score-validation-body{padding:13px}.wb-sv-loading,.wb-sv-note,.wb-sv-foot{padding:10px 11px;border-radius:9px;background:#f6f9fb;color:#667788;font-size:11px;line-height:1.65}.wb-sv-cards{display:grid;gap:9px;margin-top:10px}.wb-sv-card{padding:11px;border:1px solid #e0e7ee;border-radius:10px;background:#fbfcfd}.wb-sv-card-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}.wb-sv-card-head>b{font-size:13px;color:#244a6c}.wb-sv-good,.wb-sv-bad,.wb-sv-neutral{font-size:10px;font-weight:800}.wb-sv-good{color:#18794e}.wb-sv-bad{color:#a84646}.wb-sv-neutral{color:#7a8794}.wb-sv-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}.wb-sv-grid>div{padding:7px 8px;background:#f5f8fa;border-radius:7px}.wb-sv-grid small{display:block;color:#8793a0;font-size:9px}.wb-sv-grid b{display:block;margin-top:2px;color:#334e64;font-size:11px;font-family:ui-monospace,monospace}.wb-sv-gap{margin-top:8px;padding-top:8px;border-top:1px solid #e9eef2;color:#526879;font-size:10.5px;font-weight:700}.wb-sv-history{margin-top:11px;border-top:1px solid #e6ebef}.wb-sv-history-title{padding:10px 0 7px;font-size:11px;font-weight:800;color:#405a70}.wb-sv-history-row{display:grid;grid-template-columns:1.1fr .8fr .65fr 1fr 1fr 1fr;gap:5px;padding:7px 0;border-top:1px solid #eef1f4;font-size:9.5px;color:#66798a;align-items:center}.wb-sv-history-row b{color:#34536d}.wb-sv-history-row em{font-style:normal;font-family:ui-monospace,monospace}.wb-sv-foot{margin-top:10px;font-size:10px}.wb-sv-tabs{display:flex;gap:6px;margin:10px 0}.wb-sv-tab{border:1px solid #d7e1ea;background:#f7fafc;color:#64788a;border-radius:8px;padding:6px 12px;font-size:10px;font-weight:800;cursor:pointer}.wb-sv-tab.active{background:#244f70;color:#fff;border-color:#244f70}.wb-sv-chart-title{margin:13px 0 7px;font-size:12px;font-weight:900;color:#304e65}.wb-sv-chart-wrap{border:1px solid #dfe7ed;border-radius:12px;background:linear-gradient(180deg,#fbfdff,#f7fafc);padding:10px 10px 8px;overflow:hidden}.wb-sv-chart-wrap svg{display:block;width:100%;height:285px}.wb-sv-chart-legend{display:flex;justify-content:center;align-items:center;flex-wrap:wrap;gap:8px 13px;margin-top:5px;color:#7c8c99;font-size:9.5px;line-height:1.5}.wb-sv-chart-legend span{display:inline-flex;align-items:center;gap:4px}.wb-sv-chart-legend i{width:7px;height:7px;border-radius:50%;display:inline-block}.wb-sv-chart-legend i.pos{background:#D93025}.wb-sv-chart-legend i.neg{background:#0B8F55}.wb-sv-chart-legend b{color:#536b7e}.wb-sv-chart-empty{padding:30px 12px;text-align:center;border:1px dashed #dce5eb;border-radius:10px;background:#fafcfd;color:#8997a4;font-size:11px;line-height:1.7}@media(max-width:620px){.wb-sv-grid{grid-template-columns:repeat(2,1fr)}.wb-sv-history-row{grid-template-columns:1fr 1fr 1fr;row-gap:5px}.wb-sv-history-row em{font-size:9px}}\n/* V49: 國際盤勢首頁加入台指期夜盤＋三大美股指數。 */\n.home-us-list{display:grid!important;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px!important}\n.home-us-list>span{display:flex;flex-direction:column;align-items:flex-start;gap:3px;padding:10px 11px;border:1px solid #dfe6ed;border-radius:10px;background:#fbfcfe;min-width:0}\n.home-us-list>span b{font-size:11px;color:#536779;white-space:nowrap}\n.home-us-list>span strong{font-size:18px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}.home-us-list>span strong.up{color:#D93025}.home-us-list>span strong.down{color:#0B8F55}.home-us-list>span strong.flat{color:#7b8795}\n@media(max-width:760px){.home-us-list{grid-template-columns:repeat(2,minmax(0,1fr))!important}.home-us-list>span strong{font-size:16px}}\n@media(min-width:761px) and (max-width:980px){.home-us-list{grid-template-columns:repeat(3,minmax(0,1fr))!important}}\n/* V48: 持股權重第一層＋變化箭頭；乖離風險只提示、不扣分。 */\n.wb-holding-row{grid-template-columns:minmax(260px,2fr) minmax(125px,.9fr) minmax(120px,.9fr) 22px!important}\n.wb-holding-weight,.wb-holding-price{display:flex;flex-direction:column;align-items:flex-end;min-width:0}\n.wb-holding-weight b{font-size:18px;color:#1d3349;font-family:ui-monospace,monospace}\n.wb-holding-weight small,.wb-holding-price small{margin-top:2px;color:#7a8794;font-size:10px}\n.wb-holding-weight em{font-style:normal;margin-top:3px;font-size:11px;font-weight:900}\n.wb-holding-price b{font-size:15px;color:#29445c;font-family:ui-monospace,monospace}\n.wb-chase-warning{display:inline-flex;align-items:center;gap:4px;margin:7px 6px 0 0;padding:6px 10px;border-radius:7px;background:#fff0f0;border:2px solid #D93025;color:#D93025;font-size:15px;font-weight:1000;line-height:1.2;letter-spacing:.02em;box-shadow:0 2px 8px rgba(217,48,37,.10)}\n@media(max-width:760px){.wb-holding-row{grid-template-columns:minmax(0,1.55fr) 74px 78px 18px!important;gap:6px!important;padding:11px 9px!important}.wb-holding-weight b{font-size:15px}.wb-holding-weight small,.wb-holding-price small{font-size:9px}.wb-holding-price b{font-size:13px}.wb-holding-row .wb-name{font-size:16px}.wb-holding-row .wb-fact-line{font-size:9.5px;line-height:1.45}.wb-chase-warning{font-size:13px;padding:5px 8px;margin-top:6px}}\n\n.wb-d-composite-summary{display:flex;align-items:center;gap:12px;padding:12px 14px;border:1px solid #d9e5ef;border-radius:12px;background:linear-gradient(135deg,#f7fbff,#fff);margin-bottom:10px}.wb-d-composite-summary>div{display:grid;min-width:78px;text-align:center;padding-right:12px;border-right:1px solid #e5ebf1}.wb-d-composite-summary>div span{font-size:10px;color:#718096}.wb-d-composite-summary>div b{font-size:24px;color:#274c77;line-height:1.1}.wb-d-composite-summary>div small{font-size:9px;color:#8a98a6}.wb-d-composite-summary p{margin:0;font-size:11px;color:#657487;line-height:1.55}.wb-d-composite-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}.wb-d-composite-factor{padding:10px;border:1px solid #e1e8ef;border-radius:11px;background:#fff}.wb-d-composite-factor.pass{border-left:4px solid #3b8065;background:#f8fcfa}.wb-d-composite-factor.fail{border-left:4px solid #b56b68;background:#fffafa}.wb-d-composite-head{display:flex;justify-content:space-between;gap:8px;align-items:center}.wb-d-composite-head b{font-size:11px;color:#2d4558}.wb-d-composite-head strong{font-size:10px}.wb-d-composite-factor.pass .wb-d-composite-head strong{color:#267153}.wb-d-composite-factor.fail .wb-d-composite-head strong{color:#a34f4b}.wb-d-composite-evidence{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-top:7px}.wb-d-composite-evidence span{font-size:15px;font-weight:900;color:#274c77}.wb-d-composite-evidence small{font-size:9px;color:#8a98a6;text-align:right}.wb-d-composite-factor em{display:block;margin-top:5px;font-style:normal;font-size:9px;color:#80909e}.wb-d-why-card{padding:12px 13px;border:1px solid #dbe5ee;border-radius:12px;background:linear-gradient(135deg,#f8fbff,#fff)}.wb-d-why-card>span{display:block;font-size:10px;font-weight:800;color:#52718d;letter-spacing:.04em}.wb-d-why-card>b{display:block;margin-top:5px;font-size:13px;line-height:1.55;color:#263f54}.wb-d-why-card>small{display:block;margin-top:7px;color:#718096;font-size:12px;line-height:1.55}.wb-d-chart-legend i.neg{background:#a65a5a}.wb-d-chart-legend b{font-size:10px;color:#536b7e}@media(max-width:620px){.wb-d-composite-grid{grid-template-columns:1fr}.wb-d-composite-summary{align-items:flex-start}.wb-d-composite-summary>div{min-width:68px}}\n.wb-d-score-change{border:1px solid rgba(37,99,235,.18);background:linear-gradient(180deg,#f8fbff,#fff)}.wb-d-change-summary{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 14px;border-radius:12px;background:#f4f7fb}.wb-d-change-summary b{font-size:18px}.wb-d-change-summary span{font-weight:800}.wb-d-change-list{display:grid;gap:8px;margin-top:10px}.wb-d-change-row{display:grid;grid-template-columns:1fr auto auto auto;align-items:center;gap:8px;padding:9px 10px;border-radius:10px;background:#fff;border:1px solid #e8edf4}.wb-d-change-row span{font-weight:700;color:#334155}.wb-d-change-row b{font-size:14px}.wb-d-change-row i{font-style:normal;color:#64748b}.wb-d-change-time{display:block;margin-top:9px;color:#94a3b8}.wb-d-score-change-none{border-color:#e5e7eb;background:#fff}.wb-d-explain{display:grid;gap:10px}.wb-d-explain-item{padding:10px 12px;border:1px solid #e5eaf0;border-radius:10px;background:#f8fafc}.wb-d-explain-item b{display:block;color:#274c77;font-size:12px;margin-bottom:4px}.wb-d-explain-item p{margin:0;color:#475467;font-size:12px;line-height:1.65;word-break:break-word}.wb-d-explain .wb-d-note{margin:0;color:#667085;font-size:12px;line-height:1.65}'

GLOBAL_VISUAL_CSS = r'''

/* V235 DESIGN SYSTEM — presentation only. No JS, data, links, events or layout flow rewritten. */
:root{
  --paper:#EAF0F6 !important;
  --paper-2:#E2EAF2 !important;
  --card:#FFFFFF !important;
  --ink:#142B42 !important;
  --ink-soft:#526A80 !important;
  --ink-faint:#75899D !important;
  --rule:#D5E1EC !important;
  --sep:#E7EDF3 !important;
  --up:#D83D35 !important;
  --down:#078451 !important;
  --brass:#356F99 !important;
  --brass-2:#73A5C8 !important;
  --hero:#102A43 !important;
  --hero-soft:#1B4C70 !important;
  --gold:#C89B48 !important;
  --radius:18px !important;
}
html,body{
  background:linear-gradient(180deg,#E6EEF5 0,#F2F6FA 320px,#EDF2F7 100%) !important;
  color:#142B42 !important;
}
body{
  font-family:"Noto Sans TC","PingFang TC","Microsoft JhengHei",system-ui,sans-serif !important;
  -webkit-font-smoothing:antialiased;
}
#app-page-content{padding-top:8px !important;}
.app-header{
  background:rgba(255,255,255,.97) !important;
  border-bottom:1px solid #D4E0EB !important;
  box-shadow:0 8px 24px rgba(18,47,75,.065) !important;
}
.app-header .eyebrow,header .eyebrow{
  color:#356F99 !important;letter-spacing:.22em !important;
  font-size:11px !important;font-weight:900 !important;
}
.app-header h1,header h1{
  color:#142B42 !important;font-weight:900 !important;
  letter-spacing:-.035em !important;
}
.app-header .dateline,header .dateline{color:#687F95 !important;font-weight:650 !important;}

/* Main cards: clearly separated from the page canvas, with one shared geometry. */
.card,.panel,.section-card,.stat-card,.position-card,.holding-card,.leaderboard-card,.trade-card,
.daily-card,.more-group,.rank-spotlight,.chips-section,.position-journal,.position-history,
.review-details,.portfolio-chart-card,.contribution-card,.rank-situation,.exright-card,
.screener-fast-card,.turning-section,.rank-mine,.rank-honour,.rank-card:not(.rank-champion),
.history-period,.rank-situation,.position-fast-card,.watch-dashboard-intro{
  background:#FFFFFF !important;
  border:1px solid #D6E2ED !important;
  border-radius:19px !important;
  box-shadow:0 7px 22px rgba(20,48,75,.075) !important;
}
.card,.panel,.section-card,.stat-card,.position-card,.holding-card,.leaderboard-card,.trade-card,
.daily-card,.more-group,.rank-spotlight,.chips-section,.position-journal,.position-history,
.portfolio-chart-card,.contribution-card,.rank-situation,.exright-card,
.screener-fast-card,.turning-section,.rank-mine,.rank-honour,.history-period{
  overflow:hidden;
}
.section-head{
  border-left:4px solid #356F99 !important;
  padding-left:13px !important;
  margin-bottom:14px !important;
}
.section-head h2,.daily-section-title,.position-journal-head h2,.position-history-head h2{
  color:#173B59 !important;font-weight:900 !important;letter-spacing:-.025em !important;
}
.section-note,.muted,.help-text,.section-subtitle{color:#5B7288 !important;}
/* Inputs and controls share a crisp, high-contrast treatment. */
input,select,textarea{
  background:#FFFFFF !important;color:#142B42 !important;
  border:1px solid #C9D8E5 !important;border-radius:11px !important;
}
input:focus,select:focus,textarea:focus{
  outline:3px solid rgba(53,111,153,.18) !important;border-color:#356F99 !important;
}
.tabs a,.tab-button,.filter-chip,.history-tabs button,.wb-asset-tabs button{
  border:1px solid #D2DFEA !important;border-radius:12px !important;
  background:#F0F5F9 !important;color:#46617A !important;
  box-shadow:none !important;font-weight:800 !important;
}
.tabs a.on,.tab-button.active,.filter-chip.active,.history-tabs button.on,
.wb-asset-tabs button.on{
  background:#204F73 !important;color:#FFFFFF !important;border-color:#204F73 !important;
  box-shadow:0 4px 10px rgba(32,79,115,.16) !important;
}
button,.btn{
  border-radius:12px !important;font-weight:800 !important;
}
a{ -webkit-tap-highlight-color:rgba(53,111,153,.12); }
:where(.up,.positive,.pnl-up,.return-up,.text-up){color:#D83D35 !important;}
:where(.down,.negative,.pnl-down,.return-down,.text-down){color:#078451 !important;}
:where([class*="price"],[class*="pnl"],[class*="pct"],[class*="return"],[class*="profit"]){
  font-variant-numeric:tabular-nums lining-nums;
}

/* Today — stronger market overview and cleaner portfolio-contribution hierarchy. */
.daily-fast-hero,.daily-fast-hero-copy,.daily-hero{
  background:
    radial-gradient(circle at 90% 0%,rgba(118,174,211,.28),transparent 32%),
    linear-gradient(132deg,#102B45 0%,#194A6D 56%,#2F6D96 100%) !important;
  color:#FFFFFF !important;border:1px solid rgba(255,255,255,.18) !important;
  border-radius:24px !important;box-shadow:0 14px 34px rgba(16,43,69,.18) !important;
}
.daily-fast-hero .eyebrow,.daily-fast-hero-copy .eyebrow,.daily-hero .eyebrow{
  color:#C9E0F1 !important;letter-spacing:.2em !important;
}
.daily-fast-hero h1,.daily-fast-hero h2,.daily-fast-hero-copy h1,.daily-hero h1{
  color:#FFFFFF !important;font-weight:950 !important;letter-spacing:-.035em !important;
}
.daily-fast-summary-stack,.market-strip,.daily-fast-panel,.daily-fast-quote,
.market-summary,.portfolio-summary,.dashboard-grid,.summary-grid,.home-metric{
  gap:10px !important;
}
.daily-fast-panel,.market-strip>span,.market-tile,.market-summary>div,
.portfolio-summary>div,.dashboard-grid>div,.summary-grid>div,.home-metric,
.portfolio-highlights>div{
  border:1px solid #DCE6EF !important;border-radius:15px !important;
  box-shadow:none !important;
}
.market-strip>span,.market-tile,.market-summary>div,
.portfolio-summary>div,.dashboard-grid>div,.summary-grid>div,.home-metric{
  background:#FFFFFF !important;
}
.impact-lead{
  border-radius:17px !important;padding:15px !important;
  box-shadow:none !important;
}
.impact-lead.impact-up,.impact-lead.impact-down{
  border-width:1px !important;
}
.impact-lead.impact-up{background:#FFF1EF !important;border-color:#F1C9C4 !important;border-top:4px solid #D83D35 !important;}
.impact-lead.impact-down{background:#EAF7F0 !important;border-color:#C7E8D5 !important;border-top:4px solid #078451 !important;}
.impact-lead h3{color:#183650 !important;font-weight:900 !important;}
.impact-detail-row{border-bottom:1px solid #E4EBF2 !important;}
.impact-details>summary{
  padding:13px 12px !important;border-radius:11px !important;
  background:#F2F6FA !important;color:#315571 !important;font-weight:850 !important;
}

/* Holdings — stronger price hierarchy, but prevent long prices from overflowing. */
.position-card,.holding-card,.position-fast-card{
  border-radius:19px !important;border-color:#D2DFEA !important;
  box-shadow:0 8px 22px rgba(20,48,75,.075) !important;
}
.position-card .card-head,.holding-card .card-head{
  background:linear-gradient(100deg,#F7FAFD 0%,#FFFFFF 75%) !important;
  border-bottom:1px solid #E2EAF1 !important;
}
.position-card .card-body,.holding-card .card-body{background:#FFFFFF !important;}
.position-card-price{max-width:100% !important;min-width:0 !important;}
.position-card-price b,[data-position-price]{
  display:block !important;max-width:100% !important;min-width:0 !important;
  font-size:clamp(22px,5.8vw,30px) !important;line-height:1.08 !important;
  letter-spacing:-.04em !important;font-weight:950 !important;
  white-space:nowrap !important;overflow:hidden !important;text-overflow:clip !important;
  color:#173B59 !important;font-variant-numeric:tabular-nums lining-nums !important;
}
.position-card-price span{font-size:15px !important;font-weight:850 !important;}
.position-card-primary>div,.position-card .stat-cell,.position-card .position-stat{
  background:#F3F7FA !important;border-radius:13px !important;
}
.position-card .position-top,.position-card .position-head{align-items:center !important;}

/* Trade journals: clearer date groups and more legible row rhythm. */
.position-journal,.position-history{
  border:1px solid #D4E1EC !important;border-radius:19px !important;
}
.position-journal-head,.position-history-head{
  background:#F5F8FB !important;border-bottom:1px solid #D9E4EE !important;
}
.position-journal-note,.position-history-note{
  background:#F8FAFC !important;color:#526A80 !important;
}
.position-journal-table-head,.position-history-table-head{
  background:#EAF1F7 !important;color:#3D5D78 !important;border-color:#D8E3ED !important;
}
.position-journal-category,.position-history-summary{
  background:#F3F7FA !important;
}
.position-journal-row,.position-history-row{border-top:1px solid #E7EDF3 !important;}
.position-journal-details>summary,.home-journal-history>summary{
  display:block !important;padding:11px 12px !important;border-radius:11px !important;
  background:#EFF5FA !important;color:#315571 !important;font-weight:850 !important;
}

/* Screener — emphasize stock identity, score and price before secondary metrics. */
.wb-shell{
  background:linear-gradient(180deg,#F2F7FB 0,#FFFFFF 220px) !important;
  border:1px solid #CFDDE9 !important;border-radius:22px !important;
  box-shadow:0 10px 28px rgba(20,48,75,.08) !important;
}
.wb-shell:before{height:5px !important;background:linear-gradient(90deg,#204F73,#73A5C8,#204F73) !important;}
.wb-intro{border-bottom:1px solid #D4E1EC !important;}
.wb-intro h2{color:#173B59 !important;font-weight:950 !important;}
.wb-status{background:#EAF2F8 !important;border-color:#D0DFEA !important;color:#315571 !important;}
.wb-pulse,.wb-filter-panel,.wb-result-more{
  background:#F2F6FA !important;border-color:#D9E4EE !important;border-radius:14px !important;
}
.wb-asset-tabs{background:#E7EFF6 !important;border-color:#D0DFEA !important;border-radius:13px !important;}
.wb-asset-tabs button.on{background:#204F73 !important;color:#FFFFFF !important;}
.wb-tabs button.on{color:#204F73 !important;border-bottom-color:#356F99 !important;}
.wb-tools input,.wb-tools label{border-radius:11px !important;}
.wb-table{border:1px solid #D2DFE9 !important;border-radius:17px !important;box-shadow:0 7px 22px rgba(20,48,75,.065) !important;}
.wb-head{background:#EAF1F7 !important;color:#3A5A75 !important;}
.wb-row{border-bottom:1px solid #E5ECF2 !important;}
.wb-row:hover{background:#F1F7FB !important;box-shadow:inset 4px 0 #356F99 !important;transform:none !important;}
.wb-name{color:#173B59 !important;font-weight:900 !important;}
.wb-industry{background:#EDF4F9 !important;border-color:#D1DFEA !important;color:#3E6280 !important;}
.wb-result-more summary{background:#F2F6FA !important;color:#315571 !important;}

/* Leaderboard — keep gold for the champion only, with calmer ranking cards. */
.rank-card:not(.rank-champion){
  background:#FFFFFF !important;border-bottom:1px solid #DDE6EE !important;
  border-radius:15px !important;padding:16px 13px !important;
}
.rank-card.rank-champion,.rank-champion{
  background:linear-gradient(140deg,#FFF9E9 0%,#F6E8BF 100%) !important;
  border:1px solid #D5B56E !important;border-radius:21px !important;
  box-shadow:0 10px 25px rgba(145,107,40,.12) !important;
}
.rank-card.rank-champion:before{border-color:rgba(181,137,43,.28) !important;}
.rank-honour{background:#FFFCF4 !important;border-color:#EAD9AE !important;}
.rank-mine{background:#EFF6FB !important;border-color:#C7D9E8 !important;}
.leaderboard-history{margin-top:22px !important;}
.history-tabs{display:flex !important;gap:8px !important;flex-wrap:wrap !important;}
.history-tabs button{min-height:42px !important;}
.history-period{
  border:1px solid #D2DFEA !important;border-radius:17px !important;
  background:#FFFFFF !important;box-shadow:0 5px 18px rgba(20,48,75,.055) !important;
}
.history-period-head{
  padding:14px 16px !important;background:#EAF1F7 !important;
  border-bottom:1px solid #D4E1EB !important;color:#173B59 !important;
}
.history-period-head b,.history-period-head strong{color:#173B59 !important;}
.history-period>div,.history-period li{border-color:#E5ECF2 !important;}
.history-period details>summary{
  padding:12px 14px !important;background:#F2F6FA !important;
  color:#315571 !important;font-weight:850 !important;
}

/* V249 visual fix: high readability, restrained champion accent, no dark-on-dark or pale text. */
.rank-card:not(.rank-champion){
  color:#243447 !important;background:#FFFFFF !important;border-color:#D9E3EC !important;
}
.rank-card.rank-champion,.rank-card.rank-champion.rank-champion{
  color:#243447 !important;
  background:linear-gradient(145deg,#FFFFFF 0%,#F2F7FB 100%) !important;
  border:1px solid #BFD2E1 !important;
  border-left:4px solid #4D7FA3 !important;
  box-shadow:0 5px 16px rgba(28,58,82,.08) !important;
}
.rank-card.rank-champion:before{border:0 !important;box-shadow:none !important;}
.rank-card.rank-champion:after{content:none !important;}
.rank-card.rank-champion .rank-honour,
.rank-card.rank-champion .rank-honour b,
.rank-card.rank-champion .rank-honour small,
.rank-card.rank-champion .rank-row-main,
.rank-card.rank-champion .rank-meta,
.rank-card.rank-champion .rank-detail,
.rank-card.rank-champion .rank-private,
.rank-card.rank-champion .name,
.rank-card.rank-champion .rank-number,
.rank-card.rank-champion .rank-position{
  color:#243F56 !important;
}
.rank-card.rank-champion .rank-honour{
  background:#EAF2F8 !important;border:1px solid #D4E2ED !important;border-radius:12px !important;
}
.rank-card.rank-champion .rank-return{color:#C83F3A !important;}
.rank-card.rank-champion .rank-movement.up{color:#B93832 !important;}
.rank-card.rank-champion .rank-movement.down{color:#16835D !important;}
.rank-card.rank-champion .badge{
  color:#315571 !important;background:#EAF2F8 !important;border-color:#C7D9E7 !important;
}
.rank-card.rank-silver,.rank-card.rank-bronze{
  background:#FFFFFF !important;color:#243447 !important;border-color:#D9E3EC !important;
}
/* Charts: unify the old black/gold frame with the light dashboard; preserve all interactions. */
.portfolio-trend-card,.portfolio-chart-card{
  background:linear-gradient(180deg,#FFFFFF 0%,#F6FAFD 100%) !important;
  border:1px solid #D3E0EA !important;border-radius:22px !important;
  box-shadow:0 9px 28px rgba(20,48,75,.08) !important;
}
.portfolio-trend-card:before{background:linear-gradient(90deg,#204F73,#6FA2C6,#204F73) !important;}
.portfolio-trend-title h2{color:#173B59 !important;font-size:clamp(25px,6vw,32px) !important;}
.portfolio-trend-title p{color:#657D92 !important;}
.portfolio-trend-status{background:#EDF4F9 !important;border-color:#D2E0EB !important;color:#315571 !important;}
.portfolio-trend-tab{
  background:#F1F6FA !important;border-color:#D4E1EB !important;color:#526A80 !important;
  border-radius:12px !important;min-height:44px !important;
}
#trend-period-1w:checked ~ .portfolio-trend-tabs label[for="trend-period-1w"],
#trend-period-1m:checked ~ .portfolio-trend-tabs label[for="trend-period-1m"],
#trend-period-3m:checked ~ .portfolio-trend-tabs label[for="trend-period-3m"],
#trend-period-1y:checked ~ .portfolio-trend-tabs label[for="trend-period-1y"],
#trend-period-all:checked ~ .portfolio-trend-tabs label[for="trend-period-all"]{
  background:#204F73 !important;border-color:#204F73 !important;color:#FFFFFF !important;
  box-shadow:inset 0 -3px 0 #6FA2C6,0 4px 12px rgba(32,79,115,.16) !important;
}
.portfolio-trend-current b{color:#204F73 !important;}
.portfolio-trend-benchmark-label{background:#FFFFFF !important;color:#315571 !important;border-color:#D0DFEA !important;box-shadow:none !important;}
.portfolio-trend-plot{
  background:#F9FBFD !important;border:1px solid #D7E3ED !important;
  border-radius:15px !important;box-shadow:none !important;
}
.trend-chart-inner,.portfolio-trend-svg{background:transparent !important;}
.portfolio-trend-svg .grid{stroke:#DCE6EE !important;}
.portfolio-trend-svg .tick,.portfolio-trend-svg .date{fill:#526A80 !important;}
.portfolio-trend-svg .port-line{stroke:#356F99 !important;stroke-width:5 !important;filter:none !important;}
.portfolio-trend-svg .market-line{stroke:#8C9BA7 !important;stroke-dasharray:8 7 !important;}
.portfolio-trend-svg .port-end rect{fill:#204F73 !important;}
.portfolio-trend-svg .market-end rect{fill:#657786 !important;}
.trend-modal-card{
  background:#FFFFFF !important;border:1px solid #D8E3ED !important;
  border-radius:22px !important;box-shadow:0 18px 54px rgba(16,43,69,.24) !important;
}

/* Fixed bottom navigation remains fixed and same five destinations; only visual treatment changes. */
.app-bottom-nav,.bottom-nav{
  background:rgba(255,255,255,.96) !important;border-top:1px solid #D4E0EB !important;
  box-shadow:0 -8px 24px rgba(20,48,75,.08) !important;
}
.bottom-inner a{border-radius:14px !important;color:#75899D !important;}
.bottom-inner a.on{
  background:#E4EFF8 !important;color:#204F73 !important;
  box-shadow:inset 0 0 0 1px #D0E2F1 !important;
}
@media(max-width:760px){
  .app-page-content{padding-bottom:14px !important;}
  .card,.panel,.section-card,.stat-card,.position-card,.holding-card,.leaderboard-card,.trade-card,
  .daily-card,.more-group,.rank-spotlight,.chips-section,.position-journal,.position-history,
  .portfolio-chart-card,.contribution-card,.rank-situation,.exright-card,.screener-fast-card,
  .turning-section,.history-period{border-radius:17px !important;}
  .wb-shell{padding:15px 12px 18px !important;border-radius:19px !important;}
}
@media(prefers-reduced-motion:reduce){
  .card,.panel,.position-card,.holding-card,.rank-card,.wb-row{transition:none !important;transform:none !important;}
}


/* V236: visible typography + iPhone safe-area correction. Presentation only. */
html {
  scroll-padding-top: calc(128px + env(safe-area-inset-top, 0px)) !important;
}
body {
  font-weight: 550 !important;
  -webkit-font-smoothing: auto !important;
  text-rendering: optimizeLegibility;
}
/* The standalone iPhone app has a notch/Dynamic Island area above the page header.
   Keep the header background behind the status area, but move text below the safe inset. */
.app-header {
  top: 0 !important;
  box-sizing: border-box !important;
  padding-top: calc(14px + env(safe-area-inset-top, 0px)) !important;
  padding-left: 18px !important;
  padding-right: 18px !important;
  padding-bottom: 13px !important;
  background: rgba(255,255,255,.985) !important;
  border-bottom: 2px solid #C8D8E6 !important;
  box-shadow: 0 7px 22px rgba(18,47,75,.095) !important;
}
.wrap {
  box-sizing: border-box !important;
  padding-top: calc(114px + env(safe-area-inset-top, 0px)) !important;
}
#app-page-content { padding-top: 12px !important; }
.app-header .page-back {
  margin: 0 0 8px !important;
  line-height: 1.25 !important;
}
.app-header .page-back a {
  display: inline-block !important;
  padding: 5px 0 !important;
  color: #245B82 !important;
  font-size: 15px !important;
  font-weight: 900 !important;
}
.app-header .eyebrow, header .eyebrow {
  color: #245F89 !important;
  font-size: 12px !important;
  line-height: 1.3 !important;
  letter-spacing: .17em !important;
  font-weight: 950 !important;
}
.app-header h1, header h1 {
  color: #102A42 !important;
  margin: 5px 0 4px !important;
  font-size: clamp(28px, 7.2vw, 33px) !important;
  line-height: 1.12 !important;
  letter-spacing: -.025em !important;
  font-weight: 950 !important;
}
.app-header .dateline, header .dateline {
  color: #526A80 !important;
  margin-top: 3px !important;
  font-size: 14px !important;
  line-height: 1.3 !important;
  font-weight: 800 !important;
}
/* More substantial type: strengthen actual reading text and labels without changing data/layout. */
.wrap { color: #142B42 !important; }
.wrap p, .wrap li, .wrap label, .wrap td, .wrap th,
.wrap summary, .section-note, .section-subtitle, .help-text,
.position-journal-note, .position-history-note, .history-note,
.wb-sub, .wb-meta, .wb-small, .wb-code, .wb-industry,
.daily-fast-detail, .daily-fast-empty, .impact-detail-row,
.position-card .meta, .position-card .position-meta,
.position-card .stat-cell small, .position-card .position-stat small {
  font-weight: 600 !important;
}
.section-head h2, .daily-section-title,
.position-journal-head h2, .position-history-head h2,
.wb-intro h2, .rank-spotlight h2 {
  color: #153B59 !important;
  font-weight: 950 !important;
  letter-spacing: -.02em !important;
}
.section-head h2 { font-size: clamp(20px, 5.3vw, 23px) !important; line-height: 1.2 !important; }
.daily-section-title { font-size: clamp(19px, 5vw, 22px) !important; }
.daily-card h2, .daily-card h3, .position-card h2, .position-card h3,
.position-journal-head h2, .position-history-head h2,
.wb-name, .rank-card .name, .history-name {
  font-weight: 900 !important;
}
.daily-card small, .position-card small, .rank-card small,
.position-journal-note, .position-history-note, .history-rank-row {
  color: #536B80 !important;
  font-weight: 600 !important;
}
.num, .price, .return, [class*="price"], [class*="pct"],
[class*="profit"], [class*="return"], .home-metric b,
.portfolio-trend-stat strong, .rank-return, .rank-situation strong {
  font-variant-numeric: tabular-nums lining-nums !important;
  font-weight: 900 !important;
}
button, .btn, input, select, textarea,
.tabs a, .tab-button, .filter-chip, .history-tabs button,
.portfolio-trend-tab, .portfolio-trend-benchmark-label {
  font-weight: 850 !important;
}
.app-bottom-nav a { font-weight: 800 !important; font-size: 12px !important; }
.app-bottom-nav a b { font-weight: 950 !important; font-size: 20px !important; }
.app-bottom-nav a.on {
  background: #DDECF7 !important;
  color: #174E75 !important;
  box-shadow: inset 0 0 0 1.5px #BBD5E8 !important;
}
/* More obvious hierarchy at the card level; avoid adding nested boxes. */
.daily-card, .position-card, .holding-card, .position-journal,
.position-history, .rank-spotlight, .history-period, .wb-table,
.portfolio-trend-card, .portfolio-chart-card, .contribution-card {
  border-width: 1.5px !important;
  border-color: #C9D9E7 !important;
  box-shadow: 0 8px 22px rgba(20,48,75,.085) !important;
}
.section-head { border-left-width: 5px !important; border-left-color: #2D719F !important; }
.impact-lead h3, .impact-lead strong { font-weight: 950 !important; }
.impact-details > summary, .position-journal-details > summary,
.home-journal-history > summary, .history-more summary {
  color: #214F70 !important;
  font-weight: 900 !important;
}
.wb-score, .wb-name, .wb-row .wb-num, .wb-row .wb-price { font-weight: 900 !important; }
.wb-row { border-bottom-color: #DBE5ED !important; }
.wb-head { font-weight: 850 !important; }
.rank-return { font-weight: 950 !important; }
.rank-card:not(.rank-champion) { border-color: #D4E0EA !important; }
.rank-card.rank-champion, .rank-champion {
  border-top: 4px solid #C99D46 !important;
}
/* Preserve bottom safe-area spacing and keep the fixed header clear of the notch on narrow phones. */
@media (max-width: 699px) {
  .wrap { padding-left: 14px !important; padding-right: 14px !important; }
  .app-header { padding-left: 18px !important; padding-right: 18px !important; }
  .app-header .eyebrow { font-size: 12px !important; }
  .app-header h1 { font-size: clamp(28px, 7.4vw, 32px) !important; }
  .app-header .dateline { font-size: 14px !important; }
  .section-head { margin-top: 24px !important; margin-bottom: 12px !important; }
  .app-bottom-nav { padding-bottom: calc(8px + env(safe-area-inset-bottom, 0px)) !important; }
}
@media (prefers-reduced-motion: reduce) {
  .app-header, .daily-card, .position-card, .rank-card, .wb-row { transition: none !important; }
}

/* ========================================================================
   V237 — VISUAL REDESIGN / CSS ONLY
   Intent: visible page-level redesign, stable existing DOM and interactions.
   - New split-safe header: neutral iOS status zone + navy content band.
   - Rebuild the home hero into a compact editorial header + market tiles.
   - Turn the workbench list into clear mobile research cards.
   - Improve holdings hierarchy, ranking champion treatment and bottom nav.
   ======================================================================== */
:root {
  --v237-ink: #142B42 !important;
  --v237-ink-2: #294863 !important;
  --v237-muted: #526B82 !important;
  --v237-muted-2: #75899D !important;
  --v237-bg: #EEF3F8 !important;
  --v237-card: #FFFFFF !important;
  --v237-line: #D5E1EB !important;
  --v237-blue: #1D5277 !important;
  --v237-blue-2: #2F78A8 !important;
  --v237-blue-pale: #E8F2FA !important;
  --v237-red: #D83D35 !important;
  --v237-green: #078451 !important;
  --v237-gold: #D1AD5B !important;
}

html, body {
  background: #EEF3F8 !important;
  color: var(--v237-ink) !important;
  font-family: -apple-system, BlinkMacSystemFont, "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif !important;
  -webkit-font-smoothing: auto !important;
  text-rendering: optimizeLegibility !important;
}
body { font-weight: 600 !important; }
.wrap {
  max-width: 780px !important;
  margin-left: auto !important;
  margin-right: auto !important;
  padding-left: 16px !important;
  padding-right: 16px !important;
}
#app-page-content { min-width: 0 !important; padding-top: 12px !important; }

/* Header: the top 48px is kept light for iOS status icons. Actual page title sits
   entirely in the opaque navy band below the safe area. */
.app-header {
  top: 0 !important;
  box-sizing: border-box !important;
  padding-top: max(52px, calc(env(safe-area-inset-top, 0px) + 10px)) !important;
  padding-left: 20px !important;
  padding-right: 20px !important;
  padding-bottom: 14px !important;
  background: linear-gradient(180deg, #F3F6FA 0px, #F3F6FA 48px, #143852 48px, #205779 100%) !important;
  color: #FFFFFF !important;
  border: 0 !important;
  border-bottom: 3px solid #6EA8CF !important;
  border-radius: 0 0 18px 18px !important;
  box-shadow: 0 9px 24px rgba(16, 43, 66, .18) !important;
  backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important;
  isolation: isolate !important;
}
.app-header .eyebrow, header .eyebrow {
  display: block !important;
  max-width: calc(100% - 90px) !important;
  margin: 0 0 4px !important;
  color: #B9DDF4 !important;
  font-size: 11px !important;
  line-height: 1.25 !important;
  letter-spacing: .17em !important;
  font-weight: 950 !important;
  white-space: nowrap !important;
}
.app-header h1, header h1 {
  color: #FFFFFF !important;
  font-size: clamp(29px, 7.4vw, 35px) !important;
  line-height: 1.08 !important;
  letter-spacing: -.035em !important;
  font-weight: 950 !important;
  margin: 5px 0 5px !important;
  text-shadow: none !important;
}
.app-header .dateline, header .dateline {
  color: #E0ECF5 !important;
  margin: 0 !important;
  font-size: 13px !important;
  line-height: 1.25 !important;
  font-weight: 800 !important;
  letter-spacing: .035em !important;
}
/* Keep the back affordance on the brand row so it does not increase header height
   and does not push page content under the fixed header. */
.app-header .page-back {
  position: absolute !important;
  top: max(52px, calc(env(safe-area-inset-top, 0px) + 10px)) !important;
  right: 16px !important;
  z-index: 4 !important;
  margin: 0 !important;
  padding: 0 !important;
  line-height: 1 !important;
}
.app-header .page-back a {
  display: inline-flex !important;
  align-items: center !important;
  min-height: 30px !important;
  padding: 5px 9px !important;
  color: #FFFFFF !important;
  background: rgba(255,255,255,.12) !important;
  border: 1px solid rgba(255,255,255,.25) !important;
  border-radius: 10px !important;
  font-size: 12px !important;
  font-weight: 900 !important;
  text-decoration: none !important;
  box-shadow: none !important;
}
@media (max-width: 699px) {
  .wrap { padding-top: calc(112px + max(52px, calc(env(safe-area-inset-top, 0px) + 10px))) !important; padding-bottom: calc(104px + env(safe-area-inset-bottom, 0px)) !important; }
  .app-header { width: 100% !important; padding-left: 18px !important; padding-right: 18px !important; }
  .app-header .eyebrow { max-width: calc(100% - 90px) !important; }
}
@media (min-width: 700px) {
  .app-header { padding-top: 18px !important; background: linear-gradient(135deg, #143852, #205779) !important; border-radius: 0 0 20px 20px !important; }
  .app-header .eyebrow { max-width: calc(100% - 110px) !important; }
  .wrap { padding-top: 128px !important; }
}

/* Unified typography: remove the thin grey report look. */
#app-page-content p, #app-page-content li, #app-page-content label,
#app-page-content summary, #app-page-content td, #app-page-content th,
#app-page-content small, #app-page-content .muted, #app-page-content .help-text,
#app-page-content .section-note, #app-page-content .section-subtitle {
  font-weight: 600 !important;
}
.section-head, .daily-section-title { gap: 10px !important; }
.section-head {
  margin-top: 25px !important;
  margin-bottom: 13px !important;
  padding: 2px 0 2px 13px !important;
  border-left: 5px solid #2F78A8 !important;
}
.section-head h2, .daily-section-title h2, .daily-section-title h3,
.position-journal-head h2, .position-history-head h2, .wb-intro h2,
.rank-spotlight h2 {
  color: #142F47 !important;
  font-weight: 950 !important;
  letter-spacing: -.025em !important;
}
.section-note, .muted, .help-text, .section-subtitle { color: #526B82 !important; }
.num, .price, .return, [class*="price"], [class*="pct"], [class*="profit"],
[class*="return"], .rank-return, .wb-num, .home-metric b {
  font-variant-numeric: tabular-nums lining-nums !important;
  font-weight: 900 !important;
}

/* Cards: one clear white surface, less stacked decoration. */
.card, .panel, .section-card, .stat-card, .position-card, .holding-card,
.leaderboard-card, .trade-card, .daily-card, .more-group, .rank-spotlight,
.chips-section, .position-journal, .position-history, .review-details,
.portfolio-chart-card, .contribution-card, .rank-situation, .exright-card,
.screener-fast-card, .turning-section, .rank-mine, .rank-honour,
.history-period, .watch-dashboard-intro {
  border: 1px solid #D5E1EB !important;
  border-radius: 18px !important;
  background: #FFFFFF !important;
  box-shadow: 0 5px 18px rgba(24, 55, 82, .055) !important;
}
.daily-card, .position-card, .rank-card, .history-period, .wb-row-wrap,
.portfolio-chart-card, .portfolio-trend-card { transition: none !important; transform: none !important; }
button, .btn, .tabs a, .tab-button, .filter-chip, .history-tabs button,
input, select, textarea { font-weight: 800 !important; }
input, select, textarea {
  border-radius: 12px !important;
  border-color: #C9D8E5 !important;
  background: #FFFFFF !important;
}
input:focus, select:focus, textarea:focus { outline: 3px solid rgba(47,120,168,.18) !important; }
:where(.up,.positive,.pnl-up,.return-up,.text-up) { color: #D83D35 !important; }
:where(.down,.negative,.pnl-down,.return-down,.text-down) { color: #078451 !important; }

/* TODAY — replace the oversized orange city poster with a clean editorial header.
   The actual ranking, live-data and portfolio components remain untouched. */
.daily-home { max-width: 780px !important; margin: 0 auto !important; padding: 0 0 112px !important; background: transparent !important; }
.daily-hero {
  position: relative !important;
  min-height: 0 !important;
  margin: 0 0 12px !important;
  padding: 18px 4px 2px !important;
  overflow: visible !important;
  color: #142B42 !important;
  background: transparent !important;
  border: 0 !important;
  border-radius: 0 !important;
  box-shadow: none !important;
  text-shadow: none !important;
}
.daily-hero:before, .daily-hero:after, .hero-finance-visual { display: none !important; content: none !important; }
.daily-hero > * { position: relative !important; z-index: auto !important; }
.daily-hero .eyebrow {
  max-width: none !important;
  margin: 0 0 8px !important;
  color: #2F78A8 !important;
  font-size: 11px !important;
  line-height: 1.4 !important;
  font-weight: 950 !important;
  letter-spacing: .18em !important;
  text-shadow: none !important;
}
.daily-hero h1 {
  color: #142B42 !important;
  font-size: clamp(28px, 7vw, 34px) !important;
  line-height: 1.18 !important;
  font-weight: 950 !important;
  letter-spacing: -.04em !important;
  margin: 0 0 8px !important;
  max-width: 700px !important;
  text-shadow: none !important;
}
.daily-hero > p {
  max-width: 620px !important;
  margin: 0 !important;
  color: #526B82 !important;
  font-size: 15px !important;
  line-height: 1.55 !important;
  font-weight: 650 !important;
  text-shadow: none !important;
}
.market-strip {
  display: grid !important;
  grid-template-columns: minmax(0,1fr) minmax(0,1fr) !important;
  gap: 9px !important;
  margin: 18px 0 10px !important;
}
.market-strip > span {
  display: flex !important;
  flex-wrap: wrap !important;
  align-items: baseline !important;
  gap: 5px 8px !important;
  min-width: 0 !important;
  padding: 13px 14px !important;
  border: 1px solid #D6E2EC !important;
  border-radius: 16px !important;
  background: #FFFFFF !important;
  color: #526B82 !important;
  box-shadow: 0 3px 12px rgba(20,48,75,.04) !important;
  font-size: 12px !important;
  font-weight: 800 !important;
}
.market-strip > span:first-child {
  grid-column: 1 / -1 !important;
  min-height: 76px !important;
  align-content: center !important;
  background: linear-gradient(120deg,#143852,#205779) !important;
  border-color: #244F6E !important;
  color: #D6E9F6 !important;
}
.market-strip > span:first-child b {
  color: #FFFFFF !important;
  font-size: clamp(24px,6vw,30px) !important;
  line-height: 1.14 !important;
  font-weight: 950 !important;
  letter-spacing: -.035em !important;
}
.market-strip > span:first-child small { flex-basis: 100% !important; width: 100% !important; color: #D0E4F1 !important; font-size: 11px !important; line-height: 1.35 !important; }
.market-strip > span:not(:first-child) b { color: #173B59 !important; font-size: clamp(19px,5vw,24px) !important; line-height: 1.15 !important; font-weight: 950 !important; }
.hero-summary-stack { display: grid !important; grid-template-columns: minmax(0,1fr) !important; gap: 10px !important; margin-top: 10px !important; }
.hero-summary-panel, .hero-rank-panel {
  min-width: 0 !important;
  background: #FFFFFF !important;
  border: 1px solid #D5E1EB !important;
  border-radius: 17px !important;
  padding: 15px !important;
  color: #142B42 !important;
  box-shadow: 0 4px 14px rgba(20,48,75,.045) !important;
}
.hero-summary-panel-head { display:flex !important; align-items:center !important; justify-content:space-between !important; gap:10px !important; margin-bottom:9px !important; }
.hero-summary-panel-head b { color:#173B59 !important; font-size:15px !important; font-weight:950 !important; }
.hero-summary-panel-head a { color:#2F78A8 !important; font-weight:900 !important; white-space:nowrap !important; }
.rank-grid { display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:9px !important; }
.rank-grid > * { min-width:0 !important; background:#F0F5F9 !important; border:1px solid #DDE7EF !important; border-radius:12px !important; padding:11px !important; }
.daily-home > .daily-card { margin: 14px 0 !important; padding: 17px !important; }
.pwa-install-card { padding: 14px 15px !important; background:#FFFFFF !important; border-left:4px solid #5F94BC !important; }
.pwa-install-card .daily-section-title h2 { font-size:17px !important; font-weight:950 !important; }
.pwa-install-card p { font-size:13px !important; line-height:1.55 !important; font-weight:600 !important; }
.daily-complete-sync { border:1px solid #D7E4EE !important; border-radius:14px !important; background:#F8FBFD !important; box-shadow:none !important; margin:12px 0 !important; padding:12px 14px !important; }
.daily-complete-sync b { color:#234D6C !important; font-size:13px !important; font-weight:900 !important; }
.daily-complete-sync span { color:#526B82 !important; font-size:12px !important; font-weight:600 !important; }
.home-portfolio-card > .daily-section-title { margin-bottom:14px !important; }
.home-portfolio-grid { display:grid !important; grid-template-columns:repeat(3,minmax(0,1fr)) !important; gap:9px !important; }
.home-metric { min-width:0 !important; padding:12px 11px !important; border:1px solid #DCE6EF !important; border-radius:14px !important; background:#F5F8FB !important; box-shadow:none !important; }
.home-metric-main { grid-column:1 / -1 !important; padding:17px 16px !important; background:linear-gradient(125deg,#143852,#205779) !important; border-color:#244F6E !important; color:#FFFFFF !important; }
.home-metric small { color:#667E91 !important; font-size:11px !important; font-weight:800 !important; line-height:1.3 !important; }
.home-metric b { display:block !important; margin-top:5px !important; color:#173B59 !important; font-size:clamp(19px,5vw,23px) !important; line-height:1.15 !important; font-weight:950 !important; word-break:normal !important; }
.home-metric-main small, .home-metric-main em { color:#D5E7F3 !important; }
.home-metric-main b { color:#FFFFFF !important; font-size:clamp(29px,7.8vw,36px) !important; }
.home-metric-main em { display:block !important; margin-top:5px !important; font-style:normal !important; font-weight:650 !important; }
.contribution-card { padding:0 !important; border:0 !important; background:transparent !important; box-shadow:none !important; margin:12px 0 0 !important; }
.impact-leads { display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:9px !important; }
.impact-lead { min-width:0 !important; padding:13px 12px !important; border-radius:15px !important; box-shadow:none !important; }
.impact-lead.impact-up { background:#FFF0EE !important; border:1px solid #F0C9C4 !important; border-top:4px solid #D83D35 !important; }
.impact-lead.impact-down { background:#EAF7F0 !important; border:1px solid #C8E7D6 !important; border-top:4px solid #078451 !important; }
.impact-lead h3 { font-size:16px !important; font-weight:950 !important; line-height:1.25 !important; }
.impact-lead strong, .impact-lead .contribution-points { font-size:clamp(23px,6vw,29px) !important; font-weight:950 !important; }
.impact-details { margin-top:10px !important; border:1px solid #DCE6EF !important; border-radius:14px !important; overflow:hidden !important; background:#FFFFFF !important; }
.impact-details > summary { background:#EFF5F9 !important; font-size:13px !important; font-weight:900 !important; }

/* HOLDINGS — stable two-column headline, aligned price block, compact three-metric row. */
.position-card { margin:13px 0 !important; padding:0 !important; overflow:hidden !important; border:1px solid #D3E0EA !important; border-radius:19px !important; background:#FFFFFF !important; box-shadow:0 5px 17px rgba(20,48,75,.055) !important; }
.position-card-top { display:grid !important; grid-template-columns:minmax(0,1fr) minmax(112px,38%) !important; align-items:center !important; gap:10px !important; padding:16px 15px 13px !important; background:linear-gradient(115deg,#F0F6FB,#FFFFFF 68%) !important; border-bottom:1px solid #E0E9F1 !important; }
.position-card-title { display:flex !important; align-items:flex-start !important; gap:9px !important; min-width:0 !important; }
.position-card-code { flex:0 0 auto !important; display:inline-flex !important; align-items:center !important; justify-content:center !important; min-width:48px !important; padding:7px 8px !important; border-radius:10px !important; background:#E2EEF7 !important; color:#245B82 !important; font-size:12px !important; font-weight:950 !important; }
.position-card-title h3 { margin:0 !important; color:#142F47 !important; font-size:clamp(17px,4.5vw,20px) !important; line-height:1.22 !important; font-weight:950 !important; overflow-wrap:anywhere !important; }
.position-card-title small { display:block !important; margin-top:5px !important; color:#526B82 !important; font-size:12px !important; line-height:1.4 !important; font-weight:700 !important; }
.position-card-price { min-width:0 !important; max-width:100% !important; display:flex !important; flex-direction:column !important; align-items:flex-end !important; justify-content:center !important; gap:4px !important; }
.position-card-price b, [data-position-price] { width:100% !important; max-width:100% !important; overflow:hidden !important; text-overflow:clip !important; font-size:clamp(21px,5.8vw,28px) !important; line-height:1.05 !important; letter-spacing:-.035em !important; font-weight:950 !important; text-align:right !important; color:#173B59 !important; }
.position-card-price span { font-size:14px !important; line-height:1.2 !important; font-weight:950 !important; white-space:nowrap !important; }
.position-card-primary { display:grid !important; grid-template-columns:repeat(3,minmax(0,1fr)) !important; gap:8px !important; padding:12px 12px !important; background:#FFFFFF !important; }
.position-card-primary > div { min-width:0 !important; padding:10px 9px !important; border:1px solid #E0E9F0 !important; border-radius:12px !important; background:#F4F8FB !important; }
.position-card-primary small { display:block !important; color:#61798E !important; font-size:11px !important; line-height:1.3 !important; font-weight:800 !important; }
.position-card-primary b { display:block !important; margin-top:5px !important; font-size:clamp(14px,3.7vw,18px) !important; line-height:1.15 !important; font-weight:950 !important; overflow-wrap:anywhere !important; }
.position-more { border-top:1px solid #E5ECF2 !important; }
.position-more > summary { padding:13px 15px !important; color:#245B82 !important; background:#FFFFFF !important; font-size:13px !important; font-weight:900 !important; }
.position-detail-body { padding:12px !important; background:#F7FAFC !important; }
.position-card-grid { gap:8px !important; }
.position-card-grid > div { padding:11px !important; border:1px solid #DFE8F0 !important; border-radius:12px !important; background:#FFFFFF !important; min-width:0 !important; }
.position-card-grid small { color:#61798E !important; font-size:11px !important; font-weight:800 !important; }
.position-card-grid b { font-size:16px !important; font-weight:900 !important; overflow-wrap:anywhere !important; }

/* WORKBENCH — turn the dense research table into scan-friendly stock cards on phones. */
.wb-shell { margin:12px 0 28px !important; padding:17px 14px 20px !important; border:1px solid #D0DFEA !important; border-radius:22px !important; background:#F4F8FB !important; box-shadow:none !important; }
.wb-shell:before { height:5px !important; background:linear-gradient(90deg,#143852,#2F78A8,#86BEDF) !important; }
.wb-intro { padding:4px 2px 14px !important; }
.wb-kicker { color:#2F78A8 !important; font-weight:950 !important; letter-spacing:.14em !important; }
.wb-intro h2 { color:#142F47 !important; font-size:clamp(26px,6vw,32px) !important; line-height:1.15 !important; font-weight:950 !important; }
.wb-status { border-radius:12px !important; font-weight:850 !important; }
.wb-asset-tabs { display:grid !important; grid-template-columns:repeat(3,minmax(0,1fr)) !important; width:100% !important; gap:6px !important; padding:5px !important; border-radius:14px !important; background:#E4EDF5 !important; }
.wb-asset-tabs button { min-width:0 !important; padding:10px 6px !important; font-size:12px !important; border-radius:10px !important; }
.wb-tabs { gap:12px !important; overflow-x:auto !important; padding-bottom:7px !important; }
.wb-tabs button, .wb-mobile-sort button { font-weight:850 !important; white-space:nowrap !important; }
.wb-tools { padding:14px 0 12px !important; }
.wb-tools input, .wb-tools label { min-width:0 !important; border-radius:12px !important; }
.wb-table { border:0 !important; border-radius:0 !important; overflow:visible !important; background:transparent !important; box-shadow:none !important; }
.wb-head { display:none !important; }
.wb-row-wrap { margin:10px 0 !important; border:1px solid #D5E1EB !important; border-radius:17px !important; background:#FFFFFF !important; box-shadow:0 4px 13px rgba(20,48,75,.045) !important; overflow:hidden !important; }
.wb-row { box-sizing:border-box !important; display:grid !important; grid-template-columns:minmax(0,1fr) auto !important; grid-template-areas:"main arrow" "price score" !important; align-items:center !important; gap:10px 12px !important; min-height:0 !important; width:100% !important; padding:14px !important; border:0 !important; border-radius:0 !important; background:#FFFFFF !important; box-shadow:none !important; text-align:left !important; transform:none !important; }
.wb-row-main { grid-area:main !important; display:block !important; min-width:0 !important; }
.wb-row > .wb-score-block { grid-area:score !important; justify-self:end !important; align-self:center !important; min-width:72px !important; margin:0 !important; text-align:right !important; }
.wb-row > .wb-price-block { grid-area:price !important; display:flex !important; align-items:baseline !important; flex-wrap:wrap !important; gap:4px 8px !important; min-width:0 !important; margin:0 !important; text-align:left !important; }
.wb-row > .wb-institutional, .wb-row > .wb-signal { display:none !important; }
.wb-row > span:last-child { grid-area:arrow !important; justify-self:end !important; align-self:start !important; margin:0 !important; color:#7A92A6 !important; font-size:20px !important; font-weight:900 !important; }
.wb-name { display:block !important; color:#142F47 !important; font-size:19px !important; line-height:1.25 !important; font-weight:950 !important; }
.wb-code, .wb-small, .wb-industry, .wb-fact-line { color:#526B82 !important; font-weight:650 !important; }
.wb-industry { display:inline-block !important; margin-top:5px !important; padding:3px 7px !important; border:1px solid #D8E5EF !important; border-radius:7px !important; background:#EFF5F9 !important; font-size:11px !important; }
.wb-fact-line { display:block !important; margin-top:6px !important; font-size:12px !important; line-height:1.5 !important; overflow-wrap:anywhere !important; }
.wb-score-block { color:#173B59 !important; }
.wb-result-more { margin-top:0 !important; border-top:1px solid #E2EAF1 !important; background:#F7FAFC !important; }
.wb-result-more summary { padding:12px 14px !important; font-size:13px !important; font-weight:900 !important; }
@media (max-width: 380px) {
  .wb-shell { padding-left:10px !important; padding-right:10px !important; }
  .wb-row { padding:12px !important; gap:8px !important; }
  .position-card-top { grid-template-columns:minmax(0,1fr) minmax(100px,37%) !important; padding:13px 11px 11px !important; gap:7px !important; }
  .position-card-primary { padding:9px 8px !important; gap:5px !important; }
  .position-card-primary > div { padding:9px 7px !important; }
}

/* LEADERBOARD — a clear summary, premium champion and uniform participant list. */
.rank-situation, .rank-mine, .rank-spotlight { border-radius:20px !important; }
.rank-situation { background:linear-gradient(130deg,#143852,#205779) !important; border-color:#244F6E !important; color:#FFFFFF !important; box-shadow:0 10px 25px rgba(20,56,82,.16) !important; }
.rank-situation h2, .rank-situation h3, .rank-situation b, .rank-situation strong { color:#FFFFFF !important; }
.rank-situation small, .rank-situation span, .rank-situation p { color:#D7E8F4 !important; }
.rank-mine { background:#E8F2F9 !important; border-color:#C7DBEB !important; }
.rank-tabs, .history-tabs { display:flex !important; gap:7px !important; flex-wrap:nowrap !important; overflow-x:auto !important; padding:5px !important; border-radius:14px !important; background:#E4EDF5 !important; }
.rank-tabs a, .history-tabs button { flex:0 0 auto !important; min-height:42px !important; border-radius:11px !important; font-weight:900 !important; }
.rank-tabs a.on, .history-tabs button.on { color:#FFFFFF !important; background:#173F5D !important; border-color:#173F5D !important; }
.rank-card:not(.rank-champion) { margin:9px 0 !important; padding:15px 13px !important; background:#FFFFFF !important; border:1px solid #D8E3EC !important; border-radius:16px !important; box-shadow:0 3px 12px rgba(20,48,75,.04) !important; }
.rank-card .rank-row-main { gap:10px !important; }
.rank-card .rank-number { display:inline-flex !important; align-items:center !important; justify-content:center !important; min-width:30px !important; height:30px !important; border-radius:9px !important; background:#EAF1F7 !important; color:#315571 !important; font-weight:950 !important; }
.rank-card .name { color:#172F46 !important; font-size:17px !important; font-weight:950 !important; overflow-wrap:anywhere !important; }
.rank-card .rank-return { font-size:22px !important; line-height:1.05 !important; font-weight:950 !important; white-space:nowrap !important; }
.rank-card .rank-meta { color:#536C81 !important; font-size:12px !important; line-height:1.55 !important; font-weight:700 !important; }
.rank-card.rank-champion, .rank-champion {
  margin:14px 0 18px !important;
  padding:19px 16px !important;
  background:linear-gradient(140deg,#143852 0%,#205779 100%) !important;
  color:#FFFFFF !important;
  border:1px solid #C9A653 !important;
  border-top:5px solid #D7B564 !important;
  border-radius:22px !important;
  box-shadow:0 12px 28px rgba(20,56,82,.18) !important;
}
.rank-card.rank-champion .name, .rank-card.rank-champion .rank-number,
.rank-champion .name, .rank-champion .rank-number { color:#FFFFFF !important; }
.rank-card.rank-champion .rank-number, .rank-champion .rank-number { background:rgba(255,255,255,.13) !important; border:1px solid rgba(255,255,255,.22) !important; }
.rank-card.rank-champion .rank-meta, .rank-card.rank-champion .rank-movement,
.rank-champion .rank-meta, .rank-champion .rank-movement { color:#DBEAF4 !important; }
.rank-card.rank-champion .rank-return.up, .rank-champion .rank-return.up { color:#FF9A90 !important; }
.rank-card.rank-champion .rank-return.down, .rank-champion .rank-return.down { color:#6DE0B1 !important; }
.rank-card.rank-champion details > summary, .rank-champion details > summary { color:#214F70 !important; background:#F2F7FA !important; }
.history-period { margin:12px 0 !important; overflow:hidden !important; border-radius:17px !important; }
.history-period-head { padding:14px 15px !important; background:#E9F1F7 !important; }
.history-period details > summary { min-height:44px !important; display:flex !important; align-items:center !important; justify-content:center !important; padding:11px 14px !important; margin:8px 10px !important; border-radius:11px !important; background:#EAF2F8 !important; color:#245B82 !important; font-size:13px !important; font-weight:950 !important; }

/* Charts: light canvas and clearly separated data series, without touching hit areas. */
.portfolio-trend-card, .portfolio-chart-card, .rank-chart-card, .leaderboard-chart-card {
  background:#FFFFFF !important; border:1px solid #D3E0EA !important; border-radius:20px !important;
  box-shadow:0 5px 17px rgba(20,48,75,.055) !important;
}
.portfolio-trend-plot { background:#F7FAFC !important; border:1px solid #DCE6EE !important; border-radius:15px !important; }
.portfolio-trend-svg .grid { stroke:#DCE6EE !important; }
.portfolio-trend-svg .tick, .portfolio-trend-svg .date { fill:#526B82 !important; font-weight:700 !important; }
.portfolio-trend-svg .port-line { stroke:#1E6B9D !important; stroke-width:4.5 !important; filter:none !important; }
.portfolio-trend-svg .market-line { stroke:#8B9DAC !important; stroke-width:3 !important; stroke-dasharray:7 6 !important; }
.portfolio-trend-tabs { gap:6px !important; }
.portfolio-trend-tab { min-width:0 !important; font-weight:900 !important; }
.trend-modal-card { border-radius:21px !important; }

/* Bottom navigation: large, confident selected pill and consistent icon/label spacing. */
.app-bottom-nav, .bottom-nav {
  background:rgba(255,255,255,.985) !important;
  border-top:1px solid #D5E1EB !important;
  box-shadow:0 -6px 22px rgba(20,48,75,.075) !important;
  backdrop-filter:none !important; -webkit-backdrop-filter:none !important;
  padding-top:8px !important;
  padding-bottom:calc(8px + env(safe-area-inset-bottom, 0px)) !important;
}
.app-bottom-nav .bottom-inner { gap:5px !important; }
.app-bottom-nav a, .bottom-inner a {
  min-height:54px !important; padding:7px 2px 6px !important;
  display:flex !important; flex-direction:column !important; align-items:center !important; justify-content:center !important;
  gap:4px !important; border-radius:13px !important; color:#6B8093 !important;
  font-size:12px !important; line-height:1.15 !important; font-weight:850 !important;
}
.app-bottom-nav a b, .bottom-inner a b { font-size:21px !important; line-height:1 !important; font-weight:950 !important; }
.app-bottom-nav a.on, .bottom-inner a.on { color:#FFFFFF !important; background:#173F5D !important; box-shadow:0 4px 10px rgba(23,63,93,.20) !important; }

/* Safety: no global transforms, no expensive blur, no interaction selector changes. */
@media (max-width: 640px) {
  .section-head { margin-top:22px !important; }
  .daily-home > .daily-card { margin:12px 0 !important; padding:14px !important; }
  .home-portfolio-grid { grid-template-columns:repeat(3,minmax(0,1fr)) !important; }
  .home-metric { padding:10px 8px !important; }
  .home-metric small { font-size:10.5px !important; }
  .home-metric b { font-size:clamp(16px,4.2vw,20px) !important; }
  .home-metric-main b { font-size:clamp(28px,7.6vw,35px) !important; }
  .impact-leads { grid-template-columns:repeat(2,minmax(0,1fr)) !important; }
  .impact-lead { padding:11px 10px !important; }
  .rank-spotlight { padding:15px !important; }
  .rank-card .name { font-size:16px !important; }
  .rank-card .rank-return { font-size:19px !important; }
  .history-period-head { font-size:16px !important; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { scroll-behavior:auto !important; animation-duration:.001ms !important; animation-iteration-count:1 !important; transition-duration:.001ms !important; }
}


/* V238 refinement: fix the iOS safe-area/header geometry and preserve semantic colors. */
.app-header {
  position: fixed !important;
  top: 0 !important;
  left: 0 !important;
  right: 0 !important;
  z-index: 140 !important;
  box-sizing: border-box !important;
  padding-top: max(62px, calc(env(safe-area-inset-top, 0px) + 10px)) !important;
  padding-bottom: 13px !important;
  background: linear-gradient(
    180deg,
    #F2F6FA 0px,
    #F2F6FA max(52px, calc(env(safe-area-inset-top, 0px) + 3px)),
    #143852 max(52px, calc(env(safe-area-inset-top, 0px) + 3px)),
    #205779 100%
  ) !important;
  border-bottom: 3px solid #70B0D7 !important;
  border-radius: 0 0 18px 18px !important;
  overflow: visible !important;
}
.app-header .eyebrow, header .eyebrow {
  position: relative !important;
  z-index: 1 !important;
  max-width: calc(100% - 92px) !important;
  color: #D8ECF8 !important;
  font-size: 11px !important;
  font-weight: 950 !important;
  letter-spacing: .14em !important;
  line-height: 1.3 !important;
  white-space: nowrap !important;
  overflow: hidden !important;
  text-overflow: ellipsis !important;
}
.app-header h1, header h1 {
  position: relative !important;
  z-index: 1 !important;
  margin: 5px 0 4px !important;
  color: #FFFFFF !important;
  font-size: clamp(30px, 7.8vw, 36px) !important;
  font-weight: 950 !important;
  line-height: 1.05 !important;
  letter-spacing: -.04em !important;
  overflow-wrap: anywhere !important;
}
.app-header .dateline, header .dateline {
  position: relative !important;
  z-index: 1 !important;
  color: #DFEDF6 !important;
  font-size: 13px !important;
  line-height: 1.3 !important;
  font-weight: 800 !important;
}
.app-header .page-back {
  top: max(62px, calc(env(safe-area-inset-top, 0px) + 8px)) !important;
  right: 14px !important;
}
@media (max-width: 699px) {
  .wrap {
    padding-top: max(160px, calc(env(safe-area-inset-top, 0px) + 105px)) !important;
    padding-bottom: calc(104px + env(safe-area-inset-bottom, 0px)) !important;
  }
  #app-page-content { padding-top: 5px !important; }
  .app-header { padding-left: 18px !important; padding-right: 18px !important; }
}
@media (min-width: 700px) {
  .wrap { padding-top: 122px !important; }
  .app-header { padding-top: 18px !important; background:linear-gradient(135deg,#143852,#205779) !important; }
}

/* Ranking situation is a light summary surface; only the champion gets the dark treatment. */
.rank-situation {
  background: #FFFFFF !important;
  border-color: #D5E1EB !important;
  color: #142B42 !important;
  box-shadow: 0 5px 18px rgba(20,48,75,.055) !important;
}
.rank-situation-title h2, .rank-situation h2, .rank-situation h3 {
  color: #142F47 !important;
}
.rank-situation .rank-situation-badge {
  color: #245B82 !important;
  background: #EAF2F8 !important;
  border-color: #D0E1EF !important;
}
.rank-situation .rank-situation-panel {
  margin: 8px 0 !important;
  padding: 12px !important;
  border: 1px solid #D9E5EF !important;
  border-radius: 14px !important;
  background: #F4F8FB !important;
  color: #142B42 !important;
}
.rank-situation .daily-section-title span {
  color: #526B82 !important;
  font-size: 13px !important;
  font-weight: 800 !important;
}
.rank-situation .rank-situation-grid {
  display: grid !important;
  grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  gap: 10px !important;
}
.rank-situation .rank-situation-item {
  min-width: 0 !important;
  padding: 10px !important;
  border: 1px solid #D9E5EF !important;
  border-left: 3px solid #A8C8DF !important;
  border-radius: 11px !important;
  background: #F4F8FB !important;
}
.rank-situation .rank-situation-item small,
.rank-situation .rank-situation-sub {
  color: #526B82 !important;
  font-weight: 750 !important;
}
.rank-situation .rank-situation-item {
  display: flex !important;
  flex-direction: column !important;
  align-items: flex-start !important;
  justify-content: flex-start !important;
  gap: 4px !important;
}
.rank-situation .rank-situation-item small { font-size: 11px !important; line-height: 1.25 !important; }
.rank-situation .rank-situation-item b {
  display: block !important;
  width: 100% !important;
  margin: 0 !important;
  color: #173B59 !important;
  font-size: clamp(18px, 4.5vw, 22px) !important;
  line-height: 1.18 !important;
  font-weight: 950 !important;
  overflow-wrap: anywhere !important;
}
.rank-situation .rank-situation-sub { display: block !important; font-size: 11px !important; line-height: 1.3 !important; }
.rank-situation .rank-situation-item b.up,
.rank-situation .rank-situation-item b.positive { color: #D83D35 !important; }
.rank-situation .rank-situation-item b.down,
.rank-situation .rank-situation-item b.negative { color: #078451 !important; }

/* Workbench: clear status line and separated controls; keep all data chips visible. */
.wb-status {
  display: inline-flex !important;
  position: static !important;
  width: fit-content !important;
  max-width: 100% !important;
  margin: 8px 0 12px !important;
  padding: 7px 10px !important;
  border: 1px solid #CFE0EC !important;
  border-radius: 10px !important;
  background: #E8F2F9 !important;
  color: #285A7B !important;
  white-space: normal !important;
  line-height: 1.4 !important;
}
.wb-asset-tabs { margin: 0 0 10px !important; }
.wb-tabs { margin: 8px 0 12px !important; }
.wb-tools { margin-top: 8px !important; }

/* Workbench: do not hide the institutional/signal chips; place them on a dedicated row. */
.wb-row {
  grid-template-areas: "main arrow" "price score" "institutional signal" !important;
}
.wb-row > .wb-institutional {
  grid-area: institutional !important;
  display: inline-flex !important;
  justify-self: start !important;
  min-width: 0 !important;
  color: #526B82 !important;
  font-size: 11px !important;
  font-weight: 800 !important;
}
.wb-row > .wb-signal {
  grid-area: signal !important;
  display: inline-flex !important;
  justify-self: end !important;
  min-width: 0 !important;
  color: #245B82 !important;
  font-size: 11px !important;
  font-weight: 850 !important;
}

/* Keep compact screens readable without clipping high-priced stocks or long names. */
@media (max-width: 390px) {
  .position-card-top { grid-template-columns:minmax(0,1fr) minmax(96px,36%) !important; }
  .position-card-price b, [data-position-price] {
    font-size: clamp(19px,5.2vw,23px) !important;
    letter-spacing: -.045em !important;
  }
  .position-card-title h3 { font-size: clamp(16px,4.3vw,19px) !important; }
  .market-strip { gap:7px !important; }
  .market-strip > span { padding:11px 10px !important; }
  .home-metric { border-radius:12px !important; }
  .rank-card .rank-row-main { grid-template-columns:30px minmax(0,1fr) auto !important; }
/* V267：Google 綁定入口加上可辨識文字；避免只有 G 圖示而不知用途。 */
.app-header .app-account-link{z-index:3;max-width:calc(100vw - 28px)}
/* V267：LINE 內建瀏覽器盤前頁緊貼固定頁首，移除不必要的大段空白。 */
.app-page-content:has(.premarket-market-card){margin-top:0!important;padding-top:0!important}
.app-page-content:has(.premarket-market-card)>.premarket-market-card{margin-top:0!important}
.app-page-content:has(.premarket-market-card) .premarket-meta{margin-top:0!important}
.app-page-content:has(.premarket-market-card) .premarket-market-card:first-child{transform:none!important}
/* V268：籌碼超人改修實際 /web/chips 卡片；強制覆蓋舊版手機 display:block。 */
.chips-section .chips-row-rich{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(92px,auto)!important;gap:12px!important;align-items:center!important;text-align:left!important}
.chips-section .chips-row-rich>div{grid-column:1;min-width:0;text-align:left!important}
.chips-section .chips-row-rich>strong{grid-column:2;grid-row:1;justify-self:end;align-self:center;max-width:132px;text-align:right;white-space:normal;overflow-wrap:anywhere}
.chips-section .chips-row-rich>div>b,.chips-section .chips-row-rich>div>small{ text-align:left!important }
@media(max-width:620px){.chips-section .chips-row-rich{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(82px,100px)!important;gap:9px!important;padding:13px 0!important}.chips-section .chips-row-rich>strong{display:block!important;grid-column:2;grid-row:1;margin:0!important;max-width:100px;font-size:12px;padding:7px 6px}.chips-section .chips-row-rich>div{grid-column:1;grid-row:1}}
@media(max-width:360px){.chips-section .chips-row-rich{grid-template-columns:minmax(0,1fr) 78px!important;gap:7px!important}.chips-section .chips-row-rich>strong{max-width:78px;font-size:11px;padding:6px 4px}}
/* V268：盤前頁在 LINE WebView 的固定頁首下緊接內容，清除容器與第一張卡片的累積間距。 */
#app-page-content:has(.premarket-market-card){margin-top:0!important;padding-top:0!important;transform:none!important}
#app-page-content:has(.premarket-market-card) .premarket-market-card:first-child{margin-block-start:0!important;position:relative;top:0!important}
#app-page-content:has(.premarket-market-card) .premarket-meta:first-child{margin-block-start:0!important}
/* V267：籌碼超人卡片使用明確的左右資訊分區，避免主文被壓成窄欄。 */
.wb-chip-card .wb-chip-row{display:grid!important;grid-template-columns:minmax(0,1.35fr) minmax(92px,.72fr) minmax(110px,.82fr) 16px!important;grid-template-areas:"main price meta arrow" "main price meta arrow"!important;gap:10px!important;align-items:center!important;padding:15px 12px!important;min-width:0!important;text-align:left!important}
.wb-chip-card .wb-chip-row>.wb-row-main{grid-area:main!important;min-width:0!important;align-self:start!important}
.wb-chip-card .wb-chip-amount{grid-area:price!important;display:flex!important;flex-direction:column!important;align-items:flex-end!important;justify-content:center!important;min-width:0!important;text-align:right!important}
.wb-chip-card .wb-chip-meta{grid-area:meta!important;display:flex!important;flex-direction:column!important;align-items:flex-end!important;justify-content:center!important;min-width:0!important;text-align:right!important}
.wb-chip-card .wb-chip-row>span:last-child{grid-area:arrow!important;justify-self:end!important}
.wb-chip-card .wb-chip-direction{display:inline-block!important;max-width:100%!important;width:fit-content!important;padding:5px 8px!important;border-radius:8px!important;line-height:1.4!important;overflow-wrap:anywhere!important}
.wb-chip-card .wb-chip-note,.wb-chip-card .wb-chip-split{display:block!important;line-height:1.55!important;overflow-wrap:anywhere!important;word-break:break-word!important}
.wb-chip-card .wb-chip-amount>b,.wb-chip-card .wb-chip-meta>b{font-size:clamp(12px,3.4vw,17px)!important;line-height:1.35!important;overflow-wrap:anywhere!important}
.wb-chip-card .wb-chip-amount>small,.wb-chip-card .wb-chip-meta>small{font-size:10px!important;line-height:1.5!important;overflow-wrap:anywhere!important}
@media(max-width:620px){
 .wb-chip-card .wb-chip-row{grid-template-columns:minmax(0,1.2fr) minmax(76px,.8fr)!important;grid-template-areas:"main main" "price meta" "arrow arrow"!important;gap:10px 12px!important;padding:13px 12px!important}
 .wb-chip-card .wb-chip-row>.wb-row-main{grid-area:main!important}
 .wb-chip-card .wb-chip-amount{grid-area:price!important;align-items:flex-start!important;text-align:left!important;padding-top:9px;border-top:1px solid #e8eef3}
 .wb-chip-card .wb-chip-meta{grid-area:meta!important;align-items:flex-end!important;text-align:right!important;padding-top:9px;border-top:1px solid #e8eef3}
 .wb-chip-card .wb-chip-row>span:last-child{grid-area:arrow!important;display:none!important}
 .wb-chip-card .wb-chip-note{font-size:12px!important}
 .wb-chip-card .wb-chip-amount>b,.wb-chip-card .wb-chip-meta>b{font-size:13px!important}
}

}


/* Finishing touches: solid bottom bar and padded champion-detail control. */
.app-bottom-nav, .bottom-nav {
  background: #FFFFFF !important;
  opacity: 1 !important;
  backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important;
}
.rank-card.rank-champion details > summary,
.rank-champion details > summary {
  display: flex !important;
  align-items: center !important;
  min-height: 44px !important;
  margin-top: 12px !important;
  padding: 10px 13px !important;
  border: 1px solid #D8E7F0 !important;
  border-radius: 12px !important;
  background: #F1F7FB !important;
  color: #214F70 !important;
  font-size: 13px !important;
  font-weight: 950 !important;
}


/* Local navigation feedback: keep the current page visible while the next fragment loads. */
#app-page-local-loading{
  display:flex;align-items:center;gap:9px;margin:0 0 12px;padding:10px 12px;
  border:2px solid #8AAFC6;border-radius:11px;background:#F4FAFE;color:#173F59;
  font-size:12px;font-weight:800;line-height:1.4;box-shadow:0 3px 10px rgba(34,73,100,.045);
}
#app-page-local-loading .app-local-elapsed{margin-left:auto;white-space:nowrap;color:#183F5A;font-size:12px;font-variant-numeric:tabular-nums;font-weight:950}
#app-page-local-loading .app-local-spinner{
  width:16px;height:16px;flex:0 0 16px;border:2px solid #D4E2EC;
  border-top-color:#4F86A9;border-radius:50%;animation:app-local-spin .75s linear infinite;
}
@keyframes app-local-spin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){#app-page-local-loading .app-local-spinner{animation:none;border-top-color:#D4E2EC}}


/* V250 leaderboard palette: bright fintech surface, neutral rank hierarchy, red gains / green losses. */
#app-page-content .rank-situation,
#app-page-content .rank-spotlight,
#app-page-content .leaderboard-history {
  color:#20384B !important;background:#FFFFFF !important;border-color:#D7E3EC !important;
  box-shadow:0 4px 16px rgba(30,64,88,.045) !important;
}
#app-page-content .rank-situation .rank-situation-title h2,
#app-page-content .rank-situation .rank-situation-title h3,
#app-page-content .rank-situation .daily-section-title h2,
#app-page-content .rank-situation h2 {
  color:#20384B !important;
}
#app-page-content .rank-situation .rank-situation-badge,
#app-page-content .rank-tabs {
  background:#EEF4F8 !important;border-color:#D8E5EE !important;color:#365B75 !important;
}
#app-page-content .rank-tabs a,
#app-page-content .rank-tabs button {color:#4A657A !important;}
#app-page-content .rank-tabs .on,
#app-page-content .rank-tabs a.on,
#app-page-content .rank-tabs button.on {
  color:#234B68 !important;background:#FFFFFF !important;border-color:#BFD4E2 !important;
  box-shadow:0 2px 6px rgba(35,75,104,.06) !important;
}
#app-page-content .rank-situation .rank-situation-panel,
#app-page-content .rank-situation .rank-situation-item,
#app-page-content .my-rank-card {
  color:#29455B !important;background:#F5F8FA !important;border-color:#DCE6ED !important;
}
#app-page-content .rank-situation .rank-situation-item small,
#app-page-content .rank-situation .rank-situation-sub,
#app-page-content .my-rank-card small,
#app-page-content .my-rank-card span {color:#536D80 !important;}
#app-page-content .rank-situation .rank-situation-item b,
#app-page-content .my-rank-card b {color:#1E3E55 !important;}
#app-page-content .rank-situation .rank-situation-item b.up,
#app-page-content .rank-situation .rank-situation-item b.positive,
#app-page-content .my-rank-card .up {color:#D93025 !important;}
#app-page-content .rank-situation .rank-situation-item b.down,
#app-page-content .rank-situation .rank-situation-item b.negative,
#app-page-content .my-rank-card .down {color:#0B8F55 !important;}

#app-page-content .rank-card,
#app-page-content .rank-card.rank-champion,
#app-page-content .rank-card.rank-silver,
#app-page-content .rank-card.rank-bronze {
  color:#243F53 !important;background:#FFFFFF !important;border:1px solid #D8E4EC !important;
  border-left:3px solid #B8CCD9 !important;border-radius:15px !important;
  box-shadow:0 3px 12px rgba(30,64,88,.045) !important;transform:none !important;
}
#app-page-content .rank-card.rank-champion {border-left-color:#739DB8 !important;background:#FFFFFF !important;}
#app-page-content .rank-card.rank-silver {border-left-color:#B7C6D1 !important;}
#app-page-content .rank-card.rank-bronze {border-left-color:#C3B7A8 !important;}
#app-page-content .rank-card.rank-champion:before,
#app-page-content .rank-card.rank-champion:after,
#app-page-content .rank-card.rank-champion .rank-honour:before,
#app-page-content .rank-card.rank-champion .rank-honour:after {display:none !important;content:none !important;}
#app-page-content .rank-card .rank-number {
  color:#244B66 !important;background:#EAF2F7 !important;border:1px solid #D0E0EA !important;
}
#app-page-content .rank-card .name,
#app-page-content .rank-card.rank-champion .name,
#app-page-content .rank-card.rank-champion .rank-number {color:#20394D !important;}
#app-page-content .rank-card .rank-meta,
#app-page-content .rank-card .rank-meta span,
#app-page-content .rank-card .rank-movement,
#app-page-content .rank-card .rank-private,
#app-page-content .rank-card.rank-champion .rank-meta,
#app-page-content .rank-card.rank-champion .rank-movement,
#app-page-content .rank-card.rank-champion .rank-private {color:#526C7F !important;}
#app-page-content .rank-card .rank-return.up,
#app-page-content .rank-card .rank-detail-body .num.up,
#app-page-content .rank-card.rank-champion .rank-return.up {color:#D93025 !important;font-weight:950 !important;}
#app-page-content .rank-card .rank-return.down,
#app-page-content .rank-card .rank-detail-body .num.down,
#app-page-content .rank-card.rank-champion .rank-return.down {color:#0B8F55 !important;font-weight:950 !important;}
#app-page-content .rank-card .rank-return.flat,
#app-page-content .rank-card.rank-champion .rank-return.flat {color:#3C586D !important;}
#app-page-content .rank-card .rank-honour {border-bottom:1px solid #DFE8EE !important;background:transparent !important;}
#app-page-content .rank-card .rank-honour b,
#app-page-content .rank-card .rank-tier b {color:#24485F !important;}
#app-page-content .rank-card .rank-honour small,
#app-page-content .rank-card .rank-tier small,
#app-page-content .rank-card .rank-champion-prompt {color:#637A8C !important;}
#app-page-content .rank-card .rank-detail > summary,
#app-page-content .rank-card.rank-champion .rank-detail > summary,
#app-page-content .rank-card .rank-card-detail > summary {
  color:#315C78 !important;background:#F1F6F9 !important;border:1px solid #D7E4EC !important;
}
#app-page-content .rank-card .rank-detail-body > span,
#app-page-content .rank-card.rank-champion .rank-detail-body > span {
  color:#29465B !important;border-color:#DCE6ED !important;background:#F7F9FB !important;
}
#app-page-content .rank-card .rank-detail-body > span em,
#app-page-content .rank-card.rank-champion .rank-detail-body > span em {color:#62798A !important;}
#app-page-content .rank-chart-panel {background:#FFFFFF !important;border-color:#DEE7EE !important;}
#app-page-content .rank-chart-panel > div:first-child {color:#20394D !important;}
#app-page-content .rank-chart-panel .sub,
#app-page-content .rank-chart-panel .legend span,
#app-page-content .rank-chart-panel svg text {color:#526C7F !important;fill:#526C7F !important;}
#app-page-content .history-period {background:#FFFFFF !important;border-color:#DEE7EE !important;}
#app-page-content .history-period-head {background:#F1F5F8 !important;border-color:#DCE6ED !important;}
#app-page-content .history-period-head b,
#app-page-content .history-name {color:#20394D !important;}
/* V251: 強化排行榜可讀性，不再使用淡到看不清的文字與邊框。 */
#app-page-content .rank-situation,#app-page-content .rank-spotlight,#app-page-content .rank-card,#app-page-content .leaderboard-history,#app-page-content .rank-chart-panel {border-color:#A8BAC9!important;box-shadow:0 3px 0 rgba(25,55,78,.07),0 8px 22px rgba(25,55,78,.09)!important;}
#app-page-content .rank-card {border:2px solid #B7C6D2!important;background:#FFFFFF!important;color:#142B3D!important;}
#app-page-content .rank-card.rank-champion {border:2px solid #477FA3!important;border-left:7px solid #245F86!important;background:#F0F7FC!important;}
#app-page-content .rank-card.rank-silver {border-left:7px solid #667D8E!important;background:#F7F9FB!important;}
#app-page-content .rank-card.rank-bronze {border-left:7px solid #8B6A4C!important;background:#FFF9F2!important;}
#app-page-content .rank-card .name,#app-page-content .rank-card .rank-meta,#app-page-content .rank-card .rank-meta span,#app-page-content .rank-card .rank-movement,#app-page-content .rank-card .rank-private,#app-page-content .rank-card .rank-detail-body>span {color:#243746!important;}
#app-page-content .rank-card .rank-meta,#app-page-content .rank-card .rank-movement,#app-page-content .rank-card .rank-private {font-weight:650!important;}
#app-page-content .rank-card .rank-return,#app-page-content .rank-card .rank-return.up,#app-page-content .rank-card .rank-detail-body .num.up {color:#C5221F!important;font-size:clamp(22px,5vw,28px)!important;font-weight:1000!important;text-shadow:0 1px 0 rgba(197,34,31,.08)!important;}
#app-page-content .rank-card .rank-return.down,#app-page-content .rank-card .rank-detail-body .num.down {color:#087443!important;font-size:clamp(22px,5vw,28px)!important;font-weight:1000!important;}
#app-page-content .rank-card .rank-return.flat {color:#334155!important;font-weight:900!important;}
#app-page-content .rank-card .rank-number {color:#FFFFFF!important;background:#244E68!important;border:1px solid #173C53!important;min-width:38px!important;min-height:38px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;border-radius:10px!important;}
#app-page-content .rank-card .rank-detail>summary,#app-page-content .rank-card .rank-card-detail>summary {color:#163E58!important;background:#E5F0F7!important;border:1px solid #8BAEC5!important;font-weight:900!important;}
#app-page-content .rank-situation .rank-situation-item small,#app-page-content .rank-situation .rank-situation-sub,#app-page-content .my-rank-card small,#app-page-content .my-rank-card span {color:#354F63!important;font-weight:650!important;}
#app-page-content .rank-situation .rank-situation-item b.up,#app-page-content .rank-situation .rank-situation-item b.positive,#app-page-content .my-rank-card .up {color:#C5221F!important;font-weight:1000!important;}
#app-page-content .rank-situation .rank-situation-item b.down,#app-page-content .rank-situation .rank-situation-item b.negative,#app-page-content .my-rank-card .down {color:#087443!important;font-weight:1000!important;}
#app-page-content .rank-tabs .on,#app-page-content .rank-tabs a.on,#app-page-content .rank-tabs button.on {background:#244E68!important;color:#FFFFFF!important;border:2px solid #173C53!important;box-shadow:none!important;}
#app-page-content .rank-source-note,#app-page-content .history-note,#app-page-content .rank-chart-panel .sub {color:#344B5D!important;font-weight:600!important;}
/* Also apply on direct/full-page responses where the #app-page-content shell is absent. */
.rank-card {border:2px solid #B7C6D2!important;background:#FFFFFF!important;color:#142B3D!important;box-shadow:0 3px 0 rgba(25,55,78,.07),0 8px 22px rgba(25,55,78,.09)!important;}
.rank-card.rank-champion {border:2px solid #477FA3!important;border-left:7px solid #245F86!important;background:#F0F7FC!important;}
.rank-card.rank-silver {border-left:7px solid #667D8E!important;background:#F7F9FB!important;}
.rank-card.rank-bronze {border-left:7px solid #8B6A4C!important;background:#FFF9F2!important;}
.rank-card .name,.rank-card .rank-meta,.rank-card .rank-meta span,.rank-card .rank-movement,.rank-card .rank-private,.rank-card .rank-detail-body>span {color:#243746!important;}
.rank-card .rank-return,.rank-card .rank-return.up,.rank-card .rank-detail-body .num.up {color:#C5221F!important;font-size:clamp(22px,5vw,28px)!important;font-weight:1000!important;}
.rank-card .rank-return.down,.rank-card .rank-detail-body .num.down {color:#087443!important;font-size:clamp(22px,5vw,28px)!important;font-weight:1000!important;}
.rank-card .rank-number {color:#FFFFFF!important;background:#244E68!important;border:1px solid #173C53!important;min-width:38px!important;min-height:38px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;border-radius:10px!important;}
.rank-situation .rank-situation-item small,.rank-situation .rank-situation-sub,.my-rank-card small,.my-rank-card span {color:#354F63!important;font-weight:650!important;}
.rank-situation .rank-situation-item b.up,.rank-situation .rank-situation-item b.positive,.my-rank-card .up {color:#C5221F!important;font-weight:1000!important;}
.rank-situation .rank-situation-item b.down,.rank-situation .rank-situation-item b.negative,.my-rank-card .down {color:#087443!important;font-weight:1000!important;}
.wb-load-elapsed{display:inline-block;margin-left:7px;padding:3px 7px;border-radius:7px;background:#173F59;color:#fff!important;font-size:11px;font-weight:950;font-variant-numeric:tabular-nums;white-space:nowrap;}
.wb-load-error{border:2px solid #B42318!important;background:#FFF4F2!important;color:#7A271A!important;padding:18px!important;border-radius:12px!important;}
.wb-load-error b{display:block;color:#B42318!important;font-size:16px!important;}.wb-load-error small{display:block;margin-top:6px;color:#7A271A!important;line-height:1.6!important;}
#app-page-content .history-rank {color:#63798B !important;}
#app-page-content .history-return.up,
#app-page-content .history-rank-row .num.up {color:#D93025 !important;}
#app-page-content .history-return.down,
#app-page-content .history-rank-row .num.down {color:#0B8F55 !important;}
#app-page-content .history-more summary {color:#315C78 !important;}


/* V252 FINTECH REDESIGN — no large navy header; strong ink, clean neutral surfaces, clearer ranking contrast. */
:root {
  --v252-paper:#F2F4F7 !important;
  --v252-card:#FFFFFF !important;
  --v252-ink:#111827 !important;
  --v252-muted:#344054 !important;
  --v252-line:#AAB4C0 !important;
  --v252-up:#C5221F !important;
  --v252-down:#087443 !important;
}
html, body { background:#F2F4F7 !important; color:#111827 !important; }
.app-header {
  background:linear-gradient(180deg,#FBFCFD 0%,#F1F4F6 100%) !important;
  color:#111827 !important;
  border:0 !important;
  border-bottom:3px solid #0F766E !important;
  border-radius:0 0 14px 14px !important;
  box-shadow:0 4px 14px rgba(16,24,40,.08) !important;
}
.app-header .eyebrow, header .eyebrow { color:#475467 !important; text-shadow:none !important; }
.app-header h1, header h1 { color:#101828 !important; text-shadow:none !important; }
.app-header .dateline, header .dateline { color:#475467 !important; }
.app-header .page-back a {
  background:#FFFFFF !important; color:#1D2939 !important;
  border:1px solid #98A2B3 !important; box-shadow:0 1px 2px rgba(16,24,40,.08) !important;
}
@media (min-width:700px) {
  .app-header { background:linear-gradient(135deg,#FFFFFF 0%,#F1F4F6 100%) !important; }
}
.daily-hero .eyebrow { color:#0F766E !important; }
.daily-hero h1 { color:#101828 !important; }
.daily-hero > p { color:#344054 !important; }
.market-strip > span:first-child {
  background:#FFFFFF !important; color:#344054 !important;
  border:1px solid #98A2B3 !important; border-top:4px solid #0F766E !important;
  box-shadow:0 3px 10px rgba(16,24,40,.06) !important;
}
.market-strip > span:first-child b { color:#101828 !important; }
.market-strip > span:first-child small { color:#475467 !important; }
.home-metric-main {
  background:#FFFFFF !important; color:#101828 !important;
  border:1px solid #98A2B3 !important; border-top:4px solid #0F766E !important;
  box-shadow:0 3px 10px rgba(16,24,40,.06) !important;
}
.home-metric-main small,.home-metric-main span,.home-metric-main p { color:#475467 !important; }
.home-metric-main b,.home-metric-main strong { color:#101828 !important; }

/* Ranking overview and participant cards: dark labels and lines, high-salience red/green returns. */
#app-page-content .rank-situation,
#app-page-content .rank-spotlight,
#app-page-content .leaderboard-history,
.rank-situation,.rank-spotlight,.leaderboard-history {
  background:#FFFFFF !important; color:#101828 !important;
  border:2px solid #98A2B3 !important;
  box-shadow:0 4px 14px rgba(16,24,40,.08) !important;
}
#app-page-content .rank-situation h2,
#app-page-content .rank-situation h3,
#app-page-content .rank-situation-title,
.rank-situation h2,.rank-situation h3 { color:#101828 !important; font-weight:950 !important; }
#app-page-content .rank-situation .rank-situation-panel,
#app-page-content .rank-situation .rank-situation-item,
#app-page-content .my-rank-card,
.rank-situation .rank-situation-panel,
.rank-situation .rank-situation-item,.my-rank-card {
  background:#F2F4F7 !important; color:#1D2939 !important;
  border:1px solid #98A2B3 !important; border-radius:12px !important;
}
#app-page-content .rank-situation .rank-situation-item small,
#app-page-content .rank-situation .rank-situation-sub,
#app-page-content .my-rank-card small,
#app-page-content .my-rank-card span,
.rank-situation .rank-situation-item small,
.rank-situation .rank-situation-sub,.my-rank-card small,.my-rank-card span {
  color:#344054 !important; font-size:12px !important; font-weight:750 !important;
}
#app-page-content .rank-situation .rank-situation-item b,
#app-page-content .my-rank-card b,
.rank-situation .rank-situation-item b,.my-rank-card b { color:#101828 !important; font-weight:950 !important; }
#app-page-content .rank-tabs,
.rank-tabs { background:#E4E7EC !important; border:1px solid #98A2B3 !important; }
#app-page-content .rank-tabs a,#app-page-content .rank-tabs button,
.rank-tabs a,.rank-tabs button { color:#344054 !important; font-weight:900 !important; }
#app-page-content .rank-tabs .on,#app-page-content .rank-tabs a.on,#app-page-content .rank-tabs button.on,
.rank-tabs .on,.rank-tabs a.on,.rank-tabs button.on {
  background:#1D2939 !important; color:#FFFFFF !important; border:2px solid #111827 !important;
}
#app-page-content .rank-card,.rank-card {
  background:#FFFFFF !important; color:#101828 !important;
  border:2px solid #AAB4C0 !important; border-left:6px solid #667085 !important;
  border-radius:15px !important;
  box-shadow:0 3px 0 rgba(16,24,40,.07),0 6px 16px rgba(16,24,40,.07) !important;
}
#app-page-content .rank-card.rank-champion,.rank-card.rank-champion {
  background:#F0FDF9 !important; border:2px solid #0F766E !important;
  border-left:8px solid #0F766E !important;
}
#app-page-content .rank-card.rank-silver,.rank-card.rank-silver {
  background:#F8FAFC !important; border-left:7px solid #475467 !important;
}
#app-page-content .rank-card.rank-bronze,.rank-card.rank-bronze {
  background:#FFF9F2 !important; border-left:7px solid #9A4D00 !important;
}
#app-page-content .rank-card .name,#app-page-content .rank-card .rank-position,
#app-page-content .rank-card .rank-honour b,#app-page-content .rank-card .rank-tier b,
#app-page-content .rank-card.rank-champion .name,
.rank-card .name,.rank-card .rank-position,.rank-card .rank-honour b,.rank-card .rank-tier b {
  color:#101828 !important; font-size:16px !important; font-weight:950 !important;
}
#app-page-content .rank-card .rank-meta,
#app-page-content .rank-card .rank-meta span,
#app-page-content .rank-card .rank-movement,
#app-page-content .rank-card .rank-private,
#app-page-content .rank-card .rank-detail-body>span,
#app-page-content .rank-card .rank-honour small,
#app-page-content .rank-card .rank-tier small,
#app-page-content .rank-card .rank-champion-prompt,
.rank-card .rank-meta,.rank-card .rank-meta span,.rank-card .rank-movement,
.rank-card .rank-private,.rank-card .rank-detail-body>span,
.rank-card .rank-honour small,.rank-card .rank-tier small,.rank-card .rank-champion-prompt {
  color:#344054 !important; font-size:12px !important; line-height:1.55 !important; font-weight:700 !important;
}
#app-page-content .rank-card .rank-number,.rank-card .rank-number {
  background:#1D2939 !important; color:#FFFFFF !important;
  border:1px solid #101828 !important; border-radius:10px !important;
  min-width:38px !important; min-height:38px !important; font-weight:1000 !important;
}
#app-page-content .rank-card .rank-return,
#app-page-content .rank-card .rank-return.up,
#app-page-content .rank-card .rank-detail-body .num.up,
.rank-card .rank-return,.rank-card .rank-return.up,.rank-card .rank-detail-body .num.up {
  color:#C5221F !important; font-size:clamp(23px,5.3vw,29px) !important;
  font-weight:1000 !important; font-variant-numeric:tabular-nums !important;
}
#app-page-content .rank-card .rank-return.down,
#app-page-content .rank-card .rank-detail-body .num.down,
.rank-card .rank-return.down,.rank-card .rank-detail-body .num.down {
  color:#087443 !important; font-size:clamp(23px,5.3vw,29px) !important;
  font-weight:1000 !important; font-variant-numeric:tabular-nums !important;
}
#app-page-content .rank-card .rank-return.flat,
.rank-card .rank-return.flat { color:#344054 !important; font-weight:950 !important; }
#app-page-content .rank-card .rank-detail>summary,
#app-page-content .rank-card .rank-card-detail>summary,
.rank-card .rank-detail>summary,.rank-card .rank-card-detail>summary {
  background:#E4E7EC !important; color:#1D2939 !important;
  border:1px solid #98A2B3 !important; font-weight:950 !important;
}
#app-page-content .rank-card .rank-detail-body>span,
.rank-card .rank-detail-body>span { background:#F2F4F7 !important; border-color:#C0C7D0 !important; }
#app-page-content .rank-card .rank-detail-body>span em,
.rank-card .rank-detail-body>span em { color:#475467 !important; }
#app-page-content .rank-chart-panel,.rank-chart-panel { background:#FFFFFF !important; border:2px solid #AAB4C0 !important; }
#app-page-content .rank-chart-panel > div:first-child,.rank-chart-panel > div:first-child { color:#101828 !important; font-weight:950 !important; }
#app-page-content .rank-chart-panel .sub,
#app-page-content .rank-chart-panel .legend span,
#app-page-content .rank-chart-panel svg text,
.rank-chart-panel .sub,.rank-chart-panel .legend span,.rank-chart-panel svg text {
  color:#344054 !important; fill:#344054 !important; font-weight:700 !important;
}
#app-page-content .history-period,.history-period { background:#FFFFFF !important; border:1px solid #98A2B3 !important; }
#app-page-content .history-period-head,.history-period-head { background:#E4E7EC !important; border-bottom:1px solid #98A2B3 !important; }
#app-page-content .history-period-head b,#app-page-content .history-period-head strong,
#app-page-content .history-name,.history-period-head b,.history-period-head strong,.history-name { color:#101828 !important; font-weight:950 !important; }
#app-page-content .history-period-head span,#app-page-content .history-empty,
#app-page-content .history-note,.history-period-head span,.history-empty,.history-note { color:#344054 !important; font-weight:700 !important; }
#app-page-content .history-return.up,#app-page-content .history-rank-row .num.up,
.history-return.up,.history-rank-row .num.up { color:#C5221F !important; font-weight:950 !important; }
#app-page-content .history-return.down,#app-page-content .history-rank-row .num.down,
.history-return.down,.history-rank-row .num.down { color:#087443 !important; font-weight:950 !important; }
#app-page-content .rank-source-note,#app-page-content .rank-source-note * { color:#344054 !important; }
@media(max-width:640px) {
  #app-page-content .rank-card .rank-meta,.rank-card .rank-meta { font-size:12.5px !important; }
  #app-page-content .rank-card .rank-return,.rank-card .rank-return { font-size:22px !important; }
}

/* V252.1: replace the oversized navy/photo hero with a crisp light fintech header. */
#app-page-content .daily-fast-hero {
  display:block !important; position:relative !important; overflow:hidden !important;
  min-height:0 !important; height:auto !important; padding:0 !important;
  margin:0 -16px 14px !important; border-radius:0 0 18px 18px !important;
  background:#F8FAFC !important; color:#101828 !important;
  border:1px solid #D0D5DD !important; border-top:4px solid #0F766E !important;
  box-shadow:0 4px 12px rgba(16,24,40,.06) !important;
}
#app-page-content .daily-fast-hero-photo { display:none !important; }
#app-page-content .daily-fast-hero-copy {
  position:relative !important; inset:auto !important; z-index:1 !important;
  display:block !important; padding:20px 16px 16px !important;
  background:#F8FAFC !important; color:#101828 !important;
}
#app-page-content .daily-fast-hero-copy .eyebrow { color:#0F766E !important; font-size:11px !important; font-weight:900 !important; letter-spacing:.14em !important; text-shadow:none !important; }
#app-page-content .daily-fast-hero-copy h1 { color:#101828 !important; font-size:27px !important; line-height:1.25 !important; font-weight:950 !important; text-shadow:none !important; }
#app-page-content .daily-fast-hero-copy p,
#app-page-content .daily-fast-hero-copy .hero-description { color:#344054 !important; font-weight:600 !important; }
#app-page-content .daily-fast-hero-copy .daily-fast-market { display:grid !important; grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:8px !important; margin-top:12px !important; }
#app-page-content .daily-fast-hero-copy .daily-fast-market span {
  display:block !important; background:#FFFFFF !important; color:#1D2939 !important;
  border:1px solid #98A2B3 !important; border-radius:10px !important;
  padding:10px 11px !important; box-shadow:0 2px 4px rgba(16,24,40,.04) !important;
}
#app-page-content .daily-fast-hero-copy .daily-fast-market b { color:#101828 !important; font-size:18px !important; font-weight:950 !important; }
#app-page-content .daily-fast-hero-copy .daily-fast-market small { color:#475467 !important; font-size:11px !important; line-height:1.45 !important; font-weight:700 !important; }
#app-page-content .daily-fast-hero:before,
#app-page-content .daily-fast-hero:after { display:none !important; content:none !important; }
#app-page-content .daily-fast-sync { background:#FFFFFF !important; border:1px solid #98A2B3 !important; border-left:5px solid #0F766E !important; color:#1D2939 !important; box-shadow:none !important; }
#app-page-content .daily-fast-sync b { color:#101828 !important; font-weight:900 !important; }
#app-page-content .daily-fast-sync-copy span { color:#344054 !important; font-weight:600 !important; }

/* Strong readable return chips: saturated Taiwan red/green on tinted, outlined chips. */
#app-page-content .rank-card .rank-return.up,
#app-page-content .rank-card .rank-detail-body .num.up,
#app-page-content .history-return.up,
#app-page-content .history-rank-row .num.up {
  display:inline-flex !important; align-items:center !important; width:max-content !important;
  padding:4px 9px !important; border-radius:8px !important;
  background:#FEE4E2 !important; border:1px solid #FDA29B !important;
  color:#B42318 !important; font-weight:1000 !important;
}
#app-page-content .rank-card .rank-return.down,
#app-page-content .rank-card .rank-detail-body .num.down,
#app-page-content .history-return.down,
#app-page-content .history-rank-row .num.down {
  display:inline-flex !important; align-items:center !important; width:max-content !important;
  padding:4px 9px !important; border-radius:8px !important;
  background:#D1FADF !important; border:1px solid #6CE9A6 !important;
  color:#067647 !important; font-weight:1000 !important;
}
#app-page-content .rank-card .rank-return.flat { background:#EAECF0 !important; border:1px solid #98A2B3 !important; padding:4px 8px !important; border-radius:8px !important; color:#344054 !important; }
#app-page-content .rank-card .rank-meta,
#app-page-content .rank-card .rank-private,
#app-page-content .rank-card .rank-movement,
#app-page-content .rank-card .rank-detail-body,
#app-page-content .rank-situation .rank-situation-sub,
#app-page-content .rank-chart-panel .legend,
#app-page-content .leaderboard-history,
#app-page-content .rank-source-note { color:#1D2939 !important; font-weight:700 !important; }
#app-page-content .rank-card .rank-meta span,
#app-page-content .rank-card .rank-detail-body em,
#app-page-content .rank-card .rank-detail-body small,
#app-page-content .rank-chart-panel .sub,
#app-page-content .rank-chart-panel .legend span { color:#344054 !important; font-weight:750 !important; }
@media(max-width:640px) {
  #app-page-content .daily-fast-hero-copy { padding:18px 14px 14px !important; }
  #app-page-content .daily-fast-hero-copy h1 { font-size:25px !important; }
  #app-page-content .daily-fast-hero-copy .daily-fast-market { grid-template-columns:repeat(2,minmax(0,1fr)) !important; }
}


/* V253 FINAL LEADERBOARD CONTRAST SYSTEM — no pale-on-pale labels. */
#app-page-content .rank-situation,
#app-page-content .rank-card.rank-champion {
  background:linear-gradient(145deg,#172A38 0%,#263D4E 100%) !important;
  color:#F8FAFC !important;border:1px solid #40586A !important;border-left:5px solid #3C8C8A !important;
  border-radius:16px !important;box-shadow:0 8px 22px rgba(14,31,45,.18) !important;
}
#app-page-content .rank-situation { padding:15px 13px !important; margin-bottom:15px !important; }
#app-page-content .rank-situation .rank-situation-title h2,
#app-page-content .rank-situation .rank-situation-title h3,
#app-page-content .rank-situation h2,
#app-page-content .rank-situation h3 { color:#FFFFFF !important;font-weight:950 !important; }
#app-page-content .rank-situation .rank-situation-badge { color:#FFFFFF !important;background:#344F62 !important;border:1px solid #6F8797 !important; }
#app-page-content .rank-situation .rank-situation-panel,
#app-page-content .rank-situation .rank-situation-panel * { color:#E7EEF4 !important; }
#app-page-content .rank-situation .rank-situation-item { border-color:#516778 !important; }
#app-page-content .rank-situation .rank-situation-item small { color:#D4E0E8 !important;font-size:12px !important;font-weight:850 !important; }
#app-page-content .rank-situation .rank-situation-item b { color:#FFFFFF !important;font-size:clamp(22px,5.8vw,28px) !important;font-weight:950 !important; }
#app-page-content .rank-situation .rank-situation-item span,
#app-page-content .rank-situation .rank-situation-sub { color:#C5D4DF !important;font-size:11.5px !important;font-weight:750 !important; }
#app-page-content .rank-situation .rank-situation-item b.up,
#app-page-content .rank-situation .rank-situation-item b.positive { color:#FF958D !important; }
#app-page-content .rank-situation .rank-situation-item b.down,
#app-page-content .rank-situation .rank-situation-item b.negative { color:#68E0AD !important; }

#app-page-content .rank-tabs { background:#D8E1E8 !important;border:1px solid #AABCC9 !important; }
#app-page-content .rank-tabs button,
#app-page-content .rank-tabs a { color:#23394A !important;font-weight:900 !important;font-size:13px !important; }
#app-page-content .rank-tabs button.on,
#app-page-content .rank-tabs a.on { background:#1C3547 !important;color:#FFFFFF !important;border-color:#1C3547 !important; }
#app-page-content .rank-switch-note { color:#263D4F !important;background:#E0E8EE !important;border-left:4px solid #2D7777 !important;font-weight:750 !important; }
#app-page-content .rank-source-note,
#app-page-content .rank-list-caption,
#app-page-content .rank-switch-note { font-size:12px !important;line-height:1.6 !important; }
#app-page-content .rank-source-note { color:#334B5D !important;font-weight:750 !important; }

#app-page-content .rank-card.rank-champion { margin:12px 0 18px !important;padding:18px 14px 14px !important; }
#app-page-content .rank-card.rank-champion .rank-honour { color:#FFFFFF !important;background:#243D4E !important;border:1px solid #577082 !important;border-radius:12px !important; }
#app-page-content .rank-card.rank-champion .rank-honour b { color:#FFFFFF !important;font-weight:950 !important; }
#app-page-content .rank-card.rank-champion .rank-honour small { color:#D2DEE7 !important;font-weight:750 !important; }
#app-page-content .rank-card.rank-champion .name,
#app-page-content .rank-card.rank-champion .rank-number { color:#FFFFFF !important;font-weight:950 !important; }
#app-page-content .rank-card.rank-champion .rank-number { background:#344F62 !important;border:1px solid #678295 !important;border-radius:9px !important; }
#app-page-content .rank-card.rank-champion .rank-meta,
#app-page-content .rank-card.rank-champion .rank-meta span,
#app-page-content .rank-card.rank-champion .rank-movement,
#app-page-content .rank-card.rank-champion .rank-private,
#app-page-content .rank-card.rank-champion .rank-champion-prompt { color:#E1EAF0 !important;font-size:12.5px !important;font-weight:750 !important; }
#app-page-content .rank-card.rank-champion .rank-return { font-size:clamp(23px,6vw,29px) !important;font-weight:1000 !important; }
#app-page-content .rank-card .rank-return.up { display:inline-flex !important;justify-content:center;align-items:center;padding:5px 9px !important;border-radius:8px !important;
  color:#A61B1B !important;background:#FEE4E2 !important;border:1px solid #FCA5A5 !important;font-weight:1000 !important;letter-spacing:-.015em; }
#app-page-content .rank-card .rank-return.down { display:inline-flex !important;justify-content:center;align-items:center;padding:5px 9px !important;border-radius:8px !important;
  color:#05603A !important;background:#D1FADF !important;border:1px solid #6CE9A6 !important;font-weight:1000 !important;letter-spacing:-.015em; }
#app-page-content .rank-card .rank-return.flat { display:inline-flex !important;justify-content:center;align-items:center;padding:5px 9px !important;border-radius:8px !important;
  color:#344054 !important;background:#E4E7EC !important;border:1px solid #98A2B3 !important;font-weight:950 !important; }
#app-page-content .rank-card.rank-champion .rank-return.up { color:#8F1717 !important;background:#FFE0DD !important;border:1px solid #FF9A92 !important; }
#app-page-content .rank-card.rank-champion .rank-return.down { color:#065F46 !important;background:#B7F0D0 !important;border:1px solid #5ACB99 !important; }
#app-page-content .rank-card.rank-champion .rank-return.flat { color:#263746 !important;background:#F3F6F8 !important;border:1px solid #D0D9E0 !important; }

#app-page-content .rank-card:not(.rank-champion) {
  display:block !important;margin:0 0 10px !important;padding:14px 12px !important;
  border:1px solid #AEBECB !important;border-left:4px solid #647D90 !important;border-radius:12px !important;
  background:#FFFFFF !important;box-shadow:0 2px 6px rgba(24,44,60,.055) !important;color:#172B3A !important;
}
#app-page-content .rank-card:not(.rank-champion):nth-child(even) { background:#F0F4F7 !important; }
#app-page-content .rank-card:not(.rank-champion) .rank-number {
  display:inline-flex !important;align-items:center;justify-content:center;min-width:31px;height:31px;
  background:#273E50 !important;border:1px solid #273E50 !important;border-radius:9px !important;color:#FFFFFF !important;font-weight:1000 !important;
}
#app-page-content .rank-card:not(.rank-champion) .name { color:#172B3A !important;font-size:17px !important;font-weight:1000 !important;line-height:1.4 !important; }
#app-page-content .rank-card:not(.rank-champion) .rank-meta,
#app-page-content .rank-card:not(.rank-champion) .rank-meta span,
#app-page-content .rank-card:not(.rank-champion) .rank-movement,
#app-page-content .rank-card:not(.rank-champion) .rank-private { color:#334A5B !important;font-size:12.5px !important;font-weight:750 !important;line-height:1.55 !important; }
#app-page-content .rank-card:not(.rank-champion) .rank-movement { display:inline-flex !important;margin:5px 0;padding:3px 7px;border:1px solid #C5D0DA;border-radius:7px;background:#E7EDF2;color:#263D4F !important; }
#app-page-content .rank-card .rank-detail > summary,
#app-page-content .rank-card summary,
#app-page-content .history-more summary { color:#173F59 !important;background:#E3ECF2 !important;border:1px solid #B3C5D2 !important;border-radius:9px !important;font-size:13px !important;font-weight:950 !important; }
#app-page-content .rank-card.rank-champion .rank-detail > summary { color:#FFFFFF !important;background:#304B5E !important;border:1px solid #6A8496 !important; }
#app-page-content .rank-card .rank-detail-body > span { border-color:#C1CFDA !important;background:#FFFFFF !important;color:#253C4E !important; }
#app-page-content .rank-card .rank-detail-body > span em { color:#42596A !important;font-weight:800 !important; }
#app-page-content .rank-card .rank-detail-body > span > .num { font-weight:1000 !important; }

#app-page-content .rank-chart-panel { margin:12px 0 !important;padding:14px 12px !important;border:1px solid #B6C5D1 !important;border-radius:12px !important;background:#FFFFFF !important;box-shadow:0 2px 7px rgba(24,44,60,.04) !important; }
#app-page-content .rank-chart-panel > div:first-child { color:#172B3A !important;font-weight:1000 !important;font-size:18px !important; }
#app-page-content .rank-chart-panel .sub { color:#334A5B !important;font-size:12px !important;font-weight:700 !important; }
#app-page-content .rank-chart-panel .legend { border-top:1px solid #B9C7D2 !important; }
#app-page-content .rank-chart-panel .legend span { color:#263D4F !important;font-size:12px !important;font-weight:900 !important; }
#app-page-content .rank-chart-panel svg text { fill:#334A5B !important;font-weight:800 !important; }
#app-page-content .leaderboard-history { background:#FFFFFF !important;border:1px solid #AEBECB !important;border-top:4px solid #263F51 !important;border-radius:12px !important;padding:12px !important; }
#app-page-content .history-period { background:#FFFFFF !important;border:1px solid #B8C6D2 !important;border-radius:10px !important;margin:9px 0 !important;overflow:hidden; }
#app-page-content .history-period-head { background:#DDE6ED !important;border-bottom:1px solid #B6C5D0 !important; }
#app-page-content .history-period-head b { color:#172B3A !important;font-weight:1000 !important; }
#app-page-content .history-rank-row { background:#FFFFFF !important;border-bottom:1px solid #D0D9E0 !important; }
#app-page-content .history-rank-row:nth-child(even) { background:#F1F5F8 !important; }
#app-page-content .history-rank,
#app-page-content .history-name { color:#243A4B !important;font-weight:900 !important; }
#app-page-content .history-return,
#app-page-content .history-rank-row .num { font-weight:1000 !important; }
@media(max-width:420px) {
  #app-page-content .rank-card:not(.rank-champion) { padding:13px 10px !important; }
  #app-page-content .rank-card:not(.rank-champion) .rank-return { font-size:19px !important; }
  #app-page-content .rank-card:not(.rank-champion) .rank-meta,
  #app-page-content .rank-card:not(.rank-champion) .rank-meta span { font-size:12px !important; }
  #app-page-content .rank-situation .rank-situation-item small { font-size:11px !important; }
}





/* V9 FINAL FIX: make the empty/waiting participant state readable on its light surface.
   Older CSS forced pale text with !important while the panel background stayed pale gray. */
#app-page-content .rank-situation {
  background:linear-gradient(145deg,#FFFEFA 0%,#F7F4EA 100%) !important;
  color:#25372E !important;border:1px solid #CFC6B2 !important;
  border-top:4px solid #718268 !important;box-shadow:0 6px 18px rgba(58,63,45,.075) !important;
}
#app-page-content .rank-situation .rank-situation-title h2,
#app-page-content .rank-situation .rank-situation-title h3,
#app-page-content .rank-situation .rank-situation-title {color:#26382D !important;font-weight:900 !important;}
#app-page-content .rank-situation .rank-situation-badge {background:#E8EBDD !important;color:#354B38 !important;border:1px solid #B8C5AB !important;}
#app-page-content .rank-situation .rank-situation-panel {
  background:#F8F8F2 !important;color:#2E4333 !important;border:1px solid #D2D9CA !important;
  border-radius:13px !important;box-shadow:none !important;
}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-empty,
#app-page-content .rank-situation .rank-situation-panel .rank-situation-empty * {
  background:transparent !important;color:#344A38 !important;opacity:1 !important;
  -webkit-text-fill-color:#344A38 !important;text-shadow:none !important;
}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-empty {
  display:block !important;padding:16px !important;font-size:14px !important;line-height:1.9 !important;
  font-weight:650 !important;text-align:left !important;
}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-empty b,
#app-page-content .rank-situation .rank-situation-panel .rank-situation-empty strong {
  color:#21382A !important;-webkit-text-fill-color:#21382A !important;font-weight:900 !important;
}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item {background:#F8F8F2 !important;border-color:#D2D9CA !important;}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item small,
#app-page-content .rank-situation .rank-situation-panel .rank-situation-sub,
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item span {
  color:#4B604D !important;-webkit-text-fill-color:#4B604D !important;opacity:1 !important;font-weight:750 !important;
}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item b {color:#263B2C !important;-webkit-text-fill-color:#263B2C !important;}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item b.up,
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item b.positive {color:#B42318 !important;-webkit-text-fill-color:#B42318 !important;}
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item b.down,
#app-page-content .rank-situation .rank-situation-panel .rank-situation-item b.negative {color:#067647 !important;-webkit-text-fill-color:#067647 !important;}
#app-page-content .rank-explainer,
#app-page-content .rank-explainer-details,
#app-page-content .rank-explainer-content {color:#263746 !important;}
#app-page-content .rank-explainer-summary-title,
#app-page-content .rank-explainer-content b,
#app-page-content .rank-explainer-content strong {color:#1F3444 !important;-webkit-text-fill-color:#1F3444 !important;font-weight:850 !important;}
#app-page-content .rank-explainer-content p,
#app-page-content .rank-explainer-content li,
#app-page-content .rank-explainer-summary-lead {color:#344A5B !important;-webkit-text-fill-color:#344A5B !important;opacity:1 !important;}
#app-page-content .rank-explainer-periods > div {background:#F7F4EA !important;border:1px solid #D8CEBC !important;}
#app-page-content .rank-explainer-periods > div b {color:#3A4E3A !important;}
#app-page-content .rank-explainer-periods > div span {color:#4F5E50 !important;}
#app-page-content .rank-explainer-bottom {background:#EDF0E6 !important;color:#2F4432 !important;border-left-color:#718268 !important;}
#app-page-content .rank-explainer-bottom b {color:#243A2B !important;}
.auth-entry-page {background:#F3EEE3 !important;}
.auth-entry-page .app-header,.auth-entry-page .top-nav,.auth-entry-page .app-bottom-nav,.auth-entry-page .app-account-link {display:none !important;}

/* V254: Separate the history-back control from the Google/account action.
   On small screens both used to occupy the same upper-right area, causing the
   “上一頁” pill to cover the account/login control. The auth landing has its own
   navigation and must never render the shared back control. */
.app-header .page-back {
  position: absolute !important;
  top: calc(env(safe-area-inset-top, 0px) + 10px) !important;
  left: 16px !important;
  right: auto !important;
  z-index: 5 !important;
  margin: 0 !important;
  padding: 0 !important;
}
.app-header .page-back a {
  min-height: 34px !important;
  padding: 6px 11px !important;
  border-radius: 12px !important;
  background: #E8F1F7 !important;
  border: 1px solid #C7DCEB !important;
  color: #245B82 !important;
  box-shadow: none !important;
}
body.auth-entry-page .page-back,
body.auth-entry-page .app-header .page-back,
.auth-entry-page .page-back { display: none !important; }
/* V254: Separate back and account actions; V253: iOS Safari already places web content below its browser chrome. Avoid the old
   62px hard-coded top pad, keep the page heading visibly pinned, and place the load chip
   just beneath the fixed header instead of over the title. */
.app-header {
  position: fixed !important;
  top: 0 !important;
  left: 0 !important;
  right: 0 !important;
  z-index: 140 !important;
}
@media (max-width: 699px) {
  .app-header {
    padding-top: calc(env(safe-area-inset-top, 0px) + 12px) !important;
    padding-bottom: 10px !important;
  }
  .app-header .page-back {
    top: calc(env(safe-area-inset-top, 0px) + 10px) !important;
  }
  .wrap {
    padding-top: calc(env(safe-area-inset-top, 0px) + 125px) !important;
    padding-bottom: calc(104px + env(safe-area-inset-bottom, 0px)) !important;
  }
  #page-nav-progress-card.show {
    top: calc(env(safe-area-inset-top, 0px) + 108px) !important;
    padding: 8px 10px !important;
  }
}
@media (min-width: 700px) {
  #page-nav-progress-card.show {
    top: 108px !important;
  }
}

'''

# V274 visual-only polish. Intentionally CSS-only: do not modify data, calculations,
# routes, requests, event handlers, or existing interaction logic.
VISUAL_ONLY_POLISH_CSS = r"""
/* Shared rhythm: calmer borders and clearer hierarchy without changing page structure. */
body #app-page-content .rank-rows .rank-card {
  border-radius:18px !important;
  box-shadow:0 3px 13px rgba(20,48,75,.045) !important;
  margin-top:12px !important;
  margin-bottom:12px !important;
}
body #app-page-content .rank-rows .rank-card:not(.rank-champion) {
  border-color:#DCE5ED !important;
}
body #app-page-content .rank-rows .rank-card .rank-meta {
  row-gap:10px !important;
  column-gap:14px !important;
}
body #app-page-content .rank-rows .rank-card .rank-meta-label {
  color:#73879A !important;
  font-weight:650 !important;
}
body #app-page-content .rank-rows .rank-card .rank-meta-value {
  letter-spacing:-.015em !important;
}

/* Historical operation timeline: give the return figure enough horizontal room
   so a percentage never breaks into an awkward vertical-looking two-line number. */
body #app-page-content .rank-rows .rank-card .bot-history-timeline-item {
  grid-template-columns:72px minmax(0,1fr) !important;
  column-gap:8px !important;
}
body #app-page-content .rank-rows .rank-card .bot-history-timeline:before {
  left:67px !important;
}
body #app-page-content .rank-rows .rank-card .bot-history-dot {
  left:63px !important;
}
body #app-page-content .rank-rows .rank-card .bot-history-left {
  width:72px !important;
  max-width:72px !important;
  min-width:72px !important;
  padding-right:5px !important;
}
body #app-page-content .rank-rows .rank-card .bot-history-pnl {
  display:inline-block !important;
  width:auto !important;
  max-width:none !important;
  white-space:nowrap !important;
  word-break:keep-all !important;
  overflow-wrap:normal !important;
  font-size:11.5px !important;
  letter-spacing:-.045em !important;
  line-height:1.2 !important;
}

/* V275: ETF cards — repair narrow-column wrapping on mobile/tablet.
   Presentation only: retain ETF data, ranking, category tabs and click behavior. */
body #app-page-content .wb-shell #wb-rows .wb-etf-period,
body #app-page-content .wb-shell #wb-rows .wb-etf-category {
  width:100% !important;
  min-width:0 !important;
  max-width:100% !important;
  box-sizing:border-box !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-category {
  padding-left:12px !important;
  padding-right:12px !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-row {
  display:block !important;
  width:100% !important;
  min-width:0 !important;
  max-width:100% !important;
  box-sizing:border-box !important;
  writing-mode:horizontal-tb !important;
  text-align:left !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-row * {
  min-width:0 !important;
  max-width:100% !important;
  box-sizing:border-box !important;
  writing-mode:horizontal-tb !important;
  word-break:normal !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-top {
  display:grid !important;
  grid-template-columns:minmax(0,1fr) auto !important;
  align-items:start !important;
  gap:10px !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-title .wb-name {
  display:block !important;
  line-height:1.4 !important;
  overflow-wrap:anywhere !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-score {
  min-width:74px !important;
  white-space:nowrap !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-breakdown,
body #app-page-content .wb-shell #wb-rows .wb-etf-comment,
body #app-page-content .wb-shell #wb-rows .wb-etf-period-note {
  display:block !important;
  width:100% !important;
  line-height:1.6 !important;
  overflow-wrap:anywhere !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-metrics {
  display:grid !important;
  grid-template-columns:repeat(2,minmax(0,1fr)) !important;
  gap:7px !important;
  width:100% !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-metric {
  min-width:0 !important;
  overflow-wrap:anywhere !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-metric:last-child:nth-child(odd) {
  grid-column:1/-1 !important;
}
body #app-page-content .wb-shell #wb-rows .wb-etf-category-tabs {
  display:flex !important;
  width:100% !important;
  max-width:100% !important;
  box-sizing:border-box !important;
  overflow-x:auto !important;
}
body #app-page-content #wb-rows .wb-etf-period-title {
  display:block !important;
  line-height:1.5 !important;
  white-space:normal !important;
  overflow-wrap:anywhere !important;
}
@media (max-width:420px) {
  body #app-page-content .wb-shell #wb-rows .wb-etf-metrics {
    grid-template-columns:minmax(0,1fr) !important;
  }
  body #app-page-content .wb-shell #wb-rows .wb-etf-metric:last-child:nth-child(odd) {
    grid-column:auto !important;
  }
  body #app-page-content .wb-shell #wb-rows .wb-etf-row {
    padding:13px 11px !important;
  }
}

/* Workbench: keep the current stock information order, but soften the repeated-card effect. */
body #app-page-content .wb-row.wb-rich-row {
  border-radius:13px !important;
  border-color:#E0E8EF !important;
  box-shadow:none !important;
}
body #app-page-content .wb-row.wb-rich-row:nth-child(even) {
  background:#F8FAFC !important;
}
body #app-page-content .wb-row.wb-rich-row:hover {
  box-shadow:none !important;
  transform:none !important;
}
body #app-page-content .wb-row.wb-rich-row .wb-name {
  letter-spacing:-.025em !important;
}
body #app-page-content .wb-row.wb-rich-row .wb-fact-line,
body #app-page-content .wb-row.wb-rich-row .wb-score-parts {
  line-height:1.5 !important;
}

/* Today's dashboard: preserve the existing operation journal design and interaction.
   Only normalize surrounding section spacing and soften non-interactive panels. */
body #app-page-content .daily-home .daily-card {
  border-color:#DFE7EE !important;
  box-shadow:0 3px 12px rgba(20,48,75,.035) !important;
}
body #app-page-content .daily-home .daily-section-title {
  gap:10px !important;
}
body #app-page-content .daily-home .daily-section-title h2 {
  letter-spacing:-.025em !important;
}

/* Holdings: keep the current list and all detail controls; only refine card rhythm. */
body #app-page-content .position-card,
body #app-page-content .position-fast-card {
  border-radius:15px !important;
  box-shadow:0 2px 9px rgba(20,48,75,.035) !important;
}
body #app-page-content .position-card-title h3,
body #app-page-content .position-fast-card .position-card-title h3 {
  letter-spacing:-.025em !important;
}

@media (max-width:420px) {
  body #app-page-content .rank-rows .rank-card .bot-history-timeline-item {
    grid-template-columns:70px minmax(0,1fr) !important;
    column-gap:7px !important;
  }
  body #app-page-content .rank-rows .rank-card .bot-history-timeline:before {
    left:65px !important;
  }
  body #app-page-content .rank-rows .rank-card .bot-history-dot {
    left:61px !important;
  }
  body #app-page-content .rank-rows .rank-card .bot-history-left {
    width:70px !important;
    max-width:70px !important;
    min-width:70px !important;
  }
  body #app-page-content .rank-rows .rank-card .bot-history-pnl {
    font-size:11px !important;
  }
  body #app-page-content .wb-row.wb-rich-row {
    padding:12px !important;
    gap:8px 10px !important;
  }
}
/* V284 touch-state repair: keep portfolio/stock cards light during iOS press. */
body #app-page-content .position-card,
body #app-page-content .position-fast-card,
body #app-page-content .holding-card,
body #app-page-content .stock-card,
body #app-page-content .stock-row,
body #app-page-content .quote-card,
body #app-page-content .watch-card,
body #app-page-content .position-card:active,
body #app-page-content .position-fast-card:active,
body #app-page-content .holding-card:active,
body #app-page-content .stock-card:active,
body #app-page-content .stock-row:active,
body #app-page-content .quote-card:active,
body #app-page-content .watch-card:active {
  background-color:#FFFFFF !important;
  color:#172B40;
  filter:none !important;
  -webkit-tap-highlight-color:transparent !important;
}
body #app-page-content .position-card:active *,
body #app-page-content .position-fast-card:active *,
body #app-page-content .holding-card:active *,
body #app-page-content .stock-card:active *,
body #app-page-content .stock-row:active *,
body #app-page-content .quote-card:active *,
body #app-page-content .watch-card:active * { filter:none !important; }
body #app-page-content .position-card:active .position-card-top,
body #app-page-content .position-card:active .position-card-primary,
body #app-page-content .position-card:active .position-card-grid,
body #app-page-content .position-fast-card:active .position-card-top,
body #app-page-content .holding-card:active .card-head,
body #app-page-content .holding-card:active .card-body { background-color:#FFFFFF !important; }
body #app-page-content .position-card a:active,
body #app-page-content .position-card button:active,
body #app-page-content .position-fast-card a:active,
body #app-page-content .position-fast-card button:active,
body #app-page-content .holding-card a:active,
body #app-page-content .holding-card button:active {
  background-color:#EDF4FA !important; color:#245B82 !important;
  opacity:1 !important; -webkit-tap-highlight-color:transparent !important;
}

"""

# V2 template: shared visual system and responsive shell. Feature components retain their
# semantic classes and data/interaction behavior; this stylesheet standardizes presentation.
USER_UI_THEME_CSS = r'''
/* 網站風格的實際樣式在 static/theme-styles.css（@layer sbstyle）。 */
'''

STOCKBOT_V2_TEMPLATE_CSS = r"""
:root {
  color-scheme: light;
  --ui-page: #F2F6FA;
  --ui-surface: #FFFFFF;
  --ui-surface-soft: #F7FAFD;
  --ui-surface-blue: #EDF5FB;
  --ui-ink: #172F45;
  --ui-muted: #5E7387;
  --ui-subtle: #8092A3;
  --ui-line: #DCE6EF;
  --ui-line-soft: #EAF0F5;
  --ui-blue: #246B9B;
  --ui-blue-strong: #1B567F;
  --ui-blue-soft: #E7F1F8;
  --ui-red: #D83D35;
  --ui-green: #13845A;
  --ui-amber: #9B6A24;
  --ui-radius-sm: 10px;
  --ui-radius-md: 15px;
  --ui-radius-lg: 19px;
  --ui-shadow-card: 0 2px 8px rgba(23, 47, 69, .035);
  --ui-shadow-float: 0 8px 24px rgba(23, 47, 69, .08);
  --ui-space-1: 4px;
  --ui-space-2: 8px;
  --ui-space-3: 12px;
  --ui-space-4: 16px;
  --ui-space-5: 20px;
  --paper: var(--ui-page) !important;
  --paper-2: #E8EFF5 !important;
  --card: var(--ui-surface) !important;
  --ink: var(--ui-ink) !important;
  --ink-soft: var(--ui-muted) !important;
  --ink-faint: var(--ui-subtle) !important;
  --rule: var(--ui-line) !important;
  --sep: var(--ui-line-soft) !important;
  --up: var(--ui-red) !important;
  --down: var(--ui-green) !important;
  --brass: var(--ui-blue) !important;
  --brass-2: #79A8C9 !important;
  --hero: #173B58 !important;
  --hero-soft: #245E85 !important;
  --radius: var(--ui-radius-md) !important;
}

html { min-height: 100%; background: var(--ui-page) !important; }
body {
  min-height: 100vh;
  margin: 0 !important;
  background: var(--ui-page) !important;
  color: var(--ui-ink) !important;
  font-family: -apple-system, BlinkMacSystemFont, "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif !important;
  font-size: 14px;
  line-height: 1.55;
  letter-spacing: 0;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}
body * { min-width: 0; }
.site-shell { width: 100%; min-height: 100vh; margin: 0 auto; }
.wrap {
  width: min(100%, 760px) !important;
  max-width: 760px !important;
  margin: 0 auto !important;
  padding: 10px 16px calc(104px + env(safe-area-inset-bottom, 0px)) !important;
  box-sizing: border-box;
}
.app-page-content { width: 100%; max-width: 100%; min-width: 0; margin: 0 auto; overflow-wrap: anywhere; }
.app-page-content > * { min-width: 0; }

/* Header: in-flow sticky masthead, so it no longer covers the first card on mobile. */
.app-header, header.app-header {
  position: sticky !important;
  top: 0 !important;
  left: auto !important;
  right: auto !important;
  z-index: 100 !important;
  width: 100% !important;
  max-width: 100% !important;
  box-sizing: border-box !important;
  margin: 0 0 14px !important;
  padding: 48px 0 13px !important;
  border: 0 !important;
  border-bottom: 1px solid rgba(205, 220, 232, .94) !important;
  border-radius: 0 0 14px 14px !important;
  background: rgba(242, 246, 250, .97) !important;
  background-image: none !important;
  box-shadow: 0 5px 14px rgba(23, 47, 69, .045) !important;
  -webkit-backdrop-filter: blur(10px);
  backdrop-filter: blur(10px);
}
.app-header .eyebrow, header .eyebrow {
  display: block;
  margin: 0 0 4px !important;
  color: #2B6A98 !important;
  font-size: 10px !important;
  line-height: 1.3 !important;
  letter-spacing: .15em !important;
  font-weight: 900 !important;
  text-shadow: none !important;
}
.app-header h1, header h1 {
  margin: 0 !important;
  color: var(--ui-ink) !important;
  font-size: clamp(25px, 6vw, 31px) !important;
  line-height: 1.16 !important;
  letter-spacing: -.025em !important;
  font-weight: 850 !important;
  text-shadow: none !important;
  overflow-wrap: normal !important;
}
.app-header .dateline, header .dateline {
  margin-top: 4px !important;
  color: var(--ui-muted) !important;
  font-size: 12px !important;
  line-height: 1.35 !important;
  font-weight: 750 !important;
}
.app-account-link {
  top: 5px !important;
  right: 0 !important;
  min-height: 36px !important;
  max-width: min(190px, 57vw) !important;
  padding: 0 10px !important;
  gap: 6px !important;
  border: 1px solid #D5E3EE !important;
  border-radius: 999px !important;
  background: #FFFFFF !important;
  box-shadow: 0 2px 7px rgba(24, 67, 98, .055) !important;
  color: #315F82 !important;
  font-size: 10px !important;
  line-height: 1 !important;
  white-space: nowrap !important;
}
.app-account-link svg { width: 20px !important; height: 20px !important; }
.app-account-settings-label { font-size: 10px !important; }
.page-back { position: absolute; top: 7px; left: 0; }
.page-back a { text-decoration: none !important; font-size: 12px !important; font-weight: 750 !important; }
.top-nav { gap: 6px !important; margin: 0 0 12px !important; padding: 2px 0 10px !important; }
.top-nav a { border-radius: 999px !important; border: 1px solid var(--ui-line) !important; background: #FFFFFF !important; color: var(--ui-muted) !important; font-weight: 700 !important; }
.top-nav a.on { border-color: var(--ui-blue) !important; background: var(--ui-blue) !important; color: #FFFFFF !important; }

/* One shared rhythm for content sections, without altering feature markup or behavior. */
.daily-home { max-width: 100% !important; margin: 0 !important; padding: 0 0 18px !important; background: transparent !important; }
.daily-card, .card, .panel, .section-card, .stat-card, .position-card, .position-fast-card,
.holding-card, .leaderboard-card, .trade-card, .more-group, .rank-spotlight, .chips-section,
.position-journal, .position-history, .portfolio-chart-card, .contribution-card, .review-details,
.chart-card, .chart-panel, .rank-situation, .exright-card, .today-target-section,
.target-allocation-disclosure, .market-card, .summary-card {
  box-sizing: border-box !important;
  border: 1px solid var(--ui-line) !important;
  border-radius: var(--ui-radius-lg) !important;
  background: var(--ui-surface) !important;
  box-shadow: var(--ui-shadow-card) !important;
  color: var(--ui-ink) !important;
}
.daily-card { margin: 12px 0 !important; padding: 16px !important; }
.daily-section-title { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin: 0 0 12px !important; }
.daily-section-title h2, .section-head h2, .position-journal-head h2, .position-history-head h2 {
  margin: 0 !important; color: var(--ui-ink) !important; font-size: 18px !important;
  line-height: 1.35 !important; letter-spacing: -.02em !important; font-weight: 850 !important;
}
.daily-section-title span, .section-note, .muted, .help-text { color: var(--ui-muted) !important; }
.section-head { margin: 18px 0 11px !important; padding-left: 10px !important; border-left: 3px solid var(--ui-blue) !important; }
.callout, .daily-complete-sync, .app-fragment-status, .position-journal-note, .position-history-note {
  border-color: var(--ui-line) !important; border-radius: var(--ui-radius-md) !important;
  background: var(--ui-surface-soft) !important; color: var(--ui-muted) !important;
}
button, .btn, input[type="submit"] {
  min-height: 40px;
  border-radius: 11px !important;
  font-family: inherit !important;
  font-weight: 800 !important;
  box-shadow: none !important;
  transition: background-color .12s cubic-bezier(.22,.8,.26,1), border-color .12s cubic-bezier(.22,.8,.26,1), transform .12s cubic-bezier(.22,.8,.26,1);
}
button:hover, .btn:hover, input[type="submit"]:hover { filter: brightness(.98); }
button:focus-visible, a:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible {
  outline: 3px solid rgba(36, 107, 155, .23) !important; outline-offset: 2px;
}
input, select, textarea {
  max-width: 100%; box-sizing: border-box !important; font-family: inherit !important;
  border: 1px solid #CBD9E5 !important; border-radius: 10px !important;
  background: #FFFFFF !important; color: var(--ui-ink) !important;
}
input:focus, select:focus, textarea:focus { border-color: var(--ui-blue) !important; }
.tabs a, .tab-button, .filter-chip { border-radius: 999px !important; }
.up, .positive, .gain, .is-up { color: var(--ui-red) !important; }
.down, .negative, .loss, .is-down { color: var(--ui-green) !important; }
.flat, .neutral { color: var(--ui-subtle) !important; }
.num, .price, .chg, .rank-return, .history-return, .position-journal-cell b, .position-journal-pnl {
  font-variant-numeric: tabular-nums !important; font-feature-settings: "tnum" 1 !important;
}

/* Homepage hero and market strip: one restrained, consistent financial dashboard visual. */
.daily-hero, .daily-fast-hero, .daily-fast-hero-copy {
  position: relative !important; overflow: hidden !important;
  min-height: 0 !important; margin: 0 0 12px !important;
  padding: 18px 17px 15px !important;
  border: 0 !important; border-radius: var(--ui-radius-lg) !important;
  background: linear-gradient(135deg, #173B58 0%, #245E85 100%) !important;
  box-shadow: var(--ui-shadow-float) !important; color: #FFFFFF !important;
}
.daily-hero:before, .daily-hero:after { content: none !important; display: none !important; }
.daily-hero h1, .daily-fast-hero h1 { font-size: clamp(24px, 6vw, 30px) !important; line-height: 1.28 !important; font-weight: 850 !important; }
.daily-hero p, .daily-fast-hero p, .daily-fast-hero-copy p { color: #E9F3FA !important; font-size: 12px !important; line-height: 1.7 !important; }
.daily-hero .eyebrow, .daily-fast-hero .eyebrow, .daily-fast-hero-copy .eyebrow { color: #D4E8F7 !important; }
.market-strip { gap: 8px !important; margin-top: 14px !important; }
.market-strip > span { min-width: 0; padding: 10px 9px !important; border: 1px solid rgba(255,255,255,.6) !important; border-radius: 12px !important; background: rgba(255,255,255,.96) !important; box-shadow: none !important; }
.market-strip b { font-size: clamp(15px, 4vw, 20px) !important; font-variant-numeric: tabular-nums; }
.daily-complete-sync { margin: 10px 0 !important; padding: 10px 12px !important; border-radius: 13px !important; box-shadow: none !important; }

/* Contribution cards: keep both sides and their existing detail rows visible and compact. */
.contribution-card { padding: 14px !important; }
.impact-leads { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 9px !important; margin: 0 !important; }
.impact-leads > div { min-width: 0 !important; }
.impact-lead { min-height: 0 !important; height: auto !important; box-sizing: border-box !important; padding: 12px !important; border-radius: 13px !important; }
.impact-lead.impact-up { background: #FFF5F3 !important; border: 1px solid #F1DEDA !important; }
.impact-lead.impact-down { background: #F1F8F4 !important; border: 1px solid #DCEBE2 !important; }
.impact-lead small { margin-bottom: 6px !important; font-size: 10px !important; color: var(--ui-muted) !important; }
.impact-lead h3 { margin: 0 0 6px !important; font-size: 17px !important; line-height: 1.35 !important; overflow-wrap: anywhere !important; }
.impact-lead p { margin: 0 !important; font-size: 11px !important; line-height: 1.5 !important; color: var(--ui-muted) !important; }
.impact-lead > strong { display: block !important; margin-top: 12px !important; }
.impact-lead > strong span { display: block !important; font-size: 10px !important; color: var(--ui-muted) !important; }
.impact-lead > strong b { display: block !important; margin-top: 3px !important; font-size: 18px !important; line-height: 1.2 !important; }
.impact-details { margin: 10px 0 0 !important; border: 1px solid var(--ui-line-soft) !important; border-radius: 12px !important; overflow: hidden !important; background: #FFFFFF !important; }
.impact-details > summary { padding: 11px 12px !important; background: var(--ui-surface-soft) !important; color: var(--ui-blue-strong) !important; font-size: 12px !important; font-weight: 800 !important; cursor: pointer; }
.impact-detail-row { display: grid !important; grid-template-columns: 23px minmax(0,1fr) auto !important; align-items: center !important; gap: 9px !important; padding: 10px 12px !important; border-top: 1px solid var(--ui-line-soft) !important; }
.impact-detail-name { min-width: 0 !important; }
.impact-detail-name b { display: block !important; font-size: 13px !important; line-height: 1.4 !important; overflow-wrap: anywhere !important; }
.impact-detail-name small { display: block !important; margin-top: 3px !important; font-size: 10px !important; line-height: 1.5 !important; color: var(--ui-muted) !important; }
.impact-detail-row > strong { font-size: 12px !important; white-space: nowrap !important; }
.impact-empty, .impact-stale { margin: 9px 0 0 !important; padding: 10px 11px !important; border: 1px solid var(--ui-line) !important; border-radius: 11px !important; background: var(--ui-surface-soft) !important; color: var(--ui-muted) !important; font-size: 11px !important; line-height: 1.65 !important; }

/* Target allocation: actual and target weights remain distinct; compact mobile rows. */
.today-target-section { margin: 14px 0 18px !important; padding: 16px !important; scroll-margin-top: 100px !important; }
.today-target-section-head { gap: 10px !important; padding-bottom: 12px !important; }
.today-target-section-head h2 { color: var(--ui-ink) !important; font-size: 19px !important; font-weight: 850 !important; }
.today-target-section-head p { color: var(--ui-muted) !important; font-size: 11px !important; line-height: 1.6 !important; }
.today-target-status { border-radius: 999px !important; font-size: 10px !important; }
.today-target-reminder, .today-target-top-reminder { border: 1px solid var(--ui-line) !important; border-radius: 12px !important; background: var(--ui-surface-soft) !important; }
.today-target-row { padding: 0 !important; border-bottom: 1px solid var(--ui-line-soft) !important; }
.today-target-summary { padding: 11px 0 !important; }
.today-target-summary-head { grid-template-columns: minmax(0, 1fr) auto auto 16px !important; gap: 7px !important; }
.today-target-summary-weight { font-size: 12px !important; }
.today-target-summary-track { height: 5px !important; margin-top: 7px !important; }
.today-target-expanded { padding: 0 0 11px !important; }
.today-target-compare-grid { gap: 8px !important; }
.today-target-compare { padding: 9px !important; border-radius: 11px !important; background: var(--ui-surface-soft) !important; }
.today-target-current, .today-target-meta { line-height: 1.45 !important; }
.today-target-footer { margin-top: 12px !important; padding-top: 12px !important; }
.today-target-footer b { font-size: 20px !important; }
.today-target-footer button, .today-target-footnote button { border-radius: 11px !important; background: var(--ui-blue-strong) !important; }
.target-allocation-disclosure { margin: 12px 0 16px !important; border-radius: var(--ui-radius-md) !important; background: #FFFFFF !important; }
.target-allocation-disclosure > summary { padding: 13px !important; }
.target-allocation-panel { margin: 0 !important; padding: 12px !important; border: 0 !important; border-top: 1px solid var(--ui-line-soft) !important; border-radius: 0 !important; background: #FFFFFF !important; box-shadow: none !important; }
.target-allocation-list { grid-template-columns: 1fr !important; gap: 0 !important; }
.target-allocation-row { padding: 8px 0 !important; border-top: 1px solid var(--ui-line-soft) !important; }
.target-allocation-row b { color: var(--ui-ink) !important; font-size: 12px !important; }
.target-allocation-row small { font-size: 10px !important; }
.target-allocation-input { flex-basis: 96px !important; }
.target-allocation-input input { padding: 8px 7px !important; border-radius: 9px !important; }
.target-allocation-foot { align-items: center !important; padding-top: 11px !important; }
.target-allocation-foot button { background: var(--ui-blue-strong) !important; color: #FFFFFF !important; }
.position-target-summary { gap: 6px 9px !important; padding: 8px 9px !important; border: 1px solid var(--ui-line-soft) !important; border-radius: 10px !important; background: var(--ui-surface-soft) !important; }

/* Holdings, charts, operation journals, list rows: shared borders and predictable wrapping. */
.position-card, .position-fast-card, .stock-card, .stock-row, .quote-card, .watch-card,
.rank-card, .wb-stock-card, .wb-result-card, .wb-card, .watchlist-card, .history-period {
  border-color: var(--ui-line) !important; border-radius: var(--ui-radius-md) !important;
  box-shadow: var(--ui-shadow-card) !important;
}
.position-journal, .position-history { margin: 14px 0 !important; overflow: hidden !important; }
.position-journal-head, .position-history-head { padding: 14px 15px !important; background: #FFFFFF !important; border-bottom: 1px solid var(--ui-line-soft) !important; }
.position-journal-note, .position-history-note { padding: 10px 14px !important; max-height: none !important; overflow: visible !important; }
.position-journal-table-head, .position-history-table-head { background: #F4F8FB !important; color: var(--ui-muted) !important; border-color: var(--ui-line-soft) !important; }
.position-journal-row, .position-history-row, .stock-group { border-color: var(--ui-line-soft) !important; }
.portfolio-chart-card, .chart-card, .chart-panel { padding: 14px !important; }
.trend-chart, .trend-chart-viewport, .trend-chart-inner, .portfolio-trend-wrap { background: #FAFCFE !important; border-radius: 12px !important; }

/* Fixed navigation: one aligned width, safe-area padding and clear active state. */
.app-bottom-nav {
  position: fixed !important; left: 0 !important; right: 0 !important; bottom: 0 !important;
  z-index: 200 !important; display: flex !important; justify-content: center !important;
  padding: 7px 10px calc(7px + env(safe-area-inset-bottom, 0px)) !important;
  border-top: 1px solid rgba(211, 224, 235, .98) !important;
  background: rgba(255, 255, 255, .97) !important;
  box-shadow: 0 -5px 18px rgba(23, 47, 69, .055) !important;
  -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px);
}
.app-bottom-nav .bottom-inner { width: min(760px, 100%) !important; gap: 4px !important; }
.app-bottom-nav a {
  min-width: 0 !important; min-height: 46px !important; padding: 6px 2px !important;
  justify-content: center !important; gap: 3px !important; border: 1px solid transparent !important;
  border-radius: 12px !important; color: #71859A !important; font-size: 10.5px !important;
  line-height: 1.2 !important; font-weight: 700 !important; text-decoration: none !important;
}
.app-bottom-nav a b { font-size: 18px !important; line-height: 1 !important; font-weight: 600 !important; }
.app-bottom-nav a.on, .bottom-inner a.on {
  color: var(--ui-blue-strong) !important; background: #E8F2F9 !important;
  border-color: #D5E7F4 !important; box-shadow: none !important;
}
footer {
  margin: 22px 0 0 !important; padding: 14px 2px 6px !important;
  border-top: 1px solid var(--ui-line) !important; color: #8191A0 !important;
  font-size: 10px !important; line-height: 1.8 !important; overflow-wrap: anywhere !important;
}

/* Responsive guardrails: prevent any module from widening the mobile page. */
img, svg, canvas, video, iframe { max-width: 100%; }
pre, code { max-width: 100%; overflow-x: auto; }
table { max-width: 100%; }
@media (max-width: 699px) {
  .wrap { padding: 8px 12px calc(100px + env(safe-area-inset-bottom, 0px)) !important; }
  .app-header { padding-top: 46px !important; margin-bottom: 12px !important; }
  .app-account-link { max-width: min(178px, 58vw) !important; }
  .daily-card { margin: 10px 0 !important; padding: 13px !important; border-radius: 16px !important; }
  .daily-hero, .daily-fast-hero, .daily-fast-hero-copy { padding: 16px 14px 13px !important; border-radius: 16px !important; }
  .daily-hero h1, .daily-fast-hero h1 { font-size: 25px !important; }
  .home-portfolio-grid { grid-template-columns: repeat(2, minmax(0,1fr)) !important; }
  .home-metric-main { grid-column: span 2 !important; }
  .home-screener-pair { grid-template-columns: minmax(0,1fr) !important; margin: 0 !important; gap: 0 !important; }
  .home-screener-pair > .daily-card { margin: 10px 0 !important; }
  .home-market-focus .home-us-list { grid-template-columns: repeat(2, minmax(0,1fr)) !important; }
  .home-us-list > span:last-child { grid-column: span 2; }
  .today-target-section { padding: 13px !important; border-radius: 16px !important; }
  .today-target-section-head h2 { font-size: 18px !important; }
  .today-target-row { padding: 0 !important; }
  .today-target-summary { padding: 10px 0 !important; }
  .today-target-summary-head { gap: 5px !important; grid-template-columns: minmax(0,1fr) auto auto 14px !important; }
  .today-target-summary-weight { font-size: 11.5px !important; }
  .today-target-day { font-size: 10px !important; }
  .today-target-expanded { padding-bottom: 9px !important; }
  .today-target-compare-grid { grid-template-columns: repeat(2,minmax(0,1fr)) !important; gap: 7px !important; }
  .impact-leads { grid-template-columns: repeat(2,minmax(0,1fr)) !important; gap: 7px !important; }
  .impact-lead { padding: 10px !important; }
  .impact-lead h3 { font-size: 15px !important; }
  .impact-lead > strong b { font-size: 16px !important; }
  .impact-detail-row { grid-template-columns: 20px minmax(0,1fr) auto !important; gap: 7px !important; padding: 9px 10px !important; }
  .impact-detail-row > strong { font-size: 11px !important; }
  .position-journal, .position-history { margin: 10px 0 !important; border-radius: 15px !important; }
  .position-journal-row { padding: 10px !important; }
  .position-journal-note { max-height: none !important; }
  .app-bottom-nav a { min-height: 44px !important; font-size: 10px !important; }
  .app-bottom-nav a b { font-size: 17px !important; }
}
@media (max-width: 390px) {
  .wrap { padding-left: 10px !important; padding-right: 10px !important; }
  .daily-card { padding: 12px !important; }
  .impact-lead { padding: 9px !important; }
  .impact-lead h3 { font-size: 14px !important; }
  .impact-lead p { font-size: 10px !important; }
  .today-target-compare-grid { grid-template-columns: minmax(0,1fr) !important; }
  .app-bottom-nav { padding-left: 6px !important; padding-right: 6px !important; }
  .app-bottom-nav .bottom-inner { gap: 2px !important; }
  .app-bottom-nav a { border-radius: 10px !important; }
}
@media (min-width: 700px) {
  .wrap { padding-top: 16px !important; }
  .app-header { margin-bottom: 16px !important; }
  .daily-card { padding: 18px !important; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: .01ms !important; animation-iteration-count: 1 !important; transition-duration: .01ms !important; scroll-behavior: auto !important; }
}
/* V284 touch-state repair: keep portfolio/stock cards light during iOS press. */
body #app-page-content .position-card,
body #app-page-content .position-fast-card,
body #app-page-content .holding-card,
body #app-page-content .stock-card,
body #app-page-content .stock-row,
body #app-page-content .quote-card,
body #app-page-content .watch-card,
body #app-page-content .position-card:active,
body #app-page-content .position-fast-card:active,
body #app-page-content .holding-card:active,
body #app-page-content .stock-card:active,
body #app-page-content .stock-row:active,
body #app-page-content .quote-card:active,
body #app-page-content .watch-card:active {
  background-color:#FFFFFF !important;
  color:#172B40;
  filter:none !important;
  -webkit-tap-highlight-color:transparent !important;
}
body #app-page-content .position-card:active *,
body #app-page-content .position-fast-card:active *,
body #app-page-content .holding-card:active *,
body #app-page-content .stock-card:active *,
body #app-page-content .stock-row:active *,
body #app-page-content .quote-card:active *,
body #app-page-content .watch-card:active * { filter:none !important; }
body #app-page-content .position-card:active .position-card-top,
body #app-page-content .position-card:active .position-card-primary,
body #app-page-content .position-card:active .position-card-grid,
body #app-page-content .position-fast-card:active .position-card-top,
body #app-page-content .holding-card:active .card-head,
body #app-page-content .holding-card:active .card-body { background-color:#FFFFFF !important; }
body #app-page-content .position-card a:active,
body #app-page-content .position-card button:active,
body #app-page-content .position-fast-card a:active,
body #app-page-content .position-fast-card button:active,
body #app-page-content .holding-card a:active,
body #app-page-content .holding-card button:active {
  background-color:#EDF4FA !important; color:#245B82 !important;
  opacity:1 !important; -webkit-tap-highlight-color:transparent !important;
}
"""

# 手機上的選股清單：一檔一張小卡。套牢籌碼分布在點開的詳細頁就有，清單裡不再每檔重複一列；
# 沒有訊號時的空白列也拿掉。放在頁面內容裡，主畫面 App 的舊外框也會套用。
WORKBENCH_COMPACT_CSS = """<style id="wb-compact-css">
@media (max-width:640px){
  #app-page-content .wb-row-wrap > .wb-chip-inline{display:none!important}
  #app-page-content .wb-rich-row .wb-signal:empty{display:none!important}
  #app-page-content .wb-row-wrap{margin-bottom:8px!important}
  #app-page-content .wb-rich-row{padding-block:11px!important;min-height:0!important;row-gap:2px!important}
}
</style>"""
