import gzip
import json
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import cloud_daily as cloud
from collectors.fetch_news import parse_rss_or_atom, RSS_SOURCES
from rationalist_renderer import render
from reader_picks import published_keys, story_key, top_picks


class SelectionTests(TestCase):
    def test_video_aliases_and_meaningful_query(self):
        for variant in ('https://youtu.be/AbC?t=30', 'https://youtube.com/shorts/AbC',
                        'https://www.youtube.com/watch?v=AbC&list=other'):
            self.assertEqual(story_key(variant), 'youtube:AbC')
        self.assertNotEqual(story_key('https://example.org/?id=2'), story_key('https://example.org/?id=3'))
        self.assertEqual(story_key('https://www.example.org/a/?utm_source=rss#post'), story_key('https://example.org/a'))

    def test_only_last_seven_published_days(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for d in [1, 2, 7, 8, 9]:
                cloud.save(root / 'editions' / f'2026-10-0{d}.json',
                           {'published': d!=7, 'items':[{'url':f'https://youtu.be/{d}'}]})
            self.assertEqual(published_keys(root, '2026-10-09'), {'youtube:2','youtube:8'})

    def test_repeat_filter_before_source_limit(self):
        now = datetime.now(cloud.BJ)
        day = now.date().isoformat()
        rows = [dict(title='Item', source='News', date=now.strftime('%b %d, %Y'),
                     url=f'https://example.org/{i}?utm_medium=rss') for i in range(6)]
        with TemporaryDirectory() as tmp, patch.object(cloud, 'collect', side_effect=lambda k: (rows if k=='news' else [],'ok',[])):
            items,_ = cloud.collect_inputs(Path(tmp),day,now,{story_key(f'https://example.org/{i}') for i in range(3)})
        self.assertEqual([i['url'] for i in items], [r['url'] for r in rows[3:]])

    def test_only_repeats_preserve_page_and_skip_generation(self):
        with TemporaryDirectory() as tmp, patch.dict('os.environ', {'OPENAI_API_KEY':'dummy'}), \
             patch.object(cloud,'collect_inputs',return_value=([],{})), patch.object(cloud,'verify') as verify, \
             patch.object(cloud,'api') as request:
            repo = Path(tmp)
            (repo/'index.html').write_text('previous')
            cloud.generate(repo)
            verify.assert_called_once_with(repo)
            request.assert_not_called()
            self.assertEqual((repo/'index.html').read_text(),'previous')

    def test_gzip_and_official_feeds(self):
        self.assertTrue({'Google DeepMind','Hugging Face','MIT Technology Review'} <= {s['name'] for s in RSS_SOURCES})
        feed = b'<rss><channel><item><title>A</title><link>https://example.org/a</link><pubDate>Mon, 21 Dec 2026 01:00:00 GMT</pubDate></item></channel></rss>'
        rows = parse_rss_or_atom(gzip.compress(feed),'Example','Official Update',date(2026,12,21),date(2026,12,20))
        self.assertEqual(len(rows),1)


class PicksTests(TestCase):
    def setUp(self):
        self.items = [dict(id=str(i),kind='news',source='A' if i<3 else 'B',date='Dec 21, 2026',
                           title='Test',url=f'https://example.org/{i}') for i in range(4)]
        self.rows = {r['id']:dict(title_en='Title',title_zh='标题',summary_en='Summary',summary_zh='摘要',
                                  priority=4,lens='career',why_en='<check>',why_zh='核实') for r in self.items}
        self.rows['3']['lens']='product'

    def test_schema_to_bilingual_page(self):
        result = dict(items=self.rows,spotlight_id='0',youtube_id='')
        response = {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(result)}]}]}
        with patch.object(cloud,'api',return_value=response) as api:
            ed = cloud.make_editorial(self.items,'dummy')
            api.assert_called_once()
        picks = top_picks(self.items,ed)
        self.assertEqual([p['id'] for p in picks],['0','3','1'])
        self.assertEqual(len(top_picks(self.items[:1],ed)),1)
        page = render(self.items,{'news':'ok','youtube':'ok'},'2026-12-21',datetime.now(cloud.BJ),ed)
        self.assertEqual(page.count('class="pick-meta"'),6)
        self.assertEqual(page.count('&lt;check&gt;'),7)
        self.assertEqual(page.count('核实'),7)
        self.assertEqual(page.count('<details class="impact">'),8)
        self.assertIn('今日必读 · Top 3',page)

    def test_reject_incomplete_or_invalid_guidance(self):
        for field, value in [('priority',True),('priority',6),('why_zh',' '),('lens','unknown')]:
            rows = [dict(row,id=k) for k,row in self.rows.items()]
            rows[0][field]=value
            with self.assertRaises(ValueError):
                cloud.validate_editorial(dict(items=rows,spotlight_id='0',youtube_id=''),self.items)
