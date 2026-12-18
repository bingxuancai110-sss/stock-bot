/* 主動ETF 子分頁：頁首下方一排膠囊（ETF 雷達／操作日報／今日訊號／個股反查／影子基金）。
 * 底部永遠是主站五格，主動ETF 那格保持亮著；這裡只負責膠囊的選中狀態與捲到看得到。
 * 換頁、快取與歷史紀錄都由殼層路由處理。 */
(() => {
  const etfPath = "/web/active-etf";
  const homePath = "/web/portfolio";
  const motion = matchMedia("(prefers-reduced-motion: reduce)");

  const bar = () => document.querySelector("[data-etf-subnav]");

  function keyFor(url) {
    const params = url.searchParams;
    const view = params.get("view");
    if (view === "shadow") return "etf_shadow";
    if (view === "lookup") return "etf_lookup";
    if (view === "flows") return "etf_flows";
    if (view === "reports" || params.get("tab") === "daily") return "etf_reports";
    return "active_etf";
  }

  function syncSelection() {
    const nav = bar();
    if (!nav) return;
    const inEtf = location.pathname === etfPath;
    nav.classList.toggle("is-active", inEtf);
    document.body.classList.toggle("etf-subnav-on", inEtf);
    if (!inEtf) return;
    const selectedKey = keyFor(new URL(location.href));
    let current = null;
    nav.querySelectorAll("[data-app-nav-key]").forEach(link => {
      const active = link.dataset.appNavKey === selectedKey;
      link.classList.toggle("on", active);
      if (active) { link.setAttribute("aria-current", "page"); current = link; }
      else link.removeAttribute("aria-current");
    });
    const track = nav.querySelector(".etf-subnav-track");
    if (current && track && track.scrollWidth > track.clientWidth) {
      const left = current.offsetLeft - (track.clientWidth - current.offsetWidth) / 2;
      track.scrollTo({left: Math.max(0, left), behavior: motion.matches ? "auto" : "smooth"});
    }
  }

  // 舊版底部「返回」鈕已移除；保留介面給殼層呼叫，不再改動導覽。
  function rememberReturn() {}
  function exitHref() { return new URL(homePath, location.origin).href; }

  window.addEventListener("pageshow", syncSelection);
  window.addEventListener("popstate", () => requestAnimationFrame(syncSelection));
  document.addEventListener("stockbot:pagecontentready", syncSelection);
  window.StockBotEtfNav = {rememberReturn, exitHref, syncSelection};
  syncSelection();
})();
