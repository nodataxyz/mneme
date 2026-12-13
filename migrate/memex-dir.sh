#!/usr/bin/env bash
# One-off migration: moves memex's stores under one folder, ~/log to ~/memex/log
# and ~/knowledge to ~/memex/knowledge (retro's reports go to ~/memex/retro).
# Run once per host, by the user, with every Claude session stopped (the log writer
# holds ~/log/.lock, the knowledge writers ~/knowledge/.lock, the backup its lock).
# Refuses to overwrite anything; safe to re-run after a partial move.
set -euo pipefail

readonly BASE="$HOME/memex"
readonly STATE="$HOME/.cache/memex/log"

fail() { echo "migrate: $1" >&2; exit 1; }

# Moves $1 to $2 unless $1 is already gone; refuses when both exist.
move_once() {
  local source=$1 target=$2
  if [[ ! -e $source ]]; then
    echo "migrate: $source already moved or absent"
    return 1
  fi
  [[ -e $target ]] && fail "both $source and $target exist; merge them by hand"
  mv "$source" "$target"
  echo "migrate: $source → $target"
}

# Fails when a writer holds the lock file $1.
require_unlocked() {
  local lock=$1
  [[ -e $lock ]] || return 0
  exec 9<"$lock"
  flock -n 9 || fail "$lock is held: a writer is running; retry when it finishes"
  exec 9<&-
}

# ~/memex as the knowledge store itself is the recall layout: migrate/memex.sh
# (removed, in git history before b9dacd7) first.
[[ -d $BASE/.git ]] && fail "$BASE is a knowledge store: run migrate/memex.sh from git history first"
for store in log knowledge; do
  require_unlocked "$HOME/$store/.lock"
  require_unlocked "$BASE/$store/.lock"
  # Checked for both stores before moving either, so a refusal moves nothing.
  [[ -e $HOME/$store && -e $BASE/$store ]] &&
    fail "both $HOME/$store and $BASE/$store exist; merge them by hand"
done
require_unlocked "$STATE/backup.lock"

mkdir -p "$BASE"
move_once "$HOME/log" "$BASE/log" || true
move_once "$HOME/knowledge" "$BASE/knowledge" || true

# A rename keeps the files' ctime, so the incremental backup would never pack them
# under their new paths. chmod updates ctime only: the next backup packs them
# (again, on a re-run: 4 MB, not worth tracking).
for store in "$BASE/log" "$BASE/knowledge"; do
  [[ -d $store ]] && find "$store" -type f -exec chmod u+r {} +
done
echo "migrate: the next backup packs the moved stores under their new paths"

# The store's rules name its path; refresh them, committed, since the next
# writer stashes any uncommitted change as an interrupted run.
STORE_RULES="$(dirname "$0")/../plugins/memex/skills/knowledge/store/CLAUDE.md"
readonly STORE_RULES KNOWLEDGE="$BASE/knowledge"
if [[ -d $KNOWLEDGE/.git ]]; then
  cp "$STORE_RULES" "$KNOWLEDGE/CLAUDE.md"
  git -C "$KNOWLEDGE" add CLAUDE.md
  if ! git -C "$KNOWLEDGE" diff --cached --quiet -- CLAUDE.md; then
    git -C "$KNOWLEDGE" commit -q -m "Move the store to ~/memex/knowledge"
    echo "migrate: $KNOWLEDGE/CLAUDE.md refreshed"
  fi
fi

cat <<'EOF'
migrate: done. Order on a host: stop every Claude session, run this script,
update the plugin (claude plugin marketplace update mneme), start the sessions.
Until both are done, memex refuses to write (old layout) or an old copy of the
plugin writes to ~/log again. Then update anything outside mneme that names
~/log or ~/knowledge (permission rules, notes, docs).
EOF
