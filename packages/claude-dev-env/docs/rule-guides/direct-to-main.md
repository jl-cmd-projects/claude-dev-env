# Direct to main

Full text behind [`rules/direct-to-main.md`](../../rules/direct-to-main.md), which loads with the pr-lifecycle skill as the short form. The package `AGENTS.md` carries the five points in every session, so an agent that plans work or briefs a worker has them before any pull request exists.

## The five points

| Point | What it asks |
|---|---|
| Size | 400 changed lines or fewer, tests included. This is a target. [The size bar](../../.agents/skills/pr-lifecycle/reference/split-a-pull-request.md#size-bar), installed under `~/.agents/skills/`, says how to count. A larger slice states its reason in the body. |
| Base | `main`. |
| One item | One functional item: a behavior a user or caller can see, or one preparatory step that the next slice calls. |
| Proof | An end-to-end run, before and after the change. |
| Tests | No unit test for behavior the end-to-end proof already checks. |

A plan names all five for each slice. A worker brief states all five, because a worker on another host may load no rules.

## Slices

Cut the work into slices that each pass [the slice test](../../.agents/skills/pr-lifecycle/reference/split-a-pull-request.md). Each slice works on `main` alone, so the slices go up together:

1. Branch every slice from `main`: run `git fetch origin main`, then `git switch -c <slice-branch> origin/main` for each one.
2. Open each slice as a pull request based on `main` as soon as it is ready. Do not hold a ready slice until another pull request merges, and do not promise it for later.
3. Drive every open slice through its checks and review at the same time.

A slice waits only when it calls code that another open pull request adds. Cut again first: put that code in the slice itself, or fold the two slices into one when the result stays near the size bar. When the wait stays, the plan and any message about it name the function or file the slice needs, and the slice opens the moment that pull request merges, in the same session.

## Shared helpers

A helper that more than one slice uses lands first, as its own slice. Later slices import it from `main` and never copy it. No slice removes a shared helper.

## Every slice shows it works

A reviewer merges a slice after seeing it do what its pull request says. Give each slice an end-to-end proof, and put it in the pull request body. The proof starts at the entry point a user or caller uses, such as the command, the request, the hook, or the page, and shows the result they get. Show it twice with the same input: without the change and with it. It takes one of these forms:

- an end-to-end test that fails without the change and passes with it,
- the command and the output it prints before and after, or
- a screenshot of the screen before and after.

A passing unit test alone is no end-to-end proof. Neither is a command with no result from before the change.

Add a unit test only for a boundary the proof cannot reach, and [name that boundary](testing.md#justify-each-isolated-test). A test per function, or a second test of an outcome the proof already checks, is bloat, so leave it out.

A slice can add code that nothing calls yet when the next slice calls it. That slice still shows the code working, for example with a run that calls it. Name the next slice in the pull request body, so a reviewer knows where the caller comes from.

## Stacked pull requests are the last resort

Stack a pull request on the branch of another open pull request only when every direct-to-main path is proven unworkable. Direct-to-main paths include these:

- Cut both slices from `main` so neither needs the other, and open them together.
- Merge the lower slice first, then start the next slice from `main`, when the next slice calls code only the lower slice adds.
- Put an independent slice first, so it does not wait on the other slice.
- Move the shared part into its own slice and merge it first.

The stacked pull request body names each path tried and why it failed. The stack tools, such as `.github/workflows/restack-after-merge.yml`, stay in the repository for this case.

## Why slices go to main

A pull request based on `main` runs its checks against the code it merges into. A stacked pull request runs its checks against the branch below it. A merge or a force-push lower in the stack changes what the upper pull request holds, and each upper level must restack and run its checks again.

## Sibling rules

| Rule | Role |
|---|---|
| [`verified-work.md`](verified-work.md) | Each piece a verifier passes is one commit and one pull request onto `main` |
| [`pr-lifecycle`](../../.agents/skills/pr-lifecycle/SKILL.md) | The slice test, the size bar, and the pull request steps |
| [`build-needs-a-user.md`](../../rules/build-needs-a-user.md) | A new tool names its caller |
