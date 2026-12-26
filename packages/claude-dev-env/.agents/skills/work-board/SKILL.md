---
name: work-board
description: Collect, validate and display a board of channels, threads and tasks.
---

One [collector](COLLECTOR.md) writes `work-board/1` snapshots with item IDs so each Open button reaches its own thread or task. Check each snapshot with `node check_board.mjs board.json` before writing.

Publish the output of `node build_page.mjs --out index.html --title "Every channel"` with `db` rules `{"rules":[{"path":"board","read":"view","write":"admin"}]}`. Set `board/current` to each full snapshot.

From package root run `node --test .agents/skills/work-board/*.test.mjs` including Chrome layout checks.
