"""本週、本月、年度回顧：哪一期、抽哪一款、賺賠怎麼算，以及畫面檔齊不齊。"""
import re
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

import review_show as rs
from main_function_loader import source as main_source

ROOT = Path(__file__).resolve().parents[1]
CLOSED = {date(2026, 12, 25), date(2027, 1, 1)}


def is_open(day):
    return day.weekday() < 5 and day not in CLOSED


def at(day, hour=14):
    return datetime(day.year, day.month, day.day, hour)


class Periods(unittest.TestCase):
    def test_reads_every_kind_and_refuses_the_rest(self):
        self.assertEqual(rs.parse("week:2026-W52"), ("week", date(2026, 12, 21), date(2026, 12, 27)))
        self.assertEqual(rs.parse("month:2026-02")[2], date(2026, 2, 28))
        self.assertEqual(rs.parse("year:2026")[1:], (date(2026, 1, 1), date(2026, 12, 31)))
        for bad in ("", None, "week:2026-W99", "month:2026-13", "day:2026-01-01", "year:26"):
            self.assertIsNone(rs.parse(bad), bad)

    def test_week_is_out_after_the_last_trading_day_closes(self):
        # 12/25 休市，所以那一週在 12/24 收盤後就出來
        name = "week:2026-W52"
        self.assertEqual(rs.release_day(name, is_open), date(2026, 12, 24))
        self.assertFalse(rs.finished(name, at(date(2026, 12, 24), 13), is_open))
        self.assertTrue(rs.finished(name, at(date(2026, 12, 24), 14), is_open))

    def test_same_day_only_the_year_pops_and_nothing_pops_twice(self):
        now = at(date(2026, 12, 31))
        waiting = rs.due(now, is_open)
        self.assertEqual(waiting, ["year:2026", "month:2026-12", "week:2026-W53"])
        self.assertEqual(rs.due(now, is_open, waiting), [])

    def test_old_ones_stop_popping(self):
        self.assertEqual(rs.due(at(date(2026, 12, 21), 9), is_open), ["week:2026-W51"])
        self.assertEqual([n for n in rs.due(at(date(2027, 1, 7), 9), is_open) if n.startswith("week")], [])

    def test_all_thirty_styles_before_any_repeat(self):
        rows, day = [], date(2026, 1, 11)
        while day < date(2028, 6, 1):
            rows.append((rs.release_day(rs.ident("week", day), lambda d: d.weekday() < 5), 1, rs.ident("week", day)))
            if (day + timedelta(days=7)).month != day.month:
                rows.append((rs.release_day(rs.ident("month", day), lambda d: d.weekday() < 5), 0, rs.ident("month", day)))
            day += timedelta(days=7)
        styles = [rs.style_of("u1", name) for _day, _kind, name in sorted(rows)]
        self.assertTrue(all(1 <= s <= rs.STYLES for s in styles))
        for a, b in zip(styles, styles[1:]):
            self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(set(styles[:40])), 28)
        self.assertEqual(rs.style_of("u1", "year:2026"), 0)
        self.assertNotEqual([rs.style_of("u1", n) for *_x, n in rows[:12]], [rs.style_of("u2", n) for *_x, n in rows[:12]])


class Money(unittest.TestCase):
    DAYS = [date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 22)]

    def test_buying_more_is_not_profit(self):
        points = [{"date": self.DAYS[0], "value": 100000, "cost": 90000, "taiex": 100},
                  {"date": self.DAYS[1], "value": 151000, "cost": 140000, "taiex": 102},
                  {"date": self.DAYS[2], "value": 121000, "cost": 112000, "taiex": 101}]
        sales = {self.DAYS[2]: (28000, 32000)}      # 賣掉成本 28,000 的，拿回 32,000
        rows = rs.daily(points, sales, [])
        self.assertEqual([row[1] for row in rows], [None, 1000, 2000])
        self.assertAlmostEqual(rows[1][3], 1.02)

    def test_each_stock_counts_only_the_part_inside_the_period(self):
        a, b, c = self.DAYS
        lots = rs.lots_of([{"code": "2330", "shares": 10, "bought_on": date(2026, 10, 1), "cost": 900},
                           {"code": "2454", "shares": 5, "bought_on": b, "cost": 1300}],
                          [{"code": "2317", "shares": 100, "bought_on": date(2026, 9, 1), "buy_cost": 150, "sold_on": b,
                            "sell_price": 210, "fee": 20, "tax": 60, "realized_pl": 5920}])
        closes = {"2330": [(a, 1000), (c, 1010)], "2454": [(a, 1280), (c, 1290)], "2317": [(a, 200), (c, 190)]}
        self.assertEqual(rs.codes_between(lots, a, c), ["2330", "2454", "2317"])
        rows, missing = rs.by_stock(lots, closes, a, c, lambda code: code)
        self.assertEqual({row[0]: row[2] for row in rows}, {"2330": 100, "2454": -50, "2317": 920})
        self.assertFalse(missing)
        self.assertEqual(rs.by_stock(lots, {}, a, c, str)[1], {"2330", "2454", "2317"})

    def test_payload_starts_from_the_close_before_the_week(self):
        points = [{"date": d, "value": v, "cost": 1000, "taiex": t} for d, v, t in zip(self.DAYS, (1000, 1100, 1045), (100, 101, 102))]
        rows = [(self.DAYS[0], None, None, None), (self.DAYS[1], 100, 1.1, 1.01), (self.DAYS[2], -55, .95, 102 / 101)]
        data = rs.build("week:2026-W52", "u1", points, rows, [["2330", "台積電", 45, 4.5]], True)
        self.assertEqual((data["base"], data["total"], data["you"], data["market"], data["gap"]), ("2026-12-18", 45, 4.5, 2.0, 0))
        self.assertFalse(data["late"])
        self.assertIsNone(rs.build("week:2026-W40", "u1", points, rows, [], True))


class Pages(unittest.TestCase):
    def test_notice_opens_the_right_one(self):
        # 每週的只自動跳出來，不寫進通知台
        self.assertEqual(rs.notices(at(date(2026, 12, 24)), is_open, date(2026, 12, 20), date(2026, 10, 5)), [])
        rows = rs.notices(at(date(2026, 12, 31)), is_open, date(2026, 12, 20), date(2026, 10, 5))
        self.assertEqual([row[1]["event_key"] for row in rows], ["year:2026", "month:2026-12"])
        self.assertEqual(rs.notices(at(date(2026, 12, 31)), is_open, date(2026, 12, 20), None), [])
        import notification_center
        self.assertIn("review", notification_center.CATEGORIES)

    def test_list_escapes_and_ignores_unknown_ids(self):
        page = rs.render_list([(date(2026, 12, 24), "week:2026-W52")], is_open, '"><script>')
        self.assertIn('data-review-open="week:2026-W52"', page)
        self.assertNotIn("<script>", page)
        self.assertNotIn("data-review-auto", page)
        self.assertIn('data-review-auto="year:2026"', rs.render_list([], is_open, "year:2026"))

    def test_strips_match_the_review_they_open(self):
        days = [date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 24)]
        points = [{"date": day, "value": 100, "cost": 100} for day in days]
        rows = [(days[0], None, None, None), (days[1], 1, 1.02, 1.01), (days[2], 1, 1.05, 1), (days[3], -1, .9, 1.02)]
        strip = rs.strips(points, rows, ["week:2026-W52", "week:2026-W40"])
        whole = rs.build("week:2026-W52", "u", points, rows, [], True)
        self.assertEqual(list(strip), ["week:2026-W52"])
        self.assertEqual((strip["week:2026-W52"]["you"], strip["week:2026-W52"]["market"]), (whole["you"], whole["market"]))
        self.assertEqual(strip["week:2026-W52"]["line"], [0, 2.0, 7.1, -3.61])

    def test_every_style_has_its_own_file_and_both_wordings(self):
        folder = ROOT / "static/review/styles"
        self.assertEqual(sorted(p.stem for p in folder.glob("*.js")), [f"{n:02d}" for n in range(1, rs.STYLES + 1)])
        for path in folder.glob("*.js"):
            self.assertRegex(path.read_text(encoding="utf-8"), r"pick\(d|d\.up|versus|d\.lead", path.name)

    def test_app_opens_only_load_the_small_starter(self):
        main = main_source()
        self.assertEqual(re.findall(r'/static/review[^"\']*', main), ["/static/review-boot.js?v=2"])
        self.assertLess((ROOT / "static/review-boot.js").stat().st_size, 6000)


if __name__ == "__main__":
    unittest.main()
