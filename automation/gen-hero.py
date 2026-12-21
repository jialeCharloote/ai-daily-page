#!/usr/bin/env python3
"""Generate the day's YouTube hero image from the style library.

    gen-hero.py <YYYY-MM-DD> <theme line>  [--dry-run]

Picks the least-recently-used enabled style from styles/styles.json, composes a
prompt from the style descriptor plus the day's theme (typically the YouTube
hero video's title), and renders it with OpenAI gpt-image-2. The result
replaces output/youtubepicks.jpg atomically and is archived to
styles/generated/<date>-<style>.jpg so Charlotte can later see which styles
she liked.

Failure philosophy matches fetch-heroes.py: any error keeps yesterday's image,
prints [WARN], and exits 0 — image generation must never block publishing.

API key: $OPENAI_API_KEY, else ~/.claude/private/openai-key (0600).
--dry-run: print the chosen style and composed prompt, touch nothing.
"""
import base64
import json
import os
import sys
import urllib.request

ROOT = os.path.expanduser('~/.claude/ai-daily')
STYLES = os.path.join(ROOT, 'styles', 'styles.json')
OUT = os.path.join(ROOT, 'output', 'youtubepicks.jpg')
ARCHIVE_DIR = os.path.join(ROOT, 'styles', 'generated')
MAX_BYTES = 8 * 1024 * 1024

# The layout crops this image into a wide ~660x280 band (object-fit: cover), so
# the composition must survive a horizontal center crop; and the caption block
# below it supplies all wording, so any text inside the image is a defect.
CONSTRAINTS = (
    'Wide landscape composition with a single clear focal subject kept near the '
    'horizontal center band. Absolutely no text, letters, numbers, logos, or '
    'watermarks anywhere in the image.'
)


def warn_exit(msg):
    print(f'[WARN] hero image kept as-is — {msg}', file=sys.stderr)
    sys.exit(0)


def load_key():
    key = os.environ.get('OPENAI_API_KEY')
    if key:
        return key.strip()
    path = os.path.expanduser('~/.claude/private/openai-key')
    if os.path.exists(path):
        return open(path).read().strip()
    return None


def pick_style(data):
    enabled = [s for s in data['styles'] if s.get('enabled', True)]
    if not enabled:
        return None
    # LRU: never-used first (by insertion order), then oldest last_used.
    return sorted(enabled, key=lambda s: (s['last_used'] is not None,
                                          s['last_used'] or ''))[0]


def compose_prompt(style, theme):
    return (f"{style['prompt']}. "
            f"The scene loosely evokes this theme without depicting it literally: "
            f"{theme}. {CONSTRAINTS}")


def generate(key, prompt):
    body = json.dumps({
        'model': 'gpt-image-2',
        'prompt': prompt,
        'size': '1536x1024',
        'quality': 'medium',
        'output_format': 'jpeg',
        'n': 1,
    }).encode()
    req = urllib.request.Request(
        'https://api.openai.com/v1/images/generations',
        data=body,
        headers={'Authorization': f'Bearer {key}',
                 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=210) as r:
        resp = json.load(r)
    return base64.b64decode(resp['data'][0]['b64_json'])


def save_atomic(path, data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError(f'bad size: {len(data) if data else 0}')
    if data[:3] != b'\xff\xd8\xff':
        raise ValueError('not a JPEG')
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)


def main():
    args = [a for a in sys.argv[1:] if a != '--dry-run']
    dry = '--dry-run' in sys.argv
    if len(args) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    date, theme = args[0], ' '.join(args[1:])

    try:
        data = json.load(open(STYLES, encoding='utf-8'))
    except Exception as e:
        warn_exit(f'cannot read styles.json ({e})')

    style = pick_style(data)
    if style is None:
        warn_exit('no enabled styles')

    prompt = compose_prompt(style, theme)
    print(f"[STYLE] {style['id']} ({style['name']})", file=sys.stderr)
    print(f'[PROMPT] {prompt}', file=sys.stderr)
    if dry:
        return

    key = load_key()
    if not key:
        warn_exit('no OpenAI key (set OPENAI_API_KEY or ~/.claude/private/openai-key)')

    try:
        img = generate(key, prompt)
        save_atomic(OUT, img)
    except Exception as e:
        warn_exit(f'generation failed ({type(e).__name__}); see image status, no automatic retry today')

    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    with open(os.path.join(ARCHIVE_DIR, f"{date}-{style['id']}.jpg"), 'wb') as f:
        f.write(img)

    style['last_used'] = date
    style['uses'] = style.get('uses', 0) + 1
    tmp = STYLES + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STYLES)

    print(f"[OK] youtubepicks.jpg <- {style['id']} ({len(img)} bytes), "
          f'archived to styles/generated/', file=sys.stderr)


if __name__ == '__main__':
    main()
