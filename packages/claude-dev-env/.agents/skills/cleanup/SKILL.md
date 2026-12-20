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
2. Have an agent do an optimization pass on the work you built. Try to delete 90% of the code, without breaking anything.
3. If they cannot confidently delete 90% without breaking things, back up until they get to a point where things are all working. That is the deletion point; report that final percentage.
4. While they do it, focus on optimizations. If they can reach 90% better optimization for a given item that cannot remove 90% of its code, that is a suitable compromise.
5. Re-run the relevant tests and checks to prove the final state works.

## Output

Report:
- Resolved target and scope
- Baseline lines vs final lines and the final deletion percentage
- Any items handled with a 90% optimization compromise and the measured gain
- Verification command and result
