"""成就勳章：達標只看自己的紀錄，資料不夠就不發。"""
import re
from datetime import date, timedelta
from pathlib import Path

import medals
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
MAIN = main_source()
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
    assert set(out) == set(medals.MEDALS) and len(out) == 40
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
    assert page.count('class="md-cell') == 40 and page.count("is-fresh") == 1 and page.count("is-lit") == 1
    assert "1 枚可以解鎖" in page and "/static/medals/win1.webp" in page and "/static/medals/sell30-off.webp" in page
    assert "紀錄從 2026 年 8 月 17 日開始" in page and "u<1>" not in page


def test_new_sale_medals():
    day = date(2026, 11, 20)
    mixed = [t for i in range(10) for t in sale(day - timedelta(days=i), 40 if i < 5 else -8, str(i))]
    out, _ = run(trades=mixed)
    assert out["sell5"]["got"] == day and out["scale"]["got"] == day and out["helmet"]["got"] == day
    assert out["cutloss"]["got"] and out["chute"]["left"] == "已經 5 次，還差 5 次"
    assert run(trades=mixed[1:])[0]["sell5"]["got"] is None
    out, _ = run(trades=mixed[:9] + sale(day - timedelta(days=9), -12, "x"))
    assert out["helmet"]["got"] is None
    # 賠掉 1 萬元以上，再賺回來創新高才算。
    big = lambda d, pl: [{"code": "7", "sold_on": d, "bought_on": None, "shares": 1000, "buy_cost": 1000.0, "realized_pl": pl}]
    lost = big(date(2026, 11, 3), -12_000) + big(date(2026, 11, 2), 5_000)
    assert run(trades=lost)[0]["boomerang"]["left"] == "再賺 12,001 元就創新高"
    assert run(trades=big(date(2026, 11, 4), 13_000) + lost)[0]["boomerang"]["got"] == date(2026, 11, 4)
    assert run(trades=big(date(2026, 11, 4), 299_999))[0]["chest"]["got"] is None
    assert run(trades=big(date(2026, 11, 4), 300_000))[0]["chest"]["got"]


def test_long_holds_need_the_days_and_the_profit():
    day = date(2026, 11, 2)
    assert run(trades=sale(day, 35, "5", day - timedelta(days=180)))[0]["longfish"]["got"] == day
    assert run(trades=sale(day, 35, "5", day - timedelta(days=179)))[0]["longfish"]["got"] is None
    assert run(trades=sale(day, 29, "5", day - timedelta(days=300)))[0]["longfish"]["left"] == "抱滿 180 天的，目前最多賺 29.0%"
    old = lambda code: {"code": code, "bought_on": date(2026, 6, 1)}
    assert run(positions=[old("1"), old("2"), old("2")])[0]["hold3"]["got"] is None  # 同一檔分兩次買只算一檔
    assert run(positions=[old("1"), old("2"), old("3")])[0]["hold3"]["got"] == date(2026, 9, 9)


def test_new_board_medals_need_five_people_and_months_in_a_row():
    ends = [date(2026, 8, 31), date(2026, 9, 30), date(2026, 10, 30), date(2026, 11, 30)]
    out, _ = run(ranks=[(d, 3, 5) for d in ends[:3]])
    assert out["stay3"]["got"] == ends[2] and out["top3"]["got"] == ends[0]
    assert run(ranks=[(d, 3, 4) for d in ends])[0]["top3"]["got"] is None
    assert run(ranks=[(ends[0], 2, 6), (ends[1], 2, 6), (ends[3], 2, 6)])[0]["stay3"]["got"] is None
    assert run(ranks=[(ends[0], 6, 8), (ends[1], 3, 8)])[0]["climb"]["why"] == "從第 6 名升到第 3 名"
    assert run(ranks=[(ends[0], 6, 8), (ends[2], 3, 8)])[0]["climb"]["got"] is None  # 中間缺一個月不能算一個月進步
    out, _ = run(ranks=[(ends[0], 1, 3), (ends[2], 1, 3)])
    assert out["top1x2"]["got"] == ends[2]


def test_months_and_big_days():
    count = len(days(date(2026, 9, 1), date(2026, 11, 30)))
    out, _ = run(start=date(2026, 8, 31), mine=[.1] * count, market=[0] * count)
    assert out["calm3"]["got"] == date(2026, 11, 30) and out["beat6"]["left"] == "目前連贏 3 個月，還差 3 個月"
    assert out["red8"]["got"] and out["up5"]["got"] is None
    out, when = run(start=date(2026, 12, 1), mine=[5.2, -.5, -.5, -.5], market=[0, -3.1, -3.1, -3.1])
    assert out["up5"]["got"] == when[1] and out["dodge3"]["got"] == when[4] and out["dodge"]["got"] == when[2]


def unlocked(*groups, short=()):
    """假裝這幾套都集滿；short 裡的那枚還沒打開。"""
    ids = {k for g, keys in medals.GROUPS if g in groups for k in keys}
    return [{"id": k, "got": "2026.12.01" if k in ids else "", "fresh": k in short, "group": g}
            for g, keys in medals.GROUPS for k in keys]


def test_rewards_only_for_a_full_opened_set():
    assert all(len(ids) == 5 for _, ids in medals.GROUPS) and [g for g, _ in medals.GROUPS] == list(medals.REWARDS)
    given = [(k, v) for r in medals.REWARDS.values() for k, v in r.items()]
    assert len(given) == len(set(given)) and set(given) == {(k, v) for k, names in medals.REWARD_NAMES.items() for v in names}
    wear = {"bg": "forest", "line": "bolt", "name": "silver"}
    assert medals.allowed(wear, unlocked("抱得住")) == {"bg": "forest", "name": "silver"}
    assert medals.allowed(wear, unlocked("抱得住", short=("hold3",))) == {}
    assert medals.allowed({"bg": "silver"}, unlocked("抱得住")) == {}
    assert medals.level(unlocked())[:3] == (0, "藍卡", 0) and medals.level(unlocked())[3] == (1, "銀卡")
    assert medals.level(unlocked(*[g for g, _ in medals.GROUPS]))[1:] == ("黑卡", 8, None)


def test_name_look_ignores_unknown_values():
    assert medals.name_look(None) == medals.name_look({"wear": {"name": '"><script>'}}) == ("", "", "")
    row, cls, icon = medals.name_look({"wear": {"name": "crown"}})
    assert row == ' data-md-name="crown"' and "lb-nm" in cls and "top1x2.webp" in icon


def test_reward_art_exists_for_every_reward():
    lines = (ROOT / "static" / "medal-fx.js").read_text(encoding="utf-8")
    scene = (ROOT / "static" / "medal-scene.js").read_text(encoding="utf-8")
    css = (ROOT / "static" / "medal-names.css").read_text(encoding="utf-8")
    for group, reward in medals.REWARDS.items():
        assert f"{reward['bg']}:['{group}'," in scene  # 主卡小標寫的是這一套的名字
        for file in ("intro.mp4", "loop.mp4", "day.webp", "night.webp"):
            assert (ROOT / "static" / "medal-scenes" / f"{reward['bg']}-{file}").stat().st_size > 3000
        assert re.search(rf"\b{reward['line']}\s*[:=]", lines) and re.search(rf"\b{reward['line']}:\{{a:", scene)
        assert "name" not in reward or f"[data-md-name={reward['name']}]" in css
    assert (ROOT / "static" / "medals" / "rewards.webp").stat().st_size > 3000


def test_scene_timetable_matches_the_baked_videos():
    script = (ROOT / "static" / "medal-scene.js").read_text(encoding="utf-8")
    bake = (ROOT / "scripts" / "medal_scenes" / "bake.js").read_text(encoding="utf-8")
    for name in ("T0", "T1", "X0", "X1"):
        value = re.search(rf"\b{name} = ([\d.]+)", bake).group(1)
        assert re.search(rf"\b{name}={re.escape(value)}\b", script), name
    intro, blend = (float(re.search(rf"\b{n} = ([\d.]+)", bake).group(1)) for n in ("INTRO", "BLEND"))
    assert float(re.search(r"LIVE=([\d.]+)", script).group(1)) == intro + blend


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
    wear = MAIN[MAIN.index("def web_medals_wear(uid):"):][:1200]
    assert "valid_web_csrf(uid)" in wear and "medals.allowed(" in wear
    assert '/static/medal-rewards.js?v=3' in MAIN and '/static/medal-names.css?v=1' in MAIN
    script = (ROOT / "static" / "medals.js").read_text(encoding="utf-8")
    assert f"var V = '{medals.ASSET}'" in script


def _wear(admin, saved):
    from main_function_loader import functions_tree
    ns = {"is_admin": lambda uid: admin, "taiwan_today": date.today, "_save_medal_wear": lambda uid, wear: True,
          "_load_shared_data_snapshot": lambda *a, **k: {"payload": {"wear": dict(saved)}}}
    exec(compile(functions_tree({"_medal_wear"}), "medal_pages.py", "exec"), ns)
    return ns["_medal_wear"]


def test_creator_look_is_for_the_admin_account_only():
    look = medals.CREATOR_LOOK
    assert _wear(True, {})("u")["creator"] == look  # 沒選過就是換上
    assert _wear(True, {"creator": ""})("u")["creator"] == ""
    worn = _wear(False, {"creator": look, "bg": "forest"})
    assert worn("u") == {"bg": "forest"} and worn("u", unlocked("抱得住")) == {"bg": "forest"}
    assert _wear(True, {"bg": "forest"})("u", unlocked()) == {"creator": look}
    assert medals._creator_card({"bg": "forest"}, "x") == "" and "拿下來" in medals._creator_card({"creator": look}, "x")


def test_creator_look_files_and_timetable_match():
    script = (ROOT / "static" / "creator-look.js").read_text(encoding="utf-8")
    bake = (ROOT / "scripts" / "creator_look" / "bake.js").read_text(encoding="utf-8")
    for name in ("T0", "T1", "X0", "X1"):
        value = re.search(rf"\b{name} = ([\d.]+)", bake).group(1)
        assert re.search(rf"\b{name} = {re.escape(value)}\b", script), name
    intro, blend = (float(re.search(rf"\b{n} = ([\d.]+)", bake).group(1)) for n in ("INTRO", "BLEND"))
    assert float(re.search(r"LIVE = ([\d.]+)", script).group(1)) == intro + blend
    for file in ("genesis-intro.mp4", "genesis-loop.mp4", "genesis-day.webp", "genesis-night.webp"):
        assert (ROOT / "static" / "creator" / file).stat().st_size > 10000


def test_last_results_survive_a_round_trip():
    out, _ = run(positions=[{"code": "2330", "bought_on": date(2026, 1, 1)}])
    since = date(2026, 3, 2)
    import json
    assert medals.unpack(json.loads(json.dumps(medals.pack(out, since)))) == (out, since)
    assert medals.unpack(None) is None and medals.unpack({"since": None, "results": {"gone": out["hold100"]}}) is None


def _page(fresh, last, ready=""):
    """開勳章頁：回 (內容, 叫了幾次重算, 有沒有拿清單去核對身上的獎勵)。"""
    from types import SimpleNamespace
    from main_function_loader import functions_tree
    built, checked = [], []
    ns = {"request": SimpleNamespace(args={"ready": ready}), "_medal_fresh": lambda uid: fresh, "_last_medals": lambda uid: last,
          "_refresh_in_thread": lambda job: built.append("background"), "_build_medals": lambda uid: built.append("wait") or fresh_row(),
          "_load_shared_data_snapshot": lambda *a, **k: None, "current_web_csrf_token": lambda: "t",
          "_medal_wear": lambda uid, items=None: checked.append(items is not None) or {}, "respond_page": lambda title, body, nav: body}
    exec(compile(functions_tree({"web_medals", "_medal_items"}), "medal_pages.py", "exec"), ns)
    return ns["web_medals"]("u"), built, checked


def fresh_row():
    return (0, date(2026, 12, 24), run()[0], None)


def test_medal_page_shows_last_results_while_recounting():
    body, built, checked = _page(None, (run()[0], None))
    assert "data-md-pending" in body and built == ["background"] and checked == [False]
    body, built, checked = _page(fresh_row(), None)
    assert "data-md-pending" not in body and built == [] and checked == [True]
    body, built, _ = _page(None, None)
    assert "data-md-pending" not in body and built == ["wait"]
    assert _page(None, (run()[0], None), ready="1")[0][1] == 204
