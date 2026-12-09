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

Every launch also names each Git marketplace of the home's ``config.toml`` a
local marketplace at the folder Codex already installed it in
(``marketplace_freeze_words``), so a session never upgrades a marketplace and
never force-reinstalls the plugin files the user-config digest reads. Codex
still installs a configured plugin whose version in that folder differs from
the one in ``plugins/cache``, so a run starts only when they match. The relay adds
these words on the brokered route, where only the broker knows the home.

Codex writes its per-request usage to a rollout file, not to the ``--json``
stream. The stream's ``thread.started`` event names the thread, and the
rollout is ``<home>/sessions/YYYY/MM/DD/rollout-<time>-<thread id>.jsonl``. The
home is the one the broker chose for the attempt, or ``CODEX_HOME`` (else
``~/.codex``) on the direct route.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import tomllib

from harness_launchers.config.constants import (
    ALL_CODEX_BROKER_RUN_WORDS,
    ALL_CODEX_EXEC_WORDS,
    ALL_CODEX_ITEM_EVENT_TYPES,
    ALL_CODEX_NON_TURN_ITEM_TYPES,
    ALL_CODEX_SANDBOX_WORDS,
    BROKER_ACCOUNT_DIGEST_FLAG,
    BROKER_COMMAND_SEPARATOR,
    BROKER_FINAL_DECISION_KEY,
    BROKER_HOME_KEY,
    CODEX_APPROVAL_OVERRIDE,
    CODEX_BARE_TOML_KEY_PATTERN,
    CODEX_CONFIG_ENCODING,
    CODEX_CONFIG_FILE_NAME,
    CODEX_CONFIG_FLAG,
    CODEX_EFFORT_OVERRIDE_TEMPLATE,
    CODEX_GIT_MARKETPLACE_SOURCE_TYPE,
    CODEX_HOME_VARIABLE,
    CODEX_IGNORE_USER_CONFIG_FLAG,
    CODEX_INSTALLED_MARKETPLACES_PATH,
    CODEX_LAST_MESSAGE_FLAG,
    CODEX_MARKETPLACE_LOCAL_OVERRIDE_TEMPLATE,
    CODEX_MARKETPLACE_ROOT_OVERRIDE_TEMPLATE,
    CODEX_MARKETPLACE_SOURCE_TYPE_KEY,
    CODEX_MARKETPLACES_TABLE_KEY,
    CODEX_MEMORY_OVERRIDE,
    CODEX_MODEL_FLAG,
    CODEX_ROLLOUT_GLOB_TEMPLATE,
    CODEX_SESSIONS_DIRECTORY_NAME,
    CODEX_STDIN_PROMPT_WORD,
    CODEX_THREAD_STARTED_TYPE,
    CODEX_WORKSPACE_FLAG,
    DECODE_ERROR_HANDLER,
    DEFAULT_CODEX_HOME_NAME,
    TEXT_ENCODING,
)
from harness_suites.suite import HarnessSuite, SuiteArm
from trial_support.config.suite_constants import CODEX_BROKER_PRODUCT
from trial_support.user_config import broker_account_home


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


def marketplace_freeze_words(home: Path) -> list[str]:
    """Return the overrides that keep Codex from syncing the home's Git marketplaces when a session starts.

    ::

        config.toml  [marketplaces.m] source_type = "git"
            ->  --config marketplaces.m.source_type=local
                --config marketplaces.m.source=<home>/.tmp/marketplaces/m

    Codex 0.174 upgrades every configured Git marketplace in the background
    when a session with plugins on starts. When the remote revision has moved,
    it clones the marketplace again and reinstalls every configured plugin from
    it into ``plugins/cache``, so the files the user-config digest reads change
    under a running suite. Codex never upgrades a local marketplace. These
    overrides name each Git marketplace local at the folder Codex already
    installed it in, so the same marketplace and the same plugins load and
    no upgrade or forced reinstall runs. Codex still installs a plugin whose
    version in that folder differs from the cache's. The overrides last one
    launch; ``config.toml`` stays as it is. Codex's curated plugin repository
    sync is a separate startup task that these overrides leave on.

    A marketplace whose name is not a bare TOML key, or whose installed folder
    is missing, gets no override: its key would name another table, or its
    source would name nothing. Codex may then sync it, and the run's drift
    check reports that.

    Args:
        home: The Codex home the launch runs under.

    Returns:
        Two ``--config`` pairs per Git marketplace, in name order, with the home
        made absolute; none when the home holds no readable ``config.toml`` or
        no Git marketplace.
    """
    try:
        all_config_fields = tomllib.loads((home / CODEX_CONFIG_FILE_NAME).read_bytes().decode(CODEX_CONFIG_ENCODING))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []
    all_marketplaces = all_config_fields.get(CODEX_MARKETPLACES_TABLE_KEY)
    if not isinstance(all_marketplaces, dict):
        return []
    all_freeze_words: list[str] = []
    for each_name, each_marketplace in sorted(all_marketplaces.items()):
        if not isinstance(each_marketplace, dict):
            continue
        if each_marketplace.get(CODEX_MARKETPLACE_SOURCE_TYPE_KEY) != CODEX_GIT_MARKETPLACE_SOURCE_TYPE:
            continue
        if not re.fullmatch(CODEX_BARE_TOML_KEY_PATTERN, each_name):
            continue
        installed_folder = home.absolute() / CODEX_INSTALLED_MARKETPLACES_PATH / each_name
        if not installed_folder.is_dir():
            continue
        installed_root = installed_folder.as_posix()
        all_freeze_words += [
            CODEX_CONFIG_FLAG,
            CODEX_MARKETPLACE_LOCAL_OVERRIDE_TEMPLATE.format(name=each_name),
            CODEX_CONFIG_FLAG,
            CODEX_MARKETPLACE_ROOT_OVERRIDE_TEMPLATE.format(name=each_name, root=installed_root),
        ]
    return all_freeze_words


def frozen_codex_command(all_command_words: list[str], home: Path) -> list[str]:
    """Return a ``codex exec`` command with the home's marketplace overrides just before ``exec``.

    ::

        ["codex", "exec", ...]                          ->  ["codex", "--config", "marketplaces.m.source_type=local", ..., "exec", ...]
        ["codex", "exec", "--ignore-user-config", ...]  ->  unchanged
        a command with no "exec" word                   ->  unchanged

    Codex applies a ``--config`` given before the subcommand to the subcommand.
    A command that drops the user's config file reads no marketplace from it,
    so it comes back unchanged: an override there would add a marketplace.

    Args:
        all_command_words: The words that start ``codex``, then ``exec`` and its options.
        home: The Codex home the command runs under.

    Returns:
        The command with the overrides before its first ``exec`` word.
    """
    exec_word = ALL_CODEX_EXEC_WORDS[0]
    if CODEX_IGNORE_USER_CONFIG_FLAG in all_command_words or exec_word not in all_command_words:
        return list(all_command_words)
    exec_position = all_command_words.index(exec_word)
    return [
        *all_command_words[:exec_position],
        *marketplace_freeze_words(home),
        *all_command_words[exec_position:],
    ]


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
    return broker_account_home(CODEX_BROKER_PRODUCT, account_digest, all_broker_words, default_codex_home())
