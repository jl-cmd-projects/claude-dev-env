---
name: agent-hub
description: Serve a private dashboard of local, Remote Control and cloud sessions.
---

Run `node hub_server.mjs --port 7878`. This listens on all interfaces and scans every local profile. Restrict with `--host 127.0.0.1` for loopback or repeated `--claude-dir` for specific profiles. See [access](reference/access.md) and [status feeds](reference/feed-it.md).

Keep status off external hosts. Give verified Home Wi-Fi and Tailscale links to `/` and `/agent/<id>` with `?token=<token>` if active. Require HTTP 200 or a 303 setting a cookie followed by 200.

Cloud refresh, Talk and Nudge use a short paid session through native Claude Code. Trust the relay directory once. Read remote replies on the originating host.

Run `node --test "packages/claude-dev-env/.agents/skills/agent-*/*.test.mjs"`.
