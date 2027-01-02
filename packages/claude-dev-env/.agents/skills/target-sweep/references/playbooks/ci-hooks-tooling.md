# CI, hooks & tooling

Apply [../shared-rules.md](../shared-rules.md) and [../inverse-trust-pyramid.md](../inverse-trust-pyramid.md).

## Use when

- Companion repo: `.github/workflows/`, `.github/ci/`, `.claude/hooks/`, `.claude/hillclimb/`, `scripts/`, `tools/`.
- `claude-dev-env`: `.github/{workflows,ci,scripts}/`, `packages/claude-dev-env/{hooks,bin,.agents/skills}/`.
- Triggers: slow/queued CI, flaky hooks, duplicate steps, PR checks, App identity, merge-queue stalls, drift, CLI bugs.

## Baseline & P95 target

- Workflow queue wait and run duration P50/P95 per changed workflow.
- Hook cold/warm latency P50/P95 (keep normal-call P95 < `100 ms`).
- REST/GraphQL calls and App token usage per run, duplicate check-step count, error/timeout rate (`0`).
- Limiter: sequential API calls, cold installs, or listener contention.

## Consolidate & cut

- Merge steps via reusable workflows (`binary-optimization-reusable.yml`, `instruction-pairs-reusable.yml`).
- Collapse hook wrappers: companion `pre_tool_use_gates.py`, `managed_native_hook_launcher.mjs`.
- Batch GitHub reads with `per_page=100` pagination and scoped fields.
- Drop installs no step uses, then store the rest by lockfile hash.
- Parallelize independent shards within self-hosted runner and listener headroom.

## Structural guards

- PR metadata: `scripts/check_pr_description.py` and `.github/workflows/pr-check.yml`.
- Pinning: pin actions and Python floors (`test_python_floor.py`).
- Least privilege: explicit `permissions:` on every workflow and job.
- Drift (enforced): `ever-shipped-skills.mjs`, `ever-registered-hooks.mjs` via their `.test.mjs` suites.
- Drift (manual, unbacked): `README.md` rows and `verify*` list; `installable-surfaces.manifest.json` tracks dirs.
- Hook replay & bypass ban: replay incident fixtures; reject `--no-verify` statically and in pre-tool hooks.

## Testing & verify

- Property tests: adversarial spaces, Windows paths, `&`, quotes, empty/oversize inputs on hook/PR parsers.
- Workflow contracts: stub `gh` (`test_merge_queue_workflows.py`, `test_arm_auto_merge_workflow.py`).
- Companion contract: `test_switch_codex_model_workflow.py`.
- Replay hooks in isolated `HOME`, `transcript_path`, temp state; run `check_pr_description.py`, `verify-installer.mjs`.
- Verify docs: `ci`/`hooks`; `repairing-hook-boundaries/`, `hook-lifecycle.md`, `merge-readiness.md`.
- Hook map: `repository-claude-hooks.md`.

## Pitfalls

- `subprocess.run(["gh", ...])` can miss `gh.cmd` on Windows; resolve with `shutil.which` first.
- Unquoted `&per_page=100` splits in `cmd.exe`; use argv lists (`shell=False`) or `--method GET -F per_page=100`.
- Personal logins break App attribution; use `comment-as-app.yml` / `open-pr-as-app.yml`.
- Long skill descriptions or `SessionStart` hooks trip context ceilings; measure before editing.
