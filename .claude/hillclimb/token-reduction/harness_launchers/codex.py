"""Build the ``codex exec`` command of one trial, count its turns, and find its rollout and final message.

::

    codex exec --json --skip-git-repo-check --cd <workspace> --model <suite model>
               --config model_reasoning_effort=<suite effort> --sandbox danger-full-access
               --config approval_policy=never --config features.memories=false
               --output-last-message <file> <arm extra words> -
    prompt                       on stdin, after the arm's prompt prefix
    brokered route               python <checkout>/packages/claude-dev-env/scripts/account_broker.py
                                 run --product codex --report R [--account-digest D] -- codex exec ...

Every arm pins the model, the effort, the sandbox, the approval policy and
memories off on the command line, so an arm that drops the user's config file
(``--ignore-user-config``) still runs the same model at the same effort with
the same permissions as the baseline. The overrides carry no quote marks.
``codex`` resolves to a ``.cmd`` file on Windows, and cmd.exe reads quote marks
itself, so the relay and the direct launch refuse an argument that holds one.
A value that is not valid TOML reaches Codex as a string.

Codex writes its per-request usage to a rollout file, not to the ``--json``
stream. The stream's ``thread.started`` event names the thread, and the
rollout is ``<home>/sessions/YYYY/MM/DD/rollout-<time>-<thread id>.jsonl``. The
home is the one the broker chose for the attempt, or ``CODEX_HOME`` (else
``~/.codex``) on the direct route.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

from harness_launchers.config.constants import (
    ACCOUNT_DIGEST_HEX_LENGTH,
    ALL_CODEX_BROKER_ACCOUNTS_WORDS,
    ALL_CODEX_BROKER_RUN_WORDS,
    ALL_CODEX_EXEC_WORDS,
    ALL_CODEX_ITEM_EVENT_TYPES,
    ALL_CODEX_NON_TURN_ITEM_TYPES,
    ALL_CODEX_SANDBOX_WORDS,
    BROKER_ACCOUNT_DIGEST_FLAG,
    BROKER_ACCOUNT_HOME_KEY,
    BROKER_ACCOUNT_NAME_KEY,
    BROKER_ACCOUNTS_KEY,
    BROKER_ACCOUNTS_TIMEOUT_SECONDS,
    BROKER_COMMAND_SEPARATOR,
    BROKER_FINAL_DECISION_KEY,
    BROKER_HOME_KEY,
    CODEX_APPROVAL_OVERRIDE,
    CODEX_CONFIG_FLAG,
    CODEX_EFFORT_OVERRIDE_TEMPLATE,
    CODEX_HOME_VARIABLE,
    CODEX_LAST_MESSAGE_FLAG,
    CODEX_MEMORY_OVERRIDE,
    CODEX_MODEL_FLAG,
    CODEX_ROLLOUT_GLOB_TEMPLATE,
    CODEX_SESSIONS_DIRECTORY_NAME,
    CODEX_STDIN_PROMPT_WORD,
    CODEX_THREAD_STARTED_TYPE,
    CODEX_WORKSPACE_FLAG,
    DECODE_ERROR_HANDLER,
    DEFAULT_CODEX_HOME_NAME,
    NO_ROSTER_ACCOUNT_NAME,
    TEXT_ENCODING,
)
from harness_suites.suite import HarnessSuite, SuiteArm


def codex_words(
    suite: HarnessSuite,
    arm: SuiteArm,
    workspace: Path,
    last_message_path: Path,
    all_executable_words: tuple[str, ...],
) -> list[str]:
    """Return the ``codex exec`` command of one trial, before any broker wraps it.

    Args:
        suite: The suite that fixes the model and effort.
        arm: The arm whose extra words come last before the stdin marker.
        workspace: The trial's fixture copy, Codex's working root.
        last_message_path: Where Codex writes the session's final message.
        all_executable_words: The words that start ``codex``: a name the broker
            resolves, or a resolved path.

    Returns:
        The words, ending with ``-`` so Codex reads the prompt from stdin.
    """
    return [
        *all_executable_words,
        *ALL_CODEX_EXEC_WORDS,
        CODEX_WORKSPACE_FLAG,
        str(workspace),
        CODEX_MODEL_FLAG,
        suite.model,
        CODEX_CONFIG_FLAG,
        CODEX_EFFORT_OVERRIDE_TEMPLATE.format(effort=suite.reasoning_effort),
        *ALL_CODEX_SANDBOX_WORDS,
        CODEX_CONFIG_FLAG,
        CODEX_APPROVAL_OVERRIDE,
        CODEX_CONFIG_FLAG,
        CODEX_MEMORY_OVERRIDE,
        CODEX_LAST_MESSAGE_FLAG,
        str(last_message_path),
        *arm.extra_cli_arguments,
        CODEX_STDIN_PROMPT_WORD,
    ]


def brokered_words(
    all_child_words: list[str],
    report_path: Path,
    account_digest: str | None,
    all_broker_words: tuple[str, ...],
) -> list[str]:
    """Wrap a Codex command in the account broker's ``run``.

    Args:
        all_child_words: The ``codex exec`` command.
        report_path: Where the broker writes its report.
        account_digest: The 12-hex-digit account to pin, or None to let the broker choose.
        all_broker_words: The interpreter and broker script, such as ``(python, account_broker.py)``.

    Returns:
        ``[*all_broker_words, "run", "--product", "codex", "--report", R, ("--account-digest", D), "--", *child]``.
    """
    all_pin_words = (
        [BROKER_ACCOUNT_DIGEST_FLAG, account_digest]
        if account_digest is not None
        else []
    )
    return [
        *all_broker_words,
        *ALL_CODEX_BROKER_RUN_WORDS,
        str(report_path),
        *all_pin_words,
        BROKER_COMMAND_SEPARATOR,
        *all_child_words,
    ]


def codex_turn_key(all_line_fields: dict[str, object]) -> str | None:
    """Return the turn key of one ``codex exec --json`` event, or None when it starts no turn.

    ::

        {"type": "item.started", "item": {"id": "item_3", "type": "command_execution"}}  ->  "item_3"
        {"type": "item.completed", "item": {"id": "item_3", "type": "command_execution"}}  ->  "item_3"
        {"type": "item.completed", "item": {"id": "item_4", "type": "agent_message"}}  ->  None

    A turn is one tool call: a command, a file change, an MCP or web call.

    Args:
        all_line_fields: One decoded stream line.

    Returns:
        The tool item's id, or None.
    """
    if all_line_fields.get("type") not in ALL_CODEX_ITEM_EVENT_TYPES:
        return None
    tool_entry = all_line_fields.get("item")
    if not isinstance(tool_entry, dict) or tool_entry.get("type") in ALL_CODEX_NON_TURN_ITEM_TYPES:
        return None
    entry_identity = tool_entry.get("id")
    return entry_identity if isinstance(entry_identity, str) else None


def codex_thread_identity(stream_path: Path) -> str | None:
    """Return the thread id the stream's last ``thread.started`` event names.

    A live file can hold two attempts after a broker retry. The last attempt is
    the one whose rollout the trial keeps.

    Args:
        stream_path: The captured ``codex exec --json`` stdout, or the relay's live file.

    Returns:
        The thread id, or None when the file is missing or holds no such event.
    """
    try:
        all_lines = stream_path.read_bytes().decode(TEXT_ENCODING, DECODE_ERROR_HANDLER).splitlines()
    except OSError:
        return None
    last_thread_identity = None
    for each_line in all_lines:
        try:
            all_line_fields = json.loads(each_line)
        except ValueError:
            continue
        if isinstance(all_line_fields, dict) and is_thread_start(all_line_fields):
            thread_identity = all_line_fields.get("thread_id")
            last_thread_identity = thread_identity if isinstance(thread_identity, str) and thread_identity else None
    return last_thread_identity


def codex_thread_count(stream_path: Path) -> int:
    """Return how many ``thread.started`` events a stream or live file holds.

    Args:
        stream_path: The captured stdout, or the relay's live file.

    Returns:
        The count, 0 when the file is missing.
    """
    try:
        all_lines = stream_path.read_bytes().decode(TEXT_ENCODING, DECODE_ERROR_HANDLER).splitlines()
    except OSError:
        return 0
    thread_count = 0
    for each_line in all_lines:
        try:
            all_line_fields = json.loads(each_line)
        except ValueError:
            continue
        if isinstance(all_line_fields, dict) and is_thread_start(all_line_fields):
            thread_count += 1
    return thread_count


def is_thread_start(all_line_fields: dict[str, object]) -> bool:
    """Report whether a ``codex exec --json`` event opens a session.

    Args:
        all_line_fields: One decoded stream line.

    Returns:
        True for a ``thread.started`` event.
    """
    return all_line_fields.get("type") == CODEX_THREAD_STARTED_TYPE


def codex_home(all_report_fields: dict[str, object] | None, recorded_home: str = "") -> Path:
    """Return the Codex home whose ``sessions`` folder holds the trial's rollout.

    ::

        report final_decision.home   ->  that home
        no report, relay recorded    ->  the home the relay ran under
        neither                      ->  CODEX_HOME when set and not blank, else ~/.codex

    Args:
        all_report_fields: The broker report of a brokered trial, or None on the direct route.
        recorded_home: The ``CODEX_HOME`` the relay recorded, or "" when it recorded none.

    Returns:
        The home.
    """
    if all_report_fields is not None:
        final_decision = all_report_fields.get(BROKER_FINAL_DECISION_KEY)
        chosen_home = final_decision.get(BROKER_HOME_KEY) if isinstance(final_decision, dict) else None
        if isinstance(chosen_home, str) and chosen_home:
            return Path(chosen_home)
    if recorded_home.strip():
        return Path(recorded_home.strip())
    return default_codex_home()


def default_codex_home() -> Path:
    """Return the Codex home a session uses when nothing names another.

    Returns:
        ``CODEX_HOME`` when it is set and not blank, else ``~/.codex``.
    """
    environment_home = os.environ.get(CODEX_HOME_VARIABLE, "").strip()
    return Path(environment_home) if environment_home else Path.home() / DEFAULT_CODEX_HOME_NAME


def find_rollout(home: Path, thread_identity: str) -> Path | None:
    """Return the one rollout file of a thread under a Codex home.

    Args:
        home: The Codex home.
        thread_identity: The thread id from ``thread.started``.

    Returns:
        The rollout path, or None when no file or more than one file matches.
    """
    sessions_directory = home / CODEX_SESSIONS_DIRECTORY_NAME
    if not sessions_directory.is_dir():
        return None
    all_matches = sorted(
        sessions_directory.rglob(
            CODEX_ROLLOUT_GLOB_TEMPLATE.format(thread_id=thread_identity)
        )
    )
    return all_matches[0] if len(all_matches) == 1 else None


def codex_final_message(last_message_path: Path) -> str:
    """Return the final message Codex wrote with ``--output-last-message``.

    Args:
        last_message_path: The file the command named.

    Returns:
        The file's UTF-8 text, or an empty string when it is missing or not UTF-8.
    """
    try:
        return last_message_path.read_bytes().decode(TEXT_ENCODING)
    except (OSError, UnicodeDecodeError):
        return ""


def _name_digest(account_name: str) -> str | None:
    try:
        name_bytes = account_name.encode(TEXT_ENCODING)
    except UnicodeEncodeError:
        return None
    return hashlib.sha256(name_bytes).hexdigest()[:ACCOUNT_DIGEST_HEX_LENGTH]


def codex_account_home(account_digest: str, all_broker_words: tuple[str, ...]) -> Path | None:
    """Return the Codex home of the roster account whose name has this digest.

    ::

        broker accounts --product codex  ->  {"accounts": [{"name": "a", "home": "C:/p/a", ...}, ...]}
        sha256("a")[:12] == account_digest  ->  Path("C:/p/a")

    Args:
        account_digest: The 12-hex-digit account digest the trials are pinned to.
        all_broker_words: The interpreter and broker script, such as ``(python, account_broker.py)``.

    Returns:
        The home; with no roster, the default Codex home (``CODEX_HOME``, else
        ``~/.codex``) when the digest names the broker's ``default`` account; None
        when the broker cannot list its accounts, or when no account or more than
        one account has that digest.
    """
    try:
        completed = subprocess.run(
            [*all_broker_words, *ALL_CODEX_BROKER_ACCOUNTS_WORDS],
            capture_output=True,
            timeout=BROKER_ACCOUNTS_TIMEOUT_SECONDS,
            check=False,
        )
        all_listed = json.loads(completed.stdout.decode(TEXT_ENCODING)).get(BROKER_ACCOUNTS_KEY)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError, ValueError, AttributeError):
        return None
    all_homes = [
        each_account.get(BROKER_ACCOUNT_HOME_KEY)
        for each_account in (all_listed if isinstance(all_listed, list) else [])
        if isinstance(each_account, dict)
        and isinstance(each_account.get(BROKER_ACCOUNT_NAME_KEY), str)
        and _name_digest(each_account[BROKER_ACCOUNT_NAME_KEY]) == account_digest
    ]
    if not all_listed and account_digest == _name_digest(NO_ROSTER_ACCOUNT_NAME):
        return default_codex_home()
    if len(all_homes) != 1 or not isinstance(all_homes[0], str):
        return None
    return Path(all_homes[0])
