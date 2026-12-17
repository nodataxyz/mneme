"""The health of dixie's own stores and user services: the Health section of /debrief.

Checks, read-only, one line each: `ok`, the problem, `not set up` (the store or
tool is absent from this host, or unconfigured: memo and memex each work
without the other, and the backup is optional) or `not read` (a failure):
  - memex layout: memex's stores in an older layout, where memex writes nothing;
    then, of the checks below, those whose store is missing are left out (they
    would only say `not set up` until the migration);
  - backup: memex's last pushed backup, stale past BACKUP_MAX_AGE_DAYS;
  - knowledge writes: changes the writers moved to `git stash` in ~/memex/knowledge
    (a failed gate, no answer from the model, an interrupted run);
  - knowledge proposals: dream proposals approved and not applied yet, or failed
    (the open ones wait on the user: Waiting on you, describe_open_proposals);
  - notebooks: `folio check` (notebooks gone astray, stores that do not sync);
  - folio-sync: the systemd user unit that syncs the notebook stores;
  - user services: other systemd user units that failed.
Infrastructure health is not checked here. On the overview, its problems join At
risk (health_problems).
"""

import json
import os
import re
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

from repositories import shorten_home

# memex's paths, owned by its log/scripts/common.sh and knowledge/scripts/dream.sh.
LOG_ENTRIES = Path.home() / "memex/log/entries.jsonl"
KNOWLEDGE = "~/memex/knowledge"
KNOWLEDGE_DIR = Path(KNOWLEDGE).expanduser()
DREAM_PROPOSALS = KNOWLEDGE_DIR / ".dream/proposals.json"
MEMEX_STATE = "~/.cache/memex/log"
# memex's stores in an older layout, in the order of the guard in memex's
# log/scripts/common.sh, which refuses to write while one is there.
OLD_LAYOUT = (
    ("~/log/entries.jsonl", Path.exists),
    ("~/knowledge/.git", Path.is_dir),
    ("~/memex/.git", Path.is_dir),
)  # common.sh's -e, -d, -d
LAST_BACKUP_FILE = Path(MEMEX_STATE, "last-backup").expanduser()
RUN_LOG = f"{MEMEX_STATE}/run.log"
# The sweep backs up daily; one missed day is not news.
BACKUP_MAX_AGE_DAYS = 2
FOLIO_SYNC_UNIT = "folio-sync.service"
STORE_FOLDER = "notebooks"  # folio's: a store is ~/<host or notes>/<owner>/notebooks
# A problem's pointer to where to look (", see <log>", ", in `<command>`"): the
# detail's, not the overview's.
POINTER = re.compile(r",\s+(?:see|in)\s+.*$")
SECONDS_PER_DAY = 24 * 60 * 60


def run_command(command: list[str], cwd: Path | None = None) -> tuple[bool, str, str]:
    """Run <command>: (succeeded, its stdout, why it failed: its first error line)."""
    try:
        result = subprocess.run(
            command, cwd=cwd, capture_output=True, text=True, check=False
        )
    except OSError as error:  # the tool is missing
        return False, "", str(error)
    lines = (result.stderr or result.stdout).strip().splitlines()
    why = lines[0] if lines else f"exit {result.returncode}"
    return result.returncode == 0, result.stdout, why


def check_backup() -> list[str]:
    """The age of memex's last pushed backup."""
    if not os.environ.get("MEMEX_BACKUP_DIR"):
        return [
            "not set up: no MEMEX_BACKUP_DIR, memex's stores and auto memory exist only on this host"
        ]
    if not LAST_BACKUP_FILE.exists():
        return [f"no success yet, see {RUN_LOG}"]
    age_days = int((time.time() - LAST_BACKUP_FILE.stat().st_mtime) // SECONDS_PER_DAY)
    if age_days >= BACKUP_MAX_AGE_DAYS:
        return [f"last success {age_days} d ago, see {RUN_LOG}"]
    return [f"ok, last success {age_days} d ago"]


def check_knowledge_writes() -> list[str]:
    """Writes the knowledge writers kept aside in git stash."""
    is_read, output, why = run_command(
        ["git", "-C", str(KNOWLEDGE_DIR), "stash", "list"]
    )
    if not is_read:
        return [f"not read: {why}"]
    count = len(output.splitlines())
    if count:
        return [f"{count} failed or interrupted, in `git -C {KNOWLEDGE} stash list`"]
    return ["ok"]


DREAM_COMMAND = "`/knowledge dream [owner]`"  # the user's decision


def read_proposals() -> tuple[list[dict], str]:
    """The dream proposals, and why they could not be read ("" when they could)."""
    if not DREAM_PROPOSALS.exists():
        return [], ""
    try:
        proposals = json.loads(DREAM_PROPOSALS.read_text()).get("proposals", [])
    except (OSError, ValueError, AttributeError) as error:
        return [], str(error)
    return [p for p in proposals if isinstance(p, dict)], ""


def describe_open_proposals() -> str:
    """The open dream proposals, as "<n> open (<layer> <n>, …)"; "" when none."""
    proposals, _ = read_proposals()  # a read failure is Health's to report
    open_by_layer = Counter(
        str(p.get("layer") or "no layer")
        for p in proposals
        if p.get("status") == "open"
    )
    if not open_by_layer:
        return ""
    layers = ", ".join(
        f"{layer} {count}" for layer, count in sorted(open_by_layer.items())
    )
    return f"{open_by_layer.total()} open ({layers})"


def check_knowledge_proposals() -> list[str]:
    """Dream proposals approved and not applied, or failed to apply: one line each."""
    proposals, error = read_proposals()
    if error:
        return [f"not read: {error}"]
    # Approved before today: an apply cut short, which the next sweep finishes.
    today = time.strftime("%Y-%m-%d")
    stuck = sum(
        1
        for proposal in proposals
        if proposal.get("status") == "approved" and proposal.get("updated", "") < today
    )
    failed = sum(1 for proposal in proposals if proposal.get("status") == "failed")
    lines = []
    if stuck:
        lines.append(
            f"{stuck} approved before today, not applied: the next sweep applies them"
        )
    if failed:
        lines.append(f"{failed} failed to apply: {DREAM_COMMAND}")
    return lines or ["ok"]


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


def check_memex_layout() -> list[str]:
    """memex's stores in an older layout: memex refuses to write until they move."""
    old = [path for path, test in OLD_LAYOUT if test(Path(path).expanduser())]
    if not old:
        return ["ok"]
    if LOG_ENTRIES.exists():
        fix = (
            "an old memex wrote it after the move: update the plugins, restart every"
            " Claude process (Remote Control servers too), move it to ~/tmp"
        )
    else:
        fix = "memex writes nothing until mneme's migrate/memex-dir.sh runs"
    return [f"{', '.join(old)} in an older layout: {fix} (ARCHITECTURE.md, Migration)"]


def read_health() -> list[tuple[str, str]]:
    """Every check's findings: (check, state), one per finding."""
    # Why the store or tool a check needs is absent; None when it is there.
    no_knowledge = (
        None if (KNOWLEDGE_DIR / ".git").is_dir() else f"no {KNOWLEDGE} store"
    )
    no_folio = None if shutil.which("folio") else "folio is not installed"
    no_systemd = None if shutil.which("systemctl") else "no systemctl on this host"
    layout = check_memex_layout()
    memex_checks = [
        (
            "backup",
            check_backup,
            None if LOG_ENTRIES.exists() else "no memex log on this host",
        ),
        ("knowledge writes", check_knowledge_writes, no_knowledge),
        ("knowledge proposals", check_knowledge_proposals, no_knowledge),
    ]
    if layout != ["ok"]:  # a store not moved yet: its checks wait for the migration
        memex_checks = [check for check in memex_checks if check[2] is None]
    checks = [
        ("memex layout", lambda: layout, None),
        *memex_checks,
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


def health_problems(findings: list[tuple[str, str]]) -> list[str]:
    """The overview's At risk lines for Health, "<what>: <sentence>": each problem
    without its pointer to where to look (the detail keeps it), `folio check`'s by
    kind; then one line naming the checks not set up, one those not read."""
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
    lines += [
        f"- {', '.join(names)}: {kind}, says `folio check`."
        for kind, names in notebooks.items()
    ]
    for word in ("not set up", "not read"):
        names = list(dict.fromkeys(n for n, s in findings if s.startswith(word + ":")))
        if names:
            lines.append(f"- {', '.join(names)}: {word} (`/debrief detail`).")
    return lines
