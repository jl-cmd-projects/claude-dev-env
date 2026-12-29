# Nightly setup training loop

This directory contains the nightly training loop for `claude-dev-env`. It converts merged fix pull requests into sealed tasks with hidden tests, compares candidate setups in pairs by finished tasks per plan dollar, prunes hooks, rules, and skills that earn nothing, and checks the winner once against sealed holdout fixes merged after the cut-off date.

## Goal and metric

Primary metric: finished tasks per plan dollar (`passes / total_usd`), where a task finishes only when the original pull request's hidden tests pass in a separate grader.

Final holdout predicate: on fixes merged on or after the cut-off date, the winning setup finishes at least as many tasks as `current-default` at no more than a quarter of the dollar cost per finished task (at least 4x finished tasks per plan dollar).

## Components

- `models.py`: immutable records for `TaskSpec`, `HiddenTestBundle`, `SetupConfig`, `TrialOutcome`, and `PairedVerdict`.
- `task_harvester.py`: harvests merged fix commits that change both production code and tests, sanitizes prompts, and writes `train_tasks/` + `grader_vault/train/` for pre-cutoff fixes and `holdout_vault/` for post-cutoff fixes.
- `pricing.py`: prices uncached input, cache write, cache read, and output tokens in exact `Decimal` plan dollars. Includes `--reprice-token-reduction` to re-price committed trials in `.claude/hillclimb/token-reduction/`.
- `setup_config.py`: enumerates all hooks, rules, skills, and local plugins in `claude-dev-env`, defines the `current-default` and `bare-install` baselines, and materializes any candidate into an isolated `CLAUDE_CONFIG_DIR`.
- `sandbox.py` and `docker/Dockerfile.task`: builds single-commit workspaces from `git archive <base_commit>` with no remotes or future commits and runs commands inside `--network=none` Docker containers.
- `grader.py`: digest-verifies hidden `test.patch` and `gold.patch` from the separate vault, applies only the submitted `production_paths` diff plus `test.patch`, runs the hidden test commands, and certifies tasks (`fail_at_base` and `pass_at_gold`).
- `paired_stats.py`: computes paired tasks-per-dollar gain, exact two-sided McNemar p-value, 95% paired bootstrap confidence intervals, and `keep` / `revert` / `inconclusive` verdicts.
- `nightly_loop.py`: runs quota-bounded nightly sessions (default 2 verdicts per night, 200 interleaved pairs per verdict), resumes from `trials.jsonl` after quota pauses, and logs every decision to `decision.tsv`.
- `holdout_runner.py`: one-way holdout runner that reads only `holdout_vault/` and checks the final 4x predicate against both `current-default` and `bare-install`.

## Usage

1. Build the offline task container image:

	docker build -t cde-sealed-task:latest -f .claude/hillclimb/nightly-training/docker/Dockerfile.task .

2. Harvest 300+ merged fix pull requests into sealed train and holdout vaults (keep `holdout_vault` outside the training agent's directory):

	PYTHONPATH=.claude/hillclimb/nightly-training python3 .claude/hillclimb/nightly-training/task_harvester.py \
		--repo-root . \
		--out-dir /var/tmp/cde-sealed-tasks \
		--cutoff-date 2026-12-18T00:00:00Z

3. Run one quota-bounded nightly training session (repeatable via cron or Task Scheduler):

	PYTHONPATH=.claude/hillclimb/nightly-training python3 .claude/hillclimb/nightly-training/nightly_loop.py \
		--repo-root . \
		--train-tasks-dir /var/tmp/cde-sealed-tasks/train_tasks \
		--train-vault-dir /var/tmp/cde-sealed-tasks/grader_vault/train \
		--state-dir /var/tmp/cde-nightly-state \
		--pairs-per-verdict 200 \
		--max-verdicts 2 \
		--docker-image cde-sealed-task:latest \
		--account-broker packages/claude-dev-env/scripts/account_broker.py

4. Run the one-way final check on the sealed holdout vault once training converges:

	PYTHONPATH=.claude/hillclimb/nightly-training python3 .claude/hillclimb/nightly-training/holdout_runner.py \
		--repo-root . \
		--holdout-vault-dir /var/tmp/cde-sealed-tasks/holdout_vault \
		--candidate-config /var/tmp/cde-nightly-state/incumbent.json \
		--out-dir /var/tmp/cde-holdout-report \
		--docker-image cde-sealed-task:latest \
		--account-broker packages/claude-dev-env/scripts/account_broker.py

5. Run the test suite:

	python3 -m pytest -q -p no:cacheprovider .claude/hillclimb/nightly-training/tests
