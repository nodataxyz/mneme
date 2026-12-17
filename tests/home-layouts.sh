#!/usr/bin/env bash
# Checks that logbook reads both home layouts alike: clones in ~/<Host>/<owner>/<repo>
# and, by role, in ~/src/<Host>/<owner>/<repo>. Runs against a temporary $HOME with
# local git repositories; never touches the real home.
# Usage: tests/home-layouts.sh
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly REPO_DIR
readonly SCRIPTS="$REPO_DIR/plugins/logbook/skills"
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

# shellcheck source=../plugins/logbook/skills/log/scripts/common.sh
home_key() { (source "$SCRIPTS/log/scripts/common.sh" && home_key "$1"); }

make_clone "$HOME/GitHub/beside/repo"
make_clone "$HOME/src/GitHub/byrole/repo"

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
# worked) and a `claude -p` run's; not a tool result. Relayed: another session's
# message, local or remote, its body without the wrapper (the message when the body
# is empty); not a subagent's hand-back.
cat >"$HOME/prompts.jsonl" <<'JSONL'
{"type":"user","origin":{"kind":"human"},"message":{"content":[{"type":"image"},{"type":"text","text":"look"}]}}
{"type":"attachment","attachment":{"type":"queued_command","prompt":"also this","origin":{"kind":"human"}}}
{"type":"user","origin":{"kind":"human"},"promptSource":"sdk","message":{"content":"scripted"}}
{"type":"user","message":{"content":[{"type":"tool_result","content":"a result"}]}}
{"type":"user","promptSource":"system","origin":{"kind":"peer","from":"uds:/run/user/1/cc-socks/1.sock","name":"/debrief","body":"a task"},"message":{"content":"<cross-session-message>a task</cross-session-message>"}}
{"type":"attachment","attachment":{"type":"queued_command","prompt":"a remote task","origin":{"kind":"peer","from":"bridge:session_1","body":""}}}
{"type":"attachment","attachment":{"type":"queued_command","prompt":"<cross-session-message>queued</cross-session-message>","origin":{"kind":"peer","from":"uds:/run/user/1/cc-socks/2.sock","body":"a queued task"}}}
{"type":"attachment","attachment":{"type":"queued_command","prompt":"a hand-back","origin":{"kind":"peer","from":"a0749a6efeb0218d7"}}}
JSONL
prompts_digest=$("$SCRIPTS/log/scripts/extract.sh" "$HOME/prompts.jsonl" 1 8)
expect "prompts" \
  "$(jq -r '[.messages[] | select(.who == "user") | .text] | join(", ")' <<<"$prompts_digest")" \
  "look, also this, scripted"
expect "relayed prompts" \
  "$(jq -r '[.messages[] | select(.who == "relayed") | .text] | join(", ")' <<<"$prompts_digest")" \
  "a task, a remote task, a queued task"

# Whose folder a path is in: memo's name trigger's rule (locate_session).
# shellcheck source=../plugins/logbook/skills/log/scripts/common.sh
owner_of() { (source "$SCRIPTS/log/scripts/common.sh" && owner_of "$1"); }
mkdir -p "$HOME/notes/storeonly/notebooks/.folio" "$HOME/ops"
expect "owner: a clone by role" "$(owner_of "$HOME/src/GitHub/byrole/repo/deep")" byrole
expect "owner: a clone beside" "$(owner_of "$HOME/GitHub/beside/new")" beside
expect "owner: under ~/src, a store anywhere, no clone" \
  "$(owner_of "$HOME/src/Codeberg/storeonly/new")" storeonly
expect "owner: beside, a store elsewhere is not enough" \
  "$(owner_of "$HOME/GitHub/storeonly/new")" ""
expect "owner: a clone in another host folder is not enough" \
  "$(owner_of "$HOME/Codeberg/beside/new")" ""
expect "owner: ~/ops, none" "$(owner_of "$HOME/ops")" ""
expect "owner: a scratch topic, none" "$(owner_of "$HOME/scratch/beside/x")" ""
# A sandbox: its ~/src a link to a folder outside its home.
sandbox=$HOME/sandbox
make_clone "$HOME/outside/GitHub/linked/repo"
mkdir -p "$sandbox"
ln -s "$HOME/outside" "$sandbox/src"
expect "owner: ~/src a link outside home" \
  "$(HOME=$sandbox owner_of "$sandbox/src/GitHub/linked/repo")" linked
rm -rf "$HOME/outside" "$HOME/sandbox" "$HOME/notes"

# /log's scope: inside an owner's folder, entries whose folder and commits are all
# that owner's; from home, every owner's.
mkdir -p "$HOME/logbook/log" "$HOME/scratch/topic"
cat >"$HOME/logbook/log/entries.jsonl" <<JSONL
{"session":"a","cwd":"$HOME/src/GitHub/byrole/repo","repos":["GitHub/byrole/repo"],"topic":"byrole work"}
{"session":"b","cwd":"$HOME/GitHub/beside/repo","repos":["GitHub/beside/repo"],"topic":"beside work"}
{"session":"c","cwd":"$HOME/ops","repos":["GitHub/byrole/repo","GitHub/beside/repo"],"topic":"work across"}
{"session":"d","cwd":"$HOME/src/GitHub/byrole/repo/deep","topic":"older work, no repos"}
{"session":"e","cwd":"$HOME/ops","repos":["GitHub/byrole/repo"],"topic":"ops work for byrole"}
JSONL
# The topics search.sh finds for "work", run in folder $1.
topics() { (cd "$1" && "$SCRIPTS/log/scripts/search.sh" work) | grep '^{' | jq -r .topic | paste -sd,; }
expect "log: an owner's folder, its sessions only, not ~/ops' for it" \
  "$(topics "$HOME/src/GitHub/byrole/repo")" "byrole work,older work, no repos"
expect "log: the other layout's owner" "$(topics "$HOME/GitHub/beside")" "beside work"
expect "log: home, every owner's" "$(topics "$HOME")" \
  "byrole work,beside work,work across,older work, no repos,ops work for byrole"
expect "log: a scratch topic, every owner's" "$(topics "$HOME/scratch/topic")" \
  "byrole work,beside work,work across,older work, no repos,ops work for byrole"
expect "log: the scope said" \
  "$(cd "$HOME/GitHub/beside/repo" && "$SCRIPTS/log/scripts/search.sh" work | head -n 1)" \
  "## Scope: beside's sessions only (from ~/ops, every owner's)"
declare -A clone_of=([byrole]=$HOME/src/GitHub/byrole/repo [beside]=$HOME/GitHub/beside/repo)
for owner in byrole beside; do
  folder=$HOME/.claude/projects/$owner
  mkdir -p "$folder"
  clone=${clone_of[$owner]}
  # Long, as a real one: its first folder is read without breaking the search.
  for line in $(seq 1 2000); do
    printf '{"type":"user","cwd":"%s","timestamp":"2026-12-17T10:00:00Z","message":{"content":"%s %s"}}\n' \
      "$clone" "$owner" "$line"
  done >"$folder/s.jsonl"
  printf '{"type":"user","cwd":"%s","timestamp":"2026-12-17T10:00:00Z","message":{"content":"%s work"}}\n' \
    "$clone" "$owner" >>"$folder/s.jsonl"
done
# The transcripts search.sh --transcripts names for "work", run in folder $1.
transcripts() { (cd "$1" && "$SCRIPTS/log/scripts/search.sh" --transcripts work) | grep -c ' user: ' || true; }
expect "log: an owner's folder, its transcripts only" "$(transcripts "$HOME/GitHub/beside")" 1
expect "log: home, every owner's transcripts" "$(transcripts "$HOME")" 2

# A home holding clones in one layout only still yields a digest.
rm -rf "$HOME/GitHub"
expect "commit repos, ~/src only" \
  "$("$SCRIPTS/log/scripts/extract.sh" "$transcript" 1 2 | jq -r '[.commits[].repo] | unique | join(" ")')" \
  "GitHub/byrole/repo"

((failures == 0)) || { echo "$failures failure(s)"; exit 1; }
echo "all passed"
