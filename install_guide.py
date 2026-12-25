"""加入主畫面教學頁（/web/install）。

每一步配一張「畫出來的小手機」：不用真人截圖（舊版分享面板截到聯絡人頭像），
也不會因為網址或系統改版而過期。要點的位置用藍圈和點擊動畫標出來。
會依裝置自動顯示 iPhone 或 Android 那一套；在 LINE 內建瀏覽器裡會先提醒換瀏覽器。
"""

ICON = "/static/apple-touch-icon-180.png?v=3"


def _svg(d):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{d}"/></svg>'


SHARE = "M12 3v12M8 7l4-4 4 4M6 11H5v10h14V11h-1"
PLUS_SQ = "M4 4h16v16H4zM12 8v8M8 12h8"
BOOK = "M5 4h14v16l-7-4-7 4z"
COPY = "M8 8h12v12H8zM4 16V4h12"
DL = "M12 4v11M7 10l5 5 5-5M5 20h14"
STAR = "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"
PHONE = "M7 2h10v20H7zM11 18h2"


def _page():
    return '<div class="pg"><i class="hero"></i><i class="w8"></i><i class="w6"></i><i></i><i class="w8"></i></div>'


def _ios_phones():
    p1 = (f'<div class="ig-ph">{_page()}'
          '<div class="sf"><span>stock-bot · 台股 BOT</span><b class="dots hot">⋯</b></div>'
          '<i class="tap" style="right:4px;bottom:11px"></i></div>')
    p2 = (f'<div class="ig-ph">{_page()}'
          '<div class="menu">'
          f'<div class="row hot">{_svg(SHARE)}分享</div>'
          f'<div class="row">{_svg(BOOK)}加入書籤</div>'
          f'<div class="row">{_svg(COPY)}拷貝</div></div>'
          '<i class="tap" style="right:18px;bottom:98px"></i>'
          '<div class="sf"><span>stock-bot · 台股 BOT</span><b class="dots">⋯</b></div></div>')
    p3 = (f'<div class="ig-ph">{_page()}'
          f'<div class="sheet"><div class="ttl"><img src="{ICON}" alt="" style="width:14px;height:14px;border-radius:4px">台股 BOT</div>'
          '<div class="grp">'
          f'<div class="row">{_svg(COPY)}拷貝</div>'
          f'<div class="row">{_svg(BOOK)}加入書籤</div>'
          f'<div class="row hot">{_svg(PLUS_SQ)}加入主畫面</div>'
          f'<div class="row">{_svg(STAR)}加入喜好項目</div></div></div>'
          '<i class="tap" style="right:14px;top:110px"></i></div>')
    p4 = ('<div class="ig-ph"><div class="dlg">'
          '<div class="bar"><em>取消</em>加入主畫面<span class="add hot">加入</span></div>'
          f'<div class="box"><img src="{ICON}" alt=""><div><b>台股 BOT</b><small>stock-bot-sg.onrender.com</small></div></div>'
          '<div class="tg">打開為網頁 App<i></i></div></div>'
          '<i class="tap" style="right:6px;top:6px"></i></div>')
    return p1, p2, p3, p4


def _android_phones():
    bar = '<div class="ch"><span>stock-bot-sg.onrender.com</span><b class="kebab{hot}">⋮</b></div>'
    p1 = (f'<div class="ig-ph">{bar.format(hot=" hot")}{_page()}'
          '<i class="tap" style="right:3px;top:3px"></i></div>')
    p2 = (f'<div class="ig-ph">{bar.format(hot="")}{_page()}'
          '<div class="menu top">'
          f'<div class="row">{_svg(STAR)}書籤</div>'
          f'<div class="row">{_svg(DL)}下載內容</div>'
          f'<div class="row hot">{_svg(PHONE)}加到主畫面</div>'
          f'<div class="row">{_svg(SHARE)}分享…</div></div>'
          '<i class="tap" style="right:12px;top:76px"></i></div>')
    p3 = (f'<div class="ig-ph">{bar.format(hot="")}{_page()}'
          '<div class="adlg"><b>加到主畫面</b>'
          f'<div class="app"><img src="{ICON}" alt=""><span>台股 BOT</span></div>'
          '<div class="btns"><span>取消</span><span class="hot">安裝</span></div></div>'
          '<i class="tap" style="right:14px;top:104px"></i></div>')
    return p1, p2, p3


def _home_phone():
    icons = "".join("<i></i>" for _ in range(6))
    return (f'<div class="ig-ph home"><div class="grid">{icons}'
            f'<span class="me"><img src="{ICON}" alt=""></span><i></i><i></i><i></i><i></i></div>'
            '<div class="lbl">點「台股 BOT」就能打開</div></div>')


def _step(n, title, text, phone, last=False):
    return (f'<li class="ig-step{" is-last" if last else ""}"><div><span class="ig-num">{n}</span>'
            f'<div class="ig-h" role="heading" aria-level="2">{title}</div><p>{text}</p></div>{phone}</li>')


def render():
    i1, i2, i3, i4 = _ios_phones()
    a1, a2, a3 = _android_phones()
    home = _home_phone()
    ios = "".join([
        _step(1, "點網址列旁的「⋯」",
              '用 <b class="k">Safari</b> 打開台股 BOT，點畫面下方網址列右邊的「⋯」。'
              '<small>iOS 18 以前的 iPhone：直接點下方中間的分享按鈕，跳到第 3 步。</small>', i1),
        _step(2, "點「分享」", '跳出的選單裡點「分享」。', i2),
        _step(3, "點「加入主畫面」",
              '在分享面板裡找到「加入主畫面」。<small>沒看到的話往下滑，或點「更多」。</small>', i3),
        _step(4, "按右上角「加入」",
              '「打開為網頁 App」保持開著，再按右上角的「加入」。', i4),
        _step(5, "完成！", '主畫面會多一個台股 BOT 圖示，之後點它就像 App 一樣全螢幕打開，不會有網址列。', home, True),
    ])
    android = "".join([
        _step(1, "點右上角「⋮」", '用 <b class="k">Chrome</b> 打開台股 BOT，點右上角的三個點。', a1),
        _step(2, "點「加到主畫面」",
              '選單裡點「加到主畫面」。<small>有些手機寫「安裝應用程式」，點它也一樣。</small>', a2),
        _step(3, "按「安裝」", '確認名稱是台股 BOT，按「安裝」（或「新增」）。', a3),
        _step(4, "完成！", '主畫面會多一個台股 BOT 圖示，之後點它就像 App 一樣打開。', home, True),
    ])
    return f"""<link rel="stylesheet" href="/static/install-guide.css?v=ig-2">
<div class="ig" data-os="ios" id="ig">
  <header class="ig-hero">
    <img class="ig-hero-icon" src="{ICON}" alt="台股 BOT 圖示">
    <div><h1>把台股 BOT 放上手機主畫面</h1><p>不用下載 App，30 秒就好。之後點圖示直接打開，像 App 一樣。</p></div>
  </header>
  <div class="ig-done" role="status">{_svg("M5 12.5l4.2 4.2L19 7")}你現在就是從主畫面打開的，已經完成了！</div>
  <div class="ig-ok" role="status">{_svg("M5 12.5l4.2 4.2L19 7")}已確認：台股 BOT 已經在你的主畫面上。</div>
  <p class="ig-confirm">加好之後，<b>從主畫面的圖示打開一次</b>（要登入就用同一個帳號），系統才會確認完成。</p>
  <div class="ig-line" role="alert"><b>你現在在 LINE 裡面</b>
    <p>LINE 裡面沒辦法加入主畫面。請點右上角的「⋯」或分享鍵，選「用預設瀏覽器開啟」（iPhone 是 Safari、Android 是 Chrome），再照下面的步驟做。</p>
    <button type="button" data-ig-copy>複製網址</button></div>
  <div class="ig-seg" role="group" aria-label="選擇手機">
    <button type="button" data-ig-os="ios" aria-pressed="true">iPhone</button>
    <button type="button" data-ig-os="android" aria-pressed="false">Android</button>
  </div>
  <p class="ig-detect" data-ig-detect></p>
  <ol class="ig-steps ig-os" data-os="ios">{ios}</ol>
  <ol class="ig-steps ig-os" data-os="android">{android}</ol>
  <div class="ig-help"><b>找不到按鈕？</b><ul>
    <li>先確定是用 Safari（iPhone）或 Chrome（Android）打開，不是 LINE 或其他 App 裡面。</li>
    <li>iPhone 的分享面板很長，「加入主畫面」通常要往下滑才看得到。</li>
    <li>三星等 Android 手機的內建瀏覽器，請點選單裡的「新增頁面至」→「主畫面」。</li>
  </ul></div>
</div>
<script>
(function(){{
  var root=document.getElementById('ig'); if(!root)return;
  var ua=navigator.userAgent||'';
  var isIOS=/iPhone|iPad|iPod/.test(ua)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  var isAndroid=/Android/i.test(ua);
  var standalone=(window.matchMedia&&matchMedia('(display-mode: standalone)').matches)||navigator.standalone===true;
  if(standalone)root.classList.add('is-standalone');
  if(/\\bLine\\//i.test(ua))root.classList.add('is-line');
  function pick(os,auto){{
    root.setAttribute('data-os',os);
    root.querySelectorAll('[data-ig-os]').forEach(function(b){{b.setAttribute('aria-pressed',String(b.getAttribute('data-ig-os')===os));}});
    var d=root.querySelector('[data-ig-detect]');
    if(d)d.textContent=auto?('看起來你用的是 '+(os==='ios'?'iPhone':'Android')+'，已幫你切好'):'';
  }}
  pick(isAndroid?'android':'ios',isIOS||isAndroid);
  root.addEventListener('click',function(e){{
    var b=e.target.closest&&e.target.closest('[data-ig-os]');
    if(b){{pick(b.getAttribute('data-ig-os'),false);return;}}
    var c=e.target.closest&&e.target.closest('[data-ig-copy]');
    if(c){{
      var url=location.origin+'/web/install';
      var ok=function(){{c.textContent='已複製，貼到 Safari／Chrome 打開';}};
      if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(url).then(ok,function(){{prompt('複製這個網址',url);}});
      else prompt('複製這個網址',url);
    }}
  }});
}})();
</script>"""
