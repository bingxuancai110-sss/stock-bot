/* Viewport chrome and navigation feedback only. No fetching or account state. */
(function(){
  'use strict';
  if(window.StockBotExperience)return;
  var nav,inner,cursor,pendingPath=null,navFrame=0,scrollFrame=0;
  var arrived=new WeakSet(),homeStatusObserver=null,homeStatusRoot=null;
  var navigationMotion=null,cursorTimer=0,cursorMotion=null,slide=null,passing=false,quietUntil=0;
  var handoffKey='stockbot-app-navigation';
  var motion=matchMedia('(prefers-reduced-motion: reduce)');
  var phone=matchMedia('(max-width:760px)'), lastScrollY=null, turnY=0, direction=0;
  function syncNav(){
    navFrame=0;nav=document.querySelector('.app-bottom-nav');inner=nav&&nav.querySelector('.bottom-inner:not([hidden])');guardNav();
    if(!inner)return;
    if(!cursor||cursor.parentNode!==inner){cursor?.remove();cursor=document.createElement('span');cursor.className='app-nav-cursor';cursor.setAttribute('aria-hidden','true');inner.appendChild(cursor);}
    inner.querySelectorAll('a').forEach(function(link){
      var match=!!pendingPath&&!nav.hasAttribute('aria-busy')&&new URL(link.href,location.href).pathname===pendingPath;
      link.classList.toggle('experience-nav-target',match);
    });
    var active=inner.querySelector('a.on');
    var preview=inner.querySelector('a.experience-nav-target:not(.on)');
    nav.classList.toggle('experience-nav-preview',Boolean(preview&&active));
    var target=preview||active;
    if(!target){cursor.hidden=true;return;}
    if(slide&&slide.moved)return;   // 手指正拿著底塊
    // Measure before the floating bar's scroll scale is applied.
    cursor.hidden=false;
    cursor.style.width=target.offsetWidth+'px';
    cursor.style.height=target.offsetHeight+'px';
    var nextPosition='translate3d('+target.offsetLeft+'px, '+target.offsetTop+'px, 0px)';
    if(cursor.style.transform&&cursor.style.transform!==nextPosition&&nav.classList.contains('experience-nav-ready')&&!motion.matches){
      var movingNav=nav;
      movingNav.classList.add('experience-nav-moving');
      clearTimeout(cursorTimer);
      cursorTimer=setTimeout(function(){movingNav.classList.remove('experience-nav-moving');},420);
      glide(target);
    }
    cursor.style.transform=nextPosition;
    requestAnimationFrame(function(){if(nav&&nav.isConnected)nav.classList.add('experience-nav-ready');});
  }
  // 底塊像水滴一樣拉長滑過去。只動 transform，換頁內容正在塞進來時也不會卡。
  function glide(target){
    if(!cursor.animate)return;
    var here=new DOMMatrixReadOnly(getComputedStyle(cursor).transform),x=target.offsetLeft,y=target.offsetTop,cell=target.offsetWidth||1;
    var far=Math.abs(x-here.m41)/cell,goal='translate3d('+x+'px,'+y+'px,0) ';
    if(far<.02&&Math.abs(here.a-1)<.02)return;
    cursorMotion?.cancel();
    cursorMotion=cursor.animate(far<.6?[
      {transform:'translate3d('+here.m41+'px,'+y+'px,0) scale('+here.a+','+here.d+')'},{transform:goal+'scale(1)'}
    ]:[
      {transform:'translate3d('+here.m41+'px,'+y+'px,0) scale('+here.a+','+here.d+')',easing:'cubic-bezier(.4,0,.8,.7)'},
      {transform:'translate3d('+(here.m41+(x-here.m41)*.55)+'px,'+y+'px,0) scale('+Math.min(2,1.25+far*.25)+',.84)',offset:.35,easing:'cubic-bezier(.2,.5,.3,1)'},
      {transform:goal+'scale(.95,1.06)',offset:.78},
      {transform:goal+'scale(1)'}
    ],{duration:far<.6?200:420,easing:far<.6?'cubic-bezier(.22,.8,.26,1)':'linear'});
  }
  /* 按住選單左右滑：底塊跟著手指，放開就去那一頁。 */
  function slideCell(){
    var links=Array.from(inner.querySelectorAll('a'));
    var middle=slide.x+slide.width/2,best=links[0];
    links.forEach(function(link){if(Math.abs(link.offsetLeft+link.offsetWidth/2-middle)<Math.abs(best.offsetLeft+best.offsetWidth/2-middle))best=link;});
    return best;
  }
  function slideStart(event){
    var link=event.target.closest?.('.app-bottom-nav .bottom-inner > a');
    if(!link||!cursor||cursor.hidden||slide||!event.isPrimary||event.button>0||!phone.matches||!inner.contains(link))return;
    slide={id:event.pointerId,from:event.clientX,moved:false,width:link.offsetWidth};
  }
  function slideMove(event){
    if(!slide||event.pointerId!==slide.id)return;
    if(!slide.moved){
      if(Math.abs(event.clientX-slide.from)<10)return;
      slide.moved=true;cursorMotion?.cancel();nav.classList.add('is-sliding');
    }
    slide.x=Math.max(0,Math.min(inner.clientWidth-slide.width,event.clientX-inner.getBoundingClientRect().left-slide.width/2));
    cursor.style.transform='translate3d('+slide.x+'px,0px,0px)';
    var under=slideCell();
    if(under!==slide.under){if(slide.under)window.StockBotHaptics?.tick?.();slide.under?.classList.remove('is-under');under.classList.add('is-under');slide.under=under;}
  }
  function slideEnd(event){
    if(!slide||event.pointerId!==slide.id)return;
    var done=slide;slide=null;
    if(!done.moved)return;
    quietUntil=performance.now()+350;
    nav.classList.remove('is-sliding');done.under?.classList.remove('is-under');
    if(event.type==='pointerup'&&done.under?.isConnected&&!done.under.matches('.on')){passing=true;try{done.under.click();}finally{passing=false;}}
    syncNav();
  }
  // 滑動放手後，瀏覽器可能再補一次點擊；那一下不算。
  window.addEventListener('click',function(event){
    if(passing||performance.now()>quietUntil||!event.target.closest?.('.app-bottom-nav'))return;
    event.preventDefault();event.stopImmediatePropagation();
  },true);
  // 選單上往上下滑是在捲頁面 (touch-action: pan-y)；橫著滑就別讓頁面跟著動。
  function guardNav(){
    if(!nav||nav.dataset.touchReady)return;
    nav.dataset.touchReady='1';
    var from=null;
    nav.addEventListener('touchstart',function(event){var t=event.touches[0];from=event.touches.length===1?{x:t.clientX,y:t.clientY,side:null}:null;},{passive:true});
    nav.addEventListener('touchmove',function(event){
      if(!from)return;
      var t=event.touches[0],dx=Math.abs(t.clientX-from.x),dy=Math.abs(t.clientY-from.y);
      if(from.side===null&&(dx||dy))from.side=dx>=dy;
      if(from.side&&event.cancelable)event.preventDefault();
    },{passive:false});
  }
  document.addEventListener('pointerdown',slideStart,{passive:true});
  document.addEventListener('pointermove',slideMove,{passive:true});
  document.addEventListener('pointerup',slideEnd,{passive:true});
  document.addEventListener('pointercancel',slideEnd,{passive:true});
  document.addEventListener('dragstart',function(event){if(event.target.closest?.('.app-bottom-nav'))event.preventDefault();});
  function scheduleNav(){if(!navFrame)navFrame=requestAnimationFrame(syncNav);}
  function stopNavigationMotion(){
    navigationMotion?.cancel();
    navigationMotion=null;
  }
  function previewNavigation(path){
    stopNavigationMotion();
    pendingPath=path;
    syncNav();
  }
  function finishNavigation(content,direction){
    pendingPath=null;
    scheduleNav();
    stopNavigationMotion();
    if(!content?.isConnected||!content.animate||motion.matches||document.hidden)return;
    // 左右換分頁時，內容由 motion-depth.js 一塊一塊順著方向滑進來，這裡只淡入。
    var y=direction?0:6;
    var animation=content.animate([
      {opacity:.74,transform:'translate3d(0,'+y+'px,0)'},
      {opacity:1,transform:'translate3d(0,0,0)'}
    ],{duration:200,easing:'cubic-bezier(.22,.8,.26,1)'});
    animation.id='stockbot-navigation-arrival';
    navigationMotion=animation;
    var clear=function(){if(navigationMotion===animation)navigationMotion=null;};
    animation.finished.then(clear,clear);
  }
  function handoffNavigation(path,direction){
    try{sessionStorage.setItem(handoffKey,JSON.stringify({path:path,direction:direction,at:Date.now()}));}catch(ignore){}
  }
  function resumeNavigation(){
    try{
      var handoff=JSON.parse(sessionStorage.getItem(handoffKey)||'null');
      sessionStorage.removeItem(handoffKey);
      if(handoff&&handoff.path===location.pathname&&Date.now()-handoff.at<60000){
        finishNavigation(document.getElementById('app-page-content'),handoff.direction);
      }
    }catch(ignore){}
  }
  function endRoute(){
    pendingPath=null;document.body.classList.remove('app-route-pending');
    resetChrome();scheduleNav();
  }
  function startRoute(e){
    var detail=e.detail||{};
    document.body.classList.add('app-route-pending');resetChrome();
    previewNavigation(detail.path||null);
  }
  function syncScroll(){
    scrollFrame=0;
    var maxY=Math.max(0,document.documentElement.scrollHeight-innerHeight);
    var y=Math.max(0,Math.min(maxY,window.scrollY||0)),on=y>28,below=maxY-y>3;
    if(document.body.classList.contains('app-is-scrolled')!==on)document.body.classList.toggle('app-is-scrolled',on);
    if(document.body.classList.contains('app-can-scroll-down')!==below)document.body.classList.toggle('app-can-scroll-down',below);
    if(!phone.matches||motion.matches||y<48||document.body.classList.contains('app-route-pending')){
      lastScrollY=y;turnY=y;direction=0;
      document.body.classList.remove('app-chrome-compact');
      return;
    }
    if(lastScrollY===null){lastScrollY=y;turnY=y;return;}
    var delta=y-lastScrollY;
    if(Math.abs(delta)<1)return;
    var nextDirection=Math.sign(delta);
    if(direction!==nextDirection){direction=nextDirection;turnY=lastScrollY;}
    lastScrollY=y;
    if(direction>0&&y>78&&y-turnY>=22)document.body.classList.add('app-chrome-compact');
    if(direction<0&&turnY-y>=12)document.body.classList.remove('app-chrome-compact');
  }
  function scroll(){if(!scrollFrame)scrollFrame=requestAnimationFrame(syncScroll);}
  function resetChrome(){
    lastScrollY=null;direction=0;document.body.classList.remove('app-chrome-compact');scroll();
  }
  function prepareHomeStatus(scope){
    var home=scope.querySelector('#hv2');if(!home||homeStatusRoot===home)return;
    var box=home.querySelector('[data-home-status]');if(!box)return;
    if(homeStatusObserver)homeStatusObserver.disconnect();
    var parts=Array.from(home.querySelectorAll('.hv2-src,.hv2-sync,[data-home-quote-quality],[data-home-quote-refresh]'));
    if(!parts.length)return;
    var details=box.querySelector('.home-market-details'),label,stamp,body;
    if(details){label=details.querySelector('.home-market-status');stamp=details.querySelector('.home-market-stamp');body=details.querySelector('.home-market-detail-body');}
    else{
      details=document.createElement('details');details.className='home-market-details';
      var summary=document.createElement('summary');label=document.createElement('span');stamp=document.createElement('span');body=document.createElement('div');
      label.className='home-market-status';stamp.className='home-market-stamp';body.className='home-market-detail-body';
      summary.append(label,stamp);details.append(summary,body);box.appendChild(details);
    }
    parts.forEach(function(node){if(!body.contains(node))body.appendChild(node);});homeStatusRoot=home;
    var heading=home.querySelector('.home-impact-section .hv2-h');if(heading)heading.textContent=heading.dataset.title||'今日組合貢獻';
    function update(){
      var title=body.querySelector('[data-home-live-title]'),quality=body.querySelector('[data-home-quote-quality]');
      var pending=!!quality&&/尚待確認|同步中|無法|暫缺|等待|未完成/.test(quality.textContent);
      var text=pending?'持股行情待確認':(title&&title.textContent.trim())||'行情狀態';
      if(label.textContent!==text)label.textContent=text;
      details.classList.toggle('is-pending',pending);
      var source=(quality&&quality.textContent)||body.textContent,time=source.match(/(?:T|\s)(\d{2}:\d{2})(?::\d{2})?/);
      var closed=/休市/.test(text);
      var clock=closed?'詳情':time?time[1]+' 更新':'更新詳情';if(stamp.textContent!==clock)stamp.textContent=clock;
    }
    update();homeStatusObserver=new MutationObserver(update);homeStatusObserver.observe(body,{subtree:true,childList:true,characterData:true});
  }
  function releaseHomeStatus(){if(homeStatusObserver)homeStatusObserver.disconnect();homeStatusObserver=null;homeStatusRoot=null;}
  function arrive(){
    scheduleNav();scroll();var scope=document.getElementById('app-page-content');if(!scope)return;
    prepareHomeStatus(scope);if(motion.matches||document.hidden||document.body.classList.contains('app-route-pending'))return;
    var first=scope.querySelector('.us-hero,.rank-situation,.market-quote-hero');
    if(first&&first.animate&&!arrived.has(first)){arrived.add(first);first.animate([{opacity:.75},{opacity:1}],{duration:200,easing:'cubic-bezier(.22,.8,.26,1)'});}
  }
  document.addEventListener('stockbot:pageleaving',releaseHomeStatus);
  document.addEventListener('stockbot:routepending',startRoute);
  document.addEventListener('stockbot:routecomplete',endRoute);
  document.addEventListener('stockbot:pagecontentready',arrive);
  document.addEventListener('stockbot:page-ready',arrive);
  window.addEventListener('scroll',scroll,{passive:true});window.addEventListener('resize',function(){scheduleNav();scroll();},{passive:true});
  if(phone.addEventListener)phone.addEventListener('change',resetChrome);
  if(motion.addEventListener)motion.addEventListener('change',function(){
    if(motion.matches)stopNavigationMotion();
    resetChrome();
  });
  window.addEventListener('pageshow',function(){endRoute();arrive();});
  window.addEventListener('pagehide',function(){
    stopNavigationMotion();releaseHomeStatus();endRoute();
    clearTimeout(cursorTimer);nav?.classList.remove('experience-nav-moving');
    cancelAnimationFrame(navFrame);cancelAnimationFrame(scrollFrame);navFrame=scrollFrame=0;
  });
  window.StockBotExperience={sync:scheduleNav,previewNavigation:previewNavigation,finishNavigation:finishNavigation,handoffNavigation:handoffNavigation};
  resumeNavigation();
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',arrive,{once:true});else arrive();
})();
/* Section navigation uses the current fragment only. */
(() => {
  if (window.stockBotSections || !window.HTMLDialogElement) return;
  window.stockBotSections = true;
  const mobile = matchMedia('(max-width:760px)');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const sheet = document.createElement('dialog');
  sheet.className = 'sb-sections';
  sheet.setAttribute('aria-labelledby','sb-sections-title');
  sheet.innerHTML = '<div class="sb-sheet-head"><strong id="sb-sections-title">本頁目錄</strong><span class="sb-sheet-count"></span><button type="button" aria-label="關閉目錄">×</button></div><div class="sb-sheet-list"></div>';
  document.body.append(sheet);
  const list = sheet.lastElementChild;
  const search = document.createElement('input');
  search.type = 'search';
  search.placeholder = '搜尋段落';
  search.setAttribute('aria-label','搜尋段落');
  search.className = 'sb-sheet-search';
  const empty = document.createElement('p');
  empty.textContent = '找不到符合的段落';
  empty.setAttribute('role','status');
  list.before(search,empty);
  search.oninput = () => {
    const key = search.value.trim().toLowerCase();
    let matches = 0;
    for (const row of list.children) {
      row.hidden = !!key && !row.textContent.toLowerCase().includes(key);
      if (!row.hidden) matches++;
    }
    empty.hidden = matches > 0;
    list.scrollTop = 0;
  };
  search.onkeydown = e => {
    if (e.key === 'Enter' && !e.isComposing) list.querySelector('button:not([hidden])')?.click();
  };
  let trigger, track, frame, timer, page, header, items = [];
  const resize = new ResizeObserver(queue);
  function queue() {
    if (!mobile.matches && !trigger?.isConnected) return;
    clearTimeout(timer);
    timer = setTimeout(refresh, 100);
  }
  function sections() {
    const result = [], seen = new Set();
    for (const el of page.querySelectorAll('h2,.section-head,.daily-section-title,.more-group-title,.hv2-sec[aria-label],.hv2-sum')) {
      if (el.closest('[hidden],[inert],[aria-hidden="true"],dialog,[role="dialog"],template,nav') ||
          !el.getClientRects().length || getComputedStyle(el).visibility === 'hidden') continue;
      if (el.matches('.section-head') && el.querySelector('h2')) continue;
      if (el.matches('h2') && el.closest('.hv2-sec[aria-label]')) continue;
      const closed = el.closest('details:not([open])');
      if (closed && closed.querySelector('summary') !== el) continue;
      let label = el.getAttribute('aria-label');
      if (!label) {
        const copy = el.cloneNode(true);
        copy.querySelectorAll('button,svg,small,select,input,[hidden],[aria-hidden="true"],.section-note').forEach(n => n.remove());
        label = copy.textContent.replace(/\s+/g,' ').trim();
      }
      if (!label || label.length > 32 || seen.has(label)) continue;
      seen.add(label);
      result.push({el,label});
    }
    return result;
  }
  function progress() {
    frame = 0;
    if (!track?.isConnected) return;
    const max = document.documentElement.scrollHeight - innerHeight;
    track.style.transform = 'scaleX('+Math.min(1,Math.max(0,scrollY / Math.max(1,max)))+')';
  }
  function refresh() {
    const title = header?.querySelector('h1');
    if (!page?.isConnected || !title || sheet.open) return;
    items = [];
    if (!mobile.matches) {
      if (trigger?.isConnected) trigger.remove();
      track?.remove();
      return;
    }
    if (!trigger?.isConnected) {

      trigger = document.createElement('button');
      trigger.type = 'button';
      trigger.className = 'sb-outline-trigger';
      trigger.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h10"/></svg><span class="sb-outline-label">目錄</span>';
      trigger.setAttribute('aria-label','目錄');
      trigger.setAttribute('aria-haspopup','dialog');
      trigger.setAttribute('aria-expanded','false');
      trigger.onclick = open;
      header.append(trigger);
    }
    if (!track?.isConnected) {
      track = document.createElement('span');
      track.className = 'sb-reading-track';
      track.setAttribute('aria-hidden','true');
      header.append(track);
    }
    progress();
  }
  function open() {
    refresh();
    if (!trigger?.isConnected || document.body.classList.contains('app-route-pending')) return;
    items = sections();
    const shortcuts = items.length < 2;
    if (shortcuts) {
      items = Array.from(document.querySelectorAll('.app-bottom-nav .bottom-inner:not([hidden]) a[data-app-nav]'))
        .filter(link => link.getClientRects().length && !link.matches('[aria-current="page"],.on,[data-etf-exit]'))
        .map(link => ({link,label:link.getAttribute('aria-label') || link.innerText.trim()}))
        .filter(item => item.label);
    }
    sheet.querySelector('strong').textContent = shortcuts ? '快速前往' : '本頁目錄';
    search.value = '';
    search.hidden = shortcuts || items.length < 6;
    empty.hidden = true;
    const top = header.getBoundingClientRect().bottom + 20;
    let current = -1;
    items.forEach(({el},i) => { if (el && el.getBoundingClientRect().top <= top) current = i; });
    if (!shortcuts && scrollY + innerHeight >= document.documentElement.scrollHeight - 2) current = items.length-1;
    list.replaceChildren();
    for (const [i,item] of [{label:'回到頂端'}, ...items].entries()) {
      const row = document.createElement('button');
      row.type = 'button';
      row.dataset.number = i ? String(i).padStart(2,'0') : '↑';
      row.textContent = item.label;
      if (i && i-1 === current) row.setAttribute('aria-current','location');
      row.onclick = () => {
        sheet.close();
        if (item.link) { item.link.click(); return; }
        if (item.el && !item.el.getClientRects().length) return;
        if (item.el && !reduced.matches && item.el.animate) {
          item.el.animate([{backgroundColor:'rgba(55,145,196,.22)'},{backgroundColor:'transparent'}],
            {delay:350,duration:950,easing:'cubic-bezier(.22,.8,.26,1)'});
        }
        const y = item.el ? item.el.getBoundingClientRect().top + scrollY - header.offsetHeight - 16 : 0;
        window.scrollTo({top:Math.max(0,y),behavior:reduced.matches?'instant':'smooth'});
      };
      list.append(row);
    }
    sheet.querySelector('.sb-sheet-count').textContent = shortcuts ? '' : current < 0
      ? items.length+' 個段落' : '第 '+(current+1)+' / '+items.length+' 段';
    sheet.showModal();
    trigger.setAttribute('aria-expanded','true');
    const active = list.querySelector('[aria-current]');
    list.scrollTop = active ? active.offsetTop - list.clientHeight/2 : 0;
  }
  function leave() {
    resize.disconnect();clearTimeout(timer);
    resetDrag();
    if (sheet.open) sheet.close();
    if (trigger?.isConnected) trigger.remove();
    track?.remove();page=null;
  }
  function attach() {
    leave();
    page = document.getElementById('app-page-content');
    header = document.querySelector('.app-header');
    if (!page || !header) return;
    resize.observe(page);
    refresh();
  }
  // Only the header captures drags. The list retains native vertical scrolling.
  const grip = sheet.firstElementChild;
  let drag = null, settling = null, closing = false;
  function resetDrag() {
    drag = null;
    closing = false;
    settling?.cancel();
    settling = null;
    sheet.style.removeProperty('transform');
    sheet.classList.remove('sb-dragging');
  }
  function settle(dismiss) {
    if (!sheet.open || closing) return;
    const start = getComputedStyle(sheet).transform;
    resetDrag();
    if (reduced.matches || !sheet.animate) {
      if (dismiss) sheet.close();
      return;
    }
    closing = dismiss;
    const anim = sheet.animate([
      {transform:start},
      {transform:dismiss?'translateY(105%)':'translateY(0)'}
    ], {duration:dismiss?200:280,easing:'cubic-bezier(.22,.8,.26,1)',fill:'forwards'});
    settling = anim;
    anim.onfinish = () => {
      if (settling !== anim) return;
      resetDrag();
      if (dismiss) sheet.close();
    };
  }
  grip.addEventListener('pointerdown', e => {
    if (!e.isPrimary || e.button !== 0 || closing || e.target.closest('button')) return;
    resetDrag();
    grip.setPointerCapture(e.pointerId);
    drag = {id:e.pointerId,y:e.clientY,time:e.timeStamp,height:sheet.offsetHeight};
  });
  grip.addEventListener('pointermove', e => {
    if (drag?.id !== e.pointerId) return;
    const dy = Math.max(0,e.clientY-drag.y);
    sheet.classList.add('sb-dragging');
    sheet.style.transform = 'translate3d(0,'+dy+'px,0)';
  });
  grip.addEventListener('pointerup', e => {
    if (drag?.id !== e.pointerId) return;
    const dy = e.clientY-drag.y;
    const speed = dy/Math.max(1,e.timeStamp-drag.time);
    settle(dy >= Math.min(108,drag.height*.28) || (dy > 36 && speed > .65));
  });
  grip.addEventListener('lostpointercapture', e => {
    if (drag?.id === e.pointerId) settle(false);
  });
  sheet.querySelector('button').onclick = () => settle(true);
  sheet.addEventListener('cancel', e => { e.preventDefault(); settle(true); });
  sheet.onclick = e => {
    if (e.target === sheet && e.clientY < sheet.getBoundingClientRect().top) settle(true);
  };
  sheet.onclose = () => {
    if (sheet.open) return;
    resetDrag();
    trigger?.setAttribute('aria-expanded','false');
    queue();
  };
  window.addEventListener('resize', () => {
    if (sheet.open && !mobile.matches) sheet.close();
  });
  document.addEventListener('stockbot:pageleaving',leave);
  for (const event of ['stockbot:pagecontentready','stockbot:page-ready','stockbot:noticesready']) document.addEventListener(event,attach);
  window.addEventListener('pageshow',attach);
  window.addEventListener('pagehide',leave);
  window.addEventListener('resize',queue,{passive:true});
  window.addEventListener('scroll',() => {if (track?.isConnected && !frame) frame=requestAnimationFrame(progress);},{passive:true});
  attach();
})();
