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
    root.classList.remove("im-moving");
    root.querySelectorAll(".im-day-animation").forEach(item => item.remove());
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
  let rotationFrame = 0;
  function animateRotation(root, value) {
    cancelAnimationFrame(rotationFrame);
    root.querySelectorAll(".im-day-animation").forEach(item => item.remove());
    if (reduceMotion.matches) return;
    const series = Array.from(root.querySelectorAll("[data-im-from-x]"))
      .find(item => item.dataset.imSeries === value);
    if (!series) return;
    const dot = series.querySelector(".im-current-dot");
    const x = Number(dot.getAttribute("cx"));
    const y = Number(dot.getAttribute("cy"));
    const fromX = Number(series.dataset.imFromX);
    const fromY = Number(series.dataset.imFromY);
    if (Math.hypot(x - fromX, y - fromY) < 1) return;

    const make = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);
    const group = make("g"), line = make("line"), moving = make("circle");
    group.setAttribute("class", "im-day-animation");
    group.setAttribute("aria-hidden", "true");
    line.setAttribute("x1", fromX);
    line.setAttribute("y1", fromY);
    moving.setAttribute("r", "5.5");
    group.append(line, moving);
    series.append(group);
    root.classList.add("im-moving");

    function step(time, start) {
      if (!group.isConnected) return;
      const progress = Math.min(1, (time - start) / 450);
      const eased = 1 - (1 - progress) ** 3;
      const px = fromX + (x - fromX) * eased;
      const py = fromY + (y - fromY) * eased;
      line.setAttribute("x2", px);
      line.setAttribute("y2", py);
      moving.setAttribute("cx", px);
      moving.setAttribute("cy", py);
      if (progress < 1) rotationFrame = requestAnimationFrame(next => step(next, start));
      else {
        root.classList.remove("im-moving");
        if (series.dataset.imCrossed === "true" && moving.animate) {
          const pulse = moving.animate([{strokeWidth:7,opacity:.5},{strokeWidth:2,opacity:1}],
            {duration:390,easing:"ease-out"});
          pulse.finished.then(() => moving.remove(), () => moving.remove());
        } else moving.remove();
      }
    }
    step(performance.now(), performance.now());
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
      const next = root.dataset.imSelected === value ? "" : value;
      pickRotation(root, next);
      if (next) animateRotation(root, next);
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
  let heatTransition;
  function heatTiles(board) {
    const grid = board?.querySelector(".im-grid");
    if (!grid) return new Map();
    const base = grid.getBoundingClientRect();
    return new Map(Array.from(grid.querySelectorAll(".im-tile[data-im-key]"), tile => {
      const rect = tile.getBoundingClientRect();
      return [tile.dataset.imKey, {tile, x:rect.left - base.left, y:rect.top - base.top,
        color:getComputedStyle(tile).backgroundColor}];
    }));
  }
  document.addEventListener("submit", event => {
    const form = event.target.closest("#industry-map .im-controls:not(.im-detail-controls)");
    const board = document.querySelector("#industry-map [data-im-window]");
    if (!form || !board || typeof window.stockBotSwitchPage !== "function") return;
    const target = new URL(form.action);
    target.search = new URLSearchParams(new FormData(form));
    const days = target.searchParams.get("days");
    if (days === board.dataset.imWindow) return;
    heatTransition = {days, tiles:reduceMotion.matches ? new Map() : heatTiles(board), expires:Date.now() + 60000};
    event.preventDefault();
    window.stockBotSwitchPage(target.href, true);
  }, true);

  function animateHeat(board) {
    const pending = heatTransition;
    heatTransition = null;
    if (!pending || !board || pending.days !== board.dataset.imWindow ||
        pending.expires < Date.now() || reduceMotion.matches) return false;
    for (const [key, next] of heatTiles(board)) {
      const previous = pending.tiles.get(key);
      if (!previous || !next.tile.animate) continue;
      const x = previous.x - next.x, y = previous.y - next.y;
      if (!x && !y && previous.color === next.color) continue;
      next.tile.animate([
        {transform:"translate(" + x + "px," + y + "px)", backgroundColor:previous.color},
        {transform:"translate(0,0)", backgroundColor:next.color},
      ], {duration:310,easing:"cubic-bezier(.2,.75,.25,1)"});
    }
    return true;
  }

  let deckView;
  const viewedDecks = new Set();
  function clearDeck() {
    if (!deckView) return;
    deckView.observer?.disconnect();
    deckView.reset();
    deckView = null;
  }

  function initDeck(board, autoplay) {
    clearDeck();
    const template = board?.querySelector("template[data-im-deck]");
    if (!template) return;
    const section = template.closest("#im-heat");
    const stage = section.querySelector(".im-deck-stage");
    const latest = stage.querySelector(".im-deck-latest");
    const controls = section.querySelector("[data-im-deck-controls]");
    const label = controls.querySelector("[data-im-deck-label]");
    const previousButton = controls.querySelector("[data-im-deck-previous]");
    const replay = controls.querySelector("[data-im-deck-replay]");
    const key = [board.dataset.imBoard, template.dataset.imDeck, template.dataset.imDeckLatest].join("|");
    let previous, animations = [], revealTimer, run = 0;
    const supported = typeof stage.animate === "function";

    function updateLabel(showPrevious) {
      label.textContent = (showPrevious ? "上一交易日 · " + template.dataset.imDeck :
        "最新交易日 · " + template.dataset.imDeckLatest);
      previousButton.textContent = showPrevious ? "看最新" : "看前日";
      previousButton.setAttribute("aria-pressed", String(showPrevious));
    }
    function reset() {
      run++;
      clearTimeout(revealTimer);
      animations.forEach(motion => motion.cancel());
      animations = [];
      previous?.remove();
      previous = null;
      latest.inert = false;
      stage.classList.remove("im-deck-active", "im-deck-paused");
      replay.disabled = false;
      updateLabel(false);
    }
    function showPrevious() {
      previous = template.content.firstElementChild.cloneNode(true);
      latest.inert = true;
      stage.append(previous);
      updateLabel(true);
    }
    function play() {
      reset();
      viewedDecks.add(key);
      if (viewedDecks.size > 32) viewedDecks.delete(viewedDecks.values().next().value);
      if (!supported || reduceMotion.matches) return;
      const sequence = run;
      replay.disabled = true;
      showPrevious();
      previous.setAttribute("aria-hidden","true");
      stage.classList.add("im-deck-active");
      const bounds = stage.getBoundingClientRect();
      const centerX = bounds.left + bounds.width / 2;
      const centerY = bounds.top + Math.min(110, bounds.height / 2);
      const oldCards = Array.from(previous.children);
      const newCards = Array.from(latest.querySelectorAll(".im-tile"));
      function pile(card, index, phase) {
        const box = card.getBoundingClientRect();
        const layer = index % 5 - 2;
        const turn = (index % 2 ? -1 : 1) * (13 + index % 4 * 4);
        const x = centerX - box.left - box.width / 2 + layer * 9 * phase;
        const y = centerY - box.top - box.height / 2 + layer * 3;
        return "translate(" + x + "px," + y + "px) rotate(" + turn + "deg) scale(.66)";
      }
      const oldStarts = oldCards.map((card, i) => pile(card, i, 1));
      const newStarts = newCards.map((card, i) => pile(card, i, -1));

      oldCards.forEach((card, i) => {
        animations.push(card.animate([
          {transform:"none",opacity:1},
          {transform:oldStarts[i],opacity:1,offset:.72},
          {transform:oldStarts[i],opacity:0}
        ], {duration:470,delay:440 + Math.min(i,7)*16,fill:"both",easing:"cubic-bezier(.36,.1,.28,1)"}));
      });
      newCards.forEach((card, i) => {
        animations.push(card.animate([
          {transform:newStarts[i],opacity:0},
          {transform:newStarts[i],opacity:1,offset:.24},
          {transform:"translateY(-4px) rotate(0) scale(1.015)",opacity:1,offset:.84},
          {transform:"none",opacity:1}
        ], {duration:490,delay:783 + Math.min(i,8)*25,fill:"both",easing:"cubic-bezier(.18,.8,.26,1)"}));
      });
      revealTimer = setTimeout(() => { if (run === sequence) updateLabel(false); }, 930);
      Promise.allSettled(animations.map(motion => motion.finished)).then(() => {
        if (run === sequence) reset();
      });
    }

    previousButton.hidden = false;
    replay.hidden = !supported || reduceMotion.matches;
    replay.onclick = play;
    previousButton.onclick = () => {
      if (previous) { reset(); return; }
      showPrevious();
      stage.classList.add("im-deck-paused");
    };
    deckView = {reset};
    if (!autoplay || !supported || reduceMotion.matches || viewedDecks.has(key) ||
        !("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver((entries, watcher) => {
      if (!entries.some(entry => entry.isIntersecting)) return;
      watcher.disconnect();
      if (stage.isConnected && !previous && !stage.contains(document.activeElement) && !reduceMotion.matches) play();
    }, {threshold:.28,rootMargin:"-76px 0px -88px 0px"});
    deckView.observer = observer;
    observer.observe(latest.querySelector(".im-tile") || controls);
  }

  const lastMarketView = new WeakMap();
  function activatePanel(root, requested, href) {
    const active = root.querySelector("[data-im-active-panel]");
    if (!active) return false;
    const target = requested === "market" ? lastMarketView.get(root) ||
      new URL(href).searchParams.get("kind") || "industry" : requested;
    const old = active.dataset.imActivePanel;
    if (old === target) return true;
    const prepared = root.querySelector('template[data-im-panel="' + target + '"]');
    if (!prepared) return false;
    saveBoard();
    document.dispatchEvent(new CustomEvent("stockbot:industry-panelleaving"));
    stopReveal();
    clearDeck();
    if (old !== "strength") lastMarketView.set(root, old);
    const parked = document.createElement("template");
    parked.dataset.imPanel = old;
    parked.content.append(...active.childNodes);
    root.append(parked);
    active.append(prepared.content);
    prepared.remove();
    active.dataset.imActivePanel = target;
    root.querySelectorAll(".im-primary-tabs a[data-im-local-view]").forEach(link => {
      const selected = (link.dataset.imLocalView === "strength") === (target === "strength");
      if (selected) link.setAttribute("aria-current","page");
      else link.removeAttribute("aria-current");
    });
    const board = active.querySelector("[data-im-board]");
    const destination = target === "strength" ? href : board?.dataset.imBoard || href;
    const state = new URL(destination, location.href);
    const token = new URL(location.href).searchParams.get("t");
    if (token) state.searchParams.set("t", token);
    history.replaceState(history.state, "", state);
    document.dispatchEvent(new CustomEvent("stockbot:pagecontentready"));
    return true;
  }

  const rankingRuns = new WeakMap();
  let rankingWatcher;
  function armRanking(list, replay = false) {
    rankingWatcher?.disconnect();
    if (!list?.isConnected) return;
    const button = list.closest(".im-section")?.querySelector("[data-im-replay-ranking]");
    const changed = Array.from(list.children).filter(row => Number(row.dataset.imRankDelta));
    if (!button) return;
    button.hidden = !changed.length || reduceMotion.matches || typeof list.animate !== "function";
    if (button.hidden) return;
    button.onclick = () => armRanking(list, true);
    const key = list.dataset.imMovementKey || "initial";
    if (!replay && rankingRuns.get(list) === key) return;
    if (replay) list.scrollIntoView({block:"start",behavior:"instant"});
    const visible = row => {
      const bounds = row.getBoundingClientRect();
      return bounds.bottom > 115 && bounds.top < innerHeight - 85;
    };
    function play() {
      if (!list.isConnected || reduceMotion.matches) return;
      rankingRuns.set(list, key);
      changed.filter(visible).slice(0,8).forEach((row, index) => {
        row.getAnimations().forEach(animation => {
          if (animation.id === "industry-rank-move") animation.cancel();
        });
        const delta = Number(row.dataset.imRankDelta);
        const towards = list.dataset.imMovementOrder === "weak" ? -delta : delta;
        const distance = Math.sign(towards) * Math.min(148,
          Math.abs(towards) * Math.max(25, row.getBoundingClientRect().height * .76));
        const tint = delta > 0 ? "#f8e5e1" : "#dff2eb";
        const motion = row.animate([
          {transform:"translateY(" + distance + "px) scale(.985)",opacity:.34,backgroundColor:tint},
          {transform:"translateY(" + (towards > 0 ? -5 : 5) + "px) scale(1.008)",opacity:1,backgroundColor:tint,offset:.66},
          {transform:"translateY(0) scale(1)",opacity:1,backgroundColor:"transparent"}
        ], {duration:760,delay:index*42,fill:"backwards",easing:"cubic-bezier(.2,.7,.23,1)"});
        motion.id = "industry-rank-move";
      });
    }
    if (changed.some(visible)) { play(); return; }
    if (!("IntersectionObserver" in window)) return;
    if (replay) changed[0].scrollIntoView({block:"center",behavior:"instant"});
    rankingWatcher = new IntersectionObserver((entries, observer) => {
      if (!list.isConnected) {observer.disconnect();return;}
      if (!entries.some(entry => entry.isIntersecting)) return;
      observer.disconnect();
      play();
    }, {threshold:.35,rootMargin:"-95px 0px -85px 0px"});
    changed.forEach(row => rankingWatcher.observe(row));
  }
  document.addEventListener("stockbot:industry-rankingdrawn", event => armRanking(event.target));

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
      tile: tile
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
    rankingWatcher?.disconnect();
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
    clearDeck();
    pendingTile = "";
    const root = document.querySelector("#industry-map");
    if (!root) return;
    const board = root.querySelector("[data-im-board]");
    const saved = board ? boards()[board.dataset.imBoard] : null;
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
      initDeck(board, !animateHeat(board));
      armRanking(root.querySelector("[data-im-movement]"));
    });
  }
  document.addEventListener("click", (event) => {
    const link = event.target.closest("#industry-map a[href]");
    if (!link) return;
    if (link.dataset.imLocalView && event.button === 0 &&
        !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey &&
        activatePanel(link.closest("#industry-map"), link.dataset.imLocalView, link.href)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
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
    clearDeck();
  });
  window.addEventListener("pagehide", () => {
    saveBoard();
    stopReveal();
    clearDeck();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) initBoardView();
  });
  document.addEventListener("stockbot:pagecontentready", initBoardView);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initBoardView);
  else initBoardView();
})();
