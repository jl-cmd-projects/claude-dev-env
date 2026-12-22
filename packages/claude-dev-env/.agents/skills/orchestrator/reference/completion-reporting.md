# Report completion

Use this before a completion report or an answer about whether work is done.

1. Recover the outcome the user asked for and its acceptance conditions from the [run record](run-state.md). Read the evidence before you choose a status.
2. Confirm that a fresh `verifier` agent passed the result. A fix passes only when the verifier reproduced the issue first and then confirmed it gone; a piece that changes no behaviour passes when the diff shows that and every existing check stays green. A result with no passed verifier stays open and is reported as waiting on verification.
3. Sort each unfinished item with the table, then report the main outcome first.

| Unfinished item | Effect on the goal |
|---|---|
| A missing deliverable, required check, needed approval, or requested delivery | The goal stays open. |
| An administrative step the user named as part of done, one that carries an essential requested result, or one whose absence affects usability, safety, or completeness | The goal stays open. |
| Administration whose absence changes nothing about the result, its use, or its acceptance, such as a requested status notice not yet sent | The goal is complete. The item stays open as its own task. Mention it separately when it is useful or the active reporting rules require it. |

When one tracker item mixes the finished outcome with unfinished administration, mark its work complete, keep the outcome's goal and evidence, and open a separate administrative follow-up.
Do reachable administrative work before you end the turn. Otherwise leave its next action or blocker on its task, and never mark it done to tidy the report.
One finished goal closes neither the other goals nor the run. The acceptance conditions in the run record decide what the remaining work affects.
