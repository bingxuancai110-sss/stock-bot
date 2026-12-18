"""觸覺回饋腳本：每頁都載入，只對重要按鈕、只在使用者真的點擊時觸發。"""
from pathlib import Path

from tests.main_function_loader import source

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "static" / "haptics.js").read_text(encoding="utf-8")


def test_every_page_loads_the_haptics_script_once():
    src = source()
    assert src.count('<script src="/static/haptics.js?v=1" defer></script>') == 1
    assert "if (window.__stockbotHaptics) return;" in JS


def test_uses_ios_switch_and_android_vibrate():
    assert "input.setAttribute('switch', '')" in JS
    assert "navigator.vibrate(12)" in JS


def test_only_trusted_taps_on_listed_controls_trigger_it():
    assert "if (busy || !event.isTrusted) return;" in JS
    for selector in (".app-bottom-nav a", ".push-switch-input", "[data-push-enable]",
                     ".market-add-form button[type=\"submit\"]", "[data-p2-buy]", "[data-p2-sell]",
                     "form[action^=\"/web/positions\"] button[type=\"submit\"]", "[data-haptic]"):
        assert f"'{selector}'" in JS, selector


def test_targets_exist_in_the_pages():
    src = source()
    for marker in ('class="app-bottom-nav"', 'class="market-add-form"', "data-p2-buy=", "data-p2-sell",
                   'class="push-switch-input"', "data-push-enable"):
        assert marker in src, marker
