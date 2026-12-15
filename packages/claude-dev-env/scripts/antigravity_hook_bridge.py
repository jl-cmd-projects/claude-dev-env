"""Bridge Antigravity lifecycle hooks to Claude Code and Codex command hooks."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from io import DEFAULT_BUFFER_SIZE
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
_hooks_directory = str(_SCRIPTS_DIR.parent / "hooks")
if _hooks_directory not in sys.path:
    sys.path.append(_hooks_directory)

from dev_env_scripts_constants.antigravity_hook_bridge_constants import (
    ALL_ANTIGRAVITY_SKIPPED_PRE_TOOL_USE_HOOKS,
    ALL_ANTIGRAVITY_TO_CLAUDE_TOOLS,
    ANTIGRAVITY_HOOK_BRIDGE_ENV,
    ANTIGRAVITY_HOOK_BRIDGE_ENV_VALUE,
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
    MAX_TIMEOUT_SECONDS,
    MULTI_EDIT_CLAUDE_TOOL_NAME,
    SCOPE_ALL,
    SCOPE_GLOBAL,
    SCOPE_WORKSPACE,
    SETTINGS_FILE_NAME,
    STATE_DIRECTORY_NAME,
    SWARM_ADD_ACTION,
    SWARM_ADD_CLAUDE_TOOL_NAME,
    SWARM_TOOL_NAME,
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
    claude_name = ALL_ANTIGRAVITY_TO_CLAUDE_TOOLS.get(raw_name, raw_name)
    tool_input = _translate_tool_arguments(
        raw_name, all_tool_arguments, default_cwd=default_cwd
    )
    if raw_name == "edit_file" and "edits" in tool_input:
        claude_name = MULTI_EDIT_CLAUDE_TOOL_NAME
    if _is_swarm_add(raw_name, all_tool_arguments):
        claude_name = SWARM_ADD_CLAUDE_TOOL_NAME
    return claude_name, tool_input


def _conversation_key(conversation_id: str) -> str:
    cleaned = conversation_id or "default"
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:24]


def _advisory_buffer_path(conversation_id: str) -> Path:
    return _STATE_ROOT / f"{_conversation_key(conversation_id)}-advisories.jsonl"


def _prompt_state_path(conversation_id: str) -> Path:
    return _STATE_ROOT / f"{_conversation_key(conversation_id)}-prompt.json"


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


def _run_hook_command(
    command: str,
    timeout_seconds: int,
    all_stdin_fields: dict[str, object],
    project_dir: Path | None,
    cwd: str | None,
) -> dict[str, str]:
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
        completed = subprocess.run(
            hook_invocation,
            input=json.dumps(all_stdin_fields),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=process_env,
            cwd=run_cwd,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"decision": DECISION_ALLOW, "reason": "", "context": ""}
    return _parse_hook_verdict(completed.stdout, completed.stderr, completed.returncode)


def _base_claude_payload(
    all_payload_fields: dict[str, object],
    claude_event: str,
    cwd: str,
) -> dict[str, object]:
    return {
        "session_id": str(all_payload_fields.get("conversationId", "")),
        "transcript_path": str(all_payload_fields.get("transcriptPath", "")),
        "cwd": cwd,
        "hook_event_name": claude_event,
    }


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
    contexts: list[str] = []
    claude_payload = _base_claude_payload(
        all_payload_fields, "SessionStart", default_cwd
    )
    claude_payload["source"] = "startup"
    for each_settings_path, each_project_dir in all_sources:
        for each_command, each_timeout in _collect_commands(
            each_settings_path, "SessionStart", ()
        ):
            if "session-start.sh" in each_command:
                continue
            outcome = _run_hook_command(
                each_command,
                each_timeout,
                claude_payload,
                each_project_dir,
                default_cwd,
            )
            if outcome["context"]:
                contexts.append(outcome["context"])
    return _inject_system_message(contexts)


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
    """Use the host position when the transcript is unavailable.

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
    identity = identity or _delivery_identity(all_payload_fields)
    turn_key = f"{source}:{identity}:{prompt}" if identity else prompt
    if _is_new_user_prompt(conversation_id, turn_key):
        return prompt, source
    return "", ""


def _dispatch_pre_invocation(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    conversation_id: str,
    default_cwd: str,
) -> dict[str, object]:
    contexts = _drain_advisories(conversation_id)
    last_user_input, source = _turn_prompt(all_payload_fields, conversation_id)
    if last_user_input:
        claude_payload = _base_claude_payload(
            all_payload_fields, "UserPromptSubmit", default_cwd
        )
        claude_payload["prompt"] = (
            ANTIGRAVITY_SYSTEM_TAG if source == ANTIGRAVITY_SYSTEM_TYPE else last_user_input
        )
        for each_settings_path, each_project_dir in all_sources:
            for each_command, each_timeout in _collect_commands(
                each_settings_path, "UserPromptSubmit", ()
            ):
                is_silence_hook = "background_silence_prompt.py" in each_command
                if source == ANTIGRAVITY_SYSTEM_TYPE and not is_silence_hook:
                    continue
                if source == ANTIGRAVITY_USER_SOURCE and is_silence_hook:
                    continue
                outcome = _run_hook_command(
                    each_command,
                    each_timeout,
                    claude_payload,
                    each_project_dir,
                    default_cwd,
                )
                if outcome["decision"] == "deny":
                    return {
                        "injectSteps": [
                            {
                                "errorMessage": {
                                    "userMessage": outcome["reason"]
                                    or "Prompt blocked by hook."
                                }
                            }
                        ],
                        "terminationBehavior": "terminate",
                    }
                if outcome["context"]:
                    contexts.append(outcome["context"])
    return _inject_system_message(contexts)


def _dispatch_pre_tool_use(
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
    tool_cwd = str(tool_input.get("cwd") or default_cwd)
    claude_payload = _base_claude_payload(all_payload_fields, "PreToolUse", tool_cwd)
    claude_payload["tool_name"] = claude_name
    claude_payload["tool_input"] = tool_input
    candidates = (claude_name, raw_name) if raw_name != claude_name else (claude_name,)
    ask_reason = ""
    for each_settings_path, each_project_dir in all_sources:
        for each_command, each_timeout in _collect_commands(
            each_settings_path, "PreToolUse", candidates
        ):
            if any(
                each_skipped in each_command
                for each_skipped in ALL_ANTIGRAVITY_SKIPPED_PRE_TOOL_USE_HOOKS
            ):
                continue
            outcome = _run_hook_command(
                each_command,
                each_timeout,
                claude_payload,
                each_project_dir,
                tool_cwd,
            )
            if outcome["decision"] == "deny":
                return {
                    "decision": "deny",
                    "reason": outcome["reason"] or "Blocked by hook.",
                }
            if outcome["decision"] == "ask" and not ask_reason:
                ask_reason = outcome["reason"] or "Confirmation required by hook."
            if outcome["context"]:
                _append_advisory(conversation_id, outcome["context"])
    if ask_reason:
        return {"decision": "ask", "reason": ask_reason}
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
    tool_cwd = str(tool_input.get("cwd") or default_cwd)
    error_text = str(all_payload_fields.get("error", ""))
    claude_event = "PostToolUseFailure" if error_text else "PostToolUse"
    claude_payload = _base_claude_payload(all_payload_fields, claude_event, tool_cwd)
    claude_payload["tool_name"] = claude_name
    claude_payload["tool_input"] = tool_input
    if error_text:
        claude_payload["error"] = error_text
    candidates = (claude_name, raw_name) if raw_name != claude_name else (claude_name,)
    for each_settings_path, each_project_dir in all_sources:
        for each_command, each_timeout in _collect_commands(
            each_settings_path, claude_event, candidates
        ):
            outcome = _run_hook_command(
                each_command,
                each_timeout,
                claude_payload,
                each_project_dir,
                tool_cwd,
            )
            if outcome["context"]:
                _append_advisory(conversation_id, outcome["context"])
            if outcome["decision"] == "deny" and outcome["reason"]:
                _append_advisory(conversation_id, outcome["reason"])
    return {}


def _dispatch_stop(
    all_payload_fields: dict[str, object],
    all_sources: list[tuple[Path, Path | None]],
    default_cwd: str,
) -> dict[str, object]:
    if all_payload_fields.get("fullyIdle") is False:
        return {"decision": "allow"}
    claude_payload = _base_claude_payload(all_payload_fields, "Stop", default_cwd)
    execution_num = all_payload_fields.get("executionNum", 0)
    claude_payload["stop_hook_active"] = bool(
        isinstance(execution_num, int) and execution_num > 1
    )
    for each_settings_path, each_project_dir in all_sources:
        for each_command, each_timeout in _collect_commands(
            each_settings_path, "Stop", ()
        ):
            outcome = _run_hook_command(
                each_command,
                each_timeout,
                claude_payload,
                each_project_dir,
                default_cwd,
            )
            if outcome["decision"] == "deny":
                return {
                    "decision": "continue",
                    "reason": outcome["reason"] or "Stop blocked by hook.",
                }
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
            str(each_workspace_entry)
            for each_workspace_entry in raw_workspaces
            if isinstance(each_workspace_entry, str) and each_workspace_entry
        ]
        if isinstance(raw_workspaces, list)
        else []
    )
    default_cwd = workspace_paths[0] if workspace_paths else os.getcwd()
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
