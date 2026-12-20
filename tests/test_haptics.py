"""觸覺回饋：iPhone 只有手指拨到原生開關才會震（實機測過），所以把透明開關蓋在按鈕上。"""
from pathlib import Path

from tests.main_function_loader import source

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "static" / "haptics.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "push-settings.css").read_text(encoding="utf-8")


def test_every_page_loads_the_haptics_script_once():
    src = source()
    assert src.count('<script src="/static/haptics.js?v=13" defer></script>') == 1
    assert "if (window.__stockbotHaptics) return;" in JS


def test_iphone_gets_a_near_transparent_native_switch_over_each_target():
    assert "sw.setAttribute('switch', '')" in JS
    assert "opacity:.02!important" in JS
    # 開關吃掉原本的點擊，再轉給底下的按鈕：功能只跑一次
    assert "event.stopPropagation();" in JS
    assert "setTimeout(function () { if (el.isConnected) el.click(); }, 0);" in JS
    # 原地換頁後新按鈕也要蓋上
    assert "new MutationObserver(rescan).observe(document.body, { childList: true, subtree: true });" in JS
    # 不再用程式去切看不見的開關（iPhone 上不會震）
    assert "label.click()" not in JS


def test_android_uses_vibrate_and_only_on_real_taps():
    assert "navigator.vibrate(current === 'lite' ? 16 : 12)" in JS
    assert "if (!event.isTrusted || !event.target.closest) return;" in JS


def test_notification_switches_become_native_switches_under_the_finger():
    assert "input.setAttribute('switch', '');" in JS
    assert ".push-card .push-switch-input.hx-native{" in CSS
    assert "pointer-events:auto" in CSS
    assert '/static/push-settings.css?v=8' in source()


def test_targets_exist_in_the_pages():
    src = source()
    for selector in (".app-bottom-nav a", "[data-push-enable]", "[data-p2-buy]", "[data-p2-sell]",
                     ".market-add-form button[type=\"submit\"]", "[data-haptic]"):
        assert f"'{selector}'" in JS, selector
    for marker in ('class="app-bottom-nav"', 'class="market-add-form"', "data-p2-buy=", "data-p2-sell",
                   'class="push-switch-input"', "data-push-enable"):
        assert marker in src, marker


def test_mode_is_off_lite_or_full_and_defaults_to_full():
    assert "var KEY = 'stockbot-haptics';" in JS
    assert "return MODES.indexOf(saved) >= 0 ? saved : 'full';" in JS
    assert "current === 'off' ? ALWAYS : (current === 'lite' ? LITE : FULL) + ',' + ALWAYS" in JS
    # 精簡只有會送出或改資料的按鈕；底部分頁只在完整模式
    lite = JS[JS.index("var LITE"):JS.index("var CURATED")]
    assert ".app-bottom-nav a" not in lite and "[data-p2-buy]" in lite


def test_switching_to_fewer_haptics_removes_the_covers():
    assert "if (!sw.parentNode || !sw.parentNode.matches(selector) || skipped(sw.parentNode) || tooBig(sw.parentNode)) uncover(sw);" in JS
    assert "if (current === 'off') { input.removeAttribute('switch');" in JS


def test_settings_card_lives_on_the_more_page():
    assert "document.getElementById('haptics-slot')" in JS and "slot.appendChild(card);" in JS
    assert source().count('<div id="haptics-slot"></div>') == 1
    assert "data-hx-mode" in JS and "var ALWAYS = '[data-hx-mode]';" in JS


def test_other_vibrations_follow_the_mode():
    src = source()
    assert "var hapticMode = window.StockBotHaptics ? window.StockBotHaptics.mode() : 'full';" in src
    pull = (ROOT / "static" / "pull-refresh.js").read_text(encoding="utf-8")
    assert "window.StockBotHaptics.mode() === 'off'" in pull


def test_full_mode_covers_every_button_but_not_charts_or_the_pull_indicator():
    for selector in ("'button:not([disabled])'", "'summary'", "'[role=\"button\"]'",
                     ":not([href^=\"http\"])", ":not([target=\"_blank\"])"):
        assert selector in JS
    assert "var SKIP = '.sb-ptr,.ui-chart-readout,[data-no-haptic],[data-haptic=\"none\"],[data-v2-trend],svg,' + CHARTS + ',' + LIST_LINKS;" in JS
    assert "|| skipped(el) || tooBig(el)) return;" in JS
    assert "!el.disabled && !skipped(el)" in JS


def test_ios_covers_buttons_lazily_as_they_come_near_the_screen():
    assert "new IntersectionObserver(" in JS
    assert "rootMargin: '300px 0px'" in JS
    assert "nearby.observe(el);" in JS


def test_cover_stays_transparent_even_under_page_opacity_rules():
    assert "sw.style.setProperty('opacity', '0.02', 'important');" in JS


def test_ios_leaves_big_cards_and_rows_uncovered_so_the_page_still_scrolls():
    # A finger that lands on a native switch drags the switch instead of scrolling the page.
    assert "var FULL = CURATED + ',' + BROAD;" in JS
    assert "function tooBig(el) { return !el.matches(CURATED) && !el.matches(ALWAYS) && !small(el); }" in JS
    assert "r.height <= 52 && r.width * r.height <= 12000" in JS


def test_cover_never_grows_past_its_button():
    # A static host makes the absolute cover fill the whole screen: no scrolling, vibrates everywhere.
    assert "el.style.setProperty('position', 'relative', 'important');" in JS
    assert "if (a.width > b.width + 4 || a.height > b.height + 4) uncover(sw);" in JS
    assert "if (el.__hxPositioned) { el.style.removeProperty('position'); el.__hxPositioned = false; }" in JS


def test_a_scroll_that_starts_on_a_cover_is_not_a_tap():
    assert "if (gesture && (gesture.moved || Date.now() - gesture.at > 600)) return;" in JS
    assert "touch.moved = true" in JS
    # Stock links in long feeds get no cover at all.
    assert ".notice-signal-list a" in JS and "+ LIST_LINKS;" in JS


def test_push_card_draws_from_memory_and_checks_in_parallel():
    js = (ROOT / "static" / "push-settings.js").read_text(encoding="utf-8")
    assert "var MEMO = 'stockbot-push-card';" in js and "render(memo.state);" in js
    assert "Promise.all([loadConfig(), currentSubscription()])" in js
    assert "navigator.serviceWorker.getRegistration('/web/')" in js
    assert "data-push-toggle" in js and 'data-push-toggle hidden' in source()
    assert "/static/push-settings.js?v=8" in source()


def test_leaderboard_trend_chart_toggles_are_plain_taps():
    # 排行榜走勢圖下方點使用者名稱就要切換線條，不能被透明開關變成長按。
    for selector in ("[data-rank-chart]", ".rank-chart-panel", ".leaderboard-chart-toggle"):
        assert selector in JS[JS.index("var CHARTS"):JS.index("var SKIP")]
    assert "+ CHARTS +" in JS
