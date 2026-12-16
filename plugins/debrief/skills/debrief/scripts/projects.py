"""The projects of /debrief now, and the overview's risks (the machine only).

A project is a notebook of an owner of DEBRIEF_OWNERS: a folder of its notebook store,
or a clone's own notebook (folio's `init --local`: <clone>/notes); a store's wins
over a clone's of the same name. Its goals are the headings of its TODO.md (memo's
todo SKILL.md, Format). The user's order is the focus list (memo's `/todo focus`):
~/.config/mneme/focus, one <owner>/<name> per line, across owners; a project left out
of it is not dropped, only not in focus.

Per project, read-only:
  - activity, counted in calendar days, the latest of:
      - with a clone, its commits (local and remote branches, bots and the stash
        left out) and its sessions of work (transcripts.is_work: prompted, typed
        or relayed, two minutes or longer), in the clone or any of its worktrees;
      - its notebook work: the notebook store's commits touching its notebook and
        no other project's. A commit touching several (a note moved across
        notebooks, a sync of edits made in several) is no one's; file times are
        never read: a pull or a move rewrites them;
  - each goal's open tasks, its unanswered questions and actions on the user; a
    TODO.md still in the former format (You / Now / Next / Later) has no goals;
  - CI: each workflow's latest run on the clone's default branch (gh), shown
    projects only.

Shown (/debrief now): the focus list's projects, in its order, one line each with
its goals (open tasks, those on the user, a due date), or saying it has none; the
focus list's lines naming no project; then, on one line, the projects not in it
worked on in the last ACTIVE_DAYS days (latest first): Others active this week.

At risk, only what is wrong: past-due goals and items, a shown project's failed CI.
"""

import json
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
    GOAL_NOTE,
    TODO_FILE,
    TODO_MARKER,
    find_stores,
    goal_names,
    no_store,
    parse_due,
    read_setting,
    read_todo,
)

ACTIVE_DAYS = 7  # how recent a project not in focus must be to be shown
# memo's todo.sh owns the focus list's format: <owner>/<name> lines, "#" comments.
FOCUS_FILE = ".config/mneme/focus"  # under home
# Runs read per repository: enough to hold each workflow's latest.
RUNS_READ = 20
# A workflow run's conclusions that mean it failed (not success, skipped, neutral,
# cancelled, or waiting for an approval).
FAILED_CONCLUSIONS = ("failure", "timed_out", "startup_failure")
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
    home: Path  # its notebook folder
    clone: Path | None
    goals: list[Goal] | None = field(default_factory=list)  # None: former format
    past_due: list[str] = field(default_factory=list)  # its items past due
    last_activity: datetime | None = None
    failed_run: str = ""
    ci_not_read: str = ""  # why gh could not be read

    @property
    def label(self) -> str:
        """<owner>/<name>, as the focus list names it."""
        return f"{self.owner}/{self.name}"

    def is_local(self) -> bool:
        """A clone's own notebook: its activity is the clone's."""
        return self.home.parent == self.clone


def days_since(moment: datetime, now: datetime) -> int:
    """Calendar days from moment to now, in now's time zone: yesterday evening is 1."""
    days = (now.date() - moment.astimezone(now.tzinfo).date()).days
    return max(0, days)  # a commit dated ahead (another clock) is today's


def format_due(day: date, today: date) -> str:
    """'due <day> (<days left> d)'."""
    return f"due {day} ({(day - today).days} d)"


def git(clone: Path, *arguments: str) -> str:
    """git's output in clone, stripped; empty on any failure."""
    is_ok, output, _ = run_command(["git", "-C", str(clone), *arguments])
    return output.strip() if is_ok else ""


def find_clone(owner: str, name: str) -> Path | None:
    """The one clone of <owner>/<name>; none, or several, is no clone."""
    clones = clones_named(owner, name)
    return clones[0] if len(clones) == 1 else None


def find_projects(owner: str, stores: list[Path]) -> list[Project]:
    """The owner's notebooks: its stores' (mid-move, a name in two, the first's), then
    its clones' own (a store's of the same name wins)."""
    projects: dict[str, Project] = {}
    for store in stores:
        for marker in sorted(store.glob(f"*/{NOTEBOOK_MARKER}")):
            name = marker.parent.name
            if name not in projects:
                projects[name] = Project(
                    owner, name, marker.parent, find_clone(owner, name)
                )
    for name, notebook in local_notebooks(owner, stores).items():
        projects[name] = Project(owner, name, notebook, notebook.parent)
    return list(projects.values())


def read_goals(project: Project, today: date) -> None:
    """Set its goals, with their open tasks, and its past-due items, from its TODO.md."""
    todo_file = project.home / TODO_FILE
    try:
        headings, items = read_todo(todo_file)
    except (OSError, UnicodeDecodeError):
        return  # no TODO.md; an unreadable one: Waits on you reports it
    names = goal_names(headings)
    goals = {name: Goal(*parse_due(GOAL_NOTE.sub("", name))) for name in names or []}
    for item in items:
        if goal := goals.get(item.section):
            goal.open_tasks += 1
            goal.on_user += item.is_on_user()
        text, due = parse_due(item.title)  # on its own line, as memo reads it
        if due and due < today:
            where = f"{shorten_home(str(todo_file))}:{item.line}"
            project.past_due.append(f"item due {due}: {text} · {where}")
    project.goals = None if names is None else list(goals.values())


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
        if not project.is_local():  # a clone's own notebook: the clone's work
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
    project.failed_run = ", ".join(
        f"{run['workflowName']} failed on {branch} · {run['url']}" for run in failed
    )


def assess_risks(project: Project, today: date) -> list[str]:
    """What is wrong: its goals and items past due, its failed CI."""
    risks = [
        f"{project.label} › {goal.name}: past due since {goal.due}"
        for goal in project.goals or []
        if goal.due and goal.due < today
    ]
    risks += project.past_due
    if project.failed_run:
        risks.append(f"{project.label}: CI {project.failed_run}")
    return risks


def todo_command(home: Path) -> str:
    """The /todo command that gives a project goals: ": `/todo <op>`"."""
    todo_file = home / TODO_FILE
    try:
        first_line = todo_file.read_text(encoding="utf-8").partition("\n")[0]
    except FileNotFoundError:
        return ": `/todo init`"
    except (OSError, UnicodeDecodeError):
        return ""  # Waits on you reports it
    return ": `/todo goals`" if first_line == TODO_MARKER else ": `/todo convert`"


def describe(project: Project, today: date) -> str:
    """A project's line: its goals (open tasks, those on the user, a due date), or why
    it has none."""
    convert = todo_command(project.home)
    if project.goals is None:
        return f"- {project.label} · TODO.md in the former format{convert}"
    if not project.goals:
        return f"- {project.label} · no goals{convert}"
    goals = []
    for goal in project.goals:
        details = [f"{goal.open_tasks} open"] if goal.open_tasks else ["done?"]
        if goal.on_user:
            details.append(f"{goal.on_user} on you")
        if goal.due:
            details.append(format_due(goal.due, today))
        goals.append(f"{goal.name} ({', '.join(details)})")
    return f"- {project.label}: " + " · ".join(goals)


def read_focus() -> list[str] | None:
    """The focus list's <owner>/<name> lines, in order; None when there is none."""
    try:
        lines = (Path.home() / FOCUS_FILE).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return None
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


@dataclass
class ProjectsReport:
    """/debrief now's lines, the overview's risks, the shown projects' <owner>/<name>
    in the lines' order (Waits on you follows it), and every project (Changed reads
    their TODO.md's history)."""

    lines: list[str]
    risks: list[str] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)


def collect_projects(is_ci_read: bool = True) -> ProjectsReport:
    """/debrief now's lines and the overview's risks, as of now; without CI (a failed
    run), when only the order is wanted."""
    owners = read_setting("DEBRIEF_OWNERS")
    if not owners:
        return ProjectsReport(["# Focus", "- not set up: DEBRIEF_OWNERS is not set"])
    now = datetime.now().astimezone()
    every: list[Project] = []
    not_set_up: list[str] = []
    for owner in owners:
        stores = find_stores(owner)
        every += find_projects(owner, stores)
        if not stores:
            not_set_up.append(f"- {owner}: {no_store(owner)}")
    for project in every:
        read_goals(project, now.date())
    read_activity(every, now)
    by_label = {project.label: project for project in every}
    focus = read_focus()
    in_focus = [by_label[label] for label in focus or [] if label in by_label]
    unknown = [label for label in focus or [] if label not in by_label]
    active = sorted(
        (
            p
            for p in every
            if p not in in_focus
            and p.last_activity is not None
            and days_since(p.last_activity, now) < ACTIVE_DAYS
        ),
        key=lambda p: p.last_activity or now,  # active, so dated
        reverse=True,
    )
    shown = in_focus + active
    if is_ci_read:
        with ThreadPoolExecutor() as pool:  # mostly waiting on gh
            list(pool.map(read_failed_run, shown))
    lines = ["# Focus"]
    if focus is None:
        lines.append("- no focus list yet: `/todo focus`")
    lines += [describe(project, now.date()) for project in in_focus]
    if unknown:
        lines.append(f"- no such project: {', '.join(unknown)}: `/todo focus`")
    lines.append("# Others active this week")
    lines.append("- " + ", ".join(p.label for p in active) if active else "- none")
    lines += not_set_up
    risks = [risk for project in every for risk in assess_risks(project, now.date())]
    reasons: dict[str, list[str]] = {}
    for project in shown:  # one line per reason, not per project
        if project.ci_not_read:
            reasons.setdefault(project.ci_not_read, []).append(project.label)
    risks += [f"CI not read for {', '.join(n)}: {why}" for why, n in reasons.items()]
    return ProjectsReport(
        lines, [f"- {risk}" for risk in risks], [p.label for p in shown], every
    )
