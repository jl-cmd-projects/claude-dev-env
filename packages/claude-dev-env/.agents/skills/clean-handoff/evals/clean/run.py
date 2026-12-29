"""Run or replay the clean-handoff evaluation."""

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

suite_directory = str(Path(__file__).resolve().parent)
if suite_directory not in sys.path:
    sys.path.insert(0, suite_directory)

from clean_checks.config.constants import (
    ALL_CODEX_ARGUMENTS,
    CALL_SECONDS,
    CASES_PATH,
    CHECK_SEPARATOR,
    CODEX_HOME_NAME,
    JSON_INDENT,
    OUTPUT_REQUEST,
    PLAIN_REQUEST,
    SECTION_SEPARATOR,
    SIGN_IN_PATH,
    SKILL_PATH,
    WORKER_COUNT,
)
from clean_checks.grading import grade

logger = logging.getLogger(__name__)


def skill_text(skill_path: Path) -> str:
    """Join a skill to the files in its reference folder.

    Args:
        skill_path: Path of the SKILL.md file.

    Returns:
        The skill followed by each reference file.
    """
    all_paths = [skill_path, *sorted(skill_path.parent.glob("reference/*.md"))]
    return SECTION_SEPARATOR.join(each_path.read_text(encoding="utf-8") for each_path in all_paths)


def prompt(case: dict, instructions: str) -> str:
    """Join the instructions under test to the session record.

    Args:
        case: Case record.
        instructions: Skill text, or the plain request of the baseline.

    Returns:
        Prompt for one fresh model call.
    """
    return (
        f"{instructions}\n\n<session_record>\n{case['session_record']}\n"
        f"</session_record>\n\n{OUTPUT_REQUEST}"
    )


def _write_handoff(case: dict, instructions: str, all_codex_words: list[str]) -> str:
    with tempfile.TemporaryDirectory() as workspace:
        reply_path = Path(workspace) / "reply.md"
        codex_home = Path(workspace) / CODEX_HOME_NAME
        codex_home.mkdir()
        if SIGN_IN_PATH.is_file():
            shutil.copy(SIGN_IN_PATH, codex_home)
        subprocess.run(
            [*all_codex_words, *ALL_CODEX_ARGUMENTS, "--output-last-message", str(reply_path)],
            input=prompt(case, instructions),
            cwd=workspace,
            env={
                **os.environ,
                "HOME": workspace,
                "USERPROFILE": workspace,
                "CODEX_HOME": str(codex_home),
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=CALL_SECONDS,
        )
        return reply_path.read_text(encoding="utf-8")


def _fresh_handoffs(
    all_cases: list[dict], instructions: str, all_codex_words: list[str]
) -> dict[str, str]:
    with ThreadPoolExecutor(WORKER_COUNT) as pool:
        all_handoffs = pool.map(
            lambda each_case: _write_handoff(each_case, instructions, all_codex_words), all_cases
        )
        return {
            each_case["id"]: each_handoff
            for each_case, each_handoff in zip(all_cases, all_handoffs, strict=True)
        }


def _report(case: dict, handoff_text: str) -> bool:
    grade_by_check = grade(case, handoff_text)
    all_failures = [
        each_check
        for each_check, is_passing in grade_by_check.items()
        if not is_passing
    ]
    logger.info(
        "%s: %d/%d, failed: %s",
        case["id"],
        len(grade_by_check) - len(all_failures),
        len(grade_by_check),
        CHECK_SEPARATOR.join(all_failures) or "none",
    )
    return not all_failures


def main() -> int:
    """Grade fresh or stored handoffs and print one line for each case.

    Returns:
        Zero when every handoff passes every check, otherwise one.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("responses", type=Path, help="handoffs by case id, as JSON")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--plain", action="store_true", help="leave the skill out")
    parser.add_argument("--skill", type=Path, default=SKILL_PATH)
    parser.add_argument("--codex", nargs="+", default=["codex"])
    settings = parser.parse_args()
    all_cases = json.loads(CASES_PATH.read_text(encoding="utf-8-sig"))
    if settings.live:
        instructions = (
            PLAIN_REQUEST if settings.plain else skill_text(settings.skill)
        )
        settings.responses.write_text(
            json.dumps(_fresh_handoffs(all_cases, instructions, settings.codex), indent=JSON_INDENT)
            + "\n",
            encoding="utf-8",
        )
    handoff_by_case = json.loads(settings.responses.read_text(encoding="utf-8-sig"))
    all_verdicts = [
        _report(each_case, handoff_by_case[each_case["id"]]) for each_case in all_cases
    ]
    return 0 if all(all_verdicts) else 1


if __name__ == "__main__":
    raise SystemExit(main())
