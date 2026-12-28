"""通知台只放重點：雷達弱訊號與同日重複股票不洗版；LINE 查詢回覆不轉送 App。"""
from pathlib import Path

from notification_center import focus_radar_feed, radar_stock_is_notable
from tests.main_function_loader import source

ROOT = Path(__file__).resolve().parents[1]


def _batch(day, at, rows):
    return (day, {"title": f"雷達新增 {len(rows)} 檔訊號", "detail": "相較上一批盤中雷達快照新增。",
                  "observed_at": at, "event_key": "radar_entered",
                  "evidence": {"codes": [r["code"] for r in rows]}, "stocks": rows})


STRONG = {"code": "1597", "name": "直得", "breakout": "破月高", "radar_state": "真正帶量突破", "vol_ratio": 2.2}
WEAK = {"code": "2884", "name": "玉山金", "radar_state": "價格強、量能普通", "vol_ratio": 0.23}
WEAK_HIGH_VOL = {"code": "2891", "name": "中信金", "radar_state": "價格轉弱、量能普通", "vol_ratio": 1.6}


def test_only_actionable_radar_signals_are_notable():
    assert radar_stock_is_notable(STRONG)
    assert radar_stock_is_notable({"code": "2520", "radar_state": "帶量上漲", "vol_ratio": 0.9})
    assert radar_stock_is_notable(WEAK_HIGH_VOL)
    assert radar_stock_is_notable({"code": "1", "breakout": "跌破月線", "vol_ratio": 0.2})
    assert not radar_stock_is_notable(WEAK)
    assert not radar_stock_is_notable({"code": "2049", "breakout": "破月高",
                                       "radar_state": "突破但量能普通", "vol_ratio": 0.19})
    # 舊資料沒有存型態明細時照留，不憑空刪掉
    assert radar_stock_is_notable({"code": "2330", "name": "台積電"})


def test_weak_batches_disappear_and_same_day_repeats_collapse():
    feed = [  # 新到舊
        _batch("2026-12-18", "12:05", [WEAK]),
        _batch("2026-12-18", "11:34", [STRONG, WEAK, WEAK_HIGH_VOL]),
        _batch("2026-12-18", "10:52", [STRONG]),
        _batch("2026-12-17", "13:00", [STRONG]),
        ("2026-12-17", {"title": "華城 出現破月高", "event_key": "breakout_1519", "evidence": {"code": "1519"}}),
    ]
    out = focus_radar_feed(feed)
    titles = [(day, e["title"], e["evidence"].get("codes")) for day, e in out]
    assert titles == [
        ("2026-12-18", "雷達新增 1 檔訊號", ["2891"]),
        ("2026-12-18", "雷達新增 1 檔訊號", ["1597"]),
        ("2026-12-17", "雷達新增 1 檔訊號", ["1597"]),
        ("2026-12-17", "華城 出現破月高", None),
    ]
    assert [r["code"] for r in out[0][1]["stocks"]] == ["2891"]


def test_radar_feed_is_focused_when_read():
    src = (ROOT / "notification_center.py").read_text(encoding="utf-8")
    assert "news + focus_radar_feed(events)" in src
    news = ("2026-12-29", {"event_key": "radar_entered", "title": "雷達新上榜 2 檔", "detail": "甲、乙", "evidence": {"codes": ["1111", "2222"]},
                           "stocks": [{"code": "1111", "name": "甲"}, {"code": "2222", "name": "乙"}]})
    from notification_center import radar_names
    assert radar_names(news[1]) == [("1111", "甲"), ("2222", "乙")]


def test_line_query_replies_go_to_line_not_the_app():
    src = source()
    assert "def _push_line_with_retry(user_id, message, max_attempts=3, reply=False):" in src
    assert "    if not reply:\n        try:\n            if _mirror_line_push_to_web" in src.replace("\r\n", "\n")
    assert src.count("_push_line_with_retry(user_id, message, reply=True)") == 2
    assert "_push_line_with_retry(user_id, error_message, reply=True)" in src
    assert "_push_line_with_retry(uid, msg, reply=True)" in src  # LINE 測試通知


def test_switches_are_drawn_so_site_styles_cannot_hide_state():
    src = source()
    assert src.count('class="push-switch-input" data-push-pref=') == 11
    css = (ROOT / "static" / "push-settings.css").read_text(encoding="utf-8")
    assert ".push-switch-input:checked + .push-switch{background:#34C759}" in css
    js = (ROOT / "static" / "push-settings.js").read_text(encoding="utf-8")
    assert "row.classList.toggle('is-on', !!el.checked)" in js


def _center(feeds, category="all"):
    from datetime import date
    from notification_center import render_center
    return render_center(category, feeds, today=date(2026, 12, 18))


def test_market_news_is_one_row_a_day_and_stays_out_of_the_bell():
    feeds = {"radar": [_batch("2026-12-18", "12:05", [STRONG]), _batch("2026-12-18", "11:34", [WEAK_HIGH_VOL]),
                       _batch("2026-12-17", "10:00", [STRONG])],
             "etf_reports": [("2026-12-18", {"event_key": "daily", "fund_count": 7, "funds": [{"code": "00981A", "name": "主動統一"}]})]}
    html = _center(feeds)
    today, yesterday = html.split("<h2>昨天</h2>")
    assert today.count('<article class="notice-row"') == yesterday.count('<article class="notice-row"') == 1
    assert "雷達 2 檔新上榜、ETF 日報 7 檔有異動" in today and "view=reports&amp;date=2026-12-18" in today
    assert 'data-notice-ids=""' in html and "data-notice-id=" not in html


def test_own_notices_come_first_and_many_of_a_kind_share_a_row():
    def event(n):
        return ("2026-12-18", {"title": f"測試{n} 2330", "badge": "重大訊息", "headline": f"測試{n} 要減資", "brief": f"減資 {n}%", "detail": f"內容{n}", "event_key": str(n), "evidence": {"code": "2330"}})
    html = _center({"holding_events": [event(n) for n in range(5)], "radar": [_batch("2026-12-18", "12:05", [STRONG])]})
    assert html.count('<article class="notice-row"') == 2
    assert html.index("持股事件 5 則") < html.index("市場動態") and "減資 4%" in html
    assert len(html.split('data-notice-ids="', 1)[1].split('"', 1)[0].split()) == 5
    assert _center({"holding_events": [event(1), event(2)]}).count('<article class="notice-row"') == 2


def test_old_days_fold_away_and_retired_kinds_show_everything():
    feeds = {"radar": [_batch(f"2026-12-{day}", "12:05", [STRONG]) for day in (18, 17, 16, 15, 14)]}
    recent, older = _center(feeds).split('<details class="notice-older">')
    assert recent.count("<h2>") == 3 and older.count("<h2>") == 2 and "更早 2 天" in older and "12/15 週二" in older
    for kind in ("blackhorse", "market", "nonsense"):
        assert "市場動態" in _center(feeds, kind) and "只看" not in _center(feeds, kind)
    assert "最近 14 天沒有通知。" in _center({})


def test_a_single_notice_opens_its_page_directly_and_etf_rows_say_which_way():
    etf = lambda code, name, up, down: ("2026-12-18", {"title": f"{name}持股異動", "event_key": code, "up": up, "down": down})
    html = _center({"etf_lookup": [etf("2330", "台積電", 3, 1)]})
    assert '<a class="nr-go"' in html and "台積電 多數 ETF 加碼" in html and "view=lookup&amp;q=2330" in html and "<details>" not in html
    html = _center({"etf_lookup": [etf("2330", "台積電", 3, 1), etf("2317", "鴻海", 0, 2)]})
    assert "加碼 台積電；減碼 鴻海" in html and html.count('class="nr-link"') == 2
    rank = {"short": {"rank": 3, "old_rank": 5, "status": "", "return_pct": 4.2, "previous_day": ""}}
    html = _center({"leaderboard": [("2026-12-18", {"title": "我的排名變動", "leaderboard": rank})]})
    assert "短線升到第 3 名" in html and "原本第 5 名，近 30 天報酬 +4.20%" in html and "/web/leaderboard?board=short" in html


def test_routine_announcements_wait_at_the_back_and_do_not_ring():
    from company_events import notice_event
    def event(n, title, **more):
        return ("2026-12-18", notice_event({"id": n, "code": "2330", "name": "台積電", "kind": "material", "day": "2026-12-18", "title": title, **more}))
    html = _center({"holding_events": [event("a", "代子公司公告取得機器設備"), event("b", "公告本公司董事會決議辦理現金增資"),
                                       event("c", "公告本公司對基金會捐贈"),
                                       event("d", "除息", kind="exdiv", day="2026-12-25", cash=6)]})
    assert html.index("台積電 要現金增資") < html.index("台積電 12/25 除息") < html.index("例行公告 2 則") and "每股配 6 元" in html
    assert len(html.split('data-notice-ids="', 1)[1].split('"', 1)[0].split()) == 2


def test_whats_coming_lists_own_dates_in_order():
    from datetime import date
    from company_events import upcoming
    store = {"events": {"a": {"kind": "conference", "code": "2382", "name": "廣達", "day": "2026-12-29", "time": "14:00"},
                        "b": {"kind": "conference", "code": "9999", "name": "別人的", "day": "2026-12-20"},
                        "c": {"kind": "conference", "code": "2382", "name": "廣達", "day": "2026-12-17"}}}
    schedule = [{"code": "2454", "name": "聯發科", "ex_date": "2026-12-19", "kind": "息", "cash": 29.0, "stock": 0.0},
                {"code": "2382", "name": "廣達", "ex_date": "2027-01-05", "kind": "息", "cash": 0.0, "stock": 0.0},
                {"code": "2382", "name": "廣達", "ex_date": "2027-06-30", "kind": "息", "cash": 9.0, "stock": 0.0}]
    rows = upcoming(store, schedule, {"2454": 20, "2382": 0}, date(2026, 12, 18))
    assert [(day, name, what, detail) for day, name, what, detail, _code in rows] == [
        ("2026-12-19", "聯發科", "除息", "每股配 29 元，約領 580 元"), ("2026-12-29", "廣達", "法說會", "14:00 開始"),
        ("2027-01-05", "廣達", "除息", "配多少還沒公布")]
    html = _center({"ahead": rows})
    assert "接下來 3 件事<small>明天 聯發科 除息</small>" in html and "12/29<small>週二</small>" in html
    assert "接下來" not in _center({}) and "接下來" not in _center({"ahead": rows}, "radar")


def test_one_etf_is_not_called_most():
    html = _center({"etf_lookup": [("2026-12-18", {"title": "台達電持股異動", "event_key": "2308", "up": 1, "down": 0})]})
    assert "台達電 1 檔 ETF 加碼" in html and "多數" not in html
