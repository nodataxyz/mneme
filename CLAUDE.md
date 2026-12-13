# mneme — project rules

Claude Code marketplace for dixie's information system. Design in
`ARCHITECTURE.md`; keep it in sync with the code.

## Public repo

- Never name a client, organization other than `dixie6502` and `nodataxyz`, host, email or
  person. Use placeholders (`<owner>`, `<hostname>`). Only exception: the
  `LICENSE` copyright line for `alxn0`, required for the code copied from kit.
- `pre-commit` (gitleaks included) passes before every commit.

## Git

Commit and push to `staging` once all checks pass; never to `main`. `main` is what the
agents load (the marketplace): it moves only through a pull request from `staging`,
approved by the `approvers` team (the user) and merged (organisation rulesets,
`nodataxyz/infra` `github/nodataxyz/`).

## Layout

- `.claude-plugin/marketplace.json`: lists the plugins under `plugins/`.
- `plugins/<plugin>/`: one plugin per folder, with its own
  `.claude-plugin/plugin.json`. Scripts referenced via `${CLAUDE_PLUGIN_ROOT}`.
- Data never lives in the repo: `~/memex/` (log, knowledge, retro's reports).
