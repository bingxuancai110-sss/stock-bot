"""月營收：官方來源少一個時不能把那個市場整批弄丟；開頁也不該每十分鐘重等官方一次。"""
import datetime as dt
import time

from main_function_loader import functions_tree

NAMES = {"fetch_monthly_revenue", "_fill_missing_revenue", "_load_shared_monthly_revenue", "_normalize_revenue_period", "_revenue_period_label"}


def _load(day=22, rows=None, history=None, shared=None):
    import re
    saved, calls = {}, []

    def bulk(urls, timeout):
        calls.append(urls)
        return {url: rows for url in urls if rows and url.endswith("_L")}
    ns = {"re": re, "time": time, "taiwan_today": lambda: dt.date(2026, 12, day), "TWSE_BASE": "twse", "TPEX_BASE": "tpex",
          "REVENUE_CACHE_CHECK_SECONDS": 600, "REVENUE_COMPLETE": 0.8, "_revenue_cache": {"period": None, "data": {}, "checked_at": 0},
          "fetch_json_bulk": bulk, "_pick": lambda row, *keys: next((row[k] for k in keys if row.get(k)), ""),
          "_load_latest_revenue_history": lambda: history or ({}, None), "_load_shared_data_snapshot": lambda key: shared,
          "save_revenue_history": lambda *a: None, "_save_shared_data_snapshot": lambda key, data, **kw: saved.update(data=data, **kw)}
    exec(compile(functions_tree(NAMES), "main.py", "exec"), ns)
    return ns, saved, calls


ROWS = [{"資料年月": "11511", "公司代號": "2330", "營業收入-去年同月增減(%)": "30", "累計營業收入-前期比較增減(%)": "25"}]
OLD = {"2330": {"cum_yoy_pct": 1.0}, "6488": {"cum_yoy_pct": 8.0}}


def test_companies_missing_from_a_failed_source_are_kept_from_the_same_month():
    ns, saved, _calls = _load(rows=ROWS, history=(OLD, "11511"))
    data = ns["fetch_monthly_revenue"](force_refresh=True)
    assert data["6488"]["cum_yoy_pct"] == 8.0 and data["2330"]["cum_yoy_pct"] == 25.0
    assert set(saved["data"]) == {"2330", "6488"} and saved["source_meta"]["filled"]


def test_last_month_is_never_mixed_in():
    ns, _saved, _calls = _load(rows=ROWS + [{**ROWS[0], "公司代號": "1101"}], history=(OLD, "11510"))
    assert set(ns["fetch_monthly_revenue"](force_refresh=True)) == {"2330", "1101"}


def test_incomplete_saved_copy_is_filled_when_read():
    shared = {"payload": {"2330": {"cum_yoy_pct": 25.0}}, "source_meta": {"period": "11511"}, "data_date": None}
    for homepage in (True, False):
        ns, _saved, calls = _load(history=(OLD, "11511"), shared=shared)
        assert set(ns["fetch_monthly_revenue"](homepage=homepage)) == {"2330", "6488"} and not calls


def test_only_the_release_window_asks_again_after_ten_minutes():
    for day, asked in ((22, 0), (10, 1)):
        ns, _saved, calls = _load(day=day, rows=ROWS, history=(OLD, "11511"))
        ns["_revenue_cache"].update(data=OLD, period="11511", checked_at=time.time() - 1200)
        ns["fetch_monthly_revenue"]()
        assert len(calls) == asked


def test_first_few_companies_do_not_replace_last_month_everywhere():
    """2027/1/1 晚上：12 月只有 1 家公布，全站卻只剩那 1 家。"""
    full = {str(n): {"cum_yoy_pct": 1.0} for n in range(100)}
    ns, saved, _calls = _load(rows=ROWS, history=(full, "11510"))
    assert ns["fetch_monthly_revenue"](force_refresh=True) is full
    assert not saved and ns["_revenue_cache"]["period"] == "11510"
    shared = {"payload": {"2330": {"cum_yoy_pct": 25.0}}, "source_meta": {"period": "11511", "filled": True}, "data_date": None}
    ns, _saved, _calls = _load(history=(full, "11510"), shared=shared)
    assert ns["fetch_monthly_revenue"](homepage=True) is full
