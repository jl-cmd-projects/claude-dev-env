from __future__ import annotations

import json
from pathlib import Path

from . import adapter_support
from .config import constants
from .model import Diagnostic, Document


def hook_configuration_diagnostics(
    document: Document, repository_root: Path
) -> tuple[Diagnostic, ...]:
    """Check hook configuration for policy decision fields.

    Args:
        document: Current hook configuration text.
        repository_root: Request repository root for document-path resolution.

    Returns:
        Hook configuration diagnostics.
    """
    adapter_support._document_path(repository_root, document)
    if document.path.name != "hooks.json":
        return ()
    all_messages = _hook_configuration_messages(document.text, document.prior_text)
    return adapter_support._diagnostics_for_messages(
        document, "hook-configuration", all_messages
    )


def _parsed_configuration(
    configuration_text: str,
    invalid_json_message: str,
    invalid_object_message: str,
) -> dict[object, object]:
    try:
        parsed_configuration = json.loads(configuration_text)
    except json.JSONDecodeError as error:
        raise ValueError(invalid_json_message) from error
    if not isinstance(parsed_configuration, dict):
        raise TypeError(invalid_object_message)
    return parsed_configuration


def _action_boundary_strings(
    all_configuration_entries: dict[object, object],
) -> frozenset[str]:
    return frozenset(
        each_string
        for each_string in _registered_hook_strings(all_configuration_entries)
        if _contains_action_boundary_marker(each_string)
    )


def _hook_configuration_messages(
    configuration_text: str,
    prior_configuration_text: str | None,
) -> tuple[str, ...]:
    try:
        current_configuration = _parsed_configuration(
            configuration_text,
            "Hook configuration is not valid JSON",
            "Hook configuration must be an object",
        )
        all_current_action_boundary_strings = _action_boundary_strings(
            current_configuration
        )
        if prior_configuration_text is None:
            all_prior_action_boundary_strings: frozenset[str] = frozenset()
        else:
            prior_configuration = _parsed_configuration(
                prior_configuration_text,
                "Prior hook configuration is not valid JSON",
                "Prior hook configuration must be an object",
            )
            all_prior_action_boundary_strings = _action_boundary_strings(
                prior_configuration
            )
    except (TypeError, ValueError) as error:
        return (str(error),)
    if all_current_action_boundary_strings - all_prior_action_boundary_strings:
        return ("Hook configuration registers a deny, block, or ask policy path",)
    return ()


def _registered_hook_strings(
    all_configuration_entries: dict[object, object],
) -> tuple[str, ...]:
    all_registered_strings: list[str] = []
    for each_key, each_entry in all_configuration_entries.items():
        all_registered_strings.extend(
            _registered_strings_for_entry(each_key, each_entry)
        )
    return tuple(all_registered_strings)


def _registered_strings_for_entry(
    each_key: object, each_entry: object
) -> tuple[str, ...]:
    all_registered_strings: list[str] = []
    if each_key in constants.ALL_HOOK_REGISTRATION_KEYS and isinstance(each_entry, str):
        all_registered_strings.append(each_entry)
    if each_key in constants.ALL_DECISION_REGISTRATION_KEYS and isinstance(
        each_entry, str
    ):
        all_registered_strings.append(each_entry)
    all_registered_strings.extend(_registered_nested_strings(each_entry))
    return tuple(all_registered_strings)


def _registered_nested_strings(each_entry: object) -> tuple[str, ...]:
    if isinstance(each_entry, dict):
        return _registered_hook_strings(each_entry)
    if not isinstance(each_entry, list):
        return ()
    all_registered_strings: list[str] = []
    for each_nested_entry in each_entry:
        if isinstance(each_nested_entry, dict):
            all_registered_strings.extend(_registered_hook_strings(each_nested_entry))
    return tuple(all_registered_strings)


def _names_exempt_registration_path(registered_string: str) -> bool:
    """Return True when the registration names a chain that decides no policy.

    ::

        hooks/blocking/bash_pre_tool_use_dispatcher.py   -> exempt
        hooks/blocking/pr_lifecycle_skill_gate.py        -> exempt
        hooks/blocking/step_note_gate.py                 -> exempt
        hooks/blocking/edit_marker_gate.py               -> exempt
        hooks/blocking/issue_close_handoff_gate.py       -> exempt
        hooks/blocking/verify_before_acting.py           -> exempt
        hooks/blocking/session_title_format_gate.py      -> exempt
        hooks/blocking/task_subject_outcome_gate.py      -> exempt
        hooks/blocking/artifact_dark_mode_gate.py        -> exempt
        hooks/blocking/artifact_current_page_gate.py     -> exempt
        hooks/blocking/send_user_file_worktree_root_gate.py -> exempt
        hooks/blocking/sent_file_question_gate.py        -> exempt
        hooks/blocking/question_brief_gate.py            -> exempt
        hooks/blocking/final_reply_gate.py               -> exempt
        hooks/blocking/open_tasks_stop_gate.py           -> exempt
        hooks/blocking/auto_mode_refusal_stop_gate.py    -> exempt
        hooks/blocking/closing_question_round_gate.py    -> exempt
        hooks/blocking/resolve_thread_reply_gate.py      -> exempt
        hooks/blocking/turn_review_gate.py               -> exempt
        hooks/blocking/wakeup_cap_gate.py                -> exempt
        hooks/blocking/task_subject_length_gate.py       -> exempt
        hooks/blocking/handoff_packet_gate.py            -> exempt
        hooks/blocking/plain_language_post_gate.py       -> exempt
        hooks/blocking/some_new_blocker.py               -> flagged

    The Bash PreToolUse dispatcher sits under ``blocking/`` for layout reasons
    while its roster hosts one allow-and-rewrite hook. Its path segment reads as
    a policy boundary that the chain never carries.

    The pull request lifecycle gate denies a commit, push, pull request, or
    merge call once, until the session loads the ``pr-lifecycle`` skill. It
    decides when a rule set loads and no code or safety policy. It also denies
    a second open ``Follow-up to #N`` pull request for one parent, a delivery
    rule that names the open follow-up to extend.

    The step-note gate allows every call until the user runs ``/step-notes on``.
    It asks for a readable status line and decides no code or safety policy.

    The reply length gate caps the sentences in a chat reply to the user. It
    decides the shape of prose and no code or safety policy. The chat reply
    gate runs the same checks on a reply typed straight into the chat.

    The edit marker gate keeps strikethrough and edit notes out of an edited
    chat message. It decides the shape of prose and no code or safety policy.

    The verify-before-acting hook runs after a mutating call has finished. It
    asks the model to check a hedged claim, and the call it reads stays in place.

    The session title format gate denies a malformed title. It decides the
    shape of a title and no code or safety policy.

    The handoff packet gate denies a handoff that names a file only this
    machine holds without carrying its contents. It decides what a handoff
    must carry for its reader and no code or safety policy.

    The plain language post gate denies a chat reply, post, message edit or
    status checklist whose text holds a short form or another wording the
    shared reply check reports. It decides the wording the user reads and no
    code or safety policy.

    The task subject gate denies a task list subject that starts with a
    procedure step label or holds a code-formatted name. It decides the
    wording the user reads and no code or safety policy.

    The artifact page gate denies a page publish whose text is unreadable in
    dark mode. It decides how a page renders and no code or safety policy.

    The send user file gate denies a SendUserFile path outside the session's
    working directory, which the desktop file pane cannot open. It decides
    where a sent file sits and no code or safety policy.

    The sent file question gate denies a sent file or page that asks the
    user a question, so the question goes through the question tool. It
    decides where a question is asked and no code or safety policy.

    The question brief gate denies a question call when the chat text before
    it in the same turn is too long to read at a glance. It decides the shape
    of a brief and no code or safety policy.

    The open tasks Stop gate holds the end of a turn once when the turn worked
    on an ask and made no task list call. It decides when a turn may end and
    no code or safety policy.

    The auto mode refusal Stop gate holds the end of a turn while a refused
    step waits on the user's question or on its rule. It decides when a turn
    may end and no code or safety policy.

    The closing question round Stop gate holds the end of a turn when a
    session a person started wrote about an open item and sent no question
    card after it. It decides when a turn may end and no code or safety
    policy.

    The resolve reply gate denies a review thread resolve until a reply on the
    thread has posted. It decides the order of two review calls and no code or
    safety policy.

    The turn review Stop gate holds the end of a turn while a fresh review run
    reports a problem in the turn's edits. The review run reads the code and
    the agent fixes or answers each finding; the gate itself only decides when
    a turn may end.

    The wakeup cap gate shortens or denies a self-wakeup scheduled 60 minutes
    or more away, so the wake lands inside the prompt cache. It decides when a
    session wakes and no code or safety policy.

    The task subject length gate denies a task list item whose name is over 80
    characters. It decides the shape of a task subject and no code or safety
    policy.

    The artifact current page gate denies a page publish that draws one item
    more than once, or that would open a second link for a page with a
    recorded link. It decides what a published page shows and no code or
    safety policy.

    Args:
        registered_string: One command, path, script, or entrypoint string.
    """
    path_shaped_string = registered_string.lower().replace("\\", "/")
    return any(
        each_exempt_path in path_shaped_string
        for each_exempt_path in constants.ALL_ACTION_BOUNDARY_EXEMPT_REGISTRATION_PATHS
    )


def _contains_action_boundary_marker(registered_string: str) -> bool:
    if _names_exempt_registration_path(registered_string):
        return False
    normalized_string = registered_string.lower().replace("\\", "/")
    normalized_string = normalized_string.replace(".", "/").replace("-", "/")
    return any(
        each_segment in constants.ALL_ACTION_BOUNDARY_SEGMENTS
        or each_segment.startswith(constants.ALL_ACTION_BOUNDARY_PREFIXES)
        for each_segment in normalized_string.split("/")
        if each_segment
    )
