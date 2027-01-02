# Public Policy Lint Entry

External callers run all policy lint checks on a set of changed files through one supported surface: the `cde lint` command and the `policy_lint` Python package.

## Command-line entry

Run `cde lint` (or `python3 scripts/cde_lint.py` from an installed copy) inside a Git repository:

```bash
cde lint --base origin/main
cde lint --base origin/main --paths src/module.py tests/test_module.py
cde lint --staged
cde lint --staged --paths src/module.py
cde lint --files src/module.py
cde lint --base origin/main --format json
```

- `--base REVISION` compares the merge base of `REVISION` and `HEAD` against the worktree, running every document rule and change-set rule (`test-pairing`, `terminology-sweep`, `uncalled-new-file`, and `context-budget-policy-removal`).
- `--staged` compares `HEAD` against the staged index with the same full rule set.
- `--paths PATH [PATH ...]` pairs with `--base` or `--staged` to limit the diff and change-set checks to a specific set of changed paths.
- `--files PATH [PATH ...]` grades whole worktree files with no base diff.
- `--format text|json|editor` selects the output shape. JSON output carries `schema_version`, `diagnostics` (each with `rule_id`, `check_id`, `severity`, `message`, and `location`), `checked_documents`, `executed_rules`, `failed_rules`, and `skipped_rules`.
- Exit codes: `0` for clean or warnings only, `1` for error diagnostics, `2` for invalid arguments or selection failure, `3` when a rule fails.

## Python entry

Add the package `scripts` directory to `sys.path` and import from `policy_lint`:

```python
from pathlib import Path
from policy_lint import ReportFormat, lint_changed_files, render_report

report = lint_changed_files(
    Path("/path/to/repo"),
    ["src/module.py", "tests/test_module.py"],
    base_revision="origin/main",
)
payload = render_report(report, ReportFormat.JSON)
exit_code = report.exit_code
```

Call forms supported by `lint_changed_files`:

| Call | Selection |
| --- | --- |
| `lint_changed_files(repo, base_revision="origin/main")` | All files changed since merge base |
| `lint_changed_files(repo, paths, base_revision="origin/main")` | Changed subset of `paths` since merge base |
| `lint_changed_files(repo, is_staged=True)` | All staged changes |
| `lint_changed_files(repo, paths, is_staged=True)` | Staged subset of `paths` |
| `lint_changed_files(repo, paths)` | Explicit worktree files |

`policy_lint` also exports `lint`, `LintRequest`, `LintReport`, `Diagnostic`, `Location`, `Severity`, `SelectionKind`, `SelectionRunFatal`, `ReportFormat`, and `render_report`.

## Supported boundary

Callers rely on the CLI options, JSON schema, exit codes, and symbols exported in `policy_lint.__all__`. All batching, sibling-signature reuse, test-suite identifier reuse, and base-tree lookups run inside the engine automatically. Internal helper functions inside hook or sweep modules are private to this package.
