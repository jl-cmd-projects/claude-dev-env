# Direct to main

Full text behind [`rules/direct-to-main.md`](../../rules/direct-to-main.md), which loads with the pr-lifecycle skill as the short form.

## Slices

Cut the work into slices that each pass [the slice test](../../.agents/skills/pr-lifecycle/reference/split-a-pull-request.md). Then deliver them one at a time:

1. Open the first slice as a pull request based on `main`.
2. Merge it when its checks pass and its review closes.
3. Start the next slice from the updated `main`: run `git fetch origin main`, then `git switch -c <next-branch> origin/main`.
4. Do steps 1 to 3 again until no slice remains.

## Shared helpers

A helper that more than one slice uses lands first, as its own slice. Later slices import it from `main` and never copy it. No slice removes a shared helper.

## Every slice shows it works

A reviewer merges a slice after seeing it do what its pull request says. Give each slice a functional proof, and name the proof in the pull request body:

- a test that drives the new behavior and checks its result,
- a command and the output it prints, or
- a screenshot of the screen the slice changes.

A slice can add code that nothing calls yet when the next slice calls it. That slice still shows the code working, for example with a test that calls it. Name the next slice in the pull request body, so a reviewer knows where the caller comes from.

## Stacked pull requests are the last resort

Stack a pull request on the branch of another open pull request only when every direct-to-main path is proven unworkable. Direct-to-main paths include these:

- Merge the lower slice first, then start the next slice from `main`.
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
