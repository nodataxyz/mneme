#!/usr/bin/env bash
# mneme's sandbox: Claude with this working tree's plugins, on copies of the data.
#
#   sandbox.sh build   Rebuild the sandbox HOME from today's data; print its path.
#   sandbox.sh start   Rebuild, then start Claude there with Remote Control, in a
#                      detached tmux session; print its pane.
#   sandbox.sh stop    Stop the sandbox's tmux session and wait for its processes
#                      (Claude, its hooks) to exit; the data stays until the next start.
#
# The sandbox HOME (~/tmp/mneme-sandbox/home) links every entry of the real HOME, except
# the data mneme's plugins write (copied_paths): copies whose git remotes still fetch but
# refuse pushes, so nothing syncs back. A folder's local notes/ notebook (unsynced) is
# not copied: it stays real, inside its linked folder. Only the data is isolated: ~/src,
# ~/.claude and the rest of ~/.config are the real ones, so the sandbox's transcripts
# land in the real ~/.claude/projects, where the real logbook sweep logs them like any
# other session. mneme's state (~/.cache/mneme: the name trigger's records, the
# overview's last look) and its focus list (~/.config/mneme) are copies.
# Claude loads plugins/ from the working tree with settings.json: the installed mneme
# plugins off, logbook's backup unset (its sweep would push the sandbox's log).
set -euo pipefail
shopt -s dotglob nullglob

SKILL_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
REPO_DIR=$(git -C "$SKILL_DIR" rev-parse --show-toplevel)
readonly SKILL_DIR REPO_DIR
readonly SANDBOX_HOME="$HOME/tmp/mneme-sandbox/home"
# Marks a sandbox HOME: the only folder build deletes, and where the script refuses to
# run. It holds the plugins folder its Claude loads, which may be another checkout's.
readonly SANDBOX_MARKER=.mneme-sandbox
# Paths under HOME always copied, not linked: the data mneme's plugins write, besides
# the notebook stores (copied_paths). A nested one's parent becomes a folder linking
# its other entries.
readonly DATA_PATHS=(notes logbook .cache/logbook .cache/mneme .config/mneme)
# A notebook store beside the clones, in folio's layout by host: <host>/<owner>/notebooks.
readonly STORE_MARKERS_GLOB='*/*/notebooks/.folio'
# Touched in the copy: logbook's daily sweep then waits a day, instead of re-logging
# the real transcripts into the copy, and paying for it, at the first start.
readonly LAST_SWEEP_PATH=.cache/logbook/log/last-sweep
# Left out of the sandbox HOME: ~/tmp holds the sandbox itself.
readonly LEFT_OUT_PATH=tmp
# Push URL given to every remote of the copies: no git helper reads it, so a push fails.
readonly NO_PUSH_URL=no-push://mneme-sandbox
readonly SESSION_NAME=mneme-sandbox
# Seconds to wait for Remote Control.
readonly SCREEN_TIMEOUT_SECONDS=30
# Seconds between two checks of a wait (the pane's text, its processes).
readonly POLL_SECONDS=0.5
# Screen text Claude Code shows once Remote Control runs.
readonly REMOTE_CONTROL_ACTIVE_TEXT='remote-control is active'
# Seconds stop waits for the sandbox's processes to exit: logbook's writer runs a
# claude -p summary.
readonly EXIT_TIMEOUT_SECONDS=120

# Prints a message, its paths under HOME written from ~ (a path starts the message
# or follows a space).
shorten() {
  # shellcheck disable=SC2088 # a literal ~ for display
  local tilde='~/' message=$1
  message=${message/#"$HOME/"/$tilde}
  echo "${message//" $HOME/"/" $tilde"}"
}

die() {
  echo "sandbox: $(shorten "$*")" >&2
  exit 1
}

# Print the paths under HOME to copy: DATA_PATHS, then each store outside ~/notes.
copied_paths() {
  local marker path
  printf '%s\n' "${DATA_PATHS[@]}"
  for marker in "$HOME"/$STORE_MARKERS_GLOB; do
    path=${marker#"$HOME/"}
    path=${path%/.folio}
    [[ $path == notes/* ]] || echo "$path"
  done
}

# Succeeds when <path> is a copied path; with --parent, when it holds one.
is_copied() {
  local copied
  for copied in "${COPIED_PATHS[@]}"; do
    if [[ $1 == --parent ]]; then
      [[ $copied == "$2"/* ]] && return 0
    else
      [[ $copied == "$1" ]] && return 0
    fi
  done
  return 1
}

# Make every git remote of the repositories under <folder> refuse pushes: each push URL
# replaced by NO_PUSH_URL. A .git file (a worktree) shares the real repository's config.
block_git_pushes() {
  local git_dir repository remote
  while IFS= read -r -d '' git_dir; do
    [[ -d $git_dir ]] || die "${git_dir#"$SANDBOX_HOME/"} links to a repository outside the copy; not isolated"
    repository=${git_dir%/.git}
    for remote in $(git -C "$repository" remote); do
      git -C "$repository" config --unset-all "remote.$remote.pushurl" || true
      git -C "$repository" remote set-url --push "$remote" "$NO_PUSH_URL"
    done
  done < <(find "$1" -name .git -prune -print0)
}

# Mirror the real HOME's folder <path> ("" for HOME itself) into the sandbox HOME:
# copy the copied paths, descend into their parents, link everything else.
mirror() {
  local folder=$1 entry path
  for entry in "$HOME${folder:+/$folder}"/*; do
    path=${folder:+$folder/}${entry##*/}
    if [[ $path == "$LEFT_OUT_PATH" ]]; then
      continue
    elif is_copied "$path"; then
      cp -a -H -- "$entry" "$SANDBOX_HOME/$path"  # -H: a linked folder copied, not its link
      block_git_pushes "$SANDBOX_HOME/$path"
    elif is_copied --parent "$path"; then
      [[ -d $entry && ! -L $entry ]] || die "$HOME/$path is a link: its copied data would stay real"
      mkdir "$SANDBOX_HOME/$path"
      mirror "$path"
    else
      ln -s -- "$entry" "$SANDBOX_HOME/$path"
    fi
  done
}

# Succeeds when the sandbox's tmux session runs.
has_session() {
  tmux has-session -t "=$SESSION_NAME" 2>/dev/null
}

# Prints the PIDs of the sandbox's processes, one per line: started with its HOME, their
# command line naming the plugins folder it loads (Claude, by --plugin-dir; its hooks;
# logbook's writer they detach). Not a daemon a session may leave (an ssh master,
# gpg-agent), nor a command Claude left running in the background.
sandbox_processes() {
  local pid plugins
  plugins=$(cat "$SANDBOX_HOME/$SANDBOX_MARKER" 2>/dev/null) || true
  # Built before the marker held it, or the marker rewritten in the sandbox: this
  # checkout's, as one substring must never match every process.
  [[ $plugins == /*/plugins && $plugins != *$'\n'* ]] || plugins=$REPO_DIR/plugins
  # Other users' files are unreadable: grep fails on them, matches or not.
  { grep -lzxF "HOME=$SANDBOX_HOME" /proc/[0-9]*/environ 2>/dev/null || true; } |
    cut -d/ -f3 | while read -r pid; do
      if grep -qzF -- "$plugins" "/proc/$pid/cmdline" 2>/dev/null; then
        echo "$pid"
      fi
    done
}

# Rebuild the sandbox HOME from the real one; print its path.
command_build() {
  [[ ! -e $HOME/$SANDBOX_MARKER ]] || die "already in the sandbox (HOME=$HOME); run it from the real HOME"
  if has_session; then
    die "the sandbox runs (tmux attach -t $SESSION_NAME); stop it first (sandbox.sh stop): a rebuild replaces its data"
  fi
  local running
  running=$(sandbox_processes)
  [[ -z $running ]] || die "processes still run in the sandbox (ps -p ${running//$'\n'/,}): a rebuild would replace their data; sandbox.sh stop waits for them"
  if [[ -e $SANDBOX_HOME || -L $SANDBOX_HOME ]]; then
    [[ -d $SANDBOX_HOME && ! -L $SANDBOX_HOME && -e $SANDBOX_HOME/$SANDBOX_MARKER ]] ||
      die "$SANDBOX_HOME is not a sandbox (no $SANDBOX_MARKER): move it away yourself"
    rm -rf -- "$SANDBOX_HOME"  # rm does not follow the links into the real HOME
  fi
  mkdir -p "$SANDBOX_HOME"
  echo "$REPO_DIR/plugins" >"$SANDBOX_HOME/$SANDBOX_MARKER"
  mapfile -t COPIED_PATHS < <(copied_paths)
  mirror ""
  if [[ -d $SANDBOX_HOME/${LAST_SWEEP_PATH%/*} ]]; then
    touch "$SANDBOX_HOME/$LAST_SWEEP_PATH"
  fi
  echo "$SANDBOX_HOME"
}

# Type the given keys into the sandbox's pane.
send_keys() {
  tmux send-keys -t "=$SESSION_NAME:" "$@"
}

# Print the sandbox pane's screen.
pane_text() {
  tmux capture-pane -p -t "=$SESSION_NAME:"
}

# Succeeds once the pane shows Remote Control active; fails after SCREEN_TIMEOUT_SECONDS.
wait_for_remote_control() {
  local deadline=$((SECONDS + SCREEN_TIMEOUT_SECONDS))
  while ((SECONDS < deadline)); do
    [[ $(pane_text) == *"$REMOTE_CONTROL_ACTIVE_TEXT"* ]] && return 0
    sleep "$POLL_SECONDS"
  done
  return 1
}

# Create the detached tmux session, with the sandbox HOME, in a new tmux server in its
# own systemd scope: started from the Remote Control service, a server would otherwise
# join its unit and die with it on a restart (as relay's spawn.sh does).
new_tmux_session() {
  local session=(new-session -d -s "$SESSION_NAME" -c "$SANDBOX_HOME" -e "HOME=$SANDBOX_HOME")
  if ! tmux display-message -p '#{pid}' &>/dev/null && systemctl --user show-environment &>/dev/null; then
    systemd-run --user --scope --quiet --collect --description="tmux server (mneme sandbox)" \
      -- tmux "${session[@]}" && return
    echo "sandbox: could not start tmux in a systemd scope (above): it runs in the caller's unit." >&2
  fi
  tmux "${session[@]}"
}

# Rebuild, then start Claude in the sandbox; print its pane.
command_start() {
  command_build >/dev/null
  local copied listed=() prompt claude_command
  for copied in "${COPIED_PATHS[@]}"; do
    # shellcheck disable=SC2088 # a literal ~ for the prompt's text
    listed+=("~/$copied")
  done
  prompt="This is mneme's sandbox. HOME is $SANDBOX_HOME: ${listed[*]} are copies whose \
git remotes refuse pushes, rebuilt at each start, so write to them freely. Every other \
entry of HOME links to the real one (~/src, ~/.claude, ~/.config): change nothing there. \
mneme's plugins load from $REPO_DIR/plugins; logbook's backup is off."
  claude_command=$(printf 'claude --remote-control %q --plugin-dir %q --settings %q --append-system-prompt %q' \
    "$SESSION_NAME" "$REPO_DIR/plugins" "$SKILL_DIR/settings.json" "$prompt")
  # An interactive shell first, so the bashrc (mise, direnv) loads, with the sandbox HOME.
  new_tmux_session
  send_keys -l "$claude_command"
  send_keys Enter
  if wait_for_remote_control; then
    shorten "Sandbox started in $SANDBOX_HOME, plugins from $REPO_DIR/plugins. Pane:"
  else
    shorten "Sandbox created in $SANDBOX_HOME, but Remote Control did not show as active within ${SCREEN_TIMEOUT_SECONDS}s (a trust prompt: attach and answer it once). Pane:"
  fi
  echo "----"
  pane_text | { grep -v '^[[:space:]]*$' || true; } | tail -n 25
  echo "----"
  echo "Attach: tmux attach -t $SESSION_NAME"
}

# Stop the sandbox's tmux session, then wait for its processes to exit.
command_stop() {
  if has_session; then
    tmux kill-session -t "=$SESSION_NAME"
  elif [[ -z $(sandbox_processes) ]]; then
    die "the sandbox does not run"
  fi
  # Claude ends its session after the kill, and its hooks may write on (logbook's
  # writer, detached): a start before they exit would rebuild the data under them.
  local running deadline=$((SECONDS + EXIT_TIMEOUT_SECONDS))
  while running=$(sandbox_processes) && [[ -n $running ]]; do
    ((SECONDS < deadline)) || die "processes still run in the sandbox ${EXIT_TIMEOUT_SECONDS}s after the stop (ps -p ${running//$'\n'/,})"
    sleep "$POLL_SECONDS"
  done
  shorten "Sandbox stopped; its data stays in $SANDBOX_HOME until the next start."
}

usage="usage: sandbox.sh build|start|stop"
[[ $# -eq 1 ]] || die "$usage"
case $1 in
  build) command_build ;;
  start) command_start ;;
  stop) command_stop ;;
  *) die "$usage" ;;
esac
