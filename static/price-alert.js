/* 個股頁 K 線上的到價提醒：按一下長出一條線，抓著把手上下拖，設好就飄進通知台。
   workbench-kline.js 每次重畫後呼叫 place()，刻度在 data.view；線要放到圖外面時用 data.reach 把範圍撐開。
   只有把手吃得到拖曳，手指放在圖上其他地方照樣捲動頁面。 */
import {fly} from '/static/notice-fly.js?v=2';

const MAX = 3, OUT = 'cubic-bezier(.22,.8,.26,1)', POP = 'cubic-bezier(.2,1.2,.35,1)';
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches || !Element.prototype.animate;
const BELL = '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-2 7-2 9h16c0-2-2-2-2-9M10 21h4"/></svg>';
const GRIP = '<svg viewBox="0 0 12 18" width="12" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 6 6 2.5 9.5 6M2.5 12 6 15.5 9.5 12"/></svg>';
const WORD = {up: '漲到', down: '跌到', '': '停在'};
const text = value => value.toLocaleString('en-US', {minimumFractionDigits: value < 100 ? 2 : 0, maximumFractionDigits: 2});
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const ease = t => 1 - Math.pow(1 - t, 3);

/* 交易所的升降單位；ETF 比較細 */
function step(price, etf) {
  if (etf) return price < 50 ? .01 : .05;
  return price < 10 ? .01 : price < 50 ? .05 : price < 100 ? .1 : price < 500 ? .5 : price < 1000 ? 1 : 5;
}
export function snap(price, etf) {
  const unit = step(price, etf);
  return +(Math.round(price / unit + 1e-7) * unit).toFixed(2);
}

const CSS = `
#stockbot-app #app-page-content #sp-detail .pa-layer{position:relative;height:0;z-index:2;font-variant-numeric:tabular-nums}
#stockbot-app #app-page-content #sp-detail :is(.pa-layer,.pa) [data-side=up]{--tone:var(--up)}#stockbot-app #app-page-content #sp-detail :is(.pa-layer,.pa) [data-side=down]{--tone:var(--down)}#stockbot-app #app-page-content #sp-detail :is(.pa-layer,.pa) [data-side=""]{--tone:var(--soft)}
#stockbot-app #app-page-content #sp-detail .pa-line{position:absolute;left:0;top:0;height:0;border-top:1.5px dashed var(--tone);opacity:.75;pointer-events:none;transform-origin:100% 0}
#stockbot-app #app-page-content #sp-detail .pa-now .pa-line{border-top:2px solid var(--tone);opacity:1}
#stockbot-app #app-page-content #sp-detail .pa-gap{position:absolute;left:0;top:0;background:var(--tone);opacity:.1;pointer-events:none}
#stockbot-app #app-page-content #sp-detail .pa-layer button{appearance:none;position:absolute;left:0;top:0;margin:0!important;border:0!important;font:inherit;cursor:pointer;--sb-feedback-surface:var(--tone);--sb-feedback-ink:var(--on-tone,#fff)}
#stockbot-app #app-page-content #sp-detail .pa-layer button.pa-tag{display:flex!important;align-items:center;justify-content:flex-end;gap:1px;min-width:42px!important;width:auto!important;height:18px!important;min-height:0!important;padding:0 3px 0 2px!important;border-radius:6px!important;background:var(--tone)!important;color:#fff!important;-webkit-text-fill-color:#fff!important;font-size:11px!important;font-weight:700!important;line-height:18px;white-space:nowrap;box-shadow:0 0 0 1.5px var(--card)!important;touch-action:manipulation}
#stockbot-app #app-page-content #sp-detail .pa-tag svg{width:9px;height:9px}#stockbot-app #app-page-content #sp-detail .pa-tag::after{content:"";position:absolute;inset:-13px -4px -13px -14px}
#stockbot-app #app-page-content #sp-detail .pa-layer button.pa-grip{display:flex!important;align-items:center;gap:8px;width:auto!important;min-width:0!important;height:36px!important;min-height:0!important;padding:0 14px 0 11px!important;border-radius:18px!important;background:var(--tone)!important;color:#fff!important;-webkit-text-fill-color:#fff!important;font-size:14px!important;font-weight:700!important;white-space:nowrap;box-shadow:0 0 0 2px var(--card),0 6px 16px rgba(16,40,64,.26)!important;touch-action:none;cursor:ns-resize;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
#stockbot-app #app-page-content #sp-detail .pa-grip::after{content:"";position:absolute;inset:-10px -16px}
#stockbot-app #app-page-content #sp-detail .pa-grip.held{box-shadow:0 0 0 2px var(--card),0 0 0 8px color-mix(in srgb,var(--tone) 22%,transparent),0 8px 20px rgba(16,40,64,.3)!important}
#stockbot-app #app-page-content #sp-detail .pa-grip>:not([aria-hidden=true][style]){pointer-events:none}
#stockbot-app #app-page-content #sp-detail .pa{margin:8px 0 14px;font-variant-numeric:tabular-nums}
#stockbot-app #app-page-content #sp-detail .pa button{appearance:none;margin:0!important;border:0!important;box-shadow:none!important;font:inherit;cursor:pointer;touch-action:manipulation}
#stockbot-app #app-page-content #sp-detail .pa button.pa-new{display:flex!important;align-items:center;justify-content:center;gap:7px;width:100%;min-height:44px!important;border-radius:12px!important;background:var(--tint)!important;color:var(--navy)!important;-webkit-text-fill-color:currentColor!important;font-size:14.5px!important;font-weight:700!important}
#stockbot-app #app-page-content #sp-detail .pa-new svg{width:17px;height:17px}
#stockbot-app #app-page-content #sp-detail .pa-list{display:flex;flex-wrap:wrap;gap:8px}
#stockbot-app #app-page-content #sp-detail .pa button.pa-chip{display:flex!important;align-items:center;gap:7px;width:auto!important;min-height:44px!important;padding:0 14px 0 12px!important;border-radius:12px!important;background:var(--tint)!important;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important;font-size:14px!important;font-weight:700!important}
#stockbot-app #app-page-content #sp-detail .pa-chip svg{color:var(--tone);width:15px;height:15px}#stockbot-app #app-page-content #sp-detail .pa-chip small{font-size:12.5px!important;font-weight:400!important;color:var(--soft)!important}
#stockbot-app #app-page-content #sp-detail .pa-list button.pa-new{flex:0 0 44px;width:44px;padding:0!important;font-size:20px!important}
#stockbot-app #app-page-content #sp-detail .pa-set{display:grid;gap:12px;padding:14px;border-radius:16px;background:var(--tint)}
#stockbot-app #app-page-content #sp-detail .pa-price{display:grid;grid-template-columns:44px minmax(0,1fr) 44px;gap:8px;align-items:center}
#stockbot-app #app-page-content #sp-detail .pa-price button{width:44px;height:44px;min-height:44px!important;padding:0!important;border-radius:50%!important;background:var(--card)!important;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important;font-size:22px!important;line-height:1}
#stockbot-app #app-page-content #sp-detail .pa-price label{display:grid;justify-items:center;margin:0;padding:0;background:none}
#stockbot-app #app-page-content #sp-detail .pa-price label span{font-size:13px;font-weight:700;color:var(--tone)}
#stockbot-app #app-page-content #sp-detail .pa-price input{width:100%;height:44px!important;min-height:0!important;margin:3px 0!important;padding:0!important;border:0!important;border-radius:12px!important;background:var(--card)!important;box-shadow:none!important;text-align:center;font:inherit;font-size:26px!important;font-weight:700!important;color:var(--ink)!important;-webkit-text-fill-color:currentColor!important}
#stockbot-app #app-page-content #sp-detail .pa-price label small{font-size:12.5px!important;color:var(--soft)!important}
#stockbot-app #app-page-content #sp-detail .pa-quick{display:flex;flex-wrap:wrap;gap:6px;justify-content:center}
#stockbot-app #app-page-content #sp-detail .pa-quick button{width:auto!important;min-height:36px!important;height:36px;padding:0 9px!important;border-radius:999px!important;background:var(--card)!important;color:var(--soft)!important;-webkit-text-fill-color:currentColor!important;font-size:12.5px!important;font-weight:400!important;white-space:nowrap}
#stockbot-app #app-page-content #sp-detail .pa-quick button[aria-pressed=true]{color:var(--ink)!important;font-weight:700!important;box-shadow:inset 0 0 0 1.5px var(--navy)!important}
#stockbot-app #app-page-content #sp-detail .pa-do{display:grid;grid-template-columns:1fr 2fr;gap:8px}
#stockbot-app #app-page-content #sp-detail .pa-do button{width:100%;min-height:46px!important;border-radius:12px!important;background:var(--card)!important;color:var(--soft)!important;-webkit-text-fill-color:currentColor!important;font-size:15px!important;font-weight:700!important}
#stockbot-app #app-page-content #sp-detail .pa-do button.pa-ok{background:var(--navy)!important;color:#fff!important;--sb-feedback-surface:var(--navy)!important;--sb-feedback-ink:var(--st-on-accent,#fff)!important}
#stockbot-app #app-page-content #sp-detail .pa-ok:disabled{opacity:.45}
#stockbot-app #app-page-content #sp-detail .pa-note{margin:0!important;font-weight:400!important;font-size:12.5px!important;line-height:1.5;text-align:center;color:var(--soft)!important}
#stockbot-app #app-page-content #sp-detail .pa-list+.pa-note{margin-top:8px!important;text-align:left}#stockbot-app #app-page-content #sp-detail .pa-note a{font-weight:700;color:var(--ink)}
#stockbot-app #app-page-content #sp-detail .pa-note.bad{font-weight:700!important;color:var(--st-warn,#B25E00)!important;font-weight:700}
/* 深色風格會把按鈕底色一律壓平，要在同一層 (sbstyle) 用更具體的選擇器放回來 */
@layer sbstyle{
:root[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #sp-detail :is(.pa-tag,.pa-grip),:root[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #sp-detail .pa-grip span{color:var(--on-tone,#fff)!important;-webkit-text-fill-color:currentColor!important}
:root[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #sp-detail :is(.pa-tag,.pa-grip){background:var(--tone)!important}
:root[data-ui-theme] body:not(.auth-entry-page) #app-page-content#app-page-content #sp-detail .pa-ok{background:var(--navy)!important;color:var(--st-on-accent,#fff)!important;-webkit-text-fill-color:currentColor!important}
:root:is([data-ui-theme=night],[data-ui-theme=neon]) body:not(.auth-entry-page) #app-page-content#app-page-content #sp-detail .pa-layer{--on-tone:#0F161E}
:root:is([data-ui-theme=night],[data-ui-theme=neon]) body:not(.auth-entry-page) #app-page-content#app-page-content #sp-detail .pa-set button:not(.pa-ok):not([aria-pressed=true]){background:var(--card)!important}
}`;

function make(html) {
  const box = document.createElement('div');
  box.innerHTML = html;
  return box.firstElementChild;
}

export function attach(code) {
  const etf = code.startsWith('00');
  const layer = make('<div class="pa-layer"></div>'), panel = make('<div class="pa"></div>');
  layer.appendChild(Object.assign(document.createElement('style'), {textContent: CSS}));
  const tags = new Map();           // 編號 -> {line, tag}
  let data = null, view = null, repaint = null, canvas = null, ownKey = '';
  let items = null, live = false, reach = true, note = '';
  let edit = null;                  // {id, price, typed}
  let parts = null;                 // 編輯中的線、把手、色帶
  let stretching = 0, gliding = 0, drag = null, busy = false;

  const last = () => data.c[data.c.length - 1];
  const yOf = price => view.top + (view.hi - price) / (view.hi - view.lo) * view.height;
  const priceAt = y => view.hi - (y - view.top) / view.height * (view.hi - view.lo);
  const side = price => price > last() ? 'up' : price < last() ? 'down' : '';
  const away = price => {
    const gap = (price / last() - 1) * 100;
    return Math.abs(gap) < .05 ? '就是現在的股價' : (gap > 0 ? '再漲 ' : '再跌 ') + Math.abs(gap).toFixed(1) + '%';
  };

  // ── 圖的上下範圍 ──
  function wanted() {
    let {lo, hi} = view.own;
    const span = hi - lo, room = edit ? span * .1 : span * .05;
    // 太遠的提醒不撐開，免得 K 棒被壓扁，改在圖邊緣放一個小標籤
    (items || []).filter(item => item.id !== edit?.id && item.price > lo * .88 && item.price < hi * 1.12)
      .forEach(item => { lo = Math.min(lo, item.price - room); hi = Math.max(hi, item.price + room); });
    if (edit) {
      const price = clamp(edit.price, last() * .5, last() * 1.6);
      lo = Math.min(lo, price - room); hi = Math.max(hi, price + room);
    }
    return {lo: Math.max(0, lo), hi};
  }

  // 右邊刻度的數字讓開，不要和提醒的價錢疊在一起
  function pin() { data.pins = (items || []).map(item => item.price); }
  function setReach(next) { data.reach = next; repaint(); }

  function stretch() {
    cancelAnimationFrame(stretching);
    if (!view) return;
    pin();
    const from = {lo: view.lo, hi: view.hi}, to = wanted(), start = performance.now();
    if (Math.abs(from.lo - to.lo) + Math.abs(from.hi - to.hi) < (to.hi - to.lo) * .002) { repaint(); return; }
    if (still()) { setReach(to); return; }
    // 縮回來時 data.reach 比原本範圍小也沒關係，draw() 會取大的那個
    const tick = now => {
      const t = ease(clamp((now - start) / 280, 0, 1));
      if (!layer.isConnected) return;
      setReach({lo: from.lo + (to.lo - from.lo) * t, hi: from.hi + (to.hi - from.hi) * t});
      if (t < 1) stretching = requestAnimationFrame(tick);
    };
    stretching = requestAnimationFrame(tick);
  }

  function place(nextCanvas, nextData, paint) {
    const fresh = data !== nextData;
    canvas = nextCanvas; data = nextData; view = nextData.view; repaint = paint;
    if (canvas.previousElementSibling !== layer) canvas.before(layer);
    if (canvas.nextElementSibling !== panel) { canvas.after(panel); render(); }
    const key = view.own.lo + '|' + view.own.hi;
    if (key !== ownKey || fresh) {      // 換了期間或換了一份行情：範圍重新算
      ownKey = key;
      pin();
      const to = wanted();
      data.reach = null;
      if (to.lo !== view.lo || to.hi !== view.hi) { data.reach = to; queueMicrotask(repaint); }
    }
    layout();
  }

  // ── 圖上的線 ──
  function layout() {
    if (!view || !items) return;
    const top = view.top, bottom = view.top + view.height, lastY = yOf(last());
    const shown = items.filter(item => item.id !== edit?.id).map(item => ({item, y: yOf(item.price)}));
    const labels = shown.map(row => ({...row, out: row.y < top ? '↑' : row.y > bottom ? '↓' : '', at: clamp(row.y, top + 4, bottom - 4)}));
    // 右邊的價錢和現價、彼此錯開
    const spread = (list, sign) => list.sort((a, b) => sign * (a.at - b.at)).reduce((edge, row) => (row.at = sign * Math.max(sign * row.at, sign * edge + 20)), lastY - sign);
    spread(labels.filter(row => row.item.price >= last()), -1);
    spread(labels.filter(row => row.item.price < last()), 1);
    labels.forEach(({item, y, out, at}) => {
      let row = tags.get(item.id);
      if (!row) {
        row = {line: make('<div class="pa-line"></div>'), tag: make('<button type="button" class="pa-tag"></button>')};
        row.tag.addEventListener('click', () => start(items.find(other => other.id === item.id)));
        layer.append(row.line, row.tag);
        tags.set(item.id, row);
      }
      row.line.dataset.side = row.tag.dataset.side = item.side;
      row.line.style.width = view.plot + 'px';
      row.line.style.translate = '0 ' + y.toFixed(1) + 'px';
      row.line.hidden = !!out;
      const label = out + text(item.price);
      if (row.label !== label) { row.label = label; row.tag.innerHTML = BELL + label; row.tag.setAttribute('aria-label', WORD[item.side] + ' ' + text(item.price) + ' 的提醒，點一下可以改'); }
      row.tag.style.translate = 'calc(' + (view.plot + view.axis) + 'px - 100%) ' + (at - 9).toFixed(1) + 'px';
    });
    tags.forEach((row, id) => {
      if (shown.some(other => other.item.id === id)) return;
      row.line.remove(); row.tag.remove(); tags.delete(id);
    });
    if (edit && parts) {
      const y = clamp(yOf(edit.price), top - 6, bottom + 6), now = side(edit.price), snapped = levelName(edit.price);
      parts.box.dataset.side = now;
      parts.line.style.width = view.plot + view.axis + 'px';
      parts.line.style.translate = '0 ' + (y - 1).toFixed(1) + 'px';
      parts.gap.style.cssText = 'width:' + view.plot + 'px;height:' + Math.abs(y - lastY).toFixed(1) + 'px;translate:0 ' + Math.min(y, lastY).toFixed(1) + 'px';
      parts.grip.style.translate = 'calc(' + (view.plot / 2).toFixed(1) + 'px - 50%) ' + (y - 18).toFixed(1) + 'px';
      parts.word.textContent = (snapped || WORD[now]) + ' ' + text(edit.price);
      parts.grip.setAttribute('aria-valuenow', edit.price);
      parts.grip.setAttribute('aria-valuetext', WORD[now] + ' ' + text(edit.price) + '，' + away(edit.price));
    }
  }

  const levels = () => [['壓力', data.levels?.resistance], ['支撐', data.levels?.support]].filter(row => row[1]).map(row => [row[0], +row[1]]); // 和圖上寫的同一個數字，不湊檔位
  const levelName = price => levels().find(row => row[1] === price)?.[0];

  // ── 圖下面那塊 ──
  function render() {
    if (!items || !view) return;
    if (!edit) {
      const chips = items.map(item => '<button type="button" class="pa-chip" data-side="' + item.side + '" data-pa-edit="' + item.id + '">' + BELL + WORD[item.side] + ' ' + text(item.price) +
        '<small>' + away(item.price) + '</small></button>').join('');
      panel.innerHTML = chips
        ? '<div class="pa-list">' + chips + (items.length < MAX ? '<button type="button" class="pa-new" data-pa-new aria-label="再設一個價格">＋</button>' : '') + '</div>'
        : '<button type="button" class="pa-new" data-pa-new>' + BELL + '拖一條線，到價通知我</button>';
      const words = make('<p class="pa-note" role="status"></p>');
      if (note) words.textContent = note;
      else if (items.length && !reach) words.innerHTML = '手機通知還沒開，到價只會留在通知台。<a href="/web/settings?s=notify">去開啟 ›</a>';
      if (words.textContent) { words.classList.toggle('bad', !!note); panel.appendChild(words); }
      return;
    }
    const quick = [...levels(), ['+5%', snap(last() * 1.05, etf)], ['−5%', snap(last() * .95, etf)]];
    panel.innerHTML = '<div class="pa-set"><div class="pa-price"><button type="button" data-pa-step="-1" aria-label="低一檔">−</button>' +
      '<label><span></span><input inputmode="decimal" autocomplete="off" enterkeyhint="done" aria-label="到價提醒的價格"><small></small></label>' +
      '<button type="button" data-pa-step="1" aria-label="高一檔">＋</button></div><div class="pa-quick">' +
      quick.map(row => '<button type="button" data-pa-to="' + row[1] + '">' + row[0] + (row[0].includes('%') ? '' : ' ' + text(row[1])) + '</button>').join('') +
      '</div><div class="pa-do"><button type="button" data-pa-' + (edit.id ? 'remove>刪除' : 'cancel>取消') + '</button><button type="button" class="pa-ok" data-pa-save></button></div>' +
      '<p class="pa-note" role="status"></p></div>';
    numbers();
  }

  function numbers() {
    if (!edit || !panel.querySelector('.pa-set')) return;
    const now = side(edit.price), input = panel.querySelector('input'), ok = panel.querySelector('.pa-ok'), words = panel.querySelector('.pa-note');
    panel.querySelector('label').dataset.side = now;
    panel.querySelector('label span').textContent = now ? WORD[now] : '現在的股價';
    panel.querySelector('label small').textContent = away(edit.price);
    if (!edit.typed) input.value = text(edit.price);
    panel.querySelectorAll('[data-pa-to]').forEach(button => button.setAttribute('aria-pressed', String(+button.dataset.paTo === edit.price)));
    const same = edit.id && items.find(item => item.id === edit.id)?.price === edit.price;
    ok.disabled = busy || !now || !(edit.price > 0);
    ok.textContent = busy ? '存檔中…' : same ? '完成' : edit.id ? '改好了' : '設好';
    words.textContent = note || (live ? '盤中每 5 分鐘看一次，通知可能晚幾分鐘' : '盤中每 5 分鐘看一次，股價約慢 20 分鐘');
    words.classList.toggle('bad', !!note);
  }

  function setPrice(price, typed) {
    edit.price = price; edit.typed = !!typed; note = '';
    layout(); numbers();
  }

  // 線滑到新的價格，數字跟著跑
  function glide(price, ms) {
    cancelAnimationFrame(gliding);
    const from = edit.price, start = performance.now();
    if (still()) { setPrice(price); stretch(); return; }
    const mine = edit, first = {lo: view.lo, hi: view.hi};
    edit.price = price;
    const to = wanted();
    edit.price = from;
    cancelAnimationFrame(stretching);
    const tick = now => {
      if (edit !== mine || !layer.isConnected) return;
      const t = ease(clamp((now - start) / ms, 0, 1));
      edit.price = t < 1 ? snap(from + (price - from) * t, etf) : price;
      edit.typed = false;
      data.reach = {lo: first.lo + (to.lo - first.lo) * t, hi: first.hi + (to.hi - first.hi) * t};
      repaint(); numbers();
      if (t < 1) gliding = requestAnimationFrame(tick);
    };
    gliding = requestAnimationFrame(tick);
  }

  // ── 開始、結束 ──
  function start(item) {
    if (busy || !view) return;
    finish();
    edit = {id: item?.id || 0, price: item ? item.price : last()};
    parts = {box: make('<div class="pa-now"><div class="pa-gap"></div><div class="pa-line"></div><button type="button" class="pa-grip" role="slider" aria-label="上下拖動價格" aria-orientation="vertical" data-haptic="none">' + GRIP + '<span></span></button></div>')};
    Object.assign(parts, {gap: parts.box.children[0], line: parts.box.children[1], grip: parts.box.children[2], word: parts.box.querySelector('span')});
    grab(parts.grip);
    window.StockBotHaptics?.dragSurface?.(parts.grip);   // iPhone：拖過一檔震一下
    layer.appendChild(parts.box);
    render(); layout();
    const inner = panel.firstElementChild;
    if (!still()) {
      parts.line.animate([{transform: 'scaleX(0)'}, {transform: 'none'}], {duration: 420, easing: OUT});
      parts.grip.animate([{scale: .5, opacity: 0}, {scale: 1, opacity: 1}], {duration: 280, easing: POP});
      inner.animate([{opacity: 0, transform: 'translateY(-8px)'}, {opacity: 1, transform: 'none'}], {duration: 280, easing: OUT});
    }
    if (item) stretch();
    else glide(suggestion(), 420);
    show();
  }

  // 先放在最近的壓力；太近、太遠或已經設過就放在 +5%
  function suggestion() {
    const taken = price => items.some(item => item.price === price), high = levels().find(row => row[0] === '壓力')?.[1];
    if (high && high > last() * 1.01 && high < last() * 1.12 && !taken(high)) return high;
    let price = snap(last() * 1.05, etf);
    while (taken(price)) price = snap(price + step(price, etf), etf);
    return price;
  }

  // 圖和設定要同時看得到
  function show() {
    const low = panel.getBoundingClientRect().bottom - (innerHeight - 96), high = canvas.getBoundingClientRect().top - 84;
    const move = high < 0 ? high : Math.min(Math.max(0, low), high);
    if (Math.abs(move) > 4) scrollBy({top: move, behavior: still() ? 'auto' : 'smooth'});
  }

  function finish() {
    cancelAnimationFrame(gliding);
    drag = null; note = '';
    const old = parts;
    edit = parts = null;
    if (!old) return;
    if (still()) { old.box.remove(); return; }
    old.box.animate([{opacity: 1}, {opacity: 0}], {duration: 120, fill: 'forwards'}).finished.catch(() => {}).then(() => old.box.remove());
  }

  function send(body) {
    return fetch('/web/api/price-alerts', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({code, ...body})})
      .then(response => response.json()).then(answer => {
        if (!answer.ok) throw Object.assign(new Error(answer.error || ''), {told: !!answer.error});
        document.dispatchEvent(new CustomEvent('stockbot:noticeschanged'));
        return answer;
      });
  }
  const reason = error => error.told ? error.message : '沒有存成功，請再按一次。';

  async function save() {
    if (busy || !edit) return;
    const mine = edit, before = items.find(item => item.id === edit.id);
    if (before && before.price === edit.price) { finish(); render(); stretch(); return; }
    busy = true; numbers();
    try {
      const answer = await send({id: mine.id, price: mine.price});
      busy = false;
      if (!layer.isConnected || edit !== mine) return;
      const spot = parts.grip.getBoundingClientRect();
      items = answer.items; reach = answer.reach;
      const saved = items.find(item => item.id === answer.saved);
      finish(); render(); stretch(); layout();
      const row = saved && tags.get(saved.id);
      if (row && !still()) {
        row.tag.animate([{scale: .4, opacity: 0}, {scale: 1, opacity: 1}], {duration: 420, easing: POP});
        panel.querySelector('[data-pa-edit="' + saved.id + '"]')?.animate([{scale: .8, opacity: 0}, {scale: 1, opacity: 1}], {duration: 280, easing: POP});
      }
      if (saved) fly(spot, answer.name, WORD[saved.side] + ' ' + text(saved.price) + ' 通知我');
    } catch (error) {
      busy = false;
      note = reason(error);
      numbers();
    }
  }

  async function remove() {
    if (busy || !edit) return;
    const gone = items.find(item => item.id === edit.id);
    items = items.filter(item => item !== gone);
    finish(); render(); stretch();
    try {
      await send({id: gone.id, remove: true});
    } catch (error) {
      items = [...items, gone];
      note = '沒有刪成功，請再試一次。';
      if (!edit) { render(); stretch(); }
    }
  }

  // ── 拖曳 ──
  function grab(grip) {
    // 下拉更新在 window 上聽觸控，抓著把手時不要讓它一起動
    ['touchstart', 'touchmove'].forEach(name => grip.addEventListener(name, event => { event.stopPropagation(); if (event.cancelable && event.target === grip) event.preventDefault(); }, {passive: false}));
    grip.addEventListener('pointerdown', event => {
      if (event.button || busy) return;
      cancelAnimationFrame(gliding); cancelAnimationFrame(stretching);
      grip.setPointerCapture(event.pointerId);
      grip.classList.add('held');
      const zero = layer.getBoundingClientRect().top;
      drag = {id: event.pointerId, hand: event.clientY, off: event.clientY - zero - yOf(edit.price), frame: 0};
      event.preventDefault();
      grip.focus({preventScroll: true});
    });
    grip.addEventListener('pointermove', event => {
      if (!drag || event.pointerId !== drag.id) return;
      drag.hand = event.clientY;
      if (!drag.frame) drag.frame = requestAnimationFrame(follow);
    });
    ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(name => grip.addEventListener(name, event => {
      if (!drag || event.pointerId !== drag.id) return;
      cancelAnimationFrame(drag.frame);
      if (name === 'pointerup') { drag.hand = event.clientY; follow(); cancelAnimationFrame(drag.frame); }
      drag = null;
      grip.classList.remove('held');
      if (edit) stretch();
    }));
    grip.addEventListener('keydown', event => {
      const move = {ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1}[event.key];
      if (move) { event.preventDefault(); nudge(move); }
    });
  }

  function follow() {
    if (!drag || !edit) return;
    drag.frame = 0;
    const y = drag.hand - layer.getBoundingClientRect().top - drag.off;
    const top = view.top + 8, bottom = view.top + view.height - 8;
    // 拖到邊緣就把圖的範圍往外推，手停著也會繼續
    const over = y < top ? top - y : y > bottom ? bottom - y : 0;
    if (over) {
      const push = (view.hi - view.lo) * clamp(Math.abs(over) / 4000, .0015, .009);
      const next = {lo: view.lo, hi: view.hi};
      if (over > 0) next.hi = Math.min(last() * 1.4, view.hi + push);
      else next.lo = Math.max(last() * .65, view.lo - push);
      if (next.hi > view.hi || next.lo < view.lo) { setReach(next); drag.frame = requestAnimationFrame(follow); }
    }
    let price = priceAt(clamp(y, top, bottom));
    const magnet = levels().find(row => Math.abs(yOf(row[1]) - y) < 6);    // 靠近支撐、壓力會吸過去
    price = magnet ? magnet[1] : snap(price, etf);
    if (price !== edit.price) { setPrice(price); window.StockBotHaptics?.tick?.(); }
  }

  function nudge(move) {
    const unit = step(move < 0 ? edit.price - .001 : edit.price, etf);
    setPrice(Math.max(unit, snap(edit.price + move * unit, etf)));
    stretch();
  }

  panel.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    const set = button.dataset;
    if ('paNew' in set) start();
    else if (set.paEdit) start(items.find(item => item.id === +set.paEdit));
    else if (!edit || busy) return;
    else if (set.paStep) nudge(+set.paStep);
    else if (set.paTo) glide(+set.paTo, 280);
    else if ('paSave' in set) save();
    else if ('paRemove' in set) remove();
    else if ('paCancel' in set) { finish(); render(); stretch(); }
  });
  panel.addEventListener('input', event => {
    const price = parseFloat(event.target.value.replace(/[,，\s]/g, ''));
    cancelAnimationFrame(gliding);
    if (price > 0) setPrice(price, true);
    else { edit.typed = true; panel.querySelector('.pa-ok').disabled = true; }
  });
  panel.addEventListener('change', () => { if (edit) { if (!levelName(edit.price)) edit.price = snap(edit.price, etf); setPrice(edit.price); stretch(); } });
  panel.addEventListener('keydown', event => { if (event.key === 'Enter' && event.target.matches('input')) event.target.blur(); });

  fetch('/web/api/price-alerts?code=' + encodeURIComponent(code), {credentials: 'same-origin'}).then(response => response.json()).then(answer => {
    if (!answer.ok) return;
    ({items, live, reach} = answer);
    if (!view) return;
    render(); stretch(); layout();
    if (!still()) tags.forEach(row => {
      row.line.animate([{transform: 'scaleX(0)'}, {transform: 'none'}], {duration: 420, easing: OUT});
      row.tag.animate([{scale: .5, opacity: 0}, {scale: 1, opacity: 1}], {duration: 280, easing: POP});
    });
    // 從通知台點進來：直接打開那一條來改
    const asked = items.find(item => item.id === +new URLSearchParams(location.search).get('alert'));
    if (asked) start(asked);
    // 從長按選單的「設到價提醒」進來：直接長出一條新的線
    else if (new URLSearchParams(location.search).get('alert') === 'new' && items.length < MAX) start();
  }).catch(() => {});

  return {place};
}

/* 通知台清單裡的「取消」 */
export async function drop(button) {
  const row = button.closest('.nz-row'), list = row.closest('.nz');
  button.disabled = true;
  try {
    const response = await fetch('/web/api/price-alerts', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: +row.dataset.paId, remove: true})});
    if (!(await response.json()).ok) throw new Error('save');
  } catch (error) {
    button.disabled = false;
    button.textContent = '再試一次';
    return;
  }
  if (!still()) await row.animate([{height: row.offsetHeight + 'px', opacity: 1, overflow: 'hidden'}, {height: 0, opacity: 0, overflow: 'hidden', paddingBlock: 0}], {duration: 200, easing: OUT}).finished.catch(() => {});
  row.remove();
  const left = list.querySelectorAll('.nz-row').length;
  list.querySelector('[data-nz-count]').textContent = left;
  list.querySelector('[data-nz-near]').textContent = '';
  if (!left) list.remove();
}
