import account_delete


def test_confirm_phrase_is_fixed():
    assert account_delete.CONFIRM_PHRASE == "刪除我的帳號"


def test_purge_date_is_next_sunday_and_sunday_goes_to_following_week():
    from datetime import date
    # 2026-12-26 是禮拜六 → 隔天禮拜天
    assert account_delete.purge_date(date(2026, 12, 26)) == date(2026, 12, 27)
    # 禮拜天當天刪 → 下一個禮拜天
    assert account_delete.purge_date(date(2026, 12, 27)) == date(2027, 1, 3)
    # 禮拜一 → 當週禮拜天
    assert account_delete.purge_date(date(2026, 12, 28)) == date(2027, 1, 3)
    assert account_delete.purge_date(date(2026, 12, 23)).weekday() == 6


def test_archive_table_has_no_user_id_column():
    # user_id 欄位會被當成「使用者資料表」封存，封存表本身不能有
    import inspect
    sql = inspect.getsource(account_delete.ensure_table)
    assert "user_id" not in sql and "ROW LEVEL SECURITY" in sql


def _like_to_regex(pat):
    import re
    out, i = "", 0
    while i < len(pat):
        c = pat[i]
        if c == "\\":
            out += re.escape(pat[i + 1]); i += 2; continue
        out += ".*" if c == "%" else "." if c == "_" else re.escape(c)
        i += 1
    return "^" + out + "$"


def _matches(uid, key):
    import re
    pats = [p for o in account_delete.snapshot_owner_ids(uid) for p in account_delete.snapshot_key_patterns(o)]
    return any(re.match(_like_to_regex(p), key, re.S) for p in pats)


def test_snapshot_keys_match_whole_account_only():
    from medals import SEEN_KEY, WEAR_KEY, scope
    assert _matches("u1", "review:u1:2026-12")
    assert _matches("u1", "home_watch:u1")
    assert _matches("u1", "u1:x")
    assert _matches("google:12", "homepage_quote_map:google:12")
    assert _matches("u1", SEEN_KEY + scope("u1"))
    assert _matches("u1", WEAR_KEY + scope("u1"))
    assert not _matches("u1", "review:u10:2026-12")
    assert not _matches("u1", "home_watch:u10")
    assert not _matches("google:12", "home_watch:google:123")
    assert not _matches("u1", SEEN_KEY + scope("u10"))


import os
import pytest

DB = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not DB, reason="需要 TEST_DATABASE_URL（本機測試資料庫）")
def test_archive_restore_purge_roundtrip():
    import psycopg2
    from datetime import date
    from medals import scope
    conn = psycopg2.connect(DB)
    cur = conn.cursor()
    try:
        account_delete.ensure_table(cur)
        for u in ("t1", "t10"):
            cur.execute("INSERT INTO users(user_id) VALUES(%s) ON CONFLICT DO NOTHING", (u,))
            cur.execute("INSERT INTO watchlists(user_id, code) VALUES(%s,'2330')", (u,))
            cur.execute("INSERT INTO web_sessions(token,user_id,expires_at) VALUES(%s,%s,NOW()+interval '1 day')", ("tk" + u, u))
            cur.execute("INSERT INTO shared_data_snapshots(snapshot_key,payload) VALUES(%s,'{}')", ("review:" + u + ":x",))
            cur.execute("INSERT INTO shared_data_snapshots(snapshot_key,payload) VALUES(%s,'{}')", ("medals-seen:" + scope(u),))
        today = date(2026, 12, 28)
        aid, until, counts = account_delete.archive_account(cur, "t1", today)
        assert until == date(2027, 1, 3)
        cur.execute("SELECT count(*) FROM watchlists WHERE user_id='t1'"); assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM web_sessions WHERE user_id='t1'"); assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM users WHERE user_id='t1'"); assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM shared_data_snapshots WHERE snapshot_key='review:t1:x' OR snapshot_key='medals-seen:'||%s", (scope("t1"),))
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM watchlists WHERE user_id='t10'"); assert cur.fetchone()[0] == 1
        # 本人又註冊了同代號新帳號 → 拒絕還原，新舊不混
        cur.execute("INSERT INTO users(user_id) VALUES('t1')")
        ok, _ = account_delete.restore_account(cur, aid, today)
        assert not ok
        cur.execute("DELETE FROM users WHERE user_id='t1'")
        ok, _ = account_delete.restore_account(cur, aid, today)
        assert ok
        cur.execute("SELECT count(*) FROM watchlists WHERE user_id='t1'"); assert cur.fetchone()[0] == 1
        cur.execute("SELECT count(*) FROM shared_data_snapshots WHERE snapshot_key='review:t1:x'"); assert cur.fetchone()[0] == 1
        cur.execute("SELECT count(*) FROM web_sessions WHERE user_id='t1'"); assert cur.fetchone()[0] == 0
        # 清除：保留日當天還在，過了才刪，可重跑
        aid2, until2, _ = account_delete.archive_account(cur, "t1", today)
        assert account_delete.purge_expired(cur, until2) == 0
        assert account_delete.purge_expired(cur, date(2027, 1, 4)) >= 1
        assert account_delete.purge_expired(cur, date(2027, 1, 4)) == 0
        ok, _ = account_delete.restore_account(cur, aid2, today)
        assert not ok
    finally:
        conn.rollback()
        conn.close()
