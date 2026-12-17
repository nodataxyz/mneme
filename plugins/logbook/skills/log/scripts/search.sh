#!/usr/bin/env bash
# Search dixie's session history for a case-insensitive extended regex:
# log entries (JSON and markdown), then the text of matching transcripts.
# Inside an owner's folder (owner_of), that owner's sessions only: entries whose
# folder and commits are all its, transcripts started in its folders; the markdown
# days, which name no owner, are left out. Elsewhere (~/ops, home), every owner's.
# Read-only. Usage: search.sh [--transcripts] <regex>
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

# The owner of a home key (<Host>/<owner>/<repo>, or a folder's first three under
# home); none for ~/ops, scratch topics, test runs. A folder's key, as home_key.
# shellcheck disable=SC2016 # jq's variables, not the shell's
readonly JQ_OWNERS='
  def owner_of_key: split("/") as $p
    | if ($p | length) >= 2 and ($p[0] | test("^([.]|scratch$|tmp$)") | not)
      then $p[1] else empty end;
  def key_of($folder): $folder
    | if startswith($home + "/src/") then .[($home | length) + 5:]
      elif startswith($home + "/") then .[($home | length) + 1:] else empty end
    | split("/")[:3] | join("/");
  def owners: [(.repos // [])[], key_of(.cwd // "")] | map(owner_of_key) | unique;'

echo "## entries.jsonl"
if [[ -f $ENTRIES ]]; then
  jq -c --arg re "$pattern" --arg owner "$owner" --arg home "$HOME" "$JQ_OWNERS"'
    select(tostring | test($re; "i"))
    | select($owner == "" or owners == [$owner])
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
  # Text only; earlier /log questions are not answers.
  matches=$(jq -r 'select((.type == "user" or .type == "assistant") and .isSidechain != true)
    | .timestamp as $t | .type as $who | .message.content
    | if type == "string" then . else (.[]? | select(.type == "text") | .text) end
    | select(test("^/((recall|memex|logbook):)?log ") | not)
    | "\($t[:16]) \($who): \(gsub("\n"; " "))"' "$transcript" 2>/dev/null |
    grep -i -E "$pattern" | cut -c1-400 | head -n "$MAX_TRANSCRIPT_LINES" || true)
  [[ -n $matches ]] || continue
  if [[ -n $owner ]]; then  # started in the owner's folders only
    folder=$(jq -r 'select(.cwd) | .cwd' "$transcript" 2>/dev/null | head -n 1)
    [[ $(owner_of "$folder") == "$owner" ]] || continue
  fi
  echo "### $(basename "$transcript" .jsonl) ($(date -r "$transcript" +%F))"
  echo "$matches"
done
