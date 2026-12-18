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
| A task is never healthy on hearsay | A fresh status with an active task that has no `checked_at`, or one older than `heartbeat_seconds`, is `unchecked`: no motion, and each such task is flagged `is_unchecked`. `counts.unchecked` says how many. Progress and time left do not change. |
| Motion means work | Only a fresh status with an active task and no unchecked task animates. |

## Writing a status

Set a task's `checked_at` only after you read its worker's evidence: commits, diff and progress note. Write the task's `note` from that evidence, not from the worker's last message.

## Proof

[`status_core.test.mjs`](status_core.test.mjs) runs `status_core.js` through property tests, written with the fast-check library, and worked examples:

```bash
cd packages/claude-dev-env && node --test .agents/skills/agent-status-page/*.test.mjs
```
