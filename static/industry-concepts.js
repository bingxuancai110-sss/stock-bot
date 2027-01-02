(() => {
  if (window.stockbotConceptPeriodsReady) return;
  window.stockbotConceptPeriodsReady = true;
  const storageKey = "stockbot-industry-concept-rankings-v2";
  function restore() {
    try { return JSON.parse(sessionStorage.getItem(storageKey) || "{}") || {}; }
    catch (_) { return {}; }
  }
  const rankingViews = new WeakMap();
  // 走勢和成分股打開排行才抓；同一個交易日抓過的留著，來回切換不用再等。
  const store = {day: null, ready: {}, waiting: {}};
  function need(day, part) {
    if (store.day !== day) Object.assign(store, {day, ready: {}, waiting: {}});
    const {ready, waiting} = store;
    if (!waiting[part]) {
      waiting[part] = fetch("/web/industry-map/concepts?part=" + part + "&day=" + encodeURIComponent(day),
        {credentials: "same-origin"}).then((response) => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      }).then((data) => {
        if (data.scopes) {
          for (const rows of Object.values(data.scopes)) {
            for (const row of rows) row.trend = row.trend.map((value, index) => [data.days[index], value]);
          }
        }
        return ready[part] = data;
      }).catch((error) => { delete waiting[part]; throw error; });
    }
    return waiting[part];
  }
  const quoteFormat = new Intl.NumberFormat("zh-TW", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  function conceptTrend(points, tone, cursor = null) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 100 30");
    svg.setAttribute("class", "im-concept-trend " + tone);
    svg.setAttribute("aria-hidden", "true");
    const values = points.map(([, value]) => value).filter(Number.isFinite);
    if (values.length < 2) return svg;
    const floor = Math.min(0, ...values);
    const range = Math.max(0.01, Math.max(0, ...values) - floor);
    const x = (index) => 2 + index * 96 / (points.length - 1);
    const y = (value) => 27 - (value - floor) / range * 24;
    const baseline = document.createElementNS(svg.namespaceURI, "path");
    baseline.setAttribute("class", "im-trend-zero");
    baseline.setAttribute("d", `M2 ${y(0)} H98`);
    const line = document.createElementNS(svg.namespaceURI, "path");
    let start = true;
    const path = points.map(([, value], index) => {
      if (!Number.isFinite(value)) { start = true; return ""; }
      const point = `${start ? "M" : "L"}${x(index)} ${y(value)}`;
      start = false;
      return point;
    }).join(" ");
    line.setAttribute("d", path);
    svg.append(baseline, line);
    if (cursor) {
      const dot = document.createElementNS(svg.namespaceURI, "circle");
      dot.setAttribute("class", "im-trend-dot");
      dot.setAttribute("r", "2");
      svg.append(dot);
      cursor.update = (index) => {
        const value = points[index][1];
        dot.style.display = Number.isFinite(value) ? "" : "none";
        if (Number.isFinite(value)) {
          dot.setAttribute("cx", x(index));
          dot.setAttribute("cy", y(value));
        }
      };
    }
    return svg;
  }
  function conceptStockPanel(row, href, quotes, period, config) {
    const panel = document.createElement("div");
    panel.className = "im-concept-stocks";
    const points = row.trend || [];
    if (points.filter(([, value]) => Number.isFinite(value)).length >= 2) {
      const trend = document.createElement("div");
      trend.className = "im-concept-reading";
      const reading = document.createElement("output");
      const range = document.createElement("input");
      range.type = "range";
      range.min = "0";
      range.max = String(points.length - 1);
      range.value = range.max;
      range.setAttribute("aria-label", "查看交易日強弱");
      const cursor = {};
      const chart = conceptTrend(points, row.tone, cursor);
      function readDate() {
        const index = Number(range.value);
        const [date, value] = points[index];
        const measure = Number.isFinite(value)
          ? `${value > 0 ? "+" : ""}${value.toFixed(2)}${config.suffix}`
          : "資料不足";
        reading.textContent = `${date} · ${measure}`;
        range.setAttribute("aria-valuetext", reading.textContent);
        cursor.update(index);
      }
      readDate();
      range.addEventListener("input", readDate);
      trend.append(reading, chart, range);
      panel.append(trend);
    }
    const heading = document.createElement("div");
    heading.className = "im-constituent-head";
    for (const label of ["成分股", "收盤價", config.stock_label]) {
      const cell = document.createElement("span");
      cell.textContent = label;
      heading.append(cell);
    }
    panel.append(heading);
    const changeIndex = config.stock_index;
    const changeFor = (code) => {
      const value = quotes.stocks[code][changeIndex];
      return Number.isFinite(value) ? value : -Infinity;
    };
    const members = [...(quotes.groups[row.key] || [])].sort((a, b) =>
      changeFor(b) - changeFor(a) || a.localeCompare(b));
    let hasMissing = false;
    for (const code of members) {
      const stockQuote = quotes.stocks[code];
      const [name, close] = stockQuote;
      const change = stockQuote[changeIndex];
      hasMissing ||= !Number.isFinite(change);
      const link = document.createElement("a");
      link.className = "im-constituent-row";
      link.href = "/web/stock-analysis?" + new URLSearchParams({code});
      link.dataset.appNav = "1";
      const stock = document.createElement("span");
      const title = document.createElement("strong");
      title.textContent = name;
      const symbol = document.createElement("small");
      symbol.textContent = code;
      stock.append(title, symbol);
      const price = document.createElement("b");
      price.textContent = Number.isFinite(close) ? quoteFormat.format(close) : "—";
      const move = document.createElement("b");
      move.className = change > 0 ? "up" : change < 0 ? "down" : "flat";
      move.textContent = Number.isFinite(change) ? `${change > 0 ? "+" : ""}${change.toFixed(2)}%` : "—";
      link.append(stock, price, move);
      panel.append(link);
    }
    if (period !== "1" && hasMissing) {
      const note = document.createElement("small");
      note.textContent = `— 表示該股缺少完整 ${period} 日行情`;
      panel.append(note);
    }
    const detail = document.createElement("a");
    detail.className = "im-concept-detail";
    detail.href = href;
    detail.dataset.appNav = "1";
    detail.textContent = "查看完整走勢與族群分析 ›";
    panel.append(detail);
    return panel;
  }
  function rankingRow(row, period, scope, day, config, expanded) {
    const item = document.createElement("li");
    const group = document.createElement("details");
    group.className = "im-concept-group";
    const summary = document.createElement("summary");
    summary.className = "im-concept-summary";
    const params = new URLSearchParams({view: "concept-strength", days: period, group: row.key});
    if (scope === "small") params.set("sample", "small");
    summary.dataset.imKey = row.key;
    const rankCell = document.createElement("span");
    rankCell.className = "im-rank-ladder";
    const rank = document.createElement("span");
    rank.className = "im-concept-rank";
    rank.textContent = row.rank;
    rankCell.append(rank);
    if (Number.isInteger(row.previous_rank) && row.previous_rank !== row.rank) {
      const delta = row.previous_rank - row.rank;
      item.dataset.imBefore = row.previous_rank;
      item.dataset.imPlace = row.rank;
      const marker = document.createElement("span");
      const up = delta > 0;
      const places = row.previous_rank + " → " + row.rank;
      marker.className = "im-rank-move " + (up ? "up" : "down");
      marker.textContent = up ? "↑" : "↓";
      marker.title = places;
      marker.setAttribute("role", "img");
      marker.setAttribute("aria-label", (up ? "名次上升 " : "名次下降 ") + places);
      rankCell.append(marker);
    }
    const name = document.createElement("span");
    name.className = "im-concept-name";
    const title = document.createElement("strong");
    title.textContent = row.name;
    const samples = document.createElement("small");
    samples.textContent = row.samples;
    name.append(title, samples);
    const value = document.createElement("b");
    value.className = row.tone;
    value.textContent = row.measure;
    const arrow = document.createElement("span");
    arrow.className = "im-concept-chevron";
    arrow.setAttribute("aria-hidden", "true");
    arrow.textContent = "⌄";
    summary.append(rankCell, name, conceptTrend(row.trend || [], row.tone), value, arrow);
    group.append(summary);
    function fill() {
      if (!group.open || group.childElementCount > 1) return;
      const show = (quotes) => group.append(
        conceptStockPanel(row, "/web/industry-map?" + params, quotes, period, config));
      if (store.day === day && store.ready.stocks) { show(store.ready.stocks); return; }
      const note = document.createElement("p");
      note.className = "im-concept-wait";
      note.setAttribute("role", "status");
      note.textContent = "正在讀取成分股…";
      group.append(note);
      need(day, "stocks").then((quotes) => { note.remove(); show(quotes); }, () => {
        note.remove();
        group.open = false;
      });
    }
    group.open = expanded;
    fill();
    group.addEventListener("toggle", fill);
    item.append(group);
    return item;
  }
  function initRanking(board) {
    if (!board || rankingViews.has(board) || starting.has(board)) return;
    const day = board.dataset.imConceptDay;
    const first = board.dataset.imPeriod;
    if (store.day === day && store.ready[first]) { startRanking(board, day); return; }
    starting.add(board);
    board.setAttribute("aria-busy", "true");
    const done = () => { starting.delete(board); board.removeAttribute("aria-busy"); };
    need(day, first).then(() => { done(); if (board.isConnected) startRanking(board, day); }, done);
  }
  const starting = new WeakSet();
  function startRanking(board, day) {
    const rankings = store.ready;
    const rankingBatch = Number(board.dataset.imBatch);
    const list = board.querySelector("[data-im-rank-list]");
    const search = board.querySelector("[data-im-rank-search]");
    const category = board.querySelector("[data-im-rank-category]");
    const order = board.querySelector("[data-im-rank-order]");
    const scope = board.querySelector("[data-im-rank-scope]");
    const refine = board.querySelector(".im-rank-refine");
    const more = board.querySelector("[data-im-rank-more]");
    const all = board.querySelector("[data-im-rank-all]");
    const count = board.querySelector("[data-im-rank-count]");
    const rankUnit = board.querySelector("[data-im-rank-unit]");
    const periods = board.querySelectorAll("[data-im-rank-period]");
    const restored = restore();
    let period = board.dataset.imPeriod;
    let limit = Number.isFinite(restored.limit) ? restored.limit : Number(board.dataset.imLimit);
    const categories = new Set();
    for (const rows of Object.values(rankings[period].scopes)) {
      for (const row of rows) categories.add(row.category);
    }
    for (const label of [...categories].sort((a, b) => a.localeCompare(b, "zh-Hant"))) {
      category.add(new Option(label, label));
    }
    search.value = typeof restored.search === "string" ? restored.search : "";
    category.value = categories.has(restored.category) ? restored.category : "";
    order.value = restored.order === "weak" ? "weak" : "strong";
    scope.value = restored.scope === "small" || restored.scope === "main" ? restored.scope : board.dataset.imScope;
    let visible = 0;
    let asked = period;
    const openGroups = () => [...list.querySelectorAll("details[open] > summary")]
      .map((summary) => summary.dataset.imKey);
    let restoredGroups = new Set(Array.isArray(restored.expanded) ? restored.expanded : []);
    function draw() {
      const current = rankings[period];
      const query = search.value.trim().toLocaleLowerCase();
      const rows = current.scopes[scope.value].filter((row) =>
        (!category.value || row.category === category.value) &&
        (!query || [row.name, row.category].some((value) => value.toLocaleLowerCase().includes(query))));
      if (order.value === "weak") rows.reverse();
      visible = Math.min(limit, rows.length);
      const expanded = new Set([...restoredGroups, ...openGroups()]);
      restoredGroups.clear();
      list.replaceChildren(...rows.slice(0, visible).map((row) =>
        rankingRow(row, period, scope.value, day, current, expanded.has(row.key))));
      board.querySelector("[data-im-rank-note]").textContent = current.note;
      if (rankUnit) rankUnit.textContent = current.trend_label;
      count.textContent = rows.length ? `顯示 ${visible} / ${rows.length} 個題材` : "沒有符合條件且有有效行情的題材。";
      if (refine) {
        const filters = [category.value, scope.value === "small" ? "小樣本" : ""].filter(Boolean);
        refine.querySelector("summary").textContent = filters.length ? filters.join(" · ") : "篩選範圍";
      }
      list.dataset.imMovementKey = period + "|" + scope.value;
      list.dataset.imMovementOrder = order.value;
      list.dataset.imFiltered = String(Boolean(query || category.value));
      list.dispatchEvent(new CustomEvent("stockbot:industry-rankingdrawn", {bubbles:true}));
      more.hidden = all.hidden = visible >= rows.length;
      periods.forEach((button) =>
        button.setAttribute("aria-pressed", String(button.dataset.imRankPeriod === period)));
    }
    function applyFilters() {
      limit = rankingBatch;
      draw();
    }
    function expand(nextLimit) {
      const firstNew = visible;
      limit = nextLimit;
      draw();
      list.children[firstNew]?.querySelector("summary")?.focus();
    }
    periods.forEach((button) => button.addEventListener("click", () => {
      const wanted = button.dataset.imRankPeriod;
      asked = wanted;
      const show = () => {
        list.removeAttribute("aria-busy");
        if (asked !== wanted) return;
        period = wanted;
        applyFilters();
      };
      if (store.day === day && rankings[wanted]) { show(); return; }
      periods.forEach((other) => other.setAttribute("aria-pressed", String(other === button)));
      list.setAttribute("aria-busy", "true");
      need(day, wanted).then(show, () => {
        list.removeAttribute("aria-busy");
        if (asked === wanted) periods.forEach((other) =>
          other.setAttribute("aria-pressed", String(other.dataset.imRankPeriod === period)));
      });
    }));
    search.addEventListener("input", applyFilters);
    [category, order, scope].forEach((field) => field.addEventListener("change", applyFilters));
    more.addEventListener("click", () => expand(visible + rankingBatch));
    all.addEventListener("click", () => expand(Number.MAX_SAFE_INTEGER));
    rankingViews.set(board, () => ({
      period, limit, search: search.value, category: category.value, order: order.value,
      scope: scope.value, expanded: openGroups()
    }));
    draw();
    board.querySelectorAll("[data-im-rank-controls]:not(.im-rank-columns)").forEach((element) => {
      element.hidden = false;
    });
    need(day, "stocks").catch(() => {});
  }
  function currentBoard() {
    return document.querySelector("[data-im-concept-day]");
  }
  function init() { initRanking(currentBoard()); }
  function save() {
    const getState = rankingViews.get(currentBoard());
    if (!getState) return;
    try { sessionStorage.setItem(storageKey, JSON.stringify(getState())); }
    catch (_) {}
  }
  document.addEventListener("stockbot:pagecontentready", init);
  document.addEventListener("stockbot:pageleaving", save);
  document.addEventListener("stockbot:industry-panelleaving", save);
  window.addEventListener("pagehide", save);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
