"""Clones and the transcripts' folder as the debrief sections find them: one definition each."""

import re
import subprocess
from functools import cache
from pathlib import Path

TRANSCRIPTS_DIR = Path.home() / ".claude/projects"
# A clone, in either home layout (memex's CLONE_ROOTS in log/scripts/common.sh):
# ~/src/<Host>/<owner>/<name> or ~/<Host>/<owner>/<name>.
CLONE_PATTERNS = ("src/*/{owner}/{name}", "*/{owner}/{name}")
# The commits a report reads: every ref but the stash (its commits are no work done).
COMMIT_REFS = ("--exclude=refs/stash", "--all")
# folio's marker of a notebook store (a git clone too, but no repository's).
STORE_MARKER = ".folio"
NOTEBOOK_MARKER = ".notebook"  # folio's marker of a notebook
LOCAL_NOTEBOOK = "notes"  # a folder's own notebook, folio's `init --local`
GITHUB_REMOTE = re.compile(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$")


def run(args: list[str], cwd: Path | None = None) -> str:
    """Run a command and return its stdout; raise on failure."""
    return subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, check=True
    ).stdout


@cache
def find_repo_root(folder: str) -> Path | None:
    """The main checkout of the repository holding folder (worktrees too)."""
    if not folder:  # Path("") is the current folder: it would claim another's session
        return None
    try:
        common = run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=Path(folder),
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None  # not a repository, or the folder is gone
    common_dir = Path(common)
    return common_dir.parent if common_dir.name == ".git" else common_dir


def is_clone(path: Path) -> bool:
    """A main checkout, outside hidden folders, and not a folio notebook store."""
    # Its folders under home, not its own name: a .github repository is a clone.
    # A symlinked clone may resolve outside home: no hidden folder of home then.
    home = Path.home().resolve()
    folders = path.parent.relative_to(home).parts if path.is_relative_to(home) else ()
    hidden = any(part.startswith(".") for part in folders)
    is_store = (path / STORE_MARKER).exists()  # a notebook store is a git clone too
    return not hidden and not is_store and find_repo_root(str(path)) == path


def clones_named(owner: str, name: str) -> list[Path]:
    """The clones of <owner>/<name> (owner "*": any), resolved, in either layout."""
    candidates = {
        path.resolve()
        for pattern in CLONE_PATTERNS
        for path in Path.home().glob(pattern.format(owner=owner, name=name))
    }
    return sorted(path for path in candidates if path.is_dir() and is_clone(path))


def local_notebooks(owner: str, stores: list[Path]) -> dict[str, Path]:
    """The local notebooks of <owner>'s clones (folio's `init --local`: a project
    keeping its notebook in its private repository), by the clone's name; a notebook
    of the same name in one of the owner's stores wins."""
    marker = f"{LOCAL_NOTEBOOK}/{NOTEBOOK_MARKER}"
    clones = sorted(
        {
            found.parent.parent.resolve()
            for pattern in CLONE_PATTERNS
            for found in Path.home().glob(
                f"{pattern.format(owner=owner, name='*')}/{marker}"
            )
        }
    )
    return {
        clone.name: clone / LOCAL_NOTEBOOK
        for clone in clones
        if is_clone(clone)
        and not any((store / clone.name / NOTEBOOK_MARKER).exists() for store in stores)
    }


def shorten_home(path: str) -> str:
    """A path under home as ~/…; others unchanged."""
    home = str(Path.home())
    return "~" + path.removeprefix(home) if path.startswith(home + "/") else path


@cache
def github_names(root: Path) -> set[str]:
    """owner/name, lowercased, of every GitHub remote of the repository."""
    urls = run(["git", "remote", "-v"], cwd=root).split()
    return {match[1].lower() for url in urls if (match := GITHUB_REMOTE.search(url))}
