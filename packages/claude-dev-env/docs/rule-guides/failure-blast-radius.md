# Failure Blast Radius

Full text behind [`rules/failure-blast-radius.md`](../../rules/failure-blast-radius.md), which loads in sessions as the short form.

**When this applies:** Batch code that processes assets, rows, accounts, messages, or files where one member can fail while the others are fine.

## Rule

A check that raises decides two things at once: that a condition requires action, and what stops because of it. Name the second one.

An exception type ending in `RunFatal` says the whole run stops. An exception type ending in `ItemBlocked` says this one member stops and the batch carries on. Every raise reached through per-member work uses one or the other.

Define `RunFatal` outside the `ItemBlocked` inheritance branch. The per-member boundary routes `ItemBlocked` to parking, while a `RunFatal` escalation passes straight through to the run-level branch.

## What ends a run

Four failures end a run, and they share one property: continuing compromises delivery integrity.

Three of them are declared, and carry a `RunFatal` type:

- The source bytes changed under the run.
- A provenance or digest comparison failed.
- Authentication is required.

The fourth is a runtime crash, such as `TypeError` or `AttributeError`. Its runtime type reaches run-level handling because the per-member boundary recognizes the contract's named types.

All remaining failures are member failures. A size mismatch, an optional input error, a path resolution error, or a manifest-field error each stops one member while the batch continues with its other members.

## The boundary

Put the `try`/`except` inside the loop body, around the per-member work:

```python
for each_member in all_members:
    try:
        remaster(each_member)
    except AssetRunFatal:
        raise
    except AssetItemBlocked as failure:
        park(each_member, failure)
```

The re-raise comes first, sending an escalation directly through the boundary.

**The boundary recognizes declared types.** A runtime crash inside member work — a `TypeError`, an `AttributeError` — ends the run because its type identifies a code defect. `except Exception` triggers the rule (`CODE_RULES.md` §9.7).

## Park, fix, and the deliverable

An agent that hits a member failure keeps working the problem. Four things bound how:

- **Park first.** Park the member with its reason, its log, and any snapshot of a state the code could not identify. The current run preserves every completed member and moves to the next.
- **Evidence before a theory.** Read the member's log and artifacts at the failure time before you name a cause. Rule out each cause with evidence before you move to the next one. Change no member and no production system by hand, for a repair or for a diagnosis.
- **Fix through the job's own code.** Each cause becomes a pull request: an end-to-end test that drives the job's entry point against a local stand-in and fails on the old code, then the fix, then a live run in a separate run worktree, then a merge. Where the repository's own rules require an offline proof, that proof stands in for the live run before the merge. The parked members then run again through the job.
- **The batch always reaches a deliverable.** Complete every member that can complete, produce the packaged artifact, then run the parked list again once its fixes merge. A run with 34 of 37 members complete and 3 parked records progress and continues to delivery.

## Three alike means one cause

When three or more members park with the same failure signature — same exception type, same `file:line` — one shared defect affects all three members. Route repair to the shared cause.

The run report groups parked members by that signature and names every group of three or more as a suspected shared cause. The raise site provides a reliable grouping key and removes message-text normalization.

## Close the run with every outcome

Every issue the run hit gets one line in the closing report: what failed, how it ended (fixed and merged, or still parked), and its pull request. Members that finished after a fix belong in that list beside the parked ones. A workaround patched past mid-run hides the cause, so the next run hits it again; the fix goes through the job's code instead.

Each fix is built in the run's own loop, so the same failure never stops the job twice. The report is a statement to the owner, and the owner is no gate on a fix. A fix that needs the owner's word, such as a change of scope, names that one answer and keeps the other fixes moving. The alwaysfix skill carries the full loop.

## Enforcement

`code_rules_blast_radius.py` runs inside `code_rules_enforcer.py`, which the staged policy lint applies to each changed file under its `code-rules` rule. No write-time hook runs it, so CI is where it reports. CI runs the same lint against the merge base.

The check requires each raised type written directly inside a loop body to end in `RunFatal` or `ItemBlocked`. The lexical check covers raises written directly in loop bodies. Shared helpers carry multiple caller contexts, so their callers classify the boundary.

Findings compare each changed file against its baseline. A raise already present in the baseline stays accepted, so the check reports only newly written raises.

## Excerpt for repository-instruction sessions

Codex reads its repository `AGENTS.md`; this excerpt supplies the standalone failure-handling contract.

```
Failure handling for this run — from rules/failure-blast-radius.md.

Keep solving problems. You own the fix. Each blast radius sets the repair
scope, and the deliverable remains the run priority.

Park, then fix through the job's code. Park a failed asset with its reason,
its log, and any snapshot of a state the code could not identify, and continue.
Preserve every completed asset in the current run.

Read the evidence before you name a cause. Rule out each cause with evidence
before you move to the next. Change no asset and no production system by hand,
for a repair or for a diagnosis. Each cause becomes a pull request: an
end-to-end test that fails on the old code, the fix, a live run, a merge. Where
the repository's own rules require an offline proof, that proof stands in for
the live run before the merge.
Parked assets then run again through the job.

The batch always reaches a deliverable. Finish every asset you can, produce
the packaged artifact, then run the parked list again once its fixes merge.

When three or more assets fail the same way, one shared defect affects all
three assets. Route repair to the shared cause.

Four things end a run outright: the source bytes changed, a provenance or
digest mismatch, authentication is required, or the code crashed with a
runtime failure that requires run-level handling. Work every other failure. The
named-type boundary defines the accepted exception handling; broad `except`
handling triggers the rule.

When you add a check that raises, name what it stops. End the type in
RunFatal when the whole run stops, or ItemBlocked when a single asset
stops. For an asset-level stop, put the handling inside the loop body.

Close the run by reporting what broke and what you did about it. Every issue
gets one line: what failed, how it ended (fixed and merged, or still parked),
and its pull request. Include the ones you solved. Build each fix in this
run's loop, so the same failure never stops the job twice. A fix that needs
the owner's word names that one answer and keeps the other fixes moving.

Report as: N of M complete, K parked, and what you are working now.
Close with: what broke, how each one ended, and the pull request for each.
```
