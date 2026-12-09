"""Load the claude-daytoday tasks and return the pristine fixture their edit checks run on.

::

    harness_suites/claude_daytoday_tasks.json
        {"tasks": [...], "production_paths": ["harbor"]}
        answer task  {"task_id", "kind": "answer", "prompt", "accepted_answers": [...]}
        edit task    {"task_id", "kind": "edit", "prompt",
                      "check_command": ["python", "-m", "unittest", ..., "tests.<module>"]}

    harness_suites/daytoday_fixture/
        built by harness_suites.daytoday_fixture_build when absent, then held to
        DAYTODAY_FIXTURE_TREE_SHA256 by trial_support.fixture_tree.fixture_tree_hash

Every task entry is a ``grade.grade_trial`` task. The loader refuses a file
that is not strict JSON, has keys other than ``tasks`` and
``production_paths``, unusable production paths, an empty task list, an
entry that is not an object, a kind other than ``answer`` or ``edit``, a task
with a missing or extra key, an id outside the shared identifier grammar, an
empty prompt, an empty or non-string accepted answer, a check command that is
not ``python -m unittest`` naming a ``tests.`` module last, an id the grader's
oracle owns, or two ids equal when letter case is ignored.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from grade_support.clean_room import require_production_paths
from grade_support.config.oracle_domain import ALL_ORACLE_TASK_IDS
from grade_support.input_errors import GradeInputRunFatal
from harness_suites.config.daytoday_tasks_constants import (
    ACCEPTED_ANSWERS_FIELD,
    ALL_DAYTODAY_DOCUMENT_KEYS,
    ALL_DAYTODAY_KEYS_BY_KIND,
    ALL_UNITTEST_COMMAND_PREFIX,
    ANSWER_TASK_KIND,
    CHECK_COMMAND_FIELD,
    CHECK_MODULE_PREFIX,
    DAYTODAY_BUILD_PREFIX,
    DAYTODAY_FIXTURE_DIRECTORY_NAME,
    DAYTODAY_FIXTURE_TREE_SHA256,
    DAYTODAY_SUITE_DIRECTORY_NAME,
    DAYTODAY_TASKS_FILE_NAME,
    DAYTODAY_TEXT_ENCODING,
    KIND_FIELD,
    PRODUCTION_PATHS_LIST_KEY,
    PROMPT_FIELD,
    TASK_ID_FIELD,
    TASKS_LIST_KEY,
)
from harness_suites.daytoday_fixture_build import write_fixture_tree
from harness_suites.fields import SuiteRunFatal, identifier
from token_table_support.strict_json import decode_strict_json
from trial_support.definitions import TrialRunFatal
from trial_support.fixture_tree import fixture_tree_hash
from trial_support.platform_seam import remove_tree


@dataclass(frozen=True)
class DaytodayTaskSet:
    all_tasks: tuple[dict[str, object], ...]
    all_production_paths: tuple[str, ...]
    tasks_sha256: str


def daytoday_tasks_path(eval_root: Path) -> Path:
    """Return the task file below an eval root.

    Args:
        eval_root: The eval root.

    Returns:
        ``harness_suites/claude_daytoday_tasks.json`` under it.
    """
    return eval_root / DAYTODAY_SUITE_DIRECTORY_NAME / DAYTODAY_TASKS_FILE_NAME


def _require_text_list(candidate: object, location: str) -> list[str]:
    if not isinstance(candidate, list) or not candidate:
        raise SuiteRunFatal(
            f"{location}: must be a non-empty list of non-empty strings"
        )
    all_texts = [
        each_entry
        for each_entry in candidate
        if isinstance(each_entry, str) and each_entry.strip()
    ]
    if len(all_texts) != len(candidate):
        raise SuiteRunFatal(
            f"{location}: must be a non-empty list of non-empty strings"
        )
    return all_texts


def _require_check_command(candidate: object, location: str) -> None:
    all_arguments = _require_text_list(candidate, location)
    prefix_length = len(ALL_UNITTEST_COMMAND_PREFIX)
    has_prefix = tuple(all_arguments[:prefix_length]) == ALL_UNITTEST_COMMAND_PREFIX
    names_check_module = len(all_arguments) > prefix_length and all_arguments[
        -1
    ].startswith(CHECK_MODULE_PREFIX)
    if not has_prefix or not names_check_module:
        raise SuiteRunFatal(
            f"{location}: must start with {list(ALL_UNITTEST_COMMAND_PREFIX)} "
            f"and name a {CHECK_MODULE_PREFIX}<module> last, got {all_arguments!r}"
        )


def _parse_task(candidate: object, location: str) -> dict[str, object]:
    if not isinstance(candidate, dict):
        raise SuiteRunFatal(f"{location}: must be an object")
    kind = candidate.get(KIND_FIELD)
    if kind not in ALL_DAYTODAY_KEYS_BY_KIND:
        raise SuiteRunFatal(
            f"{location}.{KIND_FIELD}: must be one of {sorted(ALL_DAYTODAY_KEYS_BY_KIND)}, got {kind!r}"
        )
    all_expected_keys = ALL_DAYTODAY_KEYS_BY_KIND[str(kind)]
    if set(candidate) != all_expected_keys:
        raise SuiteRunFatal(
            f"{location}: a {kind} task has exactly the keys {sorted(all_expected_keys)}, got {sorted(candidate)}"
        )
    task_id = identifier(candidate[TASK_ID_FIELD], f"{location}.{TASK_ID_FIELD}")
    if task_id in ALL_ORACLE_TASK_IDS:
        raise SuiteRunFatal(
            f"{location}.{TASK_ID_FIELD}: {task_id!r} is an oracle task of the shared grader"
        )
    prompt = candidate[PROMPT_FIELD]
    if not isinstance(prompt, str) or not prompt.strip():
        raise SuiteRunFatal(f"{location}.{PROMPT_FIELD}: must be a non-empty string")
    if kind == ANSWER_TASK_KIND:
        _require_text_list(
            candidate[ACCEPTED_ANSWERS_FIELD], f"{location}.{ACCEPTED_ANSWERS_FIELD}"
        )
    else:
        _require_check_command(
            candidate[CHECK_COMMAND_FIELD], f"{location}.{CHECK_COMMAND_FIELD}"
        )
    return dict(candidate)


def _require_distinct_ids(
    all_tasks: tuple[dict[str, object], ...], location: str
) -> None:
    first_id_by_folded: dict[str, str] = {}
    for each_task in all_tasks:
        task_id = str(each_task[TASK_ID_FIELD])
        folded_id = task_id.casefold()
        if folded_id in first_id_by_folded:
            raise SuiteRunFatal(
                f"{location}: task_id {task_id!r} repeats "
                f"{first_id_by_folded[folded_id]!r}, ignoring letter case"
            )
        first_id_by_folded[folded_id] = task_id


def parse_daytoday_tasks(document_bytes: bytes, location: str) -> DaytodayTaskSet:
    """Validate the bytes of a daytoday task file.

    Args:
        document_bytes: The file's bytes.
        location: A name for failure messages, such as the file name.

    Returns:
        The tasks in file order, the production paths and the SHA-256 of the bytes.

    Raises:
        SuiteRunFatal: Any rule in the module docstring is broken.
    """
    try:
        document = decode_strict_json(document_bytes.decode(DAYTODAY_TEXT_ENCODING))
    except (UnicodeDecodeError, ValueError) as error:
        raise SuiteRunFatal(
            f"{location}: cannot be read as strict JSON ({error})"
        ) from error
    if not isinstance(document, dict) or set(document) != ALL_DAYTODAY_DOCUMENT_KEYS:
        raise SuiteRunFatal(
            f"{location}: must be an object with exactly the keys {sorted(ALL_DAYTODAY_DOCUMENT_KEYS)}"
        )
    try:
        all_production_paths = require_production_paths(
            document[PRODUCTION_PATHS_LIST_KEY]
        )
    except GradeInputRunFatal as error:
        raise SuiteRunFatal(f"{location}: {error}") from error
    all_entries = document[TASKS_LIST_KEY]
    if not isinstance(all_entries, list) or not all_entries:
        raise SuiteRunFatal(f"{location}.{TASKS_LIST_KEY}: must be a non-empty list")
    all_tasks = tuple(
        _parse_task(each_entry, f"{location}.{TASKS_LIST_KEY}[{each_index}]")
        for each_index, each_entry in enumerate(all_entries)
    )
    _require_distinct_ids(all_tasks, location)
    return DaytodayTaskSet(
        all_tasks=all_tasks,
        all_production_paths=all_production_paths,
        tasks_sha256=hashlib.sha256(document_bytes).hexdigest(),
    )


def load_daytoday_tasks(eval_root: Path) -> DaytodayTaskSet:
    """Read and validate ``harness_suites/claude_daytoday_tasks.json``.

    Args:
        eval_root: The eval root.

    Returns:
        The task set.

    Raises:
        SuiteRunFatal: The file is unreadable or breaks a rule in the module docstring.
    """
    tasks_path = daytoday_tasks_path(eval_root)
    try:
        document_bytes = tasks_path.read_bytes()
    except OSError as error:
        raise SuiteRunFatal(f"{tasks_path.name}: cannot be read ({error})") from error
    return parse_daytoday_tasks(document_bytes, tasks_path.name)


def _build_fixture(fixture_root: Path) -> None:
    staging_directory = Path(
        tempfile.mkdtemp(prefix=DAYTODAY_BUILD_PREFIX, dir=fixture_root.parent)
    )
    try:
        built_root = staging_directory / DAYTODAY_FIXTURE_DIRECTORY_NAME
        write_fixture_tree(built_root)
        try:
            os.rename(built_root, fixture_root)
        except OSError:
            if not fixture_root.is_dir():
                raise
    finally:
        remove_tree(staging_directory)


def daytoday_fixture_root(eval_root: Path) -> Path:
    """Return the pristine daytoday fixture, building it first when it is absent.

    A build writes the whole tree in a temporary sibling directory and renames
    it into place, so a reader never sees a partial tree, and a build that
    loses a race to another process keeps the winner's tree.

    Args:
        eval_root: The eval root.

    Returns:
        ``harness_suites/daytoday_fixture`` under the eval root.

    Raises:
        SuiteRunFatal: The tree cannot be built or read, or its digest differs
            from ``DAYTODAY_FIXTURE_TREE_SHA256``.
    """
    fixture_root = (
        eval_root / DAYTODAY_SUITE_DIRECTORY_NAME / DAYTODAY_FIXTURE_DIRECTORY_NAME
    )
    try:
        if not fixture_root.exists():
            _build_fixture(fixture_root)
        tree_digest = fixture_tree_hash(fixture_root)
    except (OSError, TrialRunFatal) as error:
        raise SuiteRunFatal(
            f"{fixture_root.name}: cannot be built or read ({error})"
        ) from error
    if tree_digest != DAYTODAY_FIXTURE_TREE_SHA256:
        raise SuiteRunFatal(
            f"{fixture_root.name}: tree digest {tree_digest} differs from the pinned "
            f"{DAYTODAY_FIXTURE_TREE_SHA256}; remove the directory to rebuild it"
        )
    return fixture_root
