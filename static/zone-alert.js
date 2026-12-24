/* 「加入通知」：按下去存起來，小卡片飄進右上角的通知台，鈴鐺響一下。
   成本卡片是點開才載入的片段，所以由按鈕自己 import 這支，不必等頁面外框更新。 */
import {fly} from '/static/notice-fly.js?v=2';

function save(code, on) {
  return fetch('/web/api/zone-alert', {method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/json'}, body: JSON.stringify({code, on})})
    .then(r => r.json()).then(body => {
      if (!body.ok) throw new Error(body.error || '');
      document.dispatchEvent(new CustomEvent('stockbot:noticeschanged'));
      return body;
    });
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
  if (on) fly(spot, box.dataset.name, '支撐壓力提醒');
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
  document.querySelectorAll(`.nz-row[data-code="${CSS.escape(code)}"]:not([data-pa-id])`).forEach(item => item.remove());
  const left = list.querySelectorAll('.nz-row').length;
  list.querySelector('[data-nz-count]').textContent = left;
  // 收合那行寫的可能就是剛取消的這檔，下次打開再重算。
  list.querySelector('[data-nz-near]').textContent = '';
  if (!left) list.remove();
}
