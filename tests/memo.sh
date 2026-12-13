#!/usr/bin/env bash
# Checks memo's todo.sh (TODO.md due dates, PROJECTS.md) and its edit hook on fixture
# files in a temporary folder.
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
check "projects: template lists every notebook as unlisted" contains \
  $'Notebooks not listed:\n  alpha\n  beta\n  gamma\n  unlisted' "$output"
run_todo projects init "$store/PROJECTS.md"
check "projects: init refuses an existing file" exits 2 "$status"

cat >"$store/PROJECTS.md" <<'PROJECTS'
<!-- managed by /todo -->
# Projects

## Active
1. alpha: Deliver alpha v1. due 2099-12-20
2. beta: Make beta usable in one screen. due 2020-01-01
3. ghost: A project with no notebook yet.

## Paused
- gamma: waiting for a release.

## Done
PROJECTS
run_todo projects check "$store/PROJECTS.md"
check "projects: valid file passes" exits 0 "$status"
check "projects: past due listed" contains $'Past due:\n  6: 2. beta' "$output"
check "projects: project without notebook" contains $'No notebook in '"$store"$':\n  7: ghost' "$output"
check "projects: unlisted notebook" contains $'Notebooks not listed:\n  unlisted' "$output"

cat >"$store/PROJECTS.md" <<'PROJECTS'
<!-- managed by /todo -->
# Projects
- beta: before any section.

## Done
- alpha: shipped (2026-12-01).

## Active
1. beta: First.
3. gamma: Skips a rank.
- unlisted: a bullet in Active.
2 alpha missing its dot

## Paused
1. beta: numbered outside Active.
- alpha listed twice.
- alpha: twice.
  indented detail
PROJECTS
run_todo projects check "$store/PROJECTS.md"
check "projects: errors exit 1" exits 1 "$status"
check "projects: section order" contains ':8: section "Active" out of order' "$output"
check "projects: rank sequence" contains ":10: Active is numbered 1, 2, 3… in order: expected 2" "$output"
check "projects: bullet in Active" contains ":11: an active project is numbered" "$output"
check "projects: malformed rank line" contains ':12: expected "<rank>. <name>: <goal>"' "$output"
check "projects: number outside Active" contains ":15: numbered project outside Active" "$output"
check "projects: malformed bullet" contains ':16: expected "- <name>: <goal>"' "$output"
check "projects: duplicate name" contains ":17: alpha already listed on line 6" "$output"
check "projects: no detail lines" contains ":18: expected" "$output"
check "projects: item before any section" contains ":3: project before any section" "$output"

run_todo projects check "$work/none/PROJECTS.md"
check "projects: missing file exits 2" exits 2 "$status"
run_todo projects list
check "projects: unknown subcommand is usage" exits 64 "$status"
run_todo projects init --local
check "projects: an option is usage, not a file" exits 64 "$status"

# The hook: PROJECTS.md errors go back to Claude, other files are ignored.
hook() {
  status=0
  output=$(jq -n --arg file "$1" '{tool_input: {file_path: $file}}' \
    | CLAUDE_PLUGIN_ROOT="$REPO_DIR/plugins/memo" "$HOOK" 2>&1) || status=$?
}
hook "$store/PROJECTS.md"
check "hook: PROJECTS.md errors exit 2" exits 2 "$status"
check "hook: PROJECTS.md errors shown" contains "already listed" "$output"
hook "$work/TODO.md"
check "hook: TODO.md errors exit 2" exits 2 "$status"
hook "$work/README.md"
check "hook: other files ignored" exits 0 "$status"

((failures == 0)) || { echo "$failures check(s) failed"; exit 1; }
echo "all checks passed"
