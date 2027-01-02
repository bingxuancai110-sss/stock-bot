"""操作手感：確認面板、返回先關面板、長按選單、左右滑、個股搜尋建議、拖曳震動。"""
import re
from pathlib import Path

from tests.main_function_loader import functions_tree, source

ROOT = Path(__file__).resolve().parents[1]
FEEL = (ROOT / "static" / "touch-feel.js").read_text(encoding="utf-8")
HAPTICS = (ROOT / "static" / "haptics.js").read_text(encoding="utf-8")


def test_every_page_loads_it_and_back_asks_it_first():
    shell = (ROOT / "page_shell.py").read_text(encoding="utf-8")
    assert "/static/touch-feel.js?v=" in shell and "/static/touch-feel.css?v=" in shell
    back = shell[shell.index("window.addEventListener('popstate'"):]
    assert back.index("StockBotSheetBack(event)) return;") < back.index("restorePageFromNotices")


def test_user_pages_do_not_open_the_system_dialog_directly():
    for name in ("positions_page.py", "position_ledger.py", "leaderboard_page.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "return confirm(" not in text, name
        # 程式沒載到時還是要問一次，不能直接刪掉
        assert text.count("data-confirm=") == text.count("!!window.StockBotConfirm||confirm("), name


def test_sell_form_uses_number_keyboard_and_quick_fill():
    text = source()
    form = text[text.index("def sell_all_form"):text.index("def lots_html")]
    assert all("inputmode=" in line for line in re.findall(r'<input type="number"[^>]*>', form))
    assert 'data-sell-slide="{total}"' in form and "data-sell-fill" not in form


def test_suggest_puts_the_most_likely_stock_first():
    space = {"re": re, "short_company_name": lambda name: name,
             "get_name_map": lambda: {"1101": "台泥", "2330": "台積電", "6770": "力積電", "03000123": "台積權證", "TOTAL": "台"},
             "_latest_close_rows": lambda: {"2330": {"name": "台積電", "value": 9e9}, "1101": {"name": "台泥", "value": 1e8}}}
    exec(compile(functions_tree({"_suggest_stocks"}), "suggest", "exec"), space)

    def codes(word):
        return [row["c"] for row in space["_suggest_stocks"](word)]
    assert codes("台") == ["2330", "1101"]
    assert codes("積電") == ["2330", "6770"]
    assert codes("23") == ["2330"]
    assert codes("  ") == [] and codes("%%") == []


def test_drag_ticks_only_in_full_mode_and_leave_taps_alone():
    assert "if (mode() !== 'full') return;" in HAPTICS
    assert "if (!isIOS || mode() !== 'full') return null;" in HAPTICS
    assert "if (dragging.wanted && !dragging.wide)" in HAPTICS


def test_back_never_adds_history_without_a_finger():
    handler = FEEL[FEEL.index("window.StockBotSheetBack"):FEEL.index("3. 長按股票列 ----")]
    assert "hold()" not in handler and "regain()" in handler


def test_scrolling_is_never_held_back():
    css = (ROOT / "static" / "touch-feel.css").read_text(encoding="utf-8")
    assert "touch-action:pan-y" in css
    assert "passive: false" not in FEEL
    # 手指一滑就放掉震動用的開關，底部選單除外
    assert "!sw.disabled && (inNav ? down > 3 && down > side" in HAPTICS and "sw.disabled = false" in HAPTICS


def test_sliders_tick_and_do_not_switch_tabs():
    assert "StockBotSlide" in (ROOT / "static" / "risk-check.js").read_text(encoding="utf-8")
    assert "[data-sell-slide],.im-history-slider input" in FEEL
    assert "data-no-swipe" in FEEL and "composedPath().some" in FEEL


def test_every_tabbed_page_can_be_swiped():
    for area in ("#portfolio-v2", ".sk-wrap", "#stockbot-workbench", "#leaderboard-page", "#industry-map", ".etf-subnav-on"):
        assert f"area: '{area}" in FEEL, area


def test_disclosure_animation_keeps_sticky_titles_in_place():
    """展開動畫用 clip：hidden 會變成捲動區，個股頁固定的標題會先往下掉再跳回來。"""
    from pathlib import Path
    script = (Path(__file__).resolve().parents[1] / "static" / "ui-feedback.js").read_text(encoding="utf-8")
    body = script[script.index("function animateSize("):script.index("function toggleDetails(")]
    assert "style.overflow='visible clip'" in body
