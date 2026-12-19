---
name: agent-status-watchdog
description: >-
  Decides when a watchdog nudges a working agent whose status page update is getting old, and when it tells the agent and the owner that the page is red. Use when keeping an agent status page fresh, when asked for a status watchdog, a heartbeat nudge or a stale status alert, or when changing the timing rules for nudges and alerts.
---

# Agent status watchdog

An agent status page turns red when the watched agent writes no update for longer than its heartbeat. The watchdog checks the status on a schedule and asks the agent for a fresh update before that happens.

[`watchdog_core.js`](watchdog_core.js) is the one place that decides each check. It takes the status, the watchdog's memory of earlier checks, the time and optional settings. It returns the level, the action, the new memory and the time of the next check. It reads no files and sends no messages, so the tests prove every rule it applies.

## Levels

| Level | When | What the watchdog does |
| --- | --- | --- |
| fresh | The update is at most 60 percent of the heartbeat old. | Nothing. It sleeps until the first nudge time. |
| aging or nudged | The update is past 60 percent of the heartbeat and the heartbeat has not lapsed. | It nudges the agent, then waits 60 seconds, then doubles the wait each time, up to 600 seconds. |
| red | The heartbeat lapsed on an unfinished run. This is the same rule the page uses. | It alerts the agent, and the first alert of a quiet spell also flags the owner. It repeats the alert to the agent at most every 30 minutes. |
| finished | Every task is done or skipped. | Nothing, and it never checks again. |
| invalid | The page cannot read the status. | It asks the agent to fix the status, with the same waits as nudges. It never reports red for bad data. |
| empty | No status exists yet. | Nothing. It checks again later. |

A new update clears every nudge and alert in the memory. A bad or empty read keeps them, so a short read failure never restarts the alerts.

## What the core promises

| Promise | How it holds |
| --- | --- |
| Nudges come only before red | A nudge needs an age past 60 percent of the heartbeat and at most the heartbeat. |
| Red matches the page to the millisecond | At the heartbeat the level is not red. One millisecond later it is red. |
| A watchdog that sleeps as told always nudges first | The next check time lands on the first nudge time, so a watchdog that waits the given time nudges before red. |
| Nudges slow down | Each wait doubles from the first wait to the largest wait, and never gets shorter. |
| Alerts do not repeat too often | Two alerts are at least the alert wait apart. |

With a 300 second heartbeat, the watchdog nudges at 181 seconds and 241 seconds and alerts at 301 seconds.

## Settings

Pass any of these to `decide` to change a default. Values that would break a promise above throw an error.

| Setting | Default | Meaning |
| --- | --- | --- |
| `nudge_ratio` | 0.6 | Share of the heartbeat after which nudges start. Above 0 and below 1. |
| `first_nudge_gap_seconds` | 60 | Wait after the first nudge. |
| `max_nudge_gap_seconds` | 600 | Largest wait between nudges. |
| `alert_repeat_seconds` | 1800 | Smallest wait between two alerts. |
| `poll_seconds` | 60 | Longest sleep between checks. |

## Proof

[`watchdog_core.test.mjs`](watchdog_core.test.mjs) runs the core through fast-check property tests and worked examples. Set `WATCHDOG_PROPERTY_RUNS` for more cases per property.

```bash
node --test .agents/skills/agent-status-watchdog/*.test.mjs
```
