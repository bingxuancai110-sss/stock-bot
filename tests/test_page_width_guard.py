"""手機捏合縮放後頁面不能變小：超寬內容要在外框裁掉，不能只靠 body 的 overflow-x。"""
import pathlib
import re
from main_function_loader import source as main_source

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_welcome_pages_clip_on_html_and_body():
    css = (ROOT / "static/welcome.css").read_text(encoding="utf-8")
    assert "html,body.wl{overflow-x:clip}" in css


def test_app_shell_clips_wide_content():
    source = main_source()
    assert re.search(r"^\s*#stockbot-shell\{overflow-x:clip\}", source, re.M)
