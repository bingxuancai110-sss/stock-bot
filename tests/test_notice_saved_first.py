"""通知台先給上一份、背景更新；到價和支撐壓力一定讀最新的。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
import re
import threading
import time

from flask import Flask, make_response, request
import pytest

# review_pages 一匯入就要連 LINE，這裡只取通知台那一段來跑。
SOURCE = (Path(__file__).parents[1] / "review_pages.py").read_text(encoding="utf-8")
BLOCK = re.search(r"(?ms)^# 這兩類講的是現在的股價.*?(?=^# ── 本週)", SOURCE)[0]
app = Flask(__name__)

DAY = date(2026, 12, 28)
BROKEN = set()


@pytest.fixture
def desk():
    calls, later = [], []

    def read(job, uid, today, refresh=False):
        calls.append(job)
        if job in BROKEN:
            raise RuntimeError("x")
        return []

    BROKEN.clear()
    rp = dict(app=Flask("page"), web_login_required=lambda view: view, threading=threading, time=time, request=request,
              make_response=make_response, _NOTICE_READ_EXECUTOR=ThreadPoolExecutor(3), _read_notice_feed=read,
              _refresh_in_thread=later.append, taiwan_today=lambda: DAY, is_admin=lambda uid: True,
              _zone_alerts_of=lambda uid: calls.append("zones") or [],
              _price_alerts=type("Prices", (), {"waiting_of": staticmethod(lambda uid: calls.append("prices") or [])}),
              respond_page=lambda title, body, nav: body)
    exec(BLOCK, rp)

    def open_page(query=""):
        calls.clear()
        with app.test_request_context("/web/notifications?fragment=1" + query):
            response = app.make_response(rp["web_notifications"]("u"))
        return response.status_code, response.get_data(as_text=True), list(calls)
    return open_page, later, rp


LIVE = ["price", "prices", "zone", "zones"]


def test_second_visit_reads_only_price_categories_then_catches_up(desk):
    open_page, later, rp = desk
    status, html, calls = open_page()
    assert status == 200 and "data-notice-pending=" not in html and len(calls) > 10
    first = rp["_NOTICE_PAGES"]["u"]["at"]

    status, html, calls = open_page()
    assert f'data-notice-pending="{first!r}"' in html and "的內容，更新中" in html
    assert sorted(calls) == LIVE and len(later) == 1
    open_page()
    assert len(later) == 1      # 同一個人不會同時更新兩次

    assert open_page(f"&since={first!r}") == (204, "", [])      # 還沒好：不碰資料庫
    later.pop()()
    status, html, calls = open_page(f"&since={first!r}")
    assert status == 200 and "data-notice-pending=" not in html and sorted(calls) == LIVE and not later


def test_new_day_and_refresh_button_read_everything(desk):
    open_page, later, rp = desk
    open_page()
    assert "data-notice-pending=" not in open_page("&refresh=1")[1]
    rp["_NOTICE_PAGES"]["u"]["day"] = DAY - timedelta(days=1)
    status, html, calls = open_page()
    assert "data-notice-pending=" not in html and len(calls) > 10 and not later


def test_failed_background_read_keeps_the_old_items_and_says_so(desk):
    open_page, later, rp = desk
    open_page()
    rp["_NOTICE_PAGES"]["u"]["feeds"]["holding_events"] = old = [("2026-12-28", {"title": "t", "headline": "h"})]
    BROKEN.add("holding_events")
    rp["_refresh_notices"]("u", DAY, list(rp["_NOTICE_PAGES"]["u"]["feeds"]))
    later.pop()()
    saved = rp["_NOTICE_PAGES"]["u"]
    assert saved["feeds"]["holding_events"] is old and saved["unavailable"] == ["holding_events"]
    assert not rp["_NOTICE_PAGES_RUNNING"]
