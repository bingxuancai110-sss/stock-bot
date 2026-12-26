import json
from datetime import date
from pathlib import Path

import pytest
from flask import Flask, request

from industry_map import Catalogue, base_catalogue, catalogue_source, contiguous_days, period_metrics, quadrant, summarize
from industry_map_store import bundled_seed
from industry_map_ui import _axis, _place_labels, heat_level, home, parse_options, line_card, render, tag_links, treemap


@pytest.fixture(scope="module")
def seed():
    return bundled_seed()


@pytest.fixture(scope="module")
def catalogue(seed):
    return Catalogue(catalogue_source(), seed["roster"])


def test_attachment_and_official_roster_cross_checks(catalogue, seed):
    source = catalogue_source()
    assert len(source["stocks"]) == len(catalogue.stocks) == 1987
    assert len({(r[0], r[1]) for r in source["memberships"]}) == 3021
    assert not any(r[4] == "production_verified" for r in source["memberships"])
    assert sum(group.kind == "concept" for group in catalogue.groups.values()) == 486
    assert len(catalogue.pending) == 32
    sessions = {row["day"]: row["quotes"] for row in seed["days"]}
    assert len(sessions) == 7
    assert len(sessions["2026-12-01"]) == 1962
    assert len(set(catalogue.stocks).intersection(sessions["2026-11-27"])) == 1949
    assert sessions["2026-11-27"]["2330"][1] == 2180
    assert len(set(catalogue.stocks).intersection(sessions["2026-11-30"])) == 1959


def test_multiplicative_returns_exclude_missing_and_weight_at_period_start():
    rows = [
        {"quotes": {"A": [0, 10, 20, 30, 100], "B": [0, 20, 50, 60, 100]}},
        {"quotes": {"A": [10, 11, 25, 35, 100], "B": [0, 20, 50, 60, 100]}},
        {"quotes": {"A": [-10, 9.9, 20, 30, 100]}},
    ]
    data = period_metrics(rows, ["A", "B", "B"], 2, "cap")
    assert set(data) == {"A"}
    assert data["A"]["return"] == pytest.approx(-1)
    assert data["A"]["weight"] == 1000
    assert summarize({"A","B"}, data, 2)["relative"] == pytest.approx(-3)
    assert summarize({"A","B"}, data, 2)["valid"] == 1
    assert period_metrics(rows, ["A", "B"], 5) == {}


def test_missing_session_breaks_chain_and_rotation_is_mathematical():
    days = [("2026-11-23", 23), ("2026-11-25", 25), ("2026-11-26", 26)]
    assert contiguous_days(days, lambda d: d.weekday() < 5) == [25, 26]
    assert [quadrant(x, y) for x,y in [(1,1),(-1,1),(1,-1),(-1,-1),(None,0)]] == [
        "領先","改善","轉弱","落後",None]


def test_verified_candidate_and_watch_groups_do_not_mix():
    raw = {"version": "1", "review": [], "stocks": [
        ["2330", "A", "上市", "晶圓"], ["2308", "B", "上市", "晶圓"]],
        "memberships": [["2330", "t_111111111111", "題材", "技術", "candidate_unverified", "來源", "", ""],
                        ["2308", "t_111111111111", "題材", "技術", "watch_unverified", "來源", "", ""]]}
    catalogue = Catalogue(raw)
    concept = "t_111111111111"
    official = next(k for k in catalogue.groups if k.startswith("i_"))
    assert catalogue.codes([official, concept], "candidate") == {"2330","2308"}
    assert catalogue.codes([concept], "candidate") == {"2330"}
    assert not catalogue.codes([concept], "verified")
    edits = [{"action":"upsert","ticker":"2308","theme_id":concept,"theme":"題材","category":"技術",
              "status":"production_verified","source":"公司正式公告"}]
    with pytest.raises(ValueError):
        Catalogue(raw, edits=edits)
    edits[0].update(evidence_url="https://example.test/company-release", verified_at="2026-11-29")
    edits.append({"action":"rename","theme_id":concept,"theme":"新題材","category":"技術"})
    verified = Catalogue(raw, edits=edits)
    assert verified.codes([concept], "verified") == {"2308"}
    assert verified.groups[concept].name == "新題材"
    assert "待驗證" in tag_links(catalogue, "2308")


def test_web_route_and_line_reads_only_saved_market(seed, catalogue):
    app = Flask(__name__)
    @app.get("/web/industry-map")
    def view():
        return render(catalogue, seed["days"][:-1], {}, request.args,
                      expected="2026-11-27", roster_confirmed=True)
    with app.test_client() as client:
        page = client.get("/web/industry-map").get_data(as_text=True)
        assert 'class="im-tile up" data-heat="' in page
        active_heat = page.split('class="im-grid im-map im-deck-latest">', 1)[1].split('</div>', 1)[0]
        assert 0 < active_heat.count('class="im-tile ') <= 36
        assert 'data-im-before=' in active_heat and 'data-im-place=' in active_heat
        assert [f'data-im-local-view="{view}"' in page for view in ("overview", "heat", "rotation", "ranking")] == [True] * 4
        assert page.count('data-im-local-view=') == 4 and '大類產業' in page and '細分概念' in page
        assert f'data-im-deck="{seed["days"][-3]["day"]}"' in page
        assert '進階篩選' in page and 'id="im-heat"' in page
        assert 'id="im-rotation"' in page and 'id="im-ranking"' in page
        assert '四象限產業輪動及歷史軌跡' in page
        key = catalogue.stock_tags["2308"][0][0]
        details = client.get(f"/web/industry-map?group={key}&days=5").get_data(as_text=True)
        assert '完整成分股' in details and '2308' in details
        assert 'data-im-fav=' in details
        match = "".join(client.get(f"/web/industry-map?q=2308&kind=concept&page={page}").get_data(as_text=True)
                        for page in (1, 2))
        assert key in match
        unavailable = client.get("/web/industry-map?days=60").get_data(as_text=True)
        assert 'data-heat="0"' in unavailable and '有效 0/' in unavailable
    assert "待驗證" in (Path(__file__).resolve().parents[1] / "industry_map_ui.py").read_text(encoding="utf-8")


def test_line_card_ranks_industries_and_opens_one_concept(seed, catalogue):
    link = lambda path: "https://bot.test" + path
    alt, card = line_card(catalogue, seed["days"], "產業排行", link)
    raw = json.dumps(card, ensure_ascii=False)
    assert alt.startswith("產業地圖　") and "https://bot.test/web/industry-map" in raw and "漲最多" in raw
    key, name, _ = catalogue.stock_tags["2308"][0]
    title, card = line_card(catalogue, seed["days"], f"#{name}", link)
    raw = json.dumps(card, ensure_ascii=False)
    assert title.startswith(name) and "成分股" in raw and f"group={key}" in raw
    for words in ("概念股", "概念股 電", "產業轉強", "產業轉弱", "#沒有這個題材"):
        assert len(json.dumps(line_card(catalogue, seed["days"], words, link)[1], ensure_ascii=False).encode()) < 30000
    assert "找不到這個概念" in str(line_card(catalogue, seed["days"], "#沒有這個題材", link)[1])
    assert line_card(catalogue, [], "產業地圖", link)[1]["type"] == "bubble"


def test_concept_view_defaults_to_today_and_keeps_explicit_period(seed, catalogue):
    default = render(catalogue, seed["days"], {}, {"view": "concept-strength"})
    explicit = render(catalogue, seed["days"], {}, {"view": "concept-strength", "days": "5"})
    assert 'data-im-active-panel="ranking"' in default
    assert 'data-im-rank-period="1" aria-pressed="true"' in default
    assert 'data-im-rank-period="5" aria-pressed="true"' in explicit


def test_treemap_fills_the_box_without_overlap():
    weights = [50, 3, 20, 20, 7]
    boxes = treemap(weights, 100, 80)
    for weight, (x, y, w, h) in zip(weights, boxes):
        assert x >= 0 and y >= 0 and x + w <= 100.01 and y + h <= 100.01
        assert w * h / 100 == pytest.approx(weight, abs=.05)
    for i, (ax, ay, aw, ah) in enumerate(boxes):
        for bx, by, bw, bh in boxes[i + 1:]:
            across = min(ax + aw, bx + bw) - max(ax, bx)
            down = min(ay + ah, by + bh) - max(ay, by)
            assert across < .01 or down < .01
    assert treemap([], 100, 80) == []


def test_heat_level_needs_a_bigger_move_over_a_longer_period():
    assert [heat_level(v, 1) for v in (None, .1, -1.2, 2.3, 4, -9)] == [0, 0, 2, 3, 4, 5]
    assert heat_level(4, 20) < heat_level(4, 1)


def test_rotation_axis_keeps_zero_and_labels_never_overlap():
    low, high, ticks = _axis([-3.9, -.2])
    assert low < -3.9 and high > 0 and 0 in ticks and 3 <= len(ticks) <= 6
    assert _axis([0, 0])[0] < 0 < _axis([0, 0])[1]
    bubbles = [("半導體業", 100, 100, 16), ("食品工業", 104, 103, 6), ("名字很長的一個產業", 340, 60, 8)]
    placed = _place_labels(bubbles, (34, 24, 350, 270))
    assert placed[0][0] == "半導體業" and placed[2] == ("名字很長的一…", 328, 64, "end")


def test_old_links_open_the_matching_tab(seed, catalogue):
    for args, tab in (({}, "overview"), ({"view": "market"}, "heat"), ({"kind": "concept"}, "heat"),
                      ({"view": "rotation"}, "rotation"), ({"view": "ranking"}, "ranking"),
                      ({"view": "concept-strength"}, "ranking"), ({"view": "nope"}, "overview")):
        html = render(catalogue, seed["days"], {}, args)
        assert f'data-im-active-panel="{tab}"' in html, args


def test_market_rank_motion_keeps_previous_leader_that_fell_to_another_page(seed, catalogue):
    options, page = parse_options({"kind": "concept"})
    html = home(catalogue, seed["days"], options, page)["ranking"]
    ranking = html.split('id="im-ranking"', 1)[1].split("</section>", 1)[0]
    first_page, outside = ranking.split('<p class="im-rank-outside">', 1)
    assert first_page.count('class="im-concept-rank"') == 12
    assert '名次 1 變為 21' in outside

def test_existing_bot_wiring_keeps_industry_map_in_more_and_reads_closes_only():
    source = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
    section = source.split("    nav_items = [", 1)[1].split("    ]", 1)[0]
    assert '/web/industry-map' not in section
    more = source.split("def web_more(uid):", 1)[1].split("\ndef ", 1)[0]
    # 底部只剩五格：產業地圖放在「更多」的常用群組
    assert '/web/us-rotation' not in more and '/web/industry-map' in more
    route = source.split("def _industry_map_body(args):", 1)[1].split("\ndef ", 1)[0]
    assert "_industry_map_store.snapshot(" in route
    assert "_industry_expected_close()" in route
    assert "_industry_live_overlay" not in source


def test_v3_membership_and_rank_eligibility_match_source():
    import csv

    from industry_map import DATA

    catalogue = base_catalogue()
    with (DATA / "industry_concepts_v3.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))

    groups_by_name = {}
    for key, group in catalogue.groups.items():
        if group.kind == "concept":
            groups_by_name.setdefault(group.name, []).append(key)
    ranked_by_key = {}
    for row in rows:
        name, code = row["題材名稱"], row["股票代號"]
        matching = groups_by_name.get(name, [])
        if row["查核判定"].startswith("excluded"):
            assert all(code not in catalogue.groups[key].members for key in matching)
            continue
        assert len(matching) == 1
        key = matching[0]
        assert code in catalogue.groups[key].members
        if key not in ranked_by_key:
            ranked_by_key[key] = catalogue.codes([key], "candidate")
        assert (code in ranked_by_key[key]) == (row["排名資格"] == "是")
        assert (key, name) in [(tag_key, tag_name) for tag_key, tag_name, _ in catalogue.stock_tags[code]]

    assert sum(map(len, ranked_by_key.values())) == sum(row["排名資格"] == "是" for row in rows)
    assert catalogue.official_codes == {row[0] for row in catalogue_source()["stocks"]}
    assert "人形機器人" not in groups_by_name
    assert len(catalogue.v3_groups) == len(ranked_by_key)
    assert "BBU 延伸題材" not in groups_by_name
    key = groups_by_name["資料中心電源與備援（PSU／BBU／Power Shelf／800V HVDC）"][0]
    old_key = "t_74994b0d8215"
    assert catalogue.group_aliases[old_key] == key
    assert "判定理由" in render(catalogue, [], {}, {"group": old_key, "focus": "2308"})
