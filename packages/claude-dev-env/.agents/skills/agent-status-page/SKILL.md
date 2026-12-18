---
name: agent-status-page
description: >-
  A portable status page an agent keeps current, showing what it is doing now, its remaining tasks, overall progress, time left per task and to the finish, and how fresh the data is. Use when a run needs a page a person can trust at a glance, when asked for a progress bar, status board or "what is my agent doing" page, or when keeping such a page current.
---

# Agent status page

A run's status is one `agent-status/1` JSON object, described in [`agent-status.schema.json`](agent-status.schema.json). [`status_core.js`](status_core.js) is the one place that decides what a status means: whether it is valid, fresh or stale, how far along it is, and how much time is left. Every page and tool here loads that same file, so what the tests prove is what people see.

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

## Update a status

[`status_update.mjs`](status_update.mjs) applies one step, stamps `updated_at`, and refuses to write a status that fails the core's checks:

```bash
node status_update.mjs --state run.json --updater "CI helper" --title "CI run" --goal "Cut CI time" --heartbeat 1200 init "plan|Plan the work|600" "build|Build it"
node status_update.mjs --state run.json start plan --activity "Reading the logs"
node status_update.mjs --state run.json finish plan --note "Plan agreed"
node status_update.mjs --state run.json heartbeat
node status_update.mjs --html ci-status.html start build
```

Commands: `init`, `start`, `finish`, `skip`, `block`, `add "id|title|seconds" [--after id]`, `estimate id seconds`, `activity text`, `heartbeat`. Options: `--note`, `--activity`, `--updater`. It prints the new object, ready to write with `db_write`. `--html` updates the status inside an exported page.
