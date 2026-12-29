/* 進頁與互動動畫（今日、主動ETF 雷達進場、排行榜換位）。
 *
 * 原則：
 * - 只改畫面，不改任何數字或計算；動畫結束後一律還原成伺服器／即時行情給的原文字。
 * - 從別頁切回來，每次都播一次；停在同一頁時背景換內容，3 分鐘內不重播。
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

  // 剛從別頁過來就一定播；同一頁裡重抓內容要離上次超過 3 分鐘。force 給下拉更新與測試用。
  const AGAIN = 180000;
  let arrived = false, at = "";
  function due(key, force) {
    try {
      const k = "sb-anim:" + key, now = Date.now(), last = Number(localStorage.getItem(k));
      if (!force && !arrived && last && now - last >= 0 && now - last < AGAIN) return false;
      localStorage.setItem(k, String(now));
    } catch (_) { /* 無法存就照播，不影響功能 */ }
    return true;
  }

  function num(text) {
    const s = String(text || "").trim().replace(/[,\s元]/g, "").replace("−", "-").replace(/%$/, "");
    return /^[+-]?\d+(?:\.\d+)?$/.test(s) ? parseFloat(s) : null;
  }

  // 進頁的共同拍子：數字翻滾、走勢線、長條都在這個時間一起停下來。
  const BEAT = 900;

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
  // total：最後一位停下來的時間；各位數由右往左稍微錯開。
  function roll(el, from, total) {
    const final = el.textContent.trim();
    if (!/^[+-]?\d{1,3}(,\d{3})*$/.test(final)) return false;
    const to = Math.abs(num(final));   // 正負號不動，只翻數字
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
    const duration = total - (strips.length - 1) * 35;
    el.setAttribute("aria-label", final);
    el.replaceChildren(odo);
    const runs = strips.map((s, k) => {
      s.strip.style.transform = `translateY(${-s.to * 10}%)`;
      if (s.from === s.to) return null;
      return s.strip.animate(
        [{transform: `translateY(${-s.from * 10}%)`}, {transform: `translateY(${-s.to * 10}%)`}],
        {duration, delay: (strips.length - 1 - k) * 35, easing: EASE, fill: "backwards"});
    }).filter(Boolean);
    // 行情剛好在途中寫回同一個數字：不算改變，繼續翻完。
    const keep = new MutationObserver(() => { if (!odo.isConnected && el.textContent === final) el.replaceChildren(odo); });
    keep.observe(el, {childList: true});
    const restore = () => {
      keep.disconnect();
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
    return roll(hero, value / (1 + pct / 100), BEAT);
  }

  function playHome(page, force) {
    if (!can() || !due("home", force)) return;
    const hero = page.querySelector("[data-home-privacy-card] .hv2-px");
    if (hero && !heroRoll(hero, page)) {
      // 行情還沒到（顯示 0 或「更新中」）：等第一次真正的數字出現再翻，最多等 10 秒。
      const watch = new MutationObserver(() => {
        if (num(hero.textContent) > 0 && heroRoll(hero, page)) watch.disconnect();
      });
      watch.observe(hero, {childList: true, characterData: true, subtree: true});
      setTimeout(() => watch.disconnect(), 10000);
    }
    const duel = page.querySelector("[data-home-duel]"), depth = window.StockBotDepth;
    if (document.documentElement.hasAttribute("data-creator-look")) { /* 創作者專屬主卡自己畫線 (creator-look.js) */ }
    else if (duel?.duel && depth) {
      // 光點帶著線跑，下面每天的小柱跟著一根根長出來。
      depth.comet(duel.querySelector("svg"), duel, duel.duel.me, BEAT + 300);
      duel.querySelectorAll(".duel-days rect").forEach((bar, i, all) => bar.animate(
        [{transform: "scaleY(0)"}, {transform: "scaleY(1)"}],
        {duration: 280, delay: i / all.length * BEAT, easing: "cubic-bezier(.2,1.2,.35,1)", fill: "backwards"}));
    } else duel?.animate([{clipPath: "inset(-8px 100% -8px 0)"}, {clipPath: "inset(-8px 0 -8px 0)"}], {duration: BEAT, easing: EASE});
    const money = page.querySelector("[data-home-today-money]");
    const rollMoney = () => window.__stockbotHomePrivacyMasked !== true && roll(money, 0, BEAT);
    if (money && !rollMoney()) {
      // 今天賺賠也一樣：行情晚一點才到，就等數字出現那一刻再翻。
      const wait = new MutationObserver(() => { if (num(money.textContent) && rollMoney()) wait.disconnect(); });
      wait.observe(money, {childList: true, characterData: true, subtree: true});
      setTimeout(() => wait.disconnect(), 10000);
    }
    fadeUp([...page.querySelectorAll(".hv2-cmp > div")], 180, 70);
    fadeUp([...page.querySelectorAll(".home-impact-card")], 320, 80, 400);
  }

  /* ---------- 持股：總市值翻滾，旁邊的小走勢同時畫到底 ---------- */
  function playPositions(sum, force) {
    if (!can() || !due("positions", force)) return;
    const total = sum.querySelector('[data-fugle-total="value"]'), day = num(sum.querySelector('[data-fugle-total="day_pl"]')?.textContent);
    if (total && day !== null && window.__stockbotHomePrivacyMasked !== true && !sum.classList.contains("is-privacy-hidden")) {
      roll(total, num(total.textContent) - day, BEAT);   // 起點＝昨收市值，只是動畫起點
    }
    sum.querySelector(".p4-spark svg")?.animate([{clipPath: "inset(-6px 100% -6px -6px)"}, {clipPath: "inset(-6px)"}], {duration: BEAT, easing: EASE});
    fadeUp([...sum.querySelectorAll(".p4-sum-grid > div")], BEAT - 540, 120, 420);
  }

  /* ---------- 主動ETF 雷達進場：漲跌條從中間裂開、數字累加 ---------- */
  // 只改文字節點的內容；用 textContent 整個換掉，每一格都會讓整頁樣式重算，手機上會卡。
  function write(el, text) {
    const only = el.childNodes.length === 1 && el.firstChild;
    if (only && only.nodeType === 3) only.data = text; else el.textContent = text;
  }
  function countUp(el, duration) {
    const final = el.textContent.trim(), to = num(final);
    if (!(to > 0) || !/^\d+$/.test(final)) return;
    el.dataset.animFinal = final;          // active-etf-nav.js 讀這個，不會讀到累加中的數字
    const start = performance.now();
    const step = now => {
      if (el.dataset.animFinal !== final) return;
      const p = Math.max(0, Math.min(1, (now - start) / duration));
      write(el, String(Math.round(to * (1 - Math.pow(1 - p, 3)))));
      if (p < 1) requestAnimationFrame(step);
      else { write(el, final); delete el.dataset.animFinal; }
    };
    requestAnimationFrame(step);
  }

  function playEtf(overview, force) {
    if (!can() || !due("etf", force)) return;
    const bar = overview.querySelector(".etf2-breadth");
    if (bar) bar.animate([{clipPath: "inset(0 50% 0 50% round 99px)"}, {clipPath: "inset(0 0 0 0 round 99px)"}],
                         {duration: BEAT, easing: EASE, fill: "backwards"});
    [".etf-radar-total b", ".etf-radar-ud .up", ".etf-radar-ud .down"]
      .forEach(sel => { const el = overview.querySelector(sel); if (el) countUp(el, BEAT); });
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
      rows.set(keyOf(row), {top: r.top, left: r.left, width: r.width, value: num(row.querySelector(".lb-performance")?.textContent)});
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
      const p = Math.max(0, Math.min(1, (now - start) / duration)), v = from + (to - from) * (1 - Math.pow(1 - p, 3));
      write(el, p < 1 ? (v > 0 ? "+" : v < 0 ? "-" : "") + Math.abs(v).toFixed(digits) + "%" : final);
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
      const box = row.getBoundingClientRect(), dy = prev.top - box.top, dx = prev.left + prev.width / 2 - box.left - box.width / 2;
      if (Math.abs(dy) > 1 || Math.abs(dx) > 1) {
        const up = dy > 0;
        row.animate([
          {transform: `translate(${dx}px,${dy}px)`, zIndex: up ? 3 : 1, boxShadow: up ? "0 12px 28px rgba(16,40,64,.16)" : "none"},
          {transform: "translateY(0)", zIndex: up ? 3 : 1, boxShadow: "0 0 0 rgba(16,40,64,0)"}],
          {duration: 420, delay, easing: "cubic-bezier(.2,1.2,.35,1)", fill: "backwards"});
        const place = row.querySelector(".lb-place");
        if (place) place.animate([{transform: "rotateX(90deg)"}, {transform: "none"}],
                                 {duration: 280, delay: delay + 150, easing: EASE, fill: "backwards"});
      }
      const value = row.querySelector(".lb-performance"), to = num(value?.dataset.animFinal || value?.textContent);
      if (value && prev.value !== null && to !== null && prev.value !== to) countBetween(value, prev.value, to, 450);
    });
  }

  /* ---------- 掛載 ---------- */
  let mounted = null;
  function mount() {
    const scope = document.getElementById("app-page-content") || document;
    // 每一頁都要記，才知道是不是從別頁切回來的。
    arrived = at !== location.pathname;
    at = location.pathname;
    const home = scope.querySelector("#hv2");
    const overview = scope.querySelector(".etf-radar-overview");
    const positions = scope.querySelector("#portfolio-v2 .p4-sum");
    const target = home || overview || positions;
    if (!target || target === mounted) return;
    mounted = target;
    if (home) playHome(home);
    else if (overview) playEtf(overview);
    else playPositions(positions);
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
      if (kind === "positions") { const s = scope.querySelector("#portfolio-v2 .p4-sum"); if (s) playPositions(s, true); }
      if (kind === "etf") { const o = scope.querySelector(".etf-radar-overview"); if (o) playEtf(o, true); }
    },
  };
  document.addEventListener("stockbot:pagecontentready", mount);
  document.addEventListener("stockbot:page-ready", mount);
  window.addEventListener("pageshow", mount);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount, {once: true});
  else mount();
})();
