---
name: cleanup
description: Delete 90% of target code or optimize 90% without breaking checks.
---

# Cleanup

Run a focused deletion and optimization pass on `<target>`.

## Resolve the target

- Use the explicit `<target>` when the user names one.
- If `<target>` is omitted, infer it from session context:
  - When this session worked on one or more PRs, target those PRs.
  - When this session focused on a feature, module, or diff, target that scope.
  - Otherwise, ask the user which target to clean up.

## Stacked pull requests

Clean each branch, then one combined branch of the whole stack, all before its first pull request opens. Follow [the combined cleanup](reference/stack.md).

## Choose a mode

Pick one playbook before editing:

- **`full-mode`** ([reference/full-mode.md](reference/full-mode.md)): runs **both** lanes — speed-focused Pass 1 plus cleanup/trim-focused Pass 2 — with draft-locking, shared-helper estimate, and PR-size split check.
- **`targeted-mode`** ([reference/targeted-mode.md](reference/targeted-mode.md)): runs **one** lane, chosen explicitly for the target — **speed-focused** or **cleanup-focused**.

## Never skip a fresh pass

- Prior `cleanup/*` commits, a `cleanup: ran` label, or earlier cleanup passes on the branch or pull request never excuse skipping a fresh run on the current `HEAD`.
- In `full-mode`, always run a fresh Pass 1 (speed benchmark and optimization attempt) and a fresh Pass 2 (deletion and simplification attempt) on the current `HEAD`. In `targeted-mode`, always run the chosen lane fresh on the current `HEAD`.
- Reporting zero lines cut or zero speedup requires listing each concrete optimization or deletion candidate tested and why each failed to beat baseline. A bare "already clean" claim fails the pass.

## Fix findings

- Deletion commits keep behavior the same, so a fix never goes in one.
- Collect each defect you meet on the target's own lines. When the target is a pull request, also collect each open review thread and each failed check on it, wherever the cause sits. Judge each one against the current code.
- Fix every valid finding, at any severity, in its own commit with a test that fails before the fix and passes after it. Push it in the same run, before the final report. A note, an issue, or a follow-up does not close a valid finding.
- One exception: a non-security finding that the [review round cap](../pr-lifecycle/reference/review-loop-before-merge.md) sends to a follow-up pull request goes there.
- For an invalid finding, cite the file and line that disprove it.

## Output

Follow the required report checklist in [reference/output.md](reference/output.md).
