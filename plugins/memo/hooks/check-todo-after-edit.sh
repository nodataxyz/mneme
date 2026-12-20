#!/usr/bin/env bash
# PostToolUse hook (Edit|Write): check a managed TODO.md or the focus list after Claude
# edits it, then rewrite the due-date calendar (todo.sh ics), which reads both.
# Other files are ignored; an unmanaged TODO.md is not checked. Format errors, and a
# calendar not written, are reported back to Claude (exit 2, stderr) without undoing
# the edit; a calendar not set up (DEBRIEF_OWNERS unset) is not, nor anything after
# the edit of a TODO.md check cannot read or that is not managed (an unrelated repo's
# own TODO.md, but also one just unmanaged: its calendar failure goes unsaid).
set -euo pipefail

readonly TODO_SCRIPT="${CLAUDE_PLUGIN_ROOT}/skills/todo/scripts/todo.sh"
readonly NOT_MANAGED=2   # todo.sh check's exit code for a missing, unreadable or unmanaged file
readonly NOT_SET_UP=3    # todo.sh ics's, without DEBRIEF_OWNERS

readonly FOCUS_FILE="$HOME/.config/mneme/focus"  # todo.sh's

edited_file=$(jq -r '.tool_input.file_path // empty')
if [[ $edited_file == "$FOCUS_FILE" ]]; then
  check=(focus check)
elif [[ ${edited_file##*/} == TODO.md ]]; then
  check=(check)
else
  exit 0
fi

check_status=0
check_output=$("$TODO_SCRIPT" "${check[@]}" "$edited_file" 2>&1) || check_status=$?
# Rewritten even for a file no longer managed: its events go.
calendar_status=0
calendar_output=$("$TODO_SCRIPT" ics 2>&1 >/dev/null) || calendar_status=$?
hook_status=0
if ((check_status != 0 && check_status != NOT_MANAGED)); then
  echo "$check_output" >&2
  hook_status=2
fi
if ((calendar_status != 0 && calendar_status != NOT_SET_UP && check_status != NOT_MANAGED)); then
  echo "due-date calendar not written: $calendar_output" >&2
  hook_status=2
fi
exit "$hook_status"
