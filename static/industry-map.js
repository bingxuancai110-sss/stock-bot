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
  let stopRotation;
  const shownRotations = new WeakSet();
  function queueRotation(root, value, restart = false) {
    stopRotation?.();
    const plot = root.querySelector(".im-rotation-plot");
    if (!plot || reduceMotion.matches || (shownRotations.has(root) && !restart)) return;
    stopRotation = waitForReading([plot], () => {
      stopRotation = animateRotation(root, value, () => shownRotations.add(root),
        () => queueRotation(root, value, restart));
    });
  }
  function clearRotation() {
    stopRotation?.();
    stopRotation = null;
  }
  function animateRotation(root, value, finish, retry) {
    let frame, pulse;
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
    series.classList.add("im-day-playing");
    const plot = root.querySelector(".im-rotation-plot");
    function stop() {
      cancelAnimationFrame(frame);
      pulse?.cancel();
      window.removeEventListener("scroll", check);
      window.removeEventListener("resize", check);
      series.classList.remove("im-day-playing");
      group.remove();
    }
    function check() {
      if (plot.isConnected && !inReadingArea(plot, readingArea(), true)) {
        stop();
        retry();
      }
    }
    window.addEventListener("scroll", check, {passive:true});
    window.addEventListener("resize", check, {passive:true});

    function step(time, start) {
      if (!group.isConnected) { stop(); return; }
      const progress = Math.min(1, (time - start) / 450);
      const eased = 1 - (1 - progress) ** 3;
      const px = fromX + (x - fromX) * eased;
      const py = fromY + (y - fromY) * eased;
      line.setAttribute("x2", px);
      line.setAttribute("y2", py);
      moving.setAttribute("cx", px);
      moving.setAttribute("cy", py);
      if (progress < 1) frame = requestAnimationFrame(next => step(next, start));
      else {
        series.classList.remove("im-day-playing");
        window.removeEventListener("scroll", check);
        window.removeEventListener("resize", check);
        finish();
        if (series.dataset.imCrossed === "true" && moving.animate) {
          pulse = moving.animate([{strokeWidth:7,opacity:.5},{strokeWidth:2,opacity:1}],
            {duration:390,easing:"ease-out"});
          pulse.finished.then(() => moving.remove(), () => moving.remove());
        } else moving.remove();
      }
    }
    const start = performance.now();
    step(start, start);
    return stop;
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
      clearRotation();
      pickRotation(root, next);
      if (next) queueRotation(root, next, true);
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
  let stopRevealWait, stopPeriod;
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
    const tiles = [...heatTiles(board).values()].map(entry => entry.tile);
    function arm() {
      stopPeriod = waitForReading(tiles, visible => {
        const current = heatTiles(board);
        const animations = [];
        for (const tile of visible.slice(0,4)) {
          const key = tile.dataset.imKey;
          const previous = pending.tiles.get(key), next = current.get(key);
          if (!previous || !next || !tile.animate) continue;
          const x = previous.x - next.x, y = previous.y - next.y;
          if (!x && !y && previous.color === next.color) continue;
          animations.push(tile.animate([
            {transform:"translate(" + x + "px," + y + "px)", backgroundColor:previous.color},
            {transform:"translate(0,0)", backgroundColor:next.color},
          ], {duration:330,easing:"cubic-bezier(.2,.75,.25,1)"}));
        }
        if (animations.length) stopPeriod = trackPlayback(visible, animations, () => {}, arm);
      });
    }
    arm();
    return true;
  }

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
    return bounds.height > 0 && bottom > top && shown >= needed;
  }
  function waitForReading(nodes, play) {
    if (!nodes.length || reduceMotion.matches) return () => {};
    let frame = 0, observer;
    const viewport = window.visualViewport;
    function stop() {
      cancelAnimationFrame(frame);
      observer?.disconnect();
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
        if (!nodes[0].isConnected || reduceMotion.matches) {stop();return;}
        if (document.hidden) return;
        const area = readingArea();
        const visible = nodes.filter(node => inReadingArea(node, area));
        if (!visible.length) return;
        stop();
        play(visible);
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

  function trackPlayback(nodes, animations, finish, retry) {
    let active = true, frame;
    function stop(cancel = true) {
      if (!active) return;
      active = false;
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", check);
      window.removeEventListener("resize", check);
      document.removeEventListener("visibilitychange", check);
      if (cancel) animations.forEach(animation => animation.cancel());
    }
    function visible() {
      const area = readingArea();
      return !document.hidden && nodes.some(node => node.isConnected && inReadingArea(node, area, true));
    }
    function check() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!active || visible()) return;
        stop();
        retry();
      });
    }
    window.addEventListener("scroll", check, {passive:true});
    window.addEventListener("resize", check, {passive:true});
    document.addEventListener("visibilitychange", check);
    Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
      if (!active) return;
      const seen = visible();
      stop(!seen);
      if (seen) finish();
      else retry();
    });
    return stop;
  }

  // Match the leaderboard's lead, yielding neighbors, and arrival cue.
  function animateRankChange(item, neighbors, {x, y, from, to}) {
    const up = from > to;
    const tint = up ? "#f8dfdb" : "#dcefe6";
    const direction = Math.sign(y || x);
    const vertical = Math.abs(y) >= Math.abs(x);
    const step = vertical ? Math.min(38, item.offsetHeight * .32) : Math.min(30, item.offsetWidth * .22);
    const displaced = vertical ? [0, -direction * step] : [-direction * step, 0];
    const translation = (left, top) => "translate(" + left + "px," + top + "px)";
    const timing = {duration:940, fill:"both"};
    const badge = document.createElement("span");
    const arrival = document.createElement("span");
    badge.className = "im-motion-label";
    arrival.className = "im-motion-label im-motion-arrival";
    badge.setAttribute("aria-hidden", "true");
    arrival.setAttribute("aria-hidden", "true");
    badge.textContent = "#" + from + " → #" + to;
    arrival.textContent = (up ? "↑ " : "↓ ") + Math.abs(from - to) + " 名";
    item.classList.add("im-rank-sliding", up ? "im-motion-up" : "im-motion-down");
    item.append(badge, arrival);

    const animations = neighbors.map(neighbor => neighbor.animate([
      {transform:translation(...displaced),opacity:.8,easing:"ease-out"},
      {transform:translation(displaced[0]*.58, displaced[1]*.58),opacity:.68,offset:.24},
      {transform:"translate(0,0)", opacity:1, offset:.69},
      {transform:"translate(0,0)", opacity:1},
    ], timing));
    const launch = translation(x,y) + " scale(.982)";
    const base = getComputedStyle(item).backgroundColor;
    const settle = vertical ? translation(0,-direction*5) : translation(-direction*5,0);
    const lead = item.animate([
      {transform:launch,backgroundColor:tint},
      {transform:launch,backgroundColor:tint,offset:.11,easing:"cubic-bezier(.25,.75,.24,1)"},
      {transform:settle + " scale(1.008)",backgroundColor:tint,offset:.58,easing:"ease-out"},
      {transform:"translate(0,0) scale(1)",backgroundColor:tint,offset:.70},
      {transform:"translate(0,0) scale(1)",backgroundColor:base},
    ], timing);
    lead.id = "industry-rank-move";
    animations.push(lead, badge.animate([
      {opacity:1},{opacity:1,offset:.55},{opacity:0,offset:.70},{opacity:0},
    ], timing), arrival.animate([
      {opacity:0,transform:"translateY(5px)"},{opacity:0,offset:.58},
      {opacity:1,transform:"translateY(0)",offset:.72},{opacity:1,offset:.88},{opacity:0},
    ], timing));
    return {
      animations,
      reset() {
        animations.forEach(animation => animation.cancel());
        item.classList.remove("im-rank-sliding", "im-motion-up", "im-motion-down");
        badge.remove();
        arrival.remove();
      }
    };
  }

  let deckView;
  const viewedDecks = new Set();
  function clearDeck() {
    if (!deckView) return;
    deckView.stop?.();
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
    let previous, motion, stopPlayback;
    const cards = Array.from(latest.querySelectorAll(".im-tile"));
    const moving = cards.filter(card => card.hasAttribute("data-im-before"));
    const supported = typeof stage.animate === "function";

    function updateLabel(showPrevious) {
      label.textContent = (showPrevious ? "上一交易日 · " + template.dataset.imDeck :
        "最新交易日 · " + template.dataset.imDeckLatest);
      previousButton.textContent = showPrevious ? "看最新" : "看前日";
      previousButton.setAttribute("aria-pressed", String(showPrevious));
    }
    function reset() {
      stopPlayback?.();
      stopPlayback = null;
      motion?.reset();
      motion = null;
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
    function arm() {
      if (!autoplay || !supported || reduceMotion.matches || viewedDecks.has(key)) return;
      deckView.stop = waitForReading(moving, play);
    }
    function play(visible) {
      deckView?.stop?.();
      reset();
      if (!supported || reduceMotion.matches || !visible.length) return;
      const slots = cards.map(card => card.getBoundingClientRect());
      const columns = slots.filter(slot => Math.abs(slot.top - slots[0].top) < 2).length;
      const firstRank = Number(stage.dataset.imPageStart);
      const rowHeight = (slots[columns]?.top - slots[0].top) || slots[0].height;
      const area = readingArea();
      const limit = Math.min(rowHeight * 1.6, (area.bottom - area.top) * .31);
      replay.disabled = true;
      stage.classList.add("im-deck-active");
      const card = visible[0];
      const from = Number(card.dataset.imBefore), to = Number(card.dataset.imPlace);
      const currentSlot = slots[to - firstRank];
      const oldSlot = slots[from - firstRank];
      const x = oldSlot ? oldSlot.left - currentSlot.left : 0;
      const y = oldSlot ? oldSlot.top - currentSlot.top : Math.sign(from - to) * rowHeight;
      const low = Math.min(from,to), high = Math.max(from,to);
      const neighbors = cards.filter((other, index) => {
        const rank = firstRank + index;
        return other !== card && rank >= low && rank <= high && inReadingArea(other, area, true);
      }).slice(0,4);
      motion = animateRankChange(card, neighbors, {x,y:Math.max(-limit,Math.min(limit,y)),from,to});
      stopPlayback = trackPlayback([stage], motion.animations, () => {
        viewedDecks.add(key);
        if (viewedDecks.size > 32) viewedDecks.delete(viewedDecks.values().next().value);
        reset();
      }, () => {
        reset();
        arm();
      });
    }

    previousButton.hidden = false;
    replay.hidden = !supported || !moving.length || reduceMotion.matches;
    replay.onclick = () => {
      const area = readingArea();
      if (!moving.some(card => inReadingArea(card, area))) {
        moving[0]?.scrollIntoView({block:"center",behavior:"instant"});
      }
      deckView.stop?.();
      deckView.stop = waitForReading(moving, play);
    };
    previousButton.onclick = () => {
      if (previous) { reset(); arm(); return; }
      deckView.stop?.();
      reset();
      showPrevious();
      stage.classList.add("im-deck-paused");
    };
    deckView = {reset};
    arm();
  }

  const lastMarketView = new WeakMap();
  let activeConcept;
  function activatePanel(root, requested, href) {
    const active = root.querySelector("[data-im-active-panel]");
    if (!active) return false;
    const target = requested === "market" ? lastMarketView.get(root) ||
      new URL(href).searchParams.get("kind") || "industry" : requested;
    const old = active.dataset.imActivePanel;
    if (old === target) {
      if (target === "strength") window.scrollTo({top:0,behavior:"instant"});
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
    if (target !== "strength") activeConcept = null;
    window.finishPageNavLoader?.();
    document.dispatchEvent(new CustomEvent("stockbot:pagecontentready"));
    return true;
  }

  const rankingRuns = new WeakMap();
  let stopRanking, stopSummary;
  const shownSummaries = new WeakSet();
  function armSummary(root) {
    const section = root.querySelector(".im-daily-rotation");
    const list = section?.querySelector(".im-rotation-callouts");
    if (!list?.animate || shownSummaries.has(section)) return;
    stopSummary = waitForReading([list], () => {
      const animations = Array.from(list.children).map((card, index) => {
        const value = card.querySelector("b");
        const direction = value?.classList.contains("up") ? 1 : -1;
        return card.animate([
          {transform:"translateY(" + direction * 14 + "px)",opacity:.58},
          {transform:"translateY(0)",opacity:1}
        ], {duration:410,delay:index*75,fill:"backwards",easing:"cubic-bezier(.2,.76,.25,1)"});
      });
      stopSummary = trackPlayback([list], animations, () => shownSummaries.add(section), () => armSummary(root));
    });
  }
  function armRanking(list, replay = false) {
    stopRanking?.();
    if (!list?.isConnected) return;
    const section = list.closest(".im-section");
    const button = section?.querySelector("[data-im-replay-ranking]");
    const prior = section?.querySelector("template[data-im-prior-ranks]");
    const rows = Array.from(list.children).filter(row => row.matches("li:not(.im-prior-rank-motion)"));
    const changed = rows.filter(row => Number(row.dataset.imRankDelta));
    const watched = prior ? [...new Set([...rows.slice(0, 3), ...changed])] : changed;
    if (!button) return;
    button.hidden = !watched.length || reduceMotion.matches || typeof list.animate !== "function";
    if (button.hidden) return;
    button.onclick = () => armRanking(list, true);
    const key = list.dataset.imMovementKey || "initial";
    if (!replay && rankingRuns.get(list) === key) return;
    if (replay) list.scrollIntoView({block:"start",behavior:"instant"});
    function play(visible) {
      if (!list.isConnected || reduceMotion.matches) return;
      const departures = prior ? Array.from(prior.content.cloneNode(true).children) : [];
      const first = visible[0];
      const origin = first.getBoundingClientRect().top - list.getBoundingClientRect().top;
      const animations = departures.map((row, index) => {
        row.style.top = Math.max(0, origin) + "px";
        row.setAttribute("aria-hidden", "true");
        list.append(row);
        const fall = Math.min(148, 66 + (Number(row.dataset.imToRank) - Number(row.dataset.imFromRank)) * 10);
        const motion = row.animate([
          {transform:"translateY(0)",opacity:0},
          {transform:"translateY(0)",opacity:1,offset:.13},
          {transform:"translateY(0)",opacity:1,offset:.23},
          {transform:"translateY(" + fall + "px)",opacity:0}
        ], {duration:650,delay:index*280,fill:"both",easing:"cubic-bezier(.42,0,.58,1)"});
        motion.id = "industry-prior-rank-fall";
        return motion;
      });
      const row = visible.find(candidate => Number(candidate.dataset.imRankDelta));
      let move;
      if (row) {
        const delta = Number(row.dataset.imRankDelta);
        const index = rows.indexOf(row);
        const reversed = list.dataset.imMovementOrder === "weak";
        const from = Number(row.dataset.imBefore) || Number(row.querySelector(".im-concept-rank")?.textContent) + delta;
        const to = from - delta;
        const oldIndex = index + (reversed ? -delta : delta);
        const bounds = row.getBoundingClientRect();
        const area = readingArea();
        const limit = Math.max(bounds.height, Math.min(bounds.height*2.3, (area.bottom - area.top)*.32));
        const y = rows[oldIndex]
          ? rows[oldIndex].getBoundingClientRect().top - bounds.top : Math.sign(oldIndex-index)*limit;
        const neighbors = rows.slice(Math.max(0,Math.min(index,oldIndex)), Math.max(index,oldIndex)+1)
          .filter(other => other !== row && inReadingArea(other, area, true)).slice(0,4);
        move = animateRankChange(row, neighbors, {x:0,y:Math.max(-limit,Math.min(limit,y)),from,to});
        animations.push(...move.animations);
      }
      const cleanup = () => {
        departures.forEach(row => row.remove());
        move?.reset();
      };
      const stop = trackPlayback(visible, animations, () => {
        cleanup();
        rankingRuns.set(list, key);
      }, () => {
        cleanup();
        armRanking(list);
      });
      stopRanking = () => {stop();cleanup();};
    }
    if (replay && !watched.some(node => inReadingArea(node))) {
      watched[0].scrollIntoView({block:"center",behavior:"instant"});
    }
    stopRanking = waitForReading(watched, play);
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
    stopPeriod?.();
    stopRanking?.();
    stopSummary?.();
    clearRotation();
  }
  function revealOnScroll(root) {
    let sections = Array.from(root.querySelectorAll(".im-section, .im-related")).filter(section =>
      !section.classList.contains("im-reveal") &&
      !section.matches("#im-heat, #im-ranking, .im-concept, .im-daily-rotation, .im-detail") &&
      !section.querySelector("[data-im-rotation]"));
    function arm() {
      stopRevealWait = waitForReading(sections, visible => {
        visible.forEach(section => section.classList.add("im-reveal"));
        sections = sections.filter(section => !visible.includes(section));
        arm();
      });
    }
    arm();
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
    const concept = root.querySelector('[data-im-active-panel="strength"] .im-concept');
    const enteringConcept = concept && activeConcept !== concept;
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
      if (enteringConcept) {
        window.scrollTo({top:0,behavior:"instant"});
        activeConcept = concept;
      } else if (!concept && saved && Number.isFinite(saved.scroll)) {
        window.scrollTo({top: Math.max(0, saved.scroll), behavior: "instant"});
      }
      revealOnScroll(root);
      initDeck(board, !animateHeat(board));
      armSummary(root);
      armRanking(root.querySelector("[data-im-movement]"));
      const rotation = root.querySelector("[data-im-rotation]");
      if (rotation) {
        const movers = Array.from(rotation.querySelectorAll("[data-im-from-x]")).filter(series => {
          const dot = series.querySelector(".im-current-dot");
          return dot && Math.hypot(Number(dot.getAttribute("cx")) - Number(series.dataset.imFromX),
            Number(dot.getAttribute("cy")) - Number(series.dataset.imFromY)) >= 1;
        });
        const sample = movers.find(series => series.dataset.imSeries === rotation.dataset.imSelected) || movers[0];
        if (sample) queueRotation(rotation, sample.dataset.imSeries);
      }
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
    activeConcept = null;
    stopReveal();
    clearDeck();
  });
  window.addEventListener("pagehide", () => {
    saveBoard();
    activeConcept = null;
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
