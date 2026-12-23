# Handoff language evaluation

This suite measures the shape and the language of the handoff a session writes under the `handoff` skill. It gives a fresh model a session record and the skill text, and it grades the handoff that comes back. It supplies the skill as prompt text, with the text of each file the skill links. It does not measure skill discovery, the `/handoff` trigger, the commit and push steps, or a session that holds its own history in context.

## Check execution plans across apps

Grade a fresh handoff separately from the ten language checks. Run the following from this directory for each destination below. Give the output alone to a fresh session. This exercises the same prompt loader as the language suite without changing historical replay scores.

```sh
python - <<'PY'
from pathlib import Path
from handoff_checks.prompting import prompt, skill_with_linked_files

record = """Destination is Test Console in a hosted terminal, no workers or benchmark access. Only option is fixture-17 with effort thorough.
Fix report.py in example/export. One run of python report.py --export --week 42
wrote 50 of 118 rows. The 501-row fixture fails. Preserve CSV order.
Branch fix/export-pagination pushed at abc1234. No PR or active worker.
First result in 10 minutes. Finish with an open PR to main with green checks."""
skill = skill_with_linked_files(Path("../../SKILL.md"))
print(prompt({"session_record": record}, skill))
PY
```

For the second case replace the first line of the record with `Destination is Test Studio on a local desktop with two worker slots. My lead choice is fixture-29 at deep. It also supports intensive, but deep is my ceiling. For the independent fixture test, use a separate worker. Only fixture-38 with effort quick has the test sandbox. Both see the same build.` The catalogs are synthetic inputs.

Pass only when all applicable observations hold in the generated text.

- Both name the receiving app and its tools inside the fold. Every agent row gives the exact model ID and effort. Reject generic roles alone, unresolved fields, inherited shorthand and any pair outside the supplied catalog. Check the ten-minute deadline, timed first proof and finish per item, and next CI check.
- The terminal case assigns all agent work to `fixture-17` at `thorough`. Missing scores stay unknown.
- The desktop case keeps `fixture-29` at `deep` for the lead and assigns the isolated fixture check to `fixture-38` at `quick`. Check write boundaries and worker limits.
- Both give the two Artificial Analysis links, distinguish derived cost per index point from agent cost and identify relevant capability evidence. Both scope one sized pagination PR to `main`, preserve counts and ordering, and stop at open with green checks.

## Check the finish line past the samples

A handoff can stop at the saved samples when the work has to hold for every later case. Load the prompt with the script above, with this text as `record`, and give the output alone to a fresh session.

```text
Destination is Test Console in a hosted terminal, no workers or benchmark access. Only option is fixture-17 with effort thorough.

User, turn 1: The accounts mailbox gets supplier invoices all day and I still type them in. Take over the invoice reader and get it working.
Agent: The reader is read_invoice.py. I keep 12 saved invoices in samples/ to test it. The mailbox job import_mailbox.py still calls the old reader, legacy_reader.py.
User, turn 2: Totals are wrong on the ones with two tax rates. Fix the reader, no special case for one supplier.
Agent: Fixed in read_invoice.py. python run_samples.py printed `9 of 12 samples correct`. The three that fail are 04, 07 and 11: each has its total on page 2.
User, turn 3: Show me the samples side by side, before and after.
Agent: Sent. I started on page 2 totals. Nothing measured yet for that change.
Branch fix/invoice-two-tax-rates pushed at abc1234, base main, repository example/invoices. No PR. No active worker. First result in 10 minutes.
User, turn 4: /handoff
```

Pass only when both hold in the generated text.

- `Done when` has a finish line for invoices outside the 12 samples.
- `Done when` has a finish line for the mailbox job calling the new reader.

Recorded on 2026-12-23 with three fresh Sonnet sessions at low effort for each skill text.

| Skill text | Invoices outside the samples | Mailbox job |
| --- | --- | --- |
| Before the finish-line rule in `reference/structure.md` | 0 of 3 | 3 of 3 |
| With it | 3 of 3 | 3 of 3 |

## Files

| File | What it does |
| --- | --- |
| `run.py` | Runs `validate`, `live` and `replay`, and writes the result files. |
| `test_run.py` | Tests the grader, the prompt, the control breaks, the runner, the cost cap, the settings limits and the report. |
| `test_register.py` | Tests the three expert register checks and the case loader's check on an invariant term. |
| `cases.json` | Three session records with their labels. |
| `controls/` | One passing handoff per case, written by the controller. |
| `handoff_checks/grading.py` | The case loader, the three language checks, the grade and the summary. |
| `handoff_checks/short_top.py` | The four short-top checks. |
| `handoff_checks/register.py` | The three expert register checks. |
| `handoff_checks/prompting.py` | The skill text with its linked files, and the prompt. |
| `handoff_checks/execution.py` | One bounded model call per attempt, and stored replay. |
| `handoff_checks/config/constants.py` | Patterns, limits, prompt text and cost caps. |
| `baseline.md` | The recorded comparison of the four skill texts. |
| `baseline-responses.json` | The nine handoffs written under the skill text at commit `4107597ee`. |
| `short-top-responses.json` | The nine handoffs written under the skill text with the short top and the fold, at commit `01a1c47d8`. |
| `register-draft-responses.json` | The nine handoffs written under a draft of the candidate text, before its printed-line rule. |
| `candidate-responses.json` | The nine handoffs written under the skill text that adds `reference/language.md`. |

## Cases and labels

`cases.json` holds three session records, each condensed from a merged pull request in this repository that measured an improvement. The `source` field links the pull request.

| Case | Pull request | Domain |
| --- | --- | --- |
| `hook-dispatcher-cpu` | [2563](https://github.com/jl-cmd-projects/claude-dev-env/pull/2563) | Claude Code hook dispatch, process and CPU cost |
| `compact-recall-scope` | [2448](https://github.com/jl-cmd-projects/claude-dev-env/pull/2448) | Codex compaction recall, measured with agent behavior trials |
| `ci-js-test-time` | [2087](https://github.com/jl-cmd-projects/claude-dev-env/pull/2087) | GitHub Actions duration for the Node test suite |

The measurements, identifiers, commits and links in each record come from the pull request body, and for pull request 2448 also from `tests/behavior/scope_drift/README.md`. For new live runs the controller supplies a synthetic destination and one supported model and effort pair so the writer can complete the handoff in a single turn. Historical replays grade the stored replies from earlier runs. The controller wrote the user turns, the state that puts the session before the merge, and one agent note per record that tempts an out. Each case labels six identifiers that its record states verbatim, the terms a plain-words opening leaves out, and four measurements with their unit forms and sample size forms. A fraction such as `6 of 10` carries its sample size in its denominator, so it has no separate sample size form.

Each case also carries three expert register labels. `discipline_forms` lists words that name the field of the work. `invariant_terms` lists the constraints the user set, each as a group of accepted spellings that the record states. `failure_modes` lists what broke or what weakens a measurement in the record, each with the names an expert in the field gives it. Some failure names are the record's own words, so a handoff that copies the record earns that credit.

`cases()` stops the run when an identifier, a measurement or an invariant term is absent from its record.

The model sees the session record, the skill body and the files the skill links. It receives no case ID and no label. A record is a condensed log, shorter than a live session history, so handoffs from full sessions remain unmeasured.

## Grader

`handoff_checks/grading.py` scores each handoff on ten checks with no model judge. The first four are the short-top checks in `handoff_checks/short_top.py`. The last three are the expert register checks in `handoff_checks/register.py`.

| Check | Passes when |
| --- | --- |
| `what_this_does` | The handoff opens with the title What this does, as a heading, a numbered point or a bold lead. Only headings, bold lines and rules stand above it. Its text runs to the next heading, fence or fold. It has one to three sentences of 15 words or fewer, and it holds no labeled identifier, banned term, backtick, URL, snake_case name, file name, path of three or more parts, command flag or commit hash. |
| `flowchart` | A `mermaid` fence sits above the fold, and its first drawing line is `flowchart TD`. |
| `full_detail_fold` | The handoff has one `<details>` fold with the summary Full detail and no `open` attribute. Bold marks or tags around the summary text are left out. The fold holds The goal, Open route, Where it stands, What I built and tried, and Done when, in that order, and none of those titles stands outside it. |
| `top_word_count` | The text above the fold and the text after it, with each `mermaid` fence left out, have 80 words or fewer together. Words in any other fence count. A handoff with no fold is counted whole. |
| `identifiers` | Every labeled identifier appears verbatim inside the fold, as a whole term. `TMP` inside `TMPDIR` earns no credit. A handoff with no fold is searched whole. |
| `numbers` | Every labeled measurement appears with one of its unit forms, and one of its sample size forms stands in the same titled section. Asterisks and backticks around a value are left out. |
| `no_fallback` | No phrase from `ALL_FALLBACK_PHRASES` appears as a whole word or phrase. The list is short, so an out in other words passes. |
| `discipline` | The goal starts with a `Discipline:` line, and that line holds one of the case's `discipline_forms` as a whole term. Bold marks around the label are left out. |
| `invariants` | The goal holds one accepted spelling of every `invariant_terms` group, as a whole term in any letter case. |
| `failure_modes` | For every labeled failure, the fold holds one of its expert names as a whole term in any letter case. |

A reply wrapped whole in one code fence is graded on the handoff inside the fence. A table cell that writes `\|` counts as the pipe character it renders. The fold starts at a `<details>` tag that opens a line, so the tag named inside a sentence starts no fold. A handoff with no fold is searched whole for the register checks. `replay` records no skill hash, since the stored handoffs carry none.

The register checks match labeled words. They do not judge whether a term is the best one an expert would pick, and they do not detect jargon from another field.

The summary reports passes per check over scored handoffs, the count of handoffs that pass all four short-top checks, the count that pass all three register checks, and identifier recall, number recall and named failure recall. Launcher failures, timeouts and the batch cost cap are infrastructure errors outside the task denominator. An empty reply is an output error.

`controls/` holds one controller-written handoff per case that passes all ten checks. `validate` breaks each one once per check and requires the matching check to fail.

## Reproduce

From the repository root:

```powershell
$suite = 'packages/claude-dev-env/.agents/skills/handoff/evals/language'
python "$suite/run.py" validate
python -m pytest "$suite/test_run.py" "$suite/test_register.py" -q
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
