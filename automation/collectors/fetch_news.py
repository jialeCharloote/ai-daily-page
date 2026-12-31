#!/usr/bin/env python3
"""Fetch today's AI news from official blogs and independent sources.

Strategy per source:
  Anthropic   — news headlines and sitemap discovery + verified article dates
  Claude Blog — official Claude articles RSS
  OpenAI      — RSS feed
  The AI Valley — dated newsletter cards in the public archive
  Every.to    — 6 newsletter RSS feeds
  smol.ai     — RSS feed

Returns JSON array to stdout. Each item:
  title, url, source, category, date, summary

Categories: "Official Update" | "Independent News"
Date window: yesterday + today (Beijing time, UTC+8).

stderr shows per-source status for debugging.
"""
import html
import json
import re
import gzip
import sys
import time
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; AI-Daily/1.0)'}

BEIJING_TZ = timezone(timedelta(hours=8))


# ── Utilities ─────────────────────────────────────────────────────────────────

def fetch(url, timeout=12, retries=3):
    last_err = None
    for attempt in range(retries):
        if attempt > 0:
            time.sleep(2 ** attempt)  # 2s, 4s
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 410):
                raise
            last_err = e
        except Exception as e:
            last_err = e
    raise last_err

def strip_html(text):
    if not text:
        return ''
    text = re.sub(r'<[^>]+>', ' ', text)
    text = html.unescape(text)
    return re.sub(r'\s+', ' ', text).strip()

def truncate(text, max_len=220):
    return text[:max_len].rstrip() + '...' if len(text) > max_len else text

def parse_date(date_str):
    """Parse ISO 8601 (Atom) or RFC 2822 (RSS pubDate) into aware datetime."""
    if not date_str:
        return None
    s = date_str.strip()
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return dt if dt.tzinfo else dt.replace(tzinfo=BEIJING_TZ)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=BEIJING_TZ)
    except Exception:
        pass
    for fmt in ('%b %d, %Y', '%B %d, %Y', '%b %d %Y', '%B %d %Y'):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=BEIJING_TZ)
        except ValueError:
            pass
    return None

def in_window(dt, today, yesterday):
    if dt is None:
        return False
    return dt.astimezone(BEIJING_TZ).date() in (today, yesterday)

def format_date(dt):
    return dt.astimezone(BEIJING_TZ).strftime('%b %d, %Y')

def get_meta(body, prop):
    """Extract og/twitter meta content regardless of attribute order."""
    p1 = re.search(rf'<meta[^>]+property="{prop}"[^>]+content="([^"]*)"', body)
    p2 = re.search(rf'<meta[^>]+content="([^"]*)"[^>]+property="{prop}"', body)
    m = p1 or p2
    return html.unescape(m.group(1)).strip() if m else ''

def parse_anthropic_page_date(body):
    """Extract the article's real publish date from an Anthropic article page."""
    for pattern in (
        r'"datePublished"\s*:\s*"([^"]+)"',
        r'"publishedAt"\s*:\s*"([^"]+)"',
        r'"publishDate"\s*:\s*"([^"]+)"',
        r'"publishedOn"\s*:\s*"([^"]+)"',
        r'<meta[^>]+property="article:published_time"[^>]+content="([^"]*)"',
        r'<meta[^>]+content="([^"]*)"[^>]+property="article:published_time"',
    ):
        match = re.search(pattern, body)
        if match:
            dt = parse_date(html.unescape(match.group(1)))
            if dt:
                return dt

    published = re.search(
        r'<dt\b[^>]*>\s*Published\s*</dt>\s*<dd\b[^>]*>\s*<time\b[^>]*datetime="([^"]+)"',
        body, re.I)
    if published and (stamp := parse_date(published.group(1))):
        return stamp

    title_match = re.search(r'<h1\b[^>]*>.*?</h1>', body, flags=re.S)
    if title_match:
        tail = body[title_match.end():title_match.end() + 1200]
        date_match = re.search(
            r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+\d{4}\b',
            strip_html(re.split(r'<(?:h2|time|dt)\b', tail, maxsplit=1)[0]),
        )
        if date_match:
            return parse_date(date_match.group(0))

    return None


# ── RSS / Atom parser ─────────────────────────────────────────────────────────

def parse_rss_or_atom(xml_bytes, source_name, category, today, yesterday):
    # A broken feed or HTML error page should try the next URL.
    if xml_bytes.startswith(b'\x1f\x8b'):
        xml_bytes = gzip.decompress(xml_bytes)
    root = ET.fromstring(xml_bytes)
    tag = root.tag.split('}')[-1].lower()
    if tag not in ('rss', 'feed') or (tag == 'rss' and root.find('channel') is None):
        raise ValueError('Expected RSS or Atom')
    articles = []

    if 'rss' in tag or root.find('channel') is not None:
        # RSS 2.0
        channel = root.find('channel')
        if channel is None:
            channel = root
        for item in channel.findall('item'):
            title = strip_html(item.findtext('title', ''))
            link  = (item.findtext('link', '') or '').strip()
            pub_raw = item.findtext('pubDate') or item.findtext('{http://purl.org/dc/elements/1.1/}date')
            pub = parse_date(pub_raw)
            desc  = strip_html(item.findtext('description', ''))
            if not title or not link or not in_window(pub, today, yesterday):
                continue
            articles.append({
                "title": title, "url": link, "source": source_name,
                "category": category, "date": format_date(pub),
                **({"published_at": pub.isoformat()} if pub_raw and re.search(r'\d{1,2}:\d{2}', pub_raw) else {}),
                "summary": truncate(desc),
            })
    else:
        # Atom
        ns = root.tag.split('}')[0] + '}' if root.tag.startswith('{') else ''
        for entry in root.findall(f'{ns}entry'):
            title_el = entry.find(f'{ns}title')
            link_el  = entry.find(f'{ns}link')
            pub_el   = entry.find(f'{ns}published')
            if pub_el is None:
                pub_el = entry.find(f'{ns}updated')
            sum_el   = entry.find(f'{ns}summary')
            if sum_el is None:
                sum_el = entry.find(f'{ns}content')
            title = strip_html(title_el.text if title_el is not None else '')
            link  = (link_el.get('href', '') if link_el is not None else '').strip()
            pub_raw = pub_el.text if pub_el is not None else ''
            pub = parse_date(pub_raw)
            desc  = strip_html(sum_el.text if sum_el is not None else '')
            if not title or not link or not in_window(pub, today, yesterday):
                continue
            articles.append({
                "title": title, "url": link, "source": source_name,
                "category": category, "date": format_date(pub),
                **({"published_at": pub.isoformat()} if pub_raw and re.search(r'\d{1,2}:\d{2}', pub_raw) else {}),
                "summary": truncate(desc),
            })
    return articles


# ── Source fetchers ───────────────────────────────────────────────────────────

def headline_paths(listing):
    """Article links can point outside /news/. Ignore taxonomy and external links."""
    for match in re.finditer(r'<a\b[^>]*\bhref="(/[-a-zA-Z0-9_/]+)"[^>]*>(.*?)</a>', listing, re.S):
        path, content = match.groups()
        if '//' not in path and re.search(r'<h[2-4]\b', content):
            yield path


def card_time(body):
    match = re.search(r'<time\b([^>]*)>(.*?)</time>', body, re.I | re.S)
    if not match:
        return None
    machine = re.search(r'\bdatetime=["\x27]([^"\x27]+)', match[1], re.I)
    return (parse_date(machine[1]) if machine else None) or parse_date(strip_html(match[2]))


def anthropic_candidates(listing, today, yesterday):
    """Ignore the newsroom clock. Pair dates with links in the same card."""
    clean = re.sub(r'<(?:script|style)\b.*?</(?:script|style)>', '', listing, flags=re.S | re.I)
    paths = list(dict.fromkeys(headline_paths(clean)))
    dated, current = set(), set()
    for match in re.finditer(r'<(article|li)\b[^>]*>(.*?)</\1>', clean, re.I | re.S):
        card = match[2]
        stamp = card_time(card)
        if stamp:
            links = set(headline_paths(card))
            dated.update(links)
            if in_window(stamp, today, yesterday):
                current.update(links)
    # Undated headlines still get an article-level check.
    return [p for p in paths if p in current or p not in dated], current, dated


def fetch_anthropic(today, yesterday, report=None):
    """Discover from News and sitemap, then verify each page's publish date."""
    articles = []
    candidates = []
    expected, dated = set(), set()
    origin = 'https://www.anthropic.com'
    try:
        listing = fetch(origin + '/news').decode('utf-8', errors='ignore')
        paths, current, dated = anthropic_candidates(listing, today, yesterday)
        expected = {origin + path for path in current}
        candidates.extend(origin + path for path in paths)
    except Exception as e:
        print(f'[WARN] Anthropic News listing: {type(e).__name__}', file=sys.stderr)

    listing_available = bool(candidates or dated)
    # Sitemap is a supplemental discovery source only. Its lastmod must never
    # be presented or used as an article publish date.
    try:
        xml_bytes = fetch('https://www.anthropic.com/sitemap.xml')
        root = ET.fromstring(xml_bytes)
        ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        for url_el in root.findall('.//sm:url', ns):
            loc = url_el.findtext('sm:loc', namespaces=ns) or ''
            mod = url_el.findtext('sm:lastmod', namespaces=ns) or ''
            if re.fullmatch(r'https://www\.anthropic\.com/news/[a-z0-9-]+/?', loc) and in_window(parse_date(mod), today, yesterday):
                candidates.append(loc)
    except Exception as e:
        print(f'[WARN] Anthropic sitemap: {e}', file=sys.stderr)

    candidates = list(dict.fromkeys(candidates))
    if report is not None and not listing_available and candidates:
        report.update(fallback=True, endpoint=origin+'/sitemap.xml')
    if not candidates and dated:
        print(f'[OK] Anthropic (0 articles; {len(dated)} dated headlines checked)', file=sys.stderr)
        return []
    if not candidates:
        if report is not None:
            report['status'] = 'failed'
        print('[FAIL] Anthropic: no listing or sitemap candidates', file=sys.stderr)
        return []

    deadline = time.monotonic() + 200
    verified_dates = 0
    timed_out = False
    for url in candidates:
        if time.monotonic() > deadline:
            timed_out = True
            break
        try:
            body = fetch(url).decode('utf-8', errors='ignore')
            dt = parse_anthropic_page_date(body)
            if dt:
                verified_dates += 1
            if not in_window(dt, today, yesterday):
                continue
            title_match = re.search(r'<title>([^<|]+)', body)
            title   = get_meta(body, 'og:title') or (title_match.group(1).strip() if title_match else '')
            summary = get_meta(body, 'og:description')
            if not title:
                continue
            articles.append({
                "title": title, "url": url, "source": "Anthropic",
                "category": "Official Update", "date": format_date(dt),
                "summary": truncate(summary),
            })
        except Exception:
            continue

    missing = expected - {article['url'] for article in articles}
    if timed_out or missing or (not verified_dates and not dated):
        if report is not None:
            report['status'] = 'partial' if articles or verified_dates or dated else 'failed'
        print(f'[FAIL] Anthropic: {len(missing)} current headlines unverified; '
              f'{verified_dates} page dates confirmed; timeout={timed_out}', file=sys.stderr)
    else:
        print(f'[OK] Anthropic ({len(articles)} articles; {len(dated)} dated headlines checked)', file=sys.stderr)
    return articles


def parse_valley_archive(body, today, yesterday):
    """Only accept a date and headline inside the same public issue link."""
    articles, seen = [], set()
    for match in re.finditer(r'<a\b[^>]*\bhref="(?:https://www\.theaivalley\.com)?(/p/[a-zA-Z0-9_-]+)/?"[^>]*>(.*?)</a>', body, re.S):
        path, card = match.groups()
        heading = re.search(r'<h[2-4]\b[^>]*>(.*?)</h[2-4]>', card, re.S)
        stamp = card_time(card)
        title = strip_html(heading[1]) if heading else ''
        if not stamp or not title or path in seen:
            continue
        seen.add(path)
        if not in_window(stamp, today, yesterday):
            continue
        excerpt = re.search(r'<p\b[^>]*>(.*?)</p>', card, re.S)
        row = dict(title=title, url='https://www.theaivalley.com'+path,
                   source='The AI Valley', category='Independent News', date=format_date(stamp),
                   summary=truncate(strip_html(excerpt[1])) if excerpt else '')
        if stamp.time() != datetime.min.time():
            row['published_at'] = stamp.isoformat()
        articles.append(row)
    if not seen:
        raise ValueError('No dated issue cards')
    return articles


VALLEY_URLS = ('https://www.theaivalley.com/archive', 'https://www.theaivalley.com/')


def fetch_valley(today, yesterday, report=None):
    for url in VALLEY_URLS:
        try:
            rows = parse_valley_archive(fetch(url).decode('utf-8', errors='replace'), today, yesterday)
            if report is not None:
                report.update(endpoint=url, fallback=url != VALLEY_URLS[0])
            print(f'[OK] The AI Valley ({len(rows)} articles) — {url}', file=sys.stderr)
            return rows
        except (OSError, ValueError) as exc:
            print(f'[SKIP] {url} — {type(exc).__name__}', file=sys.stderr)
    if report is not None:
        report['status'] = 'failed'
    print('[FAIL] The AI Valley: no readable archive', file=sys.stderr)
    return []


def fetch_rss_source(name, category, rss_urls, today, yesterday, report=None):
    """Try RSS URLs in order; return articles from first success."""
    for url in rss_urls:
        try:
            xml_bytes = fetch(url)
            articles = parse_rss_or_atom(xml_bytes, name, category, today, yesterday)
            if report is not None:
                report.update(endpoint=url, fallback=url != rss_urls[0])
            print(f'[OK] {name} ({len(articles)} articles) — {url}', file=sys.stderr)
            return articles
        except Exception as e:
            print(f'[SKIP] {url} — {e}', file=sys.stderr)
    if report is not None:
        report['status'] = 'failed'
    print(f'[FAIL] {name} — no RSS URL succeeded', file=sys.stderr)
    return []


DAILY_NEWS = [
    {"name": "TechCrunch", "category": "Independent News",
     "rss_urls": ["https://techcrunch.com/category/artificial-intelligence/feed/"]},
    {"name": "TechRadar", "category": "Independent News",
     "rss_urls": ["https://www.techradar.com/feeds/tag/artificial-intelligence"]},
    {"name": "The Decoder", "category": "Independent News",
     "rss_urls": ["https://the-decoder.com/feed/"]},
]

RSS_SOURCES = DAILY_NEWS + [
    {"name": "Google DeepMind", "category": "Official Update",
     "rss_urls": ["https://deepmind.google/blog/rss.xml"]},
    {"name": "Hugging Face", "category": "Official Update",
     "rss_urls": ["https://huggingface.co/blog/feed.xml"]},
    {"name": "MIT Technology Review", "category": "Independent News",
     "rss_urls": ["https://www.technologyreview.com/topic/artificial-intelligence/feed/"]},
    {"name": "Claude Blog", "category": "Official Update",
     "rss_urls": ["https://claude.com/resources/articles/rss.xml"]},
    {
        "name": "OpenAI",
        "category": "Official Update",
        "rss_urls": [
            "https://openai.com/news/rss.xml",
            "https://openai.com/feed.xml",
        ],
    },
    {
        "name": "smol.ai",
        "category": "Independent News",
        "rss_urls": [
            "https://news.smol.ai/rss.xml",
            "https://news.smol.ai/feed.xml",
            "https://news.smol.ai/feed",
        ],
    },
    # Chinese labs. Qwen is the only one of the majors publishing a working feed —
    # DeepSeek's api-docs and jiqizhixin both soft-404 into HTML, and z.ai/blog has
    # no feed at all, so those labs are covered through their X accounts instead.
    {
        "name": "Qwen",
        "category": "Official Update",
        "rss_urls": ["https://qwenlm.github.io/blog/index.xml"],
    },
    # SCSP (Special Competitive Studies Project) — policy/strategy analysis.
    {
        "name": "SCSP",
        "category": "Independent News",
        "rss_urls": ["https://scsp222.substack.com/feed", "https://www.scsp.ai/feed/"],
    },
    # Every.to — newsletter-specific feeds
    {
        "name": "Every.to",
        "category": "Independent News",
        "rss_urls": ["https://every.to/chain-of-thought/feed"],
    },
    {
        "name": "Every.to",
        "category": "Independent News",
        "rss_urls": ["https://every.to/napkin-math/feed"],
    },
    {
        "name": "Every.to",
        "category": "Independent News",
        "rss_urls": ["https://every.to/superorganizers/feed"],
    },
    {
        "name": "Every.to",
        "category": "Independent News",
        "rss_urls": ["https://every.to/divinations/feed"],
    },
    {
        "name": "Every.to",
        "category": "Independent News",
        "rss_urls": ["https://every.to/context-window/feed"],
    },
]


# ── Main ──────────────────────────────────────────────────────────────────────

def sources():
    yield 'Anthropic', 'https://www.anthropic.com/news', fetch_anthropic, ()
    yield 'The AI Valley', VALLEY_URLS[0], fetch_valley, ()
    for src in RSS_SOURCES:
        url = src['rss_urls'][0]
        label = src['name']
        if label == 'Every.to':
            label += ' · ' + url.split('/')[-2].replace('-', ' ').title()
        yield label, url, fetch_rss_source, (src['name'], src['category'], src['rss_urls'])


def run_source(spec, today, yesterday):
    label, primary, function, args = spec
    report = dict(name=label, primary=primary, endpoint=primary, fallback=False, status='ok')
    try:
        rows = function(*args, today, yesterday, report=report)
    except Exception as exc:
        print(f'[FAIL] {label}: {type(exc).__name__}', file=sys.stderr)
        rows = []
        report['status'] = 'failed'
    report['count'] = None if report['status']=='failed' else len(rows)
    report['checked_at'] = datetime.now(timezone.utc).isoformat()
    return rows, report


def main():
    today = datetime.now(BEIJING_TZ).date()
    yesterday = today - timedelta(days=1)
    results, reports = [], []
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [pool.submit(run_source, spec, today, yesterday) for spec in sources()]
        for job in jobs:
            rows, report = job.result()
            results.extend(rows)
            reports.append(report)

    # Deduplicate by URL
    seen = set()
    deduped = []
    for a in results:
        if a['url'] not in seen:
            seen.add(a['url'])
            deduped.append(a)

    # Prefer newer items before per-publisher caps. Interleave publishers.
    order = {"Official Update": 0, "Independent News": 1}
    deduped.sort(key=lambda row: parse_date(row.get('published_at') or row['date']), reverse=True)
    deduped.sort(key=lambda row: order.get(row['category'], 9))

    output = {'items':deduped,'sources':reports} if '--report' in sys.argv else deduped
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False, indent=2).encode('utf-8'))
    sys.stdout.buffer.write(b'\n')


if __name__ == "__main__":
    main()
