#!/usr/bin/env bash
# Checks sandbox.sh build in a temporary $HOME: the data copied with git pushes blocked,
# the rest linked, the real data untouched, a rebuild fresh, and its refusals; and its
# stop: waiting for the sandbox's plugin processes, refusing when nothing runs.
# Usage: tests/sandbox.sh     Prints each check; exit 1 on a failure.
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly SANDBOX_SCRIPT="$REPO_DIR/.claude/skills/mneme-sandbox/scripts/sandbox.sh"
readonly SETTINGS_FILE="$REPO_DIR/.claude/skills/mneme-sandbox/settings.json"

# Run as a git hook (pre-commit), git exports the outer repository's GIT_DIR.
# shellcheck disable=SC2046 # one variable name per word
unset $(git rev-parse --local-env-vars)

HOME=$(mktemp -d)
export HOME
# The background processes it starts (none yet) end with it, even on an early exit.
background=()
trap 'kill "${background[@]}" 2>/dev/null || true; rm -rf -- "$HOME"' EXIT
# A private tmux server: a running sandbox must not make build refuse here.
export TMUX_TMPDIR=$HOME
unset TMUX
export GIT_CONFIG_GLOBAL="$HOME/.gitconfig" GIT_CONFIG_NOSYSTEM=1
git config --global user.name test
git config --global user.email test@example.invalid
readonly SANDBOX_HOME=$HOME/tmp/mneme-sandbox/home

store=$HOME/notes/owner/notebooks
mkdir -p "$store/project" "$HOME/data/logbook/log" "$HOME/.cache/logbook/log" "$HOME/.cache/other" "$HOME/src"
ln -s "$HOME/data/logbook" "$HOME/logbook"  # a linked data folder
printf -- '- [ ] A task.\n' >"$store/project/TODO.md"
git -C "$store" init -q
git -C "$store" add -A
git -C "$store" commit -qm store
git init -q --bare "$HOME/origin.git"
git -C "$store" remote add origin "$HOME/origin.git"
touch "$HOME/logbook/log/entries.jsonl" "$HOME/.bashrc"
# A store in folio's layout by host, beside a clone, its remote pushing to two URLs.
host_store=$HOME/GitHub/other/notebooks
mkdir -p "$host_store" "$HOME/GitHub/other/repo"
touch "$host_store/.folio"
git -C "$host_store" init -q
git -C "$host_store" remote add origin "$HOME/origin.git"
git -C "$host_store" config --add remote.origin.pushurl "$HOME/first.git"
git -C "$host_store" config --add remote.origin.pushurl "$HOME/second.git"
touch -d '2 days ago' "$HOME/.cache/logbook/log/last-backup" "$HOME/.cache/logbook/log/last-sweep"

failures=0
check() {  # check <description> <command...>: passes when the command succeeds
  local description=$1
  shift
  if "$@"; then
    echo "ok   $description"
  else
    echo "FAIL $description"
    failures=$((failures + 1))
  fi
}

output=$("$SANDBOX_SCRIPT" build)
check "build prints the sandbox HOME" test "$output" = "$SANDBOX_HOME"
check "notes copied, not linked" test -d "$SANDBOX_HOME/notes" -a ! -L "$SANDBOX_HOME/notes"
check "logbook copied" test -f "$SANDBOX_HOME/logbook/log/entries.jsonl" -a ! -L "$SANDBOX_HOME/logbook"
check "the log writer's state copied" test -f "$SANDBOX_HOME/.cache/logbook/log/last-backup" -a ! -L "$SANDBOX_HOME/.cache/logbook"
check "the rest of the cache linked" test -L "$SANDBOX_HOME/.cache/other"
check "dotfiles linked" test "$(readlink "$SANDBOX_HOME/.bashrc")" = "$HOME/.bashrc"
check "src linked" test -L "$SANDBOX_HOME/src"
check "tmp left out" test ! -e "$SANDBOX_HOME/tmp"
copy=$SANDBOX_HOME/notes/owner/notebooks
check "the copy keeps its remote to fetch" test "$(git -C "$copy" remote get-url origin)" = "$HOME/origin.git"
check "the copy's remote refuses pushes" \
  test "$(git -C "$copy" remote get-url --push origin)" = no-push://mneme-sandbox
check "the real store pushes as before" \
  test "$(git -C "$store" remote get-url --push origin)" = "$HOME/origin.git"
status=0
git -C "$copy" push -q origin HEAD 2>/dev/null || status=$?
check "a push from the copy fails" test "$status" -ne 0 -a -z "$(git -C "$HOME/origin.git" rev-parse --all)"
check "logbook's sweep waits a day in the copy" \
  test "$SANDBOX_HOME/.cache/logbook/log/last-sweep" -nt "$HOME/.cache/logbook/log/last-backup"
check "the sandbox's settings are valid JSON" python3 -m json.tool "$SETTINGS_FILE" /dev/null

printf -- '- [ ] A sandbox task.\n' >>"$copy/project/TODO.md"
check "a write in the sandbox leaves the real file alone" \
  test "$(cat "$store/project/TODO.md")" = "- [ ] A task."
printf -- '- [ ] A newer task.\n' >>"$store/project/TODO.md"
check "the marker names the plugins folder the sandbox loads" \
  test "$(cat "$SANDBOX_HOME/.mneme-sandbox")" = "$REPO_DIR/plugins"
# A process of the sandbox's plugins (logbook's writer), and a daemon it left.
# Both outlive every check below (stop's wait included); each is killed when done.
HOME=$SANDBOX_HOME bash -c 'exec -a "$1" sleep 300' _ "$REPO_DIR/plugins/logbook/writer" &
writer=$!
HOME=$SANDBOX_HOME "$(command -v sleep)" 300 &  # a path in its command line
daemon=$!
background=("$writer" "$daemon")
sleep 0.2  # exec done
refusal=$("$SANDBOX_SCRIPT" build 2>&1) || true
check "refuses while a process of its plugins runs" grep -q "processes still run in the sandbox (ps -p $writer)" <<<"$refusal"
(sleep 1 && kill "$writer") &  # its writer ends a second after the stop
check "stop, without its tmux session, waits for its plugins' processes" "$SANDBOX_SCRIPT" stop
check "the stop returned once they ended" test ! -e "/proc/$writer"
wait "$writer" 2>/dev/null || true
status=0
refusal=$("$SANDBOX_SCRIPT" stop 2>&1) || status=$?
check "stop fails when nothing of it runs (a daemon it left aside)" test "$status" -ne 0
check "and says the sandbox does not run" grep -q 'does not run' <<<"$refusal"
echo / >"$SANDBOX_HOME/.mneme-sandbox"  # rewritten in the sandbox
check "a daemon it left does not hold it, even with a rewritten marker" "$SANDBOX_SCRIPT" build
kill "$daemon"
wait "$daemon" 2>/dev/null || true
"$SANDBOX_SCRIPT" build >/dev/null
check "a rebuild copies today's data, dropping the sandbox's writes" \
  test "$(cat "$copy/project/TODO.md")" = "$(cat "$store/project/TODO.md")"
host_copy=$SANDBOX_HOME/GitHub/other/notebooks
check "a store by host copied" test -d "$host_copy" -a ! -L "$host_copy" -a ! -L "$SANDBOX_HOME/GitHub"
check "the clone beside it linked" test -L "$SANDBOX_HOME/GitHub/other/repo"
check "every push URL of the copy replaced" \
  test "$(git -C "$host_copy" config --get-all remote.origin.pushurl)" = no-push://mneme-sandbox
check "a linked data folder copied, not linked" test -d "$SANDBOX_HOME/logbook" -a ! -L "$SANDBOX_HOME/logbook"
check "a rebuild leaves the real HOME's entries" test -f "$HOME/.bashrc" -a -d "$HOME/src"

status=0
HOME=$SANDBOX_HOME "$SANDBOX_SCRIPT" build >/dev/null 2>&1 || status=$?
check "refuses to run inside the sandbox" test "$status" -ne 0

# Refuses when a copy would share real data: a linked parent, a worktree's .git file.
mv "$HOME/.cache" "$HOME/data/cache"
ln -s "$HOME/data/cache" "$HOME/.cache"
status=0
"$SANDBOX_SCRIPT" build >/dev/null 2>&1 || status=$?
check "refuses a linked parent of copied data" test "$status" -ne 0
rm "$HOME/.cache"
mv "$HOME/data/cache" "$HOME/.cache"
mkdir "$store/worktree"
echo "gitdir: $store/.git/worktrees/x" >"$store/worktree/.git"
status=0
"$SANDBOX_SCRIPT" build >/dev/null 2>&1 || status=$?
check "refuses a repository whose .git is a file" test "$status" -ne 0
rm -r "$store/worktree"

rm -rf -- "$SANDBOX_HOME"
mkdir -p "$SANDBOX_HOME"
touch "$SANDBOX_HOME/kept"
status=0
"$SANDBOX_SCRIPT" build >/dev/null 2>&1 || status=$?
check "refuses to replace a folder it did not build" test "$status" -ne 0 -a -f "$SANDBOX_HOME/kept"

((failures == 0)) || { echo "$failures check(s) failed"; exit 1; }
echo "all checks passed"
