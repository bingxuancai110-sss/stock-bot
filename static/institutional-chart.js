(function () {
  'use strict';

  if (window.StockBotInstitutionalChart) return;

  const labels = {total:'三大法人', foreign:'外資', trust:'投信', dealer:'自營商'};
  const cache = new Map();
  const mounted = new WeakMap();

  function escape(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({
      '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
    })[char]);
  }

  function number(value) {
    return typeof value === 'number' && Number.isFinite(value) ? value : null;
  }

  function signed(value) {
    const rounded = Math.round(value);
    return (rounded > 0 ? '+' : '') + rounded.toLocaleString('zh-TW');
  }

  function lots(value) {
    return value === null ? '—' : signed(value) + ' 張';
  }

  function tone(value) {
    return value > 0 ? 'buy-text' : value < 0 ? 'sell-text' : '';
  }

  function draw(view, rows, mode) {
    const values = rows.map(row => {
      if (mode !== 'total') return number(row[mode]);
      const breakdown = [row.foreign, row.trust, row.dealer].map(number);
      if (breakdown.includes(null)) return number(row.net);
      return breakdown[0] + breakdown[1] + breakdown[2];
    });
    if (!values.some(value => value !== null)) {
      view.innerHTML = '<div class="chips-chart-empty">' + labels[mode] + '暫無法人歷史資料。</div>';
      return;
    }
    const compact = view.clientWidth > 0 && view.clientWidth < 500;
    const width = compact ? 460 : 760;
    const height = compact ? 288 : 350;
    const left = compact ? 52 : 58;
    const right = width - 18;
    const top = 28;
    const bottom = height - 48;
    const zero = (top + bottom) / 2;
    const label = labels[mode];
    const period = '近 ' + rows.length + ' 個交易日';
    const max = Math.max(2, ...values.map(value => Math.abs(value ?? 0)));
    const step = (right - left) / rows.length;
    const barWidth = Math.min(22, step * .58);
    const y = value => zero - (value / max) * (zero - top - 8);
    let svg = '<svg class="chips-vsvg" viewBox="0 0 ' + width + ' ' + height +
      '" role="img" aria-label="' + period + label + '買賣超">';
    for (const tick of [-max, -max / 2, 0, max / 2, max]) {
      const at = y(tick);
      svg += '<line x1="' + left + '" y1="' + at + '" x2="' + right + '" y2="' + at +
        '" class="' + (tick === 0 ? 'zero' : 'grid') + '"/><text x="' + (left - 8) +
        '" y="' + (at + 4) + '" text-anchor="end" class="tick">' + signed(tick) + '</text>';
    }
    svg += '<text x="' + (left + 2) + '" y="' + (top - 8) + '" class="axis-title">買超</text>' +
      '<text x="' + (left + 2) + '" y="' + (bottom + 24) + '" class="axis-title sell">賣超</text>';
    rows.forEach((row, index) => {
      const value = values[index];
      const center = left + (index + .5) * step;
      const day = escape(row.day || '');
      if (value !== null) {
        const barTop = Math.min(y(value), zero);
        const barHeight = Math.max(1, Math.abs(y(value) - zero));
        const kind = value > 0 ? 'buy' : value < 0 ? 'sell' : 'flat';
        svg += '<rect x="' + (center - barWidth / 2).toFixed(1) + '" y="' + barTop.toFixed(1) +
          '" width="' + barWidth.toFixed(1) + '" height="' + barHeight.toFixed(1) +
          '" rx="5" class="' + kind + '"><title>' + day + '　' + label + ' ' + lots(value) + '</title></rect>';
        const last = index === rows.length - 1;
        const large = !compact && Math.abs(value) >= max * .32;
        if (last || large) {
          svg += '<text x="' + center + '" y="' + (value >= 0 ? barTop - 7 : y(value) + 15) +
            '" text-anchor="middle" class="value ' + kind + '">' + signed(value) + '</text>';
        }
      }
      const last = index === rows.length - 1;
      const dateStep = compact ? 4 : 2;
      if (last || (index % dateStep === 0 && index < rows.length - 2)) {
        svg += '<text x="' + center + '" y="' + (height - 17) +
          '" text-anchor="middle" class="date">' + day.slice(5) + '</text>';
      }
    });
    svg += '</svg>';

    const latest = values.at(-1);
    const prior = values.at(-2) ?? null;
    const change = latest !== null && prior !== null ? latest - prior : null;
    view.innerHTML = '<div class="chips-vchart-head"><div><b>' + label + ' · ' + period +
      '</b><small>0 軸以上＝買超（紅）　0 軸以下＝賣超（綠）</small></div><strong class="' +
      tone(latest) + '">最新 ' + lots(latest) + '</strong></div><div class="chips-vchart">' + svg +
      '</div><div class="chips-vchart-summary"><span>最新交易日<b>' +
      escape(rows.at(-1).day) + '</b></span><span>前一交易日<b>' + lots(prior) +
      '</b></span><span>日變化<b class="' + tone(change) + '">' + lots(change) + '</b></span></div>';
  }

  function mount(box, records) {
    if (!records.length) {
      box.innerHTML = '<div class="chips-chart-empty">目前沒有法人歷史資料。</div>';
      return;
    }
    const rows = records.slice(-20);
    box.innerHTML = '<div class="chips-chart-tabs" role="group" aria-label="法人分類">' +
      Object.entries(labels).map(([key,label]) => {
        const active = key === 'total';
        return '<button type="button" class="chips-chart-tab' + (active ? ' active' : '') +
          '" aria-pressed="' + active + '" data-mode="' + key + '">' + label + '</button>';
      }).join('') + '</div><div class="chips-chart-view"></div>';
    const view = box.querySelector('.chips-chart-view');
    const tabs = box.querySelectorAll('.chips-chart-tab');
    tabs.forEach(tab => tab.addEventListener('click', () => {
      tabs.forEach(button => {
        const active = button === tab;
        button.classList.toggle('active', active);
        button.setAttribute('aria-pressed', String(active));
      });
      draw(view, rows, tab.dataset.mode);
    }));
    draw(view, rows, 'total');
  }

  function historyFor(code, url) {
    const cached = cache.get(code);
    if (cached && (cached.expires === null || cached.expires > Date.now())) return cached.result;
    if (!url) {
      url = '/web/api/workbench/strategy-detail?code=' + encodeURIComponent(code) + '&kind=institutional';
      const token = new URLSearchParams(location.search).get('t');
      if (token) url += '&t=' + encodeURIComponent(token);
    }
    const item = {expires:null};
    item.result = fetch(url, {credentials:'same-origin',cache:'no-store'})
      .then(response => {
        if (!response.ok) throw new Error((response.status>=500?'伺服器暫時忙碌，請稍後再試':response.status===401||response.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
        return response.json();
      })
      .then(payload => {
        if (!payload.ok || !Array.isArray(payload.data)) throw new Error('無法讀取法人資料');
        item.expires = Date.now() + 90000;
        return payload.data;
      })
      .catch(error => {
        if (cache.get(code) === item) cache.delete(code);
        throw error;
      });
    cache.delete(code);
    cache.set(code, item);
    if (cache.size > 12) cache.delete(cache.keys().next().value);
    return item.result;
  }

  function load(box, code, url) {
    if (!box || !/^\d{4,6}$/.test(String(code)) || mounted.get(box) === code) return;
    mounted.set(box, code);
    box.setAttribute('aria-busy','true');
    box.innerHTML = '<div class="chips-chart-empty" role="status">正在讀取法人歷史…</div>';
    historyFor(code, url).then(data => {
      if (box.isConnected && mounted.get(box) === code) mount(box, data);
    }).catch(() => {
      if (!box.isConnected || mounted.get(box) !== code) return;
      mounted.delete(box);
      box.innerHTML = '<div class="chips-chart-empty" role="status">法人資料暫時無法取得。 <button type="button" class="chips-chart-tab">重試</button></div>';
      box.querySelector('button').addEventListener('click', () => load(box, code, url));
    }).finally(() => {
      if (!mounted.has(box) || mounted.get(box) === code) box.removeAttribute('aria-busy');
    });
  }

  window.StockBotInstitutionalChart = {load};
  document.addEventListener('toggle', event => {
    const details = event.target;
    if (details.matches?.('[data-chips-code]') && details.open) {
      load(details.querySelector('.chips-inline-chart-body'), details.dataset.chipsCode);
    }
  }, true);
})();
