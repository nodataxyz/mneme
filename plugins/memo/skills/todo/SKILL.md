---
name: todo
description: Track the current project's goals and tasks in its TODO.md, kept in the folder's folio notebook, outside the repo - init, convert, goals (group a TODO's tasks into goals, proposed by Claude, corrected by the user), what's next, add, answer, finish, reorder, check and fix - and what no data shows about an owner's projects (their order, deadlines, pauses, Done) in its notebook store's PROJECTS.md (record, projects init, pause, resume, finish, reopen, check). Use whenever work leaves something open (a task, a bug, a question or an action for the user), when the user answers or ticks an item, before a session ends, when the user asks "what's next", when they want a project's work grouped into goals, or when they state a deadline, or pause or finish a project. Acts only on files managed by /todo. Argument, if any, is an optional `@path/TODO.md` (or `@path/PROJECTS.md`) then what to do (e.g. "init", "goals", "add ...", "check", "projects check").
argument-hint: "[@path/TODO.md] [init|convert|goals|check|fix|add ...|projects ...]"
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

`${CLAUDE_SKILL_DIR}/scripts/todo.sh init [--local|file] | check [file] | projects init|check [file]`.
Exit 0 ok, 1 format errors, 2 missing / not managed / already exists / no store. On
exit 2, relay its message and stop: it names the command to run (`/todo init`,
`/todo projects init` or `/todo convert`). Never create a file unasked.

## Format

A project's work is grouped into **goals**: a functionality for the project's user,
made of tasks. Several are open at once, in no order between them.

```markdown
<!-- managed by /todo -->
# TODO

## A dixie session can query the library through the desk · [[desk]] due 2027-01-15
- [ ] The desk for dixie and framework13.
- [ ] ? Which model for the cards? Recommended: the small one.
- [ ] `lib export` by citation neighbourhood.
      Detail goes indented under its item, a few lines at most.

## The harvester feeds the library
- [ ] ! A Storage Box sub-account restricted to `harvest/`.
- [ ] Build the harvester, academic first.

## Upkeep
- [ ] Run the tests on staging.
```

- One heading per goal: `## <goal>`, naming what the user gets, then optionally
  ` · [[<note>]]` (its note: the user story, decisions, design) and ` due
  YYYY-MM-DD`. Goals in any order; `## Upkeep` last, for the tasks that serve no goal.
- Tasks under their goal, in order: the first is next. One line each, as an
  instruction or a question. Longer detail goes in a detail file under `todo/` next
  to `TODO.md`, linked from the task by its relative path (`todo/<slug>.md`).
- When adding a task, the user may name an existing note it relates to: link it from
  the task. Never create a note for a task.
- What waits on the user starts with `?` (a question, with the recommended answer
  when there is one) or `!` (an action only they can do: sudo, admin rights, their
  machine), under its goal.
- An answer: the user writes ` → <answer>` at the end of a question or action, on its
  last line, right after its final period, question or exclamation mark, or its due
  date (`- [ ] ? Keep it? Recommended: yes. → yes`). So a question's or action's last
  line ends with one of them (`check` fails otherwise): write it so, and add a period
  to a line without one before recording an answer. The item is answered: it waits
  for Claude, not the user, and `/debrief` no longer shows it. An arrow inside the
  text (`Settings → Users`, `foo() → bar`) is no answer.
- A deadline: `due YYYY-MM-DD` at the end of a goal's heading or of a task's line
  (before the user's answer, if any), before an optional final period; elsewhere on
  the line it is plain text. A day not known yet: `due YYYY-MM`, counted from the
  month's first day.
- `check` lists, without failing: ticked and answered items, past-due tasks and goals.
- No `Done` section: a finished task is deleted; the store's git history records it
  (a local `notes/` keeps no history). A goal with no task left is finished: ask the
  user, then delete its heading.
- The former format (sections `You`, `Now`, `Next`, `Later`) is still read: `check`
  says so and does not fail. Convert it with `goals`.

## Projects

An owner's projects are computed, not listed by hand: every notebook folder of its
notebook store (a repository, a tool) and every reference note `<name>.md` tagged
`#project` at the store's root (a project with no folder: a client's, a research
project; written with `/note reference <name>`). `/debrief` finds them and shows
them. A project's goals are in its notebook's `TODO.md`; a `#project` note alone has
none.

`PROJECTS.md`, at the root of the store (`projects` commands default to the store
holding the current folder's notebook; a local `notes/` has none), holds only what no
data shows. One file per owner: owners stay separate.

```markdown
<!-- managed by /todo -->
# Projects

## Active
- alpha: Tools for participatory workshops.
- beta: Make beta's report fit one screen. due 2026-12-20

## Paused
- gamma: waiting for alpha's release.

## Done
- delta: Rulesets on every repository (2026-12-02).
```

- `- <name>`, the name of the project's home (its notebook folder or its reference
  note), then optionally `: <purpose>`, for the sessions that read this file (under
  `Paused`: what it waits for, which `/debrief` shows). A project has a line only to
  carry what follows; the others need none.
- Optional `due YYYY-MM-DD` (or `YYYY-MM`) at the end of a project's line.
- State is the section: `Active` (shown even when quiet), `Paused` (hidden even when
  active; the line says what it waits for), `Done` (the line ends with the finishing
  date). No priority marks: `/debrief` shows `Active` in the file's order, a new line
  goes last, and only the user reorders.
- `todo.sh projects check` fails on format errors (sections, duplicate names,
  indented lines) and lists, without failing: past-due active projects, and projects
  with neither a notebook nor a reference note in the store. Report those to the
  user; never create a notebook to clear them.

Operations:
- **Record** a project's deadline as soon as the user states one, in any session: add
  the project's line under `Active` if it has none (`- <name>`, no purpose copied from
  its README), then the date (`- <name>: due …`). A goal's deadline goes on its
  heading in `TODO.md`. Say what you recorded. Outside a notebook (`~/ops`), name the
  store's file: `@~/notes/<owner>/notebooks/PROJECTS.md`. A project needs its home
  first: a client's, a `#project` note the user writes with `/note reference`.
- **projects init**: `todo.sh projects init [file]`. Refuses an existing file.
- **projects pause / resume / finish / reopen**: only on the user's word. Pause moves
  the line to `Paused`, with what it waits for; resume moves it back to `Active`, last
  unless the user places it; reopen does the same from `Done`, its finishing date
  dropped. Finish moves it to `Done`, its due date replaced by today's date in
  parentheses.

Run `projects check` after every edit.

## Operations

- **Init:** `todo.sh init [--local|file]`. Refuses an existing file. The template
  holds `## Upkeep` only: goals come from `goals`.
- **Goals:** group the project's tasks into goals, in one proposal, no questionnaire:
  1. Read `TODO.md` (any format) and, briefly, the project's notes and `README.md`.
  2. Propose the goals, a few at most: each named by what its user gets, with the
     tasks it gathers (their wording kept), and the rest under `Upkeep`. Show the full
     resulting file.
  3. The user corrects it (rename, merge, split, move a task); show it again until
     they approve it. Then write it and run `check` until it passes.
  The same for a file in the former format: its `You` items go under their goal.
- **Convert** an existing unmanaged `TODO.md` (the target, or one the user names,
  e.g. in a repo) into the managed target in the notebook: read it, then do as
  `goals` does, its done items dropped; content that is not a task (prose, unclear
  status): ask the user where it goes, or move it to a detail file in `todo/`. A
  source file in a repo is left for the user to remove.
- **What's next** (only when asked, never at session start): first the answered and
  ticked items `check` lists, to act on (answers recorded elsewhere wait there); then
  one line per goal (its open tasks, what waits on the user, its due date) with its
  next task under it, `Upkeep` last as a count; then ask which goal. Once the user
  picks one, read that goal's note and its next task's detail, nothing more.
  Nothing open: say so. A file in the former format: offer `goals` first.
- **Add:** when work leaves something open, add it under its goal (a new goal only
  with the user), else under `Upkeep`, before moving on. An unanswered question is
  written before the session ends.
- **Answer:** the user answers on the item's line (` → yes`, see Format), ticks it
  (`[x]`), or answers in the session. Act on it, then delete the item. Answered
  outside the project's session (`/triage`, `~/ops`; the file named with `@`): record
  it only, ` → <answer>` in the user's words at the end of the item's last line, as
  Format says, and act on nothing; the project's session acts on it.
- **Finish:** delete the task, and its detail file in `todo/`, after moving any lasting
  content to the project's `README.md` or `ARCHITECTURE.md`. A linked note is left as
  it is. A goal left with no task: ask the user whether it is done, then delete its
  heading.
- **Reorder:** move tasks within or between goals when priorities change. Never
  reword the user's items.
- **Check / fix:** `todo.sh check [file]` prints each format error with its line number
  and lists ticked and answered items, to act on and delete. Fix by hand, keeping the
  wording, and rerun until it passes.

Run `check` after every edit of a `TODO.md`. Never commit a store: folio's `folio-sync` service
commits and syncs it.
