#!/usr/bin/env bash
# Create or check the files managed by the todo skill: a notebook's TODO.md (its
# project's goals and their tasks) and a notebook store's PROJECTS.md (what no data
# shows about its projects: deadlines, pauses, Done).
#
# Usage: todo.sh init  [--local|file]     create a TODO.md from the template
#        todo.sh check [file]             check its format, list what needs acting on
#        todo.sh projects init  [file]    create a PROJECTS.md from the template
#        todo.sh projects check [file]    check its format, list what needs acting on
#                                         (both lists: the skill's SKILL.md)
#
# A TODO.md [file] defaults to TODO.md in the current folder's folio notebook. init
# creates the notebook when the folder has none: in the owner's notebooks/ store
# (folio init), or with --local as a notes/ folder in the folder (folio init --local).
# Without --local and without a store, folio refuses and says so.
# A PROJECTS.md [file] defaults to PROJECTS.md in the store holding that notebook;
# a local notes/ folder has none.
# Dates and mismatches between the files are listed, never errors: the hook runs the
# check after every edit, and a date going by is no format error.
# Exit codes: 0 ok, 1 format errors, 2 file missing / not managed / already exists
# / no store, 64 usage error.
set -euo pipefail

readonly MANAGED_MARKER="<!-- managed by /todo -->"
readonly TODO_TITLE="# TODO"
# A TODO.md's headings: one per goal, in any order, then the project's other tasks.
readonly UPKEEP=Upkeep
# A goal's heading: "## <name>" (its note link and due date, if any, part of it).
readonly GOAL_PATTERN='^## ([^[:space:]].*[^[:space:]]|[^[:space:]])$'
readonly PROJECTS_TITLE="# Projects"
readonly PROJECTS_SECTIONS=(Active Paused Done)
readonly STORE_MARKER=.folio      # folio's marker of a notebook store
readonly NOTEBOOK_MARKER=.notebook  # and of a notebook
readonly LOCAL_NOTEBOOK=notes       # a folder's own notebook (folio init --local)
# A deadline ends a goal's heading, an item's or a project's line: "due YYYY-MM-DD",
# or "due YYYY-MM" (day not set yet: counted from the month's first day), then an
# optional period, and on a question or action the user's answer (" → <answer>").
# Checked with GNU date.
readonly DUE_PATTERN='(^|[[:space:]])due[[:space:]]+([0-9]{4}-[0-9]{2})(-[0-9]{2})?\.?[[:space:]]*(→.*)?$'
# A project's name: its notebook's folder name, or the name of its reference note at
# the store's root (<name>.md: a project with no folder, a client's or a research
# project). A reference note tagged #project is one; other reference notes are not.
readonly PROJECT_TAG='(^|[[:space:]])#project([[:space:]]|$)'
readonly NAME='[A-Za-z0-9._-]+'
# An answer: " → <answer>" that the user writes on a question's or action's last line
# (an item starting "? " or "! "), right after the end of its text (a period, question
# or exclamation mark, or a due date); an arrow inside the text ("Settings → Users",
# "foo() → bar") is no answer.
readonly ITEM_END='([.?!]|(^|[[:space:]])due[[:space:]]+[0-9]{4}-[0-9]{2}(-[0-9]{2})?)'
readonly ANSWER_PATTERN="${ITEM_END}[[:space:]]+→[[:space:]]+[^[:space:]]"
# A question's or action's last line ends so that an answer can follow it.
readonly ANSWERABLE_PATTERN="${ITEM_END}[[:space:]]*\$"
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

# Prints the PROJECTS.md of the store holding notebook $1; fails when the notebook is
# in no store (a local notes/ folder).
projects_path_of() {
  local store
  store=$(dirname "$1")
  [[ -e $store/$STORE_MARKER ]] || return 1
  echo "$store/PROJECTS.md"
}

# Prints the default PROJECTS.md path: in the store holding the current notebook.
default_projects_path() {
  local notebook
  notebook=$(current_notebook) || exit 2
  if ! projects_path_of "$notebook"; then
    echo "$notebook is not in a notebook store: PROJECTS.md lives in an owner's store" \
      "(~/notes/<owner>/notebooks)" >&2
    exit 2
  fi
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

# True when text $2 has a due date before today (a month alone counts from its first
# day); a date that is not on the calendar is an error at line $1.
is_past_due() {
  local due_date
  [[ $2 =~ $DUE_PATTERN ]] || return 1
  due_date=${BASH_REMATCH[2]}${BASH_REMATCH[3]:--01}
  if [[ $(date -d "$due_date" +%F 2>/dev/null) != "$due_date" ]]; then
    report_error "$1" "not a date: due ${BASH_REMATCH[2]}${BASH_REMATCH[3]}"
    return 1
  fi
  [[ $due_date < $TODAY ]]
}

# True when reference note $1's kind tags, the first line after its "# " title that is
# not blank, include #project: its text may mention the tag without being one.
is_project_note() {
  local line is_after_title=false
  while IFS= read -r line || [[ -n $line ]]; do
    if $is_after_title && [[ -n ${line//[[:space:]]/} ]]; then
      [[ $line =~ $PROJECT_TAG ]]
      return
    fi
    [[ $line != "# "* ]] || is_after_title=true
  done <"$1"
  return 1
}

# True when a clone of owner $1 named $2 keeps its own notebook (folio's init --local:
# <clone>/$LOCAL_NOTEBOOK), in either layout (~/src/<host>/<owner>/<name>, ~/<host>/<owner>/<name>).
has_local_notebook() {
  local marker
  for marker in "$HOME"/{src/*,*}/"$1"/"$2"/"$LOCAL_NOTEBOOK"/"$NOTEBOOK_MARKER"; do
    [[ -e $marker ]] && return 0
  done
  return 1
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

# Checks a TODO.md; prints each error with its line number, then ticked, answered and
# past-due items and goals.
check_todo() {
  checked_file="$1"
  require_managed "$checked_file" "/todo init"
  check_title "$TODO_TITLE"
  local line_number=0 is_after_item=false line text goal
  local ticked_items=() answered_items=() past_due_items=() past_due_goals=()
  local -A goals=()
  # The open question or action being read: "<line>: <text>", and its last line so far.
  local asked_item="" asked_item_last_line=""

  # Lists the question or action just read when its last line holds an answer; reports
  # it when an answer could not follow it.
  end_asked_item() {
    if [[ -z $asked_item ]]; then
      return
    elif [[ $asked_item_last_line =~ $ANSWER_PATTERN ]]; then
      answered_items+=("$asked_item")
    elif [[ ! $asked_item_last_line =~ $ANSWERABLE_PATTERN ]]; then
      report_error "${asked_item%%:*}" 'a question or action ends with ".", "?", "!" or a due date: an answer after anything else is not read'
    fi
    asked_item=""
  }

  while IFS= read -r line || [[ -n $line ]]; do
    line_number=$((line_number + 1))
    ((line_number <= 2)) && continue # the marker and the title, checked above
    case $line in
      "") ;;
      "## "*)
        end_asked_item
        is_after_item=false
        if [[ ! $line =~ $GOAL_PATTERN ]]; then
          report_error "$line_number" 'expected "## <goal>"'
          continue
        fi
        goal=${BASH_REMATCH[1]}
        if [[ $section == "$UPKEEP" ]]; then
          report_error "$line_number" "\"$UPKEEP\" comes last: goals go above it"
        fi
        section=$goal
        if [[ -n ${goals[$goal]:-} ]]; then
          report_error "$line_number" "goal already on line ${goals[$goal]}"
        fi
        goals[$goal]=$line_number
        # Its date, as debrief reads it: wherever its note link stands.
        ! is_past_due "$line_number" "${goal/ · \[\[*\]\]/}" || past_due_goals+=("$line_number: $goal")
        ;;
      "- [ ] "* | "- [x] "*)
        end_asked_item
        [[ -n $section ]] || report_error "$line_number" "item before any goal"
        text=${line:6}
        if [[ $line == "- [x] "* ]]; then
          ticked_items+=("$line_number: $text")
        else
          ! is_past_due "$line_number" "$text" || past_due_items+=("$line_number: $text")
          if [[ $text == "? "* || $text == "! "* ]]; then
            asked_item="$line_number: $text" asked_item_last_line=$line
          fi
        fi
        is_after_item=true
        ;;
      "  "*)
        $is_after_item || report_error "$line_number" "indented detail without an item above it"
        [[ -z ${line//[[:space:]]/} ]] || asked_item_last_line=$line
        ;;
      *)
        report_error "$line_number" 'expected "## <goal>", "- [ ] <item>", indented detail or a blank line'
        ;;
    esac
  done <"$checked_file"
  end_asked_item

  print_list "Ticked, to act on and delete:" "${ticked_items[@]}"
  print_list "Answered, to act on and delete:" "${answered_items[@]}"
  print_list "Past due:" "${past_due_items[@]}"
  print_list "Goals past due:" "${past_due_goals[@]}"
  finish_check
}

# Checks a PROJECTS.md; prints each error with its line number, then what needs acting
# on (dates, projects and their homes in the store).
check_projects() {
  checked_file="$1"
  require_managed "$checked_file" "/todo projects init"
  check_title "$PROJECTS_TITLE"
  local store line_number=0 line name
  local -A listed=()
  local past_due_projects=() without_home=()
  store=$(dirname "$checked_file")

  while IFS= read -r line || [[ -n $line ]]; do
    line_number=$((line_number + 1))
    ((line_number <= 2)) && continue # the marker and the title, checked above
    name=""
    [[ ! $line =~ ^[[:space:]]+$ ]] || line=""  # spaces only: a blank line
    case $line in
      "") ;;
      [[:space:]]*)
        report_error "$line_number" "an indented line (a deliverable, former format): move it to a goal in the project's TODO.md"
        ;;
      "## "*) enter_section "$line_number" "${line#"## "}" "${PROJECTS_SECTIONS[@]}" ;;
      "- "*)
        if [[ -z $section ]]; then
          report_error "$line_number" "project before any section"
        elif [[ ! $line =~ ^-\ ($NAME)(:\ (.+))?$ ]]; then
          report_error "$line_number" 'expected "- <name>" or "- <name>: <purpose>"'
        else
          name=${BASH_REMATCH[1]}
          # A paused or done project's date is checked, not listed.
          if is_past_due "$line_number" "${BASH_REMATCH[3]}" && [[ $section == Active ]]; then
            past_due_projects+=("$line_number: $line")
          fi
        fi
        ;;
      *)
        report_error "$line_number" 'expected "## <Section>", a project or a blank line'
        ;;
    esac
    [[ -n $name ]] || continue
    if [[ -n ${listed[$name]:-} ]]; then
      report_error "$line_number" "$name already listed on line ${listed[$name]}"
    else
      listed[$name]=$line_number
      # A done project's home may be gone: only the others need one.
      if [[ $section != Done && ! -e $store/$name/$NOTEBOOK_MARKER ]] &&
        ! { [[ -f $store/$name.md ]] && is_project_note "$store/$name.md"; } &&
        ! has_local_notebook "$(basename "$(dirname "$store")")" "$name"; then
        without_home+=("$line_number: $name")
      fi
    fi
  done <"$checked_file"

  print_list "Past due:" "${past_due_projects[@]}"
  print_list "Neither a notebook nor a #project note in $store:" "${without_home[@]}"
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
        init_file "$managed_file" "$TODO_TITLE" "$UPKEEP"
      else
        check_todo "$managed_file"
      fi
      ;;
    projects)
      case ${2:-} in
        init | check) managed_file=${3:-} ;;
        *) usage ;;
      esac
      [[ $managed_file != -* ]] || usage
      [[ -n $managed_file ]] || managed_file=$(default_projects_path)
      case $2 in
        init) init_file "$managed_file" "$PROJECTS_TITLE" "${PROJECTS_SECTIONS[@]}" ;;
        check) check_projects "$managed_file" ;;
      esac
      ;;
    *) usage ;;
  esac
}

main "$@"
