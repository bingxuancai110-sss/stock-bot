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
