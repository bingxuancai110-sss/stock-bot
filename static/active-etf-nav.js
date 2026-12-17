/* ETF mode changes the shell only. The existing router owns requests and history. */
(() => {
  const etfPath = "/web/active-etf";
  const homePath = "/web/portfolio";
  const storedReturn = "stockbot-etf-return";
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let animation = null;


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

  function selectEtfTab() {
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
  }

  // The shell calls this after it commits content and history. A click, preload,
  // cancellation or failed request must never change the visible navigation.
  function syncSelection(animate = true) {
    const bar = nav();
    const mode = modeOf(location);
    const next = group(mode);
    const old = group(mode === "etf" ? "main" : "etf");
    if (!bar || !old || !next) return;
    const changed = selected() !== mode;
    const moveFocus = changed && old.contains(document.activeElement)
      && document.activeElement.matches(":focus-visible");
    old.hidden = old.inert = true;
    next.hidden = next.inert = false;
    bar.setAttribute("aria-label", mode === "etf" ? "主動式 ETF 導覽" : "主要導覽");
    selectEtfTab();
    if (moveFocus) (next.querySelector("a.on") || next.querySelector("a"))?.focus({preventScroll:true});
    window.StockBotExperience?.sync?.();
    if (changed && animate) reveal(next, mode);
  }

  function stopMotion() {
    animation?.cancel();
    animation = null;
  }

  function reveal(row, mode) {
    stopMotion();
    if (motion.matches || document.hidden || !row.animate) return;
    const x = mode === "etf" ? 12 : -12;
    animation = row.animate([
      {opacity: .55, transform: `translate3d(${x}px,0,0)`},
      {opacity: 1, transform: "translate3d(0,0,0)"}
    ], {duration: 215, easing: "cubic-bezier(.2,.78,.25,1)"});
  }

  function rememberReturn(target) {
    if (target.origin !== location.origin || modeOf(target) !== "etf" || modeOf(location) === "etf") return;
    try { sessionStorage.setItem(storedReturn, safeReturn(location.href)); } catch (_) {}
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

  window.addEventListener("pagehide", stopMotion);
  window.addEventListener("pageshow", () => syncSelection(false));
  motion.addEventListener?.("change", stopMotion);
  window.StockBotEtfNav = {rememberReturn, exitHref, syncSelection};
  syncSelection(false);
})();
