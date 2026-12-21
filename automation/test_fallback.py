import importlib.util
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

spec=importlib.util.spec_from_file_location('fallback',Path(__file__).with_name('publish-fallback.py'))
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/'runtime'
        self.repo=Path(self.tmp.name)/'repo'
        self.now=datetime(2026,12,22,6,tzinfo=m.BJ)
        self.day='2026-12-22'
        self.data=self.root/'data'/self.day
        self.data.mkdir(parents=True)
        (self.repo/'archive').mkdir(parents=True)
        (self.repo/'archive/index.html').write_text('<ul class="issues"><li><a href="2026-12-18.html">Old edition</a></li></ul>')
        self.manifest={'sources':{'news':{'status':'partial'},'youtube':{'status':'failed'},'x':{'status':'failed'}}}
        self.save('fetch-status.json',self.manifest)
        self.items=[{'title':'<script>alert(1)</script>','source':'Test source','date':'Dec 21, 2026','url':'https://example.com/a'}]
        self.save('news.json',self.items)
    def tearDown(self): self.tmp.cleanup()
    def save(self,name,data):
        p=self.data/name
        p.write_text(json.dumps(data))
        os.utime(p,(self.now.timestamp()-60,)*2)
    def test_stale_source_blocks(self):
        os.utime(self.data/'news.json',(self.now.timestamp()-22000,)*2)
        with self.assertRaises(ValueError): m.build(self.root,self.repo,self.day,self.now)
        self.assertFalse((self.repo/'index.html').exists())
    def test_failed_source_excluded(self):
        self.manifest['sources']['news']['status']='failed'
        self.save('fetch-status.json',self.manifest)
        with self.assertRaises(ValueError): m.select(self.root,self.day,self.now)
    def test_invalid_dates_unsafe_urls_and_duplicates_excluded(self):
        self.save('news.json',self.items+[self.items[0],dict(self.items[0],url='javascript:alert(1)'),dict(self.items[0],url='https://example.com/future',date='Dec 23, 2026'),dict(self.items[0],url='https://example.com/bad',date='unknown')])
        self.assertEqual(len(m.select(self.root,self.day,self.now)[0]),1)
    def test_per_source_cap(self):
        self.save('news.json',[dict(self.items[0],url=f'https://example.com/{n}') for n in range(9)])
        self.assertEqual(len(m.select(self.root,self.day,self.now)[0]),3)
    def test_archive_preserved_html_escaped_and_rebuild_idempotent(self):
        for i in range(2): m.build(self.root,self.repo,self.day,self.now)
        page=(self.repo/'index.html').read_text()
        self.assertIn('&lt;script&gt;',page)
        self.assertNotIn('<script>alert(1)',page)
        listing=(self.repo/'archive/index.html').read_text()
        self.assertIn('2026-12-18.html',listing)
        self.assertEqual(listing.count('href="2026-12-22.html"'),1)
    def test_existing_edited_issue_never_downgraded(self):
        target=self.repo/'archive'/f'{self.day}.html'
        target.write_text('Already edited')
        self.assertEqual(m.build(self.root,self.repo,self.day,self.now),[])
        self.assertEqual(target.read_text(),'Already edited')
    def test_past_issue_cannot_be_published(self):
        with self.assertRaises(ValueError): m.build(self.root,self.repo,'2026-12-21',self.now)
    def test_missing_archive_structure_does_not_overwrite(self):
        (self.repo/'archive/index.html').write_text('changed layout')
        with self.assertRaises(ValueError): m.build(self.root,self.repo,self.day,self.now)
        self.assertFalse((self.repo/'index.html').exists())

if __name__=='__main__': unittest.main()
