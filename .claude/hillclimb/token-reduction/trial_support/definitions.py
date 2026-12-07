"""Read and validate the arms file and the tasks file.

Both files decode through ``strict_json``. Every name follows the identifier
grammar the table builder enforces. Two task ids, or two ``(harness, arm)``
pairs, that differ only in letter case are refused, because they would share
one run file, lock file and records path on a case-insensitive filesystem.
The arms of one harness and one ladder step share one model and one reasoning
effort (requirement R6). An arm with no ``ladder_step`` is in no step::

    {"arms": [{"harness": "claude-code", "arm": "baseline", "model": "m",
               "reasoning_effort": "high", "extra_cli_arguments": [], "prompt_prefix": "",
               "setting_sources": null, "max_turns": 60,
               "built_in_tools": null, "mcp_servers": "default"}]}

::

    setting_sources: "project,local"   ->  --setting-sources project,local
    setting_sources: null              ->  no flag; the harness default applies
    max_turns: 60                      ->  --max-turns 60
    built_in_tools, mcp_servers        ->  optional; see trial_support.treatments
    ladder_step: 1                     ->  optional; the arm's name must end with -s1,
                                           and a name ending -s<step> needs it
    reference_arm: "lean-prefix-s1"    ->  optional; another arm of the same harness
                                           and ladder step that this arm is compared
                                           against; it changes no launch

Arms of one harness and one ladder step may differ in ``setting_sources``,
``built_in_tools`` and ``mcp_servers``. They share one model,
one reasoning effort (R6) and one ``max_turns``, so a turn-cap stop means the
same thing in every arm. ``extra_cli_arguments`` may not hold a flag the runner
sets itself, or one that changes tools, permissions, model, settings, system
prompt or session, alone or as ``--flag=value``::

    --allowedTools --allowed-tools --disallowedTools --disallowed-tools
    --permission-mode --dangerously-skip-permissions --tools --model
    --fallback-model --effort --max-turns --setting-sources --settings
    --output-format --system-prompt --append-system-prompt --resume --continue
    --mcp-config --strict-mcp-config --bare --restricted --safe-mode
    --agent --agents --plugin-dir --add-dir --disable-slash-commands

``tasks.json`` holds the task list and ``production_paths``, the workspace
trees an edit task's clean-room check takes from the session.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from grade_support.clean_room import require_production_paths
from grade_support.input_errors import GradeInputRunFatal
from token_table_support.config.constants import (
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json
from trial_support.config.arm_flag_constants import ALL_SESSION_SURFACE_FLAGS
from trial_support.config.constants import (
    ALL_ARM_KEYS,
    ALL_OPTIONAL_ARM_KEYS,
    ALL_RESERVED_ARM_FLAGS,
    ALL_TASK_KINDS,
    ALL_TASKS_FILE_KEYS,
    DEFAULT_MCP_SERVERS,
    FLAG_VALUE_SEPARATOR,
    PRODUCTION_PATHS_KEY,
    TASKS_LIST_KEY,
)
from trial_support.config.ladder_constants import (
    LADDER_EFFORT_KEY,
    LADDER_FILE_NAME,
    LADDER_MODEL_KEY,
    LADDER_STEP_KEY,
    LADDER_STEP_SUFFIX_PATTERN,
    REFERENCE_ARM_KEY,
)
from trial_support.ladder_file import (
    LadderFileRunFatal,
    ladder_step_entry,
    load_ladder_document,
)
from trial_support.treatments import (
    TreatmentRefused,
    parse_built_in_tools,
    parse_mcp_servers,
)


class TrialRunFatal(ValueError):
    """Refuse the whole run when an input file or the fixture cannot be trusted."""


class TrialItemBlocked(Exception):
    """Stop one trial without writing records or a manifest row; the run carries on."""

    def __init__(self, label: str, detail: str) -> None:
        super().__init__(f"{label}: {detail}")
        self.label = label
        self.detail = detail


@dataclass(frozen=True)
class Arm:
    harness: str
    arm: str
    model: str
    reasoning_effort: str
    extra_cli_arguments: tuple[str, ...]
    prompt_prefix: str
    setting_sources: str | None
    max_turns: int
    built_in_tools: tuple[str, ...] | None = None
    mcp_servers: str = DEFAULT_MCP_SERVERS
    ladder_step: int | None = None
    reference_arm: str | None = None


@dataclass(frozen=True)
class Task:
    task_id: str
    kind: str
    prompt: str
    all_fields: dict[str, object]


def _read_document(file_path: Path) -> object:
    try:
        return decode_strict_json(file_path.read_bytes().decode(TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise TrialRunFatal(f"{file_path.name}: cannot be read as JSON ({error})") from error


def _listed_entries(
    document: object, list_key: str, display_name: str, all_allowed_keys: frozenset[str]
) -> list[dict[str, object]]:
    is_framed = isinstance(document, dict) and list_key in document and set(document) <= all_allowed_keys
    if not is_framed or not isinstance(document[list_key], list):
        raise TrialRunFatal(
            f"{display_name}: must be an object with keys {sorted(all_allowed_keys)} and {list_key!r} holding a list"
        )
    all_entries = document[list_key]
    if not all_entries or not all(isinstance(each_entry, dict) for each_entry in all_entries):
        raise TrialRunFatal(f"{display_name}: {list_key} must be a nonempty list of objects")
    return all_entries


def _identifier(all_fields: dict[str, object], field_name: str, location: str) -> str:
    candidate = all_fields.get(field_name)
    if not isinstance(candidate, str) or IDENTIFIER_PATTERN.fullmatch(candidate) is None:
        raise TrialRunFatal(f"{location}: {field_name} must match {IDENTIFIER_RULE}, got {candidate!r}")
    return candidate


def _text(all_fields: dict[str, object], field_name: str, location: str, is_empty_allowed: bool) -> str:
    candidate = all_fields.get(field_name)
    if not isinstance(candidate, str) or (not candidate and not is_empty_allowed):
        raise TrialRunFatal(f"{location}: {field_name} must be a string{'' if is_empty_allowed else ' with text'}")
    return candidate


def _setting_sources(all_fields: dict[str, object], location: str) -> str | None:
    candidate = all_fields["setting_sources"]
    if candidate is not None and (not isinstance(candidate, str) or not candidate):
        raise TrialRunFatal(f"{location}: setting_sources must be null or a nonempty string, got {candidate!r}")
    return candidate


def _max_turns(all_fields: dict[str, object], location: str) -> int:
    candidate = all_fields["max_turns"]
    if isinstance(candidate, bool) or not isinstance(candidate, int) or candidate < 1:
        raise TrialRunFatal(f"{location}: max_turns must be a positive integer, got {candidate!r}")
    return candidate


def _is_reserved_flag(word: str) -> bool:
    return any(
        word == each_flag or word.startswith(each_flag + FLAG_VALUE_SEPARATOR)
        for each_flag in (*ALL_RESERVED_ARM_FLAGS, *ALL_SESSION_SURFACE_FLAGS)
    )


def _extra_arguments(all_fields: dict[str, object], location: str) -> tuple[str, ...]:
    all_extra = all_fields["extra_cli_arguments"]
    if not isinstance(all_extra, list) or not all(isinstance(each_word, str) and each_word for each_word in all_extra):
        raise TrialRunFatal(f"{location}: extra_cli_arguments must be a list of nonempty strings")
    all_reserved = [each_word for each_word in all_extra if _is_reserved_flag(each_word)]
    if all_reserved:
        raise TrialRunFatal(f"{location}: extra_cli_arguments may not set runner flags, got {all_reserved}")
    return tuple(all_extra)


def _ladder_step(all_fields: dict[str, object], location: str) -> int | None:
    arm_name = _identifier(all_fields, "arm", location)
    candidate = all_fields.get(LADDER_STEP_KEY)
    if candidate is not None and (isinstance(candidate, bool) or not isinstance(candidate, int) or candidate < 1):
        raise TrialRunFatal(f"{location}: {LADDER_STEP_KEY} must be a positive integer, got {candidate!r}")
    suffix_match = LADDER_STEP_SUFFIX_PATTERN.search(arm_name)
    suffix_step = int(suffix_match.group(1)) if suffix_match and suffix_match.end() == len(arm_name) else None
    if suffix_step != candidate:
        raise TrialRunFatal(
            f"{location}: arm {arm_name!r} has {LADDER_STEP_KEY} {candidate!r}; a ladder arm's name ends with"
            f" -s<step> equal to its {LADDER_STEP_KEY}, and any other arm has neither"
        )
    return candidate


def _reference_arm(all_fields: dict[str, object], location: str) -> str | None:
    if REFERENCE_ARM_KEY not in all_fields:
        return None
    return _identifier(all_fields, REFERENCE_ARM_KEY, location)


def _require_reference_arms(arms_path: Path, all_arms: list[Arm]) -> None:
    all_step_by_key = {(each_arm.harness, each_arm.arm): each_arm.ladder_step for each_arm in all_arms}
    for each_arm in all_arms:
        if each_arm.reference_arm is None:
            continue
        reference_key = (each_arm.harness, each_arm.reference_arm)
        is_other_arm = each_arm.reference_arm != each_arm.arm and reference_key in all_step_by_key
        if not is_other_arm or all_step_by_key[reference_key] != each_arm.ladder_step:
            raise TrialRunFatal(
                f"{arms_path.name}: arm {each_arm.arm!r} has {REFERENCE_ARM_KEY} {each_arm.reference_arm!r};"
                f" it must name another arm of its harness and ladder step"
            )


def _parse_arm(all_fields: dict[str, object], location: str) -> Arm:
    all_optional_keys = ALL_OPTIONAL_ARM_KEYS | {LADDER_STEP_KEY, REFERENCE_ARM_KEY}
    if not ALL_ARM_KEYS <= set(all_fields) <= ALL_ARM_KEYS | all_optional_keys:
        raise TrialRunFatal(
            f"{location}: keys must be {sorted(ALL_ARM_KEYS)} plus optional {sorted(all_optional_keys)},"
            f" got {sorted(all_fields)}"
        )
    try:
        built_in_tools = parse_built_in_tools(all_fields)
        mcp_servers = parse_mcp_servers(all_fields)
    except TreatmentRefused as error:
        raise TrialRunFatal(f"{location}: {error}") from error
    return Arm(
        harness=_identifier(all_fields, "harness", location),
        arm=_identifier(all_fields, "arm", location),
        model=_identifier(all_fields, "model", location),
        reasoning_effort=_identifier(all_fields, "reasoning_effort", location),
        extra_cli_arguments=_extra_arguments(all_fields, location),
        prompt_prefix=_text(all_fields, "prompt_prefix", location, is_empty_allowed=True),
        setting_sources=_setting_sources(all_fields, location),
        max_turns=_max_turns(all_fields, location),
        built_in_tools=built_in_tools,
        mcp_servers=mcp_servers,
        ladder_step=_ladder_step(all_fields, location),
        reference_arm=_reference_arm(all_fields, location),
    )


def _require_step_plan(arm: Arm, ladder_step: int, all_ladder_fields: dict[str, object] | None) -> None:
    entry = ladder_step_entry(all_ladder_fields, ladder_step, arm.harness)
    if (arm.model, arm.reasoning_effort) != (entry[LADDER_MODEL_KEY], entry[LADDER_EFFORT_KEY]):
        raise LadderFileRunFatal(
            f"arm {arm.arm} runs {arm.model} at {arm.reasoning_effort}; {LADDER_FILE_NAME}"
            f" step {ladder_step} names {entry[LADDER_MODEL_KEY]} at {entry[LADDER_EFFORT_KEY]}"
            f" for {arm.harness}"
        )


def _require_ladder_plan(arms_path: Path, all_arms: list[Arm]) -> None:
    all_ladder_arms = [(each_arm, each_arm.ladder_step) for each_arm in all_arms if each_arm.ladder_step is not None]
    if not all_ladder_arms:
        return
    try:
        all_ladder_fields = load_ladder_document(arms_path.parent)
        for each_arm, each_step in all_ladder_arms:
            _require_step_plan(each_arm, each_step, all_ladder_fields)
    except LadderFileRunFatal as error:
        raise TrialRunFatal(f"{arms_path.name}: {error}") from error


def load_arms(arms_path: Path) -> list[Arm]:
    """Read every arm and check that each harness and ladder step keeps one model and one effort.

    Args:
        arms_path: The ``arms.json`` file.

    Returns:
        The arms in file order.

    Raises:
        TrialRunFatal: The file is malformed, an arm's extra arguments set a
            runner flag, an arm of a harness repeats, two ``(harness, arm)``
            pairs differ only in letter case, an arm's ``ladder_step`` and
            ``-s<step>`` name suffix disagree, or two arms of one harness and
            one ladder step disagree on model, reasoning effort or ``max_turns``,
            or a ladder arm's model or reasoning effort differs from what
            ``ladder.json`` beside ``arms.json`` names for its step and
            harness, the file or that entry missing, or a ``reference_arm``
            names no other arm of the same harness and ladder step.
            Setting sources, built-in tools and MCP servers may differ
            between arms.
    """
    all_arms: list[Arm] = []
    arms_document = _read_document(arms_path)
    for each_position, each_fields in enumerate(_listed_entries(arms_document, "arms", arms_path.name, frozenset({"arms"}))):
        all_arms.append(_parse_arm(each_fields, f"{arms_path.name}: arms[{each_position}]"))
    first_arm_by_group: dict[tuple[str, int | None], Arm] = {}
    seen_key_by_folded: dict[tuple[str, str], tuple[str, str]] = {}
    for each_arm in all_arms:
        each_key = (each_arm.harness, each_arm.arm)
        folded_key = (each_arm.harness.casefold(), each_arm.arm.casefold())
        prior_key = seen_key_by_folded.get(folded_key)
        if prior_key == each_key:
            raise TrialRunFatal(f"{arms_path.name}: arm {each_arm.arm!r} of {each_arm.harness!r} is listed twice")
        if prior_key is not None:
            raise TrialRunFatal(
                f"{arms_path.name}: arm {each_arm.arm!r} of {each_arm.harness!r} differs only in letter case"
                f" from arm {prior_key[1]!r} of {prior_key[0]!r}"
            )
        seen_key_by_folded[folded_key] = each_key
        first_arm = first_arm_by_group.setdefault((each_arm.harness, each_arm.ladder_step), each_arm)
        if (first_arm.model, first_arm.reasoning_effort) != (each_arm.model, each_arm.reasoning_effort):
            raise TrialRunFatal(
                f"{arms_path.name}: arms {first_arm.arm!r} and {each_arm.arm!r} of {each_arm.harness!r}"
                f" ladder step {each_arm.ladder_step!r} must share one model and one reasoning_effort"
            )
        if first_arm.max_turns != each_arm.max_turns:
            raise TrialRunFatal(
                f"{arms_path.name}: arms {first_arm.arm!r} and {each_arm.arm!r} of {each_arm.harness!r}"
                f" ladder step {each_arm.ladder_step!r} must share one max_turns"
            )
    _require_ladder_plan(arms_path, all_arms)
    _require_reference_arms(arms_path, all_arms)
    return all_arms


def select_arm(all_arms: list[Arm], arm_name: str) -> Arm:
    """Return the one arm named on the command line.

    Args:
        all_arms: Arms from ``load_arms``.
        arm_name: The arm name to find.

    Returns:
        The single arm with that name.

    Raises:
        TrialRunFatal: No arm, or more than one harness's arm, has that name.
    """
    all_matches = [each_arm for each_arm in all_arms if each_arm.arm == arm_name]
    if len(all_matches) != 1:
        raise TrialRunFatal(f"arm {arm_name!r} must name exactly one arm, found {len(all_matches)}")
    return all_matches[0]


def load_tasks(tasks_path: Path) -> list[Task]:
    """Read every task with the fields the runner and grader need.

    Args:
        tasks_path: The ``tasks.json`` file.

    Returns:
        The tasks in file order, each keeping its full field map for the grader.

    Raises:
        TrialRunFatal: The file is malformed, a task lacks an id, kind or
            prompt, or two task ids are equal or differ only in letter case.
    """
    all_tasks: list[Task] = []
    tasks_document = _read_document(tasks_path)
    for each_position, each_fields in enumerate(
        _listed_entries(tasks_document, TASKS_LIST_KEY, tasks_path.name, ALL_TASKS_FILE_KEYS)
    ):
        location = f"{tasks_path.name}: tasks[{each_position}]"
        kind = each_fields.get("kind")
        if kind not in ALL_TASK_KINDS:
            raise TrialRunFatal(f"{location}: kind must be one of {sorted(ALL_TASK_KINDS)}, got {kind!r}")
        all_tasks.append(
            Task(
                task_id=_identifier(each_fields, "task_id", location),
                kind=str(kind),
                prompt=_text(each_fields, "prompt", location, is_empty_allowed=False),
                all_fields=dict(each_fields),
            )
        )
    all_task_ids = [each_task.task_id for each_task in all_tasks]
    if len(set(all_task_ids)) != len(all_task_ids):
        raise TrialRunFatal(f"{tasks_path.name}: task_id values must be unique")
    first_id_by_folded: dict[str, str] = {}
    for each_task_id in all_task_ids:
        prior_task_id = first_id_by_folded.setdefault(each_task_id.casefold(), each_task_id)
        if prior_task_id != each_task_id:
            raise TrialRunFatal(
                f"{tasks_path.name}: task_id {each_task_id!r} differs only in letter case from {prior_task_id!r}"
            )
    return all_tasks


def load_production_paths(tasks_path: Path) -> tuple[str, ...]:
    """Read the top-level ``production_paths`` of ``tasks.json``.

    Args:
        tasks_path: The ``tasks.json`` file.

    Returns:
        The relative paths whose workspace trees an edit task's check sees.

    Raises:
        TrialRunFatal: The file is unreadable, or the list is missing or holds
            a path that is absolute or has an empty, ``.`` or ``..`` segment.
    """
    tasks_document = _read_document(tasks_path)
    candidate = tasks_document.get(PRODUCTION_PATHS_KEY) if isinstance(tasks_document, dict) else None
    try:
        return require_production_paths(candidate)
    except GradeInputRunFatal as error:
        raise TrialRunFatal(f"{tasks_path.name}: {error}") from error
