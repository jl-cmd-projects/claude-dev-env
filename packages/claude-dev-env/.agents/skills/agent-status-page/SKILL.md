---
name: agent-status-page
description: >-
  A portable status page an agent keeps current, showing what it is doing now, its remaining tasks, overall progress, time left per task and to the finish, and how fresh the data is. Use when a run needs a page a person can trust at a glance, when asked for a progress bar, status board or "what is my agent doing" page, or when keeping such a page current.
---

# Agent status page

A run's status is one `agent-status/1` JSON object, described in [`agent-status.schema.json`](agent-status.schema.json). [`status_core.js`](status_core.js) is the one place that decides what a status means: whether it is valid, fresh or stale, how far along it is, and how much time is left. Every page and tool here loads that same file, so what the tests prove is what people see.

## Make a page

[`page.html`](page.html) is the page, with empty slots. [`build_page.mjs`](build_page.mjs) fills them with the core, the schema and a status, giving one HTML file that works anywhere:

```bash
node build_page.mjs --out ci-status.html --title "CI run" --state run.json
```

- On claude.ai, publish that file, declare the `db` capability with `{"rules":[{"path":"status","read":"view","write":"admin"}]}`, then write each status to document `status/current` with `db_write` (op `set`, `ifVersion` from the latest `db_get`). The open page shows each write within seconds, with no republish.
- Anywhere else, the page reads the JSON in its script tag with id `agent-status-state`. Replace that JSON to update it.
- Write the whole object at every step, and at least once every `heartbeat_seconds`.
- The page has light and dark themes and a phone layout. It moves only while a task runs on fresh data, and not at all under reduced motion. Its "For agents" section tells any agent that opens the file how to keep it current.

## What the core promises

| Promise | How it holds |
| --- | --- |
| It never looks current when it is not | Past `heartbeat_seconds` with no write, an unfinished run is stale: no motion, no time left, and progress frozen at the last moment the data covered. |
| Progress only moves forward | A task's share is its `estimate_seconds`, fixed for the run. A running task earns at most 95% of its share until it is done. |
| Time left is honest | It is the sum of each open task's time left, never below zero. It is marked "at least" when a task has no time, a task runs past its estimate, or nothing is running. |
| Bad data is never shown as healthy | A status that fails the schema is invalid: no progress, no tasks, no time left, and each problem listed. |
| Motion means work | Only a fresh status with an active task animates. |

## Proof

[`status_core.test.mjs`](status_core.test.mjs) runs `status_core.js` through fast-check property tests and worked examples:

```bash
node --test .agents/skills/agent-status-page/*.test.mjs
```
