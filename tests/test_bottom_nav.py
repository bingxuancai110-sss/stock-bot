"""底部浮動膠囊：五格都有實心圖示、能按住滑動、每種風格都有自己的顏色。"""
import re
from pathlib import Path
from main_function_loader import source as main_source

STATIC = Path(__file__).resolve().parent.parent / "static"


def test_every_tab_has_a_solid_icon():
    main = main_source()
    fills = main[main.index("nav_fills = {"):main.index("primary_nav_keys = {")]
    assert set(re.findall(r'^\s+"(\w+)": "M', fills, re.M)) == {"portfolio", "positions", "active_etf", "screener", "more"}
    assert main.count("solid=True)") == 2


def test_capsule_slides_and_respects_reduced_motion():
    script = (STATIC / "app-experience.js").read_text(encoding="utf-8")
    for event in ("pointerdown", "pointermove", "pointerup", "pointercancel"):
        assert f"addEventListener('{event}'" in script
    assert "&&!motion.matches){" in script
    css = (STATIC / "redesign.css").read_text(encoding="utf-8")
    # 橫著滑是移動底塊 (guardNav 擋住頁面)，往上下滑照常捲頁面
    assert "guardNav" in script and "touch-action:pan-y" in css[css.index("2. 底欄"):css.index("主動ETF 子分頁膠囊在頁首下方")]


def test_styles_colour_the_capsule_through_variables():
    css = (STATIC / "theme-styles.css").read_text(encoding="utf-8")
    assert ".app-bottom-nav" not in css.replace(":is(#app-page-content,.app-header,.app-bottom-nav)", "")
    for theme in ("night", "paper", "vivid", "glass", "neon", "pop"):
        assert re.search(rf':root\[data-ui-theme="{theme}"\] {{ --nav-', css), theme
