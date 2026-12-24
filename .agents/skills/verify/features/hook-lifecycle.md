# Hook lifecycle

The installed package registers SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, SubagentStart, Stop, PermissionDenied, SessionEnd, and InstructionsLoaded hooks. A hook adds context or rewrites a tool input. One PostToolUse hook, `verify_before_acting.py`, returns `block` after a mutating call whose reasoning hedges about what the call changes, and the call it reads has already run. For an `Agent` or `Task` spawn it returns `additionalContext` and no `block`. Policy checks run as linters and continuous-integration jobs.

## Sub-features

- `hook-roster` puts every `hooks/hooks.json` entry into the installed `settings.json`, with paths under the installed hooks tree.
- `session-start-envelope` returns a `SessionStart` envelope with `additionalContext` from `working_style_prompt.py`.
- `bash-rewrite` returns a `PreToolUse` envelope that prefixes `MSYS2_ARG_CONV_EXCL` on a `git show <rev>:<path>` call and omits `permissionDecision`.
- `spawn-pass-through` adds no poteto-mode line to an `Agent` or `Task` prompt.
- `poteto-reminder` tells a workflow helper to load poteto-mode at its start, and tells a session that invoked the skill to load it again after a compaction drops it.
- `verify-before-acting` returns a `PostToolUse` `block` after a mutating call whose reasoning hedges about what the call changes, with no text from the reasoning in the message. A hedge about something else gets a note as `additionalContext`. A hedged `Agent` or `Task` spawn gets an advisory as `additionalContext` instead. The first hook process to claim a `tool_use_id` sends the message, so two registrations send it once.
- `policy-lint-timing` runs policy checks from `cde lint` and CI only.

## How to get to it (user POV)

- Install the package, then start a Claude Code or Codex session.
- Spawn a subagent through `Agent` or `Task`.
- Compact a session, start a Workflow helper, or submit a prompt.
- Run a Bash `git show` command with a `<rev>:<path>` argument.
- Make a `Write`, `Edit`, `apply_patch`, `Bash`/`PowerShell`, or MCP write call after reasoning that hedges.

## Driving it with the install playtest

Preconditions:

- `node` and `python3` are on `PATH`.
- `<scratch>` is an empty directory under the OS temporary root or the session scratchpad.

- **Install and start two hooks.** Run `node packages/claude-dev-env/scripts/ci/install-playtest.mjs --home <scratch> --evidence <scratch>-evidence` from the repository root. Exit code `0`. Four `[PASS] playtest` lines name `install`, `session_start_hook`, `blocking_hook`, and `retired_deepen_absent`, each with an evidence path and a `sha256=` digest.
- **Read the roster.** Open `<scratch>/.claude/settings.json`. `hooks.SessionStart` has a `compact` group, `hooks.SubagentStart` has a `workflow-subagent` group, and `hooks.UserPromptSubmit` has a group. Each of those runs `<scratch>/.claude/hooks/session/skill_loaded_reminder.py`. `hooks.MessageDisplay` is absent.
- **Spawn pass-through.** No `hooks.PreToolUse` group in `<scratch>/.claude/settings.json` or `<scratch>/.codex/hooks.json` runs `skill_loaded_reminder.py`, so the reminder adds no poteto-mode line to a spawn prompt. Piping `{"hook_event_name":"PreToolUse","tool_name":"Agent","tool_input":{"prompt":"Reply leaf."}}` into the script prints nothing, and the exit code is `0`.
- **Compaction reminder.** Write `<scratch>/skill.jsonl` with an assistant record holding a `tool_use` block named `Skill` with input `{"skill":"poteto-mode"}`, then a record with `subtype` `compact_boundary`. Pipe `{"hook_event_name":"SessionStart","source":"compact","transcript_path":"<scratch>/skill.jsonl"}`. The `SessionStart` envelope's `additionalContext` starts `The context was just compacted`. The same payload without `transcript_path`, or with `"source":"startup"`, prints nothing.
- **Workflow helper.** Pipe `{"hook_event_name":"SubagentStart","agent_type":"workflow-subagent"}`. The `SubagentStart` envelope's `additionalContext` starts `The poteto-mode skill is not loaded`.
- **User turn.** Pipe `{"hook_event_name":"UserPromptSubmit","transcript_path":"<file>"}`. `<scratch>/skill.jsonl` returns the not-loaded reminder, since its `Skill` call for `poteto-mode` comes before its last `compact_boundary`. A transcript without such a call prints nothing, and so does a transcript whose last such call follows its last `compact_boundary`.
- **Hedged write.** Write `<scratch>/transcript.jsonl` with two assistant records that share `message.id` `m1`. The first holds a `thinking` block reading `The config probably lives in settings.json.`, and the second holds a `tool_use` block with `id` `t1`. Set `HOME` and `USERPROFILE` to `<scratch>`, then pipe `{"hook_event_name":"PostToolUse","tool_name":"Write","tool_input":{"file_path":"settings.json"},"tool_use_id":"t1","transcript_path":"<scratch>/transcript.jsonl"}` into `python3 <scratch>/.claude/hooks/blocking/verify_before_acting.py`. Stdout is one envelope with `decision` `block` and a `reason` that holds no word of the hedge sentence. `<scratch>/.claude/logs/verify-before-acting.jsonl` gains a `blocked` line that names the hedge phrase `probably`. The same payload piped in again prints nothing. With a third assistant record that shares `message.id` `m1` and holds a `tool_use` block with `id` `t2`, the same payload with `tool_name` `Agent` and `tool_use_id` `t2` prints an envelope whose `hookSpecificOutput.additionalContext` holds no word of the hedge sentence, with no `decision` key, and the log gains an `advised` line. The same payload with `tool_name` `Read` prints nothing and logs nothing. To prove an installed copy, run the same pipe with `HOME` and `USERPROFILE` set to a scratch folder and the script path set to the installed `blocking/verify_before_acting.py`; the `reason` must start `This Write call ran with an unchecked claim behind it.` Then check new transcripts by name, never by a recursive search of the projects folder, which the transcript-walk hook blocks. For each session file written after the install, run `grep 'hook_response\|additionalContext\|"decision"' <session file> | grep -c "The reasoning behind this"`; each count must be 0. A line outside hook output, such as a read of the test file, can hold the sentence and does not count.
- **Proof.** Keep `<scratch>-evidence`, the four playtest lines, and the stdout of each piped payload. Remove `<scratch>` after the run.

## Gotchas

- Blocking `PreToolUse` hooks can return `deny` or `ask` (for example `secret_input_gate.py`, `image_read_size_gate.py`, and `merge_review_gate.py`). A `bash-rewrite` envelope sets `updatedInput` and omits `permissionDecision`. The one `block` comes from `verify_before_acting.py` after a `Write`, `Edit`, `apply_patch`, `Bash`/`PowerShell`, or MCP write call has run, so the change stays on disk until the model undoes it. A spawn gets an advisory note in place of the block. A linter fails only its own command.
- Empty stdout with exit `0` is the pass for a quiet branch. Check the exit code before you read silence as a pass.
- A missing or unreadable transcript counts as never invoked, so `UserPromptSubmit` and the compact `SessionStart` print nothing.
- `--home` keeps the scratch home after the run. Without `--home`, the playtest removes its own scratch home.
- `--skip-install` grades the tree already in `--home`. Use it to read back a broken install. A fresh run without it reinstalls over the break.
- A roster line that names `test_failure_recorder.py` or `msys_path_conversion_advisor.py` comes from a stale install. A reinstall removes every path in `RETIRED_HOOK_REGISTRATION_RELATIVE_PATHS`.
