#!/usr/bin/env bash
# Print a JSON digest of lines FROM..TO of a Claude Code transcript: the
# user's prompts (typed ones, see ARCHITECTURE.md, Typed prompts, and a `claude -p`
# run's), the tasks another session relayed, dixie's replies, the commits, issues and memory notes that an
# entry may link, and the facts the user asked knowledge to remember. Deterministic;
# the model only summarises it.
# Usage: extract.sh <transcript.jsonl> <from_line> <to_line>
set -euo pipefail

TRANSCRIPT=$1
FROM_LINE=$2
TO_LINE=$3
MAX_TEXT_CHARS=1500
# shellcheck source=common.sh
source "$(dirname "$(readlink -f "$0")")/common.sh"

transcript_part() { sed -n "${FROM_LINE},${TO_LINE}p" "$TRANSCRIPT"; }

# Skips unparsable lines: the last one may be half-written by a live session.
messages_json=$(transcript_part | jq -R -s --argjson max "$MAX_TEXT_CHARS" \
  '
  # A user record, or one queued while Claude worked: its origin.
  def origin:
    if .type == "user" then .origin
    elif .type == "attachment" and .attachment.type == "queued_command" then .attachment.origin
    else null end;
  # A prompt: typed (ARCHITECTURE.md, Typed prompts), or the prompt of a `claude -p` run.
  def is_prompt:
    origin.kind == "human" or (.type == "user" and .promptSource == "sdk");
  # Relayed (ARCHITECTURE.md, Typed prompts): sent by another session, from its
  # address; a subagent hand-back, a bare agent id, is not.
  def is_relayed:
    origin.kind == "peer" and (origin.from | tostring | contains(":"));
  # Its text: a string, or its text blocks (an image beside them); a relayed one,
  # its message without the wrapper when its origin carries it.
  def prompt_text:
    (origin.body | select(. != null and . != ""))
    // (if .type == "attachment" then .attachment.prompt else .message.content end)
    | if type == "array" then map(select(.type == "text") | .text) | join("\n")
      else tostring end;
  [split("\n")[] | fromjson? // empty | select(.isSidechain != true)] as $records
  | {
      session: ($records | map(.sessionId // empty) | first),
      cwd: ($records | map(.cwd // empty) | first),
      start: ($records | map(.timestamp // empty) | first),
      end: ($records | map(.timestamp // empty) | last),
      messages: [$records[]
        | if is_prompt then
            {t: .timestamp, who: "user", text: prompt_text[:$max]}
          elif is_relayed then
            {t: .timestamp, who: "relayed", text: prompt_text[:$max]}
          elif .type == "assistant" then
            .message.content[]? | select(.type == "text")
            | {t: null, who: "dixie", text: .text[:$max]}
          else empty end],
      issues: ([$records[] | .. | strings
        | scan("github\\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/([0-9]+)")
        | "\(.[0])/\(.[1])#\(.[2])"] | unique),
      memory: ([$records[] | select(.type == "assistant") | .message.content[]?
        | select(.type == "tool_use" and (.name == "Write" or .name == "Edit"))
        | .input.file_path // empty | select(test("/\\.claude/projects/[^/]+/memory/"))
        | split("/") | last | rtrimstr(".md")] | unique),
      remember: [$records[]
        | select(is_prompt and .promptSource != "sdk")
        | prompt_text
        | select(test("<command-name>/((recall:)?memex|(memex:)?knowledge)</command-name>"))
        | capture("<command-args>\\s*remember\\s+(?<text>[\\s\\S]*?)\\s*</command-args>")
        | .text | gsub("\\s+"; " ")]
    }')

start=$(jq -r '.start // empty' <<<"$messages_json")
end=$(jq -r '.end // empty' <<<"$messages_json")
committer=$(git config --global user.email)

# The session's claude.ai URLs (announced once, so read from the whole transcript).
session_urls=$({ grep -h -e '"bridge_status"' -e '"remote_session_change"' "$TRANSCRIPT" || true; } |
  jq -R -s -c '[split("\n")[] | fromjson? // empty | .url // .attachment.url // empty] | unique')

# Commits by dixie in any clone during the session window. A commit whose
# Claude-Session trailer names another session is that session's: parallel
# sessions share the window. Without the trailer, the window alone decides.
commits_json=$(
  if [[ -n $start && -n $end ]]; then
    for root in "${CLONE_ROOTS[@]}"; do for git_dir in "$root"/*/*/*/.git; do
      [[ -e $git_dir ]] || continue   # an unmatched glob: no clone in this layout
      repo_dir=$(dirname "$git_dir")
      repo_key=$(home_key "$repo_dir")
      git -C "$repo_dir" log --all --since="$start" --until="$end" --committer="$committer" \
        --format="%h%x1f%cI%x1f%(trailers:key=Claude-Session,valueonly,separator=%x2C)%x1f%s" \
        2>/dev/null |
        while IFS=$'\x1f' read -r hash time sessions subject; do
          jq -n -c --arg repo "$repo_key" --arg hash "$hash" \
            --arg time "$time" --arg sessions "$sessions" --arg subject "$subject" '$ARGS.named'
        done
    done; done
  fi | jq -s -c --argjson own "$session_urls" '
    unique_by(.hash)
    | map(select(.sessions == "" or (.sessions | split(",") | any(IN($own[])))) | del(.sessions))
    | sort_by(.time)')

jq --argjson commits "$commits_json" --argjson from "$FROM_LINE" \
  --argjson to "$TO_LINE" '. + {from_line: $from, to_line: $to, commits: $commits}' \
  <<<"$messages_json"
