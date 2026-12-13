/* ETF mode changes the shell only. The existing router owns requests and history. */
(() => {
  const etfPath = "/web/active-etf";
  const homePath = "/web/portfolio";
  const storedReturn = "stockbot-etf-return";
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let animation = null;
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
    const params = new URLSearchParams();
    if (code && /^[0-9A-Z.]{1,12}$/i.test(code)) params.set("code", code);
    for (const key of ["mode", "tab", "view", "sort", "period"]) {
      const value = url.searchParams.get(key);
      if (value && /^[a-z0-9_-]{1,32}$/i.test(value)) params.set(key, value);
    }
    return url.pathname + (params.size ? "?" + params : "");
  }

  function syncSelection() {
    if (location.pathname !== etfPath) return;
    const params = new URL(location.href).searchParams;
    const selectedKey = params.get("view") === "shadow" ? "etf_shadow"
      : params.get("view") === "lookup" ? "etf_lookup"
      : params.get("view") === "flows" ? "etf_flows"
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

  function reconcile() {
    pending = null;
    setMode(modeOf(location));
    syncSelection();
  }

  function reveal(row, mode) {
    animation?.cancel();
    animation = null;
    if (motion.matches || document.hidden || !row?.animate) return;
    const x = mode === "etf" ? 8 : -8;
    animation = row.animate([
      {opacity: .72, transform: `translate3d(${x}px,2px,0) scale(.975)`},
      {opacity: 1, transform: "translate3d(0,0,0) scale(1)"}
    ], {duration: 160, easing: "cubic-bezier(.2,.72,.25,1)"});
  }

  function request(target, push, navigate) {
    const bar = nav();
    if (!bar || target.origin !== location.origin) return false;
    if (!push) {
      reconcile();
      return false;
    }
    const from = selected();
    const to = modeOf(target);
    if (from === to) return false;
    if (to === "etf") {
      try { sessionStorage.setItem(storedReturn, safeReturn(location.href)); } catch (_) {}
    }
    const old = group(from);
    const next = group(to);
    const focused = old.contains(document.activeElement) && document.activeElement.matches(":focus-visible");
    const links = [...next.querySelectorAll("a")];
    const destination = links.find(link => link.pathname === target.pathname &&
      new URL(link.href).searchParams.get("view") === target.searchParams.get("view")) || links[0];
    next.querySelectorAll("a.on").forEach(link => link.classList.remove("on"));
    destination?.classList.add("on");
    setMode(to);
    if (focused) destination?.focus({preventScroll: true});
    pending = target.pathname;
    reveal(next, to);
    navigate();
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
      setMode(modeOf(location));
      syncSelection();
    }
  });
  window.addEventListener("pageshow", reconcile);
  window.addEventListener("popstate", () => {
    const previous = selected();
    reconcile();
    if (selected() !== previous) reveal(group(selected()), selected());
  });
  window.StockBotEtfNav = {request, exitHref, syncSelection};
  setMode(modeOf(location));
  syncSelection();
})();
