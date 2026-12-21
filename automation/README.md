# Daily publication and cover images

These scripts back the existing local launchd publisher. `publish-daily.sh` runs at 08:23 local time after source collection. The Mac must be awake and online. It composes the normal edition or a labeled source-list fallback, then finalizes one dated cover independently of the editorial model.

`daily-cover.py` derives the image theme from the published edition's hero titles, requires today's Beijing edition, and invokes the existing `gen-hero.py` using the enabled style library at `~/.claude/ai-daily/styles/styles.json`. Styles rotate by least recent use; colors and textures are not fixed. `gen-hero.py` uses the configured OpenAI image API with `gpt-image-2`, medium quality, one image. Credentials stay outside this repository.

Images and generation metadata are saved as `covers/YYYY-MM-DD.{jpg,png,json}`. Both language panels and the dated archive use the same edition asset. Historical images are not overwritten. Repeated runs reuse a successful image. A failed or interrupted generation records its status and does not make another automatic API attempt that day; the text remains published and the job reports partial failure. Runtime status lives in `~/.claude/ai-daily/covers/` and `last-cover-success.json`.

The publisher sets `AI_DAILY_DATED_COVERS=1` so `build-site.sh` does not overwrite shared legacy images. The finalizer verifies both live pages and the image's SHA-256 digest before reporting success. It never forces Git history or publishes unrelated changes.

Install the runtime scripts together under `~/.claude/ai-daily/`, retaining the existing venv, source collectors, style library and credentials. Keep local backups before replacing scripts. The existing launchd entrypoint does not change. Run with the configured venv:

```
~/.claude/ai-daily/publish-daily.sh
~/.claude/ai-daily/venv/bin/python ~/.claude/ai-daily/daily-cover.py --publish
```

The December 22, 2026 image was generated with the built-in image tool using the existing isometric-minimal style direction and seeded into the daily cache. Its prompt and provenance are in the dated cover metadata. Subsequent scheduled images use the configured API. The scheduled future generation has not yet occurred.

Validation: 22 unit tests cover source freshness, safe fallback publishing, style rotation, disabled styles, one generation attempt per day, dated image paths, history preservation, and live page checks. Run `python3 -m unittest discover -s automation -p 'test*.py'`.
