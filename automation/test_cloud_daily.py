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
        self.day=now.strftime('%Y-%m-%d')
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
        with patch.object(m,'collect',return_value=([],'unavailable')):
            with self.assertRaises(ValueError):m.generate(self.repo)
        self.assertEqual((self.repo/'index.html').read_text(),'previous')

if __name__=='__main__':unittest.main()
