---
name: efficient-review
description: >-
  Review the current branch from the installed skill. On Claude, the plan
  selects opus at high effort with the full profile. On any other platform,
  the running agent follows the criteria and picks a strong model. Triggers:
  /efficient-review, "efficient review".
---

# Efficient review

Review the current branch with the criteria in [reference/criteria.md](reference/criteria.md). From this directory, run `python -m tools.efficient_review plan`. The plan names the runtime. This skill makes no network call.

## Claude

When the plan runtime is `claude`, the model is `opus` at `high` effort and the profile is `full` so repository instructions and full review criteria stay loaded. Run the printed command and send the review task on standard input. See [reference/criteria.md](reference/criteria.md).

## Other platforms

When the plan runtime is `other`, the model is deferred. The running agent applies [reference/criteria.md](reference/criteria.md) and picks a strong model.

Every spawn names model and effort as an allowed pair from [Subagent model and effort](~/.claude/docs/rule-guides/subagent-model-effort.md).

## Loop

Check each finding against the code. Fix every finding that holds. Before opening a pull request, run a full-ruleset review with a strong model. Re-verify each new head with a fresh review, then push it. Follow [the pull request review loop](../pr-lifecycle/reference/review-loop-before-merge.md) after opening. Stop at a clean head or at that loop's round cap, which counts the reviews before the open. See [the review criteria](reference/criteria.md).

## Reading guide

| File | What it does |
|---|---|
| [README.md](README.md) | How a session loads this copy, and the shape of a local job a repository may write. |
| [reference/criteria.md](reference/criteria.md) | The review criteria, the finding block, and the loop. |
| [tools/efficient_review.py](tools/efficient_review.py) | `plan` prints the runtime selection. |
