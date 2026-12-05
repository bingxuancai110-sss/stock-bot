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
      const next = root.dataset.imSelected === value ? "" : value;
      pickRotation(root, next);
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
  let stopRevealWait;
  let pendingTile = "";
  let viewFrame = 0;
  document.addEventListener("submit", event => {
    const form = event.target.closest("#industry-map .im-controls:not(.im-detail-controls)");
    const board = document.querySelector("#industry-map [data-im-window]");
    if (!form || !board || typeof window.stockBotSwitchPage !== "function") return;
    const target = new URL(form.action);
    target.search = new URLSearchParams(new FormData(form));
    const days = target.searchParams.get("days");
    if (days === board.dataset.imWindow) return;
    event.preventDefault();
    window.stockBotSwitchPage(target.href, true);
  }, true);

  function readingArea() {
    const header = document.querySelector(".app-header")?.getBoundingClientRect();
    const nav = document.querySelector(".app-bottom-nav")?.getBoundingClientRect();
    const viewport = window.visualViewport;
    const viewportTop = viewport?.offsetTop || 0;
    const viewportBottom = viewportTop + (viewport?.height || innerHeight);
    const top = Math.max(viewportTop, header?.bottom || 0) + 8;
    const bottom = Math.min(viewportBottom, nav?.height && nav.top > top ? nav.top : viewportBottom) - 10;
    return {top, bottom};
  }
  function inReadingArea(node, {top, bottom} = readingArea(), playing = false) {
    const bounds = node.getBoundingClientRect();
    const shown = Math.min(bounds.bottom, bottom) - Math.max(bounds.top, top);
    const needed = !playing && node.matches(".im-rotation-plot")
      ? Math.min(bounds.height * .64, (bottom - top) * .68)
      : Math.min(bounds.height * (playing ? .18 : .48), playing ? 24 : 92);
    const center = (bounds.top + bounds.bottom) / 2;
    const item = !playing && node.matches(".im-tile, [data-im-movement] > li");
    const room = Math.min(40, (bottom - top) * .15);
    return bounds.height > 0 && bottom > top && shown >= needed &&
      (!item || (center >= top + room && center <= bottom - room));
  }
  function waitForReading(nodes, play, repeatWithin) {
    if (!nodes.length) return () => {};
    let frame = 0, observer, visit, stopMotion;
    const viewport = window.visualViewport;
    function stop() {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      stopMotion?.();
      document.removeEventListener("visibilitychange", schedule);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      viewport?.removeEventListener("resize", schedule);
      viewport?.removeEventListener("scroll", schedule);
    }
    function schedule() {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (!nodes[0].isConnected) {stop();return;}
        if (document.hidden || nodes[0].closest('[aria-busy="true"], [hidden]')) return;
        const area = readingArea();
        const sectionBounds = repeatWithin?.getBoundingClientRect();
        const top = sectionBounds?.top;
        if (visit) {
          // Keep the same visit until the animated portion clears the viewport.
          if (top + visit.bottom >= area.top - 24 && top + visit.top <= area.bottom + 24) return;
          stopMotion?.();
          stopMotion = null;
          visit = null;
        }
        if (sectionBounds && (sectionBounds.bottom < area.top || top > area.bottom)) return;
        const visible = nodes.filter(node => inReadingArea(node, area));
        if (!visible.length) return;
        if (!repeatWithin) {
          stop();
          play(visible);
          return;
        }
        const bounds = visible.map(node => node.getBoundingClientRect());
        stopMotion = play(visible);
        if (stopMotion) visit = {top:Math.min(...bounds.map(rect => rect.top))-top,
          bottom:Math.max(...bounds.map(rect => rect.bottom))-top};
      });
    }
    if ("IntersectionObserver" in window) {
      observer = new IntersectionObserver(schedule, {threshold:[0,.3,.5,1]});
      nodes.forEach(node=>observer.observe(node));
    }
    document.addEventListener("visibilitychange", schedule);
    window.addEventListener("scroll", schedule, {passive:true});
    window.addEventListener("resize", schedule, {passive:true});
    viewport?.addEventListener("resize", schedule, {passive:true});
    viewport?.addEventListener("scroll", schedule, {passive:true});
    schedule();
    return stop;
  }

  function settleMotion(animations, cleanup) {
    let active = true;
    function stop() {
      if (!active) return;
      active = false;
      animations.forEach(animation => animation.cancel());
      cleanup?.();
    }
    Promise.allSettled(animations.map(animation => animation.finished)).then(stop);
    return stop;
  }

  const motionTiming = {duration: 340, easing: "cubic-bezier(.2,.75,.3,1)"};

  function playRanks(visible) {
    const list = visible[0]?.parentElement;
    if (reduceMotion.matches || list?.dataset.imFiltered === "true" ||
        list?.dataset.imMovementOrder === "weak") return;

    const viewport = readingArea();
    const listBounds = list.getBoundingClientRect();
    const area = {top:Math.max(viewport.top, listBounds.top),
                  bottom:Math.min(viewport.bottom, listBounds.bottom)};
    const slots = visible.map(row => ({
      row,
      bounds: row.getBoundingClientRect(),
      before: Number(row.dataset.imBefore),
      place: Number(row.dataset.imPlace),
      available: !row.matches(":focus-within") && !row.querySelector(":scope > details[open]")
    }));
    // A single lead row makes the direction legible, as on the main leaderboard.
    const ranked = slots.filter(slot => slot.available && slot.before && slot.place && slot.row.animate)
      .sort((a,b) => Math.abs(b.before - b.place) - Math.abs(a.before - a.place));

    for (const lead of ranked) {
      const direction = Math.sign(lead.before - lead.place);
      const index = slots.indexOf(lead);
      let origin = index;
      for (let step = 1; step <= Math.min(2, Math.abs(lead.before - lead.place)); step++) {
        const candidate = slots[index + direction * step];
        if (!candidate?.available || candidate.bounds.top < area.top ||
            candidate.bounds.top + lead.bounds.height > area.bottom) break;
        origin = index + direction * step;
      }
      const room = direction > 0 ? area.bottom - lead.bounds.bottom : lead.bounds.top - area.top;
      const delta = origin !== index ? slots[origin].bounds.top - lead.bounds.top :
        direction * Math.min(24, Math.max(0, room - 3));
      if (Math.abs(delta) < 14) continue;

      const top = Math.min(index, origin), bottom = Math.max(index, origin);
      const crossed = slots.slice(top, bottom + 1).filter(slot => slot !== lead);
      const timing = {duration:760, fill:"both"};
      lead.row.classList.add("im-rank-journey", direction > 0 ? "im-rank-rise" : "im-rank-fall");
      const animations = crossed.map(({row}, offset) => row.animate([
        {transform:"translateY(" + (-direction * 8) + "px)", easing:"ease-out"},
        {transform:"translate(" + (offset % 2 ? -3 : 3) + "px," + (-direction * 4) + "px)", offset:.32},
        {transform:"none", offset:.76},
        {transform:"none"}
      ], timing));
      animations.push(lead.row.animate([
        {transform:"translateY(" + delta + "px) scale(.982)", easing:"cubic-bezier(.25,.75,.24,1)"},
        {transform:"translateY(" + (-direction * 3) + "px)", offset:.62, easing:"ease-out"},
        {transform:"none", offset:.76},
        {transform:"none"}
      ], timing));
      const stop = settleMotion(animations, () => {
        lead.row.classList.remove("im-rank-journey", "im-rank-rise", "im-rank-fall");
        list.removeEventListener("pointerdown", stop);
        list.removeEventListener("focusin", stop);
      });
      list.addEventListener("pointerdown", stop);
      list.addEventListener("focusin", stop);
      return stop;
    }
  }

  let deckView;
  function clearDeck() {
    if (!deckView) return;
    deckView.reset();
    deckView = null;
  }

  function initDeck(board) {
    clearDeck();
    const stage = board?.querySelector(".im-deck-stage");
    if (!stage) return;
    const latest = stage.querySelector(".im-deck-latest");
    const section = stage.closest("#im-heat");
    const template = section.querySelector("template[data-im-deck]");
    const controls = section.querySelector("[data-im-deck-controls]");
    const label = controls?.querySelector("[data-im-deck-label]");
    const previousButton = controls?.querySelector("[data-im-deck-previous]");
    let previous;

    function updateLabel(showPrevious) {
      if (!previousButton || !label) return;
      label.textContent = (showPrevious ? "上一交易日 · " + template.dataset.imDeck :
        "最新交易日 · " + template.dataset.imDeckLatest);
      previousButton.textContent = showPrevious ? "看最新" : "看前日";
      previousButton.setAttribute("aria-pressed", String(showPrevious));
    }
    function reset() {
      previous?.remove();
      previous = null;
      latest.inert = false;
      stage.classList.remove("im-deck-paused");
      updateLabel(false);
    }
    function showPrevious() {
      previous = template.content.firstElementChild.cloneNode(true);
      latest.inert = true;
      stage.append(previous);
      updateLabel(true);
    }
    if (previousButton && template) {
      previousButton.hidden = false;
      previousButton.onclick = () => {
        if (previous) { reset(); return; }
        reset();
        showPrevious();
        stage.classList.add("im-deck-paused");
      };
    }
    deckView = {reset};
  }

  const lastMarketView = new WeakMap();
  function activatePanel(root, requested, href) {
    const active = root.querySelector("[data-im-active-panel]");
    if (!active) return false;
    const target = requested === "market" ? lastMarketView.get(root) ||
      new URL(href).searchParams.get("kind") || "industry" : requested;
    const old = active.dataset.imActivePanel;
    if (old === target) {
      window.finishPageNavLoader?.();
      return true;
    }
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
    root.querySelector(":scope > .im-freshness").hidden = target === "strength";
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
    window.finishPageNavLoader?.();
    document.dispatchEvent(new CustomEvent("stockbot:pagecontentready"));
    if (active.animate && !reduceMotion.matches) {
      active.animate([{opacity:.72}, {opacity:1}], {duration:150, easing:"ease-out"});
    }
    return true;
  }

  let stopRanking, stopSummary;
  function armSummary(root) {
    const list = root.querySelector(".im-daily-rotation .im-rotation-callouts");
    if (!list) return;
    stopSummary = waitForReading([list], () => {
      if (reduceMotion.matches) return;
      return settleMotion(Array.from(list.querySelectorAll(".im-rotation-comparison"), value =>
        value.animate([{opacity:.48}, {opacity:1}], {duration:220, easing:"ease-out"})));
    }, list);
  }
  function armRanking(list) {
    stopRanking?.();
    if (!list?.isConnected) return;
    const rows = Array.from(list.children);
    if (!rows.length) return;
    stopRanking = waitForReading(rows, playRanks, list);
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
    stopRevealWait?.();
    stopRanking?.();
    stopSummary?.();
  }
  function revealOnScroll(root) {
    const charts = Array.from(root.querySelectorAll(".im-history-plot"));
    const observers = charts.map(chart => waitForReading([chart], () => {
      if (reduceMotion.matches) return;
      const animations = Array.from(chart.querySelectorAll(".im-history-line"), line => {
        const length = line.getTotalLength();
        const dash = line.getAttribute("stroke-dasharray");
        if (dash || getComputedStyle(line).strokeDasharray !== "none") {
          return line.animate([{opacity:.34}, {opacity:1}], motionTiming);
        }
        return line.animate([
          {strokeDasharray: length + " " + length, strokeDashoffset: length},
          {strokeDasharray: length + " " + length, strokeDashoffset: 0}
        ], motionTiming);
      });
      return settleMotion(animations);
    }, chart));
    stopRevealWait = () => observers.forEach(stop => stop());
  }
  function initBoardView() {
    stopReveal();
    clearDeck();
    pendingTile = "";
    const root = document.querySelector("#industry-map");
    if (!root) return;
    root.dataset.imLocalReady = "1";
    if (!root.closest('[aria-busy="true"]')) window.finishPageNavLoader?.();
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
      initDeck(board);
      armSummary(root);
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
