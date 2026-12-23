"""主動 ETF 內頁的張數與走勢圖刻度寫法。"""
from active_etf_charts import tick_labels, time_chart
from active_etf_tracker import lots_text, signed_lots


def test_lots_drop_empty_decimals_but_keep_odd_lots():
    assert lots_text(3175.0) == "3,175"
    assert lots_text(100.0) == "100"
    assert lots_text(0.25) == "0.25"
    assert lots_text(-123.0, True) == "-123"
    assert lots_text(0.001, True) == "0"
    assert lots_text(None) == "—"
    assert signed_lots(227.0, " 張") == '<span class="up">+227 張</span>'
    assert signed_lots(-1.5) == '<span class="down">-1.5</span>'
    assert signed_lots(None) == "—"


def test_wide_ticks_have_no_decimals_and_narrow_ticks_keep_them():
    assert tick_labels([3175, 3102.75, 3030.5, 2958.25, 2886])[1] == "3,103"
    assert tick_labels([19.5, 19.25, 19, 18.75, 18.5])[1] == "19.25"


def test_long_tick_labels_get_more_room_on_the_left():
    rows = [{"day": "2026-12-22", "v": 8123.125}, {"day": "2026-12-23", "v": 8130.875}]
    assert '<path class="etfc-grid" d="M48 ' not in time_chart(rows, (("v", "張數"),), "張數", "張")
    rows = [{"day": "2026-12-22", "v": 1.0}, {"day": "2026-12-23", "v": 2.0}]
    assert '<path class="etfc-grid" d="M48 ' in time_chart(rows, (("v", "張數"),), "張數", "張")
