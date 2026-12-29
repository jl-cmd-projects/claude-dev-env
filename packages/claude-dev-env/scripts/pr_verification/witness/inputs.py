from __future__ import annotations

import itertools
import json
import random
from collections.abc import Sequence

from ..config.witness_constants import (
    ALL_BOUNDARY_BOOLEANS,
    ALL_BOUNDARY_FLOATS,
    ALL_BOUNDARY_INTEGERS,
    ALL_BOUNDARY_STRINGS,
    ALL_MAPPING_HINT_TOKENS,
    ALL_SEQUENCE_HINT_TOKENS,
    CARTESIAN_PRODUCT_MULTIPLIER,
    DEFAULT_MAX_GENERATED_INPUTS_PER_TARGET,
    DEFAULT_OMISSION_MAX_COMBINATIONS,
    DEFAULT_OMISSION_SAMPLES_PER_PARAM,
    DEFAULT_RANDOM_SEED,
    PARAM_KIND_KWONLY,
    RANDOM_ATTEMPTS_MULTIPLIER,
)
from .models import CallableTarget, InputOrigin, ParameterSpec, WitnessInput


def generate_inputs_for_target(
    target: CallableTarget,
    all_recorded_inputs: Sequence[WitnessInput] = (),
    max_generated: int = DEFAULT_MAX_GENERATED_INPUTS_PER_TARGET,
    seed: int = DEFAULT_RANDOM_SEED,
) -> tuple[WitnessInput, ...]:
    """Build a deduplicated sequence of recorded and generated inputs for one target.

    Args:
        target: Changed callable target to generate inputs for.
        all_recorded_inputs: Pre-recorded or test-extracted inputs for this run.
        max_generated: Upper bound on synthesized inputs.
        seed: Deterministic random seed for multi-parameter combinations.

    Returns:
        Deduplicated tuple of WitnessInput entries.
    """
    all_inputs: list[WitnessInput] = []
    all_seen_keys: set[str] = set()
    all_candidates = [
        *[
            each_recorded
            for each_recorded in all_recorded_inputs
            if each_recorded.target_label == target.target_label
        ],
        *_synthesize_boundary_inputs(target, max_generated, seed),
    ]
    for each_candidate in all_candidates:
        dedupe_key = _input_dedupe_key(
            each_candidate.all_positional_arguments,
            each_candidate.all_keyword_arguments,
        )
        if dedupe_key not in all_seen_keys:
            all_seen_keys.add(dedupe_key)
            all_inputs.append(each_candidate)
    return tuple(all_inputs)


def _synthesize_boundary_inputs(
    target: CallableTarget,
    max_generated: int,
    seed: int,
) -> list[WitnessInput]:
    if not target.all_parameters:
        return [
            WitnessInput(
                target_label=target.target_label,
                origin=InputOrigin.GENERATED,
                all_positional_arguments=(),
                all_keyword_arguments=(),
                source_note="zero-arg",
            )
        ]

    all_generated: list[WitnessInput] = []
    if target.has_signature_change and target.all_base_parameters:
        all_generated.extend(_base_signature_inputs(target, seed))
    all_generated.extend(_default_omission_inputs(target))
    all_pools = [_samples_for_parameter(each_spec) for each_spec in target.all_parameters]
    remaining = max(0, max_generated - len(all_generated))
    all_combinations = _bounded_combinations(all_pools, remaining, seed)
    for each_index, each_combination in enumerate(all_combinations):
        positional, keywords = _split_by_parameter_kind(target.all_parameters, each_combination)
        all_generated.append(
            WitnessInput(
                target_label=target.target_label,
                origin=InputOrigin.GENERATED,
                all_positional_arguments=positional,
                all_keyword_arguments=keywords,
                source_note=f"boundary#{each_index}",
            )
        )
    return all_generated


def _base_signature_inputs(target: CallableTarget, seed: int) -> list[WitnessInput]:
    base_target = CallableTarget(
        module_path=target.module_path,
        module_name=target.module_name,
        symbol_name=target.symbol_name,
        all_parameters=target.all_base_parameters,
        change_status=target.change_status,
    )
    all_inputs = _default_omission_inputs(base_target)
    all_base_pools = [
        _samples_for_parameter(each_spec)[:DEFAULT_OMISSION_SAMPLES_PER_PARAM]
        for each_spec in target.all_base_parameters
    ]
    all_base_combos = _bounded_combinations(
        all_base_pools, DEFAULT_OMISSION_MAX_COMBINATIONS, seed
    )
    for each_index, each_combo in enumerate(all_base_combos):
        positional, keywords = _split_by_parameter_kind(target.all_base_parameters, each_combo)
        all_inputs.append(
            WitnessInput(
                target_label=target.target_label,
                origin=InputOrigin.GENERATED,
                all_positional_arguments=positional,
                all_keyword_arguments=keywords,
                source_note=f"base-sig#{each_index}",
            )
        )
    return all_inputs


def _default_omission_inputs(target: CallableTarget) -> list[WitnessInput]:
    if not any(each_spec.has_default for each_spec in target.all_parameters):
        return []
    all_required = [each_spec for each_spec in target.all_parameters if not each_spec.has_default]
    if not all_required:
        return [
            WitnessInput(
                target_label=target.target_label,
                origin=InputOrigin.GENERATED,
                all_positional_arguments=(),
                all_keyword_arguments=(),
                source_note="defaults-omitted#0",
            )
        ]
    all_pools = [
        _samples_for_parameter(each_spec)[:DEFAULT_OMISSION_SAMPLES_PER_PARAM]
        for each_spec in all_required
    ]
    all_combos = _bounded_combinations(
        all_pools, DEFAULT_OMISSION_MAX_COMBINATIONS, DEFAULT_RANDOM_SEED
    )
    all_inputs: list[WitnessInput] = []
    for each_index, each_combo in enumerate(all_combos):
        positional, keywords = _split_by_parameter_kind(all_required, each_combo)
        all_inputs.append(
            WitnessInput(
                target_label=target.target_label,
                origin=InputOrigin.GENERATED,
                all_positional_arguments=positional,
                all_keyword_arguments=keywords,
                source_note=f"defaults-omitted#{each_index}",
            )
        )
    return all_inputs


def _split_by_parameter_kind(
    all_parameters: Sequence[ParameterSpec],
    all_arguments: Sequence[object],
) -> tuple[tuple[object, ...], tuple[tuple[str, object], ...]]:
    all_positional: list[object] = []
    all_keywords: list[tuple[str, object]] = []
    for each_spec, each_bound in zip(all_parameters, all_arguments, strict=True):
        if each_spec.kind == PARAM_KIND_KWONLY:
            all_keywords.append((each_spec.name, each_bound))
        else:
            all_positional.append(each_bound)
    return tuple(all_positional), tuple(all_keywords)


def _samples_for_parameter(spec: ParameterSpec) -> tuple[object, ...]:
    normalized_hint = spec.type_hint.replace(" ", "").lower()
    is_optional = "none" in normalized_hint or "optional" in normalized_hint
    all_samples: list[object] = [None] if is_optional else []
    all_samples.extend(_samples_from_type_hint(normalized_hint, spec.name))
    return tuple(_dedupe_preserving_order(all_samples))


def _samples_from_type_hint(normalized_hint: str, parameter_name: str) -> tuple[object, ...]:
    if any(each_token in normalized_hint for each_token in ALL_MAPPING_HINT_TOKENS):
        return ({}, {"key": "alpha"}, {"": 0, "count": 1})
    if any(each_token in normalized_hint for each_token in ALL_SEQUENCE_HINT_TOKENS):
        return ([], [0], [1, -1], ["", "alpha"])
    if "bool" in normalized_hint:
        return ALL_BOUNDARY_BOOLEANS
    if "int" in normalized_hint and "float" not in normalized_hint:
        return ALL_BOUNDARY_INTEGERS
    if "float" in normalized_hint:
        return ALL_BOUNDARY_FLOATS
    if "str" in normalized_hint:
        return ALL_BOUNDARY_STRINGS
    return _infer_samples_from_name(parameter_name)


def _infer_samples_from_name(parameter_name: str) -> tuple[object, ...]:
    lowered = parameter_name.lower()
    if any(each_token in lowered for each_token in ("count", "index", "limit", "size", "num", "age", "max", "min")):
        return ALL_BOUNDARY_INTEGERS
    if any(each_token in lowered for each_token in ("ratio", "rate", "score", "weight", "threshold")):
        return ALL_BOUNDARY_FLOATS
    if any(each_token in lowered for each_token in ("is_", "has_", "should_", "flag", "enabled")):
        return ALL_BOUNDARY_BOOLEANS
    if any(each_token in lowered for each_token in ("items", "all_", "list", "entries", "records", "lines", "tokens")):
        return ([], [1], [1, 2], ["a", "b"])
    if any(each_token in lowered for each_token in ("map", "dict", "fields", "payload", "config", "options")):
        return ({}, {"a": 1}, {"key": ""})
    if any(each_token in lowered for each_token in ("text", "name", "path", "slug", "line", "message", "prefix")):
        return ALL_BOUNDARY_STRINGS
    return (0, 1, -1, "", "alpha", [], {}, None)


def _bounded_combinations(
    all_pools: Sequence[tuple[object, ...]],
    max_generated: int,
    seed: int,
) -> list[tuple[object, ...]]:
    if max_generated <= 0:
        return []
    all_chosen: list[tuple[object, ...]] = []
    all_seen: set[str] = set()
    _append_unique(all_chosen, all_seen, tuple(each_pool[0] for each_pool in all_pools))
    _extend_one_factor_variations(all_pools, max_generated, all_chosen, all_seen)
    if len(all_chosen) >= max_generated:
        return all_chosen
    _extend_remaining_combinations(all_pools, max_generated, seed, all_chosen, all_seen)
    return all_chosen


def _extend_one_factor_variations(
    all_pools: Sequence[tuple[object, ...]],
    max_generated: int,
    all_chosen: list[tuple[object, ...]],
    all_seen: set[str],
) -> None:
    for each_param_index, each_pool in enumerate(all_pools):
        for each_candidate in each_pool[1:]:
            if len(all_chosen) >= max_generated:
                return
            all_row = tuple(
                each_candidate if each_slot == each_param_index else all_pools[each_slot][0]
                for each_slot in range(len(all_pools))
            )
            _append_unique(all_chosen, all_seen, all_row)


def _extend_remaining_combinations(
    all_pools: Sequence[tuple[object, ...]],
    max_generated: int,
    seed: int,
    all_chosen: list[tuple[object, ...]],
    all_seen: set[str],
) -> None:
    product_limit = max_generated * CARTESIAN_PRODUCT_MULTIPLIER
    if _product_within_limit(all_pools, product_limit):
        for each_combination in itertools.product(*all_pools):
            if len(all_chosen) >= max_generated:
                return
            _append_unique(all_chosen, all_seen, each_combination)
        return
    generator = random.Random(seed)
    max_attempts = max_generated * RANDOM_ATTEMPTS_MULTIPLIER
    for _ in range(max_attempts):
        if len(all_chosen) >= max_generated:
            return
        all_picked = tuple(generator.choice(each_pool) for each_pool in all_pools)
        _append_unique(all_chosen, all_seen, all_picked)


def _product_within_limit(
    all_pools: Sequence[tuple[object, ...]],
    limit: int,
) -> bool:
    total = 1
    for each_pool in all_pools:
        total *= len(each_pool)
        if total > limit:
            return False
    return True


def _append_unique(
    all_chosen: list[tuple[object, ...]],
    all_seen: set[str],
    all_combination: tuple[object, ...],
) -> None:
    key = _input_dedupe_key(all_combination, ())
    if key not in all_seen:
        all_seen.add(key)
        all_chosen.append(all_combination)


def _dedupe_preserving_order(all_samples: Sequence[object]) -> list[object]:
    all_unique: list[object] = []
    all_seen: set[str] = set()
    for each_sample in all_samples:
        key = repr(each_sample)
        if key not in all_seen:
            all_seen.add(key)
            all_unique.append(each_sample)
    return all_unique


def _input_dedupe_key(
    all_positional: Sequence[object],
    all_keywords: Sequence[tuple[str, object]],
) -> str:
    try:
        return json.dumps(
            {"args": list(all_positional), "kwargs": list(all_keywords)},
            sort_keys=True,
            default=repr,
        )
    except TypeError:
        return repr((tuple(all_positional), tuple(all_keywords)))
