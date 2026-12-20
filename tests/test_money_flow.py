import money_flow as mf

BFI = {"stat": "OK", "data": [
    ["自營商(自行買賣)", "1", "1", "2,938,250,823"], ["自營商(避險)", "1", "1", "-1,156,898,395"],
    ["投信", "1", "1", "-1,082,472,535"], ["外資及陸資(不含外資自營商)", "1", "1", "20,770,858,207"],
    ["外資自營商", "0", "0", "0"], ["合計", "1", "1", "21,469,738,100"]]}


def test_institutions_in_billions_and_dealer_summed():
    out = mf.parse_institutions(BFI)
    assert round(out["foreign"], 2) == 207.71 and round(out["trust"], 2) == -10.82
    assert round(out["dealer"], 2) == 17.81 and round(out["total"], 2) == 214.70


def test_institutions_missing_or_not_ok():
    assert mf.parse_institutions({"stat": "很抱歉，沒有符合條件的資料!"}) is None
    assert mf.parse_institutions(None) is None
    assert mf.parse_institutions({"stat": "OK", "data": [["投信", "1", "1", "5"]]}) is None


def test_market_days_and_margin():
    pay = {"data": [["115/12/18", "12,910,292,120", "1,059,704,025,774", "4,499,221", "38,437.38", "170.15"],
                    ["115/12/17", "1", "764,865,442,642", "1", "38,267.23", "1"]]}
    days = mf.parse_market_days(pay)
    assert [d.isoformat() for d, _a, _i in days] == ["2026-12-17", "2026-12-18"]
    assert round(days[1][1], 1) == 10597.0 and days[1][2] == 38437.38
    margin = {"stat": "OK", "tables": [{"data": [["融資(交易單位)", "1", "1", "1", "1", "8,473,853"],
                                                  ["融資金額(仟元)", "1", "1", "1", "424,526,530", "421,964,389"]]}]}
    assert round(mf.parse_margin_amount(margin), 1) == 4219.6
    assert mf.parse_margin_amount({"stat": "no"}) is None
