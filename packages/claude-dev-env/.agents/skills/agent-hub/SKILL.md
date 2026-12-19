---
name: agent-hub
description: >-
  A local web hub that shows every agent session on one page: which ones need the person, which went quiet, which are done, and how much time each has left. Serves on the local machine, the home network or Tailscale. Joins the cloud session list with each agent's `agent-status/1` record and uses the agent status page's core for progress and time left. Use when asked for a central view of many agents, a hub or HUD of sessions, or to sort agents by blocked, time left or done.
---

# Agent hub

One page for many agents. Each row is one session, one `agent-status/1` record, or both joined by id. The hub sorts rows into buckets, in this order of attention: needs you, failed, no recent update, not checked, working, stopped, done. A session the platform marks ready for review only means its turn ended, so the hub lists it as stopped.

## Run it

```bash
node hub_server.mjs --port 7878
```

It listens on every interface, so the printed addresses work from a phone on the same Wi-Fi and over Tailscale. When the hub listens beyond this machine and no `--token` or `AGENT_HUB_TOKEN` is set, it makes up a token and prints the address with it. Open that address once: the hub stores the token in a cookie and drops it from the address bar. Scripts send `Authorization: Bearer <token>`. An empty token stops the server. `--host 127.0.0.1` keeps the hub on this machine with no token. Posts need `Content-Type: application/json` and are refused from pages on other sites. Data lives in `~/.agent-hub`, or the folder `--dir` names.

## Feed it

The hub reads every Claude Code session on this machine from its transcript in `~/.claude/projects`, and in `$CLAUDE_CONFIG_DIR/projects` when that is set, so it works with any account. `--claude-dir` names other config folders and can repeat. It rescans every 3 seconds. Agents can also push their own status through `status_update.mjs --hub` for progress and time left. Routes, the push command, links and bucket rules are in [reference/feed-it.md](reference/feed-it.md).

## Layout

| File | What it does |
| --- | --- |
| [`hub_core.js`](hub_core.js) | Turns sessions and status views into rows, buckets, sorts, filters and counts |
| [`local_sessions.js`](local_sessions.js) | Reads one session transcript into a session: title, working, stopped, or waiting on a question |
| [`local_sessions.test.mjs`](local_sessions.test.mjs) | Property tests (fast-check) for the transcript reader |
| [`waiting_hook.mjs`](waiting_hook.mjs) | Claude Code `Notification` hook: records a permission prompt so the hub lists that session under needs you |
| [`waiting_hook.test.mjs`](waiting_hook.test.mjs) | Tests that the hook writes only permission prompts, only inside its folder, and always exits 0 |
| [`hub_server.mjs`](hub_server.mjs) | Zero-dependency Node server: serves the page, stores records, pushes changes |
| [`hub.html`](hub.html) | The page. The server fills it with the agent status page's own stylesheet, so both pages share one look |
| [`hub_core.test.mjs`](hub_core.test.mjs) | Property tests (fast-check) and examples for the row, link and sort rules |
| [`hub_server.test.mjs`](hub_server.test.mjs) | End-to-end tests: `status_update.mjs` pushes to a live hub, the event stream carries it, and the token, Origin, Host and id guards refuse bad requests |

## Proof

```bash
cd packages/claude-dev-env && node --test .agents/skills/agent-hub/*.test.mjs
```
