from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from ..config.witness_constants import (
    BROKEN_EXIT_CODE,
    DEFAULT_MAX_GENERATED_INPUTS_PER_TARGET,
    DEFAULT_RANDOM_SEED,
    ERROR_EXIT_CODE,
    NEWLINE_SEPARATOR,
    QUESTION_EXIT_CODE,
    SAFE_EXIT_CODE,
)
from .engine import run_change_witness
from .judge import format_input
from .models import VerdictKind, WitnessReport
from .worktree import GitWorktreeError


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for the change witness tool.

    Returns:
        Configured ArgumentParser instance.
    """
    parser = argparse.ArgumentParser(
        description="Run old and new revisions side by side and emit one witness verdict."
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Git repository path.")
    parser.add_argument("--base", required=True, help="Base git ref or SHA (old code).")
    parser.add_argument("--head", required=True, help="Head git ref or SHA (new code).")
    parser.add_argument("--request", default="", help="Pull request title and body text.")
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        default=None,
        help="Optional directory to write before/after visual comparison PNGs.",
    )
    parser.add_argument(
        "--max-generated",
        type=int,
        default=DEFAULT_MAX_GENERATED_INPUTS_PER_TARGET,
        help="Maximum generated inputs per changed callable.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_RANDOM_SEED,
        help="Deterministic seed for generated inputs.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="should_emit_json",
        help="Emit the full WitnessReport as JSON.",
    )
    return parser


def exit_code_for_verdict(verdict_kind: VerdictKind) -> int:
    """Map one VerdictKind to its process exit status.

    Args:
        verdict_kind: Final verdict kind.

    Returns:
        Exit status code: 0 for safe, 1 for broken, 3 for question.
    """
    if verdict_kind == VerdictKind.SAFE:
        return SAFE_EXIT_CODE
    if verdict_kind == VerdictKind.BROKEN:
        return BROKEN_EXIT_CODE
    return QUESTION_EXIT_CODE


def format_report_text(report: WitnessReport) -> str:
    """Render one WitnessReport as concise plain-text lines.

    Args:
        report: Completed WitnessReport.

    Returns:
        Multi-line summary starting with the verdict line.
    """
    verdict = report.verdict
    all_lines = [
        f"{verdict.kind.value.upper()} :: {verdict.summary}",
        f"inputs_executed: {report.executed_input_count}",
        f"behavior_changes: {len(report.all_behavior_changes)}",
        f"visual_changes: {len(report.all_visual_changes)}",
    ]
    if verdict.failing_input is not None:
        all_lines.append(
            f"failing_input: {verdict.failing_input.target_label}{format_input(verdict.failing_input)}"
        )
    if verdict.before_summary is not None:
        all_lines.append(f"before: {verdict.before_summary}")
    if verdict.after_summary is not None:
        all_lines.append(f"after: {verdict.after_summary}")
    if verdict.question is not None:
        all_lines.append(f"question: {verdict.question}")
    if verdict.all_visual_changes and verdict.all_visual_changes[0].comparison_image_path:
        all_lines.append(
            f"comparison_image: {verdict.all_visual_changes[0].comparison_image_path}"
        )
    return NEWLINE_SEPARATOR.join(all_lines)


def serialize_report_json(report: WitnessReport) -> str:
    """Serialize one WitnessReport to formatted JSON.

    Args:
        report: Completed WitnessReport.

    Returns:
        Indented JSON string.
    """
    return json.dumps(asdict(report), indent=2, default=str)


def main(all_arguments: Sequence[str] | None = None) -> int:
    """Run the change witness CLI and print its verdict.

    Args:
        all_arguments: Optional command-line arguments without program name.

    Returns:
        Process exit status code.
    """
    parsed = build_parser().parse_args(all_arguments)
    try:
        report = run_change_witness(
            repository_path=parsed.repo.resolve(),
            base_revision=parsed.base,
            head_revision=parsed.head,
            request_text=parsed.request,
            artifact_directory=parsed.artifacts_dir,
            max_generated=parsed.max_generated,
            seed=parsed.seed,
        )
    except (GitWorktreeError, OSError, UnicodeError, ValueError) as failure:
        print(f"ERROR :: {failure}", file=sys.stderr)
        return ERROR_EXIT_CODE
    if parsed.should_emit_json:
        print(serialize_report_json(report))
    else:
        print(format_report_text(report))
    return exit_code_for_verdict(report.verdict.kind)
