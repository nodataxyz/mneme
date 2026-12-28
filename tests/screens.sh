#!/usr/bin/env bash
# Checks what collect.py prints for the machine: /debrief's screen, /delegate's list
# (ready) and /triage's (needs-you), whole, on fixture notebooks in a temporary $HOME.
# No network: gh, claude, folio and systemctl are stand-ins answering from files, so
# each screen is the same at every run.
# Usage: tests/screens.sh     Prints each check; exit 1 on a failure.
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly COLLECT="$REPO_DIR/plugins/memo/skills/debrief/scripts/collect.py"
readonly TODO_SCRIPT="$REPO_DIR/plugins/memo/skills/todo/scripts/todo.sh"

# Run as a git hook, git exports the outer repository's GIT_DIR: collect.py would find
# itself inside it.
# shellcheck disable=SC2046 # one variable name per word
unset $(git rev-parse --local-env-vars)

HOME=$(mktemp -d)
export HOME
trap 'rm -rf -- "$HOME"' EXIT
cd "$HOME"  # outside any repository
export DEBRIEF_OWNERS=acme DEBRIEF_USER_LOGIN=someone DEBRIEF_GO_REPOSITORIES='' LOGBOOK_BACKUP_DIR=$HOME/backup
mkdir -p "$HOME/logbook/log" "$HOME/.cache/logbook/log"  # a backup of today: healthy
touch "$HOME/logbook/log/entries.jsonl" "$HOME/.cache/logbook/log/last-backup"

mkdir -p "$HOME/bin"
# shellcheck disable=SC2016 # expanded by the stand-ins
{
  export PATH="$HOME/bin:$PATH"
  printf '#!/bin/sh\ncase "$*" in *--review-requested*) cat "$HOME/reviews";; *) echo "[]";; esac\n' >"$HOME/bin/gh"
  printf '#!/bin/sh\ncat "$HOME/sessions"\n' >"$HOME/bin/claude"
  printf '#!/bin/sh\nexit 0\n' >"$HOME/bin/folio"
  printf '#!/bin/sh\ncase "$*" in *show*) printf "LoadState=loaded\\nActiveState=active\\n";; esac\n' >"$HOME/bin/systemctl"
}
chmod +x "$HOME/bin/"*
echo '[]' | tee "$HOME/reviews" >"$HOME/sessions"

store=$HOME/notes/acme/notebooks
mkdir -p "$store" "$HOME/.config/mneme"
touch "$store/.folio"
printf '%s\n' '# My order' acme/app-one acme/app-two acme/ghost >"$HOME/.config/mneme/focus"
# Milestone day and goal dates: always ahead, one format whatever today is.
soon=$(date -d '+40 days' +%F)
soon_said=$(LC_ALL=C date -d "$soon" '+%-d %b')
today_said=$(LC_ALL=C date '+%a %-d %b')
# Write <project>'s TODO.md from stdin.
write_todo() {
  mkdir -p "$store/$1" && touch "$store/$1/.notebook"
  { printf '%s\n' '<!-- managed by /todo -->' '# TODO' ''; cat; } >"$store/$1/TODO.md"
}
printf -- '---\ncreated: 2026-12-01\n---\n# Alpha\n\naliases: first\nmilestone: %s\n' "$soon" >"$store/alpha.md"
echo '# A client' >"$store/client.md"
write_todo app-one <<TODO
- [ ] Bump the dependencies.
- [ ] Tidy the logs.
- [ ] Rename the cache.
- [ ] ? Which cache? Recommended: the small one.
- [ ] Fix the CI port flake. due $soon
  It costs a re-run each time.
- [ ] Drop the old table.
- [ ] Move the fonts.

## Portal
- [ ] ? Which colour? Recommended: blue.
- [ ] After release #12: its own app.
- [ ] Show each map's status.

## Staff console
- [ ] ! Create the sign-in client.
- [ ] The staff screens.

## One sign-in
- [ ] Two repositories. due $soon
  Next: fix the CI port flake.

## Import · [[import]] due $soon
- [ ] Write the tables.

## Export
- [ ] Write the archive.
  Next: name the files.

## Old goal
TODO
write_todo app-two <<'TODO'
- [ ] ! @laptop The inbox account.
  The harvester cannot deliver without it.
- [ ] Write the docs.
- [ ] Once the inbox exists, try it.
- [ ] ? Keep the old name? Recommended: no. → no, drop it
- [x] ! Archive the old repository.
TODO
write_todo other <<TODO
- [ ] ! @laptop The read-only database user. due $soon
  The export is paused until then.
- [ ] Say so. due 2020-01-01
TODO

failures=0
# Check that $output is <expected>, whole.
prints() {
  if [[ $output == "$2" ]]; then
    echo "ok   $1"
  else
    echo "FAIL $1:"
    diff <(printf '%s\n' "$2") <(printf '%s\n' "$output") | sed 's/^/     /' || true
    failures=$((failures + 1))
  fi
}
contains() {
  if [[ $output == *"$2"* ]]; then
    echo "ok   $1"
  else
    printf 'FAIL %s: no "%s" in:\n%s\n' "$1" "$2" "$output"
    failures=$((failures + 1))
  fi
}
exits() {
  local code=0
  "${@:3}" &>/dev/null || code=$?
  if [[ $code == "$2" ]]; then echo "ok   $1 ($2)"; else
    echo "FAIL $1: exit $code, not $2"
    failures=$((failures + 1))
  fi
}
# Check that $output's section starting with <heading> is <expected>, whole.
section_prints() {
  local part
  part=$(section "$2")
  local output=$part
  prints "$1" "$3"
}
# The lines of $output's section starting with <heading>.
section() { awk -v h="$1" 'index($0, h) == 1 {on = 1} on && !NF {exit} on' <<<"$output"; }
run() { output=$("$COLLECT" "$@" 2>&1) || output="exit $?: $output"; }

for project in app-one app-two other; do
  exits "the fixture passes memo's own check: $project" 0 "$TODO_SCRIPT" check "$store/$project/TODO.md"
done

run
whole=$output
prints "screen: on the phone, whole" "Debrief · $today_said · on the phone

NEXT
 Create the sign-in client
   acme/app-one

MILESTONE · Alpha · $soon_said
 Next for dixie: fix the CI port flake.
 Waits on you:
 · The read-only database user (laptop)
     The export is paused until then.

app-one
  Portal            next: After release #12: its
                    own app
  Staff console     waits on you: the step above
  One sign-in       in Alpha
  Import            in Alpha
  Export            next: name the files.
  Old goal          every task is done
  No goal           dixie can go on

app-two
  No goals. Waits on you: The inbox account
  (laptop); The harvester cannot deliver without
  it.

IN ALL
  dixie can go on   12 tasks   /delegate
  waiting on you     5         /triage
    from here        3
    at the laptop    2
  at risk  nothing
  ! the focus list names no such project:
    acme/ghost"

run machine
prints "screen: machine is the default, the same at every run" "$whole"
run laptop
contains "screen: at the laptop, titled so" "Debrief · $today_said · at the laptop"
contains "screen: at the laptop, its items not marked" " · The read-only database user"$'\n'
contains "screen: at the laptop, no count from here" $'  waiting on you     5         /triage\n    at the laptop    2'
exits "screen: laptop and a bad period is usage" 64 "$COLLECT" machine laptop bad-period
exits "screen: laptop with the detail is usage" 64 "$COLLECT" laptop detail

run ready
prints "ready: the focus projects, whole" "Ready for dixie · focus projects · 12 tasks

YOU ANSWERED, NOT ACTED ON YET
 · app-two: Keep the old name? Recommended: no →
   no, drop it
 · app-two: Archive the old repository (ticked)

acme/app-one
   1. Bump the dependencies
   2. Tidy the logs
   3. Rename the cache
   4. Fix the CI port flake (due $soon)
   5. Drop the old table
   6. Move the fonts
  Portal
   7. Show each map's status
  Staff console
   8. The staff screens
  One sign-in
   9. Two repositories (due $soon)
  Import
  10. Write the tables
  Export
  11. Write the archive
  waits on you: Which cache? Recommended: the
    small one; Which colour? Recommended: blue;
    Create the sign-in client
  waits on something else: 1 task

acme/app-two
  12. Write the docs
  waits on you: The inbox account
  waits on something else: 1 task

! the focus list names no such project:
  acme/ghost"
run ready all
contains "ready: all, the others after the focus projects" $'\nacme/other\n  13. Say so (due 2020-01-01)'
run ready other
contains "ready: one project by its name" "Ready for dixie · acme/other · 1 task"$'\n'
run ready acme/other
contains "ready: one project by owner and name" "Ready for dixie · acme/other · 1 task"$'\n'
run ready acme
contains "ready: an owner's" "Ready for dixie · acme's projects · 13 tasks"
exits "ready: no such scope" 1 "$COLLECT" ready nowhere
exits "ready: one scope only" 64 "$COLLECT" ready acme all
exits "needs-you: takes nothing" 64 "$COLLECT" needs-you acme

run needs-you
contains "needs-you: the count of the screen's waiting on you" "# Needs you, 5 item(s) in 3 project(s)"
contains "needs-you: numbered in the list's order, by goal in the file's" \
  $'### Goal: Portal\n1. ? Which colour? Recommended: blue.\n### Goal: Staff console\n2. ! Create the sign-in client.\n### No goal\n3. ? Which cache? Recommended: the small one.\n## acme/app-two'

# A risk: of a project in focus, not of one neither in focus nor worked on.
sed -i 's/^- \[ \] Write the docs\.$/- [ ] Write the docs. due 2020-01-01/' "$store/app-two/TODO.md"
run
contains "at risk: a past-due item of a focus project" $'  at risk  acme/app-two: “Write the docs” was\n           due on 2020-01-01.'
[[ $output == *"Say so"* ]] && { echo "FAIL at risk: a project out of sight shown"; failures=$((failures + 1)); }

# Next, as what waits changes.
echo '[{"number":7,"title":"Add the export","url":"https://example.invalid/7","isDraft":false,"author":{"login":"me"},"repository":{"nameWithOwner":"Acme/App-Two"}}]' >"$HOME/reviews"
run
contains "next: an earlier project's action before a pull request" $'NEXT\n Create the sign-in client'
contains "in all: a pull request counted, from here" $'waiting on you     6         /triage\n    from here        4'
sed -i 's/^- \[ \] ! Create the sign-in client\.$/&  → done/' "$store/app-one/TODO.md"
run
section_prints "next: a pull request, before a question" NEXT $'NEXT\n Your review: Acme/App-Two#7 Add the export\n   https://example.invalid/7'
contains "goal: its action answered, dixie can go on" $'\n  Staff console     dixie can go on\n'
echo '[]' >"$HOME/reviews"
run
section_prints "next: no action from here, the first question, a goal's first" NEXT $'NEXT\n Which colour? Recommended: blue\n   acme/app-one'
contains "milestone: what waits still shown" "The read-only database user (laptop)"
sed -i '/^- \[ \] ? Which c/d' "$store/app-one/TODO.md"
run
section_prints "next: nothing from here, the first for the laptop" NEXT \
  $'NEXT\n Nothing from here holds up work.\n At the laptop, first: The inbox account\n   The harvester cannot deliver without it.\n   acme/app-two'
contains "a project without goals: what Next says is not repeated" "  No goals. Waits on you: the step above."
echo '[{"pid":1,"sessionId":"a","cwd":"/x","kind":"interactive","status":"waiting","name":"app-one work"},{"pid":2,"sessionId":"b","cwd":"/y","kind":"interactive","status":"idle","name":"idle one"}]' >"$HOME/sessions"
run
section_prints "next: a session stopped at a prompt before all, an idle one not" NEXT $'NEXT\n Answer the prompt of: app-one work'
contains "next: a session's prompt leaves the items where they are" "No goals. Waits on you: The inbox account"
echo '[]' >"$HOME/sessions"

# Sources missing: said at the end, the rest still shown.
printf '#!/bin/sh\necho "gh: signed out" >&2; exit 1\n' >"$HOME/bin/gh"
echo 'not json' >"$HOME/sessions"
run
contains "not read: pull requests said" "! pull requests not read: gh: signed out"
contains "not read: sessions said" "! sessions: not read: "
contains "not read: the milestone still shown" "MILESTONE · Alpha"
sed -i "s/^milestone: .*/milestone: soon/" "$store/alpha.md"
run
contains "milestone: a date not one, said" "! acme's note alpha.md: not a date"
sed -i "s/^milestone: .*/milestone: 2020-01-31/" "$store/alpha.md"
run
contains "milestone: its day past, no task due then" $'MILESTONE · Alpha · 31 Jan 2020, past\n No open task is due that day.'
sed -i "/^milestone: /d" "$store/alpha.md"
run
[[ $output == *MILESTONE* ]] && { echo "FAIL milestone: none set, none shown"; failures=$((failures + 1)); }
rm "$HOME/.config/mneme/focus"
run
contains "no focus list: said" $'! no focus list yet: `/todo focus`'
run ready
contains "ready: no focus list, every project" "Ready for dixie · every project · "
DEBRIEF_OWNERS='' run
contains "no owners: said" "! not set up: DEBRIEF_OWNERS is not set"
printf '# TODO\n\n- [ ] x\n' >"$store/app-two/TODO.md"
printf '%s\n' acme/app-two >"$HOME/.config/mneme/focus"
run
contains "a TODO.md not managed: said, with what to run" $'app-two\n  TODO.md not managed by /todo: `/todo convert`'


# One project, its lines as its tasks change.
echo '[]' >"$HOME/sessions"
printf '#!/bin/sh\necho "[]"\n' >"$HOME/bin/gh"
rm -r "$store/app-one" "$store/other"
milestone_of() { printf '# %s\nmilestone: %s\n' "$1" "$soon" >"$store/$1.md"; }
milestone_of alpha
milestone_of beta
write_todo app-two <<TODO
- [ ] ? Which plan? due $soon → the small one
TODO
run
section_prints "next: nothing at all" NEXT $'NEXT\n Nothing waits on you.'
section_prints "milestone: an answer to act on" "MILESTONE · alpha" \
  "MILESTONE · alpha · $soon_said"$'\n Next for dixie: act on your answer\n Nothing waits on you.'
contains "milestone: two on one day, both hold its tasks" \
  "MILESTONE · beta · $soon_said"$'\n Next for dixie: act on your answer'
contains "a project without goals: an answered task of a milestone" "  No goals. In alpha."
write_todo app-two <<TODO
- [ ] Once the server is up, deploy. due $soon
- [ ] ? Which plan? due $soon → the small one
TODO
run
contains "milestone: an answer to act on before a task waiting on a condition" $'\n Next for dixie: act on your answer\n'
rm "$store/alpha.md" "$store/beta.md"
write_todo app-two <<'TODO'
- [ ] ! Send the contract.
- [ ] ! Sign it.

## Portal
- [ ] ! Create the client.
- [ ] The pages.
- [ ] ! Name the domain.

## Export
- [ ] After release #12: its own app.
- [ ] ? Which port? → 8080
TODO
run
contains "goal: its action in Next, its second one named" $'\n  Portal            waits on you: Name the\n                    domain\n'
contains "goal: an answer to act on before a task waiting on a condition" $'\n  Export            dixie can go on\n'
contains "no goal: its first action" $'\n  No goal           waits on you: Send the\n                    contract\n'
write_todo app-two <<'TODO'
- [ ] ! Send the contract.
- [ ] ! Sign it.

## Portal
- [ ] The pages.
TODO
run
contains "no goal: its action in Next, its second one named" $'\n  No goal           waits on you: Sign it\n'
write_todo app-two <<'TODO'
- [ ] Write it. due 2099-02
- [ ] ! Send it.

## Export due 2099-01
- [ ] ? Which port?
TODO
printf '%s\n' '#!/bin/sh' 'exit 1' >"$HOME/bin/claude"
run
contains "no goal: what waits on the user there" $'\n  No goal           waits on you: the step above'
contains "in all: one task" "dixie can go on    1 task    /delegate"
contains "goal: a month's date said as a month" "(due Jan 2099)"
run ready
contains "ready: a month's date said" "1. Write it (due 2099-02)"
write_todo app-two <<'TODO'
- [ ] Wait for it.
TODO
run
section_prints "next: nothing found, a source not read" NEXT \
  $'NEXT\n Nothing found that waits on you; not everything\n was read, see the end.'
write_todo app-two <<'TODO'
- [ ] ? Which port?
- [ ] ? Which host?
TODO
run
contains "a project without goals: a question keeps its mark" $'\n  No goals. Waits on you: Which host?\n'
# Clones left out: one line on the screen, each in the detail.
for clone in src/GitHub/acme/a GitHub/acme/a src/GitHub/acme/b GitHub/acme/b; do
  git init -q "$HOME/$clone"
done
run
contains "at risk: several clones left out on one line" "at risk  2 clones left out: "
run detail
contains "detail: each clone left out" $'\n- acme/b: a clone left out, ~/GitHub/acme/b '
[[ $output == *"clones left out:"* ]] && { echo "FAIL detail: points to itself"; failures=$((failures + 1)); }

if ((failures > 0)); then
  echo "$failures check(s) failed" >&2
  exit 1
fi
echo "all checks passed"
