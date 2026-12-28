"""操作日報清單頁和單檔基金的日報分頁。"""

import pytest

from active_etf_tracker import holding_changes
from etf_daily_report import render_fund_report, render_reports, trade_size


def _row(code, name, shares, weight):
    return {"code": code, "name": name, "shares": shares, "weight": weight}


PRIOR = {"2330": _row("2330", "台積電", 100_000, 10.0), "2454": _row("2454", "聯發科", 50_000, 5.0),
         "2603": _row("2603", "長榮", 20_000, 2.0), "2881": _row("2881", "富邦金", 9_000, 1.0)}
CURRENT = {"2330": _row("2330", "台積電", 125_000, 12.0), "2454": _row("2454", "聯發科", 40_000, 4.2),
           "2345": _row("2345", "智邦", 3_000, 1.5), "2881": _row("2881", "富邦金", 9_000, 1.1)}
DATA = {"products": {"00981A": {"name": "主動<測試>", "kind": "台股"}, "00401A": {"name": "還沒公布", "kind": "台股"}}}


def _audit(current=CURRENT, prior=PRIOR):
    return {"00981A": {"changes": 4, "current": {"day": "2026-12-28"}, "unit": "shares",
                       "current_rows": current, "prior_rows": prior}}


def test_trade_size_measures_the_shares_traded_not_the_weight_drift():
    sizes = {row["name"]: trade_size(row) for row in holding_changes({"rows": PRIOR}, {"rows": CURRENT})}
    assert sizes == pytest.approx({"台積電": 12 * 25 / 125, "聯發科": 5 * .2, "智邦": 1.5, "長榮": 2.0})
    assert trade_size({"status": "減碼", "weight": 3, "weight_diff": None, "pct": -10}) is None


def test_report_list_sums_buys_and_sells_and_flags_funds_still_missing():
    html = render_reports(DATA, _audit(), "2026-12-28", "2026-12-24")
    assert "1 檔基金有動作" in html and "買進 <b>2</b> 筆" in html and "賣出 <b>2</b> 筆" in html
    assert "台股型 1／2 檔已公布" in html and "還有 1 檔" in html
    assert "買最多 台積電・賣最多 長榮" in html and "主動&lt;測試&gt;" in html
    assert "12/28 持股和 12/24 比" in html and html.count("data-etf-change=") == 4
    assert "+25 張</span>" in html and "富邦金" not in html
    assert html.count("<div") == html.count("</div>")


def test_report_list_without_reports_says_so():
    html = render_reports(DATA, {}, "2026-12-28", "2026-12-24")
    assert "還沒有異動" in html and "台股型 0／2 檔已公布" in html and "dr-mix" not in html


def test_fund_report_tells_no_trades_apart_from_missing_disclosure():
    options = dict(bonded=False, disclosure="")
    same = render_fund_report({}, "00981A", "2026-12-28", "2026-12-24", [], comparable=True, **options)
    missing = render_fund_report({}, "00981A", None, None, [], comparable=False, **options)
    assert "0 筆異動" in same and "沒有買賣" in same
    assert "待比對" in missing and "還沒到齊" in missing and missing.count("disabled") == 4
