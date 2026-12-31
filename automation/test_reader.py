from datetime import date, datetime
from subprocess import CompletedProcess
from unittest import TestCase
from unittest.mock import patch

import cloud_daily
from collectors import fetch_news as news
from rationalist_renderer import render


class FeedTests(TestCase):
    def test_article_links_and_published_label(self):
        body = ('<a href="/news/policy">Policy</a><a href="//other.com"><h2>No</h2></a>'
                '<a href="/model-update"><span><h3>New model</h3></span></a>')
        self.assertEqual(list(news.headline_paths(body)), ['/model-update'])
        dates = ('<h1>Update</h1><dt>Updated</dt><dd><time dateTime="2026-12-23">Dec 23, 2026</time></dd>')
        self.assertIsNone(news.parse_anthropic_page_date(dates))
        dates += '<dt class="label">Published</dt><dd><time dateTime="2026-12-21">Dec 21, 2026</time></dd>'
        self.assertEqual(news.parse_anthropic_page_date(dates).date(), date(2026, 12, 21))

    def test_broken_rss_retries_next_url_and_filters_old_items(self):
        feed = b'<rss><channel><item><title>Example</title><link>https://example.org/new</link><pubDate>Mon, 21 Dec 2026 19:34:45 GMT</pubDate></item><item><title>Old</title><link>https://example.org/old</link><pubDate>Mon, 07 Dec 2026 19:34:45 GMT</pubDate></item></channel></rss>'
        with patch.object(news, 'fetch', side_effect=[b'<html/>', b'<broken', feed]):
            rows = news.fetch_rss_source('Claude Blog', 'Official Update', ['one','two','three'],
                                         date(2026, 12, 22), date(2026, 12, 21))
        self.assertEqual([r['title'] for r in rows], ['Example'])

    def test_empty_healthy_feeds_and_recovered_endpoints(self):
        for log, expected in [('[OK] RSS', 'ok'), ('[SKIP] URL\n[OK] RSS', 'ok'),
                              ('[FAIL] upstream\n[OK] empty', 'partial'), ('[FAIL] all', 'unavailable')]:
            with patch.object(cloud_daily.subprocess, 'run', return_value=CompletedProcess([], 0, '[]', log)):
                self.assertEqual(cloud_daily.collect('news'), ([], expected))


class ReaderTests(TestCase):
    def test_video_only_counts_questions_and_untrusted_text(self):
        items = [dict(kind='youtube', title='Title', source='Creator', date='2026-12-22 10:00',
                      url='https://example.org/'+str(n)) for n in range(2)]
        editorial = {'video_format':'question', 'items':{r['url']:{
            'summary_zh':'<script>问题</script>', 'summary_en':'What changed?'} for r in items}}
        page = render(items, {'youtube':'ok','news':'partial'}, '2026-12-22',
                      datetime(2026,12,22,12,tzinfo=cloud_daily.BJ), editorial)
        self.assertIn('News 0 (partial) · Videos 2 · 1 source', page)
        self.assertIn('视频 2 条 · 1 个来源', page)
        self.assertEqual(page.count('未核对字幕'), 1)
        self.assertEqual(page.count('观看时留意'), 2)
        self.assertIn('&lt;script&gt;问题', page)
        self.assertNotIn('id="sec-spotlight"', page)
