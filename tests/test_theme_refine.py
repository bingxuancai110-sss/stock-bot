from pathlib import Path
import re
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
MAIN = main_source()
CSS = (ROOT / "static/theme-refine.css").read_text(encoding="utf-8")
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
    for text in (CSS,):
        assert text.count("{") == text.count("}")
