---
name: work-board
description: >-
  A live board of every channel and the threads and tasks in it: what needs the person first, then what each channel is doing and where each thread stands. It turns red when the board stops updating, and marks a working thread red when it goes quiet. Use when asked for one page that keeps someone up to date on all their channels and agent threads, or when writing or keeping such a board current.
---

# Work board

A board is one `work-board/1` JSON (JavaScript Object Notation) record, described in [`work-board.schema.json`](work-board.schema.json). [`board_core.js`](board_core.js) is the one place that decides what a record means: whether it is valid, whether it is fresh, which items need the person, and which working threads have gone quiet.

Check a record before writing it:

```bash
node check_board.mjs board.json
```

## What the core promises

| Promise | How it holds |
| --- | --- |
| It never looks current when it is not | Past `heartbeat_seconds` with no write, the whole board is stale and red, and nothing moves. |
| A stopped thread shows | A working thread with no activity for longer than `quiet_seconds` before the snapshot is flagged as gone quiet, in red. |
| Silence is measured from what was seen | Quiet time runs to the snapshot time, never to the viewer's clock, so opening the page later does not change any flag. |
| Everything that needs the person is listed, with a link | Waiting, review and failed items all go in the needs-you list, first. A record where one has no link or no request is refused. |
| Bad data is never shown | A record that fails its checks shows no rows, counts or list, only the problems in plain sentences. |
| A round writes only what changed | Channels and items sit under their ids, so a merge of a few fields gives the same board as writing the whole record. |

## Proof

```bash
node --test .agents/skills/work-board/*.test.mjs
```

- [`board_core.test.mjs`](board_core.test.mjs): property tests with fast-check and a worked example.
- [`check_board.test.mjs`](check_board.test.mjs): the command the collector runs before each write.
