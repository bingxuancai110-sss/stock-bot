"""記憶體吃緊時要回收的快取，散在幾個檔案裡；擁有它的檔案一定要登記。"""
import re
from pathlib import Path

from main_function_loader import SPLIT_FILES

ROOT = Path(__file__).parents[1]


def test_every_reclaimable_cache_lives_in_a_registered_file():
    text = (ROOT / "market_scan_memory.py").read_text(encoding="utf-8")
    names = set(re.findall(r"'(_[A-Z_]+|_realtime_cache(?:_lock)?|[A-Z_]{8,})'", text))
    assert len(names) >= 11
    found = set()
    for file in ("main.py", *SPLIT_FILES):
        source = (ROOT / file).read_text(encoding="utf-8-sig")
        if "market_scan_memory.register(globals())" in source:
            found |= {name for name in names if re.search(rf"(?m)^{name}\s*=", source)}
    assert names - found == set()


def test_registered_namespaces_are_merged_for_reclaim(monkeypatch):
    import market_scan_memory
    monkeypatch.setattr(market_scan_memory, "_owners", [])
    market_scan_memory.register({"a": 1})
    market_scan_memory.register({"b": 2})
    assert market_scan_memory.cache_owners() == {"a": 1, "b": 2}
