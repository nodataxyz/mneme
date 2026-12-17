"""The health of dixie's own stores and user services: the Health section of /debrief.

Checks, read-only, one line each: `ok`, the problem, `not set up` (the store or
tool is absent from this host, or unconfigured: memo and logbook each work
without the other, and the backup is optional) or `not read` (a failure):
  - logbook layout: the log still in memex's folder, where logbook writes nothing;
    then the backup check is left out while the log is missing (it would only
    say `not set up` until the migration);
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
from pathlib import Path

from repositories import shorten_home

# logbook's paths, owned by its log/scripts/common.sh.
LOG_ENTRIES = Path.home() / "logbook/log/entries.jsonl"
LOGBOOK_STATE = "~/.cache/logbook/log"
# The log before memex became logbook (common.sh's OLD_LOG_DIR), where logbook's
# guard refuses to write while it is there. Removed with migrate/logbook-dir.sh.
OLD_LOG_DIR = "~/memex/log"
LAST_BACKUP_FILE = Path(LOGBOOK_STATE, "last-backup").expanduser()
RUN_LOG = f"{LOGBOOK_STATE}/run.log"
# The sweep backs up daily; one missed day is not news.
BACKUP_MAX_AGE_DAYS = 2
FOLIO_SYNC_UNIT = "folio-sync.service"
STORE_FOLDER = "notebooks"  # folio's: a store is ~/<host or notes>/<owner>/notebooks
# A problem's pointer to where to look (", see <log>", ", in `<command>`"): the
# detail's, not the overview's.
POINTER = re.compile(r",\s+(?:see|in)\s+.*$")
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


def check_logbook_layout(is_log_moved: bool) -> list[str]:
    """The log still in memex's folder: logbook refuses to write until it moves.
    Removed with migrate/logbook-dir.sh, once every host is migrated."""
    if is_log_moved:
        return ["ok"]
    if LOG_ENTRIES.exists():
        why = (
            "an old memex wrote it after the move: restart every Claude process"
            " (Remote Control servers too), then move it to ~/tmp"
        )
    else:
        why = "logbook writes nothing until mneme's migrate/logbook-dir.sh runs"
    return [f"{OLD_LOG_DIR} still there: {why} (ARCHITECTURE.md, Migration)"]


def read_health() -> list[tuple[str, str]]:
    """Every check's findings: (check, state), one per finding."""
    # Why the store or tool a check needs is absent; None when it is there.
    no_folio = None if shutil.which("folio") else "folio is not installed"
    no_systemd = None if shutil.which("systemctl") else "no systemctl on this host"
    is_log_moved = not Path(OLD_LOG_DIR).expanduser().exists()
    no_log = None if LOG_ENTRIES.exists() else "no logbook log on this host"
    # A log not moved yet: its backup check waits for the migration.
    is_backup_checked = is_log_moved or no_log is None
    checks = [
        ("logbook layout", lambda: check_logbook_layout(is_log_moved), None),
        *([("backup", check_backup, no_log)] if is_backup_checked else []),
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
    """The Health section: one `- <check>: <state>` line per finding."""
    return ["# Health", *(f"- {name}: {state}" for name, state in read_health())]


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


def health_problems(findings: list[tuple[str, str]]) -> list[str]:
    """The overview's At risk lines for Health, "<what>: <sentence>": each problem
    without its pointer to where to look (the detail keeps it), `folio check`'s in
    one line, by kind; then one line naming the checks not set up, one those not
    read."""
    lines: list[str] = []
    notebooks: dict[str, list[str]] = {}  # folio check's findings by kind
    for name, state in findings:
        if not is_problem(state):
            continue
        # "<path>: <kind>, <detail>" or "<path>: <kind>".
        path, _, finding = state.partition(": ")
        if name == "notebooks" and finding:
            kind = finding.split(",")[0].replace(": ", " — ")
            notebooks.setdefault(kind, []).append(name_folio_path(path))
        else:
            lines.append(f"- {name}: {POINTER.sub('', state).rstrip('.')}.")
    if notebooks:
        kinds = "; ".join(
            f"{kind} ({name_some(names)})" for kind, names in notebooks.items()
        )
        lines.append(f"- notebooks (`folio check`): {kinds}.")
    for word in ("not set up", "not read"):
        names = list(dict.fromkeys(n for n, s in findings if s.startswith(word + ":")))
        if names:
            lines.append(f"- {', '.join(names)}: {word} (`/debrief detail`).")
    return lines
