# Follow-up ledger

A local gate that finds a non-breaking smell records it in a per-checkout ledger and lets the work proceed. `cde followup` reads the ledger back, briefs the agent that fixes it, and empties it.

## Sub-features

- The ledger directory `.claude/followups/`, one JSON file per finding with `rule_id`, `check_id`, `file_path`, `message`, `severity`, and `origin_commit`. Each file name is a hash of the check id, path, and message. `hooks/followup_ledger.py` writes and reads it.
- The gates that write to it. `scripts/validate_instruction_pairs.py` records `instruction-filename` and `instruction-git-mode` and exits 0. `scripts/repository_policy.py` records its `package-inventory` finding through `scripts/repository_checks/followups.py`. `scripts/cde_lint.py` records `Severity.WARNING` diagnostics automatically on lint runs.
- `cde followup list`, `ingest REPORT`, `brief`, `count`, `clear`, and `dedupe`, run by `scripts/followup_cli.py`. Each takes `--repository-root PATH`.
- The `check_id` field of `cde lint --format json`, which `ingest` copies into each record.
- The `/fix-followups` command in `commands/fix-followups.md`, which reads `brief`, fixes each check group, opens a pull request, and runs `clear`.

## How to get to it (user POV)

Make a scratch Git repository with one commit. Record a smell through a gate, or pipe a lint report into `ingest`. Then read it back with `list`, `brief`, and `count`, and empty it with `clear`.

## Driving it with the package

Run these from the scratch repository root. `$cde` is the absolute path of `packages/claude-dev-env/bin/cde.mjs` in this checkout.

```powershell
node $cde followup list
node $cde followup count
node $cde lint --files src\app.py --format json > lint.json
node $cde followup ingest lint.json
node $cde followup list
node $cde followup brief
node $cde followup clear
python <checkout>\packages\claude-dev-env\scripts\validate_instruction_pairs.py --repository-root .
```

Expected results:

| Command | Output | Exit |
|---|---|---|
| `list` or `brief` on an empty ledger | `no follow-ups recorded` | 0 |
| `count` at or under 20 records | `<n> follow-ups recorded, threshold 20` | 0 |
| `count` over 20 records | `... over the threshold of 20. Work the backlog down ...` | 1 |
| `ingest` of a readable report | Nothing, and one ledger file per new finding | 0 |
| `ingest` of a missing or non-JSON file | `cannot read the lint report: <path>` | 2 |
| `ingest` with no path, or an unknown subcommand | The usage text | 2 |
| `list` | One line per record: check id, path, origin commit, message, tab-separated | 0 |
| `brief` | A header, one `- [<check id>] <path>: <message> (recorded at <commit>)` line per record, and a footer naming `clear` | 0 |
| `clear` | Nothing, and no `*.json` file is left in `.claude/followups/` | 0 |
| `dedupe` with a legacy `smells.jsonl` | `moved <n> legacy ledger lines into finding files, removed 0 duplicate finding files`, and `smells.jsonl` is gone | 0 |
| The instruction-pair gate on a `CLAUDE.md` with Git mode 100755 | `recorded for follow-up: Commit the instruction file with Git mode 100644: CLAUDE.md` | 0 |

Run the paired tests:

```powershell
python -m pytest packages/claude-dev-env/hooks/test_followup_ledger.py packages/claude-dev-env/hooks/test_followup_ledger_maintenance.py packages/claude-dev-env/scripts/test_followup_cli.py packages/claude-dev-env/scripts/test_validate_instruction_pairs.py packages/claude-dev-env/scripts/tests/test_followups.py -q
node --test packages/claude-dev-env/bin/cde.test.mjs
```

## Gotchas

- `--repository-root` defaults to the working directory. A command run from a subdirectory reads and writes a separate ledger under that subdirectory.
- `ingest` records every diagnostic as a `smell`, including the ones `cde lint` marks `error`. Settle the blocking findings before you ingest a report.
- `cde lint` exits 1 only for `Severity.ERROR` (`3` for `failed_rules`, `0` for clean or warnings-only). Read the report file before `ingest`.
- Write the lint report from `pwsh` 7, whose `>` writes UTF-8 with no byte-order mark. `ingest` reads UTF-8 only, so a UTF-16 file from the Windows PowerShell 5.1 `>` or a UTF-8 file with a byte-order mark stops with `cannot read the lint report` and exit 2.
- A diagnostic with no `check_id` records its `rule_id` in that field. A diagnostic with no `rule_id` or no `message` is skipped.
- A record is written once per `check_id`, path, and message. A second `ingest` of the same report adds no file.
- `origin_commit` follows `gitdir:`/`commondir` for linked worktrees and reads `packed-refs` after `git pack-refs`.
- The `brief` footer names `python <absolute path>/followup_cli.py clear`, the script inside the package that ran it.
- The first record writes `.claude/followups/.gitignore` holding `*` when the directory has none, so `git status` lists nothing from the ledger directory. A committed `.gitignore`, such as this repository's `!*.json`, stays as it is. `clear` removes every `*.json` file and a legacy `smells.jsonl`, and keeps the `.gitignore`.
- `list` and `brief` sort findings by check id, path, and message.
