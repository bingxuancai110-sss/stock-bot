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
    assert "events = focus_radar_feed(events)[:120]" in src


def test_line_query_replies_go_to_line_not_the_app():
    src = source()
    assert "def _push_line_with_retry(user_id, message, max_attempts=3, reply=False):" in src
    assert "    if not reply:\n        try:\n            if _mirror_line_push_to_web" in src.replace("\r\n", "\n")
    assert src.count("_push_line_with_retry(user_id, message, reply=True)") == 2
    assert "_push_line_with_retry(user_id, error_message, reply=True)" in src
    assert "_completed_live_scan=True), reply=True)" in src
    assert "_push_line_with_retry(uid, msg, reply=True)" in src  # LINE 測試通知


def test_switches_are_drawn_so_site_styles_cannot_hide_state():
    src = source()
    assert src.count('class="push-switch-input" data-push-pref=') == 10
    css = (ROOT / "static" / "push-settings.css").read_text(encoding="utf-8")
    assert ".push-switch-input:checked + .push-switch{background:#34C759}" in css
    js = (ROOT / "static" / "push-settings.js").read_text(encoding="utf-8")
    assert "row.classList.toggle('is-on', !!el.checked)" in js


def test_notices_are_one_line_rows_and_a_days_radar_batches_share_one():
    from datetime import datetime, timedelta, timezone
    from notification_center import render_panel
    tz = timezone(timedelta(hours=8))

    def batch(day, hour, code):
        return (day, "radar", {"event_key": "radar_entered", "title": f"雷達新增 {code}",
                               "observed_at": datetime(2026, 12, int(day[-2:]), hour, 5, tzinfo=tz).isoformat(),
                               "evidence": {"codes": [code]},
                               "stocks": [{"code": code, "name": "測試", "pct": 1.5, "breakout": "帶量上攻"}]})
    events = [batch("2026-12-18", 12, "2330"), batch("2026-12-18", 11, "2454"), batch("2026-12-17", 10, "2317")]
    html = render_panel("all", events, {"all": "全部", "radar": "雷達"}, [], 1, True)
    today, older = html.split("<h2>2026-12-17", 1)
    # One row per notice, like a phone's notification list; details open on tap.
    assert today.count('<article class="notice-row"') == 1 and "盤中雷達新增訊號（2 批）" in today
    assert '<span class="nr-line">2 檔：測試、測試</span>' in today and "<time>12:05</time>" in today
    assert "12:05 · 漲跌 +1.50%" in today and "<details><summary>" in today
    assert older.count('<article class="notice-row"') == 1 and "notice-day" not in html
