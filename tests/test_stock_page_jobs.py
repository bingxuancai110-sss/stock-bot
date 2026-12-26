"""個股概況：版頭和六題共用同一次抓取；看盤頁移除後舊連結仍有去處。"""
import ast
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
SOURCE = main_source()


def load(names, ns):
    for node in ast.parse(SOURCE).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node.decorator_list = []
            exec(compile(ast.Module([node], []), "main.py", "exec"), ns)
    return ns


def job_ns(**extra):
    ns = {"threading": threading, "time": time, "ThreadPoolExecutor": ThreadPoolExecutor,
          "_STOCK_PAGE_CACHE": {}, "_STOCK_PAGE_JOBS": {}, "_STOCK_PAGE_LOCK": threading.Lock(),
          "_WB_KLINE_LOCK": threading.Lock(), "_is_taiwan_intraday_window": lambda: False,
          "_cached_mis_quotes": lambda codes: {}, "_stock_events": lambda code: []}
    ns.update(extra)
    ns.setdefault("_DAILY_BARS", None)
    ns.setdefault("_load_shared_data_snapshot", lambda *a, **k: None)
    ns.setdefault("_save_shared_data_snapshot", lambda *a, **k: True)
    return load({"_stock_page_job", "_stock_page_body", "_daily_bars"}, ns)


def test_header_and_answers_share_one_price_fetch_without_waiting_for_mis():
    calls = []

    def bulk(codes, **options):
        calls.append(options)
        time.sleep(.05)
        return {codes[0]: {"close": 100, "closes": [99, 100]}}

    ns = job_ns(get_realtime_stocks_bulk=bulk,
                _stock_page_answers=lambda code, job, pool: job["price"].result()[code]["close"])
    first, second = ns["_stock_page_job"]("2330"), ns["_stock_page_job"]("2330")
    assert first is second
    assert first["answers"].result(2) == 100
    assert len(calls) == 1 and calls[0]["skip_mis"] is True
    for _ in range(50):
        if not ns["_STOCK_PAGE_JOBS"]:
            break
        time.sleep(.02)
    assert not ns["_STOCK_PAGE_JOBS"]


def test_failed_job_is_released_so_the_next_open_retries():
    def broken(code, job, pool):
        raise ValueError("x")
    ns = job_ns(get_realtime_stocks_bulk=lambda *a, **k: {}, _stock_page_answers=broken)
    with pytest.raises(ValueError):
        ns["_stock_page_job"]("2330")["answers"].result(2)
    time.sleep(.1)
    assert not ns["_STOCK_PAGE_JOBS"]


def test_incomplete_answers_expire_quickly():
    ns = job_ns()
    ns["_STOCK_PAGE_CACHE"].update({"1101": (time.time() - 30, "partial", 20), "2330": (time.time() - 30, "full", None)})
    assert ns["_stock_page_body"]("1101") is None
    assert ns["_stock_page_body"]("2330") == "full"


@pytest.mark.parametrize("args,target", [
    ({"code": "2330"}, "/web/stock-analysis?code=2330"),
    ({"code": "2330", "fragment": "1", "t": "k"}, "/web/stock-analysis?code=2330&t=k&fragment=1"),
    ({"q": "台積電"}, "/web/stocks"),
    ({}, "/web/stocks"),
])
def test_old_market_links_open_the_stock_page(args, target):
    ns = load({"web_market"}, {"request": SimpleNamespace(args=args, values=args), "redirect": lambda url: url,
                               "normalize_code": lambda text: text.strip().upper(), "urlencode": urlencode,
                               "_STOCK_CODE": re.compile(r"\d{4,6}[A-Z]?")})
    assert ns["web_market"]("u") == target


def test_no_page_links_to_the_removed_market_page():
    files = [*ROOT.glob("*.py"), *(ROOT / "static").glob("*.js")]
    assert [f.name for f in files if re.search(r"""/web/market(?![-_/\w])(?!", methods)""", f.read_text(encoding="utf-8"))] == []


def test_sparklines_use_the_batch_endpoint():
    """一檔一次請求會被 Yahoo 限流，接著點開的 K 線就讀不到。"""
    from datetime import datetime, timedelta, timezone
    calls = []

    def bulk(codes, **options):
        calls.append(codes)
        return {code: {"closes": [10, 11], "timestamps": [1797814800, None]} for code in codes}
    ns = load({"_spark_closes"}, {"_fetch_yahoo_spark_bulk": bulk, "get_market_map": lambda: {}, "datetime": datetime,
                                 "TW_TZ": timezone(timedelta(hours=8))})
    codes = [str(1101 + i) for i in range(40)]
    out = ns["_spark_closes"](codes)
    assert calls == [codes] and len(out) == 40
    assert out["1101"][0][1] == 10 and len(out["1101"]) == 1
    body = SOURCE[SOURCE.index("def web_workbench_sparklines"):]
    assert "_spark_closes(missing)" in body[:body.index("@app.route")]


def test_trend_chart_reveal_does_not_use_dash_length():
    """線寬不隨縮放時，Safari 的虛線長度單位不同，會少畫後段。"""
    source = (ROOT / "static" / "positions-hero.js").read_text(encoding="utf-8")
    assert "strokeDash" not in source and "clipPath" in source
