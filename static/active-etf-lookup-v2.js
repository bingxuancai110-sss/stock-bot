(() => {
  if (window.StockBotEtfLookupV2) return;
  window.StockBotEtfLookupV2 = true;
  const counts = new Intl.NumberFormat('zh-TW', {maximumFractionDigits: 3});
  const states = new WeakMap();
  const number = value => value == null ? '—' : counts.format(value);
  const lots = value => value == null ? '—' : (value > 0 ? '+' : '') + number(value / 1000) + ' 張';
  const tone = value => value == null ? 'missing' : value > 0 ? 'up' : value < 0 ? 'down' : 'flat';
  const node = (tag, text, cls) => Object.assign(document.createElement(tag), {textContent: text, className: cls || ''});

  function plot(root, state) {
    const canvas = root.querySelector('[data-v2-trend]');
    if (!canvas.offsetWidth) return;
    const values = state.daily.slice(0, state.range).reverse();
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = w * ratio;
    canvas.height = h * ratio;
    const ctx = canvas.getContext('2d');
    ctx.scale(ratio, ratio);
    ctx.font = '10px system-ui';
    const pad = 43, top = 12, bottom = h - 28;
    const x = i => pad + i * (w - 2 * pad) / Math.max(1, values.length - 1);
    ctx.strokeStyle = '#dce6ec';
    for (const y of [top, (top + bottom) / 2, bottom]) {
      ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(w - pad, y); ctx.stroke();
    }
    for (const [field, color, side, divisor] of [['close','#245f9b',0,1],['total','#b83239',1,1000]]) {
      const present = values.flatMap(row => row[field] == null ? [] : [row[field] / divisor]);
      if (!present.length) continue;
      const lo = Math.min(...present), hi = Math.max(...present);
      const y = value => hi === lo ? (top + bottom) / 2 : bottom - (value - lo) / (hi - lo) * (bottom - top);
      ctx.fillStyle = ctx.strokeStyle = color;
      ctx.textAlign = side ? 'right' : 'left';
      ctx.fillText(number(hi), side ? w - 1 : 1, top);
      if (lo !== hi) ctx.fillText(number(lo), side ? w - 1 : 1, bottom);
      ctx.beginPath();
      let previous = false;
      values.forEach((row, index) => {
        if (row[field] == null) { previous = false; return; }
        const point = y(row[field] / divisor);
        if (previous) ctx.lineTo(x(index), point);
        else ctx.moveTo(x(index), point);
        previous = true;
      });
      ctx.stroke();
      values.forEach((row, index) => {
        if (row[field] == null || (index !== state.range - 1 - state.selected && present.length > 12)) return;
        ctx.beginPath(); ctx.arc(x(index), y(row[field] / divisor), 2, 0, Math.PI * 2); ctx.fill();
      });
    }
    ctx.fillStyle = '#526674'; ctx.textAlign = 'center';
    for (const index of new Set([0, Math.floor((values.length - 1) / 2), values.length - 1])) {
      if (values[index]) ctx.fillText(values[index].day.slice(5), x(index), h - 8);
    }
  }

  function dayDetail(root, state) {
    const row = state.daily[state.selected];
    const detail = root.querySelector('[data-v2-day-detail]');
    const select = root.querySelector('[data-v2-date]');
    select.value = String(state.selected);
    detail.replaceChildren(node('h4', row.day + ' 持股異動'));
    detail.append(node('p', (row.blocked ? '疑似公司行動，暫停比較 · ' : '')
      + row.compared + ' 檔可比 · 當日揭露 ' + row.disclosed + ' 檔 · 收盤 '
      + number(row.close) + ' · 持有合計 ' + number(row.total == null ? null : row.total / 1000) + ' 張'));
    const changed = Object.entries(row.deltas).filter(([, delta]) => delta)
      .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    if (!changed.length) {
      detail.append(node('p', row.compared ? '可比 ETF 無異動。' : '當日沒有可用比較。'));
    } else {
      const list = node('ul', '');
      for (const [fund, value] of changed) {
        const item = node('li', '');
        item.append(node('span', state.funds[fund] + ' ' + fund), node('b', lots(value), tone(value)));
        list.append(item);
      }
      detail.append(list);
    }
    root.querySelector('[data-v2-heat-detail]').replaceChildren(...[...detail.children].map(item => item.cloneNode(true)));
    root.querySelectorAll('[data-v2-day]').forEach(button =>
      button.setAttribute('aria-pressed', String(Number(button.dataset.v2Day) === state.selected)));
    plot(root, state);
  }

  function charts(root, state) {
    const daily = state.daily.slice(0, state.range);
    const bars = root.querySelector('[data-v2-bars]');
    const max = Math.max(1, ...daily.map(row => Math.abs(row.net || 0)));
    const coverage = daily.filter(row => row.net != null).length;
    const columns = document.createElement('div');
    columns.className = 'lookup-bar-strip';
    columns.style.setProperty('--lookup-columns', daily.length);
    daily.slice().reverse().forEach((row, index) => {
      const button = node('button', '', 'lookup-bar ' + tone(row.net));
      button.type = 'button';
      button.dataset.v2Day = daily.length - index - 1;
      button.setAttribute('aria-label', row.day + ' ' + lots(row.net));
      button.title = row.day + ' ' + lots(row.net);
      const block = node('i', '');
      block.style.setProperty('--lookup-bar-size', Math.max(3, 34 * Math.abs(row.net || 0) / max) + '%');
      if (daily.length <= 5) button.append(node('small', lots(row.net)));
      button.append(block);
      if (daily.length <= 5) button.append(node('time', row.day.slice(5)));
      columns.append(button);
    });
    bars.replaceChildren(node('p', '可比 ' + coverage + '／' + daily.length + ' 個交易日'), columns);
    const dates = root.querySelector('[data-v2-date]');
    dates.parentElement.hidden = daily.length <= 5;
    dates.replaceChildren(...daily.map((row, index) => Object.assign(node('option', row.day), {value: index})));
    const heat = root.querySelector('[data-v2-heat]');
    const n = Math.min(5, daily.length);
    const start = Math.min(state.heatOffset, daily.length - n);
    const period = daily.slice(start, start + n).reverse();
    const fundTotals = new Map();
    daily.forEach(row => Object.entries(row.deltas).forEach(([fund, value]) =>
      fundTotals.set(fund, (fundTotals.get(fund) || 0) + Math.abs(value))));
    const funds = [...new Set([...fundTotals.keys(), ...state.holders])]
      .filter(fund => fundTotals.get(fund) > 0 || state.holders.includes(fund))
      .sort((a,b) => (fundTotals.get(b) || 0) - (fundTotals.get(a) || 0)).slice(0, 10);
    const nav = node('div', '', 'lookup-heat-nav');
    for (const [label, offset, disabled] of [['較早', start + n, start + n >= daily.length],
      ['較新', Math.max(0, start - n), start === 0]]) {
      const button = node('button', label);
      button.type = 'button';
      button.dataset.v2Heat = offset;
      button.disabled = disabled;
      nav.append(button);
    }
    heat.replaceChildren(nav, node('p', '紅：增持 · 綠：減持 · 灰：不可比 · 0：無變動', 'etf-caption'));
    const table = node('table', '');
    const header = table.createTHead().insertRow();
    for (const label of ['主動 ETF', ...period.map(row=>row.day.slice(5))]) {
      const heading = node('th', label);
      heading.scope = 'col';
      header.append(heading);
    }
    const body = table.createTBody();
    for (const fund of funds) {
      const row = body.insertRow();
      const label = node('th', state.funds[fund]);
      label.scope = 'row'; row.append(label);
      for (const day of period) {
        const value = day.deltas[fund];
        const button = node('button', value == null ? '—' : value > 0 ? '+' : value < 0 ? '−' : '0', tone(value));
        button.type = 'button';
        button.dataset.v2Day = daily.indexOf(day);
        button.setAttribute('aria-label', day.day + ' ' + state.funds[fund] + ' ' + lots(value));
        row.insertCell().append(button);
      }
    }
    heat.append(funds.length ? table : node('p', '這段期間沒有可比的持股異動。'));
    dayDetail(root, state);
  }

  function rank(root) {
    const metric = root.querySelector('[data-v2-rank]').value;
    root.querySelectorAll('[data-v2-roster]').forEach(list => {
      const rows = [...list.children].sort((a,b) => {
        const left = a.dataset[metric], right = b.dataset[metric];
        if (!left || !right) return Number(!left) - Number(!right);
        return metric === 'change' ? Math.abs(Number(right)) - Math.abs(Number(left)) : Number(right) - Number(left);
      });
      const show = list.nextElementSibling?.getAttribute('aria-expanded') === 'true';
      rows.forEach((row,index) => {
        row.hidden = !show && index >= Number(list.dataset.limit);
        list.append(row);
      });
    });
  }

  function init(root) {
    if (!root || states.has(root)) return;
    const state = {...JSON.parse(root.dataset.v2Data), range:5, selected:0, heatOffset:0};
    states.set(root, state);
    root.closest('.etf-lookup').classList.add('etf-lookup-v2');
    rank(root);
    charts(root, state);
    root.querySelector('[data-v2-fallback]').hidden = true;
  }

  const mount = () => document.querySelectorAll('[data-v2-data]').forEach(init);
  new MutationObserver(records => {
    if (records.some(record => [...record.addedNodes].some(item =>
      item.nodeType === 1 && (item.matches('[data-v2-data]') || item.querySelector('[data-v2-data]'))))) mount();
  }).observe(document.body, {childList:true, subtree:true});
  mount();

  document.addEventListener('click', event => {
    const root = event.target.closest('[data-v2-data]');
    if (!root) return;
    init(root);
    const state = states.get(root);
    const button = event.target.closest('button');
    if (button?.dataset.v2Tab) {
      const tab = button.dataset.v2Tab;
      root.querySelectorAll('.lookup-view-switch [data-v2-tab]').forEach(item => item.setAttribute('aria-pressed', String(item.dataset.v2Tab === tab)));
      root.querySelectorAll('[data-v2-panel]').forEach(panel => { panel.hidden = panel.dataset.v2Panel !== tab; });
      root.querySelector('[data-v2-shared]').hidden = !['overview','changes'].includes(tab);
      plot(root,state);
    } else if (button?.dataset.v2Range) {
      state.range = Number(button.dataset.v2Range);
      state.selected = state.heatOffset = 0;
      root.querySelectorAll('[data-v2-range]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
      charts(root,state);
    } else if (button?.hasAttribute('data-v2-day')) {
      state.selected = Number(button.dataset.v2Day);
      dayDetail(root,state);
    } else if (button?.hasAttribute('data-v2-heat')) {
      state.heatOffset = Number(button.dataset.v2Heat);
      charts(root,state);
    } else if (button?.hasAttribute('data-v2-more')) {
      const open = button.getAttribute('aria-expanded') !== 'true';
      button.setAttribute('aria-expanded', String(open));
      button.textContent = open ? '收合清單' : '查看全部 ' + button.previousElementSibling.children.length + ' 檔';
      rank(root);
    } else if (event.target.matches('[data-v2-trend]')) {
      const rect = event.target.getBoundingClientRect();
      const index = Math.round((event.clientX - rect.left - 43) / Math.max(1, rect.width - 86) * (state.range - 1));
      state.selected = Math.min(state.range - 1, Math.max(0, state.range - 1 - index));
      dayDetail(root,state);
    }
  });

  document.addEventListener('change', event => {
    const root = event.target.closest('[data-v2-data]');
    if (!root) return;
    if (event.target.matches('[data-v2-rank]')) rank(root);
    if (event.target.matches('[data-v2-date]')) {
      const state = states.get(root);
      state.selected = Number(event.target.value);
      dayDetail(root, state);
    }
  });

  document.addEventListener('submit', async event => {
    const form = event.target.closest('.lookup-favorite');
    if (!form) return;
    event.preventDefault();
    const button = form.querySelector('button');
    const payload = new FormData(form);
    payload.set('save', button.value);
    const lookup = form.closest('.etf-lookup-v2');
    const feedback = lookup.querySelector('.lookup-feedback');
    button.disabled = true;
    try {
      const response = await fetch(form.action, {method:'POST', body:payload, headers:{'X-Requested-With':'XMLHttpRequest'}});
      if (!response.ok || response.redirected) throw new Error('favorite');
      const {saved} = await response.json();
      button.value = saved ? '0' : '1';
      button.textContent = saved ? '★ 已收藏' : '☆ 收藏';
      feedback.textContent = saved ? '已加入自選股。' : '已移出自選股。';
      const code = payload.get('code');
      const list = lookup.querySelector('.lookup-shortcuts');
      const link = [...list.querySelectorAll('a')].find(item => new URL(item.href).searchParams.get('q') === code);
      if (saved && !link) {
        const item = node('a', form.closest('.lookup-title').querySelector('h3').textContent);
        item.href = '/web/active-etf?' + new URLSearchParams({view:'lookup', q:code});
        list.append(item);
      } else if (!saved) link?.remove();
      document.dispatchEvent(new Event('stockbot:etflookupfavorite'));
    } catch (_) {
      feedback.textContent = '收藏更新失敗，請重試。';
    } finally {
      button.disabled = false;
    }
  });

  let searchTimer, searchRequest;
  document.addEventListener('input', event => {
    if (!event.target.matches('.etf-lookup-v2 .lookup-search input[name="q"]')) return;
    const input = event.target;
    clearTimeout(searchTimer);
    searchRequest?.abort();
    const value = input.value.trim();
    const list = input.list;
    list.replaceChildren();
    if (!value) return;
    searchTimer = setTimeout(async () => {
      searchRequest = new AbortController();
      const params = new URLSearchParams({q:value});
      const token = input.form.elements.t?.value;
      if (token) params.set('t',token);
      try {
        const response = await fetch('/web/active-etf/lookup-suggestions?' + params, {signal:searchRequest.signal});
        if (!response.ok || input.value.trim() !== value || !input.isConnected) return;
        const results = await response.json();
        list.replaceChildren(...results.map(([code,name]) => Object.assign(node('option', name), {value:code, label:name})));
      } catch (error) {
        if (error.name !== 'AbortError') list.replaceChildren();
      }
    }, 180);
  });

  window.addEventListener('resize', () => document.querySelectorAll('[data-v2-data]').forEach(root => {
    if (states.has(root)) plot(root, states.get(root));
  }));
})();
