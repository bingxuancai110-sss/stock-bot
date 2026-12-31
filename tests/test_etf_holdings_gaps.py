"""主動 ETF 持股抓漏：撞號代號、MoneyDJ 備用來源、落後提醒。"""
from datetime import date

import requests

import etf_issuer_holdings as h
from active_etf_tracker import stale_holdings

SAN_ES, SAN_FR = h.ticker_key("SAN", "BANCO SANTANDER"), h.ticker_key("SAN", "SANOFI")


def snap(entries, day="2026-12-30"):
    return h.normalize("https://am.jpmorgan.com/x", day, entries, shared_tickers=True)


def test_shared_tickers_are_kept_apart():
    result = snap([("SAN", "BANCO SANTANDER", "10", "30"), ("SAN", "SANOFI", "20", "30")])
    assert set(result["rows"]) == {SAN_ES, SAN_FR}
    assert {row["display_code"] for row in result["rows"].values()} == {"SAN"}


def test_true_duplicates_still_reject_the_disclosure():
    assert snap([("SAN", "SANOFI", "10", "30"), ("SAN", "SANOFI", "20", "30")]) is None
    assert h.normalize("x", "2026-12-30", [("SAN", "A", "10", "30"), ("SAN", "B", "20", "30")]) is None


def test_ids_stay_stable_when_the_twin_comes_and_goes():
    alone = snap([("SAN", "BANCO SANTANDER", "10", "60")], "2026-12-29")
    both = h.align_shared_tickers(snap([("SAN", "BANCO SANTANDER", "10", "30"), ("SAN", "SANOFI", "20", "30")]), alone)
    assert set(both["rows"]) == {"SAN", SAN_FR}
    again = h.align_shared_tickers(snap([("SAN", "BANCO SANTANDER", "10", "60")], "2026-12-31"), both)
    assert set(again["rows"]) == {"SAN"}


def moneydj(day="2026/12/31", extra=""):
    row = ('<tr class="even"><td class="col05"><a href="#">{}</a></td>'
           '<td class="col06">{}</td><td class="col07">{}</td></tr>')
    return ('<div>主動國泰動能高息(00400A.TW)-全部持股<div>資料日期：' + day + '</div></div>'
            '<table id="x_MainContent_stable3"><thead><tr><th>個股名稱</th></tr></thead><tbody>'
            + row.format("台積電(2330.TW)", "60.5", "1,316,000")
            + row.format("Fujishoji(6257.JP)", "20", "1,249,000")
            + row.format("台指期貨 2027/01(FITXN01.TF)", "4.88", "15") + extra + '</tbody></table>')


def test_moneydj_reads_every_row_and_ignores_futures():
    result = h.parse_moneydj(moneydj(), h.MONEYDJ + "00400A.TW", "00400A", date(2026, 12, 31))
    assert result["day"] == "2026-12-31" and set(result["rows"]) == {"2330", "6257"}
    assert result["rows"]["2330"]["shares"] == 1_316_000
    previous = {"rows": {"6257": {"name": "矽格"}}}
    assert h.align_shared_tickers(result, previous)["rows"]["6257"]["name"] == "矽格"
    assert h.holdings_source_label(result["source"]) == "公開持股彙整"


def test_moneydj_rejects_unreadable_rows_and_future_dates():
    today = date(2026, 12, 31)
    assert h.parse_moneydj(moneydj(extra="<tr><td>?</td></tr>"), "x", "00400A", today) is None
    assert h.parse_moneydj(moneydj("2027/01/04"), "x", "00400A", today) is None
    assert h.parse_moneydj(moneydj(), "x", "00996A", today) is None


def test_blocked_official_and_stale_aggregator_fall_through_to_moneydj(monkeypatch, capsys):
    def refuse(*args, **kwargs):
        raise requests.HTTPError("403")

    today = date(2026, 12, 31)
    monkeypatch.setitem(h.READERS, "國泰", refuse)
    monkeypatch.setattr(h, "read_public_holdings", lambda code, day: {"day": "2026-12-18", "source": h.PUBLIC_HOLDINGS})
    monkeypatch.setattr(h, "read_moneydj", lambda code, day: {"day": "2026-12-31", "source": h.MONEYDJ})
    assert h.fetch_issuer("00400A", "主動國泰動能高息", today)["day"] == "2026-12-31"
    assert "投信官網讀取失敗" in capsys.readouterr().out


def test_stale_codes():
    products = {"00400A": {"kind": "台股"}, "00401A": {"kind": "台股"}, "00402A": {"kind": "海外股票"},
                "00422A": {"kind": "海外股票", "listed": "2026-12-09"}, "00999A": {"kind": "台股", "listed": "2026-12-30"}}
    dates = {"00400A": "2026-12-18", "00401A": "2026-12-30", "00402A": "2026-12-28"}
    assert stale_holdings(products, dates, "2026-12-31", "2026-12-30") == {"00400A": "2026-12-18", "00422A": None}
