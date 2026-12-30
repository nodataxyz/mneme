#!/usr/bin/env bash
# Checks memo's todo.sh (TODO.md goals, answers, due dates; the focus list), its edit hook and notes.sh
# links (a reference note's links) on fixture files in a temporary folder.
# Usage: tests/memo.sh     Prints each check; exit 1 on a failure.
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly TODO_SCRIPT="$REPO_DIR/plugins/memo/skills/todo/scripts/todo.sh"
readonly HOOK="$REPO_DIR/plugins/memo/hooks/check-todo-after-edit.sh"

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
store=$work/store
mkdir -p "$store"/{alpha,beta}
touch "$store/.folio" "$store"/{alpha,beta}/.notebook
printf '# Client X\n\n#client\n' >"$store/client-x.md"  # a reference note

failures=0
check() {  # check <description> contains|lacks|exits <expected> <actual>
  local ok=false
  case $2 in
    contains) [[ $4 == *"$3"* ]] && ok=true ;;
    lacks) [[ $4 != *"$3"* ]] && ok=true ;;
    exits) [[ $4 == "$3" ]] && ok=true ;;
  esac
  if $ok; then
    echo "ok   $1"
  else
    echo "FAIL $1: $2 '$3', got:"
    printf '%s\n' "$4" | sed 's/^/     /'
    failures=$((failures + 1))
  fi
}
# Runs todo.sh; sets output and status.
run_todo() { status=0; output=$("$TODO_SCRIPT" "$@" 2>&1) || status=$?; }

# TODO.md: goals, their tasks, due dates.
cat >"$work/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

## Desk usable by a dixie session · [[desk]] due 2020-01-01
- [ ] Ship the thing. due 2020-01-02
- [ ] Later work, due 2099-01-01.
  A detail line.

## Harvester feeds the library
- [ ] Not a deadline: due to the outage.
- [ ] Not a deadline either: the report due 2020-01-01 was late.
- [x] Done, its date gone by. due 2020-01-03.

## Other work
- [ ] A month counts from its first day. due 2020-01
TODO
run_todo check "$work/TODO.md"
check "todo: goals and due dates are not errors" exits 0 "$status"
check "todo: past due listed" contains $'Past due:\n  5: Ship the thing. due 2020-01-02' "$output"
check "todo: a goal past due listed" contains \
  $'Goals past due:\n  4: Desk usable by a dixie session · [[desk]] due 2020-01-01' "$output"
check "todo: future due not listed" lacks "Later work" "$output"
check "todo: due inside the line is text" lacks "was late" "$output"
check "todo: ticked item not past due" lacks "12: Done" "${output#*Past due:}"
check "todo: a month counts from its first day" contains "15: A month counts" "$output"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Ship due 2020-01-01 · [[ship]]' \
  '- [ ] A task.' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: a goal's date before its note link" contains $'Goals past due:\n  4: Ship' "$output"

cat >"$work/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO
- [ ] A task of no goal.

## A goal
- [ ] Its task.

## A goal
  indented detail after a heading
Plain text.
TODO
run_todo check "$work/TODO.md"
check "todo: errors exit 1" exits 1 "$status"
check "todo: a task of no goal, above the goals, is no error" lacks ":3:" "$output"
check "todo: a goal twice" contains ":8: goal already on line 5" "$output"
check "todo: detail without an item" contains ":9: indented detail without an item above it" "$output"
check "todo: plain text" contains ':10: expected "## <goal>"' "$output"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] One task.' '- [ ] ? A question?' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: a list with no goal passes" exits 0 "$status"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Upkeep' '- [ ] A task.' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: no Upkeep heading: tasks of no goal go above the goals" \
  contains ':4: no "Upkeep" heading: tasks of no goal go above the first goal' "$output"

# TODO.md: answers written by the user at the end of a question or an action.
cat >"$work/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

## A goal
- [ ] ? Keep it? Recommended: yes. → yes
- [ ] ? A question over two lines,
  answered on its last one? → no, later
- [ ] ! Open Settings → Users and add the key.
- [ ] ? An answer on the first line only? → yes
  then a detail line without one.
- [ ] ! Rotate the key. due 2020-01-01 → done
- [ ] ? Why does foo() → bar fail?
- [ ] ? Answered, then a line of spaces? → yes


## Other work
- [ ] Not a question. → no
TODO
run_todo check "$work/TODO.md"
check "answers: not errors" exits 0 "$status"
check "answers: listed, by their first line" contains \
  $'Answered, to act on and delete:\n  5: ? Keep it? Recommended: yes. → yes\n  6: ? A question over two lines,\n' "$output"
check "answers: an arrow inside the text is none" lacks "8: !" "$output"
check "answers: only on the item's last line" lacks "9: ?" "${output%%Answered on its first line*}"
check "answers: one left on the first line said" contains \
  $'Answered on its first line, to move to its last:\n  9: ? An answer on the first line only? → yes\n' "$output"
check "answers: after a due date" contains "11: ! Rotate the key." "$output"
check "answers: the due date before an answer still read" contains $'Past due:\n  11: ! Rotate the key.' "$output"
check "answers: an arrow after a parenthesis inside the text is none" lacks "12: ?" "$output"
check "answers: a line of spaces after the answer keeps it" contains "13: ? Answered, then" "$output"
check "answers: only questions and actions are answered" lacks "Not a question" "${output#*Answered}"

# An action flagged @laptop is an action like any other.
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] ! @laptop Rotate the password.' \
  '- [ ] ! @laptop Renew the key. due 2020-01-01 → done' '- [ ] ! @laptop No end' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "@laptop: only the action without an end is an error" contains $'TODO.md:6: a question or action ends with' "$output"
check "@laptop: the others are none" contains "1 format error(s)" "$output"
check "@laptop: its answer and its due date read" contains \
  $'Answered, to act on and delete:\n  5: ! @laptop Renew the key. due 2020-01-01 → done\nPast due:\n  5: ' "$output"

# A question or action an answer cannot follow: its last line ends without . ? ! or a
# due date.
# shellcheck disable=SC2016 # a backquoted path, as text
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' \
  '- [ ] ! Add the token (see todo/token.md) → done' '- [ ] ? Ends well?' '  `~/.env`' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "answers: an item an answer cannot follow is an error" contains \
  '4: a question or action ends with ".", "?", "!" or a due date' "$output"
check "answers: its last line counts" contains '5: a question or action ends with' "$output"
check "answers: an unreadable answer is not listed as one" lacks "Answered" "$output"
check "answers: such an item fails the check" exits 1 "$status"

printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] Bad. due 2026-02-30' \
  '- [ ] Bad month. due 2026-13' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: impossible date is an error" contains "4: not a date: due 2026-02-30" "$output"
check "todo: impossible month is an error" contains "5: not a date: due 2026-13" "$output"
check "todo: impossible date exits 1" exits 1 "$status"

rm "$work/TODO.md"
run_todo init "$work/TODO.md"
check "todo: init creates" contains "created" "$output"
check "todo: init writes the marker and the title only" \
  exits $'<!-- managed by /todo -->\n# TODO' "$(cat "$work/TODO.md")"
run_todo check "$work/TODO.md"
check "todo: the template passes" exits 0 "$status"

printf '%s\n' '<!-- managed by /todo -->' '# Todo' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: wrong title" contains ':2: second line must be "# TODO"' "$output"

# A long title: warned about, by line, never an error; its mark, due date and answer
# do not count.
long_title=$(printf 'x%.0s' {1..81})
cat >"$work/TODO.md" <<TODO
<!-- managed by /todo -->
# TODO

- [ ] $long_title
- [ ] ! @laptop ${long_title:1}. due 2099-01-15
- [ ] ? $long_title? → yes
- [ ] Short.
  Its detail may be long: $long_title.
- [ ] ? $long_title?
- [x] $long_title
TODO
run_todo check "$work/TODO.md"
check "titles: a long one is no error" exits 0 "$status"
check "titles: long ones listed by line, open and unanswered only" contains \
  $'moved under them: line(s) 4, 9\n' "$output"

printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] ! After the merge, look at it.' \
  '- [ ] ? After which release do we drop it?' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: a marked item waiting on a condition said, no error" contains \
  $'to unmark until it is met:\n  4: ! After the merge, look at it.' "$output"
check "todo: a question starting so is one" lacks "5: ?" "$output"
check "todo: and passes" exits 0 "$status"

# The format as debrief reads it, from the same module (lib/todo_format.py).
status=0
output=$(python3 -I -c '
import sys
from datetime import date
sys.path.insert(0, sys.argv[1])
from todo_format import Goal, parse, strip_answer
text = "\n".join([
    "<!-- managed by /todo -->", "# TODO", "", "- [ ] A task of no goal.",
    "## Ship it · [[ship]] due 2027-01-15", "- [ ] ? Keep it? Recommended: yes.",
    "  A detail. → yes", "- [x] Done.", "- [ ] ! Open Settings → Users.",
])
todo = parse(text)
assert todo.goals == [Goal(5, "Ship it · [[ship]] due 2027-01-15", "Ship it", date(2027, 1, 15))], todo
items = todo.open_items()
assert [(i.goal, i.line) for i in items] == [("", 4), ("Ship it", 6), ("Ship it", 9)]
assert items[1].text == "? Keep it? Recommended: yes. A detail. → yes"
assert items[1].is_answered() and not items[1].is_on_user() and items[2].is_on_user()
assert strip_answer("? Keep it? Recommended: yes. → yes") == "? Keep it? Recommended: yes."
assert strip_answer("! Open Settings → Users.") == "! Open Settings → Users."
assert parse("no marker").items == []
marked = parse("\n".join([
    "<!-- managed by /todo -->", "# TODO", "- [ ] ! @laptop Rotate the key. due 2027-01-15",
    "- [ ] ? Keep it? Recommended: yes. → no, drop",
    "- [ ] Once #1 is merged, tag it.", "- [ ] After the tag, say so.", "- [ ] Oncey.", "- [x] ! Did it.",
    "- [ ] ! Ask.", "  Why. → done",
])).items
assert [i.name for i in marked[:3]] == ["Rotate the key", "Keep it? Recommended: yes", "Once #1 is merged, tag it"]
assert [i.is_ready() for i in marked] == [False, False, False, False, True, False, False]
assert marked[0].is_action() and not marked[1].is_action()
assert marked[0].due_day == date(2027, 1, 15)
assert [i.is_on_claude() for i in marked] == [False, True, False, False, True, True, True]
assert [i.answer for i in marked] == ["", "no, drop", "", "", "", "", "done"]
steps = parse("\n".join([
    "<!-- managed by /todo -->", "# TODO", "- [ ] One.", "  Next: a.", "- [ ] Two.", "  Next: b.", "  Next: c.",
]))
assert steps.errors == [(7, "a second next step for this task")], steps.errors
odd = parse("\n".join([
    "<!-- managed by /todo -->", "# TODO", "## A", "- [ ] x.", "## B ", "- [ ] ? y? ",
    "## C  ·  [[c]] due 2027-01-15", "- [ ] z\u2028pasted.",
]))
assert [(i.goal, i.title) for i in odd.items] == [("A", "x."), ("B", "? y?"), ("C", "z\u2028pasted.")], odd
assert [(goal.name, goal.due) for goal in odd.goals] == [("A", None), ("B", None), ("C", date(2027, 1, 15))], odd.goals
assert [line for line, _ in odd.errors] == [5], odd.errors
' "$REPO_DIR/plugins/memo/lib" 2>&1) || status=$?
check "format: goals, items and their detail, answers, as debrief reads them" exits 0 "$status"
printf '<!-- managed by /todo -->\n# TODO\n\n- [ ] Caf\xe9.\n' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "format: a file not in UTF-8 is not read, no format error" exits 2 "$status"
check "format: said in one line" contains "TODO.md: not read: " "$output"
printf '<!-- managed by /todo -->\n# TODO\n\n- [ ] A pasted\u2028separator.\n- [ ] Next.\n' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "format: a line separator inside an item is no line" exits 0 "$status"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] Plain. → no' '- [x] ? Done? → yes' \
  '## Ship it · [[ship]] due 2027-01-15' '## Ship it' '## due 2027-01-01' '## Upkeep due 2027-02-01' \
  '## B due 2026-02-30 ' '## ' '- [ ] Of no goal.' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "goals: one name twice, whatever its note or date" contains ":7: goal already on line 6" "$output"
check "goals: a heading needs a name" contains ":8: a goal's heading starts with its name" "$output"
check "goals: Upkeep refused with a date too" contains ':9: no "Upkeep" heading' "$output"
check "goals: a badly spaced heading still checked" contains ":10: not a date: due 2026-02-30" "$output"
check "goals: and said" contains ':10: expected "## <goal>"' "$output"
check "goals: an empty heading said" contains ':11: expected "## <goal>"' "$output"
check "answers: only on a question or action, open" lacks "Answered" "$output"
run_todo check --local
check "cli: check takes no --local" exits 64 "$status"
run_todo init --locl
check "cli: an unknown option is no file name" exits 64 "$status"
printf '<!-- managed by /todo -->\r\n# TODO\r\n\r\n## A goal\r\n- [ ] ? Asked? \xe2\x86\x92 yes\r\n' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "format: a file with CRLF line ends reads as one with LF" exits 0 "$status"
check "format: its answer still read" contains $'Answered, to act on and delete:\n  5: ? Asked? \xe2\x86\x92 yes' "$output"

# Where stores, clones and notebooks are (lib/places.py), in a private HOME.
places_home=$work/places-home
for folder in src/GitHub/o/r GitHub/o/r src/GitHub/o/local GitHub/o/both scratch/o/x tmp/o/y \
  .hidden/o/z src/GitHub/.o/w; do
  mkdir -p "$places_home/$folder/.git"
done
mkdir -p "$places_home/src/GitHub/o/tree" && echo 'gitdir: elsewhere' >"$places_home/src/GitHub/o/tree/.git"
ln -s "$places_home/src/GitHub/o/r" "$places_home/GitHub/o/link"
ln -s "$places_home/src/GitHub/o/r" "$places_home/src/GitHub/o/alias" # sorts before r
# One name on two hosts, and a ~/src clone linked from elsewhere beside an old copy.
mkdir -p "$places_home/src/Codeberg/o/mirror/.git" "$places_home/src/GitHub/o/mirror/.git" \
  "$work/far/.git" "$places_home/GitHub/o/far/.git"
ln -s "$work/far" "$places_home/src/GitHub/o/far"
# A ~/src link to a ~/<host> clone, named otherwise; a name differing in case only;
# a ~/src clone beside a ~/src link to its ~/<host> copy.
ln -s "$places_home/GitHub/o/both" "$places_home/src/GitHub/o/aaa"
mkdir -p "$places_home/GitHub/o/Local/.git" "$places_home/src/GitHub/o/twin/.git" \
  "$places_home/GitHub/o/twin/.git" "$places_home/notes/o/notebooks/Mirror"
touch "$places_home/notes/o/notebooks/Mirror/.notebook"
ln -s "$places_home/GitHub/o/twin" "$places_home/src/GitHub/o/a-twin"
# A ~/<host> clone linked into ~/src, beside another host's clone of that name.
mkdir -p "$places_home/GitHub/o/x/.git" "$places_home/Codeberg/o/x/.git"
ln -s "$places_home/GitHub/o/x" "$places_home/src/GitHub/o/x"
mkdir -p "$places_home/src/GitHub/o/nested/n/.git" # below a folder that is no clone
mkdir -p "$places_home/notes/o/notebooks/both" "$places_home/tmp/o/notebooks" \
  "$places_home/src/GitHub/o/local/notes" "$places_home/GitHub/o/both/notes"
touch "$places_home/notes/o/notebooks/.folio" "$places_home/tmp/o/notebooks/.folio" \
  "$places_home/notes/o/notebooks/both/.notebook" "$places_home/src/GitHub/o/local/notes/.notebook" \
  "$places_home/GitHub/o/both/notes/.notebook" "$places_home/notes/o/notebooks/local.md"
status=0
output=$(HOME=$places_home python3 -I -c '
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from places import Notebook, find_owner, find_repositories, find_stores
home = Path.home()
def named(paths):
    return [str(path.relative_to(home)) for path in paths]
stores = find_stores()
assert {o: named(s) for o, s in stores.items()} == {"o": ["notes/o/notebooks"]}, stores
counted, strays = find_repositories("o")
assert {k: str(v.relative_to(home)) for k, v in counted.items()} == {
    "o/mirror": "src/Codeberg/o/mirror", "o/far": "src/GitHub/o/far",
    "o/local": "src/GitHub/o/local", "o/r": "src/GitHub/o/r", "o/twin": "src/GitHub/o/twin",
    "o/both": "GitHub/o/both", "o/x": "GitHub/o/x", "o/Local": "GitHub/o/Local"}, counted
assert [named(pair) for pair in strays] == [
    ["src/GitHub/o/mirror", "src/Codeberg/o/mirror"], ["GitHub/o/twin", "src/GitHub/o/twin"],
    ["Codeberg/o/x", "GitHub/o/x"],
    ["GitHub/o/far", "src/GitHub/o/far"], ["GitHub/o/r", "src/GitHub/o/r"]], strays
found = find_owner("o")
assert named(found.stores) == ["notes/o/notebooks"], found.stores
assert {n: str(c.relative_to(home)) for n, c in found.clones.items()} == {
    "mirror": "src/Codeberg/o/mirror", "far": "src/GitHub/o/far", "local": "src/GitHub/o/local",
    "r": "src/GitHub/o/r", "twin": "src/GitHub/o/twin", "both": "GitHub/o/both",
    "x": "GitHub/o/x", "Local": "GitHub/o/Local"}, found.clones
assert found.notebooks == {
    "Mirror": Notebook(home / "notes/o/notebooks/Mirror", None, False),
    "both": Notebook(home / "notes/o/notebooks/both", home / "GitHub/o/both", False),
    "local": Notebook(home / "src/GitHub/o/local/notes", home / "src/GitHub/o/local", True),
}, found.notebooks
sys.path.insert(0, sys.argv[2])
from name_trigger import index_owner
names, _ = index_owner("o")
assert names["local"].notebook == home / "src/GitHub/o/local/notes", names["local"]
assert find_repositories("o*") == ({}, []) and find_stores("*") == {}, "an owner is no pattern"
assert find_repositories("o/nested") == ({}, []), "an owner is one folder"
assert find_repositories("O") == ({}, []), "an owner as its folder writes it"
assert names["r"].clone == home / "src/GitHub/o/r", names["r"]
assert names["mirror"].clone == home / "src/Codeberg/o/mirror", names["mirror"]
' "$REPO_DIR/plugins/memo/lib" "$REPO_DIR/plugins/memo/hooks" 2>&1) || status=$?
check "places: ~/tmp, ~/scratch, hidden folders, worktrees and links to a clone left out; ~/src first, then by host; notebooks before root notes; owners and names as written" \
  exits 0 "$status"

# The focus list: <owner>/<name> lines, the user's order, in a private HOME.
focus_home=$work/focus-home
mkdir -p "$focus_home/.config/mneme"
focus() { status=0; output=$(HOME=$focus_home "$TODO_SCRIPT" focus "$@" 2>&1) || status=$?; }
focus check
check "focus: no list yet exits 2" exits 2 "$status"
check "focus: no list yet says how to make one" contains "Create it: /todo focus" "$output"
printf '%s\n' '# My order' 'acme/alpha' 'acme/docs  ' '' 'acme/ghost' >"$focus_home/.config/mneme/focus"
focus check
check "focus: a valid list passes" exits 0 "$status"
check "focus: a line naming no project is no format error: /debrief says it" \
  lacks "ghost" "$output"
printf '%s\n' 'acme/alpha' 'alpha' 'acme/alpha' >"$work/focus-bad"
focus check "$work/focus-bad"
check "focus: errors exit 1" exits 1 "$status"
check "focus: a line not <owner>/<name>" contains ':2: expected "<owner>/<name>"' "$output"
check "focus: a project twice" contains ":3: acme/alpha already listed on line 1" "$output"
focus list
check "focus: an unknown subcommand is usage" exits 64 "$status"
focus check --local
check "focus: an option is usage, not a file" exits 64 "$status"

# notes.sh links: a reference note's links at a store's root, repeated TODO.md or not.
readonly NOTES_SCRIPT="$REPO_DIR/plugins/memo/skills/note/scripts/notes.sh"
printf '# A\n\nSee [[client-x]].\n' >"$store/alpha/note-a.md"
printf '# Ref\n\n#client\n\n[[note-a]] [[TODO]] [[missing]]\n' >"$store/ref.md"
touch "$store/alpha/TODO.md" "$store/beta/TODO.md"
status=0; output=$("$NOTES_SCRIPT" links "$store/ref.md" 2>&1) || status=$?
check "links: broken or ambiguous fail" exits 1 "$status"
check "links: the broken one listed" contains "[[missing]] -> (broken)" "$output"
check "links: the ambiguous one listed" contains "[[TODO]] ->" "$output"
check "links: a resolved one not listed" lacks "note-a" "$output"
printf '# Ref\n\n#client\n\n[[note-a]]\n' >"$store/ref.md"
status=0; output=$("$NOTES_SCRIPT" links "$store/ref.md" 2>&1) || status=$?
check "links: all resolved pass" exits 0 "$status"
status=0; output=$("$NOTES_SCRIPT" links "$store/alpha/note-a.md" 2>&1) || status=$?
check "links: a note inside a notebook is refused" contains "not a note at a store's root" "$output"
check "links: refused with exit 2" exits 2 "$status"
status=0; output=$("$NOTES_SCRIPT" links "$work/no/such/ref.md" 2>&1) || status=$?
check "links: a missing path is refused, not broken links" exits 2 "$status"
status=0; "$NOTES_SCRIPT" links >/dev/null 2>&1 || status=$?
check "links: no argument is a usage error" exits 64 "$status"
mkdir -p "$work/bin" && ln -sf "$(command -v bash)" "$work/bin/bash"  # bash, no wkref
status=0; output=$(PATH=$work/bin bash "$NOTES_SCRIPT" links "$store/ref.md" 2>&1) || status=$?
check "links: no wkref, exit 2" exits 2 "$status"
check "links: no wkref, said so" contains "wkref is not installed" "$output"
status=0; "$NOTES_SCRIPT" init --locl >/dev/null 2>&1 || status=$?
check "notes: a mistyped init option is a usage error" exits 64 "$status"
rm "$store/ref.md" "$store/alpha/note-a.md"
# notes.sh list: the notes, not the notebook's entry (index.md) nor its TODO.md.
mkdir -p "$work/listed/notes" && touch "$work/listed/notes/.notebook" "$work/listed/notes/TODO.md"
printf '# listed\n\n- [[TODO]]: its tasks.\n' >"$work/listed/notes/index.md"
printf -- '---\ncreated: 2020-01-01\n---\n# Old\n' >"$work/listed/notes/old.md"
output=$(cd "$work/listed" && "$NOTES_SCRIPT" list 2>&1) || true
check "list: a note listed, stale" contains $'old.md\t2020-01-01\t' "$output"
check "list: index.md not listed" lacks "index.md" "$output"
check "list: TODO.md not listed" lacks "TODO.md" "$output"

# The hook: the focus list's and TODO.md's errors go back to Claude, other files are
# ignored.
hook() {  # hook <edited file>, in $hook_home (default: the focus list's HOME)
  status=0
  output=$(jq -n --arg file "$1" '{tool_input: {file_path: $file}}' \
    | HOME=${hook_home:-$focus_home} CLAUDE_PLUGIN_ROOT="$REPO_DIR/plugins/memo" "$HOOK" 2>&1) ||
    status=$?
}
echo 'acme/alpha' >>"$focus_home/.config/mneme/focus"
hook "$focus_home/.config/mneme/focus"
check "hook: the focus list's errors exit 2" exits 2 "$status"
check "hook: the focus list's errors shown" contains "already listed" "$output"
hook "$work/focus-bad"
check "hook: another file named focus ignored" exits 0 "$status"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' 'Plain text.' >"$work/TODO.md"
hook "$work/TODO.md"
check "hook: TODO.md errors exit 2" exits 2 "$status"
hook "$work/README.md"
check "hook: other files ignored" exits 0 "$status"

# The due-date calendar (todo.sh ics), in a private HOME: one owner's store, two
# projects, the second in the focus list.
calendar_home=$work/calendar-home
calendar_store=$calendar_home/notes/acme/notebooks
mkdir -p "$calendar_store/alpha" "$calendar_store/beta" "$calendar_home/.config/mneme"
touch "$calendar_store/.folio" "$calendar_store/alpha/.notebook" "$calendar_store/beta/.notebook"
echo 'acme/beta' >"$calendar_home/.config/mneme/focus"
calendar_goal='A goal whose heading runs well past seventy-five octets, with accents: éèêë àâ ïî ôö'
write_alpha() {  # $1: the first task's due day
  printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' \
    "- [ ] Ship the deck, with a comma; and a semicolon. due $1" \
    '- [ ] Monthly only. due 2027-02' \
    '- [x] Ticked. due 2027-01-10' \
    '- [ ] ? Keep it? due 2027-01-11 → yes' \
    '- [ ] ? Not answered yet? due 2027-01-12' \
    '- [ ] ! @laptop Rotate the password. due 2027-01-13' \
    '- [ ] No date.' '' \
    "## $calendar_goal · [[note]] due 2027-03-01" \
    '- [ ] A task of the goal.' >"$calendar_store/alpha/TODO.md"
}
write_alpha 2027-01-15
# One text twice, at two dates; a control character pasted in a line.
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] Beta task. due 2027-01-20' \
  '- [ ] Pay the invoice. due 2027-01-31' '- [ ] Pay the invoice. due 2027-02-28' \
  $'- [ ] Form\x0cfeed. due 2027-01-25' >"$calendar_store/beta/TODO.md"
calendar=$calendar_home/.local/share/mneme/due.ics
# Unfolds the calendar and prints its events as "<start> <summary>" lines, after
# checking every line ends in CRLF and holds 75 octets at most.
read_events() {
  python3 -I -c '
import sys
data = open(sys.argv[1], "rb").read()
assert data.endswith(b"\r\n"), "the last line ends in CRLF"
lines = data[:-2].split(b"\r\n")
assert all(b"\n" not in line and b"\r" not in line for line in lines), "CRLF only"
assert max(len(line) for line in lines) <= 75, max(len(line) for line in lines)
text = data.replace(b"\r\n ", b"").decode()
event = {}
for line in text.split("\r\n"):
    name, _, value = line.partition(":")
    if name == "BEGIN" and value == "VEVENT":
        event = {}
    elif name == "END" and value == "VEVENT":
        print(event["DTSTART;VALUE=DATE"], event["DTEND;VALUE=DATE"], event["UID"],
              event["SUMMARY"], event["DESCRIPTION"], sep="\t")
    else:
        event[name] = value
' "$calendar"
}
HOME=$calendar_home DEBRIEF_OWNERS=acme run_todo ics
check "ics: written" exits 0 "$status"
check "ics: says how many due dates" contains "due.ics: 8 due date(s)" "$output"
check "ics: mode 600" exits 600 "$(stat -c %a "$calendar")"
status=0
events=$(read_events 2>&1) || status=$?
check "ics: CRLF lines, folded at 75 octets" exits 0 "$status"
summaries=$(cut -f1,4 <<<"$events")
check "ics: days only, open and unanswered, goals too, by day; the focus rank first" \
  exits "$(printf '%s\t%s\n' \
    20270112 '[acme/alpha] ? Not answered yet?' \
    20270113 '[acme/alpha] ! @laptop Rotate the password' \
    20270115 '[acme/alpha] Ship the deck\, with a comma\; and a semicolon' \
    20270120 '#1 [acme/beta] Beta task' \
    20270125 '#1 [acme/beta] Formfeed' \
    20270131 '#1 [acme/beta] Pay the invoice' \
    20270228 '#1 [acme/beta] Pay the invoice' \
    20270301 "[acme/alpha] ${calendar_goal//,/\\,}")" "$summaries"
check "ics: an all-day event ends the next day" contains $'20270115\t20270116\t' "$events"
check "ics: the description is the TODO.md" contains $'\t'"$calendar_store/alpha/TODO.md" "$events"
uids=$(cut -f3 <<<"$events" | sort)
HOME=$calendar_home DEBRIEF_OWNERS=acme run_todo ics
check "ics: a rerun keeps every UID" exits "0 $uids" "$status $(read_events | cut -f3 | sort)"
write_alpha 2027-01-16
HOME=$calendar_home DEBRIEF_OWNERS=acme run_todo ics
check "ics: rewritten after a new date" exits 0 "$status"
moved=$'\n'"$(read_events)"
check "ics: a new date moves the event" contains $'\n20270116\t' "$moved"
check "ics: none left at the former date" lacks $'\n20270115\t' "$moved"
HOME=$calendar_home DEBRIEF_OWNERS='acme acme' run_todo ics
check "ics: an owner named twice read once" contains "due.ics: 8 due date(s)" "$output"
sed -i 's/^- \[ \] Pay the invoice. due 2027-01-31$/- [x] Pay the invoice. due 2027-01-31/' \
  "$calendar_store/beta/TODO.md"
HOME=$calendar_home DEBRIEF_OWNERS=acme run_todo ics
check "ics: a ticked task's event goes, the same text's other date stays" \
  exits "0 1" "$(grep -c $'^20270131\t' <<<"$(read_events)") $(grep -c $'^20270228\t' <<<"$(read_events)")"
printf '%s\n' acme/gone acme/beta acme/beta acme/alpha >"$calendar_home/.config/mneme/focus"
HOME=$calendar_home DEBRIEF_OWNERS=acme run_todo ics
check "ics: the rank counts each project once, a line naming none not at all" \
  contains $'\t#2 [acme/alpha] ' "$(read_events)"
# A goal named twice (a format error, still read), a task twice on one day.
printf '%s\n' '- [ ] Call back. due 2027-02-01' '- [ ] Call back. due 2027-02-01' \
  '- [ ] Move v2. → v3 config. due 2027-02-02' '' \
  '## Launch due 2027-03-05' '## Launch due 2027-04-05 · [[launch]]' '## Someday due 2027-06' \
  >>"$calendar_store/beta/TODO.md"
HOME=$calendar_home DEBRIEF_OWNERS=acme run_todo ics
launches=$(read_events | grep $'\t#1 \[acme/beta\] Launch\t' | cut -f1,3)
check "ics: a goal named twice, its date before its note: both events" \
  exits $'20270305\n20270405' "$(cut -f1 <<<"$launches")"
check "ics: a goal due in a month only, no event" lacks "Someday" "$(read_events)"
check "ics: an arrow inside a dated task's text" \
  contains $'\t#1 [acme/beta] Move v2. → v3 config\t' "$(read_events)"
events=$(read_events)
check "ics: a task twice on one day, two events" \
  exits 2 "$(grep -c $'^20270201\t.*Call back' <<<"$events")"
check "ics: every UID unique, twins included" \
  exits "$(wc -l <<<"$events")" "$(cut -f3 <<<"$events" | sort -u | wc -l)"
echo 'acme/beta' >"$calendar_home/.config/mneme/focus"
HOME=$calendar_home DEBRIEF_OWNERS='' run_todo ics
check "ics: not set up without DEBRIEF_OWNERS" exits 3 "$status"
check "ics: says so" contains "DEBRIEF_OWNERS is not set" "$output"
HOME=$calendar_home run_todo ics -x
check "ics: an option is usage" exits 64 "$status"
HOME=$calendar_home run_todo ics a b
check "ics: two files are usage" exits 64 "$status"
rm "$calendar"
write_alpha 2027-01-17
hook_home=$calendar_home DEBRIEF_OWNERS=acme hook "$calendar_store/alpha/TODO.md"
check "hook: an edited TODO.md passes" exits 0 "$status"
check "hook: and rewrites the calendar" contains $'\n20270117\t' $'\n'"$(read_events)"
hook_home=$calendar_home DEBRIEF_OWNERS='' hook "$calendar_store/alpha/TODO.md"
check "hook: a calendar not set up says nothing" exits "0:" "$status:$output"
printf '# TODO\n\n- [ ] Beta task. due 2027-01-20\n' >"$calendar_store/beta/TODO.md"
hook_home=$calendar_home DEBRIEF_OWNERS=acme hook "$calendar_store/beta/TODO.md"
check "hook: a TODO.md no longer managed passes" exits 0 "$status"
check "hook: and its events go" lacks "acme/beta" "$(read_events)"
printf '\xff\n' >"$calendar_home/.config/mneme/focus"
HOME=$calendar_home DEBRIEF_OWNERS=acme run_todo ics
check "ics: a focus list not read, no rank" exits 0 "$status"

# The name trigger: a message naming a notebook gets a pointer line, in a private HOME.
readonly TRIGGER="$REPO_DIR/plugins/memo/hooks/name_trigger.py"
trigger_home=$work/home
for owner in acme client agent; do
  mkdir -p "$trigger_home/notes/$owner/notebooks"
  touch "$trigger_home/notes/$owner/notebooks/.folio"
done
acme=$trigger_home/notes/acme/notebooks
mkdir -p "$acme/finn" "$acme/library" "$trigger_home/notes/client/notebooks/secret-project" \
  "$trigger_home/ops" "$trigger_home/src/GitHub/acme/library" "$trigger_home/src/GitHub/other/tool" \
  "$trigger_home/src/GitHub/acme/relay-console/.git" "$trigger_home/GitHub/acme/finn/.git" \
  "$trigger_home/src/GitHub/acme/docsrepo/.git" "$trigger_home/src/GitHub/acme/docsrepo/notes"
touch "$trigger_home/src/GitHub/acme/docsrepo/notes/.notebook"
printf '# docsrepo\n\naliases: the handbook\n' >"$trigger_home/src/GitHub/acme/docsrepo/notes/index.md"
mkdir -p "$acme/.git"  # a store is a git clone too, no project's
mkdir -p "$trigger_home/GitHub/other/app/.git" "$trigger_home/src/GitHub/acme/go-tools/.git" \
  "$trigger_home/notes/client/notebooks/work"
printf '# Secret project\n' >"$trigger_home/notes/agent/notebooks/secret-project.md"
touch "$acme/finn/.notebook" "$acme/finn/TODO.md" "$acme/library/.notebook" \
  "$trigger_home/notes/client/notebooks/secret-project/.notebook"
printf '# Library\n\naliases: the desk, card index\n' >"$acme/library/index.md"
printf '# Tailnet\n\naliases: VPN\n\nDevices and ACLs.\n' >"$acme/tailnet.md"
printf '# Client X\n\n#client\n' >"$trigger_home/notes/client/notebooks/client-x.md"
printf '# Machine\n\nThis host.\n' >"$trigger_home/notes/agent/notebooks/machine.md"
# Runs the trigger: trigger <session> <folder under HOME> <message>; sets output, status.
trigger() {
  status=0
  output=$(jq -n --arg session "$1" --arg cwd "$trigger_home/$2" --arg prompt "$3" \
    '{session_id: $session, cwd: $cwd, prompt: $prompt}' \
    | HOME=$trigger_home MNEME_AGENT_OWNER=agent "$TRIGGER" 2>&1) || status=$?
}
trigger s1 ops "Relay finn, please."
check "trigger: a project named, from ~/ops" contains \
  "- finn: acme's project, its notebook ~/notes/acme/notebooks/finn (start with ~/notes/acme/notebooks/finn/TODO.md)" "$output"
check "trigger: a project's clone beside its notebook" contains \
  "; its clone ~/GitHub/acme/finn (README.md)" "$output"
trigger s6 ops "Brief it through relay, please."
check "trigger: a word matches the names it starts before a hyphen" contains \
  "- relay-console: acme's project, its clone ~/src/GitHub/acme/relay-console (README.md)" "$output"
trigger s6 ops "And relay-console itself?"
check "trigger: a prefix match counts as seen" exits "" "$output"
trigger s1 ops "And finn again?"
check "trigger: once per session" exits "" "$output"
trigger s1 ops "Is the VPN up for the desk?"
check "trigger: an alias of a note" contains "- vpn: acme's note, ~/notes/acme/notebooks/tailnet.md" "$output"
check "trigger: an alias of a project, its index first" contains \
  "(start with ~/notes/acme/notebooks/library/index.md)" "$output"
trigger s1 ops "And the tailnet?"
check "trigger: once per session, by whatever name" exits "" "$output"
trigger s8 ops "Sync the notebooks."
check "trigger: a notebook store is no project" exits "" "$output"
trigger s1 ops "finnish the deskwork, librarian"
check "trigger: whole words only" exits "" "$output"
trigger s2 src/GitHub/acme/library "The library and the desk, then client-x and secret-project."
check "trigger: never the session's own project" lacks "library" "$output"
check "trigger: another owner's names left out" lacks "client" "$output"
trigger s3 src/GitHub/acme/library "Check the machine."
check "trigger: the agent's own notes in every session" contains "- machine: agent's note" "$output"
trigger s4 src/GitHub/other/tool "About client-x and finn."
check "trigger: a clone of an owner with no store matches its own only" \
  exits "" "$output"
trigger s9 GitHub/other/app "About client-x and finn."
check "trigger: a clone beside the stores, owner with no store, matches its own only" \
  exits "" "$output"
mkdir -p "$trigger_home/.local/share/tool/.git" "$trigger_home/src/GitHub/acme/.github/.git" \
  "$trigger_home/GitHub/other/app-fix"
echo "gitdir: $trigger_home/GitHub/other/app/.git/worktrees/app-fix" >"$trigger_home/GitHub/other/app-fix/.git"
trigger s13 ops "Update .github, please."
check "trigger: a repository named with a dot" contains "- .github: acme's project" "$output"
trigger s15 ops "Fix the job in .github/workflows/ci.yml."
check "trigger: a dot-named folder in a path is no name" exits "" "$output"
mkdir -p "$trigger_home/tmp/review/app/.git"
trigger s16 tmp/review/app "About client-x."
check "trigger: a repository outside the host folders is no owner's: every store" \
  contains "- client-x: client's note" "$output"
trigger s14 GitHub/other/app-fix "About client-x and finn."
check "trigger: a worktree beside the stores, owner with no store, matches its own only" \
  exits "" "$output"
trigger s12 .local/share/tool "About client-x."
check "trigger: a repository in a hidden folder is no owner's: every store" \
  contains "- client-x: client's note" "$output"
mkdir -p "$trigger_home/scratch/acme/data"
trigger s17 scratch/acme/data "About client-x."
check "trigger: a scratch topic named like an owner is no owner's: every store" \
  contains "- client-x: client's note" "$output"
trigger s18 ops "Edit plugins/finn/hooks, relay-console/src, tests/finn.sh and docs/relay.md."
check "trigger: a path's part is no name" exits "" "$output"
trigger s23 ops "Review the pull request of acme/finn."
check "trigger: a slug's name is a name" contains "- finn: acme's project" "$output"
mkdir -p "$trigger_home/ops/client"
trigger s24 ops/client "About finn."
check "trigger: a folder named like an owner outside its hosts is no owner's: every store" \
  contains "- finn: acme's project" "$output"
mkdir -p "$trigger_home/src/GitHub/acme" "$trigger_home/tmp/acme/notebooks/x"
mkdir -p "$trigger_home/tmp/acme/notebooks/copyonly"
touch "$trigger_home/tmp/acme/notebooks/.folio" "$trigger_home/tmp/acme/notebooks/copyonly/.notebook"
trigger s25 ops "Only the copy has copyonly."
check "trigger: a store's copy in ~/tmp is no store" exits "" "$output"
trigger s20 src/GitHub/acme "About client-x."
check "trigger: an owner's own folder is its" exits "" "$output"
trigger s21 tmp/acme/notebooks/x "About client-x."
check "trigger: a store's copy in ~/tmp is no owner's: every store" \
  contains "- client-x: client's note" "$output"
mkdir -p "$trigger_home/src/GitHub/client/proposal"
trigger s22 src/GitHub/client/proposal "About finn."
check "trigger: an owner with a store and no clone yet keeps its folder" exits "" "$output"
trigger s10 notes/client/notebooks/work "Back to secret-project."
check "trigger: the session's owner wins a name over the agent's" contains \
  "- secret-project: client's project" "$output"
trigger s11 ops "Shall we go now?"
check "trigger: a short part before a hyphen is no name" exits "" "$output"
trigger s7 ops "What is left in docsrepo?"
check "trigger: a clone's local notebook" contains \
  "- docsrepo: acme's project, its notebook ~/src/GitHub/acme/docsrepo/notes" "$output"
trigger s13 ops "Is the handbook current?"
check "trigger: an alias in a clone's local notebook" contains \
  "- the handbook: acme's project, its notebook ~/src/GitHub/acme/docsrepo/notes" "$output"
trigger s5 ops "finn, library, tailnet, client-x and machine."
check "trigger: at most three pointers" exits 3 "$(jq -r .hookSpecificOutput.additionalContext <<<"$output" | grep -c '^- ')"
check "trigger: the JSON Claude Code reads" contains '"hookEventName": "UserPromptSubmit"' "$output"
# A session's own notebook, told at its start (own_notebook.py), found by folio.
own_notebook() {  # own_notebook <session> <folder under HOME>; sets output, status
  status=0
  output=$(jq -n --arg session "$1" --arg cwd "$trigger_home/$2" \
    '{session_id: $session, cwd: $cwd, source: "startup"}' \
    | HOME=$trigger_home "$REPO_DIR/plugins/memo/hooks/own_notebook.py" 2>&1) || status=$?
}
own_notebook s30 src/GitHub/acme/library
check "own notebook: told at the start, its index first" contains \
  '"additionalContext": "This project'"'"'s notebook ~/notes/acme/notebooks/library (start with ~/notes/acme/notebooks/library/index.md)' "$output"
check "own notebook: the JSON Claude Code reads" contains '"hookEventName": "SessionStart"' "$output"
mkdir -p "$trigger_home/src/GitHub/acme/finn"
own_notebook s31 src/GitHub/acme/finn
check "own notebook: no index, its TODO.md" contains "(start with ~/notes/acme/notebooks/finn/TODO.md)" "$output"
trigger s31 ops "And finn?"
check "own notebook: not pointed to again by its name" exits "" "$output"
own_notebook s32 ops
check "own notebook: a folder with none adds nothing" exits "0:" "$status:$output"
own_notebook s33 no/such/folder
check "own notebook: a folder gone adds nothing and never fails" exits "0:" "$status:$output"
# A home in the layout beside the code only, no ~/src.
main_home=$trigger_home
trigger_home=$work/home-beside
mkdir -p "$trigger_home/notes/client/notebooks" "$trigger_home/GitHub/other/app/.git"
touch "$trigger_home/notes/client/notebooks/.folio"
printf '# Client X\n' >"$trigger_home/notes/client/notebooks/client-x.md"
trigger s19 GitHub/other/app "About client-x."
check "trigger: without ~/src, a clone of an owner with no store matches its own only" \
  exits "" "$output"
# A sandbox's HOME: ~/src and ~/notes link to another home's.
trigger_home=$work/home-linked
mkdir -p "$trigger_home"
ln -s "$main_home/src" "$trigger_home/src"
ln -s "$main_home/notes" "$trigger_home/notes"
trigger s26 src/GitHub/acme/library "About client-x."
check "trigger: in a sandbox, a clone through a link is its owner's" exits "" "$output"
trigger_home=$main_home
trigger 'bad/id' ops "finn"
check "trigger: a session id unfit for a file name adds nothing" exits "" "$output"
status=0
output=$(echo 'not json' | HOME=$trigger_home "$TRIGGER" 2>&1) || status=$?
check "trigger: a broken event adds nothing and never fails" exits 0 "$status"

((failures == 0)) || { echo "$failures check(s) failed"; exit 1; }
echo "all checks passed"
