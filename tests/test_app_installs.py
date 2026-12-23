"""加入主畫面：只有從主畫面打開過或 Android 安裝完成才算，看過教學不算。"""
import pathlib
import re

import pytest

import app_installs

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _Cursor:
    def __init__(self, log):
        self.log = log

    def execute(self, sql, params=()):
        self.log.append((sql, params))

    def close(self):
        pass


class _Conn:
    def __init__(self):
        self.log = []
        self.commits = 0

    def cursor(self):
        return _Cursor(self.log)

    def commit(self):
        self.commits += 1


@pytest.mark.parametrize("ua,expected", [
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", "ios"),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8)", "android"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "other"),
    (None, "other"),
])
def test_platform_of(ua, expected):
    assert app_installs.platform_of(ua) == expected


@pytest.mark.parametrize("event,opened", [("opened", True), ("installed", False)])
def test_record_only_marks_open_time_when_opened(event, opened):
    conn = _Conn()
    app_installs.record(conn, "u1", event, "ios")
    assert conn.log[0][1] == ("u1", "ios", opened)
    assert conn.commits == 1


def test_record_rejects_other_events():
    conn = _Conn()
    with pytest.raises(ValueError):
        app_installs.record(conn, "u1", "visited", "ios")
    assert conn.log == []


def test_visiting_the_guide_does_not_complete_the_task():
    source = (ROOT / "static/onboarding-tour.js").read_text(encoding="utf-8")
    assert "remember('install')" not in source
    assert re.search(r"install: standalone\(\) \|\| seen\('app'\)", source)
