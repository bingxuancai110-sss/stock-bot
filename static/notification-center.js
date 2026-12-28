(function () {
  'use strict';

  let latestIds = [];
  let temporarySeen = new Set();
  let knownScope, arrivals = new Set(), arrivalObserver;

  function animateNewNotices(center) {
    arrivalObserver?.disconnect();
    if (!arrivals.size || !("IntersectionObserver" in window)) return;
    arrivalObserver = new IntersectionObserver((entries, observer) => {
      for (const entry of entries) {
        if (!entry.isIntersecting || entry.intersectionRatio < .6) continue;
        observer.unobserve(entry.target);
        const {noticeId} = entry.target.closest("[data-notice-id]").dataset;
        if (arrivals.delete(noticeId)) window.StockBotDashboardMotion?.signal(entry.target);
      }
    }, {threshold:.6, rootMargin:"-84px 0px -70px"});
    center.querySelectorAll("[data-notice-panel]:not([hidden]) [data-notice-id]").forEach(card => {
      const label = card.querySelector(".notice-card-meta");
      if (label && arrivals.has(card.dataset.noticeId)) arrivalObserver.observe(label);
    });
  }

  function updateBell(ids, openedIds = []) {
    const bell = document.querySelector('.app-notice-link[data-notice-scope]');
    const dot = bell?.querySelector('.app-notice-dot');
    if (!dot) return;
    if (knownScope !== bell.dataset.noticeScope) {
      knownScope = bell.dataset.noticeScope;
      arrivals.clear();
      temporarySeen = new Set();
    } else {
      const previousIds = new Set(latestIds);
      for (const id of ids) if (!previousIds.has(id)) arrivals.add(id);
      const available = new Set(ids);
      for (const id of arrivals) if (!available.has(id)) arrivals.delete(id);
    }
    latestIds = ids;
    const key = 'stockbot-notices-seen:' + bell.dataset.noticeScope;
    const seenIds = new Set(temporarySeen);
    try {
      const saved = JSON.parse(localStorage.getItem(key) || '[]');
      if (Array.isArray(saved)) {
        for (const id of saved) seenIds.add(id);
      }
    } catch (_) {}
    // 打開就算看過，但這一次還是要看得出哪幾則是新的。
    if (openedIds.length) document.querySelectorAll('#app-page-content .notice-row[data-ids]').forEach(row => {
      if (row.dataset.ids.split(' ').some(id => !seenIds.has(id))) row.dataset.new = '';
    });
    if (openedIds.some(id => !seenIds.has(id))) {
      const updated = Array.from(new Set([...openedIds, ...seenIds])).slice(0, 1000);
      temporarySeen = new Set(updated);
      try { localStorage.setItem(key, JSON.stringify(updated)); } catch (_) {}
      for (const id of openedIds) seenIds.add(id);
    }
    const unreadCount = ids.reduce((count, id) => count + Number(!seenIds.has(id)), 0);
    const unread = unreadCount > 0;
    const oldCount = dot.dataset.noticeCount;
    dot.dataset.noticeCount = String(unreadCount);
    dot.textContent = unreadCount > 99 ? '99+' : String(unreadCount);
    dot.hidden = !unread;
    bell.setAttribute('aria-label', unread ? '通知台，' + unreadCount + ' 筆未讀通知' : '通知台');
    if (unread && oldCount !== dot.dataset.noticeCount && dot.animate &&
        !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      dot.animate([{transform:'scale(.7)',opacity:.6},{transform:'scale(1.12)'},{transform:'scale(1)',opacity:1}],
        {duration:280,easing:'cubic-bezier(.22,.8,.26,1)'});
    }
  }

  function fromElement(center) {
    return (center.dataset.noticeIds || '').split(' ').filter(Boolean);
  }

  function markOpened() {
    const center = document.querySelector('#app-page-content .notice-center[data-notice-ids]');
    if (center) {
      window.finishPageNavLoader?.();
      const panel = center.querySelector('[data-notice-panel]:not([hidden])');
      const openedIds = panel && !document.hidden ? fromElement(panel) : [];
      updateBell(fromElement(center), openedIds);
      animateNewNotices(center);
      drawZones(center);
      catchUp(center);
    }
  }

  /* 先看到的是上一份內容：背景更新好就換上，有變才動畫面。 */
  let catching;
  const place = item => item.classList.contains('nz') ? (item.classList.contains('nz-price') ? 'price' : item.querySelector('[data-nz-count]') ? 'zone' : 'ahead')
    : item.classList.contains('notice-older') ? 'older'
    : item.closest('.notice-list')?.previousElementSibling?.textContent + item.closest('.notice-row')?.dataset.kind;
  function catchUp(center, waits = [3, 4, 6, 9, 14]) {
    const label = center.querySelector('[data-notice-pending]');
    if (!label || catching === label) return;
    catching = label;
    const {noticePending} = label.dataset;
    const url = new URL('/web/notifications', location.origin);
    for (const key of ['kind', 't']) {
      const value = new URLSearchParams(location.search).get(key);
      if (value) url.searchParams.set(key, value);
    }
    url.searchParams.set('fragment', '1');
    url.searchParams.set('since', noticePending);
    const again = () => {
      const wait = waits.shift();
      if (!wait) { label.textContent = label.textContent.replace('更新中', '暫時更新不到'); return; }
      setTimeout(ask, wait * 1000);
    };
    const ask = () => {
      if (!label.isConnected) return;
      if (document.hidden) { catching = null; return; }      // 回到畫面時 markOpened 會再來
      fetch(url, {credentials:'same-origin', cache:'no-store'})
        .then(response => response.status === 200 ? response.text() : '')
        .then(html => {
          if (!label.isConnected) return;
          const fresh = html && new DOMParser().parseFromString(html, 'text/html').querySelector('.notice-center[data-notice-ids]');
          if (!fresh) { again(); return; }
          label.remove();
          const panel = center.querySelector('[data-notice-panel]'), next = fresh.querySelector('[data-notice-panel]');
          if (panel.dataset.noticeRev === next.dataset.noticeRev) return;
          // 已經展開的、標著新的，換上之後維持原樣。
          const open = new Set([...panel.querySelectorAll('details[open]')].map(place));
          next.querySelectorAll('details').forEach(item => { if (open.has(place(item))) item.open = true; });
          const marked = new Set([...panel.querySelectorAll('.notice-row[data-new]')].flatMap(row => row.dataset.ids.split(' ')));
          next.querySelectorAll('.notice-row[data-ids]').forEach(row => { if (row.dataset.ids.split(' ').some(id => marked.has(id))) row.dataset.new = ''; });
          panel.replaceWith(next);
          center.dataset.noticeIds = fresh.dataset.noticeIds;
          delete center.dataset.zonesDrawn;
          markOpened();
        }).catch(again);
    };
    again();
  }

  /* 「正在幫你看」：把現價放進停損和壓力中間，收合時寫出離得最近的那一檔。
     「正在等 N 個價格」：從設定那時的股價走到目標，走了多少就塗多長。 */
  function drawZones(center) {
    const rows = [...center.querySelectorAll('.nz-row[data-code]')];
    if (!rows.length || center.dataset.zonesDrawn) return;
    center.dataset.zonesDrawn = '1';
    fetch('/web/api/positions/intraday?codes=' + [...new Set(rows.map(row => encodeURIComponent(row.dataset.code)))].join(','), {credentials:'same-origin'})
      .then(response => response.json()).then(({lines}) => {
        const nearest = new Map();
        for (const row of rows) {
          const price = lines?.[row.dataset.code]?.p?.at(-1)?.[1];
          if (!price) continue;
          row.querySelector('[data-nz-now]').textContent = '現價 ' + price.toLocaleString('zh-TW', {minimumFractionDigits:price < 100 ? 2 : 0, maximumFractionDigits:2});
          const list = row.closest('.nz'), run = row.querySelector('.nz-run');
          const closer = (gap, word) => {
            if (gap >= 0 && !(nearest.get(list)?.gap <= gap)) nearest.set(list, {gap, word, name: row.querySelector('b').textContent});
          };
          if (run) {
            const goal = +run.dataset.nzGoal, base = +run.dataset.nzBase;
            run.style.setProperty('--at', Math.min(1, Math.max(0, (price - base) / (goal - base))));
            closer((run.dataset.side === 'up' ? goal - price : price - goal) / price, row.querySelector('.nz-goal').textContent);
            continue;
          }
          const rail = row.querySelector('.nz-rail');
          if (!rail) continue;
          const low = +rail.dataset.nzLow, high = +rail.dataset.nzHigh, dot = rail.firstElementChild;
          dot.style.setProperty('--at', Math.min(100, Math.max(0, (price - low) / (high - low) * 100)));
          dot.hidden = false;
          closer((price - low) / price, '離停損最近');
          closer((high - price) / price, '離壓力最近');
        }
        nearest.forEach((near, list) => { list.querySelector('[data-nz-near]').textContent = `${near.name} ${near.word}，差 ${(near.gap * 100).toFixed(1)}%`; });
      }).catch(() => {});
  }

  window.StockBotNotifications = {
    preview(fragment) {
      // A background preload may complete after the notification page has opened.
      if (document.querySelector('#app-page-content .notice-center[data-notice-ids]')) return;
      const doc = new DOMParser().parseFromString(fragment, 'text/html');
      const center = doc.querySelector('.notice-center[data-notice-ids]');
      if (center) updateBell(fromElement(center));
    }
  };

  document.addEventListener('DOMContentLoaded', markOpened);
  document.addEventListener('stockbot:pagecontentready', markOpened);
  document.addEventListener('stockbot:noticesready', markOpened);
  function closeNotices() {
    arrivalObserver?.disconnect();
  }
  document.addEventListener('stockbot:noticesclosed', closeNotices);
  document.addEventListener('stockbot:pageleaving', closeNotices);
  window.addEventListener('pageshow', markOpened);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) markOpened();
  });
  window.addEventListener('storage', event => {
    if (event.key?.startsWith('stockbot-notices-seen:')) updateBell(latestIds);
  });
}());
