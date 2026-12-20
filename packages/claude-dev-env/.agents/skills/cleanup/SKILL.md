---
name: cleanup
description: Run an optimization pass on a target (PR, feature, module, or diff). Try to delete 90% of the code without breaking anything, backing up to the highest working deletion percentage and reporting it. When an item cannot lose 90% of its code, aim for 90% better optimization instead.
---

# Cleanup

Run a focused deletion and optimization pass on `<target>`.

## Resolve the target

- Use the explicit `<target>` when the user names one.
- If `<target>` is omitted, infer it from session context:
  - When this session worked on one or more PRs, target those PRs.
  - When this session focused on a feature, module, or diff, target that scope.
  - Otherwise, ask the user which target to clean up.

## Procedure

1. Record the baseline: files in scope, line count, passing checks, and any relevant runtime or size metric.
2. Attempt to delete 90% of the code in `<target>` while keeping all existing behavior and checks green.
3. If deleting 90% breaks tests, build, or behavior, back up incrementally until every check passes. That point is the deletion point.
4. For any item where deleting 90% is infeasible, aim for a 90% optimization improvement instead (latency, memory, I/O, or algorithmic work) as the compromise.
5. Re-run the relevant tests and checks to prove the final state works.

## Output

Report:
- Resolved target and scope
- Baseline lines vs final lines and the final deletion percentage
- Any items handled with a 90% optimization compromise and the measured gain
- Verification command and result
