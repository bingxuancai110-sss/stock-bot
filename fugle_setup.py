"""設定 → 富果即時股價：說明這是什麼、一步一步申請金鑰、貼上啟用。

金鑰欄位本身由 static/fugle-live.js 放進 `data-fugle-slot`（只存在使用者的裝置，不經過伺服器）。
"""

REGISTER_URL = "https://www.fugle.tw/account/register?referrer=api"
KEYS_URL = "https://developer.fugle.tw/docs/key/"

_CSS = """<style>
.fg-card{margin:12px 0;padding:18px;border:1px solid var(--rule,#e3e9ef);border-radius:16px;background:var(--paper,#fff);color:var(--ink,#1d3447)}
.fg-card h3{margin:0 0 8px;font-size:18px;font-weight:800;line-height:1.5}
.fg-card p{margin:8px 0 0;font-size:14px;line-height:1.8}
.fg-soft{color:var(--ink-soft,#5d6f7f);font-size:12.5px!important}
.fg-vs{display:grid;gap:8px;margin-top:12px}
.fg-vs div{padding:11px 13px;border-radius:12px;border:1px solid var(--rule,#e3e9ef);font-size:13.5px;line-height:1.7}
.fg-vs b{display:block;font-size:14px}
.fg-vs .is-on{border-color:#2f8f6b;background:rgba(47,143,107,.11)}
.fg-owner{border-color:#2f8f6b;background:rgba(47,143,107,.11)}
.fg-sec{margin:20px 4px 4px;font-size:13px;font-weight:700;opacity:.65}
.fg-head{display:flex;align-items:center;gap:10px}
.fg-num{flex:none;width:30px;height:30px;border-radius:50%;display:grid;place-items:center;background:#245779;color:#fff;-webkit-text-fill-color:#fff;font-weight:800;font-size:15px}
.fg-head h3{margin:0}
#app-page-content a.fg-btn{display:block;margin-top:12px;padding:12px 14px;border-radius:10px;text-align:center;text-decoration:none;font-weight:800;font-size:14px;background:#245779;color:#fff!important;-webkit-text-fill-color:#fff}
.fg-shot{margin:12px 0 0}
.fg-shot img{display:block;width:100%;height:auto;border-radius:12px;border:1px solid #d5dde4}
.fg-shot figcaption{margin-top:6px;font-size:12px;color:var(--ink-soft,#5d6f7f);line-height:1.6}
.fg-mock{margin-top:12px;padding:16px;border-radius:12px;border:1px solid #d5dde4;background:#fff;color:#2b2b2b;pointer-events:none;user-select:none}
.fg-mock *{color:inherit;-webkit-text-fill-color:currentColor}
.fg-mock strong{display:block;font-size:16px;margin-bottom:10px}
.fg-field{padding:10px 12px;border:1px solid #d0d5da;border-radius:8px;font-size:13px;color:#8a9199}
.fg-fake{margin-top:10px;padding:10px;border-radius:8px;text-align:center;font-weight:800;font-size:13px;background:#f3b01c;color:#fff}
.fg-mark{outline:3px solid #e4574c;outline-offset:3px}
.fg-page details{margin-top:8px;border-top:1px solid var(--rule,#e3e9ef);padding-top:8px}
.fg-page summary{cursor:pointer;font-weight:700;font-size:14px;min-height:30px}
/* 富果面板在這一頁只留：金鑰欄、記住、啟用／停止／更換／清除、連線結果 */
.fg-page #stockbot-fugle-panel,.fg-page #quote-lab,.fg-page main.quote-lab{margin:12px 0 0;border:0!important;background:transparent!important;box-shadow:none!important;padding:0!important}
.fg-page #stockbot-fugle-panel>summary,.fg-page #quote-lab h2#ql-connect-title,.fg-page #ql-mode-status,.fg-page #quote-lab #ql-connect-title~p:not(#ql-key-help):not(#ql-remember-status),.fg-page .ql-follow:has(#ql-follow),.fg-page label[for=ql-symbols],.fg-page #ql-symbols,.fg-page #ql-holdings-status,.fg-page #ql-rest-status,.fg-page .ql-panel[aria-labelledby=ql-quotes-title]{display:none!important}
.fg-page #quote-lab{margin:0;color:inherit}
.fg-page #quote-lab .ql-panel{margin:0;padding:0;border:0;background:transparent;box-shadow:none}
.fg-page #quote-lab .ql-panel+.ql-panel{margin-top:14px;padding:13px 14px;border:2px solid var(--rule,#d5dde4);border-radius:12px}
.fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=live]){border-color:#2f8f6b;background:rgba(47,143,107,.11)}
.fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=error]){border-color:#c4473d;background:rgba(196,71,61,.1)}
.fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=connecting]),.fg-page #quote-lab .ql-panel+.ql-panel:has([data-state=retry]){border-color:#c99a2e;background:rgba(201,154,46,.11)}
.fg-page #quote-lab .ql-status-head h2{font-size:15px}
.fg-page #quote-lab .ql-state{font-size:13px}
</style>"""


def _step(number, title, inner):
    return (f'<section class="fg-card"><div class="fg-head"><span class="fg-num">{number}</span>'
            f'<h3>{title}</h3></div>{inner}</section>')


def _link(url, label):
    return f'<a class="fg-btn" href="{url}" target="_blank" rel="noopener noreferrer">{label}</a>'


def section_html(server_connected, slot_html):
    """server_connected：這個帳號用伺服器上的金鑰，不用自己填。"""
    intro = (
        '<section class="fg-card"><h3>讓股價在盤中即時跳動</h3>'
        '<p>富果是一家提供台股行情的公司。跟它免費拿一組「金鑰」貼進來，'
        '「今日」和「持股」頁的股價就會跟著市場即時更新。</p>'
        '<div class="fg-vs"><div><b>不填：照樣能用</b>股價來自公開資料，盤中可能慢大約 20 分鐘。</div>'
        '<div class="is-on"><b>填了：盤中即時</b>這支手機開著網站時，成交價自己更新。</div></div>'
        '<p class="fg-soft">金鑰就是一串通行碼，只能看行情，不能下單，也不是你的密碼。</p></section>')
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

    return (_CSS + '<div class="fg-page">' + intro + owner + '<div class="fg-sec">怎麼申請，照順序做</div>'
            + step1 + step2 + step3 + step4 + ('' if server_connected else result) + faq + '</div>')
