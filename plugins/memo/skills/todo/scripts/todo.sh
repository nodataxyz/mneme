#!/usr/bin/env bash
# Create or check the files managed by the todo skill: a notebook's TODO.md and a
# notebook store's PROJECTS.md (what no data shows about its projects: deliverables,
# deadlines, pauses, Done).
#
# Usage: todo.sh init  [--local|file]     create a TODO.md from the template
#        todo.sh check [file]             check its format, list what needs acting on
#        todo.sh projects init  [file]    create a PROJECTS.md from the template
#        todo.sh projects check [file]    check its format, list what needs acting on
#                                         (both lists: the skill's SKILL.md)
#        todo.sh projects tasks <tag> [file]  list the store's open tasks tagged [<tag>]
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
readonly TODO_SECTIONS=(You Now Next Later)
readonly PROJECTS_TITLE="# Projects"
readonly PROJECTS_SECTIONS=(Active Paused Done)
readonly STORE_MARKER=.folio      # folio's marker of a notebook store
readonly NOTEBOOK_MARKER=.notebook  # and of a notebook
# A deadline ends an item's, project's or deliverable's line: "due YYYY-MM-DD", or
# "due YYYY-MM" (day not set yet: counted from the month's first day), then an optional
# period, and on a You item the user's answer (" → <answer>"). Checked with GNU date.
readonly DUE_PATTERN='(^|[[:space:]])due[[:space:]]+([0-9]{4}-[0-9]{2})(-[0-9]{2})?\.?[[:space:]]*(→.*)?$'
# A project's name: its notebook's folder name, or the name of its reference note at
# the store's root (<name>.md: a project with no folder, a client's or a research
# project). A reference note tagged #project is one; other reference notes are not.
readonly PROJECT_TAG='(^|[[:space:]])#project([[:space:]]|$)'
readonly NAME='[A-Za-z0-9._-]+'
# A deliverable: indented under its project's line, "- <tag>: <outcome>", its tag
# unique in the file. Its tasks, in any TODO.md of the store (another project may work
# for it), start with "[<tag>] " (after "? " or "! " under You).
readonly TAG='[a-z0-9-]+'
readonly DELIVERABLE_PATTERN="^[[:space:]]+-[[:space:]]($TAG):[[:space:]](.+)\$"
# An answer: " → <answer>" that the user writes on a You item's last line, right after
# the end of its text (a period, question or exclamation mark, or a due date); an
# arrow inside the text ("Settings → Users", "foo() → bar") is no answer.
readonly ITEM_END='([.?!]|(^|[[:space:]])due[[:space:]]+[0-9]{4}-[0-9]{2}(-[0-9]{2})?)'
readonly ANSWER_PATTERN="${ITEM_END}[[:space:]]+→[[:space:]]+[^[:space:]]"
# A You item's last line ends so that an answer can follow it.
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

# Appends to unknown_tags "<line>: [<tag>]" for each "<line>:<tag>" of $2… whose tag is
# no deliverable in the PROJECTS.md of the store holding TODO.md $1; none in no store.
find_unknown_tags() {
  local projects_file line tagged
  local -A known=()
  projects_file=$(projects_path_of "$(dirname "$(readlink -f "$1")")") || return 0
  shift
  if [[ -f $projects_file ]]; then
    while IFS= read -r line || [[ -n $line ]]; do
      [[ ! $line =~ $DELIVERABLE_PATTERN ]] || known[${BASH_REMATCH[1]}]=1
    done <"$projects_file"
  fi
  for tagged in "$@"; do
    [[ -n ${known[${tagged#*:}]:-} ]] || unknown_tags+=("${tagged%%:*}: [${tagged#*:}]")
  done
}

# Sets item_tag to the deliverable tag starting item text $1 (after "? " or "! "), else
# to nothing.
read_tag() {
  local body=${1#[?!] }
  item_tag=""
  [[ ! $body =~ ^\[($TAG)\]\  ]] || item_tag=${BASH_REMATCH[1]}
}

# Prints "<tag>\t<TODO.md>:<line>\t<item>" for each open item tagged with a deliverable in
# the managed TODO.md files of store $1.
list_tagged_tasks() {
  local todo_file line line_number item_tag
  for todo_file in "$1"/*/TODO.md; do
    if [[ ! -f $todo_file ]] || ! is_managed "$todo_file"; then
      continue
    fi
    line_number=0
    while IFS= read -r line || [[ -n $line ]]; do
      line_number=$((line_number + 1))
      [[ $line == "- [ ] "* ]] || continue
      read_tag "${line:6}"
      [[ -z $item_tag ]] || printf '%s\t%s:%s\t%s\n' "$item_tag" "$todo_file" "$line_number" "${line:6}"
    done <"$todo_file"
  done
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
# past-due items.
check_todo() {
  checked_file="$1"
  require_managed "$checked_file" "/todo init"
  check_title "$TODO_TITLE"
  local now_item_count=0 line_number=0 is_after_item=false line text item_tag
  local ticked_items=() answered_items=() past_due_items=() tagged_items=() unknown_tags=()
  # The open You item being read: "<line>: <text>", and its last line so far.
  local you_item="" you_item_last_line=""

  # Lists the open You item just read when its last line holds an answer; reports it
  # when an answer could not follow it.
  end_you_item() {
    if [[ -z $you_item ]]; then
      return
    elif [[ $you_item_last_line =~ $ANSWER_PATTERN ]]; then
      answered_items+=("$you_item")
    elif [[ ! $you_item_last_line =~ $ANSWERABLE_PATTERN ]]; then
      report_error "${you_item%%:*}" 'a You item ends with ".", "?", "!" or a due date: an answer after anything else is not read'
    fi
    you_item=""
  }

  while IFS= read -r line || [[ -n $line ]]; do
    line_number=$((line_number + 1))
    ((line_number <= 2)) && continue # the marker and the title, checked above
    case $line in
      "") ;;
      "## "*)
        end_you_item
        enter_section "$line_number" "${line#"## "}" "${TODO_SECTIONS[@]}"
        is_after_item=false
        ;;
      "- [ ] "* | "- [x] "*)
        end_you_item
        [[ -n $section ]] || report_error "$line_number" "item before any section"
        text=${line:6}
        if [[ $section == You && $line == "- [ ] "* ]]; then
          you_item="$line_number: $text" you_item_last_line=$line
        fi
        if [[ $line == "- [x] "* ]]; then
          ticked_items+=("$line_number: $text")
        else
          ! is_past_due "$line_number" "$text" || past_due_items+=("$line_number: $text")
          read_tag "$text"
          [[ -z $item_tag ]] || tagged_items+=("$line_number:$item_tag")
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
        [[ -z ${line//[[:space:]]/} ]] || you_item_last_line=$line
        ;;
      *)
        report_error "$line_number" 'expected "## <Section>", "- [ ] <item>", indented detail or a blank line'
        ;;
    esac
  done <"$checked_file"
  end_you_item

  ((${#tagged_items[@]} == 0)) || find_unknown_tags "$checked_file" "${tagged_items[@]}"
  print_list "Ticked, to act on and delete:" "${ticked_items[@]}"
  print_list "Answered, to act on and delete:" "${answered_items[@]}"
  print_list "Past due:" "${past_due_items[@]}"
  print_list "Tags naming no deliverable in PROJECTS.md:" "${unknown_tags[@]}"
  finish_check
}

# Checks a PROJECTS.md; prints each error with its line number, then what needs acting
# on (dates, projects and their homes in the store).
check_projects() {
  checked_file="$1"
  require_managed "$checked_file" "/todo projects init"
  check_title "$PROJECTS_TITLE"
  local store line_number=0 line name project="" tag location
  local -A listed=() deliverables=()
  local past_due_projects=() without_home=() dangling_tasks=()
  store=$(dirname "$checked_file")

  while IFS= read -r line || [[ -n $line ]]; do
    line_number=$((line_number + 1))
    ((line_number <= 2)) && continue # the marker and the title, checked above
    name=""
    [[ ! $line =~ ^[[:space:]]+$ ]] || line=""  # spaces only: a blank line
    [[ $line == [[:space:]]* ]] || project=""  # deliverables follow their project
    case $line in
      "") ;;
      [[:space:]]*)
        if [[ -z $project ]]; then
          report_error "$line_number" "deliverable without its project's line above it"
        elif [[ ! $line =~ $DELIVERABLE_PATTERN ]]; then
          report_error "$line_number" 'expected an indented "- <deliverable>: <outcome>"'
        else
          tag=${BASH_REMATCH[1]}
          [[ $section != Done ]] || report_error "$line_number" "a done project has no deliverables: finish them first"
          if [[ -n ${deliverables[$tag]:-} ]]; then
            report_error "$line_number" "$tag already listed on line ${deliverables[$tag]}"
          fi
          deliverables[$tag]=$line_number
          if is_past_due "$line_number" "${BASH_REMATCH[2]}" && [[ $section == Active ]]; then
            past_due_projects+=("$line_number: $project/$tag")
          fi
        fi
        ;;
      "## "*) enter_section "$line_number" "${line#"## "}" "${PROJECTS_SECTIONS[@]}" ;;
      "- "*)
        if [[ -z $section ]]; then
          report_error "$line_number" "project before any section"
        elif [[ ! $line =~ ^-\ ($NAME)(:\ (.+))?$ ]]; then
          report_error "$line_number" 'expected "- <name>" or "- <name>: <goal>"'
        else
          name=${BASH_REMATCH[1]}
          # A paused or done project's date is checked, not listed.
          if is_past_due "$line_number" "${BASH_REMATCH[3]}" && [[ $section == Active ]]; then
            past_due_projects+=("$line_number: $line")
          fi
        fi
        ;;
      *)
        report_error "$line_number" 'expected "## <Section>", a project, its deliverables or a blank line'
        ;;
    esac
    if [[ -z $name ]]; then
      # A project line already reported: its deliverables still have their project.
      [[ $line != "- "* ]] || project="(line $line_number)"
      continue
    fi
    project=$name
    if [[ -n ${listed[$name]:-} ]]; then
      report_error "$line_number" "$name already listed on line ${listed[$name]}"
    else
      listed[$name]=$line_number
      # A done project's home may be gone: only the others need one.
      if [[ $section != Done && ! -e $store/$name/$NOTEBOOK_MARKER ]] &&
        ! { [[ -f $store/$name.md ]] && is_project_note "$store/$name.md"; }; then
        without_home+=("$line_number: $name")
      fi
    fi
  done <"$checked_file"

  # Tasks whose deliverable was deleted or renamed: "<TODO.md>:<line>: [<tag>]".
  while IFS=$'\t' read -r tag location _; do
    [[ -n ${deliverables[$tag]:-} ]] || dangling_tasks+=("$location: [$tag]")
  done < <(list_tagged_tasks "$store")

  print_list "Past due:" "${past_due_projects[@]}"
  print_list "Neither a notebook nor a #project note in $store:" "${without_home[@]}"
  print_list "Tasks tagged with no deliverable of this file:" "${dangling_tasks[@]}"
  finish_check
}

# Lists the open tasks tagged [$1] in the TODO.md files of the store holding PROJECTS.md
# $2, one "<TODO.md>:<line>: <item>" each; the tag need not name a deliverable any more.
list_tasks() {
  local tag="$1" projects_file="$2" task_tag location item found=false
  require_managed "$projects_file" "/todo projects init"
  while IFS=$'\t' read -r task_tag location item; do
    [[ $task_tag == "$tag" ]] || continue
    echo "$location: $item"
    found=true
  done < <(list_tagged_tasks "$(dirname "$projects_file")")
  $found || echo "no open task tagged [$tag] in $(dirname "$projects_file")"
}

usage() {
  echo "usage: todo.sh init [--local|file] | check [file] | projects init|check [file]" \
    "| projects tasks <tag> [file]" >&2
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
      case ${2:-} in
        init | check) managed_file=${3:-} ;;
        tasks)
          [[ ${3:-} =~ ^$TAG$ ]] || usage
          managed_file=${4:-}
          ;;
        *) usage ;;
      esac
      [[ $managed_file != -* ]] || usage
      [[ -n $managed_file ]] || managed_file=$(default_projects_path)
      case $2 in
        init) init_file "$managed_file" "$PROJECTS_TITLE" "${PROJECTS_SECTIONS[@]}" ;;
        check) check_projects "$managed_file" ;;
        tasks) list_tasks "$3" "$managed_file" ;;
      esac
      ;;
    *) usage ;;
  esac
}

main "$@"
