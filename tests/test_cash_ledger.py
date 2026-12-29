"""現金回算：沒記過現金不動、不夠扣到 0、扣到 0 之後賣股仍加回、刪掉記錯的那筆按股數還。"""
import sqlite3

from cash_ledger import adjust_cash, refund_deleted_lot


class Cursor:
    def __init__(self, db):
        self.raw = db.cursor()

    def execute(self, sql, params):
        self.raw.execute(sql.replace("%s", "?").replace(" FOR UPDATE", ""), params)

    def fetchone(self):
        return self.raw.fetchone()


def make(cash, tracked=0):
    db = sqlite3.connect(":memory:")
    db.executescript("""
      CREATE TABLE user_profile(user_id TEXT, portfolio_cash REAL, portfolio_cash_tracked INTEGER);
      CREATE TABLE positions(id INTEGER, user_id TEXT, shares INTEGER, cash_paid REAL, cash_paid_shares INTEGER);
    """)
    db.execute("INSERT INTO user_profile VALUES ('u', ?, ?)", (cash, tracked))
    return db, Cursor(db)


def cash_of(db):
    return db.execute("SELECT portfolio_cash FROM user_profile").fetchone()[0]


def test_untracked_cash_is_left_alone():
    db, cur = make(0)
    assert adjust_cash(cur, "u", 5000) is None
    assert cash_of(db) == 0


def test_buy_clamps_at_zero_then_sale_adds_back():
    db, cur = make(1000)
    assert adjust_cash(cur, "u", -1500) == -1000
    assert cash_of(db) == 0
    assert adjust_cash(cur, "u", 700) == 700
    assert cash_of(db) == 700


def test_deleting_a_partly_sold_lot_refunds_the_rest():
    db, cur = make(100, tracked=1)
    db.execute("INSERT INTO positions VALUES (1, 'u', 40, 1000, 100)")
    refund_deleted_lot(cur, "u", 1)
    assert cash_of(db) == 500


def test_lot_not_paid_from_cash_refunds_nothing():
    db, cur = make(100, tracked=1)
    db.execute("INSERT INTO positions VALUES (1, 'u', 40, NULL, NULL)")
    refund_deleted_lot(cur, "u", 1)
    assert cash_of(db) == 100
