"""Behavior tests for the nonblocking PostToolUse dispatcher roster."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS_DIR = str(Path(__file__).resolve().parent.parent)
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)

_VALIDATION_DIR_STR = str(Path(__file__).resolve().parent)
if _VALIDATION_DIR_STR not in sys.path:
    sys.path.insert(0, _VALIDATION_DIR_STR)

from hooks_constants.post_tool_use_dispatcher_constants import (  # noqa: E402, I001
    ALL_POST_HOSTED_HOOK_ENTRIES,
    BLOCK_DECISION,
    BLOCKING_CRASH_DENY_REASON,
    EMPTY_REASON_BLOCK_FALLBACK,
    PLUGIN_ROOT_PLACEHOLDER,
    PostHostedHookEntry,
)
from post_tool_use_dispatcher import (  # noqa: E402, I001
    PostHostedHookResult,
    aggregate_post_hosted_hook_results,
)

_VALIDATION_DIR = Path(__file__).resolve().parent
_HOOKS_ROOT = _VALIDATION_DIR.parent
_PLUGIN_ROOT = _HOOKS_ROOT.parent
_DISPATCHER_SCRIPT = str(_VALIDATION_DIR / "post_tool_use_dispatcher.py")

_WRITE_TOOL_NAME = "Write"
_EDIT_TOOL_NAME = "Edit"


def _resolve_extra_arguments(each_entry: PostHostedHookEntry) -> list[str]:
    """Resolve a hook entry's relative arguments against the plugin root."""
    resolved_arguments: list[str] = []
    for each_relative_path in each_entry.extra_argument_relative_paths:
        if each_relative_path == PLUGIN_ROOT_PLACEHOLDER:
            resolved_arguments.append(str(_PLUGIN_ROOT))
        else:
            resolved_arguments.append(str(_PLUGIN_ROOT / each_relative_path))
    return resolved_arguments


def _environment_without_git_hook_variables() -> dict[str, str]:
    """Return the environment without variables Git adds to hook processes.

    Removing GIT_-prefixed variables keeps subprocess project discovery rooted in
    the current checkout.
    """
    return {
        each_name: each_value
        for each_name, each_value in os.environ.items()
        if not each_name.startswith("GIT_")
    }


def _run_hook_subprocess(
    each_entry: PostHostedHookEntry, payload_text: str
) -> subprocess.CompletedProcess[str]:
    """Run one hosted hook subprocess and capture its streams."""
    script_path = str(_HOOKS_ROOT / each_entry.script_relative_path)
    command = [sys.executable, script_path, *_resolve_extra_arguments(each_entry)]
    return subprocess.run(
        command,
        check=False,
        input=payload_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_environment_without_git_hook_variables(),
    )


def _run_dispatcher(payload_text: str) -> subprocess.CompletedProcess[str]:
    """Run the PostToolUse dispatcher and capture its streams."""
    return subprocess.run(
        [sys.executable, _DISPATCHER_SCRIPT, str(_PLUGIN_ROOT)],
        check=False,
        input=payload_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_environment_without_git_hook_variables(),
    )


def _parse_block_decision(completed_process: subprocess.CompletedProcess[str]) -> tuple[bool, str]:
    """Parse a hook's subprocess output into a block flag and reason."""
    stdout_text = completed_process.stdout.strip()
    if not stdout_text:
        return False, ""
    try:
        parsed_output = json.loads(stdout_text)
    except json.JSONDecodeError:
        return False, ""
    if not isinstance(parsed_output, dict):
        return False, ""
    is_block = parsed_output.get("decision") == BLOCK_DECISION
    reason_text = parsed_output.get("reason", "")
    return is_block, reason_text if isinstance(reason_text, str) else ""


def _compute_expected_aggregate(payload_text: str) -> tuple[bool, list[str]]:
    """Run each hosted hook and return whether any blocked plus all reasons."""
    all_block_reasons: list[str] = []
    for each_entry in ALL_POST_HOSTED_HOOK_ENTRIES:
        completed_process = _run_hook_subprocess(each_entry, payload_text)
        is_block, reason_text = _parse_block_decision(completed_process)
        if is_block and reason_text:
            all_block_reasons.append(reason_text)
    return bool(all_block_reasons), all_block_reasons


def _write_payload(file_path: str, content: str) -> str:
    """Build a JSON payload for a Write tool call."""
    return json.dumps(
        {
            "tool_name": _WRITE_TOOL_NAME,
            "tool_input": {"file_path": file_path, "content": content},
        }
    )


def _edit_payload(file_path: str, old_string: str, new_string: str) -> str:
    """Build a JSON payload for an Edit tool call."""
    return json.dumps(
        {
            "tool_name": _EDIT_TOOL_NAME,
            "tool_input": {
                "file_path": file_path,
                "old_string": old_string,
                "new_string": new_string,
            },
        }
    )


def _assert_dispatcher_matches_individual_hooks(payload_text: str) -> None:
    """Assert the dispatcher's decision matches the union of individual hook decisions.

    Runs each hosted hook individually, computes the expected aggregate (block
    if any blocks, union of every blocking reason), then runs the dispatcher and
    asserts an equal outcome.

    Args:
        payload_text: The JSON payload text.
    """
    expected_block, all_expected_reasons = _compute_expected_aggregate(payload_text)
    dispatcher_result = _run_dispatcher(payload_text)
    dispatcher_is_block, dispatcher_reason = _parse_block_decision(dispatcher_result)
    assert dispatcher_is_block == expected_block, (
        f"dispatcher block={dispatcher_is_block} but expected block={expected_block}. "
        f"Dispatcher reason: {dispatcher_reason!r}. "
        f"Expected reasons: {all_expected_reasons!r}"
    )
    for each_expected_reason in all_expected_reasons:
        assert each_expected_reason in dispatcher_reason, (
            f"Missing reason in dispatcher output.\n"
            f"Expected to find: {each_expected_reason!r}\n"
            f"Dispatcher reason: {dispatcher_reason!r}"
        )


def test_clean_edit_of_plain_text_allows() -> None:
    """Dispatcher allows an Edit of a non-Python plain-text file (no hook blocks)."""
    plain_text_path = str(_VALIDATION_DIR / "CLAUDE.md")
    payload_text = _edit_payload(plain_text_path, "old line", "new line")
    _assert_dispatcher_matches_individual_hooks(payload_text)


def test_clean_write_of_nonexistent_path_allows() -> None:
    """Dispatcher allows a Write whose path does not exist (blocking_hook skips)."""
    missing_path = str(_VALIDATION_DIR / "does_not_exist_dispatcher_probe.txt")
    payload_text = _write_payload(missing_path, "hello world\n")
    _assert_dispatcher_matches_individual_hooks(payload_text)


def test_edit_of_non_html_allows() -> None:
    """Dispatcher allows an Edit of an existing non-HTML file."""
    existing_path = str(Path(__file__).resolve())
    payload_text = _edit_payload(existing_path, "old", "new")
    _assert_dispatcher_matches_individual_hooks(payload_text)


def test_malformed_payload_allows_fail_open() -> None:
    """Dispatcher allows when the payload is malformed, matching fail-open posture."""
    dispatcher_result = _run_dispatcher("not valid json {{{")
    is_block, _reason = _parse_block_decision(dispatcher_result)
    assert not is_block, "Dispatcher must allow on malformed payload (fail-open)"
    assert dispatcher_result.returncode == 0, (
        f"Dispatcher must exit 0 on malformed payload, got {dispatcher_result.returncode}"
    )


def test_empty_payload_allows_fail_open() -> None:
    """Dispatcher allows when stdin is empty, matching fail-open posture."""
    dispatcher_result = _run_dispatcher("")
    is_block, _reason = _parse_block_decision(dispatcher_result)
    assert not is_block, "Dispatcher must allow on empty payload (fail-open)"
    assert dispatcher_result.returncode == 0, (
        f"Dispatcher must exit 0 on empty payload, got {dispatcher_result.returncode}"
    )


def test_formatter_formats_only_untracked_write_and_never_blocks(tmp_path: Path) -> None:
    """Verify formatting applies to untracked Write payloads but not Edit payloads."""
    subprocess.run(
        ["git", "init", str(tmp_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    unformatted_source = "x=1\ny  =  2\n"
    untracked_file = tmp_path / "untracked_module.py"
    untracked_file.write_text(unformatted_source, encoding="utf-8")

    write_payload_text = _write_payload(str(untracked_file), unformatted_source)
    dispatcher_result = _run_dispatcher(write_payload_text)
    is_block, _reason = _parse_block_decision(dispatcher_result)
    assert not is_block, "Formatter must never block a Write through the dispatcher"
    formatted_source = untracked_file.read_text(encoding="utf-8")
    assert formatted_source != unformatted_source, (
        "Formatter must reformat an untracked-file Write through the dispatcher.\n"
        f"On-disk content unchanged: {formatted_source!r}"
    )

    untracked_file.write_text(unformatted_source, encoding="utf-8")
    edit_payload_text = _edit_payload(str(untracked_file), "x=1", "x = 1")
    edit_dispatcher_result = _run_dispatcher(edit_payload_text)
    edit_is_block, _edit_reason = _parse_block_decision(edit_dispatcher_result)
    assert not edit_is_block, "Formatter must never block an Edit through the dispatcher"
    after_edit_source = untracked_file.read_text(encoding="utf-8")
    assert after_edit_source == unformatted_source, (
        "Formatter must not reformat on an Edit (it acts only on an untracked Write).\n"
        f"On-disk content changed to: {after_edit_source!r}"
    )


def test_non_block_stdout_preserved_in_aggregator_allow_path() -> None:
    """Preserve informational stdout when the aggregate allows."""
    informational_text = "https://htmlpreview.github.io/?https://gist.github.com/abc/123"
    all_results = [
        PostHostedHookResult(captured_stdout="", did_crash=False, is_blocking=True),
        PostHostedHookResult(
            captured_stdout=informational_text, did_crash=False, is_blocking=False
        ),
    ]
    aggregated_decision = aggregate_post_hosted_hook_results(all_results)
    assert not aggregated_decision.should_block, (
        "Aggregator must allow when no hook blocks"
    )
    assert informational_text in aggregated_decision.all_non_block_stdout, (
        "Aggregator must preserve non-block hook stdout in all_non_block_stdout.\n"
        f"Expected to find: {informational_text!r}\n"
        f"Got: {aggregated_decision.all_non_block_stdout!r}"
    )


def test_non_block_stdout_preserved_in_aggregator_block_path() -> None:
    """Preserve informational stdout when another hook blocks."""
    blocking_hook_block_json = json.dumps({"decision": BLOCK_DECISION, "reason": "[BLOCKING_HOOK] Type errors: x"})
    informational_text = "https://htmlpreview.github.io/?https://gist.github.com/abc/456"
    all_results = [
        PostHostedHookResult(captured_stdout=blocking_hook_block_json, did_crash=False, is_blocking=True),
        PostHostedHookResult(
            captured_stdout=informational_text, did_crash=False, is_blocking=False
        ),
    ]
    aggregated_decision = aggregate_post_hosted_hook_results(all_results)
    assert aggregated_decision.should_block, (
        "Aggregator must block when blocking_hook_validator blocks"
    )
    assert informational_text in aggregated_decision.all_non_block_stdout, (
        "Aggregator must preserve non-block hook stdout even on the block path.\n"
        f"Expected to find: {informational_text!r}\n"
        f"Got: {aggregated_decision.all_non_block_stdout!r}"
    )


def test_early_hook_crash_does_not_drop_later_blocking_hook_block() -> None:
    """Keep a later blocking hook's decision after an earlier hook crashes."""
    blocking_hook_block_json = json.dumps(
        {"decision": BLOCK_DECISION, "reason": "[BLOCKING_HOOK] Type errors: y"}
    )
    all_results = [
        PostHostedHookResult(captured_stdout="", did_crash=True, is_blocking=False),
        PostHostedHookResult(
            captured_stdout=blocking_hook_block_json, did_crash=False, is_blocking=True
        ),
    ]
    aggregated_decision = aggregate_post_hosted_hook_results(all_results)
    assert aggregated_decision.should_block, (
        "An early non-blocking hook crash must not prevent blocking_hook_validator's block "
        "from reaching the aggregated decision"
    )
    assert any("[BLOCKING_HOOK]" in each_reason for each_reason in aggregated_decision.all_block_reasons), (
        "The blocking_hook block reason must survive in the aggregated decision.\n"
        f"Block reasons: {aggregated_decision.all_block_reasons!r}"
    )


def test_non_blocking_hook_crash_leaves_decision_allow() -> None:
    """Keep the aggregate allowed after a nonblocking hook crashes."""
    all_results = [
        PostHostedHookResult(captured_stdout="", did_crash=True, is_blocking=False),
    ]
    aggregated_decision = aggregate_post_hosted_hook_results(all_results)
    assert not aggregated_decision.should_block, (
        "A non-blocking hook crash must not change an allow to a block"
    )


def test_empty_reason_block_still_blocks_with_fallback_reason() -> None:
    """Use a fallback reason when a block decision has no reason."""
    empty_reason_block_json = json.dumps({"decision": BLOCK_DECISION, "reason": ""})
    all_results = [
        PostHostedHookResult(
            captured_stdout=empty_reason_block_json, did_crash=False, is_blocking=True
        ),
    ]
    aggregated_decision = aggregate_post_hosted_hook_results(all_results)
    assert aggregated_decision.should_block, (
        "An empty-reason block must still block, not downgrade to allow"
    )
    assert EMPTY_REASON_BLOCK_FALLBACK in aggregated_decision.all_block_reasons, (
        "The aggregator must substitute a fallback reason for an empty-reason block.\n"
        f"Got block reasons: {aggregated_decision.all_block_reasons!r}"
    )
    assert empty_reason_block_json not in aggregated_decision.all_non_block_stdout, (
        "An empty-reason block's raw JSON must not leak into the informational stdout"
    )


def test_blocking_hook_crash_surfaces_a_block() -> None:
    """Surface a block with a crash reason when a blocking hook crashes."""
    all_results = [
        PostHostedHookResult(captured_stdout="", did_crash=True, is_blocking=True),
    ]
    aggregated_decision = aggregate_post_hosted_hook_results(all_results)
    assert aggregated_decision.should_block, (
        "A blocking hook crash must surface a block"
    )
    assert aggregated_decision.all_block_reasons, (
        "The block reasons list must be non-empty after a blocking hook crash"
    )
    assert "dispatcher" in aggregated_decision.all_block_reasons[0].lower(), (
        "The block reason from a blocking hook crash must reference the dispatcher.\n"
        f"Got: {aggregated_decision.all_block_reasons[0]!r}"
    )
    assert BLOCKING_CRASH_DENY_REASON in aggregated_decision.all_block_reasons, (
        "The block reason from a blocking hook crash must be the "
        "BLOCKING_CRASH_DENY_REASON constant.\n"
        f"Got: {aggregated_decision.all_block_reasons!r}"
    )

def test_live_roster_contains_only_nonblocking_hooks() -> None:
    assert ALL_POST_HOSTED_HOOK_ENTRIES
    assert all(not each_entry.is_blocking for each_entry in ALL_POST_HOSTED_HOOK_ENTRIES)
    assert tuple(each_entry.script_relative_path for each_entry in ALL_POST_HOSTED_HOOK_ENTRIES) == (
        "workflow/auto_formatter.py",
        "advisory/edit_lint_context.py",
    )


_EXIT_PROBE_SOURCE = "import sys\nsys.stderr.write('probe child says stop\\n')\nsys.exit({exit_code})\n"


def _write_exit_probe(tmp_path: Path, exit_code: int) -> str:
    probe_path = tmp_path / f"exit_{exit_code}_probe.py"
    probe_path.write_text(_EXIT_PROBE_SOURCE.format(exit_code=exit_code), encoding="utf-8")
    return str(probe_path)


@pytest.mark.parametrize(("child_exit_code", "expected_exit_code"), [(2, 2), (1, 0), (0, 0)])
def test_should_pass_a_hosted_hook_exit_two_to_the_host_with_its_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    child_exit_code: int,
    expected_exit_code: int,
) -> None:
    dispatcher_module = sys.modules[aggregate_post_hosted_hook_results.__module__]
    later_marker = tmp_path / "later_hook_ran.txt"
    later_probe = tmp_path / "later_probe.py"
    later_probe.write_text(
        f"from pathlib import Path\nPath({str(later_marker)!r}).write_text('ran')\n",
        encoding="utf-8",
    )
    all_entries = (
        PostHostedHookEntry(script_relative_path=_write_exit_probe(tmp_path, child_exit_code)),
        PostHostedHookEntry(script_relative_path=str(later_probe)),
    )
    monkeypatch.setattr(dispatcher_module, "ALL_POST_HOSTED_HOOK_ENTRIES", all_entries)
    monkeypatch.setattr(sys, "argv", [_DISPATCHER_SCRIPT])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": _WRITE_TOOL_NAME})))

    with pytest.raises(SystemExit) as raised_exit:
        dispatcher_module.main()

    assert (raised_exit.value.code or 0) == expected_exit_code
    assert "probe child says stop" in capsys.readouterr().err
    assert later_marker.exists()


@pytest.mark.parametrize(
    ("probe_source", "expected_outcome"),
    [
        ("import sys\nsys.exit(2)\n", (False, 2)),
        ("marker = 1\n", (False, 0)),
        ("import sys\nsys.exit('stop')\n", (False, 0)),
        ("raise ValueError('probe broke')\n", (True, 0)),
    ],
)
def test_should_report_the_crash_flag_and_exit_code_of_a_hosted_hook(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    probe_source: str,
    expected_outcome: tuple[bool, int],
) -> None:
    dispatcher_module = sys.modules[aggregate_post_hosted_hook_results.__module__]
    probe_path = tmp_path / "probe.py"
    probe_path.write_text(probe_source, encoding="utf-8")

    hosted_result = dispatcher_module.run_hosted_hook(
        str(probe_path), [], "", is_blocking=True
    )

    assert (hosted_result.did_crash, hosted_result.exit_code) == expected_outcome
    did_crash = expected_outcome[0]
    assert ("probe broke" in capsys.readouterr().err) is did_crash


def test_should_restore_stdin_stdout_and_argv_after_a_hosted_hook_crashes(
    tmp_path: Path,
) -> None:
    dispatcher_module = sys.modules[aggregate_post_hosted_hook_results.__module__]
    probe_path = tmp_path / "crash_probe.py"
    probe_path.write_text(
        "import sys\nprint(sys.argv[1] + sys.stdin.read())\nraise ValueError('probe broke')\n",
        encoding="utf-8",
    )
    stdin_before, stdout_before, argv_before = sys.stdin, sys.stdout, sys.argv

    hosted_result = dispatcher_module.run_hosted_hook(
        str(probe_path), ["tail"], "payload", is_blocking=True
    )

    assert sys.stdin is stdin_before
    assert sys.stdout is stdout_before
    assert sys.argv is argv_before
    assert hosted_result == PostHostedHookResult(
        captured_stdout="tailpayload\n", did_crash=True, is_blocking=True, exit_code=0
    )


def test_should_join_context_notes_from_two_hosted_hooks_into_one_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dispatcher_module = sys.modules[aggregate_post_hosted_hook_results.__module__]
    all_note_entries = []
    for each_note in ("file was reformatted", "lint found a problem"):
        note_output = json.dumps(
            {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": each_note}}
        )
        note_probe = tmp_path / f"{each_note.split()[0]}_probe.py"
        note_probe.write_text(f"print({note_output!r})\n", encoding="utf-8")
        all_note_entries.append(PostHostedHookEntry(script_relative_path=str(note_probe)))
    monkeypatch.setattr(
        dispatcher_module, "ALL_POST_HOSTED_HOOK_ENTRIES", tuple(all_note_entries)
    )

    assert dispatcher_module.dispatch("{}", str(_PLUGIN_ROOT)) == 0

    hook_output = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert hook_output["hookEventName"] == "PostToolUse"
    assert "file was reformatted" in hook_output["additionalContext"]
    assert "lint found a problem" in hook_output["additionalContext"]
