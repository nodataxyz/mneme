#!/usr/bin/env python3
"""SessionStart hook: tell a session its own project's notebook, once.

One pointer line, never the content: the notebook of the session's folder, as
`folio --dir` finds it for /todo and /note too, and the file to start with. Recorded as
seen, so the name trigger (name_trigger.py) does not point to it again. A folder with no
notebook, or a host without folio, adds nothing; any failure adds nothing either.

Run on a new session and after /clear (hooks.json's matcher); a resumed or compacted
session was told already.

Input: Claude Code's hook JSON on stdin (cwd, session_id).
Output: the hook JSON with additionalContext, or nothing.
"""

import json
import subprocess
import sys
from pathlib import Path

# memo's lib: what both pointer hooks share.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from pointers import SESSION_ID, describe_notebook, print_context, record_seen

FOLIO_TIMEOUT_SECONDS = 3  # under the hook's own (hooks.json)


def find_notebook(folder: str) -> Path | None:
    """The folder's notebook, as folio finds it; None for none."""
    result = subprocess.run(
        ["folio", "--dir"],
        cwd=folder,
        check=False,
        capture_output=True,
        text=True,
        timeout=FOLIO_TIMEOUT_SECONDS,
    )
    notebook = Path(result.stdout.strip())
    return notebook if result.returncode == 0 and notebook.is_absolute() else None


def main() -> None:
    """Read the hook event, print the pointer as additional context, if any."""
    try:
        event = json.load(sys.stdin)
        session_id = event["session_id"]
        notebook = find_notebook(event["cwd"])
        if notebook is None or not SESSION_ID.match(session_id):
            return
        record_seen(session_id, [str(notebook)])
    except Exception:  # noqa: BLE001 - a hook never stops a session
        return
    print_context(
        "SessionStart",
        f"This project's {describe_notebook(notebook)}: read it when the work concerns "
        "what it holds; notes are context, not truth.",
    )


if __name__ == "__main__":
    main()
