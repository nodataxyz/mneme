---
name: todo
description: Track the current project's open items in its TODO.md, kept in the folder's folio notebook, outside the repo - init, convert, add, answer, finish, reorder, check and fix - and what no data shows about an owner's projects (deliverables, deadlines, pauses, Done) in its notebook store's PROJECTS.md (record, projects init, pause, resume, finish, reopen, check; deliverable finish). Use whenever work leaves something open (a todo, a bug, a question or an action for the user), when the user answers or ticks an item, before a session ends, when the user asks "what's next", or when they state a deliverable or a deadline, or pause or finish a project. Acts only on files managed by /todo. Argument, if any, is an optional `@path/TODO.md` (or `@path/PROJECTS.md`) then what to do (e.g. "init", "convert", "add ...", "check", "projects check").
argument-hint: "[@path/TODO.md] [init|convert|check|fix|add ...|projects ...]"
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

`${CLAUDE_SKILL_DIR}/scripts/todo.sh init [--local|file] | check [file] | projects init|check [file] | projects tasks <tag> [file]`.
Exit 0 ok, 1 format errors, 2 missing / not managed / already exists / no store. On
exit 2, relay its message and stop: it names the command to run (`/todo init`,
`/todo projects init` or `/todo convert`). Never create a file unasked.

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
- An answer: the user writes ` → <answer>` at the end of a `You` item, on its last
  line, right after its final period, question or exclamation mark, or its due date
  (`- [ ] ? Keep it? Recommended: yes. → yes`). So a `You` item's last line ends with
  one of them (`check` fails otherwise): write it so, and add a period to a line
  without one before recording an answer. The item is answered:
  it waits for Claude, not the user, and `/debrief` no longer shows it. An arrow
  inside the text (`Settings → Users`, `foo() → bar`) is no answer.
- `Now` holds one item at most.
- A deadline: `due YYYY-MM-DD` at the end of the item's line (before the user's
  answer, if any), before an optional final period (`- [ ] Ship v1. due 2026-12-20`); elsewhere on the line it is plain
  text. A day not known yet: `due YYYY-MM`, counted from the month's first day.
- A task for a deliverable (see Projects) starts with its tag: `- [ ] [client-a] Export
  the report as PDF.`, after `? ` or `! ` under `You`. Untagged items are the
  project's ongoing work. Any `TODO.md` of the store may work for any of its
  deliverables.
- `check` lists, without failing: ticked and answered items, past-due items, and tags
  naming no deliverable in the store's `PROJECTS.md` (none outside a store).
- No `Done` section: a finished item is deleted; the store's git history records it
  (a local `notes/` keeps no history).

## Projects

An owner's projects are computed, not listed by hand: every notebook folder of its
notebook store (a repository, a tool) and every reference note `<name>.md` tagged
`#project` at the store's root (a project with no folder: a client's, a research
project; written with `/note reference <name>`). `/debrief` finds them and shows
them.

`PROJECTS.md`, at the root of the store (`projects` commands default to the store
holding the current folder's notebook; a local `notes/` has none), holds only what no
data shows. One file per owner: owners stay separate.

```markdown
<!-- managed by /todo -->
# Projects

## Active
- alpha: Tools for participatory workshops.
  - client-a: Client A's workshop, the report exported as PDF. due 2027-01
  - client-b: Client B's follow-up. due 2027-02-15
- beta: Make beta's report fit one screen. due 2026-12-20

## Paused
- gamma: waiting for alpha's release.

## Done
- delta: Rulesets on every repository (2026-12-02).
```

- `- <name>`, the name of the project's home (its notebook folder or its reference
  note), then optionally `: <goal>`, for the sessions that read this file (under
  `Paused`: what it waits for, which `/debrief` shows). A project has a line only to
  carry what follows; the others need none. Under `Active` the line alone carries the
  project's place: it stays when its last deliverable is finished.
- **Deliverables**: an outcome for someone, by a date, with its own tasks: the
  project's milestones, set in a discussion with the user by memo's `/milestone
  <project>`; indented under its project (`- <tag>: <outcome>`, the tag in lowercase
  letters, digits and `-`, unique in the file), with an optional due date. A finished
  deliverable is deleted, with its tasks; the store's history keeps them.
- Optional `due YYYY-MM-DD` (or `YYYY-MM`) at the end of a project's or deliverable's
  line.
- State is the section: `Active` (shown even when quiet), `Paused` (hidden even when
  active; the line says what it waits for), `Done` (the line ends with the finishing
  date). No priority marks: `/debrief` shows `Active` in the file's order, a new line
  goes last, and only the user reorders.
- `todo.sh projects check` fails on format errors (sections, duplicate names or tags,
  deliverables away from their project or under `Done`) and lists, without failing:
  past-due active projects and deliverables, projects with neither a notebook nor
  a reference note in the store, and the store's open tasks whose tag names no
  deliverable of the file (deleted or renamed). Report those to the user; never create
  a notebook to clear them.

Operations:
- **Record** a deliverable or a deadline as soon as the user states one, in any
  session: add the project's line under `Active` if it has none (`- <name>`, no goal
  copied from its README), then the deliverable or the date (`- <name>: due …` for
  the project's own). Say what you recorded; a new deliverable has no task yet: offer
  `/milestone <project>` to scope it, when the project has a notebook folder (a
  `#project` note alone has no `TODO.md` for its tasks). Outside a notebook (`~/ops`), name the
  store's file: `@~/notes/<owner>/notebooks/PROJECTS.md`. A project needs its home
  first: a client's, a `#project` note the user writes with `/note reference`.
- **projects init**: `todo.sh projects init [file]`. Refuses an existing file.
- A project's line moves with its deliverables, the indented lines under it.
- **projects pause / resume / finish / reopen**: only on the user's word. Pause moves
  the line to `Paused`, with what it waits for; resume moves it back to `Active`, last
  unless the user places it; reopen does the same from `Done`, its finishing date
  dropped. Finish moves it to `Done`, its due date replaced by today's date
  in parentheses, its deliverables finished first (see below): `Done` holds none.
- **deliverable finish**: `todo.sh projects tasks <tag> [file]` lists its open tasks in
  every `TODO.md` of the store; ask the user about each (done, moved, dropped), then
  delete the deliverable. Its project's line stays.

Run `projects check` after every edit.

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
- **What's next:** answer in a few lines: first the answered and ticked items `check`
  lists, to act on (answers recorded elsewhere wait there); then the `Now` item, else
  the first `Next` item;
  the `You` items blocking it, then the other `You` items, questions first; the count of
  remaining `Next` and `Later` items; the past-due items `check` lists. In a store, also
  this project's deliverables with their due dates, from `PROJECTS.md`.
  Nothing open: say so.
- **Add:** when work leaves something open, add it to the right section before moving
  on. An unanswered question goes under `You` before the session ends.
- **Answer:** the user answers on the item's line (` → yes`, see Format), ticks it
  (`[x]`), or answers in the session. Act on it, then delete the item. Answered
  outside the project's session (`/triage`, `~/ops`; the file named with `@`): record
  it only, ` → <answer>` in the user's words at the end of the item's last line, as
  Format says, and act on nothing; the project's session acts on it.
- **Finish:** delete the item; if it was `Now`, move the first `Next` item up. Delete
  its detail file in `todo/` too, after moving any lasting content to the project's
  `README.md` or `ARCHITECTURE.md`. A linked note is left as it is.
- **Reorder:** move items when priorities change. Never reword the user's items.
- **Check / fix:** `todo.sh check [file]` prints each format error with its line number
  and lists ticked and answered items, to act on and delete. Fix by hand, keeping the wording, and
  rerun until it passes.

Run `check` after every edit of a `TODO.md`. Never commit a store: folio's `folio-sync` service
commits and syncs it.
