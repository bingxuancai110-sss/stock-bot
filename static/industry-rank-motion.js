(() => {
  if (window.stockbotIndustryRankTransitions) return;
  window.stockbotIndustryRankTransitions = true;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const selector = "[data-im-rank-animation]";
  let list, period, frame = 0;
  const effects = new Set();

  function readViewport() {
    const header = document.querySelector(".app-header")?.getBoundingClientRect();
    const nav = document.querySelector(".app-bottom-nav")?.getBoundingClientRect();
    const viewport = window.visualViewport;
    const offset = viewport?.offsetTop || 0;
    const bottom = offset + (viewport?.height || innerHeight);
    return {
      top: Math.max(offset, header?.bottom || 0) + 6,
      bottom: Math.min(bottom, nav?.height ? nav.top : bottom) - 8
    };
  }

  function move(slots, plan) {
    const {index, origin, direction, visualDirection, from} = plan;
    const lead = slots[index];
    const timing = {duration:550, fill:"both"};
    const travel = px => "translate3d(0," + px + "px,0)";
    const tone = direction > 0 ? "im-rank-rise" : "im-rank-fall";
    lead.row.classList.add("im-rank-journey", tone);
    const animations = [lead.row.animate([
      {transform:travel(from), easing:"cubic-bezier(.24,.72,.26,1)"},
      {transform:"none", offset:.86},
      {transform:"none"}
    ], timing)];
    for (let i = Math.min(index, origin); i <= Math.max(index, origin); i++) {
      if (i === index) continue;
      const slot = slots[i];
      const previousTop = slots[i - visualDirection].bounds.top;
      animations.push(slot.row.animate([
        {transform:travel(previousTop - slot.bounds.top), easing:"cubic-bezier(.24,.72,.26,1)"},
        {transform:"none", offset:.86},
        {transform:"none"}
      ], timing));
    }
    const stop = () => {
      if (!effects.delete(stop)) return;
      animations.forEach(animation => animation.cancel());
      lead.row.classList.remove("im-rank-journey", tone);
    };
    effects.add(stop);
    Promise.allSettled(animations.map(animation => animation.finished)).then(stop);
  }

  function chooseMoves(slots, top, bottom) {
    const candidates = [];
    const reversed = list.dataset.imMovementOrder === "weak";
    slots.forEach((slot, index) => {
      const height = slot.bounds.height;
      const shown = Math.min(slot.bounds.bottom, bottom) - Math.max(slot.bounds.top, top);
      if (!slot.eligible || !slot.delta || !slot.row.animate || shown < height * .60) return;

      const direction = Math.sign(slot.delta);
      const visualDirection = reversed ? -direction : direction;
      let origin = index;
      for (let step = 1; step <= Math.min(2, Math.abs(slot.delta)); step++) {
        const next = slots[index + visualDirection * step];
        if (!next?.eligible || next.bounds.top < top || next.bounds.bottom > bottom ||
            next.bounds.top + height > bottom) break;
        origin = index + visualDirection * step;
      }
      const room = visualDirection > 0 ? bottom - slot.bounds.bottom : slot.bounds.top - top;
      const from = origin === index ? visualDirection * Math.min(44, Math.max(0,room - 3)) :
        slots[origin].bounds.top - slot.bounds.top;
      if (Math.abs(from) < 22) return;

      candidates.push({
        index, origin, direction, visualDirection, from, magnitude:Math.abs(slot.delta),
        first:Math.min(slot.bounds.top, slot.bounds.top + from, slots[origin].bounds.top),
        last:Math.max(slot.bounds.bottom, slot.bounds.bottom + from, slots[origin].bounds.bottom)
      });
    });
    candidates.sort((a,b) => b.magnitude - a.magnitude || a.index - b.index);
    const lead = candidates[0];
    if (!lead) return [];
    const other = candidates.find(candidate => candidate.direction !== lead.direction &&
      (candidate.last <= lead.first || candidate.first >= lead.last));
    return other ? [lead,other] : [lead];
  }

  function play() {
    if (!list?.isConnected || document.hidden || reduced.matches ||
        list.closest("[hidden], [aria-busy=true]")) return false;
    const viewport = readViewport();
    const bounds = list.getBoundingClientRect();
    const top = Math.max(viewport.top, bounds.top), bottom = Math.min(viewport.bottom, bounds.bottom);
    if (bottom <= top) return false;

    const slots = Array.from(list.children, row => ({
      row, bounds:row.getBoundingClientRect(),
      delta:Number(row.dataset.imBefore) - Number(row.dataset.imPlace),
      eligible:!row.matches(":focus-within") && !row.querySelector(":scope > details[open]")
    }));
    const moves = chooseMoves(slots, top, bottom);
    moves.forEach(plan => move(slots,plan));
    return moves.length > 0;
  }

  function cancel() {
    cancelAnimationFrame(frame);
    frame = 0;
    effects.forEach(stop => stop());
  }

  function requestPlayback(grace = 70) {
    cancel();
    if (!list || reduced.matches) return;
    // Only an explicit view change opens a brief window for layout and paint.
    const deadline = performance.now() + grace;
    const attempt = () => {
      frame = 0;
      if (performance.now() > deadline || play()) return;
      frame = requestAnimationFrame(attempt);
    };
    frame = requestAnimationFrame(attempt);
  }

  function currentPeriod() {
    return (list?.dataset.imMovementKey || "").split("|")[0];
  }
  function unmount() {
    cancel();
    list = null;
    period = "";
  }
  function mount() {
    const current = document.querySelector("#industry-map " + selector);
    if (current === list) return;
    unmount();
    if (!current) return;
    list = current;
    period = currentPeriod();
    requestPlayback(location.hash === "#im-ranking" ? 380 : 110);
  }

  document.addEventListener("stockbot:industry-rankingdrawn", event => {
    if (!event.target.matches?.(selector)) return;
    event.stopImmediatePropagation();
    mount();
    const next = currentPeriod();
    if (next && next !== period) {
      period = next;
      requestPlayback();
    }
  }, true);
  document.addEventListener("click", event => {
    if (event.target.closest('#industry-map .im-jumps a[href="#im-ranking"]')) {
      mount();
      requestPlayback(380);
    }
  });
  document.addEventListener("stockbot:pagecontentready", mount);
  document.addEventListener("stockbot:industry-panelleaving", unmount);
  document.addEventListener("stockbot:pageleaving", unmount);
  document.addEventListener("pointerdown", event => {
    if (event.target.closest?.(selector)) cancel();
  }, true);
  window.addEventListener("wheel", cancel, {passive:true});
  window.addEventListener("touchmove", cancel, {passive:true});
  window.addEventListener("pagehide", unmount);
  window.addEventListener("pageshow", mount);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, {once:true});
  else mount();
})();
