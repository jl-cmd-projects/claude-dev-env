"""Plan-dollar pricing for agent usage telemetry using exact Decimal arithmetic."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

from config.nightly_training_constants import (
    ALL_DEFAULT_MODEL_RATE_SPECS,
    ALL_FAMILY_FALLBACKS,
    JSON_INDENT,
    ONE_MILLION,
)
from models import CostBreakdown, ModelRates

_DEFAULT_MODEL_RATES: dict[str, ModelRates] = {
    each_model: ModelRates(
        model=each_model,
        uncached_input_per_mtok=Decimal(each_uncached),
        cache_write_per_mtok=Decimal(each_write),
        cache_read_per_mtok=Decimal(each_read),
        completion_per_mtok=Decimal(each_completion),
    )
    for each_model, each_uncached, each_write, each_read, each_completion in ALL_DEFAULT_MODEL_RATE_SPECS
}


def _iter_jsonl(path: Path) -> Iterator[dict[str, object]]:
    if not path.is_file():
        return
    for each_line in path.read_text(encoding="utf-8").splitlines():
        stripped = each_line.strip()
        if stripped:
            yield json.loads(stripped)


def _emit_json_stdout(payload: object) -> None:
    cli_logger = logging.getLogger("nightly_training.cli")
    if not cli_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        cli_logger.addHandler(handler)
        cli_logger.setLevel(logging.INFO)
        cli_logger.propagate = False
    cli_logger.info(json.dumps(payload, indent=JSON_INDENT))


def resolve_model_rates(model: str) -> ModelRates:
    """Resolve dollar rates for a model identifier, falling back by model family.

    Args:
        model: Canonical model ID or alias.

    Returns:
        Matching ModelRates entry.

    Raises:
        KeyError: When no exact rate or family fallback matches ``model``.
    """
    if model in _DEFAULT_MODEL_RATES:
        return _DEFAULT_MODEL_RATES[model]
    lowered = model.lower()
    for each_token, each_canonical in ALL_FAMILY_FALLBACKS:
        if each_token in lowered and each_canonical in _DEFAULT_MODEL_RATES:
            return _DEFAULT_MODEL_RATES[each_canonical]
    raise KeyError(f"Unknown model for dollar pricing: {model}")


def price_tokens(
    model: str,
    uncached_input_tokens: int,
    cache_write_tokens: int,
    cache_read_tokens: int,
    completion_tokens: int,
) -> CostBreakdown:
    """Compute exact dollar cost from token counts and model pricing rates.

    Args:
        model: Model identifier or alias.
        uncached_input_tokens: Uncached prompt input token count.
        cache_write_tokens: Prompt cache creation token count.
        cache_read_tokens: Prompt cache hit token count.
        completion_tokens: Generated completion token count.

    Returns:
        Exact Decimal CostBreakdown across all four token buckets.

    Raises:
        ValueError: When any token count is negative.
    """
    if (
        min(
            uncached_input_tokens,
            cache_write_tokens,
            cache_read_tokens,
            completion_tokens,
        )
        < 0
    ):
        raise ValueError("Token counts must be non-negative")
    rates = resolve_model_rates(model)
    return CostBreakdown(
        uncached_input_usd=(
            Decimal(uncached_input_tokens) * rates.uncached_input_per_mtok
        )
        / ONE_MILLION,
        cache_write_usd=(Decimal(cache_write_tokens) * rates.cache_write_per_mtok)
        / ONE_MILLION,
        cache_read_usd=(Decimal(cache_read_tokens) * rates.cache_read_per_mtok)
        / ONE_MILLION,
        completion_usd=(Decimal(completion_tokens) * rates.completion_per_mtok)
        / ONE_MILLION,
    )


def price_usage_records_file(
    records_path: Path,
) -> tuple[CostBreakdown, dict[str, int]]:
    """Sum dollar cost and token counts across all JSONL records in a usage file.

    Args:
        records_path: Path to a JSONL file of per-request token usage rows.

    Returns:
        Tuple of aggregate CostBreakdown and integer token-count totals.
    """
    uncached_usd = write_usd = read_usd = completion_usd = Decimal(0)
    totals = {
        "uncached_input_tokens": 0,
        "cache_write_tokens": 0,
        "cache_read_tokens": 0,
        "completion_tokens": 0,
        "requests": 0,
    }
    for each_row in _iter_jsonl(records_path):
        uncached = int(each_row.get("input_tokens", 0))
        cache_write = int(each_row.get("cache_creation_input_tokens", 0))
        cache_read = int(each_row.get("cache_read_input_tokens", 0))
        completion_count = int(each_row.get("output_tokens", 0))
        piece = price_tokens(
            str(each_row["model"]), uncached, cache_write, cache_read, completion_count
        )
        uncached_usd += piece.uncached_input_usd
        write_usd += piece.cache_write_usd
        read_usd += piece.cache_read_usd
        completion_usd += piece.completion_usd
        totals["uncached_input_tokens"] += uncached
        totals["cache_write_tokens"] += cache_write
        totals["cache_read_tokens"] += cache_read
        totals["completion_tokens"] += completion_count
        totals["requests"] += 1
    return CostBreakdown(uncached_usd, write_usd, read_usd, completion_usd), totals


def summarize_token_reduction_dollars(eval_root: Path) -> list[dict[str, object]]:
    """Re-price committed token-reduction trials in dollars and compute tasks_per_dollar.

    Args:
        eval_root: Directory containing ``trials.jsonl`` and referenced usage files.

    Returns:
        Sorted list of per-(harness, arm) dollar summary dictionaries.
    """
    by_arm: dict[tuple[str, str], dict[str, object]] = defaultdict(
        lambda: {
            "trials": 0,
            "passes": 0,
            "total_usd": Decimal(0),
            "cumulative_input": 0,
        }
    )
    for each_row in _iter_jsonl(eval_root / "trials.jsonl"):
        records_rel = each_row.get("usage_records") or each_row.get("records_path")
        if not records_rel:
            continue
        records_path = eval_root / str(records_rel)
        if not records_path.is_file():
            continue
        cost, totals = price_usage_records_file(records_path)
        bucket = by_arm[(str(each_row["harness"]), str(each_row["arm"]))]
        bucket["trials"] = int(bucket["trials"]) + 1
        if each_row.get("outcome") == "pass":
            bucket["passes"] = int(bucket["passes"]) + 1
        bucket["total_usd"] = Decimal(bucket["total_usd"]) + cost.total_usd
        bucket["cumulative_input"] = int(bucket["cumulative_input"]) + (
            totals["uncached_input_tokens"]
            + totals["cache_write_tokens"]
            + totals["cache_read_tokens"]
        )

    rows: list[dict[str, object]] = []
    for (each_harness, each_arm), each_bucket in sorted(by_arm.items()):
        total_usd = Decimal(each_bucket["total_usd"])
        passes = int(each_bucket["passes"])
        trials = int(each_bucket["trials"])
        tasks_per_dollar = (
            (Decimal(passes) / total_usd) if total_usd > 0 else Decimal(0)
        )
        rows.append(
            {
                "harness": each_harness,
                "arm": each_arm,
                "trials": trials,
                "passes": passes,
                "total_usd": f"{total_usd:.6f}",
                "mean_usd_per_trial": f"{(total_usd / trials):.6f}" if trials else "0",
                "tasks_per_dollar": f"{tasks_per_dollar:.2f}",
                "mean_cumulative_input": round(
                    int(each_bucket["cumulative_input"]) / trials
                )
                if trials
                else 0,
            }
        )
    return rows


def main(all_argv: list[str]) -> int:
    """CLI entry point to re-price token-reduction records in plan dollars.

    Args:
        all_argv: Command-line argument tokens excluding the program name.

    Returns:
        Zero exit status after writing JSON summary to stdout.
    """
    parser = argparse.ArgumentParser(
        description="Price agent usage records in plan dollars."
    )
    parser.add_argument(
        "--reprice-token-reduction",
        type=Path,
        required=True,
        help="Path to .claude/hillclimb/token-reduction directory.",
    )
    parsed_args = parser.parse_args(all_argv)
    _emit_json_stdout(
        summarize_token_reduction_dollars(parsed_args.reprice_token_reduction)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
