from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "main.py").read_text(encoding="utf-8")
JS = (ROOT / "static" / "page-anim.js").read_text(encoding="utf-8")
NAV = (ROOT / "static" / "active-etf-nav.js").read_text(encoding="utf-8")


def test_page_anim_is_loaded_with_current_version():
    assert '<script defer src="/static/page-anim.js?v=1"></script>' in MAIN
    assert '/static/active-etf-nav.js?v=11' in MAIN


def test_page_anim_respects_reduced_motion_and_plays_once_a_day():
    assert "prefers-reduced-motion: reduce" in JS
    assert "document.hidden" in JS
    assert "localStorage" in JS and "firstToday(" in JS
    assert "fill: \"backwards\"" in JS or 'fill: "backwards"' in JS


def test_page_anim_never_changes_numbers_it_displays():
    # 翻滾只在 aria-hidden 的覆蓋層裡跑，結束一定還原成原本文字。
    assert 'setAttribute("aria-hidden", "true")' in JS
    assert "el.dataset.homeOriginal || final" in JS
    # ETF 累加用 data-anim-final 讓摘要條讀到最終值。
    assert "animFinal" in JS and "animFinal" in NAV


def test_etf_summary_flies_in_once_when_it_appears():
    assert "if (on && !was) flyIn(overview, mini);" in NAV
    assert "motion.matches" in NAV
