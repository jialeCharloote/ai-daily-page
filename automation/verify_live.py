"""Verify the deployed homepage/archive and exact per-section image bytes."""
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.request


def verify_live(base, repo):
    expected=json.loads((repo/'publication-status.json').read_text())
    nonce=str(int(time.time()))
    def get(path):
        req=urllib.request.Request(base.rstrip('/')+'/'+path+'?verify='+nonce,
                                   headers={'Cache-Control':'no-cache'})
        with urllib.request.urlopen(req,timeout=30) as r: return r.read()
    actual=json.loads(get('publication-status.json'))
    if actual!=expected: raise ValueError('Deployment metadata has not propagated')
    for page,prefix in (('index.html','covers/'),('archive/'+expected['day']+'.html','../covers/')):
        live=get(page)
        if live!=(repo/page).read_bytes(): raise ValueError('Page bytes differ: '+page)
    for role,cover in expected['covers'].items():
        if hashlib.sha256(get('covers/'+cover['file'])).hexdigest()!=cover['sha256']:
            raise ValueError('Image bytes differ: '+role)
    print('Verified live homepage, dated archive, Spotlight and YouTube image hashes.')


if __name__=='__main__':
    for attempt in range(12):
        try:
            verify_live(os.environ['SITE_URL'],Path(__file__).resolve().parent.parent)
            break
        except Exception as exc:
            if attempt==11: raise
            print('Waiting for Pages propagation: '+type(exc).__name__,flush=True)
            time.sleep(10)
