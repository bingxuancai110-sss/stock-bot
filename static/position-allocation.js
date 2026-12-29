(function(){
  'use strict';
  if(window.StockBotAllocation)return;
  // alloc-unroll.js 會在前面多放一張自己的 svg，所以要指名原本的圓環，不能拿第一張。
  function ringSvg(box){return box.querySelector('.position-allocation-visual svg');}
  function ensureAllocation(items,names){
    let box=document.querySelector('.position-allocation');
    if(!box){box=document.createElement('section');box.className='position-allocation';box.innerHTML='<div class="position-allocation-head"><h2>持股配置</h2><button type="button" data-allocation-reset>顯示全部</button></div><div class="position-allocation-body"><div class="position-allocation-visual"><svg viewBox="0 0 100 100" role="img" aria-label="富果行情持股市值權重"><circle cx="50" cy="50" r="31" fill="#fff"/></svg><div class="position-allocation-center"><b data-allocation-center-title>全部持股</b><strong data-allocation-center-weight data-home-sensitive>100%</strong><small data-allocation-center-value data-home-sensitive></small></div></div><div class="position-allocation-legend" data-no-haptic></div></div><div class="allocation-selection" aria-live="polite"><span>組合概覽</span><strong>點選圓環或股票名稱</strong><small></small></div>';const card=document.querySelector('[data-position-code]');card.parentNode.insertBefore(box,card);}
    const held=new Set(items.map(x=>x.code));box.querySelectorAll('[data-allocation-select],[data-allocation-code]').forEach(n=>{if(!held.has(n.dataset.allocationSelect||n.dataset.allocationCode))n.remove();});
    const colors=['#1C5A86','#5B8FD6','#2FA37A','#E0A33A','#8165B5','#3A8FA3','#CF6A36','#6E8498','#C25B8A','#8FA83A','#4B4F9C','#B08D6A'];
    items.forEach((item,index)=>{
      if(box.querySelector('[data-allocation-select="'+item.code+'"]'))return;
      const name=item.code==='cash'?'現金':names[item.code]||item.code;
      const color=item.code==='cash'?'#B9C5D0':colors[index%colors.length];
      const button=document.createElement('button'),dot=document.createElement('i'),label=document.createElement('span'),value=document.createElement('b');button.type='button';button.className='allocation-item';button.dataset.allocationSelect=item.code;button.dataset.allocationName=name;button.setAttribute('aria-pressed','false');value.setAttribute('data-home-sensitive','');dot.style.background=color;label.textContent=name;button.append(dot,label,value);box.querySelector('.position-allocation-legend').append(button);
      const circle=document.createElementNS('http://www.w3.org/2000/svg','circle');circle.classList.add('allocation-slice');circle.dataset.allocationCode=item.code;Object.entries({cx:50,cy:50,r:40,fill:'none',stroke:color,'stroke-width':14,transform:'rotate(-90 50 50)',tabindex:0,role:'button','aria-label':name}).forEach(([k,v])=>circle.setAttribute(k,v));const svg=ringSvg(box);svg.insertBefore(circle,svg.lastElementChild);
    });return box;
  }
  function money(value, digits){
    return Number(value).toLocaleString('zh-TW',{minimumFractionDigits:digits,maximumFractionDigits:digits});
  }
  function assetValue(value){
    return Number(value).toLocaleString('zh-TW',{maximumFractionDigits:2})+' 元';
  }
  function setPrivate(node,text){
    if(!node)return;
    node.dataset.homeOriginal=text;
    node.textContent=window.__stockbotHomePrivacyMasked===true?'******':text;
  }
  const reduceMotion=window.matchMedia('(prefers-reduced-motion: reduce)');
  const cashAnimations=new WeakMap();
  function arcState(slice){
    return {strokeDasharray:slice.getAttribute('stroke-dasharray'),
      strokeDashoffset:slice.getAttribute('stroke-dashoffset')};
  }
  function animateAllocation(box, previous, circumference){
    cashAnimations.get(box)?.forEach(animation=>animation.cancel());
    if(reduceMotion.matches)return;
    const animations=[];
    const svg=ringSvg(box);
    const slices=Array.from(svg.querySelectorAll('[data-allocation-code]'));
    const keyframes={duration:420,easing:'cubic-bezier(.22,.8,.26,1)'};
    for(const slice of slices){
      const next=arcState(slice);
      const old=previous.get(slice.dataset.allocationCode)?.arc||
        {strokeDasharray:'0 '+circumference,strokeDashoffset:next.strokeDashoffset};
      if(slice.animate&&(next.strokeDasharray!==old.strokeDasharray||next.strokeDashoffset!==old.strokeDashoffset)){
        animations.push(slice.animate([old,next],keyframes));
      }
    }
    const cash=slices.find(slice=>slice.dataset.allocationCode==='cash');
    const oldCash=previous.get('cash');
    if(cash?.animate){
      animations.push(cash.animate([{strokeWidth:14},{strokeWidth:20,offset:.48},{strokeWidth:14}],
        {duration:780,easing:'cubic-bezier(.22,.8,.26,1)'}));
    }else if(oldCash?.slice.animate){
      const ghost=oldCash.slice;
      ghost.removeAttribute('data-allocation-code');
      ghost.removeAttribute('tabindex');
      ghost.removeAttribute('role');
      ghost.setAttribute('aria-hidden','true');
      ghost.style.pointerEvents='none';
      svg.insertBefore(ghost,svg.lastElementChild);
      const fade=ghost.animate([oldCash.arc,{strokeDasharray:'0 '+circumference,opacity:0}],keyframes);
      fade.finished.then(()=>ghost.remove(),()=>ghost.remove());
      animations.push(fade);
    }
    cashAnimations.set(box,animations);
  }
  function redraw(stocks,names={},cashChanged=false){
    const existing=document.querySelector('.position-allocation');
    if(existing?.dataset.allocationCash==='')return;
    const items=stocks.filter(item=>Number(item.value)>0);
    const cash=Number(existing?.dataset.allocationCash||0);
    if(cash>0)items.push({code:'cash',value:cash});
    if(!existing&&!items.length)return;
    items.sort((a,b)=>b.value-a.value);
    const total=items.reduce((value,item)=>value+Number(item.value),0);
    const oldSlices=Array.from(existing?.querySelectorAll('svg [data-allocation-code]')||[]);
    const previous=cashChanged?new Map(oldSlices.map(slice=>[slice.dataset.allocationCode,{
      slice,arc:arcState(slice),
    }])):null;
    const weights=new Map(items.map(item=>[item.code,item]));
    const geometry=Array.from(new Set([...oldSlices.map(slice=>slice.dataset.allocationCode),...weights.keys()]))
      .filter(code=>weights.has(code));
    const box=ensureAllocation(items,names),svg=ringSvg(box);
    const legend=box.querySelector('.position-allocation-legend'),circumference=2*Math.PI*40;
    let offset=0;
    for(const code of geometry){
      const item=weights.get(code);
      const selector=CSS.escape(item.code);
      const button=legend.querySelector('[data-allocation-select="'+selector+'"]');
      const slice=svg.querySelector('[data-allocation-code="'+selector+'"]');
      const weight=Number(item.value)/total*100,arc=circumference*weight/100;
      button.dataset.allocationWeight=weight;
      button.dataset.allocationValue=item.value;
      setPrivate(button.querySelector('b'),money(weight,1)+'%');
      setPrivate(document.querySelector('[data-position-code="'+selector+'"] [data-position-weight-all]'),money(weight,1)+'%');
      slice.setAttribute('aria-label',button.dataset.allocationName+'，權重 '+money(weight,1)+'%');
      slice.setAttribute('stroke-dasharray',arc+' '+circumference);
      slice.setAttribute('stroke-dashoffset',-offset);
      svg.insertBefore(slice,svg.lastElementChild);
      offset+=arc;
    }
    for(const item of items) legend.append(legend.querySelector('[data-allocation-select="'+CSS.escape(item.code)+'"]'));
    if(previous)animateAllocation(box,previous,circumference);
    const selected=legend.querySelector('[aria-pressed=true]');
    const title=box.querySelector('[data-allocation-center-title]');
    if(title)title.textContent=selected?.dataset.allocationName||'總資產';
    setPrivate(box.querySelector('[data-allocation-center-weight]'),selected?money(selected.dataset.allocationWeight,1)+'%':'100.0%');
    setPrivate(box.querySelector('[data-allocation-center-value]'),assetValue(selected?selected.dataset.allocationValue:total));
    box.querySelectorAll('.position-allocation-chart,[data-allocation-reset]').forEach(el=>{el.hidden=!total;});
    const pending=box.querySelector('.position-allocation-pending');
    if(pending)pending.hidden=true;
    box.dataset.allocationReady='true';
  }
  window.StockBotAllocation={redraw};

  // 檔數多的時候圖例先列前 6 項，點「看全部」才全部列出來。
  document.addEventListener('click',event=>{
    const more=event.target.closest('[data-legend-more]');
    if(!more)return;
    const all=more.parentElement.toggleAttribute('data-all');
    more.textContent=all?'收起':'看全部';
    more.setAttribute('aria-expanded',String(all));
  });

  // 點進去就全選，直接打新的金額，不會接在舊數字後面。
  document.addEventListener('focusin',event=>{if(event.target.matches('[data-position-cash-form] [name="portfolio_cash"]'))event.target.select();});

  document.addEventListener('submit',async event=>{
    const form=event.target.closest('form[data-position-cash-form]');
    if(!form)return;
    event.preventDefault();
    if(form.dataset.saving==='true')return;

    const input=form.elements.portfolio_cash;
    const button=form.querySelector('button[type="submit"]');
    const status=form.querySelector('[data-position-cash-status]');
    // The hidden "action" input shadows form.action on HTML forms.
    const url=form.getAttribute('action');
    const body=new FormData(form);
    body.set('response_format','json');
    form.dataset.saving='true';
    button.disabled=true;
    input.readOnly=true;
    status.textContent='儲存中…';
    let saved=false;
    const controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),15000);
    try{
      const response=await fetch(url,{
        method:'POST',credentials:'same-origin',headers:{Accept:'application/json'},body,signal:controller.signal,
      });
      if(response.status===401){
        status.textContent='登入已過期，請重新開啟持股頁。';
        return;
      }
      const data=await response.json();
      if(!response.ok||!data.ok){
        status.textContent=data.message||'暫時無法確認儲存，金額已保留，可以再試一次。';
        return;
      }
      saved=true;
      document.dispatchEvent(new CustomEvent('stockbot:positionschanged'));
      if(!form.isConnected)return;
      const box=form.closest('.position-allocation');
      const oldWeight=Number(box.querySelector('[data-allocation-select="cash"]')?.dataset.allocationWeight||0);
      const cashChanged=Number(box.dataset.allocationCash)!==Number(data.cash);
      input.value=data.cash;
      box.dataset.allocationCash=data.cash;
      box.dataset.cashTracked='1';
      status.textContent='已儲存';
      setPrivate(box.querySelector('[data-position-cash-balance]'),Number(data.cash).toLocaleString('zh-TW',{maximumFractionDigits:2}));
      if(box.dataset.allocationReady==='true'){
        const stocks=Array.from(box.querySelectorAll('.allocation-item')).filter(item=>item.dataset.allocationSelect!=='cash')
          .map(item=>({code:item.dataset.allocationSelect,value:Number(item.dataset.allocationValue)}));
        redraw(stocks,{},cashChanged);
        box.querySelector('[data-allocation-reset]')?.click();
        const newWeight=Number(box.querySelector('[data-allocation-select="cash"]')?.dataset.allocationWeight||0);
        if(money(oldWeight,1)!==money(newWeight,1)){
          const weights=document.createElement('span');
          weights.setAttribute('data-home-sensitive','');
          setPrivate(weights,money(oldWeight,1)+'% → '+money(newWeight,1)+'%');
          status.append(' · 現金 ',weights);
        }
      }
    }catch(error){
      // 伺服器已回覆存好，之後只是圖沒重畫成功，不能說成沒存到。
      if(saved){console.error(error);return;}
      status.textContent='暫時無法確認儲存，金額已保留，可以再試一次。';
    }finally{
      clearTimeout(timeout);
      delete form.dataset.saving;
      button.disabled=false;
      input.readOnly=false;
    }
  });
})();
