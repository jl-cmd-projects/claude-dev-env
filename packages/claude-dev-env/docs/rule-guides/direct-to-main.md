# Direct to main

Target one outcome per pull request against `main`. Aim for 400 changed lines including tests. Larger changes explain “Over 400 lines because …” in the body.

## Slices

Two or more slices of one piece of work open together, right after their combined cleanup ([`~/.agents/skills/cleanup/reference/stack.md`](../../.agents/skills/cleanup/reference/stack.md)). Do not hold a ready slice until another pull request merges. If a dependency blocks the slice, the slice opens the moment that pull request merges, in the same session.

## Every slice shows it works

Give each slice an end-to-end proof, and put it in the pull request body. Use the same input with

- the command and the output it prints before and after, or
- a failing then passing check through the user's entry point.

A preparatory slice may lack a caller. That slice still shows the code working, for example with a run that calls it.

## Stacked pull requests are the last resort

Land shared dependencies first. A lower branch update invalidates checks above it. Explain “Base is not main because …” for a dependent stack.
