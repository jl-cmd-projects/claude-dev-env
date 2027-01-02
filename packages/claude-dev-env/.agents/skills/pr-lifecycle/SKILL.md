---
name: pr-lifecycle
description: Use to open, split, review, publish, or merge a pull request. A commit or a push needs no load.
---

# Pull request lifecycle

The target repository's own rules win over every line here: its checks, its draft or ready state, its review command, and who merges.

## Before you open one

- Slices: follow `~/.claude/rules/direct-to-main.md`. To decide where to cut, or to split an open pull request, read [the slice test](reference/split-a-pull-request.md). Every pull request checks [the size bar](reference/split-a-pull-request.md#size-bar).
- Run the tests for what you changed, and name the commands and their results in the body.
- **Never commit a working document**, such as `docs/plans/*.md`, `*.plan.md`, or `SESSION_STATE.md`.
- **Compare the test count before you push.** Run `python -m pytest --collect-only -q` once for each pytest command CI runs, on your head and on the base. Run the base in a worktree: `git worktree add <scratch folder> $(git merge-base HEAD origin/<target branch>)`, where the target branch is the one the pull request merges into. When the head collects fewer tests, restore them, or name each removed test in the pull request body with the reason it went.

## Publish

**A release bot's pull request title and body are machine input. Never edit either.** Release automation reads them back after the merge, and a rewrite makes it cut no tag and skip the publish. Spot one by a head branch that starts `release-please--branches--`, or by a body that opens with the bot's marker line.

1. For a pull request description only, never a comment, a review file, or a release bot's description: `pull_request.py template --body-file <path>` appends each required heading the file lacks. Fill the body in the order [body sections](reference/body-sections.md) gives. Load a repository's own description skill and run the checker it supplies. Check each behavior claim against the final diff and the proof, and refresh the claims after a rebase or a correction.
2. Before any GitHub post, read `~/.agents/skills/privacy-hygiene/SKILL.md` and follow it.
3. Run `~/.agents/skills/pr-lifecycle/scripts/pull_request.py` with one of `create`, `edit`, `comment`, or `review` and a body file. It runs `durable_post_lint.py` first and calls `gh` only on a clean result. Set `GITHUB_DEFAULT_ACCOUNT` to publish as that account; the script passes it to the child `gh` process only.
4. Read the pull request or comment back before you report success.

## CI Owns the Gate

Run the checks the repository's instructions name before a push. Where they name none, run the tests for what you changed and let CI run the full gate. After the push, read the required checks with `gh api repos/<owner>/<repo>/rules/branches/<trunk>` and confirm each one reports on the head. A red required check blocks the branch, and one that never ran is a finding.

A policy lint run with `--staged` or `--base <revision>` reports only what the change introduced. `--files` and `--repository` also report old breaches, so a red run there can name a line you never touched. CI uses the merge base.

A repository that runs no CI uses [the local gate](reference/local-gate-without-ci.md).

## Review and merge

1. Read every review comment before the first fix. Reply on each thread, read the reply back, then resolve it. `python packages/claude-dev-env/scripts/review_closure.py <owner>/<name> <number>` prints what is still open.
2. Follow [the review loop](reference/review-loop-before-merge.md). A merge gate reads the receipt it writes.
3. The agent that drives a pull request merges it, unless the owner asked to hold or read it, or the repository needs an approval the agent cannot give. `python packages/claude-dev-env/scripts/agent_merge_check.py <owner>/<name> <number>` prints `MERGE`, or `HOLD` with the reason to repair. When the base branch fails the same check, inspect exact failing check names and error lines across both check runs and commit statuses and search open and queued pull requests touching the failing file first; promote an existing verified fix (especially a `MERGEABLE` entry queued behind failing earlier entries) to the front of the queue, or open its own repair pull request first.

## gh CLI conventions

Pass Markdown to `gh` with `--body-file`. `~/.claude/scripts/durable_post_lint.py` checks an issue or comment body the same way `pull_request.py` checks a pull request body.
