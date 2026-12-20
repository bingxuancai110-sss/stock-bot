from datetime import date

import exright_auto as ea
import split_auto as sa

ETF = {"fields": ["停止買賣日期", "ETF代號", "名稱", "分割(反分割)", "恢復買賣日期", "分割(反分割)比率", "參考價試算", "恢復買賣參考價"],
       "data": [["115/12/02", "0053", "元大科技市值", "分割", "115/12/08", "8.00000000", "", ""],
                ["115/12/02", "00676R", "反1", "反分割", "115/12/20", "0.12500000", "", ""]]}
PAR = {"fields": ["停止買賣日期", "股票代號", "名稱", "恢復買賣日期", "變更股票面額換股率", "變更前面額", "變更後面額"],
       "data": [["115/08/27", "6949", "沛爾生醫-創", "115/09/07", "20.00000000", "10.00", "0.50"]]}


def test_parse_etf_and_par_use_official_ratio_and_roc_dates():
    etf = sa.parse_etf(ETF)
    assert (etf[0]["code"], etf[0]["ex_date"], etf[0]["ratio"], etf[0]["kind"]) == ("0053", "2026-12-08", 8.0, "分割")
    assert etf[1]["kind"] == "反分割" and etf[1]["ratio"] == 0.125
    par = sa.parse_par(PAR)
    assert (par[0]["code"], par[0]["ex_date"], par[0]["ratio"], par[0]["kind"]) == ("6949", "2026-09-07", 20.0, "變更面額")
    assert sa.parse_etf({"fields": ["x"], "data": [[1]]}) == []  # 欄位對不上就不處理


def test_remember_due_window_and_first_seen():
    events = sa.parse_etf(ETF)
    store, changed = sa.remember({}, events, "2026-12-07T09:00")
    assert changed
    assert [e["code"] for e in sa.due(store, date(2026, 12, 8))] == ["0053"]
    late, _ = sa.remember({}, events, "2026-12-09T09:00")  # 事件日後才看到：不補做
    assert sa.due(late, date(2026, 12, 9)) == []
    assert sa.due(store, date(2026, 12, 17)) == []  # 0053 已超過 7 天不做，反分割還沒到


def test_plan_lots_split_keeps_total_cost_and_skips_new_lots():
    plan, before, after = ea.plan_lots([(1, 1000, 40.0, "2026-01-01"), (2, 500, 50.0, "2026-12-09")],
                                       "2026-12-08", 8.0)
    assert (before, after) == (1000, 8000) and plan == [(1, 1000, 40.0, 8000, 5.0)]


def test_reverse_split_floors_and_refuses_to_zero_a_lot():
    plan, before, after = ea.plan_lots([(1, 1000, 40.0, None)], "2026-12-08", 0.125, allow_reverse=True)
    assert (before, after) == (1000, 125) and plan[0][3:] == (125, 320.0)
    assert ea.plan_lots([(1, 5, 40.0, None)], "2026-12-08", 0.125, allow_reverse=True)[0] == []
    assert ea.plan_lots([(1, 1000, 40.0, None)], "2026-12-08", 0.125)[0] == []  # 除權路徑不開反向
