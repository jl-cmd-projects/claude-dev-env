Always-on rules; on a trigger match, read the linked guide under `~/.claude/` in full.

- **Core** ([`~/.claude/docs/agents-guidance/core.md`](docs/agents-guidance/core.md)): every reply and edit (status, diffs, verdicts, writes, edit gate, scope).
- **Evidence** ([guide](docs/agents-guidance/evidence.md)): every claim and report.
- **Asks** ([guide](docs/agents-guidance/asks.md)): every user ask.
- **Prose** ([guide](docs/agents-guidance/prose.md)): lead with what the reader needs; run reply check.
- **Tools** ([guide](docs/agents-guidance/tools.md)): every tool call, output, worker run, and kickoff.
- **Comments** ([full text](docs/CODE_RULES.md#comment-preservation)): Do not add code comments. Preserve existing comments. Docstrings remain allowed. When a change touches code that an existing comment describes or is attached to, remove that comment. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task. Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed.
- **Banned word: real** ([full text](docs/agents-guidance/banned-word.md)): Never write real, really, or real-world. This ban has no exception. Swapping in actual, actually, genuine, or true is the same move.
- **Pull request slices** ([guide](docs/rule-guides/direct-to-main.md)): five points in every plan, brief, and PR: based on `main`, one item, ≤400 changed lines target, proven end to end, no unit test that proof covers.
- **Proof by looking** ([guide](docs/agents-guidance/proof-by-looking.md)): run every build and observe results before reporting done. For visual output (page, chart, scene, diagram, rendered message), capture an image where shown, open it, compare it against requirements, and show the captured screenshots and proofs to the user in your reply or a linked artifact.
- **Cleanup.** Run `/cleanup` before pushing a pull request; re-verify.
