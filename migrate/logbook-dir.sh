#!/usr/bin/env bash
# One-off migration, memex renamed logbook: moves the log and the retro's reports
# from ~/memex to ~/logbook, and the writers' state from ~/.cache/memex to
# ~/.cache/logbook. memex's retired knowledge store stays in ~/memex, to be sorted
# into notes and then deleted. Run once per host, by the user, with every Claude
# session stopped (the log writer holds ~/memex/log/.lock, the backup its lock).
# Refuses to overwrite anything; safe to re-run after a partial move. Refuses too
# until mneme's main holds logbook: run before the release, the memex installed from
# main would write to ~/memex/log again; except in mneme's sandbox (its marker in
# HOME), where the copies can be migrated before the release.
# Delete once every host is migrated, with what exists only for it (each marked
# "removed with migrate/logbook-dir.sh"): the guard in logbook's common.sh and
# hook.sh, search.sh's reading of ~/memex/log, debrief's logbook layout check, the
# sandbox's memex paths and its memex@mneme setting.
set -euo pipefail

readonly OLD="$HOME/memex" NEW="$HOME/logbook"
readonly OLD_STATE="$HOME/.cache/memex" NEW_STATE="$HOME/.cache/logbook"
REPO=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly REPO
readonly RELEASED_FILE=plugins/logbook/.claude-plugin/plugin.json  # on main once released
readonly SANDBOX_MARKER="$HOME/.mneme-sandbox"  # sandbox.sh's

# Prints a message, its paths under HOME written from ~ (a path starts the message
# or follows a space).
say() {
  # shellcheck disable=SC2088 # a literal ~ for display
  local tilde='~/' message=$1
  message=${message/#"$HOME/"/$tilde}
  echo "migrate: ${message//" $HOME/"/" $tilde"}"
}

fail() { say "$1" >&2; exit 1; }

# Fails when a writer holds the lock file $1.
require_unlocked() {
  local lock=$1
  [[ -e $lock ]] || return 0
  exec 9<"$lock"
  flock -n 9 || fail "$lock is held: a writer is running; retry when it finishes"
  exec 9<&-
}

# The release first: main must hold logbook.
if [[ ! -e $SANDBOX_MARKER ]]; then
  git -C "$REPO" fetch -q origin main || fail "cannot fetch mneme's main to check the release"
  git -C "$REPO" cat-file -e "origin/main:$RELEASED_FILE" 2>/dev/null ||
    fail "mneme's main still has memex: merge the release first, then run this"
fi

# A linked ~/memex points to another volume: ~/logbook belongs there too.
[[ -L $OLD && ! -e $NEW ]] &&
  fail "$OLD links to $(readlink -f "$OLD"): create $NEW there and link it first, then rerun"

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
    say "$source → ${MOVES[$source]}"
    # A rename keeps the files' ctime, so the incremental backup would never pack
    # them under their new paths. chmod updates ctime only: the next backup does.
    [[ ${MOVES[$source]} == "$NEW"/* ]] && find "${MOVES[$source]}" -type f -exec chmod u+r {} +
  else
    say "$source already moved or absent"
  fi
done

cat <<'EOF'
migrate: done. Order on a host, once the release is on main: stop every Claude
session, run this script, then in the settings swap memex@mneme for logbook@mneme,
drop debrief@mneme (now part of memo@mneme), and swap MEMEX_BACKUP_DIR and
MEMEX_BACKUP_RECIPIENTS for LOGBOOK_BACKUP_DIR and LOGBOOK_BACKUP_RECIPIENTS; update
the plugins (claude plugin marketplace update mneme), and restart every Claude
process, Remote Control servers included: a server hands its old plugins to each
session it starts. Until then, logbook refuses to write (the log still in ~/memex)
or an old memex writes to ~/memex/log again.
~/memex now holds only memex's retired knowledge store, no longer backed up (the
backups keep it as it was): delete it once its entries are sorted into notes.
EOF
