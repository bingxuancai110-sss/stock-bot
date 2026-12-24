(() => {
  "use strict";
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const active = new Map();
  let root, sections, prices;

  function animate(node, frames, duration) {
    if (!node?.isConnected || !node.animate || document.hidden || reduced.matches) return false;
    active.get(node)?.cancel();
    const animation = node.animate(frames, {duration, easing:"cubic-bezier(.22,.8,.26,1)"});
    active.set(node, animation);
    const release = () => { if (active.get(node) === animation) active.delete(node); };
    animation.finished.then(release, release);
    return true;
  }

  function visible(node) {
    const rect = node.getBoundingClientRect();
    const header = document.querySelector(".app-header")?.getBoundingClientRect();
    const footer = document.querySelector(".app-bottom-nav")?.getBoundingClientRect();
    const viewport = window.visualViewport;
    const top = viewport?.offsetTop || 0;
    const bottom = top + (viewport?.height || innerHeight);
    const lowerEdge = footer?.height > 0 ? Math.min(bottom, footer.top) : bottom;
    return rect.height > 0 && rect.top < lowerEdge && rect.bottom > Math.max(top, header?.bottom || 0);
  }

  function number(text) {
    const value = String(text).trim().replace(/[,％%]/g, "").replace("−", "-");
    return /^[+-]?\d+(?:\.\d+)?$/.test(value) ? Number(value) : null;
  }

  function quote(node, previous, current) {
    const before = number(previous), after = number(current);
    if (!node || before === null || after === null || before === after ||
        node.closest(".is-privacy-hidden, [hidden]") || !visible(node)) return;
    const color = after > before ? "rgba(192,62,56,.15)" : "rgba(24,115,84,.15)";
    animate(node, [{backgroundColor:color}, {backgroundColor:"transparent"}], 250);
  }

  function signal(node) {
    if (!node || !visible(node)) return false;
    return animate(node, [{opacity:.72, transform:"translateY(3px)"}, {opacity:1, transform:"none"}], 210);
  }

  function fade(node) {
    return animate(node, [{opacity:.76}, {opacity:1}], 160);
  }

  function release() {
    sections?.disconnect();
    prices?.disconnect();
    active.forEach(animation => animation.cancel());
    active.clear();
    root = sections = prices = null;
  }

  function observeSections(page, selector, play) {
    if (!("IntersectionObserver" in window)) return;
    sections = new IntersectionObserver((entries, observer) => {
      for (const entry of entries) {
        if (entry.intersectionRatio < .35 || !visible(entry.target)) continue;
        observer.unobserve(entry.target);
        play(entry.target);
      }
    }, {threshold:.35, rootMargin:"-84px 0px -64px"});
    page.querySelectorAll(selector).forEach(node => sections.observe(node));
  }

  function observePrices(page) {
    const selector = "#portfolio-v2 [data-position-price]";
    const valueByNode = new WeakMap();
    page.querySelectorAll(selector).forEach(node => valueByNode.set(node, node.textContent));
    prices = new MutationObserver(records => {
      const changed = new Set();
      for (const record of records) {
        const element = record.target.nodeType === Node.ELEMENT_NODE ? record.target : record.target.parentElement;
        const node = element?.closest(selector);
        if (node) changed.add(node);
      }
      for (const node of changed) {
        const current = node.textContent;
        quote(node, valueByNode.get(node), current);
        valueByNode.set(node, current);
      }
    });
    prices.observe(page, {subtree:true, characterData:true, childList:true});
  }

  function mount() {
    const scope = document.getElementById("app-page-content");
    const page = scope?.querySelector("#hv2, #portfolio-v2");
    if (!page || root === page) return;
    release();
    root = page;
    if (page.id === "hv2") {
      observeSections(page, ".hv2-feature-section, .home-impact-section, .home-holdings-preview", fade);
      return;
    }
    observePrices(page);
    observeSections(page, ".position-allocation-visual svg, .p2-weight-track > i", node => {
      if (node.matches("svg")) {
        animate(node, [{opacity:.48, transform:"scale(.9) rotate(-12deg)"}, {opacity:1, transform:"none"}], 480);
      } else {
        animate(node, [
          {opacity:.66, transformOrigin:"left center", transform:"scaleX(0)"},
          {opacity:1, transformOrigin:"left center", transform:"scaleX(1)"}
        ], 420);
      }
    });
  }

  window.StockBotDashboardMotion = {quote, signal, fade};
  document.addEventListener("stockbot:pageleaving", release);
  document.addEventListener("stockbot:pagecontentready", mount);
  document.addEventListener("stockbot:page-ready", mount);
  window.addEventListener("pagehide", release);
  window.addEventListener("pageshow", mount);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, {once:true});
  else mount();
})();
