"""Plan-dollar pricing for agent usage telemetry.

Prices uncached input, cache write, cache read, and output tokens separately
using exact Decimal arithmetic so cached-token discounts are reflected in
comparisons.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from models import CostBreakdown, ModelRates

ONE_MILLION = Decimal("1000000")

DEFAULT_MODEL_RATES: dict[str, ModelRates] = {
    "claude-fable-5-2": ModelRates(
        model="claude-fable-5-2",
        uncached_input_per_mtok=Decimal("15.00"),
        cache_write_per_mtok=Decimal("18.75"),
        cache_read_per_mtok=Decimal("1.50"),
        output_per_mtok=Decimal("75.00"),
    ),
    "claude-opus-5-5": ModelRates(
        model="claude-opus-5-5",
        uncached_input_per_mtok=Decimal("15.00"),
        cache_write_per_mtok=Decimal("18.75"),
        cache_read_per_mtok=Decimal("1.50"),
        output_per_mtok=Decimal("75.00"),
    ),
    "claude-opus-5-6": ModelRates(
        model="claude-opus-5-6",
        uncached_input_per_mtok=Decimal("15.00"),
        cache_write_per_mtok=Decimal("18.75"),
        cache_read_per_mtok=Decimal("1.50"),
        output_per_mtok=Decimal("75.00"),
    ),
    "claude-sonnet-5-5": ModelRates(
        model="claude-sonnet-5-5",
        uncached_input_per_mtok=Decimal("3.00"),
        cache_write_per_mtok=Decimal("3.75"),
        cache_read_per_mtok=Decimal("0.30"),
        output_per_mtok=Decimal("15.00"),
    ),
    "claude-sonnet-5-6": ModelRates(
        model="claude-sonnet-5-6",
        uncached_input_per_mtok=Decimal("3.00"),
        cache_write_per_mtok=Decimal("3.75"),
        cache_read_per_mtok=Decimal("0.30"),
        output_per_mtok=Decimal("15.00"),
    ),
    "claude-haiku-5-5": ModelRates(
        model="claude-haiku-5-5",
        uncached_input_per_mtok=Decimal("0.80"),
        cache_write_per_mtok=Decimal("1.00"),
        cache_read_per_mtok=Decimal("0.08"),
        output_per_mtok=Decimal("4.00"),
    ),
    "claude-haiku-5-6": ModelRates(
        model="claude-haiku-5-6",
        uncached_input_per_mtok=Decimal("0.80"),
        cache_write_per_mtok=Decimal("1.00"),
        cache_read_per_mtok=Decimal("0.08"),
        output_per_mtok=Decimal("4.00"),
    ),
    "opus": ModelRates(
        model="opus",
        uncached_input_per_mtok=Decimal("15.00"),
        cache_write_per_mtok=Decimal("18.75"),
        cache_read_per_mtok=Decimal("1.50"),
        output_per_mtok=Decimal("75.00"),
    ),
    "sonnet": ModelRates(
        model="sonnet",
        uncached_input_per_mtok=Decimal("3.00"),
        cache_write_per_mtok=Decimal("3.75"),
        cache_read_per_mtok=Decimal("0.30"),
        output_per_mtok=Decimal("15.00"),
    ),
    "haiku": ModelRates(
        model="haiku",
        uncached_input_per_mtok=Decimal("0.80"),
        cache_write_per_mtok=Decimal("1.00"),
        cache_read_per_mtok=Decimal("0.08"),
        output_per_mtok=Decimal("4.00"),
    ),
    "fable": ModelRates(
        model="fable",
        uncached_input_per_mtok=Decimal("15.00"),
        cache_write_per_mtok=Decimal("18.75"),
        cache_read_per_mtok=Decimal("1.50"),
        output_per_mtok=Decimal("75.00"),
    ),
    "gpt-6.2-sol": ModelRates(
        model="gpt-6.2-sol",
        uncached_input_per_mtok=Decimal("2.50"),
        cache_write_per_mtok=Decimal("2.50"),
        cache_read_per_mtok=Decimal("0.25"),
        output_per_mtok=Decimal("10.00"),
    ),
}

FAMILY_FALLBACKS: tuple[tuple[str, str], ...] = (
    ("fable", "claude-fable-5-2"),
    ("opus", "claude-opus-5-5"),
    ("sonnet", "claude-sonnet-5-5"),
    ("haiku", "claude-haiku-5-5"),
    ("gpt-", "gpt-6.2-sol"),
)


def resolve_model_rates(model: str, overrides: dict[str, ModelRates] | None = None) -> ModelRates:
    """Resolve dollar rates for a model identifier, falling back by model family."""
    table = {**DEFAULT_MODEL_RATES, **(overrides or {})}
    if model in table:
        return table[model]
    lowered = model.lower()
    for token, canonical in FAMILY_FALLBACKS:
        if token in lowered and canonical in table:
            return table[canonical]
    raise KeyError(f"Unknown model for dollar pricing: {model}")


def price_tokens(
    model: str,
    uncached_input_tokens: int,
    cache_write_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
    overrides: dict[str, ModelRates] | None = None,
) -> CostBreakdown:
    """Compute exact dollar cost from token counts and model pricing rates."""
    if min(uncached_input_tokens, cache_write_tokens, cache_read_tokens, output_tokens) < 0:
        raise ValueError("Token counts must be non-negative")
    rates = resolve_model_rates(model, overrides=overrides)
    return CostBreakdown(
        uncached_input_usd=(Decimal(uncached_input_tokens) * rates.uncached_input_per_mtok) / ONE_MILLION,
        cache_write_usd=(Decimal(cache_write_tokens) * rates.cache_write_per_mtok) / ONE_MILLION,
        cache_read_usd=(Decimal(cache_read_tokens) * rates.cache_read_per_mtok) / ONE_MILLION,
        output_usd=(Decimal(output_tokens) * rates.output_per_mtok) / ONE_MILLION,
    )


def price_usage_records_file(
    records_path: Path,
    overrides: dict[str, ModelRates] | None = None,
) -> tuple[CostBreakdown, dict[str, int]]:
    """Sum dollar cost and token counts across all JSONL records in a usage file."""
    uncached_usd = Decimal("0")
    write_usd = Decimal("0")
    read_usd = Decimal("0")
    output_usd = Decimal("0")
    totals = {
        "uncached_input_tokens": 0,
        "cache_write_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "requests": 0,
    }
    for line in records_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        model = str(row["model"])
        uncached = int(row.get("input_tokens", 0))
        cache_write = int(row.get("cache_creation_input_tokens", 0))
        cache_read = int(row.get("cache_read_input_tokens", 0))
        output = int(row.get("output_tokens", 0))
        piece = price_tokens(model, uncached, cache_write, cache_read, output, overrides=overrides)
        uncached_usd += piece.uncached_input_usd
        write_usd += piece.cache_write_usd
        read_usd += piece.cache_read_usd
        output_usd += piece.output_usd
        totals["uncached_input_tokens"] += uncached
        totals["cache_write_tokens"] += cache_write
        totals["cache_read_tokens"] += cache_read
        totals["output_tokens"] += output
        totals["requests"] += 1
    return CostBreakdown(uncached_usd, write_usd, read_usd, output_usd), totals


def summarize_token_reduction_dollars(eval_root: Path) -> list[dict[str, object]]:
    """Re-price committed token-reduction trials in dollars and compute tasks per plan dollar."""
    manifest_path = eval_root / "trials.jsonl"
    by_arm: dict[tuple[str, str], dict[str, object]] = defaultdict(
        lambda: {"trials": 0, "passes": 0, "total_usd": Decimal("0"), "cumulative_input": 0}
    )
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        records_rel = row.get("usage_records") or row.get("records_path")
        if not records_rel:
            continue
        records_path = eval_root / str(records_rel)
        if not records_path.is_file():
            continue
        cost, totals = price_usage_records_file(records_path)
        key = (str(row["harness"]), str(row["arm"]))
        bucket = by_arm[key]
        bucket["trials"] = int(bucket["trials"]) + 1
        if row.get("outcome") == "pass":
            bucket["passes"] = int(bucket["passes"]) + 1
        bucket["total_usd"] = Decimal(bucket["total_usd"]) + cost.total_usd
        bucket["cumulative_input"] = int(bucket["cumulative_input"]) + (
            totals["uncached_input_tokens"] + totals["cache_write_tokens"] + totals["cache_read_tokens"]
        )

    rows: list[dict[str, object]] = []
    for (harness, arm), bucket in sorted(by_arm.items()):
        total_usd = Decimal(bucket["total_usd"])
        passes = int(bucket["passes"])
        trials = int(bucket["trials"])
        tasks_per_dollar = (Decimal(passes) / total_usd) if total_usd > 0 else Decimal("0")
        rows.append(
            {
                "harness": harness,
                "arm": arm,
                "trials": trials,
                "passes": passes,
                "total_usd": f"{total_usd:.6f}",
                "mean_usd_per_trial": f"{(total_usd / trials):.6f}" if trials else "0",
                "tasks_per_dollar": f"{tasks_per_dollar:.2f}",
                "mean_cumulative_input": round(int(bucket["cumulative_input"]) / trials) if trials else 0,
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Price agent usage records in plan dollars.")
    parser.add_argument(
        "--reprice-token-reduction",
        type=Path,
        required=True,
        help="Path to .claude/hillclimb/token-reduction directory.",
    )
    args = parser.parse_args(argv)
    rows = summarize_token_reduction_dollars(args.reprice_token_reduction)
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
