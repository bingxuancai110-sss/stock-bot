(() => {
  if (window.stockbotIndustryRowMotion) return;
  window.stockbotIndustryRowMotion = true;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const selector = "[data-im-row-motion]";
  let list, changes, frame = 0, played, cancelMotion;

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

  function move(slots, index, origin, direction, from) {
    const lead = slots[index];
    const timing = {duration:920, fill:"both"};
    const travel = px => "translate3d(0," + px + "px,0)";
    lead.row.classList.add("im-rank-journey", direction > 0 ? "im-rank-rise" : "im-rank-fall");
    const animations = [lead.row.animate([
      {transform:travel(from), easing:"cubic-bezier(.25,.75,.24,1)"},
      {transform:travel(-direction * 4), offset:.72, easing:"ease-out"},
      {transform:"none", offset:.85},
      {transform:"none"}
    ], timing)];
    for (let i = Math.min(index, origin); i <= Math.max(index, origin); i++) {
      if (i === index) continue;
      const slot = slots[i];
      const previousTop = slots[i - direction].bounds.top;
      animations.push(slot.row.animate([
        {transform:travel(previousTop - slot.bounds.top), easing:"cubic-bezier(.25,.75,.24,1)"},
        {transform:"none", offset:.80},
        {transform:"none"}
      ], timing));
    }
    const stop = () => {
      if (cancelMotion !== stop) return;
      cancelMotion = null;
      animations.forEach(animation => animation.cancel());
      lead.row.classList.remove("im-rank-journey", "im-rank-rise", "im-rank-fall");
    };
    cancelMotion = stop;
    Promise.allSettled(animations.map(animation => animation.finished)).then(stop);
  }

  function update() {
    frame = 0;
    if (!list?.isConnected || document.hidden || reduced.matches ||
        list.closest("[hidden], [aria-busy=true]")) return;
    const viewport = readViewport();
    const bounds = list.getBoundingClientRect();
    if (bounds.bottom <= viewport.top || bounds.top >= viewport.bottom) {
      played = null;
      cancelMotion?.();
      return;
    }
    const top = Math.max(viewport.top, bounds.top);
    const bottom = Math.min(viewport.bottom, bounds.bottom);
    if (played?.isConnected) {
      // The element is back in its final slot when no animation is running.
      if (cancelMotion) return;
      const seen = played.getBoundingClientRect();
      if (seen.bottom > viewport.top - 24 && seen.top < viewport.bottom + 24) return;
      played = null;
    }
    const slots = Array.from(list.children, row => ({
      row, bounds:row.getBoundingClientRect(),
      delta:Number(row.dataset.imBefore) - Number(row.dataset.imPlace),
      eligible:!row.matches(":focus-within") && !row.querySelector(":scope > details[open]")
    }));
    const visible = slots.map((slot, index) => ({slot, index})).filter(({slot}) =>
      slot.eligible && slot.delta && slot.row.animate &&
      Math.min(slot.bounds.bottom, bottom) - Math.max(slot.bounds.top, top) >= slot.bounds.height * .60);
    visible.sort((a,b) => Math.abs(b.slot.delta) - Math.abs(a.slot.delta));
    for (const {slot,index} of visible) {
      const direction = Math.sign(slot.delta);
      const visualDirection = list.dataset.imMovementOrder === "weak" ? -direction : direction;
      let origin = index;
      for (let step = 1; step <= Math.min(2, Math.abs(slot.delta)); step++) {
        const next = slots[index + visualDirection * step];
        if (!next?.eligible || next.bounds.top < top || next.bounds.bottom > bottom ||
            next.bounds.top + slot.bounds.height > bottom) break;
        origin = index + visualDirection * step;
      }
      const room = visualDirection > 0 ? bottom - slot.bounds.bottom : slot.bounds.top - top;
      const from = origin === index ? visualDirection * Math.min(44, Math.max(0,room - 3)) :
        slots[origin].bounds.top - slot.bounds.top;
      if (Math.abs(from) < 22) continue;
      played = slot.row;
      move(slots,index,origin,visualDirection,from);
      if (visualDirection !== direction) {
        slot.row.classList.toggle("im-rank-rise", direction > 0);
        slot.row.classList.toggle("im-rank-fall", direction < 0);
      }
      return;
    }
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(update);
  }
  function unmount() {
    cancelAnimationFrame(frame);
    frame = 0;
    cancelMotion?.();
    changes?.disconnect();
    list = played = changes = null;
  }
  function mount() {
    const current = document.querySelector("#industry-map " + selector);
    if (current === list) return;
    unmount();
    if (!current) return;
    list = current;
    changes = new MutationObserver(() => {
      cancelMotion?.();
      played = null;
      schedule();
    });
    changes.observe(list, {childList:true});
    schedule();
  }
  // A tab opened on an older shell may still have its original rank listener.
  document.addEventListener("stockbot:industry-rankingdrawn", event => {
    if (!event.target.matches?.(selector)) return;
    event.stopImmediatePropagation();
    mount();
  }, true);
  document.addEventListener("stockbot:pagecontentready", mount);
  document.addEventListener("stockbot:industry-panelleaving", unmount);
  document.addEventListener("stockbot:pageleaving", unmount);
  document.addEventListener("pointerdown", event => {
    if (event.target.closest?.(selector)) cancelMotion?.();
  }, true);
  window.addEventListener("scroll", schedule, {passive:true});
  window.addEventListener("resize", schedule, {passive:true});
  window.addEventListener("pagehide", unmount);
  window.addEventListener("pageshow", mount);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, {once:true});
  else mount();
})();
