import importlib.util,json,hashlib,tempfile,unittest,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('cover',Path(__file__).with_name('daily-cover.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class CoverTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.day='2026-12-22'
  (self.root/'styles').mkdir();(self.root/'styles/styles.json').write_text(json.dumps({'styles':[{'id':'older','enabled':True,'last_used':'2026-10-10'},{'id':'disabled','enabled':False,'last_used':None},{'id':'recent','enabled':True,'last_used':'2026-10-20'}]}))
 def tearDown(self):self.tmp.cleanup()
 def fake_generate(self,args,**kwargs):
  p=self.root/'styles/generated'/f'{self.day}-older.jpg';p.parent.mkdir();p.write_bytes(b'\xff\xd8\xff'+b'x'*1100)
 def test_rotation_and_duplicate_run_no_charge(self):
  calls=[]
  def run(*a,**k):calls.append(1);self.fake_generate(*a,**k)
  a=m.prepare(self.root,self.day,'topic',run);b=m.prepare(self.root,self.day,'topic',run)
  self.assertEqual(len(calls),1);self.assertEqual(a,b);self.assertEqual(a['style'],'older')
 def test_failure_recorded_no_same_day_retry(self):
  calls=[]
  def fail(*a,**k):calls.append(1);raise TimeoutError()
  for _ in range(2):
   with self.assertRaises(RuntimeError):m.prepare(self.root,self.day,'topic',fail)
  self.assertEqual(len(calls),1);self.assertEqual(json.loads((self.root/'covers'/f'{self.day}.json').read_text())['status'],'failed')
 def test_stale_html_blocks_theme_selection(self):
  with self.assertRaises(ValueError):m.theme_from_page('<title>AI Daily — October 29, 2026</title>',self.day)
 def test_both_language_images_receive_dated_path(self):
  page='<body><img class="hero-img" src="youtubepicks.jpg"><img src="spotlight.jpg" class="hero-img"><img class="logo" src="logo.png"></body>'
  out=m.rewrite(page,'covers/'+self.day+'.jpg',self.day)
  self.assertEqual(out.count('src="covers/'),2);self.assertIn('src="logo.png"',out)
  self.assertEqual(m.rewrite(out,'covers/'+self.day+'.jpg',self.day),out)
 def test_unknown_layout_does_not_silently_pass(self):
  with self.assertRaises(ValueError):m.rewrite('<img src="photo.jpg">','x.jpg',self.day)
 def test_attach_preserves_historical_edition(self):
  state=m.prepare(self.root,self.day,'topic',self.fake_generate)
  repo=self.root/'repo';(repo/'archive').mkdir(parents=True)
  page='<title>AI Daily — December 22, 2026</title><body><h3 class="hero-t">Current topic</h3><img class="hero-img" src="old.jpg"></body>'
  (repo/'index.html').write_text(page);(repo/'archive'/f'{self.day}.html').write_text(page);(repo/'archive/2026-12-18.html').write_text('historical')
  m.attach(repo,self.root,self.day,state)
  self.assertIn('src="../covers/',(repo/'archive'/f'{self.day}.html').read_text());self.assertEqual((repo/'archive/2026-12-18.html').read_text(),'historical')
if __name__=='__main__':unittest.main()
