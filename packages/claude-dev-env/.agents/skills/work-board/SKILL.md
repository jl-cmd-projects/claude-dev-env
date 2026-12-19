---
name: work-board
description: >-
  The core of a live board of every channel and the threads and tasks in it. It checks a work-board record, decides whether it is fresh, lists what needs the person first, flags a working thread that went quiet, and refuses any channel or item without its own link. Use when writing, checking or showing a work-board record.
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

Every channel and every item carries its own `url`: a secure web address such as `https://claude.ai/code/project/<channel id>?thread=<thread id>`, or an app link. A thread needs `last_activity_at`. An item whose `state` is `waiting`, `review` or `failed` needs the person, and also needs `needs`, one line on what it needs.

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
| Everything on the board opens with one tap | A channel or item with no link is refused, and everything that needs the person is listed first. |
| Bad data is never shown | A record that fails its checks shows no rows, counts or list, only the problems in plain sentences. |

## Proof

```bash
cd packages/claude-dev-env && node --test .agents/skills/work-board/*.test.mjs
```

- [`board_core.test.mjs`](board_core.test.mjs): property tests with fast-check and a worked example.
- [`check_board.test.mjs`](check_board.test.mjs): the command the collector runs before each write.
- [`build_page.test.mjs`](build_page.test.mjs): the built page carries the core byte for byte, and its words use no short forms.
- [`layout.test.mjs`](layout.test.mjs): Chrome at 1280 by 800, 390 by 844 and 360 by 740 pixels in six states, with a link on every row. It skips when no Chrome is present, and runs on GitHub.
