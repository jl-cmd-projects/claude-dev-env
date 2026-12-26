---
name: e-code-review
description: Review a diff at low, medium, high, xhigh or max effort, optionally with --fix.
disable-model-invocation: true
---

Review the named PR, branch or path. Otherwise include `git diff @{upstream}...HEAD` (fallback `main...HEAD` or `HEAD~1`) and `git diff HEAD`.

| Level | Scope | Findings cap |
|---|---|---|
| [low](reference/low.md) | Production hunks only | 4 |
| medium | One correctness pass with surrounding context | 15 |
| high (default or unknown) | Eight inline angles, six candidates each | 10 |
| xhigh | Ten inline angles, eight candidates each, then gap sweep | 15 |
| max | Ten independent finders, eight candidates each, verify then sweep | 15 |

At high and above, use the [review angles](reference/high.md).

At max, independently check each candidate. Keep CONFIRMED with trigger and failure, or PLAUSIBLE with missing evidence. Drop REFUTED with counterevidence. Use inline checks if agents are unavailable. Gap sweeps seek up to eight missed issues.

Report most severe first via ReportFindings with `{level, findings}`, even if empty. Medium uses path, line, severity and comment with scenario, then repeats findings in chat. Higher levels use `file`, `line`, `summary`, `short_summary` (60 characters max), `failure_scenario`, `category` and any `verdict`. Without the tool print `file:line - summary` and any outcome.

For `--fix` or later repairs, follow [fix reporting](reference/fix.md). Only the second call updates the host's per-finding status.

For native GitHub review, preserve the hold until successful completion covers the full head and attempt. Inspect raw commit IDs and findings with `python packages/claude-dev-env/scripts/codex_review_observer.py <owner/repository> <pull-request> <full-head>`. A resolved thread or reply alone proves nothing. Stop triggers at quota. Permissions and credit purchases need separate authorization.
