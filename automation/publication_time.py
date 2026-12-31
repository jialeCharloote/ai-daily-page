"""Pacific reader-facing dates; stable edition keys and archived URLs stay intact."""
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo('America/Los_Angeles')
LEGACY = ZoneInfo('Asia/Shanghai')


def local_time(value):
    if value.tzinfo is None:
        raise ValueError('Publication timestamp must include a timezone')
    return value.astimezone(PACIFIC)


def date_label(value):
    return local_time(value).strftime('%B %d, %Y').replace(' 0', ' ')


def masthead(value):
    stamp = local_time(value)
    return (f'<time datetime="{stamp.isoformat()}">{date_label(stamp)} · '
            f'{stamp.tzname()}<br>issued {stamp:%H:%M} {stamp.tzname()}</time>')


def source_date(item):
    # The legacy video collector retains an exact Beijing timestamp. News has
    # only a date: do not invent midnight and silently shift it to another day.
    if item.get('published_at'):
        return local_time(datetime.fromisoformat(item['published_at'])).strftime('%b %d, %H:%M %Z')
    if item['kind'] == 'youtube':
        stamp = datetime.strptime(item['date'], '%Y-%m-%d %H:%M').replace(tzinfo=LEGACY)
        return local_time(stamp).strftime('%b %d, %H:%M %Z')
    return item['date']


def nearest_year(text, fmt, anchor, zone):
    candidates = []
    for year in (anchor.year - 1, anchor.year, anchor.year + 1):
        try:
            candidates.append(datetime.strptime(f'{year} {text}', '%Y ' + fmt).replace(tzinfo=zone))
        except ValueError:
            pass
    if not candidates:
        raise ValueError('Invalid archived timestamp')
    return min(candidates, key=lambda value: abs(value.timestamp() - anchor.timestamp()))


def convert_page(page, key):
    """Convert known legacy mastheads without touching stories, images or URLs."""
    converted = re.search(r'data-display-day="(\d{4}-\d{2}-\d{2})"', page)
    if converted:
        return page, converted.group(1)
    anchor = datetime.strptime(key, '%Y-%m-%d').replace(tzinfo=LEGACY)
    header = re.search(r'<div class="mh-date">(.*?)</div>', page, re.S)
    if not header:
        raise ValueError('Missing archived publication header: ' + key)
    issued = re.search(r'issued ([A-Z][a-z]{2} \d{1,2}, \d{2}:\d{2}) (?:PST|PDT|PT)\b', header.group(1))
    if not issued:
        raise ValueError('Missing archived Pacific issue time: ' + key)
    stamp = nearest_year(issued.group(1), '%b %d, %H:%M', anchor, PACIFIC)
    day = stamp.strftime('%Y-%m-%d')
    old_date = anchor.strftime('%B %d, %Y').replace(' 0', ' ')
    page = page[:header.start(1)] + masthead(stamp) + page[header.end(1):]
    page = re.sub(r'(<title>AI Daily — ).*?(</title>)',
                  lambda m: m.group(1) + date_label(stamp) + m.group(2), page, count=1)
    page = re.sub(r'(<footer\b.*?</footer>)',
                  lambda m: m.group(1).replace(old_date, date_label(stamp)), page, flags=re.S)

    def video_label(match):
        text = match.group(2)
        if re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', text):
            source = datetime.strptime(text, '%Y-%m-%d %H:%M').replace(tzinfo=LEGACY)
        elif re.fullmatch(r'[A-Z][a-z]{2} \d{1,2}, \d{2}:\d{2}', text):
            source = nearest_year(text, '%b %d, %H:%M', anchor, LEGACY)
        else:
            return match.group(0)
        return match.group(1) + local_time(source).strftime('%b %d, %H:%M %Z') + match.group(3)

    page = re.sub(r'(<span class="(?:hero-tag-cell|si-tag)">)([^<]+)(</span>)', video_label, page)
    def coverage_note(match):
        note = ('发布与视频时间采用美西时间（PST/PDT）；仅有日期的新闻保留已记录日期，不推算具体时刻。'
                if re.search(r'[\u4e00-\u9fff]', match.group(2)) else
                'Issue and video times use Pacific Time (PST/PDT). Date-only news labels retain their recorded dates.')
        return match.group(1) + match.group(2) + ' ' + note + match.group(3)
    page = re.sub(r'(<details class="coverage-details">.*?<p>)(.*?)(</p>)', coverage_note, page, flags=re.S)
    page = page.replace('<body', f'<body data-display-day="{day}" data-display-timezone="America/Los_Angeles"', 1)
    return page, day


def refresh_display(repo):
    """Idempotent, offline presentation migration; never generate content/images."""
    repo = Path(repo)
    updates, days = {}, {}
    for path in sorted((repo / 'archive').glob('????-??-??.html')):
        page, day = convert_page(path.read_text(), path.stem)
        updates[path], days[path.stem] = page, day
    status_path = repo / 'publication-status.json'
    status = json.loads(status_path.read_text())
    updates[repo / 'index.html'], display_day = convert_page((repo / 'index.html').read_text(), status['day'])
    listing_path = repo / 'archive/index.html'
    listing = listing_path.read_text()
    for key, day in days.items():
        pattern = r'(<a href="' + re.escape(key) + r'\.html"[^>]*>\s*<span class="issue-date">)[^<]+(</span>)'
        listing = re.sub(pattern, lambda m: m.group(1) + day + m.group(2), listing)
    listing = listing.replace('Beijing Time · UTC+8', 'Pacific Time · PST / PDT')
    listing = listing.replace('北京时间 UTC+8', '美西时间 PST / PDT')
    updates[listing_path] = listing
    status['display_day'] = display_day
    status['display_timezone'] = 'America/Los_Angeles'
    status['compiled_at'] = local_time(datetime.fromisoformat(status['compiled_at'])).isoformat()
    updates[status_path] = json.dumps(status, ensure_ascii=False, indent=2) + '\n'
    # Validate every legacy page before writing any changes.
    changed = []
    for path, text in updates.items():
        if path.read_text() != text:
            path.write_text(text)
            changed.append(str(path.relative_to(repo)))
    return changed


if __name__ == '__main__':
    changed = refresh_display(Path(__file__).resolve().parent.parent)
    print(f'Updated {len(changed)} display files; no content or image generation.')
