"""轉折、籌碼內頁：條件拆解、誰在買、買得多不多、法人成本與散戶對照。"""
import datetime as dt
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wb_flow  # noqa: E402
import wb_kline  # noqa: E402

START = dt.date(2026, 12, 1)


def _day(i):
    return START + dt.timedelta(days=i)


def _item(**over):
    item = {
        "code": "1111", "direction": "up", "state": "confirmed", "score": 4, "score_version": 2, "data_date": "2026-12-08", "close": 110.0,
        "event_type": "賣轉買", "direction_flow": "sell_to_buy", "investor_changes": ["外資轉買"], "current_total_lots": 900,
        "current": {"foreign": 1000, "trust": 0, "dealer": -100}, "prior_avg": {"foreign": -300, "trust": 0, "dealer": 20, "total": -280},
        "vol_ratio": 1.1, "support": 100.0, "resistance": 130.0, "invalid_reasons": [],
        "reason_details": ["收盤 110.00 站回20日均線 108.50", "連續上漲 2 天", "成交量約為20日均量 1.1 倍", "現價 110.00 尚在近期支撐 100.00 上方"]}
    item.update(over)
    return item


def _inst(totals):
    return [(_day(i), v, 0, 0, v) for i, v in enumerate(totals)]


def test_turning_checks_add_up_to_the_saved_score():
    checks = wb_flow.turning_checks(_item())
    assert [c["ok"] for c in checks] == [True, True, True, False, True]
    assert "剛站回月線 108.5" in checks[1]["text"] and "1.3 倍以上才算" in checks[3]["text"]


@pytest.mark.parametrize("version,score", [(None, 3), (2, 2)])
def test_crossing_the_wrong_way_is_not_counted(version, score):
    # 法人轉賣，股價卻站回月線：舊快照多算一分，新快照沒有；畫面都只能是達成兩項
    item = _item(direction="down", state="invalid", score=score, score_version=version, event_type="買轉賣", direction_flow="buy_to_sell",
                 investor_changes=["外資轉賣"], current_total_lots=-900, current={"foreign": -900}, prior_avg={"foreign": 300, "total": 300},
                 vol_ratio=2.0, invalid_reasons=["原本偏空，但收盤 110.00 站回20日均線 108.50"],
                 reason_details=["收盤 110.00 站回20日均線 108.50", "今日未形成連續下跌"])
    checks = wb_flow.turning_checks(item)
    assert [c["ok"] for c in checks] == [True, False, False, True, False]
    assert "反而站回月線" in checks[1]["text"]
    top, cards = wb_flow.render_turning(wb_flow.build_turning(item, _inst([300] * 7 + [-900])))
    assert "已失效・5 項達成 2 項" in cards and "為什麼失效" in cards and "20日均線" not in cards
    assert "股價沒跟著跌，已失效" in top


def test_source_only_scores_a_cross_in_the_same_direction():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert 'if (direction == "up" and cross_up) or (direction == "down" and cross_down):' in source
    assert "if cross_up or cross_down:" not in source


def test_turning_page_reads_in_plain_words():
    data = wb_flow.build_turning(_item(), _inst([-280] * 7 + [900, 5000]))
    assert data["verdict"] == "法人由賣轉買，轉強已確認"
    assert data["note"] == "12/8 買超 900 張，前 5 天平均每天賣超 280 張"
    assert data["bars"][-1] == ("2026-12-08", 900.0)  # 不能畫到資料日之後
    assert [p["tag"] for p in data["people"]] == ["轉買", "沒有動作", "轉賣"]
    top, cards = wb_flow.render_turning(data)
    assert "再跌 9.1% 會碰到" in cards and "再漲 18.2% 會碰到" in cards
    assert "None" not in top + cards and "nan" not in top + cards and "+0<" not in cards


def test_total_direction_wins_over_a_single_investor():
    item = _item(direction_flow="buying_strength", event_type="", investor_changes=["投信轉買"], current={"foreign": 500, "trust": 400, "dealer": 0},
                 prior_avg={"foreign": 100, "trust": -50, "dealer": 0, "total": 50})
    assert wb_flow.build_turning(item, [])["verdict"].startswith("投信轉買，法人合計買超")
    assert wb_flow.build_turning(None, []) is None


def _chips(foreign, trust, margin=None, **more):
    rows = [(_day(i), f, t, 0, f + t) for i, (f, t) in enumerate(zip(foreign, trust))]
    bars = [(_day(i), 100.0 + i, 10_000_000.0) for i in range(len(rows))]
    return wb_flow.build_chips(rows, bars, margin, **more)


def test_chips_uses_the_last_ten_days_like_the_list():
    data = _chips([-9999] * 10 + [100] * 10, [0] * 20)
    assert data["total"] == 1000 and data["buy"] == 10 and data["share"] == pytest.approx(1.0)  # 1,000 ÷ 10 天 × 1 萬張
    assert data["verdict"] == "主要是外資在買，10 天裡買了 10 天"
    assert data["amount"] == pytest.approx(1000 * 119 / 1e5)


def test_chips_names_buyer_and_seller():
    data = _chips([-50] * 10, [80] * 10)
    assert data["verdict"] == "投信在買，外資在賣"
    both = _chips([50] * 10, [80] * 10)
    assert both["verdict"].startswith("外資和投信都在買") and both["people"][1]["streak"] == 10
    assert _chips([0] * 10, [0] * 10)["verdict"] == "外資和投信都沒什麼動作"


def test_days_without_volume_do_not_inflate_the_share():
    rows = [(_day(i), 100, 0, 0, 100) for i in range(10)]
    bars = [(_day(i), 50.0, 1_000_000.0) for i in range(5)]
    assert wb_flow.build_chips(rows, bars)["share"] == pytest.approx(10.0)


def test_cost_is_weighted_by_buying_days_only():
    data = _chips([100, 300, -50, 100], [0] * 4)
    assert data["cost"]["buy"] and data["cost"]["days"] == 3
    assert data["cost"]["price"] == pytest.approx((100 * 100 + 300 * 101 + 100 * 103) / 500)
    assert _chips([100, 300, -50, -10], [0] * 4)["cost"] is None  # 只有兩天，算不出有意義的價位


def test_margin_change_survives_missing_days():
    # 中間缺一天，仍要用餘額相減得到 -300
    margin = [(_day(0), [900, -100, 50, 5]), (_day(3), [700, -50, 40, -5])]
    data = _chips([10] * 4, [10] * 4, margin)
    assert data["retail"]["change"] == -300 and data["retail"]["pct"] == pytest.approx(-30)
    assert data["retail"]["short_change"] == -5 and data["retail"]["word"] == "往法人集中"
    assert _chips([-10] * 4, [-10] * 4, [(_day(0), [1100, 100, 0, 0])])["retail"]["word"] == "散戶在接"


def test_chips_page_renders_with_and_without_extra_data():
    rich = _chips([50] * 20, [-80] * 20, [(_day(i), [1000 - i, -1, 20, 0]) for i in range(20)],
                  qfii=[(_day(0), 20.0), (_day(19), 21.5)], tdcc=[("20261211", [60.0, 5, 9]), ("20261218", [61.0, 5, 9])], issued=1_000_000_000)
    top, cards = wb_flow.render_chips(rich)
    assert "賣得多不多" in cards and "+1.50" in cards and "+1.00" in cards and "占公司股數" in cards
    bare_top, bare = wb_flow.render_chips(wb_flow.build_chips(_inst([10, -10, 5]), []))
    assert "占公司股數" not in bare and "沒有資料" in bare_top
    for text in (top + cards, bare_top + bare):
        assert "None" not in text and "nan" not in text
    assert wb_flow.build_chips([], []) is None


def test_kline_for_turning_marks_the_day_and_price_levels():
    days = [str(_day(i)) for i in range(70)]
    closes = [100 + i * .1 for i in range(70)]
    stock = {"close_dates": days, "opens": closes, "highs": [c + 1 for c in closes], "lows": [c - 1 for c in closes],
             "closes": closes, "volumes": [1000] * 70}
    item = _item(data_date=days[-1], vol_ratio=2.4)
    data = wb_kline.build_payload(stock, [(d, 5) for d in days], "turning", item)
    assert [m["text"] for m in data["marks"]] == [f"法人轉買 {wb_kline._md(days[-1])}"]
    assert [line["text"] for line in data["lines"]] == ["壓力 130", "支撐 100"]
    assert data["vol"]["ratio"] == 2.4 and "法人" not in data["verdict"]
    chips = wb_kline.build_payload(stock, [(d, 5) for d in days], "chips")
    assert chips["lines"] == [] and chips["mode"] == "chips"


def test_pages_are_wired_up():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    script = (ROOT / "static/workbench-kline.js").read_text(encoding="utf-8")
    assert "'轉折':'turning','籌碼':'chips'" in source and '@app.route("/web/api/workbench/flow")' in source
    assert re.search(r"turning: \[.*\],\s*chips: \[", script)
    used = set(re.findall(r"wbf-[a-z]+", (ROOT / "wb_flow.py").read_text(encoding="utf-8")))
    assert not [name for name in used if f".{name}" not in source]
