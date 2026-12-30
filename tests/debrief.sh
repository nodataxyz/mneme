#!/usr/bin/env bash
# Checks debrief's reports from collect.py (the detail, a repository's) and what they
# share with the machine's screens (tests/screens.sh), run in a temporary $HOME holding fixture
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
signed_out() { GH_CONFIG_DIR=$HOME/no-gh GH_TOKEN='' GITHUB_TOKEN='' "$@"; }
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

# shellcheck disable=SC2016 # Python code: its backquotes are text
check "at risk: a failed unit named ok… is a problem" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from health import health_problems
findings = [("user services", "okta.service failed"), ("backup", "ok, last success 0 d ago")]
assert health_problems(findings) == ["user services (okta.service failed)"]
from health import detail_problems
assert detail_problems([("backup", "ok, last success 0 d ago")]) == ["- All healthy."]
from pathlib import Path
store = Path.home() / "notes"
syncs = [("notebooks", f"{store}/o/notebooks: last sync failed at 2026-01-01 10:00:00: rejected, newer"),
         ("notebooks", f"{store}/p/notebooks: last sync failed at 2026-01-01 11:00:00: rejected")]
assert health_problems(syncs) == ["notebooks (folio check)"]
assert detail_problems(syncs)[0] == "- notebooks (`folio check`): last sync failed (o\x27s store, p\x27s store)."
assert health_problems([("backup", "last success 5 d ago, see run.log"), ("folio-sync", "not set up: no folio")]) == [
    "backup (last success 5 d ago)", "folio-sync (not set up)"]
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
' "$(dirname "$COLLECT")"
# shellcheck disable=SC2016 # Python code: its backquotes are text
check "needs-you: by project, then goal in the file's order, Dependabot grouped, numbered as listed" python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
from waiting import Group, Item, Waiting, order_waits, render_needs_you
from todo_format import Item as Task
def pull_request(repository, number, title, author):
    return Item(f"{repository}#{number} {title}", f"u{number}", repository, number, author)
bot = "dependabot[bot]"
pull_requests = [Group("## Review requested", [
    pull_request("o/a", 1, "Fix", "me"), pull_request("o/b", 2, "Bump x", bot),
    pull_request("o/c", 3, "Doc", "me"), pull_request("o/b", 4, "Bump y", bot),
], waits_for="review")]
def todo(project, *items):
    return Group(f"### {project} · p", [Item(text, "p", task=Task(goal, text, text, 1, text)) for text, goal in items], project=project)
todo_files = [
    todo("o/other", ("? Other question", "Goal B"), ("? Question of no goal", "")),
    todo("o/first", ("? No goal", ""), ("? Question 2", "Goal A"), ("? Question 1", "Goal B"), ("! @laptop Do it", "Goal B")),
]
waiting = Waiting(pull_requests=pull_requests, todo_files=todo_files)
assert sum(p.count() for p in order_waits(waiting, [])) == 9
waiting.pull_requests[0].items.append(pull_request("O/First", 5, "Feat", "me"))
every = render_needs_you(waiting, ["o/first"])  # collect.py needs-you
assert every == [
    "# Needs you, 10 item(s) in 5 project(s)",
    "## o/first · p", "### Goal: Goal A", "1. ? Question 2",
    "### Goal: Goal B", "2. ? Question 1", "3. ! @laptop Do it",
    "### No goal", "4. ? No goal", "### Pull requests", "5. O/First#5 Feat · your review · u5",
    "## o/a", "### Pull requests", "6. o/a#1 Fix · your review · u1",
    "## o/b", "### Pull requests",
    "7. o/b: 2 Dependabot pull requests (#2, #4) · your review · https://github.com/o/b/pulls/app%2Fdependabot",
    "## o/c", "### Pull requests", "8. o/c#3 Doc · your review · u3",
    "## o/other · p", "### Goal: Goal B", "9. ? Other question",
    "### No goal", "10. ? Question of no goal",
], every
waiting.pull_requests[0].items.pop()
from waiting import collect_waiting
detail = collect_waiting(waiting)  # the detail: every item, Dependabot folded too
assert detail[1:5] == ["## Review requested", "- o/a#1 Fix · by me · u1",
    "- o/b: 2 Dependabot pull requests (#2, #4) · by dependabot[bot] · https://github.com/o/b/pulls/app%2Fdependabot",
    "- o/c#3 Doc · by me · u3"], detail
assert render_needs_you(Waiting(), [])[1:] == ["Nothing waits on you."]
' "$(dirname "$COLLECT")"

output=$("$COLLECT" detail 2>&1) && code=0 || code=$?
check "detail: exit 0" test "$code" -eq 0
check "detail: Done, Running, Waiting on you, At risk, Health" \
  test "$(sections)" = $'# Debrief\n# Done\n# Running\n# Waiting on you\n# At risk\n# Health'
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
for target in machine local needs-you ready; do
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

# Settings missing
output=$(DEBRIEF_USER_LOGIN='' signed_out "$COLLECT" detail 2>&1) || true
check "no user login: said in its group" \
  contains $'## Review requested from you\n- not set up: DEBRIEF_USER_LOGIN is not set'
output=$(DEBRIEF_OWNERS='' signed_out "$COLLECT" detail 2>&1) || true
check "no owners: the section says so" \
  contains $'# Waiting on you\n- not set up: DEBRIEF_OWNERS is not set\n# At risk\n- nothing\n# Health'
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

# The projects worked on this week.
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
mkdir -p "$store/old" "$store/tool" "$store/held"
touch "$store/held/.notebook"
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
# calm's sibling and short sessions and shared store commit, recent's commit shared
# with another project, reopened's old session reopened briefly, tool's bot commit
# and stash, client-x's file time: all today, no work. Work: a removed worktree's
# session (pruned) now, a relayed one (branched) a minute ago, fresh's commit two
# minutes ago, planned's notebook 2 days ago, recent's clone 3 days ago.
check "projects: worked on this week, latest first; a sibling's or short session, a session reopened, a commit shared with another notebook, file times, bots and the stash are no work" python3 -I -c '
import sys
from datetime import datetime
sys.path.insert(0, sys.argv[1])
from projects import find_active, read_projects
active = [p.name for p in find_active(read_projects().every, datetime.now().astimezone())]
assert active == ["pruned", "branched", "fresh", "planned", "recent"], active
' "$(dirname "$COLLECT")"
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
from projects import read_projects
assert read_projects().strays == strays
stray = (Path.home() / "GitHub/nodataxyz/fresh").resolve()
os.chdir(stray)  # inside the clone left out, it is the one covered
assert select_root("nodataxyz/fresh") == stray, select_root("nodataxyz/fresh")
' "$(dirname "$COLLECT")"
rm -rf "$HOME/GitHub/nodataxyz/fresh"

if ((failures > 0)); then
  printf '%s check(s) failed; last output:\n%s\n' "$failures" "$output" >&2
  exit 1
fi
echo "all checks passed"
