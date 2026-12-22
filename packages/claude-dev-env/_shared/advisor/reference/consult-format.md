# Consult format

What a consult carries and how the lead session handles the reply. [`advisor-protocol.md`](../advisor-protocol.md) says when to send one.

## Packet

| Consult | Carries |
|---|---|
| First | Assignment and desired outcome. Constraints and exclusions. Actions taken, in order. Output and current state. The live decision or blocker. Validation evidence. Unresolved risks. The paths or excerpts the advice depends on. |
| Later | Only what changed: actions, output, decision, validation, new risks. After a CORRECTION or PLAN, open with what happened when you followed it. |
| Completion | The durable deliverable, test output, unresolved risks, evidence gaps, and any claim that the task is ready to close. |

Open with who is asking when more than one party consults the same advisor. A `/team-advisor` session is the only one, so it starts at the assignment.
Add the **Brevity cue** line from [`docs/references/advisor-tool.md`](../../../docs/references/advisor-tool.md), sized as that section says.

Ask an answered question again only with something new to attach: the result of the advised step, fresh tool output, or a changed constraint. Without it, act on the standing answer.

## Reply

Settle a CORRECTION before you treat the plan or the work as done, whether it names a wrong step or a risk worth closing.

The lead session of `/team-advisor` sends every consult, and the bound advisor (`team-advisor-agent` on Claude) replies only to it. Workers that session spawns later do not consult that advisor.
On STOP, or when the advisor cannot be reached, the lead session tells the human. It has no parent session to report to.

Every other consumer reports an unreachable advisor to the session that owns its lifecycle ([`lifecycle.md`](lifecycle.md)). That session alone decides whether to bind again. A third-party host that cannot follows the fail-closed rule in [`third-party-bind.md`](third-party-bind.md).
