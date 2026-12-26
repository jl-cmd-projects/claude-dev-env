---
name: everything-search
description: Search indexed Windows filenames and paths with Everything (es.exe).
disable-model-invocation: true
---

Run `python "${CLAUDE_SKILL_DIR}/scripts/everything_search.py" <scope> <search arguments>`. Scope by project from `~/.claude/project-paths.json`, path, name, `ext:`, `dm:` or `size:`. Quote individual Windows paths with backslashes. Never sweep a drive or network share.

Error 8 indicates an unanswered IPC request. The wrapper retries twice. Fall back to scoped Glob or Grep on failure or no hits.
