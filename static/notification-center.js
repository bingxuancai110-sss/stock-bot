(function () {
  'use strict';

  let latestIds = [];
  let temporarySeen = new Set();
  let knownScope, arrivals = new Set(), arrivalObserver;

  let activeLeaderboardPanel, leaderboardObserver, leaderboardMotion;

  function clearLeaderboardMotion() {
    leaderboardObserver?.disconnect();
    leaderboardMotion?.cancel();
    activeLeaderboardPanel = null;
  }

  function highlightLeaderboard(panel) {
    if (activeLeaderboardPanel === panel) return;
    clearLeaderboardMotion();
    activeLeaderboardPanel = panel;
    const card = panel?.dataset.page === '1' && panel.querySelector('[data-notice-id]');
    if (!card?.animate || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    function play() {
      leaderboardObserver?.disconnect();
      if (!card.isConnected || panel.hidden || document.hidden) return;
      leaderboardMotion = card.animate([
        {boxShadow:'inset 0 0 0 0 transparent'},
        {boxShadow:'inset 0 0 0 2px rgba(56,116,152,.63)', offset:.28},
        {boxShadow:'inset 0 0 0 0 transparent'}
      ], {duration:580, easing:'ease-out'});
    }
    const anchor = card.querySelector('.notice-card-meta') || card;
    if ('IntersectionObserver' in window) {
      leaderboardObserver = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting && entry.intersectionRatio >= .6)) play();
      }, {threshold:.6, rootMargin:'-84px 0px -76px'});
      leaderboardObserver.observe(anchor);
    } else {
      play();
    }
  }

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
    const center = document.querySelector('#app-page-content .notice-center[data-notice-ids]');
    if (center) {
      const panels = Array.from(center.querySelectorAll('[data-notice-panel]'));
      center.querySelectorAll('[data-notice-tab]').forEach(tab => {
        const panel = panels.find(item => item.dataset.noticePanel === tab.dataset.noticeTab);
        tab.dataset.unread = String(panel && fromElement(panel).some(id => !seenIds.has(id)));
      });
      const mark = center.querySelector('.notice-mark-all');
      if (mark) mark.hidden = !unread;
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
      const leaderboard = center.querySelector('[data-notice-panel="leaderboard"]:not([hidden])');
      highlightLeaderboard(leaderboard);
      if (leaderboard) arrivalObserver?.disconnect();
      else animateNewNotices(center);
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
    clearLeaderboardMotion();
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

  // Delegation also covers notification views inserted by the app shell.
  document.addEventListener('click', function (event) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const mark = event.target.closest?.('.notice-mark-all');
    if (mark) {
      event.preventDefault();
      event.stopImmediatePropagation();
      const ids = fromElement(mark.closest('.notice-center'));
      updateBell(ids, ids);
      return;
    }
    const link = event.target.closest?.('a[data-notice-tab]');
    if (!link) return;
    const center = link.closest('.notice-center');
    const panels = Array.from(center.querySelectorAll('[data-notice-panel]'));
    const selected = panels.find(panel => panel.dataset.noticePanel === link.dataset.noticeTab);
    if (!selected) return;

    event.preventDefault();
    event.stopImmediatePropagation();
    center.querySelectorAll('[data-notice-tab]').forEach(tab => {
      if (tab === link) tab.setAttribute('aria-current', 'page');
      else tab.removeAttribute('aria-current');
    });
    const switched = selected.hidden;
    panels.forEach(panel => { panel.hidden = panel !== selected; });
    markOpened();
    if (switched && selected.dataset.noticePanel !== 'leaderboard') window.StockBotDashboardMotion?.fade(selected);
    center.querySelector('[data-notice-count]').textContent = '本分類 ' + selected.dataset.count + ' 筆';

    const url = new URL(link.href);
    if (selected.dataset.page !== '1') url.searchParams.set('page', selected.dataset.page);
    history.replaceState(history.state, '', url.href);
    url.searchParams.delete('page');
    url.searchParams.set('refresh', '1');
    center.querySelector('.notice-refresh').href = url.href;
  }, true);
}());
