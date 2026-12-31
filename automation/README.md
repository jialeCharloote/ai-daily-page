# AI Daily cloud publication

The active publisher is [Publish AI Daily](../.github/workflows/publish-daily.yml).
It runs in GitHub Actions every day at **08:23 America/Los_Angeles**, including
Pacific daylight-saving changes. Reader-facing edition dates, archive labels and
video timestamps use **Pacific Time (PST/PDT)**. Date-only news records retain
their recorded dates because an exact publication time is not available.
GitHub scheduling may run late; it is not an exact-time delivery guarantee.
No Mac, Claude desktop session, local Python environment or login cookies are needed.

Existing edition/cache keys and archive/cover filenames keep their historical
Beijing-based identifiers to preserve URLs and paid-call checkpoints. They are
identifiers, not the displayed publication date. `publication-status.json` adds
`display_day` and `display_timezone`; `compiled_at` retains the same instant with
its Pacific offset. The collectors' freshness window is unchanged. Run
`python3 automation/publication_time.py` to refresh existing display metadata
offline, without generating content or images.

## Pipeline

1. Fetch dated public news and YouTube RSS feeds (today/yesterday Beijing, at most
   48 hours old), deduplicate, cap each source, prioritize Greg Isenberg when fresh.
2. Generate English and Chinese briefs with one structured `gpt-5.4-mini` API call.
   The model receives only source titles/excerpts, cannot add URLs or IDs, and must
   disclose title-only leads. Video cards pose a question to check while watching. The section discloses
   that only titles were available. No transcript review is implied.
3. Generate **two separate `gpt-image-2` illustrations**: Spotlight follows its news
   lead; YouTube follows its video lead. Each uses a different least-recently-used
   enabled style from the original 12-style `styles.json` library. No fixed daily palette.
4. Keep the Rationalist layout, language switching, archive and original navigation.
   Save immutable dated section filenames and hashes. An existing published edition
   is reused on rerun, so its images and text are not regenerated or overwritten.
5. Commit generated files, deploy an explicit Pages artifact, and verify live HTML,
   publication metadata and the exact bytes of each image.

**X is not configured** in the cloud. The page says so. No account database or cookies
are copied to GitHub. The Claude articles RSS feed and Anthropic headline links support the current
site structure. A successful empty feed counts as checked. Failed sources alongside
successful ones are marked partial, even on days without fresh articles. An alternate
URL that succeeds recovers the feed. Section counts distinguish items from publishers.
A failed generation leaves the last successful live edition in place and fails the run.

## Credentials and operation

Repository Actions secret: **OPENAI_API_KEY**. It is passed only to the generation
step and never stored in code, generated metadata, Pages artifacts or log messages.
API usage is billed to the associated API account. Normal editions use one text call
and up to two image calls; an ordinary rerun uses completed daily checkpoints.

Run manually with the workflow's **Run workflow** button. Leave `retry_failed` off
unless a previous paid call failed. Turning it on retries only unfinished calls;
successful images and editorial output remain cached. Check `editions/YYYY-MM-DD.json`
and the run logs first: a timed-out API call may have been billed even without a result.
Daily checkpoints are committed even on normal handled failures. A runner termination
before the checkpoint commit can lose that day's progress; inspect before rerunning.

Pages must use **GitHub Actions** as its build source. The workflow uses its scoped
`GITHUB_TOKEN` to commit and the Pages deployment token; no personal access token is
stored as a repository secret. Official Actions are pinned to commit SHAs.

The legacy shell scripts in this directory document the former local installation.
Once the first cloud run is verified, disable both Mac launchd jobs (`com.charlotte.ai-daily`
and `com.charlotte.ai-daily-publish`) to avoid two publishers. Keep their plist backups
for rollback. Use only one scheduler at a time.

## Validation

```sh
python3 -m unittest discover -s automation -p 'test_*.py'
python3 automation/cloud_daily.py --verify
SITE_URL=https://jialecharloote.github.io/ai-daily-page/ python3 automation/verify_live.py
```

The public collectors are adapted from [jazzleg66/AI-Daily](https://github.com/jazzleg66/AI-Daily).
Their MIT license is preserved in `collectors/LICENSE`.

## Reading priorities and repeat handling

The daily feed includes Google DeepMind, Hugging Face and MIT Technology Review's AI feed.
Before applying source limits, compare each link against the prior seven calendar days
of published editions. Ignore tracking parameters and normalize YouTube video IDs.
If every fresh link was already featured, preserve the dated live edition and skip
paid generation. An empty or failed collection still triggers a publication error.

One editorial request supplies bilingual reading guidance for each item and a priority
from 1 to 5. The first three picks balance priority with section, publisher and topic
diversity. Fewer items produce a shorter list. Each pick links to its original source.
The remaining items show their guidance beside the summary. Video-only suggestions
are based on titles, with no claim of having watched the video.

TechCrunch AI, TechRadar AI and The Decoder are collected on every scheduled run.
Their RSS timestamps are retained for precise Pacific dates and freshness checks.
News selection rotates through publishers before choosing a second story from
the same source. The cap is eight articles. Missing sources are disclosed.
