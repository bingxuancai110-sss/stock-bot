"""法人籌碼卡的融資券／大戶／外資小分頁：解析官方資料、走勢與畫面。"""
from datetime import date, datetime

import chip_data


def test_twse_margin_row_gives_balances_and_daily_change():
    payload = {"stat": "OK", "tables": [{"fields": ["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額",
                                                     "次一營業日限額", "買進", "賣出", "現券償還", "前日餘額", "今日餘額"],
                                          "data": [["2330", "台積電", "1", "1", "0", "20,000", "21,500", "0",
                                                    "0", "0", "0", "300", "250"]]}]}
    assert chip_data.parse_twse_margin(payload) == {"2330": [21500, 1500, 250, -50]}


def test_tpex_margin_and_qfii_use_named_columns():
    margin = {"tables": [{"fields": ["代號", "名稱", "前資餘額(張)", "資買", "資賣", "現償", "資餘額", "x",
                                      "前券餘額(張)", "券餘額"],
                          "data": [["6488", "環球晶", "1,000", "", "", "", "900", "", "10", "12"]]}]}
    assert chip_data.parse_tpex_margin(margin) == {"6488": [900, -100, 12, 2]}
    qfii = {"tables": [{"fields": ["排行", "代號", "名稱", "僑外資及陸資持股比率(E=C/A)"],
                        "data": [["1", "6488", "環球晶", "41.25%"]]}]}
    assert chip_data.parse_tpex_qfii(qfii) == {"6488": 41.25}


def test_twse_qfii_reads_top_level_fields():
    payload = {"stat": "OK", "fields": ["證券代號", "全體外資及陸資持股比率"], "data": [["2330", 72.31]]}
    assert chip_data.parse_twse_qfii(payload) == {"2330": 72.31}


def test_tdcc_keeps_level_15_and_total():
    text = ("\ufeff資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n"
            "20261218,2330  ,14,218,194978071,0.75\n"
            "20261218,2330  ,15,1467,21804756662,84.08\n"
            "20261218,2330  ,17,3397562,25932364970,100.00\n")
    assert chip_data.parse_tdcc(text) == ("20261218", {"2330": [84.08, 1467, 3397562]})


def test_expected_days_wait_for_evening_publication():
    store = chip_data.ChipStore(None, lambda k: {}, lambda *a: None, lambda: datetime(2026, 12, 18, 15, 0))
    assert store.expected_days()[0] == date(2026, 12, 17)
    store.now = lambda: datetime(2026, 12, 18, 22, 0)
    assert store.expected_days()[0] == date(2026, 12, 18)


def test_series_reads_saved_days_oldest_first_without_network():
    saved = {"chips_qfii:20261218": {"2330": 72.0}, "chips_qfii:20261217": {"2330": 71.5}}
    store = chip_data.ChipStore(None, lambda keys: {k: saved[k] for k in keys if k in saved}, lambda *a: None,
                                lambda: datetime(2026, 12, 19, 10, 0))
    store._ensure_worker = lambda: None
    assert store.series("qfii", "2330") == [(date(2026, 12, 17), 71.5), (date(2026, 12, 18), 72.0)]


def test_renders_ratio_and_tabs():
    margin = chip_data.render_margin([(date(2026, 12, 18), [20000, 500, 1000, -20])])
    assert "券資比" in margin and "5.00%" in margin
    tabs = chip_data.render_tabs("<div>法人</div>", "2330")
    assert tabs.count("data-lazy-src") == 2 and "/web/api/stock-chips?code=2330&amp;part=margin" not in tabs
    assert "/web/api/stock-chips?code=2330&part=margin" in tabs
    assert "下週起就能看到變化" in chip_data.render_tdcc([("20261218", [84.08, 1467, 3397562])])
