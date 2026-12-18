---
name: agent-status-page
description: >-
  The shared format for an agent's run status, and the core that decides whether a status is valid, fresh or stale, how far along the run is, and how much time is left. Use when building or checking a tool that shows an agent's progress, or when writing a status in this format.
---

# Agent status page

A run's status is one `agent-status/1` JSON (JavaScript Object Notation) object, described in [`agent-status.schema.json`](agent-status.schema.json). [`status_core.js`](status_core.js) is the one place that decides what a status means: whether it is valid, fresh or stale, how far along it is, and how much time is left. Every tool that shows a status loads that same file, so what the tests prove is what people see. A page loads `status_core.js` with a script tag. A Node tool loads it with `loadStatusCore()` from [`status_core.mjs`](status_core.mjs).

## What the core promises

| Promise | How it holds |
| --- | --- |
| It never looks current when it is not | Past `heartbeat_seconds` with no write, an unfinished run is stale: no motion, no time left for the run or any open task, and progress frozen at the last moment the data covered. |
| Progress only moves forward while tasks move toward done and the task list stays the same | A task's share is its `estimate_seconds`, fixed for the run. A running task earns at most 95% of its share until it is done. |
| Time left is honest | It is the sum of each open task's time left, never below zero. It is marked "at least" when a task has no time, a task runs past its estimate, or nothing is running. |
| Bad data is never shown as healthy | A status that fails the schema is invalid: no progress, no tasks, no time left, and each problem listed as a plain sentence, with the field it names kept apart for agents. |
| Motion means work | Only a fresh status with an active task animates. |

## Proof

[`status_core.test.mjs`](status_core.test.mjs) runs `status_core.js` through property tests, written with the fast-check library, and worked examples:

```bash
cd packages/claude-dev-env && node --test .agents/skills/agent-status-page/*.test.mjs
```

## Update a status

[`status_update.mjs`](status_update.mjs) applies one step, stamps `updated_at`, and refuses to write a status that fails the core's checks. It then lists each problem as a plain sentence, with the field it names in brackets for agents:

```bash
node status_update.mjs --state run.json --updater "Build helper" --title "Nightly build" --goal "Cut the nightly build time" --heartbeat 300 init "plan|Plan the work|600" "build|Build it"
node status_update.mjs --state run.json start plan --activity "Reading the logs"
node status_update.mjs --state run.json finish plan --note "Plan agreed"
node status_update.mjs --state run.json heartbeat
node status_update.mjs --html build-status.html start build
```

Commands: `init`, `start`, `finish`, `skip`, `block`, `add "id|title|seconds" [--after id]`, `estimate id seconds`, `activity text`, `heartbeat`. Options: `--note`, `--activity`, `--updater`. It prints the new object, ready to write to the page database with `db_write`. `--html` updates the status inside an exported page.
