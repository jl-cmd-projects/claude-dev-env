Every rule below is always on. When the rule's trigger matches, read the file and follow it in full. Link targets resolve under `~/.claude/`.

- **Core** ([`~/.claude/docs/agents-guidance/core.md`](docs/agents-guidance/core.md)). Every reply and file edit: status, diffs, verdicts, writes, edit gate, scope.
- **Evidence** ([guide](docs/agents-guidance/evidence.md)). Every claim and report.
- **Asks** ([guide](docs/agents-guidance/asks.md)). Every ask from the user.
- **Prose** ([guide](docs/agents-guidance/prose.md)). Run the guide's reply check before delivery.
- **Tools** ([guide](docs/agents-guidance/tools.md)). Every tool call and its output, and every worker run and kickoff.
- **Comments** ([full text](docs/CODE_RULES.md#comment-preservation)). Do not add code comments. Preserve existing comments. Docstrings remain allowed. When a change touches code that an existing comment describes or is attached to, remove that comment in the same change. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task. Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed.
- **Banned word: real** ([full text](docs/agents-guidance/banned-word.md)). Never write real, really, or real-world. This ban has no exception. Swapping in actual, actually, genuine, or true is the same move, and each is banned with it.
- **Pull request slices** ([guide](docs/rule-guides/direct-to-main.md)). Plan, brief, and open every pull request to five points, and write them into each worker brief: based on `main`, one functional item, 400 changed lines or fewer as the aim, proven end to end, no unit test that proof covers.
- **Proof by looking.** Before you report a build as done, run it and observe the result. When a person will look at the output, such as a page, a chart, a scene, a diagram, or a rendered message, capture it as an image where it will be shown, open the image, and state what it shows against what it must show. ([guide](docs/agents-guidance/proof-by-looking.md))
- **Plain language and graphs.** Write plain, jargon-free replies with exact numbers and rendered charts or tables for comparisons.
- **Cleanup before pull request.** After a branch builds and before pushing or opening a pull request, run an independent `/cleanup` agent and re-verify.
