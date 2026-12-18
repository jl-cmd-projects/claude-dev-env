---
name: work-board
description: >-
  A live board of every channel and the threads and tasks in it: what needs the person first, then what each channel is doing and where each thread stands, each with its own link. It turns red when the board stops updating, and marks a working thread red when it goes quiet. Use when asked for one page that keeps someone up to date on all their channels and agent threads, or when writing or keeping such a board current.
---

# Work board

A board is one `work-board/1` JSON (JavaScript Object Notation) record. [`board_core.js`](board_core.js) is the one place that decides what a record means: whether it is valid, whether it is fresh, which items need the person, and which working threads have gone quiet. Everything that shows or checks a board loads that same file.

## The record

| Field | What it holds |
| --- | --- |
| `schema` | Always `work-board/1` |
| `title`, `updater` | The board's name and who writes it |
| `updated_at` | When the writer took this snapshot, a full time with a zone |
| `heartbeat_seconds` | Past this with no new snapshot, the whole board is stale (60 to 3600) |
| `quiet_seconds` | A working thread silent longer than this before the snapshot has gone quiet (60 to 86400) |
| `channels` | Each channel under its id: `position`, `name`, `url`, optional `focus`, and `items` |
| `channels.<id>.items` | Each thread or task under its id: `kind`, `title`, `state`, `url`, and optional `last_activity_at`, `stands` and `needs` |

Every channel and every item carries its own `url`: a secure web address, or an app link such as `aibo://task/<task id>`. A thread needs `last_activity_at`. An item whose `state` is `waiting`, `review` or `failed` needs the person, and also needs `needs`, one line on what it needs.

## What the core promises

| Promise | How it holds |
| --- | --- |
| It never looks current when it is not | Past `heartbeat_seconds` with no write, the whole board is stale and red, and nothing moves. |
| A stopped thread shows | A working thread with no activity for longer than `quiet_seconds` before the snapshot is flagged as gone quiet, in red. |
| Silence is measured from what was seen | Quiet time runs to the snapshot time, never to the viewer's clock, so opening the board later does not change any flag. |
| Everything on the board opens with one tap | A channel or item with no link is refused, and everything that needs the person is listed first. |
| Bad data is never shown | A record that fails its checks shows no rows, counts or list, only the problems in plain sentences. |

## Proof

```bash
cd packages/claude-dev-env && node --test .agents/skills/work-board/*.test.mjs
```

[`board_core.test.mjs`](board_core.test.mjs) holds property tests with fast-check and a worked example.
