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
        import json
        for states, expected in [(['ok'],'ok'),(['failed','ok'],'partial'),(['partial'],'partial'),(['failed'],'unavailable')]:
            rows = [dict(status=v, checked_at='2026-12-31T00:00:00+00:00') for v in states]
            payload = json.dumps({'items':[], 'sources':rows})
            with patch.object(cloud_daily.subprocess, 'run', return_value=CompletedProcess([],0,payload,'[SKIP] primary')):
                data, result, reports = cloud_daily.collect('news')
                self.assertEqual((data,result),([],expected))
                self.assertEqual([r['status'] for r in reports], states)


class ReaderTests(TestCase):
    def test_video_only_counts_questions_and_untrusted_text(self):
        items = [dict(kind='youtube', title='Title', source='Creator', date='2026-12-22 10:00',
                      url='https://example.org/'+str(n)) for n in range(2)]
        editorial = {'video_format':'question', 'items':{r['url']:{
            'summary_zh':'<script>问题</script>', 'summary_en':'What changed?'} for r in items}}
        page = render(items, {'youtube':'ok','news':'partial'}, '2026-12-22',
                      datetime(2026,12,22,12,tzinfo=cloud_daily.BJ), editorial)
        self.assertIn('News 0 (partial) · Videos 2 · From 1 source', page)
        self.assertIn('视频 2 条 · 收录自 1 个来源', page)
        self.assertEqual(page.count('未核对字幕'), 1)
        self.assertEqual(page.count('观看时留意'), 2)
        self.assertIn('&lt;script&gt;问题', page)
        self.assertIn('id="sec-spotlight"', page)
        self.assertIn('id="sec-anchor-spotlight-cn"', page)
        self.assertIn('class="empty-note"', page)
        self.assertEqual(page.count('class="hero-img"'), 2)


class DailyNewsTests(TestCase):
    def test_new_publishers_retain_precise_time_across_pacific_date_boundary(self):
        from publication_time import source_date
        self.assertEqual({s['name'] for s in news.DAILY_NEWS}, {'TechCrunch','TechRadar','The Decoder'})
        feed = b'<rss><channel><item><title>Release</title><link>https://example.org/a</link><pubDate>Wed, 30 Dec 2026 18:05:00 GMT</pubDate></item></channel></rss>'
        for src in news.DAILY_NEWS:
            rows = news.parse_rss_or_atom(feed, src['name'], src['category'], date(2026,12,31), date(2026,12,30))
            self.assertEqual(source_date(dict(rows[0],kind='news')), 'Dec 30, 10:05 PST')

    def test_distinct_publishers_are_selected_before_second_stories(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        now = datetime.now(cloud_daily.BJ)
        articles = [dict(title='Report', source=src, date=now.strftime('%b %d, %Y'),
                         url=f'https://example.org/{src}/{n}', published_at=now.isoformat())
                    for src in ('A','B','C','D','E') for n in range(3)]
        with TemporaryDirectory() as tmp, patch.object(cloud_daily, 'collect',
                side_effect=lambda kind: (articles if kind=='news' else [], 'ok',[])):
            items,_ = cloud_daily.collect_inputs(Path(tmp),now.date().isoformat(),now)
        self.assertEqual([row['source'] for row in items],list('ABCDEABC'))
        self.assertEqual(items[0]['published_at'],now.isoformat())


class SourceDetailTests(TestCase):
    def test_actual_fallback_zero_is_not_failure(self):
        from rationalist_renderer import source_tables
        scsp = next(spec for spec in news.sources() if spec[0]=='SCSP')
        d = date(2026,12,30)
        with patch.object(news, 'fetch', side_effect=[PermissionError(),b'<rss><channel/></rss>']):
            rows, record = news.run_source(scsp,d,d)
        self.assertEqual(rows,[])
        self.assertEqual(record['status'],'ok')
        self.assertTrue(record['fallback'])
        self.assertEqual(record['count'],0)
        self.assertEqual(record['endpoint'],'https://www.scsp.ai/feed/')
        for lang, expected in [('en','Fallback'),('cn','备用源')]:
            markup=source_tables({'news':[record]},lang)
            self.assertIn(expected,markup)
            self.assertIn('scsp222.substack.com → scsp.ai',markup)
        with patch.object(news,'fetch',side_effect=PermissionError()):
            _, failure = news.run_source(scsp,d,d)
        self.assertIsNone(failure['count'])
        self.assertEqual(failure['status'],'failed')
        self.assertFalse(failure['fallback'])

    def test_primary_success_escaped_labels_and_pacific_daylight_time(self):
        from rationalist_renderer import source_tables
        spec = next(spec for spec in news.sources() if spec[0]=='OpenAI')
        d = date(2026,7,1)
        feed = b'<rss><channel><item><title>A</title><link>https://example.com/a</link><pubDate>Wed, 01 Jul 2026 12:00:00 GMT</pubDate></item></channel></rss>'
        with patch.object(news,'fetch',return_value=feed):
            _, record = news.run_source(spec,d,d)
        self.assertEqual(record['count'],1)
        record.update(name='<unsafe>',checked_at='2026-07-01T12:00:00Z')
        markup = source_tables({'news':[record]},'en')
        self.assertIn('05:00 PDT',markup)
        self.assertIn('&lt;unsafe&gt;',markup)
        self.assertNotIn('Fallback',markup)
