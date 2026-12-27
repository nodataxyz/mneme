#!/usr/bin/env python3
"""Collect the /debrief report.

Usage: collect.py [machine|<repository>] [period] [detail] [--session <id>]
       collect.py now | needs-you
  (none)        inside a clone, that clone's repository; elsewhere, machine
  machine       the machine's overview: Running, Waits on you (waiting.py: the
                questions and actions), Changed since you last looked (changes.py), and At
                risk (projects.py's risks and Health's problems) when something is
                wrong; with detail, Done, Running, Waiting on you, Health. Outside
                clones only
  <repository>  one clone, named `<name>`, `<owner>/<name>` or by a path
                (~/src/<Host>/<owner>/<name> or ~/<Host>/<owner>/<name>);
                inside a clone, only that clone. A name that reads as a
                period (week, a date), now or needs-you needs its <owner>/ or path
  period        today (default), yesterday, week (the last 7 days), YYYY-MM-DD,
                or YYYY-MM-DD to YYYY-MM-DD (both days included)
  now           what now: the focus list's projects with their tasks and goals, then the
                others active this week (projects.py). Outside clones only
  needs-you     every item waiting on the user, by project, numbered as on the
                overview (for /triage). Outside clones only
--session marks the calling session in Running.
A repository's report: Done, Running, Waiting on you. The period applies to
Done only: on the machine, a period gives the detail. Scopes and
the separation rule: ARCHITECTURE.md, debrief. Waiting on you (waiting.py) and
Health (health.py) have their sources in their own docstrings.

Sources of Done and Running, read-only:
  - Claude Code transcripts (~/.claude/projects): the user's prompts, the
    final reply of each turn, recaps (away summaries) and session titles.
    Sessions without a prompt, typed or relayed by another session
    (ARCHITECTURE.md, Typed prompts: not `claude -p` or SDK runs), shorter than
    SHORT_SESSION in the period, or started under /tmp or ~/tmp (tests) are
    left out.
  - git: the user's commits (their user.email) on all branches, plus the
    current `git status` of each repository. On the machine, the
    repositories are those the sessions of the period worked in.
  - GitHub: the user's events (`gh api users/<me>/events`), private ones
    included, which GitHub keeps for 90 days, 300 events at most.
  - Running: `claude agents --json` (interactive and background), each
    matched to its tmux pane through the process tree, and to its transcript
    for its title and latest recap. A pane's screen is never read: it may
    hold secrets.

Prints a title line (`# Debrief, <host or folder>, <period or now>`), then one
`# ` heading per section. The overview and now are rendered: ordered, grouped,
capped and counted, the skill only shortening their items and recaps. The others are a
compact dump, one line per item, Done grouped by repository. A source that
cannot be read is printed in its section instead of stopping the rest.
Exit codes: 0 done, 1 bad scope (no such clone, several, or one refused
inside another clone), 64 usage.
"""

import json
import re
import socket
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from changes import (
    LastLook,
    collect_changes,
    read_last_look,
    read_merged_pull_requests,
    record_last_look,
)
from health import collect_health, health_problems, read_health
from projects import ProjectsReport, collect_projects
from repositories import (
    COMMIT_REFS,
    clones_named,
    find_repo_root,
    github_names,
    run,
    shorten_home,
)
from transcripts import (
    RELAYED,
    find_transcript,
    is_work,
    is_work_record,
    local_midnight,
    parse_timestamp,
    prompt_content,
    prompt_origin,
    read_records,
    week_start,
    written_since,
)
from waiting import (
    collect_waiting,
    read_setting,
    read_waiting,
    render_needs_you,
    render_waits_on_you,
)

MACHINE = "machine"
DETAIL = "detail"
NEEDS_YOU = "needs-you"
NOW = "now"  # /debrief now: the focus list's projects
# The machine's own screens: outside clones only, no period nor detail.
MACHINE_SCREENS = {NEEDS_YOU: "/triage", NOW: "/debrief now"}
RUNNING_SHOWN = 5  # the overview's sessions; the rest are counted
AT_RISK_SHOWN = 5  # the overview's risks; the rest are counted
# The overview's order of sessions by status: waiting on a prompt to allow a tool,
# then any other (idle: done with its turn), the busy last.
STATUS_RANKS = {"waiting": 0, "busy": 2}
TEST_FOLDERS = (Path("/tmp"), Path.home() / "tmp")
# The scopes before repositories: a usage error that names the new form.
OLD_SCOPES = ("repo", "session")
# Excerpt caps: enough to tell what a turn was about, small enough for a week.
PROMPT_CHARS = 400
REPLY_CHARS = 400
BODY_CHARS = 300
STAT_CHARS = 80
COMMENT_CHARS = 200
STATUS_LINES = 40
# GitHub serves at most 3 pages of 100 events, from the last 90 days.
EVENT_PAGES = 3
EVENTS_PER_PAGE = 100
EVENT_RETENTION = timedelta(days=90)
PULL_EVENTS = {
    "PullRequestEvent",
    "PullRequestReviewEvent",
    "PullRequestReviewCommentEvent",
}
RECAP_SUFFIX = " (disable recaps in /config)"
TMUX_PANE_FORMAT = "#{pane_pid}\t#{session_name}:#{window_index}.#{pane_index}"
COMMAND_TAG = re.compile(r"<command-(name|args)>(.*?)</command-\1>", re.DOTALL)
REF_PREFIX = re.compile(r"^refs/(heads|remotes|tags)/")


class UsageError(ValueError):
    """Bad command-line arguments (exit 64)."""


class ScopeError(ValueError):
    """The requested scope does not exist here (exit 1)."""


@dataclass(frozen=True)
class Window:
    """Half-open time range [start, end), timezone-aware."""

    start: datetime
    end: datetime

    def contains(self, moment: datetime) -> bool:
        return self.start <= moment < self.end


@dataclass
class Session:
    """What one transcript holds inside the window."""

    id: str
    title: str = ""
    cwd: str = ""
    branch: str = ""
    # At least one prompt, typed or relayed (in the whole transcript).
    is_prompted: bool = False
    start: datetime | None = None
    end: datetime | None = None
    # Chronological `you: …`, `relayed: …`, `claude: …` and `recap: …` lines.
    turns: list[str] = field(default_factory=list)
    # The latest recap in the window and its time.
    last_recap: tuple[datetime, str] | None = None

    def is_kept(self) -> bool:
        """Prompted, a session of work (transcripts.is_work), and not a test run."""
        if not (self.is_prompted and self.start and self.end):
            return False
        is_test = any(Path(self.cwd).is_relative_to(folder) for folder in TEST_FOLDERS)
        return not is_test and is_work(self.start, self.end)


@dataclass(frozen=True)
class LiveSession:
    """One running Claude session, as `claude agents --json` reports it."""

    pid: int
    id: str
    cwd: str
    kind: str
    status: str
    name: str
    started: datetime | None


def parse_day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise UsageError(f"not a date (YYYY-MM-DD): {text}") from None


def parse_period(words: list[str], today: date) -> Window:
    """Turn the period words into a window of whole local days."""
    match words or ["today"]:
        case ["today"]:
            first = last = today
        case ["yesterday"]:
            first = last = today - timedelta(days=1)
        case ["week"]:
            first, last = week_start(today), today
        case [day]:
            first = last = parse_day(day)
        case [start, "to", end]:
            first, last = parse_day(start), parse_day(end)
        case _:
            raise UsageError(f"unknown period: {' '.join(words)}")
    if last < first:
        raise UsageError(f"period ends before it starts: {' '.join(words)}")
    return Window(local_midnight(first), local_midnight(last + timedelta(days=1)))


def format_time(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M")


def clip(text: str, limit: int) -> str:
    """Text on one line, cut at limit characters."""
    text = re.sub(r"\s*\n\s*", " / ", text.strip())
    return text if len(text) <= limit else text[:limit].rstrip() + " […]"


def join_text_blocks(content: str | list) -> str:
    """The text of a message, whether a string or a list of blocks."""
    if isinstance(content, str):
        return content.strip()
    return "\n".join(
        block.get("text", "") for block in content if block.get("type") == "text"
    ).strip()


def prompt_text(content: str | list) -> str:
    """The prompt, with a slash command reduced to `/name args`."""
    text = join_text_blocks(content)
    tags = dict(COMMAND_TAG.findall(text))
    return f"{tags['name']} {tags.get('args', '')}" if "name" in tags else text


def read_session(path: Path, window: Window | None) -> Session:
    """Read one transcript, keeping only what falls inside the window."""
    session = Session(id=path.stem)
    ai_title = custom_title = ""
    pending_reply = ""  # last text of the current turn, kept at its end

    def end_turn() -> None:
        nonlocal pending_reply
        if pending_reply:
            session.turns.append(f"claude: {clip(pending_reply, REPLY_CHARS)}")
        pending_reply = ""

    for record in read_records(path):
        kind = record.get("type")
        if kind == "ai-title":
            ai_title = record.get("aiTitle", ai_title)
            continue
        if kind == "custom-title":
            custom_title = record.get("customTitle", custom_title)
            continue
        if not isinstance(record.get("timestamp"), str) or record.get("isSidechain"):
            continue
        origin = prompt_origin(record)
        session.is_prompted |= origin is not None
        moment = parse_timestamp(record["timestamp"])
        if window and not window.contains(moment):
            continue
        message = record.get("message") or {}
        if origin:
            if kind != "attachment":  # one queued mid-turn leaves the turn open
                end_turn()
            text = prompt_text(prompt_content(record))
            label = "relayed" if origin == RELAYED else "you"
            session.turns.append(f"{label}: {clip(text, PROMPT_CHARS)}")
        elif kind == "assistant":
            text = join_text_blocks(message.get("content", ""))
            pending_reply = text or pending_reply
        elif kind == "system" and record.get("subtype") == "away_summary":
            end_turn()
            recap = str(record["content"]).removesuffix(RECAP_SUFFIX)
            session.last_recap = (moment, recap)
            session.turns.append(f"recap: {clip(recap, REPLY_CHARS)}")
        else:
            continue
        session.cwd = record.get("cwd", session.cwd)
        session.branch = record.get("gitBranch", session.branch)
        if is_work_record(record):  # a recap is no work
            session.start = min(session.start or moment, moment)
            session.end = max(session.end or moment, moment)
    end_turn()
    session.title = custom_title or ai_title  # the user's /rename wins
    return session


def read_sessions(window: Window) -> list[Session]:
    """Every prompted transcript with activity in the window, by start."""
    sessions = []
    for _, path in written_since(window.start):
        try:
            sessions.append(read_session(path, window))
        except FileNotFoundError:
            continue  # deleted since listed (Claude Code's cleanup)
    kept = [session for session in sessions if session.is_kept()]
    # The filter above leaves only sessions with a start.
    return sorted(kept, key=lambda session: session.start or window.start)


def find_clones(argument: str, is_stray_kept: bool = False) -> list[Path]:
    """The clones <argument> names: a path, `<owner>/<name>` or `<name>` (those that
    count, with the strays if kept)."""
    if not argument:
        raise UsageError("an empty repository name")
    # A path starts with ~, /, . or ..; a name like .github does not.
    if argument.startswith("~") or argument.partition("/")[0] in ("", ".", ".."):
        root = find_repo_root(str(Path(argument).expanduser()))
        return [root] if root else []
    owner, _, name = argument.rpartition("/")
    if not name or "/" in owner:
        raise UsageError(
            f"not a repository name (<name> or <owner>/<name>): {argument}"
        )
    return clones_named(owner or None, name, is_stray_kept)


def resolve_repository(argument: str) -> Path:
    """The one clone <argument> names; ScopeError for none or several."""
    clones = find_clones(argument)
    if not clones:
        raise ScopeError(
            f"no clone {argument} under ~/src/<Host>/<owner> or ~/<Host>/<owner>"
        )
    if len(clones) > 1:
        listed = ", ".join(str(clone) for clone in clones)
        raise ScopeError(
            f"several clones match {argument}: {listed}; name one by its path"
        )
    return clones[0]


def group_by_repo(sessions: list[Session]) -> dict[Path | None, list[Session]]:
    """Sessions by the repository they worked in; None for other folders."""
    groups = defaultdict(list)
    for session in sessions:
        groups[find_repo_root(session.cwd)].append(session)
    return groups


def read_commits(root: Path, email: str, window: Window) -> list[str]:
    """The user's commits on all branches (stash excluded), one line each."""
    log = run(
        [
            "git", "log", *COMMIT_REFS, "--source",
            f"--author={email}", "--shortstat",
            f"--since={window.start.isoformat()}",
            f"--until={window.end.isoformat()}",
            "--format=%x1e%h%x1f%aI%x1f%S%x1f%s%x1f%b%x1f",
        ],
        cwd=root,
    )  # fmt: skip
    lines = []
    for entry in log.split("\x1e")[1:]:
        short_hash, moment, ref, subject, body, stat = entry.split("\x1f")
        when = format_time(parse_timestamp(moment))
        branch = REF_PREFIX.sub("", ref)
        stat = clip(stat, STAT_CHARS)
        lines.append(f"- {short_hash} {when} {branch}: {subject} ({stat})")
        if body.strip():
            lines.append(f"  {clip(body, BODY_CHARS)}")
    return lines


def render_session(session: Session) -> list[str]:
    assert session.start and session.end
    title = f' "{session.title}"' if session.title else ""
    span = f"{format_time(session.start)} → {format_time(session.end)}"
    return [
        (
            f"### Session {session.id}{title}, {span}, in {session.cwd}"
            f" on {session.branch or 'no branch'}"
        ),
        *(f"- {turn}" for turn in session.turns),
    ]


def render_repo(
    root: Path, names: set[str], window: Window, sessions: list[Session]
) -> list[str]:
    email = run(["git", "config", "user.email"], cwd=root).strip()
    status = run(["git", "status", "--short", "--branch"], cwd=root)
    lines = [
        f"## {root} (GitHub: {', '.join(sorted(names)) or 'none'}; author {email})",
        "### Commits",
        *(read_commits(root, email, window) or ["- none"]),
        "### Status now",
        *(f"- {line}" for line in status.splitlines()[:STATUS_LINES]),
    ]
    for session in sessions:
        lines += render_session(session)
    return lines


def describe_event(event: dict) -> str:
    """One line: when, where, what; the rest of the payload is dropped."""
    payload = event["payload"]
    pull = payload.get("pull_request") or {}
    issue = payload.get("issue") or {}
    number = pull.get("number") or issue.get("number")
    title = pull.get("title") or issue.get("title")
    comment = (payload.get("comment") or {}).get("body", "")
    parts = [
        format_time(parse_timestamp(event["created_at"])),
        event["repo"]["name"],
        event["type"].removesuffix("Event"),
        payload.get("action"),
        payload.get("ref_type"),
        REF_PREFIX.sub("", payload.get("ref") or ""),
        f"#{number}" if number else None,
        "(pull request)" if "pull_request" in issue else None,
        f'"{title}"' if title else None,
        (payload.get("review") or {}).get("state"),
        f"comment: {clip(comment, COMMENT_CHARS)}" if comment else None,
    ]
    return " ".join(part for part in parts if part)


def fetch_events(login: str, start: datetime) -> list[dict]:
    """The user's events, newest first, back to start or GitHub's limit."""
    events = []
    for page in range(1, EVENT_PAGES + 1):
        url = f"users/{login}/events?per_page={EVENTS_PER_PAGE}&page={page}"
        batch = json.loads(run(["gh", "api", url]))
        events += batch
        if not batch or parse_timestamp(batch[-1]["created_at"]) < start:
            break
    return events


def fetch_pull_title(repo: str, number: int) -> str | None:
    try:
        url = f"repos/{repo}/pulls/{number}"
        return run(["gh", "api", url, "--jq", ".title"]).strip() or None
    except subprocess.CalledProcessError:
        return None  # deleted repository or lost access: keep the event


def add_pull_titles(events: list[dict]) -> None:
    """Fill in the pull request titles the events feed leaves out, one call each."""
    untitled = [
        (event["repo"]["name"], pull)
        for event in events
        if event["type"] in PULL_EVENTS
        and (pull := event["payload"].get("pull_request"))
        and "title" not in pull
    ]
    keys = list(dict.fromkeys((repo, pull["number"]) for repo, pull in untitled))
    with ThreadPoolExecutor(max_workers=8) as pool:
        titles = dict(
            zip(keys, pool.map(lambda key: fetch_pull_title(*key), keys), strict=True)
        )
    for repo, pull in untitled:
        pull["title"] = titles[(repo, pull["number"])]


def describe_failure(error: Exception) -> str:
    """Why a source could not be read: the first line of its error."""
    detail = (
        getattr(error, "stderr", None) or str(error) or type(error).__name__
    ).strip()
    return detail.splitlines()[0] if detail else type(error).__name__


def not_read(header: str, error: Exception) -> list[str]:
    """A section that says why its source could not be read."""
    return [header, f"- not read: {describe_failure(error)}"]


def render_github(window: Window, names: set[str] | None) -> list[str]:
    """The user's GitHub events in the window; names limits the repos."""
    if names is not None and not names:
        return ["## GitHub", "- not set up: no GitHub remote"]
    try:
        # gh api, not gh config: a token-only login (GH_TOKEN) has no config.
        login = run(["gh", "api", "user", "--jq", ".login"]).strip()
        events = fetch_events(login, window.start)
    except (subprocess.CalledProcessError, OSError, ValueError) as error:
        return not_read("## GitHub", error)
    kept = [
        event
        for event in events
        if window.contains(parse_timestamp(event["created_at"]))
        and (names is None or event["repo"]["name"].lower() in names)
    ]
    add_pull_titles(kept)
    # At the cap, the oldest event read still in or after the window: more were cut.
    reached_cap = len(events) >= EVENTS_PER_PAGE * EVENT_PAGES and (
        parse_timestamp(events[-1]["created_at"]) >= window.start
    )
    too_old = window.start < datetime.now().astimezone() - EVENT_RETENTION
    note = ", incomplete: older events are gone" if reached_cap or too_old else ""
    lines = [f"- {describe_event(event)}" for event in kept]
    return [f"## GitHub, as {login}{note}", *(lines or ["- none"])]


def from_unix_milliseconds(value: object) -> datetime | None:
    """A Unix time in milliseconds as a local datetime, or None."""
    if not isinstance(value, int):
        return None
    return datetime.fromtimestamp(value / 1000).astimezone()


def read_live_sessions() -> list[LiveSession]:
    """Running sessions, interactive and background; raise if unreadable."""
    return [
        LiveSession(
            pid=int(record.get("pid", 0)),
            id=record.get("sessionId", ""),
            cwd=record.get("cwd", ""),
            kind=record.get("kind", ""),
            status=record.get("status", "unknown"),
            name=record.get("name", ""),
            started=from_unix_milliseconds(record.get("startedAt")),
        )
        for record in json.loads(run(["claude", "agents", "--json"]))
    ]


def list_tmux_panes() -> dict[int, str]:
    """Pane ids (session:window.pane) by the pid they run; empty without tmux."""
    try:
        output = run(["tmux", "list-panes", "-a", "-F", TMUX_PANE_FORMAT])
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {}
    pairs = (line.split("\t", 1) for line in output.splitlines())
    return {int(pid): pane for pid, pane in pairs}


def parent_pid(pid: int) -> int:
    """Parent process id, from /proc (1 when unknown)."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return 1
    # The command name is in parentheses and may hold spaces: the fields
    # follow the last ')'.
    return int(stat.rsplit(")", 1)[1].split()[1])


def find_pane(pid: int, panes: dict[int, str]) -> str | None:
    """The tmux pane running the process or one of its parents."""
    while pid > 1:
        if pid in panes:
            return panes[pid]
        pid = parent_pid(pid)
    return None


def format_age(elapsed: timedelta) -> str:
    """A duration as '5 min', '3 h' or '2 d'."""
    minutes = int(elapsed.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 24 * 60:
        return f"{minutes // 60} h"
    return f"{minutes // (24 * 60)} d"


def render_live_session(
    session: LiveSession,
    pane: str | None,
    is_own: bool,
    now: datetime,
    is_compact: bool,
) -> list[str]:
    """One line for the session, plus its latest recap when it has one; compact, for
    the overview: its line holds its folder, name, status and last activity only."""
    transcript = find_transcript(session.id)
    try:
        written = read_session(transcript, None) if transcript else None
        last_write = transcript.stat().st_mtime if transcript else None
    except FileNotFoundError:  # cleaned up since: the session without its details
        written = last_write = None
    own = "this session" if is_own else ""
    active = (
        f"active {format_age(now - datetime.fromtimestamp(last_write).astimezone())} ago"
        if written and last_write
        else ""
    )
    if is_compact:
        folder = f"`{shorten_home(session.cwd)}`" if session.cwd else ""
        parts = [folder, session.name, own]
        parts += [session.status, active]
    else:
        title = f'"{written.title}"' if written and written.title else ""
        up = f"up {format_age(now - session.started)}" if session.started else ""
        parts = [session.cwd, session.name, own, session.kind, session.status]
        parts += [f"tmux {pane}" if pane else "no tmux", up, active, title]
    lines = ["- " + " · ".join(part for part in parts if part)]
    if written and written.last_recap:
        recap_time, recap = written.last_recap
        age = format_age(now - recap_time)
        lines.append(f"  recap, {age} ago: {clip(recap, REPLY_CHARS)}")
    return lines


def render_live_sessions(
    own_session_id: str | None, root: Path | None, is_compact: bool = False
) -> list[str]:
    """The Claude sessions running now (in root's clone only, if given); compact, for
    the overview: those waiting on the user first (on a prompt to allow a tool, then
    done with their turn), the busy last, the first RUNNING_SHOWN, the rest counted."""
    sessions = [  # unreadable: collect() reports the section
        session
        for session in read_live_sessions()
        if root is None or find_repo_root(session.cwd) == root
    ]
    more = 0
    if is_compact:
        sessions.sort(key=lambda session: STATUS_RANKS.get(session.status, 1))
        more = max(0, len(sessions) - RUNNING_SHOWN)
        sessions = sessions[:RUNNING_SHOWN]
    panes = list_tmux_panes()
    now = datetime.now().astimezone()
    lines = [
        line
        for session in sessions
        for line in render_live_session(
            session,
            find_pane(session.pid, panes),
            session.id == own_session_id,
            now,
            is_compact,
        )
    ]
    lines += [f"… and {more} more: `/debrief detail`"] if more else []
    return ["# Running", *(lines or ["- none"])]


def parse_args(argv: list[str]) -> tuple[str | None, list[str], str | None, bool]:
    """Split argv into (machine or a repository, period words, session id, detail)."""
    words, session_id = list(argv), None
    is_detail = DETAIL in words
    if is_detail:
        words.remove(DETAIL)
    if "--session" in words:
        index = words.index("--session")
        if index + 1 >= len(words):
            raise UsageError("--session needs an id")
        session_id = words[index + 1]
        del words[index : index + 2]
    target = None
    if words and words[0] in OLD_SCOPES:
        raise UsageError(
            f"no {words[0]} scope any more: none for the current clone,"
            " machine, or a repository's name"
        )
    if words:
        try:
            parse_period(words[:1], date.today())
        except UsageError:  # not a period: what to cover
            target = words.pop(0)
    return target, words, session_id, is_detail


def select_root(target: str | None) -> Path | None:
    """The repository the report covers, or None for the machine."""
    current_root = find_repo_root(str(Path.cwd()))
    if current_root:  # separation: this clone only, whatever else shares its name
        if target is None or (
            target != MACHINE
            and current_root in find_clones(target, is_stray_kept=True)
        ):
            return current_root
        raise ScopeError(
            f"inside a clone, /debrief covers {current_root} only;"
            f" run /debrief {target} outside clones (~/ops, home)"
        )
    return None if target in (None, MACHINE) else resolve_repository(target)


def read_github_names(root: Path | None) -> set[str] | None:
    """root's GitHub names, None for the machine; ScopeError if unreadable."""
    try:
        return github_names(root) if root else None
    except (subprocess.CalledProcessError, OSError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        raise ScopeError(
            f"cannot read the remotes of {root}: {detail.strip()}"
        ) from None


def render_done(root: Path | None, names: set[str] | None, window: Window) -> list[str]:
    """The Done section: the period's work, by repository."""
    groups: dict[Path | None, list[Session]] = group_by_repo(read_sessions(window))
    if root:
        groups = {root: groups.get(root, [])}  # its sessions only, or none
    lines = [
        (
            f"# Done, {root or MACHINE}, "
            f"{format_time(window.start)} → {format_time(window.end)}"
        )
    ]
    for repo_root in sorted(repo_root for repo_root in groups if repo_root):
        try:
            repo_names = github_names(repo_root)
            lines += render_repo(repo_root, repo_names, window, groups[repo_root])
        except (subprocess.CalledProcessError, OSError) as error:
            lines += not_read(f"## {repo_root}", error)
    if groups.get(None):
        lines.append("## Sessions outside repositories")
        for session in groups[None]:
            lines += render_session(session)
    lines += render_github(window, names)
    return lines


def describe_period(window: Window) -> str:
    """The window's days: one day, or the first and the last."""
    first, last = window.start.date(), (window.end - timedelta(days=1)).date()
    return f"{first}" if first == last else f"{first} to {last}"


def collect_detail(
    root: Path | None, names: set[str] | None, window: Window, session_id: str | None
) -> list[str]:
    """The detail report (machine) or a repository's: its sections, read at once."""
    scope = shorten_home(str(root)) if root else socket.gethostname()
    sections = [
        ("# Done", lambda: render_done(root, names, window)),
        ("# Running", lambda: render_live_sessions(session_id, root)),
        (
            "# Waiting on you",
            lambda: collect_waiting(read_waiting(root, names or set())),
        ),
    ]
    if not root:  # dixie's own stores: the machine's report only
        sections.append(("# Health", collect_health))
    # Independent and mostly waiting on gh and git: run at once, printed in order.
    lines = [f"# Debrief, {scope}, {describe_period(window)}"]
    with ThreadPoolExecutor(max_workers=len(sections)) as pool:
        futures = [(header, pool.submit(render)) for header, render in sections]
        for header, future in futures:
            try:
                lines += future.result()
            except Exception as error:  # noqa: BLE001 - any failure stays in its section
                lines += not_read(header, error)
    return lines


def collect_overview(session_id: str | None) -> list[str]:
    """The machine's overview, rendered: Running, Waits on you, Changed since you last
    looked, and At risk when something is wrong; then the next look recorded, as far
    as Changed was read (changes.next_look), unless the projects were not."""
    now = datetime.now().astimezone()
    look = read_last_look(now)
    lines = [f"# Debrief, {socket.gethostname()}, now ({format_time(now)})"]
    # Independent and mostly waiting on gh and git: read at once, rendered in order.
    with ThreadPoolExecutor(max_workers=5) as pool:
        projects = pool.submit(collect_projects)
        waiting = pool.submit(read_waiting, None, set())
        health = pool.submit(read_health)
        running = pool.submit(render_live_sessions, session_id, None, True)
        owners = read_setting("DEBRIEF_OWNERS")
        merged = pool.submit(read_merged_pull_requests, owners, look.time)
        try:
            lines += running.result()
        except Exception as error:  # noqa: BLE001 - any failure stays in its section
            lines += not_read("# Running", error)
        # Said in Changed, the look then kept: no repository is known.
        projects_failure = "" if owners else "- not set up: DEBRIEF_OWNERS is not set"
        try:
            report = projects.result()
        except Exception as error:  # noqa: BLE001
            projects_failure = f"- projects: not read: {describe_failure(error)}"
            report = ProjectsReport([], [projects_failure])
        try:
            lines += render_waits_on_you(waiting.result(), report.order)
        except Exception as error:  # noqa: BLE001
            lines += not_read("# Waits on you", error)
        lines.append(f"# Changed since you last looked ({format_time(look.time)})")
        merged_lines: list[str] = []
        merged_failure = ""
        try:
            merged_lines = merged.result()
        except Exception as error:  # noqa: BLE001
            merged_failure = (
                f"- pull requests merged: not read: {describe_failure(error)}"
            )
        rank = {label: index for index, label in enumerate(report.order)}
        in_order = sorted(report.projects, key=lambda p: rank.get(p.label, len(rank)))
        next_look: LastLook | None = None  # nothing read: the look kept as it was
        try:
            failures = [f for f in (projects_failure, merged_failure) if f]
            changes, next_look = collect_changes(
                in_order, look, now, merged_lines, failures, not merged_failure
            )
            lines += changes
        except Exception as error:  # noqa: BLE001
            lines.append(f"- not read: {describe_failure(error)}")
        risks = report.risks
        try:
            risks += health_problems(health.result())
        except Exception as error:  # noqa: BLE001
            risks.append(f"- health: not read: {describe_failure(error)}")
        if risks:  # only when something is wrong
            more = len(risks) - AT_RISK_SHOWN
            lines += ["# At risk", *risks[:AT_RISK_SHOWN]]
            lines += [f"… and {more} more"] if more > 0 else []
    if next_look and not projects_failure:  # else an unknown repository moves on
        try:
            record_last_look(next_look)
        except OSError as error:
            lines.append(f"- last look not recorded: {describe_failure(error)}")
    return lines


def collect_now() -> list[str]:
    """/debrief now: the focus list's projects with their tasks and goals, then the others
    active this week, then the clones left out, if any."""
    now = datetime.now().astimezone()
    lines = [f"# Debrief, {socket.gethostname()}, what now ({format_time(now)})"]
    try:
        return lines + collect_projects(is_ci_read=False).lines
    except Exception as error:  # noqa: BLE001 - said, not raised
        return lines + not_read("# Focus", error)


def collect_needs_you() -> list[str]:
    """Every item waiting on the user, by project for /triage, numbered as the overview
    numbers them."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        projects = pool.submit(collect_projects, is_ci_read=False)
        waiting = pool.submit(read_waiting, None, set())
        try:
            order = projects.result().order
        except Exception:  # noqa: BLE001 - for the order only: the items still come
            order = []
        try:
            return render_needs_you(waiting.result(), order)
        except Exception as error:  # noqa: BLE001 - said, not raised
            return not_read("# Needs you", error)


def collect(argv: list[str]) -> str:
    target, period_words, session_id, is_detail = parse_args(argv)
    if target in MACHINE_SCREENS:
        if period_words or is_detail:
            raise UsageError(f"{target} takes no period nor {DETAIL}")
        try:
            select_root(MACHINE)  # refused inside a clone, as the machine is
        except ScopeError:
            raise ScopeError(
                f"{target} ({MACHINE_SCREENS[target]}) covers the machine: run it"
                " outside clones (~/ops, home)"
            ) from None
        screen = collect_needs_you() if target == NEEDS_YOU else collect_now()
        return "\n".join(screen)
    is_detail = is_detail or bool(period_words)  # the period is Done's only
    root = select_root(target)
    window = parse_period(period_words, date.today())
    names = read_github_names(root)  # None: every repository
    if root or is_detail:
        return "\n".join(collect_detail(root, names, window, session_id))
    return "\n".join(collect_overview(session_id))


def main() -> None:
    try:
        print(collect(sys.argv[1:]))
    except UsageError as error:
        print(f"collect.py: {error}", file=sys.stderr)
        sys.exit(64)
    except ScopeError as error:
        print(f"collect.py: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
