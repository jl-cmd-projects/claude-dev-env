from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ..config.witness_constants import (
    DEFAULT_MAX_GENERATED_INPUTS_PER_TARGET,
    DEFAULT_RANDOM_SEED,
    EXECUTION_TIMEOUT_SECONDS,
    PROBE_TIMEOUT_SECONDS,
    SYMBOL_STATUS_MODIFIED,
)
from .corpus import load_recorded_inputs
from .inputs import generate_inputs_for_target
from .judge import classify_request_intent, render_verdict
from .models import (
    BehaviorChange,
    CallableTarget,
    ProbeDefinition,
    WitnessReport,
)
from .runner import compare_probe_side_by_side, compare_target_side_by_side
from .targets import discover_changed_targets
from .visual import compare_visual_files
from .worktree import (
    ChangedFile,
    list_changed_files,
    load_probe_definitions_checked,
    open_worktree_pair,
    resolve_revision,
    safe_join_in_root,
)


def run_change_witness(
    repository_path: Path,
    base_revision: str,
    head_revision: str,
    request_text: str,
    artifact_directory: Path | None = None,
    max_generated: int = DEFAULT_MAX_GENERATED_INPUTS_PER_TARGET,
    seed: int = DEFAULT_RANDOM_SEED,
) -> WitnessReport:
    """Run old and new revisions side by side and produce a single witness verdict.

    Args:
        repository_path: Path to the git repository root.
        base_revision: Git ref or SHA for the old code.
        head_revision: Git ref or SHA for the new code.
        request_text: Pull request title and description of requested behavior.
        artifact_directory: Optional directory to save visual diff artifacts.
        max_generated: Maximum generated inputs per changed callable target.
        seed: Deterministic random seed for input synthesis.

    Returns:
        A complete WitnessReport containing behavioral diffs, visual diffs, and verdict.
    """
    resolved_base = resolve_revision(repository_path, base_revision)
    resolved_head = resolve_revision(repository_path, head_revision)
    all_changed = list_changed_files(repository_path, resolved_base, resolved_head)
    with open_worktree_pair(repository_path, resolved_base, resolved_head) as pair:
        return _evaluate_worktree_pair(
            pair.base_path,
            pair.head_path,
            resolved_base,
            resolved_head,
            request_text,
            all_changed,
            artifact_directory,
            max_generated,
            seed,
        )


def _evaluate_worktree_pair(
    base_root: Path,
    head_root: Path,
    base_revision: str,
    head_revision: str,
    request_text: str,
    all_changed: Sequence[ChangedFile],
    artifact_directory: Path | None,
    max_generated: int,
    seed: int,
) -> WitnessReport:
    discovery = discover_changed_targets(base_root, head_root, all_changed)
    executed_count, all_behavior_changes, all_unobservable = _execute_discovered_targets(
        base_root, head_root, discovery.all_targets, discovery.all_unobservable_files, max_generated, seed
    )
    all_visual_paths = list(discovery.all_visual_files)
    probe_executed, probe_changes, probe_images, covered_prefixes, failed_probes = (
        _run_matching_probes(base_root, head_root, all_changed)
    )
    executed_count += probe_executed
    all_behavior_changes.extend(probe_changes)
    all_visual_paths.extend(probe_images)
    all_unobservable.extend(failed_probes)
    all_remaining_gaps = _filter_covered_gaps(all_unobservable, covered_prefixes)
    visual_summary = compare_visual_files(
        base_root, head_root, tuple(dict.fromkeys(all_visual_paths)), artifact_directory
    )
    request_intent = classify_request_intent(request_text)
    all_hard_errors = (*discovery.all_syntax_errors, *visual_summary.all_corrupt_head_images)
    verdict = render_verdict(
        request_text,
        executed_count,
        all_behavior_changes,
        visual_summary.all_changes,
        all_hard_errors,
        all_remaining_gaps,
        request_intent=request_intent,
    )
    return WitnessReport(
        base_revision=base_revision,
        head_revision=head_revision,
        request_text=request_text,
        request_intent=request_intent,
        all_changed_files=tuple(each_file.relative_path for each_file in all_changed),
        executed_input_count=executed_count,
        all_behavior_changes=tuple(all_behavior_changes),
        all_visual_changes=visual_summary.all_changes,
        all_unobservable_targets=all_remaining_gaps,
        verdict=verdict,
    )


def _execute_discovered_targets(
    base_root: Path,
    head_root: Path,
    all_targets: Sequence[CallableTarget],
    all_initial_gaps: Sequence[str],
    max_generated: int,
    seed: int,
) -> tuple[int, list[BehaviorChange], list[str]]:
    all_modified_targets = [
        each_target
        for each_target in all_targets
        if each_target.change_status == SYMBOL_STATUS_MODIFIED
    ]
    all_recorded = (
        load_recorded_inputs(base_root, all_modified_targets)
        if all_modified_targets
        else ()
    )
    all_behavior_changes: list[BehaviorChange] = []
    all_unobservable = list(all_initial_gaps)
    executed_count = 0
    for each_target in all_targets:
        if each_target.change_status != SYMBOL_STATUS_MODIFIED:
            all_unobservable.append(f"{each_target.target_label} ({each_target.change_status})")
            continue
        all_inputs = generate_inputs_for_target(
            each_target, all_recorded, max_generated=max_generated, seed=seed
        )
        summary = compare_target_side_by_side(
            base_root, head_root, each_target, all_inputs, EXECUTION_TIMEOUT_SECONDS
        )
        if summary.was_observable or summary.all_changes:
            executed_count += len(all_inputs)
        all_behavior_changes.extend(summary.all_changes)
        if not summary.was_observable:
            all_unobservable.append(each_target.target_label)
        elif each_target.has_signature_change:
            all_unobservable.append(f"{each_target.target_label} (signature changed)")
    return executed_count, all_behavior_changes, all_unobservable


def _probe_artifact_images_present(
    base_root: Path,
    head_root: Path,
    probe: ProbeDefinition,
) -> bool:
    if not probe.all_artifact_image_paths:
        return True
    resolved_base = base_root.resolve()
    resolved_head = head_root.resolve()
    for each_image in probe.all_artifact_image_paths:
        base_image = safe_join_in_root(resolved_base, each_image)
        head_image = safe_join_in_root(resolved_head, each_image)
        has_base = base_image is not None and base_image.is_file()
        has_head = head_image is not None and head_image.is_file()
        if not (has_base or has_head):
            return False
    return True


def _run_matching_probes(
    base_root: Path,
    head_root: Path,
    all_changed: Sequence[ChangedFile],
) -> tuple[int, list[BehaviorChange], list[str], list[str], list[str]]:
    all_probes, config_error = load_probe_definitions_checked(base_root)
    if config_error is not None:
        return 0, [], [], [], [config_error]
    if not all_probes:
        return 0, [], [], [], []
    all_changed_paths = tuple(each_file.relative_path for each_file in all_changed)
    executed_count = 0
    all_changes: list[BehaviorChange] = []
    all_images: list[str] = []
    all_covered_prefixes: list[str] = []
    all_failed_probes: list[str] = []
    for each_probe in all_probes:
        if not _probe_matches_paths(each_probe, all_changed_paths):
            continue
        executed_count += 1
        probe_summary = compare_probe_side_by_side(
            base_root, head_root, each_probe, PROBE_TIMEOUT_SECONDS
        )
        if probe_summary.change is not None:
            all_changes.append(probe_summary.change)
        if probe_summary.did_succeed_on_either_side:
            all_images.extend(each_probe.all_artifact_image_paths)
            if _probe_artifact_images_present(base_root, head_root, each_probe):
                all_covered_prefixes.extend(each_probe.all_path_prefixes)
            else:
                all_failed_probes.append(f"probe::{each_probe.name} (missing images)")
        else:
            all_failed_probes.append(f"probe::{each_probe.name}")
    return executed_count, all_changes, all_images, all_covered_prefixes, all_failed_probes


def _matches_path_prefix(candidate_path: str, prefix: str) -> bool:
    normalized_path = candidate_path.replace("\\", "/")
    normalized_prefix = prefix.replace("\\", "/").rstrip("/")
    if not normalized_prefix:
        return False
    return normalized_path == normalized_prefix or normalized_path.startswith(
        normalized_prefix + "/"
    )


def _probe_matches_paths(
    probe: ProbeDefinition,
    all_changed_paths: Sequence[str],
) -> bool:
    if not probe.all_path_prefixes:
        return True
    return any(
        _matches_path_prefix(each_path, each_prefix)
        for each_path in all_changed_paths
        for each_prefix in probe.all_path_prefixes
    )


def _filter_covered_gaps(
    all_unobservable: Sequence[str],
    all_covered_prefixes: Sequence[str],
) -> tuple[str, ...]:
    if not all_covered_prefixes:
        return tuple(all_unobservable)
    return tuple(
        each_path
        for each_path in all_unobservable
        if "::" in each_path
        or not any(
            _matches_path_prefix(each_path, each_prefix)
            for each_prefix in all_covered_prefixes
        )
    )
