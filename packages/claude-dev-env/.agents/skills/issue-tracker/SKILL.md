---
name: issue-tracker
description: File, update or close GitHub epics and native sub-issues.
argument-hint: "[issue action - file | update | close | refresh-epic | full handoff]"
---

Search open and closed issues first. Update open matches. When a closed match came back, reopen it, or file a new issue that links it. Use the [epic model](reference/epic-and-sub-issue-model.md), [body format](reference/body-sections.md) and optional [handoff schema](reference/handoff-schema.md). Include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` in handoff issue bodies written for an executing agent. Attach children with REST `.id` via typed `-F sub_issue_id=<n>` per the [operation matrix](reference/operation-matrix.md).

Replace only the relevant status or children marker contents in the latest body. Keep comments for cross-links. Before posting UTF-8 content require exit 0 from `<managed-root>/scripts/durable_post_lint.py` with `issue-create`, `issue-edit` or `issue-comment` and `--repository <owner>/<name>`.

Keep defects on their issue until fixed. Check each number manually. Include a separate `Closes #N` per finished child in the PR merging into the default branch. Intermediate PRs use plain references. Return affected issue URLs.
