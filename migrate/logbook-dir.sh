#!/usr/bin/env bash
# One-off migration, memex renamed logbook: moves the log and the retro's reports
# from ~/memex to ~/logbook, and the writers' state from ~/.cache/memex to
# ~/.cache/logbook. memex's retired knowledge store stays in ~/memex, to be sorted
# into notes and then deleted. Run once per host, by the user, with every Claude
# session stopped (the log writer holds ~/memex/log/.lock, the backup its lock).
# Refuses to overwrite anything; safe to re-run after a partial move. Refuses too
# until mneme's main holds logbook: run before the release, the memex installed from
# main would write to ~/memex/log again.
# Delete once every host is migrated, with what exists only for it (each marked
# "removed with migrate/logbook-dir.sh"): the guard in logbook's common.sh, debrief's
# logbook layout check, the sandbox's memex paths and its memex@mneme setting.
set -euo pipefail

readonly OLD="$HOME/memex" NEW="$HOME/logbook"
readonly OLD_STATE="$HOME/.cache/memex" NEW_STATE="$HOME/.cache/logbook"
REPO=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly REPO
readonly RELEASED_FILE=plugins/logbook/.claude-plugin/plugin.json  # on main once released

fail() { echo "migrate: $1" >&2; exit 1; }

# Fails when a writer holds the lock file $1.
require_unlocked() {
  local lock=$1
  [[ -e $lock ]] || return 0
  exec 9<"$lock"
  flock -n 9 || fail "$lock is held: a writer is running; retry when it finishes"
  exec 9<&-
}

# The release first: main must hold logbook.
git -C "$REPO" fetch -q origin main || fail "cannot fetch mneme's main to check the release"
git -C "$REPO" cat-file -e "origin/main:$RELEASED_FILE" 2>/dev/null ||
  fail "mneme's main still has memex: merge the release first, then run this"

require_unlocked "$OLD/log/.lock"
require_unlocked "$OLD_STATE/log/backup.lock"

# Each source and its target; all checked before any moves, so a refusal moves nothing.
declare -rA MOVES=([$OLD/log]=$NEW/log [$OLD/retro]=$NEW/retro [$OLD_STATE]=$NEW_STATE)
for source in "${!MOVES[@]}"; do
  [[ -e $source && -e ${MOVES[$source]} ]] &&
    fail "both $source and ${MOVES[$source]} exist: merge them by hand, then rerun (a log an old memex wrote after an earlier run can go to ~/tmp: the log rebuilds it from the transcripts)"
done

mkdir -p "$NEW" "${NEW_STATE%/*}"
for source in "${!MOVES[@]}"; do
  if [[ -e $source ]]; then
    mv "$source" "${MOVES[$source]}"
    echo "migrate: $source → ${MOVES[$source]}"
  else
    echo "migrate: $source already moved or absent"
  fi
done

# A rename keeps the files' ctime, so the incremental backup would never pack them
# under their new paths. chmod updates ctime only: the next backup packs them.
find "$NEW" -type f -exec chmod u+r {} +
echo "migrate: the next backup packs the moved stores under their new paths"

cat <<'EOF'
migrate: done. Order on a host, once the release is on main: stop every Claude
session, run this script, then in the settings swap memex@mneme for logbook@mneme
and MEMEX_BACKUP_DIR, MEMEX_BACKUP_RECIPIENTS for LOGBOOK_BACKUP_DIR,
LOGBOOK_BACKUP_RECIPIENTS, update the plugins (claude plugin marketplace update
mneme), and restart every Claude process, Remote Control servers included: a server
hands its old plugins to each session it starts. Until then, logbook refuses to
write (the log still in ~/memex) or an old memex writes to ~/memex/log again.
~/memex now holds only memex's retired knowledge store: delete it once its entries
are sorted into notes (the backups keep it).
EOF
