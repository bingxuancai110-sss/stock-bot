"""少從 Supabase 重複下載：快照沒變不重傳、法人全市場共用一份、流量計數。"""
from datetime import date, datetime, timedelta, timezone

import db_usage
from inst_store import InstStore, MAX_AGE_SECONDS, PROBE_SECONDS
from main_function_loader import functions_tree
from snapshot_cache import SnapshotCache


class Snapshots:
    """假的 shared_data_snapshots：照版本決定要不要送內容，並記下送了幾次。"""
    def __init__(self):
        self.rows, self.sent = {}, []

    def put(self, key, version, text):
        self.rows[key] = (version, text)

    def execute(self, sql, params):
        assert "xmin" in sql
        self.out = []
        for key, seen in zip(*params):
            if key in self.rows:
                version, text = self.rows[key]
                if version != seen:
                    self.sent.append(key)
                self.out.append((key, date(2026, 12, 24), datetime(2026, 12, 24, tzinfo=timezone.utc), {},
                                 version, None if version == seen else text))

    def fetchall(self):
        return self.out


BIG = '{"名稱": "' + "台積電" * 1500 + '"}'


def test_unchanged_snapshot_is_not_sent_again_but_a_new_version_is():
    db, cache = Snapshots(), SnapshotCache(1 << 20)
    db.put("a", "1", BIG)
    first = cache.read(db, ["a", "missing"])
    assert set(first) == {"a"} and first["a"][2]["名稱"].startswith("台積電")
    first["a"][2]["名稱"] = "呼叫端改掉也不影響下一次"
    assert cache.read(db, ["a"])["a"][2]["名稱"].startswith("台積電")
    assert db.sent == ["a"]
    db.put("a", "2", '{"名稱": "新"}')
    assert cache.read(db, ["a"])["a"][2] == {"名稱": "新"}
    assert db.sent == ["a", "a"]


def test_snapshot_cache_stays_within_its_budget():
    import random
    rng = random.Random(1)
    db, cache = Snapshots(), SnapshotCache(40_000)
    for n in range(20):
        db.put(str(n), "1", '"' + "".join(rng.choice("0123456789abcdef") for _ in range(12_000)) + '"')
        cache.read(db, [str(n)])
    assert 0 < cache.size <= 40_000
    assert cache.size == sum(len(packed) for _version, packed in cache.held.values())
    assert "19" in cache.held and "0" not in cache.held


def _store():
    today = date(2026, 12, 24)
    clock = [0.0]
    asked = []
    table = [("2330", today - timedelta(days=n), "台積電", n, 1, 2, n + 3) for n in range(5)]

    def query(sql, params):
        if "COUNT(*)" in sql:
            asked.append("probe")
            return [(today, len(table))]
        asked.append("window" if "code ~" in sql else "day")
        return [row for row in table if row[1] >= params[0]] if "code ~" in sql else [row for row in table if row[1] == params[0]]

    return InstStore(query, lambda: today, lambda: clock[0]), table, asked, clock, today


def test_market_wide_institutional_rows_are_read_once_until_they_change():
    store, table, asked, clock, today = _store()
    assert store.window() == table and store.window(2) == table[:3]
    assert store.day(today) == table[:1] == store.day(store.latest_day())
    assert asked == ["probe", "window", "day"]
    clock[0] = PROBE_SECONDS + 1
    store.window()
    assert asked == ["probe", "window", "day", "probe"]  # 只多問一次日期與檔數


def test_institutional_rows_reload_after_a_save_a_new_row_or_too_long():
    store, table, asked, clock, today = _store()
    store.window()
    table[0] = ("2330", today, "台積電", 99, 1, 2, 102)
    store.changed()
    assert store.window()[0][3] == 99
    table.append(("2454", today, "聯發科", 1, 1, 1, 3))
    clock[0] += PROBE_SECONDS + 1
    assert len(store.window()) == 6
    clock[0] += MAX_AGE_SECONDS + 1
    asked.clear()
    store.window()
    assert "window" in asked


def test_saving_t86_marks_the_shared_rows_as_changed():
    source = functions_tree({"save_t86_history"})
    import ast
    text = ast.unparse(source)
    assert text.index("conn.commit()") < text.index("_INST_STORE.changed()")


def test_usage_labels_and_report_line():
    assert db_usage.label("SELECT x FROM unnest(%s) k JOIN shared_data_snapshots s ON 1", (["hot_rank_day:20261224"],)) \
        == "shared_data_snapshots:hot_rank_day:N"
    assert db_usage.label("WITH recent AS (SELECT 1) SELECT * FROM recent JOIN inst_history h ON 1") == "inst_history"
    assert db_usage.label(b"INSERT INTO inst_history VALUES (1)") == "inst_history"
    now = [0.0]
    meter = db_usage.Meter(lambda: now[0], 600)
    assert meter.add("SELECT 1 FROM inst_history", None, 3_000_000) is None
    now[0] = 600
    line = meter.add("SELECT 1", None, 100)
    assert "10分 3.00MB" in line and "inst_history 3.00MB/1次" in line
    assert meter.parts == {}


def test_measuring_never_breaks_a_query_when_the_host_has_no_tcp_info():
    assert db_usage.measured(object(), lambda: "結果", "SELECT 1", None) == "結果"


def test_notification_page_does_not_download_unchanged_company_events_again(monkeypatch):
    import notification_center
    db = Snapshots()
    db.put("company_events:v1", "1", BIG)
    monkeypatch.setattr(notification_center, "CACHE", SnapshotCache(1 << 20))
    for _open in range(3):
        assert notification_center._snapshot(db, "company_events:v1")["名稱"].startswith("台積電")
    assert db.sent == ["company_events:v1"]
    db.put("company_events:v1", "2", '{"名稱": "新公告"}')
    assert notification_center._snapshot(db, "company_events:v1") == {"名稱": "新公告"}
    assert notification_center._snapshot(db, "沒有這份") == {}


class Saved:
    """假的 shared_data_snapshots：照 SQL 有沒有限定日期決定送出哪些內容。"""
    def __init__(self, rows):
        self.rows, self.sent = rows, []

    def execute(self, sql, params):
        keys, _cutoff, *day = params
        assert ("data_date = %s" in sql) == bool(day)
        self.out = [(key, data_day, None, payload) for key, (data_day, payload) in self.rows.items()
                    if key in keys and (not day or data_day == day[0])]
        self.sent += [key for key, *_ in self.out]

    def fetchall(self):
        return self.out


def test_shadow_fund_downloads_the_daily_close_only_for_its_own_day():
    from shadow_fund_inputs import market_session, read_saved
    quote = {"close": 100, "pct": 1, "volume": 5, "turnover": 500, "issued_shares": 9,
             "close_is_final": True, "close_date": "2026-12-28"}
    db = Saved({"official_daily_close_quotes:twse": ("2026-12-28", {"day": "2026-12-28", "quotes": {"2330": quote}}),
                "shadow:verified-actions:2026-12-25": ("2026-12-25", {"stocks": {"2330": {"ratio": 2}}})})
    quotes, actions = market_session(db, "2026-12-25", None, {"2330"})
    assert quotes == {} and actions["stocks"] == {"2330": {"ratio": 2}}
    assert db.sent == ["shadow:verified-actions:2026-12-25"]
    assert market_session(db, "2026-12-28", None, {"2330"})[0] == {"2330": [1, 100, 5, 500, 9]}
    # 其他讀法（持股、配息、批次狀態）不限日期。
    assert read_saved(db, ["official_daily_close_quotes:twse"], None)["official_daily_close_quotes:twse"][0] == "2026-12-28"
