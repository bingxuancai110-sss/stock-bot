"""Pull to refresh for the home-screen app (static/pull-refresh.js)."""
import re
from pathlib import Path

from main_function_loader import source as app_source

ROOT = Path(__file__).resolve().parents[1]


def source(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_app_shell_loads_pull_refresh_after_the_skeleton():
    main = app_source()
    skeleton = main.index('<script defer src="/static/page-skeleton.js?v=')
    assert main.index('<link rel="stylesheet" href="/static/pull-refresh.css?v=') > skeleton
    assert main.index('<script defer src="/static/pull-refresh.js?v=') > skeleton


def test_router_exposes_an_in_place_refresh_that_skips_the_preloaded_copy():
    main = app_source()
    body = re.search(r"window\.StockBotRefreshPage = function\(\) \{\{(.*?)\n  \}\};", main, re.S)[1]
    assert "preloadedPages.delete(key)" in body and "preloadAttempted.delete(key)" in body
    assert "switchAppPage(location.href, false)" in body  # no extra history entry
    assert "window.location.reload()" in body             # pages outside the in-app router


def test_route_complete_reports_whether_the_page_loaded():
    js = source("static/ui-feedback.js")
    assert "new CustomEvent('stockbot:routecomplete',{detail:{ok:ok}})" in js


def test_gesture_never_blocks_scrolling_and_only_runs_in_the_home_screen_app():
    js = source("static/pull-refresh.js")
    for event in ("touchstart", "touchmove", "touchend", "touchcancel"):
        assert f"addEventListener('{event}'" in js
    assert js.count("{ passive: true }") == 4
    assert "preventDefault" not in js
    assert "display-mode: standalone" in js and "navigator.standalone" in js
    # Text fields, open sheets and inner scroll areas keep their own gestures.
    assert "input, textarea, select" in js and "dialog[open]" in js and "el.scrollTop > 0" in js
    # A refresh that never reports back must not leave the spinner running.
    assert re.search(r"setTimeout\(function \(\) \{ finish\(undefined\); \}, 20000\)", js)


def test_indicator_follows_the_theme_and_respects_reduced_motion():
    css = source("static/pull-refresh.css")
    assert "var(--st-surface" in css and "var(--st-accent" in css
    reduced = css[css.index("@media (prefers-reduced-motion:reduce)"):]
    assert "animation:none" in reduced
