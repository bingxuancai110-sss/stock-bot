"""每頁都會讀配色；不能每次另開新 DB 連線（Render→Supabase 一次 2～3 秒）。"""
import re
import threading
import time
from pathlib import Path

from tests.main_function_loader import source


def _cached_store_class():
    src = source()
    block = re.search(r"(?ms)^class _CachedThemeStore:.*?(?=^def )", src)[0]
    ns = {"threading": threading, "time": time,
          "_WEB_UI_THEME_CACHE": {}, "_WEB_UI_THEME_CACHE_LOCK": threading.Lock(),
          "_WEB_UI_THEME_CACHE_SECONDS": 3600.0}
    exec(block, ns)
    return ns["_CachedThemeStore"]


class FakeStore:
    def __init__(self):
        self.reads, self.theme = 0, "mist"

    def read(self, uid):
        self.reads += 1
        return self.theme

    def save(self, uid, selected):
        self.theme = selected
        return selected


def test_theme_is_read_from_the_database_once_then_cached():
    inner = FakeStore()
    store = _cached_store_class()(inner)
    assert [store.read("u1") for _ in range(5)] == ["mist"] * 5
    assert inner.reads == 1


def test_saving_a_theme_updates_the_cache_immediately():
    inner = FakeStore()
    store = _cached_store_class()(inner)
    store.read("u1")
    assert store.save("u1", "paper") == "paper"
    assert store.read("u1") == "paper"
    assert inner.reads == 1


def test_theme_uses_the_shared_pool_not_a_new_connection():
    src = source()
    body = re.search(r"(?ms)^def _theme_preferences_store\(\):.*?(?=^def )", src)[0]
    assert "_CachedThemeStore(ThemeStore(get_db_connection, release_db_connection," in body
    assert "_taiex_reduction_connect" not in body


def test_page_open_activity_log_does_not_block_the_page():
    src = source()
    wrapper = re.search(r"(?ms)^def web_login_required\(view\):.*?(?=^def )", src)[0]
    assert 'record_activity_in_background(uid, feature, action="open", source="web")' in wrapper
    assert "record_activity(uid" not in wrapper
    assert "_ACTIVITY_EXECUTOR = ThreadPoolExecutor(max_workers=1" in src


def _parallel_pool_class(connect):
    import types
    import psycopg2.pool
    src = source()
    block = re.search(r"(?ms)^class _ParallelConnectPool\(.*?(?=^connection_pool = )", src)[0]
    ns = {"psycopg2": types.SimpleNamespace(pool=psycopg2.pool, connect=connect)}
    exec(block, ns)
    return ns["_ParallelConnectPool"]


class FakeConn:
    closed = 0

    def close(self):
        self.closed = 1


def test_new_db_connections_are_opened_in_parallel_not_one_by_one():
    def slow_connect(*a, **k):
        time.sleep(0.3)
        return FakeConn()

    pool = _parallel_pool_class(slow_connect)(0, 10)
    got = []
    started = time.monotonic()
    threads = [threading.Thread(target=lambda: got.append(pool.getconn())) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 6 and len({id(c) for c in got}) == 6
    assert time.monotonic() - started < 1.0  # 一條一條建要 1.8 秒


def test_pool_still_caps_connections_counting_ones_being_opened():
    import psycopg2.pool
    pool = _parallel_pool_class(lambda *a, **k: FakeConn())(0, 2)
    a, b = pool.getconn(), pool.getconn()
    try:
        pool.getconn()
        raise AssertionError("expected exhausted")
    except psycopg2.pool.PoolError:
        pass
    pool.putconn(a)  # minconn=0：歸還即關閉，名額空出來
    assert a.closed and isinstance(pool.getconn(), FakeConn)


def test_failed_connect_frees_its_slot():
    import psycopg2.pool
    calls = []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("boom")
        return FakeConn()

    pool = _parallel_pool_class(flaky)(0, 1)
    try:
        pool.getconn()
    except OSError:
        pass
    assert isinstance(pool.getconn(), FakeConn)


def test_production_pool_uses_parallel_connect():
    assert "connection_pool = _ParallelConnectPool(" in source()


def _industry_cache_fn():
    src = source()
    block = re.search(r"(?ms)^def _industry_render_cached\(.*?(?=^def )", src)[0]
    ns = {"threading": threading, "time": time, "_INDUSTRY_RENDER_CACHE": {},
          "_INDUSTRY_RENDER_CACHE_LOCK": threading.Lock(), "_INDUSTRY_RENDER_CACHE_SECONDS": 1800.0,
          "_INDUSTRY_RENDER_CACHE_MAX": 24}
    exec(block, ns)
    return ns["_industry_render_cached"]


def test_industry_map_is_rendered_once_per_data_and_options():
    from werkzeug.datastructures import MultiDict
    from types import SimpleNamespace
    calls = []

    def render(catalogue, days, inst, args, **kw):
        calls.append(dict(args))
        return "<div>%s</div>" % len(calls)

    cached = _industry_cache_fn()
    cat = SimpleNamespace(groups={"a": 1}, stocks={"2330": 1})
    days = [{"day": "2026-12-17"}]
    first = cached(render, cat, days, {}, MultiDict({"view": "heat"}), expected="2026-12-18")
    assert cached(render, cat, days, {}, MultiDict({"view": "heat", "fragment": "1", "_nav": "1"}),
                  expected="2026-12-18") == first
    assert len(calls) == 1
    cached(render, cat, days, {}, MultiDict({"view": "rank"}), expected="2026-12-18")
    cached(render, cat, days + [{"day": "2026-12-18"}], {}, MultiDict({"view": "heat"}), expected="2026-12-18")
    assert len(calls) == 3


def test_industry_map_gets_the_instant_loading_frame():
    wrapper = re.search(r"(?ms)^def web_login_required\(view\):.*?(?=^def )", source())[0]
    assert '"/web/industry-map": ("產業地圖", "industry_map",' in wrapper


def test_background_quotes_reuse_the_view_and_clear_on_holding_changes():
    src = source()
    assert "apply_background=lambda uid, rows: _fugle_background_view(uid, rows)," in src
    clear = re.search(r"(?ms)^def _web_fragment_cache_clear\(.*?(?=^def )", src)[0]
    assert 'page.startswith(("positions", "portfolio"))' in clear and "_FUGLE_BG_VIEW_CACHE.pop" in clear


def test_owner_check_caches_only_a_positive_answer():
    from pathlib import Path
    ql = (Path(__file__).resolve().parents[1] / "quote_lab.py").read_text(encoding="utf-8")
    assert "if allowed:" in ql and "owner_cache[key] = (time.monotonic(), allowed)" in ql


def test_industry_map_waits_for_a_new_close_with_a_light_check_only():
    import time as _time
    from industry_map_store import IndustryStore
    probes, reads = [], []

    class Cur:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params=None): probes.append(sql)
        def fetchall(self): return []

    class Conn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def cursor(self): return Cur()

    store = IndustryStore(lambda: (_ for _ in ()).throw(AssertionError("no full connect")), lambda c: None,
                          lambda d: True, probe_connect=Conn, probe_release=lambda c: None)
    cached = ("cat", [{"day": "2026-12-17"}], {}, None, True)
    store.cached, store.loaded_at = cached, _time.monotonic()
    store.read = lambda: reads.append(1) or cached
    assert store.snapshot(expected="2026-12-18") is cached
    assert reads == [] and probes  # only the small "is there a newer close" query ran
    probes.clear()
    assert store.snapshot(expected="2026-12-18") is cached
    assert probes == [] and reads == []  # and it is not repeated on every visit

    store.retry_after = -float("inf")
    store.completed_cache = ("2026-12-18", _time.monotonic() + 60, "2026-12-18")
    store.snapshot(expected="2026-12-18")
    assert reads == [1]  # a newer complete close triggers the real read


def _snapshot_check_ns(recover, now):
    import threading as _threading
    from concurrent.futures import ThreadPoolExecutor as _Pool
    src = source()
    block = re.search(r"(?ms)^def _check_daily_snapshot_in_background\(.*?(?=^\S)", src)[0]
    ns = {"time": time, "threading": _threading, "taiwan_now": lambda: now,
          "_recover_interrupted_daily_snapshot": recover,
          "_DAILY_SNAPSHOT_CHECK_EXECUTOR": _Pool(max_workers=1),
          "_daily_snapshot_check_lock": _threading.Lock(),
          "_daily_snapshot_verified_until": 0.0, "_DAILY_SNAPSHOT_VERIFIED_SECONDS": 600.0}
    exec(block, ns)
    return ns


def test_page_visit_does_not_wait_for_the_daily_snapshot_check():
    import threading as _threading
    from datetime import datetime
    gate, done = _threading.Event(), _threading.Event()

    def recover():
        gate.wait(5)
        done.set()
        return True

    ns = _snapshot_check_ns(recover, datetime(2026, 12, 18, 14, 30))
    started = time.monotonic()
    assert ns["_check_daily_snapshot_in_background"]() is True
    assert time.monotonic() - started < 0.5  # the request is not blocked
    assert ns["_check_daily_snapshot_in_background"]() is False  # one check at a time
    gate.set()
    assert done.wait(5)
    ns["_DAILY_SNAPSHOT_CHECK_EXECUTOR"].shutdown(wait=True)
    assert ns["_daily_snapshot_verified_until"] > time.monotonic()  # verified: pause re-checks
    assert ns["_check_daily_snapshot_in_background"]() is False


def test_morning_true_does_not_pause_the_afternoon_check():
    from datetime import datetime
    ns = _snapshot_check_ns(lambda: True, datetime(2026, 12, 18, 10, 0))
    assert ns["_check_daily_snapshot_in_background"]() is True
    ns["_DAILY_SNAPSHOT_CHECK_EXECUTOR"].shutdown(wait=True)
    assert ns["_daily_snapshot_verified_until"] == 0.0


def test_snapshot_recovery_hook_hands_off_instead_of_querying():
    hook = re.search(r"(?ms)^def _recover_daily_snapshot_after_restart\(.*?(?=^\S)", source())[0]
    assert "_check_daily_snapshot_in_background()" in hook
    assert "_recover_interrupted_daily_snapshot()" not in hook


def test_notifications_read_categories_in_parallel_on_separate_connections():
    import threading as _threading
    from datetime import date
    src = source()
    block = re.search(r'(?ms)^_NOTICE_USER_JOBS = .*?(?=^@app.route\("/web/notifications"\))', src)[0]
    active, peak, lock = [0], [0], _threading.Lock()
    released = []

    class Cur:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class Conn:
        def cursor(self): return Cur()
        def rollback(self): pass

    def read_events(cur, kind, uid, today):
        with lock:
            active[0] += 1; peak[0] = max(peak[0], active[0])
        time.sleep(0.15)
        with lock:
            active[0] -= 1
        if kind == "bad":
            raise RuntimeError("x")
        return [(str(today), {"title": kind})]

    import sys, types
    fake = types.ModuleType("notification_center")
    fake.read_events = read_events
    old = sys.modules.get("notification_center")
    sys.modules["notification_center"] = fake
    try:
        ns = {"get_db_connection": Conn, "release_db_connection": released.append,
              "threading": _threading, "time": time}
        exec(block, ns)
        from concurrent.futures import ThreadPoolExecutor as _Pool
        pool = _Pool(max_workers=3)
        jobs = ["market", "radar", "bad", "zone"]
        futures = [(j, pool.submit(ns["_read_notice_feed"], j, "u1", date(2026, 12, 18))) for j in jobs]
        results = {}
        for job, future in futures:
            try:
                results[job] = future.result(timeout=5)
            except RuntimeError:
                results[job] = "failed"
        pool.shutdown()
        assert len(released) == 4  # every connection goes back to the pool, failures too
        # Shared feeds are reused for 60 s; a member's own feeds and refresh=1 always read.
        calls = []
        fake.read_events = lambda cur, kind, uid, today: calls.append((kind, uid)) or [("d", {"k": kind})]
        day = date(2026, 12, 18)
        ns["_NOTICE_SHARED_CACHE"].clear()
        first = ns["_read_notice_feed"]("radar", "u1", day)
        assert ns["_read_notice_feed"]("radar", "u2", day) is first
        ns["_read_notice_feed"]("radar", "u2", day, True)
        ns["_read_notice_feed"]("leaderboard", "u1", day)
        ns["_read_notice_feed"]("leaderboard", "u1", day)
        assert calls == [("radar", None), ("radar", None), ("leaderboard", "u1"), ("leaderboard", "u1")]
        ns["_NOTICE_SHARED_CACHE"][("radar", str(day))] = (time.monotonic() - 61, first)
        assert ns["_read_notice_feed"]("radar", "u1", day) is not first  # expired
    finally:
        if old is not None:
            sys.modules["notification_center"] = old
        else:
            sys.modules.pop("notification_center", None)
    assert peak[0] >= 2  # categories really overlap
    assert results["market"][0][1]["title"] == "market" and results["bad"] == "failed"
    route = re.search(r"(?ms)^def web_notifications\(.*?(?=^@app)", src)[0]
    assert "_read_notice_feeds(live, uid, today" in route
    assert "_NOTICE_READ_EXECUTOR.submit(_read_notice_feed" in block
    assert '{**event, "rotation": rotation}' in block  # never writes into the shared cached event


def test_page_skeleton_is_loaded_and_covers_the_main_tabs():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    src = source()
    assert '<script defer src="/static/page-skeleton.js?v=' in src
    assert '<link rel="stylesheet" href="/static/page-skeleton.css?v=' in src
    js = (root / "static" / "page-skeleton.js").read_text(encoding="utf-8")
    for path in ("/web/portfolio", "/web/positions", "/web/industry-map", "/web/notifications",
                 "/web/active-etf", "/web/leaderboard", "/web/workbench", "/web/more"):
        assert "'" + path + "'" in js
    # Hooks the existing route events, and only changes pages (not filters within a page).
    assert "stockbot:routepending" in js and "stockbot:routecomplete" in js
    assert "path === location.pathname" in js
    css = (root / "static" / "page-skeleton.css").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in css and "#app-page-content.sbk-on > :not(.sbk)" in css


def _small_market(n_days=12):
    import random
    rnd = random.Random(7)
    codes = [f"{1100 + i}" for i in range(40)]
    days = []
    for d in range(n_days):
        quotes = {}
        for c in codes:
            if rnd.random() < 0.08:
                continue  # a missing point must still exclude the stock
            quotes[c] = [round(rnd.uniform(-4, 4), 7), 50.0 + d, 1000, 5000.0 if rnd.random() > .1 else None, 1e6]
        days.append({"day": f"2026-11-{d + 1:02d}", "quotes": quotes, "benchmark": round(rnd.uniform(-1, 1), 3)})
    return codes, days


def test_industry_history_shares_market_metrics_without_changing_results():
    import industry_map_ui as ui
    from industry_map import period_metrics, summarize, benchmark_return, quadrant
    codes, days = _small_market()

    def reference(days, members, window, weight, points=7):
        result, previous = [], None
        for stop in range(max(1, len(days) - points), len(days) + 1):
            active = days[:stop]
            value = summarize(members, period_metrics(active, members, window, weight),
                              benchmark_return(active, window))
            rel = value["relative"]
            mom = rel - previous if rel is not None and previous is not None else None
            result.append({"day": active[-1]["day"], "relative": rel, "momentum": mom,
                           "return": value["return"], "quadrant": quadrant(rel, mom)})
            previous = rel
        return result[-points:]

    for members in (codes[:5], codes[10:25], ["9999"], codes):
        for window, weight in ((1, "equal"), (3, "equal"), (5, "cap"), (20, "equal")):
            for points in (7, 20):
                assert ui.history(days, members, window, weight, points) == reference(days, members, window, weight, points)
    # A different days list (new data) never reuses old numbers.
    other = [dict(day, quotes={c: [q[0] * 2, *q[1:]] for c, q in day["quotes"].items()}) for day in days]
    assert ui.history(other, codes, 3, "equal") == reference(other, codes, 3, "equal")


def test_concept_rankings_are_built_once_per_data():
    import industry_map_ui as ui
    calls = []
    real = ui.concept_ranking
    ui.concept_ranking = lambda catalogue, days, window: calls.append(window) or {"scopes": {"main": [], "small": []}}
    real_quotes = ui.concept_stock_quotes
    ui.concept_stock_quotes = lambda catalogue, days: {"groups": {}, "stocks": {}}
    try:
        cat, days, other = object(), [], []
        first = ui.concept_data(cat, days, 1)
        assert ui.concept_data(cat, days, 1) is first and calls == [1]
        assert ui.concept_data(cat, days, "stocks") and calls == [1]
        ui.concept_data(cat, other, 1)  # new snapshot list -> rebuilt
        ui.concept_data(object(), other, 1)  # new catalogue -> rebuilt
        assert calls == [1, 1, 1]
    finally:
        ui.concept_ranking, ui.concept_stock_quotes = real, real_quotes
        ui._CONCEPT_CACHE.update(source=None, parts={})


def test_industry_page_only_carries_the_ranking_it_shows():
    """細分題材的走勢和成分股有近 2 MB，打開排行才另外抓；看熱力圖不該跟著下載。"""
    import gzip
    import json
    import industry_map_ui as ui
    from industry_map import base_catalogue
    catalogue = base_catalogue()
    days = [{"day": f"2026-11-{d:02d}", "benchmark": .1 * d,
             "quotes": {c: [((i * 7 + d * 3) % 11 - 5) / 2, 50.0, 1000, 5000.0, 1e6]
                        for i, c in enumerate(catalogue.stocks)}} for d in range(1, 26)]
    page = ui.render(catalogue, days, {}, {"kind": "concept", "view": "heat"}, expected="2026-11-25")
    assert len(page) < 150_000 and 'data-im-concept-day="2026-11-25"' in page
    data = json.loads(gzip.decompress(ui.concept_data(catalogue, days, 5)))
    row = data["scopes"]["main"][0]
    assert len(data["days"]) == len(row["trend"]) == 20 and data["days"][-1] == "2026-11-25"
    full = ui.history(days, catalogue.codes([row["key"]]), 5, "equal", points=20)
    assert row["trend"] == [round(p["relative"], 2) if p["relative"] is not None else None for p in full]
    stocks = json.loads(gzip.decompress(ui.concept_data(catalogue, days, "stocks")))
    assert set(stocks["groups"][row["key"]]) == set(catalogue.codes([row["key"]]))


def test_page_visits_prebuild_the_industry_map_in_the_background():
    src = source()
    block = re.search(r"(?ms)^def _warm_industry_map_in_background\(.*?(?=^@app)", src)[0]
    started = threading.Event()
    release = threading.Event()
    built = []

    def body(args, max_age):
        built.append(dict(args))
        started.set()
        release.wait(2)

    from concurrent.futures import ThreadPoolExecutor
    ns = {"time": time, "threading": threading, "_INDUSTRY_WARM_EXECUTOR": ThreadPoolExecutor(1),
          "_industry_warm_lock": threading.Lock(), "_industry_warm_next": 0.0,
          "_INDUSTRY_WARM_SECONDS": 600.0, "_INDUSTRY_WARM_DELAY_SECONDS": 0.0, "_background_work_memory_safe": lambda reserve_mb, label: True,
          "_industry_map_body": body}
    exec(block, ns)
    t = time.perf_counter()
    assert ns["_warm_industry_map_in_background"]() is True
    assert time.perf_counter() - t < 0.2  # the page never waits for the build
    assert started.wait(2)
    assert ns["_warm_industry_map_in_background"]() is False  # throttled while running / for 10 min
    release.set()
    ns["_INDUSTRY_WARM_EXECUTOR"].shutdown(wait=True)
    assert built == [{}]  # the default page (no options)
    hook = re.search(r"(?ms)^def _recover_daily_snapshot_after_restart\(.*?(?=^\S)", src)[0]
    assert "_warm_industry_map_in_background()" in hook
    route = src.split("def web_industry_map(uid):", 1)[1].split("\ndef ", 1)[0]
    assert "_industry_map_body(request.args)" in route


def test_vectorized_market_metrics_match_period_metrics_exactly():
    import industry_map_ui as ui
    from industry_map import period_metrics
    codes, days = _small_market(30)
    matrix = ui._market_matrix(days)
    for window in (1, 2, 5, 20, 30):
        for stop in range(1, len(days) + 1):
            for weight in ("equal", "cap"):
                fast = ui._matrix_period_metrics(matrix, days, stop, window, weight)
                slow = period_metrics(days[:stop], codes, window, weight)
                assert fast == slow
                assert all(repr(fast[c]) == repr(slow[c]) for c in fast)


def test_notifications_full_page_opens_with_the_loading_shell():
    # Tapping a phone push opens /web/notifications as a whole page.
    src = source()
    shells = re.search(r"(?ms)direct_shells = \{.*?\n        \}", src)[0]
    assert '"/web/notifications": ("通知台", "notifications"' in shells


def test_every_route_uses_the_capsule_and_nav_light():
    root = Path(__file__).resolve().parents[1]
    src = source()
    js = (root / "static" / "route-capsule.js").read_text(encoding="utf-8")
    css = (root / "static" / "route-capsule.css").read_text(encoding="utf-8")
    assert '<script src="/static/route-capsule.js?v=' in src and "/static/route-capsule.css?v=" in src
    for name in ("showPageNavLoader", "finishPageNavLoader", "failPageNavLoader"):
        assert f"window.{name} = function" in js
    assert "'取消'" in js and "'重試'" in js and "SLOW = 5000" in js
    assert "prefers-reduced-motion:reduce" in css
    # 舊的右下角方塊、跳秒數和重複的進度線不要再回來。
    styles = "".join(path.read_text(encoding="utf-8") for path in (root / "static").glob("*.css"))
    for old in ("page-nav-progress", "page-nav-loader", "已等待 0.0 秒", "sb-route-progress 950ms", "experience-route-status"):
        assert old not in src and old not in styles, old


def test_filters_go_back_when_the_new_data_never_arrived():
    js = (Path(__file__).resolve().parents[1] / "static" / "ui-feedback.js").read_text(encoding="utf-8")
    # 只有取消或沒連上才退回；連續換兩個篩選時，第二次的選擇不能被第一次的收尾洗掉。
    assert "if (ok === false && old.form && old.form.isConnected) old.form.reset();" in js
