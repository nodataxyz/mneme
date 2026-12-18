"""Where an owner's notebook stores, clones and notebooks are, as every memo screen finds
them (the name trigger, debrief): one rule, git-free (folders and folio's markers).

- A host folder holds owners' clones or stores (GitHub, Codeberg, notes): not hidden,
  not ~/scratch or ~/tmp (scratch topics, test runs and the sandbox: copies, no
  owner's).
- A store: ~/<host>/<owner>/notebooks, marked by folio's .folio.
- A clone: ~/src/<host>/<owner>/<name> or ~/<host>/<owner>/<name>, a repository's main
  checkout (its .git a folder: a worktree's is a file), not a store, under no hidden
  folder. A link to another clone is that clone. One repository (<owner>/<name>)
  cloned twice: the first counts, ~/src's before ~/<host>'s; the other is a stray.
- A notebook: a folder of a store (.notebook), or a clone's own notes/ (folio's
  `init --local`); a store's wins over a clone's of the same name.

Locating a path (a session's folder, a worktree) is not finding: debrief asks git
(repositories.find_repo_root), the name trigger its own rule (locate_session).
"""

from pathlib import Path

STORE_FOLDER = "notebooks"
STORE_MARKER = ".folio"  # folio's marker of a notebook store
NOTEBOOK_MARKER = ".notebook"  # and of a notebook
LOCAL_NOTEBOOK = "notes"  # a folder's own notebook (folio's `init --local`)
CODE_ROOT = "src"  # ~/src/<host>/<owner>/<name>: the layout by role
NOT_HOSTS = ("scratch", "tmp")


def is_host(name: str) -> bool:
    """Whether a home folder (or one of ~/src) holds owners' clones or stores."""
    return not name.startswith(".") and name not in NOT_HOSTS


def is_clone(folder: Path) -> bool:
    """A repository's main checkout, not a store, under no hidden folder of home."""
    home = Path.home()
    folders = folder.relative_to(home).parts[:-1] if folder.is_relative_to(home) else ()
    return (
        (folder / ".git").is_dir()
        and not (folder / STORE_MARKER).exists()
        and not any(part.startswith(".") for part in folders)
    )


def find_stores(owner: str = "*") -> dict[str, list[Path]]:
    """The owners' notebook stores, by owner (owner "*": every one)."""
    stores: dict[str, list[Path]] = {}
    pattern = f"*/{owner}/{STORE_FOLDER}/{STORE_MARKER}"
    for marker in sorted(Path.home().glob(pattern)):
        host, owner_folder = marker.parents[2].name, marker.parents[1].name
        if is_host(host) and host != CODE_ROOT and not owner_folder.startswith("."):
            stores.setdefault(owner_folder, []).append(marker.parent)
    return stores


def find_clones(owner: str = "*", name: str = "*") -> list[Path]:
    """Every clone of <owner>/<name> ("*": any), ~/src's first; a link to a clone
    already found is not listed again."""
    home = Path.home()
    clones: list[Path] = []
    seen: set[Path] = set()
    for root in (home / CODE_ROOT, home):
        for git_folder in sorted(root.glob(f"*/{owner}/{name}/.git")):
            clone = git_folder.parent
            host = clone.parents[1].name
            if (root == home and host == CODE_ROOT) or not is_host(host):
                continue  # ~/src seen from home, or no host
            if clone.parent.name.startswith(".") or not is_clone(clone):
                continue
            if (real := clone.resolve()) not in seen:
                seen.add(real)
                clones.append(clone)
    return clones


def count_clones(clones: list[Path]) -> tuple[dict[str, Path], list[Path]]:
    """The clone that counts per repository, by "<owner>/<name>" (the first: ~/src's),
    and the strays: the others of a repository cloned twice."""
    counted: dict[str, Path] = {}
    strays: list[Path] = []
    for clone in clones:
        repository = f"{clone.parent.name}/{clone.name}"
        if repository in counted:
            strays.append(clone)
        else:
            counted[repository] = clone
    return counted, strays


def find_notebooks(owner: str, stores: list[Path]) -> dict[str, Path]:
    """The owner's notebooks, by name: its stores' (a name in two: the first's), then
    its clones' own notes/, a store's name winning."""
    notebooks: dict[str, Path] = {}
    for store in stores:
        for marker in sorted(store.glob(f"*/{NOTEBOOK_MARKER}")):
            notebooks.setdefault(marker.parent.name, marker.parent)
    counted, _ = count_clones(find_clones(owner))
    for clone in counted.values():
        if (clone / LOCAL_NOTEBOOK / NOTEBOOK_MARKER).exists():
            notebooks.setdefault(clone.name, clone / LOCAL_NOTEBOOK)
    return notebooks
