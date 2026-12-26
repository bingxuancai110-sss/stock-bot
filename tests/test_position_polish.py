"""持股頁：價格寫法、除權息預告抓不到時的備援。"""
import ast
from pathlib import Path
from unittest.mock import Mock

import pytest

import exdividend
from main_function_loader import source as main_source

SOURCE = Path(__file__).parents[1] / "main.py"
TREE = ast.parse(main_source())


def load(*names, **scope):
    body = [node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE), "exec"), scope)
    return scope


@pytest.fixture
def schedule(monkeypatch):
    def build(fetch, saved=None):
        monkeypatch.setattr(exdividend, "fetch_schedule", fetch)
        save = Mock()
        scope = load("_exdiv_schedule", requests=Mock(), _COMPANY_EVENTS_CACHE={},
                     _company_cached=lambda key, ttl, loader: loader(),
                     _load_shared_data_snapshot=lambda key, age=None: saved,
                     _save_shared_data_snapshot=save)
        return scope["_exdiv_schedule"], save
    return build


def test_price_drops_trailing_zeros():
    price = load("_plain_price")["_plain_price"]
    assert [price(v) for v in (6700, 525, 374.5, 20.05, 100, 0.5)] == \
        ["6,700", "525", "374.5", "20.05", "100", "0.5"]


def test_exdiv_uses_saved_copy_when_exchange_is_down(schedule):
    items = [{"code": "2454"}]
    read, save = schedule(Mock(side_effect=ConnectionError()), {"payload": {"items": items}})
    assert read() == items
    save.assert_not_called()


def test_exdiv_page_reads_saved_copy_without_waiting(schedule):
    fetch = Mock()
    read, _ = schedule(fetch, {"payload": {"items": [{"code": "1"}]}})
    assert read(saved_first=True) == [{"code": "1"}]
    fetch.assert_not_called()


def test_exdiv_saves_a_copy(schedule):
    read, save = schedule(Mock(return_value=[{"code": "1"}]))
    assert read() == [{"code": "1"}]
    save.assert_called_once_with("exdiv_schedule:v1", {"items": [{"code": "1"}]})


def test_total_spark_needs_three_days_and_reports_change():
    spark = load("_total_spark")["_total_spark"]
    assert spark(None) == "" and spark([["2026-12-01", 0, 0], ["2026-12-02", 1, 0]]) == ""
    up = spark([["d1", 0, 0], ["d2", 2, 0], ["d3", 5, 0]])
    down = spark([["d1", 10, 0], ["d2", 4, 0], ["d3", -1, 0]])
    assert "p4-spark up" in up and "+5.0%" in up
    assert "p4-spark down" in down and "-10.0%" in down
