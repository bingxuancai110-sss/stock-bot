(() => {
  if (window.StockBotEtfLookupV2) return;
  window.StockBotEtfLookupV2 = true;
  const counts = new Intl.NumberFormat('zh-TW', {maximumFractionDigits: 3});
  const states = new WeakMap();
  const number = value => value == null ? '—' : counts.format(value);
  const lots = value => value == null ? '—' : (value > 0 ? '+' : '') + number(value / 1000) + ' 張';
  const tone = value => value == null ? 'missing' : value > 0 ? 'up' : value < 0 ? 'down' : 'flat';
  const node = (tag, text, cls) => Object.assign(document.createElement(tag), {textContent: text, className: cls || ''});
  const sum = values => {
    const known = values.filter(value => value != null);
    return known.length ? known.reduce((total,value)=>total+value,0) : null;
  };
  const key = state => state.metric === 'weight' ? 'weight' : state.metric === 'amount' ? state.basis + 'Amount' : state.basis;
  const flow = (value,state) => state.metric === 'shares' ? lots(value) : value == null ? '—' :
    (value > 0 ? '+' : '') + number(state.metric === 'amount' ? value/100000000 : value) + (state.metric === 'amount' ? ' 億' : ' 個百分點');

  function plot(root, state) {
    const canvas = root.querySelector('[data-v2-trend]');
    if (!canvas.offsetWidth) return;
    const values = state.daily.slice(0, state.range).reverse().map(row=>({...row}));
    const cohort = state.holders.filter(fund => values.every(row=>row.positions[fund]!=null && row.changes[fund]!=null));
    let running=0;
    for (const row of values) {
      if (state.plot === 'cohort') row.total=cohort.length ? sum(cohort.map(fund=>row.positions[fund])) : null;
      if (state.plot === 'cumulative') {
        const change = cohort.length && cohort.every(fund=>row.changes[fund]?.adjusted!=null)
          ? sum(cohort.map(fund=>row.changes[fund].adjusted)) : null;
        row.total = change == null ? null : (running+=change);
      }
    }
    if (state.plot === 'indexed') {
      const first={...values[0]};
      for(const row of values) {
        row.close=row.close!=null && first.close ? 100*row.close/first.close : null;
        row.total=row.total!=null && first.total ? 100*row.total/first.total : null;
      }
    }
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = w * ratio;
    canvas.height = h * ratio;
    const ctx = canvas.getContext('2d');
    ctx.scale(ratio, ratio);
    ctx.font = '10px system-ui';
    const pad = 46, top = 14, bottom = h - 27;
    const x = i => values.length===1 ? w/2 : pad + i * (w - 2 * pad) / Math.max(1, values.length - 1);
    const palette=getComputedStyle(root);
    const read = name=>palette.getPropertyValue(name).trim();
    const axis = new Intl.NumberFormat('zh-TW',{notation:'compact',maximumFractionDigits:1});
    ctx.strokeStyle = palette.getPropertyValue('--etf-grid').trim() || '#dce6ec';
    for (const step of [0,.25,.5,.75,1]) {
      const y=top+(bottom-top)*step;
      ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(w - pad, y); ctx.stroke();
    }
    const selected=values.length-1-state.selected;
    if(values[selected]) {
      ctx.strokeStyle=read('--etf-mute')||'#94a3b8';
      ctx.setLineDash([3,3]);
      ctx.beginPath();ctx.moveTo(x(selected),top);ctx.lineTo(x(selected),bottom);ctx.stroke();
      ctx.setLineDash([]);
    }
    for (const [field, color, side, divisor] of [['close',read('--etfc-blue')||'#397dba',0,1],['total',read('--etfc-amber')||'#a76816',1,state.plot==='indexed'?1:1000]]) {
      if(!root.querySelector('[data-etf-series="'+field+'"]').checked) continue;
      const present = values.flatMap(row => row[field] == null ? [] : [row[field] / divisor]);
      if (!present.length) continue;
      const lo = Math.min(...present), hi = Math.max(...present);
      const y = value => hi === lo ? (top + bottom) / 2 : bottom - (value - lo) / (hi - lo) * (bottom - top);
      ctx.fillStyle = ctx.strokeStyle = color;
      ctx.textAlign = side ? 'left' : 'right';
      const tickValues=lo===hi?[lo]:[hi,(lo+hi)/2,lo];
      for(const tick of tickValues)ctx.fillText(axis.format(tick),side?w-pad+5:pad-5,y(tick)+3);
      ctx.lineWidth=2;ctx.lineJoin='round';ctx.lineCap='round';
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
        if (row[field] == null || (index !== selected && present.length > 12)) return;
        ctx.beginPath(); ctx.arc(x(index), y(row[field] / divisor),index===selected?3.5:2.2,0,Math.PI*2);
        ctx.fillStyle=read('--etf-card')||'#fff';ctx.fill();ctx.stroke();
      });
    }
    ctx.fillStyle = read('--etf-text')||'#526674'; ctx.textAlign = 'center';
    for (const index of new Set([0, Math.floor((values.length - 1) / 2), values.length - 1])) {
      if (values[index]) ctx.fillText(values[index].day.slice(5), x(index), h - 8);
    }
  }

  function timeline(root,state) {
    const days=state.daily.slice(0,state.range);
    const dateSelector=root.querySelector('[data-etf-event-date]');
    const previousDate=dateSelector.value;
    dateSelector.replaceChildren(Object.assign(node('option','全部'),{value:''}),...days.map(row=>Object.assign(node('option',row.day),{value:row.day})));
    if(days.some(row=>row.day===previousDate)) dateSelector.value=previousDate;
    const fund=root.querySelector('[data-etf-event-fund]').value;
    const kind=root.querySelector('[data-etf-event-kind]').value;
    const strength=Number(root.querySelector('[data-etf-event-strength]').value);
    const entries=[];
    for(const row of days) {
      if(dateSelector.value && row.day!==dateSelector.value) continue;
      if(row.blocked && !fund && (!kind || kind==='all' || kind==='資料異常') && !strength) entries.push({day:row.day,label:'資料異常',value:'暫停比較'});
      for(const [code,change] of Object.entries(row.changes)) {
        if((fund && code!==fund) || Math.abs(change.raw)<strength) continue;
        const labels=[change.raw && change.status,change.weight && '配置變動',change.unitChange && '受益權單位變動'].filter(Boolean);
        const event=kind==='all' ? labels[0] : kind ? (labels.includes(kind)?kind:null) : (change.raw ? change.status : null);
        if(event) {
          const delta=event==='配置變動'?change.weight:event==='受益權單位變動'?change.unitChange:change.raw;
          const value=event==='配置變動'?number(delta)+' 個百分點':event==='受益權單位變動'?number(delta)+' 單位':lots(delta);
          entries.push({day:row.day,code,label:event,value,delta});
        }
      }
    }
    const groups=[];
    entries.sort((left,right)=>right.day.localeCompare(left.day) || Math.abs(right.delta||0)-Math.abs(left.delta||0));
    for(const entry of entries.slice(0,24)) {
      let group=groups.at(-1);
      if(group?.dateTime!==entry.day) {
        group=node('li',''); group.dateTime=entry.day;
        const heading=node('time',entry.day.slice(5).replace('-','/')); heading.dateTime=entry.day;
        const remaining=node('details','','lookup-event-more');
        remaining.append(node('summary',''),node('ul','','lookup-event-rows'));
        group.append(heading,node('ul','','lookup-event-rows'),remaining); groups.push(group);
      }
      const row=node('li','','lookup-event-row');
      const fund=node('span','','lookup-event-fund');
      fund.append(node('strong',state.funds[entry.code] || '行情資料'),node('small',entry.code || ''));
      const label=node('span',entry.label,'lookup-event-tag '+tone(entry.delta));
      row.append(fund,label,node('b',entry.value,'lookup-event-value '+tone(entry.delta)));
      const primary=group.children[1], remaining=group.children[2];
      if(primary.children.length<3) primary.append(row);
      else remaining.lastElementChild.append(row);
    }
    for(const group of groups) {
      const remaining=group.children[2], count=remaining.lastElementChild.children.length;
      remaining.hidden=!count;
      remaining.firstElementChild.textContent='展開當日其餘 '+count+' 筆';
    }
    if(!groups.length) groups.push(node('li','沒有符合條件的可比事件。','lookup-event-empty'));
    root.querySelector('[data-etf-event-list]').replaceChildren(...groups);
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
    const changed = Object.entries(row.changes).filter(([fund, item]) => (!state.fund || fund===state.fund) && item[key(state)] != null && item[key(state)] !== 0)
      .sort((a, b) => Math.abs(b[1][key(state)] || 0) - Math.abs(a[1][key(state)] || 0));
    if (!changed.length) {
      const comparableValues=Object.entries(row.changes).some(([fund,item])=>(!state.fund||fund===state.fund)&&item[key(state)]!=null);
      const message=state.fund && !row.changes[state.fund] ? '指定 ETF 當日不可比。' :
        row.compared && !comparableValues ? '所選口徑的資料不足。' :
        row.compared ? '可比 ETF 無異動。' : '當日沒有可用比較。';
      detail.append(node('p', message));
    } else {
      const list = node('ul', '');
      for (const [fund, record] of changed) {
        const value=record[key(state)];
        const item = node('li', '');
        item.append(node('span', state.funds[fund] + ' ' + fund + ' · '+record.status), node('b', flow(value,state), tone(value)));
        list.append(item);
      }
      detail.append(list);
    }
    root.querySelector('[data-v2-heat-detail]').replaceChildren(...[...detail.children].map(item => item.cloneNode(true)));
    root.querySelectorAll('[data-v2-day]').forEach(button => {
      const sameDay=Number(button.dataset.v2Day)===state.selected;
      const fund=button.dataset.etfHeatFund;
      button.setAttribute('aria-pressed',String(sameDay && (!fund || fund===state.fund)));
      if(fund) button.classList.toggle('heat-active-day',sameDay);
    });
    const evidence=Object.values(row.changes).filter(item=>item.adjusted!=null);
    const adjusted=sum(evidence.map(item=>item.adjusted));
    const signal=evidence.length < 2 || row.pct == null ? '資料不足' : !adjusted || !row.pct ? '無方向訊號' :
      adjusted>0 ? (row.pct>0?'順勢增持':'逆勢增持') : (row.pct>0?'上漲減持':'下跌減持');
    root.querySelector('[data-etf-divergence]').textContent='股價與籌碼背離 · '+row.day+' · '+signal+' · '+evidence.length+' 檔規模可比';
    plot(root, state);
  }

  function charts(root, state) {
    const daily = state.daily.slice(0, state.range).map(row=>({...row,net:sum(Object.values(row.changes).map(item=>item[key(state)]))}));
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
      button.setAttribute('aria-label', row.day + ' ' + flow(row.net,state));
      button.title = row.day + ' ' + flow(row.net,state);
      const block = node('i', '');
      block.style.setProperty('--lookup-bar-size', Math.max(3, 34 * Math.abs(row.net || 0) / max) + '%');
      block.style.setProperty('--lookup-bar-delay', Math.round(170 * index / Math.max(1, daily.length - 1)) + 'ms');
      if (daily.length <= 5) button.append(node('small', flow(row.net,state)));
      button.append(block);
      if (daily.length <= 5) button.append(node('time', row.day.slice(5)));
      columns.append(button);
    });
    bars.replaceChildren(node('p', '可比 ' + coverage + '／' + daily.length + ' 個交易日'), columns);
    const dates = root.querySelector('[data-v2-date]');
    dates.parentElement.hidden = daily.length <= 5;
    dates.replaceChildren(...daily.map((row, index) => Object.assign(node('option', row.day), {value: index})));
    if(root.querySelector('[data-v2-panel="changes"]').hidden) { dayDetail(root,state); return; }
    const heat = root.querySelector('[data-v2-heat]');
    const n = Math.min(5, daily.length);
    const start = Math.min(state.heatOffset, daily.length - n);
    const period = daily.slice(start, start + n).reverse();
    const fundTotals = new Map();
    daily.forEach(row => Object.entries(row.deltas).forEach(([fund, value]) =>
      fundTotals.set(fund, (fundTotals.get(fund) || 0) + Math.abs(value))));
    const onlyChanged=root.querySelector('[data-etf-changed]').checked;
    const funds = [...new Set([...fundTotals.keys(), ...state.holders])]
      .filter(fund => fundTotals.get(fund) > 0 || (!onlyChanged && state.holders.includes(fund)))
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
    const legend=node('p','紅 增持 · 綠 減持 · 斜線 不可比 · 0 無變動','lookup-heat-legend');
    heat.replaceChildren(legend);
    if(daily.length>n) heat.append(nav);
    const table = node('table', '');
    const header = table.createTHead().insertRow();
    const fundHeading=node('th','主動 ETF');
    fundHeading.scope='col';header.append(fundHeading);
    for (const row of period) {
      const heading = node('th', '');
      heading.scope = 'col';
      const button=node('button',row.day.slice(5).replace('-','/'),'lookup-heat-date');
      button.type='button';button.dataset.v2Day=daily.indexOf(row);
      button.setAttribute('aria-label','查看 '+row.day+' 全部 ETF');
      heading.append(button);
      header.append(heading);
    }
    const body = table.createTBody();
    for (const fund of funds) {
      const row = body.insertRow();
      const label = node('th', '');
      label.append(node('strong',fund),node('small',state.funds[fund]));
      label.scope = 'row'; row.append(label);
      for (const day of period) {
        const value = day.deltas[fund];
        const button = node('button', value == null ? '—' : (value > 0 ? '+' : '')+number(value/1000), tone(value));
        button.type = 'button';
        button.dataset.v2Day = daily.indexOf(day);
        button.dataset.etfHeatFund = fund;
        button.setAttribute('aria-label', day.day + ' ' + state.funds[fund] + ' ' + lots(value));
        row.insertCell().append(button);
      }
    }
    const viewport=node('div','','lookup-heat-scroll');
    viewport.setAttribute('tabindex','0');
    viewport.setAttribute('role','region');
    viewport.setAttribute('aria-label','持股異動矩陣，可橫向滑動');
    viewport.append(table);
    heat.append(funds.length ? viewport : node('p', '這段期間沒有可比的持股異動。'));
    dayDetail(root, state);
    timeline(root,state);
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
    const state = {...JSON.parse(root.dataset.v2Data), range:5, selected:0, heatOffset:0, metric:'shares', basis:'raw', plot:'absolute'};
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
      const activeTab = root.querySelector('.lookup-view-switch [aria-pressed="true"]');
      if (activeTab?.dataset.v2Tab === tab) return;
      root.querySelectorAll('.lookup-view-switch [data-v2-tab]').forEach(item => item.setAttribute('aria-pressed', String(item.dataset.v2Tab === tab)));
      root.querySelectorAll('[data-v2-panel]').forEach(panel => { panel.hidden = panel.dataset.v2Panel !== tab; });
      root.querySelector('[data-v2-shared]').hidden = !['overview','changes'].includes(tab);
      if(tab==='changes') charts(root,state);
      else plot(root,state);
    } else if (button?.dataset.v2Range) {
      if (state.range === Number(button.dataset.v2Range)) return;
      state.range = Number(button.dataset.v2Range);
      state.selected = state.heatOffset = 0;
      state.fund=undefined;
      root.querySelectorAll('[data-v2-range]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
      charts(root,state);
    } else if (button?.hasAttribute('data-v2-day')) {
      state.selected = Number(button.dataset.v2Day);
      state.fund = button.dataset.etfHeatFund;
      const next=Math.floor(state.selected/5)*5;
      if (!state.fund && state.range>5 && state.heatOffset!==next) { state.heatOffset=next; charts(root,state); }
      else dayDetail(root,state);
    } else if (button?.hasAttribute('data-v2-heat')) {
      state.heatOffset = Number(button.dataset.v2Heat);
      charts(root,state);
    } else if (button?.hasAttribute('data-v2-more')) {
      const open = button.getAttribute('aria-expanded') !== 'true';
      button.setAttribute('aria-expanded', String(open));
      button.textContent = open ? '收合清單' : '查看全部 ' + button.previousElementSibling.children.length + ' 檔';
      rank(root);
    } else if (button?.hasAttribute('data-etf-fullscreen')) {
      const card=button.closest('.lookup-card');
      const open=card.classList.toggle('etf-plot-fullscreen');
      button.textContent=open?'關閉全螢幕':'全螢幕';
      button.setAttribute('aria-pressed',String(open));
      plot(root,state);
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
    const state=states.get(root);
    if (event.target.matches('[data-etf-metric],[data-etf-basis],[data-etf-changed]')) {
      state.metric=root.querySelector('[data-etf-metric]').value;
      state.basis=root.querySelector('[data-etf-basis]').value;
      if(state.metric==='weight' && state.basis==='adjusted') {
        state.basis='raw'; root.querySelector('[data-etf-basis]').value='raw';
      }
      charts(root,state);
    }
    if(event.target.matches('[data-etf-plot]')) { state.plot=event.target.value; plot(root,state); }
    if(event.target.matches('[data-etf-series]')) plot(root,state);
    if(event.target.matches('[data-etf-event-date],[data-etf-event-fund],[data-etf-event-kind],[data-etf-event-strength]')) timeline(root,state);
    if (event.target.matches('[data-v2-date]')) {
      state.selected = Number(event.target.value);
      state.fund=undefined; state.heatOffset=Math.floor(state.selected/5)*5;
      charts(root, state);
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
    const spot = button.getBoundingClientRect();
    button.disabled = true;
    try {
      const response = await fetch(form.action, {method:'POST', body:payload, headers:{'X-Requested-With':'XMLHttpRequest'}});
      if (!response.ok || response.redirected) throw new Error('favorite');
      const {saved} = await response.json();
      button.value = saved ? '0' : '1';
      button.textContent = saved ? '★ 已收藏' : '☆ 收藏';
      feedback.textContent = saved ? '已加入自選股，有消息會出現在通知台。' : '已移出自選股。';
      if (saved) {
        const name = form.closest('.lookup-title').querySelector('h3').textContent.replace(/^\S+\s+/, '');
        import('/static/notice-fly.js?v=2').then(motion => motion.fly(spot, name, '自選股消息')).catch(() => {});
      }
      document.dispatchEvent(new CustomEvent('stockbot:noticeschanged'));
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
