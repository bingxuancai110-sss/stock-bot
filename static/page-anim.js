/* 進頁與互動動畫（今日、主動ETF 雷達進場、排行榜換位）。
 *
 * 原則：
 * - 只改畫面，不改任何數字或計算；動畫結束後一律還原成伺服器／即時行情給的原文字。
 * - 進頁動畫每頁每天只播第一次（localStorage），換頁回來不重播。
 * - 只用 transform／opacity／clip-path，不改版面高度；用 fill:"backwards"，腳本失敗時什麼都不會被藏起來。
 * - 系統開了「減少動態效果」、分頁在背景、或瀏覽器不支援 Web Animations 時全部略過。
 * 主動ETF 往下滑「數字飛進標題列」寫在 active-etf-nav.js（跟子選單摘要條同一處管理）。
 */
(() => {
  "use strict";
  if (window.StockBotPageAnim) return;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const EASE = "cubic-bezier(.22,.8,.26,1)";
  const can = () => !reduced.matches && !document.hidden && typeof Element.prototype.animate === "function";

  function taipeiDay() {
    try { return new Date().toLocaleDateString("sv-SE", {timeZone: "Asia/Taipei"}); }
    catch (_) { return new Date().toISOString().slice(0, 10); }
  }
  // 每頁每天第一次才播；force 給測試與重播按鈕用。
  function firstToday(key, force) {
    if (force) return true;
    try {
      const k = "sb-anim:" + key, d = taipeiDay();
      if (localStorage.getItem(k) === d) return false;
      localStorage.setItem(k, d);
    } catch (_) { /* 無法存就照播，不影響功能 */ }
    return true;
  }

  function num(text) {
    const s = String(text || "").trim().replace(/[,\s元]/g, "").replace("−", "-").replace(/%$/, "");
    return /^[+-]?\d+(?:\.\d+)?$/.test(s) ? parseFloat(s) : null;
  }

  function fadeUp(nodes, delay, step, duration) {
    nodes.forEach((node, i) => node.animate(
      [{opacity: 0, transform: "translateY(8px)"}, {opacity: 1, transform: "none"}],
      {duration: duration || 360, delay: delay + i * step, easing: EASE, fill: "backwards"}));
  }

  let styled = false;
  function ensureStyle() {
    if (styled) return;
    styled = true;
    const style = document.createElement("style");
    style.textContent =
      ".sb-odo{display:inline-flex;vertical-align:top;height:1.15em;line-height:1.15em;overflow:hidden}" +
      ".sb-odo>span{display:block;height:1.15em}" +
      ".sb-odo .sb-odo-d{overflow:hidden}" +
      ".sb-odo .sb-odo-s{display:block;will-change:transform}" +
      ".sb-odo .sb-odo-s>span{display:block;height:1.15em;text-align:center}";
    document.head.appendChild(style);
  }

  /* ---------- 數字逐位翻滾：from → 元素目前顯示的值 ---------- */
  function roll(el, from, duration) {
    const final = el.textContent.trim();
    if (!/^\d{1,3}(,\d{3})*$/.test(final)) return false;
    const to = num(final);
    if (!(to > 0) || !(from >= 0) || Math.round(from) === to) return false;
    ensureStyle();
    const fromText = Math.round(from).toLocaleString("en-US").padStart(final.length, " ").slice(-final.length);
    const odo = document.createElement("span");
    odo.className = "sb-odo";
    odo.setAttribute("aria-hidden", "true");
    const strips = [];
    [...final].forEach((ch, i) => {
      if (!/\d/.test(ch)) { const s = document.createElement("span"); s.textContent = ch; odo.appendChild(s); return; }
      const cell = document.createElement("span"), strip = document.createElement("span");
      cell.className = "sb-odo-d"; strip.className = "sb-odo-s";
      for (let d = 0; d < 10; d++) { const n = document.createElement("span"); n.textContent = d; strip.appendChild(n); }
      cell.appendChild(strip); odo.appendChild(cell);
      strips.push({strip, from: /\d/.test(fromText[i]) ? +fromText[i] : 0, to: +ch});
    });
    el.setAttribute("aria-label", final);
    el.replaceChildren(odo);
    const runs = strips.map((s, k) => {
      s.strip.style.transform = `translateY(${-s.to * 10}%)`;
      if (s.from === s.to) return null;
      return s.strip.animate(
        [{transform: `translateY(${-s.from * 10}%)`}, {transform: `translateY(${-s.to * 10}%)`}],
        {duration, delay: (strips.length - 1 - k) * 35, easing: EASE, fill: "backwards"});
    }).filter(Boolean);
    const restore = () => {
      // 即時行情可能在翻滾途中改了數字：那時 odo 已被換掉，就不要蓋回舊值。
      if (odo.parentNode === el) el.textContent = el.dataset.homeOriginal || final;
      el.removeAttribute("aria-label");
    };
    Promise.all(runs.map(a => a.finished)).then(restore, restore);
    return true;
  }

  /* ---------- 今日 ---------- */
  function heroRoll(hero, page) {
    if (hero.closest(".is-privacy-hidden") || window.__stockbotHomePrivacyMasked === true) return false;
    const value = num(hero.textContent);
    const pct = num(page.querySelector("[data-home-portfolio-pct]")?.textContent);
    if (!(value > 0) || pct === null || pct <= -100) return false;
    // 起點＝依今日組合漲跌幅換算的昨收市值；只是動畫起點，不顯示也不參與計算。
    return roll(hero, value / (1 + pct / 100), 700);
  }

  function playHome(page, force) {
    if (!can() || !firstToday("home", force)) return;
    const hero = page.querySelector("[data-home-privacy-card] .hv2-px");
    if (hero && !heroRoll(hero, page)) {
      // 行情還沒到（顯示 0 或「更新中」）：等第一次真正的數字出現再翻，最多等 10 秒。
      const watch = new MutationObserver(() => {
        if (num(hero.textContent) > 0 && heroRoll(hero, page)) watch.disconnect();
      });
      watch.observe(hero, {childList: true, characterData: true, subtree: true});
      setTimeout(() => watch.disconnect(), 10000);
    }
    fadeUp([...page.querySelectorAll(".hv2-cmp > div")], 180, 70);
    fadeUp([...page.querySelectorAll(".home-impact-card")], 320, 80, 400);
    const bars = [...page.querySelectorAll("[data-home-contribution-rows] .hv2-row:not([hidden]) .hv2-cbar > i")].slice(0, 8);
    bars.forEach((bar, i) => bar.animate(
      [{transform: "scaleX(0)", transformOrigin: "left center"}, {transform: "scaleX(1)", transformOrigin: "left center"}],
      {duration: 420, delay: 450 + i * 70, easing: EASE, fill: "backwards"}));
  }

  /* ---------- 主動ETF 雷達進場：漲跌條從中間裂開、數字累加 ---------- */
  function countUp(el, duration) {
    const final = el.textContent.trim(), to = num(final);
    if (!(to > 0) || !/^\d+$/.test(final)) return;
    el.dataset.animFinal = final;          // active-etf-nav.js 讀這個，不會讀到累加中的數字
    const start = performance.now();
    const step = now => {
      if (el.dataset.animFinal !== final) return;
      const p = Math.min(1, (now - start) / duration);
      el.textContent = String(Math.round(to * (1 - Math.pow(1 - p, 3))));
      if (p < 1) requestAnimationFrame(step);
      else { el.textContent = final; delete el.dataset.animFinal; }
    };
    requestAnimationFrame(step);
  }

  function playEtf(overview, force) {
    if (!can() || !firstToday("etf", force)) return;
    const bar = overview.querySelector(".etf2-breadth");
    if (bar) bar.animate([{clipPath: "inset(0 50% 0 50% round 99px)"}, {clipPath: "inset(0 0 0 0 round 99px)"}],
                         {duration: 700, easing: EASE, fill: "backwards"});
    [".etf-radar-total b", ".etf-radar-ud .up", ".etf-radar-ud .down"]
      .forEach(sel => { const el = overview.querySelector(sel); if (el) countUp(el, 650); });
  }

  /* ---------- 排行榜：切換期間時名次換位 ---------- */
  const keyOf = row => (row.querySelector(".lb-name b")?.textContent || "").trim() + "|" +
                       (row.querySelector(".lb-participant")?.textContent || "").trim();
  let before = null;

  function snapshotBoard(page) {
    const panel = [...page.querySelectorAll("[data-board-panel]")].find(p => p.style.display !== "none" && p.offsetParent);
    if (!panel) return null;
    const rows = new Map();
    panel.querySelectorAll(".lb-member").forEach(row => {
      const r = row.getBoundingClientRect();
      rows.set(keyOf(row), {top: r.top, value: num(row.querySelector(".lb-performance")?.textContent)});
    });
    return {board: panel.dataset.boardPanel, rows};
  }

  function countBetween(el, from, to, duration) {
    const final = el.textContent;
    const digits = (final.split(".")[1] || "").replace(/\D/g, "").length || 2;
    const start = performance.now();
    el.dataset.animCounting = "1";
    const step = now => {
      if (!el.isConnected) return;
      const p = Math.min(1, (now - start) / duration), v = from + (to - from) * (1 - Math.pow(1 - p, 3));
      el.textContent = p < 1 ? (v > 0 ? "+" : v < 0 ? "-" : "") + Math.abs(v).toFixed(digits) + "%" : final;
      if (p < 1) requestAnimationFrame(step); else delete el.dataset.animCounting;
    };
    requestAnimationFrame(step);
  }

  function shuffleBoard(page) {
    const old = before;
    before = null;
    if (!old || !can()) return;
    const panel = page.querySelector(`[data-board-panel]:not([style*="display: none"])`);
    if (!panel || panel.dataset.boardPanel === old.board) return;
    const rows = [...panel.querySelectorAll(".lb-member")];
    rows.forEach((row, index) => {
      const prev = old.rows.get(keyOf(row));
      const delay = Math.min(index, 8) * 25;
      if (!prev) {
        row.animate([{opacity: 0, transform: "translateY(10px)"}, {opacity: 1, transform: "none"}],
                    {duration: 280, delay, easing: EASE, fill: "backwards"});
        return;
      }
      // 自己往上爬的那列另有 leaderboard.js 的「升名次」動畫，交給它。
      if (row.hasAttribute("data-lb-previous")) return;
      const dy = prev.top - row.getBoundingClientRect().top;
      if (Math.abs(dy) > 1) {
        const up = dy > 0;
        row.animate([
          {transform: `translateY(${dy}px)`, zIndex: up ? 3 : 1, boxShadow: up ? "0 12px 28px rgba(16,40,64,.16)" : "none"},
          {transform: "translateY(0)", zIndex: up ? 3 : 1, boxShadow: "0 0 0 rgba(16,40,64,0)"}],
          {duration: 420, delay, easing: "cubic-bezier(.2,1.2,.35,1)", fill: "backwards"});
        const place = row.querySelector(".lb-place");
        if (place) place.animate([{transform: "rotateX(90deg)"}, {transform: "none"}],
                                 {duration: 280, delay: delay + 150, easing: EASE, fill: "backwards"});
      }
      const value = row.querySelector(".lb-performance"), to = num(value?.textContent);
      if (value && prev.value !== null && to !== null && prev.value !== to) countBetween(value, prev.value, to, 450);
    });
  }

  /* ---------- 掛載 ---------- */
  let mounted = null;
  function mount() {
    const scope = document.getElementById("app-page-content") || document;
    const home = scope.querySelector("#hv2");
    const overview = scope.querySelector(".etf-radar-overview");
    const target = home || overview;
    if (!target || target === mounted) return;
    mounted = target;
    if (home) playHome(home);
    else playEtf(overview);
  }

  // 排行榜：在頁面自己的切換程式隱藏舊榜之前，先記下每列的位置（capture 階段）。
  document.addEventListener("click", event => {
    const button = event.target.closest?.("#rankTabs button[data-board]");
    const page = button?.closest("#leaderboard-page");
    if (page && !button.classList.contains("on")) before = snapshotBoard(page);
  }, true);
  document.addEventListener("leaderboard:period", event => {
    const page = event.target.closest?.("#leaderboard-page");
    if (page) shuffleBoard(page);
  });

  window.StockBotPageAnim = {
    replay(kind) {
      const scope = document.getElementById("app-page-content") || document;
      if (kind === "home") { const h = scope.querySelector("#hv2"); if (h) playHome(h, true); }
      if (kind === "etf") { const o = scope.querySelector(".etf-radar-overview"); if (o) playEtf(o, true); }
    },
  };
  document.addEventListener("stockbot:pagecontentready", mount);
  document.addEventListener("stockbot:page-ready", mount);
  window.addEventListener("pageshow", mount);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, {once: true});
  else mount();
})();
