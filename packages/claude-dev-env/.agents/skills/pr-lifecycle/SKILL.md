---
name: pr-lifecycle
description: Use to open, split, review, publish, or merge a pull request. A commit or a push needs no load.
---

# Pull request lifecycle

The target repository's own rules win over every line here: its checks, its draft or ready state, its review command, and who merges.

## Git workflow

**A release bot's pull request body is machine input. Leave it alone.** Release automation reads back the title and body of its own merged pull request. A rewrite, or a trimmed header or footer, makes it cut no tag and skip the publish. Spot one by a head branch that starts `release-please--branches--`, or by a body that opens with the bot's marker line.

**Never commit an image or a working document.** That covers `docs/plans/*.md`, `*.plan.md`, `SESSION_STATE.md`, and every picture a pull request shows as evidence. Upload the picture with `python3 ~/.claude/scripts/gh_artifact_upload.py <file> <owner/repo>` and embed the URL it prints.

### Workflow decision tree

**When features are independent:** Branch each from `main` and open every pull request as soon as it is ready, together. Never hold a ready pull request until another one merges. **When Feature B calls code only Feature A adds:** Cut again so B stands alone on `main` where you can. Otherwise land Feature A on `main` first, then branch Feature B from the updated `main`, and name the function or file B needs whenever you say B waits. Read `~/.claude/rules/direct-to-main.md`. Stack PRs only as the last resort that `~/.claude/docs/rule-guides/direct-to-main.md` names. To decide where to cut, or to split an open PR, read [the slice test](reference/split-a-pull-request.md). Every PR, stacked or not, checks [the size bar](reference/split-a-pull-request.md#size-bar).

### Before you open one

- Run the tests for what you changed, and name the commands and their results in the body.
- Read `git status` before the last commit. Stage every file you changed, and leave out an untracked file the user did not ask for.
- List the open pull requests that touch your files, so you do not repeat a peer's work.
- **Compare the test count before you push.** Run `python -m pytest --collect-only -q` once for each pytest command CI runs, on your head and on the base. Run the base in a worktree: `git worktree add <scratch folder> $(git merge-base HEAD origin/<default branch>)`. For a stack level, the base is the level below it. When the head collects fewer tests, restore them, or name each removed test in the pull request body with the reason it went.
- Write the body to a file and follow [publish a pull request](reference/publish-a-pull-request.md). It covers `pull_request.py`, the linter, and the author.

### Each stack level stands on its own

A symbol belongs at the level that first **uses** it. Import the modules a level changes, and lint that level against its own base, before you push it. After a rewrite moves content between levels, refresh each description it changed.

## CI Owns the Gate

Run the checks the repository's instructions name before a push. Where they name none, run the tests for what you changed and let CI run the full gate. After the push, read the required checks with `gh api repos/<owner>/<repo>/rules/branches/<trunk>` and confirm each one reports on the head. A red required check blocks the branch, and one that never ran is a finding.

A policy lint run with `--staged` or `--base <revision>` reports only what the change introduced. `--files` and `--repository` also report old breaches, so a red run there can name a line you never touched. CI uses the merge base.

A repository that runs no CI uses [the local gate](reference/local-gate-without-ci.md).

## Review and merge

1. Read every review comment before the first fix. Reply on each thread, read the reply back, then resolve it. [What closes a finding](reference/review-closure.md) lists the cases, and `python packages/claude-dev-env/scripts/review_closure.py <owner>/<name> <number>` prints the verdict.
2. Follow [the review loop](reference/review-loop-before-merge.md). A merge gate reads the receipt it writes.
3. The agent that drives a pull request merges it, unless the owner asked to hold or read it, or the repository needs an approval the agent cannot give. `python packages/claude-dev-env/scripts/agent_merge_check.py <owner>/<name> <number>` prints `MERGE`, or `HOLD` with the reason to repair. When the base branch fails the same test, fix that in its own pull request first.

## gh CLI conventions

Pass Markdown to `gh` with `--body-file`. `~/.claude/scripts/durable_post_lint.py` checks an issue or comment body the same way `pull_request.py` checks a pull request body.
