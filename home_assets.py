"""今日頁的樣式和網頁腳本。"""


_HV2_CSS = r"""
#hv2{display:block;margin:0 -10px 0;padding:0 16px 8px;background:#FFFFFF;color:#1F2937;font-size:15px;line-height:1.45;border-radius:0}
#hv2 *,#hv2 *::before,#hv2 *::after{box-sizing:border-box}
#hv2 [hidden]{display:none}
#hv2 .num{font:inherit}
#hv2 .up{color:#E0343A}
#hv2 .down{color:#0A8F5B}
#hv2 .flat{color:#6B7280}
#hv2 .hv2-sec{display:block;padding:20px 0;border-top:1px solid #E5E7EB}
#hv2 .hv2-sec.first{border-top:0;padding-top:14px}
#hv2 .hv2-k{display:block;font-size:12px;font-weight:600;letter-spacing:.04em;color:#6B7280}
#hv2 .hv2-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
#hv2 .hv2-px{display:block;font-size:34px;line-height:1.15;font-weight:700;color:#111827;margin-top:4px;font-variant-numeric:tabular-nums;letter-spacing:-.5px}
#hv2 .hv2-sub2{display:block;font-size:13px;color:#6B7280;margin-top:2px}
#hv2 .hv2-head-r{text-align:right}
#hv2 .hv2-head-r b{display:block;font-size:22px;font-weight:700;line-height:1.3;margin-top:4px}
#hv2 .hv2-cmp{display:grid;grid-template-columns:1fr 1fr 1fr;gap:0}
#hv2 .hv2-cmp>div{padding:0 10px;border-left:1px solid #E5E7EB;min-width:0}
#hv2 .hv2-cmp>div:first-child{padding-left:0;border-left:0}
#hv2 .hv2-cmp b{display:block;font-size:17px;line-height:1.4;font-weight:600;margin-top:4px;color:#6B7280;word-break:keep-all}
#hv2 .hv2-cmp b:has(.num){font-size:24px;font-weight:700;color:inherit;font-variant-numeric:tabular-nums}
#hv2 .hv2-src{display:block;font-size:12px;color:#6B7280;margin-top:10px}
#hv2 .hv2-rank{display:flex;align-items:center;justify-content:space-between;gap:10px}
#hv2 .hv2-rank-item{min-width:0}
#hv2 .hv2-rank .hv2-link{flex:none;width:auto}
#hv2 .hv2-rank-item small{display:inline;font-size:12px;color:#6B7280}
#hv2 .hv2-rank-item b{display:inline;font-size:20px;font-weight:700;color:#111827;margin:0 4px}
#hv2 .hv2-rank-item b em{font-style:normal;font-size:12px;font-weight:600;margin-left:4px}
#hv2 .hv2-rank-item small:last-child{display:block;margin-top:2px}
#hv2 .hv2-sync{display:block;padding:12px 0;border-top:1px solid #E5E7EB;font-size:12px;line-height:1.6;color:#6B7280}
#hv2 .hv2-sync b{color:#1F2937;font-weight:600}
#hv2 .hv2-st{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:0 0 4px}
#hv2 .hv2-h{display:block;font-size:19px;font-weight:700;color:#111827}
#hv2 .hv2-cnt{font-size:12px;color:#6B7280}
#hv2 .hv2-sub{display:block;font-size:12px;color:#6B7280;margin:0 0 6px}
#hv2 .hv2-ghead{display:flex;justify-content:space-between;align-items:center;margin:14px 0 0;padding-bottom:4px;font-size:12px;font-weight:700;letter-spacing:.04em}
#hv2 .hv2-g-up .hv2-ghead .hv2-pill{color:#E0343A}
#hv2 .hv2-g-down .hv2-ghead .hv2-pill{color:#0A8F5B}
#hv2 .hv2-pill{display:inline;font-size:12px;font-weight:700}
#hv2 .hv2-row{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:10px 0;border-top:1px solid #F0F1F4}
#hv2 [data-hv2-rows]>.hv2-row:first-child,#hv2 [data-hv2-rows]>.hv2-hold:first-child{border-top:0}
#hv2 .hv2-row-main{min-width:0;flex:1}
#hv2 .hv2-row-main b{display:block;font-size:16px;font-weight:600;color:#111827}
#hv2 .hv2-row-main small.hv2-meta{display:flex;flex-wrap:wrap;column-gap:10px;font-size:12px;color:#6B7280}
#hv2 .hv2-meta>span{white-space:nowrap}
#hv2 .hv2-row-main small{display:block;font-size:12px;color:#6B7280}
#hv2 .hv2-row strong{flex:none;font-size:16px;font-weight:700;font-variant-numeric:tabular-nums}
#hv2 .hv2-cbar{display:block;height:3px;border-radius:2px;background:#F0F1F4;margin-top:7px;overflow:hidden}
#hv2 .hv2-cbar i{display:block;height:100%;border-radius:2px}
#hv2 .hv2-g-up .hv2-cbar i{background:#E0343A}
#hv2 .hv2-g-down .hv2-cbar i{background:#0A8F5B}
#hv2 .hv2-empty{padding:10px 0;font-size:14px;color:#6B7280}
#hv2 .impact-stale{margin:6px 0 0;padding:8px 10px;border-left:3px solid #E8A33D;background:#FFF7E6;color:#8A5300;font-size:12px;line-height:1.6;border-radius:0}
#hv2 .hv2-th{display:grid;grid-template-columns:1.5fr .9fr .8fr .7fr;gap:6px;padding:6px 0;font-size:12px;color:#6B7280;border-bottom:1px solid #E5E7EB}
#hv2 .hv2-th span:not(:first-child){text-align:right}
#hv2 .hv2-hold{border-top:1px solid #F0F1F4}
#hv2 .hv2-hold-line{display:grid;grid-template-columns:1.5fr .9fr .8fr .7fr;gap:6px;align-items:center}
#hv2 .hv2-hold-name{min-width:0}
#hv2 .hv2-hold-name b{display:block;font-size:15px;font-weight:600;color:#111827;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#hv2 .hv2-hold-name small{display:block;font-size:12px;color:#6B7280}
#hv2 .hv2-c{text-align:right;font-size:14px;font-variant-numeric:tabular-nums;color:#1F2937}
#hv2 .hv2-c.px{color:#111827}
#hv2 .hv2-bar{display:block;height:2px;border-radius:1px;background:#F0F1F4;margin-top:8px;overflow:hidden}
#hv2 .hv2-bar i{display:block;height:100%;background:#1A56DB;opacity:.85}
#hv2 .hv2-hold-more{padding:4px 0 12px}
#hv2 .hv2-facts{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
#hv2 .hv2-facts small{display:block;font-size:12px;color:#6B7280}
#hv2 .hv2-facts b{display:block;font-size:14px;font-weight:600;color:#111827}
#hv2 .hv2-acts{display:flex;gap:8px;margin-top:10px}
#hv2 .hv2-journal-wrap{display:block;padding:16px 0;border-top:1px solid #E5E7EB}
#hv2 .hv2-journal-wrap>*{background:transparent!important;border:0!important;box-shadow:none!important;color:#1F2937!important;padding:0!important;margin:0!important}
#hv2 .hv2-journal-wrap *{color:inherit!important;background-color:transparent!important;border-color:#E5E7EB!important;box-shadow:none!important}
#hv2 .hv2-fold{display:block;border-top:1px solid #E5E7EB}
#hv2 .hv2-fold-body{padding:0 0 10px}
#hv2 .hv2-fold-body *{color:inherit;background-color:transparent!important;box-shadow:none!important;border-color:#E5E7EB!important}
/* V36: Make the home screen read like a portfolio dashboard, not a stack of plain report rows. */
#hv2{margin:0 -10px!important;padding:12px 14px 18px!important;background:#F4F6F8!important;color:#1F2F3F!important}
#hv2 .hv2-sec{margin:9px 0!important;padding:15px!important;border:1px solid #E2E7EC!important;border-top:1px solid #E2E7EC!important;border-radius:14px!important;background:#FFFFFF!important}
#hv2 .hv2-sec.first{padding:17px!important;border-color:#173A5A!important;background:linear-gradient(135deg,#102B45,#1C4A70)!important;color:#FFFFFF!important}
#hv2 .hv2-sec.first .hv2-k,#hv2 .hv2-sec.first .hv2-sub2{color:#C5D5E3!important}
#hv2 .hv2-sec.first .hv2-px{font-size:36px!important;color:#FFFFFF!important;letter-spacing:-.04em!important}
#hv2 .hv2-sec.first .hv2-head-r b{color:#FFFFFF!important;font-size:23px!important}
#hv2 .hv2-sec.first .hv2-head-r .up{color:#FFB7AC!important}
#hv2 .hv2-sec.first .hv2-head-r .down{color:#8FE0BE!important}
#hv2 .hv2-sec.first .hv2-eye{color:#EAF2F8!important}
#hv2 .hv2-cmp>div{padding:0 9px!important;border-color:#E8EDF1!important}
#hv2 .hv2-cmp>div:first-child{padding-left:0!important}
#hv2 .hv2-cmp .hv2-k{font-size:10px!important;letter-spacing:0!important;color:#7C8995!important}
#hv2 .hv2-cmp b:has(.num){font-size:19px!important;color:#23394D!important}
#hv2 .hv2-src{margin-top:8px!important;font-size:10px!important;color:#87939E!important}
#hv2 .hv2-rank{gap:8px!important}
#hv2 .hv2-rank-item b{font-size:17px!important;color:#24394C!important}
#hv2 .hv2-h{font-size:17px!important;color:#20364A!important}
#hv2 .hv2-sub{font-size:11px!important;color:#7D8994!important}
#hv2 .hv2-ghead{margin-top:10px!important;padding-bottom:5px!important}
#hv2 .hv2-row{padding:9px 0!important;border-color:#EDF0F3!important}
#hv2 .hv2-row-main b{font-size:14px!important;color:#263B4E!important}
#hv2 .hv2-row strong{font-size:14px!important}
#hv2 .hv2-th{font-size:10px!important;color:#87939E!important;border-color:#E7EBEF!important}
#hv2 .hv2-hold{border-color:#EDF0F3!important}
#hv2 .hv2-hold-trigger{padding:9px 0!important}
#hv2 .hv2-hold-line{grid-template-columns:minmax(0,1.3fr) .82fr .72fr .62fr!important;gap:5px!important}
#hv2 .hv2-hold-name b{font-size:13px!important;color:#263B4E!important}
#hv2 .hv2-hold-name small{font-size:10px!important;color:#84919D!important}
#hv2 .hv2-c{font-size:12px!important}
#hv2 .hv2-bar{margin-top:5px!important;background:#EEF1F4!important}
#hv2 .hv2-bar i{background:#527D9E!important}
#hv2 .hv2-journal-wrap{padding:12px 2px!important;border-color:#E2E7EC!important}
#hv2 .hv2-journal-wrap>*{border-radius:12px!important}
#hv2 .hv2-fold{border:1px solid #E2E7EC!important;border-radius:12px!important;background:#FFFFFF!important;overflow:hidden!important}
#hv2 .hv2-sum{padding:13px 14px!important;color:#40586C!important;font-size:13px!important}
@media(max-width:480px){
 #hv2{padding:9px 11px 18px!important}
 #hv2 .hv2-sec{margin:8px 0!important;padding:13px!important;border-radius:12px!important}
 #hv2 .hv2-sec.first{padding:15px 14px!important}
 #hv2 .hv2-sec.first .hv2-px{font-size:31px!important}
 #hv2 .hv2-sec.first .hv2-head-r b{font-size:20px!important}
 #hv2 .hv2-cmp>div{padding:0 6px!important}
 #hv2 .hv2-cmp b:has(.num){font-size:16px!important}
 #hv2 .hv2-rank-item b{font-size:15px!important}
 #hv2 .hv2-hold-line{grid-template-columns:minmax(0,1.25fr) .78fr .68fr .58fr!important;gap:3px!important}
 #hv2 .hv2-c{font-size:11px!important}
}
/* V37: a compact, touch-first portfolio overview instead of nested report cards. */
#hv2{background:#F5F7F8!important;padding-top:4px!important}
#hv2 .hv2-sec{border:0!important;border-radius:0!important;box-shadow:none!important;background:transparent!important;margin:0!important;padding:16px 3px!important}
#hv2 .hv2-sec.first{margin:0 -14px 7px!important;padding:20px 18px!important;border-radius:0 0 22px 22px!important;background:linear-gradient(135deg,#102B45,#24577D)!important;box-shadow:0 8px 22px rgba(20,43,67,.14)!important}
#hv2 .hv2-sec[aria-label="大盤與我的組合"]{margin:0 0 8px!important;padding:14px 12px!important;border-radius:14px!important;background:#fff!important}
#hv2 .hv2-sec[aria-label="我的排名"]{padding:11px 3px!important;border-bottom:1px solid #E2E7EB!important}
#hv2 .hv2-sync{margin:0;padding:9px 3px;border:0;font-size:11px}
#hv2 .hv2-sec[aria-label="我的正負貢獻"]{padding-top:14px!important}
#hv2 .hv2-h{font-size:18px!important}
#hv2 .hv2-sub{margin:0 0 4px!important}
#hv2 .hv2-impact-toggle{display:inline-flex;gap:3px;padding:3px;margin:7px 0 2px;border-radius:11px;background:#E9EEF1}
#hv2 .hv2-impact-toggle button{display:block;min-height:32px;padding:5px 10px;border-radius:8px;color:#657681;font-size:11px;font-weight:800}
#hv2 .hv2-impact-toggle button[aria-pressed="true"]{background:#fff;color:#20394D;box-shadow:0 1px 3px rgba(20,40,55,.12)}
#hv2 .hv2-impact-toggle button:focus-visible{outline:2px solid #2875A3;outline-offset:2px}
#hv2 .hv2-ghead{margin-top:11px!important;padding:8px 0 5px!important;border-top:1px solid #E5E9EC!important}
#hv2 .hv2-pill{font-size:13px!important}
#hv2 .hv2-row{display:grid!important;grid-template-columns:minmax(0,1fr) auto!important;gap:2px 12px!important;padding:9px 0 11px!important}
#hv2 .hv2-row-main b{font-size:14px!important}
#hv2 .hv2-row-main b small{display:inline!important;font-size:10px!important;font-weight:600!important;color:#85919C!important}
#hv2 .hv2-row-main .hv2-meta,#hv2 .hv2-row-main .impact-realized{display:none!important}
#hv2 .hv2-row strong{grid-column:2;grid-row:1;align-self:center;font-size:15px!important;font-variant-numeric:tabular-nums}
#hv2 .hv2-cbar{grid-column:1/-1;height:5px!important;margin-top:4px!important;border-radius:99px!important;background:#E9EDF0!important}
#hv2 .hv2-cbar i{border-radius:99px!important}
#hv2 .hv2-row[data-home-chart-row]{cursor:pointer}
#hv2 .hv2-row[data-home-chart-row]:focus-visible{outline:2px solid #2875A3;outline-offset:2px;border-radius:7px}
#hv2 .hv2-row .hv2-chart-detail{grid-column:1/-1;padding:8px 10px;border-radius:9px;background:#F3F6F7;color:#657681;font-size:11px;line-height:1.5}
#hv2 .hv2-row .hv2-chart-detail[hidden]{display:none!important}
#hv2 .hv2-sec[aria-label="我的正負貢獻"] .hv2-g-up .hv2-pill:before{content:'↗ ';}
#hv2 .hv2-sec[aria-label="我的正負貢獻"] .hv2-g-down .hv2-pill:before{content:'↘ ';}
#hv2 .hv2-journal-wrap{margin:0;padding:14px 3px!important}
#hv2 .hv2-fold{border:0!important;border-top:1px solid #E1E6EA!important;border-radius:0!important;background:transparent!important}
@media(max-width:480px){#hv2 .hv2-sec.first{margin-left:-11px!important;margin-right:-11px!important;padding:18px 15px!important}#hv2 .hv2-sec[aria-label="大盤與我的組合"]{padding:12px 9px!important}}
"""

_HV2_CTRL_CSS = r"""
#hv2 button,#hv2 summary,#hv2 a{all:unset;box-sizing:border-box;cursor:pointer;-webkit-tap-highlight-color:transparent;display:block;transition:none}
#hv2 summary::-webkit-details-marker{display:none}
#hv2 .hv2-more{width:100%;min-height:44px;padding:10px 0;text-align:center;color:#1A56DB;font-size:14px;font-weight:600;border-top:1px solid #F0F1F4}
#hv2 .hv2-more[hidden]{display:none}
#hv2 [data-hv2-item][hidden]{display:none!important}
#hv2 .hv2-seg{display:flex;gap:2px}
#hv2 .hv2-seg button{min-height:32px;padding:4px 10px;text-align:center;border-radius:6px;color:#6B7280;font-size:13px;font-weight:600}
#hv2 .hv2-seg button.is-active{background:#E5E7EB;color:#111827}
#hv2 .hv2-hold-trigger{width:100%;padding:11px 0 10px;text-align:left}
#hv2 .hv2-act{flex:1;min-height:40px;padding:8px;text-align:center;border-radius:6px;background:#E5E7EB;color:#111827;font-size:14px;font-weight:600}
#hv2 .hv2-link{display:block;font-size:14px;font-weight:600;color:#1A56DB;min-height:36px;padding:8px 0}
#hv2 .hv2-eye{width:40px;height:40px;margin:-6px -8px -6px 0;display:flex;align-items:center;justify-content:center;border-radius:8px;color:#6B7280}
#hv2 .hv2-eye svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
#hv2 .hv2-eye .eye-closed{display:none}
#hv2 .hv2-eye[aria-pressed="true"] .eye-open{display:none}
#hv2 .hv2-eye[aria-pressed="true"] .eye-closed{display:block}
#hv2 .hv2-sum{padding:14px 0;font-size:15px;font-weight:600;color:#1A56DB}
#hv2 .hv2-more:active,#hv2 .hv2-hold-trigger:active,#hv2 .hv2-link:active,#hv2 .hv2-eye:active,#hv2 .hv2-sum:active,#hv2 .hv2-seg button:active{background:rgba(17,24,39,.06);transform:none;opacity:1}
#hv2 .hv2-act:active{background:#D9DCE2}
"""

_HV2_NAV_CSS = r"""
.app-bottom-nav a.on,.bottom-inner a.on,.app-bottom-nav .bottom-inner a.on{background:transparent!important;border:0!important;box-shadow:none!important;color:#1A56DB!important}
.app-bottom-nav a,.bottom-inner a{-webkit-tap-highlight-color:transparent!important}
.app-bottom-nav a:active,.bottom-inner a:active{background:rgba(17,24,39,.06)!important;transform:none!important}
"""

_HV2_TREND_CSS = r""".portfolio-trend-card{background:#fff!important;border:0!important;box-shadow:none!important;border-radius:0!important;padding:0!important}
.portfolio-trend-status,.portfolio-trend-benchmark-label,.portfolio-trend-legend,.trend-point-hint,.portfolio-trend-current,.port-point,.port-point-core,.market-endpoint-marker,.market-line-halo,.trend-benchmark-toggle{display:none!important}
.portfolio-trend-header{display:none!important}
.portfolio-trend-title h2{font-size:18px!important;font-weight:700!important;color:#111827!important;margin:0!important}
.portfolio-trend-title p{font-size:12px!important;color:#6B7280!important;margin:2px 0 0!important}
.portfolio-trend-tabs{display:flex!important;gap:0!important;border-bottom:1px solid #E5E7EB!important;background:none!important;padding:0!important;box-shadow:none!important;border-radius:0!important;margin:8px 0 0!important}
.portfolio-trend-tab{flex:1!important;text-align:center!important;padding:10px 0!important;background:none!important;border:0!important;border-radius:0!important;box-shadow:none!important;color:#6B7280!important;font-size:14px!important;font-weight:600!important;border-bottom:2px solid transparent!important;margin:0 0 -1px!important;min-height:0!important}
#trend-period-1w:checked~.portfolio-trend-tabs label[for="trend-period-1w"],#trend-period-1m:checked~.portfolio-trend-tabs label[for="trend-period-1m"],#trend-period-3m:checked~.portfolio-trend-tabs label[for="trend-period-3m"],#trend-period-1y:checked~.portfolio-trend-tabs label[for="trend-period-1y"],#trend-period-all:checked~.portfolio-trend-tabs label[for="trend-period-all"]{color:#1A56DB!important;border-bottom-color:#1A56DB!important;background:none!important;box-shadow:none!important}
.portfolio-trend-toolbar{margin:8px 0 0!important;padding:0!important;background:none!important;border:0!important;font-size:12px!important;color:#6B7280!important}
.portfolio-trend-panels .portfolio-trend-plot,.portfolio-trend-plot{background:none!important;border:0!important;box-shadow:none!important;border-radius:0!important}
.port-line{stroke:#1A56DB!important;stroke-width:2.6!important}
.market-line{stroke:#9CA3AF!important;stroke-width:2!important;stroke-dasharray:none!important}
.port-area{fill:#1A56DB!important;opacity:.07!important}
.portfolio-trend-summary{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:0!important;margin-top:14px!important}
.portfolio-trend-stat{background:none!important;border:0!important;box-shadow:none!important;border-radius:0!important;padding:0 10px!important;border-left:1px solid #E5E7EB!important;min-width:0!important}
.portfolio-trend-stat:first-child{border-left:0!important;padding-left:0!important}
.portfolio-trend-stat small{font-size:12px!important;color:#6B7280!important;font-weight:600!important}
.portfolio-trend-stat strong{font-size:21px!important;font-weight:700!important}
.portfolio-trend-stat .excess-caption{font-size:11px!important}

.portfolio-trend-card::before,.portfolio-trend-card:before{display:none!important;content:none!important}
.portfolio-trend-stat.excess-stat{min-height:0!important;padding:0 10px!important}
.portfolio-trend-stat.excess-stat strong{font-size:21px!important}
.portfolio-trend-svg .tick,.portfolio-trend-svg .date,.portfolio-trend-svg text{font-size:24px!important;font-weight:600!important;fill:#6B7280!important}
.portfolio-trend-svg .port-line{stroke:#1A56DB!important;stroke-width:3!important;filter:none!important}
.portfolio-trend-svg .market-line{stroke:#9CA3AF!important;stroke-width:2.2!important;filter:none!important}
.portfolio-trend-card .portfolio-trend-summary{display:grid!important}
.portfolio-trend-plot::before,.portfolio-trend-plot:before{display:none!important;content:none!important}
.portfolio-trend-note{display:none!important}
.portfolio-trend-stat.excess-stat{grid-column:auto!important}
.portfolio-trend-stat strong.port,.portfolio-trend-stat strong.market,.portfolio-trend-stat strong.neutral{color:#111827!important}
.portfolio-trend-stat strong.up{color:#E0343A!important}
.portfolio-trend-stat strong.down{color:#0A8F5B!important}
.portfolio-trend-svg .tick,.portfolio-trend-svg .date,.portfolio-trend-svg text{font-size:20px!important}
"""

_HOME_IMPACT_STYLE = r'''<style id="home-impact-visual">
#app-page-content #hv2 .hv2-journal-wrap .position-journal-badge.add{color:#B63732!important;-webkit-text-fill-color:#B63732!important}
#app-page-content #hv2 .hv2-journal-wrap .position-journal-badge.reduce{color:#287257!important;-webkit-text-fill-color:#287257!important}
#app-page-content #hv2 .hv2-journal-wrap .position-journal-badge.new{color:#78663B!important;-webkit-text-fill-color:#78663B!important}
#app-page-content #hv2 .hv2-journal-wrap .position-journal-badge.delete{color:#626C76!important;-webkit-text-fill-color:#626C76!important}

#app-page-content #hv2 .home-quote-quality{font-size:11px!important;line-height:1.8!important;color:#687f90!important;padding:10px 12px!important;background:#edf4f8!important;border-radius:10px!important;overflow-wrap:anywhere!important}
#app-page-content #hv2 .home-impact-section{padding:18px 0!important;border-top:1px solid #dfe8ee!important;border-bottom:1px solid #dfe8ee!important}
#app-page-content #hv2 .home-impact-section .hv2-h{font-size:19px!important;color:#233f53!important;line-height:1.5!important}
#app-page-content #hv2 .home-impact-intro{font-size:12px!important;line-height:1.8!important;color:#6e8392!important;margin:4px 0 14px!important}
#app-page-content #hv2 .home-impact-highlights{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:10px!important;margin:0 0 18px!important}
#app-page-content #hv2 .home-impact-card{display:flex!important;flex-direction:column!important;min-width:0!important;min-height:174px!important;padding:15px 13px!important;border-radius:14px!important;border:1px solid #f0d7d1!important;background:#fff7f4!important;box-sizing:border-box!important}
#app-page-content #hv2 .home-impact-card.negative{background:#f0f9f5!important;border-color:#d3e8dc!important}
#app-page-content #hv2 .home-impact-card-label{display:flex!important;align-items:center!important;gap:6px!important;color:#97665c!important;font-size:11px!important;font-weight:800!important;line-height:1.6!important}
#app-page-content #hv2 .negative .home-impact-card-label{color:#527d68!important}
#app-page-content #hv2 .home-impact-card-label i{display:grid!important;place-items:center!important;width:23px!important;height:23px!important;border-radius:7px!important;background:#fbe8e3!important;font-size:15px!important;font-style:normal!important}
#app-page-content #hv2 .negative .home-impact-card-label i{background:#e0f0e7!important}
#app-page-content #hv2 .home-impact-card h3{margin:10px 0 12px!important;color:#29465a!important;font-size:17px!important;line-height:1.5!important;letter-spacing:0!important;font-weight:850!important;white-space:normal!important;overflow-wrap:anywhere!important}
#app-page-content #hv2 .home-impact-number{margin-top:auto!important;font-variant-numeric:tabular-nums!important}
#app-page-content #hv2 .home-impact-number b{font-size:30px!important;line-height:1.2!important;letter-spacing:-.02em!important;font-weight:850!important}
#app-page-content #hv2 .home-impact-number small{display:block!important;font-size:11px!important;margin:4px 0 0!important;color:#7a8b96!important;font-weight:650!important}
#app-page-content #hv2 .home-impact-number small[hidden]{display:none!important}
#app-page-content #hv2 .home-impact-card p{margin:10px 0 0!important;font-size:11px!important;line-height:1.7!important;color:#718592!important}
#app-page-content #hv2 .home-impact-card.is-empty{background:#f7f9fa!important;border-color:#e1e8ec!important}
#app-page-content #hv2 .home-impact-card.is-empty h3{font-size:14px!important;color:#6f8493!important}
#app-page-content #hv2 .home-impact-groups{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:20px!important}
#app-page-content #hv2 .home-impact-section .hv2-group{margin:0!important;padding:0!important;min-width:0!important;border:0!important;background:transparent!important}
#app-page-content #hv2 .home-impact-section .hv2-ghead{display:flex!important;justify-content:space-between!important;align-items:center!important;margin:0 0 4px!important;padding:0!important;border:0!important}
#app-page-content #hv2 .home-impact-section .hv2-pill{font-size:13px!important;font-weight:850!important;background:transparent!important;padding:0!important;line-height:1.8!important}
#app-page-content #hv2 .home-impact-section .hv2-cnt{font-size:11px!important;color:#78909f!important;text-align:right;white-space:normal!important}#app-page-content #hv2 .home-impact-section .hv2-h{flex:none;white-space:nowrap}
#app-page-content #hv2 .home-impact-section .hv2-row{display:grid!important;grid-template-columns:minmax(0,1fr) auto!important;gap:8px 12px!important;padding:13px 0!important;border-bottom:1px solid #e8eef2!important;border-top:0!important;align-items:center!important;cursor:pointer!important;transform:none!important}
#app-page-content #hv2 .home-impact-section .hv2-row[hidden]{display:none!important}
#app-page-content #hv2 .home-impact-section .hv2-row-main{display:block!important;min-width:0!important}
#app-page-content #hv2 .home-impact-section .hv2-row-main>b{display:block!important;margin:0!important;color:#29485d!important;font-size:14px!important;line-height:1.6!important;font-weight:800!important;white-space:normal!important;overflow-wrap:anywhere!important}
#app-page-content #hv2 .home-impact-section .hv2-row-main>b small{display:inline!important;color:#8a9ba6!important;font-size:10px!important;font-weight:500!important}
#app-page-content #hv2 .home-impact-section .hv2-row>strong{display:block!important;grid-column:2!important;grid-row:1!important;font-size:13px!important;text-align:right!important;white-space:nowrap!important;font-weight:850!important;font-variant-numeric:tabular-nums!important}
#app-page-content #hv2 .home-impact-section .hv2-cbar{display:block!important;width:100%!important;height:7px!important;margin-top:8px!important;border-radius:99px!important;background:#e9eff3!important;overflow:hidden!important}
#app-page-content #hv2 .home-impact-section .hv2-cbar>i{display:block!important;height:100%!important;border-radius:99px!important;min-width:0!important;transition:width .2s cubic-bezier(.22,.8,.26,1)!important}
#app-page-content #hv2 .home-impact-section .hv2-cbar>i[data-direction=up]{background:#cc4f46!important}
#app-page-content #hv2 .home-impact-section .hv2-cbar>i[data-direction=down]{background:#16835d!important}
#app-page-content #hv2 .home-impact-section .hv2-cbar>i[data-direction=flat]{background:#9aacb7!important}
#app-page-content #hv2 .home-impact-section .up{color:#cc4f46!important}
#app-page-content #hv2 .home-impact-section .down{color:#16835d!important}
#app-page-content #hv2 .home-impact-section .flat{color:#7d919e!important}
#app-page-content #hv2 .home-impact-section .hv2-impact-toggle{display:inline-flex!important;gap:4px!important;padding:4px!important;margin:0 0 7px!important;background:#edf4f7!important;border-radius:11px!important}
#app-page-content #hv2 .home-impact-section .hv2-impact-toggle button{min-height:40px!important;padding:8px 14px!important;border:1px solid transparent!important;border-radius:8px!important;background:transparent!important;color:#5b798d!important;font-size:12px!important;font-weight:800!important;transform:none!important}
#app-page-content #hv2 .home-impact-section .hv2-impact-toggle button[aria-pressed=true]{background:#dcecf4!important;border-color:#a8cadb!important;color:#235e7c!important;box-shadow:none!important}
#app-page-content #hv2 .home-impact-section button:active{background:#e0eef5!important;color:#285c78!important;transform:none!important}
#app-page-content #hv2 .home-impact-section .hv2-more{display:block!important;width:100%!important;min-height:40px!important;padding:8px!important;margin-top:5px!important;background:#f4f8fa!important;border:1px solid #e0e9ee!important;border-radius:9px!important;color:#54798e!important;font-size:11px!important;font-weight:750!important}
#app-page-content #hv2 .home-impact-section .hv2-more[hidden]{display:none!important}
#app-page-content #hv2 .home-impact-section .hv2-chart-detail{grid-column:1/-1!important;padding:10px!important;background:#f1f6f9!important;color:#59798d!important;border-radius:8px!important;font-size:11px!important;line-height:1.8!important}
#app-page-content #hv2 .home-impact-section .hv2-chart-detail[hidden]{display:none!important}
#app-page-content #hv2 .home-impact-section .impact-stale,#app-page-content #hv2 .home-impact-section .contribution-basis-notice{font-size:11px!important;line-height:1.8!important;color:#8b6e39!important;background:#fff8e9!important;border:1px solid #eee0c3!important;border-radius:10px!important;padding:10px 12px!important;margin:10px 0!important}
#app-page-content #hv2 .home-impact-section .impact-stale[style*="display:none"]{display:none!important}
#app-page-content #hv2 .home-impact-section .home-impact-caption{display:block!important;font-size:11px!important;line-height:1.8!important;margin:0 0 12px!important;color:#6d8393!important}
#app-page-content #hv2 .home-impact-section .home-impact-help{margin:10px 0 0!important;font-size:10px!important;line-height:1.8!important;color:#8497a3!important}
@media(max-width:699px){#app-page-content #hv2 .home-impact-groups{grid-template-columns:minmax(0,1fr)!important;gap:20px!important}#app-page-content #hv2 .home-impact-section{padding:16px 0!important}#app-page-content #hv2 .home-impact-card{padding:13px 11px!important;min-height:172px!important}#app-page-content #hv2 .home-impact-card h3{font-size:16px!important}#app-page-content #hv2 .home-impact-number b{font-size:27px!important}}
@media(prefers-reduced-motion:reduce){#app-page-content #hv2 .home-impact-section .hv2-cbar>i{transition:none!important}}
</style>
'''

_HV2_JS = r'''<script>
(function(){
  var root=document.getElementById('hv2');if(!root||root.dataset.ready==='1')return;root.dataset.ready='1';
  var holdings=root.querySelector('[data-hv2-holdings]');
  var finder=root.querySelector('[data-hold-search]');
  function normalizeName(v){return (v||'').normalize('NFKC').toLowerCase().replace(/台/g,'臺').trim();}
  var clearSearch=root.querySelector('[data-hold-clear]');
  if(finder&&holdings){
    finder.addEventListener('input',function(){syncGroup(holdings);});
    if(clearSearch)clearSearch.addEventListener('click',function(){
      finder.value='';
      syncGroup(holdings);
      finder.focus({preventScroll:true});
    });
  }
  function itemSel(g){return g.hasAttribute('data-hv2-holdings')?'.hv2-hold':'.hv2-row';}
  function syncGroup(g){
    var b=g.querySelector('[data-hv2-more]');if(!b)return;
    var lim=parseInt(g.getAttribute('data-limit'),10)||3,items=g.querySelectorAll(itemSel(g)+'[data-hv2-item]'),n=items.length,open=g.classList.contains('is-open');
    if(g===holdings&&finder){
      var terms=normalizeName(finder.value).split(/[\s,、;]+/).filter(Boolean),term=terms.length,hits=0;
      if(clearSearch)clearSearch.hidden=!finder.value;
      items.forEach(function(item,index){
        var label=normalizeName(item.dataset.name+' '+item.dataset.code);
        var match=!term||terms.some(function(token){return label.includes(token);});
        if(match)hits++;
        item.hidden=term?!match:!open&&index>=lim;
      });
      writeText(root.querySelector('[data-hold-count]'),term?(hits?hits+' / '+n+' 檔':'查無持股'):n+' 檔');
      if(term){b.hidden=true;return;}
    }else items.forEach(function(item,index){item.hidden=!open&&index>=lim;});
    var label=open?'收合 ▴':'查看其餘 '+Math.max(0,n-lim)+' 檔 ▾',hide=n<=lim;
    if(b.hidden!==hide)b.hidden=hide;if(b.textContent!==label)b.textContent=label;
    b.setAttribute('aria-expanded',String(open));
  }
  function syncAll(){syncImpact();root.querySelectorAll('[data-hv2-group]').forEach(syncGroup);syncToday();}
  // 走勢對決：近一個月我和大盤，贏的地方塗紅、輸的塗綠；下面是每天贏或輸。
  var duelKey='';
  // 每天一個收盤，兩點之間就是直線，和持股頁的走勢同一種畫法。
  function curve(points){return 'M'+points.map(function(p){return p.join(' ');}).join('L');}
  function brief(v){return (v>0?'+':'')+v.toFixed(1)+'%';}
  function md(day){return day.slice(5).split('-').map(Number).join('/');}
  function drawDuel(pct,market,rel){
    var box=root.querySelector('[data-home-duel]');if(!box)return;
    var key=[pct,market,rel].join('|');if(key===duelKey)return;duelKey=key;
    var rows=[];try{rows=JSON.parse(box.dataset.homeDuel).filter(function(r){return r[1]!=null&&r[2]!=null;});}catch(ignore){}
    var last=rows[rows.length-1],live=Number.isFinite(pct)&&Number.isFinite(market);
    if(last&&live&&last[0]<box.dataset.day)rows.push([box.dataset.day,((1+last[1]/100)*(1+pct/100)-1)*100,((1+last[2]/100)*(1+market/100)-1)*100]);
    if(rows.length<4){box.innerHTML='<p class="duel-wait">再累積幾天收盤，就能看到你和大盤的走勢</p>';return;}
    var n=rows.length,W=322,H=150,values=[];rows.forEach(function(r){values.push(r[1],r[2]);});
    var low=Math.min.apply(null,values),high=Math.max.apply(null,values),span=high-low||1;
    function at(i,v){return [+(4+i*(W-52)/(n-1)).toFixed(1),+(10+(high-v)/span*(H-22)).toFixed(1)];}
    var me=rows.map(function(r,i){return at(i,r[1]);}),mk=rows.map(function(r,i){return at(i,r[2]);}),meLine=curve(me),mkLine=curve(mk),end=me[n-1],mend=mk[n-1];
    var area=meLine+'L'+curve(mk.slice().reverse()).slice(1)+'Z';
    var gap=rows[n-1][1]-rows[n-1][2],push=Math.max(0,(15-Math.abs(end[1]-mend[1]))/2)*(end[1]<=mend[1]?-1:1);
    var days=[];for(var i=1;i<n;i++)days.push(((1+rows[i][1]/100)/(1+rows[i-1][1]/100)-(1+rows[i][2]/100)/(1+rows[i-1][2]/100))*100);
    if(Number.isFinite(rel)&&rows[n-1][0]===box.dataset.day)days[days.length-1]=rel;
    var most=Math.max.apply(null,days.map(Math.abs))||1,step=W/days.length,won=days.filter(function(v){return v>0;}).length;
    var word=Math.abs(gap)<.05?'和大盤差不多':(gap>0?'贏 ':'輸 ')+Math.abs(gap).toFixed(1)+' 個百分點';
    box.innerHTML='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="近一個月我 '+signed(rows[n-1][1])+'%，大盤 '+signed(rows[n-1][2])+'%"><defs><linearGradient id="duelGlow" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8fc4ee" stop-opacity=".34"/><stop offset="1" stop-color="#8fc4ee" stop-opacity="0"/></linearGradient><clipPath id="duelUp"><path d="'+mkLine+'L'+mend[0]+' 0L4 0Z"/></clipPath><clipPath id="duelDown"><path d="'+mkLine+'L'+mend[0]+' '+H+'L4 '+H+'Z"/></clipPath></defs>'
      +'<path class="duel-glow" fill="url(#duelGlow)" d="'+meLine+'L'+end[0]+' '+H+'L'+me[0][0]+' '+H+'Z"/><path class="duel-win" clip-path="url(#duelUp)" d="'+area+'"/><path class="duel-lose" clip-path="url(#duelDown)" d="'+area+'"/><path class="duel-market" d="'+mkLine+'"/><path class="duel-me" d="'+meLine+'"/>'
      +'<circle cx="'+end[0]+'" cy="'+end[1]+'" r="4.5"/><text class="me" x="'+(end[0]+9)+'" y="'+(end[1]+4+push)+'">我</text><text x="'+(mend[0]+9)+'" y="'+(mend[1]+4-push)+'">大盤</text></svg>'
      +'<p class="duel-dates"><span>'+md(rows[0][0])+'</span><span>'+md(rows[n-1][0])+'</span></p>'
      +'<p><span>近一個月</span><span>我 '+brief(rows[n-1][1])+'　大盤 '+brief(rows[n-1][2])+'　<b>'+word+'</b></span></p>'
      +'<svg class="duel-days" viewBox="0 0 '+W+' 34" aria-hidden="true">'+days.map(function(v,i){var h=Math.max(2.5,Math.sqrt(Math.abs(v)/most)*15);return '<rect class="'+(v>0?'duel-win':'duel-lose')+'" x="'+(i*step+1).toFixed(1)+'" y="'+(v>0?16-h:18).toFixed(1)+'" width="'+Math.max(2,Math.min(26,step-3)).toFixed(1)+'" height="'+h.toFixed(1)+'" rx="2.5"/>';}).join('')+'</svg>'
      +'<p><span>每天贏或輸大盤</span><b>'+days.length+' 天裡贏 '+won+' 天</b></p>';
    // 光點和手指查看用的點 (motion-depth.js)。
    box.duel={me:me};
    if(window.StockBotDepth)StockBotDepth.scrub(box.querySelector('svg'),box,me,function(i){return [rows[i][0].slice(5).replace('-','/'),[['我',brief(rows[i][1])],['大盤',brief(rows[i][2])]]];});
  }
  // 支撐壓力和「要注意」：隨後補上，拿不到就只留股價。
  (function(){
    if(!window.fetch||root.hasAttribute('data-home-empty'))return;
    var token='';try{token=new URLSearchParams(location.search).get('t')||localStorage.getItem('stockbot_web_token')||'';}catch(ignore){}
    var box=root.querySelector('[data-home-watch]'),shown='';
    // 上一份已經跟著頁面一起來了，先放上去，畫面就不會等一下再被推開。
    try{show(JSON.parse(box.dataset.homeWatch||'{}'),true);}catch(ignore){}
    // 不夠新的那份會帶 pending：背景正在重算，隔一會兒再來拿，最多三次。
    var waits=[12,14,20];
    load();
    function load(){
      fetch('/web/api/home-watch'+(token?'?t='+encodeURIComponent(token):''),{credentials:'same-origin',headers:{Accept:'application/json'}})
        .then(function(response){return response.ok?response.json():{};})
        .then(function(data){
          var again=data.pending&&waits.shift();
          if(data.pending&&!again)data.late=true;
          show(data);
          if(again)setTimeout(function(){if(root.isConnected&&!document.hidden)load();},again*1000);
        })
        .catch(function(){}).then(function(){root.querySelectorAll('[data-home-rail]:empty').forEach(function(slot){slot.hidden=true;});});
    }
    function show(data,first){
        var levels=data.levels||{};
        root.querySelectorAll('.hv2-hold[data-code]').forEach(function(card){
          var level=levels[card.dataset.code];if(!level)return;
          function money(v){return v?Number(v).toLocaleString('en-US',{minimumFractionDigits:v<100?2:0,maximumFractionDigits:2}):'—';}
          var slot=card.querySelector('[data-home-rail]'),price=card.querySelector('[data-home-holding-price]'),span=level[1]-level[0];if(!level[0]||!level[1]||!(span>0))return;
          // 舊的支撐壓力如果已經被現在的股價穿過，就不是現在的了，等新的。
          var live=Number(price.textContent.replace(/,/g,''));if(data.pending&&live>0&&(live<level[0]||live>level[1])){slot.textContent='';return;}
          slot.hidden=false;
          slot.innerHTML='<span class="rail"><i></i></span><small>撐 '+money(level[0])+'</small><small>壓 '+money(level[1])+'</small>';
          function place(){var now=Number(price.textContent.replace(/,/g,''));if(now>0)slot.querySelector('i').style.left=(Math.max(0,Math.min(1,(now-level[0])/span))*100).toFixed(1)+'%';}
          place();if(slot.dataset.live)return;slot.dataset.live='1';new MutationObserver(place).observe(price,{childList:true,characterData:true,subtree:true});
        });
        var list=data.notes||[],stamp=data.pending&&data.as_of?data.as_of+(data.late?' 的資料，暫時更新不到':' 的資料，更新中'):'',key=JSON.stringify([list,stamp]);if(!box||key===shown)return;
        shown=key;box.textContent='';if(!list.length&&!stamp){box.hidden=true;return;}
        if(stamp){var asof=document.createElement('p');asof.className='hv2-watch-asof';asof.textContent=stamp;box.appendChild(asof);}
        list.forEach(function(item){
          var link=document.createElement('a'),dot=document.createElement('i'),name=document.createElement('b'),text=document.createElement('span');
          link.href='/web/stock-analysis?code='+encodeURIComponent(item.code);link.dataset.appNav='1';dot.className=item.tone;var card=root.querySelector('.hv2-hold[data-code="'+item.code+'"]');name.textContent=card&&card.dataset.name||item.name;if(item.parts){item.parts.forEach(function(part,i){if(i)text.append('，');var bit=document.createElement('span');bit.className=part[1];bit.textContent=part[0];text.append(bit);});}else{text.className=item.tone;text.textContent=item.text;}
          var lim=document.createElement('small');if(item.limit){lim.dataset.lim=item.limit;lim.textContent=item.limit==='up'?'漲停':'跌停';}
          link.append(dot,name);if(item.limit)link.append(lim);link.append(text);box.appendChild(link);
        });
        if(!box.hidden)return;
        if(first!==true&&window.StockBotMotion)StockBotMotion.reveal(box,true);else box.hidden=false;
    }
  })();
  function writeText(el,value){if(el&&el.textContent!==value)el.textContent=value;}
  function signed(value){return(value>0?'+':'')+value.toFixed(2);}
  function tone(el,value){if(!el)return;el.classList.toggle('up',value>0);el.classList.toggle('down',value<0);}
  // 今天賺賠、贏或輸大盤：都由漲跌幅那兩格推出來，行情一更新就跟著換。
  function syncToday(){
    var box=root.querySelector('[data-home-today]');if(!box)return;
    function read(sel){var el=root.querySelector(sel),m=el&&el.textContent.match(/[+\-−]?\d[\d,]*\.?\d*(?=\s*%)/);return m?Number(m[0].replace('−','-').replace(/,/g,'')):NaN;}
    var pct=read('[data-home-portfolio-pct]'),rel=read('[data-home-relative]'),base=Number(box.dataset.base);
    var market=read('[data-home-market-pct]');if(!Number.isFinite(rel)&&Number.isFinite(pct)&&Number.isFinite(market))rel=pct-market;
    if(Number.isFinite(Number(box.dataset.pct))&&Math.abs(Number(box.dataset.pct)-pct)<.006)pct=Number(box.dataset.pct);
    var money=root.querySelector('[data-home-today-money]'),amount=Number.isFinite(pct)&&base>0?pct/100*base:NaN;
    if(money){
      var shown=Number.isFinite(amount)?(amount>0?'+':'')+Math.round(amount).toLocaleString('en-US'):'—';
      if(money.dataset.homeOriginal!==shown)money.dataset.homeOriginal=shown;
      if(window.__stockbotHomePrivacyMasked!==true&&money.getAttribute('aria-label')!==shown)writeText(money,shown);
      tone(money,amount);money.style.setProperty('--len',Math.max(6,(money.getAttribute('aria-label')||money.textContent).length));
    }
    var known=Number.isFinite(rel),same=known&&Math.abs(rel)<.005;
    var word=root.querySelector('[data-home-today-label]');if(word)writeText(word,word.dataset.day+(!Number.isFinite(amount)||!Math.round(amount)?'':amount>0?'賺':'賠'));
    drawDuel(pct,market,rel);
    writeText(root.querySelector('[data-home-versus-label]'),!known?'和大盤比':same?'和大盤':rel>0?'贏大盤':'輸大盤');
    var versus=root.querySelector('[data-home-versus]');
    writeText(versus,!known?'—':same?'一樣':Math.abs(rel).toFixed(2)+' 個百分點');tone(versus,known&&!same?rel:0);
  }
  function formatImpactDetail(row){
    var box=row.querySelector('[data-hv2-chart-detail]');
    if(!box||box.querySelector('.impact-fact')||!box.textContent)return;
    // Keep the original text, including separators, for live quote comparisons.
    var parts=box.textContent.split(/([・；])/),fragment=document.createDocumentFragment();
    parts.forEach(function(part,i){
      var node=document.createElement('span');
      if(i%2){node.hidden=true;}
      else{
        node.className='impact-fact';
        var metric=part.match(/^(個股漲跌|佔你的組合|占你的組合|目前權重|今日已實現)( .+)$/);
        if(metric){
          node.append(metric[1]);
          var value=document.createElement('b');
          value.textContent=metric[2];
          node.append(value);
        }else node.classList.add('impact-note');
      }
      if(!node.childNodes.length)node.textContent=part;
      fragment.append(node);
    });
    box.replaceChildren(fragment);
  }
  // 貢獻卡兩種看法：影響總資產（百分點）或個股自己的漲跌幅。選過的看法記在這支手機上。
  var IMPACT_KEY='stockbot_impact_view',impactMode='share',impactRun=0;
  try{if(localStorage.getItem(IMPACT_KEY)==='pct')impactMode='pct';}catch(ignore){}
  function impactValue(row){return Number(impactMode==='pct'?row.dataset.stockPct:row.dataset.contribution);}
  function impactText(value){return Number.isFinite(value)?signed(value)+'%':'—';}
  function syncImpact(){
    var rows=Array.prototype.slice.call(root.querySelectorAll('[data-home-chart-row]'));
    var mx=Math.max.apply(null,rows.map(function(row){return Math.abs(impactValue(row))||0;}).concat([0.0001]));
    rows.forEach(function(row){
      formatImpactDetail(row);
      var raw=impactValue(row),strong=row.querySelector('strong'),bar=row.querySelector('.hv2-cbar i');
      writeText(strong,impactText(raw));tone(strong,raw);
      if(bar){bar.style.width=(Number.isFinite(raw)?Math.min(100,Math.abs(raw)/mx*100):0).toFixed(1)+'%';bar.dataset.direction=raw>0?'up':raw<0?'down':'flat';}
    });
    var section=root.querySelector('.home-impact-section'),toggle=root.querySelector('.hi-mode');
    if(section)section.dataset.view=impactMode;
    if(toggle){
      toggle.dataset.impactMode=impactMode;
      toggle.querySelectorAll('[data-impact-view]').forEach(function(button){button.setAttribute('aria-pressed',String(button.dataset.impactView===impactMode));});
    }
    var split=root.querySelector('[data-impact-split]');if(!split)return;
    var counts=(split.dataset.counts||'').split(',').map(Number),sums=(split.dataset.sums||'').split(',').map(Number);
    ['positive','negative'].forEach(function(side,i){
      var list=root.querySelector('[data-home-contribution-rows="'+side+'"]'),own=[],total=sums[i]||0;
      if(list){
        own=Array.prototype.slice.call(list.querySelectorAll('[data-home-chart-row]'));
        // 照目前看的數字排名次：拉抬由大到小，拖累由最深開始。
        var sorted=own.slice().sort(function(a,b){return i?impactValue(a)-impactValue(b):impactValue(b)-impactValue(a);});
        if(sorted.some(function(row,n){return row!==own[n];}))sorted.forEach(function(row){list.appendChild(row);});
      }
      if(impactMode==='pct')total=own.length?own.reduce(function(sum,row){return sum+(impactValue(row)||0);},0)/own.length:0;
      var sum=root.querySelector('[data-impact-sum="'+side+'"]');
      writeText(root.querySelector('[data-impact-count="'+side+'"]'),(i?'拖累 ':'拉抬 ')+(counts[i]||0)+' 檔');
      writeText(sum,total?impactText(total):'0.00%');
      if(sum){sum.classList.toggle('up',total?total>0:!i);sum.classList.toggle('down',total?total<0:!!i);}
    });
    // 影響總資產時，橫條是兩邊力道；看漲跌時，是兩邊檔數。
    var weights=impactMode==='pct'?counts:sums,up=Math.abs(weights[0])||0,all=up+(Math.abs(weights[1])||0);
    split.hidden=!all;if(all)split.style.setProperty('--share',100*up/all+'%');
  }
  // 切換時：按鈕滑塊移過去、名次換位、數字滾到新值、長條伸縮。
  function switchImpact(mode){
    if(mode===impactMode)return;
    var section=root.querySelector('.home-impact-section');if(!section)return;
    var still=matchMedia('(prefers-reduced-motion: reduce)').matches||!section.animate;
    function number(el){return el?Number(el.textContent.replace(/[^\d.+-]/g,'')):NaN;}
    var rows=new Map(),sums=[];
    if(!still)section.querySelectorAll('[data-home-chart-row]').forEach(function(row){
      var bar=row.querySelector('.hv2-cbar i');
      rows.set(row,{top:row.hidden?null:row.getBoundingClientRect().top,width:bar?bar.getBoundingClientRect().width:0,value:number(row.querySelector('strong'))});
    });
    if(!still)section.querySelectorAll('[data-impact-sum]').forEach(function(el){sums.push([el,number(el)]);});
    impactMode=mode;var run=++impactRun;
    try{localStorage.setItem(IMPACT_KEY,mode);}catch(ignore){}
    syncAll();
    if(still)return;
    var ease='cubic-bezier(.22,.8,.26,1)',counters=[],order={positive:0,negative:0};
    rows.forEach(function(old,row){
      if(row.hidden||!row.isConnected)return;
      var side=row.parentNode.dataset.homeContributionRows,delay=(order[side]++)*45;
      var shift=old.top===null?14:old.top-row.getBoundingClientRect().top;
      row.getAnimations().forEach(function(a){a.cancel();});
      row.animate([{transform:'translateY('+shift+'px)',opacity:old.top===null?0:1},{transform:'translateY(0)',opacity:1}],{duration:420,delay:delay,easing:ease,fill:'backwards'});
      var bar=row.querySelector('.hv2-cbar i');
      if(bar){
        bar.getAnimations().forEach(function(a){a.cancel();});
        var target=bar.style.width;
        bar.animate([{width:old.width+'px'},{width:target}],{duration:420,delay:delay,easing:ease,fill:'backwards'});
      }
      counters.push({el:row.querySelector('strong'),from:old.value,to:function(){return impactValue(row);},delay:delay});
    });
    sums.forEach(function(pair){
      var el=pair[0],final=el.textContent,to=number(el);
      el.animate([{transform:'translateY(9px)',opacity:0},{transform:'translateY(0)',opacity:1}],{duration:280,easing:ease});
      counters.push({el:el,from:pair[1],to:function(){return to;},final:final,delay:0});
    });
    var start=performance.now();
    (function step(now){
      if(run!==impactRun||!section.isConnected)return;
      var busy=false;
      counters.forEach(function(c){
        var p=Math.max(0,Math.min(1,((now||start)-start-c.delay)/480)),to=c.to();
        if(p<1){busy=true;writeText(c.el,impactText(c.from+(to-c.from)*(1-Math.pow(1-p,3))));}
        else if(!c.done){c.done=true;writeText(c.el,c.final!==undefined?c.final:impactText(to));}
      });
      if(busy)requestAnimationFrame(step);
    })(start);
  }
  function unfold(node,open){if(!node)return;if(window.StockBotMotion)StockBotMotion.reveal(node,open);else node.hidden=!open;}
  root.addEventListener('click',function(ev){
    var tile=ev.target.closest('[data-home-tile]');
    if(tile){
      var show=tile.getAttribute('aria-expanded')!=='true';
      root.querySelectorAll('[data-home-tile]').forEach(function(other){
        var open=show&&other===tile,panel=root.querySelector('[data-home-panel="'+other.dataset.homeTile+'"]');
        other.setAttribute('aria-expanded',String(open));if(panel&&(open||!panel.hidden)){if(open)panel.hidden=false;else unfold(panel,false);}
        if(open&&panel){
          // 內容還在背景整理或今天還沒公布時，不要打開一片空白。
          var note=panel.querySelector('[data-home-panel-note]');if(note)note.remove();
          if(panel.offsetHeight<24){note=document.createElement('p');note.dataset.homePanelNote='';note.className='hv2-panel-note';note.textContent='今天的資料收盤後才會公布。';panel.appendChild(note);}
          panel.hidden=true;unfold(panel,true);panel.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});}
      });
      return;
    }
    var view=ev.target.closest('[data-impact-view]');
    if(view){switchImpact(view.dataset.impactView);return;}
    var more=ev.target.closest('[data-hv2-more]');
    if(more){var g=more.closest('[data-hv2-group]');if(g){g.classList.toggle('is-open');syncGroup(g);}return;}
    var trig=ev.target.closest('.hv2-hold-trigger');
    if(trig){var card=trig.closest('.hv2-hold'),panel=card&&card.querySelector('.hv2-hold-more');if(!panel)return;var open=trig.getAttribute('aria-expanded')!=='true';trig.setAttribute('aria-expanded',open?'true':'false');unfold(panel,open);return;}
    var sort=ev.target.closest('[data-hv2-sort]');
    if(sort){var list=root.querySelector('[data-hv2-list]');if(!list)return;var key=sort.getAttribute('data-hv2-sort'),cards=Array.prototype.slice.call(list.querySelectorAll('.hv2-hold'));
      var ascending=sort.dataset.order?sort.dataset.order!=='asc':key==='name';
      root.querySelectorAll('[data-hv2-sort]').forEach(function(btn){delete btn.dataset.order;});
      sort.dataset.order=ascending?'asc':'desc';
      cards.sort(function(a,b){
        var delta=key==='name'?(a.dataset.name||'').localeCompare(b.dataset.name||'','zh-Hant'):Number(a.dataset[key])-Number(b.dataset[key]);
        return ascending?delta:-delta;
      });
      cards.forEach(function(c){list.appendChild(c);});
      root.querySelectorAll('[data-hv2-sort]').forEach(function(x){x.classList.toggle('is-active',x===sort);x.setAttribute('aria-pressed',x===sort?'true':'false');});
      writeText(root.querySelector('[data-hv2-sort-note]'),{name:'名稱',weight:'占比',gain:'今天賺賠',pnl:'總損益'}[key]+'，'+(key==='name'?(ascending?'筆畫少到多':'筆畫多到少'):key==='weight'?(ascending?'小到大':'大到小'):(ascending?'賠最多在前':'賺最多在前')));syncAll();return;}
  });
  var busy=false;
  if(window.MutationObserver){new MutationObserver(function(){if(busy)return;busy=true;setTimeout(function(){busy=false;syncAll();},50);}).observe(root,{childList:true,subtree:true});}
  root.addEventListener('home:contributionsupdated',syncAll);
  syncAll();
})();
</script>'''

_HOME_FEEDBACK_STYLE = r'''<style>
/* Home interaction feedback: readable states without changing market colors. */
#app-page-content #hv2.hv2 .hv2-feature-launcher>a{display:flex!important;align-items:center!important;gap:9px!important;padding:12px 10px!important;min-height:82px!important;border:1px solid #d5e2e8!important;border-radius:14px!important;background:#fff!important;box-shadow:0 3px 10px rgba(32,65,78,.06)!important;color:#254858!important;text-decoration:none!important;transition:transform .12s cubic-bezier(.22,.8,.26,1),box-shadow .12s cubic-bezier(.22,.8,.26,1)!important}
#app-page-content #hv2.hv2 .hv2-feature-launcher>a>span{display:flex!important;flex:1!important;min-width:0!important;flex-direction:column!important;gap:5px!important}
#app-page-content #hv2.hv2 .hv2-feature-launcher>a>em{display:block!important;flex:none!important;margin:0!important;color:#5d8177!important;font-size:22px!important}
#app-page-content #hv2.hv2 .hv2-feature-launcher>a b{font-size:13px!important;line-height:1.5!important}
#app-page-content #hv2.hv2 .hv2-feature-launcher>a small{font-size:10px!important;line-height:1.5!important;white-space:normal!important}
#app-page-content #hv2.hv2 :is(button,[role=button],summary,.hv2-feature-launcher>a){cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:rgba(71,124,103,.12)!important}
#app-page-content #hv2.hv2 :is(button,[role=button],summary,.hv2-feature-launcher>a):focus-visible{outline:3px solid #6eaa91!important;outline-offset:3px!important}
#app-page-content #hv2.hv2 :is(.hv2-seg,.hv2-impact-toggle){display:flex!important;gap:5px!important;padding:4px!important;background:#e9f0ee!important;border:1px solid #d7e3dd!important;border-radius:12px!important}
#app-page-content #hv2.hv2 :is(.hv2-seg,.hv2-impact-toggle)>button{min-height:42px!important;margin:0!important;padding:8px 10px!important;border:1px solid transparent!important;border-radius:8px!important;background:transparent!important;color:#597267!important;-webkit-text-fill-color:#597267!important;font-weight:800!important;box-shadow:none!important;transition:none!important;transform:none!important}
#app-page-content #hv2.hv2 :is(.hv2-seg,.hv2-impact-toggle)>button[aria-pressed=true]{background:#fff!important;color:#285d48!important;-webkit-text-fill-color:#285d48!important;border-color:#92b9a5!important;box-shadow:0 2px 5px rgba(37,83,62,.1),inset 0 -2px 0 #65987d!important}
#app-page-content #hv2.hv2 .hv2-impact-toggle>button[aria-pressed=true]::before{content:'✓';margin-right:4px}
#app-page-content #hv2.hv2 .hv2-more{display:block!important;width:100%!important;min-height:44px!important;margin:10px 0 4px!important;padding:11px!important;border:1px solid #bad2c5!important;border-radius:10px!important;background:#f1f7f3!important;color:#315f49!important;-webkit-text-fill-color:#315f49!important;font-size:12px!important;font-weight:800!important;text-decoration:none!important;box-shadow:0 2px 0 rgba(39,80,57,.05)!important;transition:none!important}
#app-page-content #hv2.hv2 .hv2-more[aria-expanded=true]{background:#e4f0e8!important;border-color:#89ae98!important;box-shadow:inset 0 0 0 1px #b9d1c2!important}
#app-page-content #hv2.hv2 :is([data-home-chart-row],.hv2-hold){border:1px solid #dce6e9!important;border-radius:12px!important;background:#fff!important;margin:8px 0!important;overflow:hidden!important}
#app-page-content #hv2.hv2 [data-home-chart-row]{padding:12px!important;transition:none!important}
#app-page-content #hv2.hv2 [data-home-chart-row][aria-expanded=true]{background:#f1f7f3!important;border-color:#91b6a1!important;box-shadow:inset 3px 0 0 #759c82!important}
#app-page-content #hv2.hv2 [data-home-chart-row] .hv2-row-main::after{content:'點看計算依據 ⌄';display:block;font-size:10px;line-height:1.7;margin-top:7px;color:#71877c}
#app-page-content #hv2.hv2 [data-home-chart-row][aria-expanded=true] .hv2-row-main::after{content:'收合計算依據 ⌃';color:#315f49}
/* 個股列預設不能點、不展開：整列只當顯示，避免手指放在列上滑動時捲不動 */
#app-page-content #hv2.hv2 [data-home-chart-row]{cursor:default!important;-webkit-tap-highlight-color:transparent}
#app-page-content #hv2.hv2 [data-home-chart-row] .hv2-row-main::after,#app-page-content #hv2.hv2 [data-home-chart-row] [data-hv2-chart-detail]{display:none!important}
#app-page-content #hv2.hv2 [data-home-chart-row]:is(:hover,:active){background:#fff!important;border-color:#dce6e9!important;box-shadow:none!important;transform:none!important}
#app-page-content #hv2.hv2 .hv2-chart-detail{border-top:1px solid #d2e1d7!important;padding:10px 0 0!important;margin-top:3px!important;color:#4f6b5a!important;font-size:11px!important;line-height:1.9!important}
#app-page-content #hv2.hv2 .hv2-hold-trigger{display:block!important;width:100%!important;min-height:58px!important;text-align:left!important;padding:12px 10px!important;border:0!important;border-radius:11px!important;background:transparent!important;color:inherit!important;-webkit-text-fill-color:currentColor!important;transition:none!important;box-shadow:none!important}
#app-page-content #hv2.hv2 .hv2-hold-trigger[aria-expanded=true]{background:#edf5ef!important;box-shadow:inset 3px 0 0 #759c82!important}
#app-page-content #hv2.hv2 .hv2-hold-more{padding:12px!important;border-top:1px solid #d3e1d8!important;background:#f7faf8!important}
#app-page-content #hv2.hv2 .hv2-eye{display:grid!important;place-items:center!important;width:44px!important;height:44px!important;border:1px solid rgba(216,235,223,.4)!important;border-radius:50%!important;background:rgba(255,255,255,.08)!important}
#app-page-content #hv2.hv2 .hv2-eye[aria-pressed=true]{background:rgba(190,226,204,.22)!important;border-color:#a4d6b9!important}
#app-page-content #hv2.hv2 :is(.hv2-sum,.hv2-sum2){display:flex!important;justify-content:space-between!important;align-items:center!important;min-height:52px!important;padding:13px!important;border:1px solid #c5d8cc!important;border-radius:12px!important;background:#f4f8f5!important;color:#315d47!important}
#app-page-content #hv2.hv2 .hv2-sum::after{content:'⌄';flex:none;margin-left:8px;color:#568067;font-size:19px}
#app-page-content #hv2.hv2 .hv2-fold[open]>.hv2-sum::after{content:'⌃'}
#app-page-content #hv2.hv2 .hv2-fold[open]>.hv2-sum{background:#e6f1e9!important;border-color:#8eb69e!important}
#app-page-content #hv2.hv2 .hv2-journal-wrap:empty{display:none!important}
#app-page-content #hv2.hv2 :is(.hv2-feature-launcher>a,.hv2-more,.hv2-seg button,.hv2-impact-toggle button,.hv2-hold-trigger,[data-home-chart-row],.hv2-sum):active{background:#dfeee4!important;border-color:#80ab91!important;box-shadow:inset 0 0 0 2px #a3c3af!important;filter:none!important;transform:scale(.985)!important}
@media(hover:hover){#app-page-content #hv2.hv2 :is(.hv2-feature-launcher>a,.hv2-more,.hv2-hold-trigger,[data-home-chart-row]):hover{background:#f0f6f2!important;border-color:#99b9a6!important}}
@media(max-width:380px){#app-page-content #hv2.hv2 .hv2-feature-launcher>a{gap:7px!important;padding:10px 8px!important}#app-page-content #hv2.hv2 .hv2-feature-launcher i{width:32px!important;height:36px!important}#app-page-content #hv2.hv2 .hv2-feature-launcher>a b{font-size:12px!important}#app-page-content #hv2.hv2 :is(.hv2-seg,.hv2-impact-toggle)>button{padding:8px!important;font-size:11px!important}}
@media(prefers-reduced-motion:reduce){#app-page-content #hv2.hv2 :is(button,[role=button],.hv2-feature-launcher>a){transition:none!important}#app-page-content #hv2.hv2 :is(button,[role=button],.hv2-feature-launcher>a):active{transform:none!important}}
@media print{#app-page-content .position-journal{content-visibility:visible!important;contain-intrinsic-size:none!important}#app-page-content #hv2.hv2 .hv2-journal-wrap{content-visibility:visible!important;contain-intrinsic-size:none!important}}
/* Explicit hidden rule must win over interactive layout rules. */
#app-page-content #hv2.hv2 [hidden]{display:none!important}
</style>'''
