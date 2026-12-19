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

| Route | Body | Effect |
| --- | --- | --- |
| `POST /api/sessions` | The `list_sessions` result, or `{ "sessions": [...] }` | Replaces the session list |
| `POST /api/status/<session id>` | One `agent-status/1` object | Saves it after the status core's checks; a failing status gets `422` with each problem |
| `GET /api/board` | | The raw sessions and statuses |
| `GET /api/events` | | Server-sent events: one snapshot on connect and one after each change |

A session's bucket comes from `status_bucket`. A session that is not running and carries `post_turn_summary.needs_action` goes to "needs you"; a running session's question is from an earlier turn, so it is ignored. A status record's bucket comes from the status core's verdict. When both exist, the status record decides, because the agent writes it from its own task list. The session still decides when it waits on the person, failed, or is archived.

## Layout

| File | What it does |
| --- | --- |
| [`hub_core.js`](hub_core.js) | Turns sessions and status views into rows, buckets, sorts, filters and counts |
| [`hub_server.mjs`](hub_server.mjs) | Zero-dependency Node server: serves the page, stores records, pushes changes |
| [`hub.html`](hub.html) | The page. The server fills it with the agent status page's own stylesheet, so both pages share one look |
| [`hub_core.test.mjs`](hub_core.test.mjs) | Behavior tests for the row and sort rules |

## Proof

```bash
cd packages/claude-dev-env && node --test .agents/skills/agent-hub/*.test.mjs
```
