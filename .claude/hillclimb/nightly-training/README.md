# Nightly setup training loop

This directory runs the nightly training loop for `claude-dev-env` on Windows 11 and Linux. It harvests merged fix pull requests into sealed tasks with hidden tests, compares candidate setups in pairs by plan dollars per passed task while keeping `pass_rate_delta` at or above zero, prunes hooks, rules, and skills that earn nothing, and verifies winners once against sealed holdout fixes merged after the cut-off date.

## Goal and metric

Primary metric: lower plan dollars per passed task (`total_usd / passes`, reported alongside `passes / total_usd`) with pass rate at or above baseline (`max_pass_rate_drop = 0.0`). A task passes only when the original pull request's hidden tests pass in a separate grader.

Final holdout predicate: on unseen fixes merged on or after the cut-off date, the winning setup passes at least as many tasks as `current-default` at no more than a quarter of the dollar cost per passed task.

## Components

- `models.py`: immutable records for `TaskSpec`, `HiddenTestBundle`, `SetupConfig`, `TrialOutcome`, `ReactionHypothesis`, and `PairedVerdict`.
- `task_harvester.py`: harvests merged fix commits that change both production code and tests, sanitizes prompts, and writes LF-normalized `test.patch` and `gold.patch` into `train_tasks/` + `grader_vault/train/` and `holdout_vault/`.
- `pricing.py`: prices uncached input, cache write, cache read, and output tokens in exact `Decimal` plan dollars for model aliases (`opus`, `sonnet`, `haiku`, `fable`) and versioned IDs.
- `setup_config.py`: enumerates hooks, rules, skills, and local plugins in `claude-dev-env`, defines `current-default` and `bare-install` baselines (default model `opus`), materializes isolated candidate plugin directories and `rules_prompt.md`, and builds `--setting-sources ""` Claude CLI invocations.
- `sandbox.py` and `docker/Dockerfile.task`: exports single-commit workspaces from `git archive <base_commit>` with no remotes or future commits and optionally runs grading inside `--network=none` Docker containers.
- `grader.py`: digest-verifies hidden patches, pipes raw UTF-8 LF bytes to `git apply --whitespace=nowarn -`, resolves `python3` to `sys.executable` for local Windows runs, and certifies tasks in a single checkout (`fail_at_base` then `pass_at_gold`).
- `paired_stats.py`: computes paired tasks-per-dollar gain, exact two-sided McNemar p-value, 95% paired bootstrap confidence intervals, and `keep` / `revert` / `inconclusive` verdicts with `max_pass_rate_drop = 0.0`.
- `state.py`: atomic JSON writes, split-validated task loading, trial checkpoints, pause/resume sentinels, user reactions, and `decision.tsv` logging.
- `executor.py`: headless Claude Code trial runner, `account_broker.py` exit-code and report handling, and stream-json token usage parsing.
- `proposals.py`: ordered search and binary-ablation candidate proposal generation from the current incumbent and user reactions.
- `nightly_loop.py`: runs quota-aware, spend-capped nightly sessions via `account_broker.py`, regenerates proposals after every `keep` verdict, and exposes pause/resume/status/reaction CLI commands.
- `holdout_runner.py`: one-way holdout evaluator that reads only `holdout_vault/` and checks the final target against `current-default` and `bare-install`.
- `Install-NightlyTrainingTask.ps1`: Windows 11 Task Scheduler helper. Runs `-Status`, `-Pause`, and `-Resume` unprivileged and spawns a UAC prompt only for `-Install` and `-Remove`.

## Windows 11 usage

1. Harvest and certify sealed train and holdout tasks:

```powershell
python .claude/hillclimb/nightly-training/setup_host.py `
  --repo-root . `
  --data-dir "$HOME\cde-nightly-training" `
  --cutoff-date 2026-12-18T00:00:00Z `
  --skip-docker
```

2. Run one baseline-only live check through `account_broker.py`:

```powershell
python .claude/hillclimb/nightly-training/nightly_loop.py `
  --repo-root . `
  --train-tasks-dir "$HOME\cde-nightly-training\sealed-tasks\train_tasks" `
  --train-vault-dir "$HOME\cde-nightly-training\sealed-tasks\grader_vault\train" `
  --state-dir "$HOME\cde-nightly-training\nightly-state" `
  --baseline-only `
  --pairs-per-verdict 1 `
  --max-spend-per-account-usd 2.00 `
  --account-broker packages/claude-dev-env/scripts/account_broker.py
```

3. Install the nightly 2:00 AM scheduled task (prompts for UAC only on install or remove):

```powershell
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 `
  -DataDir "$HOME\cde-nightly-training" `
  -StartTime 02:00 `
  -MaxSpendPerAccountUsd 2.00
```

4. Check status, pause, resume, or log a reaction hypothesis (all run unprivileged):

```powershell
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 -Status
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 -Pause -Reason "pausing during release week"
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 -Resume

python .claude/hillclimb/nightly-training/nightly_loop.py `
  --state-dir "$HOME\cde-nightly-training\nightly-state" `
  --add-reaction `
  --reaction-note "Drop verbose rule to cut prompt tokens" `
  --drop-rule some-rule.md
```

5. Run the one-way sealed holdout check once training converges:

```powershell
python .claude/hillclimb/nightly-training/holdout_runner.py `
  --repo-root . `
  --holdout-vault-dir "$HOME\cde-nightly-training\sealed-tasks\holdout_vault" `
  --candidate-config "$HOME\cde-nightly-training\nightly-state\incumbent.json" `
  --out-dir "$HOME\cde-nightly-training\holdout-report" `
  --account-broker packages/claude-dev-env/scripts/account_broker.py
```

6. Run the test suite:

```powershell
python -m pytest -q -p no:cacheprovider .claude/hillclimb/nightly-training/tests
```
