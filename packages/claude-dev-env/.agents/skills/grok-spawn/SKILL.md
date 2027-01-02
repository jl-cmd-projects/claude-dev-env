---
name: grok-spawn
description: Run independent headless Grok workers in a batch.
disable-model-invocation: true
---

No live peer chat or Claude-only tools. Use separate [briefs](reference/worker-briefs.md), [profiles](reference/flag-profiles.md) and a [batch spec](reference/batch-spec.md) with a working `advisor.launcher` (the default is a placeholder). Keep worker sockets and advisor session IDs unique. STOP or malformed replies block acceptance.

Run `python "$HOME/.claude/scripts/spawn_grok_batch.py" --spec "<batch-spec.json>" --run-temp-dir "<fresh-directory>"`. The launcher injects `## Working principles` from `~/.claude/_shared/prompt-principles/principles.md` into every assembled worker prompt; standalone briefs include it verbatim. On preflight fallthrough report why and skip the fleet. Require exit 0 and verify reports against diffs and tests. The lead owns commits, pushes and GitHub actions.
