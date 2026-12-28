"""Settings, clones, names and the transcripts' folder as debrief's modules share them: one definition each
(where stores, clones and notebooks are: memo's lib/places.py, shared with the name trigger)."""

import os
import re
import subprocess
from functools import cache
from pathlib import Path

import lib_path  # noqa: F401 - memo's lib/ on the path, for places
from places import STORE_FOLDER, find_repositories

TRANSCRIPTS_DIR = Path.home() / ".claude/projects"
# The commits a report reads: every ref but the stash (its commits are no work done).
COMMIT_REFS = ("--exclude=refs/stash", "--all")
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


def clones_named(
    owner: str | None, name: str, is_stray_kept: bool = False
) -> list[Path]:
    """The clones of <owner>/<name> (owner None: any) that count, one per repository
    (memo's places), with the strays if kept, resolved: as git names them."""
    counted, strays = find_repositories(owner)
    kept = [stray for stray, _ in strays] if is_stray_kept else []
    return sorted(
        clone.resolve() for clone in [*counted.values(), *kept] if clone.name == name
    )


def shorten_home(path: str) -> str:
    """A path under home as ~/…; others unchanged."""
    home = str(Path.home())
    return "~" + path.removeprefix(home) if path.startswith(home + "/") else path


@cache
def github_names(root: Path) -> set[str]:
    """owner/name, lowercased, of every GitHub remote of the repository."""
    urls = run(["git", "remote", "-v"], cwd=root).split()
    return {match[1].lower() for url in urls if (match := GITHUB_REMOTE.search(url))}


def read_setting(name: str) -> list[str]:
    """The words of environment variable <name>; empty when unset."""
    return os.environ.get(name, "").split()


def name_place(project: str, goal: str) -> str:
    """Where a task is: "<project> › <goal>", or the project alone for no goal."""
    return f"{project} › {goal}" if goal else project


def no_store(owner: str) -> str:
    """Why the owner has no store: a `not set up` note."""
    return f"not set up: no notebook store at ~/*/{owner}/{STORE_FOLDER}"
