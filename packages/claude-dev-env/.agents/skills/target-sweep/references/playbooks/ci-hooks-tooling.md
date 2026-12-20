# CI, hooks & tooling

Shorten workflow and hook latency, collapse duplicate checks, and fail closed on policy, boundary, and regression drift across `python-automation` and `claude-dev-env`.

Follow [`../inverse-trust-pyramid.md`](../inverse-trust-pyramid.md) throughout this sweep; do not restate its layers, mantras, or benchmark rules here.

## Use when

Run this playbook when a target touches any of these paths or triggers:

- `python-automation`: `.github/workflows/`, `.github/ci/`, `.claude/hooks/`, `.claude/hillclimb/`, `scripts/`, `tools/`.
- `claude-dev-env`: `.github/workflows/`, `.github/ci/`, `.github/scripts/`, `packages/claude-dev-env/hooks/`, `.claude/hooks/`, `packages/claude-dev-env/bin/`, `scripts/`, `config/`.
- Triggers: slow or queued CI runs, slow or flaky hooks, duplicate workflow steps, PR check or readiness failures, App-identity routing, merge-queue stalls, skill or installer drift, or CLI wrapper bugs.

## Baseline & P95 target

Freeze one repeatable harness per [`../inverse-trust-pyramid.md`](../inverse-trust-pyramid.md) before editing, and record:

- **Workflow duration:** queue wait and run duration P50/P95 per changed workflow.
- **Hook firing latency:** cold and warm invocation P50/P95; keep P95 < `100 ms` per hook on normal calls.
- **API calls per sweep:** REST and GraphQL request count and App token usage per run.
- **Duplicate check-step count:** repeated setup, lint, or test steps across workflows and hook scripts.
- **Error / timeout rate:** nonzero exits, retries, budget starvations, and stranded queued runs (target `0`).
- **Named limiter:** state whether sequential API calls, cold installs, or listener contention dominates P95.

## Consolidate & cut

Delegate the first pass to `cleanup` (aim for 90% deleted or 90% faster; stop at the first failing gate):

- Merge duplicate workflow steps into reusable workflows (for example `binary-optimization-reusable.yml`, `instruction-pairs-reusable.yml`) or shared `.github/ci/` and `.github/scripts/` helpers.
- Collapse redundant hook wrappers into one dispatcher per event (matching `python-automation`'s `pre_tool_use_gates.py` and `claude-dev-env`'s `managed_native_hook_launcher.mjs`) and delete unused shims.
- Batch GitHub REST and GraphQL reads with `per_page=100` pagination and scoped fields inside App token budgets; never loop per PR when one query covers the set.
- Cache dependencies and Python/Node interpreters keyed by lockfile and config hashes instead of cold-installing per job.
- Parallelize independent CI shards and local checks within self-hosted runner and listener headroom limits.

## Structural guards

Turn recurring CI and hook failures into failing checks, not prose warnings:

- **PR metadata:** fail closed on missing PR template markers, headings, or title rules (`scripts/check_pr_description.py`, `.github/workflows/pr-check.yml`).
- **Pinning:** reject unpinned third-party actions and unpinned interpreter versions (respect `packages/claude-dev-env/hooks/test_python_floor.py` and repo pinning rules).
- **Least privilege:** require explicit `permissions:` blocks on every workflow and job so tokens never inherit write defaults.
- **Skill & registry drift:** fail when `verify*` skills go unregistered or when `README.md`, `installable-surfaces.manifest.json`, `ever-shipped-skills.mjs`, or `ever-registered-hooks.mjs` drift from disk.
- **Hook regressions:** gate hook changes on replay against recorded incident cases (for example `python-automation`'s `.claude/hillclimb/hook_replay.py` and `.claude/hillclimb/incidents/cases/`).
- **Bypass bans:** reject `--no-verify` and similar gate-skipping flags statically and in pre-tool hooks.

## Testing net

Prove invariants with machine-checked tests before finishing:

- **Property tests:** run `hypothesis` or `fast-check` over hook boundary, path, shell-quoting, PR title, and PR description parsers with adversarial inputs (spaces, Windows paths, `&`, quotes, empty or oversize strings).
- **Workflow YAML contract tests:** assert permissions, triggers, concurrency, `gh` invocations, and step wiring offline with stubbed `gh` (matching `.github/ci/test_merge_queue_workflows.py`, `test_arm_auto_merge_workflow.py`, and `python-automation`'s `.github/ci/test_switch_codex_model_workflow.py`).
- **Hook replay tests:** replay real past incidents under isolated `HOME`, `transcript_path`, and temp state directories so live sessions stay untouched.
- **End-to-end local check runs:** execute the real local check and pre-PR scripts (such as `python-automation`'s `scripts/check_local_hooks.py`, `claude-dev-env`'s `scripts/check_pr_description.py`, and `.agents/skills/verify/scripts/verify-installer.mjs`) and assert exact exit codes and outputs.

## Verify & handoff

- Re-run the frozen P95 harness and confirm before/after deltas with zero errors and identical work performed.
- Update owning verification docs when contracts or commands change: `python-automation`'s `.claude/skills/verify/ci.md` and `hooks.md`; `claude-dev-env`'s `packages/claude-dev-env/.agents/skills/repairing-hook-boundaries/`, `.agents/skills/verify/features/repository-claude-hooks.md`, `hook-lifecycle.md`, `merge-readiness.md`, and repo PR check docs.
- Run `deslop` and `no-comments` on the diff to strip hack excuses and redundant comments.
- Finish with `suggest` naming the single highest-impact follow-up.

## Pitfalls

- **Windows `gh` lookup:** `subprocess.run(["gh", ...])` can miss `gh.cmd` on Windows; resolve the executable with `shutil.which` (or shared `gh` shim helpers) before spawning.
- **`cmd.exe` query splitting:** unquoted URLs containing `&per_page=100` split inside `cmd.exe` at `&`; pass argv lists without `shell=True`, use `-F per_page=100`, or quote explicitly.
- **Wrong review-reply identity:** posting review replies or comments under a personal login breaks App attribution and audit gates; route automated replies through bot App workflows (for example `python-automation`'s `comment-as-app.yml` and `open-pr-as-app.yml`, or `claude-dev-env`'s `open-pr-as-app.yml`).
- **Start-context description ceilings:** lengthening skill descriptions or `SessionStart` context trips CI projection and context-budget tests; check length budgets before editing and trim prose instead of raising ceilings.
