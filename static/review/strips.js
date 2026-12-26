// 所有回顧：清單先出來，每一期的小走勢和輸贏算好再補上，線由左畫到右。
export function draw() {
  var lists = document.querySelectorAll('.rv-list [data-review-strips]');
  if (!lists.length) return;
  fetch('/web/api/review/strips', {credentials: 'same-origin', headers: {Accept: 'application/json'}})
    .then(function (r) { return r.ok ? r.json() : {strips: {}}; })
    .then(function (body) {
      var calm = matchMedia('(prefers-reduced-motion:reduce)').matches, shown = 0;
      document.querySelectorAll('.rv-list [data-review-open]').forEach(function (button) {
        var one = (body.strips || {})[button.dataset.reviewOpen], svg = button.querySelector('svg'), text = button.querySelector('b');
        if (!one || !svg || svg.childElementCount) return;
        var low = Math.min.apply(null, one.line), high = Math.max.apply(null, one.line), span = Math.max(high - low, .5);
        var at = one.line.map(function (v, i) { return [2 + 78 * i / Math.max(1, one.line.length - 1), 31 - 28 * (v - low) / span]; });
        var tone = one.you > 0 ? 'up' : one.you < 0 ? 'down' : '', zero = 31 - 28 * (0 - low) / span, last = at[at.length - 1];
        svg.setAttribute('class', tone); text.className = tone;
        svg.innerHTML = '<path class="zero" d="M2 ' + zero.toFixed(1) + 'H80"/><polyline points="' + at.map(function (p) { return p[0].toFixed(1) + ',' + p[1].toFixed(1); }).join(' ') + '"/><circle class="end" cx="' + last[0].toFixed(1) + '" cy="' + last[1].toFixed(1) + '" r="3"/>';
        text.textContent = (one.you > 0 ? '+' : '') + one.you.toFixed(1) + '%';
        if (one.market !== null) {
          var gap = one.you - one.market, small = document.createElement('small');
          small.textContent = Math.abs(gap) < .05 ? '和大盤一樣' : (gap > 0 ? '贏大盤 ' : '輸大盤 ') + Math.abs(gap).toFixed(1);
          text.appendChild(small);
        }
        var box = button.getBoundingClientRect();
        if (calm || box.top > innerHeight || box.bottom < 0) return;
        var wait = shown++ * 45, ease = 'cubic-bezier(.45,.05,.3,1)', line = svg.querySelector('polyline'), length = line.getTotalLength();
        line.animate([{strokeDasharray: length + ' ' + length, strokeDashoffset: length}, {strokeDasharray: length + ' ' + length, strokeDashoffset: 0}], {duration: 420, delay: wait, easing: ease, fill: 'backwards'});
        svg.querySelector('.end').animate([{opacity: 0}, {opacity: 1}], {duration: 120, delay: wait + 420, fill: 'backwards'});
        text.animate([{opacity: 0, transform: 'translateX(10px)'}, {opacity: 1, transform: 'none'}], {duration: 280, delay: wait + 120, easing: 'cubic-bezier(.22,.8,.26,1)', fill: 'backwards'});
      });
    })
    .catch(function () { /* 讀不到就只留日期，一樣可以播 */ });
}
