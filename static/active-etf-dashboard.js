(() => {
  if (window.StockBotEtfDashboard) return;
  window.StockBotEtfDashboard = true;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const trendFrames = new WeakMap();
  const money = value => value == null ? '—' :
    new Intl.NumberFormat('zh-TW', {maximumFractionDigits: 2}).format(value / 100000000) + ' 億';
  const percent = value => value == null ? '—' : (value > 0 ? '+' : '') + value.toFixed(2) + '%';
  const node = (name,text) => Object.assign(document.createElement(name), {textContent: text});
  const observed = new WeakSet();
  const trendRequests=new WeakMap();
  let signalsReturn;

  function boxes(items, x, y, w, h, aspect, place) {
    if (items.length === 1) { place(items[0], x,y,w,h); return; }
    const total = items.reduce((sum,item)=>sum+item.weight,0);
    let split=1, sum=items[0].weight;
    while (split < items.length-1 && sum+items[split].weight/2 < total/2) sum+=items[split++].weight;
    const size=sum/total;
    if (w * aspect >= h) {
      boxes(items.slice(0,split),x,y,w*size,h,aspect,place);
      boxes(items.slice(split),x+w*size,y,w*(1-size),h,aspect,place);
    } else {
      boxes(items.slice(0,split),x,y,w,h*size,aspect,place);
      boxes(items.slice(split),x,y+h*size,w,h*(1-size),aspect,place);
    }
  }

  function draw(root) {
    const area=root.querySelector('[data-etf-heat-area]').value;
    const metric=root.querySelector('[data-etf-heat-metric]').value;
    const tiles=root.querySelector('[data-etf-market-tiles]');
    const details=root.querySelector('[data-etf-market-selection]');
    details.replaceChildren();
    const values=JSON.parse(root.dataset.etfMarketHeat).filter(row=>row[area]>0)
      .map(row=>({...row,weight:row[area]})).sort((a,b)=>b.weight-a.weight);
    tiles.replaceChildren();
    if (!values.length) { tiles.append(node('p','沒有同日面積資料。')); return; }
    const inspect=row=>{
      const link=node('a','查看 ETF ›'); link.href='/web/active-etf?code='+encodeURIComponent(row.code);
      link.dataset.appNav='1';
      details.replaceChildren(node('strong',row.code+' '+row.name+' '+percent(row[metric])),
        node('p','成交金額 '+money(row.turnover)+' · 基金規模 '+money(row.size)),link);
      reveal(details, true);
    };
    const picker=node('select',''); picker.setAttribute('aria-label','查看熱力圖 ETF');
    picker.append(Object.assign(node('option','選擇 ETF 查看完整數字'),{value:''}));
    values.forEach(row=>picker.append(Object.assign(node('option',row.code+' '+row.name),{value:row.code})));
    picker.addEventListener('change',()=>{const row=values.find(item=>item.code===picker.value); if(row)inspect(row);});
    root.querySelector('[data-etf-heat-picker]').replaceChildren(picker);
    const scale=Math.max(1,...values.map(row=>Math.abs(row[metric]||0)));
    const total=values.reduce((sum,row)=>sum+row.weight,0);
    const major=values.filter((row,index)=>index<3 || (index<10 && row.weight>=total*.025));
    const minor=values.slice(major.length);
    const grouped=minor.length?[...major,{weight:minor.reduce((sum,row)=>sum+row.weight,0), count:minor.length}]:major;
    boxes(grouped,0,0,100,100,tiles.clientWidth/Math.max(1,tiles.clientHeight),(row,x,y,w,h)=>{
      const pct=row[metric];
      const clickable=!row.count && w*tiles.clientWidth>=4400 && h*tiles.clientHeight>=4400;
      const block=node(clickable?'button':'span','');
      if(row.count) block.append(node('small','其他 '+row.count+' 檔'));
      else if(clickable) {
        block.append(node('small',row.code),node('strong',percent(pct)));
        if(w*tiles.clientWidth>=11500 && h*tiles.clientHeight>=6700) block.append(node('small',row.name));
      }
      if(clickable)block.type='button'; else block.setAttribute('aria-hidden','true');
      block.className=row.count?'etf2-other':pct==null ? 'etf2-missing' : pct>0 ? 'up' : pct<0 ? 'down' : 'flat';
      if(clickable) block.setAttribute('aria-label',row.code+' '+row.name+' '+percent(pct));
      block.style.cssText='left:'+x+'%;top:'+y+'%;width:'+w+'%;height:'+h+'%;--intensity:'+Math.round(36+64*Math.abs(pct||0)/scale)+'%';
      if(clickable)block.addEventListener('click',()=>inspect(row));
      tiles.append(block);
    });
    reveal(tiles, true);
  }

  function trend(root) {
    const range = Number(root.querySelector('[data-etf-signal-span]').value);
    const days = JSON.parse(root.dataset.etfSignalTrend).slice(0, range).reverse();
    const canvas = root.querySelector('canvas');
    const coverage = days.filter(day => day.value != null);
    root.querySelector('[data-etf-net-coverage]').textContent = '有估算 '+coverage.length+'／'+range+' 個交易日。缺資料保留空白。';
    const {width,height} = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const dpr=window.devicePixelRatio||1;
    canvas.width=width*dpr; canvas.height=height*dpr;
    const ctx=canvas.getContext('2d'); ctx.scale(dpr,dpr);
    const left=39, right=width-39, top=14, bottom=height-28;
    const mid=(top+bottom)/2, x=i=>left+(i+.5)*(right-left)/days.length;
    const styles=getComputedStyle(root);
    const palette = new Map();
    const color = name => {
      if (!palette.has(name)) palette.set(name, styles.getPropertyValue(name).trim());
      return palette.get(name);
    };
    const amplitude=Math.max(1,...coverage.map(day=>Math.abs(day.value)));
    const format=new Intl.NumberFormat('zh-TW',{notation:'compact',maximumFractionDigits:1});
    const axisNumber=value=>format.format(value/100000000);
    const reach=mid-top;
    let run=0;
    const totals=days.map(day=>day.value==null?null:(run+=day.value));
    const cumulative=Math.max(1,...totals.filter(value=>value!=null).map(Math.abs));
    const blue=color('--etfc-blue')||'#397dba';
    cancelAnimationFrame(trendFrames.get(canvas));
    function paint(elapsed) {
      ctx.clearRect(0, 0, width, height);
      ctx.font='10px system-ui';ctx.textBaseline='middle';
      for(const fraction of [1,.5,0,-.5,-1]){
        const y=mid-reach*fraction;
        ctx.fillStyle=color(fraction===0?'--etf-mute':'--etf-grid');
        ctx.fillRect(left,y,right-left,1);
        if(Math.abs(fraction)===.5 || !coverage.length)continue;
        ctx.textAlign='right';ctx.fillStyle=color('--etf-text');ctx.fillText(axisNumber(amplitude*fraction),left-4,y);
        ctx.textAlign='left';ctx.fillStyle=blue;ctx.fillText(axisNumber(cumulative*fraction),right+4,y);
      }
      for(const [index,day] of days.entries()) {
        const delay = days.length > 1 ? 160 * index / (days.length - 1) : 0;
        const time = Math.max(0, Math.min(1, (elapsed - delay) / 620));
        const progress = time * time * (3 - 2 * time);
        if(day.value==null || (!progress && day.value !== 0))continue;
        const stripe=Math.max(1,Math.min(23,(right-left)/days.length*.7));
        const size=day.value/amplitude*reach*progress;
        const fill=size>0?'--etf-up':size<0?'--etf-down':'--etf-mute';
        ctx.fillStyle=color(fill);
        ctx.fillRect(x(index)-stripe/2,mid-Math.max(0,size),stripe, day.value === 0 ? 1 : Math.abs(size));
      }
      ctx.save();
      ctx.beginPath();
      const lineProgress = Math.max(0, Math.min(1, (elapsed - 200) / 700));
      ctx.rect(0, 0, left + (right - left) * lineProgress, height);
      ctx.clip();
      ctx.strokeStyle=blue;ctx.lineWidth=2;ctx.lineJoin='round';ctx.beginPath();
      let last=false;
      totals.forEach((value,i)=>{
        if(value==null){last=false;return;}
        const y=mid-value/cumulative*reach;
        if(last)ctx.lineTo(x(i),y); else ctx.moveTo(x(i),y);
        last=true;
      });ctx.stroke();
      if(days.length<=20)totals.forEach((value,i)=>{
        if(value==null)return;
        ctx.beginPath();ctx.arc(x(i),mid-value/cumulative*reach,2.4,0,Math.PI*2);
        ctx.fillStyle=color('--etf-card');ctx.fill();ctx.stroke();
      });
      ctx.restore();
      ctx.textAlign='center';ctx.fillStyle=color('--etf-text');
      for(const i of new Set([0,Math.floor(days.length/2),days.length-1])) if(days[i]) ctx.fillText(days[i].day.slice(5),Math.max(18,Math.min(width-18,x(i))),height-5);
    }
    if (reducedMotion.matches || !coverage.some(day => day.value !== 0)) {
      paint(900);
      return;
    }
    const started = performance.now();
    const tick = now => {
      if (!canvas.isConnected) return;
      const elapsed = reducedMotion.matches ? 900 : Math.min(900, now - started);
      paint(elapsed);
      if (elapsed < 900) trendFrames.set(canvas, requestAnimationFrame(tick));
    };
    paint(0);
    trendFrames.set(canvas, requestAnimationFrame(tick));
  }

  async function extendTrend(root) {
    const range=Number(root.querySelector('[data-etf-signal-span]').value);
    trendRequests.get(root)?.abort();
    if(JSON.parse(root.dataset.etfSignalTrend).length>=range) { trend(root); return; }
    const controller=new AbortController();
    trendRequests.set(root,controller);
    const status=root.querySelector('[data-etf-net-coverage]');
    status.textContent='讀取較長期間快照…';
    const target=new URL(location.href);
    target.searchParams.set('view','flows');
    target.searchParams.set('fragment','1');
    target.searchParams.set('trend',String(range));
    try {
      const response=await fetch(target,{signal:controller.signal});
      if(response.redirected || !response.ok) throw new Error('trend');
      const doc=new DOMParser().parseFromString(await response.text(),'text/html');
      const data=doc.querySelector('[data-etf-signal-trend]')?.dataset.etfSignalTrend;
      if(!data) throw new Error('trend');
      if(controller.signal.aborted || !root.isConnected) return;
      root.dataset.etfSignalTrend=data;
      trend(root);
    } catch(error) {
      if(error.name!=='AbortError') status.textContent='暫時無法讀取這個期間，請切換區間後再試。';
    }
  }

  function industry(root) {
    const kind=root.querySelector('[data-etf-industry-kind]').value;
    const basis=root.querySelector('[data-etf-industry-basis]').value;
    const values=JSON.parse(root.dataset.etfIndustry).filter(row=>row.kind===kind&&row[basis]!=null)
      .sort((a,b)=>Math.abs(b[basis])-Math.abs(a[basis])).slice(0,10);
    const max=Math.max(1,...values.map(row=>Math.abs(row[basis])));
    const detail=root.querySelector('[data-etf-industry-detail]');
    detail.replaceChildren();
    const rows=values.map(row=>{
      const button=node('button','');button.type='button';
      const label=node('span',row.label), bar=node('i',''), value=node('b',money(row[basis]));
      bar.className=row[basis]>0?'up':row[basis]<0?'down':'flat';bar.style.setProperty('--extent',Math.abs(row[basis])*50/max+'%');
      button.append(label,bar,value);
      button.addEventListener('click',()=>{
        const list=node('ul','');
        row.stocks.filter(item=>item[basis]!=null).sort((a,b)=>Math.abs(b[basis])-Math.abs(a[basis])).slice(0,10).forEach(item=>{
          const cell=node('li',''); const link=node('a',item.code+' '+item.name); link.href='/web/active-etf?view=lookup&q='+encodeURIComponent(item.code);
          link.dataset.appNav='1'; cell.append(link,node('b',money(item[basis])));list.append(cell);
        });
        detail.replaceChildren(node('h4',row.label+' · '+row.count+' 檔 ETF'),list);
        reveal(detail, true);
      });
      return button;
    });
    root.querySelector('[data-etf-industry-bars]').replaceChildren(...(rows.length?rows:[node('p','缺少可比資料。')]));
  }

  function render(root) {
    if(root.hasAttribute('data-etf-market-heat')) draw(root);
    else if(root.hasAttribute('data-etf-signal-trend')) trend(root);
    else industry(root);
  }

  const observer = new IntersectionObserver(entries => entries.forEach(({target,isIntersecting})=>{
    if(!isIntersecting) return;
    observer.unobserve(target);
    render(target);
  }), {threshold: 0.15});
  const signalObserver = new IntersectionObserver(entries => {
    for (const {target, intersectionRatio} of entries) {
      if (!target.isConnected) signalObserver.unobserve(target);
      else if (intersectionRatio >= .55) {
        signalObserver.unobserve(target);
        trend(target.closest('[data-etf-signal-trend]'));
      }
    }
  }, {threshold: .55});
  const init=()=> document.querySelectorAll('[data-etf-market-heat],[data-etf-net-trend],[data-etf-industry]').forEach(root=>{
    if (!observed.has(root)) {
      observed.add(root);
      (root.matches('[data-etf-net-trend]') ? signalObserver : observer).observe(root);
    }
  });
  document.addEventListener('stockbot:pagecontentready',init);
  document.addEventListener('click',event=>{
    const link=event.target.closest('.etf-signals a[href*="view=lookup"]');
    if(!link) return;
    const root=link.closest('.etf-signals');
    signalsReturn={url:location.pathname+location.search, scroll:window.scrollY,
      panels:[...root.querySelectorAll('details[id][open]')].map(item=>item.id),
      choices:[...root.querySelectorAll('[id][data-signal-switch]')].flatMap(section=>{
        const selection=section.querySelector('[data-signal-choice][aria-pressed="true"]');
        return selection?[[section.id,selection.dataset.signalChoice]]:[];
      })};
  },true);
  document.addEventListener('stockbot:pagecontentready',()=>{
    if(!signalsReturn||signalsReturn.url!==location.pathname+location.search||!document.querySelector('.etf-signals'))return;
    const {scroll,panels,choices}=signalsReturn;
    signalsReturn=undefined;
    panels.forEach(id=>{const panel=document.getElementById(id);if(panel)panel.open=true;});
    choices.forEach(([id,key])=>{
      const button=[...(document.getElementById(id)?.querySelectorAll('[data-signal-choice]')||[])].find(item=>item.dataset.signalChoice===key);
      button?.click();
    });
    requestAnimationFrame(()=>requestAnimationFrame(()=>window.scrollTo({top:scroll,behavior:'instant'})));
  });
  document.addEventListener('change',event=>{
    if(event.target.matches('[data-etf-heat-area],[data-etf-heat-metric]')) draw(event.target.closest('[data-etf-market-heat]'));
    if(event.target.matches('[data-etf-signal-span]')) extendTrend(event.target.closest('[data-etf-signal-trend]'));
    if(event.target.matches('[data-etf-industry-kind],[data-etf-industry-basis]')) industry(event.target.closest('[data-etf-industry]'));
  });
  const chartSelectors = [
    '.etfc-figure svg', '.etf-ring:not([data-etf-morph-ring])', '.etf-concentration-ring', '.lookup-donut', '.etfi-ring',
    '.etfc-rank', '.etfc-divergence', '.etfi-stages',
    '.lookup-bar-strip', '[data-etf-industry-bars]', '.etfc-validation', '.etf2-breadth',
    '[data-v2-roster]',
    '.signal-overview', '.signal-fund-track', '.signal-concentration-track',
    '.lookup-ownership-track',
  ].join(',');
  const panelSelectors = '[data-etf-panel],[data-v2-panel],[data-signal-panel],[data-etf-allocation-view]';
  const watched = new WeakSet();
  const transitions = new WeakMap();
  const lookupChartMode = new WeakMap();

  function reveal(element, restart = false) {
    if (reducedMotion.matches || !element.animate) return;
    if (restart) {
      play(element, [{opacity: .55}, {opacity: 1}], 220);
      return;
    }
    element.classList.add('etf-motion-visible');
  }

  function play(element, frames, duration = 180) {
    if (!element?.animate || reducedMotion.matches) return;
    transitions.get(element)?.cancel();
    transitions.set(element, element.animate(frames, {
      duration, easing: 'cubic-bezier(.2,.72,.25,1)',
    }));
  }

  const reorderControls = '[data-etf-sort],[data-etf-filter],[data-etf-direction],'
    + '[data-etf-disclosure-filter],[data-etf-favorites-filter],[data-etf-compact],'
    + '[data-etf-change-button],[data-v2-rank],[data-v2-more]';
  const rowSelector = '[data-etf-row],[data-etf-change],[data-v2-roster] > li';
  const pendingReorder = new WeakMap();

  function visibleRows(scope) {
    const rows = [];
    for (const row of scope.querySelectorAll(rowSelector)) {
      if (row.closest('[hidden]')) continue;
      const {top, bottom} = row.getBoundingClientRect();
      if (bottom <= 0 || top >= window.innerHeight || bottom <= top) continue;
      rows.push([row, top]);
      if (rows.length === 12) break;
    }
    return rows;
  }

  function reorder(event) {
    const control = event.target.closest(reorderControls);
    if (!control || reducedMotion.matches || (event.type === 'click' && !control.matches('button'))) return;
    const page = control.closest('.active-etf');
    if (!page) return;
    const scope = control.closest('.etf-inline-report,.etf-report,[data-v2-data]') || page;
    const before = new Map(visibleRows(scope));
    before.forEach((_, row) => transitions.get(row)?.cancel());
    cancelAnimationFrame(pendingReorder.get(scope));
    pendingReorder.set(scope, requestAnimationFrame(() => {
      if (!scope.isConnected) return;
      const after = visibleRows(scope);
      for (const [row, top] of after) {
        const previous = before.get(row);
        if (previous === undefined) {
          play(row, [{opacity: .55}, {opacity: 1}]);
          continue;
        }
        const distance = previous - top;
        if (Math.abs(distance) < 2) continue;
        if (Math.abs(distance) > 150) play(row, [{opacity: .55}, {opacity: 1}]);
        else play(row, [{transform: `translateY(${distance}px)`}, {transform: 'translateY(0)'}], 220);
      }
    }));
  }

  document.addEventListener('click', reorder, true);
  document.addEventListener('change', reorder, true);

  const lookupControls = '[data-v2-day],[data-v2-heat],[data-v2-date],[data-v2-trend],'
    + '[data-etf-event-date],[data-etf-event-fund],[data-etf-event-kind],[data-etf-event-strength],'
    + '[data-etf-plot],[data-etf-series]';
  function lookupFeedback(event) {
    const control = event.target.closest(lookupControls);
    const lookup = control?.closest('[data-v2-data]');
    if (!lookup || reducedMotion.matches) return;
    const isChange = control.matches('input,select');
    if (isChange !== (event.type === 'change')) return;
    const selector = control.matches('[data-etf-plot],[data-etf-series]') ? '[data-v2-trend]'
      : control.matches('[data-etf-event-date],[data-etf-event-fund],[data-etf-event-kind],[data-etf-event-strength]')
        ? '[data-etf-event-list]'
        : '[data-v2-day-detail],[data-v2-heat-detail],[data-etf-heat-fund][aria-pressed="true"]';
    requestAnimationFrame(() => {
      if (!lookup.isConnected) return;
      lookup.querySelectorAll(selector).forEach(target => {
        if (!target.closest('[hidden]')) reveal(target, true);
      });
    });
  }
  document.addEventListener('click', lookupFeedback, true);
  document.addEventListener('change', lookupFeedback, true);

  const chartObserver = new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
      if (!target.isConnected) {
        chartObserver.unobserve(target);
        continue;
      }
      if (!isIntersecting) continue;
      chartObserver.unobserve(target);
      if (target.matches('.lookup-bar-strip')) {
        const owner = target.closest('[data-v2-data]');
        if (owner) {
          const mode = [...owner.querySelectorAll('[data-v2-range][aria-pressed="true"],[data-etf-metric],[data-etf-basis]')]
            .map(control => control.dataset.v2Range || control.value).join('/');
          if (lookupChartMode.get(owner) === mode) continue;
          lookupChartMode.set(owner, mode);
        }
      }
      reveal(target);
    }
  }, {threshold: .2});

  function watchCharts(element) {
    const candidates = [...element.querySelectorAll(chartSelectors)];
    if (element.matches(chartSelectors)) candidates.unshift(element);
    for (const chart of candidates) {
      if (watched.has(chart)) continue;
      watched.add(chart);
      chartObserver.observe(chart);
    }
  }

  const changes = new MutationObserver(records => {
    for (const record of records) {
      const target = record.target;
      if (record.type === 'attributes') {
        if (record.oldValue !== null && target.matches(panelSelectors) && !target.hidden) {
          if (target.matches('[data-v2-panel]')) {
            play(target, [{opacity: .3, transform: 'translateY(9px)'}, {opacity: 1, transform: 'translateY(0)'}], 340);
          } else reveal(target, true);
        }
        if (target.matches('[data-etf-panel],[data-etf-allocation-view]')) scheduleAllocationMorph();
        continue;
      }
      for (const added of record.addedNodes) {
        if (added instanceof Element && (added.closest('.active-etf') || added.querySelector('.active-etf'))) {
          watchCharts(added);
        }
      }
      for (const removed of record.removedNodes) {
        if (!(removed instanceof Element)) continue;
        if (watched.has(removed)) chartObserver.unobserve(removed);
        removed.querySelectorAll(chartSelectors).forEach(chart => chartObserver.unobserve(chart));
      }
    }
  });
  function initChartMotion() {
    const content = document.getElementById('app-page-content');
    if (!content) return;
    changes.disconnect();
    const etf = content.querySelector('.active-etf');
    mountAllocationMorph(etf);
    if (!etf) return;
    watchCharts(etf);
    changes.observe(etf, {
      subtree: true, childList: true, attributeFilter: ['hidden'], attributeOldValue: true,
    });
  }
  document.addEventListener('stockbot:pagecontentready', initChartMotion);
  document.addEventListener('toggle', event => {
    const details = event.target;
    if (!details.open || !details.matches('.active-etf details')) return;
    const summary = details.querySelector(':scope > summary');
    if (summary?.matches('.etf-report-index-row') || details.matches(
      '.signal-feature,.signal-inline,.lookup-manager-fund,.lookup-event-more,.lookup-disclosure,.etfi-more,.etf-holder-history',
    )) {
      const body = summary?.nextElementSibling;
      if (body) reveal(body, true);
    }
  }, true);

  const svgNamespace = 'http://www.w3.org/2000/svg';
  let allocation;
  let allocationFrame = 0;
  const allocationResize = new ResizeObserver(() => scheduleAllocationMorph());

  function mountAllocationMorph(page) {
    const ring = page?.querySelector('[data-etf-morph-ring]');
    const strip = page?.querySelector('.etf-allocation-strip');
    if (ring && ring === allocation?.ring) return;
    allocationResize.disconnect();
    allocation?.svg.remove();
    allocation?.strip.classList.remove('etf-morph-awaiting');
    allocation = undefined;
    if (!ring || !strip) return;
    const track = strip.querySelector('div');
    const svg = document.createElementNS(svgNamespace, 'svg');
    svg.classList.add('etf-allocation-morph');
    svg.setAttribute('aria-hidden', 'true');
    const segments = Array.from(track.querySelectorAll('[data-etf-segment]'), item => {
      const path = document.createElementNS(svgNamespace, 'path');
      path.setAttribute('fill', item.style.backgroundColor);
      svg.append(path);
      return {end: Number(item.dataset.etfSegment) / 100, path};
    });
    allocation = {ring, strip, track, svg, segments, center: ring.querySelector('span')};
    allocationResize.observe(ring);
    allocationResize.observe(track);
    allocationResize.observe(page);
    scheduleAllocationMorph();
  }

  function scheduleAllocationMorph() {
    if (!allocation || allocationFrame) return;
    allocationFrame = requestAnimationFrame(() => {
      allocationFrame = 0;
      paintAllocationMorph();
    });
  }

  function paintAllocationMorph() {
    if (!allocation) return;
    const {ring, strip, track, svg, segments, center} = allocation;
    const ringBox = ring.getBoundingClientRect();
    const barBox = track.getBoundingClientRect();
    const ready = !reducedMotion.matches && ringBox.width > 0 && barBox.width > 0;
    const stickyTop = parseFloat(getComputedStyle(strip).top) || 0;
    const startLine = stickyTop + 42;
    const listTop = strip.parentElement.getBoundingClientRect().top;
    const travel = Math.max(1, listTop - ringBox.top + startLine - stickyTop);
    const progress = ready ? Math.max(0, Math.min(1, (startLine - ringBox.top) / travel)) : 0;
    const drawing = progress > 0 && progress < 1;
    ring.classList.toggle('etf-morph-transparent', ready && progress > 0);
    strip.classList.toggle('etf-morph-awaiting', ready && progress < 1);
    center.style.opacity = drawing ? String(Math.max(0, 1 - progress * 3)) : '';
    if (!drawing) {
      svg.remove();
      return;
    }
    if (!svg.isConnected) document.body.append(svg);
    const blend = (start, end) => start + (end - start) * progress;
    const outer = ringBox.width / 2;
    const inner = center.getBoundingClientRect().width / 2;
    const radius = (outer + inner) / 2;
    const thickness = blend(outer - inner, barBox.height);
    const sweep = (1 - progress) * 2 * Math.PI;
    const length = blend(radius * 2 * Math.PI, barBox.width);
    const midpointX = blend(ringBox.left + outer, barBox.left + barBox.width / 2);
    const destinationY = stickyTop + barBox.top - strip.getBoundingClientRect().top + barBox.height / 2;
    const midpointY = Math.max(
      blend(ringBox.top + outer - radius, destinationY),
      stickyTop + thickness / 2 + 4,
    );
    const curveRadius = length / sweep;
    function point(fraction, side) {
      const angle = (fraction - .5) * sweep;
      const edge = side * thickness / 2;
      // The squared sine avoids subtracting nearly equal numbers as the arc straightens.
      const x = midpointX + (curveRadius + edge) * Math.sin(angle);
      const y = midpointY + 2 * curveRadius * Math.sin(angle / 2) ** 2 - edge * Math.cos(angle);
      return x.toFixed(2) + ',' + y.toFixed(2);
    }
    let start = 0;
    for (const {end, path} of segments) {
      const count = Math.max(1, Math.ceil((end - start) * 72));
      const outside = [], inside = [];
      for (let i = 0; i <= count; i++) {
        const fraction = start + (end - start) * i / count;
        outside.push(point(fraction, 1));
        inside.push(point(fraction, -1));
      }
      path.setAttribute('d', 'M' + outside.concat(inside.reverse()).join('L') + 'Z');
      start = end;
    }
  }

  window.addEventListener('scroll', scheduleAllocationMorph, {passive: true});
  window.addEventListener('resize', scheduleAllocationMorph);
  reducedMotion.addEventListener('change', scheduleAllocationMorph);
  initChartMotion();
  init();
})();
