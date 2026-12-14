"""The Projects and At risk sections of /debrief's one screen (the machine only).

Projects are computed, not listed by hand (memo's todo SKILL.md, Projects): in each
notebook store of DEBRIEF_OWNERS, every notebook folder and every reference note
tagged #project at the store's root. The store's PROJECTS.md adds what no data
shows: a project's section (Active: shown even when quiet; Paused, Done: hidden),
its goal and due date, its deliverables.

Per project, read-only:
  - activity: the latest of its clone's commits (any branch, any author), its
    sessions (the transcripts of its clone's folder and the folders below), and
    its notebook's files or its note; "in the period": the clone's commits and
    the period's sessions (counted by the caller);
  - goal: PROJECTS.md's, else the first prose line of the clone's README (or of
    the note);
  - open items: its TODO.md's untagged open items under You, Now and Next;
    a deliverable's open tasks: the store's open items tagged [<tag>];
  - CI: the latest run on the clone's default branch (gh), active projects only.

Shown: listed Active, or with activity in the last ACTIVE_DAYS days; ordered by
nearest deadline (the project's or a deliverable's), then latest activity. The
quiet and the paused are one line each.

At risk: a deliverable due within DUE_SOON_DAYS days with open tasks; past-due
projects, deliverables and items; a project the user committed to (listed Active,
or with deliverables) with no activity for QUIET_DAYS days; a failed CI run.
"""

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from waiting import STORE_MARKER, STORE_PATTERN, TODO_MARKER, read_setting

TRANSCRIPTS_DIR = Path.home() / ".claude/projects"
# A clone, in either home layout (memex's CLONE_ROOTS in log/scripts/common.sh):
# ~/src/<Host>/<owner>/<name> or ~/<Host>/<owner>/<name>.
CLONE_PATTERNS = ("src/*/{owner}/{name}", "*/{owner}/{name}")
GITHUB_REMOTE = re.compile(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$")
ACTIVE_DAYS = 30
QUIET_DAYS = 7
DUE_SOON_DAYS = 7
GOAL_CHARS = 100
# Runs read per repository: enough to hold each workflow's latest.
RUNS_READ = 20
# memo's todo.sh owns these formats; this reads them as its check does.
PROJECTS_FILE = "PROJECTS.md"
NOTEBOOK_MARKER = ".notebook"
PROJECT_TAG = re.compile(r"(^|\s)#project(\s|$)")
PROJECT_LINE = re.compile(r"^- ([A-Za-z0-9._-]+): (.+)$")
DELIVERABLE_LINE = re.compile(r"^\s+- ([a-z0-9-]+): (.+)$")
DUE = re.compile(r"(?:^|\s)due\s+(\d{4}-\d{2})(-\d{2})?\.?\s*$")
OPEN_ITEM = "- [ ] "
TASK_TAG = re.compile(r"^(?:[?!] )?\[([a-z0-9-]+)\] ")
OPEN_ITEM_SECTIONS = ("You", "Now", "Next")


@dataclass
class Deliverable:
    tag: str
    outcome: str
    due: date | None
    open_tasks: int = 0


@dataclass
class Project:
    owner: str
    name: str
    home: Path  # its notebook folder or its note
    clone: Path | None
    section: str | None = None  # in PROJECTS.md; None: not listed
    goal: str = ""
    due: date | None = None
    deliverables: list[Deliverable] = field(default_factory=list)
    open_items: int = 0
    last_activity: datetime | None = None
    period_commits: int = 0
    period_sessions: int = 0
    failed_run: str = ""

    def deadline(self) -> date | None:
        """The nearest of its own and its deliverables' due dates."""
        dates = [self.due, *(deliverable.due for deliverable in self.deliverables)]
        return min((day for day in dates if day), default=None)

    def is_committed(self) -> bool:
        """The user said it matters: listed Active, or with deliverables."""
        return self.section == "Active" or bool(self.deliverables)


def parse_due(text: str) -> tuple[str, date | None]:
    """(text without its due date, the date); a month alone is its first day."""
    match = DUE.search(text)
    if not match:
        return text.rstrip(" ."), None
    try:
        day = date.fromisoformat(match[1] + (match[2] or "-01"))
    except ValueError:
        return text.rstrip(" ."), None  # memo's check reports it
    return text[: match.start()].rstrip(" ."), day


def git(clone: Path, *arguments: str) -> str:
    """git's output in clone, stripped; empty on any failure."""
    result = subprocess.run(
        ["git", "-C", str(clone), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def find_clone(owner: str, name: str) -> Path | None:
    for pattern in CLONE_PATTERNS:
        for path in Path.home().glob(pattern.format(owner=owner, name=name)):
            if (path / ".git").exists():
                return path
    return None


def first_sentence(path: Path) -> str:
    """The first sentence of a README's or note's first paragraph of prose."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return ""
    paragraph: list[str] = []
    for line in lines:
        text = line.strip()
        if paragraph and not text:
            break
        if text and not text.startswith(("#", "<", "[!", "!", "|", "```", "---")):
            paragraph.append(text)
    sentence = re.split(r"\.(?:\s|$)", " ".join(paragraph), maxsplit=1)[0]
    return sentence if len(sentence) <= GOAL_CHARS else sentence[: GOAL_CHARS - 1] + "…"


def is_project_note(note: Path) -> bool:
    """Tagged #project on the first non-blank line after its title, as memo reads it."""
    lines = note.read_text(encoding="utf-8", errors="replace").splitlines()
    titles = [number for number, line in enumerate(lines) if line.startswith("# ")]
    after_title = (
        [line for line in lines[titles[0] + 1 :] if line.strip()] if titles else []
    )
    return bool(after_title) and bool(PROJECT_TAG.search(after_title[0]))


def find_projects(owner: str, store: Path) -> dict[str, Project]:
    """The store's notebooks and #project notes, by name."""
    projects: dict[str, Project] = {}
    for marker in sorted(store.glob(f"*/{NOTEBOOK_MARKER}")):
        name = marker.parent.name
        projects[name] = Project(owner, name, marker.parent, find_clone(owner, name))
    for note in sorted(store.glob("*.md")):
        if note.name == PROJECTS_FILE or note.stem in projects:
            continue
        if is_project_note(note):
            projects[note.stem] = Project(owner, note.stem, note, None)
    return projects


def read_projects_file(store: Path, projects: dict[str, Project]) -> None:
    """Apply PROJECTS.md: sections, goals, due dates, deliverables."""
    path = store / PROJECTS_FILE
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return
    if not lines or lines[0] != TODO_MARKER:
        return
    section, project = "", None
    for line in lines:
        if line.startswith("## "):
            section, project = line[3:].strip(), None
        elif match := PROJECT_LINE.match(line):
            project = projects.get(match[1])
            if project is None:  # a home gone: memo's check lists it
                continue
            project.section = section
            project.goal, project.due = parse_due(match[2])
        elif project and (match := DELIVERABLE_LINE.match(line)):
            outcome, due = parse_due(match[2])
            project.deliverables.append(Deliverable(match[1], outcome, due))
        elif not line.startswith((" ", "\t")):
            project = None


def read_items(store: Path, projects: dict[str, Project], today: date) -> list[str]:
    """Count open items and tagged tasks; return the past-due items."""
    by_tag = {d.tag: d for p in projects.values() for d in p.deliverables}
    past_due = []
    for todo_file in sorted(store.glob("*/TODO.md")):
        try:
            lines = todo_file.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue  # the Waiting on you section reports it
        if not lines or lines[0] != TODO_MARKER:
            continue
        project = projects.get(todo_file.parent.name)
        section = ""
        for number, line in enumerate(lines, 1):
            if line.startswith("## "):
                section = line[3:].strip()
            if not line.startswith(OPEN_ITEM):
                continue
            item = line.removeprefix(OPEN_ITEM)
            tag = TASK_TAG.match(item)
            if tag and tag[1] in by_tag:
                by_tag[tag[1]].open_tasks += 1
            elif project and section in OPEN_ITEM_SECTIONS:
                project.open_items += 1
            text, due = parse_due(item)
            if due and due < today:
                past_due.append(f"item due {due}: {text} · {todo_file}:{number}")
    return past_due


def encoded_folder(path: Path) -> str:
    """Claude Code's transcript folder name for a working folder."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def last_session(clone: Path) -> datetime | None:
    """The latest transcript write of a session in clone or a folder below it."""
    prefix = encoded_folder(clone)
    times = [
        transcript.stat().st_mtime
        for folder in TRANSCRIPTS_DIR.glob(f"{prefix}*")
        if folder.name == prefix or folder.name.startswith(prefix + "-")
        for transcript in folder.glob("*.jsonl")
    ]
    return datetime.fromtimestamp(max(times)).astimezone() if times else None


def last_file_change(home: Path) -> datetime | None:
    files = [home] if home.is_file() else [p for p in home.rglob("*") if p.is_file()]
    times = [p.stat().st_mtime for p in files]
    return datetime.fromtimestamp(max(times)).astimezone() if times else None


def read_activity(project: Project, start: datetime, end: datetime) -> None:
    moments = [last_file_change(project.home)]
    if project.clone:
        last_commit = git(project.clone, "log", "--all", "-1", "--format=%cI")
        moments.append(datetime.fromisoformat(last_commit) if last_commit else None)
        moments.append(last_session(project.clone))
        count = git(
            project.clone,
            "rev-list",
            "--all",
            "--count",
            f"--since={start.isoformat()}",
            f"--until={end.isoformat()}",
        )
        project.period_commits = int(count or 0)
    project.last_activity = max((m for m in moments if m), default=None)


def read_goal(project: Project) -> None:
    """PROJECTS.md's goal, else its note's or its clone's README's first sentence."""
    if project.goal:
        return
    if project.home.is_file():
        project.goal = first_sentence(project.home)
    elif project.clone:
        readme = next(iter(sorted(project.clone.glob("README*"))), None)
        project.goal = first_sentence(readme) if readme else ""


def read_failed_run(project: Project) -> None:
    """Set failed_run when a workflow's latest run on the default branch failed."""
    if not project.clone:
        return
    remote = GITHUB_REMOTE.search(git(project.clone, "remote", "get-url", "origin"))
    branch = git(project.clone, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if not remote or not branch:
        return
    branch = branch.removeprefix("origin/")
    result = subprocess.run(
        ["gh", "run", "list", "-R", remote[1], "--branch", branch]
        + ["--limit", str(RUNS_READ), "--json", "conclusion,workflowName,url"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        message = result.stderr.strip().splitlines()
        project.failed_run = (
            f"not read: {message[-1] if message else result.returncode}"
        )
        return
    latest: dict[str, dict] = {}
    for run in json.loads(result.stdout or "[]"):  # newest first
        latest.setdefault(run["workflowName"], run)
    failed = [run for run in latest.values() if run["conclusion"] == "failure"]
    project.failed_run = ", ".join(
        f"{run['workflowName']} failed on {branch} · {run['url']}" for run in failed
    )


def days_ago(moment: datetime | None, now: datetime) -> str:
    return "never" if moment is None else f"{(now - moment).days} d ago"


def render_project(project: Project, today: date) -> list[str]:
    parts = [
        f"- {project.name}" + ("" if project.home.is_dir() else " (note)"),
        project.goal or "no goal",
        f"last activity {days_ago(project.last_activity, datetime.now().astimezone())}",
        f"in the period: {project.period_commits} commits, {project.period_sessions} sessions",
        f"open items: {project.open_items}",
    ]
    if project.section == "Active":
        parts.append("listed Active")
    if project.due:
        parts.append(f"due {project.due} ({(project.due - today).days} d)")
    lines = [" · ".join(parts)]
    for deliverable in project.deliverables:
        due = (
            f"due {deliverable.due} ({(deliverable.due - today).days} d)"
            if deliverable.due
            else "no date"
        )
        lines.append(
            f"  - {deliverable.tag}: {deliverable.outcome} · {due}"
            f" · open tasks: {deliverable.open_tasks}"
        )
    return lines


def assess_risks(project: Project, today: date, now: datetime) -> list[str]:
    label = f"{project.owner}/{project.name}"
    risks = []
    if project.due and project.due < today:
        risks.append(f"{label}: past due since {project.due}")
    for deliverable in project.deliverables:
        if not deliverable.due:
            continue
        left = (deliverable.due - today).days
        if left < 0:
            risks.append(f"{label}/{deliverable.tag}: past due since {deliverable.due}")
        elif left <= DUE_SOON_DAYS and deliverable.open_tasks:
            risks.append(
                f"{label}/{deliverable.tag}: due in {left} d,"
                f" {deliverable.open_tasks} open tasks"
            )
    if project.is_committed() and project.last_activity is None:
        risks.append(f"{label}: no activity found")
    elif project.is_committed() and project.last_activity:
        quiet_days = (now - project.last_activity).days
        if quiet_days >= QUIET_DAYS:
            risks.append(f"{label}: no activity for {quiet_days} d")
    if project.failed_run:
        risks.append(f"{label}: CI {project.failed_run}")
    return risks


def report_store(
    owner: str,
    store: Path,
    period: tuple[datetime, datetime],
    sessions_by_clone: dict[Path, int],
    now: datetime,
) -> tuple[list[str], list[str]]:
    """One store's Projects lines and its risks."""
    today = now.date()
    projects = find_projects(owner, store)
    read_projects_file(store, projects)
    risks = read_items(store, projects, today)
    for project in projects.values():
        read_goal(project)
    with ThreadPoolExecutor() as pool:
        list(
            pool.map(lambda project: read_activity(project, *period), projects.values())
        )
    shown, quiet, paused = [], [], []
    for project in projects.values():
        if project.clone:
            project.period_sessions = sessions_by_clone.get(project.clone, 0)
        is_recent = (
            project.last_activity is not None
            and (now - project.last_activity).days < ACTIVE_DAYS
        )
        if project.section == "Paused":
            paused.append(project)
        elif project.section == "Done":
            continue
        elif project.section == "Active" or is_recent:
            shown.append(project)
        else:
            quiet.append(project)
    with ThreadPoolExecutor() as pool:
        list(pool.map(read_failed_run, shown))
    shown.sort(
        key=lambda project: (
            project.deadline() or date.max,
            -(project.last_activity.timestamp() if project.last_activity else 0),
        )
    )
    lines = [f"## {owner} · {store}"]
    for project in shown:
        lines += render_project(project, today)
        risks += assess_risks(project, today, now)
    if quiet:
        lines.append("- quiet: " + ", ".join(project.name for project in quiet))
    if paused:
        lines.append(
            "- paused: "
            + ", ".join(f"{project.name} ({project.goal})" for project in paused)
        )
    return lines, risks


def collect_projects(
    start: datetime, end: datetime, sessions_by_clone: dict[Path, int]
) -> list[str]:
    """The Projects and At risk sections, for the period [start, end)."""
    owners = read_setting("DEBRIEF_OWNERS")
    if not owners:
        return ["# Projects", "- not set up: DEBRIEF_OWNERS is not set", "# At risk"]
    now = datetime.now().astimezone()
    lines = [
        (
            f"# Projects, shown: listed Active or active in {ACTIVE_DAYS} d;"
            " nearest deadline first, then latest activity"
        )
    ]
    risks: list[str] = []
    for owner in owners:
        pattern = STORE_PATTERN.format(owner=owner)
        markers = sorted(Path.home().glob(f"{pattern}/{STORE_MARKER}"))
        if not markers:
            lines += [f"## {owner}", f"- not set up: no notebook store at ~/{pattern}"]
        for marker in markers:
            store_lines, store_risks = report_store(
                owner, marker.parent, (start, end), sessions_by_clone, now
            )
            lines += store_lines
            risks += store_risks
    return [*lines, "# At risk", *(f"- {risk}" for risk in risks)]
