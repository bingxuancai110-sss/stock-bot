from datetime import date, datetime, timedelta
import html
from pathlib import Path
import json
from urllib.parse import urlencode
import math

import pytest

from main_function_loader import functions_tree
from portfolio_performance import parse_twse_stock_month, repair_valuations


def d(day):
    return date(2026, 9, day)


def snap(day, value, cost=200):
    return {"date": d(day), "value": value, "cost": cost, "taiex": 100}


@pytest.fixture
def twr():
    scope = {"math": math}
    exec(compile(functions_tree({"compute_twr"}), "main.py", "exec"), scope)
    return scope["compute_twr"]


def test_split_correction_removes_both_spikes_without_inventing_a_close(twr):
    snaps = [snap(1, 1000), snap(2, 340), snap(3, 350), snap(4, 1060), snap(7, 1080)]
    events = [("6669", d(2), d(4), 100, 300, 200, 200)]
    fixed, corrected, unresolved = repair_valuations(
        snaps, events, {}, lambda code, days: {d(2): 3.4, d(3): 3.5})
    assert (corrected, unresolved) == (2, 0)
    assert [row["date"] for row in fixed] == [d(1), d(2), d(3), d(7)]
    assert [value for _, value in twr(fixed, realized={})] == pytest.approx([0, 2, 5, 8])
    assert snaps[1]["value"] == 340


def test_missing_price_or_same_stock_trade_keeps_unknown_interval_out_of_return(twr):
    snaps = [snap(1, 1000), snap(2, 340), snap(3, 350), snap(4, 1060), snap(7, 1080), snap(8, 1100)]
    events = [("6669", d(2), d(4), 100, 300, 200, 200)]
    for trades, close in [({"6669": {d(3)}}, lambda *_: {d(2): 3.4}), ({}, lambda *_: {})]:
        fixed, corrected, unresolved = repair_valuations(snaps, events, trades, close)
        assert (corrected, unresolved) == (0, 2)
        result = twr(fixed, realized={})
        assert [day for day, _ in result] == [d(7), d(8)]
        assert result[-1][1] == pytest.approx(100 * (1100 / 1080 - 1))


def test_unmatched_sale_restarts_allowing_new_returns_to_accumulate(twr):
    snaps = [snap(1, 1000, 1000), snap(2, 800, 750), snap(3, 840, 750), snap(4, 880, 750)]
    assert twr(snaps, realized=None) == []
    result = twr(snaps, realized={d(2): (250, None)})
    assert [day for day, _ in result] == [d(2), d(3), d(4)]
    assert [value for _, value in result] == pytest.approx([0, 5, 10])


def test_valid_cash_flows_and_large_verified_gain_are_preserved(twr):
    snaps = [snap(1, 1000, 1000), snap(2, 1700, 1500), snap(3, 1400, 1100)]
    result = twr(snaps, realized={d(3): (400, 470)})
    assert result[-1][1] == pytest.approx(32)
    assert twr([snap(1, 1000), snap(7, 2000)], realized={})[-1][1] == pytest.approx(100)


def test_twse_month_parser_requires_matching_fund_and_month():
    payload = {"stat": "OK", "title": "115年09月 6669 緯穎 各日成交資訊",
               "fields": ["日期", "收盤價"],
               "data": [["115/09/02", "2,390"], ["115/10/01", "2,300"], ["115/09/03", "--"]]}
    assert parse_twse_stock_month(payload, "6669", d(1)) == {"2026-09-02": 2390}
    assert parse_twse_stock_month(payload, "2330", d(1)) == {}


def render_test_portfolio_chart(*args, **kwargs):
    scope = {"math": math, "datetime": datetime, "timedelta": timedelta,
             "html": html, "json": json, "urlencode": urlencode,
             "taiwan_today": lambda: date(2026, 9, 30), "PORTFOLIO_ONE_MONTH_DAYS": 30}
    source = Path("main.py").read_text(encoding="utf8")
    start = source.index("def render_trend_chart(")
    end = source.index("\ndef _clear_portfolio_trend_html_cache(", start)
    exec(compile(source[start:end], "main.py", "exec"), scope)
    return scope["render_trend_chart"](*args, **kwargs)


def test_resumed_personal_curve_renders_with_the_verified_start(twr):
    snaps = [snap(1, 1000, 1000), snap(2, 800, 750), snap(3, 840, 750), snap(4, 880, 750)]
    curve = twr(snaps, realized={d(2): (250, None)})
    markup = render_test_portfolio_chart(snaps, return_curve=curve)
    assert 'id="portfolio-trend"' in markup
    assert '2026/09/02 → 2026/09/04' in markup
    assert '暫時無法確認組合報酬' not in markup


def test_repricing_gap_does_not_become_a_season_gain_or_erase_earlier_history(twr):
    from portfolio_performance import render_monthly_performance_history

    days = [date(2026, 8, 28), date(2026, 8, 31), date(2026, 9, 1), date(2026, 9, 2),
            date(2026, 9, 3), date(2026, 10, 1), date(2026, 10, 14), date(2026, 10, 15),
            date(2026, 11, 2), date(2026, 12, 11)]
    values = [100, 103, 104, 36, 35, 33.36, 34, 70, 68, 66]
    snaps = [{"date": day, "value": value, "cost": 100} for day, value in zip(days, values)]
    segments = []
    latest = twr(snaps, realized={}, segments=segments)
    assert [segment[0][0] for segment in segments] == [days[0], days[7]]
    assert latest == segments[-1]
    assert latest[-1][1] == pytest.approx(100 * (66 / 70 - 1))
    season = twr(snaps, since=days[5], realized={})
    assert season[0][0] == days[7]
    assert season[-1][1] == pytest.approx(latest[-1][1])
    rendered = render_monthly_performance_history(snaps, segments, date(2026, 12, 12))
    assert "2026 年 08 月" in rendered and "08/28 至 08/31" in rendered
    assert "2026 年 09 月" in rendered and "08/31 至 09/01" in rendered
    assert "2026 年 10 月" in rendered and "10/15 至 10/15" not in rendered
    assert "2026 年 11 月" in rendered and "10/15 至 11/02" in rendered
    assert "+97.84%" not in rendered


def test_monthly_history_distinguishes_saved_without_return_from_missing_snapshots():
    from portfolio_performance import render_monthly_performance_history

    rendered = render_monthly_performance_history([snap(2, 340), snap(3, 350)], [], date(2026, 12, 12))
    september = rendered.split("2026 年 09 月")[1].split("</details>")[0]
    october = rendered.split("2026 年 10 月")[1].split("</details>")[0]
    assert "2 天收盤紀錄" in september and "暫無可核對的績效區間" in september
    assert "沒有已存資料" in october


def test_leaderboard_draws_all_long_board_members_and_connects_own_verified_history():
    import re

    source = Path("main.py").read_text(encoding="utf8")
    start = source.index("def render_leaderboard_chart(")
    end = source.index("def leaderboard_month_info(", start)
    scope = {"safe_html_text": html.escape, "html": html, "json": json, "math": math}
    metrics_start = source.index("def leaderboard_verified_long_return(")
    metrics_end = source.index("def _load_persisted_leaderboard_page(", metrics_start)
    scope["max_drawdown"] = lambda points: 28.0
    exec(compile(source[metrics_start:metrics_end], "main.py", "exec"), scope)
    exec(compile(source[start:end], "main.py", "exec"), scope)
    draw = scope["render_leaderboard_chart"]
    early = [(date(2026, 8, 18), 0), (date(2026, 9, 1), -10)]
    mid = [(date(2026, 9, 28), 0), (date(2026, 10, 14), -20)]
    recent = [(date(2026, 11, 19), 0), (date(2026, 12, 11), 10)]
    series = {"me": {"nickname": "測試", "joined": early[0][0],
                     "curve": recent, "history": [early, mid, recent]}}
    for i in range(6):
        series[f"peer-{i}"] = {"nickname": f"成員 {i}", "curve": recent, "history": []}
    market = [(date(2026, 8, 17), 0), (date(2026, 12, 11), -19)]
    markup = draw(series, market, list(series), highlight_key="me")
    assert markup.count('class="leaderboard-chart-series"') == 7
    assert '2026/08/17 – 2026/12/11' in markup
    assert "leaderboard-chart-earlier" not in markup
    match = re.search(r'<path class="leaderboard-chart-series" data-ui-points="([^"]*)" data-series-key="me" d="([^"]*)"', markup)
    assert match.group(2).count("M ") == 1 and match.group(2).count("L ") == 5
    points = json.loads(html.unescape(match.group(1)))
    assert [p["date"] for p in points] == [day.isoformat() for day, _ in early + mid + recent]
    assert [p["value"] for p in points] == pytest.approx([0, -10, -10, -28, -28, -20.8])
    rows = [{"user_id": "me", "ret": 10.0}, {"user_id": "peer-0", "ret": 3.0}]
    updated = scope["leaderboard_verified_long_rows"](rows, series, market)
    assert [row["user_id"] for row in updated] == ["peer-0", "me"]
    assert updated[-1]["ret"] == points[-1]["value"]
    assert updated[-1]["long_verified_intervals"] == 3
    assert updated[-1]["long_excess"] is None
    assert rows[0]["ret"] == 10.0
    matched_market = dict(zip([day for day, _ in early + mid + recent], [0, -5, 10, 0, 5, 6]))
    _, aligned, _, _ = scope["leaderboard_verified_long_return"](series["me"], matched_market)
    assert aligned == pytest.approx((.95 * (100 / 110) * (106 / 105) - 1) * 100)
    for peer in re.findall(r'<path class="leaderboard-chart-series" data-ui-points="([^"]*)" data-series-key="peer-[0-9]"', markup):
        assert len(json.loads(html.unescape(peer))) == 2

    short = draw(series, market, ["peer-0"], start_date=date(2026, 11, 11))
    assert 'data-series-key="peer-0"' in short and 'data-series-key="peer-1"' not in short
    assert "2026-08-18" not in short and "2026/11/19 – 2026/12/11" in short
    season = draw(series, market, ["me"], highlight_key="me", start_date=date(2026, 10, 1))
    assert "2026/10/14 – 2026/12/11" in season and "2026-09-28" not in season
    month = draw(series, market, ["peer-0"], start_date=date(2026, 11, 1), include_previous_close=True)
    market_json = re.search(r'<path class="leaderboard-chart-market" data-ui-points="([^"]*)"', month)
    month_market = json.loads(html.unescape(market_json.group(1)))
    assert month_market[0]["date"] == "2026-12-11"
    assert month_market[0]["value"] == pytest.approx(-19)


def test_portfolio_chart_connects_verified_returns_with_two_solid_series():
    early = [(date(2026, 8, 18), 0), (date(2026, 8, 19), 1.25)]
    recent = [(date(2026, 12, 7), 0), (date(2026, 12, 11), 12.87)]
    gap = date(2026, 9, 1)
    days = sorted([day for day, _ in early + recent] + [gap])
    snapshots = [{"value": 1000, "date": day, "taiex": 100 + i} for i, day in enumerate(days)]
    markup = render_test_portfolio_chart(snapshots, requested_period="all", return_curve=recent,
                                         verified_segments=[early, recent])
    import re
    all_panel = markup.split('<section class="portfolio-trend-panel panel-all">', 1)[1].split('</section>', 1)[0]
    for kind in ("port-line", "market-layer market-line"):
        path = re.search(rf'<path class="{kind}" d="([^"]*)"', all_panel).group(1)
        assert path.count("M ") == 1 and path.count("L ") == 3
    assert '2026/08/18 → 2026/12/11' in all_panel
    assert 'data-date="2026/08/19" data-port="+1.25%"' in all_panel
    assert 'data-date="2026/12/07" data-port="+1.25%" data-market="+1.00%"' in all_panel
    assert 'data-date="2026/12/11" data-port="+14.28%" data-market="+1.98%"' in all_panel
    assert 'trend-gap' not in markup and 'stroke-dasharray' not in markup
    assert '虛線' not in all_panel and '相對大盤' not in all_panel
    assert all_panel.count('class="portfolio-trend-stat ') == 2
    assert '2026/09/01' not in all_panel
    assert '+14.28%' in all_panel
    assert 'data-tone="up"><span class="trend-relative-label"><span aria-hidden="true">↑</span> 超額報酬</span><strong>+12.30 <small>個百分點' in all_panel
    assert 'portfolio-history-summary' not in markup


@pytest.mark.parametrize(("index_close", "message"), [
    (110, 'data-tone="down"><span class="trend-relative-label"><span aria-hidden="true">↓</span> 落後加權</span><strong>5.00 <small>個百分點'),
    (105, '與加權指數持平'),
    (None, '相對報酬暫缺'),
])
def test_portfolio_relative_return_requires_same_date_index_close(index_close, message):
    snapshots = [{"date": d(1), "value": 1000, "taiex": 100},
                 {"date": d(2), "value": 1050, "taiex": index_close}]
    markup = render_test_portfolio_chart(snapshots, return_curve=[(d(1), 0), (d(2), 5)])
    assert message in markup


def test_leaderboard_benchmark_uses_the_members_actual_valuation_dates():
    source = Path("main.py").read_text(encoding="utf8")
    start = source.index("def leaderboard_aligned_benchmark(")
    end = source.index('\n@app.route("/web/leaderboard"', start)
    scope = {"math": math, "timedelta": timedelta}
    exec(compile(source[start:end], "main.py", "exec"), scope)
    compare = scope["leaderboard_aligned_benchmark"]
    render = scope["render_leaderboard_relative_return"]
    aug, sep, oct_, today = (date(2026, m, 1) for m in (8, 9, 10, 11))
    curve = [(sep, 0), (oct_, -10), (today, 5)]
    market = {aug: 0, sep: 20, oct_: 0, today: 10}
    long = compare(curve, market, "ret", 5, today, sep, today)
    assert long[0] == pytest.approx(-8.33333333)
    assert 'data-tone="up"' in render(long) and '+13.33' in render(long)
    short = compare(curve, market, "m30", 5, today, sep, today)
    assert short is None
    month = compare(curve, market, "month_ret", 100 * (105 / 90 - 1), today, sep, today)
    assert month[0] == pytest.approx(10)
    assert month[1] == 6.67
    season = compare(curve, market, "season_ret", 100 * (105 / 90 - 1), today, oct_, today)
    assert season == month
    assert compare(curve, {aug: 0, sep: 20, oct_: 0}, "ret", 5, today, sep, today) is None
    assert compare(curve, market, "ret", 7, today, sep, today) is None
    assert 'data-tone="down"' in render((10, -5)) and '落後加權' in render((10, -5))
    assert '與加權持平' in render((5, 0))


def test_leaderboard_route_registers_the_login_protected_page_handler():
    lines = Path("main.py").read_text(encoding="utf8").splitlines()
    route = '@app.route("/web/leaderboard", methods=["GET", "POST"])'
    assert lines.count(route) == 1
    index = lines.index(route)
    assert lines[index + 1:index + 3] == [
        "@web_login_required",
        "def web_leaderboard(uid):",
    ]
