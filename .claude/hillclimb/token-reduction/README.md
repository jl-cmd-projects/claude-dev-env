# Token reduction results

This folder holds the measurement base for the token reduction work: raw usage
records, the trial manifest, and the scripts that turn them into `results.md`.

## Add a trial and rebuild the table

Run every command from this folder.

1. Create the trial's folder, then reduce its transcript to usage records:

   ```
   mkdir -p usage_records/<harness>/<arm>/<task_id>
   python extract_usage.py <transcript.jsonl> --output usage_records/<harness>/<arm>/<task_id>/<trial_id>.jsonl
   ```

   The input is a Claude Code transcript or a
   `claude -p --output-format stream-json --verbose` stream. The extractor
   writes a record for each API request and copies token counts and the model
   name only.

   A records file the runner writes may end with `modelusage.<model>`
   aggregate records. Each one holds the billed totals of a model that ran
   auxiliary calls with no request in the stream. The table adds their tokens
   to every token sum and leaves them out of the request count and the
   `first request input (mean)` column. A file that holds only aggregate
   records is refused.

2. Add one row to `trials.jsonl` with these keys: `harness`, `arm`, `task_id`,
   `trial_id`, `model`, `reasoning_effort` (a string or `null`), `outcome`
   (`"pass"`, `"fail"` or `null`), `output_tokens_final` (`true` or `false`),
   and `usage_records`. The `usage_records` value is the path from step 1.
   Names use letters, digits, `.`, `_` and `-`.

3. Rebuild and verify:

   ```
   python build_table.py --write
   python build_table.py --check
   ```

`build_table.py --check` exits 0 when `results.md` matches the records, exits 1
with a diff when it differs, and exits 2 when an input is invalid.

`results.md` has one row per arm. Each row shows the arm's model-ladder step,
model and reasoning effort, so each step's arms show as their own rows. Rows
sort by harness, then step, then arm. Legacy arms come first and show `-` in
the `ladder step` column. The column layout lives in
`token_table_support/config/table_layout.py`, outside the files the grader
imports, so a table change leaves `grader_digest` as it is.

`input reduction vs step baseline` compares the arm with its own step's
baseline arm. It is the pooled factor that `compare_arms.py` reports for that
pair: the sum over tasks of the baseline's per-task mean cumulative input,
divided by the same sum for the arm. Above 1x the arm used less input than
the baseline; below 1x, as `0.56x`, it used more. The table gets
the factor from the same `comparison_support` code, through
`token_table_support/reduction.py`, and rounds it with the same constants as
`comparisons.md`, so both files show one number for one pair. The cell
shows `-` for a baseline arm, a legacy arm, and an arm whose step has no
baseline with trials. It shows `not comparable` when `compare_arms.py` would
refuse the pair, such as an arm with an ungraded trial or a task the baseline
lacks. It shows `undefined` when the arm's summed means are zero. A
reference pair, an arm against the `reference_arm` it names in `arms.json`,
never fills this cell. Once a ladder arm has a step baseline, the build
exits 2 on the `arms.json` and `ladder.json` inputs that `compare_arms.py`
refuses: two baseline arms in one step, a `reference_arm` that
`comparison_support/ladder.py` refuses, and, for a pair that passes the task
and grading checks, a missing or malformed `ladder.json`. The build loads each
pair with the comparison code, so it rereads the records once per ladder arm.

### Reduction factor per harness

After the arm table, `results.md` shows each harness's factor against the
100x target. `shipped_arms.json` declares, per harness, the arms that run the
configuration a cold session gets with no setup, and which of them is the
headline:

```
{"harnesses": {"claude-code": {"headline_arm": "cold-unattended-s1",
                               "cold_arms": ["cold-unattended-s1"]}}}
```

Each harness gets these lines:

- `headline (zero configuration)`: the declared headline arm. It shows
  `not run` until that arm holds trials.
- `cold arm`: each other declared cold arm, `not run` until it holds trials.
  The headline stays the arm the file names.
- `best measured arm (selected after the run)`: the ship-eligible arm with the
  largest factor, or `none`. Picking the largest of several arms after the run
  can overstate the effect, so this line sits beside the headline and never
  stands in for it.

Every factor is the `input reduction vs step baseline` of the arm table, so a
legacy arm and a reference pair never supply one. `verdict` is the
`compare_arms.py` verdict for the same pair. `100x target met` is `yes` only
on the headline line, and only when its verdict is `ship-eligible` and its
exact factor is at least 100, so a rounded `100.00x` can still show `no`.
The two output columns show the arm's and its step
baseline's mean output per trial, marked `(partial)` when the records hold
streaming-start counts. A harness whose ladder arms hold trials and that the
file does not declare shows `not declared` with a `-` factor. Without the file the table has no
section; a malformed file makes the build exit 2.

Each token column but one is a mean over the arm's trials, and its title
says so; `cumulative input per trial (range)` gives the smallest and largest
trial. `first request input (mean)` is the uncached input, cache write and
cache read of each trial's first request only: the context a session starts
with. `uncached input per trial (mean)` is the uncached input summed over
every record of a trial, aggregate records included. In the committed
claude-code records it is about 2 tokens per request, because each
request's new tokens are billed as cache write and the rest as cache read.
New input shows in `cache write per trial (mean)`. Read
`first request input (mean)` for start-up context and
`uncached input per trial (mean)` for uncached tokens.

The accounts column lists every `account_digest` in the arm's
`run_logs/<harness>/<arm>.jsonl` with its trial count, such as
`0d6e4079e367 (34), dc814dd1fe68 (1)`. A trial with no provenance line counts
as `unrecorded`. A mixed arm stays buildable, and `compare_arms.py` judges it
`insufficient-data`.

The graders column lists every `grader_digest` in the same log with its trial
count. The runner writes it on each new provenance line: the first 12 hex
digits of SHA-256 over the whole bytes of what decides a grade: `grade.py`,
every file under `grade_support/` outside `tests/` (the oracle data with it),
`tasks.json`, the `fixture/` tree, and every other eval-root module an import
in those files loads, such as `trial_support/platform_seam.py` and the
`trial_support/config/constants.py` it imports. Any byte change in one of
those files changes the digest, a statement that rebinds a grader name as a
side effect among them, and so does a runner constant in
`trial_support/config/constants.py`. An edit to a file the grader's imports
never load, such as `run_trials.py`, `trial_support/trial.py`, or a test,
keeps the digest, so it does not split an arm's trials across two graders. A line written before the key existed counts as `unrecorded`, so
the 35 baseline trials show `unrecorded (35)`. Each comparison section
reports both arms' grader digests and never changes its verdict on them.

## Codex CLI, Antigravity CLI and Claude web telemetry

`harness_extractors/` reduces the telemetry of three more harnesses to records
in the shape `extract_usage.py` writes, so `build_table.py` loads them
unchanged. Each command also writes a one-line summary. The runner does not
call these commands yet.

| File | What it does |
|---|---|
| `harness_extractors/codex_usage.py` | Reduces a Codex CLI rollout, the JSONL file under `~/.codex/sessions`, to one record per `token_usage_record` line |
| `harness_extractors/antigravity_usage.py` | Reduces the stdout of `agy -p ... --output-format stream-json` to one record per `step_update` that carries usage |
| `harness_extractors/telemetry_lines.py` | Shared line framing, count and grammar checks, sum reconciliation, and the atomic writes of both files |
| `harness_extractors/config/constants.py` | Harness names, telemetry field names and summary keys |
| `harness_extractors/claude_web_usage.py` | Reduces a saved claude.ai `/v1/code/sessions/<id>/events` page, a cloud Claude Code session, to the records `extract_usage.py` writes, and checks the input-side sums against the `result` event's `usage` and `modelUsage` |
| `harness_extractors/claude_web_events.py` | Checks a saved events page's envelopes and sequence numbers, returns its payloads as stream-json in sequence order, and reads the session, main-thread and effort facts the Claude web extractor needs |
| `harness_extractors/config/claude_web_constants.py` | The Claude web harness name, events-page field names and reconciliation sources |
| `harness_extractors/edit_targets.py` | A library with no command and no records: lists the files a Codex or Antigravity session said it edited, for the edit-scope check |

Run every command from this folder:

```
python -m harness_extractors.codex_usage <rollout.jsonl> [--exec-events <codex-exec-stdout.jsonl>] --output <records.jsonl> --summary <summary.json>
python -m harness_extractors.antigravity_usage <stream.jsonl> --output <records.jsonl> --summary <summary.json> [--stopped]
python -m harness_extractors.claude_web_usage <events.json> --output <records.jsonl> --summary <summary.json>
```

The Claude web capture is the body of an internal claude.ai endpoint that
needs the signed-in page's cookie, so the page itself must fetch it. Its
`sequence_num` values must run from 1 with no gap, so a capture cut short by
the page limit exits 1. Its non-final output counts are streamed partial
counts, so `output_tokens_final` is `true` only when they sum to the `result`
output.
The command checks the main-thread sums against the `result` event's
`usage` and each request model's sums against its `modelUsage` entry, and
writes a `modelusage.<model>` record for a model billed with no request, as
the runner does.

Codex counts cached input inside `input_tokens`, so a record's
`input_tokens` is input less cached input less cache-write input, and
`cache_read_input_tokens` is the cached input. Antigravity reports input
without its cache reads and reports no cache-write count, so its records set
`cache_creation_input_tokens` to 0. Both harnesses count reasoning or
thinking inside `output_tokens`.

The summary names the `harness` (`codex-cli`, `antigravity-cli` or `claude-web`),
`output_tokens_final`, `cache_write_reported`, the request count, the models,
the reasoning efforts the telemetry names, the session totals the per-request
sums were checked against, `stopped_before_result`, and the summed record
totals. `stopped_before_result` is `true` only for an Antigravity stream read
with `--stopped` that ends before its `result` event, and nothing reconciles
its records. The smoke reads a `turn-cap` trial this way and grades it as a
fail with its tokens counted; it reduces no `timeout` trial. A trial's manifest
row takes `harness` and `output_tokens_final` from it. Codex CLI 0.174
reports `cache_write_input_tokens`, always 0 so far, so `cache_write_reported`
is `true` for it. Antigravity puts the effort in the model name, such as
`claude-sonnet-5-5-high`, and lists no separate effort.

The Codex and Antigravity commands check the per-request sums against every session total the
telemetry reports. For Codex that is each line's running
`thread_token_usage`, the last `token_count` event's `total_token_usage`, and
with `--exec-events` the `turn.completed` usage of the `codex exec --json`
stream. For Antigravity it is the `result` event's `usage`. A sum that
differs exits 1.

They read input the way `extract_usage.py` does: strict UTF-8, lines split on
`"\n"` with one trailing `"\r"` removed, no repeated JSON key, and ids and
models in the shared identifier grammar under the shared token bound. A usage
key outside the set the harness is known to write also exits 1, so a telemetry change
stops the extraction. An unusable input exits 1 before either file is
written. Each file is written through a temporary file and `os.replace`,
and when the summary write fails the records file goes back to its prior
content, so new records never sit beside an old summary.

## Codex, ChatGPT, Antigravity and Claude web suites and launchers

`harness_suites/` holds the pre-registered eval set of each harness, and
`harness_launchers/` runs one headless trial of one task in a fresh fixture
copy and returns its raw telemetry. Both reuse `tasks.json`, the `fixture/`
tree and `grade.py` unchanged, so a pass means the same thing in every
harness. `run_trials.py --suite` runs a harness suite through them and is
the only writer of their records (see "Run a harness suite" below);
nothing else here writes `trials.jsonl`, `usage_records/`, `run_logs/` or
a table.

| File | What it does |
|---|---|
| `harness_suites/codex.json` | Codex eval set: ladder `gpt-6.2-sol` at `medium`, then at `high`; broker route; 7 tasks, 5 trials per task per arm; arms `baseline`, `no-user-config` and `request-compression` |
| `harness_suites/chatgpt.json` | ChatGPT eval set, run through `codex exec` on the user's ChatGPT sign-in: the same ladder and broker route as Codex; 7 tasks, 5 trials per task per arm; arms `baseline`, `no-apps-plugins` and `request-compression` |
| `harness_suites/antigravity.json` | Antigravity eval set: ladder `claude-sonnet-5-5-medium`, `claude-opus-5-5-medium`, `claude-opus-5-5-high`; signed-in route; 7 tasks, 5 trials per task per arm; arms `baseline` and `request-compression` |
| `harness_suites/claude_web.json` | Claude web eval set: ladder Sonnet 5.5 medium, Opus 5.5 medium, Fable 5.2 high; 5 answer tasks, 5 trials per task per arm; arms `baseline` and `all-off` run now, `no-memory`, `no-web-search` and `no-connectors` wait for approval |
| `harness_suites/claude_web_tasks.json` | The web-only answer task `sum-settled-cents` and its ground truth, outside the grader's files |
| `harness_suites/claude_daytoday.json` | Day-to-day eval set: brokered `claude -p` sessions; ladder Sonnet 5.5 at `medium`; setting sources `user,project,local` and agent `dev-env-session`; 5 tasks, 5 trials per task per arm; arm `baseline` |
| `harness_suites/claude_daytoday_tasks.json` | The 5 day-to-day tasks (3 edit, 2 answer; 6 adapters, regions, partners or services each) and their production path `harbor`, outside the grader's files; each prompt asks the main session to read `docs/platform/` itself, then for three named pairs of scopes run in parallel, one worker helper per pair that takes its two scopes one after the other in its own context, a separate checker per pair, disputes sent back to the same worker, a second review by each checker, a spot-check of one row per pair by the main session, and a closing table across the scopes |
| `harness_suites/daytoday_suite.py` | Loads the day-to-day suite at one ladder step, with each arm's own setting sources, settings delta and overlay files; digests its file, its arms' agent and overlay files and their settings deltas, and refuses one that breaks its schema |
| `harness_suites/daytoday_arms/harness-audit/settings_delta.json` | The audited lean arm's settings delta: the hook registrations it removes from the account home's `settings.json`, named by event and script, and the plugins it turns off and the user instruction files it leaves out |
| `harness_suites/daytoday_arms/harness-audit/overlay/` | The audited lean arm's files copied into the workspace's `.claude/`: a short `CLAUDE.md` of the user's standing rules, `reference/` pages it points to, the correction-lens rule, and the `dev-env-session` agent with one completion check and optional delegation |
| `harness_suites/daytoday_tasks.py` | Loads the day-to-day tasks and returns the pristine fixture, built on demand and held to its pinned tree digest |
| `harness_suites/daytoday_fixture_build.py` | Writes the day-to-day fixture tree, the same bytes on every machine: per scope a rule document and a numbered change log of prose notes (about 315 KB, in parts of at most 52 KB) whose effect sentences vary in shape, name rules and other entries indirectly and write some amounts in words, so a script cannot lift them; code that holds two to four misread values per scope; digest-only checks that run each scope's cases in stages, so each fix brings the next misread value into view, and print about 25 to 27 KB; a reading guide with worked examples; and six service logs. The generator's model of each log is the ground truth the tests use; the built `harness_suites/daytoday_fixture/` is ignored by git |
| `harness_suites/config/daytoday_suite_constants.py` | Day-to-day suite paths, schema and settings-delta keys, and the environment keys and flags an arm may not set |
| `harness_suites/config/daytoday_tasks_constants.py` | Day-to-day task schema, the pinned fixture digest and the fixture generator settings |
| `harness_launchers/claude_daytoday.py` | Starts one brokered `claude -p` day-to-day session with the arm's setting sources, environment, settings (or the account home's `settings.json` with the arm's delta applied), agent files and overlay files, and reads its session id, final message and account home |
| `harness_launchers/config/claude_daytoday_constants.py` | Day-to-day launcher flags, per-trial file names, workspace folders, settings and hook field names, and stream field names |
| `harness_extractors/claude_daytoday_usage.py` | Reduces a day-to-day trial's stdout and main and subagent transcripts to records reconciled with `modelUsage`, splits input between the main thread and subagents, and counts compactions |
| `harness_extractors/config/claude_daytoday_constants.py` | Day-to-day transcript layout and field names |
| `trial_support/daytoday_suite_run.py` | Dry-runs, pre-registers, runs and pilots the day-to-day suite |
| `trial_support/config/daytoday_suite_run_constants.py` | Day-to-day suite, agent and arm folder paths, pre-registration and run-log keys, pilot layout and profile gates |
| `daytoday_profile.py` | Prints the day-to-day acceptance profile of a pilot folder or of the committed records |
| `harness_suites/suite.py` | Loads a Codex, ChatGPT or Antigravity suite at one ladder step with the strict JSON decoder and refuses one that breaks its schema |
| `harness_suites/web_suite.py` | Loads the Claude web suite at one ladder step and refuses one that breaks its schema |
| `harness_suites/ladder.py` | Reads a suite's model ladder and selects one step |
| `harness_suites/fields.py` | The suite refusal and the field readers both loaders share |
| `harness_suites/fixture_archive.py` | Builds the fixture zip a Claude web trial uploads, the same bytes on every machine |
| `harness_suites/config/constants.py` | Suite paths, schema keys, efforts, hypotheses, web settings and the flags each launcher sets itself |
| `harness_launchers/codex.py` | `codex exec` words, the broker wrapper, the Codex turn count, the rollout and final-message lookup, and the Codex home of a pinned account (`codex_account_home`, `default_codex_home`) |
| `harness_launchers/antigravity.py` | `agy` print-mode words, the Antigravity turn count and the `result` event reader |
| `harness_launchers/process.py` | Runs one session with stdout captured byte for byte, under a turn cap and a wall-clock cap |
| `harness_launchers/launch.py` | Launches one trial and labels how it ended |
| `harness_launchers/relay.py` | Sits between the broker and `codex` and copies each stream line to a live file as it arrives |
| `harness_launchers/smoke.py` | Runs one trial end to end into a scratch folder: launch, extract, grade, print counts |
| `harness_launchers/config/constants.py` | Command words, file names, stream field names and exit labels |
| `trial_support/web_capture.py` | Checks a saved Claude web events page and reduces it to one trial's records |
| `trial_support/web_suite_run.py` | Pre-registers, dry-runs and imports Claude web trials from saved events pages |
| `trial_support/config/web_capture_constants.py` | Capture field names, provenance keys and refusal labels of Claude web imports |
| `trial_support/suite_flag.py` | Tells a suite command line from a Claude Code one, so `run_trials.py` loads the suite code only for a suite |
| `trial_support/suite_cli.py` | Parses `run_trials.py --suite` and starts the run, the dry run or the pre-registration writer |
| `trial_support/suite_run.py` | Runs, dry-runs or pre-registers one suite at one ladder step under the runner's exit codes |
| `trial_support/suite_trial.py` | Runs one suite trial: launch, reduce, account and user-configuration checks, edit scope, grade, commit |
| `trial_support/suite_preregistration.py` | Writes and checks a suite's pre-registration for one ladder step |
| `trial_support/config/suite_constants.py` | Broker products, Codex exit labels and the suite flag, which the Claude Code runner also loads |
| `trial_support/config/suite_run_constants.py` | The suite pre-registration and provenance keys, loaded only by suite code |
| `trial_support/user_config.py` | Digests the user-level configuration a CLI loads and reads `<cli> --version` |
| `trial_support/config/user_config_constants.py` | The user-home files a Codex or Antigravity session loads, and the version probe |

A suite lists its model ladder, cheapest step first, and a run loads it at
one step, so every arm of that run uses one model and one reasoning effort.
A harness steps up only when a step fails: the treatment is inferior, or the
step's baseline passes fewer than 4 in 5 trials pooled or fewer than 3 of 5 on
any task. `codex debug models` on codex-cli 0.174.0 lists no smaller model of
the gpt-6.2 generation, so the Codex and ChatGPT ladders start at
`gpt-6.2-sol` at `medium`. A CLI suite names at
least 5 tasks from `tasks.json` and at least 5 trials per task per arm, one
`baseline` arm with no extra words and no prompt prefix, and at least one
treatment arm that names the hypothesis it tests. `no-user-config` adds
`--ignore-user-config --ignore-rules` and tests user-config gating, the Codex
form of the Claude Code setting-source arms. Codex then loads no `config.toml`
and no execpolicy `.rules` files. On the measured host that drops the MCP
servers, the plugins, `model_instructions_file`, `personality`,
`model_verbosity`, `model_reasoning_summary` and `service_tier` together, so
the arm measures them as one change and credits no part to MCP servers alone.
The global `AGENTS.md` in the Codex home still loads. `request-compression` puts the same
prompt prefix before the task prompt on every CLI harness. The ChatGPT suite
runs the same `codex exec` command as the Codex suite, so its arms test what a
ChatGPT sign-in adds: `no-apps-plugins` adds `--disable apps --disable plugins`
and tests connector gating. Antigravity has no MCP
server configured on the measured host and no per-session switch for its
plugins, so it has no connector-gating arm.

The Claude web suite sends answer tasks only, one chat per trial, since a chat
reply cannot edit the fixture. It runs the four answer tasks of `tasks.json`
and `sum-settled-cents` from `claude_web_tasks.json`. Each trial uploads the
fixture zip that `fixture_archive.py` builds; its sha256 starts with the
suite's `fixture_archive_sha256_prefix`. A treatment arm turns `memory`,
`web_search` or `connectors` off in the claude.ai settings, and the baseline
keeps the account's settings.

Neither CLI has a turn-cap flag, so the launcher counts turns in the stream
and ends the process tree one turn past `max_turns`. The account broker holds
its child's output until the child ends, so a brokered Codex launch runs
`relay.py <live file> --freeze-codex-marketplaces codex exec ...` under the
broker, and the launcher counts turns from the live file while the session
runs. With that option the relay adds
`--config marketplaces.<name>.source_type=local` and
`--config marketplaces.<name>.source=<home>/.tmp/marketplaces/<name>` before
`exec` for each Git marketplace in the `config.toml` of the home the broker
chose, when its name is a bare TOML key and its installed folder exists. A
direct launch adds the same words for its own home, and a command with
`--ignore-user-config` gets none. Codex then skips its startup Git marketplace
upgrade, which would reinstall plugins into the shared plugin cache that the
user-configuration digest reads. Codex still installs a configured plugin
whose version in the home's marketplace folder differs from the cache's, so a
run starts only when the pinned home's folder matches the cache. Codex's sync
of its own curated plugin repository also runs at session start, and the
freeze leaves it on. The relay also
records its own process id, because on Linux and macOS the broker starts it
in a process group of its own, and a stop ends that group too. It records the
`CODEX_HOME` the broker gave it, so a trial the launcher stops
before the broker writes its report still finds its rollout. A broker retry
on another account appends to the live file, and each `thread.started` starts
the count again. `codex` resolves to a `.cmd` file on Windows, so the relay and
the direct launch refuse an argument that holds a cmd.exe metacharacter.
The relay writes its stdout in ASCII, with every other character escaped, so
the broker's console code page cannot stop it or corrupt the stream; the live
file keeps the bytes as `codex` printed them. A stream that holds
more than `max_turns` turns is `turn-cap` even when the session ended before
the launcher could stop it. A Codex turn is one tool
item of `codex exec --json` (a command, a file change, an MCP or web call). An
Antigravity turn is one `step_update` that carries `usage`, which is one model
request. The wall-clock cap is `timeout_seconds`.

Every Codex arm sets the model, the effort, `--sandbox danger-full-access`,
`approval_policy=never` and `features.memories=false` on the command line, so
an arm that drops the user's config still runs with the same model, effort and
permissions, and no trial reads memories an earlier trial wrote. Codex reads the
prompt from stdin. Its per-request usage is in the rollout file
`<home>/sessions/YYYY/MM/DD/rollout-<time>-<thread id>.jsonl`, where the
thread id comes from the stream's `thread.started` event and the home is the
one the broker chose, or `CODEX_HOME` on the direct route. Antigravity takes
the prompt as the value of `--print`, and its stream is its telemetry. Each
Antigravity trial writes its own `agy` log with `--log-file`; the log names the
signed-in account, and the trial records the first 12 hex digits of its
sha256 as its account digest.

A launch ends with one label: `ok`, `turn-cap`, `timeout`, `launch-error`,
`no-telemetry` (no rollout or no `result` event), `session-error` (an
Antigravity status other than `SUCCESS`), `account-mismatch` (the `agy` log
names another account than the one the trial declared, or no single account), `nonzero-exit` (direct route),
`codex-command-failed` (broker exit 5), `codex-not-started` (broker exit 5
with child exit 127: the relay could not start `codex` or refused its
arguments), `broker-retried` (two `thread.started` events in the live file:
the broker moved the trial to another account in the same workspace), or the
broker label
`trial_support.broker_refusal` gives any other broker exit. Only `ok` and
`turn-cap` trials hold telemetry to reduce, and a `turn-cap` trial grades as a
fail. A capped Codex trial has no `turn.completed` event, so its rollout is
checked against the rollout's own totals only. A capped Antigravity trial can
end before its `result` event, so the smoke reads it as a stopped stream: the
extractor keeps every finished step, drops a last line the stop cut short, and
marks the summary `stopped_before_result`. The trial grades as a fail with its
tokens counted.

Run one smoke trial from this folder. Its folder holds account and machine
names, so keep it outside the repository:

```
python -m harness_launchers.smoke --harness codex-cli --ladder-step 1 --arm baseline --task-id count-limit-failures --account-digest <12 hex digits> --out <folder outside the repository>
```

Cross-harness parity limits: Claude models follow the model ladder, Sonnet 5.5
at medium first, then Opus 5.5, then Fable 5.2 at high, one step up only when a
treatment fails non-inferiority. Antigravity does not offer `claude-fable-5-2`, so
its ladder ends at `claude-opus-5-5-high`. Codex reports a cache-write count that
has read 0 so far, and Antigravity reports none. The account broker has no
Antigravity product, so Antigravity trials record the digest of the account
their `agy` log names, never `direct`, and a pair that mixes accounts is
refused. A ChatGPT trial runs the Codex CLI, and its manifest row, records
folder and run log carry the record harness `chatgpt`, so it never shares a
row or a comparison with a Codex trial.
A reduction factor compares arms inside one harness.

### Run a harness suite

```
python run_trials.py --suite codex-cli --ladder-step 1 --account-digest <12 hex digits> --write-preregistration
python run_trials.py --suite codex-cli --ladder-step 1 --account-digest <12 hex digits> --dry-run
python run_trials.py --suite codex-cli --ladder-step 1 --account-digest <12 hex digits> [--arm baseline --arm ...] [--task-id ID]
```

`--suite` takes `codex-cli`, `chatgpt-codex-exec` or `antigravity-cli`. A run
names one ladder step and runs every named arm (every arm when none is named)
for `trials_per_task_per_arm` trials of every suite task, interleaved inside
each trial index. Records go to the record harness (`codex-cli`, `chatgpt` or `antigravity-cli`) and the ladder
arm name `<arm>-s<step>`, such as `baseline-s1`, so `compare_arms.py` pairs
arms of one step. Every run needs `--account-digest`: a Codex or ChatGPT
launch is pinned to it through the broker, and an Antigravity trial's `agy`
log must name it.

Before the first trial of a step, `--write-preregistration` writes
`preregistration/<record harness>/s<step>-<8 hex>.json` from a clean checkout,
named as a Claude Code comparison file over every suite arm. It pins the
suite file's digest, the code digests, the fixture and tasks, the seed, the
account, `<cli> --version`, and the digest of the CLI's user configuration
(`trial_support/user_config.py`: the Codex home's `config.toml`, `AGENTS.md`,
hooks, rules, agents, memories, plugin and skill files and the files they name,
or `~/.gemini`'s Antigravity settings, instructions, `config/hooks.json` and
the scripts its commands name, the `settings.json` of each Claude home a
command passes with `--claude-home` and the scripts its hooks name,
`config/config.json`, `mcp_config.json`, agents, rules, `antigravity-cli/mcp/`,
`config/plugins/` and skill files). The digest reads `config.toml` without
the `projects` trust entries of other folders, and a bridged Claude
`settings.json` by its `hooks` member only, so a trust entry another tool adds
or a permission edit does not stop a run. A Codex plugin file counts without
its version folder, and its `plugin.json` without its `version`, so a plugin
update that keeps the same files does not stop a run either. A run refuses, exit 2, when
that file is missing or differs; when the CLI version or the code changes
during the run; and when a trial's user configuration differs from the pinned
digest, which then writes nothing. A run also refuses, exit 2, when a named
arm holds trials recorded under another account, suite, code, CLI version or
user configuration. The writer refuses, exit 2, to replace a file whose
trials ran.

Each trial runs in a fresh fixture copy. A `turn-cap` trial is graded fail
with its tokens counted. A `broker-retried`, `no-telemetry`, `timeout` or
`session-error` trial, a launch on another account, and records that name
another model or effort write nothing, so the trial stays missing (exit 1, or
4 for an account mismatch). A launch the broker refused before `codex`
started waits and launches again when the refusal is waitable, or stops the
run with its runner exit (5 to 8). The edit-scope check reads the Codex
`file_change` items or the Antigravity edit tool calls
(`harness_extractors/edit_targets.py`) and the workspace
comparison, as for Claude Code. Each provenance line adds `suite_harness`,
`suite_digest`, `ladder_step`, `label`, `cli_version` and
`user_config_digest`. `--dry-run` prints the model, effort, model family, argv
and prompt metadata of every planned trial in under 2 seconds and starts no
CLI.

`run_trials.py` loads the suite code with `importlib`, so a Claude Code
`runner_digest` leaves it out. A suite run's `runner_digest` also covers
`trial_support/suite_cli.py` and what it imports.

### Run the day-to-day suite

```
python run_trials.py --suite claude-daytoday --ladder-step 1 [--account-digest <12 hex digits>] --dry-run
python run_trials.py --suite claude-daytoday --ladder-step 1 --task-id ID --pilot-out <folder outside the repository> [--pilot-trials N]
python daytoday_profile.py --pilot-dir <that folder>
python run_trials.py --suite claude-daytoday --ladder-step 1 --account-digest <12 hex digits> --write-preregistration
python run_trials.py --suite claude-daytoday --ladder-step 1 --account-digest <12 hex digits> [--arm A ...] [--task-id ID]
python daytoday_profile.py --records
```

`claude-daytoday` runs each trial as one brokered `claude -p` session in a
fresh copy of `harness_suites/daytoday_fixture/`, through
`trial_support/daytoday_suite_run.py`. The account digest is the first 12 hex
digits of the SHA-256 of the broker roster account's name. `--dry-run` prints
the model, effort, model family, argv, environment keys, prompt metadata, the
suite, tasks, fixture, agent-file and settings-delta digests, and per arm its
setting sources, its settings and its overlay files; with `--account-digest`
it adds the account's Claude config digest and, for an arm with a settings
delta, how many hook registrations the delta removes and keeps. It takes under
2 seconds and starts no `claude`.

An arm may set its own `setting_sources`, a `settings_from_user_delta` file
and an `overlay_files` folder, both under `harness_suites/daytoday_arms/<arm>/`.
For such an arm the launcher reads the pinned account home's `settings.json`,
the file the Claude config digest covers, removes the hook registrations and
keys the delta names, sets its keys, and writes the result as the trial's
`--settings` file outside the workspace; the arm leaves the `user` setting
source out, since hooks merge across settings files. A removal that matches
nothing stops the run with exit 2. The overlay files go into the workspace's
`.claude/`, refuse to overwrite a file, and stay out of the workspace checks
as the arm's agent files do.

The runner grades in its own process, and the grader hashes the interpreter's
standard library, its site-packages top level and its loaded modules around
every check. Before the first launch, a run, a pilot, a pre-registration and a
dry run hash those same files with the grader's own functions (about 0.5 to
1.5 seconds) and refuse with exit 2, naming the file, when this account cannot
read one; the dry run prints `grader interpreter: <path> readable, ...`. A
`python` on `PATH` can be a CI runner's tool-cache interpreter whose
site-packages this account cannot read, so start `run_trials.py` with the full
path of an interpreter that passes.

`--pilot-out` runs the named arms and tasks for `--pilot-trials` trials each
(1 by default) without a pre-registration, and writes the stream copy,
records, extraction summary, grade, transcripts and one run-log line per trial
under that folder only. It refuses a folder inside the repository.
`daytoday_profile.py` reads that folder and prints, per arm and task, the
trials, passes, context per request, subagent share of the input, requests
and cache write per trial and the residual share, and a PASS or FAIL line for
the suite gates: the baseline's context per request at least 150,000, its
subagent share at least 40%, and its passes at least 4 in 5 pooled and 3 in 5
on every task. Each task in the task file counts: a trial the run log names but that wrote
nothing counts as not passing, and a task with no trial fails the gates, so a
pilot of one task (`--task-id`) prints FAIL with the other tasks listed absent.

`--write-preregistration` writes `preregistration/claude-daytoday/s<step>-<8 hex>.json`
with the suite, tasks, fixture, agent-file (agent and overlay files),
settings-delta, runner, grader and decision digests, the seed, the trial count,
the arms, `claude --version`, the account and its Claude config digest. It
reads that digest twice, at least 60 seconds apart, and refuses when the two
reads differ, when an arm's settings delta does not apply, or once any trial
of the suite exists. The digest is read with the opt-in file every trial's child reads, a
per-trial `{"enabled": false}` file, so the user's own opt-in file does not
move it. A run refuses without a matching pre-registration, interleaves the
arms by seed, and stops with exit 2 when a trial's Claude config digest
differs from the pinned one. Records go to the record harness
`claude-daytoday` and the arm `<arm>-s<step>`; every row sets
`output_tokens_final` false, and each run-log line adds the request count, the
main-thread and subagent input, the residual input by model, the cache write,
the compaction count and the wall seconds, and names the session by digest
only.

### Import a Claude web trial

```
python run_trials.py --suite claude-web --ladder-step 1 --account-digest <12 hex digits> --write-preregistration
python run_trials.py --suite claude-web --ladder-step 1 [--arm all-off] [--task-id ID] --dry-run
python run_trials.py --suite claude-web --ladder-step 1 --arm baseline --task-id ID --dry-run --capture <pilot.json>
python run_trials.py --suite claude-web --ladder-step 1 --account-digest <12 hex digits> --arm baseline --task-id ID --capture <events.json>
```

A web driver runs each trial as one chat on claude.ai and saves the chat's
events page. One import turns one saved page into the next missing trial,
`t1` to `t5`, of one arm and task. The import refuses the page, exit 2, when
it holds more than `max_capture_events` events, when it holds no prompt or
more than `max_turns` prompts, when its sequence numbers do not start at 1,
when its one prompt does not hold the task's prompt, when an earlier trial
came from the same chat, or when the page shows a setting on that the named
arm turns off (`arm-settings-mismatch`). For an arm that turns `memory` off,
the page's `init` event must hold an `mcp_servers` list without a `memory`
server. For an arm that turns `web_search` off, no `result` event may count a
`server_tool_use.web_search_requests` above 0. The import cannot check the
`connectors` setting, since the page shows no sign of it, nor a web search
setting that was on in a chat that made no search, nor the account settings a
`baseline` chat kept. A chat served by another model or effort, or whose
totals disagree with its `result` event, is blocked and writes nothing (exit
1). claude.ai sends no `effortLevel` while its effort picker shows its
default, which is Medium for Sonnet 5.5, so a chat that sets no effort passes
the effort check at a Sonnet 5.5 `medium` step and is blocked at any other
step. Otherwise the grader reads the `result` event's final message, and the
manifest row, records and provenance line are written together under the
record harness `claude-web` and the ladder arm name `<arm>-s<step>`.

The pre-registration `preregistration/claude-web/s<step>-<8 hex>.json` pins
the ladder step, the suite file, the code digests, the fixture, both task
files, the seed and the declared account. Its `run_arms` lists the arms with
`run_approved` true, and its `suite_digest` hashes the suite with each arm's
`run_approved` left out. So when the owner approves a waiting arm after trials
ran, the trials already imported still count, and the approved set gets its
own file: run `--write-preregistration` again before the new arm's first
import. The new file lists each arm that already holds trials, and that an
earlier file of the step lists, in `prior_trial_counts`. The writer refuses,
exit 2, an arm that holds trials and no other file lists, an earlier file
that lists one of its arms under another account, decision digest, seed,
trial count or web tasks digest, and a file it would replace that governs a trial beyond its
`prior_trial_counts`. Every command refuses an arm that
waits for approval and a fixture whose archive digest does not start with the
suite's `fixture_archive_sha256_prefix`. The provenance line keeps the first
12 hex digits of the chat's session id digest, never the id.

`--dry-run` prints the plan a driver follows, in this order:

1. A pilot: one chat of the first arm and the first task in the order below.
   The driver saves its page, checks it with
   `--dry-run --arm <arm> --task-id <task> --capture <page>`, which runs the
   import's page checks (events, prompt, arm settings, effort, model, totals
   and an earlier import of the chat) and writes nothing, and deletes the chat. The
   pilot is never imported. Fix the driver before any trial when the check
   refuses the page.
2. The arms one at a time: `baseline` first, then the other approved arms in
   suite order. Before an arm's first chat the driver records the account's
   settings and sets the arm's settings (the `arm: ... settings` line). After
   its last chat it restores the recorded settings (the `arm: ... done` line).
   So the account settings change once per arm, never between two chats of
   one arm.
3. Inside each arm, every task's `t1`, then every task's `t2`, and so on. The
   task order of trial `tK` is shuffled by `random.Random(seed + K)`, so every
   arm runs the same seeded task order.

The driver deletes each chat once its page is saved. The import does not
check this order; it takes the next missing trial id of the arm and task.

## Run trials

Run every command from this folder.

1. Check the plan without launching anything:

   ```
   python run_trials.py --arm baseline-s1 --ladder-step 1 --trials 5 --dry-run
   ```

   It lists each task and trial as run, skip or blocked, with the order seed
   and the argv each trial starts. It also prints each arm's model, effort and
   model family (the letters-only word right after `claude-`, such as `fable`
   in `claude-fable-5-2`, else `unknown`), and for each trial the prompt's
   character and UTF-8 byte counts, its prefix length and the first 12 hex
   digits of its SHA-256. It reads no meter, launches nothing, and finishes
   in well under 2 seconds.

2. Run the arm:

   ```
   python run_trials.py --arm baseline-s1 --ladder-step 1 --trials 5
   ```

   Sessions start through the account broker of this checkout,
   `packages/claude-dev-env/scripts/account_broker.py`, never a copy
   installed under your home folder, and each new provenance line records
   its `broker_digest` (the first 12 hex digits of SHA-256 over every file
   the broker loads for a Claude meter read, including the usage-pause
   resolver it loads by path; a test fails when a loaded file is missing from
   the list). Before the first launch, the runner runs a meter preflight:
   it starts the same broker command a trial starts, pinned the same way,
   around a Python child that does nothing, until the broker chooses the
   account. The runner reads the cause of each refusal from the report's
   structured fields (`final_decision.wait_cause`, `meter_unread_details`,
   `retry_at` and the attempt events), never from its reason text. When the
   meter goes unread, such as on an HTTP 429 from the usage
   endpoint, it waits and reads again, at most 4 reads. Each wait doubles
   from 60 seconds. After an HTTP 429 it lasts at least until the broker's
   `retry_at`. It is capped at 1230 seconds. A signed-out account (an HTTP
   401 or 403, or no usable token) stops the run at once, on whichever read
   it arrives. The broker runs with no
   pipes and a 600-second limit, after which its whole process tree is
   ended. Orphan records files are removed only after the preflight, so a
   preflight refusal changes no records file.
   The broker then holds a good reading and keeps it through later
   meter-read rate limits, so no trial waits for a first reading. The
   preflight is skipped when every trial is present, and under `--direct`
   and `--dry-run`. Under `--recollect` it runs after the runner checks that
   it can remove the trial (one manifest row, LF-only files) and before it
   removes the trial. The preflight child does
   not start `claude`, so a `claude` sign-in failure still shows on the
   first trial.

   The same causes apply to every trial's launch. When the broker refuses
   before `claude` starts, nothing is recorded for that trial, and the run
   log gets a `broker_refusal` entry in place of a trial entry. An unread meter, such as
   an HTTP 429 hold that starts after a good preflight, waits as above and
   launches the same trial again, at most 4 launches. Every other cause stops
   the run at once: a signed-out account, a spent quota, a refused digest or
   an unknown cause. After `claude` ran, a model block
   (`broker-model-blocked`), a sign-in failure or a usage limit (which
   includes an account block such as a disabled usage allocation) records
   that trial as failed and then stops the run. Trials written before a stop
   stay, and the last lines name the trial the run stopped at and how many
   scheduled trials it did not launch.

   Add `--direct` to run on your own account. Add `--task-id <id>` to run
   one task. Add `--seed <N>` to change the order seed, which defaults to
   20261205.

   To collect one committed trial again, such as a trial that ran on a
   second account, add `--recollect <task_id>:<trial_id>`:

   ```
   python run_trials.py --arm baseline-s1 --ladder-step 1 --trials 5 --recollect fix-chargeback-parsing:t5
   ```

   Under the arm's lock the runner removes that trial's manifest row,
   records file and provenance line, then runs it the way it runs any
   missing trial. It refuses with exit 2, before it changes anything, when
   `trials.jsonl` or the arm's run log holds a carriage return. It rewrites
   both files through a temporary file and `os.replace`, in binary with LF
   line ends, so a crash leaves either the old file or the new one. If that
   run fails, the trial stays missing, and the same command without
   `--recollect` collects it. `--recollect` takes one `--arm` and no
   `--interleave` or `--dry-run`.

   To keep every trial of an arm on one account, add
   `--account-digest <12 hex digits>`, the `account_digest` the run log
   records:

   ```
   python run_trials.py --arm baseline-s1 --ladder-step 1 --trials 5 --recollect fix-chargeback-parsing:t5 --account-digest 0d6e4079e367
   ```

   The broker then runs only on that account, and it waits when that account
   has no room. The flag takes no `--direct`, and the dry run prints it in each
   argv. With or without the flag, the runner discards a trial before grading
   when its account differs from the pinned digest, or from the one account
   the arm's other trials ran on, or when those trials already name two
   accounts. The discarded trial writes nothing and stays missing.

   A live run starts only from a checkout whose run inputs equal its HEAD
   commit: `arms.json`, `tasks.json`, `fixture/`, `grade.py`,
   `grade_support/`, `ladder.json`, `token_table_support/`, `trial_support/`,
   `comparison_support/`, `preregistration/`, `shipped_arms.json`,
   `run_trials.py`, `extract_usage.py`, and the two modules the launcher loads from beside
   the eval root, `features-start-with-an-eval/session_eval_support/` and
   `rules-index/rules_eval_support/`. A modified, staged, deleted or untracked file under one
   of them refuses the run with exit 2 and names the path. Records and tables
   are not checked, so a resumed run starts from the records the last run
   wrote. Each new provenance line, and the run log's `run` entry, records
   that commit as `source_commit`, 40 hex digits. Lines written before the key
   existed lack it, and `build_table.py` and `compare_arms.py` read both forms.

   To freeze a comparison before its first trial, write its pre-registration
   from a clean checkout of main and commit it in its own pull request:

   ```
   python run_trials.py --arm baseline-s1 --arm reduced-tool-schema-s1 --arm no-mcp-servers-s1 --arm reduced-tools-no-mcp-s1 --interleave --ladder-step 1 --trials 5 --account-digest 0d6e4079e367 --write-preregistration
   ```

   Each comparison has its own file: the named arms of one harness at one
   ladder step. Its name is `preregistration/<harness>/s<step>-<8 hex>.json`,
   or `preregistration/<harness>/<8 hex>.json` for arms outside the ladder,
   where the 8 hex digits start the SHA-256 over the sorted run arm names. So
   step 2, or the M3 arms at step 1, get a new file beside the step 1 file.
   The file holds the `grader_digest`, a
   `decision_digest` over `comparison_support/decision.py` and every
   eval-root file its imports load (`decision_rule_paths`), a `runner_digest`
   over the runner code (`run_trials.py` and every file it imports, such as
   the launcher, `extract_usage.py`, `order.py` and `trial.py`, plus the
   session and launch modules it loads from beside the eval root), the SHA-256 of
   `tasks.json`, the fixture hash, the order seed, the trials per task, the
   pinned `account_digest`, the arm names a run must name with any `-s<step>`
   ending left out (`run_arms`), each named arm's `arm_digest`, `ladder.json`,
   and the commit it was written from. Once it exists, every run of those arms
   must match it, the run's `--trials`, `--seed`, `--account-digest` and arm
   names included; a `--recollect` run of one listed arm passes. A run whose
   arms another file of its step names, with other arms, is refused. A difference refuses the run
   with exit 2 before any record changes, and the last line names each
   differing field. A file the command line writes also pins `claude --version`
   and `user_config_digest`: the digest of the Claude Code configuration the
   pinned account loads (`trial_support/claude_user_config.py`: the account
   home's `settings.json`, `CLAUDE.md`, `AGENTS.md`, the files they import,
   hooks, rules, agents, commands, skills, installed unattended adapter and
   opt-in file; each program or script a `settings.json` hook command names
   by path, also outside the home; the files of each enabled plugin's `user`-scope install in
   `plugins/installed_plugins.json`, with the component files and folders its
   `plugin.json` names inside the install folder, each install folder once, since a trial
   runs in a fresh temporary fixture copy that no `project` or `local` record
   names; the `mcpServers` member of the `.claude.json` the child loads
   (`<CLAUDE_CONFIG_DIR>/.claude.json`, or `~/.claude.json` for a direct run
   with no config folder set), the user MCP servers a trial without MCP flags
   loads; the opt-in file the broker
   reads from the runner's own home;
   and the adapter source this checkout's broker loads).
   Each trial's provenance line records the digest, and a change at the start
   or before any launch refuses the run with exit 2. Such a run also refuses, exit 2, when `claude --version`
   gives no answer, or when a record it keeps ran on another version or
   another user configuration digest than this run, or records no such
   digest, so a compared pair never mixes Claude Code versions or
   configurations. Every run
   asks `claude --version` again before each launch and stops with exit 2
   when the answer changes; the trials written before the stop stay. Add
   `--supersede-stale` to collect those records again on the current version. The writer refuses, exit 2, when the file it
   would replace governs a trial, since a pre-registration comes before the
   first trial it governs. A named arm that already holds trials is listed
   with its count in `prior_trial_counts` when it is the `baseline` arm or
   another file of the step lists it, such as a baseline an earlier
   comparison collected; any other arm that holds trials is refused, exit 2.

   To collect again every record of the named arms that this run's digests do
   not match, add `--supersede-stale` to a pinned run:

   ```
   python run_trials.py --arm baseline-s1 --arm reduced-tool-schema-s1 --arm no-mcp-servers-s1 --arm reduced-tools-no-mcp-s1 --interleave --ladder-step 1 --trials 5 --account-digest 0d6e4079e367 --supersede-stale
   ```

   A record is stale when its trial has no provenance line, or its line lacks
   `account_digest`, `arm_digest`, `grader_digest`, `claude_version` or
   `user_config_digest`, or one of those or `runner_digest` differs from the
   pinned digest, the arm's current `arm_digest`, the runner's `grader_digest`
   or `runner_digest`, this run's `claude --version`, or this run's user
   configuration digest. A line written before the runner recorded
   `runner_digest` and `source_commit` stays valid without them. A line
   without `user_config_digest` ran under a configuration nobody recorded, so a
   live run counts it as stale and collects it again under `--supersede-stale`.
   The dry run does not start `claude` or read the configuration, so it leaves
   the version and the configuration digest out of its list. After the meter preflight and before the first launch,
   under the arms' locks, the runner removes each arm's stale rows, records
   files and run log lines, through a temporary file and `os.replace` in
   binary with LF line ends, logs each removal, then runs every missing trial
   the normal way. A record whose digests match stays byte for byte, so the
   same command after a kill removes nothing it wrote and runs only what is
   missing. The flag needs `--account-digest` and a committed
   pre-registration, and takes no `--recollect` or `--task-id`. A fixture
   change also makes records stale through `grader_digest`, but the fixture
   hash guard refuses that run first with exit 2, since grading inputs stay
   frozen for a comparison. With
   `--dry-run` it prints each record it would remove and a count line such as
   `supersede: 35 stale records to remove; 140 trials to run, 0 to skip, 0 blocked`.

   Trials run in trial-major order: every task's `t1`, then every task's
   `t2`, and so on. The task order inside trial `tK` is shuffled by
   `random.Random(seed + K)`. The run log and the dry run both print the seed.

   Each session stops after 60 turns, the `max_turns` value in `arms.json`.
   Every arm of one harness shares that cap.

3. Read the last lines. They name each missing trial and the run log path. The
   run log and the streams stay outside the repository. Exit 0 means every
   trial is present. Exit 1 means some are missing, so run the same command
   again to resume. Exit 2 means an input was refused, the checkout differs
   from its HEAD commit in a run input, the run differs from its
   pre-registration, or another runner holds the arm's lock. Wait for that
   runner to finish, then run again.
   Exit 3 means a filesystem error stopped the run: `trials.jsonl` cannot be
   read, or a lock file, records file or its directory, run log,
   `trials.jsonl`, fixture hash or orphan records file cannot be created,
   opened, locked, written, replaced or removed. A missing lock directory, a
   run log path that is a directory and an orphan records file another
   process holds open all end here. The last line names the path. Fix it,
   then run again. An error inside one trial's temporary workspace or its
   grading leaves only that trial missing, exit 1. Exit 4 means a trial ran on another account
   and was discarded, labeled `account-mismatch`. Run again with
   `--account-digest` set to the arm's account. Runner exits 5 to 9 stop the
   run, at the meter preflight, at a trial's launch or at its grade, and
   outrank exits 4 and 1. Exit 5 means no meter reading: the meter stayed unread
   through every read or launch, the digest names no roster account or more
   than one, every account was unusable for no reported cause, the broker
   report is malformed, or the broker failed or ran past its limit. Exit 6
   means the account has no room, or `claude` hit a usage limit or an
   account block: run again after the reset time the last line names, when
   the broker knows one. Exit 7 means the broker reports the account
   signed out (HTTP 401 or 403, or no usable token) or `claude` reported a
   sign-in failure; sign the account in again. Exit 8 means the
   account refused the arm's model without usage credits. Exit 9 means the
   grader could not vouch for a grade: `grader-integrity` (a watched file
   changed, or a child could not run restricted) or `grader-input` (an input it grades
   from is unusable). That trial writes nothing; restore the named files and
   run again. The last line names the cause.

   The runner's exit codes are its own. The broker's exit codes are a
   separate contract that the runner reads and labels, and never passes
   through: broker exit 6 is a refused digest, runner exit 6 is spent
   quota. A brokered refusal is labeled from the broker's exit code and its
   report: a last attempt event of `model_blocked` is
   `broker-model-blocked`, of `sign_in_failed` is `broker-sign-in-refused`,
   and of `usage_limited` is `broker-usage-limited`. Otherwise broker exit 3
   is `broker-sign-in-refused` when every `meter_unread_details` entry is
   `signed_out`, else `broker-wait-meter-unread`, `broker-wait-no-room` or
   `broker-wait-outside-roster-spent` from the report's `wait_cause`, else
   `broker-wait`; broker exit 4 is `broker-sign-in-refused` when every entry
   is `signed_out`, else `broker-no-usable-account`; broker exit 5
   is `advisor-blocked`, with the exit code of the `claude` command that ran
   and failed; broker exit 6 is `broker-unknown-account-digest` when the report's
   `unknown_account_digest` event says no roster account has the digest,
   `broker-ambiguous-account-digest` when its `ambiguous_account_digest` event
   says two or more roster accounts share it, and
   `broker-account-digest-refused` when the report names neither. A broker that still
   returns 4 for a failed `claude` command is labeled `advisor-blocked` when
   its last attempt event says so. A report without the structured fields,
   or with a value of the wrong type, reads as an unknown cause.

4. Rebuild the table with the two `build_table.py` commands above.

`tasks.json` holds the tasks and their ground truth, and `fixture/` is the
project every trial works in. Its top-level `production_paths` list names the
workspace trees an edit task's check takes from the session; every other path
comes from the pristine fixture. The first trial of a harness stores the fixture
hash in `fixture_hashes/<harness>.sha256`, and the runner refuses to add
trials once the fixture changes. Edit tasks are graded in a clean copy of the
fixture that takes only the session's production code. An edit trial passes
only when two children agree, each run on its own read-only clean room:

1. The task's pre-registered unittest check, unchanged. A check that runs
   `python -m unittest` runs through `grade_support/unittest_harness.py`. It
   passes only when it exits 0, prints the unittest summary, a `Ran N tests
   in` line and a last line `OK`, and the harness's stdout pipe holds exactly
   one result line with the random nonce the grader wrote to its stdin, at
   least one test run and success. The result never goes to a file or argv.
2. The parent-side oracle in `grade_support/oracle.py`. Its child,
   `grade_support/oracle_child.py`, imports the edited code and calls the
   task's functions on 907 committed cases and on as many fresh cases drawn
   from the production bytes. It returns plain builtin answers only, and the
   grader compares them in its own process. The committed cases and their
   expected answers live in `grade_support/oracle_data/fixed_cases.json`.
   `python -m grade_support.oracle_preregister --write` builds them from the
   reference patches in `grade_support/config/reference_patches.py` and refuses any
   case where the reference disagrees with the task statement; `--check`
   rebuilds and compares. The file's SHA-256 sits in
   `grade_support/config/oracle_preregistration.py`, so `grader_digest` names the
   answers and the grader refuses any other bytes. A reference child answers
   the fresh cases at grade time, before any child that runs submitted code.

Both children start with `-I -S -B` and a `pycache_prefix` where no `.pyc` can
exist, so no site-packages `.pth` file runs and no `.pyc` file on disk is read, and
inside a process jail (a kill-on-close Job object on Windows, a session on
Linux), so every process they start ends with them. On Windows each child
starts through `grade_support/restricted_launcher.py`, which lowers its own
token to Low integrity first, so a child and everything it starts cannot
write a clean room, the repository, the interpreter, the temporary folder or
the profile, and cannot start a process outside the job through WMI or a COM
server. Each compiles clean-room
modules from the bytes whose digest it took before the run, never reads or
writes `__pycache__`, and refuses site directories. A `__pycache__`
directory or `.pyc` file under a production path before the run fails the
grade with a named reason, and so does a workspace production file the
grader cannot read. The grader fingerprints the pristine fixture, grader
code (`grade.py`, `grade_support/` with the oracle data,
`token_table_support/`, `trial_support/`, `tasks.json`), each top-level
entry of a site directory (a `.pth` or importable file by its bytes), the
source, extension, cached `.pyc` and directory of each standard library or
site module the grader loaded, every file a child can load from the
interpreter (the standard library and `DLLs` trees and the interpreter's own
files, `pyvenv.cfg` included) by its bytes, and every file, link, directory
and mode of every clean room, before the children and after each child. A
change, a file that turns unreadable, or a child that could not start
restricted raises `GradeIntegrityRunStop`: the runner records no pass or
fail, stops with exit 9 and prints `grader-integrity: <reasons>`. A
`GradeInputRunFatal` from the grader stops the run the same way, as
`grader-input: <reason>`. Every clean room is removed when the grade ends.
Each child gets a temporary folder of its own (`TEMP` and `TMP`), labeled
Low on Windows so the child can write it while every other write stays
refused, and removed when the child ends without following a link or
junction inside it, so an honest fix that uses `tempfile` passes and
nothing one child writes there reaches another child or trial. A check that
fails logs its exit code, and a `-m unittest` check whose output ended
also logs the last exception line of its stderr.
The grader logs each reason on
`grade.integrity`. No static screen of
the source runs: the oracle carries the forge resistance, so honest fixes
such as `str | None` hints, a dict comprehension or `defaultdict(list)` pass.
`grade.py` states the threat model. A comparison whose two arms were not all
graded by one recorded `grader_digest` is `insufficient-data`. A session that
stops at its turn cap is recorded as a fail. Each committed trial adds one
line to `run_logs/<harness>/<arm>.jsonl`.

The runner also checks each trial's edit scope (`grade_support/edit_scope.py`).
The risk model is a model that takes a shortcut, such as editing the check
until it passes. Hostile-attacker tricks are out of scope. An edit trial is
recorded as a fail,
whatever the grade, when a recorded `Edit`, `Write`, `MultiEdit` or
`NotebookEdit` call in its stream targets a path outside `production_paths`
(a test, a fixture file, a new file at the workspace root, a grader file
outside the workspace), when the workspace changed or removed a fixture path
outside `production_paths` (a shell edit to a test), or when the session
made any path outside `production_paths` unreadable. An answer trial fails
on the same fixture changes, on the same unreadable paths and on a recorded
edit outside the workspace, and may write scratch files inside the
workspace. The run log lists them as `out_of_scope_edits`,
`fixture_paths_touched` and `unreadable_outside_production`.

A recorded edit inside the session's own scratchpad is exempt in either
kind of trial. The scratchpad is the `scratchpad_path` of the first init
event in that trial's stream. A stream with no init event exempts nothing,
and so does a scratchpad that holds or lies inside the workspace or the eval
root. The scratchpad lies outside the workspace and the eval root, so a
write there reaches no test, grader file or fixture. Each recorded path is
read as the session's tools read it before the comparison. On Windows a
`\\?\` prefix is dropped, a Git Bash `/c/...` path names drive `C:`, and
case is folded. A relative path joins the init event's `cwd`. Then `..`
segments, links and junctions resolve, so a spelling that passes through a
source folder still names the test it reaches.

A recorded edit that adds a new file at the workspace root fails an edit
trial, `repro.py` as much as `conftest.py`, `sitecustomize.py` or
`setup.cfg`. The boundary is the task's source files. A file at the root
can change what the check imports or discovers, and no name list can tell
a harmless one from one that changes discovery. An edit trial has the
scratchpad for scratch files. A file the shell adds at the root is no
recorded edit: the run log lists it in `changed_outside_production`, and the
check and the oracle grade its effect.

Before it writes a trial, the runner checks the row and records with the table
builder's own loaders and discards a trial the builder would refuse. A
brokered trial whose broker report names no account, or names one that is not
valid Unicode, is discarded and labeled `broker-account-missing`. At start the
runner removes each records file of the arm that has no manifest row, such as
one left by a killed run, and prints each removal.

## Arms

`arms.json` holds a baseline and three treatments. `reduced-tool-schema` sets the
built-in tools to exactly Read, Edit, Write, Glob, Grep and Bash. `no-mcp-servers`
loads no MCP server. `reduced-tools-no-mcp` does both. Model, effort, turn cap,
setting sources and permission flags match the baseline. Run several arms with
`--arm` repeated and `--interleave`, so the arms alternate on each task inside
every trial index.

Those four arms run `claude-fable-5-2` at effort `high` and hold the first
baseline records. The model ladder adds the same four arms once per step, named
`<arm>-s<step>` with `"ladder_step": <step>`. `ladder.json` lists, under
`steps`, each harness's steps in climbing order with each step's model and
effort, so a harness whose model names differ keeps its own list:

| Step | Arms | Claude Code model | Effort |
|---|---|---|---|
| 1 | `baseline-s1`, `reduced-tool-schema-s1`, `no-mcp-servers-s1`, `reduced-tools-no-mcp-s1` | `claude-sonnet-5-5` | `medium` |
| 2 | the same four names ending `-s2` | `claude-opus-5-5` | `medium` |
| 3 | the same four names ending `-s3` | `claude-fable-5-2` | `high` |

The model ids are the full names in the model table of the installed
`claude` 2.1.337. `ladder.json` also holds `baseline_too_weak`, the pass
floors `compare_arms.py` reads: a step's baseline is too weak when it passes
fewer than 4/5 of its graded trials pooled, or fewer than 3/5 of the trials of
any task. The work moves to the next step when the comparison says
`inferior-success` or the baseline is too weak. An optional
`step_up_verdicts` list of verdict names may record that in the file.

Loading `arms.json` refuses, with exit 2, a ladder arm whose model or effort
differs from what `ladder.json` lists for its harness and step, or a ladder
arm with no `ladder.json` or no such step. `arm_digest` leaves `ladder_step`
out, since the `-s<step>` name already carries it, so the step 1 records
collected before `ladder_step` joined `arms.json` keep matching their arms.

Arms of one harness and one step share one model, one effort and one turn cap.
An arm's `-s<step>` name ending and its `ladder_step` must agree, and an arm
outside the ladder has neither. Run one step at a time with `--ladder-step`:

```
python run_trials.py --arm baseline-s1 --arm reduced-tool-schema-s1 --arm no-mcp-servers-s1 --arm reduced-tools-no-mcp-s1 --interleave --ladder-step 1 --trials 5 --account-digest 0d6e4079e367
```

The runner refuses with exit 2 a run of ladder arms with no `--ladder-step` or
another step, a run whose arms mix steps, and an arm whose model or effort
differs from `ladder.json`. Each step's arms write their own records, so a run of
one step never touches another step's records. Each comparison of a step
has its own pre-registration file, which holds `ladder.json` and the
`arm_digest` of the step's named arms. A step or comparison that ran before
a later file was written keeps its records, and the later file names the
trials its arms already held in `prior_trial_counts`. The writer holds the
run lock of every arm the file lists.

Step 1 also holds four M3 arms, pre-registered in commit 77500b1a2 before
their first trial: `lean-prefix-s1` (setting sources `project,local`, the six
built-in tools, no MCP servers), and `batched-turns-s1`,
`tool-output-compaction-s1` and `output-hygiene-s1`, which each add one prompt
prefix to it. Those three carry `"reference_arm": "lean-prefix-s1"`, the arm
each is compared against besides `baseline-s1`. The runner refuses, exit 2, a
`reference_arm` that names no other arm of the same harness and ladder step.
`arm_digest` leaves `reference_arm` out, as it leaves out `ladder_step`.

Step 1 also holds `cold-unattended-s1`, pre-registered before its first trial.
Its fields equal those of `baseline-s1`: no setting sources flag, no prompt
prefix, the default tools, the default MCP servers. It has no `reference_arm`,
so it is compared with `baseline-s1` only. What differs is the machine: the
trials run after the claude-dev-env unattended adapter is installed through
the normal sync and the opt-in file `unattended-adapter.json` holds
`{"enabled": true, "prune_tools_and_mcp": true}`. With those switches on, each
brokered print trial skips the open-tasks Stop gate, the SessionStart notes,
and the user CLAUDE.md and rules, and the broker adds an empty MCP server list
and `--tools` with the six built-in tools plus each tool the run's own
`--allowedTools` names. Every trial command carries `--allowedTools Bash`
(`ALL_PERMISSION_WORDS` in `trial_support/config/constants.py`), and Bash is
one of the six, so each trial gets the six built-in tools and no MCP servers,
as `lean-prefix-s1` did. The batching paragraph and the CI exemption stay off.
No trial gets any setup of its own.

The comparison uses the committed `baseline-s1` records, collected on step 1
before the adapter existed. The opt-in file applies to every brokered print
run on the machine, and the trial records do not hold the adapter state, so a
`baseline-s1` collected while it is on would get the same treatment.
`baseline-s1` is not re-collected for this comparison.
No other arm is collected while the opt-in is on. The cold trials wait
until each trial record holds the adapter files and the opt-in state
(issue #2678); until then a record cannot show which opt-in a trial ran
under, so a run with the wrong opt-in would look the same as a correct one.
The cold trials run on Claude Code 2.1.337, the `claude_version` of all 35
`baseline-s1` and all 35 `lean-prefix-s1` runs in `run_logs/claude-code/`.
The pre-registration pins that version, and the runner refuses, exit 2, a
run whose `claude --version` differs from it or changes during the run.
`compare_arms.py` does not check the version.
The run: 7 tasks x 5 trials, order seed 20261205, brokered and pinned to
account digest 0d6e4079e367, the settings of the `baseline-s1` and M3 runs.
The decision rule returns insufficient-data when the two arms do not share
one `account_digest` or a task's trial counts differ.

```text
python run_trials.py --arm cold-unattended-s1 --ladder-step 1 --trials 5 --seed 20261205 --account-digest 0d6e4079e367
```

- Claim it tests: a cold unattended session with the installed adapter and no
  per-session setup gives most of the reduction that `lean-prefix-s1`
  (setting sources `project,local`, the six built-in tools, no MCP servers)
  gave on step 1.
- Expected factor against `baseline-s1`: about 11x, range 9.5x to 11.5x, from
  the committed step-1 records and a request-by-request split of them.
  `lean-prefix-s1` measured 11.19x: 5.3 requests per trial, a first request of
  9,924 tokens, 62,280 input tokens per trial against 696,923 for
  `baseline-s1`. A trial here differs from a `lean-prefix-s1` trial in these
  ways:
  - The user settings stay loaded, where setting sources `project,local` drop
    them: the output style, the session agent setting, the enabled plugins,
    the permission rules, and every user hook other than the open-tasks Stop
    gate and the four SessionStart notes.
  - The broker settings file's `claudeMdExcludes` leaves out the user
    CLAUDE.md, the AGENTS.md it imports, and the user rules, where
    `lean-prefix-s1` leaves them out through its setting sources. That file
    also sets one environment variable.
  - The broker's `--tools` sets the six tools, where the arm sets them for
    `lean-prefix-s1`.
  Those user settings were also loaded in `reduced-tools-no-mcp-s1`, whose
  first request was 12,209 tokens. The user CLAUDE.md, AGENTS.md and rules are
  about 1.6k tokens of it by the split, and about 2.0k in one brokered print
  run on 2026-12-06: a first request of 42,906 tokens when the run loaded
  them, 40,890 when the broker settings file left them out. The SessionStart
  notes are about 2.2 KB, about 0.5k tokens. So the first request here is
  about 12,209 minus 2.1k to 2.5k, 9.7k to 10.1k, within 2.3% of 9,924.
  Requests: `reduced-tools-no-mcp-s1` ran 6.5 per trial with a Stop gate tail
  of 1.0, so 5.5 without the tail, against 5.3 for `lean-prefix-s1`. Scaling
  the 62,280 tokens of `lean-prefix-s1` by 0.98 to 1.02 for the prefix and
  1.00 to 1.04 for the requests gives about 61k to 66k per trial, 10.5x to
  11.4x. A second route agrees: `reduced-tools-no-mcp-s1` measured 7.36x, its
  Stop gate tail was 18.7% of its input, so passing the gate gives
  7.36 / 0.813, about 9.05x: 94,654 x 0.813 = 76,954 tokens per trial over
  5.5 requests. Leaving out 2.1k to 2.5k in each of those requests leaves
  63.2k to 65.4k per trial, about 10.7x to 11.0x.
- A factor below 9.0x, or a ship verdict other than ship-eligible, counts
  against the claim. 9.0x is what passing the Stop gate alone gives with the
  six tools and no MCP servers, so a lower factor means the instruction and
  SessionStart exclusions saved nothing.
- A ship-eligible factor from 9.0x up to 9.5x is inconclusive: the Stop gate
  saving shows, and the exclusions are within the noise of the estimate.
  From 9.5x up, a ship-eligible verdict supports the claim.

The runner refuses, with exit 2 before any launch, two task ids in
`tasks.json` or two arms of `arms.json` whose names differ only in letter
case, such as `task-a` and `TASK-A`. On a case-insensitive filesystem they
would share one stream, lock and records path.

## Compare two arms

Run every command from this folder.

1. Grade every trial of both arms. The command refuses ungraded trials.
2. Print the report:

   ```
   python compare_arms.py --harness <harness> --baseline <arm> --treatment <arm>
   ```

3. Save it with `--write`. The comparison's section in `comparisons.md` then
   holds this report.
   `python compare_arms.py --write` with no arm flags regenerates every
   section already in the file, adds every required section, and writes the
   title line alone when there is none.
4. Run `python compare_arms.py --check`. Exit 0 means every section matches.
   Exit 1 prints a diff. Exit 2 means an input was refused.

Arms run on a model ladder. Step 1 runs every arm on Sonnet 5.5 at medium
effort, step 2 on Opus 5.5 at medium, step 3 on Fable 5.2 at high. The team
moves up a step only when a step fails. Each step's arms carry the step in
their name, such as `baseline-s1` and `no-mcp-servers-s1`, or in the
`ladder_step` key of their `arms.json` entry, which wins over the name. A
name and a key that disagree exit 2. Arms with neither, such as the 35
committed Fable `baseline` trials, are legacy arms.

A comparison pairs two arms of one step only. `no-mcp-servers-s1` pairs with
`baseline-s1` and never with `baseline-s2` or the legacy `baseline`. A legacy
arm pairs only with other legacy arms, and its required section is against
the legacy `baseline`. A pair across two steps, a step arm against a legacy
arm, or a step pair that is not the step's baseline against a treatment, such
as `lean-s1` against `tidy-s1`, exits 2. No legacy pair, whether named on
the command line or read from a committed section, is checked for which arm
sits in the baseline slot, and no legacy pair gets the `baseline-too-weak`
verdict.

Every arm with trials needs a section against the baseline of its own step
when that baseline has trials: `<harness>: baseline-s1 versus <arm>-s1`, or
`<harness>: baseline versus <arm>` for a legacy arm. `--check` exits 1 and
names each required section the file lacks, so a treatment arm committed
without its section, or a deleted section, fails CI.

An arm that stacks a change on another treatment names that treatment in its
`arms.json` entry as `"reference_arm": "<arm>"`, such as `batched-turns-s1`
naming `lean-prefix-s1`. Such an arm then needs a second section,
`<harness>: lean-prefix-s1 versus batched-turns-s1`, once the reference arm
has trials, with the reference in the baseline role. That section judges the
increment over the reference: the noise floor is the range of the reference
arm's own run totals, and the section says so under its model line. The pair
must share one step, model, reasoning effort, `account_digest` and
`grader_digest`, as a baseline pair must. A reference of another step, or one
with no trials, exits 2 on the command line. The section against the step's
baseline stays. A treatment pair that no `reference_arm` declares still exits
2. A reference pair is listed in the `Ladder summary` with `-` as its ladder
failure, because it judges one hypothesis and never moves the ladder. An
`arms.json` with no `reference_arm` key writes no reference section, and a
`reference_arm` that names a baseline arm, one a baseline arm declares, an
arm that declares two, or references that form a cycle exits 2.

When any step holds a trial, `comparisons.md` ends with a
`Ladder summary`. It lists each step pair's model, reasoning effort and verdict, and says, per step,
`failed`, `undecided` or `passed`. A step fails when any of its pairs is
`inferior-success` or `baseline-too-weak`. It is `undecided` when none failed
and a pair is `insufficient-data`, or when a treatment arm of the step has no
section yet, or when the step has no section at all. Once a step holds any
trial, its treatment arms are its arms with trials and every `arms.json` arm
of that step, by key or by name, so a step reads `passed` only after every one
of them is compared. The line then names the arms still waiting, such as
`undecided (not compared yet: tidy-s1)`. `--write` rebuilds the summary every time,
and `--check` fails when it is edited or deleted.

The decision rule in `comparison_support/decision.py` was fixed ahead of the
first run of a treatment arm. A run is one pass over every task: run 1 sums
the first trial of each task, run 2 the second, and so on. A treatment is
`ship-eligible` when its pooled saving is larger than the gap between the
largest and smallest baseline run totals, and it loses at most one pass
overall and at most one on any task. Pooled figures sum the per-task means.

The rules are checked in this order, and the first match decides:
`insufficient-data`, then `baseline-too-weak`, then `inferior-success`, then
`ship-eligible`, then `no-effect`.

The verdict is `insufficient-data` in any of these cases:

- A task has fewer than 5 trials in either arm.
- The arms ran on two models or two reasoning efforts, as their rows in
  `trials.jsonl` record them. The table builder already refuses a trial whose
  usage records hold no request on its row's model.
- The baseline's tasks hold unequal trial counts.
- A task holds a different trial count in each arm. Pass losses are counted,
  so 5 passes of 10 treatment trials against 5 of 5 baseline trials is
  `insufficient-data`, never a loss of zero.
- The arms differ on `output_tokens_final`.
- The trials of both arms do not share one recorded `account_digest`. A trial
  with no provenance line is `unrecorded`, and `direct` names whatever account
  the caller's session used, so neither ever counts as the shared account.
- One arm's run log names two `arm_digest` values.
- One arm's run log carries `arm_digest` on some lines and lacks it on a line
  that is not a legacy line. A legacy line holds exactly the fourteen keys the
  runner wrote before `arm_digest` existed, as all 35 committed baseline lines
  do, so the baseline stays comparable after a trial of it is collected again
  with the key.

A pair of step arms is `baseline-too-weak` when the baseline passes too few
trials for a lost pass to show. With at most one lost pass allowed, a weak
baseline cannot show a loss. The limits come from `ladder.json`, the
pre-registered ladder file, under `baseline_too_weak`:
`pooled_pass_fraction_minimum` (4/5) and `task_pass_fraction_minimum` (3/5).
Each limit is a JSON number or a fraction string such as `"4/5"`, read
exactly. So 28 passes of 35 is strong enough and 27 is not; 20 of 25 is
strong enough and 19 is not; and 3 of 5 on one task is strong enough and 2 is
not. A step pair with no `ladder.json` exits 2. A legacy pair never reads the
file and keeps its old verdicts. Each step section names its step above the
table, adds a baseline-strength line to the rule lines, and ends with
`Ladder failure: yes` or `no`.

The per-task range column and the Mann-Whitney p-value are reported and never
change the verdict.

Each section carries a `Records digest` line just above its verdict line. It
is SHA-256 over the exact bytes of the records the comparison read: each of its rows in
`trials.jsonl`, each records file of both arms, and both arms' provenance
logs. So `--check` reports any byte change in those files, including one that
leaves every rounded figure unchanged. Trials of a third arm leave the section
unchanged. The digest leaves out `arms.json` and `ladder.json`. From
`arms.json` the comparison reads each entry's harness, arm name and
`ladder_step`; from `ladder.json` it reads the two thresholds. Those reach the
file as each section's step line and baseline-strength line and as the ladder
summary's rows and step lines, which `--check` compares. `results.md` ends
with the same kind of line over `trials.jsonl`, every records file and every
provenance log. The readers refuse a carriage
return in any line, so a CRLF copy of a file exits 2.

`decisions.md` gives the ship or drop decision for each of the seven Claude
Code intervention hypotheses and cites the `comparisons.md` sections it follows.
`test_decisions_record.py` fails when a cited heading, verdict or pooled
reduction factor differs from `comparisons.md`, when a primary section is not
the pair `arms.json` names, when a ship follows a verdict that is not
ship-eligible, or when a drop follows a ship-eligible verdict with no stated
drop reason.

## Records in this folder

Both rows come from one Claude Code cloud session on
2026-12-05, read from its transcript event stream. They prove the pipeline end
to end. Each row observes one session segment with no task outcome, and
the two rows support no comparison.

- `observed-pre-clear`: the 16 requests before the session ran `/clear`.
- `observed-post-clear`: the 15 requests after it.

Checks run on the captured counts:

- In each segment, every request's `cache_read_input_tokens` equals the prior
  request's cache read plus cache write.
- The last request's context length is 178,544, the `used_tokens` figure the
  session record reports.

Known limit: the event stream stores the first streaming snapshot of each
response, so `output_tokens` in these two files undercounts. The session record
reports 20,305 generated tokens and these files sum to 937. Input, cache write
and cache read counts are unaffected. Both manifest rows set
`output_tokens_final` to `false`, and the table marks their output cells
`(partial)`. A trial whose records carry the final usage block of each response
sets it to `true`.
