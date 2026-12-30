"""通知中心「持股事件」：只收除權息，公司公告一律不進。"""
from datetime import date

import company_events as ce


def test_roc_dates():
    assert ce.roc_to_iso("1151218") == "2026-12-18"
    assert ce.roc_to_iso("115/12/21") == "2026-12-21"


def _ev(ident, kind, code="2330", day="2026-12-18", **more):
    return {"id": ident, "kind": kind, "code": code, "name": "台積電", "day": day, "title": "12/18 除息", **more}


def test_merge_only_adds_new_and_drops_old_and_announcements():
    store, added = ce.merge({}, [_ev("a", "exdiv")], date(2026, 12, 18), seen_at="2026-12-18T20:00")
    assert len(added) == 1
    assert ce.merge(store, [_ev("a", "exdiv")], date(2026, 12, 19))[1] == []
    store["events"]["m"] = _ev("m", "material")          # 舊快照裡留下的公告
    store["events"]["o"] = _ev("o", "exdiv", day="2026-10-01", notice_day="2026-10-01")
    store, _ = ce.merge(store, [], date(2026, 12, 19))
    assert list(store["events"]) == ["a"]


def test_events_for_codes_shows_only_exdividend():
    store = {"events": {
        "a": _ev("a", "exdiv", cash=6), "m": _ev("m", "material"), "c": _ev("c", "conference"),
        "x": _ev("x", "exdiv", code="2317")}}
    found = ce.events_for_codes(store, {"2330"}, date(2026, 12, 5))
    assert [e["id"] for e in found] == ["a"]
    notice = ce.notice_event(found[0])
    assert notice["title"] == "台積電 2330｜除權息" and notice["brief"] == "每股配 6 元"
