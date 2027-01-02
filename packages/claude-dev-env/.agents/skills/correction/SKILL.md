---
name: correction
description: Hand off a correction as a task, apply it in-session with fix, or list open corrections.
argument-hint: "[fix] <what the agent got wrong, in the user's words>"
---

By default build a suggested task without filing an issue. Pipe JSON to the [card script](scripts/correction_task_card.py), which appends `## Working principles` from `~/.claude/_shared/prompt-principles/principles.md`.

```bash
python "${CLAUDE_SKILL_DIR}/scripts/correction_task_card.py" <<'CARD'
{"title": "<verb first>", "tldr": "<one sentence>", "brief": "<brief block, newlines as \n>", "files": ["<repo-relative path>"]}
CARD
```

When the session has `mcp__ccd_session__spawn_task`, call it with the `title`, `tldr`, and `prompt` the script prints. Reply with the card title.

Without that tool, run the script again with `--prompt-only` and print its output in one fenced `text` block as the handoff brief.

## List them

For "show the open corrections", run `python "${CLAUDE_SKILL_DIR}/scripts/correction_filing.py" list` and print its lines. It lists the issues filed before the card replaced filing, and the issues the correction flag mod still files.

## Brief

Print one fenced `text` block. Fill the fields from this session: the transcript, the files and pull requests it touched, and the messages it sent. Write `unknown` for a field the session does not settle.

```text
Correction: <$ARGUMENTS word for word, minus a leading fix>
Asked: <what the user asked for, quoted where a message carries it>
Agent did: <what the agent did, with the reply, file, or command that shows it>
Corrected to: <what the user wanted instead, or the fix already made>
Where: <repository, branch or pull request, files, tool, or thread>
Evidence: <file:line, log line, or quoted message that shows the miss>
Repeat: <yes, with the earlier time it happened | no | unknown>
```

Keep each field to one or two lines. Leave out the layer and the fix design; the intake or the fix playbook decides those.

For `fix` use the brief directly with [the fix playbook](playbooks/fix.md) from step 2.
