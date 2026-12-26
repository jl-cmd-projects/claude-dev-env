# Copilot instructions

Review against [CODE_RULES.md](../packages/claude-dev-env/docs/CODE_RULES.md).

- Do not add code comments. Preserve existing comments. Docstrings remain allowed.
- When a change touches code that an existing comment describes or is attached to, remove that comment in the same change and carry its meaning through clear names and structure. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task.
- Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed. Do not add or justify them.
