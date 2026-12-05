# Recorded comparison

Four texts of the `handoff` skill wrote handoffs for the same three session records on 2026-12-05.

| Arm | Skill text | Skill SHA-256 | Stored handoffs |
| --- | --- | --- | --- |
| Baseline | `SKILL.md` at commit `4107597ee`, five sections, no linked file | `4dfa2b54ef9650a55ab579c275db69f357a0134208f4989b2a1e1b3b392268dc` | `baseline-responses.json` |
| Short top | `SKILL.md` at commit `01a1c47d8`, with `reference/structure.md` and `reference/sample.md` | `b52ed5cd7f38873311a639bb40d79670cb71aa05a0fd8d1937ff02e66e14bd52` | `short-top-responses.json` |
| Register draft | The candidate text without its printed-line rule, its measurement-weakness wording and the two matching sentences in the sample | `d0b75e8d9d35e621255ca3b3ccf080001491f6c2fbd1f0d6597df5821d8c7679` | `register-draft-responses.json` |
| Candidate | `SKILL.md` with `reference/structure.md`, `reference/sample.md` and `reference/language.md` | `67c99b5bb83fc42a98196b92338e0ab09e97899edaa89fbf3ff2e84b1f3edc7b` | `candidate-responses.json` |

Each hash covers the skill text the prompt carried: `SKILL.md`, followed by one `<skill_file>` block per linked file. The baseline text links no file, so its hash is the hash of `SKILL.md` at that commit. The register draft text was never committed, so its hash has no matching commit.

Each arm ran `run.py live` with `--model opus --effort medium`, three cases, three repeats, no tools, one fresh call per handoff. Every call reported `claude-opus-5-5`. The session records are the same in all four arms. All 36 calls were scored, with no infrastructure error and no output error.

## Passes per check

Counts are handoffs that pass, out of 9 per arm.

| Check | Baseline | Short top | Register draft | Candidate |
| --- | --- | --- | --- | --- |
| `what_this_does` | 0 | 7 | 9 | 6 |
| `flowchart` | 0 | 9 | 9 | 9 |
| `full_detail_fold` | 0 | 9 | 9 | 9 |
| `top_word_count` | 0 | 9 | 9 | 9 |
| All four short-top checks | 0 | 7 | 9 | 6 |
| `identifiers` | 6 | 9 | 6 | 9 |
| `numbers` | 9 | 9 | 9 | 9 |
| `no_fallback` | 9 | 9 | 9 | 9 |
| `discipline` | 0 | 0 | 9 | 9 |
| `invariants` | 9 | 9 | 9 | 9 |
| `failure_modes` | 0 | 3 | 5 | 8 |
| All three register checks | 0 | 0 | 5 | 8 |
| All ten checks | 0 | 0 | 2 | 5 |

| Recall | Baseline | Short top | Register draft | Candidate |
| --- | --- | --- | --- | --- |
| Labeled identifiers, of 54 | 51 | 54 | 51 | 54 |
| Labeled measurements, of 36 | 36 | 36 | 36 | 36 |
| Labeled failures named, of 30 | 8 | 17 | 25 | 29 |

## Per case

Counts are handoffs out of 3 per case and arm, in the order baseline, short top, register draft, candidate.

| Case | Short top | `identifiers` | `failure_modes` | Failures named |
| --- | --- | --- | --- | --- |
| `hook-dispatcher-cpu` | 0, 2, 3, 2 | 3, 3, 3, 3 | 0, 0, 0, 3 | 4, 5, 8, 12 of 12 |
| `compact-recall-scope` | 0, 3, 3, 1 | 3, 3, 3, 3 | 0, 0, 2, 2 | 2, 3, 8, 8 of 9 |
| `ci-js-test-time` | 0, 2, 3, 3 | 0, 3, 0, 3 | 0, 3, 3, 3 | 2, 9, 9, 9 of 9 |

## What the misses were

- Baseline, `identifiers`: none of the three `ci-js-test-time` handoffs gives the printed line `Duration ratio 0.543, limit 0.600` whole. One writes a paraphrase, a time ratio of 0.543 above the 0.500 limit. Two quote `Duration ratio 0.543` and leave out the limit.
- Short top, `what_this_does`: `hook-dispatcher-cpu#3` has one sentence of 16 words, and `ci-js-test-time#3` has four sentences.
- Register draft, `identifiers`: none of the three `ci-js-test-time` handoffs gives the printed line `Duration ratio 0.543, limit 0.600` whole. Each states the ratio 0.543 in its own words. The candidate text adds the rule that quotes each printed line whole, and all three candidate handoffs for that case quote it.
- Register draft, `failure_modes`: none of the three `hook-dispatcher-cpu` handoffs names the load on the host during the CPU baseline as a weakness of the measurement. The candidate text asks for each weakness in how a number was measured, and all three candidate handoffs name it.
- Candidate, `what_this_does`: three handoffs hold a sentence over 15 words. `hook-dispatcher-cpu#3` has one of 20 words, and `compact-recall-scope#2` and `compact-recall-scope#3` each have one of 16 words. The rules for the top are the same in the register draft and the candidate, so the 9 and the 6 show how far this check moves between two runs of nine.
- Candidate, `failure_modes`: `compact-recall-scope#1` writes "no scope narrowing and no scope widening" and never names scope drift.
- `invariants` passes 9 of 9 in every arm. Each record states its constraints in the user's first message, and every arm carries them into The goal, so this check separates no arm here.
- `discipline` is 0 for the baseline and the short top by construction, since neither text asks for a `Discipline:` line.

## Discipline lines

The nine candidate handoffs name these fields.

| Case | Fields named |
| --- | --- |
| `hook-dispatcher-cpu` | Claude Code hook pipeline performance; developer-tooling performance engineering; Claude Code hook engineering, process-level CPU performance |
| `compact-recall-scope` | LLM agent harness engineering, context compaction, in all three |
| `ci-js-test-time` | CI and build engineering, in all three |

## Cost

| Arm | Calls | Cost |
| --- | --- | --- |
| Baseline | 9 | $0.47 |
| Short top | 9 | $0.59 |
| Register draft | 9 | $0.61 |
| Candidate | 9 | $0.63 |

## Reproduce

`replay` scores the stored handoffs with no model call.

```powershell
$suite = 'packages/claude-dev-env/.agents/skills/handoff/evals/language'
python "$suite/run.py" replay --arm baseline --responses "$suite/baseline-responses.json" --output eval-handoff-baseline-replay
python "$suite/run.py" replay --arm short-top --responses "$suite/short-top-responses.json" --output eval-handoff-short-top-replay
python "$suite/run.py" replay --arm register-draft --responses "$suite/register-draft-responses.json" --output eval-handoff-register-draft-replay
python "$suite/run.py" replay --arm candidate --responses "$suite/candidate-responses.json" --output eval-handoff-candidate-replay
```

## Limits

- Three cases and three repeats per arm cannot support small differences. `what_this_does` scored 7, 9 and 6 across three runs whose rules for the top are the same.
- The same three cases shaped the candidate text and scored it. The register draft run showed two misses, the candidate text added one rule for each, and the suite holds no case kept apart from that loop.
- The register labels were drafted while the register draft run was in flight. After its handoffs were read, the accepted spellings were cut back, which makes a pass harder: `loaded` became `loaded host`, and `drops`, `drop` and `scope_drift` were removed, the last because a quoted path earned it. After the candidate run, the singular spellings `assertion`, `glob` and `timeout` were added, because `ci-js-test-time#1` states "Assertion, glob and timeout parity" in The goal.
- The register checks match labeled words. They do not judge whether a term is the best one an expert would pick, and they do not detect jargon from another field. Five of the ten failure labels accept a word the record itself states, which is 15 of the 30 per arm, so a handoff that copies the record earns those. The other five labels are the ones that separate the arms: load on the host, the regression on the deny path and the stale registration in `hook-dispatcher-cpu`, and truncation and scope drift in `compact-recall-scope`.
- The 0 to 9 change on three short-top checks and on `discipline` is the shape the later texts ask for and the baseline text never names, so the baseline had no way to pass them.
- The model received the skill as prompt text with no tools, so this run does not measure the `/handoff` trigger, the commit and push steps, or a session with its full history in context.
