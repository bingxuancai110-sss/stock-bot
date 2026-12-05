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
  function queueRotation(root, value) {
    stopRotation?.();
    const plot = root.querySelector(".im-rotation-plot");
    if (!plot) return;
    stopRotation = waitForReading([plot], () =>
      animateRotation(root, value) || revealItems([plot]), plot);
  }
  function clearRotation() {
    stopRotation?.();
    stopRotation = null;
  }
  function animateRotation(root, value) {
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
    function stop() {
      cancelAnimationFrame(frame);
      pulse?.cancel();
      series.classList.remove("im-day-playing");
      group.remove();
    }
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
      queueRotation(root, next || value);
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
  let heatTransition;
  function heatTiles(board) {
    const grid = board?.querySelector(".im-grid");
    if (!grid) return new Map();
    const base = grid.getBoundingClientRect();
    return new Map(Array.from(grid.querySelectorAll(".im-tile[data-im-key]"), tile => {
      const rect = tile.getBoundingClientRect();
      return [tile.dataset.imKey, {x:rect.left - base.left, y:rect.top - base.top}];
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
    let targets = nodes;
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
        const top = repeatWithin?.getBoundingClientRect().top;
        if (visit) {
          // Keep the same visit until the animated portion clears the viewport.
          if (top + visit.bottom >= area.top - 24 && top + visit.top <= area.bottom + 24) return;
          stopMotion?.();
          stopMotion = null;
          visit = null;
        }
        const visible = targets.filter(node => inReadingArea(node, area));
        if (!visible.length) return;
        if (!repeatWithin) {
          stop();
          play(visible);
          return;
        }
        targets = visible;
        const bounds = visible.map(node => node.getBoundingClientRect());
        visit = {top:Math.min(...bounds.map(rect => rect.top))-top,
          bottom:Math.max(...bounds.map(rect => rect.bottom))-top};
        stopMotion = play(visible);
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

  function screenTravel(y, bounds, area, limit) {
    // Keep the center of a moving item inside the actual view during its passage.
    const center = (bounds.top + bounds.bottom) / 2;
    if (y > 0) return Math.min(y, limit, Math.max(0, area.bottom - center - 6));
    return Math.max(y, -limit, Math.min(0, area.top - center + 6));
  }

  function revealItems(items, offsets = null) {
    const animations = items.slice(0, 2).map((item, index) => {
      if (!item.animate) return null;
      const delta = offsets?.get(item);
      const reduced = reduceMotion.matches;
      const x = reduced ? 0 : (delta?.x ?? 0);
      const y = reduced ? 0 : (delta?.y ?? 16);
      const cue = item.classList.contains("up") ? "#ad483e" :
        item.classList.contains("down") ? "#28725e" : "#55778b";
      return item.animate([
        {transform:"translate(" + x + "px," + y + "px)",outlineColor:cue,opacity:reduced ? 1 : .72},
        {transform:"translate(0,0)",outlineColor:cue,opacity:1,offset:.59},
        {transform:"translate(0,0)",outlineColor:"transparent",opacity:1},
      ], {duration:reduced ? 400 : 660,delay:index*45,fill:"both",easing:"ease-out"});
    }).filter(Boolean);
    items.slice(0, 2).forEach(item => item.classList.add("im-entry-cue"));
    return settleMotion(animations, () =>
      items.slice(0, 2).forEach(item => item.classList.remove("im-entry-cue")));
  }

  // Match the leaderboard's lead, yielding neighbors, and arrival cue.
  function animateRankChange(item, neighbors, {x, y, from, to}) {
    const up = from > to;
    const vertical = Math.abs(y) >= 18;
    const direction = Math.sign(vertical ? y : x);
    const step = vertical ? Math.min(20, item.offsetHeight * .21) : Math.min(16, item.offsetWidth * .14);
    const displaced = vertical ? [0, -direction * step] : [-direction * step, 0];
    const translation = (left, top) => "translate(" + left + "px," + top + "px)";
    const timing = {duration:980, fill:"both"};
    const acrossRows = vertical && Math.abs(x) >= 18;
    const marker = item.querySelector(".im-rank-move");
    const badge = document.createElement("span");
    badge.className = "im-motion-label";
    badge.setAttribute("aria-hidden", "true");
    badge.textContent = "#" + from + " → #" + to;
    item.classList.add("im-rank-sliding", up ? "im-motion-up" : "im-motion-down");
    marker?.classList.add("im-motion-marker");
    marker?.append(badge);

    const animations = neighbors.map((neighbor, index) => {
      const strength = 1 - .16 * index;
      return neighbor.animate([
        {transform:"translate(0,0)",easing:"ease-out"},
        {transform:translation(displaced[0]*strength,displaced[1]*strength),offset:.27,
          easing:"cubic-bezier(.22,.68,.22,1)"},
        {transform:"translate(0,0)",offset:.77},
        {transform:"translate(0,0)"},
      ], {...timing,delay:index*28});
    });

    const lead = item.animate([
      {transform:translation(x,y),easing:"cubic-bezier(.23,.16,.29,.96)"},
      {transform:translation(x*(acrossRows ? .62 : .40),y*(acrossRows ? .15 : .40)),offset:.43,
        easing:"cubic-bezier(.2,.74,.28,1)"},
      {transform:"translate(0,0)",offset:.76},
      {transform:"translate(0,0)"},
    ], timing);
    lead.id = "industry-rank-move";
    animations.push(lead);
    if (marker) animations.push(badge.animate([
      {opacity:0},{opacity:1,offset:.16},{opacity:1,offset:.69},{opacity:0,offset:.89},{opacity:0},
    ], timing));    return {
      animations,
      reset() {
        animations.forEach(animation => animation.cancel());
        item.classList.remove("im-rank-sliding", "im-motion-up", "im-motion-down");
        badge.remove();
        marker?.classList.remove("im-motion-marker");
      }
    };
  }

  let deckView;
  function clearDeck() {
    if (!deckView) return;
    deckView.stop?.();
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
    const cards = Array.from(latest.querySelectorAll(".im-tile"));
    let previous, period = heatTransition;
    heatTransition = null;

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
      stage.classList.remove("im-deck-active", "im-deck-paused");
      updateLabel(false);
    }
    function showPrevious() {
      previous = template.content.firstElementChild.cloneNode(true);
      latest.inert = true;
      stage.append(previous);
      updateLabel(true);
    }
    function arm() {
      deckView.stop = waitForReading(cards, play, stage);
    }
    function play(visible) {
      if (!visible.length) return;
      if (period) {
        const lastPeriod = period;
        period = null;
        if (lastPeriod.days === board.dataset.imWindow && lastPeriod.expires >= Date.now() && !reduceMotion.matches) {
          const current = heatTiles(board);
          const area = readingArea();
          const offsets = new Map();
          for (const tile of visible) {
            const before = lastPeriod.tiles.get(tile.dataset.imKey), after = current.get(tile.dataset.imKey);
            if (!before || !after || (before.x === after.x && before.y === after.y)) continue;
            offsets.set(tile, {x:before.x - after.x,
              y:screenTravel(before.y - after.y, tile.getBoundingClientRect(), area, 95)});
          }
          if (offsets.size) return revealItems([...offsets.keys()], offsets);
        }
      }
      const card = visible.find(item => item.hasAttribute("data-im-before"));
      if (reduceMotion.matches || !card || !card.animate) return revealItems(visible);
      const slots = cards.map(card => card.getBoundingClientRect());
      const columns = slots.filter(slot => Math.abs(slot.top - slots[0].top) < 2).length;
      const firstRank = Number(stage.dataset.imPageStart);
      const rowHeight = (slots[columns]?.top - slots[0].top) || slots[0].height;
      const area = readingArea();
      const limit = Math.min(rowHeight * 1.6, (area.bottom - area.top) * .31);
      stage.classList.add("im-deck-active");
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
      const travel = screenTravel(y, currentSlot, area, limit);
      const motion = animateRankChange(card, neighbors, {x,y:travel,from,to});
      return settleMotion(motion.animations, () => {
        motion.reset();
        stage.classList.remove("im-deck-active");
      });
    }

    if (previousButton && template) {
      previousButton.hidden = false;
      previousButton.onclick = () => {
        if (previous) { reset(); arm(); return; }
        deckView.stop?.();
        reset();
        showPrevious();
        stage.classList.add("im-deck-paused");
      };
    }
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

  let stopRanking, stopSummary;
  function armSummary(root) {
    const section = root.querySelector(".im-daily-rotation");
    const list = section?.querySelector(".im-rotation-callouts");
    if (!list?.animate) return;
    stopSummary = waitForReading([list], () => {
      if (reduceMotion.matches) return revealItems(Array.from(list.children));
      const animations = Array.from(list.children).map((card, index) => {
        const value = card.querySelector("b");
        const direction = value?.classList.contains("up") ? 1 : -1;
        return card.animate([
          {transform:"translateY(" + direction * 14 + "px)",opacity:.58},
          {transform:"translateY(0)",opacity:1}
        ], {duration:410,delay:index*75,fill:"backwards",easing:"cubic-bezier(.2,.76,.25,1)"});
      });
      return settleMotion(animations);
    }, list);
  }
  function armRanking(list) {
    stopRanking?.();
    if (!list?.isConnected) return;
    const section = list.closest(".im-section");
    const prior = section?.querySelector("template[data-im-prior-ranks]");
    const rows = Array.from(list.children).filter(row => row.matches("li:not(.im-prior-rank-motion)"));
    if (!rows.length) return;
    function play(visible) {
      if (!list.isConnected) return;
      if (reduceMotion.matches || !list.animate) return revealItems(visible);
      const row = visible.find(candidate => Number(candidate.dataset.imRankDelta));
      const currentEnd = list.start + rows.length;
      const departures = prior
        ? Array.from(prior.content.cloneNode(true).children).filter(candidate => {
            const place = Number(candidate.dataset.imToRank);
            return !row || place < list.start || place >= currentEnd;
          }).slice(0,1)
        : [];
      if (!row && !departures.length) return revealItems(visible);
      const first = visible[0];
      const origin = first.getBoundingClientRect().top - list.getBoundingClientRect().top;
      const rowIsMoving = Boolean(row);
      const animations = departures.map(row => {
        row.style.top = Math.max(0, origin) + "px";
        row.setAttribute("aria-hidden", "true");
        list.append(row);
        const fall = Math.min(148, 66 + (Number(row.dataset.imToRank) - Number(row.dataset.imFromRank)) * 10);
        const motion = row.animate([
          {transform:"translateY(0)",opacity:0},
          {transform:"translateY(0)",opacity:1,offset:.13},
          {transform:"translateY(0)",opacity:1,offset:.23},
          {transform:"translateY(" + fall + "px)",opacity:0}
        ], {duration:550,delay:rowIsMoving ? 770 : 0,fill:"both",easing:"cubic-bezier(.42,0,.58,1)"});
        motion.id = "industry-prior-rank-fall";
        return motion;
      });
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
        move = animateRankChange(row, neighbors, {x:0,y:screenTravel(y, bounds, area, limit),from,to});
        animations.push(...move.animations);
      }
      return settleMotion(animations, () => {
        departures.forEach(row => row.remove());
        move?.reset();
      });
    }
    stopRanking = waitForReading(rows, play, list);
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
    clearRotation();
  }
  function revealOnScroll(root) {
    const sections = Array.from(root.querySelectorAll(".im-section, .im-related")).filter(section =>
      !section.matches("#im-heat, #im-ranking, .im-concept, .im-daily-rotation, .im-detail") &&
      !section.querySelector("[data-im-rotation]"));
    const observers = sections.map(section => waitForReading([section], () => {
      section.classList.add("im-reveal");
      return () => section.classList.remove("im-reveal");
    }, section));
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
      initDeck(board);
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
        queueRotation(rotation, sample?.dataset.imSeries);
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
