(() => {
  const storageKey = "stockbot-industry-favorites-v1";
  function state() {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "{}");
      return saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
    } catch (_) { return {}; }
  }
  function render() {
    const root = document.querySelector("#industry-map");
    if (!root) return;
    const favorites = state();
    const list = root.querySelector("[data-im-favorites]");
    if (list) {
      list.replaceChildren();
      Object.entries(favorites).filter(([key]) => /^[it]_[a-f0-9]{12}$/.test(key))
        .forEach(([key, name]) => {
          const link = document.createElement("a");
          link.dataset.appNav = "1";
          link.href = "/web/industry-map?group=" + encodeURIComponent(key);
          link.textContent = String(name);
          list.append(link);
        });
      list.closest(".im-rail").hidden = !list.childElementCount;
    }
    const button = root.querySelector("[data-im-fav]");
    if (button) {
      const saved = Object.hasOwn(favorites, button.dataset.imFav);
      button.setAttribute("aria-pressed", String(saved));
      button.textContent = saved ? "★ 已收藏" : "☆ 收藏";
    }
  }
  document.addEventListener("click", (event) => {
    const button = event.target.closest("#industry-map [data-im-fav]");
    if (!button) return;
    const key = button.dataset.imFav;
    if (!/^[it]_[a-f0-9]{12}$/.test(key)) return;
    const favorites = state();
    if (Object.hasOwn(favorites, key)) delete favorites[key];
    else favorites[key] = button.closest("header").querySelector("h2").textContent;
    try { localStorage.setItem(storageKey, JSON.stringify(favorites)); }
    catch (_) { return; }
    render();
  });
  document.addEventListener("stockbot:pagecontentready", render);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", render);
  else render();
  function pickRotation(root, value) {
    const expanded = root.querySelector('[data-im-trail-toggle][aria-expanded="true"]');
    if (expanded) setTrail(root, expanded, false);
    root.classList.toggle("has-pick", value !== "");
    root.dataset.imSelected = value;
    root.querySelectorAll("button[data-im-pick]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.imPick === value));
    });
    root.querySelectorAll("[data-im-series]").forEach((group) => {
      group.classList.toggle("is-active", group.dataset.imSeries === value);
    });
    root.querySelectorAll("[data-im-reading]").forEach((reading) => {
      reading.hidden = reading.dataset.imReading !== value;
    });
    root.querySelector("[data-im-hint]").hidden = value !== "";
  }
  function setTrail(root, button, visible) {
    root.classList.toggle("shows-trail", visible);
    button.setAttribute("aria-expanded", String(visible));
    button.textContent = visible ? "收起近期變化" : "顯示近期變化";
    button.nextElementSibling.hidden = !visible;
  }
  function pickDate(root, index) {
    const input = root.querySelector("input[type=range]");
    const reading = root.querySelector("[data-im-history-value='" + index + "']");
    if (!reading) return;
    input.value = index;
    input.setAttribute("aria-valuetext", reading.querySelector("small").textContent);
    root.querySelectorAll("[data-im-history-value]").forEach((item) => item.hidden = item !== reading);
    const x = Number(reading.dataset.x);
    root.querySelector("[data-im-history-guide]").setAttribute("d", "M" + x + " 24V164");
    for (const key of ["a", "b"]) {
      const dot = root.querySelector("[data-im-history-" + key + "]");
      const y = reading.dataset["y" + key.toUpperCase()];
      dot.toggleAttribute("hidden", !y);
      if (y) {
        dot.setAttribute("cx", String(x));
        dot.setAttribute("cy", y);
      }
    }
  }
  function initCharts() {
    document.querySelectorAll("[data-im-rotation]:not([data-im-ready])").forEach((root) => {
      root.dataset.imReady = "1";
      const chips = root.querySelectorAll("button[data-im-pick]");
      if (chips.length === 1) pickRotation(root, chips[0].dataset.imPick);
    });
    document.querySelectorAll("[data-im-history]:not([data-im-ready])").forEach((root) => {
      root.dataset.imReady = "1";
      pickDate(root, Number(root.querySelector("input").value));
    });
  }
  document.addEventListener("click", (event) => {
    const toggle = event.target.closest("[data-im-trail-toggle]");
    if (toggle) {
      setTrail(toggle.closest("[data-im-rotation]"), toggle, toggle.getAttribute("aria-expanded") === "false");
      return;
    }
    const target = event.target.closest("[data-im-rotation] [data-im-pick]");
    if (target) {
      const root = target.closest("[data-im-rotation]");
      const value = target.dataset.imPick;
      pickRotation(root, root.dataset.imSelected === value ? "" : value);
      return;
    }
    const svg = event.target.closest("svg.im-history-plot");
    if (!svg || !svg.getScreenCTM()) return;
    const root = svg.closest("[data-im-history]");
    const point = svg.createSVGPoint();
    point.x = event.clientX;
    point.y = event.clientY;
    const pos = point.matrixTransform(svg.getScreenCTM().inverse());
    const max = Number(root.querySelector("input").max);
    pickDate(root, Math.max(0, Math.min(max, Math.round((pos.x - 49) * max / 288))));
  });
  document.addEventListener("input", (event) => {
    const input = event.target.closest("[data-im-history] input[type=range]");
    if (input) pickDate(input.closest("[data-im-history]"), Number(input.value));
  });
  document.addEventListener("stockbot:pagecontentready", initCharts);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initCharts);
  else initCharts();
  const boardStorageKey = "stockbot-industry-board-v1";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let scrollObserver = null;
  let pendingTile = "";
  let viewFrame = 0;
  const rankingViews = new WeakMap();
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
  function conceptStockPanel(row, href, quotes, period) {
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
          ? `${value > 0 ? "+" : ""}${value.toFixed(2)}${period === "5" ? " 百分點" : "%"}`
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
    const fiveDay = period === "5";
    for (const label of ["成分股", "收盤價", fiveDay ? "近 5 日漲跌" : "當日漲跌"]) {
      const cell = document.createElement("span");
      cell.textContent = label;
      heading.append(cell);
    }
    panel.append(heading);
    const changeIndex = fiveDay ? 3 : 2;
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
      link.href = "/web/market?" + new URLSearchParams({code});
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
    if (fiveDay && hasMissing) {
      const note = document.createElement("small");
      note.textContent = "— 表示該股缺少完整 5 日行情";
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
  function rankingRow(row, period, scope, quotes, expanded) {
    const item = document.createElement("li");
    const group = document.createElement("details");
    group.className = "im-concept-group";
    const summary = document.createElement("summary");
    summary.className = "im-concept-summary";
    const params = new URLSearchParams({view: "concept-strength", days: period, group: row.key});
    if (scope === "small") params.set("sample", "small");
    summary.dataset.imKey = row.key;
    const rank = document.createElement("span");
    rank.className = "im-concept-rank";
    rank.textContent = row.rank;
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
    summary.append(rank, name, conceptTrend(row.trend || [], row.tone), value, arrow);
    group.append(summary);
    function fill() {
      if (group.open && group.childElementCount === 1) {
        group.append(conceptStockPanel(row, "/web/industry-map?" + params, quotes, period));
      }
    }
    group.open = expanded;
    fill();
    group.addEventListener("toggle", fill);
    item.append(group);
    return item;
  }
  function initRanking(board, saved) {
    if (!board || !board.dataset.imRankings || rankingViews.has(board)) return;
    const rankings = JSON.parse(board.dataset.imRankings);
    const quotes = JSON.parse(board.dataset.imConceptQuotes || '{"groups":{},"stocks":{}}');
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
    const restored = saved?.ranking || {};
    let period = Object.hasOwn(rankings, restored.period) ? restored.period : board.dataset.imPeriod;
    let limit = Number.isFinite(restored.limit) ? restored.limit : Number(board.dataset.imLimit);
    const categories = new Set();
    for (const entry of Object.values(rankings)) {
      for (const rows of Object.values(entry.scopes)) {
        for (const row of rows) categories.add(row.category);
      }
    }
    for (const label of [...categories].sort((a, b) => a.localeCompare(b, "zh-Hant"))) {
      category.add(new Option(label, label));
    }
    search.value = typeof restored.search === "string" ? restored.search : "";
    category.value = categories.has(restored.category) ? restored.category : "";
    order.value = restored.order === "weak" ? "weak" : "strong";
    scope.value = restored.scope === "small" || restored.scope === "main" ? restored.scope : board.dataset.imScope;
    let visible = 0;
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
        rankingRow(row, period, scope.value, quotes, expanded.has(row.key))));
      board.querySelector("[data-im-rank-heading]").textContent = current.heading;
      board.querySelector("[data-im-rank-note]").textContent = current.note;
      if (rankUnit) rankUnit.textContent = period === "5"
        ? "近 20 個交易日 · 5 日相對強弱走勢"
        : "近 20 個交易日 · 每日漲跌走勢";
      count.textContent = rows.length ? `顯示 ${visible} / ${rows.length} 個題材` : "沒有符合條件且有有效行情的題材。";
      if (refine) {
        const filters = [category.value, scope.value === "small" ? "小樣本" : ""].filter(Boolean);
        refine.querySelector("summary").textContent = filters.length ? filters.join(" · ") : "篩選範圍";
      }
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
      period = button.dataset.imRankPeriod;
      applyFilters();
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
  }
  function boards() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(boardStorageKey) || "{}");
      return saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
    } catch (_) { return {}; }
  }
  function seriesGroup(rotation, id) {
    if (!rotation || id === undefined || id === "") return "";
    const reading = Array.from(rotation.querySelectorAll("[data-im-reading]"))
      .find((item) => item.dataset.imReading === id);
    const link = reading && reading.querySelector("a");
    return link ? new URL(link.href).searchParams.get("group") : "";
  }
  function saveBoard() {
    const board = document.querySelector("#industry-map [data-im-board]");
    if (!board) return;
    const key = board.dataset.imBoard;
    const rotation = document.querySelector("#industry-map [data-im-rotation]");
    const saved = boards();
    const tile = pendingTile || (saved[key] && saved[key].tile) || "";
    delete saved[key];
    saved[key] = {
      scroll: window.scrollY,
      pick: seriesGroup(rotation, rotation && rotation.dataset.imSelected),
      tile: tile,
      ranking: rankingViews.get(board)?.()
    };
    try {
      sessionStorage.setItem(boardStorageKey, JSON.stringify(Object.fromEntries(Object.entries(saved).slice(-8))));
    } catch (_) {}
  }
  function stopReveal() {
    if (viewFrame) cancelAnimationFrame(viewFrame);
    viewFrame = 0;
    if (scrollObserver) scrollObserver.disconnect();
    scrollObserver = null;
  }
  function revealOnScroll(root) {
    if (reduceMotion.matches || !("IntersectionObserver" in window)) return;
    scrollObserver = new IntersectionObserver((entries, observer) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("im-reveal");
        observer.unobserve(entry.target);
      }
    }, {threshold: 0.1, rootMargin: "0px 0px -22px 0px"});
    root.querySelectorAll(".im-tile, .im-section:not([data-im-board]):not(.im-detail), .im-related").forEach((item) => {
      // Already seen content stays steady when returning to a lower scroll position.
      if (item.getBoundingClientRect().bottom > 0 && !item.classList.contains("im-reveal")) {
        scrollObserver.observe(item);
      }
    });
  }
  function initBoardView() {
    stopReveal();
    pendingTile = "";
    const root = document.querySelector("#industry-map");
    if (!root) return;
    const board = root.querySelector("[data-im-board]");
    const saved = board ? boards()[board.dataset.imBoard] : null;
    initRanking(board, saved);
    if (saved) {
      const rotation = root.querySelector("[data-im-rotation]");
      if (rotation && saved.pick) {
        const chip = Array.from(rotation.querySelectorAll("button[data-im-pick]"))
          .find((button) => seriesGroup(rotation, button.dataset.imPick) === saved.pick);
        if (chip) pickRotation(rotation, chip.dataset.imPick);
      }
      const tile = Array.from(board.querySelectorAll("[data-im-key]"))
        .find((item) => item.dataset.imKey === saved.tile);
      if (tile) tile.classList.add("im-returned-tile");
    }
    // The app shell restores its own position synchronously after pagecontentready.
    viewFrame = requestAnimationFrame(() => {
      viewFrame = 0;
      if (!root.isConnected) return;
      if (saved && Number.isFinite(saved.scroll)) {
        window.scrollTo({top: Math.max(0, saved.scroll), behavior: "instant"});
      }
      revealOnScroll(root);
    });
  }
  document.addEventListener("click", (event) => {
    const link = event.target.closest("#industry-map a[href]");
    if (!link) return;
    const jumps = link.closest(".im-jumps");
    if (jumps) {
      const section = document.getElementById(link.hash.slice(1));
      if (!section) return;
      event.preventDefault();
      jumps.querySelectorAll("a").forEach((item) => item.removeAttribute("aria-current"));
      link.setAttribute("aria-current", "location");
      const previous = jumps.parentElement.querySelector(".im-jump-target");
      if (previous) previous.classList.remove("im-jump-target");
      section.classList.add("im-jump-target");
      section.querySelector("h2").focus({preventScroll: true});
      section.scrollIntoView({block: "start", behavior: reduceMotion.matches ? "instant" : "smooth"});
      return;
    }
    if (link.classList.contains("im-source-jump")) {
      const row = document.getElementById(link.hash.slice(1));
      if (!row) return;
      event.preventDefault();
      row.scrollIntoView({block: "center", behavior: reduceMotion.matches ? "instant" : "smooth"});
      row.querySelector("a").focus({preventScroll: true});
      return;
    }
    const board = document.querySelector("#industry-map [data-im-board]");
    if (board && link.origin === location.origin) {
      const group = new URL(link.href).searchParams.get("group");
      if (group) {
        pendingTile = group;
        saveBoard();
      }
    }
  }, true);
  document.addEventListener("stockbot:pageleaving", () => {
    saveBoard();
    stopReveal();
  });
  window.addEventListener("pagehide", () => {
    saveBoard();
    stopReveal();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) initBoardView();
  });
  document.addEventListener("stockbot:pagecontentready", initBoardView);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initBoardView);
  else initBoardView();
})();
