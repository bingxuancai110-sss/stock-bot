"""持股頁當日走勢：只留當天盤中的點、抓不到就留白、暫存期間不重抓。"""
from datetime import datetime, timedelta, timezone

import pytest
import requests

import position_intraday as pi

TW = timezone(timedelta(hours=8))


def ts(day, hour, minute):
    return int(datetime(2026, 12, day, hour, minute, tzinfo=TW).timestamp())


@pytest.fixture(autouse=True)
def empty_cache():
    pi._lines.clear()
    pi._details.clear()


class Reply:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def spark(**closes):
    return {f"{code[1:]}.TW": {"timestamp": [ts(22, 9, 0), ts(22, 9, 5)], "close": close, "previousClose": 100}
            for code, close in closes.items()}


def test_points_keep_only_the_last_session_between_open_and_close():
    day, points = pi._points(
        [ts(21, 13, 0), ts(22, 8, 55), ts(22, 9, 0), ts(22, 9, 5), ts(22, 13, 30), ts(22, 14, 0)],
        [90, 91, 101.004, None, 103, 104])
    assert (day, points) == ("2026-12-22", [[0, 101.0], [270, 103.0]])


def test_missing_previous_close_or_prices_is_not_a_line():
    payload = spark(c1111=[101, 102], c2222=[None, None])
    payload["3333.TW"] = {"timestamp": [ts(22, 9, 0)], "close": [5], "previousClose": None}
    assert list(pi.parse_spark(payload)) == ["1111"]


def test_lines_are_batched_and_reused_until_they_expire(monkeypatch):
    asked = []

    def get(url, params, **_):
        asked.append(params["symbols"])
        return Reply(spark(c1111=[101, 102], c2222=[99, 98]))

    monkeypatch.setattr(pi.requests, "get", get)
    markets = {"1111": "上市", "2222": "上市", "3333": "上櫃"}
    first = pi.lines(["1111", "2222", "3333", "1111", "../x"], markets, 60)
    assert set(first) == {"1111", "2222"}
    assert asked == ["1111.TW,2222.TW,3333.TWO"]
    pi.lines(["1111", "2222"], markets, 60)
    assert len(asked) == 1
    pi.lines(["1111"], markets, 0)
    assert asked[-1] == "1111.TW"


def test_source_failure_returns_nothing(monkeypatch):
    def fail(*_, **__):
        raise requests.Timeout

    monkeypatch.setattr(pi.requests, "get", fail)
    assert pi.lines(["1111"], {}, 60) == {}
    assert pi.detail("1111", "上市", 60) is None
    assert pi.detail("bad code", "上市", 60) is None


def test_detail_reports_lots_and_tries_the_other_market(monkeypatch):
    chart = {"meta": {"previousClose": 100, "regularMarketDayHigh": 105, "regularMarketDayLow": 99,
                      "regularMarketVolume": 1234567},
             "timestamp": [ts(22, 9, 0), ts(22, 9, 2)], "indicators": {"quote": [{"close": [101, 102]}]}}

    def get(url, **_):
        return Reply({"chart": {"result": [chart] if url.endswith(".TWO") else None}})

    monkeypatch.setattr(pi.requests, "get", get)
    data = pi.detail("6488", None, 60)
    assert (data["high"], data["low"], data["lots"]) == (105, 99, 1235)
    assert data["p"] == [[0, 101.0], [2, 102.0]]
