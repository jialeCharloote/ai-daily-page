import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('daily_runtime', Path(__file__).with_name('daily-runtime.py'))
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.scripts = self.root / 'scripts'
        self.scripts.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def collectors(self, news="print('[{\"title\":\"news\"}]')", youtube="print('[]')", x="print('[]')"):
        for name, source in [('news', news), ('youtube', youtube), ('x', x)]:
            (self.scripts / f'fetch_{name}.py').write_text(source)

    def fetch(self):
        return runtime.fetch(self.root, self.scripts, sys.executable, {'news': 3, 'youtube': 3, 'x': 0.2})

    def test_x_failure_does_not_block_news_or_trigger_refetch(self):
        self.collectors(x="import sys; print('[ERROR] unavailable',file=sys.stderr); print('[]')")
        self.assertEqual(self.fetch(), 0)
        status = runtime.cache_status(self.root, runtime.day())
        self.assertTrue(status['ready'])
        self.assertEqual(status['sources']['x']['status'], 'failed')

    def test_x_timeout_is_bounded_and_cleans_temporary_file(self):
        self.collectors(x='import time; time.sleep(10)')
        before = time.monotonic()
        self.assertEqual(self.fetch(), 0)
        self.assertLess(time.monotonic() - before, 3)
        self.assertFalse(list(self.root.rglob('*.tmp')))

    def test_all_core_sources_failed_blocks_publishing(self):
        self.collectors(news='raise RuntimeError("offline")', youtube='raise RuntimeError("offline")')
        self.assertEqual(self.fetch(), 1)
        self.assertFalse(runtime.cache_status(self.root, runtime.day())['ready'])

    def test_bad_json_preserves_old_file_but_marks_it_unusable(self):
        folder = self.root / 'data' / runtime.day()
        runtime.atomic_json(folder / 'news.json', [{'title': 'old'}])
        self.collectors(news="print('broken')", youtube="print('[{\"title\":\"video\"}]')")
        self.assertEqual(self.fetch(), 0)
        self.assertEqual(json.loads((folder / 'news.json').read_text()), [{'title': 'old'}])
        self.assertFalse(runtime.cache_status(self.root, runtime.day())['sources']['news']['usable'])

    def test_stale_cache_is_not_publishable(self):
        self.collectors()
        self.fetch()
        path = self.root / 'data' / runtime.day() / 'news.json'
        old = time.time() - 22000
        os.utime(path, (old, old))
        self.assertFalse(runtime.cache_status(self.root, runtime.day())['ready'])

    def test_parallel_job_is_excluded_and_lock_recovers(self):
        with runtime.lock(self.root, 'fetch'):
            with self.assertRaises(RuntimeError):
                with runtime.lock(self.root, 'fetch'):
                    pass
        with runtime.lock(self.root, 'fetch'):
            pass

    def test_verify_rejects_http_200_stale_homepage(self):
        def stale(*args, **kwargs):
            return io.BytesIO('<title>AI Daily — October 29, 2026</title>'.encode())
        self.assertEqual(runtime.verify('2026-12-18', self.root, timeout=0, opener=stale), 1)
        self.assertFalse((self.root / 'last-success.json').exists())

    def test_verify_requires_both_urls_and_records_success(self):
        urls = []
        def fresh(request, **kwargs):
            urls.append(request.full_url)
            return io.BytesIO('<title>AI Daily — December 18, 2026</title>'.encode())
        self.assertEqual(runtime.verify('2026-12-18', self.root, timeout=0, opener=fresh), 0)
        self.assertEqual(len(urls), 2)
        self.assertEqual(json.loads((self.root / 'last-success.json').read_text())['day'], '2026-12-18')


if __name__ == '__main__':
    unittest.main()
