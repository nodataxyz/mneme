"""The health of dixie's own stores and user services: the Health section of /debrief.

Checks, read-only, one line each: `ok`, the problem, `not set up` (the store or
tool is absent from this host, or unconfigured: memo and logbook each work
without the other, and the backup is optional) or `not read` (a failure):
  - backup: logbook's last pushed backup, stale past BACKUP_MAX_AGE_DAYS;
  - notebooks: `folio check` (notebooks gone astray, stores that do not sync);
  - folio-sync: the systemd user unit that syncs the notebook stores;
  - user services: other systemd user units that failed.
Infrastructure health is not checked here. On the overview, its problems join At
risk (health_problems).
"""

import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from repositories import shorten_home

# logbook's paths, owned by its log/scripts/common.sh.
LOG_ENTRIES = Path.home() / "logbook/log/entries.jsonl"
LOGBOOK_STATE = "~/.cache/logbook/log"
LAST_BACKUP_FILE = Path(LOGBOOK_STATE, "last-backup").expanduser()
RUN_LOG = f"{LOGBOOK_STATE}/run.log"
# The sweep backs up daily; one missed day is not news.
BACKUP_MAX_AGE_DAYS = 2
FOLIO_SYNC_UNIT = "folio-sync.service"
STORE_FOLDER = "notebooks"  # folio's: a store is ~/<host or notes>/<owner>/notebooks
# A problem's pointer to where to look (", see <log>", ", in `<command>`"): the
# detail's, not the overview's.
POINTER = re.compile(r",\s+(?:see|in)\s+.*$")
# How folio check's finding starts its fix, after ": " (an orphan's: folio mv or
# folio forget).
FOLIO_FIX = "folio "
SECONDS_PER_DAY = 24 * 60 * 60
# Notebooks named per kind of `folio check` finding on the overview; the rest counted.
FOLIO_NAMES_SHOWN = 5


def describe_exit(result: subprocess.CompletedProcess) -> str:
    """Why a command failed: its first error line, else its exit code."""
    lines = (result.stderr or result.stdout).strip().splitlines()
    return lines[0] if lines else f"exit {result.returncode}"


def run_command(command: list[str], cwd: Path | None = None) -> tuple[bool, str, str]:
    """Run <command>: (succeeded, its stdout, why it failed: its first error line)."""
    try:
        result = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, check=False
        )
    except OSError as error:  # the tool is missing
        return False, "", str(error)
    return result.returncode == 0, result.stdout, describe_exit(result)


def check_backup() -> list[str]:
    """The age of logbook's last pushed backup."""
    if not os.environ.get("LOGBOOK_BACKUP_DIR"):
        return [
            "not set up: no LOGBOOK_BACKUP_DIR, logbook's stores and auto memory exist only on this host"
        ]
    if not LAST_BACKUP_FILE.exists():
        return [f"no success yet, see {RUN_LOG}"]
    age_days = int((time.time() - LAST_BACKUP_FILE.stat().st_mtime) // SECONDS_PER_DAY)
    if age_days >= BACKUP_MAX_AGE_DAYS:
        return [f"last success {age_days} d ago, see {RUN_LOG}"]
    return [f"ok, last success {age_days} d ago"]


def check_notebooks() -> list[str]:
    """folio check's findings, one line each."""
    is_clean, output, why = run_command(["folio", "check"])
    if is_clean:
        return ["ok"]
    return [line for line in output.splitlines() if line.strip()] or [
        f"not read: {why}"
    ]


def check_folio_sync() -> list[str]:
    """The state of the folio-sync user unit."""
    is_read, output, why = run_command(
        ["systemctl", "--user", "show", "-p", "LoadState,ActiveState", FOLIO_SYNC_UNIT]
    )
    if not is_read:
        return [f"not read: {why}"]
    states = dict(line.partition("=")[::2] for line in output.splitlines())
    if states.get("LoadState") == "not-found":
        return [f"not set up: no {FOLIO_SYNC_UNIT}, the notebook stores do not sync"]
    active_state = states.get("ActiveState", "unknown")
    return (
        ["ok, active"]
        if active_state == "active"
        else [f"{FOLIO_SYNC_UNIT} is {active_state}"]
    )


def check_user_services() -> list[str]:
    """Failed systemd user units but folio-sync (checked on its own), one line each."""
    is_read, output, why = run_command(
        ["systemctl", "--user", "list-units", "--failed", "--plain", "--no-legend"]
    )
    if not is_read:
        return [f"not read: {why}"]
    units = [line.split()[0] for line in output.splitlines() if line.strip()]
    return [f"{unit} failed" for unit in units if unit != FOLIO_SYNC_UNIT] or [
        "ok, none failed"
    ]


def read_health() -> list[tuple[str, str]]:
    """Every check's findings: (check, state), one per finding."""
    # Why the store or tool a check needs is absent; None when it is there.
    no_folio = None if shutil.which("folio") else "folio is not installed"
    no_systemd = None if shutil.which("systemctl") else "no systemctl on this host"
    no_log = None if LOG_ENTRIES.exists() else "no logbook log on this host"
    checks = [
        ("backup", check_backup, no_log),
        ("notebooks", check_notebooks, no_folio),
        ("folio-sync", check_folio_sync, no_folio or no_systemd),
        ("user services", check_user_services, no_systemd),
    ]
    return [
        (name, state)
        for name, check, missing in checks
        for state in ([f"not set up: {missing}"] if missing else check())
    ]


def collect_health() -> list[str]:
    """The detail's Health section: its problems (detail_problems)."""
    return ["# Health", *detail_problems(read_health())]


def is_problem(state: str) -> bool:
    """A finding to act on: neither ok nor a check that could not run."""
    return not (state == "ok" or state.startswith(("ok, ", "not set up:", "not read:")))


def name_folio_path(path: str) -> str:
    """A path folio check reports, named as the overview names notebooks:
    <owner>/<notebook>, <owner>'s store, else the path from home."""
    folder = Path(path)
    if folder.parent.name == STORE_FOLDER:
        return f"{folder.parent.parent.name}/{folder.name}"
    if folder.name == STORE_FOLDER:
        return f"{folder.parent.name}'s store"
    return shorten_home(path)


def name_some(names: list[str]) -> str:
    """The first FOLIO_NAMES_SHOWN names, then how many more."""
    shown = ", ".join(names[:FOLIO_NAMES_SHOWN])
    more = len(names) - FOLIO_NAMES_SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


@dataclass(frozen=True)
class NotebookFinding:
    """One `folio check` finding: its kind, its notebook, its fix (a folio command)."""

    kind: str
    notebook: str
    fix: str = ""


@dataclass
class Problems:
    """The findings both screens show, grouped once: the problems, then the checks
    that could not run."""

    others: list[tuple[str, str]] = field(default_factory=list)  # (check, state)
    notebooks: list[NotebookFinding] = field(default_factory=list)
    # (check, why) of the checks not set up, then of those not read.
    missing: dict[str, list[tuple[str, str]]] = field(
        default_factory=lambda: {"not set up": [], "not read": []}
    )


def group_problems(findings: list[tuple[str, str]]) -> Problems:
    """The problems among findings, `folio check`'s parsed apart."""
    problems = Problems()
    for name, state in findings:
        for word, missing in problems.missing.items():
            if state.startswith(f"{word}: "):
                missing.append((name, state.removeprefix(f"{word}: ")))
        if not is_problem(state):
            continue
        # "<path>: <kind>, <detail>" or "<path>: <kind>"; an orphan's detail ends
        # with its fix, ": folio mv …, or folio forget …".
        path, _, finding = state.partition(": ")
        if name == "notebooks" and finding:
            _, has_fix, fix = finding.rpartition(f": {FOLIO_FIX}")
            problems.notebooks.append(
                NotebookFinding(
                    kind=finding.split(",")[0].replace(": ", " — "),
                    notebook=name_folio_path(path),
                    fix=f"{FOLIO_FIX}{fix}" if has_fix else "",
                )
            )
        else:
            problems.others.append((name, state))
    return problems


def name_kinds(
    notebooks: list[NotebookFinding], name: Callable[[list[str]], str]
) -> str:
    """`folio check`'s findings by kind, "<kind> (<notebooks, named>); …"."""
    by_kind: dict[str, list[str]] = {}
    for finding in notebooks:
        by_kind.setdefault(finding.kind, []).append(finding.notebook)
    return "; ".join(f"{kind} ({name(names)})" for kind, names in by_kind.items())


def health_problems(findings: list[tuple[str, str]]) -> list[str]:
    """The overview's At risk lines for Health, "<what>: <sentence>": each problem
    without its pointer to where to look (the detail keeps it), `folio check`'s in
    one line, by kind; then one line naming the checks not set up, one those not
    read."""
    problems = group_problems(findings)
    lines = [f"- {n}: {POINTER.sub('', s).rstrip('.')}." for n, s in problems.others]
    if problems.notebooks:
        kinds = name_kinds(problems.notebooks, name_some)
        lines.append(f"- notebooks (`folio check`): {kinds}.")
    for word, missing in problems.missing.items():
        if missing:
            names = ", ".join(dict.fromkeys(name for name, _ in missing))
            lines.append(f"- {names}: {word} (`/debrief detail`).")
    return lines


def detail_problems(findings: list[tuple[str, str]]) -> list[str]:
    """The detail's Health lines: the overview's, keeping what it drops (pointers,
    every notebook named, each one's fix under them, the reasons a check could not
    run); none: All healthy."""
    problems = group_problems(findings)
    lines = [f"- {name}: {state.rstrip('.')}." for name, state in problems.others]
    if problems.notebooks:
        kinds = name_kinds(problems.notebooks, ", ".join)
        lines.append(f"- notebooks (`folio check`): {kinds}.")
        lines += [f"  - {f.notebook}: {f.fix}" for f in problems.notebooks if f.fix]
    for word, missing in problems.missing.items():
        if missing:
            reasons = "; ".join(f"{n} ({why})" for n, why in dict.fromkeys(missing))
            lines.append(f"- {word}: {reasons}.")
    return lines or ["- All healthy."]
