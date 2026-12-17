(() => {
  const fields = form => [...form.querySelectorAll('input[name=codes]')];
  const code = input => input.value.trim().toUpperCase();
  function sync(form, message = '') {
    const list = fields(form).map(code);
    form.querySelectorAll('[data-pick]').forEach(b => b.setAttribute('aria-pressed', String(list.includes(b.dataset.pick))));
    form.querySelector('.pair-msg').textContent = message;
    const root = form.closest('#stock-compare');
    const dirty = fields(form).some(f => code(f) !== f.defaultValue);
    root.classList.toggle('pair-editing', dirty);
  }
  document.addEventListener('input', e => {
    if (e.target.matches('#stock-compare input[name=codes]')) sync(e.target.form);
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing || !e.target.matches('#stock-compare input[name=codes]')) return;
    const list = fields(e.target.form);
    if (list.filter(f => code(f)).length < 2 && code(e.target)) {
      e.preventDefault();
      list.find(f => !code(f))?.focus();
    }
  });
  document.addEventListener('click', e => {
    const btn = e.target.closest('#stock-compare button');
    if (!btn) return;
    if (btn.dataset.window) {
      const card = btn.closest('.pair-card');
      card.querySelectorAll('[data-window]').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
      card.querySelectorAll('[data-chart]').forEach(p => p.hidden = p.dataset.chart !== btn.dataset.window);
      return;
    }
    if (!btn.form || btn.type === 'submit') return;
    const list = fields(btn.form);
    if (btn.hasAttribute('data-clear')) list.forEach(f => f.value = '');
    if (btn.dataset.remove) {
      list[btn.dataset.remove].value = '';
      list[btn.dataset.remove].focus();
    }
    if (btn.dataset.pick) {
      const current = list.find(f => code(f) === btn.dataset.pick);
      const slot = current || list.find(f => !code(f));
      if (!slot) return sync(btn.form,'最多比較 4 檔，請先移除一檔。');
      slot.value = current ? '' : btn.dataset.pick;
    }
    sync(btn.form);
  });
  document.addEventListener('submit', e => {
    const form = e.target;
    if (!form.matches('#stock-compare form')) return;
    e.preventDefault();
    const list = fields(form).map(code).filter(Boolean);
    if (list.some(v => !/^[0-9]{4,6}[A-Z]?$/.test(v))) return sync(form, '每格請輸入一個完整代號，例如 2330。');
    if (new Set(list).size !== list.length) return sync(form,'代號重複了，請換另一檔。');
    if (list.length < 2) return sync(form,'請至少選擇兩檔股票。');
    const link = form.querySelector('[data-compare-link]');
    const url = new URL('/web/compare', location.origin);
    url.searchParams.set('codes',list.join(','));
    const token = new URL(link.href).searchParams.get('t') || new URL(location.href).searchParams.get('t');
    if (token) url.searchParams.set('t',token);
    link.href = url.href;
    link.click();
  }, true);
})();
(() => {
  document.addEventListener('click', e => {
    const link = e.target.closest('#stock-compare .pair-jumps a');
    if (!link || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const target = document.getElementById(link.hash.slice(1));
    if (!target) return;
    e.preventDefault();
    const header = document.querySelector('.app-header');
    const inset = Math.max(96, (header?.getBoundingClientRect().bottom || 0) + 12);
    target.focus({preventScroll:true});
    window.scrollBy({top:target.getBoundingClientRect().top - inset,
      behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  });
  function inspect(e) {
    const svg=e.target.closest?.('#stock-compare svg[data-series]');
    if (!svg || (e.type==='pointermove' && e.pointerType!=='mouse' && !e.buttons)) return;
    const series=svg._quotes ||= JSON.parse(svg.dataset.series);
    const matrix=svg.getScreenCTM();
    if (!matrix) return;
    const x=(e.clientX-matrix.e)/matrix.a;
    const j=Math.max(0,Math.min(series.length-1,Math.round((x-49)*(series.length-1)/277)));
    if (svg._index===j) return;
    svg._index=j;
    let cursor=svg.querySelector('line');
    if (!cursor) {
      cursor=document.createElementNS(svg.namespaceURI,'line');
      cursor.setAttribute('stroke','var(--muted)');
      cursor.setAttribute('y1','10');
      cursor.setAttribute('y2','150');
      svg.append(cursor);
    }
    for(const k of ['x1','x2']) cursor.setAttribute(k,49+277*j/(series.length-1));
    const output=svg.nextElementSibling;
    const keys=svg.parentElement.querySelectorAll('.pair-key:not(.pair-label)');
    output.replaceChildren(series[j][0],document.createElement('br'));
    series[j][1].forEach((v,i)=>{
      const cell=document.createElement('span');
      cell.style.setProperty('--series',keys[i].style.getPropertyValue('--series'));
      cell.textContent=keys[i].querySelector('small').textContent+' '+(v>0?'+':'')+v.toFixed(2)+'%';
      output.append(cell);
    });
  }
  for (const event of ['pointerdown','pointermove']) document.addEventListener(event,inspect,{passive:true});
})();

// Use confirmed server events for lamps. Only the time estimate is predictive.
window.stockComparisonProgress = signal => {
  const form = document.querySelector('#stock-compare .pair-form');
  if (!form || !window.ReadableStream || !window.TextDecoder) return null;
  form.querySelector('.pair-progress')?.remove();
  const box = document.createElement('div');
  box.className = 'pair-progress';
  box.innerHTML = '<div class="pair-top" role="status"><b>連線中</b><span></span></div><progress max="1" value="0"></progress><small></small><ol></ol>';
  form.append(box);
  const button = form.querySelector('.pair-go');
  const controls = [...form.querySelectorAll('input,button:not(:disabled)')];
  controls.forEach(el => el.disabled=true);
  button.textContent='比較中…';
  const key='compare-duration-v1-'+[...form.querySelectorAll('input[name=codes]')].filter(el=>el.value.trim()).length;
  let estimate=50, measured=false;
  try {
    const previous=Number(sessionStorage.getItem(key));
    if (previous>0 && previous<120) {estimate=previous; measured=true;}
  } catch {}
  const start=performance.now();
  const elapsed=()=>Math.ceil((performance.now()-start)/1000);
  function tick() {
    const spent=elapsed(), left=Math.ceil(estimate-spent);
    box.querySelector('small').textContent='已等 '+spent+' 秒 · '+(left>0?'預估剩 '+left+' 秒'+(measured?'（依本次使用紀錄）':'（初估）'):'超出預估，仍在等候回應');
  }
  tick();
  const timer=setInterval(tick,1000);
  let finished=false;
  function stop(error=false) {
    clearInterval(timer);
    if (finished) return;
    finished=true;
    controls.forEach(el=>el.disabled=false);
    button.textContent='開始比較';
    if (error) box.textContent='比較未完成。請重新按「開始比較」。';
    else box.remove();
  }
  signal?.addEventListener('abort',()=>stop(true),{once:true});
  requestAnimationFrame(()=>{
    if(box.isConnected && box.getBoundingClientRect().bottom>innerHeight-120)
      button.scrollIntoView({block:'center',behavior:'instant'});
  });
  function update(event) {
    const ol=box.querySelector('ol');
    if(event.labels) event.labels.forEach(label=>{
      const row=document.createElement('li');
      row.append(document.createTextNode(label),document.createElement('span'));
      row.lastChild.textContent='等待中';
      ol.append(row);
    });
    if(event.state) {
      const row=ol.children[event.step];
      row.dataset.state=event.state;
      row.lastChild.textContent={done:'完成',active:'處理中',empty:'無資料',failed:'讀取失敗'}[event.state];
    }
    const count=ol.querySelectorAll('[data-state=done],[data-state=failed],[data-state=empty]').length;
    box.querySelector('b').textContent='已處理 '+count+' / '+ol.children.length+' 項';
    box.querySelector('progress').max=ol.children.length;
    box.querySelector('progress').value=count;
    box.querySelector('.pair-top span').textContent=ol.querySelector('[data-state=failed]')?'部分資料缺漏':'';
  }
  async function read(response) {
    if(!response.headers.get('content-type')?.includes('application/x-ndjson')) return response.text();
    const reader=response.body.getReader(), decoder=new TextDecoder();
    let pending='', result='';
    while(true) {
      const {value,done}=await reader.read();
      if(done) break;
      const rows=(pending+decoder.decode(value,{stream:true})).split('\n');
      pending=rows.pop();
      for(const row of rows) {
        if(!row) continue;
        const event=JSON.parse(row);
        update(event);
        if(event.html) result=event.html;
      }
    }
    if(!result) throw new Error('比較資料未完整傳回');
    const issues=[...box.querySelectorAll('[data-state=failed]')].map(el=>el.firstChild.textContent);
    if(issues.length) result=result.replace('</form>','</form><p class="pair-info">'+issues.join('、')+'讀取失敗，相關數據暫缺。</p>');
    else try {sessionStorage.setItem(key,String(Math.max(1,elapsed())));} catch {}
    return result;
  }
  return {read,stop};
};
