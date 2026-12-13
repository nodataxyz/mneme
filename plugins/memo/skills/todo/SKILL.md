---
name: todo
description: Track the current project's open items in its TODO.md, kept in the folder's folio notebook, outside the repo - init, convert, add, answer, finish, reorder, check and fix. Use whenever work leaves something open (a todo, a bug, a question or an action for the user), when the user answers or ticks an item, before a session ends, or when the user asks "what's next". Acts only on a TODO.md managed by /todo. Argument, if any, is an optional `@path/TODO.md` then what to do (e.g. "init", "convert", "add ...", "check").
argument-hint: "[@path/TODO.md] [init|convert|check|fix|add ...]"
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/todo.sh *), Bash(folio --dir), Read(~/*/*/notebooks/**), Edit(~/*/*/notebooks/**), Write(~/*/*/notebooks/**), Read(~/**/notes/**), Edit(~/**/notes/**), Write(~/**/notes/**)
---

# TODO

Request: $ARGUMENTS

## Target file

- First argument ending in `.md` (leading `@` optional): that file. Edit a file outside
  the current notebook only when the user names it this way.
- Otherwise: `TODO.md` in the current folder's notebook, printed by `folio --dir`
  (for a repository, the notebook named after it in its owner's store; a `notes/`
  folder inside any other folder). This is the script's default when no file is
  passed. Never write a `TODO.md` into a repo.
- No notebook here (`folio --dir` fails): only `init` creates one; any other
  operation relays the message and stops.
- `init` with no store serving the folder: `todo.sh init` fails and folio's
  message says so. Ask the user: set up the owner's store first (clone its notes
  repository where folio's message says, then init again), or a local `notes/`
  folder in this folder (`todo.sh init --local`, unsynced; inside a repository it
  would sit in the repo, so recommend the store there). Never choose for them.

A file is managed when its first line is `<!-- managed by /todo -->`. Never edit an
unmanaged `TODO.md`, except through `convert`.

## Script

`${CLAUDE_SKILL_DIR}/scripts/todo.sh init [--local|file] | check [file]`. Exit 0 ok, 1 format errors,
2 missing / not managed / already exists. On exit 2, relay its message and stop: it
names the command to run (`/todo init` or `/todo convert`). Never create the file
unasked.

## Format

```markdown
<!-- managed by /todo -->
# TODO

## You
- [ ] ? A question for the user. Recommended: yes.
- [ ] ! An action only the user can do (sudo, admin rights, their machine).

## Now
- [ ] The one item being worked on.

## Next
- [ ] The queue, in order: the first item is next.

## Later
- [ ] Backlog, unordered.
      Detail goes indented under its item, a few lines at most.
```

- Sections in this order: `You`, `Now`, `Next`, `Later`. Empty ones may stay or go.
- One line per item, as an instruction or a question. Longer detail goes in a detail
  file under `todo/` next to `TODO.md`, linked from the item by its relative path
  (`todo/<slug>.md`).
- When adding an item, the user may name an existing note it relates to: link it from
  the item. Never create a note for an item.
- `You` items start with `?` (question, with the recommended answer when there is one)
  or `!` (action).
- `Now` holds one item at most.
- No `Done` section: a finished item is deleted; the store's git history records it
  (a local `notes/` keeps no history).

## Operations

- **Init:** `todo.sh init [--local|file]`. Refuses an existing file.
- **Convert** an existing unmanaged `TODO.md` (the target, or one the user names,
  e.g. in a repo) into the managed target in the notebook:
  1. Read it. Map each open item to a section, keeping its wording; drop done items.
  2. Content that is not an item (prose, other headings, unclear status): ask the user
     where it goes, or whether to move it to a detail file in `todo/`.
  3. Show the full converted file and wait for the user's confirmation.
  4. Write it with the marker as first line, then run `check` until it passes. A
     source file in a repo is left for the user to remove.
- **What's next:** answer in a few lines: the `Now` item, else the first `Next` item;
  the `You` items blocking it, then the other `You` items, questions first; the count of
  remaining `Next` and `Later` items. Nothing open: say so.
- **Add:** when work leaves something open, add it to the right section before moving
  on. An unanswered question goes under `You` before the session ends.
- **Answer:** the user answers on the item's line (`→ yes`), ticks it (`[x]`), or answers
  in the session. Act on it, then delete the item.
- **Finish:** delete the item; if it was `Now`, move the first `Next` item up. Delete
  its detail file in `todo/` too, after moving any lasting content to the project's
  `README.md` or `ARCHITECTURE.md`. A linked note is left as it is.
- **Reorder:** move items when priorities change. Never reword the user's items.
- **Check / fix:** `todo.sh check [file]` prints each format error with its line number
  and lists ticked items waiting for removal. Fix by hand, keeping the wording, and
  rerun until it passes.

Run `check` after every edit. Never commit a store: folio's `folio-sync` service
commits and syncs it.
