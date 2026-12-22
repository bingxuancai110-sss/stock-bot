"""今日頁濃縮版：今天賺賠、贏或輸大盤、貢獻合計。"""
import html
import re

from tests.main_function_loader import functions_tree, source

NAMES = {"fmt_pct", "_hv2_group_html", "_hv2_versus", "_hv2_today_strip", "_hv2_spark", "_hv2_tiles"}


def load(**stubs):
    scope = {"html": html, "_market_pulse_placeholder": lambda: "", "_home_chips_placeholder": lambda where: "", **stubs}
    exec(compile(functions_tree(NAMES), "<home>", "exec"), scope)
    return scope


def strip(ns, pct, market, base=5_000_000):
    relative = None if pct is None or market is None else pct - market
    return ns["_hv2_today_strip"]({
        "portfolio_pct": pct, "relative": relative, "day_base": base, "portfolio_html": ns["fmt_pct"](pct),
        "market_html": ns["fmt_pct"](market), "relative_html": ns["fmt_pct"](relative)})


def test_versus_says_who_won_without_double_negative():
    ns = load()
    assert ns["_hv2_versus"](0.4) == ("贏大盤", "0.40%")
    assert ns["_hv2_versus"](-0.03) == ("輸大盤", "0.03%")
    assert ns["_hv2_versus"](-0.004) == ("和大盤", "一樣")
    assert ns["_hv2_versus"](None) == ("和大盤比", "—")


def test_strip_amount_uses_opening_value_and_can_be_masked():
    ns = load()
    out = strip(ns, -0.5, 0.2)
    money = re.search(r"<b[^>]*data-home-today-money[^>]*>([^<]*)</b>", out)
    assert money[1] == "-25,000" and "data-home-sensitive" in money[0] and 'class="down"' in money[0]
    assert "輸大盤" in out and "0.70%" in out


def test_strip_never_invents_numbers_when_quotes_are_missing():
    ns = load()
    out = strip(ns, None, 0.2)
    assert re.search(r"data-home-today-money[^>]*>—<", out) and 'data-pct=""' in out
    assert re.search(r"data-home-versus>—<", out)
    assert re.search(r"data-home-today-money[^>]*>—<", strip(ns, 1.0, 0.2, base=0))


def test_group_shows_total_of_the_whole_side():
    ns = load()
    out = ns["_hv2_group_html"]("down", "拖累", 6, "<p></p>", limit=4, total=-2.456)
    assert "拖累 6 檔" in out and ">-2.46<" in out and 'data-limit="4"' in out
    assert ">0.00<" in ns["_hv2_group_html"]("up", "拉抬", 0, "", total=0)


def test_spark_needs_real_history():
    ns = load()
    assert ns["_hv2_spark"]([1, 2]) == '<i class="hv2-spark"></i>'
    assert 'hv2-spark up' in ns["_hv2_spark"]([1, 2, 3, 4, 5])
    assert 'hv2-spark down' in ns["_hv2_spark"]([5, 4, 3, 2, 1])
    assert "nan" not in ns["_hv2_spark"]([3] * 8)


def test_tiles_wait_for_market_data_and_keep_the_journal():
    ns = load()
    out = ns["_hv2_tiles"]({"journal_html": '<section class="position-journal position-journal-no-trade"></section>'})
    assert "收盤後更新" in out and "disabled" in out and "今天沒買賣" in out
    assert 'data-home-tile="chips"' not in out
    ns = load(_market_pulse_placeholder=lambda: "<b>p</b>", _home_chips_placeholder=lambda where: "<b>c</b>")
    out = ns["_hv2_tiles"]({"journal_html": '<section class="position-journal"></section>'})
    assert "disabled" not in out and "今天有買賣" in out and out.count("data-home-panel=") == 3


def test_live_payload_carries_the_new_figures():
    text = source()
    for key in ('"base_value": base_value', '"day_amounts"', '"impact_sums"'):
        assert key in text
    assert "@layer todaytop,sbstyle;" in text
