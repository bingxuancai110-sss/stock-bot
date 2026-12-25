"""自選股群組：一鍵匯入、換名單、該賣了、買法標籤。"""
import json
import unittest
from pathlib import Path

import watch_groups as wg


def month(codes, watch=False):
    rows = [{"code": code, "place": n + 1} for n, code in enumerate(codes)]
    return {"watch": rows} if watch else {"book": {"holdings": {row["code"]: {"place": row["place"]} for row in rows}, "sell": {}, "buy": []}}


class Shelf:
    """記憶體版的 watchlists、watch_groups、positions、position_tags，只認得 watch_groups.py 用到的 SQL。"""

    def __init__(self, watch=(), held=()):
        self.watch, self.groups, self.tags, self.held, self.rows = set(watch), {}, {}, list(held), []

    def execute(self, sql, args=()):
        sql, self.rows = " ".join(sql.split()), []
        if sql.startswith("SELECT code FROM watchlists"):
            self.rows = [(c,) for c in sorted(self.watch)]
        elif sql.startswith("SELECT COUNT(*) FROM watchlists"):
            self.rows = [(len(self.watch),)]
        elif sql.startswith("INSERT INTO watchlists"):
            self.rows = [] if args[1] in self.watch else [(args[1],)]
            self.watch.add(args[1])
        elif sql.startswith("DELETE FROM watchlists"):
            self.watch -= set(args[1])
        elif sql.startswith("SELECT DISTINCT code FROM positions"):
            self.rows = [(c,) for c in set(self.held)]
        elif sql.startswith("SELECT COUNT(*) FROM positions"):
            self.rows = [(self.held.count(args[1]),)]
        elif sql.startswith("SELECT code, tag"):
            self.rows = list(self.tags.items())
        elif sql.startswith("INSERT INTO position_tags"):
            self.tags[args[1]] = args[2]
        elif sql.startswith("DELETE FROM position_tags") and "tag = %s" in sql:
            self.tags = {code: tag for code, tag in self.tags.items() if tag != args[1]}
        elif sql.startswith("DELETE FROM position_tags"):
            self.tags.pop(args[1], None)
        elif sql.startswith("SELECT id, name, size, stocks"):
            self.rows = [(key, name, size, json.loads(stocks)) for key, (name, size, stocks) in self.groups.items()]
        elif sql.startswith("INSERT INTO watch_groups"):
            self.groups[args[1]] = args[2:]
        elif sql.startswith("DELETE FROM watch_groups"):
            self.groups.pop(args[1])
        elif "pg_advisory_xact_lock" not in sql:
            raise AssertionError(sql)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def look(shelf, state, source="month"):
    page = wg.view(shelf, "u", {source: state})
    return page, next(g for g in page["groups"] if g["id"] == source)


class ImportTests(unittest.TestCase):
    def test_import_fills_one_group_and_never_touches_holdings(self):
        shelf = Shelf(watch=["2330"], held=["2412"])
        wg.do_import(shelf, "u", "month", 10, month(["3029", "2330"]))
        page, group = look(shelf, month(["3029", "2330"]))
        self.assertEqual(group["name"], "每月換")
        self.assertEqual([(r["c"], r["place"]) for r in group["rows"]], [("3029", 1), ("2330", 2)])
        self.assertEqual(shelf.held, ["2412"])
        self.assertEqual(shelf.tags, {})

    def test_new_list_swaps_but_keeps_what_the_user_added(self):
        shelf = Shelf(watch=["2330"])
        wg.do_import(shelf, "u", "month", 10, month(["3029", "2330", "6221"]))
        _, group = look(shelf, month(["6221", "8213"]))
        self.assertEqual((group["come"], sorted(group["leave"])), (["8213"], ["2330", "3029"]))
        wg.do_import(shelf, "u", "month", 10, month(["6221", "8213"]))
        _, group = look(shelf, month(["6221", "8213"]))
        self.assertEqual([r["c"] for r in group["rows"]], ["6221", "8213"])
        self.assertEqual(shelf.watch, {"2330", "6221", "8213"})

    def test_followed_holding_stays_as_due_until_sold(self):
        shelf = Shelf()
        wg.do_import(shelf, "u", "month", 10, month(["3029", "6221"]))
        shelf.held.append("3029")
        wg.bought(shelf, "u", "3029", "month")
        wg.do_import(shelf, "u", "month", 10, month(["6221", "8213"]))
        _, group = look(shelf, month(["6221", "8213"]))
        self.assertEqual([(r["c"], r["due"]) for r in group["rows"]], [("6221", False), ("8213", False), ("3029", True)])
        self.assertEqual(group["leave"], [])
        shelf.held.clear()
        _, group = look(shelf, month(["6221", "8213"]))
        self.assertEqual([r["c"] for r in group["rows"]], ["6221", "8213"])
        self.assertNotIn("3029", shelf.watch)

    def test_old_holding_is_never_told_to_sell(self):
        shelf = Shelf(held=["2330"])
        wg.do_import(shelf, "u", "month", 10, month(["2330", "6221"]))
        _, group = look(shelf, month(["6221"]))
        self.assertFalse(any(r["due"] for r in group["rows"]))

    def test_watch_only_list_imports_but_is_not_live(self):
        shelf = Shelf()
        wg.do_import(shelf, "u", "month", 10, month(["3029"], watch=True))
        _, group = look(shelf, month(["3029"], watch=True))
        self.assertFalse(group["live"])

    def test_refuses_empty_list_and_unknown_size(self):
        for source, size, state in (("month", 10, {}), ("week", 4, {}), ("day", 3, {})):
            with self.assertRaises(wg.Refused):
                wg.do_import(Shelf(), "u", source, size, state)


class OwnGroupTests(unittest.TestCase):
    def test_make_rename_delete_keeps_the_stocks(self):
        shelf = Shelf(watch=["2330", "2412"])
        made = wg.do_save(shelf, "u", "", " 存股 ", ["2330", "9999"], [])
        self.assertEqual([r["c"] for r in wg.groups(shelf, "u")[0]["stocks"]], ["2330"])
        wg.do_save(shelf, "u", made, "長抱", ["2412"], ["2330"])
        self.assertEqual((wg.groups(shelf, "u")[0]["name"], wg.groups(shelf, "u")[0]["stocks"]), ("長抱", [{"c": "2412"}]))
        wg.do_delete(shelf, "u", made)
        self.assertEqual(shelf.watch, {"2330", "2412"})

    def test_names_are_checked(self):
        shelf = Shelf()
        wg.do_save(shelf, "u", "", "存股", [], [])
        for name in ("", "存股", "每週換"):
            with self.assertRaises(wg.Refused):
                wg.do_save(shelf, "u", "", name, [], [])

    def test_remove_takes_it_out_of_every_group(self):
        shelf = Shelf(watch=["2330"])
        wg.do_save(shelf, "u", "", "存股", ["2330"], [])
        wg.do_remove(shelf, "u", ["2330"])
        self.assertEqual((shelf.watch, wg.groups(shelf, "u")[0]["stocks"]), (set(), []))


class TagTests(unittest.TestCase):
    def test_rebuying_without_a_group_drops_the_old_label(self):
        shelf = Shelf(held=["3029"])
        shelf.tags["3029"] = "month"
        wg.bought(shelf, "u", "3029", "")
        self.assertEqual(shelf.tags, {})

    def test_adding_to_a_labelled_holding_keeps_it(self):
        shelf = Shelf(held=["3029", "3029"])
        shelf.tags["3029"] = "month"
        wg.bought(shelf, "u", "3029", "")
        self.assertEqual(shelf.tags, {"3029": "month"})


    def test_choice_in_the_form_always_wins(self):
        """新增交易裡選了哪一組就是哪一組；選「其他」連加碼的也拿掉。"""
        shelf = Shelf(held=["3029", "3029"])
        shelf.tags["3029"] = "month"
        wg.bought(shelf, "u", "3029", "week")
        self.assertEqual(shelf.tags, {"3029": "week"})
        wg.bought(shelf, "u", "3029", "none")
        self.assertEqual(shelf.tags, {})

    def test_imported_lists_are_offered_but_nothing_is_labelled(self):
        """庫存裡剛好也在名單上的，只拿來問，不能自己標。"""
        shelf = Shelf(held=["3029"])
        wg.do_import(shelf, "u", "month", 10, month(["3029", "6221"]))
        wg.do_save(shelf, "u", "", "我的", ["3029"], [])
        self.assertEqual(wg.holding_groups(shelf, "u")[1], {"month": ["3029", "6221"]})
        self.assertEqual(shelf.tags, {})


    def test_own_named_group(self):
        """自己取名的組別：能新增、能標，刪掉群組後持股回到其他。"""
        shelf = Shelf(held=["3029"])
        made = wg.new_tag(shelf, "u", " 佈局 ")
        self.assertEqual(wg.new_tag(shelf, "u", "佈局"), made)
        self.assertEqual(wg.new_tag(shelf, "u", "每週換"), "week")
        wg.bought(shelf, "u", "3029", made)
        self.assertEqual(wg.holding_groups(shelf, "u"), ({"3029": made}, {}, {made: "佈局"}))
        wg.do_delete(shelf, "u", made)
        self.assertEqual(shelf.tags, {})
        for name in ("其他", "五個字太長", ""):
            with self.assertRaises(wg.Refused):
                wg.new_tag(shelf, "u", name)

    def test_unknown_group_is_never_saved(self):
        shelf = Shelf(held=["3029"])
        with self.assertRaises(wg.Refused):
            wg.set_tag(shelf, "u", "3029", "gdeadbeef")
        wg.bought(shelf, "u", "3029", "gdeadbeef")
        self.assertEqual(shelf.tags, {})


class ButtonTests(unittest.TestCase):
    def test_button_follows_the_group(self):
        shelf, state = Shelf(), month(["3029"])
        self.assertIn("一鍵匯入自選股", wg.button("month", 10, state, None))
        wg.do_import(shelf, "u", "month", 10, state)
        group = wg.groups(shelf, "u")[0]
        self.assertIn("去看", wg.button("month", 10, state, group))
        self.assertIn("換成新名單", wg.button("month", 10, month(["6221"]), group))
        self.assertEqual(wg.button("month", 10, {}, None), "")

    def test_new_tables_are_closed_to_the_public_api(self):
        text = " ".join(wg.SCHEMA)
        for table in ("watch_groups", "position_tags"):
            self.assertIn(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", text)

    def test_hidden_side_really_disappears(self):
        """切回庫存時，自選股那一塊的外框要收起來，不能疊在庫存上面。"""
        source = (Path(__file__).resolve().parents[1] / "static" / "watch-groups.js").read_text(encoding="utf-8")
        self.assertIn(":host([hidden]){display:none!important}", source)

    def test_buying_from_the_all_view_still_picks_the_group(self):
        """用戶在自選股「全部」按「我買了」，以前沒帶組別，買進後庫存看不出是哪一組。"""
        root = Path(__file__).resolve().parents[1]
        source = (root / "static" / "watch-groups.js").read_text(encoding="utf-8")
        self.assertIn("if (group) pick(group.id); else suggest(code);", source)
        page = (root / "main.py").read_text(encoding="utf-8")
        for value in ("week", "month", "none"):
            self.assertIn(f'name="position_tag" value="{value}"', page)

    def test_holdings_can_be_sorted_and_filtered_by_group(self):
        root = Path(__file__).resolve().parents[1]
        page = (root / "main.py").read_text(encoding="utf-8")
        self.assertIn('data-p3-sort="group"', page)
        self.assertIn('<option value="group">', page)
        self.assertEqual(page.count(' data-sort-group="{'), 2)
        source = (root / "static" / "watch-groups.js").read_text(encoding="utf-8")
        self.assertIn("filter === chip.dataset.wgChip ? '*' : chip.dataset.wgChip", source)

    def test_group_name_box_does_not_zoom_the_iphone(self):
        """iPhone 點到小於 16px 的輸入框會放大整頁；font 簡寫裡放 inherit 整句會失效，字就變回 13px。"""
        source = (Path(__file__).resolve().parents[1] / "static" / "watch-groups.js").read_text(encoding="utf-8")
        self.assertRegex(source, r"input\[type=text\]\{[^}]*font-size:16px")
        for text in (source, wg.BUTTON_CSS):
            self.assertNotRegex(text, r"font:[^;}]*px[^;}]* inherit")


if __name__ == "__main__":
    unittest.main()
