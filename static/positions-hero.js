/* 持股頁（新版）：主卡裡的組合 vs 加權指數小走勢、排序膠囊、展開區的三個連結。
 * 數字都由伺服器算好（和原本「組合 vs 加權指數」同一套報酬），這裡只負責畫與切換。 */
(function () {
  "use strict";
  var KEY = "stockbot_positions_trend_period";
  var NS = "http://www.w3.org/2000/svg";
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  function el(tag, attrs) {
    var node = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }
  function sign(v, digits) {
    if (v == null || !isFinite(v)) return "—";
    return (v >= 0 ? "+" : "") + Number(v).toFixed(digits == null ? 1 : digits) + "%";
  }

  function drawChart(box, series, period, animate) {
    var plot = box.querySelector("[data-p3-plot]"), legend = box.querySelector("[data-p3-legend]");
    var rows = series[period];
    if (!plot || !rows || rows.length < 2) return;
    var W = 320, H = 112, PT = 8, PB = 6;
    var vals = [];
    rows.forEach(function (r) { vals.push(r[1]); if (r[2] != null) vals.push(r[2]); });
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    if (hi - lo < 1) { var mid = (hi + lo) / 2; lo = mid - 0.5; hi = mid + 0.5; }
    var n = rows.length;
    function x(i) { return (i / (n - 1)) * W; }
    function y(v) { return PT + (1 - (v - lo) / (hi - lo)) * (H - PT - PB); }
    var port = rows.map(function (r, i) { return x(i).toFixed(1) + "," + y(r[1]).toFixed(1); });
    var market = [];
    rows.forEach(function (r, i) { if (r[2] != null) market.push(x(i).toFixed(1) + "," + y(r[2]).toFixed(1)); });

    var svg = el("svg", {viewBox: "0 0 " + W + " " + H, preserveAspectRatio: "none", "class": "p3-chart-svg", role: "img",
      "aria-label": "我的組合與加權指數走勢"});
    var defs = el("defs");
    var grad = el("linearGradient", {id: "p3-area-grad", x1: "0", y1: "0", x2: "0", y2: "1"});
    grad.appendChild(el("stop", {offset: "0", "stop-color": "#ff8f86", "stop-opacity": ".32"}));
    grad.appendChild(el("stop", {offset: "1", "stop-color": "#ff8f86", "stop-opacity": "0"}));
    defs.appendChild(grad); svg.appendChild(defs);
    if (lo < 0 && hi > 0) svg.appendChild(el("line", {x1: 0, x2: W, y1: y(0), y2: y(0), "class": "p3-zero"}));
    svg.appendChild(el("path", {d: "M" + port.join(" L") + " L" + W + "," + H + " L0," + H + " Z", "class": "p3-area"}));
    if (market.length > 1) svg.appendChild(el("polyline", {points: market.join(" "), "class": "p3-market"}));
    var line = el("polyline", {points: port.join(" "), "class": "p3-port"});
    svg.appendChild(line);
    var last = rows[n - 1];
    plot.replaceChildren(svg);
    var dot = document.createElement("i");
    dot.className = "p3-chart-dot";
    dot.style.top = (y(last[1]) / H * 100) + "%";
    plot.appendChild(dot);

    if (animate && !reduce && line.getTotalLength) {
      var len = line.getTotalLength();
      line.style.strokeDasharray = len; line.style.strokeDashoffset = len;
      line.getBoundingClientRect();
      line.style.transition = "stroke-dashoffset .9s cubic-bezier(.32,.72,0,1)";
      line.style.strokeDashoffset = "0";
      dot.style.opacity = "0";
      setTimeout(function () { dot.style.opacity = ""; }, 820);
    }

    if (legend) {
      var mine = last[1], bench = last[2];
      var html = '<span class="p3-lg-port"><i></i>我的組合 <b>' + sign(mine) + "</b></span>";
      if (bench != null) {
        var diff = mine - bench;
        html += '<span class="p3-lg-mkt"><i></i>加權指數 <b>' + sign(bench) + "</b></span>" +
          '<span class="p3-lg-diff ' + (diff >= 0 ? "win" : "lose") + '">' + (diff >= 0 ? "贏大盤 " : "輸大盤 ") +
          Math.abs(diff).toFixed(1) + " 點</span>";
      }
      legend.innerHTML = html;
    }
    box.querySelectorAll("[data-p3-period]").forEach(function (b) {
      b.setAttribute("aria-selected", b.dataset.p3Period === period ? "true" : "false");
    });
  }


  /* ---- 持股清單的迷你走勢跟著主卡期間 ---------------------------------- */
  var yearSeries = null, yearLoading = null;
  function sliceFor(period, dates, closes) {
    var n = closes.length;
    if (period === "1m") return closes.slice(Math.max(0, n - 21));
    if (period === "ytd") {
      var last = dates[n - 1] || "", year = last.slice(0, 4), out = [];
      if (!year) return closes;
      for (var i = 0; i < n; i++) if ((dates[i] || "").slice(0, 4) === year) out.push(closes[i]);
      return out;
    }
    return closes; /* 3m：3 個月序列全部；1y／all：一年序列全部 */
  }
  function paintSpark(svg, values) {
    if (!values || values.length < 2) return;
    var lo = Math.min.apply(null, values), hi = Math.max.apply(null, values), span = (hi - lo) || 1;
    var step = 68 / (values.length - 1);
    var pts = values.map(function (c, i) { return (2 + i * step).toFixed(1) + "," + (2 + (1 - (c - lo) / span) * 22).toFixed(1); });
    var line = svg.querySelector("polyline");
    if (line) line.setAttribute("points", pts.join(" "));
    var first = values[0], last = values[values.length - 1];
    svg.classList.remove("up", "down", "flat");
    svg.classList.add(last > first ? "up" : last < first ? "down" : "flat");
  }
  function loadYear() {
    if (yearSeries) return Promise.resolve(yearSeries);
    if (yearLoading) return yearLoading;
    var token = "";
    try { token = new URLSearchParams(location.search).get("t") || ""; } catch (e) {}
    yearLoading = fetch("/web/api/positions/sparklines" + (token ? "?t=" + encodeURIComponent(token) : ""), {credentials: "same-origin"})
      .then(function (r) { return r.ok ? r.json() : {series: {}}; })
      .then(function (data) { yearSeries = (data && data.series) || {}; return yearSeries; })
      .catch(function () { yearLoading = null; return {}; });
    return yearLoading;
  }
  function updateSparks(app, period) {
    var cards = app.querySelectorAll(".p3-card[data-position-code]");
    function short() {
      cards.forEach(function (card) {
        var svg = card.querySelector("svg.p3-spark[data-p3-closes]");
        if (!svg) return;
        var closes = svg.dataset.p3Closes.split(",").map(Number), dates = (svg.dataset.p3Dates || "").split(",");
        paintSpark(svg, sliceFor(period, dates, closes));
      });
    }
    if (period === "1m" || period === "3m") { short(); return; }
    loadYear().then(function (series) {
      cards.forEach(function (card) {
        var svg = card.querySelector("svg.p3-spark[data-p3-closes]"), item = series[card.dataset.positionCode];
        if (!svg) return;
        if (!item) { paintSpark(svg, svg.dataset.p3Closes.split(",").map(Number)); return; }
        paintSpark(svg, sliceFor(period, item.d || [], item.c || []));
      });
    });
  }

  function bindChart(app) {
    var box = app.querySelector("[data-p3-chart]");
    if (!box || box.dataset.p3Bound === "1") return;
    box.dataset.p3Bound = "1";
    var series = {};
    try { series = JSON.parse((box.querySelector("[data-p3-series]") || {}).textContent || "{}") || {}; } catch (e) { series = {}; }
    var keys = ["1m", "3m", "ytd", "1y", "all"].filter(function (k) { return series[k] && series[k].length > 1; });
    if (!keys.length) return;
    var period = "3m";
    try { period = localStorage.getItem(KEY) || "3m"; } catch (e) {}
    if (keys.indexOf(period) < 0) period = keys.indexOf("3m") >= 0 ? "3m" : keys[keys.length - 1];
    drawChart(box, series, period, true);
    if (period !== "3m") updateSparks(app, period);
    box.querySelectorAll("[data-p3-period]").forEach(function (b) {
      b.addEventListener("click", function () {
        if (b.disabled) return;
        period = b.dataset.p3Period;
        try { localStorage.setItem(KEY, period); } catch (e) {}
        drawChart(box, series, period, true);
        updateSparks(app, period);
      });
    });
  }

  function bindSort(app) {
    var bar = app.querySelector(".p3-sort"), select = app.querySelector("[data-p2-sort]");
    if (!bar || !select || bar.dataset.p3Bound === "1") return;
    bar.dataset.p3Bound = "1";
    function sync() {
      var v = select.value === "weight" || select.value === "pl" ? "value" : select.value;
      bar.querySelectorAll("[data-p3-sort]").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.p3Sort === v ? "true" : "false"); });
    }
    bar.querySelectorAll("[data-p3-sort]").forEach(function (b) {
      b.addEventListener("click", function () {
        select.value = b.dataset.p3Sort;
        select.dispatchEvent(new Event("change", {bubbles: true}));
        sync();
      });
    });
    sync();
  }

  function bindLinks(app) {
    if (app.dataset.p3Links === "1") return;
    app.dataset.p3Links = "1";
    app.addEventListener("click", function (e) {
      // 按「賣出」時收起其他面板，只留賣出表單。
      var sell = e.target.closest && e.target.closest("[data-p2-sell]");
      if (sell && app.contains(sell)) {
        var box = sell.closest(".position-card-actions");
        if (box) {
          box.querySelectorAll("details.trend,details.chipdist,details.lots").forEach(function (d) { d.open = false; });
          box.querySelectorAll("[data-p3-open]").forEach(function (x) { x.setAttribute("aria-expanded", "false"); });
        }
        return;
      }
      var b = e.target.closest && e.target.closest("[data-p3-open]");
      if (!b || !app.contains(b)) return;
      var actions = b.closest(".position-card-actions");
      if (!actions) return;
      var target = actions.querySelector("details." + b.dataset.p3Open);
      if (!target) return;
      var opening = !target.open;
      actions.querySelectorAll("details.trend,details.chipdist,details.lots,details.sellbox-all").forEach(function (d) { if (d !== target) d.open = false; });
      actions.querySelectorAll("[data-p3-open]").forEach(function (x) { x.setAttribute("aria-expanded", x === b && opening ? "true" : "false"); });
      target.open = opening;
    });
  }

  function bind() {
    var app = document.getElementById("portfolio-v2");
    if (!app) return;
    bindChart(app); bindSort(app); bindLinks(app);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind, {once: true}); else bind();
  document.addEventListener("stockbot:page-ready", bind);
  document.addEventListener("stockbot:pagecontentready", bind);
})();
