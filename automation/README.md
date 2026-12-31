# AI Daily cloud publication

The active publisher is [Publish AI Daily](../.github/workflows/publish-daily.yml).
It runs in GitHub Actions every day at **08:00 and 16:00 America/Los_Angeles**, including
Pacific daylight-saving changes. Reader-facing edition dates, archive labels and
video timestamps use **Pacific Time (PST/PDT)**. Date-only news records retain
their recorded dates because an exact publication time is not available.
GitHub scheduling may run late; it is not an exact-time delivery guarantee.
No Mac, Claude desktop session, local Python environment or login cookies are needed.

Both runs use one Pacific calendar day. The archive key is the following ISO date,
matching existing winter filenames even during daylight saving time. Existing
URLs remain unchanged. Reader-facing dates always use Pacific time.

At 08:00 the publisher builds a complete edition. At 16:00 it only checks news
when today's edition exists. The update excludes links already published in
the morning or prior seven editions by date, and matching normalized headlines
within the issue. Timed stories must post after the morning collection. For
date-only stories, include unseen entries dated within the current Pacific
day's range of source dates. The afternoon batch can add up to eight articles.
Without additions, only the coverage status and check timestamps are refreshed on
the current homepage and matching archive page. The issue time, articles, and covers
stay unchanged. No model is called. A news-only check preserves the video result. New articles receive one
bilingual editorial call. Existing leads, illustrations and videos are retained.
Only a previously missing news section needs a new illustration. If no morning
edition exists, the second slot can produce the full issue.

Manual runs reuse the published page by default. Select `afternoon` to run
the news check or resume a pending supplement. The same rules for retrying
failed calls apply. A completed supplement is never appended twice.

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
paid generation. An empty collection retains the last verified edition and records source health. Without a previous edition, publication fails.

One editorial request supplies bilingual reading guidance for each item and a priority
from 1 to 5. The first three picks balance priority with section, publisher and topic
diversity. Fewer items produce a shorter list. Each pick links to its original source.
The remaining items show their guidance beside the summary. Video-only suggestions
are based on titles, with no claim of having watched the video.

TechCrunch AI, TechRadar AI and The Decoder are collected on every scheduled run.
Their RSS timestamps are retained for precise Pacific dates and freshness checks.
News selection rotates through publishers before choosing a second story from
the same source. The cap is eight articles. Missing sources are disclosed.

## Source recovery

Anthropic checks dates attached to individual headlines and confirms publication
on the article page. The newsroom clock and sitemap modification dates are never
publication dates. A current headline without a verified article raises a warning.
The AI Valley uses dated public newsletter links on its archive or home page.
If the SCSP Substack feed is unavailable, the collector checks the organization's
own public feed. The two channels can publish different material. The successful
endpoint is logged and article links retain their original destinations.

## Expandable source reports

Both collectors accept `--report` to return items and per-feed outcomes. Without
that flag their original list format is preserved. Counts reflect fresh entries
before deduplication, editorial caps and selection. Zero is a successful empty
check. A failed request shows a dash. A successful alternative is marked with
the configured primary and selected endpoints. Every.to feeds are separate rows.

The bilingual disclosure reads `source_reports` in the edition checkpoint and
publication status. Times are individual check completion times in Pacific time.
Afternoon runs replace only news rows. On the first manual publication of an
older issue without reports, both collectors run once without any paid calls.
