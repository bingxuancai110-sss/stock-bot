import json
import re
import shutil
import subprocess

import pytest

import price_limits
import stock_page

CASES = [
    (1260, -9.68, "8996", "down"), (850, 9.96, "2379", "up"), (46.45, 9.94, "3048", "up"), (8.91, -10.0, "7835", "down"),
    (3390, -8.99, "2383", ""), (1265, -9.32, "8996", ""), (18.9, -10.0, "00981A", ""), (None, -10, "1111", ""), (100, None, "1111", ""), (100, 0, "1111", ""),
]


@pytest.mark.parametrize("price,pct,code,expected", CASES)
def test_limit_is_recomputed_from_price_and_change(price, pct, code, expected):
    assert price_limits.state(price, pct, code) == expected


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_browser_copy_agrees():
    script = re.sub(r"</?script>", "", price_limits.JS)
    run = "var window={};" + script + f"console.log(JSON.stringify({json.dumps([c[:3] for c in CASES])}.map(function(c){{return window.sbLimit(c[0],c[1],c[2])}})))"
    assert json.loads(subprocess.check_output(["node", "-e", run])) == [c[3] for c in CASES]


def test_stock_page_marks_the_price_block():
    assert 'data-lim="down"' in stock_page.head("高力", "8996", "", 1260, -9.68, "")
    assert 'data-lim="up"' in stock_page.list_row("2379", "瑞昱", 850, 9.96, ("", "soft"), ("", "soft"))
    assert 'data-lim=""' in stock_page.head("測試", "1111", "", 100, 1, "")
