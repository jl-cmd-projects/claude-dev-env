"""Start one brokered ``claude -p`` day-to-day session for one arm and one task.

::

    trial_support.launcher.claude_words   claude -p --model M --effort E --max-turns N
                                          --output-format stream-json --verbose
                                          --setting-sources S (the arm's, else the suite's)
                                          --allowedTools Bash --permission-mode acceptEdits
    then this launcher's words            --agent A --settings <scratch>/settings.json
                                          [--agents <scratch>/agents.json]
                                          [--append-subagent-system-prompt-file <scratch>/...txt]
                                          arm extra_cli_arguments, last
    trial_support.launcher._broker_words  python <checkout>/packages/claude-dev-env/scripts/account_broker.py
                                          run --product claude --report <scratch>/broker-report.json
                                          [--account-digest D] -- <claude words>

The session's environment is this process's environment, then the
rules-index session environment (``CLAUDE_CODE_DISABLE_AUTO_MEMORY=1``, as the
Claude Code suite's launcher sets), then::

    CLAUDE_CODE_PROJECT_DIR_NAME           a name unique to the trial, so the broker's
                                           account home holds the transcripts at
                                           ``<CLAUDE_CONFIG_DIR>/projects/<name>/``
    CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE  a scratch file reading ``{"enabled": false}``,
                                           so neither the broker's launch profile nor the
                                           child's adapter hooks act
    the arm's ``env``                      last; the suite loader refuses any key above

Every per-trial file goes in the trial's scratch folder, which must sit outside
the workspace. The ``--settings`` file holds the arm's ``settings``. For an arm
with a settings delta it holds instead the account home's ``settings.json``
with the delta applied::

    account home                          the home of the pinned account in the broker's
                                          roster, the one the user config digest reads;
                                          no pinned account or no such home: refused
    remove_hooks                          every registration of the event whose command
                                          has a word that is the script, or ends with
                                          ``/`` and the script, after each backslash
                                          becomes ``/``
    remove_keys                           the top-level keys are left out
    set_keys                              each key overrides the user's value, except that
                                          two objects merge one level, the delta winning;
                                          a ``claudeMdExcludes`` pattern that starts with
                                          ``~/`` starts with ``**/`` and the home folder's
                                          path below its drive or root instead

A removal that matches no registration, a removed key the user's settings
lack, or a ``settings.json`` that is missing or not a JSON object refuses the
trial with ``DaytodayUserSettingsError``, so a changed user configuration never
runs another arm than the one pre-registered. The same input bytes always give
the same file.

The arm's agent files are copied into ``<workspace>/.claude/agents/`` and its
overlay files into ``<workspace>/.claude/``, each to its relative path; a
target that already exists refuses the trial. Their paths come back so the
runner can leave them out of its workspace checks. The prompt is the arm's
prefix and the task prompt, sent on stdin as UTF-8. Standard output goes to the stream file
and standard error to its own file. A session still running at the step's
wall timeout has its whole process tree ended, and its exit code is None.

The session id comes from the stream's last ``result`` line, else its
``system`` ``init`` line. The final message is the ``result`` line's text. The
account home is the broker report's ``final_decision.home``. When the report
names none and the trial is pinned to an account, it is that account's roster
home, read from the same broker.
"""

from __future__ import annotations

import contextlib
import json
import os
import shlex
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from harness_launchers.config.claude_daytoday_constants import (
    AGENT_FLAG,
    AGENTS_FILE_NAME,
    AGENTS_FLAG,
    APPEND_SUBAGENT_PROMPT_FILE_FLAG,
    BROKER_FINAL_DECISION_KEY,
    BROKER_HOME_KEY,
    BROKER_REPORT_FILE_NAME,
    BROKER_SCRIPT_RELATIVE_PATH,
    BROKER_WORD_COUNT,
    CLAUDE_BROKER_PRODUCT,
    CLAUDE_MD_EXCLUDES_KEY,
    COMMAND_PATH_SEPARATOR,
    DRY_RUN_ENVIRONMENT_SEPARATOR,
    DRY_RUN_LINE_SEPARATOR,
    DRY_RUN_LIST_SEPARATOR,
    GLOB_PATH_SEPARATOR,
    HOME_GLOB_LEAD,
    HOME_PATTERN_PREFIX,
    HOOK_COMMAND_KEY,
    HOOK_GROUP_HANDLERS_KEY,
    INIT_EVENT_SUBTYPE,
    LABEL_TIMEOUT,
    PROJECT_DIR_NAME_REPLACEMENT,
    PROJECT_DIR_NAME_SAFE_CHARACTERS,
    PROJECT_DIR_NAME_TEMPLATE,
    RESULT_EVENT_TYPE,
    SETTINGS_FILE_NAME,
    SETTINGS_FLAG,
    STDERR_FILE_NAME,
    STREAM_FILE_NAME,
    STREAM_RESULT_KEY,
    STREAM_SESSION_ID_KEY,
    STREAM_SUBTYPE_KEY,
    STREAM_TYPE_KEY,
    SUBAGENT_PROMPT_FILE_NAME,
    SYSTEM_EVENT_TYPE,
    UNATTENDED_OPT_IN_FILE_NAME,
    UNATTENDED_OPT_IN_OFF_TEXT,
    USER_SETTINGS_FILE_NAME,
    USER_SETTINGS_INDENT,
    WINDOWS_PATH_SEPARATOR,
    WORKSPACE_AGENTS_DIRECTORY,
    WORKSPACE_CLAUDE_DIRECTORY,
)
from harness_launchers.process import _process_tree_module, _write_input
from harness_suites.config.daytoday_suite_constants import (
    ALL_CANONICAL_JSON_SEPARATORS,
    PROJECT_DIR_NAME_VARIABLE,
    SETTINGS_HOOKS_KEY,
    TEXT_ENCODING,
    UNATTENDED_OPT_IN_FILE_VARIABLE,
)
from harness_suites.daytoday_suite import (
    DaytodayArm,
    DaytodayStep,
    HookRemoval,
    SettingsDelta,
)
from trial_support.definitions import TrialRunFatal
from trial_support.launcher import (
    LaunchRequest,
    _broker_words,
    _support_modules,
    claude_words,
)
from trial_support.user_config import broker_account_home


class DaytodayLaunchError(ValueError):
    """Refuse a trial whose files would land inside its workspace or over an existing file."""


class DaytodayUserSettingsError(TrialRunFatal):
    """Refuse a trial whose settings delta does not apply to the account home's ``settings.json``, so the run stops."""


@dataclass(frozen=True)
class DaytodayLaunchRequest:
    workspace: Path
    prompt: str
    arm: DaytodayArm
    step: DaytodayStep
    account_digest: str | None
    scratch_directory: Path
    checkout_path: Path
    project_dir_name: str | None = None


@dataclass(frozen=True)
class DaytodayTrialFiles:
    settings_path: Path
    agents_path: Path | None
    subagent_prompt_path: Path | None
    opt_in_path: Path
    stream_path: Path
    stderr_path: Path
    broker_report_path: Path


@dataclass(frozen=True)
class ArmSettings:
    settings_text: str
    is_from_user_settings: bool
    removed_hook_count: int
    kept_hook_count: int


@dataclass(frozen=True)
class DaytodayLaunch:
    exit_code: int | None
    stop_cause: str | None
    wall_seconds: float
    all_argv: tuple[str, ...]
    stream_path: Path
    stderr_path: Path
    broker_report_path: Path
    final_message: str | None
    session_id: str | None
    account_home: Path | None
    project_dir_name: str
    all_workspace_paths: tuple[Path, ...]
    all_scratch_paths: tuple[Path, ...]


def broker_script_path(checkout_path: Path) -> Path:
    """Return the account broker of a checkout.

    Args:
        checkout_path: The repository checkout the run uses.

    Returns:
        ``<checkout>/packages/claude-dev-env/scripts/account_broker.py``.
    """
    return checkout_path / BROKER_SCRIPT_RELATIVE_PATH


def trial_files(request: DaytodayLaunchRequest) -> DaytodayTrialFiles:
    """Return where each per-trial file goes, all in the scratch folder.

    Args:
        request: The trial's arm and scratch folder.

    Returns:
        The paths; the agents and subagent prompt paths are None when the arm
        sets neither.
    """
    scratch = request.scratch_directory
    return DaytodayTrialFiles(
        settings_path=scratch / SETTINGS_FILE_NAME,
        agents_path=scratch / AGENTS_FILE_NAME
        if _has_agents_json(request.arm)
        else None,
        subagent_prompt_path=(
            scratch / SUBAGENT_PROMPT_FILE_NAME
            if request.arm.append_subagent_system_prompt
            else None
        ),
        opt_in_path=scratch / UNATTENDED_OPT_IN_FILE_NAME,
        stream_path=scratch / STREAM_FILE_NAME,
        stderr_path=scratch / STDERR_FILE_NAME,
        broker_report_path=scratch / BROKER_REPORT_FILE_NAME,
    )


def _has_agents_json(arm: DaytodayArm) -> bool:
    return arm.agents_text != json.dumps({}, separators=ALL_CANONICAL_JSON_SEPARATORS)


def _command_words(command: str) -> list[str]:
    normalized = command.replace(WINDOWS_PATH_SEPARATOR, COMMAND_PATH_SEPARATOR)
    try:
        return shlex.split(normalized)
    except ValueError:
        return normalized.split()


def _runs_script(handler: object, script: str) -> bool:
    if not isinstance(handler, dict):
        return False
    command = handler.get(HOOK_COMMAND_KEY)
    if not isinstance(command, str):
        return False
    return any(
        each_word == script or each_word.endswith(COMMAND_PATH_SEPARATOR + script)
        for each_word in _command_words(command)
    )


def _handler_count(all_hooks: dict[str, object]) -> int:
    return sum(
        len(each_group.get(HOOK_GROUP_HANDLERS_KEY, []))
        for each_groups in all_hooks.values()
        if isinstance(each_groups, list)
        for each_group in each_groups
        if isinstance(each_group, dict)
        and isinstance(each_group.get(HOOK_GROUP_HANDLERS_KEY, []), list)
    )


def _kept_groups(
    all_groups: object, all_removals: list[HookRemoval], all_matched: set[HookRemoval]
) -> object:
    if not isinstance(all_groups, list) or not all_removals:
        return all_groups
    all_kept_groups: list[object] = []
    for each_group in all_groups:
        all_handlers = (
            each_group.get(HOOK_GROUP_HANDLERS_KEY)
            if isinstance(each_group, dict)
            else None
        )
        if not isinstance(each_group, dict) or not isinstance(all_handlers, list):
            all_kept_groups.append(each_group)
            continue
        all_kept_handlers = []
        for each_handler in all_handlers:
            all_hits = [
                each_removal
                for each_removal in all_removals
                if _runs_script(each_handler, each_removal.script)
            ]
            all_matched.update(all_hits)
            if not all_hits:
                all_kept_handlers.append(each_handler)
        if all_kept_handlers:
            all_kept_groups.append(
                {**each_group, HOOK_GROUP_HANDLERS_KEY: all_kept_handlers}
            )
    return all_kept_groups


def _set_key(all_settings: dict[str, object], key: str, value: object) -> None:
    prior = all_settings.get(key)
    if isinstance(prior, dict) and isinstance(value, dict):
        all_settings[key] = {**prior, **value}
    else:
        all_settings[key] = value


def home_patterns(setting_key: str, setting: object, home_folder: Path) -> object:
    """Return a set key's value with each ``~/`` exclusion pattern rooted at the home folder.

    Args:
        setting_key: The top-level settings key.
        setting: The delta's value for that key.
        home_folder: The folder ``~/`` stands for.

    Returns:
        The value unchanged, except that for ``claudeMdExcludes`` each pattern
        starting with ``~/`` starts with ``**/`` and the home folder's path
        below its drive or root, so the committed delta names no user folder.
    """
    if setting_key != CLAUDE_MD_EXCLUDES_KEY or not isinstance(setting, list):
        return setting
    home_glob = HOME_GLOB_LEAD + GLOB_PATH_SEPARATOR.join(home_folder.parts[1:])
    return [
        home_glob + GLOB_PATH_SEPARATOR + each_pattern.removeprefix(HOME_PATTERN_PREFIX)
        if isinstance(each_pattern, str)
        and each_pattern.startswith(HOME_PATTERN_PREFIX)
        else each_pattern
        for each_pattern in setting
    ]


def apply_settings_delta(
    all_user_settings: dict[str, object], delta: SettingsDelta, home_folder: Path
) -> tuple[dict[str, object], int, int]:
    """Apply a settings delta to a decoded user ``settings.json``.

    Args:
        all_user_settings: The decoded file; it is not changed.
        delta: The arm's delta.
        home_folder: The folder a ``~/`` exclusion pattern stands for.

    Returns:
        The settings with the named hook registrations and keys left out and
        the set keys applied, as the module docstring describes; the count of
        hook registrations removed; and the count kept.

    Raises:
        DaytodayUserSettingsError: A hook removal matches no registration, a
            removed key is missing, or ``hooks`` is not an object.
    """
    all_hooks = all_user_settings.get(SETTINGS_HOOKS_KEY, {})
    if not isinstance(all_hooks, dict):
        raise DaytodayUserSettingsError(
            f"{delta.relative_path}: the user's {SETTINGS_HOOKS_KEY} is not an object"
        )
    all_matched: set[HookRemoval] = set()
    all_kept_hooks: dict[str, object] = {}
    for each_event, each_groups in all_hooks.items():
        all_event_removals = [
            each_removal
            for each_removal in delta.all_hook_removals
            if each_removal.event == each_event
        ]
        kept = _kept_groups(each_groups, all_event_removals, all_matched)
        if kept != []:
            all_kept_hooks[each_event] = kept
    all_unmatched = [
        f"{each_removal.event} {each_removal.script}"
        for each_removal in delta.all_hook_removals
        if each_removal not in all_matched
    ]
    all_missing_keys = [
        each_key
        for each_key in delta.all_removed_keys
        if each_key not in all_user_settings
    ]
    if all_unmatched or all_missing_keys:
        raise DaytodayUserSettingsError(
            f"{delta.relative_path} does not apply to the user's settings.json:"
            f" hook removals matching nothing {all_unmatched}, removed keys missing {all_missing_keys};"
            " the user configuration changed, so this arm would run other settings than the pre-registered ones"
        )
    all_settings = {
        each_key: each_setting
        for each_key, each_setting in all_user_settings.items()
        if each_key not in delta.all_removed_keys and each_key != SETTINGS_HOOKS_KEY
    }
    for each_key, each_setting in json.loads(delta.set_keys_text).items():
        _set_key(
            all_settings, each_key, home_patterns(each_key, each_setting, home_folder)
        )
    if SETTINGS_HOOKS_KEY in all_user_settings:
        all_settings[SETTINGS_HOOKS_KEY] = all_kept_hooks
    before_count = _handler_count(all_hooks)
    kept_count = _handler_count(all_kept_hooks)
    return all_settings, before_count - kept_count, kept_count


def user_settings_home(request: DaytodayLaunchRequest) -> Path:
    """Return the account home whose ``settings.json`` a settings delta reads.

    Args:
        request: The trial's account digest and checkout.

    Returns:
        The home of the pinned account in the checkout broker's roster, the
        home ``live_claude_config_digest`` reads for the user config digest.

    Raises:
        DaytodayUserSettingsError: The trial pins no account, or the broker
            lists no single account with that digest.
    """
    if request.account_digest is None:
        raise DaytodayUserSettingsError(
            f"arm {request.arm.arm} builds its settings from the account home's settings.json;"
            " pass --account-digest so the launcher reads the home the broker will use"
        )
    account_home = broker_account_home(
        CLAUDE_BROKER_PRODUCT,
        request.account_digest,
        tuple(daytoday_argv(request)[:BROKER_WORD_COUNT]),
    )
    if account_home is None:
        raise DaytodayUserSettingsError(
            f"the broker lists no single account with digest {request.account_digest}"
        )
    return account_home


def _user_settings(settings_path: Path) -> dict[str, object]:
    try:
        decoded = json.loads(settings_path.read_text(encoding=TEXT_ENCODING))
    except (OSError, ValueError) as error:
        raise DaytodayUserSettingsError(
            f"the account home's {USER_SETTINGS_FILE_NAME} cannot be read as JSON ({type(error).__name__})"
        ) from error
    if not isinstance(decoded, dict):
        raise DaytodayUserSettingsError(
            f"the account home's {USER_SETTINGS_FILE_NAME} is not a JSON object"
        )
    return decoded


def arm_settings(request: DaytodayLaunchRequest) -> ArmSettings:
    """Return the text of the trial's ``--settings`` file.

    Args:
        request: The trial's arm, account digest and checkout.

    Returns:
        The arm's ``settings``; or, for an arm with a settings delta, the
        account home's ``settings.json`` with the delta applied, written as
        JSON with a 2-space indent and a final newline, with the hook
        registration counts.

    Raises:
        DaytodayUserSettingsError: The home cannot be found or read, or the
            delta does not apply.
    """
    delta = request.arm.settings_delta
    if delta is None:
        return ArmSettings(request.arm.settings_text + "\n", False, 0, 0)
    all_user_settings = _user_settings(
        user_settings_home(request) / USER_SETTINGS_FILE_NAME
    )
    all_settings, removed_count, kept_count = apply_settings_delta(
        all_user_settings, delta, Path.home()
    )
    settings_text = (
        json.dumps(all_settings, indent=USER_SETTINGS_INDENT, ensure_ascii=False) + "\n"
    )
    return ArmSettings(settings_text, True, removed_count, kept_count)


def _launcher_words(
    request: DaytodayLaunchRequest, files: DaytodayTrialFiles
) -> list[str]:
    all_words = [
        AGENT_FLAG,
        request.step.agent,
        SETTINGS_FLAG,
        str(files.settings_path),
    ]
    if files.agents_path is not None:
        all_words.extend([AGENTS_FLAG, str(files.agents_path)])
    if files.subagent_prompt_path is not None:
        all_words.extend(
            [APPEND_SUBAGENT_PROMPT_FILE_FLAG, str(files.subagent_prompt_path)]
        )
    return [*all_words, *request.arm.extra_cli_arguments]


def daytoday_claude_words(request: DaytodayLaunchRequest) -> list[str]:
    """Return the ``claude`` command for one trial, before the broker wraps it.

    Args:
        request: The trial's step, arm and scratch folder.

    Returns:
        The Claude Code suite's session words with the step's model, effort
        and turn cap, the arm's setting sources and the permission words, then
        ``--agent``, ``--settings``, the optional ``--agents`` and
        ``--append-subagent-system-prompt-file`` pairs, then the arm's extra words.
    """
    files = trial_files(request)
    session_request = LaunchRequest(
        workspace=request.workspace,
        prompt=request.prompt,
        model=request.step.model,
        reasoning_effort=request.step.reasoning_effort,
        extra_cli_arguments=tuple(_launcher_words(request, files)),
        setting_sources=request.arm.setting_sources,
        max_turns=request.step.max_turns,
        stream_path=files.stream_path,
        report_path=files.broker_report_path,
        timeout_seconds=request.step.timeout_seconds,
    )
    return claude_words(session_request)


def daytoday_argv(request: DaytodayLaunchRequest) -> list[str]:
    """Return the exact argv one trial starts: the checkout's broker around the claude words.

    Args:
        request: The trial's step, arm, account digest, scratch folder and checkout.

    Returns:
        ``[python, <broker>, "run", "--product", "claude", "--report", <report>,
        ("--account-digest", D,) "--", *claude words]``.
    """
    files = trial_files(request)
    return _broker_words(
        files.broker_report_path,
        daytoday_claude_words(request),
        request.account_digest,
        broker_script_path(request.checkout_path),
    )


def _session_environment() -> dict[str, str]:
    _, _, launch_constants = _support_modules()
    return dict(launch_constants.ALL_SESSION_ENVIRONMENT)


def launcher_environment(
    request: DaytodayLaunchRequest, project_dir_name: str
) -> dict[str, str]:
    """Return the variables this launcher adds for one trial, before this process's own.

    Args:
        request: The trial's arm and scratch folder.
        project_dir_name: The trial's project folder name.

    Returns:
        The session environment, the project folder name, the opt-in file
        that turns the unattended adapter off, then the arm's ``env``.
    """
    return {
        **_session_environment(),
        PROJECT_DIR_NAME_VARIABLE: project_dir_name,
        UNATTENDED_OPT_IN_FILE_VARIABLE: str(trial_files(request).opt_in_path),
        **dict(request.arm.all_environment),
    }


def _dry_run_settings_line(request: DaytodayLaunchRequest) -> str:
    delta = request.arm.settings_delta
    if delta is None:
        return "settings: the arm's settings only"
    if request.account_digest is None:
        return f"settings: account home settings.json with {delta.relative_path}; not read, pass --account-digest to read it"
    built = arm_settings(request)
    return (
        f"settings: account home settings.json with {delta.relative_path}:"
        f" {built.removed_hook_count} hook registrations removed, {built.kept_hook_count} kept"
    )


def _dry_run_overlay_line(arm: DaytodayArm) -> str:
    if arm.overlay_files is None:
        return "overlay files: none"
    all_names = [each.relative_target.as_posix() for each in arm.all_overlay_files]
    return f"overlay files: {arm.overlay_files} -> .claude/ {DRY_RUN_LIST_SEPARATOR.join(all_names)}"


def daytoday_dry_run_text(request: DaytodayLaunchRequest) -> str:
    """Return the dry-run lines for one trial: model, effort, argv, environment keys, setting sources, settings and overlay files.

    Args:
        request: The trial's step, arm, account digest, scratch folder and checkout.

    Returns:
        Seven lines of text, the argv as JSON. For an arm with a settings
        delta and a pinned account, the settings line counts the hook
        registrations the delta removes and keeps in the account home's
        ``settings.json``, which is read and never written.

    Raises:
        DaytodayUserSettingsError: The delta does not apply to that file.
    """
    all_keys = sorted(launcher_environment(request, project_dir_name_for(request)))
    return DRY_RUN_LINE_SEPARATOR.join(
        [
            f"model: {request.step.model}",
            f"effort: {request.step.reasoning_effort}",
            f"argv: {json.dumps(daytoday_argv(request))}",
            f"environment keys: {DRY_RUN_ENVIRONMENT_SEPARATOR.join(all_keys)}",
            f"setting sources: {request.arm.setting_sources}",
            _dry_run_settings_line(request),
            _dry_run_overlay_line(request.arm),
        ]
    )


def project_dir_name_for(request: DaytodayLaunchRequest) -> str:
    """Return the trial's project folder name: the request's, else a fresh one.

    Args:
        request: The trial's arm and optional project folder name.

    Returns:
        ``daytoday-<arm>-<32 hex digits>`` with every character outside letters,
        digits and ``-`` written as ``-``, unless the request names one.
    """
    if request.project_dir_name is not None:
        return request.project_dir_name
    raw_name = PROJECT_DIR_NAME_TEMPLATE.format(
        arm=request.arm.arm, nonce=uuid.uuid4().hex
    )
    return "".join(
        each_character
        if each_character in PROJECT_DIR_NAME_SAFE_CHARACTERS
        else PROJECT_DIR_NAME_REPLACEMENT
        for each_character in raw_name
    )


def _require_outside_workspace(request: DaytodayLaunchRequest) -> None:
    scratch = request.scratch_directory.resolve()
    workspace = request.workspace.resolve()
    if scratch == workspace or scratch.is_relative_to(workspace):
        raise DaytodayLaunchError(
            f"the scratch folder {request.scratch_directory} is inside the workspace"
        )


def _write_scratch_files(
    request: DaytodayLaunchRequest, files: DaytodayTrialFiles, settings_text: str
) -> tuple[Path, ...]:
    request.scratch_directory.mkdir(parents=True, exist_ok=True)
    all_texts = [
        (files.settings_path, settings_text),
        (files.opt_in_path, UNATTENDED_OPT_IN_OFF_TEXT),
    ]
    if files.agents_path is not None:
        all_texts.append((files.agents_path, request.arm.agents_text + "\n"))
    if files.subagent_prompt_path is not None:
        all_texts.append(
            (files.subagent_prompt_path, request.arm.append_subagent_system_prompt)
        )
    for each_path, each_text in all_texts:
        each_path.write_text(each_text, encoding=TEXT_ENCODING, newline="\n")
    return tuple(each_path for each_path, _ in all_texts)


def install_agent_files(request: DaytodayLaunchRequest) -> tuple[Path, ...]:
    """Copy the arm's agent files into ``<workspace>/.claude/agents/``.

    Args:
        request: The trial's workspace and arm.

    Returns:
        The paths written, empty when the arm has no agent files.

    Raises:
        DaytodayLaunchError: A target file already exists in the workspace.
    """
    target_directory = request.workspace / WORKSPACE_AGENTS_DIRECTORY
    all_targets = [
        (each_source, target_directory / each_source.name)
        for each_source in request.arm.all_agent_file_paths
    ]
    all_present = [
        str(each_target) for _, each_target in all_targets if each_target.exists()
    ]
    if all_present:
        raise DaytodayLaunchError(f"the workspace already holds {all_present}")
    if all_targets:
        target_directory.mkdir(parents=True, exist_ok=True)
    for each_source, each_target in all_targets:
        shutil.copyfile(each_source, each_target)
    return tuple(each_target for _, each_target in all_targets)


def install_overlay_files(request: DaytodayLaunchRequest) -> tuple[Path, ...]:
    """Copy the arm's overlay files into ``<workspace>/.claude/``, each to its relative path.

    Args:
        request: The trial's workspace and arm.

    Returns:
        The paths written, empty when the arm has no overlay.

    Raises:
        DaytodayLaunchError: A target file already exists in the workspace.
    """
    target_directory = request.workspace / WORKSPACE_CLAUDE_DIRECTORY
    all_targets = [
        (
            each_file.source_path,
            target_directory.joinpath(*each_file.relative_target.parts),
        )
        for each_file in request.arm.all_overlay_files
    ]
    all_present = [
        str(each_target) for _, each_target in all_targets if each_target.exists()
    ]
    if all_present:
        raise DaytodayLaunchError(f"the workspace already holds {all_present}")
    for each_source, each_target in all_targets:
        each_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(each_source, each_target)
    return tuple(each_target for _, each_target in all_targets)


def _run_until_timeout(
    all_argv: list[str],
    request: DaytodayLaunchRequest,
    all_environment: dict[str, str],
    files: DaytodayTrialFiles,
) -> tuple[int | None, float]:
    process_tree = _process_tree_module()
    started = time.monotonic()
    with (
        files.stream_path.open("wb") as stream_file,
        files.stderr_path.open("wb") as stderr_file,
    ):
        process = subprocess.Popen(
            all_argv,
            cwd=request.workspace,
            env=all_environment,
            stdin=subprocess.PIPE,
            stdout=stream_file,
            stderr=stderr_file,
            start_new_session=process_tree.should_start_new_session(),
        )
        input_bytes = (request.arm.prompt_prefix + request.prompt).encode(TEXT_ENCODING)
        threading.Thread(
            target=_write_input, args=(process, input_bytes), daemon=True
        ).start()
        try:
            exit_code: int | None = process.wait(timeout=request.step.timeout_seconds)
        except subprocess.TimeoutExpired:
            process_tree.kill_process_tree_by_identifier(process.pid)
            with contextlib.suppress(OSError):
                process.kill()
            process.wait()
            exit_code = None
    return exit_code, time.monotonic() - started


def _decoded_lines(stream_path: Path) -> list[dict[str, object]]:
    try:
        all_lines = (
            stream_path.read_bytes().decode(TEXT_ENCODING, "replace").splitlines()
        )
    except OSError:
        return []
    all_events: list[dict[str, object]] = []
    for each_line in all_lines:
        try:
            decoded = json.loads(each_line)
        except ValueError:
            continue
        if isinstance(decoded, dict):
            all_events.append(decoded)
    return all_events


def stream_session(stream_path: Path) -> tuple[str | None, str | None]:
    """Return the session id and final message a stream reports.

    Args:
        stream_path: The trial's stream file.

    Returns:
        The session id of the last ``result`` line, else of the last
        ``system`` ``init`` line, else None; and the last ``result`` line's
        text, else None.
    """
    init_session_id: str | None = None
    final_session_id: str | None = None
    final_message: str | None = None
    for each_event in _decoded_lines(stream_path):
        session_id = each_event.get(STREAM_SESSION_ID_KEY)
        session_text = (
            session_id if isinstance(session_id, str) and session_id else None
        )
        event_type = each_event.get(STREAM_TYPE_KEY)
        if (
            event_type == SYSTEM_EVENT_TYPE
            and each_event.get(STREAM_SUBTYPE_KEY) == INIT_EVENT_SUBTYPE
        ):
            init_session_id = session_text or init_session_id
        if event_type == RESULT_EVENT_TYPE:
            final_session_id = session_text or final_session_id
            final_text = each_event.get(STREAM_RESULT_KEY)
            final_message = final_text if isinstance(final_text, str) else final_message
    return final_session_id or init_session_id, final_message


def reported_account_home(report_path: Path) -> Path | None:
    """Return the account home the broker report's final decision names.

    Args:
        report_path: The broker report.

    Returns:
        ``final_decision.home``, or None when the report is missing, not JSON,
        or names no home.
    """
    try:
        all_report_fields = json.loads(report_path.read_text(encoding=TEXT_ENCODING))
    except (OSError, ValueError):
        return None
    if not isinstance(all_report_fields, dict):
        return None
    final_decision = all_report_fields.get(BROKER_FINAL_DECISION_KEY)
    chosen_home = (
        final_decision.get(BROKER_HOME_KEY)
        if isinstance(final_decision, dict)
        else None
    )
    return Path(chosen_home) if isinstance(chosen_home, str) and chosen_home else None


def _account_home(
    request: DaytodayLaunchRequest, report_path: Path, all_argv: list[str]
) -> Path | None:
    reported_home = reported_account_home(report_path)
    if reported_home is not None or request.account_digest is None:
        return reported_home
    return broker_account_home(
        CLAUDE_BROKER_PRODUCT,
        request.account_digest,
        tuple(all_argv[:BROKER_WORD_COUNT]),
    )


def launch_daytoday_trial(request: DaytodayLaunchRequest) -> DaytodayLaunch:
    """Write the trial's files, run its brokered session under the wall timeout, and read what it left.

    Args:
        request: The trial's workspace, prompt, arm, step, account digest,
            scratch folder, checkout and optional project folder name.

    Returns:
        The exit code (None on timeout), the stop cause, the wall-clock
        seconds, the argv, the stream, stderr and broker report paths, the
        final message, the session id, the account home, the project folder
        name, the agent and overlay files written into the workspace, and the
        scratch files written.

    Raises:
        DaytodayLaunchError: The scratch folder is inside the workspace, or an
            agent or overlay file would overwrite a workspace file.
        DaytodayUserSettingsError: The arm's settings delta does not apply.
        OSError: A file cannot be written, or the broker cannot start.
    """
    _require_outside_workspace(request)
    files = trial_files(request)
    settings = arm_settings(request)
    all_scratch_paths = _write_scratch_files(request, files, settings.settings_text)
    all_workspace_paths = (
        *install_agent_files(request),
        *install_overlay_files(request),
    )
    project_dir_name = project_dir_name_for(request)
    all_argv = daytoday_argv(request)
    all_environment = {**os.environ, **launcher_environment(request, project_dir_name)}
    exit_code, wall_seconds = _run_until_timeout(
        all_argv, request, all_environment, files
    )
    session_id, final_message = stream_session(files.stream_path)
    return DaytodayLaunch(
        exit_code=exit_code,
        stop_cause=LABEL_TIMEOUT if exit_code is None else None,
        wall_seconds=wall_seconds,
        all_argv=tuple(all_argv),
        stream_path=files.stream_path,
        stderr_path=files.stderr_path,
        broker_report_path=files.broker_report_path,
        final_message=final_message,
        session_id=session_id,
        account_home=_account_home(request, files.broker_report_path, all_argv),
        project_dir_name=project_dir_name,
        all_workspace_paths=all_workspace_paths,
        all_scratch_paths=all_scratch_paths,
    )
