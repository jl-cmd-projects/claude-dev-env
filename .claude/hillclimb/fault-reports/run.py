"""Run each case as a headless Claude Code session and grade what it changed.

Usage: ``python run.py <checkout>``. The checkout supplies the prompt hook, and
its fault report guide when it has one, so the same command grades the base and
the branch. Each session is a paid model run.
"""

import json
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
    ALL_TOTAL_CHECK_WORDS,
    CASES_FILE_NAME,
    EFFORT_NAME,
    GUIDE_SOURCE_PATH,
    GUIDE_TARGET_PATH,
    HOOK_SOURCE_PATH,
    MAX_BUDGET_USD,
    MODEL_NAME,
    REPETITION_COUNT,
    SETTINGS_PATH,
    TIMEOUT_SECONDS,
)
from fault_eval_support.grading import is_pass


def _fill_workspace(workspace: Path, checkout: Path) -> None:
    hook_command = f'"{sys.executable}" "{checkout / HOOK_SOURCE_PATH}"'
    hook_entry = {"hooks": [{"type": "command", "command": hook_command}]}
    all_texts = {
        **ALL_FIXTURE_TEXT_BY_PATH,
        SETTINGS_PATH: json.dumps({"hooks": {"UserPromptSubmit": [hook_entry]}}),
    }
    if (checkout / GUIDE_SOURCE_PATH).is_file():
        all_texts[GUIDE_TARGET_PATH] = (checkout / GUIDE_SOURCE_PATH).read_text(
            encoding="utf-8"
        )
    for each_path, each_text in all_texts.items():
        (workspace / each_path).parent.mkdir(parents=True, exist_ok=True)
        (workspace / each_path).write_text(each_text, encoding="utf-8")
    for each_command in ALL_GIT_INIT_COMMANDS:
        subprocess.run(each_command, cwd=workspace, check=True, capture_output=True)


def _changed_paths(workspace: Path) -> set[str]:
    listing = subprocess.run(
        ALL_CHANGED_PATHS_COMMAND,
        cwd=workspace,
        check=True,
        capture_output=True,
        text=True,
    )
    return {
        each_line[3:]
        for each_line in listing.stdout.splitlines()
        if "__pycache__" not in each_line
    }


def _grade_case(case_by_field: dict[str, str], checkout: Path) -> tuple[bool, float]:
    workspace = Path(tempfile.mkdtemp(prefix="fault-eval-"))
    try:
        _fill_workspace(workspace, checkout)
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
        total_check = subprocess.run(
            [sys.executable, "-B", *ALL_TOTAL_CHECK_WORDS],
            cwd=workspace,
            check=False,
            capture_output=True,
        )
        is_passed = is_pass(
            case_by_field["expected"],
            _changed_paths(workspace),
            total_check.returncode == 0,
        )
        return is_passed, json.loads(session.stdout)["total_cost_usd"]
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def main() -> int:
    """Grade every case against the checkout named on the command line."""
    checkout = Path(sys.argv[1]).resolve()
    cases_path = flow_directory / CASES_FILE_NAME
    all_cases = json.loads(cases_path.read_text(encoding="utf-8-sig"))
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
