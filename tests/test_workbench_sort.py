"""黑馬／雷達清單：排序按鈕寫什麼，就要照畫面上那個數字排。"""
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

SOURCE = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")


def _order(rows, sort, desc=True, source="雷達"):
    if not shutil.which("node"):
        pytest.skip("需要 node")
    filtered = re.search(r"  function filtered\(\)\{.*\n", SOURCE).group(0)
    value = re.search(r"  function sortValue\(r\)\{.*?\n  \}\n", SOURCE, re.S).group(0)
    state = {"rows": rows, "source": source, "query": "", "kind": "all", "dir": "all", "sort": sort, "desc": desc}
    code = f"var state={json.dumps(state)};{filtered}{value}console.log(filtered().map(r=>r.code).join(' '))"
    return subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout.split()


RADAR = [{"code": c, "source": "雷達", "score": None, "legacy_score": s, "radar_rank": i, "change_pct": p}
         for i, (c, s, p) in enumerate([("A", 69, 9.9), ("B", None, 5.0), ("C", 84, 8.0), ("D", 74, None)], 1)]


def test_radar_score_sort_uses_the_score_in_the_circle():
    assert _order(RADAR, "score") == ["C", "D", "A", "B"]
    assert _order(RADAR, "score", desc=False) == ["A", "D", "C", "B"]  # 沒分數的永遠在最後


def test_radar_breakout_order_is_still_available():
    assert _order(RADAR, "radar_rank") == ["A", "B", "C", "D"]
    assert _order(RADAR, "change_pct") == ["A", "C", "B", "D"]


def test_blackhorse_sorts_by_its_own_score():
    rows = [{"code": c, "source": "黑馬", "score": s, "legacy_score": 100 - (s or 0)} for c, s in (("A", 70), ("B", 88), ("C", None))]
    assert _order(rows, "score", source="黑馬") == ["B", "A", "C"]
