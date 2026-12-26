from pathlib import Path
import re
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
MAIN = main_source()
JS = (ROOT / "static" / "motion-polish.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "motion-polish.css").read_text(encoding="utf-8")


def test_motion_polish_is_loaded_after_pull_refresh():
    pull = MAIN.index('<script defer src="/static/pull-refresh.js?v=4"></script>')
    css = MAIN.index('<link rel="stylesheet" href="/static/motion-polish.css?v=4">')
    js = MAIN.index('<script defer src="/static/motion-polish.js?v=2"></script>')
    assert pull < css < js


def test_motion_is_skipped_for_reduced_motion_and_hidden_pages():
    assert "prefers-reduced-motion: reduce" in JS
    assert "document.hidden" in JS
    assert re.search(r"function still\(\)[^}]*reduced\.matches", JS)
    assert "@media (prefers-reduced-motion:reduce)" in CSS


def test_donut_draws_once_when_it_scrolls_into_view():
    assert "IntersectionObserver" in JS
    assert '.position-allocation[data-allocation-ready="true"]' in JS
    assert "revealed.has(box)" in JS and "revealed.add(box)" in JS
    # Uses fill: backwards on existing arcs, so nothing stays hidden if the script stops.
    assert "fill: 'backwards'" in JS
    assert "setAttribute(" not in JS


def test_bell_rings_only_when_the_unread_count_goes_up():
    assert "if (count > before && !still()) ringBell(dot);" in JS
    assert "sessionStorage" in JS
    assert ".app-notice-link svg{transform-origin:50% 12%}" in CSS


def test_live_dot_pulses_only_during_market_hours():
    assert "/^盤中/.test(" in JS
    assert "is-pending" in JS
    assert "#hv2 .home-market-details.is-live .home-market-status::before{animation:sb-live-ring" in CSS


def test_pull_refresh_buzzes_on_android_only_where_allowed():
    js = (ROOT / "static" / "pull-refresh.js").read_text(encoding="utf-8")
    assert "typeof navigator.vibrate !== 'function'" in js
    assert "{ buzz(12); refresh(); }" in js
    assert "buzz(failed ? 30 : [8, 60, 8]);" in js
