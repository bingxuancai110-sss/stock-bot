/* ETF mode changes the shell only. The existing router owns requests and history. */
(() => {
  const etfPath = "/web/active-etf";
  const homePath = "/web/portfolio";
  const storedReturn = "stockbot-etf-return";
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let transition = null;
  let pending = null;

  const nav = () => document.querySelector(".app-bottom-nav[data-etf-nav]");
  const group = mode => nav()?.querySelector(`[data-etf-nav-group="${mode}"]`);
  const modeOf = url => url.pathname === etfPath ? "etf" : "main";
  const selected = () => group("main")?.hidden ? "etf" : "main";

  function safeReturn(path) {
    const url = new URL(path || homePath, location.origin);
    if (url.origin !== location.origin || url.pathname === etfPath) return homePath;
    const allowed = Array.from(group("main")?.querySelectorAll("a") || [], link => link.pathname);
    if (!allowed.includes(url.pathname)) return homePath;
    const code = url.searchParams.get("code");
    return code && /^[0-9A-Z.]{1,12}$/.test(code) ? url.pathname + "?code=" + code : url.pathname;
  }

  function syncSelection() {
    if (location.pathname !== etfPath) return;
    const params = new URL(location.href).searchParams;
    const selectedKey = params.get("view") === "flows" ? "etf_flows"
      : params.get("view") === "reports" || params.get("tab") === "daily"
        ? "etf_reports" : "active_etf";
    group("etf")?.querySelectorAll("[data-app-nav-key]").forEach(link => {
      const active = link.dataset.appNavKey === selectedKey;
      link.classList.toggle("on", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    window.StockBotExperience?.sync?.();
  }

  function setMode(mode) {
    const bar = nav();
    if (!bar) return;
    for (const key of ["main", "etf"]) {
      const row = group(key);
      row.hidden = row.inert = key !== mode;
    }
    bar.setAttribute("aria-label", mode === "etf" ? "主動式 ETF 導覽" : "主要導覽");
    window.StockBotExperience?.sync?.();
  }

  function settle(state) {
    if (transition !== state) return false;
    transition = null;
    for (const animation of state.animations) animation.cancel();
    nav()?.removeAttribute("aria-busy");
    return true;
  }

  function reconcile() {
    if (transition) settle(transition);
    pending = null;
    setMode(modeOf(location));
    syncSelection();
  }

  function play(state, node, frames, duration, delay = 0) {
    const animation = node.animate(frames, {
      duration, delay, fill: "both", easing: "cubic-bezier(.23,.75,.27,1)"
    });
    state.animations.push(animation);
    return animation.finished.catch(() => {});
  }

  async function phase(state, row, anchor, duration, after) {
    const bounds = row.getBoundingClientRect();
    const hinge = Math.max(0, Math.min(bounds.width, anchor - bounds.left));
    row.style.setProperty("--etf-nav-hinge", `${hinge}px`);
    const surface = row.querySelector(".etf-nav-surface");
    const collapsed = {scale: "0.17 0.92", opacity: .74};
    const expanded = {scale: "1 1", opacity: 1};
    const frames = after ? [collapsed, expanded] : [expanded, collapsed];
    const animations = [play(state, surface, frames, duration)];
    for (const link of row.querySelectorAll(":scope > a")) {
      const offset = hinge - link.offsetLeft - link.offsetWidth / 2;
      const open = {translate: "0px 0px", opacity: 1};
      const anchorLink = link.dataset.appNavKey === "active_etf";
      const shut = {translate: `${offset}px 0px`, opacity: anchorLink ? .9 : 0};
      const delay = after ? Math.round(Math.min(Math.abs(offset) / 12, 20)) : 0;
      animations.push(play(state, link, after ? [shut, open] : [open, shut], duration - delay, delay));
    }
    let timeout;
    try {
      await Promise.race([Promise.all(animations), new Promise(resolve => {
        timeout = setTimeout(resolve, duration + 35);
      })]);
    } finally {
      clearTimeout(timeout);
    }
  }

  function focusDestination(row, target) {
    const link = [...row.querySelectorAll("a")].find(item => item.pathname === target.pathname);
    (link || row.querySelector("a"))?.focus({preventScroll:true});
  }

  function request(target, push, navigate) {
    const bar = nav();
    if (!bar || target.origin !== location.origin) return false;
    if (!push) {
      reconcile();
      return false;
    }
    if (transition) return true;
    const from = selected();
    const to = modeOf(target);
    if (from === to) return false;
    if (to === "etf") {
      try { sessionStorage.setItem(storedReturn, safeReturn(location.href)); } catch (_) {}
    }
    const old = group(from);
    const next = group(to);
    const focus = old.contains(document.activeElement);
    if (motion.matches || document.hidden || !bar.animate || !bar.getClientRects().length) {
      if (focus) document.activeElement.blur();
      setMode(to);
      if (focus) focusDestination(next, target);
      pending = target.pathname;
      navigate();
      return true;
    }
    const incoming = to === "etf";
    const main = group("main");
    const button = main.querySelector('[data-app-nav-key="active_etf"]');
    const box = (incoming ? button : old.querySelector('[data-app-nav-key="active_etf"]')).getBoundingClientRect();
    const oldBounds = old.getBoundingClientRect();
    const storedHinge = Number(bar.dataset.etfHinge);
    const hinge = !incoming && Number.isFinite(storedHinge) ? storedHinge
      : Math.max(.12, Math.min(.88, (box.left + box.width / 2 - oldBounds.left) / oldBounds.width));
    bar.dataset.etfHinge = String(hinge);
    const anchor = oldBounds.left + oldBounds.width * hinge;
    const state = {animations: []};
    transition = state;
    bar.setAttribute("aria-busy", "true");
    (async () => {
      try {
        await phase(state, old, anchor, incoming ? 140 : 125, false);
        if (transition !== state) return;
        if (focus) document.activeElement.blur();
        setMode(to);
        pending = target.pathname;
        navigate();
        await phase(state, next, anchor, incoming ? 170 : 145, true);
        if (focus && transition === state) focusDestination(next, target);
      } finally {
        if (settle(state) && !pending) setMode(modeOf(location));
      }
    })();
    return true;
  }

  function exitHref(link) {
    let path;
    try { path = safeReturn(sessionStorage.getItem(storedReturn)); }
    catch (_) { path = homePath; }
    const target = new URL(path, location.origin);
    const token = new URL(link.href).searchParams.get("t") || new URL(location.href).searchParams.get("t");
    if (token) target.searchParams.set("t", token);
    return target.href;
  }

  document.addEventListener("stockbot:routecomplete", () => {
    const bar = nav();
    if (pending && bar && !document.body.classList.contains("app-route-pending")) {
      pending = null;
      if (!transition) setMode(modeOf(location));
    }
  });
  window.addEventListener("pageshow", reconcile);
  window.addEventListener("popstate", reconcile);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && transition) reconcile();
  });
  window.StockBotEtfNav = {request, exitHref, syncSelection};
  setMode(modeOf(location));
  syncSelection();
})();
