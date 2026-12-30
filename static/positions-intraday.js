/* 持股頁的當日走勢：清單小線、點一檔從下面拉出的面板。
 * 線按時間擺放（09:00–13:30），虛線是昨收；盤中最後一點跟著頁面上的現價走。
 * 現價、漲跌、損益都由頁面原本的行情程式更新，這裡只負責畫。 */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg", MINUTES = 270, REFRESH = 60000, shades = 0, reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

  function el(tag, attrs) {
    var node = document.createElementNS(NS, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }
  function number(node) { var n = node ? Number(String(node.textContent).replace(/,/g, "")) : NaN; return n > 0 ? n : null; }
  function money(v) { return v == null ? "—" : Number(v).toLocaleString("zh-TW", {maximumFractionDigits: v >= 1000 ? 0 : 2}); }
  function token() {
    try { return new URLSearchParams(location.search).get("t") || localStorage.getItem("stockbot_web_token") || ""; } catch (e) { return ""; }
  }
  function get(query) {
    var t = token();
    return fetch("/web/api/positions/intraday?" + query + (t ? "&t=" + encodeURIComponent(t) : ""), {credentials: "same-origin", cache: "no-store"})
      .then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; });
  }
  function nowMinute() { var d = new Date(Date.now() + 288e5); return (d.getUTCHours() - 9) * 60 + d.getUTCMinutes(); }

  /* 盤中把現價接在最後；昨天的線不接今天的價。 */
  function withLive(line, price, state) {
    if (!line) return null;
    if (!state.open) return line;
    if (line.day !== state.today) return null;
    var minute = Math.min(MINUTES, nowMinute()), points = line.p.filter(function (p) { return p[0] < minute; });
    if (price) points.push([minute, price]);
    return {day: line.day, prev: line.prev, p: points};
  }
  /* 底色以昨收為界，上面紅、下面綠，離昨收越遠越深。
   * 線不能用這種漸層：iPhone 的 Safari 遇到 non-scaling-stroke 會用螢幕座標算漸層，整條變成綠色；
   * 線改由 redesign.css 依 data-tone（最後漲跌）上色，跟圓點一致。 */
  function shade(svg, base, height) {
    var id = svg.dataset.shade || (svg.dataset.shade = "p4s" + (++shades)), at = base / height, defs = el("defs", {});
    var box = el("linearGradient", {id: id, gradientUnits: "userSpaceOnUse", x1: 0, x2: 0, y1: 0, y2: height});
    [[0, .38, "up"], [at, .03, "up"], [at, .03, "down"], [1, .38, "down"]].forEach(function (s) {
      box.append(el("stop", {offset: s[0], "stop-opacity": s[1], "class": "p4-stop-" + s[2]}));
    });
    defs.append(box);
    svg.append(defs);
    return "url(#" + id + ")";
  }
  function draw(svg, line, big, live) {
    svg.replaceChildren();
    if (!line || line.p.length < 2) return;
    var W = big ? svg.clientWidth || 358 : 60, H = big ? 130 : 30, pad = big ? 6 : 2, values = line.p.map(function (p) { return p[1]; }).concat(line.prev);
    var lo = Math.min.apply(null, values), hi = Math.max.apply(null, values), span = hi - lo || 1;
    function x(m) { return (m / MINUTES * W).toFixed(1); }
    function y(v) { return (pad + (hi - v) / span * (H - pad * 2)).toFixed(1); }
    var last = line.p[line.p.length - 1], base = y(line.prev), tone = last[1] > line.prev ? "up" : last[1] < line.prev ? "down" : "flat";
    var path = line.p.map(function (p) { return x(p[0]) + "," + y(p[1]); }).join(" ");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.dataset.tone = tone;
    if (big) [60, 120, 180, 240].forEach(function (m) { svg.append(el("path", {d: "M" + x(m) + " 0V" + H, "class": "p4-grid"})); });
    var fill = shade(svg, Number(base), H);
    svg.append(el("polygon", {fill: fill, points: x(line.p[0][0]) + "," + base + " " + path + " " + x(last[0]) + "," + base}),
      el("line", {x1: 0, x2: W, y1: base, y2: base}), el("polyline", {points: path}));
    if (big) {
      /* 昨收的字在右邊，尾盤的線在哪一側，字就放另一側 */
      var tail = line.p.filter(function (p) { return p[0] > MINUTES * .8; }), side = tail.reduce(function (sum, p) { return sum + p[1] - line.prev; }, 0);
      var below = tail.length ? side > 0 : Number(base) < H / 2, at = Number(base) + (below ? 14 : -5);
      var label = el("text", {x: W - 2, y: Math.max(11, Math.min(H - 3, at)), "text-anchor": "end"});
      label.textContent = "昨收 " + money(line.prev);
      svg.append(label);
      var cost = Number(svg.dataset.cost), hidden = window.__stockbotHomePrivacyMasked === true;
      if (cost > lo && cost < hi && !hidden) {
        svg.append(el("line", {x1: 0, x2: W, y1: y(cost), y2: y(cost), "class": "p4-cost"}));
        var mine = el("text", {x: 2, y: Math.max(11, Number(y(cost)) - 5), "class": "p4-cost"});
        mine.textContent = "你的均價"; svg.append(mine);
      }
    }
    if (live && big) svg.append(el("circle", {cx: x(last[0]), cy: y(last[1]), r: 8, "class": "p4-halo"}));
    svg.append(el("circle", {cx: Math.min(W - (big ? 3 : 1.8), x(last[0])), cy: y(last[1]), r: big ? 3.2 : 1.8}));
  }

  function bind() {
    var app = document.getElementById("portfolio-v2");
    if (!app || app.dataset.p4Bound === "1") return;
    app.dataset.p4Bound = "1";
    var state = {open: false, today: ""}, lines = {}, details = {}, timer = 0, busy = false, tapped = false, drawn = false;
    var cards = Array.from(app.querySelectorAll(".p3-card[data-position-code]"));
    if (!cards.length) return;
    function code(card) { return card.dataset.positionCode; }
    function price(card) { return number(card.querySelector("[data-position-price]")); }
    function sheet(card) { return card.querySelector("dialog.p4-sheet"); }

    function paintRow(card) { var svg = card.querySelector("[data-p4-line]"); if (svg) draw(svg, withLive(lines[code(card)], price(card), state), false, state.open); }
    /* 名稱下面的小圓點跟配置條同色，看得出是哪一段 */
    function paintDots() {
      cards.forEach(function (card) {
        var dot = document.querySelector('.position-allocation-legend [data-allocation-select="' + CSS.escape(code(card)) + '"] > i'), name = card.querySelector(".p4-name");
        if (dot && name) name.style.setProperty("--p4-dot", dot.style.background);
      });
    }
    paintDots();
    function paintSheet(card) {
      var box = sheet(card), data = details[code(card)];
      if (!box || !box.open) return;
      [["price", "[data-position-price]"], ["pct", "[data-position-pct]"], ["net", "[data-position-net]"]].forEach(function (pair) {
        var to = box.querySelector('[data-p4-copy="' + pair[0] + '"]'), from = card.querySelector(pair[1]);
        if (!to || !from) return;
        to.textContent = (from.dataset.limitLabel ? from.dataset.limitLabel + " " : "") + from.textContent;
        to.className = (pair[0] === "net" ? from : card.querySelector("[data-position-pct]")).classList.contains("down") ? "down" : "up";
        if (pair[0] === "pct") to.parentElement.dataset.lim = from.dataset.limitState || "";
        if (from.dataset.homeOriginal) to.dataset.homeOriginal = from.dataset.homeOriginal;
      });
      var svg = box.querySelector("[data-p4-big]"), note = box.querySelector("[data-p4-note]");
      if (!svg) return;
      /* 大圖還沒到之前先用清單那條線，不讓面板空著 */
      var source = data || lines[code(card)], line = withLive(source, price(card), state);
      draw(svg, line, true, state.open);
      /* 打開時光點帶著線畫一次；手指按住左右滑，看那一刻的股價 */
      var depth = window.StockBotDepth, wrap = svg.parentElement;
      if (depth && line && line.p.length > 1) {
        var on = svg.querySelector("polyline").getAttribute("points").split(" ").map(function (pair) { return pair.split(",").map(Number); });
        svg.trace = on; svg.line = line;
        depth.scrub(svg, wrap, function () { return svg.trace; }, function (i) {
          var at = svg.line.p[i], clock = 540 + Math.round(at[0]), gain = (at[1] / svg.line.prev - 1) * 100;
          return [String(Math.floor(clock / 60)).padStart(2, "0") + ":" + String(clock % 60).padStart(2, "0"), [["股價", money(at[1])], ["漲跌", (gain > 0 ? "+" : "") + gain.toFixed(2) + "%"]]];
        });
        if (box.dataset.trace !== "1") {
          box.dataset.trace = "1";
          depth.comet(svg, wrap, on, 1200, null, getComputedStyle(svg.querySelector("polyline")).stroke);
        }
      }
      note.textContent = line && line.p.length > 1 ? (line.day === state.today ? "" : line.day.slice(5).replace("-", "/") + " 的走勢")
        : data === undefined ? "正在讀取當日走勢…" : state.open ? "今天的走勢還沒更新" : "目前沒有當日走勢";
      /* 有線可看時，日期放在圖的左上方，不壓在線上 */
      note.toggleAttribute("data-past", !!(line && line.p.length > 1));
      var range = {};
      ["high", "low", "lots"].forEach(function (key) {
        var out = box.querySelector('[data-p4-stat="' + key + '"]'), value = data && !(state.open && data.day !== state.today) ? data[key] : null;
        /* 走勢資料可能慢幾分鐘，現價已經超過就用現價 */
        if (value != null && key !== "lots" && state.open && price(card)) value = Math[key === "high" ? "max" : "min"](value, price(card));
        out.textContent = value == null ? "—" : key === "lots" ? Number(value).toLocaleString("zh-TW") + " 張" : money(value);
        if (key !== "lots") out.className = value == null || value === data.prev ? "" : value > data.prev ? "up" : "down";
        if (key !== "lots") range[key] = value;
      });
      var track = box.querySelector("[data-p4-range]"), at = range.high > range.low && price(card) ? (price(card) - range.low) / (range.high - range.low) : null;
      track.classList.toggle("is-ready", at != null);
      if (at != null) track.style.setProperty("--at", Math.max(0, Math.min(1, at)) * 100 + "%");
    }
    /* 三大法人每天買賣幾張：打開面板才讀，讀過就留著 */
    function loadInst(card) {
      var slot = card.querySelector("[data-inst-days]"), t = token();
      if (!slot || slot.dataset.state) return;
      slot.dataset.state = "loading"; slot.textContent = "讀取中…";
      fetch("/web/api/inst-days?code=" + encodeURIComponent(code(card)) + (t ? "&t=" + encodeURIComponent(t) : ""), {credentials: "same-origin", cache: "no-store"})
        .then(function (r) { if (!r.ok) throw 0; return r.text(); })
        .then(function (html) { slot.innerHTML = html; slot.dataset.state = "done"; })
        .catch(function () { slot.textContent = "暫時讀不到，收起來再點一次。"; delete slot.dataset.state; });
    }
    function take(data) { if (data.today) { state.open = !!data.open; state.today = data.today; } }
    function loadDetail(card) {
      return get("code=" + encodeURIComponent(code(card))).then(function (data) {
        take(data);
        if (data.detail || !details[code(card)]) details[code(card)] = data.detail || null;
        paintSheet(card);
      });
    }
    function load() {
      clearTimeout(timer);
      if (!app.isConnected) return;
      if (document.hidden || busy) { timer = setTimeout(load, REFRESH); return; }
      busy = true;
      get("codes=" + encodeURIComponent(cards.map(code).join(","))).then(function (data) {
        take(data);
        Object.assign(lines, data.lines || {});
        cards.forEach(function (card, i) {
          var svg = card.querySelector("[data-p4-line]");
          /* 第一次出現時由左到右畫出來，之後更新不重播 */
          if (svg && !drawn) { svg.style.setProperty("--i", Math.min(i, 12)); svg.classList.add("p4-in"); }
          paintRow(card); if (sheet(card) && sheet(card).open) loadDetail(card);
        });
        drawn = true;
        app.dispatchEvent(new CustomEvent("p4:lines"));
        busy = false;
        /* 收盤後線不會再變，只在盤中重抓；盤前開著的頁面也要等得到開盤 */
        if (app.isConnected) timer = setTimeout(load, state.open ? REFRESH : REFRESH * 5);
      });
    }

    function closeSheets() { app.querySelectorAll("dialog.p4-sheet[open]").forEach(function (box) { if (box.matches(":modal")) box.close(); else box.removeAttribute("open"); }); }
    cards.forEach(function (card) {
      var details_ = card.querySelector(".position-more"), box = sheet(card);
      if (!details_ || !box) return;
      if (box.open && !box.matches(":modal")) { box.removeAttribute("open"); details_.open = false; }
      details_.addEventListener("toggle", function (e) {
        if (e.target !== details_) return;
        if (details_.open && !box.open) { delete box.dataset.trace; box.showModal(); box.scrollTop = 0; paintSheet(card); loadDetail(card); loadInst(card); }
        else if (!details_.open && box.open) box.close();
      });
      box.addEventListener("close", function () {
        details_.open = false; box.style.transform = "";
        /* 用手指點開的，收起後不留一圈鍵盤用的外框 */
        if (tapped && document.activeElement) document.activeElement.blur();
        box.querySelectorAll(".position-card-actions > details[open]").forEach(function (d) { d.open = false; });
        var more = box.querySelector("[data-p4-more]");
        if (more && more.getAttribute("aria-expanded") === "true") more.click();
      });
      var watch = card.querySelector("[data-position-price]"), shown = watch ? watch.textContent : "";
      if (watch && window.MutationObserver) new MutationObserver(function () {
        paintRow(card); paintSheet(card);
        /* 價格真的變了才閃一下 */
        var now = watch.textContent;
        if (now !== shown && drawn && watch.animate && !reduce.matches) watch.animate([{opacity: .25}, {opacity: 1}], {duration: 420, easing: "cubic-bezier(.22,.8,.26,1)"});
        shown = now;
      })
        .observe(watch, {childList: true, characterData: true, subtree: true});

      /* 往下拉就收起來 */
      if (window.StockBotMotion) StockBotMotion.attach(box, box.querySelector(".p4-top"));
    });
    /* 整列點下去就拉出面板，不走一般展開的高度動畫 */
    app.addEventListener("click", function (e) {
      var row = e.target.closest(".p3-card > .position-more > summary");
      if (!row) return;
      e.preventDefault(); e.stopPropagation();
      tapped = e.detail > 0;
      row.parentElement.open = true;
    }, true);
    app.addEventListener("click", function (e) {
      if (!e.target.closest("[data-p4-trend]")) return;
      var tab = app.querySelector('[data-p2-view="trend"]');
      var month = app.querySelector('[data-p3-period="1m"]');
      tab.click(); if (month && !month.disabled) month.click(); tab.scrollIntoView({block: "start", behavior: reduce.matches ? "auto" : "smooth"});
    });
    app.addEventListener("click", function (e) {
      var box = e.target.closest("dialog.p4-sheet");
      if (!box) return;
      if (e.target === box || e.target.closest("[data-p4-close]")) { if (window.StockBotMotion) StockBotMotion.close(box); else box.close(); return; }
      var more = e.target.closest("[data-p4-more]");
      if (more) {
        var body = box.querySelector(".p4-more"), show = body.hidden;
        body.hidden = !show; more.setAttribute("aria-expanded", String(show));
        if (show) body.scrollIntoView({block: "nearest"});
        else box.querySelectorAll("details.trend,details.chipdist,details.lots").forEach(function (d) { d.open = false; });
      }
      if (e.target.closest("[data-p2-sell],[data-p3-open]")) setTimeout(function () {
        var open = box.querySelector(".position-card-actions > details[open]");
        if (open) open.scrollIntoView({block: "nearest"});
      }, 60);
    });
    /* 記買進用另一個視窗，先收起這個 */
    app.addEventListener("click", function (e) { if (e.target.closest("dialog.p4-sheet [data-p2-buy]")) closeSheets(); }, true);
    function leave() { clearTimeout(timer); closeSheets(); document.removeEventListener("stockbot:pageleaving", leave); document.removeEventListener("visibilitychange", back); }
    function back() { if (!app.isConnected) leave(); else if (!document.hidden && state.open) load(); }
    document.addEventListener("stockbot:pageleaving", leave);
    document.addEventListener("visibilitychange", back);
    app.__p4Load = load;
    load();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind, {once: true}); else bind();
  document.addEventListener("stockbot:page-ready", bind);
  document.addEventListener("stockbot:pagecontentready", bind);
  document.addEventListener("stockbot:noticesready", function () { var app = document.getElementById("portfolio-v2"); if (app && app.__p4Load) app.__p4Load(); });
})();
