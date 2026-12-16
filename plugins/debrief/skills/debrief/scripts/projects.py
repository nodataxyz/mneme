"""The Projects section of /debrief's one screen and its At risk lines (the machine only).

Projects are computed, not listed by hand (memo's todo SKILL.md, Projects): in each
notebook store of DEBRIEF_OWNERS, every notebook folder and every reference note
tagged #project at the store's root. The store's PROJECTS.md adds what no data
shows: a project's section (Active: shown even when quiet, in the file's order;
Paused, Done: hidden), its due date, what a paused project waits for. A project's
goals are the headings of its notebook's TODO.md (memo's todo SKILL.md, Format).

Per project, read-only:
  - activity, counted in calendar days, the latest of:
      - with a clone, its commits (local and remote branches, bots and the stash
        left out) and its sessions of work (transcripts.is_work: prompted, typed
        or relayed, two minutes or longer), in the clone or any of its worktrees;
      - its notebook work: the notebook store's commits touching its home (its
        notebook or its note) and no other project's. A commit touching several
        (a note moved across notebooks, a sync of edits made in several) is no
        one's; file times are never read: a pull or a move rewrites them;
  - each goal's open tasks, its unanswered questions and actions on the user; a
    TODO.md still in the former format (You / Now / Next / Later) has no goals;
  - CI: each workflow's latest run on the clone's default branch (gh), shown
    projects only.

Shown: per project listed Active, in PROJECTS.md's order, one line with its goals
(open tasks, those on the user), or saying it has none; then, on one line, the
projects not listed worked on in the last QUIET_DAYS days (latest first), and the
paused on another.

At risk: a goal due within DUE_SOON_DAYS days with open tasks; past-due projects,
goals and items; a project the user committed to (listed Active)
with no activity for QUIET_DAYS days; a failed CI run; a PROJECTS.md line naming
no home, or a clone's notebook another store's PROJECTS.md lists first.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from health import run_command
from repositories import (
    COMMIT_REFS,
    GITHUB_REMOTE,
    NOTEBOOK_MARKER,
    clones_named,
    local_notebooks,
    shorten_home,
)
from transcripts import latest_work
from waiting import (
    STORE_TODO_FILES,
    TODO_FILE,
    TODO_MARKER,
    find_stores,
    no_store,
    read_setting,
    read_todo,
)

QUIET_DAYS = 7  # also how recent a project not listed must be to be shown
DUE_SOON_DAYS = 7
# Runs read per repository: enough to hold each workflow's latest.
RUNS_READ = 20
# memo's todo.sh owns these formats; this reads them as its check does.
PROJECTS_FILE = "PROJECTS.md"
PROJECT_TAG = re.compile(r"(^|\s)#project(\s|$)")
PROJECT_LINE = re.compile(r"^- ([A-Za-z0-9._-]+)(?:: (.+))?$")
DUE = re.compile(
    r"(?:^|\s)due\s+(\d{4}-\d{2})(-\d{2})?\.?\s*(?:→.*)?$"
)  # an answer after
# A goal's note link, after its name in its heading: " · [[<note>]]".
GOAL_NOTE = re.compile(r"\s+·\s+\[\[[^]]*\]\]")
# The heading of a TODO.md's tasks that serve no goal, last.
UPKEEP = "Upkeep"
# The sections of the former TODO.md format, shown as such until converted (/todo
# goals); to delete once every TODO.md is.
OLD_TODO_SECTIONS = {"You", "Now", "Next", "Later"}
HIDDEN_SECTIONS = ("Paused", "Done")
# A workflow run's conclusions that mean it failed (not success, skipped, neutral,
# cancelled, or waiting for an approval).
FAILED_CONCLUSIONS = ("failure", "timed_out", "startup_failure")
# Commits and transcripts read back first for a project's last activity; a clone's
# whole history is read only when it has no commit in that time.
ACTIVITY_LOOKBACK_DAYS = 90
BOT_SUFFIX = "[bot]"  # a bot's author name, as GitHub's apps sign


@dataclass
class Goal:
    name: str
    due: date | None
    open_tasks: int = 0
    on_user: int = 0  # of its open tasks, the unanswered questions and actions


@dataclass
class Project:
    owner: str
    name: str
    home: Path  # its notebook folder or its note
    clone: Path | None
    section: str | None = None  # in PROJECTS.md; None: not listed
    purpose: str = ""  # PROJECTS.md's: what a paused project waits for, else its aim
    due: date | None = None
    goals: list[Goal] | None = field(default_factory=list)  # None: former format
    listed_at: int = 0  # its line's number in PROJECTS.md
    listed_in: Path | None = None  # the store whose PROJECTS.md lists it
    last_activity: datetime | None = None
    failed_run: str = ""
    ci_not_read: str = ""  # why gh could not be read

    def is_committed(self) -> bool:
        """The user said it matters: listed Active."""
        return self.section == "Active"

    def is_shown(self, now: datetime) -> bool:
        """Listed Active, or not listed and active in QUIET_DAYS days."""
        return self.is_committed() or (
            self.section is None
            and self.last_activity is not None
            and days_since(self.last_activity, now) < QUIET_DAYS
        )


def days_since(moment: datetime, now: datetime) -> int:
    """Calendar days from moment to now, in now's time zone: yesterday evening is 1."""
    days = (now.date() - moment.astimezone(now.tzinfo).date()).days
    return max(0, days)  # a commit dated ahead (another clock) is today's


def parse_due(text: str) -> tuple[str, date | None]:
    """(text without its due date and final period, the date); a month is its 1st."""
    match = DUE.search(text)
    day = None
    if match:
        try:
            day = date.fromisoformat(match[1] + (match[2] or "-01"))
            text = text[: match.start()]
        except ValueError:
            pass  # memo's check reports it
    return text.rstrip(" ."), day


def format_due(day: date, today: date) -> str:
    """'due <day> (<days left> d)'."""
    return f"due {day} ({(day - today).days} d)"


def count(number: int, noun: str) -> str:
    """'1 <noun>', '<number> <noun>s'."""
    return f"{number} {noun}{'' if number == 1 else 's'}"


def git(clone: Path, *arguments: str) -> str:
    """git's output in clone, stripped; empty on any failure."""
    is_ok, output, _ = run_command(["git", "-C", str(clone), *arguments])
    return output.strip() if is_ok else ""


def find_clone(owner: str, name: str) -> Path | None:
    """The one clone of <owner>/<name>; none, or several, is no clone."""
    clones = clones_named(owner, name)
    return clones[0] if len(clones) == 1 else None


def is_project_note(note: Path) -> bool:
    """Tagged #project on the first non-blank line after its title, as memo reads it."""
    try:
        lines = note.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:  # a broken link, or gone since the glob
        return False
    titles = [number for number, line in enumerate(lines) if line.startswith("# ")]
    after_title = (
        [line for line in lines[titles[0] + 1 :] if line.strip()] if titles else []
    )
    return bool(after_title) and bool(PROJECT_TAG.search(after_title[0]))


def find_projects(owner: str, store: Path, local: set[str]) -> dict[str, Project]:
    """The store's notebooks and #project notes, by name; no note of a local name."""
    projects: dict[str, Project] = {}
    for marker in sorted(store.glob(f"*/{NOTEBOOK_MARKER}")):
        name = marker.parent.name
        projects[name] = Project(owner, name, marker.parent, find_clone(owner, name))
    for note in sorted(store.glob("*.md")):
        if note.name == PROJECTS_FILE or note.stem in projects or note.stem in local:
            continue
        if is_project_note(note):
            projects[note.stem] = Project(owner, note.stem, note, None)
    return projects


def read_projects_file(store: Path, projects: dict[str, Project]) -> list[str]:
    """Apply PROJECTS.md; return the risks of its lines not shown."""
    path = store / PROJECTS_FILE
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []  # a store with nothing to add
    except (OSError, UnicodeDecodeError) as error:
        return [f"{path}: not read: {error}"]
    if not lines or lines[0] != TODO_MARKER:
        return []
    unshown: list[str] = []
    section, project = "", None
    for number, line in enumerate(lines, 1):
        if line.startswith("## "):
            section, project = line[3:].strip(), None
        elif match := PROJECT_LINE.match(line):
            project = projects.get(match[1])
            if project is not None and project.listed_in not in (None, store):
                unshown.append(  # a local notebook: the owner's, in any store's file
                    f"{path}: {match[1]} already listed in"
                    f" {project.listed_in / PROJECTS_FILE}: its line is not shown"
                )
                continue
            if project is None:
                if section != "Done":  # a done project's home may be gone
                    unshown.append(
                        f"{path}: {match[1]} has neither a notebook nor a #project"
                        " note: its line is not shown"
                    )
                continue
            project.section, project.listed_at = section, number
            project.listed_in = store
            project.purpose, project.due = parse_due(match[2] or "")
        elif not line.startswith((" ", "\t")):
            project = None
    return unshown


def read_items(
    todo_files: list[Path], projects: dict[str, Project], today: date
) -> list[str]:
    """Read each project's goals from its notebook's TODO.md, with their open tasks;
    return the past-due items."""
    past_due = []
    by_file = {project.home / TODO_FILE: project for project in projects.values()}
    for todo_file in todo_files:
        try:
            headings, items = read_todo(todo_file)
        except (OSError, UnicodeDecodeError):
            continue  # the Waiting on you section reports it
        project = by_file.get(todo_file)
        # Former format: every heading one of its sections (a goal may be named so).
        is_old = bool(headings) and set(headings) <= OLD_TODO_SECTIONS
        goals = {
            heading: Goal(*parse_due(GOAL_NOTE.sub("", heading)))
            for heading in headings
            if not is_old and heading != UPKEEP
        }
        # A paused or done project's items wait with it.
        is_waiting = project is not None and project.section in HIDDEN_SECTIONS
        for item in items:
            if goal := goals.get(item.section):
                goal.open_tasks += 1
                goal.on_user += item.is_on_user()
            text, due = parse_due(item.title)  # on its own line, as memo reads it
            if due and due < today and not is_waiting:
                past_due.append(f"item due {due}: {text} · {todo_file}:{item.line}")
        if project:
            project.goals = None if is_old else list(goals.values())
    return past_due


def read_latest_commit(clone: Path, *limits: str) -> datetime | None:
    """Its latest commit within limits (git log options), as Done selects them, bots'
    left out."""
    log = git(clone, "log", *COMMIT_REFS, *limits, "--format=%cI%x09%an")
    times = [
        datetime.fromisoformat(moment)
        for moment, _, author in (line.partition("\t") for line in log.splitlines())
        if not author.endswith(BOT_SUFFIX)
    ]
    return max(times, default=None)  # --all lists by date, not strictly


def latest_commit(clone: Path, since: datetime) -> datetime | None:
    """Its latest commit: since first; a clone quiet longer reads its whole history."""
    recent = read_latest_commit(clone, f"--since={since.isoformat()}")
    return recent or read_latest_commit(clone)


def read_notebook_work(
    store: Path, projects: dict[str, Project]
) -> dict[str, datetime]:
    """Per project name, the store's latest commit touching its home and no other's."""
    # A home by the first part of a path in the store: a notebook folder, or <name>.md.
    names = {project.home.name: name for name, project in projects.items()}
    log = git(
        store,
        "-c",
        "core.quotePath=false",
        "log",
        "--no-renames",
        "--name-only",
        "--format=%x1e%cI",
    )
    latest: dict[str, datetime] = {}
    # filter: git() strips the output, the first \x1e with it (whitespace to Python).
    for commit in filter(None, log.split("\x1e")):
        moment, *paths = commit.strip().splitlines()
        touched = {
            names[home] for path in paths if (home := path.split("/")[0]) in names
        }
        if len(touched) == 1:  # not PROJECTS.md, other notes or folio's markers alone
            name = touched.pop()
            when = datetime.fromisoformat(moment)
            latest[name] = max(latest.get(name, when), when)
    return latest


def read_activity(every: list[Project], now: datetime) -> None:
    """Set the last activity of every project neither paused nor done, every store's
    at once; the others' homes still make a store commit no one's."""
    since = now - timedelta(days=ACTIVITY_LOOKBACK_DAYS)
    projects = [p for p in every if p.section not in HIDDEN_SECTIONS]
    clones = sorted({project.clone for project in projects if project.clone})
    stores: dict[Path, dict[str, Project]] = {}
    for project in every:  # a home is its store's folder or note
        if project.home.parent != project.clone:  # a local notebook: the clone's work
            stores.setdefault(project.home.parent, {})[project.name] = project
    # Mostly waiting on git: one pool for every store and clone.
    with ThreadPoolExecutor() as pool:
        sessions = pool.submit(latest_work, set(clones), since)
        work = {
            store: pool.submit(read_notebook_work, store, named)
            for store, named in stores.items()
        }
        commits = dict(
            zip(
                clones,
                pool.map(lambda clone: latest_commit(clone, since), clones),
                strict=True,
            )
        )
        for project in projects:
            store_work = work.get(project.home.parent)
            moments = [store_work.result().get(project.name) if store_work else None]
            if project.clone:
                moments += [
                    commits[project.clone],
                    sessions.result().get(project.clone),
                ]
            project.last_activity = max((m for m in moments if m), default=None)


def read_failed_run(project: Project) -> None:
    """Set failed_run when a workflow's latest run on the default branch failed."""
    if not project.clone:
        return
    remote = GITHUB_REMOTE.search(git(project.clone, "remote", "get-url", "origin"))
    if not remote:
        return  # not on GitHub: no CI to read
    branch = git(
        project.clone, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"
    ).removeprefix("origin/")
    if not branch:  # a clone made by `git init` and a push has no origin/HEAD
        is_ok, output, why = run_command(
            ["gh", "repo", "view", remote[1], "--json", "defaultBranchRef"]
            + ["--jq", ".defaultBranchRef.name"]
        )
        if not is_ok:
            project.ci_not_read = why
            return
        branch = output.strip()
        if not branch:
            return  # an empty repository: no branch, no runs
    is_ok, output, why = run_command(
        ["gh", "run", "list", "-R", remote[1], "--branch", branch]
        + ["--limit", str(RUNS_READ), "--json", "status,conclusion,workflowName,url"]
    )
    if not is_ok:
        project.ci_not_read = why
        return
    latest: dict[str, dict] = {}
    for run in json.loads(output or "[]"):  # newest first
        if run["status"] == "completed":  # one in progress hides nothing
            latest.setdefault(run["workflowName"], run)
    failed = [run for run in latest.values() if run["conclusion"] in FAILED_CONCLUSIONS]
    project.failed_run = ", ".join(
        f"{run['workflowName']} failed on {branch} · {run['url']}" for run in failed
    )


def assess_risks(project: Project, now: datetime) -> list[str]:
    """Its deadlines near or past, its silence if committed, its failed CI."""
    today = now.date()
    label = f"{project.owner}/{project.name}"
    risks = []
    if project.due and project.due < today:
        risks.append(f"{label}: past due since {project.due}")
    for goal in project.goals or []:
        if not goal.due:
            continue
        left = (goal.due - today).days
        if left < 0:
            risks.append(f"{label} › {goal.name}: past due since {goal.due}")
        elif left <= DUE_SOON_DAYS and goal.open_tasks:
            risks.append(
                f"{label} › {goal.name}: due in {left} d,"
                f" {count(goal.open_tasks, 'open task')}"
            )
    if project.is_committed():
        if project.last_activity is None:
            risks.append(f"{label}: no activity found")
        elif (quiet_days := days_since(project.last_activity, now)) >= QUIET_DAYS:
            risks.append(f"{label}: no activity for {quiet_days} d")
    if project.failed_run:
        risks.append(f"{label}: CI {project.failed_run}")
    return risks


def todo_command(home: Path) -> str:
    """The /todo command that gives a project goals: ": `/todo <op>`", or nothing for a
    #project note alone (no TODO.md)."""
    if not home.is_dir():
        return ""
    todo_file = home / TODO_FILE
    try:
        first_line = todo_file.read_text(encoding="utf-8").partition("\n")[0]
    except FileNotFoundError:
        return ": `/todo init`"
    except (OSError, UnicodeDecodeError):
        return ""  # the Waiting on you section reports it
    return ": `/todo goals`" if first_line == TODO_MARKER else ": `/todo convert`"


def describe(project: Project, today: date) -> str:
    """A listed project's line: its goals (open tasks, those on the user, a due date),
    or why it has none."""
    name = project.name
    if project.due:
        name += f" ({format_due(project.due, today)})"
    # A goal is a heading of a notebook's TODO.md: a #project note alone has none.
    convert = todo_command(project.home)
    if project.goals is None:
        return f"- {name} · TODO.md in the former format{convert}"
    if not project.goals:
        purpose = f": {project.purpose}" if project.purpose else ""
        return f"- {name}{purpose} · no goals{convert}"
    goals = []
    for goal in project.goals:
        details = [f"{goal.open_tasks} open"] if goal.open_tasks else ["done?"]
        if goal.on_user:
            details.append(f"{goal.on_user} on you")
        if goal.due:
            details.append(format_due(goal.due, today))
        goals.append(f"{goal.name} ({', '.join(details)})")
    return f"- {name}: " + " · ".join(goals)


def render_store(
    owner: str, store: Path, projects: list[Project], now: datetime
) -> tuple[list[str], list[str], list[str]]:
    """One store's Projects lines, its projects' risks, and the shown ones'
    <owner>/<name> in the lines' order."""
    listed = sorted(
        (project for project in projects if project.is_committed()),
        key=lambda project: project.listed_at,
    )
    unlisted = sorted(
        (p for p in projects if not p.is_committed() and p.is_shown(now)),
        key=lambda p: p.last_activity or now,  # shown: active, so dated
        reverse=True,
    )
    lines = [f"**{owner}** · {shorten_home(str(store))}"]
    lines += [describe(project, now.date()) for project in listed]
    if unlisted:
        lines.append("- Not listed, worked on: " + ", ".join(p.name for p in unlisted))
    paused = [
        f"{p.name} ({p.purpose})" if p.purpose else p.name
        for p in projects
        if p.section == "Paused"
    ]
    if paused:
        lines.append("- Paused: " + ", ".join(paused))
    shown = listed + unlisted
    risks = [risk for project in shown for risk in assess_risks(project, now)]
    return lines, risks, [f"{owner}/{project.name}" for project in shown]


@dataclass
class ProjectsReport:
    """The Projects section's lines, the risks of At risk, the shown projects'
    <owner>/<name> in the lines' order (Needs you follows it), and the paused and
    done ones' (Needs you puts their items last: they wait with them)."""

    lines: list[str]
    risks: list[str] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    hidden: frozenset[str] = frozenset()


def collect_projects(is_ci_read: bool = True) -> ProjectsReport:
    """The Projects section and its risks, as of now; without CI (a failed run),
    when only the order is wanted."""
    owners = read_setting("DEBRIEF_OWNERS")
    if not owners:
        return ProjectsReport(["# Projects", "- not set up: DEBRIEF_OWNERS is not set"])
    now = datetime.now().astimezone()
    stores: list[tuple[str, Path | None, list[Project]]] = []
    risks: list[str] = []
    for owner in owners:
        found = find_stores(owner)
        if not found:
            stores.append((owner, None, []))
        local = {
            name: Project(owner, name, notebook, notebook.parent)
            for name, notebook in local_notebooks(owner, found).items()
        }
        # Every PROJECTS.md read before any item: a local notebook, the owner's, may be
        # listed in any of its stores; it is shown with that one, else the first.
        in_stores = [
            (store, find_projects(owner, store, set(local))) for store in found
        ]
        for store, projects in in_stores:
            risks += read_projects_file(store, {**local, **projects})
        for index, (store, projects) in enumerate(in_stores):
            projects.update(
                (name, project)
                for name, project in local.items()
                if project.listed_in == store or (not project.listed_in and index == 0)
            )
            todo_files = sorted(store.glob(STORE_TODO_FILES))
            todo_files += [
                project.home / TODO_FILE
                for project in projects.values()
                if project.name in local
            ]
            risks += read_items(todo_files, projects, now.date())
            stores.append((owner, store, list(projects.values())))
    every = [project for _, _, projects in stores for project in projects]
    read_activity(every, now)
    if is_ci_read:
        with ThreadPoolExecutor() as pool:  # mostly waiting on gh
            list(pool.map(read_failed_run, [p for p in every if p.is_shown(now)]))
    lines = ["# Projects"]
    order: list[str] = []
    for owner, store, projects in stores:
        if store is None:
            lines += [f"**{owner}**", f"- {no_store(owner)}"]
            continue
        store_lines, store_risks, store_order = render_store(
            owner, store, projects, now
        )
        lines += store_lines
        risks += store_risks
        order += store_order
    unread = [p for p in every if p.ci_not_read]
    reasons: dict[str, list[str]] = {}
    for project in unread:  # one line per reason, not per project
        reasons.setdefault(project.ci_not_read, []).append(
            f"{project.owner}/{project.name}"
        )
    risks += [f"CI not read for {', '.join(n)}: {why}" for why, n in reasons.items()]
    hidden = frozenset(
        f"{p.owner}/{p.name}" for p in every if p.section in HIDDEN_SECTIONS
    )
    return ProjectsReport(lines, [f"- {risk}" for risk in risks], order, hidden)
