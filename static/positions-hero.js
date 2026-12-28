/* 持股頁（新版）：走勢分頁的組合 vs 加權指數、表頭排序、展開區的三個連結。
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

  // 圖例的百分比跟著線一起到；最後一定放回原本的文字。
  function count(nodes, ms) {
    var ends = nodes.map(function (node) { return [node, node.textContent, parseFloat(node.textContent)]; }), start = performance.now();
    (function step(now) {
      var p = Math.min(1, (now - start) / ms), k = 1 - Math.pow(1 - p, 3);
      ends.forEach(function (end) { var only = end[0].firstChild, text = p < 1 && isFinite(end[2]) ? sign(end[2] * k) : end[1]; if (only && only.nodeType === 3 && !only.nextSibling) only.data = text; else end[0].textContent = text; });
      if (p < 1 && nodes[0].isConnected) requestAnimationFrame(step);
    })(start);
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

    var axis = box.querySelector("[data-p3-dates]");
    if (axis) {
      var cross = String(rows[0][0]).slice(0, 4) !== String(last[0]).slice(0, 4);
      axis.replaceChildren.apply(axis, [rows[0], rows[Math.floor((n - 1) / 2)], last].map(function (r) {
        var day = String(r[0]).split("-").map(Number), node = document.createElement("span");
        node.textContent = (cross ? day[0] + "/" : "") + day[1] + "/" + day[2];
        return node;
      }));
    }

    // 由左往右揭開。不用虛線位移：線設了「粗細不隨縮放」，Safari 算虛線時用的是螢幕長度，
    // 和 getTotalLength 給的長度對不上，後段的線會一直缺著。
    var mineAt = rows.map(function (r, i) { return [x(i), y(r[1])]; }), marketAt = [], depth = window.StockBotDepth, before = plot.chart;
    rows.forEach(function (r, i) { if (r[2] != null) marketAt.push([x(i), y(r[2])]); });
    plot.chart = {period: period, mine: mineAt, market: marketAt};
    if (depth) depth.scrub(svg, plot, mineAt, function (i) {
      return [String(rows[i][0]).slice(2).replace(/-/g, "/"), [["我", sign(rows[i][1])]].concat(rows[i][2] == null ? [] : [["大盤", sign(rows[i][2])]])];
    });
    if (animate && depth && !depth.still() && plot.getClientRects().length) {
      dot.style.opacity = "0";
      var land = function () { dot.style.opacity = ""; };
      if (before && before.period !== period && before.market.length > 1 && marketAt.length > 1) {
        // 換期間：舊的線直接長成新的線。
        var area = svg.querySelector(".p3-area"), other = svg.querySelector(".p3-market"), text = function (line) { return line.map(function (p) { return p[0].toFixed(1) + "," + p[1].toFixed(1); }).join(" "); };
        var shape = area.getAttribute("d");
        depth.morph([[before.mine, mineAt], [before.market, marketAt]], W, 420, function (lines) {
          if (!svg.isConnected) return false;
          line.setAttribute("points", text(lines[0])); other.setAttribute("points", text(lines[1]));
          area.setAttribute("d", "M" + text(lines[0]).replace(/ /g, " L") + " L" + W + "," + H + " L0," + H + " Z");
        }, function () { line.setAttribute("points", port.join(" ")); other.setAttribute("points", market.join(" ")); area.setAttribute("d", shape); land(); });
      } else depth.comet(svg, plot, mineAt, 1200, land);
    } else if (animate && !reduce && svg.animate) {
      svg.animate([{clipPath: "inset(-6px 100% -6px -6px)"}, {clipPath: "inset(-6px -6px -6px -6px)"}],
        {duration: 900, easing: "cubic-bezier(.22,.8,.26,1)"});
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
          Math.abs(diff).toFixed(1) + " 個百分點</span>";
      }
      var skipped = (series.skipped || {})[period];
      if (skipped) html += '<small class="p3-lg-skip" style="flex-basis:100%;opacity:.75">有 ' + Number(skipped) + " 天紀錄對不起來，組合沒算</small>";
      legend.innerHTML = html;
      if (animate && !reduce && legend.offsetParent) count(Array.prototype.slice.call(legend.querySelectorAll("b")), 900);
    }
    box.querySelectorAll("[data-p3-period]").forEach(function (b) {
      b.setAttribute("aria-selected", b.dataset.p3Period === period ? "true" : "false");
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
    /* 走勢收在分頁裡，切過去時再畫一次，才看得到線畫出來 */
    var tab = app.querySelector('[data-p2-view="trend"]');
    if (tab) tab.addEventListener("click", function () { drawChart(box, series, period, true); });
    box.querySelectorAll("[data-p3-period]").forEach(function (b) {
      b.addEventListener("click", function () {
        if (b.disabled) return;
        period = b.dataset.p3Period;
        try { localStorage.setItem(KEY, period); } catch (e) {}
        drawChart(box, series, period, true);
      });
    });
  }

  function bindSort(app) {
    var bar = app.querySelector(".p3-sort"), select = app.querySelector("[data-p2-sort]");
    if (!bar || !select || bar.dataset.p3Bound === "1") return;
    bar.dataset.p3Bound = "1";
    /* 表頭點一下照那欄排，再點一下反過來，第三下回到預設的市值；以前存的「報酬率」算在損益欄 */
    function sync() {
      var v = select.value === "pct" ? "pl" : select.value;
      bar.querySelectorAll("[data-p3-sort]").forEach(function (b) { 
        b.setAttribute("aria-pressed", b.dataset.p3Sort === v ? "true" : "false");
        b.dataset.dir = b.dataset.p3Sort === v ? select.dataset.dir || "" : "";
      });
    }
    bar.querySelectorAll("[data-p3-sort]").forEach(function (b) {
      b.addEventListener("click", function () {
        var on = b.getAttribute("aria-pressed") === "true", flipped = select.dataset.dir === "flip";
        select.value = on && flipped ? "value" : b.dataset.p3Sort;
        select.dataset.dir = on && !flipped ? "flip" : "";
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
