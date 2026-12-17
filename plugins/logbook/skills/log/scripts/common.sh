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
OLD_LOG_DIR="$HOME/memex/log"             # the log before memex became logbook

# Succeeds while the log is still in memex's folder: logbook then writes nothing, or
# a second log would start beside it and the migration could no longer run; reading
# goes on. Removed with migrate/logbook-dir.sh.
is_old_layout() { [[ -e $OLD_LOG_DIR ]]; }

# Exits, saying why, while the log is still in memex's folder (is_old_layout).
refuse_old_layout() {
  is_old_layout || return 0
  echo "logbook: the log is still in ~/memex/log: see ARCHITECTURE.md, Migration" >&2
  exit 1
}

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

# The first folders under home whose content is no owner's: hidden ones, scratch
# topics, test runs.
NO_OWNER_HOSTS='^([.].*|scratch|tmp)$'

# Prints a path's folders under home, "src/" kept: as given first, then resolved (a
# sandbox's ~/src links outside its HOME); nothing outside home.
under_home() {
  local path home
  if [[ $1 == "$HOME"/* ]]; then
    echo "${1#"$HOME"/}"
    return
  fi
  path=$(realpath -m "$1") home=$(realpath -m "$HOME")
  [[ $path == "$home"/* ]] && echo "${path#"$home"/}"
  return 0
}

# Prints "<host> <owner> <is code>" for a path in ~/[src/]<host>/<owner>/…, whether
# the owner exists or not; nothing for ~/ops, home, scratch topics, test runs.
home_owner() {
  local rest host owner is_code=false
  [[ -n $1 ]] || return 0
  rest=$(under_home "$1")
  if [[ $rest == src/* ]]; then
    is_code=true
    rest=${rest#src/}
  fi
  IFS=/ read -r host owner _ <<<"$rest"
  [[ -n $owner && ! $host =~ $NO_OWNER_HOSTS ]] && echo "$host $owner $is_code"
  return 0
}

# Prints the owner a path's folders name (home_owner), whether it exists or not.
key_owner() {
  local found
  found=$(home_owner "$1")
  [[ -z $found ]] || cut -d' ' -f2 <<<"$found"
}

# Prints the owner whose folder a path is in, memo's name trigger's rule
# (locate_session): ~/[src/]<host>/<owner>/… where the owner has a notebook store
# (under ~/src any of its stores, else one in that host folder) or a clone in that
# host folder; nothing elsewhere (~/ops, home, scratch topics, test runs).
owner_of() {
  local host owner is_code root
  read -r host owner is_code <<<"$(home_owner "$1")"
  [[ -n $owner ]] || return 0
  if [[ $is_code == true ]] && compgen -G "$HOME/*/$owner/notebooks/.folio" >/dev/null ||
    [[ -e $HOME/$host/$owner/notebooks/.folio ]]; then
    echo "$owner"
    return
  fi
  for root in "${CLONE_ROOTS[@]}"; do
    if compgen -G "$root/$host/$owner/*/.git" >/dev/null; then
      echo "$owner"
      return
    fi
  done
}

# Runs a command detached from the caller (a hook, a user command), output to the run log.
detach() {
  mkdir -p "$STATE_DIR"
  setsid nohup "$@" >>"$RUN_LOG" 2>&1 </dev/null &
}
