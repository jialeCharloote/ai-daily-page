#!/usr/bin/env python3
"""Publish a clearly labeled source list when the normal editorial model is unavailable.
No model calls, credentials, generated claims, or raw error logs are included.
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rationalist_renderer import render
from reader_picks import story_key
from publication_time import local_time

BJ = ZoneInfo('Asia/Shanghai')
E = lambda x: html.escape(str(x), quote=True)

def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
        f.write(text)
        temp = f.name
    os.replace(temp, path)

def select(root, day, now, previous=(), *, allow_empty=False):
    folder = root / 'data' / day
    manifest = json.loads((folder / 'fetch-status.json').read_text())
    status, items, seen = {}, [], set(previous)
    repeated = False
    for kind in ('news', 'youtube', 'x'):
        saved = manifest.get('sources', {}).get(kind, {})
        p = folder / (kind + '.json')
        state = saved.get('status', 'unknown')
        age = now.timestamp() - p.stat().st_mtime if p.exists() else float('inf')
        usable = kind != 'x' and state in ('ok', 'partial') and 0 <= age <= 21600
        status[kind] = state if kind == 'x' or usable else 'unavailable'
        if not usable:
            continue
        counts = Counter()
        for item in json.loads(p.read_text()):
            if not isinstance(item, dict):
                continue
            url = item.get('url', '')
            parsed = urlparse(url)
            if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password:
                continue
            title = item.get('title', '').strip()
            source = item.get('source', item.get('channel', '')).strip()
            date = item.get('date', item.get('published', ''))
            try:
                stamp = datetime.strptime(date, '%b %d, %Y' if kind == 'news' else '%Y-%m-%d %H:%M').replace(tzinfo=BJ)
                if kind == 'news' and item.get('published_at'):
                    stamp = datetime.fromisoformat(item['published_at'])
                    if stamp.tzinfo is None:
                        continue
            except (ValueError, TypeError):
                continue
            if not title or not source or not now - timedelta(hours=48) <= stamp <= now + timedelta(minutes=5):
                continue
            try:
                key = story_key(url)
            except ValueError:
                continue
            if key in seen:
                repeated = True
                continue
            if counts[source] >= 3:
                continue
            counts[source] += 1
            seen.add(key)
            row = dict(title=title, source=source, date=date, url=url, kind=kind)
            if kind == 'news' and item.get('published_at'):
                row['published_at'] = stamp.isoformat()
            items.append(row)
    if not items and not repeated and not allow_empty:
        raise ValueError('No fresh, dated items from usable sources; refusing to publish an empty or stale edition')
    return items, status


def build(root, repo, day, now=None, editorial=None, replace_edited=False):
    now = now or datetime.now(BJ)
    datetime.strptime(day, '%Y-%m-%d')
    if day != now.astimezone(BJ).strftime('%Y-%m-%d'):
        raise ValueError('Only the current Beijing edition may be published')
    if replace_edited and not editorial:
        raise ValueError('Replacing an edited edition requires explicit editorial input')
    existing = repo / 'archive' / (day + '.html')
    if existing.exists() and 'data-edition-mode="source-list"' not in existing.read_text() and not replace_edited:
        return []  # Never downgrade an existing edited issue.
    items, status = select(root, day, now)
    excluded = set((editorial or {}).get('exclude_urls', []))
    items = [item for item in items if item['url'] not in excluded]
    if not items:
        raise ValueError('No items remain after editorial selection')
    return write_edition(repo, day, now, items, status, editorial)


def write_edition(repo, day, now, items, status, editorial, checked=None, reports=None):
    # The cloud may combine two already screened batches. Do not reapply
    # freshness or per-source limits to the morning's published selections.
    datetime.strptime(day, '%Y-%m-%d')
    existing = repo / 'archive' / (day + '.html')
    mode = 'edited' if editorial else 'source-list'
    page = render(items, status, day, now, editorial, checked, reports)
    archive_index=repo/'archive/index.html'
    listing=archive_index.read_text()
    listing=re.sub(r'<li>\s*<a href="'+re.escape(day)+r'\.html".*?</li>','',listing,flags=re.S)
    display_day=local_time(now).strftime('%Y-%m-%d')
    edition = editorial or {}
    lead = edition.get('spotlight_url') or edition.get('youtube_url')
    first = next((item for item in items if item['url'] == lead), items[0])
    title = edition.get('items', {}).get(first['url'], {}).get('title_en', first['title'])
    row=f'<li><a href="{day}.html"><span class="issue-date">{display_day}</span><span class="issue-lead">{E(title)} · {"Edited brief" if editorial else "Source list"}</span><span class="issue-counts">{len(items)} items · X not included</span></a></li>'
    if '<ul class="issues">' not in listing:
        raise ValueError('Archive index structure changed; refusing to overwrite')
    listing=listing.replace('<ul class="issues">','<ul class="issues">\n'+row,1)
    total=len(re.findall(r'<li>\s*<a href="\d{4}-\d{2}-\d{2}\.html"',listing))
    listing=re.sub(r'(font-size:10px">)\d+(</span>)',lambda m:m.group(1)+str(total)+m.group(2),listing,count=1)
    atomic(existing,page.replace('ARCHIVE_LINK','./').replace('src="covers/','src="../covers/'))
    atomic(repo/'index.html',page.replace('ARCHIVE_LINK','archive/'))
    atomic(archive_index,listing)
    atomic(repo/'publication-status.json',json.dumps({'day':day,'display_day':display_day,'display_timezone':'America/Los_Angeles','mode':mode,'compiled_at':local_time(now).isoformat(),'item_count':len(items),'sources':status},indent=2)+'\n')
    return ['index.html','archive/'+day+'.html','archive/index.html','publication-status.json']

def sync_repo(repo):
    dirty = subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],cwd=repo,text=True)
    if dirty.strip():
        raise RuntimeError('Tracked changes exist; refusing unattended publication')
    branch = subprocess.check_output(['git','branch','--show-current'],cwd=repo,text=True).strip()
    if branch != 'main':
        raise RuntimeError('Unattended publication requires the main branch')
    subprocess.run(['git','fetch','origin','main'],cwd=repo,check=True,timeout=60)
    ahead = subprocess.check_output(['git','rev-list','FETCH_HEAD..HEAD'],cwd=repo,text=True).splitlines()
    if ahead:
        # A failed push may leave our commit locally. Retry only known daily-output
        # commits; never publish unrelated local work or force a divergent history.
        subprocess.run(['git','merge-base','--is-ancestor','FETCH_HEAD','HEAD'],cwd=repo,check=True)
        for commit in ahead:
            subject = subprocess.check_output(['git','show','-s','--format=%s',commit],cwd=repo,text=True)
            paths = subprocess.check_output(['git','diff-tree','--no-commit-id','--name-only','-r',commit],cwd=repo,text=True).splitlines()
            if not subject.startswith('Publish ') or not paths or any(not re.fullmatch(r'(index\.html|archive/index\.html|archive/\d{4}-\d{2}-\d{2}\.html|publication-status\.json|covers/\d{4}-\d{2}-\d{2}\.(jpg|png|json))',p) for p in paths):
                raise RuntimeError('Unrelated local commits exist; refusing unattended push')
        subprocess.run(['git','push','origin','HEAD:main'],cwd=repo,check=True,timeout=60)
    subprocess.run(['git','merge','--ff-only','FETCH_HEAD'],cwd=repo,check=True,timeout=60)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=Path.home()/'.claude/ai-daily')
    parser.add_argument('--repo',type=Path,default=Path.home()/'projects/ai-daily-page')
    parser.add_argument('--day',default=datetime.now(BJ).strftime('%Y-%m-%d'))
    parser.add_argument('--editorial',type=Path)
    parser.add_argument('--publish',action='store_true')
    parser.add_argument('--replace-edited',action='store_true',help='Explicitly refresh an edited edition using --editorial')
    args=parser.parse_args()
    editorial=json.loads(args.editorial.read_text()) if args.editorial else None
    if args.publish:
        sync_repo(args.repo)
    paths=build(args.root,args.repo,args.day,editorial=editorial,replace_edited=args.replace_edited)
    if not paths:
        print('An edited edition already exists; no downgrade or duplicate commit.')
        return
    if args.publish:
        subprocess.run(['git','add','--',*paths],cwd=args.repo,check=True)
        subprocess.run(['git','commit','-m','Publish '+args.day+(' edited brief' if editorial else ' source-list fallback')],cwd=args.repo,check=True)
        subprocess.run(['git','push','origin','HEAD:main'],cwd=args.repo,check=True,timeout=60)
    print(json.dumps({'day':args.day,'paths':paths,'published':args.publish}))

if __name__=='__main__': main()
