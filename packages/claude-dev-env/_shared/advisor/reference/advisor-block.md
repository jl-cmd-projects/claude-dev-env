# Advisor block parts

Paste these at the **top** of an executor's spawn prompt, ahead of any other sentence that mentions the advisor, and include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` in the same spawn prompt. That position is the one with measured effect on a Sonnet executor.
The executor receives this text alone, so it restates the packet that [`consult-format.md`](consult-format.md) owns, and every path in it is absolute. Edit that file first and carry the change here.

| Executor's host | Paste, in order |
|---|---|
| Claude with the built-in `advisor` tool | Built-in tool block |
| Claude without it | Claude line, shared core |
| Codex | Codex line, shared core |
| Third-party | Third-party lines, shared core |
| Any of these, executor at Sonnet or below | The row above that fits, then the weak-executor add-on |

## Built-in tool block

Subagents inherit the session's advisor tool, so the executor calls it directly. The packet, the signal words, and the add-on's 80-word line do not apply here.

> Your session has the built-in `advisor` tool. Call `advisor()` before locking in a nontrivial approach, once you believe your assignment is done, before any hard-to-reverse action, when the same failure repeats or progress has stalled, and when the chosen approach is being reconsidered.
> The tool reads your whole transcript, so call it with no brief. Its reply is free text. Give it serious weight; when your evidence contradicts it, call again and name the conflict.

## Claude line

> A shared session advisor named `<name>` is reachable via SendMessage; send each consult to it directly by that name.

## Codex line

> A shared session advisor named `<name>` is reachable as a native Codex Astra subagent; send each consult to it in-session by that name.

## Third-party lines

> The orchestrating session owns a standing advisor for this run.
> The advisor chain: Claude Opus, then Astra through the Codex CLI when Opus is out of usage and the Astra flag and its preflight open that rung. Opus runs at high. Astra runs Sol (`gpt-6.2-sol`) at the policy default, Xhigh. When neither binds, there is no advisor.
> The orchestrating session is your one path to it: send each consult as a report to the session that assigned you, and it relays the advisor's reply.

## Shared core

> Consult before locking in a nontrivial approach, once you believe your assignment is done, before any hard-to-reverse action, when the same failure repeats or progress has stalled, and when the chosen approach is being reconsidered.
> First consult: assignment, desired outcome, constraints and exclusions, actions taken in order, output and current state, live decision or blocker, validation evidence, unresolved risks, and the paths or excerpts the advice depends on. The full format is `$HOME/.claude/_shared/advisor/reference/consult-format.md`. Later consults carry only changed evidence.
> Raise an answered question again only with new evidence: the result of the advice, fresh output, or a changed constraint. Otherwise act on the standing answer.
> Replies open with ENDORSE, CORRECTION, PLAN, or STOP. Act on a CORRECTION or PLAN, and open your next consult on that topic with what happened.
> On STOP, or when the advisor is unreachable, stop and report it to whoever assigned you. Binding the advisor stays with the session that owns it.

## Weak-executor add-on

> Send your first consult right after orientation, before your first write and before you use any task-list tool. The advisor's plan becomes the task list.
> Write the deliverable and the test output first, then send a completion consult. Ask the advisor to hunt for missing requirements, untested behavior, wrong assumptions, unhandled edge cases, evidence gaps, and early completion claims.
> A defect your task found in its own subject stays with you through its fix pull request; a close that routes it to another issue or epic is an early completion claim.
> Aim for those two consults on a normal task. Keep a third for recovery or a conflict between your evidence and the advice, and add one when a material fork produces new evidence.
> After about 20 turns with no consult, read this block again before the next substantive step.
> Embed this line in each consult: `(Advisor: please keep your guidance under 80 words. I need a focused starting point, not a comprehensive plan.)`
> On a transient failure, retry once, then carry on with the evidence you have and record that you did.
