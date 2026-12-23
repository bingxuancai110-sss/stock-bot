"""Yahoo 大盤缺最近幾天時，用已保存的證交所月收盤補（12/23 的回歸測試）。"""
from datetime import date

from taiex_market_data import fill_missing

RAW = {"stat": "OK", "fields": ["日期", "開盤指數", "最高指數", "最低指數", "收盤指數"],
       "data": [["115/12/21", "1", "1", "1", "39,520.69"], ["115/12/22", "1", "1", "1", "38,667.49"],
                ["115/12/23", "1", "1", "1", "37,271.13"]]}


def _load(key, **_):
    return {"payload": {"raw": RAW}} if key == "taiex_official_month_202612" else None


def test_adds_only_missing_days():
    pairs = [(date(2026, 12, 18), 38437.38), (date(2026, 12, 21), 39520.6914)]
    assert fill_missing(pairs, _load, date(2026, 12, 24)) == pairs + [
        (date(2026, 12, 22), 38667.49), (date(2026, 12, 23), 37271.13)]


def test_keeps_the_original_when_nothing_is_saved():
    pairs = [(date(2026, 12, 21), 39520.69)]
    assert fill_missing(pairs, lambda *a, **k: None, date(2026, 12, 24)) == pairs
    assert fill_missing([], _load, date(2026, 12, 24)) == []


def _boom(*_, **__):
    raise RuntimeError("db down")


def test_a_failed_read_never_blocks_the_page():
    pairs = [(date(2026, 12, 21), 39520.69)]
    assert fill_missing(pairs, _boom, date(2026, 12, 24)) == pairs
