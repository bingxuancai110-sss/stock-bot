"""持股頁的確認視窗監聽掛在 document 上，換頁後還在，不能攔到別頁的表單 (排行榜「加入」按了沒反應)。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_position_confirm_only_takes_position_forms():
    src = (ROOT / "positions_page.py").read_text(encoding="utf-8")
    selector = re.search(r"if\(!form \|\| !form\.matches\('([^']+)'\)\) return;", src).group(1)
    assert "form.add[action=\"/web/positions\"]" in selector
    assert not re.search(r"form\.add(?!\[)", selector)
    leaderboard = (ROOT / "leaderboard_page.py").read_text(encoding="utf-8")
    assert 'action="/web/positions"' not in leaderboard
