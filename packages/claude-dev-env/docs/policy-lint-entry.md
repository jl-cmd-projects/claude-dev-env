# Public Policy Lint Entry

External callers run policy lint checks on changed files via `cde lint` or `policy_lint`.

## CLI

```bash
cde lint --base origin/main [--paths src/a.py ...] [--format text|json|editor]
cde lint --staged [--paths src/a.py ...] [--format text|json|editor]
cde lint --files src/a.py ...
```

- `--base REVISION` compares the merge base of `REVISION` and `HEAD` against the worktree; `--staged` compares `HEAD` against the staged index; `--paths` limits either mode to those changed paths; `--files` grades whole worktree files.
- JSON carries `schema_version`, `diagnostics` (`rule_id`, `check_id`, `severity`, `message`, `location`), `checked_documents`, `executed_rules`, `failed_rules`, and `skipped_rules`.
- Exit codes: `0` clean/warnings, `1` errors, `2` usage/selection failure, `3` rule failure.

## Python

```python
from pathlib import Path
from policy_lint import ReportFormat, lint_changed_files, render_report

report = lint_changed_files(Path("/path/to/repo"), ["src/a.py"], base_revision="origin/main")
payload = render_report(report, ReportFormat.JSON)
```

Call forms: `(repo, base_revision=rev)`, `(repo, paths, base_revision=rev)`, `(repo, is_staged=True)`, `(repo, paths, is_staged=True)`, `(repo, paths)`.
Rely only on the CLI flags, JSON schema, exit codes, and `policy_lint.__all__` (`lint`, `lint_changed_files`, `LintRequest`, `LintReport`, `Diagnostic`, `Location`, `Severity`, `SelectionKind`, `SelectionRunFatal`, `ReportFormat`, `render_report`). Hook and sweep internals are private.
