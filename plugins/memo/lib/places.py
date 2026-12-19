"""Where an owner's notebook stores, clones and notebooks are, as every memo screen finds
them (the name trigger, debrief): one rule, git-free (folders and folio's markers).

- A host folder holds owners' clones or stores (GitHub, Codeberg, notes): not hidden,
  not ~/scratch or ~/tmp (scratch topics, test runs and the sandbox: copies, no
  owner's).
- A store: ~/<host>/<owner>/notebooks, marked by folio's .folio.
- A clone: ~/src/<host>/<owner>/<name> or ~/<host>/<owner>/<name>, a repository's main
  checkout (its .git a folder: a worktree's is a file), not a store, under no hidden
  folder. A link to a clone is that clone, named by the clone's own folder when both
  are found, ranked where it was best found (a clone linked into ~/src is ~/src's).
  Two clones of one <owner>/<name> (as folders write it, case included; both layouts,
  or two hosts): the first counts, ~/src's before ~/<host>'s, a folder before
  a link, then by the path found; the other is a stray, said at risk.
- A notebook: a folder of a store (.notebook), or a clone's own notes/ (folio's
  `init --local`); a store's wins over a clone's of the same name.

The name trigger matches a prompt's words case aside: it pairs a notebook with the
clone of its name case aside too (index_owner).

Locating a path (a session's folder, a worktree) is not finding: debrief asks git
(repositories.find_repo_root), the name trigger its own rule (locate_session).
"""

import glob
from dataclasses import dataclass
from pathlib import Path

STORE_FOLDER = "notebooks"
STORE_MARKER = ".folio"  # folio's marker of a notebook store
NOTEBOOK_MARKER = ".notebook"  # and of a notebook
LOCAL_NOTEBOOK = "notes"  # a folder's own notebook (folio's `init --local`)
CODE_ROOT = "src"  # ~/src/<host>/<owner>/<name>: the layout by role
NOT_HOSTS = (CODE_ROOT, "scratch", "tmp")  # ~/src holds hosts; the others, copies


@dataclass(frozen=True)
class Notebook:
    """A project's notebook, with the clone of the same name that counts, if any."""

    path: Path
    clone: Path | None
    is_local: bool  # the clone's own notes/, not a store's folder


@dataclass(frozen=True)
class Owner:
    """Where an owner's stores, notebooks and clones are, as found under home."""

    stores: list[Path]
    notebooks: dict[str, Notebook]  # by name
    clones: dict[str, Path]  # the clones that count, by name
    strays: list[tuple[Path, Path]]  # (a clone left out, the one that counts)


def is_host(name: str) -> bool:
    """Whether a folder of home or of ~/src holds owners' clones or stores."""
    return not name.startswith(".") and name not in NOT_HOSTS


def is_owner_folder(host: str, owner: str) -> bool:
    """Whether <host>/<owner> is an owner's folder: a host's, not hidden."""
    return is_host(host) and not owner.startswith(".")


def clone_roots() -> tuple[Path, Path]:
    """Where clones are, deepest first: ~/src/<host>/<owner>/<name>, then
    ~/<host>/<owner>/<name>."""
    home = Path.home()
    return home / CODE_ROOT, home


def escape_owner(owner: str | None) -> str:
    """A glob's owner part: any owner for None, else the owner's folder name, taken
    literally (case included, as folders write it)."""
    return "*" if owner is None else glob.escape(owner)


def is_owner(folder: str, owner: str | None) -> bool:
    """Whether an owner folder is the owner's (None: anyone's): its name, as written
    (an owner holding a "/" names no folder)."""
    return owner is None or folder == owner


def find_stores(owner: str | None = None) -> dict[str, list[Path]]:
    """The owners' notebook stores, by owner (None: every owner's)."""
    stores: dict[str, list[Path]] = {}
    pattern = f"*/{escape_owner(owner)}/{STORE_FOLDER}/{STORE_MARKER}"
    for marker in sorted(Path.home().glob(pattern)):
        host, owner_folder = marker.parents[2].name, marker.parents[1].name
        if is_owner_folder(host, owner_folder) and is_owner(owner_folder, owner):
            stores.setdefault(owner_folder, []).append(marker.parent)
    return stores


def find_repositories(
    owner: str | None = None,
) -> tuple[dict[str, Path], list[tuple[Path, Path]]]:
    """The clone that counts of each repository of the owner (None: every owner's), by
    "<owner>/<name>" as its folders write it, and the strays: (a clone left out, the
    one that counts). A clone found through links too is named by its own folder and
    ranks where it was best found: ~/src before ~/<host>, a folder before a link, then
    by the path it was found at."""
    best: dict[Path, tuple[int, bool, Path]] = {}  # each clone's real folder: its rank
    path_of: dict[Path, Path] = {}  # and the path that names it
    for depth, root in enumerate(clone_roots()):
        for git_folder in sorted(root.glob(f"*/{escape_owner(owner)}/*/.git")):
            clone = git_folder.parent
            host, owner_folder = clone.parents[1].name, clone.parent.name
            if not is_owner_folder(host, owner_folder) or not is_owner(
                owner_folder, owner
            ):
                continue
            # A repository's main checkout (a worktree's .git is a file), not a store.
            if not git_folder.is_dir() or (clone / STORE_MARKER).exists():
                continue
            real, is_link = clone.resolve(), clone.is_symlink()
            best[real] = min(
                best.get(real, (depth, is_link, clone)), (depth, is_link, clone)
            )
            if real not in path_of or (path_of[real].is_symlink() and not is_link):
                path_of[real] = clone
    counted: dict[str, Path] = {}
    strays: list[tuple[Path, Path]] = []
    for real in sorted(best, key=best.__getitem__):
        clone = path_of[real]
        repository = f"{clone.parent.name}/{clone.name}"
        if repository in counted:
            strays.append((clone, counted[repository]))
        else:
            counted[repository] = clone
    return counted, strays


def find_owner(owner: str) -> Owner:
    """The owner's stores, its notebooks (its stores' folders, a name in two: the
    first store's; then its clones' own notes/, a store's name winning), its clones
    that count and its strays."""
    stores = find_stores(owner).get(owner, [])
    counted, strays = find_repositories(owner)
    clones = {clone.name: clone for clone in counted.values()}
    notebooks: dict[str, Notebook] = {}
    for store in stores:
        for marker in sorted(store.glob(f"*/{NOTEBOOK_MARKER}")):
            name = marker.parent.name
            notebooks.setdefault(name, Notebook(marker.parent, clones.get(name), False))
    for name, clone in clones.items():
        if (clone / LOCAL_NOTEBOOK / NOTEBOOK_MARKER).exists():
            notebooks.setdefault(name, Notebook(clone / LOCAL_NOTEBOOK, clone, True))
    return Owner(stores, notebooks, clones, strays)
