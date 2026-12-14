#!/usr/bin/env bash
# Checks that memex reads both home layouts alike: clones in ~/<Host>/<owner>/<repo>
# and, by role, in ~/src/<Host>/<owner>/<repo>. Runs against a temporary $HOME with
# local git repositories; never touches the real home.
# Usage: tests/home-layouts.sh
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly REPO_DIR
readonly SCRIPTS="$REPO_DIR/plugins/memex/skills"
readonly COMMITTER=test@example.invalid
failures=0

# Run as a git hook (pre-commit), git exports the outer repository's GIT_DIR and
# GIT_INDEX_FILE: the temporary clones would read its index and commit into it.
# A caller's committer identity would override $COMMITTER, which extract.sh filters on.
# shellcheck disable=SC2046 # one variable name per word
unset $(git rev-parse --local-env-vars) GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL

HOME=$(mktemp -d)
export HOME
trap 'rm -rf "$HOME"' EXIT
export GIT_CONFIG_GLOBAL="$HOME/.gitconfig" GIT_CONFIG_NOSYSTEM=1
git config --global user.name test
git config --global user.email "$COMMITTER"

# Fails the test unless got equals want.
expect() {
  local what=$1 got=$2 want=$3
  if [[ $got == "$want" ]]; then
    echo "ok: $what"
  else
    echo "FAIL: $what: got '$got', want '$want'"
    failures=$((failures + 1))
  fi
}

# Creates a git repository at path with one commit.
make_clone() {
  mkdir -p "$1"
  git -C "$1" init -q -b main
  git -C "$1" commit -q --allow-empty -m init
}

scope() { "$SCRIPTS/knowledge/scripts/knowledge.sh" scope "$1"; }
# shellcheck source=../plugins/memex/skills/log/scripts/common.sh
home_key() { (source "$SCRIPTS/log/scripts/common.sh" && home_key "$1"); }

make_clone "$HOME/GitHub/beside/repo"
make_clone "$HOME/src/GitHub/byrole/repo"
mkdir -p "$HOME/scratch/topic" "$HOME/src/GitHub/norepo/empty"

expect "scope beside the code" "$(scope "$HOME/GitHub/beside/repo/deep")" beside
expect "scope by role" "$(scope "$HOME/src/GitHub/byrole/repo/deep")" byrole
expect "scope of a path from ~ written before the move" "$(scope "$HOME/GitHub/byrole/repo")" byrole
expect "scope of an owner without a clone" "$(scope "$HOME/src/GitHub/norepo/empty")" global
expect "scope of ~/src" "$(scope "$HOME/src/GitHub")" global
expect "scope of scratch" "$(scope "$HOME/scratch/topic")" global
expect "scope of home" "$(scope "$HOME")" global

expect "key beside the code" "$(home_key "$HOME/GitHub/beside/repo/deep")" GitHub/beside/repo
expect "key by role" "$(home_key "$HOME/src/GitHub/byrole/repo/deep")" GitHub/byrole/repo
expect "key of scratch" "$(home_key "$HOME/scratch/topic")" scratch/topic
expect "key of home" "$(home_key "$HOME")" ""
expect "key outside home" "$(home_key /etc)" ""

# The digest's commits name their repo the same way in both layouts.
start=$(date -u -d '-1 minute' +%FT%TZ)
git -C "$HOME/GitHub/beside/repo" commit -q --allow-empty -m beside
git -C "$HOME/src/GitHub/byrole/repo" commit -q --allow-empty -m byrole
end=$(date -u -d '+1 minute' +%FT%TZ)
transcript="$HOME/transcript.jsonl"
printf '{"sessionId":"s","cwd":"%s","timestamp":"%s"}\n{"timestamp":"%s"}\n' \
  "$HOME/src/GitHub/byrole/repo" "$start" "$end" >"$transcript"
expect "commit repos" \
  "$("$SCRIPTS/log/scripts/extract.sh" "$transcript" 1 2 | jq -r '[.commits[].repo] | unique | join(" ")')" \
  "GitHub/beside/repo GitHub/byrole/repo"

# The digest's prompts: typed ones (text beside an image, one queued while Claude
# worked) and a `claude -p` run's; not a tool result or another session's message.
cat >"$HOME/prompts.jsonl" <<'JSONL'
{"type":"user","origin":{"kind":"human"},"message":{"content":[{"type":"image"},{"type":"text","text":"look"}]}}
{"type":"attachment","attachment":{"type":"queued_command","prompt":"also this","origin":{"kind":"human"}}}
{"type":"user","origin":{"kind":"human"},"promptSource":"sdk","message":{"content":"scripted"}}
{"type":"user","message":{"content":[{"type":"tool_result","content":"a result"}]}}
{"type":"user","origin":{"kind":"peer"},"message":{"content":"a peer's message"}}
JSONL
expect "prompts" \
  "$("$SCRIPTS/log/scripts/extract.sh" "$HOME/prompts.jsonl" 1 5 | jq -r '[.messages[] | select(.who == "user") | .text] | join(", ")')" \
  "look, also this, scripted"

# A home holding clones in one layout only still yields a digest.
rm -rf "$HOME/GitHub"
expect "commit repos, ~/src only" \
  "$("$SCRIPTS/log/scripts/extract.sh" "$transcript" 1 2 | jq -r '[.commits[].repo] | unique | join(" ")')" \
  "GitHub/byrole/repo"

((failures == 0)) || { echo "$failures failure(s)"; exit 1; }
echo "all passed"
