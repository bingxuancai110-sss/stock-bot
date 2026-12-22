/* 選股工作台「黑馬／雷達」內頁：K 線、副圖、追價位置尺與條件清單。
   數字與判讀全部由 /web/api/workbench/kline 算好，這裡只負責畫。 */
(function () {
  'use strict';

  // 改這支程式時，main.py 的 ?v= 與 WBK_V 要一起加
  const VERSION = 3;
  if (window.StockBotWorkbenchKline?.version === VERSION) return;

  const RANGES = [['1月', 22], ['3月', 60], ['6月', 125]];
  const SUBS = {
    radar: ['MACD', 'KD', 'RSI', '法人', '乖離', 'OBV', 'DMI', 'ATR'],
    blackhorse: ['法人', 'MACD', 'KD', 'RSI', '乖離', 'OBV', 'DMI', 'ATR']
  };
  const MAINS = ['均線', '布林'];
  const LINES = {
    ma: [['ma5', '5日線', 'navy'], ['ma20', '月線', 'amber'], ['ma60', '季線', 'purple']],
    boll: [['bu', '上軌', 'navy'], ['ma20', '中軌（月線）', 'amber'], ['bl', '下軌', 'navy']]
  };
  const linesOf = main => LINES[main === '布林' ? 'boll' : 'ma'];
  const TONES = {up: 'up', season: 'purple', navy: 'navy'};
  const cache = new Map();
  const AXIS = 42, PRICE_H = 214, TOP = 16, VOL_Y = 262, VOL_H = 38, SUB_Y = 328, SUB_H = 50, HEIGHT = 400;

  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[ch]);
  const f1 = value => value.toFixed(1);
  const textWidth = text => Array.from(text).reduce((sum, ch) => sum + (ch.charCodeAt(0) > 255 ? 11 : 6.4), 0);
  const priceText = value => value.toLocaleString('zh-TW', {maximumFractionDigits: 2});

  function niceStep(span) {
    const raw = span / 4, base = Math.pow(10, Math.floor(Math.log10(raw)));
    return [1, 2, 2.5, 5, 10].map(k => k * base).find(k => k >= raw) || base * 10;
  }

  function draw(data, bars, main, sub, fullWidth) {
    const W = Math.max(280, Math.round(fullWidth)), plot = W - AXIS;
    const n = Math.min(bars, data.c.length), start = data.c.length - n, end = data.c.length;
    const idx = Array.from({length: n}, (_, i) => start + i);
    const cw = (plot - 4) / n, body = Math.max(1.4, cw * .68);
    const x = i => 2 + (i - start + .5) * cw;
    const lines = linesOf(main);
    const under = [], over = [], boxes = [];

    const prices = idx.flatMap(i => [data.h[i], data.l[i], ...lines.map(line => data[line[0]][i])]).filter(v => v != null);
    let lo = Math.min(...prices), hi = Math.max(...prices);
    const pad = (hi - lo || hi * .02) * .06;
    lo -= pad; hi += pad;
    const y = price => TOP + (hi - price) / (hi - lo) * PRICE_H;
    const last = end - 1, lastY = y(data.c[last]);

    const label = (px, py, text, cls, anchor) =>
      '<text x="' + f1(px) + '" y="' + f1(py) + '" class="wbk-t ' + (cls || '') + '" text-anchor="' + (anchor || 'start') + '">' + esc(text) + '</text>';
    const title = (py, name, note, cls) => {
      over.push('<text x="0" y="' + py + '" class="wbk-t wbk-soft">' + esc(name) +
        (note ? '<tspan dx="8" class="wbk-b wbk-f-' + cls + '">' + esc(note) + '</tspan>' : '') + '</text>');
    };
    const path = (values, scale, cls) => {
      const parts = [];
      let pen = false;
      idx.forEach(i => {
        if (values[i] == null) { pen = false; return; }
        parts.push((pen ? 'L' : 'M') + f1(x(i)) + ' ' + f1(scale(values[i])));
        pen = true;
      });
      if (parts.length) over.push('<path d="' + parts.join('') + '" class="wbk-line wbk-s-' + cls + '"/>');
    };

    // 格線與價格刻度
    const step = niceStep(hi - lo);
    for (let p = Math.ceil(lo / step) * step; p < hi; p += step) {
      under.push('<line x1="0" x2="' + plot + '" y1="' + f1(y(p)) + '" y2="' + f1(y(p)) + '" class="wbk-grid"/>');
      if (Math.abs(y(p) - lastY) > 16) under.push(label(plot + 6, y(p) + 3.6, priceText(+p.toFixed(2))));
    }
    let labelled = -99;
    idx.forEach((i, k) => {
      if (!k || data.d[i].slice(5, 7) === data.d[i - 1].slice(5, 7)) return;
      const px = x(i) - cw / 2;
      under.push('<line x1="' + f1(px) + '" x2="' + f1(px) + '" y1="' + TOP + '" y2="' + (HEIGHT - 16) + '" class="wbk-grid"/>');
      if (px - labelled > 34 && px < plot - 18) { over.push(label(px, HEIGHT - 4, Number(data.d[i].slice(5, 7)) + '月')); labelled = px; }
    });

    // 法人連買期間：淡紅底一路畫到副圖
    if (data.mode === 'blackhorse' && data.run.days >= 3 && data.run.i != null && data.run.to >= start) {
      const from = x(Math.max(start, data.run.i)) - cw / 2, to = x(data.run.to) + cw / 2;
      under.push('<rect x="' + f1(from) + '" y="' + TOP + '" width="' + f1(to - from) + '" height="' + (HEIGHT - 20 - TOP) + '" class="wbk-band"/>');
    }

    // 前高虛線（雷達）
    let levelLabel = '';
    if (data.mode === 'radar') {
      const inside = data.level.i >= start, ly = y(data.level.price), from = inside ? x(data.level.i) : 0;
      if (data.level.price <= hi) {
        over.push('<line x1="' + f1(from) + '" x2="' + plot + '" y1="' + f1(ly) + '" y2="' + f1(ly) + '" class="wbk-level"/>');
        const text = '前高 ' + priceText(data.level.price) + '（' + data.level.day + '）', w = textWidth(text);
        // 沿著虛線找最空的一段放字，上方優先、放不下才放下方
        let spot = null;
        for (const ty of [ly - 6, ly + 14]) {
          for (let lx = Math.max(2, Math.min(from + 8, plot - w - 2)); lx <= plot - w - 2; lx += 6) {
            let cost = (lx - from) * .08 + (ty > ly ? 6 : 0) + (ty < 11 ? 500 : 0);
            idx.forEach(i => {
              if (x(i) + body / 2 < lx - 2 || x(i) - body / 2 > lx + w + 2) return;
              cost += Math.max(0, Math.min(ty + 3, y(data.l[i])) - Math.max(ty - 11, y(data.h[i]))) * 4;
            });
            if (!spot || cost < spot.cost) spot = {cost, x: lx, y: ty};
          }
        }
        if (spot) {
          levelLabel = label(spot.x, spot.y, text, 'wbk-b wbk-f-navy wbk-halo');
          boxes.push([spot.x, spot.y - 12, spot.x + w, spot.y + 3]);
        }
      }
    }

    if (main === '布林') {
      const both = idx.filter(i => data.bu[i] != null && data.bl[i] != null);
      if (both.length > 1) {
        const edge = (key, list) => list.map(i => f1(x(i)) + ' ' + f1(y(data[key][i]))).join('L');
        under.push('<path d="M' + edge('bu', both) + 'L' + edge('bl', both.slice().reverse()) + 'Z" class="wbk-channel"/>');
      }
    }
    lines.forEach(line => path(data[line[0]], y, line[2]));

    // K 棒
    idx.forEach(i => {
      const tone = data.c[i] >= data.o[i] ? 'up' : 'down', a = y(Math.max(data.o[i], data.c[i])), b = y(Math.min(data.o[i], data.c[i]));
      over.push('<line x1="' + f1(x(i)) + '" x2="' + f1(x(i)) + '" y1="' + f1(y(data.h[i])) + '" y2="' + f1(y(data.l[i])) + '" class="wbk-s-' + tone + '"/>' +
        '<rect x="' + (x(i) - body / 2).toFixed(2) + '" y="' + f1(a) + '" width="' + body.toFixed(2) + '" height="' + f1(Math.max(1.2, b - a)) + '" class="wbk-f-' + tone + '"/>');
    });
    const lastTone = last > 0 && data.c[last] < data.c[last - 1] ? 'down' : 'up';
    over.push('<rect x="' + (plot + 1) + '" y="' + f1(lastY - 9) + '" width="' + (AXIS - 1) + '" height="18" rx="5" class="wbk-f-' + lastTone + '"/>' +
      label(plot + AXIS / 2 + .5, lastY + 3.8, priceText(data.c[last]), 'wbk-b wbk-white', 'middle'));

    over.push(levelLabel);

    // 訊號標籤：在圖內找最不會蓋到 K 棒的位置，再拉一條線回到那根 K 棒
    data.marks.filter(mark => mark.i >= start && (mark.at !== 'ma60' || main === '均線')).forEach(mark => {
      const px = x(mark.i), py = y(mark.at === 'ma60' ? data.ma60[mark.i] : data.c[mark.i]);
      const w = textWidth(mark.text) + 16, h = 18;
      let best = null;
      for (let by = 1; by <= TOP + PRICE_H - h; by += 6) {
        for (const bx of [px - cw - 6 - w, px - w / 2, px + cw + 6, plot - w - 1]) {
          if (bx < 0 || bx + w > plot) continue;
          let cost = Math.hypot(Math.max(bx - px, 0, px - bx - w), Math.max(by - py, 0, py - by - h)) * .8;
          idx.forEach(i => {
            if (x(i) + body / 2 < bx - 2 || x(i) - body / 2 > bx + w + 2) return;
            cost += Math.max(0, Math.min(by + h + 2, y(data.l[i])) - Math.max(by - 2, y(data.h[i]))) * 4;
            lines.forEach(line => {
              const value = data[line[0]][i];
              if (value != null && y(value) > by - 2 && y(value) < by + h + 2) cost += 5;
            });
          });
          boxes.forEach(box => {
            if (bx < box[2] + 3 && bx + w > box[0] - 3 && by < box[3] + 3 && by + h > box[1] - 3) cost += 900;
            // 拉線不要穿過別的標籤
            if (px > box[0] - 3 && px < box[2] + 3 && Math.min(by, py) < box[3] && Math.max(by + h, py) > box[1]) cost += 300;
          });
          if (!best || cost < best.cost) best = {cost, x: bx, y: by};
        }
      }
      if (!best) return;
      boxes.push([best.x, best.y, best.x + w, best.y + h]);
      const tone = TONES[mark.tone] || 'navy';
      const ax = Math.max(best.x + 9, Math.min(best.x + w - 9, px)), ay = best.y > py ? best.y : best.y + h < py ? best.y + h : best.y + h / 2;
      if (Math.hypot(px - ax, py - ay) > 16) {
        const sx = best.y <= py && best.y + h >= py ? (best.x > px ? best.x : best.x + w) : ax;
        over.push('<line x1="' + f1(px) + '" y1="' + f1(py) + '" x2="' + f1(sx) + '" y2="' + f1(ay) + '" class="wbk-s-' + tone + '"/>');
      }
      if (mark.at === 'ma60') over.push('<circle cx="' + f1(px) + '" cy="' + f1(py) + '" r="4" class="wbk-dot wbk-s-' + tone + '"/>');
      over.push('<rect x="' + f1(best.x) + '" y="' + f1(best.y) + '" width="' + f1(w) + '" height="18" rx="9" class="wbk-f-' + tone + '"/>' +
        label(best.x + w / 2, best.y + 12.8, mark.text, 'wbk-b wbk-white wbk-pill', 'middle'));
    });

    // 成交量：兩倍均量以上才用實色
    const vmax = Math.max(1, ...idx.map(i => data.v[i])), vy = v => VOL_Y + VOL_H - v / vmax * VOL_H;
    idx.forEach(i => {
      const base = i > 0 ? data.vma[i - 1] : null, big = base && data.v[i] >= base * 2;
      over.push('<rect x="' + (x(i) - body / 2).toFixed(2) + '" y="' + f1(vy(data.v[i])) + '" width="' + body.toFixed(2) + '" height="' + f1(VOL_Y + VOL_H - vy(data.v[i])) +
        '" class="wbk-f-' + (data.c[i] >= data.o[i] ? 'up' : 'down') + (big ? '' : ' wbk-pale') + '"/>');
    });
    path(data.vma, vy, 'mute');
    const spike = data.vol.spike;
    title(VOL_Y - 7, '成交量', spike ? spike.day + ' 爆量 ' + spike.ratio.toFixed(1) + ' 倍' : data.vol.ratio == null ? '' : '平常的 ' + data.vol.ratio.toFixed(1) + ' 倍', spike ? 'up' : 'soft');

    // 副圖
    const known = key => idx.map(i => data[key][i]).filter(v => v != null);
    const cross = sub === 'MACD' ? data.macd_cross : sub === 'KD' ? data.kd_cross : null;
    const inView = cross && cross.i >= start;
    const crossText = inView ? Number(data.d[cross.i].slice(5, 7)) + '/' + Number(data.d[cross.i].slice(8, 10)) + (cross.up ? ' 金叉' : ' 死叉') : '';
    let scale = null, pair = null;
    const columns = (values, pale) => {
      const zero = scale(0);
      idx.forEach(i => {
        const v = values[i];
        if (v == null) return;
        over.push('<rect x="' + (x(i) - body / 2).toFixed(2) + '" y="' + f1(Math.min(scale(v), zero)) + '" width="' + body.toFixed(2) + '" height="' + f1(Math.max(.8, Math.abs(scale(v) - zero))) +
          '" class="wbk-f-' + (v >= 0 ? 'up' : 'down') + (pale ? ' wbk-mid' : '') + '"/>');
      });
      over.push('<line x1="0" x2="' + plot + '" y1="' + f1(zero) + '" y2="' + f1(zero) + '" class="wbk-zero"/>');
    };
    const fit = values => {
      const top = Math.max(...values), low = Math.min(...values);
      scale = v => SUB_Y + (top - v) / ((top - low) || 1) * SUB_H;
    };
    const guides = values => values.forEach(v => over.push('<line x1="0" x2="' + plot + '" y1="' + f1(scale(v)) + '" y2="' + f1(scale(v)) +
      '" class="wbk-zero wbk-dash"/>' + label(plot + 6, scale(v) + 3.6, String(v))));
    if (sub === '法人') {
      const values = known('inst'), run = data.run;
      title(SUB_Y - 7, '法人每日買賣超', !values.length ? '還沒有資料' : Math.abs(run.days) >= 2
        ? (run.days > 0 ? '連買 ' : '連賣 ') + Math.abs(run.days) + ' 天 ' + (run.total > 0 ? '+' : '') + run.total.toLocaleString('zh-TW') + ' 張' : '',
        !values.length ? 'soft' : run.days > 0 ? 'up' : 'down');
      if (values.length) {
        fit([...values, 0]);
        columns(data.inst, false);
      }
    } else if (sub === 'KD') {
      title(SUB_Y - 7, 'KD', crossText, inView && !cross.up ? 'down' : 'navy');
      scale = v => SUB_Y + (100 - v) / 100 * SUB_H;
      guides([80, 20]);
      pair = ['k', 'kd'];
    } else if (sub === 'RSI') {
      const value = data.rsi[last];
      title(SUB_Y - 7, 'RSI', value == null ? '日線不足' : value.toFixed(0) + (value >= 70 ? ' 過熱' : value <= 30 ? ' 過冷' : ''), value >= 70 || value <= 30 ? 'amber' : 'navy');
      scale = v => SUB_Y + (100 - v) / 100 * SUB_H;
      guides([70, 30]);
      path(data.rsi, scale, 'navy');
    } else if (sub === '乖離') {
      const values = known('bias'), value = data.bias[last];
      title(SUB_Y - 7, '乖離率', value == null ? '日線不足' : '離月線 ' + (value > 0 ? '+' : '') + value.toFixed(1) + '%', Math.abs(value) > 20 ? 'amber' : 'navy');
      if (values.length) {
        fit([...values, 0]);
        columns(data.bias, false);
      }
    } else if (sub === 'OBV') {
      const values = [...known('obv'), ...known('obvma')], ready = data.obvma[last] != null;
      title(SUB_Y - 7, 'OBV 能量潮', !ready ? '日線不足' : data.obv[last] > data.obvma[last] ? '在均線上方' : '在均線下方', !ready ? 'soft' : data.obv[last] > data.obvma[last] ? 'up' : 'down');
      fit(values);
      path(data.obvma, scale, 'amber');
      path(data.obv, scale, 'navy');
    } else if (sub === 'DMI') {
      const values = [...known('pdi'), ...known('mdi'), ...known('adx')];
      over.push('<text x="0" y="' + (SUB_Y - 7) + '" class="wbk-t wbk-soft">DMI' + (values.length
        ? [['買方', 'pdi', 'up'], ['賣方', 'mdi', 'down'], ['ADX', 'adx', 'navy']].map(item => data[item[1]][last] == null ? '' :
          '<tspan dx="8" class="wbk-b wbk-f-' + item[2] + '">' + item[0] + ' ' + data[item[1]][last].toFixed(0) + '</tspan>').join('')
        : '<tspan dx="8">日線不足</tspan>') + '</text>');
      if (values.length) {
        fit([...values, 0]);
        guides([25]);
        path(data.pdi, scale, 'up');
        path(data.mdi, scale, 'down');
        path(data.adx, scale, 'navy');
      }
    } else if (sub === 'ATR') {
      const values = known('atr'), value = data.atr[last];
      title(SUB_Y - 7, 'ATR 波動', value == null ? '日線不足' : '平均一天 ' + value.toFixed(1) + '%', value >= 5 ? 'amber' : 'navy');
      if (values.length) {
        fit([...values, 0]);
        path(data.atr, scale, 'navy');
      }
    } else {
      title(SUB_Y - 7, 'MACD', known('dif').length ? crossText : '日線不足', inView && !cross.up ? 'down' : 'navy');
      const values = [...known('dif'), ...known('dea'), ...known('hist')];
      if (values.length) {
        fit([...values, 0]);
        columns(data.hist, true);
        pair = ['dif', 'dea'];
      }
    }
    if (pair) {
      path(data[pair[0]], scale, 'navy');
      path(data[pair[1]], scale, 'amber');
      if (inView) {
        const tone = cross.up ? 'navy' : 'down', cy = scale((data[pair[0]][cross.i] + data[pair[1]][cross.i]) / 2);
        if (cross.up) under.push('<line x1="' + f1(x(cross.i)) + '" x2="' + f1(x(cross.i)) + '" y1="' + f1(y(data.l[cross.i]) + 3) + '" y2="' + (SUB_Y + SUB_H) + '" class="wbk-guide"/>');
        over.push('<circle cx="' + f1(x(cross.i)) + '" cy="' + f1(cy) + '" r="4.5" class="wbk-dot wbk-s-' + tone + '"/>');
      }
    }
    return '<svg width="' + W + '" height="' + HEIGHT + '" viewBox="0 0 ' + W + ' ' + HEIGHT + '" role="img" aria-label="' + esc('近 ' + n + ' 個交易日 K 線。' + data.verdict) + '">' +
      under.join('') + over.join('') + '</svg>';
  }

  function meter(data, penalty) {
    if (data.mode !== 'radar' || data.gap20 == null) return '';
    const gap = data.gap20, max = Math.max(36, gap * 1.12), a = 8 / max * 100, b = 12 / max * 100;
    const zone = gap < 0 ? -1 : gap <= 8 ? 0 : gap <= 20 ? 1 : 2;
    const at = Math.max(0, Math.min(100, gap / max * 100));
    const word = (i, range, text, width) => '<span style="' + (width ? 'width:' + width.toFixed(1) + '%' : 'flex:1') + '"' + (i === zone ? ' class="on"' : '') + '>' + range + '<b>' + text + '</b></span>';
    const foot = penalty > 0 ? '離均線偏遠，雷達評分扣了 ' + penalty + ' 分。' : zone < 0 ? '股價還在月線下方，先等站回月線。' : '';
    return '<section class="wbk-card"><h4 class="wbk-h">現在追，位置好嗎？<small class="' + (zone > 0 ? 'warn' : '') + '">離月線 ' + (gap > 0 ? '+' : '') + gap.toFixed(1) + '%</small></h4>' +
      '<div class="wbk-meter"><div><i style="width:' + a.toFixed(1) + '%"></i><i style="width:' + b.toFixed(1) + '%"></i><i></i></div><u style="left:' + at.toFixed(1) + '%"></u></div>' +
      '<div class="wbk-zones">' + word(0, '8% 內', '位置好', a) + word(1, '8–20%', '偏遠', b) + word(2, '超過 20%', '短線過熱') + '</div>' +
      (foot ? '<p class="wbk-foot">' + esc(foot) + '</p>' : '') + '</section>';
  }

  function checklist(data) {
    const done = data.checks.filter(item => item.ok).length;
    const tick = '<svg width="11" height="9" viewBox="0 0 11 9" aria-hidden="true"><path d="M1.5 4.6 4.2 7.2 9.5 1.6" fill="none" stroke="#fff" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    return '<section class="wbk-card"><h4 class="wbk-h">' + (data.mode === 'radar' ? '轉強條件' : '趨勢走穩了嗎？') +
      '<small>' + data.checks.length + ' 項達成 ' + done + ' 項</small></h4><ul class="wbk-checks">' +
      data.checks.map(item => '<li class="' + (item.ok ? 'ok' : '') + '"><i>' + (item.ok ? tick : '') + '</i><div><b>' + esc(item.title) + '</b><p>' + esc(item.text) + '</p></div><em>' + esc(item.when) + '</em></li>').join('') +
      '</ul></section>';
  }

  // 技術指標總覽：每項一句白話，點了就把圖切到那個指標
  function readings(data) {
    const count = tone => data.readings.filter(item => item.tone === tone).length;
    return '<section class="wbk-card wbk-reads"><h4 class="wbk-h">技術指標<small>' +
      [['up', '偏多'], ['down', '偏空'], ['warn', '要留意']].filter(item => count(item[0])).map(item => count(item[0]) + ' 項' + item[1]).join('、') + '</small></h4>' +
      '<p class="wbk-hint">點一項，上面的圖就會換成它</p>' +
      data.readings.map(item => '<button type="button" data-read="' + esc(item.chart) + '"><b>' + esc(item.name) + '</b><span>' + esc(item.value) + '</span><em class="wbk-tone-' + item.tone + '">' +
        esc(item.tag) + '</em><small>' + esc(item.text) + '</small></button>').join('') + '</section>';
  }

  // 等日線的時候：K 棒一根根長出來，讓人知道還在跑
  function loading() {
    const bars = [[58, 30, 1], [50, 26, 1], [54, 22, 0], [62, 28, 0], [52, 34, 1], [44, 28, 1], [48, 20, 0], [38, 30, 1], [30, 26, 1], [36, 24, 0], [26, 32, 1], [14, 34, 1]];
    return '<div class="wbk-loading" role="status"><svg width="216" height="112" viewBox="0 0 216 112" aria-hidden="true">' +
      bars.map((bar, i) => '<g style="animation-delay:' + (i * .11).toFixed(2) + 's"><line x1="' + (12 + i * 17.4) + '" x2="' + (12 + i * 17.4) + '" y1="' + (bar[0] - 7) + '" y2="' + (bar[0] + bar[1] + 7) +
        '" class="wbk-s-' + (bar[2] ? 'up' : 'down') + '"/><rect x="' + (7 + i * 17.4).toFixed(1) + '" y="' + bar[0] + '" width="10" height="' + bar[1] + '" rx="1.5" class="wbk-f-' + (bar[2] ? 'up' : 'down') + '"/></g>').join('') +
      '</svg><b>K 線正在載入中<i>.</i><i>.</i><i>.</i></b><small data-wbk-wait>正在整理一年日線與法人買賣超</small></div>';
  }

  function mount(root, options) {
    const find = name => root.querySelector('[data-wbk="' + name + '"]');
    const verdict = find('verdict'), chart = find('chart'), more = find('more');
    if (!chart || !more) return () => {};
    let bars = 60, main = MAINS[0], sub = SUBS[options.mode][0], data = null, waiting = 0, observer = null, stopped = false, width = 0;

    function paint() {
      const canvas = chart.querySelector('.wbk-canvas');
      if (!canvas || !data) return;
      width = canvas.clientWidth;
      canvas.innerHTML = draw(data, bars, main, sub, width || 330);
      chart.querySelector('.wbk-legend').innerHTML = linesOf(main).filter((line, i, all) => all.findIndex(other => other[2] === line[2]) === i)
        .map(line => '<span><s class="wbk-bg-' + line[2] + '"></s>' + (line[0] === 'bu' ? '上下軌' : line[1]) + '</span>').join('');
      chart.querySelectorAll('[data-main]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.main === main)));
      more.querySelectorAll('[data-read]').forEach(button => button.setAttribute('data-on', String(button.dataset.read === main || button.dataset.read === sub)));
      chart.querySelectorAll('[data-bars]').forEach(button => button.setAttribute('aria-pressed', String(Number(button.dataset.bars) === bars)));
      chart.querySelectorAll('[data-sub]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.sub === sub)));
    }

    function show(payload) {
      data = payload;
      verdict.innerHTML = esc(data.verdict) + (data.note ? '<small>' + esc(data.note) + '</small>' : '');
      chart.innerHTML = '<div class="wbk-ctl"><div class="wbk-legend"></div><div class="wbk-range">' +
        RANGES.map(item => '<button type="button" data-bars="' + item[1] + '">' + item[0] + '</button>').join('') + '</div></div>' +
        '<div class="wbk-canvas"></div><div class="wbk-subs"><span>主圖</span>' +
        MAINS.map(name => '<button type="button" data-main="' + name + '">' + name + '</button>').join('') + '</div><div class="wbk-subs"><span>副圖</span>' +
        SUBS[data.mode].map(name => '<button type="button" data-sub="' + name + '">' + name + '</button>').join('') + '</div>';
      more.innerHTML = meter(data, Number(options.penalty) || 0) + checklist(data) + readings(data);
      paint();
      if ('ResizeObserver' in window) {
        observer?.disconnect();
        observer = new ResizeObserver(() => {
          const canvas = chart.querySelector('.wbk-canvas');
          if (canvas && canvas.clientWidth && Math.abs(canvas.clientWidth - width) > 1) paint();
        });
        observer.observe(chart);
      }
    }

    function fail(message) {
      verdict.textContent = '';
      chart.innerHTML = '<div class="wbk-fail"><b>' + esc(message) + '</b><button type="button" data-retry>再試一次</button></div>';
      more.innerHTML = '';
    }

    function load() {
      const hit = cache.get(options.url);
      if (hit && Date.now() - hit.at < 120000) { show(hit.data); return; }
      verdict.innerHTML = '';
      chart.innerHTML = loading();
      clearTimeout(waiting);
      waiting = setTimeout(() => {
        const note = chart.querySelector('[data-wbk-wait]');
        if (note) note.textContent = '第一次開這檔會久一點，之後就快了';
      }, 4000);
      more.innerHTML = '';
      const abort = new AbortController(), timer = setTimeout(() => abort.abort(), 20000);
      fetch(options.url, {credentials: 'same-origin', signal: abort.signal, headers: {Accept: 'application/json'}})
        .then(response => response.json())
        .then(body => {
          if (stopped) return;
          if (!body?.ok) { fail(body?.error || 'K 線暫時讀不到'); return; }
          if (cache.size > 20) cache.clear();
          cache.set(options.url, {at: Date.now(), data: body.data});
          show(body.data);
        })
        .catch(() => { if (!stopped) fail('K 線暫時讀不到'); })
        .finally(() => clearTimeout(timer));
    }

    function click(event) {
      const button = event.target.closest('button');
      if (!button || !chart.contains(button)) return;
      if (button.dataset.bars) { bars = Number(button.dataset.bars); paint(); }
      else if (button.dataset.main) { main = button.dataset.main; paint(); }
      else if (button.dataset.sub) { sub = button.dataset.sub; paint(); }
      else if ('retry' in button.dataset) load();
    }
    function read(event) {
      const button = event.target.closest('[data-read]');
      if (!button) return;
      const name = button.dataset.read;
      if (MAINS.includes(name)) main = name; else sub = name;
      paint();
      chart.scrollIntoView({block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
    }
    chart.addEventListener('click', click);
    more.addEventListener('click', read);
    load();
    return () => {
      stopped = true;
      clearTimeout(waiting);
      observer?.disconnect();
      chart.removeEventListener('click', click);
      more.removeEventListener('click', read);
    };
  }

  window.StockBotWorkbenchKline = {mount, version: VERSION};
})();
