"""Core immutable data models for the nightly training loop."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, fields
from decimal import Decimal
from typing import Literal

from config.nightly_training_constants import (
    ALL_VALID_MCP_MODES,
    ALL_VALID_REASONING_EFFORTS,
    ALL_VALID_SPLITS,
    ALL_VALID_TEST_RUNNERS,
    CONFIG_DIGEST_LENGTH,
    DEFAULT_MAX_TURNS,
)

SplitName = Literal["train", "holdout"]
TestRunnerKind = Literal["pytest", "node", "mixed"]
McpMode = Literal["default", "none"]
ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max"]
VerdictKind = Literal["keep", "revert", "inconclusive"]


def _validate_literal(
    raw_field: object, all_valid: frozenset[str], field_name: str
) -> str:
    text = str(raw_field)
    if text not in all_valid:
        raise ValueError(
            f"Invalid {field_name}: {text!r} (expected one of {sorted(all_valid)})"
        )
    return text


def _str_tuple(raw: object) -> tuple[str, ...]:
    return tuple(str(each) for each in raw)


def _encode_json_field(field_obj: object) -> object:
    if isinstance(field_obj, Decimal):
        return str(field_obj)
    if isinstance(field_obj, tuple):
        return [_encode_json_field(each) for each in field_obj]
    return field_obj


def _dataclass_to_dict(instance: object) -> dict[str, object]:
    return {
        each.name: _encode_json_field(getattr(instance, each.name))
        for each in fields(instance)
    }


def canonical_json(payload: object) -> str:
    """Serialize payload to deterministic ASCII JSON.

    Args:
        payload: JSON-serializable object.

    Returns:
        Compact sorted ASCII JSON string.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    """Return hex SHA-256 digest of UTF-8 text.

    Args:
        text: UTF-8 string to hash.

    Returns:
        Lowercase hex SHA-256 digest.
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class TaskSpec:
    """Public task specification exposed to the agent under test, with to_dict and from_dict serialization."""

    task_id: str
    pr_number: int
    merged_at: str
    split: SplitName
    base_commit: str
    prompt: str
    test_runner: TestRunnerKind
    production_paths: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """Serialize into a JSON-ready dictionary.

        Returns:
            Serialized TaskSpec dictionary.
        """
        return _dataclass_to_dict(self)

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> TaskSpec:
        """Construct a validated TaskSpec from a decoded dictionary.

        Args:
            all_fields: Decoded task JSON dictionary.

        Returns:
            Validated immutable TaskSpec.
        """
        return cls(
            task_id=str(all_fields["task_id"]),
            pr_number=int(all_fields["pr_number"]),
            merged_at=str(all_fields["merged_at"]),
            split=_validate_literal(all_fields["split"], ALL_VALID_SPLITS, "split"),
            base_commit=str(all_fields["base_commit"]),
            prompt=str(all_fields["prompt"]),
            test_runner=_validate_literal(
                all_fields["test_runner"], ALL_VALID_TEST_RUNNERS, "test_runner"
            ),
            production_paths=_str_tuple(all_fields["production_paths"]),
        )


@dataclass(frozen=True)
class HiddenTestBundle:
    """Sealed test metadata stored only in the separate grader vault, with to_dict and from_dict serialization."""

    task_id: str
    fix_commit: str
    split: SplitName
    test_files: tuple[str, ...]
    test_commands: tuple[tuple[str, ...], ...]
    test_patch_sha256: str
    gold_patch_sha256: str
    verified_fail_at_base: bool
    verified_pass_at_gold: bool

    def to_dict(self) -> dict[str, object]:
        """Serialize into a JSON-ready dictionary.

        Returns:
            Serialized HiddenTestBundle dictionary.
        """
        return _dataclass_to_dict(self)

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> HiddenTestBundle:
        """Construct a validated HiddenTestBundle from a decoded dictionary.

        Args:
            all_fields: Decoded hidden test JSON dictionary.

        Returns:
            Validated immutable HiddenTestBundle.
        """
        return cls(
            task_id=str(all_fields["task_id"]),
            fix_commit=str(all_fields["fix_commit"]),
            split=_validate_literal(all_fields["split"], ALL_VALID_SPLITS, "split"),
            test_files=_str_tuple(all_fields["test_files"]),
            test_commands=tuple(
                _str_tuple(each_cmd) for each_cmd in all_fields["test_commands"]
            ),
            test_patch_sha256=str(all_fields["test_patch_sha256"]),
            gold_patch_sha256=str(all_fields["gold_patch_sha256"]),
            verified_fail_at_base=bool(all_fields["verified_fail_at_base"]),
            verified_pass_at_gold=bool(all_fields["verified_pass_at_gold"]),
        )


@dataclass(frozen=True)
class ModelRates:
    """Per-million-token dollar rates for one model."""

    model: str
    uncached_input_per_mtok: Decimal
    cache_write_per_mtok: Decimal
    cache_read_per_mtok: Decimal
    completion_per_mtok: Decimal


@dataclass(frozen=True)
class CostBreakdown:
    """Exact plan-dollar breakdown for one trial or request, with total_usd summation."""

    uncached_input_usd: Decimal
    cache_write_usd: Decimal
    cache_read_usd: Decimal
    completion_usd: Decimal

    @property
    def total_usd(self) -> Decimal:
        """Return total plan dollars summed across all four token buckets.

        Returns:
            Exact Decimal total cost in US dollars.
        """
        return (
            self.uncached_input_usd
            + self.cache_write_usd
            + self.cache_read_usd
            + self.completion_usd
        )


@dataclass(frozen=True)
class SetupConfig:
    """Declarative representation of one candidate agent setup, with config_digest, to_dict, and from_dict."""

    name: str
    model: str
    reasoning_effort: ReasoningEffort
    built_in_tools: tuple[str, ...] | None
    mcp_servers: McpMode
    enabled_hooks: tuple[str, ...]
    enabled_rules: tuple[str, ...]
    enabled_skills: tuple[str, ...]
    enabled_plugins: tuple[str, ...]
    prompt_prefix: str = ""
    setting_sources: str | None = None
    max_turns: int = DEFAULT_MAX_TURNS

    @property
    def config_digest(self) -> str:
        """Return a stable short SHA-256 digest excluding the display name.

        Returns:
            Fixed-length hex digest identifying setup behavior.
        """
        payload = self.to_dict()
        payload.pop("name", None)
        return sha256_text(canonical_json(payload))[:CONFIG_DIGEST_LENGTH]

    def to_dict(self) -> dict[str, object]:
        """Serialize into a JSON-ready dictionary.

        Returns:
            Serialized SetupConfig dictionary.
        """
        return _dataclass_to_dict(self)

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> SetupConfig:
        """Construct a validated SetupConfig from a decoded dictionary.

        Args:
            all_fields: Decoded setup JSON dictionary.

        Returns:
            Validated immutable SetupConfig.
        """
        raw_tools = all_fields.get("built_in_tools")
        raw_sources = all_fields.get("setting_sources")
        return cls(
            name=str(all_fields["name"]),
            model=str(all_fields["model"]),
            reasoning_effort=_validate_literal(
                all_fields["reasoning_effort"],
                ALL_VALID_REASONING_EFFORTS,
                "reasoning_effort",
            ),
            built_in_tools=_str_tuple(raw_tools) if raw_tools is not None else None,
            mcp_servers=_validate_literal(
                all_fields["mcp_servers"], ALL_VALID_MCP_MODES, "mcp_servers"
            ),
            enabled_hooks=_str_tuple(all_fields["enabled_hooks"]),
            enabled_rules=_str_tuple(all_fields["enabled_rules"]),
            enabled_skills=_str_tuple(all_fields["enabled_skills"]),
            enabled_plugins=_str_tuple(all_fields["enabled_plugins"]),
            prompt_prefix=str(all_fields.get("prompt_prefix", "")),
            setting_sources=str(raw_sources) if raw_sources is not None else None,
            max_turns=int(all_fields.get("max_turns", DEFAULT_MAX_TURNS)),
        )


@dataclass(frozen=True)
class TrialOutcome:
    """Recorded outcome and dollar cost of one setup running one sealed task, with to_dict and from_dict."""

    task_id: str
    setup_name: str
    setup_digest: str
    model: str
    passed: bool
    cost_usd: Decimal
    uncached_input_tokens: int
    cache_write_tokens: int
    cache_read_tokens: int
    completion_tokens: int
    requests: int
    duration_seconds: float
    terminal_status: str
    error_reason: str | None = None
    account_name: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize into a JSON-ready dictionary.

        Returns:
            Serialized TrialOutcome dictionary.
        """
        payload = _dataclass_to_dict(self)
        payload["output_tokens"] = payload.pop("completion_tokens")
        return payload

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> TrialOutcome:
        """Construct a TrialOutcome from a decoded dictionary.

        Args:
            all_fields: Decoded trial outcome JSON dictionary.

        Returns:
            Immutable TrialOutcome.
        """
        raw_err = all_fields.get("error_reason")
        raw_account = all_fields.get("account_name")
        return cls(
            task_id=str(all_fields["task_id"]),
            setup_name=str(all_fields["setup_name"]),
            setup_digest=str(all_fields["setup_digest"]),
            model=str(all_fields["model"]),
            passed=bool(all_fields["passed"]),
            cost_usd=Decimal(str(all_fields["cost_usd"])),
            uncached_input_tokens=int(all_fields["uncached_input_tokens"]),
            cache_write_tokens=int(all_fields["cache_write_tokens"]),
            cache_read_tokens=int(all_fields["cache_read_tokens"]),
            completion_tokens=int(all_fields["output_tokens"]),
            requests=int(all_fields["requests"]),
            duration_seconds=float(all_fields["duration_seconds"]),
            terminal_status=str(all_fields["terminal_status"]),
            error_reason=str(raw_err) if raw_err is not None else None,
            account_name=str(raw_account) if raw_account is not None else None,
        )


@dataclass(frozen=True)
class ReactionHypothesis:
    """User reaction logged as a testable setup hypothesis, with to_dict and from_dict serialization."""

    reaction_id: str
    created_at: str
    note: str
    drop_hooks: tuple[str, ...] = ()
    drop_rules: tuple[str, ...] = ()
    drop_skills: tuple[str, ...] = ()
    drop_plugins: tuple[str, ...] = ()
    model: str | None = None
    reasoning_effort: ReasoningEffort | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize into a JSON-ready dictionary.

        Returns:
            Serialized ReactionHypothesis dictionary.
        """
        return _dataclass_to_dict(self)

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> ReactionHypothesis:
        """Construct a validated ReactionHypothesis from a decoded dictionary.

        Args:
            all_fields: Decoded reaction JSON dictionary.

        Returns:
            Validated immutable ReactionHypothesis.
        """
        raw_model = all_fields.get("model")
        raw_effort = all_fields.get("reasoning_effort")
        return cls(
            reaction_id=str(all_fields["reaction_id"]),
            created_at=str(all_fields["created_at"]),
            note=str(all_fields["note"]),
            drop_hooks=_str_tuple(all_fields.get("drop_hooks", ())),
            drop_rules=_str_tuple(all_fields.get("drop_rules", ())),
            drop_skills=_str_tuple(all_fields.get("drop_skills", ())),
            drop_plugins=_str_tuple(all_fields.get("drop_plugins", ())),
            model=str(raw_model) if raw_model is not None else None,
            reasoning_effort=(
                _validate_literal(
                    raw_effort, ALL_VALID_REASONING_EFFORTS, "reasoning_effort"
                )
                if raw_effort is not None
                else None
            ),
        )


@dataclass(frozen=True)
class PairedVerdict:
    """Paired statistical comparison of candidate against baseline on shared tasks, with to_dict serialization."""

    baseline_name: str
    candidate_name: str
    n_pairs: int
    baseline_passes: int
    candidate_passes: int
    both_pass: int
    both_fail: int
    baseline_only_passes: int
    candidate_only_passes: int
    baseline_cost_usd: Decimal
    candidate_cost_usd: Decimal
    baseline_tasks_per_dollar: Decimal
    candidate_tasks_per_dollar: Decimal
    gain_ratio: Decimal
    pass_rate_delta: float
    mcnemar_two_sided_p: float
    gain_ratio_ci_low: float
    gain_ratio_ci_high: float
    verdict: VerdictKind
    reason: str

    def to_dict(self) -> dict[str, object]:
        """Serialize with Decimal fields encoded as strings.

        Returns:
            JSON-serializable paired verdict dictionary.
        """
        return _dataclass_to_dict(self)
