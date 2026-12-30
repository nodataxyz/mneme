---
name: todo
description: Track the current project's tasks in its TODO.md, kept in the folder's folio notebook, outside the repo, grouped into goals only when the user wants - init, convert, goals (group a TODO's tasks into goals, proposed by Claude, corrected by the user, only on the user's word), what's next, add, answer, finish, reorder, resume (a note for an interrupted task, at a session's wrap-up), check and fix, calendar (a local .ics file of the due dates) - and the machine's focus list, the user's order of projects across owners (focus). Use whenever work leaves something open (a task, a bug, a question or an action for the user), when the user answers or ticks an item, before a session ends or wraps up with a task unfinished, when the user asks "what's next", when they want a project's work grouped into goals, when they state a deadline, or when they say which projects they focus on, in which order, or drop one from their focus. Acts only on files managed by /todo. Argument, if any, is an optional `@path/TODO.md` then what to do (e.g. "init", "goals", "add ...", "check", "focus ...").
argument-hint: "[@path/TODO.md] [init|convert|goals|check|fix|add ...|resume ...|focus ...|calendar]"
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/todo.sh *), Bash(folio --dir), Read(~/*/*/notebooks/**), Edit(~/*/*/notebooks/**), Write(~/*/*/notebooks/**), Read(~/**/notes/**), Edit(~/**/notes/**), Write(~/**/notes/**), Read(~/.config/mneme/**), Edit(~/.config/mneme/**), Write(~/.config/mneme/**)
---

# TODO

Request: $ARGUMENTS

## Target file

- First argument ending in `.md` (leading `@` optional): that file. Edit a file outside
  the current notebook only when the user names it this way, or to move a misplaced
  item (Operations, Move).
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

`${CLAUDE_SKILL_DIR}/scripts/todo.sh init [--local|file] | check [file] | focus check [file] | ics [file]`.
Exit 0 ok, 1 format errors, 2 missing / not read / not managed / already exists / no
store, 3 not set up (`ics` without `DEBRIEF_OWNERS`). On exit 2, relay its message and
stop: it names the command to run (`/todo init`, `/todo focus` or `/todo convert`). On
exit 3, say that `DEBRIEF_OWNERS` (debrief's setting) is not set and stop. Never create
a file unasked.

## Format

A `TODO.md` is a list of tasks:

```markdown
<!-- managed by /todo -->
# TODO

- [ ] Run the tests on staging.
- [ ] ? Which model for the cards? It sets their cost. Recommended: the small one, as good.
- [ ] `lib export` by citation neighbourhood.
      Detail goes indented under its item, a few lines at most.
- [ ] ! @laptop Create a storage sub-account restricted to `harvest/`: the backup needs it. due 2027-01-15
- [ ] Once the backup has run for a week, delete the old one.
```

Most projects stay so. Only when the user asks, its tasks are grouped into **goals**:
a functionality for the project's user, made of tasks, several open at once in no
order between them. Goals come below the tasks of no goal:

```markdown
- [ ] Run the tests on staging.

## A dixie session can query the library through the desk · [[desk]] due 2027-01-15
- [ ] The desk for dixie and `<hostname>`.
```

- The tasks that serve no goal come first, right under `# TODO`: in a project with no
  goal, all of them.
- One heading per goal: `## <goal>`, naming what the user gets, then optionally
  ` · [[<note>]]` (its note: the user story, decisions, design) and ` due
  YYYY-MM-DD`. Goals in any order, after the tasks of no goal.
- Tasks in order, under their goal if any: the first is next. A task starts with a short
  **title**, an instruction or a question of about 80 characters at most, alone on its
  line with its mark and due date (an answer goes on the item's last line): the screens print it as it is. Its detail
  goes on the lines under it, the first saying why it matters; longer detail in a detail file under `todo/` next
  to `TODO.md`, linked from the task by its relative path (`todo/<slug>.md`).
- A task interrupted at a session's wrap-up carries its **next step**, a detail
  line `Next: <step>` (one per task), and links its **resume note**, its detail
  file holding the rest, so a new session can start from them:

  ```markdown
  - [ ] Finish the parser: todo/parser.md
    Next: write the grammar tests.
  ```

  ```markdown
  ## Done so far
  - What is finished, briefly.

  ## Branch or PR
  - `<branch>`, #<number>, or none.

  ## Read first
  - The files or notes to read before starting.
  ```

  The session that resumes the task starts there.
- When adding a task, the user may name an existing note it relates to: link it from
  the task. Adding a task never creates a note.
- What waits on the user starts with `?` (a question, with the recommended answer
  when there is one) or `!` (an action only they can do: sudo, admin rights, their
  machine), with the other tasks (under its goal, if it has one).
  - **Now:** `?` and `!` mark only what the user can answer or do now. An item waiting
    on a condition is a plain task starting "Once …" or "After …", so that no screen
    says Claude can do it (`- [ ] Once #12 is merged, ask
    which region to use.`); the session that meets the condition adds the mark.
  - **`@laptop`:** an action that cannot be done from the phone carries `@laptop` right
    after its `!` (`- [ ] ! @laptop Rotate the password.`), set by the session that
    writes the action. Questions never carry it.
  - **Why:** a `?` or `!` says in one clause why it matters, and a question's
    recommendation says why.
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
- `check` lists, without failing: ticked and answered items, past-due tasks and goals,
  titles over 80 characters, an action starting "Once …" or "After …" (**Now**), an answer left on a title with detail under it (not read
  there: move it to the item's last line).
- No `Done` section: a finished task is deleted; the store's git history records it
  (a local `notes/` keeps no history). A goal with no task left is finished: ask the
  user, then delete its heading.

## Projects and the focus list

An owner's projects are its notebooks, never listed by hand: every notebook folder of
its notebook store (a repository, a tool) and the local notebook of its clones
(`<clone>/notes`, a private repository keeping its notebook itself; a store's notebook
of the same name wins). A project's tasks, goals and deadlines are in its
notebook's `TODO.md`.

The **focus list** is the machine's, across owners: the projects the user focuses on,
in their order, in `~/.config/mneme/focus` (local, never synced). `/debrief` shows
them with their goals, and `/delegate`'s list their tasks.

```
# My order
nodataxyz/finn
acme/website
```

- One `<owner>/<name>` per line, a project; `#` comments and blank lines allowed. No
  dates and no states: a paused or finished project is left out of it, which drops
  nothing.
- `todo.sh focus check` fails on format errors (a line not `<owner>/<name>`, a
  project twice). `/debrief` names the lines naming no project: report those;
  never create a notebook to clear them.

## Operations

- **Init:** `todo.sh init [--local|file]`. Refuses an existing file. It holds the
  marker and the title, no task and no goal.
- **Goals** (only when the user asks; never suggested): group the project's tasks into
  goals, in one proposal, no questionnaire:
  1. Read the managed `TODO.md` (an unmanaged one: `convert` first) and, briefly, the
     project's notes and `README.md`.
  2. Propose the goals, a few at most: each named by what its user gets, with the
     tasks it gathers (their wording kept), and the rest above them, serving no goal.
     Show the full resulting file.
  3. The user corrects it (rename, merge, split, move a task); show it again until
     they approve it. Then write it and run `check` until it passes.
- **Convert** an existing unmanaged `TODO.md` into the managed target in the notebook:
  its open tasks in a plain list, wording kept, in its order, its done
  items dropped, no goal unless the user asks; content that is not a task (prose, unclear
  status): ask the user where it goes, or move it to a detail file in `todo/`. A
  source file in a repo is left for the user to remove.
- **What's next** (only when asked, never at session start): first the answered and
  ticked items `check` lists, to act on (answers recorded elsewhere wait there), and
  the "Once …" tasks whose condition is met, given their mark; then the first tasks
  of no goal (what waits on the user first) and how many more; then,
  if there are goals, one line per goal (its open tasks, what waits on the user, its
  due date) with its next task under it, and ask which to take: the tasks of no goal
  or a goal. Once the user picks a goal, read its note and its next task's detail,
  nothing more. Nothing open: say so.
- **Add:** when work leaves something open, add it under its goal (a new goal only
  with the user), else with the tasks of no goal (at the top, above the first goal),
  before moving on. An unanswered question is
  written before the session ends.
- **Answer:** the user answers on the item's line (` → yes`, see Format), ticks it
  (`[x]`), or answers in the session. Act on it, then delete the item. Answered
  outside the project's session (`/triage`, `~/ops`; the file named with `@`): record
  it only, ` → <answer>` in the user's words at the end of the item's last line, as
  Format says, and act on nothing; the project's session acts on it.
- **Finish:** delete the task, and its detail file in `todo/`, after moving any lasting
  content to the project's `README.md` or `ARCHITECTURE.md`, or to a note (`/note`)
  when it is private or still being worked out. A linked note is left as
  it is. A goal left with no task: ask the user whether it is done, then delete its
  heading.
- **Resume** (when a session wraps up with a task unfinished): move the task first
  among its goal's tasks (or the tasks of no goal), give it its `Next:` line (Format),
  replacing an earlier one, concrete enough to start from without the session, and
  write its resume note in its detail file, below any detail kept, replacing an
  earlier note; with none, create `todo/<slug>.md` and link it from the task's line.
  Starting on the task, delete its `Next:` line once taken.
- **Reorder:** move tasks within or between goals when priorities change. Never
  reword the user's items, but to shorten them.
- **Shorten** long titles, in the session's own project only (what `check` lists; a whole
  list once, when it was written before titles were short): write a title that says what
  to do or decide, and keep the rest under the item, no fact dropped. In the same pass,
  apply Format's **Now**, **`@laptop`** and **Why** to each item.
- **Move** a misplaced item: during `check`, or when goals are created, an item about
  another project of the same owner is written into that project's `TODO.md` (its detail
  file moved with it), then deleted here, and said. Never between owners.
- **Deadline:** as soon as the user states one, put it on its task's line (or on its
  goal's heading, when it is a goal's), in any session; say what you recorded.
- **Focus** (only on the user's word): show the focus list, or write it as they say:
  add a project (last unless they place it), remove one, reorder. Create the file and
  its folder when they first set it. Run `focus check` after every edit.
- **Calendar:** `todo.sh ics [file]` writes the due dates as a local iCalendar file,
  `~/.local/share/mneme/due.ics` by default (what it holds: its script,
  `lib/due_calendar.py`). The edit hook rewrites it after every edit; run it by hand
  only when asked. Never publish or send it.
- **Check / fix:** `todo.sh check [file]` prints each format error with its line number
  and lists ticked and answered items, to act on and delete. Fix by hand, keeping the
  wording, and rerun until it passes. Then take the whole mark, `!` or
  `! @laptop`, off the actions it lists as waiting on a condition not met yet (the title
  then starts with "Once …" or "After …"), shorten the titles it lists (Shorten) and move
  the misplaced items (Move).

Run `check` after every edit of a `TODO.md`. Never commit a store: folio's `folio-sync` service
commits and syncs it.
