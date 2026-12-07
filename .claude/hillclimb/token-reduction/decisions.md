# Ship or drop decisions

Each decision below cites the `comparisons.md` sections it rests on, by exact heading.
The verdicts come from the pre-registered rule in `comparison_support/decision.py`, as `compare_arms.py --write` wrote them; this file adds no verdict of its own.
`test_decisions_record.py` fails when a cited heading is missing, a stated verdict or factor differs from `comparisons.md`, a ship rests on a verdict that is not ship-eligible, a drop on a ship-eligible verdict gives no reason, or a hypothesis has no section.

## How to read a section

- Arm: the trial arm that tests the hypothesis.
- Decision: **ship** or **drop**.
- Primary section: the comparison the decision follows. For an arm with a pre-registered reference arm, it is the comparison against that reference, because it measures what the change adds on top of it.
- Also cited: other comparisons the decision mentions.
- Pooled reduction factor: the baseline's summed per-task mean input divided by the treatment's. Above 1x means fewer input tokens.

A verdict is ship-eligible when the pooled saving is larger than the gap between the largest and smallest baseline run totals (the noise floor) and the treatment loses at most one pass overall and at most one on any task. Otherwise it is no-effect here; the rule has no verdict for "costs more".
Ship means the change is turned on by default from the single instruction source. Only ship-eligible changes ship that way (decision A28).

## Hypothesis: Tool-schema pruning

- Arm: `reduced-tool-schema-s1`
- Decision: **drop**
- Primary section: `claude-code: baseline-s1 versus reduced-tool-schema-s1`, verdict **no-effect**, pooled reduction factor 0.56x

Why: the verdict is no-effect, so the change does not ship on its own.
Limit: the arm used about 1.8 times the baseline's input. Naming the 6 tools turned off deferred tool loading, so about 178k tokens of MCP tool schemas loaded at the start of every session. The rule has no "costs more" verdict, so it reads no-effect. Tool pruning still ships inside the combined change below, where no MCP server loads.

## Hypothesis: MCP connector gating

- Arm: `no-mcp-servers-s1`
- Decision: **ship**, as part of the combined change only
- Primary section: `claude-code: baseline-s1 versus no-mcp-servers-s1`, verdict **ship-eligible**, pooled reduction factor 1.16x
- Also cited: `claude-code: baseline-s1 versus reduced-tools-no-mcp-s1`, verdict **ship-eligible**, pooled reduction factor 7.36x

Why: the verdict is ship-eligible, so a ship decision may follow. The evidence for this arm alone is weak, so it ships only inside the combined change.
Limit: the pooled saving of 669,279 tokens is 1.73 times the noise floor of 387,112. No task's saving beat that task's own baseline range (0 of 7), and the arm passed 34 of 35 trials. When the trials were resampled (bootstrap), the arm came out ship-eligible 69% of the time, inferior-success 25% and no-effect 4.5%. The combined change came out ship-eligible in 100% of resamples.

## Hypothesis: Combined tool-schema pruning and connector gating

- Arm: `reduced-tools-no-mcp-s1`
- Decision: **ship**
- Primary section: `claude-code: baseline-s1 versus reduced-tools-no-mcp-s1`, verdict **ship-eligible**, pooled reduction factor 7.36x

Why: the verdict is ship-eligible. Every task's saving beat its own baseline range (7 of 7), both arms passed 35 of 35, and the arm was ship-eligible in 100% of bootstrap and realignment resamples.
It ships as the unattended-run setting that keeps the 6 basic tools and loads no MCP server (U6).

## Hypothesis: Lean static prefix

- Arm: `lean-prefix-s1`
- Decision: **ship**
- Primary section: `claude-code: baseline-s1 versus lean-prefix-s1`, verdict **ship-eligible**, pooled reduction factor 11.19x

Why: the verdict is ship-eligible. Every task's saving beat its own baseline range (7 of 7), both arms passed 35 of 35, and the arm was ship-eligible in 100% of bootstrap and realignment resamples.
M3 added this hypothesis. The arm loads only project and local settings, the 6 basic tools and no MCP server. It ships as the unattended-run setting that skips the user instructions, rules and session-start notes (U5), together with U6.

## Hypothesis: Request-count compression

- Arm: `batched-turns-s1`
- Decision: **drop**
- Primary section: `claude-code: lean-prefix-s1 versus batched-turns-s1`, verdict **no-effect**, pooled reduction factor 1.10x
- Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, verdict **ship-eligible**, pooled reduction factor 12.36x

Why: the arm adds a "batch your searches" paragraph on top of the lean prefix. Against the lean prefix, its pre-registered reference arm, the verdict is no-effect: a saving of 41,247 tokens against a noise floor of 59,031. Its 12.36x against the baseline comes almost all from the lean prefix it is built on.
The paragraph stays in the instruction source behind its own switch, off by default (A28).
Limit: this drop may be a missed effect (Type II error). The bootstrap interval of the saving over the lean prefix runs from about 7k to 73k tokens and does not include 0. The pre-registered verdict stands.

## Hypothesis: Context compaction

- Arm: `tool-output-compaction-s1`
- Decision: **drop**
- Primary section: `claude-code: lean-prefix-s1 versus tool-output-compaction-s1`, verdict **no-effect**, pooled reduction factor 0.93x
- Also cited: `claude-code: baseline-s1 versus tool-output-compaction-s1`, verdict **ship-eligible**, pooled reduction factor 10.39x

Why: against the lean prefix, its pre-registered reference arm, the verdict is no-effect. The compaction instruction raised input by 33,569 tokens pooled. Its 10.39x against the baseline comes from the lean prefix it is built on.

## Hypothesis: Output-hygiene instructions

- Arm: `output-hygiene-s1`
- Decision: **drop**
- Primary section: `claude-code: lean-prefix-s1 versus output-hygiene-s1`, verdict **no-effect**, pooled reduction factor 1.00x
- Also cited: `claude-code: baseline-s1 versus output-hygiene-s1`, verdict **ship-eligible**, pooled reduction factor 11.14x

Why: against the lean prefix, its pre-registered reference arm, the verdict is no-effect. The instruction raised input by 1,885 tokens pooled. Its 11.14x against the baseline comes from the lean prefix it is built on.

## Limits that apply to every decision

- Reference pairs: the three arms built on the lean prefix (request-count compression, context compaction, output hygiene) named it as their reference arm in the 77500b1a2 commit message, before the first M3 trial. The code that reads that pairing landed after the run (#2674). The decision rule in `comparison_support/decision.py` did not change.
- Baseline timing: the M3 arms reused `baseline-s1` from an earlier run window; the baseline did not run side by side with them. Step 1 records no user-configuration digest.
- Scope: one host, one day, one Claude Code version (2.1.337), and one model and effort: `claude-sonnet-5-5` at `medium`. That is ladder step 1, from the user's "Sonnet first" decision. The decisions may not hold on other models, versions or machines.
