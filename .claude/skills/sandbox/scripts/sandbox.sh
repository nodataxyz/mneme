#!/usr/bin/env bash
# mneme's sandbox: Claude with this working tree's plugins, on copies of the data.
#
#   sandbox.sh build   Rebuild the sandbox HOME from today's data; print its path.
#   sandbox.sh start   Rebuild, then start Claude there with Remote Control, in a
#                      detached tmux session; print its pane.
#   sandbox.sh stop    Stop the sandbox's tmux session (its data stays until the next start).
#
# The sandbox HOME (~/tmp/mneme-sandbox/home) links every entry of the real HOME,
# except the data mneme's plugins write: ~/notes, ~/memex and ~/.cache/memex (the log
# writer's state) are copies whose git remotes cannot be pushed to, so nothing syncs
# back (fetching still works, and folio check still sees a remote). Only the data is isolated: ~/src, ~/.claude and ~/.config are the real
# ones. Claude loads plugins/ from the working tree, the installed mneme plugins
# turned off, and memex's backup unset (it would push the sandbox's log).
set -euo pipefail

REPO_DIR=$(git -C "$(dirname "$(readlink -f "$0")")" rev-parse --show-toplevel)
readonly REPO_DIR
readonly SANDBOX_DIR="$HOME/tmp/mneme-sandbox"
readonly SANDBOX_HOME="$SANDBOX_DIR/home"
readonly SETTINGS_FILE="$SANDBOX_DIR/settings.json"
# Marks a sandbox HOME: the only folder build deletes, and where the script refuses to run.
readonly SANDBOX_MARKER=.mneme-sandbox
# Entries of HOME copied, not linked: the data mneme's plugins write.
readonly COPIED_ENTRIES=(notes memex)
# Linked entry by entry, so that its COPIED_CACHE_ENTRY is a copy.
readonly SHADOWED_ENTRY=.cache
readonly COPIED_CACHE_ENTRY=memex
# Push URL given to every remote of the copies: no git helper reads it, so a push fails.
readonly NO_PUSH_URL=no-push://mneme-sandbox
# Left out: ~/tmp holds the sandbox itself.
readonly LEFT_OUT_ENTRIES=(tmp)
readonly INSTALLED_PLUGINS=(memex@mneme memo@mneme debrief@mneme)
readonly SESSION_NAME=mneme-sandbox
# Seconds to wait for each expected screen, and between two reads of the pane.
readonly SCREEN_TIMEOUT_SECONDS=30
readonly SCREEN_POLL_SECONDS=0.5
# Screen text Claude Code shows once Remote Control runs, and on the trust prompt.
readonly REMOTE_CONTROL_ACTIVE_TEXT='remote-control is active'
readonly TRUST_PROMPT_YES_TEXT='Yes, I trust this folder'
readonly SANDBOX_PROMPT="This is mneme's sandbox. HOME is $SANDBOX_HOME: ~/notes and \
~/memex are copies whose git remotes refuse pushes, rebuilt at each start, so write to them freely. \
Every other entry of HOME links to the real one (~/src, ~/.claude, ~/.config): change \
nothing there. mneme's plugins load from $REPO_DIR/plugins."

die() {
  echo "sandbox: $*" >&2
  exit 1
}

# Succeeds when <name> is one of the remaining arguments.
is_listed() {
  local name=$1 listed
  shift
  for listed in "$@"; do
    [[ $name == "$listed" ]] && return 0
  done
  return 1
}

# Link every entry of folder <source> into <target>, except the names given after them.
link_entries() {
  local source=$1 target=$2 entry
  shift 2
  for entry in "$source"/* "$source"/.*; do
    [[ -e $entry || -L $entry ]] || continue
    is_listed "${entry##*/}" . .. "$@" && continue
    ln -s -- "$entry" "$target/${entry##*/}"
  done
}

# Copy <source> to <target> when it exists.
copy_if_present() {
  [[ -e $1 ]] && cp -a -- "$1" "$2"
  return 0
}

# Make every git remote of the repositories under <folder> refuse pushes.
block_git_pushes() {
  local git_dir repository remote
  while IFS= read -r -d '' git_dir; do
    repository=${git_dir%/.git}
    for remote in $(git -C "$repository" remote); do
      git -C "$repository" remote set-url --push "$remote" "$NO_PUSH_URL"
    done
  done < <(find "$1" -name .git -prune -print0)
}

command_build() {
  [[ ! -e $HOME/$SANDBOX_MARKER ]] || die "already in the sandbox (HOME=$HOME); run it from the real HOME"
  if has_session; then
    die "the sandbox runs (tmux attach -t $SESSION_NAME); stop it first (sandbox.sh stop): a rebuild replaces its data"
  fi
  if [[ -e $SANDBOX_HOME || -L $SANDBOX_HOME ]]; then
    [[ -d $SANDBOX_HOME && ! -L $SANDBOX_HOME && -e $SANDBOX_HOME/$SANDBOX_MARKER ]] ||
      die "$SANDBOX_HOME is not a sandbox (no $SANDBOX_MARKER): move it away yourself"
    rm -rf -- "$SANDBOX_HOME"  # rm does not follow the links into the real HOME
  fi
  mkdir -p "$SANDBOX_HOME"
  touch "$SANDBOX_HOME/$SANDBOX_MARKER"

  local name
  link_entries "$HOME" "$SANDBOX_HOME" "${COPIED_ENTRIES[@]}" "$SHADOWED_ENTRY" "${LEFT_OUT_ENTRIES[@]}"
  for name in "${COPIED_ENTRIES[@]}"; do
    copy_if_present "$HOME/$name" "$SANDBOX_HOME/$name"
  done
  mkdir "$SANDBOX_HOME/$SHADOWED_ENTRY"
  if [[ -d $HOME/$SHADOWED_ENTRY ]]; then
    link_entries "$HOME/$SHADOWED_ENTRY" "$SANDBOX_HOME/$SHADOWED_ENTRY" "$COPIED_CACHE_ENTRY"
    copy_if_present "$HOME/$SHADOWED_ENTRY/$COPIED_CACHE_ENTRY" "$SANDBOX_HOME/$SHADOWED_ENTRY/$COPIED_CACHE_ENTRY"
  fi
  block_git_pushes "$SANDBOX_HOME/notes"
  block_git_pushes "$SANDBOX_HOME/memex"
  block_git_pushes "$SANDBOX_HOME/$SHADOWED_ENTRY/$COPIED_CACHE_ENTRY"
  write_settings
  echo "$SANDBOX_HOME"
}

# Claude's settings for the sandbox: the installed mneme plugins off, no memex backup.
write_settings() {
  local plugin entries=()
  for plugin in "${INSTALLED_PLUGINS[@]}"; do
    entries+=("\"$plugin\": false")
  done
  local IFS=,
  cat >"$SETTINGS_FILE" <<SETTINGS
{
  "enabledPlugins": {${entries[*]}},
  "env": {"MEMEX_BACKUP_DIR": "", "MEMEX_BACKUP_RECIPIENTS": ""}
}
SETTINGS
}

pane_text() {
  tmux capture-pane -p -t "=$SESSION_NAME:"
}

# Wait until the pane shows one of the given texts; print it, or nothing on timeout.
wait_for_screen() {
  local deadline=$((SECONDS + SCREEN_TIMEOUT_SECONDS)) pane text
  while ((SECONDS < deadline)); do
    pane=$(pane_text)
    for text in "$@"; do
      if [[ $pane == *"$text"* ]]; then
        echo "$text"
        return
      fi
    done
    sleep "$SCREEN_POLL_SECONDS"
  done
}

has_session() {
  tmux has-session -t "=$SESSION_NAME" 2>/dev/null
}

command_start() {
  command_build >/dev/null
  local claude_command screen
  claude_command=$(printf 'claude --remote-control %q --plugin-dir %q --settings %q --append-system-prompt %q' \
    "$SESSION_NAME" "$REPO_DIR/plugins" "$SETTINGS_FILE" "$SANDBOX_PROMPT")
  # An interactive shell first, so the bashrc (mise, direnv) loads, with the sandbox HOME.
  tmux new-session -d -s "$SESSION_NAME" -c "$SANDBOX_HOME" -e "HOME=$SANDBOX_HOME"
  tmux send-keys -t "=$SESSION_NAME:" -l "$claude_command"
  tmux send-keys -t "=$SESSION_NAME:" Enter

  screen=$(wait_for_screen "$REMOTE_CONTROL_ACTIVE_TEXT" "$TRUST_PROMPT_YES_TEXT")
  if [[ $screen == "$TRUST_PROMPT_YES_TEXT" ]]; then
    # The folder is the one build just made: trust it. The default is "No, exit".
    tmux send-keys -t "=$SESSION_NAME:" Down
    [[ -n $(wait_for_screen "❯ $TRUST_PROMPT_YES_TEXT") ]] ||
      die "could not select '$TRUST_PROMPT_YES_TEXT' on the trust prompt (tmux attach -t $SESSION_NAME)"
    tmux send-keys -t "=$SESSION_NAME:" Enter
    screen=$(wait_for_screen "$REMOTE_CONTROL_ACTIVE_TEXT")
  fi
  if [[ $screen == "$REMOTE_CONTROL_ACTIVE_TEXT" ]]; then
    echo "Sandbox started in $SANDBOX_HOME, plugins from $REPO_DIR/plugins. Pane:"
  else
    echo "Sandbox created in $SANDBOX_HOME, but Remote Control did not show as active within ${SCREEN_TIMEOUT_SECONDS}s. Pane:"
  fi
  echo "----"
  pane_text | grep -v '^[[:space:]]*$' | tail -n 25
  echo "----"
  echo "Attach: tmux attach -t $SESSION_NAME"
}

command_stop() {
  has_session || die "the sandbox does not run"
  tmux kill-session -t "=$SESSION_NAME"
  echo "Sandbox stopped; its data stays in $SANDBOX_HOME until the next start."
}

usage="usage: sandbox.sh build|start|stop"
[[ $# -eq 1 ]] || die "$usage"
case $1 in
  build) command_build ;;
  start) command_start ;;
  stop) command_stop ;;
  *) die "$usage" ;;
esac
