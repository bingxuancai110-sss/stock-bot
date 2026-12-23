"""今日頁「要注意」：連買連賣、跌破月線、靠近支撐。"""
import home_watch


def bars(closes):
    return [(f"2026-01-{i:02d}", c, c * 1.01, c * 0.99) for i, c in enumerate(closes)]


def test_streak_counts_only_the_latest_run():
    assert home_watch.streak([5, -1, 2, 3, 4]) == 3
    assert home_watch.streak([5, -1, -2, -3]) == -3
    assert home_watch.streak([1, 2, 0]) == 0
    assert home_watch.streak([1, 2, None]) == 0
    assert home_watch.streak([]) == 0


def test_levels_need_enough_days():
    assert home_watch.levels(bars([100, 101])) is None
    broke = home_watch.levels(bars([100] * 70 + [95]))
    assert broke["broke_ma20"] and broke["close"] == 95
    assert not home_watch.levels(bars([100] * 70 + [96, 95]))["broke_ma20"]


def test_notes_rank_and_limit():
    def stock(code, streak=0, **level):
        return {"code": code, "name": code, "weight": 10, "levels": level, "streak": streak}
    out = home_watch.notes([
        stock("A", 4, close=100, support=80), stock("B", 0, close=100, support=98.5),
        stock("C", -3, close=100, support=80), stock("D", 0, close=100, support=80, broke_ma20=True),
        stock("E", 2, close=100, support=80)])
    assert [item["code"] for item in out] == ["D", "B", "C"]
    assert out[0]["text"] == "跌破月線" and out[1]["text"] == "離支撐 1.5%"
    assert out[2]["text"] == "外資連賣 3 天" and out[2]["tone"] == "down"
    assert home_watch.notes([stock("F", 0)]) == []


def test_each_reason_keeps_its_own_colour_on_a_limit_down_stock():
    out = home_watch.notes([{"code": "A", "name": "A", "weight": 1, "limit": "down", "streak": 3,
                             "levels": {"close": 100, "support": 80, "broke_ma20": True}}])
    assert out[0]["parts"] == [["跌破月線", "down"], ["外資連買 3 天", "up"]]
    assert out[0]["text"] == "跌破月線，外資連買 3 天"
