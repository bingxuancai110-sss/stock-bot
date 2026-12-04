(() => {
  const page = document.getElementById('leaderboard-page');
  const sheet = page?.querySelector('.lb-sheet');
  if (!sheet || typeof sheet.showModal !== 'function' || sheet.dataset.ready) return;

  const title = sheet.querySelector('#lb-sheet-title');
  const context = sheet.querySelector('[data-lb-context]');
  const jumps = sheet.querySelector('.lb-sheet-jumps');
  const body = sheet.querySelector('.lb-sheet-body');
  const close = sheet.querySelector('button');
  let source;

  function restoreMember() {
    if (!source) return;
    const { row, trigger, content } = source;
    source = null;
    row.append(content);
    trigger.focus({ preventScroll: true });
  }

  function closeSheet() {
    sheet.close();
    restoreMember();
  }

  sheet.dataset.ready = 'true';
  page.querySelectorAll('.lb-member-trigger').forEach(trigger => {
    trigger.setAttribute('aria-haspopup', 'dialog');
  });

  page.addEventListener('click', event => {
    const trigger = event.target.closest('.lb-member-trigger');
    if (!trigger || sheet.open) return;

    const row = trigger.parentElement;
    const content = row.querySelector('.lb-member-detail');
    if (!content) return;

    title.textContent = trigger.querySelector('.lb-name b').textContent;
    const label = trigger.querySelector('.lb-participant')?.textContent;
    const period = page.querySelector('#rankTabs .on')?.textContent.trim();
    context.textContent = [period, label].filter(Boolean).join(' · ');

    try {
      sheet.showModal();
    } catch {
      // Native row disclosure remains available on browsers without modal support.
      return;
    }
    event.preventDefault();
    source = { row, trigger, content };
    row.open = false;
    body.append(content);
    jumps.hidden = !content.querySelector('.lb-strategy');
    body.scrollTop = 0;
  });

  jumps.addEventListener('click', event => {
    const button = event.target.closest('[data-lb-jump]');
    if (!button) return;
    const section = body.querySelector(button.dataset.lbJump);
    if (!section) return;
    if (section.matches('details')) section.open = true;
    body.scrollTo({
      top: body.scrollTop + section.getBoundingClientRect().top - body.getBoundingClientRect().top,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
    });
  });

  close.addEventListener('click', event => {
    event.preventDefault();
    closeSheet();
  });

  sheet.addEventListener('cancel', event => {
    event.preventDefault();
    closeSheet();
  });

  sheet.addEventListener('click', event => {
    if (event.target === sheet) closeSheet();
  });

  sheet.addEventListener('close', () => {
    if (!sheet.open) restoreMember();
  });
})();

(() => {
  const page = document.getElementById('leaderboard-page');
  const tabs = page?.querySelector('#rankTabs');
  if (!tabs || tabs.dataset.rankRiseReady) return;
  tabs.dataset.rankRiseReady = 'true';

  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let observer;
  let currentPeriod;
  let cleanup = () => {};

  function rise(row) {
    const previous = Number(row.dataset.lbPrevious);
    const place = Number(row.dataset.place);
    const rows = Array.from(row.parentElement.querySelectorAll('.lb-member'));
    const index = rows.indexOf(row);
    const crossed = rows.slice(index + 1, previous);
    const origin = rows[previous - 1] || rows.at(-1);
    const bounds = row.getBoundingClientRect();
    const start = Math.max(bounds.height, origin.getBoundingClientRect().top - bounds.top);
    const lift = Math.min(start, Math.max(bounds.height, window.innerHeight - bounds.top - 55));
    const duration = 760;
    const timings = {duration, easing: 'cubic-bezier(.23,.76,.28,1)'};

    const label = document.createElement('span');
    label.className = 'lb-rise-label';
    label.setAttribute('aria-hidden', 'true');
    label.textContent = '#' + previous + ' → #' + place;
    row.querySelector('.lb-member-trigger').append(label);
    row.classList.add('lb-rising');

    const animations = crossed.map((other, offset) =>
      other.animate([
        { transform: 'translateY(' + -bounds.height * .55 + 'px)', opacity: .68 },
        { transform: 'translate(' + (offset % 2 ? -8 : 8) + 'px, 4px)', opacity: .76, offset: .40 },
        { transform: 'translate(0, 0)', opacity: 1 },
      ], timings)
    );
    const lead = row.animate([
      { transform: 'translateY(' + lift + 'px) scale(.985)' },
      { transform: 'translateY(-4px) scale(1.005)', offset: .78 },
      { transform: 'translateY(0) scale(1)' },
    ], timings);
    animations.push(lead);
    cleanup = () => {
      animations.forEach(animation => animation.cancel());
      row.classList.remove('lb-rising');
      label.remove();
    };
    lead.finished.then(cleanup, () => {});
  }

  function playPeriod() {
    const period = tabs.querySelector('.on')?.dataset.board;
    if (!period || period === currentPeriod) return;
    currentPeriod = period;
    observer?.disconnect();
    cleanup();
    const panel = page.querySelector('[data-board-panel="' + period + '"]');
    const row = panel?.querySelector('.lb-member[data-lb-previous]');
    if (!row || motion.matches || typeof row.animate !== 'function') return;

    if (!('IntersectionObserver' in window)) {
      rise(row);
      return;
    }
    observer = new IntersectionObserver((entries, watcher) => {
      if (!page.isConnected) {
        watcher.disconnect();
        return;
      }
      if (!entries.some(entry => entry.isIntersecting)) return;
      watcher.disconnect();
      if (period === currentPeriod && !motion.matches) rise(row);
    }, { threshold: .55, rootMargin: '0px 0px -56px 0px' });
    observer.observe(row);
  }

  tabs.addEventListener('leaderboard:period', playPeriod);
  playPeriod();
})();
