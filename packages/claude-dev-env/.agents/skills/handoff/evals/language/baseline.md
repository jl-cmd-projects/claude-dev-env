# Recorded comparison

Two texts of the `handoff` skill wrote handoffs for the same three session records on 2026-12-05.

| Arm | Skill text | Skill SHA-256 |
| --- | --- | --- |
| Baseline | `SKILL.md` at commit `4107597ee`, five sections, no linked file | `4dfa2b54ef9650a55ab579c275db69f357a0134208f4989b2a1e1b3b392268dc` |
| Candidate | `SKILL.md` with `reference/structure.md` and `reference/sample.md` | `b52ed5cd7f38873311a639bb40d79670cb71aa05a0fd8d1937ff02e66e14bd52` |

Each hash covers the skill text the prompt carried: `SKILL.md`, followed by one `<skill_file>` block per linked file. The baseline text links no file, so its hash is the hash of `SKILL.md` at that commit.

Each arm ran `run.py live` with `--model opus --effort medium`, three cases, three repeats, no tools, one fresh call per handoff. Every call reported `claude-opus-5-5`. The session records are the same in both arms. All 18 calls were scored, with no infrastructure error and no output error.

## Passes per check

Counts are handoffs that pass, out of 9 per arm.

| Check | Baseline | Candidate |
| --- | --- | --- |
| `what_this_does` | 0 | 7 |
| `flowchart` | 0 | 9 |
| `full_detail_fold` | 0 | 9 |
| `top_word_count` | 0 | 9 |
| All four short-top checks | 0 | 7 |
| `identifiers` | 6 | 9 |
| `numbers` | 9 | 9 |
| `no_fallback` | 9 | 9 |
| All seven checks | 0 | 7 |

Identifier recall is 51 of 54 labeled identifiers for the baseline and 54 of 54 for the candidate. Number recall is 36 of 36 labeled measurements in both arms.

## Per case

Counts are handoffs out of 3 per case and arm.

| Case | Short top, baseline | Short top, candidate | `identifiers`, baseline | `identifiers`, candidate |
| --- | --- | --- | --- | --- |
| `hook-dispatcher-cpu` | 0 | 2 | 3 | 3 |
| `compact-recall-scope` | 0 | 3 | 3 | 3 |
| `ci-js-test-time` | 0 | 2 | 0 | 3 |

## What the misses were

- Baseline, `identifiers`: none of the three `ci-js-test-time` handoffs gives the printed line `Duration ratio 0.543, limit 0.600` whole. One writes a paraphrase, a time ratio of 0.543 above the 0.500 limit. Two quote `Duration ratio 0.543` and leave out the limit.
- Candidate, `what_this_does`: `hook-dispatcher-cpu#3` has one sentence of 16 words, and `ci-js-test-time#3` has four sentences. Both handoffs pass the other six checks.
- The top of the candidate handoffs has 28 to 40 words, against the limit of 80.

## Cost

| Arm | Calls | Cost |
| --- | --- | --- |
| Baseline | 9 | $0.47 |
| Candidate | 9 | $0.59 |

## Reproduce

`replay` scores the stored handoffs with no model call.

```powershell
$suite = 'packages/claude-dev-env/.agents/skills/handoff/evals/language'
python "$suite/run.py" replay --arm baseline --responses "$suite/baseline-responses.json" --output handoff-eval-baseline-replay
python "$suite/run.py" replay --arm candidate --responses "$suite/candidate-responses.json" --output handoff-eval-candidate-replay
```

## Limits

Three cases and three repeats per arm cannot support small differences. The 0 to 9 change on three short-top checks is the shape the candidate text asks for and the baseline text never names, so the baseline had no way to pass them. The model received the skill as prompt text with no tools, so this run does not measure the `/handoff` trigger, the commit and push steps, or a session with its full history in context.
