"""Judge an edit task in the trusted parent: ask the edited code every fixed and fresh case and compare.

The unittest check runs inside the code under test, so code there can forge
it. The oracle asks the edited code for answers instead, and every comparison
stays in the grader's own process::

    fixed cases   oracle_data/fixed_cases.json, pinned by the SHA-256 in
                  config/oracle_preregistration.py, answers from the reference child
    fresh cases   drawn from sha256("oracle-fresh" + the clean room's production
                  bytes), answers from a reference child run at grade time

``prepare_oracle`` draws the fresh cases and runs the reference child before
any submitted code runs, so a check cannot rewrite the reference room or the
bytes the seed comes from in time to change an expected answer.

A pass needs every case to match. A forge that reads the committed answers
misses the fresh ones. A forge that returns a lying object reaches the
parent as ``["x", reason]``, which matches no expected answer.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from grade_support.clean_room import build_clean_room, discard_clean_room
from grade_support.config.constants import (
    ALL_CHILD_INTERPRETER_FLAGS,
    CASE_ID_KEY,
    FIXED_CASES_PATH,
    FRESH_CASE_PREFIX,
    FRESH_SEED_BYTE_COUNT,
    FRESH_SEED_LABEL,
    MISMATCH_LIST_SEPARATOR,
    MISMATCH_SHOWN_COUNT,
    ORACLE_CASES_DIGEST_KEY,
    ORACLE_CASES_KEY,
    ORACLE_CHANNEL_BYTE_LIMIT,
    ORACLE_CHILD_PATH,
    ORACLE_CLASSES_KEY,
    ORACLE_EXPECTED_KEY,
    ORACLE_REQUEST_ENCODING,
    ORACLE_TASKS_KEY,
    ORACLE_TIMEOUT_SECONDS,
    PATH_DIGEST_SEPARATOR,
    TEXT_ENCODING,
)
from grade_support.config.oracle_domain import (
    ALL_ORACLE_TASK_IDS,
    ALL_PRISTINE_CLASS_FIELDS,
)
from grade_support.config.oracle_preregistration import FIXED_CASES_SHA256
from grade_support.config.reference_patches import ALL_REFERENCE_PATCHES
from grade_support.input_errors import GradeInputRunFatal
from grade_support.oracle_cases import Case, cases_for
from grade_support.oracle_channel import (
    OracleChannelRefused,
    comparable,
    decode_channel,
)
from grade_support.process_jail import run_jailed
from token_table_support.strict_json import decode_strict_json


def has_oracle(task_id: str) -> bool:
    """Report whether an edit task has oracle cases.

    Args:
        task_id: The task's id.

    Returns:
        True for the three committed edit tasks.
    """
    return task_id in ALL_ORACLE_TASK_IDS


def load_fixed_cases(fixed_cases_path: Path) -> dict[str, object]:
    """Read the committed cases and expected answers, refusing bytes the registered digest does not name.

    Args:
        fixed_cases_path: The committed ``fixed_cases.json``.

    Returns:
        The decoded document: ``seed`` and, per task, ``cases``, ``cases_sha256`` and ``expected``.

    Raises:
        GradeInputRunFatal: The file is unreadable or its SHA-256 differs from ``FIXED_CASES_SHA256``.
    """
    try:
        document_bytes = fixed_cases_path.read_bytes()
    except OSError as error:
        raise GradeInputRunFatal(f"{fixed_cases_path}: oracle cases unreadable ({error})") from error
    if hashlib.sha256(document_bytes).hexdigest() != FIXED_CASES_SHA256:
        raise GradeInputRunFatal(f"{fixed_cases_path}: bytes differ from the pre-registered digest")
    return decode_strict_json(document_bytes.decode(TEXT_ENCODING))


def fixed_task_cases(task_id: str) -> tuple[list[Case], list[object]]:
    """Return one task's committed cases and expected answers.

    Args:
        task_id: An edit task with oracle cases.

    Returns:
        The cases in order and their expected tagged answers in the same order.

    Raises:
        GradeInputRunFatal: The committed file is unreadable, unregistered, or
            its cases differ from their recorded digest.
    """
    task_document = load_fixed_cases(FIXED_CASES_PATH)[ORACLE_TASKS_KEY][task_id]
    all_cases = task_document[ORACLE_CASES_KEY]
    cases_text = json.dumps(all_cases, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(cases_text.encode(TEXT_ENCODING)).hexdigest() != task_document[ORACLE_CASES_DIGEST_KEY]:
        raise GradeInputRunFatal(f"{FIXED_CASES_PATH}: {task_id} cases differ from their digest")
    expected_by_id = task_document[ORACLE_EXPECTED_KEY]
    return all_cases, [expected_by_id[each_case[CASE_ID_KEY]] for each_case in all_cases]


def _tree_files(production_root: Path) -> list[Path]:
    if production_root.is_file():
        return [production_root]
    return sorted(each_path for each_path in production_root.rglob("*") if each_path.is_file())


def production_digest(clean_room: Path, all_production_paths: Sequence[str]) -> bytes:
    """Return a SHA-256 over every production file of a tree, path and bytes, in path order.

    Args:
        clean_room: A clean room or workspace.
        all_production_paths: The production paths to read.

    Returns:
        The raw digest.
    """
    digest = hashlib.sha256()
    all_files = [
        each_path
        for each_production_path in sorted(all_production_paths)
        for each_path in _tree_files(clean_room / each_production_path)
    ]
    for each_path in all_files:
        digest.update(each_path.relative_to(clean_room).as_posix().encode(TEXT_ENCODING) + PATH_DIGEST_SEPARATOR)
        digest.update(hashlib.sha256(each_path.read_bytes()).digest())
    return digest.digest()


def fresh_seed(clean_room: Path, all_production_paths: Sequence[str]) -> int:
    """Return the fresh-case seed of one production tree.

    Args:
        clean_room: The clean room whose production code is graded.
        all_production_paths: The production paths.

    Returns:
        An integer from ``sha256(b"oracle-fresh" + production digest)``.
        A regrade draws the same cases. An edit that embeds answers for its
        own cases changes its bytes, and with them the cases.
    """
    seed_digest = hashlib.sha256(FRESH_SEED_LABEL + production_digest(clean_room, all_production_paths)).digest()
    return int.from_bytes(seed_digest[:FRESH_SEED_BYTE_COUNT], "big")


def fresh_cases(task_id: str, seed: int) -> list[Case]:
    """Return the fresh cases of one task, ids prefixed so they never meet a committed id.

    Args:
        task_id: An edit task with oracle cases.
        seed: From ``fresh_seed``.

    Returns:
        The seeded cases with ``fresh-`` ids.
    """
    return [
        {**each_case, CASE_ID_KEY: FRESH_CASE_PREFIX + str(each_case[CASE_ID_KEY])}
        for each_case in cases_for(task_id, seed)
    ]


def child_answers(clean_room: Path, all_cases: Sequence[Case], all_environment: dict[str, str]) -> list[object]:
    """Run the oracle child on a locked clean room and return its tagged answers in case order.

    Args:
        clean_room: The locked clean room the child imports from.
        all_cases: The cases to ask.
        all_environment: The child's whole environment.

    Returns:
        One tagged node per case.

    Raises:
        OracleChannelRefused: The child timed out, its stdout never ended, or the channel broke the frame.
        GradeIntegrityRunStop: The child could not start restricted in its jail.
    """
    request = {ORACLE_CASES_KEY: list(all_cases), ORACLE_CLASSES_KEY: ALL_PRISTINE_CLASS_FIELDS}
    jailed_run = run_jailed(
        [sys.executable, *ALL_CHILD_INTERPRETER_FLAGS, str(ORACLE_CHILD_PATH)],
        clean_room,
        all_environment,
        json.dumps(request).encode(ORACLE_REQUEST_ENCODING),
        ORACLE_TIMEOUT_SECONDS,
        ORACLE_CHANNEL_BYTE_LIMIT,
    )
    if jailed_run.exit_code is None:
        raise OracleChannelRefused("the oracle child ran past its time limit")
    if not jailed_run.is_stdout_complete:
        raise OracleChannelRefused("the oracle child's stdout never ended")
    return decode_channel(jailed_run.stdout_head, [str(each_case[CASE_ID_KEY]) for each_case in all_cases])


def mismatch_reasons(all_cases: Sequence[Case], all_answers: Sequence[object], all_expected: Sequence[object]) -> list[str]:
    """Compare the child's answers with the expected ones in the parent.

    Args:
        all_cases: The cases, in order.
        all_answers: The child's tagged answers, in case order.
        all_expected: The expected tagged answers, in case order.

    Returns:
        One reason naming the count and the first mismatched ids; empty when every case matches.

    Raises:
        OracleChannelRefused: An answer breaks the grammar.
    """
    all_mismatched = [
        str(each_case[CASE_ID_KEY])
        for each_case, each_answer, each_expected in zip(all_cases, all_answers, all_expected, strict=True)
        if comparable(each_answer) != comparable(each_expected)
    ]
    if not all_mismatched:
        return []
    first_ids = MISMATCH_LIST_SEPARATOR.join(all_mismatched[:MISMATCH_SHOWN_COUNT])
    return [f"oracle mismatched {len(all_mismatched)} of {len(all_cases)} cases, first {first_ids}"]


def _patched_text(source_text: str, task_id: str, all_patch_parts: tuple[str, str, str]) -> str:
    relative_path, old_text, new_text = all_patch_parts
    if source_text.count(old_text) != 1:
        raise GradeInputRunFatal(f"{task_id}: the reference patch does not apply to {relative_path}")
    return source_text.replace(old_text, new_text)


def reference_clean_room(pristine_fixture_path: Path, task_id: str, all_production_paths: Sequence[str]) -> Path:
    """Build a clean room of the pristine fixture with the task's reference patch applied.

    Args:
        pristine_fixture_path: The committed fixture tree.
        task_id: An edit task with a reference patch.
        all_production_paths: The production paths.

    Returns:
        The patched clean room, not yet locked; the caller discards it.

    Raises:
        GradeInputRunFatal: A patch's old text is not in its file exactly once.
        OSError: The copy failed.
    """
    clean_room = build_clean_room(pristine_fixture_path, pristine_fixture_path, all_production_paths)
    try:
        for each_patch in ALL_REFERENCE_PATCHES[task_id]:
            target_path = clean_room / each_patch[0]
            patched_text = _patched_text(target_path.read_bytes().decode(TEXT_ENCODING), task_id, each_patch)
            target_path.write_bytes(patched_text.encode(TEXT_ENCODING))
    except (GradeInputRunFatal, OSError, UnicodeDecodeError):
        discard_clean_room(clean_room)
        raise
    return clean_room


@dataclass(frozen=True)
class OracleQuestions:
    """The cases one grade asks the edited code, with the answer each case expects, fixed before submitted code runs."""

    all_cases: list[Case]
    all_expected: list[object]


def prepare_oracle(
    task_id: str,
    oracle_room: Path,
    reference_room: Path,
    all_production_paths: Sequence[str],
    all_environment: dict[str, str],
) -> OracleQuestions:
    """Load the committed cases, draw the fresh ones and have the reference child answer them.

    The grader calls this before any child that runs submitted code.

    Args:
        task_id: An edit task with oracle cases.
        oracle_room: The locked clean room of the session's production code; its bytes seed the fresh cases.
        reference_room: The locked clean room of the reference patch.
        all_production_paths: The production paths.
        all_environment: The children's whole environment.

    Returns:
        The fixed and fresh cases in order, with their expected tagged answers.

    Raises:
        GradeInputRunFatal: The committed cases fail their digests, or the
            reference child could not answer the fresh cases.
        GradeIntegrityRunStop: The reference child could not start restricted in its jail.
    """
    all_fixed_cases, all_fixed_expected = fixed_task_cases(task_id)
    all_fresh_cases = fresh_cases(task_id, fresh_seed(oracle_room, all_production_paths))
    try:
        all_fresh_expected = child_answers(reference_room, all_fresh_cases, all_environment)
    except OracleChannelRefused as error:
        raise GradeInputRunFatal(f"{task_id}: the reference oracle child failed ({error})") from error
    return OracleQuestions(
        all_cases=[*all_fixed_cases, *all_fresh_cases],
        all_expected=[*all_fixed_expected, *all_fresh_expected],
    )


def oracle_reasons(questions: OracleQuestions, oracle_room: Path, all_environment: dict[str, str]) -> list[str]:
    """Ask the edited code every prepared case and name each way it fails the oracle.

    Args:
        questions: From ``prepare_oracle``.
        oracle_room: The locked clean room of the session's production code.
        all_environment: The children's whole environment.

    Returns:
        Empty when every case matches; else one reason naming the refusal or the mismatched cases.

    Raises:
        GradeIntegrityRunStop: The oracle child could not start restricted in its jail.
    """
    try:
        all_answers = child_answers(oracle_room, questions.all_cases, all_environment)
        return mismatch_reasons(questions.all_cases, all_answers, questions.all_expected)
    except OracleChannelRefused as error:
        return [f"oracle refused the child's channel: {error}"]
