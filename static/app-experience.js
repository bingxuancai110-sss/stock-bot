/* Viewport chrome and navigation feedback only. No fetching or account state. */
(function(){
  'use strict';
  if(window.StockBotExperience)return;
  var nav,inner,cursor,pendingPath=null,navFrame=0,scrollFrame=0;
  var arrived=new WeakSet(),homeStatusObserver=null,homeStatusRoot=null;
  var navigationMotion=null,cursorTimer=0;
  var handoffKey='stockbot-app-navigation';
  var motion=matchMedia('(prefers-reduced-motion: reduce)');
  var phone=matchMedia('(max-width:760px)'), lastScrollY=null, turnY=0, direction=0;
  function syncNav(){
    navFrame=0;nav=document.querySelector('.app-bottom-nav');inner=nav&&nav.querySelector('.bottom-inner:not([hidden])');
    if(!inner)return;
    if(!cursor||cursor.parentNode!==inner){cursor?.remove();cursor=document.createElement('span');cursor.className='app-nav-cursor';cursor.setAttribute('aria-hidden','true');inner.appendChild(cursor);}
    inner.querySelectorAll('a').forEach(function(link){
      var match=!!pendingPath&&pendingPath!=='/web/active-etf'&&!nav.hasAttribute('aria-busy')&&new URL(link.href,location.href).pathname===pendingPath;
      link.classList.toggle('experience-nav-target',match);
    });
    var active=inner.querySelector('a.on');
    var preview=inner.querySelector('a.experience-nav-target:not(.on)');
    nav.classList.toggle('experience-nav-preview',Boolean(preview&&active));
    var target=preview||active;
    if(!target){cursor.hidden=true;return;}
    // Measure before the floating bar's scroll scale is applied.
    cursor.hidden=false;
    cursor.style.width=target.offsetWidth+'px';
    cursor.style.height=target.offsetHeight+'px';
    var nextPosition='translate3d('+target.offsetLeft+'px, '+target.offsetTop+'px, 0px)';
    if(cursor.style.transform&&cursor.style.transform!==nextPosition&&nav.classList.contains('experience-nav-ready')&&!motion.matches){
      var movingNav=nav;
      movingNav.classList.add('experience-nav-moving');
      clearTimeout(cursorTimer);
      cursorTimer=setTimeout(function(){movingNav.classList.remove('experience-nav-moving');},215);
    }
    cursor.style.transform=nextPosition;
    requestAnimationFrame(function(){if(nav&&nav.isConnected)nav.classList.add('experience-nav-ready');});
  }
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
    var x=direction==='forward'?18:direction==='backward'?-18:0;
    var y=x?0:6;
    var animation=content.animate([
      {opacity:.74,transform:'translate3d('+x+'px,'+y+'px,0)'},
      {opacity:1,transform:'translate3d(0,0,0)'}
    ],{duration:220,easing:'cubic-bezier(.22,.74,.26,1)'});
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
    var comparison=home.querySelector('.hv2-cmp'),box=comparison&&comparison.closest('.hv2-sec');if(!box)return;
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
    var heading=home.querySelector('.home-impact-section .hv2-h');if(heading)heading.textContent='今日組合貢獻';
    function update(){
      var title=body.querySelector('[data-home-live-title]'),quality=body.querySelector('[data-home-quote-quality]');
      var pending=!!quality&&/尚待確認|同步中|無法|暫缺|等待|未完成/.test(quality.textContent);
      var text=pending?'持股行情待確認':(title&&title.textContent.trim())||'行情狀態';
      if(label.textContent!==text)label.textContent=text;
      details.classList.toggle('is-pending',pending);
      var source=(quality&&quality.textContent)||body.textContent,time=source.match(/(?:T|\s)(\d{2}:\d{2})(?::\d{2})?/);
      var clock=time?time[1]+' 更新':'更新詳情';if(stamp.textContent!==clock)stamp.textContent=clock;
    }
    update();homeStatusObserver=new MutationObserver(update);homeStatusObserver.observe(body,{subtree:true,childList:true,characterData:true});
  }
  function releaseHomeStatus(){if(homeStatusObserver)homeStatusObserver.disconnect();homeStatusObserver=null;homeStatusRoot=null;}
  function arrive(){
    scheduleNav();scroll();var scope=document.getElementById('app-page-content');if(!scope)return;
    prepareHomeStatus(scope);if(motion.matches||document.hidden||document.body.classList.contains('app-route-pending'))return;
    var first=scope.querySelector('.us-hero,.rank-situation,.market-quote-hero');
    if(first&&first.animate&&!arrived.has(first)){arrived.add(first);first.animate([{opacity:.75},{opacity:1}],{duration:180,easing:'ease-out'});}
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
