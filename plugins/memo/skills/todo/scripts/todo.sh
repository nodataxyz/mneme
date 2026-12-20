#!/usr/bin/env bash
# Create or check the files managed by the todo skill: a notebook's TODO.md (its
# project's tasks, grouped into goals when the user wants) and the machine's focus list (the user's order of
# projects, across owners).
#
# Usage: todo.sh init  [--local|file]     create an empty TODO.md
#        todo.sh check [file]             check its format, list what needs acting on
#        todo.sh focus check [file]       check the focus list's format
#        todo.sh ics [file]               write the due-date calendar (lib/due_calendar.py)
#                                         (the lists: the skill's SKILL.md)
#
# A TODO.md [file] defaults to TODO.md in the current folder's folio notebook. init
# creates the notebook when the folder has none: in the owner's notebooks/ store
# (folio init), or with --local as a notes/ folder in the folder (folio init --local).
# Without --local and without a store, folio refuses and says so.
# The focus list [file] defaults to ~/.config/mneme/focus.
# A TODO.md's format, init and check: lib/todo_format.py (dates are listed, never
# errors: the hook runs the check after every edit).
# Exit codes: 0 ok, 1 format errors, 2 file missing / not read / not managed /
# already exists / no store / not set up (ics: DEBRIEF_OWNERS), 64 usage error.
set -euo pipefail

# The TODO.md format, written, read and checked in one place for todo.sh and debrief.
LIB="$(dirname "$(readlink -f "$0")")/../../../lib"
readonly LIB FORMAT_SCRIPT="$LIB/todo_format.py" CALENDAR_SCRIPT="$LIB/due_calendar.py"
# The machine's focus list: one "<owner>/<name>" per line (a project), in the user's
# order; "#" comments and blank lines.
readonly FOCUS_FILE="$HOME/.config/mneme/focus"
readonly FOCUS_LINE='^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$'

# Prints the current folder's notebook. With $1 = init, creates it first (local with
# $2 = --local); otherwise a missing one exits 2.
current_notebook() {
  command -v folio >/dev/null || { echo "folio is not installed (see mneme's README)" >&2; exit 2; }
  if [[ ${1:-} == init && ${2:-} == --local ]]; then
    folio init --local || exit 2
  elif [[ ${1:-} == init ]]; then
    folio init || exit 2
  else
    folio --dir || exit 2
  fi
}

# State shared by the focus list's check: the file and its errors.
checked_file="" error_count=0

report_error() { echo "$checked_file:$1: $2"; error_count=$((error_count + 1)); }

# Ends a check: errors exit 1, otherwise ok.
finish_check() {
  if ((error_count > 0)); then
    echo "$error_count format error(s)"
    exit 1
  fi
  echo "$checked_file: ok"
}

# Checks the focus list's format; prints each error with its line number. Whether a
# line names a project is /debrief now's to say: it finds the projects.
check_focus() {
  checked_file="$1"
  if [[ ! -f $checked_file ]]; then
    echo "$checked_file: no focus list yet. Create it: /todo focus" >&2
    exit 2
  fi
  local line_number=0 line
  local -A listed=()
  while IFS= read -r line || [[ -n $line ]]; do
    line_number=$((line_number + 1))
    line=${line%"${line##*[![:space:]]}"}  # trailing spaces
    case $line in "" | "#"*) continue ;; esac
    if [[ ! $line =~ $FOCUS_LINE ]]; then
      report_error "$line_number" 'expected "<owner>/<name>", a "#" comment or a blank line'
    elif [[ -n ${listed[$line]:-} ]]; then
      report_error "$line_number" "$line already listed on line ${listed[$line]}"
    else
      listed[$line]=$line_number
    fi
  done <"$checked_file"
  finish_check
}

usage() {
  echo "usage: todo.sh init [--local|file] | check [file] | focus check [file] | ics [file]" >&2
  exit 64
}

main() {
  local command="${1:-}" managed_file="${2:-}"
  case $command in
    init | check)
      (($# <= 2)) || usage
      if [[ $managed_file == --local && $command == check ]] ||
        [[ $managed_file == -* && $managed_file != --local ]]; then
        usage  # an option, not a file: only init's --local
      fi
      if [[ -z $managed_file || $managed_file == --local ]]; then
        managed_file="$(current_notebook "$command" "$managed_file")/TODO.md"
      fi
      exec python3 "$FORMAT_SCRIPT" "$command" "$managed_file"
      ;;
    focus)
      [[ ${2:-} == check && ${3:-} != -* ]] || usage
      check_focus "${3:-$FOCUS_FILE}"
      ;;
    ics)
      (($# <= 2)) && [[ $managed_file != -* ]] || usage
      exec python3 "$CALENDAR_SCRIPT" ${managed_file:+"$managed_file"}
      ;;
    *) usage ;;
  esac
}

main "$@"
