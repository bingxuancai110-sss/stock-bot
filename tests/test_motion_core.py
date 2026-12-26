"""開關、切換這類短動畫全站只用四種長度、三種曲線。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LENGTHS = {120, 200, 280, 420}
CURVES = {".22,.8,.26,1", ".45,.05,.3,1", ".2,1.2,.35,1"}
# 介紹頁、新手導覽是一段一段的演出，不算開關。
SKIP = ("welcome", "onboarding", "install-guide")


def styles():
    for path in sorted(ROOT.glob("static/*.css")) + sorted(ROOT.glob("*.py")):
        if not any(word in path.name for word in SKIP):
            yield path.name, path.read_text(encoding="utf-8")


def test_short_motion_uses_shared_lengths_and_curves():
    wrong = []
    for name, text in styles():
        for value in re.findall(r"(?<![\w-])(?:transition|animation)\s*:\s*([^;}\n]{3,500})", text):
            for part in re.split(r",(?![^(]*\))", value):
                found = re.search(r"(?<![\w.#-])(\d*\.?\d+)(ms|s)\b", part)
                if "infinite" in part or not found:
                    continue
                length = round(float(found[1]) * (1 if found[2] == "ms" else 1000))
                curve = re.search(r"cubic-bezier\(([^)]*)\)", part)
                if (100 <= length <= 600 and length not in LENGTHS) or (curve and curve[1].replace(" ", "") not in CURVES):
                    wrong.append((name, part.strip()[:90]))
    assert not wrong, wrong


def test_sheets_close_through_shared_motion():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert main.index("/static/motion-core.js?v=") < main.index("/static/ui-feedback.js?v=")
    for name in ("positions-intraday.js", "portfolio-v2.js", "leaderboard.js", "trade-completion.js"):
        assert "StockBotMotion" in (ROOT / "static" / name).read_text(encoding="utf-8"), name


def test_home_watch_ships_with_page():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert 'data-home-watch="{html.escape(json.dumps(' in main


def test_travel_motion_is_wired():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    travel = (ROOT / "static" / "motion-travel.js").read_text(encoding="utf-8")
    skeleton = (ROOT / "static" / "page-skeleton.js").read_text(encoding="utf-8")
    assert "/static/motion-travel.js?v=" in main
    assert "stockbot:skeleton" in travel and "stockbot:skeleton" in skeleton and "sbk-name" in skeleton
    # 隱私遮罩和今日損益更新時，不能把翻滾中的數字蓋掉。
    assert "node.querySelector('.sb-odo')" in main
    assert "money.getAttribute('aria-label')!==shown" in main


def test_blocks_that_change_height_in_place_are_animated():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    settle = (ROOT / "static" / "motion-settle.js").read_text(encoding="utf-8")
    assert "/static/motion-settle.js?v=" in main
    assert "prefers-reduced-motion: reduce" in settle
    # 分頁切換由 motion-travel.js 負責，兩邊不能同時動。
    assert '[role="tablist"]' in settle
    assert {int(ms) for ms in re.findall(r"\? (\d+) : (\d+), easing", settle)[0]} <= LENGTHS


def test_visible_motion_is_wired_and_can_be_turned_off():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    depth = (ROOT / "static" / "motion-depth.js").read_text(encoding="utf-8")
    theme = (ROOT / "static" / "settings-theme.js").read_text(encoding="utf-8")
    assert "/static/motion-depth.js?v=" in main and "StockBotDepth.scrub(" in main
    assert "prefers-reduced-motion: reduce" in depth
    assert "startViewTransition" in theme and "prefers-reduced-motion: reduce" in theme


def test_page_stage_motion_is_wired():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    stage = (ROOT / "static" / "motion-stage.js").read_text(encoding="utf-8")
    assert "/static/motion-stage.js?v=" in main and "prefers-reduced-motion: reduce" in stage
    assert "StockBotStage?.candles(" in (ROOT / "static" / "workbench-kline.js").read_text(encoding="utf-8")
    assert "depth.scrub(" in (ROOT / "static" / "positions-intraday.js").read_text(encoding="utf-8")


def test_hand_motion_is_wired():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    hand = (ROOT / "static" / "motion-hand.js").read_text(encoding="utf-8")
    assert "/static/motion-hand.js?v=" in main and "prefers-reduced-motion: reduce" in hand
    # 頁面下拉要用 top：transform 會讓頁內固定位置的按鈕跟著跑掉。
    pull = hand[hand.index("function pull("):hand.index("function refreshed(")]
    assert "root.style.top" in pull and "transform:" not in pull
    assert "StockBotHand.pull(" in (ROOT / "static" / "pull-refresh.js").read_text(encoding="utf-8")
    assert "StockBotHand.celebrate(" in (ROOT / "static" / "trade-completion.js").read_text(encoding="utf-8")
    core = (ROOT / "static" / "motion-core.js").read_text(encoding="utf-8")
    depth = (ROOT / "static" / "motion-depth.js").read_text(encoding="utf-8")
    assert "stockbot:sheetdrag" in core and "stockbot:sheetdrag" in depth


def test_sheet_follows_the_finger_from_anywhere():
    """半螢幕面板：內容在最上面時抓哪裡都能往下收；填資料的表單只有上緣能拖。"""
    core = (ROOT / "static" / "motion-core.js").read_text(encoding="utf-8")
    assert "box.addEventListener('touchmove'" in core and "{ passive: false }" in core
    assert "busyUnder(e, box)" in core and "requestAnimationFrame(paint)" in core
    assert "'.p2-trade-sheet-head'),true)" in (ROOT / "static" / "portfolio-v2.js").read_text(encoding="utf-8")


def test_list_motion_is_wired():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    lists = (ROOT / "static" / "motion-lists.js").read_text(encoding="utf-8")
    stage = (ROOT / "static" / "motion-stage.js").read_text(encoding="utf-8")
    assert main.index("/static/motion-stage.js?v=") < main.index("/static/motion-lists.js?v=")
    assert "prefers-reduced-motion: reduce" in lists
    # 進場時機由 motion-stage.js 判斷，數字也用同一支去跑。
    for name in ("count", "onScreen", "add", "again"):
        assert f"{name}: {name}" in stage and f"stage.{name}(" in lists or f"stage.{name})" in lists, name
    # 換檔數時長條自己變形，不能再疊一層舊的 CSS 進場。
    bars = (ROOT / "swing_list.py").read_text(encoding="utf-8")
    assert "sw-grow" not in bars[bars.index(".sw-bars i:after"):bars.index(".sw-bars i.me:after")]


def test_stock_sections_motion_is_wired():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    stock = (ROOT / "static" / "motion-stock.js").read_text(encoding="utf-8")
    stage = (ROOT / "static" / "motion-stage.js").read_text(encoding="utf-8")
    assert main.index("/static/motion-stage.js?v=") < main.index("/static/motion-stock.js?v=")
    # 重複點開時舊的觀察要先取消，不然同一塊會播兩次。
    assert "stage.unobserve(node); act[1](node);" in stage
    # 選擇器要跟版型用的名字一致，改名時這裡會先提醒。
    pages = "".join((ROOT / name).read_text(encoding="utf-8") for name in ("wb_value.py", "stock_page.py", "cost_basis.py", "stock_compare.py", "wb_flow.py"))
    for name in ("wbv-svg", "wbv-facts", "wbv-margins", "wbv-band", "wbf-road", "wbv-rows", "cb-chart", "cb-plan", "cb-split", "cb-zones", "wbk-checks", "vs-table", "sp-news"):
        assert f".{name}" in stock and name in pages, name


def test_etf_motion_is_wired():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    etf = (ROOT / "static" / "motion-etf.js").read_text(encoding="utf-8")
    stage = (ROOT / "static" / "motion-stage.js").read_text(encoding="utf-8")
    assert main.index("/static/motion-stage.js?v=") < main.index("/static/motion-etf.js?v=")
    # ETF 標題下的檔數會讀雷達卡的數字：跑到一半要留終點，而且雷達卡由 page-anim.js 跑，不能兩支一起。
    assert "node.dataset.animFinal = final" in stage and "dataset.animFinal" in (ROOT / "static" / "active-etf-nav.js").read_text(encoding="utf-8")
    assert "etf-radar-breadth" not in etf and "etf-radar-total" not in etf


def test_counting_numbers_never_replaces_nodes():
    # textContent = 每一格都會讓整頁樣式重算，排行榜在手機上就會卡 (2026-12-26 用戶回報)。
    for name in ("motion-stage.js", "page-anim.js"):
        text = (ROOT / "static" / name).read_text(encoding="utf-8")
        assert "only.data = text" in text, name
        assert "textContent = mine.shown" not in text and "textContent = p < 1" not in text and "textContent = String(Math.round" not in text, name


def test_auth_expired_is_matched_exactly():
    # 交易紀錄頁的程式碼提到這串字，用「有沒有出現」判斷會誤以為登入過期而整頁重載。
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "includes('AUTH_EXPIRED')" not in main and "indexOf('AUTH_EXPIRED')" not in main
    assert "window.stockBotSwitchPage(href, false)" in main and "appRouteKeys['/web/review']" in main
