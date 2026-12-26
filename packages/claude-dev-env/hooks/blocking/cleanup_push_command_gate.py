#!/usr/bin/env python3
"""PreToolUse gate: enforce the global cleanup push gate on shell push calls."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if _hooks_root_directory not in sys.path:
    sys.path.insert(0, _hooks_root_directory)

from hooks_constants.bash_pre_tool_use_dispatcher_constants import (
    ALL_SHELL_TOOL_NAMES,
    DENY_DECISION,
    HOOK_EVENT_NAME,
)
from hooks_constants.cleanup_push_command_gate_constants import (
    ALL_CD_PROGRAM_NAMES,
    ALL_PYTHON_RUNNER_NAMES,
    PYTHON_SCRIPT_SUFFIX,
    ALL_DELETE_LONG_OPTIONS,
    ALL_DOUBLE_CONTROL_OPERATORS,
    ALL_DRY_RUN_LONG_OPTIONS,
    ALL_GATE_SCRIPT_RELATIVE_PATH,
    ALL_GH_OPTIONS_WITH_VALUE,
    ALL_GIT_GLOBAL_OPTIONS_WITH_VALUE,
    ALL_GIT_PUSH_OPTIONS_WITH_VALUE,
    ALL_MULTI_REF_LONG_OPTIONS,
    ALL_SINGLE_CONTROL_OPERATORS,
    DOUBLE_OPERATOR_STEP,
    ENCODED_COMMAND_FAST_PATH_PATTERN,
    END_OF_OPTIONS_MARKER,
    ESCAPE_PAIR_STEP,
    FAILED_GATE_DENY_REASON,
    FAST_PATH_SUBSTRING,
    FULL_REF_PREFIX,
    GATE_HOOK_NAME,
    GH_PROGRAM_NAME,
    GH_RUN_SUBCOMMAND,
    GH_WORKFLOW_SUBCOMMAND,
    GIT_DASH_C_PREFIX_LEN,
    GIT_PROGRAM_NAME,
    GIT_PUSH_SUBCOMMAND,
    LOCAL_BRANCH_REF_PREFIX,
    MINIMUM_GH_WORKFLOW_POSITIONALS,
    MISSING_GATE_DENY_REASON,
    MSYS_DRIVE_PATH_PATTERN,
    OPTION_WITH_VALUE_STEP,
    PUSH_AS_APP_WORKFLOW_SUFFIX,
    SUBPROCESS_TIMEOUT_SECONDS,
)
from hooks_constants.hook_block_logger import log_hook_block
from hooks_constants.owned_pr_review_loop_constants import ALL_SHELL_COMMAND_INPUT_KEYS
from hooks_constants.pre_tool_use_stdin import read_hook_input_dictionary_from_stdin
from hooks_constants.pytest_invocation import unquoted_token
from hooks_constants.shell_command_pipeline import (
    join_line_continuations,
    operator_aware_tokens,
    scannable_command_lines,
    segments_with_following_operator,
)
from hooks_constants.shell_command_wrappers import all_wrapped_command_texts, segment_program_and_arguments
from hooks_constants.subprocess_window import hidden_window_creation_flags

_ENCODED_CMD_REGEX = re.compile(ENCODED_COMMAND_FAST_PATH_PATTERN, re.IGNORECASE)
_MSYS_DRIVE_REGEX = re.compile(MSYS_DRIVE_PATH_PATTERN)


@dataclass(frozen=True)
class PushCheckRequest:
    """One shell push invocation that requires a cleanup-gate check."""

    repo_dir: Path
    remote_name: str = ""
    commit_ref: str = "HEAD"
    local_ref: str = ""
    remote_ref: str = ""
    git_dir: str = ""
    work_tree: str = ""
    all_branches: bool = False


@dataclass(frozen=True)
class _GitContext:
    repo_dir: Path
    git_dir: str = ""
    work_tree: str = ""


def _resolve_directory(base_dir: Path, raw_target: str) -> Path:
    cleaned = unquoted_token(raw_target)
    if os.name == "nt":
        match = _MSYS_DRIVE_REGEX.match(cleaned)
        if match:
            raw_drive, raw_remainder = match.groups()
            return Path(f"{raw_drive.upper()}:/{raw_remainder or ''}")
    candidate = Path(cleaned).expanduser()
    return candidate if candidate.is_absolute() else base_dir / candidate


def _option_flag_value(token: str, next_val: str, flag_name: str, index: int) -> tuple[int, str] | None:
    if token == flag_name and next_val:
        return index + OPTION_WITH_VALUE_STEP, next_val
    prefix = f"{flag_name}="
    if token.startswith(prefix):
        return index + 1, unquoted_token(token[len(prefix) :])
    return None


def _step_git_global_option(all_arguments: list[str], index: int, context: _GitContext) -> tuple[int, _GitContext]:
    token = unquoted_token(all_arguments[index])
    next_val = unquoted_token(all_arguments[index + 1]) if index + 1 < len(all_arguments) else ""
    if token == "-C":
        return index + OPTION_WITH_VALUE_STEP, _GitContext(_resolve_directory(context.repo_dir, next_val) if next_val else context.repo_dir, context.git_dir, context.work_tree)
    if token.startswith("-C") and len(token) > GIT_DASH_C_PREFIX_LEN:
        return index + 1, _GitContext(_resolve_directory(context.repo_dir, unquoted_token(token[GIT_DASH_C_PREFIX_LEN:])), context.git_dir, context.work_tree)
    git_dir_hit = _option_flag_value(token, next_val, "--git-dir", index)
    if git_dir_hit is not None:
        return git_dir_hit[0], _GitContext(context.repo_dir, str(_resolve_directory(context.repo_dir, git_dir_hit[1])), context.work_tree)
    work_tree_hit = _option_flag_value(token, next_val, "--work-tree", index)
    if work_tree_hit is not None:
        work_path = _resolve_directory(context.repo_dir, work_tree_hit[1])
        return work_tree_hit[0], _GitContext(work_path, context.git_dir, str(work_path))
    step = OPTION_WITH_VALUE_STEP if token in ALL_GIT_GLOBAL_OPTIONS_WITH_VALUE else 1
    return index + step, context


def _split_git_subcommand(all_arguments: list[str], base_dir: Path) -> tuple[str, list[str], _GitContext]:
    context, index = _GitContext(base_dir), 0
    while index < len(all_arguments):
        token = unquoted_token(all_arguments[index])
        if token == END_OF_OPTIONS_MARKER:
            break
        if not token.startswith("-"):
            return token, all_arguments[index + 1 :], context
        index, context = _step_git_global_option(all_arguments, index, context)
    return "", [], context


def _short_flags_before_option_value(token: str) -> str:
    if not token.startswith("-") or token.startswith("--"):
        return ""
    flags = token[1:]
    stop_index = flags.find("o")
    return flags if stop_index == -1 else flags[:stop_index]


def _step_push_flag(
    all_push_arguments: list[str], index: int, should_skip: bool, is_all_refs: bool, explicit_repo: str
) -> tuple[int, bool, bool, str]:
    token = unquoted_token(all_push_arguments[index])
    short_flags = _short_flags_before_option_value(token)
    next_skip = should_skip or token in ALL_DRY_RUN_LONG_OPTIONS or token in ALL_DELETE_LONG_OPTIONS or "n" in short_flags or "d" in short_flags
    next_all = is_all_refs or token in ALL_MULTI_REF_LONG_OPTIONS
    next_repo = explicit_repo
    if token == "--repo" and index + 1 < len(all_push_arguments):
        next_repo = unquoted_token(all_push_arguments[index + 1])
    elif token.startswith("--repo="):
        next_repo = unquoted_token(token.split("=", 1)[1])
    step = OPTION_WITH_VALUE_STEP if token in ALL_GIT_PUSH_OPTIONS_WITH_VALUE else 1
    return index + step, next_skip, next_all, next_repo


def _collect_push_positionals(all_push_arguments: list[str]) -> tuple[bool, bool, str, list[str]]:
    should_skip, is_all_refs, explicit_repo, after_options, index = False, False, "", False, 0
    all_positionals: list[str] = []
    while index < len(all_push_arguments):
        token = unquoted_token(all_push_arguments[index])
        if not after_options and token == END_OF_OPTIONS_MARKER:
            after_options, index = True, index + 1
        elif after_options or not token.startswith("-"):
            all_positionals.append(token)
            index += 1
        else:
            index, should_skip, is_all_refs, explicit_repo = _step_push_flag(
                all_push_arguments, index, should_skip, is_all_refs, explicit_repo
            )
    return should_skip, is_all_refs, explicit_repo, all_positionals


def _request_from_refspec(each_refspec: str, context: _GitContext, remote_name: str) -> PushCheckRequest | None:
    stripped = unquoted_token(unquoted_token(each_refspec).lstrip("+"))
    if stripped.startswith(":"):
        return None
    if ":" in stripped:
        raw_source, raw_dest = stripped.split(":", 1)
        source_ref, dest_ref = unquoted_token(raw_source), unquoted_token(raw_dest)
        if not source_ref:
            return None
        remote_ref = dest_ref if dest_ref.startswith(FULL_REF_PREFIX) else LOCAL_BRANCH_REF_PREFIX + dest_ref
        return PushCheckRequest(context.repo_dir, remote_name, source_ref, source_ref, remote_ref, context.git_dir, context.work_tree)
    full_ref = stripped if stripped.startswith(FULL_REF_PREFIX) else LOCAL_BRANCH_REF_PREFIX + stripped
    return PushCheckRequest(context.repo_dir, remote_name, stripped, full_ref, full_ref, context.git_dir, context.work_tree)


def _parse_git_push_request(all_push_arguments: list[str], context: _GitContext) -> list[PushCheckRequest]:
    should_skip, is_all_refs, explicit_repo, all_positionals = _collect_push_positionals(all_push_arguments)
    if should_skip:
        return []
    remote_name = explicit_repo or (all_positionals[0] if all_positionals else "")
    if is_all_refs:
        return [PushCheckRequest(context.repo_dir, remote_name, git_dir=context.git_dir, work_tree=context.work_tree, all_branches=True)]
    all_refspecs = all_positionals if explicit_repo else all_positionals[1:]
    if not all_refspecs:
        return [PushCheckRequest(context.repo_dir, remote_name, git_dir=context.git_dir, work_tree=context.work_tree)]
    all_requests = [_request_from_refspec(each_spec, context, remote_name) for each_spec in all_refspecs]
    return [each_request for each_request in all_requests if each_request is not None]


def _step_gh_argument(all_arguments: list[str], index: int, ref_value: str, all_positionals: list[str]) -> tuple[int, str]:
    token = unquoted_token(all_arguments[index])
    if token in ALL_GH_OPTIONS_WITH_VALUE:
        next_ref = unquoted_token(all_arguments[index + 1]) if token in ("-r", "--ref") and index + 1 < len(all_arguments) else ref_value
        return index + OPTION_WITH_VALUE_STEP, next_ref
    if token.startswith("--ref="):
        return index + 1, unquoted_token(token.split("=", 1)[1])
    if not token.startswith("-"):
        all_positionals.append(token)
    return index + 1, ref_value


def _parse_gh_workflow_push_request(all_arguments: list[str], repo_dir: Path) -> PushCheckRequest | None:
    ref_value, index = "", 0
    all_positionals: list[str] = []
    while index < len(all_arguments):
        index, ref_value = _step_gh_argument(all_arguments, index, ref_value, all_positionals)
    if len(all_positionals) < MINIMUM_GH_WORKFLOW_POSITIONALS:
        return None
    if all_positionals[0] != GH_WORKFLOW_SUBCOMMAND or all_positionals[1] != GH_RUN_SUBCOMMAND:
        return None
    if not all_positionals[2].lower().endswith(PUSH_AS_APP_WORKFLOW_SUFFIX):
        return None
    local_ref = ref_value if not ref_value or ref_value.startswith(FULL_REF_PREFIX) else LOCAL_BRANCH_REF_PREFIX + ref_value
    return PushCheckRequest(repo_dir=repo_dir, commit_ref=ref_value or "HEAD", local_ref=local_ref)


def _next_single_char(text: str, index: int) -> str:
    return text[index + 1] if index + 1 < len(text) else ""


def _is_word_apostrophe(text: str, index: int, has_current_word: bool, word_starts_with_dash: bool) -> bool:
    if text[index] != "'" or not has_current_word or word_starts_with_dash or index == 0:
        return False
    return text[index - 1].isalpha() and _next_single_char(text, index).isalpha()


def _has_odd_trailing_backslashes(text: str, end_index: int) -> bool:
    count = 0
    cursor = end_index - 1
    while cursor >= 0 and text[cursor] == "\\":
        count += 1
        cursor -= 1
    return bool(count % ESCAPE_PAIR_STEP)


def _read_quoted_span(text: str, start_index: int, preserve_backslashes: bool) -> tuple[str, int]:
    quote_char = text[start_index]
    is_ansi_c = (
        quote_char == "'"
        and start_index > 0
        and text[start_index - 1] == "$"
        and not _has_odd_trailing_backslashes(text, start_index - 1)
    )
    all_chars: list[str] = []
    index = start_index + 1
    while index < len(text):
        char = text[index]
        next_char = _next_single_char(text, index)
        is_double_escape = (not preserve_backslashes or quote_char == "'") and char == "\\" and next_char == "\\"
        is_ps_backtick_pair = preserve_backslashes and quote_char == '"' and char == "`" and next_char == "`"
        if is_double_escape and (quote_char == '"' or is_ansi_c):
            all_chars.append(char)
            index += ESCAPE_PAIR_STEP
        elif is_ps_backtick_pair:
            all_chars.append(char)
            index += ESCAPE_PAIR_STEP
        elif _is_escaped_quote_in_span(text, index, quote_char, is_ansi_c, preserve_backslashes):
            all_chars.append(next_char)
            index += ESCAPE_PAIR_STEP
        elif char == quote_char:
            return "".join(all_chars), index + 1
        else:
            all_chars.append(char)
            index += 1
    return quote_char, start_index + 1


def _is_escaped_quote_in_span(text: str, index: int, quote_char: str, is_ansi_c: bool, preserve_backslashes: bool) -> bool:
    char = text[index]
    next_char = _next_single_char(text, index)
    if char == "\\" and next_char == quote_char and (is_ansi_c or (not preserve_backslashes and quote_char == '"')):
        return True
    if preserve_backslashes and quote_char == '"' and char == "`" and next_char == '"':
        return not _has_odd_trailing_backslashes(text, index)
    return False


def _flush_token(all_tokens: list[str], all_word_chars: list[str]) -> None:
    if all_word_chars:
        all_tokens.append("".join(all_word_chars))
        all_word_chars.clear()


def _read_operator_length(text: str, index: int) -> int:
    if text[index : index + DOUBLE_OPERATOR_STEP] in ALL_DOUBLE_CONTROL_OPERATORS:
        return DOUBLE_OPERATOR_STEP
    return 1 if text[index] in ALL_SINGLE_CONTROL_OPERATORS else 0


def _step_shell_char(
    line_text: str, index: int, preserve_backslashes: bool,
    all_tokens: list[str], all_word_chars: list[str], allow_apostrophe: bool,
) -> int:
    char = line_text[index]
    operator_len = _read_operator_length(line_text, index)
    if char.isspace():
        _flush_token(all_tokens, all_word_chars)
        return index + 1
    if operator_len:
        _flush_token(all_tokens, all_word_chars)
        all_tokens.append(line_text[index : index + operator_len])
        return index + operator_len
    next_char = _next_single_char(line_text, index)
    if char == "\\" and next_char == "\\":
        all_word_chars.append(char)
        return index + ESCAPE_PAIR_STEP
    if char == "\\" and next_char in ("'", '"'):
        all_word_chars.append(next_char)
        return index + ESCAPE_PAIR_STEP
    is_dash_word = bool(all_word_chars and all_word_chars[0] == "-")
    is_apostrophe = allow_apostrophe and _is_word_apostrophe(line_text, index, bool(all_word_chars), is_dash_word)
    if char in ('"', "'") and not is_apostrophe:
        piece, next_index = _read_quoted_span(line_text, index, preserve_backslashes)
        all_word_chars.append(piece)
        return next_index
    all_word_chars.append(char)
    return index + 1


def _tokenize_shell_line(line_text: str, preserve_backslashes: bool, allow_apostrophe: bool = False) -> list[str]:
    all_tokens: list[str] = []
    all_word_chars: list[str] = []
    index = 0
    while index < len(line_text):
        index = _step_shell_char(line_text, index, preserve_backslashes, all_tokens, all_word_chars, allow_apostrophe)
    _flush_token(all_tokens, all_word_chars)
    return all_tokens


def _build_segments(command_text: str, tokenize_line: Callable[[str], list[str]]) -> list[tuple[list[str], str]]:
    all_segments: list[tuple[list[str], str]] = []
    for each_line in scannable_command_lines(join_line_continuations(command_text)):
        if not each_line.strip():
            continue
        all_tokens = tokenize_line(each_line)
        if all_tokens:
            all_segments.extend(segments_with_following_operator(all_tokens))
    return all_segments


def _unwrap_python_passthrough(all_arguments: list[str]) -> list[str] | None:
    try:
        marker_index = next(idx for idx, tok in enumerate(all_arguments) if unquoted_token(tok) == END_OF_OPTIONS_MARKER)
    except StopIteration:
        return None
    before_marker = all_arguments[:marker_index]
    after_marker = all_arguments[marker_index + 1 :]
    if not after_marker or not any(unquoted_token(tok).lower().endswith(PYTHON_SCRIPT_SUFFIX) for tok in before_marker):
        return None
    return after_marker


def _requests_from_segment(all_segment_tokens: list[str], current_cwd: Path) -> tuple[Path, list[PushCheckRequest]]:
    program_name, all_arguments = segment_program_and_arguments(all_segment_tokens)
    lowered = program_name.lower()
    if lowered in ALL_CD_PROGRAM_NAMES:
        target = next((each_arg for each_arg in all_arguments if not unquoted_token(each_arg).startswith("-")), "")
        return (_resolve_directory(current_cwd, target) if target else current_cwd), []
    if lowered == GIT_PROGRAM_NAME:
        subcommand, all_sub_args, context = _split_git_subcommand(all_arguments, current_cwd)
        return current_cwd, (_parse_git_push_request(all_sub_args, context) if subcommand == GIT_PUSH_SUBCOMMAND else [])
    if lowered == GH_PROGRAM_NAME:
        workflow_request = _parse_gh_workflow_push_request(all_arguments, current_cwd)
        return current_cwd, ([] if workflow_request is None else [workflow_request])
    if lowered in ALL_PYTHON_RUNNER_NAMES:
        inner_tokens = _unwrap_python_passthrough(all_arguments)
        if inner_tokens is not None:
            _, all_inner_requests = _requests_from_segment(inner_tokens, current_cwd)
            return current_cwd, all_inner_requests
    return current_cwd, []


def _advance_subshell_cwd(
    all_segment_tokens: list[str], following_operator: str, current_cwd: Path, all_cwd_stack: list[Path]
) -> tuple[list[str], int]:
    all_cleaned = list(all_segment_tokens)
    while all_cleaned and all_cleaned[0] and set(all_cleaned[0]) <= {"("}:
        all_cwd_stack.extend([current_cwd] * len(all_cleaned.pop(0)))
    close_count = 0
    while all_cleaned and all_cleaned[-1] and set(all_cleaned[-1]) <= {")"}:
        close_count += len(all_cleaned.pop())
    if following_operator and set(following_operator) <= {"("}:
        all_cwd_stack.extend([current_cwd] * len(following_operator))
    return all_cleaned, close_count


def _pop_subshell_cwds(current_cwd: Path, all_cwd_stack: list[Path], close_count: int) -> Path:
    if close_count <= 0 or not all_cwd_stack:
        return current_cwd
    target_index = max(0, len(all_cwd_stack) - close_count)
    restored = all_cwd_stack[target_index]
    del all_cwd_stack[target_index:]
    return restored


def _requests_from_segments(all_segments: list[tuple[list[str], str]], initial_cwd: Path) -> list[PushCheckRequest]:
    all_requests: list[PushCheckRequest] = []
    current_cwd = initial_cwd
    all_cwd_stack: list[Path] = []
    for each_segment, each_operator in all_segments:
        all_inner, close_count = _advance_subshell_cwd(each_segment, each_operator, current_cwd, all_cwd_stack)
        current_cwd, all_segment_requests = _requests_from_segment(all_inner, current_cwd)
        all_requests.extend(all_segment_requests)
        current_cwd = _pop_subshell_cwds(current_cwd, all_cwd_stack, close_count)
    return all_requests


def _requests_for_text(command_text: str, initial_cwd: Path) -> list[PushCheckRequest]:
    preserve_backslashes = os.name == "nt"

    def _primary_tok(line: str) -> list[str]:
        return _tokenize_shell_line(line, preserve_backslashes, False)

    def _apostrophe_tok(line: str) -> list[str]:
        return _tokenize_shell_line(line, preserve_backslashes, True)

    all_primary = _requests_from_segments(_build_segments(command_text, _primary_tok), initial_cwd)
    if all_primary or FAST_PATH_SUBSTRING not in command_text.lower():
        return all_primary
    all_apostrophe = _requests_from_segments(_build_segments(command_text, _apostrophe_tok), initial_cwd)
    if all_apostrophe:
        return all_apostrophe
    for each_posix_mode in (True, False):

        def _fallback_tok(line: str, posix_mode: bool = each_posix_mode) -> list[str]:
            return operator_aware_tokens(line, is_posix=posix_mode) or []

        all_fallback = _requests_from_segments(_build_segments(command_text, _fallback_tok), initial_cwd)
        if all_fallback:
            return all_fallback
    return []


def find_push_check_requests(command: str, initial_cwd: Path) -> list[PushCheckRequest]:
    """Extract all cleanup-gated push requests from a shell command string."""
    if FAST_PATH_SUBSTRING not in command.lower() and _ENCODED_CMD_REGEX.search(command) is None:
        return []
    all_requests: list[PushCheckRequest] = []
    for each_text in all_wrapped_command_texts(command):
        all_requests.extend(_requests_for_text(each_text, initial_cwd))
    return all_requests


def _gate_script_path() -> Path:
    return Path(_hooks_root_directory).joinpath(*ALL_GATE_SCRIPT_RELATIVE_PATH)


def _build_check_command(script_path: Path, request: PushCheckRequest) -> list[str]:
    all_command = [sys.executable, str(script_path), "check", "--repo", str(request.repo_dir), "--commit", request.commit_ref]
    for each_flag, each_value in (
        ("--remote", request.remote_name),
        ("--local-ref", request.local_ref),
        ("--remote-ref", request.remote_ref),
        ("--git-dir", request.git_dir),
        ("--work-tree", request.work_tree),
    ):
        if each_value:
            all_command.extend([each_flag, each_value])
    if request.all_branches:
        all_command.append("--all-branches")
    return all_command


def check_push_request(request: PushCheckRequest, gate_script: Path | None = None) -> str | None:
    """Return a deny reason when the cleanup gate blocks the push, or None."""
    script_path = _gate_script_path() if gate_script is None else gate_script
    if not script_path.is_file():
        return MISSING_GATE_DENY_REASON.format(path=script_path)
    try:
        completed = subprocess.run(
            _build_check_command(script_path, request), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=SUBPROCESS_TIMEOUT_SECONDS, check=False,
            creationflags=hidden_window_creation_flags(),
        )
    except (OSError, subprocess.TimeoutExpired) as run_error:
        return FAILED_GATE_DENY_REASON.format(error=run_error)
    if completed.returncode == 0:
        return None
    return (completed.stderr or completed.stdout).strip() or FAILED_GATE_DENY_REASON.format(error=f"exit {completed.returncode}")


def _initial_cwd_from_payload(all_hook_payload: dict[str, object]) -> Path:
    raw_cwd = all_hook_payload.get("cwd")
    cwd_path = Path(raw_cwd) if isinstance(raw_cwd, str) and raw_cwd.strip() else None
    base_cwd = cwd_path if cwd_path is not None and cwd_path.is_dir() else Path.cwd()
    all_tool_input = all_hook_payload.get("tool_input")
    raw_workdir = all_tool_input.get("workdir") if isinstance(all_tool_input, dict) else None
    if isinstance(raw_workdir, str) and raw_workdir.strip():
        candidate = _resolve_directory(base_cwd, raw_workdir.strip())
        if candidate.is_dir():
            return candidate
    return base_cwd


def _command_from_tool_input(all_tool_input: object) -> str:
    if not isinstance(all_tool_input, dict):
        return ""
    for each_key in ALL_SHELL_COMMAND_INPUT_KEYS:
        if isinstance(value := all_tool_input.get(each_key), str) and value:
            return value
    return ""


def _emit_deny(reason: str) -> None:
    payload = {"hookSpecificOutput": {"hookEventName": HOOK_EVENT_NAME, "permissionDecision": DENY_DECISION, "permissionDecisionReason": reason}}
    sys.stdout.write(json.dumps(payload))
    sys.stdout.flush()


def main(gate_script: Path | None = None) -> None:
    """Block uncleaned git push or push-as-app.yml workflow invocations."""
    all_hook_payload = read_hook_input_dictionary_from_stdin()
    if all_hook_payload is None or all_hook_payload.get("tool_name") not in ALL_SHELL_TOOL_NAMES:
        return
    command = _command_from_tool_input(all_hook_payload.get("tool_input"))
    if not command:
        return
    for each_request in find_push_check_requests(command, _initial_cwd_from_payload(all_hook_payload)):
        deny_reason = check_push_request(each_request, gate_script=gate_script)
        if deny_reason is not None:
            log_hook_block(GATE_HOOK_NAME, HOOK_EVENT_NAME, deny_reason, str(all_hook_payload.get("tool_name")), command)
            _emit_deny(deny_reason)
            return


if __name__ == "__main__":
    main()
