"""Build synthetic eval roots with two arms and run the comparison command."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from token_table_support.tests.sample_tree import add_trial, make_record, write_jsonl

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "compare_arms.py"
SEPARATED_BASELINE = [1000, 1100, 1200, 1300, 1400]
SEPARATED_TREATMENT = [100, 110, 120, 130, 140]
OVERLAPPING_TREATMENT = [1000, 1050, 1150, 1250, 1350]
SAMPLE_ACCOUNT_DIGEST = "a0a0a0a0a0a0"
SAMPLE_GRADER_DIGEST = "c0c0c0c0c0c0"


def add_arm(
    root: Path,
    all_manifest_rows: list[dict[str, object]],
    arm: str,
    inputs_by_task: Mapping[str, Sequence[int]],
    *,
    fails_by_task: Mapping[str, int] | None = None,
    account_digest: str | None = SAMPLE_ACCOUNT_DIGEST,
    grader_digest: str | None = SAMPLE_GRADER_DIGEST,
    **all_row_fields: object,
) -> None:
    """Add one trial per listed cumulative input, failing the first ``fails_by_task[task]`` trials.

    Each trial also gets a provenance line naming ``account_digest`` and ``grader_digest``, or none when
    ``account_digest`` is None; a None ``grader_digest`` leaves that key out.
    """
    for each_task_id, all_inputs in inputs_by_task.items():
        fail_count = (fails_by_task or {}).get(each_task_id, 0)
        for each_index, each_input in enumerate(all_inputs):
            add_trial(
                root,
                all_manifest_rows,
                [make_record("m1", model=str(all_row_fields.get("model", "model-a")), uncached=each_input)],
                arm=arm,
                task_id=each_task_id,
                trial_id=f"t{each_index + 1}",
                outcome="fail" if each_index < fail_count else "pass",
                **all_row_fields,
            )
            if account_digest is not None:
                all_grader_fields = {} if grader_digest is None else {"grader_digest": grader_digest}
                add_provenance_line(
                    root,
                    str(all_row_fields.get("harness", "h")),
                    arm,
                    each_task_id,
                    f"t{each_index + 1}",
                    account_digest,
                    **all_grader_fields,
                )


def add_provenance_line(
    root: Path, harness: str, arm: str, task_id: str, trial_id: str, account_digest: str, **all_extra_fields: object
) -> None:
    log_path = root / "run_logs" / harness / f"{arm}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    line = {"task_id": task_id, "trial_id": trial_id, "account_digest": account_digest, **all_extra_fields}
    with log_path.open("ab") as log_file:
        log_file.write((json.dumps(line) + "\n").encode("utf-8"))


def build_pair_root(
    root: Path,
    baseline_inputs: Mapping[str, Sequence[int]],
    treatment_inputs: Mapping[str, Sequence[int]],
    *,
    baseline_fails: Mapping[str, int] | None = None,
    treatment_fails: Mapping[str, int] | None = None,
) -> list[dict[str, object]]:
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(root, all_manifest_rows, "base", baseline_inputs, fails_by_task=baseline_fails)
    add_arm(root, all_manifest_rows, "treat", treatment_inputs, fails_by_task=treatment_fails)
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    return all_manifest_rows


def tasks_of(*all_task_inputs: Sequence[int]) -> dict[str, Sequence[int]]:
    return {f"task-{each_index + 1}": each_inputs for each_index, each_inputs in enumerate(all_task_inputs)}


def run_compare(root: Path, *all_flags: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root), *all_flags],
        capture_output=True,
        text=True,
        check=False,
    )


def run_pair(root: Path, *all_flags: str, treatment: str = "treat") -> subprocess.CompletedProcess[str]:
    return run_compare(root, "--harness", "h", "--baseline", "base", "--treatment", treatment, *all_flags)


def write_ladder_file(root: Path, pooled_minimum: object = "4/5", task_minimum: object = "3/5") -> None:
    """Write a ``ladder.json`` of the shape the pre-registration commits, with the two thresholds given."""
    ladder_document = {
        "steps": [
            {"ladder_step": 1, "model": "claude-sonnet-5-5", "reasoning_effort": "medium"},
            {"ladder_step": 2, "model": "claude-opus-5-5", "reasoning_effort": "medium"},
            {"ladder_step": 3, "model": "claude-fable-5-2", "reasoning_effort": "high"},
        ],
        "baseline_too_weak": {
            "pooled_pass_fraction_minimum": pooled_minimum,
            "task_pass_fraction_minimum": task_minimum,
        },
    }
    (root / "ladder.json").write_bytes((json.dumps(ladder_document) + "\n").encode("utf-8"))


def write_arms_file(root: Path, all_entries: Sequence[Mapping[str, object]]) -> None:
    """Write an ``arms.json`` holding the given arm definitions."""
    (root / "arms.json").write_bytes((json.dumps({"arms": list(all_entries)}) + "\n").encode("utf-8"))


def build_ladder_pair_root(
    root: Path,
    task_count: int,
    *,
    baseline_fails: Mapping[str, int] | None = None,
    treatment_fails: Mapping[str, int] | None = None,
    baseline: str = "baseline-s1",
    treatment: str = "lean-s1",
) -> list[dict[str, object]]:
    """Write a two-arm ladder root of ``task_count`` five-trial tasks and its ``ladder.json``."""
    all_manifest_rows: list[dict[str, object]] = []
    all_baseline_inputs = tasks_of(*[SEPARATED_BASELINE] * task_count)
    all_treatment_inputs = tasks_of(*[SEPARATED_TREATMENT] * task_count)
    add_arm(root, all_manifest_rows, baseline, all_baseline_inputs, fails_by_task=baseline_fails)
    add_arm(root, all_manifest_rows, treatment, all_treatment_inputs, fails_by_task=treatment_fails)
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    write_ladder_file(root)
    return all_manifest_rows


def one_fail_per_task(task_count: int) -> dict[str, int]:
    return {f"task-{each_index + 1}": 1 for each_index in range(task_count)}


REFERENCE_INPUTS = [500, 510, 520, 530, 540]
STACKED_INPUTS = [450, 455, 460, 465, 470]


def build_reference_root(
    root: Path,
    *,
    reference_fails: Mapping[str, int] | None = None,
    stacked_fails: Mapping[str, int] | None = None,
    all_stacked_fields: Mapping[str, object] | None = None,
) -> list[dict[str, object]]:
    """Write a step-1 root with ``ladder.json`` and ``arms.json``.

    The arms are baseline-s1, lean-prefix-s1, batched-turns-s1 declaring
    lean-prefix-s1 as its reference, and output-hygiene-s1 declaring none.
    """
    all_manifest_rows: list[dict[str, object]] = []
    add_arm(root, all_manifest_rows, "baseline-s1", tasks_of(SEPARATED_BASELINE))
    add_arm(root, all_manifest_rows, "lean-prefix-s1", tasks_of(REFERENCE_INPUTS), fails_by_task=reference_fails)
    add_arm(
        root,
        all_manifest_rows,
        "batched-turns-s1",
        tasks_of(STACKED_INPUTS),
        fails_by_task=stacked_fails,
        **dict(all_stacked_fields or {}),
    )
    add_arm(root, all_manifest_rows, "output-hygiene-s1", tasks_of(STACKED_INPUTS))
    write_jsonl(root / "trials.jsonl", all_manifest_rows)
    write_ladder_file(root)
    write_arms_file(
        root,
        [
            {"harness": "h", "arm": "baseline-s1", "ladder_step": 1},
            {"harness": "h", "arm": "lean-prefix-s1", "ladder_step": 1},
            {"harness": "h", "arm": "batched-turns-s1", "ladder_step": 1, "reference_arm": "lean-prefix-s1"},
            {"harness": "h", "arm": "output-hygiene-s1", "ladder_step": 1},
        ],
    )
    return all_manifest_rows
