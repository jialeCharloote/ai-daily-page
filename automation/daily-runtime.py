#!/usr/bin/env python3
"""Reliability helpers for the existing AI Daily launchd jobs; no credentials stored."""
import argparse
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path.home() / '.claude/ai-daily'
SCRIPTS = Path.home() / '.claude/plugins/cache/ai-daily/ai-daily/1.0.0/skills/ai-daily/scripts'
FAILURE = re.compile(r'\[(?:FAIL|FATAL)\]|\bERROR\b|Traceback')


def day():
    return datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d')


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write('\n')
        temp = Path(f.name)
    os.replace(temp, path)


@contextmanager
def lock(root, name, wait=0):
    root.mkdir(parents=True, exist_ok=True)
    with (root / (name + '.lock')).open('a') as f:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RuntimeError(name + ' is already running')
                time.sleep(0.2)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def log(root, message):
    stamp = datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')
    with (root / 'fetch.log').open('a') as f:
        f.write(f'[{stamp}] {message}\n')


def cache_status(root, issue_day):
    folder = root / 'data' / issue_day
    try:
        manifest = json.loads((folder / 'fetch-status.json').read_text())
    except (OSError, ValueError):
        manifest = {}
    sources = {}
    for src in ('news', 'youtube', 'x'):
        path = folder / (src + '.json')
        try:
            data = json.loads(path.read_text())
            fresh = 0 <= time.time() - path.stat().st_mtime <= 21600
            valid = isinstance(data, list)
        except (OSError, ValueError):
            data, fresh, valid = [], False, False
        err = folder / (src + '.err')
        errors = bool(FAILURE.search(err.read_text(errors='replace'))) if err.exists() else False
        saved = manifest.get('sources', {}).get(src, {})
        failed = saved.get('status') == 'failed' or (errors and not data)
        sources[src] = {'count': len(data) if valid else 0, 'fresh': fresh,
                        'usable': valid and fresh and not failed,
                        'status': 'failed' if failed else ('partial' if errors else 'ok')}
    ready = any(sources[s]['usable'] and sources[s]['count'] for s in ('news', 'youtube'))
    return {'day': issue_day, 'ready': ready, 'sources': sources}


def fetch(root=ROOT, scripts=SCRIPTS, python=None, timeouts=None):
    python = python or str(root / 'venv/bin/python')
    timeouts = timeouts or {'news': 300, 'youtube': 120, 'x': 90}
    with lock(root, 'fetch', wait=540):
        issue_day = day()
        folder = root / 'data' / issue_day
        folder.mkdir(parents=True, exist_ok=True)
        manifest = {'day': issue_day, 'started_at': datetime.now().astimezone().isoformat(), 'sources': {}}
        log(root, f'=== fetch start ({issue_day}) ===')
        for src in ('news', 'youtube', 'x'):
            target = folder / (src + '.json')
            errpath = folder / (src + '.err')
            tmp = None
            outcome = {'status': 'failed', 'count': 0}
            try:
                with tempfile.NamedTemporaryFile(dir=folder, prefix=src + '.', suffix='.tmp', delete=False) as out, errpath.open('w') as err:
                    tmp = Path(out.name)
                    result = subprocess.run([python, str(scripts / ('fetch_' + src + '.py'))],
                                            cwd=root, stdout=out, stderr=err, timeout=timeouts[src])
                data = json.loads(tmp.read_text())
                errors = bool(FAILURE.search(errpath.read_text(errors='replace')))
                if result.returncode != 0 or not isinstance(data, list) or (errors and not data):
                    raise ValueError('collector failed or returned unusable data')
                os.replace(tmp, target)
                tmp = None
                outcome = {'status': 'partial' if errors else 'ok', 'count': len(data)}
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                with errpath.open('a') as err:
                    err.write('\n[FAIL] runtime: ' + type(exc).__name__ + '\n')
            finally:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)
            manifest['sources'][src] = outcome
            log(root, f"{src}: {outcome['status']} ({outcome['count']} items)")
        manifest['finished_at'] = datetime.now().astimezone().isoformat()
        atomic_json(folder / 'fetch-status.json', manifest)
        result = cache_status(root, issue_day)
        log(root, f"=== fetch end (publishable={result['ready']}) ===")
        return 0 if result['ready'] else 1


def verify(issue_day, root=ROOT, timeout=120, interval=10, opener=urllib.request.urlopen):
    """A successful CLI exit alone is not proof that the report was published."""
    deadline = time.monotonic() + timeout
    base = 'https://jialecharloote.github.io/ai-daily-page/'
    expected_title = f"AI Daily — {datetime.strptime(issue_day, '%Y-%m-%d').strftime('%B')} {int(issue_day[-2:])}, {issue_day[:4]}"
    while True:
        try:
            contents = []
            for suffix in ('', 'archive/' + issue_day + '.html'):
                request = urllib.request.Request(base + suffix + '?verify=' + str(int(time.time())),
                                                 headers={'Cache-Control': 'no-cache'})
                with opener(request, timeout=20) as response:
                    contents.append(response.read().decode('utf-8'))
            if all(expected_title in page for page in contents):
                atomic_json(root / 'last-success.json', {'day': issue_day, 'url': base,
                            'verified_at': datetime.now().astimezone().isoformat()})
                return 0
        except (OSError, ValueError):
            pass
        if time.monotonic() >= deadline:
            return 1
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['fetch', 'ready', 'status', 'verify', 'publish-lock'])
    parser.add_argument('argument', nargs='?')
    args = parser.parse_args()
    try:
        if args.action == 'fetch':
            return fetch()
        if args.action in ('ready', 'status'):
            status = cache_status(ROOT, args.argument or day())
            if args.action == 'status':
                print(json.dumps(status, indent=2))
            return 0 if status['ready'] else 1
        if args.action == 'verify':
            return verify(args.argument or day())
        if args.action == 'publish-lock':
            with lock(ROOT, 'publish'):
                process = subprocess.Popen(['/bin/zsh', str(ROOT / 'publish-daily.sh'), '--locked'], start_new_session=True)
                try:
                    return process.wait(timeout=2400)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                    print('Publish timed out; stopped its process group.', file=sys.stderr)
                    return 1
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        print(type(exc).__name__ + ': ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
