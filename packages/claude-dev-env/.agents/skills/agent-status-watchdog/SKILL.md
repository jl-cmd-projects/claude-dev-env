---
name: agent-status-watchdog
description: Monitor stale agent status, nudge the agent and alert the owner.
---

Use the model-free loop. Only the watched agent writes the heartbeat. Keep one lease holder to avoid duplicate nudges. Create the stop file to stop all watchers.

```bash
node .agents/skills/agent-status-watchdog/watchdog_loop.mjs \
  --status-command "<command that prints the status>" \
  --nudge-command "<command that sends standard input to the agent>" \
  --flag-command "<command that sends standard input to the owner>" \
  --report-command "<command that writes standard input to status/watchdog>" \
  --memory watchdog-memory.json --lease watchdog-lease.json --holder <name> \
  --until <end time> --stop-file STOP
```

When a model has to do the watching, start it with [`watchdog-agent-prompt.md`](watchdog-agent-prompt.md).

## Proof

[`watchdog_core.test.mjs`](watchdog_core.test.mjs) runs the core through fast-check property tests and worked examples. Set `WATCHDOG_PROPERTY_RUNS` for more cases per property.

```bash
node --test .agents/skills/agent-status-watchdog/*.test.mjs
```
