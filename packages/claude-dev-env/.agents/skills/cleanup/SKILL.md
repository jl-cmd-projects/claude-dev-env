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

## Output

Follow the required report checklist in [reference/output.md](reference/output.md).
