# Code Review Rules

Read [docs/review/review.md](docs/review/review.md) before reviewing this repository.
Apply current changed repository instructions before copied hosted policy.

Do not add code comments. Preserve existing comments. Docstrings remain allowed. When a change touches code that an existing comment describes or is attached to, remove that comment. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task. Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed. Full rule: [CODE_RULES.md](packages/claude-dev-env/docs/CODE_RULES.md#comment-preservation).

Banned word: real. Never write real, really, or real-world in chat, commits, PRs, docs, comments, headings, or identifiers. This ban has no exception. Swapping in actual, actually, genuine, or true is the same move; delete the word or name the evidence instead (failing check, log line, number, file:line). Full rule: [banned-word.md](packages/claude-dev-env/docs/agents-guidance/banned-word.md).

# Operator rules and what enforces them

| Rule | Enforced by |
| --- | --- |
| Find the route inside the session's own access before sending work to the operator's PC, a pasted secret, or a new service. | `open_tasks_stop_gate.py` operator-route note on the next prompt ([#2882](https://github.com/jl-cmd-projects/claude-dev-env/pull/2882)) |
| In a cloud session, move to a checkout outside `.claude/worktrees/` with `cd` in Bash; `EnterWorktree` there stops the run on a permission prompt. | `hooks/lifecycle/enter_worktree_origin_prefetch.py` denies the call and names the `cd` command |
| Ask the operator only for what a needed ask allows; do every reversible step yourself. | `hooks/blocking/ask_judge.py` on every ask tool, and the stop judge, both reading `hooks/hooks_constants/stop_judge_constants.py` |
| A helper agent asks the operator nothing; its questions go to the session that started it. | `hooks/started_session.py` finds that session; `hooks/blocking/ask_judge.py` answers the question tool with the route, and `hooks/blocking/final_reply_gate.py` lets a turn that ends on a question carry on once |
| A handoff carries the full contents of every file it names that only this machine holds. | `hooks/blocking/handoff_packet_gate.py` denies the handoff; `hooks/blocking/handoff_packet.py build` writes the contents in |
| A closing reply stays at 80 words or fewer outside code, unless the user asked for detail or an explanation, and repeats no clause of the turn's `wrap_up` recap or ask. | `hooks/blocking/final_reply_gate.py` `closing_reply_budget_finding` names the one rule the reply broke in a note on the next prompt, through `hooks/reply_findings.py` |
| Every Open button on the work board opens its item's own thread or task, never a channel page. | `packages/claude-dev-env/.agents/skills/work-board/board_core.js` builds every link from the item's ids and refuses a record that carries a link; `board_links.test.mjs` fails a core that sends items to their channel page |
| Keep one task list item per outcome, about 50 characters, with detail in the description. | `hooks/blocking/task_subject_length_gate.py` denies a subject over 80 characters and an open list over 400 characters in all |
| Every shipped skill with `disable-model-invocation: true` carries `agents/openai.yaml` with exact `policy:\n  allow_implicit_invocation: false\n`, and every skill carrying `allow_implicit_invocation: false` sets `disable-model-invocation: true`. | `packages/claude-dev-env/scripts/repository_checks/cross_harness_skill_policy.py` (`cross-harness-skill-policy`), run by `repository_policy.py` locally via `check.ps1` and in CI (`committed-tree`) |
| Register Antigravity skills through `packages/claude-dev-env/bin/skill-invocation-policy.mjs` (`skills.json`) only; no other production script links into `.gemini/config/skills` or writes `skills.json` directly. | `packages/claude-dev-env/scripts/repository_checks/cross_harness_skill_policy.py` (`cross-harness-skill-policy`), run by `repository_policy.py` locally via `check.ps1` and in CI (`committed-tree`) |
| The background turn review stays out of chat replies. | `hooks/blocking/turn_review_state.py` takes dismissals from a file, so no reply line works; `test_turn_review_gate.py` covers it |
| The background turn review covers only edits made in the session's own checkout, never commits pulled from the default branch. | `pulled_default_tip` in `hooks/blocking/turn_review_snapshot.py`; `test_turn_review_gate.py` covers it |
| Give a mod a new version number with every change to the files it ships, preview commits included. Keep `preview` in the name of a branch people load before it merges. | `packages/claude-dev-env/scripts/repository_checks/mod_version.py` (`mod-version`) refuses a number that an earlier commit, or a branch with `preview` in its name, gave to other files, run by `repository_policy.py` locally via `check.ps1` and in CI (`committed-tree`) |
| Shared skills under `~/.agents/skills` load once in Codex without changing other apps. | `packages/claude-dev-env/bin/codex-dedup-skills.mjs` writes a managed `[[skills.config]]` block in `CODEX_HOME/config.toml` on full install (`!selectedGroups`); `codex-dedup-skills.test.mjs` verifies it |
