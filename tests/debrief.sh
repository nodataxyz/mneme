#!/usr/bin/env bash
# Checks debrief's report from collect.py, run in a temporary $HOME holding fixture
# stores; GitHub is read for real through the caller's gh login (GH_CONFIG_DIR).
# Usage: tests/debrief.sh     Prints each check; exit 1 on a failure.
set -euo pipefail

REPO_DIR=$(dirname "$(dirname "$(readlink -f "$0")")")
readonly COLLECT="$REPO_DIR/plugins/memo/skills/debrief/scripts/collect.py"
readonly PROMPTS_FIXTURE="$REPO_DIR/tests/prompts.jsonl"  # ARCHITECTURE.md, Typed prompts

# Run as a git hook (pre-commit), git exports the outer repository's GIT_DIR and
# GIT_INDEX_FILE: the fixtures' repositories would read its index and commit into it.
# shellcheck disable=SC2046 # one variable name per word
unset $(git rev-parse --local-env-vars) GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL \
  GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_AUTHOR_DATE

export GH_CONFIG_DIR=${GH_CONFIG_DIR:-$HOME/.config/gh}
HOME=$(mktemp -d)
export HOME
trap 'rm -rf -- "$HOME"' EXIT
export GIT_CONFIG_GLOBAL="$HOME/.gitconfig" GIT_CONFIG_NOSYSTEM=1
git config --global user.name test
git config --global user.email test@example.invalid
cd "$HOME"  # outside any repository: the machine scope

# Settings: one owner with a store, one without; names the public repo may hold.
export DEBRIEF_OWNERS="nodataxyz dixie6502" DEBRIEF_USER_LOGIN=dixie6502
export DEBRIEF_GO_REPOSITORIES=nodataxyz/mneme LOGBOOK_BACKUP_DIR=$HOME/backup

store=$HOME/GitHub/nodataxyz/notebooks
mkdir -p "$store/project" "$store/unmanaged" "$store/binary" "$store/broken"
touch "$store/.folio" "$store/project/.notebook" "$store/broken/.notebook"
cat >"$store/project/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

- [ ] ! An action only the user can do.
- [x] ! An action the user ticked.
- [ ] ? A question for the user,
  folded onto one line. Recommended: yes.
- [ ] ? A question the user answered,
  on its last line. Recommended: yes. → yes
- [ ] ! Open Settings → Users: an arrow inside the text.
- [ ] The agent's own item.
TODO
printf '\377\376 not UTF-8\n' | tee "$store/binary/TODO.md" >"$store/broken/TODO.md"
# A notebook with a goal: its questions and actions wait on the user before the others.
mkdir -p "$store/goals" && touch "$store/goals/.notebook"
cat >"$store/goals/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

- [ ] ? A question of no goal.

## Ship the desk · [[desk]] due 2099-01-01
- [ ] Write the spec.
- [ ] ! @laptop Grant the desk's token.
- [ ] ? Which port? Recommended: 8080.
TODO
# A private repository keeping its own notebook (folio's init --local: <clone>/notes).
docs_repo=$HOME/src/GitHub/nodataxyz/docsrepo
mkdir -p "$docs_repo/notes"
git init -q "$docs_repo"
touch "$docs_repo/notes/.notebook"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' \
  '- [ ] ? A question in a repository'"'"'s own notebook?' >"$docs_repo/notes/TODO.md"
cat >"$store/unmanaged/TODO.md" <<'TODO'
# TODO

## You
- [ ] ! An item of an unmanaged file.
TODO

# Health fixtures: a logbook log with a 3-day-old backup.
mkdir -p "$HOME/logbook/log" "$HOME/.cache/logbook/log"
touch "$HOME/logbook/log/entries.jsonl"
touch -d '3 days ago' "$HOME/.cache/logbook/log/last-backup"

failures=0
# Check <condition-command...> holds; print ok or FAIL with <description>.
check() {
  local description=$1
  shift
  if "$@"; then
    echo "ok   $description"
  else
    echo "FAIL $description"
    failures=$((failures + 1))
  fi
}
contains() { [[ $output == *"$1"* ]]; }
# Outside Done, which holds the caller's real GitHub text.
lacks() { [[ ${output#*$'\n# Running'} != *"$1"* ]]; }
# Not in the overview or now, which hold no GitHub text when signed out.
screen_lacks() { [[ $output != *"$1"* ]]; }
signed_out() { GH_CONFIG_DIR=$HOME/no-gh GH_TOKEN='' GITHUB_TOKEN='' "$@"; }
# A gh that answers every call with nothing: GitHub read in full, no search spent.
mkdir -p "$HOME/quiet-gh"
printf '#!/bin/sh\necho "[]"\n' >"$HOME/quiet-gh/gh" && chmod +x "$HOME/quiet-gh/gh"
quiet_gh() { PATH=$HOME/quiet-gh:$PATH "$@"; }
# The report's section headings, without what follows their comma or parenthesis.
sections() { grep -E '^# ' <<<"$output" | cut -d, -f1 | sed 's/ (.*//'; }
# No pull request group of the output says "not read".
pull_requests_read() { ! sed -n '/^## Review requested/,/^## Questions and actions/p' <<<"$output" | grep -q -- '^- not read'; }
# Check that <command...> exits with <code>, its output dropped.
exits() {
  local description=$1 expected=$2 code=0
  shift 2
  "$@" &>/dev/null || code=$?
  check "$description ($expected)" test "$code" -eq "$expected"
}

output=$(signed_out "$COLLECT" 2>&1) && code=0 || code=$?
check "overview: exit 0" test "$code" -eq 0
check "overview: its sections, in order" \
  test "$(sections)" = $'# Debrief\n# Running\n# Waits on you\n# Changed since you last looked\n# At risk'
check "overview: dated title" contains "# Debrief, $(hostname), now ($(date +%F) "
# Signed out: the pull requests are not read. Every question, then every action, with
# its project (and goal: those of a goal first); the rest counted; answered and ticked
# ones left out.
check "waits on you: questions then actions, each by project (focus, then the others), a goal's first in one" contains \
  $'# Waits on you\n1. ? A question in a repository\'s own notebook? · nodataxyz/docsrepo · ~/src/GitHub/nodataxyz/docsrepo/notes/TODO.md\n2. ? Which port? Recommended: 8080. · nodataxyz/goals › Ship the desk · ~/GitHub/nodataxyz/notebooks/goals/TODO.md\n3. ? A question of no goal. · nodataxyz/goals · ~/GitHub/nodataxyz/notebooks/goals/TODO.md\n4. ? A question for the user, folded onto one line. Recommended: yes. · nodataxyz/project · ~/GitHub/nodataxyz/notebooks/project/TODO.md\n5. ! @laptop Grant the desk\'s token. · nodataxyz/goals › Ship the desk · ~/GitHub/nodataxyz/notebooks/goals/TODO.md\n… and 2 more: `/triage`\n'
check "waits on you: groups not read, one line" contains $'\n- not read: '
check "changed: the first look reads a day back" \
  contains "# Changed since you last looked ($(date -d '1 day ago' +%F) "
check "changed: pull requests not read, said first, so the cut never hides it" \
  test "$(sed -n '/^# Changed since/{n;p}' <<<"$output" | cut -d: -f1-2)" = \
  "- pull requests merged: not read"
check "changed: pull requests not read, kept above the cut of many lines" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from datetime import datetime
from changes import CHANGES_SHOWN, LastLook, collect_changes
merged = [f"- o/r{n}: #{n} merged" for n in range(CHANGES_SHOWN + 1)]
failure = "- pull requests merged: not read: gh failed"
now = datetime.now().astimezone()
lines, _ = collect_changes([], LastLook(now), now, merged, [failure], False)
assert lines[0] == failure and len(lines) == CHANGES_SHOWN + 1, lines
assert lines[-1].startswith(f"… and {len(merged) - CHANGES_SHOWN + 1} more: "), lines
projects = "- projects: not read: x"  # said, not "Nothing changed."
assert collect_changes([], LastLook(now), now, [], [projects])[0] == [projects]
' "$(dirname "$COLLECT")"
check "changed: the next look, per repository" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from datetime import datetime, timedelta
from changes import Cursor, LastLook, next_look, parse_cursors
now = datetime.now().astimezone()
before, earlier = now - timedelta(days=1), now - timedelta(days=3)
from pathlib import Path
a, b, gone = (str(Path.home() / name) for name in ("a", "b", "gone"))  # gone: no folder
Path(a).mkdir(exist_ok=True)
Path(b).mkdir(exist_ok=True)
look = LastLook(before, {a: Cursor("a1", earlier), b: Cursor("b1", earlier), gone: Cursor("g1", earlier)})
# Read, moved on; not read, or not seen, where they were; the time once the pulls read.
assert next_look(look, now, {a: "a2"}, {b}, True) == LastLook(
    now, {a: Cursor("a2", now), b: Cursor("b1", earlier)}), "a folder gone: dropped"
kept = LastLook(before, {a: Cursor("a1", earlier), b: Cursor("b1", earlier)})
assert next_look(kept, now, {}, set(), False) == kept, "nothing seen, the pulls not read"
# Not read, never recorded: no commit, since the look it was missed at, kept so.
c = str(Path.home() / "c")
Path(c).mkdir(exist_ok=True)
pinned = next_look(look, now, {}, {c}, True)
assert pinned.cursors[c] == Cursor("", before), pinned
assert next_look(pinned, now + timedelta(days=1), {}, {c}, True).cursors[c] == Cursor("", before)
# The former format: each commit since the look.
former = {"time": before.isoformat(), "commits": {"a": "a1"}}
assert parse_cursors(former) == {"a": Cursor("a1", before)}
' "$(dirname "$COLLECT")"
check "overview: a look with pull requests not read keeps its time" \
  python3 -I -c '
import json, sys
from datetime import datetime, timedelta
record = json.load(open(sys.argv[1]))
age = datetime.now().astimezone() - datetime.fromisoformat(record["time"])
assert age > timedelta(hours=23), record
' "$HOME/.cache/mneme/last-looked"
quiet_gh "$COLLECT" >/dev/null 2>&1 || true  # GitHub read in full
check "overview: a look read in full moves on to now" python3 -I -c '
import json, sys
from datetime import datetime, timedelta
record = json.load(open(sys.argv[1]))
age = datetime.now().astimezone() - datetime.fromisoformat(record["time"])
assert age < timedelta(minutes=5), record
' "$HOME/.cache/mneme/last-looked"
check "overview: the look written whole, no temporary file left beside it" \
  test "$(compgen -G "$HOME/.cache/mneme/last-looked*")" = "$HOME/.cache/mneme/last-looked"
output=$(signed_out "$COLLECT" 2>&1) || true
check "changed: since the last look" contains "# Changed since you last looked ($(date +%F) "
output=$(signed_out "$COLLECT" needs-you 2>&1) && code=0 || code=$?
check "needs-you: exit 0, every item, counted" test "$code" -eq 0 -a \
  "$(sections)" = "# Needs you" -a "$(grep -c '^[0-9]*\. ' <<<"$output")" -eq 7
check "needs-you: by project, by goal, with the overview's numbers" \
  contains $'# Needs you, 7 item(s) in 3 project(s)\n## nodataxyz/docsrepo · ~/src/GitHub/nodataxyz/docsrepo/notes/TODO.md\n### No goal\n1. ? A question in a repository\'s own notebook?\n## nodataxyz/goals · ~/GitHub/nodataxyz/notebooks/goals/TODO.md\n### Goal: Ship the desk\n2. ? Which port? Recommended: 8080.\n5. ! @laptop Grant the desk\'s token.\n### No goal\n3. ? A question of no goal.\n## nodataxyz/project · ~/GitHub/nodataxyz/notebooks/project/TODO.md\n### No goal\n4. ? A question for the user, folded onto one line. Recommended: yes.\n6. ! An action only the user can do.\n7. ! Open Settings → Users: an arrow inside the text.'
output=$(signed_out "$COLLECT" 2>&1) || true
check "at risk: health's problems, a sentence each, where to look left to the detail" \
  contains "- backup: last success 3 d ago."
check "at risk: folio check's findings in one line, by kind" \
  contains "- notebooks (\`folio check\`): stray folder (nodataxyz/binary, nodataxyz/unmanaged); orphan (nodataxyz/broken, nodataxyz/goals, nodataxyz/project); not a git repository (nodataxyz's store)."
# shellcheck disable=SC2016 # Python code: its backquotes are text
check "at risk: a failed unit named ok… is a problem" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from health import health_problems
findings = [("user services", "okta.service failed"), ("backup", "ok, last success 0 d ago")]
assert health_problems(findings) == ["- user services: okta.service failed."]
from health import detail_problems
assert detail_problems([("backup", "ok, last success 0 d ago")]) == ["- All healthy."]
from pathlib import Path
store = Path.home() / "notes"
syncs = [("notebooks", f"{store}/o/notebooks: last sync failed at 2026-01-01 10:00:00: rejected, newer"),
         ("notebooks", f"{store}/p/notebooks: last sync failed at 2026-01-01 11:00:00: rejected")]
assert health_problems(syncs) == ["- notebooks (`folio check`): last sync failed (o\x27s store, p\x27s store)."]
assert detail_problems(syncs)[1:] == [
    "  - o\x27s store: last sync failed at 2026-01-01 10:00:00: rejected, newer",
    "  - p\x27s store: last sync failed at 2026-01-01 11:00:00: rejected"]
assert health_problems([("backup", "ok, last success 0 d ago")]) == []
from health import name_folio_path
from pathlib import Path
home = str(Path.home())
assert name_folio_path(f"{home}/notes/acme/notebooks/finn") == "acme/finn"
assert name_folio_path(f"{home}/notes/acme/notebooks") == "acme\x27s store"
assert name_folio_path(f"{home}/elsewhere") == "~/elsewhere"
from health import name_some
assert name_some(["a", "b"]) == "a, b"
assert name_some([str(n) for n in range(7)]) == "0, 1, 2, 3, 4 and 2 more"
' "$(dirname "$COLLECT")"
# shellcheck disable=SC2016 # Python code: its backquotes are text
check "waits on you: order, Dependabot grouped, the first 5 questions, the rest counted" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from waiting import Group, Item, Waiting, render_needs_you, render_waits_on_you
def pull_request(repository, number, title, author):
    return Item(f"{repository}#{number} {title}", f"u{number}", repository, number, author)
bot = "dependabot[bot]"
pull_requests = [Group("## Review requested", [
    pull_request("o/a", 1, "Fix", "me"), pull_request("o/b", 2, "Bump x", bot),
    pull_request("o/c", 3, "Doc", "me"), pull_request("o/b", 4, "Bump y", bot),
], waits_for="review")]
def todo(project, *items):
    return Group(f"### {project} · p", [Item(text, "p", goal=goal) for text, goal in items], project=project)
todo_files = [
    todo("o/other", ("? Other question", "Goal B"), ("? Question of no goal", "")),
    todo("o/first", *((f"? Question {n}", "Goal A") for n in range(1, 6))),
]
waiting = Waiting(pull_requests=pull_requests, todo_files=todo_files)
lines = render_waits_on_you(waiting, ["o/first"])
assert lines[1:] == [
    "1. ? Question 1 · o/first › Goal A · p", "2. ? Question 2 · o/first › Goal A · p",
    "3. ? Question 3 · o/first › Goal A · p", "4. ? Question 4 · o/first › Goal A · p",
    "5. ? Question 5 · o/first › Goal A · p",
    "… and 5 more: `/triage`",
], lines
waiting.pull_requests[0].items.append(pull_request("O/First", 5, "Feat", "me"))
every = render_needs_you(waiting, ["o/first"])  # collect.py needs-you
assert every == [
    "# Needs you, 11 item(s) in 5 project(s)",
    "## o/first · p", "### Goal: Goal A", *(f"{n}. ? Question {n}" for n in range(1, 6)),
    "### Pull requests", "11. O/First#5 Feat · your review · u5",
    "## o/a", "### Pull requests", "8. o/a#1 Fix · your review · u1",
    "## o/b", "### Pull requests",
    "9. o/b: 2 Dependabot pull requests (#2, #4) · your review · https://github.com/o/b/pulls/app%2Fdependabot",
    "## o/c", "### Pull requests", "10. o/c#3 Doc · your review · u3",
    "## o/other · p", "### Goal: Goal B", "6. ? Other question",
    "### No goal", "7. ? Question of no goal",
], every
waiting.pull_requests[0].items.pop()
pull_requests_only = Waiting(pull_requests=pull_requests)
assert render_waits_on_you(pull_requests_only, [])[1:] == [
    "No question or action: pull requests only.", "… and 3 more: `/triage`"]
assert render_waits_on_you(Waiting(), [])[1:] == ["Nothing waits on you."]
from waiting import collect_waiting
detail = collect_waiting(waiting)  # the detail: every item, Dependabot folded too
assert detail[1:5] == ["## Review requested", "- o/a#1 Fix · by me · u1",
    "- o/b: 2 Dependabot pull requests (#2, #4) · by dependabot[bot] · https://github.com/o/b/pulls/app%2Fdependabot",
    "- o/c#3 Doc · by me · u3"], detail
assert render_needs_you(Waiting(), [])[1:] == ["Nothing waits on you."]
' "$(dirname "$COLLECT")"

output=$("$COLLECT" detail 2>&1) && code=0 || code=$?
check "detail: exit 0" test "$code" -eq 0
check "detail: Done, Running, Waiting on you, Health" \
  test "$(sections)" = $'# Debrief\n# Done\n# Running\n# Waiting on you\n# Health'
detail_sections=$(sections)
week_sections=$(signed_out "$COLLECT" machine week 2>&1 | grep -E '^# ' | cut -d, -f1) || true
check "a period on the machine gives the detail: only Done reads it" \
  test "$week_sections" = "$detail_sections"

# Waiting on you
check "managed notebook listed" contains "### nodataxyz/project · $store/project/TODO.md"
check "a clone's local notebook listed" contains "### nodataxyz/docsrepo · $docs_repo/notes/TODO.md"
check "questions before actions" contains $'- ? A question for the user, folded onto one line. Recommended: yes.\n- ! An action only the user can do.'
check "ticked item left out" lacks "ticked"
check "answered item left out" lacks "A question the user answered"
check "an arrow inside an item's text is no answer" contains "- ! Open Settings → Users"
check "other TODO sections left out" lacks "agent's own item"
check "unmanaged TODO.md left out" lacks "An item of an unmanaged file"
check "unreadable TODO.md reported, the rest still read" contains "- not read: $store/broken/TODO.md: "
check "a folder that is no notebook left out" lacks "$store/binary/TODO.md"
check "missing store: not set up" contains "- not set up: no notebook store at ~/*/dixie6502/notebooks"
check "the fixture passes memo's own check" \
  "$REPO_DIR/plugins/memo/skills/todo/scripts/todo.sh" check "$store/project/TODO.md"
check "review requested group" contains "## Review requested from dixie6502"
check "approved group" contains "## Approved, waiting for your merge"
check "go repository group" contains "## nodataxyz/mneme, waiting for your go"
check "signed in: every pull request group read" pull_requests_read

# Health: its problems only, where to look kept.
health=$(sed -n '/^# Health/,$p' <<<"$output")
check "stale backup" contains "- backup: last success 3 d ago, see ~/.cache/logbook/log/run.log."
check "folio check's findings in one line, by kind, every notebook named" contains \
  "- notebooks (\`folio check\`): stray folder (nodataxyz/binary, nodataxyz/unmanaged); orphan (nodataxyz/broken, nodataxyz/goals, nodataxyz/project); not a git repository (nodataxyz's store)."
check "each finding in full under it, an orphan's fix included" \
  grep -q "^  - nodataxyz/broken: orphan, .*: folio mv $HOME/GitHub/nodataxyz/broken <new folder>, or folio forget " <<<"$health"
check "every check set up and read" \
  test -z "$(grep -e '^- not set up:' -e '^- not read:' <<<"$health")"
check "the checks found ok left out" test -z "$(grep -e '^- folio-sync: ok' -e '^- user services: ok' <<<"$health")"

# One repository: a clone of nodataxyz/mneme (a go repository) named project, whose
# notebook is the store's project/; another clone in the other layout, without a remote.
clone=$HOME/GitHub/nodataxyz/project
git init -q "$clone"
git -C "$clone" remote add origin https://github.com/nodataxyz/mneme.git
git init -q "$HOME/src/GitHub/dixie6502/local"

output=$("$COLLECT" project 2>&1) && code=0 || code=$?
check "repository by name: exit 0" test "$code" -eq 0
check "repository: three sections, no Health" test "$(sections)" = $'# Debrief\n# Done\n# Running\n# Waiting on you'
check "repository: Done covers the clone only" contains "# Done, $clone, "
check "repository: titled with its folder and the day" contains "# Debrief, ~/GitHub/nodataxyz/project, $(date +%F)"
check "repository: its own notebook's items" \
  contains "### nodataxyz/project · $store/project/TODO.md"
check "repository: other notebooks left out" lacks "$store/binary"
check "repository: its go group" contains "## nodataxyz/mneme, waiting for your go"
check "repository: every pull request group read" pull_requests_read
check "repository: a fork's upstream of another owner left out" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from waiting import owned_repositories
names = {"nodataxyz/project", "example/upstream"}
assert owned_repositories(names, ["NodataXYZ"]) == ["nodataxyz/project"]
' "$(dirname "$COLLECT")"
output=$(signed_out "$COLLECT" nodataxyz/project 2>&1) || true
check "repository by owner/name" contains "# Done, $clone, "
output=$(signed_out "$COLLECT" "$clone" 2>&1) || true
check "repository by path" contains "# Done, $clone, "
output=$(signed_out "$COLLECT" local 2>&1) || true
check "repository without a GitHub remote: said, notebook still looked up" contains \
  $'# Waiting on you\n- not set up: no GitHub remote of DEBRIEF_OWNERS\n## Questions and actions in the notebooks\n- not set up: folio: '
output=$(cd "$clone" && signed_out "$COLLECT" week 2>&1) || true
check "inside a clone: that repository by default" contains "# Done, $clone, "
for target in machine local now needs-you; do
  exits "inside a clone: $target refused" 1 env -C "$clone" "$COLLECT" "$target"
done
exits "no such clone" 1 "$COLLECT" nowhere
git init -q "$HOME/src/GitHub/dixie6502/project"
exits "two clones of one name" 1 "$COLLECT" project
# Signed out: GitHub allows 30 searches a minute, and pre-commit may run this twice.
in_clone() { (cd "$clone" && "$@"); }
exits "inside a clone, its own name despite a namesake" 0 in_clone signed_out "$COLLECT" project
git init -q "$store"
exits "a notebook store is not a clone" 1 "$COLLECT" notebooks
for repository in src/GitHub/nodataxyz/.github .cache/nodataxyz/project; do
  git init -q "$HOME/$repository"
done
outside_home=$(mktemp -d)
git init -q "$outside_home/linked"
ln -s "$outside_home/linked" "$HOME/src/GitHub/nodataxyz/linked"
check "lookups: dot-named, hidden folder, symlink outside home, empty folder" \
  env -C "$clone" python3 -I -c '
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from collect import find_clones, find_repo_root
home = Path.home().resolve()
assert find_clones(".github") == find_clones("nodataxyz/.github") == [home / "src/GitHub/nodataxyz/.github"]
assert find_clones("nodataxyz/project") == [home / "GitHub/nodataxyz/project"], "a clone in .cache"
assert find_clones("linked") == [Path(sys.argv[2]).resolve() / "linked"]
assert find_repo_root("") is None, "a session without a folder is the current clone"
' "$(dirname "$COLLECT")" "$outside_home"
rm -rf -- "$outside_home"
exits "an empty repository name is a usage error" 64 "$COLLECT" ""
for word in repo session; do
  exits "the old $word scope is a usage error" 64 "$COLLECT" "$word"
done

output=$(signed_out "$COLLECT" detail 2>&1) && code=0 || code=$?
check "no gh login: exit 0" test "$code" -eq 0
for group in "Review requested from dixie6502" "Approved, waiting for your merge" \
  "nodataxyz/mneme, waiting for your go"; do
  check "no gh login: $group says not read" contains $'## '"$group"$'\n- not read: '
done
check "no gh login: notebooks still read" contains "- ! An action only the user can do."

# Mid-move, a store in each layout: both are read, a notebook in both once (the
# first's); a notebooks/ folio did not mark is not.
mkdir -p "$HOME/notes/nodataxyz" "$HOME/Other/nodataxyz/notebooks/unmarked"
cp -r "$store" "$HOME/notes/nodataxyz/notebooks"
mkdir -p "$HOME/notes/nodataxyz/notebooks/moved"
touch "$HOME/notes/nodataxyz/notebooks/moved/.notebook"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] ? Moved already?' \
  >"$HOME/notes/nodataxyz/notebooks/moved/TODO.md"
cp "$store/project/TODO.md" "$HOME/Other/nodataxyz/notebooks/unmarked/TODO.md"
output=$(signed_out "$COLLECT" detail 2>&1) || true
check "store by role read" contains "### nodataxyz/moved · $HOME/notes/nodataxyz/notebooks/moved/TODO.md"
check "store beside the clones still read" contains "### nodataxyz/project · $store/project/TODO.md"
check "a notebook in both stores read once, the first store's" \
  lacks "$HOME/notes/nodataxyz/notebooks/project/TODO.md"
check "unmarked notebooks/ left out" lacks "unmarked"
printf '%s\n' '- [ ] Late task due 2020-01-01' >>"$docs_repo/notes/TODO.md"

# Settings missing
output=$(DEBRIEF_USER_LOGIN='' signed_out "$COLLECT" detail 2>&1) || true
check "no user login: said in its group" \
  contains $'## Review requested from you\n- not set up: DEBRIEF_USER_LOGIN is not set'
output=$(DEBRIEF_OWNERS='' signed_out "$COLLECT" detail 2>&1) || true
check "no owners: the section says so" \
  contains $'# Waiting on you\n- not set up: DEBRIEF_OWNERS is not set\n# Health'
output=$(DEBRIEF_OWNERS='' LOGBOOK_BACKUP_DIR='' signed_out "$COLLECT" detail 2>&1) || true
check "no backup setting: not set up" \
  contains "- not set up: backup (no LOGBOOK_BACKUP_DIR, logbook's stores and auto memory exist only on this host)."
rm -r "$HOME/logbook/log"
output=$(DEBRIEF_OWNERS='' signed_out "$COLLECT" detail 2>&1) || true
check "logbook absent: not set up, not a failure" contains "- not set up: backup (no logbook log on this host)."
output=$(PATH=/usr/bin:/bin signed_out python3 "$COLLECT" detail 2>&1) && code=0 || code=$?
check "folio absent: exit 0, not set up, in one line" test "$code" -eq 0 -a \
  "$(grep -c '^- not set up: .*notebooks (folio is not installed); folio-sync (folio is not installed)' <<<"$output")" -eq 1

exits "a bad period is a usage error" 64 "$COLLECT" machine bad-period

# What now: the focus list's projects with their goals, then the others active this
# week; goals read from each notebook's TODO.md, done tasks from its history.
soon=$(date -d '+3 days' +%F)
mkdir -p "$HOME/.config/mneme" "$HOME/notes/nodataxyz/notebooks/onlythere"
touch "$HOME/notes/nodataxyz/notebooks/onlythere/.notebook"  # in the other layout's store only
printf '%s\n' '# My order' nodataxyz/project nodataxyz/ancient nodataxyz/ghost nodataxyz/onlythere \
  nodataxyz/docsrepo nodataxyz/broken >"$HOME/.config/mneme/focus"
printf -- '---\ncreated: 2026-12-01\n---\n# Client X\n\n#client\n\nWhat we know.\n' >"$store/client-x.md"
# Commit <paths...> to the store <days> ago: its notebook work.
commit_notes() {
  local days=$1 when
  shift
  when=$(date -d "$days days ago" -R)
  git -C "$store" add -- "$@"
  GIT_AUTHOR_DATE=$when GIT_COMMITTER_DATE=$when git -C "$store" commit -q -m notes -- "$@"
}
commit_notes 10 client-x.md
touch "$store/client-x.md"  # a pull's or a move's file time: no work
# project's TODO.md two days ago: a task done since, a goal closed since.
cat >"$store/project/TODO.md" <<TODO
<!-- managed by /todo -->
# TODO

- [ ] ! An action only the user can do.
- [ ] Bump the dependencies.

## Due soon · [[due-soon]] due $soon
- [ ] A task for the goal.
- [ ] ! An action for the goal.
- [ ] ? Answered? Recommended: yes.
- [ ] Overdue work. due 2020-01-01
  A detail line after the date.

## Spike
- [ ] Try it.

## Polish
- [ ] Keep it.
- [ ] Drop it.

TODO
commit_notes 2 project/TODO.md
cat >"$store/project/TODO.md" <<TODO
<!-- managed by /todo -->
# TODO

- [ ] ! An action only the user can do.

## Due soon · [[due-soon]] due $soon
- [ ] ! An action for the goal.
- [ ] ? Answered? Recommended: yes. → yes
- [ ] Overdue work. due 2020-01-01
  A detail line after the date.

## Past due due 2020-01
- [x] Ticked: its goal has no open task.

## Polish due 2099-01-01
- [ ] Keep it.

TODO
mkdir -p "$store/old" "$store/tool" "$store/held"
touch "$store/held/.notebook"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] Held back. due 2020-01-01' \
  >"$store/held/TODO.md"
touch -d '60 days ago' "$store/old/.notebook"
touch "$store/tool/.notebook"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' \
  '- [ ] ! An action of a tool.' >"$store/tool/TODO.md"
tool=$HOME/src/GitHub/nodataxyz/tool
git init -q "$tool"
printf '# Tool\n' >"$tool/README.md"
git -C "$tool" add README.md
GIT_COMMITTER_DATE=$(date -d '12 days ago' -R) git -C "$tool" commit -q -m "Add the README"
git -C "$tool" -c user.name='dependabot[bot]' commit -q --allow-empty -m "Bump a dependency"
echo "work in progress" >>"$tool/README.md"
git -C "$tool" stash -q
# Clones worked on today and 3 days ago.
for name in fresh recent; do
  mkdir -p "$store/$name" && touch "$store/$name/.notebook"
  git init -q "$HOME/src/GitHub/nodataxyz/$name"
done
GIT_COMMITTER_DATE=$(date -d '2 minutes ago' -R) git -C "$HOME/src/GitHub/nodataxyz/fresh" commit -q --allow-empty -m today
GIT_COMMITTER_DATE=$(date -d '3 days ago' -R) git -C "$HOME/src/GitHub/nodataxyz/recent" commit -q --allow-empty -m earlier
# A quiet clone whose sibling (its name plus "-site") has a session today, with a
# session too short to be work, and whose notebook changed today along another's (a
# note moved across notebooks).
mkdir -p "$store/calm"
touch -d '60 days ago' "$store/calm/.notebook"
echo "A link, rewritten." >"$store/calm/calm.md"
echo "A note moved here." >"$store/old/moved.md"
commit_notes 0 calm/calm.md old/moved.md
# Today too, a commit shared by a recent project and a paused one: no one's work.
echo "A note moved here." >"$store/recent/moved.md"
echo "A note moved away." >"$store/held/moved.md"
commit_notes 0 recent/moved.md held/moved.md
calm=$HOME/src/GitHub/nodataxyz/calm
git init -q "$calm"
GIT_COMMITTER_DATE=$(date -d '60 days ago' -R) git -C "$calm" commit -q --allow-empty -m old
# Writes a transcript of a session in folder $1, prompted $2 ago, replied to $3 ago
# (default: now), last written now; the prompt typed, or relayed by another session
# with RELAYED=1. Millisecond times, as Claude Code writes them.
write_session() {
  local folder=$HOME/.claude/projects/${1//[^A-Za-z0-9]/-} when='+%FT%T.%3NZ'
  mkdir -p "$folder"
  local origin='{"kind":"human"}'
  [[ -n ${RELAYED:-} ]] && origin='{"kind":"peer","from":"uds:/run/user/1/cc-socks/1.sock"}'
  printf '{"type":"user","origin":%s,"cwd":"%s","timestamp":"%s","message":{"content":"work"}}
{"type":"assistant","cwd":"%s","timestamp":"%s","message":{"content":"done"}}
' "$origin" "$1" "$(date -u -d "$2 ago" "$when")" "$1" "$(date -u -d "${3:-0 seconds} ago" "$when")" \
    >"$folder/$RANDOM.jsonl"
}
write_session "$calm-site" '10 minutes'
write_session "$calm" '30 seconds'
# A clone quiet for 60 days but worked on today in a worktree beside it, by a
# session another one drove.
mkdir -p "$store/branched" && touch "$store/branched/.notebook"
branched=$HOME/src/GitHub/nodataxyz/branched
git init -q "$branched"
GIT_COMMITTER_DATE=$(date -d '60 days ago' -R) git -C "$branched" commit -q --allow-empty -m old
git -C "$branched" worktree add -q "$branched-feature"
RELAYED=1 write_session "$branched-feature" '10 minutes' '1 minute'
# A clone quiet for 60 days, worked on today in a worktree inside it, removed since.
mkdir -p "$store/pruned" && touch "$store/pruned/.notebook"
git init -q "$HOME/src/GitHub/nodataxyz/pruned"
GIT_COMMITTER_DATE=$(date -d '60 days ago' -R) git -C "$HOME/src/GitHub/nodataxyz/pruned" commit -q --allow-empty -m old
write_session "$HOME/src/GitHub/nodataxyz/pruned/.claude/worktrees/gone" '20 minutes'
# A clone quiet for 60 days, whose session of 20 days ago was opened today for a
# quick question: its transcript written now, by a short exchange, then records of
# no time (a title).
mkdir -p "$store/reopened" && touch "$store/reopened/.notebook"
reopened=$HOME/src/GitHub/nodataxyz/reopened
git init -q "$reopened"
GIT_COMMITTER_DATE=$(date -d '60 days ago' -R) git -C "$reopened" commit -q --allow-empty -m old
write_session "$reopened" '481 hours' '480 hours'  # 20 days ago, an hour long
for transcript in "$HOME/.claude/projects/${reopened//[^A-Za-z0-9]/-}"/*.jsonl; do
  printf '{"type":"user","origin":{"kind":"human"},"timestamp":"%s","message":{"content":"quick"}}
{"type":"assistant","timestamp":"%s","message":{"content":"answer"}}
{"type":"custom-title","customTitle":"reopened"}
' "$(date -u -d '30 seconds ago' +%FT%T.%3NZ)" "$(date -u -d '20 seconds ago' +%FT%T.%3NZ)" >>"$transcript"
done
# A clone last committed 40 days ago, whose notebook alone changed 2 days ago.
mkdir -p "$store/planned" && touch "$store/planned/.notebook"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' >"$store/planned/TODO.md"
commit_notes 2 planned/TODO.md
git init -q "$HOME/src/GitHub/nodataxyz/planned"
GIT_COMMITTER_DATE=$(date -d '40 days ago' -R) git -C "$HOME/src/GitHub/nodataxyz/planned" commit -q --allow-empty -m old
# A clone committed to, last committed 120 days ago: past the first lookback.
mkdir -p "$store/ancient" && touch "$store/ancient/.notebook"
printf '%s\n' '<!-- managed by /todo -->' '# TODO' '' '- [ ] Old work.' >"$store/ancient/TODO.md"
git init -q "$HOME/src/GitHub/nodataxyz/ancient"
GIT_COMMITTER_DATE=$(date -d '120 days ago' -R) git -C "$HOME/src/GitHub/nodataxyz/ancient" commit -q --allow-empty -m old
commit_notes 0 project/TODO.md  # folio-sync's commit of the edits
printf '{"time": "%s", "commits": {}}\n' "$(date -d '1 day ago' -Iseconds)" \
  >"$HOME/.cache/mneme/last-looked"
output=$(quiet_gh "$COLLECT" 2>&1) || true  # GitHub read in full: the look recorded
check "changed: a goal's tasks done since the last look" \
  contains "- nodataxyz/project › Due soon: 1 done: A task for the goal."
check "changed: a goal gone, closed" contains "- nodataxyz/project › Spike (goal closed): 1 done: Try it."
check "changed: a task of no goal done, on the project's own line" contains "- nodataxyz/project: 1 done: Bump the dependencies."
check "changed: a goal given a date is not closed" contains "- nodataxyz/project › Polish: 1 done: Drop it."
check "changed: an answered task is not done" screen_lacks "Answered? Recommended: yes. → yes"
check "at risk: past-due goal, a sentence" contains "- nodataxyz/project › Past due: this goal was due on 2020-01-01, still open."
check "at risk: past-due item, under its goal, no path" contains '- nodataxyz/project › Due soon: “Overdue work” was due on 2020-01-01.'
check "at risk: a clone's own notebook's past-due item" contains '- nodataxyz/docsrepo: “Late task” was due on 2020-01-01.'
check "at risk: a project neither in focus nor active stays out of sight" screen_lacks "Held back"
check "at risk: a goal due soon is not yet wrong" screen_lacks "Due soon: past due"
output=$(quiet_gh "$COLLECT" 2>&1) || true
check "changed: nothing done twice" screen_lacks "done: A task for the goal"
# A recorded commit gone (a rebase): read from the last commit before the look.
printf '{"time": "%s", "commits": {"%s": "%s"}}\n' "$(date -d '1 day ago' -Iseconds)" \
  "$store" "$(printf '%040d' 0)" >"$HOME/.cache/mneme/last-looked"
output=$(quiet_gh "$COLLECT" 2>&1) || true
check "changed: a recorded commit gone, read from before the look" \
  contains "- nodataxyz/project › Due soon: 1 done: A task for the goal."
# git unable to read a notebook's history: said; that store keeps its cursor (none
# recorded: no commit, since the look), the others and the pull requests move on.
look_time=$(date -d '1 day ago' -Iseconds)
printf '{"time": "%s", "cursors": {}}\n' "$look_time" >"$HOME/.cache/mneme/last-looked"
git -C "$docs_repo" commit -q --allow-empty -m notes  # a readable notebook repository
chmod 000 "$store/.git/objects"
output=$(quiet_gh "$COLLECT" 2>&1) || true
chmod 755 "$store/.git/objects"
check "changed: a notebook git cannot read, said first" \
  test "$(sed -n '/^# Changed since/{n;p}' <<<"$output" | cut -d: -f1-2)" = \
  "- ~/GitHub/nodataxyz/notebooks: not read"
check "changed: a notebook git cannot read, said once" \
  test "$(grep -c ': not read: fatal' <<<"$output")" -eq 1
check "changed: a notebook git cannot read keeps its look, the others move on" python3 -I -c '
import json, sys
from datetime import datetime
record = json.load(open(sys.argv[1]))
assert record["time"] != sys.argv[2], "the pull requests read: moved on"
store, docs = record["cursors"][sys.argv[3]], record["cursors"][sys.argv[4]]
assert not store["commit"], record
assert datetime.fromisoformat(store["since"]) == datetime.fromisoformat(sys.argv[2]), record
assert docs["commit"] and datetime.fromisoformat(docs["since"]) > datetime.fromisoformat(sys.argv[2]), record
' "$HOME/.cache/mneme/last-looked" "$look_time" "$store" "$docs_repo"
look=$(cat "$HOME/.cache/mneme/last-looked")
output=$(DEBRIEF_OWNERS='' quiet_gh "$COLLECT" 2>&1) || true
check "changed: no owners, said, the look kept" test "$(cat "$HOME/.cache/mneme/last-looked")" = "$look" -a \
  "$(sed -n '/^# Changed since/{n;p}' <<<"$output")" = "- not set up: DEBRIEF_OWNERS is not set"
output=$(signed_out "$COLLECT" now 2>&1) && code=0 || code=$?
check "now: exit 0, its sections" test "$code" -eq 0 -a \
  "$(sections)" = $'# Debrief\n# Focus\n# Others active this week'
check "now: titled what now" contains "# Debrief, $(hostname), what now ($(date +%F) "
check "now: the focus list's projects in its order, a line each: its tasks of no goal, then its goals" \
  contains $'# Focus\n- nodataxyz/project: 1 open, 1 on you · Due soon (3 open, 1 on you, due '"$soon"$' (3 d)) · Past due (done?, due 2020-01-01 ('
check "now: a project in the other layout's store, without a TODO.md" contains $'\n- nodataxyz/onlythere · no TODO.md: `/todo init`\n'
check "now: a project with no goal, its open tasks" contains $'\n- nodataxyz/docsrepo: 2 open, 1 on you\n'
check "now: a TODO.md not read is not said empty" contains $'\n- nodataxyz/broken · TODO.md not read (Waits on you says why)\n'
check "now: the focus list's lines naming no project" contains $'\n- no such project: nodataxyz/ghost: `/todo focus`\n'
check "now: an owner without a store said under Focus, before the others active" \
  contains $'\n- dixie6502: not set up: no notebook store at ~/*/dixie6502/notebooks\n# Others active this week'
check "now: the focus list passes memo's own check" \
  "$REPO_DIR/plugins/memo/skills/todo/scripts/todo.sh" focus check
# calm's sibling and short sessions and shared store commit, recent's commit shared
# with another project, reopened's old session reopened briefly, tool's bot commit
# and stash, client-x's file time: all today, no work. Work: a removed worktree's
# session (pruned) now, a relayed one (branched) a minute ago, fresh's commit two
# minutes ago, planned's notebook 2 days ago, recent's clone 3 days ago.
check "now: the others worked on this week, latest first; a sibling's or short session, a session reopened, a commit shared with another notebook, file times, bots and the stash are no work" \
  contains $'# Others active this week\n- nodataxyz/pruned, nodataxyz/branched, nodataxyz/fresh, nodataxyz/planned, nodataxyz/recent'
check "now: a project in focus is not listed twice" \
  test "$(grep -c 'nodataxyz/project' <<<"$output")" -eq 1
check "projects: ages count calendar days" python3 -I -c '
import sys
from datetime import datetime
sys.path.insert(0, sys.argv[1])
from projects import days_since
now = datetime(2026, 1, 2, 0, 5).astimezone()
assert days_since(datetime(2026, 1, 1, 23, 55).astimezone(), now) == 1
assert days_since(datetime(2026, 1, 2, 0, 1).astimezone(), now) == 0
assert days_since(datetime(2026, 1, 3, 9, 0).astimezone(), now) == 0, "a clock ahead"
' "$(dirname "$COLLECT")"
mv "$HOME/.config/mneme/focus" "$HOME/.config/mneme/focus.kept"
output=$(signed_out "$COLLECT" now 2>&1) || true
check "now: no focus list yet, said" contains $'# Focus\n- no focus list yet: `/todo focus`'
mv "$HOME/.config/mneme/focus.kept" "$HOME/.config/mneme/focus"
output=$(DEBRIEF_OWNERS='' signed_out "$COLLECT" now 2>&1) || true
check "now: no owners, not set up" contains $'# Focus\n- not set up: DEBRIEF_OWNERS is not set'
# Resume: per goal, the first open task with a next step, its "Next: " detail line.
onlythere=$HOME/notes/nodataxyz/notebooks/onlythere
cat >"$onlythere/TODO.md" <<'TODO'
<!-- managed by /todo -->
# TODO

- [ ] Finish the parser: todo/parser.md
  Next: write the grammar tests.
- [ ] A later task.
  Next: not shown.

## Ship it
- [ ] ? Which port, asked above the task resumed?
- [ ] Wire the hook.
  Some detail first.
  Next: run the hook on a real edit.

## Plain
- [ ] No next step.
- [ ] Mentions Next: in its text, no step.
TODO
output=$(signed_out "$COLLECT" now 2>&1) || true
check "now: under a project, per goal its first task with a next step, then its title" contains \
  $'\n- nodataxyz/onlythere: 2 open · Ship it (2 open, 1 on you) · Plain (2 open)\n  - resume: write the grammar tests. · Finish the parser: todo/parser.md\n  - resume › Ship it: run the hook on a real edit. · Wire the hook.\n- nodataxyz/docsrepo'
check "now: a later task's next step not shown" screen_lacks "not shown."
check "now: next steps pass memo's own check" \
  "$REPO_DIR/plugins/memo/skills/todo/scripts/todo.sh" check "$onlythere/TODO.md"
sed -i 's/^  Next: write the grammar tests\.$/&\n  Next: a second one./' "$onlythere/TODO.md"
output=$("$REPO_DIR/plugins/memo/skills/todo/scripts/todo.sh" check "$onlythere/TODO.md" 2>&1) && code=0 || code=$?
check "check: a second next step for a task is a format error" \
  test "$code" -eq 1 -a "$(grep -c 'a second next step for this task' <<<"$output")" -eq 1
rm "$onlythere/TODO.md"
check "sessions: typed prompts, with an image or queued, and relayed ones; not a claude -p run's, a subagent's hand-back nor a task notification" python3 -I -c '
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from collect import read_session
fixture = Path(sys.argv[2])
turns = read_session(fixture, None).turns
assert turns == ["you: look", "you: also this", "relayed: a task", "relayed: a remote task",
                 "relayed: a queued task"], turns
neither = ("command", "scripted", "tool-result", "notification", "hand-back", "hand-back-queued")
path = Path.home() / "session.jsonl"  # the test home, removed at exit
path.write_text("".join(line for line in fixture.read_text().splitlines(keepends=True)
                        if json.loads(line)["uuid"] in neither))
assert not read_session(path, None).is_prompted, "no prompt, typed or relayed"
' "$(dirname "$COLLECT")" "$PROMPTS_FIXTURE"
check "sessions: the last work read from the end, past untimed records and a subagent's" python3 -I -c '
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from transcripts import TAIL_BYTES, parse_timestamp, read_last_work
reply = {"type": "assistant", "timestamp": "2026-01-01T10:05:00.000Z",
         "message": {"content": "a line\u2028separator, raw as Claude Code writes it"}}
side = {"type": "assistant", "timestamp": "2026-01-01T11:00:00.000Z", "isSidechain": True}
untimed_reply = {"type": "assistant", "timestamp": None}
title = {"type": "custom-title", "customTitle": "x" * 1000}
untimed = [json.dumps(title)] * (3 * TAIL_BYTES // 1000)  # past a growth
path = Path.home() / "tail.jsonl"  # the test home, removed at exit
records = [json.dumps(reply, ensure_ascii=False), json.dumps(side), json.dumps(untimed_reply)]
path.write_text("\n".join([*records, *untimed, "{\"type\":"]), encoding="utf-8")
assert read_last_work(path) == parse_timestamp(reply["timestamp"])
path.write_text("\n".join(untimed))
assert read_last_work(path) is None
' "$(dirname "$COLLECT")"
check "sessions: started in the period at its first prompt or reply, by the projects as by Done" python3 -I -c '
import json, sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from collect import Window, read_session
from transcripts import read_start
clone = Path("/nonexistent/clone")  # no git, not a test folder: the clone holding the cwd
since = datetime.fromisoformat("2026-01-08T00:00:00Z")
def record(kind, minutes):
    moment = (since + timedelta(minutes=minutes)).isoformat()
    if kind == "prompt":
        return {"type": "user", "origin": {"kind": "human"}, "cwd": str(clone), "timestamp": moment}
    return {"type": "assistant", "cwd": str(clone), "timestamp": moment}
path = Path.home() / "spanning.jsonl"  # the test home, removed at exit
records = [record("prompt", -1), record("reply", 1), record("reply", 30)]
path.write_text("\n".join(json.dumps(r) for r in records))
done = read_session(path, Window(since, since + timedelta(days=1)))
assert read_start(path, {clone}, since) == (clone, done.start) and done.is_kept(), done
' "$(dirname "$COLLECT")"
check "sessions: a recap alone in the period is no work" python3 -I -c '
import json, sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from collect import Window, read_session
records = [
    {"type": "user", "origin": {"kind": "human"}, "timestamp": "2026-01-01T10:00:00Z",
     "message": {"content": "work"}},
    {"type": "assistant", "timestamp": "2026-01-01T10:10:00Z", "message": {"content": "done"}},
    {"type": "system", "subtype": "away_summary", "timestamp": "2026-01-02T09:00:00Z",
     "content": "what happened"},
]
path = Path.home() / "recap.jsonl"  # the test home, removed at exit
path.write_text("\n".join(json.dumps(record) for record in records))
day = Window(datetime.fromisoformat("2026-01-02T00:00:00Z"), datetime.fromisoformat("2026-01-03T00:00:00Z"))
assert not read_session(path, day).is_kept()
assert read_session(path, None).end == datetime.fromisoformat("2026-01-01T10:10:00Z")
' "$(dirname "$COLLECT")"
check "sessions: short and test runs left out" python3 -I -c '
import sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from collect import Session
start = datetime(2026, 1, 1).astimezone()
def session(cwd, minutes):
    return Session("id", cwd=cwd, is_prompted=True, start=start, end=start + timedelta(minutes=minutes))
assert session("/home/x/src", 5).is_kept()
assert not session("/home/x/src", 1).is_kept(), "short"
assert not session("/tmp/run", 5).is_kept(), "/tmp"
assert not session(str(Path.home() / "tmp/run"), 5).is_kept(), "~/tmp"
' "$(dirname "$COLLECT")"

# One repository cloned twice: the ~/src clone counts, the other is said at risk.
git init -q "$HOME/GitHub/nodataxyz/fresh"
mkdir -p "$HOME/GitHub/nodataxyz/fresh/notes" && touch "$HOME/GitHub/nodataxyz/fresh/notes/.notebook"
check "projects: a repository cloned twice, the clone left out at risk and still covered from inside" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from projects import name_strays
from repositories import clones_named
from places import find_owner
from pathlib import Path
assert clones_named("nodataxyz", "fresh") == [(Path.home() / "src/GitHub/nodataxyz/fresh").resolve()]
strays = name_strays("nodataxyz", find_owner("nodataxyz"))
assert strays == ["nodataxyz/fresh: a clone left out, ~/GitHub/nodataxyz/fresh with its own notebook, not read (~/src/GitHub/nodataxyz/fresh counts)."], strays
import os
from collect import select_root
from projects import collect_projects
report = collect_projects(is_ci_read=False)
assert report.lines[-2:] == ["# Clones left out", "- " + strays[0]], report.lines
assert report.risks[0] == "- " + strays[0], report.risks
stray = (Path.home() / "GitHub/nodataxyz/fresh").resolve()
os.chdir(stray)  # inside the clone left out, it is the one covered
assert select_root("nodataxyz/fresh") == stray, select_root("nodataxyz/fresh")
' "$(dirname "$COLLECT")"
# Several clones left out: one At risk line, /debrief now lists them all.
git init -q "$HOME/GitHub/nodataxyz/docsrepo"
check "projects: several clones left out, one At risk line first" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from projects import STRAYS_SAID, collect_projects
report = collect_projects(is_ci_read=False)
assert report.risks[0] == f"- 2 {STRAYS_SAID}", report.risks
listed = report.lines[report.lines.index("# Clones left out") + 1:]
assert [line.split(":")[0] for line in listed] == ["- nodataxyz/docsrepo", "- nodataxyz/fresh"], listed
' "$(dirname "$COLLECT")"
rm -rf "$HOME/GitHub/nodataxyz/fresh" "$HOME/GitHub/nodataxyz/docsrepo"

if ((failures > 0)); then
  printf '%s check(s) failed; last output:\n%s\n' "$failures" "$output" >&2
  exit 1
fi
echo "all checks passed"
