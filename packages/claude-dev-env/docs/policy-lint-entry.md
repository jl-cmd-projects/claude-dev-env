# Public Policy Lint Entry

External callers run policy lint checks on changed files through `cde lint` or the `policy_lint` Python package.

## CLI

```bash
cde lint --base origin/main
cde lint --base origin/main --paths src/module.py tests/test_module.py
cde lint --staged [--paths src/module.py ...]
cde lint --files src/module.py
cde lint --base origin/main --format json
```

- `--base REVISION`: merge base of `REVISION` and `HEAD` against the worktree (document and change-set rules).
- `--staged`: `HEAD` against the staged index with the same rule set.
- `--paths PATH ...`: pairs with `--base` or `--staged` to limit checks to those changed paths.
- `--files PATH ...`: grades whole worktree files with no base diff.
- `--format text|json|editor`: JSON carries `schema_version`, `diagnostics` (`rule_id`, `check_id`, `severity`, `message`, `location`), `checked_documents`, `executed_rules`, `failed_rules`, and `skipped_rules`.
- Exit codes: `0` clean/warnings, `1` errors, `2` usage/selection failure, `3` rule failure.

## Python

```python
from pathlib import Path
from policy_lint import ReportFormat, lint_changed_files, render_report

report = lint_changed_files(Path("/path/to/repo"), ["src/module.py"], base_revision="origin/main")
payload = render_report(report, ReportFormat.JSON)
```

Call forms: `(repo, base_revision=rev)`, `(repo, paths, base_revision=rev)`, `(repo, is_staged=True)`, `(repo, paths, is_staged=True)`, and `(repo, paths)`.
Also exported in `policy_lint.__all__`: `lint`, `LintRequest`, `LintReport`, `Diagnostic`, `Location`, `Severity`, `SelectionKind`, `SelectionRunFatal`, `ReportFormat`, `render_report`.

## Supported boundary

Rely only on the CLI flags, JSON schema, exit codes, and `policy_lint.__all__`. Batching, sibling-signature reuse, and base-tree lookups run inside the engine automatically; hook and sweep internals are private.
