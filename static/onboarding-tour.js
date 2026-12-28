/*
 * 新手卡片（v2，2026-12-20）
 * 原則：首頁跟大家一樣完整；新手引導只是一張小卡片，不變暗、不遮罩、不替換頁面內容。
 *
 * 一張卡、兩種擺法：
 * 1. 停在頁面最上面（今日／持股／主動ETF／選股／更多）：新手任務，可收起／展開、可「先不要顯示」。
 * 2. 導覽中：同一張卡浮在畫面頂端，一步一步寫說明；畫面上只用藍色框線標出在講哪裡，頁面照樣能滑、能點。
 *
 * - 新註冊帳號：伺服器設 cookie sb_tour=pending，第一次進站自動打開「歡迎」卡。
 * - 還沒有持股、也沒看過導覽的帳號：不管從註冊或登入進來，第一次開今日頁也會自動打開。
 * - 任何人：網址帶 ?tour=1，或點 [data-sb-tour-start] 可重看。
 * - 看完或跳過、任務進度都依帳號分開記在 localStorage（同一支手機換新帳號會重新開始），並清掉 cookie。
 */
(function () {
  'use strict';
  var DONE_KEY = 'sb_tour_done_v1';
  var SEEN_PREFIX = 'sb_seen_', ON_KEY = 'sb_quest_on_v1', HIDE_KEY = 'sb_quest_hidden_v1';
  var STATE_KEY = 'sb_quest_state_v1', OPEN_KEY = 'sb_nq_open_v1';

  // 每一步：page = 底部導航 key（要先切到那一頁）、sel = 要框起來的元件（依序找第一個看得到的）。
  // 找不到元件時（例如還沒有持股）就只顯示說明，不會卡住。內容只寫網站現有的功能。
  var STEPS = [
    { page: 'portfolio', path: '/web/portfolio', sel: ['[data-home-privacy-card]'], chapter: '今日', title: '總市值與損益',
      text: '你的總市值、成本和持倉損益。還沒有持股時是 0，記下第一筆就會開始算；點眼睛可以把金額藏起來。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['.hv2-feature-launcher a[href^="/web/stocks"]'], chapter: '今日', title: '個股概況',
      text: '搜尋任何一檔：現在貴不貴、營收有沒有成長、有沒有賺錢、誰在買賣、股價走到哪、最近有什麼事，點一題就展開細節。右上角「跟別檔比」可以拿幾檔一起比。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['.hv2-feature-launcher'], chapter: '今日', title: '捷徑',
      text: '個股概況、產業地圖、大盤多空，一點就到。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['.duel-top', '.hv2-cmp'], chapter: '今日', title: '大盤對照',
      text: '今天賺賠多少、贏還是輸大盤；下面的線是近一個月你和大盤的走勢，方塊是每天的輸贏。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['[data-home-tile="pulse"]', '[data-market-pulse]'], chapter: '今日', title: '大盤多空',
      text: '上漲、下跌家數做成儀表；下面還有外資台指期未平倉和美元兌台幣，點開看近 60 日走勢。' },
    { page: 'portfolio', path: '/web/portfolio', sel: ['.app-notice-link'], chapter: '今日', title: '通知台',
      text: '持股的公司重大訊息、即將除權息等「持股事件」都會收在這裡。手機推播可以在「更多 → 我的帳號與設定 → 通知設定」打開。' },
    { page: 'positions', path: '/web/positions', sel: ['.p3-add', '[data-p2-add]'], chapter: '持股', title: '新增交易',
      text: '按這裡記錄買賣。只記在你的組合裡，不會送出任何券商委託。遇到配股或股票分割，股數會自動幫你調整。' },
    { page: 'positions', path: '/web/positions', sel: ['.p4-sum', '.position-allocation'], chapter: '持股', title: '總覽與資產配置',
      text: '總市值、今日損益和未實現損益一次看完；下面的比例條含現金，點名稱看每檔佔多少。和大盤的比較收在「走勢」分頁。' },
    { page: 'positions', path: '/web/positions', sel: ['.exd-card', '[data-lazy-src*="exdiv"]', '.p2-current-list', '.p2-holdings'], chapter: '持股', title: '持股清單與除權息',
      text: '每檔有當天的走勢線，虛線是昨天收盤價；點欄位名稱可以排序。點一檔會從下面拉出大圖、判讀和買賣。持股快要除權息時會列出日期和金額，前一天也會提醒你。' },
    { page: 'active_etf', path: '/web/active-etf', sel: ['[data-etf-subnav]', '.etf-subnav'], chapter: '主動ETF', title: '五個分頁',
      text: '雷達、日報、訊號、反查、影子基金。往下滑時，它會收進標題列。' },
    { page: 'active_etf', path: '/web/active-etf', sel: ['.etf-radar-overview', '.etf-radar-breadth', '.etf-radar', '.etf-radar-status'], chapter: '主動ETF', title: '雷達',
      text: '主動式 ETF 今天整體漲跌、經理人加碼與減碼的檔數，比例條一眼看出來。' },
    { page: 'screener', path: '/web/workbench', sel: ['.wb-tabs', '.wb-asset-tabs'], chapter: '選股', title: '策略分類',
      text: '波段、雷達、籌碼、成效。波段每週五收盤後選一次股；點分頁就切換。' },
    { page: 'screener', path: '/web/workbench', sel: ['.wb-tabs', '.wb-asset-tabs'], chapter: '選股', title: '籌碼',
      text: '法人買賣榜，還有連買鎖碼、大戶增加、融資減少三個全市場排行。週末和假日，首頁右下角也會有「籌碼」泡泡可以直接看。' },
    { page: 'screener', path: '/web/workbench', sel: ['.wb-row-wrap', '.wb-rich-row', '.wb-row', '.wb-table', '.sw-card'], chapter: '選股', title: '名單與理由',
      text: '名單上的股票都附上榜依據；波段分頁還寫出選股規則和過去五年的回測。點一檔看完整分析。' },
    { page: 'more', path: '/web/more', sel: ['.mp-group'], chapter: '更多', title: '常用與工具',
      text: '排行榜、產業地圖、交易紀錄，都收在這裡。' },
    { page: 'more', path: '/web/more', sel: ['[data-sb-tour-start]', '.mp-page'], chapter: '更多', title: '換風格・重看導覽',
      text: '「我的帳號與設定 → 外觀」可以換網站風格，也有深色的；想再看一次導覽，就點這裡。' }
  ];
  var CHAPTERS = ['今日', '持股', '主動ETF', '選股', '更多'];

  // 新手任務。step = 「去做」要帶去導覽的哪一步。
  var TASKS = [
    { id: 'tour', title: '看新手導覽', sub: STEPS.length + ' 步認識每個分頁' },
    { id: 'position', title: '新增第一筆持股', sub: '記一筆交易，損益才會開始算', step: 7, cta: '我來新增',
      hint: '按這裡記錄買賣。只記在你的組合，不會送出任何券商委託。記完這一筆，任務就自動打勾。' },
    { id: 'screener', title: '逛一次選股', sub: '點一檔看上榜理由', step: 13, cta: '知道了',
      hint: '名單上的股票都附上榜依據，點一檔看完整分析。' },
    { id: 'etf', title: '看主動 ETF 雷達', sub: '經理人今天加碼／減碼', step: 11, cta: '知道了',
      hint: '主動式 ETF 今天整體漲跌、經理人加碼與減碼的檔數，比例條一眼看出來。' },
    { id: 'install', title: '加到手機主畫面', sub: '加好後從主畫面圖示打開一次，就會打勾', href: '/web/install' }
  ];

  /* ───── 小工具 ───── */
  // 進度跟著帳號走：同一支手機登入另一個帳號時，不沿用前一個帳號的「看過了」。
  function scoped(k) {
    var u = document.body && document.body.getAttribute('data-sb-user');
    return u ? k + ':' + u : k;
  }
  function get(k) { try { return localStorage.getItem(scoped(k)); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(scoped(k), v); } catch (e) {} }
  function flag(k) { return get(k) === '1'; }
  function setFlag(k) { set(k, '1'); }
  function remember(key) { setFlag(SEEN_PREFIX + key); }
  function seen(key) { return flag(SEEN_PREFIX + key); }
  function done() { return flag(DONE_KEY); }
  function markDone() {
    setFlag(DONE_KEY);
    document.cookie = 'sb_tour=; Max-Age=0; path=/; SameSite=Lax';
  }
  function pending() { return /(?:^|;\s*)sb_tour=pending(?:;|$)/.test(document.cookie); }
  function urlAsks() {
    try { return new URLSearchParams(location.search).get('tour') === '1'; } catch (e) { return false; }
  }
  function clearUrlFlag() {
    try {
      var u = new URL(location.href);
      if (u.searchParams.has('tour')) { u.searchParams.delete('tour'); history.replaceState(history.state, '', u.toString()); }
    } catch (e) {}
  }
  function icon(d) { return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>'; }
  var I_DOWN = 'M6 9l6 6 6-6', I_UP = 'M6 15l6-6 6 6', I_X = 'M6 6l12 12M18 6L6 18', I_OK = 'M5 12.5l4.2 4.2L19 7';
  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }
  function visible(n) {
    if (!n) return false;
    var r = n.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return false;
    var s = getComputedStyle(n);
    if (s.visibility === 'hidden' || s.display === 'none') return false;
    return !n.closest('[hidden],[inert]');
  }
  function standalone() {
    return (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true;
  }
  function taskState() {
    return { tour: seen('tour'), position: seen('position'), screener: seen('screener'), etf: seen('etf'), install: standalone() || seen('app') };
  }
  function doneCount(state) { return TASKS.filter(function (t) { return state[t.id]; }).length; }
  function ring(n, total, size) {
    var r = size / 2 - 3, c = 2 * Math.PI * r, part = c * n / total;
    return '<svg class="sb-nq-ringsvg" viewBox="0 0 ' + size + ' ' + size + '" aria-hidden="true">' +
      '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '"/>' +
      (n > 0 ? '<circle class="on" cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" stroke-dasharray="' + part.toFixed(1) + ' ' + c.toFixed(1) + '"/>' : '') +
      '</svg><b>' + n + '/' + total + '</b>';
  }

  /* ───── 1. 停在頁面上的新手任務小卡 ───── */
  var dock = null;
  function dockWanted(state) {
    if (!flag(ON_KEY) || flag(HIDE_KEY) || tour) return false;
    if (doneCount(state) >= TASKS.length) return false;
    return /^\/web\/(portfolio|positions|active-etf|workbench|more)\/?$/.test(location.pathname);
  }
  function syncDock(state) {
    state = state || taskState();
    var host = document.getElementById('app-page-content');
    if (!host || !dockWanted(state)) { if (dock) { dock.remove(); dock = null; } return; }
    if (!dock) {
      // 用 div 而不是 section／button：各頁 layer 裡有大範圍的 button、section !important 樣式。
      dock = el('div', 'sb-nq sb-nq-dock');
      dock.setAttribute('role', 'region');
      dock.setAttribute('aria-label', '新手任務');
      dock.addEventListener('click', onDockClick);
    }
    if (dock.parentNode !== host || host.firstChild !== dock) host.insertBefore(dock, host.firstChild);
    var open = flag(OPEN_KEY), n = doneCount(state);
    var next = TASKS.filter(function (t) { return !state[t.id]; })[0];
    var html =
      '<div class="sb-nq-top">' +
        '<span class="sb-nq-ring">' + ring(n, TASKS.length, 40) + '</span>' +
        '<div class="sb-nq-t" data-act="toggle"><b>新手任務</b><small>' + (open ? '完成 5 件事就上手' : '下一步：' + next.title) + '</small></div>' +
        (open ? '' : '<div class="sb-nq-btn is-primary" role="button" tabindex="0" data-task="' + next.id + '">去做</div>') +
        '<div class="sb-nq-ic" role="button" tabindex="0" data-act="toggle" aria-expanded="' + open + '" aria-label="' + (open ? '收起新手任務' : '展開新手任務') + '">' + icon(open ? I_UP : I_DOWN) + '</div>' +
      '</div>' +
      (open ? '<ol class="sb-nq-list">' + TASKS.map(function (t) {
        var ok = !!state[t.id];
        return '<li class="' + (ok ? 'is-done' : '') + '"><span class="sb-nq-chk" aria-hidden="true">' + (ok ? icon(I_OK) : '') + '</span>' +
          '<span class="sb-nq-tx"><b>' + t.title + '</b><small>' + t.sub + '</small></span>' +
          (ok ? '<em>完成</em>' : '<div class="sb-nq-go" role="button" tabindex="0" data-task="' + t.id + '">去做 ›</div>') + '</li>';
      }).join('') + '</ol>' +
      '<div class="sb-nq-foot"><span>全部完成會自動消失</span><div class="sb-nq-link" role="button" tabindex="0" data-act="hide">先不要顯示</div></div>' : '');
    if (dock.dataset.html !== html) { dock.innerHTML = html; dock.dataset.html = html; }
    dock.classList.toggle('is-open', open);
  }
  function onDockClick(e) {
    var b = e.target.closest && e.target.closest('[data-act],[data-task]');
    if (!b) return;
    var act = b.getAttribute('data-act');
    if (act === 'toggle') { set(OPEN_KEY, flag(OPEN_KEY) ? '0' : '1'); syncDock(); return; }
    if (act === 'hide') {
      setFlag(HIDE_KEY); syncDock();
      toast('已收起，隨時可從「更多 → 新手導覽」回來');
      return;
    }
    var t = TASKS.filter(function (x) { return x.id === b.getAttribute('data-task'); })[0];
    if (!t) return;
    if (t.id === 'tour') { start(); return; }
    if (t.href) { location.href = t.href; return; }
    start(t);
  }
  if (typeof document.addEventListener === 'function') {
    document.addEventListener('keydown', function (e) {
      if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.closest && e.target.closest('.sb-nq [role="button"]')) {
        e.preventDefault(); e.target.click();
      }
    });
  }

  /* ───── 2. 導覽：同一張卡浮在頂端 ───── */
  var tour = null, step = -1, taskMode = null, navToken = 0, curTarget = null, onTarget = null, hl = null, rafId = 0;

  // 開好通知後的「下一步」：帶到更多頁，框出以後要改通知時從哪裡進去。
  var WHERE = { page: 'more', path: '/web/more', sel: ['.mp-account'], chapter: '更多', title: '以後想改通知，從這裡進去',
    text: '更多 → 我的帳號與設定 → 通知設定，每一種都能單獨打開或關掉。' };

  var afterWhere = null;   // 新手登入時：看完在哪裡改通知，接著開始導覽

  function start(task) {
    if (tour) return;
    if (!document.querySelector('.app-bottom-nav, .top-nav')) return; // 未登入頁面不顯示
    if (window.finishPageNavLoader) { try { window.finishPageNavLoader(); } catch (e) {} }
    tour = el('div', 'sb-nq sb-nq-float');
    tour.setAttribute('role', 'dialog');
    tour.setAttribute('aria-modal', 'false');
    tour.setAttribute('aria-live', 'polite');
    document.body.appendChild(tour);
    hl = el('div', 'sb-nq-hl');
    hl.setAttribute('aria-hidden', 'true');
    document.body.appendChild(hl);
    document.documentElement.classList.add('sb-nq-touring');
    document.addEventListener('keydown', onKey, true);
    window.addEventListener('resize', schedulePlace);
    window.addEventListener('scroll', schedulePlace, true);
    syncDock();
    requestAnimationFrame(function () { tour && tour.classList.add('is-in'); });
    if (task === WHERE) { taskMode = task; go(0, WHERE); }
    else if (task) { taskMode = task; go(task.step); }
    else showWelcome();
  }

  function close(finished) {
    if (!tour) return;
    var whole = !taskMode;
    if (whole) markDone();
    taskMode = null;
    clearUrlFlag();
    cancelAnimationFrame(rafId);
    window.removeEventListener('resize', schedulePlace);
    window.removeEventListener('scroll', schedulePlace, true);
    document.removeEventListener('keydown', onKey, true);
    var t = tour, h = hl;
    tour = null; hl = null; step = -1; curTarget = null; navToken++;
    t.classList.remove('is-in'); t.classList.add('is-leaving');
    h.remove();
    document.documentElement.classList.remove('sb-nq-low', 'sb-nq-touring');
    setTimeout(function () { t.remove(); }, 220);
    syncQuest();
    if (finished) toast('導覽完成，隨時可在「更多」重看');
    var next = afterWhere; afterWhere = null;
    if (next) setTimeout(next, 260);
    if (whole) document.dispatchEvent(new CustomEvent('sb-tour-closed'));   // 還沒問過要不要通知的，接著問（push-invite.js）
  }

  function onKey(e) {
    if (!tour) return;
    if (document.querySelector('.sb-pi-scrim')) return;   // 正在問要不要收通知：要按按鈕才能關
    if (e.key === 'Escape') { e.preventDefault(); close(false); return; }
    if (step >= 0 && !taskMode && !/INPUT|TEXTAREA|SELECT/.test((e.target && e.target.tagName) || '')) {
      if (e.key === 'ArrowRight') { e.preventDefault(); go(step + 1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); go(step - 1); }
    }
  }

  function render(html, bind) {
    tour.innerHTML = html;
    tour.classList.remove('is-swap'); void tour.offsetWidth; tour.classList.add('is-swap');
    tour.onclick = function (e) {
      var b = e.target.closest && e.target.closest('[data-act]');
      if (b && bind[b.getAttribute('data-act')]) bind[b.getAttribute('data-act')](b);
    };
    var f = tour.querySelector('.is-primary');
    if (f) setTimeout(function () { try { f.focus({ preventScroll: true }); } catch (e) {} }, 40);
  }
  function btn(act, label, primary) {
    return '<button type="button" class="sb-nq-btn' + (primary ? ' is-primary' : ' is-ghost') + '" data-act="' + act + '">' + label + '</button>';
  }
  var CLOSE_X = '<button type="button" class="sb-nq-x" data-act="close" aria-label="關閉導覽">' + icon(I_X) + '</button>';

  // 歡迎：不再是整頁大白框，就是這張卡的第一頁。
  function showWelcome() {
    step = -1; curTarget = null; hideHl();
    tour.setAttribute('aria-label', '歡迎使用台股 BOT');
    render(
      '<div class="sb-nq-k"><em class="is-hi"><b aria-hidden="true">👋</b>歡迎加入</em><span>台股 BOT</span>' + CLOSE_X + '</div>' +
      '<h3>1 分鐘認識你的投資工作台</h3>' +
      '<p>大盤、個股概況、持股損益、選股線索都在這裡。導覽會用藍框一格一格指給你看，畫面照樣可以滑、可以點。</p>' +
      '<div class="sb-nq-chaps is-intro" aria-hidden="true">' + CHAPTERS.map(function (c, k) { return '<span style="--k:' + k + '"><i>' + (k + 1) + '</i>' + c + '</span>'; }).join('') + '</div>' +
      '<p class="sb-nq-meta">共 ' + STEPS.length + ' 步・約 1 分鐘・隨時可按 × 跳過</p>' +
      '<div class="sb-nq-f">' + btn('later', '我先自己逛') + btn('go', '開始導覽', true) + '</div>',
      { close: function () { close(false); }, later: function () { close(false); }, go: function () { go(0); } });
    warmAll();
  }

  // 最後一步：問要不要收手機通知（push-invite.js）。不用問的人直接到完成卡。
  function askNotify() {
    var invite = window.sbPushInvite, token = ++navToken;
    step = -1; curTarget = null; hideHl(); setLow(false);
    if (!invite) { showFinish(); return; }
    invite.ready().then(function (mode) {
      if (!tour || token !== navToken) return;
      if (mode !== 'ask') { if (mode) invite.shown(); showFinish(mode === 'install'); return; }
      invite.mount(tour, mode, function (where) { if (tour) { if (where) go(0, WHERE); else showFinish(); } });
    });
  }

  function showFinish(needInstall) {
    step = -1; curTarget = null; hideHl();
    remember('tour');
    tour.setAttribute('aria-label', '導覽完成');
    render(
      '<div class="sb-nq-k"><em class="is-ok">' + icon(I_OK) + '導覽完成</em>' + CLOSE_X + '</div>' +
      '<h3>從第一筆持股開始吧</h3>' +
      '<p>記下一筆持股，今日頁就會開始幫你算損益。' + (needInstall ? '想收手機通知，先把台股 BOT 加到主畫面，從那裡打開就會問你要不要開啟。'
        : '也可以把台股 BOT 加到手機主畫面，像 App 一樣打開。') + '</p>' +
      '<div class="sb-nq-f"><a class="sb-nq-btn is-ghost" href="/web/install" data-act="link">加到主畫面</a>' +
      '<a class="sb-nq-btn is-primary" href="/web/positions" data-app-nav="1" data-act="link">新增第一筆持股</a></div>',
      { close: function () { close(true); }, link: function () { close(true); } });
  }

  function go(i, extra) {
    if (!tour || i < 0) return;
    if (i >= STEPS.length) { askNotify(); return; }
    step = extra ? -1 : i;
    onTarget = null;
    var s = extra || STEPS[i], token = ++navToken;
    curTarget = null; hideHl();
    setLow(false);
    var html, bind = { close: function () { close(false); } };
    if (extra) {
      tour.setAttribute('aria-label', s.title);
      html = '<div class="sb-nq-k"><em>手機通知</em><span>' + s.chapter + '</span>' + CLOSE_X + '</div>' +
        '<h3>' + s.title + '</h3><p>' + s.text + '</p><div class="sb-nq-f">' + btn('ok', '知道了', true) + '</div>';
      bind.ok = function () { if (taskMode) close(false); else showFinish(); };
      onTarget = function () { close(false); };   // 直接點框起來的那一列：讓他進去，卡片收掉
    } else if (taskMode) {
      var tk = taskMode, n = TASKS.indexOf(tk) + 1;
      tour.setAttribute('aria-label', '任務 ' + n + ' / ' + TASKS.length + '：' + tk.title);
      html = '<div class="sb-nq-k"><em>任務 ' + n + ' / ' + TASKS.length + '</em><span>' + s.chapter + '</span>' + CLOSE_X + '</div>' +
        '<h3>' + tk.title + '</h3><p>' + tk.hint + '</p>' +
        '<div class="sb-nq-f">' + btn('close', '稍後') + btn('do', tk.cta, true) + '</div>';
      bind.do = function () {
        var t = curTarget; close(false);
        if (tk.id === 'position' && t) { try { (t.matches('a,button') ? t : (t.querySelector('a,button') || t)).click(); } catch (e) {} }
        else remember(tk.id);
        setTimeout(syncQuest, 80);
      };
    } else {
      tour.setAttribute('aria-label', '導覽 ' + (i + 1) + ' / ' + STEPS.length + '：' + s.title);
      html = '<div class="sb-nq-k"><em>導覽 ' + (i + 1) + ' / ' + STEPS.length + '</em><span>' + s.chapter + '</span>' + CLOSE_X + '</div>' +
        '<h3>' + s.title + '</h3><p>' + s.text + '</p>' +
        '<div class="sb-nq-f"><div class="sb-nq-bar" aria-hidden="true"><i style="width:' + ((i + 1) / STEPS.length * 100).toFixed(1) + '%"></i></div>' +
        (i > 0 ? btn('prev', '上一步') : '') + btn('next', i === STEPS.length - 1 ? '完成' : '下一步', true) + '</div>';
      bind.next = function () { go(step + 1); };
      bind.prev = function () { go(step - 1); };
    }
    render(html, bind);
    if (!onPage(s)) waiting(s, true);
    prepare(s, token, function (t) {
      if (token !== navToken || !tour) return;
      waiting(s, false);
      curTarget = t; place();
      var next = taskMode || extra ? null : STEPS[step + 1];
      if (next && next.page !== s.page) prefetch(next.page);
    });
  }
  // 換頁中：卡片上先寫「正在打開…」，按鈕先停用，頁面載完才換回說明。
  function waiting(s, on) {
    if (!tour) return;
    tour.classList.toggle('is-waiting', on);
    var w = tour.querySelector('.sb-nq-wait');
    if (on && !w) {
      w = el('p', 'sb-nq-wait', '<i aria-hidden="true"></i>正在打開「' + s.chapter + '」…');
      var k = tour.querySelector('.sb-nq-k');
      tour.insertBefore(w, k ? k.nextSibling : tour.firstChild);
    } else if (!on && w) w.remove();
  }

  function pathOf(href) { try { return new URL(href, location.href).pathname; } catch (e) { return ''; } }
  function findTarget(sels) {
    for (var k = 0; k < sels.length; k++) {
      var list = document.querySelectorAll(sels[k]);
      for (var j = 0; j < list.length; j++) if (visible(list[j]) && !(tour && tour.contains(list[j]))) return list[j];
    }
    return null;
  }
  function navLink(page) {
    return document.querySelector('.app-bottom-nav a[data-app-nav-key="' + page + '"], .top-nav a[data-app-nav-key="' + page + '"]');
  }
  function onPage(s) {
    var link = navLink(s.page), here = location.pathname.replace(/\/$/, '');
    var want = (link && pathOf(link.getAttribute('href'))) || s.path;
    return !link || pathOf(location.href) === want || here.indexOf(s.path) === 0;
  }
  function prefetch(page) {
    var link = navLink(page);
    if (!link || !window.stockBotPrefetchPage) return Promise.resolve(false);
    return window.stockBotPrefetchPage(link.href);
  }
  // 看歡迎卡時，依導覽順序把各分頁一頁一頁先抓好（一次一頁，不擠伺服器）。
  function warmAll() {
    var pages = [];
    STEPS.forEach(function (x) { if (pages.indexOf(x.page) < 0 && !onPage(x)) pages.push(x.page); });
    pages.reduce(function (chain, page) { return chain.then(function () { return tour ? prefetch(page) : false; }); }, Promise.resolve());
  }
  function pageBusy() {
    var c = document.getElementById('app-page-content');
    return !!c && c.getAttribute('aria-busy') === 'true';
  }
  // 卡片下緣（目標要捲到它下面）與底部導航上緣。
  function freeArea() {
    var top = tour ? 8 + tour.getBoundingClientRect().height + 14 : 12;
    var nav = document.querySelector('.app-bottom-nav');
    var bottom = window.innerHeight - 10;
    if (nav && visible(nav)) bottom = Math.min(bottom, nav.getBoundingClientRect().top - 10);
    return { top: top, bottom: Math.max(top + 80, bottom) };
  }
  function scrollToTarget(t) {
    var r = t.getBoundingClientRect(), a = freeArea();
    // 固定在畫面上的元件（例如右下角的籌碼泡泡、頂端的通知鈴）不用捲。
    var fixed = false;
    for (var n = t; n && n !== document.body; n = n.parentElement) {
      var pos = getComputedStyle(n).position;
      if (pos === 'fixed' || pos === 'sticky') { fixed = true; break; }
    }
    if (fixed) return 0;
    var room = a.bottom - a.top;
    var wantTop = r.height > room ? a.top : a.top + (room - r.height) / 2;
    var delta = r.top - wantTop;
    if (Math.abs(delta) < 6) return 0;
    try { window.scrollBy({ top: delta, behavior: 'smooth' }); } catch (e) { window.scrollBy(0, delta); }
    return 1;
  }
  // 先把該頁抓好再切過去，等頁面真的載完、元件出現（最多 25 秒），再捲到卡片下面。
  function prepare(s, token, cb) {
    var switching = !onPage(s);
    if (switching) {
      prefetch(s.page).then(function () {
        if (token !== navToken || !tour) return;
        var link = navLink(s.page);
        if (link && !onPage(s)) { try { link.click(); } catch (e) {} }
        poll();
      });
    } else poll();
    var t0 = Date.now(), settledAt = 0;
    function poll() {
      if (token !== navToken || !tour) return;
      var settled = !pageBusy() && onPage(s);
      if (settled && !settledAt) settledAt = Date.now();
      if (!settled) settledAt = 0;
      var t = settled ? findTarget(s.sel) : null;
      // 頁面已載完但這個元件不存在（例如還沒有持股）：再等 1.2 秒就只顯示說明，不白等。
      if (!t && settledAt && (!switching || Date.now() - settledAt > 1200)) { cb(null); return; }
      if (t) {
        var moved = scrollToTarget(t);
        setTimeout(function () { if (token === navToken) cb(t); }, moved ? 420 : 60);
      } else if (Date.now() - t0 > 25000) cb(null);
      else setTimeout(poll, 140);
    }
  }

  /* 藍色框線：只畫一圈線，不變暗、不擋點擊。 */
  function hideHl() { if (hl) hl.classList.remove('is-on'); }
  function schedulePlace() { cancelAnimationFrame(rafId); rafId = requestAnimationFrame(place); }
  function place() {
    if (!tour || !hl) return;
    var t = curTarget && document.contains(curTarget) && visible(curTarget) ? curTarget : null;
    if (!t) { hideHl(); return; }
    var r = t.getBoundingClientRect(), pad = 5;
    if (r.bottom < 0 || r.top > window.innerHeight) { hideHl(); return; }
    var radius = parseFloat(getComputedStyle(t).borderTopLeftRadius) || 12;
    hl.style.left = (r.left - pad) + 'px';
    hl.style.top = (r.top - pad) + 'px';
    hl.style.width = (r.width + pad * 2) + 'px';
    hl.style.height = (r.height + pad * 2) + 'px';
    hl.style.borderRadius = Math.min(28, radius + pad) + 'px';
    if (!hl.classList.contains('is-on')) { hl.classList.remove('is-on'); void hl.offsetWidth; hl.classList.add('is-on'); }
    dodge(r);
  }
  // 目標被卡片蓋住（例如頁面最上面的總市值、通知鈴、固定在頂端的分頁列）：卡片換到下面，停在底部導航上方。
  function navTop() {
    var nav = document.querySelector('.app-bottom-nav');
    return nav && visible(nav) ? nav.getBoundingClientRect().top : window.innerHeight;
  }
  function dodge(r) {
    var c = tour.getBoundingClientRect(), low = tour.classList.contains('is-low');
    var hit = r.top < c.bottom + 6 && r.bottom > c.top - 6;
    if (!hit) return;
    var h = c.height, vh = window.innerHeight;
    var topSlot = { top: 8, bottom: 8 + h }, lowSlot = { top: navTop() - 8 - h, bottom: navTop() - 8 };
    var other = low ? topSlot : lowSlot;
    if (r.top < other.bottom + 6 && r.bottom > other.top - 6) return; // 兩邊都會蓋到（目標很高）：維持原位
    setLow(!low);
  }
  function setLow(on) {
    if (!tour) return;
    tour.classList.toggle('is-low', on);
    tour.style.setProperty('--sb-nq-low', Math.max(8, window.innerHeight - navTop() + 8) + 'px');
    document.documentElement.classList.toggle('sb-nq-low', on);
  }

  window.StockBotTour = {
    start: function () { start(); },
    whereToChange: function (next) { afterWhere = next || null; start(WHERE); },
    reset: function () { [DONE_KEY, HIDE_KEY, STATE_KEY, OPEN_KEY].forEach(function (k) { try { localStorage.removeItem(scoped(k)); } catch (e) {} }); }
  };

  document.addEventListener('click', function (e) {
    if (tour && onTarget && curTarget && curTarget.contains(e.target)) onTarget();
    var b = e.target.closest && e.target.closest('[data-sb-tour-start]');
    if (!b) return;
    e.preventDefault();
    if (window.finishPageNavLoader) { try { window.finishPageNavLoader(); } catch (x) {} }
    start();
  });

  /* ───── 任務進度 ───── */
  function syncQuest() {
    var state = taskState();
    announce(state);
    syncDock(state);
  }
  // 任務從沒完成變完成：跳一個小提示。
  function announce(state) {
    var before = null;
    try { before = JSON.parse(get(STATE_KEY) || 'null'); } catch (e) { before = null; }
    set(STATE_KEY, JSON.stringify(state));
    if (!before || !flag(ON_KEY)) return;
    TASKS.forEach(function (t) { if (state[t.id] && !before[t.id]) toast('完成「' + t.title + '」'); });
  }
  var toastEl = null, toastTimer = 0;
  function toast(text) {
    if (!toastEl) { toastEl = el('div', 'sb-qtoast'); toastEl.setAttribute('role', 'status'); document.body.appendChild(toastEl); }
    toastEl.innerHTML = icon(I_OK) + '<span></span>';
    toastEl.querySelector('span').textContent = text;
    toastEl.classList.remove('is-in'); void toastEl.offsetWidth; toastEl.classList.add('is-in');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove('is-in'); }, 2600);
  }

  function noteVisit() {
    var p = location.pathname, host = document.getElementById('app-page-content');
    if (p.indexOf('/web/workbench') === 0 || p.indexOf('/web/screener') === 0) remember('screener');
    if (p.indexOf('/web/active-etf') === 0 && !/[?&]view=/.test(location.search)) remember('etf');
    if (document.getElementById('ig')) checkInstall();
    if (!host) return;
    // 有持股就算完成「新增第一筆持股」：持股清單有任何一檔，或今日頁不是空持股。
    if (host.querySelector('[data-position-code]') || host.querySelector('#hv2:not([data-home-empty])')) remember('position');
    // 沒有持股的人：打開新手任務小卡。
    if (host.querySelector('#hv2[data-home-empty]')) { setFlag(ON_KEY); autoStart(); }
  }
  // 每次載入最多自動打開一次；看過、跳過或收起過新手任務的帳號不再自動打開。
  var autoStarted = false;
  function autoStart() {
    if (autoStarted || tour || done() || flag(HIDE_KEY)) return;
    autoStarted = true;
    // 先問要不要收通知，答完再開始導覽（push-invite.js）；不用問的直接開始。
    setTimeout(function () { if (window.sbPushInvite) window.sbPushInvite.first(function () { start(); }); else start(); }, 450);
  }
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a) return;
    var h = a.getAttribute('href') || '';
    if (h.indexOf('/web/workbench') === 0) remember('screener');
  }, true);
  // 頁面內容是片段替換，不會重新載入整頁；用 MutationObserver 在內容換了之後同步。
  function watchQuest() {
    var host = document.getElementById('app-page-content') || document.body;
    noteVisit(); syncQuest();
    if (window.MutationObserver) {
      var t = 0;
      new MutationObserver(function (list) {
        // 自己插入／更新小卡不算頁面換內容。
        if (list.every(function (m) { return (dock && (m.target === dock || dock.contains(m.target))) || Array.prototype.every.call(m.addedNodes, function (n) { return n === dock; }) && Array.prototype.every.call(m.removedNodes, function (n) { return n === dock; }); })) return;
        clearTimeout(t);
        t = setTimeout(function () { noteVisit(); syncQuest(); if (tour) schedulePlace(); }, 80);
      }).observe(host, { childList: true, subtree: true });
    }
  }

  /* ───── 加入主畫面：看過教學不算，要真的從主畫面打開過（或 Android 回報安裝完成） ───── */
  var INSTALL_API = '/web/api/app-install', OPENED_KEY = 'sb_app_opened_day_v1', installCheckedAt = 0;
  function loggedIn() { return !!(document.body && document.body.getAttribute('data-sb-user')); }
  function installConfirmed() {
    remember('app'); syncQuest();
    var guide = document.getElementById('ig');
    if (guide) guide.classList.add('is-installed');
  }
  function reportInstall(event) {
    return fetch(INSTALL_API, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ event: event }) })
      .then(function (r) { if (r.ok) installConfirmed(); return r.ok; }).catch(function () { return false; });
  }
  function checkInstall() {
    if (!loggedIn() || document.hidden) return;
    if (standalone()) {
      var today = new Date().toDateString();
      if (get(OPENED_KEY) !== today) reportInstall('opened').then(function (ok) { if (ok) set(OPENED_KEY, today); });
      return;
    }
    var guide = document.getElementById('ig');
    if (seen('app')) { if (guide) guide.classList.add('is-installed'); return; }
    if (!guide && (!flag(ON_KEY) || flag(HIDE_KEY))) return;
    if (Date.now() - installCheckedAt < 5000) return;
    installCheckedAt = Date.now();
    fetch(INSTALL_API, { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { if (d && d.installed) installConfirmed(); }).catch(function () {});
  }
  // 從主畫面 App 切回瀏覽器時再確認一次，任務會自己打勾。
  document.addEventListener('visibilitychange', checkInstall);
  window.addEventListener('appinstalled', function () { if (loggedIn()) reportInstall('installed'); });

  function boot() {
    if (pending() || urlAsks()) setFlag(ON_KEY);
    watchQuest();
    setTimeout(checkInstall, 1500);
    if (urlAsks()) { autoStarted = true; setTimeout(function () { start(); }, 450); }
    else if (pending()) autoStart();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
