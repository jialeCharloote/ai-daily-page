import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
import cloud_daily as m


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.repo=Path(self.tmp.name)
        (self.repo/'archive').mkdir()
        (self.repo/'archive/index.html').write_text('<ul class="issues"><li><a href="2026-01-01.html">Old</a></li></ul>')
        (self.repo/'automation').mkdir()
        m.save(self.repo/'automation/styles.json',{'styles':[
            {'id':'a','prompt':'A','enabled':True,'last_used':None},
            {'id':'b','prompt':'B','enabled':True,'last_used':None}]})
        now=datetime.now(m.BJ)
        self.day=m.edition_key(now)
        self.items=[{'id':'0','title':'AI research','source':'News','date':now.strftime('%b %d, %Y'),
                     'url':'https://example.com/news','kind':'news','feed_excerpt':'A research update'},
                    {'id':'1','title':'AI workflows','source':'Greg Isenberg','date':now.strftime('%Y-%m-%d %H:%M'),
                     'url':'https://youtube.com/watch?v=test','kind':'youtube','feed_excerpt':''}]
        self.result={'items':[{'id':r['id'],'title_en':r['title'],'title_zh':'标题',
                              'summary_en':'Source-based lead','summary_zh':'来源摘要','priority':4,'lens':'product',
                              'why_en':'Check the rollout scope.','why_zh':'核对上线范围。'} for r in self.items],
                     'spotlight_id':'0','youtube_id':'1'}
        self.editorial=m.validate_editorial(self.result,self.items)
        self.sources={'news':'ok','youtube':'ok','x':'not-configured'}
        self.key=patch.dict(os.environ,{'OPENAI_API_KEY':'unit-test-only'});self.key.start()
    def tearDown(self): self.key.stop();self.tmp.cleanup()
    def seed(self):
        m.save(self.repo/'editions'/f'{self.day}.json',{'day':self.day,'items':self.items,
              'sources':self.sources,'covers':{}})
    def cover(self,key,style,lead,role):
        return b'\xff\xd8\xff'+(role.encode()*300),'test prompt'
    def test_schema_requires_every_source_and_section_specific_leads(self):
        schema=m.editorial_schema(self.items)
        self.assertEqual(schema['properties']['items']['required'],['0','1'])
        self.assertFalse(schema['properties']['items']['additionalProperties'])
        self.assertEqual(schema['properties']['spotlight_id']['enum'],['0'])
        self.assertEqual(schema['properties']['youtube_id']['enum'],['1'])
    def test_unknown_id_rejected(self):
        self.result['items'][0]['id']='invented'
        with self.assertRaises(ValueError): m.validate_editorial(self.result,self.items)
    def test_cross_section_lead_rejected(self):
        self.result['youtube_id']='0'
        with self.assertRaises(ValueError): m.validate_editorial(self.result,self.items)
    def test_two_covers_both_languages_archive_and_idempotent_rerun(self):
        self.seed()
        with patch.object(m,'make_editorial',return_value=self.editorial) as edit,patch.object(m,'make_cover',side_effect=self.cover) as cover:
            m.generate(self.repo);m.generate(self.repo)
        self.assertEqual(edit.call_count,1);self.assertEqual(cover.call_count,2)
        status=m.verify(self.repo)
        self.assertNotEqual(status['covers']['spotlight']['sha256'],status['covers']['youtube']['sha256'])
        self.assertNotEqual(status['covers']['spotlight']['style'],status['covers']['youtube']['style'])
        self.assertIn('2026-01-01.html',(self.repo/'archive/index.html').read_text())
    def test_failed_second_cover_preserves_live_page_and_successful_call(self):
        self.seed();(self.repo/'index.html').write_text('previous successful issue')
        def fail_second(key,style,lead,role):
            if role=='youtube': raise TimeoutError()
            return self.cover(key,style,lead,role)
        with patch.object(m,'make_editorial',return_value=self.editorial),patch.object(m,'make_cover',side_effect=fail_second):
            with self.assertRaises(TimeoutError):m.generate(self.repo)
        self.assertEqual((self.repo/'index.html').read_text(),'previous successful issue')
        with patch.object(m,'make_cover') as cover:
            with self.assertRaises(RuntimeError):m.generate(self.repo)
            cover.assert_not_called()
        with patch.object(m,'make_cover',side_effect=self.cover) as cover:
            m.generate(self.repo,retry_failed=True)
            self.assertEqual(cover.call_count,1)
        m.verify(self.repo)
    def test_duplicate_images_rejected(self):
        self.seed()
        with patch.object(m,'make_editorial',return_value=self.editorial),patch.object(m,'make_cover',return_value=(b'\xff\xd8\xff'+b'a'*3000,'test')):
            with self.assertRaises(ValueError):m.generate(self.repo)
        self.assertFalse((self.repo/'index.html').exists())
    def test_path_traversal_in_cover_cache_rejected(self):
        self.assertFalse(m.cover_valid(self.repo,{'file':'../key','status':'generated'}))
    def test_image_mutation_detected(self):
        self.seed()
        with patch.object(m,'make_editorial',return_value=self.editorial),patch.object(m,'make_cover',side_effect=self.cover):m.generate(self.repo)
        (self.repo/'covers'/f'{self.day}-spotlight.jpg').write_bytes(b'changed')
        with self.assertRaises(ValueError):m.verify(self.repo)
    def test_failed_editorial_not_automatically_rebilled(self):
        self.seed()
        with patch.object(m,'make_editorial',side_effect=TimeoutError()) as edit:
            with self.assertRaises(TimeoutError):m.generate(self.repo)
            with self.assertRaises(RuntimeError):m.generate(self.repo)
        self.assertEqual(edit.call_count,1)
    def test_empty_or_failed_feed_preserves_existing_edition(self):
        (self.repo/'index.html').write_text('previous')
        with patch.object(m,'collect',return_value=([],'unavailable',[])):
            with self.assertRaises(ValueError):m.generate(self.repo)
        self.assertEqual((self.repo/'index.html').read_text(),'previous')

    def morning(self, video_only=False):
        if video_only:
            self.items=self.items[1:]
            self.result['items']=self.result['items'][1:]
            self.result['spotlight_id']=''
            self.editorial=m.validate_editorial(self.result,self.items)
        self.seed()
        with patch.object(m,'make_editorial',return_value=self.editorial),patch.object(m,'make_cover',side_effect=self.cover):
            m.generate(self.repo)
        self.file=self.repo/'editions'/f'{self.day}.json'
        morning=json.loads(self.file.read_text())
        now=datetime.now(m.BJ)
        morning['collected_at']=(now-m.timedelta(hours=8)).isoformat()
        m.save(self.file,morning)
        self.news=dict(title='Afternoon report',source='News',url='https://example.com/new',
                       date=now.strftime('%b %d, %Y'),published_at=(now-m.timedelta(hours=1)).isoformat())
        return morning

    def afternoon_copy(self,items,key):
        self.assertEqual([i['url'] for i in items],[self.news['url']])
        return {'items':{self.news['url']:dict(title_en='Afternoon report',title_zh='新报道')},
                'spotlight_url':self.news['url']}

    def test_afternoon_appends_once_without_changing_leads_or_videos(self):
        before=self.morning()
        data=[dict(self.news,url='https://example.com/news?utm_source=RSS',title='Reposted'),
              self.news,dict(self.news,url='https://example.com/copy',title='Afternoon Report!')]
        with patch.object(m,'collect',return_value=(data,'ok',[])) as collect, \
             patch.object(m,'make_editorial',side_effect=self.afternoon_copy) as edit,patch.object(m,'make_cover') as cover:
            m.generate(self.repo,afternoon=True)
            m.generate(self.repo,afternoon=True)
            self.assertEqual(collect.call_args_list, [unittest.mock.call('news')]*2)
            cover.assert_not_called()
            edit.assert_called_once()
        result=json.loads(self.file.read_text())
        self.assertEqual(result['items'][:-1],before['items'])
        self.assertEqual(len({r['id'] for r in result['items']}),3)
        self.assertEqual(result['covers'],before['covers'])
        self.assertEqual(result['editorial']['spotlight_url'],before['editorial']['spotlight_url'])
        self.assertEqual(m.verify(self.repo)['item_count'],3)
        self.assertIn('下午新增',(self.repo/'index.html').read_text())
        self.assertEqual((self.repo/'archive/index.html').read_text().count(self.day+'.html'),1)

    def test_no_updates_refresh_only_collection_metadata_and_pages(self):
        before=self.morning()
        original=m.verify(self.repo)
        untouched={p:p.read_bytes() for p in self.repo.rglob('*') if p.is_file()
                   and p not in [self.repo/'index.html',self.repo/'archive'/f'{self.day}.html',
                                 self.file,self.repo/'publication-status.json']}
        for data in ([],[dict(self.news,published_at=before['collected_at'])],
                     [dict(self.news,url='https://example.com/news?utm_source=x')]):
            with patch.object(m,'collect',return_value=(data,'ok',[])),patch.object(m,'api') as api:
                m.generate(self.repo,afternoon=True)
                api.assert_not_called()
            status=m.verify(self.repo)
            self.assertEqual(status['compiled_at'],original['compiled_at'])
            self.assertEqual(status['covers'],original['covers'])
            self.assertIn('news',status['source_checked_at'])
            updated=json.loads(self.file.read_text())
            self.assertEqual(updated.pop('source_checked_at'),status['source_checked_at'])
            self.assertEqual(updated.pop('source_reports'), {'news':[]})
            before.pop('source_reports',None)
            self.assertEqual(updated,before)
        self.assertEqual(untouched,{p:p.read_bytes() for p in untouched})

    def test_bootstrap_then_news_only_refresh_preserves_channel_details(self):
        before = self.morning()
        before.pop('source_reports')
        m.save(self.file,before)
        reports = {kind:m.unavailable_reports(kind) for kind in ('news','youtube')}
        for rows in reports.values():
            for row in rows:
                row.update(count=0,status='ok')
        with patch.object(m,'collect',side_effect=lambda kind: ([], 'ok', reports[kind])),patch.object(m,'api') as api:
            m.generate(self.repo)
            api.assert_not_called()
        meta = m.verify(self.repo)
        self.assertEqual(meta['source_reports'],reports)
        self.assertEqual(len(reports['youtube']),10)
        self.assertEqual(len(reports['news']),18)
        self.assertEqual(len({row['name'] for row in reports['news']}),18)
        new = m.unavailable_reports('news')
        with patch.object(m,'collect',return_value=([], 'unavailable', new)) as collect,patch.object(m,'api') as api:
            m.generate(self.repo,afternoon=True)
            api.assert_not_called()
            collect.assert_called_once_with('news')
        refreshed = m.verify(self.repo)
        self.assertEqual(refreshed['source_reports'],{'news':new,'youtube':reports['youtube']})
        self.assertEqual(json.loads(self.file.read_text())['source_reports'],refreshed['source_reports'])
        for path in [self.repo/'index.html', self.repo/'archive'/f'{self.day}.html']:
            page = path.read_text()
            self.assertEqual(page.count('<table class="feed-table">'),4)
            self.assertEqual(page.count('class="feed-failed"'),36)
            self.assertEqual(page.count('class="feed-ok"'),20)
            self.assertIn('18', page)
            self.assertIn('YouTube · 10/10', page)
            self.assertIn('<td>—</td>', page)
            self.assertIn('<td>0</td>', page)

    def test_health_tracks_outage_and_recovery_without_new_items(self):
        self.morning()
        for health in ('partial','unavailable','ok'):
            with patch.object(m,'collect',return_value=([],health,[])),patch.object(m,'api') as api:
                m.generate(self.repo,afternoon=True)
                api.assert_not_called()
            status=m.verify(self.repo)
            self.assertEqual(status['sources']['news'],health)
            self.assertEqual(status['sources']['youtube'],'ok')
            self.assertEqual(status['sources'],json.loads(self.file.read_text())['sources'])
            for path in [self.repo/'index.html', self.repo/'archive'/f'{self.day}.html']:
                text=path.read_text()
                self.assertIn('最近采集',text)
                self.assertIn('Last checked',text)
                self.assertEqual('部分来源失败' in text,health=='partial')
                self.assertEqual('(partial)' in text,health=='partial')
                self.assertEqual('采集不可用' in text,health=='unavailable')

    def test_empty_next_day_refreshes_previous_edition_without_redating(self):
        self.morning()
        original=m.verify(self.repo)
        with patch.object(m,'edition_key',return_value='2035-01-01'), \
             patch.object(m,'collect',side_effect=lambda kind: ([], 'partial' if kind=='youtube' else 'ok',[])), \
             patch.object(m,'api') as api:
            m.generate(self.repo)
            api.assert_not_called()
        current=m.verify(self.repo)
        self.assertEqual(current['day'],self.day)
        self.assertEqual(current['compiled_at'],original['compiled_at'])
        self.assertEqual(current['sources']['youtube'],'partial')
        self.assertEqual(set(current['source_checked_at']),{'news','youtube'})
        self.assertFalse((self.repo/'archive/2035-01-01.html').exists())

    def test_video_only_morning_and_failed_supplement_retry(self):
        before=self.morning(video_only=True)
        page=(self.repo/'index.html').read_bytes()
        with patch.object(m,'collect',return_value=([self.news],'ok',[])), \
             patch.object(m,'make_editorial',side_effect=self.afternoon_copy) as edit, \
             patch.object(m,'make_cover',side_effect=TimeoutError()):
            with self.assertRaises(TimeoutError):m.generate(self.repo,afternoon=True)
            with self.assertRaises(RuntimeError):m.generate(self.repo,afternoon=True)
            edit.assert_called_once()
        self.assertEqual(page,(self.repo/'index.html').read_bytes())
        self.assertEqual(before['items'],json.loads(self.file.read_text())['items'])
        with patch.object(m,'make_cover',side_effect=self.cover) as cover,patch.object(m,'make_editorial') as edit:
            m.generate(self.repo,afternoon=True,retry_failed=True)
            cover.assert_called_once()
            edit.assert_not_called()
        status=m.verify(self.repo)
        self.assertEqual(status['item_count'],2)
        self.assertEqual(status['covers']['youtube']['sha256'],before['covers']['youtube']['sha256'])

    def test_same_pacific_issue_during_summer_winter_and_dst_changes(self):
        pacific=m.ZoneInfo('America/Los_Angeles')
        for day in ('2026-07-01','2026-12-31','2026-03-08','2026-11-01'):
            base=datetime.fromisoformat(day).replace(tzinfo=pacific)
            self.assertEqual(m.edition_key(base.replace(hour=8)),m.edition_key(base.replace(hour=16)))
            self.assertNotEqual(m.edition_key(base),m.edition_key(base+m.timedelta(days=1)))

if __name__=='__main__':unittest.main()
