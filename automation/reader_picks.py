"""Select new stories and a short, diverse reading list without extra API calls."""
import json
from datetime import date, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit

LENSES = {'career': ('Careers', '求职'), 'investing': ('Investing', '投资'), 'product': ('AI products', 'AI 产品')}


def story_key(url):
    parts = urlsplit(url)
    host = (parts.hostname or '').lower().removeprefix('www.')
    path = parts.path.rstrip('/')
    query = parse_qsl(parts.query, keep_blank_values=True)
    if host in {'youtube.com', 'm.youtube.com', 'youtu.be'}:
        video = None
        if host == 'youtu.be' or path.startswith(('/shorts/', '/live/', '/embed/')):
            video = path.split('/')[-1]
        elif path == '/watch':
            video = dict(query).get('v')
        if video:
            return 'youtube:' + video
    kept = [(k, v) for k, v in query if not k.lower().startswith('utm_')
            and k.lower() not in {'gclid', 'fbclid', 'mc_cid', 'mc_eid'}]
    return host + ((':' + str(parts.port)) if parts.port else '') + path + '?' + urlencode(sorted(kept))


def published_keys(repo, day):
    keys = set()
    for offset in range(1, 8):
        previous = date.fromisoformat(day) - timedelta(days=offset)
        path = repo / 'editions' / f'{previous}.json'
        if path.exists():
            state = json.loads(path.read_text())
            if state.get('published'):
                keys.update(story_key(row['url']) for row in state['items'])
    return keys


def top_picks(items, editorial):
    by_url = (editorial or {}).get('items', {})
    ranked = [item for item in items if by_url.get(item['url'], {}).get('lens') in LENSES]
    ranked.sort(key=lambda item: -by_url[item['url']]['priority'])
    picks = []
    while ranked and len(picks) < 3:
        sources = {p['source'] for p in picks}
        kinds = {p['kind'] for p in picks}
        lenses = {by_url[p['url']]['lens'] for p in picks}
        def score(item):
            info = by_url[item['url']]
            return (info['priority'] + 2 * (item['kind'] not in kinds)
                    + (item['source'] not in sources) + (info['lens'] not in lenses))
        pick = max(ranked, key=score)
        picks.append(pick)
        ranked.remove(pick)
    return picks
