"""Read and validate the ``claude-daytoday`` suite: brokered ``claude -p`` sessions shaped like the user's day-to-day work.

::

    {"harness": "claude-daytoday",
     "ladder": [{"ladder_step": 1, "model": "claude-sonnet-5-5", "reasoning_effort": "medium"}],
     "max_turns": 200, "timeout_seconds": 3600,
     "setting_sources": "user,project,local", "agent": "dev-env-session",
     "trials_per_task_per_arm": 5, "parity_caveats": ["..."],
     "arms": [{"arm": "baseline", "hypothesis": "baseline",
               "env": {}, "settings": {}, "agents_json": {}, "agent_files": null,
               "prompt_prefix": "", "append_subagent_system_prompt": "",
               "extra_cli_arguments": []}]}

Every key above is required and no other key is accepted, at the suite level
and in each arm, except that an arm may also hold ``setting_sources``,
``settings_from_user_delta`` and ``overlay_files``. The ladder follows
``harness_suites/ladder.py``. The turn cap, wall timeout and main-thread agent
hold for every step and every arm, and the setting sources hold for every arm
that does not set its own, so a compared pair differs only in its arm.

An arm sets any of these levers::

    env                             a string map added to the session's environment
    settings                        an object the launcher writes to a file for ``--settings``
    agents_json                     agent definitions written to a file for ``--agents``, each
                                    an object with string ``description`` and ``prompt``
    agent_files                     null, or a folder name under ``harness_suites/daytoday_agents/``
                                    holding only ``.md`` agent files, copied into the workspace
    prompt_prefix                   text put before the task prompt
    append_subagent_system_prompt   text for ``--append-subagent-system-prompt-file``
    extra_cli_arguments             more ``claude`` words, appended last
    setting_sources                 optional; the arm's own ``--setting-sources``, checked as the
                                    suite value is; a lever only when it differs from the suite value
    settings_from_user_delta        optional; null, or ``<arm>/<file>.json`` under
                                    ``harness_suites/daytoday_arms/``: a delta the launcher applies to
                                    the account home's ``settings.json`` to write the ``--settings`` file
    overlay_files                   optional; null, or ``<arm>/<folder>`` under
                                    ``harness_suites/daytoday_arms/`` holding only ``.md`` files, in
                                    subfolders or not, copied into the workspace's ``.claude/``

A settings delta is strict JSON with exactly these keys::

    {"remove_hooks": [{"event": "PreToolUse", "script": "routing/a_hook.py"}],
     "remove_keys": ["statusLine"],
     "set_keys": {"enabledPlugins": {"helper@market": false}}}

``remove_hooks`` names each hook registration by its event and the script or
program its command runs, as a relative path whose parts each match
``[A-Za-z0-9][A-Za-z0-9._-]*``. ``remove_keys`` and ``set_keys`` name top-level
settings keys other than ``hooks``, and a ``set_keys`` ``env`` follows the
``env`` rules below.

The loader refuses::

    an env key outside ``[A-Z_][A-Z0-9_]*``, or one that moves transcripts, memory or the
    account (the Claude config directory, ``HOME``, ...), or one the launcher sets itself, in
    ``env`` or in ``settings.env``
    an extra word naming a flag the launcher sets (``-p``, ``--model``, ``--settings``, ...),
    alone or as ``--flag=value``
    an ``agent_files`` folder that is missing, empty, or holds anything but ``.md`` files
    a ``settings_from_user_delta`` or ``overlay_files`` path outside ``daytoday_arms/<arm>/``,
    missing, or of the wrong kind; an overlay that holds anything but ``.md`` files, or a
    symbolic link, or names an agent file the arm's ``agent_files`` also install; a delta
    that breaks its schema, names one removal twice, or both removes and sets a key
    an arm with a settings delta that keeps the ``user`` setting source, since user hooks
    would load beside the ``--settings`` file, or that also sets ``settings``
    not exactly one ``baseline`` arm, a baseline that sets any lever, a treatment arm that
    names the baseline hypothesis or sets no lever, two arms with one name ignoring case,
    or two arms that set the same levers

The suite carries ``suite_sha256``, the first 12 hex digits of the SHA-256 of
the file's bytes. It carries ``agent_files_sha256``, the first 12 hex digits of
the framed SHA-256 over every arm's agent files, each named ``<folder>/<file>``,
and overlay files, each named ``<arm>/<folder>/<relative path>``. It carries
``settings_delta_sha256``, the same digest over every arm's delta file, named
by its path. Each arm with agent files, overlay files or a delta carries the
same digest over its own.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from comparison_support.config.constants import MINIMUM_TRIALS_PER_TASK_PER_ARM
from harness_suites.config.constants import (
    ALL_HYPOTHESES,
    BASELINE_ARM,
    BASELINE_HYPOTHESIS,
)
from harness_suites.config.daytoday_suite_constants import (
    AGENT_FILE_NAME_SEPARATOR,
    AGENT_MARKDOWN_SUFFIX,
    ALL_AGENT_DEFINITION_TEXT_KEYS,
    ALL_CANONICAL_JSON_SEPARATORS,
    ALL_CLAUDE_CODE_REASONING_EFFORTS,
    ALL_DAYTODAY_ARM_KEYS,
    ALL_DAYTODAY_SUITE_KEYS,
    ALL_HOOK_REMOVAL_KEYS,
    ALL_LAUNCHER_SET_FLAGS,
    ALL_OPTIONAL_DAYTODAY_ARM_KEYS,
    ALL_REFUSED_ENVIRONMENT_KEYS,
    ALL_SETTING_SOURCE_NAMES,
    ALL_SETTINGS_DELTA_KEYS,
    ARM_FILE_PATH_SEPARATOR,
    ARM_FILE_SEGMENT_PATTERN,
    DAYTODAY_AGENTS_ROOT,
    DAYTODAY_ARMS_ROOT,
    DAYTODAY_DIGEST_LENGTH,
    DAYTODAY_HARNESS,
    DAYTODAY_SUITE_PATH,
    DELTA_REMOVE_HOOKS_KEY,
    DELTA_REMOVE_KEYS_KEY,
    DELTA_SET_KEYS_KEY,
    ENVIRONMENT_KEY_PATTERN,
    FLAG_PREFIX,
    FLAG_VALUE_SEPARATOR,
    HOOK_EVENT_KEY,
    HOOK_EVENT_PATTERN,
    HOOK_SCRIPT_KEY,
    MINIMUM_ARM_PATH_SEGMENTS,
    MINIMUM_MAX_TURNS,
    MINIMUM_TIMEOUT_SECONDS,
    OVERLAY_AGENTS_DIRECTORY,
    OVERLAY_FILES_KEY,
    OVERLAY_MARKDOWN_SUFFIX,
    SETTING_SOURCE_SEPARATOR,
    SETTING_SOURCES_KEY,
    SETTINGS_DELTA_FILE_SUFFIX,
    SETTINGS_ENVIRONMENT_KEY,
    SETTINGS_FROM_USER_DELTA_KEY,
    SETTINGS_HOOKS_KEY,
    SETTINGS_KEY_PATTERN,
    TEXT_ENCODING,
    USER_SETTING_SOURCE,
)
from harness_suites.fields import (
    SuiteRunFatal,
    identifier,
    positive_count,
    require_keys,
    text_list,
)
from harness_suites.ladder import LadderStep, parse_ladder, select_step
from harness_suites.suite import read_suite_document
from token_table_support.strict_json import decode_strict_json
from trial_support.provenance import framed_sha256


@dataclass(frozen=True)
class DaytodayStep:
    ladder_step: int
    model: str
    reasoning_effort: str
    max_turns: int
    timeout_seconds: int
    setting_sources: str
    agent: str


@dataclass(frozen=True)
class HookRemoval:
    event: str
    script: str


@dataclass(frozen=True)
class SettingsDelta:
    relative_path: str
    all_hook_removals: tuple[HookRemoval, ...]
    all_removed_keys: tuple[str, ...]
    set_keys_text: str
    sha256: str


@dataclass(frozen=True)
class OverlayFile:
    source_path: Path
    relative_target: PurePosixPath


@dataclass(frozen=True)
class DaytodayArm:
    arm: str
    hypothesis: str
    all_environment: tuple[tuple[str, str], ...]
    settings_text: str
    agents_text: str
    agent_files: str | None
    all_agent_file_paths: tuple[Path, ...]
    agent_files_sha256: str | None
    prompt_prefix: str
    append_subagent_system_prompt: str
    extra_cli_arguments: tuple[str, ...]
    setting_sources: str
    has_own_setting_sources: bool
    settings_delta: SettingsDelta | None
    overlay_files: str | None
    all_overlay_files: tuple[OverlayFile, ...]
    overlay_files_sha256: str | None

    def has_levers(self) -> bool:
        """Return whether the arm sets any lever.

        Returns:
            False when every lever is empty, as the baseline's are.
        """
        return bool(
            self.all_environment
            or self.settings_text != _canonical_json({})
            or self.agents_text != _canonical_json({})
            or self.agent_files is not None
            or self.prompt_prefix
            or self.append_subagent_system_prompt
            or self.extra_cli_arguments
            or self.has_own_setting_sources
            or self.settings_delta is not None
            or self.overlay_files is not None
        )

    def lever_key(self) -> tuple[object, ...]:
        """Return the arm's levers as one comparable value.

        Returns:
            Every lever, with the agent files, the settings delta and the
            overlay files named by their digests.
        """
        return (
            self.all_environment,
            self.settings_text,
            self.agents_text,
            self.agent_files_sha256,
            self.prompt_prefix,
            self.append_subagent_system_prompt,
            self.extra_cli_arguments,
            self.setting_sources,
            None if self.settings_delta is None else self.settings_delta.sha256,
            self.overlay_files_sha256,
        )


@dataclass(frozen=True)
class DaytodaySuite:
    harness: str
    step: DaytodayStep
    all_ladder_steps: tuple[LadderStep, ...]
    trials_per_task_per_arm: int
    parity_caveats: tuple[str, ...]
    arms: tuple[DaytodayArm, ...]
    suite_sha256: str
    agent_files_sha256: str
    settings_delta_sha256: str

    def arm_named(self, arm_name: str) -> DaytodayArm:
        """Return the arm with this name.

        Args:
            arm_name: The arm's name.

        Returns:
            The arm.

        Raises:
            SuiteRunFatal: The suite has no arm with that name.
        """
        for each_arm in self.arms:
            if each_arm.arm == arm_name:
                return each_arm
        raise SuiteRunFatal(f"{self.harness}: no arm named {arm_name!r}")


def _canonical_json(json_node: object) -> str:
    return json.dumps(
        json_node,
        sort_keys=True,
        separators=ALL_CANONICAL_JSON_SEPARATORS,
        ensure_ascii=False,
    )


def _short_sha256(all_named_inputs: list[tuple[str, bytes]]) -> str:
    return framed_sha256(sorted(all_named_inputs))[:DAYTODAY_DIGEST_LENGTH]


def _require_environment_key(candidate: object, location: str) -> str:
    if (
        not isinstance(candidate, str)
        or ENVIRONMENT_KEY_PATTERN.fullmatch(candidate) is None
    ):
        raise SuiteRunFatal(
            f"{location}: each key must match {ENVIRONMENT_KEY_PATTERN.pattern}, got {candidate!r}"
        )
    if candidate in ALL_REFUSED_ENVIRONMENT_KEYS:
        raise SuiteRunFatal(
            f"{location}: {candidate} moves transcripts, memory or the account, or the launcher sets it"
        )
    return candidate


def _parse_environment(candidate: object, location: str) -> tuple[tuple[str, str], ...]:
    if not isinstance(candidate, dict):
        raise SuiteRunFatal(f"{location}: must be an object of strings")
    all_pairs: list[tuple[str, str]] = []
    for each_key, each_setting in candidate.items():
        environment_key = _require_environment_key(each_key, location)
        if not isinstance(each_setting, str):
            raise SuiteRunFatal(f"{location}.{environment_key}: must be a string")
        all_pairs.append((environment_key, each_setting))
    return tuple(sorted(all_pairs))


def _parse_settings(candidate: object, location: str) -> str:
    if not isinstance(candidate, dict):
        raise SuiteRunFatal(f"{location}: must be an object")
    if SETTINGS_ENVIRONMENT_KEY in candidate:
        _parse_environment(
            candidate[SETTINGS_ENVIRONMENT_KEY],
            f"{location}.{SETTINGS_ENVIRONMENT_KEY}",
        )
    return _canonical_json(candidate)


def _parse_agents_json(candidate: object, location: str) -> str:
    if not isinstance(candidate, dict):
        raise SuiteRunFatal(f"{location}: must be an object of agent definitions")
    for each_name, each_definition in candidate.items():
        identifier(each_name, f"{location} key")
        is_definition = isinstance(each_definition, dict) and all(
            isinstance(each_definition.get(each_key), str)
            and each_definition.get(each_key)
            for each_key in ALL_AGENT_DEFINITION_TEXT_KEYS
        )
        if not is_definition:
            raise SuiteRunFatal(
                f"{location}.{each_name}: must be an object with nonempty strings {list(ALL_AGENT_DEFINITION_TEXT_KEYS)}"
            )
    return _canonical_json(candidate)


def _agent_file_paths(
    folder_name: str, agents_root: Path, location: str
) -> tuple[Path, ...]:
    folder = agents_root / folder_name
    if not folder.is_dir():
        raise SuiteRunFatal(
            f"{location}: no agent folder {folder_name!r} under {agents_root.name}"
        )
    all_entries = sorted(folder.iterdir(), key=lambda each_path: each_path.name)
    all_refused = [
        each_entry.name
        for each_entry in all_entries
        if not each_entry.is_file() or each_entry.suffix != AGENT_MARKDOWN_SUFFIX
    ]
    if all_refused or not all_entries:
        raise SuiteRunFatal(
            f"{location}: folder {folder_name!r} must hold one or more {AGENT_MARKDOWN_SUFFIX} files and nothing else, found {all_refused}"
        )
    return tuple(all_entries)


def _named_agent_files(
    folder_name: str, all_paths: tuple[Path, ...]
) -> list[tuple[str, bytes]]:
    return [
        (
            folder_name + AGENT_FILE_NAME_SEPARATOR + each_path.name,
            each_path.read_bytes(),
        )
        for each_path in all_paths
    ]


def _parse_agent_files(
    candidate: object, agents_root: Path, location: str
) -> tuple[str | None, tuple[Path, ...], str | None]:
    if candidate is None:
        return None, (), None
    folder_name = identifier(candidate, location)
    all_paths = _agent_file_paths(folder_name, agents_root, location)
    return (
        folder_name,
        all_paths,
        _short_sha256(_named_agent_files(folder_name, all_paths)),
    )


def _text(candidate: object, location: str) -> str:
    if not isinstance(candidate, str):
        raise SuiteRunFatal(f"{location}: must be a string")
    return candidate


def _parse_extra_words(candidate: object, location: str) -> tuple[str, ...]:
    all_words = text_list(candidate, location)
    for each_word in all_words:
        flag_name = each_word.split(FLAG_VALUE_SEPARATOR, 1)[0]
        if each_word.startswith(FLAG_PREFIX) and flag_name in ALL_LAUNCHER_SET_FLAGS:
            raise SuiteRunFatal(f"{location}: the launcher sets {flag_name} itself")
    return all_words


def _require_arm_keys(all_fields: object, location: str) -> dict[str, object]:
    if not isinstance(all_fields, dict) or not (
        ALL_DAYTODAY_ARM_KEYS
        <= set(all_fields)
        <= ALL_DAYTODAY_ARM_KEYS | ALL_OPTIONAL_DAYTODAY_ARM_KEYS
    ):
        raise SuiteRunFatal(
            f"{location}: must be an object with exactly the keys {sorted(ALL_DAYTODAY_ARM_KEYS)},"
            f" and optionally {sorted(ALL_OPTIONAL_DAYTODAY_ARM_KEYS)}"
        )
    return all_fields


def _path_segments(candidate: object) -> tuple[str, ...]:
    if not isinstance(candidate, str):
        return ()
    return tuple(candidate.split(ARM_FILE_PATH_SEPARATOR))


def _arm_path_segments(
    candidate: object, arm_name: str, location: str
) -> tuple[str, ...] | None:
    if candidate is None:
        return None
    all_segments = _path_segments(candidate)
    is_valid = (
        len(all_segments) >= MINIMUM_ARM_PATH_SEGMENTS
        and all_segments[0] == arm_name
        and all(
            ARM_FILE_SEGMENT_PATTERN.fullmatch(each_segment) is not None
            for each_segment in all_segments
        )
    )
    if not is_valid:
        raise SuiteRunFatal(
            f"{location}: must be null or a path {arm_name}/<name> under daytoday_arms,"
            f" each part matching {ARM_FILE_SEGMENT_PATTERN.pattern}, got {candidate!r}"
        )
    return all_segments


def _relative_script(candidate: object, location: str) -> str:
    all_segments = _path_segments(candidate)
    if not all_segments or any(
        ARM_FILE_SEGMENT_PATTERN.fullmatch(each_segment) is None
        for each_segment in all_segments
    ):
        raise SuiteRunFatal(
            f"{location}: must be a relative path whose parts match {ARM_FILE_SEGMENT_PATTERN.pattern}, got {candidate!r}"
        )
    return str(candidate)


def _parse_hook_removals(candidate: object, location: str) -> tuple[HookRemoval, ...]:
    if not isinstance(candidate, list):
        raise SuiteRunFatal(f"{location}: must be a list")
    all_removals: list[HookRemoval] = []
    for each_index, each_entry in enumerate(candidate):
        entry_location = f"{location}[{each_index}]"
        all_entry_fields = require_keys(
            each_entry, ALL_HOOK_REMOVAL_KEYS, entry_location
        )
        event = all_entry_fields[HOOK_EVENT_KEY]
        if not isinstance(event, str) or HOOK_EVENT_PATTERN.fullmatch(event) is None:
            raise SuiteRunFatal(
                f"{entry_location}.{HOOK_EVENT_KEY}: must match {HOOK_EVENT_PATTERN.pattern}, got {event!r}"
            )
        all_removals.append(
            HookRemoval(
                event=event,
                script=_relative_script(
                    all_entry_fields[HOOK_SCRIPT_KEY],
                    f"{entry_location}.{HOOK_SCRIPT_KEY}",
                ),
            )
        )
    if len(set(all_removals)) != len(all_removals):
        raise SuiteRunFatal(f"{location}: names one removal twice")
    return tuple(all_removals)


def _settings_key(candidate: object, location: str) -> str:
    if (
        not isinstance(candidate, str)
        or SETTINGS_KEY_PATTERN.fullmatch(candidate) is None
        or candidate == SETTINGS_HOOKS_KEY
    ):
        raise SuiteRunFatal(
            f"{location}: each key must match {SETTINGS_KEY_PATTERN.pattern} and not be"
            f" {SETTINGS_HOOKS_KEY!r}, which only {DELTA_REMOVE_HOOKS_KEY} changes, got {candidate!r}"
        )
    return candidate


def _parse_removed_keys(candidate: object, location: str) -> tuple[str, ...]:
    if not isinstance(candidate, list):
        raise SuiteRunFatal(f"{location}: must be a list")
    all_keys = tuple(_settings_key(each_key, location) for each_key in candidate)
    if len(set(all_keys)) != len(all_keys):
        raise SuiteRunFatal(f"{location}: names one key twice")
    return all_keys


def _parse_set_keys(candidate: object, location: str) -> str:
    if not isinstance(candidate, dict):
        raise SuiteRunFatal(f"{location}: must be an object")
    for each_key in candidate:
        _settings_key(each_key, location)
    if SETTINGS_ENVIRONMENT_KEY in candidate:
        _parse_environment(
            candidate[SETTINGS_ENVIRONMENT_KEY],
            f"{location}.{SETTINGS_ENVIRONMENT_KEY}",
        )
    return _canonical_json(candidate)


def _parse_settings_delta(
    candidate: object, arm_name: str, arms_root: Path, location: str
) -> SettingsDelta | None:
    all_segments = _arm_path_segments(candidate, arm_name, location)
    if all_segments is None:
        return None
    relative_path = ARM_FILE_PATH_SEPARATOR.join(all_segments)
    delta_path = arms_root.joinpath(*all_segments)
    if (
        not relative_path.endswith(SETTINGS_DELTA_FILE_SUFFIX)
        or delta_path.is_symlink()
        or not delta_path.is_file()
    ):
        raise SuiteRunFatal(
            f"{location}: no {SETTINGS_DELTA_FILE_SUFFIX} file {relative_path!r} under {arms_root.name}"
        )
    delta_bytes = delta_path.read_bytes()
    try:
        document = decode_strict_json(delta_bytes.decode(TEXT_ENCODING))
    except (UnicodeDecodeError, ValueError) as error:
        raise SuiteRunFatal(
            f"{location}: {relative_path} cannot be read as strict JSON ({error})"
        ) from error
    all_delta_fields = require_keys(document, ALL_SETTINGS_DELTA_KEYS, relative_path)
    all_removed_keys = _parse_removed_keys(
        all_delta_fields[DELTA_REMOVE_KEYS_KEY],
        f"{relative_path}.{DELTA_REMOVE_KEYS_KEY}",
    )
    set_keys_text = _parse_set_keys(
        all_delta_fields[DELTA_SET_KEYS_KEY], f"{relative_path}.{DELTA_SET_KEYS_KEY}"
    )
    all_both = set(all_removed_keys) & set(json.loads(set_keys_text))
    if all_both:
        raise SuiteRunFatal(
            f"{relative_path}: removes and sets the keys {sorted(all_both)}"
        )
    return SettingsDelta(
        relative_path=relative_path,
        all_hook_removals=_parse_hook_removals(
            all_delta_fields[DELTA_REMOVE_HOOKS_KEY],
            f"{relative_path}.{DELTA_REMOVE_HOOKS_KEY}",
        ),
        all_removed_keys=all_removed_keys,
        set_keys_text=set_keys_text,
        sha256=_short_sha256([(relative_path, delta_bytes)]),
    )


def _is_overlay_entry_refused(entry: Path, folder: Path) -> bool:
    if entry.is_symlink():
        return True
    if entry.is_dir():
        return False
    return (
        not entry.is_file()
        or entry.suffix != OVERLAY_MARKDOWN_SUFFIX
        or any(
            ARM_FILE_SEGMENT_PATTERN.fullmatch(each_part) is None
            for each_part in entry.relative_to(folder).parts
        )
    )


def _parse_overlay_files(
    candidate: object, arm_name: str, arms_root: Path, location: str
) -> tuple[str | None, tuple[OverlayFile, ...]]:
    all_segments = _arm_path_segments(candidate, arm_name, location)
    if all_segments is None:
        return None, ()
    folder_name = ARM_FILE_PATH_SEPARATOR.join(all_segments)
    folder = arms_root.joinpath(*all_segments)
    if folder.is_symlink() or not folder.is_dir():
        raise SuiteRunFatal(
            f"{location}: no overlay folder {folder_name!r} under {arms_root.name}"
        )
    all_entries = sorted(
        folder.rglob("*"),
        key=lambda each_entry: each_entry.relative_to(folder).as_posix(),
    )
    all_refused = [
        each_entry.relative_to(folder).as_posix()
        for each_entry in all_entries
        if _is_overlay_entry_refused(each_entry, folder)
    ]
    all_files = [
        OverlayFile(
            source_path=each_entry,
            relative_target=PurePosixPath(each_entry.relative_to(folder).as_posix()),
        )
        for each_entry in all_entries
        if each_entry.is_file() and not _is_overlay_entry_refused(each_entry, folder)
    ]
    if all_refused or not all_files:
        raise SuiteRunFatal(
            f"{location}: folder {folder_name!r} must hold one or more {OVERLAY_MARKDOWN_SUFFIX} files,"
            f" in subfolders or not, and nothing else, found {all_refused}"
        )
    return folder_name, tuple(all_files)


def _named_overlay_files(
    folder_name: str, all_files: tuple[OverlayFile, ...]
) -> list[tuple[str, bytes]]:
    return [
        (
            folder_name
            + ARM_FILE_PATH_SEPARATOR
            + each_file.relative_target.as_posix(),
            each_file.source_path.read_bytes(),
        )
        for each_file in all_files
    ]


def _require_no_agent_overlap(
    all_agent_file_paths: tuple[Path, ...],
    all_overlay_files: tuple[OverlayFile, ...],
    location: str,
) -> None:
    all_overlay_agents = {
        each_file.relative_target.name
        for each_file in all_overlay_files
        if each_file.relative_target.parent == PurePosixPath(OVERLAY_AGENTS_DIRECTORY)
    }
    all_shared = sorted(
        all_overlay_agents & {each_path.name for each_path in all_agent_file_paths}
    )
    if all_shared:
        raise SuiteRunFatal(
            f"{location}: the overlay and the agent files both install {all_shared}"
        )


def _arm_setting_sources(
    all_arm_fields: dict[str, object], suite_setting_sources: str, location: str
) -> str:
    if SETTING_SOURCES_KEY not in all_arm_fields:
        return suite_setting_sources
    return _parse_setting_sources(
        all_arm_fields[SETTING_SOURCES_KEY], f"{location}.{SETTING_SOURCES_KEY}"
    )


def _require_delta_sources(
    settings_delta: SettingsDelta | None,
    setting_sources: str,
    settings_text: str,
    location: str,
) -> None:
    if settings_delta is None:
        return
    if USER_SETTING_SOURCE in setting_sources.split(SETTING_SOURCE_SEPARATOR):
        raise SuiteRunFatal(
            f"{location}.{SETTINGS_FROM_USER_DELTA_KEY}: the arm's setting sources {setting_sources!r}"
            f" keep {USER_SETTING_SOURCE!r}, so the user's hooks would load beside the delta's --settings file"
        )
    if settings_text != _canonical_json({}):
        raise SuiteRunFatal(
            f"{location}: an arm with {SETTINGS_FROM_USER_DELTA_KEY} leaves settings empty"
        )


@dataclass(frozen=True)
class _ArmRoots:
    agents_root: Path
    arms_root: Path
    suite_setting_sources: str


def _arm_hypothesis(all_arm_fields: dict[str, object], location: str) -> str:
    hypothesis = all_arm_fields["hypothesis"]
    if hypothesis not in ALL_HYPOTHESES:
        raise SuiteRunFatal(
            f"{location}.hypothesis: must be one of {sorted(ALL_HYPOTHESES)}, got {hypothesis!r}"
        )
    return str(hypothesis)


def _overlay_files_sha256(
    overlay_files: str | None, all_overlay_files: tuple[OverlayFile, ...]
) -> str | None:
    if overlay_files is None:
        return None
    return _short_sha256(_named_overlay_files(overlay_files, all_overlay_files))


def _parse_arm(all_fields: object, roots: _ArmRoots, location: str) -> DaytodayArm:
    all_arm_fields = _require_arm_keys(all_fields, location)
    arm_name = identifier(all_arm_fields["arm"], f"{location}.arm")
    hypothesis = _arm_hypothesis(all_arm_fields, location)
    agent_files, all_agent_file_paths, agent_files_sha256 = _parse_agent_files(
        all_arm_fields["agent_files"], roots.agents_root, f"{location}.agent_files"
    )
    settings_text = _parse_settings(all_arm_fields["settings"], f"{location}.settings")
    setting_sources = _arm_setting_sources(
        all_arm_fields, roots.suite_setting_sources, location
    )
    settings_delta = _parse_settings_delta(
        all_arm_fields.get(SETTINGS_FROM_USER_DELTA_KEY),
        arm_name,
        roots.arms_root,
        f"{location}.{SETTINGS_FROM_USER_DELTA_KEY}",
    )
    _require_delta_sources(settings_delta, setting_sources, settings_text, location)
    overlay_files, all_overlay_files = _parse_overlay_files(
        all_arm_fields.get(OVERLAY_FILES_KEY),
        arm_name,
        roots.arms_root,
        f"{location}.{OVERLAY_FILES_KEY}",
    )
    _require_no_agent_overlap(all_agent_file_paths, all_overlay_files, location)
    return DaytodayArm(
        arm=arm_name,
        hypothesis=hypothesis,
        all_environment=_parse_environment(all_arm_fields["env"], f"{location}.env"),
        settings_text=settings_text,
        agents_text=_parse_agents_json(
            all_arm_fields["agents_json"], f"{location}.agents_json"
        ),
        agent_files=agent_files,
        all_agent_file_paths=all_agent_file_paths,
        agent_files_sha256=agent_files_sha256,
        prompt_prefix=_text(
            all_arm_fields["prompt_prefix"], f"{location}.prompt_prefix"
        ),
        append_subagent_system_prompt=_text(
            all_arm_fields["append_subagent_system_prompt"],
            f"{location}.append_subagent_system_prompt",
        ),
        extra_cli_arguments=_parse_extra_words(
            all_arm_fields["extra_cli_arguments"], f"{location}.extra_cli_arguments"
        ),
        setting_sources=setting_sources,
        has_own_setting_sources=setting_sources != roots.suite_setting_sources,
        settings_delta=settings_delta,
        overlay_files=overlay_files,
        all_overlay_files=all_overlay_files,
        overlay_files_sha256=_overlay_files_sha256(overlay_files, all_overlay_files),
    )


def _require_arm_set(all_arms: tuple[DaytodayArm, ...], location: str) -> None:
    all_folded_names = [each_arm.arm.casefold() for each_arm in all_arms]
    if len(set(all_folded_names)) != len(all_folded_names):
        raise SuiteRunFatal(f"{location}: two arms share a name, ignoring letter case")
    all_baselines = [each_arm for each_arm in all_arms if each_arm.arm == BASELINE_ARM]
    if len(all_baselines) != 1:
        raise SuiteRunFatal(f"{location}: needs exactly one {BASELINE_ARM!r} arm")
    baseline = all_baselines[0]
    if baseline.hypothesis != BASELINE_HYPOTHESIS or baseline.has_levers():
        raise SuiteRunFatal(
            f"{location}: the baseline arm names the {BASELINE_HYPOTHESIS!r} hypothesis and sets no lever"
        )
    for each_arm in all_arms:
        if each_arm is not baseline and (
            each_arm.hypothesis == BASELINE_HYPOTHESIS or not each_arm.has_levers()
        ):
            raise SuiteRunFatal(
                f"{location}: treatment arm {each_arm.arm!r} names its hypothesis and sets at least one lever"
            )
    if len({each_arm.lever_key() for each_arm in all_arms}) != len(all_arms):
        raise SuiteRunFatal(f"{location}: two arms set the same levers")


def _parse_setting_sources(candidate: object, location: str) -> str:
    if not isinstance(candidate, str):
        raise SuiteRunFatal(f"{location}: must be a string")
    all_names = candidate.split(SETTING_SOURCE_SEPARATOR)
    if not set(all_names) <= ALL_SETTING_SOURCE_NAMES or len(set(all_names)) != len(
        all_names
    ):
        raise SuiteRunFatal(
            f"{location}: must be distinct names from {sorted(ALL_SETTING_SOURCE_NAMES)} joined by {SETTING_SOURCE_SEPARATOR!r}, got {candidate!r}"
        )
    return candidate


def _all_agent_files_sha256(all_arms: tuple[DaytodayArm, ...]) -> str:
    all_named_inputs: dict[str, bytes] = {}
    for each_arm in all_arms:
        if each_arm.agent_files is not None:
            all_named_inputs.update(
                _named_agent_files(each_arm.agent_files, each_arm.all_agent_file_paths)
            )
        if each_arm.overlay_files is not None:
            all_named_inputs.update(
                _named_overlay_files(each_arm.overlay_files, each_arm.all_overlay_files)
            )
    return _short_sha256(list(all_named_inputs.items()))


def _all_settings_delta_sha256(
    all_arms: tuple[DaytodayArm, ...], arms_root: Path
) -> str:
    return _short_sha256(
        [
            (
                each_arm.settings_delta.relative_path,
                arms_root.joinpath(
                    *each_arm.settings_delta.relative_path.split(
                        ARM_FILE_PATH_SEPARATOR
                    )
                ).read_bytes(),
            )
            for each_arm in all_arms
            if each_arm.settings_delta is not None
        ]
    )


def _parse_arms(
    all_arm_entries: object, roots: _ArmRoots, location: str
) -> tuple[DaytodayArm, ...]:
    if not isinstance(all_arm_entries, list):
        raise SuiteRunFatal(f"{location}.arms: must be a list")
    all_arms = tuple(
        _parse_arm(each_entry, roots, f"{location}.arms[{each_index}]")
        for each_index, each_entry in enumerate(all_arm_entries)
    )
    _require_arm_set(all_arms, f"{location}.arms")
    return all_arms


def _parse_step(
    all_suite_fields: dict[str, object],
    selected_step: LadderStep,
    suite_setting_sources: str,
    location: str,
) -> DaytodayStep:
    return DaytodayStep(
        ladder_step=selected_step.ladder_step,
        model=selected_step.model,
        reasoning_effort=selected_step.reasoning_effort,
        max_turns=positive_count(
            all_suite_fields["max_turns"], f"{location}.max_turns", MINIMUM_MAX_TURNS
        ),
        timeout_seconds=positive_count(
            all_suite_fields["timeout_seconds"],
            f"{location}.timeout_seconds",
            MINIMUM_TIMEOUT_SECONDS,
        ),
        setting_sources=suite_setting_sources,
        agent=identifier(all_suite_fields["agent"], f"{location}.agent"),
    )


def parse_daytoday_suite(
    all_fields: object,
    location: str,
    ladder_step: int,
    suite_sha256: str,
    agents_root: Path = DAYTODAY_AGENTS_ROOT,
    arms_root: Path = DAYTODAY_ARMS_ROOT,
) -> DaytodaySuite:
    """Validate the decoded day-to-day suite and select one ladder step.

    Args:
        all_fields: The decoded JSON document.
        location: A name for failure messages, such as the file name.
        ladder_step: The ladder step the run uses.
        suite_sha256: The digest of the file's bytes, carried on the suite.
        agents_root: The folder that holds each arm's ``agent_files`` folder.
        arms_root: The folder that holds each arm's settings delta and overlay folder.

    Returns:
        The suite, with the step's model, effort and the shared run settings.

    Raises:
        SuiteRunFatal: Any rule in the module docstring is broken, or the
            ladder has no such step.
        OSError: An agent, overlay or delta file cannot be read.
    """
    all_suite_fields = require_keys(all_fields, ALL_DAYTODAY_SUITE_KEYS, location)
    if all_suite_fields["harness"] != DAYTODAY_HARNESS:
        raise SuiteRunFatal(f"{location}.harness: must be {DAYTODAY_HARNESS!r}")
    all_ladder_steps = parse_ladder(
        all_suite_fields["ladder"],
        f"{location}.ladder",
        ALL_CLAUDE_CODE_REASONING_EFFORTS,
        False,
    )
    selected_step = select_step(all_ladder_steps, ladder_step, f"{location}.ladder")
    suite_setting_sources = _parse_setting_sources(
        all_suite_fields["setting_sources"], f"{location}.setting_sources"
    )
    all_arms = _parse_arms(
        all_suite_fields["arms"],
        _ArmRoots(agents_root, arms_root, suite_setting_sources),
        location,
    )
    step = _parse_step(all_suite_fields, selected_step, suite_setting_sources, location)
    return DaytodaySuite(
        harness=DAYTODAY_HARNESS,
        step=step,
        all_ladder_steps=all_ladder_steps,
        trials_per_task_per_arm=positive_count(
            all_suite_fields["trials_per_task_per_arm"],
            f"{location}.trials_per_task_per_arm",
            MINIMUM_TRIALS_PER_TASK_PER_ARM,
        ),
        parity_caveats=text_list(
            all_suite_fields["parity_caveats"], f"{location}.parity_caveats"
        ),
        arms=all_arms,
        suite_sha256=suite_sha256,
        agent_files_sha256=_all_agent_files_sha256(all_arms),
        settings_delta_sha256=_all_settings_delta_sha256(all_arms, arms_root),
    )


def daytoday_suite_sha256(suite_path: Path) -> str:
    """Return the first 12 hex digits of the SHA-256 over the suite file's bytes.

    Args:
        suite_path: The suite file.

    Returns:
        The digest.

    Raises:
        SuiteRunFatal: The file cannot be read.
    """
    try:
        suite_bytes = suite_path.read_bytes()
    except OSError as error:
        raise SuiteRunFatal(f"{suite_path.name}: cannot be read ({error})") from error
    return hashlib.sha256(suite_bytes).hexdigest()[:DAYTODAY_DIGEST_LENGTH]


def load_daytoday_suite(
    suite_path: Path = DAYTODAY_SUITE_PATH,
    ladder_step: int = 1,
    agents_root: Path = DAYTODAY_AGENTS_ROOT,
    arms_root: Path = DAYTODAY_ARMS_ROOT,
) -> DaytodaySuite:
    """Read the day-to-day suite with the strict JSON decoder, validate it, and select one ladder step.

    Args:
        suite_path: The suite file, ``harness_suites/claude_daytoday.json``.
        ladder_step: The ladder step the run uses.
        agents_root: The folder that holds each arm's ``agent_files`` folder.
        arms_root: The folder that holds each arm's settings delta and overlay folder.

    Returns:
        The suite, with its file digest, agent-file digest and settings-delta digest.

    Raises:
        SuiteRunFatal: A file is unreadable, is not strict JSON, or breaks a rule.
    """
    suite_sha256 = daytoday_suite_sha256(suite_path)
    try:
        return parse_daytoday_suite(
            read_suite_document(suite_path),
            suite_path.name,
            ladder_step,
            suite_sha256,
            agents_root,
            arms_root,
        )
    except OSError as error:
        raise SuiteRunFatal(
            f"{suite_path.name}: an agent, overlay or delta file cannot be read ({error})"
        ) from error
