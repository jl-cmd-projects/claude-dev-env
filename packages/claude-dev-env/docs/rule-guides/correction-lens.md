Back to the [rule entry](../../rules/correction-lens.md).

# Correction lens

**Standing rule. This file is never archived and never removed.** The permanence
clause at the end of this document states what that binds.

**When this applies:** Every correction the user gives. A "no, do it this way", a
"stop writing that word", a repeated review comment, a fix the user makes by hand
after an agent hands work back. Each one is evidence that a control is missing,
and the correction is handled by building that control.

## In brief

Open a control in the guarded repository, in the same run, at the highest capable layer. State the layer, why higher layers fail, and the change opened. Pair layers when both help. Move repeated corrections up a layer. Memory records the decision.

## Rule

A correction runs through five layers, in this order, and the lesson lands at the
highest layer that can hold it. The change opens in the same run as the
correction.

| Priority | Layer | What holds the lesson | The lesson lands as |
|---|---|---|---|
| 1 | Codebase | The mistake is impossible by how the code is written | A type, a signature, a data structure, an API shape, a deleted branch |
| 2 | Static analysis | A program reads the tree and decides | A lint rule, an enforcer check, a paired test, a CI gate |
| 3 | Review tooling | A reviewer or a review bot reads the criterion | A `CODE_RULES.md` row, a `.cursor/BUGBOT.md` pointer, a Graphite or BugBot rule |
| 4 | Skill | An agent follows a procedure | A skill under the agents home |
| 5 | Style guide | Word choice and prose shape | A row in a `rules/*.md` file or a style document |

Layer 1 is the goal every time. A lesson encoded there needs no reader, no run,
and no agent to remember it. The wrong call has nowhere to live.

## Choosing the layer

Three sentences close every correction:

1. The layer chosen.
2. Why each higher layer cannot hold this lesson.
3. The change opened at the chosen layer, by pull request.

A layer holds a lesson when its own test passes:

- **Layer 1 holds it** when a type, a signature, or a data structure can make the
  wrong call fail to compile, fail to construct, or fail to exist.
- **Layer 2 holds it** when a program reading the tree can separate right from
  wrong with no judgment call.
- **Layer 3 holds it** when a reader needs the criterion in front of them and a
  program cannot decide it.
- **Layer 4 holds it** when the lesson is a procedure with steps an agent runs.
- **Layer 5 holds it** when the lesson is word choice or the shape of prose.

Effort rules out no layer. A layer is ruled out when it lacks the capability to
hold the lesson, and the sentence that rules it out says which capability is
missing. "A lint for this would take a day" leaves layer 2 in play.

Two layers often hold one correction. Take both: the shape at layer 1 and the
check at layer 2 cost one run together and each covers what the other misses.

## A repeated correction moves up a layer

The same correction arriving a second time is the measurement. The layer chosen
the first time was too low. Move the lesson one layer up and say so in the same
run.

A review comment that repeats across pull requests reads the same way. Each
repetition names the layer below the reviewer as the one that needs the control.
Count the repetitions.

## Where the control lands

A control lands in the repository whose code, CI, or pipeline it guards. A
control for one repository's workflows, review bots, pipelines, or agents lands
in that repository. This package takes only repo-agnostic controls, the
environment and development pieces any repository could use, so every session
that loads this environment carries them. A control written into one project's
instructions reaches that project alone, and a control written into a chat reply
reaches that conversation alone.

Memory holds the decision. The control holds the behavior. A correction that
produced a memory file and nothing else has been recorded and never encoded, so
the rule still binds. Open the control.

## Rule table

Each rule in [`rules/index.md`](../../rules/index.md) and [`rules/attended-sessions.md`](../../rules/attended-sessions.md) pairs with what enforces it. A correction on a rule whose row reads "none" or "review" is a repeat the first time it comes back: fix it one layer up and change the row in the same pull request. The rule's own guide holds the full Enforcement line. The always-loaded files stay inside the byte budget that `scripts/tests/test_rule_index_shape.py` sets, so the table lives here, in the guide every correction reads.

| Rule | Enforced by |
|---|---|
| No contrast framing | Staged policy lint and `scripts/durable_post_lint.py` on authored text |
| Research mode | None |
| Spend credits the user already has, with no ask | `hooks/blocking/held_credit_ask.py`, run by `hooks/blocking/ask_judge.py`, denies the ask; `test_ask_judge.py` holds the card that got through on 2027-01-01 |
| Verify before asking | None |
| Verify runtime state | None |
| Features start with an eval | None |
| Request scope | None |
| Fix the root problem | `hooks/blocking/open_tasks_stop_gate.py` notes, for the next prompt, a reply that sends work to the user's computer, a secret, or a new service; review holds the workaround test |
| Fault reports | `hooks/session/tracking_nudge.py` hands the note to the first ask or question of a session and after each compaction; `hooks/advisory/owning_pull_request_note.py` names the open pull requests that hold most files of a new one; no program checks the prevent and repair steps |
| No outs | None |
| Shell invocation | None |
| Destructive commands | None |
| Filesystem search | `hooks/blocking/transcript_root_search_gate.py`, for transcript roots only |
| Clean up temporary files | None |
| Pull request lifecycle | A hook denies a second follow-up pull request for one parent, and an oversize or off-`main` one with no stated reason |
| Durable facts only | None |

## Trust grows as the controls catch the common mistakes

Add agents after the controls catch what agents get wrong, and start from a
workflow small enough to watch. Each repeated correction becomes a stronger
control, and the number of agents rises behind it.
[`docs/high-trust-agent-delivery.md`](../high-trust-agent-delivery.md)
carries the model this comes from, including the layered-controls picture and
the inner and outer delivery loops.

## Permanence

This file stays in `rules/`. A prune pass, an archive sweep, a consolidation, or
a rewrite that would move it into `rules-archived/` stops at this line. The
"Never archived" section of
[`packages/claude-dev-env/rules-archived/ARCHIVE-MANIFEST.md`](../../rules-archived/ARCHIVE-MANIFEST.md)
names it, and
[`archiving-agent-config.md`](../../rules/archiving-agent-config.md) names the same
exemption from the archiving procedure's side.

An edit that sharpens this rule is welcome. The file stays.

## Codex copy

Codex reads its repository `AGENTS.md`. The standalone excerpt it receives lives in [`docs/rule-guides/correction-lens-excerpt.md`](correction-lens-excerpt.md).

## Sibling rules

| Rule | Role |
|---|---|
| [`flag-non-breaking-findings.md`](../../rules/flag-non-breaking-findings.md) | A gate blocks on a breaking finding and records a smell |
| [`code-standards.md`](../../rules/code-standards.md) | The layer map of contract, pointer, enforcer, lint, session rules |
| [`archiving-agent-config.md`](../../rules/archiving-agent-config.md) | How a rule leaves service, and which files are exempt |
| [`falsify-before-green.md`](../../rules/falsify-before-green.md) | A new layer-2 check counts once it has run red on a named break |
