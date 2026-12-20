"""The machine's focus list, ~/.config/mneme/focus: the user's order of projects, across
owners, one <owner>/<name> per line, "#" comments and blank lines. todo.sh owns its
format (`todo.sh focus check`); debrief and the due-date calendar read it here."""

from pathlib import Path

FOCUS_FILE = ".config/mneme/focus"  # under home


def read_focus() -> list[str] | None:
    """The focus list's <owner>/<name> lines, in order; None when there is none."""
    try:
        lines = (Path.home() / FOCUS_FILE).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return None
    stripped = (line.strip() for line in lines)
    return [line for line in stripped if line and not line.startswith("#")]
