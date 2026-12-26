---
name: task-build
description: Record open session tasks without starting or assigning them.
argument-hint: "[optional: a list of tasks to capture, or omit to scan the session]"
disable-model-invocation: true
---

Merge unfinished requests, arguments and plan items into the [host task list](reference/tool-routing.md). Read the existing plan first since `update_plan` overwrites it. Report the tool, new subjects and counts added or already tracked.
