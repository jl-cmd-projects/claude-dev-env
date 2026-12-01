#!/usr/bin/env python3
"""PostToolUse dispatcher that hosts the Bash hook chain running after a call.

Named ``bash_post_call_dispatcher`` rather than the more obvious
``bash_post_tool_use_dispatcher``: ``bin/install.test.mjs`` counts every
PostToolUse command whose text contains the literal substring
``post_tool_use_dispatcher.py`` and asserts exactly one match, against the
unrelated Write/Edit dispatcher in ``validation/post_tool_use_dispatcher.py``.
That check carries no basename anchor (its PreToolUse sibling does), so a
correctly-named Bash-side sibling here would read as a second match of an
unrelated dispatcher. This name carries the same meaning without the
collision, and needs no change to that shared, out-of-scope test file.

Reads the tool payload from stdin once, selects the hosted hooks applicable to
the payload's tool name, and runs each one in-process via the shared
hosted-hook runner. The dispatcher runs the whole roster unconditionally and
forwards two things. A hosted hook may print a
``hookSpecificOutput.additionalContext`` string (the PR done reminder does),
and the dispatcher joins every such string into one PostToolUse payload. A
hosted hook may also print a ``decision: block`` payload with a ``reason``
(the verify-before-acting gate does); the dispatcher then writes one block
payload whose reason joins every block reason, carrying the joined context
with it. A hook that prints nothing adds nothing. A hosted hook that
exits 2 makes the dispatcher exit 2 after the whole roster runs, and on
PostToolUse the host then shows that hook's stderr to the model.

A single hosted hook crash fails open: ``run_hook_capturing_output`` isolates
it, so it contributes nothing and does not stop the remaining hosted hooks.

One interpreter start here serves the whole roster: every hosted hook's
imports load once into this process rather than once per hook.
"""

from __future__ import annotations

import json
import sys

import _path_setup  # noqa: F401

from hooks_constants.bash_post_call_dispatcher_constants import (
    ADDITIONAL_CONTEXT_JOIN_SEPARATOR,
    ADDITIONAL_CONTEXT_KEY,
    ALL_BASH_POST_TOOL_USE_HOSTED_HOOK_ENTRIES,
)
from hooks_constants.bash_post_call_dispatcher_constants import POST_TOOL_USE_HOOK_EVENT_NAME
from hooks_constants.hook_specific_output_keys import (
    HOOK_EVENT_NAME_KEY,
    HOOK_SPECIFIC_OUTPUT_KEY,
)
from hooks_constants.post_tool_use_dispatcher_constants import (
    BLOCK_DECISION,
    DECISION_KEY,
    REASON_KEY,
)
from hooks_constants.post_tool_use_context import write_post_tool_use_context_to_stdout
from hooks_constants.bash_pre_tool_use_dispatcher_constants import BashHostedHookEntry
from hooks_constants.hosted_hook_runner import (
    HostedHookRun,
    host_exit_code,
    run_hook_capturing_output,
    resolved_hook_script_path,
    run_dispatcher_main,
)


def select_applicable_entries(tool_name: str) -> list[BashHostedHookEntry]:
    """Return the ordered hosted-hook entries that apply to tool_name."""
    return [
        each_entry
        for each_entry in ALL_BASH_POST_TOOL_USE_HOSTED_HOOK_ENTRIES
        if tool_name in each_entry.applicable_tool_names
    ]


def _hook_output_object(captured_stdout: str) -> dict[str, object] | None:
    """Return the JSON object a hosted hook printed, or None for anything else."""
    if not captured_stdout.strip():
        return None
    try:
        hook_output = json.loads(captured_stdout)
    except json.JSONDecodeError:
        return None
    return hook_output if isinstance(hook_output, dict) else None


def block_reason_from_hook_output(captured_stdout: str) -> str | None:
    """Return the reason of a ``decision: block`` payload a hosted hook printed, or None.

    Output that is not a JSON object, or whose decision is not block, returns
    None. A block with no string reason returns an empty string, so it still
    blocks.
    """
    hook_output = _hook_output_object(captured_stdout)
    if hook_output is None or hook_output.get(DECISION_KEY) != BLOCK_DECISION:
        return None
    block_reason = hook_output.get(REASON_KEY)
    return block_reason if isinstance(block_reason, str) else ""


def additional_context_from_hook_output(captured_stdout: str) -> str | None:
    """Return the additionalContext string a hosted hook printed, or None.

    Empty output, non-JSON output, and JSON without a non-empty
    ``hookSpecificOutput.additionalContext`` string all return None.
    """
    hook_output = _hook_output_object(captured_stdout)
    if hook_output is None:
        return None
    hook_specific_output = hook_output.get(HOOK_SPECIFIC_OUTPUT_KEY)
    if not isinstance(hook_specific_output, dict):
        return None
    additional_context = hook_specific_output.get(ADDITIONAL_CONTEXT_KEY)
    if not isinstance(additional_context, str) or not additional_context.strip():
        return None
    return additional_context


def _write_block_to_stdout(all_block_reasons: list[str], all_additional_context: list[str]) -> None:
    """Write one PostToolUse block payload joining every block reason and context note."""
    hook_specific_output: dict[str, object] = {HOOK_EVENT_NAME_KEY: POST_TOOL_USE_HOOK_EVENT_NAME}
    if all_additional_context:
        hook_specific_output[ADDITIONAL_CONTEXT_KEY] = ADDITIONAL_CONTEXT_JOIN_SEPARATOR.join(
            all_additional_context
        )
    block_payload = {
        DECISION_KEY: BLOCK_DECISION,
        REASON_KEY: ADDITIONAL_CONTEXT_JOIN_SEPARATOR.join(all_block_reasons),
        HOOK_SPECIFIC_OUTPUT_KEY: hook_specific_output,
    }
    sys.stdout.write(json.dumps(block_payload))
    sys.stdout.flush()


def dispatch(payload_text: str, tool_name: str) -> int:
    """Run every hosted hook applicable to tool_name, forward their output, and return the exit code.

    Each hosted hook's crash is isolated by ``run_hook_capturing_output``, so
    one hook failing never stops a later one in the same roster. When any hook
    printed a block, one block payload goes to stdout with every block reason
    and every additionalContext string. Otherwise every additionalContext
    string is joined into one PostToolUse payload; when no hook printed one,
    nothing is written. Returns 2 when a hosted hook exited 2, so the host
    shows that hook's stderr to the model, and 0 otherwise.
    """
    all_runs: list[HostedHookRun] = []
    all_additional_context: list[str] = []
    all_block_reasons: list[str] = []
    for each_entry in select_applicable_entries(tool_name):
        script_path = resolved_hook_script_path(each_entry.script_relative_path)
        hook_run = run_hook_capturing_output(script_path, payload_text)
        all_runs.append(hook_run)
        additional_context = additional_context_from_hook_output(hook_run.captured_stdout)
        if additional_context is not None:
            all_additional_context.append(additional_context)
        block_reason = block_reason_from_hook_output(hook_run.captured_stdout)
        if block_reason is not None:
            all_block_reasons.append(block_reason)
    if all_block_reasons:
        _write_block_to_stdout(all_block_reasons, all_additional_context)
    elif all_additional_context:
        write_post_tool_use_context_to_stdout(
            ADDITIONAL_CONTEXT_JOIN_SEPARATOR.join(all_additional_context)
        )
    return host_exit_code(all_runs)


def main() -> None:
    """Read stdin once and dispatch the Bash PostToolUse hosted-hook roster."""
    run_dispatcher_main(dispatch)


if __name__ == "__main__":
    main()
