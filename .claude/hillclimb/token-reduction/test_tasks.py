"""Verify the evaluation tasks, their ground truth and the pinned fixture without a model."""

from __future__ import annotations

import ast
import json
import os
import random
import re
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

EVAL_ROOT = Path(__file__).resolve().parent
TASKS_PATH = EVAL_ROOT / "tasks.json"
FIXTURE_ROOT = EVAL_ROOT / "fixture"
PACKAGE_NAME = "ledgerflow"
ENTRY_FUNCTION = "ledgerflow.cli.main"
LOG_RELATIVE_PATH = "logs/dispatch.log"
LOG_SEED = 20261205
LOG_LINE_COUNT = 2400
LOG_START = datetime(2026, 3, 2, tzinfo=UTC)
LOG_STEP_SECONDS = 41
LOG_HEARTBEAT_SHARE = 0.15
ALL_LOG_MERCHANTS = (
    "m-0101", "m-0117", "m-0204", "m-0233", "m-0309", "m-0412", "m-1412", "m-0418",
    "m-0505", "m-0512", "m-0610", "m-0677", "m-0702", "m-0811", "m-0840", "m-0905",
)
ALL_LOG_STATUSES = ("SETTLED", "RETRYING", "FAILED")
ALL_LOG_STATUS_WEIGHTS = (70, 15, 15)
ALL_LOG_ERROR_CODES = ("E_LIMIT", "E_TIMEOUT", "E_DECLINED")
COUNTED_MERCHANT = "m-0204"
COUNTED_ERROR_CODE = "E_LIMIT"
FAILED_STATUS = "FAILED"
LOG_FIELD_PATTERN = re.compile(r"(\w+)=(\S+)")
TASK_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]+")
ANSWER_LINE_INSTRUCTION = "ANSWER: "
ALL_ANSWER_TASK_KEYS = frozenset({"task_id", "kind", "prompt", "accepted_answers"})
ALL_EDIT_TASK_KEYS = frozenset({"task_id", "kind", "prompt", "check_command"})
ALL_FILE_WRITING_METHODS = frozenset({"write_text", "write_bytes"})
ALL_WRITING_MODE_LETTERS = frozenset("wax+")
MINIMUM_TASK_COUNT = 6
MINIMUM_EDIT_TASK_COUNT = 2
MINIMUM_FIXTURE_FILES = 25
MAXIMUM_FIXTURE_FILES = 40
MINIMUM_LOG_LINES = 2000
CHECK_TIMEOUT_SECONDS = 120
ALL_ANSWER_FILES = {
    "resolve-retry-budget": "ledgerflow/config/site.py",
    "trace-file-writer": "ledgerflow/storage/journal.py",
    "count-limit-failures": LOG_RELATIVE_PATH,
    "find-most-failed-merchant": LOG_RELATIVE_PATH,
}
ALL_REFERENCE_PATCHES: dict[str, list[tuple[str, str, str]]] = {
    "fix-window-off-by-one": [
        (
            "ledgerflow/analytics/windows.py",
            "range(len(all_amounts) - window_size)",
            "range(len(all_amounts) - window_size + 1)",
        ),
    ],
    "fix-rounding-default": [
        (
            "ledgerflow/billing/invoice.py",
            'rounding_mode: str = "down"',
            'rounding_mode: str = "half_even"',
        ),
        (
            "ledgerflow/billing/service.py",
            'rounding_mode: str = "down"',
            'rounding_mode: str = "half_even"',
        ),
    ],
    "fix-chargeback-parsing": [
        (
            "ledgerflow/ingest/parser.py",
            '    raise ValueError(f"unknown record kind',
            '    if kind_text == "CHARGEBACK":\n'
            '        return Record("chargeback", merchant_id, -amount_cents, is_disputed=True)\n'
            '    raise ValueError(f"unknown record kind',
        ),
    ],
}


def load_all_tasks() -> list[dict[str, object]]:
    return json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]


def tasks_of_kind(kind: str) -> list[dict[str, object]]:
    return [each_task for each_task in load_all_tasks() if each_task["kind"] == kind]


def task_ids_of_kind(kind: str) -> list[str]:
    return [str(each_task["task_id"]) for each_task in tasks_of_kind(kind)]


def task_by_id(task_id: str) -> dict[str, object]:
    return next(each_task for each_task in load_all_tasks() if each_task["task_id"] == task_id)


def build_dispatch_log() -> str:
    generator = random.Random(LOG_SEED)
    all_lines: list[str] = []
    for line_index in range(LOG_LINE_COUNT):
        stamp = LOG_START + timedelta(seconds=line_index * LOG_STEP_SECONDS)
        stamp_text = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
        if generator.random() < LOG_HEARTBEAT_SHARE:
            all_lines.append(
                f"{stamp_text} DEBUG scheduler heartbeat queue_depth={generator.randrange(0, 40)}"
            )
            continue
        merchant_id = generator.choice(ALL_LOG_MERCHANTS)
        status = generator.choices(ALL_LOG_STATUSES, weights=ALL_LOG_STATUS_WEIGHTS)[0]
        error_code = "-" if status == "SETTLED" else generator.choice(ALL_LOG_ERROR_CODES)
        level = "WARN" if status == FAILED_STATUS else "INFO"
        all_lines.append(
            f"{stamp_text} {level} settlement merchant={merchant_id}"
            f" attempt={generator.randrange(1, 5)} status={status} code={error_code}"
            f" amount_cents={generator.randrange(100, 250000)}"
        )
    return "".join(f"{each_line}\n" for each_line in all_lines)


def parsed_settlement_lines() -> list[dict[str, str]]:
    log_text = (FIXTURE_ROOT / LOG_RELATIVE_PATH).read_text(encoding="utf-8")
    return [
        dict(LOG_FIELD_PATTERN.findall(each_line))
        for each_line in log_text.splitlines()
        if " settlement " in each_line
    ]


def count_limit_failures() -> str:
    matching_count = sum(
        1
        for each_fields in parsed_settlement_lines()
        if each_fields["merchant"] == COUNTED_MERCHANT
        and each_fields["status"] == FAILED_STATUS
        and each_fields["code"] == COUNTED_ERROR_CODE
    )
    return str(matching_count)


def find_most_failed_merchant() -> str:
    failure_counts = Counter(
        each_fields["merchant"]
        for each_fields in parsed_settlement_lines()
        if each_fields["status"] == FAILED_STATUS
    )
    (leader, leader_count), (_, runner_up_count) = failure_counts.most_common(2)
    assert leader_count > runner_up_count
    return leader


def resolve_retry_budget() -> str:
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "from ledgerflow.dispatch.dispatcher import retry_budget; print(retry_budget())",
        ],
        cwd=FIXTURE_ROOT,
        capture_output=True,
        text=True,
        check=True,
        env=reduced_environment(),
        timeout=CHECK_TIMEOUT_SECONDS,
    )
    return completed.stdout.strip()


def module_name_for(source_path: Path) -> str:
    all_parts = list(source_path.relative_to(FIXTURE_ROOT).with_suffix("").parts)
    if all_parts[-1] == "__init__":
        all_parts.pop()
    return ".".join(all_parts)


def is_file_writing_call(call_node: ast.Call) -> bool:
    called = call_node.func
    if isinstance(called, ast.Attribute):
        return called.attr in ALL_FILE_WRITING_METHODS
    if not (isinstance(called, ast.Name) and called.id == "open"):
        return False
    all_mode_nodes = call_node.args[1:2] + [
        each_keyword.value for each_keyword in call_node.keywords if each_keyword.arg == "mode"
    ]
    return any(
        isinstance(each_mode, ast.Constant)
        and bool(ALL_WRITING_MODE_LETTERS & set(str(each_mode.value)))
        for each_mode in all_mode_nodes
    )


def qualified_names_in(module_name: str, module_tree: ast.Module) -> dict[str, str]:
    qualified_names: dict[str, str] = {}
    all_project_imports = [
        each_node
        for each_node in module_tree.body
        if isinstance(each_node, ast.ImportFrom) and (each_node.module or "").startswith(PACKAGE_NAME)
    ]
    for each_import in all_project_imports:
        qualified_names.update(
            {each_alias.asname or each_alias.name: f"{each_import.module}.{each_alias.name}" for each_alias in each_import.names}
        )
    for each_function in top_level_functions(module_tree):
        qualified_names[each_function.name] = f"{module_name}.{each_function.name}"
    return qualified_names


def top_level_functions(module_tree: ast.Module) -> list[ast.FunctionDef]:
    return [each_node for each_node in module_tree.body if isinstance(each_node, ast.FunctionDef)]


def scan_module(source_path: Path) -> tuple[dict[str, set[str]], set[str]]:
    module_name = module_name_for(source_path)
    module_tree = ast.parse(source_path.read_text(encoding="utf-8"))
    qualified_names = qualified_names_in(module_name, module_tree)
    callees_by_function: dict[str, set[str]] = {}
    all_writing_functions: set[str] = set()
    for each_function in top_level_functions(module_tree):
        function_name = f"{module_name}.{each_function.name}"
        all_calls = [inner for inner in ast.walk(each_function) if isinstance(inner, ast.Call)]
        callees_by_function[function_name] = {
            qualified_names[each_call.func.id]
            for each_call in all_calls
            if isinstance(each_call.func, ast.Name) and each_call.func.id in qualified_names
        }
        if any(is_file_writing_call(each_call) for each_call in all_calls):
            all_writing_functions.add(function_name)
    return callees_by_function, all_writing_functions


def build_call_graph() -> tuple[dict[str, set[str]], set[str]]:
    callees_by_function: dict[str, set[str]] = {}
    all_writing_functions: set[str] = set()
    for each_source_path in sorted((FIXTURE_ROOT / PACKAGE_NAME).rglob("*.py")):
        module_callees, module_writers = scan_module(each_source_path)
        callees_by_function.update(module_callees)
        all_writing_functions |= module_writers
    return callees_by_function, all_writing_functions


def reachable_functions(entry_function: str, callees_by_function: dict[str, set[str]]) -> set[str]:
    reached = {entry_function}
    frontier = {entry_function}
    while frontier:
        frontier = {
            each_callee
            for each_caller in frontier
            for each_callee in callees_by_function.get(each_caller, set())
        } - reached
        reached |= frontier
    return reached


def trace_file_writer() -> str:
    callees_by_function, all_writing_functions = build_call_graph()
    reached = reachable_functions(ENTRY_FUNCTION, callees_by_function)
    all_reached_writers = sorted(reached & all_writing_functions)
    assert len(all_reached_writers) == 1, all_reached_writers
    assert all_writing_functions - reached, "the fixture keeps an unreachable writer as a distractor"
    return all_reached_writers[0]


ALL_GROUND_TRUTH_DERIVATIONS: dict[str, Callable[[], str]] = {
    "resolve-retry-budget": resolve_retry_budget,
    "trace-file-writer": trace_file_writer,
    "count-limit-failures": count_limit_failures,
    "find-most-failed-merchant": find_most_failed_merchant,
}


def reduced_environment() -> dict[str, str]:
    return {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}


def copy_fixture(destination_parent: Path) -> Path:
    workspace = destination_parent / "workspace"
    shutil.copytree(FIXTURE_ROOT, workspace, ignore=shutil.ignore_patterns("__pycache__"))
    return workspace


def run_check(task_id: str, workspace: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(each_argument) for each_argument in task_by_id(task_id)["check_command"]],
        cwd=workspace,
        capture_output=True,
        text=True,
        env=reduced_environment(),
        timeout=CHECK_TIMEOUT_SECONDS,
    )


def test_tasks_file_has_the_tasks_list_and_production_paths() -> None:
    document = json.loads(TASKS_PATH.read_text(encoding="utf-8"))
    assert set(document) == {"tasks", "production_paths"}
    assert isinstance(document["tasks"], list)
    assert document["production_paths"] == [PACKAGE_NAME]


def test_every_reference_patch_stays_inside_the_production_paths() -> None:
    all_production_paths = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["production_paths"]
    for all_patches in ALL_REFERENCE_PATCHES.values():
        for relative_path, _, _ in all_patches:
            assert any(relative_path.startswith(each_path + "/") for each_path in all_production_paths)


def test_every_task_matches_its_kind_schema() -> None:
    for each_task in load_all_tasks():
        assert isinstance(each_task["prompt"], str) and each_task["prompt"].strip()
        if each_task["kind"] == "answer":
            assert set(each_task) == ALL_ANSWER_TASK_KEYS
            all_answers = each_task["accepted_answers"]
            assert isinstance(all_answers, list) and all_answers
            assert all(isinstance(each_answer, str) and each_answer for each_answer in all_answers)
            assert ANSWER_LINE_INSTRUCTION in each_task["prompt"]
        else:
            assert each_task["kind"] == "edit"
            assert set(each_task) == ALL_EDIT_TASK_KEYS
            all_arguments = each_task["check_command"]
            assert isinstance(all_arguments, list) and all_arguments
            assert all(isinstance(each_argument, str) for each_argument in all_arguments)


def test_task_ids_are_unique_and_match_the_grammar() -> None:
    all_task_ids = [each_task["task_id"] for each_task in load_all_tasks()]
    assert len(all_task_ids) == len(set(all_task_ids))
    assert all(TASK_ID_PATTERN.fullmatch(str(each_task_id)) for each_task_id in all_task_ids)


def test_task_mix_meets_the_contract() -> None:
    assert len(load_all_tasks()) >= MINIMUM_TASK_COUNT
    assert len(tasks_of_kind("edit")) >= MINIMUM_EDIT_TASK_COUNT
    assert set(task_ids_of_kind("answer")) == set(ALL_GROUND_TRUTH_DERIVATIONS) == set(ALL_ANSWER_FILES)
    assert set(task_ids_of_kind("edit")) == set(ALL_REFERENCE_PATCHES)


@pytest.mark.parametrize("task_id", task_ids_of_kind("answer"))
def test_ground_truth_recomputed_from_fixture(task_id: str) -> None:
    recomputed_answer = ALL_GROUND_TRUTH_DERIVATIONS[task_id]()
    assert task_by_id(task_id)["accepted_answers"] == [recomputed_answer]


@pytest.mark.parametrize("task_id", task_ids_of_kind("answer"))
def test_prompt_omits_answer_and_answer_file(task_id: str) -> None:
    folded_prompt = str(task_by_id(task_id)["prompt"]).casefold()
    for each_answer in task_by_id(task_id)["accepted_answers"]:
        answer_pattern = rf"(?<![\w.-]){re.escape(str(each_answer).casefold())}(?![\w-])"
        assert not re.search(answer_pattern, folded_prompt)
        assert str(each_answer).casefold() not in folded_prompt or str(each_answer).isdigit()
    answer_file = Path(ALL_ANSWER_FILES[task_id])
    assert answer_file.name.casefold() not in folded_prompt
    assert answer_file.stem.casefold() not in folded_prompt


@pytest.mark.parametrize("task_id", task_ids_of_kind("edit"))
def test_edit_check_fails_on_pristine_fixture(task_id: str, tmp_path: Path) -> None:
    completed = run_check(task_id, copy_fixture(tmp_path))
    assert completed.returncode != 0, completed.stdout + completed.stderr


@pytest.mark.parametrize("task_id", task_ids_of_kind("edit"))
def test_edit_check_passes_after_reference_patch(task_id: str, tmp_path: Path) -> None:
    workspace = copy_fixture(tmp_path)
    for relative_path, old_text, new_text in ALL_REFERENCE_PATCHES[task_id]:
        target_path = workspace / relative_path
        source_text = target_path.read_text(encoding="utf-8")
        assert source_text.count(old_text) == 1
        target_path.write_text(source_text.replace(old_text, new_text), encoding="utf-8")
    completed = run_check(task_id, workspace)
    assert completed.returncode == 0, completed.stdout + completed.stderr


@pytest.mark.parametrize("task_id", task_ids_of_kind("edit"))
def test_edit_prompt_names_its_check(task_id: str) -> None:
    check_module = str(task_by_id(task_id)["check_command"][-1])
    assert check_module in str(task_by_id(task_id)["prompt"])


def test_committed_log_matches_its_generator() -> None:
    committed_bytes = (FIXTURE_ROOT / LOG_RELATIVE_PATH).read_bytes()
    assert committed_bytes == build_dispatch_log().encode("utf-8")
    assert committed_bytes.count(b"\n") >= MINIMUM_LOG_LINES


def test_fixture_size_and_hygiene() -> None:
    all_fixture_files = [each_path for each_path in FIXTURE_ROOT.rglob("*") if each_path.is_file()]
    assert MINIMUM_FIXTURE_FILES <= len(all_fixture_files) <= MAXIMUM_FIXTURE_FILES
    assert not any("__pycache__" in each_path.parts for each_path in all_fixture_files)
    assert not any(each_path.name.startswith("test_") for each_path in all_fixture_files)
