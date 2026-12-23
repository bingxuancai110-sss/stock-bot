/* 選股工作台內頁（黑馬／雷達／轉折／籌碼）：K 線、副圖、追價位置尺與條件清單。
   數字與判讀全部由 /web/api/workbench/kline 算好，這裡只負責畫。 */
(function () {
  'use strict';

  // 改這支程式時，main.py 的 ?v= 與 WBK_V 要一起加
  const VERSION = 12;
  if (window.StockBotWorkbenchKline?.version === VERSION) return;

  const RANGES = [['1月', 22], ['3月', 60], ['6月', 125]];
  const ALL = ['MACD', 'KD', 'RSI', '法人', '乖離', 'OBV', 'DMI', 'ATR'];
  const SUBS = {
    radar: ALL,
    stock: ALL,
    // 這三頁的重點在上面的卡片，指標只留基本的
    blackhorse: ['法人', 'MACD', 'KD'],
    turning: ['法人', 'MACD', 'KD'],
    chips: ['法人', 'MACD', 'KD'],
    // 波段：重點是圖上的停損、成本、加碼、停利線
    swing: []
  };
  const MAINS = ['均線', '布林'];
  const LINES = {
    ma: [['ma5', '5日線', 'navy'], ['ma20', '月線', 'amber'], ['ma60', '季線', 'purple']],
    boll: [['bu', '上軌', 'navy'], ['ma20', '中軌（月線）', 'amber'], ['bl', '下軌', 'navy']]
  };
  const linesOf = (main, plan) => plan ? LINES.ma.slice(1) : LINES[main === '布林' ? 'boll' : 'ma'];
  const TONES = {up: 'up', down: 'down', season: 'purple', navy: 'navy'};
  const cache = new Map();
  const ARROW_UP = '<svg viewBox="-1.5 -1.5 21 23" aria-hidden="true"><path d="M9 0l9 10.5h-4.8V20H4.8v-9.5H0z"/></svg>';
  const ARROW_DOWN = '<svg viewBox="-1.5 -1.5 21 23" aria-hidden="true"><path d="M9 20l9-10.5h-4.8V0H4.8v9.5H0z"/></svg>';
  const AXIS = 42, TOP = 16, SUB_Y = 328, SUB_H = 50;
  const FULL = {PRICE_H: 214, VOL_Y: 262, VOL_H: 38, HEIGHT: 400}, PLAN = {PRICE_H: 244, VOL_Y: 290, VOL_H: 34, HEIGHT: 342};  // 波段沒有副圖，K 棒畫大一點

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

  // 上升趨勢線：最近兩個前後 5 天都沒有更低的低點，且後低高於前低；低點過 5 天才算確認。
  function trendLine(data) {
    const K = 5, low = data.l, lows = [];
    for (let i = K; i < low.length - K; i++) {
      if (low[i] == null || low.slice(i - K, i + K + 1).some(v => v != null && v < low[i])) continue;
      if (!lows.length || i - lows[lows.length - 1] > K) lows.push(i);
    }
    for (let k = lows.length - 1; k > 0; k--) {
      const a = lows[k - 1], b = lows[k];
      if (low[b] <= low[a]) continue;
      const at = i => low[a] + (low[b] - low[a]) / (b - a) * (i - a);
      let broken = -1;
      for (let i = b + 1; i < data.c.length && broken < 0; i++) if (data.c[i] != null && data.c[i] < at(i)) broken = i;
      return {a, at, broken};
    }
    return null;
  }

  // 急漲線：連續兩天以上跳空（最低價高於前一天最高價）就畫，從跳空前一天的低點連上去。
  function gapLines(data) {
    const low = data.l, runs = [];
    let run = 0;
    for (let i = 1; i < low.length; i++) {
      run = low[i] != null && data.h[i - 1] != null && low[i] > data.h[i - 1] ? run + 1 : 0;
      if (run === 2) runs.push({a: i - 2, end: i});
      else if (run > 2) runs[runs.length - 1].end = i;
    }
    return runs.map(({a, end}) => {
      let slope = Infinity, broken = -1;
      for (let i = a + 1; i <= end; i++) slope = Math.min(slope, (low[i] - low[a]) / (i - a));
      const at = i => low[a] + slope * (i - a);
      for (let i = end + 1; i < data.c.length && broken < 0; i++) if (data.c[i] != null && data.c[i] < at(i)) broken = i;
      return {a, at, broken};
    });
  }

  // 現在這一條趨勢線：還在上升線上就畫上升；已經跌破，就從近 60 天高點往後面的高點畫下降線。
  function currentTrend(data) {
    const up = [...gapLines(data).slice(-1), trendLine(data)].find(line => line && line.broken < 0);
    if (up) return {...up, dir: 'up'};
    const last = data.c.length - 1;
    let from = Math.max(0, last - 59);
    const edge = (values, better) => {
      let best = from;
      for (let i = from; i <= last; i++) if (values[i] != null && (values[best] == null || better(values[i], values[best]))) best = i;
      return best;
    };
    // 貼著後面的高點（或低點）走，中間沒有一根會穿出去
    const tangent = (values, a, pick) => {
      let slope = null;
      for (let i = a + 3; i <= last; i++) {
        const value = (values[i] - values[a]) / (i - a);
        if (values[i] != null && (slope == null || pick(value, slope))) slope = value;
      }
      return slope == null ? null : i => values[a] + slope * (i - a);
    };
    const top = edge(data.h, (a, b) => a > b), down = tangent(data.h, top, (a, b) => a > b);
    if (down && last - top >= 10) return {a: top, at: down, dir: 'down'};  // 剛創高沒幾天，還談不上下降
    // 急漲的股票，從 60 天低點拉的線會離股價太遠，改從比較近的低點拉
    let best = null;
    for (const days of [59, 29, 14, 7]) {
      from = Math.max(0, last - days);
      const low = edge(data.l, (a, b) => a < b), rise = tangent(data.l, low, (a, b) => a < b);
      if (rise) best = {a: low, at: rise, dir: 'up'};
      if (rise && rise(last) >= data.c[last] * .85) break;
    }
    return best;
  }

  function draw(data, bars, main, sub, fullWidth) {
    const W = Math.max(280, Math.round(fullWidth)), plot = W - AXIS;
    const n = Math.min(bars, data.c.length), start = data.c.length - n, end = data.c.length;
    const idx = Array.from({length: n}, (_, i) => start + i);
    const cw = (plot - 4) / n, body = Math.max(1.4, cw * .68);
    const x = i => 2 + (i - start + .5) * cw;
    const lines = linesOf(main, data.plan), {PRICE_H, VOL_Y, VOL_H, HEIGHT} = data.plan ? PLAN : FULL;
    const under = [], over = [], boxes = [];

    const prices = idx.flatMap(i => [data.h[i], data.l[i], ...lines.map(line => data[line[0]][i])]).filter(v => v != null);
    if (data.plan) prices.push(...data.lines.map(line => line.price));  // 點位一定要看得到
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

    // 點位的價錢寫在右邊刻度，和現價、彼此錯開
    const tags = data.plan ? data.lines.map(line => ({tone: line.tone, price: line.price, y: y(line.price)})).sort((a, b) => a.y - b.y) : [];
    tags.filter(tag => tag.y <= lastY).reverse().reduce((limit, tag) => (tag.y = Math.min(tag.y, limit - 15)), lastY - 2);
    tags.filter(tag => tag.y > lastY).reduce((limit, tag) => (tag.y = Math.max(tag.y, limit + 15)), lastY + 2);

    // 格線與價格刻度
    const step = niceStep(hi - lo);
    for (let p = Math.ceil(lo / step) * step; p < hi; p += step) {
      under.push('<line x1="0" x2="' + plot + '" y1="' + f1(y(p)) + '" y2="' + f1(y(p)) + '" class="wbk-grid"/>');
      if ([lastY, ...tags.map(tag => tag.y)].every(at => Math.abs(y(p) - at) > 14)) under.push(label(plot + 6, y(p) + 3.6, priceText(+p.toFixed(2))));
    }
    let labelled = -99;
    idx.forEach((i, k) => {
      if (!k || data.d[i].slice(5, 7) === data.d[i - 1].slice(5, 7)) return;
      const px = x(i) - cw / 2;
      under.push('<line x1="' + f1(px) + '" x2="' + f1(px) + '" y1="' + TOP + '" y2="' + (HEIGHT - 16) + '" class="wbk-grid"/>');
      if (px - labelled > 34 && px < plot - 18) { over.push(label(px, HEIGHT - 4, Number(data.d[i].slice(5, 7)) + '月')); labelled = px; }
    });

    // 法人連買期間：淡紅底一路畫到副圖
    if ((data.mode === 'blackhorse' || data.mode === 'chips') && data.run.days >= 3 && data.run.i != null && data.run.to >= start) {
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

    // 支撐、壓力虛線（轉折）；不在目前價格範圍內就不畫，免得把 K 棒壓扁
    if (data.plan) {
      data.lines.forEach(line => over.push('<line x1="0" x2="' + plot + '" y1="' + f1(y(line.price)) + '" y2="' + f1(y(line.price)) + '" class="wbk-level wbk-s-' + line.tone + '"/>'));
      tags.forEach(tag => over.push(label(plot + AXIS / 2 + .5, tag.y + 3.8, priceText(tag.price), 'wbk-b wbk-f-' + tag.tone, 'middle')));
    } else (data.lines || []).filter(line => line.price > lo && line.price < hi).forEach(line => {
      const ly = y(line.price), w = textWidth(line.text), above = line.text.startsWith('壓力');
      const ty = above ? (ly < 18 ? ly + 14 : ly - 5) : ly + 14;
      over.push('<line x1="0" x2="' + plot + '" y1="' + f1(ly) + '" y2="' + f1(ly) + '" class="wbk-level"/>');
      levelLabel += label(2, ty, line.text, 'wbk-b wbk-f-navy wbk-halo');
      boxes.push([2, ty - 12, 2 + w, ty + 3]);
    });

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

    if (data.plan && data.trend && data.trendOn) {
      const trend = data.trend;
      let from = Math.max(trend.a, start), to = last;
      while (from < to && (trend.at(from) > hi || trend.at(from) < lo)) from++;
      while (to > from && (trend.at(to) > hi || trend.at(to) < lo)) to--;
      if (to > from) over.push('<line x1="' + f1(x(from)) + '" x2="' + f1(x(to)) + '" y1="' + f1(y(trend.at(from))) + '" y2="' + f1(y(trend.at(to))) + '" class="wbk-trend wbk-s-' + trend.dir + '"/>');
    }

    over.push(levelLabel);

    // 模擬帳的買賣，都標在 K 棒下面：買進紅色往上、加碼兩個、賣出綠色往下
    const arrows = [];
    (data.plan ? data.trades : []).filter(trade => trade.i >= start).forEach(trade => {
      const sell = trade.kind === 'sell', half = trade.kind === 'add' ? 20 : 10, dir = sell ? -1 : 1;
      const px = Math.max(half + 1, Math.min(plot - half - 1, x(trade.i)));
      let top = y(data.l[trade.i]) + 5;
      // 日期太近會疊在一起，就往下排
      arrows.forEach(old => { if (Math.abs(old.px - px) < old.half + half && Math.abs(old.top - top) < 23) top = old.top + 23; });
      top = Math.min(top, TOP + PRICE_H - 21);
      arrows.push({ px, half, top });
      (trade.kind === 'add' ? [-10, 10] : [0]).forEach(shift =>
        over.push('<path d="M' + f1(px + shift) + ' ' + f1(sell ? top + 20 : top) + 'l9 ' + 10.5 * dir + 'h-4.8v' + 9.5 * dir + 'h-8.4v' + -9.5 * dir + 'h-4.8z" class="wbk-arrow wbk-f-' + (sell ? 'down' : 'up') + '"/>'));
    });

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

    const svg = () => '<svg width="' + W + '" height="' + HEIGHT + '" viewBox="0 0 ' + W + ' ' + HEIGHT + '" role="img" aria-label="' + esc('近 ' + n + ' 個交易日 K 線。' + data.verdict) + '">' +
      under.join('') + over.join('') + '</svg>';
    if (data.plan) return svg();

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
    return svg();
  }

  const TICK = '<svg width="11" height="9" viewBox="0 0 11 9" aria-hidden="true"><path d="M1.5 4.6 4.2 7.2 9.5 1.6" fill="none" stroke="#fff" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  // ── 收合列右邊的小圖，和 stock_page.py 的同一種畫法 ──
  const MW = 84, MH = 34;
  const mini = body => '<svg class="sp-mini" viewBox="0 0 ' + MW + ' ' + MH + '" aria-hidden="true">' + body + '</svg>';

  function miniLine(values) {
    if (values.length < 2) return '';
    const high = Math.max(...values), low = Math.min(...values), tone = values[values.length - 1] >= values[0] ? 'up' : 'down';
    const points = values.map((v, i) => [1 + i * (MW - 5) / (values.length - 1), 3 + (high - v) / (high - low || 1) * (MH - 6)]);
    const path = points.map(p => f1(p[0]) + ',' + f1(p[1])).join(' '), last = points[points.length - 1];
    return mini('<polygon points="1,' + MH + ' ' + path + ' ' + f1(last[0]) + ',' + MH + '" class="wbf-' + tone + '" opacity=".1"/><polyline points="' + path + '" class="sp-line wbk-s-' + tone + '"/>' +
      '<circle cx="' + f1(last[0]) + '" cy="' + f1(last[1]) + '" r="2.6" class="wbf-' + tone + '"/>');
  }

  function miniBars(values, pale, cls) {
    if (!values.length) return '';
    const high = Math.max(0, ...values), low = Math.min(0, ...values), span = high - low || 1, step = MW / values.length, zero = high / span * MH;
    return mini(values.map((v, i) => '<rect x="' + f1(i * step + step * .16) + '" y="' + f1(Math.min(zero, (high - v) / span * MH)) + '" width="' + f1(step * .68) + '" height="' + f1(Math.max(1, Math.abs(v) / span * MH)) +
      '" rx="1" class="' + (cls || (v > 0 ? 'wbf-up' : 'wbf-down')) + (i < pale ? ' wbf-pale' : '') + '"/>').join(''));
  }

  // 每一列收起來時的 [說明, 小圖, 結論, 顏色]
  const ROWS = {
    trend: data => [data.verdict.split('，')[data.mode === 'radar' ? 0 : data.verdict.split('，').length - 1], miniLine(data.c.slice(-60).filter(v => v != null)), ...(data.trend || ['', 'soft'])],
    chase: data => {
      const gap = data.gap20;
      if (gap == null) return ['日線不足，還算不出月線', '', '—', 'soft'];
      const at = Math.max(0, Math.min(100, gap / Math.max(36, gap * 1.12) * 100));
      return [gap < 0 ? '比月線低 ' + f1(-gap) + '%' : '比月線高 ' + f1(gap) + '%', '<span class="sp-band"><u style="left:' + f1(at) + '%"></u></span>',
        ...(gap < 0 ? ['月線下', 'soft'] : gap <= 8 ? ['位置好', 'navy'] : gap <= 20 ? ['偏遠', 'warn'] : ['過熱', 'warn'])];
    },
    checks: data => {
      const done = data.checks.filter(item => item.ok);
      return [done.length ? done.map(item => item.title).join('、') : '還沒有條件達成',
        '<span class="sp-dots">' + data.checks.map(item => '<i class="' + (item.ok ? 'on' : '') + '"></i>').join('') + '</span>',
        done.length + ' / ' + data.checks.length, done.length * 2 > data.checks.length ? 'navy' : 'soft'];
    },
    chips: data => {
      const days = data.inst.map((v, i) => [v, data.v[i]]).filter(day => day[0] != null), recent = days.slice(-10);
      if (!recent.length) return ['目前沒有法人買賣資料', '', '—', 'soft'];
      const total = recent.reduce((sum, day) => sum + day[0], 0), volume = recent.reduce((sum, day) => sum + (day[1] ? day[1] / 1000 : 0), 0);
      const bars = days.slice(-20).map(day => day[0]);
      return [recent.length + ' 天' + (total > 0 ? '買 ' : '賣 ') + Math.abs(Math.round(total)).toLocaleString('zh-TW') + ' 張', miniBars(bars, bars.length - recent.length),
        ...(volume && Math.abs(total) / volume < .01 || !total ? ['拉鋸', 'soft'] : total > 0 ? ['法人買進', 'up'] : ['法人賣出', 'down'])];
    },
    volume: data => {
      const ratio = data.vol?.ratio, bars = data.v.slice(-20);
      if (ratio == null) return ['成交量資料不足', '', '—', 'soft'];
      return ['是平常的 ' + ratio + ' 倍', miniBars(bars, bars.length - 1, 'wbv-b-now'), ...(ratio >= 1.3 ? ['放大', 'navy'] : ratio < .7 ? ['縮小', 'soft'] : ['普通', 'soft'])];
    }
  };

  function fillRow(row, line, picture, word, tone) {
    const summary = row.querySelector('summary'), badge = summary.querySelector('em');
    summary.querySelector('small').textContent = line;
    summary.children[1].outerHTML = picture || '<i></i>';
    badge.textContent = word;
    badge.className = 'wbv-' + tone;
  }

  function meter(data, penalty) {
    if (data.gap20 == null) return '<p class="wbk-foot">上市還沒滿一個月，算不出月線。</p>';
    const gap = data.gap20, max = Math.max(36, gap * 1.12), a = 8 / max * 100, b = 12 / max * 100;
    const zone = gap < 0 ? -1 : gap <= 8 ? 0 : gap <= 20 ? 1 : 2;
    const at = Math.max(0, Math.min(100, gap / max * 100));
    const word = (i, range, text, width) => '<span style="' + (width ? 'width:' + width.toFixed(1) + '%' : 'flex:1') + '"' + (i === zone ? ' class="on"' : '') + '>' + range + '<b>' + text + '</b></span>';
    const foot = penalty > 0 ? '離均線偏遠，雷達評分扣了 ' + penalty + ' 分。' : zone < 0 ? '股價還在月線下方，先等站回月線。' : '';
    return '<div class="wbk-meter"><div><i style="width:' + a.toFixed(1) + '%"></i><i style="width:' + b.toFixed(1) + '%"></i><i></i></div><u style="left:' + at.toFixed(1) + '%"></u></div>' +
      '<div class="wbk-zones">' + word(0, '8% 內', '位置好', a) + word(1, '8–20%', '偏遠', b) + word(2, '超過 20%', '短線過熱') + '</div>' +
      '<p class="wbk-foot">' + esc('月線是最近一個月的平均成本，股價離它越遠，越容易被拉回來。' + foot) + '</p>';
  }

  function checklist(data) {
    return '<ul class="wbk-checks">' +
      data.checks.map(item => '<li class="' + (item.ok ? 'ok' : '') + '"><i>' + (item.ok ? TICK : '') + '</i><div><b>' + esc(item.title) + '</b><p>' + esc(item.text) + '</p></div><em>' + esc(item.when) + '</em></li>').join('') + '</ul>';
  }

  // 每個指標的說明：short 放在圖下面，what／how 點開清單才看得到
  const GUIDE = {
    均線: {short: '看短、中、長期的趨勢方向', what: '把最近幾天的收盤價平均，連成一條線。5 日線看短線，月線看一個月，季線看三個月。', how: [
      ['多頭排列', '由上到下是 5 日線、月線、季線，短中長期都在漲'], ['空頭排列', '順序整個反過來，短中長期都在跌'], ['交錯', '三條纏在一起，方向還沒出來']]},
    布林: {short: '看股價是不是漲過頭或跌過頭', what: '在月線上下各畫一條線，圍出股價平常活動的範圍。大部分時間，股價都在這條通道裡面。', how: [
      ['衝出上軌', '短線漲得太急，容易休息或拉回'], ['跌破下軌', '短線跌得太急，容易反彈'], ['通道變窄', '最近波動很小，之後可能有比較大的漲跌']]},
    MACD: {short: '看漲勢正在變強還是變弱', what: '比較短期和中期的平均價，看兩者的差距在擴大還是縮小。', how: [
      ['金叉', '快線往上穿過慢線，動能轉強'], ['死叉', '快線往下穿過慢線，動能轉弱'], ['零軸', '在上面代表中期偏強，在下面代表中期偏弱']]},
    KD: {short: '看短線什麼時候轉強或轉弱', what: '看現在的收盤價，落在最近 9 天最高價和最低價之間的哪個位置。反應很快，適合看短線。', how: [
      ['金叉', 'K 線往上穿過 D 線，短線轉強'], ['死叉', 'K 線往下穿過 D 線，短線轉弱'], ['80 和 20', '80 以上偏熱，20 以下偏冷。強勢股可能在 80 以上停很久，不代表馬上會跌']]},
    RSI: {short: '看買方和賣方誰的力氣大', what: '比較最近 14 天漲的力道和跌的力道，換算成 0 到 100 分。', how: [
      ['50', '以上是買方較強，以下是賣方較強'], ['70 以上', '買得太急，要小心拉回'], ['30 以下', '賣得太急，可能會反彈']]},
    乖離: {short: '看股價離月線有多遠', what: '像拉橡皮筋，股價離月線越遠，越容易被拉回來。', how: [
      ['8% 以內', '離月線不遠，算正常'], ['超過 20%', '漲太多，現在追進去要小心'], ['負數', '股價在月線下面，負越多代表跌越深']]},
    OBV: {short: '看成交量偏向買方還是賣方', what: '上漲那天把成交量加進來，下跌那天扣掉，一路累計，看量能站在哪一邊。', how: [
      ['線往上', '上漲的日子量比較大，買方積極'], ['線往下', '下跌的日子量比較大，賣方積極'], ['沒跟上', '股價創新高、OBV 卻沒有，上漲可能不夠紮實']]},
    DMI: {short: '看有沒有趨勢，還是只在盤整', what: '買方線和賣方線比誰的力量大，ADX 看趨勢夠不夠明顯。', how: [
      ['買方在上', '漲的力量比較大。賣方在上就相反'], ['25 以上', 'ADX 超過 25，趨勢明確，方向比較容易延續'], ['20 以下', 'ADX 低於 20，沒有明顯趨勢，多半在盤整']]},
    ATR: {short: '看這檔一天大概會震盪多少', what: '最近平均一天上下震盪多少，換算成股價的百分比。它只看震盪大小，不看漲或跌。', how: [
      ['數字大', '每天上下幅度大，5% 以上算波動大'], ['數字小', '走勢比較平穩'], ['設停損時', '停損設得比一天的震盪還小，很容易一下就被掃到']]},
    法人: {short: '外資、投信、自營商每天合計買賣多少張'}
  };

  // 示意圖：畫法固定、不是這檔的資料。線由左往右畫出來，重點再一個個浮現。
  function sketch(name) {
    const parts = [], END = 290, SPEED = 1.8, at = x => (x - 10) / (END - 10) * SPEED;
    const wave = points => x => {
      let i = 0;
      while (i < points.length - 2 && x > points[i + 1][0]) i++;
      const slope = k => k <= 0 || k >= points.length - 1 ? 0 : (points[k + 1][1] - points[k - 1][1]) / (points[k + 1][0] - points[k - 1][0]);
      const [x0, y0] = points[i], [x1, y1] = points[i + 1], w = x1 - x0, s = (x - x0) / w, s2 = s * s, s3 = s2 * s;
      return (2 * s3 - 3 * s2 + 1) * y0 + (s3 - 2 * s2 + s) * w * slope(i) + (3 * s2 - 2 * s3) * y1 + (s3 - s2) * w * slope(i + 1);
    };
    const xs = (from, to) => Array.from({length: Math.round((to - from) / 4) + 1}, (_, i) => from + i * 4);
    const line = (fn, color, to = END) => parts.push('<path pathLength="1" class="wbk-draw wbk-s-' + color + '" style="animation-duration:' + at(to).toFixed(2) + 's" d="M' +
      xs(10, to).map(x => x + ' ' + fn(x).toFixed(1)).join('L') + '"/>');
    const pop = (delay, html) => parts.push('<g class="wbk-pop" style="animation-delay:' + delay.toFixed(2) + 's">' + html + '</g>');
    const text = (x, y, words, color, anchor = 'middle') => '<text x="' + x + '" y="' + y + '" text-anchor="' + anchor + '" class="wbk-say wbk-f-' + color + '">' + words + '</text>';
    const dot = (x, y, color) => '<circle cx="' + x + '" cy="' + y.toFixed(1) + '" r="4.5" class="wbk-dot wbk-s-' + color + '"/>';
    const mark = (x, y, color, words, dy, anchor) => pop(at(x) + .1, dot(x, y, color) + text(x, y + dy, words, color, anchor));
    const level = (y, words) => parts.push('<line x1="10" x2="' + END + '" y1="' + y + '" y2="' + y + '" class="wbk-zero wbk-dash"/>' + (words ? text(10, y - 4, words, 'soft', 'start') : ''));
    const zone = (y, height, color) => parts.push('<rect x="10" y="' + y + '" width="' + (END - 10) + '" height="' + height + '" class="wbk-f-' + color + ' wbk-haze"/>');
    const cross = (a, b) => xs(14, END).filter(x => (a(x) - b(x)) * (a(x - 4) - b(x - 4)) < 0);

    if (name === '均線') {
      const rows = [['5 日線', 'navy', 'navy', [[10, 72], [55, 60], [100, 78], [150, 52], [200, 28], [232, 18]]], ['月線', 'amber', 'amber', [[10, 66], [55, 70], [100, 67], [150, 63], [200, 50], [232, 40]]],
        ['季線', 'purple', 'purple', [[10, 74], [55, 73], [100, 72], [150, 71], [200, 67], [232, 62]]]];
      rows.forEach(row => { const fn = wave(row[3]); line(fn, row[1], 230); pop(1.5, text(237, fn(230) + 4, row[0], row[2], 'start')); });
      pop(.7, text(62, 98, '交錯：沒方向', 'soft'));
      pop(1.7, text(190, 98, '由上往下排好：多頭', 'up'));
    } else if (name === '布林') {
      const up = wave([[10, 40], [80, 46], [140, 46], [200, 34], [250, 30], [290, 32]]), low = wave([[10, 94], [80, 88], [140, 86], [200, 94], [250, 100], [290, 98]]);
      parts.push('<path class="wbk-channel" d="M' + xs(10, END).map(x => x + ' ' + up(x).toFixed(1)).join('L') + 'L' + xs(10, END).reverse().map(x => x + ' ' + low(x).toFixed(1)).join('L') + 'Z"/>');
      parts.push('<g class="wbk-still">');
      [up, low].forEach(fn => parts.push('<path class="wbk-line wbk-s-navy" d="M' + xs(10, END).map(x => x + ' ' + fn(x).toFixed(1)).join('L') + '"/>'));
      parts.push('</g>');
      const price = wave([[10, 74], [45, 58], [90, 76], [135, 62], [182, 22], [225, 48], [260, 66], [290, 60]]);
      line(price, 'up');
      parts.push(text(14, 35, '上軌', 'soft', 'start') + text(14, 107, '下軌', 'soft', 'start'));
      mark(182, price(182), 'amber', '衝出上軌', -10);
      pop(at(260), text(258, 86, '拉回通道內', 'soft'));
    } else if (name === 'MACD' || name === 'KD') {
      const macd = name === 'MACD';
      if (macd) { level(58); parts.push(text(205, 71, '零軸', 'soft')); } else { zone(10, 18, 'amber'); zone(90, 18, 'navy'); level(28); level(90); parts.push(text(END, 23, '80 以上偏熱', 'soft', 'end') + text(END, 103, '20 以下偏冷', 'soft', 'end')); }
      const fast = wave(macd ? [[10, 66], [55, 88], [90, 92], [135, 62], [180, 30], [215, 28], [255, 50], [290, 70]] : [[10, 58], [45, 88], [75, 98], [115, 62], [155, 24], [185, 18], [230, 48], [290, 70]]);
      const slow = wave(macd ? [[10, 54], [55, 74], [100, 86], [145, 74], [190, 48], [225, 36], [260, 42], [290, 56]] : [[10, 46], [45, 72], [82, 90], [125, 72], [165, 38], [195, 26], [235, 36], [290, 54]]);
      line(slow, 'amber'); line(fast, 'navy');
      const names = macd ? ['快線', '慢線'] : ['K', 'D'];
      const spots = macd ? [[0, 20, 'middle'], [0, -12, 'middle']] : [[8, 14, 'start'], [-10, 32, 'middle']];
      cross(fast, slow).slice(0, 2).forEach((x, i) => pop(at(x) + .1, dot(x, fast(x), i ? 'down' : 'up') +
        text(x + spots[i][0], fast(x) + spots[i][1], i ? '死叉：轉弱' : '金叉：轉強', i ? 'down' : 'up', spots[i][2])));
      pop(1.8, text(END, fast(END) + 14, names[0], 'navy', 'end') + text(END, slow(END) - 7, names[1], 'amber', 'end'));
    } else if (name === 'RSI') {
      zone(10, 22, 'amber'); zone(80, 26, 'navy');
      level(32, '70'); level(56, '50'); level(80, '30');
      const fn = wave([[10, 62], [60, 40], [100, 18], [145, 52], [200, 95], [245, 70], [290, 50]]);
      line(fn, 'navy');
      pop(at(100) + .1, dot(100, fn(100), 'amber') + text(END - 6, 25, '70 以上：買太急', 'amber', 'end'));
      pop(at(200) + .1, dot(200, fn(200), 'navy') + text(16, 98, '30 以下：賣太急', 'navy', 'start'));
    } else if (name === '乖離') {
      const average = wave([[10, 92], [100, 86], [200, 74], [290, 64]]), price = wave([[10, 88], [60, 80], [110, 62], [160, 20], [200, 38], [240, 68], [290, 58]]);
      line(average, 'amber'); line(price, 'navy');
      pop(at(160) + .1, '<line x1="160" x2="160" y1="' + (price(160) + 5).toFixed(1) + '" y2="' + (average(160) - 2).toFixed(1) + '" class="wbk-guide"/>' + dot(160, price(160), 'amber') + text(152, 24, '離太遠', 'amber', 'end'));
      pop(at(240) + .1, dot(240, price(240), 'navy') + text(240, price(240) + 26, '被拉回月線附近', 'soft'));
      pop(1.8, text(14, 106, '月線', 'amber', 'start') + text(END, 48, '股價', 'navy', 'end'));
    } else if (name === 'OBV') {
      const days = [6, 8, -3, 9, -4, 10, 7, -3, 11, 8];
      let total = 0;
      const points = days.map((day, i) => [24 + i * 28, 0, total += day]);
      points.forEach(point => { point[1] = 62 - point[2] * .95; });
      days.forEach((day, i) => pop(i * .17, '<rect x="' + (16 + i * 28) + '" y="' + (104 - Math.abs(day) * 2.4).toFixed(1) + '" width="16" height="' + (Math.abs(day) * 2.4).toFixed(1) + '" rx="1.5" class="wbk-f-' + (day > 0 ? 'up' : 'down') + ' wbk-mid"/>' +
        text(24 + i * 28, 100 - Math.abs(day) * 2.4, day > 0 ? '+' : '−', day > 0 ? 'up' : 'down')));
      parts.push('<path pathLength="1" class="wbk-draw wbk-s-navy" style="animation-duration:1.8s" d="M' + points.map(point => point[0] + ' ' + point[1].toFixed(1)).join('L') + '"/>');
      pop(1.8, text(150, 16, '漲的日子加量、跌的日子扣量', 'soft'));
    } else if (name === 'DMI') {
      level(66, '25');
      const buy = wave([[10, 72], [70, 66], [130, 48], [200, 28], [290, 22]]), sell = wave([[10, 64], [70, 72], [130, 80], [200, 90], [290, 94]]), adx = wave([[10, 92], [90, 88], [150, 74], [210, 52], [290, 42]]);
      line(sell, 'down'); line(buy, 'up'); line(adx, 'navy');
      const x = xs(14, END).find(i => adx(i) < 66);
      pop(at(x) + .1, dot(x, adx(x), 'navy') + text(x + 12, 79, '趨勢變明確', 'navy', 'start'));
      pop(1.8, text(END, 15, '買方', 'up', 'end') + text(END, 88, '賣方', 'down', 'end') + text(END, 57, 'ADX', 'navy', 'end'));
    } else {
      [[24, [[58, 8, 1], [54, 7, 1], [56, 8, 0], [52, 8, 1], [50, 7, 1], [52, 7, 0]], 5, '震盪小'], [168, [[44, 26, 1], [30, 30, 0], [42, 34, 0], [26, 36, 1], [22, 30, 0], [30, 34, 1]], 12, '震盪大']].forEach((group, g) => {
        group[1].forEach((bar, i) => {
          const x = group[0] + i * 19, tone = bar[2] ? 'up' : 'down';
          pop((g * 6 + i) * .13, '<line x1="' + x + '" x2="' + x + '" y1="' + (bar[0] - group[2]) + '" y2="' + (bar[0] + bar[1] + group[2]) + '" class="wbk-s-' + tone + '"/><rect x="' + (x - 4.5) + '" y="' + bar[0] + '" width="9" height="' + bar[1] + '" rx="1" class="wbk-f-' + tone + '"/>');
        });
        pop(g ? 1.6 : .8, text(group[0] + 47, 106, group[3], g ? 'amber' : 'soft'));
      });
    }
    return '<svg viewBox="0 0 300 112" role="img" aria-label="' + esc(name) + ' 示意圖">' + parts.join('') + '</svg>';
  }

  // 技術指標總覽：每項一句白話；點開是說明與示意圖，再點按鈕才換上面的圖
  const DOTS = [['up', '偏多'], ['down', '偏空'], ['warn', '要留意']];
  // 指標標題：右邊的小點同時是按鈕上那些點的圖例
  function readsHead(data) {
    const count = tone => data.readings.filter(item => item.tone === tone).length;
    return '<h4 class="wbk-h wbk-reads">技術指標<small>' + (DOTS.filter(dot => count(dot[0])).map(dot => '<span><i class="wbk-pt wbk-pt-' + dot[0] + '"></i>' + dot[1] + ' ' + count(dot[0]) + '</span>').join('') || '都在普通範圍') + '</small></h4>';
  }

  function tip(name) {
    const guide = GUIDE[name];
    return '<p>' + esc(guide.what) + '</p><button type="button" class="wbk-play" data-play="' + esc(name) + '">' + sketch(name) + '<i>示意圖，點一下重播</i></button><dl>' +
      guide.how.map(item => '<div><dt>' + esc(item[0]) + '</dt><dd>' + esc(item[1]) + '</dd></div>').join('') +
      '</dl>';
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
    const verdict = find('verdict'), chart = find('chart');
    if (!chart || !verdict) return () => {};
    const subs = SUBS[options.mode], simple = subs !== ALL;
    // 內頁的收合列；個股概況由伺服器排好，那邊只需要圖
    const rows = Object.keys(ROWS).map(key => [key, root.querySelector('.sp-q[data-q="' + key + '"][data-wbk-row]')]).filter(item => item[1]);
    let bars = 60, main = MAINS[0], sub = subs[0], focus = sub, open = false, trendOn = false, data = null, waiting = 0, retry = 0, tries = 0, observer = null, stopped = false, width = 0;

    function paint() {
      const canvas = chart.querySelector('.wbk-canvas');
      if (!canvas || !data) return;
      width = canvas.clientWidth;
      canvas.innerHTML = draw(data, bars, main, sub, width || 330);
      const legend = chart.querySelector('.wbk-legend');
      if (legend && !data.plan) legend.innerHTML = linesOf(main, data.plan).filter((line, i, all) => all.findIndex(other => other[2] === line[2]) === i)
        .map(line => '<span><s class="wbk-bg-' + line[2] + '"></s>' + (line[0] === 'bu' ? '上下軌' : line[1]) + '</span>').join('');
      chart.querySelectorAll('[data-bars]').forEach(button => button.setAttribute('aria-pressed', String(Number(button.dataset.bars) === bars)));
      if (data.plan) {
        chart.querySelector('[data-trend]')?.setAttribute('aria-pressed', String(data.trendOn));
        chart.querySelector('.wbk-key').outerHTML = planKey();
        return;
      }
      chart.querySelectorAll('[data-main]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.main === main)));
      // 剛點的那個指標：現在的數字和結論，「怎麼看」直接在下面展開
      const item = data.readings.find(row => row.chart === focus), guide = GUIDE[focus], panel = chart.querySelector('.wbk-tip');
      const teach = guide.what ? '<button type="button" data-open>' + (open ? '收起' : '怎麼看') + '</button>' : '';
      chart.querySelector('.wbk-cap').innerHTML = item
        ? '<b>' + esc(item.name) + '</b>' + esc(item.value) + '<em class="wbk-tone-' + item.tone + '">' + esc(item.tag) + '</em>' + teach + '<small>' + esc(item.text) + '</small>'
        : '<b>' + esc(focus) + '</b>' + esc(guide.short) + teach;
      const shown = open && guide.what ? focus : '';
      if (panel.dataset.shown !== shown) {
        panel.dataset.shown = shown;
        panel.hidden = !shown;
        panel.innerHTML = shown ? tip(shown) : '';
      }
      chart.querySelectorAll('[data-sub]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.sub === sub)));
    }

    // 圖上不放字，用途寫在圖下面；沒有的就不列
    function planKey() {
      const has = kind => data.trades.some(trade => trade.kind === kind);
      const arrow = (kind, tone, icon, name) => has(kind) ? '<em><span class="' + tone + '">' + icon + '</span>' + name + '</em>' : '';
      return '<p class="wbk-key">' + linesOf(main, true).map(line => '<em><s class="solid thin wbk-bg-' + line[2] + '"></s>' + line[1] + '</em>').join('') + arrow('buy', 'up', ARROW_UP, '買進') + arrow('add', 'up', ARROW_UP + ARROW_UP, '加碼') + arrow('sell', 'down', ARROW_DOWN, '賣出') +
        data.lines.map(line => '<em><s class="' + line.tone + '"></s>' + ({up: '加碼', navy: '成本'}[line.tone] || esc(options.plan.exit || '停損')) + '</em>').join('') +
        (data.trend && data.trendOn ? '<em><s class="solid ' + data.trend.dir + '"></s>' + (data.trend.dir === 'up' ? '上升' : '下降') + '趨勢</em>' : '') + '</p>';
    }

    function show(payload) {
      data = options.plan ? {...payload, plan: true, lines: options.plan.lines,
        marks: [], trades: options.plan.marks.map(mark => ({i: payload.d.indexOf(mark.date), kind: mark.kind})).filter(mark => mark.i >= 0)} : payload;
      if (data.plan) {
        data.trend = currentTrend(payload);
        data.trendOn = trendOn;
      }
      verdict.innerHTML = esc(data.verdict) + (data.note ? '<small>' + esc(data.note) + '</small>' : '');
      rows.forEach(item => fillRow(item[1], ...ROWS[item[0]](data)));
      const dot = name => {
        const tone = simple ? '' : data.readings.find(row => row.chart === name)?.tone;
        return tone && tone !== 'flat' ? '<i class="wbk-pt wbk-pt-' + tone + '"></i>' : '';
      };
      chart.innerHTML = '<div class="wbk-ctl">' + (data.trend && data.plan ? '<div class="wbk-range"><button type="button" data-trend>趨勢線</button></div>' : '<div class="wbk-legend"></div>') + '<div class="wbk-range">' +
        RANGES.map(item => '<button type="button" data-bars="' + item[1] + '">' + item[0] + '</button>').join('') + '</div></div>' +
        '<div class="wbk-canvas"></div>' + (data.plan ? planKey() : '') + (simple ? '' : readsHead(data) + '<div class="wbk-subs"><span>主圖</span>' +
        MAINS.map(name => '<button type="button" data-main="' + name + '">' + dot(name) + name + '</button>').join('') + '</div>') + (data.plan ? '' : '<div class="wbk-subs"><span>副圖</span>' +
        subs.map(name => '<button type="button" data-sub="' + name + '">' + dot(name) + name + '</button>').join('') + '</div><p class="wbk-cap"></p><div class="wbk-tip" hidden></div>') +
        (data.saved ? '<p class="wbk-foot">行情來源暫時連不上，先畫上次存下來的日線，資料到 ' + esc(data.date.slice(5).replace('-', '/')) + '。</p>' : '');
      const put = (name, html) => { const box = find(name); if (box) box.innerHTML = html(); };
      put('meter', () => meter(data, Number(options.penalty) || 0));
      put('checks', () => checklist(data));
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

    // 行情來源偶爾會短暫拒絕連線，過一會兒自己再試兩次
    function fail(message) {
      const again = tries < 2;
      verdict.textContent = '';
      chart.innerHTML = '<div class="wbk-fail"><b>' + esc(message) + '</b>' + (again ? '<small>行情來源暫時忙線，等一下會自動再試</small>' : '') + '<button type="button" data-retry>現在再試</button></div>';
      rows.forEach(item => fillRow(item[1], again ? '暫時讀不到，等一下自動再試' : '暫時讀不到，點開可以再試', '', '—', 'soft'));
      if (again) { tries += 1; clearTimeout(retry); retry = setTimeout(load, tries * 25000); }
    }

    function load() {
      const hit = cache.get(options.url);
      clearTimeout(retry);
      if (hit && Date.now() - hit.at < 120000) { show(hit.data); return; }
      verdict.innerHTML = rows.length ? '<small>正在整理走勢…</small>' : '';
      rows.forEach(item => fillRow(item[1], '讀取中…', '', '', 'soft'));
      chart.innerHTML = loading();
      clearTimeout(waiting);
      waiting = setTimeout(() => {
        const note = chart.querySelector('[data-wbk-wait]');
        if (note) note.textContent = '第一次開這檔會久一點，之後就快了';
      }, 4000);
      const abort = new AbortController(), timer = setTimeout(() => abort.abort(), 20000);
      fetch(options.url, {credentials: 'same-origin', signal: abort.signal, headers: {Accept: 'application/json'}})
        .then(response => response.json())
        .then(body => {
          if (stopped) return;
          if (!body?.ok) { fail(body?.error || 'K 線暫時讀不到'); return; }
          if (cache.size > 20) cache.clear();
          if (!body.data.saved) cache.set(options.url, {at: Date.now(), data: body.data});
          show(body.data);
        })
        .catch(() => { if (!stopped) fail('K 線暫時讀不到'); })
        .finally(() => clearTimeout(timer));
    }

    function click(event) {
      const button = event.target.closest('button');
      if (!button || !chart.contains(button)) return;
      if ('trend' in button.dataset) { trendOn = data.trendOn = !trendOn; paint(); }
      if (button.dataset.bars) { bars = Number(button.dataset.bars); paint(); }
      else if (button.dataset.main) { main = focus = button.dataset.main; paint(); }
      else if (button.dataset.sub) { sub = focus = button.dataset.sub; paint(); }
      else if (button.dataset.play) button.querySelector('svg').outerHTML = sketch(button.dataset.play);
      else if ('open' in button.dataset) { open = !open; paint(); }
      else if ('retry' in button.dataset) load();
    }
    chart.addEventListener('click', click);
    load();
    return () => {
      stopped = true;
      clearTimeout(waiting);
      clearTimeout(retry);
      observer?.disconnect();
      chart.removeEventListener('click', click);
    };
  }

  window.StockBotWorkbenchKline = {mount, version: VERSION};
})();
