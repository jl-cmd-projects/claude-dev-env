---
name: fresh-branch
description: Create a new branch in an isolated worktree from freshly fetched origin/main.
---

Run `python "${CLAUDE_SKILL_DIR}/scripts/create_fresh_branch.py" --branch-name "<name>"` with optional `--repo`, `--agent`, `--base` or absolute `--worktree-root`.

Return `branch`, `worktree_path` and `base_commit` from JSON. Edit only in the returned path, which may be suffixed. The stale permission sweep covers only `~/.claude/worktrees`. On error stop with the diagnostic. Preserve the caller's HEAD and dirty files. No push, PR or branch replacement.
