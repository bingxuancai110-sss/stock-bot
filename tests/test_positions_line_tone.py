"""持股當日走勢線：漲紅跌綠，不能用漸層描邊（iPhone Safari 會整條變綠）。"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"


def test_line_uses_solid_tone_not_gradient_stroke():
    js = (STATIC / "positions-intraday.js").read_text(encoding="utf-8")
    assert not re.search(r"stroke:\s*(paint|fill|\"url)", js)
    css = (STATIC / "redesign.css").read_text(encoding="utf-8")
    assert ":is([data-p4-line],[data-p4-big]) polyline { stroke:var(--p4) !important; }" in css


def test_compact_header_does_not_shrink():
    css = (STATIC / "app-experience.css").read_text(encoding="utf-8")
    rule = re.search(r"app-chrome-compact[^{}]*>\.app-header:not\([^{]*\{([^}]*)\}", css).group(1)
    assert "scale(" not in rule
