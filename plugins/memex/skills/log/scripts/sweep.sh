#!/usr/bin/env bash
# Catch-up sweep: log transcripts that no SessionEnd / PreCompact hook logged
# (crashed sessions, sessions left open; only those idle for an hour or more),
# then file the log's new facts into knowledge, apply the dream proposals an earlier
# apply left approved (a run cut short), propose consolidations (dream), then back up.
# Started by hook.sh at session start, at most once a day.
set -uo pipefail

readonly IDLE_MINUTES=60
SCRIPT_DIR=$(dirname "$(readlink -f "$0")")
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

find "$TRANSCRIPTS_DIR" -mindepth 2 -maxdepth 2 -name '*.jsonl' \
  -mmin +"$IDLE_MINUTES" -print0 |
  while IFS= read -r -d '' transcript; do
    "$SCRIPT_DIR/write.sh" "$transcript" || echo "failed: $transcript" >&2
  done

readonly KNOWLEDGE_SCRIPTS="$SCRIPT_DIR/../../knowledge/scripts"
"$KNOWLEDGE_SCRIPTS/file.sh" || echo "knowledge: filing failed" >&2
"$KNOWLEDGE_SCRIPTS/dream.sh" apply || echo "knowledge: dream apply failed" >&2
"$KNOWLEDGE_SCRIPTS/dream.sh" propose || echo "knowledge: dream failed" >&2
"$SCRIPT_DIR/backup.sh" || echo "backup: failed" >&2
