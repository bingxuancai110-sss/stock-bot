"""休市日：不當成盤中／收盤後，並回得出假日名稱。"""
from datetime import date, datetime

import pytest

from tw_calendar import TW_TZ, _is_taiwan_intraday_window, _taiwan_post_close, closed_day_label


@pytest.mark.parametrize("day,label", [
    (date(2027, 1, 1), "今天元旦休市"),
    (date(2027, 4, 5), "今天清明連假休市"),
    (date(2027, 4, 6), "今天清明連假休市"),
    (date(2026, 12, 25), "今天聖誕節休市"),
    (date(2027, 2, 2), "今天春節前休市"),
    (date(2026, 10, 23), "今天薔琵颱風休市"),
    (date(2027, 9, 28), "今天教師節休市"),
    (date(2027, 10, 25), "今天光復節休市"),
    (date(2027, 12, 24), "今天聖誕節補假休市"),
    (date(2027, 12, 31), "今天元旦補假休市"),
    (date(2027, 1, 2), "今天週末休市"),
    (date(2027, 1, 4), ""),
])
def test_closed_day_label(day, label):
    assert closed_day_label(day) == label


def test_holiday_is_neither_intraday_nor_post_close():
    holiday_morning = datetime(2027, 1, 1, 9, 31, tzinfo=TW_TZ)
    assert not _is_taiwan_intraday_window(holiday_morning)
    assert not _taiwan_post_close(holiday_morning.replace(hour=14))
    trading = datetime(2027, 1, 4, 9, 31, tzinfo=TW_TZ)
    assert _is_taiwan_intraday_window(trading)
    assert _taiwan_post_close(trading.replace(hour=14))
