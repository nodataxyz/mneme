#!/usr/bin/env bash
# Checks memo's todo.sh (TODO.md goals, answers, due dates; PROJECTS.md), its edit hook and notes.sh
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

## Upkeep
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
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Ship due 2020-01-01 · [[ship]]' '## Later' \
  '- [ ] A goal named as a former section.' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: a goal's date before its note link" contains $'Goals past due:\n  4: Ship' "$output"

cat >"$work/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO
- [ ] Before any goal.

## Upkeep
- [ ] Upkeep first.

## A goal below Upkeep
## A goal below Upkeep
  indented detail after a heading
Plain text.
TODO
run_todo check "$work/TODO.md"
check "todo: errors exit 1" exits 1 "$status"
check "todo: an item before any goal" contains ":3: item before any goal" "$output"
check "todo: Upkeep comes last" contains ':8: "Upkeep" comes last' "$output"
check "todo: a goal twice" contains ":9: goal already on line 8" "$output"
check "todo: detail without an item" contains ":10: indented detail without an item above it" "$output"
check "todo: plain text" contains ':11: expected "## <goal>"' "$output"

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


## Upkeep
- [ ] Not a question. → no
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
check "answers: only questions and actions are answered" lacks "Not a question" "${output#*Answered}"

# A question or action an answer cannot follow: its last line ends without . ? ! or a
# due date.
# shellcheck disable=SC2016 # a backquoted path, as text
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Upkeep' \
  '- [ ] ! Add the token (see todo/token.md) → done' '- [ ] ? Ends well?' '  `~/.env`' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "answers: an item an answer cannot follow is an error" contains \
  '5: a question or action ends with ".", "?", "!" or a due date' "$output"
check "answers: its last line counts" contains '6: a question or action ends with' "$output"
check "answers: an unreadable answer is not listed as one" lacks "Answered" "$output"
check "answers: such an item fails the check" exits 1 "$status"

printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Upkeep' '- [ ] Bad. due 2026-02-30' \
  '- [ ] Bad month. due 2026-13' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: impossible date is an error" contains "5: not a date: due 2026-02-30" "$output"
check "todo: impossible month is an error" contains "6: not a date: due 2026-13" "$output"
check "todo: impossible date exits 1" exits 1 "$status"

printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## You' '- [ ] ? Old, answered. → yes' \
  '## Now' '- [ ] Under a section of the former format.' >"$work/TODO.md"
run_todo check "$work/TODO.md"
check "todo: the former format reads as goals: it passes" exits 0 "$status"
check "todo: the former format is checked too" contains $'Answered, to act on and delete:\n  5: ? Old' "$output"

rm "$work/TODO.md"
run_todo init "$work/TODO.md"
check "todo: init creates" contains "created" "$output"
check "todo: the template holds Upkeep only" contains $'# TODO\n\n## Upkeep' "$(cat "$work/TODO.md")"
run_todo check "$work/TODO.md"
check "todo: the template passes" exits 0 "$status"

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
store_owner=$(basename "$(dirname "$store")")
mkdir -p "$work/home/src/GitHub/$store_owner/docsrepo/notes"
touch "$work/home/src/GitHub/$store_owner/docsrepo/notes/.notebook"
mv "$store/PROJECTS.md" "$store/PROJECTS.md.kept"
printf '%s\n' '<!-- managed by /todo -->' '# Projects' '' '## Active' '- docsrepo' >"$store/PROJECTS.md"
status=0; output=$(HOME=$work/home "$TODO_SCRIPT" projects check "$store/PROJECTS.md" 2>&1) || status=$?
check "projects: a clone's local notebook is a home" exits 0 "$status"
mv "$store/PROJECTS.md.kept" "$store/PROJECTS.md"
printf '%s\n' '<!-- managed by /todo -->' '# Projects' '' '## Active' '- alpha' '- beta: due 2020-01' \
  >"$work/goal-less.md"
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
check "projects: malformed bullet" contains ':13: expected "- <name>" or "- <name>: <purpose>"' "$output"
check "projects: duplicate name" contains ":14: alpha already listed on line 6" "$output"
check "projects: no indented lines" contains ":15: an indented line (a deliverable, former format)" "$output"
check "projects: item before any section" contains ":3: project before any section" "$output"

# A paused project's date is checked, not listed; a done project needs no home. In a
# store of their own: the hook's checks below reuse the first store's file.
done_store=$work/done-store
mkdir -p "$done_store"
touch "$done_store/.folio"
cat >"$done_store/PROJECTS.md" <<'PROJECTS'
<!-- managed by /todo -->
# Projects

## Paused
- gamma: waiting. due 2026-13-45
- delta: waiting. due 2020-01-01

## Done
- gone: shipped, its notebook removed (2026-12-01).
PROJECTS
run_todo projects check "$done_store/PROJECTS.md"
check "projects: a paused project's date is checked" contains ":5: not a date: due 2026-13-45" "$output"
check "projects: a paused project is never past due" lacks "Past due" "$output"
check "done: no home needed" lacks "9: gone" "$output"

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
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '## Upkeep' 'Plain text.' >"$work/TODO.md"
hook "$work/TODO.md"
check "hook: TODO.md errors exit 2" exits 2 "$status"
hook "$work/README.md"
check "hook: other files ignored" exits 0 "$status"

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
trigger s5 ops "finn, library, tailnet, client-x and machine."
check "trigger: at most three pointers" exits 3 "$(jq -r .hookSpecificOutput.additionalContext <<<"$output" | grep -c '^- ')"
check "trigger: the JSON Claude Code reads" contains '"hookEventName": "UserPromptSubmit"' "$output"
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
