"""Core immutable data models for the nightly training loop."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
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


def canonical_json(payload: object) -> str:
    """Serialize a payload to deterministic ASCII JSON for hashing and persistence.

    Args:
        payload: JSON-serializable object to encode.

    Returns:
        Compact sorted ASCII JSON string.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    """Return the hex SHA-256 digest of UTF-8 text.

    Args:
        text: UTF-8 string to hash.

    Returns:
        Lowercase hexadecimal SHA-256 digest.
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
        """Serialize this task specification into a JSON-ready dictionary.

        Returns:
            Dictionary mapping field names to JSON-serializable values.
        """
        return {
            "task_id": self.task_id,
            "pr_number": self.pr_number,
            "merged_at": self.merged_at,
            "split": self.split,
            "base_commit": self.base_commit,
            "prompt": self.prompt,
            "test_runner": self.test_runner,
            "production_paths": list(self.production_paths),
        }

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> TaskSpec:
        """Construct a validated TaskSpec from a decoded JSON dictionary.

        Args:
            all_fields: Decoded task JSON dictionary.

        Returns:
            Validated immutable TaskSpec instance.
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
            production_paths=tuple(
                str(each_path) for each_path in all_fields["production_paths"]
            ),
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
        """Serialize this hidden test bundle into a JSON-ready dictionary.

        Returns:
            Dictionary mapping field names to JSON-serializable values.
        """
        return {
            "task_id": self.task_id,
            "fix_commit": self.fix_commit,
            "split": self.split,
            "test_files": list(self.test_files),
            "test_commands": [list(each_cmd) for each_cmd in self.test_commands],
            "test_patch_sha256": self.test_patch_sha256,
            "gold_patch_sha256": self.gold_patch_sha256,
            "verified_fail_at_base": self.verified_fail_at_base,
            "verified_pass_at_gold": self.verified_pass_at_gold,
        }

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> HiddenTestBundle:
        """Construct a validated HiddenTestBundle from a decoded JSON dictionary.

        Args:
            all_fields: Decoded hidden test JSON dictionary.

        Returns:
            Validated immutable HiddenTestBundle instance.
        """
        return cls(
            task_id=str(all_fields["task_id"]),
            fix_commit=str(all_fields["fix_commit"]),
            split=_validate_literal(all_fields["split"], ALL_VALID_SPLITS, "split"),
            test_files=tuple(
                str(each_path) for each_path in all_fields["test_files"]
            ),
            test_commands=tuple(
                tuple(str(each_arg) for each_arg in each_cmd)
                for each_cmd in all_fields["test_commands"]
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
        """Return a stable short SHA-256 digest of this setup excluding its display name.

        Returns:
            Fixed-length hex digest identifying the setup behavior.
        """
        payload = self.to_dict()
        payload.pop("name", None)
        return sha256_text(canonical_json(payload))[:CONFIG_DIGEST_LENGTH]

    def to_dict(self) -> dict[str, object]:
        """Serialize this setup configuration into a JSON-ready dictionary.

        Returns:
            Dictionary mapping setup fields to JSON-serializable values.
        """
        return {
            "name": self.name,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "built_in_tools": (
                list(self.built_in_tools) if self.built_in_tools is not None else None
            ),
            "mcp_servers": self.mcp_servers,
            "enabled_hooks": list(self.enabled_hooks),
            "enabled_rules": list(self.enabled_rules),
            "enabled_skills": list(self.enabled_skills),
            "enabled_plugins": list(self.enabled_plugins),
            "prompt_prefix": self.prompt_prefix,
            "setting_sources": self.setting_sources,
            "max_turns": self.max_turns,
        }

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> SetupConfig:
        """Construct a validated SetupConfig from a decoded JSON dictionary.

        Args:
            all_fields: Decoded setup JSON dictionary.

        Returns:
            Validated immutable SetupConfig instance.
        """
        raw_tools = all_fields.get("built_in_tools")
        tools = (
            tuple(str(each_tool) for each_tool in raw_tools)
            if raw_tools is not None
            else None
        )
        raw_sources = all_fields.get("setting_sources")
        return cls(
            name=str(all_fields["name"]),
            model=str(all_fields["model"]),
            reasoning_effort=_validate_literal(
                all_fields["reasoning_effort"],
                ALL_VALID_REASONING_EFFORTS,
                "reasoning_effort",
            ),
            built_in_tools=tools,
            mcp_servers=_validate_literal(
                all_fields["mcp_servers"], ALL_VALID_MCP_MODES, "mcp_servers"
            ),
            enabled_hooks=tuple(
                str(each_hook) for each_hook in all_fields["enabled_hooks"]
            ),
            enabled_rules=tuple(
                str(each_rule) for each_rule in all_fields["enabled_rules"]
            ),
            enabled_skills=tuple(
                str(each_skill) for each_skill in all_fields["enabled_skills"]
            ),
            enabled_plugins=tuple(
                str(each_plugin) for each_plugin in all_fields["enabled_plugins"]
            ),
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
        """Serialize this trial outcome into a JSON-ready dictionary.

        Returns:
            Dictionary mapping outcome fields to JSON-serializable values.
        """
        return {
            "task_id": self.task_id,
            "setup_name": self.setup_name,
            "setup_digest": self.setup_digest,
            "model": self.model,
            "passed": self.passed,
            "cost_usd": str(self.cost_usd),
            "uncached_input_tokens": self.uncached_input_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "output_tokens": self.completion_tokens,
            "requests": self.requests,
            "duration_seconds": self.duration_seconds,
            "terminal_status": self.terminal_status,
            "error_reason": self.error_reason,
            "account_name": self.account_name,
        }

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> TrialOutcome:
        """Construct a TrialOutcome from a decoded JSON dictionary.

        Args:
            all_fields: Decoded trial outcome JSON dictionary.

        Returns:
            Immutable TrialOutcome instance.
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
        """Serialize this reaction hypothesis into a JSON-ready dictionary.

        Returns:
            Dictionary mapping reaction fields to JSON-serializable values.
        """
        return {
            "reaction_id": self.reaction_id,
            "created_at": self.created_at,
            "note": self.note,
            "drop_hooks": list(self.drop_hooks),
            "drop_rules": list(self.drop_rules),
            "drop_skills": list(self.drop_skills),
            "drop_plugins": list(self.drop_plugins),
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
        }

    @classmethod
    def from_dict(cls, all_fields: dict[str, object]) -> ReactionHypothesis:
        """Construct a validated ReactionHypothesis from a decoded JSON dictionary.

        Args:
            all_fields: Decoded reaction JSON dictionary.

        Returns:
            Validated immutable ReactionHypothesis instance.
        """
        raw_model = all_fields.get("model")
        raw_effort = all_fields.get("reasoning_effort")
        return cls(
            reaction_id=str(all_fields["reaction_id"]),
            created_at=str(all_fields["created_at"]),
            note=str(all_fields["note"]),
            drop_hooks=tuple(
                str(each_hook) for each_hook in all_fields.get("drop_hooks", ())
            ),
            drop_rules=tuple(
                str(each_rule) for each_rule in all_fields.get("drop_rules", ())
            ),
            drop_skills=tuple(
                str(each_skill) for each_skill in all_fields.get("drop_skills", ())
            ),
            drop_plugins=tuple(
                str(each_plugin) for each_plugin in all_fields.get("drop_plugins", ())
            ),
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
    """Paired statistical comparison of candidate against baseline on identical tasks, with to_dict serialization."""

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
        """Serialize this paired verdict with Decimal fields encoded as strings.

        Returns:
            JSON-serializable dictionary of paired verdict metrics.
        """
        serialized = asdict(self)
        for each_key in (
            "baseline_cost_usd",
            "candidate_cost_usd",
            "baseline_tasks_per_dollar",
            "candidate_tasks_per_dollar",
            "gain_ratio",
        ):
            serialized[each_key] = str(serialized[each_key])
        return serialized
