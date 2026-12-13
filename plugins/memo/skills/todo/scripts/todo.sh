#!/usr/bin/env bash
# Create or check the files managed by the todo skill: a notebook's TODO.md and a
# notebook store's PROJECTS.md.
#
# Usage: todo.sh init  [--local|file]     create a TODO.md from the template
#        todo.sh check [file]             check its format, list ticked and past-due items
#        todo.sh projects init  [file]    create a PROJECTS.md from the template
#        todo.sh projects check [file]    check its format, list past-due projects and
#                                         the projects and notebooks without each other
#
# A TODO.md [file] defaults to TODO.md in the current folder's folio notebook. init
# creates the notebook when the folder has none: in the owner's notebooks/ store
# (folio init), or with --local as a notes/ folder in the folder (folio init --local).
# Without --local and without a store, folio refuses and says so.
# A PROJECTS.md [file] defaults to PROJECTS.md in the store holding that notebook;
# a local notes/ folder has none.
# Past due dates and the projects-notebooks mismatches are listed, not errors.
# Exit codes: 0 ok, 1 format errors, 2 file missing / not managed / already exists
# / no store, 64 usage error.
set -euo pipefail

readonly MANAGED_MARKER="<!-- managed by /todo -->"
readonly TODO_TITLE="# TODO"
readonly TODO_SECTIONS=(You Now Next Later)
readonly PROJECTS_TITLE="# Projects"
readonly PROJECTS_SECTIONS=(Active Paused Done)
readonly STORE_MARKER=.folio      # folio's marker of a notebook store
readonly NOTEBOOK_MARKER=.notebook  # and of a notebook
# A deadline ends an item's or project's line: "due YYYY-MM-DD", an optional period.
# Checked with GNU date.
readonly DUE_PATTERN='(^|[[:space:]])due[[:space:]]+([0-9]{4}-[0-9]{2}-[0-9]{2})\.?[[:space:]]*$'
# A project's name: its notebook's folder name.
readonly NAME='[A-Za-z0-9._-]+'
printf -v TODAY '%(%F)T' -1
readonly TODAY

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

# Prints the default PROJECTS.md path: in the store holding the current notebook.
default_projects_path() {
  local notebook store
  notebook=$(current_notebook) || exit 2
  store=$(dirname "$notebook")
  if [[ ! -e $store/$STORE_MARKER ]]; then
    echo "$notebook is not in a notebook store: PROJECTS.md lives in an owner's store" \
      "(~/notes/<owner>/notebooks)" >&2
    exit 2
  fi
  echo "$store/PROJECTS.md"
}

# True when the file's first line is the marker.
is_managed() {
  local first_line=""
  IFS= read -r first_line <"$1" || true
  [[ $first_line == "$MANAGED_MARKER" ]]
}

# Creates <file> from the template: the marker, <title>, then each <section>.
# Refuses to overwrite.
init_file() {
  local managed_file="$1" title="$2" section
  shift 2
  if [[ -e $managed_file ]]; then
    if is_managed "$managed_file"; then
      echo "$managed_file: already exists and is managed by /todo" >&2
    else
      echo "$managed_file: exists but is not managed by /todo. Convert it: /todo convert" >&2
    fi
    exit 2
  fi
  {
    echo "$MANAGED_MARKER"
    echo "$title"
    for section in "$@"; do
      printf '\n## %s\n' "$section"
    done
  } >"$managed_file"
  echo "$managed_file: created"
}

# Exits 2 unless <file> exists and is managed; <create> names the command creating it.
require_managed() {
  local managed_file="$1" create="$2"
  if [[ ! -f $managed_file ]]; then
    echo "$managed_file: not found. Create it: $create" >&2
    exit 2
  fi
  if ! is_managed "$managed_file"; then
    echo "$managed_file: not managed by /todo (no marker). Convert it: /todo convert" >&2
    exit 2
  fi
}

# State shared by the checks below: the file, its errors, the current section.
checked_file="" error_count=0 section="" last_rank=-1

report_error() { echo "$checked_file:$1: $2"; error_count=$((error_count + 1)); }

# Checks that the second line, after the marker, is title $1.
check_title() {
  local title=""
  { IFS= read -r _ && IFS= read -r title; } <"$checked_file" || true
  [[ $title == "$1" ]] || report_error 2 "second line must be \"$1\""
}

# Line $1 is "## $2": checks that $2 is one of the rest of the arguments, in order.
enter_section() {
  local line_number="$1" rank="" index=0 known
  section=$2
  shift 2
  for known in "$@"; do
    [[ $known == "$section" ]] && rank=$index
    index=$((index + 1))
  done
  if [[ -z $rank ]]; then
    report_error "$line_number" "unknown section \"$section\" (allowed: $*)"
  elif ((rank <= last_rank)); then
    report_error "$line_number" "section \"$section\" out of order or repeated (order: $*)"
  else
    last_rank=$rank
  fi
}

# True when text $2 has a "due YYYY-MM-DD" date before today; a date that is not on
# the calendar is an error at line $1.
is_past_due() {
  local due_date
  [[ $2 =~ $DUE_PATTERN ]] || return 1
  due_date=${BASH_REMATCH[2]}
  if [[ $(date -d "$due_date" +%F 2>/dev/null) != "$due_date" ]]; then
    report_error "$1" "not a date: due $due_date"
    return 1
  fi
  [[ $due_date < $TODAY ]]
}

# Prints <heading> then each further argument indented, when there is any.
print_list() {
  local heading="$1"
  shift
  (($# > 0)) || return 0
  echo "$heading"
  printf '  %s\n' "$@"
}

# Ends a check: errors exit 1, otherwise ok.
finish_check() {
  if ((error_count > 0)); then
    echo "$error_count format error(s)"
    exit 1
  fi
  echo "$checked_file: ok"
}

# Checks a TODO.md; prints each error with its line number, then ticked and past-due
# items.
check_todo() {
  checked_file="$1"
  require_managed "$checked_file" "/todo init"
  check_title "$TODO_TITLE"
  local now_item_count=0 line_number=0 is_after_item=false line text
  local ticked_items=() past_due_items=()

  while IFS= read -r line || [[ -n $line ]]; do
    line_number=$((line_number + 1))
    ((line_number <= 2)) && continue # the marker and the title, checked above
    case $line in
      "") ;;
      "## "*)
        enter_section "$line_number" "${line#"## "}" "${TODO_SECTIONS[@]}"
        is_after_item=false
        ;;
      "- [ ] "* | "- [x] "*)
        [[ -n $section ]] || report_error "$line_number" "item before any section"
        text=${line:6}
        if [[ $line == "- [x] "* ]]; then
          ticked_items+=("$line_number: $text")
        elif is_past_due "$line_number" "$text"; then
          past_due_items+=("$line_number: $text")
        fi
        if [[ $section == You && $text != "? "* && $text != "! "* ]]; then
          report_error "$line_number" 'item under You must start with "? " (question) or "! " (action)'
        fi
        if [[ $section == Now ]]; then
          now_item_count=$((now_item_count + 1))
          ((now_item_count > 1)) && report_error "$line_number" "Now holds one item at most"
        fi
        is_after_item=true
        ;;
      "  "*)
        $is_after_item || report_error "$line_number" "indented detail without an item above it"
        ;;
      *)
        report_error "$line_number" 'expected "## <Section>", "- [ ] <item>", indented detail or a blank line'
        ;;
    esac
  done <"$checked_file"

  print_list "Ticked, to act on and delete:" "${ticked_items[@]}"
  print_list "Past due:" "${past_due_items[@]}"
  finish_check
}

# Checks a PROJECTS.md; prints each error with its line number, then the past-due
# active projects, the projects without a notebook in its store, and the store's
# notebooks it does not list.
check_projects() {
  checked_file="$1"
  require_managed "$checked_file" "/todo projects init"
  check_title "$PROJECTS_TITLE"
  local store line_number=0 active_count=0 line name notebook
  local -A listed=()
  local past_due_projects=() without_notebook=() unlisted_notebooks=()
  store=$(dirname "$checked_file")

  while IFS= read -r line || [[ -n $line ]]; do
    line_number=$((line_number + 1))
    ((line_number <= 2)) && continue # the marker and the title, checked above
    name=""
    case $line in
      "") ;;
      "## "*) enter_section "$line_number" "${line#"## "}" "${PROJECTS_SECTIONS[@]}" ;;
      [0-9]* | "- "*)
        [[ -n $section ]] || report_error "$line_number" "project before any section" ;;&
      [0-9]*)
        if [[ -z $section ]]; then
          :
        elif [[ $section != Active ]]; then
          report_error "$line_number" "numbered project outside Active (elsewhere: \"- <name>: <goal>\")"
        elif [[ ! $line =~ ^([0-9]+)\.\ ($NAME):\ (.+)$ ]]; then
          report_error "$line_number" 'expected "<rank>. <name>: <goal>"'
        else
          active_count=$((active_count + 1))
          ((10#${BASH_REMATCH[1]} == active_count)) \
            || report_error "$line_number" "Active is numbered 1, 2, 3… in order: expected $active_count"
          name=${BASH_REMATCH[2]}
          is_past_due "$line_number" "${BASH_REMATCH[3]}" && past_due_projects+=("$line_number: $line")
        fi
        ;;
      "- "*)
        if [[ -z $section ]]; then
          :
        elif [[ $section == Active ]]; then
          report_error "$line_number" 'an active project is numbered: "<rank>. <name>: <goal>"'
        elif [[ ! $line =~ ^-\ ($NAME):\ (.+)$ ]]; then
          report_error "$line_number" 'expected "- <name>: <goal>"'
        else
          name=${BASH_REMATCH[1]}
        fi
        ;;
      *)
        report_error "$line_number" 'expected "## <Section>", a project on one line or a blank line'
        ;;
    esac
    [[ -n $name ]] || continue
    if [[ -n ${listed[$name]:-} ]]; then
      report_error "$line_number" "$name already listed on line ${listed[$name]}"
    else
      listed[$name]=$line_number
      [[ -e $store/$name/$NOTEBOOK_MARKER ]] || without_notebook+=("$line_number: $name")
    fi
  done <"$checked_file"

  for notebook in "$store"/*/"$NOTEBOOK_MARKER"; do
    [[ -e $notebook ]] || continue
    name=${notebook%/*}
    name=${name##*/}
    [[ -n ${listed[$name]:-} ]] || unlisted_notebooks+=("$name")
  done
  print_list "Past due:" "${past_due_projects[@]}"
  print_list "No notebook in $store:" "${without_notebook[@]}"
  print_list "Notebooks not listed:" "${unlisted_notebooks[@]}"
  finish_check
}

usage() {
  echo "usage: todo.sh init [--local|file] | check [file] | projects init|check [file]" >&2
  exit 64
}

main() {
  local command="${1:-}" managed_file="${2:-}"
  case $command in
    init | check)
      if [[ -z $managed_file || $managed_file == --local ]]; then
        managed_file="$(current_notebook "$command" "$managed_file")/TODO.md"
      fi
      if [[ $command == init ]]; then
        init_file "$managed_file" "$TODO_TITLE" "${TODO_SECTIONS[@]}"
      else
        check_todo "$managed_file"
      fi
      ;;
    projects)
      managed_file=${3:-}
      [[ ${2:-} == init || ${2:-} == check ]] || usage
      [[ $managed_file != -* ]] || usage
      [[ -n $managed_file ]] || managed_file=$(default_projects_path)
      if [[ $2 == init ]]; then
        init_file "$managed_file" "$PROJECTS_TITLE" "${PROJECTS_SECTIONS[@]}"
      else
        check_projects "$managed_file"
      fi
      ;;
    *) usage ;;
  esac
}

main "$@"
