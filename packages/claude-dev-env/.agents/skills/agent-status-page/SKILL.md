---
name: agent-status-page
description: >-
  A portable, single-file status page that shows what an agent is doing now, its remaining tasks, overall progress, time left per task and to the finish, and how fresh the data is. Use when a run needs a page a person can trust at a glance, when asked for a progress bar, status board or "what is my agent doing" page, or when keeping such a page current.
---

# Agent status page

`template.html` is the whole product: one HTML file with the page, the rules that turn a status into what is shown, the JSON schema, and the instructions an agent needs. Copy it anywhere and it works the same.

## Use it

1. Copy `template.html`. Give its `<title>` the run's name.
2. Write the run's status as one `agent-status/1` JSON object. The schema is inside the page, in the script tag with id `agent-status-schema`, and printed under "For agents" at the bottom of the page.
3. Put that object where the page reads it:
   - On claude.ai, publish the page, declare the `db` capability with `{"rules":[{"path":"status","read":"view","write":"admin"}]}`, then write the object to document `status/current` with `db_write` (op `set`, `ifVersion` from the latest `db_get`). The open page updates within seconds, with no republish.
   - Anywhere else, replace the JSON inside the script tag with id `agent-status-state`.
4. Write the whole object again at every step and at least once every `heartbeat_seconds`.

## Update it with the script

`status_update.mjs` applies one step, stamps `updated_at`, and refuses to write a state that fails the page's own checks:

```bash
node status_update.mjs --state run.json --updater "CI helper" --title "CI run" --goal "Cut CI time" --heartbeat 1200 init "plan|Plan the work|600" "build|Build it"
node status_update.mjs --state run.json start plan --activity "Reading the logs"
node status_update.mjs --state run.json finish plan --note "Plan agreed"
node status_update.mjs --state run.json heartbeat
node status_update.mjs --html exported-page.html start build
```

Commands: `init`, `start`, `finish`, `skip`, `block`, `add "id|title|seconds" [--after id]`, `estimate id seconds`, `activity text`, `heartbeat`. Options: `--note`, `--activity`, `--updater`. It prints the new object, ready for `db_write`.

## What the page promises

| Promise | How it holds |
| --- | --- |
| It never looks current when it is not | Past `heartbeat_seconds` with no write, it turns red, stops its motion, hides time left and freezes progress at the last moment it could vouch for. |
| Progress only moves forward | A task's share is its `estimate_seconds`, fixed for the run. A running task earns at most 95% of its share until it is done. |
| Time left is honest | It is the sum of each open task's time left, never below zero. It reads "at least" when a task has no time, a task runs past its estimate, or nothing is running. |
| Bad data is never shown as healthy | Data that fails the schema shows a red panel with each problem, and no progress, tasks or time left. |
| Motion means work | The only animations run while a task is active and the data is fresh, and none run under reduced motion. |

## Proof

`status_core.test.mjs` runs the page's own core, read from `template.html`, through fast-check property tests and worked examples:

```bash
node --test .agents/skills/agent-status-page/*.test.mjs
```
