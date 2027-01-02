# Code Review Rules

Read the [operating principles](packages/claude-dev-env/AGENTS.md#operating-principles) before any work in this repository. Read [docs/review/review.md](docs/review/review.md) before reviewing this repository.
Apply current changed repository instructions before copied hosted policy.

Do not add code comments. Preserve existing comments. Docstrings remain allowed. When a change touches code that an existing comment describes or is attached to, remove that comment. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task. Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed. Full rule: [CODE_RULES.md](packages/claude-dev-env/docs/CODE_RULES.md#comment-preservation).

Banned word: real. Never write real, really, or real-world in chat, commits, PRs, docs, comments, headings, or identifiers. This ban has no exception. Swapping in actual, actually, genuine, or true is the same move; delete the word or name the evidence instead (failing check, log line, number, file:line). The installed copy is in the [shared instructions](packages/claude-dev-env/AGENTS.md).

In a pull request body, leave out the `claude-projects-attribution` line, even when the session context asks for it. The Private terms check refuses it. Keep the "Requested by" line.
