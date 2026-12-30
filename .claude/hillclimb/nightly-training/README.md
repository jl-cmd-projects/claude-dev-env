# Nightly setup training loop

Harvests merged fix pull requests into sealed train and holdout tasks with hidden tests, compares candidate `claude-dev-env` setups in pairs by plan dollars per passed task with `max_pass_rate_drop = 0.0`, prunes components that earn nothing, and verifies winners once on unseen holdout fixes.

## Metric and holdout predicate

Primary metric: lower plan dollars per passed task (`total_usd / passes`, reported alongside `passes / total_usd`) with pass rate at or above baseline (`max_pass_rate_drop = 0.0`). A task passes only when its hidden tests pass in the separate grader.

Holdout predicate: on fixes merged on or after the cut-off date, the winning setup passes at least as many tasks as `current-default` at no more than a quarter of the dollar cost per passed task.

## Components

- `models.py`: immutable records (`TaskSpec`, `HiddenTestBundle`, `SetupConfig`, `TrialOutcome`, `ReactionHypothesis`, `PairedVerdict`).
- `task_harvester.py`: harvests merged fix commits touching production code and tests, sanitizes prompts, and writes LF-normalized `test.patch` and `gold.patch` into `train_tasks/`, `grader_vault/train/`, and `holdout_vault/`.
- `pricing.py`: exact `Decimal` plan-dollar pricing across uncached input, cache write, cache read, and output tokens.
- `setup_config.py`: discovers `claude-dev-env` hooks, rules, skills, and plugins, defines `current-default` and `bare-install` baselines, materializes isolated candidate setups, and builds `--setting-sources ""` Claude CLI flags.
- `sandbox.py` & `docker/Dockerfile.task`: exports single-commit workspaces via `git archive <base_commit>` with no remotes or history and optionally runs grading inside `--network=none` Docker containers.
- `grader.py`: digest-verifies hidden patches, applies LF bytes with `git apply --whitespace=nowarn -`, resolves `python3` to `sys.executable`, and certifies tasks in one checkout.
- `paired_stats.py`: paired tasks-per-dollar gain, exact two-sided McNemar p-value, 95% bootstrap CIs, and `keep` / `revert` / `inconclusive` verdicts.
- `state.py`: atomic JSON writes, split-validated task loading, trial checkpoints, pause/resume sentinels, user reactions, and `decision.tsv`.
- `executor.py`: headless Claude Code trial runner, `account_broker.py` exit-code/report handling, and stream-json token parsing.
- `proposals.py`: ordered search and binary-ablation proposals from the incumbent and user reactions.
- `nightly_loop.py`: quota-aware, spend-capped nightly sessions via `account_broker.py` plus pause/resume/status/reaction CLI commands.
- `holdout_runner.py`: one-way holdout evaluator against `current-default` and `bare-install`.
- `auto_publish.py`: automatic holdout gate, isolated worktree setup diffing, and draft pull request publishing for verified winners.
- `setup_host.py`: prerequisite checks, offline Docker image build, and parallel split certification with caching.
- `Install-NightlyTrainingTask.ps1`: Windows 11 Task Scheduler helper (`-Status`, `-Pause`, `-Resume` unprivileged; UAC only for `-Install`/`-Remove`).

## Windows 11 usage

1. Harvest and certify sealed train and holdout tasks:

```powershell
python .claude/hillclimb/nightly-training/setup_host.py --repo-root . --data-dir "$HOME\cde-nightly-training" --cutoff-date 2026-12-18T00:00:00Z --skip-docker
```

2. Run one baseline-only live check through `account_broker.py`:

```powershell
python .claude/hillclimb/nightly-training/nightly_loop.py --repo-root . --train-tasks-dir "$HOME\cde-nightly-training\sealed-tasks\train_tasks" --train-vault-dir "$HOME\cde-nightly-training\sealed-tasks\grader_vault\train" --state-dir "$HOME\cde-nightly-training\nightly-state" --baseline-only --pairs-per-verdict 1 --max-spend-per-account-usd 2.00 --account-broker packages/claude-dev-env/scripts/account_broker.py
```

3. Install the nightly 2:00 AM scheduled task (UAC on install/remove only):

```powershell
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 -DataDir "$HOME\cde-nightly-training" -StartTime 02:00 -MaxSpendPerAccountUsd 2.00
```

4. Check status, pause, resume, or add a reaction hypothesis (unprivileged):

```powershell
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 -Status
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 -Pause -Reason "pausing during release week"
pwsh -File .claude/hillclimb/nightly-training/Install-NightlyTrainingTask.ps1 -Resume
python .claude/hillclimb/nightly-training/nightly_loop.py --state-dir "$HOME\cde-nightly-training\nightly-state" --add-reaction --reaction-note "Drop verbose rule" --drop-rule some-rule.md
```

5. Run the one-way sealed holdout check and test suite:

```powershell
python .claude/hillclimb/nightly-training/holdout_runner.py --repo-root . --holdout-vault-dir "$HOME\cde-nightly-training\sealed-tasks\holdout_vault" --candidate-config "$HOME\cde-nightly-training\nightly-state\incumbent.json" --out-dir "$HOME\cde-nightly-training\holdout-report" --account-broker packages/claude-dev-env/scripts/account_broker.py
python -m pytest -q -p no:cacheprovider .claude/hillclimb/nightly-training/tests
```

## Automatic holdout verification and draft pull request publishing

Pass `--auto-publish` and `--holdout-vault-dir` to `nightly_loop.py` (enabled by default in `Install-NightlyTrainingTask.ps1`) so any nightly session ending with a winning incumbent runs the one-way holdout check at `--publish-min-gain` (default `1.10`). Verified winners apply dropped hooks, rules, skills, and a winner JSON record in an isolated temporary git worktree, push `chore/nightly-trim-<digest>`, and open a draft pull request while recording processed digests in `published_digests.json`. Use `--dry-run-publish` to write the pull request draft locally without touching git or GitHub.
