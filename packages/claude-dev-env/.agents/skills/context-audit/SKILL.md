---
name: context-audit
description: Measure repository instruction load by trigger and depth.
disable-model-invocation: true
---

Run `python "${CLAUDE_SKILL_DIR}/scripts/context_audit.py" <repository-root> --rows <scratch>/rows.jsonl`. Set repo-relative `--rules-dir` and `--skills-dir` for installable trees. Supply captured SessionStart output with repeated `--session-start-text <file>`. The script runs no hooks.

Report estimated startup tokens separately from [on-demand loads](references/depth-modes.md). Moving always-read text behind a link adds a read. Some empty stubs are tool requirements.
