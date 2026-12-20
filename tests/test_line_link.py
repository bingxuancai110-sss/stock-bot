"""綁定 LINE：只存對照、不搬資料；碼短效一次性；送碼與確認必須同一個 LINE；有資料的 LINE 拒絕。

需要 Postgres：設 LINE_LINK_TEST_DSN（例如 postgresql://postgres@/postgres?host=/tmp/pg&port=5433）才跑資料庫測試。
"""
import os
from datetime import datetime, timedelta, timezone

import pytest

import line_link as ll

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 20, 15, 0, tzinfo=TZ)
LINE_A = "U" + "a" * 32
LINE_B = "U" + "b" * 32


def test_pure_helpers():
    assert ll.is_line_native(LINE_A) and not ll.is_line_native("google:123")
    assert ll.parse_bind_text("綁定 482916") == "482916"
    assert ll.parse_bind_text("綁定482916") == "482916"
    assert ll.parse_bind_text("綁定 4829") is None and ll.parse_bind_text("2330") is None
    assert ll.is_unbind_text("解除 LINE 綁定") and ll.is_unbind_text("解除綁定") and not ll.is_unbind_text("解除")
    assert ll.mask_email("bingxuan@gmail.com") == "bi***@gmail.com"
    assert ll.mask_email("ab@x.com") == "a***@x.com" and ll.mask_email("") == ""


def test_failure_gate_locks_after_five_wrong_codes_and_unlocks_later():
    clock = [0.0]
    gate = ll.FailureGate(limit=5, window=600, clock=lambda: clock[0])
    for _ in range(4):
        gate.fail(LINE_A)
    assert not gate.locked(LINE_A)
    gate.fail(LINE_A)
    assert gate.locked(LINE_A) and not gate.locked(LINE_B)
    clock[0] = 601
    assert not gate.locked(LINE_A)


DSN = os.environ.get("LINE_LINK_TEST_DSN")
needs_db = pytest.mark.skipif(not DSN, reason="LINE_LINK_TEST_DSN 未設定")


@pytest.fixture
def cur():
    psycopg2 = pytest.importorskip("psycopg2")
    conn = psycopg2.connect(DSN)
    c = conn.cursor()
    c.execute("CREATE TEMP TABLE positions (user_id TEXT, code TEXT, shares NUMERIC)")
    c.execute("CREATE TEMP TABLE watchlists (user_id TEXT, code TEXT)")
    c.execute("CREATE TEMP TABLE realized_trades (user_id TEXT)")
    c.execute("CREATE TEMP TABLE position_change_logs (user_id TEXT)")
    c.execute("CREATE TEMP TABLE line_links (line_user_id TEXT PRIMARY KEY, user_id TEXT NOT NULL UNIQUE, "
              "display_name TEXT, linked_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")
    c.execute("CREATE TEMP TABLE line_link_codes (code TEXT PRIMARY KEY, user_id TEXT NOT NULL, "
              "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), expires_at TIMESTAMPTZ NOT NULL, "
              "claimed_by TEXT, used_at TIMESTAMPTZ)")
    c.execute("INSERT INTO positions VALUES ('google:1','2330',1000)")
    yield c
    conn.rollback()
    conn.close()


def _code(cur, user="google:1", now=NOW):
    seq = iter([111111, 222222, 333333, 444444])
    return ll.create_code(cur, user, now, rand=lambda n: next(seq))[0]


@needs_db
def test_happy_path_links_without_touching_account_data(cur):
    code = _code(cur)
    assert ll.claim(cur, code, LINE_A, NOW) == (ll.OK, "google:1")
    assert ll.confirm(cur, code, LINE_A, NOW, display_name="小光") == (ll.OK, "google:1")
    assert ll.account_for_line(cur, LINE_A) == "google:1"
    assert ll.link_for_account(cur, "google:1")[:2] == (LINE_A, "小光")
    cur.execute("SELECT user_id, code, shares FROM positions")
    assert cur.fetchall() == [("google:1", "2330", 1000)]  # 資料原封不動
    # 用過的碼不能再用
    assert ll.claim(cur, code, LINE_A, NOW)[0] == ll.BAD_CODE
    # 解除只刪對照
    assert ll.unlink_line(cur, LINE_A) == "google:1"
    assert ll.account_for_line(cur, LINE_A) is None
    cur.execute("SELECT COUNT(*) FROM positions WHERE user_id='google:1'")
    assert cur.fetchone()[0] == 1


@needs_db
def test_expired_and_replaced_codes_are_rejected(cur):
    old = _code(cur)
    new = ll.create_code(cur, "google:1", NOW, rand=lambda n: 999999)[0]
    assert ll.claim(cur, old, LINE_A, NOW)[0] == ll.BAD_CODE  # 重產作廢舊碼
    assert ll.claim(cur, new, LINE_A, NOW + timedelta(minutes=11))[0] == ll.BAD_CODE  # 過期


@needs_db
def test_only_the_line_that_sent_the_code_can_confirm(cur):
    code = _code(cur)
    ll.claim(cur, code, LINE_A, NOW)
    assert ll.confirm(cur, code, LINE_B, NOW)[0] == ll.NOT_CLAIMER
    assert ll.account_for_line(cur, LINE_B) is None
    assert ll.cancel(cur, code, LINE_B, NOW) is False   # 別人也不能作廢
    assert ll.cancel(cur, code, LINE_A, NOW) is True
    assert ll.confirm(cur, code, LINE_A, NOW)[0] == ll.BAD_CODE


@needs_db
def test_line_with_its_own_data_is_refused(cur):
    cur.execute("INSERT INTO watchlists VALUES (%s, '2330')", (LINE_A,))
    code = _code(cur)
    assert ll.claim(cur, code, LINE_A, NOW)[0] == ll.LINE_HAS_DATA
    # 確認階段也再檢查一次（送碼後才加自選股）
    code2 = _code(cur, user="google:2")
    assert ll.claim(cur, code2, LINE_B, NOW)[0] == ll.OK
    cur.execute("INSERT INTO positions VALUES (%s, '0050', 10)", (LINE_B,))
    assert ll.confirm(cur, code2, LINE_B, NOW)[0] == ll.LINE_HAS_DATA


@needs_db
def test_one_line_per_account_and_one_account_per_line(cur):
    code = _code(cur)
    ll.claim(cur, code, LINE_A, NOW)
    ll.confirm(cur, code, LINE_A, NOW)
    code2 = _code(cur, user="google:2")
    assert ll.claim(cur, code2, LINE_A, NOW)[0] == ll.LINE_LINKED
    code3 = _code(cur)
    assert ll.claim(cur, code3, LINE_B, NOW)[0] == ll.ACCOUNT_LINKED


@needs_db
def test_line_native_accounts_cannot_be_targets(cur):
    code = _code(cur, user=LINE_B)
    assert ll.claim(cur, code, LINE_A, NOW)[0] == ll.LINE_IS_ACCOUNT
