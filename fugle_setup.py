"""設定 → 富果即時股價：說明這是什麼、一步一步申請金鑰、貼上啟用。

金鑰欄位本身由 static/fugle-live.js 放進 `data-fugle-slot`（只存在使用者的裝置，不經過伺服器）。
"""

REGISTER_URL = "https://www.fugle.tw/account/register?referrer=api"
KEYS_URL = "https://developer.fugle.tw/docs/key/"

_CSS = """<style>
.fg-card{margin:12px 0;padding:18px;border:1px solid var(--rule,#e3e9ef);border-radius:18px;background:var(--paper,#fff);color:var(--ink,#1d3447)}
.fg-card h3{margin:0;font-size:18px;font-weight:800;line-height:1.5}
.fg-card p{margin:10px 0 0;font-size:14px;line-height:1.8}
.fg-soft{color:var(--ink-soft,#5d6f7f);font-size:12.5px!important}
@layer sbstyle{
#app-page-content .fg-page .fg-hero{background:#1f4e70!important;border:0!important;color:#fff!important;padding:22px 20px!important;overflow:hidden}
#app-page-content .fg-page .fg-hero *{color:#fff!important;-webkit-text-fill-color:#fff!important}
}
.fg-hero h3{font-size:23px}
.fg-hero svg{display:block;width:100%;height:auto;margin-top:14px}
.fg-hero .fg-line{stroke-dasharray:420;animation:fg-draw 3.2s ease-out infinite}
.fg-hero .fg-dot{animation:fg-pulse 1.6s ease-in-out infinite}
@keyframes fg-draw{0%{stroke-dashoffset:420}55%,100%{stroke-dashoffset:0}}
@keyframes fg-pulse{50%{opacity:.25}}
@media(prefers-reduced-motion:reduce){.fg-hero .fg-line,.fg-hero .fg-dot{animation:none}}
.fg-vs{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0}
.fg-vs>div{padding:14px 12px;border-radius:16px;border:1px solid var(--rule,#e3e9ef);background:var(--paper,#fff);text-align:center;font-size:12.5px;line-height:1.6;color:var(--ink,#1d3447)}
.fg-vs b{display:block;margin:4px 0;font-size:19px;font-weight:800}
.fg-vs .is-on{border:2px solid #2f8f6b;background:rgba(47,143,107,.11)}
.fg-owner{border:2px solid #2f8f6b}
.fg-fugle{border-top:4px solid #f3b01c}
@layer sbstyle{
#app-page-content .fg-page a.fg-link{display:flex!important;align-items:center;gap:12px;margin-top:10px!important;padding:12px 14px!important;border-radius:14px!important;border:1px solid rgba(243,176,28,.55)!important;background:rgba(243,176,28,.12)!important;text-decoration:none;color:inherit!important}
#app-page-content .fg-page a.fg-btn{display:block!important;margin-top:12px!important;padding:13px 14px!important;border-radius:12px!important;text-align:center;text-decoration:none;font-weight:800;font-size:14px;background:#245779!important;color:#fff!important;-webkit-text-fill-color:#fff!important}
}
.fg-link i{flex:none;width:40px;height:40px;border-radius:12px;background:#f3b01c;display:grid;place-items:center;font-style:normal;font-weight:800;color:#fff;-webkit-text-fill-color:#fff}
.fg-link span{flex:1;min-width:0;line-height:1.5}
.fg-link b{display:block;font-size:15px}
.fg-link small{display:block;font-size:11.5px;opacity:.7;overflow-wrap:anywhere}
.fg-sec{margin:22px 4px 8px;font-size:13px;font-weight:700;opacity:.65}
.fg-steps{position:relative;padding-left:40px}
.fg-steps::before{content:"";position:absolute;left:14px;top:30px;bottom:30px;width:3px;border-radius:3px;background:linear-gradient(#245779,#2f8f6b)}
.fg-steps>.fg-card{position:relative}
.fg-num{position:absolute;left:-40px;top:16px;width:31px;height:31px;border-radius:50%;display:grid;place-items:center;background:#245779;color:#fff;-webkit-text-fill-color:#fff;font-weight:800;font-size:15px;box-shadow:0 0 0 5px var(--sb-color-page,#edf1f5)}
.fg-shot{margin:12px 0 0}
.fg-shot img{display:block;width:100%;height:auto;border-radius:12px;border:1px solid #d5dde4;box-shadow:0 6px 16px rgba(20,50,75,.12)}
.fg-shot figcaption{margin-top:6px;font-size:12px;color:var(--ink-soft,#5d6f7f);line-height:1.6}
.fg-mock{margin-top:12px;padding:16px;border-radius:12px;border:1px solid #d5dde4;background:#fff;color:#2b2b2b;pointer-events:none;user-select:none;box-shadow:0 6px 16px rgba(20,50,75,.12)}
.fg-mock *{color:inherit;-webkit-text-fill-color:currentColor}
.fg-mock strong{display:block;font-size:16px;margin-bottom:10px}
.fg-field{padding:10px 12px;border:1px solid #d0d5da;border-radius:8px;font-size:13px;color:#8a9199}
.fg-fake{margin-top:10px;padding:10px;border-radius:8px;text-align:center;font-weight:800;font-size:13px;background:#f3b01c;color:#fff}
.fg-mark{outline:3px solid #e4574c;outline-offset:3px}
.fg-page details{margin-top:8px;border-top:1px solid var(--rule,#e3e9ef);padding-top:8px}
.fg-page summary{cursor:pointer;font-weight:700;font-size:14px;min-height:30px}
/* 富果面板在這一頁只留：金鑰欄、記住、啟用／停止／更換／清除、連線結果。
   要放在 sbstyle 層，才壓得過 app 與風格層的 !important。 */
.fg-page #stockbot-fugle-panel>summary,.fg-page #quote-lab h2#ql-connect-title,.fg-page #ql-mode-status,.fg-page #quote-lab #ql-connect-title~p:not(#ql-key-help):not(#ql-remember-status),.fg-page .ql-follow:has(#ql-follow),.fg-page label[for=ql-symbols],.fg-page #ql-symbols,.fg-page #ql-holdings-status,.fg-page #ql-rest-status,.fg-page .ql-panel[aria-labelledby=ql-quotes-title]{display:none!important}
@layer sbstyle{
#app-page-content#app-page-content#app-page-content#app-page-content .fg-page #stockbot-fugle-panel{margin:14px 0 0!important;padding:0!important;border:0!important;background:transparent!important;box-shadow:none!important}
#app-page-content .fg-page #quote-lab{margin:0!important;padding:0!important;background:transparent!important;color:inherit}
#app-page-content .fg-page #quote-lab .ql-panel{margin:0!important;padding:0!important;border:0!important;background:transparent!important;box-shadow:none!important}
#app-page-content .fg-page #quote-lab label[for=ql-key]{margin:0 0 8px!important;font-size:15px}
#app-page-content .fg-page #quote-lab #ql-key{min-height:54px!important;border:2px dashed #2f7fb0!important;border-radius:14px!important;background:var(--paper,#fff)!important;font-size:16px!important}
#app-page-content .fg-page #quote-lab #ql-key:focus{border-style:solid!important}
#app-page-content .fg-page #quote-lab .ql-controls{display:grid!important;grid-template-columns:1fr 1fr 1fr;gap:8px}
#app-page-content .fg-page #quote-lab .ql-controls button{min-width:0;padding:8px 4px!important;font-size:12px!important}
#app-page-content .fg-page #quote-lab .ql-controls #ql-start{grid-column:1/-1;min-height:54px!important;border:0!important;border-radius:14px!important;background:#245779!important;color:#fff!important;-webkit-text-fill-color:#fff!important;font-size:16px!important}
#app-page-content .fg-page #quote-lab .ql-panel+.ql-panel{margin-top:14px!important;padding:13px 14px!important;border:2px solid var(--rule,#d5dde4)!important;border-radius:14px!important}
#app-page-content .fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=live]){border-color:#2f8f6b!important;background:rgba(47,143,107,.11)!important}
#app-page-content .fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=error]){border-color:#c4473d!important;background:rgba(196,71,61,.1)!important}
#app-page-content .fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=connecting]),#app-page-content .fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=retry]){border-color:#c99a2e!important;background:rgba(201,154,46,.11)!important}
#app-page-content .fg-page #quote-lab .ql-status-head h2{font-size:15px}
#app-page-content .fg-page #quote-lab .ql-state{font-size:13px}
}
</style>"""

_ART = (
    '<svg viewBox="0 0 320 120" role="img" aria-label="手機上的股價即時跳動">'
    '<rect x="8" y="6" width="304" height="108" rx="16" fill="#fff" fill-opacity=".1"/>'
    '<text x="24" y="32" font-size="12" fill="#fff" opacity=".75">盤中股價</text>'
    '<circle class="fg-dot" cx="258" cy="28" r="5" fill="#7ff0bd"/>'
    '<text x="270" y="32" font-size="12" font-weight="700" fill="#fff">即時</text>'
    '<path d="M24 98H296M24 72H296M24 46H296" stroke="#fff" stroke-opacity=".12" fill="none"/>'
    '<path class="fg-line" d="M24 94 56 84 80 90 112 66 140 74 172 56 196 64 226 44 252 54 294 42" '
    'fill="none" stroke="#ffd166" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>'
    '<circle class="fg-dot" cx="294" cy="42" r="6" fill="#ffd166"/></svg>')


def _step(number, title, inner):
    return f'<section class="fg-card"><span class="fg-num">{number}</span><h3>{title}</h3>{inner}</section>'


def _fugle_link(url, title, shown):
    return (f'<a class="fg-link" href="{url}" target="_blank" rel="noopener noreferrer"><i aria-hidden="true">富</i>'
            f'<span><b>{title}</b><small>{shown}</small></span><em aria-hidden="true">↗</em></a>')


def _link(url, label):
    return f'<a class="fg-btn" href="{url}" target="_blank" rel="noopener noreferrer">{label}</a>'


def section_html(server_connected, slot_html):
    """server_connected：這個帳號用伺服器上的金鑰，不用自己填。"""
    intro = (
        '<section class="fg-card fg-hero"><h3>讓股價在盤中即時跳動</h3>'
        '<p>富果是提供台股行情的公司。免費跟它拿一組「金鑰」貼進來就好。</p>' + _ART + '</section>'
        '<div class="fg-vs"><div>不填，照樣能用<b>慢約 20 分</b>公開資料</div>'
        '<div class="is-on">填了金鑰<b>盤中即時</b>開著網站就更新</div></div>'
        '<p class="fg-soft">金鑰是一串通行碼，只能看行情，不能下單，也不是你的密碼。</p>'
        '<section class="fg-card fg-fugle"><h3>富果官方連結</h3>'
        + _fugle_link(REGISTER_URL, "註冊富果帳號", "www.fugle.tw")
        + _fugle_link(KEYS_URL, "申請行情金鑰", "developer.fugle.tw")
        + '</section>')
    owner = ('<section class="fg-card fg-owner"><h3>你的帳號已經接好了，不用填</h3>'
             '<p>你用的是網站主機上的金鑰。下面是其他使用者要照著做的步驟。</p></section>') if server_connected else ''

    step1 = _step(1, "先註冊富果（免費）",
        '<p>按下面的按鈕，輸入手機號碼或電子信箱，照畫面做完。已經有帳號就跳到第 2 步。</p>'
        '<div class="fg-mock" aria-hidden="true"><strong>註冊富果</strong>'
        '<div class="fg-field">輸入手機號碼或電子信箱</div><div class="fg-fake fg-mark">下一步</div></div>'
        '<p class="fg-soft">示意圖</p>' + _link(REGISTER_URL, "打開富果註冊頁"))
    step2 = _step(2, "打開金鑰頁，登入",
        '<p>按下面的按鈕，再按藍色的「登入富果」。</p>'
        '<figure class="fg-shot"><img src="/static/fugle-guide/keys-login.jpg" width="562" height="290" loading="lazy" '
        'alt="富果金鑰頁，上面有「登入富果」連結"><figcaption>富果網站的金鑰頁</figcaption></figure>'
        + _link(KEYS_URL, "打開富果金鑰頁"))
    step3 = _step(3, "產生金鑰，複製起來",
        '<p>登入後會看到「API 金鑰清單」，按右邊的<b>「新增 API 金鑰」</b>。</p>'
        '<figure class="fg-shot"><img src="/static/fugle-guide/keys-add.jpg" width="840" height="500" loading="lazy" '
        'alt="API 金鑰清單，右上方圈起「新增 API 金鑰」"><figcaption>富果金鑰頁（裁切放大）。紅框就是要按的地方。</figcaption></figure>'
        '<p>清單裡出現一長串英文和數字後，整串複製起來，不要手打。</p>'
        '<p class="fg-soft">產生金鑰代表同意富果的行情使用規範（不能轉給別人用）。這串不要貼到群組或截圖給人。</p>')
    if server_connected:
        step4 = _step(4, "回到這裡貼上，按「啟用」",
            '<div class="fg-mock" aria-hidden="true"><strong>行情 API Key</strong>'
            '<div class="fg-field">••••••••••••••••</div><div class="fg-fake fg-mark">啟用富果行情</div></div>'
            '<p class="fg-soft">示意圖（你的帳號不用做這步）</p>')
    else:
        step4 = _step(4, "貼在這裡，按「啟用」",
            '<p>長按格子 → 貼上 → 按「啟用富果行情」。結果會顯示在按鈕下面。</p>' + slot_html)
    result = _step(5, "看結果",
        '<p><b style="color:#2f8f6b">已連線</b>：成功了，不用再做任何事。</p>'
        '<p><b style="color:#c4473d">金鑰無效</b>：多半是沒複製到完整一串，回富果重新複製再貼一次。</p>'
        '<p>還沒有任何持股的話會啟用不了，先到「持股」新增一檔再回來。</p>')

    faq = (
        '<section class="fg-card"><h3>常見問題</h3>'
        '<details><summary>要錢嗎？</summary><p>不用。富果的「基本用戶」免費方案就夠用，這裡不會幫你訂閱付費方案。</p></details>'
        '<details><summary>我的金鑰會被看到嗎？</summary><p>金鑰只存在你這支手機的瀏覽器，直接送給富果，不會傳到本網站的主機。共用的裝置請取消「記住此裝置」。</p></details>'
        '<details><summary>換手機或清掉瀏覽器資料？</summary><p>要再貼一次金鑰。</p></details>'
        '<details><summary>全部股票都是秒跳嗎？</summary><p>免費方案最多 5 檔秒跳，其他持股大約每 15 秒以上查一次。LINE 和通知不受這個設定影響。</p></details>'
        '</section>')

    return (_CSS + '<div class="fg-page">' + intro + owner + '<div class="fg-sec">怎麼申請，照順序做</div><div class="fg-steps">'
            + step1 + step2 + step3 + step4 + ('' if server_connected else result) + '</div>' + faq + '</div>')
