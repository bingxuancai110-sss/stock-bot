"""Close-publish retry cooldown and working-set memory measure (functions only)."""
import ast
import datetime
import unittest
from unittest.mock import mock_open, patch

from main_function_loader import functions_tree


class CloseRetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        names = {'_close_retry_seconds', '_taiwan_post_close', '_background_work_memory_safe'}
        tree = functions_tree(names)
        cls.code = {n.name: compile(ast.Module(body=[n], type_ignores=[]), '<t>', 'exec')
                    for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names}

    def ns(self, **extra):
        ns = dict(CLOSE_PUBLISH_RETRY_SECONDS=60, datetime=datetime, **extra)
        ns.setdefault('is_twse_trading_day', lambda *_: True)
        exec(self.code['_taiwan_post_close'], ns)
        exec(self.code['_close_retry_seconds'], ns)
        exec(self.code['_background_work_memory_safe'], ns)
        return ns

    def test_retry_is_short_while_closes_are_published(self):
        ns = self.ns(taiwan_now=lambda: datetime.datetime(2026, 12, 21, 13, 50))
        self.assertEqual(ns['_close_retry_seconds'](300), 60)
        self.assertEqual(ns['_close_retry_seconds'](30), 30)

    def test_retry_unchanged_before_close_and_late_evening(self):
        ns = self.ns(taiwan_now=lambda: datetime.datetime(2026, 12, 21, 10, 0))
        self.assertEqual(ns['_close_retry_seconds'](300), 300)
        late = datetime.datetime(2026, 12, 21, 16, 0)
        self.assertEqual(ns['_close_retry_seconds'](300, late), 300)

    def test_memory_guard_ignores_inactive_page_cache(self):
        files = {
            '/sys/fs/cgroup/memory.current': str(460 * 1024**2),
            '/sys/fs/cgroup/memory.stat': 'anon 1\ninactive_file %d\n' % (160 * 1024**2),
        }

        def fake_open(path, *a, **k):
            if path not in files:
                raise OSError(path)
            return mock_open(read_data=files[path])()

        ns = self.ns(_current_process_rss_bytes=lambda: 290 * 1024**2, RENDER_MEMORY_LIMIT_MB=512)
        with patch('builtins.open', fake_open):
            self.assertTrue(ns['_background_work_memory_safe'](reserve_mb=200))   # 300 < 312
            self.assertFalse(ns['_background_work_memory_safe'](reserve_mb=240))  # 300 >= 272


if __name__ == '__main__':
    unittest.main()
