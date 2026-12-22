"""公司動態與通知中心「持股事件」：解析、事件庫合併、只給自己的持股／自選股。"""
from datetime import date

import company_events as ce


def test_roc_dates():
    assert ce.roc_to_iso("1151218") == "2026-12-18"
    assert ce.roc_to_iso("115/12/21") == "2026-12-21"


def test_material_rows_flag_buyback_and_keep_time():
    rows = [{"發言日期": "1151218", "發言時間": "75742", "公司代號": "2330", "公司名稱": "台積電",
             "主旨 ": "公告本公司董事會決議買回庫藏股", "說明": "1.買回目的：轉讓員工"},
            {"發言日期": "1151218", "發言時間": "160000", "SecuritiesCompanyCode": "6488", "CompanyName": "環球晶",
             "主旨": "代子公司公告取得設備"}]
    out = ce.parse_material_rows(rows)
    assert out[0]["kind"] == "buyback" and out[0]["time"] == "07:57" and out[0]["day"] == "2026-12-18"
    assert out[1]["kind"] == "material" and out[1]["code"] == "6488"


def test_insider_rows_title_in_lots():
    out = ce.parse_insider_rows([{"出表日期": "1151218", "公司代號": "1711", "公司名稱": "永光", "申報人身分": "董事本人",
                                  "姓名": "王小明", "預定轉讓方式及股數-轉讓方式": "一般交易",
                                  "預定轉讓總股數-自有持股": "500000", "有效轉讓期間": "1151218~1160117"}])
    assert out[0]["title"] == "董事本人王小明 申報一般交易 500 張"
    assert "2027-01-17" in out[0]["detail"]


def test_conference_page_rows():
    page = ("<tr><td>1109</td><td>信大</td><td>115/12/18</td><td>14:30</td><td>證交所</td><td>營運概況</td></tr>"
            "<tr><th>公司代號</th></tr>")
    out = ce.parse_conference_page(page)
    assert len(out) == 1 and out[0]["title"] == "法說會 12/18 14:30" and out[0]["day"] == "2026-12-18"


def test_merge_only_adds_new_and_drops_old():
    ev = {"id": "a", "kind": "material", "code": "2330", "day": "2026-12-18", "title": "x"}
    store, added = ce.merge({}, [ev], date(2026, 12, 18), seen_at="2026-12-18T20:00")
    assert len(added) == 1
    store, added = ce.merge(store, [ev], date(2026, 12, 19))
    assert added == []
    old = {"id": "b", "kind": "material", "code": "2330", "day": "2026-10-01", "title": "old"}
    store, _ = ce.merge(store, [old], date(2026, 12, 19))
    assert "b" not in store["events"]


def test_events_for_codes_filters_user_codes_and_notice_format():
    store = {"events": {
        "a": {"id": "a", "kind": "conference", "code": "2330", "name": "台積電", "day": "2027-01-15",
              "notice_day": "2026-12-18", "title": "法說會 1/15 14:00", "detail": "台北", "seen": "2026-12-18T20:00"},
        "b": {"id": "b", "kind": "material", "code": "2317", "day": "2026-12-18", "notice_day": "2026-12-18",
              "title": "y"}}}
    found = ce.events_for_codes(store, {"2330"}, date(2026, 12, 5))
    assert [e["id"] for e in found] == ["a"]
    notice = ce.notice_event(found[0])
    assert notice["title"] == "台積電 2330｜法說會" and notice["badge"] == "法說會"


def test_pick_puts_upcoming_conference_before_recent_news():
    today = date(2026, 12, 19)
    conf = [{"id": "c", "kind": "conference", "code": "2330", "name": "台積電", "day": "2027-01-15",
             "time": "14:00", "title": "法說會 1/15 14:00", "detail": "台北"}]
    new = {"id": "m", "kind": "material", "code": "2330", "name": "台積電", "day": "2026-12-17",
           "time": "17:18", "title": "公告取得設備", "detail": ""}
    old = dict(new, id="o", day="2026-09-01")
    assert [(tag, e["id"]) for tag, e in ce.pick("2330", [old, new], conf, [], today)] == [("法說會", "c"), ("重訊", "m")]
    assert ce.pick("2330", [], [], [], today) == []
