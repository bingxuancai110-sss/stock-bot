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

  // 收完才把明細放回名單，滑下去的途中內容還在。
  function closeSheet() {
    if (window.StockBotMotion) window.StockBotMotion.close(sheet);
    else sheet.close();
  }
  window.StockBotMotion?.attach(sheet, sheet.querySelector('.lb-sheet-header'));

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
    if (row.dataset.podium) {
      // 升上頒獎台：從下面升起來站好，旁邊的人不用讓位。
      const step = row.animate([{translate: '0 90px', opacity: 0}, {translate: '0 0', opacity: 1}],
        {duration: 420, easing: 'cubic-bezier(.2,1.2,.35,1)'});
      cleanup = () => step.cancel();
      return;
    }
    const rows = Array.from(row.parentElement.querySelectorAll('.lb-member'));
    const index = rows.indexOf(row);
    const crossed = rows.slice(index + 1, previous);
    const origin = rows[previous - 1] || rows.at(-1);
    const bounds = row.getBoundingClientRect();
    const start = Math.max(bounds.height, origin.getBoundingClientRect().top - bounds.top);
    const lift = Math.min(start, Math.max(bounds.height, window.innerHeight - bounds.top - 55));
    const duration = 1120;
    const timings = {duration, fill: 'both'};
    const trigger = row.querySelector('.lb-member-trigger');
    const label = document.createElement('span');
    const destination = document.createElement('span');
    const sheen = document.createElement('span');
    label.className = 'lb-rise-label';
    label.setAttribute('aria-hidden', 'true');
    label.textContent = '#' + previous + ' → #' + place;
    destination.className = 'lb-rise-label lb-rise-arrival';
    destination.setAttribute('aria-hidden', 'true');
    destination.textContent = '↑ ' + (previous - place) + ' 名';
    sheen.className = 'lb-rise-sheen';
    sheen.setAttribute('aria-hidden', 'true');
    trigger.append(sheen, label, destination);
    row.classList.add('lb-rising');

    const animations = crossed.map((other, offset) => {
      const side = (offset % 2 ? -1 : 1) * 10;
      return other.animate([
        { transform: 'translate(0, ' + -bounds.height + 'px)', opacity: .78, easing: 'cubic-bezier(.22,.8,.26,1)' },
        { transform: 'translate(' + side + 'px, ' + -bounds.height * .56 + 'px)', opacity: .63, offset: .24, easing: 'cubic-bezier(.22,.8,.26,1)' },
        { transform: 'translate(' + side / 3 + 'px, 2px)', opacity: .88, offset: .54, easing: 'cubic-bezier(.45,.05,.3,1)' },
        { transform: 'translate(0, 0)', opacity: 1, offset: .69 },
        { transform: 'translate(0, 0)', opacity: 1 },
      ], timings);
    });
    const launch = 'translateY(' + lift + 'px) scale(.982)';
    const lead = row.animate([
      { transform: launch },
      { transform: launch, offset: .11, easing: 'cubic-bezier(.22,.8,.26,1)' },
      { transform: 'translateY(-5px) scale(1.008)', offset: .58, easing: 'cubic-bezier(.22,.8,.26,1)' },
      { transform: 'translateY(0) scale(1)', offset: .70 },
      { transform: 'translateY(0) scale(1)' },
    ], timings);
    animations.push(lead, label.animate([
      {opacity: 1}, {opacity: 1, offset: .55}, {opacity: 0, offset: .70}, {opacity: 0},
    ], timings), destination.animate([
      {opacity: 0, transform: 'translateY(5px) scale(.9)'},
      {opacity: 0, transform: 'translateY(5px) scale(.9)', offset: .58},
      {opacity: 1, transform: 'translateY(0) scale(1.05)', offset: .72},
      {opacity: 1, transform: 'translateY(0) scale(1)', offset: .88},
      {opacity: 0, transform: 'translateY(-3px) scale(1)'},
    ], timings));
    cleanup = () => {
      animations.forEach(animation => animation.cancel());
      row.classList.remove('lb-rising');
      sheen.remove();
      label.remove();
      destination.remove();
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
  page.addEventListener('click', event => {
    if (event.target.closest('.lb-member-trigger')) cleanup();
  });
  playPeriod();
})();
