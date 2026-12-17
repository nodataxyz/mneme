# Paths and helpers shared by logbook's scripts. Sourced, never run. The
# LOGBOOK_BACKUP_* settings configure the backup (unset: no backup); tests run in a
# temporary $HOME.
# shellcheck shell=bash disable=SC2034

# Hooks and detached runs start with a minimal PATH: claude lives here.
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$PATH"

TRANSCRIPTS_DIR="$HOME/.claude/projects"  # Claude Code's transcripts, one folder per project
LOGBOOK_DIR="$HOME/logbook"               # logbook's stores: log/, retro/
LOG_DIR="$LOGBOOK_DIR/log"                # the log: daily markdown + entries.jsonl
ENTRIES="$LOG_DIR/entries.jsonl"
STATE_DIR="$HOME/.cache/logbook/log"      # writer state, never read by people
SKIPPED_DIR="$STATE_DIR/skipped"          # per session: line reached by skipped parts
RUN_LOG="$STATE_DIR/run.log"              # output of detached writer and sweep runs
LAST_SWEEP_FILE="$STATE_DIR/last-sweep"   # touched when a sweep starts
LAST_BACKUP_FILE="$STATE_DIR/last-backup" # mtime: start of the last successful backup
BACKUP_DIR="${LOGBOOK_BACKUP_DIR:-}"      # git clone receiving the encrypted archives
BACKUP_RECIPIENTS="${LOGBOOK_BACKUP_RECIPIENTS:-}"  # age recipients file (public keys)
WRITER_GUARD=LOGBOOK_WRITER               # set in the writer's own claude run
OLD_ENTRIES="$HOME/memex/log/entries.jsonl"  # the log before memex became logbook

# The log still in memex's folder: writing now would start a second one beside it,
# and the migration could no longer run. Removed with migrate/logbook-dir.sh.
if [[ -e $OLD_ENTRIES ]]; then
  echo "logbook: the log is still in ~/memex/log: see ARCHITECTURE.md, Migration" >&2
  exit 1
fi

# Where clones live, deepest first: ~/src/<Host>/<owner>/<repo> (code and notes
# apart), or ~/<Host>/<owner>/<repo>.
CLONE_ROOTS=("$HOME/src" "$HOME")

# Prints the first three folders of a path under its clone root, so a clone reads
# <Host>/<owner>/<repo> in both layouts. Prints nothing for ~ itself or outside it.
home_key() {
  local root first second third
  for root in "${CLONE_ROOTS[@]}"; do
    if [[ $1 == "$root"/?* ]]; then
      IFS=/ read -r first second third _ <<<"${1#"$root"/}"
      echo "$first${second:+/$second}${third:+/$third}"
      return
    fi
  done
}

# Runs a command detached from the caller (a hook, a user command), output to the run log.
detach() {
  mkdir -p "$STATE_DIR"
  setsid nohup "$@" >>"$RUN_LOG" 2>&1 </dev/null &
}
