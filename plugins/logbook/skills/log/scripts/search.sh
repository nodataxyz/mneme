#!/usr/bin/env bash
# Search dixie's session history for a case-insensitive extended regex:
# log entries (JSON and markdown), then the text of matching transcripts; inside an
# owner's folder, that owner's only (ARCHITECTURE.md, log). Before the migration, the
# log in memex's folder. Read-only. Usage: search.sh [--transcripts] <regex>
set -euo pipefail

SCRIPT_DIR=$(dirname "$(readlink -f "$0")")
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"
readonly MAX_TRANSCRIPT_LINES=60

search_transcripts=false
if [[ ${1:-} == --transcripts ]]; then search_transcripts=true; shift; fi
pattern=${1:?usage: search.sh [--transcripts] <regex>}
owner=$(owner_of "$PWD")
[[ -z $owner ]] || echo "## Scope: $owner's sessions only (from ~/ops, every owner's)"
if is_old_layout; then  # the writers refuse the new log until then; removed with migrate/logbook-dir.sh
  echo "## The log not migrated yet: read from ~/memex/log"
  LOG_DIR=$OLD_LOG_DIR
  ENTRIES=$LOG_DIR/entries.jsonl
fi

# Whether an entry is all $owner's: its folder in the owner's (key_owner's rule, in
# either layout) and every home key of its folder and commits' clones the owner's.
# shellcheck disable=SC2016 # jq's variables, not the shell's
readonly JQ_IS_OWNERS='
  def key_owner: split("/")
    | if length >= 2 and (.[0] | test($no_owner_hosts) | not) then .[1] else null end;
  def is_owners: (.cwd // "") as $folder
    | ([$home + "/src/", $home + "/"]
       | any(. as $root | $folder | startswith($root)
             and (.[($root | length):] | key_owner) == $owner))
    and ((.repos // []) | all(key_owner == $owner));'

echo "## entries.jsonl"
if [[ -f $ENTRIES ]]; then
  jq -c --arg re "$pattern" --arg owner "$owner" --arg home "$HOME" \
    --arg no_owner_hosts "$NO_OWNER_HOSTS" "$JQ_IS_OWNERS"'
    select(tostring | test($re; "i"))
    | select($owner == "" or is_owners)
    | {session, end, topic, done, found, decided, remember, next}' "$ENTRIES"
fi

day_files=("$LOG_DIR"/????-??-??.md)
if [[ -z $owner && -f ${day_files[0]} ]]; then
  echo
  echo "## Markdown log (matching entries)"
  # Print each "## " entry that contains a match, prefixed by its file name.
  awk -v re="$pattern" '
    BEGIN { re = tolower(re) }
    FNR == 1 || /^## / { if (hit) printf "%s", entry; entry = ""; hit = 0 }
    FNR == 1 { file = FILENAME; sub(/.*\//, "", file) }
    { entry = entry file ": " $0 "\n"; if (tolower($0) ~ re) hit = 1 }
    END { if (hit) printf "%s", entry }' "${day_files[@]}"
fi

$search_transcripts || exit 0
echo
echo "## Transcripts (user and dixie text only)"
grep -l -i -E "$pattern" "$TRANSCRIPTS_DIR"/*/*.jsonl 2>/dev/null | while read -r transcript; do
  if [[ -n $owner ]]; then  # started in the owner's folders only: its first folder
    folder=$(jq -R -n -r 'first(inputs | fromjson? | .cwd? // empty)' "$transcript" 2>/dev/null || true)
    [[ -n $folder && $(key_owner "$folder") == "$owner" ]] || continue
  fi
  # Text only; earlier /log questions are not answers.
  matches=$(jq -r 'select((.type == "user" or .type == "assistant") and .isSidechain != true)
    | .timestamp as $t | .type as $who | .message.content
    | if type == "string" then . else (.[]? | select(.type == "text") | .text) end
    | select(test("^/((recall|memex|logbook):)?log ") | not)
    | "\($t[:16]) \($who): \(gsub("\n"; " "))"' "$transcript" 2>/dev/null |
    grep -i -E "$pattern" | cut -c1-400 | head -n "$MAX_TRANSCRIPT_LINES" || true)
  [[ -n $matches ]] || continue
  echo "### $(basename "$transcript" .jsonl) ($(date -r "$transcript" +%F))"
  echo "$matches"
done
