"""產業要顯示名稱，不是代碼。"""
import ast
from pathlib import Path
import re
from main_function_loader import source as main_source

SOURCE = main_source()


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
