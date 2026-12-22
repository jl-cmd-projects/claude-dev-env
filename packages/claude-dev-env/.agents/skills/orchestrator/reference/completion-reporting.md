# Report completion

Use this before a completion report or an answer about whether work is done.

1. Recover the outcome the user asked for and its acceptance conditions from the [run record](run-state.md). Read the evidence before you choose a status.
2. Confirm that a fresh `verifier` agent passed the result. A fix passes only when the verifier reproduced the issue first and then confirmed it gone; a piece that changes no behaviour passes when the diff shows that and every existing check stays green. A result with no passed verifier stays open and is reported as waiting on verification.
3. Sort each unfinished item with the table, then report the main outcome first.

| Unfinished item | Effect on the goal |
|---|---|
| A missing deliverable, required check, needed approval, or requested delivery | The goal stays open. |
| A step the user named as part of done, or one the result cannot be used safely without | The goal stays open. |
| Recordkeeping that changes nothing about the result, such as an unsent status notice | The goal is complete. The notice stays open as its own task. |

Do reachable recordkeeping before you end the turn. Otherwise leave its next action or blocker on its task, and never mark it done to tidy the report.
One finished goal closes neither the other goals nor the run.
