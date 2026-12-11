(() => {
  const rootFor = target => target.closest('.active-etf');
  document.addEventListener('stockbot:pagecontentready', () => {
    const id = window.location.hash.slice(1);
    if (!id.startsWith('etf-signal-')) return;
    requestAnimationFrame(() => document.getElementById(id)?.scrollIntoView({block: 'start'}));
  });
  function filter(root) {
    const rows = [...root.querySelectorAll('[data-etf-row]')];
    if (!rows.length) return;
    const query = root.querySelector('[data-etf-search]').value.trim().toUpperCase();
    const kind = root.querySelector('[data-etf-filter]').value;
    const sort = root.querySelector('[data-etf-sort]').value;
    const asc = root.querySelector('[data-etf-direction]').getAttribute('aria-pressed') === 'true';
    const key = 'etf' + sort[0].toUpperCase() + sort.slice(1);
    rows.sort((a, b) => {
      const left = a.dataset[key], right = b.dataset[key];
      if (!left || !right) return Number(!left) - Number(!right);
      return (Number(left) - Number(right)) * (asc ? 1 : -1);
    });
    let shown = 0;
    for (const row of rows) {
      row.hidden = (kind && row.dataset.etfKind !== kind) ||
        (query && !row.querySelector('[data-etf-name]').textContent.toUpperCase().includes(query));
      if (!row.hidden) shown += 1;
      row.parentNode.append(row);
    }
    root.querySelector('[data-etf-empty]').hidden = shown > 0;
    const count = root.querySelector('[data-etf-result-count]');
    if (count) count.textContent = `${shown} 檔`;
  }
  document.addEventListener('input', event => {
    if (event.target.matches('[data-etf-search]')) filter(rootFor(event.target));
  });
  document.addEventListener('change', event => {
    const target = event.target;
    if (target.matches('[data-etf-sort],[data-etf-filter]')) filter(rootFor(target));
  });
  document.addEventListener('click', event => {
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
      const root = rootFor(changeButton);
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
