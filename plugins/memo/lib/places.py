"""Where an owner's notebook stores, clones and notebooks are, as every memo screen finds
them (the name trigger, debrief): one rule, git-free (folders and folio's markers).

- A host folder holds owners' clones or stores (GitHub, Codeberg, notes): not hidden,
  not ~/scratch or ~/tmp (scratch topics, test runs and the sandbox: copies, no
  owner's).
- A store: ~/<host>/<owner>/notebooks, marked by folio's .folio.
- A clone: ~/src/<host>/<owner>/<name> or ~/<host>/<owner>/<name>, a repository's main
  checkout (its .git a folder: a worktree's is a file), not a store, under no hidden
  folder. A link to another clone is that clone. Two clones of one <owner>/<name>
  (both layouts, or two hosts): the first counts, ~/src's before ~/<host>'s, then by
  host; the other is a stray, said at risk.
- A notebook: a folder of a store (.notebook), or a clone's own notes/ (folio's
  `init --local`); a store's wins over a clone's of the same name.

Locating a path (a session's folder, a worktree) is not finding: debrief asks git
(repositories.find_repo_root), the name trigger its own rule (locate_session).
"""

from dataclasses import dataclass
from pathlib import Path

STORE_FOLDER = "notebooks"
STORE_MARKER = ".folio"  # folio's marker of a notebook store
NOTEBOOK_MARKER = ".notebook"  # and of a notebook
LOCAL_NOTEBOOK = "notes"  # a folder's own notebook (folio's `init --local`)
CODE_ROOT = "src"  # ~/src/<host>/<owner>/<name>: the layout by role
# Clone roots, deepest first: ~/src/<host>/<owner>/<name>, ~/<host>/<owner>/<name>.
CLONE_ROOTS = (Path.home() / CODE_ROOT, Path.home())
NOT_HOSTS = ("scratch", "tmp")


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


def find_repositories(
    owner: str = "*", name: str = "*"
) -> tuple[dict[str, Path], list[tuple[Path, Path]]]:
    """The clone that counts of each <owner>/<name> ("*": any), by "<owner>/<name>"
    (~/src's first, then by host), and the strays: (a clone left out, the one that
    counts). A link to a clone found is that clone, under the clone's name."""
    home = Path.home()
    candidates: list[Path] = []
    for root in CLONE_ROOTS:
        found = [
            git_folder.parent
            for git_folder in sorted(root.glob(f"*/{owner}/{name}/.git"))
            if not (root == home and git_folder.parents[2].name == CODE_ROOT)
        ]  # ~/src seen from home left out
        # A root's folders before its links: a clone keeps its name beside a link.
        candidates += sorted(found, key=Path.is_symlink)
    counted: dict[str, Path] = {}
    strays: list[tuple[Path, Path]] = []
    seen: set[Path] = set()
    for clone in candidates:
        host = clone.parents[1].name
        if (
            not is_host(host)
            or not is_clone(clone)
            or (real := clone.resolve()) in seen
        ):
            continue
        seen.add(real)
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
