#!/bin/zsh
# Unattended daily publish — runs /publish-brief in a headless Claude session.
# Scheduled by launchd (com.charlotte.ai-daily-publish) after the fetch job.
#
# Requested explicitly by Charlotte: she does not want to trigger the publish by
# hand each day. Tools are allowlisted to what the skill needs rather than
# bypassing permissions wholesale, since this session pushes to a public repo
# with nobody watching.
#
# The rating queue (SKILL.md step 7) cannot be answered headlessly, so the
# headless run instructs the skill to write the queue to rating-queue.md
# instead; Charlotte answers it in any later interactive session.
#
# Manual run:  ~/.claude/ai-daily/publish-daily.sh

set -u

ROOT="$HOME/.claude/ai-daily"
LOG="$ROOT/publish.log"
PY="$ROOT/venv/bin/python"
if [[ "${1:-}" != "--locked" ]]; then
  exec "$PY" "$ROOT/daily-runtime.py" publish-lock
fi
CLAUDE="$HOME/.local/bin/claude"
export AI_DAILY_DATED_COVERS=1

log() { print -r -- "[$(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S CST')] $*" >> "$LOG"; }

log "=== publish start ==="

DAY=$(TZ=Asia/Shanghai date +%Y-%m-%d)

# News and YouTube are sufficient to publish. An empty/failed X feed must not
# force a new fetch or block the other sources. The fetch runtime serializes jobs
# and records per-source failures for the brief to disclose.
if ! "$PY" "$ROOT/daily-runtime.py" ready "$DAY"; then
  log "usable data for $DAY missing or stale — fetching first"
  "$ROOT/fetch-daily.sh" || { log "FATAL: no usable news or YouTube data"; exit 1; }
fi

cd "$HOME/projects/ai-daily-page" || { log "FATAL: pages repo missing"; exit 1; }

if [[ -x "$CLAUDE" ]]; then
"$CLAUDE" -p "/publish-brief — headless run: Keep the original Rationalist layout. Skip fetch-heroes.py and gen-hero.py; the independent daily-cover.py finalizer supplies a dated illustration after text publication. Do not change or copy shared image assets.  the cached data in ~/.claude/ai-daily/data/$DAY/ is fresh within six hours, do NOT re-fetch and do not start any long-running background command. Read fetch-status.json when present and the .err files. Exclude failed or stale sources; disclose source failures in both language panels and the footer. An empty or failed X feed does not block publication. Do every other step, but for Step 7 write the rating queue to ~/.claude/ai-daily/rating-queue.md (overwrite) instead of asking in chat, and do not wait for answers." \
  --permission-mode acceptEdits \
  --allowedTools \
    "Read" "Write" "Edit" "Skill" "Artifact" "Glob" "Grep" \
    "Bash(~/.claude/ai-daily/*)" \
    "Bash(/Users/charlottezhou/.claude/ai-daily/*)" \
    "Bash(git *)" "Bash(curl *)" "Bash(date *)" "Bash(TZ=*)" \
    "Bash(ls *)" "Bash(cp *)" "Bash(mkdir *)" \
    "Bash(grep *)" "Bash(head *)" "Bash(tail *)" "Bash(wc *)" "Bash(until *)" \
  --output-format text \
  >> "$LOG" 2>&1

rc=$?
else
  log "WARN: editorial CLI unavailable"
  rc=1
fi
log "=== publish end (exit $rc) ==="

# Text publication and image publication are independent of the editorial model.
if [[ $rc -ne 0 ]] || ! "$PY" "$ROOT/daily-runtime.py" verify "$DAY"; then
  log "WARN: normal publication unavailable; trying labeled source-list edition"
  "$PY" "$ROOT/publish-fallback.py" --day "$DAY" --publish >> "$LOG" 2>&1 || { log "FAIL: text fallback failed"; exit 1; }
fi
"$PY" "$ROOT/daily-runtime.py" verify "$DAY" || { log "FAIL: text edition not live"; exit 1; }
if "$PY" "$ROOT/daily-cover.py" --day "$DAY" --publish >> "$LOG" 2>&1; then
  log "OK: edition and dated cover both verified online"
  exit 0
fi
log "PARTIAL: text published; today's cover unavailable (see covers/$DAY.json)"
exit 1
