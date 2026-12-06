"""Start one headless Claude Code session per trial through the repository's session support.

::

    session_eval_support.session.session_words   claude -p --model M --effort E --max-turns N
                                                 --output-format stream-json --verbose
    arms.json setting_sources                    --setting-sources S, or no flag when null
    trial_support.config ALL_PERMISSION_WORDS    --allowedTools Bash --permission-mode acceptEdits
    arms.json built_in_tools, mcp_servers        --tools ..., --mcp-config <file> --strict-mcp-config;
                                                 no words for a default arm (trial_support.treatments)
    arms.json extra_cli_arguments                appended last
    broker wrapper                               python <checkout>/packages/claude-dev-env/scripts/account_broker.py
                                                 run --product claude --report R -- ..., brokered only
    rules_eval_support.launch.launch_words       the resolved claude path when direct
    run_trials.py --account-digest D             --account-digest D before the broker's "--", brokered only
    meter_preflight_argv                         the same broker words around a no-op Python child
    session.run_until_timeout                    cwd = workspace, prompt on stdin as UTF-8, stream to a file

Baseline fidelity: the baseline arm sets ``setting_sources`` to null. The
session then loads the harness default sources. User-level settings, hooks,
instruction files, MCP servers and skills all load. That static prefix is what
the benchmark measures.

Broker fidelity: a brokered launch runs the account broker of this checkout,
``REPOSITORY_BROKER_SCRIPT``, so the broker that chooses each trial's account
is the code at the eval's commit, never a copy installed elsewhere that may
lag it. ``launch_argv``, ``meter_preflight_argv`` and ``session_launcher``
take another ``broker_script`` only from a test, through ``run_trials.main``.
Each provenance line records its ``broker_digest``. Each trial runs in a temporary copy of the fixture
outside any Git repository. The fixture holds no ``.claude`` directory,
``CLAUDE.md`` or ``.mcp.json``. So no project-level or local settings apply,
and this holds for every arm alike. The baseline arm adds no treatment
words, so its argv is the one recorded before the treatment dimensions existed.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.constants import (
    ACCOUNT_DIGEST_FLAG,
    ALL_BROKER_RUN_WORDS,
    ALL_NO_OP_CHILD_ARGUMENTS,
    ALL_PERMISSION_WORDS,
    BROKER_COMMAND_SEPARATOR,
    BROKER_REPORT_TEMPLATE,
    DECODE_ERROR_HANDLER,
    FLAG_WITH_VALUE_LENGTH,
    LAUNCH_CONSTANTS_MODULE_NAME,
    LAUNCH_MODULE_NAME,
    LAUNCH_SUPPORT_ROOT,
    PROMPT_ENCODING,
    REPOSITORY_BROKER_SCRIPT,
    SESSION_MODULE_NAME,
    SESSION_SUPPORT_ROOT,
    SETTING_SOURCES_FLAG,
    STREAM_FILE_TEMPLATE,
    VERSION_FLAG,
    VERSION_PROBE_TIMEOUT_SECONDS,
)
from trial_support.definitions import Arm, Task
from trial_support.platform_seam import resolve_claude
from trial_support.treatments import (
    mcp_config_path,
    treatment_words,
    write_empty_mcp_config,
)


@dataclass(frozen=True)
class LaunchRequest:
    workspace: Path
    prompt: str
    model: str
    reasoning_effort: str
    extra_cli_arguments: tuple[str, ...]
    setting_sources: str | None
    max_turns: int
    stream_path: Path
    report_path: Path
    timeout_seconds: int
    built_in_tools: tuple[str, ...] | None = None
    mcp_config_path: Path | None = None
    account_digest: str | None = None


@dataclass(frozen=True)
class LaunchOutcome:
    exit_code: int | None
    wall_seconds: float


Launcher = Callable[[LaunchRequest], LaunchOutcome]


def _support_modules() -> tuple[ModuleType, ModuleType, ModuleType]:
    for each_root in (SESSION_SUPPORT_ROOT, LAUNCH_SUPPORT_ROOT):
        if str(each_root) not in sys.path:
            sys.path.append(str(each_root))
    return (
        importlib.import_module(SESSION_MODULE_NAME),
        importlib.import_module(LAUNCH_MODULE_NAME),
        importlib.import_module(LAUNCH_CONSTANTS_MODULE_NAME),
    )


def arm_launch_request(
    arm: Arm,
    task: Task,
    trial_id: str,
    workspace: Path,
    run_directory: Path,
    timeout_seconds: int,
    account_digest: str | None = None,
) -> LaunchRequest:
    """Return one trial's launch request from its arm and task.

    Args:
        arm: The arm being run.
        task: The task being run.
        trial_id: The trial id.
        workspace: The trial's fixture copy.
        run_directory: The run directory for the stream, broker report and MCP config.
        timeout_seconds: The session's wall-clock limit.
        account_digest: The 12-hex-digit account the broker must use, or None to let it choose.

    Returns:
        The request, with the arm's prompt prefix before the task prompt.
    """
    return LaunchRequest(
        workspace=workspace,
        prompt=arm.prompt_prefix + task.prompt,
        model=arm.model,
        reasoning_effort=arm.reasoning_effort,
        extra_cli_arguments=arm.extra_cli_arguments,
        setting_sources=arm.setting_sources,
        max_turns=arm.max_turns,
        stream_path=run_directory
        / STREAM_FILE_TEMPLATE.format(arm=arm.arm, task_id=task.task_id, trial_id=trial_id),
        report_path=run_directory
        / BROKER_REPORT_TEMPLATE.format(arm=arm.arm, task_id=task.task_id, trial_id=trial_id),
        timeout_seconds=timeout_seconds,
        built_in_tools=arm.built_in_tools,
        mcp_config_path=mcp_config_path(arm, run_directory, task.task_id, trial_id),
        account_digest=account_digest,
    )


def claude_words(request: LaunchRequest) -> list[str]:
    """Return the ``claude`` command for one trial, before any broker wraps it.

    Args:
        request: The trial's model, effort, turn cap, setting sources, timeout
            and extra words.

    Returns:
        The session support words with the arm's turn cap, the arm's
        ``--setting-sources`` pair in place of the support default (left out
        when the arm's value is null), then the permission words, then the
        treatment words, then the arm's extra words. The prompt is not among
        them; it goes on stdin.
    """
    session, _, _ = _support_modules()
    settings = session.SessionSettings(request.model, request.reasoning_effort, request.max_turns, request.timeout_seconds)
    all_words = list(session.session_words(settings))
    flag_position = all_words.index(SETTING_SOURCES_FLAG)
    del all_words[flag_position : flag_position + FLAG_WITH_VALUE_LENGTH]
    if request.setting_sources is not None:
        all_words[flag_position:flag_position] = [SETTING_SOURCES_FLAG, request.setting_sources]
    all_treatment_words = treatment_words(request.built_in_tools, request.mcp_config_path)
    return [*all_words, *ALL_PERMISSION_WORDS, *all_treatment_words, *request.extra_cli_arguments]


def launch_argv(
    request: LaunchRequest,
    is_direct: bool,
    claude_path: str | None,
    broker_script: Path = REPOSITORY_BROKER_SCRIPT,
) -> list[str]:
    """Return the exact argv one trial starts.

    Args:
        request: The trial's settings and broker report path.
        is_direct: Whether to skip the account broker.
        claude_path: The resolved ``claude`` launcher, used first when direct.
        broker_script: The broker script a brokered launch starts, the
            checkout's broker unless a test passes its own.

    Returns:
        The broker command around the claude words, or the
        claude words starting with ``claude_path`` when direct. A brokered request with an
        ``account_digest`` adds ``--account-digest <digest>`` just before the
        broker's ``--``, so the broker runs only on that account and waits
        when that account has no room.
    """
    _, launch, _ = _support_modules()
    all_claude_words = claude_words(request)
    if is_direct and claude_path is not None:
        all_claude_words[0] = claude_path
    if is_direct:
        return launch.launch_words(request.report_path, all_claude_words, is_direct)
    return _broker_words(request.report_path, all_claude_words, request.account_digest, broker_script)


def _broker_words(
    report_path: Path, all_child_words: list[str], account_digest: str | None, broker_script: Path
) -> list[str]:
    all_pin_words = [ACCOUNT_DIGEST_FLAG, account_digest] if account_digest is not None else []
    return [
        sys.executable,
        str(broker_script),
        *ALL_BROKER_RUN_WORDS,
        str(report_path),
        *all_pin_words,
        BROKER_COMMAND_SEPARATOR,
        *all_child_words,
    ]


def meter_preflight_argv(
    report_path: Path, account_digest: str | None, broker_script: Path = REPOSITORY_BROKER_SCRIPT
) -> list[str]:
    """Return the broker command that reads the account's meter before any trial launches.

    ::

        [python, <checkout>/.../account_broker.py, "run", "--product", "claude", "--report", r,
         "--account-digest", D, "--", python, "-c", ""]

    Args:
        report_path: Where the broker writes its report.
        account_digest: The 12-hex-digit account the broker must use, or None to let it choose.
        broker_script: The broker script to start, the checkout's broker unless a test passes its own.

    Returns:
        The same broker words a trial's launch starts, pinned the same way,
        around a Python child that does nothing and exits 0. The broker reads
        the meter and chooses exactly as it does for a trial.
    """
    return _broker_words(report_path, [sys.executable, *ALL_NO_OP_CHILD_ARGUMENTS], account_digest, broker_script)


def session_launcher(is_direct: bool, broker_script: Path = REPOSITORY_BROKER_SCRIPT) -> Launcher:
    """Return the default launcher: brokered, or on the caller's account when direct.

    The session environment the rules-index eval sets, which turns off auto
    memory, is applied to this process so every session inherits it.

    Args:
        is_direct: Whether to skip the account broker.
        broker_script: The broker script a brokered launch starts, the
            checkout's broker unless a test passes its own through ``run_trials.main``.

    Returns:
        A launcher that runs one request and reports its exit code (None on
        timeout) and wall-clock seconds.
    """
    session, _, launch_constants = _support_modules()
    os.environ.update(launch_constants.ALL_SESSION_ENVIRONMENT)

    def launch_one(request: LaunchRequest) -> LaunchOutcome:
        """Run one session with its stream captured to ``request.stream_path``.

        Writes the trial's empty MCP config file first when the arm runs
        without MCP servers.

        Args:
            request: The trial's workspace, prompt, settings and file paths.

        Returns:
            The exit code, None on timeout, and the wall-clock seconds.
        """
        all_command_words = launch_argv(request, is_direct, resolve_claude() if is_direct else None, broker_script)
        write_empty_mcp_config(request.mcp_config_path)
        started = time.monotonic()
        with request.stream_path.open("wb") as stream_file:
            exit_code = session.run_until_timeout(
                all_command_words,
                request.workspace,
                stream_file,
                request.timeout_seconds,
                request.prompt.encode(PROMPT_ENCODING),
            )
        return LaunchOutcome(exit_code, time.monotonic() - started)

    return launch_one


def probe_claude_version() -> str | None:
    """Read the installed ``claude`` version.

    Returns:
        The ``claude --version`` text, or None when it cannot be read.
    """
    executable = resolve_claude()
    if executable is None:
        return None
    try:
        completed = subprocess.run(
            [executable, VERSION_FLAG],
            capture_output=True,
            encoding=TEXT_ENCODING,
            errors=DECODE_ERROR_HANDLER,
            timeout=VERSION_PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    version_text = completed.stdout.strip()
    return version_text if completed.returncode == 0 and version_text else None
