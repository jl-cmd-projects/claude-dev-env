---
name: syncing-submodules
description: Commit a checked-out submodule’s current pointer in its parent.
disable-model-invocation: true
---

Run `python "${CLAUDE_SKILL_DIR}/scripts/sync_parent_pointer.py" --repository "<submodule-path>"`. This isolates inherited Git variables and literal pathspecs so unrelated staged work stays intact. No push, branch switch, rewrite or Git config change.

Require exit 0. Report updated child and parent commits, unchanged pointer or `not_submodule`, and any returned PR URL.
