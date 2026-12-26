import account_delete


class FakeCur:
    def __init__(self):
        self.sql = []
        self.rowcount = 1
        self._last = ""

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        self._last = sql

    def fetchall(self):
        return [("positions",), ("watchlists",)]

    def fetchone(self):
        return (1,)


def test_deletes_every_user_table_for_that_user_only():
    cur = FakeCur()
    counts = account_delete.delete_account(cur, "google:abc")
    deletes = [(s, p) for s, p in cur.sql if s.startswith("DELETE")]
    assert any('"positions"' in s and p == ("google:abc",) for s, p in deletes)
    assert any('"watchlists"' in s and p == ("google:abc",) for s, p in deletes)
    assert all(p == ("google:abc",) for s, p in deletes if "shared_data_snapshots" not in s)
    assert any("shared_data_snapshots" in s for s, p in deletes)
    assert counts["positions"] == 1


def test_confirm_phrase_is_fixed():
    assert account_delete.CONFIRM_PHRASE == "刪除我的帳號"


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
