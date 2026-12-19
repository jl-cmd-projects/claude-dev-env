---
name: work-board
description: >-
  The core of a live board of every channel and the threads and tasks in it. It checks a work-board record, decides whether it is fresh, lists what needs the person first, flags a working thread that went quiet, and builds every channel, thread and task link from its own ids. Use when writing, checking or showing a work-board record.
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
| `channels` | Each channel under its `chan_` id: `position`, `name`, optional `main`, set only on the main channel, optional `focus`, and `items` |
| `channels.<id>.items` | Each thread under its `cmsg_` thread id, or each task under its task id: `kind`, `title`, `state`, and optional `last_activity_at`, `stands` and `needs` |

A record holds no links. The core builds each one from ids, so a channel page can never stand in for a thread:

| What | Link the core builds |
| --- | --- |
| The main channel | `https://claude.ai/messages` |
| Any other channel | `https://claude.ai/messages/<channel id>` |
| A thread | `https://claude.ai/code/project/<channel id>?thread=<thread id>` |
| A task | `aibo://task/<task id>` |

A record with a `url` field anywhere is refused, and so is an item whose id is not a thread id or a task id. A thread needs `last_activity_at`. An item whose `state` is `waiting`, `review` or `failed` needs the person, and also needs `needs`, one line on what it needs.

## Keep it current

One collector writes the board. [`COLLECTOR.md`](COLLECTOR.md) is its full procedure: what to read each round, how to map thread states, which link each channel, thread and task gets, the words to use, and how a routine keeps it running. Before each write it runs [`check_board.mjs`](check_board.mjs), which loads the same core:

```bash
node check_board.mjs board.json
```

## Make the page

```bash
node build_page.mjs --out index.html --title "Every channel"
```

Publish `index.html`, declare the `db` capability with `{"rules":[{"path":"board","read":"view","write":"admin"}]}`, then write each record to page database document `board/current`. The open page shows each write within seconds, with no republish. Each channel name and each item title on the page is its link.

When the page's owner or an editor views it, each open thread has a Close button and each channel a Close all button. A press sends Claude a comment on the page, in the viewer's own name, asking it to close that thread or every open thread in that channel, with its id and link. The Claude session that published the page receives it, so publish the page from the session that can close threads, usually the main channel's. Declare `comments` beside `db` for these buttons.

## What the core promises

| Promise | How it holds |
| --- | --- |
| It never looks current when it is not | Past `heartbeat_seconds` with no write, the whole board is stale and red, and nothing moves. |
| A stopped thread shows | A working thread with no activity for longer than `quiet_seconds` before the snapshot is flagged as gone quiet, in red. |
| Silence is measured from what was seen | Quiet time runs to the snapshot time, never to the viewer's clock, so opening the board later does not change any flag. |
| Every button opens its own item | The core builds each link from the item's own ids, and a record that brings its own link is refused. Everything that needs the person is listed first. |
| Bad data is never shown | A record that fails its checks shows no rows, counts or list, only the problems in plain sentences. |

## Proof

```bash
cd packages/claude-dev-env && node --test .agents/skills/work-board/*.test.mjs
```

- [`board_core.test.mjs`](board_core.test.mjs): property tests with fast-check and a worked example.
- [`board_links.test.mjs`](board_links.test.mjs): every link opens its own item, a core that sends items to their channel page fails, and the Dec 18 record that did so is refused.
- [`check_board.test.mjs`](check_board.test.mjs): the command the collector runs before each write.
- [`build_page.test.mjs`](build_page.test.mjs): the built page carries the core byte for byte, and its words use no short forms.
- [`layout.test.mjs`](layout.test.mjs): Chrome at 1280 by 800, 390 by 844 and 360 by 740 pixels in six states, with a link on every row. It skips when no Chrome is present, and runs on GitHub.
