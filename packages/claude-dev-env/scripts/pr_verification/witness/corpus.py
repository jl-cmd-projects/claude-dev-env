from __future__ import annotations

import ast
import json
from collections.abc import Sequence
from pathlib import Path

from ..config.witness_constants import (
    ALL_CORPUS_FILE_SUFFIXES,
    CORPUS_DIRECTORY_RELATIVE_PATH,
    JSONL_FILE_SUFFIX,
    UTF8_ENCODING,
)
from .models import CallableTarget, InputOrigin, WitnessInput
from .targets import is_test_python_path


def load_recorded_inputs(
    base_root: Path,
    all_targets: Sequence[CallableTarget],
) -> tuple[WitnessInput, ...]:
    """Load recorded inputs from .pr-witness/corpus and base-branch tests.

    Args:
        base_root: Root directory of the base checkout.
        all_targets: Changed callable targets to collect inputs for.

    Returns:
        Tuple of recorded and test-extracted WitnessInput entries.
    """
    all_inputs: list[WitnessInput] = []
    all_inputs.extend(_load_corpus_directory_inputs(base_root, all_targets))
    all_inputs.extend(_extract_base_test_call_inputs(base_root, all_targets))
    return tuple(all_inputs)


def _load_corpus_directory_inputs(
    base_root: Path,
    all_targets: Sequence[CallableTarget],
) -> list[WitnessInput]:
    corpus_root = base_root / CORPUS_DIRECTORY_RELATIVE_PATH
    if not corpus_root.is_dir():
        return []
    all_by_label = {each_target.target_label: each_target for each_target in all_targets}
    all_by_symbol = {each_target.symbol_name: each_target for each_target in all_targets}
    all_inputs: list[WitnessInput] = []
    for each_path in sorted(corpus_root.rglob("*")):
        if not each_path.is_file() or each_path.suffix.lower() not in ALL_CORPUS_FILE_SUFFIXES:
            continue
        all_inputs.extend(
            _inputs_from_corpus_file(base_root, each_path, all_by_label, all_by_symbol)
        )
    return all_inputs


def _inputs_from_corpus_file(
    base_root: Path,
    file_path: Path,
    all_by_label: dict[str, CallableTarget],
    all_by_symbol: dict[str, CallableTarget],
) -> list[WitnessInput]:
    all_inputs: list[WitnessInput] = []
    relative_note = file_path.relative_to(base_root).as_posix()
    for each_index, each_record in enumerate(_read_corpus_records(file_path)):
        target = _match_corpus_target(each_record, all_by_label, all_by_symbol)
        if target is None:
            continue
        raw_args = each_record.get("args", [])
        raw_kwargs = each_record.get("kwargs", {})
        if not isinstance(raw_args, list) or not isinstance(raw_kwargs, dict):
            continue
        all_inputs.append(
            WitnessInput(
                target_label=target.target_label,
                origin=InputOrigin.RECORDED,
                all_positional_arguments=tuple(raw_args),
                all_keyword_arguments=tuple(
                    (str(each_key), each_bound) for each_key, each_bound in raw_kwargs.items()
                ),
                source_note=f"{relative_note}#{each_index}",
            )
        )
    return all_inputs


def _read_corpus_records(file_path: Path) -> list[dict[str, object]]:
    try:
        content = file_path.read_text(encoding=UTF8_ENCODING)
    except OSError:
        return []
    if file_path.suffix.lower() == JSONL_FILE_SUFFIX:
        return _parse_jsonl_records(content)
    try:
        parsed = json.loads(content)
    except ValueError:
        return []
    if isinstance(parsed, list):
        return [each_entry for each_entry in parsed if isinstance(each_entry, dict)]
    return [parsed] if isinstance(parsed, dict) else []


def _parse_jsonl_records(content: str) -> list[dict[str, object]]:
    all_records: list[dict[str, object]] = []
    for each_line in content.splitlines():
        stripped = each_line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            all_records.append(parsed)
    return all_records


def _match_corpus_target(
    all_record_fields: dict[str, object],
    all_by_label: dict[str, CallableTarget],
    all_by_symbol: dict[str, CallableTarget],
) -> CallableTarget | None:
    target_key = all_record_fields.get("target")
    if isinstance(target_key, str) and target_key in all_by_label:
        return all_by_label[target_key]
    symbol_key = all_record_fields.get("symbol")
    if isinstance(symbol_key, str) and symbol_key in all_by_symbol:
        return all_by_symbol[symbol_key]
    return None


def _extract_base_test_call_inputs(
    base_root: Path,
    all_targets: Sequence[CallableTarget],
) -> list[WitnessInput]:
    all_by_symbol: dict[str, list[CallableTarget]] = {}
    for each_target in all_targets:
        all_by_symbol.setdefault(each_target.symbol_name, []).append(each_target)
    if not all_by_symbol:
        return []
    all_inputs: list[WitnessInput] = []
    for each_path in sorted(base_root.rglob("*.py")):
        relative = each_path.relative_to(base_root).as_posix()
        if is_test_python_path(relative):
            all_inputs.extend(_scan_test_file_calls(each_path, relative, all_by_symbol))
    return all_inputs


def _scan_test_file_calls(
    file_path: Path,
    relative_path: str,
    all_by_symbol: dict[str, list[CallableTarget]],
) -> list[WitnessInput]:
    try:
        tree = ast.parse(file_path.read_text(encoding=UTF8_ENCODING), filename=relative_path)
    except (OSError, SyntaxError):
        return []
    all_imported = _imported_symbol_names(tree)
    all_inputs: list[WitnessInput] = []
    for each_node in ast.walk(tree):
        if not isinstance(each_node, ast.Call) or not isinstance(each_node.func, ast.Name):
            continue
        called_name = each_node.func.id
        if called_name not in all_by_symbol or called_name not in all_imported:
            continue
        literal_call = _extract_json_safe_call(each_node)
        if literal_call is None:
            continue
        positional, keywords = literal_call
        for each_target in all_by_symbol[called_name]:
            all_inputs.append(
                WitnessInput(
                    target_label=each_target.target_label,
                    origin=InputOrigin.TEST_EXTRACTED,
                    all_positional_arguments=positional,
                    all_keyword_arguments=keywords,
                    source_note=f"{relative_path}:L{each_node.lineno}",
                )
            )
    return all_inputs


def _imported_symbol_names(tree: ast.Module) -> set[str]:
    all_names: set[str] = set()
    for each_node in ast.walk(tree):
        if isinstance(each_node, ast.ImportFrom):
            for each_alias in each_node.names:
                all_names.add(each_alias.asname or each_alias.name)
    return all_names


def _extract_json_safe_call(
    call_node: ast.Call,
) -> tuple[tuple[object, ...], tuple[tuple[str, object], ...]] | None:
    all_positional: list[object] = []
    for each_argument in call_node.args:
        if isinstance(each_argument, ast.Starred):
            return None
        parsed = _json_safe_literal(each_argument)
        if parsed is _UNSUPPORTED:
            return None
        all_positional.append(parsed)
    all_keywords: list[tuple[str, object]] = []
    for each_keyword in call_node.keywords:
        if each_keyword.arg is None:
            return None
        parsed = _json_safe_literal(each_keyword.value)
        if parsed is _UNSUPPORTED:
            return None
        all_keywords.append((each_keyword.arg, parsed))
    return tuple(all_positional), tuple(all_keywords)


_UNSUPPORTED = object()


def _json_safe_literal(expression: ast.expr) -> object:
    try:
        evaluated = ast.literal_eval(expression)
    except (ValueError, TypeError):
        return _UNSUPPORTED
    if not _is_json_safe(evaluated):
        return _UNSUPPORTED
    return evaluated


def _is_json_safe(candidate: object) -> bool:
    if candidate is None or isinstance(candidate, (bool, int, float, str)):
        return True
    if isinstance(candidate, list):
        return all(_is_json_safe(each_elem) for each_elem in candidate)
    if isinstance(candidate, dict):
        return all(
            isinstance(each_key, str) and _is_json_safe(each_bound)
            for each_key, each_bound in candidate.items()
        )
    return False
