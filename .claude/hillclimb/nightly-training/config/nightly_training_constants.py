"""Centralized constants for the nightly setup training loop."""

from __future__ import annotations

from decimal import Decimal

ALL_VALID_SPLITS: frozenset[str] = frozenset({"train", "holdout"})
ALL_VALID_TEST_RUNNERS: frozenset[str] = frozenset({"pytest", "node", "mixed"})
ALL_VALID_MCP_MODES: frozenset[str] = frozenset({"default", "none"})
ALL_VALID_REASONING_EFFORTS: frozenset[str] = frozenset(
    {"low", "medium", "high", "xhigh", "max"}
)

DEFAULT_MAX_TURNS: int = 40
CONFIG_DIGEST_LENGTH: int = 16
JSON_INDENT: int = 2

ONE_MILLION: Decimal = Decimal(1000000)
DEFAULT_MIN_GAIN_RATIO: Decimal = Decimal("1.05")
DEFAULT_HOLDOUT_TARGET_GAIN: Decimal = Decimal("4.0")

ALL_DEFAULT_MODEL_RATE_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("claude-opus-5-5", "15.00", "18.75", "1.50", "75.00"),
    ("claude-sonnet-5-5", "3.00", "3.75", "0.30", "15.00"),
    ("claude-haiku-5-5", "0.80", "1.00", "0.08", "4.00"),
    ("gpt-6.2-sol", "2.50", "2.50", "0.25", "10.00"),
)
ALL_FAMILY_FALLBACKS: tuple[tuple[str, str], ...] = (
    ("fable", "claude-opus-5-5"),
    ("opus", "claude-opus-5-5"),
    ("sonnet", "claude-sonnet-5-5"),
    ("haiku", "claude-haiku-5-5"),
    ("gpt-", "gpt-6.2-sol"),
)

DEFAULT_MIN_PAIRS: int = 20
DEFAULT_BOOTSTRAP_RESAMPLES: int = 2000
DEFAULT_BOOTSTRAP_SEED: int = 20261229
BOOTSTRAP_LOW_QUANTILE: float = 0.025
BOOTSTRAP_HIGH_QUANTILE: float = 0.975
BOOTSTRAP_CI_DECIMALS: int = 4
MAX_PASS_RATE_DROP: float = 0.0
MCNEMAR_ALPHA: float = 0.05
BINOMIAL_BASE: int = 2
VERDICT_KEEP: str = "keep"
VERDICT_REVERT: str = "revert"
VERDICT_INCONCLUSIVE: str = "inconclusive"
