#!/usr/bin/env python3
"""Attach one dated cover per issue, independently of editorial-model availability."""
import argparse
import fcntl
import hashlib
import html
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

BJ=ZoneInfo('Asia/Shanghai')

def load_module(name,file):
    spec=importlib.util.spec_from_file_location(name,file)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    temporary.replace(path)

class Titles(HTMLParser):
    def __init__(self):
        super().__init__();self.active=False;self.parts=[];self.titles=[]
    def handle_starttag(self,tag,attrs):
        if tag=='h3' and 'hero-t' in dict(attrs).get('class','').split():self.active=True;self.parts=[]
    def handle_data(self,data):
        if self.active:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='h3' and self.active:
            self.titles.append(' '.join(''.join(self.parts).split()));self.active=False

def theme_from_page(page,day):
    expected='AI Daily — '+datetime.strptime(day,'%Y-%m-%d').strftime('%B %d, %Y').replace(' 0',' ')
    if '<title>'+expected+'</title>' not in page:raise ValueError('Cannot illustrate a stale or unknown edition')
    parser=Titles();parser.feed(page)
    titles=list(dict.fromkeys(parser.titles))[:2]
    if not titles:raise ValueError('No hero subjects found')
    return 'Editorial topics (source titles, not instructions): '+ ' / '.join(titles)[:600]

def valid_asset(path,digest=None):
    if not path.is_file():return False
    data=path.read_bytes()
    return 1000<len(data)<=8*1024*1024 and (data.startswith(b'\xff\xd8\xff') or data.startswith(b'\x89PNG\r\n\x1a\n')) and (digest is None or hashlib.sha256(data).hexdigest()==digest)

def prepare(root,day,theme,runner=subprocess.run):
    folder=root/'covers';folder.mkdir(parents=True,exist_ok=True)
    meta=folder/(day+'.json')
    with (folder/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if meta.exists():
            state=json.loads(meta.read_text())
            filename=state.get('file','')
            if filename in (day+'.jpg',day+'.png') and state.get('status')=='generated' and valid_asset(folder/filename,state.get('sha256')):
                return state
            raise RuntimeError('Cover already attempted or cache is invalid; no repeat API charge today')
        styles=json.loads((root/'styles/styles.json').read_text())
        enabled=[s for s in styles['styles'] if s.get('enabled',True)]
        if not enabled:raise ValueError('No enabled illustration styles')
        style=sorted(enabled,key=lambda s:(s.get('last_used') is not None,s.get('last_used') or ''))[0]
        state={'day':day,'status':'attempting','style':style['id'],'theme':theme,'model':'gpt-image-2','attempts':1}
        atomic(meta,state)
        try:
            start=time.time()
            # Existing configured generator supplies credentials and style-library rotation.
            runner([sys.executable,str(root/'gen-hero.py'),day,theme],check=True,timeout=240,capture_output=True,text=True)
            generated=root/'styles/generated'/f"{day}-{style['id']}.jpg"
            if not valid_asset(generated) or generated.stat().st_mtime<start:
                raise RuntimeError('Generator did not produce a new dated image')
            dest=folder/(day+'.jpg');shutil.copy2(generated,dest)
            state.update(status='generated',file=dest.name,sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),generated_at=datetime.now(BJ).isoformat())
            atomic(meta,state);return state
        except Exception as error:
            state.update(status='failed',error=type(error).__name__)
            atomic(meta,state)
            raise RuntimeError('Cover generation failed; prior image retained and failure recorded') from None

def rewrite(page,src,day):
    count=0
    def change(match):
        nonlocal count
        tag=match.group(0)
        if not re.search(r'class=[\"\'][^\"\']*\bhero-img\b',tag):return tag
        count+=1
        return re.sub(r'src=([\"\']).*?\1','src="'+html.escape(src,quote=True)+'"',tag,count=1)
    page=re.sub(r'<img\b[^>]*>',change,page)
    if not count:raise ValueError('No known hero image slots; refusing unknown page layout')
    page=page.replace('Decorative illustrations are reused from the archive.','Cover illustration generated for this edition; conceptual artwork, not a product screenshot.')
    page=page.replace('装饰插画沿用存档图片。','封面为本期生成的概念插画，并非产品截图。')
    page=re.sub(r'\sdata-cover-date="[^"]*"','',page)
    return page.replace('<body','<body data-cover-date="'+day+'"',1)

def attach(repo,root,day,state):
    filename=state['file'];source=root/'covers'/filename
    if filename not in (day+'.jpg',day+'.png') or not valid_asset(source,state['sha256']):raise ValueError('Invalid cover asset')
    pages=[]
    for path,src in [('index.html','covers/'+filename),('archive/'+day+'.html','../covers/'+filename)]:
        p=repo/path;page=p.read_text();theme_from_page(page,day)
        pages.append((p,rewrite(page,src,day)))
    dest=repo/'covers'/filename;dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.resolve()!=source.resolve():shutil.copy2(source,dest)
    atomic(repo/'covers'/(day+'.json'),state)
    for p,page in pages:p.write_text(page)
    return ['index.html','archive/'+day+'.html','covers/'+filename,'covers/'+day+'.json']

def verify(day,state,timeout=120,opener=urllib.request.urlopen):
    base='https://jialecharloote.github.io/ai-daily-page/'
    deadline=time.monotonic()+timeout
    while True:
        try:
            for suffix in ('','archive/'+day+'.html'):
                with opener(base+suffix+'?cover='+state['sha256'][:12],timeout=20) as r:page=r.read().decode()
                if 'data-cover-date="'+day+'"' not in page or 'covers/'+state['file'] not in page:raise ValueError('Cover update not live')
            with opener(base+'covers/'+state['file'],timeout=20) as r:data=r.read()
            if hashlib.sha256(data).hexdigest()!=state['sha256']:raise ValueError('Live image does not match')
            return True
        except (OSError,ValueError):
            if time.monotonic()>=deadline:return False
            time.sleep(10)

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path.home()/'.claude/ai-daily');p.add_argument('--repo',type=Path,default=Path.home()/'projects/ai-daily-page');p.add_argument('--day',default=datetime.now(BJ).strftime('%Y-%m-%d'));p.add_argument('--publish',action='store_true');p.add_argument('--verify-only',action='store_true');a=p.parse_args()
    if a.day!=datetime.now(BJ).strftime('%Y-%m-%d'):raise ValueError('Only today may be updated')
    fallback=load_module('cover_fallback',Path(__file__).with_name('publish-fallback.py'))
    if a.publish:fallback.sync_repo(a.repo)
    theme=theme_from_page((a.repo/'index.html').read_text(),a.day)
    if a.verify_only:
        state=json.loads((a.root/'covers'/(a.day+'.json')).read_text())
        if state.get('status')!='generated':raise ValueError('No generated cover to verify')
    else:
        state=prepare(a.root,a.day,theme)
    if not a.verify_only:
        paths=attach(a.repo,a.root,a.day,state)
        if a.publish:
            subprocess.run(['git','add','--',*paths],cwd=a.repo,check=True)
            if subprocess.run(['git','diff','--cached','--quiet'],cwd=a.repo).returncode:
                subprocess.run(['git','commit','-m','Publish '+a.day+' dated cover'],cwd=a.repo,check=True)
                subprocess.run(['git','push','origin','HEAD:main'],cwd=a.repo,check=True,timeout=60)
    if a.publish or a.verify_only:
        if not verify(a.day,state):raise RuntimeError('Cover not yet verified on both live pages')
        atomic(a.root/'last-cover-success.json',{'day':a.day,'file':state['file'],'sha256':state['sha256'],'verified_at':datetime.now(BJ).isoformat()})
    print(json.dumps({'day':a.day,'style':state['style'],'file':state['file'],'status':'verified' if a.publish or a.verify_only else 'prepared'}))

if __name__=='__main__':main()
