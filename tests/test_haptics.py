"""觸覺回饋：iPhone 只有手指拨到原生開關才會震（實機測過），所以把透明開關蓋在按鈕上。"""
from pathlib import Path

from tests.main_function_loader import source

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "static" / "haptics.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "push-settings.css").read_text(encoding="utf-8")


def test_every_page_loads_the_haptics_script_once():
    src = source()
    assert src.count('<script src="/static/haptics.js?v=2" defer></script>') == 1
    assert "if (window.__stockbotHaptics) return;" in JS


def test_iphone_gets_a_near_transparent_native_switch_over_each_target():
    assert "sw.setAttribute('switch', '')" in JS
    assert "opacity:.02!important" in JS
    # 開關吃掉原本的點擊，再轉給底下的按鈕：功能只跑一次
    assert "event.stopPropagation();" in JS
    assert "setTimeout(function () { el.click(); }, 0);" in JS
    # 原地換頁後新按鈕也要蓋上
    assert "new MutationObserver(rescan).observe(document.body, {childList: true, subtree: true});" in JS
    # 不再用程式去切看不見的開關（iPhone 上不會震）
    assert "label.click()" not in JS


def test_android_uses_vibrate_and_only_on_real_taps():
    assert "navigator.vibrate(12)" in JS
    assert "if (!event.isTrusted || !event.target.closest) return;" in JS


def test_notification_switches_become_native_switches_under_the_finger():
    assert "input.setAttribute('switch', '');" in JS
    assert ".push-card .push-switch-input.hx-native{" in CSS
    assert "pointer-events:auto" in CSS
    assert '/static/push-settings.css?v=5' in source()


def test_targets_exist_in_the_pages():
    src = source()
    for selector in (".app-bottom-nav a", "[data-push-enable]", "[data-p2-buy]", "[data-p2-sell]",
                     ".market-add-form button[type=\"submit\"]", "[data-haptic]"):
        assert f"'{selector}'" in JS, selector
    for marker in ('class="app-bottom-nav"', 'class="market-add-form"', "data-p2-buy=", "data-p2-sell",
                   'class="push-switch-input"', "data-push-enable"):
        assert marker in src, marker
