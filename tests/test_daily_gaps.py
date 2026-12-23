from datetime import date, datetime, timedelta, timezone

import pytest

import daily_gaps

TZ = timezone(timedelta(hours=8))
TODAY = date(2026, 12, 23)


def at(day, hour=9, minute=0):
    return int(datetime(2026, 12, day, hour, minute, tzinfo=TZ).timestamp())


class Reply:
    def json(self):
        return {"chart": {"result": [{
            "timestamp": [at(21), at(21, 13, 25), at(22), at(22, 13, 25)],
            "indicators": {"quote": [{"open": [21.09, 21.2, 20.96, None], "high": [21.23, 21.2, 21.17, None],
                                      "low": [20.77, 21.1, 19.98, None], "close": [21, 21.15, 20.06, None],
                                      "volume": [100, 50, 70, None]}]}}]}}


@pytest.fixture(autouse=True)
def clean():
    daily_gaps._FOUND.update(day=None, bars={})


def test_fills_recent_blank_days_once():
    calls = []
    get = lambda url, **kwargs: calls.append(url) or Reply()
    args = ("00981A", "00981A.TW", [at(18), at(21), at(22), at(23)], [20.75, None, None, 18.9], TODAY, get)
    assert daily_gaps.fill(*args) == {date(2026, 12, 21): (21.15, 21.23, 20.77, 150, 21.09),
                                      date(2026, 12, 22): (20.06, 21.17, 19.98, 70, 20.96)}
    daily_gaps.fill(*args)
    assert len(calls) == 1


def test_no_request_without_etf_blanks():
    def get(*args, **kwargs):
        raise AssertionError("不該連網")
    days = [at(1), at(22), at(23)]
    assert daily_gaps.fill("00981A", "00981A.TW", days, [None, 20.05, None], TODAY, get) == {}  # 太舊、今天
    assert daily_gaps.fill("8080", "8080.TWO", days, [1, None, 1], TODAY, get) == {}  # 沒有成交的股票


def test_failed_request_keeps_the_page_working():
    def get(*args, **kwargs):
        raise OSError
    assert daily_gaps.fill("0050", "0050.TW", [at(22)], [None], TODAY, get) == {}


def test_last_session_uses_reported_price_after_midnight():
    quote = {"close": [2145, None], "high": [2180, 2135], "low": [2135, 2060], "open": [2165, 2125], "volume": [1, 25710345]}
    meta = {"regularMarketPrice": 2065, "regularMarketTime": at(23, 13, 30)}
    stamps, next_day = [at(22), at(23)], date(2026, 12, 24)
    assert daily_gaps.last_session(meta, stamps, quote, next_day) == {date(2026, 12, 23): (2065, 2135, 2060, 25710345, 2125)}
    assert daily_gaps.last_session(meta, stamps, quote, TODAY) == {}  # 當天還沒過完，不拿延遲價當收盤
    old = {"regularMarketPrice": 2145, "regularMarketTime": at(22, 13, 30)}
    assert daily_gaps.last_session(old, stamps, quote, next_day) == {}  # 報的是前一天
    assert daily_gaps.last_session(meta, stamps, {**quote, "close": [2145, 2070]}, next_day) == {}
    assert daily_gaps.last_session({}, stamps, quote, next_day) == {}
