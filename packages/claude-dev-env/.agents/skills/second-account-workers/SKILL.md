---
name: second-account-workers
description: Run headless Claude workers through the local profile picker.
disable-model-invocation: true
---

Create extra profiles with `claude_account_profile.py --profile-name NAME`. In the main Claude home `extra-profiles.json` overrides the default second profile list (reserve main and wait). `claude-account-order.json` ranks eligible accounts, then remaining room breaks ties.

Give each worker an isolated tree, standalone brief carrying `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` (which `claude_account_worker.py` also injects automatically), and report. Run `python "$HOME/.claude/scripts/claude_account_worker.py" --prompt-file "<brief>" --cwd "<worktree>" --report-file "<report>"` with optional `--live-log "<events.jsonl>"`, `--model` and `--effort`. A local orchestrator can launch these workers and monitor their event streams. The caller reviews diffs and owns Git and GitHub actions.

Exit 3 means wait only for `account: wait`. Report the reason and `resets_at`. For unreadable meters retry once after reset. Cloud uses its own limit. No Agent fallback.
