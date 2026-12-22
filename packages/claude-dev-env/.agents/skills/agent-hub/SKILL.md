---
name: agent-hub
description: >-
  A local web hub that shows every agent session on one page: which ones need the person, which went quiet, which are done, and how much time each has left. Serves on the local machine, the home network or Tailscale. Joins the cloud session list with each agent's `agent-status/1` record and uses the agent status page's core for progress and time left. Use when asked for a central view of many agents, a hub or HUD of sessions, or to sort agents by blocked, time left or done.
---

# Agent hub

One page for many agents. Each row is one session, one `agent-status/1` record, or both joined by id. The hub sorts rows into buckets, in this order of attention: `Needs you`, `Stuck`, `Not updating`, `Not checked`, `Moving`, `Not running`, `Done`. A session the platform marks ready for review reads `Not running`, because its turn has ended.

## Run it

```bash
node hub_server.mjs --port 7878
```

It listens on every interface, so it works from a phone on the same Wi-Fi and over Tailscale; off this machine it prints an address with a token. Data lives in `~/.agent-hub`, or the folder `--dir` names. Tokens, cookies and which requests it refuses are in [reference/access.md](reference/access.md).

## Handing over the URL

- Put up the live clickable URL on the first reply, never a bare filename such as `status.html` and never a GitHub Gist, `htmlpreview.github.io`, or any external host.
- Bind `hub_server.mjs` to `0.0.0.0` (the default) so Home Wi-Fi, Tailscale, and local links all work; reserve `--host 127.0.0.1` strictly for explicit loopback-only requests.
- Verify every printed URL before replying: confirm `HTTP 200` (or `303` with `Set-Cookie` followed by `200` for token-protected `/` and `/agent/<id>` links).
- Give the direct deep link and hub overview link on the first shot (`http://<LAN-IP>:<port>/agent/<id>?token=<token>`, `http://<TAILSCALE-IP>:<port>/agent/<id>?token=<token>`, or omit `?token=` when no token is active, such as `--host 127.0.0.1` without `--token` or `AGENT_HUB_TOKEN`). `?token=` works directly on `/` and `/agent/<id>`.

## Feed it

The hub reads every Claude Code session on this machine from its transcript for every account: `~/.claude`, each profile in `~/.claude-profiles` (or `$LLM_SETTINGS_PROFILES_ROOT`), and `$CLAUDE_CONFIG_DIR`. A profile added later shows up on the next scan. `--claude-dir` reads only the config folders it names and can repeat. It rescans every 3 seconds. Agents can also push their own status through `status_update.mjs --hub` for progress and time left. Routes, the push command, links and bucket rules are in [reference/feed-it.md](reference/feed-it.md).

Cloud and Remote Control sessions come from Claude Code itself. The Refresh cloud button starts one short background session with Remote Control on, runs the documented `ListAgents` tool, reads the reply from its transcript and removes the session. The hub never reads or stores an account token and never calls an Anthropic address. A refresh costs one short low-effort session, runs only when asked, and lists the newest sessions Claude Code returns. `--relay-dir` names the folder that session runs in, default `relay` inside the hub folder. Claude Code must trust that folder once: run `claude` there and accept the prompt. The `claude` command must be the native install, a program the hub can start without a shell.

Each agent page has a Talk box. A message goes out through the same short Remote Control session, using Claude Code's documented `SendMessage` tool, so the target session receives it and answers in its own conversation. The hub shows the answer by reading that session's transcript, with no extra cost. A cloud session takes the message but Claude Code does not let it answer by message, so its page says to read the reply in claude.ai/code. A Remote Control session on another machine behaves the same, and an offline one gets the message when it reconnects. A session set to refuse messages returns Not sent.

Each session row on the main page has a Nudge button. It sends the fixed text `NUDGE_TEXT` from `peer_relay.mjs` through the same route (`POST /api/nudge`), asking the agent to update its status record and task list and answer in one line. Rows that come only from a status file have no session, so they get no Nudge and no Talk box.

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
| [`session_messages.mjs`](session_messages.mjs) | Reads the last twenty turns of one session transcript: what you typed, what the agent said, and messages from other sessions or the hub |
| [`session_messages.test.mjs`](session_messages.test.mjs) | Property test (fast-check) that the last twenty turns come back in order with the right speaker |
| [`detail_messages.mjs`](detail_messages.mjs) | The Talk box on an agent page: the conversation, the message form, and the note for cloud and Remote Control sessions |
| [`hub_page.js`](hub_page.js) | The hub's adapter for the shared board view in [`../_shared/board/`](../_shared/board/): rows, live events, nudge and cloud refresh |
| [`hub_page.e2e.test.mjs`](hub_page.e2e.test.mjs) | Browser test of the page: every sort says what a waiting agent needs and what is wrong with a bad status, and the page says how to post one |
| [`hub_core.test.mjs`](hub_core.test.mjs) | Property tests (fast-check) and examples for the row, link and sort rules |
| [`hub_server.test.mjs`](hub_server.test.mjs) | End-to-end tests: `status_update.mjs` pushes to a live hub, the event stream carries it, and the token, Origin, Host and id guards refuse bad requests |

## Proof

```bash
node --test "packages/claude-dev-env/.agents/skills/agent-*/*.test.mjs"
```
