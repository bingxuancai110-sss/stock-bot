/* 排行榜加入／退出成功的動畫。伺服器在表單送出成功的那一頁放一個 #lb-cheer，讀完就拿掉，不會重播。 */
(function () {
  'use strict';
  var mark = document.getElementById('lb-cheer');
  if (!mark) return;
  var kind = mark.dataset.kind, name = mark.dataset.name || '', need = Number(mark.dataset.need) || 3;
  mark.remove();
  if (typeof HTMLDialogElement !== 'function') return;   // 上方的文字訊息仍在
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var OUT = 'cubic-bezier(.22,.8,.26,1)', SPRING = 'cubic-bezier(.2,1.2,.35,1)', IN = 'cubic-bezier(.45,.05,.3,1)';
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function badge() {
    var pill = el('div', 'lbc-badge');
    pill.append(el('i', '', Array.from(name)[0] || '我'), el('b', '', name || '我'));
    return pill;
  }
  function play(node, frames, ms, delay, easing) {
    if (!still && node.animate) node.animate(frames, { duration: ms, delay: delay || 0, easing: easing || OUT, fill: 'backwards' });
  }
  function draw(svg, delay) {
    svg.querySelectorAll('circle,path').forEach(function (line, i) {
      var length = line.getTotalLength();
      play(line, [{ strokeDasharray: '0 ' + length, opacity: 0 }, { opacity: 1, offset: .05 }, { strokeDasharray: length + ' ' + length }], i ? 280 : 420, delay + i * 320);
    });
  }

  var join = kind === 'join';
  var box = el('dialog', 'lbc lbc-' + kind);
  box.setAttribute('aria-labelledby', 'lbc-title');
  var scene = el('div', 'lbc-scene'); scene.setAttribute('aria-hidden', 'true');
  var title = el('h2', '', join ? '加入成功' : '已退出排行榜'); title.id = 'lbc-title';
  var text = el('p', '', join ? '先排隊觀察，累積 ' + need + ' 筆每日紀錄就進正式名次。' : '成績已從榜上移除，想回來隨時能再加入。');
  var done = el('button', 'lbc-done', join ? '看排行榜' : '知道了'); done.type = 'button';
  var card = el('div', 'lbc-card');
  card.append(scene, title, text);

  if (join) {
    // 三座頒獎台長出來，名牌從上面掉到台前，彩紙從台上噴開。
    var podium = el('div', 'lbc-podium'), blocks = ['2', '1', '3'].map(function (place) {
      var block = el('span', 'lbc-block lbc-p' + place, place);
      podium.append(block);
      return block;
    });
    var me = badge(), line = el('div', 'lbc-line');
    scene.append(podium, line, me);
    var dots = el('div', 'lbc-dots');
    for (var d = 0; d < need; d++) dots.append(el('i'));
    var label = el('small', '', '每日紀錄');
    dots.append(label);
    card.append(dots);
  } else {
    // 自己的名牌滑出榜單，下面那一列補上來。
    var rows = [el('div', 'lbc-row'), el('div', 'lbc-slot'), el('div', 'lbc-row lbc-below')];
    var mine = badge();
    rows[1].append(mine);
    var ok = el('div', 'lbc-check');
    ok.innerHTML = '<svg viewBox="0 0 48 48"><circle cx="24" cy="24" r="21"/><path d="M14.5 24.8l6.6 6.7 12.6-14"/></svg>';
    scene.append(rows[0], rows[1], rows[2], ok);
  }
  card.append(done);
  box.append(card);
  document.body.append(box);

  function shut() { if (window.StockBotMotion) window.StockBotMotion.close(box); else box.close(); }
  done.addEventListener('click', shut);
  box.addEventListener('click', function (event) { if (event.target === box) shut(); });
  box.addEventListener('close', function () { box.remove(); });
  box.showModal();
  done.focus({ preventScroll: true });

  play(box, [{ opacity: 0, transform: 'translateY(24px) scale(.94)' }, { opacity: 1, transform: 'none' }], 420);
  if (join) {
    [[blocks[0], 200], [blocks[1], 360], [blocks[2], 520]].forEach(function (item) {
      play(item[0], [{ transform: 'scaleY(0)' }, { transform: 'scaleY(1)' }], 420, item[1], SPRING);
    });
    play(line, [{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }], 420, 500);
    play(me, [
      { translate: '0 -190px', scale: '1', opacity: 0, easing: IN },
      { translate: '0 -130px', opacity: 1, offset: .18, easing: IN },
      { translate: '0 0', scale: '1 1', offset: .62 },
      { translate: '0 0', scale: '1.14 .82', offset: .72 },
      { translate: '0 -16px', scale: '.97 1.04', offset: .86 },
      { translate: '0 0', scale: '1 1' }], 900, 760, 'linear');
    if (!still) {
      var tints = ['#f2b63c', '#d93a3a', '#4f8fd9', '#12905e', '#7a62d8'];
      for (var i = 0; i < 44; i++) {
        var bit = el('i', 'lbc-bit'), side = i % 2 ? 1 : -1, x = side * (24 + (i * 53 % 131)), y = -(34 + (i * 29 % 97));
        bit.style.background = tints[i % tints.length];
        if (i % 3 === 0) bit.style.borderRadius = '50%';
        scene.append(bit);
        bit.animate([
          { transform: 'translate(0,0) scale(.4)', opacity: 0 },
          { transform: 'translate(0,0) scale(1)', opacity: 1, offset: .03, easing: OUT },
          { transform: 'translate(' + x + 'px,' + y + 'px) rotate(' + i * 47 + 'deg)', opacity: 1, offset: .42, easing: IN },
          { transform: 'translate(' + x * 1.18 + 'px,' + (y + 170) + 'px) rotate(' + i * 101 + 'deg)', opacity: 0 }], { duration: 1500, delay: 1300 + i % 5 * 30, fill: 'both' });
      }
      setTimeout(function () { scene.querySelectorAll('.lbc-bit').forEach(function (node) { node.remove(); }); }, 3200);
    }
    play(title, [{ opacity: 0, translate: '0 14px', scale: '.8' }, { opacity: 1, translate: '0 0', scale: '1' }], 420, 1350, SPRING);
    play(text, [{ opacity: 0, translate: '0 10px' }, { opacity: 1, translate: '0 0' }], 420, 1500);
    dots.querySelectorAll('i').forEach(function (dot, i) { play(dot, [{ scale: '0' }, { scale: '1' }], 280, 1680 + i * 140, SPRING); });
  } else {
    play(mine, [
      { translate: '0 0', rotate: '0deg', opacity: 1, easing: OUT },
      { translate: '-16px 0', rotate: '-2deg', opacity: 1, offset: .28, easing: IN },
      { translate: '120% 0', rotate: '9deg', opacity: 0 }], 800, 520, 'linear');
    mine.style.opacity = '0';
    // 名牌走掉之後，空格收起來。
    if (still) { rows[1].style.display = 'none'; } else {
      rows[1].animate([{ height: '46px', marginBottom: '10px' }, { height: '0px', marginBottom: '0px' }], { duration: 420, delay: 1240, easing: IN, fill: 'forwards' });
    }
    play(ok, [{ opacity: 0, scale: '.6' }, { opacity: 1, scale: '1' }], 420, 1500, SPRING);
    draw(ok.querySelector('svg'), 1550);
    play(title, [{ opacity: 0, translate: '0 10px' }, { opacity: 1, translate: '0 0' }], 420, 1500);
    play(text, [{ opacity: 0, translate: '0 10px' }, { opacity: 1, translate: '0 0' }], 420, 1620);
  }
})();
