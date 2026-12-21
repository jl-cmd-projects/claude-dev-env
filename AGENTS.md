# Code Review Rules

Read [docs/review/review.md](docs/review/review.md) before reviewing this repository.
Apply current changed repository instructions before copied hosted policy.

Do not add code comments. Preserve existing comments. Docstrings remain allowed.
When a change touches code that an existing comment describes or is attached to, remove that comment in the same change and carry its meaning through clear names and structure. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task.
Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed. Do not add or justify them.

Banned word: real

Never write real, really, or real-world. Not in chat, not in a commit message, not in a pull request body, not in a comment, not in documentation, not in a heading, not in a variable name. This ban has no exception. Emphasis is not an exception. Contrast with a test, a mock, a fixture, or a hypothetical is not an exception. Insisting that something is genuine is not an exception.

Every sentence carrying real says the same thing without it. `One real failure` is `one failure`. `The real cause` is `the cause`. `Really fast` is `fast`, or the measured number. `Real users` is `users`. `A real bug, not a flake` is `a bug`, followed by the evidence that rules out a flake.

Delete the word, then read the sentence. When it still says what you meant, you are done. When something is missing, the missing part is evidence, so name the evidence. The failing check. The log line. The measured number. The file and the line.

Swapping in actual, actually, genuine, or true is the same move, and each is banned with it. So is the invented contrast that invites the word back, such as "not a hypothetical problem but a problem".

# Operator rules and what enforces them

| Rule | Enforced by |
| --- | --- |
| Find the route inside the session's own access before sending work to the operator's PC, a pasted secret, or a new service. | `open_tasks_stop_gate.py` operator-route hold ([#2882](https://github.com/jl-cmd-projects/claude-dev-env/pull/2882)) |
| Ask the operator only for what a needed ask allows; do every reversible step yourself. | The ask judge `prompt` hook on every ask tool, and the stop judge, both reading `hooks/hooks_constants/stop_judge_constants.py` |
| A handoff carries the full contents of every file it names that only this machine holds. | `hooks/blocking/handoff_packet_gate.py` denies the handoff; `hooks/blocking/handoff_packet.py build` writes the contents in |
| A closing reply stays at 80 words or fewer outside code, unless the user asked for detail or an explanation, and repeats no clause of the turn's `wrap_up` recap or ask. | `hooks/blocking/final_reply_gate.py` `closing_reply_budget_finding` names the one rule the reply broke in a note on the next prompt, through `hooks/reply_findings.py` |
| Every Open button on the work board opens its item's own thread or task, never a channel page. | `packages/claude-dev-env/.agents/skills/work-board/board_core.js` builds every link from the item's ids and refuses a record that carries a link; `board_links.test.mjs` fails a core that sends items to their channel page |
| Keep one task list item per outcome, about 50 characters, with detail in the description. | `hooks/blocking/task_subject_length_gate.py` denies a subject over 80 characters and an open list over 400 characters in all |
| Shared skills under `~/.agents/skills` load once in Codex without changing other apps. | `packages/claude-dev-env/bin/codex-dedup-skills.mjs` writes a managed `[[skills.config]]` block in `CODEX_HOME/config.toml` on full install (`!selectedGroups`); `codex-dedup-skills.test.mjs` verifies it |
