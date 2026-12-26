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
    assert all(p == ("google:abc",) for s, p in deletes)
    assert counts["positions"] == 1


def test_confirm_phrase_is_fixed():
    assert account_delete.CONFIRM_PHRASE == "刪除我的帳號"
