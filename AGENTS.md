# Code Review Rules

Read the [operating principles](packages/claude-dev-env/AGENTS.md#operating-principles) and [performance principles](packages/claude-dev-env/AGENTS.md#performance-principles) before any work in this repository. Read [docs/review/review.md](docs/review/review.md) before reviewing this repository.
Apply current changed repository instructions before copied hosted policy.

Do not add code comments. Preserve existing comments. Docstrings remain allowed. When a change touches code that an existing comment describes or is attached to, remove that comment. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task. Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed. Full rule: [CODE_RULES.md](packages/claude-dev-env/docs/CODE_RULES.md#comment-preservation).

Banned word: real. Never write real, really, or real-world. This ban has no exception. Swapping in actual, actually, genuine, or true is the same move.

In pull request bodies, leave out the `claude-projects-attribution` line. The Private terms check refuses it when the app opens the pull request.
