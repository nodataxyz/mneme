"""The projects of /debrief now, and the overview's risks (the machine only).

A project is a notebook of an owner of DEBRIEF_OWNERS: a folder of its notebook store,
or a clone's own notebook (folio's `init --local`: <clone>/notes); a store's wins
over a clone's of the same name. Its goals are the headings of its TODO.md (todo's
SKILL.md, Format). The user's order is the focus list (`/todo focus`):
~/.config/mneme/focus, one <owner>/<name> per line, across owners; a project left out
of it is not dropped, only not in focus.

Per project, read-only:
  - activity, counted in calendar days, the latest of:
      - with a clone, its commits (local and remote branches, bots and the stash
        left out) and its sessions of work (ARCHITECTURE.md, debrief, Sessions),
        in the clone or any of its worktrees;
      - its notebook work: the notebook store's commits touching its notebook and
        no other project's. A commit touching several (a note moved across
        notebooks, a sync of edits made in several) is no one's; file times are
        never read: a pull or a move rewrites them;
  - its open tasks and its unanswered questions and actions on the user, those of
    no goal, then per goal (goals are optional);
  - CI: each workflow's latest run on the clone's default branch (gh), shown
    projects only.

Shown (/debrief now): the focus list's projects, in its order, one line each with
its tasks of no goal, then its goals (open tasks, those on the user, a due date), or
saying nothing is open; under it, per goal (and for the tasks of no goal), the first
task with a next step (todo's SKILL.md, Resume); the focus list's lines naming no
project; then, on one line, the projects not in it
worked on in the last ACTIVE_DAYS days (latest first): Others active this week; then,
if any, the clones left out (Clones left out).

At risk, only what is wrong: first, of every owner of DEBRIEF_OWNERS, a repository
cloned twice (the clone left out; several: their number, on one line); then, of the
shown projects, past-due goals and items, failed CI.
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
from todo_format import TODO_FILE, Item, is_managed, parse, parse_due
from transcripts import latest_work
from waiting import name_place, no_store, read_setting

ACTIVE_DAYS = 7  # how recent a project not in focus must be to be shown
# Runs read per repository: enough to hold each workflow's latest.
RUNS_READ = 20
# A workflow run's conclusions that mean it failed (not success, skipped, neutral,
# cancelled, or waiting for an approval).
FAILED_CONCLUSIONS = ("failure", "timed_out", "startup_failure")
# At risk's line for several clones left out, after their number.
STRAYS_SAID = "clones left out: `/debrief now` lists them."
BOT_SUFFIX = "[bot]"  # a bot's author name, as GitHub's apps sign


@dataclass
class Goal:
    name: str  # "" for the project's tasks of no goal
    due: date | None
    open_tasks: int = 0
    on_user: int = 0  # of its open tasks, the unanswered questions and actions


@dataclass
class Project:
    owner: str
    name: str
    home: Path  # its notebook folder
    clone: Path | None  # resolved, as git names it
    is_local: bool = False  # a clone's own notebook: its activity is the clone's
    no_goal: Goal = field(default_factory=lambda: Goal("", None))  # its other tasks
    goals: list[Goal] = field(default_factory=list)
    todo_problem: str = ""  # why its TODO.md cannot be shown, and the /todo command
    past_due: list[str] = field(default_factory=list)  # its items past due
    resumed: list[Item] = field(default_factory=list)  # tasks with a next step
    last_activity: datetime | None = None
    failed_run: str = ""  # a sentence: which workflows fail, on which branch
    ci_not_read: str = ""  # why gh could not be read

    @property
    def label(self) -> str:
        """<owner>/<name>, as the focus list names it."""
        return f"{self.owner}/{self.name}"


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


def read_goals(project: Project, today: date) -> None:
    """Set its tasks of no goal, its goals with theirs, its past-due items, its tasks
    to resume, or why its TODO.md cannot be shown, from its TODO.md."""
    todo_file = project.home / TODO_FILE
    try:
        text = todo_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        project.todo_problem = "no TODO.md: `/todo init`"
        return
    except (OSError, UnicodeDecodeError):
        project.todo_problem = "TODO.md not read (Waits on you says why)"
        return
    if not is_managed(text):
        project.todo_problem = "TODO.md not managed by /todo: `/todo convert`"
        return
    todo = parse(text)
    goals = {goal.name: Goal(goal.name, goal.due) for goal in todo.goals}
    for item in todo.open_items():
        goal = goals.get(item.goal, project.no_goal)
        goal.open_tasks += 1
        goal.on_user += item.is_on_user()
        text, due = parse_due(item.title)  # on its own line, as memo reads it
        if due and due < today:
            where = name_place(project.label, goal.name)
            project.past_due.append(f"{where}: “{text}” was due on {due}.")
    project.goals = list(goals.values())
    project.resumed = todo.find_resumed_tasks()


def describe_resumes(project: Project) -> list[str]:
    """A line per task to resume: its goal, if any, its next step, its title."""
    return [
        f"  - {name_place('resume', task.goal)}: {task.next_step} · {task.title}"
        for task in project.resumed
    ]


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
        for goal in project.goals
        if goal.due and goal.due < today
    ]
    risks += project.past_due
    if project.failed_run:
        risks.append(f"{project.label}: {project.failed_run}")
    return risks


def describe(project: Project, today: date) -> str:
    """A project's line: its tasks of no goal, then its goals (open tasks, those on the
    user, a due date); or why its TODO.md cannot be shown, or that nothing is open."""
    if project.todo_problem:
        return f"- {project.label} · {project.todo_problem}"
    shown = [project.no_goal] if project.no_goal.open_tasks else []
    parts = [describe_goal(goal, today) for goal in shown + project.goals]
    if not parts:
        return f"- {project.label} · nothing open"
    return f"- {project.label}: " + " · ".join(parts)


def describe_goal(goal: Goal, today: date) -> str:
    """ "<n> open, <m> on you" for the tasks of no goal; "<goal> (<n> open, <m> on you,
    <due>)" for a goal, "done?" when it has no open task left."""
    details = [f"{goal.open_tasks} open"] if goal.open_tasks else ["done?"]
    if goal.on_user:
        details.append(f"{goal.on_user} on you")
    if goal.due:
        details.append(format_due(goal.due, today))
    return f"{goal.name} ({', '.join(details)})" if goal.name else ", ".join(details)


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
    strays: list[str] = []
    for owner in owners:
        found = find_owner(owner)
        every += find_projects(owner, found)
        strays += name_strays(owner, found)
        if not found.stores:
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
    for project in in_focus:
        lines += [describe(project, now.date()), *describe_resumes(project)]
    if unknown:
        lines.append(f"- no such project: {', '.join(unknown)}: `/todo focus`")
    lines += not_set_up
    lines.append("# Others active this week")
    lines.append("- " + ", ".join(p.label for p in active) if active else "- none")
    if strays:  # all of them here: At risk may count some among its "more"
        lines += ["# Clones left out", *(f"- {stray}" for stray in strays)]
    # Clones left out on one line, first: never counted among "more", never more
    # than one line. Then the shown projects' only: one left out of focus and quiet
    # stays out of sight.
    risks = list(strays) if len(strays) <= 1 else [f"{len(strays)} {STRAYS_SAID}"]
    risks += [risk for project in shown for risk in assess_risks(project, now.date())]
    reasons: dict[str, list[str]] = {}
    for project in shown:  # one line per reason, not per project
        if project.ci_not_read:
            reasons.setdefault(project.ci_not_read, []).append(project.label)
    risks += [
        f"{', '.join(n)}: CI could not be read ({why.rstrip('.')})."
        for why, n in reasons.items()
    ]
    return ProjectsReport(
        lines, [f"- {risk}" for risk in risks], [p.label for p in shown], every
    )
