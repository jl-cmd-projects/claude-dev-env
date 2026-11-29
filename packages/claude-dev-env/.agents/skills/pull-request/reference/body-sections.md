# Pull request body sections

A reviewer reads the body in place of the code. The body says what the change does, how it was tested, what could break, and how to undo it. The order follows the Claude Code team's [code review article](https://claude.dev/blog/solving-code-review-at-anthropic/), whose template "asks how the change was tested and how to undo it". The opening sections follow the team's public pull requests, such as [claude-code #69470](https://github.com/anthropics/claude-code/pull/69470), which opens with What this does, Why now and What changed.

| Section | Holds |
|---|---|
| `## What this does` | Two or three plain sentences: the behavior before, the behavior after, and who notices. Written for a reviewer who has not read the worker's conversation. |
| `## What changed` | One bullet per area of the diff, in plain words, and the tests or commands that checked it. |
| `## Risk` | What could break, for whom, and how anyone would notice. `Low` and one reason for a doc or test change. |
| `## How to revert` | The exact undo step, and any data or state a plain revert leaves behind. |

A repository's own sections, such as a request record or a session link, follow these. An optional `## Why now` section goes after What this does.

`pull_request.py template` writes these headings in this order into a new body, and appends each missing heading to the end of a body that already has some. `durable_post_lint.py` reports a create body missing What this does, Risk, or How to revert.
