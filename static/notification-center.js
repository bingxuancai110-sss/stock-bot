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
        {duration:260,easing:'ease-out'});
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
    }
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
