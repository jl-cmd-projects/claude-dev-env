"""Bridge Antigravity lifecycle hooks to Claude Code and Codex command hooks."""

from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from io import DEFAULT_BUFFER_SIZE
from pathlib import Path
from queue import SimpleQueue

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
_hooks_directory = str(_SCRIPTS_DIR.parent / "hooks")
if _hooks_directory not in sys.path:
    sys.path.append(_hooks_directory)

from dev_env_scripts_constants.antigravity_hook_bridge_constants import (
    ALL_ANTIGRAVITY_SKIPPED_PRE_TOOL_USE_HOOKS,
    ALL_ANTIGRAVITY_TO_CLAUDE_TOOLS,
    ALL_EVENTS_A_REFUSAL_ENDS,
    ALL_MCP_EAGER_GITHUB_PATTERNS,
    ALL_WINDOWS_TREE_KILL_WORDS,
    ANTIGRAVITY_GENERIC_TYPE,
    ANTIGRAVITY_HOOK_BRIDGE_ENV,
    ANTIGRAVITY_HOOK_BRIDGE_ENV_VALUE,
    ANTIGRAVITY_SYSTEM_CLOSE_TAG,
    CLAUDE_CODE_REMOTE_ENV,
    CLAUDE_CONFIG_DIR_ENV,
    CLAUDE_DIRECTORY_NAME,
    CLAUDE_PROJECT_DIR_ENV,
    CONTEXT_SEPARATOR,
    DECISION_ALLOW,
    DECISION_ASK,
    DECISION_DENY,
    DEFAULT_TIMEOUT_SECONDS,
    EXIT_CODE_BLOCK,
    MAX_SEEN_SUBAGENT_STOPS,
    MAX_TIMEOUT_SECONDS,
    MCP_CLAUDE_TOOL_NAME_PREFIX,
    MCP_CLAUDE_TOOL_NAME_TEMPLATE,
    MCP_GITHUB_SERVER_NAME,
    MCP_LAZY_TOOL_NAME,
    MCP_REVIEW_WRITE_METHOD_KEY,
    MULTI_EDIT_CLAUDE_TOOL_NAME,
    REVIEW_THREAD_RESOLVE_PATTERN,
    SCOPE_ALL,
    SCOPE_GLOBAL,
    SCOPE_WORKSPACE,
    SETTINGS_FILE_NAME,
    STATE_DIRECTORY_NAME,
    SUBAGENT_CREATED_MARKER,
    SUBAGENT_CREATED_PATTERN,
    SUBAGENT_MESSAGE_HEADER_PATTERN,
    SUBAGENT_STOP_EVENT,
    SUBAGENT_SYSTEM_SOURCE,
    SWARM_ADD_ACTION,
    SWARM_ADD_CLAUDE_TOOL_NAME,
    SWARM_TOOL_NAME,
    TRANSCRIPT_COMMAND_EXIT_PATTERN,
    TRANSCRIPT_COMPACT_NAME,
    TRANSCRIPT_COPY_PREFIX,
    TRANSCRIPT_DONE_STATUS,
    TRANSCRIPT_FULL_NAME,
    TRANSCRIPT_MODEL_SOURCE,
    TRANSCRIPT_PLANNER_TYPE,
    TRANSCRIPT_SYSTEM_SOURCE,
    TRANSCRIPT_TASK_FINISHED_PATTERN,
    TRANSCRIPT_USER_SOURCE,
    TRANSCRIPT_USER_TYPE,
    WINDOWS_PROCESS_ID_FLAG,
    WINDOWS_TREE_KILL_SECONDS,
)
from hooks_constants.background_silence_prompt_constants import (
    ALL_ANTIGRAVITY_NON_PROMPTS,
    ALL_ANTIGRAVITY_WAKE_PREFIXES,
    ANTIGRAVITY_SYSTEM_TAG,
    ANTIGRAVITY_SYSTEM_TYPE,
    ANTIGRAVITY_USER_SOURCE,
    ANTIGRAVITY_USER_TYPE,
)

_STATE_ROOT = Path(tempfile.gettempdir()) / STATE_DIRECTORY_NAME


def _string_field(all_fields: dict[str, object], key: str) -> str:
    raw_field = all_fields.get(key)
    return "" if raw_field is None else str(raw_field)


def _existing_directory(candidate: str | None) -> str | None:
    if not candidate or "\x00" in candidate:
        return None
    try:
        return candidate if Path(candidate).is_dir() else None
    except OSError:
        return None


def _read_existing_text(file_path: str, default_cwd: str | None = None) -> str:
    if not file_path or "\x00" in file_path:
        return ""
    try:
        target_path = Path(file_path).expanduser()
        if not target_path.is_absolute() and default_cwd:
            target_path = Path(default_cwd) / target_path
        return target_path.read_text(encoding="utf-8") if target_path.is_file() else ""
    except (OSError, UnicodeDecodeError, ValueError):
        return ""


def _edit_pairs(
    raw_chunks: object, target_key: str, replacement_key: str
) -> list[dict[str, str]]:
    if not isinstance(raw_chunks, list):
        return []
    edits: list[dict[str, str]] = []
    for each_chunk in raw_chunks:
        if isinstance(each_chunk, dict):
            edits.append(
                {
                    "old_string": _string_field(each_chunk, target_key),
                    "new_string": _string_field(each_chunk, replacement_key),
                }
            )
    return edits


def _translate_write_file(
    all_tool_arguments: dict[str, object],
    default_cwd: str | None = None,
) -> dict[str, object]:
    file_path = _string_field(all_tool_arguments, "Path")
    content = _string_field(all_tool_arguments, "Content")
    if all_tool_arguments.get("Append") is True:
        content = _read_existing_text(file_path, default_cwd=default_cwd) + content
    return {
        "file_path": file_path,
        "content": content,
    }


def _translate_multi_replace(
    all_tool_arguments: dict[str, object],
) -> dict[str, object]:
    return {
        "file_path": _string_field(all_tool_arguments, "TargetFile"),
        "edits": _edit_pairs(
            all_tool_arguments.get("ReplacementChunks"),
            "TargetContent",
            "ReplacementContent",
        ),
    }


def _translate_edit_file(
    all_tool_arguments: dict[str, object],
) -> dict[str, object]:
    file_path = _string_field(all_tool_arguments, "Path")
    all_edits = _edit_pairs(all_tool_arguments.get("Edits"), "Target", "Replacement")
    if all_edits:
        return {
            "file_path": file_path,
            "edits": all_edits,
        }
    return {
        "file_path": file_path,
        "old_string": _string_field(all_tool_arguments, "Target"),
        "new_string": _string_field(all_tool_arguments, "Replacement"),
    }


def _translate_read_file(
    all_tool_arguments: dict[str, object],
) -> dict[str, object]:
    translated: dict[str, object] = {
        "file_path": _string_field(all_tool_arguments, "Path"),
    }
    start_line = all_tool_arguments.get("StartLine")
    end_line = all_tool_arguments.get("EndLine")
    first_line = (
        start_line
        if isinstance(start_line, int) and not isinstance(start_line, bool)
        else 1
    )
    if isinstance(start_line, int) and not isinstance(start_line, bool):
        translated["offset"] = start_line
    if (
        isinstance(end_line, int)
        and not isinstance(end_line, bool)
        and end_line >= first_line
    ):
        translated["limit"] = end_line - first_line + 1
    return translated


def _translate_run_workflow(
    all_tool_arguments: dict[str, object],
) -> dict[str, object]:
    translated: dict[str, object] = {}
    raw_script = all_tool_arguments.get("Script")
    if isinstance(raw_script, str) and raw_script:
        translated["script"] = raw_script
    raw_script_path = all_tool_arguments.get("ScriptPath")
    if isinstance(raw_script_path, str) and raw_script_path:
        translated["scriptPath"] = raw_script_path
    raw_cwd = all_tool_arguments.get("Cwd")
    if isinstance(raw_cwd, str) and raw_cwd:
        translated["cwd"] = raw_cwd
    return translated


def _translate_invoke_subagent(
    all_tool_arguments: dict[str, object],
) -> dict[str, object]:
    subagents = all_tool_arguments.get("Subagents")
    if not isinstance(subagents, list) or not subagents:
        translated: dict[str, object] = {
            "prompt": _string_field(all_tool_arguments, "Prompt"),
            "description": _string_field(all_tool_arguments, "Role"),
        }
        raw_type_name = all_tool_arguments.get("TypeName")
        if isinstance(raw_type_name, str) and raw_type_name:
            translated["subagent_type"] = raw_type_name
        raw_model = all_tool_arguments.get("Model")
        if isinstance(raw_model, str) and raw_model:
            translated["model"] = raw_model
        return translated
    prompts: list[str] = []
    for each_spec in subagents:
        if isinstance(each_spec, dict) and each_spec.get("Prompt"):
            prompts.append(str(each_spec["Prompt"]))
    return {
        "prompt": CONTEXT_SEPARATOR.join(prompts),
        "subagents": subagents,
    }


def _is_swarm_add(raw_name: str, all_tool_arguments: dict[str, object]) -> bool:
    raw_action = all_tool_arguments.get("action")
    return (
        raw_name == SWARM_TOOL_NAME
        and isinstance(raw_action, str)
        and raw_action.strip().lower() == SWARM_ADD_ACTION
    )


def _translate_swarm_add(
    all_tool_arguments: dict[str, object],
) -> dict[str, object]:
    translated: dict[str, object] = {
        "prompt": _string_field(all_tool_arguments, "brief"),
        "description": _string_field(all_tool_arguments, "name"),
    }
    raw_model = all_tool_arguments.get("model")
    if isinstance(raw_model, str) and raw_model:
        translated["model"] = raw_model
    return translated


def _mcp_arguments(raw_arguments: object) -> dict[str, object]:
    if isinstance(raw_arguments, str):
        try:
            raw_arguments = json.loads(raw_arguments)
        except json.JSONDecodeError:
            return {}
    return raw_arguments if isinstance(raw_arguments, dict) else {}


def _translate_mcp_call(
    raw_name: str, all_tool_arguments: dict[str, object]
) -> tuple[str, dict[str, object]] | None:
    """Return the Claude name and input of an MCP call, or None for any other call.

    Antigravity sends an MCP call in one of two shapes. The user picks the name
    of a GitHub server, so every one becomes the ``github`` that hooks match::

        call_mcp_tool {ServerName: github-mcp-server, ToolName: create_pull_request}
            -> mcp__github__create_pull_request, with the nested Arguments
        mcp_github_create_pull_request
            -> mcp__github__create_pull_request
        mcp_github_ui_create_pull_request
            -> mcp__github__create_pull_request, since gated tool names are read first
        mcp_drawer_open
            -> None, since the server and tool names cannot be told apart
    """
    if raw_name == MCP_LAZY_TOOL_NAME:
        server = _string_field(all_tool_arguments, "ServerName")
        tool = _string_field(all_tool_arguments, "ToolName")
        if not server or not tool:
            return None
        if MCP_GITHUB_SERVER_NAME in server.lower():
            server = MCP_GITHUB_SERVER_NAME
        tool_input = _mcp_arguments(all_tool_arguments.get("Arguments"))
    else:
        all_eager_matches = (
            each_pattern.fullmatch(raw_name)
            for each_pattern in ALL_MCP_EAGER_GITHUB_PATTERNS
        )
        eager_match = next(filter(None, all_eager_matches), None)
        if eager_match is None:
            return None
        server, tool = MCP_GITHUB_SERVER_NAME, eager_match["tool"]
        tool_input = dict(all_tool_arguments)
    return MCP_CLAUDE_TOOL_NAME_TEMPLATE.format(server=server, tool=tool), tool_input


def _translate_tool_arguments(
    raw_name: str,
    all_tool_arguments: dict[str, object],
    default_cwd: str | None = None,
) -> dict[str, object]:
    if raw_name == "run_command":
        translated: dict[str, object] = {
            "command": _string_field(all_tool_arguments, "CommandLine"),
        }
        raw_cwd = all_tool_arguments.get("Cwd")
        if isinstance(raw_cwd, str) and raw_cwd:
            translated["cwd"] = raw_cwd
        return translated
    if raw_name == "write_file":
        return _translate_write_file(all_tool_arguments, default_cwd=default_cwd)
    if raw_name == "edit_file":
        return _translate_edit_file(all_tool_arguments)
    if raw_name == "read_file":
        return _translate_read_file(all_tool_arguments)
    if raw_name == "run_workflow":
        return _translate_run_workflow(all_tool_arguments)
    if _is_swarm_add(raw_name, all_tool_arguments):
        return _translate_swarm_add(all_tool_arguments)
    if raw_name == "write_to_file":
        return {
            "file_path": str(all_tool_arguments.get("TargetFile", "")),
            "content": str(all_tool_arguments.get("CodeContent", "")),
        }
    if raw_name == "replace_file_content":
        return {
            "file_path": str(all_tool_arguments.get("TargetFile", "")),
            "old_string": str(all_tool_arguments.get("TargetContent", "")),
            "new_string": str(all_tool_arguments.get("ReplacementContent", "")),
        }
    if raw_name == "multi_replace_file_content":
        return _translate_multi_replace(all_tool_arguments)
    if raw_name == "view_file":
        return {"file_path": str(all_tool_arguments.get("AbsolutePath", ""))}
    if raw_name == "read_url_content":
        return {"url": str(all_tool_arguments.get("Url", ""))}
    if raw_name == "invoke_subagent":
        return _translate_invoke_subagent(all_tool_arguments)
    if raw_name == "ask_question":
        return {"questions": all_tool_arguments.get("questions", [])}
    return dict(all_tool_arguments)


def translate_tool_call(
    all_tool_call_fields: dict[str, object],
    default_cwd: str | None = None,
) -> tuple[str, dict[str, object]]:
    """Map an Antigravity toolCall object to Claude tool_name and tool_input.

    Args:
        all_tool_call_fields: Tool call dictionary containing name and args.
        default_cwd: Optional workspace directory for resolving relative paths.

    Returns:
        Tuple of translated Claude tool name and translated tool input mapping.
    """
    raw_name = str(all_tool_call_fields.get("name", ""))
    raw_arguments = all_tool_call_fields.get("args")
    all_tool_arguments: dict[str, object] = (
        raw_arguments if isinstance(raw_arguments, dict) else {}
    )
    mcp_call = _translate_mcp_call(raw_name, all_tool_arguments)
    if mcp_call is not None:
        return mcp_call
    claude_name = ALL_ANTIGRAVITY_TO_CLAUDE_TOOLS.get(raw_name, raw_name)
    tool_input = _translate_tool_arguments(
        raw_name, all_tool_arguments, default_cwd=default_cwd
    )
    if raw_name == "edit_file" and "edits" in tool_input:
        claude_name = MULTI_EDIT_CLAUDE_TOOL_NAME
    if _is_swarm_add(raw_name, all_tool_arguments):
        claude_name = SWARM_ADD_CLAUDE_TOOL_NAME
    return claude_name, tool_input


def _normalize_windows_drive(filesystem_path: str) -> str:
    """Uppercase a leading Windows drive letter so child hooks match os.Executable()."""
    if os.name == "nt" and len(filesystem_path) >= 2 and filesystem_path[1] == ":" and filesystem_path[0].isalpha():
        return filesystem_path[0].upper() + filesystem_path[1:]
    return filesystem_path


def _tool_cwd(
    claude_name: str, all_tool_input: dict[str, object], default_cwd: str
) -> str:
    """Return the call's folder; an MCP argument named cwd belongs to its server."""
    if claude_name.startswith(MCP_CLAUDE_TOOL_NAME_PREFIX):
        return _normalize_windows_drive(default_cwd)
    return _normalize_windows_drive(str(all_tool_input.get("cwd") or default_cwd))


def _conversation_key(conversation_id: str) -> str:
    cleaned = conversation_id or "default"
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:24]


def _advisory_buffer_path(conversation_id: str) -> Path:
    return _STATE_ROOT / f"{_conversation_key(conversation_id)}-advisories.jsonl"


def _prompt_state_path(conversation_id: str) -> Path:
    return _STATE_ROOT / f"{_conversation_key(conversation_id)}-prompt.json"


def _subagent_stop_state_path(conversation_id: str) -> Path:
    return _STATE_ROOT / f"{_conversation_key(conversation_id)}-subagent-stops.json"


def _read_subagent_stop_state(conversation_id: str) -> tuple[int, list[str], str]:
    state_path = _subagent_stop_state_path(conversation_id)
    try:
        loaded = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return 0, [], ""
    if not isinstance(loaded, dict):
        return 0, [], ""
    raw_offset = loaded.get("offset")
    offset = raw_offset if type(raw_offset) is int and raw_offset >= 0 else 0
    raw_seen = loaded.get("seen")
    seen = [each_key for each_key in raw_seen if isinstance(each_key, str)] if isinstance(raw_seen, list) else []
    saved_path = loaded.get("transcript_path")
    return offset, seen, saved_path if isinstance(saved_path, str) else ""


def _write_subagent_stop_state(
    conversation_id: str, offset: int, all_seen_keys: list[str], transcript_path: str
) -> None:
    state_path = _subagent_stop_state_path(conversation_id)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "offset": offset,
        "seen": all_seen_keys[-MAX_SEEN_SUBAGENT_STOPS:],
        "transcript_path": transcript_path,
    }
    state_path.write_text(json.dumps(payload), encoding="utf-8")


def _append_advisory(conversation_id: str, message: str) -> None:
    text = message.strip()
    if not text:
        return
    buffer_path = _advisory_buffer_path(conversation_id)
    buffer_path.parent.mkdir(parents=True, exist_ok=True)
    with buffer_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"message": text}) + "\n")


def _drain_advisories(conversation_id: str) -> list[str]:
    buffer_path = _advisory_buffer_path(conversation_id)
    if not buffer_path.is_file():
        return []
    messages: list[str] = []
    try:
        raw_lines = buffer_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    finally:
        buffer_path.unlink(missing_ok=True)
    for each_line in raw_lines:
        if not each_line.strip():
            continue
        try:
            entry = json.loads(each_line)
        except json.JSONDecodeError:
            continue
        advisory_text = entry.get("message")
        if isinstance(advisory_text, str) and advisory_text.strip():
            messages.append(advisory_text.strip())
    return messages


def _is_new_user_prompt(conversation_id: str, last_user_input: str) -> bool:
    if not last_user_input:
        return False
    digest = hashlib.sha256(last_user_input.encode("utf-8")).hexdigest()
    state_path = _prompt_state_path(conversation_id)
    previous = None
    if state_path.is_file():
        try:
            previous = json.loads(state_path.read_text(encoding="utf-8")).get("digest")
        except (OSError, json.JSONDecodeError):
            previous = None
    if previous == digest:
        return False
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps({"digest": digest}), encoding="utf-8")
    return True


def _matcher_matches(matcher: str, all_candidates: tuple[str, ...]) -> bool:
    if not matcher or matcher == "*":
        return True
    try:
        pattern = re.compile(matcher)
    except re.error:
        return any(matcher == each_candidate for each_candidate in all_candidates)
    return any(
        pattern.search(each_candidate) is not None for each_candidate in all_candidates
    )


def _settings_sources(
    scope: str,
    claude_home: Path,
    all_workspace_paths: list[str],
) -> list[tuple[Path, Path | None]]:
    sources: list[tuple[Path, Path | None]] = []
    if scope in (SCOPE_GLOBAL, SCOPE_ALL):
        global_settings = claude_home / SETTINGS_FILE_NAME
        if global_settings.is_file():
            sources.append((global_settings, None))
    if scope in (SCOPE_WORKSPACE, SCOPE_ALL):
        seen: set[Path] = set()
        for each_workspace in all_workspace_paths:
            workspace_dir = Path(each_workspace).resolve()
            if workspace_dir in seen:
                continue
            seen.add(workspace_dir)
            workspace_settings = (
                workspace_dir / CLAUDE_DIRECTORY_NAME / SETTINGS_FILE_NAME
            )
            if workspace_settings.is_file():
                sources.append((workspace_settings, workspace_dir))
    return sources


def _collect_commands(
    settings_path: Path,
    claude_event: str,
    all_match_candidates: tuple[str, ...],
) -> list[tuple[str, int]]:
    try:
        settings_payload = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    hooks_section = settings_payload.get("hooks")
    if not isinstance(hooks_section, dict):
        return []
    groups = hooks_section.get(claude_event)
    if not isinstance(groups, list):
        return []
    commands: list[tuple[str, int]] = []
    for each_group in groups:
        if not isinstance(each_group, dict):
            continue
        matcher = str(each_group.get("matcher", ""))
        if claude_event == "SessionStart" and matcher == "compact":
            continue
        if claude_event in (
            "PreToolUse",
            "PostToolUse",
            "PostToolUseFailure",
        ) and not _matcher_matches(matcher, all_match_candidates):
            continue
        group_hooks = each_group.get("hooks")
        if not isinstance(group_hooks, list):
            continue
        for each_hook in group_hooks:
            if not isinstance(each_hook, dict):
                continue
            if each_hook.get("type", "command") != "command":
                continue
            hook_command = each_hook.get("command")
            if not isinstance(hook_command, str) or not hook_command.strip():
                continue
            raw_timeout = each_hook.get("timeout")
            timeout_seconds = (
                int(raw_timeout)
                if isinstance(raw_timeout, (int, float)) and raw_timeout > 0
                else DEFAULT_TIMEOUT_SECONDS
            )
            commands.append((hook_command, min(timeout_seconds, MAX_TIMEOUT_SECONDS)))
    return commands


def _parse_hook_verdict(stdout: str, stderr: str, returncode: int) -> dict[str, str]:
    parsed: dict[str, object] | None = None
    stripped = stdout.strip()
    if stripped.startswith("{"):
        try:
            candidate = json.loads(stripped)
            if isinstance(candidate, dict):
                parsed = candidate
        except json.JSONDecodeError:
            parsed = None

    decision = DECISION_ALLOW
    reason = ""
    context_parts: list[str] = []

    if parsed is not None:
        specific = parsed.get("hookSpecificOutput")
        if isinstance(specific, dict):
            permission_decision = specific.get("permissionDecision")
            if permission_decision in (DECISION_DENY, DECISION_ASK):
                decision = str(permission_decision)
                reason = str(specific.get("permissionDecisionReason") or "")
            extra_context = specific.get("additionalContext")
            if isinstance(extra_context, str) and extra_context.strip():
                context_parts.append(extra_context.strip())
        if parsed.get("decision") == "block":
            decision = DECISION_DENY
            reason = str(parsed.get("reason") or reason)
        system_message = parsed.get("systemMessage")
        if isinstance(system_message, str) and system_message.strip():
            context_parts.append(system_message.strip())
    elif stripped:
        context_parts.append(stripped)

    if returncode == EXIT_CODE_BLOCK and decision == DECISION_ALLOW:
        decision = DECISION_DENY
        reason = stderr.strip() or stripped or "Blocked by hook"

    return {
        "decision": decision,
        "reason": reason,
        "context": CONTEXT_SEPARATOR.join(context_parts),
    }


def _start_hook(
    command: str,
    project_dir: Path | None,
    cwd: str | None,
) -> subprocess.Popen[str] | None:
    process_env = os.environ.copy()
    process_env.setdefault(CLAUDE_CODE_REMOTE_ENV, "true")
    process_env[ANTIGRAVITY_HOOK_BRIDGE_ENV] = ANTIGRAVITY_HOOK_BRIDGE_ENV_VALUE
    if project_dir is not None:
        process_env[CLAUDE_PROJECT_DIR_ENV] = str(project_dir)
    run_cwd = (
        _existing_directory(str(project_dir))
        if project_dir is not None
        else _existing_directory(cwd)
    )
    hook_invocation: str | list[str] = ["bash", "-c", command]
    if os.name == "nt" and re.fullmatch(
        r'(?:[A-Za-z]:/[-\w./]+\.exe|"[A-Za-z]:[/\\][-\w ./\\]+\.exe")'
        r'(?:[ \t]+(?:[-\w./:=]+|"[-\w ./\\:=]*[^"\\$`\r\n]"))*',
        command,
        re.IGNORECASE,
    ):
        hook_invocation = command
    elif os.name == "posix" and re.fullmatch(
        r'"/[-\w ./]+"(?:[ \t]+[-\w./:=]+)*', command
    ):
        executable, arguments = command[1:].split('"', 1)
        hook_invocation = [executable, *arguments.split()]
    try:
        return subprocess.Popen(
            hook_invocation,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env=process_env,
            cwd=run_cwd,
            start_new_session=os.name == "posix",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, ValueError):
        return None


def _end_running_hooks(all_hooks: list[subprocess.Popen[str]]) -> None:
    """End each hook still running, with every process it started."""
    all_running = [each_hook for each_hook in all_hooks if each_hook.returncode is None]
    if sys.platform == "win32" and all_running:
        all_words = [*ALL_WINDOWS_TREE_KILL_WORDS]
        for each_hook in all_running:
            all_words += [WINDOWS_PROCESS_ID_FLAG, str(each_hook.pid)]
        with suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(
                all_words,
                capture_output=True,
                check=False,
                timeout=WINDOWS_TREE_KILL_SECONDS,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
    for each_hook in all_running:
        if sys.platform != "win32":
            with suppress(ProcessLookupError):
                os.killpg(each_hook.pid, signal.SIGKILL)
        each_hook.kill()


def _run_event_hooks(
    all_sources: list[tuple[Path, Path | None]],
    all_stdin_fields: dict[str, object],
    all_tool_names: tuple[str, ...] = (),
    is_wanted: Callable[[str], bool] = bool,
) -> list[dict[str, str]]:
    event = str(all_stdin_fields["hook_event_name"])
    all_calls = [
        (*each_hook, each_project_dir)
        for each_path, each_project_dir in all_sources
        for each_hook in _collect_commands(each_path, event, all_tool_names)
        if is_wanted(each_hook[0])
    ]
    return _run_hooks(all_calls, all_stdin_fields)


def _run_hooks(
    all_calls: list[tuple[str, int, Path | None]], all_stdin_fields: dict[str, object]
) -> list[dict[str, str]]:
    """Run an event's hooks side by side and return their outcomes in settings order.

    Where a refusal settles the event, the first one to arrive stops the hooks still
    running, with every process they started.
    """
    stdin_text = json.dumps(all_stdin_fields)
    finished: SimpleQueue[tuple[int, dict[str, str]]] = SimpleQueue()
    all_hooks: list[subprocess.Popen[str]] = []
    all_outcomes: list[tuple[int, dict[str, str]]] = []

    def _settle(position: int, hook: subprocess.Popen[str], timeout_seconds: int) -> None:
        outcome: dict[str, str] = {}
        try:
            outcome = _parse_hook_verdict(*hook.communicate(stdin_text, timeout_seconds), hook.returncode)
        except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
            _end_running_hooks([hook])
            outcome = {"decision": DECISION_ALLOW, "reason": "", "context": ""}
        finally:
            finished.put((position, outcome))

    try:
        for each_command, each_timeout, each_project_dir in all_calls:
            if hook := _start_hook(each_command, each_project_dir, str(all_stdin_fields["cwd"])):
                all_hooks.append(hook)
                all_arguments = (len(all_hooks), hook, each_timeout)
                threading.Thread(target=_settle, args=all_arguments, daemon=True).start()
        is_settled_by_refusal = all_stdin_fields["hook_event_name"] in ALL_EVENTS_A_REFUSAL_ENDS
        for _ in all_hooks:
            all_outcomes.append(finished.get())
            if is_settled_by_refusal and all_outcomes[-1][1].get("decision") == DECISION_DENY:
                break
    finally:
        _end_running_hooks(all_hooks)
    return [each_outcome for _, each_outcome in sorted(all_outcomes)]


def _base_claude_payload(
    all_payload_fields: dict[str, object],
    claude_event: str,
    cwd: str,
) -> dict[str, object]:
    claude_payload: dict[str, object] = {
        "session_id": str(all_payload_fields.get("conversationId", "")),
        "transcript_path": str(all_payload_fields.get("transcriptPath", "")),
        "cwd": cwd,
        "hook_event_name": claude_event,
    }
    model_name = _string_field(all_payload_fields, "modelName")
    if model_name:
        claude_payload["model"] = model_name
    return claude_payload


def _claude_tool_reply(
    call_id: str, content: str, is_success: bool
) -> dict[str, object]:
    reply_block = {
        "type": "tool_result",
        "tool_use_id": call_id,
        "is_error": not is_success,
        "content": content,
    }
    return {"type": "user", "message": {"content": [reply_block]}}


def _command_succeeded(command_text: str) -> bool:
    """Read the exit code line, which Antigravity writes above the command's output."""
    exit_line = TRANSCRIPT_COMMAND_EXIT_PATTERN.search(command_text)
    return exit_line is not None and exit_line["code"] == "0"


def _claude_transcript_entries(
    all_steps: Iterable[dict[str, object]],
) -> Iterator[dict[str, object]]:
    """Yield Antigravity transcript steps in the layout Claude hooks read.

    The calls of planner step 7 get their results on steps 8, 9 and so on, so a
    step number names each call. A command that runs on in the background gets
    a second result from the notice that it finished. A retried response or a
    rewind uses step numbers again, so a planner step drops the older calls
    from its own number on::

        input the user typed                -> user prompt
        planner step 7 with two calls       -> tool_use 8 and tool_use 9
        MODEL step 8, status DONE           -> tool_result 8
        the same for a command, exit code 1 -> tool_result 8 with is_error
        MODEL step 9, any other status      -> tool_result 9 with is_error
        notice that task 9 exited with 0    -> tool_result 9

    A past file write keeps its name and drops its input, since translating an
    append reads the file.
    """
    call_by_step: dict[int, tuple[str, bool]] = {}
    for each_position, each_step in enumerate(all_steps):
        step_text = _string_field(each_step, "content")
        step_source = each_step.get("source")
        step_index = each_step.get("step_index")
        finished_task = TRANSCRIPT_TASK_FINISHED_PATTERN.match(step_text)
        if (
            each_step.get("type") == TRANSCRIPT_USER_TYPE
            and step_source == TRANSCRIPT_USER_SOURCE
        ):
            yield {"type": "user", "message": {"content": step_text}}
        elif step_source == TRANSCRIPT_SYSTEM_SOURCE and finished_task is not None:
            call_id, is_command = call_by_step.get(int(finished_task["step"]), ("", False))
            if is_command:
                yield _claude_tool_reply(
                    call_id, step_text, _command_succeeded(step_text)
                )
        elif step_source != TRANSCRIPT_MODEL_SOURCE or not isinstance(step_index, int):
            continue
        elif each_step.get("type") == TRANSCRIPT_PLANNER_TYPE:
            while call_by_step and next(reversed(call_by_step)) >= step_index:
                call_by_step.popitem()
            all_calls = each_step.get("tool_calls")
            all_blocks: list[dict[str, object]] = []
            for each_index, each_call in enumerate(
                all_calls if isinstance(all_calls, list) else [], start=step_index + 1
            ):
                past_call = each_call if isinstance(each_call, dict) else {}
                call_id = f"{each_position}-{each_index}"
                call_by_step[each_index] = (
                    call_id,
                    past_call.get("name") == "run_command",
                )
                if past_call.get("name") == "write_file":
                    past_call = {"name": "write_file"}
                name, tool_input = translate_tool_call(past_call)
                all_blocks.append(
                    {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}
                )
            yield {"type": "assistant", "message": {"content": all_blocks}}
        elif step_index in call_by_step:
            call_id, is_command = call_by_step[step_index]
            is_success = each_step.get("status") == TRANSCRIPT_DONE_STATUS and (
                not is_command or _command_succeeded(step_text)
            )
            yield _claude_tool_reply(call_id, step_text, is_success)


def _transcript_steps(transcript_path: Path) -> Iterator[dict[str, object]]:
    with transcript_path.open(encoding="utf-8", errors="replace") as transcript:
        for each_line in transcript:
            try:
                step = json.loads(each_line)
            except ValueError:
                continue
            if isinstance(step, dict):
                yield step


def _claude_transcript_path(transcript_path: str) -> str:
    """Write a copy of the transcript in Claude's layout and return its path.

    The compact transcript shortens arguments, so the full one is read when it
    exists. The copy goes when the bridge exits. A transcript that cannot be
    read keeps its own path.
    """
    source_path = Path(transcript_path)
    try:
        full_path = source_path.with_name(TRANSCRIPT_FULL_NAME)
        all_steps = _transcript_steps(full_path if full_path.is_file() else source_path)
        all_lines = [
            json.dumps(each_entry) + "\n"
            for each_entry in _claude_transcript_entries(all_steps)
        ]
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", prefix=TRANSCRIPT_COPY_PREFIX, delete=False
        ) as claude_transcript:
            atexit.register(Path(claude_transcript.name).unlink, missing_ok=True)
            claude_transcript.writelines(all_lines)
    except (OSError, ValueError):
        return transcript_path
    return claude_transcript.name


def _inject_system_message(all_contexts: list[str]) -> dict[str, object]:
    if not all_contexts:
        return {}
    return {
        "injectSteps": [
            {"systemMessage": {"systemMessage": CONTEXT_SEPARATOR.join(all_contexts)}}
        ]
    }


def _dispatch_session_start(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    default_cwd: str,
) -> dict[str, object]:
    claude_payload = _base_claude_payload(
        all_payload_fields, "SessionStart", default_cwd
    )
    claude_payload["source"] = "startup"
    all_outcomes = _run_event_hooks(
        all_sources,
        claude_payload,
        is_wanted=lambda each_command: "session-start.sh" not in each_command,
    )
    return _inject_system_message(
        [each_outcome["context"] for each_outcome in all_outcomes if each_outcome["context"]]
    )


def _latest_step(transcript_path: object) -> tuple[dict[str, object], str]:
    if not isinstance(transcript_path, str) or not transcript_path:
        return {}, ""
    try:
        with Path(transcript_path).open("rb") as transcript:
            end = transcript.seek(0, os.SEEK_END)
            width = DEFAULT_BUFFER_SIZE
            while True:
                start = transcript.seek(max(0, end - width))
                tail = transcript.read(end - start).rstrip()
                if not start or b"\n" in tail:
                    break
                width += width
        line_start = tail.rfind(b"\n") + 1
        step = json.loads(tail[line_start:])
    except (OSError, ValueError):
        return {}, ""
    if not isinstance(step, dict):
        return {}, ""
    index = step.get("step_index")
    identity = str(index) if isinstance(index, int) else f"offset:{start + line_start}"
    return step, identity


def _delivery_identity(all_payload_fields: dict[str, object]) -> str:
    """Keep the same host identity as the transcript appears or disappears.

    Without either position or an execution ID, equal consecutive prompts
    in one conversation are indistinguishable from a replay.
    """
    count = all_payload_fields.get("initialNumSteps")
    execution = all_payload_fields.get("executionId")
    position = count if type(count) is int and count >= 0 else None
    execution_id = execution.strip() if isinstance(execution, str) else ""
    if position is None and not execution_id:
        return ""
    return json.dumps([execution_id, position])


def _turn_prompt(
    all_payload_fields: dict[str, object], conversation_id: str
) -> tuple[str, str]:
    invocation = all_payload_fields.get("invocationNum")
    if isinstance(invocation, int) and invocation > 0:
        return "", ""
    step, identity = _latest_step(all_payload_fields.get("transcriptPath"))
    prompt = all_payload_fields.get("lastUserInput")
    if not isinstance(prompt, str):
        prompt = ""
    step_type = step.get("type")
    source = ""
    if step_type == ANTIGRAVITY_USER_TYPE and step.get("source") == ANTIGRAVITY_USER_SOURCE:
        source = ANTIGRAVITY_USER_SOURCE
        content = step.get("content")
        if isinstance(content, str) and content.strip():
            prompt = content
    elif step_type == ANTIGRAVITY_SYSTEM_TYPE:
        prompt = _string_field(step, "content").strip() or ANTIGRAVITY_SYSTEM_TAG
        source = ANTIGRAVITY_SYSTEM_TYPE
    elif step_type in ALL_ANTIGRAVITY_NON_PROMPTS:
        return "", ""
    elif prompt.lstrip().startswith(ALL_ANTIGRAVITY_WAKE_PREFIXES):
        source = ANTIGRAVITY_SYSTEM_TYPE
    if not prompt.strip():
        return "", ""
    fallback = f"{source}:{identity}:{prompt}" if identity else prompt
    if _is_new_user_prompt(conversation_id, _delivery_identity(all_payload_fields) or fallback):
        return prompt, source
    return "", ""


def _parse_system_step_line(
    raw_line: bytes, line_offset: int
) -> tuple[dict[str, object], str] | None:
    step = json.loads(raw_line)
    if (
        isinstance(step, dict)
        and step.get("type") == ANTIGRAVITY_SYSTEM_TYPE
        and step.get("source") == SUBAGENT_SYSTEM_SOURCE
    ):
        index = step.get("step_index")
        identity = str(index) if isinstance(index, int) else f"offset:{line_offset}"
        return step, identity
    return None


def _read_new_system_steps(
    transcript_path: Path, start_offset: int
) -> tuple[list[tuple[dict[str, object], str]], int]:
    try:
        file_size = transcript_path.stat().st_size
        offset = start_offset if 0 <= start_offset <= file_size else 0
        if offset == file_size:
            return [], offset
        with transcript_path.open("rb") as transcript:
            transcript.seek(offset)
            chunk = transcript.read()
    except OSError:
        return [], start_offset
    steps: list[tuple[dict[str, object], str]] = []
    cursor = offset
    for each_raw_line in chunk.splitlines(keepends=True):
        stripped = each_raw_line.strip()
        if not stripped or b"[Message]" not in stripped:
            if not stripped or each_raw_line.endswith(b"\n"):
                cursor += len(each_raw_line)
            continue
        try:
            parsed = _parse_system_step_line(stripped, cursor)
        except ValueError:
            break
        cursor += len(each_raw_line)
        if parsed is not None:
            steps.append(parsed)
    return steps, cursor


def _read_full_step_content(full_path: Path, target_index: int) -> str | None:
    try:
        with full_path.open("r", encoding="utf-8") as stream:
            for each_line_number, each_raw_line in enumerate(stream):
                if each_line_number != target_index and str(target_index) not in each_raw_line:
                    continue
                try:
                    entry = json.loads(each_raw_line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("step_index") == target_index:
                    return _string_field(entry, "content")
    except OSError:
        return None
    return None


def _full_step_content(transcript_path: Path, all_step_fields: dict[str, object]) -> str:
    content = _string_field(all_step_fields, "content")
    truncated = all_step_fields.get("truncated_fields")
    target_index = all_step_fields.get("step_index")
    if (
        isinstance(truncated, list)
        and "content" in truncated
        and isinstance(target_index, int)
        and transcript_path.name == TRANSCRIPT_COMPACT_NAME
    ):
        full_path = transcript_path.with_name(TRANSCRIPT_FULL_NAME)
        if full_path.is_file():
            full_content = _read_full_step_content(full_path, target_index)
            if full_content is not None:
                return full_content
    return content


def _parse_subagent_message(content: str) -> tuple[str, str] | None:
    match = SUBAGENT_MESSAGE_HEADER_PATTERN.search(content)
    if match is None:
        return None
    sender_id = match.group(1)
    body = content[match.end() :]
    if body.rstrip().endswith(ANTIGRAVITY_SYSTEM_CLOSE_TAG):
        body = body.rstrip()[: -len(ANTIGRAVITY_SYSTEM_CLOSE_TAG)]
    body = body.strip()
    return (sender_id, body) if sender_id and body else None


def _spawned_subagent_ids(transcript_path: Path) -> set[str]:
    spawned: set[str] = set()
    try:
        with transcript_path.open("r", encoding="utf-8") as stream:
            for each_raw_line in stream:
                if SUBAGENT_CREATED_MARKER not in each_raw_line:
                    continue
                try:
                    step = json.loads(each_raw_line)
                except ValueError:
                    continue
                if (
                    not isinstance(step, dict)
                    or step.get("type") != ANTIGRAVITY_GENERIC_TYPE
                    or step.get("exit_code") is not None
                ):
                    continue
                match = SUBAGENT_CREATED_PATTERN.match(_string_field(step, "content"))
                if match is not None:
                    spawned.add(match.group(1))
    except OSError:
        return set()
    return spawned


def _collect_subagent_stop_commands(
    all_sources: list[tuple[Path, Path | None]],
) -> list[tuple[str, int, Path | None]]:
    commands: list[tuple[str, int, Path | None]] = []
    for each_settings_path, each_project_dir in all_sources:
        for each_command, each_timeout in _collect_commands(
            each_settings_path, SUBAGENT_STOP_EVENT, ()
        ):
            commands.append((each_command, each_timeout, each_project_dir))
    return commands


def _run_subagent_stop_hooks(
    all_payload_fields: dict[str, object],
    all_commands: list[tuple[str, int, Path | None]],
    sender_id: str,
    message_body: str,
    default_cwd: str,
) -> list[str]:
    claude_payload = _base_claude_payload(
        all_payload_fields, SUBAGENT_STOP_EVENT, default_cwd
    )
    claude_payload["agent_id"] = sender_id
    claude_payload["last_assistant_message"] = message_body
    all_outcomes = _run_hooks(all_commands, claude_payload)
    return [each_outcome["context"] for each_outcome in all_outcomes if each_outcome["context"]]


def _unseen_subagent_replies(
    transcript_path: Path,
    conversation_id: str,
    start_offset: int,
    all_seen_identities: set[str],
) -> tuple[list[tuple[str, str, str]], int]:
    new_steps, next_offset = _read_new_system_steps(transcript_path, start_offset)
    if not new_steps:
        return [], next_offset
    spawned_ids: set[str] | None = None
    replies: list[tuple[str, str, str]] = []
    for each_step, each_identity in new_steps:
        if each_identity in all_seen_identities:
            continue
        parsed = _parse_subagent_message(_full_step_content(transcript_path, each_step))
        if parsed is None or parsed[0] == conversation_id:
            continue
        if spawned_ids is None:
            spawned_ids = _spawned_subagent_ids(transcript_path)
        if parsed[0] in spawned_ids:
            replies.append((each_identity, parsed[0], parsed[1]))
    return replies, next_offset


def _dispatch_subagent_stops(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    conversation_id: str,
    default_cwd: str,
) -> list[str]:
    all_commands = _collect_subagent_stop_commands(all_sources)
    if not all_commands:
        return []
    offset, seen_keys, saved_path = _read_subagent_stop_state(conversation_id)
    raw_transcript = all_payload_fields.get("transcriptPath")
    transcript_str = raw_transcript if isinstance(raw_transcript, str) and raw_transcript else saved_path
    if not transcript_str:
        return []
    scan_offset = 0 if saved_path and transcript_str != saved_path else offset
    replies, next_offset = _unseen_subagent_replies(
        Path(transcript_str), conversation_id, scan_offset, set(seen_keys)
    )
    contexts: list[str] = []
    for each_identity, each_sender_id, each_message_body in replies:
        seen_keys.append(each_identity)
        contexts.extend(
            _run_subagent_stop_hooks(
                all_payload_fields, all_commands, each_sender_id, each_message_body, default_cwd
            )
        )
    if replies or next_offset != offset or transcript_str != saved_path:
        _write_subagent_stop_state(conversation_id, next_offset, seen_keys, transcript_str)
    return contexts


def _dispatch_pre_invocation(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    conversation_id: str,
    default_cwd: str,
) -> dict[str, object]:
    contexts = _drain_advisories(conversation_id)
    contexts.extend(
        _dispatch_subagent_stops(
            all_payload_fields, all_sources, conversation_id, default_cwd
        )
    )
    last_user_input, source = _turn_prompt(all_payload_fields, conversation_id)
    if last_user_input:
        claude_payload = _base_claude_payload(
            all_payload_fields, "UserPromptSubmit", default_cwd
        )
        claude_payload["prompt"] = (
            ANTIGRAVITY_SYSTEM_TAG if source == ANTIGRAVITY_SYSTEM_TYPE else last_user_input
        )
        is_silence_turn = {ANTIGRAVITY_SYSTEM_TYPE: True, ANTIGRAVITY_USER_SOURCE: False}.get(source)
        for each_outcome in _run_event_hooks(
            all_sources,
            claude_payload,
            is_wanted=lambda each_command: is_silence_turn is None
            or is_silence_turn == ("background_silence_prompt.py" in each_command),
        ):
            if each_outcome["decision"] == "deny":
                message = {"userMessage": each_outcome["reason"] or "Prompt blocked by hook."}
                return {
                    "injectSteps": [{"errorMessage": message}],
                    "terminationBehavior": "terminate",
                }
            if each_outcome["context"]:
                contexts.append(each_outcome["context"])
    return _inject_system_message(contexts)


def _dispatch_pre_tool_use(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    conversation_id: str,
    default_cwd: str,
) -> dict[str, object]:
    for each_context in _dispatch_subagent_stops(
        all_payload_fields, all_sources, conversation_id, default_cwd
    ):
        _append_advisory(conversation_id, each_context)
    raw_tool_call = all_payload_fields.get("toolCall")
    tool_call_dict = raw_tool_call if isinstance(raw_tool_call, dict) else {}
    raw_name = str(tool_call_dict.get("name", ""))
    claude_name, tool_input = translate_tool_call(
        tool_call_dict, default_cwd=default_cwd
    )
    tool_cwd = _tool_cwd(claude_name, tool_input, default_cwd)
    claude_payload = _base_claude_payload(all_payload_fields, "PreToolUse", tool_cwd)
    claude_payload["tool_name"] = claude_name
    claude_payload["tool_input"] = tool_input
    if claude_name.startswith(MCP_CLAUDE_TOOL_NAME_PREFIX) and (
        REVIEW_THREAD_RESOLVE_PATTERN.search(
            f"{claude_name} {tool_input.get(MCP_REVIEW_WRITE_METHOD_KEY)}"
        )
    ):
        claude_payload["transcript_path"] = _claude_transcript_path(
            str(claude_payload["transcript_path"])
        )
    candidates = (claude_name, raw_name) if raw_name != claude_name else (claude_name,)
    all_outcomes = _run_event_hooks(
        all_sources,
        claude_payload,
        candidates,
        lambda each_command: not any(
            each_skipped in each_command
            for each_skipped in ALL_ANTIGRAVITY_SKIPPED_PRE_TOOL_USE_HOOKS
        ),
    )
    for each_outcome in all_outcomes:
        _append_advisory(conversation_id, each_outcome["context"])
    for each_decision, each_fallback in (
        ("deny", "Blocked by hook."), ("ask", "Confirmation required by hook."),
    ):
        for each_outcome in all_outcomes:
            if each_outcome["decision"] == each_decision:
                return {"decision": each_decision, "reason": each_outcome["reason"] or each_fallback}
    return {"decision": "allow"}


def _dispatch_post_tool_use(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    conversation_id: str,
    default_cwd: str,
) -> dict[str, object]:
    raw_tool_call = all_payload_fields.get("toolCall")
    tool_call_dict = raw_tool_call if isinstance(raw_tool_call, dict) else {}
    raw_name = str(tool_call_dict.get("name", ""))
    claude_name, tool_input = translate_tool_call(
        tool_call_dict, default_cwd=default_cwd
    )
    tool_cwd = _tool_cwd(claude_name, tool_input, default_cwd)
    error_text = str(all_payload_fields.get("error", ""))
    claude_event = "PostToolUseFailure" if error_text else "PostToolUse"
    claude_payload = _base_claude_payload(all_payload_fields, claude_event, tool_cwd)
    claude_payload["tool_name"] = claude_name
    claude_payload["tool_input"] = tool_input
    if error_text:
        claude_payload["error"] = error_text
    candidates = (claude_name, raw_name) if raw_name != claude_name else (claude_name,)
    for each_outcome in _run_event_hooks(all_sources, claude_payload, candidates):
        _append_advisory(conversation_id, each_outcome["context"])
        if each_outcome["decision"] == "deny":
            _append_advisory(conversation_id, each_outcome["reason"])
    return {}


def _dispatch_stop(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    default_cwd: str,
) -> dict[str, object]:
    conversation_id = str(all_payload_fields.get("conversationId", ""))
    _dispatch_subagent_stops(
        all_payload_fields, all_sources, conversation_id, default_cwd
    )
    if all_payload_fields.get("fullyIdle") is False:
        return {"decision": "allow"}
    claude_payload = _base_claude_payload(all_payload_fields, "Stop", default_cwd)
    execution_num = all_payload_fields.get("executionNum", 0)
    claude_payload["stop_hook_active"] = bool(
        isinstance(execution_num, int) and execution_num > 1
    )
    for each_outcome in _run_event_hooks(all_sources, claude_payload):
        if each_outcome["decision"] == "deny":
            return {"decision": "continue", "reason": each_outcome["reason"] or "Stop blocked by hook."}
    return {"decision": "allow"}


def dispatch_antigravity_event(
    event: str,
    scope: str,
    all_payload_fields: dict[str, object],
    claude_home: Path,
) -> dict[str, object]:
    """Dispatch one Antigravity hook event to matching Claude/Codex hooks.

    Args:
        event: Antigravity lifecycle event name.
        scope: Hook source scope (global, workspace, or all).
        all_payload_fields: Parsed JSON object received on stdin.
        claude_home: Path to the Claude configuration directory.

    Returns:
        Antigravity-formatted JSON response dictionary for stdout.
    """
    conversation_id = str(all_payload_fields.get("conversationId", ""))
    raw_workspaces = all_payload_fields.get("workspacePaths")
    workspace_paths = (
        [
            _normalize_windows_drive(str(each_workspace_entry))
            for each_workspace_entry in raw_workspaces
            if isinstance(each_workspace_entry, str) and each_workspace_entry
        ]
        if isinstance(raw_workspaces, list)
        else []
    )
    default_cwd = _normalize_windows_drive(
        workspace_paths[0] if workspace_paths else os.getcwd()
    )
    all_sources = _settings_sources(scope, claude_home, workspace_paths)

    if event == "SessionStart":
        return _dispatch_session_start(all_payload_fields, all_sources, default_cwd)
    if event == "PreInvocation":
        return _dispatch_pre_invocation(
            all_payload_fields, all_sources, conversation_id, default_cwd
        )
    if event == "PreToolUse":
        return _dispatch_pre_tool_use(
            all_payload_fields, all_sources, conversation_id, default_cwd
        )
    if event == "PostToolUse":
        return _dispatch_post_tool_use(
            all_payload_fields, all_sources, conversation_id, default_cwd
        )
    if event == "Stop":
        return _dispatch_stop(all_payload_fields, all_sources, default_cwd)
    return {}


def main() -> int:
    """Read Antigravity hook JSON from stdin and write the hook decision JSON.

    Args:
        None. Reads command-line flags from sys.argv and JSON from sys.stdin.

    Returns:
        Process exit status code (0 on completion).
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--event",
        required=True,
        choices=(
            "SessionStart",
            "PreInvocation",
            "PreToolUse",
            "PostToolUse",
            "PostInvocation",
            "Stop",
        ),
    )
    parser.add_argument(
        "--scope",
        default=SCOPE_GLOBAL,
        choices=(SCOPE_GLOBAL, SCOPE_WORKSPACE, SCOPE_ALL),
    )
    parser.add_argument(
        "--claude-home",
        type=Path,
        default=Path(
            os.environ.get(CLAUDE_CONFIG_DIR_ENV)
            or (Path.home() / CLAUDE_DIRECTORY_NAME)
        ),
    )
    parsed_arguments = parser.parse_args()
    raw_stdin = sys.stdin.read()
    try:
        payload = json.loads(raw_stdin) if raw_stdin.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    bridge_verdict = dispatch_antigravity_event(
        parsed_arguments.event,
        parsed_arguments.scope,
        payload,
        parsed_arguments.claude_home,
    )
    sys.stdout.write(json.dumps(bridge_verdict) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
