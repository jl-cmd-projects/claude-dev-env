---
name: usage-pause
description: Pause until the five-hour usage window resets, keeping agent contexts warm.
argument-hint: "[reset time like 10:20pm | duration like 74m]"
---

Run `python "${CLAUDE_SKILL_DIR}/scripts/resolve_usage_window.py"`. For manual times or exit 2 use `--override "10:20pm"` or a duration from the user. Overrides lack weekly data. Desktop and CLI may count different accounts. Never refresh OAuth from a script, as token rotation can log out the CLI.

If `weekly_near_cap`, report utilization and reset time and stop. Skip waiting for an empty `stages_seconds`.

Before canceling recurring loops, save every schedule and prompt. Carry that list, reset time and remaining durations through each ScheduleWakeup in order. At each stage ping live and idle agents with “status checkpoint: reply with where you stand, do not start new work” to avoid cold cache reloads. Record results without new dispatch. On the final wake restore the saved loops and resume the task list.
