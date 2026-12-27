"""證交所偶爾回一次壞掉的內容，不能因此退回前一個交易日用一整天。"""
from datetime import datetime

import pytest
import requests

from tests.main_function_loader import functions_tree
from tests.test_t86_saved_first import load

GOOD = {"stat": "OK", "fields": ["證券代號", "證券名稱", "投信買賣超股數"], "data": [["2330", "台積電", "5,000"]]}


class Reply:
    def __init__(self, body):
        self.body = body

    def json(self):
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


def fetcher(monkeypatch, *replies):
    queue, waits, cache = list(replies), [], {}

    def get(*args, **kwargs):
        item = queue.pop(0)
        if isinstance(item, requests.exceptions.RequestException):
            raise item
        return Reply(item)
    monkeypatch.setattr(requests, "get", get)

    class Clock:
        sleep = staticmethod(waits.append)
    scope = {"requests": requests, "time": Clock, "_t86_cache": cache, "T86_RETRY_SECONDS": (2, 5),
             "_is_warrant_code": lambda code: False, "shares_to_lots": lambda n: int(n / 1000)}
    exec(compile(functions_tree({"_request_t86", "_fetch_t86_for_date"}), "<t86>", "exec"), scope)
    return scope["_fetch_t86_for_date"], waits, cache, queue


@pytest.mark.parametrize("bad", [ValueError("Expecting value"), requests.exceptions.ConnectionError("reset")])
def test_one_bad_reply_is_retried(monkeypatch, bad):
    fetch, waits, cache, _ = fetcher(monkeypatch, bad, GOOD)
    assert fetch("20261224")["2330"]["trust_net_lots"] == 5
    assert waits == [2] and not cache.get("failed_date")


def test_gives_up_after_three_bad_replies_and_remembers_the_day(monkeypatch):
    fetch, waits, cache, queue = fetcher(monkeypatch, *[ValueError("bad")] * 3)
    assert fetch("20261224") is None
    assert waits == [2, 5] and cache["failed_date"] == "20261224" and not queue


def test_timeout_and_no_data_are_not_retried(monkeypatch):
    fetch, waits, cache, queue = fetcher(monkeypatch, requests.exceptions.ConnectTimeout("slow"), GOOD)
    assert fetch("20261224") is None and waits == [] and len(queue) == 1
    fetch, waits, cache, _ = fetcher(monkeypatch, {"stat": "很抱歉，沒有符合條件的資料!"})
    assert fetch("20261226") is None and waits == [] and not cache.get("failed_date")


def test_missed_day_is_tried_again_before_three_pm():
    scope, calls, threads = load(datetime(2026, 12, 24, 9, 0), saved=({"2330": {"name": "舊"}}, "20261222"))
    cache, new = scope["_t86_cache"], {"2330": {"name": "新"}}
    state = {"ok": False}

    def fetch(day):
        calls.append(day)
        if day == "20261223":
            if state["ok"]:
                return new
            cache["failed_date"] = day
        return {"2330": {"name": "舊"}} if day == "20261222" else None
    scope["_fetch_t86_for_date"] = fetch
    scope["fetch_institutional_data"]()
    assert cache["data_date"] == "20261222"
    count = len(calls)
    scope["fetch_institutional_data"]()
    assert len(calls) == count                     # 15 分鐘內不重複打證交所
    cache["last_attempt"] -= 901
    state["ok"] = True
    scope["fetch_institutional_data"](wait=False)
    assert len(threads) == 1
    threads[0]()
    assert cache["data_date"] == "20261223" and cache["data"] == new and cache["failed_date"] is None
