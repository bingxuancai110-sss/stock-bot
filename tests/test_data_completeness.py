"""資料不齊時的補救：上櫃法人第二來源、選股紀錄日期、日線漏一天、記憶體量法。"""
import datetime as dt
import math
import re
import time
from unittest.mock import Mock, mock_open, patch

from main_function_loader import functions_tree

TW = dt.timezone(dt.timedelta(hours=8))


def scope(*names, **extra):
    ns = {"timedelta": dt.timedelta, "date": dt.date, "datetime": dt.datetime, "TW_TZ": TW,
          "is_twse_trading_day": lambda day: day.weekday() < 5, **extra}
    exec(compile(functions_tree(set(names)), "main.py", "exec"), ns)
    return ns


def tpex_row(code, foreign, dealer_foreign, trust, dealer, total):
    row = ["0"] * 24
    row[0], row[1] = code, "名"
    row[4], row[7], row[13], row[22], row[23] = (f"{v:,}" for v in (foreign, dealer_foreign, trust, dealer, total))
    return row


def tpex_scope(payload):
    return scope("_fetch_tpex_institutional_for_date", "_is_warrant_code",
                 requests=Mock(get=Mock(return_value=Mock(json=lambda: payload))), shares_to_lots=lambda v: round(v / 1000))


def test_dated_tpex_source_maps_the_same_columns_as_openapi():
    fields = ["代號"] + ["x"] * 22 + ["三大法人買賣超股數合計"]
    rows = [tpex_row("6488", -1501852, 0, 154000, -442146, -1789998), tpex_row("701234", 1, 1, 1, 1, 1)]
    ns = tpex_scope({"date": "20261222", "tables": [{"fields": fields, "data": rows}]})
    assert ns["_fetch_tpex_institutional_for_date"]("20261222") == {
        "6488": {"name": "名", "foreign_net_lots": -1502, "trust_net_lots": 154, "dealer_net_lots": -442, "total_net_lots": -1790}}


def test_dated_tpex_source_refuses_other_days_and_changed_layout():
    fields = ["代號"] + ["x"] * 22 + ["三大法人買賣超股數合計"]
    rows = [tpex_row("6488", 1, 1, 1, 1, 1)]
    assert tpex_scope({"date": "20261221", "tables": [{"fields": fields, "data": rows}]})["_fetch_tpex_institutional_for_date"]("20261222") is None
    assert tpex_scope({"date": "20261222", "tables": [{"fields": fields[:-1], "data": rows}]})["_fetch_tpex_institutional_for_date"]("20261222") is None


def test_missing_otc_is_filled_only_after_listed_arrives():
    def run(counts, data):
        saved, counts = [], iter(counts)
        ns = scope("_fill_missing_otc", _otc_institutional_rows=lambda day: next(counts), fetch_tpex_for_day=lambda day: data,
                   save_t86_history=lambda day, rows: saved.append(day), _t86_cache={"cache_date": "x"},
                   _start_chips_background_refresh=Mock(), _start_turning_background_refresh=Mock())
        return ns["_fill_missing_otc"](dt.date(2026, 12, 22)), saved, ns["_t86_cache"]["cache_date"]
    assert run([(0, 0)], {}) == (False, [], "x")
    assert run([(1044, 736)], {}) == (True, [], "x")
    assert run([(1044, 0)], None) == (False, [], "x")
    assert run([(1044, 0), (1044, 736)], {"6488": {}}) == (True, ["20261222"], None)


def picks_scope(snapshot, existing=False, mode="blackhorse"):
    saved = []
    ns = scope("_record_closing_picks", "_ranked_picks", "_radar_rule_picks", "as_taiwan_datetime",
               timezone=dt.timezone, math=math,
               _load_persisted_screener_snapshot=lambda mode: snapshot, _has_picks=lambda mode, day: existing,
               save_picks=lambda mode, rows, pick_date: saved.append((pick_date, [r["code"] for r in rows])) or len(rows))
    return ns["_record_closing_picks"](mode), saved


def test_radar_records_new_highs_with_small_volume_and_gain():
    base = {"breakout": "破月高", "pct": 1.5, "vol_ratio": 1.1, "turnover": 3, "score": 10}
    rows = [dict(base, code="1111"), dict(base, code="2222", turnover=9, breakout="季線新高"),
            dict(base, code="3333", pct=3.0), dict(base, code="4444", vol_ratio=1.5),
            dict(base, code="5555", breakout=""), dict(base, code="6666", pct=0, score=99),
            dict(base, code="7777", vol_ratio=None)]
    friday = dt.date(2026, 12, 18)
    snap = {"rows": rows, "source_date": friday, "computed_at": dt.datetime(2026, 12, 18, 16, 47, tzinfo=TW)}
    assert picks_scope(snap, mode="radar") == (True, [(friday, ["2222", "1111"])])
    assert picks_scope(dict(snap, rows=rows[2:]), mode="radar") == (True, [])


def test_picks_use_highest_scores_and_the_data_day():
    rows = [{"code": "2330", "score": 15}, {"code": "2379", "score": 69}, {"code": "6285", "score": 66, "vol_ratio": 3}]
    friday = dt.date(2026, 12, 18)
    closing = dt.datetime(2026, 12, 18, 16, 47, tzinfo=TW)
    assert picks_scope({"rows": rows, "source_date": friday, "computed_at": closing}) == (True, [(friday, ["2379", "6285", "2330"])])
    assert picks_scope({"rows": rows, "source_date": friday, "computed_at": closing}, existing=True) == (True, [])
    # 盤中算的、或隔天盤中重算的，都不是那天的收盤名單
    for computed in (closing.replace(hour=11), dt.datetime(2026, 12, 21, 10, 0, tzinfo=TW)):
        assert picks_scope({"rows": rows, "source_date": friday, "computed_at": computed}) == (False, [])
    assert picks_scope(None) == (False, [])


def test_weekend_records_fold_into_the_trading_day_once():
    fold = scope("_fold_closed_day_picks")["_fold_closed_day_picks"]
    pick = lambda day, code: {"date": dt.date(2026, 12, day), "code": code, "rank": 1}
    assert [(p["date"].day, p["code"]) for p in fold([pick(12, "A"), pick(11, "B"), pick(5, "C")])] == [(11, "B"), (4, "C")]


def test_quote_does_not_compare_with_an_older_close_when_a_bar_is_missing():
    stamp = lambda day: int(dt.datetime(2026, 12, day, 9, tzinfo=TW).timestamp())
    def quote(closes, pct=-2.899):
        payload = {"chart": {"result": [{"meta": {"regularMarketPrice": 90.45, "regularMarketChangePercent": pct,
                                                  "exchangeTimezoneName": "Asia/Taipei", "regularMarketTime": stamp(22)},
                   "timestamp": [stamp(d) for d, _ in closes], "indicators": {"quote": [{"close": [c for _, c in closes]}]}}]}}
        ns = scope("fetch_quote", "_skips_trading_day", "_yahoo_reported_previous", timezone=dt.timezone,
                   requests=Mock(get=Mock(return_value=Mock(json=lambda: payload))), _QUOTE_OBSERVED_AT={}, _QUOTE_DATES={})
        return round(ns["fetch_quote"]("0050.TW")[1], 2)
    assert quote([(18, 90.0), (21, None), (22, 90.45)]) == -2.9
    assert quote([(18, 90.0), (22, 90.45)]) == -2.9
    assert quote([(18, 90.0), (21, 93.0), (22, 90.45)], pct=5) == -2.74  # 日線完整就照日線


def test_us_quote_uses_yahoo_change_when_a_weekday_bar_is_missing():
    """2026/12/24 早報：Yahoo 缺 12/22 那根，費半 +1.7% 被算成 -2.9%。"""
    stamp = lambda day: int(dt.datetime(2026, 12, day, 15, tzinfo=dt.timezone.utc).timestamp())
    def quote(closes, pct=1.745, last=23):
        payload = {"chart": {"result": [{"meta": {"regularMarketPrice": 9831.265, "regularMarketChangePercent": pct,
                                                  "exchangeTimezoneName": "America/New_York", "regularMarketTime": stamp(last)},
                   "timestamp": [stamp(d) for d, _ in closes], "indicators": {"quote": [{"close": [c for _, c in closes]}]}}]}}
        ns = scope("fetch_quote", "_skips_trading_day", "_yahoo_reported_previous", timezone=dt.timezone,
                   requests=Mock(get=Mock(return_value=Mock(json=lambda: payload))), _QUOTE_OBSERVED_AT={}, _QUOTE_DATES={})
        return round(ns["fetch_quote"]("^SOX")[1], 2)
    assert quote([(21, 10125.62), (22, None), (23, 9831.265)]) == 1.75
    assert quote([(21, 10125.62), (22, 9662.635), (23, 9831.265)], pct=9) == 1.75  # 日線完整就照日線
    assert quote([(18, 10125.62), (21, 9831.265)], pct=9, last=21) == -2.91  # 週末不算漏


def test_memory_guard_leaves_out_every_reclaimable_page_but_keeps_mapped_code(capsys):
    mb = 1024 ** 2
    stat = f"anon {230 * mb}\nfile_mapped {40 * mb}\ninactive_file {20 * mb}\nactive_file {120 * mb}\nslab_reclaimable {10 * mb}\n"
    files = {"/sys/fs/cgroup/memory.current": str(420 * mb), "/sys/fs/cgroup/memory.stat": stat}

    def fake_open(path, *a, **k):
        if path not in files:
            raise OSError(path)
        return mock_open(read_data=files[path])()

    ns = scope("_background_work_memory_safe", _current_process_rss_bytes=lambda: 270 * mb, RENDER_MEMORY_LIMIT_MB=512,
               _reclaim_market_scan_memory=lambda: False)
    with patch("builtins.open", fake_open):  # 420 − 20 − (120−40) − 10 = 310
        assert ns["_background_work_memory_safe"](reserve_mb=200)
        assert not ns["_background_work_memory_safe"](reserve_mb=205, label="法人")
    # 略過時要看得出是誰被擋、本程序和整個容器各用多少
    assert "略過 法人：本程序 270、容器 420（可回收 110）、採計 310、門檻 307 MiB" in capsys.readouterr().out


def test_stock_page_says_how_old_institutional_data_is():
    ns = scope("_stale_inst_day", re=re, taiwan_now=lambda: dt.datetime(2026, 12, 22, 18, 0))
    stale = ns["_stale_inst_day"]
    assert stale([("2026-12-21", 1)], [("20261222", 90)]) == "12/21"
    assert stale([("2026-12-22", 1)], [("20261222", 90)]) == ""
    assert stale([], [("20261222", 90)]) == ""
    ns["taiwan_now"] = lambda: dt.datetime(2026, 12, 22, 11, 0)
    assert stale([("2026-12-21", 1)], [("20261222", 90)]) == ""


def test_gap_note_only_when_otc_or_today_is_missing():
    state = {"now": dt.datetime(2026, 12, 22, 18, 0), "latest": dt.date(2026, 12, 22), "rows": (1080, 0)}
    ns = scope("_institutional_gap_note", time=time, _INST_GAP={"at": 0.0, "note": ""}, taiwan_now=lambda: state["now"],
               _latest_inst_history_date=lambda: state["latest"], _otc_institutional_rows=lambda day: state["rows"])

    def note():
        ns["_INST_GAP"]["at"] = 0.0
        return ns["_institutional_gap_note"]()
    assert "上櫃股票 12/22" in note()
    state["rows"] = (1080, 740)
    assert note() == ""
    state["latest"] = dt.date(2026, 12, 21)
    assert "今天的法人還沒到" in note()
    state["now"] = dt.datetime(2026, 12, 22, 15, 0)
    assert note() == ""
