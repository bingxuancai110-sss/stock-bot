"""固定內容的小段頁面：需要登入、連結失效、離線、通知設定卡。"""


RETIRED_LINK_HTML = """
<div class="card" style="padding:20px;margin:18px 0">
  <h2>這個連結已經失效</h2>
  <p>為了保護帳號，以前發出的登入連結都停用了。你的持股和設定都還在。</p>
  <p>請到 LINE 和台股 BOT 的一對一聊天，打「網頁」，再按新的按鈕進來。</p>
  <p class="sell-hint" style="margin-top:12px">原本就用 Google 登入的話，<a href="/auth/google?mode=login">按這裡登入</a>。</p>
</div>
"""

NEED_LOGIN_HTML = """
<div class="card" style="padding:20px;margin:18px 0">
  <h2>使用 Google 登入台股 BOT</h2>
  <p>使用 Google 帳號註冊或登入，不需要另外設定 LINE Login。</p>
  <a class="btn" href="/auth/google?mode=login" style="display:block;text-align:center;text-decoration:none;padding:13px;border-radius:12px;background:#315E9B;color:#fff;font-weight:800;margin:10px 0">使用 Google 登入／註冊</a>
  <p class="sell-hint" style="margin-top:12px">如果你原本已經有台股 BOT 帳號，請先使用原本的登入網址進入，再到設定綁定 Google，才能保留原本的持股、自選股與設定。系統不會只因 Email 相同就自動合併帳號。</p>
</div>
"""

WEB_OFFLINE_HTML = """<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#F4F7FA" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#11161D" media="(prefers-color-scheme: dark)">
<title>目前離線｜台股 BOT</title>
<style>
:root{color-scheme:light dark;--bg:#F4F7FA;--card:#fff;--ink:#172B40;--soft:#5B6F84;--line:#DCE4EC;--brand:#315E9B}
@media(prefers-color-scheme:dark){:root{--bg:#11161D;--card:#18202A;--ink:#E7EDF4;--soft:#9AAABB;--line:#2A3542;--brand:#6F9BD6}}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC",sans-serif}
main{min-height:100%;display:flex;align-items:center;justify-content:center;padding:calc(env(safe-area-inset-top,0px) + 24px) 22px calc(env(safe-area-inset-bottom,0px) + 24px)}
.card{width:100%;max-width:360px;background:var(--card);border:1px solid var(--line);border-radius:20px;padding:28px 22px;text-align:center}
img{width:64px;height:64px;border-radius:15px}h1{font-size:21px;margin:16px 0 8px}p{margin:0 0 20px;color:var(--soft);line-height:1.7;font-size:14px}
button{appearance:none;border:0;border-radius:12px;background:var(--brand);color:#fff;font-size:16px;font-weight:700;padding:12px 26px;min-width:160px}
small{display:block;margin-top:14px;color:var(--soft);font-size:12px}
</style></head><body><main><div class="card">
<img src="/static/app-icon-192.png?v=4" alt="">
<h1>目前沒有網路連線</h1>
<p>持股與行情需要連線才能顯示。<br>網路恢復後會自動重新載入。</p>
<button type="button" onclick="location.reload()">重新整理</button>
<small id="offline-status">等待網路恢復…</small>
</div></main>
<script>
window.addEventListener('online',function(){document.getElementById('offline-status').textContent='已恢復連線，正在重新載入…';location.reload();});
</script></body></html>"""

PUSH_SETTINGS_CARD_HTML = """<link rel="stylesheet" href="/static/push-settings.css?v=9">
<section class="push-card" id="push-settings-card" data-state="loading" data-always-open="1" aria-live="polite">
  <div class="push-hero">
    <div class="push-bell" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="26" height="26"><path d="M12 3a6 6 0 0 0-6 6v3.4L4.3 15.3A1 1 0 0 0 5.2 17h13.6a1 1 0 0 0 .9-1.7L18 12.4V9a6 6 0 0 0-6-6Zm0 19a2.5 2.5 0 0 0 2.4-2h-4.8A2.5 2.5 0 0 0 12 22Z" fill="currentColor"/></svg>
    </div>
    <div class="push-hero-text">
      <div class="push-title"><span data-push-title>手機通知</span><span class="push-badge" data-push-badge hidden>已開啟</span></div>
      <p class="push-sub" data-push-status>正在讀取通知設定…</p>
    </div>
    <button type="button" class="push-toggle" data-push-toggle hidden aria-expanded="false">設定</button>
  </div>

  <ul class="push-benefits" data-push-benefits hidden>
    <li><b>盤前簡報</b>每天開盤前整理好自選股與大盤</li>
    <li><b>持股關鍵價位</b>跌破支撐、成本或站上壓力才通知</li>
    <li><b>不用 LINE</b>像一般 App 一樣直接跳出來</li>
  </ul>
  <button type="button" class="push-primary" data-push-enable hidden>開啟手機通知</button>

  <ol class="push-steps" data-push-install hidden>
    <li>用 Safari 打開這個網站，按下方的「分享」按鈕</li>
    <li>選「加入主畫面」，再從主畫面打開台股 BOT</li>
    <li>回到這頁按「開啟手機通知」（需要 iOS 16.4 以上）</li>
  </ol>

  <div class="push-settings" data-push-extra hidden>
    <p class="push-rule">開了 App 通知，下面的提醒都改走 App，不占 LINE 每月額度；沒開才走 LINE。每一列下方標的是「現在會送到哪裡」。</p>
    <div class="push-group-title">每天</div>
    <label class="push-row"><span><b>每日盤前簡報與新聞</b><small>交易日早上一則</small><em class="push-ch" data-push-chip="daily"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="daily"><i class="push-switch" aria-hidden="true"></i></label>
    <label class="push-row"><span><b>持股關鍵價位</b><small>跌破支撐、月線、成本，或站上壓力才通知</small><em class="push-ch" data-push-chip="anomaly"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="anomaly"><i class="push-switch" aria-hidden="true"></i></label>
    <label class="push-row"><span><b>波段・每週換</b><small>大盤轉強或轉弱、要買、加碼、賣時，收盤後通知</small><em class="push-ch" data-push-chip="swing"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="swing"><i class="push-switch" aria-hidden="true"></i></label>
    <label class="push-row"><span><b>波段・每月換</b><small>一個月一次：選股當晚，隔天 8:30 開盤前再提醒</small><em class="push-ch" data-push-chip="monthly"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="monthly"><i class="push-switch" aria-hidden="true"></i></label>
    <label class="push-row"><span><b>持股加減碼</b><small>大盤出現賣出或買回訊號時，收盤後通知你要賣或買多少</small><em class="push-ch" data-push-chip="trim"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="trim"><i class="push-switch" aria-hidden="true"></i></label>
    <div class="push-row push-fixed"><span><b>排行榜結算</b><small>有參加排行榜時，月榜、賽季結算各一則</small><em class="push-ch" data-push-chip="leaderboard"></em></span></div>
    <label class="push-row" data-push-taiex-row hidden><span><b>大盤加減碼提醒</b><small>管理員已開通你的權限</small><em class="push-ch" data-push-chip="taiex"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="taiex"><i class="push-switch" aria-hidden="true"></i></label>
    <div class="push-group-title">持股事件</div>
    <label class="push-row"><span><b>快除權息</b><small>前一天晚上提醒，寫出大約領多少</small><em class="push-ch" data-push-chip="evExdiv"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="evExdiv"><i class="push-switch" aria-hidden="true"></i></label>
    <label class="push-row"><span><b>重大訊息</b><small>增減資、併購、換董事長、買庫藏股等大事才通知</small><em class="push-ch" data-push-chip="evMaterial"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="evMaterial"><i class="push-switch" aria-hidden="true"></i></label>
    <label class="push-row"><span><b>法說會</b><small>開會前一天晚上提醒</small><em class="push-ch" data-push-chip="evConference"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="evConference"><i class="push-switch" aria-hidden="true"></i></label>
    <label class="push-row"><span><b>董監申報賣股</b><small>要在市場上賣才通知，贈與、信託不算</small><em class="push-ch" data-push-chip="evInsider"></em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="evInsider"><i class="push-switch" aria-hidden="true"></i></label>
    <div class="push-row push-fixed"><span><b>配股／分割自動調股數</b><small>股數有變動一定通知，不能關</small><em class="push-ch" data-push-chip="exright"></em></span></div>
    <div class="push-group-title">不打擾</div>
    <label class="push-row"><span><b>靜音時段</b><small data-push-quiet-text>23:00–07:00 不打擾</small><em class="push-ch is-both">LINE 和 App 都不發</em></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="quiet"><i class="push-switch" aria-hidden="true"></i></label>
    <div class="push-hours"><label>從 <select data-push-hour="quietStart" aria-label="靜音開始"><option value="0">00:00</option><option value="1">01:00</option><option value="2">02:00</option><option value="3">03:00</option><option value="4">04:00</option><option value="5">05:00</option><option value="6">06:00</option><option value="7">07:00</option><option value="8">08:00</option><option value="9">09:00</option><option value="10">10:00</option><option value="11">11:00</option><option value="12">12:00</option><option value="13">13:00</option><option value="14">14:00</option><option value="15">15:00</option><option value="16">16:00</option><option value="17">17:00</option><option value="18">18:00</option><option value="19">19:00</option><option value="20">20:00</option><option value="21">21:00</option><option value="22">22:00</option><option value="23">23:00</option></select></label><label>到 <select data-push-hour="quietEnd" aria-label="靜音結束"><option value="0">00:00</option><option value="1">01:00</option><option value="2">02:00</option><option value="3">03:00</option><option value="4">04:00</option><option value="5">05:00</option><option value="6">06:00</option><option value="7">07:00</option><option value="8">08:00</option><option value="9">09:00</option><option value="10">10:00</option><option value="11">11:00</option><option value="12">12:00</option><option value="13">13:00</option><option value="14">14:00</option><option value="15">15:00</option><option value="16">16:00</option><option value="17">17:00</option><option value="18">18:00</option><option value="19">19:00</option><option value="20">20:00</option><option value="21">21:00</option><option value="22">22:00</option><option value="23">23:00</option></select></label></div>
    <label class="push-row" data-push-line-row hidden><span><b>管理員：LINE 也同時發送</b><small>關掉可省 LINE 每月額度</small></span>
      <input type="checkbox" class="push-switch-input" data-push-pref="lineToo"><i class="push-switch" aria-hidden="true"></i></label>
    <div class="push-foot">
      <button type="button" class="push-secondary" data-push-test>送一則 App 測試通知</button>
      <button type="button" class="push-secondary" data-push-resend>重送上一則支撐壓力通知</button>
      <button type="button" class="push-link" data-push-disable>關閉這台裝置的通知</button>
    </div>
  </div>
</section>
<script src="/static/push-settings.js?v=15" defer></script>
"""
