# Step 1: Strip autonomy blockers and draft `CURRENT_PROMPT`

Before entering the judge loops, eliminate anything that lets the execution agent pause mid-run, drop scope, or exit without an open PR:

* Mid-run checkpoints: Never output a gap table or plan and wait for confirmation. Run the read-only audit silently and put the table in the PR body.
* Interactive Q&A gates: Never ask clarifying questions or negotiate what to skip. Infer from the repo, git history, CI, and live docs; pick the safest reversible default and log it under `Assumptions` in the PR body.
* Per-edit approval loops: Never pause after diffs for sign-off. Commit atomically on an isolated branch and put the rationale in each commit message.
* Push and PR bans: Explicitly authorize `git push` to the feature branch and PR creation. Restrict only destructive actions (mutating the default branch, merging without instruction, publishing releases, printing secrets). Keep any push or branch restriction that the target repository's own instructions set, and limit the push authorization to the feature branch the run creates.
* Verification escape hatches: Require local clean-room dual proof (positive passing case and negative deliberately broken case) or pushing to trigger CI, inspecting logs, and iterating until green.
* Early bailouts on friction: Keep the anti-cheat rule (never weaken checks), but require root-cause debugging and retries. Escalate only missing external auth or admin UI permissions after pushing completed work.

Include in `CURRENT_PROMPT` scaled to blast radius:

* Always: Strict PR Exit Contract, Declarative Target State, Autonomous Ambiguity Resolution, Anti-Cheat Recovery.
* Stateful work (code, configs, data, infra): Silent Read-Only Audit with Privacy Redlines, Isolated Branch/Worktree Execution, Clean-Room Dual Proof.
* Fast-moving tools or strict boilerplate: Ground-Truth Override (current version and live docs beat stale prompt text) and Verbatim Artifacts.

Each named component means:

* Strict PR Exit Contract: the run ends only with a pushed branch and an open pull request, or with a named blocker that stops it.
* Declarative Target State: the prompt states the end state to reach and leaves the route to the agent.
* Autonomous Ambiguity Resolution: where the spec is unclear, the agent takes the most reasonable reading, logs it under `Assumptions`, and continues.
* Anti-Cheat Recovery: the agent never weakens, skips, or deletes a check to get green; it fixes the cause.
* Silent Read-Only Audit with Privacy Redlines: the agent inspects the target read-only before any change, reports nothing mid-run, and never prints secrets or personal data.
* Isolated Branch/Worktree Execution: the work happens on a new branch or worktree, so the main checkout stays untouched.
* Clean-Room Dual Proof: the change is proven by one passing case and one deliberately broken case, both run from a clean state.
* Ground-Truth Override: current official docs and live versions beat stale text in the prompt.
* Verbatim Artifacts: names, IDs, and quoted text the user supplied are copied exactly as given.

Keep exact repo paths, commands, and IDs inside `CURRENT_PROMPT` (leaving brackets only for unknowns not supplied). Hold internally as `CURRENT_PROMPT`.
