"""崩盤重播：歷史檔讀得對、當時沒上市的用誰代替。"""
from datetime import date
from pathlib import Path

import pytest

import crash_replay as cr
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parent.parent


def scenes(holdings, groups=None):
    return {s["key"]: s for s in cr.replay(holdings, groups or {})}


def test_file_matches_published_history():
    data = scenes([{"code": "2330", "group": "半導體"}, {"code": "2603", "group": "航運"}])
    for key, low, market, tsmc in (("2020", "2020-03-19", 714, 724), ("2022", "2022-10-25", 715, 574)):
        scene = data[key]
        at = scene["d"].index(low)
        assert min(scene["m"]) == scene["m"][at] == pytest.approx(market, abs=1)
        assert scene["rows"][0]["p"][at] == pytest.approx(tsmc, abs=2)
        assert all(len(row["p"]) == len(scene["d"]) == len(scene["m"]) for row in scene["rows"])
        assert scene["rows"][0]["p"][0] == scene["m"][0] == 1000 and scene["d"] == sorted(scene["d"])
    # 長榮 2022/9 減資 6 成，股價跳兩倍多不是真的賺：前後一週不能跳
    line, days = data["2022"]["rows"][1]["p"], data["2022"]["d"]
    before, after = (line[days.index(d)] for d in ("2022-09-06", "2022-09-19"))
    assert .85 < after / before < 1


def test_whole_file_is_readable():
    for window in cr._head():
        assert window["offset"] + len(window["at"]) * len(window["days"]) * 2 <= cr.PATH.stat().st_size
        assert len(window["market"]) == len(window["days"]) and len(window["at"]) > 1800
    last = cr._head()[-1]
    assert last["offset"] + len(last["at"]) * len(last["days"]) * 2 == cr.PATH.stat().st_size


def test_unlisted_holdings_say_what_stands_in():
    known = {code: "半導體" for code in ("2330", "2454", "2303", "3034", "2379")}
    held = [("7769", "半導體"), ("7770", "冷門"), ("00981A", "主動式 ETF"), ("00999B", "債券 ETF"),
            ("00999L", "槓桿 ETF"), ("00999R", "反向 ETF"), ("7771", None)]
    scene = scenes([{"code": c, "group": g} for c, g in held], known)["2022"]
    how = {row["code"]: row["how"] for row in scene["rows"]}
    assert how == {"7769": "一般半導體股", "7770": "大盤", "00981A": "大盤", "00999B": "一般債券 ETF",
                   "00999L": "台灣 50 正 2", "00999R": "台灣 50 反 1", "7771": "大盤"}
    lines = {row["code"]: row["p"] for row in scene["rows"]}
    peers = scenes([{"code": c, "group": g} for c, g in known.items()], known)["2022"]["rows"]
    assert lines["7769"][-1] == pytest.approx(sorted(row["p"][-1] for row in peers)[2], abs=1)
    assert lines["7770"] == scene["m"] and min(lines["00999L"]) < min(scene["m"]) and max(lines["00999R"]) > 1000


def test_notes_fall_inside_their_scene_in_order():
    for scene in scenes([{"code": "2330", "group": ""}]).values():
        days = [d for d, _ in scene["notes"]]
        assert days == sorted(days) and days[0] == scene["d"][0] and days[-1] <= scene["d"][-1]
        assert all(date.fromisoformat(d).weekday() < 5 for d in days)


def test_card_is_wired_into_the_risk_tab():
    main = main_source()
    risk = (ROOT / "static" / "risk-check.js").read_text(encoding="utf-8")
    card = (ROOT / "static" / "crash-replay.js").read_text(encoding="utf-8")
    assert "<div data-risk-check><div data-crash-replay></div></div>" in main
    assert "/static/crash-replay.js?v=" in main and "<slot></slot>" in risk
    assert "stockbot:risk-ready" in risk and "stockbot:risk-ready" in card
