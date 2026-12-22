---
name: agent-status-page
description: >-
  A portable status page an agent keeps current, showing what it is doing now, its remaining tasks, overall progress, time left per task and to the finish, and how fresh the data is. Built on a shared status format and the core that decides those numbers. Use when a run needs a page a person can trust at a glance, when asked for a progress bar, status board or "what is my agent doing" page, or when keeping such a page current.
---

# Agent status page

A run's status is one `agent-status/1` JSON (JavaScript Object Notation) object, described in [`agent-status.schema.json`](agent-status.schema.json). [`status_core.js`](status_core.js) is the one place that decides what a status means: whether it is valid, fresh or stale, how far along it is, and how much time is left. Every tool that shows a status loads that same file, so what the tests prove is what people see. A page loads `status_core.js` with a script tag. A Node tool loads it with `loadStatusCore()` from [`status_core.mjs`](status_core.mjs).

## Check Node first

Every script here runs on Node.js. Before the first one in a session, run the check from this skill's folder, with `python3` on macOS and Linux:

```bash
python scripts/ensure_node.py
```

It prints where node is. When node is missing, it installs the newest long-term support build from [nodejs.org](https://nodejs.org/dist/) into `~/.local/bin`, checked against the published SHA-256 list. Use the printed path in place of `node` when `~/.local/bin` is not on PATH. On exit 1, report the line it prints.

## Make a page

[`page.html`](page.html) is the page, with empty slots. [`build_page.mjs`](build_page.mjs) fills them with the core, the schema and a status, giving one HTML file that works anywhere:

```bash
node build_page.mjs --out build-status.html --title "Nightly build" --state run.json
```

- On claude.ai, publish that file and give it a page database: declare the `db` capability with `{"rules":[{"path":"status","read":"view","write":"admin"}]}`, then write each status to document `status/current` with `db_write` (op `set`, `ifVersion` from the latest `db_get`). The open page shows each write within seconds, with no republish.
- Anywhere else, the page reads the JSON in its script tag with id `agent-status-state`. Replace that JSON to update it.
- Write the whole object at every phase change, push, PR gate and pre-PR pass included, and at least once every `heartbeat_seconds`. `init` sets `heartbeat_seconds` to 900, so after 15 minutes of silence the page says "Not updating". Keep `--heartbeat` at 900 or lower.
- When a verifier or review round starts, write its start time to that task's `note`. When the round ends, add its verdict, as in `--note "Round 2 started 14:05, verdict: 3 findings fixed"`.
- Ending your turn does not stop the clock: the `lifecycle/status_page_wake.mjs` Stop hook wakes you before the page goes stale, as [lifecycle-cleanup.md](../../../hooks/features/lifecycle-cleanup.md) says. When it wakes you, read the evidence and write the status.
- Right after `init`, schedule a timed refresh every half of `heartbeat_seconds` or less (`CronCreate`, `ScheduleWakeup`, or a scheduled task) that runs `due`, runs `check` for each task it lists after reading that task's evidence, runs `heartbeat` when it lists only the status, and writes the object to `status/current`. A bare `heartbeat` is refused once a running task's check lapses. A write made only when another session reports goes stale. [`hooks/blocking/agent_status_refresh_stop_gate.py`](../../../hooks/blocking/agent_status_refresh_stop_gate.py) holds a turn end while an unfinished status has no such scheduling call after its `init`.
- The headline is the time left while the run moves, or `Moving` when nothing gives an estimate yet, and the state in every other case: `Between tasks`, `Needs you`, `Not checked`, `Not updating`, `Done` or `Cannot trust this data`. A blocked task reads `Needs you`, so name in its `note` what the person must do.
- The page has light and dark themes and a phone layout. It moves only while a task runs on fresh data, and not at all under reduced motion. Its "For agents" section tells any agent that opens the file how to keep it current.
- A watchdog can write its own record to `status/watchdog` beside the status. [`watchdog_overlay.js`](watchdog_overlay.js) decides what the page adds from it: a "Nudged at 9:41 PM to send a fresh update" line while the run is open, a "You were flagged at 9:50 PM" line on the "Not updating" alert, and a "The watchdog is not checking" note when the watchdog's last check is over 6 minutes old, one missed check past its five-minute write. It never changes what the core decided, so the record can only add a warning. Its property tests are in [`watchdog_overlay.test.mjs`](watchdog_overlay.test.mjs).
- Every time on the page is written out in full words, such as "2 hours 10 minutes left". When a status fails its checks, the page lists each problem as a plain sentence and keeps the field each one names in a closed "Details for agents" fold.

## Handing over the live URL

Follow these rules on the first reply whenever you create a status page outside claude.ai:

1. **Keep it private.** Never publish a status page to a GitHub Gist, `htmlpreview.github.io`, Pastebin, or any public or unlisted external host.
2. **Serve it over your private network.** Push the status to the local [agent hub](../agent-hub/SKILL.md) bound to `0.0.0.0` (default) so Home Wi-Fi, Tailscale, and local devices can open it. Never hand back a bare filename (`status.html`) or a `127.0.0.1`-only link unless the user explicitly asked for loopback only.
3. **Verify before replying.** Confirm each URL you print returns `HTTP 200` (for token-protected hubs, confirm `?token=<token>` on `/` or `/agent/<id>` returns `303` with `Set-Cookie` and the redirected clean URL returns `200`).
4. **Print direct clickable links on the first shot.** Include Home Wi-Fi (`http://<LAN-IP>:<port>/agent/<id>?token=<token>`), Tailscale (`http://<TAILSCALE-IP>:<port>/agent/<id>?token=<token>`), and the hub overview link. Omit `?token=` when no token is active.

## What the core promises

| Promise | How it holds |
| --- | --- |
| It never looks current when it is not | Past `heartbeat_seconds` with no write, an unfinished run is stale: no motion, no time left for the run or any open task, and progress frozen at the last moment the data covered. |
| Progress only moves forward while tasks move toward done and the task list stays the same | A task's share is its `estimate_seconds` (or midpoint of `estimate_range_seconds`, or `items.total * item_seconds.mid / concurrency`), fixed for the run. A running task earns at most 95% of its share until it is done, using `items.done / items.total` when `items` is present. |
| Time left is honest | When any task sets `depends_on`, total time left is the longest dependent chain (`critical_path`). Otherwise it sums each open task's time left, never below zero. Tasks with `items` and `item_seconds` (or observed pace once items finish) produce a low-to-high range and finish window. It is marked "at least" when a task has no time, a task runs past its estimate, or nothing is running. |
| Bad data is never shown as healthy | A status that fails the schema is invalid: no progress, no tasks, no time left, and each problem listed as a plain sentence, with the field it names kept apart for agents. |
| A task is never healthy on hearsay | A fresh status with an active task that has no `checked_at`, or one older than `heartbeat_seconds`, is `unchecked`: no motion, and each such task is flagged `is_unchecked`. `counts.unchecked` says how many. Progress and time left do not change. |
| Motion means work | Only a fresh status with an active task and no unchecked task animates. |

## Writing a status

Set a task's `checked_at` only after you read its worker's evidence: commits, diff and progress note. Write the task's `note` from that evidence.

Before you hand over the page link, set a repeating check in the session that owns the page, at a third of `heartbeat_seconds`, using the host's timer tool, such as a recurring scheduled prompt. Each tick runs `status_update.mjs due`, reads the evidence for each task it lists, runs `check` for it, runs `heartbeat` when it lists only the status, and writes the page. A worker's report is never the only trigger for a write. `due` writes nothing. It exits 0 when nothing is due, 1 when a task or the status will go stale within the margin, and 2 on an error. The margin is half of `heartbeat_seconds` and the tick is a third, so a task a tick lists has a sixth of `heartbeat_seconds` left for that tick's own work.

## Proof

[`status_core.test.mjs`](status_core.test.mjs) runs `status_core.js` through property tests, written with the fast-check library, and worked examples:

```bash
cd packages/claude-dev-env && node --test .agents/skills/agent-status-page/*.test.mjs
```

## Update a status

After the first publish, each update is one command and one write. Run `status_update.mjs`, then pass the object it prints to one `db_write` (op `set`, path `status/current`, `ifVersion` from the version your last `db_write` returned). Read the guide, `describe_capabilities`, `db_get` or a screenshot only for the first publish, or when a write is refused for a stale version.

[`status_update.mjs`](status_update.mjs) applies one step, stamps `updated_at`, and refuses to write a status that fails the core's checks. It then lists each problem as a plain sentence, with the field it names in brackets for agents:

```bash
node status_update.mjs --state run.json --updater "Build helper" --title "Nightly build" --goal "Cut the nightly build time" init "plan|Plan the work|600" "build|Build it"
node status_update.mjs --state run.json start plan --activity "Reading the logs"
node status_update.mjs --state run.json check plan --note "Two commits, tests green"
node status_update.mjs --state run.json finish plan --note "Plan agreed"
node status_update.mjs --state run.json heartbeat
node status_update.mjs --html build-status.html start build
```

Commands: `init`, `start`, `check id`, `finish`, `skip`, `block`, `add "id|title|seconds" [--after id]`, `estimate id seconds`, `eta id [--items done/total] [--item-seconds low,mid,high] [--concurrency N] [--range low,high] [--depends-on id1,id2]`, `activity text`, `heartbeat`, and `due [--within seconds]`, which writes nothing and names each running task and the status that will pass `heartbeat_seconds` within the margin (default half of it). Options: `--note`, `--activity`, `--updater`, `--heartbeat`. Pass `--depends-on none` to clear prior tasks. `init` with no task list starts the standard phases: `plan`, `build`, `verify`, `push`, `passes` (Pre-PR passes) and `pr`. Every command but `due` prints the new object, ready to write to the page database with `db_write`. `due` prints its lines and writes nothing. `--html` updates the status inside an exported page. `start` stamps `checked_at` with the start time, and `check id` stamps it again. Run `check` only after you read the worker's evidence. A step that would leave a running task's `checked_at` older than `heartbeat_seconds`, such as a bare `heartbeat` or `activity`, is refused and names the `check` to run, so a fresh write cannot hide an unchecked task. A step that stamps a check on a running task `due` would list at its default margin, or clears a lapsed one, goes through, so the `check` steps can run in any order, such as the order `due` lists them.

`--hub URL` with `--hub-id ID` (or `AGENT_HUB_URL`, `AGENT_HUB_ID`, `AGENT_HUB_TOKEN`) also posts each new status to an [agent hub](../agent-hub/SKILL.md). The local write happens first. When the hub refuses the post, the command prints why and exits 3.

## Keep updates skimmable

- Keep `goal` to one short sentence.
- Write `activity` as short semicolon- or period-separated clauses; the page turns two or more clauses into pill chips automatically.
- Keep each task `note` under 110 characters; longer notes collapse to one line behind a `Full note` toggle.
- Do not repeat item counts (`0 of 3`) inside `title` or `note` when `items` already tracks them.
