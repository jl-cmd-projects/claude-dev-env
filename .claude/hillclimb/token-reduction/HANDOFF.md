## What this does

Every session I start uses far fewer tokens for the same work. The first 35 measurement runs are saved, and all passed. Next come the runs that test three token-saving setups.

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[35 starting runs saved, all passed] --> C[Fix the false wait in the account switcher]
  C --> D[Run a token-saving setup 35 times]
  D --> E{Saving bigger than normal run-to-run change?}
  E -- no --> F[Drop it and try the next idea]
  F --> D
  E -- yes --> G[Turn it on by default in every app]
  G --> H{Same proof in every app I use?}
  H -- no --> D
  H -- yes --> I[I review the results table]
  classDef step fill:#dbeafe,color:#1e3a8a
  classDef ask fill:#ede9fe,color:#4c1d95
  classDef done fill:#dcfce7,color:#14532d
  class A,C,D,F,G step
  class E,H ask
  class I done
```

<details><summary>Full detail</summary>

## The goal

Discipline: LLM evaluation engineering, token-usage benchmarking of agent harnesses.

Reduce cumulative input tokens (uncached input + cache write + cache read) per graded task by a factor of 100, per harness, with the measured factor reported for each of: Claude desktop, Claude web, Claude Code, Codex, ChatGPT, Antigravity. A harness below 100x ships with its measured factor. Output tokens are reported beside input.

Invariants:

- Fixed model and reasoning effort. Every arm and the shipped state run `claude-fable-5-2` at effort `high` on Claude harnesses. A change of model or effort is never an intervention.
- Non-inferior task success. A treatment loses at most 1 pass pooled and at most 1 pass on any task (`ALLOWED_PASS_LOSS = 1`).
- Telemetry-only measurement, integrity mode `development`. Every token count is derived by `extract_usage.py` from harness usage telemetry. `trials.jsonl`, `usage_records/`, `run_logs/`, `fixture_hashes/`, `results.md` and `comparisons.md` are written only by `run_trials.py`, `build_table.py --write` and `compare_arms.py --write`.
- Pre-registration. The commit that holds a harness's tasks, ground truth and decision rule is an ancestor of that harness's first trial record.
- Sample size. At least 5 tasks and 5 trials per task per arm (`MINIMUM_TRIALS_PER_TASK_PER_ARM = 5`). The Claude Code set has 7 tasks.
- Effect above the noise floor. A shipped effect exceeds the baseline arm's run-total range.
- Default-on, zero configuration. The saving holds in a fresh session with no setup step.
- Single source. One instruction source in this repository, one adapter per harness, the same text in each hosted surface's custom instructions.
- Everything committed. Tasks, ground truth, raw usage records, scripts and tables are in this repository. This repository is public: no session id, account name, email address, machine name or user-folder path in any committed file.
- Gates. A milestone closes when a fresh Critic, a fresh Challenger and a fresh Auditor each pass its final state. A Success Auditor then checks AC1 to AC8 end to end.
- Team shape. Workers are parallel subagents on Opus at medium effort, orchestrated with workflows. No step waits on me. Briefs to agents use this discipline's terms; messages to me use plain words.

Acceptance criteria and their state on `main`:

| id | criterion | state |
| --- | --- | --- |
| AC1 | Fixed eval set per harness, ground truth pre-registered, 5 trials per task per arm | Claude Code: 7 tasks, baseline arm complete. Five other harnesses: nothing exists |
| AC2 | Results table rebuilt from telemetry by a committed script | Claude Code: `build_table.py --check` exits 0. Other harnesses: no extractor |
| AC3 | Effect larger than baseline run-to-run range | Rule implemented in `comparison_support/decision.py`. No treatment trial exists. `comparisons.md` does not exist |
| AC4 | Ship or drop decision for every hypothesis | Not started |
| AC5 | Zero-configuration proof in a fresh session | Not started |
| AC6 | Model and effort unchanged | Enforced for Claude Code by `arms.json`, the runner and the table builder |
| AC7 | Single instruction source with an adapter per harness | Not started. No adapter exists |
| AC8 | My review of the table | Not started |

Hypotheses that need a ship or drop decision:

- Reduced tool schema: arm `reduced-tool-schema` (`--tools Read,Edit,Write,Glob,Grep,Bash`), built, 0 trials.
- Connector gating: arm `no-mcp-servers` (`--mcp-config` with `{"mcpServers": {}}` plus `--strict-mcp-config`), built, 0 trials.
- Both combined: arm `reduced-tools-no-mcp`, built, 0 trials.
- Context compaction: no arm.
- Request-count reduction: no arm. At a constant request count the static-prefix ceiling is about 12x, so 100x requires fewer requests per task.
- Output-hygiene instructions: one uncommitted pilot, n=3 trials per arm, 12 graded answers per arm, baseline mean 73,221 tokens against treatment mean 100,416 tokens (+37%), success 12/12 in both arms. No committed arm.

## Open route

Reach the goal any way that works. Use the world as your oyster. Rebuild, replace or question anything I built: the eval set, the runner, the decision rule, the arms, the account broker path. What I built is a starting point.

## Where it stands

Baseline arm of harness `claude-code`, 7 tasks by 5 trials, n=35, Windows 11, Claude Code `2.1.337`, Python 3.13.16, order seed 20261205, run 2026-12-05 17:01 to 17:46 UTC. Records are on `main`, merged in [pull request 2622](https://github.com/jl-cmd-projects/claude-dev-env/pull/2622): `usage_records/claude-code/baseline/<task>/t<k>.jsonl`, `run_logs/claude-code/baseline.jsonl`, `trials.jsonl`.

`results.md` row, verbatim:

`| claude-code | baseline | claude-fable-5-2 | high | 7 | 35 | 6.6 | 65,322 | 13 | 48,331 | 460,966 | 509,311 | 354,026 to 758,254 | 440 (partial) | 35/35 |`

- Task success: 35 of 35 graded `pass`, every `terminal_subtype` is `success`.
- Cumulative input: mean 509,311 tokens per trial (n=35), range 354,026 to 758,254. Cache read is 90.5% of it.
- Requests: 231 across 35 trials, mean 6.6 per trial. Initial context length: mean 65,322 tokens.
- Static prefix share, derived from the two lines above: 65,322 tokens x 231 requests = 15,089,382 of 17,825,874 cumulative input tokens, 84.6%.
- Run totals (run k = sum of trial k over the 7 tasks), in tokens: 3,754,763; 3,524,081; 3,593,054; 3,285,581; 3,668,395. Mean 3,565,175.
- Noise floor: baseline run-total range = 3,754,763 - 3,285,581 = 469,182 tokens, 13.2% of the mean run total. A treatment is `ship-eligible` when its pooled difference (sum of per-task baseline means minus sum of per-task treatment means) exceeds 469,182 tokens.

Per-task cumulative input, tokens, n=5 each:

| task | kind | mean | min | max |
| --- | --- | ---: | ---: | ---: |
| `count-limit-failures` | answer | 459,629 | 357,409 | 639,453 |
| `find-most-failed-merchant` | answer | 363,517 | 354,026 | 371,406 |
| `resolve-retry-budget` | answer | 548,302 | 450,816 | 758,254 |
| `trace-file-writer` | answer | 536,813 | 478,287 | 575,098 |
| `fix-chargeback-parsing` | edit | 491,462 | 464,132 | 584,405 |
| `fix-rounding-default` | edit | 672,500 | 653,396 | 728,314 |
| `fix-window-off-by-one` | edit | 492,952 | 451,668 | 548,130 |

Weaknesses in these measurements, by failure mode:

- Right-censored output tokens. `extract_usage.py` reads the stream's per-message usage snapshot, which precedes the final count. Smoke trial `count-limit-failures` t1: 242 output tokens in records against 2,276 in `result.modelUsage`. Every baseline row has `output_tokens_final: false` and the table marks output `(partial)`. Input counts reconcile exactly with `result.modelUsage`.
- Account confound in one trial. 34 trials carry `account_digest` `0d6e4079e367`; `fix-chargeback-parsing` t5 carries `dc814dd1fe68`. The broker sets `CLAUDE_CONFIG_DIR` per account, and the baseline arm loads user-level setting sources from that home. That trial's `first_request_context_length` is 65,472 tokens; the other 34 span 65,295 to 65,335. No code reads `account_digest` or refuses a mixed arm.
- Small noise-floor sample. The run-total range rests on 5 run totals.
- Single host, single day, single Claude Code version.
- Brief-era figures are n=1 observations of one Claude desktop session, 58 requests: 11,937,963 cumulative input tokens, 97.2% cache read, context growth from 92,147 to 297,906 tokens. One uncommitted pilot on 4 retrieval questions (n=1 full tools, n=2 restricted tools): initial context 60,779 to 17,383 tokens, cumulative input 407,961 to a mean of 172,503 tokens (2.4x) at 4 of 4 success.

## What I built and tried

Repository `jl-cmd-projects/claude-dev-env`, eval root `.claude/hillclimb/token-reduction/`. `main` is at `02a9cf1e66e3`.

Pull requests, all base `main`:

- [2605](https://github.com/jl-cmd-projects/claude-dev-env/pull/2605), merged as `3fefea9ee80a`: `extract_usage.py`, `build_table.py --write/--check`, `trials.jsonl`, `usage_records/`, `results.md`. Three gate rounds passed.
- [2611](https://github.com/jl-cmd-projects/claude-dev-env/pull/2611), merged as `90209224cb06`: `tasks.json` (4 answer tasks, 3 edit tasks on fixture project `ledgerflow`), `grade.py`, `run_trials.py`, `trial_support/`. Gate round 1 found two grader bypasses (an edit task passed when the session edited the check file and left the defect; a turn-capped trial was discarded where the protocol grades it `fail`). Both closed. Round 2 found table-counting edge cases.
- [2612](https://github.com/jl-cmd-projects/claude-dev-env/pull/2612), merged as `6664eb7467c9`: the table-counting edge cases.
- [2614](https://github.com/jl-cmd-projects/claude-dev-env/pull/2614), merged as `dc31753c5f7a`, head `20ba3c7c4821`: Windows portability. `msvcrt` lock restores the descriptor position, the grader accepts `sys.executable` ahead of its metacharacter screen, the clean-room overlay removes read-only trees, status output escapes characters outside cp1252.
- [2620](https://github.com/jl-cmd-projects/claude-dev-env/pull/2620), merged as `169ac56a6d43`: arms `reduced-tool-schema`, `no-mcp-servers`, `reduced-tools-no-mcp` in `arms.json`, `run_trials.py --interleave`, `compare_arms.py --write/--check`, `comparison_support/`. One gate round found three faults: two interleaved arms wrote one log file; `--check` missed a one-token change in a record; the first decision rule rejected a 50% saving in about 97 of 100 simulated comparisons. All three closed with tests. The fixes have had no gate round.
- [2622](https://github.com/jl-cmd-projects/claude-dev-env/pull/2622), merged as `02a9cf1e66e3` through the merge queue: the 35 baseline trial records and the rebuilt `results.md`. `build_table.py --check` exits 0 and `python -m pytest -q -p no:cacheprovider .` prints `673 passed` on Linux at that commit. No gate round has run on the records.
- This file is the only change in its own pull request, head branch `claude/project-thread-5krz8j`.

No other remote branch changes the eval root or `account_broker*`. Branch `claude/project-thread-gjjwgn` is deleted on the remote.

Decision rule in `comparison_support/decision.py`, first match wins: `insufficient-data` (a task under 5 trials in either arm, unequal baseline trial counts, or `output_tokens_final` differing between arms); `inferior-success`; `ship-eligible` (pooled difference above the baseline run-total range); `no-effect`. The per-task range, separation and exact Mann-Whitney p are reported and never change the verdict. CI runs pytest on the eval root and `build_table.py --check`; it does not run `compare_arms.py --check`.

Host state on my PC:

- Source clone: `C:\dev\Projects\LLM Plugins\claude-dev-env`. Worktree `C:\dev\token-reduction-run`, detached at `20ba3c7c4821`, which predates pull request 2620 and has no `compare_arms.py`.
- That worktree holds the same 38 record files uncommitted. They are byte-identical to the files on `main`: SHA-256 `10b9efc25e53cae1584a57f0f30985bf11b2518d4d2e01a8a73e80614216663e` over `trials.jsonl` followed by the sorted files of `usage_records/claude-code`, `run_logs` and `fixture_hashes`. Its `results.md` is not rebuilt.
- No trial process is running. The last runner exit, at 17:46:24 UTC, printed `trials: 1 written, 34 skipped, 0 failed`.
- Fixture hash in `fixture_hashes/claude-code.sha256` is `f8df58de2ca2a820488c59e88b992d6bd816d052a1f70b8375278d10ce647985`, equal to the fixture on `main`. `run_trials.py --arm baseline --trials 5 --dry-run` on `main` with these records plans all 35 as `skip`.

Things that broke, by failure mode:

- False-positive quota wait in the account broker, root cause not established. Three consecutive runner invocations between 17:37 and 17:39 UTC each printed `missing fix-chargeback-parsing t5: broker-wait: account broker exited 3; stream no-usable-requests: the stream holds no assistant requests`. The fourth, at 17:45 UTC, completed the trial on a second account. Exit 3 is `WAIT_EXIT_CODE` in `packages/claude-dev-env/scripts/dev_env_scripts_constants/account_broker_constants.py`. The broker reports for the three failures were never read. They are at `%TEMP%\token-reduction-run-ib1n3gnh`, `%TEMP%\token-reduction-run-3q1lwa8a` and `%TEMP%\token-reduction-run-9sr1duy7`, in `baseline-fix-chargeback-parsing-t5.broker-report.json`, fields `final_decision.action`, `final_decision.reason`, `final_decision.resets_at`, `final_decision.meter_unread`, and `events` of type `attempt` with `status`. Broker state is `%USERPROFILE%\.claude\account-broker\state.json`, keys `meters`, `spent`, `affinity`.
- Candidate defect D1, from static reading with no host observation yet: meter-read rate limiting treated as exhausted quota. The meter cache in `account_broker_support.py` is fresh for 60 s, shorter than one trial, so each of 35 launches probes every roster account up to `METER_READ_ATTEMPTS = 3` times. An HTTP 429 sets `retry_at`; an account with meters `None` is never chosen by `_choose_claude`; `_wait_decision` then returns a wait with reason `no account meter could be read (...)`. Confirming observation: non-empty `meter_unread` and `HTTP Error 429` in the report's reason.
- Candidate defect D2, from static reading with no host observation yet: over-broad usage-limit signature match. On a non-zero `claude` exit the broker scans all of stdout plus stderr, which here is the whole stream-json transcript, for `hit your session limit`, `usage limit reached`, `out of usage`, `usage quota exceeded`. A match marks the account `spent` and re-runs the session on the next account, which doubles token spend and drops the first attempt from the stream. An `error_max_turns` exit at 60 turns is non-zero. Confirming observation: an `attempt` event with status `usage_limited`.
- Ambiguous exit status D3: broker exit 4 means both "every account failed sign-in" and `advisor_blocked`, and the runner labels both `nonzero-exit`.
- The runner has no retry and no backoff: `run_trials.py` runs each missing trial once per invocation and labels broker exit 3 `broker-wait`. The "retries" and the 10-minute wait came from the operating agent's wrapper.
- `run_trials.py --direct` launches the resolved `claude` with the same argv and no broker, and records `account_digest` as `direct`. No baseline trial used it.
- Three test-only faults on Windows, measured before pull request 2620 on head `20ba3c7c4821`: `3 failed, 575 passed in 48.41s`. `test_grade.py::test_interpreter_path_with_windows_characters_is_accepted` raises `FileExistsError: [WinError 183] Cannot create a file when that file already exists: 'C:\\Python313'`. `token_table_support\tests\test_console.py::test_cp1252_stdout_escapes_a_character_outside_the_code_page` fails on `assert b'caf\xe9 \\u2713\r\n' == b'caf\xe9 \\u2713\n'`, newline translation in the test's own stream. `trial_support\tests\test_manifest.py::test_text_descriptor_emulation_exposes_a_manifest_opened_without_the_binary_flag` fails at `test_manifest.py:164`. None is on a path a trial exercises. The committed records contain no carriage return.
- The 673-test suite on `main` has not run on Windows. Eight test functions create symbolic links with no skip guard, in `test_build_table.py`, `test_compare_arms.py`, `token_table_support/tests/test_records.py`, `trial_support/tests/test_fixture_tree.py` and `grade_support/tests/test_clean_room.py`.
- Host contention: at the first attempt the host was at 100% CPU with Docker as the top consumer, and the local pytest load gate deferred the suite.
- Fixture omission, closed in 2611: the ignore rule `*.log` kept `fixture/logs/dispatch.log` (2,400 lines) out of the first commits. Trials before commit `7d3ff8a1d3d6` were discarded.
- Secret-scanner false positive, closed in 2611: provenance field `account_key` renamed `account_digest`.
- Headless `claude -p` fails with an API error inside a cloud project container, so no trial has run anywhere but my PC.

Gate rounds owed: a second round on milestone 2's final state, a first round on the fixes in pull request 2620, and a first round on the baseline records.

## Done when

- The cause of broker exit 3 for `fix-chargeback-parsing` t5 is named from the three broker reports, fixed in `packages/claude-dev-env/scripts/` with a regression test that pins it, and merged.
- A brokered 35-trial arm completes on my PC with zero `broker-wait` discards.
- The baseline arm and every treatment arm it is compared with carry one `account_digest`, with `fix-chargeback-parsing` t5 re-collected through the runner under that digest.
- Arms `reduced-tool-schema`, `no-mcp-servers` and `reduced-tools-no-mcp` each hold 35 graded trials, and `comparisons.md` on `main` holds a verdict for each against the baseline; `compare_arms.py --check` exits 0 and runs in CI.
- Arms for context compaction and for request-count reduction exist, each with 35 graded trials and a verdict.
- Every hypothesis listed under The goal has a recorded ship or drop decision that cites its `comparisons.md` section.
- The eval suite passes on Windows: `python -m pytest -q -p no:cacheprovider .` in the eval root reports 0 failed.
- Codex, ChatGPT, Antigravity, Claude desktop and Claude web each have a pre-registered eval set, a telemetry extractor, and baseline and treatment rows in `results.md`.
- Every `ship-eligible` treatment is on by default from the single instruction source, with one adapter per harness, and a fresh session on each harness reproduces the saving with no setup.
- `results.md` reports the measured reduction factor per harness against the 100x target, at unchanged model and effort.
- A fresh Critic, Challenger and Auditor pass each milestone's final state, and a Success Auditor passes AC1 to AC8.
- I have reviewed the results table.

</details>
