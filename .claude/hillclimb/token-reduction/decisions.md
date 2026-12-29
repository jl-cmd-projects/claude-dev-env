# Ship or drop decisions

Each decision below covers one Claude Code intervention hypothesis and cites the `comparisons.md` sections it rests on, by exact heading. The other harnesses have no decisions here yet.
The verdicts come from the pre-registered rule in `comparison_support/decision.py`, as `compare_arms.py --write` wrote them; this file adds no verdict of its own.
`test_decisions_record.py` checks the structured lines of each hypothesis section against `comparisons.md` and `arms.json`.

## How to read a section

- Arm: the trial arm that tests the hypothesis.
- Decision: ship or drop, written in bold.
- Primary section: the comparison the decision follows. It is the arm against the reference arm that `arms.json` names for it, or against its step's baseline when it names none. A comparison against a reference arm measures what the change adds on top of that reference.
- Also cited: other comparisons the decision mentions.
- Drop reason: required when a drop follows a ship-eligible primary verdict.
- A Decision line may add a note after a comma. The note holds no backticks, no asterisks, no underscores and no word that starts with ship or drop.
- Each cited line states the section's verdict and its pooled reduction factor: the baseline's summed per-task mean input divided by the treatment's. Above 1x means fewer input tokens.

The test fails when any of these holds:

- A hypothesis has no section, two sections, or a section that names another arm.
- A level-2 heading is neither a hypothesis nor one of the two note sections, or a setext heading appears.
- A line leaves a bold or code span open, as a span wrapped onto the next line does.
- A cited heading is missing from `comparisons.md`.
- A stated verdict or factor differs from `comparisons.md`.
- The primary section is not the pair `arms.json` names.
- A ship follows a verdict that is not ship-eligible.
- A drop follows a ship-eligible verdict with no drop reason, or a ship carries a drop reason.
- A field line breaks its format or appears twice.
- A Decision note holds a word that starts with ship or drop, or any asterisk, underscore or backtick.
- A line in a hypothesis section, other than the Decision line and the exact cited lines, holds a bold span whose first word is ship or drop, or their -s, -ped or -ping form.
- A line in a hypothesis section holds a backticked "versus" pair or a verdict name in bold outside the exact cited format.
- A line outside the hypothesis sections holds a bold ship or drop form, a verdict name in bold or a backticked "versus" pair, or a note section appears twice. A Drop reason may hold neither.

The test does not check the figures or the verdict words in the prose below.

The rule gives one of five verdicts, first match wins: insufficient-data, baseline-too-weak, inferior-success, ship-eligible, no-effect. A verdict is ship-eligible when the pooled saving is larger than the gap between the largest and smallest baseline run totals (the noise floor) and the treatment loses at most one pass overall and at most one on any task. The rule has no verdict for "costs more": a treatment that uses more input and passes the earlier checks reads no-effect.

Ship means the team approves the change for the unattended adapter. On main each part waits behind the opt-in file `unattended-adapter.json`, which no install writes, and tool and MCP pruning also waits behind its own `prune_tools_and_mcp` switch until the owner approves it. The adapter's single instruction source is `packages/claude-dev-env/_shared/unattended-adapter/unattended.json`. Only ship-eligible changes ship that way; the team decided this before the M3 decisions.

## Hypothesis: Tool-schema pruning

- Arm: `reduced-tool-schema-s1`
- Decision: **drop**
- Primary section: `claude-code: baseline-s1 versus reduced-tool-schema-s1`, verdict **no-effect**, pooled reduction factor 0.56x

Why: the verdict is no-effect, so the change does not ship on its own.

Limit: the arm used about 1.8 times the baseline's input. In `run_logs/claude-code/`, the mean first request of this arm holds 189,839 tokens against 12,209 for `reduced-tools-no-mcp-s1`, a gap of about 178k tokens, and 65,715 for `baseline-s1`. The likely cause, inferred from these sizes: naming the 6 tools turns off deferred tool loading, so the MCP tool schemas load at the start of every session. The rule has no "costs more" verdict, so it reads no-effect. Tool pruning still ships inside the combined change below, where no MCP server loads. Under the adapter with `prune_tools_and_mcp` on, a run that sets its own MCP flag and no `--tools` gets the 6 tools, plus any tool its own allow list names, with its MCP servers still loaded and the lean-prefix skips. That has the same shape as this dropped arm, pruned tools with MCP servers still loaded, and no pair judges the whole setup. No pre-registered pair judges tool pruning on top of MCP gating, so its share of the combined change's saving has no verdict.

## Hypothesis: MCP connector gating

- Arm: `no-mcp-servers-s1`
- Decision: **ship**, as part of the combined change only
- Primary section: `claude-code: baseline-s1 versus no-mcp-servers-s1`, verdict **ship-eligible**, pooled reduction factor 1.16x
- Also cited: `claude-code: baseline-s1 versus reduced-tools-no-mcp-s1`, verdict **ship-eligible**, pooled reduction factor 7.36x

Why: the verdict is ship-eligible, so a ship decision may follow. The evidence for this arm alone is weak, so the team decided to ship it as part of the combined change. The Limit line below names the case where the adapter applies it without tool pruning.

Limit: the pooled saving of 669,279 tokens is 1.73 times the noise floor of 387,112. No task's saving beat that task's own baseline range (0 of 7), and the arm passed 34 of 35 trials. The team's independent review of main 5e96252cd resampled the trials (bootstrap): this arm came out ship-eligible in 69% of resamples, inferior-success in 25% and no-effect in 4.5%, and the combined change came out ship-eligible in 100%. No committed script reproduces these resample figures. Under the adapter with `prune_tools_and_mcp` on, a run that sets its own `--tools` and no MCP flag gets MCP gating, keeps its own tool list, and gets the lean-prefix skips. Since #2704, so does a run in `bypassPermissions` or `auto` mode, or with `--dangerously-skip-permissions`, that names no tools: it keeps every tool. No pair judges those setups.

## Hypothesis: Combined tool-schema pruning and connector gating

- Arm: `reduced-tools-no-mcp-s1`
- Decision: **ship**
- Primary section: `claude-code: baseline-s1 versus reduced-tools-no-mcp-s1`, verdict **ship-eligible**, pooled reduction factor 7.36x

Why: the verdict is ship-eligible. Every task's saving beat its own baseline range (7 of 7), and both arms passed 35 of 35. The same review found it ship-eligible in 100% of its resamples.

It ships through the unattended adapter as the setting that keeps the 6 basic tools and loads no MCP server in print runs the account broker starts, except runs that ask for every tool through their permission mode and name no tools, once the opt-in file and its `prune_tools_and_mcp` switch are both on (see Shipped setup below). The instruction source lists the 6 tools as `pruned_built_in_tools`.

## Hypothesis: Lean static prefix

- Arm: `lean-prefix-s1`
- Decision: **ship**
- Primary section: `claude-code: baseline-s1 versus lean-prefix-s1`, verdict **ship-eligible**, pooled reduction factor 11.19x

Why: the verdict is ship-eligible. Every task's saving beat its own baseline range (7 of 7), and both arms passed 35 of 35. The same review found it ship-eligible in 100% of its resamples.

M3 added this hypothesis. The arm loads only project and local settings, the 6 basic tools and no MCP server. It ships through the unattended adapter. The tested setup needs the opt-in file and its `prune_tools_and_mcp` switch both on, in a print run the account broker starts. With only the opt-in on, such a run gets the skips below on full tools and the default MCP servers, a setup no pair judges (see Shipped setup below). Outside a GitHub Actions job exempted by `exempt_ci_jobs`, an unattended run the broker does not start gets only the hook parts: the Stop gate pass, the silenced SessionStart notes and, when asked, the batching paragraph; with the session-prompts mod on, the mod sends its own notes and no batching paragraph (#2677). The instruction source lists the parts to skip under `skipped_in_unattended_runs`: the SessionStart notes and the open-tasks Stop gate. When this was measured it also listed the user CLAUDE.md and the user rules, which every run now loads. No arm isolated the Stop gate. The arm dropped every user-level setting source, which also leaves out the user settings file with its hooks and plugins; the adapter's list is narrower, so the shipped form keeps more context and its saving is likely smaller. `cold-unattended-s1` measured it at 11.29x against `baseline-s1`, ship-eligible, with 35 of 35 passes on each arm.

Limit: the 11.19x includes the saving of the combined change it is built on. No pre-registered pair judges the lean prefix against the combined change alone, so the share of the saving that comes from skipping the user settings has no verdict.

## Hypothesis: Request-count compression

- Arm: `batched-turns-s1`
- Decision: **drop**
- Primary section: `claude-code: lean-prefix-s1 versus batched-turns-s1`, verdict **no-effect**, pooled reduction factor 1.10x
- Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, verdict **ship-eligible**, pooled reduction factor 12.36x

Why: the arm adds a paragraph on top of the lean prefix that asks the model to plan its searches and reads first and send them together as parallel tool calls. Against the lean prefix, its pre-registered reference arm, the verdict is no-effect: a saving of 41,247 tokens against a noise floor of 59,031. Its 12.36x against the baseline comes almost all from the lean prefix it is built on.

The paragraph stays out of the default setup. The instruction source holds it as `batching_paragraph`, and the adapter sends it only when the opt-in file turns `send_batching_paragraph` on.

`results.md` lists this arm as the best measured arm, selected after the run, because its 12.36x against the baseline is the largest. That row reads the baseline pair. This decision follows the reference pair; see Primary section choice below.

Limit: this drop may be a missed effect (Type II error). In the same review, the bootstrap interval of the saving over the lean prefix ran from about 7k to 73k tokens and did not include 0. No committed script reproduces this interval. The pre-registered verdict stands.

## Hypothesis: Context compaction

- Arm: `tool-output-compaction-s1`
- Decision: **drop**
- Primary section: `claude-code: lean-prefix-s1 versus tool-output-compaction-s1`, verdict **no-effect**, pooled reduction factor 0.93x
- Also cited: `claude-code: baseline-s1 versus tool-output-compaction-s1`, verdict **ship-eligible**, pooled reduction factor 10.39x

Why: against the lean prefix, its pre-registered reference arm, the verdict is no-effect. With the compaction instruction, the arm used 33,569 more input tokens pooled, inside the noise floor of 59,031. Its 10.39x against the baseline comes from the lean prefix it is built on.

## Hypothesis: Output-hygiene instructions

- Arm: `output-hygiene-s1`
- Decision: **drop**
- Primary section: `claude-code: lean-prefix-s1 versus output-hygiene-s1`, verdict **no-effect**, pooled reduction factor 1.00x
- Also cited: `claude-code: baseline-s1 versus output-hygiene-s1`, verdict **ship-eligible**, pooled reduction factor 11.14x

Why: against the lean prefix, its pre-registered reference arm, the verdict is no-effect. With the instruction, the arm used 1,885 more input tokens pooled, inside the noise floor of 59,031. Its 11.14x against the baseline comes from the lean prefix it is built on.

## Limits that apply to every decision

- Reference pairs: the three arms built on the lean prefix (request-count compression, context compaction, output hygiene) named it as their reference arm in the message of commit 77500b1a2, 11 seconds before the first M3 trial. The 11 seconds rests on the commit's own timestamp. The tag `prereg/claude-code-m3-arms` points at that commit and was made after the run, at 01:47 UTC; the commit is not in main's history. The `reference_arm` key and the runner code that reads it reached main after the run (#2672), and the comparison code that uses it came later still (#2674). The decision rule in `comparison_support/decision.py` did not change.
- Primary section choice: the 77500b1a2 message names both comparisons for those three arms and does not say which one decides. This record takes the comparison against the reference arm as primary. That choice was made after the run.
- One measure: every verdict measures the saving in cumulative input tokens, with pass counts as a guard. Requests per trial and output tokens per trial in `results.md` have no verdict, and several dropped arms show lower means on them. For example, request-count compression shows 4.3 requests per trial against 5.3 for the lean prefix, and output hygiene shows 225 output tokens per trial against 281 (output counts are partial).
- Weak success guard: the rule allows one lost pass in 35 trials, and the baselines passed 35 of 35. If a change cut the pass rate from 100% to 95%, it would still pass 34 or more of 35 trials about 47% of the time; at 90%, about 12%. A ship-eligible verdict therefore rules out only large losses in task success. `no-mcp-servers-s1` sat at the allowed loss (34 of 35). Anything the user CLAUDE.md or rules protect that the grader does not check has no measurement.
- One way per idea: request-count compression, context compaction and output hygiene were each tested as one instruction paragraph added to the prompt. A drop covers that paragraph. Other ways to make the same change, such as harness-level compaction, have no verdict.
- Account: the step-1 pre-registration named the direct account. The step-1 and M3 trials ran through the account broker on one account, and the 77500b1a2 message records this change. The broker gives each account its own configuration folder, so the user-level settings that the lean prefix skips came from that folder, and no digest of them is recorded.
- Shipped setup: the setting that ships reaches unattended runs through an opt-in adapter, which sets tools and settings in its own way. The adapter work lands in stacked levels, so the parts it applies grow one pull request at a time. On main at 402e0e79c it passes the open-tasks Stop gate (#2683), silences the SessionStart notes (#2684; the session-prompts mod still sends its notes, #2677), sends the batching paragraph when asked and the session-prompts mod is off (#2686), leaves the user CLAUDE.md and rules out of brokered print runs (#2687), and limits brokered print runs to no MCP servers and the 6 tools plus any tool the run's own allow list names, behind its own `prune_tools_and_mcp` switch, off by default (#2688, #2690). A run in `bypassPermissions` or `auto` mode, or with `--dangerously-skip-permissions`, that names no tools gets no tool limit and still loses its MCP servers (#2704). An eval trial passes `--allowedTools Bash`, so under that switch it gets exactly the 6 tools. A run that passes its own `--settings`, `--bare` or `--restricted` gets none of the launch flags: the CLAUDE.md and rules exclusion and the pruning. With the opt-in's `exempt_ci_jobs` switch on (#2689, off by default), a GitHub Actions job gets none of the adapter parts. `shipped_arms.json` names its arm, `cold-unattended-s1`, pre-registered in #2691. That arm ran 35 trials on Claude Code 2.1.337 with the opt-in and `prune_tools_and_mcp` on, and measured 11.29x against `baseline-s1`, ship-eligible. `results.md` shows it as the claude-code headline (zero configuration) row.
- Baseline timing: the M3 arms reused `baseline-s1` from an earlier run window. The baseline trials started from 22:23 to 23:40 UTC on 2026-12-06, and the M3 trials from 23:55 UTC that day to 00:48 UTC on 2026-12-07. The Lean static prefix ship rests on a pair whose two arms ran in these two windows. The other step-1 treatments ran interleaved with `baseline-s1` in its window, and the three dropped M3 arms ran interleaved with the lean prefix in its window. Step 1 records no user-configuration digest.
- Scope: 7 short tasks on one small fixture project, one host, one evening of runs (about 2.5 hours), one Claude Code version (2.1.337), and one model and effort: `claude-sonnet-5-5` at `medium`. That is ladder step 1; the user chose to start the model ladder on Sonnet. The decisions may not hold on other models, versions or machines.
- ChatGPT step 1, run r3: the run pre-registered in #2740 (tag `prereg/chatgpt-step1-r3`, `user_config_digest` c07c1a5a82a3) stopped at 88 of its 105 trials when the account broker refused a trial for lack of room on the pinned account, at 22:14 UTC on 2026-12-08; its last trial started at 22:13 UTC. Configuration drift then kept it from resuming: after the PC restarted at 23:20 UTC, the Codex app rewrote the shared `config.toml`, the Codex plugin cache was written again, the pinned account's user configuration digest read 9dc21824a783, and the runner refused to resume. Each arm holds 4 of its 5 trials on 5 or 6 of the 7 tasks: `baseline-s1` 30, `no-apps-plugins-s1` 29 and `request-compression-s1` 29. A run that drift blocks is not resumed, even when the configuration later matches again, so the r3 records are not committed. The run starts over from its first trial under a fourth registration, r4, written after two digest reads a minute apart agree. Publishing r3 as an incomplete run was not chosen for two reasons. First, no arm reaches the minimum of 5 trials per task, and `no-apps-plugins-s1` and `request-compression-s1` each lack it on 6 tasks. Second, finishing the 17 open trials under the new configuration would put trials of two configurations in one arm, and arms measured under two configurations are not comparable. The drift came from the Codex Desktop app: after the restart it rewrote `config.toml` at 23:29 UTC and installed the `neon` plugin into the Codex plugin cache again at 23:47 UTC. For r4 the Desktop app stays running, since it may host the user's own work; it started at 00:31 UTC on 2026-12-09. The digest read 9dc21824a783 on five reads before the r4 registration was written, the last two at 02:16:36 and 02:18:00 UTC. The run's drift check is the safety net: if the app changes the configuration again, the r4 run stops, it is not resumed, and r4 is then closed the same way as r3.
- ChatGPT step 1, run r4: the run pre-registered in #2743 (tag `prereg/chatgpt-step1-r4`, `user_config_digest` 9dc21824a783) stopped on configuration drift at its first trial, `request-compression-s1` `fix-rounding-default` t1, at 03:38 UTC on 2026-12-09, with 0 records written. The pinned account's digest read 2d9da9fdd8b9; the only changed parts were the 7 `SKILL.md` files of the `neon` plugin in the Codex plugin cache, all written at 03:38:54 UTC, while `config.toml` was unchanged. The cause is Codex itself: when a session with plugins on starts, Codex 0.174 upgrades each Git marketplace that `config.toml` names. When the remote revision differs from the home's copy under `.tmp/marketplaces`, it clones the marketplace again and reinstalls every configured plugin from it into `plugins/cache`, which the account homes share. The r4 trial's own Codex session did this at launch. The same mechanism explains the 23:47 UTC rewrite the r3 bullet attributes to the Desktop app: a headless Codex session under another home that shares the plugin cache started at 23:47:06 UTC, that home's marketplace copy was replaced at 23:47:13 UTC, and the `neon` files were written at 23:47:19 UTC. The fix: every Codex launch names each Git marketplace of its home a local marketplace at the folder Codex already installed it in, when its name is a bare TOML key and that folder exists (`--config marketplaces.<name>.source_type=local` and `--config marketplaces.<name>.source=<home>/.tmp/marketplaces/<name>`, added by the relay for the home the broker chose). The same marketplaces and plugins load, the prompt Codex builds is unchanged, and no launch upgrades a Git marketplace or force-reinstalls its plugins. Codex's sync of its own curated plugin repository also runs at session start, and the freeze leaves it on. Codex still installs a configured plugin whose version in the home's marketplace folder differs from the one in the cache, so r5 starts only when the pinned home's folder matches the cache. The user-config digest stays as strict as before, and nothing in the live Codex homes is edited. A command that drops the user's config file gets no overrides. The fix moves `suite_runner_digest`, so the claude-web step 1 pin (that run is complete) and the r4 pin (closed here) stop matching by design. The hold on merges was lifted while no ChatGPT run holds records, and it holds again from the tag of r5, the fifth registration. A Codex session under another home can still sync and rewrite the shared cache during a run, so the run's drift check stays the safety net.
- ChatGPT step 1, run r5: the fifth registration is written from main at c7dbafdd4 (#2746), after the Codex marketplace freeze of #2745. The runner digest moved twice since r4, with #2745 and with #2746, which adds the claude-daytoday suite to `trial_support/suite_cli.py`; no arm, task, seed, grader digest or trial count changes. Before the registration, a check of the pinned account's Codex home compared each enabled plugin's version in its marketplace folder with the active version in `plugins/cache`, by the rules the Codex 0.174 source uses to decide a reinstall at session start, and found no difference. The installed Codex CLI is now 0.175.0, which the registration records; the check was not re-derived from the 0.175 source. The same check runs again right before the run. The user configuration digest read e8f7ba60397f at 09:29:57 and 09:31:12 UTC. Codex's sync of its own curated plugin repository is not covered by that check, so the run's drift check stays the safety net. Merges hold from this registration's tag to the run's last trial.
