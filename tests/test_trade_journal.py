"""投資日記：理由沿用原本的備註欄，不能弄丟除權紀錄，也不能改到別人的資料。"""
from datetime import date, datetime
from pathlib import Path
import sqlite3
import unittest

import trade_journal as tj
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
D = date


class Cursor:
    def __init__(self, db): self.raw = db.cursor()
    def execute(self, sql, params=()): return self.raw.execute(sql.replace("%s", "?"), [str(p) if isinstance(p, date) else p for p in params])
    def fetchall(self): return [self.fix(r) for r in self.raw.fetchall()]
    def fetchone(self):
        row = self.raw.fetchone()
        return row and self.fix(row)
    @staticmethod
    def fix(row): return tuple(datetime.fromisoformat(v) if isinstance(v, str) and len(v) == 19 and v[10] == " " else v for v in row)


class WordsTests(unittest.TestCase):
    def test_adjustment_records_are_not_reasons(self):
        note = "營收成長 / 除權調整 100股@50.00→120股@41.67 / 分割自動調整 120股@41.67→480股@10.42"
        self.assertEqual(tj.own_words(note), "營收成長")
        self.assertEqual(tj.own_words("除權息自動調整 1股@2.00→2股@1.00"), "")
        self.assertEqual(tj.own_words("想等 / 除息後再加碼"), "想等 / 除息後再加碼")
        self.assertEqual(tj.with_words(note, "跌深了"), note.replace("營收成長", "跌深了"))
        self.assertIsNone(tj.with_words("營收成長", ""))

    def test_path_covers_holding_only_and_rejects_split_prices(self):
        days = [D(2026, 12, n) for n in range(1, 11)]
        bars = {"close_dates": days, "closes": [100 + n for n in range(10)]}
        got = tj.path(bars, D(2026, 12, 3), D(2026, 12, 8), 102)
        self.assertEqual((got[0], got[-1]), (["2026-12-03", 102.0], ["2026-12-08", 107.0]))
        self.assertEqual(len(tj.path(bars, D(2026, 12, 1), D(2026, 12, 10), 100, keep=4)), 4)
        self.assertEqual(tj.path(bars, D(2026, 12, 3), D(2026, 12, 8), 400), [])
        self.assertEqual(tj.path({}, D(2026, 12, 3), D(2026, 12, 8), 102), [])


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""
          CREATE TABLE positions(id INTEGER PRIMARY KEY, user_id, code, shares, cost REAL, bought_on, note, created_at);
          CREATE TABLE position_change_logs(id INTEGER PRIMARY KEY, user_id, code, action, shares_delta, trade_price REAL, trade_date, note, source DEFAULT 'web');
          CREATE TABLE realized_trades(id INTEGER PRIMARY KEY, user_id, code, shares, buy_cost REAL, sell_price REAL, realized_pl REAL, bought_on, sold_on, sell_reason, created_at);
        """)
        self.cur = Cursor(self.db)

    def buy(self, code, price, day, note, user="a"):
        self.db.execute("INSERT INTO position_change_logs(user_id,code,action,shares_delta,trade_price,trade_date,note) VALUES(?,?,'add',10,?,?,?)", (user, code, price, day, note))

    def sell(self, code, shares, cost, price, pl, bought, at="2026-12-24 05:00:00", user="a"):
        self.db.execute("INSERT INTO realized_trades(user_id,code,shares,buy_cost,sell_price,realized_pl,bought_on,sold_on,created_at) VALUES(?,?,?,?,?,?,?,'2026-12-24',?)", (user, code, shares, cost, price, pl, bought, at))
        self.db.execute("INSERT INTO position_change_logs(user_id,code,action,shares_delta,trade_price,trade_date,note) VALUES(?,?,'reduce',?,?,'2026-12-24','賣出')", (user, code, -shares, price))

    def test_one_sale_of_two_lots_is_compared_together(self):
        self.buy("2330", 1000, "2026-10-05", "營收成長")
        self.buy("2330", 900, "2026-11-20", "跌深了")
        self.buy("2330", 900, "2026-11-20", "別人寫的", user="b")
        self.sell("2330", 5, 1000, 700, -1500, "2026-10-05", at="2026-12-24 01:00:00")
        self.sell("2330", 10, 1000, 1100, 1000, "2026-10-05")
        self.sell("2330", 10, 900, 1100, 2000, "2026-11-20", at="2026-12-24 05:00:02")
        got = tj.load_sale(self.cur, "a", "2330", D(2026, 12, 24))
        self.assertEqual([r["text"] for r in got["reasons"]], ["營收成長", "跌深了"])
        self.assertEqual((got["shares"], got["cost"], got["pl"], got["days"]), (20, 950, 3000, 80))
        self.assertAlmostEqual(got["pct"], 3000 / 19000 * 100)
        self.assertIsNone(got["verdict"])
        self.assertEqual(tj.load_sale(self.cur, "a", "2330", D(2026, 12, 24), 700)["pl"], -1500)

    def test_cost_changed_by_ex_rights_still_finds_reason_of_that_day(self):
        self.buy("6669", 4000, "2026-10-05", "長期看好")
        self.sell("6669", 10, 2000, 2500, 5000, "2026-10-05")
        self.assertEqual(tj.load_sale(self.cur, "a", "6669", D(2026, 12, 24))["reasons"][0]["text"], "長期看好")

    def test_missing_buy_date_matches_by_price_only(self):
        self.buy("2317", 200, "2026-10-05", "領股利")
        self.sell("2317", 10, 200, 220, 200, None)
        self.sell("2317", 10, 150, 230, 800, None)
        self.assertEqual(tj.load_sale(self.cur, "a", "2317", D(2026, 12, 24), 220)["days"], 80)
        self.assertEqual(tj.load_sale(self.cur, "a", "2317", D(2026, 12, 24), 230)["reasons"], [])

    def test_same_day_round_trip_has_nothing_to_compare(self):
        self.buy("2317", 200, "2026-12-24", "手滑")
        self.sell("2317", 10, 200, 201, 0, "2026-12-24")
        self.assertIsNone(tj.load_sale(self.cur, "a", "2317", D(2026, 12, 24)))
        self.assertIsNone(tj.load_sale(self.cur, "a", "9999", D(2026, 12, 24)))

    def test_verdict_is_kept_on_the_sale_record_and_counted_once(self):
        for lot in (1000, 900):
            self.buy("2330", lot, "2026-10-05", "營收成長")
            self.sell("2330", 10, lot, 1100, 1, "2026-10-05")
        self.sell("2330", 10, 900, 1100, 1, "2026-10-05", user="b")
        self.assertTrue(tj.save_verdict(self.cur, "a", "2330", D(2026, 12, 24), 1100, "yes"))
        self.assertTrue(tj.save_verdict(self.cur, "a", "2330", D(2026, 12, 24), 1100, "no"))
        self.assertFalse(tj.save_verdict(self.cur, "a", "2330", D(2026, 12, 24), 999, "yes"))
        self.assertEqual(tj.tally(self.cur, "a"), ["no"])
        self.assertEqual(tj.tally(self.cur, "b"), [])
        self.assertEqual(tj.load_sale(self.cur, "a", "2330", D(2026, 12, 24))["verdict"], "no")

    def test_reason_updates_holding_and_its_buy_record_only(self):
        add = "INSERT INTO positions VALUES(?,?,?,10,?,?,?,'2026-10-05 20:00:00')"
        self.db.execute(add, (1, "a", "2330", 900, "2026-10-05", "除權調整 9股@1000.00→10股@900.00"))
        self.db.execute(add, (2, "a", "2330", 800, None, None))
        self.db.execute(add, (3, "b", "2330", 800, None, None))
        self.buy("2330", 1000, "2026-10-05", None)
        self.buy("2330", 800, "2026-10-06", None)  # UTC 20:00 是台灣隔天
        self.buy("2330", 800, "2026-10-06", None, user="b")
        self.assertEqual(tj.save_reason(self.cur, "a", [1, 2, 3], "突破前高"), 2)
        self.assertEqual([r[0] for r in self.db.execute("SELECT note FROM positions ORDER BY id")],
                         ["突破前高 / 除權調整 9股@1000.00→10股@900.00", "突破前高", None])
        self.assertEqual([r[0] for r in self.db.execute("SELECT note FROM position_change_logs ORDER BY id")],
                         ["突破前高", "突破前高", None])


class WiringTests(unittest.TestCase):
    def test_reason_reuses_existing_note_field(self):
        main = main_source()
        self.assertIn('id="p2-trade-note" name="position_note"', main)
        self.assertNotIn('name="position_note" required', main)
        self.assertIn("trade_journal.register(", main)
        self.assertIn("/static/trade-journal.js?v=", main)
        self.assertNotIn("CREATE TABLE", (ROOT / "trade_journal.py").read_text(encoding="utf-8"))

    def test_history_only_offers_compare_when_a_reason_was_written(self):
        noted = tj.noted_buys([
            {"action": "add", "code": "2330", "note": "營收成長", "trade_date": D(2026, 10, 5), "trade_price": 1000.0},
            {"action": "add", "code": "2317", "note": "除權調整 1股@2.00→2股@1.00", "trade_date": D(2026, 10, 5), "trade_price": 200.0}])
        sale = {"code": "2330", "bought_on": D(2026, 10, 5), "sold_on": D(2026, 12, 24), "buy_cost": 1000.0}
        self.assertTrue(tj.has_reason(sale, noted))
        self.assertFalse(tj.has_reason({**sale, "code": "2317"}, noted))
        self.assertFalse(tj.has_reason({**sale, "sold_on": D(2026, 10, 5)}, noted))


if __name__ == "__main__":
    unittest.main()
