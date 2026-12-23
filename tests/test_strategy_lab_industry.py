"""策略研究的產業要顯示名稱，不是代碼。"""
import ast
from pathlib import Path
import re

SOURCE = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")


def test_codes_become_names():
    start = SOURCE.index("def _normalize_strategy_lab_payload(")
    scope = {"re": re, "_STRATEGY_LAB_SCHEMA_VERSION": 14, "industry_name": {"24": "半導體業"}.get}
    exec(compile(ast.parse(SOURCE[start:SOURCE.index("\ndef ", start + 1)]), "main.py", "exec"), scope)
    data = {"營收成長": [{"industry": "24"}, {"industry": "半導體業"}, {"industry": None}], "說明": "文字"}
    rows = scope["_normalize_strategy_lab_payload"]({"strategy_data": data})["strategy_data"]["營收成長"]
    assert [r["industry"] for r in rows] == ["半導體業", "半導體業", None]


def test_swing_list_says_fell_when_the_60_day_return_is_negative():
    import swing_list
    assert swing_list._ret60_text({"ret60": -0.1}) == "60 天跌 10%"
    assert swing_list._ret60_text({"ret60": 1.4}) == "60 天漲 140%"


def test_holdings_check_groups_by_name_not_code():
    start = SOURCE.index("def _industry_group(")
    scope = {"industry_name": {"24": "半導體業"}.get}
    exec(compile(ast.parse(SOURCE[start:SOURCE.index("\n\n\n", start)]), "main.py", "exec"), scope)
    group = scope["_industry_group"]
    assert [group(v) for v in ("24", "半導體業", None, "")] == ["半導體", "半導體", "未分類", "未分類"]
