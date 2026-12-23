"""模組層級的鎖和快取被刪掉時，只有正式站開到那一頁才會爆；這裡先擋。"""
import re

from main_function_loader import source


def test_every_module_lock_and_cache_that_is_used_is_defined():
    text = source()
    used = set(re.findall(r"\b(_[A-Z][A-Z0-9_]*_(?:LOCK|CACHE))\b", text))
    defined = set(re.findall(r"(?m)^[ \t]*(_[A-Z][A-Z0-9_]*_(?:LOCK|CACHE))\s*(?::[^=\n]+)?=", text))
    defined |= set(re.findall(r"(?m)^(?:from \S+ )?import .*\b(_[A-Z][A-Z0-9_]*_(?:LOCK|CACHE))\b", text))
    assert used - defined == set()
