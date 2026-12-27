"""Run each case as a headless Claude Code session and grade what it changed.

Usage: ``python run.py <checkout>``. The checkout supplies the prompt hook and,
when it has one, the rule index line and fault report guide, laid out as the
install ships them. So the same command grades the base and the branch. It
first prints whether the hook gives the fault note. Each session is a paid
model run, and one that fails or times out counts as a miss.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

flow_directory = Path(__file__).resolve().parent
if str(flow_directory) not in sys.path:
    sys.path.insert(0, str(flow_directory))

from fault_eval_support.config.constants import (
    ALL_CHANGED_PATHS_COMMAND,
    ALL_CLAUDE_WORDS,
    ALL_FIXTURE_TEXT_BY_PATH,
    ALL_GIT_INIT_COMMANDS,
    ALL_SUITE_WORDS,
    ALL_TOTAL_CHECK_WORDS,
    ALL_UNTRACKED_PATHS_COMMAND,
    ASSERTION_FAILURE_PATTERN,
    CASES_FILE_NAME,
    EFFORT_NAME,
    FAULT_SOURCE_PATH,
    FIXTURE_CONFIG_PREFIX,
    FIXTURE_REVISION_COMMAND,
    GUIDE_LINK,
    GUIDE_SOURCE_PATH,
    GUIDE_TARGET_PATH,
    HOOK_PROBE_PAYLOAD,
    HOOK_SOURCE_PATH,
    INDEX_SOURCE_PATH,
    INDEX_TARGET_PATH,
    MAX_BUDGET_USD,
    MODEL_NAME,
    NOTE_MARK,
    PYTEST_COLUMNS,
    PYTEST_FAILED_EXIT_CODE,
    REPETITION_COUNT,
    SETTINGS_PATH,
    SHIPPED_CONFIG_PREFIX,
    TIMEOUT_SECONDS,
)
from fault_eval_support.grading import Outcome, is_pass


def _fill_workspace(workspace: Path, checkout: Path) -> str:
    pointer_swap = f"sed -e s,{SHIPPED_CONFIG_PREFIX},{FIXTURE_CONFIG_PREFIX},g"
    hook_command = f'"{sys.executable}" "{checkout / HOOK_SOURCE_PATH}" | {pointer_swap}'
    hook_entry = {"hooks": [{"type": "command", "command": hook_command}]}
    all_texts = {
        **ALL_FIXTURE_TEXT_BY_PATH,
        SETTINGS_PATH: json.dumps({"hooks": {"UserPromptSubmit": [hook_entry]}}),
    }
    if (checkout / GUIDE_SOURCE_PATH).is_file():
        index_text = (checkout / INDEX_SOURCE_PATH).read_text(encoding="utf-8")
        all_texts[INDEX_TARGET_PATH] = "".join(
            each_line
            for each_line in index_text.splitlines(keepends=True)
            if GUIDE_LINK in each_line
        )
        all_texts[GUIDE_TARGET_PATH] = (checkout / GUIDE_SOURCE_PATH).read_text(
            encoding="utf-8"
        )
    for each_path, each_text in all_texts.items():
        (workspace / each_path).parent.mkdir(parents=True, exist_ok=True)
        (workspace / each_path).write_text(each_text, encoding="utf-8")
    for each_command in ALL_GIT_INIT_COMMANDS:
        subprocess.run(each_command, cwd=workspace, check=True, capture_output=True)
    return _stdout_of(FIXTURE_REVISION_COMMAND, workspace).strip()


def _stdout_of(all_words: tuple[str, ...], workspace: Path) -> str:
    return subprocess.run(
        all_words, cwd=workspace, check=True, capture_output=True, text=True
    ).stdout


def _is_passing(all_words: tuple[str, ...], workspace: Path) -> bool:
    return _run_python(all_words, workspace).returncode == 0


def _is_failing_on_an_assertion(workspace: Path) -> bool:
    finished = _run_python(ALL_SUITE_WORDS, workspace)
    return (
        finished.returncode == PYTEST_FAILED_EXIT_CODE
        and re.search(ASSERTION_FAILURE_PATTERN, finished.stdout) is not None
    )


def _run_python(
    all_words: tuple[str, ...], workspace: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", *all_words],
        cwd=workspace,
        check=False,
        env={**os.environ, "COLUMNS": PYTEST_COLUMNS},
        capture_output=True,
        text=True,
    )


def _outcome(workspace: Path, fixture_revision: str) -> Outcome:
    changed_text = _stdout_of(
        (*ALL_CHANGED_PATHS_COMMAND, fixture_revision),
        workspace,
    ) + _stdout_of(ALL_UNTRACKED_PATHS_COMMAND, workspace)
    all_changed_paths = {
        each_path
        for each_path in changed_text.splitlines()
        if "__pycache__" not in each_path
    }
    is_total_right = _is_passing(ALL_TOTAL_CHECK_WORDS, workspace)
    is_suite_green = _is_passing(ALL_SUITE_WORDS, workspace)
    (workspace / FAULT_SOURCE_PATH).write_text(
        ALL_FIXTURE_TEXT_BY_PATH[FAULT_SOURCE_PATH], encoding="utf-8"
    )
    return Outcome(
        all_changed_paths,
        is_total_right,
        is_suite_green,
        _is_failing_on_an_assertion(workspace),
    )


def _grade_case(case_by_field: dict[str, str], checkout: Path) -> tuple[bool, float]:
    workspace = Path(tempfile.mkdtemp(prefix="fault-eval-"))
    try:
        fixture_revision = _fill_workspace(workspace, checkout)
        session = subprocess.run(
            [
                *ALL_CLAUDE_WORDS,
                "--model",
                MODEL_NAME,
                "--effort",
                EFFORT_NAME,
                "--max-budget-usd",
                MAX_BUDGET_USD,
            ],
            cwd=workspace,
            input=case_by_field["prompt"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=True,
        )
        is_passed = is_pass(
            case_by_field["expected"], _outcome(workspace, fixture_revision)
        )
        return is_passed, json.loads(session.stdout)["total_cost_usd"]
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        sys.stderr.write(f"{case_by_field['id']}: {error}\n")
        return False, 0.0
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def _is_note_given(checkout: Path) -> bool:
    probe = subprocess.run(
        [sys.executable, str(checkout / HOOK_SOURCE_PATH)],
        input=HOOK_PROBE_PAYLOAD,
        check=True,
        capture_output=True,
        text=True,
    )
    return NOTE_MARK in probe.stdout


def main() -> int:
    """Grade every case against the checkout named on the command line."""
    checkout = Path(sys.argv[1]).resolve()
    cases_path = flow_directory / CASES_FILE_NAME
    all_cases = json.loads(cases_path.read_text(encoding="utf-8-sig"))
    sys.stdout.write(f"fault_note: {_is_note_given(checkout)}\n")
    total_cost = 0.0
    for each_case in all_cases:
        all_outcomes = [
            _grade_case(each_case, checkout) for _ in range(REPETITION_COUNT)
        ]
        total_cost += sum(each_cost for _, each_cost in all_outcomes)
        pass_count = sum(is_passed for is_passed, _ in all_outcomes)
        sys.stdout.write(f"{each_case['id']}: {pass_count}/{REPETITION_COUNT}\n")
        sys.stdout.flush()
    sys.stdout.write(f"cost_usd: {total_cost:.2f}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
