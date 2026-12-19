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

  // 雷達頁：雷達卡滑出畫面後，子選單下方顯示一條「N 檔 ▲上漲 ▼下跌」摘要。
  let miniObserver = null;
  function syncMini() {
    const nav = bar();
    if (miniObserver) { miniObserver.disconnect(); miniObserver = null; }
    document.body.classList.remove("etf-mini-on");
    if (!nav) return;
    let mini = nav.querySelector(".etf-subnav-mini");
    const overview = location.pathname === etfPath && keyFor(new URL(location.href)) === "active_etf"
      ? document.querySelector("#app-page-content .etf-radar-overview") : null;
    if (!overview) { if (mini) mini.remove(); return; }
    // 進場動畫（page-anim.js）累加數字時，data-anim-final 放的是最終值。
    const text = sel => { const el = overview.querySelector(sel); return el ? (el.dataset.animFinal || el.textContent).trim() : ""; };
    const total = text(".etf-radar-total b");
    const up = text(".etf-radar-ud .up"), down = text(".etf-radar-ud .down");
    const day = text("header time").replace(/\s*收盤$/, "");
    const n = v => Number(v) || 0;
    const sum = n(up) + n(down) || 1;
    if (!mini) {
      // 用 div 而非 <a>：子選單的連結樣式（膠囊、顯示方式）不該套到這條摘要上。
      mini = document.createElement("div");
      mini.className = "etf-subnav-mini";
      mini.setAttribute("role", "button");
      mini.tabIndex = 0;
      mini.setAttribute("aria-label", "回到 ETF 雷達");
      const toTop = () => window.scrollTo({top: 0, behavior: motion.matches ? "auto" : "smooth"});
      mini.addEventListener("click", toTop);
      mini.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toTop(); } });
      nav.appendChild(mini);
    }
    const esc = v => String(v).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
    mini.innerHTML = `<span><b>${esc(total)}</b> 檔</span>` +
      (up || down ? `<span class="up">▲ <b>${esc(up)}</b></span><span class="down">▼ <b>${esc(down)}</b></span>` +
        `<span class="mb" aria-hidden="true"><i class="up" style="width:${n(up) / sum * 100}%"></i><i class="down" style="width:${n(down) / sum * 100}%"></i></span>` : "") +
      (day ? `<time>${esc(day.slice(5).replace("-", "/"))}</time>` : "");
    if (!("IntersectionObserver" in window)) return;
    miniObserver = new IntersectionObserver(entries => {
      const entry = entries[entries.length - 1];
      const on = !entry.isIntersecting && entry.boundingClientRect.top < 0;
      const was = document.body.classList.contains("etf-mini-on");
      document.body.classList.toggle("etf-mini-on", on);
      if (on && !was) flyIn(overview, mini);
    }, {rootMargin: "-130px 0px 0px 0px"});
    miniObserver.observe(overview);
  }

  // 雷達卡滑出畫面的瞬間：摘要條裡的數字與比例條從卡片原本的位置飛上來（0.28 秒，一次）。
  // 只做位置動畫，不改文字；沒有動畫支援或開了減少動態時直接顯示。
  function flyIn(overview, mini) {
    if (motion.matches || document.hidden || !mini.animate) return;
    const pairs = [
      [".etf-radar-total b", "span:first-child b"],
      [".etf-radar-ud .up", ".up b"],
      [".etf-radar-ud .down", ".down b"],
      [".etf2-breadth", ".mb"],
    ];
    pairs.forEach(([from, to]) => {
      const a = overview.querySelector(from), b = mini.querySelector(to);
      if (!a || !b) return;
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      if (!rb.width || !ra.width) return;
      const dx = ra.left - rb.left, dy = ra.top - rb.top, sx = ra.width / rb.width, sy = ra.height / rb.height;
      const bar = b.classList.contains("mb");
      b.animate([
        {transformOrigin: "0 0", transform: `translate(${dx}px,${dy}px) scale(${bar ? sx : Math.min(2.4, sx)},${bar ? Math.min(1.6, sy) : Math.min(2.4, sx)})`, opacity: .4},
        {transformOrigin: "0 0", transform: "none", opacity: 1}],
        {duration: 280, easing: "cubic-bezier(.2,.8,.2,1)", fill: "backwards"});
    });
  }

  // 舊版底部「返回」鈕已移除；保留介面給殼層呼叫，不再改動導覽。
  function rememberReturn() {}
  function exitHref() { return new URL(homePath, location.origin).href; }

  function sync() { syncSelection(); syncMini(); }
  window.addEventListener("pageshow", sync);
  window.addEventListener("popstate", () => requestAnimationFrame(sync));
  document.addEventListener("stockbot:pagecontentready", sync);
  window.StockBotEtfNav = {rememberReturn, exitHref, syncSelection};
  sync();
})();
