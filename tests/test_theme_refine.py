from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "main.py").read_text(encoding="utf-8")
CSS = (ROOT / "static/theme-refine.css").read_text(encoding="utf-8")
TRIM = (ROOT / "static/trim-planner-theme.css").read_text(encoding="utf-8")
THEMES = ("mist", "night", "paper", "vivid", "glass", "neon", "pop")


def test_loaded_after_shared_styles_and_home_layer_declared_first():
    assert MAIN.index("/static/redesign.css?v=") < MAIN.index("/static/theme-refine.css?v=")
    assert MAIN.index("@layer sbhome;") < MAIN.index("@layer todaytop,sbstyle;")


def test_every_theme_defines_the_same_tokens():
    tokens = {}
    for theme in THEMES:
        block = re.search(r':root\[data-ui-theme="%s"\] \{(.*?)\n\}' % theme, CSS, re.S).group(1)
        tokens[theme] = set(re.findall(r"(--rf-[\w-]+):", block))
    assert tokens["mist"]
    assert all(tokens[theme] == tokens["mist"] for theme in THEMES)
    # 沒有寫預設值的變數，每套風格都一定要有
    used = set(re.findall(r"var\((--rf-[\w-]+)\)", CSS))
    assert used <= tokens["mist"]


def test_css_is_balanced():
    for text in (CSS, TRIM):
        assert text.count("{") == text.count("}")


def test_trim_planner_follows_theme():
    page = (ROOT / "trim_planner.html").read_text(encoding="utf-8")
    assert "/static/trim-planner-theme.css?v=" in page
    assert '<html lang="zh-Hant">' in page  # main.py 以這段字串插入風格
    assert 'data-ui-theme="{get_web_ui_theme(uid)}"' in MAIN
    assert all(f'html[data-ui-theme="{theme}"]' in TRIM for theme in THEMES)
