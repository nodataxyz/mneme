"""What a note declares about itself: a "<key>: <value>" line among its first lines
(note's SKILL.md: `aliases:`, `milestone:`)."""

from pathlib import Path

LINES_READ = 10


def read_first_lines(note: Path) -> list[str]:
    """The note's first lines, stripped; none when it cannot be read."""
    try:
        with note.open(encoding="utf-8") as file:
            return [
                line.strip() for _, line in zip(range(LINES_READ), file, strict=False)
            ]
    except (OSError, UnicodeDecodeError):
        return []


def find_declared(lines: list[str], key: str) -> str:
    """The value the first "<key>: <value>" line declares, the key's case aside; "" for
    none."""
    for line in lines:
        name, colon, value = line.partition(":")
        if colon and name.lower() == key and value.strip():
            return value.strip()
    return ""
