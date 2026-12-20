---
name: agent-hub
description: >-
  A local web hub that shows every agent session on one page: which ones need the person, which went quiet, which are done, and how much time each has left. Serves on the local machine, the home network or Tailscale. Joins the cloud session list with each agent's `agent-status/1` record and uses the agent status page's core for progress and time left. Use when asked for a central view of many agents, a hub or HUD of sessions, or to sort agents by blocked, time left or done.
---

# Agent hub

One page for many agents. Each row is one session, one `agent-status/1` record, or both joined by id. The hub sorts rows into buckets, in this order of attention: needs you, failed, stale, unchecked, working, stopped, done. The hub lists a session the platform marks ready for review as stopped, because its turn has ended.

## Run it

```bash
node hub_server.mjs --port 7878
```

It listens on every interface, so it works from a phone on the same Wi-Fi and over Tailscale; off this machine it prints an address with a token. Data lives in `~/.agent-hub`, or the folder `--dir` names. Tokens, cookies and which requests it refuses are in [reference/access.md](reference/access.md).

## Feed it

The hub reads every Claude Code session on this machine from its transcript for every account: `~/.claude`, each profile in `~/.claude-profiles` (or `$LLM_SETTINGS_PROFILES_ROOT`), and `$CLAUDE_CONFIG_DIR`. A profile added later shows up on the next scan. `--claude-dir` reads only the config folders it names and can repeat. It rescans every 3 seconds. Agents can also push their own status through `status_update.mjs --hub` for progress and time left. Routes, the push command, links and bucket rules are in [reference/feed-it.md](reference/feed-it.md).

Cloud and Remote Control sessions come from Claude Code itself. The Refresh cloud button starts one short background session with Remote Control on, runs the documented `ListAgents` tool, reads the reply from its transcript and removes the session. The hub never reads or stores an account token and never calls an Anthropic address. A refresh costs one short low-effort session, runs only when asked, and lists the newest sessions Claude Code returns. `--relay-dir` names the folder that session runs in, default `relay` inside the hub folder. Claude Code must trust that folder once: run `claude` there and accept the prompt. The `claude` command must be the native install, a program the hub can start without a shell.

## Layout

| File | What it does |
| --- | --- |
| [`hub_core.js`](hub_core.js) | Turns sessions and status views into rows, buckets, sorts, filters and counts |
| [`local_sessions.js`](local_sessions.js) | Reads one session transcript into a session: title, working, stopped, or waiting on a question |
| [`local_sessions.test.mjs`](local_sessions.test.mjs) | Property tests (fast-check) for the transcript reader |
| [`waiting_hook.mjs`](waiting_hook.mjs) | Claude Code `Notification` hook: records a permission prompt so the hub lists that session under needs you |
| [`waiting_hook.test.mjs`](waiting_hook.test.mjs) | Tests that the hook writes only permission prompts, only inside its folder, and always exits 0 |
| [`hub_server.mjs`](hub_server.mjs) | Zero-dependency Node server: serves the page, stores records, pushes changes |
| [`peer_relay.mjs`](peer_relay.mjs) | Runs Claude Code's own `ListAgents` in a short background session, parses its rows, and maps cloud and Remote Control sessions to hub rows |
| [`peer_relay.test.mjs`](peer_relay.test.mjs) | Property test (fast-check) that every printed row reads back, and an example for which rows the hub keeps |
| [`hub.html`](hub.html) | The page. The server fills it with the agent status page's own stylesheet, so both pages share one look |
| [`hub_core.test.mjs`](hub_core.test.mjs) | Property tests (fast-check) and examples for the row, link and sort rules |
| [`hub_server.test.mjs`](hub_server.test.mjs) | End-to-end tests: `status_update.mjs` pushes to a live hub, the event stream carries it, and the token, Origin, Host and id guards refuse bad requests |

## Proof

```bash
node --test "packages/claude-dev-env/.agents/skills/agent-*/*.test.mjs"
```
