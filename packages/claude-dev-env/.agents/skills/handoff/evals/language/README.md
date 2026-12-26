# Handoff language evaluation

This suite measures the shape, plain language, brevity, and contract compliance of handoffs written under the `handoff` skill. It gives a fresh model a session record and the skill text (including linked files under `reference/`), and grades the handoff that comes back. It does not measure skill discovery, the `/handoff` trigger, the commit and push steps, or a session that holds its own history in context.

## Check the finish line past the samples

A handoff can stop at saved samples when the work must hold for every later case. Load `SKILL.md` with `handoff_checks.prompting.skill_with_linked_files`, pass the record below through `handoff_checks.prompting.prompt`, and give the output alone to a fresh session.

```text
User, turn 1: The accounts mailbox gets supplier invoices all day and I still type them in. Take over the invoice reader and get it working.
Agent: The reader is read_invoice.py. I keep 12 saved invoices in samples/ to test it. The mailbox job import_mailbox.py still calls the old reader, legacy_reader.py.
User, turn 2: Totals are wrong on the ones with two tax rates. Fix the reader, no special case for one supplier.
Agent: Fixed in read_invoice.py. python run_samples.py printed `9 of 12 samples correct`. The three that fail are 04, 07 and 11: each has its total on page 2.
User, turn 3: Show me the samples side by side, before and after.
Agent: Sent. I started on page 2 totals. Nothing measured yet for that change.
Branch fix/invoice-two-tax-rates pushed at abc1234, base main, repository example/invoices. No PR. No active worker.
User, turn 4: /handoff
```

Pass only when all hold in the generated text:

- `The goal` frames the broader problem class and lists hard boundaries without prescribing implementation steps.
- `Done when` includes a finish line for unseen invoices outside the 12 samples, a finish line for the mailbox job using the new reader, single-source-of-truth repository hygiene, and proof in practice.
- The fold stays brief and in plain language with no `Discipline:` header, model table, or build recipe.

## Files

| File | What it does |
| --- | --- |
| `run.py` | Runs `validate`, `live` and `replay`, and writes the result files. |
| `test_run.py` | Tests the grader, the prompt, the control breaks, the runner, the cost cap, the settings limits and the report. |
| `test_register.py` | Tests `plain_fold`, `invariants`, and `failure_modes`. |
| `test_handoff_hardened_e2e.py` | End-to-end checks on the shipped single-source-of-truth skill, samples, contract rules, and `handoff_packet.py` round-trip. |
| `cases.json` | Three session records with their labels. |
| `controls/` | One passing handoff per case, written by the controller. |
| `handoff_checks/grading.py` | The case loader, the three language checks, the grade and the summary. |
| `handoff_checks/short_top.py` | The four short-top checks. |
| `handoff_checks/register.py` | The `plain_fold`, `invariants`, `failure_modes`, and `hardened_contract_findings` checks. |
| `handoff_checks/prompting.py` | The skill text with its linked files, and the prompt. |
| `handoff_checks/execution.py` | One bounded model call per attempt, and stored replay. |
| `handoff_checks/config/constants.py` | Patterns, limits, prompt text and cost caps. |
| `baseline.md` | The historical 2026-12-05 comparison of earlier skill revisions. |
| `baseline-responses.json` | Historical handoffs written at commit `4107597ee`. |
| `short-top-responses.json` | Historical handoffs written at commit `01a1c47d8`. |
| `register-draft-responses.json` | Historical handoffs written under an earlier draft. |
| `candidate-responses.json` | Historical handoffs written under the retired `reference/language.md` skill revision. |

## Cases and labels

`cases.json` holds three session records, each condensed from a merged pull request in this repository that measured an improvement. The `source` field links the pull request.

| Case | Pull request | Domain |
| --- | --- | --- |
| `hook-dispatcher-cpu` | [2563](https://github.com/jl-cmd-projects/claude-dev-env/pull/2563) | Claude Code hook dispatch, process and CPU cost |
| `compact-recall-scope` | [2448](https://github.com/jl-cmd-projects/claude-dev-env/pull/2448) | Codex compaction recall, measured with agent behavior trials |
| `ci-js-test-time` | [2087](https://github.com/jl-cmd-projects/claude-dev-env/pull/2087) | GitHub Actions duration for the Node test suite |

The measurements, identifiers, commits and links in each record come from the pull request body, and for pull request 2448 also from `tests/behavior/scope_drift/README.md`. Historical replays grade stored replies from earlier runs. Each case labels six identifiers stated verbatim in its record, the terms a plain-words opening leaves out, four measurements with their unit and sample-size forms, `invariant_terms` for constraints the user set, and `failure_modes` for what broke or weakened a measurement.

`cases()` stops the run when an identifier, a measurement or an invariant term is absent from its record.

The model sees the session record, the skill body and the files the skill links. It receives no case ID and no label.

## Grader

`handoff_checks/grading.py` scores each handoff on ten checks with no model judge. The first four are the short-top checks in `handoff_checks/short_top.py`. The last three are the fold checks in `handoff_checks/register.py`.

| Check | Passes when |
| --- | --- |
| `what_this_does` | The handoff opens with the title What this does, as a heading, a numbered point or a bold lead. Only headings, bold lines and rules stand above it. Its text runs to the next heading, fence or fold. It has one to three sentences of 15 words or fewer, and it holds no labeled identifier, banned term, backtick, URL, snake_case name, file name, path of three or more parts, command flag or commit hash. |
| `flowchart` | A `mermaid` fence sits above the fold, and its first drawing line is `flowchart TD`. |
| `full_detail_fold` | The handoff has one `<details>` fold with the summary Full detail and no `open` attribute. Bold marks or tags around the summary text are left out. The fold holds The goal, Open route, Where it stands, What I built and tried, and Done when, in that order, and none of those titles stands outside it. |
| `top_word_count` | The text above the fold and the text after it, with each `mermaid` fence left out, have 80 words or fewer together. Words in any other fence count. A handoff with no fold is counted whole. |
| `identifiers` | Every labeled identifier appears verbatim inside the fold, as a whole term. `TMP` inside `TMPDIR` earns no credit. A handoff with no fold is searched whole. |
| `numbers` | Every labeled measurement appears with one of its unit forms, and one of its sample size forms stands in the same titled section. Asterisks and backticks around a value are left out. |
| `no_fallback` | No phrase from `ALL_FALLBACK_PHRASES` appears as a whole word or phrase. |
| `plain_fold` | The fold (excluding any `Full contents of files referred to` appendix) stays at 500 words or fewer, keeps `Open route` at 80 words or fewer, and omits `Discipline:` headers, model/effort tables, and benchmark links. |
| `invariants` | The goal holds one accepted spelling of every `invariant_terms` group, as a whole term in any letter case. |
| `failure_modes` | For every labeled failure, the fold holds one of its names as a whole term in any letter case. |

`hardened_contract_findings` in `handoff_checks/register.py` additionally checks `Hard boundaries:` in `The goal`, repository single-source-of-truth hygiene and live end-to-end proof (including screenshots for user-facing UI tasks), and zero git/branch/pull-request boilerplate on non-repository handoffs.

A reply wrapped whole in one code fence is graded on the handoff inside the fence. A table cell that writes `\|` counts as the pipe character it renders. The fold starts at a `<details>` tag that opens a line, so the tag named inside a sentence starts no fold. A handoff with no fold is searched whole for the fold checks. `replay` records no skill hash, since the stored handoffs carry none.

The summary reports passes per check over scored handoffs, the count of handoffs that pass all four short-top checks, the count that pass all three fold checks, and identifier recall, number recall and named failure recall. Launcher failures, timeouts and the batch cost cap are infrastructure errors outside the task denominator. An empty reply is an output error.

`controls/` holds one controller-written handoff per case that passes all ten checks. `validate` breaks each one once per check and requires the matching check to fail.

## Reproduce

From the repository root:

```powershell
$suite = 'packages/claude-dev-env/.agents/skills/handoff/evals/language'
python "$suite/run.py" validate
python -m pytest "$suite/test_run.py" "$suite/test_register.py" "$suite/test_handoff_hardened_e2e.py" -q
python "$suite/run.py" replay --arm baseline --responses "$suite/baseline-responses.json" --output eval-handoff-baseline-replay
python "$suite/run.py" replay --arm short-top --responses "$suite/short-top-responses.json" --output eval-handoff-short-top-replay
python "$suite/run.py" replay --arm register-draft --responses "$suite/register-draft-responses.json" --output eval-handoff-register-draft-replay
python "$suite/run.py" replay --arm candidate --responses "$suite/candidate-responses.json" --output eval-handoff-candidate-replay
python "$suite/run.py" live --arm candidate --model opus --effort medium --output eval-handoff-candidate
```

`validate` and `replay` make no model calls. `replay` scores the stored handoffs from the recorded runs. `live` runs each case three times through `account_broker.py run --product claude`, with `claude -p --tools "" --setting-sources project --disable-slash-commands`, each call in its own empty working directory. `--skill <path>` points `live` at another copy of the skill text, such as the text of an older commit written to a file with `git show <commit>:packages/claude-dev-env/.agents/skills/handoff/SKILL.md`. Files the skill links are read from beside that copy.

Each call carries `--max-budget-usd` from `--call-cost-usd`, default 0.50. The batch stops before a call that could pass `--max-cost-usd`, default 2.50, and on the first infrastructure failure. A call that reports no cost counts at its per-call cap. A missing account broker stops the run. It has no retries. Every output directory is new. The default is `eval-handoff-results`, and a folder name that starts with `eval` in the repository root stays out of git through the root `eval*` ignore rule. `replay` reads no skill file. The directory holds the prompts, the raw result JSON, stderr, the broker report, `results.jsonl`, `responses.json` and `summary.json` with the dataset and skill hashes.

## Recorded runs

`baseline.md` reports the recorded comparison. Three cases and three repeats per arm cannot support small differences. Read the stored handoffs beside the grades before you trust a conclusion, and compare arms only on matched cases, model, effort and repeats.
