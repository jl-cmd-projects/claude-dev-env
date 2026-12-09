"""Compare a baseline arm with a treatment arm of one harness under the pre-registered rule.

::

    python compare_arms.py --harness H --baseline B --treatment T            -> report on stdout, exit 0
    python compare_arms.py --harness H --baseline B --treatment T --write    -> section written to comparisons.md
    python compare_arms.py --write     -> every committed and every required section regenerated;
                                          title line only when there is none
    python compare_arms.py --check     -> exit 0 when every committed and every required section
                                          regenerates byte for byte, exit 1 with a diff
    any invalid input                  -> exit 2, stderr names the offending path or manifest row

A section is required for every arm with trials in ``trials.jsonl`` whose
harness also holds trials of the baseline arm of the same model-ladder step
(``comparison_support.ladder``): ``<harness>: baseline-s1 versus <arm>-s1`` for
a step-1 arm, and ``<harness>: baseline versus <arm>`` for a legacy arm. A
legacy arm never pairs with a ladder arm, and arms of two steps never pair. An
arm whose ``arms.json`` entry names a ``reference_arm`` that holds trials also
needs ``<harness>: <reference_arm> versus <arm>``, the reference in the
baseline role. ``--check`` exits 1 and names each required section the file lacks, so a treatment arm with trials and no
section, or a deleted section, fails. ``--write`` with a triple writes that
section and keeps the others as committed. ``--write`` with no triple
regenerates every committed section and adds every required one; with none,
as before any treatment arm holds data, it writes the title line alone, so
``--check`` exits 0 on that file.

When any ladder step holds a trial, the file ends with a ladder summary
(``comparison_support.ladder_summary``) regenerated on every write: each
pair's verdict and whether its step failed.

The rule lives in ``comparison_support.decision``. A ``comparisons.md`` that is
a symbolic link or not a regular file is invalid input under ``--write`` and
``--check``. Writes are UTF-8 bytes with LF line endings.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from comparison_support.arm_samples import load_arm_pair
from comparison_support.config.constants import COMPARISONS_FILE_NAME
from comparison_support.decision import compare
from comparison_support.ladder import (
    arm_step,
    baseline_arm_of,
    load_defined_arms,
    load_ladder_steps,
    load_reference_arms,
)
from comparison_support.ladder_summary import render_ladder_summary
from comparison_support.report import render_comparison
from comparison_support.sections import (
    SectionKey,
    compose_sections,
    drift_diff,
    parse_sections,
    section_heading,
)
from token_table_support.config.constants import (
    DRIFT_EXIT_CODE,
    INVALID_INPUT_EXIT_CODE,
    TEXT_ENCODING,
)
from token_table_support.console import escape_unencodable_stdout
from token_table_support.records import TableBuildRunFatal, load_trials, read_utf8_text

report_logger = logging.getLogger("compare_arms.report")
error_logger = logging.getLogger("compare_arms")


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare two arms of one harness.")
    parser.add_argument("--harness")
    parser.add_argument("--baseline")
    parser.add_argument("--treatment")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--write", action="store_true", help="write this comparison's section")
    mode_group.add_argument("--check", action="store_true", help="exit 1 with a diff on drift")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parsed = parser.parse_args()
    all_triple = (parsed.harness, parsed.baseline, parsed.treatment)
    if parsed.check and any(each is not None for each in all_triple):
        parser.error("--check regenerates every section and takes no --harness, --baseline or --treatment")
    is_whole_file_write = parsed.write and all(each is None for each in all_triple)
    if not parsed.check and not is_whole_file_write and any(each is None for each in all_triple):
        parser.error("--harness, --baseline and --treatment are required without --check, or all omitted with --write")
    return parsed


def _configure_logging() -> None:
    escape_unencodable_stdout()
    report_handler = logging.StreamHandler(sys.stdout)
    report_handler.terminator = ""
    report_logger.addHandler(report_handler)
    report_logger.setLevel(logging.INFO)
    report_logger.propagate = False
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)


def _regenerated_section(root: Path, key: SectionKey) -> str:
    arm_pair = load_arm_pair(root, key.harness, key.baseline, key.treatment)
    return render_comparison(compare(arm_pair), arm_pair.is_reference_pair)


def _require_plain_file(comparisons_path: Path) -> None:
    if comparisons_path.is_symlink():
        raise TableBuildRunFatal(f"{COMPARISONS_FILE_NAME}: is a symbolic link")
    if comparisons_path.exists() and not comparisons_path.is_file():
        raise TableBuildRunFatal(f"{COMPARISONS_FILE_NAME}: is not a regular file")


def _committed_text(comparisons_path: Path) -> str:
    if not comparisons_path.is_file():
        return ""
    return read_utf8_text(comparisons_path, COMPARISONS_FILE_NAME)


def required_section_keys(root: Path) -> set[SectionKey]:
    """Return the sections every treatment arm with trials needs: against its step's baseline and its reference.

    Args:
        root: Eval root holding ``trials.jsonl`` and, when the ladder runs, ``arms.json``.

    Returns:
        ``(harness, baseline arm, arm)`` for every arm that is not a baseline
        and whose harness holds trials of the baseline arm of the same step,
        and ``(harness, reference arm, arm)`` for every arm whose ``arms.json``
        entry names a ``reference_arm`` with trials in the same harness.

    Raises:
        TableBuildRunFatal: The manifest fails the table builder's checks, or
            ``comparison_support.ladder`` refuses an arm's step or reference.
    """
    step_by_arm = load_ladder_steps(root)
    arm_names_by_harness: dict[str, set[str]] = {}
    for each_trial in load_trials(root):
        arm_names_by_harness.setdefault(each_trial.harness, set()).add(each_trial.arm)
    reference_by_arm = load_reference_arms(root)
    all_keys: set[SectionKey] = set()
    for each_harness, each_harness_arm_names in arm_names_by_harness.items():
        for each_arm in each_harness_arm_names:
            baseline_arm = baseline_arm_of(each_harness, each_arm, each_harness_arm_names, step_by_arm)
            if baseline_arm is not None:
                all_keys.add(SectionKey(each_harness, baseline_arm, each_arm))
            reference_arm = reference_by_arm.get((each_harness, each_arm))
            if reference_arm in each_harness_arm_names:
                all_keys.add(SectionKey(each_harness, reference_arm, each_arm))
    return all_keys


def _regenerated_sections(root: Path, comparisons_path: Path) -> dict[SectionKey, str]:
    all_keys = set(parse_sections(_committed_text(comparisons_path))) | required_section_keys(root)
    return {each_key: _regenerated_section(root, each_key) for each_key in all_keys}


def planned_treatment_arms(root: Path) -> dict[tuple[str, int], frozenset[str]]:
    """Return the treatment arms planned for each ladder step that holds a trial.

    Args:
        root: Eval root holding ``trials.jsonl`` and, when the ladder runs, ``arms.json``.

    Returns:
        ``(harness, step)`` to every arm of that step that is not a baseline:
        the step's arms with trials and every ``arms.json`` arm of that step,
        whether its step comes from ``ladder_step`` or from its name, for each
        step with at least one trial.

    Raises:
        TableBuildRunFatal: The manifest fails the table builder's checks, or
            ``comparison_support.ladder`` refuses an arm's step.
    """
    step_by_arm = load_ladder_steps(root)
    all_arm_keys = {(each.harness, each.arm) for each in load_trials(root)}
    all_active_steps = {
        (each_harness, each_step)
        for each_harness, each_arm in all_arm_keys
        if (each_step := arm_step(each_harness, each_arm, step_by_arm).ladder_step) is not None
    }
    planned_by_step: dict[tuple[str, int], set[str]] = {each_step: set() for each_step in all_active_steps}
    for each_harness, each_arm in all_arm_keys | load_defined_arms(root):
        identity = arm_step(each_harness, each_arm, step_by_arm)
        step_key = (each_harness, identity.ladder_step)
        if identity.ladder_step is not None and not identity.is_baseline and step_key in planned_by_step:
            planned_by_step[(each_harness, identity.ladder_step)].add(each_arm)
    return {each_step: frozenset(all_arms) for each_step, all_arms in planned_by_step.items()}


def _composed_text(root: Path, text_by_key: dict[SectionKey, str]) -> str:
    step_by_arm = load_ladder_steps(root)
    step_by_key = {
        each_key: arm_step(each_key.harness, each_key.baseline, step_by_arm).ladder_step for each_key in text_by_key
    }
    reference_by_arm = load_reference_arms(root)
    all_reference_keys = frozenset(
        each_key for each_key in text_by_key if reference_by_arm.get((each_key.harness, each_key.treatment)) == each_key.baseline
    )
    summary_text = render_ladder_summary(text_by_key, step_by_key, planned_treatment_arms(root), all_reference_keys)
    return compose_sections(text_by_key, summary_text)


def _write(root: Path, comparisons_path: Path, key: SectionKey | None) -> int:
    if key is None:
        text_by_key = _regenerated_sections(root, comparisons_path)
    else:
        text_by_key = parse_sections(_committed_text(comparisons_path))
        text_by_key[key] = _regenerated_section(root, key)
    try:
        comparisons_path.write_bytes(_composed_text(root, text_by_key).encode(TEXT_ENCODING))
    except OSError as error:
        raise TableBuildRunFatal(f"{COMPARISONS_FILE_NAME}: cannot be written ({error.strerror})") from error
    return 0


def _check(root: Path, comparisons_path: Path) -> int:
    if not comparisons_path.is_file():
        error_logger.error("%s: committed comparisons file is missing", COMPARISONS_FILE_NAME)
        return DRIFT_EXIT_CODE
    committed_text = _committed_text(comparisons_path)
    regenerated_text = _composed_text(root, _regenerated_sections(root, comparisons_path))
    if committed_text == regenerated_text:
        return 0
    all_missing = sorted(required_section_keys(root) - set(parse_sections(committed_text)))
    for each_missing in all_missing:
        error_logger.error("%s: lacks the section %r of an arm with trials", COMPARISONS_FILE_NAME, section_heading(each_missing))
    report_logger.info("%s", drift_diff(committed_text, regenerated_text))
    return DRIFT_EXIT_CODE


def _run(parsed: argparse.Namespace) -> int:
    root: Path = parsed.root
    comparisons_path = root / COMPARISONS_FILE_NAME
    if parsed.write or parsed.check:
        _require_plain_file(comparisons_path)
    if parsed.check:
        return _check(root, comparisons_path)
    if parsed.write and parsed.harness is None:
        return _write(root, comparisons_path, None)
    key = SectionKey(parsed.harness, parsed.baseline, parsed.treatment)
    if parsed.write:
        return _write(root, comparisons_path, key)
    report_logger.info("%s", _regenerated_section(root, key))
    return 0


def _exit_code(parsed: argparse.Namespace) -> int:
    try:
        return _run(parsed)
    except TableBuildRunFatal as error:
        error_logger.error("%s", error)
    except OSError as error:
        error_logger.error("%s: %s", error.filename or parsed.root, error.strerror or error)
    return INVALID_INPUT_EXIT_CODE


def main() -> int:
    """Print, write or check comparisons.

    Returns:
        0 on success, 1 on drift under ``--check``, 2 on invalid input.
    """
    parsed = _parse_arguments()
    _configure_logging()
    return _exit_code(parsed)


if __name__ == "__main__":
    sys.exit(main())
