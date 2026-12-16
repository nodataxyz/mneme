#!/usr/bin/env bash
# Checks memo's todo.sh (TODO.md due dates, PROJECTS.md), its edit hook and notes.sh
# links (a reference note's links) on fixture files in a temporary folder.
# Usage: tests/memo.sh     Prints each check; exit 1 on a failure.
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly TODO_SCRIPT="$REPO_DIR/plugins/memo/skills/todo/scripts/todo.sh"
readonly HOOK="$REPO_DIR/plugins/memo/hooks/check-todo-after-edit.sh"

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
store=$work/store
mkdir -p "$store"/{alpha,beta,gamma,unlisted}
touch "$store/.folio" "$store"/{alpha,beta,gamma,unlisted}/.notebook
printf '# Client X\n\n#project #client\n' >"$store/client-x.md"  # a project, no folder
printf '# A method\n\n#method\n\nIt may become a #project later.\n' >"$store/a-method.md"
printf '# Client Y\n\n#client\n' >"$store/client-y.md"  # reference, not a project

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

# TODO.md: due dates.
cat >"$work/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

## Now
- [ ] Ship the thing. due 2020-01-02

## Next
- [ ] Later work, due 2099-01-01.
- [ ] Not a deadline: due to the outage.
- [ ] Not a deadline either: the report due 2020-01-01 was late.
- [x] Done, its date gone by. due 2020-01-03.
TODO
run_todo check "$work/TODO.md"
check "todo: due dates are not errors" exits 0 "$status"
check "todo: past due listed" contains $'Past due:\n  5: Ship the thing. due 2020-01-02' "$output"
check "todo: future due not listed" lacks "Later work" "$output"
check "todo: due inside the line is text" lacks "was late" "$output"
check "todo: ticked item not past due" lacks "11: Done" "${output#*Past due:}"

# TODO.md: answers written by the user at the end of a You item.
cat >"$work/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

## You
- [ ] ? Keep it? Recommended: yes. → yes
- [ ] ? A question over two lines,
  answered on its last one? → no, later
- [ ] ! Open Settings → Users and add the key.
- [ ] ? An answer on the first line only? → yes
  then a detail line without one.
- [ ] ! Rotate the key. due 2020-01-01 → done
- [ ] ? Why does foo() → bar fail?
- [ ] ? Answered, then a line of spaces? → yes
  

## Next
- [ ] Not a You item. → no
TODO
run_todo check "$work/TODO.md"
check "answers: not errors" exits 0 "$status"
check "answers: listed, by their first line" contains \
  $'Answered, to act on and delete:\n  5: ? Keep it? Recommended: yes. → yes\n  6: ? A question over two lines,\n' "$output"
check "answers: an arrow inside the text is none" lacks "8: !" "$output"
check "answers: only on the item's last line" lacks "9: ?" "$output"
check "answers: after a due date" contains "11: ! Rotate the key." "$output"
check "answers: the due date before an answer still read" contains $'Past due:\n  11: ! Rotate the key.' "$output"
check "answers: an arrow after a parenthesis inside the text is none" lacks "12: ?" "$output"
check "answers: a line of spaces after the answer keeps it" contains "13: ? Answered, then" "$output"
check "answers: only You items are answered" lacks "Not a You item" "${output#*Answered}"

# A You item an answer cannot follow: its last line ends without . ? ! or a due date.
# shellcheck disable=SC2016 # a backquoted path, as text
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## You' \
  '- [ ] ! Add the token (see todo/token.md) → done' '- [ ] ? Ends well?' '  `~/.env`' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "answers: a You item an answer cannot follow is an error" contains \
  '5: a You item ends with ".", "?", "!" or a due date' "$output"
check "answers: its last line counts" contains '6: a You item ends with' "$output"
check "answers: an unreadable answer is not listed as one" lacks "Answered" "$output"
check "answers: such an item fails the check" exits 1 "$status"

printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Next' '- [ ] Bad. due 2026-02-30' \
  >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: impossible date is an error" contains "5: not a date: due 2026-02-30" "$output"
check "todo: impossible date exits 1" exits 1 "$status"

printf '%s\n' '<!-- managed by /todo -->' '# Todo' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: wrong title" contains ':2: second line must be "# TODO"' "$output"

# PROJECTS.md: init, then a valid file.
run_todo projects init "$store/PROJECTS.md"
check "projects: init creates" contains "created" "$output"
run_todo projects check "$store/PROJECTS.md"
check "projects: template passes" exits 0 "$status"
check "projects: template lists nothing: projects are computed" lacks "alpha" "$output"
run_todo projects init "$store/PROJECTS.md"
check "projects: init refuses an existing file" exits 2 "$status"

cat >"$store/PROJECTS.md" <<'PROJECTS'
<!-- managed by /todo -->
# Projects

## Active
- alpha: Deliver alpha v1. due 2099-12-20
- beta: Make beta usable in one screen. due 2020-01-01
- ghost: A project with no notebook yet.
- client-x: A project kept in one note.
- client-y: Its note is a client's, not a project's.

## Paused
- gamma: waiting for a release.

## Done
PROJECTS
run_todo projects check "$store/PROJECTS.md"
check "projects: valid file passes" exits 0 "$status"
check "projects: past due listed" contains $'Past due:\n  6: - beta' "$output"
check "projects: project without notebook" contains $'Neither a notebook nor a #project note in '"$store"$':\n  7: ghost' "$output"
check "projects: a note not tagged #project is no home" contains "  9: client-y" "$output"
check "projects: a note is a project's home" lacks "client-x" "$output"
check "projects: an unlisted notebook is fine" lacks "unlisted" "$output"
printf '%s\n' '<!-- managed by /todo -->' '# Projects' '' '## Active' '- alpha' '- beta: due 2020-01' \
  '  - soon: A deliverable of a line without goal. due 2099-01' >"$work/goal-less.md"
mkdir -p "$work/goal-less-store/alpha" "$work/goal-less-store/beta"
touch "$work/goal-less-store/.folio" "$work/goal-less-store/alpha/.notebook" "$work/goal-less-store/beta/.notebook"
mv "$work/goal-less.md" "$work/goal-less-store/PROJECTS.md"
run_todo projects check "$work/goal-less-store/PROJECTS.md"
check "projects: a line without a goal passes" exits 0 "$status"
check "projects: a date alone is read" contains $'Past due:\n  6: - beta: due 2020-01' "$output"

cat >"$store/PROJECTS.md" <<'PROJECTS'
<!-- managed by /todo -->
# Projects
- beta: before any section.

## Done
- alpha: shipped (2026-12-01).

## Active
1. beta: a numbered line.
- gamma: fine.

## Paused
- alpha listed twice.
- alpha: twice.
  indented detail
PROJECTS
run_todo projects check "$store/PROJECTS.md"
check "projects: errors exit 1" exits 1 "$status"
check "projects: section order" contains ':8: section "Active" out of order' "$output"
check "projects: a numbered line is no project" contains ':9: expected "## <Section>", a project' "$output"
check "projects: malformed bullet" contains ':13: expected "- <name>" or "- <name>: <goal>"' "$output"
check "projects: duplicate name" contains ":14: alpha already listed on line 6" "$output"
check "projects: no detail lines" contains ":15: expected" "$output"
check "projects: item before any section" contains ":3: project before any section" "$output"

# Deliverables under their project; tasks tagged with them; month-only dates.
cat >"$store/PROJECTS.md" <<'PROJECTS'
<!-- managed by /todo -->
# Projects

## Active
- alpha: Tools for workshops.
   - client-a: Client A's workshop. due 2020-01
   - client-b: Client B's follow-up. due 2099-02-15
   - client-a: listed twice.
     a detail line
- beta: Ongoing work only.
  - Not a deliverable line

   - orphan: after a blank line.

## Paused
- gamma: waiting. due 2026-13-45
  - later: a paused deliverable. due 2020-01-01
- delta has no goal.
   - under-delta: still under its project.
PROJECTS
run_todo projects check "$store/PROJECTS.md"
check "deliverables: errors exit 1" exits 1 "$status"
check "deliverables: duplicate tag" contains ":8: client-a already listed on line 6" "$output"
check "deliverables: malformed line" contains ':9: expected an indented "- <deliverable>: <outcome>"' "$output"
check "deliverables: bad tag" contains ":11: expected an indented" "$output"
check "deliverables: not after a blank line" contains ":13: deliverable without its project's line above it" "$output"
check "deliverables: past due in Active" contains $'Past due:\n  6: alpha/client-a' "$output"
check "deliverables: paused not past due" lacks "gamma/later" "$output"
check "projects: a paused project's date is checked" contains ":16: not a date: due 2026-13-45" "$output"
check "deliverables: under a rejected project line, no second error" lacks ":19: deliverable without" "$output"

sed -i '8,13d; s/ due 2026-13-45//; /^- delta/,$d' "$store/PROJECTS.md"
run_todo projects check "$store/PROJECTS.md"
check "deliverables: valid file passes" exits 0 "$status"

cat >"$store/alpha/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

## You
- [ ] ? [client-a] Which day in January?

## Next
- [ ] [client-a] Export the report as PDF. due 2027-01
- [ ] [client-c] A task for no deliverable.
- [ ] [later] A task for another project's deliverable.
- [ ] Ongoing work, no tag.
- [ ] [link](todo/x.md) is not a tag.
- [x] [client-z] Ticked: not checked.
TODO
run_todo check "$store/alpha/TODO.md"
check "tags: passes" exits 0 "$status"
check "tags: unknown tag listed" contains \
  $'Tags naming no deliverable in PROJECTS.md:\n  9: [client-c]' "$output"
check "tags: another project's deliverable is known" lacks "[later]" "$output"
check "tags: checked from a relative path too" contains "9: [client-c]" \
  "$(cd "$store/alpha" && "$TODO_SCRIPT" check TODO.md 2>&1)"
check "tags: known tags, links and ticked items not listed" lacks "client-a]"$'\n' "${output#*PROJECTS.md:}"
check "tags: ticked item's tag not listed" lacks "client-z" "${output#*PROJECTS.md:}"
check "tags: a future month is not past due" lacks "Past due:" "$output"
sed -i 's/due 2027-01/due 2020-01/' "$store/alpha/TODO.md"
run_todo check "$store/alpha/TODO.md"
check "tags: a month counts from its first day" contains $'Past due:\n  8: [client-a]' "$output"
run_todo projects check "$store/PROJECTS.md"
check "dangling: a tag naming no deliverable is no error" exits 0 "$status"
check "dangling: listed by projects check" contains \
  $'Tasks tagged with no deliverable of this file:\n  '"$store/alpha/TODO.md:9: [client-c]" "$output"
check "dangling: known tags not listed" lacks "[client-a]" "$output"
run_todo projects tasks client-a "$store/PROJECTS.md"
check "tasks: a deliverable's open tasks, questions included" contains \
  "$store/alpha/TODO.md:5: ? [client-a] Which day in January?"$'\n'"$store/alpha/TODO.md:8: [client-a] Export" "$output"
check "tasks: other tags left out" lacks "client-c" "$output"
run_todo projects tasks client-z "$store/PROJECTS.md"
check "tasks: ticked ones left out" contains "no open task tagged [client-z]" "$output"
run_todo projects tasks Client-A "$store/PROJECTS.md"
check "tasks: not a tag is usage" exits 64 "$status"

mkdir -p "$work/folder/notes"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Next' '- [ ] [client-c] In a local notes/.' \
  >"$work/folder/notes/TODO.md"
run_todo check "$work/folder/notes/TODO.md"
check "tags: a local notes/ (no store) lists none" lacks "client-c" "$output"

printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Next' '- [ ] Bad month. due 2026-13' \
  >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: impossible month is an error" contains "5: not a date: due 2026-13" "$output"

# Done projects: no deliverables, no home needed. In a store of their own: the
# hook's checks below reuse the first store's file.
done_store=$work/done-store
mkdir -p "$done_store"
touch "$done_store/.folio"
cat >"$done_store/PROJECTS.md" <<'PROJECTS'
<!-- managed by /todo -->
# Projects

## Done
- gone: shipped, its notebook removed (2026-12-01).
  - leftover: a deliverable kept by mistake.
PROJECTS
run_todo projects check "$done_store/PROJECTS.md"
check "done: a deliverable under Done is an error" contains ":6: a done project has no deliverables" "$output"
check "done: no home needed" lacks "5: gone" "$output"

run_todo projects check "$work/none/PROJECTS.md"
check "projects: missing file exits 2" exits 2 "$status"
run_todo projects list
check "projects: unknown subcommand is usage" exits 64 "$status"
run_todo projects init --local
check "projects: an option is usage, not a file" exits 64 "$status"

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

# The hook: PROJECTS.md errors go back to Claude, other files are ignored.
hook() {
  status=0
  output=$(jq -n --arg file "$1" '{tool_input: {file_path: $file}}' \
    | CLAUDE_PLUGIN_ROOT="$REPO_DIR/plugins/memo" "$HOOK" 2>&1) || status=$?
}
echo '- gamma: listed twice.' >>"$store/PROJECTS.md"
hook "$store/PROJECTS.md"
check "hook: PROJECTS.md errors exit 2" exits 2 "$status"
check "hook: PROJECTS.md errors shown" contains "already listed" "$output"
hook "$work/TODO.md"
check "hook: TODO.md errors exit 2" exits 2 "$status"
hook "$work/README.md"
check "hook: other files ignored" exits 0 "$status"

((failures == 0)) || { echo "$failures check(s) failed"; exit 1; }
echo "all checks passed"
