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
    const jump = e.target.closest('#stock-compare [data-jump]');
    if (!jump) return;
    const card = [...jump.closest('#stock-compare').querySelectorAll('h3')].find(h => h.textContent.includes(jump.dataset.jump));
    if (card) window.scrollBy({top:card.getBoundingClientRect().top - 105,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'});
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
