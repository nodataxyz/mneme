"""The health of dixie's own stores: the Health section of /debrief.

Checks, read-only, one line each, `ok` or the problem:
  - backup: memex's last pushed backup (~/.cache/memex/log/last-backup), with
    MEMEX_BACKUP_DIR set; stale past BACKUP_MAX_AGE_DAYS.
  - knowledge writes: changes the writers moved to `git stash` in ~/knowledge
    (a failed gate, no answer from the model, an interrupted run).
  - knowledge proposals: dream proposals open (waiting for the user) or failed.
  - notebooks: `folio check` (notebooks gone astray, stores that do not sync).
  - folio-sync: the systemd user unit that syncs the notebook stores.
  - user services: systemd user units that failed.
A store or tool absent from this host is reported as such, not as a failure:
memo and memex each work without the other. Infrastructure health is not
checked here.
"""

import json
import os
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

LOG_ENTRIES = Path.home() / "log/entries.jsonl"
KNOWLEDGE_DIR = Path.home() / "knowledge"
DREAM_PROPOSALS = KNOWLEDGE_DIR / ".dream/proposals.json"
MEMEX_STATE_DIR = Path.home() / ".cache/memex/log"
LAST_BACKUP_FILE = MEMEX_STATE_DIR / "last-backup"
RUN_LOG = "~/.cache/memex/log/run.log"
# The sweep backs up daily; one missed day is not news.
BACKUP_MAX_AGE_DAYS = 2
FOLIO_SYNC_UNIT = "folio-sync.service"
SECONDS_PER_DAY = 24 * 60 * 60


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Run <command>, capturing its output; never raises on a non-zero exit."""
    return subprocess.run(command, capture_output=True, text=True, check=False)


def first_line(result: subprocess.CompletedProcess[str]) -> str:
    """The first line of a failed command's error output, or its exit code."""
    lines = (result.stderr or result.stdout).strip().splitlines()
    return lines[0] if lines else f"exit {result.returncode}"


def check_backup() -> str:
    """The age of memex's last pushed backup."""
    if not LOG_ENTRIES.exists():
        return "not set up: no memex log on this host"
    if not os.environ.get("MEMEX_BACKUP_DIR"):
        return "not configured: transcripts exist only on this host"
    if not LAST_BACKUP_FILE.exists():
        return f"no success yet, see {RUN_LOG}"
    age_days = int((time.time() - LAST_BACKUP_FILE.stat().st_mtime) // SECONDS_PER_DAY)
    if age_days >= BACKUP_MAX_AGE_DAYS:
        return f"last success {age_days} d ago, see {RUN_LOG}"
    return f"ok, last success {age_days} d ago"


def check_knowledge_writes() -> str:
    """Writes the knowledge writers kept aside in git stash."""
    if not (KNOWLEDGE_DIR / ".git").exists():
        return "not set up: no ~/knowledge store on this host"
    result = run(["git", "-C", str(KNOWLEDGE_DIR), "stash", "list"])
    if result.returncode != 0:
        return f"not read: {first_line(result)}"
    count = len(result.stdout.splitlines())
    if count:
        return f"{count} failed or interrupted, in `git -C ~/knowledge stash list`"
    return "ok"


def check_knowledge_proposals() -> str:
    """Dream proposals waiting for the user's decision, or failed to apply."""
    if not DREAM_PROPOSALS.exists():
        return "ok, none"
    try:
        proposals = json.loads(DREAM_PROPOSALS.read_text()).get("proposals", [])
    except (OSError, ValueError, AttributeError) as error:
        return f"not read: {error}"
    open_by_layer = Counter(
        proposal.get("layer")
        for proposal in proposals
        if proposal.get("status") == "open"
    )
    failed = sum(1 for proposal in proposals if proposal.get("status") == "failed")
    parts = []
    if open_by_layer:
        layers = ", ".join(
            f"{layer} {count}" for layer, count in sorted(open_by_layer.items())
        )
        parts.append(f"{open_by_layer.total()} open ({layers})")
    if failed:
        parts.append(f"{failed} failed to apply")
    if not parts:
        return "ok, none open"
    return " · ".join(parts) + ": `/knowledge dream [owner]`"


def check_notebooks() -> list[str]:
    """folio check's findings, one line each."""
    if not shutil.which("folio"):
        return ["not set up: folio is not installed"]
    result = run(["folio", "check"])
    findings = [line for line in result.stdout.splitlines() if line.strip()]
    if result.returncode == 0:
        return ["ok"]
    return findings or [f"not read: {first_line(result)}"]


def check_folio_sync() -> str:
    """The state of the folio-sync user unit."""
    result = run(["systemctl", "--user", "is-active", FOLIO_SYNC_UNIT])
    state = result.stdout.strip() or first_line(result)
    return "ok, active" if state == "active" else f"{FOLIO_SYNC_UNIT} is {state}"


def check_user_services() -> list[str]:
    """Failed systemd user units, one line each."""
    result = run(
        ["systemctl", "--user", "list-units", "--failed", "--plain", "--no-legend"]
    )
    if result.returncode != 0:
        return [f"not read: {first_line(result)}"]
    failed = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
    return [f"{unit} failed" for unit in failed] or ["ok, none failed"]


def collect_health() -> list[str]:
    """The Health section: one `- <check>: <state>` line per finding."""
    checks = [
        ("backup", [check_backup()]),
        ("knowledge writes", [check_knowledge_writes()]),
        ("knowledge proposals", [check_knowledge_proposals()]),
        ("notebooks", check_notebooks()),
        ("folio-sync", [check_folio_sync()]),
        ("user services", check_user_services()),
    ]
    return ["# Health"] + [
        f"- {name}: {state}" for name, states in checks for state in states
    ]
