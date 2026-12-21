#!/bin/zsh
# Build both published surfaces from one source: the Rationalist brief the skill
# generates (r-brief-<date>.html). That file is the design Charlotte wants kept.
#
#   GitHub Pages  — the file as-is, plus the two hero images. Pages has no CSP,
#                   so its Google Fonts link and <img src="..."> both work.
#   Artifact      — the same page as a fragment (the host supplies the document
#                   shell), with the hero images inlined as data: URIs and the
#                   font <link> dropped, because the Artifact CSP blocks every
#                   external host and a linked font would silently fall back.
#                   The template already declares Georgia / Songti SC fallbacks,
#                   so it degrades the way its author intended.
#
# Usage: ~/.claude/ai-daily/build-site.sh <YYYY-MM-DD>

set -eu

DATE="${1:?usage: build-site.sh YYYY-MM-DD}"
OUT="$HOME/.claude/ai-daily/output"
SRC="$OUT/r-brief-$DATE.html"
REPO="$HOME/projects/ai-daily-page"
PY="$HOME/.claude/ai-daily/venv/bin/python"

[[ -f "$SRC" ]] || { print -u2 "missing brief: $SRC"; exit 1; }

mkdir -p "$REPO/archive"

# ── GitHub Pages: verbatim, with the images alongside ──
cp "$SRC" "$REPO/index.html"
cp "$SRC" "$REPO/archive/$DATE.html"

# Link the archive from the footer. The skill's template has no such link, so add
# it to the Pages copies only — the fragment for the Artifact is built from $SRC.
sed -i '' 's|<span class="f-credit">|<span class="f-credit"><a href="archive/" style="color:inherit">往期存档 / Archive</a> · |' "$REPO/index.html"
sed -i '' 's|<span class="f-credit">|<span class="f-credit"><a href="./" style="color:inherit">往期存档 / Archive</a> · |' "$REPO/archive/$DATE.html"
if [[ "${AI_DAILY_DATED_COVERS:-0}" != "1" ]]; then
  cp "$OUT/spotlight.jpg" "$OUT/youtubepicks.jpg" "$REPO/"
  cp "$OUT/spotlight.jpg" "$OUT/youtubepicks.jpg" "$REPO/archive/"
fi

# ── Artifact: fragment + inlined images, no external font link ──
"$PY" - "$SRC" "$OUT/spotlight.jpg" "$OUT/youtubepicks.jpg" "$OUT/page.html" <<'PYEOF'
import base64, re, sys

src, spot, yt, dest = sys.argv[1:5]
html = open(src, encoding='utf-8').read()

def data_uri(path):
    return 'data:image/jpeg;base64,' + base64.b64encode(open(path, 'rb').read()).decode()

html = html.replace('src="spotlight.jpg"', f'src="{data_uri(spot)}"')
html = html.replace('src="youtubepicks.jpg"', f'src="{data_uri(yt)}"')

# The CSP blocks fonts.googleapis.com outright; drop the preconnects and the
# stylesheet link so the page does not wait on requests that cannot succeed.
html = re.sub(r'\s*<link rel="preconnect"[^>]*>', '', html)
html = re.sub(r'\s*<link href="https://fonts\.googleapis\.com[^>]*>', '', html)

# Reduce to a fragment: the Artifact host supplies doctype/html/head/body.
title = re.search(r'<title>(.*?)</title>', html, re.S)
head = re.search(r'<head>(.*?)</head>', html, re.S).group(1)
body = re.search(r'<body>(.*?)</body>', html, re.S).group(1)
style = re.search(r'<style>.*?</style>', head, re.S).group(0)

parts = []
if title:
    parts.append(f'<title>{title.group(1)}</title>')
parts.append(style)
parts.append(body.strip())
open(dest, 'w', encoding='utf-8').write('\n\n'.join(parts) + '\n')
print(f'artifact fragment: {dest} ({len(open(dest, encoding="utf-8").read()):,} chars)')
PYEOF

print -r -- "pages: $REPO/index.html ($(wc -c < "$REPO/index.html" | tr -d ' ') bytes)"
