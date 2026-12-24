"""成就勳章：達標只看自己的紀錄，資料不夠就不發。"""
import re
from datetime import date, timedelta
from pathlib import Path

import medals

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "main.py").read_text(encoding="utf-8")
CLOSED = {date(2026, 9, 25)}


def is_open(day):
    return day.weekday() < 5 and day not in CLOSED


def days(start, end):
    out = []
    while start <= end:
        if is_open(start):
            out.append(start)
        start += timedelta(days=1)
    return out


def run(today=date(2026, 12, 24), mine=(), market=None, start=None, positions=(), trades=(), ranks=(), value=None, cost=0):
    """mine／market: 每個交易日的漲跌 %，第一天是起點。"""
    snapshots, segment, level, index = [], [], 1.0, 20000.0
    when = days(start, today)[:len(mine) + 1] if start else []
    for i, day in enumerate(when):
        if i:
            level *= 1 + mine[i - 1] / 100
            index *= 1 + (market[i - 1] if market else 0) / 100
        segment.append((day, (level - 1) * 100))
        snapshots.append({"date": day, "value": value[i] if value else 1000, "cost": cost, "taiex": index})
    return medals.evaluate(today, snapshots, [segment] if len(segment) > 1 else [], list(positions), list(trades),
                           list(ranks), lambda code: "股" + code, is_open), when


def sale(day, pct, code="1", bought=None, pieces=1):
    return [{"code": code, "sold_on": day, "bought_on": bought, "shares": 10, "buy_cost": 100.0,
             "realized_pl": pct * 10.0, "realized_pct": pct} for _ in range(pieces)]


def test_empty_account_gets_nothing_and_every_medal_says_why():
    out, _ = run()
    assert set(out) == set(medals.MEDALS) and len(out) == 21
    assert not any(row["got"] for row in out.values())
    assert all(row["left"] for row in out.values())


def test_holding_counts_days_left_and_sold_shares():
    today = date(2026, 12, 24)
    out, _ = run(positions=[{"code": "2330", "bought_on": today - timedelta(days=88)}])
    assert out["hold100"]["got"] is None and out["hold100"]["left"] == "股2330再抱 12 天"
    out, _ = run(positions=[{"code": "2330", "bought_on": today - timedelta(days=100)}])
    assert out["hold100"]["got"] == today
    out, _ = run(trades=sale(date(2026, 11, 1), 1, "9", date(2026, 1, 1)))
    assert out["hold100"]["got"] == date(2026, 4, 11) and out["hold365"]["got"] is None
    assert run(positions=[{"code": "2330", "bought_on": None}])[0]["hold100"]["left"] == "持股要有買進日期才能算"


def test_dodge_needs_a_real_drop_on_adjacent_days():
    out, when = run(start=date(2026, 12, 1), mine=[-2, -.8], market=[-3.5, -3.2])
    assert out["dodge"]["got"] == when[2] and out["dodge"]["why"] == "大盤跌 3.2%，你只跌 0.8%"
    out, _ = run(start=date(2026, 12, 1), mine=[-2], market=[-3.5])
    assert out["dodge"]["left"] == "最接近：大盤跌 3.5%，你跌 2.0%"
    # 中間缺一天收盤：兩天的漲跌不能當成一天。
    index = {date(2026, 12, 1): 100, date(2026, 12, 3): 90}
    assert medals.daily_moves([[(date(2026, 12, 1), 0), (date(2026, 12, 3), 0)]], index, is_open) == []


def test_five_day_streak_resets_and_crosses_holidays():
    out, when = run(start=date(2026, 9, 21), mine=[1, 1, 1, -1, 1, 1, 1, 1, 1])
    assert out["red5"]["got"] == when[9]
    out, _ = run(start=date(2026, 9, 21), mine=[1, 1, 1, 1])  # 跨過休市的 9/25 照樣連著
    assert out["red5"]["left"] == "目前連 4 天，還差 1 天"


def test_month_needs_both_ends():
    month = days(date(2026, 11, 2), date(2026, 11, 30))
    out, _ = run(start=date(2026, 10, 30), mine=[.1] * len(month), market=[0] * len(month))
    assert out["beat1"]["got"] == date(2026, 11, 30) and out["steady"]["got"] == date(2026, 11, 30)
    assert out["beat3"]["left"] == "目前連贏 1 個月，還差 2 個月"
    # 月中才開始記，或月底還沒到：都不算一整個月。
    for start, count in ((date(2026, 11, 4), 18), (date(2026, 10, 30), len(month) - 1)):
        out, _ = run(start=start, mine=[1] * count, market=[0] * count)
        assert out["beat1"]["got"] is None and out["beat1"]["left"] == "還沒有記滿一整個月"


def test_three_months_and_quarter():
    count = len(days(date(2026, 7, 1), date(2026, 9, 30)))
    out, _ = run(start=date(2026, 6, 30), mine=[.2] * count, market=[0] * count)
    assert out["beat3"]["got"] == out["quarter"]["got"] == date(2026, 9, 30)
    count = len(days(date(2026, 11, 2), date(2026, 12, 24)))
    out, _ = run(start=date(2026, 10, 30), mine=[.2] * count, market=[0] * count)  # 12 月還沒走完，連勝不歸零
    assert out["beat3"]["left"] == "目前連贏 1 個月，還差 2 個月"


def test_comeback_needs_ten_percent_fall_and_new_high():
    out, when = run(start=date(2026, 12, 1), mine=[5, -12, 6, 8])
    assert out["comeback"]["got"] == when[4]
    out, _ = run(start=date(2026, 12, 1), mine=[5, -12, 6])
    assert out["comeback"]["got"] is None and out["comeback"]["left"].startswith("再漲 7.2%")
    assert run(start=date(2026, 12, 1), mine=[5, -4, 9])[0]["comeback"]["got"] is None


def test_split_lots_are_one_sale():
    trades = sale(date(2026, 11, 2), 40, pieces=12)
    out, _ = run(trades=trades)
    assert out["win1"]["got"] and out["sell30"]["got"] and not out["sell100"]["got"]
    assert out["win7"]["left"] == "再賣 9 次才能算"
    trades = [t for i in range(10) for t in sale(date(2026, 11, 20) - timedelta(days=i), 5 if i < 7 else -20, str(i))]
    assert run(trades=trades)[0]["win7"]["got"] == date(2026, 11, 20)
    small = [t for i in range(5) for t in sale(date(2026, 11, 20) - timedelta(days=i), -4, str(i))]
    assert run(trades=small)[0]["cutloss"]["got"] == date(2026, 11, 20)
    assert run(trades=small[1:])[0]["cutloss"]["left"] == "已經 4 次，還差 1 次"


def test_amounts_need_two_closes_and_are_marked_private():
    two = dict(start=date(2026, 12, 1), mine=[0, 0], cost=950_000)
    assert run(value=[990_000, 1_060_000, 990_000], **two)[0]["million"]["got"] is None  # 只有一天到，可能是股價抓錯
    out, when = run(value=[990_000, 1_060_000, 1_060_000], **two)
    assert out["million"]["got"] == when[2] and out["paper"]["got"] == when[2]
    out, _ = run(value=[990_000, 990_000, 990_000], **two)
    assert out["million"]["left"] == "還差 10,000 元" and out["million"]["money"]


def test_top_rank_needs_company():
    assert run(ranks=[(date(2026, 11, 30), 1, 2)])[0]["top1"]["got"] is None
    assert run(ranks=[(date(2026, 11, 30), 1, 5)])[0]["top1"]["why"] == "11 月結算，5 人裡的第一名"
    assert run(ranks=[(date(2026, 11, 30), 4, 5)])[0]["top1"]["left"] == "目前最好是第 4 名"


def test_page_shows_unlockable_medals_grey_until_opened():
    out, _ = run(trades=sale(date(2026, 11, 2), 40))
    items = medals.payload(out, {"win1"})
    page = medals.render_page(items, "u<1>", "tok", date(2026, 8, 17))
    assert page.count('class="md-cell') == 21 and page.count("is-fresh") == 1 and page.count("is-lit") == 1
    assert "1 枚可以解鎖" in page and "/static/medals/win1.webp" in page and "/static/medals/sell30-off.webp" in page
    assert "收盤紀錄從 2026 年 8 月 17 日開始" in page and "u<1>" not in page


def test_every_medal_has_art_and_same_colours_as_the_renderer():
    art = (ROOT / "scripts" / "medals_art" / "emblems.js").read_text(encoding="utf-8")
    assert [k for _, ids in medals.GROUPS for k in ids] and {k for _, ids in medals.GROUPS for k in ids} == set(medals.MEDALS)
    for key, (_, _, metal, c1, c2) in medals.MEDALS.items():
        assert re.search(rf"  {key}: {{shape: '\w+', metal: '{metal}', c1: '{c1}', c2: '{c2}'", art), key
        for kind in ("", "-off", "-3d"):
            assert (ROOT / "static" / "medals" / f"{key}{kind}.webp").stat().st_size > 3000


def test_wired_into_the_app():
    assert '/static/medals.js?v=' in MAIN and "body.replace(account, account + medals.more_card(uid), 1)" in MAIN
    seen = MAIN[MAIN.index("def web_medals_seen(uid):"):][:1200]
    assert "valid_web_csrf(uid)" in seen
    script = (ROOT / "static" / "medals.js").read_text(encoding="utf-8")
    assert f"var V = '{medals.ASSET}'" in script
