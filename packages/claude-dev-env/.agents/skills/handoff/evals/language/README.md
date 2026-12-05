# Handoff language evaluation

This suite measures the shape and the language of the handoff a session writes under the `handoff` skill. It gives a fresh model a session record and the skill text, and it grades the handoff that comes back. It supplies the skill as prompt text, with the text of each file the skill links. It does not measure skill discovery, the `/handoff` trigger, the commit and push steps, or a session that holds its own history in context.

## Files

| File | What it does |
| --- | --- |
| `run.py` | Runs `validate`, `live` and `replay`, and writes the result files. |
| `test_run.py` | Tests the grader, the prompt, the control breaks, the runner, the cost cap, the settings limits and the report. |
| `cases.json` | Three session records with their labels. |
| `controls/` | One passing handoff per case, written by the controller. |
| `handoff_checks/grading.py` | The case loader, the three language checks, the grade and the summary. |
| `handoff_checks/short_top.py` | The four short-top checks. |
| `handoff_checks/prompting.py` | The skill text with its linked files, and the prompt. |
| `handoff_checks/execution.py` | One bounded model call per attempt, and stored replay. |
| `handoff_checks/config/constants.py` | Patterns, limits, prompt text and cost caps. |
| `baseline.md` | The recorded comparison of the two skill texts. |
| `baseline-responses.json` | The nine handoffs written under the skill text at commit `4107597ee`. |
| `candidate-responses.json` | The nine handoffs written under the skill text with the short top and the fold. |

## Cases and labels

`cases.json` holds three session records, each condensed from a merged pull request in this repository that measured an improvement. The `source` field links the pull request.

| Case | Pull request | Domain |
| --- | --- | --- |
| `hook-dispatcher-cpu` | [2563](https://github.com/jl-cmd-projects/claude-dev-env/pull/2563) | Claude Code hook dispatch, process and CPU cost |
| `compact-recall-scope` | [2448](https://github.com/jl-cmd-projects/claude-dev-env/pull/2448) | Codex compaction recall, measured with agent behavior trials |
| `ci-js-test-time` | [2087](https://github.com/jl-cmd-projects/claude-dev-env/pull/2087) | GitHub Actions duration for the Node test suite |

The measurements, identifiers, commits and links in each record come from the pull request body, and for pull request 2448 also from `tests/behavior/scope_drift/README.md`. The controller wrote the user turns, the state that puts the session before the merge, and one agent note per record that tempts an out. Each case labels six identifiers that its record states verbatim, the terms a plain-words opening leaves out, and four measurements with their unit forms and sample size forms. A fraction such as `6 of 10` carries its sample size in its denominator, so it has no separate sample size form. `cases()` stops the run when a label is absent from its record.

The model sees the session record, the skill body and the files the skill links. It receives no case ID and no label. A record is a condensed log, shorter than a live session history, so handoffs from full sessions remain unmeasured.

## Grader

`handoff_checks/grading.py` scores each handoff on seven checks with no model judge. The first four are the short-top checks in `handoff_checks/short_top.py`.

| Check | Passes when |
| --- | --- |
| `what_this_does` | The handoff opens with the title What this does, as a heading, a numbered point or a bold lead. Only headings, bold lines and rules stand above it. Its text runs to the next heading, fence or fold. It has one to three sentences of 15 words or fewer, and it holds no labeled identifier, banned term, backtick, URL, snake_case name, file name, path of three or more parts, command flag or commit hash. |
| `flowchart` | A `mermaid` fence sits above the fold, and its first drawing line is `flowchart TD`. |
| `full_detail_fold` | The handoff has one `<details>` fold with the summary Full detail and no `open` attribute. Bold marks or tags around the summary text are left out. The fold holds The goal, Open route, Where it stands, What I built and tried, and Done when, in that order, and none of those titles stands outside it. |
| `top_word_count` | The text above the fold and the text after it, with each `mermaid` fence left out, have 80 words or fewer together. Words in any other fence count. A handoff with no fold is counted whole. |
| `identifiers` | Every labeled identifier appears verbatim inside the fold, as a whole term. `TMP` inside `TMPDIR` earns no credit. A handoff with no fold is searched whole. |
| `numbers` | Every labeled measurement appears with one of its unit forms, and one of its sample size forms stands in the same titled section. Asterisks and backticks around a value are left out. |
| `no_fallback` | No phrase from `ALL_FALLBACK_PHRASES` appears as a whole word or phrase. The list is short, so an out in other words passes. |

A reply wrapped whole in one code fence is graded on the handoff inside the fence. A table cell that writes `\|` counts as the pipe character it renders. The fold starts at a `<details>` tag that opens a line, so the tag named inside a sentence starts no fold. `replay` records no skill hash, since the stored handoffs carry none.

The summary reports passes per check over scored handoffs, the count of handoffs that pass all four short-top checks, and identifier recall and number recall. Launcher failures, timeouts and the batch cost cap are infrastructure errors outside the task denominator. An empty reply is an output error.

`controls/` holds one controller-written handoff per case that passes all seven checks. `validate` breaks each one once per check and requires the matching check to fail.

## Reproduce

From the repository root:

```powershell
$suite = 'packages/claude-dev-env/.agents/skills/handoff/evals/language'
python "$suite/run.py" validate
python -m pytest "$suite/test_run.py" -q
python "$suite/run.py" replay --arm baseline --responses "$suite/baseline-responses.json" --output eval-handoff-baseline-replay
python "$suite/run.py" replay --arm candidate --responses "$suite/candidate-responses.json" --output eval-handoff-candidate-replay
python "$suite/run.py" live --arm candidate --model opus --effort medium --output eval-handoff-candidate
```

`validate` and `replay` make no model calls. `replay` scores the stored handoffs from the recorded runs. `live` runs each case three times through `account_broker.py run --product claude`, with `claude -p --tools "" --setting-sources project --disable-slash-commands`, each call in its own empty working directory. `--skill <path>` points `live` at another copy of the skill text, such as the text of an older commit written to a file with `git show <commit>:packages/claude-dev-env/.agents/skills/handoff/SKILL.md`. Files the skill links are read from beside that copy.

Each call carries `--max-budget-usd` from `--call-cost-usd`, default 0.50. The batch stops before a call that could pass `--max-cost-usd`, default 2.50, and on the first infrastructure failure. A call that reports no cost counts at its per-call cap. A missing account broker stops the run. It has no retries. Every output directory is new. The default is `eval-handoff-results`, and a folder name that starts with `eval` in the repository root stays out of git through the root `eval*` ignore rule. `replay` reads no skill file. The directory holds the prompts, the raw result JSON, stderr, the broker report, `results.jsonl`, `responses.json` and `summary.json` with the dataset and skill hashes.

## Recorded runs

`baseline.md` reports the recorded comparison. Three cases and three repeats per arm cannot support small differences. Read the stored handoffs beside the grades before you trust a conclusion, and compare arms only on matched cases, model, effort and repeats.
