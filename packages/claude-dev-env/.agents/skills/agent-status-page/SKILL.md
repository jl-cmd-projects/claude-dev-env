---
name: agent-status-page
description: Build and maintain one run’s progress page with checked task evidence and time estimates.
---

From this skill directory run `python scripts/ensure_node.py`. Stop on exit 1. Use the printed executable for every `node` command because a local install leaves PATH unchanged.

```bash
node status_update.mjs --state run.json --updater "Build helper" --title "Nightly build" --goal "Cut build time" init "plan|Plan|600" "build|Build"
node build_page.mjs --out build-status.html --title "Nightly build" --state run.json
```

On claude.ai, publish with `db` rules `{"rules":[{"path":"status","read":"view","write":"admin"}]}`. Set `status/current` to each full status using the latest `ifVersion`. Re-read on stale writes. Else use the [private agent hub and verified links](../agent-hub/SKILL.md) with `--hub URL --hub-id ID` and `AGENT_HUB_TOKEN`. Exit 3 means the local write succeeded and the post failed. For exported pages use `--html build-status.html`.

After init, schedule `node status_update.mjs --state run.json due` every third of `heartbeat_seconds` (max heartbeat 900). Exit 0 means current, 1 due, 2 error. For each listed task inspect commits, diff and progress before `check <id> --note "<evidence>"`. Use `heartbeat` only when just the status is due. Update on phase changes too, including review starts and verdicts. For blocks name the action needed.

Test from package root with `node --test .agents/skills/agent-status-page/*.test.mjs`.
