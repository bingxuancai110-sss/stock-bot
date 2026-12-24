/* 回顧播放器：全螢幕一頁一頁看，可以隱藏金額、存成圖片。
   由 review-boot.js 需要時才載入；週和月的風格、年度的山也都是抽到才載入。 */
import * as kit from './kit.js?v=1';
import {build} from './pages.js?v=1';

const V = 1, still = matchMedia('(prefers-reduced-motion: reduce)'), DONE = 90;
const NAMES = {week: '本週回顧', month: '月度回顧', year: '年度回顧'};
const CSS = `
.rv{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;margin:0;padding:calc(env(safe-area-inset-top) + 6px) 10px calc(env(safe-area-inset-bottom)*.6 + 8px);border:0;overflow:hidden;color:#fff;background:var(--rv-back,#17212b);box-sizing:border-box;opacity:0;transition:opacity .28s cubic-bezier(.22,.8,.26,1),background-color .28s cubic-bezier(.22,.8,.26,1);-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;touch-action:none}
.rv[open]{display:grid;grid-template-rows:44px minmax(0,1fr) 52px;gap:6px}.rv.is-in{opacity:1}.rv::backdrop{background:#000}
.rv button{border:0;background:none;box-shadow:none;color:#fff;font:inherit;cursor:pointer;-webkit-tap-highlight-color:transparent}.rv button:focus-visible{outline:3px solid #fff;outline-offset:2px}
.rv-top{display:flex;align-items:center;gap:8px;padding-left:4px}.rv-bar{flex:1;display:flex;gap:5px}.rv-bar i{flex:1;height:4px;border-radius:2px;background:#ffffff40}.rv-bar i.on{background:#fff}
.rv button.rv-x{width:44px;height:44px;padding:0;display:grid;place-items:center}.rv .rv-x svg{width:22px;height:22px;flex:none}
.rv-main{position:relative;display:grid;place-items:center;min-height:0;outline:0}.rv-main svg.rv-page,.rv-main canvas{display:block;border-radius:24px;overflow:hidden}
.rv-main text{font-family:Inter,"PingFang TC","Noto Sans TC","Noto Sans CJK TC","Microsoft JhengHei",system-ui,sans-serif}.rv-main text.serif{font-family:"Songti TC","Noto Serif TC","Noto Serif CJK TC",PMingLiU,serif}.rv-main text.pixel{font-family:RvPixel,"PingFang TC",monospace;font-weight:400}
.rv-foot{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:8px}.rv-foot button{min-height:44px;padding:0 14px;border-radius:22px;font-size:15px;font-weight:700;white-space:nowrap}.rv-foot button:disabled{opacity:.5}
.rv-hide{justify-self:start}.rv-next{justify-self:end}.rv .rv-save{background:#ffffff26}.rv .rv-next{background:#fff;color:#17212b}
.rv-say{max-width:280px;font-size:17px;font-weight:700;line-height:1.7;text-align:center}.rv-say button{display:block;margin:16px auto 0;min-height:44px;padding:0 22px;border-radius:22px;background:#fff;color:#17212b;font-weight:800}
@media(prefers-reduced-motion:reduce){.rv{transition:none}}`;

const sleep = ms => new Promise(done => setTimeout(done, ms));
export async function load(id) {
  for (let turn = 0; turn < 8; turn++) {
    const answer = await fetch('/web/api/review?id=' + encodeURIComponent(id), {credentials: 'same-origin', headers: {Accept: 'application/json'}});
    const body = await answer.json();
    if (body.data) return body.data;
    if (!body.retry) throw new Error(body.note || '現在讀不到這份回顧，等一下再試。');
    await sleep(1500);
  }
  throw new Error('資料還在整理，過幾分鐘再打開就有了。');
}

let pixel;
const pixelFont = () => pixel || (pixel = fetch(`/static/review/pixel.woff2?v=${V}`).then(r => r.arrayBuffer()).then(async buffer => {
  document.fonts.add(await new FontFace('RvPixel', buffer.slice(0)).load());
  return btoa(Array.from(new Uint8Array(buffer), n => String.fromCharCode(n)).join(''));
}).catch(() => { pixel = null; return ''; }));

/* 週、月：抽到的那一款，一頁一張圖 */
async function slides(raw) {
  const {default: make} = await import(`./styles/${String(raw.style).padStart(2, '0')}.js?v=${V}`), style = make(kit), d = kit.view(raw);
  const usesPixel = /pixel/.test(JSON.stringify(typeof style.theme === 'function' ? style.theme(d) : style.theme));
  if (usesPixel) await pixelFont();
  const pages = build(style, d);
  let node, step;
  return {
    back: style.backdrop, count: pages.length, w: 390, h: 806,
    show(host, n) {
      host.innerHTML = `<svg class="rv-page" xmlns="http://www.w3.org/2000/svg" viewBox="0 30 390 806" role="img" aria-label="第 ${n + 1} 頁">${pages[n]()}</svg>`;
      node = host.firstChild; step = kit.stage(node);
      // 讀字用：照畫面順序把字唸出來
      node.setAttribute('aria-label', [...node.querySelectorAll('text')].map(t => t.textContent).join('，'));
      return 0;
    },
    draw: t => step(t, t >= DONE),
    async image() {
      step(DONE, true);
      const copy = node.cloneNode(true), font = usesPixel ? await pixelFont() : '';
      copy.setAttribute('width', 1170); copy.setAttribute('height', 2418);
      const css = [...document.querySelector('#rv-css').textContent.matchAll(/\.rv-main (text[^{]*\{[^}]*\})/g)].map(m => m[1]).join('');
      copy.insertAdjacentHTML('afterbegin', `<style>${font ? `@font-face{font-family:RvPixel;src:url(data:font/woff2;base64,${font})}` : ''}${css}</style>`);
      const pic = new Image(1170, 2418);
      pic.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(copy));
      await pic.decode();
      const canvas = document.createElement('canvas');
      canvas.width = 1170; canvas.height = 2418;
      canvas.getContext('2d').drawImage(pic, 0, 0, 1170, 2418);
      return canvas;
    },
  };
}
const year = async raw => (await import(`./year.js?v=${V}`)).mount(raw, kit, still.matches);

export async function open(id, ready) {
  if (document.querySelector('.rv')) return;
  if (!document.querySelector('#rv-css')) document.head.insertAdjacentHTML('beforeend', `<style id="rv-css">${CSS}</style>`);
  const box = document.createElement('dialog'), kind = id.split(':')[0];
  box.className = 'rv'; box.setAttribute('aria-label', NAMES[kind]);
  box.innerHTML = `<div class="rv-top"><div class="rv-bar" aria-hidden="true"></div><button class="rv-x" type="button" aria-label="關閉"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M5 5l14 14M19 5L5 19"/></svg></button></div>
    <div class="rv-main" tabindex="-1" autofocus><p class="rv-say" role="status">正在整理${{week: '這週', month: '這個月', year: '這一年'}[kind]}的紀錄…</p></div>
    <div class="rv-foot"><button class="rv-hide" type="button" aria-pressed="false" hidden>隱藏金額</button><button class="rv-save" type="button" hidden>存成圖片</button><button class="rv-next" type="button" hidden>下一頁</button></div>`;
  document.body.append(box);
  const at = name => box.querySelector('.rv-' + name), main = at('main'), bar = at('bar'), next = at('next'), save = at('save'), mask = at('hide');
  let show, page = 0, began = 0, frame = 0, alive = true, paused = 0, masked = window.__stockbotHomePrivacyMasked === true;

  const close = () => {
    if (!alive) return;
    alive = false; cancelAnimationFrame(frame);
    removeEventListener('resize', fit); document.removeEventListener('visibilitychange', nap); removeEventListener('popstate', close);
    box.classList.remove('is-in');
    setTimeout(() => { box.close(); box.remove(); }, still.matches ? 0 : 280);
  };
  const time = () => still.matches ? DONE : (performance.now() - began) / 1000;
  const loop = () => { if (!alive) return; const at = show.draw(time()); if (at != null && at !== page) mark(at); if (!still.matches) frame = requestAnimationFrame(loop); };
  const play = from => { cancelAnimationFrame(frame); began = performance.now() - from * 1000; loop(); };
  const nap = () => { if (document.hidden) { paused = time(); cancelAnimationFrame(frame); } else if (show) play(paused); };
  const fit = () => {
    const view = main.querySelector('svg,canvas');
    if (!view || !show) return;
    const k = Math.min(main.clientWidth / show.w, main.clientHeight / show.h);
    view.style.width = Math.floor(show.w * k) + 'px'; view.style.height = Math.floor(show.h * k) + 'px';
  };
  const mark = n => {
    page = n;
    [...bar.children].forEach((dot, i) => dot.classList.toggle('on', i <= n));
    next.textContent = n === show.count - 1 ? '看完了' : '下一頁';
  };
  const go = (n, from) => {
    if (!show || n < 0) return;
    if (n >= show.count) { close(); return; }
    const start = show.show(main, n);
    mark(n); fit(); play(from ?? start);
  };
  // 年度：還在走路就先跳到下一站，不會漏掉。
  const forward = end => {
    const hop = show && show.hop && !still.matches ? show.hop(time()) : null;
    if (hop != null) play(hop); else if (end || page < show.count - 1) go(page + 1);
  };
  const paintMask = () => { mask.textContent = masked ? '顯示金額' : '隱藏金額'; mask.setAttribute('aria-pressed', masked); kit.hide(masked); };

  at('x').onclick = close; next.onclick = () => forward(true);
  mask.onclick = () => { masked = !masked; paintMask(); go(page, kind === 'year' ? time() : 5); };
  save.onclick = async () => {
    save.disabled = true; save.textContent = '存圖中…';
    try {
      const canvas = await show.image(page), blob = await new Promise(done => canvas.toBlob(done, 'image/png'));
      if (!blob) throw new Error('empty');
      const file = new File([blob], `${NAMES[kind]}-${id.split(':')[1]}-${page + 1}.png`, {type: 'image/png'});
      if (navigator.maxTouchPoints && navigator.canShare && navigator.canShare({files: [file]})) await navigator.share({files: [file]});
      else {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(blob); link.download = file.name; link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      }
      save.textContent = '存成圖片';
    } catch (error) { save.textContent = error.name === 'AbortError' ? '存成圖片' : '再試一次'; }
    save.disabled = false;
  };
  let down = null;
  main.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
  main.addEventListener('pointerup', e => {
    if (!down || !show || e.target.closest('button')) return;
    const dx = e.clientX - down[0], dy = e.clientY - down[1], r = main.getBoundingClientRect(); down = null;
    if (dy > 110 && dy > Math.abs(dx) * 1.5) close();
    else if (Math.abs(dx) > 45) dx < 0 ? forward() : go(page - 1);
    else if (Math.abs(dy) < 20) (e.clientX - r.left) / r.width < .32 ? go(page - 1) : forward();
  });
  box.addEventListener('keydown', e => { if (!show) return; if (e.key === 'ArrowRight') forward(); if (e.key === 'ArrowLeft') go(page - 1); });
  box.addEventListener('cancel', e => { e.preventDefault(); close(); });
  addEventListener('resize', fit); document.addEventListener('visibilitychange', nap); addEventListener('popstate', close);
  box.showModal(); box.offsetWidth; box.classList.add('is-in');

  const start = async () => {
    try {
      const raw = ready || await load(id);
      paintMask();
      show = await (raw.kind === 'year' ? year : slides)(raw);
      if (!alive) return;
      box.style.setProperty('--rv-back', show.back);
      bar.innerHTML = '<i></i>'.repeat(show.count);
      [mask, save, next].forEach(button => { button.hidden = false; });
      go(0);
    } catch (error) {
      if (!alive) return;
      main.innerHTML = `<p class="rv-say" role="alert"></p>`;
      main.firstChild.textContent = /fetch|JSON|load|import/i.test(error.message) ? '現在連不上，請再試一次。' : error.message;
      const again = document.createElement('button');
      again.textContent = '再試一次'; again.onclick = () => { main.firstChild.textContent = '正在整理紀錄…'; start(); };
      main.firstChild.append(again);
    }
  };
  start();
  return new Promise(done => box.addEventListener('close', done, {once: true}));
}
