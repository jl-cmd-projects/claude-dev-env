# Asks

**When this applies:** Every user ask on Claude Code, Codex, and Cursor.

## In brief

Work every ask continuously until done with observed proof, or blocked on something only the user can give. Track each ask as one task item and keep status current. `open_tasks_stop_gate.py` adds a note to the next prompt when a turn leaves work undone or misleads on status.

## Rule

- Work every ask immediately without deadlines or "later"/"next time"/"parked"; stop only when done with proof or blocked on user-only input (decision, approval, account, credential), surfaced in the same reply.
- Unrelated defects found along the way count as handled once named in an issue or open PR.
- Track each ask as one item named by its outcome in the user's words in `TaskCreate`, `TodoWrite`, or Codex `update_plan` (no procedure/playbook/skill names — keep steps in a private file like `todo.md`). Move to in progress on start, completed only after proof; update at each step on long turns so the list never lags. Keep blocked items open and state what the user must give.
- When asked for status, report done, in progress, left, and needs user.

## Completion reports

Judge completion against the user's outcome and acceptance conditions. Report the main outcome complete when only incidental recordkeeping remains (preserve the goal and evidence, do reachable admin now, track administration as a separate open follow-up, report main outcome first and admin separately when useful). Missing deliverables, required verification, governing approvals, stated prerequisites, or usability/safety/completeness gaps keep the goal open.

## Asks ledger

When `ledger.py` and `asks_check.py` exist on the host:
- Log progress with `ledger.py update --id <id> --progress --note "<what was done>"` (edits without `--progress` do not count).
- Close only with `ledger.py close --id <id> --proof <proof>`.
- Run `asks_check.py --agent <name> --self <name>` before reporting or ending a turn; act on or surface every flagged row now.

## Enforcement

- **Claude Code (`hooks.json`):** `open_tasks_stop_gate.py` runs a small stop-judge call ([stop judge](../rule-guides/question-presentation.md#the-stop-judge)) and registers on `~/.claude-profiles/*/settings.json` too, removing older closing-round Stop entries (skipping linked/self-copied gates; uninstall removes only those entries; invalid JSON profiles are logged under Action needed with path and parse error on install while the rest continues, and stop uninstall only if naming either gate so the manifest stays and a rerun removes them, while profiles naming neither stay untouched). `task_subject_outcome_gate.py` denies procedure-step task subjects ([conduct gates](../../hooks/features/conduct-gates.md)). `tracking_nudge.py` (`UserPromptSubmit`, non-blocking; runs only when a prompt starts a turn, so mid-turn notices get no note) reminds on the first work prompt (and first after compaction), and adds a clear-flag note on event turns when the title shows a red flag (excluding `<wake reason="external-event">`, `[SYSTEM NOTIFICATION - NOT USER INPUT]`, quoted closing tags, multi-envelopes, lead lines, and empty/`human` senders in any letter case).
- **Codex (`$CODEX_HOME/hooks.json`):** `open_tasks_stop_gate.py` holds no turn and prints nothing. It saves a note for the next prompt when all three apply: prompt asks for work (not a question/`thanks!`/`<task-notification>`), turn ran a work tool (excluding tracker, title, `AskUserQuestion`, hearthbot decision card, Codex `request_user_input`, `ToolSearch`, `TaskList`, `TaskGet`), and made no tracker call (`TaskCreate`, `TaskUpdate`, `TodoWrite`, Codex `update_plan`, `mcp__ccd_turn__update_plan`). Question-only turns pass. It also saves a note, once per turn, for an unrequested later-report promise or a chat open-decision list without a question tool call ([conduct gates](../../hooks/features/conduct-gates.md)). A Codex child stop saves no note: the child gets no later prompt, and the parent did not write that reply.
- **Lost notes:** a Stop finding reaches the agent only through the next prompt, so a session with no later prompt loses it. A one-shot `claude -p` run ends after its single reply, so its Stop findings go nowhere. Cursor registers no prompt hook, so the installer registers no open tasks `stop` entry in `~/.cursor/hooks.json` and removes one an earlier install wrote.

## Cursor

- `sessionStart` runs `cursor_agents_guidance.py` to inject installed `AGENTS.md` as `additional_context`.
- Verified on interactive `cursor-agent` (2026.10.16, Windows): `sessionStart` injects guidance; commands run via `pwsh -NonInteractive -File` (`&` prefixes quoted paths with spaces; Cursor editor 3.24.12 shares that rule).
- Limits: `cursor-agent -p` skips `stop`/`beforeSubmitPrompt`; Cursor editor untested; when Claude Code hooks from this package are installed in the same home, Cursor also runs `~/.claude/settings.json` hooks, so those Stop hooks run at each Cursor stop (the gate skips `loop_count > 0`); one Claude-format entry in `~/.cursor/hooks.json` makes Cursor skip the whole file (installer writes native entries only and converts older ones).
