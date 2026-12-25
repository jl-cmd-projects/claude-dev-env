"""Configuration constants for the ``enter_worktree_origin_prefetch`` hook.

The hook keeps a freshly created worktree from starting on a stale cached
``refs/remotes/origin/<default-branch>`` value: it fetches that ref right
before ``EnterWorktree`` resolves its base.
"""

from __future__ import annotations

ENTER_WORKTREE_TOOL_NAME: str = "EnterWorktree"
ENTER_WORKTREE_PATH_INPUT_KEY: str = "path"
MANAGED_WORKTREES_FOLDER: str = "/.claude/worktrees/"

PROMPTING_PATH_DENY_REASON: str = (
    "This call would stop a cloud session on a permission prompt: {path} is outside a "
    ".claude/worktrees/ folder. Run `cd {path}` in Bash instead. A checkout the shell must "
    "stay in goes under the repository: `git worktree add <repo>/.claude/worktrees/<name> <ref>`, "
    "then `cd` there."
)

ORIGIN_REMOTE_NAME: str = "origin"
ORIGIN_HEAD_SYMBOLIC_REF: str = "refs/remotes/origin/HEAD"
ORIGIN_REMOTE_REF_PREFIX: str = "refs/remotes/origin/"
GIT_FULL_REF_NAME_FORMAT_ARGUMENT: str = "--format=%(refname)"

GIT_SYMBOLIC_REF_TIMEOUT_SECONDS: int = 5
GIT_FETCH_TIMEOUT_SECONDS: int = 15
