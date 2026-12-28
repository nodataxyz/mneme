"""The projects of the machine's screens (/debrief, /delegate), and what is at risk.

A project is a notebook of an owner of DEBRIEF_OWNERS: a folder of its notebook store,
or a clone's own notebook (folio's `init --local`: <clone>/notes); a store's wins
over a clone's of the same name. Its tasks and goals are its TODO.md's (todo's
SKILL.md, Format). The user's order is the focus list (`/todo focus`):
~/.config/mneme/focus, one <owner>/<name> per line, across owners; a project left out
of it is not dropped, only not in focus.

At risk, only what is wrong: first, of every owner of DEBRIEF_OWNERS, a repository
cloned twice (the clone left out); then, of the projects in focus and those worked on
in the last ACTIVE_DAYS days, past-due goals and items, failed CI: each workflow's
latest run on the clone's default branch (gh).

A project's last work, read-only, counted in calendar days, is the latest of:
  - with a clone, its commits (local and remote branches, bots and the stash
    left out) and its sessions of work (ARCHITECTURE.md, debrief, Sessions),
    in the clone or any of its worktrees;
  - its notebook work: the notebook store's commits touching its notebook and
    no other project's. A commit touching several (a note moved across
    notebooks, a sync of edits made in several) is no one's; file times are
    never read: a pull or a move rewrites them.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import lib_path  # noqa: F401 - memo's lib/ on the path, for todo_format, places, focus
from focus import read_focus
from health import run_command
from places import LOCAL_NOTEBOOK, NOTEBOOK_MARKER, Owner, find_owner
from repositories import COMMIT_REFS, GITHUB_REMOTE, shorten_home
from todo_format import TODO_FILE, Item, TodoFile, is_managed, parse, parse_due
from transcripts import latest_work
from waiting import name_place, no_store, read_setting

ACTIVE_DAYS = 7  # how recent a project not in focus must be to be watched for risks
# Runs read per repository: enough to hold each workflow's latest.
RUNS_READ = 20
# A workflow run's conclusions that mean it failed (not success, skipped, neutral,
# cancelled, or waiting for an approval).
FAILED_CONCLUSIONS = ("failure", "timed_out", "startup_failure")
BOT_SUFFIX = "[bot]"  # a bot's author name, as GitHub's apps sign


@dataclass
class Project:
    owner: str
    name: str
    home: Path  # its notebook folder
    clone: Path | None  # resolved, as git names it
    is_local: bool = False  # a clone's own notebook: its activity is the clone's
    todo: TodoFile = field(default_factory=TodoFile)  # its tasks and goals
    todo_problem: str = ""  # why its TODO.md cannot be shown, and the /todo command
    last_activity: datetime | None = None
    failed_run: str = ""  # a sentence: which workflows fail, on which branch
    ci_not_read: str = ""  # why gh could not be read

    @property
    def label(self) -> str:
        """<owner>/<name>, as the focus list names it."""
        return f"{self.owner}/{self.name}"

    def count_ready(self) -> int:
        """How many of its tasks Claude can do now."""
        return sum(item.is_ready() for item in self.todo.items)


def days_since(moment: datetime, now: datetime) -> int:
    """Calendar days from moment to now, in now's time zone: yesterday evening is 1."""
    days = (now.date() - moment.astimezone(now.tzinfo).date()).days
    return max(0, days)  # a commit dated ahead (another clock) is today's


def git(clone: Path, *arguments: str) -> str:
    """git's output in clone, stripped; empty on any failure."""
    is_ok, output, _ = run_command(["git", "-C", str(clone), *arguments])
    return output.strip() if is_ok else ""


def name_strays(owner: str, found: Owner) -> list[str]:
    """The owner's clones left out (memo's places: which one counts), each with its
    own notebook, if any, not read, and the clone that counts."""
    return [
        f"{owner}/{stray.name}: a clone left out, {shorten_home(str(stray))}"
        + (
            " with its own notebook, not read"
            if (stray / LOCAL_NOTEBOOK / NOTEBOOK_MARKER).exists()
            else ""
        )
        + f" ({shorten_home(str(counted))} counts)."
        for stray, counted in found.strays
    ]


def find_projects(owner: str, found: Owner) -> list[Project]:
    """The owner's projects: its notebooks (memo's places), each with its clone."""
    return [
        Project(
            owner,
            name,
            # A clone's own notebook resolved with its clone: one key in Changed.
            notebook.path.resolve() if notebook.is_local else notebook.path,
            notebook.clone.resolve() if notebook.clone else None,
            notebook.is_local,
        )
        for name, notebook in found.notebooks.items()
    ]


def read_todo(project: Project) -> None:
    """Set its tasks and goals, or why its TODO.md cannot be shown."""
    try:
        text = (project.home / TODO_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        project.todo_problem = "no TODO.md: `/todo init`"
        return
    except (OSError, UnicodeDecodeError):
        project.todo_problem = "TODO.md not read"
        return
    if not is_managed(text):
        project.todo_problem = "TODO.md not managed by /todo: `/todo convert`"
        return
    project.todo = parse(text)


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


def read_notebook_work(
    store: Path, projects: dict[str, Project], since: datetime
) -> dict[str, datetime]:
    """Per project name, the store's latest commit since, touching its notebook and no
    other's."""
    # A notebook by the first part of a path in the store, its folder.
    names = {project.home.name: name for name, project in projects.items()}
    log = git(
        store,
        "-c",
        "core.quotePath=false",
        "log",
        "--no-renames",
        "--name-only",
        "--format=%x1e%cI",
        f"--since={since.isoformat()}",
    )
    latest: dict[str, datetime] = {}
    # filter: git() strips the output, the first \x1e with it (whitespace to Python).
    for commit in filter(None, log.split("\x1e")):
        moment, *paths = commit.strip().splitlines()
        touched = {
            names[home] for path in paths if (home := path.split("/")[0]) in names
        }
        if len(touched) == 1:  # not root notes or folio's markers alone
            name = touched.pop()
            when = datetime.fromisoformat(moment)
            latest[name] = max(latest.get(name, when), when)
    return latest


def read_activity(projects: list[Project], now: datetime) -> None:
    """Set the last activity of every project, every store's at once."""
    since = now - timedelta(days=ACTIVE_DAYS)
    clones = sorted({project.clone for project in projects if project.clone})
    stores: dict[Path, dict[str, Project]] = {}
    for project in projects:  # a store's notebook is a folder of it
        if not project.is_local:  # a clone's own notebook: the clone's work
            stores.setdefault(project.home.parent, {})[project.name] = project
    # Mostly waiting on git: one pool for every store and clone.
    with ThreadPoolExecutor() as pool:
        sessions = pool.submit(latest_work, set(clones), since)
        work = {
            store: pool.submit(read_notebook_work, store, named, since)
            for store, named in stores.items()
        }
        commits = dict(
            zip(
                clones,
                pool.map(
                    lambda clone: read_latest_commit(
                        clone, f"--since={since.isoformat()}"
                    ),
                    clones,
                ),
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
    if failed:
        names = ", ".join(run["workflowName"] for run in failed)
        project.failed_run = f"its CI fails on {branch} ({names})."


def assess_risks(project: Project, today: date) -> list[str]:
    """What is wrong: its goals and items past due, its failed CI."""
    risks = [
        f"{name_place(project.label, goal.name)}: this goal was due on {goal.due},"
        " still open."
        for goal in project.todo.goals
        if goal.due and goal.due < today
    ]
    risks += [
        f"{name_place(project.label, item.goal)}: “{item.name}” was due on {due}."
        for item in project.todo.open_items()
        if (due := find_due(item)) and due < today
    ]
    if project.failed_run:
        risks.append(f"{project.label}: {project.failed_run}")
    return risks


def find_due(item: Item) -> date | None:
    """Its due date, on its own line, as memo reads it (a month's: its 1st)."""
    return parse_due(item.title)[1]


@dataclass
class Projects:
    """Every project of DEBRIEF_OWNERS, and the user's focus list."""

    every: list[Project] = field(default_factory=list)
    focus: list[Project] | None = None  # in the user's order; None: no focus list yet
    stores: dict[str, list[Path]] = field(default_factory=dict)  # by owner
    strays: list[str] = field(default_factory=list)  # the clones left out, a line each
    # What is not set up, or not found, a line each.
    notes: list[str] = field(default_factory=list)

    @property
    def in_order(self) -> list[Project]:
        """Every project: the focus list's in its order, then the others by name."""
        focus = self.focus or []
        return focus + sorted(
            (project for project in self.every if project not in focus),
            key=lambda project: project.label,
        )

    @property
    def in_focus(self) -> list[Project]:
        """The focus list's; with no list yet, every project."""
        return self.in_order if self.focus is None else self.focus


def read_projects() -> Projects:
    """Every project with its tasks and goals, and the focus list: files only, no git
    nor network."""
    owners = list(dict.fromkeys(read_setting("DEBRIEF_OWNERS")))
    projects = Projects()
    if not owners:
        projects.notes.append("not set up: DEBRIEF_OWNERS is not set")
        return projects
    for owner in owners:
        found = find_owner(owner)
        projects.every += find_projects(owner, found)
        projects.strays += name_strays(owner, found)
        projects.stores[owner] = found.stores
        if not found.stores:
            projects.notes.append(no_store(owner))
    for project in projects.every:
        read_todo(project)
    focus = read_focus()
    if focus is None:
        projects.notes.append("no focus list yet: `/todo focus`")
        return projects
    by_label = {project.label: project for project in projects.every}
    listed = list(dict.fromkeys(focus))
    projects.focus = [by_label[label] for label in listed if label in by_label]
    unknown = [label for label in listed if label not in by_label]
    if unknown:
        projects.notes.append(
            f"the focus list names no such project: {', '.join(unknown)}"
        )
    return projects


def find_active(projects: list[Project], now: datetime) -> list[Project]:
    """The projects worked on in the last ACTIVE_DAYS days, the latest first."""
    read_activity(projects, now)
    active = [
        (project.last_activity, project)
        for project in projects
        if project.last_activity
        and days_since(project.last_activity, now) < ACTIVE_DAYS
    ]
    return [project for _, project in sorted(active, key=lambda p: p[0], reverse=True)]


def read_risks(projects: Projects, now: datetime) -> list[str]:
    """What is at risk, a sentence each: the clones left out, then what is wrong in the
    projects in focus and those active this week."""
    focus = projects.focus or []
    watched = focus + [p for p in find_active(projects.every, now) if p not in focus]
    with ThreadPoolExecutor() as pool:  # mostly waiting on gh
        list(pool.map(read_failed_run, watched))
    risks = list(projects.strays)
    risks += [risk for project in watched for risk in assess_risks(project, now.date())]
    reasons: dict[str, list[str]] = {}
    for project in watched:  # one line per reason, not per project
        if project.ci_not_read:
            reasons.setdefault(project.ci_not_read, []).append(project.label)
    return risks + [
        f"{', '.join(labels)}: CI could not be read ({why.rstrip('.')})."
        for why, labels in reasons.items()
    ]
