"""Evaluate the language of handoffs the handoff skill produces."""

import argparse
import itertools
import json
import logging
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

suite_directory = str(Path(__file__).resolve().parent)
if suite_directory not in sys.path:
    sys.path.insert(0, suite_directory)

from handoff_checks.config.constants import (
    ALL_MODES,
    ALL_REVISION_COMMAND,
    ALTERNATION_SEPARATOR,
    BATCH_COST_FAILURE,
    CASE_SECONDS,
    CASES_FILE_NAME,
    CONTROLS_DIRECTORY_NAME,
    DEFAULT_BATCH_COST_USD,
    DEFAULT_CALL_COST_USD,
    DEFAULT_EFFORT,
    DEFAULT_MODEL,
    DEFAULT_REPEATS,
    FALLBACK_BREAK_SENTENCE,
    FLOWCHART_BREAK_LINE,
    FLOWCHART_LINE,
    FOLD_BREAK_SUMMARY,
    FOLD_OPEN_TAG,
    FOLD_SUMMARY_TEXT,
    GOOD_CONTROL_SUFFIX,
    IDENTIFIER_BREAK_TEXT,
    JSON_INDENT,
    MAX_BATCH_COST_USD,
    MAX_CASE_SECONDS,
    MAX_REPEATS,
    METADATA_SECONDS,
    NEWLINE,
    OPENING_BREAK_HEADING,
    OPENING_HEADING,
    PLAIN_FOLD_BREAK_LINE,
    SKILL_PATH,
    SUITE_ROOT,
    TERM_PATTERN_TEMPLATE,
    TOP_BREAK_PARAGRAPH,
)
from handoff_checks.execution import attempt_id, execute, replay
from handoff_checks.grading import (
    EvaluationRunFatal,
    cases,
    digest,
    grade,
    states_measured_number,
    summarize,
)
from handoff_checks.prompting import skill_with_linked_files

logger = logging.getLogger(__name__)


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=ALL_MODES)
    parser.add_argument("--output", type=Path, default=Path("eval-handoff-results"))
    parser.add_argument("--responses", type=Path)
    parser.add_argument("--skill", type=Path, default=SKILL_PATH)
    parser.add_argument("--arm", default="candidate")
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    parser.add_argument("--timeout", type=int, default=CASE_SECONDS)
    parser.add_argument("--call-cost-usd", type=float, default=DEFAULT_CALL_COST_USD)
    parser.add_argument("--max-cost-usd", type=float, default=DEFAULT_BATCH_COST_USD)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--effort", default=DEFAULT_EFFORT)
    parser.add_argument("--claude", default="claude")
    return parser.parse_args()


def good_control(each_case: dict) -> str:
    """Read the controller-written handoff that passes every check.

    Args:
        each_case: Case record.

    Returns:
        Text of the passing control handoff for this case.
    """
    control_path = (
        SUITE_ROOT / CONTROLS_DIRECTORY_NAME / (each_case["id"] + GOOD_CONTROL_SUFFIX)
    )
    return control_path.read_text(encoding="utf-8")


def _without_forms(control_text: str, all_forms: list[str]) -> str:
    any_form_pattern = ALTERNATION_SEPARATOR.join(
        TERM_PATTERN_TEMPLATE.format(term=re.escape(each_form))
        for each_form in sorted(all_forms, key=len, reverse=True)
    )
    return re.sub(
        any_form_pattern, IDENTIFIER_BREAK_TEXT, control_text, flags=re.IGNORECASE
    )


def _broken_register_controls(each_case: dict, control_text: str) -> dict[str, str]:
    return {
        "plain_fold": control_text.replace(
            "## The goal\n\n", "## The goal\n\n" + PLAIN_FOLD_BREAK_LINE, 1
        ),
        "invariants": _without_forms(control_text, each_case["invariant_terms"][0]),
        "failure_modes": _without_forms(
            control_text, each_case["failure_modes"][0]["forms"]
        ),
    }


def broken_controls(each_case: dict) -> dict[str, str]:
    """Break the passing control once per check.

    ::

        what_this_does   -> the opening heading becomes "Summary"
        flowchart        -> "flowchart TD" becomes "flowchart LR"
        full_detail_fold -> the fold summary becomes "More"
        top_word_count   -> 81 words of padding go above the fold
        identifiers      -> one labeled identifier becomes "that part"
        numbers          -> every line with the first labeled value and unit is cut
        no_fallback      -> "Do this if possible." is appended
        plain_fold       -> a "Discipline:" header is injected into The goal
        invariants       -> every form of the first invariant term becomes "that part"
        failure_modes    -> every form of the first failure mode becomes "that part"

    Args:
        each_case: Case record with its labels.

    Returns:
        One broken handoff per check, keyed by the check it must fail.
    """
    control_text = good_control(each_case)
    first_measurement = each_case["measurements"][0]
    return {
        "what_this_does": control_text.replace(
            OPENING_HEADING, OPENING_BREAK_HEADING, 1
        ),
        "flowchart": control_text.replace(FLOWCHART_LINE, FLOWCHART_BREAK_LINE, 1),
        "full_detail_fold": control_text.replace(
            FOLD_SUMMARY_TEXT, FOLD_BREAK_SUMMARY, 1
        ),
        "top_word_count": control_text.replace(
            FOLD_OPEN_TAG, TOP_BREAK_PARAGRAPH + FOLD_OPEN_TAG, 1
        ),
        "identifiers": control_text.replace(
            each_case["required_identifiers"][0], IDENTIFIER_BREAK_TEXT
        ),
        "numbers": NEWLINE.join(
            each_line
            for each_line in control_text.splitlines()
            if not states_measured_number(first_measurement, each_line)
        ),
        "no_fallback": control_text + NEWLINE + FALLBACK_BREAK_SENTENCE,
        **_broken_register_controls(each_case, control_text),
    }


def validate_controls(each_case: dict) -> None:
    """Require the grader to pass the good control and catch each break.

    Args:
        each_case: Case record with its labels.

    Raises:
        EvaluationRunFatal: A control scores against its label.
    """
    if not grade(each_case, good_control(each_case))["pass"]:
        raise EvaluationRunFatal(f"good control failed: {each_case['id']}")
    for each_check, each_broken_text in broken_controls(each_case).items():
        if grade(each_case, each_broken_text)[each_check]:
            raise EvaluationRunFatal(
                f"broken control passed: {each_case['id']} {each_check}"
            )


def _validate_settings(settings: argparse.Namespace) -> None:
    if (
        not 1 <= settings.repeats <= MAX_REPEATS
        or not 1 <= settings.timeout <= MAX_CASE_SECONDS
        or not 0 < settings.call_cost_usd <= settings.max_cost_usd <= MAX_BATCH_COST_USD
    ):
        raise EvaluationRunFatal("invalid repeat count, runtime ceiling or cost cap")
    if settings.output.exists():
        raise EvaluationRunFatal("output must be a new directory")
    if settings.mode == "replay" and not settings.responses:
        raise EvaluationRunFatal("replay requires --responses")


def _skill_text(settings: argparse.Namespace) -> str:
    return skill_with_linked_files(settings.skill) if settings.mode == "live" else ""


def _spent_usd(all_attempts: list[dict]) -> float:
    return sum(each_attempt.get("cost_usd") or 0 for each_attempt in all_attempts)


def _committed_usd(all_attempts: list[dict], call_cost_usd: float) -> float:
    return sum(
        call_cost_usd
        if each_attempt.get("cost_usd") is None
        else each_attempt["cost_usd"]
        for each_attempt in all_attempts
    )


def _fresh_attempt(
    each_case: dict,
    repeat: int,
    settings: argparse.Namespace,
    skill_text: str,
    committed_usd: float,
) -> dict:
    if committed_usd + settings.call_cost_usd > settings.max_cost_usd:
        return {
            "id": attempt_id(each_case, repeat),
            "case": each_case["id"],
            "repeat": repeat,
            "mode": "fresh_skill_text_with_session_record",
            "status": "infra_error",
            "failure": BATCH_COST_FAILURE,
        }
    return execute(each_case, repeat, settings, settings.output, skill_text)


def _run_attempts(
    all_cases: list[dict], settings: argparse.Namespace, skill_text: str
) -> list[dict]:
    handoff_by_attempt_id = (
        json.loads(settings.responses.read_text(encoding="utf-8"))
        if settings.mode == "replay"
        else {}
    )
    all_attempts: list[dict] = []
    for each_case, each_repeat in itertools.product(
        all_cases, range(1, settings.repeats + 1)
    ):
        each_attempt = (
            _fresh_attempt(
                each_case,
                each_repeat,
                settings,
                skill_text,
                _committed_usd(all_attempts, settings.call_cost_usd),
            )
            if settings.mode == "live"
            else replay(each_case, each_repeat, handoff_by_attempt_id)
        )
        all_attempts.append(each_attempt)
        with (settings.output / "results.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(each_attempt) + NEWLINE)
        if settings.mode == "live" and each_attempt["status"] == "infra_error":
            break
    return all_attempts


def _source_revision() -> str:
    try:
        revision_call = subprocess.run(
            ALL_REVISION_COMMAND,
            cwd=SUITE_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=METADATA_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return revision_call.stdout.strip()


def _summary_by_case(all_attempts: list[dict]) -> dict:
    return {
        each_case_id: summarize(
            [
                each_attempt
                for each_attempt in all_attempts
                if each_attempt["case"] == each_case_id
            ]
        )
        for each_case_id in sorted(
            {each_attempt["case"] for each_attempt in all_attempts}
        )
    }


def _write_handoffs(all_attempts: list[dict], record_root: Path) -> None:
    handoff_by_attempt_id = {
        each_attempt["id"]: each_attempt["handoff"]
        for each_attempt in all_attempts
        if "handoff" in each_attempt
    }
    if handoff_by_attempt_id:
        (record_root / "responses.json").write_text(
            json.dumps(handoff_by_attempt_id, indent=JSON_INDENT) + NEWLINE,
            encoding="utf-8",
        )


def _write_report(
    all_attempts: list[dict], settings: argparse.Namespace, skill_text: str
) -> None:
    is_live = settings.mode == "live"
    summary_by_key = {
        "mode": settings.mode,
        "arm": settings.arm,
        "model": settings.model if is_live else None,
        "effort": settings.effort if is_live else None,
        "dataset_sha256": digest((SUITE_ROOT / CASES_FILE_NAME).read_bytes()),
        "skill_sha256": digest(skill_text.encode()) if is_live else None,
        "summary": summarize(all_attempts),
        "by_case": _summary_by_case(all_attempts),
        "cost_usd": _spent_usd(all_attempts),
        "python": sys.version,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "source_revision": _source_revision(),
    }
    _write_handoffs(all_attempts, settings.output)
    report_text = json.dumps(summary_by_key, indent=JSON_INDENT)
    (settings.output / "summary.json").write_text(
        report_text + NEWLINE, encoding="utf-8"
    )
    logger.info("%s", report_text)


def evaluation_exit_code(all_attempts: list[dict]) -> int:
    """Return failure when an attempt is missing or was not scored.

    A scored handoff that fails a check still exits zero. The check scores
    are the measurement, and the baseline arm is expected to fail some.

    Args:
        all_attempts: Attempt records to assess.

    Returns:
        Zero when every attempt was scored and one otherwise.
    """
    return (
        0
        if all_attempts
        and all(each_attempt["status"] == "scored" for each_attempt in all_attempts)
        else 1
    )


def main() -> int:
    """Run controller validation or a bounded evaluation.

    Returns:
        Process exit status.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = _parse_arguments()
    all_cases = cases()
    for each_case in all_cases:
        validate_controls(each_case)
    if settings.mode == "validate":
        logger.info(
            "cases=%s good_controls=%s broken_controls=%s model_calls=0",
            len(all_cases),
            len(all_cases),
            sum(len(broken_controls(each_case)) for each_case in all_cases),
        )
        return 0
    _validate_settings(settings)
    skill_text = _skill_text(settings)
    settings.output.mkdir(parents=True)
    all_attempts = _run_attempts(all_cases, settings, skill_text)
    _write_report(all_attempts, settings, skill_text)
    return evaluation_exit_code(all_attempts)


if __name__ == "__main__":
    raise SystemExit(main())
