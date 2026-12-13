# Paths and helpers shared by memex's scripts (log and knowledge). Sourced, never
# run. The MEMEX_BACKUP_* settings configure the backup (unset: no backup); tests
# run in a temporary $HOME.
# shellcheck shell=bash disable=SC2034

# Hooks and detached runs start with a minimal PATH: claude, wkref, folio live here.
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$PATH"

TRANSCRIPTS_DIR="$HOME/.claude/projects"  # Claude Code's transcripts, one folder per project
MEMEX_DIR="$HOME/memex"                   # memex's stores: log/, knowledge/, retro/
LOG_DIR="$MEMEX_DIR/log"                  # the log: daily markdown + entries.jsonl
ENTRIES="$LOG_DIR/entries.jsonl"
KNOWLEDGE_DIR="$MEMEX_DIR/knowledge"      # the knowledge store
STATE_DIR="$HOME/.cache/memex/log"        # writer state, never read by people
SKIPPED_DIR="$STATE_DIR/skipped"            # per session: line reached by skipped parts
RUN_LOG="$STATE_DIR/run.log"                # output of detached writer and sweep runs
LAST_SWEEP_FILE="$STATE_DIR/last-sweep"     # touched when a sweep starts
LAST_BACKUP_FILE="$STATE_DIR/last-backup"   # mtime: start of the last successful backup
BACKUP_DIR="${MEMEX_BACKUP_DIR:-}"         # git clone receiving the encrypted archives
BACKUP_RECIPIENTS="${MEMEX_BACKUP_RECIPIENTS:-}"  # age recipients file (public keys)
WRITER_GUARD=MEMEX_LOG_WRITER              # set in the writer's own claude run

# Stores still in an older layout: writing now would start empty ones under
# ~/memex beside them, and the migration could no longer run.
if [[ -e $HOME/log/entries.jsonl || -d $HOME/knowledge/.git || -d $MEMEX_DIR/.git ]]; then
  echo "memex: stores in an older layout: run mneme's migrate/memex-dir.sh" \
    "(if ~/memex is a git repository, first migrate/memex.sh from git history)" >&2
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
