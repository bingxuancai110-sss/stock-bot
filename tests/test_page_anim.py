from pathlib import Path
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
MAIN = main_source()
JS = (ROOT / "static" / "page-anim.js").read_text(encoding="utf-8")
NAV = (ROOT / "static" / "active-etf-nav.js").read_text(encoding="utf-8")


def test_page_anim_is_loaded_with_current_version():
    assert '<script defer src="/static/page-anim.js?v=10"></script>' in MAIN
    assert '/static/active-etf-nav.js?v=12' in MAIN


def test_page_anim_respects_reduced_motion_and_does_not_replay_right_away():
    assert "prefers-reduced-motion: reduce" in JS
    assert "document.hidden" in JS
    assert "AGAIN = 180000" in JS and "due(" in JS
    # 從別頁切回來一定重播，不受 3 分鐘限制。
    assert "arrived = at !== location.pathname" in JS and "!force && !arrived && last" in JS
    assert "fill: \"backwards\"" in JS or 'fill: "backwards"' in JS


def test_page_anim_never_changes_numbers_it_displays():
    # 翻滾只在 aria-hidden 的覆蓋層裡跑，結束一定還原成原本文字。
    assert 'setAttribute("aria-hidden", "true")' in JS
    assert "el.dataset.homeOriginal || final" in JS
    # ETF 累加用 data-anim-final 讓摘要條讀到最終值。
    assert "animFinal" in JS and "animFinal" in NAV


def test_etf_dateline_shows_counts_and_restores():
    assert "setDateline" in NAV
    assert "motion.matches" in NAV
