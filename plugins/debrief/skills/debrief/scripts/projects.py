"""The Projects and At risk sections of /debrief's one screen (the machine only).

Projects are computed, not listed by hand (memo's todo SKILL.md, Projects): in each
notebook store of DEBRIEF_OWNERS, every notebook folder and every reference note
tagged #project at the store's root. The store's PROJECTS.md adds what no data
shows: a project's section (Active: shown even when quiet; Paused, Done: hidden),
its due date, its deliverables, what a paused project waits for.

Per project, read-only:
  - activity: with a clone, the latest of its commits (local and remote
    branches, bots and the stash left out) and its transcripts' writes (any
    session in its clone's folder or below: reading each transcript over
    ACTIVE_DAYS would cost seconds); without one, its notebook's files or its
    note; counted in calendar days;
  - open items: its TODO.md's untagged open items under You, Now and Next;
    a deliverable's open tasks: the store's open items tagged [<tag>];
  - CI: each workflow's latest run on the clone's default branch (gh), shown
    projects only.

Shown: listed Active, or with activity in the last ACTIVE_DAYS days; one line per
group of last work (today, this week, older), each ordered by nearest deadline (the
project's or a deliverable's), then latest activity; then the deliverables by due
date, the quiet (not shown) and the paused, a line each.

At risk: a deliverable due within DUE_SOON_DAYS days with open tasks; past-due
projects, deliverables and items; a project the user committed to (listed Active)
with no activity for QUIET_DAYS days; a failed CI run; a PROJECTS.md line naming
no home.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from health import run_command
from repositories import COMMIT_REFS, GITHUB_REMOTE, TRANSCRIPTS_DIR, clones_named
from waiting import (
    TODO_MARKER,
    find_stores,
    no_store,
    read_open_items,
    read_setting,
)

ACTIVE_DAYS = 30
LAST_WORK_GROUPS = ("Today", "This week", "Older")  # describe's, in this order
QUIET_DAYS = 7  # also the "older" group of last work, shown with its age
DUE_SOON_DAYS = 7
# Runs read per repository: enough to hold each workflow's latest.
RUNS_READ = 20
# memo's todo.sh owns these formats; this reads them as its check does.
PROJECTS_FILE = "PROJECTS.md"
NOTEBOOK_MARKER = ".notebook"
PROJECT_TAG = re.compile(r"(^|\s)#project(\s|$)")
PROJECT_LINE = re.compile(r"^- ([A-Za-z0-9._-]+)(?:: (.+))?$")
DELIVERABLE_LINE = re.compile(r"^\s+- ([a-z0-9-]+): (.+)$")
DUE = re.compile(r"(?:^|\s)due\s+(\d{4}-\d{2})(-\d{2})?\.?\s*$")
TASK_TAG = re.compile(r"^(?:[?!] )?\[([a-z0-9-]+)\] ")
OPEN_ITEM_SECTIONS = ("You", "Now", "Next")
HIDDEN_SECTIONS = ("Paused", "Done")
# A workflow run's conclusions that mean it failed (not success, skipped, neutral,
# cancelled, or waiting for an approval).
FAILED_CONCLUSIONS = ("failure", "timed_out", "startup_failure")
# Commits read back at most for a project's last activity (older: "no activity found").
COMMITS_LOOKBACK_DAYS = 90
BOT_SUFFIX = "[bot]"  # a bot's author name, as GitHub's apps sign
# Lines read at most to find a transcript's working folder.
CWD_LINES = 200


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
    goal: str = (
        ""  # PROJECTS.md's; on the screen only a paused project's (what it waits for)
    )
    due: date | None = None
    deliverables: list[Deliverable] = field(default_factory=list)
    open_items: int = 0
    last_activity: datetime | None = None
    failed_run: str = ""
    ci_not_read: str = ""  # why gh could not be read

    def deadline(self) -> date | None:
        """The nearest of its own and its deliverables' due dates."""
        dates = [self.due, *(deliverable.due for deliverable in self.deliverables)]
        return min((day for day in dates if day), default=None)

    def is_committed(self) -> bool:
        """The user said it matters: listed Active (deliverables included)."""
        return self.section == "Active"

    def is_shown(self, now: datetime) -> bool:
        """Listed Active, or active in ACTIVE_DAYS days, and neither paused nor done."""
        if self.section in HIDDEN_SECTIONS:
            return False
        is_recent = (
            self.last_activity is not None
            and days_since(self.last_activity, now) < ACTIVE_DAYS
        )
        return self.section == "Active" or is_recent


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


def format_due(day: date | None, today: date) -> str:
    """'due <day> (<days left> d)', or 'no date'."""
    return f"due {day} ({(day - today).days} d)" if day else "no date"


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


def read_projects_file(store: Path, projects: dict[str, Project]) -> list[str]:
    """Apply PROJECTS.md; return the risks of its lines naming no home."""
    path = store / PROJECTS_FILE
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []  # a store with nothing to add
    except (OSError, UnicodeDecodeError) as error:
        return [f"{path}: not read: {error}"]
    if not lines or lines[0] != TODO_MARKER:
        return []
    homeless: list[str] = []
    section, project = "", None
    for line in lines:
        if line.startswith("## "):
            section, project = line[3:].strip(), None
        elif match := PROJECT_LINE.match(line):
            project = projects.get(match[1])
            if project is None:
                if section != "Done":  # a done project's home may be gone
                    homeless.append(
                        f"{path}: {match[1]} has neither a notebook nor a #project"
                        " note: its line is not shown"
                    )
                continue
            project.section = section
            project.goal, project.due = parse_due(match[2] or "")
        elif project and (match := DELIVERABLE_LINE.match(line)):
            outcome, due = parse_due(match[2])
            project.deliverables.append(Deliverable(match[1], outcome, due))
        elif not line.startswith((" ", "\t")):
            project = None
    return homeless


def read_items(store: Path, projects: dict[str, Project], today: date) -> list[str]:
    """Count open items and tagged tasks; return the past-due items."""
    by_tag = {d.tag: d for p in projects.values() for d in p.deliverables}
    past_due = []
    for todo_file in sorted(store.glob("*/TODO.md")):
        try:
            items = read_open_items(todo_file)
        except (OSError, UnicodeDecodeError):
            continue  # the Waiting on you section reports it
        project = projects.get(todo_file.parent.name)
        # A paused or done project's own items wait with it; its tasks for another
        # project's deliverable still count there.
        is_waiting = project is not None and project.section in HIDDEN_SECTIONS
        for item in items:
            tag = TASK_TAG.match(item.title)
            if tag and tag[1] in by_tag:
                by_tag[tag[1]].open_tasks += 1
            elif project and item.section in OPEN_ITEM_SECTIONS:
                project.open_items += 1  # read only when shown: never paused or done
            text, due = parse_due(item.title)  # on its own line, as memo reads it
            if due and due < today and not is_waiting:
                past_due.append(f"item due {due}: {text} · {todo_file}:{item.line}")
    return past_due


def latest_change(paths: list[Path]) -> datetime | None:
    """The latest modification time of paths; those gone since listed are skipped."""
    times = []
    for path in paths:
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            continue  # deleted since the glob (Claude Code's cleanup, an editor)
    return datetime.fromtimestamp(max(times)).astimezone() if times else None


def transcript_folder(folder: Path) -> Path | None:
    """The working folder of a transcript folder's sessions, from a record's cwd."""
    for transcript in folder.glob("*.jsonl"):
        try:
            with transcript.open(encoding="utf-8", errors="replace") as lines:
                for _, line in zip(range(CWD_LINES), lines, strict=False):
                    record = json.loads(line) if '"cwd"' in line else None
                    if isinstance(record, dict) and record.get("cwd"):
                        return Path(record["cwd"])
        except (OSError, ValueError):  # gone, or a line being written
            continue
    return None


def last_session(clone: Path) -> datetime | None:
    """The latest transcript write of a session in clone or a folder below it."""
    # Claude Code names a folder after its path, every other character a "-":
    # other paths share a name or its start (a.b and a_b; mneme-site for mneme),
    # so the sessions' cwd decides; a folder of its exact name with none, its own.
    prefix = re.sub(r"[^A-Za-z0-9]", "-", str(clone))

    def is_own(folder: Path) -> bool:
        if folder.name != prefix and not folder.name.startswith(prefix + "-"):
            return False
        cwd = transcript_folder(folder)
        return cwd.is_relative_to(clone) if cwd else folder.name == prefix

    folders = [
        folder for folder in TRANSCRIPTS_DIR.glob(f"{prefix}*") if is_own(folder)
    ]
    return latest_change([t for folder in folders for t in folder.glob("*.jsonl")])


def latest_commit(clone: Path) -> datetime | None:
    """Its latest commit in COMMITS_LOOKBACK_DAYS days, as Done selects them, bots' left out."""
    since = datetime.now().astimezone() - timedelta(days=COMMITS_LOOKBACK_DAYS)
    log = git(
        clone,
        "log",
        *COMMIT_REFS,
        f"--since={since.isoformat()}",
        "--format=%cI%x09%an",
    )
    times = [
        datetime.fromisoformat(moment)
        for moment, _, author in (line.partition("\t") for line in log.splitlines())
        if not author.endswith(BOT_SUFFIX)
    ]
    return max(times, default=None)  # --all lists by date, not strictly


def read_activity(project: Project) -> None:
    """Set its last activity."""
    if project.clone:
        # Its commits and sessions: its notebook also changes with work elsewhere
        # (a note moved across notebooks rewrites the links of every other).
        moments = [latest_commit(project.clone), last_session(project.clone)]
        project.last_activity = max((m for m in moments if m), default=None)
    else:
        # No clone: its notes and items are its work (not folio's markers).
        home = project.home
        files = (
            [home]
            if home.is_file()
            else [p for p in home.rglob("[!.]*") if p.is_file()]
        )
        project.last_activity = latest_change(files)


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


def describe(project: Project, now: datetime) -> tuple[str, str]:
    """Its group of last work, and its name with its age when older, open items, date."""
    last = project.last_activity
    days = days_since(last, now) if last else None
    details = []
    if days is None or days >= QUIET_DAYS:
        group = "Older"
        details.append(f"{days} d" if days is not None else "no activity found")
    else:
        group = "Today" if days == 0 else "This week"
    if project.open_items:
        details.append(f"{project.open_items} open")
    if project.due:
        details.append(format_due(project.due, now.date()))
    return group, f"{project.name} ({', '.join(details)})" if details else project.name


def assess_risks(project: Project, now: datetime) -> list[str]:
    """Its deadlines near or past, its silence if committed, its failed CI."""
    today = now.date()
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
    if project.is_committed():
        if project.last_activity is None:
            risks.append(f"{label}: no activity found")
        elif (quiet_days := days_since(project.last_activity, now)) >= QUIET_DAYS:
            risks.append(f"{label}: no activity for {quiet_days} d")
    if project.failed_run:
        risks.append(f"{label}: CI {project.failed_run}")
    return risks


def render_store(
    owner: str, store: Path, projects: list[Project], now: datetime
) -> tuple[list[str], list[str]]:
    """One store's Projects lines and its projects' risks."""
    shown = sorted(
        (project for project in projects if project.is_shown(now)),
        key=lambda project: (
            project.deadline() or date.max,
            -(project.last_activity.timestamp() if project.last_activity else 0),
        ),
    )
    lines = [f"## {owner} · {store}"]
    groups: dict[str, list[str]] = {group: [] for group in LAST_WORK_GROUPS}
    for project in shown:
        group, text = describe(project, now)
        groups[group].append(text)
    lines += [
        f"- {group}: {', '.join(names)}" for group, names in groups.items() if names
    ]
    deliverables = sorted(
        (
            (project, deliverable)
            for project in shown
            for deliverable in project.deliverables
        ),
        key=lambda pair: pair[1].due or date.max,
    )
    lines += [
        f"- Due: {project.name} › {deliverable.tag}: {deliverable.outcome}"
        f" · {format_due(deliverable.due, now.date())}"
        f" · {deliverable.open_tasks} open tasks"
        for project, deliverable in deliverables
    ]
    risks = [risk for project in shown for risk in assess_risks(project, now)]
    quiet = [p.name for p in projects if not p.section and not p.is_shown(now)]
    if quiet:
        lines.append("- Quiet: " + ", ".join(quiet))
    paused = [
        f"{p.name} ({p.goal})" if p.goal else p.name
        for p in projects
        if p.section == "Paused"
    ]
    if paused:
        lines.append("- Paused: " + ", ".join(paused))
    return lines, risks


def collect_projects() -> list[str]:
    """The Projects and At risk sections, as of now."""
    owners = read_setting("DEBRIEF_OWNERS")
    if not owners:
        return ["# Projects", "- not set up: DEBRIEF_OWNERS is not set", "# At risk"]
    now = datetime.now().astimezone()
    stores: list[tuple[str, Path | None, list[Project]]] = []
    risks: list[str] = []
    for owner in owners:
        found = find_stores(owner)
        if not found:
            stores.append((owner, None, []))
        for store in found:
            projects = find_projects(owner, store)
            risks += read_projects_file(store, projects)
            risks += read_items(store, projects, now.date())
            stores.append((owner, store, list(projects.values())))
    every = [project for _, _, projects in stores for project in projects]
    # Mostly waiting on git and gh: one pool for every store's projects.
    with ThreadPoolExecutor() as pool:
        visible = [p for p in every if p.section not in HIDDEN_SECTIONS]
        list(pool.map(read_activity, visible))
        list(pool.map(read_failed_run, [p for p in every if p.is_shown(now)]))
    lines = [
        (
            f"# Projects, shown: listed Active or active in {ACTIVE_DAYS} d; by last"
            " work, then nearest deadline, then latest activity; Due: by date"
        )
    ]
    for owner, store, projects in stores:
        if store is None:
            lines += [f"## {owner}", no_store(owner)]
            continue
        store_lines, store_risks = render_store(owner, store, projects, now)
        lines += store_lines
        risks += store_risks
    unread = [p for p in every if p.ci_not_read]
    reasons: dict[str, list[str]] = {}
    for project in unread:  # one line per reason, not per project
        reasons.setdefault(project.ci_not_read, []).append(
            f"{project.owner}/{project.name}"
        )
    risks += [f"CI not read for {', '.join(n)}: {why}" for why, n in reasons.items()]
    return [*lines, "# At risk", *(f"- {risk}" for risk in risks)]
