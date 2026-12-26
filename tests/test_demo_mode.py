"""「先逛逛」：只有清單內的 GET 才認得示範身分，其餘一律當成沒登入。"""
from pathlib import Path
import re
import unittest

from flask import Flask, request

import demo_mode

MAIN = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8-sig")
COOKIE = {"Cookie": demo_mode.COOKIE + "=1"}


class DemoModeTest(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)

    def allowed(self, url, method="GET", headers=COOKIE):
        with self.app.test_request_context(url, method=method, headers=headers):
            return demo_mode.allows(request)

    def test_open_pages(self):
        for url in ("/web/portfolio", "/web/positions?fragment=1", "/web/api/stock-page?code=2330"):
            self.assertTrue(self.allowed(url), url)

    def test_private_pages_and_every_write_stay_closed(self):
        for url in ("/web/settings", "/web/leaderboard", "/web/notifications", "/web/trades", "/web/medals", "/web/review",
                    "/web/admin/users", "/web/quote-lab/holdings", "/web/api/push/config", "/web/api/line-link/status",
                    "/web/api/price-alerts", "/auth/google?mode=bind"):
            self.assertFalse(self.allowed(url), url)
        for path in demo_mode.PAGES | demo_mode.APIS:
            self.assertFalse(self.allowed(path, "POST"), path)

    def test_needs_the_cookie(self):
        self.assertFalse(self.allowed("/web/portfolio", headers={}))

    def test_current_web_user_never_returns_the_demo_user(self):
        # 綁定 Google／LINE 用 current_web_user()，它認得示範身分的話，訪客的帳號會被綁到示範帳號上。
        body = re.search(r"(?ms)^def current_web_user\(.*?(?=^def )", MAIN)[0]
        self.assertNotIn("demo", body)

    def test_forced_refresh_is_dropped(self):
        for url, want in (("/web/positions?fragment=1&refresh=1", "/web/positions?fragment=1"),
                          ("/web/positions?refresh=1", "/web/positions"), ("/web/positions?fragment=1", None)):
            with self.app.test_request_context(url):
                self.assertEqual(demo_mode.without_force(request), want)

    def test_history_starts_after_last_purchase(self):
        from datetime import date
        days = [date(2026, 5, 11), date(2026, 5, 12), date(2026, 5, 13)]
        bars = {row["code"]: {"close_dates": days, "closes": [row["cost"]] * 3} for row in demo_mode.positions()}
        bars["2317"]["closes"][2] = None
        rows = demo_mode.history(bars, {day: 100.0 for day in days})
        self.assertEqual([row["date"] for row in rows], [date(2026, 5, 12)])
        self.assertEqual(rows[0]["value"], rows[0]["cost"])
        self.assertEqual(demo_mode.history({}, {}), [])

    def test_rate_limit(self):
        demo_mode._hits.clear()
        self.assertFalse(any(demo_mode.too_busy(100.0) for _ in range(demo_mode.PER_MINUTE)))
        self.assertTrue(demo_mode.too_busy(101.0))
        self.assertFalse(demo_mode.too_busy(161.0))
        demo_mode._hits.clear()

    def test_banner_only_on_full_pages(self):
        self.assertIn("sb-demo-bar", demo_mode.add_banner('<html><body class="x">hi</body></html>'))
        self.assertEqual(demo_mode.add_banner("<div>片段</div>"), "<div>片段</div>")

    def test_open_routes_exist(self):
        for path in demo_mode.PAGES | demo_mode.APIS:
            sources = [MAIN] + [p.read_text(encoding="utf-8-sig") for p in Path(__file__).parents[1].glob("*.py")
                                if p.name not in ("main.py", "demo_mode.py")]
            self.assertTrue(any(f'"{path}"' in s or f"'{path}'" in s for s in sources), path)


if __name__ == "__main__":
    unittest.main()
