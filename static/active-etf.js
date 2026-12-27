(() => {
  const rootFor = target => target.closest('.active-etf');
  const lookupCache = new Map();
  let lastLookup;
  let lookupRequest;
  async function searchLookup(root, target) {
    if (target.origin !== location.origin) return;
    lookupRequest?.abort();
    const controller = new AbortController();
    lookupRequest = controller;
    const results = root.querySelector('[data-etf-lookup-results]');
    const status = root.querySelector('.lookup-feedback');
    const query = target.searchParams.get('q')?.trim() || '';
    if (!query) return;
    root.querySelector('.lookup-search input[name="q"]').value = query;
    target.searchParams.set('fragment', '1');
    target.searchParams.sort();
    const key = target.search;
    results.setAttribute('aria-busy', 'true');
    try {
      let cached = lookupCache.get(key);
      if (!cached || cached.until <= Date.now()) {
        status.textContent = '查詢中…';
        const response = await fetch(target, {credentials:'same-origin', cache:'no-store', signal:controller.signal});
        if (response.status === 401) throw new Error('session');
        if (!response.ok || response.redirected) throw new Error('request');
        const fragment = document.createElement('template');
        fragment.innerHTML = await response.text();
        const next = fragment.content.querySelector('[data-etf-lookup-results]');
        if (!next) throw new Error('fragment');
        cached = {html: next.innerHTML, until: Date.now() + 300000};
        lookupCache.set(key, cached);
        if (lookupCache.size > 8) lookupCache.delete(lookupCache.keys().next().value);
      }
      if (controller.signal.aborted || !root.isConnected) return;
      results.innerHTML = cached.html;
      status.textContent = '';
      lastLookup = {target, key};
      const refresh = root.querySelector('[data-etf-snapshot-refresh]');
      if (refresh) {
        const url = new URL(refresh.href);
        url.searchParams.set('q', query);
        refresh.href = url.href;
      }
    } catch (error) {
      if (!controller.signal.aborted && root.isConnected) {
        status.textContent = error.message === 'session' ? '登入已失效，請重新登入後查詢。' : '暫時無法查詢，請稍後再試。';
      }
    } finally {
      if (lookupRequest === controller) {
        lookupRequest = null;
        results.removeAttribute('aria-busy');
      }
    }
  }
  document.addEventListener('stockbot:pageleaving', () => lookupRequest?.abort());
  document.addEventListener('stockbot:etflookupfavorite', () => lookupCache.clear());
  document.addEventListener('stockbot:etfsnapshotrefresh', () => {
    lookupRequest?.abort();
    lookupCache.clear();
    lastLookup = null;
  });
  document.addEventListener('submit', event => {
    const form = event.target.closest('form.lookup-search');
    if (!form) return;
    event.preventDefault();
    const target = new URL(form.action);
    new FormData(form).forEach((value, name) => target.searchParams.set(name, value));
    searchLookup(rootFor(form), target);
  });
  document.addEventListener('stockbot:pagecontentready', () => {
    const lookup = document.querySelector('#app-page-content .etf-lookup');
    if (lookup && lastLookup && lookupCache.get(lastLookup.key)?.until > Date.now()) {
      const form = lookup.querySelector('.lookup-search');
      const auth = new FormData(form).get('t') || new URL(form.action).searchParams.get('t');
      if (!form.elements.q.value && auth === lastLookup.target.searchParams.get('t')) {
        searchLookup(lookup, new URL(lastLookup.target));
      }
    }
    const id = window.location.hash.slice(1);
    if (!id.startsWith('etf-signal-')) return;
    requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView({block: 'start'}));
  });
  function filter(root) {
    const rows = [...root.querySelectorAll('[data-etf-row]')];
    if (!rows.length) return;
    const query = root.querySelector('[data-etf-search]').value.trim().toUpperCase();
    const kind = root.querySelector('[data-etf-filter]').value;
    const disclosure = root.querySelector('[data-etf-disclosure-filter]')?.value;
    const favorites = root.querySelector('[data-etf-favorites-filter]')?.checked;
    const sort = root.querySelector('[data-etf-sort]').value;
    const asc = root.querySelector('[data-etf-direction]').getAttribute('aria-pressed') === 'true';
    const key = 'etf' + sort[0].toUpperCase() + sort.slice(1);
    rows.sort((a, b) => {
      const pinned = Number(b.dataset.etfPin || 0) - Number(a.dataset.etfPin || 0);
      if (pinned) return pinned;
      const left = a.dataset[key], right = b.dataset[key];
      if (!left || !right) return Number(!left) - Number(!right);
      return (Number(left) - Number(right)) * (asc ? 1 : -1);
    });
    let shown = 0;
    for (const row of rows) {
      row.hidden = (kind && row.dataset.etfKind !== kind) ||
        (disclosure && row.dataset.etfDisclosed !== disclosure) || (favorites && row.dataset.etfFavorite !== '1') ||
        (query && !row.querySelector('[data-etf-name]').textContent.toUpperCase().includes(query));
      if (!row.hidden) shown += 1;
      row.parentNode.append(row);
    }
    root.querySelector('[data-etf-empty]').hidden = shown > 0;
    const count = root.querySelector('[data-etf-result-count]');
    if (count) count.textContent = `${shown} 檔`;
  }
  function filterLookupHolders(root, expand) {
    const list = root.querySelector('.lookup-holders');
    if (!list) return;
    const scope = root.querySelector('[data-lookup-scope]').value;
    const metric = root.querySelector('[data-lookup-sort]').value;
    list.dataset.lookupMetric = metric;
    const rows = Array.from(list.querySelectorAll('[data-lookup-holder]'));
    const matches = rows.filter(row => scope === 'all' || row.dataset[scope] === 'true');
    matches.sort((a, b) => Number(b.dataset[metric]) - Number(a.dataset[metric]));
    const maximum = Math.max(0, ...matches.map(row => Number(row.dataset[metric]))) || 1;
    for (const row of rows) row.hidden = true;
    matches.forEach((row, index) => {
      row.hidden = !expand && index >= 5;
      row.querySelector('.lookup-weight-track i').style.width = 100 * Number(row.dataset[metric]) / maximum + '%';
      list.append(row);
    });
    const button = root.querySelector('[data-lookup-show-all]');
    button.hidden = matches.length <= 5;
    button.setAttribute('aria-expanded', String(expand));
    button.textContent = expand ? '收合清單' : `查看全部 ${matches.length} 檔`;
    root.querySelector('[data-lookup-no-holders]').hidden = matches.length > 0;
  }
  document.addEventListener('input', event => {
    if (event.target.matches('[data-etf-search]')) filter(rootFor(event.target));
  });
  document.addEventListener('change', event => {
    const target = event.target;
    if (target.matches('[data-etf-sort],[data-etf-filter],[data-etf-disclosure-filter],[data-etf-favorites-filter]')) filter(rootFor(target));
    if (target.matches('[data-lookup-sort],[data-lookup-scope]')) filterLookupHolders(rootFor(target), false);
  });
  document.addEventListener('click', event => {
    const compact = event.target.closest('[data-etf-compact]');
    if (compact) {
      const expanded = compact.getAttribute('aria-expanded') !== 'true';
      compact.setAttribute('aria-expanded', String(expanded));
      compact.textContent = expanded ? '精簡' : '詳細';
      const radar = rootFor(compact);
      radar.classList.toggle('etf2-compact', !expanded);
      if (!expanded) {
        const disclosure = radar.querySelector('[data-etf-disclosure-filter]');
        const favorite = radar.querySelector('[data-etf-favorites-filter]');
        if (disclosure?.value || favorite?.checked) {
          disclosure.value = '';
          favorite.checked = false;
          filter(radar);
        }
      }
      return;
    }
    const lookupView = event.target.closest('[data-lookup-view]');
    if (lookupView) {
      const root = rootFor(lookupView);
      root.querySelectorAll('[data-lookup-view]').forEach(button => button.setAttribute('aria-pressed', String(button === lookupView)));
      root.querySelectorAll('[data-lookup-panel]').forEach(panel => { panel.hidden = panel.dataset.lookupPanel !== lookupView.dataset.lookupView; });
      return;
    }
    const showHolders = event.target.closest('[data-lookup-show-all]');
    if (showHolders) {
      filterLookupHolders(rootFor(showHolders), showHolders.getAttribute('aria-expanded') !== 'true');
      return;
    }
    const lookupMatch = event.target.closest('.lookup-matches a, .lookup-shortcuts a');
    if (lookupMatch && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      searchLookup(rootFor(lookupMatch), new URL(lookupMatch.href));
      return;
    }
    const lookupDay = event.target.closest('[data-lookup-day]');
    if (lookupDay) {
      const root = rootFor(lookupDay);
      const target = root.querySelector('[data-lookup-disclosure="' + lookupDay.dataset.lookupDay + '"]');
      if (target) {
        root.querySelectorAll('[data-lookup-day]').forEach(button => button.setAttribute('aria-pressed', String(button === lookupDay)));
        root.querySelectorAll('[data-lookup-disclosure]').forEach(day => { day.hidden = day !== target; });
      }
      return;
    }
    const holdingsJump = event.target.closest('[data-etf-overview-holdings]');
    if (holdingsJump) {
      rootFor(holdingsJump).querySelector('[data-etf-tab="holdings"]')?.click();
      return;
    }
    const signalChoice = event.target.closest('[data-signal-choice]');
    if (signalChoice) {
      const section = signalChoice.closest('[data-signal-switch]');
      const key = signalChoice.dataset.signalChoice;
      section.querySelectorAll('[data-signal-choice]').forEach(button => {
        if (button.closest('[data-signal-switch]') === section) {
          button.setAttribute('aria-pressed', String(button === signalChoice));
        }
      });
      section.querySelectorAll('[data-signal-panel]').forEach(panel => {
        if (panel.closest('[data-signal-switch]') === section) {
          panel.hidden = panel.dataset.signalPanel !== key;
        }
      });
      return;
    }
    const signalJump = event.target.closest('.signal-jump a[href^="#etf-signal-"]');
    if (signalJump) {
      const target = document.getElementById(signalJump.hash.slice(1));
      if (target?.matches('details')) target.open = true;
    }
    const direction = event.target.closest('[data-etf-direction]');
    if (direction) {
      const asc = direction.getAttribute('aria-pressed') !== 'true';
      direction.setAttribute('aria-pressed', asc);
      direction.textContent = asc ? '低到高' : '高到低';
      filter(rootFor(direction));
    }
    const allocation = event.target.closest('[data-etf-allocation]');
    if (allocation) {
      const root = rootFor(allocation);
      root.querySelectorAll('[data-etf-allocation]').forEach(button => {
        button.setAttribute('aria-pressed', button === allocation);
      });
      root.querySelectorAll('[data-etf-allocation-view]').forEach(view => {
        view.hidden = view.dataset.etfAllocationView !== allocation.dataset.etfAllocation;
      });
      return;
    }
    const changeButton = event.target.closest('[data-etf-change-button]');
    if (changeButton) {
      const root = changeButton.closest('.etf-inline-report, .etf-report');
      if (!root) return;
      const active = changeButton.getAttribute('aria-pressed') !== 'true';
      root.querySelectorAll('[data-etf-change-button]').forEach(button => {
        button.setAttribute('aria-pressed', button === changeButton && active);
      });
      root.querySelectorAll('[data-etf-change]').forEach(row => {
        row.hidden = active && row.dataset.etfChange !== changeButton.dataset.etfChangeButton;
      });
      return;
    }
    const tab = event.target.closest('[data-etf-tab]');
    if (!tab) return;
    const root = rootFor(tab);
    root.querySelectorAll('[data-etf-tab]').forEach(node => node.setAttribute('aria-pressed', node === tab));
    root.querySelectorAll('[data-etf-panel]').forEach(node => {
      node.hidden = node.dataset.etfPanel !== tab.dataset.etfTab;
    });
  });
})();
