/* 「加入通知」：按下去存起來，小卡片飄進右上角的通知台，鈴鐺響一下。
   成本卡片是點開才載入的片段，所以由按鈕自己 import 這支，不必等頁面外框更新。 */
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches || !Element.prototype.animate;
const BELL = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-2 7-2 9h16c0-2-2-2-2-9M10 21h4"/></svg>';

function save(code, on) {
  return fetch('/web/api/zone-alert', {method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/json'}, body: JSON.stringify({code, on})})
    .then(r => r.json()).then(body => {
      if (!body.ok) throw new Error(body.error || '');
      document.dispatchEvent(new CustomEvent('stockbot:noticeschanged'));
      return body;
    });
}

/* 所有動畫元件放在最上層，內頁抽屜或對話框開著時也看得到。 */
function stage() {
  const box = document.createElement('div');
  box.setAttribute('aria-hidden', 'true');
  box.style.cssText = 'position:fixed;inset:0;width:auto;height:auto;margin:0;padding:0;border:0;background:none;overflow:hidden;pointer-events:none;z-index:2147483000';
  if ('popover' in box) box.popover = 'manual';
  document.body.appendChild(box);
  if (box.showPopover) try { box.showPopover(); } catch (e) {}
  return box;
}

/* 通知台的位置：頁首鈴鐺看得到就用它，被內頁蓋住就在同一個角落臨時放一顆。 */
function target(box) {
  const link = document.querySelector('.app-notice-link');
  const spot = link && link.getBoundingClientRect();
  if (spot && spot.width && spot.top >= 0 && spot.bottom <= innerHeight) {
    const x = spot.left + spot.width / 2, y = spot.top + spot.height / 2;
    if (link.contains(document.elementFromPoint(x, y))) return {x, y, icon: link.querySelector('svg')};
  }
  const safe = document.createElement('i');
  safe.style.cssText = 'position:absolute;height:env(safe-area-inset-top,0px)';
  box.appendChild(safe);
  const known = spot && spot.width && spot.top >= 0 && spot.bottom < innerHeight / 2;
  const x = known ? spot.left + spot.width / 2 : innerWidth - 38;
  const y = known ? spot.top + spot.height / 2 : safe.getBoundingClientRect().height + 38;
  const bell = document.createElement('div');
  bell.innerHTML = BELL;
  bell.style.cssText = `position:absolute;left:${x - 26}px;top:${y - 26}px;width:52px;height:52px;display:grid;place-items:center;border-radius:50%;background:#fff;color:#18374a;box-shadow:0 6px 22px rgba(16,40,64,.28)`;
  bell.firstChild.style.cssText = 'width:24px;height:24px;transform-origin:50% 12%';
  box.appendChild(bell);
  bell.animate([{opacity: 0, transform: 'scale(.4)'}, {opacity: 1, transform: 'scale(1)'}], {duration: 260, easing: 'cubic-bezier(.2,1.3,.4,1)', fill: 'both'});
  return {x, y, icon: bell.firstChild, bell};
}

function ring(goal, box) {
  const wave = document.createElement('div');
  wave.style.cssText = `position:absolute;left:${goal.x - 22}px;top:${goal.y - 22}px;width:44px;height:44px;border-radius:50%;border:2px solid #2f6f9f`;
  box.appendChild(wave);
  wave.animate([{opacity: .7, transform: 'scale(.6)'}, {opacity: 0, transform: 'scale(1.7)'}], {duration: 560, easing: 'ease-out', fill: 'both'});
  return goal.icon.animate(['0deg', '16deg', '-13deg', '9deg', '-5deg', '0deg'].map(rotate => ({rotate})), {duration: 640, easing: 'ease-out'}).finished;
}

/* 像一張紙片：先浮起來，再一邊左右晃、一邊縮小，沿著弧線飄進鈴鐺。 */
async function fly(from, name) {
  if (still()) return;
  const box = stage();
  try {
    const goal = target(box), start = {x: from.left + from.width / 2, y: from.top + from.height / 2};
    const card = document.createElement('div');
    card.innerHTML = `<span style="display:grid;place-items:center;width:30px;height:30px;border-radius:9px;background:#2f6f9f;color:#fff">${BELL}</span><span style="display:grid;line-height:1.3"><b style="font-size:14px"></b><small style="font-size:12px;color:#556d7e">套牢區提醒</small></span>`;
    card.querySelector('svg').style.cssText = 'width:18px;height:18px';
    card.querySelector('b').textContent = name;
    card.style.cssText = 'position:absolute;left:0;top:0;display:flex;align-items:center;gap:9px;padding:9px 16px 9px 10px;border-radius:14px;background:#fff;color:#18374a;white-space:nowrap;box-shadow:0 10px 30px rgba(16,40,64,.28);will-change:transform';
    box.appendChild(card);
    const w = card.offsetWidth / 2, h = card.offsetHeight / 2, frames = [], steps = 36;
    const bend = {x: Math.min(start.x, goal.x) - innerWidth * .12, y: start.y + (goal.y - start.y) * .45};
    for (let i = 0; i <= steps; i++) {
      const t = i / steps, u = 1 - t, sway = Math.sin(t * Math.PI * 3) * Math.sin(t * Math.PI);
      const x = u * u * start.x + 2 * u * t * bend.x + t * t * goal.x + sway * 16;
      const y = u * u * start.y + 2 * u * t * bend.y + t * t * goal.y;
      const size = t < .12 ? .86 + t * 1.4 : 1.028 - Math.pow((t - .12) / .88, 2.2) * .86;
      frames.push({transform: `translate(${x - w}px,${y - h}px) rotate(${sway * 11}deg) scale(${size})`, opacity: t < .08 ? t / .08 : t > .93 ? (1 - t) / .07 : 1});
    }
    await card.animate(frames, {duration: 1150, easing: 'cubic-bezier(.45,.05,.45,1)', fill: 'both'}).finished;
    await ring(goal, box);
    if (goal.bell) await goal.bell.animate([{opacity: 1}, {opacity: 0, transform: 'scale(.8)'}], {duration: 260, delay: 260, fill: 'both'}).finished;
  } catch (e) {
    /* 換頁或動畫被中斷：提醒已經存好，少看到動畫而已。 */
  } finally {
    box.remove();
  }
}

/* 同一檔的成本卡片可能同時開在兩個地方，一起更新。 */
function show(code, on, note) {
  document.querySelectorAll(`.za[data-code="${CSS.escape(code)}"]`).forEach(box => {
    box.dataset.on = on ? '1' : '0';
    if (note) box.querySelector('.za-note').innerHTML = note;
  });
}

async function change(button, on) {
  const box = button.closest('.za'), code = box.dataset.code;
  if (box.dataset.busy) return;
  box.dataset.busy = '1';
  const spot = button.getBoundingClientRect();
  show(code, on);
  if (on) fly(spot, box.dataset.name);
  try {
    show(code, on, (await save(code, on)).note);
  } catch (e) {
    show(code, !on);
    box.querySelector('.za-note').textContent = e.message && !/fetch|JSON|load/i.test(e.message) ? e.message : '沒有存成功，請再按一次。';
  }
  delete box.dataset.busy;
}

export const add = button => change(button, true);
export const remove = button => change(button, false);

/* 通知台清單裡的「取消」 */
export async function drop(button) {
  const row = button.closest('.nz-row'), list = row.closest('.nz'), code = row.dataset.code;
  button.disabled = true;
  try {
    await save(code, false);
  } catch (e) {
    button.disabled = false;
    button.textContent = '再試一次';
    return;
  }
  document.querySelectorAll(`.nz-row[data-code="${CSS.escape(code)}"]`).forEach(item => item.remove());
  const left = list.querySelectorAll('.nz-row').length;
  list.querySelector('[data-nz-count]').textContent = left;
  if (!left) list.remove();
}
