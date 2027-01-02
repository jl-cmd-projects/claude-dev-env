---
name: full-send
description: Draft, tighten or audit an unattended agent prompt for delivery through an open PR.
---

Preserve the original request, quoted inputs and approved revisions. Keep exact paths, commands and IDs. State the problem class, what done looks like in use, and the boundaries. Leave the method to the agent unless the request sets it. Resolve reversible ambiguity from current evidence and record assumptions.

For stateful work, inspect read-only first, isolate changes on a branch or worktree and keep secrets and personal data private. Require both a clean passing run and deliberate failure. Test restrictions in isolation before applying them so they cannot block delivery. Never weaken or skip the judging check.

Respect repository and user limits on pushes. Scope delivery to the feature branch and open PR, identifying any external blocker. Exclude default-branch mutations, unauthorized merges and releases.

Use fresh independent judges for coverage, efficiency and final review when available. Check suggested cuts against every safeguard and run executable checks before accepting changes. Disclose unavailable checks and lack of isolation. Open the reply with one copyable prompt. Include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` inside that prompt so the receiving agent applies it without loading local rules. Name material gaps after it and leave draft transcripts out.
