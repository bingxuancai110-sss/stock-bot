"""Render the actual shell with an isolated, source-backed ETF detail."""
from pathlib import Path
import os
from datetime import date
import json
from active_etf_tracker import render_detail, render_list

setup = Path(__file__).with_name("fixtures.py").read_text(encoding="utf-8").split("# Actual holdings renderer")[0]
exec(compile(setup, __file__, "exec"))
sample = json.loads(Path(os.environ["STOCKBOT_ETF_SOURCE_SAMPLE"]).read_text(encoding="utf-8"))
code, disclosure = sample["fund"], sample["disclosure"]
source_day = date.fromisoformat(disclosure["day"])
ns["taiwan_today"] = lambda: source_day
ns["taiwan_now"] = lambda: datetime.combine(source_day, datetime.min.time())
data = {"products": {code: {"code": code, "name": "主動統一台股增長", "market": "上市", "kind": "台股"}},
        "quotes": {}, "history": {}}
for name, title, key, content in (
    ("home", "今日", "portfolio", "<h2>今日</h2>"),
    ("positions", "持股", "positions", "<h2>持股</h2>"),
    ("etf", "主動式 ETF", "active_etf", render_list(data)),
    ("detail", "主動式 ETF", "active_etf", render_detail(code, data, [disclosure], None, source_day)),
):
    root.joinpath(name + ".html").write_text(ns["render_page"](title, content, key), encoding="utf-8")
    root.joinpath(name + "-fragment.html").write_text(content, encoding="utf-8")
