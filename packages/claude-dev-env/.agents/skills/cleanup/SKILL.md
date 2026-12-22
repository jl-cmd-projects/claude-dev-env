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

## Choose a mode

Pick one playbook before editing:

- **`full-mode`** ([reference/full-mode.md](reference/full-mode.md)): runs **both** lanes — speed-focused Pass 1 plus cleanup/trim-focused Pass 2 — with draft-locking, shared-helper estimate, and PR-size split check.
- **`targeted-mode`** ([reference/targeted-mode.md](reference/targeted-mode.md)): runs **one** lane, chosen explicitly for the target — **speed-focused** or **cleanup-focused**.

## Fix findings

- Deletion commits keep behavior the same.
- Collect each defect you meet, each open review thread, and each failed check on the target's own lines. Judge each one against the current code.
- Fix every valid finding, at any severity, in its own commit with a test that fails before the fix and passes after it. Push it in the same run, before the final report. A note, an issue, or a follow-up does not close a valid finding.
- One exception: a non-security finding that an earlier review pass already filed in an issue under the [review round cap](../pr-lifecycle/reference/review-loop-before-merge.md) stays in that issue. A cleanup files no new ones.
- For an invalid finding, cite the file and line that disprove it.

## Output

Follow the required report checklist in [reference/output.md](reference/output.md).
